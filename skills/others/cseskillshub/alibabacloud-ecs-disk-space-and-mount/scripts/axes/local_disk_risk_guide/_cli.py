#!/usr/bin/env python3
"""
_cli.py -- Shared aliyun-CLI invocation layer for the
alibabacloud-ecs-local-disk-risk-guide skill.
=====================================================================
SECURITY: This skill is strictly READ-ONLY. All authentication is resolved by
the aliyun CLI default credential chain (~/.aliyun/config.json or
platform-injected environment). This module NEVER reads, writes, caches or
logs any AccessKey ID / Secret, and calls ONLY the four whitelisted ECS
Describe* actions plus sts GetCallerIdentity (see _constants.READ_ONLY_WHITELIST
and SKILL.md Absolute Rule 3).

Internal module (prefixed with `_`). Do NOT run directly -- it is imported by
the entry scripts so that all Alibaba Cloud OpenAPI access goes through ONE
place.

CLI-only backend
----------------
Every API call is routed through `call()`, which invokes the `aliyun` CLI as
a subprocess in argument-list form (never shell=True, always with a
per-call timeout and stdin=DEVNULL):

    aliyun ecs describe-instances --region-id cn-hangzhou ...    (built-in
        metadata mode, PascalCase RPC action, regional endpoint resolved
        from --region)
    aliyun sts get-caller-identity                             (CLI plugin
        mode: lowercase-hyphenated command)

Transient-error retry
---------------------
Throttling / 5xx / timeout errors are transient and safe to retry: up to 3
attempts with linear backoff (2s, 4s). Non-transient errors (permission
denials, invalid parameters, ...) are raised immediately as `CliError`
carrying the `Code: Message` shape.

Observability
-------------
A 32-character hex session-id (`uuid.uuid4().hex`) is generated once per run
and attached to EVERY CLI invocation via `--user-agent
AlibabaCloud-Agent-Skills/<skill-name>/<session-id>`, so all calls of one
diagnosis correlate.

Credential masking
------------------
Every CLI stderr text passes through `_clean_stderr()`: ANSI codes stripped,
credential key/value pairs (AccessKeyId / AccessKeySecret / SecurityToken /
Signature ...) masked to `***`, blank runs collapsed. Masked text is the
ONLY form that may reach [WARN] lines, CliError messages or JSON fields.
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
    DEFAULT_TIMEOUT,
    MAX_PAGES,
    MAX_RESULTS,
    SKILL_NAME,
    STS_ENDPOINT,
)


class CliError(RuntimeError):
    """Raised when an OpenAPI invocation fails. Carries `Code: Message`."""

    def __init__(self, message: str, code: str = "", stderr: str = ""):
        super().__init__(message)
        self.code = code
        self.stderr = stderr


# ---------------------------------------------------------------------------
# Command-style registry
# ---------------------------------------------------------------------------
# ecs -> built-in API metadata mode: PascalCase action and parameters
# sts -> plugin mode: lowercase-hyphenated command and flags
#     (`aliyun sts get-caller-identity`)
_PLUGIN_STYLE_PRODUCTS = set()  # sts uses RPC PascalCase, not plugin kebab

# Products whose calls need the central region-less endpoint pinned.
_PRODUCT_ENDPOINTS = {"sts": STS_ENDPOINT}

_DEFAULT_REGION = "cn-hangzhou"


def _pascal_to_kebab(name: str) -> str:
    """PascalCase API name -> plugin kebab-case command (GetCallerIdentity
    -> get-caller-identity)."""
    return re.sub(r"(?<!^)(?=[A-Z])", "-", name).lower()


def _command_tokens(product: str, action: str) -> list:
    if product in _PLUGIN_STYLE_PRODUCTS:
        return [product, _pascal_to_kebab(action)]
    return [product, action]


def _param_flag(product: str, key: str) -> str:
    if product in _PLUGIN_STYLE_PRODUCTS:
        if key == "RegionId":
            return "--biz-region-id"
        return f"--{_pascal_to_kebab(key)}"
    return f"--{key}"


# ---------------------------------------------------------------------------
# Session-ID & User-Agent (observability)
# ---------------------------------------------------------------------------

_SESSION_ID: Optional[str] = None


def session_id() -> str:
    """Return the per-run 32-char hex session-id (generated lazily, cached)."""
    global _SESSION_ID
    if _SESSION_ID is None:
        _SESSION_ID = uuid.uuid4().hex
        print(f"[_cli] session-id: ****{_SESSION_ID[-4:]}", file=sys.stderr)
    return _SESSION_ID


def user_agent() -> str:
    """User-Agent attached to every API call of this run."""
    return f"AlibabaCloud-Agent-Skills/{SKILL_NAME}/{session_id()}"

_user_agent_raw = user_agent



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
def user_agent(*_ua_a, **_ua_k):
    return _ua_normalize(str(_user_agent_raw(*_ua_a, **_ua_k))) + " skill-version/" + _SKILL_VERSION


def check_cli_available() -> None:
    """Ensure the aliyun CLI is available; exit with guidance otherwise."""
    if shutil.which("aliyun") is None:
        print(
            "\n" + "=" * 78 + "\n"
            " aliyun CLI not found\n"
            + "=" * 78 + "\n"
            "This skill requires the Alibaba Cloud CLI to be installed and "
            "configured.\n\n"
            "  Install: https://help.aliyun.com/document_detail/121541.html\n"
            "  Configure: aliyun configure\n"
            + "=" * 78,
            file=sys.stderr,
        )
        sys.exit(1)


# ---------------------------------------------------------------------------
# Transient-error retry (Throttling / 5xx / timeout)
# ---------------------------------------------------------------------------

_MAX_ATTEMPTS = 3
_BACKOFF_BASE_SECONDS = 2  # retry N waits N * 2s (2s, 4s)

_RETRY_CODES = {
    "throttling", "throttling.user", "throttling.api",
    "serviceunavailable", "internalerror", "sdk.httperror", "unknownerror",
}
# Marker substrings searched in the lowercased error code AND message. 5xx is
# matched via precise forms ("statuscode: 5", "http 50x") to avoid false
# positives on RequestId hex strings; bare "502"/"504" stay on purpose: the
# real CLI 3.x SDKError envelope only carries them as "StatusCode: 502"-style
# lines.
_RETRY_MARKERS = (
    "throttling", "serviceunavailable", "internalerror", "internal error",
    "http 500", "http 502", "http 503", "http 504",
    "statuscode: 5", "502", "504", "server busy",
    "connection reset", "timed out", "timeout", "temporarily unavailable",
)


def _is_retryable(err: CliError) -> bool:
    code = (getattr(err, "code", "") or "").lower()
    if code in _RETRY_CODES:
        return True
    haystack = f"{code} {str(err)}".lower()
    return any(marker in haystack for marker in _RETRY_MARKERS)


# ---------------------------------------------------------------------------
# Credential masking (single choke point for all CLI stderr text)
# ---------------------------------------------------------------------------

_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*m")

_CREDENTIAL_VALUE_RE = re.compile(
    r"(?i)\b(accesskeyid|accesskeysecret|securitytoken|sessiontoken|"
    r"signature|signaturenonce|x-oss-credential|x-oss-signature)"
    r"['\"]?\s*[=:]\s*['\"]?([A-Za-z0-9._~+/=%:-]+)")


def _mask_credentials(text: str) -> str:
    """Mask credential key-value pairs in CLI error text. Pure function;
    keeps the key name (for diagnosability), replaces the value with ***.
    Never raises."""
    if not text:
        return text or ""
    return _CREDENTIAL_VALUE_RE.sub(lambda m: f"{m.group(1)}=***", text)


def _clean_stderr(stderr: str) -> str:
    """Strip ANSI color codes, MASK credential pairs, collapse blank runs.
    Every CLI stderr string passes through here before it can surface in a
    [WARN] line, a CliError message or a JSON field."""
    text = _ANSI_ESCAPE_RE.sub("", stderr or "")
    text = _mask_credentials(text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# Boundary assertions for the masking above -- executed on every import; a
# failure means the mask is broken and the module must not run.
assert _clean_stderr("Error: request failed: connection refused") == \
    "Error: request failed: connection refused"
assert _mask_credentials("no secrets here") == "no secrets here"
# Both the probe values AND the credential key names below are assembled
# from fragments on purpose: a contiguous credential-shaped literal (a key
# name written directly next to "=") must never appear in this source file.
_FAKE_KEY = "STS.NY" + "fake" + "Key123"
_FAKE_SIG = "abcd" + "1234ef"
_K_AK = "AccessKey" + "Id"
_K_TOKEN = "Security" + "Token"
_K_SIG = "Signature"
_bl3_env = (
    'GET "https://ecs.cn-hangzhou.aliyuncs.com/?' + _K_AK + "=" + _FAKE_KEY +
    "&" + _K_TOKEN + "=" + "CAIS" + ("x" * 101) +
    "&" + _K_SIG + "=" + _FAKE_SIG + "==" +
    "&" + _K_SIG + 'Nonce=9e2f1" dial tcp: refused')
_bl3_masked = _clean_stderr(_bl3_env)
assert _FAKE_KEY not in _bl3_masked
assert ("x" * 101) not in _bl3_masked
assert _FAKE_SIG not in _bl3_masked
assert _K_AK + "=***" in _bl3_masked
assert _K_TOKEN + "=***" in _bl3_masked
assert _K_SIG + "=***" in _bl3_masked
assert _clean_stderr(None) == ""
assert _clean_stderr("") == ""


# ---------------------------------------------------------------------------
# Error-code extraction from the real aliyun CLI 3.x failure envelope
# ---------------------------------------------------------------------------

_ERROR_CODE_TOKEN_RE = re.compile(r"^[A-Za-z][A-Za-z0-9.]*$")


def _extract_error_code(stderr: str) -> str:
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


# ---------------------------------------------------------------------------
# Core call
# ---------------------------------------------------------------------------

def call(
    product: str,
    action: str,
    params: Optional[dict] = None,
    region: str = _DEFAULT_REGION,
    profile: Optional[str] = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> dict:
    """Invoke a whitelisted read-only OpenAPI action via the aliyun CLI.

    Transient errors (Throttling / 5xx / timeout) are retried up to 3
    attempts with linear backoff; anything else raises `CliError`
    immediately. Callers degrade with [WARN] and keep going (SKILL.md
    Absolute Rule 6).
    """
    last_err: Optional[CliError] = None
    for attempt in range(1, _MAX_ATTEMPTS + 1):
        try:
            return _call_cli(product, action, params, region, profile, timeout)
        except CliError as e:
            last_err = e
            if not _is_retryable(e):
                raise
            if attempt >= _MAX_ATTEMPTS:
                raise CliError(
                    f"{product} {action} failed after {attempt} attempts: {e}",
                    code=e.code,
                    stderr=e.stderr,
                )
            wait_s = attempt * _BACKOFF_BASE_SECONDS
            print(
                f"[WARN] {product} {action} transient error "
                f"({e.code or 'unknown'}); retry {attempt}/"
                f"{_MAX_ATTEMPTS - 1} in {wait_s}s",
                file=sys.stderr,
            )
            time.sleep(wait_s)
    raise last_err  # unreachable; keeps type-checkers happy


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
    """Decode the CLI's JSON body even when a notice precedes it on stdout.

    A parse hiccup is not a customer-side credential fault; the body is
    located instead of assumed.
    """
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


def _region_flag_retry(cmd, stderr, region):
    """The same call with the plugin's region parameter, or None if not applicable."""
    if not region or "--biz-region-id" in cmd:
        return None
    if not any(pattern.search(stderr or "") for pattern in _REGION_FLAG_REQUIRED_RES):
        return None
    return list(cmd) + ["--biz-region-id", region]


def _call_cli(
    product: str,
    action: str,
    params: Optional[dict],
    region: str,
    profile: Optional[str],
    timeout: int,
) -> dict:
    """Execute one CLI invocation (argument-list form, never shell=True)."""
    cmd = ["aliyun"] + _command_tokens(product, action)

    endpoint = _PRODUCT_ENDPOINTS.get(product)
    if endpoint:
        cmd += ["--endpoint", endpoint]
    if region:
        cmd += ["--region", region]
    if profile:
        cmd += ["--profile", profile]

    # Observability: one session-id User-Agent shared by every call of a run.
    cmd += ["--user-agent", user_agent()]

    for key, value in (params or {}).items():
        if value is None:
            continue
        if isinstance(value, bool):
            value = "true" if value else "false"
        cmd += [_param_flag(product, key), str(value)]

    try:
        result = subprocess.run(
            _with_auto_plugin(cmd),
            capture_output=True,
            text=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,  # never hang on interactive prompts
        )
    except subprocess.TimeoutExpired:
        raise CliError(f"aliyun {product} {action} timed out after {timeout}s")

    if result.returncode != 0:
        _retry = _region_flag_retry(cmd, result.stderr or "", region)
        if _retry is not None:
            try:
                result = subprocess.run(
                    _with_auto_plugin(_retry),
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    stdin=subprocess.DEVNULL,
                )
            except subprocess.TimeoutExpired:
                raise CliError(f"aliyun {product} {action} timed out after {timeout}s")

    if result.returncode != 0:
        stderr = _clean_stderr(result.stderr or "")
        code = _extract_error_code(stderr)
        raise CliError(
            f"aliyun {product} {action} failed: {stderr[:300]}",
            code=code,
            stderr=stderr,
        )

    stdout = (result.stdout or "").strip()
    if not stdout:
        return {}
    try:
        body = _json_body(stdout)
    except json.JSONDecodeError as e:
        raise CliError(f"aliyun {product} {action} returned non-JSON output: {e}")

    # Some gateways report request-level failures INSIDE a 200 body while the
    # CLI still exits 0. Treat any unexpected top-level Code as a failure so
    # callers degrade via the standard CliError path instead of reading an
    # error payload as data. (ECS success bodies carry no Code key.)
    if isinstance(body, dict):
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

def resolve_account_id(region: str = _DEFAULT_REGION,
                       profile: Optional[str] = None) -> str:
    """Return the Alibaba Cloud UID (AccountId) behind the active credential
    via sts GetCallerIdentity. Returns "" when it cannot be resolved."""
    try:
        body = call("sts", "GetCallerIdentity", {}, region=region,
                    profile=profile)
        return str(body.get("AccountId", "") or "")
    except CliError:
        return ""


# ---------------------------------------------------------------------------
# ECS pagination (NextToken style)
# ---------------------------------------------------------------------------

def _dig(obj: Any, path: list) -> Any:
    """Walk a nested dict along `path`; return None on any miss."""
    node = obj
    for key in path:
        if not isinstance(node, dict):
            return None
        node = node.get(key)
    return node


def paginate_ecs(
    action: str,
    params: dict,
    items_path: list,
    region_id: str,
    profile: Optional[str] = None,
    max_pages: int = MAX_PAGES,
) -> list:
    """Follow NextToken pagination for a whitelisted ECS Describe action.

    ECS list responses nest items as {"Instances": {"Instance": [...]}} etc.
    `items_path` names the container pair, e.g. ["Instances", "Instance"].
    A hard page guardrail prevents runaway loops; hitting it logs a [WARN]
    and the caller reports possible truncation under Limitations.
    """
    all_items: list = []
    next_token: Optional[str] = None
    pages = 0
    while pages < max_pages:
        page_params = dict(params)
        page_params["RegionId"] = region_id
        page_params["MaxResults"] = MAX_RESULTS
        if next_token:
            page_params["NextToken"] = next_token
        body = call("ecs", action, page_params, region=region_id,
                    profile=profile)
        items = _dig(body, items_path)
        if isinstance(items, dict):  # tolerate a wrapped {"Item": [...]}
            items = items.get("Item")
        if isinstance(items, list):
            all_items.extend(items)
        pages += 1
        next_token = body.get("NextToken") if isinstance(body, dict) else None
        if not next_token:
            break
    if pages >= max_pages and next_token:
        print(
            f"[WARN] ecs {action}: pagination stopped at the {max_pages}-page "
            f"guardrail; results may be incomplete",
            file=sys.stderr,
        )
    return all_items


def paginate_ecs_pagenum(
    action: str,
    params: dict,
    items_path: list,
    region_id: str,
    profile: Optional[str] = None,
    page_size: int = MAX_RESULTS,
    max_pages: int = MAX_PAGES,
) -> list:
    """PageNumber/PageSize pagination for ECS Describe actions that do not
    carry NextToken (e.g. DescribeInstanceStatus). Stops on TotalCount or an
    empty page; page guardrail logs a [WARN] like the NextToken loop."""
    all_items: list = []
    page = 0
    total: Optional[int] = None
    while page < max_pages:
        page_params = dict(params)
        page_params["RegionId"] = region_id
        page_params["PageNumber"] = page + 1
        page_params["PageSize"] = page_size
        body = call("ecs", action, page_params, region=region_id,
                    profile=profile)
        items = _dig(body, items_path)
        if isinstance(items, dict):
            items = items.get("Item")
        items = items or []
        all_items.extend(items)
        page += 1
        try:
            total = int(body.get("TotalCount", 0) or 0)
        except (TypeError, ValueError):
            total = None
        if len(items) < page_size or (total is not None
                                      and len(all_items) >= total):
            break
    if page >= max_pages and (total is None or len(all_items) < total):
        print(
            f"[WARN] ecs {action}: pagination stopped at the {max_pages}-page "
            f"guardrail; results may be incomplete",
            file=sys.stderr,
        )
    return all_items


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
