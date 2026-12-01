"""Shared Alibaba Cloud CLI layer for this skill.

Rules implemented here:

* one argument list per call, never a shell string, and ``stdin`` detached;
* a timeout on every single subprocess invocation;
* a user agent of ``AlibabaCloud-Agent-Skills/<skill>/<session-id>`` attached to every call;
* backoff and retry only for transient service errors, immediate failure otherwise;
* credential-looking values masked out of every string this module returns or prints;
* no credential handling of any kind: the ambient CLI profile is the only source.
"""

import base64
import json
import re
import shutil
import subprocess
import time
import uuid

from _constants import (
    API_WHITELIST,
    AUTH_ERROR_CODES,
    CLI_TIMEOUT_SECONDS,
    ECS_PRODUCT,
    INVOCATION_MAX_POLLS,
    INVOCATION_POLL_INTERVAL_SECONDS,
    MAX_PARAM_LENGTH,
    PARAM_PATTERNS,
    REFUSAL_PATTERNS,
    RETRY_BACKOFF_BASE_SECONDS,
    RETRY_MAX_ATTEMPTS,
    SKILL_NAME,
    STS_CALLER_IDENTITY_ACTION,
    STS_CALLER_IDENTITY_SUBCOMMAND,
    STS_PRODUCT,
    STS_TIMEOUT_SECONDS,
    TRANSIENT_ERROR_CODES,
    UA_PREFIX,
    UA_TEMPLATE,
)

# Values that must never leave the process in clear text.
SENSITIVE_KEYS = (
    "AccessKeyId",
    "AccessKeySecret",
    "SecurityToken",
    "Signature",
    "Password",
    "PrivateKey",
)

# Rejects any attempt to smuggle a key or a token through the command line: the ambient
# CLI profile is the only authentication source this skill uses.
_CREDENTIAL_FLAG_PATTERN = re.compile(r"^--(ram-|sts)?[-_]?(access[-_]?key|accesskey|token)\b",
                                      re.IGNORECASE)

_MASK_PATTERN = re.compile(
    r"(?i)\b(" + "|".join(SENSITIVE_KEYS) + r")\b(\s*[=:]\s*)([^\s,;&\"']{4,})"
)
_TEMPORARY_TOKEN_PATTERN = re.compile(r"\b(?:STS|TMP)Token-[A-Za-z0-9._-]{8,}\b")
_ACCESS_KEY_SHAPE_PATTERN = re.compile(r"\bLTAI[A-Za-z0-9]{6,}\b")
_ERROR_CODE_PATTERN = re.compile(r"ErrorCode:\s*([A-Za-z0-9._-]+)")

PLACEHOLDER = "%PARAM%"


class CliError(Exception):
    """A CLI or gate failure with a code, so callers degrade instead of guessing."""

    def __init__(self, code, message, action=None, retryable=False):
        super(CliError, self).__init__("%s: %s" % (code, message))
        self.code = code
        self.message = message
        self.action = action
        self.retryable = retryable

    def as_finding(self):
        return {"code": self.code, "message": self.message, "action": self.action}


def mask(text):
    """Redact credential-looking values before text is printed or stored."""
    if text is None:
        return ""
    masked = _MASK_PATTERN.sub(lambda m: "%s%s***" % (m.group(1), m.group(2)), str(text))
    masked = _TEMPORARY_TOKEN_PATTERN.sub("***", masked)
    return _ACCESS_KEY_SHAPE_PATTERN.sub("***", masked)


def warn(message):
    """Degradation signal for the caller: warn on stderr and keep going."""
    print("[WARN] %s" % mask(message))


def new_session_id():
    return uuid.uuid4().hex


def build_user_agent(session_id):
    return UA_TEMPLATE.format(prefix=UA_PREFIX, skill=SKILL_NAME, session_id=session_id)

_build_user_agent_raw = build_user_agent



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
def build_user_agent(*_ua_a, **_ua_k):
    return _ua_normalize(str(_build_user_agent_raw(*_ua_a, **_ua_k))) + " skill-version/" + _SKILL_VERSION


def require_cli():
    if not shutil.which("aliyun"):
        raise CliError(
            "CliNotFound",
            "the aliyun command line tool is not available in PATH; install it and configure a "
            "local profile, this skill never accepts an access key through chat",
        )


def _error_code(blob):
    match = _ERROR_CODE_PATTERN.search(blob or "")
    candidates = [match.group(1)] if match else []
    lowered = (blob or "").lower()
    for literal in list(AUTH_ERROR_CODES) + sorted(TRANSIENT_ERROR_CODES):
        if literal.lower() in lowered:
            candidates.append(literal)
    if "is not a valid api" in lowered:
        candidates.append("NotAValidApi")
    for suffix in ("NotFound", "InvalidParameter", "MissingParameter", "InvalidInstance"):
        if suffix.lower() in lowered:
            candidates.append(suffix)
    return candidates[0] if candidates else "CliCallFailed"


def _parse_json(stdout, action):
    text = (stdout or "").strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except ValueError:
        raise CliError(
            "UnparseableResponse",
            "the response of %s is not valid JSON: %s" % (action, text[:400]),
            action=action,
        )


def _check_whitelist(product, action):
    if (product, action) not in API_WHITELIST:
        raise CliError(
            "ActionNotWhitelisted",
            "%s:%s is not in the API whitelist of this skill, refusing to call it"
            % (product, action),
            action="%s:%s" % (product, action),
        )


def build_argv(product, action, params, user_agent, region_id=None, subcommand=None):
    argv = [product, subcommand or action]
    if region_id:
        argv += ["--region", str(region_id)]
    for key in sorted(params or {}):
        value = params[key]
        if value is None:
            continue
        argv.append("--%s" % key)
        if isinstance(value, bool):
            argv.append("true" if value else "false")
        elif isinstance(value, (list, tuple, dict)):
            argv.append(json.dumps(value, separators=(",", ":")))
        else:
            argv.append(str(mask(str(value))))
    argv += ["--user-agent", user_agent]
    return argv


def call_api(
    product,
    action,
    params=None,
    *,
    session_id,
    timeout=CLI_TIMEOUT_SECONDS,
    region_id=None,
    subcommand=None,
    attempts=RETRY_MAX_ATTEMPTS,
):
    """Run one CLI call and return the decoded response as a dictionary.

    Raises :class:`CliError` immediately for contract or parameter failures, and after
    the retry budget for transient service errors.
    """
    _check_whitelist(product, action)
    require_cli()
    user_agent = build_user_agent(session_id)
    argv = build_argv(product, action, params or {}, user_agent, region_id, subcommand)
    for flag in argv:
        if _CREDENTIAL_FLAG_PATTERN.match(flag):
            raise CliError(
                "CredentialFlagRejected",
                "this skill authenticates through the default credential chain only",
                action=action,
            )

    last_error = None
    for attempt in range(1, max(1, int(attempts)) + 1):
        try:
            completed = subprocess.run(
                ["aliyun"] + argv,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            last_error = CliError(
                "CliTimeout",
                "%s did not answer within %s seconds" % (action, timeout),
                action=action,
                retryable=True,
            )
        else:
            if completed.returncode == 0:
                return _parse_json(completed.stdout, action)
            blob = mask("%s\n%s" % (completed.stdout or "", completed.stderr or ""))
            code = _error_code(blob)
            last_error = CliError(
                code,
                (blob.strip() or "the call failed without a message")[:900],
                action=action,
                retryable=code in TRANSIENT_ERROR_CODES,
            )
            if code not in TRANSIENT_ERROR_CODES:
                raise last_error

        if attempt < max(1, int(attempts)):
            warn("retrying %s after %s (attempt %s/%s)"
                 % (action, last_error.code, attempt, attempts))
            time.sleep(RETRY_BACKOFF_BASE_SECONDS * attempt)

    raise last_error or CliError("CliCallFailed", "%s failed" % action, action=action)


def safe_call(product, action, params=None, **kwargs):
    """Call and degrade: return ``(payload, error)`` and never raise."""
    try:
        return call_api(product, action, params, **kwargs), None
    except CliError as error:
        warn("%s %s" % (action, error))
        return None, error


def get_caller_identity(session_id):
    """Account self-check through the plugin-mode STS call."""
    return call_api(
        STS_PRODUCT,
        STS_CALLER_IDENTITY_ACTION,
        {},
        session_id=session_id,
        timeout=STS_TIMEOUT_SECONDS,
        subcommand=STS_CALLER_IDENTITY_SUBCOMMAND,
        attempts=1,
    )


def query_instances(region_id, instance_ids, session_id):
    """Class A: instance facts including the security groups the instance is attached to."""
    params = {"RegionId": region_id, "PageSize": 50}
    if instance_ids:
        params["InstanceIds"] = list(instance_ids)
    return safe_call(ECS_PRODUCT, "DescribeInstances", params, session_id=session_id,
                     region_id=region_id)


def query_instance_status(region_id, instance_ids, session_id):
    """Class A: lifecycle state, the precondition for any in-guest reading."""
    params = {"RegionId": region_id, "PageSize": 50}
    for index, instance_id in enumerate(instance_ids or [], start=1):
        params["InstanceId.%s" % index] = instance_id
    return safe_call(ECS_PRODUCT, "DescribeInstanceStatus", params, session_id=session_id,
                     region_id=region_id)


def query_region_resource(region_id, session_id):
    """Class A: confirms the region answers, used to settle claims about a location."""
    return safe_call(
        ECS_PRODUCT,
        "DescribeAvailableResource",
        {"RegionId": region_id, "DestinationResource": "InstanceType"},
        session_id=session_id,
        region_id=region_id,
    )


# ---------------------------------------------------------------------------
# Guest command composition and the refusal gate
# ---------------------------------------------------------------------------

def _shell_single_quote(value):
    # POSIX: close the quoted word, add an escaped quote, reopen it.
    return "'" + value.replace("'", "'\\''") + "'"


def assert_not_refused(command):
    """Second, independent gate: a composed command must match no refusal pattern."""
    for pattern in REFUSAL_PATTERNS:
        if re.search(pattern, command):
            raise CliError(
                "CommandRefused",
                "the composed command matches the refusal pattern %s; this skill only performs "
                "configuration checks, so the change has to be applied by the customer" % pattern,
            )
    return command


def compose_guest_command(command_template, param_name, param_value):
    """Interpolate one validated value into a whitelisted single-line command."""
    needs_placeholder = PLACEHOLDER in command_template
    if needs_placeholder and not param_value:
        raise CliError(
            "MissingParameter",
            "this guest command needs --param %s=<value>" % (param_name or "value"),
        )
    if not needs_placeholder and param_value:
        raise CliError(
            "UnexpectedParameter",
            "this guest command takes no parameter; the whitelist has no free-form argument",
        )
    if not needs_placeholder:
        return assert_not_refused(command_template)

    raw = str(param_value)
    if len(raw) > MAX_PARAM_LENGTH:
        raise CliError("InvalidParameter", "the parameter value is too long")
    pattern = PARAM_PATTERNS.get(param_name or "")
    if pattern is None:
        raise CliError(
            "InvalidParameter",
            "no accepted value shape is registered for this placeholder",
        )
    if not pattern.match(raw):
        raise CliError(
            "InvalidParameter",
            "the parameter value does not match the accepted shape for this placeholder",
        )
    return assert_not_refused(command_template.replace(PLACEHOLDER, _shell_single_quote(raw)))


# ---------------------------------------------------------------------------
# Cloud Assistant invocation polling
# ---------------------------------------------------------------------------

TERMINAL_INVOCATION_STATUSES = frozenset(
    {
        "Success",
        "Finished",
        "Failed",
        "PartialFailed",
        "Stopped",
        "Timeout",
        "Error",
        "Cancelled",
    }
)


def _invocation_list(payload):
    try:
        return payload["Invocations"]["Invocation"] or []
    except (KeyError, TypeError):
        return []


def _instances_of(invocation):
    return invocation.get("InvokeInstances", {}).get("InvokeInstance") or []


def invocation_status(payload):
    for invocation in _invocation_list(payload):
        for instance in _instances_of(invocation):
            return instance.get("InvocationStatus") or invocation.get("InvokeStatus") or "Unknown"
        if invocation.get("InvokeStatus"):
            return invocation["InvokeStatus"]
    return "Unknown"


def wait_for_invocation(invoke_id, region_id, session_id, timeout=CLI_TIMEOUT_SECONDS):
    """Poll one invocation until it settles. Returns ``(payload, error)``."""
    last_payload = None
    for _ in range(INVOCATION_MAX_POLLS):
        payload, error = safe_call(
            ECS_PRODUCT,
            "DescribeInvocations",
            {"RegionId": region_id, "InvokeId": invoke_id, "IncludeOutput": True},
            session_id=session_id,
            timeout=timeout,
        )
        if error is not None:
            return last_payload, error
        last_payload = payload
        if invocation_status(payload) in TERMINAL_INVOCATION_STATUSES:
            return payload, None
        time.sleep(INVOCATION_POLL_INTERVAL_SECONDS)
    return last_payload, CliError(
        "InvocationNotSettled",
        "invocation %s did not settle within %s polls" % (invoke_id, INVOCATION_MAX_POLLS),
    )


def _decode_output(raw):
    if not raw:
        return ""
    try:
        return base64.b64decode(raw, validate=True).decode("utf-8", "replace")
    except Exception:
        # Not every region or CLI version encodes the field; fall back to the text.
        return str(raw)


def invocation_rows(payload):
    """Return ``[{instanceId, status, exitCode, output}]`` with output masked."""
    rows = []
    for invocation in _invocation_list(payload or {}):
        for instance in _instances_of(invocation):
            rows.append(
                {
                    "instanceId": instance.get("InstanceId"),
                    "status": instance.get("InvocationStatus") or invocation.get("InvokeStatus"),
                    "exitCode": instance.get("ExitCode"),
                    "output": mask(_decode_output(instance.get("Output"))),
                }
            )
    return rows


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
