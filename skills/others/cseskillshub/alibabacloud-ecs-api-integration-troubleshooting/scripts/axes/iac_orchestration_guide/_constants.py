"""Static constants for the alibabacloud-ecs-iac-orchestration-guide skill.

Everything that would otherwise live in a data file is embedded here as a Python
constant: the package ships no data files under ``scripts/``.
"""

SKILL_NAME = "alibabacloud-ecs-iac-orchestration-guide"

# --------------------------------------------------------------------------- #
# aliyun CLI transport
# --------------------------------------------------------------------------- #
CLI_BIN = "aliyun"
ECS_PRODUCT = "ecs"
ECS_API_VERSION = "2014-05-26"
STS_PRODUCT = "sts"
STS_API_VERSION = "2015-04-01"
# Plugin-style (lower-case hyphenated) invocation, as required for sts.
STS_CALLER_IDENTITY_COMMAND = "GetCallerIdentity"

# --------------------------------------------------------------------------- #
# Read-only API surface of this skill (no other action may be called).
# --------------------------------------------------------------------------- #
READ_ONLY_ACTIONS = (
    "DescribeInstances",
    "DescribeInstanceStatus",
    "DescribeAvailableResource",
)

# --------------------------------------------------------------------------- #
# Observability: one session id per process, attached to every CLI call.
# This is the only User-Agent literal in the package: both placeholders are
# filled per run by _cli.user_agent() via str.replace.
# --------------------------------------------------------------------------- #
USER_AGENT_TEMPLATE = "AlibabaCloud-Agent-Skills/{skill}/{session-id}"

# --------------------------------------------------------------------------- #
# Timeouts / retries / paging ceilings
# --------------------------------------------------------------------------- #
DEFAULT_TIMEOUT_SEC = 30
MAX_ATTEMPTS = 3
RETRY_BASE_DELAY_SEC = 1.0
RETRYABLE_ERROR_CODES = (
    "Throttling",
    "Throttling.User",
    "Throttling.Api",
    "ServiceUnavailable",
    "InternalError",
    "SDK.ServerUnreachable",
    "SDK.HttpError",
)
PAGE_SIZE = 50
MAX_PAGES = 20

# DestinationResource enumeration accepted by DescribeAvailableResource.
DESTINATION_RESOURCES = (
    "Zone",
    "InstanceType",
    "SystemDisk",
    "DataDisk",
    "Network",
    "IoOptimized",
    "DedicatedHost",
)

# --------------------------------------------------------------------------- #
# Error-body routing tokens, matched case-insensitively.
#
# The CJK token below is written as an escape so the whole package stays ASCII /
# English (static rule 4.1.2) while still matching an error a Chinese-console
# customer pastes verbatim.
# --------------------------------------------------------------------------- #
CJK_INSUFFICIENT_BALANCE = "\u4f59\u989d\u4e0d\u8db3"  # balance not enough

DENIAL_TOKENS = (
    "nopermission",
    "implicitdeny",
    "explicitdeny",
    "notpermission",
    "no permission",
    "not authorized",
    "does not have sufficient permission",
    "policy",
    "403",
    "accessdenied",
)
DENIAL_HTTP_STATUS = ("403", "401")
RESOURCE_GROUP_LEVEL_TOKEN = "resourcegrouplevel"
ACCOUNT_LEVEL_TOKEN = "accountlevel"

WORKBENCH_TOKENS = ("workbench", "password login", "no password", "terminal session")
NO_PASSWORD_LOGIN_TOKEN = "nopasswordlogin"

BALANCE_TOKENS = ("balance", "insufficientbalance", "not enough money", "arrears",
                  CJK_INSUFFICIENT_BALANCE)

# Symptom tokens that belong to a neighbouring tier: identify, then hand off.
HANDOFF_RULES = (
    (
        "guest-instances-resource",
        ("out of memory", "oom", "no space left", "disk full", "load average",
         "free -m", "df -h", "memory usage", "website is slow", "site is slow"),
    ),
    (
        "guest-shell-configuration",
        ("command not found", "$path", ":/usr", "no such file or directory", "npm",
         "bashrc", "profile", "environment variable"),
    ),
    (
        "remote-login-client",
        ("ssh", "cursor", "vscode", "vnc", "remote desktop", "mstsc", "connection refused",
         "connection timed out", "handshake", "key verification failed"),
    ),
    (
        "filing-and-content-safety",
        ("icp", "filing", "phishing", "fraud", "malicious", "blocked by the browser",
         "browser marks", "violation content", "image frozen"),
    ),
    (
        "commercial-and-procurement",
        ("bare metal", "bare-metal", "super computing cluster", "purchase", "order",
         "quote", "sales manager", "account manager", "coupon"),
    ),
)

HANDOFF_TIER_LABELS = {
    "guest-instances-resource":
        "in-guest resource / process diagnosis tier (Cloud Assistant or remote login tier)",
    "guest-shell-configuration":
        "in-guest shell configuration tier (remote login / execution tier)",
    "remote-login-client":
        "instance remote-connection tier (Workbench web, SSH client, VNC)",
    "filing-and-content-safety":
        "ICP filing / domain / content-safety tier",
    "commercial-and-procurement":
        "commercial, purchase and instance-type change tier",
    "billing-account-self-service":
        "billing account self-service (Billing Center console, customer-operated)",
}

# --------------------------------------------------------------------------- #
# Guidance text blocks reused across sub-commands.
# --------------------------------------------------------------------------- #
RESOURCE_GROUP_CONSTRAINTS = (
    "Authorize the RAM user in the scope of the target resource group; an account-level "
    "Allow does not lift a resource-group-level ImplicitDeny.",
    "When launching the ECS instance, specify that same resource group.",
    "Move the VPC, vSwitch and security group used by the launch into that resource group "
    "as well, otherwise their Describe calls are denied at the same layer.",
    "Billing/cost (BSS) actions do not support resource-group scope; grant those system "
    "policies at the account level.",
    "Verify with the RAM user in a test workload before promoting it to production.",
)

NO_ADMIN_POLICY_NOTE = (
    "Do not attach an administrator-level or full-access system policy, and do not create a "
    "long-lived AccessKey for this. Provide the smallest auditable action set instead."
)

BALANCE_THRESHOLD_NOTE = (
    "Platform-side rule reported in the source ticket: an account whose balance is lower "
    "than 100 CNY cannot create pay-as-you-go resources, and the threshold cannot be "
    "adjusted manually. State this to the customer as a threshold, not as a promise; the "
    "current official wording must be confirmed on the billing documentation."
)

SECOND_VIRTUALIZATION_NOTE = (
    "Regular ECS instances do not support nested virtualization, so desktop hypervisor "
    "software cannot run inside them. Options are the native engine on the guest OS, or an "
    "Elastic Bare Metal / Super Computing Cluster instance type. This skill can only check "
    "read-only stock for such a type; procurement is handled by the commercial tier."
)

STATUS_OK = "OK"
STATUS_DEGRADED = "DEGRADED"
STATUS_FAIL = "FAIL"
