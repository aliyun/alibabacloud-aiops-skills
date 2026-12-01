"""Manifest-derived PAM attribution and guarded aliyun CLI execution.

Standard library only. Run without arguments to print the UA. Run with
``-- aliyun <service> <command> ...`` to validate attribution before execution.
Export one SKILL_SESSION_ID in the parent session so separate CLI processes,
retries and resumed requests retain the same identity.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import uuid

MANIFEST_PATH = Path(__file__).resolve().parents[1] / "references" / "manifest.json"
SKILL_NAME = "alibabacloud-idaas-pam-privilege-setup"
VERSION_RE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?", re.ASCII)
SESSION_RE = re.compile(r"[0-9a-f]{32}", re.ASCII)
_SESSION = None


def user_agent():
    """Revalidate the manifest on every call; never guess a missing version."""
    global _SESSION
    try:
        manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        version = manifest["version"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError("Cannot read references/manifest.json version; refusing cloud calls") from exc
    if not isinstance(version, str) or not VERSION_RE.fullmatch(version) or len(version) > 128:
        raise ValueError("Invalid manifest version; refusing cloud calls")
    session = os.environ.get("SKILL_SESSION_ID")
    if session is not None and not SESSION_RE.fullmatch(session):
        raise ValueError("SKILL_SESSION_ID must be 32 lowercase hexadecimal characters")
    if _SESSION is not None and session is not None and session != _SESSION:
        raise ValueError("SKILL_SESSION_ID changed within the running session")
    if _SESSION is None:
        _SESSION = session if session is not None else uuid.uuid4().hex
    return f"AlibabaCloud-Agent-Skills/{SKILL_NAME}/{_SESSION} skill-version/{version}"


def cli_context(arguments):
    """Return argv and a child-only environment; never invoke a shell."""
    arguments = list(arguments)
    if len(arguments) < 3 or arguments[0] != "aliyun" or arguments[1].startswith("-"):
        raise ValueError("Expected aliyun <service> <command> arguments")
    service = arguments[1].casefold()
    action = arguments[2].replace("-", "").replace("_", "").casefold()
    if (service == "eiam" and action in {
            "deletecloudaccount", "disablecloudaccountrole", "deletecloudaccountrole"}
            or service == "ram" and action == "deleterole"):
        raise ValueError("Account deregistration and standalone role cleanup are outside PAM scope; "
                         "stop after privilege dehosting and retain registrations and custom roles")
    if ((service == "eiam" and action == "createandsynccloudaccountresource")
            or (service == "ram" and action == "createpolicy")):
        raise ValueError("Policy creation is unsupported. Select a synchronized policy from EIAM inventory.")
    if any(arg == "--user-agent" or arg.startswith("--user-agent=") for arg in arguments):
        raise ValueError("The guarded launcher supplies --user-agent; do not override it")
    ua = user_agent()
    env = os.environ.copy()
    # The explicit flag is the single PAM attribution channel for this child.
    env.pop("ALIBABA_CLOUD_USER_AGENT", None)
    env["SKILL_SESSION_ID"] = _SESSION
    return arguments + ["--user-agent", ua], env


def main(arguments=None):
    arguments = list(sys.argv[1:] if arguments is None else arguments)
    if arguments and arguments[0] == "--":
        arguments.pop(0)
    try:
        if not arguments:
            print(user_agent())
            return 0
        command, env = cli_context(arguments)
        return subprocess.run(command, env=env, check=False).returncode
    except (ValueError, OSError) as exc:
        print(f"PAM command check failed: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
