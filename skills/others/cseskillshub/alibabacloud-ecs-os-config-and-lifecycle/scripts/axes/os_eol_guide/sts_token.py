#!/usr/bin/env python3
"""
sts_token.py -- Caller identity verification helper
====================================================
SECURITY: this script performs one query-only identity check
(``aliyun sts get-caller-identity`` through the shared CLI layer). It makes
no change-class call of any kind, never reads, writes, caches or prints any
AccessKey pair or security token, and takes no credential arguments:
authentication is resolved exclusively by the aliyun CLI default credential
chain.

Dual-audience output:
  * default (human-readable): an identity table plus a plain-language
    Summary section (what was checked / what was found / what to do next);
  * --json (for agents): structured identity fields plus machine-consumable
    summary / key_findings / suggestions, followed by the STATUS and
    NEXT_ACTION contract lines.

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

def get_caller_identity(session_id, timeout):
    """Return the caller identity body, or raise CliError with a masked,
    actionable message."""
    _cli.check_cli_available()
    return _cli.run_cli("sts", "GetCallerIdentity", {},
                        session_id=session_id, timeout=timeout)


def tail_four(uid):
    """Keep only the trailing four digits of the account id for reports."""
    uid = str(uid or "")
    return ("****" + uid[-4:]) if len(uid) >= 4 else "****"


def main():
    parser = argparse.ArgumentParser(
        description="Verify the current aliyun CLI caller identity via "
                    "STS GetCallerIdentity (query-only, changes nothing)")
    parser.add_argument("--json", action="store_true",
                        help="machine-readable JSON output")
    parser.add_argument("--timeout", type=int, default=60,
                        help="per-call timeout in seconds (default 60)")
    args = parser.parse_args()

    session_id = _cli.new_session_id()
    try:
        identity = get_caller_identity(session_id, args.timeout)
    except _cli.CliError as exc:
        payload = {
            "uid": None,
            "error": exc.message,
            "summary": "Caller identity could not be verified.",
            "suggestions": [
                "Run `aliyun configure` (default credential chain); never "
                "pass secret values on the command line.",
                "If the message names a missing permission, attach only "
                "the listed actions from references/ram-policies.md.",
            ],
        }
        if args.json:
            print(json.dumps(payload, indent=2))
        else:
            print("=" * 60)
            print("Caller identity: NOT VERIFIED")
            print("=" * 60)
            print("What happened   : %s" % exc.message)
            print("What to do next : configure the CLI default credential "
                  "chain with `aliyun configure`, then re-run this check.")
        print("\nSTATUS: FAIL")
        print("NEXT_ACTION: repair the CLI credential configuration "
              "(aliyun configure), then re-run scripts/sts_token.py")
        sys.exit(1)

    uid = str(identity.get("AccountId") or "")
    arn = str(identity.get("Arn") or "")
    identity_type = str(identity.get("IdentityType") or "Unknown")

    summary = (
        "Verified the account behind the configured CLI credential. The "
        "account label used in reports is %s (identity type: %s). All "
        "queries run by this skill cover this account only."
        % (tail_four(uid), identity_type)
    )
    key_findings = [
        "Account label: %s" % tail_four(uid),
        "Identity type: %s" % identity_type,
        "Credential ARN present: %s" % ("yes" if arn else "no"),
    ]
    suggestions = [
        "Confirm this account is the one owning the ECS instances you want "
        "assessed before running scripts/os_eol_guide.py.",
        "If it is not, switch the CLI profile first (aliyun configure); "
        "never place credential material into commands or files.",
    ]

    if args.json:
        print(json.dumps({
            "uid_label": tail_four(uid),
            "identity_type": identity_type,
            "arn_present": bool(arn),
            "session_id": session_id,
            "summary": summary,
            "key_findings": key_findings,
            "suggestions": suggestions,
        }, indent=2))
    else:
        print("=" * 60)
        print("Caller identity (aliyun CLI default credential chain)")
        print("=" * 60)
        print("  Account label   : %s" % tail_four(uid))
        print("  Identity type   : %s" % identity_type)
        print("  Session id      : %s (traceability label, not a secret)"
              % session_id)
        print("=" * 60)
        print("\nSummary")
        print("-------")
        print("What was checked : the identity attached to the configured "
              "CLI credential.")
        print("Key finding      : identity verified; account label %s, "
              "type %s." % (tail_four(uid), identity_type))
        print("Next step        : if this is the expected account, proceed "
              "with scripts/os_eol_guide.py.")
    print("\nSTATUS: OK")
    print("NEXT_ACTION: run scripts/os_eol_guide.py --region-id <region> "
          "--instance-id <id> for the OS lifecycle assessment")


if __name__ == "__main__":
    main()
