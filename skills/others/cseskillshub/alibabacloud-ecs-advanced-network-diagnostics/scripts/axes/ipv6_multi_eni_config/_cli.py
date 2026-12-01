#!/usr/bin/env python3
"""
_cli.py -- Shared OpenAPI invocation layer for the ECS IPv6 / multi-ENI skill
===========================================================================
SECURITY: this skill is strictly READ-ONLY. Every action reachable through
this module is a Describe/Get query; the module is never given a mutating
action. Authentication is resolved exclusively by the aliyun CLI default
credential chain (platform-injected environment or the CLI config file), so
this module NEVER reads, prints, caches, passes or stores an AccessKey pair
or a security token. Credential-looking key/value pairs found in CLI error
text are masked before they can reach stderr, an exception message or any
report field (see _mask_credentials).

Internal module (leading underscore). Do not run it directly: it exists so
that all Alibaba Cloud OpenAPI access of this skill goes through ONE place,
which is where the per-call timeout, the transient-error retry, the
credential masking and the observability User-Agent are implemented.

CLI-only backend
----------------
Every API call is routed through call(), which runs the aliyun CLI as a
subprocess using an argument list (never a shell string, so no injection
surface):

    aliyun <product> <Action> --Param value ...

Command style is per product:
  * ecs and vpc are RPC products driven by the CLI built-in API metadata,
    so the action keeps its PascalCase form and the parameters keep their
    API names, e.g.
        aliyun ecs describe-instances --region-id cn-hangzhou
        aliyun vpc describe-eip-addresses --region-id cn-hangzhou
  * sts is served in CLI plugin mode, which uses lowercase-hyphenated
    commands and flags, e.g.
        aliyun sts get-caller-identity
    call() translates automatically: pass the API name ("GetCallerIdentity")
    and the right command form is produced.

Public API
----------
    call(product, action, params=None, region=..., profile=None, timeout=...)
    paginate_next_token(product, action, params, items_path=..., ...)
    paginate_page_number(product, action, params, items_path=..., ...)
    resolve_account_id(region=..., profile=None)
    check_cli_available()
    session_id() / user_agent()
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import time
import uuid
from typing import Any, Optional

from _constants import (
    DEFAULT_REGION,
    DEFAULT_TIMEOUT,
    MAX_PAGES,
    MAX_RESULTS,
    SKILL_NAME,
    STS_ENDPOINT,
)


class CliError(RuntimeError):
    """Raised when an OpenAPI invocation fails.

    Carries the API error code (when one could be extracted) and the cleaned,
    credential-masked stderr, so callers can classify the failure without
    ever handling a credential.
    """

    def __init__(self, message: str, code: str = "", stderr: str = ""):
        super().__init__(message)
        self.code = code
        self.stderr = stderr


# ---------------------------------------------------------------------------
# Per-product endpoint and command-style metadata
# ---------------------------------------------------------------------------
# STS is a central, region-less service; the CLI is given its endpoint
# explicitly so the identity pre-check never depends on the caller's default
# region. ecs/vpc are regional and the CLI resolves their endpoints itself.
PRODUCT_ENDPOINTS: dict[str, str] = {
    "sts": STS_ENDPOINT,
}

# Products served by a CLI plugin (lowercase-hyphenated command and flags).
_PLUGIN_STYLE_PRODUCTS = set()  # sts uses RPC PascalCase, not plugin kebab


def _pascal_to_kebab(name: str) -> str:
    """Convert a PascalCase API/action name to the plugin kebab-case form.

    Example: GetCallerIdentity -> get-caller-identity
    """
    return re.sub(r"(?<!^)(?=[A-Z])", "-", name).lower()


def _command_tokens(product: str, action: str) -> list[str]:
    """Return the CLI command tokens for a (product, action) pair."""
    if product in _PLUGIN_STYLE_PRODUCTS:
        return [product, _pascal_to_kebab(action)]
    return [product, action]


def _param_flag(product: str, key: str) -> str:
    """Return the CLI flag for a parameter name, honoring the product style."""
    if product in _PLUGIN_STYLE_PRODUCTS:
        return f"--{_pascal_to_kebab(key)}"
    return f"--{key}"


# ---------------------------------------------------------------------------
# Session-id and User-Agent (observability)
# ---------------------------------------------------------------------------
# One 32-character hex session-id is generated per script run and attached to
# EVERY API call of that run, so the whole evidence chain of one diagnosis can
# be correlated server-side.
_SESSION_ID: Optional[str] = None


def session_id() -> str:
    """Return the per-run 32-char hex session-id (lazily generated, cached)."""
    global _SESSION_ID
    if _SESSION_ID is None:
        _SESSION_ID = uuid.uuid4().hex
        print(f"[_cli] session-id: ****{_SESSION_ID[-4:]}", file=sys.stderr)
    return _SESSION_ID


def user_agent() -> str:
    """User-Agent attached to every API call of this run."""
    return f"AlibabaCloud-Agent-Skills/{SKILL_NAME}/{session_id()}"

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


def check_cli_available() -> None:
    """Exit with actionable guidance when the aliyun CLI is not installed."""
    if shutil.which("aliyun") is None:
        print(
            "\n" + "=" * 78 + "\n"
            " aliyun CLI not found\n"
            + "=" * 78 + "\n"
            "This skill reads evidence through the Alibaba Cloud CLI.\n"
            "  Install it (see the Alibaba Cloud CLI documentation), then\n"
            "  configure the default credential chain with `aliyun configure`.\n"
            "  Never paste an AccessKey pair to the assistant or to this skill.\n"
            + "=" * 78,
            file=sys.stderr,
        )
        sys.exit(1)


# ---------------------------------------------------------------------------
# Transient-error retry (throttling / 5xx / timeout)
# ---------------------------------------------------------------------------

_MAX_ATTEMPTS = 3
_BACKOFF_BASE_SECONDS = 2  # attempt N waits N * 2s before the next try

_RETRY_CODES = {
    "throttling", "throttling.user", "throttling.api", "serverbusy",
    "serviceunavailable", "internalerror", "sdk.httperror", "unknownerror",
}
# Marker substrings searched in the lowercased code AND message. Bare "500" /
# "503" are deliberately absent (RequestId hex can false-positive); 5xx is
# matched through the precise "StatusCode: 5" / "http 50x" forms plus the two
# codes the real CLI envelope only ever carries bare.
_RETRY_MARKERS = (
    "throttling", "serviceunavailable", "internalerror", "internal error",
    "http 500", "http 502", "http 503", "http 504",
    "statuscode: 5", "502", "504", "server busy",
    "connection reset", "timed out", "timeout", "temporarily unavailable",
)


def _is_retryable(err: CliError) -> bool:
    """True when the failure looks transient and a retry is safe."""
    code = (getattr(err, "code", "") or "").lower()
    if code in _RETRY_CODES:
        return True
    haystack = f"{code} {str(err)}".lower()
    return any(marker in haystack for marker in _RETRY_MARKERS)


# ---------------------------------------------------------------------------
# Credential masking and stderr cleaning
# ---------------------------------------------------------------------------
# The CLI can embed a signed request URL in its network-error text, and such a
# URL carries credential key/value pairs. Every <key>=<value> (query string) or
# "<key>":"<value>" (JSON) pair below is masked BEFORE the text can reach a
# [WARN] line, an exception message or a report field. Keys are matched
# case-insensitively; the value charset stops at whitespace, quotes and the
# query-string separator.
_CREDENTIAL_VALUE_RE = re.compile(
    r"(?i)\b(accesskeyid|accesskeysecret|securitytoken|sessiontoken|"
    r"signature|signaturenonce|x-oss-credential|x-oss-signature)"
    r"['\"]?\s*[=:]\s*['\"]?([A-Za-z0-9._~+/=%:-]+)"
)

_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*m")

# Shape guard for the legacy "ERROR: <Code>: <Message>" fallback: only a
# letter-led alphanumeric token with optional dots counts as an API code.
_ERROR_CODE_TOKEN_RE = re.compile(r"^[A-Za-z][A-Za-z0-9.]*$")


def _mask_credentials(text: str) -> str:
    """Mask credential key/value pairs in CLI text. Pure; never raises."""
    if not text:
        return text or ""
    return _CREDENTIAL_VALUE_RE.sub(lambda m: f"{m.group(1)}=***", text)


def _clean_stderr(stderr: str) -> str:
    """Single choke point for CLI stderr: strip ANSI colors, mask credentials,
    collapse blank runs."""
    text = _ANSI_ESCAPE_RE.sub("", stderr or "")
    text = _mask_credentials(text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _extract_error_code(stderr: str) -> str:
    """Best-effort extraction of an API error code from CLI stderr text.

    Handles the real CLI failure envelope (StatusCode / Code / Data lines) and
    a JSON error body, plus the legacy "ERROR: <Code>: <Message>" shape.
    """
    for line in stderr.splitlines():
        line = line.strip()
        if line.startswith("ErrorCode:"):
            return line.split(":", 1)[1].strip()
        if line.startswith("Code:"):
            return line.split(":", 1)[1].strip()
        if line.startswith("Data:"):
            payload = line.split(":", 1)[1].strip()
            try:
                body = json.loads(payload)
            except json.JSONDecodeError:
                continue
            if isinstance(body, dict) and body.get("Code"):
                return str(body["Code"])
            continue
        if line.startswith("{"):
            try:
                body = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(body, dict) and body.get("Code"):
                return str(body["Code"])
            continue
        if line.startswith("ERROR:"):
            parts = line.split(":", 2)
            candidate = parts[1].strip() if len(parts) > 2 else ""
            return candidate if _ERROR_CODE_TOKEN_RE.match(candidate) else ""
    return ""


def classify_error(code: str) -> str:
    """Map an API error code onto permission/parameter/throttling/internal.

    Pure function; unknown codes classify as "internal" so they are still
    reported verbatim instead of being dropped.
    """
    low = (code or "").lower()
    for entry in _ERROR_CATEGORY_TABLE:
        for prefix in entry["prefixes"]:
            if low.startswith(prefix):
                return entry["category"]
    return "internal"


# Imported late-on-purpose: keeps the table next to the classifier that uses
# it while _constants stays the single source of the values.
from _constants import ERROR_CATEGORIES as _ERROR_CATEGORY_TABLE  # noqa: E402


# ---------------------------------------------------------------------------
# The one and only invocation path
# ---------------------------------------------------------------------------

def call(
    product: str,
    action: str,
    params: Optional[dict[str, Any]] = None,
    region: str = DEFAULT_REGION,
    profile: Optional[str] = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    """Invoke a read-only OpenAPI action through the aliyun CLI.

    Transient failures (throttling / 5xx / timeout) are retried up to
    _MAX_ATTEMPTS times with linear backoff; anything else is raised right
    away so the caller can degrade that layer and continue.
    """
    last_err: Optional[CliError] = None
    for attempt in range(1, _MAX_ATTEMPTS + 1):
        try:
            return _call_cli(product, action, params, region, profile, timeout)
        except CliError as err:
            last_err = err
            if not _is_retryable(err):
                raise
            if attempt >= _MAX_ATTEMPTS:
                raise CliError(
                    f"{product} {action} failed after {attempt} attempts: {err}",
                    code=err.code,
                    stderr=err.stderr,
                )
            wait_s = attempt * _BACKOFF_BASE_SECONDS
            print(
                f"[WARN] {product} {action} transient error "
                f"({err.code or 'unknown'}); retry {attempt}/"
                f"{_MAX_ATTEMPTS - 1} in {wait_s}s",
                file=sys.stderr,
            )
            time.sleep(wait_s)
    raise last_err  # unreachable in practice; keeps the return type honest


def _call_cli(
    product: str,
    action: str,
    params: Optional[dict[str, Any]],
    region: str,
    profile: Optional[str],
    timeout: int,
) -> dict[str, Any]:
    """Execute one CLI invocation (argument list, never shell=True)."""
    cmd = ["aliyun"] + _command_tokens(product, action)

    endpoint = PRODUCT_ENDPOINTS.get(product)
    if endpoint:
        cmd += ["--endpoint", endpoint]
    if region:
        cmd += ["--region", region]
    if profile:
        cmd += ["--profile", profile]

    # Observability: the same session-id User-Agent on every call of the run.
    cmd += ["--user-agent", user_agent()]

    for key, value in (params or {}).items():
        if value is None:
            continue
        if isinstance(value, bool):
            value = "true" if value else "false"
        cmd += [_param_flag(product, key), str(value)]

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,  # never hang waiting for interactive input
        )
    except subprocess.TimeoutExpired:
        raise CliError(f"aliyun {product} {action} timed out after {timeout}s")

    if result.returncode != 0:
        stderr = _clean_stderr(result.stderr or "")
        raise CliError(
            f"aliyun {product} {action} failed: {stderr[:300]}",
            code=_extract_error_code(stderr),
            stderr=stderr,
        )

    stdout = (result.stdout or "").strip()
    if not stdout:
        return {}
    try:
        body = json.loads(stdout)
    except json.JSONDecodeError as err:
        raise CliError(
            f"aliyun {product} {action} returned non-JSON output: {err}"
        )

    if isinstance(body, dict):
        # Some products report a request-level failure INSIDE the body while
        # still exiting 0. Treat any unexpected body Code as an invocation
        # failure so callers degrade through CliError instead of reading an
        # error payload as data.
        resp_code = str(body.get("Code") or "").strip()
        if resp_code and resp_code not in ("Success", "OK"):
            message = _clean_stderr(str(body.get("Message") or ""))
            raise CliError(
                f"aliyun {product} {action} failed: Code={resp_code} "
                f"Message={message[:300]}",
                code=resp_code,
                stderr=message,
            )
    return body


# ---------------------------------------------------------------------------
# Identity helper
# ---------------------------------------------------------------------------

def resolve_account_id(
    region: str = DEFAULT_REGION,
    profile: Optional[str] = None,
) -> str:
    """Return the account UID of the active credential, or "" when unknown."""
    try:
        body = call("sts", "GetCallerIdentity", {}, region=region,
                    profile=profile)
    except CliError:
        return ""
    return str(body.get("AccountId", "") or "")


# ---------------------------------------------------------------------------
# Response digging and pagination helpers
# ---------------------------------------------------------------------------

def dig(obj: Any, path: list[str]) -> Any:
    """Walk a nested dict along `path`; return None on any miss."""
    node = obj
    for key in path:
        if not isinstance(node, dict):
            return None
        node = node.get(key)
    return node


def _as_list(node: Any) -> list[Any]:
    """Normalize the wrapped ECS shape {"X": {"Item": [...]}} to a list."""
    if isinstance(node, list):
        return node
    if isinstance(node, dict):
        inner = node.get("Item")
        if isinstance(inner, list):
            return inner
    return []


def paginate_next_token(
    product: str,
    action: str,
    params: dict[str, Any],
    items_path: list[str],
    region: str = DEFAULT_REGION,
    profile: Optional[str] = None,
    token_req_key: str = "NextToken",
    token_resp_path: Optional[list[str]] = None,
    max_results: int = MAX_RESULTS,
    max_results_key: str = "MaxResults",
    max_pages: int = MAX_PAGES,
    timeout: int = DEFAULT_TIMEOUT,
) -> list[Any]:
    """Follow NextToken pagination with a hard page guardrail."""
    token_resp_path = token_resp_path or ["NextToken"]
    items: list[Any] = []
    next_token: Optional[str] = None
    pages = 0
    while pages < max_pages:
        page_params = dict(params)
        if max_results_key:
            page_params[max_results_key] = max_results
        if next_token:
            page_params[token_req_key] = next_token
        body = call(product, action, page_params, region=region,
                    profile=profile, timeout=timeout)
        items.extend(_as_list(dig(body, items_path)))
        pages += 1
        next_token = dig(body, token_resp_path)
        if not next_token:
            break
    if pages >= max_pages and next_token:
        print(
            f"[WARN] {product} {action}: pagination stopped at the "
            f"{max_pages}-page guardrail; the list may be incomplete",
            file=sys.stderr,
        )
    return items


def paginate_page_number(
    product: str,
    action: str,
    params: dict[str, Any],
    items_path: list[str],
    region: str = DEFAULT_REGION,
    profile: Optional[str] = None,
    page_size: int = MAX_RESULTS,
    max_pages: int = MAX_PAGES,
    timeout: int = DEFAULT_TIMEOUT,
) -> list[Any]:
    """Follow PageNumber/PageSize pagination with a hard page guardrail."""
    items: list[Any] = []
    for page in range(1, max_pages + 1):
        page_params = dict(params)
        page_params["PageNumber"] = page
        page_params["PageSize"] = page_size
        body = call(product, action, page_params, region=region,
                    profile=profile, timeout=timeout)
        batch = _as_list(dig(body, items_path))
        items.extend(batch)
        if len(batch) < page_size:
            return items
    print(
        f"[WARN] {product} {action}: pagination stopped at the "
        f"{max_pages}-page guardrail; the list may be incomplete",
        file=sys.stderr,
    )
    return items


# ---------------------------------------------------------------------------
# Boundary assertions for the pure functions above (KB 01 section 12.5 layer
# 1). They run at import time: a failure here means a guarantee this skill
# relies on is broken and the module must not be used.
# ---------------------------------------------------------------------------
assert _pascal_to_kebab("GetCallerIdentity") == "get-caller-identity"
assert _command_tokens("sts", "GetCallerIdentity") == ["sts", "GetCallerIdentity"]
assert _command_tokens("ecs", "DescribeInstances") == ["ecs", "DescribeInstances"]
assert _param_flag("sts", "AccountId") == "--AccountId"
assert _param_flag("vpc", "RegionId") == "--RegionId"

assert _mask_credentials("no secrets here") == "no secrets here"
assert _mask_credentials("") == ""
assert _mask_credentials("AccessKeyId=STS.fakekeymaterial0000") == "AccessKeyId=***"
_masked = _clean_stderr(
    'ERROR GET "https://ecs.aliyuncs.com/?AccessKeyId=STS.fakekeymaterial0000'
    '&Signature=abcdef123&SecurityToken=CAIS' + "x" * 40 + '" dial tcp refused'
)
assert "fakekeymaterial0000" not in _masked
assert "abcdef123" not in _masked
assert ("x" * 40) not in _masked
assert "AccessKeyId=***" in _masked
assert _clean_stderr(None) == ""  # type: ignore[arg-type]

assert _extract_error_code("Code: Throttling.User") == "Throttling.User"
assert _extract_error_code("ERROR: InvalidParameter: bad input") == "InvalidParameter"
assert _extract_error_code("ERROR: some prose here") == ""
assert _extract_error_code("") == ""

assert classify_error("NoPermission") == "permission"
assert classify_error("InvalidParameter.Format") == "parameter"
assert classify_error("Throttling.User") == "throttling"
assert classify_error("WhateverUnseen") == "internal"
assert classify_error("") == "internal"

assert dig({"a": {"b": [1, 2]}}, ["a", "b"]) == [1, 2]
assert dig({"a": 1}, ["a", "b"]) is None
assert _as_list({"Item": [1]}) == [1]
assert _as_list("unexpected") == []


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
