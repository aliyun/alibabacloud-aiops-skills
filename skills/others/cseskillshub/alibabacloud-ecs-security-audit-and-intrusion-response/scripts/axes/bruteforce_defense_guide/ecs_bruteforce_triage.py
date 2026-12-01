#!/usr/bin/env python3
"""
ecs_bruteforce_triage.py -- SINGLE ENTRY POINT: read-only evidence triage for
Alibaba Cloud ECS brute-force attacks, account lockout and malicious-IP defense
================================================================================
SECURITY: This script is strictly READ-ONLY. It invokes ONLY the whitelisted
Describe*/Get* actions listed in _constants.API_WHITELIST (the whitelist is
enforced inside _cli.call, the single choke point) via the aliyun CLI default
credential chain. It never reads, prints or passes AK/SK explicitly, never
writes a credential cache, and never changes any cloud resource.

Every remediation this script produces is a NUMBERED MANUAL ACTION LIST that
the customer performs themselves in the ECS console or inside the guest OS
(create snapshot, run the unlock command, tighten security-group sources). The
script itself applies nothing -- see SKILL.md "User Confirmation" and the
ABSOLUTE PROHIBITION rules.

Output contract:
  - human-readable report (default), or --json for structured consumption;
  - the last two lines are ALWAYS:
        STATUS: OK|DEGRADED|FAIL
        NEXT_ACTION: <single directive sentence>
  - exit code 0 for OK/DEGRADED, 1 for FAIL (no usable conclusion).

Usage examples:
  python3 scripts/ecs_bruteforce_triage.py --region-id cn-hangzhou \
      --instance-id i-xxxxxxxxxxxxxx
  python3 scripts/ecs_bruteforce_triage.py --public-ip 203.0.113.10 \
      --suspect-ip 198.51.100.7 --error-text "<pasted console error text>"
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import re
import sys
from typing import Any, Optional

import _cli
from _constants import (
    CONSOLE_PATHS,
    DDOS_SIGNATURES,
    DEFAULT_REGION,
    HELP_DOCS,
    HIGH_RISK_PORTS,
    LOCKOUT_SIGNATURES,
    MANAGEMENT_PORTS,
    MAX_SG_DETAIL,
    PAGE_SIZE,
    SSH_HANDOFF_SIGNATURES,
    UNLOCK_COMMAND,
    UNLOCK_RISK_WARNING,
)

_INSTANCE_ID_RE = re.compile(r"^i-[a-z0-9]{6,40}$")
_REGION_RE = re.compile(r"^[a-z][a-z0-9-]{2,28}$")


# ---------------------------------------------------------------------------
# Input validation (strict; nothing is forwarded to the CLI unchecked)
# ---------------------------------------------------------------------------

def validate_instance_id(value: str) -> str:
    value = value.strip()
    if not _INSTANCE_ID_RE.match(value):
        raise ValueError(
            "invalid instance id '{}': expected the form i-<lowercase "
            "alphanumeric>, e.g. i-bp116m5pkhsle6xm5pl8".format(value))
    return value


def validate_region(value: str) -> str:
    value = value.strip()
    if not _REGION_RE.match(value):
        raise ValueError(
            "invalid region id '{}': expected the form cn-hangzhou".format(value))
    return value


def validate_ipv4(value: str) -> str:
    value = value.strip()
    try:
        ipaddress.IPv4Address(value)
    except ValueError:
        raise ValueError("invalid IPv4 address '{}'".format(value))
    return value


assert validate_instance_id("i-bp116m5pkhsle6xm5pl8") == "i-bp116m5pkhsle6xm5pl8"
_bad = False
try:
    validate_instance_id("i-; injection-attempt")
except ValueError:
    _bad = True
assert _bad, "injection-shaped instance id must be rejected"
_bad = False
try:
    validate_ipv4("999.1.1.1")
except ValueError:
    _bad = True
assert _bad, "out-of-range IPv4 must be rejected"
assert validate_ipv4("203.0.113.10") == "203.0.113.10"
assert validate_region("cn-hangzhou") == "cn-hangzhou"


# ---------------------------------------------------------------------------
# Pure analysis functions (ticket-grounded decision tree; no I/O)
# ---------------------------------------------------------------------------

def detect_signals(error_text: Optional[str]) -> dict:
    """Match customer-pasted error text against embedded signatures.

    Returns {'lockout': bool, 'ssh_handoff': bool, 'ddos_like': bool}.
    Empty/None text yields all-False (a valid finding, not an error).
    """
    out = {"lockout": False, "ssh_handoff": False, "ddos_like": False}
    if not error_text:
        return out
    low = error_text.lower()
    out["lockout"] = any(sig.lower() in low for sig in LOCKOUT_SIGNATURES)
    out["ssh_handoff"] = any(sig.lower() in low for sig in SSH_HANDOFF_SIGNATURES)
    out["ddos_like"] = any(sig.lower() in low for sig in DDOS_SIGNATURES)
    return out


assert detect_signals(None)["lockout"] is False
assert detect_signals(
    "The user account has been locked because of too many logon attempts")["lockout"] is True
assert detect_signals("unrelated disk error")["ssh_handoff"] is False
assert detect_signals(
    "Permission denied, please try again.")["ssh_handoff"] is True


def parse_port_range(port_range: str) -> Optional[tuple]:
    """'3389/3389' -> (3389, 3389); '-1/-1' -> None (ICMP/ALL pseudo-range)."""
    if not port_range or "/" not in port_range:
        return None
    head, _, tail = port_range.partition("/")
    try:
        start, end = int(head), int(tail)
    except ValueError:
        return None
    if start < 0 or end <= 0:
        return None
    return (start, end)


assert parse_port_range("3389/3389") == (3389, 3389)
assert parse_port_range("0/65535") == (0, 65535)
assert parse_port_range("-1/-1") is None
assert parse_port_range("bogus") is None


def rule_hits_port(rule: dict, port: int) -> bool:
    proto = str(rule.get("IpProtocol") or "").lower()
    if proto not in ("tcp", "udp", "all"):
        return False
    pr = parse_port_range(str(rule.get("PortRange") or ""))
    if pr is None:
        return proto == "all"  # -1/-1 with protocol all covers every port
    return pr[0] <= port <= pr[1]


assert rule_hits_port({"IpProtocol": "tcp", "PortRange": "0/65535"}, 3389)
assert not rule_hits_port({"IpProtocol": "tcp", "PortRange": "80/80"}, 3389)
assert rule_hits_port({"IpProtocol": "all", "PortRange": "-1/-1"}, 22)


def _rule_source_cidrs(rule: dict) -> list:
    sources = []
    for key in ("SourceCidrIp", "Ipv6SourceCidrIp"):
        value = str(rule.get(key) or "").strip()
        if value:
            sources.append(value)
    return sources


def _is_world_source(rule: dict) -> bool:
    return any(s.lower() in ("0.0.0.0/0", "::/0")
               for s in _rule_source_cidrs(rule))


def _is_ingress_accept(rule: dict) -> bool:
    direction = str(rule.get("Direction") or "").lower()
    policy = str(rule.get("Policy") or "").lower()
    if direction and direction != "ingress":
        return False
    return policy == "accept"


def extract_exposure(perms: list) -> list:
    """World-open management-port exposure list (one entry per port hit)."""
    findings = []
    for rule in perms:
        if not _is_ingress_accept(rule) or not _is_world_source(rule):
            continue
        for port_str, service in MANAGEMENT_PORTS.items():
            if not rule_hits_port(rule, int(port_str)):
                continue
            findings.append({
                "port": int(port_str),
                "service": service,
                "protocol": str(rule.get("IpProtocol") or ""),
                "port_range": str(rule.get("PortRange") or ""),
                "priority": str(rule.get("Priority") or ""),
                "risk": "HIGH" if port_str in HIGH_RISK_PORTS else "MEDIUM",
                "description": str(rule.get("Description") or ""),
            })
    return findings


_EX_SAMPLE = [
    {"Direction": "ingress", "Policy": "Accept", "IpProtocol": "tcp",
     "PortRange": "3389/3389", "SourceCidrIp": "0.0.0.0/0", "Priority": "1"},
    {"Direction": "ingress", "Policy": "Accept", "IpProtocol": "tcp",
     "PortRange": "443/443", "SourceCidrIp": "0.0.0.0/0", "Priority": "1"},
    {"Direction": "ingress", "Policy": "Accept", "IpProtocol": "tcp",
     "PortRange": "22/22", "SourceCidrIp": "192.0.2.0/24", "Priority": "1"},
    {"Direction": "ingress", "Policy": "Drop", "IpProtocol": "tcp",
     "PortRange": "3389/3389", "SourceCidrIp": "0.0.0.0/0", "Priority": "1"},
]
_exp = extract_exposure(_EX_SAMPLE)
assert [f["port"] for f in _exp] == [3389], _exp
assert _exp[0]["risk"] == "HIGH"


def narrowed_source_rules(perms: list, port: int) -> int:
    """Count ingress Accept rules limiting this port to a non-world source.

    >0 means the customer already maintains a whitelist for the port, so the
    world-open rule can be removed (not just narrowed) without self-lockout
    risk (ticket pattern 0003ERW1Z7).
    """
    n = 0
    for rule in perms:
        if not _is_ingress_accept(rule) or _is_world_source(rule):
            continue
        if rule_hits_port(rule, port):
            n += 1
    return n


assert narrowed_source_rules(_EX_SAMPLE, 22) == 1
assert narrowed_source_rules(_EX_SAMPLE, 3389) == 0


def _matches_source(rule: dict, addr) -> Optional[str]:
    """Return the rule's source CIDR that contains `addr`, else None."""
    for src in _rule_source_cidrs(rule):
        try:
            net = ipaddress.ip_network(src, strict=False)
        except ValueError:
            continue
        if addr.version == net.version and addr in net:
            return src
    return None


def suspect_verdicts(suspect_ips: list, perms: list) -> list:
    """For each reported attacker IP: is it still covered by an Accept rule,
    and is a dedicated deny already present? Rule-level facts, no guessing."""
    verdicts = []
    for ip_str in suspect_ips:
        addr = ipaddress.IPv4Address(ip_str)
        accepts = []
        denies = []
        for rule in perms:
            src = _matches_source(rule, addr)
            if src is None:
                continue
            entry = {"source": src,
                     "protocol": str(rule.get("IpProtocol") or ""),
                     "port_range": str(rule.get("PortRange") or ""),
                     "priority": str(rule.get("Priority") or "")}
            policy = str(rule.get("Policy") or "").lower()
            if policy == "accept":
                accepts.append(entry)
            elif policy == "drop":
                denies.append(entry)
        verdicts.append({
            "ip": ip_str,
            "covered_by_accept": bool(accepts),
            "covered_by_deny": bool(denies),
            "matching_accept_rules": accepts,
            "matching_deny_rules": denies,
            "auto_blacklist_supported": False,
        })
    return verdicts


_V = suspect_verdicts(["198.51.100.7"], [
    {"Direction": "ingress", "Policy": "Accept", "IpProtocol": "tcp",
     "PortRange": "22/22", "SourceCidrIp": "0.0.0.0/0", "Priority": "2"},
    {"Direction": "ingress", "Policy": "Drop", "IpProtocol": "tcp",
     "PortRange": "22/22", "SourceCidrIp": "198.51.100.7/32", "Priority": "1"},
    {"Direction": "ingress", "Policy": "Accept", "IpProtocol": "tcp",
     "PortRange": "22/22", "SourceCidrIp": "192.0.2.9/32", "Priority": "1"},
])
assert len(_V) == 1
assert _V[0]["covered_by_accept"] is True
assert _V[0]["covered_by_deny"] is True


# ---------------------------------------------------------------------------
# Evidence collection (read-only API steps with graceful degradation)
# ---------------------------------------------------------------------------

def _dig(body: dict, *keys) -> Any:
    node: Any = body
    for key in keys:
        if not isinstance(node, dict):
            return None
        node = node.get(key)
    return node


def _note(errors: list, step: str, err: Exception) -> None:
    code = getattr(err, "code", "") or ""
    lowered = str(code).lower()
    # Permission-denied markers per platform convention: NoPermission /
    # ImplicitDeny / AccessDenied (no other denial literal is emitted).
    category = "permission" if ("nopermission" in lowered
                                or "implicitdeny" in lowered
                                or "accessdenied" in lowered) else "api"
    msg = _cli._clean_stderr(str(err))[:400]
    print("[WARN] {}: {}".format(step, msg), file=sys.stderr)
    errors.append({"step": step, "code": str(code),
                   "category": category, "message": msg})


def collect_evidence(region: str, instance_id: Optional[str],
                     public_ip: Optional[str], suspect_ips: list,
                     profile: Optional[str]) -> dict:
    """Run the read-only evidence chain and return the evidence dict.
    Critical failures are flagged via ev['critical_failure'] (report + exit
    code 1), never via an unhandled exception."""
    errors = []  # type: list
    ev = {
        "region": region, "uid": "", "instance": None, "health": None,
        "cloud_assistant": None, "security_groups": [], "eips": [],
        "invocations": [], "suspects": [], "errors": errors,
    }

    # Step 1: identity (non-critical, traceability label).
    ev["uid"] = _cli.resolve_account_id(region=region, profile=profile)
    if not ev["uid"]:
        errors.append({"step": "sts:GetCallerIdentity", "code": "",
                       "category": "credential",
                       "message": "caller identity unavailable; UID label "
                                  "shown as N/A"})
        print("[WARN] sts:GetCallerIdentity unavailable (credential chain); "
              "UID shown as N/A", file=sys.stderr)

    # Step 2: locate the instance (CRITICAL).
    params = {"RegionId": region, "PageSize": PAGE_SIZE}  # type: dict
    if instance_id:
        params["InstanceIds"] = json.dumps([instance_id])
    if public_ip:
        params["PublicIpAddresses"] = public_ip
    try:
        body = _cli.call("ecs", "DescribeInstances", params,
                         region=region, profile=profile)
        instances = _dig(body, "Instances", "Instance") or []
    except _cli.CliError as e:
        _note(errors, "ecs:DescribeInstances", e)
        ev["critical_failure"] = "ecs:DescribeInstances"
        return ev
    if not instances:
        ev["critical_failure"] = "instance-not-found"
        return ev
    if len(instances) > 1:
        print("[WARN] DescribeInstances matched {} instances; analyzing the "
              "first only (scope never expands automatically)".format(
                  len(instances)), file=sys.stderr)
    inst = instances[0]
    ev["instance"] = {
        "instance_id": str(inst.get("InstanceId") or "N/A"),
        "name": str(inst.get("InstanceName") or "N/A"),
        "status": str(inst.get("Status") or "N/A"),
        "os_type": str(inst.get("OSType") or "N/A"),
        "os_name": str(inst.get("OSName") or "N/A"),
        "public_ips": list(_dig(inst, "PublicIpAddress", "IpAddress") or []),
        "private_ips": list(
            _dig(inst, "VpcAttributes", "PrivateIpAddress", "IpAddress")
            or _dig(inst, "InnerIpAddress", "IpAddress") or []),
        "eip": str(_dig(inst, "EipAddress", "IpAddress") or ""),
        "security_group_ids": list(
            _dig(inst, "SecurityGroupIds", "SecurityGroupId") or []),
        "network_type": str(inst.get("InstanceNetworkType") or "N/A"),
        "instance_charge_type": str(inst.get("InstanceChargeType") or "N/A"),
    }
    iid = ev["instance"]["instance_id"]

    # Step 3: instance + OS health (triage vs. non-brute-force causes).
    try:
        body = _cli.call("ecs", "DescribeInstancesFullStatus",
                         {"RegionId": region, "InstanceId": [iid]},
                         region=region, profile=profile)
        rows = _dig(body, "InstanceFullStatusSet",
                    "InstanceFullStatusType") or []
        if rows:
            row = rows[0]
            ev["health"] = {
                "instance_status": str(_dig(row, "Status", "Name") or "N/A"),
                "health_status": str(_dig(row, "HealthStatus", "Name") or "N/A"),
                "system_events": len(
                    _dig(row, "ScheduledSystemEventSet",
                         "ScheduledSystemEventType") or []),
            }
    except _cli.CliError as e:
        _note(errors, "ecs:DescribeInstancesFullStatus", e)

    # Step 4: Cloud Assistant agent readiness (console unlock path available?).
    try:
        body = _cli.call("ecs", "DescribeCloudAssistantStatus",
                         {"RegionId": region, "InstanceId": [iid]},
                         region=region, profile=profile)
        rows = _dig(body, "InstanceCloudAssistantStatusSet",
                    "InstanceCloudAssistantStatus") or []
        if rows:
            row = rows[0]
            ev["cloud_assistant"] = {
                "agent_present": str(row.get("CloudAssistantStatus") or ""
                                     ).strip().lower() == "true",
                "version": str(row.get("CloudAssistantVersion") or "N/A"),
                "last_invoked": str(row.get("LastInvokedTime") or "N/A"),
            }
    except _cli.CliError as e:
        _note(errors, "ecs:DescribeCloudAssistantStatus", e)

    # Step 5: security group inventory (names/types) for the bound groups.
    sg_meta = {}  # type: dict
    sg_ids = ev["instance"]["security_group_ids"]
    if sg_ids:
        try:
            body = _cli.call("ecs", "DescribeSecurityGroups",
                             {"RegionId": region,
                              "SecurityGroupIds": json.dumps(
                                  sg_ids[:MAX_SG_DETAIL])},
                             region=region, profile=profile)
            for sg in _dig(body, "SecurityGroups", "SecurityGroup") or []:
                sg_meta[str(sg.get("SecurityGroupId"))] = {
                    "name": str(sg.get("SecurityGroupName") or ""),
                    "type": str(sg.get("SecurityGroupType") or ""),
                }
        except _cli.CliError as e:
            _note(errors, "ecs:DescribeSecurityGroups", e)

    # Step 6: per-group rule readout (core exposure determination).
    if len(sg_ids) > MAX_SG_DETAIL:
        print("[WARN] {} security groups bound; only the first {} are "
              "inspected (guardrail)".format(len(sg_ids),
                                             MAX_SG_DETAIL), file=sys.stderr)
        errors.append({"step": "scope-guardrail", "code": "",
                       "category": "degraded",
                       "message": "{} security groups bound; first {} "
                                  "inspected".format(len(sg_ids),
                                                     MAX_SG_DETAIL)})
    for sid in sg_ids[:MAX_SG_DETAIL]:
        entry = {"id": sid,
                 "name": sg_meta.get(sid, {}).get("name", "N/A"),
                 "type": sg_meta.get(sid, {}).get("type", "N/A"),
                 "perms": [], "exposure": [], "note": ""}
        try:
            body = _cli.call("ecs", "DescribeSecurityGroupAttribute",
                             {"RegionId": region, "SecurityGroupId": sid},
                             region=region, profile=profile)
            perms = _dig(body, "Permissions", "Permission") or []
            entry["perms"] = perms
            entry["exposure"] = extract_exposure(perms)
            if entry["type"] == "enterprise":
                entry["note"] = ("enterprise security group: outbound is "
                                 "denied by default; ingress rules analyzed "
                                 "normally")
        except _cli.CliError as e:
            _note(errors, "ecs:DescribeSecurityGroupAttribute({})".format(sid), e)
        ev["security_groups"].append(entry)

    # Step 7: reported attacker IPs vs. current rule set (fact-check only).
    all_perms = []  # type: list
    for entry in ev["security_groups"]:
        all_perms.extend(entry.get("perms") or [])
    ev["suspects"] = suspect_verdicts(suspect_ips, all_perms)

    # Step 8: EIP facts (public-IP-swap stop-loss path, ticket 000AWRDMHJ).
    try:
        body = _cli.call("vpc", "DescribeEipAddresses",
                         {"RegionId": region, "AssociatedInstanceId": iid},
                         region=region, profile=profile)
        for eip in _dig(body, "EipAddresses", "EipAddress") or []:
            ev["eips"].append({
                "allocation_id": str(eip.get("AllocationId") or "N/A"),
                "ip_address": str(eip.get("IpAddress") or "N/A"),
                "status": str(eip.get("Status") or "N/A"),
                "bandwidth_mbps": str(eip.get("Bandwidth") or "N/A"),
            })
    except _cli.CliError as e:
        _note(errors, "vpc:DescribeEipAddresses", e)

    # Step 9: recent Cloud Assistant command history (was an unlock already
    # run? read-only listing of execution RECORDS, never a new execution).
    try:
        body = _cli.call("ecs", "DescribeInvocations",
                         {"RegionId": region, "InstanceId": iid,
                          "PageSize": PAGE_SIZE},
                         region=region, profile=profile)
        for inv in (_dig(body, "Invocations", "Invocation") or [])[:5]:
            ev["invocations"].append({
                "command_name": str(inv.get("CommandName") or "(unnamed)"),
                "command_type": str(inv.get("CommandType") or "N/A"),
                "invoke_status": str(inv.get("InvokeStatus") or "N/A"),
                "creation_time": str(inv.get("CreationTime") or "N/A"),
            })
    except _cli.CliError as e:
        _note(errors, "ecs:DescribeInvocations", e)

    return ev


# ---------------------------------------------------------------------------
# Manual action list builder (decision tree; guidance only, never executed)
# ---------------------------------------------------------------------------

def build_manual_actions(ev: dict, signals: dict, suspect_ips: list) -> list:
    actions = []
    inst = ev.get("instance") or {}
    os_type = str(inst.get("os_type") or "").lower()
    health = ev.get("health") or {}
    agent = ev.get("cloud_assistant") or {}
    exposure = []
    for entry in ev.get("security_groups") or []:
        for f in entry.get("exposure") or []:
            merged = dict(f)
            merged["sg"] = entry["id"]
            merged["sg_name"] = entry["name"]
            exposure.append(merged)

    # E-scenario short-circuit: platform/OS health problem outranks lockout.
    inst_status = str(health.get("instance_status") or "")
    health_status = str(health.get("health_status") or "")
    if inst_status and inst_status.lower() != "running":
        actions.append(
            "FIRST triage the instance state: cloud status is '{}' (health: "
            "'{}'). A stopped or non-running instance is an instance-state "
            "problem, not a lockout: follow the handoff matrix "
            "(scripts/bruteforce_knowledge.py --topic handoff-matrix) before "
            "any lockout step.".format(inst_status, health_status))
    elif health_status and health_status.lower() not in ("ok", "normal"):
        actions.append(
            "FIRST triage OS health: HealthStatus='{}' points at an "
            "OS/system-event problem, not a lockout: follow the handoff "
            "matrix before any lockout step.".format(health_status))

    # Core lockout path (scenario A).
    if signals["lockout"]:
        actions.append(
            "SNAPSHOT FIRST (mandatory before any unlock or policy change): "
            "create a manual snapshot of the system disk in the ECS console "
            "and wait until it starts progressing; guide: {} ; billing note: "
            "{}".format(HELP_DOCS["create_snapshot"]["url"],
                        HELP_DOCS["snapshot_billing"]["url"]))
        actions.append(
            "UNLOCK (manual, customer-executed): in the Cloud Assistant "
            "console ({}) send a command to this instance with content: {} . "
            "If the Cloud Assistant agent is unavailable (see readiness "
            "section), connect via VNC ({}) > right-click Start > Run > cmd "
            "and run the same command.".format(
                CONSOLE_PATHS["cloud_assistant"], UNLOCK_COMMAND,
                CONSOLE_PATHS["vnc"]))
        actions.append("RISK PAIRING (never skip): {}".format(UNLOCK_RISK_WARNING))
        actions.append(
            "VERIFY: retry the remote desktop from your own client network; "
            "if it still fails, the lockout duration may simply not have "
            "elapsed yet -- wait and retest before any further change.")

    # Exposure -> source-tightening checklist (A/B/C root fix).
    for f in sorted(exposure, key=lambda x: (x["risk"] != "HIGH", x["port"])):
        narrowed = 0
        for entry in ev.get("security_groups") or []:
            if entry["id"] == f["sg"]:
                narrowed = narrowed_source_rules(entry.get("perms") or [],
                                                 f["port"])
        if narrowed:
            tail = ("a narrower allow rule already exists for this port, so "
                    "the world-open rule can be REMOVED after the narrowed "
                    "one is confirmed working")
        else:
            tail = ("no narrower allow rule exists yet: ADD the "
                    "<your-current-public-ip>/32 rule FIRST, confirm access, "
                    "THEN tighten -- never lock yourself out (ticket pattern "
                    "0003ERW1Z7)")
        actions.append(
            "[RULE CHANGE - MANUAL] Security group {} ({}), inbound {} port "
            "{} source 0.0.0.0/0 policy Accept priority {} exposes {}: {}. "
            "Console path: {} ; guide: {}".format(
                f["sg"], f["sg_name"], str(f["protocol"]).upper(),
                f["port_range"], f["priority"], f["service"], tail,
                CONSOLE_PATHS["security_group"], HELP_DOCS["sg_guide"]["url"]))

    # Suspect-IP blocking (scenario B).
    if suspect_ips:
        actions.append(
            "[BLACKLIST - MANUAL] Security groups have NO automatic "
            "attacker-IP blacklisting. Per confirmed attacker IP, add an "
            "inbound Drop rule (<attacker-ip>/32, attacked port, highest "
            "priority) at {}; or block inside the guest firewall "
            "(iptables/firewalld on Linux, Windows Firewall). For automated "
            "blocking evaluate Cloud Firewall: {}".format(
                CONSOLE_PATHS["security_group"],
                HELP_DOCS["cloud_firewall"]["url"]))

    # Linux SSH hardening (scenario C, five-step wording).
    has_ssh_exposure = any(f["port"] == 22 for f in exposure)
    if os_type == "linux" and has_ssh_exposure:
        actions.append(
            "SSH HARDENING (manual, five steps): 1) ban confirmed attacker "
            "sources; 2) restrict port 22 inbound source to trusted IPs; "
            "3) move to key-pair authentication and disable password login; "
            "4) after a snapshot, review Security Center login alerts in its "
            "console; 5) configure an automatic snapshot policy. OS "
            "hardening guide: {}".format(HELP_DOCS["os_hardening"]["url"]))

    # Windows RDP extras (A/C).
    if os_type == "windows" and any(f["port"] == 3389 for f in exposure):
        actions.append(
            "RDP HARDENING (manual): keep 3389 restricted to your client "
            "IPs; optionally move Remote Desktop to a non-default port as a "
            "stop-loss (reduces scan noise only -- source restriction is the "
            "root fix); change the password now that the account was "
            "targeted.")

    # EIP stop-loss (B, ticket 000AWRDMHJ).
    if ev.get("eips") and (signals["lockout"] or exposure):
        eip0 = ev["eips"][0]
        actions.append(
            "STOP-LOSS OPTION: this instance is bound to EIP {} ({}, status "
            "{}, {} Mbps). When client IPs are dynamic and a whitelist is "
            "impractical, swapping to a different public IP/EIP cuts off "
            "in-flight attackers (manual console operation). Restricting the "
            "inbound source remains the durable fix.".format(
                eip0["ip_address"], eip0["allocation_id"],
                eip0["status"], eip0["bandwidth_mbps"]))

    # Tracing honesty (scenario D).
    if signals["lockout"] or suspect_ips:
        actions.append(
            "TRACING (honest limits): the Alibaba Cloud console does NOT "
            "provide a failed-login source-IP query. To locate attackers "
            "yourself: Windows Event Viewer > Windows Logs > Security, "
            "filter Event ID 4625; Linux: read-only inspection of auth logs "
            "(grep -i 'failed password' on /var/log/secure or "
            "/var/log/auth.log; lastb); or the Security Center login-audit "
            "pages in its console. Fixed wording: "
            "scripts/bruteforce_knowledge.py --topic trace-failed-logins")

    # Handoff triggers (scenario E).
    if signals["ssh_handoff"]:
        actions.append(
            "NOT BRUTE FORCE (handoff): 'permission denied' with "
            "correct-looking credentials usually means the guest sshd "
            "config forbids the login method. Follow {} (identify + handoff "
            "only; no lockout claims).".format(
                HELP_DOCS["ssh_permission_denied"]["url"]))
    if signals["ddos_like"]:
        actions.append(
            "NOT POINT-TO-POINT BRUTE FORCE (handoff): mass high-frequency "
            "IP access taking the site down is a DDoS/CC pattern; evaluate "
            "Cloud Firewall / WAF / Anti-DDoS: {}. This skill never bans IP "
            "ranges one by one.".format(HELP_DOCS["cloud_firewall"]["url"]))

    # Credential dependency note.
    if agent and agent.get("agent_present") is False:
        actions.append(
            "CLOUD ASSISTANT NOT READY: the console run-command unlock path "
            "needs the agent; use the VNC manual path instead. Console "
            "ONLINE password reset also depends on the agent; offline reset "
            "requires an instance reboot (business interruption + "
            "unsaved-data risk; snapshot first): {}".format(
                HELP_DOCS["reset_password"]["url"]))

    if not actions:
        actions.append(
            "No lockout signal and no world-open management port found. Keep "
            "the current posture; if login still fails, re-run the triage "
            "questions (instance state? credentials? network path?) -- see "
            "scripts/bruteforce_knowledge.py --topic handoff-matrix.")
    return actions


# ---------------------------------------------------------------------------
# Status contract
# ---------------------------------------------------------------------------

def derive_status(ev: dict) -> str:
    if ev.get("critical_failure"):
        return "FAIL"
    if ev.get("errors"):
        return "DEGRADED"
    return "OK"


def derive_next_action(ev: dict, signals: dict) -> str:
    if ev.get("critical_failure") == "instance-not-found":
        return ("ask the user to confirm the instance id, its region and the "
                "account the credential belongs to, then re-run the entry "
                "script; do not conclude anything from this empty result")
    if ev.get("critical_failure"):
        return ("report the failed API step and its error code verbatim, "
                "check credentials and RAM grants in "
                "references/ram-policies.md, then re-run")
    if signals["lockout"]:
        return ("relay the numbered manual action list, pairing every unlock "
                "step with source tightening, and cite "
                "scripts/bruteforce_knowledge.py --topic "
                "unlock-windows-account for the full verified wording")
    return ("relay the exposure findings and the numbered manual action "
            "list; offer knowledge topics via "
            "scripts/bruteforce_knowledge.py --topic <key>")


assert derive_status({"critical_failure": "x", "errors": []}) == "FAIL"
assert derive_status({"errors": [1]}) == "DEGRADED"
assert derive_status({"errors": []}) == "OK"


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def _uid_label(ev: dict) -> str:
    uid = str(ev.get("uid") or "")
    return uid if uid else "N/A (identity query failed)"


def render_human(ev: dict, signals: dict, actions: list, region: str,
                 region_auto_filled: bool) -> None:
    print("=" * 78)
    print(" ECS BRUTE-FORCE DEFENSE GUIDE - READ-ONLY EVIDENCE REPORT")
    print(" (no cloud resource and no guest setting was changed by this run)")
    print("=" * 78)
    print("Account UID           : {}".format(_uid_label(ev)))
    region_line = "Region                : {}".format(region)
    if region_auto_filled:
        region_line += ("  (AUTO-FILLED default: none given; declare this to "
                        "the user)")
    print(region_line)

    inst = ev.get("instance")
    if not inst:
        print("\nInstance lookup       : FAILED ({})".format(
            ev.get("critical_failure") or "unknown"))
        if ev.get("errors"):
            print("Errors recorded:")
            for err in ev["errors"]:
                print("  - {}: {}: {}".format(err["step"], err["code"] or "-",
                                              err["message"][:160]))
        return

    print("")
    print("--- Instance " + "-" * 64)
    print("InstanceId            : {}".format(inst["instance_id"]))
    print("Name / OS             : {} / {} ({})".format(
        inst["name"], inst["os_type"], inst["os_name"]))
    print("Cloud status          : {}  |  network: {}  |  billing: {}".format(
        inst["status"], inst["network_type"], inst["instance_charge_type"]))
    pub = ", ".join(inst["public_ips"]) or inst["eip"] or "N/A"
    print("Public IP / private   : {}  /  {}".format(
        pub, ", ".join(inst["private_ips"]) or "N/A"))
    print("Security groups       : {}".format(
        ", ".join(inst["security_group_ids"]) or "N/A"))

    print("")
    print("--- Triage signals " + "-" * 59)
    print("Lockout error signal  : {}".format(
        "YES - account-lockout wording matched" if signals["lockout"]
        else "no"))
    print("SSH-config handoff    : {}".format(
        "yes - permission denied wording (not brute force)"
        if signals["ssh_handoff"] else "no"))
    print("DDoS/CC tendency      : {}".format(
        "yes - mass high-frequency wording (hand off to the DDoS/WAF path)"
        if signals["ddos_like"] else "no"))
    h = ev.get("health")
    if h:
        print("Instance/OS health    : {} / {} ({} scheduled system event(s))"
              .format(h["instance_status"], h["health_status"],
                      h["system_events"]))
    else:
        print("Instance/OS health    : N/A (query failed; see Errors)")
    ca = ev.get("cloud_assistant")
    if ca:
        if ca["agent_present"]:
            agent_line = "READY  version={}  last invoked={}".format(
                ca["version"], ca["last_invoked"])
        else:
            agent_line = ("NOT READY (use the VNC manual path)  version={}  "
                          "last invoked={}".format(ca["version"],
                                                   ca["last_invoked"]))
        print("Cloud Assistant agent : {}".format(agent_line))
    else:
        print("Cloud Assistant agent : N/A (query failed; see Errors)")

    print("")
    print("--- Security group exposure (read-only rule readout) " + "-" * 23)
    any_exposure = False
    for entry in ev.get("security_groups") or []:
        head = "SG {}".format(entry["id"])
        if entry.get("name") and entry["name"] != "N/A":
            head += " ({})".format(entry["name"])
        if entry.get("type") and entry["type"] != "N/A":
            head += " [{}]".format(entry["type"])
        print(head)
        if entry.get("note"):
            print("    note: {}".format(entry["note"]))
        if not entry.get("exposure"):
            print("    no world-open management-port Accept rule found")
            continue
        any_exposure = True
        for f in entry["exposure"]:
            print("    [{}] port {} ({}): inbound {} {} source 0.0.0.0/0 "
                  "Accept priority {}".format(
                      f["risk"], f["port"], f["service"],
                      str(f["protocol"]).upper(), f["port_range"],
                      f["priority"]))
    if not any_exposure:
        print("(no HIGH/MEDIUM world-open management-port exposure across "
              "inspected groups)")

    if ev.get("suspects"):
        print("")
        print("--- Reported attacker IPs (fact-check) " + "-" * 39)
        for v in ev["suspects"]:
            if v["covered_by_accept"]:
                reach = ("still covered by an Accept rule (blocking works "
                         "only after a Drop rule or whitelist change)")
            else:
                reach = "not matched by any Accept ingress rule"
            deny = ("; a dedicated Drop rule already exists"
                    if v["covered_by_deny"] else "; no dedicated Drop rule yet")
            print("  {}: {}{}. NOTE: security groups have no automatic "
                  "blacklisting.".format(v["ip"], reach, deny))

    if ev.get("eips"):
        print("")
        print("--- EIP facts (stop-loss public-IP swap path) " + "-" * 38)
        for eip in ev["eips"]:
            print("  {} ({}) status {}, {} Mbps".format(
                eip["ip_address"], eip["allocation_id"], eip["status"],
                eip["bandwidth_mbps"]))

    if ev.get("invocations"):
        print("")
        print("--- Recent Cloud Assistant command history (records only) " + "-" * 17)
        for inv in ev["invocations"]:
            print("  {}  {} [{}]  {}".format(
                inv["creation_time"], inv["command_name"],
                inv["command_type"], inv["invoke_status"]))

    if ev.get("errors"):
        print("")
        print("--- Graceful Degradation Log " + "-" * 50)
        for err in ev["errors"]:
            print("  - {}: {} [{}]: {}".format(
                err["step"], err["code"] or "-", err["category"],
                err["message"][:200]))

    print("")
    print("--- Manual action list (customer-executed; this skill changes "
          "nothing) " + "-" * 17)
    for i, action in enumerate(actions, 1):
        print("{}. {}".format(i, action))


def render_json(ev: dict, signals: dict, actions: list, region: str,
                region_auto_filled: bool) -> None:
    out = {
        "uid": ev.get("uid") or "N/A",
        "region": region,
        "auto_filled": {"region": region_auto_filled},
        "instance": ev.get("instance"),
        "signals": signals,
        "health": ev.get("health"),
        "cloud_assistant": ev.get("cloud_assistant"),
        "security_groups": [
            {k: v for k, v in entry.items() if k != "perms"}
            for entry in ev.get("security_groups") or []
        ],
        "suspects": ev.get("suspects"),
        "eips": ev.get("eips"),
        "invocations": ev.get("invocations"),
        "errors": ev.get("errors"),
        "manual_actions": actions,
        "read_only_note": ("This report is evidence + manual guidance only; "
                           "no cloud resource or guest setting was changed."),
        "status": derive_status(ev),
        "next_action": derive_next_action(ev, signals),
    }
    print(json.dumps(out, indent=2, ensure_ascii=False))


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        prog="ecs_bruteforce_triage.py",
        description=(
            "Read-only brute-force defense triage for one ECS instance: "
            "lockout signal detection, security-group exposure readout, "
            "Cloud Assistant readiness, health triage, EIP facts and a "
            "numbered manual action list. Applies nothing."),
    )
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--instance-id", default=None,
                        help="ECS instance id, e.g. i-bp116m5pkhsle6xm5pl8")
    target.add_argument("--public-ip", default=None,
                        help="instance public IP (looked up via "
                             "DescribeInstances)")
    parser.add_argument("--region-id", default=None,
                        help="region id; omitted value is auto-filled with "
                             "{} and declared".format(DEFAULT_REGION))
    parser.add_argument("--error-text", default=None,
                        help="customer-pasted login/lockout error text for "
                             "signal matching")
    parser.add_argument("--suspect-ip", action="append", default=[],
                        metavar="IPv4",
                        help="reported attacker IPv4 (repeatable); "
                             "fact-checked against current rules")
    parser.add_argument("--json", action="store_true", help="JSON output")
    parser.add_argument("--profile", default=None,
                        help="optional aliyun CLI credential profile name")
    args = parser.parse_args()

    _cli.check_cli_available()

    region_auto_filled = args.region_id is None
    try:
        region = validate_region(args.region_id or DEFAULT_REGION)
        instance_id = (validate_instance_id(args.instance_id)
                       if args.instance_id else None)
        public_ip = validate_ipv4(args.public_ip) if args.public_ip else None
        suspect_ips = [validate_ipv4(v) for v in args.suspect_ip]
    except ValueError as e:
        print("[ERROR] invalid input: {}".format(e), file=sys.stderr)
        print("")
        print("STATUS: FAIL")
        print("NEXT_ACTION: collect the correct instance id / public IP / "
              "region from the user and re-run; never guess values")
        sys.exit(1)

    ev = collect_evidence(region, instance_id, public_ip, suspect_ips,
                          args.profile)
    signals = detect_signals(args.error_text)
    if signals["lockout"]:
        print("[INFO] account-lockout error signature matched in "
              "--error-text; unlock guidance path armed", file=sys.stderr)
    actions = build_manual_actions(ev, signals, suspect_ips)

    if args.json:
        render_json(ev, signals, actions, region, region_auto_filled)
    else:
        render_human(ev, signals, actions, region, region_auto_filled)

    status = derive_status(ev)
    print("")
    print("STATUS: {}".format(status))
    print("NEXT_ACTION: {}".format(derive_next_action(ev, signals)))
    sys.exit(0 if status in ("OK", "DEGRADED") else 1)


if __name__ == "__main__":
    main()
