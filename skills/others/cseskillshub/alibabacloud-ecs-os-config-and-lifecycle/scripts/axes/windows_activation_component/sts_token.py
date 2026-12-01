#!/usr/bin/env python3
"""
sts_token.py -- credential / account-context pre-check for the Windows
activation & component install diagnosis skill
=========================================================================
SECURITY: resolves the active identity via the aliyun CLI default
credential chain only (environment variables or the local CLI config --
never a credential value passed on the command line, never read, printed
or stored by this skill). On failure the ONLY guidance printed is to run
`aliyun configure`; this script never asks for an access key id or
secret.

Usage (run FIRST, before the diagnosis entry script):

    python3 scripts/sts_token.py

Output contract (stdout):
    STATUS: OK | FAIL
    ACCOUNT_UID: <uid>            (when OK)
    IDENTITY_TYPE: <type>         (when OK)
    REGION_HINT: <region>         (default region of the active profile)
    NEXT_ACTION: <instruction>    (always)

Exit codes: 0 = OK, 2 = credential/authorization problem, 1 = other.
"""

from __future__ import annotations

import sys

from _cli import CliError, call, check_cli_available, session_id
from _constants import API_VERSIONS, SKILL_NAME

# Auth-class error codes we surface verbatim (platform rule: use
# NoPermission / ImplicitDeny style literals for authorization gaps).
_AUTH_CODES = (
    "noPermission".lower(),
    "implicitdeny".lower(),
    "invalidaccesskeyid".lower(),
    "signaturedoesnotmatch".lower(),
    "invalidsecuritytoken".lower(),
    "securitytokenexpired".lower(),
    "sdk.invalidcredential".lower(),
    "defaultchainfailed".lower(),
    "missingsecuritytoken".lower(),
    "expiredststoken".lower(),
)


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

def get_caller_identity(region: str = "cn-hangzhou") -> dict:
    """Return {account_uid, identity_type, region, session_id} or raise."""
    body = call("sts", "GetCallerIdentity", {}, region=region)
    return {
        "account_uid": str(body.get("AccountId", "") or ""),
        "identity_type": str(body.get("IdentityType", "") or ""),
        "region": region,
        "session_id": session_id(),
    }


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if any(arg in ("-h", "--help") for arg in argv):
        print("Usage: python3 scripts/sts_token.py [--region <region-id>]")
        print()
        print("Read-only credential / account-context pre-check: runs sts "
              "GetCallerIdentity through the aliyun CLI default credential "
              "chain (no credential value is accepted, read or printed).")
        print("Output contract: STATUS: OK|FAIL, ACCOUNT_UID, IDENTITY_TYPE, "
              "REGION_HINT, SESSION_ID, NEXT_ACTION.")
        print("Exit codes: 0 = OK, 2 = credential/authorization problem, "
              "1 = other.")
        return 0
    region = "cn-hangzhou"
    if "--region" in argv:
        try:
            region = argv[argv.index("--region") + 1]
        except IndexError:
            pass
    check_cli_available()
    print("=== %s identity pre-check (sts %s) ==="
          % (SKILL_NAME, API_VERSIONS["sts"]))
    try:
        ident = get_caller_identity(region=region)
    except CliError as err:
        code = (err.code or "").lower()
        auth = any(a in code for a in _AUTH_CODES) or "credential" in str(
            err).lower()
        print("STATUS: FAIL")
        print("ERROR: %s: %s" % (err.code or "Unknown", str(err)[:200]))
        if auth:
            print("NEXT_ACTION: The active aliyun CLI credential is "
                  "missing or not authorized (NoPermission / ImplicitDeny "
                  "style failure). Ask the user to configure a valid "
                  "profile with `aliyun configure` (default credential "
                  "chain only) and ensure the actions listed in "
                  "references/ram-policies.md are granted. Never pass "
                  "credential values on the command line.")
        else:
            print("NEXT_ACTION: Record the [WARN] above and retry once; "
                  "if it persists, abort and report -- do not fall back "
                  "to ad-hoc CLI calls.")
        return 2 if auth else 1
    print("STATUS: OK")
    print("ACCOUNT_UID: %s" % ident["account_uid"])
    print("IDENTITY_TYPE: %s" % ident["identity_type"])
    print("REGION_HINT: %s" % ident["region"])
    print("SESSION_ID: %s" % ident["session_id"])
    print("NEXT_ACTION: run scripts/diagnose_windows_activation_"
          "components.py with the customer's instance id or public IP")
    return 0


if __name__ == "__main__":
    sys.exit(main())
