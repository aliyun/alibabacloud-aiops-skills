"""Shared aliyun-CLI layer for this skill.

Design rules implemented here:
- Every external call goes through subprocess.run with an explicit timeout
  (argv parameter list form only; shell interpretation is never used).
- Each run generates one 32-hex session_id (uuid.uuid4().hex) and attaches
  --user-agent <UA_TEMPLATE> to EVERY CLI invocation (observability).
- Transient errors (throttling / 5xx / timeout) retry with backoff; other
  errors raise immediately.
- Credential masking on all stderr/error text. This module never reads,
  prints, or transmits any access key or secret: credentials come only from
  the aliyun CLI default credential chain configured by the customer.
- CliError carries "Code: Message" and failures are surfaced as [WARN]
  by callers, which then continue in degraded mode.
- ABSOLUTE PROHIBITION: only actions in READ_ONLY_ACTION_WHITELIST can be
  invoked through this layer; anything else raises ValueError. No mutating
  API call can be produced by this skill, including scripts written out for
  a human to run.
"""

import json
import re
import subprocess
import time
import uuid

from _constants import (
    ALIYUN_BIN,
    CLI_TIMEOUT_SECONDS,
    READ_ONLY_ACTION_WHITELIST,
    RETRY_BACKOFF_BASE_SECONDS,
    RETRY_MAX_ATTEMPTS,
    RETRYABLE_MARKERS,
    SKILL_NAME,
    UA_PREFIX,
    UA_TEMPLATE,
)


def new_session_id():
    """Return a fresh 32-hex session identifier for this run."""
    return uuid.uuid4().hex


def build_user_agent(session_id):
    """Observability User-Agent, e.g. AlibabaCloud-Agent-Skills/<skill>/<id>."""
    return UA_TEMPLATE.format(prefix=UA_PREFIX, skill_name=SKILL_NAME,
                              session_id=session_id)

_build_user_agent_raw = build_user_agent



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
def build_user_agent(*_ua_a, **_ua_k):
    return _ua_normalize(str(_build_user_agent_raw(*_ua_a, **_ua_k))) + " skill-version/" + _SKILL_VERSION


class CliError(Exception):
    """CLI/API failure with a parseable 'Code: Message' string."""

    def __init__(self, code, message):
        self.code = code or "CliUnknown"
        self.message = message or ""
        super().__init__("%s: %s" % (self.code, self.message))


# Mask anything that could look like a credential in error text.
_SECRET_PATTERNS = (
    (re.compile(r"(AccessKeyId=)[^&\s\"']+", re.IGNORECASE), r"\1***"),
    (re.compile(r"(SecurityToken=)[^&\s\"']+", re.IGNORECASE), r"\1***"),
    (re.compile(r"(Signature=)[^&\s\"']+", re.IGNORECASE), r"\1***"),
    (re.compile(r"(SignatureNonce=)[^&\s\"']+", re.IGNORECASE), r"\1***"),
)


def mask_secrets(text):
    if not text:
        return ""
    out = text
    for pattern, repl in _SECRET_PATTERNS:
        out = pattern.sub(repl, out)
    return out.strip()


def _extract_error_code(blob):
    match = re.search(r"Code:\s*([A-Za-z0-9._-]+)", blob)
    if match:
        return match.group(1)
    match = re.search(r'"Code"\s*:\s*"([^"]+)"', blob)
    if match:
        return match.group(1)
    return ""


def _is_retryable(code, blob):
    if code and any(marker.lower() in code.lower() for marker in RETRYABLE_MARKERS):
        return True
    return any(marker.lower() in blob.lower() for marker in RETRYABLE_MARKERS)


def _canonical(action):
    return action.replace("-", "").lower()


def run_aliyun(product, action, params=None, timeout=CLI_TIMEOUT_SECONDS,
               session_id=None, user_agent=None):
    """Invoke one read-only aliyun CLI action and return parsed JSON.

    ECS (RPC product) actions keep PascalCase (DescribeInstances); the sts
    product is invoked in plugin mode with the lowercase-hyphen name
    (get-caller-identity). Both forms normalize to the same canonical
    whitelist entry.
    """
    if _canonical(action) not in {_canonical(a) for a in READ_ONLY_ACTION_WHITELIST}:
        raise ValueError(
            "refused non-whitelisted action %r: this skill is read-only and "
            "may only call %s" % (action, ", ".join(READ_ONLY_ACTION_WHITELIST))
        )
    if user_agent is None:
        user_agent = build_user_agent(session_id or new_session_id())

    cmd = [ALIYUN_BIN, product, action, "--user-agent", user_agent]
    for key, value in (params or {}).items():
        if value is None:
            continue
        cmd.extend(["--%s" % key, str(value)])

    last_error = None
    for attempt in range(RETRY_MAX_ATTEMPTS):
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
                stdin=subprocess.DEVNULL,
            )
        except subprocess.TimeoutExpired:
            last_error = CliError("CliTimeout",
                                  "CLI call exceeded %ss (attempt %d/%d)"
                                  % (timeout, attempt + 1, RETRY_MAX_ATTEMPTS))
            time.sleep(RETRY_BACKOFF_BASE_SECONDS * (2 ** attempt))
            continue

        stdout = (proc.stdout or "").strip()
        stderr = mask_secrets(proc.stderr or "")
        if proc.returncode == 0 and stdout:
            try:
                return json.loads(stdout)
            except json.JSONDecodeError:
                raise CliError("BadJson", "CLI returned non-JSON output")
        if proc.returncode == 0:
            return {}

        blob = stderr or stdout
        code = _extract_error_code(blob)
        err = CliError(code or "CliExit%d" % proc.returncode, blob[:800])
        if _is_retryable(err.code, blob) and attempt < RETRY_MAX_ATTEMPTS - 1:
            last_error = err
            time.sleep(RETRY_BACKOFF_BASE_SECONDS * (2 ** attempt))
            continue
        raise err
    raise last_error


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
