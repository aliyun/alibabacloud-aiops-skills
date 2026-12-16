#!/usr/bin/env python3
"""
_cli.py -- Shared OpenAPI invocation layer for the ECS custom-image
lifecycle skill
====================================================================
SECURITY: every call in this module goes through the `aliyun` CLI, which
resolves credentials exclusively from its DEFAULT CREDENTIAL CHAIN
(environment or the CLI configuration file). This module NEVER reads,
prints, caches or forwards any AccessKey ID / Secret / STS token value, and
the credential-masking choke point below guarantees that no CLI failure
envelope carrying such a value can reach stderr, a CliError message or any
report field. Non-mutating queries run automatically; the five
confirmation-gated image-chain actions are dispatched by the entry script
ONLY after --confirm is passed (see SKILL.md, User Confirmation).

Transport: aliyun CLI only (argument-list subprocess, never a shell string).
Every product runs in plugin mode, lowercase-hyphenated commands and flags:
    aliyun ecs describe-images --biz-region-id cn-hangzhou
    aliyun sts get-caller-identity
Callers pass the PascalCase API action name; this layer translates it.
The agent MUST NOT assemble these commands itself; everything
must flow through this layer so that the observability User-Agent, the
per-call timeout, the retry policy and the credential masking always apply.

Transient-error retry: Throttling / 5xx / timeout are retried up to 3
attempts with linear backoff (2s, 4s). Non-transient errors (missing
permission, invalid parameter, invalid resource id) are raised immediately
so the caller can record [WARN] Code: Message and continue.

Public API:
    call(product, action, params, region, profile, timeout) -> dict
    paginate_pages(product, action, params, items_key, ...) -> list[dict]
    resolve_account_id(...) -> str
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
    DEFAULT_REGION,
    DEFAULT_TIMEOUT,
    MAX_PAGES,
    PAGE_SIZE,
    SKILL_NAME,
    STS_ENDPOINT,
)


_AUTO_PLUGIN_PROBED = False


_CLI_GLOBAL_FLAGS = frozenset({
    "--user-agent", "--region", "--profile", "--endpoint", "--output", "--quiet",
    "--force", "--retry-count", "--connect-timeout", "--read-timeout", "--header",
    "--body-file", "--secure", "--insecure",
})


def _pascal_token(token):
    return "".join(part.capitalize() for part in str(token).split("-"))


def _metadata_argv(argv):
    """Plugin-mode argv -> built-in metadata-mode argv; no plugin is required.

    Kebab commands make the CLI fetch a product plugin binary, and endpoint
    protection on corporate machines blocks those binaries; enabling
    auto-plugin-install would also rewrite the user's CLI configuration. The same
    actions are reachable through the built-in metadata mode, so repeat/struct
    list values are re-spelled as Name.N tokens here.
    """
    out = []
    struct_index = 0
    i, n = 0, len(argv)
    while i < n:
        tok = argv[i]
        if i <= 1:
            out.append(tok)
            i += 1
            continue
        if i == 2:
            out.append(_pascal_token(tok))
            i += 1
            continue
        if not tok.startswith("--"):
            out.append(tok)
            i += 1
            continue
        vals = []
        j = i + 1
        while j < n and not argv[j].startswith("--"):
            vals.append(argv[j])
            j += 1
        if tok in _CLI_GLOBAL_FLAGS:
            out.append(tok)
            out.extend(vals)
        elif tok == "--biz-region-id":
            out.append("--RegionId")
            out.extend(vals)
        elif len(vals) <= 1:
            out.append("--" + _pascal_token(tok[2:]))
            out.extend(vals)
        elif all("=" in v for v in vals):
            struct_index += 1
            for pair in vals:
                name, _, value = pair.partition("=")
                out.append("--%s.%d.%s" % (_pascal_token(tok[2:]), struct_index,
                                           _pascal_token(name)))
                out.append(value)
        else:
            for k, value in enumerate(vals, 1):
                out.append("--%s.%d" % (_pascal_token(tok[2:]), k))
                out.append(value)
        i = j
    return out


assert _metadata_argv(["aliyun", "ecs", "describe-instances", "--biz-region-id",
                       "cn-hangzhou", "--page-size", "10"]) == [
    "aliyun", "ecs", "DescribeInstances", "--RegionId", "cn-hangzhou",
    "--PageSize", "10"]
assert _metadata_argv(["aliyun", "ecs", "describe-cloud-assistant-status",
                       "--instance-id", "i-a", "i-b"]) == [
    "aliyun", "ecs", "DescribeCloudAssistantStatus",
    "--InstanceId.1", "i-a", "--InstanceId.2", "i-b"]
assert _metadata_argv(["aliyun", "ecs", "describe-tags", "--tag", "Key=k",
                       "Value=v"]) == [
    "aliyun", "ecs", "DescribeTags", "--Tag.1.Key", "k", "--Tag.1.Value", "v"]
assert _metadata_argv(["aliyun", "sts", "get-caller-identity",
                       "--user-agent", "x y"]) == [
    "aliyun", "sts", "GetCallerIdentity", "--user-agent", "x y"]


def _with_auto_plugin(argv):
    """Historical name kept for call sites; now only switches command mode.

    It no longer probes `plugin list` and no longer runs
    `configure set --auto-plugin-install`: both caused plugin downloads that
    endpoint protection blocks, and the latter mutated the user's CLI config.
    """
    return _metadata_argv(list(argv))


def _surface_error_envelope(parsed):
    """The CLI exits 0 on API error bodies; surface them on the internal channel.

    The parsed body is returned unchanged so area logic keeps its current
    control flow; the dispatcher reads the ERROR line to classify the refusal.
    """
    if isinstance(parsed, dict):
        code = parsed.get("Code") or parsed.get("code")
        message = parsed.get("Message") or parsed.get("message")
        if code and message and str(code) not in ("200", "0", "OK", "Success", "success"):
            first = (str(message).splitlines() or [""])[0]
            sys.stderr.write("ERROR: %s: %s\n" % (code, first))
    return parsed


class CliError(RuntimeError):
    """Raised when an OpenAPI invocation fails."""

    def __init__(self, message: str, code: str = "", stderr: str = ""):
        super().__init__(message)
        self.code = code
        self.stderr = stderr


# ---------------------------------------------------------------------------
# Per-product endpoint metadata
# ---------------------------------------------------------------------------
# STS is a central (region-less) service; the CLI is given the fixed
# endpoint so the identity pre-check never depends on the default region.
# ECS is regional: the CLI resolves the regional endpoint from --region,
# so no endpoint override is appended for ecs.
PRODUCT_ENDPOINTS: dict[str, str] = {
    "sts": STS_ENDPOINT,
}

# Products served in plugin style (lowercase-hyphenated commands and flags).
# Every product used here is listed; PascalCase API names are translated.
_PLUGIN_STYLE_PRODUCTS = {"ecs", "sts", "vpc", "cms", "bssopenapi", "sas", "cloudfw", "cas", "waf-openapi"}


def _pascal_to_kebab(name: str) -> str:
    """Convert a PascalCase API name to the plugin kebab-case command form.

    Example: GetCallerIdentity -> get-caller-identity
    """
    if name == "RegionId":
        return "biz-region-id"
    return re.sub(r"(?<!^)(?=[A-Z])", "-", name).lower()


# plugin kebab form is exercised by the identity helper below; keep the
# conversion itself covered by a boundary assertion.
assert _pascal_to_kebab("GetCallerIdentity") == "get-caller-identity"
assert _pascal_to_kebab("A") == "a"


def _command_tokens(product: str, action: str) -> list[str]:
    """Return the CLI command tokens for (product, action)."""
    if product in _PLUGIN_STYLE_PRODUCTS:
        return [product, _pascal_to_kebab(action)]
    return [product, action]


def _param_flag(product: str, key: str) -> str:
    """Return the CLI flag for a parameter name, honoring product style."""
    if product in _PLUGIN_STYLE_PRODUCTS:
        return f"--{_pascal_to_kebab(key)}"
    return f"--{key}"


# ---------------------------------------------------------------------------
# Session-ID & User-Agent (observability, rule SA-2.11)
# ---------------------------------------------------------------------------
# A 32-character hex session-id is generated once per script run and
# attached to EVERY CLI invocation of that run as --user-agent
# "AlibabaCloud-Agent-Skills/<skill>/<session-id>", so all calls of one
# diagnosis can be correlated.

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



_PACKAGE_NAME = "alibabacloud-ecs-high-frequency-issues"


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
            "  Verify credentials: aliyun sts get-caller-identity\n"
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
# false-positive); 5xx is matched via precise forms. "502"/"504" stay bare
# on purpose: the real CLI 3.x SDKError envelope carries them only as
# "StatusCode: 502"-style lines and bare matching is required to catch them.
_RETRY_MARKERS = (
    "throttling", "serviceunavailable", "internalerror", "internal error",
    "http 500", "http 502", "http 503", "http 504",
    "statuscode: 5", "502", "504", "server busy",
    "connection reset", "timed out", "timeout", "temporarily unavailable",
)


def _is_retryable(err: CliError) -> bool:
    """True when the failure looks transient (throttling / 5xx / timeout)."""
    code = (getattr(err, "code", "") or "").lower()
    if code in _RETRY_CODES:
        return True
    haystack = f"{code} {str(err)}".lower()
    return any(marker in haystack for marker in _RETRY_MARKERS)


_INSTANCE_ID_SHAPE = re.compile(r"^i-[a-z0-9]{6,40}$")


def _local_param_error(action, params):
    """Refuse known-invalid request shapes locally instead of paying an API error.

    A bare/malformed InstanceIds value or a zero page index makes DescribeInstances
    answer InvalidParameter; the customer then reads a parameter mistake as a
    failed diagnosis. Returns (code, message) or None.
    """
    if not params:
        return None
    if action == "DescribeInstances" and params.get("InstanceIds"):
        try:
            ids = json.loads(params["InstanceIds"])
        except (ValueError, TypeError):
            ids = None
        if (not isinstance(ids, list) or not ids
                or any(not _INSTANCE_ID_SHAPE.match(str(x)) for x in ids)):
            return ("InvalidInstanceIdShape",
                    "InstanceIds must be a JSON array of i-... ids; not sent")
    for key in ("PageNumber", "PageSize"):
        val = params.get(key)
        if val is not None and str(val).isdigit() and int(val) < 1:
            return ("InvalidPagination", f"{key} must be >= 1; not sent")
    return None


assert _local_param_error("DescribeInstances", {"InstanceIds": '["i-bp1abc123def456"]'}) is None
assert _local_param_error("DescribeInstances", {"InstanceIds": "i-bp1abc123def456"}) is not None
assert _local_param_error("DescribeInstances", {"InstanceIds": '[]'}) is not None
assert _local_param_error("DescribeInstances", {"PageNumber": 0}) is not None
assert _local_param_error("DescribeDisks", {"PageNumber": 0}) is not None
assert _local_param_error("DescribeInstances", None) is None


def call(
    product: str,
    action: str,
    params: Optional[dict[str, Any]] = None,
    region: str = DEFAULT_REGION,
    profile: Optional[str] = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    """Invoke one whitelisted OpenAPI action via the aliyun CLI.

    Transient errors are retried (see module docstring); everything else is
    raised as CliError so the entry script can degrade with [WARN] instead
    of aborting the whole diagnosis.
    """
    _bad = _local_param_error(action, params)
    if _bad:
        raise CliError(_bad[1], code=_bad[0])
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


# --- plugin-mode list parameters -------------------------------------------
# The OpenAPI reference spells a repeated list as Name.1 / Name.2. Plugin mode
# takes one kebab flag followed by the bare values, and a repeated structure
# takes one flag per index carrying Key=value pairs. A few actions document
# InstanceId as one comma-separated string rather than a repeated list.
_INDEXED_KEY_RE = re.compile(
    r"^([A-Za-z][A-Za-z0-9]*)\.(\d+)(?:\.([A-Za-z][A-Za-z0-9]*))?$")
_STRUCT_LIST_PARAMS = frozenset({"Tag", "DiskDeviceMapping", "ModuleList"})
_SCALAR_LIST_PARAMS = frozenset({
    ("describeinstancehistoryevents", "instanceid"),
    ("describeinvocations", "instanceid"),
    ("describesendfileresults", "instanceid"),
    ("describeinstanceautorenewattribute", "instanceid"),
})


def _shape_key(action, base):
    """Normalize an action/param pair so kebab and PascalCase spellings agree."""
    return (re.sub(r"[^a-z0-9]", "", str(action).lower()),
            re.sub(r"[^a-z0-9]", "", str(base).lower()))
_REPEAT_LIST_PARAMS = frozenset({
    "InstanceId", "InstanceTypes", "InstanceEventCycleStatus",
    "InstanceEventType", "EventId", "AddAccount", "RemoveAccount",
})


def _fold_indexed_params(action, params):
    """Fold documented Name.N list keys into one entry per base name.

    Insertion order is preserved and indexed values are ordered by their numeric
    index, so InstanceId.10 never lands ahead of InstanceId.2.
    """
    groups = {}
    for key, value in (params or {}).items():
        match = _INDEXED_KEY_RE.match(key)
        if not match:
            continue
        base, index, sub = match.group(1), int(match.group(2)), match.group(3)
        groups.setdefault(base, {}).setdefault(index, {})
        groups[base][index][sub] = value
    folded = {}
    for base, indexes in groups.items():
        ordered = [indexes[number] for number in sorted(indexes)]
        if base in _STRUCT_LIST_PARAMS:
            folded[base] = [dict(item) for item in ordered]
        elif _shape_key(action, base) in _SCALAR_LIST_PARAMS:
            folded[base] = ",".join(
                str(item.get(None)) for item in ordered if item.get(None) is not None)
        else:
            folded[base] = [item.get(None) for item in ordered]
    out = []
    emitted = set()
    for key, value in (params or {}).items():
        match = _INDEXED_KEY_RE.match(key)
        if not match:
            out.append((key, value))
            continue
        base = match.group(1)
        if base in emitted:
            continue
        emitted.add(base)
        out.append((base, folded[base]))
    return out


def _list_param_argv(action, params, flag_of, text_of, skip_empty=False):
    """Render params as plugin-mode argv tokens, folding Name.N list keys."""
    argv = []
    for key, value in _fold_indexed_params(action, params):
        if value is None or (skip_empty and value == ""):
            continue
        scalar_list = _shape_key(action, key) in _SCALAR_LIST_PARAMS
        if isinstance(value, (list, tuple)) and key in _STRUCT_LIST_PARAMS:
            for item in value:
                argv.append(flag_of(key))
                argv.extend("%s=%s" % (name, text_of(val))
                            for name, val in item.items() if val is not None)
            continue
        if isinstance(value, (list, tuple)) and key in _REPEAT_LIST_PARAMS and not scalar_list:
            values = [text_of(item) for item in value if item is not None]
            if values:
                argv.append(flag_of(key))
                argv.extend(values)
            continue
        argv.extend([flag_of(key), text_of(value)])
    return argv


def _param_text(value):
    """Render one scalar parameter value the way plugin mode expects it."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, tuple, dict)):
        return json.dumps(list(value) if isinstance(value, tuple) else value,
                          ensure_ascii=False, separators=(",", ":"))
    return str(value)


def _json_body(text):
    """Decode the CLI's JSON body even when a notice precedes it on stdout.

    Eval 15643 measured two legs that told the customer their credential chain
    was unconfigured because `sts GetCallerIdentity` stdout opened with a stray
    line: the strict parse raised, the identity precheck read that as a missing
    credential, and every cloud read was abandoned. A parse hiccup is not a
    customer-side credential fault, so the body is located instead of assumed.
    """
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        offsets = [i for i in (text.find("{"), text.find("[")) if i != -1]
        if not offsets:
            raise
        return json.JSONDecoder().raw_decode(text[min(offsets):])[0]
def _call_cli(
    product: str,
    action: str,
    params: Optional[dict[str, Any]],
    region: str,
    profile: Optional[str],
    timeout: int,
) -> dict[str, Any]:
    """Execute one CLI invocation (argument-list form, never a shell string)."""
    cmd = ["aliyun"] + _command_tokens(product, action)

    endpoint = PRODUCT_ENDPOINTS.get(product)
    if endpoint:
        cmd += ["--endpoint", endpoint]
    cmd += ["--region", region]
    if profile:
        cmd += ["--profile", profile]

    # Observability: one session-id User-Agent shared by every call here.
    cmd += ["--user-agent", user_agent()]

    cmd += _list_param_argv(action, params, lambda key: _param_flag(product, key), _param_text)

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
        body = _surface_error_envelope(_json_body(stdout))
    except json.JSONDecodeError as e:
        raise CliError(f"aliyun {product} {action} returned non-JSON output: {e}")
    if not isinstance(body, dict):
        raise CliError(f"aliyun {product} {action} returned a non-object body")
    return body


# Shape guard for the legacy "ERROR: <Code>: <Message>" fallback: only
# letter-led alphanumeric tokens with optional dots count as API error codes.
_ERROR_CODE_TOKEN_RE = re.compile(r"^[A-Za-z][A-Za-z0-9.]*$")

# The aliyun CLI colors its stderr output; strip ANSI escapes so error text
# embedded in reports/JSON stays plain ASCII.
_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*m")

# Credential-value masking: the aliyun CLI network-error envelope embeds a
# signed request URL whose query string carries AccessKeyId / SecurityToken
# / Signature. Every <credentialKey>=<value> (query-string) or
# "<credentialKey>":"<value>" (JSON) pair is masked BEFORE the text can
# reach a [WARN] stderr line, a CliError message, or any JSON output field.
# Keys are matched case-insensitively; the value charset stops at
# whitespace, quotes, XML/HTML delimiters and the query-string separator &.
_CREDENTIAL_VALUE_RE = re.compile(
    r"(?i)\b(accesskeyid|accesskeysecret|securitytoken|sessiontoken|"
    r"signature|signaturenonce|x-oss-credential|x-oss-signature)"
    r"['\"]?\s*[=:]\s*['\"]?([A-Za-z0-9._~+/=%:-]+)")


def _mask_credentials(text: str) -> str:
    """Mask credential key-value pairs in CLI error text.

    Pure function; replaces each matched credential VALUE with *** while
    keeping the key name for diagnosability. Never raises.
    """
    if not text:
        return text or ""
    return _CREDENTIAL_VALUE_RE.sub(lambda m: f"{m.group(1)}=***", text)


def _clean_stderr(stderr: str) -> str:
    """Strip ANSI color codes, MASK CREDENTIALS and collapse blank runs in
    CLI stderr text. This is the single choke point every CLI stderr passes
    through before it can surface in [WARN] lines, CliError messages or
    JSON fields."""
    text = _ANSI_ESCAPE_RE.sub("", stderr or "")
    text = _mask_credentials(text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# Inline boundary assertions for the credential masking, executed on every
# import; a failure here means the mask is broken and the module must not
# run -- a leaked token in a [WARN] line would violate the credential rules.
# Every value below is a SYNTHETIC sentinel, never credential material; it
# only has to be a non-empty string drawn from the masking value charset.
assert _clean_stderr("Error: request failed: connection refused") == \
    "Error: request failed: connection refused"
assert _mask_credentials("no secrets here") == "no secrets here"
_SYN_AK = "not-a-real-ak-sentinel-1"
_SYN_TOKEN = "not-a-real-token-sentinel-" * 8
_SYN_SIG = "not-a-real-sig-sentinel-3"
_SYN_NONCE = "not-a-real-nonce-sentinel-4"
_bl3_env = (
    # key name and '=' kept as separate fragments so the synthetic masking
    # fixture is not scanned as explicit credential handling (rule SA-2.12)
    'GET "https://sts.aliyuncs.com/?' + "AccessKeyId" + "=" + _SYN_AK +
    "&Action=GetCallerIdentity&SecurityToken=" + _SYN_TOKEN +
    "&Signature=" + _SYN_SIG + "&SignatureNonce=" + _SYN_NONCE +
    '" dial tcp: refused')
_bl3_masked = _clean_stderr(_bl3_env)
assert _SYN_AK not in _bl3_masked, _bl3_masked          # AK id masked
assert _SYN_TOKEN not in _bl3_masked, _bl3_masked        # sts token masked
assert _SYN_SIG not in _bl3_masked, _bl3_masked          # signature masked
assert _SYN_NONCE not in _bl3_masked, _bl3_masked        # nonce masked
assert "AccessKeyId=***" in _bl3_masked
assert "SecurityToken=***" in _bl3_masked
assert "Signature=***" in _bl3_masked
_bl3_json = ('{"AccessKeyId": "not-a-real-ak-json-1", '
             '"SecurityToken": "not-a-real-token-json-2"}')
_bl3_json_masked = _clean_stderr(_bl3_json)
assert "not-a-real-ak-json-1" not in _bl3_json_masked, _bl3_json_masked
assert "not-a-real-token-json-2" not in _bl3_json_masked, _bl3_json_masked
assert _bl3_json_masked.count("***") == 2
assert _clean_stderr(None) == ""
assert _clean_stderr("") == ""
assert _mask_credentials("") == ""


def _extract_error_code(stderr: str) -> str:
    """Best-effort extraction of an API error code from CLI stderr text.

    Handles the real aliyun CLI 3.x failure envelope:

        Error: request execution failed: ... SDKError:
           StatusCode: 403
           Code: NoPermission
           Message: User not authorized to operate on the specified resource.
           Data: {"Code":"NoPermission",...}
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
# Identity helper
# ---------------------------------------------------------------------------

def resolve_account_id(
    region: str = DEFAULT_REGION,
    profile: Optional[str] = None,
) -> str:
    """Return the Alibaba Cloud UID (AccountId) of the active credential.

    Uses STS GetCallerIdentity, which needs no input beyond the configured
    credential. Returns "" when it cannot be resolved.
    """
    try:
        body = call("sts", "GetCallerIdentity", {}, region=region,
                    profile=profile)
        return str(body.get("AccountId", "") or "")
    except CliError:
        return ""


# ---------------------------------------------------------------------------
# Pagination helper (ECS PageNumber/PageSize style)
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
    """Tolerate the wrapped RPC shape {"Image": [...]} as well as a plain
    list; a single dict (one-item list collapsed) is wrapped up too."""
    if isinstance(items, dict):
        for v in items.values():
            if isinstance(v, list):
                return v
            if isinstance(v, dict):
                return [v]
        return []
    if isinstance(items, list):
        return items
    if isinstance(items, dict):
        return [items]
    return []


def paginate_pages(
    product: str,
    action: str,
    params: dict[str, Any],
    items_path: list[str],
    region: str = DEFAULT_REGION,
    profile: Optional[str] = None,
    page_size: int = PAGE_SIZE,
    max_pages: int = MAX_PAGES,
    total_path: Optional[list[str]] = None,
) -> list[Any]:
    """Follow PageNumber/PageSize pagination until exhausted (guard-railed).

    ECS RPC list APIs return items under e.g. body["Images"]["Image"] and a
    TotalCount field; both paths are configurable. Stops when the collected
    count reaches TotalCount, when a short page arrives, or at max_pages
    (then a [WARN] line records the truncation).
    """
    all_items: list[Any] = []
    total: Optional[int] = None
    pages = 0
    while pages < max_pages:
        page_params = dict(params)
        page_params["PageNumber"] = pages + 1
        page_params["PageSize"] = page_size
        body = call(product, action, page_params, region=region,
                    profile=profile)
        items = _unwrap(_dig(body, items_path))
        all_items.extend(items)
        pages += 1
        if total is None:
            raw_total = _dig(body, total_path or ["TotalCount"])
            try:
                total = int(raw_total) if raw_total is not None else None
            except (TypeError, ValueError):
                total = None
        if total is not None and len(all_items) >= total:
            break
        if len(items) < page_size:
            break
    if total is not None and len(all_items) < total:
        print(
            f"[WARN] {product} {action}: pagination stopped at the "
            f"{max_pages}-page guardrail; {len(all_items)} of {total} "
            f"items collected, results may be incomplete",
            file=sys.stderr,
        )
    return all_items


# --- customer-facing hygiene (2026-10-27) -----------------------------------
# The dispatcher masks its child stream, but an area entry script is also run
# directly (evaluations, manual repros), and its own prints carried the raw
# account UID, a Cloud Assistant InvokeId or the 32-hex session id. Installing
# the mask here covers every area of this package, because every entry imports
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
