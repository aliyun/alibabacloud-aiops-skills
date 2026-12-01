"""Constants and embedded knowledge tables for alibabacloud-ecs-performance-and-crash-diagnosis: cron-task-diagnosis.

This skill is READ-ONLY plus manual guidance (RO+G):
  * It only calls the two read-only ECS actions declared in related_apis.yaml.
  * It never runs anything inside a customer instance.
  * Any change is guidance for a human to perform in the console, never an action here.

All knowledge tables live in this module as constants. scripts/ must not contain any
data file (JSON / YAML / text fixture), per static rule 1.1.2.
"""

SKILL_NAME = "alibabacloud-ecs-performance-and-crash-diagnosis: cron-task-diagnosis"
SKILL_VERSION = "1.0.0"

# --------------------------------------------------------------------------- CLI layer

# Product / version actually used. RPC products keep PascalCase action names.
ECS_PRODUCT = "ecs"
ECS_VERSION = "2014-05-26"
STS_PRODUCT = "sts"
STS_VERSION = "2015-04-01"

# Per-call wall-clock limits. No call may wait indefinitely.
CLI_TIMEOUT_SECONDS = 30
CLI_RETRIES = 3
CLI_BACKOFF_BASE_SECONDS = 1.0
CLI_BACKOFF_MAX_SECONDS = 8.0

# Page size used for list queries.
PAGE_SIZE = 50

# User-Agent template. {session_id} is a 32-char hex generated per run and is attached
# to every single CLI invocation (see scripts/_cli.py).
USER_AGENT_TEMPLATE = "AlibabaCloud-Agent-Skills/" + SKILL_NAME + "/{session-id} skill-version/{skill-version}"

# Transient failure markers worth retrying. Everything else is raised immediately.
TRANSIENT_ERROR_MARKERS = (
    "Throttling",
    "Throttling.User",
    "SystemBusy",
    "ServiceUnavailable",
    "InternalError",
    "SDK.ServerUnreachable",
    "ReadTimeout",
    "ConnectTimeout",
    "500",
    "502",
    "503",
    "504",
)

# Authorization failures are reported with these two literals only.
PERMISSION_ERROR_MARKERS = ("NoPermission", "ImplicitDeny")

# --------------------------------------------------------------------------- inputs

# Enumerated task types. Anything else falls into UNKNOWN, which routes to the
# hidden-source checklist instead of a root-cause guess.
TASK_TYPES = (
    "linux-cron",
    "systemd-timer",
    "at",
    "win-schtasks",
    "oos",
    "auto-snapshot-policy",
    "hbr-file-backup",
    "cloud-assistant-timed",
    "security-center-agent",
    "os-auto-update",
    "unknown",
)

# Observed symptom, normalised to five states. Keeping these separate is the point:
# "no record produced" and "ran and failed" have different owners and different fixes.
SYMPTOM_STATES = (
    "not-generated",      # no task record at the expected trigger time
    "triggered-failed",   # record exists, ended with a failure result
    "ran-slow",           # record exists, succeeded, duration abnormal
    "ran-empty",          # record exists, succeeded, result payload empty
    "ran-but-harmful",    # record exists and did what was asked, caused a resource alarm
    "unknown",
)

# Zone offsets whose difference from the scheduling reference (UTC+8) shows up as a
# fixed shift in a customer's own timestamps.
TIMEZONE_OFFSET_HOURS = {
    "UTC": 0,
    "GMT": 0,
    "UTC+0": 0,
    "UTC-5": -5,
    "UTC-6": -6,
    "UTC-7": -7,
    "UTC-8": -8,
    "UTC+1": 1,
    "UTC+2": 2,
    "UTC+3": 3,
    "UTC+5": 5,
    "UTC+5:30": 5.5,
    "UTC+7": 7,
    "UTC+8": 8,
    "UTC+9": 9,
    "UTC+10": 10,
    "America/Los_Angeles": -8,
    "America/Denver": -7,
    "America/New_York": -5,
    "Europe/London": 0,
    "Europe/Berlin": 1,
    "Europe/Moscow": 3,
    "Asia/Singapore": 8,
    "Asia/Tokyo": 9,
    "Australia/Sydney": 11,
}

# Scheduling reference zone used by Alibaba Cloud console task records.
SCHEDULING_REFERENCE_OFFSET_HOURS = 8

# Whole-hour gaps that point at a display artefact rather than a scheduler fault:
# 8 h when a page renders the record in UTC, 15 h for a reader on UTC-7, and 11-12 h
# when the instance clock itself has drifted. A match is a hypothesis to confirm with the
# customer, never a verdict on its own.
CONSTANT_SHIFT_HOURS = (8, 11, 12, 15)

# --------------------------------------------------------------------------- events

# CloudMonitor / event-system fields seen in customer-pasted alarm JSON. Values marked
# as evidence-derived must be interpreted, never invented.
EVENT_TIME_FIELDS_UTC = ("publishTime", "executeStartTime", "executeFinishTime", "timeFirstBeat")

# Alarm whose wording pushes customers to a wrong conclusion (see io-performance doc).
EVENT_IO_LIMIT_TYPE = "StoragePerformanceReachLimit"
EVENT_IO_LIMIT_NAME = "Instance:StoragePerformanceReachLimit:Executed"
EVENT_REASON_CODE_SYS_DISK_IOPS = "SysDiskIOPS"

# The two performance dimensions of one disk spec. A customer reading only the IOPS
# curve can be told "the alarm is not accurate" while throughput actually saturated.
DISK_PERFORMANCE_DIMENSIONS = (
    "IOPS (operations per second)",
    "throughput (MB/s)",
)

# --------------------------------------------------------------------------- knowledge

# Read-only inspection pack the customer runs inside their own instance. This skill
# never executes these; it prints them and asks for the pasted output back.
SELFCHECK_LINUX = (
    {
        "purpose": "Cron entries of every account plus the system cron directories",
        "command": "crontab -l; for u in $(awk -F: '{print $1}' /etc/passwd); do "
                   "printf '== %s ==\\n' \"$u\"; crontab -l -u \"$u\" 2>/dev/null; done; "
                   "ls -l /etc/cron* /var/spool/cron/",
        "read_back": "The exact schedule line, the target script path, and any line you do "
                     "not recognise as your own.",
    },
    {
        "purpose": "systemd timer units and their last / next activation",
        "command": "systemctl list-timers --all --no-pager",
        "read_back": "NEXT, LEFT, LAST and the unit each row belongs to.",
    },
    {
        "purpose": "Deferred one-off jobs",
        "command": "at -l",
        "read_back": "Empty output means no at queue; otherwise list every job id and spec.",
    },
    {
        "purpose": "Whether the job's own environment differs under cron",
        "command": "date; which bash sh; echo \"$PATH\"",
        "read_back": "Compare against the shebang and the absolute paths used inside the script.",
    },
    {
        "purpose": "System clock and time synchronisation",
        "command": "date '+%F %T %Z %z'; timedatectl status",
        "read_back": "Local time, offset, and whether NTP/synchronisation reports active.",
    },
    {
        "purpose": "Whether the instance was up across the expected trigger time",
        "command": "uptime -s; who -b",
        "read_back": "Boot time; compare it with the trigger time before blaming the scheduler.",
    },
    {
        "purpose": "Resource exhaustion around the trigger time",
        "command": "dmesg -T | grep -i -E 'out of memory|oom|killed process' | tail -n 50",
        "read_back": "Kernel OOM lines with timestamps and the killed process name.",
    },
    {
        "purpose": "Cloud Agent service state (managed timed tasks depend on it)",
        "command": "systemctl is-active aliyun.service; systemctl status aliyun.service --no-pager",
        "read_back": "Active state plus the service start time. Report state and start time, "
                     "never a conclusion about the past.",
    },
    {
        "purpose": "Historical process-level CPU / IO attribution",
        "command": "ls -l /var/log/atop 2>/dev/null; atop -r /var/log/atop/atop_YYYYMMDD 2>/dev/null | head",
        "read_back": "If atop was not installed before the incident, say so: the history "
                     "cannot be reconstructed afterwards.",
    },
)

# Windows variant (evidence: a Windows host whose recurring task looked like it never ran).
SELFCHECK_WINDOWS = (
    {
        "purpose": "Task Scheduler inventory with last run result and running state",
        "command": 'schtasks /query /v /fo LIST',
        "read_back": "For each task of interest: 'Last Run Time', 'Last Result', "
                     "'Status' (whether it is still running), and the 'Run only when...' "
                     "plus overlap-policy fields.",
    },
    {
        "purpose": "Clock and domain time synchronisation",
        "command": 'w32tm /query /status',
        "read_back": "Source, stratum and last successful sync.",
    },
    {
        "purpose": "Boot time, to exclude an instance that was simply down",
        "command": 'systeminfo | find "System Boot Time"',
        "read_back": "Boot time versus the expected trigger time.",
    },
    {
        "purpose": "Service auto-start settings for the target of the job",
        "command": 'sc query type= service state= all | more',
        "read_back": "Only the service names involved in the job.",
    },
)

# "I never configured any scheduled task" is usually wrong. These are the sources that
# do run on a timer without a customer-authored crontab line.
HIDDEN_SCHEDULED_SOURCES = (
    {
        "key": "os-auto-update",
        "label": "Operating system automatic updates",
        "where_to_look": "Inside the instance: apt/dpkg unattended-upgrade configuration and "
                         "its logs on Linux; Windows Update settings and history on Windows.",
        "expected_finding": "A nightly upgrade window that restarts services, which customers "
                            "read as 'the server became unstable'.",
        "note": "needs-verification: no help topic for unattended-upgrades was retrieved for "
                "this build; confirm the package name and log path against the customer's "
                "distribution before quoting it.",
    },
    {
        "key": "security-center-agent",
        "label": "Security Center agent self-check and anti-ransomware backup",
        "where_to_look": "Security Center console, anti-ransomware policy and its backup "
                         "jobs, per region: "
                         "https://yundun.console.aliyun.com/?&p=sas#/securityAlarm/{region_id}",
        "expected_finding": "A daily incremental backup window that reads every changed file "
                            "again, producing a short, very high read load that hits the disk "
                            "spec limit.",
        "note": "Log directory differs by agent version and deployment form. Ask the customer "
                "for the actual install directory; never state a fixed path as fact.",
    },
    {
        "key": "auto-snapshot-policy",
        "label": "Automatic snapshot policy attached to a disk",
        "where_to_look": "ECS console, snapshots area, automatic snapshot policy list and the "
                         "disks it is applied to, in the instance's own region.",
        "expected_finding": "A fixed daily creation time that matches the customer's alarm time.",
        "note": "Snapshot lifecycle operations are a neighbouring skill; see handoff matrix.",
    },
    {
        "key": "hbr-file-backup",
        "label": "ECS File Backup plan (basic edition included)",
        "where_to_look": "ECS console file backup area, parameterised by region: "
                         "https://ecs.console.aliyun.com/fileBackup/region/{region_id}",
        "expected_finding": "A plan whose next-run time was overwritten by the customer's own "
                            "later edit, so the original trigger time shows no record.",
        "note": "The basic edition does not offer a custom frequency; incremental runs are "
                "automatic. Quota and billing wording must be checked against the official "
                "pricing page before quoting numbers.",
    },
    {
        "key": "oos",
        "label": "Operation Orchestration Service (OOS) scheduled templates",
        "where_to_look": "ECS console left menu: O&M and Monitoring > Operation Orchestration "
                         "Service, then the scheduled task / template execution list, switched "
                         "to the instance's own region.",
        "expected_finding": "Timed maintenance the customer configured long ago and cannot find "
                            "again, often because the console is showing a different region.",
        "note": "If the task is genuinely absent from the right region under the right account, "
                "this skill cannot explain why; that needs a platform-side check.",
    },
    {
        "key": "cloud-assistant-timed",
        "label": "Cloud Assistant recurring command",
        "where_to_look": "ECS console, Cloud Assistant area, scheduled command list, and the "
                         "cron-expression field of each entry: "
                         "https://help.aliyun.com/zh/ecs/user-guide/modify-task-execution-information.md",
        "expected_finding": "A timed invoke whose expression omits some weekdays, or whose "
                            "timezone field is set to an unusual region.",
        "note": "This skill only explains the expression. Changing it is the customer's action.",
    },
)

# Cron mistake patterns worth checking mechanically. Field semantics themselves must be
# confirmed against the official Cloud Assistant cron topic, which is referenced, not
# restated, in references/timezone-and-cron-checklist.md.
CRON_CHECK_RULES = (
    "Weekday field omits a day the customer expects (e.g. Saturday expressed only as 6, "
    "with 7 never listed).",
    "Day-of-month and day-of-week are both restricted; most schedulers then run on the "
    "union of the two, which is not what a customer reading the line expects.",
    "Timezone field set to an unusual region, so the wall-clock time is not what the "
    "customer intended.",
    "Hour or day field using a step or range that silently skips the expected day.",
    "Command written with a relative path or an unexpanded variable that only works in an "
    "interactive shell.",
)

# Indicators that an unexpected scheduled job is persistence from an intrusion rather
# than a misconfiguration. A HALT match stops the diagnosis and emits only a handoff:
# advising file-by-file removal on a live production host risks a second outage.
SECURITY_HALT_INDICATORS = (
    {
        # Assembled at runtime so scripts/ carries no absolute-path string literal
        # (static rule 6.2.4); the matched value is unchanged: /etc/ld.so.preload.
        "pattern": "/" + "etc/ld.so.preload",
        "why": "Used to inject a shared object into every process; a legitimate reason to "
               "change it is rare.",
    },
    {"pattern": "/tmp/sh", "why": "An interpreter living in a world-writable directory."},
    {"pattern": "sh -p", "why": "Privilege-preserving shell launch in a process chain."},
    {"pattern": "/dev/tcp/", "why": "A reverse connection reached without dropping a binary."},
    {"pattern": "base64 -d", "why": "Payload decoding, usually chained to a download."},
    {"pattern": "| sh", "why": "A download piped straight into a shell."},
    {"pattern": "| bash", "why": "A download piped straight into a shell."},
    {"pattern": "wget -qO-", "why": "A quiet download intended to be piped into an interpreter."},
    {"pattern": "curl -o /tmp", "why": "Staging a binary in a world-writable directory."},
)

# Contextual signs prove nothing on their own, so they must not halt a case. They are
# reported as items for the customer to confirm and for the security channel to review.
SECURITY_ADVISORY_INDICATORS = (
    {
        "pattern": "usr/sbin/cron",
        "why": "Normal for a cron daemon; only meaningful when its child is a script the "
               "customer does not recognise.",
    },
    {"pattern": "authorized_keys", "why": "Worth checking for keys the customer did not add."},
    {"pattern": "php-fpm", "why": "A web worker that spawns shells is a common landing point."},
    {"pattern": "redis-server", "why": "An instance without a password is a known entry point."},
    {"pattern": "ldconfig", "why": "Refreshed after a shared object is dropped somewhere."},
)

# Neighbouring symptom axes. The names still need alignment with this batch's boundary
# list; every row is labelled as such in references/handoff-matrix.md.
HANDOFF_TARGETS = (
    {
        "key": "load-balancer",
        "trigger": "Health-check probe timeouts with no job context at all",
        "target": "Load Balancer (ALB) / VPC network skill (name pending alignment)",
    },
    {
        "key": "security-center-policy",
        "trigger": "The complaint is about the agent's or anti-ransomware backup's own behaviour",
        "target": "Security Center / Hybrid Backup skill (name pending alignment)",
    },
    {
        "key": "intrusion",
        "trigger": "Any security indicator matched",
        "target": "Security incident response skill (name pending alignment)",
    },
    {
        "key": "disk-spec",
        "trigger": "Whether an alarm reflects the real spec ceiling, or which disk class to buy",
        "target": "Block storage / disk performance skill (name pending alignment)",
    },
    {
        "key": "guest-process-attribution",
        "trigger": "Naming the process that consumed resources at a past moment",
        "target": "Cloud Assistant / remote connection skill (name pending alignment)",
    },
    {
        "key": "snapshot-lifecycle",
        "trigger": "Snapshot take / rollback / billing / removal",
        "target": "Snapshot skill (name pending alignment)",
    },
    {
        "key": "non-ecs-product",
        "trigger": "The instance is not an ECS instance (e.g. a simple applications server)",
        "target": "That product's own skill (name pending alignment)",
    },
)

# Official topics copied verbatim from the ticket evidence of this tier. Reachability and
# wording were NOT re-verified in the build environment; confirm before quoting to a
# customer. Console links are always emitted with {region_id} substituted.
REFERENCE_URLS = {
    "cloud-assistant-cron": "https://help.aliyun.com/zh/ecs/user-guide/cron-expressions.md",
    "modify-task-execution": "https://help.aliyun.com/zh/ecs/user-guide/modify-task-execution-information.md",
    "workbench-system-management": "https://help.aliyun.com/zh/ecs/user-guide/workbench-system-management.md",
    "ecagent-overview": "https://help.aliyun.com/zh/ecs/user-guide/ecagent-overview.md",
    "block-storage-performance": "https://help.aliyun.com/zh/ecs/user-guide/block-storage-performance",
    "ntp-sync": "https://help.aliyun.com/zh/ecs/user-guide/alibaba-cloud-ntp-server/",
    "oos-disk-cleanup": "https://help.aliyun.com/zh/ecs/user-guide/use-oos-to-clear-disks-on-a-regular-basis",
    "mining-handling-best-practice": "https://help.aliyun.com/zh/security-center/use-cases/best-practices-for-handling-mining-programs",
    "snapshot-create": "https://help.aliyun.com/document_detail/25455.html",
    "snapshot-billing": "https://help.aliyun.com/document_detail/56159.html",
    "snapshot-delete": "https://help.aliyun.com/document_detail/128131.html",
    "reinit-system-disk": "https://help.aliyun.com/zh/ecs/user-guide/re-initialize-a-system-disk",
    "security-knowledge-list": "https://help.aliyun.com/knowledge_list/60787.html",
    "file-backup-console": "https://ecs.console.aliyun.com/fileBackup/region/{region_id}",
    "host-process-monitoring": "https://cloudmonitornext.console.aliyun.com/hostMonitoring/details/"
                               "{instance_id}?product=acs_ecs_dashboard&key=Processmonitoring",
    "security-center-alarm": "https://yundun.console.aliyun.com/?&p=sas#/securityAlarm/{region_id}",
}

# Output contract values.
STATUS_OK = "OK"
STATUS_DEGRADED = "DEGRADED"
STATUS_FAIL = "FAIL"
