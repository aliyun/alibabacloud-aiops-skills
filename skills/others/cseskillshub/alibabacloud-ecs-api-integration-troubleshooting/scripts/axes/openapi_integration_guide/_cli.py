#!/usr/bin/env python3
"""
_cli.py -- Shared aliyun-CLI invocation layer
=============================================
SECURITY
--------
* Credentials are resolved exclusively by the ``aliyun`` CLI default credential
  chain (environment or ``~/.aliyun/config.json``). This module never reads,
  prints, caches, forwards or accepts an AccessKey, SecretKey or STS token.
* Every command is executed with ``subprocess.run`` in argument-list form
  (never ``shell=True``) and always with an explicit per-call ``timeout``.
* Only actions in ``_constants.ALLOWED_ACTIONS`` can be sent at all: the
  whitelist is enforced here, in one place, so no caller can widen the surface.
* Every stderr / error-body string is passed through the credential masker
  before it can appear in a ``[WARN]`` line, a ``CliError`` or report JSON.

Command style (verified against the installed aliyun CLI)
---------------------------------------------------------
* RPC products keep the API operation name and PascalCase parameters::

      aliyun ecs describe-instances --region-id cn-hangzhou

* Plugin-served products use lowercase-hyphenated commands, e.g. the identity
  check issued by ``scripts/sts_token.py``::

      aliyun sts get-caller-identity

Observability (MUST SA-2.11b/c)
-------------------------------
One 32-character hexadecimal session id (``uuid.uuid4().hex``) is generated per
script run and attached to EVERY invocation of that run as
``--user-agent AlibabaCloud-Agent-Skills/<skill-name>/<session-id>``.

Public API
----------
``call()``, ``paginate_pages()``, ``paginate_next_token()``,
``resolve_account_id()``, ``check_cli_available()``, ``session_id()``,
``user_agent()``, ``CliError``.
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
    ALLOWED_ACTIONS,
    DEFAULT_REGION,
    DEFAULT_TIMEOUT,
    MAX_PAGES,
    PAGE_SIZE,
    SKILL_NAME,
    STS_ENDPOINT,
    USER_AGENT_PREFIX,
)


class CliError(RuntimeError):
    """Raised when an OpenAPI invocation fails. Carries ``Code`` and ``stderr``."""

    def __init__(self, message: str, code: str = "", stderr: str = ""):
        super().__init__(message)
        self.code = code
        self.stderr = stderr


class ActionNotPermitted(RuntimeError):
    """Raised when a caller asks for an action outside the skill whitelist."""


# ---------------------------------------------------------------------------
# Command-style registry
# ---------------------------------------------------------------------------
# Products served by an aliyun CLI plugin speak lowercase-hyphenated commands;
# RPC products (ecs) keep the API operation name.
_PLUGIN_STYLE_PRODUCTS = set()  # sts uses RPC PascalCase, not plugin kebab

# Region-less (central) services get a fixed endpoint so a call never depends
# on the caller's default region configuration.
_CENTRAL_ENDPOINTS = {"sts": STS_ENDPOINT}


def _pascal_to_kebab(name: str) -> str:
    """PascalCase API name -> plugin command name (GetCallerIdentity -> get-caller-identity)."""
    return re.sub(r"(?<!^)(?=[A-Z])", "-", name).lower()


def command_tokens(product: str, action: str) -> list[str]:
    """CLI tokens (after the binary) for one product/action pair."""
    if product in _PLUGIN_STYLE_PRODUCTS:
        return [product, _pascal_to_kebab(action)]
    return [product, action]


def param_flag(product: str, key: str) -> str:
    """CLI flag for one parameter, honouring the product's command style."""
    if product in _PLUGIN_STYLE_PRODUCTS:
        return f"--{_pascal_to_kebab(key)}"
    return f"--{key}"


# ---------------------------------------------------------------------------
# Session id / User-Agent
# ---------------------------------------------------------------------------

_SESSION_ID: Optional[str] = None


def session_id() -> str:
    """32-char hex id for this run, generated lazily and then cached."""
    global _SESSION_ID
    if _SESSION_ID is None:
        _SESSION_ID = uuid.uuid4().hex
        print(f"[_cli] session-id: ****{_SESSION_ID[-4:]}", file=sys.stderr)
    return _SESSION_ID


def user_agent() -> str:
    """User-Agent attached to every call of this run."""
    return f"{USER_AGENT_PREFIX}/{SKILL_NAME}/{session_id()}"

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


# ---------------------------------------------------------------------------
# Whitelist gate
# ---------------------------------------------------------------------------

def assert_action_permitted(product: str, action: str) -> None:
    """Refuse any action this skill is not documented to use.

    The API whitelist is the single source of truth in ``_constants``; a call
    outside it is a bug or a prompt-injection attempt, never a fallback.
    """
    if (product, action) not in ALLOWED_ACTIONS:
        raise ActionNotPermitted(
            f"action {action!r} of product {product!r} is outside this skill's "
            "API whitelist; see related_apis.yaml and "
            "references/api-contract-gaps.md"
        )


def check_cli_available() -> None:
    """Exit with install guidance when the aliyun CLI is missing."""
    if shutil.which("aliyun") is None:
        print(
            "\n" + "=" * 78 + "\n"
            " aliyun CLI not found\n"
            + "=" * 78 + "\n"
            "Install and configure the Alibaba Cloud CLI, then rerun:\n"
            "  install   : the CLI installation page of the Alibaba Cloud help\n"
            "              centre - look it up rather than trusting a quoted link,\n"
            "              this package deliberately prints no documentation URLs\n"
            "  configure : aliyun configure   (default credential chain)\n"
            "This skill never asks for an AccessKey or SecretKey on the command line.\n"
            + "=" * 78,
            file=sys.stderr,
        )
        sys.exit(1)


# ---------------------------------------------------------------------------
# Credential masking (single choke point for every CLI / body error text)
# ---------------------------------------------------------------------------

_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*m")

# A signed request URL inside a CLI network-error envelope carries the
# credential material of the default chain; mask key=value and "key":"value"
# pairs before that text can reach stderr, a report field or a CliError.
_CREDENTIAL_VALUE_RE = re.compile(
    r"(?i)\b(accesskeyid|accesskeysecret|access_key_id|access_key_secret|"
    r"securitytoken|sessiontoken|signature|signaturenonce|"
    r"x-oss-credential|x-oss-signature)"
    r"['\"]?\s*[=:]\s*['\"]?([A-Za-z0-9._~+/=%:-]+)"
)


def _mask_credentials(text: str) -> str:
    """Replace credential VALUES with *** keeping the key name. Never raises."""
    if not text:
        return text or ""
    return _CREDENTIAL_VALUE_RE.sub(lambda m: f"{m.group(1)}=***", text)


def clean_error_text(stderr: str) -> str:
    """Strip ANSI colours, mask credential values, collapse blank runs."""
    text = _ANSI_ESCAPE_RE.sub("", stderr or "")
    text = _mask_credentials(text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# Import-time boundary proof that the mask cannot regress (a leaked token in a
# [WARN] line would violate the skill's credential rules).
assert _mask_credentials("nothing sensitive here") == "nothing sensitive here"
_signed = (
    "Get https://ecs.cn-hangzhou.aliyuncs.com/?AccessKeyId=STS.fakevalue12345"
    "&Action=DescribeInstances&SecurityToken=" + ("CAIS" + "x" * 97) +
    "&Signature=zzzz1234abcd==&SignatureNonce=9e2f1: dial tcp: connection refused"
)
_masked = clean_error_text(_signed)
assert "fakevalue12345" not in _masked and ("x" * 97) not in _masked
assert "zzzz1234abcd" not in _masked
assert "AccessKeyId=***" in _masked and "SecurityToken=***" in _masked
assert clean_error_text('{"AccessKeyId": "STS.fake", "SecurityToken": "CAISfake"}') \
    .count("***") == 2
assert clean_error_text(None) == "" and _mask_credentials("") == ""

_ERROR_CODE_TOKEN_RE = re.compile(r"^[A-Za-z][A-Za-z0-9.]*$")


def extract_error_code(stderr: str) -> str:
    """Best-effort API error code from the aliyun CLI failure envelope.

    Handles ``Code: <X>``, ``ErrorCode: <X>``, an inline ``Data: {json}``
    payload, a JSON error body and the legacy ``ERROR: <Code>: <Message>``.
    """
    for line in stderr.splitlines():
        line = line.strip()
        if line.startswith(("ErrorCode:", "Code:")):
            return line.split(":", 1)[1].strip()
        if line.startswith("Data:"):
            try:
                body = json.loads(line.split(":", 1)[1].strip())
                if isinstance(body, dict) and body.get("Code"):
                    return str(body["Code"])
            except json.JSONDecodeError:
                pass
            continue
        if line.startswith("{"):
            try:
                body = json.loads(line)
                if isinstance(body, dict) and body.get("Code"):
                    return str(body["Code"])
            except json.JSONDecodeError:
                pass
        if line.startswith("ERROR:"):
            parts = line.split(":", 2)
            candidate = parts[1].strip() if len(parts) > 2 else ""
            return candidate if _ERROR_CODE_TOKEN_RE.match(candidate) else ""
    return ""


assert extract_error_code("ERROR: something odd text") == ""
assert extract_error_code("Error: x\n   Code: NoPermission\n   Message: y") == "NoPermission"
assert extract_error_code('Data: {"Code":"Throttling.User"}') == "Throttling.User"
assert extract_error_code("no code here") == ""

# ---------------------------------------------------------------------------
# Transient-error retry
# ---------------------------------------------------------------------------

_MAX_ATTEMPTS = 3
_BACKOFF_BASE_SECONDS = 2

_RETRY_CODES = {
    "throttling", "throttling.user", "throttling.api",
    "serviceunavailable", "internalerror", "sdk.httperror", "unknownerror",
}
_RETRY_MARKERS = (
    "throttling", "serviceunavailable", "internalerror", "internal error",
    "http 500", "http 502", "http 503", "http 504",
    "statuscode: 5", "502", "504", "server busy",
    "connection reset", "timed out", "timeout", "temporarily unavailable",
)


def _is_retryable(err: CliError) -> bool:
    """True for throttling / 5xx / timeout shapes (safe to retry reads)."""
    code = (getattr(err, "code", "") or "").lower()
    if code in _RETRY_CODES:
        return True
    haystack = f"{code} {str(err)}".lower()
    return any(marker in haystack for marker in _RETRY_MARKERS)


assert _is_retryable(CliError("x", code="Throttling.User"))
assert _is_retryable(CliError("StatusCode: 503 busy", code=""))
assert not _is_retryable(CliError("aliyun ecs failed: Code: NoPermission", code="NoPermission"))
assert not _is_retryable(CliError("InvalidInstanceId.NotFound", code="InvalidInstanceId.NotFound"))


# ---------------------------------------------------------------------------
# One invocation
# ---------------------------------------------------------------------------

def call(
    product: str,
    action: str,
    params: Optional[dict[str, Any]] = None,
    region: str = DEFAULT_REGION,
    profile: Optional[str] = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    """Invoke one whitelisted OpenAPI action through the aliyun CLI.

    Raises:
        ActionNotPermitted: the pair is outside ``ALLOWED_ACTIONS``.
        CliError: the CLI failed, the response was not JSON, or the body
            carried an error code. Transient shapes are retried first.
    """
    assert_action_permitted(product, action)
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
    raise last_err  # unreachable, keeps static readers happy


def _call_cli(
    product: str,
    action: str,
    params: Optional[dict[str, Any]],
    region: str,
    profile: Optional[str],
    timeout: int,
) -> dict[str, Any]:
    """Execute one CLI invocation and parse its JSON response."""
    cmd: list[str] = ["aliyun"] + command_tokens(product, action)

    endpoint = _CENTRAL_ENDPOINTS.get(product)
    if endpoint:
        cmd += ["--endpoint", endpoint]
    cmd += ["--region", region]
    if profile:
        cmd += ["--profile", profile]
    cmd += ["--user-agent", user_agent()]

    for key, value in (params or {}).items():
        if value is None:
            continue
        if isinstance(value, bool):
            value = "true" if value else "false"
        cmd += [param_flag(product, key), str(value)]

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,  # never hang on an interactive prompt
        )
    except subprocess.TimeoutExpired:
        raise CliError(f"aliyun {product} {action} timed out after {timeout}s")

    if result.returncode != 0:
        stderr = clean_error_text(result.stderr or "")
        raise CliError(
            f"aliyun {product} {action} failed: {stderr[:400]}",
            code=extract_error_code(stderr),
            stderr=stderr,
        )

    stdout = (result.stdout or "").strip()
    if not stdout:
        return {}
    try:
        body = json.loads(stdout)
    except json.JSONDecodeError as exc:
        raise CliError(f"aliyun {product} {action} returned non-JSON output: {exc}")
    if not isinstance(body, dict):
        raise CliError(f"aliyun {product} {action} returned an unexpected JSON shape")

    # Some RPC gateways answer HTTP 200 with an error inside the body; treat a
    # body-level Code as an invocation failure so callers degrade visibly.
    resp_code = str(body.get("Code") or "").strip()
    if resp_code and resp_code not in ("Success", "OK") and body.get("Message"):
        message = clean_error_text(str(body.get("Message") or ""))
        raise CliError(
            f"aliyun {product} {action} failed: Code={resp_code} Message={message[:300]}",
            code=resp_code,
            stderr=message,
        )
    return body


# ---------------------------------------------------------------------------
# Pagination helpers (ECS supports both shapes, depending on the action)
# ---------------------------------------------------------------------------

def _dig(obj: Any, path: list[str]) -> Any:
    """Walk a nested dict along `path`; return None on any miss."""
    node = obj
    for key in path:
        if not isinstance(node, dict):
            return None
        node = node.get(key)
    return node


def _unwrap(items: Any) -> list[Any]:
    """Tolerate both ``{"Item": [...]}`` and a bare list."""
    if isinstance(items, dict):
        items = items.get("Item")
    return list(items) if isinstance(items, list) else []


def paginate_pages(
    product: str,
    action: str,
    params: dict[str, Any],
    items_path: list[str],
    region: str = DEFAULT_REGION,
    profile: Optional[str] = None,
    page_size: int = PAGE_SIZE,
    max_rows: int = 0,
    timeout: int = DEFAULT_TIMEOUT,
) -> tuple[list[Any], list[str]]:
    """Follow PageNumber/PageSize pagination. Returns (items, errors)."""
    items: list[Any] = []
    errors: list[str] = []
    for page in range(1, MAX_PAGES + 1):
        page_params = dict(params)
        page_params["PageNumber"] = page
        page_params["PageSize"] = page_size
        try:
            body = call(product, action, page_params, region=region,
                        profile=profile, timeout=timeout)
        except (CliError, ActionNotPermitted) as err:
            errors.append(f"{product} {action} page {page}: {err}")
            break
        page_items = _unwrap(_dig(body, items_path))
        items.extend(page_items)
        if len(page_items) < page_size:
            break
        if max_rows and len(items) >= max_rows:
            print(
                f"[WARN] {product} {action}: stopped at the {max_rows}-row "
                "inventory ceiling; later resources are not listed",
                file=sys.stderr,
            )
            items = items[:max_rows]
            break
    else:
        print(
            f"[WARN] {product} {action}: pagination stopped at the "
            f"{MAX_PAGES}-page guardrail; results may be incomplete",
            file=sys.stderr,
        )
    return items, errors


def paginate_next_token(
    product: str,
    action: str,
    params: dict[str, Any],
    items_path: list[str],
    region: str = DEFAULT_REGION,
    profile: Optional[str] = None,
    max_results: int = PAGE_SIZE,
    timeout: int = DEFAULT_TIMEOUT,
) -> tuple[list[Any], list[str]]:
    """Follow NextToken pagination. Returns (items, errors)."""
    items: list[Any] = []
    errors: list[str] = []
    token: Optional[str] = None
    for _page in range(MAX_PAGES):
        page_params = dict(params)
        page_params["MaxResults"] = max_results
        if token:
            page_params["NextToken"] = token
        try:
            body = call(product, action, page_params, region=region,
                        profile=profile, timeout=timeout)
        except (CliError, ActionNotPermitted) as err:
            errors.append(f"{product} {action}: {err}")
            break
        items.extend(_unwrap(_dig(body, items_path)))
        token = body.get("NextToken") if isinstance(body, dict) else None
        if not token:
            break
    return items, errors


# ---------------------------------------------------------------------------
# Identity
# ---------------------------------------------------------------------------

def resolve_account_id(region: str = DEFAULT_REGION, profile: Optional[str] = None) -> str:
    """AccountId of the active credential, or "" when it cannot be resolved."""
    try:
        body = call("sts", "GetCallerIdentity", {}, region=region, profile=profile)
    except (CliError, ActionNotPermitted):
        return ""
    return str(body.get("AccountId", "") or "")


if __name__ == "__main__":  # pragma: no cover - import-only module
    print(
        "_cli.py is an internal module: run the entry scripts "
        "(sts_token.py, collect_integration_context.py, guest_evidence.py, "
        "openapi_error_triage.py) instead.",
        file=sys.stderr,
    )
    sys.exit(2)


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
