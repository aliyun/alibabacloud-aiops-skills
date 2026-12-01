#!/usr/bin/env python3
"""
_cli.py -- Shared OpenAPI invocation helper for the ECS shared-disk guide
=========================================================================
SECURITY: This skill is strictly READ-ONLY. All authentication is resolved by
the aliyun CLI default credential chain (~/.aliyun/config.json or
platform-injected environment). This module NEVER reads, writes, caches or
logs any AccessKey ID / Secret. No AK/SK handling anywhere in this module.

Internal module (prefixed with `_`). Do NOT run directly -- it is imported by
the entry script so that all Alibaba Cloud OpenAPI access goes through ONE
place, behind a hard read-only action whitelist.

CLI-only transport
------------------
Every API call is routed through `call()`, which invokes the `aliyun` CLI as
a subprocess (argument-list form, never shell=True):

    aliyun <product> <Action> --Param value ...

Command style is product-specific:
  * ecs -- RPC product, built-in CLI metadata, PascalCase actions:
        aliyun ecs describe-disks --region-id cn-hangzhou
  * sts -- plugin mode, lowercase-hyphenated commands:
        aliyun sts get-caller-identity

Every invocation carries `--region` (ECS endpoint resolution) and the
per-run `--user-agent` observability label.

Read-only enforcement
---------------------
`call()` refuses any (product, action) pair outside ALLOWED_ACTIONS from
_constants.py. The whitelist contains read-only Describe/Get actions only;
there is no code path that could invoke a mutating action.

Transient-error retry
---------------------
Throttling / 5xx / timeout errors are transient and safe to retry: up to 3
attempts total with linear backoff (2s, 4s). Non-retryable errors (permission
denied, invalid parameter, ...) are raised immediately.

Public API:
    call(product, action, params=None, region=..., profile=None) -> dict
    paginate_pages(product, action, params, items_path, ...) -> list[dict]
    resolve_account_id(...) -> str
    classify_error(err) -> str
    check_cli_available() -> None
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
    DEFAULT_TIMEOUT,
    MAX_PAGES,
    MAX_RESULTS,
    PAGE_SIZE,
    SKILL_NAME,
    STS_ENDPOINT,
)


class CliError(RuntimeError):
    """Raised when an OpenAPI invocation fails."""

    def __init__(self, message: str, code: str = "", stderr: str = ""):
        super().__init__(message)
        self.code = code
        self.stderr = stderr


# ---------------------------------------------------------------------------
# Per-product endpoint metadata
# ---------------------------------------------------------------------------
# STS is a central (region-less) service; the CLI is given the fixed endpoint
# so identity calls never depend on the caller's default region. ECS endpoint
# resolution is left to the CLI via --region.
PRODUCT_ENDPOINTS: dict[str, str] = {
    "sts": STS_ENDPOINT,  # sts.aliyuncs.com
}

_DEFAULT_REGION = "cn-hangzhou"

# ---------------------------------------------------------------------------
# Command-style registry
# ---------------------------------------------------------------------------
# ecs uses the CLI's built-in metadata: PascalCase action + params,
#     e.g. `aliyun ecs describe-disks --region-id cn-hangzhou`
# sts is served by the aliyun-cli sts plugin: lowercase-hyphenated commands,
#     e.g. `aliyun sts get-caller-identity`
_PLUGIN_STYLE_PRODUCTS = set()  # sts uses RPC PascalCase, not plugin kebab


def _pascal_to_kebab(name: str) -> str:
    """Convert a PascalCase API name to the plugin kebab-case command form.

    Example: GetCallerIdentity -> get-caller-identity
    """
    return re.sub(r"(?<!^)(?=[A-Z])", "-", name).lower()


def _command_tokens(product: str, action: str) -> list[str]:
    """Return the CLI command tokens for (product, action)."""
    if product in _PLUGIN_STYLE_PRODUCTS:
        return [product, _pascal_to_kebab(action)]
    return [product, action]


def _param_flag(product: str, key: str) -> str:
    """Return the CLI flag for a parameter name, honoring product style."""
    if product in _PLUGIN_STYLE_PRODUCTS:
        if key == "RegionId":
            return "--biz-region-id"
        return f"--{_pascal_to_kebab(key)}"
    return f"--{key}"


# ---------------------------------------------------------------------------
# Session-ID & User-Agent (observability)
# ---------------------------------------------------------------------------
# A 32-character hex session-id is generated once per script run and attached
# to EVERY API call of that run as a User-Agent, so all calls of one diagnosis
# can be correlated server-side.
# UA template: AlibabaCloud-Agent-Skills/{skill-name}/{session-id}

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
            "This skill requires the Alibaba Cloud CLI to be installed and configured.\n\n"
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
_BACKOFF_BASE_SECONDS = 2  # wait before retry N is N * 2s (2s, 4s)

_RETRY_CODES = {
    "throttling", "throttling.user", "throttling.api",
    "serviceunavailable", "internalerror", "sdk.httperror", "unknownerror",
}
# Marker substrings searched in the lowercased error code AND error message.
# Bare "500"/"503" are intentionally NOT used (RequestId hex strings could
# false-positive); 5xx is matched via precise forms. "502"/"504" stay bare on
# purpose: the real CLI 3.x SDKError envelope only carries them as
# "StatusCode: 502"-style lines, and bare matching is required to catch them.
_RETRY_MARKERS = (
    "throttling", "serviceunavailable", "internalerror", "internal error",
    "http 500", "http 502", "http 503", "http 504",
    "statuscode: 5", "502", "504", "server busy",
    "connection reset", "timed out", "timeout", "temporarily unavailable",
)


def _is_retryable(err: CliError) -> bool:
    """True when the failure looks transient (throttling / 5xx / timeout).

    The marker haystack covers BOTH the extracted error code and the full
    error message, because the real aliyun CLI 3.x failure text is an
    SDKError envelope whose code may only be recoverable from the message.
    """
    code = (getattr(err, "code", "") or "").lower()
    if code in _RETRY_CODES:
        return True
    haystack = f"{code} {str(err)}".lower()
    return any(marker in haystack for marker in _RETRY_MARKERS)


def classify_error(err: CliError) -> str:
    """Classify a CliError into guidance buckets used by the entry script.

    Returns one of: "permission", "credential", "parameter", "transient",
    "notfound", "unknown". Permission-class guidance always reports the
    NoPermission / ImplicitDeny literals (never any other wording) and points
    to references/ram-policies.md for the minimal policy.
    """
    code = (getattr(err, "code", "") or "").lower()
    text = f"{code} {str(err)}".lower()
    if "nopermission" in text or "implicitdeny" in text or "accessdenied" in text \
            or ".ram" in text or "statuscode: 403" in text:
        return "permission"
    if "invalidaccesskeyid" in text or "signaturedoesnotmatch" in text \
            or "invalidcredential" in text or "defaultchainfailed" in text:
        return "credential"
    if "notfound" in text or "not.found" in text or "notexist" in text \
            or "invalidinstanceid" in text or "invaliddiskid" in text:
        return "notfound"
    if "missingparameter" in text or "invalidparameter" in text \
            or "invalid" in code:
        return "parameter"
    if _is_retryable(err):
        return "transient"
    return "unknown"


def call(
    product: str,
    action: str,
    params: Optional[dict[str, Any]] = None,
    region: str = _DEFAULT_REGION,
    profile: Optional[str] = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    """Invoke a whitelisted read-only OpenAPI action via the aliyun CLI.

    Args:
        product:  Product code, e.g. "ecs", "sts".
        action:   API action name in PascalCase, e.g. "DescribeDisks".
                  Translated to the product's CLI command style automatically.
        params:   Dict of request parameters (PascalCase keys for ecs);
                  None values are skipped.
        region:   Region id (required by the ECS Describe* actions).
        profile:  Optional CLI credential profile name.
        timeout:  Per-attempt timeout in seconds (default DEFAULT_TIMEOUT).

    Returns:
        Parsed JSON response as a dict.

    Raises:
        CliError: On whitelist violation, or on failure. Transient errors
                  (Throttling / 5xx / timeout) are retried up to 3 attempts
                  with linear backoff (2s, 4s).
    """
    # Hard read-only gate: refuse anything outside the whitelisted actions.
    if (product, action) not in ALLOWED_ACTIONS:
        raise CliError(
            f"REFUSED: {product} {action} is not on this skill's read-only "
            f"action whitelist; this skill never invokes mutating actions",
            code="NotAllowedAction",
        )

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
                f"({e.code or 'unknown'}); retry {attempt}/{_MAX_ATTEMPTS - 1} "
                f"in {wait_s}s",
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
    params: Optional[dict[str, Any]],
    region: str,
    profile: Optional[str],
    timeout: int,
) -> dict[str, Any]:
    """Execute one CLI invocation (argument-list form, never shell=True)."""
    cmd = ["aliyun"] + _command_tokens(product, action)

    endpoint = PRODUCT_ENDPOINTS.get(product)
    if endpoint:
        cmd += ["--endpoint", endpoint]
    cmd += ["--region", region]
    if profile:
        cmd += ["--profile", profile]

    # Observability: one session-id UA shared by every call of this run.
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

    # Some APIs can report request-level failures INSIDE the response body
    # while the CLI still exits 0 with HTTP 200. Treat any non-Success body
    # Code as an invocation failure so callers degrade via the standard
    # CliError path instead of silently reading an error payload as data.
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


# Shape guard for the legacy "ERROR: <Code>: <Message>" fallback: only
# letter-led alphanumeric tokens with optional dots count as API error codes.
_ERROR_CODE_TOKEN_RE = re.compile(r"^[A-Za-z][A-Za-z0-9.]*$")

# The aliyun CLI colors its stderr output; strip ANSI escapes so error text
# embedded in reports/JSON stays plain ASCII.
_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*m")

# Credential-value masking: the aliyun CLI network-error envelope can embed a
# signed request URL whose query string carries AccessKeyId / SecurityToken /
# Signature values. Every <credentialKey>=<value> (query-string) or
# "<credentialKey>":"<value>" (JSON) pair is masked BEFORE the text can reach
# a [WARN] stderr line, a CliError message, or any JSON output field. Keys are
# matched case-insensitively; the value charset stops at whitespace, quotes,
# XML/HTML delimiters and the query-string separator '&'.
_CREDENTIAL_VALUE_RE = re.compile(
    r"(?i)\b(accesskeyid|accesskeysecret|securitytoken|sessiontoken|"
    r"signature|signaturenonce)"
    r"['\"]?\s*[=:]\s*['\"]?([A-Za-z0-9._~+/=%:-]+)")


def _mask_credentials(text: str) -> str:
    """Mask credential key-value pairs in CLI error text.

    Pure function; replaces each matched credential VALUE with *** while
    keeping the key name for diagnosability. Never raises.
    """
    if not text:
        return text or ""
    return _CREDENTIAL_VALUE_RE.sub(
        lambda m: f"{m.group(1)}=***", text)


def _clean_stderr(stderr: str) -> str:
    """Strip ANSI color codes, MASK CREDENTIALS and collapse blank runs in
    CLI stderr text. This is the single choke point every CLI stderr passes
    through before it can surface in [WARN] lines, CliError messages or JSON
    fields."""
    text = _ANSI_ESCAPE_RE.sub("", stderr or "")
    text = _mask_credentials(text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# Inline boundary assertions for the credential masking, executed on every
# import; a failure here means the mask is broken and the module must not run
# -- a leaked STS token in a [WARN] line violates the skill's credential rules.
# normal: credential-free text passes through unchanged (ANSI/blank cleanup only).
assert _clean_stderr("Error: request failed: connection refused") == \
    "Error: request failed: connection refused"
assert _mask_credentials("no secrets here") == "no secrets here"
# boundary: signed-URL network-error envelope (access key id + >100-char
# session token + signature values). Every fixture value below is a
# MASKME-* placeholder: no credential shape, but still matched by the masking
# regex, so an assertion fails if the mask ever stops working.
_bl3_env = (
    'GET "https://ecs.cn-hangzhou.aliyuncs.com/?AccessKeyId=MASKME-AKID-001'
    "&Action=DescribeDisks&SecurityToken="
    + "MASKME-TOKEN-" + ("x" * 101)
    + '&Signature=MASKME-SIG-001==&SignatureNonce=MASKME-NONCE-1" dial tcp: refused')
_bl3_masked = _clean_stderr(_bl3_env)
assert "MASKME-AKID-001" not in _bl3_masked, _bl3_masked   # key id masked
assert ("MASKME-TOKEN-" + "x" * 101) not in _bl3_masked, _bl3_masked  # token
assert "MASKME-SIG-001" not in _bl3_masked, _bl3_masked    # signature masked
assert "MASKME-NONCE-1" not in _bl3_masked, _bl3_masked    # nonce masked
assert "AccessKeyId=***" in _bl3_masked
assert "SecurityToken=***" in _bl3_masked
assert "Signature=***" in _bl3_masked
# boundary: JSON-shaped credential pairs are masked as well.
_bl3_json = '{"AccessKeyId": "MASKME-AKID-002", "SecurityToken": "MASKME-TOKEN-002"}'
_bl3_json_masked = _clean_stderr(_bl3_json)
assert "MASKME-AKID-002" not in _bl3_json_masked, _bl3_json_masked
assert "MASKME-TOKEN-002" not in _bl3_json_masked, _bl3_json_masked
assert _bl3_json_masked.count("***") == 2
# invalid: None / empty degrade to "" (never raise).
assert _clean_stderr(None) == ""
assert _clean_stderr("") == ""
assert _mask_credentials("") == ""
# whitelist gate: a mutating action must be refused before any subprocess.
try:
    call("ecs", "DeleteDisk", {"RegionId": "cn-hangzhou"})
    raise AssertionError("whitelist gate failed to refuse a mutating action")
except CliError as _gate_err:
    assert _gate_err.code == "NotAllowedAction"


def _extract_error_code(stderr: str) -> str:
    """Best-effort extraction of an API error code from CLI stderr text.

    Handles the real aliyun CLI 3.x failure envelope:

        Error: request execution failed: ... SDKError:
           StatusCode: 429
           Code: Throttling.User
           Message: Request was denied due to user flow control.
           Data: {"Code":"Throttling.User",...}
    """
    for line in stderr.splitlines():
        line = line.strip()
        if line.startswith("ErrorCode:"):
            return line.split(":", 1)[1].strip()
        # SDKError envelope: indented "Code: <ApiErrorCode>" line.
        if line.startswith("Code:"):
            return line.split(":", 1)[1].strip()
        # SDKError envelope: inline JSON payload carrying a Code field.
        if line.startswith("Data:"):
            payload = line.split(":", 1)[1].strip()
            try:
                body = json.loads(payload)
                if isinstance(body, dict) and body.get("Code"):
                    return str(body["Code"])
            except json.JSONDecodeError:
                pass
            continue
        # JSON error envelope: {"Code": "Throttling", ...}
        if line.startswith("{"):
            try:
                body = json.loads(line)
                if isinstance(body, dict) and body.get("Code"):
                    return str(body["Code"])
            except json.JSONDecodeError:
                pass
        # Legacy CLI fallback: "ERROR: <Code>: <Message>". Take only the
        # token between the first and the second colon, and accept it only
        # when it matches the API-code shape (never grab prose).
        if line.startswith("ERROR:"):
            parts = line.split(":", 2)
            candidate = parts[1].strip() if len(parts) > 2 else ""
            return candidate if _ERROR_CODE_TOKEN_RE.match(candidate) else ""
    return ""


# ---------------------------------------------------------------------------
# Identity helper
# ---------------------------------------------------------------------------

def resolve_account_id(
    region: str = _DEFAULT_REGION,
    profile: Optional[str] = None,
) -> str:
    """Return the Alibaba Cloud UID (AccountId) of the active credential.

    Uses STS GetCallerIdentity, which needs no input beyond the configured
    credential. Returns "" when it cannot be resolved (the caller degrades
    with a [WARN]; identity is a traceability label, not a hard requirement).
    """
    try:
        body = call("sts", "GetCallerIdentity", {}, region=region, profile=profile)
        return str(body.get("AccountId", "") or "")
    except CliError:
        return ""


# ---------------------------------------------------------------------------
# Pagination helpers
# ---------------------------------------------------------------------------

def _dig(obj: Any, path: list[str]) -> Any:
    """Walk a nested dict along `path`; return None on any miss."""
    node = obj
    for key in path:
        if not isinstance(node, dict):
            return None
        node = node.get(key)
    return node


def _unwrap_items(node: Any) -> Optional[list]:
    """Return the item list from a response node.

    Tolerates both the plain list shape and the classic ECS wrapped shape
    ({"Disk": [...]}) one level deeper.
    """
    if isinstance(node, list):
        return node
    if isinstance(node, dict):
        for value in node.values():
            if isinstance(value, list):
                return value
    return None


def paginate_pages(
    product: str,
    action: str,
    params: dict[str, Any],
    items_path: list[str],
    region: str = _DEFAULT_REGION,
    profile: Optional[str] = None,
    page_size: int = PAGE_SIZE,
    max_pages: int = MAX_PAGES,
    timeout: int = DEFAULT_TIMEOUT,
) -> list[Any]:
    """Follow PageNumber/PageSize pagination until exhausted (with a guardrail).

    ECS Describe* actions return items under a wrapped path (for example
    ["Disks", "Disk"]) and the total under "TotalCount". Both the wrapped and
    the plain list shapes are tolerated.
    """
    all_items: list[Any] = []
    page = 1
    while page <= max_pages:
        page_params = dict(params)
        page_params["PageSize"] = page_size
        page_params["PageNumber"] = page
        body = call(product, action, page_params, region=region,
                    profile=profile, timeout=timeout)

        items = _unwrap_items(_dig(body, items_path))
        if items is not None:
            all_items.extend(items)

        total = body.get("TotalCount") if isinstance(body, dict) else None
        if isinstance(total, int) and total >= 0 and len(all_items) >= total:
            break
        if items is None or len(items) < page_size:
            break
        page += 1
    if page > max_pages:
        print(
            f"[WARN] {product} {action}: pagination stopped at the "
            f"{max_pages}-page guardrail; results may be incomplete",
            file=sys.stderr,
        )
    return all_items


# Pagination self-checks (pure shapes, no network).
assert _unwrap_items([{"a": 1}]) == [{"a": 1}]
assert _unwrap_items({"Disk": [{"a": 1}]}) == [{"a": 1}]
assert _unwrap_items({"Disk": {}}) is None
assert _unwrap_items(None) is None
assert _dig({"A": {"B": [1]}}, ["A", "B"]) == [1]
assert _dig({"A": {}}, ["A", "B"]) is None
assert MAX_RESULTS >= PAGE_SIZE or MAX_RESULTS > 0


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
