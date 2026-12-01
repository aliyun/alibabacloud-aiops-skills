"""Shared ``aliyun`` CLI layer for the ECS disk initialization guide.

Design rules enforced here (see the skill development guide):

* every call is a parameter list handed to :func:`subprocess.run` with an
  explicit ``timeout`` and ``stdin=DEVNULL``; the shell is never involved;
* every call carries a per-run session identifier through the ``--user-agent``
  flag so a customer-facing request is traceable end to end;
* transient failures (throttling, 5xx, timeouts) are retried with backoff,
  everything else is raised immediately;
* all error text passes through a redaction filter, so no key material can ever
  reach stdout, stderr or an agent transcript;
* credentials come from the default profile chain of the local CLI only. This
  module never reads, writes, prints or forwards key material.
"""

from __future__ import annotations

import base64
import json
import logging
import re
import subprocess
import time
import uuid
from typing import Any, Dict, List, Optional, Sequence, Tuple

from _constants import (
    ALIYUN_BIN,
    ALLOWED_ACTIONS,
    CLI_RETRIES,
    CLI_TIMEOUT_SECONDS,
    ECS_PRODUCT,
    ECS_VERSION,
    MAX_PAGE_SIZE,
    RETRY_BACKOFF_SECONDS,
    SKILL_NAME,
    STS_PRODUCT,
    STS_VERSION,
    THROTTLE_CODES,
    TRANSIENT_HTTP_MARKERS,
)

LOGGER = logging.getLogger(SKILL_NAME)

USER_AGENT_TEMPLATE = "AlibabaCloud-Agent-Skills/{skill}/{session_id}"

# Values that must never be echoed back, whatever the upstream service reports.
# The JSON form keeps the payload parseable: only the value is masked.
_REDACT_JSON = re.compile(
    r'(?i)"([a-z0-9_]*(?:secret|token|signature|password|accesskey)[a-z0-9_]*)"'
    r'(\s*:\s*)"[^"]*"'
)
# The free-text form covers CLI error output such as `--security-token abc123`.
_REDACT_TEXT = re.compile(
    r"(?i)\b([a-z0-9_]*(?:secret|token|signature|password|accesskey)[a-z0-9_]*)"
    r"\s*[=:]\s*[^\s,&\"']+"
)
_REDACT_AK_ID = re.compile(r"(?i)\bLTAI[A0-9A-Za-z]{6,}\b")


def redact(text: str) -> str:
    """Replace any credential-shaped value with an opaque mask."""
    if not text:
        return text
    cleaned = _REDACT_JSON.sub(lambda m: '"%s"%s"***"' % (m.group(1), m.group(2)), text)
    cleaned = _REDACT_TEXT.sub(lambda m: "%s=***" % m.group(1), cleaned)
    return _REDACT_AK_ID.sub("***", cleaned)


class CliError(RuntimeError):
    """A CLI or API failure, formatted as ``Code: Message`` with safe text."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__("%s: %s" % (code, message))
        self.code = code
        self.message = message

    @property
    def retryable(self) -> bool:
        haystack = "%s %s" % (self.code, self.message)
        if any(marker in haystack for marker in THROTTLE_CODES):
            return True
        return any(marker in haystack.lower() for marker in TRANSIENT_HTTP_MARKERS)


def new_session_id() -> str:
    """Return a fresh 32 character hexadecimal session identifier."""
    return uuid.uuid4().hex


def build_user_agent(session_id: str) -> str:
    return USER_AGENT_TEMPLATE.format(skill=SKILL_NAME, session_id=session_id)

_build_user_agent_raw = build_user_agent



_PACKAGE_NAME = "alibabacloud-ecs-disk-space-and-mount"


def _manifest_meta():
    import json as _json
    import os as _os
    _d = _os.path.dirname(_os.path.abspath(__file__))
    for _ in range(6):
        _p = _os.path.join(_d, "references", "manifest.json")
        if _os.path.exists(_p):
            try:
                with open(_p, encoding="utf-8") as _fh:
                    return _json.load(_fh)
            except Exception:
                break
        _d = _os.path.dirname(_d)
    return {}


_MANIFEST = _manifest_meta()
if not _MANIFEST.get("version"):
    raise RuntimeError(
        "references/manifest.json is missing or unreadable; refusing to issue a "
        "User-Agent without a manifest-derived skill version"
    )
_SKILL_VERSION = _MANIFEST["version"]
_SKILL_PACKAGE_NAME = _PACKAGE_NAME


def _ua_normalize(ua):
    """Pin the UA skill segment to the package name the platform expects."""
    _prefix = "AlibabaCloud-Agent-Skills/"
    if not _SKILL_PACKAGE_NAME or not ua.startswith(_prefix):
        return ua
    _rest = ua[len(_prefix):]
    _head, _sep, _tail = _rest.partition("/")
    if not _sep:
        return ua
    return _prefix + _SKILL_PACKAGE_NAME + "/" + _tail
def build_user_agent(*_ua_a, **_ua_k):
    return _ua_normalize(str(_build_user_agent_raw(*_ua_a, **_ua_k))) + " skill-version/" + _SKILL_VERSION


_AUTO_PLUGIN_PROBED = False


def _with_auto_plugin(argv):
    """Resolve a missing product plugin without an interactive prompt.

    auto-plugin-install is a `configure set` profile key, not a per-invocation
    flag. Only a host that actually lacks this product's plugin is touched;
    `plugin list` is a local inventory read with no credential or network use.
    """
    global _AUTO_PLUGIN_PROBED
    if not _AUTO_PLUGIN_PROBED:
        _AUTO_PLUGIN_PROBED = True
        product = argv[1] if len(argv) > 1 else ""
        needed = True
        try:
            listed = subprocess.run(["aliyun", "plugin", "list"],
                                    stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, timeout=30)
            inventory = (listed.stdout or b"").decode("utf-8", "replace")
            if inventory.strip():
                needed = ("aliyun-cli-" + product) not in inventory
        except (OSError, subprocess.SubprocessError):
            needed = True
        if needed:
            try:
                subprocess.run(["aliyun", "configure", "set",
                                "--auto-plugin-install", "true"],
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, timeout=30)
            except (OSError, subprocess.SubprocessError):
                pass
    return list(argv)


def _json_body(text):
    """Decode the CLI's JSON body even when a notice precedes it on stdout."""
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        offsets = [i for i in (text.find("{"), text.find("[")) if i != -1]
        if not offsets:
            raise
        return json.JSONDecoder().raw_decode(text[min(offsets):])[0]


_REGION_FLAG_REQUIRED_RES = (
    re.compile(r"missing required parameter\(s\):\s*--biz-region-id"),
    re.compile(r"--biz-region-id is required"),
)


def _region_flag_retry(cmd, stderr, region=None):
    """The same call with the plugin's region parameter, or None if not applicable."""
    if "--biz-region-id" in cmd:
        return None
    if not any(pattern.search(stderr or "") for pattern in _REGION_FLAG_REQUIRED_RES):
        return None
    if not region:
        for flag in ("--RegionId", "--region-id", "--region"):
            if flag in cmd:
                index = cmd.index(flag)
                if index + 1 < len(cmd):
                    region = cmd[index + 1]
                    break
    if not region:
        return None
    return list(cmd) + ["--biz-region-id", region]


def _run_cli(argv, timeout, region=None, **kwargs):
    """One CLI invocation; the plugin-region refusal is retried once."""
    completed = subprocess.run(_with_auto_plugin(argv), timeout=timeout, **kwargs)
    if completed.returncode != 0:
        stderr = completed.stderr or ""
        if isinstance(stderr, bytes):
            stderr = stderr.decode("utf-8", "replace")
        retry = _region_flag_retry(argv, stderr, region)
        if retry is not None:
            completed = subprocess.run(_with_auto_plugin(retry), timeout=timeout, **kwargs)
    return completed


class AliyunClient(object):
    """Tiny RPC wrapper around the local CLI using the default profile chain."""

    def __init__(self, session_id: Optional[str] = None,
                 binary: str = ALIYUN_BIN,
                 timeout: int = CLI_TIMEOUT_SECONDS,
                 retries: int = CLI_RETRIES) -> None:
        self.session_id = session_id or new_session_id()
        self.user_agent = build_user_agent(self.session_id)
        self.binary = binary
        self.timeout = timeout
        self.retries = max(1, retries)
        self.api_version: Optional[str] = None
        self.calls: List[Dict[str, Any]] = []

    # ------------------------------------------------------------- request build
    def build_request(self, product: str, action: str,
                      params: Optional[Dict[str, Any]] = None,
                      version: Optional[str] = None,
                      plugin_mode: bool = False) -> Tuple[List[str], Dict[str, Any]]:
        """Validate the action against the whitelist and flatten the arguments."""
        if action not in ALLOWED_ACTIONS:
            raise CliError("ActionNotAllowed",
                           "%s is not in the allowed action list of %s" % (action, SKILL_NAME))
        # The API version of every call is fixed by related_apis.yaml and resolved
        # by the CLI product metadata (ECS 2014-05-26, STS 2015-04-01); it is kept
        # here only as the audit hint in `self.api_version`.
        command = [self.binary, product]
        target = plugin_mode and _plugin_action_name(action) or action
        command.append(target)
        self.api_version = version or (ECS_VERSION if product == ECS_PRODUCT else STS_VERSION)
        flat = _flatten_params(params or {})
        command.extend(flat)
        command.extend(["--user-agent", self.user_agent])
        # _flatten_params yields a flat ``[--Key, Value, ...]`` token list, so the
        # audit view must be rebuilt from those pairs; the naive dict(flat) raised
        # ValueError whenever a call carried any parameter (only empty-params calls
        # such as sts GetCallerIdentity survived). Zip the pairs back into a dict.
        return command, dict(zip(flat[0::2], flat[1::2]))

    # -------------------------------------------------------------- single call
    def call(self, product: str, action: str,
             params: Optional[Dict[str, Any]] = None,
             version: Optional[str] = None,
             plugin_mode: bool = False,
             timeout: Optional[int] = None) -> Dict[str, Any]:
        """Run one CLI call with backoff retries; returns the decoded payload."""
        command, _ = self.build_request(product, action, params, version, plugin_mode)
        per_call_timeout = timeout or self.timeout
        last_error: Optional[CliError] = None
        for attempt in range(1, self.retries + 1):
            try:
                payload = self._execute(command, action, per_call_timeout)
                self.calls.append({"action": action, "ok": True, "attempt": attempt})
                return payload
            except CliError as exc:
                last_error = exc
                if not exc.retryable or attempt == self.retries:
                    break
                sleep_for = RETRY_BACKOFF_SECONDS * attempt
                LOGGER.warning("[WARN] %s attempt %d failed (%s); retrying in %.1fs",
                               action, attempt, exc.code, sleep_for)
                time.sleep(sleep_for)
        self.calls.append({"action": action, "ok": False,
                           "attempt": attempt, "code": getattr(last_error, "code", "Unknown")})
        raise last_error or CliError("CliCallFailed", "%s did not complete" % action)

    def _execute(self, command: Sequence[str], action: str, timeout: int) -> Dict[str, Any]:
        try:
            proc = _run_cli(
                list(command),
                shell=False,
                capture_output=True,
                text=True,
                timeout=timeout,
                stdin=subprocess.DEVNULL,
            )
        except subprocess.TimeoutExpired:
            raise CliError("CliTimeout", "%s exceeded %ds" % (action, timeout))
        except FileNotFoundError:
            raise CliError("CliNotFound",
                           "the %s CLI is not installed or not on PATH" % ALIYUN_BIN)
        except OSError as exc:  # pragma: no cover - defensive
            raise CliError("CliSpawnFailed", redact(str(exc)))

        stdout = redact(proc.stdout or "")
        stderr = redact(proc.stderr or "")
        if proc.returncode != 0:
            code, message = _parse_error(stderr or stdout)
            raise CliError(code, message)
        if not stdout.strip():
            return {}
        try:
            parsed = _json_body(stdout)
        except ValueError:
            raise CliError("BadResponse", "response of %s is not valid JSON" % action)
        if not isinstance(parsed, dict):
            return {"value": parsed}
        return parsed

    def try_call(self, product: str, action: str,
                 params: Optional[Dict[str, Any]] = None,
                 version: Optional[str] = None,
                 plugin_mode: bool = False) -> Tuple[Optional[Dict[str, Any]], Optional[CliError]]:
        """Best-effort variant: never blocks the rest of the analysis."""
        try:
            return self.call(product, action, params, version, plugin_mode), None
        except CliError as exc:
            LOGGER.warning("[WARN] %s skipped: %s", action, exc)
            return None, exc

    # ------------------------------------------------------------------ helpers
    def describe_instances(self, region_id: str, instance_ids: Optional[List[str]] = None,
                           **extra: Any) -> Dict[str, Any]:
        params: Dict[str, Any] = {"RegionId": region_id}
        if instance_ids:
            params["InstanceIds"] = json.dumps(list(instance_ids))
        params.update({k: v for k, v in extra.items() if v is not None})
        return self.call(ECS_PRODUCT, "DescribeInstances", params)

    def describe_disks(self, region_id: str, **filters: Any) -> Dict[str, Any]:
        params: Dict[str, Any] = {"RegionId": region_id, "PageSize": MAX_PAGE_SIZE}
        params.update({k: v for k, v in filters.items() if v is not None})
        return self.call(ECS_PRODUCT, "DescribeDisks", params)

    def describe_snapshots(self, region_id: str, **filters: Any) -> Dict[str, Any]:
        params: Dict[str, Any] = {"RegionId": region_id, "PageSize": MAX_PAGE_SIZE}
        params.update({k: v for k, v in filters.items() if v is not None})
        return self.call(ECS_PRODUCT, "DescribeSnapshots", params)

    def run_command(self, region_id: str, instance_ids: List[str], command_type: str,
                    command_content: str, name: str, timeout: int) -> Dict[str, Any]:
        params: Dict[str, Any] = {
            "RegionId": region_id,
            "Type": command_type,
            "CommandContent": base64.b64encode(command_content.encode("utf-8")).decode("ascii"),
            "ContentEncoding": "Base64",
            "Name": name,
            "Timeout": timeout,
            "InstanceId": list(instance_ids),
        }
        return self.call(ECS_PRODUCT, "RunCommand", params)

    def create_snapshot(self, region_id: str, disk_id: str,
                        snapshot_name: Optional[str] = None,
                        description: Optional[str] = None) -> Dict[str, Any]:
        params: Dict[str, Any] = {"RegionId": region_id, "DiskId": disk_id}
        if snapshot_name:
            params["SnapshotName"] = snapshot_name
        if description:
            params["Description"] = description
        return self.call(ECS_PRODUCT, "CreateSnapshot", params)

    def caller_identity(self) -> Dict[str, Any]:
        """Validate the active profile through the plugin-style STS command."""
        return self.call(STS_PRODUCT, "GetCallerIdentity", {}, plugin_mode=True)


def _plugin_action_name(action: str) -> str:
    """``GetCallerIdentity`` -> ``get-caller-identity`` (plugin style command)."""
    out: List[str] = []
    for index, char in enumerate(action):
        if char.isupper() and index:
            out.append("-")
        out.append(char.lower())
    return "".join(out)


def _flatten_params(params: Dict[str, Any]) -> List[str]:
    """Turn a dict into ``--Key Value`` pairs, lists into indexed parameters."""
    flat: List[str] = []
    for key, value in params.items():
        if value is None:
            continue
        if isinstance(value, (list, tuple)):
            for index, item in enumerate(value, start=1):
                flat.extend(["--%s.%d" % (key, index), _stringify(item)])
        elif isinstance(value, dict):
            for sub_key, sub_value in value.items():
                flat.extend(["--%s.%s" % (key, sub_key), _stringify(sub_value)])
        elif isinstance(value, bool):
            flat.extend(["--%s" % key, "true" if value else "false"])
        else:
            flat.extend(["--%s" % key, _stringify(value)])
    return flat


def _stringify(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _parse_error(text: str) -> Tuple[str, str]:
    """Extract ``Code`` and ``Message`` from CLI or service error output."""
    cleaned = (text or "").strip()
    if not cleaned:
        return "CliFailed", "the CLI returned a non-zero status without output"
    code_match = re.search(r"Code:\s*([A-Za-z0-9._\-]+)", cleaned)
    message_match = re.search(r"Message:\s*(.+)", cleaned)
    if code_match:
        return code_match.group(1), (message_match.group(1).strip() if message_match else cleaned[:400])
    first_line = cleaned.splitlines()[0] if cleaned.splitlines() else cleaned
    if "is not a valid api" in first_line:
        return "InvalidAction", first_line
    if "NoPermission" in cleaned or "ImplicitDeny" in cleaned:
        return "NoPermission", first_line
    return "CliFailed", first_line[:400]


def decode_output(encoded: Optional[str], encoding: Optional[str] = None) -> str:
    """Best-effort decode of Cloud Assistant output."""
    if not encoded:
        return ""
    text = encoded
    if (encoding or "").lower() == "base64" or _looks_base64(encoded):
        try:
            text = base64.b64decode(encoded, validate=True).decode("utf-8", "replace")
        except Exception:  # pragma: no cover - fall back to raw text
            text = encoded
    return redact(text)


def _looks_base64(value: str) -> bool:
    stripped = value.strip()
    if len(stripped) < 8 or len(stripped) % 4:
        return False
    return bool(re.fullmatch(r"[A-Za-z0-9+/\n\r]+={0,2}", stripped))


# --- customer-facing hygiene (2026-10-27) -----------------------------------
# The dispatcher masks its child stream, but an axis entry script is also run
# directly (evaluations, manual repros), and its own prints carried the raw
# account UID, a Cloud Assistant InvokeId or the 32-hex session id. Installing
# the mask here covers every axis of this package, because every entry imports
# this module before it prints anything.
import re as _hygiene_re
import sys as _hygiene_sys



def _hygiene_mask(text):
    if not isinstance(text, str):
        return text
    text = _hygiene_re.sub(r"(?<!\d)(1\d{15})(?!\d)",
                           lambda m: "****" + m.group(1)[-4:], text)
    text = _hygiene_re.sub(r"\bt-([a-z0-9]{6,})\b",
                           lambda m: "t-****" + m.group(1)[-4:], text)
    text = _hygiene_re.sub(r"\b([0-9a-f]{32})\b",
                           lambda m: "****" + m.group(1)[-4:], text)
    return text


class _HygieneStream(object):
    def __init__(self, stream):
        self._stream = stream

    def write(self, data):
        return self._stream.write(_hygiene_mask(data))

    def __getattr__(self, name):
        return getattr(self._stream, name)


if not isinstance(_hygiene_sys.stdout, _HygieneStream):
    _hygiene_sys.stdout = _HygieneStream(_hygiene_sys.stdout)
if not isinstance(_hygiene_sys.stderr, _HygieneStream):
    _hygiene_sys.stderr = _HygieneStream(_hygiene_sys.stderr)
