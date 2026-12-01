"""Credential identity probe for the ECS disk initialization guide.

Runs the plugin-style ``aliyun sts get-caller-identity`` command through the
shared CLI layer, so the agent can state which account a report was produced for.
Only the default profile chain of the local CLI is used; this module never
accepts, reads, prints or stores key material. If the identity call fails, the
guidance is always "configure the local profile", never "paste your keys".
"""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from _cli import AliyunClient, CliError, redact

MASK_KEEP = 4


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

def uid_label(account_id: Optional[str]) -> str:
    """Return a short, non-sensitive label for an account identifier."""
    if not account_id:
        return "unknown"
    text = str(account_id)
    if len(text) <= MASK_KEEP:
        return text
    return "****%s" % text[-MASK_KEEP:]


def fetch_identity(client: Optional[AliyunClient] = None) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Return ``(identity, failure_reason)``; exactly one of them is set."""
    cli = client or AliyunClient()
    try:
        payload = cli.caller_identity()
    except CliError as exc:
        return None, redact("%s: %s" % (exc.code, exc.message))
    identity = {
        "account_id": payload.get("AccountId") or payload.get("accountId"),
        "user_id": payload.get("UserId") or payload.get("userId"),
        "arn": payload.get("Arn") or payload.get("arn"),
        "identity_type": payload.get("IdentityType") or payload.get("identityType"),
        "session_id": cli.session_id,
    }
    if not identity["account_id"]:
        return None, "MalformedIdentity: the identity response carried no account id"
    identity["uid_label"] = uid_label(identity["account_id"])
    return identity, None


def configure_hint(reason: str) -> str:
    """Actionable guidance for a failed identity check, without any key request."""
    return (
        "Cannot confirm the calling identity (%s). Configure the local CLI "
        "profile with `aliyun configure` using a RAM sub-account that has the "
        "permissions listed in references/ram-policies.md, then re-run. "
        "Never paste AccessKey pairs or session tokens into this session."
        % reason
    )
