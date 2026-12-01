#!/usr/bin/env python3
"""
check_local_disk_risk.py -- single entry point of the
alibabacloud-ecs-local-disk-risk-guide skill.
=====================================================================
SECURITY: READ-ONLY. This script calls ONLY the four whitelisted ECS read
actions (DescribeInstances / DescribeDisks / DescribeSnapshots /
DescribeInstanceStatus, product ecs, version 2014-05-26) through the aliyun
CLI default credential chain, plus sts GetCallerIdentity for the UID
traceability label. It NEVER runs commands inside a customer instance, NEVER
calls a mutating action, and NEVER reads, prints or passes credentials
explicitly (masking lives in _cli.py).

Modes (mutually exclusive):
  --inspect     --region-id R --instance-id i-xxx [--with-status]
      Per-instance evidence audit: instance facts, full disk inventory with
      local/cloud/unknown classification, snapshot evidence, applicable
      risk rules with evidence labels, backup capacity figure, limitations,
      and the re-verification command.
  --scan        --region-id R
      Region-wide preventive risk list: every visible instance annotated
      with local-disk presence / capacity / snapshot evidence.
  --check-disk  --region-id R --disk-id d-xxx
      Single-disk cloud-side check: existence, class, owning instance and
      availability-zone consistency (the 00047... class of "disk not
      visible" complaints -- cloud-side half only).
  --question "<customer original wording>"
      Rule/process answers from the embedded knowledge in _constants.py.
      No cloud API call.

Output contract: a readable report (or --json), ending with
`STATUS: OK|DEGRADED|FAIL` and `NEXT_ACTION: ...`.
Exit codes: 0 = OK or DEGRADED, 1 = FAIL or invalid input, 2 = argparse
usage error only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Optional

import _cli
from _constants import (
    CLOUD_DISK_CATEGORY_PREFIXES,
    DISK_CLASS_CLOUD,
    DISK_CLASS_LOCAL,
    DISK_CLASS_UNKNOWN,
    DISK_ID_PATTERN,
    FAMILY_CAPACITY_EXAMPLE,
    FAMILY_STORAGE_LABELS,
    FAQ_TOPICS,
    INSTANCE_ID_PATTERN,
    LIMITATIONS,
    LOCAL_DISK_CATEGORY_EXACT,
    LOCAL_DISK_CATEGORY_PREFIXES,
    LOCAL_HDD_FAMILIES_EXACT,
    LOCAL_SSD_FAMILIES_EXACT,
    REGION_ID_PATTERN,
    RULE_TOPICS,
    RULES_BY_ID,
    SKILL_NAME,
)


# ---------------------------------------------------------------------------
# Pure decision functions (unit-testable; no model, no I/O)
# ---------------------------------------------------------------------------

def classify_disk_category(category: str) -> str:
    """Classify one DescribeDisks `Category` value conservatively.

    local  : starts with 'local' or is a legacy local category
    cloud  : starts with 'cloud'
    unknown: anything else -- NEVER guessed (Absolute Rule 7)
    """
    c = (category or "").strip().lower()
    if not c:
        return DISK_CLASS_UNKNOWN
    if c.startswith(LOCAL_DISK_CATEGORY_PREFIXES) or c in LOCAL_DISK_CATEGORY_EXACT:
        return DISK_CLASS_LOCAL
    if c.startswith(CLOUD_DISK_CATEGORY_PREFIXES):
        return DISK_CLASS_CLOUD
    return DISK_CLASS_UNKNOWN


def family_storage_hint(instance_type_family: str) -> str:
    """LOW-CONFIDENCE hint from the instance family name only. The final
    disk-class verdict always comes from DescribeDisks categories."""
    fam = (instance_type_family or "").strip().lower()
    fam = re.sub(r"^ecs\.", "", fam)
    if not fam:
        return "none"
    if fam in LOCAL_SSD_FAMILIES_EXACT:
        return "local-ssd"
    if fam in LOCAL_HDD_FAMILIES_EXACT:
        return "local-hdd"
    if fam.startswith("i"):
        return "hint-local-ssd"
    if fam.startswith("d"):
        return "hint-local-hdd"
    return "none"


def attached_instance_ids(disk: dict) -> list:
    """Instance ids a disk is attached to (defensive on both shapes)."""
    ids = []
    legacy = str(disk.get("InstanceId") or "").strip()
    if legacy:
        ids.append(legacy)
    att = disk.get("Attachments") or {}
    rows = att.get("Attachment") if isinstance(att, dict) else None
    for row in rows or []:
        if isinstance(row, dict):
            iid = str(row.get("InstanceId") or "").strip()
            if iid and iid not in ids:
                ids.append(iid)
    return ids


def disk_snapshot_counts(snapshots: list) -> dict:
    """Map source DiskId -> snapshot rows (evidence of backup existence)."""
    counts: dict = {}
    for snap in snapshots:
        if not isinstance(snap, dict):
            continue
        did = str(snap.get("SourceDiskId") or "").strip()
        if did:
            counts.setdefault(did, []).append({
                "snapshot_id": snap.get("SnapshotId", ""),
                "source_disk_type": snap.get("SourceDiskType", ""),
                "status": snap.get("Status", ""),
                "creation_time": snap.get("CreationTime", ""),
            })
    return counts


def build_disk_rows(disks: list, snaps_by_disk: dict) -> list:
    rows = []
    for disk in disks:
        if not isinstance(disk, dict):
            continue
        category = str(disk.get("Category") or "")
        rows.append({
            "disk_id": disk.get("DiskId", ""),
            "disk_name": disk.get("DiskName", ""),
            "type": disk.get("Type", ""),            # system / data
            "category": category,                     # cloud_essd / local_hdd_pro ...
            "disk_class": classify_disk_category(category),
            "size_gib": disk.get("Size"),
            "zone_id": disk.get("ZoneId", ""),
            "status": disk.get("Status", ""),
            "portable": disk.get("Portable"),
            "delete_with_instance": disk.get("DeleteWithInstance"),
            "serial_number": str(disk.get("SerialNumber") or ""),
            "attached_instances": attached_instance_ids(disk),
            "snapshot_rows": snaps_by_disk.get(str(disk.get("DiskId") or ""), []),
        })
    rows.sort(key=lambda r: (r["disk_class"] != DISK_CLASS_LOCAL,
                             r["type"] != "data", r["disk_id"]))
    return rows


# ---------------------------------------------------------------------------
# Evidence fetchers (each failure degrades with [WARN], never aborts)
# ---------------------------------------------------------------------------

def fetch_instance(region: str, instance_id: str, profile, notes: list) -> Optional[dict]:
    try:
        rows = _cli.paginate_ecs(
            "DescribeInstances", {"InstanceIds": json.dumps([instance_id])},
            ["Instances", "Instance"], region, profile=profile)
        if not rows:
            notes.append("instance not visible in this region under the "
                         "current credential")
            return None
        # A read asked for one id can hand back a row for another instance (an
        # ignored filter, a record from a different owner). Adopting it would move
        # the whole diagnosis onto somebody else's machine, so only a row that
        # echoes the requested id back counts as a finding.
        echoed = [row for row in rows
                  if str(row.get("InstanceId") or "") == str(instance_id)]
        if not echoed:
            notes.append("the instance listing answered with records that do not "
                         "carry the requested id %s; no other instance is adopted"
                         % instance_id)
            return None
        return echoed[0]
    except _cli.CliError as e:
        notes.append(f"DescribeInstances failed: {e.code or 'error'}: {e}")
        print(f"[WARN] DescribeInstances: {e}", file=sys.stderr)
        return None


def fetch_all_instances(region: str, profile, notes: list) -> Optional[list]:
    try:
        return _cli.paginate_ecs("DescribeInstances", {},
                                 ["Instances", "Instance"], region,
                                 profile=profile)
    except _cli.CliError as e:
        notes.append(f"DescribeInstances (region scan) failed: "
                     f"{e.code or 'error'}: {e}")
        print(f"[WARN] DescribeInstances scan: {e}", file=sys.stderr)
        return None


def fetch_disks(region: str, profile, notes: list,
                instance_id: Optional[str] = None,
                disk_id: Optional[str] = None) -> Optional[list]:
    params: dict = {}
    if instance_id:
        params["InstanceId"] = instance_id
    if disk_id:
        params["DiskIds"] = json.dumps([disk_id])
    try:
        return _cli.paginate_ecs("DescribeDisks", params,
                                 ["Disks", "Disk"], region, profile=profile)
    except _cli.CliError as e:
        scope = f"instance {instance_id}" if instance_id else \
            (f"disk {disk_id}" if disk_id else "region")
        notes.append(f"DescribeDisks failed for {scope}: "
                     f"{e.code or 'error'}: {e}")
        print(f"[WARN] DescribeDisks: {e}", file=sys.stderr)
        return None


def fetch_snapshots(region: str, profile, notes: list,
                    instance_id: Optional[str] = None) -> Optional[list]:
    params = {"InstanceId": instance_id} if instance_id else {}
    try:
        return _cli.paginate_ecs("DescribeSnapshots", params,
                                 ["Snapshots", "Snapshot"], region,
                                 profile=profile)
    except _cli.CliError as e:
        notes.append(f"DescribeSnapshots failed: {e.code or 'error'}: {e}")
        print(f"[WARN] DescribeSnapshots: {e}", file=sys.stderr)
        return None


def fetch_instance_status(region: str, instance_ids: list, profile,
                          notes: list) -> Optional[list]:
    params = {f"InstanceId.{i + 1}": iid
              for i, iid in enumerate(instance_ids[:50])}
    try:
        # DescribeInstanceStatus paginates by PageNumber/PageSize (it has no
        # NextToken), hence the page-number helper.
        return _cli.paginate_ecs_pagenum(
            "DescribeInstanceStatus", params,
            ["InstanceStatuses", "InstanceStatus"], region, profile=profile)
    except _cli.CliError as e:
        notes.append(f"DescribeInstanceStatus failed: {e.code or 'error'}: {e}")
        print(f"[WARN] DescribeInstanceStatus: {e}", file=sys.stderr)
        return None


# ---------------------------------------------------------------------------
# Report assembly
# ---------------------------------------------------------------------------

def rule_block(rule_ids: list) -> list:
    out = []
    for rid in rule_ids:
        r = RULES_BY_ID.get(rid)
        if not r:
            continue
        line = f"[{r['id']} ({r['evidence']})] {r['statement']}"
        out.append(line)
    return out


def local_disk_conclusions(disk_rows: list) -> tuple:
    """Return (findings, status_penalty) from classified disk rows."""
    findings = []
    penalty = ""
    locals_ = [d for d in disk_rows if d["disk_class"] == DISK_CLASS_LOCAL]
    clouds = [d for d in disk_rows if d["disk_class"] == DISK_CLASS_CLOUD]
    unknown = [d for d in disk_rows if d["disk_class"] == DISK_CLASS_UNKNOWN]

    if locals_:
        total = sum(int(d["size_gib"] or 0) for d in locals_)
        findings.append(
            f"VERDICT: this instance carries {len(locals_)} local disk(s) "
            f"totalling {total} GiB. Local-disk data-risk rules apply; any "
            f"backup target must provide at least {total} GiB.")
        findings.extend(rule_block(RULE_TOPICS["snapshot"][:1] +
                                   ["R2", "R3"]))
    if clouds:
        with_snap = [d for d in clouds if d["snapshot_rows"]]
        findings.append(
            f"CLOUD DISKS: {len(clouds)} present; snapshot evidence found "
            f"for {len(with_snap)} of them (snapshots are only possible on "
            f"cloud disks -- rule R1).")
    if unknown:
        penalty = "degraded"
        findings.append(
            f"UNKNOWN CLASS: {len(unknown)} disk(s) carry a Category value "
            f"this skill does not classify confidently "
            f"({', '.join(sorted({str(d['category']) for d in unknown}))}). "
            f"Do NOT guess: ask the customer to open the console instance "
            f"detail / disk list and paste the disk type back.")
    if not locals_ and not unknown and disk_rows:
        findings.append("VERDICT: no local disk detected; all classified "
                        "disks are cloud disks. Local-disk risk rules do "
                        "not apply to this instance -- route the request "
                        "per references/handoff-map.md if it was about "
                        "snapshots, capacity or performance of cloud "
                        "disks.")
    return findings, penalty


def render_disk_table(disk_rows: list) -> list:
    lines = [f"{'DiskId':<24} {'Type':<7} {'Class':<8} {'Category':<18} "
             f"{'SizeGiB':>8} {'Zone':<18} {'Status':<10} Snapshots",
             "-" * 100]
    for d in disk_rows:
        lines.append(
            f"{d['disk_id'] or '-':<24} {d['type'] or '-':<7} "
            f"{d['disk_class']:<8} {d['category'] or '-':<18} "
            f"{str(d['size_gib'] if d['size_gib'] is not None else '-'):>8} "
            f"{d['zone_id'] or '-':<18} {d['status'] or '-':<10} "
            f"{len(d['snapshot_rows'])}")
    return lines


# ---------------------------------------------------------------------------
# Modes
# ---------------------------------------------------------------------------

def run_inspect(args, uid: str) -> int:
    notes: list = []
    findings: list = []
    auto_filled = []

    inst = fetch_instance(args.region_id, args.instance_id, args.profile,
                          notes)
    if inst is None:
        findings.append(
            f"Instance {args.instance_id} is not visible in region "
            f"{args.region_id} under the CURRENT credential. Read-only "
            f"visibility covers this account + this region only.")
        return emit(
            "inspect", args.region_id, uid, auto_filled, findings,
            ["Provide the exact region of the instance, the standard "
             "i-... instance ID (custom hostnames and public IPs cannot "
             "be resolved by this skill), or use the account that owns "
             "the instance.",
             "If the instance lives in another account, only that "
             "account's console / a ticket opened there can proceed."],
            "FAIL")

    iid = str(inst.get("InstanceId") or args.instance_id)
    family = str(inst.get("InstanceTypeFamily") or "")
    itype = str(inst.get("InstanceType") or "")
    hint = family_storage_hint(family)
    findings.append(
        f"INSTANCE: {iid} | name: {inst.get('InstanceName') or '-'} | "
        f"type: {itype} | family: {family or '-'} | zone: "
        f"{inst.get('ZoneId') or '-'} | state: {inst.get('Status') or '-'} | "
        f"charge: {inst.get('InstanceChargeType') or '-'}")
    if hint != "none":
        findings.append(
            f"FAMILY HINT (LOW CONFIDENCE, not a verdict): {FAMILY_STORAGE_LABELS[hint]}")
    if itype in FAMILY_CAPACITY_EXAMPLE:
        ex = FAMILY_CAPACITY_EXAMPLE[itype]
        findings.append(
            f"KNOWN TICKET DATA POINT for {itype}: {ex['local_disk']} "
            f"[{ex['evidence']}]; {ex['iops_throughput']}.")

    disks = fetch_disks(args.region_id, args.profile, notes, instance_id=iid)
    snapshots = fetch_snapshots(args.region_id, args.profile, notes,
                                instance_id=iid)
    penalty = ""
    if disks is None:
        penalty = "degraded"
        disk_rows: list = []
    else:
        snaps_by_disk = disk_snapshot_counts(snapshots or [])
        if snapshots is None:
            penalty = "degraded"
            snaps_by_disk = {}
        disk_rows = build_disk_rows(disks, snaps_by_disk)
        if disk_rows:
            findings.append("DISK INVENTORY (from DescribeDisks):")
            findings.extend(render_disk_table(disk_rows))
        else:
            findings.append("DescribeDisks returned no disk rows for this "
                            "instance (odd: an instance normally carries a "
                            "system disk) -- treat as inconclusive and "
                            "request a console disk-list readback.")
            penalty = "degraded"
        verdict_findings, verdict_penalty = local_disk_conclusions(disk_rows)
        findings.extend(verdict_findings)
        penalty = penalty or verdict_penalty

    if args.with_status:
        statuses = fetch_instance_status(args.region_id, [iid], args.profile,
                                         notes)
        if statuses:
            row = statuses[0]
            findings.append(f"INSTANCE STATUS: {row.get('Status', '-')} "
                            f"(DescribeInstanceStatus)")
        else:
            penalty = penalty or "degraded"

    findings.append("WHAT THIS SKILL CANNOT SEE (no guessing; request "
                    "customer readbacks per references/"
                    "guest-selfcheck-guide.md):")
    for lim in LIMITATIONS:
        findings.append(f"  - {lim}")

    next_action = [
        "Relay the disk inventory + the rule lines above WITH their "
        "evidence labels; give the customer the backup/migration step "
        "lists (references/backup-and-migration-steps.md) as actions THEY "
        "perform; then re-run this exact command to re-verify new cloud "
        "disk / snapshot rows appeared.",
    ]
    if any(n.startswith("DescribeInstances failed") for n in notes):
        next_action = ["ECS read queries failed under the current "
                       "credential: verify the aliyun CLI default chain "
                       "and the minimal read-only policy in references/"
                       "ram-policies.md (missing-action literals: "
                       "NoPermission / ImplicitDeny)."]
    status = "FAIL" if (disk_rows_empty_all_failed(disks, snapshots, notes)
                        and inst is not None and not disks) else \
        ("DEGRADED" if (penalty or notes) else "OK")
    return emit("inspect", args.region_id, uid, auto_filled, findings,
                next_action, status, notes=notes)


def disk_rows_empty_all_failed(disks, snapshots, notes) -> bool:
    return disks is None and snapshots is None and len(notes) >= 2


def run_scan(args, uid: str) -> int:
    notes: list = []
    findings: list = []
    auto_filled = []

    instances = fetch_all_instances(args.region_id, args.profile, notes)
    if instances is None:
        return emit("scan", args.region_id, uid, auto_filled,
                    ["DescribeInstances failed; no evidence could be "
                     "collected for this region."],
                    ["Check the credential/profile and the read-only RAM "
                     "policy (references/ram-policies.md), then re-run."],
                    "FAIL", notes=notes)
    disks = fetch_disks(args.region_id, args.profile, notes)
    snapshots = fetch_snapshots(args.region_id, args.profile, notes)
    penalty = "degraded" if (disks is None or snapshots is None) else ""

    snaps_by_disk = disk_snapshot_counts(snapshots or [])
    rows = build_disk_rows(disks or [], snaps_by_disk)
    by_instance: dict = {}
    unattached = []
    for d in rows:
        targets = d["attached_instances"]
        if not targets:
            unattached.append(d)
        for iid in targets:
            by_instance.setdefault(iid, []).append(d)

    findings.append(f"REGION {args.region_id}: {len(instances)} instance(s) "
                    f"visible, {len(rows)} disk row(s) analyzed"
                    + (f", {len(snapshots)} snapshot(s)"
                       if snapshots is not None else ""))
    risk_count = 0
    if disks is None:
        # Never present an empty join as "no local disks" -- the disk
        # evidence itself is missing; the scan degrades.
        findings.append("DISK INVENTORY UNAVAILABLE: DescribeDisks failed, "
                        "so the per-instance Local/Cloud columns CANNOT be "
                        "computed -- all disk-class flags below would be "
                        "meaningless. Instance list only:")
        for inst in instances:
            findings.append(
                f"  {inst.get('InstanceId')} | {inst.get('InstanceType')} | "
                f"zone {inst.get('ZoneId')}")
    else:
        findings.append(f"{'InstanceId':<24} {'Type':<22} {'Local':>5} "
                        f"{'LocalGiB':>9} {'Cloud':>5} {'Unknown':>7} "
                        f"{'Snaps':>5} Zone")
        findings.append("-" * 100)
        for inst in instances:
            iid = str(inst.get("InstanceId") or "")
            mine = by_instance.get(iid, [])
            locals_ = [d for d in mine if d["disk_class"] == DISK_CLASS_LOCAL]
            clouds = [d for d in mine if d["disk_class"] == DISK_CLASS_CLOUD]
            unknown = [d for d in mine
                       if d["disk_class"] == DISK_CLASS_UNKNOWN]
            ltotal = sum(int(d["size_gib"] or 0) for d in locals_)
            nsnap = sum(len(d["snapshot_rows"]) for d in mine)
            if locals_ or unknown:
                risk_count += 1
            findings.append(
                f"{iid:<24} {str(inst.get('InstanceType') or '-'):<22} "
                f"{len(locals_):>5} {ltotal:>9} {len(clouds):>5} "
                f"{len(unknown):>7} {nsnap:>5} "
                f"{str(inst.get('ZoneId') or '-')}")
    if args.with_status:
        ids = [str(i.get("InstanceId") or "") for i in instances]
        statuses = fetch_instance_status(args.region_id, ids, args.profile,
                                         notes)
        if statuses is not None:
            non_running = [f"{s.get('InstanceId')}: {s.get('Status')}"
                           for s in statuses
                           if str(s.get("Status")).lower() != "running"]
            findings.append(
                "STATUS CROSS-CHECK (DescribeInstanceStatus): "
                + (", ".join(non_running) if non_running else
                   "all queried instances report Running"))
        else:
            penalty = penalty or "degraded"

    if not instances:
        findings.append("No instances are visible in this region under the "
                        "current credential. That is a visibility-boundary "
                        "finding, not proof of emptiness: the account may "
                        "own instances in OTHER regions.")
    if unattached:
        findings.append(f"{len(unattached)} disk row(s) show no attached "
                        f"instance and are excluded from per-instance "
                        f"totals (evidence-only rows).")
    if disks is None:
        findings.append(
            "RISK HEADLINE: INCONCLUSIVE (disk-inventory evidence "
            "missing) -- do NOT report 'no local disks' from a failed "
            "query.")
    else:
        findings.append(
            f"RISK HEADLINE: {risk_count} instance(s) carry local or "
            f"unclassified disks -- these are the instances where rule R1 "
            f"(no snapshot possible) and R2/R3 (no redundancy, redeploy "
            f"erases) apply and preventive backup routing matters most.")
    for lim in LIMITATIONS[:4]:
        findings.append(f"  - {lim}")

    return emit("scan", args.region_id, uid, auto_filled, findings,
                ["Pick each risk-flagged instance from the table and run "
                 "--inspect for the full per-instance rule answer and "
                 "customer-executed backup routes "
                 "(references/backup-and-migration-steps.md)."],
                "DEGRADED" if (penalty or notes) else "OK", notes=notes)


def run_check_disk(args, uid: str) -> int:
    notes: list = []
    findings: list = []
    auto_filled = []

    disks = fetch_disks(args.region_id, args.profile, notes,
                        disk_id=args.disk_id)
    if disks is None:
        return emit("check-disk", args.region_id, uid, auto_filled,
                    ["DescribeDisks failed; no evidence collected."],
                    ["Verify credential + read-only policy, then re-run."],
                    "FAIL", notes=notes)
    if not disks:
        return emit(
            "check-disk", args.region_id, uid, auto_filled,
            [f"Disk {args.disk_id} is not visible in region "
             f"{args.region_id} under the current credential. Common real "
             f"causes (support experience, not asserted as this disk's "
             f"cause): wrong region, disk already released, or the disk "
             f"belongs to another account."],
            ["Confirm the region and the standard d-... disk ID with the "
             "customer; if the disk is in another account, this skill "
             "cannot verify it -- route to that account."],
            "FAIL", notes=notes)

    rows = build_disk_rows(disks, {})
    if not rows:
        return emit("check-disk", args.region_id, uid, [],
                    ["The disk row returned by DescribeDisks carried no "
                     "parseable fields -- inconclusive."],
                    ["Request a console readback of the disk list."],
                    "DEGRADED", notes=notes)
    d = rows[0]
    findings.append(
        f"DISK FACTS (DescribeDisks): {d['disk_id']} | name "
        f"{d['disk_name'] or '-'} | category {d['category'] or '-'} -> "
        f"class {d['disk_class']} | {d['size_gib']} GiB | zone "
        f"{d['zone_id'] or '-'} | status {d['status'] or '-'} | type "
        f"{d['type'] or '-'}")
    targets = d["attached_instances"]
    if not targets:
        findings.append("The disk is NOT attached to any instance in this "
                        "region under this credential.")
    penalty = ""
    if d["disk_class"] == DISK_CLASS_UNKNOWN:
        penalty = "degraded"
        findings.append(
            f"Category '{d['category']}' is outside this skill's "
            f"classification policy -- inconclusive on purpose; ask the "
            f"customer for the console disk-type readback.")
    for iid in targets:
        inst = fetch_instance(args.region_id, iid, args.profile, notes)
        if inst is None:
            continue
        zone_inst = str(inst.get("ZoneId") or "")
        if zone_inst and d["zone_id"] and zone_inst == d["zone_id"]:
            findings.append(
                f"AZ CONSISTENCY: attached instance {iid} is in zone "
                f"{zone_inst}, same as the disk -> availability-zone "
                f"condition of rule R10 is SATISFIED.")
        elif zone_inst and d["zone_id"]:
            findings.append(
                f"AZ CONSISTENCY: instance {iid} zone {zone_inst} "
                f"vs disk zone {d['zone_id']} -> MISMATCH (rule "
                f"R10 first root cause: a cloud disk can only be attached "
                f"within the instance's availability zone).")
        else:
            penalty = penalty or "degraded"
            findings.append(
                f"AZ CONSISTENCY: INCONCLUSIVE -- zone missing from the "
                f"readout (instance zone: {zone_inst or 'n/a'}, disk zone: "
                f"{d['zone_id'] or 'n/a'}); do not guess; ask for the "
                f"console readback.")
        findings.append(
            f"For instance {iid}: family "
            f"{inst.get('InstanceTypeFamily') or '-'} / type "
            f"{inst.get('InstanceType') or '-'} -- whether this family "
            f"supports the requested disk category CANNOT be verified by "
            f"the read-only API set of this skill; check the official "
            f"instance/disk documentation or the purchase page "
            f"(references/local-disk-families.md).")
        if inst.get("InstanceType") in FAMILY_CAPACITY_EXAMPLE:
            ex = FAMILY_CAPACITY_EXAMPLE[inst.get("InstanceType")]
            findings.append(f"Known ticket datapoint {inst.get('InstanceType')}: "
                            f"{ex['local_disk']} [{ex['evidence']}].")

    findings.append(
        "Guest-side visibility (disk online/offline, initialized, drive "
        "letter) is OUT OF SCOPE for this skill -- it never runs diskpart/"
        "fdisk or any in-guest command; ask the customer for the readback "
        "listed in references/guest-selfcheck-guide.md, and volume repair "
        "routes to the disk-expand / disk-init tiers "
        "(references/handoff-map.md).")
    return emit("check-disk", args.region_id, uid, auto_filled, findings,
                ["If the disk and instance zones mismatch, the customer "
                 "must recreate/replace the disk in the instance zone "
                 "(console action, theirs to run); if zones match but the "
                 "OS still does not show the disk, request the guest "
                 "readback or hand off to the disk mount/identify tier."],
                "DEGRADED" if (penalty or notes) else "OK", notes=notes)


def match_question(question: str) -> Optional[dict]:
    hay = (question or "").lower()
    best, best_score = None, 0
    for topic in FAQ_TOPICS:
        score = sum(1 for m in topic["match"] if m.lower() in hay)
        if score > best_score:
            best, best_score = topic, score
    return best if best_score else None


def run_question(args) -> int:
    findings: list = []
    topic = match_question(args.question)
    if topic is None:
        findings.append("No embedded topic matched the question wording.")
        findings.append("Available knowledge topics: "
                        + ", ".join(t["key"] for t in FAQ_TOPICS))
        findings.append("Rule/process answers are experience-labelled; for "
                        "disk-class FACTS run --inspect or --scan first.")
        return emit("question", "-", "-", [], findings,
                    ["Rephrase closer to the customer symptom wording, "
                     "pick one topic key above, or run the evidence modes "
                     "--inspect/--scan/--check-disk.",
                     "If the request belongs to a neighbour tier, use "
                     "references/handoff-map.md."],
                    "DEGRADED")

    findings.append(f"TOPIC: {topic['key']}")
    findings.append(f"ANSWER: {topic['answer']}")
    for rid in topic["rules"]:
        r = RULES_BY_ID.get(rid)
        if not r:
            continue
        findings.append(f"[{r['id']} ({r['evidence']})] {r['statement']}")
        if r.get("verification"):
            findings.append(f"    evidence note: {r['verification']}")
        for url in r.get("urls") or []:
            findings.append(f"    cited url (from support conversation; "
                            f"validity not re-verified this round): {url}")
    findings.append("Every rule above is experience-level unless marked "
                    "DOC-VERIFIED -- relay the label to the customer; "
                    "never quote numbers (IOPS/throughput/prices/retention "
                    "days) beyond the labeled text above.")
    if topic["key"] in ("snapshot-support", "redeploy-wipes-local-disks",
                        "local-disk-failed-recovery", "migrate-to-cloud-disk",
                        "disk-invisible-in-os", "redundancy-and-snapshot-misconception"):
        findings.append("The rule conclusions apply only after --inspect "
                        "proves the disks are local; run it with the "
                        "customer's region + i-... id before answering.")
    return emit("question", "-", "-", [], findings,
                ["Collect the standard instance ID + region and run "
                 "--inspect for the evidence half of the answer; give the "
                 "customer the manual step list; re-verify after their "
                 "action."],
                "OK")


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

def emit(mode: str, region: str, uid: str, auto_filled: list,
         findings: list, next_action: list, status: str,
         notes: Optional[list] = None) -> int:
    payload = {
        "skill": SKILL_NAME,
        "mode": mode,
        "region_id": region,
        "uid_trace_label": uid or "unresolved",
        "auto_filled_or_derived": auto_filled,
        "findings": findings,
        "degradation_notes": notes or [],
        "status": status,
        "next_action": next_action,
    }
    if getattr(_args_ref, "json", False):
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print("=" * 72)
        print(f"ECS local-disk risk guide -- mode: {mode}")
        print("=" * 72)
        print(f"Region scope           : {region}")
        uid_label = uid or "unresolved (identity call failed)"
        print(f"Caller UID trace label : {uid_label} -- auto-derived via "
              f"the aliyun CLI default credential chain; declared here as "
              f"required")
        for line in findings:
            print(line)
        if notes:
            print("Degradation notes:")
            for n in notes:
                print(f"  - {n}")
        print("\nSummary")
        print("-------")
        print(f"What was checked : {mode} evidence via read-only queries "
              f"only (no in-guest execution, no changes).")
        print("Key findings     : see the lines above; rule lines carry "
              "evidence labels.")
        print("Next steps       : " + " ".join(next_action))
    print(f"\nSTATUS: {status}")
    print("NEXT_ACTION: " + next_action[0] if next_action else
          "NEXT_ACTION: none")
    return 0 if status in ("OK", "DEGRADED") else 1


# ---------------------------------------------------------------------------
# Argument plumbing
# ---------------------------------------------------------------------------

_args_ref: argparse.Namespace = argparse.Namespace(json=False)


def valid(pattern: str, value: str) -> bool:
    return bool(re.match(pattern, value or ""))


def main() -> int:
    global _args_ref
    parser = argparse.ArgumentParser(
        prog="check_local_disk_risk.py",
        description="Read-only ECS local-disk risk evidence audit and "
                    "rule answers (no changes, never in-guest).")
    mode = parser.add_argument_group("mode (exactly one)")
    mode.add_argument("--inspect", action="store_true",
                      help="per-instance disk/snapshot evidence audit")
    mode.add_argument("--scan", action="store_true",
                      help="region-wide local-disk risk inventory")
    mode.add_argument("--check-disk", action="store_true",
                      help="single-disk ownership + AZ consistency check")
    mode.add_argument("--question", metavar="TEXT",
                      help="embedded rule/process knowledge answer")
    parser.add_argument("--region-id", help="e.g. cn-hangzhou (required for "
                                            "the cloud-evidence modes)")
    parser.add_argument("--instance-id", help="standard i-... instance id "
                                              "(required with --inspect)")
    parser.add_argument("--disk-id", help="standard d-... disk id "
                                          "(required with --check-disk)")
    parser.add_argument("--with-status", action="store_true",
                        help="add the DescribeInstanceStatus cross-check")
    parser.add_argument("--profile", default=None,
                        help="optional aliyun CLI credential profile name")
    parser.add_argument("--json", action="store_true",
                        help="machine-readable JSON output")
    args = parser.parse_args()
    _args_ref = args

    chosen = [bool(args.inspect), bool(args.scan), bool(args.check_disk),
              bool(args.question)]
    if sum(chosen) == 0:
        parser.error("choose a mode: --inspect, --scan, --check-disk or "
                     "--question")
    if sum(chosen) > 1:
        parser.error("the four modes are mutually exclusive")

    if args.question and not args.inspect:
        return run_question(args)

    # Cloud-evidence modes: identifiers are NEVER guessed (support tickets
    # show the exact cost of guessing: custom hostnames were handed over
    # instead of i-... ids and the case stalled).
    if not args.region_id or not valid(REGION_ID_PATTERN, args.region_id):
        print("STATUS: FAIL")
        print("NEXT_ACTION: ask the customer for the region id of the "
              "resource (e.g. cn-hangzhou / cn-beijing); this skill never "
              "guesses a region.")
        print("[ERROR] missing or malformed --region-id", file=sys.stderr)
        return 1
    if args.inspect and not args.instance_id:
        print("STATUS: FAIL")
        print("NEXT_ACTION: ask for the STANDARD instance id (i-...). "
              "Custom hostnames, machine names and public IPs cannot be "
              "resolved read-only -- request the i- form.")
        print("[ERROR] --inspect requires --instance-id", file=sys.stderr)
        return 1
    if args.check_disk and not args.disk_id:
        print("STATUS: FAIL")
        print("NEXT_ACTION: ask for the standard disk id (d-...) from the "
              "console disk list.")
        print("[ERROR] --check-disk requires --disk-id", file=sys.stderr)
        return 1
    if args.instance_id and not valid(INSTANCE_ID_PATTERN, args.instance_id):
        print("STATUS: FAIL")
        print("NEXT_ACTION: the value given is not a standard i-... "
              "instance id; ask the customer to copy it from the ECS "
              "console instance list.")
        print(f"[ERROR] malformed instance id: {args.instance_id}",
              file=sys.stderr)
        return 1
    if args.disk_id and not valid(DISK_ID_PATTERN, args.disk_id):
        print("STATUS: FAIL")
        print("NEXT_ACTION: the value given is not a standard d-... disk "
              "id; ask the customer to copy it from the console.")
        print(f"[ERROR] malformed disk id: {args.disk_id}", file=sys.stderr)
        return 1

    _cli.check_cli_available()
    # Identity label (auto-derived; declared in the report). Never blocks
    # the diagnosis: an unresolvable identity degrades, it does not stop.
    uid = _cli.resolve_account_id(region=args.region_id,
                                  profile=args.profile)
    if not uid:
        print("[WARN] sts get-caller-identity unavailable; UID trace label "
              "left empty. Credentials come only from the CLI default "
              "chain -- never pass them manually.", file=sys.stderr)

    if args.inspect:
        return run_inspect(args, uid)
    if args.scan:
        return run_scan(args, uid)
    return run_check_disk(args, uid)


if __name__ == "__main__":
    sys.exit(main())
