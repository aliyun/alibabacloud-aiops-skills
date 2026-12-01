#!/usr/bin/env python3
"""Credential sanity check for the service-linked-role guide skill.

Calls the read-only STS GetCallerIdentity action (plugin mode, lowercase
hyphen) through the shared CLI layer to confirm that a default-chain
credential exists and to derive an account-id tail for report traceability.

This module NEVER reads, prints, or asks for an access key / secret: if the
CLI has no usable credential the fix is `aliyun configure`, done by the
customer in their own shell.
"""

import sys

from _cli import CliError, new_session_id, run_aliyun
from _constants import STS_PRODUCT, STS_TIMEOUT_SECONDS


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

def get_caller_identity(session_id=None):
    """Return {'account_uid_tail': 'xxxx', 'arn_tail': '...'} or raise CliError."""
    session_id = session_id or new_session_id()
    data = run_aliyun(
        STS_PRODUCT,
        "GetCallerIdentity",  # plugin mode: lowercase-hyphen action name
        params=None,
        timeout=STS_TIMEOUT_SECONDS,
        session_id=session_id,
    )
    account = str(data.get("AccountId", ""))
    arn = str(data.get("Arn", ""))
    if not account:
        raise CliError("NoIdentity", "STS returned no AccountId")
    return {
        "account_uid_tail": account[-4:] if len(account) >= 4 else account,
        "identity_arn_tail": arn[-60:] if len(arn) > 60 else arn,
        "session_id": session_id,
    }


def main():
    try:
        identity = get_caller_identity()
    except CliError as exc:
        print("[WARN] caller identity check failed: %s" % exc.code, file=sys.stderr)
        print("Hint: run `aliyun sts get-caller-identity` yourself; if it fails, "
              "configure credentials for the default chain with `aliyun configure`. "
              "This skill never handles key material for you.", file=sys.stderr)
        return 1
    print("account_uid_tail=%s" % identity["account_uid_tail"])
    print("identity_arn_tail=%s" % identity["identity_arn_tail"])
    print("session_id=%s" % identity["session_id"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
