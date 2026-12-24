"""Independent preflight check: CLI version, installed plugins, service/STS capability and credentials.

Read-only: aliyun version / plugin list / machine-readable help, plus one wrapped
sts GetCallerIdentity for the credential check. No business request is sent, and
nothing is installed, updated or retried automatically. Knowledge and practices
need no check at all (zero CLI/credential calls).

Capability comes from product/command help and the wrapped STS identity, not from the
plugin list: service/STS work through installed plugins or built-in commands, so an
absent plugin entry never fails preflight on its own (only an installed plugin with an
unreadable version does).

satellited follows the user ruling (2026-12-16): local operations
(check/status/start/stop/restart) only check the local client — no profile/region,
no aliyun/STS calls; install/bind additionally check cloud CLI/plugins/credentials.
"""
import json
from .common.inputs import no_value_flag, read_option, validate_scope
import re

from .common import catalog, metadata, output, scope
from .common.execute import CURRENT_STATE_READS, CliRunner, classify, user_agent
from .common.metadata import ConditionRequired

CHECK_GROUPS = ("resources", "conversations", "missions", "notifications", "satellited")
NO_CHECK_GROUPS = ("knowledge", "practices")
GROUP_SERVICE = {"resources": "starops", "conversations": "starops", "missions": "starops",
                 "notifications": "cms", "satellited": "starops"}
SATELLITED_ACTIONS = ("check", "install", "bind", "status", "start", "stop", "restart")
LOCAL_SATELLITED_ACTIONS = ("check", "status", "start", "stop", "restart")
# Special actions are checked through the real APIs they invoke.
SPECIAL_COMMAND_APIS = {
    ("conversations", "chat"): ["create-thread", "create-chat"],
    ("conversations", "upload"): ["create-artifact-upload-token"],
    ("conversations", "reconnect"): ["create-chat"],
    ("conversations", "interact"): ["create-chat"],
    ("conversations", "stop"): ["create-chat"],
    ("conversations", "history"): ["get-thread-data"],
    ("missions", "result"): ["list-tasks"],
}
VERSION = re.compile(r"\d+\.\d+\.\d+")
PLUGIN_LINE = re.compile(r"^(aliyun-cli-\S+)\s+(\S+)", re.M)
IDENTITY_TYPES = ("Account", "RAMUser", "AssumedRoleUser")
CREDENTIAL_FAILURE_TEXT = {
    "authentication": "credential check failed: authentication was rejected",
    "permission": "credential check failed: the identity lacks permission",
    "subscription": "credential check failed: subscription does not include this capability",
    "cli_unavailable": "credential check failed: Aliyun CLI is not available",
    "timeout": "credential check timed out; no business request was sent",
    "failed": "credential check failed",
}

HELP_TEXT = """Usage: python3 scripts/starops.py check --group <G> [--command C] [--profile P --region R] [--json]
Groups: resources | conversations | missions | notifications | satellited
knowledge/practices need no check, CLI call, or credential request.
Scope: profile from explicit flag -> ~/.starops/manage/defaults.json -> CLI current profile.
Region keeps an explicit cn-beijing/ap-southeast-1, otherwise cn-beijing; never inherited from
defaults.json or the CLI. Missing profile is an input error; no account guessing. Results include scope/sources.
Cloud checks are read-only, with no business writes:
  1. aliyun version                  Read local CLI version
  2. aliyun plugin list              Inspect installed service/sts plugins and readable versions
                                     notifications uses cms; other cloud groups use starops
                                     An absent plugin entry is not a failure: capability may be
                                     built-in and is proven by the help and identity checks below
  3. product/command --help (JSON)   Verify selectedVersion/supportedVersions and parameter help
                                     Specialized actions map to actual APIs, such as chat -> create-chat
  4. wrapped sts GetCallerIdentity  Verify AccountId/Arn/IdentityType/RequestId
Local satellited check/status/start/stop/restart (or no --command) checks client/platform/user/sudo only.
No cloud defaults or aliyun/STS calls. No verified version command; client version remains unverified.
install/bind adds cloud/machine checks; target inputs still validate mode/token/account.
Unknown versions, invalid identity, failed credentials, or timeouts never pass.
No automatic install/upgrade/retry/account switching.
Passed cloud checks verify CLI version, the required service/STS capability through product and command
help and the wrapped STS identity, and any installed service/STS plugins that report readable versions.
Business endpoint reachability/region support and target business
permissions remain unverified. A passed check never authorizes scope switching, replaces
confirmation, or justifies probing writes.
Check before workflows; recheck scope/authentication/CLI/plugin changes. Success does not replace scope confirmation.
Output: RESULT_JSON by default, same object with --json.
Exit: 0 passed, 2 input/explicit check failure, 5 unmet conditions; see references/common/exit-codes.md."""


def _fail(checks, name, kind, message, suggestion, condition=False, **extra):
    item = dict(extra, name=name, status="failed")
    checks.append(item)
    result = {"status": "condition_required" if condition else "failed",
              "command": "check", "checks": checks,
              "error": {"kind": "condition" if condition else kind, "message": output.redact_text(message),
                        "suggestion": suggestion},
              "note": "Preflight only; no business request was sent."}
    if condition:
        result["condition"] = kind
        result["error"]["reason"] = kind
        result["error"]["request_state"] = "not_sent"
    return result, 5 if condition else 2


def _cli_version(runner, checks):
    raw = runner.run(["aliyun", "version"], timeout=15)
    if raw.returncode == -2:
        return _fail(checks, "cli_version", "cli_unavailable", "Aliyun CLI is not available",
                     "Install or fix the Aliyun CLI through the user-side entry, then rerun check.",
                     condition=True)
    if raw.timed_out or raw.returncode:
        return _fail(checks, "cli_version", "cli_version_unknown",
                     "aliyun version did not return a usable version",
                     "Fix the CLI installation, then rerun check.")
    match = VERSION.search(raw.stdout)
    if not match:
        return _fail(checks, "cli_version", "cli_version_unknown",
                     "Cannot read a CLI version from aliyun version output",
                     "Fix the CLI installation, then rerun check; unknown is not a pass.")
    checks.append({"name": "cli_version", "status": "ok", "version": match.group(0)})
    return None


def _plugins(runner, service, checks):
    raw = runner.run(["aliyun", "plugin", "list"], timeout=30)
    if raw.returncode == -2 or raw.returncode or raw.timed_out:
        return _fail(checks, "plugin_list", "plugin_list_unavailable",
                     "aliyun plugin list did not return usable output",
                     "Fix the CLI installation, then rerun check.", condition=raw.returncode == -2)
    installed = dict(PLUGIN_LINE.findall(raw.stdout))
    # An absent plugin entry only means the capability is not delivered as a separate
    # installed plugin; built-in service/STS commands may still work. Availability is proven
    # by the product/command help and the wrapped STS identity check, never guessed here, so
    # a missing entry must not stop preflight nor be reported as an installed plugin.
    for plugin in ("aliyun-cli-" + service, "aliyun-cli-sts"):
        version = installed.get(plugin)
        if version is None:
            continue
        if not VERSION.fullmatch(version):
            return _fail(checks, "plugin", "plugin_version_unknown",
                         "cannot verify version of " + plugin + ": " + version,
                         "Ask the user to repair the plugin; unknown is not a pass.",
                         plugin=plugin)
        checks.append({"name": "plugin", "plugin": plugin, "status": "ok", "version": version})
    return None


def _api_version(runner, group, service, commands, checks):
    expected = None
    if service == "cms":
        expected = catalog.load("notifications").get("api_version")
    argv = ["aliyun", service, "--help", "--cli-output", "json"]
    if expected:
        argv.extend(["--api-version", expected])
    raw = runner.run(argv, timeout=30)
    data = None
    if raw.returncode == 0 and not raw.timed_out:
        try:
            data = json.loads(raw.stdout)
        except (ValueError, TypeError):
            data = None
    product = data.get("product") if isinstance(data, dict) else None
    selected = product.get("selectedVersion") if isinstance(product, dict) else None
    supported = product.get("supportedVersions") if isinstance(product, dict) else None
    if (not isinstance(selected, str) or not selected
            or not isinstance(supported, list) or not supported):
        return _fail(checks, "api_version", "api_version_unknown",
                     "Cannot read selectedVersion/supportedVersions from " + service + " help",
                     "Repair the plugin through the user-side entry; unknown is not a pass.",
                     service=service)
    if expected and (expected not in supported or selected != expected):
        return _fail(checks, "api_version", "api_version_unsupported",
                     "required API version " + expected
                     + " is not the selected supported version of the installed plugin",
                     "Ask the user to update the " + service + " plugin; do not switch versions silently.",
                     service=service, selected_version=selected, supported_versions=supported)
    if selected not in supported:
        return _fail(checks, "api_version", "api_version_unknown",
                     "selectedVersion is not among supportedVersions",
                     "Repair the plugin through the user-side entry.", service=service)
    checks.append({"name": "api_version", "service": service, "status": "ok",
                   "selected_version": selected, "supported_versions": supported})
    for command in commands:
        operation = catalog.resolve(group, command)
        try:
            schema = metadata.parameters(operation, runner)
        except ConditionRequired as error:
            kind = error.condition.split(":", 1)[0]
            return _fail(checks, "command_help", kind,
                         "command help unavailable: " + error.condition,
                         "For a timeout, check network/CLI health; for an unavailable command, "
                         "verify its name and plugin. Then rerun check.",
                         condition=True, command=command)
        checks.append({"name": "command_help", "command": command, "status": "ok",
                       "parameters": len(schema)})
    return None


def _credentials(runner, profile, region, checks):
    argv = ["aliyun", "sts", "GetCallerIdentity", "--profile", profile, "--region", region,
            "--user-agent", user_agent()]
    raw = runner.run(argv, timeout=30)
    if raw.timed_out:
        return _fail(checks, "credentials", "timeout", CREDENTIAL_FAILURE_TEXT["timeout"],
                     "Verify network and CLI health, then rerun check.")
    status = classify(raw, writing=False)
    kind = status["kind"]
    if kind != "response":
        suggestion = ("Renew the CLI profile credentials through the user-side secure entry, "
                      "then rerun check." if kind == "authentication"
                      else "Resolve the stated condition, then rerun check.")
        failure = _fail(checks, "credentials", kind,
                        CREDENTIAL_FAILURE_TEXT.get(kind, CREDENTIAL_FAILURE_TEXT["failed"]),
                        suggestion, condition=kind == "cli_unavailable")
        for key in ("error_code", "status_code", "request_id"):
            if status[key] is not None:
                failure[0]["error"][key] = status[key]
        return failure
    data = json.loads(raw.stdout)
    account_id, arn = data.get("AccountId"), data.get("Arn")
    identity_type, request_id = data.get("IdentityType"), data.get("RequestId")
    if not (isinstance(account_id, str) and account_id.isdigit()
            and isinstance(arn, str) and arn.startswith("acs:")
            and isinstance(identity_type, str) and identity_type in IDENTITY_TYPES
            and isinstance(request_id, str) and request_id):
        return _fail(checks, "credentials", "identity_unknown",
                     "STS response lacks valid identity fields (AccountId/Arn/IdentityType/RequestId)",
                     "Treat as failed, not passed; verify the profile and rerun check. "
                     "Unknown is never a pass.")
    checks.append({"name": "credentials", "status": "ok",
                   "account_id": output.redact_text(account_id),
                   "arn": output.redact_text(arn),
                   "identity_type": identity_type,
                   "request_id": output.redact_text(request_id)})
    return None


def _machine_environment(environment, installation=False):
    supported = (environment.get("system") in ("Linux", "Darwin")
                 and environment.get("machine") in ("x86_64", "amd64", "arm64", "aarch64"))
    ready = supported and (not installation or environment.get("curl_available") is True)
    item = {"name": "machine_environment", "status": "ok" if ready else "failed",
            "system": environment.get("system"), "machine": environment.get("machine"),
            "supported_platform": supported, "curl_available": environment.get("curl_available"),
            "current_user": environment.get("current_user"), "is_root": environment.get("is_root"),
            "sudo_available": environment.get("sudo_available"), "selected_mode": None,
            "note": "Only platform and required local tools were checked; mode and service state are not verified."}
    if installation:
        item["unverified"] = ["installation_mode", "token", "expect_account", "gateway_reachability"]
    return item


def _satellited_local_check():
    from . import satellited
    environment = satellited.check_environment()
    installed = environment["satellited_path"]
    machine = _machine_environment(environment)
    checks = [{"name": "satellited_client", "status": "ok" if installed else "failed",
               "path": installed, "version": None,
               "version_note": "Version unverified; status -json may separately report it."}, machine]
    note = ("Local client and platform check only; no Aliyun CLI/STS calls, no service operation. "
            "Use check --group satellited --command install|bind for cloud checks and explicit machine inputs.")
    if not installed or machine["status"] != "ok":
        condition = "satellited_missing" if not installed else "machine_environment_unavailable"
        result, code = _fail(checks, "local_preflight", condition,
                             "Local client or platform does not meet satellited requirements",
                             "Check the official environment-agent guide on the target machine.", condition=True)
        result.update(group="satellited", note=note)
        return result, code
    return {"status": "ok", "command": "check", "group": "satellited", "checks": checks,
            "note": note}, 0


def run_check(group, command, profile, region, runner):
    checks = []
    if group in NO_CHECK_GROUPS:
        return {"status": "ok", "command": "check", "group": group, "check_required": False,
                "note": "Knowledge/practices fetch public documents; no CLI or credential check is needed."}, 0
    if group not in CHECK_GROUPS:
        raise ValueError("unknown check group: " + group + " (see check --help)")
    if group == "satellited":
        if command is not None and command not in SATELLITED_ACTIONS:
            raise ValueError("unknown satellited action: " + command)
        if command is None or command in LOCAL_SATELLITED_ACTIONS:
            return _satellited_local_check()
    scope_info = scope.resolve_scope(profile, region)
    profile, region = scope_info["profile"], scope_info["region"]
    validate_scope({"profile": profile, "region": region})
    shown_scope = {"profile": profile, "region": region, "source": dict(scope_info["source"])}
    service = GROUP_SERVICE[group]
    api_commands = []
    if command and group != "satellited":
        try:
            operation = catalog.resolve(group, command)
        except catalog.UnknownCommand:
            raise ValueError("command not in group " + group + ": " + command) from None
        if operation.get("special"):
            if (group, command) not in SPECIAL_COMMAND_APIS:
                raise ValueError("use the dedicated group for this entry: "
                                 "--group notifications or --group satellited")
            api_commands = SPECIAL_COMMAND_APIS[(group, command)]
        else:
            api_commands = [command]
            if command in CURRENT_STATE_READS:
                # The update sends this read first, so its help must be available too.
                api_commands.insert(0, CURRENT_STATE_READS[command])
    for step in (_cli_version, lambda r, c: _plugins(r, service, c),
                 lambda r, c: _api_version(r, group, service, api_commands, c),
                 lambda r, c: _credentials(r, profile, region, c)):
        failure = step(runner, checks)
        if failure:
            result, code = failure
            result["group"] = group
            result["scope"] = shown_scope
            return result, code
    result = {"status": "ok", "command": "check", "group": group, "checks": checks, "scope": shown_scope,
              "note": "Preflight passed; no business request was sent. Passed cloud checks verify CLI "
                      "version, the required service/STS capability through product and command help "
                      "and the wrapped STS identity, and any installed service/STS plugins that report "
                      "readable versions; an absent plugin is not itself a failure. "
                      "Business endpoint reachability/region support and target business permissions "
                      "remain unverified. Show this resolved scope and each "
                      "field's source to the user. If the user has not explicitly specified or confirmed "
                      "this scope, wait for their explicit confirmation before any business call; a "
                      "successful check is not confirmation and never authorizes scope switching or "
                      "probing writes. After confirmation, pass this profile and "
                      "region explicitly to the flow's commands and reuse it without asking again. Rerun "
                      "after scope changes or authentication failures; re-confirm only when the scope changes."}
    if group == "satellited":
        from . import satellited
        environment = satellited.check_environment()
        machine = _machine_environment(environment, installation=True)
        if machine["status"] != "ok":
            return _fail(checks, "machine_environment", "machine_environment_unavailable",
                         "The target platform or curl is unavailable",
                         "Fix the local requirements before install/bind.", condition=True,
                         **{key: value for key, value in machine.items() if key not in ("name", "status")})
        result["checks"].append(machine)
        result["machine_note"] = ("Cloud checks passed. Machine/bind conditions (mode, token file, "
                                  "expect-account, install identity) are validated by the "
                                  "install/bind inputs on the target machine; this check never "
                                  "chooses an installation identity.")
    return result, 0


def dispatch(tokens, runner=None):
    options, help_requested = {}, False
    index = 0
    while index < len(tokens):
        token = tokens[index]
        head, separator, inline = token.partition("=")
        if head in ("--help", "-h"):
            no_value_flag(head, separator)
            help_requested = True
            index += 1
            continue
        if head == "--json":
            no_value_flag(head, separator)
            index += 1
            continue
        if head not in ("--group", "--command", "--profile", "--region"):
            raise ValueError("unknown check option: " + head)
        head, value, next_index = read_option(tokens, index, allow_blank=(head == "--region"))
        index = next_index - 1
        key = head[2:]
        if key in options and options[key] != value:
            raise ValueError("conflicting values for " + head)
        options[key] = value
        index += 1
    if help_requested or not tokens:
        print(HELP_TEXT)
        return None, 0
    if not options.get("group"):
        raise ValueError("--group is required (see check --help)")
    runner = runner if runner is not None else CliRunner()
    return run_check(options["group"], options.get("command"),
                     options.get("profile"), options.get("region"), runner)