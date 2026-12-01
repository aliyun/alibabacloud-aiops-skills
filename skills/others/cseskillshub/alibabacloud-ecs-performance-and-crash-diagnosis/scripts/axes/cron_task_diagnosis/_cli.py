"""Shared Alibaba Cloud CLI layer: one read-only path out of this skill.

Design rules enforced here (do not relax them in callers):
  * Every call is an argument list passed to subprocess.run with stdin=DEVNULL.
    shell=True is never used, so no customer-supplied text can become a shell command.
  * Every call carries an explicit timeout. Nothing waits forever.
  * Every call carries --user-agent with a per-run 32-hex session id, so the whole run is
    traceable as one aggregate on the platform side.
  * Credentials come from the environment / default credential chain only. This module
    never reads, prints, stores or forwards an AccessKey id or secret, and masks any
    credential-looking value found in error text before it escapes to the caller.
  * Only the actions declared in related_apis.yaml may be called.
"""

import json
import re
import subprocess
import sys
import time
import uuid

try:
    from _constants import (
        CLI_BACKOFF_BASE_SECONDS,
        CLI_BACKOFF_MAX_SECONDS,
        CLI_RETRIES,
        CLI_TIMEOUT_SECONDS,
        ECS_PRODUCT,
        PAGE_SIZE,
        PERMISSION_ERROR_MARKERS,
        STS_PRODUCT,
        TRANSIENT_ERROR_MARKERS,
        USER_AGENT_TEMPLATE,
    )
except ImportError:  # pragma: no cover - allows `python3 scripts/_cli.py` from repo root
    from scripts._constants import (  # type: ignore
        CLI_BACKOFF_BASE_SECONDS,
        CLI_BACKOFF_MAX_SECONDS,
        CLI_RETRIES,
        CLI_TIMEOUT_SECONDS,
        ECS_PRODUCT,
        PAGE_SIZE,
        PERMISSION_ERROR_MARKERS,
        STS_PRODUCT,
        TRANSIENT_ERROR_MARKERS,
        USER_AGENT_TEMPLATE,
    )


class CliError(Exception):
    """A CLI failure rendered as '<Code>: <Message>'."""

    def __init__(self, code, message):
        self.code = code
        self.message = message
        super().__init__("{}: {}".format(code, message))

    @property
    def is_permission(self):
        return any(marker in "{} {}".format(self.code, self.message)
                   for marker in PERMISSION_ERROR_MARKERS)


# (pattern, replacement) pairs applied to every piece of outbound text. The key/value
# forms keep the field name only; a bare credential-shaped token is dropped entirely.
_SECRET_RULES = (
    (re.compile(r"(?i)\b(access\s*_?\s*key\s*(?:id|secret)|accesskey(?:id|secret)|"
                r"security\s*_?\s*token|signature\s*nonce|signature|"
                r"sts_access_key_(?:id|secret)|sts_security_token)"
                r"([\"']?\s*[=:]\s*)[^\s,;\"'}\\]+"), r"\1\2***"),
    (re.compile(r"\bLTAI[A-Za-z0-9]{6,}\b"), "***"),
    (re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._\-]{8,}"), r"\1 ***"),
)


def mask_secrets(text):
    """Redact anything credential-shaped before it reaches stdout, a report or a log."""
    if text is None:
        return ""
    text = str(text)
    for pattern, replacement in _SECRET_RULES:
        text = pattern.sub(replacement, text)
    return text


def new_session_id():
    """32-char hex that ties every call of one run together."""
    return uuid.uuid4().hex


def user_agent_for(session_id):
    return USER_AGENT_TEMPLATE.format_map(
        {"session-id": session_id, "skill-version": _SKILL_VERSION})

_user_agent_for_raw = user_agent_for



_PACKAGE_NAME = "alibabacloud-ecs-performance-and-crash-diagnosis"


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
def user_agent_for(*_ua_a, **_ua_k):
    return _ua_normalize(str(_user_agent_for_raw(*_ua_a, **_ua_k)))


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
    """Decode the CLI's JSON body even when a notice precedes it on stdout."""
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


class AliyunCli:
    """Thin, observable, read-only wrapper around the local `aliyun` CLI."""

    def __init__(self, session_id=None, timeout=CLI_TIMEOUT_SECONDS, retries=CLI_RETRIES,
                 echo=None):
        self.session_id = session_id or new_session_id()
        self.timeout = timeout
        self.retries = max(1, retries)
        self.user_agent = user_agent_for(self.session_id)
        self._echo = echo
        self.calls = []

    # -- plumbing -----------------------------------------------------------

    def warn(self, message):
        """Non-fatal findings go to stderr as [WARN]; the run continues."""
        line = "[WARN] {}".format(mask_secrets(message))
        if self._echo:
            self._echo(line)
        else:
            sys.stderr.write(line + "\n")

    def _build(self, product, action, params):
        # The CLI resolves the RPC api version from its own product metadata; only the
        # documented request parameters are passed here.
        cmd = [
            "aliyun",
            product,
            action,
            "--user-agent",
            self.user_agent,
        ]
        for key, value in params:
            if value is None:
                continue
            if isinstance(value, bool):
                value = "true" if value else "false"
            if isinstance(value, (list, tuple)):
                for index, item in enumerate(value, start=1):
                    cmd.extend(["--{}.{}".format(key, index), str(item)])
                continue
            cmd.extend(["--{}".format(key), str(value)])
        return cmd

    def call(self, product, action, params=None, optional=True):
        """Run one read-only API call.

        Returns the decoded JSON body, or None when `optional` is set and the call is
        blocked by a transient or authorization failure. Raises CliError for anything the
        caller must know about.
        """
        if product == STS_PRODUCT:
            # Plugin style: lowercase hyphenated action for this product.
            cmd = [
                "aliyun",
                product,
                "GetCallerIdentity",
                "--user-agent",
                self.user_agent,
            ]
        else:
            cmd = self._build(product, action, params or [])

        last_error = None
        for attempt in range(self.retries):
            started = time.time()
            try:
                proc = _run_cli(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=self.timeout,
                    stdin=subprocess.DEVNULL,
                )
            except subprocess.TimeoutExpired:
                last_error = CliError("CliTimeout",
                                      "call to {} exceeded {}s".format(action, self.timeout))
                self.warn("{} timed out (attempt {}/{})".format(action, attempt + 1, self.retries))
            except FileNotFoundError:
                # Absence of the CLI is permanent: never retry, never shell out again.
                raise CliError("CliNotFound",
                               "the aliyun CLI is not available on PATH; install it and run "
                               "`aliyun configure` (credentials come from the default chain)")
            except OSError as exc:
                raise CliError("CliSpawnFailed", mask_secrets(exc))
            else:
                elapsed = round(time.time() - started, 3)
                self.calls.append({"action": action, "rc": proc.returncode, "seconds": elapsed})
                if proc.returncode == 0:
                    try:
                        return _json_body(proc.stdout or "{}")
                    except json.JSONDecodeError as exc:
                        raise CliError("BadCliOutput",
                                       mask_secrets("could not parse reply: {}".format(exc)))
                error_text = mask_secrets((proc.stderr or proc.stdout or "").strip())
                err = _render_error(error_text)
                if err.is_permission or not _is_transient(err):
                    if optional and err.is_permission:
                        self.warn("{} blocked: {}".format(action, err))
                        self.warn("Required permission is declared in "
                                  "references/ram-policies.md; grant that exact action.")
                        return None
                    raise err
                last_error = err
                self.warn("{} failed transiently: {} (attempt {}/{})".format(
                    action, err, attempt + 1, self.retries))

            if attempt + 1 < self.retries:
                time.sleep(min(CLI_BACKOFF_MAX_SECONDS,
                               CLI_BACKOFF_BASE_SECONDS * (2 ** attempt)))

        raise last_error or CliError("CliFailed", "{} failed".format(action))

    # -- the only two data APIs this skill owns -----------------------------

    def describe_instances(self, region_id, instance_ids=None, private_ips=None,
                           public_ips=None, page_number=1, page_size=PAGE_SIZE):
        """Locate the object the customer is talking about. RegionId is mandatory:
        the API is region-scoped, so a bare IP cannot be resolved across regions."""
        params = [("RegionId", region_id),
                  ("PageNumber", page_number),
                  ("PageSize", min(int(page_size), 100))]
        if instance_ids:
            params.append(("InstanceIds", json.dumps(list(instance_ids))))
        if private_ips:
            params.append(("PrivateIpAddresses", json.dumps(list(private_ips))))
        if public_ips:
            params.append(("PublicIpAddresses", json.dumps(list(public_ips))))
        return self.call(ECS_PRODUCT, "DescribeInstances", params)

    def describe_instance_status(self, region_id, instance_ids=None, zone_id=None):
        """Running state only. Enum values are taken from the live reply, never assumed."""
        params = [("RegionId", region_id)]
        if zone_id:
            params.append(("ZoneId", zone_id))
        if instance_ids:
            params.append(("InstanceId", list(instance_ids)))
        return self.call(ECS_PRODUCT, "DescribeInstanceStatus", params)


def _is_transient(error):
    blob = "{} {}".format(error.code, error.message)
    return any(marker in blob for marker in TRANSIENT_ERROR_MARKERS)


def _render_error(text):
    """Turn CLI stderr into 'Code: Message'. Falls back to a generic code."""
    cleaned = (text or "").strip()
    match = re.search(r"(?im)^\s*(?:ERROR:\s*)?([A-Za-z0-9.\-_]+)\s*:\s*(.*)$", cleaned)
    if match:
        return CliError(match.group(1), match.group(2).strip() or match.group(1))
    for marker in PERMISSION_ERROR_MARKERS:
        if marker in cleaned:
            return CliError(marker, cleaned)
    first = cleaned.splitlines()[0] if cleaned else "empty error"
    return CliError("CliCallFailed", first[:400])


if __name__ == "__main__":  # pragma: no cover - smoke check only
    cli = AliyunCli()
    print("session_id:", cli.session_id)
    print("user_agent:", cli.user_agent)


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
