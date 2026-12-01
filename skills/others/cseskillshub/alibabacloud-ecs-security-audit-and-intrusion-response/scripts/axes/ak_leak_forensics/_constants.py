"""Constants for the alibabacloud-ecs-ak-leak-forensics skill.

Every data table this skill needs is embedded here as a Python constant so that
no standalone data file lives under scripts/ (static rule MUST 1.1.2). Values are
non-secret and illustrative; no real AK/SK, account id, or instance id appears.
"""

SKILL_NAME = "alibabacloud-ecs-ak-leak-forensics"

# Observability: one 32-hex session id per process is attached to every CLI call.
UA_TEMPLATE = "AlibabaCloud-Agent-Skills/{skill}/{session_id}"

# Per-call timeout (seconds) and retry policy for transient cloud/CLI errors.
DEFAULT_TIMEOUT = 30
CONNECT_TIMEOUT_NOTE = "subprocess timeout is enforced per call (KB 7.6.1)"
MAX_ATTEMPTS = 3
RETRY_BACKOFF = 1.5  # exponential base in seconds

# Error codes / conditions treated as transient and retried.
THROTTLE_CODES = ("Throttling", "Throttling.User", "Throttling.Api", "SystemBusy")
TRANSIENT_CODES = ("ServiceUnavailable", "InternalError", "SDK.HttpError", "SDK.ServerUnreachable")

# Pagination guardrails.
MAX_PAGES = 20
PAGE_SIZE = 50

# Verified cloud surface actually used by this skill (do not add unverified actions).
ECS_PRODUCT = "ecs"
ECS_VERSION = "2014-05-26"
STS_PRODUCT = "sts"
STS_VERSION = "2015-04-01"

# Absolute API action whitelist. Anything outside is refused before any subprocess.
ALLOWED_ACTIONS = (
    "DescribeInstances",
    "DescribeInstancesFullStatus",
    "DescribeCloudAssistantStatus",
    "DescribeInvocations",
    "RunCommand",
)

# RAM action -> minimal policy snippet, keyed by the action the call needs. Used to
# print a single-action grant on NoPermission / ImplicitDeny.
RAM_ACTIONS = {
    "DescribeInstances": "ecs:DescribeInstances",
    "DescribeInstancesFullStatus": "ecs:DescribeInstancesFullStatus",
    "DescribeCloudAssistantStatus": "ecs:DescribeCloudAssistantStatus",
    "DescribeInvocations": "ecs:DescribeInvocations",
    "RunCommand": "ecs:run-command",
    "GetCallerIdentity": "sts:GetCallerIdentity",
}

# Inspection-only guest commands that may be dispatched via Cloud Assistant RunCommand.
# Matched by the leading executable token; anything else is refused.
LINUX_ALLOWED_EXEC = ("df", "du", "findmnt", "lsof", "stat", "ls", "wc")
WINDOWS_ALLOWED_EXEC = ("get-volume", "get-psdrive", "get-childitem", "fsutil")

# Shell composition / redirection characters: presence rejects the whole command so a
# whitelisted binary can never be chained into something destructive.
SHELL_METACHARS = (";", "&&", "||", "|", "&", "`", "$(", "${", ">", "<", "\n", "\r")

# Cloud Assistant RunScript Type per detected guest OS family.
RUNCOMMAND_TYPE = {
    "linux": "RunShellScript",
    "windows": "RunPowerShellScript",
}
