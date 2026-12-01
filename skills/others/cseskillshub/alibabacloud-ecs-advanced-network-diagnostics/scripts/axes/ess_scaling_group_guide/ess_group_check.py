#!/usr/bin/env python3
"""
ess_group_check.py -- Single entry point of the ESS scaling-group guide skill
=============================================================================
SECURITY: READ-ONLY. This script only dispatches the whitelisted read-only
actions (ecs DescribeInstances / DescribeInstanceStatus /
DescribeAvailableResource and the sts caller-identity read) through the
shared CLI layer. It never mutates any resource, never executes anything
inside an instance, and never reads, prints or passes credential material --
the aliyun CLI default credential chain resolves authentication.

Modes (mutually exclusive):
  --instance-facts   ECS-side facts for named instances (and/or one image),
                     interpreted in the fixed layered order.
  --stock-check      Capacity sellability snapshot for an instance type
                     (optionally narrowed to one zone).
  --guidance         Embedded symptom guidance for a scaling-group scenario
                     (offline knowledge routing, no cloud call).
  --list-symptoms    Print the symptom routing keys.

Labels (echoed into the report, never queried here):
  --scaling-group asg-... / --scaling-configuration asc-... /
  --scaling-activity asa-... / --request-id ...

Output contract: sections for humans, or one JSON object with --json; every
run ends with `STATUS: OK|DEGRADED|FAIL` and `NEXT_ACTION: <instruction>`.
Exit codes: 0 conclusion produced (OK/DEGRADED), 1 no usable conclusion,
2 argparse usage error.

Examples:
  python3 ess_group_check.py --region cn-hangzhou --instance-facts \
      --instances i-bp1a,i-bp1b
  python3 ess_group_check.py --region cn-hangzhou --stock-check \
      --instance-type ecs.g7.large --zone cn-hangzhou-j
  python3 ess_group_check.py --guidance --symptom instance-unavailable
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Any, Optional

import _cli
from _constants import (
    CUSTOMER_SELF_CHECK,
    DEGRADE_RULES,
    ESS_READ_NOTE,
    GUEST_LAYER_DISCLAIMER,
    LAYERED_ORDER,
    LAYERED_ORDER_NOTE,
    PRESERVE_NOTE,
    SKILL_NAME,
    STOCK_TIMING_NOTE,
    SYMPTOM_GUIDANCE,
    VISIBILITY_NOTE,
)

_REGION_RE = re.compile(r"^[a-z][a-z0-9-]{1,28}$")
_INSTANCE_ID_RE = re.compile(r"^i-[a-z0-9]{4,40}$")
_IMAGE_ID_RE = re.compile(r"^(m|s)-[a-z0-9]{4,40}$")
_TYPE_RE = re.compile(r"^[a-z0-9][a-z0-9.-]{1,60}$")
_RESOURCE_ID_RE = re.compile(r"^(asg|asc|asa)-[a-z0-9]{4,40}$")

FAIL_STATUS = "FAIL"


# ---------------------------------------------------------------------------
# Input validation
# ---------------------------------------------------------------------------

def _validate_csv(value: str, pattern: re.Pattern, kind: str,
                  errors: list[str]) -> list[str]:
    items = [v.strip() for v in value.split(",") if v.strip()]
    if not items:
        errors.append(f"no {kind} ids provided")
        return []
    valid = []
    for item in items:
        if pattern.match(item):
            valid.append(item)
        else:
            errors.append(f"invalid {kind} id format: {item!r}")
    return valid


# ---------------------------------------------------------------------------
# Response-shape helpers
# ---------------------------------------------------------------------------

def _dig(obj: Any, path: list[str]) -> Any:
    node = obj
    for key in path:
        if not isinstance(node, dict):
            return None
        node = node.get(key)
    return node


def _record(errors: list[dict], action: str, e: _cli.CliError) -> None:
    code = e.code or "Unknown"
    errors.append({"action": action, "code": code,
                   "message": str(e)[:300]})
    hint = ""
    if "nopermission" in code.lower() or "denied" in str(e).lower():
        hint = (" -- report the missing action verbatim and attach the "
                "minimal policy from references/ram-policies.md")
    print(f"[WARN] {action} failed: {code}: {str(e)[:200]}{hint}",
          file=sys.stderr)


# ---------------------------------------------------------------------------
# ECS reads (whitelisted read-only actions only)
# ---------------------------------------------------------------------------

def read_instance_facts(region: str, instance_ids: list[str],
                        image_id: Optional[str], profile: Optional[str],
                        errors: list[dict]) -> tuple[list[dict], bool]:
    """DescribeInstances (paginated) + DescribeInstanceStatus cross-check.

    Returns (instance rows, status-read-ok flag)."""
    ok = True
    params: dict[str, Any] = {"RegionId": region}
    if instance_ids:
        params["InstanceIds"] = json.dumps(instance_ids)
    if image_id:
        params["ImageId"] = image_id
    try:
        rows = _cli.paginate_next_token(
            "ecs", "DescribeInstances", params, region=region,
            profile=profile, items_path=["Instances", "Instance"])
    except _cli.CliError as e:
        _record(errors, "DescribeInstances", e)
        return [], False

    status_map: dict[str, str] = {}
    if instance_ids:
        try:
            sp: dict[str, Any] = {"RegionId": region,
                                  "PageSize": 50, "PageNumber": 1}
            for idx, iid in enumerate(instance_ids[:50], start=1):
                sp[f"InstanceId.{idx}"] = iid
            body = _cli.call("ecs", "DescribeInstanceStatus", sp,
                             region=region, profile=profile)
            listed = _dig(body, ["InstanceStatuses", "InstanceStatus"]) or []
            for row in listed:
                if isinstance(row, dict):
                    status_map[str(row.get("InstanceId", ""))] = str(
                        row.get("Status", ""))
        except _cli.CliError as e:
            _record(errors, "DescribeInstanceStatus", e)
            ok = False

    seen = {str(r.get("InstanceId", "")) for r in rows if isinstance(r, dict)}
    out: list[dict] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        iid = str(row.get("InstanceId", ""))
        sgs = _dig(row, ["SecurityGroupIds", "SecurityGroupId"]) or []
        ips = _dig(row, ["VpcAttributes", "PrivateIpAddress", "IpAddress"]) or []
        out.append({
            "instance_id": iid,
            "status": str(row.get("Status", "")),
            "status_from_status_api": status_map.get(iid, ""),
            "instance_type": str(row.get("InstanceType", "")),
            "zone_id": str(row.get("ZoneId", "")),
            "image_id": str(row.get("ImageId", "")),
            "charge_type": str(row.get("InstanceChargeType", "")),
            "creation_time": str(row.get("CreationTime", "")),
            "security_group_ids": sgs,
            "private_ip_addresses": ips,
            "os_name": str(row.get("OSName", "")),
        })
    for iid in [i for i in instance_ids if i not in seen]:
        out.append({
            "instance_id": iid,
            "status": "NOT-VISIBLE",
            "note": VISIBILITY_NOTE,
        })
    return out, ok


def read_capacity(region: str, instance_type: Optional[str],
                  zone_id: Optional[str], charge_type: str,
                  profile: Optional[str],
                  errors: list[dict]) -> tuple[list[dict], bool]:
    """DescribeAvailableResource snapshot for one type (or all listed)."""
    params: dict[str, Any] = {
        "RegionId": region,
        "DestinationResource": "InstanceType",
        "InstanceChargeType": charge_type,
    }
    if instance_type:
        params["InstanceType"] = instance_type
    if zone_id:
        params["ZoneId"] = zone_id
    try:
        body = _cli.call("ecs", "DescribeAvailableResource", params,
                         region=region, profile=profile)
    except _cli.CliError as e:
        _record(errors, "DescribeAvailableResource", e)
        return [], False

    zones_out: list[dict] = []
    for zone in _dig(body, ["AvailableZones", "AvailableZone"]) or []:
        if not isinstance(zone, dict):
            continue
        entries: list[dict] = []
        for res in _dig(zone, ["AvailableResources", "AvailableResource"]) or []:
            if not isinstance(res, dict) or res.get("Type") != "InstanceType":
                continue
            for sup in _dig(res, ["SupportedResources", "SupportedResource"]) or []:
                if not isinstance(sup, dict):
                    continue
                value = str(sup.get("Value", ""))
                if instance_type and value != instance_type:
                    continue
                entries.append({
                    "instance_type": value,
                    "status": str(sup.get("Status", "")),
                    "status_category": str(sup.get("StatusCategory", "")),
                    "verdict": _capacity_verdict(str(sup.get("Status", "")),
                                                 str(sup.get("StatusCategory", ""))),
                })
        if entries or not instance_type:
            zones_out.append({
                "zone_id": str(zone.get("ZoneId", "")),
                "zone_status": str(zone.get("Status", "")),
                "resources": entries,
            })
    return zones_out, True


def _capacity_verdict(status: str, category: str) -> str:
    s, c = status.lower(), category.lower()
    if "soldout" in s or "without" in c:
        return "SOLD_OUT_OR_CLOSED"
    if "available" in s:
        if "closed" in c:
            return "SELLABLE_REDUCE_ONLY"
        if "stock" in c:
            return "SELLABLE"
        return "AVAILABLE_FIELDS_VERBATIM_CHECK"
    return "UNKNOWN_ECHO_RAW_FIELDS"


# ---------------------------------------------------------------------------
# Layered analysis (fixed decision discipline, no fabrication)
# ---------------------------------------------------------------------------

def analyze(rows: list[dict]) -> list[dict]:
    findings: list[dict] = []
    for row in rows:
        iid = row.get("instance_id", "?")
        status = row.get("status", "")
        if status == "NOT-VISIBLE":
            findings.append({
                "instance_id": iid,
                "layer": 1,
                "finding": "instance id is not visible in the queried "
                           "region / account / resource-group view",
                "conclusion": "visibility-scope question only: confirm the "
                              "region, account and resource-group view with "
                              "the customer; do NOT infer deletion",
            })
            continue
        if status == "Running":
            findings.append({
                "instance_id": iid,
                "layer": 2,
                "finding": "management-plane status is Running",
                "conclusion": "cloud layers 1-2 are clear; 'Running' is the "
                              "platform state and does NOT prove the guest "
                              "OS booted or any agent works -- any "
                              "remaining symptom is a layer-4 customer "
                              "self-check or handoff item",
            })
        else:
            findings.append({
                "instance_id": iid,
                "layer": 2,
                "finding": f"management-plane status is {status or 'Unknown'}",
                "conclusion": "non-Running state is already a cloud-side "
                              "conclusion: attribute to the scaling "
                              "activity / boot flow first; do NOT demand "
                              "guest self-checks yet (degrade rule 1)",
            })
    return findings


def _self_check_needed(rows: list[dict]) -> list[str]:
    if any(r.get("status") == "Running" for r in rows):
        return CUSTOMER_SELF_CHECK
    return []


# ---------------------------------------------------------------------------
# Renderers
# ---------------------------------------------------------------------------

def _print_list(title: str, items: list[str]) -> None:
    print(f"\n{title}")
    for item in items:
        print(f"  - {item}")


def render_guidance(payload: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print("=" * 70)
        print(f" GUIDANCE [{payload['title']}]")
        print("=" * 70)
        print("\nCloud reads this skill can run first:")
        for line in payload["read_first"]:
            print(f"  {line}")
        _print_list("Fixed steps:", payload["steps"])
        if payload["symptom"] == "instance-unavailable":
            _print_list("Scene preservation (customer-executed):",
                        [PRESERVE_NOTE])
        _print_list("Layered order (mandatory reading):", LAYERED_ORDER)
        print(f"\n{LAYERED_ORDER_NOTE}")
        print(f"\n{payload['ess_read_note']}")
        print(f"\nRe-verification: {payload['reverify']}")
        print(f"Scope limits: {payload['limits']}")
    print(f"\nSTATUS: {payload['status']}")
    print(f"NEXT_ACTION: {payload['next_action']}")


def render_report(payload: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        mode = payload.get("mode")
        print("=" * 70)
        print(f" {SKILL_NAME} -- read-only run (mode: {mode})")
        print("=" * 70)
        dp = payload.get("declared_params", {})
        print(f" Region view   : {dp.get('region', 'n/a')}")
        uid = payload.get("uid_label")
        print(" UID label     : "
              + (f"{uid} (auto-derived via the sts identity read)"
                 if uid else "unresolved"))
        print(f" Session id    : {payload.get('session_id')}")
        labels = {k: v for k, v in dp.items()
                  if k in ("scaling_group", "scaling_configuration",
                           "scaling_activity", "request_id") and v}
        if labels:
            print(f" Label inputs  : {json.dumps(labels)}  (echoed only -- "
                  "this skill does not query ESS resources)")

        if mode == "instance-facts":
            rows = payload.get("instances", [])
            print(f"\nInstance facts ({len(rows)} row(s)):")
            for row in rows:
                line = f"  - {row.get('instance_id')}: status={row.get('status')}"
                if row.get("status_from_status_api"):
                    line += f" (status api: {row['status_from_status_api']})"
                if row.get("status") != "NOT-VISIBLE":
                    line += (f" | type={row.get('instance_type')}"
                             f" zone={row.get('zone_id')}"
                             f" image={row.get('image_id')}"
                             f" charge={row.get('charge_type')}"
                             f" sgs={','.join(map(str, row.get('security_group_ids', []))) or '-'}")
                print(line)
                if row.get("note"):
                    print(f"      note: {row['note']}")
            print("\nLayered findings:")
            for f in payload.get("findings", []):
                print(f"  - L{f['layer']} {f['instance_id']}: {f['finding']}")
                print(f"      => {f['conclusion']}")
            _print_list("Degrade rules applied to this reading:",
                        payload.get("degrade_rules", []))
            print(f"\n{GUEST_LAYER_DISCLAIMER}")
            self_check = payload.get("self_check", [])
            if self_check:
                _print_list("Customer read-only self-check (only because "
                            "layer 1-2 are clear and the symptom lives in "
                            "the guest):", self_check)
            print(f"\n{payload['ess_read_note']}")

        elif mode == "stock-check":
            zones = payload.get("zones", [])
            if not zones:
                print("\nNo zone rows returned; echo the raw API result "
                      "before drawing conclusions (empty != blocked).")
            for zone in zones:
                print(f"\n Zone {zone.get('zone_id')} (zone status: "
                      f"{zone.get('zone_status')}):")
                if not zone.get("resources"):
                    print("   no matching type row returned -- read the "
                          "raw API output before concluding")
                for r in zone.get("resources", []):
                    print(f"   - {r['instance_type']}: verdict={r['verdict']} "
                          f"(status={r['status']}, "
                          f"category={r['status_category']})")
            print(f"\n{payload.get('timing_note', STOCK_TIMING_NOTE)}")

        if payload.get("errors"):
            print("\nGraceful degradation log:")
            for err in payload["errors"]:
                print(f"  [WARN] {err['action']}: {err['code']}")

        print("\nSummary\n-------")
        for line in payload.get("summary", []):
            print(line)

    print(f"\nSTATUS: {payload['status']}")
    print(f"NEXT_ACTION: {payload['next_action']}")


# ---------------------------------------------------------------------------
# Argument parsing & main flow
# ---------------------------------------------------------------------------

def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ess_group_check.py",
        description=(
            "Read-only ECS fact checks plus manual guidance for Auto "
            "Scaling (ESS) scaling-group scenarios. Never mutates "
            "anything and never runs inside instances."
        ),
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--instance-facts", action="store_true",
                      help="read ECS-side facts for named instances/image")
    mode.add_argument("--stock-check", action="store_true",
                      help="read capacity sellability for an instance type")
    mode.add_argument("--guidance", action="store_true",
                      help="print embedded guidance for a symptom category")
    mode.add_argument("--list-symptoms", action="store_true",
                      help="list the symptom routing keys and exit")

    parser.add_argument("--region", default=None,
                        help="Region id, e.g. cn-hangzhou (required for "
                             "facts / stock modes)")
    parser.add_argument("--instances", default=None,
                        help="comma-separated ECS instance ids (i-...)")
    parser.add_argument("--image-id", default=None,
                        help="filter facts by image id (m-...)")
    parser.add_argument("--instance-type", default=None,
                        help="instance type for --stock-check, e.g. "
                             "ecs.g7.large")
    parser.add_argument("--zone", default=None,
                        help="optional zone id to narrow --stock-check")
    parser.add_argument("--charge-type", default="PostPaid",
                        choices=["PostPaid", "PrePaid"],
                        help="charge type for the capacity read "
                             "(default PostPaid; declare it in reports)")
    parser.add_argument("--symptom", default=None,
                        choices=sorted(SYMPTOM_GUIDANCE.keys()),
                        help="guidance routing key (see --list-symptoms)")
    parser.add_argument("--scaling-group", default=None,
                        help="asg-... label echoed into the report only")
    parser.add_argument("--scaling-configuration", default=None,
                        help="asc-... label echoed into the report only")
    parser.add_argument("--scaling-activity", default=None,
                        help="asa-... label echoed into the report only")
    parser.add_argument("--request-id", default=None,
                        help="OpenAPI RequestId label, echoed only")
    parser.add_argument("--profile", default=None,
                        help="optional aliyun CLI credential profile name")
    parser.add_argument("--json", action="store_true", help="JSON output")
    return parser


def _fail(payload: dict, as_json: bool, lines: list[str] | None = None) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        for line in (lines or payload.get("param_errors", [])):
            print(f"  - {line}")
    print(f"\nSTATUS: {payload['status']}")
    print(f"NEXT_ACTION: {payload['next_action']}")
    sys.exit(1)


def main() -> None:
    parser = build_arg_parser()
    args = parser.parse_args()
    sid = _cli.session_id()

    if args.list_symptoms:
        for key in sorted(SYMPTOM_GUIDANCE):
            print(f"{key}: {SYMPTOM_GUIDANCE[key]['title']}")
        print("\nSTATUS: OK")
        print("NEXT_ACTION: rerun with --guidance --symptom <key>")
        sys.exit(0)

    if args.guidance:
        if not args.symptom:
            _fail({"mode": "guidance", "session_id": sid, "status": "FAIL",
                   "param_errors": ["--guidance requires --symptom <key>"],
                   "next_action": "run --list-symptoms and pick one key"},
                  args.json)
        g = SYMPTOM_GUIDANCE[args.symptom]
        render_guidance({
            "mode": "guidance",
            "session_id": sid,
            "symptom": args.symptom,
            "title": g["title"],
            "read_first": g["read_first"],
            "steps": g["steps"],
            "reverify": g["reverify"],
            "limits": g["limits"],
            "layered_order": LAYERED_ORDER,
            "ess_read_note": ESS_READ_NOTE,
            "status": "OK",
            "next_action": ("relay the guidance steps plus the "
                            "scaling-group console read instructions; run "
                            "--instance-facts / --stock-check once IDs "
                            "are available"),
        }, args.json)
        sys.exit(0)

    # Facts / stock modes need a valid region and well-formed ids.
    param_errors: list[str] = []
    if not args.region:
        param_errors.append("--region is required for this mode")
    elif not _REGION_RE.match(args.region):
        param_errors.append(f"invalid region id: {args.region!r}")

    instance_ids: list[str] = []
    if args.instances:
        instance_ids = _validate_csv(args.instances, _INSTANCE_ID_RE,
                                     "instance", param_errors)
    image_id: Optional[str] = None
    if args.image_id:
        if _IMAGE_ID_RE.match(args.image_id):
            image_id = args.image_id
        else:
            param_errors.append(f"invalid image id: {args.image_id!r}")
    if args.instance_facts and not (instance_ids or image_id):
        param_errors.append("--instance-facts needs --instances and/or "
                            "--image-id")
    if args.stock_check and args.instance_type and \
            not _TYPE_RE.match(args.instance_type):
        param_errors.append(f"invalid instance type: {args.instance_type!r}")
    if args.stock_check and args.zone and not _REGION_RE.match(args.zone):
        param_errors.append(f"invalid zone id: {args.zone!r}")
    for label, value in (("--scaling-group", args.scaling_group),
                         ("--scaling-configuration", args.scaling_configuration),
                         ("--scaling-activity", args.scaling_activity)):
        if value and not _RESOURCE_ID_RE.match(value):
            param_errors.append(f"invalid label {label}: {value!r}")

    if param_errors:
        _fail({"mode": "instance-facts" if args.instance_facts else "stock-check",
               "session_id": sid, "status": FAIL_STATUS,
               "param_errors": param_errors,
               "next_action": ("collect the missing or malformed inputs "
                               "from the customer and rerun")},
              args.json)

    errors: list[dict] = []
    # Cloud-reading modes only (guidance mode is offline and needs no CLI):
    # fail loudly with install guidance instead of raising on a missing binary.
    _cli.check_cli_available()
    uid = _cli.resolve_account_id(region=args.region, profile=args.profile)
    if not uid:
        errors.append({"action": "GetCallerIdentity",
                       "code": "CredentialUnresolved",
                       "message": "identity read failed; UID label omitted"})

    payload: dict[str, Any] = {
        "mode": "instance-facts" if args.instance_facts else "stock-check",
        "session_id": sid,
        "uid_label": uid,
        "declared_params": {
            "region": args.region,
            "instances": instance_ids,
            "image_id": image_id,
            "instance_type": args.instance_type,
            "zone": args.zone,
            "charge_type": args.charge_type if args.stock_check else None,
            "scaling_group": args.scaling_group,
            "scaling_configuration": args.scaling_configuration,
            "scaling_activity": args.scaling_activity,
            "request_id": args.request_id,
        },
        "ess_read_note": ESS_READ_NOTE,
        "errors": errors,
    }

    if args.instance_facts:
        rows, status_ok = read_instance_facts(args.region, instance_ids,
                                              image_id, args.profile, errors)
        payload["instances"] = rows
        payload["findings"] = analyze(rows)
        payload["degrade_rules"] = DEGRADE_RULES
        payload["self_check"] = _self_check_needed(rows)
        ran_all = bool(rows)
        fully_ok = status_ok
    else:
        zones, cap_ok = read_capacity(args.region, args.instance_type,
                                      args.zone, args.charge_type,
                                      args.profile, errors)
        payload["zones"] = zones
        payload["timing_note"] = STOCK_TIMING_NOTE
        ran_all = bool(zones)
        fully_ok = cap_ok

    if not ran_all:
        payload["status"] = "FAIL"
        payload["summary"] = ["no usable cloud evidence: every read failed "
                              "or returned nothing parseable"]
        payload["next_action"] = ("check the credential chain (aliyun "
                                  "configure), the region view and the RAM "
                                  "grants in references/ram-policies.md, "
                                  "then rerun")
    elif errors:
        payload["status"] = "DEGRADED"
        payload["summary"] = [f"partial evidence collected in "
                              f"{args.region}; {len(errors)} read(s) "
                              f"degraded (see the log above)"]
        payload["next_action"] = ("relay the obtained facts plus the "
                                  "degradation log; fix the named "
                                  "permission or retry, then rerun the "
                                  "same command for re-verification")
    elif not fully_ok:
        payload["status"] = "DEGRADED"
        payload["summary"] = [f"primary facts collected in {args.region}; "
                              f"the status cross-check degraded"]
        payload["next_action"] = "continue with DescribeInstances status only"
    else:
        payload["status"] = "OK"
        payload["summary"] = [f"all whitelisted reads succeeded for region "
                              f"{args.region}"]
        payload["next_action"] = ("compose the report: layered findings "
                                  "first, then guidance steps, then the "
                                  "re-verification path")

    render_report(payload, args.json)
    sys.exit(0 if payload["status"] in ("OK", "DEGRADED") else 1)


if __name__ == "__main__":
    main()
