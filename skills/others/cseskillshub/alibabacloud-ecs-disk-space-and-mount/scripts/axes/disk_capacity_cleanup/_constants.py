"""Constants for the read-only ECS disk capacity / inode diagnosis skill.

All reference data (knowledge tables, thresholds, API metadata) lives here as
in-script constants: standalone data files are not allowed under ``scripts/``.
"""

SKILL_NAME = "alibabacloud-ecs-disk-capacity-cleanup"

# --- Observability -----------------------------------------------------------
# Attached to every single CLI invocation so a run is traceable end to end.
USER_AGENT_TEMPLATE = "AlibabaCloud-Agent-Skills/{skill}/{session-id} skill-version/{skill-version}"

# --- aliyun CLI transport ----------------------------------------------------
CLI_BINARY = "aliyun"
CLI_TIMEOUT_SECONDS = 30
CLI_MAX_RETRIES = 3
CLI_BACKOFF_BASE_SECONDS = 1.0
CLI_BACKOFF_MAX_SECONDS = 8.0

# RPC style products keep the PascalCase action name, plugin style products use
# the lowercase-hyphenated command form (sts -> get-caller-identity).
PRODUCT_ECS = "ecs"
PRODUCT_STS = "sts"
ECS_API_VERSION = "2014-05-26"
STS_API_VERSION = "2015-04-01"
PLUGIN_MODE_COMMANDS = {
    ("sts", "GetCallerIdentity"): "GetCallerIdentity",
}

ACTION_DESCRIBE_DISKS = "DescribeDisks"
ACTION_DESCRIBE_INSTANCES = "DescribeInstances"
ACTION_GET_CALLER_IDENTITY = "GetCallerIdentity"

# The complete set of actions this skill may ever call. Anything outside it is
# prohibited by design (read-only skill).
READ_ONLY_API_WHITELIST = (
    "ecs:DescribeDisks",
    "ecs:DescribeInstances",
    "sts:GetCallerIdentity",
)

# --- Paging ------------------------------------------------------------------
PAGE_SIZE = 50
MAX_PAGES = 10

# --- Diagnosis thresholds ----------------------------------------------------
# A system disk at or below this size routinely fills up from logs, journals and
# package caches; it is reported as a capacity-headroom finding.
SMALL_SYSTEM_DISK_GIB = 40
MEDIUM_SYSTEM_DISK_GIB = 100
# Total attached capacity worth flagging for an inode-heavy workload, because the
# file count limit is fixed at format time and does not grow with the disk.
LARGE_DISK_GIB = 500

# --- Root-cause taxonomy -----------------------------------------------------
# Maps a decision-tree node in references/ to the evidence key that supports it.
ROOT_CAUSE_TAXONOMY = (
    ("RC1", "File system blocks really exhausted: No space left on device from df -h"),
    ("RC2", "Inode table exhausted: df -i shows IUse 100% while df -h has free blocks"),
    ("RC3", "Space held by a deleted-but-open file: df -h full, du -sh / disagrees"),
    ("RC4", "Filesystem reserved blocks hide usable space from non-root users"),
    ("RC5", "One growing directory (logs, journal, container overlay, tmp) dominates"),
    ("RC6", "Cloud disk capacity itself is small or at the category/instance limit"),
    ("RC7", "Snapshot or auto-snapshot policy confused with disk capacity usage"),
    ("RC8", "Out of scope for this skill: instance fault, network or write operation"),
)

# --- Disk knowledge tables (as constants, never data files) ------------------
# Cloud disk categories visible in DescribeDisks -> behaviour under pressure.
CATEGORY_PROFILE = {
    "cloud": "Previous-generation cloud disk; low throughput ceiling, fills up fast under log growth.",
    "cloud_efficiency": "Efficient cloud disk; throughput scales weakly with size, small sizes are slow.",
    "cloud_ssd": "SSD cloud disk; balanced performance for general workloads.",
    "cloud_essd": "Enhanced SSD; performance is tied to a size tier, so capacity and IOPS move together.",
    "cloud_auto": "Auto cloud disk; performance is provisioned independently of capacity.",
    "cloud_regional_disk_auto": "Regional auto cloud disk; replicated across zones in the region.",
    "local_ssd": "Local SSD backed by the host: data on it is lost when the instance is released.",
    "local_hdd_pro": "Local HDD backed by the host: data on it is lost when the instance is released.",
    "ephemeral": "Ephemeral disk backed by the host: not persistent, never a cleanup target for data.",
    "ephemeral_ssd": "Ephemeral SSD backed by the host: not persistent, never a cleanup target for data.",
}

# Disk size ceilings that matter when guidance says "grow the disk instead".
CATEGORY_MAX_SIZE_GIB = {
    "cloud": 2000,
    "cloud_efficiency": 32768,
    "cloud_ssd": 32768,
    "cloud_essd": 32768,
    "cloud_auto": 32768,
    "cloud_regional_disk_auto": 32768,
}

# File-system level facts used by the manual guidance, kept here so the report
# text and the reference document quote the same numbers.
FS_FACTS = {
    "ext4_inode_ratio": "By default ext4 creates one inode per 16 KiB of disk space, so a 40 GiB volume has roughly 2.6 million inodes.",
    "xfs_inode_growth": "XFS allocates inodes dynamically and can exhaust them only together with free blocks; df -i still reveals the pressure.",
    "reserved_blocks": "ext4 reserves about 5% of blocks for the root user, which can make a volume look 100% full for application accounts.",
    "snapshot_location": "Snapshot storage is billed and consumed on the snapshot side; it does not occupy the used blocks of the attached cloud disk.",
}

# Console entry points referenced by the manual guidance (relative to the
# product console, no absolute paths involved).
CONSOLE_ENTRIES = {
    "disk_list": "ECS console > Storage & Images > Cloud Disks (select the region first)",
    "disk_resize": "ECS console > Instance > Cloud Disks > disk row > Resize (write operation, operator-approved)",
    "snapshot_list": "ECS console > Storage & Images > Snapshots / Auto Snapshot Policies (write operation, operator-approved)",
    "mount_check": "ECS console > Instance > Cloud Disks > Attach information, then in-guest findmnt output",
}

# --- Failure vocabulary ------------------------------------------------------
# Permission failures are reported with these literals only.
CODE_NO_PERMISSION = "NoPermission"
CODE_IMPLICIT_DENY = "ImplicitDeny"
CODE_INVALID_CREDENTIAL = "InvalidCredential"
CODE_MISSING_PARAMETER = "MissingParameter"
CODE_CLI_TIMEOUT = "CliTimeout"
CODE_CLI_UNAVAILABLE = "CliUnavailable"
CODE_API_ERROR = "ApiError"
CODE_PARSE_ERROR = "ResponseParseError"

STATUS_OK = "OK"
STATUS_DEGRADED = "DEGRADED"
STATUS_FAIL = "FAIL"

# Transient conditions worth retrying.
RETRYABLE_MARKERS = (
    "throttling",
    "throttlingexception",
    "systembusy",
    "serviceunavailable",
    "internalerror",
    "internal failure",
    "temporar",
    "connection reset",
    "connection refused",
    "timed out",
    "timeout",
    "500",
    "502",
    "503",
    "429",
)

# Conditions that must never be retried.
NON_RETRYABLE_MARKERS = (
    "noparameter",
    "missingparameter",
    "invalidparameter",
    "signaturedoesnotmatch",
    "invalidaccesskeyid",
    "no permission",
    "nopermission",
    "implicitdeny",
    "accessdenied",
    "notfound",
    "invalidinstancienotfound",
)

# Credential-chain failures, classified apart from a generic API error because
# the recovery is to refresh the local CLI configuration rather than to retry or
# to request a permission.
CREDENTIAL_ERROR_MARKERS = (
    "invalidaccesskeyid",
    "signaturedoesnotmatch",
    "invalidsecuritytoken",
    "securitytokenexpired",
    "invalidcredential",
)

# Credential material that must never reach the terminal or a log line.
SENSITIVE_KEY_PATTERNS = (
    r"accesskeyid",
    r"access[-_]key[-_]id",
    r"accesskeysecret",
    r"access[-_]key[-_]secret",
    r"securitytoken",
    r"security[-_]token",
    r"bearer token",
    r"signature",
    r"password",
    r"passwd",
    r"private key",
)
MASKED_VALUE = "***"
