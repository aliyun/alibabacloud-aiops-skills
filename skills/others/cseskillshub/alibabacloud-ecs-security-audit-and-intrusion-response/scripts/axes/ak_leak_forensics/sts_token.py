"""Resolve the caller identity and emit a non-secret trace tag.

Uses only the default credential chain via the aliyun CLI. On failure it points to
`aliyun configure`; it never asks for, reads, or prints an AccessKey Secret.
"""

import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from _cli import get_caller_identity, CliError, mask_secrets, emit_status  # noqa: E402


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

def _masked(value, keep=4):
    v = str(value or "")
    if len(v) <= keep:
        return "***"
    return "%s****" % v[:keep]


def resolve_identity():
    """Return (ok, info_or_error) for the current credential."""
    try:
        data = get_caller_identity()
    except CliError as exc:
        return False, exc
    info = {
        "identity_type": data.get("IdentityType", ""),
        "account_id": _masked(data.get("AccountId")),
        "user_id": _masked(data.get("UserId")),
        "arn": mask_secrets(data.get("Arn", "")),
        "request_id": data.get("RequestId", ""),
    }
    return True, info


def _print_permission_hint(exc):
    code = getattr(exc, "code", "")
    sys.stderr.write("[WARN] could not resolve caller identity (%s).\n" % code)
    sys.stderr.write(
        "Next: run `aliyun configure` with the default credential chain. "
        "Do not paste an AccessKey Secret into this tool.\n"
    )


def main(argv=None):
    ok, result = resolve_identity()
    if not ok:
        _print_permission_hint(result)
        emit_status("FAIL", "configure_credentials")
        return 2
    sys.stdout.write("caller identity (masked):\n")
    for key in ("identity_type", "account_id", "user_id", "arn"):
        sys.stdout.write("  %-14s %s\n" % (key, result[key]))
    sys.stdout.write("  trace_tag      sts-%s\n" % _masked(result["request_id"], keep=6))
    emit_status("OK", "none")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
