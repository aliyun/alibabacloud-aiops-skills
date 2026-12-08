#!/usr/bin/env python3
"""
shared_disk_check.py -- Single entry point of the ECS shared-disk guide
=======================================================================
SECURITY: This skill is strictly READ-ONLY. This script only invokes the
whitelisted read-only actions (ecs DescribeInstances / DescribeDisks /
DescribeSnapshots and sts GetCallerIdentity) through the shared _cli layer,
only against resources the user names (region / instance / disk / image),
and only after the Agent has read SKILL.md. It performs NO explicit
credential handling: authentication is resolved exclusively by the aliyun
CLI default credential chain. It NEVER executes any command inside customer
instances -- guest-side readings are always customer self-checks printed as
instructions.

Modes (subcommands):
  precheck     Multi-attach readiness pre-check: instance type family
               verdict, disk attribute review, image NVMe self-check list.
  disks        Cloud disk inventory with multi-attach / serial fields.
  serial-map   Cloud-side disk serial table + guest self-check template;
               with --guest-input <file> reconciles customer-pasted
               device/serial readings against the cloud side.
  snapshots    Read-only snapshot status check supporting the customer's
               own image-adaptation path (this skill never creates
               snapshots or images).

Every run ends with the output contract:
  Summary section + `STATUS: OK|DEGRADED|FAIL` + `NEXT_ACTION: ...`
Exit codes: 0 = a conclusion was produced (OK or DEGRADED), 1 = FAIL (no
usable conclusion), 2 = argparse usage error only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys

import _cli
from _constants import (
    BOUNDARY_HANDOFFS,
    DEFAULT_TIMEOUT,
    GUEST_SELF_CHECKS,
    HELP_DOCS,
    IMAGE_OS_FLOOR_NOTES,
    INSTANCE_FAMILY_KNOWLEDGE,
    MULTI_ATTACH_PREREQUISITES,
    SKILL_NAME,
)

# ---------------------------------------------------------------------------
# Input validation (strict regex + type checks; no shell is ever involved)
# ---------------------------------------------------------------------------

_REGION_RE = re.compile(r"^[a-z]{2}-[a-z0-9-]{2,64}$")
_INSTANCE_ID_RE = re.compile(r"^i-[a-z0-9]{6,32}$")
_DISK_ID_RE = re.compile(r"^d-[a-z0-9]{6,32}$")
_IMAGE_ID_RE = re.compile(r"^[A-Za-z0-9_.:/-]{4,256}$")
_INSTANCE_TYPE_RE = re.compile(r"^[A-Za-z0-9.\-]{4,64}$")


def validate_region(value: str) -> str:
    """Return the normalized region id or raise a usage error."""
    v = (value or "").strip()
    if not _REGION_RE.match(v):
        raise ValueError(
            f"invalid --region-id {value!r}: expected a lowercase region id "
            f"such as cn-hangzhou or ap-southeast-1")
    return v


def validate_instance_id(value: str) -> str:
    v = (value or "").strip()
    if not _INSTANCE_ID_RE.match(v):
        raise ValueError(
            f"invalid --instance-id {value!r}: expected the form i-xxxxxxxx")
    return v


def validate_disk_ids(value: str) -> list:
    ids = [p.strip() for p in (value or "").split(",") if p.strip()]
    for one in ids:
        if not _DISK_ID_RE.match(one):
            raise ValueError(
                f"invalid disk id {one!r} in --disk-ids: expected the form "
                f"d-xxxxxxxx (comma-separated list)")
    return ids


def validate_image_id(value: str) -> str:
    v = (value or "").strip()
    if not _IMAGE_ID_RE.match(v):
        raise ValueError(f"invalid --image-id {value!r}")
    return v


def validate_instance_type(value: str) -> str:
    v = (value or "").strip()
    if not _INSTANCE_TYPE_RE.match(v):
        raise ValueError(
            f"invalid --target-instance-type {value!r}: expected the form "
            f"ecs.r7se.4xlarge")
    return v


# Pure-function self-checks (normal / boundary / invalid).
assert validate_region("cn-hangzhou") == "cn-hangzhou"
assert validate_region("ap-southeast-1") == "ap-southeast-1"
for _bad in ("", "CN-HANGZHOU", "cn hangzhou", "x" * 80):
    try:
        validate_region(_bad)
        raise AssertionError("region validation accepted a bad value")
    except ValueError:
        pass
assert validate_instance_id("i-bp1xxxxxxxxxxxxxxxxx") == "i-bp1xxxxxxxxxxxxxxxxx"
try:
    validate_instance_id("i-!")
    raise AssertionError("instance-id validation accepted a bad value")
except ValueError:
    pass
assert validate_disk_ids("d-abc12345,d-def67890") == ["d-abc12345", "d-def67890"]
assert validate_disk_ids("") == []


# ---------------------------------------------------------------------------
# Knowledge evaluation (pure functions)
# ---------------------------------------------------------------------------

def parse_instance_family(instance_type: str) -> str:
    """Extract the instance family from an instance type name.

    'ecs.r7se.4xlarge' -> 'r7se'; 'r7se.4xlarge' -> 'r7se'; '' -> ''.
    """
    t = (instance_type or "").strip()
    if not t:
        return ""
    parts = [p for p in t.split(".") if p]
    if not parts:
        return ""
    if parts[0].lower() == "ecs" and len(parts) >= 3:
        return parts[1].lower()
    if len(parts) >= 2:
        return parts[0].lower()
    return parts[0].lower()


def evaluate_family(instance_type: str) -> dict:
    """Verdict for one instance type against the embedded family knowledge.

    verdict is one of SUPPORTED / NOT_SUPPORTED / UNKNOWN. UNKNOWN means the
    family is not in the evidence-backed table: the official multi-attach
    document must be consulted -- never guess.
    """
    family = parse_instance_family(instance_type)
    if not family:
        return {"family": "", "verdict": "UNKNOWN", "confidence": "none",
                "source": "no instance type supplied"}
    entry = INSTANCE_FAMILY_KNOWLEDGE.get(family)
    if entry is None:
        return {
            "family": family,
            "verdict": "UNKNOWN",
            "confidence": "none",
            "source": ("family not in the evidence-backed table; check the "
                       "official multi-attach document (see HELP_DOCS) -- "
                       "do not guess NVMe / multi-attach support"),
        }
    return {
        "family": family,
        "verdict": "SUPPORTED" if entry.get("multi_attach") else "NOT_SUPPORTED",
        "nvme": entry.get("nvme"),
        "confidence": entry.get("confidence", ""),
        "source": entry.get("source", ""),
    }


assert parse_instance_family("ecs.r7se.4xlarge") == "r7se"
assert parse_instance_family("ecs.c7.xlarge") == "c7"
assert parse_instance_family("r7se.4xlarge") == "r7se"
assert parse_instance_family("") == ""
assert parse_instance_family(None) == ""
assert evaluate_family("ecs.r7se.4xlarge")["verdict"] == "SUPPORTED"
assert evaluate_family("ecs.c7.xlarge")["verdict"] == "NOT_SUPPORTED"
assert evaluate_family("ecs.g6.large")["verdict"] == "UNKNOWN"
assert evaluate_family("")["verdict"] == "UNKNOWN"


# ---------------------------------------------------------------------------
# Guest-input parsing and serial reconciliation (pure functions)
# ---------------------------------------------------------------------------

def parse_guest_input(text: str) -> tuple:
    """Parse customer-pasted device/serial readings.

    Accepts lines of '<device> <serial>' separated by whitespace or commas;
    blank lines and '#' comments are skipped. Returns (pairs, rejected)
    where pairs is a list of {"device":..., "serial":...} and rejected lists
    the unparsable lines (reported honestly, never silently dropped).
    """
    pairs, rejected = [], []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        tokens = [t.strip().strip("'\"") for t in re.split(r"[,\s]+", line)]
        tokens = [t for t in tokens if t]
        if len(tokens) >= 2:
            pairs.append({"device": tokens[0], "serial": tokens[1]})
        else:
            rejected.append(line)
    return pairs, rejected


def extract_disk(disk: dict) -> dict:
    """Defensively project one DescribeDisks item onto the report fields.

    Missing keys stay None -- the report shows 'not present in response'
    instead of inventing values (response field availability must be
    treated as runtime evidence).
    """
    fields = ("DiskId", "DiskName", "Category", "PerformanceLevel", "Size",
              "Status", "Type", "MultiAttach", "Serial", "Device",
              "InstanceId", "ZoneId", "CreationTime", "Encrypted")
    row = {f: disk.get(f) for f in fields}
    attachments = disk.get("Attachments")
    normalized = None
    if isinstance(attachments, list):
        normalized = attachments
    elif isinstance(attachments, dict):
        for value in attachments.values():
            if isinstance(value, list):
                normalized = value
                break
    row["Attachments"] = normalized
    return row


def reconcile_serials(cloud_rows: list, guest_pairs: list) -> dict:
    """Match guest device/serial readings against cloud disk serials.

    Matching is by exact serial; a case-insensitive match is used as a
    labelled fallback. Every guest reading without a cloud match and every
    cloud disk never claimed by a guest reading is reported -- unmatched
    items are the dangerous ones on a shared disk.
    """
    cloud_by_serial = {}
    for row in cloud_rows:
        serial = row.get("Serial")
        if serial:
            cloud_by_serial[str(serial)] = row
    ci_lookup = {k.casefold(): v for k, v in cloud_by_serial.items()}

    matched, unmatched_guest = [], []
    claimed = set()
    for pair in guest_pairs:
        serial = str(pair.get("serial") or "")
        row = cloud_by_serial.get(serial)
        how = "exact"
        if row is None and serial:
            row = ci_lookup.get(serial.casefold())
            how = "case-insensitive"
        if row is not None:
            claimed.add(str(row.get("Serial")))
            matched.append({**pair, "disk": row, "match": how})
        else:
            unmatched_guest.append(pair)
    unclaimed_cloud = [r for r in cloud_rows
                       if r.get("Serial") and str(r.get("Serial")) not in claimed]
    return {
        "matched": matched,
        "unmatched_guest_readings": unmatched_guest,
        "unclaimed_cloud_disks": unclaimed_cloud,
        "matched_count": len(matched),
    }


assert parse_guest_input("/dev/nvme0n1 serial-a\n/dev/nvme1n1,serial-b\n") == (
    [{"device": "/dev/nvme0n1", "serial": "serial-a"},
     {"device": "/dev/nvme1n1", "serial": "serial-b"}], [])
assert parse_guest_input("# comment\n\nbroken-line-only\n")[1] == ["broken-line-only"]
assert parse_guest_input("") == ([], [])
_rows = [{"Serial": "s-1", "DiskId": "d-a"}, {"Serial": "s-2", "DiskId": "d-b"}]
_res = reconcile_serials(_rows, [{"device": "/dev/nvme0n1", "serial": "S-1"}])
assert _res["matched_count"] == 1 and _res["matched"][0]["match"] == "case-insensitive"
assert [r["DiskId"] for r in _res["unclaimed_cloud_disks"]] == ["d-b"]
assert reconcile_serials([], [{"device": "/dev/x", "serial": "s"}])[
    "unmatched_guest_readings"] == [{"device": "/dev/x", "serial": "s"}]
assert extract_disk({"DiskId": "d-1"})["Serial"] is None
assert extract_disk({"Attachments": {"Attachment": [{"InstanceId": "i-1"}]}})[
    "Attachments"] == [{"InstanceId": "i-1"}]


# ---------------------------------------------------------------------------
# Cloud-side fetch helpers (read-only, degradation-tolerant)
# ---------------------------------------------------------------------------

class Report:
    """Collects report lines, a degradation log and the final status."""

    def __init__(self, mode: str, region: str, uid: str):
        self.mode = mode
        self.region = region
        self.uid = uid
        self.lines: list[str] = []
        self.degradations: list[dict] = []
        self.failed_core = False

    def say(self, text: str = "") -> None:
        self.lines.append(text)

    def warn(self, step: str, err: _cli.CliError, kind: str) -> None:
        guidance = {
            "permission": ("the credential lacks the RAM action for this "
                           "step (NoPermission / ImplicitDeny) -- grant it "
                           "per references/ram-policies.md and re-run"),
            "credential": ("the aliyun CLI credential chain is not usable -- "
                           "run `aliyun configure`; never pass AK/SK manually"),
            "parameter": ("a request parameter was rejected -- check the "
                          "supplied identifiers and re-run"),
            "notfound": ("the resource was not found in this region/account "
                         "-- verify the id and region (empty is a valid "
                         "finding; never react to it with a write)"),
            "transient": ("transient failure after retries -- re-run later"),
        }.get(kind, "unexpected error -- record it and continue")
        message = f"[WARN] {step}: {err}"
        print(message, file=sys.stderr)
        print(message)
        self.degradations.append({
            "step": step, "kind": kind, "error": str(err),
            "guidance": guidance,
        })

    def note_field_gap(self, step: str, detail: str) -> None:
        message = f"[WARN] {step}: {detail}"
        print(message, file=sys.stderr)
        print(message)
        self.degradations.append({
            "step": step, "kind": "field-gap", "error": detail,
            "guidance": ("treat the field as unverified; confirm in the ECS "
                         "console instead of inventing a value"),
        })

    @property
    def status(self) -> str:
        if self.failed_core:
            return "FAIL"
        return "DEGRADED" if self.degradations else "OK"


def fetch_instances(report: Report, region: str, instance_id: str | None,
                    profile: str | None) -> list | None:
    params: dict = {"RegionId": region}
    if instance_id:
        params["InstanceIds"] = json.dumps([instance_id])
    try:
        rows = _cli.paginate_pages(
            "ecs", "DescribeInstances", params, ["Instances", "Instance"],
            region=region, profile=profile, timeout=DEFAULT_TIMEOUT)
        if instance_id:
            # The requested id is re-checked client-side: a response naming other
            # instances is reported as not found rather than diagnosed as this one.
            rows = [row for row in rows
                    if str(row.get("InstanceId") or "") == str(instance_id)]
        return rows
    except _cli.CliError as e:
        report.warn("ecs DescribeInstances", e, _cli.classify_error(e))
        return None


def fetch_disks(report: Report, region: str, instance_id: str | None,
                disk_ids: list | None, multi_attach_only: bool,
                profile: str | None) -> list | None:
    params: dict = {"RegionId": region}
    if instance_id:
        params["InstanceId"] = instance_id
    if disk_ids:
        params["DiskIds"] = json.dumps(disk_ids)
    if multi_attach_only:
        try:
            return _cli.paginate_pages(
                "ecs", "DescribeDisks", {**params, "MultiAttach": "Enabled"},
                ["Disks", "Disk"], region=region, profile=profile,
                timeout=DEFAULT_TIMEOUT)
        except _cli.CliError as e:
            kind = _cli.classify_error(e)
            if kind == "parameter":
                # The MultiAttach request filter was rejected: degrade to the
                # unfiltered query and keep the filter client-side.
                report.note_field_gap(
                    "ecs DescribeDisks",
                    "MultiAttach request filter rejected "
                    f"({e.code or kind}); continuing without the filter and "
                    "filtering client-side on the response field")
                rows = _fetch_disks_plain(report, region, params, profile)
                if rows is None:
                    return None
                return [r for r in rows
                        if str(r.get("MultiAttach") or "").lower()
                        in ("enabled", "true")]
            report.warn("ecs DescribeDisks", e, kind)
            return None
    return _fetch_disks_plain(report, region, params, profile)


def _fetch_disks_plain(report: Report, region: str, params: dict,
                       profile: str | None) -> list | None:
    try:
        return _cli.paginate_pages(
            "ecs", "DescribeDisks", params, ["Disks", "Disk"],
            region=region, profile=profile, timeout=DEFAULT_TIMEOUT)
    except _cli.CliError as e:
        report.warn("ecs DescribeDisks", e, _cli.classify_error(e))
        return None


def fetch_snapshots(report: Report, region: str, instance_id: str | None,
                    disk_id: str | None, profile: str | None) -> list | None:
    params: dict = {"RegionId": region}
    if instance_id:
        params["InstanceId"] = instance_id
    if disk_id:
        params["DiskId"] = disk_id
    try:
        return _cli.paginate_pages(
            "ecs", "DescribeSnapshots", params, ["Snapshots", "Snapshot"],
            region=region, profile=profile, timeout=DEFAULT_TIMEOUT)
    except _cli.CliError as e:
        report.warn("ecs DescribeSnapshots", e, _cli.classify_error(e))
        return None


# ---------------------------------------------------------------------------
# Rendering helpers
# ---------------------------------------------------------------------------

def _fmt(value) -> str:
    if value is None:
        return "not-present"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def render_disk_table(rows: list) -> list:
    cols = ("DiskId", "Type", "Category", "PerformanceLevel", "Size",
            "Status", "MultiAttach", "Serial", "Device", "InstanceId")
    out = ["  " + " | ".join(cols), "  " + "-" * 118]
    for row in rows:
        out.append("  " + " | ".join(_fmt(row.get(c)) for c in cols))
    attached = []
    for row in rows:
        att = row.get("Attachments")
        if isinstance(att, list) and att:
            names = ", ".join(str(a.get("InstanceId") or "?") for a in att
                              if isinstance(a, dict))
            attached.append(f"  {_fmt(row.get('DiskId'))}: attached to "
                            f"[{names}]")
    if attached:
        out.append("  Attachments (from the API response):")
        out.extend(attached)
    elif rows:
        out.append("  Attachments field: not present in the API response "
                   "(verify attach relations in the ECS console; never "
                   "invent them)")
    return out


def print_guest_selfchecks(report: Report) -> None:
    report.say("")
    report.say("Customer self-check commands (read-only in the guest).")
    report.say("This skill NEVER executes them -- they are not on the approved")
    report.say("low-risk command whitelist. Ask the customer to run each one")
    report.say("in the instance and paste the readings back:")
    for chk in GUEST_SELF_CHECKS:
        report.say(f"  [{chk['id']}] purpose: {chk['purpose']}")
        report.say(f"    command : {chk['command']}")
        report.say(f"    expected: {chk['expected']}")
    report.say("Details and expected-output samples: "
               "references/nvme-image-check.md and "
               "references/disk-serial-mapping.md")


def finish(report: Report, summary: str, next_action: str,
           as_json: bool, payload: dict) -> int:
    """Emit the output contract and return the process exit code."""
    status = report.status
    if as_json:
        payload.update({
            "skill": SKILL_NAME,
            "mode": report.mode,
            "region": report.region,
            "account_uid": report.uid or None,
            "uid_source": ("auto-derived via sts get-caller-identity"
                           if report.uid else "unresolved"),
            "degradation_log": report.degradations,
            "status": status,
            "next_action": next_action,
        })
        print(json.dumps(payload, indent=2, ensure_ascii=True))
    else:
        for line in report.lines:
            print(line)
        if report.degradations:
            print("")
            print("Graceful Degradation Log")
            print("------------------------")
            for item in report.degradations:
                print(f"  - step    : {item['step']}")
                print(f"    kind    : {item['kind']}")
                print(f"    error   : {item['error']}")
                print(f"    guidance: {item['guidance']}")
        print("")
        print("Summary")
        print("-------")
        for line in summary.splitlines():
            print(line)
    print("")
    print(f"STATUS: {status}")
    print(f"NEXT_ACTION: {next_action}")
    return 1 if status == "FAIL" else 0


# ---------------------------------------------------------------------------
# Mode: precheck
# ---------------------------------------------------------------------------

def cmd_precheck(args: argparse.Namespace) -> int:
    region = validate_region(args.region_id)
    instance_id = validate_instance_id(args.instance_id) if args.instance_id else None
    image_id = validate_image_id(args.image_id) if args.image_id else None
    disk_ids = validate_disk_ids(args.disk_ids) if args.disk_ids else None
    target_type = (validate_instance_type(args.target_instance_type)
                   if args.target_instance_type else None)
    if not instance_id and not image_id and not disk_ids and not target_type:
        print("[ERROR] precheck needs at least one locator: --instance-id, "
              "--image-id, --disk-ids or --target-instance-type",
              file=sys.stderr)
        return 2

    uid = _cli.resolve_account_id(region=region, profile=args.profile)
    if not uid:
        print("[WARN] sts get-caller-identity did not resolve the account "
              "UID; continuing without the traceability label",
              file=sys.stderr)
    report = Report("precheck", region, uid)
    report.say("=" * 78)
    report.say("ECS shared-disk (multi-attach) readiness pre-check -- READ-ONLY")
    report.say("=" * 78)
    report.say(f"Region      : {region} (user-provided, required)")
    report.say(f"Account UID : {uid or 'unresolved'} "
               f"(auto-derived via sts get-caller-identity)")

    instances = None
    instance = None
    if instance_id:
        instances = fetch_instances(report, region, instance_id, args.profile)
        if instances is None:
            report.failed_core = not bool(target_type)
        elif not instances:
            report.note_field_gap(
                "ecs DescribeInstances",
                f"instance {instance_id} not found in {region} under the "
                "current credential (empty is a valid finding; the resource "
                "may live in another region or account)")
        else:
            instance = instances[0]

    current_type = (instance or {}).get("InstanceType") or ""
    current_image = (instance or {}).get("ImageId") or image_id or ""
    if instance:
        report.say("")
        report.say(f"Instance    : {instance_id}")
        report.say(f"  InstanceType : {_fmt(instance.get('InstanceType'))}")
        report.say(f"  ImageId      : {_fmt(instance.get('ImageId'))}")
        report.say(f"  OSName       : {_fmt(instance.get('OSName'))}")
        report.say(f"  ZoneId       : {_fmt(instance.get('ZoneId'))}")
        report.say(f"  Status       : {_fmt(instance.get('Status'))}")

    verdicts = {}
    for label, itype in (("current", current_type), ("target", target_type)):
        if itype:
            verdicts[label] = evaluate_family(itype)

    checklist = []
    report.say("")
    report.say("Prerequisite checklist (multi-attach condition chain)")
    for prereq in MULTI_ATTACH_PREREQUISITES:
        pid = prereq["id"]
        verdict, detail = "INFO", prereq["condition"]
        if pid == "instance-type-nvme":
            shown = []
            for label, verdict_item in verdicts.items():
                shown.append(f"{label}={verdict_item['verdict']} "
                             f"(family {verdict_item['family'] or 'n/a'}, "
                             f"confidence {verdict_item['confidence']})")
            if verdicts:
                worst = ("NOT_SUPPORTED"
                         if any(v["verdict"] == "NOT_SUPPORTED"
                                for v in verdicts.values())
                         else "UNKNOWN"
                         if any(v["verdict"] == "UNKNOWN"
                                for v in verdicts.values())
                         else "PASS")
                verdict = worst
                detail = ("; ".join(shown) +
                          " | evidence: " +
                          "; ".join(v["source"] for v in verdicts.values()))
                if worst == "UNKNOWN":
                    detail += (" | consult the official multi-attach document: "
                               + HELP_DOCS["multi_attach"])
            else:
                verdict = "SKIP"
                detail += " (no instance type supplied or resolved)"
            checklist.append({"id": pid, "verdict": verdict, "detail": detail})
        elif pid == "image-nvme-driver":
            verdict = "CUSTOMER-CHECK"
            detail = (prereq["condition"] +
                      " | not visible through the read-only cloud APIs of "
                      "this skill; run the customer self-check commands "
                      "below and reconcile the readings (reference: "
                      "references/nvme-image-check.md; official adaptation "
                      "guide: " + HELP_DOCS["nvme_image_adaptation"] + ")")
            checklist.append({"id": pid, "verdict": verdict, "detail": detail})
        elif pid == "image-os-floor":
            if target_type:
                verdict = "WARN"
                detail = IMAGE_OS_FLOOR_NOTES
            else:
                verdict = "SKIP"
                detail = ("only relevant when changing to a target family; "
                          "re-run with --target-instance-type to evaluate")
            checklist.append({"id": pid, "verdict": verdict, "detail": detail})
        elif pid == "disk-multi-attach-attribute":
            checklist.append(None)  # filled after the disk query below
        else:
            checklist.append({"id": pid, "verdict": "INFO",
                              "detail": prereq["condition"]})

    disks = None
    if instance_id or disk_ids:
        disks = fetch_disks(report, region, instance_id, disk_ids, False,
                            args.profile)
    disk_rows = [extract_disk(d) for d in (disks or [])]
    gap_noted = False
    for row in disk_rows:
        if row.get("MultiAttach") is None and not gap_noted:
            report.note_field_gap(
                "ecs DescribeDisks",
                "the MultiAttach field is not present in this response; "
                "multi-attach attributes must be confirmed in the ECS "
                "console (do not conclude 'not multi-attach' from absence)")
            gap_noted = True
    disk_prereq_index = checklist.index(None)
    if disks is None and instance_id:
        checklist[disk_prereq_index] = {
            "id": "disk-multi-attach-attribute", "verdict": "DEGRADED",
            "detail": "disk query failed; see the degradation log"}
    elif disk_rows:
        enabled = [r for r in disk_rows
                   if str(r.get("MultiAttach") or "").lower()
                   in ("enabled", "true")]
        checklist[disk_prereq_index] = {
            "id": "disk-multi-attach-attribute",
            "verdict": "PASS" if enabled else "CHECK",
            "detail": (f"{len(disk_rows)} disk(s) attached; "
                       f"{len(enabled)} carry MultiAttach=Enabled; "
                       "categories: "
                       + ", ".join(sorted({_fmt(r.get('Category')) + "/"
                                           + _fmt(r.get('PerformanceLevel'))
                                           for r in disk_rows}))
                       + " | enabling the attribute is a mutating operation "
                         "-- out of scope, manual console steps only")}
    else:
        checklist[disk_prereq_index] = {
            "id": "disk-multi-attach-attribute", "verdict": "SKIP",
            "detail": ("no disk locator supplied (re-run the disks mode with "
                       "--instance-id or --disk-ids)")}

    for item in checklist:
        report.say(f"  [{item['verdict']}] {item['id']}: {item['detail']}")

    if disk_rows:
        report.say("")
        report.say(f"Disks visible for the locator (DescribeDisks, {len(disk_rows)}):")
        report.lines.extend(render_disk_table(disk_rows))

    print_guest_selfchecks(report)

    report.say("")
    report.say("Boundary reminders (handoff, never execute here):")
    for handoff in BOUNDARY_HANDOFFS:
        report.say(f"  - {handoff['symptom']} -> {handoff['handoff']}")

    not_supported = [v for v in verdicts.values()
                     if v["verdict"] == "NOT_SUPPORTED"]
    unknown = [v for v in verdicts.values() if v["verdict"] == "UNKNOWN"]
    summary_lines = [
        f"What was checked : multi-attach prerequisites for region {region}"
        + (f", instance {instance_id}" if instance_id else "")
        + (f", target type {target_type}" if target_type else "") + ".",
        f"Key findings     : instance-type verdicts "
        f"{ {k: v['verdict'] for k, v in verdicts.items()} or 'n/a' }; "
        f"image NVMe driver/attribute is ALWAYS a customer self-check "
        f"(not visible to read-only cloud APIs); disk multi-attach "
        f"attributes echoed from DescribeDisks as-is.",
        "Caveats          : family knowledge marked ticket-derived must be "
        "presented with a manual-review caveat; UNKNOWN families require "
        "the official multi-attach document.",
    ]
    if not_supported:
        summary_lines.append(
            "Conclusion       : at least one evaluated instance type does "
            "NOT support multi-attach per the evidence table; explain the "
            "NVMe dependency and hand the configuration change to the "
            "customer (manual guidance only).")
    elif unknown:
        summary_lines.append(
            "Conclusion       : at least one instance-type family is "
            "UNKNOWN to the evidence table; verify against the official "
            "multi-attach document before advising a purchase.")
    else:
        summary_lines.append(
            "Conclusion       : evaluated instance types support "
            "multi-attach per the evidence table; the remaining gate is the "
            "image NVMe self-check plus disk attributes.")
    next_action = ("send the customer the NVMe self-check commands above, "
                   "then re-run this precheck with the pasted readings for "
                   "reconciliation; use serial-map after attaching")
    return finish(report, "\n".join(summary_lines), next_action, args.json,
                  {"checklist": checklist,
                   "instance_type_verdicts": verdicts,
                   "instance": ({k: instance.get(k) for k in
                                 ("InstanceId", "InstanceType", "ImageId",
                                  "OSName", "ZoneId", "Status")}
                                if instance else None),
                   "disks": disk_rows})


# ---------------------------------------------------------------------------
# Mode: disks
# ---------------------------------------------------------------------------

def cmd_disks(args: argparse.Namespace) -> int:
    region = validate_region(args.region_id)
    instance_id = validate_instance_id(args.instance_id) if args.instance_id else None
    disk_ids = validate_disk_ids(args.disk_ids) if args.disk_ids else None
    if not instance_id and not disk_ids:
        print("[ERROR] disks mode needs a locator: --instance-id or "
              "--disk-ids (region-wide listing without a locator is "
              "intentionally not offered; narrow the scope first)",
              file=sys.stderr)
        return 2

    uid = _cli.resolve_account_id(region=region, profile=args.profile)
    report = Report("disks", region, uid)
    report.say("=" * 78)
    report.say("ECS cloud-disk inventory (multi-attach view) -- READ-ONLY")
    report.say("=" * 78)
    report.say(f"Region      : {region} (user-provided, required)")
    report.say(f"Account UID : {uid or 'unresolved'} "
               f"(auto-derived via sts get-caller-identity)")

    disks = fetch_disks(report, region, instance_id, disk_ids,
                        args.multi_attach_only, args.profile)
    if disks is None:
        report.failed_core = True
        return finish(
            report,
            "What was checked : disk inventory query.\n"
            "Key findings     : the DescribeDisks query failed; no disk "
            "data is available (see the degradation log).\n"
            "Conclusion       : no usable conclusion; fix the reported "
            "cause (permission / parameter / transient) and re-run.",
            "resolve the degradation-log cause, then re-run the disks mode",
            args.json, {"disks": []})

    rows = [extract_disk(d) for d in disks]
    gap = any(r.get("MultiAttach") is None for r in rows)
    if gap:
        report.note_field_gap(
            "ecs DescribeDisks",
            "MultiAttach field not present on at least one row; echo the "
            "response as-is and confirm attributes in the ECS console")
    report.say("")
    report.say(f"Disks returned: {len(rows)}")
    report.lines.extend(render_disk_table(rows))
    enabled = [r for r in rows
               if str(r.get("MultiAttach") or "").lower()
               in ("enabled", "true")]
    report.say("")
    report.say(f"MultiAttach=Enabled rows: {len(enabled)}")
    for row in enabled:
        report.say(f"  - {_fmt(row.get('DiskId'))} "
                   f"({_fmt(row.get('Category'))}/"
                   f"{_fmt(row.get('PerformanceLevel'))}, "
                   f"{_fmt(row.get('Size'))} GiB)")
    if not rows:
        report.say("  (empty result: no disk matches this locator in this "
                   "region/account -- a valid finding, never react with a "
                   "write)")

    summary = (
        f"What was checked : DescribeDisks for region {region}"
        + (f", instance {instance_id}" if instance_id else "")
        + (f", disk ids {disk_ids}" if disk_ids else "")
        + (", filtered to MultiAttach=Enabled" if args.multi_attach_only else "")
        + ".\n"
        f"Key findings     : {len(rows)} disk(s); {len(enabled)} with "
        f"MultiAttach=Enabled; serials echoed for reconciliation.\n"
        "Conclusion       : values are echoed from the API response only; "
        "absent fields are marked not-present and must be confirmed in the "
        "console."
    )
    next_action = ("run serial-map with the same locator to produce the "
                   "guest-side reconciliation template"
                   if rows else
                   "verify the locator/region with the customer; an empty "
                   "result is a valid finding")
    return finish(report, summary, next_action, args.json,
                  {"disks": rows, "multi_attach_enabled_count": len(enabled)})


# ---------------------------------------------------------------------------
# Mode: serial-map
# ---------------------------------------------------------------------------

def cmd_serial_map(args: argparse.Namespace) -> int:
    region = validate_region(args.region_id)
    instance_id = validate_instance_id(args.instance_id) if args.instance_id else None
    disk_ids = validate_disk_ids(args.disk_ids) if args.disk_ids else None
    if not instance_id and not disk_ids:
        print("[ERROR] serial-map needs a locator: --instance-id or "
              "--disk-ids", file=sys.stderr)
        return 2

    uid = _cli.resolve_account_id(region=region, profile=args.profile)
    report = Report("serial-map", region, uid)
    report.say("=" * 78)
    report.say("Shared-disk device/serial reconciliation -- READ-ONLY")
    report.say("=" * 78)
    report.say(f"Region      : {region} (user-provided, required)")
    report.say(f"Account UID : {uid or 'unresolved'} "
               f"(auto-derived via sts get-caller-identity)")

    disks = fetch_disks(report, region, instance_id, disk_ids, False,
                        args.profile)
    if disks is None:
        report.failed_core = True
        return finish(
            report,
            "What was checked : cloud-side disk serials.\n"
            "Key findings     : the DescribeDisks query failed; no "
            "reconciliation is possible.\n"
            "Conclusion       : no usable conclusion; fix the reported "
            "cause and re-run.",
            "resolve the degradation-log cause, then re-run serial-map",
            args.json, {"cloud_disks": []})

    rows = [extract_disk(d) for d in disks]
    missing_serial = [r for r in rows if not r.get("Serial")]
    if missing_serial:
        report.note_field_gap(
            "ecs DescribeDisks",
            f"{len(missing_serial)} disk row(s) carry no Serial field in "
            "this response; reconciliation for those disks must fall back "
            "to size + console verification")
    report.say("")
    report.say("Cloud side (DescribeDisks): serial <-> disk table")
    report.lines.extend(render_disk_table(rows))

    report.say("")
    report.say("Guest side: ask the customer to run, ON EVERY instance that")
    report.say("mounts the shared disk, and paste the readings back:")
    report.say("  fdisk -l")
    report.say("  udevadm info --query=all --name=<DEVICE> | grep ID_SERIAL")
    report.say("Paste-back template (one line per device):")
    report.say("  # device serial")
    report.say("  /dev/nvme0n1 <serial-of-nvme0n1>")
    report.say("  /dev/nvme1n1 <serial-of-nvme1n1>")
    report.say("SAFETY: on a shared disk, initializing or formatting the "
               "wrong device is a data-safety incident. No partitioning, "
               "formatting or raw-device handover may start before every "
               "device is matched to exactly one cloud disk serial.")

    reconciliation = None
    if args.guest_input:
        try:
            with open(args.guest_input, encoding="utf-8") as fh:
                text = fh.read()
        except OSError as e:
            report.note_field_gap(
                "guest-input",
                f"cannot read {args.guest_input} ({e}); the cloud-side table "
                "still stands alone")
            text = ""
        pairs, rejected = parse_guest_input(text)
        for bad in rejected:
            report.note_field_gap("guest-input",
                                  f"unparsable line ignored: {bad!r}")
        if pairs:
            reconciliation = reconcile_serials(rows, pairs)
            report.say("")
            report.say(f"Reconciliation ({args.guest_input}):")
            for m in reconciliation["matched"]:
                disk = m["disk"]
                report.say(
                    f"  MATCH ({m['match']}): {m['device']} serial "
                    f"{m['serial']} -> {_fmt(disk.get('DiskId'))} "
                    f"({_fmt(disk.get('Category'))}, "
                    f"{_fmt(disk.get('Size'))} GiB)")
            for u in reconciliation["unmatched_guest_readings"]:
                report.say(f"  UNMATCHED guest reading: {u['device']} "
                           f"serial {u['serial']} -- no cloud disk carries "
                           f"this serial; verify the paste and the region")
            for c in reconciliation["unclaimed_cloud_disks"]:
                report.say(f"  UNCLAIMED cloud disk: {_fmt(c.get('DiskId'))} "
                           f"serial {_fmt(c.get('Serial'))} -- no guest "
                           f"device claimed it; the customer may have "
                           f"missed a device or an instance")
        elif not rejected:
            report.note_field_gap("guest-input",
                                  "the guest-input file contains no "
                                  "device/serial pairs")

    summary = (
        f"What was checked : cloud-side serials of {len(rows)} disk(s) in "
        f"{region}" + (f" for instance {instance_id}" if instance_id else "")
        + ".\n"
        + (f"Key findings     : {reconciliation['matched_count']} matched, "
           f"{len(reconciliation['unmatched_guest_readings'])} unmatched "
           f"guest reading(s), "
           f"{len(reconciliation['unclaimed_cloud_disks'])} unclaimed cloud "
           f"disk(s).\n" if reconciliation else
           "Key findings     : no guest readings supplied yet; the "
           "self-check template above was printed for the customer.\n")
        + "Conclusion       : serial matching is the only safe basis for "
        "device identification on shared disks (device order is not "
        "guaranteed); size is corroboration only."
    )
    next_action = ("customer pastes the filled template back; re-run with "
                   "--guest-input <file> to reconcile"
                   if reconciliation is None else
                   "resolve every UNMATCHED/UNCLAIMED line with the customer "
                   "before any initialization; then hand over the "
                   "initialization/cluster-file-system docs as manual "
                   "guidance")
    return finish(report, summary, next_action, args.json,
                  {"cloud_disks": rows, "reconciliation": reconciliation})


# ---------------------------------------------------------------------------
# Mode: snapshots
# ---------------------------------------------------------------------------

def cmd_snapshots(args: argparse.Namespace) -> int:
    region = validate_region(args.region_id)
    instance_id = validate_instance_id(args.instance_id) if args.instance_id else None
    disk_ids = validate_disk_ids(args.disk_ids) if args.disk_ids else None
    disk_id = disk_ids[0] if disk_ids else None
    if not instance_id and not disk_id:
        print("[ERROR] snapshots mode needs a locator: --instance-id or "
              "--disk-ids (the first disk id is used)", file=sys.stderr)
        return 2

    uid = _cli.resolve_account_id(region=region, profile=args.profile)
    report = Report("snapshots", region, uid)
    report.say("=" * 78)
    report.say("Snapshot status check (read-only) -- supports the customer's "
               "own image-adaptation path")
    report.say("=" * 78)
    report.say(f"Region      : {region} (user-provided, required)")
    report.say(f"Account UID : {uid or 'unresolved'} "
               f"(auto-derived via sts get-caller-identity)")
    report.say("NOTE: this skill NEVER creates snapshots or images; it only "
               "reports the status of existing snapshots so the customer can "
               "decide whether a fresh one is needed before their own image "
               "work.")

    snaps = fetch_snapshots(report, region, instance_id, disk_id, args.profile)
    if snaps is None:
        report.failed_core = True
        return finish(
            report,
            "What was checked : snapshot status query.\n"
            "Key findings     : the DescribeSnapshots query failed.\n"
            "Conclusion       : no usable conclusion; fix the reported "
            "cause and re-run.",
            "resolve the degradation-log cause, then re-run snapshots",
            args.json, {"snapshots": []})

    cols = ("SnapshotId", "SnapshotName", "Status", "Progress",
            "SourceDiskId", "SourceDiskSize", "SourceDiskType",
            "SnapshotType", "Usage", "CreationTime")
    report.say("")
    report.say(f"Snapshots returned: {len(snaps)}")
    report.say("  " + " | ".join(cols))
    report.say("  " + "-" * 118)
    projected = []
    for snap in snaps:
        row = {c: snap.get(c) for c in cols}
        projected.append(row)
        report.say("  " + " | ".join(_fmt(row.get(c)) for c in cols))
    if not snaps:
        report.say("  (empty result: no snapshot exists for this locator "
                   "yet -- a valid finding; the customer creates one "
                   "themselves before image work, never this skill)")

    summary = (
        f"What was checked : DescribeSnapshots for region {region}"
        + (f", instance {instance_id}" if instance_id else "")
        + (f", disk {disk_id}" if disk_id else "") + ".\n"
        f"Key findings     : {len(snaps)} snapshot(s); statuses echoed "
        f"verbatim.\n"
        "Conclusion       : read-only status view only; creating the "
        "prerequisite snapshot and any image operation remain customer "
        "actions (official NVMe image adaptation guide: "
        + HELP_DOCS["nvme_image_adaptation"] + ")."
    )
    next_action = ("if no usable snapshot exists, give the customer the "
                   "manual snapshot + image-adaptation steps from "
                   "references/nvme-image-check.md; re-check here after "
                   "they run them" if snaps is not None else "re-run")
    return finish(report, summary, next_action, args.json,
                  {"snapshots": projected})


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="shared_disk_check.py",
        description=("Read-only ECS shared-disk (multi-attach) evidence "
                     "collection: readiness precheck, disk inventory, "
                     "serial reconciliation template, snapshot status. "
                     "Never mutates any resource; never executes guest "
                     "commands."),
    )
    sub = parser.add_subparsers(dest="mode", required=True)

    def add_common(p: argparse.ArgumentParser, locator_required: bool = False):
        p.add_argument("--region-id", required=True,
                       help="Region id, e.g. cn-hangzhou (required)")
        p.add_argument("--instance-id", default=None,
                       help="Instance id, e.g. i-bp1xxxxxxxx")
        p.add_argument("--disk-ids", default=None,
                       help="Comma-separated disk ids, e.g. d-xxx,d-yyy")
        p.add_argument("--profile", default=None,
                       help="Optional aliyun CLI credential profile name")
        p.add_argument("--json", action="store_true",
                       help="Emit the machine-readable JSON payload")
        if not locator_required:
            return

    p = sub.add_parser("precheck",
                       help="multi-attach readiness pre-check")
    add_common(p)
    p.add_argument("--image-id", default=None,
                   help="Image id clue, e.g. m-xxxxxxxx")
    p.add_argument("--target-instance-type", default=None,
                   help="Target instance type, e.g. ecs.c8i.xlarge")
    p.set_defaults(func=cmd_precheck)

    p = sub.add_parser("disks",
                       help="cloud-disk inventory (multi-attach view)")
    add_common(p)
    p.add_argument("--multi-attach-only", action="store_true",
                   help="Filter to MultiAttach=Enabled disks (falls back to "
                        "client-side filtering if the API rejects the "
                        "request filter)")
    p.set_defaults(func=cmd_disks)

    p = sub.add_parser("serial-map",
                       help="disk serial reconciliation (cloud side + "
                            "guest template)")
    add_common(p)
    p.add_argument("--guest-input", default=None,
                   help="File with customer-pasted '<device> <serial>' "
                        "lines to reconcile against the cloud side")
    p.set_defaults(func=cmd_serial_map)

    p = sub.add_parser("snapshots",
                       help="read-only snapshot status check")
    add_common(p)
    p.set_defaults(func=cmd_snapshots)
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    _cli.check_cli_available()
    try:
        exit_code = args.func(args)
    except ValueError as e:
        print(f"[ERROR] input validation failed: {e}", file=sys.stderr)
        print("STATUS: FAIL")
        print("NEXT_ACTION: correct the supplied identifiers and re-run")
        sys.exit(1)
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
