#!/usr/bin/env python3
"""
os_replace_risk_check.py -- Single entry point for the
alibabacloud-ecs-os-replace-risk-check skill.

WHAT THIS SKILL IS
------------------
An operating-system replacement (change OS / replace the system-disk image)
FEASIBILITY and RISK pre-check. It answers, from live cloud data plus
evidence-tagged built-in knowledge, three questions before a customer acts:

  1. Is the replacement feasible for THIS instance in THIS region, and is the
     target image actually selectable for it?
  2. What irreversible things will happen and what must be backed up first
     (snapshot-first policy)?
  3. If it is blocked or has already run, where is it stuck and what do we
     check or hand off?

PERMISSION MODEL (strictly read-only)
-------------------------------------
The script issues non-mutating OpenAPI queries and nothing else:
DescribeInstances, DescribeImages, DescribeInstanceStatus,
DescribeAvailableResource, DescribeDisks, DescribeSnapshots, plus the STS
GetCallerIdentity used for the masked account label.

NEVER performed here, at any level of operator insistence (manual guidance and
customer console steps only): the replacement itself (ReplaceSystemDisk),
instance stop/start/reboot, snapshot creation or deletion, running any command
inside the guest, disk reset / formatting / deletion, refunds, price appeals
and IP (EIP) conversion. See references/ram-policies.md and
_constants.NEVER_AUTOMATED_ACTIONS.

The destructive replacement is ALWAYS executed by the customer in the console
or the OpenAPI portal; this script only produces the checklist, the parameter
values to use, and the risk disclosures.

EVIDENCE DISCIPLINE
-------------------
Every conclusion cites either live API output or a knowledge item that carries
a `source` and, where relevant, a `confidence` marker. When a query fails or
returns nothing the report records the gap; it never invents values. Output
ends with a `STATUS: OK|DEGRADED|FAIL` and `NEXT_ACTION:` contract line.

USAGE
-----
  python3 scripts/os_replace_risk_check.py --instance-id i-xxxx [--region cn-hangzhou] \
      [--image-id m-xxxx | --target-os windows|linux --image-name "..."] [--desktop] \
      [--blocked-with "console wording"] [--json]

All API access goes through scripts/_cli.py; never assemble `aliyun` commands
by hand -- the agent runs THIS script only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from typing import Any, Optional

import _cli
from _cli import CliError
from _constants import (
    API_VERSIONS,
    COMMON_REGIONS,
    CONSOLE_REPLACE_ENTRY_STEPS,
    CONSOLE_SNAPSHOT_STEPS,
    DOC_URLS,
    GUEST_INVENTORY_PURPOSE,
    GUEST_MANUAL_COMMANDS,
    HANDOFF_RULES,
    IMAGE_ID_PATTERN,
    INSTANCE_ID_PATTERN,
    LIST_IMAGES_MAX_ROWS,
    MIS_TRIGGER_NOTE,
    NEVER_AUTOMATED_ACTIONS,
    POST_REPLACEMENT_FIRST_CHECKS,
    REGION_ID_PATTERN,
    RISK_DISCLOSURES,
    SERVICE_ECS,
    SERVICE_STS,
    SKILL_NAME,
    SNAPSHOTS_PAGE_SIZE,
    SNAPSHOT_MAX_AGE_DAYS,
    WINDOWS_GUI_MIN_MEMORY_MIB,
    WINDOWS_GUI_NAME_HINT,
)

# ---------------------------------------------------------------------------
# Evidence-tagged product policy notes (NOT API-determinable; low confidence
# where flagged). The agent must present these WITH their source and must not
# assert them as official rules. Sourced from support-ticket evidence only.
# ---------------------------------------------------------------------------
POLICY_NOTES = [
    {
        "id": "cross-os-type",
        "rule": (
            "Cross-type operating-system replacement (Windows <-> Linux) is "
            "reported as NOT supported in mainland China and overseas regions "
            "for existing instances -- only same-type replacement is offered. "
            "The console 'no option' is usually this policy, not a bug."
        ),
        "source": "ticket evidence 0005PRAAFW / 0009LR8ARD / 00085RSFWE",
        "confidence": "low (agent replies only; official-doc confirmation "
                      "pending -- verify against the replace-OS doc before "
                      "quoting to a customer)",
        "doc": DOC_URLS["replace_os"],
    },
    {
        "id": "shared-image-region",
        "rule": (
            "A shared image can only be selected for replacement if it lives "
            "in the SAME region as the target instance; otherwise the customer "
            "must first copy the image to that region."
        ),
        "source": "ticket evidence 000G2RJ03G",
        "confidence": "medium",
        "doc": DOC_URLS["copy_image"],
    },
    {
        "id": "gui-memory-threshold",
        "rule": (
            f"Windows Server images WITH a graphical desktop are hidden from "
            f"the selectable list when the instance memory is below "
            f"{WINDOWS_GUI_MIN_MEMORY_MIB} MiB; upgrade the instance "
            f"specification first (customer action)."
        ),
        "source": "ticket evidence 0003ES3HD7",
        "confidence": "medium (single ticket)",
        "doc": DOC_URLS["replace_os"],
    },
]


# ---------------------------------------------------------------------------
# Input validation
# ---------------------------------------------------------------------------

def _valid(pattern: str, value: str) -> bool:
    return bool(value) and re.match(pattern, value) is not None


def validate_instance_id(value: str) -> str:
    if not _valid(INSTANCE_ID_PATTERN, value):
        raise ValueError(
            f"invalid --instance-id {value!r}: expected an ECS instance id "
            f"matching {INSTANCE_ID_PATTERN}")
    return value


def validate_region(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    if not _valid(REGION_ID_PATTERN, value):
        raise ValueError(
            f"invalid --region {value!r}: expected a region id matching "
            f"{REGION_ID_PATTERN}")
    return value


def validate_image_id(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    if not _valid(IMAGE_ID_PATTERN, value):
        raise ValueError(
            f"invalid --image-id {value!r}: expected an image id matching "
            f"{IMAGE_ID_PATTERN}")
    return value


# ---------------------------------------------------------------------------
# Cloud data fetch (class A non-mutating). Returns (facts, notes)
# ---------------------------------------------------------------------------

def _first(d: dict, *keys, default=None):
    for k in keys:
        if k in d and d[k] not in (None, ""):
            return d[k]
    return default


def resolve_region(instance_id: str, region: Optional[str],
                   profile: Optional[str]) -> Optional[dict]:
    """Locate the instance. If --region given, query it directly; otherwise
    sweep COMMON_REGIONS and stop at the first hit. Returns the instance dict
    or None."""
    regions = [region] if region else COMMON_REGIONS
    for rg in regions:
        try:
            body = _cli.call(SERVICE_ECS, "DescribeInstances",
                             {"RegionId": rg, "InstanceIds": json.dumps([instance_id]),
                              "PageSize": "10"},
                             region=rg, profile=profile)
        except CliError as e:
            _cli.warn(f"[WARN] DescribeInstances in {rg} failed: {e}")
            continue
        instances = (body.get("Instances") or {}).get("Instance") or []
        for inst in instances:
            if str(inst.get("InstanceId")) == instance_id:
                return inst
    return None


def fetch_images(region: str, instance_type: Optional[str], image_id: Optional[str],
                 target_os: Optional[str], image_name: Optional[str],
                 profile: Optional[str]) -> list[dict]:
    params: dict[str, Any] = {"RegionId": region, "PageSize": "100",
                              "ShowExpired": "false"}
    if image_id:
        params["ImageId"] = image_id
    if target_os:
        params["OSType"] = target_os.lower()
    if instance_type:
        params["InstanceType"] = instance_type
    if image_name:
        params["ImageName"] = image_name
    try:
        body = _cli.call(SERVICE_ECS, "DescribeImages", params,
                         region=region, profile=profile)
    except CliError as e:
        _cli.warn(f"[WARN] DescribeImages failed: {e}")
        return []
    return (body.get("Images") or {}).get("Image") or []


def fetch_status(region: str, instance_id: str,
                 profile: Optional[str]) -> Optional[str]:
    try:
        body = _cli.call(SERVICE_ECS, "DescribeInstanceStatus",
                         {"RegionId": region, "InstanceId.1": instance_id},
                         region=region, profile=profile)
    except CliError as e:
        _cli.warn(f"[WARN] DescribeInstanceStatus failed: {e}")
        return None
    items = (body.get("InstanceStatuses") or {}).get("InstanceStatus") or []
    for it in items:
        if str(it.get("InstanceId")) == instance_id:
            return it.get("Status")
    return None


def fetch_availability(region: str, instance_type: Optional[str],
                       profile: Optional[str]) -> bool:
    """Best-effort: does the region report any available resource for the
    instance type? Supports (never asserts) the feasibility conclusion."""
    params = {"RegionId": region, "DestinationResource": "InstanceType"}
    if instance_type:
        params["InstanceType"] = instance_type
    try:
        body = _cli.call(SERVICE_ECS, "DescribeAvailableResource", params,
                         region=region, profile=profile)
    except CliError as e:
        _cli.warn(f"[WARN] DescribeAvailableResource failed: {e}")
        return False
    zones = (body.get("AvailableZones") or {}).get("AvailableZone") or []
    return len(zones) > 0


def fetch_system_disk(region: str, instance_id: str,
                      profile: Optional[str]) -> Optional[dict]:
    """Return the system-disk dict of the instance, or None.

    Read-only DescribeDisks; the skill never creates, deletes or resets a
    disk or snapshot.
    """
    try:
        body = _cli.call(SERVICE_ECS, "DescribeDisks",
                         {"RegionId": region, "InstanceId": instance_id,
                          "DiskType": "system", "PageSize": "100"},
                         region=region, profile=profile)
    except CliError as e:
        _cli.warn(f"[WARN] DescribeDisks failed: {e}")
        return None
    disks = (body.get("Disks") or {}).get("Disk") or []
    for disk in disks:
        if str(disk.get("Type") or "").lower() == "system":
            return disk
    return disks[0] if disks else None


def fetch_snapshots(region: str, disk_id: str,
                    profile: Optional[str]) -> tuple[list[dict], bool]:
    """Return (snapshots of the disk, query_ok) using DescribeSnapshots.

    query_ok is False when the call failed, so the report records the gap
    instead of claiming no snapshot exists.
    """
    try:
        body = _cli.call(SERVICE_ECS, "DescribeSnapshots",
                         {"RegionId": region, "DiskId": disk_id,
                          "PageSize": str(SNAPSHOTS_PAGE_SIZE)},
                         region=region, profile=profile)
    except CliError as e:
        _cli.warn(f"[WARN] DescribeSnapshots failed: {e}")
        return [], False
    return (body.get("Snapshots") or {}).get("Snapshot") or [], True


def snapshot_freshness(snapshots: list[dict]) -> dict:
    """Pick the newest usable snapshot of a disk and judge its age.

    Pure function over DescribeSnapshots output. A snapshot older than
    SNAPSHOT_MAX_AGE_DAYS is reported as stale so the customer takes a fresh
    one in the console BEFORE any replacement.
    """
    usable = [s for s in snapshots
              if str(s.get("Status") or "").lower() in ("accomplished", "normal")]
    usable.sort(key=lambda s: str(s.get("CreationTime") or ""), reverse=True)
    if not usable:
        return {"state": "none", "count": len(snapshots)}
    newest = usable[0]
    created = str(newest.get("CreationTime") or "")
    result = {
        "state": "ok",
        "count": len(snapshots),
        "snapshot_id": newest.get("SnapshotId"),
        "snapshot_name": newest.get("SnapshotName"),
        "creation_time": created,
        "status": newest.get("Status"),
        "progress": newest.get("Progress"),
        "age_days": None,
    }
    try:
        born = datetime.strptime(created, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc)
    except ValueError:
        return result
    age_days = (datetime.now(timezone.utc) - born).total_seconds() / 86400.0
    result["age_days"] = round(age_days, 1)
    if age_days > SNAPSHOT_MAX_AGE_DAYS:
        result["state"] = "stale"
    return result


# ---------------------------------------------------------------------------
# Pre-check analysis
# ---------------------------------------------------------------------------

def infer_os_type(instance: dict) -> str:
    name = f"{instance.get('OSNameEn') or ''} {instance.get('OSName') or ''}".lower()
    image_id = str(instance.get("ImageId") or "").lower()
    if "windows" in name:
        return "windows"
    if any(t in name for t in ("linux", "ubuntu", "centos", "alibaba cloud",
                               "debian", "redhat", "aliyun")):
        return "linux"
    return "windows" if image_id.startswith("win") else "unknown"


def analyze(args, instance: dict, images: list[dict], status: Optional[str],
            available: bool, uid: str,
            backup_info: Optional[dict] = None) -> dict:
    region = str(instance.get("RegionId") or args.region or "")
    instance_type = str(instance.get("InstanceType") or "")
    memory_mib = int(instance.get("Memory") or 0)
    cur_os = infer_os_type(instance)
    pub_ips = ((instance.get("PublicIpAddress") or {}).get("IpAddress") or [])
    sgs = ((instance.get("SecurityGroupIds") or {}).get("SecurityGroupId") or [])
    findings: list[dict] = []
    blockers: list[str] = []

    findings.append({
        "item": "instance identity",
        "evidence": (f"region={region or 'unknown'}, type={instance_type or 'unknown'}, "
                     f"memory={memory_mib or 'unknown'}MiB, "
                     f"current_os_type={cur_os}, console_status={instance.get('Status')}, "
                     f"authoritative_status={status or 'unknown'}, "
                     f"public_ip={','.join(pub_ips) if pub_ips else 'none'}, "
                     f"security_groups={','.join(sgs) if sgs else 'none'}"),
    })

    if status and status != instance.get("Status"):
        findings.append({
            "item": "status sync",
            "evidence": (f"DescribeInstances.Status={instance.get('Status')} vs "
                         f"DescribeInstanceStatus={status}; trust the API, refresh "
                         f"the console (post-replacement 'cannot be operated' is "
                         f"usually this lag)."),
            "source": "ticket evidence 00069S1P7Y",
        })

    # Feasibility: cross OS-type.
    target_os = (args.target_os or "").lower() or None
    if args.image_id or args.image_name:
        if images:
            tgt = images[0]
            target_os = str(tgt.get("OSType") or target_os or "").lower()
    if target_os in ("windows", "linux") and cur_os in ("windows", "linux"):
        if target_os != cur_os:
            blockers.append(
                "Cross-type replacement (" + cur_os + " -> " + target_os + ") "
                "is reported as unsupported for existing instances; treat as "
                "likely blocked and confirm with the official replace-OS doc. "
                "Alternative path: snapshot/custom image -> new purchase -> "
                "data migration (human/commercial).")
        else:
            findings.append({
                "item": "OS-type compatibility",
                "evidence": f"same-type replacement ({cur_os}) is generally allowed",
            })

    # Feasibility: image visibility.
    if args.image_id or args.image_name:
        if not images:
            blockers.append(
                "Target image not found for THIS instance's region and "
                "specification via DescribeImages -- it may be a shared image "
                "in another region (copy it first), a spec-gated image, or a "
                "wrong id/name. Do not conclude 'platform has no such OS'.")
        else:
            listed = [{
                "ImageId": im.get("ImageId"),
                "Name": _first(im, "Name", "ImageName"),
                "OSType": im.get("OSType"),
                "Status": im.get("Status"),
                "Size": im.get("Size"),
                "Owner": im.get("ImageOwnerAlias"),
            } for im in images[:LIST_IMAGES_MAX_ROWS]]
            findings.append({
                "item": "target image visible",
                "evidence": f"{len(images)} image(s) matched in region {region}",
                "images": listed,
            })
            for im in images:
                if str(im.get("ImageOwnerAlias", "")).lower() == "others":
                    findings.append({
                        "item": "shared image region check",
                        "evidence": ("image appears as a shared/other-owner "
                                     "image; confirm it is in the target "
                                     "region or copy it first"),
                        "source": "ticket evidence 000G2RJ03G",
                    })
                    break

    # Feasibility: Windows graphical desktop memory threshold.
    wants_gui = bool(args.desktop) and target_os == "windows"
    if wants_gui and memory_mib and memory_mib < WINDOWS_GUI_MIN_MEMORY_MIB:
        blockers.append(
            f"Graphical-desktop Windows images need >= "
            f"{WINDOWS_GUI_MIN_MEMORY_MIB // 1024} GiB memory; this instance "
            f"has {memory_mib} MiB, so the console hides them. Ask the "
            f"customer to upgrade the specification first (manual, and note "
            f"the campaign-price renewal risk). "
            f"{WINDOWS_GUI_NAME_HINT}")

    # Feasibility: availability signal.
    if not available:
        findings.append({
            "item": "resource availability",
            "evidence": ("DescribeAvailableResource returned nothing usable "
                         "or failed -- treat feasibility as UNCONFIRMED, not "
                         "as a hard denial"),
        })

    # Precondition: replacement needs a stopped instance.
    if status in ("Running", "STOPPED") or instance.get("Status") == "Running":
        findings.append({
            "item": "precondition",
            "evidence": ("The customer must STOP the instance before replacing "
                         "(manual action; this skill never stops it)."),
            "source": "ticket evidence 000GJRSGS0",
        })

    # Backup evidence (read-only snapshot check; nothing is created here).
    backup_info = backup_info or {}
    disk_id = str(backup_info.get("disk_id") or "")
    snap = backup_info.get("snapshot") or {}
    if disk_id:
        findings.append({
            "item": "system disk",
            "evidence": f"disk_id={disk_id}, size={backup_info.get('disk_size') or 'unknown'}GiB",
        })
    if not backup_info.get("query_ok", False) and disk_id:
        findings.append({
            "item": "snapshot check",
            "evidence": ("DescribeSnapshots failed -- snapshot freshness is "
                         "UNCONFIRMED; check the console Snapshot list before "
                         "relying on this report"),
        })
    elif snap.get("state") == "ok":
        age_days = snap.get("age_days")
        age_label = f" ({age_days} day(s) old)" if age_days is not None else ""
        findings.append({
            "item": "snapshot check",
            "evidence": (f"newest usable system-disk snapshot "
                         f"{snap.get('snapshot_id') or 'unknown'} created "
                         f"{snap.get('creation_time') or 'unknown'}"
                         f"{age_label}; {snap.get('count', 0)} snapshot(s) "
                         f"on record"),
        })
    elif snap.get("state") == "stale":
        blockers.append(
            f"Backup gap: the newest usable system-disk snapshot is "
            f"{snap.get('age_days')} day(s) old (threshold "
            f"{SNAPSHOT_MAX_AGE_DAYS}); create a fresh one in the console "
            f"before the replacement. This skill only reads snapshots, it "
            f"never creates one.")
    else:
        blockers.append(
            "Backup gap: no usable snapshot of the system disk"
            + (f" {disk_id}" if disk_id else "")
            + " was found. The replacement wipes the system disk "
              "irreversibly -- take one in the console first (console steps "
              "below). This skill never creates snapshots.")

    # Blocker triage from free-text symptom hints.
    if args.blocked_with:
        findings.append({
            "item": "reported blocker",
            "evidence": args.blocked_with,
        })

    return {
        "verdict": "blocked" if blockers else ("review" if not args.image_id
                                               and not args.image_name
                                               and not args.target_os
                                               else "proceed-with-checks"),
        "region": region,
        "instance_type": instance_type,
        "memory_mib": memory_mib,
        "current_os_type": cur_os,
        "authoritative_status": status,
        "public_ips": pub_ips,
        "security_groups": sgs,
        "account_uid_masked": _cli.mask_uid(uid) if uid else "",
        "findings": findings,
        "blockers": blockers,
        "backup": backup_info,
        "risk_checklist": [
            {"title": t, "detail": d, "source": s} for (t, d, s) in RISK_DISCLOSURES
        ],
        "console_steps": CONSOLE_REPLACE_ENTRY_STEPS,
        "console_snapshot_steps": CONSOLE_SNAPSHOT_STEPS,
        "guest_inventory_steps": guest_inventory_steps(),
        "post_replacement_checks": POST_REPLACEMENT_FIRST_CHECKS,
        "never_automated": NEVER_AUTOMATED_ACTIONS,
        "handoffs": [{"symptom": s, "destination": h} for (s, h) in HANDOFF_RULES],
        "mis_trigger_guard": MIS_TRIGGER_NOTE,
        "policy_notes": POLICY_NOTES,
        "docs": DOC_URLS,
    }


# ---------------------------------------------------------------------------
# Guest backup inventory (MANUAL: the customer runs these, nothing is
# dispatched -- this skill has no command channel into the guest)
# ---------------------------------------------------------------------------

def guest_inventory_steps() -> dict:
    """Return the read-only guest inventory commands as manual steps.

    Keys are os types; each entry lists the command and what it shows. The
    customer runs them in Workbench / the console terminal and pastes the
    output back.
    """
    return {
        "purpose": GUEST_INVENTORY_PURPOSE,
        "how": ("Run these read-only commands in the console terminal / "
                "Workbench on the instance and paste the output back; this "
                "skill never executes anything inside the guest."),
        "commands": {os_type: [f"{cmd}  -- {what}" for cmd, what in cmds]
                     for os_type, cmds in GUEST_MANUAL_COMMANDS.items()},
    }


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def render_report(args, result: dict, status: str) -> None:
    print("=" * 78)
    print(f" {SKILL_NAME}  --  OS-replacement risk check")
    print("=" * 78)
    print(f"Instance   : {args.instance_id}")
    print(f"Account    : {result.get('account_uid_masked') or 'unknown'} (masked)")
    print(f"Verdict    : {result.get('verdict')}")
    print("\nFindings")
    print("--------")
    for f in result.get("findings", []):
        print(f"- {f['item']}: {f['evidence']}")
        if f.get("images"):
            for im in f["images"]:
                print(f"    * {im}")
        if f.get("source"):
            print(f"    source: {f['source']}")
    if result.get("blockers"):
        print("\nBlockers / constraints")
        print("----------------------")
        for b in result["blockers"]:
            print(f"! {b}")
    print("\nRisk checklist (present all of these to the customer)")
    print("-------------------------------------------------------")
    for r in result.get("risk_checklist", []):
        print(f"- {r['title']}: {r['detail']}")
        print(f"    source: {r['source']}")
    print("\nSnapshot-first manual steps (customer creates it in the console)")
    print("-----------------------------------------------------------------")
    for s in result.get("console_snapshot_steps", []):
        print(f"- {s}")
    guest = result.get("guest_inventory_steps") or {}
    print("\nGuest backup inventory (MANUAL: customer runs, pastes output back)")
    print("-------------------------------------------------------------------")
    print(f"- purpose: {guest.get('purpose')}")
    print(f"- how: {guest.get('how')}")
    for os_type, cmds in (guest.get("commands") or {}).items():
        print(f"- {os_type}:")
        for c in cmds:
            print(f"    * {c}")
    print("\nManual replacement steps (customer performs; skill never does)")
    print("---------------------------------------------------------------")
    for s in result.get("console_steps", []):
        print(f"- {s}")
    print("\nPost-replacement first checks")
    print("-----------------------------")
    for s in result.get("post_replacement_checks", []):
        print(f"- {s}")
    print("\nNever automated (manual guidance only)")
    print("--------------------------------------")
    for s in result.get("never_automated", []):
        print(f"- {s}")
    print("\nHand off if the request is really about...")
    print("-------------------------------------------")
    for h in result.get("handoffs", []):
        print(f"- {h['symptom']} -> {h['destination']}")
    print(f"\nMis-trigger guard: {result.get('mis_trigger_guard')}")
    print("\nPolicy notes (low/medium confidence -- cite the source, do not "
          "present as official rule)")
    for p in result.get("policy_notes", []):
        print(f"- [{p['confidence']}] {p['rule']} (source: {p['source']}; "
              f"verify: {p['doc']})")
    print("\nDocs referenced")
    print("---------------")
    for k, u in result.get("docs", {}).items():
        print(f"- {k}: {u}")
    print("\nSummary")
    print("-------")
    print(f"What was checked : replacement feasibility and pre-replacement "
          f"risk for {args.instance_id} (read-only queries only).")
    if result.get("blockers"):
        print(f"Key finding      : {len(result['blockers'])} blocker(s); "
              f"verdict {result.get('verdict')}.")
    else:
        print("Key finding      : no hard blocker detected from the live "
              "queries; review the risk checklist and confirm with the "
              "official doc.")
    print("Next step        : present the risk checklist, have the customer "
          "take a fresh system-disk snapshot in the console, then hand over "
          "the manual replacement steps.")
    print()
    print(f"STATUS: {status}")
    print(f"NEXT_ACTION: {_next_action(result, status)}")


def _next_action(result: dict, status: str) -> str:
    if status == "FAIL":
        return "fix the reported input/permission problem and re-run the pre-check"
    if result.get("blockers"):
        return ("explain each blocker and its handoff; have the customer close "
                "the backup gap in the console before pushing the replacement")
    return ("present the risk checklist, have the customer take the snapshot "
            "in the console, then give the manual replacement steps")


# ---------------------------------------------------------------------------
# Entry
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="os_replace_risk_check.py",
        description="Alibaba Cloud ECS operating-system replacement "
                    "feasibility and risk pre-check (strictly read-only: "
                    "non-mutating queries plus manual customer steps).")
    p.add_argument("--instance-id", required=True,
                   help="ECS instance id, e.g. i-bp1xxxx")
    p.add_argument("--region", default=None,
                   help="region id; if omitted the pre-check sweeps known "
                        "regions")
    p.add_argument("--profile", default=None, help="aliyun CLI profile name")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    # pre-check target hints
    p.add_argument("--image-id", default=None, help="target image id (m-xxxx)")
    p.add_argument("--image-name", default=None, help="target image name hint")
    p.add_argument("--target-os", choices=["windows", "linux"], default=None,
                   help="target OS type the customer wants")
    p.add_argument("--desktop", action="store_true",
                   help="customer wants a graphical desktop (Windows)")
    p.add_argument("--blocked-with", default=None,
                   help="the console symptom the customer reported (verbatim)")
    return p


def run_precheck(args, profile: Optional[str]) -> tuple[dict, str]:
    uid = _cli.resolve_account_id(profile=profile)
    instance = resolve_region(args.instance_id, args.region, profile)
    if instance is None:
        return ({
            "verdict": "not-found",
            "findings": [{"item": "lookup",
                          "evidence": ("instance not found in the given region "
                                       "or any swept region")}],
            "blockers": ["instance not found: confirm the instance id and "
                         "region (wrong region also makes the console entry "
                         "disappear)"],
            "backup": {},
            "risk_checklist": [{"title": t, "detail": d, "source": s}
                               for (t, d, s) in RISK_DISCLOSURES],
            "console_steps": CONSOLE_REPLACE_ENTRY_STEPS,
            "console_snapshot_steps": CONSOLE_SNAPSHOT_STEPS,
            "guest_inventory_steps": guest_inventory_steps(),
            "post_replacement_checks": POST_REPLACEMENT_FIRST_CHECKS,
            "never_automated": NEVER_AUTOMATED_ACTIONS,
            "handoffs": [{"symptom": s, "destination": h} for (s, h) in HANDOFF_RULES],
            "mis_trigger_guard": MIS_TRIGGER_NOTE,
            "policy_notes": POLICY_NOTES,
            "docs": DOC_URLS,
        }, "FAIL")

    region = str(instance.get("RegionId") or args.region or "")
    itype = str(instance.get("InstanceType") or "")
    images: list[dict] = []
    if args.image_id or args.image_name or args.target_os:
        images = fetch_images(region, itype, args.image_id,
                              args.target_os, args.image_name, profile)
    status = fetch_status(region, args.instance_id, profile)
    available = fetch_availability(region, itype, profile)
    backup_info = collect_backup_info(region, args.instance_id, profile)
    status_out = "OK" if backup_info.get("query_ok") else "DEGRADED"
    return (analyze(args, instance, images, status, available, uid, backup_info),
            status_out)


def collect_backup_info(region: str, instance_id: str,
                        profile: Optional[str]) -> dict:
    """Read-only evidence for the snapshot-first policy.

    Locates the system disk and its existing snapshots; never creates,
    deletes or modifies anything.
    """
    disk = fetch_system_disk(region, instance_id, profile)
    if not disk:
        return {"disk_id": "", "query_ok": False}
    disk_id = str(disk.get("DiskId") or "")
    info: dict[str, Any] = {"disk_id": disk_id,
                            "disk_size": disk.get("Size"),
                            "query_ok": False, "snapshot": {}}
    if not disk_id:
        return info
    snapshots, query_ok = fetch_snapshots(region, disk_id, profile)
    info["query_ok"] = query_ok
    if query_ok:
        info["snapshot"] = snapshot_freshness(snapshots)
    return info


def _run_selftest() -> int:
    """Offline regression lock for the decision core. The whole analyze()
    matrix -- which tells a customer whether it is safe to wipe the system
    disk -- plus snapshot_freshness / infer_os_type / the argument validators
    previously had ZERO direct assertions (this module ran none at import).
    Pure functions only: no CLI, no credentials, no network. Run:
        python3 scripts/os_replace_risk_check.py --selftest"""
    from datetime import timedelta
    failures: list[str] = []

    def check(name: str, cond: bool) -> None:
        if not cond:
            failures.append(name)

    def ts(days_ago: float) -> str:
        t = datetime.now(timezone.utc) - timedelta(days=days_ago)
        return t.strftime("%Y-%m-%dT%H:%M:%SZ")

    def _ns(**kw):
        base = dict(region="cn-hangzhou", target_os=None, image_id=None,
                    image_name=None, desktop=False, blocked_with=None)
        base.update(kw)
        return argparse.Namespace(**base)

    WINDOWS = {
        "RegionId": "cn-hangzhou", "InstanceType": "ecs.g6.large",
        "Memory": 8192, "OSNameEn": "Windows Server 2022", "Status": "Running",
        "PublicIpAddress": {"IpAddress": ["47.0.0.1"]},
        "SecurityGroupIds": {"SecurityGroupId": ["sg-1"]},
    }

    # --- snapshot_freshness ------------------------------------------------
    check("fresh snapshot -> ok",
          snapshot_freshness([{"Status": "accomplished",
                               "CreationTime": ts(2), "SnapshotId": "s"}])["state"] == "ok")
    check("old snapshot -> stale",
          snapshot_freshness([{"Status": "accomplished",
                               "CreationTime": ts(SNAPSHOT_MAX_AGE_DAYS + 5),
                               "SnapshotId": "s"}])["state"] == "stale")
    check("only-progressing snapshot -> none (never counts a partial)",
          snapshot_freshness([{"Status": "progressing",
                               "CreationTime": ts(0)}])["state"] == "none")
    check("empty list -> none", snapshot_freshness([])["state"] == "none")
    check("newest is picked across mixed statuses",
          snapshot_freshness([{"Status": "accomplished", "CreationTime": ts(9),
                               "SnapshotId": "old"},
                              {"Status": "accomplished", "CreationTime": ts(1),
                               "SnapshotId": "new"},
                              {"Status": "accomplished", "CreationTime": ts(20),
                               "SnapshotId": "older"}])["snapshot_id"] == "new")
    check("unparseable creation time stays ok but age None (no false stale)",
          snapshot_freshness([{"Status": "accomplished", "CreationTime": "??"}])["age_days"] is None)

    # --- infer_os_type -----------------------------------------------------
    check("windows by name", infer_os_type({"OSNameEn": "Windows Server 2022"}) == "windows")
    check("linux by name", infer_os_type({"OSNameEn": "Alibaba Cloud Linux 3"}) == "linux")
    check("windows by image prefix fallback",
          infer_os_type({"ImageId": "win-2019", "OSNameEn": ""}) == "windows")
    check("unknown when no signal",
          infer_os_type({"OSNameEn": "Plan9", "ImageId": "m-x"}) == "unknown")

    # --- analyze: cross-type feasibility ----------------------------------
    cross = analyze(_ns(target_os="linux"), WINDOWS, [], "Running", True, "u")
    check("cross-type windows->linux is a blocker",
          cross["verdict"] == "blocked"
          and any("Cross-type" in b for b in cross["blockers"]))
    same = analyze(_ns(target_os="windows"), WINDOWS, [], "Running", True, "u")
    check("same-type is NOT a cross-type blocker",
          not any("Cross-type" in b for b in same["blockers"]))

    # --- analyze: image visibility ----------------------------------------
    notfound = analyze(_ns(image_id="m-missing"), WINDOWS, [], "Stopped", True, "u",
                       backup_info={"query_ok": True, "disk_id": "d",
                                    "snapshot": {"state": "ok", "age_days": 1}})
    check("target image not found -> blocked",
          notfound["verdict"] == "blocked"
          and any("not found" in b for b in notfound["blockers"]))

    # --- analyze: backup / snapshot evidence ------------------------------
    img = [{"ImageId": "m-x", "OSType": "windows", "Status": "Available",
            "ImageOwnerAlias": "system"}]
    nosnap = analyze(_ns(image_id="m-x"), WINDOWS, img, "Stopped", True, "u",
                     backup_info={"query_ok": True, "disk_id": "d-1",
                                  "snapshot": {"state": "none", "count": 0}})
    check("no usable snapshot -> backup-gap blocker (never says safe)",
          any("no usable snapshot" in b for b in nosnap["blockers"]))
    staleb = analyze(_ns(image_id="m-x"), WINDOWS, img, "Stopped", True, "u",
                     backup_info={"query_ok": True, "disk_id": "d-1",
                                  "snapshot": {"state": "stale", "age_days": 40}})
    check("stale snapshot -> backup-gap blocker",
          any("Backup gap" in b for b in staleb["blockers"]))
    clean = analyze(_ns(image_id="m-x"), WINDOWS, img, "Stopped", True, "u",
                    backup_info={"query_ok": True, "disk_id": "d-1",
                                 "snapshot": {"state": "ok", "age_days": 2,
                                              "snapshot_id": "s"}})
    check("fresh snapshot + same-type image -> proceed-with-checks",
          clean["verdict"] == "proceed-with-checks" and not clean["blockers"])
    degraded = analyze(_ns(image_id="m-x"), WINDOWS, img, "Stopped", True, "u",
                       backup_info={"query_ok": False, "disk_id": "d-1"})
    check("snapshot query failure -> UNCONFIRMED, not a false 'no backup'",
          any("UNCONFIRMED" in f["evidence"] for f in degraded["findings"]))

    # --- analyze: Windows GUI memory threshold ----------------------------
    small = dict(WINDOWS, Memory=1024)
    gui = analyze(_ns(image_id="m-x", desktop=True), small, img, "Stopped", True, "u",
                  backup_info={"query_ok": True, "disk_id": "d",
                               "snapshot": {"state": "ok", "age_days": 1}})
    check("under-gui-memory windows desktop -> blocker",
          any("Graphical-desktop" in b for b in gui["blockers"]))

    # --- analyze: status-sync finding -------------------------------------
    sync = analyze(_ns(target_os="windows"), dict(WINDOWS, Status="Running"),
                   [], "Stopped", True, "u")
    check("console/API status mismatch is surfaced",
          any(f["item"] == "status sync" for f in sync["findings"]))

    # --- validators --------------------------------------------------------
    for good in ("i-bp1f9q3m4wrr898eofyl",):
        try:
            check("valid instance id accepted",
                  validate_instance_id(good) == good)
        except ValueError:
            check("valid instance id accepted", False)
    for bad in ("i-; rm -rf /", "short", "inst-123"):
        try:
            validate_instance_id(bad)
            check(f"instance id {bad!r} rejected", False)
        except ValueError:
            check(f"instance id {bad!r} rejected", True)
    check("region None passes through (optional)", validate_region(None) is None)
    try:
        validate_region("CN;Hangzhou")
        check("bad region rejected", False)
    except ValueError:
        check("bad region rejected", True)
    check("image id None ok", validate_image_id(None) is None)

    print("=" * 72)
    print(" OFFLINE SELF-TEST -- os_replace_risk_check decision core")
    print("=" * 72)
    if failures:
        for name in failures:
            print("  FAILED:", name)
        print("\nSTATUS: FAIL")
        return 1
    print("  no failures across the decision-core checks.")
    print("\nSTATUS: OK")
    return 0


def main() -> int:
    if "--selftest" in sys.argv:
        return _run_selftest()
    parser = build_parser()
    args = parser.parse_args()
    try:
        args.instance_id = validate_instance_id(args.instance_id)
        args.region = validate_region(args.region)
        args.image_id = validate_image_id(args.image_id)
    except ValueError as e:
        print(f"[ERROR] {e}", file=sys.stderr)
        print("STATUS: FAIL")
        print("NEXT_ACTION: correct the invalid argument and re-run")
        return 2

    _cli.check_cli_available()

    result, status = run_precheck(args, args.profile)

    if args.json:
        # Machine-readable mode MUST emit ONLY the JSON object on stdout. The
        # status and the next-action hint are carried INSIDE the payload; the
        # human STATUS:/NEXT_ACTION: trailer belongs to the report path only,
        # otherwise appending it after the object breaks json.loads for the
        # aggregate harness adapter (Extra data at the closing brace).
        payload = {"skill": SKILL_NAME, "read_only": True,
                   "api_versions": API_VERSIONS, "status": status,
                   "next_action": _next_action(result, status),
                   "result": result}
        print(json.dumps(payload, indent=2, ensure_ascii=False, default=str))
    else:
        render_report(args, result, status)
    return 0 if status == "OK" else 1


if __name__ == "__main__":
    sys.exit(main())
