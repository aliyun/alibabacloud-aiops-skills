"""Credential preflight: confirm the default credential chain works and tag the run.

This module verifies that *some* identity is resolvable and derives a short account label
for traceability. It never asks for, reads, or handles an AccessKey id or secret: the
aliyun CLI resolves credentials from its own configured profile / the default chain.

Usage:
    python3 scripts/sts_token.py            # human-readable preflight
    python3 scripts/sts_token.py --json     # machine-readable
"""

import argparse
import json
import sys

try:
    from _cli import AliyunCli, CliError, mask_secrets, new_session_id
    from _constants import STS_PRODUCT
except ImportError:  # pragma: no cover
    from scripts._cli import AliyunCli, CliError, mask_secrets, new_session_id  # type: ignore
    from scripts._constants import STS_PRODUCT  # type: ignore

# Field names of the GetCallerIdentity reply, defensively probed because this skill must
# not assume a shape it has not observed.
_IDENTITY_KEYS = ("AccountId", "Arn", "IdentityType", "PrincipalId", "UserId")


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

def _label(account_id):
    """Trailing-visible label used to tie findings to an account without exposing it fully."""
    if not account_id:
        return "unknown-account"
    text = str(account_id)
    return "acct-****" + text[-4:] if len(text) > 4 else "acct-****"


def get_caller_identity(cli=None):
    """Return (identity_dict, error_or_None). Never raises for an absent credential."""
    cli = cli or AliyunCli(session_id=new_session_id())
    try:
        body = cli.call(STS_PRODUCT, "GetCallerIdentity", optional=False)
    except CliError as exc:
        return None, exc
    if not isinstance(body, dict):
        return None, CliError("UnexpectedIdentityReply", "identity reply was not an object")
    return {key: body.get(key) for key in _IDENTITY_KEYS if key in body}, None


def preflight():
    """Run the check and print guidance. Returns a process exit code."""
    parser = argparse.ArgumentParser(
        description="Verify aliyun CLI credentials for read-only ECS scheduled-job diagnosis.")
    parser.add_argument("--json", action="store_true", help="emit JSON instead of text")
    args = parser.parse_args()

    cli = AliyunCli(session_id=new_session_id())
    identity, error = get_caller_identity(cli)

    if error is not None:
        payload = {
            "status": "FAIL",
            "reason": "credentials_not_verifiable",
            "detail": mask_secrets(str(error)),
            "session_id": cli.session_id,
            "next_action": ("Run `aliyun configure` in a local terminal to set up the default "
                            "credential chain, then re-run this preflight. Do not paste an "
                            "AccessKey id or secret into a support conversation or into any "
                            "prompt of this skill."),
        }
        if args.json:
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            print("STATUS: FAIL")
            print("reason: credentials could not be verified -> {}".format(payload["detail"]))
            print("NEXT_ACTION: " + payload["next_action"])
        return 2

    account_id = identity.get("AccountId")
    payload = {
        "status": "OK",
        "session_id": cli.session_id,
        "account_label": _label(account_id),
        "identity_type": identity.get("IdentityType"),
        "arn": mask_secrets(identity.get("Arn") or ""),
        "note": ("Read-only scope. The identity above can see instances in the region it is "
                 "granted on; instances in other regions or in another account are invisible "
                 "to this skill."),
    }
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print("STATUS: OK")
        print("account: {}".format(payload["account_label"]))
        print("identity type: {}".format(payload["identity_type"] or "unknown"))
        print("session id: {}".format(payload["session_id"]))
        print("NEXT_ACTION: run scripts/cron_diagnosis.py with --region-id and the instance id.")
    return 0


if __name__ == "__main__":
    sys.exit(preflight())
