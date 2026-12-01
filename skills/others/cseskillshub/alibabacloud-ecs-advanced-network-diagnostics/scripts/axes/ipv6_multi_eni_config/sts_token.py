#!/usr/bin/env python3
"""
sts_token.py -- Caller identity verification helper (read-only)
==============================================================
SECURITY: READ-ONLY identity check. This script calls the STS
GetCallerIdentity query and nothing else. It performs no explicit credential
handling at all: it never reads, prints, stores or asks for an AccessKey pair
or a security token. Credentials are resolved by the aliyun CLI default
credential chain, and a failure here is reported as a configuration problem
with the documented next step (`aliyun configure`).

Purpose inside this skill
-------------------------
The account UID obtained here is used only as a traceability label in the
diagnosis report (which account's resources were inspected). No parameter of
the IPv6 / ENI diagnosis can be filled in from it: the region and the
instance id must come from the customer, because they cannot be derived from
a credential.

Usage
-----
    python3 sts_token.py
    python3 sts_token.py --json
    python3 sts_token.py --profile <cli-profile-name>
"""

from __future__ import annotations

import argparse
import json
import sys

import _cli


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

def get_caller_identity(profile: str | None = None) -> dict:
    """Return the caller identity document, or exit with clear guidance."""
    _cli.check_cli_available()
    try:
        return _cli.call("sts", "GetCallerIdentity", {}, profile=profile)
    except _cli.CliError as err:
        print(
            f"[ERROR] get-caller-identity failed: {err}",
            file=sys.stderr,
        )
        print(
            "[ERROR] Next step: configure the aliyun CLI default credential "
            "chain by running `aliyun configure`. This skill never accepts an "
            "AccessKey pair from the user.",
            file=sys.stderr,
        )
        sys.exit(1)


def derive_uid(identity: dict) -> str:
    """Return the AccountId (UID) reported by the identity document."""
    uid = _mask_pii(str(identity.get("AccountId") or "").strip())
    if not uid:
        print(
            "[ERROR] get-caller-identity returned no AccountId, so the "
            "traceability label cannot be derived. Next step: confirm the "
            "configured credential belongs to the account you intend to "
            "inspect.",
            file=sys.stderr,
        )
        sys.exit(1)
    return uid


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Verify the aliyun CLI caller identity via STS GetCallerIdentity "
            "(read-only) and label the diagnosis with the account UID."
        ),
    )
    parser.add_argument(
        "--profile", default=None,
        help="Optional aliyun CLI credential profile name.",
    )
    parser.add_argument("--json", action="store_true", help="JSON output.")
    args = parser.parse_args()

    identity = get_caller_identity(profile=args.profile)
    uid = derive_uid(identity)
    arn = str(identity.get("Arn") or "")
    identity_type = str(identity.get("IdentityType") or "Unknown")

    summary = (
        "Verified which account stands behind the configured CLI credential. "
        "The account UID is " + uid + " (identity type: " + identity_type +
        "). The IPv6 / ENI diagnosis run by this skill reports resources "
        "visible to this account only."
    )
    key_findings = [
        "Account UID (auto-derived via aliyun sts get-caller-identity): " + uid,
        "Identity type: " + identity_type,
        "Credential ARN: " + (arn if arn else "not reported by the API"),
    ]
    suggestions = [
        "Check that this UID is the account that owns the instance before "
        "reading the diagnosis report.",
        "Continue with scripts/ipv6_eni_diagnosis.py --region-id <region> "
        "--instance-id <id>; the UID does not have to be passed again.",
    ]

    if args.json:
        print(json.dumps({
            "uid": uid,
            "account_id": identity.get("AccountId"),
            "arn": identity.get("Arn"),
            "identity_type": identity.get("IdentityType"),
            "source": "aliyun sts get-caller-identity",
            "summary": summary,
            "key_findings": key_findings,
            "suggestions": suggestions,
        }, indent=2))
    else:
        print("=" * 66)
        print("Caller identity (resolved by the aliyun CLI default chain)")
        print("=" * 66)
        print(f"  AccountId (UID) : {uid}")
        print(f"  Arn             : {arn if arn else 'not reported'}")
        print(f"  IdentityType    : {identity_type}")
        print("=" * 66)
        print("\nSummary")
        print("-------")
        print(summary)
        print("\nNext step")
        print("---------")
        for line in suggestions:
            print(f"  - {line}")

    print("\nSTATUS: OK")
    print("NEXT_ACTION: run scripts/ipv6_eni_diagnosis.py with --region-id "
          "and --instance-id to collect the IPv6 / ENI evidence chain")


if __name__ == "__main__":
    main()
