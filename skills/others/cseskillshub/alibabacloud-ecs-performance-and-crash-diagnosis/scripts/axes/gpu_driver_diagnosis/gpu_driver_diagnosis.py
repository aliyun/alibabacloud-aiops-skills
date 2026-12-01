#!/usr/bin/env python3
"""
gpu_driver_diagnosis.py -- Single entry point for GPU driver / instance
=======================================================================
diagnosis on Alibaba Cloud ECS (read-only cloud queries + guided checks)

SECURITY: This skill is strictly READ-ONLY at the cloud-API level. It only
invokes the whitelisted read-only actions ecs:DescribeInstances,
ecs:DescribeInstanceStatus, ecs:DescribeInstanceTypes,
ecs:DescribeAvailableResource and sts:GetCallerIdentity, through the shared
CLI layer in _cli.py (argument-list subprocess, per-call timeout, retry,
credential masking, User-Agent observability). It NEVER calls a mutating
API, and it NEVER executes anything inside the customer's instance: guest
diagnostics are emitted as a READ-ONLY SELF-CHECK CHECKLIST for the customer
to run manually (no GPU-relevant guest command is on the currently approved
low-risk execution whitelist for this tier).

Modes (mutually exclusive; pick by flag):
  --instance-id i-xxx [i-yyy ...] --region <r>   GPU attribute + state read
  --instance-type ecs.gn6v-c8g1.16xlarge         GPU spec lookup / catalog
  --check-stock --instance-type <t> --region <r> [--zone <z>]  availability
  --triage-error "<customer error text>"         symptom classification
  --self-check-list [--os linux|windows]         guest read-only checklist
  --list-topics | --topic <key>                  embedded FAQ knowledge

Output contract: every run ends with `STATUS: OK|DEGRADED|FAIL` and a
`NEXT_ACTION:` line. Exit code 0 = usable conclusion (OK/DEGRADED), 1 = no
usable conclusion (FAIL), 2 = argparse usage error only.

Credentials come exclusively from the aliyun CLI default credential chain;
this script never accepts, reads, prints or stores any credential value.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Any, Optional

import _cli
from _cli import CliError
from _constants import (
    DESTRUCTIVE_MANUAL_NOTES,
    DOC_REFS,
    ERROR_SIGNATURES,
    FAQ_TOPICS,
    GPU_FAMILY_PATTERNS,
    GRID_FAMILIES,
    GUEST_CHECK_COMMANDS,
    HANDOFF_ROUTING,
    MAX_INSTANCE_IDS,
    MAX_PAGE_SIZE,
)

_REGION_RE = re.compile(r"^[a-z]{2}-[a-z]{1,}(-[a-z0-9]+){0,3}$")
_INSTANCE_ID_RE = re.compile(r"^i-[a-z0-9]{6,40}$")
_INSTANCE_TYPE_RE = re.compile(r"^ecs\.[a-z0-9][a-z0-9._-]{1,60}$")
_ZONE_RE = re.compile(r"^[a-z]{2}-[a-z]{1,}(-[a-z0-9]+){1,4}$")

# Permission-shaped error codes: the platform-authentication vocabulary used
# by this skill is NoPermission / ImplicitDeny (never the other common
# envelope literal).
_PERMISSION_MARKERS = ("nopermission", "implicitdeny", "denied",
                       "unauthorized", "nosigninpermission")


# ---------------------------------------------------------------------------
# Small pure helpers (unit-testable, model-free decisions)
# ---------------------------------------------------------------------------

def classify_gpu_family(instance_type: str) -> Optional[str]:
    """Return the GPU family description for an instance type, or None when
    the type is not a GPU/heterogeneous family. Pure function."""
    t = (instance_type or "").strip().lower()
    for prefix, desc in GPU_FAMILY_PATTERNS:
        if t.startswith(prefix):
            return desc
    return None


def is_grid_family(instance_type: str) -> bool:
    """True when the family is a GRID vGPU (virtual / shared GPU) family."""
    t = (instance_type or "").strip().lower()
    return t.startswith(GRID_FAMILIES)


def triage_error(text: str) -> list[dict]:
    """Match customer-visible error text against the embedded signature
    table. Returns every matching signature entry (may be >1). Pure
    function; a non-match returns [] (the caller then routes by handoff
    patterns or asks for the guest checklist)."""
    hay = (text or "").lower()
    hits = []
    for sig in ERROR_SIGNATURES:
        if any(p in hay for p in sig["patterns"]):
            hits.append(sig)
    return hits


def match_handoff(text: str) -> list[dict]:
    """Route out-of-axis symptom wording to the neighboring skill."""
    hay = (text or "").lower()
    return [h for h in HANDOFF_ROUTING
            if any(p in hay for p in h["patterns"])]


def is_permission_error(code: str, message: str = "") -> bool:
    hay = f"{code} {message}".lower()
    return any(marker in hay for marker in _PERMISSION_MARKERS)


# Boundary assertions for the pure decision functions (normal / boundary /
# invalid inputs). They run at import; a failure means the routing table or
# a regex contract broke.
assert classify_gpu_family("ecs.gn6v-c8g1.16xlarge") is not None
assert classify_gpu_family("ecs.ebmgn8is.32xlarge") is not None
assert classify_gpu_family("ecs.vgn6i-vws-m8.2xlarge") is not None
assert classify_gpu_family("ecs.sgn7i-vws-m2s.4xlarge") is not None
assert classify_gpu_family("ecs.u1-c1m2.large") is None
assert classify_gpu_family("g6.large") is None          # must carry ecs.
assert classify_gpu_family("") is None
assert classify_gpu_family(None) is None
assert is_grid_family("ecs.sgn6i-vws-m2.7xlarge") is True
assert is_grid_family("ecs.gn7i-c8g1.2xlarge") is False
assert len(triage_error("NVIDIA-SMI has failed because it couldn't "
                        "communicate with the NVIDIA driver.")) == 1
assert triage_error("totally unrelated text") == []
assert triage_error(None) == []
assert match_handoff("my instance is stuck in operating system starting")
assert _REGION_RE.match("cn-hangzhou") and not _REGION_RE.match("CN_HANG")
assert _INSTANCE_ID_RE.match("i-bp1f9q3m4wrr898eofyl")
assert not _INSTANCE_ID_RE.match("i-; rm -rf /")
assert _INSTANCE_TYPE_RE.match("ecs.gn6v-c10g1.20xlarge")
assert not _INSTANCE_TYPE_RE.match("gn6v")
assert _ZONE_RE.match("cn-hangzhou-k") and not _ZONE_RE.match("hangzhou")


# ---------------------------------------------------------------------------
# Evidence collectors (each degrades independently, rule 7.6.1 timeouts
# live in _cli)
# ---------------------------------------------------------------------------

class Evidence:
    """Accumulates query results, errors and [WARN] degradation marks."""

    def __init__(self) -> None:
        self.data: dict[str, Any] = {}
        self.errors: list[dict] = []

    def warn(self, step: str, err: CliError) -> None:
        category = "permission" if is_permission_error(err.code, str(err)) \
            else "api_error"
        line = f"[WARN] {step}: {err.code or 'Error'}: {str(err)[:200]}"
        if category == "permission":
            line += (" -- missing RAM action? See references/"
                     "ram-policies.md for the minimal policy.")
        print(line, file=sys.stderr)
        self.errors.append({"step": step, "category": category,
                            "code": err.code, "message": str(err)[:300]})


def fetch_instances(region: str, instance_ids: list[str],
                    profile: Optional[str], ev: Evidence) -> list[dict]:
    """DescribeInstances filtered by explicit ids (read-only)."""
    try:
        body = _cli.call("ecs", "DescribeInstances", {
            "RegionId": region,
            "InstanceIds": json.dumps(instance_ids),
            "PageSize": MAX_PAGE_SIZE,
        }, region=region, profile=profile)
        items = _cli._dig(body, ["Instances", "Instance"])
        rows = items if isinstance(items, list) else []
        if instance_ids:
            # Only the records naming an asked-for id are usable here; a row for
            # another instance would put GPU findings on the wrong machine.
            wanted = {str(i) for i in instance_ids}
            rows = [row for row in rows
                    if str(row.get("InstanceId") or "") in wanted]
        return rows
    except CliError as e:
        ev.warn("DescribeInstances", e)
        return []


def fetch_instance_status(region: str, instance_ids: list[str],
                          profile: Optional[str], ev: Evidence) -> dict:
    """DescribeInstanceStatus (light state-machine read, read-only)."""
    params: dict[str, Any] = {"RegionId": region}
    for i, iid in enumerate(instance_ids[:MAX_INSTANCE_IDS], start=1):
        params[f"InstanceId.{i}"] = iid
    try:
        body = _cli.call("ecs", "DescribeInstanceStatus", params,
                         region=region, profile=profile)
        items = _cli._dig(body, ["InstanceStatuses", "InstanceStatus"])
        return {str(x.get("InstanceId")): str(x.get("Status"))
                for x in items if isinstance(x, dict)}
    except CliError as e:
        ev.warn("DescribeInstanceStatus", e)
        return {}


def fetch_instance_type(region: str, instance_type: str,
                        profile: Optional[str],
                        ev: Evidence) -> Optional[dict]:
    """DescribeInstanceTypes filtered to one type (read-only spec read)."""
    try:
        body = _cli.call("ecs", "DescribeInstanceTypes", {
            "RegionId": region,
            "InstanceTypes.1": instance_type,
        }, region=region, profile=profile)
        items = _cli._dig(body, ["InstanceTypes", "InstanceType"])
        for x in items or []:
            if isinstance(x, dict) and str(
                    x.get("InstanceTypeId") or x.get("InstanceType")
                    ) == instance_type:
                return x
        return {} if items is not None else None
    except CliError as e:
        ev.warn("DescribeInstanceTypes", e)
        return None


def fetch_availability(region: str, instance_type: str,
                       zone: Optional[str], profile: Optional[str],
                       ev: Evidence) -> Optional[list[dict]]:
    """DescribeAvailableResource for one instance type (read-only).
    Returns a list of per-zone verdict rows, or None on hard failure."""
    params: dict[str, Any] = {
        "RegionId": region,
        "DestinationResource": "InstanceType",
        "InstanceType": instance_type,
    }
    if zone:
        params["ZoneId"] = zone
    try:
        body = _cli.call("ecs", "DescribeAvailableResource", params,
                         region=region, profile=profile)
        zones = _cli._dig(body, ["AvailableZones", "AvailableZone"]) or []
        rows: list[dict] = []
        for z in zones:
            if not isinstance(z, dict):
                continue
            zid = str(z.get("ZoneId") or "")
            resources = _cli._dig(
                z, ["AvailableResources", "AvailableResource"]) or []
            hit = None
            for res in resources:
                if not isinstance(res, dict):
                    continue
                supported = _cli._dig(
                    res, ["SupportedResources", "SupportedResource"]) or []
                for sup in supported:
                    if isinstance(sup, dict) and str(
                            sup.get("Value") or "") == instance_type:
                        hit = sup
                        break
                if hit:
                    break
            rows.append({
                "zone_id": zid,
                "zone_status": str(z.get("Status") or ""),
                "match_status": str((hit or {}).get("Status") or "not-listed"),
                "match_status_category": str(
                    (hit or {}).get("StatusCategory") or ""),
            })
        return rows
    except CliError as e:
        ev.warn("DescribeAvailableResource", e)
        return None


# ---------------------------------------------------------------------------
# Report rendering helpers
# ---------------------------------------------------------------------------

def finish(mode: str, ev: Evidence, findings: list[str],
           next_action: str, ok_core: bool, *,
           data: Optional[dict] = None, as_json: bool = False,
           manual_steps: Optional[list[str]] = None) -> int:
    """Emit the conclusion (human or JSON) and the mandatory STATUS /
    NEXT_ACTION contract lines. Returns the process exit code."""
    data = data or {}
    if ev.errors:
        status = "OK" if ok_core else "FAIL"
        if ok_core:
            status = "DEGRADED"
    else:
        status = "OK" if ok_core else "FAIL"
    if as_json:
        print(json.dumps({
            "mode": mode,
            "status": status,
            "auto_filled": data.get("auto_filled", {}),
            "findings": findings,
            "manual_steps": manual_steps or [],
            "errors": ev.errors,
            "data": {k: v for k, v in data.items()
                     if k != "auto_filled"},
            "next_action": next_action,
        }, indent=2, ensure_ascii=False))
    else:
        print("=" * 70)
        print(f" GPU diagnosis report -- mode: {mode}")
        print("=" * 70)
        for f in findings:
            print(f" - {f}")
        if manual_steps:
            print("\nManual steps (customer-executed, guidance only):")
            for i, s in enumerate(manual_steps, 1):
                print(f"  {i}. {s}")
        if ev.errors:
            print("\n## Graceful Degradation Log")
            for e in ev.errors:
                print(f" - [{e['category']}] {e['step']}: "
                      f"{e['code'] or 'Error'}: {e['message']}")
        print("\nSummary")
        print("-------")
        print("What was checked : the findings above, from whitelisted "
              "read-only queries and embedded tier knowledge only.")
        print("Evidence limits  : guest-side driver state is NOT visible "
              "to cloud APIs; it is covered by the self-check checklist "
              "and customer paste-back, never auto-executed.")
        print(next_action)
    print(f"\nSTATUS: {status}")
    print(f"NEXT_ACTION: {next_action}")
    return 0 if status in ("OK", "DEGRADED") else 1


# ---------------------------------------------------------------------------
# Mode implementations
# ---------------------------------------------------------------------------

def run_self_check_list(os_name: str, as_json: bool) -> int:
    """Emit the guest-side READ-ONLY self-check checklist (no cloud call)."""
    key = "windows" if os_name == "windows" else "linux"
    rows = GUEST_CHECK_COMMANDS[key]
    findings = [
        f"OS branch: {key}. All commands below are read-only device/driver "
        f"state queries.",
        "NONE of these commands is on the currently approved low-risk "
        "execution whitelist for this tier, so this skill MUST NOT "
        "auto-dispatch them (no RunCommand channel is enabled): run them "
        "yourself (or paste this list to the instance operator) and share "
        "the output back for interpretation.",
        "Before ANY driver install/reinstall (not these checks): create a "
        "system-disk snapshot first ("
        + DOC_REFS["snapshot-create"][1] + "; billing "
        + DOC_REFS["snapshot-billing"][1] + "; delete when done "
        + DOC_REFS["snapshot-delete"][1] + "). A freshly created, "
        "data-less instance can skip the snapshot.",
    ]
    ev = Evidence()
    if as_json:
        return finish("self-check-list", ev, findings,
                      "paste the command outputs back and rerun "
                      "--triage-error with any error line seen", True,
                      as_json=True,
                      data={"os": key,
                            "commands": [{"cmd": c, "shows": s}
                                         for c, s in rows]})
    print("=" * 70)
    print(f" Guest read-only self-check checklist ({key})")
    print("=" * 70)
    for c, s in rows:
        print(f"\n  $ {c}\n      shows: {s}")
    print("\nHow to use   : run each command inside the instance "
          "(Linux via SSH/Workbench terminal, Windows via RDP), copy the "
          "full output back here.")
    print("Why manual   : these guest commands are outside the approved "
          "auto-execution whitelist for this tier; the skill prints them "
          "for you, never runs them.")
    for f in findings:
        print(f" - {f}")
    print("\nSTATUS: OK")
    print("NEXT_ACTION: paste the outputs back; then run this script with "
          "--triage-error \"<the failing line>\" for classification")
    return 0


def run_triage(error_text: str, as_json: bool) -> int:
    """Classify a customer-pasted error string; pure local knowledge."""
    ev = Evidence()
    handoffs = match_handoff(error_text)
    hits = triage_error(error_text)
    findings: list[str] = []
    manual: list[str] = []
    for h in handoffs:
        findings.append(f"Out-of-axis symptom detected -> use the "
                        f"{h['skill']} skill for it. {h['note']}")
    if hits:
        for sig in hits:
            findings.append(f"Match [{sig['id']}] verdict={sig['verdict']}: "
                            f"{sig['meaning']}")
            manual.extend(sig["remediation"])
    else:
        findings.append(
            "No known signature matched this text. Next: capture the "
            "exact failing line plus the guest self-check checklist "
            "output (--self-check-list), and confirm the cloud side with "
            "--instance-id. Do NOT invent a root cause from an "
            "unrecognized string.")
        manual.append("Run --self-check-list and paste the outputs back.")
    if hits:
        human_only = "; ".join(name for name, _ in DESTRUCTIVE_MANUAL_NOTES)
        findings.append(
            "Destructive paths are guidance-only and never executed by "
            "this skill: " + human_only + " -- see "
            "references/whitelist-and-confirm.md for the confirmation "
            "wording and the snapshot-first rule.")
    if not hits and not handoffs:
        ok_core = True   # an honest "no match" is still a usable conclusion
    else:
        ok_core = True
    return finish("triage-error", ev, findings,
                  "verify the cloud side with --instance-id/--instance-type, "
                  "then follow the manual steps; destructive resets stay "
                  "human-only", ok_core, as_json=as_json,
                  data={"error_text": error_text,
                        "matched": [s["id"] for s in hits],
                        "handoff": [h["skill"] for h in handoffs]},
                  manual_steps=manual)


def run_faq(topic: Optional[str], as_json: bool) -> int:
    ev = Evidence()
    if topic:
        entry = FAQ_TOPICS.get(topic)
        if not entry:
            findings = [f"Unknown topic '{topic}'. Known topics: "
                        + ", ".join(sorted(FAQ_TOPICS))]
            return finish("faq", ev, findings,
                          "rerun with --list-topics or a known topic key",
                          False, as_json=as_json)
        if as_json:
            print(json.dumps({"topic": topic, "status": "OK", **entry},
                             indent=2, ensure_ascii=False))
        else:
            print("=" * 70)
            print(f" FAQ [{topic}]  Q: {entry['question']}")
            print("=" * 70)
            print(entry["answer"])
        print("\nSTATUS: OK")
        print("NEXT_ACTION: ground any follow-up in cloud data via "
              "--instance-id / --instance-type before advising further")
        return 0
    if as_json:
        print(json.dumps({k: v["question"] for k, v in FAQ_TOPICS.items()},
                         indent=2, ensure_ascii=False))
    else:
        print("Embedded FAQ topics:")
        for k, v in sorted(FAQ_TOPICS.items()):
            print(f"  {k:28s} {v['question']}")
    print("\nSTATUS: OK")
    print("NEXT_ACTION: rerun with --topic <key>")
    return 0


def run_spec_lookup(region: str, instance_type: str, profile: Optional[str],
                    as_json: bool) -> int:
    """C5/C3: GPU parameters of one instance type (or 'not in catalog')."""
    ev = Evidence()
    uid = _cli.resolve_account_id(region=region, profile=profile)
    if uid:
        ev.data["account_uid"] = uid
    else:
        ev.warn("sts:GetCallerIdentity", CliError(
            "identity pre-check unavailable; spec lookup continues without "
            "the UID trace label"))
    spec = fetch_instance_type(region, instance_type, profile, ev)
    family = classify_gpu_family(instance_type)
    findings: list[str] = []
    manual: list[str] = []
    ok_core = True
    if spec is None:
        verdict = "query_failed"
    elif not spec:
        verdict = "not_in_public_catalog"
    else:
        verdict = "found"
    if verdict == "found":
        gpu_amount = spec.get("GPUAmount")
        gpu_spec = spec.get("GPUSpec")
        findings.append(
            f"Instance type {instance_type}: family "
            f"{spec.get('InstanceTypeFamily', '?')}, "
            f"{spec.get('CpuCoreCount', '?')} vCPU, "
            f"{spec.get('MemorySize', '?')} GiB memory")
        if gpu_amount:
            gpu_str = str(gpu_spec or "model string not reported")
            findings.append(
                f"GPU: {gpu_amount} x '{gpu_str}' (per "
                f"DescribeInstanceTypes). Exact chip model, memory "
                f"size/bandwidth and NVLink/PCIe figures: cite the "
                f"official family table -- "
                + DOC_REFS["gpu-compute-vgpu"][1])
        else:
            findings.append("GPU amount = 0: this type has NO GPU even if "
                            "its name looks similar to a GPU family.")
        if family and is_grid_family(instance_type):
            findings.append("vGPU/GRID family: requires the matching GRID "
                            "driver, not the data-center Tesla driver.")
        ev.data["spec"] = spec
    elif verdict == "not_in_public_catalog":
        ok_core = True
        findings.append(
            f"DescribeInstanceTypes returned NO entry for "
            f"{instance_type}: verdict 'not found in the public catalog'. "
            f"Possible causes: internal codename, not on sale in this "
            f"region, or a naming confusion. This skill does NOT guess "
            f"specs for such a name -- route the final answer to a human "
            f"offline ticket if the customer insists on parameters.")
        manual.append("Confirm the exact public type name in the instance-"
                      "family documentation: "
                      + DOC_REFS["instance-families"][1])
        if family:
            findings.append("Note: the name matches the GPU-family naming "
                            "rule, so it is plausibly a GPU family that is "
                            "simply not public under this exact string.")
    else:
        ok_core = False
        findings.append("DescribeInstanceTypes failed; see degradation "
                        "log. No spec verdict is possible from nothing.")
    return finish("spec-lookup", ev, findings,
                  "for buyability use --check-stock; for driver state on a "
                  "running instance use --self-check-list", ok_core,
                  as_json=as_json,
                  data={"instance_type": instance_type, "verdict": verdict,
                        "gpu_family_by_naming": bool(family),
                        "auto_filled": {"region": region,
                                        "uid": uid or "unavailable"}},
                  manual_steps=manual)


def run_check_stock(region: str, instance_type: str, zone: Optional[str],
                    profile: Optional[str], as_json: bool) -> int:
    """C4: read-only stock / visibility pre-screen (never touches quotas)."""
    ev = Evidence()
    rows = fetch_availability(region, instance_type, zone, profile, ev)
    findings: list[str] = []
    manual: list[str] = []
    ok_core = True
    if rows is None:
        ok_core = False
        findings.append("DescribeAvailableResource failed; see degradation "
                        "log. No availability verdict; check the console "
                        "purchase page as fallback.")
        verdict = "query_failed"
    elif not rows:
        verdict = "not_listed"
        findings.append(
            f"{instance_type} is not listed as available in region "
            f"{region}" + (f" (zone {zone})" if zone else "") + ": either "
            "the family is not offered there, or the account cannot see it "
            "(allowlist/whitelist gating is an approval process -- see "
            "references/whitelist-and-confirm.md). Stock cannot be "
            "created by any query.")
        manual.append("Try another region/zone with --check-stock, or ask "
                      "sales/whitelist approval through the console "
                      "ticket channel (human process).")
    else:
        verdict = "listed"
        for r in rows:
            findings.append(
                f"zone {r['zone_id']}: zone status {r['zone_status'] or '?'}, "
                f"type status {r['match_status']}"
                + (f" (category {r['match_status_category']})"
                   if r["match_status_category"] else ""))
        available = [r for r in rows if r["match_status"] == "Available"]
        soldout = [r for r in rows if r["match_status"] not in
                   ("Available", "not-listed")]
        if available:
            findings.append("Purchasable now (per API): "
                            + ", ".join(r["zone_id"] for r in available))
        if soldout:
            findings.append("Sold out / not purchasable now in: "
                            + ", ".join(r["zone_id"] for r in soldout)
                            + " -- a buy attempt there returns "
                              "OperationDenied.NoStock; retry later or "
                              "change zone/region.")
    return finish("check-stock", ev, findings,
                  "same-family instance-type change requires target stock; "
                  "CPU-to-GPU cross-family change is unsupported -- see "
                  "--topic cpu-to-gpu-change", ok_core, as_json=as_json,
                  data={"region": region, "instance_type": instance_type,
                        "zone": zone or "all zones in region",
                        "verdict": verdict, "zones": rows},
                  manual_steps=manual)


def run_instance_check(region: str, instance_ids: list[str],
                       profile: Optional[str], as_json: bool) -> int:
    """C3/C1 pre-screen: attribution, GPU attribute, state, driver context."""
    ev = Evidence()
    uid = _cli.resolve_account_id(region=region, profile=profile)
    if uid:
        ev.data["account_uid"] = uid
    else:
        ev.warn("sts:GetCallerIdentity", CliError(
            "identity pre-check unavailable; continue without UID label"))
    instances = fetch_instances(region, instance_ids, profile, ev)
    found = {str(i.get("InstanceId")): i for i in instances
             if isinstance(i, dict)}
    statuses = fetch_instance_status(region, instance_ids, profile, ev)
    findings: list[str] = []
    manual: list[str] = []
    per_instance: dict[str, Any] = {}
    for iid in instance_ids:
        info = found.get(iid)
        entry: dict[str, Any] = {}
        if info is None:
            findings.append(
                f"{iid}: not visible under the current credential (UID "
                f"{uid or '?'}) in region {region}. Either it is in "
                f"another region, or it belongs to another account -- a "
                f"cross-account request must be re-filed by that "
                f"account (this skill never guesses).")
            entry["presence"] = "not_visible"
            per_instance[iid] = entry
            continue
        itype = str(info.get("InstanceType") or "")
        family = classify_gpu_family(itype)
        status = statuses.get(iid, str(info.get("Status") or "?"))
        entry.update({
            "instance_type": itype,
            "os_name": str(info.get("OSName") or info.get("OSType") or "?"),
            "status": status,
            "zone_id": str(info.get("ZoneId") or "?"),
            "instance_charge_type": str(
                info.get("InstanceChargeType") or "?"),
            "gpu_family_by_naming": bool(family),
        })
        findings.append(f"{iid}: type {itype}, OS "
                        f"{entry['os_name']}, status {status}, zone "
                        f"{entry['zone_id']}")
        if family:
            findings.append(f"{iid}: GPU/heterogeneous family ({family})"
                            + ("; GRID vGPU driver path applies"
                               if is_grid_family(itype) else
                               "; passthrough data-center driver path"))
            spec = fetch_instance_type(region, itype, profile, ev)
            if spec:
                entry["gpu_amount"] = spec.get("GPUAmount")
                entry["gpu_spec"] = spec.get("GPUSpec")
                spec_str = str(spec.get("GPUSpec") or "n/a")
                findings.append(f"{iid}: cloud side reports GPUAmount="
                                f"{spec.get('GPUAmount')} "
                                f"(spec string: {spec_str}). NOTE: cloud "
                                f"APIs cannot prove the driver is "
                                f"installed/loaded inside the guest -- "
                                f"use --self-check-list and paste the "
                                f"output back.")
            else:
                findings.append(f"{iid}: spec lookup degraded (see log); "
                                f"GPU presence rests on family naming.")
        else:
            findings.append(f"{iid}: NOT a GPU family (e.g. general "
                            f"compute). A customer 'no GPU' complaint is "
                            f"answered here: this instance type has no "
                            f"GPU at all, and CPU-to-GPU instance change "
                            f"is unsupported -- see --topic "
                            f"cpu-to-gpu-change.")
        if status in ("Starting", "Pending"):
            findings.append(
                f"{iid}: state {status} -- if this persists the primary "
                f"symptom is on the boot axis: use the "
                f"alibabacloud-ecs-high-frequency-issues: instance-state-diagnosis skill; driver "
                f"state CANNOT be verified while the OS has not finished "
                f"booting.")
        per_instance[iid] = entry
    # A clean "not visible under this credential" answer IS a usable
    # attribution conclusion (another region / another account) -- it only
    # becomes a FAIL when the DescribeInstances read itself failed.
    describe_ok = not any(e["step"] == "DescribeInstances"
                          for e in ev.errors)
    ok_core = bool(found) or describe_ok
    if not found:
        findings.append("No target instance resolved in this "
                        "region/account.")
    return finish("instance-check", ev, findings,
                  "run --self-check-list on the instance (manual) and, for "
                  "a driver error line, --triage-error; route boot-stuck "
                  "cases to the instance-state skill", ok_core,
                  as_json=as_json,
                  data={"region": region, "instance_ids": instance_ids,
                        "instances": per_instance,
                        "auto_filled": {"region": region,
                                        "uid": uid or "unavailable"}},
                  manual_steps=manual)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="gpu_driver_diagnosis.py",
        description="Read-only Alibaba Cloud ECS GPU driver / instance / "
                    "spec / stock diagnosis with guided guest self-checks",
    )
    p.add_argument("--region", default=None,
                   help="Region id, e.g. cn-hangzhou (required for cloud "
                        "modes)")
    p.add_argument("--instance-id", nargs="+", default=None,
                   metavar="ID", help="one or more i-xxx instance ids")
    p.add_argument("--instance-type", default=None,
                   help="instance type name, e.g. ecs.gn6v-c8g1.16xlarge")
    p.add_argument("--check-stock", action="store_true",
                   help="availability mode (with --instance-type)")
    p.add_argument("--zone", default=None,
                   help="optional zone id for --check-stock")
    p.add_argument("--triage-error", default=None, metavar="TEXT",
                   help="customer-visible error text to classify")
    p.add_argument("--self-check-list", action="store_true",
                   help="print the guest read-only self-check checklist")
    p.add_argument("--os", dest="os_name", default="linux",
                   choices=["linux", "windows"],
                   help="OS branch for --self-check-list")
    p.add_argument("--topic", default=None, help="FAQ topic key")
    p.add_argument("--list-topics", action="store_true",
                   help="list embedded FAQ topics")
    p.add_argument("--profile", default=None,
                   help="optional aliyun CLI credential profile name")
    p.add_argument("--json", action="store_true", help="JSON output")
    return p


def validate(args: argparse.Namespace) -> Optional[str]:
    """Parameter gate: returns an error string, or None when valid. Never
    guesses missing values."""
    if args.instance_id:
        if len(args.instance_id) > MAX_INSTANCE_IDS:
            return (f"too many --instance-id values (max "
                    f"{MAX_INSTANCE_IDS})")
        for iid in args.instance_id:
            if not _INSTANCE_ID_RE.match(iid):
                return f"invalid instance id: {iid!r}"
        return None if args.region else "missing --region"
    if args.check_stock:
        if not args.instance_type:
            return "--check-stock requires --instance-type"
        if not _INSTANCE_TYPE_RE.match(args.instance_type):
            return f"invalid instance type: {args.instance_type!r}"
        if not args.region:
            return "missing --region"
        if args.zone and not _ZONE_RE.match(args.zone):
            return f"invalid zone id: {args.zone!r}"
        return None
    if args.instance_type:
        if not _INSTANCE_TYPE_RE.match(args.instance_type):
            return f"invalid instance type: {args.instance_type!r}"
        return None if args.region else "missing --region"
    return None

# is_permission_error: only the platform's documented auth envelope (the exact
# vocabulary SKILL.md and references/ram-policies.md commit to -- NoPermission /
# ImplicitDeny / the *denied* and unauthorized literals), and never throttling /
# not-found / parameter noise. A silent widening here would mislabel transient
# errors as permission problems and send the customer chasing RAM policies.
assert is_permission_error("NoPermission")
assert is_permission_error("ImplicitDeny", "no explicit allow")
assert is_permission_error("AccessDenied")            # carries the *denied* marker
assert is_permission_error("", "sorry, access denied")  # marker may be in the message
assert not is_permission_error("Throttling.User")
assert not is_permission_error("InvalidInstanceId.NotFound")
assert not is_permission_error("MissingParameter")
assert not is_permission_error("", "")

# validate(): the parameter gate in front of every CLI path. Lock each branch
# so a flipped guard cannot let a malformed/hostile argument reach a subprocess
# and cannot wrongly reject a well-formed call.
def _ns(**kw):
    base = dict(instance_id=None, instance_type=None, region=None,
                zone=None, check_stock=False)
    base.update(kw)
    return argparse.Namespace(**base)


assert validate(_ns(instance_id=["i-bp1f9q3m4wrr898eofyl"],
                    region="cn-hangzhou")) is None
assert validate(_ns(instance_id=["i-bp1f9q3m4wrr898eofyl"])) == "missing --region"
assert "invalid instance id" in validate(
    _ns(instance_id=["i-; rm -rf /"], region="cn-hangzhou"))
assert "too many" in validate(
    _ns(instance_id=["i-a"] * (MAX_INSTANCE_IDS + 1), region="cn"))
assert validate(_ns(check_stock=True, instance_type="ecs.gn6v-c8g1.16xlarge",
                    region="cn-hangzhou")) is None
assert validate(_ns(check_stock=True, region="cn-hangzhou")) == \
    "--check-stock requires --instance-type"
assert "invalid instance type" in validate(
    _ns(check_stock=True, instance_type="gn6v", region="cn-hangzhou"))
assert validate(_ns(check_stock=True,
                    instance_type="ecs.gn6v-c8g1.16xlarge")) == "missing --region"
assert "invalid zone id" in validate(
    _ns(check_stock=True, instance_type="ecs.gn6v-c8g1.16xlarge",
        region="cn-hangzhou", zone="hangzhou"))
assert validate(_ns(instance_type="ecs.gn6v-c8g1.16xlarge",
                    region="cn-hangzhou")) is None
assert "invalid instance type" in validate(
    _ns(instance_type="bad", region="cn-hangzhou"))
assert validate(_ns()) is None


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    selected = [bool(args.instance_id), bool(args.check_stock),
                bool(args.instance_type) and not args.check_stock,
                bool(args.triage_error),
                args.self_check_list, bool(args.topic),
                args.list_topics]
    if sum(selected) > 1:
        parser.error("modes are mutually exclusive; pick exactly one "
                     "(--instance-id | --instance-type [--check-stock] | "
                     "--triage-error | --self-check-list | --topic | "
                     "--list-topics)")
    if not any(selected):
        parser.error("no mode selected; pick one of --instance-id / "
                     "--instance-type [--check-stock] / --triage-error / "
                     "--self-check-list / --topic / --list-topics")

    if args.self_check_list:
        return run_self_check_list(args.os_name, args.json)
    if args.triage_error is not None:
        return run_triage(args.triage_error, args.json)
    if args.list_topics or args.topic:
        return run_faq(args.topic, args.json)

    err = validate(args)
    if err:
        print(f"[ERROR] {err}", file=sys.stderr)
        print("STATUS: FAIL")
        print("NEXT_ACTION: ask the user for the missing input; never "
              "guess a region or resource id")
        return 1

    if args.region and not _REGION_RE.match(args.region):
        print(f"[ERROR] invalid region id: {args.region!r}", file=sys.stderr)
        print("STATUS: FAIL")
        print("NEXT_ACTION: provide a region id like cn-hangzhou")
        return 1

    _cli.check_cli_available()

    if args.instance_id:
        return run_instance_check(args.region, args.instance_id,
                                  args.profile, args.json)
    if args.check_stock:
        return run_check_stock(args.region, args.instance_type, args.zone,
                               args.profile, args.json)
    return run_spec_lookup(args.region or "", args.instance_type,
                           args.profile, args.json)


if __name__ == "__main__":
    sys.exit(main())
