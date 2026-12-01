"""Account self-check for this skill.

Resolves the calling identity through the plugin-mode CLI call
``aliyun sts get-caller-identity`` so that a report can state which account the readings
came from. This matters in this tier: a comparison that silently crosses accounts is
worthless, and tickets show customers pointing at a machine owned by another account.

Authentication comes from the default credential chain of the local CLI profile. This
module never reads, accepts, prints or stores an access key; on failure it tells the
operator to configure a profile locally.
"""

import json
import sys

from _cli import CliError, get_caller_identity, mask, new_session_id
from _constants import STS_API_VERSION, STS_PRODUCT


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

def _field(payload, *names):
    for name in names:
        value = payload.get(name)
        if value:
            return value
    return None


def resolve_identity(session_id=None):
    """Return ``{accountId, principalId, arn, uidTag, error}`` for this run.

    ``uidTag`` is the short traceability label used in the report header. A failed call
    is reported as a limitation instead of being guessed at.
    """
    session_id = session_id or new_session_id()
    try:
        payload = get_caller_identity(session_id)
    except CliError as error:
        return {
            "accountId": None,
            "principalId": None,
            "arn": None,
            "uidTag": "account-unknown",
            "error": error.code,
            "detail": mask(error.message)[:400],
            "nextAction": (
                "configure a local CLI profile with the account that owns the instance, then "
                "rerun; if the code is NoPermission or ImplicitDeny, grant sts:GetCallerIdentity "
                "of version %s to the principal" % STS_API_VERSION
            ),
        }
    if not payload:
        return {
            "accountId": None,
            "principalId": None,
            "arn": None,
            "uidTag": "account-unknown",
            "error": "EmptyIdentityResponse",
            "detail": "%s returned no fields" % STS_PRODUCT,
            "nextAction": "verify the CLI profile region and rerun",
        }
    account_id = _field(payload, "AccountId", "accountId")
    principal_id = _field(payload, "UserId", "userId", "PrincipalId")
    arn = _field(payload, "Arn", "arn")
    return {
        "accountId": account_id,
        "principalId": principal_id,
        "arn": mask(arn),
        "uidTag": ("uid-%s" % account_id) if account_id else "uid-unknown",
        "error": None,
        "detail": None,
        "nextAction": None,
    }


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    identity = resolve_identity()
    print(json.dumps(identity, indent=2, sort_keys=True))
    return 1 if identity["error"] else 0


if __name__ == "__main__":
    sys.exit(main())
