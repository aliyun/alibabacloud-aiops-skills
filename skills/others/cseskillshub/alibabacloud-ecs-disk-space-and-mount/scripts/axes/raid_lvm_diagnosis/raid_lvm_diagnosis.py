#!/usr/bin/env python3
"""
raid_lvm_diagnosis.py -- Single entry point for ECS RAID/LVM volume-management
==============================================================================
diagnosis (read-only cloud evidence reconciled with customer-pasted guest
readings).

SECURITY: strictly READ-ONLY. This script only ever issues the actions listed
in ALLOWED_READ_ACTIONS; any other action name is refused before a call is
made. Authentication is resolved exclusively by the aliyun CLI default
credential chain -- this script never reads, writes, caches or prints any
credential.

WHAT THIS SCRIPT DOES
  1. Locates the instance / disks through read-only cloud queries and records
     the cloud-side disk capacity, type and attachment.
  2. Records the snapshot baseline (existence, age, source-disk type) so the
     availability of a rollback point is evidence, not guesswork.
  3. Classifies the customer's SYMPTOM wording into a scenario and routes it.
  4. Parses guest-side structure readings ONLY from text the customer pasted
     into --guest-file, then compares the four capacity layers
     (cloud disk -> block device -> PV/VG -> LV -> filesystem) to locate the
     layer where an expansion stopped.
  5. Prints an evidence table, the manual steps for the broken layer, the
     reading checklist to request next, and any cross-skill handoff.

WHAT THIS SCRIPT NEVER DOES
  It never runs anything inside an instance, never changes a cloud resource,
  and never executes a repair. Every change it can suggest is a step for a
  human to run, which this script then re-verifies read-only.

Usage:
  python3 raid_lvm_diagnosis.py --region cn-hangzhou --instance-id i-xxx \
      --symptom "expanded the disk but it still shows the old size"
  python3 raid_lvm_diagnosis.py --region cn-hangzhou --disk-id d-xxx \
      --symptom "volume group not found after sgdisk" \
      --guest-file customer_readings.txt
  python3 raid_lvm_diagnosis.py --region cn-hangzhou --instance-id i-xxx --json

Output contract: ends with `STATUS: OK|DEGRADED|FAIL` and `NEXT_ACTION: ...`.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Any, Optional

import _cli
from _constants import (AWAITING_READINGS_GUIDANCE, BREAK_GUIDANCE,
                        CHAIN_PAIRS, CONFIRMATION_TEMPLATE,
                        CUSTOMER_RUN_CHECKLIST, DISK_CONTEXT_WORDS,
                        EXPAND_WORDS, FS_DAMAGE_WORDS_A, FS_DAMAGE_WORDS_B,
                        GUEST_WHITELIST, HANDOFF_RULES, HELP_LINKS,
                        IMAGE_SNAPSHOT_WORDS_B,
                        KNOWLEDGE_TOPICS, LVM_DAMAGE_WORDS_A,
                        LVM_DAMAGE_WORDS_B, RAID_WORDS, REPORT_BANNER,
                        SKILL_NAME, WEBSITE_INDICATORS)

# ---------------------------------------------------------------------------
# Read-only action allow-list. Anything absent from this set is refused before
# a single invocation is made.
# ---------------------------------------------------------------------------

ALLOWED_READ_ACTIONS = {
    ("ecs", "DescribeInstances"),
    ("ecs", "DescribeDisks"),
    ("ecs", "DescribeSnapshots"),
    ("sts", "GetCallerIdentity"),
}

# Tolerance (fraction of the upper layer's size) below which a difference is
# rounding rather than a real gap. A filesystem always reports a little below
# its logical volume because of filesystem metadata.
LAYER_TOLERANCE = 0.06

UNIT_TO_GIB = {
    "b": 1.0 / (1024 ** 3),
    "k": 1.0 / (1024 ** 2), "kb": 1.0 / (1024 ** 2), "kib": 1.0 / (1024 ** 2),
    "m": 1.0 / 1024, "mb": 1.0 / 1024, "mib": 1.0 / 1024,
    "g": 1.0, "gb": 1.0, "gib": 1.0,
    "t": 1024.0, "tb": 1024.0, "tib": 1024.0,
}

_SIZE_RE = re.compile(r"^(\d+(?:\.\d+)?)\s*([a-zA-Z]{0,3})$")
# Only tokens that actually carry a unit suffix are accepted as sizes when
# reading command output; this is what stops the RM / RO / #PV integer columns
# of lsblk, pvs, vgs and lvs from being mistaken for capacities.
_UNIT_SIZE_RE = re.compile(r"^[<>~]?\d+(?:\.\d+)?\s*[KMGT](?:i?B)?$",
                           re.IGNORECASE)

_LSBLK_TYPES = ("disk", "part", "lvm", "crypt", "rom", "raid0", "raid1",
                "raid5", "raid6", "raid10", "wwraid", "md")

_TREE_CHARS = "├└│─|`+\\"


# ---------------------------------------------------------------------------
# Guarded API access
# ---------------------------------------------------------------------------

def _assert_read_action(product: str, action: str) -> None:
    """Refuse any action that is not on the read-only allow-list."""
    if (product, action) not in ALLOWED_READ_ACTIONS:
        raise _cli.CliError(
            f"refused: '{product}:{action}' is not on this skill's read-only "
            f"action allow-list",
            code="ReadOnlyActionAllowList",
        )


def read_only_call(product: str, action: str, params: Optional[dict] = None,
                   region: str = "cn-hangzhou") -> dict:
    """Invoke an action only when it appears on the read-only allow-list."""
    _assert_read_action(product, action)
    return _cli.call(product, action, params or {}, region=region)


def read_only_paginate(product: str, action: str, params: dict,
                       items_path: list, region: str) -> list:
    """Paginated variant of the same guarded access."""
    _assert_read_action(product, action)
    return _cli.paginate_page_number(product, action, params, items_path,
                                     region=region)


def _cli_classify(exc: _cli.CliError) -> str:
    """Render a CLI failure with the customer-safe code vocabulary."""
    code = (getattr(exc, "code", "") or "").strip()
    if code:
        return f"{code}: {str(exc)[:160]}"
    return str(exc)[:180]


# ---------------------------------------------------------------------------
# Size helpers
# ---------------------------------------------------------------------------

def to_gib(raw: Any) -> Optional[float]:
    """Parse a capacity such as 200 (GiB from DescribeDisks), "200G",
    "<199.99g" or "1.9T" into a float GiB. None when unparsable."""
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        return float(raw) if raw > 0 else None
    text = str(raw).strip().strip("<>~").replace(",", "")
    if not text:
        return None
    match = _SIZE_RE.match(text)
    if not match:
        return None
    value = float(match.group(1))
    if value <= 0:
        return None
    unit = (match.group(2) or "gib").lower()
    factor = UNIT_TO_GIB.get(unit)
    if factor is None:
        return None
    return value * factor


def unit_size(token: str) -> Optional[float]:
    """GiB value of a command-output token, but only when it carries an
    explicit unit suffix; bare integers are rejected."""
    token = token.strip().rstrip(",;")
    if not _UNIT_SIZE_RE.match(token):
        return None
    return to_gib(token)


def fmt_gib(value: Optional[float]) -> str:
    """Human-readable capacity rendering used throughout the report."""
    if value is None:
        return "n/a"
    if value >= 1024:
        return f"{value / 1024:.2f} TiB"
    return f"{value:.1f} GiB"


# ---------------------------------------------------------------------------
# Cloud-side evidence
# ---------------------------------------------------------------------------

def locate_instance(instance_id: str, region: str) -> dict:
    """Fetch one instance record; {} when nothing matching that id is returned.

    A row naming another instance is not evidence about this one, so the id is
    matched here instead of trusting the first record in the response.
    """
    body = read_only_call(
        "ecs", "DescribeInstances",
        {"RegionId": region, "InstanceIds": json.dumps([instance_id])},
        region=region)
    instances = (body.get("Instances") or {}).get("Instance") or []
    for row in instances:
        if str(row.get("InstanceId") or "") == str(instance_id):
            return row
    return {}


def list_disks(region: str, instance_id: str = "",
               disk_id: str = "") -> list:
    """Fetch the disks in scope, following pagination."""
    if disk_id and not instance_id:
        body = read_only_call(
            "ecs", "DescribeDisks",
            {"RegionId": region, "DiskIds": json.dumps([disk_id])},
            region=region)
        return (body.get("Disks") or {}).get("Disk") or []
    params: dict[str, Any] = {"RegionId": region}
    if instance_id:
        params["InstanceId"] = instance_id
    items = read_only_paginate(
        "ecs", "DescribeDisks", params, ["Disks", "Disk"], region=region)
    if disk_id:
        matched = [d for d in items if str(d.get("DiskId")) == disk_id]
        if matched:
            return matched
        body = read_only_call(
            "ecs", "DescribeDisks",
            {"RegionId": region, "DiskIds": json.dumps([disk_id])},
            region=region)
        return (body.get("Disks") or {}).get("Disk") or []
    return items


def list_snapshots(region: str, instance_id: str = "",
                   disk_id: str = "") -> list:
    """Fetch the snapshot baseline for the disk or instance in scope."""
    params: dict[str, Any] = {"RegionId": region}
    if disk_id:
        params["DiskId"] = disk_id
    elif instance_id:
        params["InstanceId"] = instance_id
    else:
        return []
    return read_only_paginate(
        "ecs", "DescribeSnapshots", params, ["Snapshots", "Snapshot"],
        region=region)


def disk_briefs(disks: list) -> list:
    """Project the DescribeDisks fields this skill reasons about."""
    briefs = []
    for disk in disks:
        zone = str(disk.get("ZoneId") or disk.get("IzNo") or "")
        briefs.append({
            "disk_id": str(disk.get("DiskId") or ""),
            "disk_name": str(disk.get("DiskName") or ""),
            "disk_type": str(disk.get("Type") or ""),
            "category": str(disk.get("Category") or ""),
            "size_gib": disk.get("Size"),
            "device": str(disk.get("Device") or ""),
            "status": str(disk.get("Status") or ""),
            "instance_id": str(disk.get("InstanceId") or ""),
            "zone_id": zone,
        })
    return briefs


def snapshot_briefs(snapshots: list) -> list:
    """Project the fields used to judge whether a rollback point exists."""
    briefs = []
    for snap in snapshots:
        briefs.append({
            "snapshot_id": str(snap.get("SnapshotId") or ""),
            "source_disk_id": str(snap.get("SourceDiskId") or ""),
            "source_disk_type": str(disk_field(snap, "SourceDiskType") or ""),
            "source_disk_size": snap.get("SourceDiskSize"),
            "status": str(snap.get("Status") or ""),
            "creation_time": str(disk_field(snap, "CreationTime") or ""),
        })
    return briefs


def disk_field(item: dict, key: str) -> str:
    """Read one scalar field, tolerating the nested envelope some responses use."""
    value = item.get(key)
    if isinstance(value, dict):
        nested = value.get(key)
        return str(nested if nested is not None else "")
    return str(value) if value is not None else ""


# ---------------------------------------------------------------------------
# Guest reading parsers
# ---------------------------------------------------------------------------
# Every parser below consumes TEXT THE CUSTOMER PASTED. This skill does not
# execute any of these commands itself: the LVM and partition structure reads
# are not on the low-risk whitelist.

# Anchored prompt shapes seen in real customer pastes. Applied one at a time
# and never greedily, so no pattern can swallow a row of actual output.
_PROMPT_PATTERNS = (
    re.compile(r"^\[[^\]]*\][#$]\s*"),
    re.compile(r"^\S+@\S+\s+[\w./~@-]+[#$]\s*"),
    re.compile(r"^\S*bash-\d[\d.]*#\s*"),
    re.compile(r"^[#$]\s*"),
)


def _strip_tree(token: str) -> str:
    """Drop the leading lsblk / findmnt tree glyphs from a name token."""
    stripped = token.lstrip(_TREE_CHARS + " ")
    for glyph in ("─", "└", "├", "│"):
        stripped = stripped.replace(glyph, "")
    return stripped.strip()


def _split_row(line: str) -> list:
    """Tokenise one output row after stripping a shell prompt and tree glyphs."""
    text = line.strip()
    if not text:
        return []
    for pattern in _PROMPT_PATTERNS:
        stripped = pattern.sub("", text)
        if stripped != text:
            text = stripped.strip()
            break
    return [tok for tok in (_strip_tree(t) for t in text.split()) if tok]


def _sized_units(tokens: list, start: int) -> list:
    """Collect (index, GiB) for every explicit-unit size token at/after start."""
    out = []
    for index in range(start, len(tokens)):
        value = unit_size(tokens[index])
        if value is not None:
            out.append((index, value))
    return out


def parse_lsblk(text: str) -> list:
    """Parse `lsblk` output into
    [{"name","size_gib","type","mountpoint"}].

    A row is only accepted when it carries a TYPE value, which is what keeps
    df / findmnt / blkid rows in an unlabelled paste out of this table.
    """
    rows = []
    for line in text.splitlines():
        tokens = _split_row(line)
        if len(tokens) < 3:
            continue
        name = tokens[0]
        if name.lower() == "name":
            continue
        dev_type = ""
        mountpoint = ""
        size = None
        for token in tokens[1:]:
            if token.startswith("/"):
                if not mountpoint:
                    mountpoint = token
                continue
            if not dev_type and token.lower() in _LSBLK_TYPES:
                dev_type = token.lower()
                continue
            if size is None:
                size = unit_size(token)
        if not dev_type:
            continue
        rows.append({"name": name, "size_gib": size, "type": dev_type,
                     "mountpoint": mountpoint})
    return rows


def parse_pvs(text: str) -> list:
    """Parse `pvs` into [{"pv","vg","size_gib","free_gib"}].

    The two trailing unit-bearing columns are PSize and PFree, which holds for
    both the default output and an `-o pv_name,vg_name,pv_size,pv_free` form.
    """
    rows = []
    for line in text.splitlines():
        tokens = _split_row(line)
        if len(tokens) < 5 or not tokens[0].startswith("/dev"):
            continue
        sizes = _sized_units(tokens, 2)
        if len(sizes) < 2:
            continue
        rows.append({"pv": tokens[0], "vg": tokens[1],
                     "size_gib": sizes[-2][1], "free_gib": sizes[-1][1]})
    return rows


def parse_vgs(text: str) -> list:
    """Parse `vgs` into [{"vg","size_gib","free_gib"}].

    The last two unit-bearing columns are VSize and VFree; the leading
    #PV/#LV/#SN integers carry no unit and are therefore ignored.
    """
    rows = []
    for line in text.splitlines():
        tokens = _split_row(line)
        if len(tokens) < 3 or tokens[0].startswith("/dev"):
            continue
        if tokens[0] == "VG":
            continue
        sizes = _sized_units(tokens, 1)
        if len(sizes) < 2:
            continue
        rows.append({"vg": tokens[0],
                     "size_gib": sizes[-2][1], "free_gib": sizes[-1][1]})
    return rows


def parse_lvs(text: str) -> list:
    """Parse `lvs` into [{"lv","vg","size_gib"}].

    The first unit-bearing column after the LV/VG/Attr prefix is LSize.
    """
    rows = []
    for line in text.splitlines():
        tokens = _split_row(line)
        if len(tokens) < 4 or tokens[0] == "LV":
            continue
        sizes = _sized_units(tokens, 2)
        if not sizes:
            continue
        rows.append({"lv": tokens[0], "vg": tokens[1],
                     "size_gib": sizes[0][1]})
    return rows


def parse_df(text: str) -> list:
    """Parse `df -h` into
    [{"filesystem","size_gib","used_pct","mountpoint"}]."""
    rows = []
    for line in text.splitlines():
        tokens = _split_row(line)
        if len(tokens) < 6 or tokens[0].lower() == "filesystem":
            continue
        if not tokens[0].startswith("/") and not tokens[0].startswith("udev"):
            continue
        sizes = _sized_units(tokens, 1)
        rows.append({
            "filesystem": tokens[0],
            "size_gib": sizes[0][1] if sizes else to_gib(tokens[1]),
            "used_pct": next((t for t in tokens if t.endswith("%")), ""),
            "mountpoint": tokens[-1],
        })
    return rows


def parse_findmnt(text: str) -> list:
    """Parse `findmnt` into [{"target","source","fstype"}]."""
    rows = []
    for line in text.splitlines():
        tokens = _split_row(line)
        if len(tokens) < 3 or tokens[0].lower() == "target":
            continue
        if not (tokens[0].startswith("/") or tokens[0] == "swap"):
            continue
        rows.append({"target": tokens[0], "source": tokens[1],
                     "fstype": tokens[2]})
    return rows


def parse_blkid(text: str) -> list:
    """Parse `blkid` into [{"device","fstype"}] from the TYPE="..." tag."""
    rows = []
    for line in text.splitlines():
        device, sep, rest = line.partition(":")
        if not sep or not device.strip().startswith("/dev"):
            continue
        match = re.search(r'TYPE="([^"]*)"', rest)
        rows.append({"device": device.strip(),
                     "fstype": match.group(1) if match else ""})
    return rows


def parse_mdstat(text: str) -> list:
    """Parse /proc/mdstat into [{"array","state","members"}]."""
    rows = []
    for line in text.splitlines():
        match = re.match(r"^\s*(md[_\-\d]+)\s*:\s*(\w+)\s+(.*)$", line)
        if not match:
            continue
        rows.append({"array": match.group(1), "state": match.group(2),
                     "members": match.group(3).strip()})
    return rows


_GUEST_SECTION_KEYS = ("lsblk", "pvs", "vgs", "lvs", "blkid", "findmnt",
                       "mdstat", "df", "fdisk", "parted", "stat")


def split_guest_sections(text: str) -> dict:
    """Split a pasted transcript into per-command buckets.

    A line whose first token is one of the known commands (with or without a
    shell prompt in front of it) opens a section; following lines belong to it
    until the next such marker. When no marker exists the whole text is handed
    to every parser and routed by row shape instead.
    """
    sections: dict[str, list[str]] = {}
    current: Optional[str] = None
    for line in text.splitlines():
        tokens = _split_row(line)
        head = tokens[0] if tokens else ""
        head = head.split("|")[0].rsplit("/", 1)[-1].rstrip(":")
        if head == "cat":
            head = "mdstat"
        matched = head if head in _GUEST_SECTION_KEYS else None
        if matched:
            sections.setdefault(matched, [])
            current = matched
            continue
        if current is not None:
            sections[current].append(line)
    if sections:
        return {key: "\n".join(body) for key, body in sections.items()}
    return {"": text}


def parse_guest(text: str) -> dict:
    """Build the guest reading set from pasted output."""
    readings: dict[str, Any] = {"lsblk": [], "pvs": [], "vgs": [], "lvs": [],
                                "df": [], "findmnt": [], "blkid": [],
                                "md": []}
    for body in split_guest_sections(text).values():
        readings["lsblk"].extend(parse_lsblk(body))
        readings["pvs"].extend(parse_pvs(body))
        readings["vgs"].extend(parse_vgs(body))
        readings["lvs"].extend(parse_lvs(body))
        readings["df"].extend(parse_df(body))
        readings["findmnt"].extend(parse_findmnt(body))
        readings["blkid"].extend(parse_blkid(body))
        readings["md"].extend(parse_mdstat(body))
    for key, rows in readings.items():
        seen = set()
        unique = []
        for row in rows:
            marker = json.dumps(row, sort_keys=True, default=str)
            if marker in seen:
                continue
            seen.add(marker)
            unique.append(row)
        readings[key] = unique
    return readings


def has_any_reading(readings: dict) -> bool:
    """True when at least one guest reading was parsed."""
    return any(readings.get(key) for key in readings)


# ---------------------------------------------------------------------------
# Layer reconciliation
# ---------------------------------------------------------------------------

def _basename(device: str) -> str:
    return (device or "").strip().split("/")[-1]


def device_aliases(cloud_device: str) -> set:
    """Guest-side basenames that can back one cloud-side Device value.

    DescribeDisks reports the /dev/xvd* form while a Linux guest names the
    same disk /dev/vd*, so both spellings are accepted. Without this the layer
    comparison would never line up the two sides.
    """
    base = _basename(cloud_device)
    aliases = set()
    if base:
        aliases.add(base)
        if base.startswith("xvd"):
            aliases.add(base[1:])
    return aliases


def _device_family(name: str, aliases: set) -> bool:
    """True when `name` is one of the disk devices itself or a partition of it."""
    if not aliases:
        return False
    leaf = _basename(name)
    for base in aliases:
        if leaf == base:
            return True
        if leaf.startswith(base) and leaf[len(base):].isdigit():
            return True
    return False


def block_size_for(aliases: set, readings: dict) -> Optional[float]:
    """Size the OS reports for the whole-disk block device."""
    best = None
    for row in readings.get("lsblk") or []:
        if row.get("type") != "disk":
            continue
        if _device_family(row.get("name", ""), aliases) \
                and row.get("size_gib") is not None:
            if best is None or row["size_gib"] > best:
                best = row["size_gib"]
    return best


def pv_total_for(aliases: set, readings: dict) -> Optional[float]:
    """Summed PV size across the disk and its partitions."""
    total = 0.0
    found = False
    for row in readings.get("pvs") or []:
        if _device_family(row.get("pv", ""), aliases) \
                and row.get("size_gib") is not None:
            total += row["size_gib"]
            found = True
    return total if found else None


def vg_names_for(aliases: set, readings: dict) -> list:
    """Volume groups that draw capacity from this disk."""
    names = set()
    for row in readings.get("pvs") or []:
        if _device_family(row.get("pv", ""), aliases) and row.get("vg"):
            names.add(row["vg"])
    return sorted(names)


def _sum_by(rows: list, key: str, names: list, name_field: str) -> Optional[float]:
    total = 0.0
    found = False
    for row in rows:
        if row.get(name_field) in names and row.get(key) is not None:
            total += row[key]
            found = True
    return total if found else None


def fs_total_for(names: list, readings: dict) -> Optional[float]:
    """Summed filesystem capacity sitting on this VG's mapper devices."""
    lv_names = set()
    for row in readings.get("lvs") or []:
        if row.get("vg") in names:
            lv_names.add(str(row.get("lv") or ""))
    if not lv_names:
        return None
    total = 0.0
    found = False
    for row in readings.get("df") or []:
        source = str(row.get("filesystem") or "")
        if row.get("size_gib") is None:
            continue
        flat = source.replace("/", "-")
        if any(lv and lv in flat for lv in lv_names):
            total += row["size_gib"]
            found = True
    return total if found else None


def _pair(left: Optional[float], right: Optional[float]) -> dict:
    """Compare two GiB readings top-down; `left` is the upper layer."""
    if left is None or right is None or left <= 0:
        return {"verdict": "awaiting-readings", "delta_gib": None}
    delta = left - right
    if abs(delta) <= left * LAYER_TOLERANCE:
        return {"verdict": "matched", "delta_gib": round(delta, 1)}
    if delta > 0:
        return {"verdict": "gap", "delta_gib": round(delta, 1)}
    return {"verdict": "lower-exceeds-upper", "delta_gib": round(delta, 1)}


def build_chain(readings: dict, target_disk: dict) -> list:
    """Compare the four capacity layers for the disk in scope."""
    aliases = device_aliases(target_disk.get("device") or "")
    cloud_gib = to_gib(target_disk.get("size_gib"))
    block_gib = block_size_for(aliases, readings)
    pv_gib = pv_total_for(aliases, readings)
    names = vg_names_for(aliases, readings)
    vg_gib = _sum_by(readings.get("vgs") or [], "size_gib", names, "vg")
    # Sum the LVs that live in this disk's VGs, i.e. filter on the VG column
    # (not the LV name): an LV never carries its VG's name, so matching on "lv"
    # here would always miss and leave vg-vs-lv permanently awaiting-readings.
    lv_gib = _sum_by(readings.get("lvs") or [], "size_gib", names, "vg")
    fs_gib = fs_total_for(names, readings)

    layers = {"cloud": cloud_gib, "block": block_gib, "pv": pv_gib,
              "vg": vg_gib, "lv": lv_gib, "fs": fs_gib}
    pairs = {"cloud-vs-block": ("cloud", "block"),
             "block-vs-pv": ("block", "pv"),
             "vg-vs-lv": ("vg", "lv"),
             "lv-vs-fs": ("lv", "fs")}

    if block_gib is not None and pv_gib is None and not names:
        # No LVM on this disk: the chain stops below the block layer and the
        # remaining comparisons are partition/filesystem work, owned by the
        # disk-expand skill.
        layers["pv"] = layers["vg"] = layers["lv"] = None

    chain = []
    for name in CHAIN_PAIRS:
        upper_key, lower_key = pairs[name]
        verdict = _pair(layers.get(upper_key), layers.get(lower_key))
        verdict.update({
            "pair": name,
            "upper": f"{upper_key}={fmt_gib(layers.get(upper_key))}",
            "lower": f"{lower_key}={fmt_gib(layers.get(lower_key))}",
        })
        chain.append(verdict)
    return chain


def first_break(chain: list) -> Optional[dict]:
    """The first pair, read top-down, where capacity is genuinely stuck."""
    for item in chain:
        if item["verdict"] == "gap":
            return item
    return None


# ---------------------------------------------------------------------------
# Symptom classification
# ---------------------------------------------------------------------------

def classify_symptom(symptom: str) -> str:
    """Route the customer's own symptom wording to a scenario key."""
    text = (symptom or "").lower()
    if not text.strip():
        return "general"
    if any(word in text for word in WEBSITE_INDICATORS) \
            and not any(word in text for word in DISK_CONTEXT_WORDS):
        return "false-hit-network"
    if any(word in text for word in RAID_WORDS):
        return "raid"
    if ("image" in text or "standard partition" in text) \
            and any(word in text for word in IMAGE_SNAPSHOT_WORDS_B):
        return "image-spec"
    if any(word in text for word in LVM_DAMAGE_WORDS_A) \
            and any(word in text for word in LVM_DAMAGE_WORDS_B):
        return "lvm-damage"
    if any(word in text for word in FS_DAMAGE_WORDS_A) \
            and any(word in text for word in FS_DAMAGE_WORDS_B):
        return "fs-mount"
    if any(word in text for word in EXPAND_WORDS):
        return "expand-chain"
    return "general"


SCENARIO_LABELS = {
    "expand-chain": "Expansion done, capacity not usable end to end",
    "lvm-damage": "LVM structure missing or damaged after a change",
    "fs-mount": "Filesystem will not mount / mount hangs",
    "image-spec": "Image or snapshot behaviour question about LVM",
    "raid": "RAID array identification",
    "false-hit-network": "Not a disk symptom (reachability of a website)",
    "general": "Unspecified disk or volume symptom",
}

SCENARIO_NEXT_ACTION = {
    "false-hit-network": "hand off to the website / cross-border link skill and "
                         "stop here; run no disk diagnosis",
    "raid": "confirm the array shape from the customer's mdstat and lsblk "
            "paste, then point at the RAID document; array-internal work is "
            "human-only",
    "image-spec": "answer from the image specification topic, then verify the "
                  "new instance's disks read-only",
}


def handoffs_for(scenario: str, symptom: str) -> list:
    """Which neighbour owns which part, given the routed scenario."""
    text = (symptom or "").lower()
    out = []
    for rule in HANDOFF_RULES:
        neighbor = rule["neighbor"]
        if "disk-expand" in neighbor and scenario in (
                "expand-chain", "general", "fs-mount"):
            out.append(rule)
        elif "snapshot" in neighbor and scenario in (
                "lvm-damage", "fs-mount", "general"):
            out.append(rule)
        elif "image" in neighbor and scenario in ("image-spec", "general"):
            out.append(rule)
        elif "attach" in neighbor and scenario == "general":
            out.append(rule)
        elif "Website" in neighbor and (scenario == "false-hit-network"
                                       or any(w in text for w in WEBSITE_INDICATORS)):
            out.append(rule)
        elif "boot" in neighbor and (scenario == "lvm-damage"
                                    or "boot" in text or "cannot start" in text
                                    or "will not start" in text):
            out.append(rule)
    return out


def checklist_to_request(scenario: str, chain: list) -> list:
    """Tier-2 structure reads still needed from the customer's own run."""
    missing = [item["pair"] for item in chain
               if item["verdict"] == "awaiting-readings"]
    if not missing or scenario in ("lvm-damage", "raid", "general"):
        wanted = ("lsblk", "pvs", "vgs", "lvs", "blkid")
    else:
        wanted = []
        if "cloud-vs-block" in missing:
            wanted.append("lsblk")
        if "block-vs-pv" in missing or "vg-vs-lv" in missing:
            wanted += ["pvs", "vgs", "lvs"]
    out = []
    for item in CUSTOMER_RUN_CHECKLIST:
        command = item["command"]
        if any(command == word or command.startswith(word + " ")
               or command.startswith(word + "<")
               for word in wanted):
            out.append(item)
    return out


def whitelist_to_request(scenario: str, chain: list) -> list:
    """Tier-1 supervised reads that would complete a missing comparison.

    These are offered only through the confirmation gate, never run by this
    script.
    """
    missing = [item["pair"] for item in chain
               if item["verdict"] == "awaiting-readings"]
    wanted = []
    if "lv-vs-fs" in missing or scenario == "fs-mount":
        wanted += ["findmnt", "df -h"]
    if "lv-vs-fs" in missing:
        wanted.append("stat")
    out = []
    for item in GUEST_WHITELIST:
        if any(item["command"] == word or item["command"].startswith(word)
               for word in wanted):
            out.append(item)
    return out


def knowledge_for(scenario: str, symptom: str) -> list:
    """Knowledge topics relevant to the routed scenario."""
    text = (symptom or "").lower()
    mapping = {
        "expand-chain": ["offline-vs-online-expansion", "lvm-expand-steps",
                         "expand-without-lvm"],
        "lvm-damage": ["lvm-damage-triage", "data-disk-snapshot-limit"],
        "fs-mount": ["fs-repair-boundary", "lvm-expand-steps"],
        "image-spec": ["image-spec-lvm", "lvm-expand-steps"],
        "raid": ["raid-identification", "lvm-damage-triage"],
        "false-hit-network": ["false-hit-website"],
        "general": ["expand-without-lvm", "lvm-damage-triage"],
    }
    keys = list(mapping.get(scenario, mapping["general"]))
    if "windows" in text:
        keys.insert(0, "windows-boundary")
    return [{"topic": key, **KNOWLEDGE_TOPICS[key]} for key in keys
            if key in KNOWLEDGE_TOPICS]


def manual_steps_for(scenario: str, broken: Optional[dict]) -> list:
    """Customer-executed steps for the identified break point."""
    if broken and broken["pair"] in BREAK_GUIDANCE:
        return list(BREAK_GUIDANCE[broken["pair"]]["steps"])
    if scenario == "fs-mount":
        return list(BREAK_GUIDANCE["lv-vs-fs"]["steps"])
    if scenario == "lvm-damage":
        return [
            "Stop every further partition-table or conversion operation on "
            "the affected disk; re-running a conversion can destroy what is "
            "still recoverable.",
            "Take a fresh snapshot of the affected disk from the ECS console "
            "now (customer-executed; this skill never takes snapshots) so a "
            "rollback point exists before anything else touches the disk.",
            "Paste the read-only structure reads from the checklist below so "
            "the damage shape can be classified as metadata-still-importable "
            "or partition-table-overwritten.",
            "Do not attempt any repair until those readings have been "
            "reviewed; recovery beyond this point is human-supported.",
        ]
    return list(AWAITING_READINGS_GUIDANCE["steps"])


def risk_note_for(scenario: str, broken: Optional[dict]) -> str:
    if broken and broken["pair"] in BREAK_GUIDANCE:
        return BREAK_GUIDANCE[broken["pair"]]["risk"]
    if scenario in BREAK_GUIDANCE:
        return ""
    return CONFIRMATION_TEMPLATE


# ---------------------------------------------------------------------------
# Diagnosis
# ---------------------------------------------------------------------------

def _instance_brief(instance: dict, requested_id: str) -> dict:
    vpc = instance.get("VpcAttributes")
    vpc_id = str(vpc.get("VpcId") or "") if isinstance(vpc, dict) else ""
    return {
        "instance_id": str(instance.get("InstanceId") or requested_id or ""),
        "status": str(instance.get("Status") or ""),
        "os_name": str(instance.get("OSName") or instance.get("ImageId") or ""),
        "instance_type": str(instance.get("InstanceType") or ""),
        "zone_id": str(instance.get("ZoneId") or ""),
        "vpc_id": vpc_id,
    }


def _pick_target(disks: list, disk_id: str) -> dict:
    """Choose the disk the customer is most likely asking about."""
    if not disks:
        return {}
    if disk_id:
        for disk in disks:
            if disk["disk_id"] == disk_id:
                return disk
    for disk in disks:
        if disk["disk_type"] == "data":
            return disk
    return disks[0]


def _snapshot_baseline(snapshots: list) -> dict:
    system_seen = any(str(s.get("SourceDiskType") or "").lower() == "system"
                      for s in snapshots)
    return {
        "count": len(snapshots),
        "available_count": sum(1 for s in snapshots
                               if str(s.get("Status") or "").lower()
                               in ("accomplished", "progressing")),
        "latest_creation_time": max(
            (str(s.get("CreationTime") or "") for s in snapshots), default=""),
        "system_disk_snapshot": system_seen,
        "data_disk_snapshot_only": bool(snapshots) and not system_seen,
    }


def _conclusion(scenario: str, target: dict, readings: dict, chain: list,
                broken: Optional[dict]) -> str:
    """Evidence-only conclusion; a missing reading is never guessed around."""
    if scenario == "false-hit-network":
        return ("The reported symptom is network reachability, not disk or "
                "volume management, so no disk diagnosis was run. The letters "
                "'lvm' in the request do not refer to a logical volume here.")
    if not target:
        return ("No cloud disk could be located for the supplied identifiers "
                "in this region, so no layer comparison is possible. Confirm "
                "the RegionId, the instance or disk id, and that the "
                "configured credential can see this resource.")
    cloud = fmt_gib(to_gib(target.get("size_gib")))
    if not has_any_reading(readings):
        return (f"The cloud side reports {target['disk_id']} "
                f"({target['disk_type']}, "
                f"{target['device'] or 'device not reported'}) at {cloud}. "
                f"No in-guest reading was supplied, "
                f"so where the capacity stops between the cloud disk and the "
                f"filesystem is PENDING READINGS, not a finding.")
    if broken:
        guidance = BREAK_GUIDANCE.get(broken["pair"],
                                      AWAITING_READINGS_GUIDANCE)
        return (f"The cloud side reports {target['disk_id']} at {cloud}, and "
                f"inside the OS the {broken['pair'].replace('-vs-', ' -> ')} "
                f"comparison does not line up ({broken['upper']} vs "
                f"{broken['lower']}). The expansion stops at: "
                f"{guidance['title']}.")
    awaiting = [item["pair"] for item in chain
                if item["verdict"] == "awaiting-readings"]
    matched = [item["pair"] for item in chain if item["verdict"] == "matched"]
    if awaiting:
        return (f"Every comparison that has a reading on both sides lines up "
                f"({', '.join(matched) if matched else 'none yet'}); still "
                f"missing a reading: {', '.join(awaiting)}. Request those "
                f"from the checklist before drawing a conclusion.")
    return (f"All four capacity layers line up for {target['disk_id']} "
            f"({cloud}). The end-to-end expansion is complete, so this "
            f"symptom is not a capacity-chain break.")


def _false_hit_result(result: dict, args: argparse.Namespace) -> dict:
    """Result for a symptom that is not a disk problem at all.

    No cloud query is issued on this path. That is the point: running a disk
    diagnosis to answer a reachability question produces irrelevant evidence.
    """
    result.update({
        "cloud_evidence": False,
        "account_uid": "not queried (no disk diagnosis was run)",
        "instance": _instance_brief({}, args.instance_id),
        "disks": [],
        "snapshots": [],
        "snapshot_baseline": _snapshot_baseline([]),
        "scenario": {"key": "false-hit-network",
                     "label": SCENARIO_LABELS["false-hit-network"]},
        "guest_readings_source": "not requested (no disk diagnosis was run)",
        "guest_readings": parse_guest(""),
        "target_disk": {},
        "capacity_chain": [{"pair": name, "upper": "n/a", "lower": "n/a",
                            "verdict": "not-applicable", "delta_gib": None}
                           for name in CHAIN_PAIRS],
        "break_point": {},
        "conclusion": "No disk symptom was established. The wording describes "
                      "a reachability problem, and 'lvm' appears only inside a "
                      "domain or URL, so no query was issued and no in-guest "
                      "read was requested.",
        "manual_steps": [
            "Hand the request to the website / network reachability owner, "
            "carrying the customer's own wording: which address, from which "
            "network, and what the browser or client actually reported.",
            "Do not resize, remount or restart anything on the instance as an "
            "answer to a reachability symptom.",
        ],
        "risk_note": "",
        "checklist_to_request": [],
        "whitelist_to_request": [],
        "whitelist_commands": [],
        "confirmation_requirement": CONFIRMATION_TEMPLATE,
        "knowledge": knowledge_for("false-hit-network", args.symptom),
        "handoff": handoffs_for("false-hit-network", args.symptom),
        "docs": [{"key": key, "url": url}
                 for key, url in sorted(HELP_LINKS.items())],
        "status": "OK",
    })
    return result


def diagnose(args: argparse.Namespace) -> dict:
    """Collect the evidence and produce the diagnosis result."""
    region = args.region
    result: dict[str, Any] = {
        "skill": SKILL_NAME,
        "region": region,
        "requested": {"instance_id": args.instance_id or "",
                      "disk_id": args.disk_id or "",
                      "symptom": args.symptom or ""},
        "banner": REPORT_BANNER,
        "degradations": [],
    }

    scenario = classify_symptom(args.symptom)
    if scenario == "false-hit-network":
        return _false_hit_result(result, args)
    result["cloud_evidence"] = True

    uid = _cli.resolve_account_id(region=region)
    result["account_uid"] = uid or "unresolved"
    if not uid:
        result["degradations"].append(
            "the account identity behind the configured credential could not "
            "be resolved, so the evidence scope account is unconfirmed")

    instance: dict = {}
    if args.instance_id:
        try:
            instance = locate_instance(args.instance_id, region)
        except _cli.CliError as exc:
            result["degradations"].append(
                f"instance lookup unavailable: {_cli_classify(exc)}")
        if not instance:
            result["degradations"].append(
                f"instance {args.instance_id} was not returned in {region}; "
                f"check the region and the credential's resource scope")
    result["instance"] = _instance_brief(instance, args.instance_id)

    disks: list = []
    try:
        disks = disk_briefs(list_disks(region, args.instance_id, args.disk_id))
    except _cli.CliError as exc:
        result["degradations"].append(
            f"disk evidence unavailable: {_cli_classify(exc)}")
    result["disks"] = disks

    snapshots: list = []
    try:
        snapshots = list_snapshots(region, args.instance_id, args.disk_id)
    except _cli.CliError as exc:
        result["degradations"].append(
            f"snapshot baseline unavailable: {_cli_classify(exc)}")
    result["snapshots"] = snapshot_briefs(snapshots)
    result["snapshot_baseline"] = _snapshot_baseline(snapshots)

    result["scenario"] = {"key": scenario,
                          "label": SCENARIO_LABELS.get(scenario, "Unknown")}

    readings: dict = {}
    if args.guest_file:
        try:
            with open(args.guest_file, "r", encoding="utf-8",
                      errors="replace") as handle:
                readings = parse_guest(handle.read())
        except OSError as exc:
            result["degradations"].append(
                f"the pasted guest readings file could not be read: {exc}")
            readings = {}
        result["guest_readings_source"] = (
            "text the customer pasted into a file; parsed, never executed")
    else:
        result["guest_readings_source"] = "none supplied"
    result["guest_readings"] = readings

    target = _pick_target(disks, args.disk_id)
    result["target_disk"] = target or {}

    if target and has_any_reading(readings):
        chain = build_chain(readings, target)
    else:
        chain = [{"pair": name, "upper": "n/a", "lower": "n/a",
                  "verdict": "awaiting-readings", "delta_gib": None}
                 for name in CHAIN_PAIRS]
    result["capacity_chain"] = chain
    broken = first_break(chain)
    result["break_point"] = broken or {}
    result["conclusion"] = _conclusion(scenario, target, readings, chain, broken)

    result["manual_steps"] = manual_steps_for(scenario, broken)
    result["risk_note"] = risk_note_for(scenario, broken)
    result["checklist_to_request"] = checklist_to_request(scenario, chain)
    result["whitelist_to_request"] = whitelist_to_request(scenario, chain)
    result["whitelist_commands"] = GUEST_WHITELIST
    result["confirmation_requirement"] = CONFIRMATION_TEMPLATE
    result["knowledge"] = knowledge_for(scenario, args.symptom)
    result["handoff"] = handoffs_for(scenario, args.symptom)
    result["docs"] = [{"key": key, "url": url}
                      for key, url in sorted(HELP_LINKS.items())]
    result["status"] = "DEGRADED" if (result["degradations"] or not target) \
        else "OK"
    return result


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def _next_action(result: dict) -> str:
    scenario = result["scenario"]["key"]
    if scenario in SCENARIO_NEXT_ACTION:
        return SCENARIO_NEXT_ACTION[scenario]
    if result["break_point"]:
        return ("give the customer the manual steps above, have them take a "
                "snapshot first, then re-run this script on the new paste to "
                "verify")
    if result["checklist_to_request"]:
        return ("ask the customer to run the checklist commands and paste the "
                "output back, then re-run with --guest-file to complete the "
                "layer comparison")
    if result["whitelist_to_request"]:
        return ("propose the supervised read-only filesystem-layer checks "
                "listed above, state the exact command, its scope, its "
                "read-only nature and reversibility, get confirmation for "
                "that one command, then re-run with the output")
    return ("confirm the RegionId and the instance or disk identifier with "
            "the customer, then re-run")


def _render_handoff(result: dict) -> str:
    """Report for a routed-away symptom: no evidence blocks, no chain table.

    Printing an empty evidence table or a "0 snapshots" rollback line would
    read like a diagnosis that found nothing, when in fact none was run.
    """
    lines: list[str] = []
    add = lines.append
    add("=" * 78)
    add(f" {result['banner']}")
    add(f" {SKILL_NAME}")
    add("=" * 78)
    add("\nScope of this run")
    add(f"  RegionId         : {result['region']}  (supplied by the caller)")
    add(f"  Requested ids    : {result['requested']['instance_id'] or '-'} / "
        f"{result['requested']['disk_id'] or '-'}")
    add(f"  Symptom as given : {result['requested']['symptom'] or '-'}")
    add(f"  Routed scenario  : {result['scenario']['label']}")
    add("\nEvidence collection")
    add("  Not started. This wording is not a disk symptom, so no read-only")
    add("  cloud query was issued and no in-guest read is being requested.")
    add("\nConclusion")
    add(f"  {result['conclusion']}")
    add("\nWhat to do instead")
    for index, step in enumerate(result["manual_steps"], 1):
        add(f"  {index}. {step}")
    if result["handoff"]:
        add("\nOut of scope here -> hand off")
        for rule in result["handoff"]:
            add(f"  - {rule['neighbor']}")
            add(f"      when: {rule['when']}")
    if result["knowledge"]:
        add("\nKnowledge (documentation positions, evidence-cited)")
        for topic in result["knowledge"]:
            add(f"\n  Q: {topic['question']}")
            add(f"  A: {topic['answer']}")
    add("")
    add("STATUS: " + result["status"])
    add("NEXT_ACTION: " + _next_action(result))
    add("=" * 78)
    return "\n".join(lines)


def render(result: dict) -> str:
    """Plain-language report. The Agent must transcribe it faithfully."""
    if not result.get("cloud_evidence", True):
        return _render_handoff(result)
    lines: list[str] = []
    add = lines.append
    add("=" * 78)
    add(f" {result['banner']}")
    add(f" {SKILL_NAME}")
    add("=" * 78)

    add("\nScope of this run")
    add(f"  Account UID       : {result['account_uid']}")
    add(f"  RegionId          : {result['region']}  (supplied by the caller)")
    add(f"  Instance          : {result['instance']['instance_id'] or '-'} "
        f"[{result['instance']['status'] or 'state unknown'}]")
    add(f"  Operating system  : {result['instance']['os_name'] or '-'}")
    add(f"  Requested disk id : {result['requested']['disk_id'] or '-'}")
    add(f"  Symptom as given  : {result['requested']['symptom'] or '-'}")
    add(f"  Routed scenario   : {result['scenario']['label']}")

    add("\nCloud-side evidence (read-only queries)")
    if result["disks"]:
        add(f"  {'DiskId':<24}{'Type':<7}{'Category':<15}{'Size':>8}  "
            f"{'Device':<12}{'Status':<11}Attached to")
        for disk in result["disks"]:
            add(f"  {disk['disk_id']:<24}{disk['disk_type']:<7}"
                f"{disk['category']:<15}"
                f"{str(disk['size_gib']) + 'G' if disk['size_gib'] else '-':>8}  "
                f"{disk['device'] or '-':<12}{disk['status'] or '-':<11}"
                f"{disk['instance_id'] or '-'}")
    else:
        add("  No disk was returned for these identifiers in this region.")

    baseline = result["snapshot_baseline"]
    add(f"\n  Rollback point    : {baseline['count']} snapshot(s), "
        f"{baseline['available_count']} usable"
        + (f", newest created {baseline['latest_creation_time']}"
           if baseline["latest_creation_time"] else ""))
    if baseline["count"] == 0:
        add("    No snapshot exists for this resource. Any change the "
            "customer is about to make has no rollback point, so advise "
            "taking one from the console first.")
    elif baseline["data_disk_snapshot_only"]:
        add("    These snapshots cover data disks only. A data-disk snapshot "
            "cannot be made into a system disk; see the knowledge topic "
            "below for the feasible paths.")

    add("\nIn-guest readings")
    add(f"  Source : {result['guest_readings_source']}")
    if has_any_reading(result["guest_readings"]):
        labels = (("lsblk", "block devices"), ("pvs", "physical volumes"),
                  ("vgs", "volume groups"), ("lvs", "logical volumes"),
                  ("df", "filesystems"), ("findmnt", "mount table"),
                  ("blkid", "signatures"), ("md", "md arrays"))
        for key, label in labels:
            rows = result["guest_readings"].get(key) or []
            if not rows:
                continue
            add(f"  {label} ({len(rows)} row(s)):")
            for row in rows:
                parts = [f"{field}={value}" for field, value in row.items()
                         if value not in ("", None)]
                add(f"    - {' '.join(parts)}")
    else:
        add("  Nothing parsed. The structure reads must come from the "
            "customer; this skill does not execute them.")

    add("\nCapacity chain comparison"
        "  (cloud disk -> block device -> PV/VG -> LV -> filesystem)")
    add(f"  {'Comparison':<16}{'Upper':<24}{'Lower':<24}Verdict")
    for item in result["capacity_chain"]:
        delta = (f" (delta {item['delta_gib']} GiB)"
                 if item.get("delta_gib") not in (None, 0.0) else "")
        add(f"  {item['pair']:<16}{item['upper']:<24}{item['lower']:<24}"
            f"{item['verdict']}{delta}")
    if result["break_point"]:
        add(f"\n  Break point: {result['break_point']['pair']}")

    add("\nConclusion")
    add(f"  {result['conclusion']}")

    add("\nManual steps for the customer (this skill executes nothing)")
    for index, step in enumerate(result["manual_steps"], 1):
        add(f"  {index}. {step}")
    if result["risk_note"]:
        add(f"\n  Risk note: {result['risk_note']}")
    add("\n  After the customer has acted, ask for a fresh paste of the same "
        "read-only")
    add("  reads and re-run this script: the comparison above is the "
        "pass/fail criterion.")

    if result["checklist_to_request"]:
        add("\nChecklist for the customer to run and paste back")
        for item in result["checklist_to_request"]:
            add(f"  - {item['command']}")
            add(f"      why : {item['purpose']}")
            if item.get("warning"):
                add(f"      NOTE: {item['warning']}")
        add("  These reads are not on the low-risk whitelist, so this skill "
            "will not run them")
        add("  by any channel; the customer runs them and pastes the output.")

    if result["whitelist_to_request"]:
        add("\nSupervised read that would complete the comparison")
        for item in result["whitelist_to_request"]:
            add(f"  - {item['command']}  -- {item['purpose']}")
        add("  Offer these only through the confirmation gate below.")

    add("\nSupervised in-guest reads, available only after per-command "
        "confirmation")
    for item in result["whitelist_commands"]:
        add(f"  - {item['command']}")
        add(f"      why : {item['purpose']}")
        add(f"      read: {item['readonly']}; scope: {item['scope']}")
    add(f"\n  Gate: {result['confirmation_requirement']}")

    if result["knowledge"]:
        add("\nKnowledge (documentation positions, evidence-cited)")
        for topic in result["knowledge"]:
            add(f"\n  Q: {topic['question']}")
            add(f"  A: {topic['answer']}")
            for doc in topic.get("docs") or []:
                url = HELP_LINKS.get(doc)
                if url:
                    add(f"     ref: {url}")

    if result["handoff"]:
        add("\nOut of scope here -> hand off")
        for rule in result["handoff"]:
            add(f"  - {rule['neighbor']}")
            add(f"      when: {rule['when']}")

    if result["degradations"]:
        add("\nDegradations (what could not be established)")
        for note in result["degradations"]:
            add(f"  ! {note}")
        add("  Read-only cloud queries only cover resources visible to the "
            "configured")
        add("  credential in the supplied RegionId. Everything inside the "
            "operating system")
        add("  (partition table type, LVM metadata, filesystem state, fstab, "
            "commands already run")
        add("  by the customer) is invisible to the cloud API and must come "
            "from the paste.")

    add("")
    add("STATUS: " + result["status"])
    add("NEXT_ACTION: " + _next_action(result))
    add("=" * 78)
    return "\n".join(lines)


def _run_selftest() -> int:
    """Offline boundary locks for the capacity-parsing and chain-reconciling core.

    The chain verdict is what a support engineer acts on when deciding whether an
    expansion stalled at the block, PV, VG or filesystem layer, so a mis-summed LV
    size (which once left vg-vs-lv permanently awaiting-readings) or a wrong unit
    conversion would send the customer to grow the wrong layer. Pure functions on
    crafted readings only - no cloud calls, no credentials.
    """
    rc = 0

    def expect(name, cond):
        nonlocal rc
        print("PASS" if cond else "FAIL", name)
        if not cond:
            rc = 1

    # to_gib: units, tolerances, and rejection of non-sizes.
    expect("gib_int", to_gib(200) == 200.0)
    expect("gib_str", to_gib("200") == 200.0)
    expect("gib_angle", to_gib("<199.99g") == 199.99)
    expect("gib_teb", to_gib("1.9T") == 1945.6)
    expect("gib_meb", to_gib("512M") == 0.5)
    expect("gib_zero", to_gib("0") is None)
    expect("gib_neg", to_gib(-5) is None)
    expect("gib_none", to_gib(None) is None)
    expect("gib_bool_guard", to_gib(True) is None)
    expect("gib_garbage", to_gib("abc") is None)

    # unit_size rejects bare integers (they are lsblk count columns, not sizes).
    expect("us_bare_reject", unit_size("200") is None)
    expect("us_suffix", unit_size("200G") == 200.0)
    expect("us_tib", unit_size("1.5TiB") == 1536.0)

    expect("fmt_na", fmt_gib(None) == "n/a")
    expect("fmt_gib", fmt_gib(200.0) == "200.0 GiB")
    expect("fmt_tib", fmt_gib(2048.0) == "2.00 TiB")

    # device_aliases: DescribeDisks /dev/xvd* must line up with guest /dev/vd*.
    expect("alias_xvd", device_aliases("/dev/xvdb") == {"xvdb", "vdb"})
    expect("alias_vd", device_aliases("/dev/vdb") == {"vdb"})
    expect("alias_empty", device_aliases("") == set())
    al = device_aliases("/dev/xvdb")
    expect("fam_whole", _device_family("/dev/vdb", al) is True)
    expect("fam_partition", _device_family("/dev/vdb1", al) is True)
    expect("fam_other_disk", _device_family("/dev/vdc", al) is False)
    expect("fam_non_digit", _device_family("/dev/vdbx", al) is False)
    expect("fam_empty_aliases", _device_family("/dev/vdb", set()) is False)

    # _pair: the +/-6% band is what separates a real gap from rounding noise.
    expect("pair_matched", _pair(200, 200)["verdict"] == "matched")
    expect("pair_within_tol", _pair(200, 190)["verdict"] == "matched")
    expect("pair_beyond_tol", _pair(200, 187)["verdict"] == "gap")
    expect("pair_gap", _pair(200, 100)["verdict"] == "gap")
    expect("pair_over", _pair(100, 200)["verdict"] == "lower-exceeds-upper")
    expect("pair_missing", _pair(None, 100)["verdict"] == "awaiting-readings")
    expect("pair_nonpositive", _pair(0, 50)["verdict"] == "awaiting-readings")

    expect("fb_picks_gap",
           first_break([{"verdict": "matched"}, {"verdict": "gap", "pair": "x"}])["pair"] == "x")
    expect("fb_none_when_clean",
           first_break([{"verdict": "matched"}, {"verdict": "awaiting-readings"}]) is None)

    # build_chain: a fully grown LVM disk reconciles top to bottom.
    full = {
        "lsblk": [{"type": "disk", "name": "vdb", "size_gib": 200.0}],
        "pvs": [{"pv": "/dev/vdb1", "vg": "vg0", "size_gib": 200.0}],
        "vgs": [{"vg": "vg0", "size_gib": 200.0}],
        "lvs": [{"vg": "vg0", "lv": "lv0", "size_gib": 200.0}],
        "df": [{"filesystem": "/dev/mapper/vg0-lv0", "size_gib": 200.0}],
    }
    target = {"device": "/dev/xvdb", "size_gib": "200"}
    full_chain = build_chain(full, target)
    expect("bc_all_matched", all(c["verdict"] == "matched" for c in full_chain))
    expect("bc_no_break", first_break(full_chain) is None)

    # THE regression lock: 80 GiB free in the VG must surface as a vg-vs-lv gap.
    # Before the LV aggregation was fixed this pair was stuck on awaiting-readings.
    free = {
        "lsblk": [{"type": "disk", "name": "vdb", "size_gib": 200.0}],
        "pvs": [{"pv": "/dev/vdb1", "vg": "vg0", "size_gib": 200.0}],
        "vgs": [{"vg": "vg0", "size_gib": 200.0}],
        "lvs": [{"vg": "vg0", "lv": "lv0", "size_gib": 120.0}],
        "df": [{"filesystem": "/dev/mapper/vg0-lv0", "size_gib": 120.0}],
    }
    free_chain = build_chain(free, target)
    vg_lv = next(c for c in free_chain if c["pair"] == "vg-vs-lv")
    expect("bc_vg_free_gap", vg_lv["verdict"] == "gap")
    expect("bc_break_is_vg_lv", (first_break(free_chain) or {}).get("pair") == "vg-vs-lv")

    print("SELFTEST:", "PASS" if rc == 0 else "FAIL")
    return rc


def main(argv=None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    if "--selftest" in argv:
        sys.exit(_run_selftest())
    parser = argparse.ArgumentParser(
        prog="raid_lvm_diagnosis.py",
        description="Read-only ECS RAID/LVM volume-management diagnosis. "
                    "Reconciles read-only cloud disk and snapshot evidence "
                    "with customer-pasted in-guest structure readings to "
                    "locate where an expansion stopped or how an LVM layout "
                    "was damaged. Applies no change and runs nothing inside "
                    "the instance.",
    )
    parser.add_argument("--region", required=True,
                        help="Alibaba Cloud region id, e.g. cn-hangzhou")
    parser.add_argument("--instance-id", default="",
                        help="ECS instance id, e.g. i-2ze... (give this or "
                             "--disk-id)")
    parser.add_argument("--disk-id", default="",
                        help="ECS disk id, e.g. d-2ze... (give this or "
                             "--instance-id)")
    parser.add_argument("--symptom", default="",
                        help="The customer's own wording of the symptom; "
                             "drives scenario routing")
    parser.add_argument("--guest-file", default="",
                        help="Path to a text file holding the readings the "
                             "CUSTOMER pasted back (lsblk / pvs / vgs / lvs "
                             "/ df / findmnt / blkid). This script parses it "
                             "and executes nothing.")
    parser.add_argument("--json", action="store_true",
                        help="Emit the machine-readable form instead")
    args = parser.parse_args()

    if not args.instance_id and not args.disk_id:
        parser.error("provide --instance-id or --disk-id (if the customer "
                     "does not know them, ask for the instance id or a "
                     "console screenshot first)")

    _cli.check_cli_available()

    try:
        result = diagnose(args)
    except _cli.CliError as exc:
        code = getattr(exc, "code", "") or "Unknown"
        print(f"[WARN] diagnosis aborted: {code}: {exc}", file=sys.stderr)
        print("STATUS: FAIL")
        print("NEXT_ACTION: resolve the reported access or parameter problem "
              "and re-run; when access is missing, grant exactly the "
              "read-only actions in references/ram-policies.md")
        sys.exit(1)

    if args.json:
        result["next_action"] = _next_action(result)
        print(json.dumps(result, indent=2, default=str, ensure_ascii=False))
    else:
        print(render(result))


if __name__ == "__main__":
    main()
