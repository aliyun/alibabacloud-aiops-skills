#!/usr/bin/env python3
"""Single entry point for ECS VPN tunnel connectivity diagnosis.

The agent runs this script and nothing else. It performs three things:

1. Triages the reported symptom onto one sub-scenario, or hands it off.
2. Aggregates cloud-side facts with the allowed non-mutating queries and records
   which causes those facts exclude.
3. Emits a structured report: findings with sources, exclusions, named gaps, the
   in-guest checklist for a human to run, then ``NEXT_ACTION`` and ``STATUS``.

The script never changes cloud resources and never executes anything inside an
instance; in-guest steps are printed as guidance only. Every provider call goes
through ``_cli.call_cli`` so the session id, the User-Agent, the per-call timeout,
the retry policy and credential masking are applied uniformly.

Examples::

    python3 scripts/vpn_tunnel_diagnose.py --region-id eu-west-1 \\
        --instance-id i-example0000000000 --tunnel wireguard \\
        --fault-side intermittent --error-text "wg show has no latest handshake"

    python3 scripts/vpn_tunnel_diagnose.py --region-id cn-hongkong \\
        --public-ip 8.211.172.89 --tunnel frp --port 7000 --format json

Exit codes: 0 report produced, 2 report produced but required input missing,
3 the provider command line tool could not be started at all.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

from _cli import CliError, call_cli, mask_credentials, new_session_id, user_agent
from _constants import (
    CLI_TIMEOUT_SECONDS,
    CLIENT_SIDE_SIGNALS,
    CLOUD_SIDE_FACTORS,
    COMPLIANCE_SIGNALS,
    CONNECTIVITY_TERMS,
    DEGRADED_FALLBACK_SCRIPT,
    ECS_PRODUCT,
    EXTERNAL_FACTORS,
    GATE_SCRIPT,
    HANDOFF_ORDER,
    HANDOFF_SIGNALS,
    INTERMITTENT_SIGNALS,
    MAX_ATTEMPTS,
    MAX_INSTANCE_IDS,
    MINIMAL_POLICY_SNIPPETS,
    PROFILE_ALIASES,
    SELF_CAUSE_FACTORS,
    SERVER_SIDE_SIGNALS,
    SKILL_NAME,
    SNAPSHOT_GATE_SCRIPT,
    STATUS_BLOCKED,
    STATUS_DEGRADED,
    STATUS_OK,
    SUB_SCENARIOS,
    TUNNEL_PROFILES,
    TUNNEL_TERMS,
    VERIFIED_ACTIONS,
)
from sts_token import get_caller_identity

# --- hand-off wording --------------------------------------------------------

HANDOFF_ROUTES = {
    "swas_product_mismatch": (
        "Simple Application Server is a different product line: its firewall and "
        "network settings are not managed through the ECS consoles used here. Confirm "
        "the product first, then continue on the Simple Application Server path."
    ),
    "remote_connection": (
        "This is a remote-login problem, not a tunnel problem. Work the standard "
        "remote-connection checks for the instance operating system, and use an "
        "out-of-band console session so a locked-out login cannot block the work. "
        "Reference: https://help.aliyun.com/zh/ecs/solution-to-failure-in-remote-connection-to-windows-instance.md"
    ),
    "cross_border_quality": (
        "The symptom is public-internet path quality, not tunnel state. Hand over to "
        "the general network diagnosis skill for the path test, and discuss placement "
        "or acceleration options (BGP premium lines, global acceleration) as options "
        "only, without applying them."
    ),
    "log_export": (
        "ECS does not record or export per-connection logs for a self-hosted forward "
        "or tunnel service. Historic connections need in-guest or application logs; "
        "ongoing capture needs VPC flow logs or a firewall product. See "
        "https://help.aliyun.com/zh/ecs/user-guide/log-and-analyze-vpc-traffic.md"
    ),
    "commercial": (
        "Pricing, entitlements, certificates, region moves and refunds are commercial "
        "or product-line decisions and are outside a technical diagnosis. Route to the "
        "account contact."
    ),
}

CLIENT_SIDE_STEPS = (
    "Compare with the tunnel off and the tunnel on. If only one state fails, the "
    "change is in the client routing, not in the cloud-side service.",
    "Read the egress address actually presented to the service while the tunnel is "
    "active; a tunnel exit is usually not the address the customer expects.",
    "Compare that egress address with the source address the access rules admit. A "
    "rule for an expected address does not match an actual address that differs.",
    "Where a cloud security posture product screens the login path, use its "
    "allow-list entry rather than a network rule change, and state the entry being "
    "added before it is added.",
    "A browser-based console session that reaches the instance while the local client "
    "cannot is evidence that the service is serving and the fault is on the access "
    "path.",
    "Split-routing behaviour belongs to the client software installed locally. That "
    "software is not operated here; it is the customer's or the vendor's configuration.",
)

TRAFFIC_SHAPE_SIGNS = (
    "inbound request reaches the instance",
    "reply leaves the instance",
    "client receives nothing",
    "no response on the client",
    "packets visible in tcpdump but",
    "udp forwarded but",
)

# --- small helpers -----------------------------------------------------------


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _contains(text: str, term: str) -> bool:
    if re.fullmatch(r"[a-z0-9]{1,3}([-_][a-z0-9]{1,3})*", term):
        return re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", text) is not None
    return term in text


def _matched(text: str, terms: Sequence[str]) -> List[str]:
    return [term for term in terms if _contains(text, term)]


def _as_list(value: Any, key_hint: Optional[str] = None) -> List[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        if key_hint and key_hint in value:
            inner = value[key_hint]
            return inner if isinstance(inner, list) else [inner]
        if len(value) == 1:
            inner = next(iter(value.values()))
            if isinstance(inner, list):
                return inner
            if isinstance(inner, dict):
                return [inner]
        return [value]
    return [value]


def _dig(data: Any, *path: Any) -> Optional[Any]:
    current = data
    for key in path:
        if isinstance(current, dict):
            current = current.get(key)
        elif isinstance(current, list) and isinstance(key, int):
            current = current[key] if 0 <= key < len(current) else None
        else:
            return None
        if current is None:
            return None
    return current


def _short(value: Any, limit: int = 120) -> str:
    text = mask_credentials("" if value is None else str(value))
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "..."


# --- triage ------------------------------------------------------------------


def match_profile(text: str, explicit: Optional[str]) -> Tuple[str, List[str], str]:
    """Resolve the protocol profile: explicit value wins, else first alias hit."""
    if explicit:
        key = PROFILE_ALIASES.get(explicit.lower(), explicit.lower())
        if key in TUNNEL_PROFILES:
            return key, [explicit.lower()], "explicit"
    hits = [alias for alias in PROFILE_ALIASES if _contains(text, alias)]
    if hits:
        ranked = sorted(hits, key=lambda alias: (-len(alias), alias))
        return PROFILE_ALIASES[ranked[0]], ranked[:3], "inferred from the symptom text"
    return "unknown", [], "no protocol recognised"


def triage(text: str, fault_side: Optional[str], has_tunnel: bool, has_symptom: bool) -> Dict[str, Any]:
    signals = {
        "tunnel_terms": _matched(text, TUNNEL_TERMS),
        "connectivity_terms": _matched(text, CONNECTIVITY_TERMS),
        "client_side": _matched(text, CLIENT_SIDE_SIGNALS),
        "intermittent": _matched(text, INTERMITTENT_SIGNALS),
        "compliance": _matched(text, COMPLIANCE_SIGNALS),
        "server_side": _matched(text, SERVER_SIDE_SIGNALS),
    }
    handoff_hits = {
        bucket: _matched(text, HANDOFF_SIGNALS[bucket]) for bucket in HANDOFF_ORDER
    }
    result: Dict[str, Any] = {
        "scenario": None,
        "route": "diagnose",
        "handoff": None,
        "signals": signals,
        "handoff_hits": handoff_hits,
        "reason": "",
    }

    # Product, commercial and logging requests leave the axis regardless of wording.
    for bucket in ("swas_product_mismatch", "commercial", "log_export"):
        if handoff_hits[bucket]:
            result.update(
                scenario="S5",
                route="handoff",
                handoff=bucket,
                reason="Hand off: the request is not on this symptom axis "
                "(detected by {0}), even though tunnel wording is present.".format(bucket),
            )
            return result

    if not has_tunnel:
        result.update(
            scenario="S5" if any(handoff_hits.values()) else None,
            route="handoff" if any(handoff_hits.values()) else "clarify",
            handoff=next((b for b in HANDOFF_ORDER if handoff_hits[b]), None),
            reason="No tunnel element detected, so this skill cannot be claimed. "
            "A tunnel product, interface or virtual address must appear in the story.",
        )
        return result

    # A tunnel element is present: route on the shape of the failure.
    side = fault_side or ""
    if side == "client" or (not side and signals["client_side"] and not signals["intermittent"]):
        result.update(
            scenario="S3",
            reason="Tunnel element plus customer-side access breakage.",
        )
        return result
    if side == "consult" or (not side and signals["compliance"] and not has_symptom):
        result.update(scenario="S4", reason="Compliance or product-choice question.")
        return result
    if side == "intermittent" or (not side and signals["intermittent"]):
        result.update(
            scenario="S2",
            reason="Tunnel element plus established-then-lost or return-path loss.",
        )
        return result
    if side == "server" or signals["server_side"] or has_symptom:
        result.update(
            scenario="S1",
            reason="Tunnel element plus a connect or handshake failure on the endpoint.",
        )
        return result
    result.update(
        scenario="S1",
        reason="Tunnel element present, symptom shape unclear; defaulting to the "
        "endpoint-failure branch and asking one clarifying question.",
    )
    return result


def traffic_shape_hit(text: str) -> List[str]:
    return [sign for sign in TRAFFIC_SHAPE_SIGNS if sign in text]


# --- cloud-side aggregation --------------------------------------------------


class Querier:
    """Runs the allowed queries and records every degradation."""

    def __init__(
        self,
        session_id: str,
        region_id: str,
        attempts: int,
        timeout: int,
    ) -> None:
        self.session_id = session_id
        self.region_id = region_id
        self.attempts = attempts
        self.timeout = timeout
        self.gaps: List[Dict[str, str]] = []
        self.calls: List[str] = []

    def gap(self, action: str, code: str, message: str) -> None:
        self.gaps.append(
            {
                "action": action,
                "code": code,
                "message": _short(message, 200),
                "snippet": MINIMAL_POLICY_SNIPPETS.get(action, ""),
            }
        )

    def ecs(self, action: str, params: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        merged = {"RegionId": self.region_id}
        merged.update(params)
        try:
            body = call_cli(
                ECS_PRODUCT,
                action,
                merged,
                session_id=self.session_id,
                timeout=self.timeout,
                attempts=self.attempts,
            )
        except CliError as exc:
            self.gap(action, exc.code, mask_credentials(str(exc)))
            return None
        self.calls.append(action)
        return body if isinstance(body, dict) else {}


def describe_instances(querier: Querier, instance_ids: List[str], public_ip: Optional[str]) -> List[Dict[str, Any]]:
    action = "DescribeInstances"
    params: Dict[str, Any] = {"PageSize": 50}
    if instance_ids:
        params["InstanceIds"] = instance_ids[:MAX_INSTANCE_IDS]
    elif public_ip:
        params["PublicIpAddresses"] = [public_ip]
    body = querier.ecs(action, params)
    if body is None:
        return []
    return _as_list(_dig(body, "Instances", "Instance"), key_hint="Instance")


def describe_full_status(querier: Querier, instance_id: str) -> Optional[Dict[str, Any]]:
    action = "DescribeInstancesFullStatus"
    body = querier.ecs(action, {"InstanceId.1": instance_id, "PageSize": 20})
    if body is None:
        return None
    entries = _as_list(
        _dig(body, "InstanceFullStatusSet", "InstanceFullStatusType"),
        key_hint="InstanceFullStatusType",
    )
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        if str(entry.get("InstanceId") or "") in ("", instance_id):
            return entry
    return {}


def describe_agent_status(querier: Querier, instance_id: str) -> Optional[Dict[str, Any]]:
    action = "DescribeCloudAssistantStatus"
    body = querier.ecs(action, {"InstanceId.1": instance_id})
    if body is None:
        return None
    entries = _as_list(
        _dig(body, "InstanceCloudAssistantStatusSet", "InstanceCloudAssistantStatus"),
        key_hint="InstanceCloudAssistantStatus",
    )
    for entry in entries:
        if isinstance(entry, dict) and str(entry.get("InstanceId") or "") in ("", instance_id):
            return entry
    return {}


def collect(querier: Querier, instance_ids: List[str], public_ip: Optional[str]) -> Dict[str, Any]:
    """Run the aggregate pass for one or more instances."""
    raw_instances = describe_instances(querier, instance_ids, public_ip)
    targets: List[str] = []
    for raw in raw_instances:
        if isinstance(raw, dict) and raw.get("InstanceId"):
            targets.append(str(raw["InstanceId"]))
    if not targets:
        targets = instance_ids[:MAX_INSTANCE_IDS]

    per_instance: List[Dict[str, Any]] = []
    for instance_id in targets:
        raw = next(
            (item for item in raw_instances if isinstance(item, dict) and item.get("InstanceId") == instance_id),
            None,
        )
        status_entry = describe_full_status(querier, instance_id)
        agent_entry = describe_agent_status(querier, instance_id)
        per_instance.append(
            {
                "instance_id": instance_id,
                "instance": raw,
                "full_status": status_entry,
                "agent_status": agent_entry,
            }
        )
    return {
        "requested_ids": instance_ids[:MAX_INSTANCE_IDS],
        "requested_public_ip": public_ip,
        "matched_count": len(raw_instances),
        "instances": per_instance,
    }


# --- interpretation ----------------------------------------------------------


def instance_findings(entry: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    """Return (findings, exclusions) for one instance, each line source-tagged."""
    findings: List[str] = []
    exclusions: List[str] = []
    raw = entry.get("instance")
    instance_id = entry.get("instance_id") or "unknown"

    if not isinstance(raw, dict) or not raw:
        findings.append(
            "instance: no ECS record matched id={0} in the queried region (source: DescribeInstances; "
            "empty result, nothing inferred)".format(instance_id)
        )
        findings.append(
            "next: confirm the region and the owning account, or confirm whether the server is a "
            "Simple Application Server rather than ECS"
        )
        return findings, exclusions

    status = _short(_dig(raw, "Status")) or "unknown"
    findings.append("instance: state={0} (source: DescribeInstances)".format(status))
    if status.lower() == "running":
        exclusions.append("the instance is not stopped or in a transitional state")
    else:
        findings.append(
            "attention: instance state is {0}; a tunnel endpoint cannot be serving in this state".format(status)
        )

    name = _short(_dig(raw, "InstanceName"))
    if name:
        findings.append("instance: name={0} (source: DescribeInstances)".format(name))
    os_type = _short(_dig(raw, "OSType")) or _short(_dig(raw, "OSName"))
    if os_type:
        findings.append("os: {0} (source: DescribeInstances)".format(os_type))

    public_ips = [str(item) for item in _as_list(_dig(raw, "PublicIpAddress", "IpAddress"))]
    eip = _short(_dig(raw, "EipAddress", "IpAddress"))
    private_ips = [str(item) for item in _as_list(_dig(raw, "VpcAttributes", "PrivateIpAddress", "IpAddress"))]
    findings.append(
        "addresses: public={0} elastic={1} private={2} (source: DescribeInstances)".format(
            ",".join(public_ips) or "none", eip or "none", ",".join(private_ips) or "none"
        )
    )
    if not public_ips and not eip:
        findings.append(
            "attention: no public or elastic address on the instance, so remote tunnel peers cannot "
            "reach it directly through the internet"
        )

    bandwidth_out = _dig(raw, "InternetMaxBandwidthOut")
    if bandwidth_out is not None:
        findings.append(
            "bandwidth: public outbound allowance={0} (source: DescribeInstances)".format(
                _short(bandwidth_out)
            )
        )

    groups = [str(item) for item in _as_list(_dig(raw, "SecurityGroupIds", "SecurityGroupId"))]
    if groups:
        findings.append(
            "security groups bound: {0} (source: DescribeInstances; rule contents are not "
            "inspected by this release)".format(",".join(groups))
        )
    vpc = _short(_dig(raw, "VpcAttributes", "VpcId"))
    vswitch = _short(_dig(raw, "VpcAttributes", "VSwitchId"))
    if vpc or vswitch:
        findings.append("network: vpc={0} vswitch={1} (source: DescribeInstances)".format(vpc or "?", vswitch or "?"))
    net_type = _short(_dig(raw, "InstanceNetworkType"))
    if net_type:
        findings.append("network class: {0} (source: DescribeInstances)".format(net_type))

    status_entry = entry.get("full_status")
    if isinstance(status_entry, dict) and status_entry:
        health = _short(_dig(status_entry, "HealthStatus", "Code")) or _short(
            _dig(status_entry, "HealthStatus", "Name")
        )
        events = _as_list(
            _dig(status_entry, "ScheduledSystemEventSet", "ScheduledSystemEventType"),
            key_hint="ScheduledSystemEventType",
        )
        findings.append(
            "instance status detail: health={0} scheduled events={1} (source: DescribeInstancesFullStatus)".format(
                health or "unknown", len(events)
            )
        )
        if not events:
            exclusions.append("no scheduled system event is pending for this instance")
        for event in events[:5]:
            if isinstance(event, dict):
                findings.append(
                    "attention: event type={0} reason={1} not-before={2} (source: DescribeInstancesFullStatus)".format(
                        _short(_dig(event, "InstanceEventType", "Name")),
                        _short(event.get("Reason")),
                        _short(event.get("NotBefore")),
                    )
                )
    elif status_entry is None:
        findings.append("instance status detail: not retrieved (source: DescribeInstancesFullStatus failed)")

    agent_entry = entry.get("agent_status")
    if isinstance(agent_entry, dict) and agent_entry:
        agent_on = str(agent_entry.get("CloudAssistantStatus") or "").lower() in ("true", "1")
        findings.append(
            "in-guest channel: agent reported {0} version={1} last heartbeat={2} (source: "
            "DescribeCloudAssistantStatus)".format(
                "reachable" if agent_on else "unreachable",
                _short(agent_entry.get("CloudAssistantVersion")),
                _short(agent_entry.get("LastHeartbeatTime")),
            )
        )
        if agent_on:
            exclusions.append(
                "the management channel into the guest is reachable, so an in-guest reading can be "
                "obtained once the operator confirms"
            )
        else:
            findings.append(
                "attention: no reachable guest agent; in-guest readings must be run by the customer "
                "or the handling engineer and pasted back"
            )
    elif agent_entry is None:
        findings.append("in-guest channel: not retrieved (source: DescribeCloudAssistantStatus failed)")

    return findings, exclusions


# --- report assembly ---------------------------------------------------------


def build_report(args: argparse.Namespace, text: str, session_id: str) -> Dict[str, Any]:
    """Assemble the full report as a plain dictionary, renderable as text or JSON."""
    identity = resolve_identity(session_id, args)
    tunnel_hits = _matched(text, TUNNEL_TERMS)
    connectivity_hits = _matched(text, CONNECTIVITY_TERMS)
    profile_key, profile_hits, profile_basis = match_profile(text, args.tunnel)
    verdict = triage(text, args.fault_side, bool(tunnel_hits), bool(connectivity_hits))
    shape = traffic_shape_hit(text)

    sections: Dict[str, Any] = {
        "header": {
            "skill": SKILL_NAME,
            "session_id": session_id,
            "user_agent": user_agent(session_id),
            "generated_at": _now(),
            "region_id": args.region_id,
        },
        "inputs": declared_inputs(args, text, profile_hits, profile_basis),
        "identity": identity,
        "triage": {
            "tunnel_terms": tunnel_hits,
            "connectivity_terms": connectivity_hits,
            "profile": profile_key,
            "profile_basis": profile_basis,
            "other_signal_hits": {
                key: value for key, value in verdict["signals"].items() if value
            },
            "handoff_hits": {key: value for key, value in verdict["handoff_hits"].items() if value},
            "scenario": verdict["scenario"],
            "scenario_label": SUB_SCENARIOS.get(verdict["scenario"] or "", "unclassified"),
            "route": verdict["route"],
            "reason": verdict["reason"],
            "traffic_shape_signs": shape,
        },
        "findings": [],
        "exclusions": [],
        "gaps": [],
        "unverified": sorted(PENDING_READS),
        "checklist": [],
        "compliance": [],
        "handoff": [],
        "status": STATUS_OK,
        "next_action": "",
        "next_action_detail": "",
    }

    if verdict["route"] == "handoff":
        sections["handoff"] = [HANDOFF_ROUTES.get(verdict["handoff"], HANDOFF_ROUTES["commercial"])]
        sections["next_action"] = "handoff"
        sections["next_action_detail"] = (
            "Say which skill or product line owns the request, hand it over with the evidence "
            "already collected, and do not continue this runbook."
        )
        if args.no_api:
            sections["findings"] = ["triage only run: no provider query was attempted (--no-api)."]
        return sections

    if verdict["route"] == "clarify":
        sections["next_action"] = "clarify"
        sections["next_action_detail"] = (
            "Ask one question: which tunnel product or interface is involved, and what the client "
            "printed verbatim. Do not start guessing at causes without a tunnel element."
        )
        return sections

    profile = TUNNEL_PROFILES[profile_key]
    sections["checklist"] = build_checklist(profile, args)

    if args.no_api:
        sections["findings"] = ["triage only run: no provider query was attempted (--no-api)."]
    else:
        querier = Querier(session_id, args.region_id, args.attempts, args.timeout)
        collected = collect(querier, args.instance_ids, args.public_ip)
        for entry in collected["instances"]:
            found, excluded = instance_findings(entry)
            sections["findings"].extend(found)
            sections["exclusions"].extend(excluded)
        sections["gaps"] = querier.gaps
        sections["calls"] = querier.calls
        sections["collection"] = {
            "requested_ids": collected["requested_ids"],
            "requested_public_ip": collected["requested_public_ip"],
            "matched_count": collected["matched_count"],
        }
        if collected["matched_count"] == 0 and collected["requested_ids"]:
            sections["findings"].append(
                "scope: none of the requested instance ids matched in region {0} (source: "
                "DescribeInstances)".format(args.region_id)
            )

    if shape:
        sections["compliance"] = compliance_lines(args.region_id)

    if verdict["scenario"] == "S3":
        sections["checklist"].extend(["client-side checks (human run)"] + list(CLIENT_SIDE_STEPS))

    if verdict["scenario"] == "S4":
        sections["compliance"] = compliance_lines(args.region_id)

    sections["exclusions"].extend(cloud_side_normality_lines(sections))
    sections["status"], sections["next_action"], sections["next_action_detail"] = conclude(sections, args)
    return sections


PENDING_READS = {
    "security group rule contents (protocol, port, admitted source)",
    "elastic network interface source or destination check",
    "elastic public address binding, status and throttling counters",
    "bandwidth and packet-drop monitoring metrics",
    "in-guest tunnel handshake, listener, routing, firewall and clock readings",
}


def declared_inputs(
    args: argparse.Namespace, text: str, profile_hits: List[str], profile_basis: str
) -> Dict[str, Any]:
    return {
        "provided": {
            "region_id": args.region_id,
            "instance_ids": list(args.instance_ids),
            "public_ip": args.public_ip,
            "tunnel": args.tunnel,
            "fault_side": args.fault_side,
            "port": args.port,
            "protocol": args.protocol,
            "symptom": args.symptom,
            "error_text": args.error_text,
            "client_egress_ip": args.client_egress_ip,
            "peer_ip": args.peer_ip,
        },
        "derived": {
            "symptom_text_length": len(text),
            "profile_alias_hits": profile_hits,
            "profile_basis": profile_basis,
        },
        "auto_filled": [],
        "note": "Nothing was defaulted on the customer's behalf: RegionId came from the operator, "
        "and the protocol profile is derived only from words present in the request.",
    }


def resolve_identity(session_id: str, args: argparse.Namespace) -> Dict[str, Any]:
    if args.no_api:
        return {"available": False, "note": "skipped (--no-api)"}
    try:
        identity = get_caller_identity(session_id=session_id, attempts=args.attempts)
    except CliError as exc:
        return {
            "available": False,
            "code": exc.code,
            "message": _short(mask_credentials(str(exc)), 200),
            "note": "identity stamp unavailable; the diagnosis continues and says so",
        }
    return {"available": True, **identity}


def build_checklist(profile: Dict[str, Any], args: argparse.Namespace) -> List[str]:
    lines: List[str] = []
    lines.append("protocol profile: {0} (transport {1})".format(profile["label"], profile["transport"]))
    if profile["typical_ports"]:
        expected = args.port or profile["typical_ports"][0]
        lines.append(
            "port in play: {0}{1}".format(
                expected,
                "" if args.port else " (typical for this profile; confirm against the customer's config)",
            )
        )
    if args.protocol:
        lines.append("protocol filter given: {0}".format(args.protocol))
    lines.append("what to establish inside the instance (human run, paste back):")
    lines.extend("  {0}. {1}".format(index, check) for index, check in enumerate(profile["priority_checks"], 1))
    lines.append("non-mutating commands for those readings:")
    lines.extend("  - {0}".format(command) for command in profile["guest_commands"])
    lines.append("gate before any of this runs: {0}".format(GATE_SCRIPT))
    lines.append("snapshot rule: {0}".format(SNAPSHOT_GATE_SCRIPT))
    lines.append("if a reading cannot be obtained: {0}".format(DEGRADED_FALLBACK_SCRIPT))
    return lines


def compliance_lines(region_id: str) -> List[str]:
    return [
        "Position: ECS is not permitted to be used as a traffic-penetration service. Traffic "
        "carrying penetration protocol characteristics can be dropped anywhere on the path, "
        "whatever the stated purpose of the session.",
        "Reference for the position: https://help.aliyun.com/document_detail/25430.html",
        "Cloud-side readings in this report say nothing about such drops; they cover instance "
        "state, scheduled events and the guest management channel only.",
        "Not verifiable here: the carrier path, any cross-border hop, and which component applied "
        "a rule. Do not assert an interception subject.",
        "Official directions to offer: an IPsec-based site-to-site VPN or a VPN gateway for "
        "tunnelled access; private-network or leased-line access to the instance; a remote session "
        "manager or bastion host instead of a raw exposed port.",
        "For file transfer use scp or rsync over an administrative session; for an exposed "
        "management port, move the listener off the default port and use key authentication.",
        "Cross-border production traffic needs a licensed cross-border circuit, which is a "
        "commercial path, not a configuration change.",
        "Anything requiring written confirmation of a rule or its match details goes to a human "
        "reviewer; the detail is not obtainable from the interfaces this skill uses.",
    ]


def cloud_side_normality_lines(sections: Dict[str, Any]) -> List[str]:
    lines: List[str] = []
    if sections.get("calls"):
        lines.append(
            "cloud-side scope covered: {0}".format("; ".join(CLOUD_SIDE_FACTORS))
        )
        lines.append(
            "an unremarkable cloud-side result excludes only those items. It does not close the "
            "case: the causes that normally explain this symptom are {0}, and external candidates "
            "are {1}.".format("; ".join(SELF_CAUSE_FACTORS), "; ".join(EXTERNAL_FACTORS))
        )
    return lines


def conclude(sections: Dict[str, Any], args: argparse.Namespace) -> Tuple[str, str, str]:
    gaps = sections.get("gaps") or []
    findings = sections.get("findings") or []
    matched = (sections.get("collection") or {}).get("matched_count")

    if args.no_api:
        return (
            STATUS_OK,
            "collect-in-guest-readings",
            "Hand the checklist to the customer or the handling engineer, and re-run this entry "
            "point once the readings are back.",
        )
    if gaps and not findings:
        return (
            STATUS_BLOCKED,
            "restore-access",
            "Every permitted query failed. Fix the session or the granted actions named in the "
            "gaps list, then re-run.",
        )
    if matched == 0:
        return (
            STATUS_BLOCKED,
            "confirm-scope",
            "No ECS instance matched in region {0}. Confirm the region and the owning account, or "
            "confirm that the server is a different product line, before interpreting anything "
            "further.".format(args.region_id),
        )
    if gaps:
        return (
            STATUS_DEGRADED,
            "collect-in-guest-readings",
            "Partial cloud-side data: {0} of {1} permitted queries returned. Name the missing item, "
            "then obtain the in-guest readings from the checklist.".format(
                len(sections.get("calls") or []), len(sections.get("calls") or []) + len(gaps)
            ),
        )
    return (
        STATUS_OK,
        "collect-in-guest-readings",
        "Cloud-side pass complete. The decisive readings are inside the instance: give the "
        "customer or the handling engineer the checklist, state the gate, and wait for the "
        "pasted output before naming a root cause.",
    )


# --- rendering ---------------------------------------------------------------


def _section_lines(title: str, lines: Sequence[str]) -> List[str]:
    out = [title]
    if not lines:
        out.append("  (none)")
    else:
        out.extend("  {0}".format(line) for line in lines)
    out.append("")
    return out


def render_text(sections: Dict[str, Any]) -> str:
    header = sections["header"]
    out: List[str] = [
        "=== ECS VPN tunnel diagnosis ===",
        "skill            : {0}".format(header["skill"]),
        "session id       : {0}".format(header["session_id"]),
        "user agent       : {0}".format(header["user_agent"]),
        "generated        : {0}".format(header["generated_at"]),
        "region           : {0}".format(header["region_id"]),
        "",
    ]

    identity = sections["identity"]
    out += _section_lines(
        "--- IDENTITY ---",
        ["{0}: {1}".format(k, _short(v)) for k, v in identity.items()] if identity else ["unknown"],
    )

    triage_block = sections["triage"]
    out += _section_lines(
        "--- TRIAGE (advisory: confirm the scenario with the customer) ---",
        [
            "tunnel terms seen : {0}".format(", ".join(triage_block["tunnel_terms"]) or "none"),
            "symptom terms seen: {0}".format(", ".join(triage_block["connectivity_terms"]) or "none"),
            "protocol profile  : {0} ({1})".format(triage_block["profile"], triage_block["profile_basis"]),
            "scenario          : {0} - {1}".format(
                triage_block["scenario"] or "n/a", triage_block["scenario_label"]
            ),
            "route             : {0}".format(triage_block["route"]),
            "basis             : {0}".format(triage_block["reason"]),
            "traffic shape     : {0}".format(", ".join(triage_block["traffic_shape_signs"]) or "not matched"),
        ],
    )

    inputs = sections["inputs"]
    provided = inputs["provided"]
    out += _section_lines(
        "--- INPUTS ---",
        [
            "given      : "
            + ", ".join(
                "{0}={1}".format(key, _short(value))
                for key, value in provided.items()
                if value not in (None, "", [])
            ),
            "derived    : " + ", ".join("{0}={1}".format(k, _short(v)) for k, v in inputs["derived"].items()),
            "auto filled : none ({0})".format(inputs["note"]),
        ],
    )

    out += _section_lines("--- FINDINGS ---", sections["findings"])
    out += _section_lines("--- EXCLUDED BY THE ABOVE ---", sections["exclusions"])
    out += _section_lines("--- NOT VERIFIABLE WITH THIS RELEASE ---", sections["unverified"])

    gap_lines = []
    for gap in sections["gaps"]:
        text = "action {0}: {1} {2}".format(gap["action"], gap["code"], gap["message"])
        if gap.get("snippet"):
            text += " | to grant it: {0}".format(gap["snippet"])
        gap_lines.append(text)
    out += _section_lines("--- GAPS FROM THE CLOUD PASS ---", gap_lines)

    out += _section_lines("--- IN-GUEST CHECKLIST (human run, no auto execution) ---", sections["checklist"])
    out += _section_lines("--- COMPLIANCE POSITION ---", sections["compliance"])
    out += _section_lines("--- HANDOFF ---", sections["handoff"])

    out += [
        "NEXT_ACTION: {0}".format(sections["next_action"]),
        "  {0}".format(sections["next_action_detail"]),
        "STATUS: {0}".format(sections["status"]),
        "",
        "Note: all confidence statements are bounded by the readings quoted above. Nothing here is "
        "inferred from model memory, and no command was executed inside the instance.",
    ]
    return "\n".join(out)


# --- argument handling -------------------------------------------------------


def _split_ids(values: Sequence[str]) -> List[str]:
    ids: List[str] = []
    for value in values:
        ids.extend(part.strip() for part in value.split(",") if part.strip())
    seen: List[str] = []
    for item in ids:
        if item not in seen:
            seen.append(item)
    return seen


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vpn_tunnel_diagnose.py",
        description="Diagnose VPN tunnel connectivity symptoms on an Alibaba Cloud ECS instance.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "RegionId is required and never guessed. Provide --instance-id or --public-ip.\n"
            "Permitted actions: {0}".format(VERIFIED_ACTIONS)
        ),
    )
    parser.add_argument("--region-id", required=True, help="Region of the instance, e.g. cn-hangzhou")
    parser.add_argument(
        "--instance-id",
        action="append",
        default=[],
        dest="instance_ids",
        help="Instance id; repeatable or comma separated (max {0})".format(MAX_INSTANCE_IDS),
    )
    parser.add_argument("--public-ip", help="Public IP to resolve when the instance id is unknown")
    parser.add_argument(
        "--tunnel",
        help="Tunnel product: wireguard, openvpn, tailscale, zerotier, frp, l2tp-ipsec, ikev2, vpn-gateway",
    )
    parser.add_argument(
        "--fault-side",
        choices=("server", "client", "intermittent", "consult"),
        help="Which side the failure is observed on; drives triage routing",
    )
    parser.add_argument("--port", help="Tunnel or forwarded port in question")
    parser.add_argument("--protocol", choices=("tcp", "udp"), help="Transport of the failing flow")
    parser.add_argument(
        "--symptom",
        help="The customer's own description of what fails, in their words",
    )
    parser.add_argument("--error-text", help="Verbatim client or log output")
    parser.add_argument("--client-egress-ip", help="Egress address seen on the service side")
    parser.add_argument("--peer-ip", help="Tunnel peer address, e.g. a virtual interface address")
    parser.add_argument("--attempts", type=int, default=MAX_ATTEMPTS, help="Retries per provider call")
    parser.add_argument("--timeout", type=int, default=CLI_TIMEOUT_SECONDS, help="Per-call timeout in seconds")
    parser.add_argument(
        "--no-api",
        action="store_true",
        help="Triage and checklist only; make no provider call (compliance questions, no resource yet)",
    )
    parser.add_argument("--format", choices=("text", "json"), default="text")
    return parser


def _run_selftest() -> int:
    """Offline regression locks for the pure triage cores: profile recognition,
    the symptom->scenario router (which decides handoff vs clarify vs which of
    S1-S4 to diagnose) and the traffic-shape detector. A wrong verdict here sends
    the customer down the wrong branch, so behaviour is pinned with no cloud call.
    Every expected value below was read off the live functions first. Returns 0
    when all hold."""
    rc = 0

    def expect(name, cond):
        nonlocal rc
        print(("PASS " if cond else "FAIL ") + name)
        if not cond:
            rc = 1

    # _contains: short aliases match on non-alphanumeric boundaries only, so the
    # 2/3-letter keys never false-fire inside longer words.
    expect("contains: 'wg' hits 'wg-quick' but not 'wireguard'; 'frp' not inside 'frps'",
           _contains("wg-quick up wg0", "wg") is True
           and _contains("wireguard only", "wg") is False
           and _contains("frps.toml here", "frp") is False)

    # match_profile: explicit wins; inferred ranks longest alias; unrecognized
    # text and a bogus explicit value both fall to 'unknown'.
    expect("profile: explicit wireguard beats unrelated text",
           match_profile("anything at all", "wireguard")
           == ("wireguard", ["wireguard"], "explicit"))
    expect("profile: strongswan/charon infer l2tp-ipsec (longest-first ranking)",
           match_profile("strongswan charon no proposal chosen", None)
           == ("l2tp-ipsec", ["strongswan", "charon"], "inferred from the symptom text"))
    expect("profile: wireguard alias inferred from text",
           match_profile("wireguard peer handshake timeout", None)[0] == "wireguard")
    # IKEv2 is a distinct IPsec profile (UDP 500/4500+ESP, no L2TP 1701/GRE) and
    # must be recognised both as an explicit value and inferred from the wording.
    expect("profile: ikev2 inferred and explicit; 'ike v2' spacing alias",
           match_profile("road warrior ikev2 no CHILD_SA", None)[0] == "ikev2"
           and match_profile("anything", "ikev2") == ("ikev2", ["ikev2"], "explicit")
           and match_profile("ike v2 handshake fails", None)[0] == "ikev2")
    expect("profile: ikev2 carries the right transport hint, not L2TP's 1701",
           TUNNEL_PROFILES["ikev2"]["typical_ports"] == ("500", "4500")
           and "1701" not in TUNNEL_PROFILES["ikev2"]["typical_ports"])
    expect("gate: a bare ikev2 mention is claimed as a tunnel element",
           "ikev2" in _matched("ikev2 is down", TUNNEL_TERMS))
    expect("profile: no protocol -> unknown; bogus explicit -> unknown",
           match_profile("cannot reach intranet", None)
           == ("unknown", [], "no protocol recognised")
           and match_profile("anything", "nosuchproto") == ("unknown", [], "no protocol recognised"))

    # triage: the three out-of-axis buckets hand off (S5) even with tunnel
    # wording; a genuine handoff with no tunnel also leaves; otherwise the fault
    # side (explicit or inferred) picks S1-S4, and unclear shape defaults to S1.
    def route(text, side, tunnel, symptom):
        r = triage(text, side, tunnel, symptom)
        return r["scenario"], r["route"], r["handoff"]

    expect("triage: commercial refund hands off S5 even with tunnel present",
           route("please refund my vpn order", "client", True, True)
           == ("S5", "handoff", "commercial"))
    expect("triage: swas product mismatch hands off S5",
           route("simple application server swas tunnel", "client", True, True)
           == ("S5", "handoff", "swas_product_mismatch"))
    expect("triage: no tunnel + no signal -> clarify, no scenario",
           route("cannot reach my website", "client", False, True)
           == (None, "clarify", None))
    expect("triage: no tunnel but commercial -> still hands off S5",
           route("refund this", "consult", False, False)
           == ("S5", "handoff", "commercial"))
    expect("triage: tunnel + fault side maps client/consult/intermittent/server to S3/S4/S2/S1",
           route("wireguard client cannot connect", "client", True, True) == ("S3", "diagnose", None)
           and route("is wireguard allowed here", "consult", True, False) == ("S4", "diagnose", None)
           and route("wireguard was working now drops", "intermittent", True, True) == ("S2", "diagnose", None)
           and route("wireguard server handshake fails", "server", True, True) == ("S1", "diagnose", None))
    expect("triage: tunnel, client signal inferred from text -> S3; unclear shape -> S1 default",
           route("my laptop and wg tunnel broken", "", True, True) == ("S3", "diagnose", None)
           and route("vpn tunnel", "", True, False) == ("S1", "diagnose", None))

    # traffic_shape_hit: returns the direction signs present, none when absent.
    expect("traffic_shape: detects both directions, empty when no sign",
           "inbound request reaches the instance" in traffic_shape_hit(
               "inbound request reaches the instance but client receives nothing")
           and traffic_shape_hit("nothing about packet direction") == [])
    return rc


def main(argv: Optional[Sequence[str]] = None) -> int:
    if "--selftest" in (argv if argv is not None else sys.argv):
        return _run_selftest()
    parser = build_parser()
    args = parser.parse_args(argv)
    args.instance_ids = _split_ids(args.instance_ids)

    if not args.no_api and not (args.instance_ids or args.public_ip):
        print(
            "error: provide --instance-id or --public-ip, or pass --no-api for a triage-only run.",
            file=sys.stderr,
        )
        return 2

    text = " ".join(
        part
        for part in (args.symptom, args.error_text, args.tunnel, args.fault_side, args.protocol, args.peer_ip)
        if part
    ).lower()

    session_id = new_session_id()
    try:
        sections = build_report(args, text, session_id)
    except CliError as exc:
        print("error: {0}".format(_short(mask_credentials(str(exc)), 300)), file=sys.stderr)
        print("session id: {0}".format(session_id), file=sys.stderr)
        return 3

    if args.format == "json":
        print(json.dumps(sections, indent=2, sort_keys=True, default=str))
    else:
        print(render_text(sections))

    status = sections["status"]
    if status == STATUS_BLOCKED:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
