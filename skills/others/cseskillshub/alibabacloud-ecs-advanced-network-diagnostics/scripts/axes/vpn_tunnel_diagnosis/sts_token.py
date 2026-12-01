#!/usr/bin/env python3
"""Caller identity check and provenance tag for this skill.

Confirms that the default credential chain resolves, and derives the account
identifiers the report stamps on every finding so an answer can be traced back to
the account it was produced for.

Credential material is never accepted, read or requested here: the provider CLI's
default chain decides who is calling. When this fails, refresh the session with the
own account profile configuration; no key material is ever pasted into the skill.

Usage::

    python3 scripts/sts_token.py            # human readable
    python3 scripts/sts_token.py --json     # machine readable
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Dict, Optional

from _cli import CliError, call_cli, mask_credentials, new_session_id
from _constants import (
    MAX_ATTEMPTS,
    STS_API_VERSION,
    STS_PRODUCT,
    STS_TIMEOUT_SECONDS,
)

_CLI_ACTION = "GetCallerIdentity"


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

def get_caller_identity(
    session_id: Optional[str] = None,
    timeout: int = STS_TIMEOUT_SECONDS,
    attempts: int = MAX_ATTEMPTS,
) -> Dict[str, Any]:
    """Resolve the calling identity, or raise ``CliError``."""
    body = call_cli(
        STS_PRODUCT,
        "GetCallerIdentity",
        session_id=session_id,
        timeout=timeout,
        attempts=attempts,
        cli_action=_CLI_ACTION,
    )
    account_id = str(body.get("AccountId") or "").strip()
    arn = mask_credentials(str(body.get("Arn") or "")).strip()
    user_id = mask_credentials(str(body.get("UserId") or "")).strip()
    return {
        "account_id": account_id,
        "arn": arn,
        "user_id": user_id,
        "identity_type": _identity_type(arn),
        "provenance_tag": uid_tag(account_id),
        "api_version": STS_API_VERSION,
        "raw_keys": sorted(body.keys()),
    }


def uid_tag(account_id: str) -> str:
    return "uid/{0}".format(account_id) if account_id else "uid/unknown"


def _identity_type(arn: str) -> str:
    if not arn:
        return "unknown"
    lowered = arn.lower()
    if ":assumed-role" in lowered:
        return "assumed-role"
    if ":role/" in lowered:
        return "role"
    if ":user/" in lowered:
        return "ram-user"
    return "root-or-subaccount"


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true", help="emit a JSON document")
    parser.add_argument("--timeout", type=int, default=STS_TIMEOUT_SECONDS)
    args = parser.parse_args(argv)

    session_id = new_session_id()
    try:
        identity = get_caller_identity(session_id=session_id, timeout=args.timeout)
    except CliError as exc:
        if exc.is_permission_error:
            print(
                "[WARN] identity check was denied ({0}). Refresh the session through your own "
                "account profile configuration; never paste key material into the skill. "
                "Diagnosis continues with the identity stamp reported as unknown.".format(exc.code),
                file=sys.stderr,
            )
        else:
            print(
                "[WARN] identity check unavailable ({0}). The identity stamp is reported as "
                "unknown.".format(mask_credentials(str(exc))),
                file=sys.stderr,
            )
        if args.json:
            print(json.dumps({"ok": False, "session_id": session_id}, indent=2))
        return 1

    if args.json:
        payload = dict(identity)
        payload["session_id"] = session_id
        print(json.dumps(payload, indent=2, sort_keys=True))
        return 0

    print("session id    : {0}".format(session_id))
    print("account       : {0}".format(identity["account_id"] or "unknown"))
    print("identity type : {0}".format(identity["identity_type"]))
    print("principal arn : {0}".format(identity["arn"] or "unknown"))
    print("provenance    : {0}".format(identity["provenance_tag"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
