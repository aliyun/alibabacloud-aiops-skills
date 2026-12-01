#!/usr/bin/env python3
"""
sts_token.py -- Caller identity verification helper for the
alibabacloud-ecs-local-disk-risk-guide skill.
=====================================================================
SECURITY: READ-ONLY identity check. This script only calls STS
GetCallerIdentity (via the aliyun CLI plugin mode command
`aliyun sts get-caller-identity`) to verify who the current CLI session is.
It performs NO explicit credential handling: it never reads, prints, caches
or transmits any AccessKey / Secret / token. Authentication is resolved
exclusively by the aliyun CLI default credential chain.

The UID it returns is used ONLY as a traceability label ("which account's
resources are visible to these read-only queries"). The agent must never
ask the customer for a UID when it can be derived here, and must declare
the auto-derivation in the report.

Usage:
  python3 sts_token.py
  python3 sts_token.py --json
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
    """Run STS GetCallerIdentity through the shared CLI layer. Exits with
    clear guidance (never an AK/SK request) when the call fails."""
    _cli.check_cli_available()
    try:
        return _cli.call("sts", "GetCallerIdentity", {}, profile=profile)
    except _cli.CliError as e:
        print(
            f"[ERROR] get-caller-identity failed: {e}\n"
            "[ERROR] Next step: check that the aliyun CLI credential chain "
            "is configured (run `aliyun configure`); this skill never "
            "takes AK/SK manually.",
            file=sys.stderr,
        )
        sys.exit(1)


def derive_uid(identity: dict) -> str:
    """Derive the account UID (AccountId) from the caller identity."""
    uid = _mask_pii(str(identity.get("AccountId") or "").strip())
    if not uid:
        print(
            "[ERROR] get-caller-identity returned no AccountId; cannot "
            "derive the UID trace label. Next step: verify the configured "
            "credential belongs to the intended account.",
            file=sys.stderr,
        )
        sys.exit(1)
    return uid


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Verify the current aliyun CLI caller identity via STS "
                    "GetCallerIdentity (read-only, default credential chain)",
    )
    parser.add_argument("--profile", default=None,
                        help="Optional aliyun CLI credential profile name")
    parser.add_argument("--json", action="store_true", help="JSON output")
    args = parser.parse_args()

    identity = get_caller_identity(profile=args.profile)
    uid = derive_uid(identity)
    arn = str(identity.get("Arn") or "")
    identity_type = str(identity.get("IdentityType") or "Unknown")

    summary = (
        f"Verified the account identity behind the configured CLI "
        f"credential. The account UID is {uid} (identity type: "
        f"{identity_type}). All read-only ECS queries of this skill see "
        f"ONLY this account's resources in the region that is passed to "
        f"them -- cross-account instances cannot be verified."
    )
    key_findings = [
        f"Account UID (traceability label): {uid}",
        f"Identity type: {identity_type}",
        f"Credential ARN: {arn}" if arn else "Credential ARN not reported",
        "Visibility scope: this account + the --region-id given per run",
    ]
    suggestions = [
        "Confirm this UID matches the account that owns the ECS instance "
        "before running check_local_disk_risk.py.",
        "If it does not, switch the CLI profile (aliyun configure) -- "
        "this skill never accepts raw credentials.",
    ]

    if args.json:
        print(json.dumps({
            "uid": uid,
            "account_id": identity.get("AccountId"),
            "arn": identity.get("Arn"),
            "identity_type": identity.get("IdentityType"),
            "summary": summary,
            "key_findings": key_findings,
            "suggestions": suggestions,
        }, indent=2))
    else:
        print("=" * 60)
        print("Caller identity (aliyun CLI default credential chain)")
        print("=" * 60)
        print(f"  AccountId (UID) : {uid}")
        print(f"  Arn             : {arn}")
        print(f"  IdentityType    : {identity_type}")
        print("=" * 60)
        print("\nSummary")
        print("-------")
        print("What was checked : the identity attached to the configured "
              "Alibaba Cloud CLI credential.")
        print(f"Key finding     : identity verified; account UID is {uid}, "
              f"type {identity_type}; read-only queries see this account "
              f"and the given region only.")
        print("Next step       : if this is the owning account, run "
              "check_local_disk_risk.py (--inspect / --scan / "
              "--check-disk / --question).")
    print("\nSTATUS: OK")
    print("NEXT_ACTION: run scripts/check_local_disk_risk.py --inspect "
          "--region-id <region> --instance-id <i-...> for the per-instance "
          "local-disk evidence audit")


if __name__ == "__main__":
    main()
