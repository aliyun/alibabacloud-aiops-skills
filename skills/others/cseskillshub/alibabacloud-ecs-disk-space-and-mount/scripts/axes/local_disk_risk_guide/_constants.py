#!/usr/bin/env python3
"""
_constants.py -- Embedded static knowledge and limits for the
alibabacloud-ecs-local-disk-risk-guide skill.
=====================================================================
SECURITY: This skill is strictly READ-ONLY. It never runs commands inside a
customer instance and never calls a mutating API. This module holds NO
credentials of any kind; authentication is resolved exclusively by the
aliyun CLI default credential chain elsewhere.

Platform rule MUST 1.1.2 allows only executable code under scripts/, so the
whole knowledge base of this tier -- the local-disk data-risk rule table, the
instance-family to storage-type mapping, disk-classification policy,
limitations, handoff routes and the rule/FAQ corpus -- is embedded here as
Python constants. There are no data files.

EVIDENCE DISCIPLINE (Anti-hallucination, layer L1/L4):
Every rule carries an `evidence` label:
  * EXPERIENCE-PENDING : wording distilled from real support-ticket
    conversations/summaries; the official-document citation is still pending
    and MUST be relayed to customers with that label -- never as a
    guaranteed term.
  * DOC-VERIFIED       : an official help URL is cited. The URLs below were
    supplied inside support conversations; their live validity was NOT
    re-checked in this build round (see the `verification` field), so treat
    them as "cited, pending re-verification" and never invent new URLs.
  * SCOPE-BOUNDARY     : deliberately NOT answered by this skill; the entry
    names the exit instead.
An unverified numeric parameter (IOPS, throughput, retention days beyond the
labeled rule text) is refused, not estimated.
"""

# ---------------------------------------------------------------------------
# Skill identity & API surface
# ---------------------------------------------------------------------------

SKILL_NAME = "alibabacloud-ecs-local-disk-risk-guide"

# ECS OpenAPI (built-in metadata mode of the aliyun CLI): PascalCase actions.
ECS_PRODUCT = "ecs"
ECS_API_VERSION = "2014-05-26"

# STS (CLI plugin mode: lowercase-hyphenated commands, e.g.
# `aliyun sts get-caller-identity`); central region-less service.
STS_PRODUCT = "sts"
STS_API_VERSION = "2015-04-01"
STS_ENDPOINT = "sts.aliyuncs.com"

# The ONLY OpenAPI actions this skill may invoke. Any action outside this
# whitelist is prohibited by SKILL.md Absolute Rule 3 (read-only).
READ_ONLY_WHITELIST = {
    "ecs": (
        "DescribeInstances",
        "DescribeDisks",
        "DescribeSnapshots",
        "DescribeInstanceStatus",
    ),
    "sts": ("GetCallerIdentity",),
}

# ---------------------------------------------------------------------------
# Runtime limits
# ---------------------------------------------------------------------------

DEFAULT_TIMEOUT = 60   # per CLI invocation, seconds (MUST 7.6.1)
MAX_RESULTS = 100      # ECS page size cap used with NextToken pagination
MAX_PAGES = 20         # pagination guardrail per query loop

# ---------------------------------------------------------------------------
# Input identifier shapes (never guess identifiers)
# ---------------------------------------------------------------------------

REGION_ID_PATTERN = r"^[a-z]{2}-[a-z0-9-]{2,30}$"
INSTANCE_ID_PATTERN = r"^i-[a-z0-9]{4,64}$"
DISK_ID_PATTERN = r"^d-[a-z0-9]{4,64}$"

# ---------------------------------------------------------------------------
# Disk classification policy
# ---------------------------------------------------------------------------
# DescribeDisks returns a per-disk `Category`. The classification in this
# skill is
# deliberately conservative: a disk is called LOCAL only when the category
# starts with "local" or is one of the legacy local categories below;
# CLOUD only when it starts with "cloud"; anything else is UNKNOWN and the
# report degrades (STATUS: DEGRADED) asking for a console disk-type readback
# instead of guessing (SKILL.md Absolute Rule 7).

LOCAL_DISK_CATEGORY_PREFIXES = ("local",)
LOCAL_DISK_CATEGORY_EXACT = {"ephemeral", "ephemeral_ssd"}
CLOUD_DISK_CATEGORY_PREFIXES = ("cloud",)

DISK_CLASS_LOCAL = "local"
DISK_CLASS_CLOUD = "cloud"
DISK_CLASS_UNKNOWN = "unknown"

# ---------------------------------------------------------------------------
# Instance family <-> local storage type
# ---------------------------------------------------------------------------
# Exact family names below are copied from a support-agent explanation of an
# official hardware-risk notice (ticket-level evidence, EXPERIENCE-PENDING).
# Prefix matching beyond the exact names is treated as a LOW-CONFIDENCE hint
# only -- the report still relies on DescribeDisks categories for a verdict.

LOCAL_SSD_FAMILIES_EXACT = frozenset({"i1", "i2", "gn5", "ga1", "f1"})
LOCAL_HDD_FAMILIES_EXACT = frozenset({"d1", "d1ne"})
LOCAL_SSD_FAMILY_PREFIX_HINTS = ("i",)   # e.g. i2g, i3 -- hint only
LOCAL_HDD_FAMILY_PREFIX_HINTS = ("d",)   # e.g. d2c, d3 -- hint only

FAMILY_STORAGE_LABELS = {
    "local-ssd": ("Local SSD disks (families i1/i2/gn5/ga1/f1, per the "
                  "support-cited notice wording)"),
    "local-hdd": ("Local HDD disks (families d1/d1ne, per the "
                  "support-cited notice wording; d1 is the throughput-type "
                  "big-data family)"),
    "hint-local-ssd": "family name starts with i -- local-SSD-style hint, LOW CONFIDENCE",
    "hint-local-hdd": "family name starts with d -- big-data local-HDD hint, LOW CONFIDENCE",
    "none": "no local-disk family marker; cloud disks expected, still proven by DescribeDisks",
}

# Known capacity datapoint quoted from a real ticket (type wording only;
# the customer's actual question -- IOPS/throughput numbers -- has NO
# verified source and MUST be refused, see rule R12).
FAMILY_CAPACITY_EXAMPLE = {
    "ecs.d1.2xlarge": {
        "local_disk": "throughput-intensive SATA HDD local disk, 5500 GiB",
        "evidence": "EXPERIENCE-PENDING (ticket summary wording; official "
                    "spec sheet URL pending -- re-verify before quoting)",
        "iops_throughput": "REFUSED: no verified source in this skill",
    },
}

# ---------------------------------------------------------------------------
# Local-disk / special-storage data-risk rule table
# ---------------------------------------------------------------------------
# Rule IDs are cited by the report, scripts and references/local-disk-rules.md
# (which holds the readable version). Keep the two in sync.

EXPERIENCE = "EXPERIENCE-PENDING"
DOC_CITED = "DOC-VERIFIED (URL cited from support conversation; validity not re-verified this round)"
BOUNDARY = "SCOPE-BOUNDARY (routed; this skill does not answer it)"

LOCAL_DISK_RULES = [
    {
        "id": "R1",
        "topic": "snapshot",
        "statement": (
            "ECS local disks do not support snapshot creation. A local data "
            "disk cannot be backed up to the cloud the way a cloud disk "
            "can, and no snapshot exists to roll back to."
        ),
        "evidence": EXPERIENCE,
        "verification": "Distilled from support-conversation wording "
                        "(\"local disks cannot take a snapshot\", "
                        "\"local-disk instances do not support snapshot "
                        "creation\"); official limitation-clause URL pending.",
    },
    {
        "id": "R2",
        "topic": "recovery",
        "statement": (
            "Local disks are backed by the host machine's own physical "
            "drives with no cloud-disk-style data-redundancy mechanism. "
            "After a physical drive failure the data may be permanently "
            "unrecoverable, and the platform does not offer an in-product "
            "data-recovery service for local disks."
        ),
        "evidence": EXPERIENCE,
        "verification": "Ticket-level evidence (repeated support outcomes: "
                        "\"the damaged local disk cannot be recovered\"); "
                        "official reliability-statement URL pending.",
    },
    {
        "id": "R3",
        "topic": "redeploy",
        "statement": (
            "Redeploying the instance (migrating it to another host) "
            "reassigns EMPTY local disks on the destination host: every "
            "local disk is re-initialized and its data is erased. The "
            "instance ID and IP addresses do not change; the process is "
            "typically quoted at 15-20 minutes. Back up all local-disk "
            "data BEFORE any redeployment."
        ),
        "evidence": EXPERIENCE,
        "verification": "Near-verbatim from a support answer quoting the "
                        "official risk-notice template; the notice text "
                        "itself was read from the ticket, the canonical "
                        "redeploy documentation URL is pending.",
    },
    {
        "id": "R4",
        "topic": "migration",
        "statement": (
            "A local disk cannot be converted into a cloud disk in place. "
            "Replacing local-disk storage is achieved by migrating to a "
            "NEW cloud-disk instance and copying data there (rule R9)."
        ),
        "evidence": EXPERIENCE,
        "verification": "Ticket-summary wording (\"cannot be upgraded "
                        "directly to a cloud disk\"); the conversation only "
                        "verbatim confirmed the data-loss risk prompt at "
                        "purchase. Canonical URL pending.",
    },
    {
        "id": "R5",
        "topic": "expiry",
        "statement": (
            "After instance expiry the data-retention behaviour differs by "
            "disk class: cloud disks keep data for a limited recovery "
            "window (a support answer quoted 15 days) while local-disk "
            "data may be released at any time. Treat this contrast as "
            "experience-level, not a guaranteed term; renewal and discount "
            "questions belong to the commercial/expiry-lifecycle route."
        ),
        "evidence": EXPERIENCE,
        "verification": "Ticket summary only (dialogue not re-checked); "
                        "the 15-day figure lacks an injected official "
                        "citation -- NEVER present it without this label.",
    },
    {
        "id": "R6",
        "topic": "notification",
        "statement": (
            "A host hardware-exception risk notice means the instance may "
            "crash and its local-disk data may be lost at any time; the "
            "prescribed response is for the CUSTOMER to back up local-disk "
            "data and then trigger the instance redeployment in the "
            "console. This skill can interpret a notice the customer "
            "pastes, but cannot read notice text server-side."
        ),
        "evidence": EXPERIENCE,
        "verification": "Verbatim structure of the official risk notice as "
                        "reproduced in a support conversation; canonical "
                        "maintenance-notice documentation pending.",
    },
    {
        "id": "R7",
        "topic": "recovery",
        "statement": (
            "On older local-disk instances the physical-disk serial "
            "cannot always be retrieved (from inside the guest or from "
            "the support side), which limits pinpointing which physical "
            "drive failed. Localized symptoms (one partition unopenable, "
            "a hanging Disk Management snap-in) are evidence for the "
            "customer to paste back, not for this skill to probe."
        ),
        "evidence": EXPERIENCE,
        "verification": "Ticket conversation (an older instance where the "
                        "serial lookup failed); no documentation involved.",
    },
    {
        "id": "R8",
        "topic": "backup",
        "statement": (
            "Because local disks cannot be snapshotted, the backup exits "
            "are customer-executed only: (a) buy/attach a temporary "
            "pay-as-you-go cloud disk -- ideally in the same availability "
            "zone and vSwitch for intranet copy -- and copy the data "
            "there; (b) upload to OSS with a client tool such as ossutil; "
            "(c) buy a new cloud-disk instance and use it as the relay. "
            "This skill only re-verifies via read-only queries that the "
            "new cloud-disk row / snapshot row actually appeared."
        ),
        "evidence": EXPERIENCE,
        "verification": "Routes taken verbatim from support guidance in two "
                        "tickets; tool list cited via the OSS tools page "
                        "below.",
        "urls": [
            "https://help.aliyun.com/zh/oss/developer-reference/oss-tools",
            "https://help.aliyun.com/zh/ecs/user-guide/create-a-disk-1",
        ],
    },
    {
        "id": "R9",
        "topic": "migration",
        "statement": (
            "Migrating a local-disk instance to a cloud-disk instance (the "
            "only practical replacement, cf. R4): 1) snapshot the SYSTEM "
            "disk (a cloud disk) and build a custom image from it -- the "
            "image carries the system disk only, local data disks are not "
            "included; 2) create the new cloud-disk instance from the "
            "image, in the same region and availability zone, ideally "
            "inside the same vSwitch for intranet transfer; 3) create and "
            "attach new data cloud disks and copy the local-disk data (e.g. "
            "scp) -- copies over the public internet are slow and billed; "
            "4) only if the private IP must be preserved, change the new "
            "instance's private IP (an in-range, unused address) -- this "
            "requires STOPPING the instance. Total duration scales with "
            "data volume. Every step is performed by the CUSTOMER; this "
            "skill outputs the step list and later re-verifies."
        ),
        "evidence": EXPERIENCE,
        "verification": "Four-step plan reproduced from a support "
                        "conversation; the four cited help URLs below "
                        "appear in that conversation.",
        "urls": [
            "https://help.aliyun.com/document_detail/25455.html",
            "https://help.aliyun.com/zh/ecs/user-guide/create-a-custom-image-from-a-snapshot-1",
            "https://help.aliyun.com/zh/ecs/user-guide/create-a-disk-1",
            "https://help.aliyun.com/zh/ecs/user-guide/modify-a-private-ip-address#e7d205ebfa1m8",
        ],
    },
    {
        "id": "R10",
        "topic": "elastic-ephemeral",
        "statement": (
            "An elastic ephemeral disk attaches only when BOTH hold: the "
            "disk and the instance are in the SAME availability zone, and "
            "the instance family supports that disk category at all. "
            "Availability-zone consistency is cloud-side verifiable with "
            "the whitelisted queries; family supportability has no "
            "read-only API in this skill and is answered from the official "
            "docs / purchase page -- not from memory."
        ),
        "evidence": EXPERIENCE,
        "verification": "Two root causes reproduced from a ticket summary "
                        "(wrong AZ at purchase + family unsupported); "
                        "authoritative support matrix pending.",
    },
    {
        "id": "R11",
        "topic": "recovery",
        "statement": (
            "If a customer already lost local-disk data: explain the "
            "recovery rules (R2) and evidence honestly; data-recovery "
            "software services, host-side forensics, compensation and "
            "complaint handling are NOT this skill's scope -- route to a "
            "support ticket / the responsible channel."
        ),
        "evidence": EXPERIENCE,
        "verification": "Ticket outcomes (recovery requests were escalated "
                        "to the backend/complaint channel).",
    },
    {
        "id": "R12",
        "topic": "performance",
        "statement": (
            "Performance and capacity comparison: local disks generally "
            "give lower latency and higher throughput than NAS/SMB shares "
            "for IO-heavy single-instance workloads, but carry NO data "
            "redundancy; NAS is the shared-network storage layer bounded "
            "by ECS bandwidth and NAS limits; cloud disks are the "
            "redundant, snapshottable block layer. The practical rule "
            "customers were given: keep IO-sensitive program/data on "
            "local or cloud disks and share files over NAS -- and remember "
            "the redundancy asymmetry when weighing them. Exact per-family "
            "IOPS/throughput NUMBERS are refused without a verified "
            "official source."
        ),
        "evidence": EXPERIENCE,
        "verification": "Comparison wording reproduced from a support "
                        "conversation; NAS performance upper doc cited "
                        "below as conversation-supplied reference.",
        "urls": [
            "https://help.aliyun.com/document_detail/65228.html",
        ],
    },
    {
        "id": "R13",
        "topic": "billing",
        "statement": (
            "Backups made for local-disk instances touch fee categories: "
            "snapshot storage, OSS storage, OSS request fees, OSS "
            "internet-outbound traffic fees (and ECS outbound traffic "
            "when copying over the public net). This skill only NAMES "
            "these categories so the customer is not surprised; unit "
            "prices, resource-package deduction and bill attribution are "
            "OUT OF SCOPE (route to the billing skill / pricing page)."
        ),
        "evidence": BOUNDARY,
        "verification": "Fee-category list reproduced from a support "
                        "conversation; the pricing pages below are cited "
                        "for the customer's own inquiry.",
        "urls": [
            "https://help.aliyun.com/zh/ecs/snapshots-1",
            "https://www.aliyun.com/price/detail/oss",
        ],
    },
]

# Rules grouped by the symptom question the customer asked (used by
# --question routing and the report footer).
RULE_TOPICS = {
    "snapshot": ["R1", "R8"],
    "recovery": ["R2", "R7", "R11"],
    "redeploy": ["R3", "R6"],
    "notification": ["R6", "R3"],
    "migration": ["R9", "R4"],
    "expiry": ["R5"],
    "backup": ["R8", "R13"],
    "elastic-ephemeral": ["R10"],
    "performance": ["R12", "R5"],
    "billing": ["R13"],
}

RULES_BY_ID = {r["id"]: r for r in LOCAL_DISK_RULES}

# ---------------------------------------------------------------------------
# Facts this skill cannot see (every report prints these honestly)
# ---------------------------------------------------------------------------

LIMITATIONS = [
    "Guest-side state is NOT visible to this skill and is NEVER probed by "
    "it: drive letters/partitions, volume online-offline state, file-system "
    "integrity, disk serial as seen inside the OS, actual read/write "
    "behaviour. Ask the customer to check inside their OS (see "
    "references/guest-selfcheck-guide.md) and paste the readings back.",
    "Host-side maintenance / hardware-risk notifications cannot be read "
    "server-side through the whitelisted queries; only a customer-pasted "
    "notice text can be interpreted.",
    "Per-family local-disk IOPS/throughput numbers have no verified "
    "in-skill source: refused with a pointer to the official instance "
    "specification pages (no number is ever estimated).",
    "Billing amounts, resource-package deduction and refund logic are out "
    "of scope (no billing API is whitelisted) -- routed to the billing "
    "skill / pricing page.",
    "Visibility is limited to the current credential's account AND the "
    "given region: cross-account instances, or resources described only by "
    "hostname / public IP / custom machine name, cannot be verified.",
    "Whether a customer-run backup is CONTENT-complete is not checkable "
    "cloud-side: re-verification proves that the cloud disk / snapshot row "
    "exists, not that every byte copied.",
]

# ---------------------------------------------------------------------------
# Handoff routes (references/handoff-map.md holds the readable version)
# ---------------------------------------------------------------------------

HANDOFF_ROUTES = [
    {
        "when": "Cloud disk full / extend volume / partition or file-system "
                "resize / diskpart or volume online-offline repair",
        "to": "alibabacloud-ecs-disk-expand-diagnosis",
        "note": "This skill only proves the cloud-side disk facts first.",
    },
    {
        "when": "Disk initialization, re-initialization, system-disk reset",
        "to": "alibabacloud-ecs-disk-init-guide",
        "note": "Write actions -- never executed here.",
    },
    {
        "when": "Instance expiry rules, renewal, discounts",
        "to": "alibabacloud-ecs-expiry-lifecycle-guide",
        "note": "This skill keeps only the local-disk vs cloud-disk "
                "retention contrast under R5.",
    },
    {
        "when": "Bill amounts, snapshot fees, resource-package deduction, "
                "refund",
        "to": "alibabacloud-ecs-billing-attribution-diagnosis",
        "note": "Only fee CATEGORIES are named here (R13).",
    },
    {
        "when": "SSH/VNC unreachable, RDP failure, locked Windows account",
        "to": "alibabacloud-ecs-login-credential-repair",
        "note": "This skill answers only the 'data disk is local, snapshot "
                "backup impossible' sub-question.",
    },
    {
        "when": "Disk IO performance attribution, throttling, PL tuning",
        "to": "the disk-performance tier of this product line (name to be "
              "aligned with the batch catalogue)",
        "note": "Needs in-guest or metric evidence this skill never "
                "collects.",
    },
    {
        "when": "Snapshot creation strategy / rollback execution; backup "
                "product design (HBR)",
        "to": "the snapshot / backup-plan tiers of this product line",
        "note": "This skill keeps only 'is snapshotting possible on these "
                "disks' plus the manual backup exits of R8.",
    },
    {
        "when": "Actual execution of a redeployment / cross-zone instance "
                "migration",
        "to": "the instance-migration tier + console self-service",
        "note": "Change window: customer-decided, customer-executed.",
    },
    {
        "when": "Data-recovery services, compensation, complaints",
        "to": "support ticket / the responsible complaint channel",
        "note": "Rule R11.",
    },
    {
        "when": "Compliance, sensitive-data scanning, in-country data "
                "residency questions",
        "to": "the compliance / security-product channel",
        "note": "No interface and no verified documentation here; fully "
                "out of scope.",
    },
    {
        "when": "'Local disk' belongs to an RDS database instance, or the "
                "ask is EIP/SLB load balancing",
        "to": "that product's documentation and support",
        "note": "Cross-product: this skill covers ECS instance storage "
                "only.",
    },
]

# ---------------------------------------------------------------------------
# Knowledge-corpus topics for --question (rule/process answers, no API call)
# ---------------------------------------------------------------------------
# Each topic: match = trigger substrings (ascii-lowered haystack); the answer
# cites rule ids so the report keeps the evidence labels attached.

FAQ_TOPICS = [
    {
        "key": "snapshot-support",
        "match": ["snapshot", "back up the data disk", "backup the data "
                  "disk", "image from the data disk"],
        "rules": ["R1", "R8", "R13"],
        "answer": (
            "First the disk class must be proven from the cloud side "
            "(run --inspect). For a local disk the answer is: no, local "
            "disks do not support snapshots or image capture (R1), so the "
            "backup exits are the customer-executed routes of R8 "
            "(temporary pay-as-you-go cloud disk over the intranet, "
            "ossutil to OSS, or a relay cloud-disk instance), with fee "
            "categories named by R13 and amounts out of scope."
        ),
    },
    {
        "key": "redeploy-wipes-local-disks",
        "match": ["redeploy", "re-deploy", "migrate host", "host migration",
                  "move to another host"],
        "rules": ["R3", "R6"],
        "answer": (
            "Redeployment reassigns empty local disks on the destination "
            "host and erases all local-disk data (R3). Instance ID and IP "
            "stay the same; ~15-20 minutes is the support-quoted window. "
            "The sequence is always: customer backs up every local disk "
            "first (R8 routes), this skill re-verifies the backup evidence, "
            "and only then the customer triggers the redeployment in the "
            "console -- this skill never triggers it."
        ),
    },
    {
        "key": "hardware-risk-notice",
        "match": ["hardware", "physical machine", "exception risk",
                  "risk notice", "may crash", "downtime notice"],
        "rules": ["R6", "R3", "R8"],
        "answer": (
            "A 'physical machine has a hardware exception risk' notice "
            "means the instance may crash and its local-disk data may be "
            "lost at any time; migrate to a healthy host promptly (R6). "
            "The migration IS a redeployment, which re-initializes and "
            "empties every local disk (R3), so back up first via the R8 "
            "routes. Paste the full notice text to interpret its exact "
            "wording; this skill cannot read notices server-side."
        ),
    },
    {
        "key": "local-disk-failed-recovery",
        "match": ["data is lost", "disk damaged", "disk failed", "cannot "
                  "open the disk", "drive not accessible", "unrecoverable",
                  "recover my data"],
        "rules": ["R2", "R7", "R11"],
        "answer": (
            "Local disks have no data-redundancy mechanism; after a "
            "physical failure data may be permanently unrecoverable (R2). "
            "This skill proves the fleet/cloud-side facts and asks the "
            "customer for guest-side readbacks (R7) -- it never enters the "
            "instance and offers no recovery command. Recovery requests, "
            "host forensics and compensation go to a support ticket (R11). "
            "Remaining accessible local disks should be backed up "
            "immediately via R8 before any redeployment."
        ),
    },
    {
        "key": "migrate-to-cloud-disk",
        "match": ["migrate to cloud disk", "switch to cloud disk",
                  "change to cloud disk", "keep the private ip", "same "
                  "private ip", "replace local disks"],
        "rules": ["R9", "R4", "R13"],
        "answer": (
            "There is no in-place upgrade from a local disk to a cloud "
            "disk (R4). The replacement is the four-step migration of R9 "
            "(system-disk snapshot + image, new cloud-disk instance in the "
            "same AZ/vSwitch, data copy, optional stopped private-IP "
            "change). All four steps are customer-executed; duration "
            "scales with data volume; this skill supplies the list and "
            "re-verifies created resources afterwards."
        ),
    },
    {
        "key": "expiry-retention",
        "match": ["expiry", "expire", "expired", "renewal", "released",
                  "kept after", "data retention"],
        "rules": ["R5"],
        "answer": (
            "At expiry, cloud disks keep data for a limited recovery "
            "window (support quoted 15 days -- EXPERIENCE-PENDING label) "
            "while local-disk data may be released at any time (R5). "
            "Renewal pricing and discount requests are commercial and "
            "route out (see the handoff map); only the retention "
            "difference is answered here, with its label."
        ),
    },
    {
        "key": "performance-comparison",
        "match": ["iops", "throughput", "performance", "slow", "speed",
                  "read write", "vs nas", "local disk vs", "hdd", "ssd"],
        "rules": ["R12"],
        "answer": (
            "This skill gives the TYPE-level classification only: which "
            "family carries local SSD vs local HDD (see the family table) "
            "and the layering advice of R12. Exact IOPS/throughput "
            "numbers have no verified source here and are refused -- check "
            "the official instance-specification pages or run an in-guest "
            "benchmark yourself (this skill does not execute in-guest "
            "commands). IO attribution belongs to the disk-performance "
            "tier."
        ),
    },
    {
        "key": "disk-invisible-in-os",
        "match": ["cannot see the disk", "disk not visible", "does not "
                  "show", "invisible in windows", "not in disk management",
                  "diskpart", "elastic ephemeral"],
        "rules": ["R10"],
        "answer": (
            "Split the question: (1) cloud side -- run --check-disk: does "
            "the disk exist in this region, which instance is it attached "
            "to, do disk and instance share an availability zone (R10); "
            "(2) supportability -- whether the family supports an elastic "
            "ephemeral disk is answered from the official docs / purchase "
            "page, never memory; (3) guest side -- online/offline, "
            "initialization and drive letters require customer readbacks "
            "(this skill never issues diskpart/fdisk commands); repair "
            "work routes to the disk-expand/init tiers."
        ),
    },
    {
        "key": "local-means-own-pc",
        "match": ["my computer", "my laptop", "local pc", "local machine",
                  "mapped drive", "remote desktop", "not enough space",
                  "out of space", "external disk"],
        "rules": [],
        "answer": (
            "Disambiguate first: in these tickets 'local' repeatedly meant "
            "the CUSTOMER'S OWN PC (e.g. an RDP-mapped drive that filled "
            "up during a backup), or a disk in another product (RDS "
            "instance storage). If the storage in question is not an ECS "
            "instance's disk, this skill stops and routes: PC capacity -> "
            "the customer's own machine; RDS/other product storage -> that "
            "product's channel; ECS capacity cleanup -> the disk-capacity "
            "tier."
        ),
    },
    {
        "key": "redundancy-and-snapshot-misconception",
        "match": ["roll back", "rollback", "recovered from snapshot",
                  "my snapshot will restore", "snapshots protect",
                  "redundancy"],
        "rules": ["R1", "R2"],
        "answer": (
            "Correct the misconception before it costs data: snapshot and "
            "rollback protection exist only for CLOUD disks. A local disk "
            "can never be snapshotted (R1) and has no redundancy (R2) -- "
            "'the platform has backups' does not apply to local-disk "
            "instances. Verify with --inspect which disks are which class, "
            "then explain the backup exits (R8)."
        ),
    },
    {
        "key": "billing-for-backup",
        "match": ["how much will it cost", "fees", "charged", "unit price",
                  "package", "deducted", "bill"],
        "rules": ["R13"],
        "answer": (
            "Only the fee CATEGORIES are in scope here (R13): snapshot "
            "storage, OSS storage, OSS requests, OSS/ECS outbound traffic. "
            "Amounts, package deduction and bill disputes route to the "
            "billing skill and the pricing page -- this skill never "
            "quotes money."
        ),
    },
]
