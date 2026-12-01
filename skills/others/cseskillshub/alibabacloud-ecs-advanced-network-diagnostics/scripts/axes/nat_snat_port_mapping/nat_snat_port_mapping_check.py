#!/usr/bin/env python3
"""
nat_snat_port_mapping_check.py -- single entry point of the
alibabacloud-ecs-nat-snat-port-mapping skill.

WHAT THIS SCRIPT DOES
---------------------
Collects read-only evidence for an Alibaba Cloud NAT / SNAT / DNAT
(port-mapping) review of ECS instances in one region, walks a fixed
verification chain (instance -> public path -> EIP -> NAT gateway -> SNAT /
DNAT entry -> route -> security group -> guest -> bandwidth), prints an
evidence report, and emits manual console guidance.

PERMISSION CONTRACT
-------------------
Read-only. This script calls nothing but the five actions declared in
references/ram-policies.md, all of them Describe / Get calls:

    sts get-caller-identity        (plugin mode, lowercase-hyphenated)
    ecs DescribeInstances          (2014-05-26)
    ecs DescribeInstanceStatus     (2014-05-26)
    ecs DescribeInvocations        (2014-05-26, historical output only)
    vpc DescribeEipAddresses       (2016-04-28)

It never invokes a mutating API, never prints a mutating command, and never
executes anything inside a customer instance. Guest-side read-only commands
are PRINTED for the customer to run and paste back; ``--check-command``
validates a proposed command against that read-only whitelist and refuses it
when it is not on it.

ANTI-HALLUCINATION CONTRACT
---------------------------
Every ID, address, status and bandwidth figure in the report is copied from a
live API response. NAT gateways, SNAT entries, DNAT forwarding entries and VPC
route tables are outside the verified action set of this build, so those links
are reported as MANUAL CHECK with the console page to open -- never as a
guessed value. Missing fields stay missing. A failed or empty call is recorded
as a limitation.

STATUS contract printed on the last two lines of every run:
    STATUS: OK | DEGRADED | FAIL
    NEXT_ACTION: <one concrete next step>

Usage:
  python3 nat_snat_port_mapping_check.py --region cn-hangzhou
  python3 nat_snat_port_mapping_check.py --region cn-hangzhou \
      --instance-id i-xxxxxxxx --direction egress
  python3 nat_snat_port_mapping_check.py --region cn-hangzhou \
      --symptom "SNAT configured but still no internet" --json
  python3 nat_snat_port_mapping_check.py --check-command "ss -tlnp"
"""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import sys
from typing import Any, Optional

import _cli
from _cli import CliError
from _constants import (
    CHECKLIST_CONSULT,
    CHECKLIST_EGRESS,
    CHECKLIST_INGRESS,
    DEFAULT_TIMEOUT,
    DIRECTION_KEYWORDS,
    FAQ_TOPICS,
    GUEST_COMMANDS,
    GUEST_COMMANDS_NOTICE,
    GUEST_COMMAND_SIDE_EFFECT_TOKENS,
    GUEST_EVIDENCE_MARKERS,
    GUEST_LINKS,
    HANDOFF_MAP,
    HANDOFF_TEMPLATE,
    HELP_DOCS,
    INVOCATION_MAX_PAGES,
    MAX_INSTANCE_ARGS,
    MAX_LIST_ITEMS,
    MAX_OUTPUT_PREVIEW,
    NAT_BOUND_EIP_TYPES,
    REPORT_GAP_NOTE,
    SKILL_NAME,
    UNQUERYABLE_LINKS,
    VERIFIED_READ_ACTIONS,
)

# ---------------------------------------------------------------------------
# Verdict vocabulary
# ---------------------------------------------------------------------------
# PASS       a live read-only API response supports the expected condition
# ATTENTION  a live read-only API response contradicts it
# INFO       a live fact that changes how the rest should be read
# MANUAL     not queryable by this build; console check required (named gap)
# GUEST      only read-only output from inside the instance can settle it
# SKIPPED    input missing / an earlier link made this link irrelevant

PASS = "PASS"
ATTENTION = "ATTENTION"
INFO = "INFO"
MANUAL = "MANUAL"
GUEST = "GUEST"
SKIPPED = "SKIPPED"

VERDICT_TEXT = {
    PASS: "confirmed by live read-only API data",
    ATTENTION: "contradicted by live read-only API data",
    INFO: "noted from live read-only API data",
    MANUAL: "MANUAL CHECK - not queryable by this build",
    GUEST: "AWAITING OUTPUT - needs a read-only command run in the guest",
    SKIPPED: "skipped",
}

# Runtime timeout, set from --timeout in main().
TIMEOUT = DEFAULT_TIMEOUT


def warn(message: str) -> None:
    """Surface a non-fatal problem on stderr and keep going."""
    print(f"[WARN] {message}", file=sys.stderr)


# ---------------------------------------------------------------------------
# Small dict / list helpers
# ---------------------------------------------------------------------------

def dig(obj: Any, *path: str) -> Any:
    """Walk nested dicts; return None on any miss (never raises)."""
    node = obj
    for key in path:
        if not isinstance(node, dict):
            return None
        node = node.get(key)
    return node


def as_list(value: Any) -> list:
    """Normalize 'maybe a list, maybe a scalar, maybe None' into a list."""
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return value
    return [value]


def text_of(value: Any) -> str:
    """Render an API value as compact display text ('-' when absent)."""
    if value is None or value == "":
        return "-"
    return str(value)


def decode_maybe_base64(value: str) -> str:
    """Decode a base64 payload when it clearly is one, else return the input.

    Cloud Assistant reports command content and output base64-encoded. A
    payload is only replaced by its decoding when the decoding is printable
    ASCII; anything else is kept verbatim so nothing is silently mangled.
    """
    raw = (value or "").strip()
    if not raw:
        return ""
    try:
        decoded = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError):
        return raw
    try:
        text = decoded.decode("ascii")
    except UnicodeDecodeError:
        return raw
    if text and all(ch == "\n" or ch == "\t" or 32 <= ord(ch) < 127
                    for ch in text):
        return text
    return raw


def preview(text: str, limit: int = MAX_OUTPUT_PREVIEW) -> str:
    """Single-line, credential-masked, length-capped preview of free text."""
    flat = " ".join((text or "").split())
    masked = _cli.mask_secrets(flat)
    if len(masked) > limit:
        return masked[:limit] + " ...[truncated]"
    return masked


# ---------------------------------------------------------------------------
# Read-only collection layer (the ONLY place cloud calls happen)
# ---------------------------------------------------------------------------

def fetch_caller_identity(profile: Optional[str]) -> dict:
    """sts get-caller-identity. Returns {} when it fails (recorded upstream)."""
    try:
        return _cli.call("sts", "GetCallerIdentity", {}, profile=profile,
                         timeout=TIMEOUT)
    except CliError as e:
        warn(f"sts get-caller-identity failed: {e}")
        return {}


def fetch_instances(region: str, profile: Optional[str],
                    instance_ids: list) -> tuple[list, str]:
    """ecs DescribeInstances -- region-wide listing, or a targeted lookup."""
    params: dict[str, Any] = {"RegionId": region}
    if instance_ids:
        params["InstanceIds"] = json.dumps(instance_ids)
    try:
        raw = _cli.paginate_page_number(
            "ecs", "DescribeInstances", params,
            ["Instances", "Instance"], region=region, profile=profile,
            timeout=TIMEOUT)
    except CliError as e:
        return [], f"{e.code or 'unknown'}: {e}"
    if not instance_ids and len(raw) > MAX_LIST_ITEMS:
        warn(f"DescribeInstances returned {len(raw)} instances; only the "
             f"first {MAX_LIST_ITEMS} are reported")
        raw = raw[:MAX_LIST_ITEMS]
    return [summarize_instance(item) for item in raw if isinstance(item, dict)], ""


def fetch_instance_status(region: str, profile: Optional[str],
                          instance_ids: list) -> tuple[dict, str]:
    """ecs DescribeInstanceStatus -- cheap liveness cross-check."""
    if not instance_ids:
        return {}, ""
    params: dict[str, Any] = {"RegionId": region}
    for index, instance_id in enumerate(instance_ids[:MAX_INSTANCE_ARGS], 1):
        params[f"InstanceId.{index}"] = instance_id
    try:
        raw = _cli.paginate_page_number(
            "ecs", "DescribeInstanceStatus", params,
            ["InstanceStatuses", "InstanceStatus"], region=region,
            profile=profile, timeout=TIMEOUT)
    except CliError as e:
        return {}, f"{e.code or 'unknown'}: {e}"
    mapping = {}
    for item in raw:
        if isinstance(item, dict):
            key = str(item.get("InstanceId") or "")
            if key:
                mapping[key] = str(item.get("Status") or "")
    return mapping, ""


def fetch_eips(region: str, profile: Optional[str],
               eip_address: Optional[str]) -> tuple[list, str]:
    """vpc DescribeEipAddresses -- every EIP with its live binding status."""
    params: dict[str, Any] = {"RegionId": region}
    if eip_address:
        params["EipAddress"] = eip_address
    try:
        raw = _cli.paginate_page_number(
            "vpc", "DescribeEipAddresses", params,
            ["EipAddresses", "EipAddress"], region=region, profile=profile,
            timeout=TIMEOUT)
    except CliError as e:
        return [], f"{e.code or 'unknown'}: {e}"
    if len(raw) > MAX_LIST_ITEMS:
        warn(f"DescribeEipAddresses returned {len(raw)} EIPs; only the first "
             f"{MAX_LIST_ITEMS} are reported")
        raw = raw[:MAX_LIST_ITEMS]
    return [summarize_eip(item) for item in raw if isinstance(item, dict)], ""


def fetch_invocations(region: str, profile: Optional[str],
                      instance_id: Optional[str]) -> tuple[list, str]:
    """ecs DescribeInvocations -- Cloud Assistant HISTORY only (read-only).

    This never runs a command. It only reads what an earlier, already
    authorized run left behind, so previously collected guest-side read-only
    evidence can be reused instead of asking again.
    """
    params: dict[str, Any] = {"RegionId": region, "IncludeOutput": True}
    if instance_id:
        params["InstanceId"] = instance_id
    try:
        raw = _cli.paginate_page_number(
            "ecs", "DescribeInvocations", params,
            ["Invocations", "Invocation"], region=region, profile=profile,
            max_pages=INVOCATION_MAX_PAGES, timeout=TIMEOUT)
    except CliError as e:
        return [], f"{e.code or 'unknown'}: {e}"
    records = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        records.append(summarize_invocation(item))
    return records, ""


def summarize_instance(raw: dict) -> dict:
    """Project one DescribeInstances item onto the fields this tier needs.

    Absent fields stay absent ('' / None) -- they are never invented.
    """
    vpc_attrs = raw.get("VpcAttributes") or {}
    return {
        "instance_id": str(raw.get("InstanceId") or ""),
        "instance_name": str(raw.get("InstanceName") or ""),
        "status": str(raw.get("Status") or ""),
        "region_id": str(raw.get("RegionId") or ""),
        "zone_id": str(raw.get("ZoneId") or ""),
        "network_type": str(raw.get("InstanceNetworkType") or ""),
        "os_type": str(raw.get("OSType") or ""),
        "charge_type": str(raw.get("InstanceChargeType") or ""),
        "vpc_id": str(vpc_attrs.get("VpcId") or ""),
        "vswitch_id": str(vpc_attrs.get("VSwitchId") or ""),
        "nat_gateway_id": str(vpc_attrs.get("NatGatewayId") or ""),
        "private_ips": [str(x) for x in as_list(
            dig(vpc_attrs, "PrivateIpAddress", "IpAddress"))],
        "public_ips": [str(x) for x in as_list(
            dig(raw.get("PublicIpAddress"), "IpAddress"))],
        "eip_address": str(dig(raw.get("EipAddress"), "IpAddress") or ""),
        "eip_allocation_id": str(
            dig(raw.get("EipAddress"), "AllocationId") or ""),
        "bandwidth_out_mbps": raw.get("InternetMaxBandwidthOut"),
        "security_group_ids": [str(x) for x in as_list(
            dig(raw.get("SecurityGroupIds"), "SecurityGroupId"))],
    }


def summarize_eip(raw: dict) -> dict:
    """Project one DescribeEipAddresses item; both binding spellings merged."""
    return {
        "allocation_id": str(raw.get("AllocationId") or ""),
        "internet_address": str(raw.get("InternetAddress") or ""),
        "name": str(raw.get("Name") or ""),
        "status": str(raw.get("Status") or ""),
        "bandwidth_mbps": str(raw.get("Bandwidth") or ""),
        "bound_instance_id": str(raw.get("InstanceId") or ""),
        "associated_instance_id": str(raw.get("AssociatedInstanceId") or ""),
        "associated_instance_type": str(
            raw.get("AssociatedInstanceType") or ""),
        "private_address": str(raw.get("PrivateIpAddress") or ""),
        "instance_network_type": str(raw.get("InstanceNetworkType") or ""),
    }


def bound_to(eip: dict) -> str:
    """The instance / gateway id an EIP is currently attached to, if any."""
    return eip["associated_instance_id"] or eip["bound_instance_id"]


def bound_kind(eip: dict) -> str:
    """The kind of object an EIP is attached to, if any."""
    return eip["associated_instance_type"]


def is_nat_eip(eip: dict) -> bool:
    """True when live data shows the EIP sits on a NAT gateway."""
    return bound_kind(eip) in NAT_BOUND_EIP_TYPES


def summarize_invocation(raw: dict) -> dict:
    """Project one Cloud Assistant history record (command + stored output)."""
    command = decode_maybe_base64(str(raw.get("CommandContent") or ""))
    command_name = str(raw.get("CommandName") or "")
    holders = []
    for item in as_list(dig(raw, "InvokeInstances", "InvokeInstance")):
        if not isinstance(item, dict):
            continue
        holders.append({
            "instance_id": str(item.get("InstanceId") or ""),
            "invocation_status": str(item.get("InvocationStatus") or ""),
            "exit_code": item.get("ExitCode"),
            "output_preview": preview(
                decode_maybe_base64(str(item.get("Output") or ""))),
        })
    return {
        "invoke_id": str(raw.get("InvokeId") or ""),
        "command_name": command_name,
        "command_type": str(raw.get("CommandType") or ""),
        "invocation_status": str(raw.get("InvocationStatus") or ""),
        "creation_time": str(raw.get("CreationTime") or ""),
        "command_preview": preview(command, 200),
        "instances": holders,
    }


# ---------------------------------------------------------------------------
# Symptom classification and handoff (S4)
# ---------------------------------------------------------------------------

def classify_direction(symptom: str, explicit: str) -> tuple[str, list]:
    """Return (direction, matched keyword phrases).

    'auto' classifies from the customer wording; an explicit --direction
    always wins so a misclassified sentence can be overridden.
    """
    if explicit != "auto":
        return explicit, [f"--direction {explicit}"]
    haystack = (symptom or "").lower()
    if not haystack.strip():
        return "egress", ["default: no symptom wording supplied"]
    scored = []
    for direction, keywords in DIRECTION_KEYWORDS.items():
        hits = [k for k in keywords if k.lower() in haystack]
        if hits:
            scored.append((len(hits), direction, hits))
    if not scored:
        return "egress", ["default: no NAT / port-mapping keyword matched"]
    scored.sort(key=lambda row: row[0], reverse=True)
    _, direction, hits = scored[0]
    return direction, hits


def detect_handoff(symptom: str) -> list:
    """Non-tier symptoms present in the wording (recognized, never diagnosed)."""
    haystack = (symptom or "").lower()
    matched = []
    for entry in HANDOFF_MAP:
        hits = [k for k in entry["keywords"] if k.lower() in haystack]
        if hits:
            matched.append({"target": entry["target"],
                            "reason": entry["reason"],
                            "matched": hits})
    return matched


# ---------------------------------------------------------------------------
# Read-only guest command whitelist enforcement
# ---------------------------------------------------------------------------

def _normalize_command(cmd: str) -> str:
    return " ".join((cmd or "").split()).lower()


WHITELISTED_COMMANDS = {
    _normalize_command(entry["cmd"])
    for entries in GUEST_COMMANDS.values() for entry in entries
}


def evaluate_guest_command(cmd: str) -> tuple:
    """Decide whether one proposed guest command is on the read-only list.

    Returns (accepted, reason). Two independent conditions must hold: the
    command must match a whitelisted entry exactly, and it must carry none of
    the side-effect fragments. Anything else is refused -- including chained
    or redirected variants of an otherwise harmless command.
    """
    normalized = _normalize_command(cmd)
    if not normalized:
        return False, "empty command"
    side_effects = [token for token in GUEST_COMMAND_SIDE_EFFECT_TOKENS
                    if token in normalized]
    if side_effects:
        return False, ("contains side-effect fragment(s): "
                       + ", ".join(repr(t.strip() or t) for t in side_effects))
    if normalized in WHITELISTED_COMMANDS:
        return True, "on the read-only whitelist and free of side effects"
    return False, ("not on the read-only whitelist in "
                   "references/guest-commands.md")


def run_command_check(cmd: str) -> int:
    """--check-command: answer ACCEPTED / REFUSED for one proposed command."""
    accepted, reason = evaluate_guest_command(cmd)
    print("=" * 72)
    print("Read-only guest command gate")
    print("=" * 72)
    print(f"  command under review : {cmd}")
    print(f"  decision             : {'ACCEPTED' if accepted else 'REFUSED'}")
    print(f"  reason               : {reason}")
    print("")
    print("  Reminder: this build executes nothing inside an instance. An")
    print("  accepted command is still only a suggestion for the customer to")
    print("  run and paste back; a refused command must never be turned into")
    print("  a modified variant and retried.")
    print("")
    print("STATUS: OK")
    print("NEXT_ACTION: " + (
        "ask the customer to run that exact command in the instance and "
        "paste the output back" if accepted else
        "refuse the command, tell the customer why, and ask which read-only "
        "whitelist entry was actually intended"))
    return 0


# ---------------------------------------------------------------------------
# Chain checks
# ---------------------------------------------------------------------------

def check(title: str, verdict: str, evidence: str, next_step: str = "") -> dict:
    return {"id": title, "title": title, "verdict": verdict,
            "evidence": evidence, "next": next_step}


def manual_and_guest_checks(direction: str, guest_pending: bool) -> list:
    """Emit the named gaps: cloud links this build cannot query, plus the
    links only in-guest read-only output can settle."""
    rows = []
    for link_id, must_hold, where in UNQUERYABLE_LINKS.get(direction, []):
        rows.append(check(link_id, MANUAL,
                          f"this condition must hold: {must_hold}",
                          f"open {where} and read it off the page"))
    if guest_pending:
        for link_id, must_hold in GUEST_LINKS:
            rows.append(check(link_id, GUEST,
                              f"this condition must hold: {must_hold}",
                              "see the read-only command list in this report"))
    return rows


def build_egress_checks(ev: dict, target: Optional[dict]) -> list:
    rows = []
    if target is None:
        rows.append(check("instance-resolved", ATTENTION,
                          ev["instances_error"] or
                          "no instance matched the input in this region",
                          "re-run with --instance-id, or check the region"))
        return rows + manual_and_guest_checks("egress", True)

    running = target["status"] or ev["statuses"].get(target["instance_id"], "")
    rows.append(check("instance-state",
                      PASS if running == "Running" else ATTENTION,
                      f"InstanceId={target['instance_id']} "
                      f"Status={text_of(running)} (DescribeInstances; "
                      f"DescribeInstanceStatus="
                      f"{text_of(ev['statuses'].get(target['instance_id']))})",
                      "" if running == "Running" else
                      "an instance that is not Running has no network to "
                      "diagnose first"))

    bandwidth = target["bandwidth_out_mbps"]
    direct_egress = bool(target["eip_address"] or
                         (target["public_ips"] and bandwidth not in (None, 0)))
    rows.append(check("instance-public-path",
                      INFO if direct_egress else PASS,
                      f"PublicIp={text_of(','.join(target['public_ips']))} "
                      f"Eip={text_of(target['eip_address'])} "
                      f"InternetMaxBandwidthOut={text_of(bandwidth)} Mbps",
                      "if the instance already has its own public path, SNAT "
                      "does not apply to it -- see FAQ 'no-nat-direct'"
                      if direct_egress else
                      "the instance has no public path of its own, so its "
                      "egress must come from a NAT gateway SNAT entry"))

    rows.append(check("vswitch-scope", INFO,
                      f"VpcId={text_of(target['vpc_id'])} "
                      f"VSwitchId={text_of(target['vswitch_id'])} "
                      f"PrivateIp={text_of(','.join(target['private_ips']))} "
                      f"NatGatewayId={text_of(target['nat_gateway_id'])} "
                      f"SecurityGroups={text_of(','.join(target['security_group_ids']))}",
                      "the SNAT entry must cover THIS VSwitch (or this "
                      "private IP, or the whole VPC)"))

    if ev["eips_error"]:
        rows.append(check("eip-inventory", ATTENTION, ev["eips_error"],
                          "check the credential against "
                          "references/ram-policies.md"))
    else:
        rows.append(check("eip-inventory",
                          PASS if ev["eips"] else ATTENTION,
                          f"{len(ev['eips'])} EIP(s) reported in "
                          f"{ev['region']}",
                          "" if ev["eips"] else
                          "with no EIP in the region there is nothing a SNAT "
                          "entry could use"))

    nat_eips = [e for e in ev["eips"] if is_nat_eip(e)]
    if ev["eips_error"]:
        rows.append(check("eip-on-nat-gateway", SKIPPED,
                          "not evaluated (the EIP query failed)", ""))
    elif not nat_eips:
        attached = [f"{e['internet_address']}->{bound_to(e) or 'unbound'}"
                    f"({bound_kind(e) or 'none'})" for e in ev["eips"][:5]]
        rows.append(check("eip-on-nat-gateway", ATTENTION,
                          "no EIP in this region is reported on a NAT "
                          f"gateway; what is attached: {text_of('; '.join(attached))}",
                          "an EIP has to sit on the NAT gateway before a SNAT "
                          "entry can use it"))
    else:
        for eip in nat_eips:
            usable = eip["status"] == "InUse"
            rows.append(check("eip-on-nat-gateway",
                              PASS if usable else ATTENTION,
                              f"EIP={eip['internet_address']} "
                              f"AllocationId={eip['allocation_id']} "
                              f"Status={text_of(eip['status'])} "
                              f"Bandwidth={text_of(eip['bandwidth_mbps'])} "
                              f"on {bound_kind(eip)} {bound_to(eip)}",
                              "" if usable else
                              f"the EIP reports Status={text_of(eip['status'])} "
                              "rather than InUse, so it cannot carry SNAT or "
                              "DNAT traffic right now"))

    capped = [e for e in nat_eips
              if e["bandwidth_mbps"].isdigit()
              and int(e["bandwidth_mbps"]) <= 5]
    if nat_eips:
        caps = "; ".join("{}={}Mbps".format(
            e["internet_address"] or "-", e["bandwidth_mbps"] or "-")
            for e in nat_eips)
        rows.append(check("egress-bandwidth-cap",
                          ATTENTION if capped else INFO,
                          "shared egress bandwidth caps: " + caps,
                          "a cap this low explains 'works but very slow' "
                          "before any configuration is wrong" if capped else
                          "compare these caps with the live curve in "
                          "CloudMonitor"))

    rows.append(guest_history_check(ev))
    rows.extend(manual_and_guest_checks("egress", True))
    return rows


def build_ingress_checks(ev: dict, target: Optional[dict]) -> list:
    rows = []
    if target is None:
        rows.append(check("instance-resolved", ATTENTION,
                          ev["instances_error"] or
                          "a port mapping always ends on one instance: no "
                          "instance matched the input in this region",
                          "re-run with --instance-id (the DNAT target)"))
        return rows + manual_and_guest_checks("ingress", True)

    running = target["status"] or ev["statuses"].get(target["instance_id"], "")
    rows.append(check("instance-state",
                      PASS if running == "Running" else ATTENTION,
                      f"InstanceId={target['instance_id']} "
                      f"Status={text_of(running)}",
                      "" if running == "Running" else
                      "a stopped instance answers nothing on any port"))

    rows.append(check("dnat-target-private-ip", INFO,
                      f"the forwarding entry must target "
                      f"{text_of(','.join(target['private_ips']))} in "
                      f"VpcId={text_of(target['vpc_id'])}",
                      "compare this address with the internal address in the "
                      "forwarding entry"))

    rows.append(check("security-groups-found",
                      PASS if target["security_group_ids"] else ATTENTION,
                      f"SecurityGroupIds={text_of(','.join(target['security_group_ids']))}",
                      "" if target["security_group_ids"] else
                      "an instance with no security group cannot be checked "
                      "for the inbound rule"))

    if target["public_ips"] or target["eip_address"]:
        rows.append(check("instance-own-public-path", INFO,
                          "this instance already has its own public path: "
                          f"PublicIp={text_of(','.join(target['public_ips']))} "
                          f"Eip={text_of(target['eip_address'])}",
                          "a port mapping is not needed for it; test this "
                          "address directly instead"))

    if ev["eips_error"]:
        rows.append(check("eip-inventory", ATTENTION, ev["eips_error"],
                          "check the credential against "
                          "references/ram-policies.md"))
        rows.append(check("eip-on-nat-gateway", SKIPPED,
                          "not evaluated (the EIP query failed)", ""))
    else:
        nat_eips = [e for e in ev["eips"] if is_nat_eip(e)]
        listed = "; ".join("{}[{}]".format(e["internet_address"] or "-",
                                           e["status"] or "-")
                           for e in nat_eips)
        rows.append(check("eip-on-nat-gateway",
                          PASS if nat_eips else ATTENTION,
                          listed or ("no EIP on a NAT gateway; "
                                     f"{len(ev['eips'])} EIP(s) reported in "
                                     "the region"),
                          "" if nat_eips else
                          "without an EIP on the NAT gateway the mapped port "
                          "has nothing to answer on"))

    rows.append(guest_history_check(ev))
    rows.extend(manual_and_guest_checks("ingress", True))
    return rows


def build_consult_checks(ev: dict) -> list:
    rows = []
    without = [i for i in ev["instances"]
               if not (i["public_ips"] or i["eip_address"])]
    withown = [i for i in ev["instances"]
               if i["public_ips"] or i["eip_address"]]
    nat_eips = [e for e in ev["eips"] if is_nat_eip(e)]
    rows.append(check("current-public-shape",
                      PASS if not ev["instances_error"] else ATTENTION,
                      f"{len(withown)} instance(s) already carry a fixed "
                      f"public IP or their own EIP; {len(without)} rely on a "
                      f"shared path; {len(nat_eips)} EIP(s) sit on a NAT "
                      f"gateway",
                      "shared SNAT egress is the option for the second group"))
    rows.append(guest_history_check(ev))
    rows.extend(manual_and_guest_checks("consult", False))
    return rows


def guest_history_check(ev: dict) -> dict:
    """Reusable read-only guest evidence from Cloud Assistant HISTORY only.

    This reports on records an earlier authorized run already left behind. It
    never triggers an execution.
    """
    if ev["invocations_error"]:
        return check("guest-evidence-history", SKIPPED,
                     f"Cloud Assistant history not readable: "
                     f"{ev['invocations_error']}",
                     "a permission-shaped failure means the credential lacks "
                     "ecs:DescribeInvocations")
    relevant = [r for r in ev["invocations"]
                if any(marker in (r["command_name"] + " "
                                  + r["command_preview"]).lower()
                       for marker in GUEST_EVIDENCE_MARKERS)]
    if not relevant:
        return check("guest-evidence-history", SKIPPED,
                     f"{len(ev['invocations'])} historical Cloud Assistant "
                     "record(s), none carrying listening / routing / firewall "
                     "readings",
                     "ask the customer for the read-only output listed below")
    return check("guest-evidence-history", INFO,
                 "; ".join(f"{r['command_name'] or r['command_type']}"
                           f" on {text_of(','.join(h['instance_id'] for h in r['instances']))}"
                           f" status={text_of(r['invocation_status'])} "
                           f"at {text_of(r['creation_time'])}"
                           for r in relevant[:3]),
                 "reuse this recorded output as guest evidence, or refresh it "
                 "by asking the customer to run the same read-only command")


def build_checks(direction: str, ev: dict, target: Optional[dict]) -> list:
    if direction == "ingress":
        return build_ingress_checks(ev, target)
    if direction == "consult":
        return build_consult_checks(ev)
    return build_egress_checks(ev, target)


# ---------------------------------------------------------------------------
# Guidance
# ---------------------------------------------------------------------------

def doc_map() -> dict:
    """Fill-in map for the {placeholders} inside the guided checklists."""
    return {
        "eip_bind": HELP_DOCS["eip_bind_unbind"],
        "sg_guide": HELP_DOCS["security_group_guide"],
        "bandwidth": HELP_DOCS["network_bandwidth"],
        "public_best": HELP_DOCS["public_bandwidth_best_practices"],
        "public_ip_to_eip": HELP_DOCS["public_ip_to_eip"],
    }


def build_guidance(direction: str) -> list:
    source = {"egress": CHECKLIST_EGRESS, "ingress": CHECKLIST_INGRESS,
              "consult": CHECKLIST_CONSULT}[direction]
    return [row.format(**doc_map()) for row in source]


def build_guest_commands(os_type: str) -> dict:
    """Pick the read-only guest command set for the instance platform.

    An unknown platform lists both, because guessing Windows for a Linux
    guest (or the reverse) would send the customer down the wrong path.
    """
    kind = (os_type or "").lower()
    if kind.startswith("linux"):
        return {"linux": GUEST_COMMANDS["linux"]}
    if kind.startswith("windows"):
        return {"windows": GUEST_COMMANDS["windows"]}
    return dict(GUEST_COMMANDS)


# ---------------------------------------------------------------------------
# Status
# ---------------------------------------------------------------------------

def compute_status(ev: dict, checks: list) -> tuple:
    """(STATUS, next_action, missing list) -- see SKILL.md for the semantics."""
    missing = []
    if ev["identity_error"]:
        missing.append(f"caller identity ({ev['identity_error']})")
    if ev["instances_error"]:
        missing.append(f"instance inventory ({ev['instances_error']})")
    if ev["eips_error"]:
        missing.append(f"EIP inventory ({ev['eips_error']})")
    if ev["status_error"]:
        missing.append(f"instance status cross-check ({ev['status_error']})")
    if ev["invocations_error"]:
        missing.append(f"Cloud Assistant history ({ev['invocations_error']})")
    for row in checks:
        if row["verdict"] == MANUAL:
            missing.append(f"console check: {row['title']}")
        elif row["verdict"] == GUEST:
            missing.append(f"guest read-only output: {row['title']}")

    hard_failures = sum(1 for key in ("instances_error", "eips_error")
                        if ev[key])
    if not ev["instances"] and not ev["eips"]:
        if hard_failures:
            return "FAIL", ("fix the failed read-only queries first (see "
                            "STATUS: FAIL causes above), then re-run the same "
                            "command"), missing
    contradicted = [row for row in checks if row["verdict"] == ATTENTION]
    if contradicted:
        head = ("act on the links marked ATTENTION above; each one names the "
                "console page or the value that is wrong")
    else:
        head = ("work through the guided checklist in this report and "
                "re-test from outside the VPC once every MANUAL / GUEST item "
                "is answered")
    if missing:
        return "DEGRADED", head, missing
    return "OK", ("no gap left: re-test the path and, if the symptom "
                  "persists, re-run this check to compare evidence"), missing


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

BAR = "=" * 72


def render_human(ev: dict, direction: str, matched: list, handoff: list,
                 checks: list, guidance: list, guest: dict,
                 status: str, next_action: str, missing: list) -> None:
    print(BAR)
    print(f" NAT / SNAT / DNAT port-mapping review  ({SKILL_NAME})")
    print(BAR)
    print("  mode           : read-only (no cloud change, no in-instance "
          "execution)")
    print(f"  session id     : {_cli.session_id()}")
    print(f"  account uid    : {text_of(ev['uid'])}")
    print(f"  region         : {ev['region']}")
    print(f"  direction      : {direction} "
          f"(matched: {text_of(', '.join(matched[:6]))})")
    print(f"  user-agent     : {_cli.user_agent()}")
    print("")
    print("  cloud actions this run may use (whitelist):")
    for action in VERIFIED_READ_ACTIONS:
        print(f"    - {action}")

    if handoff:
        print("")
        print(BAR)
        print(" ALSO PRESENT IN THE WORDING (recognized, NOT diagnosed here)")
        print(BAR)
        for entry in handoff:
            print(f"  - matched {entry['matched']}")
            print("    " + HANDOFF_TEMPLATE.format(
                reason=entry["reason"], target=entry["target"]))

    print("")
    print(BAR)
    print(" [1] INSTANCE INVENTORY  (ecs DescribeInstances)")
    print(BAR)
    if ev["instances_error"]:
        print(f"  [WARN] query failed: {ev['instances_error']}")
    if not ev["instances"]:
        print("  no instance returned for this region / id filter")
    print(f"  {'instance':<24}{'status':<12}{'private ip':<16}"
          f"{'public / EIP':<18}{'vSwitch':<22}")
    for inst in ev["instances"][:MAX_LIST_ITEMS]:
        public = ",".join(inst["public_ips"]) or inst["eip_address"] or "-"
        print(f"  {inst['instance_id'][:24]:<24}{inst['status'][:12]:<12}"
              f"{(','.join(inst['private_ips']) or '-')[:16]:<16}"
              f"{public[:18]:<18}{(inst['vswitch_id'] or '-')[:22]:<22}")
        print(f"      vpc={text_of(inst['vpc_id'])} "
              f"sg={text_of(','.join(inst['security_group_ids']))} "
              f"natGatewayId={text_of(inst['nat_gateway_id'])} "
              f"bandwidthOut={text_of(inst['bandwidth_out_mbps'])}Mbps "
              f"os={text_of(inst['os_type'])}")

    print("")
    print(BAR)
    print(" [2] EIP INVENTORY  (vpc DescribeEipAddresses)")
    print(BAR)
    if ev["eips_error"]:
        print(f"  [WARN] query failed: {ev['eips_error']}")
    if not ev["eips"]:
        print("  no EIP reported in this region")
    for eip in ev["eips"][:MAX_LIST_ITEMS]:
        print(f"  {eip['internet_address'] or '-':<18}"
              f"status={text_of(eip['status']):<14}"
              f"bandwidth={text_of(eip['bandwidth_mbps']):<10}"
              f"bound={text_of(bound_to(eip))}"
              f" ({text_of(bound_kind(eip))})")
        print(f"      allocationId={text_of(eip['allocation_id'])} "
              f"name={text_of(eip['name'])} "
              f"privateIp={text_of(eip['private_address'])}")

    print("")
    print(BAR)
    print(" [3] CLOUD ASSISTANT HISTORY  (ecs DescribeInvocations, "
          "historical readings only)")
    print(BAR)
    if ev["invocations_error"]:
        print(f"  [WARN] query failed: {ev['invocations_error']}")
    elif not ev["invocations"]:
        print("  no historical invocation found")
    for record in ev["invocations"][:10]:
        relevant = any(marker in (record["command_name"] + " "
                                  + record["command_preview"]).lower()
                       for marker in GUEST_EVIDENCE_MARKERS)
        print(f"  [{' reuse' if relevant else '  none'}]"
              f" {text_of(record['command_name']):<22}"
              f"type={text_of(record['command_type']):<18}"
              f"status={text_of(record['invocation_status'])}")
        print(f"      invokeId={text_of(record['invoke_id'])} "
              f"created={text_of(record['creation_time'])} "
              f"command={text_of(record['command_preview'])}")
        if relevant:
            for holder in record["instances"][:3]:
                print(f"      on {text_of(holder['instance_id'])}: "
                      f"{text_of(holder['output_preview'])}")

    print("")
    print(BAR)
    print(" [4] VERIFICATION CHAIN  (fixed order, live evidence per link)")
    print(BAR)
    for row in checks:
        print(f"  [{row['verdict']:<9}] {row['title']}")
        if row["evidence"]:
            print(f"               evidence: {row['evidence']}")
        if row["next"]:
            print(f"               next    : {row['next']}")
        print(f"               basis   : {VERDICT_TEXT[row['verdict']]}")

    print("")
    print(BAR)
    print(" [5] GUIDED CHECKLIST  (manual console steps; this skill applies "
          "nothing)")
    print(BAR)
    for index, row in enumerate(guidance, 1):
        print(f"  {index}. {row}")

    print("")
    print(BAR)
    print(" [6] READ-ONLY GUEST COMMANDS  (run them yourself and paste the "
          "output)")
    print(BAR)
    print(f"  {GUEST_COMMANDS_NOTICE}")
    for family, entries in guest.items():
        print(f"  {family}:")
        for entry in entries:
            print(f"    {entry['cmd']}")
            print(f"        purpose: {entry['purpose']}")

    print("")
    print(BAR)
    print(" [7] KNOWN CAUSES FOR THIS DIRECTION")
    print(BAR)
    for faq in FAQ_TOPICS.values():
        print(f"  - {faq['question']}")
        print(f"    {faq['answer']}")

    print("")
    print(BAR)
    print(" Summary")
    print(BAR)
    print(f"  checked   : {len([r for r in checks if r['verdict'] in (PASS, ATTENTION, INFO)])} "
          f"link(s) from live read-only API data, "
          f"{len([r for r in checks if r['verdict'] == MANUAL])} console-only, "
          f"{len([r for r in checks if r['verdict'] == GUEST])} needing guest "
          f"read-only output")
    contradicted = [r for r in checks if r["verdict"] == ATTENTION]
    if contradicted:
        print("  findings  : " + " | ".join(
            f"{r['title']}: {r['evidence']}" for r in contradicted))
    else:
        print("  findings  : no live read-only API data contradicted the "
              "expected configuration; the remaining links are the console "
              "and guest ones listed above")
    print(f"  limitation: {REPORT_GAP_NOTE}")
    if missing:
        print("  missing evidence:")
        for item in missing:
            print(f"    - {item}")
    print("")
    print(f"STATUS: {status}")
    print(f"NEXT_ACTION: {next_action}")


def render_json(ev: dict, direction: str, matched: list, handoff: list,
                checks: list, guidance: list, guest: dict,
                status: str, next_action: str, missing: list) -> None:
    payload = {
        "skill": SKILL_NAME,
        "session_id": _cli.session_id(),
        "user_agent": _cli.user_agent(),
        "mode": "read-only",
        "uid": ev["uid"] or None,
        "region": ev["region"],
        "direction": direction,
        "direction_matched": matched,
        "allowed_actions": list(VERIFIED_READ_ACTIONS),
        "handoff_candidates": handoff,
        "evidence": {
            "instances": ev["instances"],
            "instance_status_crosscheck": ev["statuses"],
            "eips": ev["eips"],
            "cloud_assistant_history": ev["invocations"],
            "query_errors": {key: value for key, value in (
                ("instances", ev["instances_error"]),
                ("eips", ev["eips_error"]),
                ("instance_status", ev["status_error"]),
                ("invocations", ev["invocations_error"]),
                ("identity", ev["identity_error"])) if value},
        },
        "chain": checks,
        "guided_checklist": guidance,
        "guest_readonly_commands": guest,
        "guest_commands_notice": GUEST_COMMANDS_NOTICE,
        "summary": (
            f"{len([r for r in checks if r['verdict'] in (PASS, ATTENTION, INFO)])} "
            f"chain link(s) settled from live read-only API data; "
            f"{len([r for r in checks if r['verdict'] == MANUAL])} need the "
            f"console; {len([r for r in checks if r['verdict'] == GUEST])} "
            f"need read-only output from inside the instance. "
            f"{REPORT_GAP_NOTE}"),
        "missing_evidence": missing,
        "status": status,
        "next_action": next_action,
    }
    print(json.dumps(payload, indent=2, ensure_ascii=False))


# ---------------------------------------------------------------------------
# Entry
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="nat_snat_port_mapping_check.py",
        description="Read-only NAT / SNAT / DNAT port-mapping review for ECS "
                    "instances: collects verified Describe evidence, walks "
                    "the fixed chain, and prints manual console guidance. "
                    "Changes nothing on the account and executes nothing "
                    "inside an instance.",
        epilog="Examples:\n"
               "  --region cn-hangzhou --instance-id i-xxx --direction egress\n"
               "  --region cn-hangzhou --symptom \"DNAT port mapping does not "
               "work\"\n"
               "  --check-command \"ss -tlnp\"\n",
    )
    parser.add_argument("--region", default=None,
                        help="Alibaba Cloud region id, e.g. cn-hangzhou "
                             "(required unless --check-command is used)")
    parser.add_argument("--instance-id", action="append", default=None,
                        metavar="ID",
                        help="target instance id; repeatable, up to "
                             f"{MAX_INSTANCE_ARGS}")
    parser.add_argument("--eip-address", default=None,
                        help="restrict the EIP query to this address")
    parser.add_argument("--nat-gateway-id", default=None,
                        help="NAT gateway id declared by the customer "
                             "(recorded as declared scope: this build cannot "
                             "query NAT gateways)")
    parser.add_argument("--snat-table-id", default=None,
                        help="SNAT table id declared by the customer "
                             "(recorded as declared scope)")
    parser.add_argument("--forward-table-id", default=None,
                        help="forwarding table id declared by the customer "
                             "(recorded as declared scope)")
    parser.add_argument("--symptom", default="",
                        help="the customer's own wording, used to classify "
                             "egress / ingress / consult and to spot "
                             "out-of-scope symptoms")
    parser.add_argument("--direction", default="auto",
                        choices=["auto", "egress", "ingress", "consult"],
                        help="force the scenario instead of classifying")
    parser.add_argument("--profile", default=None,
                        help="optional aliyun CLI credential profile name")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT,
                        help=f"per-call timeout in seconds "
                             f"(default {DEFAULT_TIMEOUT})")
    parser.add_argument("--check-command", default=None, metavar="CMD",
                        help="validate one proposed guest command against the "
                             "read-only whitelist and refuse it otherwise")
    parser.add_argument("--json", action="store_true",
                        help="machine-readable output for agents")
    return parser


def collect(region: str, profile: Optional[str], instance_ids: list,
            eip_address: Optional[str]) -> dict:
    """Run the whole verified read-only surface once and hold the result."""
    ev: dict = {
        "region": region, "uid": "", "identity_error": "",
        "instances": [], "instances_error": "",
        "statuses": {}, "status_error": "",
        "eips": [], "eips_error": "",
        "invocations": [], "invocations_error": "",
    }
    identity = fetch_caller_identity(profile)
    if identity:
        ev["uid"] = str(identity.get("AccountId") or "")
    else:
        ev["identity_error"] = ("sts get-caller-identity returned nothing "
                                "(NoPermission / ImplicitDeny / no configured "
                                "credential)")

    ev["instances"], ev["instances_error"] = fetch_instances(
        region, profile, instance_ids)
    resolved_ids = ([i["instance_id"] for i in ev["instances"]]
                    if not instance_ids else instance_ids)
    ev["statuses"], ev["status_error"] = fetch_instance_status(
        region, profile, resolved_ids)
    ev["eips"], ev["eips_error"] = fetch_eips(region, profile, eip_address)

    single = resolved_ids[0] if len(resolved_ids) == 1 else (
        instance_ids[0] if instance_ids else None)
    if single:
        ev["invocations"], ev["invocations_error"] = fetch_invocations(
            region, profile, single)
    else:
        ev["invocations_error"] = ("not queried for a region-wide listing; "
                                   "pass --instance-id to reuse recorded "
                                   "guest evidence")
    return ev


def pick_target(ev: dict, instance_ids: list) -> Optional[dict]:
    """The instance the report reasons about (first resolved one)."""
    if not ev["instances"]:
        return None
    if instance_ids:
        wanted = instance_ids[0]
        for inst in ev["instances"]:
            if inst["instance_id"] == wanted:
                return inst
    return ev["instances"][0]


def declared_scope(args: argparse.Namespace) -> list:
    """Customer-declared ids this build records but cannot verify."""
    rows = []
    for label, value in (("NatGatewayId", args.nat_gateway_id),
                         ("SnatTableId", args.snat_table_id),
                         ("ForwardTableId", args.forward_table_id)):
        if value:
            rows.append(f"{label}={value} (declared by the customer; not "
                        "verifiable through the verified read-only action "
                        "set of this build)")
    return rows


def _run_selftest() -> int:
    """Offline boundary locks for the command gate, direction routing and status.

    ``evaluate_guest_command`` is a fail-closed read-only gate (a customer-
    proposed guest command reaches Cloud Assistant), ``compute_status`` turns the
    per-check verdicts into the single STATUS line a support engineer reads, and
    ``classify_direction`` picks the egress/ingress report shape. A dropped check
    in any of them misleads the customer, so each is pinned here. Pure logic only
    - no cloud calls, no credentials.
    """
    rc = 0

    def expect(name, cond):
        nonlocal rc
        print("PASS" if cond else "FAIL", name)
        if not cond:
            rc = 1

    def status(ev, checks):
        return compute_status(ev, checks)[0]

    base_ev = {"identity_error": "", "instances_error": "", "eips_error": "",
               "status_error": "", "invocations_error": "",
               "instances": [{"i": 1}], "eips": []}
    expect("st_ok", status(base_ev, []) == "OK")
    expect("st_manual_degraded", status(base_ev, [{"title": "t", "verdict": MANUAL}]) == "DEGRADED")
    expect("st_guest_degraded", status(base_ev, [{"title": "t", "verdict": GUEST}]) == "DEGRADED")
    # An ATTENTION finding alone does not make an evidence gap: status stays OK,
    # the problem is carried by the per-check verdict + next_action head.
    expect("st_attention_still_ok", status(base_ev, [{"title": "t", "verdict": ATTENTION}]) == "OK")
    expect("st_eips_error_degraded",
           status(dict(base_ev, eips_error="boom"), []) == "DEGRADED")
    expect("st_empty_hardfail",
           status(dict(base_ev, instances=[], eips=[], instances_error="boom"), []) == "FAIL")
    expect("st_zero_resources_no_error_ok",
           status(dict(base_ev, instances=[], eips=[]), []) == "OK")

    # classify_direction: explicit wins, else keyword scoring, else egress default.
    expect("dir_explicit_wins", classify_direction("whatever looks like dnat", "egress")[0] == "egress")
    expect("dir_empty_default_egress", classify_direction("", "auto")[0] == "egress")
    expect("dir_dnat_ingress", classify_direction("the dnat port mapping does not work", "auto")[0] == "ingress")
    expect("dir_snat_egress", classify_direction("snat to the nat gateway fails", "auto")[0] == "egress")

    # evaluate_guest_command: whitelist-only, side-effects refused.
    one_wl = next(iter(sorted(WHITELISTED_COMMANDS)))
    expect("cmd_whitelist_accept", evaluate_guest_command(one_wl)[0] is True)
    expect("cmd_rm_refuse", evaluate_guest_command("rm -rf /")[0] is False)
    expect("cmd_redirect_refuse", evaluate_guest_command(one_wl + " > /tmp/out")[0] is False)
    expect("cmd_empty_refuse", evaluate_guest_command("")[0] is False)
    # "ss -tnlp" has no side-effect token, so it is refused specifically by the
    # whitelist check (not the side-effect guard) -- this is what pins that branch.
    expect("cmd_unknown_refuse", evaluate_guest_command("ss -tnlp")[0] is False)
    # Universal invariant: the side-effect guard must never reject a legitimate
    # whitelist entry. Load-bearing: if a whitelist command ever grows a
    # side-effect substring, this catches it (the per-command cases above do not).
    expect("cmd_all_whitelist_accepted",
           all(evaluate_guest_command(c)[0] for c in WHITELISTED_COMMANDS))
    expect("norm_collapse", _normalize_command("  DF   -H ") == "df -h")

    # EIP binding classification.
    eip = {"associated_instance_id": "ngw-1", "bound_instance_id": "i-1",
           "associated_instance_type": "NatGateway"}
    expect("bound_prefers_associated", bound_to(eip) == "ngw-1")
    expect("is_nat_true", is_nat_eip(eip) is True)
    expect("is_nat_false", is_nat_eip(dict(eip, associated_instance_type="EcsInstance")) is False)
    expect("bound_fallback", bound_to({"associated_instance_id": "", "bound_instance_id": "i-2"}) == "i-2")

    print("SELFTEST:", "PASS" if rc == 0 else "FAIL")
    return rc


def main(argv: Optional[list] = None) -> int:
    global TIMEOUT
    argv = sys.argv[1:] if argv is None else argv
    if "--selftest" in argv:
        return _run_selftest()
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.check_command is not None:
        return run_command_check(args.check_command)

    if not args.region:
        print("[ERROR] --region is required: every verified read-only API of "
              "this tier takes RegionId, and results are per region. Tell me "
              "the region (for example cn-hangzhou) and re-run.",
              file=sys.stderr)
        print("STATUS: FAIL")
        print("NEXT_ACTION: ask the customer for the RegionId, then re-run "
              "with --region <RegionId>")
        return 2

    _cli.check_cli_available()
    TIMEOUT = args.timeout

    instance_ids = list(args.instance_id or [])
    if len(instance_ids) > MAX_INSTANCE_ARGS:
        warn(f"only the first {MAX_INSTANCE_ARGS} instance ids are used")
        instance_ids = instance_ids[:MAX_INSTANCE_ARGS]

    direction, matched = classify_direction(args.symptom, args.direction)
    handoff = detect_handoff(args.symptom)

    ev = collect(args.region, args.profile, instance_ids, args.eip_address)
    target = pick_target(ev, instance_ids)
    checks = build_checks(direction, ev, target)
    for row in declared_scope(args):
        checks.append(check("declared-scope", INFO, row,
                            "read the matching entry on the NAT gateway page"))
    guidance = build_guidance(direction)
    guest = build_guest_commands(target["os_type"] if target else "")
    status, next_action, missing = compute_status(ev, checks)

    if args.json:
        render_json(ev, direction, matched, handoff, checks, guidance, guest,
                    status, next_action, missing)
    else:
        render_human(ev, direction, matched, handoff, checks, guidance, guest,
                     status, next_action, missing)
    return 0 if status != "FAIL" else 1


if __name__ == "__main__":
    sys.exit(main())
