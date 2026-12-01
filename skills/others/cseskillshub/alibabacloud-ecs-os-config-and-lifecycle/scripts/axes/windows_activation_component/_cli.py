#!/usr/bin/env python3
"""
_cli.py -- shared aliyun-CLI layer for the Windows activation & component
install diagnosis skill
==========================================================================
SECURITY: this module performs the skill's ONLY OpenAPI access path. It
invokes the `aliyun` CLI as a subprocess with an argument list -- never a
shell string, never with the shell enabled -- and delegates ALL
authentication to the aliyun CLI default credential chain (environment
variables or the local CLI config file).
This module never reads, writes, caches, prints or forwards any access
key id, key secret or session token, and every script of this skill must
route through call() so the query whitelist below is enforced in code.

Command style (product-specific, aliyun CLI 3.x):
  * ecs -- built-in RPC metadata, PascalCase actions, e.g.
        aliyun ecs describe-instances --region-id cn-hangzhou
  * sts -- served by the sts plugin, lowercase-hyphenated command, e.g.
        aliyun sts get-caller-identity

Call-surface guard: call() refuses any (product, action) pair that is not
in _constants.ACTION_WHITELIST. That whitelist holds NON-MUTATING QUERY
ACTIONS ONLY, so this module cannot reach a write, a dispatch or a
lifecycle action of any cloud product -- there is no confirmation gate to
bypass because there is no mutating code path to gate. Remediation is
emitted by the entry script as guided manual steps for a human operator.

Transient-error retry: Throttling / 5xx / timeout failures are retried
up to 3 attempts with linear backoff (2s, 4s); every other error is
raised immediately as CliError("Code: Message").

Credential masking: every CLI stderr string passes through
_clean_stderr() which strips ANSI colors and masks any
AccessKeyId / SecurityToken / Signature style key-value pair BEFORE the
text can reach a [WARN] line, an error message or report output.

Observability (rule SA-2.11): one 32-char hex session-id per run is
attached to EVERY call as `--user-agent
AlibabaCloud-Agent-Skills/<skill-name>/<session-id>`.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from typing import Any, Optional

from _constants import (
    ACTION_WHITELIST,
    AUTO_QUERY_ACTIONS,
    DEFAULT_TIMEOUT,
    SESSION_ID_HEX_LEN,
    SKILL_NAME,
    STS_ENDPOINT,
)


class CliError(RuntimeError):
    """Raised when an OpenAPI invocation fails or is not whitelisted."""

    def __init__(self, message: str, code: str = "", stderr: str = ""):
        super().__init__(message)
        self.code = code
        self.stderr = stderr


# Central, region-less endpoints that must be pinned explicitly.
PRODUCT_ENDPOINTS = {"sts": STS_ENDPOINT}

# Products whose CLI surface is the plugin mode (lowercase-hyphenated
# commands); RPC products keep the PascalCase action name.
_PLUGIN_STYLE_PRODUCTS = set()  # sts uses RPC PascalCase, not plugin kebab

_FALLBACK_REGION = "cn-hangzhou"


def _pascal_to_kebab(name: str) -> str:
    """Convert a PascalCase API name to the plugin kebab-case command.

    Example: GetCallerIdentity -> get-caller-identity
    """
    return re.sub(r"(?<!^)(?=[A-Z])", "-", name).lower()


def _command_tokens(product: str, action: str) -> list:
    if product in _PLUGIN_STYLE_PRODUCTS:
        return [product, _pascal_to_kebab(action)]
    return [product, action]


def _param_flag(product: str, key: str) -> str:
    if product in _PLUGIN_STYLE_PRODUCTS:
        return "--" + _pascal_to_kebab(key)
    return "--" + key


# ---------------------------------------------------------------------------
# Session-id & User-Agent (observability, SA-2.11)
# ---------------------------------------------------------------------------
# One 32-char lowercase hex session-id is generated per script run and
# attached to EVERY OpenAPI call of that run so all calls of one diagnosis
# can be correlated. An externally supplied SKILL_SESSION_ID env var is
# accepted only when it is exactly 32 hex chars (shared-across-scripts
# mode); anything else is ignored and a fresh id is generated.

_SESSION_ID: Optional[str] = None


def session_id() -> str:
    """Return the per-run 32-char hex session-id (lazily generated)."""
    global _SESSION_ID
    if _SESSION_ID is None:
        env = os.environ.get("SKILL_SESSION_ID", "")
        if re.match(r"^[0-9a-f]{%d}$" % SESSION_ID_HEX_LEN, env or ""):
            _SESSION_ID = env
        else:
            _SESSION_ID = uuid.uuid4().hex
        print("[_cli] session-id: %s" % ("****" + _SESSION_ID[-4:]), file=sys.stderr)
    return _SESSION_ID


def user_agent() -> str:
    """User-Agent attached to every OpenAPI call of this run."""
    return "AlibabaCloud-Agent-Skills/%s/%s" % (SKILL_NAME, session_id())

_user_agent_raw = user_agent



_PACKAGE_NAME = "alibabacloud-ecs-os-config-and-lifecycle"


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
# Call-surface whitelist guard (enforced in code, not only in prose)
# ---------------------------------------------------------------------------

def ensure_whitelisted(product: str, action: str) -> None:
    """Raise CliError unless (product, action) is on the query whitelist."""
    key = "%s:%s" % (product, action)
    if key not in ACTION_WHITELIST:
        raise CliError(
            "refused %s: this skill may call only the non-mutating queries "
            "%s. The refused action is not available here and must not be "
            "attempted through another tool, another profile or a "
            "hand-built request; if it is genuinely needed, hand the step "
            "to a human operator as guided manual work."
            % (key, ", ".join(sorted(ACTION_WHITELIST))),
            code="WhitelistDenied",
        )


def is_auto_query(product: str, action: str) -> bool:
    """True for the non-mutating queries that need no per-call approval."""
    return ("%s:%s" % (product, action)) in AUTO_QUERY_ACTIONS


def mask_secret_text(text: str) -> str:
    """Sanitise untrusted guest / customer text before echoing it anywhere.

    Same choke point used for CLI stderr: ANSI codes stripped, any
    AccessKeyId / SecurityToken / Signature style pair masked.
    """
    return _clean_stderr(text or "")


def check_cli_available() -> None:
    """Ensure the aliyun CLI exists; exit with guidance otherwise."""
    if shutil.which("aliyun") is None:
        print(
            "\n" + "=" * 72 + "\n"
            " aliyun CLI not found\n" + "=" * 72 + "\n"
            "This skill requires the Alibaba Cloud CLI installed and\n"
            "configured with the default credential chain (or run\n"
            "`aliyun configure` first). No credential value is ever passed\n"
            "on the command line by this skill.\n" + "=" * 72,
            file=sys.stderr,
        )
        sys.exit(1)


# ---------------------------------------------------------------------------
# Transient-error retry
# ---------------------------------------------------------------------------

_MAX_ATTEMPTS = 3
_BACKOFF_BASE_SECONDS = 2

_RETRY_CODES = {
    "throttling", "throttling.user", "throttling.api",
    "serviceunavailable", "internalerror", "sdk.httperror", "unknownerror",
}
# Marker substrings searched in the lowercased code AND message. Bare
# "500"/"503" are avoided (RequestId hex false-positives); the CLI 3.x
# SDKError envelope carries 502/504 precisely as "StatusCode: 50x".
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
    haystack = ("%s %s" % (code, str(err))).lower()
    return any(marker in haystack for marker in _RETRY_MARKERS)


# ---------------------------------------------------------------------------
# Credential masking (single choke point for all CLI stderr text)
# ---------------------------------------------------------------------------
_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;]*m")

# The CLI network-error envelope can embed a signed request URL whose
# query string carries temporary credentials. Every
# <credentialKey>=<value> (query string) or "<credentialKey>":"<value>"
# (JSON) pair is masked before the text can reach stderr [WARN] lines or
# report fields. Keys match case-insensitively; the value charset stops
# at whitespace, quotes and the query separator.
_CREDENTIAL_VALUE_RE = re.compile(
    r"(?i)\b(accesskeyid|accesskeysecret|securitytoken|sessiontoken|"
    r"signature|signaturenonce)"
    r"['\"]?\s*[=:]\s*['\"]?([A-Za-z0-9._~+/=%:-]+)")


def _mask_credentials(text: str) -> str:
    """Mask credential key=value pairs in CLI error text. Never raises."""
    if not text:
        return text or ""
    return _CREDENTIAL_VALUE_RE.sub(lambda m: "%s=***" % m.group(1), text)


def _clean_stderr(stderr: str) -> str:
    """Strip ANSI codes, mask credentials, collapse blank line runs."""
    text = _ANSI_ESCAPE_RE.sub("", stderr or "")
    text = _mask_credentials(text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# Inline boundary assertions for the masking (normal / boundary / invalid
# inputs), executed on every import; a failure means the mask is broken and
# this module must not run. Placeholder values below are deliberately
# synthetic -- this file never holds, reads or writes a real credential.
assert _clean_stderr("Error: request failed: connection refused") == \
    "Error: request failed: connection refused"
assert _mask_credentials("no secrets here") == "no secrets here"
_LONG_FAKE = "T" * 101
_env = (
    'GET "https://ecs.cn-hangzhou.aliyuncs.com/?AccessKeyId=AKIDPLACEHOLDER'
    "&Action=DescribeInstances&SecurityToken=" + _LONG_FAKE +
    '&Signature=SIGPLACEHOLDER%3D%3D&SignatureNonce=9e2f1" dial tcp: refused')
_masked = _clean_stderr(_env)
assert "AKIDPLACEHOLDER" not in _masked         # access key id masked
assert _LONG_FAKE not in _masked                # long token masked
assert "SIGPLACEHOLDER" not in _masked          # signature masked
assert "AccessKeyId=***" in _masked
assert "SecurityToken=***" in _masked
assert "Signature=***" in _masked
_json = '{"AccessKeyId": "AKIDPLACEHOLDER", "SecurityToken": "TOKPLACEHOLDER"}'
_json_masked = _clean_stderr(_json)
assert "AKIDPLACEHOLDER" not in _json_masked
assert "TOKPLACEHOLDER" not in _json_masked
assert _json_masked.count("***") == 2
assert _clean_stderr(None) == ""
assert _clean_stderr("") == ""
assert _mask_credentials("") == ""


# ---------------------------------------------------------------------------
# Error-code extraction from the CLI failure envelope
# ---------------------------------------------------------------------------
_ERROR_CODE_TOKEN_RE = re.compile(r"^[A-Za-z][A-Za-z0-9.]*$")


def _extract_error_code(stderr: str) -> str:
    """Best-effort API error code extraction from CLI stderr text.

    Handles the aliyun CLI 3.x SDKError envelope ("Code: <ApiErrorCode>"
    lines, inline JSON payloads) and the legacy "ERROR: <Code>: <Msg>".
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
            except ValueError:
                pass
            continue
        if line.startswith("{"):
            try:
                body = json.loads(line)
                if isinstance(body, dict) and body.get("Code"):
                    return str(body["Code"])
            except ValueError:
                pass
        if line.startswith("ERROR:"):
            parts = line.split(":", 2)
            candidate = parts[1].strip() if len(parts) > 2 else ""
            return candidate if _ERROR_CODE_TOKEN_RE.match(candidate) else ""
    return ""


# ---------------------------------------------------------------------------
# Public call entry
# ---------------------------------------------------------------------------

def call(
    product: str,
    action: str,
    params: Optional[dict] = None,
    region: str = _FALLBACK_REGION,
    timeout: int = DEFAULT_TIMEOUT,
) -> dict:
    """Invoke one whitelisted Alibaba Cloud OpenAPI query via the CLI.

    Args:
        product:  "ecs" or "sts".
        action:   PascalCase API action name (whitelist-checked).
        params:   Request parameters (PascalCase keys); None skipped.
        region:   Region id used for endpoint resolution.
        timeout:  Per-attempt subprocess timeout in seconds (rule 7.6.1).

    Returns:
        Parsed JSON body as dict.

    Raises:
        CliError: whitelist rejection or API failure (transient errors
                  retried up to 3 attempts, linear backoff).
    """
    ensure_whitelisted(product, action)
    last_err: Optional[CliError] = None
    for attempt in range(1, _MAX_ATTEMPTS + 1):
        try:
            return _call_cli(product, action, params, region, timeout)
        except CliError as err:
            last_err = err
            if not _is_retryable(err):
                raise
            if attempt >= _MAX_ATTEMPTS:
                raise CliError(
                    "%s %s failed after %d attempts: %s"
                    % (product, action, attempt, err),
                    code=err.code, stderr=err.stderr)
            wait_s = attempt * _BACKOFF_BASE_SECONDS
            print(
                "[WARN] %s %s transient error (%s); retry %d/%d in %ds"
                % (product, action, err.code or "unknown", attempt,
                   _MAX_ATTEMPTS - 1, wait_s),
                file=sys.stderr,
            )
            time.sleep(wait_s)
    raise last_err  # unreachable; keeps type-checkers happy


def _call_cli(
    product: str,
    action: str,
    params: Optional[dict],
    region: str,
    timeout: int,
) -> dict:
    """Execute one CLI invocation (argument list, never through a shell)."""
    cmd = ["aliyun"] + _command_tokens(product, action)
    endpoint = PRODUCT_ENDPOINTS.get(product)
    if endpoint:
        cmd += ["--endpoint", endpoint]
    cmd += ["--region", region]
    # Observability: one session-id User-Agent shared by every call.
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
            stdin=subprocess.DEVNULL,  # never hang on interactive prompts
        )
    except subprocess.TimeoutExpired:
        raise CliError("aliyun %s %s timed out after %ds"
                       % (product, action, timeout))

    if result.returncode != 0:
        stderr = _clean_stderr(result.stderr or "")
        code = _extract_error_code(stderr)
        raise CliError(
            "aliyun %s %s failed: %s" % (product, action, stderr[:300]),
            code=code, stderr=stderr)

    stdout = (result.stdout or "").strip()
    if not stdout:
        return {}
    try:
        body = json.loads(stdout)
    except ValueError as err:
        raise CliError("aliyun %s %s returned non-JSON output: %s"
                       % (product, action, err))
    if isinstance(body, dict):
        resp_code = str(body.get("Code") or "").strip()
        if resp_code and resp_code not in ("Success", "OK"):
            message = _clean_stderr(str(body.get("Message") or ""))
            raise CliError(
                "aliyun %s %s failed: Code=%s Message=%s"
                % (product, action, resp_code, message[:300]),
                code=resp_code, stderr=message)
    return body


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
