"""Shared transport layer for the aliyun CLI used by this read-only skill.

Responsibilities
    * Build argument-list invocations (never a shell string) for the aliyun CLI.
    * Attach one observability session id per run to every call via User-Agent,
      built from the template AlibabaCloud-Agent-Skills/{skill}/{session-id}.
    * Retry transient failures with backoff, raise everything else.
    * Mask credential material out of any error text before it is surfaced.
    * Enforce a per-call timeout so one slow request cannot hang the report.

Credentials always come from the default credential chain of the locally
configured CLI. This module never reads, stores, prints or passes key material.
"""

import json
import random
import re
import subprocess
import time
import uuid
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from _constants import (
    CLI_BACKOFF_BASE_SECONDS,
    CLI_BACKOFF_MAX_SECONDS,
    CLI_BINARY,
    CLI_MAX_RETRIES,
    CLI_TIMEOUT_SECONDS,
    CODE_API_ERROR,
    CODE_CLI_TIMEOUT,
    CODE_CLI_UNAVAILABLE,
    CODE_IMPLICIT_DENY,
    CODE_INVALID_CREDENTIAL,
    CODE_NO_PERMISSION,
    CODE_PARSE_ERROR,
    CREDENTIAL_ERROR_MARKERS,
    MASKED_VALUE,
    NON_RETRYABLE_MARKERS,
    PLUGIN_MODE_COMMANDS,
    RETRYABLE_MARKERS,
    SENSITIVE_KEY_PATTERNS,
    SKILL_NAME,
    USER_AGENT_TEMPLATE,
)


class CliError(Exception):
    """A CLI or API failure rendered as ``Code: Message``."""

    def __init__(self, code: str, message: str, retryable: bool = False) -> None:
        self.code = code
        self.message = mask_credentials(message)
        self.retryable = retryable
        super().__init__("{0}: {1}".format(self.code, self.message))


def new_session_id() -> str:
    """Return a fresh 32-char hex id, one per skill run."""
    return uuid.uuid4().hex


def build_user_agent(session_id: str) -> str:
    """Return the observability User-Agent for this run."""
    return USER_AGENT_TEMPLATE.format_map(
        {"skill": SKILL_NAME, "session-id": session_id, "skill-version": _SKILL_VERSION}
    )

_build_user_agent_raw = build_user_agent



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
def build_user_agent(*_ua_a, **_ua_k):
    return _ua_normalize(str(_build_user_agent_raw(*_ua_a, **_ua_k)))


_MASK_PATTERNS = [
    re.compile(pattern, re.IGNORECASE) for pattern in SENSITIVE_KEY_PATTERNS
]


def mask_credentials(text: Any) -> str:
    """Redact anything that looks like a credential pair from ``text``.

    Both ``key=value`` and ``key: value`` spellings are collapsed, and bare
    token-like strings following a sensitive key are dropped as well.
    """
    if text is None:
        return ""
    value = text if isinstance(text, str) else str(text)
    for pattern in _MASK_PATTERNS:
        # Collapse both the delimited and the whitespace-separated spelling of a
        # sensitive key followed by its value, leaving the key itself readable.
        value = re.sub(
            r"(?i)(" + pattern.pattern + r")(\s*[=:]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;&}]+)",
            lambda match: match.group(1) + match.group(2) + MASKED_VALUE,
            value,
        )
        value = re.sub(
            r"(?i)(" + pattern.pattern + r")(\s+)(\"[^\"]*\"|'[^']*'|[A-Za-z0-9/+=_-]{8,})",
            lambda match: match.group(1) + match.group(2) + MASKED_VALUE,
            value,
        )
    return value


def classify_error(message: str) -> Tuple[str, bool]:
    """Map a raw failure message onto ``(error_code, retryable)``."""
    lowered = (message or "").lower()
    if CODE_IMPLICIT_DENY.lower() in lowered:
        return CODE_IMPLICIT_DENY, False
    if CODE_NO_PERMISSION.lower() in lowered or "accessdenied" in lowered:
        return CODE_NO_PERMISSION, False
    for marker in CREDENTIAL_ERROR_MARKERS:
        if marker in lowered:
            return CODE_INVALID_CREDENTIAL, False
    for marker in NON_RETRYABLE_MARKERS:
        if marker in lowered:
            return CODE_API_ERROR, False
    for marker in RETRYABLE_MARKERS:
        if marker in lowered:
            return CODE_API_ERROR, True
    return CODE_API_ERROR, False


def _action_token(product: str, action: str) -> str:
    """Resolve the CLI command form for an action.

    Plugin-style products use the lowercase-hyphenated subcommand, RPC-style
    products keep the PascalCase action name.
    """
    mapped = PLUGIN_MODE_COMMANDS.get((product.lower(), action))
    if mapped:
        return mapped
    return action


def build_command(
    product: str,
    action: str,
    params: Optional[Dict[str, Any]] = None,
    session_id: str = "",
) -> List[str]:
    """Assemble the argv list for one CLI call, User-Agent included."""
    command = [CLI_BINARY, product, _action_token(product, action)]
    for key in sorted((params or {}).keys()):
        value = (params or {})[key]
        if value is None or value == "":
            continue
        command.append("--{0}".format(key))
        command.append(str(value))
    command.append("--user-agent")
    command.append(build_user_agent(session_id))
    return command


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


_REGION_FLAG_REQUIRED_RES = (
    re.compile(r"missing required parameter\(s\):\s*--biz-region-id"),
    re.compile(r"--biz-region-id is required"),
)


def _region_flag_retry(cmd, stderr, region=None):
    """The same call with the plugin's region parameter, or None if not applicable."""
    if "--biz-region-id" in cmd:
        return None
    if not any(pattern.search(stderr or "") for pattern in _REGION_FLAG_REQUIRED_RES):
        return None
    if not region:
        for flag in ("--RegionId", "--region-id", "--region"):
            if flag in cmd:
                index = cmd.index(flag)
                if index + 1 < len(cmd):
                    region = cmd[index + 1]
                    break
    if not region:
        return None
    return list(cmd) + ["--biz-region-id", region]


def _run_cli(argv, timeout, region=None, **kwargs):
    """One CLI invocation; the plugin-region refusal is retried once."""
    completed = subprocess.run(_with_auto_plugin(argv), timeout=timeout, **kwargs)
    if completed.returncode != 0:
        stderr = completed.stderr or ""
        if isinstance(stderr, bytes):
            stderr = stderr.decode("utf-8", "replace")
        retry = _region_flag_retry(argv, stderr, region)
        if retry is not None:
            completed = subprocess.run(_with_auto_plugin(retry), timeout=timeout, **kwargs)
    return completed


def run_cli(
    product: str,
    action: str,
    params: Optional[Dict[str, Any]] = None,
    session_id: Optional[str] = None,
    timeout: int = CLI_TIMEOUT_SECONDS,
    retries: int = CLI_MAX_RETRIES,
    warnings: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Execute one read-only CLI call and return the decoded JSON payload.

    Transient failures are retried with jittered backoff. A non-retryable
    failure raises :class:`CliError` carrying a ``Code: Message`` payload.
    """
    if session_id is None:
        session_id = new_session_id()
    params = dict(params or {})

    command = build_command(product, action, params, session_id)
    last_error: Optional[CliError] = None

    for attempt in range(1, max(1, retries) + 1):
        try:
            completed = _run_cli(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=timeout,
                check=False,
                universal_newlines=True,
                region=params.get("RegionId"),
            )
        except subprocess.TimeoutExpired:
            last_error = CliError(
                CODE_CLI_TIMEOUT,
                "{0} {1} did not return within {2}s".format(product, action, timeout),
                retryable=True,
            )
            if warnings is not None:
                warnings.append(
                    "retry {0}/{1} after a {2}s timeout on {3} {4}".format(
                        attempt, retries, timeout, product, action
                    )
                )
            time.sleep(_backoff(attempt))
            continue
        except FileNotFoundError:
            raise CliError(
                CODE_CLI_UNAVAILABLE,
                "the aliyun CLI was not found on PATH; install it and run aliyun configure",
                retryable=False,
            )
        except OSError as exc:  # pragma: no cover - environment specific
            raise CliError(CODE_CLI_UNAVAILABLE, mask_credentials(exc), retryable=False)

        if completed.returncode == 0:
            stdout = completed.stdout or ""
            stderr = mask_credentials(completed.stderr or "")
            if stderr.strip() and warnings is not None:
                warnings.append("cli notice from {0} {1}: {2}".format(product, action, stderr.strip()))
            return parse_payload(stdout, product, action)

        detail = mask_credentials(
            (completed.stderr or "") + " " + (completed.stdout or "")
        ).strip()
        code, retryable = classify_error(detail)
        last_error = CliError(code, "{0} {1} failed: {2}".format(product, action, detail), retryable)
        if not retryable:
            raise last_error
        if warnings is not None:
            warnings.append(
                "retry {0}/{1} after transient failure on {2} {3}".format(
                    attempt, retries, product, action
                )
            )
        time.sleep(_backoff(attempt))

    assert last_error is not None
    raise last_error


def _backoff(attempt: int) -> float:
    """Exponential backoff with jitter, capped by ``CLI_BACKOFF_MAX_SECONDS``."""
    delay = CLI_BACKOFF_BASE_SECONDS * (2 ** max(0, attempt - 1))
    delay = min(delay, CLI_BACKOFF_MAX_SECONDS)
    return delay * (0.7 + 0.6 * random.random())


def parse_payload(stdout: str, product: str, action: str) -> Dict[str, Any]:
    """Decode the JSON body printed by the CLI, tolerating stray log noise."""
    text = (stdout or "").strip()
    if not text:
        return {}
    start = _first_json_offset(text)
    if start is None:
        raise CliError(
            CODE_PARSE_ERROR,
            "{0} {1} returned no parsable JSON body".format(product, action),
            retryable=False,
        )
    try:
        decoded, _ = json.JSONDecoder().raw_decode(text[start:])
    except ValueError as exc:
        raise CliError(
            CODE_PARSE_ERROR,
            mask_credentials("{0} {1} returned malformed JSON: {2}".format(product, action, exc)),
            retryable=False,
        )
    if isinstance(decoded, list):
        return {"items": decoded}
    if isinstance(decoded, dict):
        return decoded
    return {"value": decoded}


def _first_json_offset(text: str) -> Optional[int]:
    offsets = [index for index in (text.find("{"), text.find("[")) if index != -1]
    if not offsets:
        return None
    return min(offsets)


def paginate(
    product: str,
    action: str,
    base_params: Dict[str, Any],
    list_key: str,
    session_id: str,
    page_size: int,
    max_pages: int,
    warnings: Optional[List[str]] = None,
    nested_keys: Sequence[str] = (),
    timeout: int = CLI_TIMEOUT_SECONDS,
) -> Tuple[List[Dict[str, Any]], str]:
    """Page through a list action with PageNumber/PageSize.

    Returns the collected items plus a status token: ``ok`` when the walk
    finished inside ``max_pages``, ``truncated`` when the ceiling was hit.
    """
    items: List[Dict[str, Any]] = []
    page = 1
    total_seen = 0
    while page <= max_pages:
        params = dict(base_params)
        params["PageSize"] = page_size
        params["PageNumber"] = page
        payload = run_cli(
            product,
            action,
            params,
            session_id=session_id,
            timeout=timeout,
            warnings=warnings,
        )
        batch = _extract_items(payload, list_key, nested_keys)
        total_seen = _extract_total(payload, nested_keys) or total_seen
        items.extend(batch)
        if not batch:
            return items, "ok"
        if total_seen and len(items) >= total_seen:
            return items, "ok"
        if len(batch) < page_size:
            return items, "ok"
        page += 1
    if warnings is not None:
        warnings.append(
            "stopped paging {0} {1} after {2} pages ({3} of {4} reported records)".format(
                product, action, max_pages, len(items), total_seen or "unknown"
            )
        )
    return items, "truncated"


def _unwrap(payload: Dict[str, Any], nested_keys: Iterable[str]) -> Any:
    node: Any = payload
    for key in nested_keys:
        if not isinstance(node, dict):
            return None
        node = node.get(key)
    return node


def _extract_items(
    payload: Dict[str, Any], list_key: str, nested_keys: Sequence[str]
) -> List[Dict[str, Any]]:
    container = _unwrap(payload, nested_keys)
    if isinstance(container, list):
        return [item for item in container if isinstance(item, dict)]
    if isinstance(container, dict):
        candidate = container.get(list_key)
        if isinstance(candidate, list):
            return [item for item in candidate if isinstance(item, dict)]
        if isinstance(candidate, dict):
            nested = candidate.get(list_key)
            if isinstance(nested, list):
                return [item for item in nested if isinstance(item, dict)]
    if isinstance(payload, dict):
        loose = payload.get(list_key)
        if isinstance(loose, list):
            return [item for item in loose if isinstance(item, dict)]
    return []


def _extract_total(payload: Dict[str, Any], nested_keys: Sequence[str]) -> int:
    container = _unwrap(payload, nested_keys)
    for source in (container, payload):
        if isinstance(source, dict):
            for key in ("TotalCount", "totalCount", "Total"):
                try:
                    return int(source.get(key) or 0)
                except (TypeError, ValueError):
                    continue
    return 0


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
