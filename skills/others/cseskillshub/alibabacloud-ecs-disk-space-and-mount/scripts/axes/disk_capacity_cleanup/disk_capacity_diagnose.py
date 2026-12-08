#!/usr/bin/env python3
"""Read-only ECS disk capacity and inode diagnosis entry point.

Collects cloud-side evidence with the aliyun CLI (DescribeDisks,
DescribeInstances, GetCallerIdentity), routes it through the embedded decision
tree, and prints an evidence-based report with manual guidance only. The skill
never resizes, deletes, attaches or otherwise mutates a cloud resource, and it
never runs commands inside the guest on the customer's behalf.

Usage examples
    python3 scripts/disk_capacity_diagnose.py --region-id cn-hangzhou \
        --instance-id i-bp1xxxxxxxxxxxxxxxxx --error-string "No space left on device"
    python3 scripts/disk_capacity_diagnose.py --region-id cn-beijing --disk-id d-example0000000000
    python3 scripts/disk_capacity_diagnose.py --region-id cn-shanghai --scope region --output json
"""

import argparse
import json
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

from _cli import (
    CliError,
    build_user_agent,
    mask_credentials,
    new_session_id,
    paginate,
    run_cli,
)
from _constants import (
    ACTION_DESCRIBE_DISKS,
    ACTION_DESCRIBE_INSTANCES,
    CATEGORY_MAX_SIZE_GIB,
    CATEGORY_PROFILE,
    CONSOLE_ENTRIES,
    CODE_IMPLICIT_DENY,
    CODE_MISSING_PARAMETER,
    CODE_NO_PERMISSION,
    ECS_API_VERSION,
    FS_FACTS,
    LARGE_DISK_GIB,
    MEDIUM_SYSTEM_DISK_GIB,
    PAGE_SIZE,
    PRODUCT_ECS,
    READ_ONLY_API_WHITELIST,
    ROOT_CAUSE_TAXONOMY,
    SKILL_NAME,
    SMALL_SYSTEM_DISK_GIB,
    STATUS_DEGRADED,
    STATUS_FAIL,
    STATUS_OK,
)
from sts_token import (
    fetch_caller_identity,
    identity_guidance_lines,
    uid_traceability_label,
)

EXIT_BY_STATUS = {STATUS_OK: 0, STATUS_DEGRADED: 1, STATUS_FAIL: 2}

# The quotable error string of this tier, surfaced verbatim in the triage text.
ERROR_STRING_NO_SPACE = "No space left on device"
ERROR_STRING_NO_SPACE_LOWER = ERROR_STRING_NO_SPACE.lower()
INODE_EVIDENCE_MARKERS = ("cannot create", "no space left", "disk full", "no inodes")


# --------------------------------------------------------------------------- #
# Argument handling
# --------------------------------------------------------------------------- #
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="disk_capacity_diagnose.py",
        description=(
            "Read-only diagnosis for ECS disk capacity and inode exhaustion. "
            "Gathers cloud-side evidence and prints manual guidance; it never "
            "changes any resource."
        ),
    )
    parser.add_argument(
        "--region-id",
        dest="region_id",
        default=None,
        help="Alibaba Cloud region id of the affected instance or disk, e.g. cn-hangzhou (required).",
    )
    parser.add_argument(
        "--instance-id",
        dest="instance_id",
        default=None,
        help="ECS instance id whose attached disks should be inspected, e.g. i-bp1xxxxxxxxxxxxxxxxx....",
    )
    parser.add_argument(
        "--disk-id",
        dest="disk_id",
        default=None,
        help="Single cloud disk id to inspect, e.g. d-example0000000000....",
    )
    parser.add_argument(
        "--scope",
        dest="scope",
        choices=("auto", "instance", "disk", "region"),
        default="auto",
        help="Evidence scope. auto derives it from --instance-id / --disk-id.",
    )
    parser.add_argument(
        "--error-string",
        dest="error_string",
        default=None,
        help="Verbatim error or command output from the customer, e.g. 'No space left on device'.",
    )
    parser.add_argument(
        "--symptom",
        dest="symptom",
        choices=("capacity", "inode", "unknown"),
        default="unknown",
        help="Customer-visible symptom: capacity = writes fail with blocks exhausted, "
        "inode = too many small files / file count limit.",
    )
    parser.add_argument(
        "--max-pages",
        dest="max_pages",
        type=int,
        default=10,
        help="Ceiling on paging requests per list action (default 10).",
    )
    parser.add_argument(
        "--timeout",
        dest="timeout",
        type=int,
        default=30,
        help="Per-call CLI timeout in seconds (default 30).",
    )
    parser.add_argument(
        "--output",
        dest="output",
        choices=("text", "json"),
        default="text",
        help="Report rendering (default text).",
    )
    parser.add_argument(
        "--check-auth-only",
        dest="check_auth_only",
        action="store_true",
        help="Only verify the caller identity and exit.",
    )
    parser.add_argument("--verbose", dest="verbose", action="store_true", help="Show extra detail.")
    return parser


def resolve_scope(args: argparse.Namespace) -> str:
    if args.scope != "auto":
        return args.scope
    if args.instance_id:
        return "instance"
    if args.disk_id:
        return "disk"
    return "region"


def validate(args: argparse.Namespace) -> List[str]:
    problems: List[str] = []
    if not args.check_auth_only and not args.region_id:
        problems.append(
            "--region-id is required; disk and instance resources are regional, so the "
            "region cannot be inferred safely."
        )
    if args.max_pages < 1:
        problems.append("--max-pages must be >= 1.")
    if args.timeout < 1:
        problems.append("--timeout must be >= 1 second.")
    return problems


# --------------------------------------------------------------------------- #
# Evidence collection
# --------------------------------------------------------------------------- #
def collect_disks(
    args: argparse.Namespace,
    session_id: str,
    warnings: List[str],
    errors: List[Dict[str, str]],
) -> Tuple[List[Dict[str, Any]], str]:
    """Return (disk records, paging_state) for the resolved scope."""
    base: Dict[str, Any] = {"RegionId": args.region_id}
    if args.instance_id:
        base["InstanceId"] = args.instance_id
    elif args.disk_id:
        base["DiskIds"] = json.dumps([args.disk_id], separators=(",", ":"))

    try:
        items, state = paginate(
            PRODUCT_ECS,
            ACTION_DESCRIBE_DISKS,
            base,
            "Disk",
            session_id=session_id,
            page_size=PAGE_SIZE,
            max_pages=args.max_pages,
            warnings=warnings,
            nested_keys=("Disks", "Disk"),
            timeout=args.timeout,
        )
    except CliError as exc:
        errors.append({"action": ACTION_DESCRIBE_DISKS, "detail": str(exc)})
        return [], "failed"
    return items, state


def collect_instances(
    args: argparse.Namespace,
    disks: List[Dict[str, Any]],
    session_id: str,
    warnings: List[str],
    errors: List[Dict[str, str]],
) -> Tuple[Dict[str, Dict[str, Any]], str]:
    """Return ({instance_id: record}, state) for the instances behind the disks."""
    wanted: List[str] = []
    if args.instance_id:
        wanted.append(args.instance_id)
    for disk in disks:
        attached = disk.get("InstanceId")
        if attached and attached not in wanted:
            wanted.append(str(attached))
    if not wanted:
        return {}, "skipped"

    collected: Dict[str, Dict[str, Any]] = {}
    state = "ok"
    for start in range(0, len(wanted), 10):
        batch = wanted[start : start + 10]
        try:
            payload = run_cli(
                PRODUCT_ECS,
                ACTION_DESCRIBE_INSTANCES,
                params={
                    "RegionId": args.region_id,
                    "InstanceIds": json.dumps(batch, separators=(",", ":")),
                    "PageSize": 100,
                    "PageNumber": 1,
                },
                session_id=session_id,
                timeout=args.timeout,
                warnings=warnings,
            )
        except CliError as exc:
            errors.append({"action": ACTION_DESCRIBE_INSTANCES, "detail": str(exc)})
            state = "failed"
            continue
        for record in payload.get("Instances", {}).get("Instance", []) or []:
            if isinstance(record, dict) and record.get("InstanceId"):
                collected[str(record["InstanceId"])] = record
    if collected and len(collected) < len(wanted):
        warnings.append(
            "{0} of {1} referenced instance ids were returned; the rest are reported as "
            "not returned rather than assumed.".format(len(collected), len(wanted))
        )
        state = "partial" if state == "ok" else state
    return collected, state


# --------------------------------------------------------------------------- #
# Field readers that never invent values
# --------------------------------------------------------------------------- #
def field(record: Dict[str, Any], key: str) -> Any:
    return (record or {}).get(key)


def field_text(record: Dict[str, Any], key: str) -> str:
    value = field(record, key)
    if value in (None, ""):
        return "not returned"
    return str(value)


def field_int(record: Dict[str, Any], key: str) -> Optional[int]:
    value = field(record, key)
    if value in (None, ""):
        return None
    try:
        return int(float(str(value)))
    except (TypeError, ValueError):
        return None


def field_bool(record: Dict[str, Any], key: str) -> Optional[bool]:
    value = field(record, key)
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in ("true", "1", "yes"):
        return True
    if text in ("false", "0", "no"):
        return False
    return None


# --------------------------------------------------------------------------- #
# Decision tree
# --------------------------------------------------------------------------- #
def evaluate(args: argparse.Namespace, disks: List[Dict[str, Any]],
             instances: Dict[str, Dict[str, Any]]) -> List[Dict[str, str]]:
    """Derive findings strictly from returned fields plus the customer error string."""
    findings: List[Dict[str, str]] = []
    error_hint = (args.error_string or "").strip().lower()
    matches_no_space = ERROR_STRING_NO_SPACE_LOWER in error_hint if error_hint else False

    if matches_no_space:
        findings.append(
            {
                "id": "T1",
                "rc": "RC1/RC2",
                "level": "high",
                "text": "The reported error string '{0}' is confirmed verbatim from the "
                        "customer input; blocks exhaustion and inode exhaustion produce the "
                        "same string, so df -h and df -i evidence separates them before any "
                        "cleanup is chosen.".format(ERROR_STRING_NO_SPACE),
            }
        )
    elif error_hint and any(marker in error_hint for marker in INODE_EVIDENCE_MARKERS):
        findings.append(
            {
                "id": "T2",
                "rc": "RC8",
                "level": "info",
                "text": "The supplied error string does not contain '{0}', so this run stays "
                        "in capacity-and-inode scope but treats the reported symptom as "
                        "unconfirmed.".format(ERROR_STRING_NO_SPACE),
            }
        )
    elif error_hint:
        findings.append(
            {
                "id": "T3",
                "rc": "RC8",
                "level": "info",
                "text": "The supplied error string does not match a recognised capacity or "
                        "inode pattern, so no triage branch is asserted from it; the cloud-side "
                        "evidence below stands on its own.",
            }
        )

    if not disks:
        findings.append(
            {
                "id": "N1",
                "rc": "RC8",
                "level": "warn",
                "text": "No cloud disk records were returned for this scope, so no capacity "
                        "conclusion can be drawn from cloud-side evidence; the region, "
                        "instance id and disk id must be re-confirmed with the customer.",
            }
        )
        return findings

    for disk in disks:
        disk_id = field_text(disk, "DiskId")
        disk_type = field_text(disk, "Type")
        category = field_text(disk, "Category")
        status = field_text(disk, "Status")
        size = field_int(disk, "Size")

        if disk_type.lower() == "system" and size is not None:
            if size <= SMALL_SYSTEM_DISK_GIB:
                findings.append(
                    {
                        "id": "D-SMALL",
                        "rc": "RC6",
                        "level": "high",
                        "text": "System disk {0} is {1} GiB, at or below the {2} GiB headroom "
                                "threshold: logs, journals and package caches typically consume "
                                "this much on their own.".format(disk_id, size, SMALL_SYSTEM_DISK_GIB),
                    }
                )
            elif size <= MEDIUM_SYSTEM_DISK_GIB:
                findings.append(
                    {
                        "id": "D-MEDIUM",
                        "rc": "RC6",
                        "level": "info",
                        "text": "System disk {0} is {1} GiB; usable after the {2} GiB band, so "
                                "growth planning belongs in the same conversation as cleanup.".format(
                                    disk_id, size, MEDIUM_SYSTEM_DISK_GIB
                                ),
                    }
                )

        if size is not None and size >= LARGE_DISK_GIB:
            findings.append(
                {
                    "id": "D-INODE",
                    "rc": "RC2",
                    "level": "info",
                    "text": "Disk {0} is {1} GiB. {2} Growing a volume of this size does not "
                            "raise the inode count of an existing ext4 file system.".format(
                                disk_id, size, FS_FACTS["ext4_inode_ratio"]
                            ),
                }
            )

        profile = CATEGORY_PROFILE.get(category.lower())
        if profile:
            findings.append(
                {
                    "id": "D-CAT",
                    "rc": "RC6",
                    "level": "info",
                    "text": "Disk {0} category is {1}: {2}".format(disk_id, category, profile),
                }
            )
        elif category != "not returned":
            findings.append(
                {
                    "id": "D-CAT-UNKNOWN",
                    "rc": "RC6",
                    "level": "warn",
                    "text": "Disk {0} returned category {1}, which is not in the embedded "
                            "category table; treated as unknown rather than mapped to a "
                            "known behaviour.".format(disk_id, category),
                }
            )

        ceiling = CATEGORY_MAX_SIZE_GIB.get(category.lower())
        if size is not None and ceiling:
            if size >= ceiling:
                findings.append(
                    {
                        "id": "D-CEILING",
                        "rc": "RC6",
                        "level": "high",
                        "text": "Disk {0} is already at the {1} GiB ceiling documented for "
                                "category {2}; extra capacity requires a different category "
                                "or a new volume, both write operations for the console.".format(
                                    disk_id, ceiling, category
                                ),
                    }
                )
            else:
                findings.append(
                    {
                        "id": "D-HEADROOM",
                        "rc": "RC6",
                        "level": "info",
                        "text": "Disk {0} can still grow within its category: {1} GiB reported "
                                "against a {2} GiB documented ceiling for {3}.".format(
                                    disk_id, size, ceiling, category
                                ),
                    }
                )

        status_flag = field_bool(disk, "EnableAutoSnapshot")
        policy_id = field_text(disk, "AutoSnapshotPolicyId")
        if status_flag is True or policy_id != "not returned":
            findings.append(
                {
                    "id": "D-SNAP",
                    "rc": "RC7",
                    "level": "info",
                    "text": "Disk {0} reports EnableAutoSnapshot={1} and AutoSnapshotPolicyId={2}. "
                            "{3} Snapshot retention review is a cost action, not a way to free "
                            "blocks on the mounted volume.".format(
                                disk_id,
                                "true" if status_flag else field_text(disk, "EnableAutoSnapshot"),
                                policy_id,
                                FS_FACTS["snapshot_location"],
                            ),
                }
            )

        if status.lower() not in ("in_use", "not returned"):
            findings.append(
                {
                    "id": "D-STATUS",
                    "rc": "RC8",
                    "level": "warn",
                    "text": "Disk {0} has cloud status {1}, so it is not currently serving "
                            "writes from an attached running instance; a capacity symptom "
                            "inside the guest must be attributed to a different volume.".format(
                                disk_id, status
                            ),
                }
            )

        multi_attach = field_text(disk, "MultiAttach")
        if multi_attach.lower() == "enabled":
            findings.append(
                {
                    "id": "D-MULTI",
                    "rc": "RC1",
                    "level": "high",
                    "text": "Disk {0} is MultiAttach enabled: more than one instance can write "
                            "to it, so cleanup requires a cluster-aware file system and a "
                            "single operator acting at a time.".format(disk_id),
                }
            )

        portable = field_bool(disk, "Portable")
        delete_with_instance = field_bool(disk, "DeleteWithInstance")
        if portable is False or delete_with_instance is True:
            findings.append(
                {
                    "id": "D-DWI",
                    "rc": "RC6",
                    "level": "warn",
                    "text": "Disk {0} reports Portable={1} and DeleteWithInstance={2}; freeing "
                            "space by detaching or replacing it is not an option here, so "
                            "in-guest cleanup or an approved resize is the only path.".format(
                                disk_id,
                                "false" if portable is False else field_text(disk, "Portable"),
                                "true" if delete_with_instance else field_text(disk, "DeleteWithInstance"),
                            ),
                }
            )

        source_disk = field_text(disk, "SourceDiskId")
        if source_disk != "not returned":
            findings.append(
                {
                    "id": "D-SOURCE",
                    "rc": "RC1",
                    "level": "info",
                    "text": "Disk {0} was created from source disk {1}, so it inherits that "
                            "content footprint; a clone chain that keeps growing usually needs "
                            "a data-lifecycle review rather than one-off deletion.".format(
                                disk_id, source_disk
                            ),
                }
            )

        charge_type = field_text(disk, "DiskChargeType")
        if charge_type != "not returned":
            findings.append(
                {
                    "id": "D-CHARGE",
                    "rc": "RC6",
                    "level": "info",
                    "text": "Disk {0} billing class is {1}; the approved resize path in the "
                            "console differs by billing class and stays a manual decision.".format(
                                disk_id, charge_type
                            ),
                }
            )

    for instance_id, record in sorted(instances.items()):
        instance_status = field_text(record, "Status")
        if instance_status.lower() not in ("running", "not returned"):
            findings.append(
                {
                    "id": "I-STATUS",
                    "rc": "RC8",
                    "level": "warn",
                    "text": "Instance {0} cloud status is {1}; in-guest file evidence cannot be "
                            "collected while it is not running.".format(instance_id, instance_status),
                }
            )
        os_name = field_text(record, "OsName")
        os_type = field_text(record, "OSType")
        if os_name == "not returned" and os_type == "not returned":
            findings.append(
                {
                    "id": "I-OS",
                    "rc": "RC2",
                    "level": "warn",
                    "text": "Instance {0} returned no OsName or OSType, so the file-system "
                            "branch of the guidance must be confirmed in-guest before any "
                            "inode statement is made.".format(instance_id),
                }
            )
        elif os_type not in ("not returned", "linux"):
            findings.append(
                {
                    "id": "I-OS-WINDOWS",
                    "rc": "RC8",
                    "level": "info",
                    "text": "Instance {0} reports OSType={1} (OsName={2}); the Linux df -i and "
                            "inode branch does not apply, capacity guidance switches to the "
                            "Windows volume path.".format(instance_id, os_type, os_name),
                }
            )
    return findings


# --------------------------------------------------------------------------- #
# Manual guidance
# --------------------------------------------------------------------------- #
def guidance_lines(args: argparse.Namespace, findings: List[Dict[str, str]]) -> List[str]:
    """Operator-executed evidence steps and the manual console paths."""
    lines: List[str] = []
    lines.append(
        "Step 1 - read-only evidence inside the guest, run by the operator, never by this "
        "skill: `df -h`, `df -i`, `findmnt -o TARGET,SOURCE,FSTYPE,AVAIL`, "
        "`du -xh --max-depth=1 <mounted-path>`, `lsof +L1`."
    )
    lines.append(
        "Step 2 - branch on that evidence: if df -h shows 100% but du -x of the same volume is "
        "far smaller, the space is held by a deleted-but-open file (RC3), which is cleared by "
        "restarting the holding process, not by deleting more files."
    )
    lines.append(
        "Step 3 - if df -i shows IUse 100% while df -h still has free blocks, this is inode "
        "exhaustion (RC2): {0} Removing many small files restores the file count, while raising "
        "the inode limit means re-creating the file system, which is a destructive write "
        "operation the operator performs with a verified backup.".format(FS_FACTS["ext4_inode_ratio"])
    )
    lines.append(
        "Step 4 - if only the application account is blocked, check the file-system reserve "
        "(RC4): {0}".format(FS_FACTS["reserved_blocks"])
    )
    lines.append(
        "Step 5 - when one directory dominates (RC5), hand the operator the growth path to "
        "review: service logs and rotation, journald and audit retention, container overlay or "
        "image cache, temporary and upload directories, core dumps. Selection and deletion "
        "remain a human decision with an approved rollback."
    )
    lines.append(
        "Step 6 - when cloud-side capacity itself is the constraint (RC6), the approved path is "
        "{0} followed by an in-guest file-system growth step; {1}".format(
            CONSOLE_ENTRIES["disk_resize"],
            "this skill declares no write permission, so it never performs that resize",
        )
    )
    lines.append(
        "Step 7 - snapshot and auto-snapshot review (RC7) goes through {0} with the operator "
        "confirming retention; {1}".format(
            CONSOLE_ENTRIES["snapshot_list"], FS_FACTS["snapshot_location"]
        )
    )
    inode_related = any(item["rc"].startswith("RC2") for item in findings)
    if args.symptom == "inode" or inode_related:
        lines.append(
            "Step 8 - for a 'too many small files' workload, recommend a design review rather "
            "than repeated cleanup: archive or bucket the objects, raise the per-file count with "
            "a re-formatted volume, or move the small-file set to object storage."
        )
    if args.verbose:
        lines.append(
            "Step 9 - to attribute growth over time without deleting anything, the operator can "
            "compare two timestamped df and du captures taken minutes apart."
        )
    return lines


def boundary_lines() -> List[str]:
    return [
        "Out of scope for this skill: any resize, detach, release, snapshot deletion, file "
        "deletion or instance power change. Those are write operations executed by the operator "
        "in the console or inside the guest after approval.",
        "Adjacent symptoms owned elsewhere: instance unreachable, boot failures or CPU and "
        "network faults belong to the general ECS instance diagnosis skill.",
        "Handoff sentence for a human owner: 'Cloud-side evidence collected read-only; the "
        "capacity or inode root cause and the cleanup scope need an OS owner with write access, "
        "plus an approved change window.'",
    ]


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #
def disk_table(disks: List[Dict[str, Any]]) -> List[str]:
    if not disks:
        return ["  (no disk records returned)"]
    columns = (
        ("DiskId", "DiskId"),
        ("Type", "Type"),
        ("Category", "Category"),
        ("Status", "Status"),
        ("Size", "Size(GiB)"),
        ("Device", "Device"),
        ("InstanceId", "AttachedTo"),
        ("Portable", "Portable"),
        ("MultiAttach", "MultiAttach"),
        ("DiskChargeType", "Charge"),
        ("DeleteWithInstance", "DelWithInst"),
        ("EnableAutoSnapshot", "AutoSnap"),
        ("AutoSnapshotPolicyId", "AutoSnapPolicy"),
    )
    lines = ["  " + " | ".join(header for _, header in columns)]
    for disk in disks:
        cells = []
        for key, _header in columns:
            value = field_text(disk, key)
            if len(value) > 26:
                value = value[:23] + "..."
            cells.append(value)
        lines.append("  " + " | ".join(cells))
    return lines


def instance_table(instances: Dict[str, Dict[str, Any]]) -> List[str]:
    if not instances:
        return ["  (no instance records returned for the referenced instance ids)"]
    lines = ["  InstanceId | Status | Zone | OsType | OsName | InstanceType"]
    for instance_id, record in sorted(instances.items()):
        lines.append(
            "  {0} | {1} | {2} | {3} | {4} | {5}".format(
                instance_id,
                field_text(record, "Status"),
                field_text(record, "ZoneId"),
                field_text(record, "OSType"),
                field_text(record, "OsName"),
                field_text(record, "InstanceType"),
            )
        )
    return lines


def determine_status(errors: List[Dict[str, str]], warnings: List[str],
                     disks: List[Dict[str, Any]], identity_error: Optional[str]) -> str:
    if errors and not disks:
        return STATUS_FAIL
    if errors or not disks:
        return STATUS_DEGRADED
    if warnings or identity_error:
        return STATUS_DEGRADED
    return STATUS_OK


def next_action_for(status: str, errors: List[Dict[str, str]]) -> str:
    joined = " ".join(item["detail"] for item in errors)
    if status == STATUS_FAIL:
        if CODE_NO_PERMISSION in joined or CODE_IMPLICIT_DENY in joined:
            missing = ", ".join(READ_ONLY_API_WHITELIST)
            return (
                "Ask the account administrator to attach the read-only actions in "
                "references/ram-policies.md ({0}); the minimal policy fragment is embedded there. "
                "Then re-run this command unchanged.".format(missing)
            )
        if CODE_MISSING_PARAMETER in joined:
            return "Re-collect the region and resource ids from the customer, then re-run."
        return (
            "Restore CLI access (verify the aliyun CLI is installed and the default credential "
            "chain is configured with `aliyun configure`), then re-run this command."
        )
    if status == STATUS_DEGRADED:
        return (
            "Deliver the collected evidence plus Step 1 of the manual guidance so the operator "
            "can supply the missing in-guest readings; re-run once the failed scope is corrected. "
            "Do not infer the missing values."
        )
    return (
        "Send the operator Step 1 of the manual guidance (df -h, df -i, du -x, lsof +L1), then "
        "branch to RC1..RC7 with them. Every follow-up that frees space is a manual, "
        "operator-approved action."
    )


def render_text(report: Dict[str, Any]) -> str:
    out: List[str] = []
    out.append("=" * 78)
    out.append("ECS disk capacity / inode diagnosis (read-only)")
    out.append("=" * 78)
    out.append("Skill        : {0}".format(report["skill_name"]))
    out.append("Session      : {0}".format(report["session_id"]))
    out.append("User-Agent   : {0}".format(report["user_agent"]))
    out.append("Scope        : region={0} scope={1} instance={2} disk={3}".format(
        report["region_id"] or "not supplied",
        report["scope"],
        report["instance_id"] or "-",
        report["disk_id"] or "-",
    ))
    out.append("Account      : {0} (identity api version {1})".format(
        report["uid_label"], report["identity_api_version"]))
    if report.get("identity_arn"):
        out.append("Principal    : {0}".format(report["identity_arn"]))
    out.append("API surface  : {0}".format(", ".join(READ_ONLY_API_WHITELIST)))
    out.append("Declared ver : ecs={0}".format(ECS_API_VERSION))

    out.append("")
    out.append("--- Collected parameters (all declared) ---")
    for key, value in report["declared_params"].items():
        out.append("  {0} = {1}".format(key, value))

    out.append("")
    out.append("--- Cloud-side evidence: disks ({0} record(s), paging {1}) ---".format(
        len(report["disks"]), report["disk_paging"]))
    out.extend(report["disk_rows"])

    out.append("")
    out.append("--- Cloud-side evidence: instances (state {0}) ---".format(report["instance_state"]))
    out.extend(report["instance_rows"])

    out.append("")
    out.append("--- Triage findings ---")
    if not report["findings"]:
        out.append("  (no finding derived; evidence was insufficient rather than assumed)")
    for item in report["findings"]:
        out.append("  [{0}][{1}][{2}] {3}".format(item["id"], item["level"], item["rc"], item["text"]))

    out.append("")
    out.append("--- Root-cause codes used by the decision tree ---")
    for code, text in ROOT_CAUSE_TAXONOMY:
        out.append("  {0}: {1}".format(code, text))

    out.append("")
    out.append("--- Manual guidance (operator-executed; this skill runs none of it) ---")
    for line in report["guidance"]:
        out.append("  {0}".format(line))

    out.append("")
    out.append("--- Scope boundary and handoff ---")
    for line in report["boundary"]:
        out.append("  {0}".format(line))

    if report["warnings"]:
        out.append("")
        out.append("--- Warnings ---")
        for line in report["warnings"]:
            out.append("  [WARN] {0}".format(line))

    if report["errors"]:
        out.append("")
        out.append("--- Failed read-only calls ---")
        for item in report["errors"]:
            out.append("  {0} -> {1}".format(item["action"], item["detail"]))

    out.append("")
    out.append("STATUS: {0}".format(report["STATUS"]))
    out.append("NEXT_ACTION: {0}".format(report["NEXT_ACTION"]))
    out.append("")
    out.append("Reference: references/disk-capacity-inode-diagnosis.md (decision tree), "
               "references/ram-policies.md (read-only actions)")
    return "\n".join(out)


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def build_report(args: argparse.Namespace) -> Dict[str, Any]:
    session_id = new_session_id()
    warnings: List[str] = []
    errors: List[Dict[str, str]] = []

    identity, identity_error = fetch_caller_identity(session_id, warnings=warnings)
    report: Dict[str, Any] = {
        "skill_name": SKILL_NAME,
        "session_id": session_id,
        "user_agent": build_user_agent(session_id),
        "region_id": args.region_id,
        "instance_id": args.instance_id,
        "disk_id": args.disk_id,
        "scope": resolve_scope(args),
        "uid_label": uid_traceability_label(identity),
        "identity_api_version": identity.get("api_version") or "not returned",
        "identity_arn": identity.get("arn") or "",
        "declared_params": {},
        "disks": [],
        "disk_rows": [],
        "instance_rows": [],
        "instance_state": "skipped",
        "disk_paging": "not started",
        "findings": [],
        "guidance": [],
        "boundary": boundary_lines(),
        "warnings": warnings,
        "errors": errors,
    }

    if args.check_auth_only:
        report["STATUS"] = STATUS_OK if identity_error is None else STATUS_FAIL
        report["NEXT_ACTION"] = (
            "Credential chain works; run the full diagnosis with --region-id."
            if identity_error is None
            else "Run `aliyun configure` to restore the default credential chain; never share "
                 "key material with the assistant."
        )
        report["guidance"] = identity_guidance_lines(identity_error)
        return report

    declared = {
        "region-id": args.region_id or "not supplied",
        "scope": report["scope"],
        "instance-id": args.instance_id or "not supplied (only scoped evidence collected)",
        "disk-id": args.disk_id or "not supplied",
        "symptom": args.symptom,
        "error-string": mask_credentials(args.error_string) if args.error_string else "not supplied",
        "page-size": PAGE_SIZE,
        "max-pages": args.max_pages,
        "per-call-timeout-seconds": args.timeout,
        "identity-region-scoping": "region is taken only from --region-id, never guessed",
    }
    report["declared_params"] = declared

    problems = validate(args)
    if problems:
        report["disk_rows"] = ["  (not collected: input validation failed)"]
        report["findings"] = [
            {"id": "V1", "rc": "RC8", "level": "high", "text": "Input rejected: {0}".format(
                " ".join(problems))}
        ]
        report["guidance"] = [
            "Collect the missing values from the customer console page or ticket, then re-run; "
            "the skill does not guess regions or resource ids."
        ]
        report["STATUS"] = STATUS_FAIL
        report["NEXT_ACTION"] = (
            "Ask the customer for the missing input: {0}".format(" ".join(problems))
        )
        return report

    disks, paging = collect_disks(args, session_id, warnings, errors)
    report["disks"] = disks
    report["disk_paging"] = paging
    report["disk_rows"] = disk_table(disks)

    instances, instance_state = collect_instances(args, disks, session_id, warnings, errors)
    report["instance_state"] = instance_state
    report["instance_rows"] = instance_table(instances)

    report["findings"] = evaluate(args, disks, instances)
    report["guidance"] = guidance_lines(args, report["findings"])
    report["STATUS"] = determine_status(errors, warnings, disks, identity_error)
    report["NEXT_ACTION"] = next_action_for(report["STATUS"], errors)
    if identity_error:
        report["warnings"].append(
            "caller identity lookup returned {0}; account label reported as unavailable "
            "instead of assumed".format(identity_error)
        )
        report["guidance"] = identity_guidance_lines(identity_error) + report["guidance"]
    return report


def _run_selftest() -> int:
    """Offline regression lock over the pure judgement core.

    Every expectation below was recorded from the real behaviour of this file
    before it was pinned (probe round R74); nothing here touches the CLI or the
    network. The value of this lock is defending the "field readers never
    invent values" invariant and the branch routing against future regressions.
    """
    from _cli import _extract_items, _extract_total

    checks = {"n": 0, "fail": 0}

    def check(name, got, want):
        checks["n"] += 1
        if got != want:
            checks["fail"] += 1
            print("FAIL %s: got %r want %r" % (name, got, want))
        else:
            print("ok   %s" % name)

    def ids(*a, **k):
        return {item["id"] for item in evaluate(*a, **k)}

    def args(**over):
        base = dict(scope="auto", instance_id=None, disk_id=None, region_id="cn-hangzhou",
                    symptom="unknown", error_string=None, max_pages=10, timeout=30,
                    check_auth_only=False, verbose=False, output="text")
        base.update(over)
        return argparse.Namespace(**base)

    # ---- resolve_scope -----------------------------------------------------
    check("scope_explicit", resolve_scope(args(scope="region")), "region")
    check("scope_instance", resolve_scope(args(instance_id="i-1")), "instance")
    check("scope_disk", resolve_scope(args(disk_id="d-1")), "disk")
    check("scope_region_default", resolve_scope(args()), "region")

    # ---- validate ----------------------------------------------------------
    check("val_ok", validate(args()), [])
    check("val_no_region", bool(validate(args(region_id=None))), True)
    check("val_maxpages", validate(args(max_pages=0)), ["--max-pages must be >= 1."])
    check("val_timeout", validate(args(timeout=0)), ["--timeout must be >= 1 second."])
    # check_auth_only exempts the region requirement (identity probe needs no region)
    check("val_auth_exempt", validate(args(region_id=None, check_auth_only=True)), [])

    # ---- field readers: never invent --------------------------------------
    check("f_text_missing", field_text({}, "X"), "not returned")
    check("f_text_none", field_text({"X": None}, "X"), "not returned")
    check("f_text_val", field_text({"X": 5}, "X"), "5")
    check("f_int_str", field_int({"Size": "100"}, "Size"), 100)
    check("f_int_float_str", field_int({"Size": "3.9"}, "Size"), 3)
    check("f_int_bad", field_int({"Size": "abc"}, "Size"), None)
    check("f_int_empty", field_int({"Size": ""}, "Size"), None)
    check("f_int_none", field_int({}, "Size"), None)
    check("f_bool_true_str", field_bool({"Portable": "true"}, "Portable"), True)
    check("f_bool_false_str", field_bool({"Portable": "false"}, "Portable"), False)
    check("f_bool_real", field_bool({"Portable": False}, "Portable"), False)
    check("f_bool_bad", field_bool({"Portable": "maybe"}, "Portable"), None)

    # ---- _extract_items / _extract_total ----------------------------------
    payload = {"Disks": {"Disk": [{"DiskId": "d-1"}, "junk", {"DiskId": "d-2"}]}}
    check("ei_nested", _extract_items(payload, "Disk", ("Disks", "Disk")),
          [{"DiskId": "d-1"}, {"DiskId": "d-2"}])
    check("ei_empty", _extract_items({}, "Disk", ("Disks", "Disk")), [])
    check("ei_null_container", _extract_items({"Disks": None}, "Disk", ("Disks",)), [])
    check("et_found", _extract_total({"TotalCount": "7", "Disks": {"Disk": []}},
                                     ("Disks", "Disk")), 7)
    check("et_missing", _extract_total({}, ("Disks", "Disk")), 0)

    # ---- evaluate: size / category / status routing ------------------------
    check("ev_no_disks", ids(args(), [], {}), {"N1"})
    check("ev_small_system", ids(args(), [{"Type": "system", "Size": SMALL_SYSTEM_DISK_GIB}], {}),
          {"D-SMALL"})
    check("ev_medium_system", ids(args(), [{"Type": "system", "Size": MEDIUM_SYSTEM_DISK_GIB}], {}),
          {"D-MEDIUM"})
    check("ev_large_inode", ids(args(), [{"Type": "data", "Size": LARGE_DISK_GIB}], {}), {"D-INODE"})
    check("ev_unknown_size", ids(args(), [{"Type": "data", "Size": "abc"}], {}), set())

    known = [{"DiskId": "d", "Category": "cloud_essd"}]
    check("ev_cat_known", "D-CAT" in ids(args(), known, {}), True)
    check("ev_cat_unknown", ids(args(), [{"DiskId": "d", "Category": "weird_cat"}], {}),
          {"D-CAT-UNKNOWN"})
    check("ev_cat_missing", "D-CAT-UNKNOWN" in ids(args(), [{"DiskId": "d"}], {}), False)

    ceil = CATEGORY_MAX_SIZE_GIB["cloud"]
    check("ev_ceiling", "D-CEILING" in ids(args(), [{"DiskId": "d", "Category": "cloud",
          "Size": ceil}], {}), True)
    check("ev_headroom", "D-HEADROOM" in ids(args(), [{"DiskId": "d", "Category": "cloud",
          "Size": 100}], {}), True)

    base = {"DiskId": "d-9", "Type": "data", "Category": "cloud"}
    check("ev_status_avail", "D-STATUS" in ids(args(), [dict(base, Status="Available")], {}), True)
    check("ev_status_inuse", "D-STATUS" in ids(args(), [dict(base, Status="In_use")], {}), False)
    check("ev_multiattach", "D-MULTI" in ids(args(), [dict(base, MultiAttach="Enabled")], {}), True)
    check("ev_dwi_portable", "D-DWI" in ids(args(), [dict(base, Portable=False)], {}), True)
    check("ev_dwi_dwi", "D-DWI" in ids(args(), [dict(base, DeleteWithInstance=True)], {}), True)
    check("ev_source", "D-SOURCE" in ids(args(), [dict(base, SourceDiskId="d-0")], {}), True)
    check("ev_charge", "D-CHARGE" in ids(args(), [dict(base, DiskChargeType="PostPaid")], {}), True)
    check("ev_snap_policy", "D-SNAP" in ids(args(), [dict(base, AutoSnapshotPolicyId="sp-1")], {}),
          True)

    # ---- evaluate: error-string triage ------------------------------------
    check("ev_T1", "T1" in ids(args(error_string="No space left on device"), [], {}), True)
    check("ev_T2", "T2" in ids(args(error_string="cannot create: no inodes left"), [], {}), True)
    check("ev_T3", "T3" in ids(args(error_string="totally unrelated"), [], {}), True)

    # ---- evaluate: instance branch (needs >=1 disk; empty disks returns at N1) --
    one_disk = [{"DiskId": "d", "Type": "data", "Category": "cloud"}]
    inst = {"i-1": {"Status": "Stopped", "OSType": "linux", "OsName": "CentOS"}}
    check("ev_i_status", "I-STATUS" in ids(args(), one_disk, inst), True)
    check("ev_i_os_missing", "I-OS" in ids(args(), one_disk, {"i-2": {"Status": "Running"}}), True)
    check("ev_i_windows", "I-OS-WINDOWS" in ids(args(), one_disk,
          {"i-3": {"Status": "Running", "OSType": "windows"}}), True)
    check("ev_empty_disks_short_circuit", ids(args(), [], inst), {"N1"})

    # ---- determine_status --------------------------------------------------
    err = [{"action": "DescribeDisks", "detail": "NoPermission: x"}]
    disk = [{"DiskId": "d"}]
    check("ds_fail", determine_status(err, [], [], None), STATUS_FAIL)
    check("ds_degraded_errors_with_disks", determine_status(err, [], disk, None), STATUS_DEGRADED)
    check("ds_degraded_no_disks", determine_status([], [], [], None), STATUS_DEGRADED)
    check("ds_degraded_warning", determine_status([], ["w"], disk, None), STATUS_DEGRADED)
    check("ds_ok", determine_status([], [], disk, None), STATUS_OK)

    # ---- next_action_for ---------------------------------------------------
    check("na_permission", "ram-policies.md" in next_action_for(
        STATUS_FAIL, [{"action": "d", "detail": "Forbidden NoPermission"}]), True)
    check("na_missing_param", "region" in next_action_for(
        STATUS_FAIL, [{"action": "d", "detail": "MissingParameter: RegionId"}]), True)
    check("na_generic", "CLI" in next_action_for(
        STATUS_FAIL, [{"action": "d", "detail": "some other failure"}]), True)
    check("na_degraded", "Step 1" in next_action_for(STATUS_DEGRADED, []), True)
    check("na_ok", "lsof" in next_action_for(STATUS_OK, []), True)

    # ---- tables / guidance / boundary -------------------------------------
    hdr = disk_table([])
    check("dt_empty", hdr, ["  (no disk records returned)"])
    long_val = "d-" + "x" * 40
    row = disk_table([{"DiskId": long_val}])[1]
    check("dt_truncates", "..." in row, True)
    check("it_empty", instance_table({}),
          ["  (no instance records returned for the referenced instance ids)"])
    g = guidance_lines(args(), [{"rc": "RC6", "id": "x", "level": "info", "text": ""}])
    check("guid_step1", g[0].startswith("Step 1"), True)
    check("guid_no_step8", any("Step 8" in ln for ln in g), False)
    g_inode = guidance_lines(args(symptom="inode"), [])
    check("guid_step8_inode", any("Step 8" in ln for ln in g_inode), True)
    g_verb = guidance_lines(args(verbose=True), [])
    check("guid_step9_verbose", any("Step 9" in ln for ln in g_verb), True)
    check("boundary_count", len(boundary_lines()), 3)

    print("SELFTEST: %d checks, %d failures" % (checks["n"], checks["fail"]))
    return 0 if checks["fail"] == 0 else 1


def main(argv: Optional[Sequence[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "--selftest":
        return _run_selftest()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        report = build_report(args)
    except CliError as exc:
        sys.stderr.write("[WARN] {0}\n".format(mask_credentials(exc)))
        print("STATUS: {0}".format(STATUS_FAIL))
        print("NEXT_ACTION: Re-check the region and resource ids, restore CLI access, then "
              "re-run the same command.")
        return EXIT_BY_STATUS[STATUS_FAIL]
    except Exception as exc:  # pragma: no cover - last-resort guard, never fabricate
        sys.stderr.write("[WARN] unexpected failure: {0}\n".format(mask_credentials(exc)))
        print("STATUS: {0}".format(STATUS_FAIL))
        print("NEXT_ACTION: Report this run to the skill owner using the session id shown "
              "above; do not attempt manual cloud changes.")
        return EXIT_BY_STATUS[STATUS_FAIL]

    if args.output == "json":
        printable = dict(report)
        printable["disk_rows"] = report["disks"]
        printable["guidance_source"] = "references/disk-capacity-inode-diagnosis.md"
        print(json.dumps(printable, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(render_text(report))
    return EXIT_BY_STATUS.get(report["STATUS"], EXIT_BY_STATUS[STATUS_DEGRADED])


if __name__ == "__main__":
    sys.exit(main())
