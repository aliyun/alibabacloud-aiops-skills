"""Shared transport layer for the ``aliyun`` CLI used by this skill.

Contract implemented here:
  * every invocation is a parameter list (never ``shell=True``) with its own
    ``timeout`` and ``stdin=DEVNULL``;
  * every invocation carries ``--user-agent`` built from a per-process
    ``uuid4().hex`` session id, so calls are attributable to one skill run;
  * transient failures (throttling / 5xx / timeout) are retried with backoff,
    everything else raises immediately;
  * all stderr / message text is credential-masked before it leaves this module;
  * only the default CLI credential chain is used - this module never reads,
    writes, prints or forwards an AccessKey pair or a security token.
"""

import json
import re
import subprocess
import sys
import time
import uuid

import _constants as C

_SESSION_ID = uuid.uuid4().hex

_ERROR_CODE_RE = re.compile(
    r"(?:ErrorCode|\"Code\")\s*[:=]\s*\"?([A-Za-z0-9._-]+)\"?"
)
_NOT_A_VALID_API_RE = re.compile(r"is not a valid api", re.IGNORECASE)

_SECRET_RE = re.compile(
    r"(?i)\b(accesskeyid|accesskeysecret|access-key-id|access-key-secret|secret-key|"
    r"security-token|securitytoken|x-acs-signature|signature|password|token|bearer)"
    r"([\"']?\s*[:=]\s*[\"']?)([^\"'&,;\s]+)"
)


def session_id():
    """32-char hex id shared by every CLI call of one skill run."""
    return _SESSION_ID


def user_agent():
    return (C.USER_AGENT_TEMPLATE
            .replace("{skill}", C.SKILL_NAME)
            .replace("{session-id}", _SESSION_ID))

_user_agent_raw = user_agent



_PACKAGE_NAME = "alibabacloud-ecs-api-integration-troubleshooting"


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


def mask_secret(text):
    """Replace credential-looking values with ``***`` in any outbound text."""
    if not isinstance(text, str):
        return text
    return _SECRET_RE.sub(lambda m: m.group(1) + m.group(2) + "***", text)


def warn(message):
    """Non-fatal step failure: report the masked line to stderr, caller continues."""
    sys.stderr.write(mask_secret("[WARN] " + str(message)).rstrip("\n") + "\n")


class CliError(Exception):
    """``Code: Message`` wrapper around a failed CLI call."""

    def __init__(self, code, message=""):
        self.code = mask_secret(str(code))
        self.message = mask_secret(str(message))
        Exception.__init__(self, "%s: %s" % (self.code, self.message))

    @property
    def is_transient(self):
        return self.code in C.RETRYABLE_ERROR_CODES


def _extract_code(stderr_text, stdout_text):
    for blob in (stderr_text, stdout_text):
        match = _ERROR_CODE_RE.search(blob or "")
        if match:
            return match.group(1)
    return ""


def _is_retryable(code, stderr_text):
    if code and code in C.RETRYABLE_ERROR_CODES:
        return True
    lowered = (stderr_text or "").lower()
    for needle in ("throttling", "serviceunavailable", "internalerror",
                   "timed out", "connection reset"):
        if needle in lowered:
            return True
    return False


def _execute(args, timeout):
    """Run one CLI call, retrying transient failures with exponential backoff."""
    last_error = None
    for attempt in range(1, C.MAX_ATTEMPTS + 1):
        try:
            proc = subprocess.run(
                args,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=timeout,
                stdin=subprocess.DEVNULL,
                encoding="utf-8",
                errors="replace",
            )
        except subprocess.TimeoutExpired:
            last_error = CliError("Timeout", "aliyun CLI call timed out after %ss" % timeout)
        except OSError as exc:
            # CLI missing / not executable is never transient.
            raise CliError("CliUnavailable", mask_secret(str(exc)))
        else:
            if proc.returncode == 0:
                return proc.stdout or ""
            stderr_text = proc.stderr or ""
            code = _extract_code(stderr_text, proc.stdout) or "CliCommandFailed"
            if _NOT_A_VALID_API_RE.search(stderr_text):
                code = "InvalidApiOrParameter"
            last_error = CliError(code, stderr_text.strip() or (proc.stdout or "").strip())
            if not _is_retryable(code, stderr_text):
                raise last_error
        if attempt < C.MAX_ATTEMPTS:
            time.sleep(C.RETRY_BASE_DELAY_SEC * (2 ** (attempt - 1)))
    raise last_error


def _flatten(params):
    """``[(key, value)]`` / ``dict`` -> CLI ``--key value`` list.

    Sequence values expand into RPC repetition indexes (``InstanceId.1``), which
    is how the ECS RPC APIs express array parameters.
    """
    args = []
    items = params.items() if isinstance(params, dict) else list(params or [])
    for key, value in items:
        if value is None:
            continue
        if isinstance(value, (list, tuple)):
            for index, element in enumerate(value, start=1):
                args.extend(["--%s.%d" % (key, index), str(element)])
            continue
        args.extend(["--" + key, str(value)])
    return args


def call_ecs(action, params=None, timeout=C.DEFAULT_TIMEOUT_SEC):
    """Call one read-only ECS action and return the parsed JSON response."""
    if action not in C.READ_ONLY_ACTIONS:
        raise CliError("PolicyViolation", "action %s is outside the read-only whitelist" % action)
    args = [C.CLI_BIN, C.ECS_PRODUCT, action]
    args.extend(_flatten(params))
    args.extend(["--user-agent", user_agent()])
    raw = _execute(args, timeout)
    return _parse(raw, action)


def call_sts(timeout=C.DEFAULT_TIMEOUT_SEC):
    """Echo the effective identity of the default credential chain."""
    args = [C.CLI_BIN, C.STS_PRODUCT, C.STS_CALLER_IDENTITY_COMMAND]
    args.extend(["--user-agent", user_agent()])
    raw = _execute(args, timeout)
    return _parse(raw, C.STS_CALLER_IDENTITY_COMMAND)


def _parse(raw, label):
    text = (raw or "").strip()
    if not text:
        raise CliError("EmptyResponse", "aliyun CLI returned no body for %s" % label)
    try:
        return json.loads(text)
    except ValueError:
        raise CliError("InvalidResponse", mask_secret(text)[:400])


__all__ = [
    "CliError",
    "call_ecs",
    "call_sts",
    "mask_secret",
    "session_id",
    "user_agent",
    "warn",
]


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
