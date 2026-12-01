#!/usr/bin/env python3
"""
_constants.py -- Embedded static data for ECS RAID/LVM Volume Management Diagnosis
==================================================================================
SECURITY: This skill is strictly READ-ONLY on the cloud side. It never reads,
writes, caches or logs any AccessKey credential; authentication is resolved
exclusively by the aliyun CLI default credential chain. No AK/SK handling
anywhere in this module.

Per platform rule MUST 1.1.2 the scripts/ directory may only contain
executable code, so ALL static reference data (API metadata, guest-command
policy tables, expand-chain knowledge, handoff rules, help-doc links, FAQ
knowledge distilled from real support tickets) is embedded here as Python
constants. There are NO data files in this skill.
"""

# ---------------------------------------------------------------------------
# Skill / API metadata
# ---------------------------------------------------------------------------

SKILL_NAME = "alibabacloud-ecs-raid-lvm-diagnosis"

# Observability: one 32-char hex session id per run, attached to every call.
# The template is skill-level, so all calls of one run aggregate together.
USER_AGENT_TEMPLATE = "AlibabaCloud-Agent-Skills/{skill}/{session-id} skill-version/{skill-version}"

# Central STS endpoint (region-less identity service). ECS endpoints are
# resolved by the aliyun CLI from the --region argument; no fixed endpoint.
STS_ENDPOINT = "sts.aliyuncs.com"

# API versions actually invoked by the scripts (informational; the aliyun
# CLI carries its own metadata).
API_VERSIONS = {
    "ecs": "2014-05-26",
    "sts": "2015-04-01",
}

ECS_PRODUCT = "ecs"

# ---------------------------------------------------------------------------
# Timeouts / pagination limits (MUST 7.6.1: every subprocess call passes
# DEFAULT_TIMEOUT; never call the cloud without a timeout)
# ---------------------------------------------------------------------------

DEFAULT_TIMEOUT = 60          # seconds, per CLI invocation attempt
MAX_PAGES = 20                # hard guardrail on PageNumber pagination loops
PAGE_SIZE = 100               # records per page for ECS Describe* queries

# ---------------------------------------------------------------------------
# Guest-side command policy (RO_GUEST prototype)
# ---------------------------------------------------------------------------
# Two strictly separated tiers. Tier 1 (whitelist) lists the ONLY in-guest
# commands that a supervised channel (Workbench / Cloud Assistant dispatch,
# operated by a human supporter) may run, and only after the customer has
# been told the exact command, its scope, its read-only nature and its
# reversibility, and has confirmed THAT single command. Tier 2 lists the
# LVM/partition structure reads that are NOT on the low-risk whitelist:
# this skill NEVER executes them by any channel; they are printed as a
# checklist for the CUSTOMER to run and paste back.

GUEST_WHITELIST = [
    {
        "command": "findmnt",
        "purpose": "show the mount table: which device (including LVM mapper "
                   "devices) is mounted on which mount point, with filesystem "
                   "type and mount options",
        "scope": "reads the kernel mount table only; touches no disk data",
        "readonly": "yes - makes no change",
        "reversible": "not applicable (no change is made)",
    },
    {
        "command": "df -h",
        "purpose": "show filesystem-level capacity (size / used / available / "
                   "use%) for every mounted filesystem",
        "scope": "reads filesystem superblock counters only",
        "readonly": "yes - makes no change",
        "reversible": "not applicable (no change is made)",
    },
    {
        "command": "df -i",
        "purpose": "show inode usage per mounted filesystem (full-disk "
                   "symptoms with free space remaining are often inode "
                   "exhaustion)",
        "scope": "reads filesystem counters only",
        "readonly": "yes - makes no change",
        "reversible": "not applicable (no change is made)",
    },
    {
        "command": "stat <mount-point>",
        "purpose": "show the device number of a mount point, helping map a "
                   "mount point back to its block device / logical volume",
        "scope": "reads one inode's metadata",
        "readonly": "yes - makes no change",
        "reversible": "not applicable (no change is made)",
    },
]

# Tier 2 -- customer-executed checklist. Each entry is READ-ONLY when run in
# the exact listing form shown; the warnings name the destructive variants
# that must never be used for diagnosis.
CUSTOMER_RUN_CHECKLIST = [
    {
        "command": "lsblk",
        "purpose": "block-device tree with sizes: shows whether the OS sees "
                   "the new cloud-disk capacity, and how partitions / LVM "
                   "members / mapper devices are stacked",
        "warning": "",
    },
    {
        "command": "pvs",
        "purpose": "list LVM physical volumes with PV size, free space and "
                   "the volume group each PV belongs to",
        "warning": "",
    },
    {
        "command": "vgs",
        "purpose": "list LVM volume groups with total size and unallocated "
                   "free space",
        "warning": "",
    },
    {
        "command": "lvs",
        "purpose": "list LVM logical volumes with their sizes and attributes",
        "warning": "",
    },
    {
        "command": "blkid",
        "purpose": "show filesystem / LVM signature type per block device "
                   "(helps tell an LVM member from a plain partition)",
        "warning": "",
    },
    {
        "command": "fdisk -l",
        "purpose": "list partition tables, partition sizes and start sectors "
                   "(start-sector evidence matters after a scripted fdisk "
                   "rebuild went wrong)",
        "warning": "listing form ONLY (-l). Interactive fdisk writes the "
                   "partition table and must never be used for diagnosis.",
    },
    {
        "command": "parted <device> print",
        "purpose": "list the partition table and its type (MBR/msdos vs GPT) "
                   "without changing it",
        "warning": "print subcommand ONLY. Other parted subcommands write "
                   "the partition table.",
    },
    {
        "command": "cat /proc/mdstat",
        "purpose": "show whether a software RAID (mdadm) array exists and "
                   "its assembly state - identification only",
        "warning": "",
    },
]

# Mandatory confirmation template (must be presented to the customer before
# ANY in-guest command is executed through a supervised channel).
CONFIRMATION_TEMPLATE = (
    "Before any in-guest command runs, ALL of the following must be stated "
    "to the customer and confirmed: (1) the exact command text; (2) its "
    "scope (what it reads); (3) its read-only nature; (4) whether it is "
    "reversible (for pure reads: no change is made, so reversibility is "
    "not applicable). One confirmation is valid for ONE command only. A "
    "prior authorization covers only the exact commands it named. Commands "
    "outside the whitelist are refused for execution and are given to the "
    "customer as manual steps instead. If the channel fails, the Cloud "
    "Assistant agent is offline, or authorization is missing, the run "
    "outputs STATUS: DEGRADED and falls back to asking the customer to run "
    "the checklist and paste the outputs back."
)

# ---------------------------------------------------------------------------
# Expand-chain model (four capacity layers compared top-down)
# ---------------------------------------------------------------------------

CHAIN_PAIRS = ["cloud-vs-block", "block-vs-pv", "vg-vs-lv", "lv-vs-fs"]

BREAK_GUIDANCE = {
    "cloud-vs-block": {
        "title": "The OS does not see the new cloud-disk capacity",
        "meaning": "The console-side (cloud) disk size is larger than the "
                   "block-device size visible inside the OS.",
        "steps": [
            "Check in the ECS console how the expansion was executed: an "
            "ONLINE expansion takes effect inside the OS without any "
            "restart; an OFFLINE expansion only becomes visible after the "
            "instance is restarted FROM THE ECS CONSOLE.",
            "A reboot typed inside the OS does NOT make an offline "
            "expansion visible - restart the instance from the ECS console "
            "(customer-executed operation).",
            "If the console shows the expansion was ordered as online but "
            "the OS still sees the old size, verify the actually executed "
            "expansion type in the console operation history; a known "
            "ticket pattern is an online-ordered expansion that was "
            "executed offline. Remedy: perform one more online expansion "
            "of the smallest step from the console (customer-executed).",
            "Afterwards re-read lsblk and re-run this diagnosis to verify.",
        ],
        "risk": "Console restart interrupts running services - the customer "
                "should pick a low-traffic window. This skill never "
                "restarts anything.",
    },
    "block-vs-pv": {
        "title": "The LVM physical volume was not grown to the new device "
                 "size",
        "meaning": "The OS sees the new block-device size, but the physical "
                   "volume (or its partition) on that device is still the "
                   "old size, so the volume group gained nothing.",
        "steps": [
            "Customer-executed: grow the PV metadata with "
            "pvresize <device-or-partition> (for example the whole disk "
            "device or its single LVM partition).",
            "Verify with pvs and vgs: PSize and VSize/VFree must have grown.",
            "If the PV sits on a partition that itself is still the old "
            "size, the PARTITION must be grown first - that is a "
            "partition-layer operation and belongs to the disk-expand "
            "skill (see handoff rules), not to LVM.",
        ],
        "risk": "Take a disk snapshot in the console FIRST "
                "(customer-executed; this skill never creates snapshots). "
                "pvresize only extends PV metadata, but any mistake in the "
                "device name can hit the wrong disk.",
    },
    "vg-vs-lv": {
        "title": "The logical volume was not extended into the free volume "
                 "group space",
        "meaning": "The volume group has unallocated space (or is larger "
                   "than the logical volume) but the LV still has the old "
                   "size.",
        "steps": [
            "Customer-executed: extend the LV, typically "
            "lvextend -l +100%FREE /dev/<vg>/<lv> (or an explicit size "
            "with -L).",
            "Verify with lvs: the LV size must have grown.",
            "The filesystem on the LV still shows the old size until it is "
            "grown as well (see the lv-vs-fs guidance).",
        ],
        "risk": "Snapshot first (customer-executed). Extending is additive; "
                "shrinking an LV is destructive and is NOT covered by this "
                "guidance - XFS cannot be shrunk at all.",
    },
    "lv-vs-fs": {
        "title": "The filesystem was not grown to the logical volume size",
        "meaning": "The LV is large enough but the filesystem on it still "
                   "reports the old capacity (df -h unchanged).",
        "steps": [
            "Customer-executed, XFS: xfs_growfs <mount-point> while the "
            "filesystem is mounted.",
            "Customer-executed, ext4: resize2fs <mapper-device>.",
            "Verify with df -h: the filesystem size must now match the LV "
            "size.",
        ],
        "risk": "NEVER reboot or interrupt a running grow operation - an "
                "interrupted XFS expansion corrupts the filesystem (real "
                "ticket evidence). XFS can only grow, never shrink. "
                "Snapshot first (customer-executed).",
    },
}

AWAITING_READINGS_GUIDANCE = {
    "title": "Layer comparison is incomplete",
    "meaning": "One side of this comparison has no reading yet (cloud data "
               "unavailable, or the customer has not pasted the matching "
               "guest output).",
    "steps": [
        "Present the guest-reading checklist to the customer (one command "
        "per confirmation) and ask for the outputs to be pasted back.",
        "Re-run this diagnosis with --guest-file <pasted-output-file> to "
        "complete the layer comparison.",
    ],
    "risk": "Until the readings exist, the conclusion stays 'pending "
            "readings' - never guess a layer size.",
}

# ---------------------------------------------------------------------------
# Symptom classification keywords (deterministic routing; the customer
# states symptoms, never root causes)
# ---------------------------------------------------------------------------

WEBSITE_INDICATORS = ("website", "web site", "cannot be opened",
                      "can not be opened", "cannot open", "unreachable",
                      "cannot access", "can not access", "timeout when browsing")

DISK_CONTEXT_WORDS = ("disk", "lvm", "volume", "raid", "partition",
                      "resize", "expand", "extend", "mount", "fdisk",
                      "lv", "vg", "pv", "filesystem", "file system",
                      "xfs", "ext4", "growpart", "lsblk", "mdadm",
                      "snapshot", "capacity")

FS_DAMAGE_WORDS_A = ("xfs", "filesystem", "file system", "ext4")
FS_DAMAGE_WORDS_B = ("corrupt", "repair", "hang", "hung", "stuck", "busy",
                     "cannot mount", "can not mount", "not mount",
                     "mount fail", "fails to mount")

LVM_DAMAGE_WORDS_A = ("lvm", "volume group", "logical volume")
LVM_DAMAGE_WORDS_B = ("broken", "damage", "corrupt", "lost", "missing",
                      "invalid", "not recognized", "fail", "disappear",
                      "gone", "sgdisk", "fdisk", "deleted", "boot")

EXPAND_WORDS = ("resize", "expand", "extend", "grow", "enlarge",
                "old size", "old capacity", "still shows", "did not grow",
                "not grow", "unchanged")

IMAGE_SNAPSHOT_WORDS_A = ("image", "snapshot")
IMAGE_SNAPSHOT_WORDS_B = ("lvm", "standard partition", "swap", "partition")

RAID_WORDS = ("raid", "mdadm", "md array")

# ---------------------------------------------------------------------------
# Knowledge topics (distilled from real support tickets + official docs)
# ---------------------------------------------------------------------------

KNOWLEDGE_TOPICS = {
    "expand-without-lvm": {
        "question": "Is LVM required to expand an ECS cloud disk? I did not "
                    "configure LVM at purchase time - can the disk still be "
                    "grown later?",
        "answer": "No. ECS cloud disks support online expansion with or "
                  "without LVM; LVM is not a prerequisite. After the "
                  "console-side expansion completes, grow the partition and "
                  "the filesystem inside the OS. Without LVM that is a "
                  "partition-layer task (growpart/parted + resize2fs or "
                  "xfs_growfs) and belongs to the disk-expand skill; with "
                  "LVM the chain is pvresize + lvextend + filesystem grow, "
                  "which this skill diagnoses.",
        "docs": ["create-lvm", "extend-lv", "resize-linux-disks"],
    },
    "offline-vs-online-expansion": {
        "question": "I expanded the disk but the OS still shows the old "
                    "size. I even rebooted from inside the OS.",
        "answer": "An OFFLINE expansion only becomes visible after the "
                  "instance is restarted FROM THE ECS CONSOLE; a reboot "
                  "typed inside the OS does not re-present the disk. An "
                  "ONLINE expansion takes effect without any restart. If "
                  "the expansion was ordered as online but the OS still "
                  "sees the old capacity, verify the actually executed "
                  "type in the console operation history - tickets show "
                  "cases where an online-ordered expansion was executed "
                  "offline; the practical remedy is one more online "
                  "expansion of the smallest step from the console "
                  "(customer-executed), then re-check with lsblk.",
        "docs": ["resize-linux-disks"],
    },
    "lvm-expand-steps": {
        "question": "The cloud disk was expanded and the OS sees it - what "
                    "are the LVM steps to actually use the new space?",
        "answer": "Customer-executed sequence, each step verified before "
                  "the next: (1) snapshot the disk in the console first; "
                  "(2) pvresize on the PV device, verify with pvs/vgs; "
                  "(3) lvextend the target LV (typically -l +100%FREE), "
                  "verify with lvs; (4) grow the filesystem: xfs_growfs "
                  "<mount-point> for XFS or resize2fs <mapper-device> for "
                  "ext4, verify with df -h. Never interrupt or reboot "
                  "during step 4 - an interrupted XFS grow corrupts the "
                  "filesystem. XFS can grow but never shrink. This skill "
                  "executes none of these; after the customer runs them it "
                  "re-verifies with the same read-only readings.",
        "docs": ["extend-lv", "resize-linux-disks"],
    },
    "image-spec-lvm": {
        "question": "I created a custom image from an LVM-based instance "
                    "and the instances launched from it show standard "
                    "partitions instead of LVM. Is that a fault? Does it "
                    "affect my service, future expansion, or swap?",
        "answer": "Not a fault: the Alibaba Cloud image specification "
                  "requires that disks in a custom image are NOT managed "
                  "with LVM, so the image creation process automatically "
                  "converts LVM layouts into standard partitions. Running "
                  "services are not affected by this conversion. The "
                  "disks of instances created from the image still support "
                  "online (hot) expansion without a restart - but the "
                  "in-OS steps are then the non-LVM partition/filesystem "
                  "steps (disk-expand skill), not pvresize/lvextend. A "
                  "swap volume that lived on LVM is not carried over by "
                  "the image and must be reconfigured manually on the new "
                  "instance.",
        "docs": ["image-spec", "image-partition-spec", "resize-linux-disks",
                 "swap-config"],
    },
    "data-disk-snapshot-limit": {
        "question": "Can I turn a snapshot of my data disk into the system "
                    "disk of an instance (for example after the original "
                    "system disk became unbootable)?",
        "answer": "No. A custom image can only be created from a SYSTEM "
                  "disk snapshot (or a whole-instance snapshot); a data "
                  "disk snapshot cannot become a custom image, so it cannot "
                  "be turned into a system disk through imaging. Feasible "
                  "recovery paths: create a disk from the data-disk "
                  "snapshot, attach it to a rescue instance and extract the "
                  "data, or migrate the data to a new instance. All of "
                  "these are customer-executed write operations outside "
                  "this read-only skill; it identifies which snapshot type "
                  "exists (SourceDiskType) so the right path is chosen "
                  "without trial and error.",
        "docs": [],
    },
    "raid-identification": {
        "question": "Is my disk set a RAID array, and what does this skill "
                    "do about RAID?",
        "answer": "This skill IDENTIFIES software RAID: cloud-side it "
                  "reconciles disk count and attachment via read-only "
                  "queries; guest-side identification uses the customer's "
                  "pasted /proc/mdstat and lsblk outputs (md/raid member "
                  "types). Array-internal diagnosis and any mdadm-level "
                  "operation are out of scope - mdadm reads are not on the "
                  "low-risk whitelist, so they are always customer-run, "
                  "and RAID rebuilds are human-only. For building or "
                  "managing a RAID array on Linux, follow the official "
                  "document.",
        "docs": ["raid-linux"],
    },
    "lvm-damage-triage": {
        "question": "My LVM stopped working after a partition operation "
                    "(fdisk rebuild, sgdisk MBR-to-GPT conversion, a "
                    "scripted partition change, or a deleted LVM label). "
                    "What now?",
        "answer": "Stop-loss first, in this order: (1) STOP every further "
                  "partition-table or conversion operation on that disk - "
                  "re-running a conversion or an interactive fdisk can "
                  "destroy what is still recoverable; (2) the customer "
                  "creates a fresh snapshot of the disk in the console NOW "
                  "as a rollback baseline (customer-executed; this skill "
                  "never creates snapshots); (3) the customer pastes the "
                  "read-only structure reads (lsblk, blkid, pvs, vgs, lvs, "
                  "parted <device> print, fdisk -l) so the damage shape can "
                  "be classified: PV signatures still discoverable (likely "
                  "recoverable by metadata re-import, human decision) "
                  "versus partition table rewritten over LVM metadata "
                  "(destructive rebuild - human support only); (4) data "
                  "recovery via snapshot rollback or a rescue instance is "
                  "handed off to the snapshot-recovery skill / human "
                  "support. Known ticket shapes: a scripted fdisk rebuild "
                  "with a wrong start sector (should have kept the "
                  "original first sector) destroying the LVM layout; an "
                  "sgdisk MBR-to-GPT conversion after which the VG was no "
                  "longer recognized; an fdisk deletion of the LVM type "
                  "label on a system disk making the instance unbootable.",
        "docs": [],
    },
    "fs-repair-boundary": {
        "question": "The filesystem mount hangs or reports the device is "
                    "busy after an interrupted expansion. Will this skill "
                    "repair it?",
        "answer": "No - filesystem repair (xfs_repair, fsck and similar) is "
                  "NEVER executed or auto-recommended for blind execution "
                  "by this skill. Read-only diagnosis can show: whether "
                  "the filesystem is mounted at all (findmnt), whether a "
                  "stale mount process still holds the device (the 'device "
                  "busy' message during repair attempts is typically a "
                  "leftover mount process that never finished), and "
                  "whether a snapshot baseline exists to roll back to. The "
                  "repair decision (including forced-log options and their "
                  "data-loss risk) belongs to the customer and human "
                  "support: snapshot or image backup first, clear the "
                  "stale mount process, then repair, then mount, then grow "
                  "the filesystem - in that order, with explicit risk "
                  "acceptance. This skill re-verifies read-only afterwards.",
        "docs": [],
    },
    "false-hit-website": {
        "question": "The request mentions 'lvm' only because a domain name "
                    "or URL contains those letters (website accessibility "
                    "problem).",
        "answer": "This is a false hit for this skill. Website "
                  "accessibility and cross-border link quality problems "
                  "are diagnosed by the website/network skills, not here. "
                  "Hand off with the customer's exact symptom (which URL, "
                  "from where, what error) and do not start any disk "
                  "diagnosis.",
        "docs": [],
    },
    "windows-boundary": {
        "question": "The instance runs Windows - does this skill cover "
                    "Windows volumes?",
        "answer": "This release covers Linux instances only. Windows "
                  "dynamic disks and mirrored volumes have no direct LVM "
                  "equivalent, and no Windows evidence backed this skill's "
                  "build; state the boundary and hand off to human "
                  "support for Windows volume questions.",
        "docs": [],
    },
}

# ---------------------------------------------------------------------------
# Handoff rules. Only alibabacloud-ecs-disk-expand-diagnosis has a verified
# skill id; every other neighbour is described by capability, because its exact
# skill name was not part of the verified contract for this tier. Describing a
# boundary by capability is honest; inventing an id is not.
# ---------------------------------------------------------------------------

HANDOFF_RULES = [
    {
        "neighbor": "alibabacloud-ecs-disk-expand-diagnosis",
        "when": "The main symptom is the console expansion itself or the "
                "NON-LVM layers: growing a plain partition (growpart / "
                "parted), the filesystem on a non-LVM disk, missing "
                "toolchain on old systems (growpart unavailable), or swap "
                "reconfiguration after expansion. This skill keeps only the "
                "LVM links of the chain (pvresize / lvextend layers) and "
                "the 'should this be handed off' verdict.",
    },
    {
        "neighbor": "ECS snapshot rollback / system-disk recovery "
                    "(write-class skill)",
        "when": "The customer needs an actual snapshot rollback, cross-disk "
                "data recovery, or a rescue-instance workflow after LVM or "
                "filesystem damage.",
    },
    {
        "neighbor": "ECS custom-image / OS-replacement "
                    "(write-class skill)",
        "when": "The request is to create, share or apply a custom image, "
                "or to replace the operating system / system disk. This "
                "skill only answers the specification question of how LVM "
                "layouts are treated during image creation.",
    },
    {
        "neighbor": "ECS disk attach and in-system identification skill",
        "when": "A data disk is simply not attached / not initialized / "
                "not visible in the OS and LVM is not involved (no "
                "partition, no volume group).",
    },
    {
        "neighbor": "Website accessibility / cross-border network skill",
        "when": "The symptom is website or network reachability, including "
                "false hits where a domain name merely contains the "
                "letters 'lvm'.",
    },
    {
        "neighbor": "System boot recovery skill",
        "when": "The instance no longer boots after partition/LVM damage; "
                "this skill classifies the damage read-only but boot "
                "repair and filesystem repair are human-only.",
    },
]

# ---------------------------------------------------------------------------
# Official help documents (from the injected help-search hits and from
# ticket dialogues; cited verbatim, never fabricated)
# ---------------------------------------------------------------------------

HELP_LINKS = {
    "extend-lv": "https://help.aliyun.com/zh/ecs/user-guide/extend-an-lv-by-using-lvm.md",
    "create-lvm": "https://help.aliyun.com/zh/ecs/user-guide/use-lvm-to-create-a-logical-volume.md",
    "raid-linux": "https://help.aliyun.com/zh/ecs/user-guide/create-a-raid-array-for-a-linux-instance.md",
    "image-spec": "https://help.aliyun.com/zh/ecs/user-guide/cloud-marketplace-mirror-specification.md",
    "resize-linux-disks": "https://help.aliyun.com/zh/ecs/user-guide/resize-linux-cloud-disks",
    "swap-config": "https://help.aliyun.com/zh/ecs/support/how-do-i-configure-the-swap-partition-of-a-linux-instance",
    "image-partition-spec": "https://help.aliyun.com/document_detail/2489671.html",
}

# ---------------------------------------------------------------------------
# Report banner (verbatim; the Agent must keep it at the top of the report)
# ---------------------------------------------------------------------------

REPORT_BANNER = "READ-ONLY SKILL -- NO CHANGES WERE MADE"
