#!/usr/bin/env python3
"""
sts_token.py -- Caller identity verification helper
====================================================
SECURITY: this script performs one query-class identity check through the
``aliyun`` CLI (``sts get-caller-identity``). It does not read, print, cache,
accept or forward any AccessKey, SecretKey or session token: credentials are
resolved by the CLI default credential chain only. No credential file is
written by this script.

Why this skill checks identity first
------------------------------------
Two of the scenarios in this tier are cross-account by nature (one account
mounts or copies data owned by another account, or a credential of an unknown
principal is being used), so "which account and which principal am I looking
at?" is part of the evidence, not an optional extra. The account number is used
only as a local traceability label in the report; nothing is uploaded.

Usage:
  python3 scripts/sts_token.py
  python3 scripts/sts_token.py --json
  python3 scripts/sts_token.py --profile <cli-profile-name>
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
    """Return the caller identity document, exiting with guidance on failure."""
    _cli.check_cli_available()
    try:
        return _cli.call("sts", "GetCallerIdentity", {}, profile=profile)
    except _cli.ActionNotPermitted as err:  # pragma: no cover - guard
        print(f"[ERROR] {err}", file=sys.stderr)
        sys.exit(1)
    except _cli.CliError as err:
        print(
            f"[ERROR] identity check failed: {err}\n"
            "[ERROR] Next step: configure the default credential chain with "
            "`aliyun configure` (a profile, an instance role or the standard "
            "environment variables). Do not put any key pair on this "
            "command line and do not paste one into a support ticket.",
            file=sys.stderr,
        )
        sys.exit(1)


def derive_uid(identity: dict) -> str:
    """Account UID (AccountId) of the caller, or exit with guidance."""
    uid = _mask_pii(str(identity.get("AccountId") or "").strip())
    if not uid:
        print(
            "[ERROR] the identity response carried no AccountId; the account "
            "scope of the following queries is unknown. Next step: re-check the "
            "credential profile before trusting any inventory result.",
            file=sys.stderr,
        )
        sys.exit(1)
    return uid


def classify_identity(uid: str, identity: dict) -> tuple[str, list[str]]:
    """Build the summary text and key findings for one identity document."""
    arn = str(identity.get("Arn") or "").strip()
    identity_type = str(identity.get("IdentityType") or "not reported")
    principal = str(identity.get("PrincipalId") or "").strip()
    findings = [
        f"Account UID: {uid}",
        f"Identity type: {identity_type}",
        f"ARN: {arn}" if arn else "ARN: not returned by the identity check",
    ]
    if principal:
        findings.append("Principal id returned (masked label only, not a secret)")
    summary = (
        f"Verified the identity behind the active CLI credential: account "
        f"{uid}, identity type {identity_type}. Every inventory result of this "
        f"run describes that account only; resources owned by a different "
        f"account are invisible to these queries."
    )
    return summary, findings


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Verify which Alibaba Cloud account and principal the "
                    "active credential belongs to (query-class identity check).",
    )
    parser.add_argument("--profile", default=None,
                        help="Optional aliyun CLI credential profile name")
    parser.add_argument("--json", action="store_true", help="JSON output")
    args = parser.parse_args()

    identity = get_caller_identity(profile=args.profile)
    uid = derive_uid(identity)
    summary, findings = classify_identity(uid, identity)
    suggestions = [
        "Compare this account number with the account that owns the instance, "
        "the bucket and the image in question: a cross-account integration is "
        "answered differently from a same-account one.",
        "If the account is not the expected one, switch the CLI profile "
        "(--profile <name>) before trusting any inventory.",
        "Continue with collect_integration_context.py for the cloud-side facts.",
    ]

    if args.json:
        print(json.dumps({
            "uid": uid,
            "account_id": identity.get("AccountId"),
            "arn": identity.get("Arn"),
            "identity_type": identity.get("IdentityType"),
            "summary": summary,
            "key_findings": findings,
            "suggestions": suggestions,
        }, indent=2))
    else:
        print("=" * 68)
        print("Caller identity (resolved by the aliyun CLI default chain)")
        print("=" * 68)
        for line in findings:
            label, _, value = line.partition(":")
            print(f"  {label:<20}: {value.strip() or '-'}")
        print("\nSummary")
        print("-------")
        print(summary)
        for tip in suggestions:
            print(f"  - {tip}")

    # An identity check alone never degrades: either it resolved or we exited 1.
    print("\nSTATUS: OK")
    print("NEXT_ACTION: run scripts/collect_integration_context.py --region "
          "<region-id> to build the cloud-side evidence baseline")


if __name__ == "__main__":
    main()
