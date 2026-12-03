#!/usr/bin/env python3
"""
collect_integration_context.py -- Single entry point for the evidence baseline
==============================================================================
SECURITY
--------
* Issues query-class calls only (instance inventory, instance status, target
  region sellability, Cloud Assistant availability) plus the STS identity check.
  Every action is whitelisted in ``_constants.ALLOWED_ACTIONS`` and enforced in
  ``_cli.assert_action_permitted``; a request outside it raises instead of
  falling back to an ad-hoc CLI command.
* Sends nothing that is not needed to answer the integration question: region
  id, instance ids, an optional instance type, an optional bucket or endpoint
  host name, and the per-run observability session id.
* Never reads, prints or accepts an AccessKey, SecretKey or session token, and
  never asks the customer for a server, panel or database password.
* Output is a report only. Nothing in this skill changes anything anywhere: the
  in-guest facts this tier needs are collected by handing the customer one
  read-only inspection command at a time (``guest_evidence.py``) and reading
  what they paste back, and every configuration change stays in their console.

Usage
-----
  python3 scripts/collect_integration_context.py --region cn-qingdao \
      --scenario oss-mount --instance-id i-m5e0bwf05ha3example --bucket my-bucket
  python3 scripts/collect_integration_context.py --region cn-shenzhen \
      --scenario cross-region-rds --target-region cn-guangzhou --json

Exit codes: 0 = OK or DEGRADED conclusion produced; 1 = no usable conclusion;
2 = argparse usage error.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Optional

import _cli
from _constants import (
    COMMAND_TYPE_BY_OS,
    DEFAULT_REGION,
    MAX_INSTANCE_ROWS,
    OSS_ENDPOINT_HINT,
    checklist_names,
    cloud_assistant_ready,
    get_scenario,
    is_valid_instance_id,
    is_valid_region,
    looks_like_openapi_request_id,
    match_handoff,
    scenario_keys,
)


# ---------------------------------------------------------------------------
# Endpoint / host parsing (pure, offline)
# ---------------------------------------------------------------------------

def parse_oss_endpoint(host: str) -> dict:
    """Extract region and network plane from an OSS endpoint host name.

    ``oss-cn-qingdao.aliyuncs.com`` and ``oss-cn-qingdao-internal.aliyuncs.com``
    carry the region inside the host, which is why OSS takes no region
    parameter - the fact that trips most callers up.
    """
    value = (host or "").strip().lower()
    result = {"host": value, "region": "", "network": "unknown", "recognised": False}
    if not value:
        return result
    if not value.startswith(OSS_ENDPOINT_HINT):
        return result
    remainder = value[len(OSS_ENDPOINT_HINT):]
    for suffix in ("-internal.aliyuncs.com", ".aliyuncs.com",
                   ".alibabacloud.com"):
        if remainder.endswith(suffix):
            region = remainder[: -len(suffix)]
            if not region:
                return result
            result["recognised"] = True
            if region in ("accelerate", "transfer", "dualstack"):
                result["region"] = ""
                result["network"] = "accelerated"
                result["note"] = (
                    "acceleration host, not a regional endpoint: the bucket "
                    "still lives in one region and acceleration is billed "
                    "separately"
                )
                return result
            result["region"] = region
            result["network"] = ("internal" if "-internal" in suffix
                                 else "public")
            return result
    return result


def endpoint_verdict(instance_region: str, endpoint: dict) -> list[str]:
    """Findings that decide whether the endpoint the customer used is valid."""
    findings: list[str] = []
    region = endpoint.get("region") or ""
    network = endpoint.get("network") or "unknown"
    if not endpoint.get("recognised"):
        findings.append(
            "the host supplied is not a recognised OSS endpoint pattern, so it "
            "is most likely the bucket name typed into the endpoint field (or a "
            "typo in it) - re-read both values from the console rather than "
            "from the client file"
        )
        return findings
    if network == "accelerated":
        findings.append(endpoint.get("note") or "acceleration host supplied")
        findings.append(
            "acceleration answers throughput from far-away clients, not the "
            "same-region internal path; from an ECS instance in the bucket's "
            "own region the internal host stays the right answer"
        )
        return findings
    if not instance_region:
        findings.append(
            f"endpoint region read from the host: {region} ({network} plane); "
            "instance region unknown, so the same-region rule could not be "
            "checked"
        )
        return findings
    if region == instance_region:
        findings.append(
            f"endpoint region {region} equals the instance region: the internal "
            "plane of that endpoint is usable from this instance and is not "
            "billed as outbound traffic"
        )
        if network == "public":
            findings.append(
                "the public plane is reachable but costs traffic; from inside "
                "the same region prefer the -internal host"
            )
    else:
        findings.append(
            f"endpoint region {region} differs from the instance region "
            f"{instance_region}: the internal plane will not resolve or not "
            "route, so a timeout here is expected behaviour and not a fault"
        )
    return findings


def guest_platform_of(instance: dict) -> str:
    """Map one instance record onto the guest command family."""
    os_type = str(instance.get("OSType") or "").strip().lower()
    if os_type in COMMAND_TYPE_BY_OS:
        return os_type
    return "unknown"


def os_family_of(instances: list) -> str:
    """Guest family shared by the returned instances, or "linux" as the default.

    A mixed fleet has no single family; the caller then prints one family and
    the report already carries each instance's own ``os_type``, so the customer
    can see when the printed family does not apply to them.
    """
    families = {row.get("os_type") for row in instances if row.get("os_type")}
    families.discard("unknown")
    return next(iter(sorted(families))) if len(families) == 1 else "linux"


def instance_facts(raw: dict) -> dict[str, Any]:
    """Flatten one DescribeInstances record into the fields this skill needs.

    Missing fields stay empty strings: an absent value is reported as such and
    never guessed.
    """
    vpc = raw.get("VpcAttributes") or {}
    private_ips = (vpc.get("PrivateIpAddress") or {}).get("IpAddress") or []
    public_ips = (raw.get("PublicIpAddress") or {}).get("IpAddress") or []
    eip = raw.get("EipAddress") or {}
    sg_ids = (raw.get("SecurityGroupIds") or {}).get("SecurityGroupId") or []
    zone = raw.get("ZoneId") or ""
    inner = (raw.get("InnerIpAddress") or {}).get("IpAddress") or []
    return {
        "instance_id": str(raw.get("InstanceId") or ""),
        "name": str(raw.get("InstanceName") or ""),
        "status": str(raw.get("Status") or ""),
        "region_id": str(raw.get("RegionId") or ""),
        "zone_id": str(zone),
        "instance_type": str(raw.get("InstanceType") or ""),
        "image_id": str(raw.get("ImageId") or ""),
        "os_name": str(raw.get("OSName") or raw.get("OSNameEn") or ""),
        "os_type": guest_platform_of(raw),
        "network_type": str(raw.get("InstanceNetworkType") or ""),
        "vpc_id": str(vpc.get("VpcId") or ""),
        "vswitch_id": str(vpc.get("VSwitchId") or ""),
        "private_ips": [str(ip) for ip in list(private_ips) + list(inner)],
        "public_ips": [str(ip) for ip in public_ips],
        "eip": str(eip.get("IpAddress") or ""),
        "security_group_ids": [str(sg) for sg in sg_ids],
        "charge_type": str(raw.get("InstanceChargeType") or ""),
        "cpu": raw.get("Cpu"),
        "memory_mb": raw.get("Memory"),
    }


def network_verdicts(instances: list[dict]) -> list[str]:
    """Same-region / same-VPC conclusions that drive every integration answer."""
    findings: list[str] = []
    if not instances:
        return ["no instance record was returned, so network placement is unknown"]
    regions = sorted({i["region_id"] or "?" for i in instances})
    vpcs = sorted({i["vpc_id"] or "?" for i in instances})
    if len(regions) > 1:
        findings.append(
            f"the listed instances span regions {', '.join(regions)}: they are "
            "not on one private network by default, so any internal address one "
            "of them resolves is unreachable from the others until a "
            "connectivity product joins them"
        )
    elif len(vpcs) > 1:
        findings.append(
            f"all instances are in region {regions[0]} but span VPCs "
            f"{', '.join(vpcs)}: private traffic needs the same VPC (or a "
            "joined network), so the two ends must be placed together"
        )
    else:
        findings.append(
            f"all listed instances are in region {regions[0]} inside VPC "
            f"{vpcs[0]}: they already share a private network, so a private "
            "address is a usable origin or client for the other one"
        )
    return findings


def build_playbook(scenario: dict, instances: list[dict], args: argparse.Namespace,
                   assistant: list[dict]) -> dict:
    """Assemble the scenario answer: facts, verdicts, manual part, risk."""
    findings: list[str] = []
    endpoint_info: Optional[dict] = None

    if args.endpoint or args.bucket:
        endpoint_info = parse_oss_endpoint(args.endpoint or args.bucket)
        region_ids = {i["region_id"] for i in instances if i["region_id"]}
        instance_region = next(iter(region_ids), args.region)
        findings.extend(endpoint_verdict(instance_region, endpoint_info))
    findings.extend(network_verdicts(instances))

    if args.scenario == "oss-mount" and assistant:
        ready = [a for a in assistant if cloud_assistant_ready(a)]
        findings.append(
            f"Cloud Assistant reported ready on {len(ready)} of {len(assistant)} "
            "checked instance(s); where it is ready, the customer can run one "
            "printed read-only checklist command through the console command "
            "runner instead of a Workbench session - this skill dispatches "
            "nothing itself"
        )
    if args.scenario == "cross-region-rds" and args.target_region:
        findings.append(
            f"target region for the peer resource is {args.target_region}: see "
            "the two join paths in the reference; this skill only compares the "
            "placement, it never builds the connection"
        )
    candidates = [name for name in scenario["checklist"]
                  if name in checklist_names(os_family_of(instances))]
    return {
        "scenario": scenario["key"],
        "title": scenario["title"],
        "findings": findings,
        "cloud_checks": [scenario["cloud_checks"]],
        "manual_steps": list(scenario["manual"]),
        "reference": scenario["reference"],
        "risk_note": scenario["risk"],
        "checklist_candidates": candidates,
    }


# ---------------------------------------------------------------------------
# Cloud reads
# ---------------------------------------------------------------------------

def read_instances(region: str, instance_ids: list[str], profile: Optional[str]
                   ) -> tuple[list[dict], list[str]]:
    """DescribeInstances (filtered or whole-region inventory), degraded-safe."""
    params: dict[str, Any] = {"RegionId": region}
    if instance_ids:
        params["InstanceIds"] = json.dumps(instance_ids)
    items, errors = _cli.paginate_pages(
        "ecs", "DescribeInstances", params,
        items_path=["Instances", "Instance"],
        region=region, profile=profile, max_rows=MAX_INSTANCE_ROWS,
    )
    facts = [instance_facts(item) for item in items if isinstance(item, dict)]
    for err in errors:
        print(f"[WARN] {err}", file=sys.stderr)
    return facts, errors


def read_status(region: str, profile: Optional[str]) -> tuple[list[dict], list[str]]:
    """DescribeInstanceStatus: state machine baseline (transitions -> handoff)."""
    items, errors = _cli.paginate_pages(
        "ecs", "DescribeInstanceStatus", {"RegionId": region},
        items_path=["InstanceStatuses", "InstanceStatus"],
        region=region, profile=profile, page_size=50,
    )
    rows = [{"instance_id": str(i.get("InstanceId") or ""),
             "status": str(i.get("Status") or "")}
            for i in items if isinstance(i, dict)]
    for err in errors:
        print(f"[WARN] {err}", file=sys.stderr)
    return rows, errors


def read_assistant(region: str, instance_ids: list[str],
                   profile: Optional[str]) -> tuple[list[dict], list[str]]:
    """DescribeCloudAssistantStatus: is the in-guest read channel available?"""
    if not instance_ids:
        return [], []
    params: dict[str, Any] = {"RegionId": region}
    for index, instance_id in enumerate(instance_ids[:10], start=1):
        params[f"InstanceId.{index}"] = instance_id
    try:
        body = _cli.call("ecs", "DescribeCloudAssistantStatus", params,
                         region=region, profile=profile)
    except (_cli.CliError, _cli.ActionNotPermitted) as err:
        print(f"[WARN] Cloud Assistant availability unknown: {err}", file=sys.stderr)
        return [], [str(err)]
    rows = (body.get("InstanceCloudAssistantStatusSet") or {}).get(
        "InstanceCloudAssistantStatus") or []
    out = [{"instance_id": str(r.get("InstanceId") or ""),
            "CloudAssistantStatus": str(r.get("CloudAssistantStatus") or ""),
            "version": str(r.get("CloudAssistantVersion") or ""),
            "os_type": str(r.get("OSType") or "")}
           for r in rows if isinstance(r, dict)]
    return out, []


def read_target_region(region: str, instance_type: str,
                       profile: Optional[str]) -> tuple[list[dict], list[str]]:
    """DescribeAvailableResource for the region a migration would land in."""
    params: dict[str, Any] = {"RegionId": region, "DestinationResource": "InstanceType"}
    if instance_type:
        params["InstanceType"] = instance_type
    try:
        body = _cli.call("ecs", "DescribeAvailableResource", params,
                         region=region, profile=profile)
    except (_cli.CliError, _cli.ActionNotPermitted) as err:
        print(f"[WARN] target-region sellability unknown: {err}", file=sys.stderr)
        return [], [str(err)]
    zones = (body.get("AvailableZones") or {}).get("AvailableZone") or []
    rows = [{"zone_id": str(z.get("ZoneId") or ""),
             "status": str(z.get("Status") or ""),
             "status_category": str(z.get("StatusCategory") or "")}
            for z in zones if isinstance(z, dict)]
    return rows, []


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------

def render_report(uid: str, region: str, args: argparse.Namespace,
                  instances: list[dict], statuses: list[dict],
                  assistant: list[dict], target_zones: list[dict],
                  errors: list[str]) -> dict:
    """Build the machine-readable report (also the source of the text report)."""
    scenario = get_scenario(args.scenario)
    playbook = build_playbook(scenario, instances, args, assistant)
    status_of = {row["instance_id"]: row["status"] for row in statuses}
    for row in instances:
        if not row["status"] and status_of.get(row["instance_id"]):
            row["status"] = status_of[row["instance_id"]]

    key_findings: list[str] = list(playbook["findings"])
    if not instances:
        key_findings.append(
            "no instance was returned for this region and filter: the region may "
            "be the wrong one, the instance may belong to another account, or "
            "the credential may lack the read permission"
        )
    if target_zones:
        sellable = [z["zone_id"] for z in target_zones
                    if z["status_category"] in ("WithStock", "ClosedWithStock")]
        key_findings.append(
            f"target region {args.target_region or region}: zones reporting "
            f"stock {sellable or '(none in the returned set)'}"
        )
    if args.request_id and looks_like_openapi_request_id(args.request_id):
        key_findings.append(
            "a well-formed OpenAPI RequestId was supplied: hand it to the "
            "support ticket, it identifies the exact server-side request"
        )

    handoff = None
    probe_text = " ".join(
        [args.symptom or "", args.scenario or "", playbook["title"]]
    )
    rule = match_handoff(probe_text)
    if rule:
        handoff = {"target": rule["target"], "note": rule["note"]}

    degraded = bool(errors) or not instances
    next_action = (
        f"read {playbook['reference']} and answer from the facts above; where an "
        "in-guest fact is missing, run scripts/guest_evidence.py "
        "--list-checklist and hand the customer one read-only command at a time "
        "to run and paste back"
    )
    if handoff:
        next_action = (
            f"hand off to {handoff['target']}; carry the facts above and say "
            f"why: {handoff['note']}"
        )

    return {
        "account_uid": uid,
        "region": region,
        "auto_filled": {"region": args.region_provided is False,
                        "scenario": args.scenario_provided is False},
        "scenario": playbook["scenario"],
        "instances": instances,
        "instance_status_baseline": statuses,
        "cloud_assistant": assistant,
        "target_region_zones": target_zones,
        "endpoint_parse": parse_oss_endpoint(args.endpoint or args.bucket or ""),
        "playbook": playbook,
        "handoff": handoff,
        "errors": errors,
        "summary": {
            "what_was_checked": (
                f"caller identity; instance inventory and state in {region}; "
                f"scenario {playbook['scenario']}"
                + (f"; target-region sellability in {args.target_region}"
                   if args.target_region else "")
            ),
            "key_findings": key_findings,
            "suggestions": [
                "state the placement facts (region, VPC, vSwitch, private and "
                "public address, security group ids) before any conclusion",
                "quote the risk note of the scenario verbatim when a mount, a "
                "copy or a certificate placement is involved",
                "keep every write in the console: this skill only guides "
                "configuration changes and never issues them",
            ],
        },
        "status": "DEGRADED" if degraded else "OK",
        "next_action": next_action,
    }


def print_text(report: dict) -> None:
    """Human rendering of the same content the JSON report carries."""
    print("=" * 72)
    print("ECS integration evidence baseline")
    print("=" * 72)
    print(f"  Account UID : {report['account_uid']}")
    print(f"  Region      : {report['region']}")
    print(f"  Scenario    : {report['scenario']}")
    print(f"  Reference   : {report['playbook']['reference']}")
    print("-" * 72)
    print("Instances")
    if not report["instances"]:
        print("  (none returned by the read above)")
    for row in report["instances"]:
        print(f"  {row['instance_id']}  {row['status'] or '?'}  "
              f"{row['instance_type'] or '?'}  {row['os_type'] or '?'}")
        print(f"    image {row['image_id'] or '-'}  vpc {row['vpc_id'] or '-'}  "
              f"vswitch {row['vswitch_id'] or '-'}")
        print(f"    private {' '.join(row['private_ips']) or '-'}  "
              f"public {' '.join(row['public_ips']) or '-'}  "
              f"eip {row['eip'] or '-'}")
        print(f"    security groups {' '.join(row['security_group_ids']) or '-'}")
    if report["cloud_assistant"]:
        print("-" * 72)
        print("Cloud Assistant channel (who can run the printed checklist)")
        for row in report["cloud_assistant"]:
            print(f"  {row['instance_id']}: status={row['CloudAssistantStatus'] or '?'} "
                  f"version={row['version'] or '-'} os={row['os_type'] or '-'}")
    if report["target_region_zones"]:
        print("-" * 72)
        print(f"Target region availability ({report['region']})")
        for row in report["target_region_zones"]:
            print(f"  {row['zone_id']}: {row['status'] or '-'} / "
                  f"{row['status_category'] or '-'}")
    print("-" * 72)
    print("Findings")
    for line in report["summary"]["key_findings"]:
        print(f"  - {line}")
    print("-" * 72)
    print("What stays manual (never issued by this skill)")
    for line in report["playbook"]["manual_steps"]:
        print(f"  - {line}")
    print(f"  risk note: {report['playbook']['risk_note']}")
    candidates = report["playbook"]["checklist_candidates"]
    if candidates:
        print("-" * 72)
        print("In-guest facts still missing (read-only; run by the customer)")
        print("  print them with: python3 scripts/guest_evidence.py "
              "--check <name> --os-type <family>")
        for name in candidates:
            print(f"  - {name}")
    else:
        print("-" * 72)
        print("In-guest facts still missing: none expected for this scenario")
    if report["handoff"]:
        print("-" * 72)
        print(f"Out of scope -> hand off to: {report['handoff']['target']}")
        print(f"  {report['handoff']['note']}")
    if report["errors"]:
        print("-" * 72)
        print("Graceful degradation log")
        for line in report["errors"]:
            print(f"  [WARN] {line}")
    print("-" * 72)
    print("Summary")
    print("-------")
    print(report["summary"]["what_was_checked"])
    for tip in report["summary"]["suggestions"]:
        print(f"  - {tip}")


# ---------------------------------------------------------------------------
# Entry
# ---------------------------------------------------------------------------

def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Collect the cloud-side evidence for an ECS cross-product "
                    "integration or OpenAPI question.",
    )
    parser.add_argument("--region", default=None,
                        help=f"Region id; when omitted the run falls back to "
                             f"{DEFAULT_REGION} and the report says so")
    parser.add_argument("--instance-id", action="append", default=[],
                        help="Instance id to inspect; repeatable")
    parser.add_argument("--scenario", default="general", choices=scenario_keys(),
                        help="Integration topic (default general)")
    parser.add_argument("--endpoint", default="",
                        help="OSS or service endpoint host the customer used")
    parser.add_argument("--bucket", default="",
                        help="Bucket name, when no endpoint host was given")
    parser.add_argument("--target-region", default="",
                        help="Region a migration or interconnect would land in")
    parser.add_argument("--instance-type", default="",
                        help="Instance type to check for sellability")
    parser.add_argument("--symptom", default="",
                        help="Customer wording, used for hand-off detection")
    parser.add_argument("--request-id", default="",
                        help="RequestId from the customer's failed call, if any")
    parser.add_argument("--profile", default=None,
                        help="Optional aliyun CLI credential profile")
    parser.add_argument("--json", action="store_true", help="JSON output")
    args = parser.parse_args(argv)
    args.region_provided = bool((args.region or "").strip())
    if not args.region_provided:
        args.region = DEFAULT_REGION
    args.scenario_provided = args.scenario != "general"
    return args


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)

    if not is_valid_region(args.region):
        print(f"[ERROR] invalid region id {args.region!r}; expected a region "
              "code such as cn-hangzhou", file=sys.stderr)
        print("\nSTATUS: FAIL")
        print("NEXT_ACTION: ask the customer which region the console currently "
              "shows and rerun with that --region value")
        return 1

    bad_ids = [i for i in args.instance_id if not is_valid_instance_id(i)]
    if bad_ids:
        print(f"[ERROR] these instance ids are malformed: {', '.join(bad_ids)}",
              file=sys.stderr)
        print("\nSTATUS: FAIL")
        print("NEXT_ACTION: copy the instance id from the console resource list "
              "and rerun; never guess an instance id")
        return 1

    errors: list[str] = []
    _cli.check_cli_available()

    try:
        identity = _cli.call("sts", "GetCallerIdentity", {}, profile=args.profile)
        uid = str(identity.get("AccountId") or "") or "unresolved"
        if uid == "unresolved":
            errors.append("identity check returned no account id")
    except (_cli.CliError, _cli.ActionNotPermitted) as err:
        print(f"[ERROR] no cloud evidence without a working credential: {err}",
              file=sys.stderr)
        print("\nSTATUS: FAIL")
        print("NEXT_ACTION: run `aliyun configure` (default credential chain), "
              "then rerun this entry script; never pass keys on the command line")
        return 1

    instances, inst_errors = read_instances(args.region, args.instance_id,
                                            args.profile)
    errors.extend(inst_errors)

    statuses, status_errors = read_status(args.region, args.profile)
    errors.extend(status_errors)

    known_ids = [i["instance_id"] for i in instances if i["instance_id"]]
    probe_ids = args.instance_id or known_ids
    assistant, assistant_errors = read_assistant(args.region, probe_ids,
                                                 args.profile)
    errors.extend(assistant_errors)

    target_zones: list[dict] = []
    # Sellability is read even when the customer named no destination: the
    # current region is then the landing region, so the probe still answers
    # "can this zone serve the requested type".
    sellability_region = args.target_region or args.region
    if args.target_region and not is_valid_region(args.target_region):
        errors.append(f"invalid --target-region {args.target_region!r}: "
                      f"checked {args.region} instead")
        sellability_region = args.region
    if is_valid_region(sellability_region):
        target_zones, target_errors = read_target_region(
            sellability_region, args.instance_type, args.profile)
        errors.extend(target_errors)

    report = render_report(uid, args.region, args, instances, statuses,
                           assistant, target_zones, errors)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print_text(report)
    print(f"\nSTATUS: {report['status']}")
    print(f"NEXT_ACTION: {report['next_action']}")
    if report["auto_filled"]["region"]:
        print(f"NOTE: region auto-filled to {args.region}; the console region "
              "selector may show a different one")
    return 0


if __name__ == "__main__":
    sys.exit(main())
