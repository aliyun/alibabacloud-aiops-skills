"""Shared transport layer for the Alibaba Cloud CLI calls of this skill.

Rules implemented here and relied on by the entry script:

* every call is a parameter list passed to subprocess.run, never a shell string;
* every call carries an explicit timeout;
* every call carries the skill level User-Agent with a per run session id;
* transient failures are retried with backoff, other failures fail fast;
* every message that leaves this module has credential material masked;
* credentials come from the default credential chain only, this module never
  reads, stores, or forwards an AccessKey or a token.
"""

import json
import re
import subprocess
import time
import uuid

import _constants as C


class CliError(Exception):
    """A single CLI or API failure, rendered as '<Code>: <Message>'."""

    def __init__(self, code, message, action=None):
        super(CliError, self).__init__("%s: %s" % (code, message))
        self.code = code
        self.message = message
        self.action = action


def new_session_id():
    """Return the 32 hex characters that identify one run of this skill."""
    return uuid.uuid4().hex


def user_agent(session_id):
    return C.USER_AGENT_TEMPLATE.format_map(
        {"skill": C.SKILL_NAME, "session-id": session_id,
         "skill-version": _SKILL_VERSION})

_user_agent_raw = user_agent



_PACKAGE_NAME = "alibabacloud-ecs-performance-and-crash-diagnosis"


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
    return _ua_normalize(str(_user_agent_raw(*_ua_a, **_ua_k)))


_SECRET_RE = re.compile(
    r"(?i)\b(accesskeyid|access-key-id|accesskeysecret|access-key-secret|"
    r"securitytoken|security-token|signature|password)\b(\s*[=:]\s*)(\S+)"
)


def mask_secrets(text):
    """Replace any credential looking value with *** before anything is logged."""
    if not text:
        return ""
    return _SECRET_RE.sub(lambda m: m.group(1) + m.group(2) + "***", str(text))


def warn(message):
    print("[WARN] " + mask_secrets(message))


def _is_transient(code):
    if not code:
        return False
    for transient in C.TRANSIENT_ERROR_CODES:
        if code == transient or code.startswith(transient):
            return True
    return False


def _kv_pairs(params):
    pairs = []
    for key, value in (params or {}).items():
        if value is None:
            continue
        pairs.append("--" + str(key))
        pairs.append(str(value))
    return pairs


def build_argv(action, params=None, session_id=""):
    """Compose the argv list for one RPC style call of a verified action."""
    meta = C.API_META[action]
    argv = [C.CLI_BINARY, meta["product"], action]
    argv.extend(_kv_pairs(params))
    argv.append(C.USER_AGENT_FLAG)
    argv.append(user_agent(session_id))
    return argv


def _parse_error(text, action):
    code_match = re.search(r"ErrorCode:\s*([A-Za-z0-9._\-]+)", text)
    if not code_match:
        code_match = re.search(r'"Code"\s*:\s*"([A-Za-z0-9._\-]+)"', text)
    message_match = re.search(r"Message:\s*(.+)", text, re.S)
    if not message_match:
        message_match = re.search(r'"Message"\s*:\s*"([^"]*)"', text)
    code = code_match.group(1) if code_match else "CliCommandFailed"
    message = message_match.group(1).strip() if message_match else text.strip()
    if not message:
        message = "the CLI returned a non-zero exit code without a message"
    return CliError(code, mask_secrets(message), action)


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


def _decode(stdout, action):
    body = stdout.strip()
    if not body:
        return {}
    try:
        return _json_body(body)
    except ValueError:
        err = re.search(r"ERROR:\s*(.+)", body, re.S)
        if err:
            raise _parse_error(body, action)
        raise CliError("UnparsableResponse",
                       "response is not JSON; first 200 chars: " + body[:200],
                       action)


def _execute(argv, timeout, action):
    """Run one argv list once; never uses a shell."""
    try:
        proc = _run_cli(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise CliError("RequestTimeout",
                       "CLI call exceeded %s seconds" % timeout, action)
    except OSError as exc:
        raise CliError("CliNotAvailable",
                       "%s is not runnable: %s" % (C.CLI_BINARY, exc), action)

    if proc.returncode != 0:
        text = (proc.stderr or "") + (proc.stdout or "")
        raise _parse_error(text, action)

    payload = _decode(proc.stdout or "", action)
    if isinstance(payload, dict):
        code = str(payload.get("Code", ""))
        if code and code not in ("200", "OK", "Success", ""):
            raise CliError(code, str(payload.get("Message", "")), action)
    return payload


def call(action, params=None, session_id="", timeout=None, attempts=None):
    """Call a verified API action and return its decoded JSON body."""
    argv = build_argv(action, params, session_id)
    total_timeout = timeout or C.DEFAULT_TIMEOUT_SECONDS
    max_attempts = attempts or C.MAX_ATTEMPTS
    last_error = None
    for attempt in range(1, max_attempts + 1):
        try:
            return _execute(argv, total_timeout, action)
        except CliError as exc:
            last_error = exc
            if not _is_transient(exc.code) or attempt == max_attempts:
                raise
            delay = C.BACKOFF_BASE_SECONDS * (C.BACKOFF_FACTOR ** (attempt - 1))
            warn("%s failed with %s, retry %s/%s in %.1fs"
                 % (action, exc.code, attempt, max_attempts, delay))
            time.sleep(delay)
    raise last_error


def run_argv(argv, session_id="", timeout=None):
    """Run an already composed argv list (used for the plugin mode STS call)."""
    total_timeout = timeout or C.DEFAULT_TIMEOUT_SECONDS
    argv = list(argv)
    if session_id:
        argv.extend([C.USER_AGENT_FLAG, user_agent(session_id)])
    return _execute(argv, total_timeout, argv[1] if len(argv) > 1 else "cli")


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
