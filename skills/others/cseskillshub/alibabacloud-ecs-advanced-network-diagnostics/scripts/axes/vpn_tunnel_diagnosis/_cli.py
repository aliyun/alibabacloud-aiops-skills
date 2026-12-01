"""Shared transport layer for every provider call made by this skill.

Design rules, all enforced here so no caller can forget them:

* One argv list per call, executed with ``subprocess.run`` and ``shell=False``.
  Commands are never built by string concatenation and never passed to a shell.
* Every call gets ``--user-agent AlibabaCloud-Agent-Skills/<skill>/<session-id>``
  where the session id is generated once per skill run.
* Every call has its own timeout, so a hung request cannot stall a diagnosis.
* Transient failures (throttling, 5xx-like service errors, timeouts) are retried
  with jittered exponential backoff; anything else fails fast.
* All text that leaves this module has credential material masked.
* Only actions listed in ``_constants.VERIFIED_ACTIONS`` can be invoked.
"""

from __future__ import annotations

import json
import random
import re
import subprocess
import sys
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

from _constants import (
    ALIYUN_BIN,
    CLI_TIMEOUT_SECONDS,
    MAX_ATTEMPTS,
    PERMISSION_ERROR_CODES,
    RETRY_BACKOFF_BASE_SECONDS,
    TRANSIENT_ERROR_MARKERS,
    USER_AGENT_FLAG,
    USER_AGENT_TEMPLATE,
    VERIFIED_ACTIONS,
)

__all__ = [
    "CliError",
    "call_cli",
    "mask_credentials",
    "new_session_id",
    "user_agent",
    "whitelisted",
]


class CliError(RuntimeError):
    """A failed provider call, or a rejected request, rendered as ``Code: Message``."""

    def __init__(
        self,
        code: str,
        message: str,
        product: str = "",
        action: str = "",
        retryable: bool = False,
    ) -> None:
        super().__init__("{0}: {1}".format(code, message))
        self.code = code
        self.message = message
        self.product = product
        self.action = action
        self.retryable = retryable

    @property
    def is_permission_error(self) -> bool:
        return self.code in PERMISSION_ERROR_CODES


# --- identity and observability ------------------------------------------------


def new_session_id() -> str:
    """A fresh 32-character hex id, one per skill run."""
    return uuid.uuid4().hex


def user_agent(session_id: str) -> str:
    return USER_AGENT_TEMPLATE.format(skill=_skill_name(), session_id=session_id)

_user_agent_raw = user_agent



_PACKAGE_NAME = "alibabacloud-ecs-advanced-network-diagnostics"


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


def _skill_name() -> str:
    from _constants import SKILL_NAME

    return SKILL_NAME


def whitelisted(product: str, action: str) -> bool:
    return action in VERIFIED_ACTIONS.get(product, ())


# --- credential masking --------------------------------------------------------


def _pattern(lead: str) -> "re.Pattern[str]":
    return re.compile(
        r"(?i)\b(" + lead + r")\b(\s*[=:]\s*)([^\s,;\"'&]+)",
    )


_MASK_PATTERNS: Tuple["re.Pattern[str]", ...] = (
    _pattern(r"(?:access|secret|api|public)?[-_ ]?key[-_ ]?(?:id|secret|pair)?"),
    _pattern(r"(?:security|session|sts|bearer|tmp)[-_ ]?token"),
    _pattern(r"signature|signaturemethod|signaturenonce|x-acs-signature"),
    _pattern(r"credential|accesskeysecret|accesskeyid|password|passwd"),
    _pattern(r"ak|sk"),
)

# Credential-shaped values that appear without a "key = value" separator.
_BARE_TOKEN_PATTERNS: Tuple["re.Pattern[str]", ...] = (
    re.compile(r"\bLTAI[0-9A-Za-z]{4,}\b"),
    re.compile(r"\bCAIS[0-9A-Za-z+/=]{12,}\b"),
    re.compile(r"(?i)(x-acs-accesskey-id|x-acs-security-token)([\"']?\s*[=:]\s*[\"']?)[^\s,;\"']+"),
)


def mask_credentials(text: str) -> str:
    """Replace anything credential-shaped with ``***``. Applied to every output."""
    if not text:
        return ""
    masked = str(text)
    for pattern in _MASK_PATTERNS:
        masked = pattern.sub(lambda m: "{0}{1}***".format(m.group(1), m.group(2)), masked)
    for pattern in _BARE_TOKEN_PATTERNS:
        masked = pattern.sub(
            lambda m: "{0}***".format(m.group(1)) if m.lastindex else "***",
            masked,
        )
    return masked


# --- argv construction ---------------------------------------------------------


def _stringify(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(list(value) if isinstance(value, tuple) else value, separators=(",", ":"))
    return str(value)


def build_argv(
    product: str,
    action: str,
    params: Optional[Dict[str, Any]] = None,
    session_id: Optional[str] = None,
    cli_action: Optional[str] = None,
) -> List[str]:
    argv: List[str] = [ALIYUN_BIN, product, cli_action or action]
    for key, value in (params or {}).items():
        if value is None or value == "":
            continue
        argv.extend(["--" + key, _stringify(value)])
    argv.extend([USER_AGENT_FLAG, user_agent(session_id or new_session_id())])
    return argv


# --- error parsing -------------------------------------------------------------


def _extract_code(blob: str) -> Optional[str]:
    try:
        parsed = json.loads(blob)
    except (TypeError, ValueError):
        parsed = None
    if isinstance(parsed, dict):
        for key in ("Code", "code", "statusCode", "status"):
            value = parsed.get(key)
            if value:
                return str(value)
    if isinstance(blob, str):
        match = re.search(
            r"(?i)\b(?:ERROR:\s*SDK\s+|\*?\s+)codex?\s*[:=]\s*([A-Za-z0-9_.-]+)",
            blob,
        )
        if match:
            return match.group(1)
        match = re.search(r"(?i)\bERROR:\s+([A-Za-z0-9_.-]+)", blob)
        if match:
            return match.group(1)
    return None


def _extract_message(blob: str) -> str:
    try:
        parsed = json.loads(blob)
    except (TypeError, ValueError):
        parsed = None
    if isinstance(parsed, dict):
        for key in ("Message", "message"):
            if parsed.get(key):
                return str(parsed[key])
    lines = [line.strip() for line in (blob or "").splitlines() if line.strip()]
    return " | ".join(lines[:4]) or "no error detail returned"


def _is_transient(code: Optional[str], blob: str) -> bool:
    haystack = "{0} {1}".format(code or "", blob or "")
    if any(marker in haystack for marker in TRANSIENT_ERROR_MARKERS):
        return True
    return bool(re.search(r"\bHTTP/?[0-9.]*\s+5\d\d\b|\bstatus[ =]+5\d\d\b", haystack))


def _decode(raw: bytes) -> str:
    return mask_credentials(raw.decode("utf-8", errors="replace"))


# --- the one outbound call path ------------------------------------------------


def call_cli(
    product: str,
    action: str,
    params: Optional[Dict[str, Any]] = None,
    session_id: Optional[str] = None,
    timeout: int = CLI_TIMEOUT_SECONDS,
    attempts: int = MAX_ATTEMPTS,
    warn: bool = True,
    cli_action: Optional[str] = None,
) -> Dict[str, Any]:
    """Invoke one provider action and return the parsed JSON body.

    Raises ``CliError`` when the action is not whitelisted, the transport fails
    permanently, or the response body is not JSON.
    """
    if not whitelisted(product, action):
        raise CliError(
            "ActionNotWhitelisted",
            "action '{0}' is not in the allow list for product '{1}'".format(
                action, product
            ),
            product=product,
            action=action,
        )

    argv = build_argv(product, action, params, session_id, cli_action=cli_action)
    last_error: Optional[CliError] = None
    attempts = max(1, int(attempts))

    for attempt in range(1, attempts + 1):
        try:
            completed = subprocess.run(
                argv,
                shell=False,
                capture_output=True,
                timeout=timeout,
                stdin=subprocess.DEVNULL,
            )
        except subprocess.TimeoutExpired:
            last_error = CliError(
                "ClientTimeout",
                "call exceeded the {0}s budget".format(timeout),
                product=product,
                action=action,
                retryable=True,
            )
        except FileNotFoundError:
            raise CliError(
                "CliNotFound",
                "the provider command line tool was not found; install it or refresh the account profile",
                product=product,
                action=action,
            )
        except OSError as exc:
            raise CliError("LocalIoError", mask_credentials(str(exc)), product=product, action=action)
        else:
            stdout = _decode(completed.stdout or b"")
            stderr = _decode(completed.stderr or b"")
            if completed.returncode == 0:
                return _parse_body(stdout, product, action)
            blob = "\n".join(part for part in (stderr, stdout) if part)
            code = _extract_code(blob) or "CliCallFailed"
            last_error = CliError(
                code,
                _extract_message(blob),
                product=product,
                action=action,
                retryable=_is_transient(code, blob),
            )

        if last_error is not None and not last_error.retryable:
            raise last_error
        if attempt < attempts:
            time.sleep(_backoff(attempt))
            if warn:
                _emit_retry_warning(last_error, attempt, attempts)

    assert last_error is not None
    raise last_error


def _emit_retry_warning(error: Optional[CliError], attempt: int, attempts: int) -> None:
    if error is None:
        return
    print(
        "[WARN] {0} attempt {1}/{2} did not complete ({3}); retrying with backoff".format(
            error.action or error.product,
            attempt,
            attempts,
            error.code,
        ),
        file=sys.stderr,
    )


def _backoff(attempt: int) -> float:
    base = RETRY_BACKOFF_BASE_SECONDS * (2 ** (attempt - 1))
    return round(base + random.uniform(0, base * 0.25), 3)


def _parse_body(stdout: str, product: str, action: str) -> Dict[str, Any]:
    body = stdout.strip()
    if not body:
        return {}
    try:
        parsed = json.loads(body)
    except ValueError:
        head = body[:160].replace("\n", " ")
        raise CliError(
            "MalformedCliOutput",
            "expected a JSON document but received: {0}".format(head),
            product=product,
            action=action,
        )
    if isinstance(parsed, dict):
        return parsed
    return {"_result": parsed}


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
