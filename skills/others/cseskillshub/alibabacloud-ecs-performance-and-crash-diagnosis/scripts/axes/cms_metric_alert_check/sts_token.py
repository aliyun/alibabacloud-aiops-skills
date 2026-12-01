"""Credential self check for the alibabacloud-ecs-performance-and-crash-diagnosis: cms-metric-alert-check skill.

Answers one question before any cloud query is trusted: which identity is this
run actually using?  That matters here because a monitoring resource that is
"invisible" is usually visible to a different account, region, or resource
group context rather than missing.

Credentials come from the default credential chain of the CLI.  This module
never accepts, reads, stores, or prints an AccessKey or a token; on failure it
points at `aliyun configure` and stops.
"""

import sys

import _cli
import _constants as C


# --- customer-facing hygiene (P0-2): never print a raw UID / InvokeId / session id
import re as _re
import sys as _sys


def _mask_pii(text):
    if not isinstance(text, str):
        return text
    text = _re.sub(r"(?<!\d)(1\d{15})(?!\d)", lambda m: "****" + m.group(1)[-4:], text)
    text = _re.sub(r"\bt-([a-z0-9]{6,})\b", lambda m: "t-****" + m.group(1)[-4:], text)
    text = _re.sub(r"\b([0-9a-f]{32})\b", lambda m: "****" + m.group(1)[-4:], text)
    return text


class _MaskedStdout(object):
    def __init__(self, stream):
        self._stream = stream

    def write(self, data):
        return self._stream.write(_mask_pii(data))

    def __getattr__(self, name):
        return getattr(self._stream, name)


_sys.stdout = _MaskedStdout(_sys.stdout)
# --- end hygiene

def get_caller_identity(session_id=""):
    """Return the caller identity as a dict, or None when it cannot be read."""
    argv = [C.CLI_BINARY, "sts", C.STS_ACTION_STYLE]
    try:
        body = _cli.run_argv(argv, session_id=session_id,
                             timeout=C.DEFAULT_TIMEOUT_SECONDS)
    except _cli.CliError as exc:
        _cli.warn("caller identity unavailable (%s)" % exc)
        return None
    if not isinstance(body, dict) or not body:
        return None
    return {
        "account_id": str(body.get("AccountId", "")),
        "user_id": str(body.get("UserId", "")),
        "arn": _cli.mask_secrets(body.get("Arn", "")),
        "identity_type": str(body.get("IdentityType", "")),
        "raw": sorted(body.keys()),
    }


def describe(identity):
    if not identity:
        return ("caller identity: UNAVAILABLE - run `aliyun configure` in the "
                "default credential chain, then retry; never pass an AccessKey "
                "to this skill")
    label = "caller identity: account=%s type=%s" % (
        identity["account_id"] or "unknown",
        identity["identity_type"] or "unknown",
    )
    if identity["arn"]:
        label += " arn=%s" % identity["arn"]
    return label


def main(argv=None):
    session_id = _cli.new_session_id()
    identity = get_caller_identity(session_id)
    print(describe(identity))
    if not identity:
        print("NEXT_ACTION: configure the default credential chain with "
              "`aliyun configure`, then re-run this check")
        return 1
    print("STATUS: " + C.STATUS_OK)
    return 0


if __name__ == "__main__":
    sys.exit(main())
