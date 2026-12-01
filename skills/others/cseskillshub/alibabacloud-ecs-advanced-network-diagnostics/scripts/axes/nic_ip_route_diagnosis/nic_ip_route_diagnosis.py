#!/usr/bin/env python3
"""
nic_ip_route_diagnosis.py -- single entry point of the
alibabacloud-ecs-nic-ip-route-diagnosis skill.

SECURITY: This script issues READ-ONLY Alibaba Cloud API queries only
(DescribeInstances / DescribeInstanceStatus / DescribeEipAddresses /
sts get-caller-identity). It NEVER creates, modifies, deletes, rebinds or
restarts any resource, and it NEVER executes any command inside the customer
instance (no Cloud Assistant, no workbench, no SSH). Guest-side readings are
obtained by OUTPUTTING read-only self-check guidance that the customer runs
and pastes back. Credentials come exclusively from the aliyun CLI default
credential chain; no AccessKey / Secret is ever read, printed or accepted.
Invoke only per SKILL.md, and only against resources the user specified.

Modes:
  1) Full instance diagnosis (default):
       python3 scripts/nic_ip_route_diagnosis.py \
           --region-id <region> --instance-id <i-xxx> \
           [--eip <allocation-id-or-ipv4>] [--expect-public] [--json]
  2) Region-level listing (InstanceId unknown):
       python3 scripts/nic_ip_route_diagnosis.py \
           --region-id <region> --list-instances [--json]
  3) Offline guest self-check guidance (no API calls at all):
       python3 scripts/nic_ip_route_diagnosis.py --guest-checks [--json]

Output contract: every run ends with `STATUS: OK|DEGRADED|FAIL` and a
`NEXT_ACTION:` line. When the cloud side is proven consistent but
guest-internal readings are still required, the run additionally carries the
explicit marker `DEGRADED-NEED-GUEST-READINGS`.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import re
import sys

import _cli
import _constants as C

# ---------------------------------------------------------------------------
# Degradation log (dual-channel [WARN], collected for the report)
# ---------------------------------------------------------------------------

WARN_LINES: list = []
ERRORS: list = []


def warn(message: str) -> None:
    """Log a degradation to BOTH stderr and stdout (dual-channel), and keep
    it for the Graceful Degradation Log section of the report."""
    line = f"[WARN] {message}"
    print(line, file=sys.stderr)
    print(line)
    WARN_LINES.append(line)


def record_error(context: str, err: dict) -> None:
    """Record a failed API call for the report; never abort the whole run."""
    entry = {"context": context, "code": err.get("code") or "UnknownError",
             "message": err.get("message") or ""}
    ERRORS.append(entry)
    warn(f"{context}: {entry['code']}: {entry['message'][:200]}")


def is_permission_error(err: dict) -> bool:
    """True when a recorded error looks like an authorization failure.
    Platform discipline: report such failures with the NoPermission /
    ImplicitDeny literals and name the missing action."""
    blob = f"{err.get('code', '')} {err.get('message', '')}".lower()
    return ("nopermission" in blob or "implicitdeny" in blob
            or "unauthorized" in blob or "accessdenied" in blob
            or "invalidaccesskeyid" in blob or "signaturedoesnotmatch" in blob)


# ---------------------------------------------------------------------------
# Input validation (strict, pure functions)
# ---------------------------------------------------------------------------

REGION_RE = re.compile(r"^[a-z]{2,3}-[a-z]+(-[a-z0-9]+)*$")
INSTANCE_ID_RE = re.compile(r"^i-[0-9a-zA-Z]{6,64}$")
ALLOCATION_ID_RE = re.compile(r"^eip-[0-9a-zA-Z]{6,64}$")


def validate_region(value: str) -> str:
    value = (value or "").strip()
    if not REGION_RE.match(value):
        raise ValueError(
            f"invalid --region-id '{value}': expected a lowercase region id "
            f"such as cn-hangzhou / ap-southeast-1")
    return value


def validate_instance_id(value: str) -> str:
    value = (value or "").strip()
    if not INSTANCE_ID_RE.match(value):
        raise ValueError(
            f"invalid --instance-id '{value}': expected the form i-<alnum>")
    return value


def validate_eip(value: str) -> tuple:
    """Return (kind, normalized) where kind is 'allocation' or 'address'."""
    value = (value or "").strip()
    if ALLOCATION_ID_RE.match(value):
        return ("allocation", value)
    try:
        return ("address", str(ipaddress.IPv4Address(value)))
    except ValueError:
        raise ValueError(
            f"invalid --eip '{value}': expected an EIP allocation id "
            f"(eip-...) or a dotted IPv4 address")


# Inline boundary assertions for the validators (normal / boundary / invalid).
assert validate_region("cn-hangzhou") == "cn-hangzhou"
assert validate_region("ap-southeast-1") == "ap-southeast-1"
assert validate_region("cn-north-2-gov-1") == "cn-north-2-gov-1"
for _bad_region in ("", "CN-HANGZHOU", "cn hangzhou", "x" * 80, "cn;rm -rf"):
    try:
        validate_region(_bad_region)
        raise AssertionError(f"region accepted: {_bad_region!r}")
    except ValueError:
        pass
assert validate_instance_id("i-bp1234567890abc") == "i-bp1234567890abc"
for _bad_id in ("", "i-", "x-bp1234567890abc", "i-bp1234567890abc;ls"):
    try:
        validate_instance_id(_bad_id)
        raise AssertionError(f"instance id accepted: {_bad_id!r}")
    except ValueError:
        pass
assert validate_eip("eip-bp1234567890abc") == ("allocation", "eip-bp1234567890abc")
assert validate_eip("47.98.1.2") == ("address", "47.98.1.2")
try:
    validate_eip("not-an-eip")
    raise AssertionError("bad eip accepted")
except ValueError:
    pass


# ---------------------------------------------------------------------------
# API wrappers (each failure degrades: [WARN] + recorded, run continues)
# ---------------------------------------------------------------------------

def safe_call(product: str, action: str, params: dict, region: str,
              profile, timeout: int, context: str):
    """One degraded-tolerant API call. Returns (body_dict_or_None, err)."""
    try:
        return _cli.call(product, action, params, region=region,
                         profile=profile, timeout=timeout), None
    except _cli.CliError as e:
        err = {"code": e.code or "UnknownError", "message": str(e)}
        record_error(context, err)
        return None, err


def fetch_instance_status(region, instance_id, profile, timeout):
    """DescribeInstanceStatus for ONE instance. Returns (status, err).
    Empty status with no error means 'not visible in this region'."""
    body, err = safe_call(
        "ecs", "DescribeInstanceStatus",
        {"RegionId": region, "InstanceId.1": instance_id},
        region, profile, timeout, "DescribeInstanceStatus")
    if err:
        return "", err
    statuses = ((body or {}).get("InstanceStatuses") or {})
    for item in statuses.get("InstanceStatus") or []:
        if isinstance(item, dict) and item.get("InstanceId") == instance_id:
            return str(item.get("Status") or ""), None
    return "", None


def fetch_instance_detail(region, instance_id, profile, timeout):
    """DescribeInstances filtered to ONE instance id."""
    body, err = safe_call(
        "ecs", "DescribeInstances",
        {"RegionId": region, "InstanceIds": json.dumps([instance_id])},
        region, profile, timeout, "DescribeInstances(instance)")
    if err:
        return None, err
    instances = ((body or {}).get("Instances") or {}).get("Instance") or []
    return (instances[0] if instances else None), None


def list_instances(region, profile, timeout):
    """Region-level DescribeInstances listing, paginated with a guardrail."""
    items: list = []
    page = 1
    while page <= C.MAX_PAGES and len(items) < C.MAX_LIST_INSTANCES:
        body, err = safe_call(
            "ecs", "DescribeInstances",
            {"RegionId": region, "PageSize": C.PAGE_SIZE, "PageNumber": page},
            region, profile, timeout, f"DescribeInstances(list page {page})")
        if err:
            break
        batch = ((body or {}).get("Instances") or {}).get("Instance") or []
        items.extend(batch)
        total = int((body or {}).get("TotalCount") or 0)
        if not batch or len(items) >= total:
            break
        page += 1
    return items[:C.MAX_LIST_INSTANCES]


def fetch_eips(region, profile, timeout, associated_instance_id=None,
               allocation_id=None, eip_address=None):
    """DescribeEipAddresses, de-duplicated by AllocationId. Queries by
    association, by allocation id and by address as provided."""
    found: dict = {}
    queries: list = []
    if associated_instance_id:
        queries.append({"RegionId": region,
                        "AssociatedInstanceId": associated_instance_id,
                        "AssociatedInstanceType": "EcsInstance",
                        "PageSize": C.PAGE_SIZE})
    if allocation_id:
        queries.append({"RegionId": region, "AllocationId": allocation_id,
                        "PageSize": C.PAGE_SIZE})
    if eip_address:
        queries.append({"RegionId": region, "EipAddress": eip_address,
                        "PageSize": C.PAGE_SIZE})
    for params in queries:
        body, err = safe_call("vpc", "DescribeEipAddresses", params,
                              region, profile, timeout,
                              "DescribeEipAddresses")
        if err:
            continue
        for entry in ((body or {}).get("EipAddresses") or {}).get("EipAddress") or []:
            if not isinstance(entry, dict):
                continue
            key = str(entry.get("AllocationId") or entry.get("IpAddress")
                      or json.dumps(entry, sort_keys=True))
            found[key] = entry
    return list(found.values())


# ---------------------------------------------------------------------------
# Cloud-side baseline extraction (defensive: missing fields become N/A,
# never crash, never invent values)
# ---------------------------------------------------------------------------

def dig(obj, path: tuple, default=None):
    """Walk a nested dict along `path`; return default on any miss."""
    node = obj
    for key in path:
        if not isinstance(node, dict):
            return default
        node = node.get(key)
        if node is None:
            return default
    return node


def extract_baseline(inst: dict) -> dict:
    """Distill the cloud-side NIC / IP / EIP baseline from one
    DescribeInstances record. Every field degrades to N/A / empty when the
    response does not carry it -- values are never assumed."""
    vpc_attrs = inst.get("VpcAttributes") or {}
    primary_ips = [str(x) for x in
                   (dig(vpc_attrs, ("PrivateIpAddress", "IpAddress"), []) or [])]
    nics: list = []
    for nic in (dig(inst, ("NetworkInterfaces", "NetworkInterface"), []) or []):
        if not isinstance(nic, dict):
            continue
        primary_ip = str(nic.get("PrimaryIpAddress") or "")
        secondary: list = []
        for item in (dig(nic, ("PrivateIpSets", "PrivateIpSet"), []) or []):
            if not isinstance(item, dict):
                continue
            ip = str(item.get("PrivateIpAddress") or "")
            if not ip:
                continue
            if item.get("Primary") and not primary_ip:
                primary_ip = ip
            elif ip != primary_ip and ip not in secondary:
                secondary.append(ip)
        nics.append({
            "network_interface_id": str(nic.get("NetworkInterfaceId") or "N/A"),
            "mac_address": str(nic.get("MacAddress") or "N/A"),
            "type": str(nic.get("Type") or "N/A"),
            "primary_private_ip": primary_ip or "N/A",
            "secondary_private_ips": secondary,
        })
    eip = inst.get("EipAddress") or {}
    return {
        "instance_id": str(inst.get("InstanceId") or "N/A"),
        "instance_name": str(inst.get("InstanceName") or "N/A"),
        "status": str(inst.get("Status") or "N/A"),
        "os_type": str(inst.get("OSType") or "N/A"),
        "instance_type": str(inst.get("InstanceType") or "N/A"),
        "zone_id": str(inst.get("ZoneId") or "N/A"),
        "vpc_id": str(vpc_attrs.get("VpcId") or "N/A"),
        "vswitch_id": str(vpc_attrs.get("VSwitchId") or "N/A"),
        "primary_private_ips": primary_ips,
        "network_interfaces": nics,
        "security_group_ids": [str(x) for x in
                               (dig(inst, ("SecurityGroupIds", "SecurityGroupId"),
                                    []) or [])],
        "eip_allocation_id": str(eip.get("AllocationId") or ""),
        "eip_ip_address": str(eip.get("IpAddress") or ""),
        "public_ip_addresses": [str(x) for x in
                                (dig(inst, ("PublicIpAddress", "IpAddress"),
                                     []) or [])],
        "inner_ip_addresses": [str(x) for x in
                               (dig(inst, ("InnerIpAddress", "IpAddress"),
                                    []) or [])],
        "internet_charge_type": str(inst.get("InternetChargeType") or "N/A"),
        "internet_max_bandwidth_out": inst.get("InternetMaxBandwidthOut"),
    }


# ---------------------------------------------------------------------------
# Pure evaluation functions (no model, no I/O -- deterministic verdicts)
# ---------------------------------------------------------------------------

def make_finding(code: str, severity: str, detail: str, guidance: str) -> dict:
    return {"code": code, "severity": severity, "detail": detail,
            "guidance": guidance}


def check_eip_consistency(baseline: dict, eips: list, expect_public: bool,
                          target_eip_kind: str, target_eip_value: str,
                          instance_id: str) -> list:
    """Three-point EIP check per the confirmed requirement doc:
    (1) does the EIP exist / stay visible in this account+region,
    (2) is it bound to THIS instance,
    (3) are its status / bandwidth values consistent with being bound."""
    findings: list = []
    alloc = baseline.get("eip_allocation_id") or ""
    eip_ip = baseline.get("eip_ip_address") or ""

    if alloc:
        match = None
        for entry in eips:
            if str(entry.get("AllocationId") or "") == alloc:
                match = entry
                break
        if match is None:
            findings.append(make_finding(
                "EIP_ALLOCATION_NOT_VISIBLE", "ERROR",
                f"The instance reports EIP allocation {alloc}"
                + (f" ({eip_ip})" if eip_ip else "")
                + " but DescribeEipAddresses did not return it in this "
                  "region for the current credential.",
                "The EIP may have been released, may live in another region, "
                "or may belong to another account. Verify in the VPC console "
                "(Elastic IP Addresses) manually; rebinding is a MANUAL "
                "operation this skill never performs."))
        else:
            status = str(match.get("Status") or "")
            if status and status != C.EIP_EXPECTED_STATUS_WHEN_BOUND:
                findings.append(make_finding(
                    "EIP_STATUS_NOT_IN_USE", "ERROR",
                    f"EIP {alloc} bound to the instance has status "
                    f"'{status}' (expected "
                    f"'{C.EIP_EXPECTED_STATUS_WHEN_BOUND}').",
                    "An EIP that is not InUse while attached indicates an "
                    "inconsistent binding state. Manual steps only: check "
                    "the EIP list in the VPC console; unbind/rebind is a "
                    "human decision with traffic impact."))
            bound_to = str(match.get("InstanceId") or "")
            if bound_to and bound_to != instance_id:
                findings.append(make_finding(
                    "EIP_BOUND_TO_OTHER_INSTANCE", "ERROR",
                    f"EIP {alloc} is bound to '{bound_to}', not to the "
                    f"diagnosed instance '{instance_id}'.",
                    "This is the classic 'EIP bound to the wrong object' "
                    "configuration error. Rebinding is a MANUAL operation; "
                    "provide console guidance and risk notes only."))
            findings.append(make_finding(
                "EIP_FACTS", "INFO",
                "EIP facts: allocation "
                f"{match.get('AllocationId') or 'N/A'}, address "
                f"{match.get('IpAddress') or 'N/A'}, status "
                f"{match.get('Status') or 'N/A'}, bandwidth "
                f"{match.get('Bandwidth') or 'N/A'} Mbps, internet charge "
                f"type {match.get('InternetChargeType') or 'N/A'}.",
                "Compare bandwidth / charge type with what the customer "
                "expects; report the values verbatim."))
    elif expect_public and not baseline.get("public_ip_addresses"):
        findings.append(make_finding(
            "NO_PUBLIC_IP_ON_CLOUD_SIDE", "ERROR",
            "The customer expects public connectivity, but the cloud side "
            "shows neither an EIP nor a fixed public IP on this instance.",
            "No route/IP configuration inside the guest can provide public "
            "access in this state. Manual options (human only): associate an "
            "existing EIP in the VPC console, or check whether traffic is "
            "meant to leave through a NAT gateway / SLB (out of this skill's "
            "verified surface -- hand off)."))

    # Explicit --eip cross-check (customer names an EIP that 'should' be on
    # this instance).
    if target_eip_value:
        match = None
        for entry in eips:
            if target_eip_kind == "allocation":
                if str(entry.get("AllocationId") or "") == target_eip_value:
                    match = entry
                    break
            else:
                if str(entry.get("IpAddress") or "") == target_eip_value:
                    match = entry
                    break
        if match is None:
            findings.append(make_finding(
                "REQUESTED_EIP_NOT_FOUND", "ERROR",
                f"The customer-specified EIP ({target_eip_value}) was not "
                f"returned by DescribeEipAddresses in this region/account.",
                "Confirm region and spelling with the customer; an empty "
                "result is a valid finding, never react to it with a write."))
        else:
            bound_to = str(match.get("InstanceId") or "")
            status = str(match.get("Status") or "")
            if bound_to and bound_to != instance_id:
                findings.append(make_finding(
                    "EIP_BOUND_TO_OTHER_INSTANCE", "ERROR",
                    f"The customer-specified EIP ({target_eip_value}) is "
                    f"bound to '{bound_to}' (status {status or 'N/A'}), not "
                    f"to '{instance_id}'.",
                    "Report the actual binding target verbatim; rebinding is "
                    "a MANUAL console operation."))
            elif status and status != C.EIP_EXPECTED_STATUS_WHEN_BOUND:
                findings.append(make_finding(
                    "EIP_STATUS_NOT_IN_USE", "ERROR",
                    f"The customer-specified EIP ({target_eip_value}) has "
                    f"status '{status}' and is not bound as expected.",
                    "Unbound (Available) EIPs are invisible to the instance; "
                    "binding is a MANUAL console operation."))
    return findings


def check_nic_topology(baseline: dict) -> list:
    """Multi-NIC / secondary-IP / special-family informational findings."""
    findings: list = []
    nics = baseline.get("network_interfaces") or []
    if len(nics) > 1:
        findings.append(make_finding(
            "MULTI_NIC_POLICY_ROUTING_REQUIRED", "INFO",
            f"The instance has {len(nics)} cloud-side NICs. Multi-NIC "
            "instances REQUIRE per-NIC policy routing inside the guest, "
            "otherwise return traffic leaves through the wrong NIC "
            "(asymmetric path) and connections fail even though IPs look "
            "configured.",
            "Compare the customer's pasted `ip rule show` / `ip route show "
            "table all` output against the official policy-routing baseline "
            "cited in references/nic-routing-baseline.md."))
    secondary = [ip for nic in nics for ip in nic.get("secondary_private_ips") or []]
    findings.append(make_finding(
        "EXPECTED_GUEST_IPS", "INFO",
        "Cloud-side IP baseline the guest OS must match: "
        + ("; ".join(
            f"{nic['network_interface_id']} (MAC {nic['mac_address']}): "
            f"primary {nic['primary_private_ip']}"
            + (f", secondary {','.join(nic['secondary_private_ips'])}"
               if nic.get("secondary_private_ips") else "")
            for nic in nics) if nics else "no NIC detail returned"),
        "Any cloud-side secondary private IP missing inside the guest is the "
        "'configured in cloud, not effective in OS' failure mode. Assigning "
        "IPs inside the guest is a MANUAL step for the customer."))
    if not secondary:
        findings.append(make_finding(
            "NO_SECONDARY_PRIVATE_IP_ON_CLOUD_SIDE", "INFO",
            "No secondary private IP is configured on any NIC of this "
            "instance on the cloud side.",
            "If the customer expects a secondary private IP to work, the "
            "cloud-side assignment itself is missing -- adding one is a "
            "MANUAL console operation."))
    family = baseline.get("instance_type") or ""
    if family.startswith(C.SPECIAL_FAMILY_PREFIXES):
        findings.append(make_finding(
            "SPECIAL_INSTANCE_FAMILY", "INFO",
            f"Instance family '{family}' is a special networking form "
            "(bare metal / SCC / HPC / GPU-class). Guest networking may "
            "deviate from the standard baseline, and a user-space driver "
            "stack (DPDK/VFIO) can hide NICs from normal commands.",
            "Lower the confidence of guest-side conclusions and cite the "
            "dedicated documents listed in references/handoff-matrix.md."))
    if (baseline.get("os_type") or "").lower() == "windows":
        findings.append(make_finding(
            "WINDOWS_GUEST_OUT_OF_AUTO_SCOPE", "INFO",
            "The instance reports a Windows OS.", C.WINDOWS_NOTE))
    return findings


def decide_verdict(baseline_ready: bool, instance_status: str,
                   findings: list) -> str:
    """Deterministic verdict selection (pure function)."""
    if not baseline_ready:
        return C.VERDICT_NOT_FOUND
    if instance_status and instance_status != "Running":
        return C.VERDICT_NOT_RUNNING_HANDOFF
    if any(f["severity"] == "ERROR" for f in findings):
        return C.VERDICT_CLOUD_MISCONFIGURED
    return C.VERDICT_NEED_GUEST_READINGS


# Verdict decision-table assertions (normal / boundary / invalid).
assert decide_verdict(False, "", []) == C.VERDICT_NOT_FOUND
assert decide_verdict(True, "Stopped", []) == C.VERDICT_NOT_RUNNING_HANDOFF
assert decide_verdict(True, "Running",
                      [make_finding("X", "ERROR", "d", "g")]) == \
    C.VERDICT_CLOUD_MISCONFIGURED
assert decide_verdict(True, "Running",
                      [make_finding("X", "INFO", "d", "g")]) == \
    C.VERDICT_NEED_GUEST_READINGS
assert decide_verdict(True, "", []) == C.VERDICT_NEED_GUEST_READINGS


VERDICT_NEXT_ACTIONS = {
    C.VERDICT_CLOUD_MISCONFIGURED:
        "Cloud-side NIC/IP/EIP configuration is inconsistent. Output the "
        "findings verbatim, then give MANUAL fix guidance (console entries + "
        "official-doc steps + risk notes). This skill never performs any "
        "change. Optionally collect guest readings to confirm the impact.",
    C.VERDICT_NEED_GUEST_READINGS:
        "Cloud-side configuration is self-consistent. Send the guest "
        "self-check command list to the customer, ask them to paste every "
        "output back, then compare against expected_guest_state per "
        "references/nic-routing-baseline.md. Mismatch -> manual NIC/route "
        "fix guidance; match -> hand off the adjacent symptom per "
        "references/handoff-matrix.md.",
    C.VERDICT_NOT_RUNNING_HANDOFF:
        "The instance is not Running. NIC/IP/route diagnosis requires a "
        "running instance: hand off to "
        "alibabacloud-ecs-instance-state-diagnosis with the status evidence.",
    C.VERDICT_NOT_FOUND:
        "No instance matched in the given region/account. Ask the customer "
        "to confirm RegionId and InstanceId, or run --list-instances to show "
        "what the credential can see. Empty/not-found is a valid result -- "
        "never react to it with a write.",
    C.VERDICT_REGION_LISTING:
        "Ask the customer to pick one instance from the listing, then re-run "
        "with --instance-id for the full cloud-side baseline.",
    C.VERDICT_GUIDANCE_ONLY:
        "Deliver the read-only guest self-check list to the customer and ask "
        "them to paste the outputs back; then run the full diagnosis with "
        "--region-id/--instance-id to obtain the cloud-side baseline for "
        "comparison.",
}


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

BANNER = "READ-ONLY SKILL - NO CHANGES WERE MADE"


def render_guest_checks(expected_state: dict) -> list:
    """Merge the embedded self-check guidance with per-instance expected
    values (guidance text only -- nothing is executed anywhere)."""
    rendered = []
    for check in C.GUEST_SELF_CHECKS:
        item = dict(check)
        rendered.append(item)
    if expected_state:
        rendered.append({
            "id": "expected-state",
            "title": "Cloud-side expected state (compare the pasted outputs "
                     "against these values)",
            "command": "(no command -- comparison baseline)",
            "expect": json.dumps(expected_state, ensure_ascii=False),
        })
    return rendered


def expected_guest_state(baseline: dict) -> dict:
    nics = []
    for nic in baseline.get("network_interfaces") or []:
        nics.append({
            "mac_address": nic["mac_address"],
            "primary_private_ip": nic["primary_private_ip"],
            "secondary_private_ips": nic["secondary_private_ips"],
        })
    return {
        "nics": nics,
        "default_route": (
            "exactly one default route, via the gateway of the primary "
            "NIC's vSwitch subnet" if nics else "N/A"),
        "policy_routing_required": len(nics) > 1,
        "eip_on_instance": baseline.get("eip_ip_address") or "none",
        "public_ips": baseline.get("public_ip_addresses") or [],
    }


def human_report(result: dict) -> None:
    line = "=" * 72
    print(line)
    print(BANNER)
    print(line)
    print(f"Session            : {result['session_id']}")
    print(f"Account UID        : {result['uid'] or 'N/A'} "
          f"({result['uid_source']})")
    print(f"Region             : {result.get('region_id') or 'N/A'}")
    print(f"Instance           : {result.get('instance_id') or 'N/A'}")
    print(f"Verdict            : {result['verdict']}")
    if result.get("guest_readings_marker"):
        print(f"Guest readings     : {result['guest_readings_marker']}")
    print()

    baseline = result.get("cloud_baseline")
    if baseline:
        print("-" * 72)
        print("Cloud-side NIC / IP baseline (evidence)")
        print("-" * 72)
        for key in ("instance_name", "status", "os_type", "instance_type",
                    "zone_id", "vpc_id", "vswitch_id", "internet_charge_type",
                    "internet_max_bandwidth_out"):
            print(f"  {key:<28}: {baseline.get(key)}")
        print(f"  {'primary_private_ips':<28}: "
              f"{', '.join(baseline.get('primary_private_ips') or []) or 'N/A'}")
        print(f"  {'public_ip_addresses':<28}: "
              f"{', '.join(baseline.get('public_ip_addresses') or []) or 'none'}")
        print(f"  {'eip':<28}: "
              f"{baseline.get('eip_ip_address') or 'none'}"
              + (f" (allocation {baseline['eip_allocation_id']})"
                 if baseline.get("eip_allocation_id") else ""))
        print(f"  {'security_group_ids':<28}: "
              f"{', '.join(baseline.get('security_group_ids') or []) or 'N/A'}")
        for nic in baseline.get("network_interfaces") or []:
            print(f"  NIC {nic['network_interface_id']} "
                  f"(type {nic['type']}, MAC {nic['mac_address']}): "
                  f"primary {nic['primary_private_ip']}, secondary "
                  f"{', '.join(nic['secondary_private_ips']) or 'none'}")
        print()

    if result.get("instance_listing"):
        print("-" * 72)
        print("Instances visible to the current credential in this region")
        print("-" * 72)
        for row in result["instance_listing"]:
            print(f"  {row['instance_id']}  status={row['status']}  "
                  f"type={row['instance_type']}  "
                  f"private_ips={row['private_ips']}  eip={row['eip']}")
        print()

    if result.get("findings"):
        print("-" * 72)
        print("Findings")
        print("-" * 72)
        for f in result["findings"]:
            print(f"  [{f['severity']}] {f['code']}: {f['detail']}")
            print(f"      guidance: {f['guidance']}")
        print()

    if result.get("guest_self_checks"):
        print("-" * 72)
        print("Guest-side self-check guidance (customer runs these READ-ONLY")
        print("commands inside the instance and pastes the outputs back;")
        print("this skill NEVER executes anything inside the guest)")
        print("-" * 72)
        for chk in result["guest_self_checks"]:
            print(f"  [{chk['id']}] {chk['title']}")
            print(f"      command : {chk['command']}")
            print(f"      expected: {chk['expect']}")
        print()

    if result.get("handoff"):
        print("-" * 72)
        print("Handoff")
        print("-" * 72)
        print(f"  symptom  : {result['handoff'].get('symptom')}")
        print(f"  target   : {result['handoff'].get('target') or 'see doc'}")
        if result["handoff"].get("reference_url"):
            print(f"  document : {result['handoff']['reference_url']}")
        print()

    print("-" * 72)
    print("Graceful Degradation Log")
    print("-" * 72)
    if WARN_LINES:
        for wline in WARN_LINES:
            print(f"  {wline}")
    else:
        print("  (no degradation - every query succeeded)")
    print()

    print("-" * 72)
    print("Summary")
    print("-" * 72)
    print(result["summary"])
    print()
    print(f"STATUS: {result['status']}")
    if result.get("guest_readings_marker"):
        print(f"GUEST_READINGS: {result['guest_readings_marker']}")
    print(f"NEXT_ACTION: {result['next_action']}")


# ---------------------------------------------------------------------------
# Modes
# ---------------------------------------------------------------------------

def build_summary(verdict: str, result: dict) -> str:
    error_count = sum(1 for f in result.get("findings", [])
                      if f["severity"] == "ERROR")
    baseline = result.get("cloud_baseline") or {}
    nic_count = len(baseline.get("network_interfaces") or [])
    parts = [f"Verdict: {verdict}."]
    if baseline:
        parts.append(
            f"Cloud-side evidence: instance status "
            f"{baseline.get('status') or 'N/A'}, {nic_count} NIC(s), "
            f"primary private IPs "
            f"{', '.join(baseline.get('primary_private_ips') or []) or 'N/A'}, "
            f"EIP {baseline.get('eip_ip_address') or 'none'}.")
    parts.append(f"{error_count} configuration error finding(s); "
                 f"{len(ERRORS)} API call(s) degraded.")
    if result.get("guest_readings_marker"):
        parts.append(
            "Cloud side is proven; guest-internal readings (route table / "
            "NIC config) are still required from the customer "
            f"({result['guest_readings_marker']}).")
    return " ".join(parts)


def run_guest_checks_mode(as_json: bool) -> int:
    result = {
        "skill": C.SKILL_NAME,
        "session_id": _cli.session_id(),
        "mode": "guest-checks",
        "verdict": C.VERDICT_GUIDANCE_ONLY,
        "guest_self_checks": render_guest_checks({}),
        "reference_urls": {
            "nic_policy_routing": C.HELP_DOC_URLS["nic_policy_routing"],
            "pmtud": C.HELP_DOC_URLS["pmtud"],
            "user_data_init": C.HELP_DOC_URLS["user_data_init"],
        },
        "errors": [],
        "uid": "", "uid_source": "not queried in offline mode",
        "summary": (
            "Offline guidance mode: no API call was made. The read-only "
            "guest self-check list was emitted for the customer to run and "
            "paste back."),
        "status": "OK",
        "next_action": VERDICT_NEXT_ACTIONS[C.VERDICT_GUIDANCE_ONLY],
    }
    if as_json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        human_report(result)
    return 0


def run_listing_mode(args) -> int:
    uid = _cli.resolve_account_id(args.region_id, args.profile)
    instances = list_instances(args.region_id, args.profile, args.timeout)
    listing = []
    for inst in instances:
        b = extract_baseline(inst)
        listing.append({
            "instance_id": b["instance_id"],
            "status": b["status"],
            "instance_type": b["instance_type"],
            "private_ips": ", ".join(b["primary_private_ips"]) or "N/A",
            "eip": b["eip_ip_address"] or "none",
        })
    fatal = (not listing) and bool(ERRORS)
    verdict = C.VERDICT_REGION_LISTING
    result = {
        "skill": C.SKILL_NAME,
        "session_id": _cli.session_id(),
        "mode": "list-instances",
        "uid": uid,
        "uid_source": ("auto-derived via sts get-caller-identity"
                       if uid else "unavailable (STS call failed or denied)"),
        "region_id": args.region_id,
        "verdict": verdict,
        "instance_listing": listing,
        "findings": [],
        "errors": ERRORS,
        "auto_filled": [f"uid={uid or 'N/A'}"] if uid else [],
        "status": "FAIL" if fatal else ("OK" if not ERRORS else "DEGRADED"),
    }
    if fatal:
        result["status"] = "FAIL"
        result["next_action"] = (
            "Every listing query failed. "
            + (C.PERMISSION_HINT if any(is_permission_error(e) for e in ERRORS)
               else "Check region spelling and credential configuration "
                    "(aliyun configure); never pass AK/SK manually."))
    else:
        result["next_action"] = VERDICT_NEXT_ACTIONS[verdict]
    result["summary"] = (
        f"Listed {len(listing)} instance(s) visible to the current credential "
        f"in {args.region_id}. Results reflect ONLY the account of the "
        f"active credential; an empty list does not prove the account owns "
        f"no instances elsewhere.")
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        human_report(result)
    return 1 if result["status"] == "FAIL" else 0


def run_diagnosis(args) -> int:
    auto_filled: list = []
    uid = _cli.resolve_account_id(args.region_id, args.profile)
    if uid:
        auto_filled.append(
            f"uid={uid} (auto-derived via sts get-caller-identity; "
            f"traceability label only)")

    target_eip_kind = ""
    target_eip_value = ""
    if args.eip:
        target_eip_kind, target_eip_value = validate_eip(args.eip)

    status_from_status_api, _ = fetch_instance_status(
        args.region_id, args.instance_id, args.profile, args.timeout)
    detail, detail_err = fetch_instance_detail(
        args.region_id, args.instance_id, args.profile, args.timeout)

    if detail is None and detail_err is not None:
        result = {
            "skill": C.SKILL_NAME, "session_id": _cli.session_id(),
            "mode": "diagnosis", "uid": uid,
            "uid_source": "auto-derived via sts get-caller-identity"
            if uid else "unavailable",
            "region_id": args.region_id, "instance_id": args.instance_id,
            "verdict": "EVIDENCE_UNAVAILABLE",
            "findings": [], "errors": ERRORS, "auto_filled": auto_filled,
            "status": "FAIL",
            "summary": ("The cloud-side baseline query failed; no "
                        "conclusion can be drawn without evidence."),
            "next_action": (C.PERMISSION_HINT
                            if any(is_permission_error(e) for e in ERRORS)
                            else "Fix the reported API error (parameter / "
                                 "credential / region) and re-run; never "
                                 "fabricate a baseline."),
        }
        if args.json:
            print(json.dumps(result, indent=2, ensure_ascii=False))
        else:
            human_report(result)
        return 1

    baseline = extract_baseline(detail) if detail else {}
    baseline_status = (baseline.get("status") or "") if baseline else ""
    if baseline_status == "N/A":
        # Placeholder, not evidence: DescribeInstances omitted the field.
        baseline_status = ""
    instance_status = status_from_status_api or baseline_status

    eips: list = []
    if detail is not None:
        eips = fetch_eips(
            args.region_id, args.profile, args.timeout,
            associated_instance_id=args.instance_id,
            allocation_id=baseline.get("eip_allocation_id") or None,
            eip_address=(target_eip_value
                         if target_eip_kind == "address" else None))

    findings: list = []
    if detail is not None:
        findings += check_eip_consistency(
            baseline, eips, args.expect_public,
            target_eip_kind, target_eip_value, args.instance_id)
        findings += check_nic_topology(baseline)

    verdict = decide_verdict(detail is not None, instance_status, findings)

    handoff = None
    if verdict == C.VERDICT_NOT_RUNNING_HANDOFF:
        target = C.HANDOFF_TARGETS["instance_state"]
        handoff = {
            "symptom": target["symptom"]
            + f" (observed status: {instance_status})",
            "target": target["target"],
            "reference_url": "",
        }

    exp_state = expected_guest_state(baseline) if baseline else {}
    guest_checks = render_guest_checks(exp_state) if (
        verdict in (C.VERDICT_NEED_GUEST_READINGS,
                    C.VERDICT_CLOUD_MISCONFIGURED) and exp_state) else []

    result = {
        "skill": C.SKILL_NAME,
        "session_id": _cli.session_id(),
        "mode": "diagnosis",
        "uid": uid,
        "uid_source": ("auto-derived via sts get-caller-identity"
                       if uid else "unavailable (STS call failed or denied)"),
        "region_id": args.region_id,
        "instance_id": args.instance_id,
        "instance_status": instance_status or "N/A",
        "verdict": verdict,
        "cloud_baseline": baseline or None,
        "eip_records": eips,
        "expected_guest_state": exp_state or None,
        "findings": findings,
        "guest_self_checks": guest_checks,
        "handoff": handoff,
        "reference_urls": {
            "nic_policy_routing": C.HELP_DOC_URLS["nic_policy_routing"],
            "eni_retention_reuse": C.HELP_DOC_URLS["eni_retention_reuse"],
            "security_group_guide": C.HELP_DOC_URLS["security_group_guide"],
            "pmtud": C.HELP_DOC_URLS["pmtud"],
        },
        "errors": ERRORS,
        "auto_filled": auto_filled,
        "guest_readings_marker": (
            C.GUEST_READINGS_MARKER
            if verdict == C.VERDICT_NEED_GUEST_READINGS else ""),
    }
    result["summary"] = build_summary(verdict, result)
    next_action = VERDICT_NEXT_ACTIONS[verdict]
    if ERRORS and any(is_permission_error(e) for e in ERRORS):
        next_action += " NOTE: " + C.PERMISSION_HINT
    result["next_action"] = next_action

    if verdict == C.VERDICT_NOT_FOUND and not ERRORS:
        result["status"] = "DEGRADED"
    elif verdict in (C.VERDICT_NOT_RUNNING_HANDOFF,
                     C.VERDICT_CLOUD_MISCONFIGURED) and not ERRORS:
        result["status"] = "OK"
    else:
        result["status"] = "DEGRADED"

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        human_report(result)
    return 0


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Offline regression lock (no cloud, no files, no subprocess): run with
#   python3 scripts/nic_ip_route_diagnosis.py --selftest
# The import-time asserts above cover validate_* / decide_verdict only. These
# extra checks pin the three zero-covered decision cores that drive a
# customer's rebinding / policy-routing decisions: extract_baseline (cloud JSON
# -> baseline, secondary-IP de-duplication), check_eip_consistency (three-point
# EIP check) and check_nic_topology. Key safety invariant: a correctly bound
# EIP must never raise an ERROR finding (a false alarm sends the customer to
# rebind a healthy EIP and disrupt traffic).
# ---------------------------------------------------------------------------

def _run_selftest() -> int:
    rc = 0
    checked: list = []

    def expect(name, cond):
        nonlocal rc
        checked.append(name)
        if cond:
            print("PASS {}".format(name))
        else:
            print("FAIL {}".format(name))
            rc = 1

    def codes(findings):
        return [f["code"] for f in findings]

    def errs(findings):
        return [f["code"] for f in findings if f["severity"] == "ERROR"]

    # --- extract_baseline --------------------------------------------------
    inst = {
        "InstanceId": "i-bp1x", "Status": "Running", "OSType": "linux",
        "InstanceType": "ecs.ebmhfg5.24xlarge",
        "VpcAttributes": {"VpcId": "vpc-1", "VSwitchId": "vsw-1",
                          "PrivateIpAddress": {"IpAddress": ["192.168.1.10"]}},
        "NetworkInterfaces": {"NetworkInterface": [
            {"NetworkInterfaceId": "eni-1", "MacAddress": "00:11",
             "Type": "Primary", "PrimaryIpAddress": "192.168.1.10",
             "PrivateIpSets": {"PrivateIpSet": [
                 {"PrivateIpAddress": "192.168.1.10", "Primary": True},
                 {"PrivateIpAddress": "192.168.1.11", "Primary": False}]}},
            {"NetworkInterfaceId": "eni-2", "MacAddress": "00:22",
             "Type": "Secondary",
             "PrivateIpSets": {"PrivateIpSet": [
                 {"PrivateIpAddress": "192.168.2.10", "Primary": True}]}}]},
        "EipAddress": {"AllocationId": "eip-1", "IpAddress": "47.1.1.1"},
        "PublicIpAddress": {"IpAddress": []},
    }
    b = extract_baseline(inst)
    expect("eb_primary_ips", b["primary_private_ips"] == ["192.168.1.10"])
    eni1 = b["network_interfaces"][0]
    expect("eb_nic1_primary", eni1["primary_private_ip"] == "192.168.1.10")
    expect("eb_nic1_secondary_dedup",
           eni1["secondary_private_ips"] == ["192.168.1.11"])
    eni2 = b["network_interfaces"][1]
    expect("eb_nic2_primary_from_set",
           eni2["primary_private_ip"] == "192.168.2.10")
    expect("eb_nic2_no_secondary", eni2["secondary_private_ips"] == [])
    expect("eb_eip", b["eip_allocation_id"] == "eip-1")
    eb = extract_baseline({})
    expect("eb_empty_degrades", eb["instance_id"] == "N/A"
           and eb["network_interfaces"] == [] and eb["eip_allocation_id"] == "")

    # --- check_eip_consistency --------------------------------------------
    base = {"eip_allocation_id": "eip-1", "eip_ip_address": "47.1.1.1",
            "public_ip_addresses": [], "network_interfaces": [],
            "instance_type": "ecs.g6.large", "os_type": "linux"}
    ok = [{"AllocationId": "eip-1", "IpAddress": "47.1.1.1",
           "Status": "InUse", "InstanceId": "i-bp1x", "Bandwidth": 5}]
    f_ok = check_eip_consistency(base, ok, True, "", "", "i-bp1x")
    expect("eip_bound_ok_facts", codes(f_ok) == ["EIP_FACTS"])
    expect("eip_bound_ok_no_error", errs(f_ok) == [])
    wrong = [{"AllocationId": "eip-1", "Status": "InUse",
              "InstanceId": "i-other"}]
    expect("eip_bound_other",
           "EIP_BOUND_TO_OTHER_INSTANCE" in codes(check_eip_consistency(
               base, wrong, True, "", "", "i-bp1x")))
    avail = [{"AllocationId": "eip-1", "Status": "Available",
              "InstanceId": "", "IpAddress": "47.1.1.1", "Bandwidth": 5}]
    expect("eip_status_not_inuse",
           "EIP_STATUS_NOT_IN_USE" in codes(check_eip_consistency(
               base, avail, True, "", "", "i-bp1x")))
    expect("eip_alloc_not_visible",
           "EIP_ALLOCATION_NOT_VISIBLE" in codes(check_eip_consistency(
               base, [], True, "", "", "i-bp1x")))
    nobase = dict(base, eip_allocation_id="")
    expect("eip_no_public_error",
           codes(check_eip_consistency(nobase, [], True, "", "", "i-bp1x"))
           == ["NO_PUBLIC_IP_ON_CLOUD_SIDE"])
    expect("eip_fixed_public_ip_ok",
           errs(check_eip_consistency(dict(nobase, public_ip_addresses=["47.2.2.2"]),
                                      [], True, "", "", "i-bp1x")) == [])
    expect("eip_requested_not_found",
           "REQUESTED_EIP_NOT_FOUND" in codes(check_eip_consistency(
               nobase, [], False, "address", "47.9.9.9", "i-bp1x")))

    # --- check_nic_topology -----------------------------------------------
    one = {"network_interfaces": [{"network_interface_id": "eni-1",
            "mac_address": "m", "primary_private_ip": "10.0.0.5",
            "secondary_private_ips": [], "type": "Primary"}],
           "instance_type": "ecs.g6.large", "os_type": "linux"}
    nt = codes(check_nic_topology(one))
    expect("nic_single_no_multi_flag", "MULTI_NIC_POLICY_ROUTING_REQUIRED" not in nt)
    expect("nic_no_secondary_flag", "NO_SECONDARY_PRIVATE_IP_ON_CLOUD_SIDE" in nt)
    expect("nic_expected_ips", "EXPECTED_GUEST_IPS" in nt)
    multi = extract_baseline(inst)
    expect("nic_multi_flag",
           "MULTI_NIC_POLICY_ROUTING_REQUIRED" in codes(check_nic_topology(multi)))
    expect("nic_special_family",
           "SPECIAL_INSTANCE_FAMILY" in codes(check_nic_topology(multi)))
    expect("nic_windows_note",
           "WINDOWS_GUEST_OUT_OF_AUTO_SCOPE" in codes(
               check_nic_topology(dict(one, os_type="windows"))))
    sec_one = {"network_interfaces": [{"network_interface_id": "eni-1",
               "mac_address": "m", "primary_private_ip": "10.0.0.5",
               "secondary_private_ips": ["10.0.0.6"], "type": "Primary"}],
               "instance_type": "ecs.g6.large", "os_type": "linux"}
    expect("nic_with_secondary_no_absent_flag",
           "NO_SECONDARY_PRIVATE_IP_ON_CLOUD_SIDE" not in codes(
               check_nic_topology(sec_one)))

    print("SELFTEST: {} ({} checks)".format(
        "PASS" if rc == 0 else "FAIL", len(checked)))
    return rc


def main() -> int:
    if "--selftest" in sys.argv[1:]:
        return _run_selftest()
    parser = argparse.ArgumentParser(
        description="Read-only diagnosis of ECS NIC / IP / route "
                    "configuration errors (cloud-side baseline + guided "
                    "guest self-checks; never modifies anything, never "
                    "executes guest commands).")
    parser.add_argument("--region-id", default=None,
                        help="RegionId of the instance (REQUIRED for cloud "
                             "queries, e.g. cn-hangzhou)")
    parser.add_argument("--instance-id", default=None,
                        help="ECS instance id (i-...); strongly recommended")
    parser.add_argument("--eip", default=None,
                        help="Optional EIP allocation id (eip-...) or IPv4 "
                             "address the customer believes belongs to this "
                             "instance")
    parser.add_argument("--expect-public", action="store_true",
                        help="Set when the customer expects public "
                             "connectivity from this instance")
    parser.add_argument("--list-instances", action="store_true",
                        help="Region-level listing mode (no InstanceId "
                             "known): list what the credential can see")
    parser.add_argument("--guest-checks", action="store_true",
                        help="Offline mode: emit the read-only guest "
                             "self-check guidance without any API call")
    parser.add_argument("--profile", default=None,
                        help="Optional aliyun CLI credential profile name")
    parser.add_argument("--timeout", type=int, default=C.DEFAULT_TIMEOUT,
                        help=f"Per-call timeout in seconds "
                             f"(default {C.DEFAULT_TIMEOUT})")
    parser.add_argument("--json", action="store_true",
                        help="Emit the structured JSON result instead of the "
                             "human-readable report")
    args = parser.parse_args()

    if args.timeout <= 0 or args.timeout > 600:
        print("[ERROR] --timeout must be between 1 and 600 seconds",
              file=sys.stderr)
        return 1

    _cli.check_cli_available()

    try:
        if args.guest_checks:
            return run_guest_checks_mode(args.json)
        if not args.region_id:
            print("STATUS: FAIL")
            print("NEXT_ACTION: ask the customer for the RegionId (all "
                  "verified queries require it); optionally run "
                  "--guest-checks meanwhile for offline guidance")
            return 1
        args.region_id = validate_region(args.region_id)
        if args.list_instances:
            return run_listing_mode(args)
        if not args.instance_id:
            print("STATUS: FAIL")
            print("NEXT_ACTION: no InstanceId given - run with "
                  "--list-instances to show candidates in "
                  f"{args.region_id}, then re-run with --instance-id")
            return 1
        args.instance_id = validate_instance_id(args.instance_id)
        return run_diagnosis(args)
    except ValueError as e:
        print(f"[ERROR] {e}", file=sys.stderr)
        print("STATUS: FAIL")
        print("NEXT_ACTION: fix the reported input parameter and re-run")
        return 1


if __name__ == "__main__":
    sys.exit(main())
