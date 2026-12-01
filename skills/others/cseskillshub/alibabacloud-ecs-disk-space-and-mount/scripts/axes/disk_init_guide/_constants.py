"""Constants for the ECS disk re-initialization and system-disk reset guide.

All reference data used by the entry script is embedded here as code constants;
no data files are shipped inside ``scripts/``.
"""

from __future__ import annotations

SKILL_NAME = "alibabacloud-ecs-disk-init-guide"

# ---------------------------------------------------------------- CLI plumbing
ALIYUN_BIN = "aliyun"
CLI_TIMEOUT_SECONDS = 60
CLI_RETRIES = 3
RETRY_BACKOFF_SECONDS = 1.5
POLL_TIMEOUT_SECONDS = 90
THROTTLE_CODES = (
    "Throttling",
    "Throttling.User",
    "Throttling.Api",
    "ServiceUnavailable",
    "InternalError",
    "SystemBusy",
)
TRANSIENT_HTTP_MARKERS = ("500", "502", "503", "504", "timeout", "timed out")
MAX_PAGE_SIZE = 50
POLL_INTERVAL_SECONDS = 3
POLL_MAX_ATTEMPTS = 20

# --------------------------------------------------------------- API identity
ECS_PRODUCT = "ecs"
ECS_VERSION = "2014-05-26"
STS_PRODUCT = "sts"
STS_VERSION = "2015-04-01"
STS_PLUGIN_ACTION = "GetCallerIdentity"

# Actions this skill may call. Anything else is refused by build_request().
READ_ACTIONS = (
    "DescribeInstances",
    "DescribeDisks",
    "DescribeSnapshots",
    "DescribeInvocations",
)
GATED_WRITE_ACTIONS = (
    "RunCommand",
    "CreateSnapshot",
)
ALLOWED_ACTIONS = READ_ACTIONS + GATED_WRITE_ACTIONS + ("GetCallerIdentity",)

# Enforcement is a positive whitelist only: build_request() refuses any action
# absent from ALLOWED_ACTIONS. Destructive cloud operations are never named or
# constructed in executable code; they exist solely as manual console guidance in
# SKILL.md section 2 and the knowledge files under references/.

# ------------------------------------------------------- guest command policy
LINUX_COMMAND_WHITELIST = (
    "df -h",
    "findmnt",
    "stat",
    "ls",
    "wc -l",
)
WINDOWS_COMMAND_WHITELIST = (
    "Get-Volume",
    "Get-PSDrive",
)
# Non-mutating but intentionally excluded for this skill; ask the customer for a
# screenshot or pasted output instead of widening the whitelist at runtime.
EXCLUDED_COMMANDS = (
    "lsblk",
    "blkid",
    "cat /etc/fstab",
    "Get-Disk",
)
COMMAND_TYPE_BY_OS = {
    "linux": "RunShellScript",
    "windows": "RunPowerShellScript",
}
COMMAND_TIMEOUT_SECONDS = 30

# A whitelisted command may carry plain path or option arguments, nothing else.
# Cloud Assistant executes the content through a shell, so every character that
# could start a second command, a redirection or an expansion is absent from this
# allowlist and the whole command is rejected before it is dispatched.
SAFE_ARGUMENT_CHARACTERS = (
    "abcdefghijklmnopqrstuvwxyz"
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    "0123456789"
    "._-,=:+/@"
)
MAX_COMMAND_LENGTH = 200
MAX_ARGUMENT_COUNT = 4

# ------------------------------------------------------------- console layout
DISK_CONSOLE_URL = "https://ecs.console.aliyun.com/disk/region/{region_id}"
INSTANCE_CONSOLE_URL = "https://ecs.console.aliyun.com/server/{instance_id}/detail?regionId={region_id}"
SNAPSHOT_CONSOLE_URL = "https://ecs.console.aliyun.com/snapshot/region/{region_id}"
CONSOLE_PATH_REINIT = (
    "ECS console > Instances > click the instance ID > Block Storage tab > "
    "find the target disk > Full Operations > Re-initialize Disk"
)

# --------------------------------------------------- help documents (evidence)
HELP_DOCS = {
    "reinitialize_disk": "https://help.aliyun.com/zh/ecs/user-guide/re-initialize-a-disk.md",
    "reinitialize_system_disk_steps": "https://help.aliyun.com/document_detail/25449.html",
    "reinitialize_data_disk": "https://help.aliyun.com/zh/ecs/user-guide/re-initialize-a-data-disk",
    "reinit_disk_api": "https://help.aliyun.com/zh/ecs/developer-reference/api-ecs-2014-05-26-reinitdisk.md",
    "replace_system_disk_api": "https://help.aliyun.com/zh/ecs/developer-reference/api-ecs-2014-05-26-replacesystemdisk.md",
    "image_instant_access": "https://help.aliyun.com/zh/ecs/user-guide/image-instant-access.md",
    "create_snapshot": "https://help.aliyun.com/zh/ecs/user-guide/create-a-snapshot-of-a-disk",
    "create_snapshot_doc": "https://help.aliyun.com/document_detail/25455.html",
    "snapshot_billing": "https://help.aliyun.com/zh/ecs/product-overview/snapshots-1",
    "snapshot_billing_doc": "https://help.aliyun.com/document_detail/56159.html",
    "delete_snapshot": "https://help.aliyun.com/zh/ecs/user-guide/delete-a-snapshot-1",
    "delete_custom_image": "https://help.aliyun.com/zh/ecs/user-guide/delete-a-custom-image",
    "emergency_response_service": "https://help.aliyun.com/zh/mss/product-overview/service-catalog",
}

# --------------------------------------------------------------- knowledge map
REFERENCE_FILES = (
    "references/ram-policies.md",
    "references/init-precheck.md",
    "references/reinit-failure.md",
    "references/data-disk-init-linux.md",
    "references/data-disk-init-windows.md",
    "references/post-reset-checklist.md",
    "references/snapshot-first-and-billing.md",
    "references/handoff-boundaries.md",
)

# Instance power states returned by DescribeInstances. Only a fully stopped
# instance offers the re-initialization entry point; a transitional state means
# the answer is not known yet and has to be re-checked.
RUNNING_STATES = ("Running",)
STOPPED_STATES = ("Stopped",)
TRANSITIONAL_STATES = ("Pending", "Starting", "Stopping")

# States of a disk that make re-initialization impossible or irrelevant.
DISK_STATES_BLOCKING = ("Creating", "ReIniting", "Attaching", "Detaching")

# Snapshot progress states returned by DescribeSnapshots.
SNAPSHOT_ACCOMPLISHED = "accomplished"
SNAPSHOT_PROGRESSING = ("progressing", "waiting")

# --------------------------------------------------------------- billing facts
SNAPSHOT_UNIT_PRICE_NOTE = (
    "Snapshots are billed separately by used capacity; a figure quoted in "
    "support tickets for the China site standard storage rate is "
    "0.12 CNY per GB per month. Confirm the current rate on the snapshot "
    "billing page before relying on it: " + HELP_DOCS["snapshot_billing"]
)
REINIT_BILLING_NOTE = (
    "Re-initializing a disk and resetting the operating system of an existing "
    "instance do not incur a task fee; only the snapshots you create are billed "
    "separately."
)

# ------------------------------------------------------------- post-reset facts
POST_RESET_FACTS = (
    "The public IP address and the system disk ID do not change after "
    "re-initialization.",
    "All data on the re-initialized disk is erased and cannot be recovered; "
    "software, configuration and data must be redeployed.",
    "Data disks attached to a Linux instance are not mounted automatically "
    "after the system disk is reset; mount them again and clean up stale "
    "/etc/fstab entries.",
    "A data disk re-initialized to a clean state has no partition table and no "
    "file system until the customer creates them inside the operating system.",
)

# ------------------------------------------------------------ hand-off targets
# Matched by the `handoff` mode against the customer's own wording. `keywords`
# holds short distinctive fragments, `stop` what the agent must not keep doing,
# `target` where the case goes, `note` the boundary fact to say out loud.
HANDOFF_MAP = {
    "disk-expand": {
        "keywords": ("extend volume", "after the resize", "resized", "enlarged",
                     "shrink", "shrunk", "smaller size", "old size"),
        "stop": "do not diagnose this as a reset path",
        "target": "alibabacloud-ecs-disk-expand-diagnosis",
        "note": "capacity that the console shows but the guest does not is a partition "
                "and file-system extension question; a cloud disk can be enlarged but "
                "never shrunk",
    },
    "snapshot-rollback": {
        "keywords": ("roll back", "rollback", "restore the disk", "recover my files",
                     "get my files back", "restore from snapshot"),
        "stop": "do not describe re-initialization as a way to get data back",
        "target": "alibabacloud-ecs-disaster-recovery-snapshot",
        "note": "a reset removes data and preserves nothing; recovering an earlier state "
                "from a snapshot is a different operation with different prerequisites",
    },
    "instance-state": {
        "keywords": ("cannot boot", "will not boot", "not booting", "maintenance mode",
                     "emergency mode", "sulogin", "give root password", "1662001149",
                     "stuck in starting", "stuck in stopping", "fsck"),
        "stop": "do not keep querying disks and never offer a reset or a format as the fix",
        "target": "alibabacloud-ecs-instance-state-diagnosis",
        "note": "this skill contributes only the trigger cause: a stale /etc/fstab entry "
                "for a detached data disk drops the boot into a maintenance shell",
    },
    "disk-io": {
        "keywords": ("io slow", "iops", "throughput", "latency", "performance below",
                     "very slow disk"),
        "stop": "do not attribute the slowness to the reset",
        "target": "alibabacloud-ecs-disk-io-diagnosis",
        "note": "performance against the purchased level is a separate diagnosis axis",
    },
    "capacity": {
        "keywords": ("disk is full", "no space left", "inode", "free up", "clean up space",
                     "keep some folders", "disk usage"),
        "stop": "do not offer cleanup commands from this skill",
        "target": "the disk capacity and inode tier",
        "note": "export what has to be kept first; a reset is whole-disk and selective "
                "preservation does not exist",
    },
    "security": {
        "keywords": ("hacked", "intrusion", "ransomware", "ransom", "virus", "malware",
                     "mining", "blocked by the platform", "tcp 22", "outbound blocked"),
        "stop": "do not present a reset, a format or a rollback as remediation",
        "target": "Security Center, security-group port restriction, managed emergency "
                  "response, or a human ticket",
        "note": "a reset does not close the vulnerability that was exploited, a rollback "
                "restores whatever was already inside the snapshot, and a platform "
                "restriction is lifted on its own schedule",
    },
    "guest-automation": {
        "keywords": ("ansible", "playbook", "cloud-init", "user data", "initial password",
                     "temporary password", "certificate", "middleware"),
        "stop": "do not debug guest software or application credentials from here",
        "target": "guest OS automation, database, or certificate support",
        "note": "these cases mention initialization but none of them is a cloud-disk "
                "initialization",
    },
}

# Customer-visible wording collected from ticket dialogues, mapped to the mode
# that answers it. Standard API error codes for these cases are not part of the
# knowledge shipped with this skill, so only what the customer can actually see
# is matched here; no error code is asserted beyond the self-diagnosis code that
# the console prints, which is a hand-off key in HANDOFF_MAP.
SYMPTOM_PHRASES = {
    "reset the server to its original state": "precheck",
    "restore to factory": "precheck",
    "re-initialize the disk": "precheck",
    "replace the system disk": "precheck",
    "button is greyed out": "precheck",
    "cannot find the initialization": "precheck",
    "where is the re-initialize": "precheck",
    "source snapshot used to create the disk was deleted": "reinit-failure",
    "cannot re-initialize": "reinit-failure",
    "initialization keeps failing": "reinit-failure",
    "custom image cannot be deleted": "reinit-failure",
    "data disk is not visible": "guest-check",
    "disk is offline": "guest-check",
    "no new drive letter": "guest-check",
    "not initialized": "guest-check",
    "not mounted after": "checklist",
    "setup screen after every reboot": "checklist",
    "everything is still there after the reset": "checklist",
    "what does a snapshot cost": "snapshot-backup",
    "keep a few folders": "snapshot-backup",
}
