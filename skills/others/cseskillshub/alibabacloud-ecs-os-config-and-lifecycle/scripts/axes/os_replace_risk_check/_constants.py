#!/usr/bin/env python3
"""
_constants.py -- Embedded constants and static knowledge for the
alibabacloud-ecs-os-replace-risk-check skill.

SECURITY: This module contains data only. It never reads, writes or prints
credentials; authentication is resolved exclusively by the aliyun CLI default
credential chain (environment or ~/.aliyun/config.json). No AccessKey material
is handled anywhere in this module.

Per platform rule MUST 1.1.2, scripts/ may only contain executable code, so
all static reference data (region sweep list, risk disclosures distilled from
real support tickets, handoff rules, guest inventory manual steps) is embedded
here as Python constants. There are NO data files in this skill.

This skill is strictly read-only: every constant below is reference data. The
guest inventory entries are commands the CUSTOMER runs in Workbench/console;
this skill never dispatches anything into the guest.

Evidence discipline: every knowledge item below carries a `source` field
(support-ticket evidence id or official help-document URL) and, where the
evidence is a single ticket or an unwritten practice, a `confidence` marker.
Nothing here may be presented to a customer as an official rule without the
accompanying source.
"""

# ---------------------------------------------------------------------------
# Skill / API metadata
# ---------------------------------------------------------------------------

SKILL_NAME = "alibabacloud-ecs-os-replace-risk-check"

SERVICE_ECS = "ecs"
SERVICE_STS = "sts"

# Central STS endpoint (region-less identity service).
STS_ENDPOINT = "sts.aliyuncs.com"

# Informational API versions (the aliyun CLI carries its own metadata).
API_VERSIONS = {
    "ecs": "2014-05-26",
    "sts": "2015-04-01",
}

# ---------------------------------------------------------------------------
# Timeouts / limits (MUST 7.6.1: every subprocess call receives a timeout)
# ---------------------------------------------------------------------------

DEFAULT_TIMEOUT = 60            # seconds, per CLI invocation
MAX_PAGES = 10                  # pagination guardrail
IMAGES_PAGE_SIZE = 100          # DescribeImages page size cap
LIST_IMAGES_MAX_ROWS = 40       # display cap for the image listing mode
SNAPSHOTS_PAGE_SIZE = 100       # DescribeSnapshots page size cap

# A system-disk snapshot older than this is reported as "stale" so the customer
# takes a fresh one before the replacement (backup-first policy).
SNAPSHOT_MAX_AGE_DAYS = 7

# ---------------------------------------------------------------------------
# Region sweep list (used ONLY when the user did not supply a region id)
# ---------------------------------------------------------------------------
# Well-known public Alibaba Cloud region ids. The sweep stops at the first
# region whose DescribeInstances call returns the instance. If the instance is
# not found in any swept region, the script fails with a NEXT_ACTION asking
# for the exact region id -- it never guesses.

COMMON_REGIONS = [
    "cn-hangzhou", "cn-shanghai", "cn-beijing", "cn-shenzhen", "cn-qingdao",
    "cn-zhangjiakou", "cn-huhehaote", "cn-wulanchabu", "cn-guangzhou",
    "cn-heyuan", "cn-chengdu", "cn-nanjing", "cn-fuzhou", "cn-hongkong",
    "ap-southeast-1", "ap-southeast-2", "ap-southeast-3", "ap-southeast-5",
    "ap-southeast-6", "ap-southeast-7", "ap-northeast-1", "ap-northeast-2",
    "ap-south-1", "us-east-1", "us-west-1", "eu-central-1", "eu-west-1",
    "me-east-1", "me-central-1",
]

# ---------------------------------------------------------------------------
# Input validation patterns (regex + range validation per security rules)
# ---------------------------------------------------------------------------

INSTANCE_ID_PATTERN = r"^i-[a-z0-9]{6,30}$"
IMAGE_ID_PATTERN = r"^m-[a-z0-9]{6,60}$"
REGION_ID_PATTERN = r"^[a-z]{2}-[a-z0-9-]{2,30}$"

# ---------------------------------------------------------------------------
# OS-replacement domain knowledge (evidence-tagged)
# ---------------------------------------------------------------------------

# Minimum instance memory (MiB) for Windows Server images WITH a graphical
# desktop. Below it the console hides those images from the replacement
# image list, which customers misread as "the platform does not have this
# system". Source: support-ticket evidence 0003ES3HD7 (support agent:
# "at least 2G memory is needed to see the graphical-desktop Windows
# Server 2022 edition"). Confidence: medium (single-ticket evidence).
WINDOWS_GUI_MIN_MEMORY_MIB = 2048

# Image-name hint for graphical-desktop Windows Server editions (same
# ticket): the graphical Datacenter edition name does not contain the
# words "Version" or "Container". Confidence: medium (single ticket).
WINDOWS_GUI_NAME_HINT = (
    "Graphical-desktop Windows Server editions are named like "
    "'Windows Server 2022 Datacenter 64-bit'; names containing "
    "'Version' or 'Container' are Core / container editions without a "
    "graphical desktop."
)

# Fixed factual disclosures that must accompany every replacement plan.
# (title, detail, source)
RISK_DISCLOSURES = [
    (
        "System disk is wiped (irreversible)",
        "Replacing the operating system replaces the system disk: ALL data "
        "on the system disk is permanently lost and the action cannot be "
        "undone. Back up first (snapshot-first policy below).",
        "Official doc: replace-the-operating-system-of-an-instance; "
        "ticket evidence 000G2RJ03G / 000D0RF7CS",
    ),
    (
        "Snapshot-first policy",
        "Before any replacement guidance is acted on, verify a recent "
        "snapshot of the system disk exists. This skill reads the current "
        "system-disk snapshots and reports the newest one (console > "
        "Snapshots); it never creates one. If none is recent, the customer "
        "creates one in the console first. Snapshots are billed separately "
        "while they exist.",
        "ticket evidence 0003ES3HD7 / 00047S4GXN / 000G2RJ03G / 000D0RF7CS; "
        "snapshot billing doc 56159",
    ),
    (
        "Public IP does not change",
        "Replacing the operating system does NOT change the instance's "
        "public IP address; an ICP filing bound to that IP can keep being "
        "used. Changing the public IP is a separate, irreversible EIP "
        "conversion with financial risk -- out of this skill's scope.",
        "ticket evidence 00047S4GXN (support statement); "
        "cross-check with the official replace-OS doc before quoting",
    ),
    (
        "Data disks",
        "If the instance has data disks, take a fresh snapshot of them too "
        "before the replacement. The exact retention semantics of data "
        "disks across a system-disk replacement must be confirmed against "
        "the official doc quoted in the report -- do not assert them from "
        "memory.",
        "ticket evidence 00047S4GXN; official-doc confirmation pending "
        "(low confidence, flagged)",
    ),
    (
        "Applications must be redeployed",
        "A snapshot protects data, not a running environment: websites, "
        "runtimes and services on the system disk must be reinstalled and "
        "redeployed after the replacement.",
        "ticket evidence 000D0RF7CS",
    ),
    (
        "The instance must be stopped first",
        "The replacement requires the instance to be in the Stopped state. "
        "Stopping is a MANUAL customer action -- this skill never stops, "
        "starts or reboots instances. Save open work before stopping.",
        "ticket evidence 000GJRSGS0; official replace-OS doc",
    ),
    (
        "Commercial impact",
        "Promotional / campaign pricing may not survive a configuration "
        "change or replacement-related renewal; refunds, price appeals and "
        "unsubscriptions are commercial processes handled by humans. This "
        "skill only discloses the risk and hands off.",
        "ticket evidence 0003ES3HD7 / 0004PS7WH6 / 00085RSFWE",
    ),
    (
        "This skill never performs the replacement",
        "The replacement itself (the ReplaceSystemDisk operation, whether "
        "from the console or the OpenAPI portal) is ALWAYS executed by the "
        "customer. This skill outputs the checklist, the parameter values "
        "to use and the risk disclosures -- it never triggers the wipe.",
        "skill design rule (destructive operations are manual-only)",
    ),
]

# Console navigation for the replacement entry. "Entry not found" is most
# often a region-selector mismatch (ticket evidence 000DGRNRU9).
CONSOLE_REPLACE_ENTRY_STEPS = [
    "Log in to the ECS console and open Instances & Images > Instances.",
    "Switch the region selector at the top to the instance's REAL region "
    "(the script reports it) -- a wrong region makes both the instance and "
    "the Replace Operating System entry disappear.",
    "Locate the instance, then open More (or All Operations) in its Actions "
    "column and choose Replace Operating System (also worded Change OS / "
    "Replace System Disk in some console versions).",
    "Follow the console wizard: it will require the instance to be stopped "
    "and will show the selectable images for THIS instance's region and "
    "specification.",
]

# Manual snapshot steps the report hands to the customer when the read-only
# snapshot check finds no recent system-disk snapshot (the skill never creates
# one). Console wording only; no API call performs these.
CONSOLE_SNAPSHOT_STEPS = [
    "In the ECS console, switch the region selector to the instance's real "
    "region (the script reports it).",
    "Open Instances & Images > Instances, find the instance, then open "
    "Storage & Snapshots > Snapshots in its More menu (or open "
    "Storage > Snapshots and filter by the system disk id the script "
    "reports).",
    "Create a snapshot for the SYSTEM disk, note the billing note (snapshots "
    "are billed separately while they exist), and wait until its progress "
    "reaches 100% / status accomplished.",
    "Only then continue with the replacement steps below.",
]

# Post-replacement first-screen check chain (ticket evidence 00069S1P7Y,
# 0008MRSYSY, 000ACRLDA2): where "cannot connect after reinstall" problems
# are actually layered.
POST_REPLACEMENT_FIRST_CHECKS = [
    "Instance status: the console may lag right after a replacement "
    "('instance that cannot be operated'); re-run this script for the "
    "authoritative API status instead of trusting a cached page.",
    "Public IP / bandwidth: confirm the public IP is still bound and the "
    "account is not in arrears (arrears throttles pay-as-you-go bandwidth "
    "-- billing-side, human channel).",
    "Security group inbound rules: check SSH port 22 (Linux) / RDP port "
    "3389 (Windows) are open to the customer's client IP in the bound "
    "security groups (the script lists the bound group ids).",
    "Inside the guest (MANUAL only -- this skill has no guest command "
    "channel): OS firewall state and whether the sshd / Remote Desktop "
    "service is running.",
    "If the instance stays in an intermediate state (Starting/Stopping) "
    "for a long time, hand off to alibabacloud-ecs-instance-state-diagnosis.",
]

# Handoff rules: symptom pattern -> destination (skill or human channel).
# Named skills come from the confirmed requirements document; everything
# else is an explicit human-channel handoff.
HANDOFF_RULES = [
    ("Disk expansion not effective / partition or volume not extended",
     "alibabacloud-ecs-disk-expand-diagnosis"),
    ("Instance will not start, is stuck in an intermediate state, or will "
     "not boot after a snapshot rollback",
     "alibabacloud-ecs-instance-state-diagnosis"),
    ("Slow disk IO / instance hung on resources",
     "alibabacloud-ecs-disk-io-diagnosis"),
    ("Copying or replicating an image to another region as such (disaster "
     "recovery), not as a step of an OS replacement",
     "alibabacloud-ecs-disaster-recovery-image"),
    ("Cannot connect after the replacement (security group / firewall / "
     "remote desktop service)",
     "connectivity diagnosis skill or human support channel"),
    ("SMS verification code never arrives / phone re-binding",
     "account security human channel (not an ECS problem); alternative: "
     "the customer can call the replacement from the OpenAPI portal "
     "(api.aliyun.com) themselves"),
    ("Arrears, refunds, price appeals, unsubscription, EIP conversion "
     "(IP change)",
     "billing / commercial human channel"),
    ("Intrusion or mining cleanup, security hardening",
     "security incident human channel"),
    ("Other Alibaba Cloud products (cloud desktop, lightweight application "
     "server)",
     "the respective product's support channel -- out of ECS scope"),
]

# Mis-trigger defense: "reinstalled the OS but <symptom> persists" without a
# replacement intent is NOT this skill's axis (5 of 20 evidence tickets were
# of this shape: 0001FRYFZN / 0008MRSYSY / 000BSRFL9W / 000ACRLDA2 /
# 000B9R98AC).
MIS_TRIGGER_NOTE = (
    "If the customer says a reinstall 'did not fix' a latency, connectivity "
    "or performance symptom, the root cause is usually outside the "
    "replacement itself (security group, arrears, local network, disk IO). "
    "Route by symptom via the handoff table instead of re-running "
    "replacement checks."
)

# Operations that are NEVER automated by this skill -- there is no confirmation
# that unlocks them, because this skill performs no write at all. Manual
# guidance only.
NEVER_AUTOMATED_ACTIONS = [
    "ReplaceSystemDisk (the OS replacement itself -- destructive, wipes the "
    "system disk)",
    "StopInstance / StartInstance / RebootInstance (instance power state)",
    "Snapshot creation of any kind (the customer creates it in the console; "
    "this skill only reads the existing snapshots)",
    "DeleteSnapshot / snapshot deletion of any kind",
    "Running any command inside the guest (no command channel; the customer "
    "runs the inventory in Workbench/console and pastes the output)",
    "ResetDisk, disk formatting, file deletion or any wiping operation",
    "Refunds, price appeals, unsubscription, IP (EIP) conversion and any "
    "other commercial or financially irreversible action",
]

# ---------------------------------------------------------------------------
# Guest inventory manual steps (read-only commands the CUSTOMER runs)
# ---------------------------------------------------------------------------
# This skill has no command channel into the guest and would not use one: it
# cannot see what is actually inside the system disk. It hands the customer the
# read-only commands below to run in Workbench / the console terminal and asks
# for the pasted output (requirements doc section 6.1).

GUEST_MANUAL_COMMANDS = {
    "linux": [
        ("df -h", "mounted filesystems and usage"),
        ("findmnt", "which data disks are mounted where"),
        ("ls -lh <path>", "contents of a directory to be backed up"),
        ("du -sh <path>", "size of a candidate backup directory"),
        ("stat <path>", "metadata of a specific path"),
    ],
    "windows": [
        ("Get-Volume", "volumes and free space"),
        ("Get-PSDrive", "drives and usage"),
        ("Get-ChildItem <path>", "contents of a directory to be backed up"),
    ],
}

GUEST_INVENTORY_PURPOSE = (
    "Inventory what must be backed up from the system disk BEFORE the "
    "replacement (mount points, disk usage, website roots, data "
    "directories). Service-level state (auto-start lists, firewalls, "
    "database services) is out of scope here -- use manual in-guest steps "
    "for those."
)

# ---------------------------------------------------------------------------
# Official help documents cited in reports (never fabricate URLs; only these)
# ---------------------------------------------------------------------------

DOC_URLS = {
    "replace_os": "https://help.aliyun.com/zh/ecs/user-guide/replace-the-operating-system-of-an-instance.md",
    "replace_os_api": "https://help.aliyun.com/zh/ecs/developer-reference/api-ecs-2014-05-26-replacesystemdisk.md",
    "os_ops_faq": "https://help.aliyun.com/zh/ecs/operating-system-operation-and-maintenance-faqs.md",
    "copy_image": "https://help.aliyun.com/zh/ecs/user-guide/copy-an-image",
    "create_snapshot": "https://help.aliyun.com/zh/ecs/user-guide/create-a-snapshot",
    "snapshot_billing": "https://help.aliyun.com/document_detail/56159.html",
    "marketplace_image_faq": "https://help.aliyun.com/zh/ecs/marketplace-image-faqs.md",
    "connect_to_instance": "https://help.aliyun.com/zh/ecs/user-guide/connect-to-instance.md",
    "create_and_use_disks": "https://help.aliyun.com/zh/ecs/user-guide/quickly-create-and-use-disks.md",
    "billing_faq_ip": "https://help.aliyun.com/zh/ecs/billing-faq#section-q8n-xvj-tob",
}

# ---------------------------------------------------------------------------
# Inline boundary self-tests (pure constants sanity; run on import)
# ---------------------------------------------------------------------------
assert SKILL_NAME == "alibabacloud-ecs-os-replace-risk-check"
assert len(COMMON_REGIONS) == len(set(COMMON_REGIONS)), "duplicate region id"
assert WINDOWS_GUI_MIN_MEMORY_MIB == 2048
assert SNAPSHOT_MAX_AGE_DAYS > 0
assert all(isinstance(d, tuple) and len(d) == 3 for d in RISK_DISCLOSURES)
assert all(isinstance(h, tuple) and len(h) == 2 for h in HANDOFF_RULES)
assert set(GUEST_MANUAL_COMMANDS) == {"linux", "windows"}
assert all(isinstance(c, tuple) and len(c) == 2 and all(c)
           for cmds in GUEST_MANUAL_COMMANDS.values() for c in cmds)
assert CONSOLE_SNAPSHOT_STEPS and all(CONSOLE_SNAPSHOT_STEPS)
