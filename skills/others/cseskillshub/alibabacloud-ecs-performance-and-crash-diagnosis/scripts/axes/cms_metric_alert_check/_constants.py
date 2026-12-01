"""Constants for the alibabacloud-ecs-performance-and-crash-diagnosis: cms-metric-alert-check skill.

Every lookup table this skill needs is embedded here as a code constant, so
scripts/ holds executable code only and no data files.
"""

SKILL_NAME = "alibabacloud-ecs-performance-and-crash-diagnosis: cms-metric-alert-check"

# --- Observability: one User-Agent per skill run -----------------------------
USER_AGENT_PREFIX = "AlibabaCloud-Agent-Skills"
USER_AGENT_TEMPLATE = USER_AGENT_PREFIX + "/{skill}/{session-id} skill-version/{skill-version}"
USER_AGENT_FLAG = "--user-agent"

# --- CLI transport -----------------------------------------------------------
CLI_BINARY = "aliyun"
STS_ACTION_STYLE = "GetCallerIdentity"  # plugin mode: lower-case hyphenated
DEFAULT_TIMEOUT_SECONDS = 60
COMMAND_ROUNDTRIP_TIMEOUT_SECONDS = 240
MAX_ATTEMPTS = 3
BACKOFF_BASE_SECONDS = 1.5
BACKOFF_FACTOR = 2.0

# Transient failures are retried with backoff; everything else fails fast.
TRANSIENT_ERROR_CODES = (
    "Throttling",
    "InternalError",
    "ServiceUnavailable",
    "RequestTimeout",
    "SDK.HttpError",
)

# product / popVersion / RAM action point per API used by the entry script.
# ram_action_verified=False marks an action point that the verified contract of
# this tier did not publish; it follows the ECS naming convention but must be
# confirmed before it is relied on for authorization troubleshooting.
API_META = {
    "DescribeInstances": {
        "product": "ecs",
        "version": "2014-05-26",
        "ram_action": "ecs:DescribeInstances",
        "ram_action_verified": True,
    },
    "DescribeInstanceTypes": {
        "product": "ecs",
        "version": "2014-05-26",
        "ram_action": "ecs:DescribeInstanceTypes",
        "ram_action_verified": False,
    },
    "RunCommand": {
        "product": "ecs",
        "version": "2014-05-26",
        "ram_action": "ecs:run-command",
        "ram_action_verified": True,
    },
    "DescribeInvocations": {
        "product": "ecs",
        "version": "2014-05-26",
        "ram_action": "ecs:DescribeInvocations",
        "ram_action_verified": True,
    },
    "DescribeCloudAssistantStatus": {
        "product": "ecs",
        "version": "2014-05-26",
        "ram_action": "ecs:DescribeCloudAssistantStatus",
        "ram_action_verified": True,
    },
    "DescribeMetricLast": {
        "product": "cms",
        "version": "2019-01-01",
        "ram_action": "cms:QueryMetricLast",
        "ram_action_verified": True,
    },
    "GetCallerIdentity": {
        "product": "sts",
        "version": "2015-04-01",
        "ram_action": "sts:GetCallerIdentity",
        "ram_action_verified": True,
    },
}

SYMPTOMS = (
    "no_data",
    "metric_mismatch",
    "disk_throttle",
    "alert_not_delivered",
    "visibility",
    "unknown",
)

# --- Console / alarm wording this skill recognises ---------------------------
# Each entry: matched text (lower case, ASCII) -> routing decision.  These are
# the customer-visible wordings this tier is built around, not API error codes.
SIGNAL_PHRASES = {
    "no data": "no_data",
    "no monitoring data": "no_data",
    "chart is empty": "no_data",
    "curve": "no_data",
    "exceeds the upper limit": "disk_throttle",
    "exceeded the maximum": "disk_throttle",
    "io throttling": "disk_throttle",
    "iops": "disk_throttle",
    "bps": "disk_throttle",
    "not received": "alert_not_delivered",
    "ip not in the whitelist": "alert_not_delivered",
    "no permission": "visibility",
    "not authorized": "visibility",
}

# --- Quota / limit knowledge (numbers are tier evidence, kept as constants) --
DINGTALK_ROBOT_IP_LIMIT = 10
ALERT_MECHANISM_MAP = (
    ("account balance alert", "User Center cost/balance alerts; independent of metric alarms"),
    ("resource over-quota or burst-credit alert", "must be created as a CloudMonitor alarm rule; no default push"),
    ("cloud monitor metric alarm", "CloudMonitor alarm rule with its own notification channel"),
    ("security center alert", "Security Center product; not a CloudMonitor metric alarm"),
)

# --- In-guest command whitelist ----------------------------------------------
# Only non-mutating inspection commands, one per invocation.  needs_path marks
# the commands that take a single caller-supplied absolute path argument.
GUEST_COMMAND_WHITELIST = {
    "findmnt": {
        "linux": "findmnt",
        "windows": None,
        "needs_path": False,
        "reads": "block device -> file system -> mount point mapping",
        "why": "answers which disk a mount point belongs to; no cloud API field gives this",
    },
    "df-h": {
        "linux": "df -h",
        "windows": "Get-Volume",
        "needs_path": False,
        "reads": "file system size and used space",
        "why": "compare against the CloudMonitor disk usage metric, both sides of the same fact",
    },
    "df-i": {
        "linux": "df -i",
        "windows": None,
        "needs_path": False,
        "reads": "inode usage",
        "why": "separates 'metric has no value' from 'file system is genuinely full'",
    },
    "stat": {
        "linux": "stat",
        "windows": "Get-Item",
        "needs_path": True,
        "reads": "attributes of one path or device node",
        "why": "confirms the sampled object exists and its type",
    },
    "ls": {
        "linux": "ls -l",
        "windows": "Get-ChildItem",
        "needs_path": True,
        "reads": "directory listing of one path",
        "why": "confirms what the metric is sampling",
    },
    "wc-l": {
        "linux": "wc -l",
        "windows": None,
        "needs_path": True,
        "reads": "line count of one file",
        "why": "counts records without reading whole files into the report",
    },
    "psdrive": {
        "linux": None,
        "windows": "Get-PSDrive",
        "needs_path": False,
        "reads": "per drive used and free space",
        "why": "Windows equivalent of the space cross check",
    },
}

# Commands seen in this tier tickets that are deliberately refused.
REFUSED_GUEST_COMMANDS = (
    "top",
    "htop",
    "iotop",
    "atop",
    "ps",
    "systemctl",
    "service",
    "journalctl",
    "dmesg",
    "sar",
    "pidstat",
    "apt",
    "yum",
    "rpm",
    "reboot",
    "shutdown",
    "kill",
    "mount",
    "umount",
    "fdisk",
    "mkfs",
    "fsck",
    "truncate",
    "dd",
    "rm",
    "mv",
    "cp",
    "chmod",
    "chown",
    "crontab",
    "echo",
)

SAFE_PATH_CHARS = set(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_./"
)

# A drive qualified Windows path needs two characters more than a POSIX one.
# Everything outside these sets is rejected, never quoted and never escaped.
SAFE_PATH_CHARS_WINDOWS = SAFE_PATH_CHARS | set(":\\")

# --- Metric namespace / name candidates --------------------------------------
# The verified contract of this tier published the REQUIRED PARAMETER NAMES of
# DescribeMetricLast but not its legal values.  These candidates are therefore
# convenience defaults only: whenever one is used the report says so, and no
# conclusion may rest on a candidate that the caller has not confirmed against
# the CloudMonitor metric list.
METRIC_CANDIDATES = {
    "cpu": {
        "namespace": "acs_ecs_dashboard",
        "metric_name": "cpu_total",
        "verified": False,
    },
    "memory": {
        "namespace": "acs_ecs_dashboard",
        "metric_name": "memory_usedutilization",
        "verified": False,
    },
    "disk": {
        "namespace": "acs_ecs_dashboard",
        "metric_name": "diskusage_utilization",
        "verified": False,
    },
    "internet-out": {
        "namespace": "acs_ecs_dashboard",
        "metric_name": "InternetOutRate",
        "verified": False,
    },
    "disk-read-bps": {
        "namespace": "acs_ecs_dashboard",
        "metric_name": "DiskReadBPS",
        "verified": False,
    },
    "disk-write-bps": {
        "namespace": "acs_ecs_dashboard",
        "metric_name": "DiskWriteBPS",
        "verified": False,
    },
    "disk-read-iops": {
        "namespace": "acs_ecs_dashboard",
        "metric_name": "DiskReadIOPS",
        "verified": False,
    },
    "disk-write-iops": {
        "namespace": "acs_ecs_dashboard",
        "metric_name": "DiskWriteIOPS",
        "verified": False,
    },
}

# Keys of an InstanceTypes response object that may carry a performance ceiling.
# Matched by substring instead of hard-coding a field name the contract of this
# tier did not publish.
CEILING_KEY_HINTS = ("iops", "bps", "bandwidth", "throughput", "disk", "storage")

# --- Hand-off map (symptom axis, not implemented here) -----------------------
# Each entry: where the case belongs, and the lower case wordings that identify
# that symptom axis.  Matching these never starts a diagnosis here, it only
# prints the hand-off line.
HANDOFF_MAP = (
    ("host intrusion and malware clean-up tier, plus the Security Center alert "
     "tier",
     ("security center", "mining", "cryptminer", "webshell", "suspicious process",
      "brute force", "virus")),
    ("remote connection tier (SSH or RDP)",
     ("cannot connect", "ssh", "rdp", "connection timed out", "remote desktop",
      "port 22", "3389")),
    ("web access layered diagnosis tier",
     ("website", "web site", "domain", "probe", "status code 611",
      "not accessible", "5xx")),
    ("resource bottleneck tier, which owns process level attribution",
     ("which process", "high cpu process", "load average", "how to lower",
      "slow server", "memory usage by process")),
    ("disk performance and IO tier",
     ("performance level", "change the disk category", "sustained io",
      "chronically high io", "upgrade the disk")),
    ("disk capacity tier",
     ("no space left", "disk full", "inode full", "clean up", "free space",
      "delete old logs")),
    ("RAM policy tier",
     ("grant permission", "ram policy", "custom policy", "attach a policy",
      "resource group membership")),
    ("instance start and stop tier",
     ("will not start", "stopped by itself", "cannot boot", "stuck starting")),
    ("VPC connectivity tier, which owns route and security group changes",
     ("100.104.0.0/16", "route table", "system route", "security group rule",
      "iptables")),
    ("cloud assistant tier",
     ("cloud assistant", "command agent offline", "assistant cannot be installed")),
    ("billing attribution tier, no commercial judgement is made here",
     ("refund", "voucher", "coupon", "bill dispute", "charged for",
      "compensation")),
)

STATUS_OK = "OK"
STATUS_DEGRADED = "DEGRADED"
STATUS_FAIL = "FAIL"
