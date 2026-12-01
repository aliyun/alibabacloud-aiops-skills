"""Shared aliyun-CLI layer for the ECS AccessKey-leak forensics skill.

Design rules (KB 01 / KB 04):
  * every cloud call is a parameter-list subprocess.run() -- never shell=True;
  * a per-call timeout is always set (KB 7.6.1);
  * one 32-hex session id is generated per process and attached to EVERY call via
    --user-agent, so all traffic is attributable to this skill (KB SA-2.11);
  * credentials are never read or handled here -- the default credential chain is
    used; every message that leaves this module is scrubbed of secret material
    (KB SA-2.12);
  * auth-denial outcomes are surfaced with the literals NoPermission / ImplicitDeny
    (KB E34), never with any other authorization word.
"""

import json
import os
import re
import subprocess
import sys
import time
import uuid

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from _constants import (  # noqa: E402
    UA_TEMPLATE,
    SKILL_NAME,
    DEFAULT_TIMEOUT,
    MAX_ATTEMPTS,
    RETRY_BACKOFF,
    THROTTLE_CODES,
    TRANSIENT_CODES,
    ALLOWED_ACTIONS,
    LINUX_ALLOWED_EXEC,
    WINDOWS_ALLOWED_EXEC,
    SHELL_METACHARS,
    RUNCOMMAND_TYPE,
)

# One session id per process, reused for every call in this run.
SESSION_ID = uuid.uuid4().hex


def user_agent():
    """Return the observability User-Agent string for this run."""
    return UA_TEMPLATE.format(skill=SKILL_NAME, session_id=SESSION_ID)

_user_agent_raw = user_agent



_PACKAGE_NAME = "alibabacloud-ecs-security-audit-and-intrusion-response"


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
def user_agent(*_ua_a, **_ua_k):
    return _ua_normalize(str(_user_agent_raw(*_ua_a, **_ua_k))) + " skill-version/" + _SKILL_VERSION


# --- secret scrubbing ---------------------------------------------------------

_KV_SECRET_RE = re.compile(
    r"(?i)\b(accesskeyid|accesskeysecret|securitytoken|signature|password)\b(\s*[:=]\s*)([^,\s&\"'}]+)"
)
# URL-query / JSON form where the secret name may be embedded without a word
# boundary (e.g. an OSS pre-signed report URL carried inside a Cloud Assistant
# invocation's Parameters: `...&OSSAccessKeyId=STS.xxx&Signature=xxx&security-token=CAISxxx`),
# or hyphenated (`security-token`). Without this, arbitrary echoed Parameters leak
# live temporary credentials.
_URL_SECRET_RE = re.compile(
    r"(?i)(ossaccesskeyid|accesskeyid|access_key_id|security-token|security_token"
    r"|x-acs-signature[^=]*|signature|password)([=:]+)([^\s&,\"'\\]+)"
)
# JSON member form `"AccessKeySecret": "value"` (quoted key + quoted value), which
# is what a json.dumps serialisation of an API payload looks like.
_JSON_SECRET_RE = re.compile(
    r"(?i)(\"(?:access_?key_?id|access_?key_?secret|security_?token|password|signature)\")"
    r"(\s*:\s*\")([^\"]*)(\")"
)
_AKID_RE = re.compile(r"LTAI[A-Za-z0-9]{4,}")
_PHONE_RE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")


def mask_secrets(text):
    """Redact credential material from any text before it is printed or raised."""
    if not text:
        return ""
    out = str(text)
    out = _KV_SECRET_RE.sub(lambda m: "%s%s***" % (m.group(1), m.group(2)), out)
    out = _JSON_SECRET_RE.sub(lambda m: "%s%s***%s" % (m.group(1), m.group(2), m.group(4)), out)
    out = _URL_SECRET_RE.sub(lambda m: "%s%s***" % (m.group(1), m.group(2)), out)
    out = _AKID_RE.sub("LTAI****", out)
    out = _PHONE_RE.sub("***", out)
    return out


def short_access_key(value):
    """Return a masked AK id keeping only a short prefix and suffix."""
    v = str(value or "")
    if len(v) <= 9:
        return (v[:3] + "****") if v else ""
    return "%s****%s" % (v[:6], v[-3:])


# --- error type ---------------------------------------------------------------


class CliError(Exception):
    """A failed cloud call, carrying an error code and a scrubbed message."""

    def __init__(self, code, message):
        self.code = code or "CliError"
        self.message = mask_secrets(message)
        super().__init__("%s: %s" % (self.code, self.message))


_CODE_RES = (
    re.compile(r"ErrorCode:\s*([A-Za-z0-9._\-]+)"),
    re.compile(r"\"Code\"\s*:\s*\"([A-Za-z0-9._\-]+)\""),
    re.compile(r"\bCode:\s*([A-Za-z0-9._\-]+)"),
)
_HTTP_RES = (
    re.compile(r"HTTP Status Code:\s*(\d+)"),
    re.compile(r"\bstatus\s*code\s*:?\s*(\d{3})"),
)


def _extract_code(text):
    for rx in _CODE_RES:
        m = rx.search(text)
        if m:
            return m.group(1)
    return ""


def _extract_http(text):
    for rx in _HTTP_RES:
        m = rx.search(text)
        if m:
            try:
                return int(m.group(1))
            except ValueError:
                return None
    return None


def is_transient(code_int, err_text):
    if code_int in (429, 500, 502, 503, 504):
        return True
    for token in THROTTLE_CODES + TRANSIENT_CODES:
        if token in err_text:
            return True
    low = err_text.lower()
    return "timed out" in low or "timeout" in low or "connection reset" in low


# --- core invocation ----------------------------------------------------------


def run_aliyun(cli_args, timeout=DEFAULT_TIMEOUT):
    """Run one aliyun CLI call as an argument list; retry only transient errors.

    Returns stdout on success. Raises CliError for a non-transient failure or
    after retries are exhausted. The observability --user-agent is always added.
    """
    cmd = ["aliyun"] + [str(a) for a in cli_args] + ["--user-agent", user_agent()]
    last_err = ""
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            proc = subprocess.run(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
                timeout=timeout,
                text=True,
            )
        except subprocess.TimeoutExpired:
            last_err = "the cloud call timed out"
        except OSError as exc:  # e.g. aliyun not installed
            raise CliError("CliUnavailable", "%s -- install/configure the aliyun CLI" % exc)
        else:
            if proc.returncode == 0:
                return proc.stdout or ""
            last_err = (proc.stderr or proc.stdout or "").strip()
            code = _extract_code(last_err)
            if not is_transient(_extract_http(last_err), last_err):
                raise CliError(code or "CliError", last_err)
        if attempt < MAX_ATTEMPTS:
            time.sleep(RETRY_BACKOFF ** attempt)
    raise CliError("RetryExhausted", last_err or "the cloud call failed after retries")


def _parse_json(raw):
    text = (raw or "").strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except ValueError:
        start = text.find("{")
        if start >= 0:
            try:
                return json.loads(text[start:])
            except ValueError:
                pass
        raise CliError("BadResponse", "could not parse the CLI JSON response")


def rpc(product, action, params=None, timeout=DEFAULT_TIMEOUT):
    """Invoke an RPC-style (PascalCase action) call and return parsed JSON."""
    args = [product, action]
    for key, value in (params or {}).items():
        if value is None:
            continue
        if isinstance(value, (list, tuple)):
            for idx, item in enumerate(value, start=1):
                args += ["--%s.%d" % (key, idx), str(item)]
        else:
            args += ["--%s" % key, str(value)]
    return _parse_json(run_aliyun(args, timeout=timeout))


def call(action, params=None, timeout=DEFAULT_TIMEOUT):
    """Whitelist-guarded ECS call. Refuses any action outside ALLOWED_ACTIONS."""
    if action not in ALLOWED_ACTIONS:
        raise CliError("ActionNotAllowed", "action %r is not in the skill whitelist" % action)
    return rpc("ecs", action, params, timeout=timeout)


def get_caller_identity():
    """Resolve the calling identity (STS, plugin mode, lowercase-hyphen action)."""
    return _parse_json(run_aliyun(["sts", "GetCallerIdentity"]))


# --- guest command whitelist --------------------------------------------------


def validate_guest_command(command, os_type="linux"):
    """Return (allowed, reason) for a proposed inspection-only guest command.

    Only a single whitelisted executable is allowed; any shell composition,
    redirection, or non-whitelisted binary is refused.
    """
    cmd = (command or "").strip()
    if not cmd:
        return False, "empty command"
    for meta in SHELL_METACHARS:
        if meta in cmd:
            return False, "shell metacharacter %r is not allowed (single command only)" % meta
    first = cmd.split()[0]
    base = first.split("/")[-1].lower()
    allowed = WINDOWS_ALLOWED_EXEC if str(os_type).lower().startswith("win") else LINUX_ALLOWED_EXEC
    if base not in allowed:
        return False, "%r is not an inspection-only whitelisted command" % first
    return True, "allowed"


def runcommand_params(region, instance_ids, command, os_type="linux"):
    """Build RunCommand params for ONE whitelisted inspection command (no execution)."""
    ids = list(instance_ids or [])
    return {
        "RegionId": region,
        "Type": RUNCOMMAND_TYPE.get("windows" if str(os_type).lower().startswith("win") else "linux"),
        "CommandContent": command,
        "InstanceId": ids,
    }


def emit_status(status, next_action, stream=sys.stdout):
    """Append the machine-parseable output contract."""
    stream.write("STATUS: %s\n" % status)
    stream.write("NEXT_ACTION: %s\n" % next_action)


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
