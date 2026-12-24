"""Official satellited machine-side wrapper: explicit identity, token via stdin only.

Commands and parameters follow the public environment-agent guide
(https://help.aliyun.com/zh/starops/user-guide/environmental-agent.md).
The Bind Token is read from a user file inside the script and piped to the
official installer via --token-file -; it never enters argv or output.
"""
import hashlib
import json
import os
import platform
import re
import shutil
import tempfile
from pathlib import Path

from .common import credentials, output, scope
from .common.execute import CliRunner
from .common.inputs import (no_value_flag, read_small_text, read_option,
                           positive_seconds, reject_flag_values)

SERVICE_ACTIONS = ("status", "start", "stop", "restart")


def download_url(region, network):
    internal = "-internal" if network == "vpc" else ""
    return "https://satellite-cli-{r}.oss-{r}{i}.aliyuncs.com/satellited/latest/install.sh".format(
        r=region, i=internal)


def gateway_for(region, network):
    internal = "-internal" if network == "vpc" else ""
    return "{r}{i}.satellite.starops.aliyuncs.com:443".format(r=region, i=internal)


def check_environment(has_sudo=None):
    """Report local conditions only; never selects an installation mode."""
    paths = [shutil.which("satellited"), "/usr/local/bin/satellited",
             str(Path.home() / ".local" / "bin" / "satellited")]
    installed = next((path for path in paths if path and Path(path).is_file() and os.access(path, os.X_OK)), None)
    return {
        "system": platform.system(),
        "machine": platform.machine(),
        "current_user": os.environ.get("USER") or "unknown",
        "is_root": hasattr(os, "geteuid") and os.geteuid() == 0,
        "sudo_available": shutil.which("sudo") is not None if has_sudo is None else bool(has_sudo),
        "curl_available": shutil.which("curl") is not None,
        "satellited_path": installed,
        "selected_mode": None,
        "note": "Installation mode must be chosen by the Agent from purpose, existing install and authorization.",
    }


def read_token(path):
    text = read_small_text(path, credentials.MAX_CREDENTIALS_BYTES, "bind token")
    token = text.strip()
    if token.startswith("{"):
        try:
            record = json.loads(token)
            fields = record.get("fields", [])
            selected = [field for field in fields if isinstance(field, dict)
                        and field.get("path") in ("token", "satellite.token")]
            if record.get("command") != "get-satellite" or record.get("service") != "starops" or len(selected) != 1:
                raise ValueError("not a satellite token export")
            field = selected[0]
            token = field.get("value")
            if (field.get("server_masked") or not isinstance(token, str)
                    or token == output.REDACTED or re.fullmatch(r"\*+", token)):
                raise ValueError("token is unavailable")
            token = token.strip()
        except (ValueError, TypeError, AttributeError):
            raise ValueError("bind token export must contain one available get-satellite token") from None
    if not token:
        raise ValueError("bind token file is empty")
    if len(token) > 4096:
        raise ValueError("bind token file is too large")
    return token


def install_argv(mode, region, network, gateway, expect_account, enable_bash, bash_mode):
    argv = ["sudo", "-n"] if mode == "system" else []
    argv += ["sh", "{SCRIPT}", "install", "--region", region]
    if mode == "user":
        # The installer consumes --user to isolate an unprivileged install
        # when the same machine already has a system instance.
        argv += ["--user"]
    if network == "vpc":
        argv += ["--network", "vpc"]
    argv += ["--gateway", gateway, "--expect-account", expect_account, "--token-file", "-"]
    if enable_bash:
        argv += ["--enable-bash", "--bash-mode", bash_mode]
    return argv


def run_install(action, options, runner):
    mode = options.get("mode")
    if mode not in ("user", "system"):
        raise ValueError("--mode user|system is required; sudo availability does not choose it")
    if mode == "user" and hasattr(os, "geteuid") and os.geteuid() == 0:
        raise ValueError("user mode must not run as root; the official installer would choose a "
                         "system-level setup. Run as the intended unprivileged user.")
    region, _ = scope.normalize_region(options.get("region"))
    network = options.get("network", "public")
    if network not in ("public", "vpc"):
        raise ValueError("--network must be public or vpc")
    bash_mode = options.get("bash_mode", "hil")
    if bash_mode not in ("hil", "auto"):
        raise ValueError("--bash-mode must be hil or auto")
    expect_account = options.get("expect_account", "")
    if not re.fullmatch(r"[0-9]{5,32}", expect_account):
        raise ValueError("--expect-account must be the numeric Alibaba Cloud account ID")
    gateway = options.get("gateway") or gateway_for(region, network)
    if not re.fullmatch(r"[A-Za-z0-9.-]+:[0-9]{1,5}", gateway):
        raise ValueError("--gateway must be host:port")
    if not options.get("token_file"):
        raise ValueError("--token-file (Bind Token file) is required")
    expected_hash = options.get("installer_sha256")
    if expected_hash and not re.fullmatch(r"[a-fA-F0-9]{64}", expected_hash):
        raise ValueError("--installer-sha256 must be a 64-character SHA-256 digest")
    token = read_token(options["token_file"])
    url = download_url(region, network)
    handle, script = tempfile.mkstemp(prefix="satellited-install-", suffix=".sh")
    os.close(handle)
    try:
        fetched = runner.run(["curl", "-fsSL", url, "--proto", "=https", "--proto-redir", "=https", "-o", script], timeout=options.get("timeout", 120))
        if fetched.returncode:
            return output.failure(action, "download_failed",
                                  output.redact_text(fetched.stderr or "installer download failed", [token]),
                                  "Check machine network access to the OSS download address."), 2
        if expected_hash:
            with open(script, "rb") as stream:
                actual_hash = hashlib.sha256(stream.read()).hexdigest()
            if actual_hash != expected_hash.lower():
                return output.failure(action, "integrity_failed", "installer SHA-256 mismatch",
                                      "Obtain the expected hash from a trusted source; do not run this download."), 2
        argv = install_argv(mode, region, network, gateway, options["expect_account"],
                            options.get("enable_bash", False), bash_mode)
        argv = [script if part == "{SCRIPT}" else part for part in argv]
        raw = runner.run(argv, timeout=options.get("timeout", 600), stdin=token)
    finally:
        try:
            os.unlink(script)
        except OSError:
            pass
    shown = output.redact_text(" ".join(argv), [token])
    data = {"mode": mode, "region": region, "network": network, "gateway": gateway,
            "expect_account": options["expect_account"], "command": shown,
            "installer_integrity": "sha256_verified" if expected_hash else "unverified",
            "exit_code": raw.returncode,
            "output": output.redact_text(raw.stdout or raw.stderr, [token])[-2000:]}
    if raw.timed_out:
        return {"status": "unknown", "action": action, "data": data,
                "error": {"kind": "unknown", "message": "installer timed out; result unknown",
                          "suggestion": "Run satellited status on the machine before retrying."}}, 4
    if raw.returncode:
        return output.failure(action, "install_failed", data["output"] or "installer failed",
                              "Inspect the installer output and machine conditions."), 2
    data["note"] = ("Installer exited 0. Verify binding with satellited status and the console machine list; "
                    "this wrapper does not confirm cloud-side readiness.")
    return {"status": "ok", "action": action, "data": data}, 0


def run_service(action, options, runner):
    requested_mode = options.get("mode")
    if requested_mode not in ("user", "system"):
        raise ValueError("--mode user|system is required")
    status_argv = ["satellited", "status", "-json"]
    if options.get("data_dir"):
        status_argv += ["--data-dir", options["data_dir"]]
    raw_status = runner.run(status_argv, timeout=options.get("timeout", 60))
    try:
        snapshot = json.loads(raw_status.stdout)
    except (ValueError, TypeError):
        snapshot = None
    if raw_status.returncode or raw_status.timed_out or not isinstance(snapshot, dict):
        result = output.failure(action, "condition", "Unable to read structured local satellited status.",
                                "Verify the client supports status -json before operating the service.",
                                status="condition_required", condition="service_status_unavailable")
        return result, 5
    mode = snapshot.get("mode")
    if mode not in ("user", "system"):
        return output.failure(action, "condition", "satellited did not return a verifiable installation mode.",
                              "Do not infer installation from the requested mode; verify the local client and installation details first.",
                              status="condition_required", condition="installation_mode_unknown"), 5
    secrets = credentials.response_secrets({"sensitive_paths": []}, raw_status.stdout)
    data = output.redact_value(dict(snapshot, requested_mode=requested_mode,
                                    mode_matches=mode == requested_mode,
                                    command=" ".join(status_argv), exit_code=raw_status.returncode), secrets)
    if action == "status":
        if mode != requested_mode:
            data["note"] = "Actual installation mode differs from the requested mode; only the actual status was read, with no installation change or service operation."
        return {"status": "ok", "action": action, "data": data}, 0
    if mode != requested_mode or snapshot.get("installed") is False:
        condition = "installation_mode_mismatch" if mode != requested_mode else "installation_not_found"
        result = output.failure(action, "condition", "Actual installation does not meet the requirements for this service operation.",
                                "Verify the installation mode, data directory, and target first; do not switch modes automatically.",
                                status="condition_required", condition=condition, data=data)
        return result, 5
    argv = ["sudo", "-n"] if mode == "system" else []
    argv += ["satellited", action]
    raw = runner.run(argv, timeout=options.get("timeout", 60))
    data = {"mode": mode, "requested_mode": requested_mode, "mode_matches": True,
            "command": " ".join(argv), "exit_code": raw.returncode,
            "output": output.redact_text(raw.stdout or raw.stderr, secrets)[-2000:]}
    if raw.timed_out:
        return output.failure(action, "unknown", "Service operation timed out; the result is not confirmed.",
                              "Query the same client status again first; do not resend the service operation directly.",
                              status="unknown", data=data), 4
    if raw.returncode:
        return output.failure(action, "service_failed", data["output"] or "satellited failed",
                              "Check satellited installation and service manager.", data=data), 2
    return {"status": "ok", "action": action, "data": data}, 0


HELP_TEXT = """Usage: python3 scripts/starops.py resources satellited <action> [options]
Actions (on the target machine):
  check                       Report local environment; no automatic mode selection
  install | bind              --mode user|system [--region cn-beijing|ap-southeast-1]
                              --expect-account <ACCOUNT_ID> --token-file <BIND_TOKEN_FILE>
                              [--network public|vpc] [--gateway HOST:443]
                              [--enable-bash [--bash-mode hil|auto]] [--installer-sha256 HASH] [--timeout S]
  status                      --mode user|system [--data-dir DIR] [--timeout S]
  start | stop | restart      --mode user|system [--timeout S]
Scripts read binding tokens and pass --token-file -; never process arguments/output.
Region defaults to cn-beijing when omitted or not one of cn-beijing/ap-southeast-1; it drives download URL, gateway and installer argv.
system uses sudo; user does not. mode declares expectations; status reports actual mode/mismatches.
Service changes first read status -json; unknown/mismatched modes prevent changes.
Local actions check local conditions only. Before install/bind, use check --group satellited --command install|bind.
token-file accepts plain tokens or get-satellite private JSON; Agents do not read contents.
Downloads/redirects require HTTPS; installer-sha256 verifies install.sh only.
Without trusted hashes, installer and subsequent download integrity remain unverified.
Output: RESULT_JSON by default, same object with --json. See references/common/exit-codes.md."""


def dispatch(tokens, runner=None):
    runner = runner if runner is not None else CliRunner()
    # Entry switches are validated before the help shortcut so a bad value never prints help.
    reject_flag_values(tokens, ("--enable-bash", "--json", "--help", "-h"))
    if not tokens or any(token in ("--help", "-h") for token in tokens):
        print(HELP_TEXT)
        return None, 0
    action, rest = tokens[0], tokens[1:]
    if action not in ("check", "install", "bind", *SERVICE_ACTIONS):
        return output.failure(action, "unknown_action", "unknown satellited action",
                              "See resources satellited --help."), 2
    options, index = {}, 0
    valued = ("--mode", "--region", "--network", "--gateway", "--expect-account",
              "--token-file", "--bash-mode", "--timeout", "--data-dir", "--installer-sha256")
    while index < len(rest):
        token = rest[index]
        head, separator, inline = token.partition("=")
        if head == "--enable-bash":
            no_value_flag(head, separator)
            options["enable_bash"] = True
            index += 1
            continue
        if head == "--json":
            no_value_flag(head, separator)
            index += 1
            continue
        if head not in valued:
            raise ValueError("unknown satellited option: " + head)
        try:
            head, value, index = read_option(rest, index, allow_blank=(head == "--region"))
        except ValueError as error:
            return output.failure(action, "input_error", str(error), "See resources satellited --help."), 2
        key = head[2:].replace("-", "_")
        if key in options and options[key] != value:
            raise ValueError("conflicting values for " + head)
        options[key] = value
    if "timeout" in options:
        try:
            options["timeout"] = positive_seconds(options["timeout"])
        except ValueError as error:
            return output.failure(action, "input_error", str(error), "See resources satellited --help."), 2
    if "data_dir" in options and action != "status":
        return output.failure(action, "input_error", "--data-dir is supported only for status",
                              "Service mutations use the client-selected install and verify its mode."), 2
    if action == "check":
        return {"status": "ok", "action": "check", "data": check_environment()}, 0
    try:
        if action in ("install", "bind"):
            return run_install(action, options, runner)
        return run_service(action, options, runner)
    except ValueError as error:
        return output.failure(action, "input_error", str(error),
                              "See resources satellited --help."), 2