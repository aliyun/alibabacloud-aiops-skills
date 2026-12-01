#!/usr/bin/env python3
"""
sts_token.py -- Caller identity verification helper
====================================================
SECURITY: Non-mutating identity check. This script only calls STS
get-caller-identity to verify who the current aliyun CLI session is. It
performs NO explicit credential handling, never reads or writes any
AccessKey / Secret, and never writes any credential cache file.
Authentication is resolved exclusively by the aliyun CLI default credential
chain. The derived UID is used only as a traceability label and is displayed
masked.

Dual-audience output:
  - Default (human-readable): an identity table plus a plain-language
    "Summary" section (what was checked / what was found / what to do next).
  - --json (for Agents): structured identity fields plus machine-consumable
    "summary" / "key_findings" / "suggestions" fields.

Usage:
  python3 scripts/sts_token.py
  python3 scripts/sts_token.py --json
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
    """Run STS get-caller-identity through the shared CLI layer and return
    the parsed response. Exits with a clear error when the call fails."""
    _cli.check_cli_available()
    try:
        return _cli.call("sts", "GetCallerIdentity", {}, profile=profile)
    except _cli.CliError as e:
        print(
            f"[ERROR] get-caller-identity failed: {e}\n"
            "[ERROR] Next step: check that the aliyun CLI credential chain "
            "is configured (run `aliyun configure`); never pass access keys "
            "manually. If the call was denied (NoPermission / ImplicitDeny), "
            "grant sts:GetCallerIdentity per references/ram-policies.md.",
            file=sys.stderr,
        )
        sys.exit(1)


def derive_uid(identity: dict) -> str:
    """Derive the caller UID (AccountId) from the caller identity."""
    uid = _mask_pii(str(identity.get("AccountId") or "").strip())
    if not uid:
        print(
            "[ERROR] get-caller-identity returned no AccountId; cannot "
            "derive UID. Next step: verify the configured credential belongs "
            "to the intended account.",
            file=sys.stderr,
        )
        sys.exit(1)
    return uid


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Verify the current aliyun CLI caller identity via STS "
                    "get-caller-identity (non-mutating)",
    )
    parser.add_argument("--profile", default=None,
                        help="Optional aliyun CLI credential profile name")
    parser.add_argument("--json", action="store_true", help="JSON output")
    args = parser.parse_args()

    identity = get_caller_identity(profile=args.profile)
    uid = derive_uid(identity)
    masked = _cli.mask_uid(uid)
    arn = str(identity.get("Arn") or "")
    identity_type = str(identity.get("IdentityType") or "Unknown")

    summary = (
        f"Verified the account identity behind the configured CLI "
        f"credential. The account UID is {masked} "
        f"(identity type: {identity_type}). OS-replacement risk checks run "
        f"by this skill cover resources of this account only."
    )
    key_findings = [
        f"Account UID (masked): {masked}",
        f"Identity type: {identity_type}",
        f"Credential ARN: {arn}" if arn else "Credential ARN not reported",
    ]
    suggestions = [
        "Confirm this is the account that owns the target ECS instance "
        "before running the risk-check entry script.",
        "Proceed to os_replace_risk_check.py --instance-id <id> for the "
        "OS-replacement feasibility and risk pre-check.",
    ]

    if args.json:
        print(json.dumps({
            "uid_masked": masked,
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
        print(f"  AccountId (UID) : {masked}  (masked on purpose)")
        print(f"  Arn             : {arn}")
        print(f"  IdentityType    : {identity_type}")
        print("=" * 60)
        print("\nSummary")
        print("-------")
        print("What was checked : the identity attached to your configured "
              "Alibaba Cloud CLI credential.")
        print(f"Key finding      : identity verified. Account UID {masked}; "
              f"identity type {identity_type}.")
        print("Next step        : if this is the expected account, run the "
              "risk-check entry script for the target instance. If not, "
              "switch to the correct credential profile first.")
    print("\nSTATUS: OK")
    print("NEXT_ACTION: run os_replace_risk_check.py --instance-id "
          "<instance-id> to start the OS-replacement risk pre-check")


if __name__ == "__main__":
    main()
