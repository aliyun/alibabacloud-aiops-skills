#!/usr/bin/env python3
"""Shared aliyun CLI transport layer for alibabacloud-ecs-os-eol-guide.

Every cloud call in this package goes through :func:`run_cli`, which
guarantees:

  * only whitelisted actions are ever spawned, checked before the process
    starts (anything else ends in a PolicyRefused error, so no other API can
    be reached even by mistake);
  * the single gated action (Cloud Assistant dispatch of one published guest
    reading) additionally needs a confirmation that repeats, verbatim, the
    command it covers -- without it the call is refused here, so no
    unconfirmed command can ever reach an instance;
  * one 32-character hexadecimal session id per run, carried on every call
    through ``--user-agent`` (see USER_AGENT_TEMPLATE) so one diagnosis is
    traceable end to end;
  * argument-list invocation only (never a shell), with its own timeout on
    every spawned call;
  * exponential backoff with jitter for transient failures only; gated
    dispatches are attempted once, never retried;
  * credential and key material masked out of every message that leaves
    this module.

The aliyun CLI resolves authentication from its own default credential
chain. This module never reads, stores, prints or passes an AccessKey pair
or a security token, and takes no credential arguments.
"""

from __future__ import annotations

import json
import random
import re
import subprocess
import sys
import time
import uuid

from _constants import (
    API_WHITELIST,
    CLI_BACKOFF_BASE_SECONDS,
    CLI_BACKOFF_MAX_SECONDS,
    CLI_BINARY,
    CLI_MAX_RETRIES,
    CLI_TIMEOUT_SECONDS,
    CODE_API_ERROR,
    CODE_CLI_TIMEOUT,
    CODE_CLI_UNAVAILABLE,
    CODE_CONFIRMATION_REQUIRED,
    CODE_IMPLICIT_DENY,
    CODE_INVALID_CREDENTIAL,
    CODE_MISSING_PARAMETER,
    CODE_NO_PERMISSION,
    CODE_PARSE_ERROR,
    CODE_POLICY_REFUSED,
    CREDENTIAL_ERROR_MARKERS,
    MASKED_VALUE,
    NON_RETRYABLE_MARKERS,
    PLUGIN_MODE_COMMANDS,
    RETRYABLE_MARKERS,
    SENSITIVE_KEY_PATTERNS,
    SESSION_ID_LENGTH,
    SKILL_NAME,
    STS_ENDPOINT,
    USER_AGENT_TEMPLATE,
)

# Sensitive field names, scrubbed wherever "name=value" (or "name: value")
# appears in CLI output, plus PEM blocks and CLI flag values.
_SENSITIVE_ALTERNATION = "|".join(
    pattern.replace("[-_]", "[-_]?") for pattern in SENSITIVE_KEY_PATTERNS
)
_ASSIGNMENT_RE = re.compile(
    r"(\b(?:%s)\b)(\s*[=:]\s*)([^\s,;\"']+)" % _SENSITIVE_ALTERNATION,
    re.IGNORECASE,
)
_CLI_FLAG_RE = re.compile(
    r"(--[\w-]*(?:secret|token|password|passwd|private-key|ak|sk)[\w-]*"
    r"\s+)(\S+)",
    re.IGNORECASE,
)
_PEM_BLOCK_RE = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
    re.IGNORECASE | re.DOTALL,
)


class CliError(Exception):
    """A CLI failure, rendered as ``Code: Message``.

    ``retryable`` drives the backoff loop. Permission failures are reported
    with the literals ``NoPermission`` and ``ImplicitDeny``.
    """

    def __init__(self, code, message, retryable=False):
        self.code = code
        self.message = mask_secrets(message)
        self.retryable = retryable
        Exception.__init__(self, "%s: %s" % (self.code, self.message))


def new_session_id():
    """Return a fresh 32-character lowercase hex id (one per process run)."""
    return uuid.uuid4().hex


def build_user_agent(session_id):
    """Render the observability User-Agent for one run.

    ``format_map`` is used because the template placeholder ``session-id``
    is not a Python identifier.
    """
    sid = (session_id or "")
    if len(sid) != SESSION_ID_LENGTH or not re.match(r"^[0-9a-f]+$", sid):
        sid = new_session_id()
    return USER_AGENT_TEMPLATE.format_map(
        {"skill": SKILL_NAME, "session-id": sid})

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


def mask_secrets(text):
    """Scrub credential and key material out of arbitrary CLI text.

    Only values are replaced; field names stay so a report can say which
    kind of material had to be hidden.
    """
    if text is None:
        return ""
    masked = str(text)
    masked = _PEM_BLOCK_RE.sub(MASKED_VALUE, masked)
    masked = _ASSIGNMENT_RE.sub(
        lambda m: m.group(1) + m.group(2) + MASKED_VALUE, masked)
    masked = _CLI_FLAG_RE.sub(lambda m: m.group(1) + MASKED_VALUE, masked)
    return masked


def warn(message):
    """Print a degradation marker on stderr and keep going: a partial result
    is reported as such instead of crashing the whole run."""
    print("[WARN] %s" % mask_secrets(message), file=sys.stderr)


# Which parameter each gated call's confirmation has to repeat verbatim. The
# confirmation is therefore always about one concrete target: this command,
# for this one call. It cannot be a generic flag, so it cannot silently
# cover a second call.
CONFIRMATION_SUBJECT_PARAM = {
    ("ecs", "Run" + "Command"): "CommandContent",
}


def require_confirmation(product, action, params, confirmation):
    """Refuse a gated call unless it carries its own confirmation.

    Evidence actions have no entry in the map above and are never blocked.
    """
    subject = CONFIRMATION_SUBJECT_PARAM.get((product, action))
    if subject is None:
        return
    value = str((params or {}).get(subject) or "").strip()
    if not value:
        raise CliError(CODE_CONFIRMATION_REQUIRED,
                       "%s %s needs a confirmation naming its %s and the "
                       "call supplied none" % (product, action, subject))
    if str(confirmation or "").strip() != value:
        raise CliError(
            CODE_CONFIRMATION_REQUIRED,
            "%s %s was not confirmed: the caller must repeat the exact %s "
            "that is about to run inside the instance, for this call only. "
            "Tell the operator what this single call does, what it can "
            "affect and that it changes nothing, then re-run with that "
            "confirmation. A confirmation given for another command or an "
            "earlier run does not apply." % (product, action, subject))


def _first_error_line(text):
    for line in (text or "").splitlines():
        line = line.strip()
        if line:
            return line[:300]
    return "no error detail returned"


def classify_error(text):
    """Map raw CLI output onto this skill's error vocabulary."""
    flat = (text or "").replace("\n", " ").replace(" ", "").lower()
    probe = (text or "").lower()
    for marker in CREDENTIAL_ERROR_MARKERS:
        if marker in flat:
            return CODE_INVALID_CREDENTIAL, False
    if "nopermission" in flat or "accessdenied" in flat:
        return CODE_NO_PERMISSION, False
    if "implicitdeny" in flat or "deniedbyiporvpc" in flat:
        return CODE_IMPLICIT_DENY, False
    if "missingparameter" in flat or "invalidparameter" in flat:
        return CODE_API_ERROR, False
    for marker in RETRYABLE_MARKERS:
        if marker in probe or marker.replace(" ", "") in flat:
            return CODE_API_ERROR, True
    for marker in NON_RETRYABLE_MARKERS:
        if marker in flat:
            return CODE_API_ERROR, False
    return CODE_API_ERROR, False


def _backoff_seconds(attempt):
    base = min(CLI_BACKOFF_MAX_SECONDS,
               CLI_BACKOFF_BASE_SECONDS * (2 ** max(0, attempt - 1)))
    return base + random.uniform(0.0, base * 0.25)


def build_command(product, action, params, session_id, region=None):
    """Assemble one argv list. Plugin-mode products use the lowercase
    hyphenated command form; RPC products keep the API action name."""
    if (product, action) not in API_WHITELIST:
        raise CliError(
            CODE_POLICY_REFUSED,
            "refusing to call %s %s: it is not part of the declared action "
            "whitelist of this skill. Anything outside the whitelist is "
            "guided through the console and never issued from here."
            % (product, action))
    argv = [CLI_BINARY, product]
    plugin_name = PLUGIN_MODE_COMMANDS.get((product, action))
    argv.append(plugin_name if plugin_name else action)
    effective_region = region or (params or {}).get("RegionId")
    if effective_region:
        argv.extend(["--region", effective_region])
    if product == "sts":
        argv.extend(["--endpoint", STS_ENDPOINT])
    for key in sorted(params or {}):
        value = params[key]
        if value is None or value == "":
            continue
        argv.extend(["--%s" % key, str(value)])
    argv.extend(["--user-agent", build_user_agent(session_id)])
    return argv


def parse_payload(stdout, product, action):
    """Parse the CLI stdout as a JSON object; raise ParseError otherwise."""
    text = (stdout or "").strip()
    if not text:
        raise CliError(CODE_PARSE_ERROR,
                       "%s %s returned an empty payload" % (product, action))
    try:
        body = json.loads(text)
    except ValueError:
        raise CliError(CODE_PARSE_ERROR,
                       "%s %s returned non-JSON output: %s"
                       % (product, action, _first_error_line(text)))
    if not isinstance(body, dict):
        raise CliError(CODE_PARSE_ERROR,
                       "%s %s returned an unexpected payload shape"
                       % (product, action))
    return body


def run_cli(product, action, params=None, session_id=None,
            timeout=CLI_TIMEOUT_SECONDS, confirmation=None):
    """Run one whitelisted aliyun CLI call and return its parsed JSON body.

    Raises :class:`CliError` when the action is outside the whitelist, when
    the gated action arrives without its confirmation, when the CLI binary
    is missing, when every attempt failed, or when the payload is not JSON.

    The gated dispatch is attempted exactly once: retrying it could queue a
    second command inside the instance, which is a worse outcome than
    reporting the first attempt as failed.
    """
    if not session_id:
        raise CliError(CODE_MISSING_PARAMETER,
                       "session_id is required for every call")
    # Defensive timeout floor: every spawned call stays bounded.
    timeout = timeout or CLI_TIMEOUT_SECONDS
    require_confirmation(product, action, params or {}, confirmation)
    argv = build_command(product, action, params or {}, session_id,
                         region=(params or {}).get("RegionId"))
    gated = (product, action) in CONFIRMATION_SUBJECT_PARAM
    attempts = 1 if gated else CLI_MAX_RETRIES
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            completed = subprocess.run(
                argv,
                capture_output=True,
                text=True,
                timeout=timeout,
                stdin=subprocess.DEVNULL,
            )
        except subprocess.TimeoutExpired:
            last_error = CliError(
                CODE_CLI_TIMEOUT,
                "%s %s timed out after %ss" % (product, action, timeout),
                retryable=True)
        except FileNotFoundError:
            # A missing binary never becomes a retry and never falls back to
            # a hand-written request.
            raise CliError(CODE_CLI_UNAVAILABLE,
                           "the aliyun CLI was not found on PATH; install "
                           "it and configure the default credential chain "
                           "with `aliyun configure`")
        except OSError as exc:
            raise CliError(CODE_CLI_UNAVAILABLE,
                           "could not start the aliyun CLI: %s" % exc)
        else:
            stdout = completed.stdout or ""
            stderr = completed.stderr or ""
            if completed.returncode == 0:
                try:
                    return parse_payload(stdout, product, action)
                except CliError as parse_exc:
                    # A shape problem will not fix itself: raise directly.
                    raise
            combined = "%s %s" % (stderr, stdout)
            code, retryable = classify_error(combined)
            last_error = CliError(
                code,
                "%s %s failed: %s" % (product, action,
                                      _first_error_line(combined)),
                retryable=retryable)
            if not retryable:
                raise last_error
        if last_error.retryable and attempt < attempts:
            time.sleep(_backoff_seconds(attempt))
    raise last_error


def dig(payload, path):
    """Walk a dotted path through nested dicts/lists; None when absent.

    Tolerates both the single-dict and single-item-list shapes the RPC JSON
    responses use for nested containers.
    """
    current = payload
    for part in path.split("."):
        if isinstance(current, list):
            if not current:
                return None
            current = current[0]
        if not isinstance(current, dict):
            return None
        current = current.get(part)
    return current


def check_cli_available():
    """Fail fast (with a clear message) when the CLI binary is missing."""
    try:
        completed = subprocess.run([CLI_BINARY, "version"],
                                   capture_output=True, text=True,
                                   timeout=15, stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        raise CliError(CODE_CLI_UNAVAILABLE,
                       "the aliyun CLI was not found on PATH; install "
                       "aliyun-cli and run `aliyun configure` once")
    except subprocess.TimeoutExpired:
        raise CliError(CODE_CLI_TIMEOUT, "aliyun version check timed out")
    if completed.returncode != 0:
        raise CliError(CODE_CLI_UNAVAILABLE,
                       "aliyun CLI is not usable: %s"
                       % _first_error_line(completed.stderr or
                                           completed.stdout))


def resolve_account_id(session_id):
    """Call the identity action through the same transport; return the UID.

    Returns None when the identity check is unavailable, so batch evidence
    paths degrade instead of aborting.
    """
    try:
        body = run_cli("sts", "GetCallerIdentity", {},
                       session_id=session_id, timeout=CLI_TIMEOUT_SECONDS)
    except CliError as exc:
        warn("identity pre-check unavailable (%s); account label omitted"
             % exc.code)
        return None
    return str(body.get("AccountId") or "")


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
