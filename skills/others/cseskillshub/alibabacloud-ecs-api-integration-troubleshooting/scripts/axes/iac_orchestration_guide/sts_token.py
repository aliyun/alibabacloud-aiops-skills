"""Credential preflight for the default ``aliyun`` CLI credential chain.

Uses the plugin-style identity echo call (``aliyun sts get-caller-identity``,
API version ``2015-04-01``) to answer the question that a RAM denial can never
answer on its own: *which principal* actually signed the failed call.

This module never reads, prints, stores or asks for an AccessKey pair or a
security token; when the credential chain is unusable it points the customer at
``aliyun configure`` instead.
"""

import _cli
from _cli import CliError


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

def get_caller_identity():
    """Return the parsed identity document of the active credentials."""
    return _cli.call_sts()


def identity_label(identity):
    """Short traceability tag: account + principal type + principal name."""
    if not identity:
        return "unknown"
    account = str(identity.get("AccountId") or identity.get("accountId") or "unknown")
    kind = str(identity.get("IdentityType") or identity.get("identityType") or "unknown")
    arn = str(identity.get("Arn") or identity.get("arn") or "")
    principal = arn.rsplit("/", 1)[-1] if arn else str(
        identity.get("UserId") or identity.get("PrincipalId") or "unknown")
    return "account=%s type=%s principal=%s" % (account, kind.lower(), principal)


def preflight():
    """Return ``(ok, identity_or_none, guidance_lines)`` without raising."""
    guidance = []
    try:
        identity = get_caller_identity()
    except CliError as exc:
        if exc.code == "CliUnavailable":
            guidance.append(
                "The aliyun CLI was not found on PATH. Install it, then run "
                "`aliyun configure` with the default credential chain.")
        else:
            guidance.append(
                "The identity echo call failed (%s). Run `aliyun configure` to repair the "
                "default credential chain. Do not paste AccessKey pairs or security tokens "
                "into this session." % exc.code)
        guidance.append(
            "Without an effective identity, every read-only fact below is unavailable; "
            "the report falls back to error-body analysis and customer self-check steps.")
        return False, None, guidance
    guidance.append("Effective identity: %s" % identity_label(identity))
    guidance.append(
        "All read-only calls below are scoped to THIS account and to the RegionId you pass; "
        "cross-account resources and customer-local files are never visible to them.")
    return True, identity, guidance


if __name__ == "__main__":
    ok, doc, lines = preflight()
    for line in lines:
        print(line)
    print("STATUS: %s" % ("OK" if ok else "FAIL"))
    print("NEXT_ACTION: %s" % ("proceed to the analysis sub-command"
                               if ok else "repair the credential chain, then re-run preflight"))
