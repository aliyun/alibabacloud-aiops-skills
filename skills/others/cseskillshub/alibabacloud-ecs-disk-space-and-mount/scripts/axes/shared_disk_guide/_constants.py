#!/usr/bin/env python3
"""
_constants.py -- Embedded constants and knowledge for the ECS shared-disk guide
===============================================================================
SECURITY: This skill is strictly READ-ONLY. It never reads, writes, caches or
logs any AccessKey ID / Secret. Authentication is resolved exclusively by the
aliyun CLI default credential chain. No AK/SK handling anywhere in this module.

Per platform rule MUST 1.1.2, scripts/ may only contain executable code, so
all static reference data (API metadata, the multi-attach prerequisite
knowledge distilled from real support tickets, and the guest self-check
command templates) is embedded here as Python constants. There are NO data
files in this skill.
"""

# ---------------------------------------------------------------------------
# Skill / API metadata
# ---------------------------------------------------------------------------

SKILL_NAME = "alibabacloud-ecs-shared-disk-guide"

ECS_PRODUCT = "ecs"
ECS_API_VERSION = "2014-05-26"          # informational; the CLI carries metadata
STS_PRODUCT = "sts"
STS_API_VERSION = "2015-04-01"          # informational; the CLI carries metadata

# STS is a central (region-less) service; the CLI is given the fixed endpoint.
STS_ENDPOINT = "sts.aliyuncs.com"

# ECS endpoints are resolved by the aliyun CLI from the --region flag
# (regional form ecs.<region>.aliyuncs.com); no fixed endpoint is injected.

# ---------------------------------------------------------------------------
# Limits and timeouts
# ---------------------------------------------------------------------------

DEFAULT_TIMEOUT = 60        # per-call subprocess timeout in seconds (MUST 7.6.1)
PAGE_SIZE = 100             # PageSize for ECS paged queries
MAX_PAGES = 20              # hard guardrail on pagination loops
MAX_RESULTS = 100           # MaxResults for token-paged ECS queries

# ---------------------------------------------------------------------------
# API whitelist (read-only). Anything outside this set is prohibited for the
# scripts of this skill; the entry script refuses non-whitelisted actions.
# ---------------------------------------------------------------------------

ALLOWED_ACTIONS = frozenset({
    ("ecs", "DescribeInstances"),
    ("ecs", "DescribeDisks"),
    ("ecs", "DescribeSnapshots"),
    ("sts", "GetCallerIdentity"),
})

# ---------------------------------------------------------------------------
# Multi-attach prerequisite knowledge
# ---------------------------------------------------------------------------
# Confidence is stated per entry. Entries marked "ticket-derived" come from
# real support-ticket evidence only (no official document was available for
# them during authoring); they MUST be presented with a manual-review caveat
# and never as an official specification. Anything not listed here is
# UNKNOWN: the authoritative source is the official multi-attach document
# (see HELP_DOCS) -- never guess family capabilities from model memory.

INSTANCE_FAMILY_KNOWLEDGE = {
    "r7se": {
        "nvme": True,
        "multi_attach": True,
        "confidence": "confirmed",
        "source": ("Official multi-attach documentation plus support-ticket "
                   "evidence: storage-enhanced family with NVMe-based system "
                   "disk; multi-attach purchases succeed on this family when "
                   "the image carries the NVMe driver and the NVMe-supported "
                   "image attribute."),
    },
    "c8i": {
        "nvme": True,
        "multi_attach": True,
        "confidence": "ticket-derived",
        "source": ("Support-ticket evidence: 8th-generation Intel family that "
                   "supports multi-attach; the ticket also reports an image OS "
                   "floor for this generation (see IMAGE_OS_FLOOR_NOTES)."),
    },
    "c9i": {
        "nvme": True,
        "multi_attach": True,
        "confidence": "ticket-derived",
        "source": ("Support-ticket evidence: 9th-generation Intel family that "
                   "supports multi-attach; the same image OS floor caveat as "
                   "c8i applies (see IMAGE_OS_FLOOR_NOTES)."),
    },
    "c7": {
        "nvme": False,
        "multi_attach": False,
        "confidence": "ticket-derived",
        "source": ("Support-ticket summary evidence: the C7 family does not "
                   "support the NVMe protocol, and multi-attach depends on "
                   "NVMe, so multi-attach fails on C7 instances."),
    },
}

# Image OS floor reported when changing to newer NVMe families.
# TICKET-DERIVED ONLY: no official compatibility matrix was available during
# authoring; always present this with a manual-review caveat.
IMAGE_OS_FLOOR_NOTES = (
    "Ticket-derived constraint (no official document injected; flag for manual "
    "review): when changing configuration to 8th-generation Intel families, a "
    "Debian 10 image was rejected by the purchase page and Debian 11 or later "
    "was required, so the target family did not appear as a selectable option. "
    "Other OS families may have their own floors -- verify against the official "
    "instance-family documentation before concluding."
)

# Ordered prerequisite checklist for multi-attach / shared disks. Each item is
# evaluated by the entry script or explicitly routed to a customer self-check.
MULTI_ATTACH_PREREQUISITES = (
    {
        "id": "instance-type-nvme",
        "condition": ("The instance type must support the NVMe protocol; "
                      "multi-attach depends on NVMe-based instances."),
        "evidence": "cloud-side (DescribeInstances InstanceType + knowledge table)",
    },
    {
        "id": "image-nvme-driver",
        "condition": ("The image must have the NVMe driver installed AND its "
                      "image attribute set to NVMe-supported; otherwise the "
                      "image cannot be selected on the purchase page of an "
                      "NVMe-based instance type."),
        "evidence": ("NOT visible through this skill's read-only cloud APIs -- "
                     "customer self-check required (see references/"
                     "nvme-image-check.md)"),
    },
    {
        "id": "image-os-floor",
        "condition": ("When changing to a newer instance family, the image OS "
                      "version must satisfy that family's floor; otherwise the "
                      "target family is not shown on the configuration-change "
                      "page."),
        "evidence": "ticket-derived; present with a manual-review caveat",
    },
    {
        "id": "disk-multi-attach-attribute",
        "condition": ("The cloud disk itself must carry the multi-attach "
                      "attribute (set at creation; ticket evidence involves "
                      "ESSD PL0/PL1 data disks). Enabling the attribute is a "
                      "mutating operation and is out of scope for this skill."),
        "evidence": "cloud-side (DescribeDisks MultiAttach / Category fields)",
    },
    {
        "id": "post-attach-device-mapping",
        "condition": ("After attaching, guests of NVMe-based instances see the "
                      "disks as /dev/nvmeXn1 devices whose order is not "
                      "guaranteed; every device must be reconciled with the "
                      "cloud disk serial BEFORE any partitioning, formatting "
                      "or raw-device handover. On a shared disk, initializing "
                      "the wrong device is a data-safety incident."),
        "evidence": ("customer self-check (fdisk -l / udevadm serial) + "
                     "cloud-side DescribeDisks serials"),
    },
    {
        "id": "post-attach-initialization",
        "condition": ("An empty data disk must be partitioned and formatted "
                      "inside the guest before use; cluster file systems "
                      "(OCFS2 / ASM) for shared disks are a separate "
                      "deployment topic outside this skill."),
        "evidence": "official documentation pointers (see HELP_DOCS)",
    },
)

# ---------------------------------------------------------------------------
# Guest self-check commands (CUSTOMER-EXECUTED ONLY)
# ---------------------------------------------------------------------------
# None of these commands is on the approved low-risk read-only whitelist of
# this skill, so the skill NEVER executes them -- not even through a gated
# channel. The only sanctioned exit is: print the command, the customer runs
# it in the instance and pastes the reading back, the skill reconciles.
# Commands and expected readings are verbatim from real ticket evidence.

GUEST_SELF_CHECKS = (
    {
        "id": "kernel-nvme-config",
        "purpose": ("Verify the running kernel carries NVMe support (modules "
                    "or built-in)"),
        "command": "cat /boot/config-$(uname -r) | grep -i nvme | grep -v '^#'",
        "expected": ("Lines such as CONFIG_NVME_CORE=m, "
                     "CONFIG_BLK_DEV_NVME=m, CONFIG_NVME_MULTIPATH=y "
                     "(values observed in a real ticket; CONFIG_BLK_DEV_NVME "
                     "is the key line)"),
    },
    {
        "id": "nvme-plugin-selfcheck",
        "purpose": ("Run the official NVMe compatibility self-check plugin "
                    "inside the instance"),
        "command": ("sudo acs-plugin-manager --exec --plugin "
                    "ecs_nvme_config --params --check"),
        "expected": ("A SUCCESS summary line stating the image can run on an "
                     "nvme instance (verbatim success reading observed in a "
                     "real ticket)"),
    },
    {
        "id": "list-block-devices",
        "purpose": ("List the block devices visible in the guest; on "
                    "NVMe-based instances attached data disks appear as "
                    "/dev/nvme0n1 ... /dev/nvmeXn1"),
        "command": "fdisk -l",
        "expected": ("One disk entry per attached cloud disk with its size; "
                     "sizes are the first reconciliation hint"),
    },
    {
        "id": "device-serial",
        "purpose": ("Read the serial number of one guest block device and "
                    "match it against the cloud-side disk Serial"),
        "command": "udevadm info --query=all --name=<DEVICE> | grep ID_SERIAL",
        "expected": ("ID_SERIAL=<serial>; the value must equal the Serial "
                     "field of exactly one cloud disk from DescribeDisks"),
    },
)

# ---------------------------------------------------------------------------
# Official documentation pointers
# ---------------------------------------------------------------------------
# Collected from documentation search hits and ticket conversations during
# requirements analysis; availability was NOT re-verified online at authoring
# time. Re-verify a URL before quoting it to a customer; never fabricate URLs.

HELP_DOCS = {
    "multi_attach": (
        "https://help.aliyun.com/zh/ecs/user-guide/enable-multi-attach.md"),
    "nvme_image_adaptation": (
        "https://help.aliyun.com/zh/ecs/"
        "adapt-linux-custom-images-to-nvme-based-system-disks"),
    "cluster_filesystem_nvme": (
        "https://help.aliyun.com/zh/ecs/user-guide/"
        "deploy-a-cluster-file-system-based-on-nvme-disks.md"),
    "create_disk": (
        "https://help.aliyun.com/zh/ecs/user-guide/create-a-disk.md"),
    "reinit_data_disk": (
        "https://help.aliyun.com/zh/ecs/user-guide/"
        "re-initialize-a-data-disk.md"),
}

# ---------------------------------------------------------------------------
# Boundary / handoff knowledge (neighbouring symptom axes)
# ---------------------------------------------------------------------------

BOUNDARY_HANDOFFS = (
    {
        "symptom": "Disk space full / high usage / needs cleanup",
        "handoff": ("Out of scope: hand over to the ECS disk-capacity skill; "
                    "never run cleanup or capacity commands from this skill."),
    },
    {
        "symptom": "Disk too small / wants to resize (expand) a disk",
        "handoff": ("Out of scope: hand over to the ECS disk-expand skill; "
                    "resize is a mutating operation."),
    },
    {
        "symptom": "Wants to actually change the instance type",
        "handoff": ("Out of scope: this skill only explains why a target "
                    "family is or is not selectable; the configuration "
                    "change itself is done by the customer in the console or "
                    "through a support ticket."),
    },
    {
        "symptom": "Wants to create / import / modify a custom image",
        "handoff": ("Out of scope: mutating image operations are done by the "
                    "customer following the official NVMe image adaptation "
                    "document; this skill provides the prerequisite checks "
                    "and re-verifies afterwards."),
    },
    {
        "symptom": "Wants to deploy Oracle RAC / OCFS2 / ASM on shared disks",
        "handoff": ("Out of scope: cite the official cluster-file-system "
                    "document and hand over; this skill covers preparation "
                    "and device reconciliation only."),
    },
    {
        "symptom": "Asks how to partition / format / initialize the shared disk",
        "handoff": ("Out of scope as an executed action: provide the official "
                    "steps as manual guidance only, AFTER the serial "
                    "reconciliation confirms the correct device."),
    },
)

# Self-check: knowledge tables must stay consistent and machine-readable.
assert isinstance(INSTANCE_FAMILY_KNOWLEDGE, dict)
assert INSTANCE_FAMILY_KNOWLEDGE["r7se"]["multi_attach"] is True
assert INSTANCE_FAMILY_KNOWLEDGE["c7"]["nvme"] is False
assert all("id" in p and "condition" in p for p in MULTI_ATTACH_PREREQUISITES)
assert all("command" in g and "purpose" in g for g in GUEST_SELF_CHECKS)
assert all(v.startswith("https://help.aliyun.com/") for v in HELP_DOCS.values())
assert DEFAULT_TIMEOUT > 0 and PAGE_SIZE > 0 and MAX_PAGES > 0
