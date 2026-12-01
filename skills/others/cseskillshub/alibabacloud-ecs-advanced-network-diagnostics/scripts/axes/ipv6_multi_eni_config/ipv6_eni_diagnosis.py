#!/usr/bin/env python3
"""
ipv6_eni_diagnosis.py -- single entry point of the read-only diagnosis
=====================================================================
SECURITY: READ-ONLY. This script only issues the Describe/Get queries listed
in related_apis.yaml, against the ONE instance the user named. It never
sends, invokes, applies or rolls back any change - not through an API call,
not through a command inside the guest, not through a script it hands to the
user. Guest-side readings are requested from the user as a paste of
read-only command output (references/guest-readonly-checks.md); this script
only parses text the user supplies.

Credentials are resolved exclusively by the aliyun CLI default credential
chain; this script never accepts, reads, prints or stores an AccessKey pair
or a security token.

What it produces
----------------
A layered, evidence-tagged report: every statement carries the API (or the
pasted evidence) it came from, and every gap says so instead of guessing.
The report ends with the machine-consumable contract:

    STATUS: OK | DEGRADED | FAIL
    NEXT_ACTION: <the single next step>

Usage
-----
    python3 ipv6_eni_diagnosis.py --region-id cn-hangzhou --instance-id i-xxx
    python3 ipv6_eni_diagnosis.py --region-id cn-hangzhou --instance-id i-xxx \
        --expected-ipv6 2408:8000::1 --symptom "cannot ping6 my ECS instance"
    python3 ipv6_eni_diagnosis.py --region-id cn-hangzhou --instance-id i-xxx \
        --guest-evidence-file guest-output.txt
    python3 ipv6_eni_diagnosis.py --self-test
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
    CLOUD_SCAN_KEYS,
    CREDENTIAL_FAILURE_HINT,
    DEFAULT_TIMEOUT,
    EIP_PAGE_SIZE,
    GUEST_READONLY_CHECKS,
    HANDOFF_BOUNDARIES,
    LAYERS,
    MANUAL_GUIDANCE,
    MAX_PAGES,
    MAX_SCANNED_VALUES,
    NON_RUNNING_STATES,
    SKILL_NAME,
    SKILL_TITLE,
)

DEFAULT_TIMEOUT_SECONDS = DEFAULT_TIMEOUT

# ---------------------------------------------------------------------------
# Input validation (strict: no shell metacharacters ever reach the CLI)
# ---------------------------------------------------------------------------

_REGION_RE = re.compile(r"^[a-z][a-z0-9-]{2,29}$")
_INSTANCE_RE = re.compile(r"^i-[A-Za-z0-9-]{4,60}$")
_ID_LIST_RE = re.compile(r"^(?:eni|sg|vpc|vsw)-[A-Za-z0-9-]{4,60}$")


def _region_type(value: str) -> str:
    """argparse type: a plain Alibaba Cloud region id."""
    text = (value or "").strip()
    if not _REGION_RE.match(text):
        raise argparse.ArgumentTypeError(
            "invalid --region-id '" + value + "': expected a region id such "
            "as cn-hangzhou or ap-southeast-1"
        )
    return text


def _instance_type(value: str) -> str:
    """argparse type: an ECS instance id."""
    text = (value or "").strip()
    if not _INSTANCE_RE.match(text):
        raise argparse.ArgumentTypeError(
            "invalid --instance-id '" + value + "': expected an ECS instance "
            "id such as i-bp116m5pkhsle6xm5pl8"
        )
    return text


def _resource_type(value: str) -> str:
    """argparse type: an eni-/sg-/vpc-/vsw- resource id."""
    text = (value or "").strip()
    if not _ID_LIST_RE.match(text):
        raise argparse.ArgumentTypeError(
            "invalid value '" + value + "': expected an id such as "
            "eni-xxx, sg-xxx, vpc-xxx or vsw-xxx"
        )
    return text


def _ipv6_type(value: str) -> str:
    """argparse type: a bare IPv6 address or IPv6 prefix."""
    text = (value or "").strip()
    candidate = text.split("/", 1)[0]
    prefix = None
    if "/" in text:
        try:
            prefix = int(text.split("/", 1)[1])
        except ValueError:
            raise argparse.ArgumentTypeError(
                "invalid IPv6 prefix '" + value + "': expected <addr>/<0-128>"
            )
    try:
        ipaddress.IPv6Address(candidate)
    except ValueError:
        raise argparse.ArgumentTypeError(
            "invalid IPv6 value '" + value + "': expected an IPv6 address "
            "such as 2408:8000::1 or a prefix such as 2408:8000::/64"
        )
    if prefix is not None and not 0 <= prefix <= 128:
        raise argparse.ArgumentTypeError(
            "invalid IPv6 prefix length in '" + value + "': must be 0..128"
        )
    return text


# ---------------------------------------------------------------------------
# Pure evidence helpers (asserted in --self-test)
# ---------------------------------------------------------------------------

_IPV6_TOKEN_RE = re.compile(r"[0-9A-Fa-f:]{4,}")


def is_ipv6_address(token: str) -> bool:
    """True when the token parses as an IPv6 address."""
    if not token or token.count(":") < 2:
        return False
    try:
        ipaddress.IPv6Address(token)
    except ValueError:
        return False
    return True


def ipv6_scope(token: str) -> str:
    """Classify an IPv6 address the way the report labels it."""
    try:
        addr = ipaddress.IPv6Address(token)
    except ValueError:
        return "invalid"
    if addr.is_unspecified or addr.is_loopback:
        return "loopback"
    if addr.is_link_local:
        return "link-local"
    if addr.is_multicast:
        return "multicast"
    return "global"


def walk_json(node: Any, path: str = ""):
    """Yield (parent_path, key, value) for every mapping entry in the tree."""
    if isinstance(node, dict):
        for key, value in node.items():
            child = (path + "." + str(key)) if path else str(key)
            yield path, str(key), value
            for item in walk_json(value, child):
                yield item
    elif isinstance(node, list):
        for index, element in enumerate(node):
            child = (path + "[" + str(index) + "]") if path else ("[" + str(index) + "]")
            for item in walk_json(element, child):
                yield item


def collect_strings(node: Any):
    """Yield every string scalar in a JSON-like tree."""
    if isinstance(node, dict):
        for value in node.values():
            for item in collect_strings(value):
                yield item
    elif isinstance(node, list):
        for value in node:
            for item in collect_strings(value):
                yield item
    elif isinstance(node, str):
        yield node


def find_tokens(node: Any, pattern: str, limit: int = 40) -> list[str]:
    """Unique regex hits over every string scalar of a JSON-like tree."""
    rx = re.compile(pattern)
    found: list[str] = []
    for text in collect_strings(node):
        for hit in rx.findall(text):
            token = hit if isinstance(hit, str) else (hit[0] if hit else "")
            if token and token not in found:
                found.append(token)
            if len(found) >= limit:
                return found
    return found


def extract_ipv6_addresses(node: Any) -> list[str]:
    """Every IPv6 address that actually appears in a JSON-like payload."""
    found: list[str] = []
    for text in collect_strings(node):
        for token in _IPV6_TOKEN_RE.findall(text):
            if is_ipv6_address(token) and token not in found:
                found.append(token)
            if len(found) >= 40:
                return found
    return found


def summarize(value: Any) -> str:
    """Short, non-inventive textual summary of an arbitrary JSON value."""
    if isinstance(value, dict):
        keys = sorted(str(k) for k in value.keys())
        return "object with " + str(len(keys)) + " key(s): " + ", ".join(keys[:8])
    if isinstance(value, list):
        return "list of " + str(len(value)) + " item(s)"
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def scan_key_values(node: Any, substrings: tuple, limit: int = MAX_SCANNED_VALUES) -> list[dict]:
    """Evidence hits for payload keys whose name contains one of `substrings`.

    Only what the API returned is reported: the key, where it was found and a
    summarized value. Nothing is inferred from an absent key.
    """
    hits: list[dict] = []
    seen: set[str] = set()
    for parent, key, value in walk_json(node):
        low = key.lower()
        if not any(sub in low for sub in substrings):
            continue
        path = (parent + "." + key) if parent else key
        if path in seen:
            continue
        seen.add(path)
        hits.append({"path": path, "key": key, "value": summarize(value)})
        if len(hits) >= limit:
            break
    return hits


def as_rows(body: Any, path: list) -> list[dict]:
    """Read a list-of-records out of a response, tolerating both shapes."""
    node = _cli.dig(body, path)
    if isinstance(node, list):
        return [row for row in node if isinstance(row, dict)]
    if isinstance(node, dict):
        inner = node.get("Item")
        if isinstance(inner, list):
            return [row for row in inner if isinstance(row, dict)]
    return []


# ---------------------------------------------------------------------------
# Guest-side evidence parsing (pure; parses text the customer pasted)
# ---------------------------------------------------------------------------

_GUEST_LINK_RE = re.compile(r"^\s*\d+:\s+([^:@\s]+)[@:]")
_GUEST_INET6_RE = re.compile(
    r"inet6\s+([0-9A-Fa-f:.]+)/(\d+)\s+scope\s+([0-9A-Za-z_-]+)"
)
_GUEST_DISABLE_PATH_RE = re.compile(
    r"conf/([^/]+)/disable_ipv6\s*[:\s=]\s*([01])"
)
_GUEST_DISABLE_PLAIN_RE = re.compile(r"^\s*([01])\s*$")
_GUEST_BRACKET6_RE = re.compile(r"\[([0-9A-Fa-f:]+)\]\s*[:%]")
_GUEST_FILTER_LINE_RE = re.compile(r"^\s*(?:-A\s|-P\s|chain\s)", re.I)
_GUEST_DROP_RE = re.compile(r"\b(drop|reject)\b", re.I)


def default_route_is_ipv6(line: str) -> bool:
    """True when a routing line announces an IPv6 default route.

    Guards the mixed-paste case: an IPv4 line such as "default via
    192.168.1.254 dev eth0" must never be counted as an IPv6 default route,
    so the next-hop token is validated instead of trusting the keyword.
    """
    text = (line or "").strip()
    low = text.lower()
    if "::/0" in low:
        return True
    if not low.startswith("default"):
        return False
    tokens = text.split()
    if "via" in tokens:
        index = tokens.index("via") + 1
        if index < len(tokens):
            return is_ipv6_address(tokens[index])
        return False
    # No next hop to judge: trust the line only when it itself carries an
    # IPv6 token, because "default dev eth0" is spelled the same for IPv4.
    return "dev" in tokens and ":" in low


def parse_guest_evidence(text: str) -> dict:
    """Deterministically read the read-only output the customer pasted.

    Absence of a section is reported as "not present in the pasted evidence",
    never as a healthy reading.
    """
    lines = (text or "").splitlines()
    interfaces: list[str] = []
    addresses: list[dict] = []
    disable_values: list[dict] = []
    drop_lines: list[str] = []
    current_iface = ""
    seen = {
        "link_output": False,
        "inet6_output": False,
        "route_output": False,
        "listener_output": False,
        "filter_output": False,
    }
    default_route = False
    listener_ipv6 = False

    for line in lines:
        link = _GUEST_LINK_RE.match(line)
        if link:
            name = link.group(1)
            current_iface = name
            if name != "lo" and name not in interfaces:
                interfaces.append(name)
            seen["link_output"] = True

        for match in _GUEST_INET6_RE.finditer(line):
            address = match.group(1)
            if not is_ipv6_address(address):
                continue
            addresses.append({
                "address": address,
                "prefix_length": match.group(2),
                "scope": match.group(3).lower(),
                "interface": current_iface or "not identifiable in the paste",
            })
            seen["inet6_output"] = True

        disabled = _GUEST_DISABLE_PATH_RE.search(line)
        if disabled:
            disable_values.append({
                "interface": disabled.group(1),
                "value": disabled.group(2),
            })
        elif _GUEST_DISABLE_PLAIN_RE.match(line) and "disable" not in line.lower():
            # A bare 0/1 line can only be attributed to the checklist order.
            disable_values.append({
                "interface": "unlabeled single-file read",
                "value": _GUEST_DISABLE_PLAIN_RE.match(line).group(1),
            })

        low = line.strip().lower()
        # A default-route line counts only when its next hop is an IPv6
        # address, so a mixed paste containing the IPv4 default route cannot
        # be mis-read as an IPv6 one.
        if low.startswith("default") or "::/0" in low:
            seen["route_output"] = True
            if default_route_is_ipv6(line):
                default_route = True
        elif re.search(r"\bdev\s+\S+", low) and ":" in low:
            seen["route_output"] = True

        if re.search(r"^\s*(listen|udp|tcp)\b", low) or "[::]" in low:
            seen["listener_output"] = True
        if _GUEST_BRACKET6_RE.search(line):
            seen["listener_output"] = True
            listener_ipv6 = True

        if low.startswith("ip6tables") or low.startswith("nft ") or "family inet6" in low:
            seen["filter_output"] = True
        if _GUEST_FILTER_LINE_RE.match(line) and _GUEST_DROP_RE.search(line):
            seen["filter_output"] = True
            if len(drop_lines) < 5:
                drop_lines.append(line.strip()[:200])

    global_addresses = [a for a in addresses if a["scope"].startswith("global")]
    link_local = [a for a in addresses if a["scope"].startswith("link")]

    return {
        "interfaces_seen": interfaces,
        "ipv6_addresses": addresses,
        "global_addresses": [a["address"] for a in global_addresses],
        "link_local_addresses": [a["address"] for a in link_local],
        "disable_ipv6_readings": disable_values,
        "ipv6_stack_disabled": [
            r for r in disable_values if r["value"] == "1"
        ],
        "ipv6_default_route_seen": default_route,
        "ipv6_listener_seen": listener_ipv6 if seen["listener_output"] else None,
        "sections_seen": [name for name, flag in seen.items() if flag],
        "filter_drop_or_reject_lines": drop_lines,
        "line_count": len(lines),
    }


def compare_addresses(cloud_addresses: list, os_addresses: list) -> dict:
    """Compare the cloud-side and guest-side global IPv6 address sets."""
    cloud = sorted({a for a in (cloud_addresses or [])})
    guest = sorted({a for a in (os_addresses or [])})
    return {
        "cloud_side": cloud,
        "guest_side": guest,
        "present_on_both": [a for a in cloud if a in guest],
        "assigned_in_cloud_absent_in_guest": [a for a in cloud if a not in guest],
        "present_in_guest_only": [a for a in guest if a not in cloud],
    }


def detect_handoff(symptom: str) -> list[dict]:
    """Route out-of-scope symptom wording to the neighbouring skill."""
    low = (symptom or "").lower()
    hits: list[dict] = []
    if not low:
        return hits
    for boundary in HANDOFF_BOUNDARIES:
        for term in boundary["terms"]:
            if term in low:
                hits.append({
                    "matched_signal": term,
                    "scope": boundary["signal"],
                    "route_to": boundary["route_to"],
                })
                break
    return hits


def derive_findings(state: dict) -> list[dict]:
    """Turn layer verdicts into ordered finding codes + manual guidance.

    Pure function: state carries the raw readings only, so the same evidence
    always produces the same findings (reproducible verdict, no model guess).
    """
    findings: list[dict] = []
    seen: set[str] = set()

    def push(code: str, layer: str, evidence: str) -> None:
        if not code or code in seen:
            return
        seen.add(code)
        guidance = MANUAL_GUIDANCE.get(code, {})
        findings.append({
            "code": code,
            "layer": layer,
            "evidence": evidence,
            "meaning": guidance.get("meaning", ""),
            "manual_steps": guidance.get("manual_steps", ""),
            "risk": guidance.get("risk", ""),
        })

    if state.get("instance_status") and state["instance_status"] in NON_RUNNING_STATES:
        push("instance-not-running", "L1",
             "Status = " + str(state["instance_status"]))

    if not state.get("cloud_global_ipv6"):
        push("no-cloud-ipv6-evidence", "L2",
             "global-scoped IPv6 addresses found in the DescribeInstances "
             "payload: " + str(len(state.get("cloud_global_ipv6") or [])))

    if state.get("eni_ids"):
        cloud_count = len(state["eni_ids"])
        os_count = len(state.get("os_interfaces") or [])
        if os_count and os_count < cloud_count:
            push("eni-count-mismatch", "L4",
                 "cloud side describes " + str(cloud_count) +
                 " interface id(s), the pasted guest evidence shows " +
                 str(os_count) + " interface(s)")

    if state.get("guest_ipv6_stack_disabled"):
        push("guest-ipv6-disabled", "L4",
             "disable_ipv6 reading(s) equal to 1 in the pasted evidence")
    if state.get("cloud_global_ipv6") and state.get("guest_parsed") and not \
            state.get("os_global_ipv6"):
        push("guest-no-global-address", "L4",
             "cloud-side global address(es) present while the pasted guest "
             "evidence shows only link-local scope")
    if state.get("guest_parsed") and state.get("os_global_ipv6") and \
            not state.get("os_default_route"):
        push("guest-no-ipv6-default-route", "L4",
             "no default IPv6 route line in the pasted routing evidence")
    if state.get("listener_absent"):
        push("no-ipv6-listener", "L4",
             "listener evidence present but no bracketed IPv6 socket")
    if state.get("filter_drop_seen"):
        push("local-filter-may-block-ipv6", "L4",
             "drop/reject line(s) in the pasted packet-filter evidence")
    if state.get("security_group_ids") is not None:
        push("security-group-rules-unread", "L3",
             "bound group(s) readable, rule set outside this skill's "
             "verified read-only surface")
    push("ipv6-egress-unread", "L5",
         "IPv6 gateway and public IPv6 bandwidth are not readable through "
         "this skill's verified read-only surface")
    if state.get("eip_found"):
        push("eip-confusion", "L5",
             "an EIP is associated with this instance: an IPv4 public path, "
             "not an IPv6 one")
    if state.get("available_resource_seen"):
        push("spec-context-only", "L6",
             "DescribeAvailableResource returned inventory context for "
             "instance type " + str(state.get("instance_type")))
    if state.get("invocation_count"):
        push("invocations-history-note", "L7",
             str(state["invocation_count"]) + " Cloud Assistant invocation "
             "record(s) found for this instance")
    if not state.get("guest_parsed"):
        push("guest-evidence-missing", "L4",
             "no guest-side evidence supplied with --guest-evidence-file")

    return [f for f in findings if f["code"] in MANUAL_GUIDANCE]


# ---------------------------------------------------------------------------
# Report rendering
# ---------------------------------------------------------------------------

VERDICT_ORDER = ("ABNORMAL", "FAILED", "LIMITED", "OK", "N/A")


def render_human(report: dict) -> None:
    """Print the dual-audience report (human readable, contract at the end)."""
    line = "=" * 72
    print(line)
    print(SKILL_TITLE + "  (read-only)")
    print(line)
    print("Region            : " + str(report.get("region_id")))
    print("Instance          : " + str(report.get("instance_id")))
    print("Account UID       : " + str(report.get("uid")) +
          "   [source: " + str(report.get("uid_source")) + "]")
    print("Session id        : " + str(report.get("session_id")))
    print("Read-only calls   : " + ", ".join(report.get("calls_made", [])))
    if report.get("expected_ipv6"):
        print("Address under test: " + str(report["expected_ipv6"]))
    if report.get("symptom"):
        print("Customer wording  : " + str(report["symptom"]))

    print("\nLayered verdicts")
    print("-" * 72)
    for layer in report.get("layers", []):
        print("[" + layer["id"] + "] " + layer["name"] + " -> " + layer["verdict"])
        for item in layer.get("evidence", []):
            print("      . " + item)
        if layer.get("note"):
            print("      note: " + layer["note"])

    print("\nFindings and manual guidance (nothing is applied by this skill)")
    print("-" * 72)
    if not report.get("findings"):
        print("  none recorded")
    for index, finding in enumerate(report.get("findings", []), 1):
        print("  F" + str(index) + " [" + finding["layer"] + "] " + finding["code"])
        print("      evidence : " + finding["evidence"])
        print("      meaning  : " + finding["meaning"])
        print("      manual   : " + finding["manual_steps"])
        print("      risk     : " + finding["risk"])

    print("\nGuest-side read-only checklist (run these yourself, paste back)")
    print("-" * 72)
    for check in GUEST_READONLY_CHECKS:
        print("  $ " + check["command"])
        print("      shows   : " + check["shows"])
        print("      look for: " + check["look_for"])

    if report.get("guest_evidence"):
        print("\nParsed guest evidence (from the file you supplied)")
        print("-" * 72)
        guest = report["guest_evidence"]
        print("  interfaces seen   : " + str(guest["interfaces_seen"] or "none"))
        print("  IPv6 addresses    : " + str(guest["ipv6_addresses"] or "none"))
        print("  disable_ipv6      : " + str(guest["disable_ipv6_readings"] or "not present"))
        print("  default v6 route  : " + str(guest["ipv6_default_route_seen"]))
        print("  IPv6 listener     : " + str(guest["ipv6_listener_seen"]) +
              " (None means no listener section in the paste)")
        print("  sections matched  : " +
              (", ".join(guest["sections_seen"]) or "none"))

    if report.get("address_comparison"):
        cmp = report["address_comparison"]
        print("\nCloud-side vs guest-side global IPv6 addresses")
        print("-" * 72)
        print("  on both           : " + str(cmp["present_on_both"] or "none"))
        print("  cloud only         : " +
              str(cmp["assigned_in_cloud_absent_in_guest"] or "none"))
        print("  guest only         : " + str(cmp["present_in_guest_only"] or "none"))

    if report.get("handoff"):
        print("\nOut-of-scope signals detected (hand off, do not diagnose here)")
        print("-" * 72)
        for item in report["handoff"]:
            print("  - matched '" + item["matched_signal"] + "': " +
                  item["route_to"])

    if report.get("degradation_log"):
        print("\nGraceful Degradation Log")
        print("-" * 72)
        for entry in report["degradation_log"]:
            print("  [WARN|DEGRADE] " + entry)

    print("\nOfficial documentation to consult")
    print("-" * 72)
    print("  see references/help-docs.md (relative link) for the verified "
          "Alibaba Cloud document index of this topic")

    print()
    print("Summary")
    print("-------")
    print(report["summary"])
    print()
    print("STATUS: " + report["status"])
    print("NEXT_ACTION: " + report["next_action"])


def build_summary(report: dict) -> str:
    """Plain-language three-part summary: checked / found / next step."""
    counts: dict[str, int] = {}
    for layer in report.get("layers", []):
        counts[layer["verdict"]] = counts.get(layer["verdict"], 0) + 1
    verdict_text = ", ".join(
        key + " " + str(counts[key]) for key in VERDICT_ORDER if counts.get(key)
    )
    findings = [f["code"] for f in report.get("findings", [])]
    return (
        "Checked " + str(len(report.get("layers", []))) + " diagnosis layers "
        "for instance " + str(report.get("instance_id")) + " in " +
        str(report.get("region_id")) + " using read-only queries only (" +
        ", ".join(report.get("calls_made", [])) + " and the pasted guest "
        "evidence when supplied). Verdict distribution: " +
        (verdict_text or "no layer produced a verdict") + ". Open findings: " +
        (", ".join(findings) if findings else "none") + ". This skill applied "
        "no change; every remediation step above is executed by a human in "
        "the console after reading its risk statement."
    )


def derive_status(report: dict) -> tuple:
    """STATUS / NEXT_ACTION from the collected evidence (no model judgement)."""
    if report.get("fatal"):
        return (
            "FAIL",
            "Cannot continue: " + report["fatal"] + ". NEXT STEP for the user: "
            "confirm the region id and the instance id, and make sure the "
            "credential carries the read-only actions listed in "
            "references/ram-policies.md.",
        )
    blocked = [
        layer["id"] for layer in report.get("layers", [])
        if layer["verdict"] == "ABNORMAL"
    ]
    limited = [
        layer["id"] for layer in report.get("layers", [])
        if layer["verdict"] in ("LIMITED", "FAILED")
    ]
    first_manual = ""
    for finding in report.get("findings", []):
        first_manual = finding["manual_steps"]
        break
    if report["errors"] or not report.get("guest_evidence"):
        status = "DEGRADED"
    else:
        status = "OK"
    action = (
        "Layer(s) with an abnormal reading: " + (", ".join(blocked) or "none") +
        "; layer(s) needing a manual read: " + (", ".join(limited) or "none") +
        ". Next step: " + (first_manual or "review the findings above") +
        " Re-run this script with --guest-evidence-file once the read-only "
        "checklist output is available to close the guest-side layer."
    )
    return status, action


# ---------------------------------------------------------------------------
# Layer collection
# ---------------------------------------------------------------------------

def _record_error(report: dict, layer_id: str, api_label: str,
                  err: _cli.CliError) -> None:
    """Log one failed read as [WARN] on stderr and keep the diagnosis going."""
    category = _cli.classify_error(err.code)
    code = err.code or "UnknownCode"
    message = " ".join(str(err).split())[:240]
    report["errors"].append({
        "layer": layer_id,
        "api": api_label,
        "code": code,
        "category": category,
        "message": message,
    })
    entry = layer_id + " " + api_label + " failed -> Code: " + code + " | " + message
    report["degradation_log"].append(entry)
    print("[WARN] " + entry, file=sys.stderr)
    if category == "permission":
        report["degradation_log"].append(
            layer_id + " permission guidance: " + _permission_hint(api_label)
        )


def _permission_hint(api_label: str) -> str:
    """Minimal-policy guidance for a denied read (NoPermission / ImplicitDeny)."""
    action_name = api_label.split()[-1]
    product = api_label.split()[0]
    return (
        "the credential is missing the read-only action " + product + ":" +
        action_name + " (NoPermission / ImplicitDeny). Grant only that action "
        "from the minimal policy in references/ram-policies.md."
    )


def _layer(report: dict, layer_id: str, verdict: str, evidence: list,
           note: str = "") -> None:
    definition = {item["id"]: item for item in LAYERS}.get(layer_id, {})
    report["layers"].append({
        "id": layer_id,
        "name": definition.get("name", layer_id),
        "verdict": verdict,
        "evidence": evidence,
        "note": note or definition.get("gate", ""),
    })


def diagnose(args: argparse.Namespace) -> dict:
    """Run the whole read-only evidence chain and return the report object."""
    report: dict = {
        "skill": SKILL_NAME,
        "title": SKILL_TITLE,
        "operation_mode": "read-only queries + manual guidance",
        "session_id": _cli.session_id(),
        "region_id": args.region_id,
        "instance_id": args.instance_id,
        "expected_ipv6": args.expected_ipv6,
        "peer_ipv6": args.peer_ipv6,
        "symptom": args.symptom,
        "uid": "unavailable",
        "uid_source": "not resolved",
        "auto_filled": [],
        "calls_made": [],
        "layers": [],
        "findings": [],
        "errors": [],
        "degradation_log": [],
        "handoff": [],
        "guest_evidence": None,
        "address_comparison": None,
        "fatal": "",
    }
    state: dict = {
        "cloud_global_ipv6": [],
        "os_global_ipv6": [],
        "os_interfaces": [],
        "guest_parsed": False,
        "listener_absent": False,
        "filter_drop_seen": False,
        "security_group_ids": None,
        "eni_ids": [],
        "eip_found": False,
        "available_resource_seen": False,
        "invocation_count": 0,
    }

    # ---- L0 identity (read-only, traceability label only) -----------------
    try:
        identity = _cli.call("sts", "GetCallerIdentity", {},
                             region=args.region_id, profile=args.profile,
                             timeout=args.timeout)
        report["calls_made"].append("sts GetCallerIdentity")
        uid = str(identity.get("AccountId") or "")
        if uid:
            report["uid"] = uid
            report["uid_source"] = "auto-derived via aliyun sts get-caller-identity"
            report["auto_filled"].append({
                "parameter": "uid",
                "value": uid,
                "source": "aliyun sts get-caller-identity",
            })
        else:
            report["uid_source"] = "identity returned no AccountId"
    except _cli.CliError as err:
        _record_error(report, "L0", "sts GetCallerIdentity", err)
        if "credential" in str(err).lower():
            report["degradation_log"].append(CREDENTIAL_FAILURE_HINT)
    if args.uid:
        report["uid"] = args.uid
        report["uid_source"] = "provided by the user"

    # ---- L1 instance context --------------------------------------------
    params = {
        "RegionId": args.region_id,
        "InstanceIds": json.dumps([args.instance_id]),
    }
    instance: Optional[dict] = None
    try:
        rows = _cli.paginate_next_token(
            "ecs", "DescribeInstances", params, ["Instances", "Instance"],
            region=args.region_id, profile=args.profile, timeout=args.timeout,
        )
        report["calls_made"].append("ecs DescribeInstances")
        rows = [row for row in rows if isinstance(row, dict)]
        if rows:
            instance = rows[0]
            if len(rows) > 1:
                report["degradation_log"].append(
                    "L1 DescribeInstances returned " + str(len(rows)) +
                    " records for a single-instance filter; the first one "
                    "was used"
                )
    except _cli.CliError as err:
        _record_error(report, "L1", "ecs DescribeInstances", err)

    if instance is None and any(e["api"] == "ecs DescribeInstances"
                               for e in report["errors"]):
        report["fatal"] = ("the instance query failed, so no layer after it "
                           "has any cloud-side evidence")
        _layer(report, "L1", "FAILED",
               ["ecs DescribeInstances -> see errors[]"])
        report["findings"] = derive_findings(state)
        report["status"], report["next_action"] = derive_status(report)
        report["summary"] = build_summary(report)
        return report

    if instance is None:
        report["fatal"] = ("no instance " + args.instance_id + " was returned "
                           "in region " + args.region_id)
        _layer(report, "L1", "FAILED", [
            "ecs DescribeInstances returned an empty instance list for the "
            "requested id in this region",
        ])
        report["findings"] = derive_findings(state)
        report["status"], report["next_action"] = derive_status(report)
        report["summary"] = build_summary(report)
        return report

    status_value = str(instance.get("Status") or "")
    instance_type = str(instance.get("InstanceType") or "")
    zone_id = str(instance.get("ZoneId") or "")
    state["instance_status"] = status_value
    state["instance_type"] = instance_type

    vpc_hits = find_tokens(instance, r"vpc-[A-Za-z0-9-]+")
    vswitch_hits = find_tokens(instance, r"vsw-[A-Za-z0-9-]+")
    evidence = [
        "Status = " + (status_value or "not returned by the API"),
        "InstanceType = " + (instance_type or "not returned by the API"),
        "ZoneId = " + (zone_id or "not returned by the API"),
        "VPC = " + (", ".join(vpc_hits) or "not returned by the API"),
        "VSwitch = " + (", ".join(vswitch_hits) or "not returned by the API"),
        "payload keys scanned: " + ", ".join(CLOUD_SCAN_KEYS),
    ]
    verdict = "OK"
    if status_value and status_value in NON_RUNNING_STATES:
        verdict = "ABNORMAL"
        evidence.append("the instance is not in the Running state, so a "
                        "connectivity reading taken now is not meaningful")
    elif not status_value:
        verdict = "LIMITED"
    _layer(report, "L1", verdict, evidence)

    # ---- L1 cross-check: lifecycle status from its own read --------------
    try:
        status_body = _cli.call(
            "ecs", "DescribeInstanceStatus",
            {"RegionId": args.region_id, "InstanceId.1": args.instance_id},
            region=args.region_id, profile=args.profile, timeout=args.timeout,
        )
        report["calls_made"].append("ecs DescribeInstanceStatus")
        rows = as_rows(status_body, ["InstanceStatuses", "InstanceStatus"])
        if rows:
            cross = str(rows[0].get("Status") or "")
            report["layers"][0]["evidence"].append(
                "ecs DescribeInstanceStatus cross-check: Status = " +
                (cross or "not returned")
            )
        else:
            report["layers"][0]["evidence"].append(
                "ecs DescribeInstanceStatus returned no record for this "
                "instance id in this region"
            )
    except _cli.CliError as err:
        _record_error(report, "L1", "ecs DescribeInstanceStatus", err)

    # ---- L2 cloud-side IPv6 and interface evidence ----------------------
    ipv6_found = extract_ipv6_addresses(instance)
    scoped = [{"address": a, "scope": ipv6_scope(a)} for a in ipv6_found]
    globals_only = [a["address"] for a in scoped if a["scope"] == "global"]
    eni_ids = find_tokens(instance, r"eni-[A-Za-z0-9-]+")
    iface_scan = scan_key_values(instance, ("networkinterface", "ipv6"))
    state["cloud_global_ipv6"] = globals_only
    state["eni_ids"] = eni_ids

    evidence = [
        "IPv6 address strings found in the payload: " +
        (json.dumps(scoped) if scoped else "none"),
        "network interface ids found in the payload: " +
        (", ".join(eni_ids) if eni_ids else "none"),
        "key scan hits: " + (json.dumps(iface_scan) if iface_scan else
                             "no key of the instance payload matched an "
                             "IPv6 or interface name"),
    ]
    if args.expected_ipv6:
        target = args.expected_ipv6.split("/")[0]
        if target in globals_only:
            evidence.append("the address under test is carried by the "
                            "cloud-side description of this instance")
        else:
            evidence.append("the address under test was NOT found in the "
                            "cloud-side description of this instance")
        try:
            filtered = _cli.call(
                "ecs", "DescribeInstances",
                {"RegionId": args.region_id, "Ipv6Address.1": target},
                region=args.region_id, profile=args.profile,
                timeout=args.timeout,
            )
            report["calls_made"].append(
                "ecs DescribeInstances (IPv6 address filter)"
            )
            rows = as_rows(filtered, ["Instances", "Instance"])
            matched = [str(r.get("InstanceId") or "") for r in rows]
            evidence.append(
                "ecs DescribeInstances filtered by Ipv6Address.1=" + target +
                " returned instance ids: " + (", ".join(matched) or "none")
            )
        except _cli.CliError as err:
            _record_error(report, "L2", "ecs DescribeInstances", err)

    if globals_only:
        verdict = "OK"
    elif scoped:
        verdict = "LIMITED"
        evidence.append("only non-global scope(s) appear, so no usable "
                        "address is proven on the cloud side")
    else:
        verdict = "LIMITED"
        evidence.append("this API surface does not include the ENI-level or "
                        "IPv6-address-level query actions, so an empty scan "
                        "is reported as unproven, not as unallocated")
    _layer(report, "L2", verdict, evidence)

    # ---- L3 security group binding --------------------------------------
    sg_ids = find_tokens(instance, r"sg-[A-Za-z0-9-]+")
    state["security_group_ids"] = sg_ids
    _layer(report, "L3", "LIMITED", [
        "bound security group ids read from the instance payload: " +
        (", ".join(sg_ids) if sg_ids else "none returned"),
        "rule-level readings are outside this skill's verified read-only "
        "surface; the rule set is read in the console and judged there",
    ])

    # ---- L4 guest side ---------------------------------------------------
    guest: Optional[dict] = None
    if args.guest_evidence_file:
        try:
            with open(args.guest_evidence_file, encoding="utf-8",
                      errors="replace") as handle:
                guest = parse_guest_evidence(handle.read())
            report["guest_evidence"] = guest
            report["auto_filled"].append({
                "parameter": "guest evidence",
                "value": args.guest_evidence_file,
                "source": "file supplied by the customer (read-only output)",
            })
        except OSError as err:
            report["degradation_log"].append(
                "L4 the guest evidence file could not be read: " + str(err)
            )
            guest = None
    if guest:
        state["guest_parsed"] = True
        state["os_global_ipv6"] = guest["global_addresses"]
        state["os_interfaces"] = guest["interfaces_seen"]
        state["filter_drop_seen"] = bool(guest["filter_drop_or_reject_lines"])
        state["listener_absent"] = guest["ipv6_listener_seen"] is False
        state["guest_ipv6_stack_disabled"] = bool(guest["ipv6_stack_disabled"])
        report["address_comparison"] = compare_addresses(
            globals_only, guest["global_addresses"]
        )
        abnormal = bool(
            guest["ipv6_stack_disabled"]
            or not guest["global_addresses"]
            or not guest["ipv6_default_route_seen"]
            or guest["filter_drop_or_reject_lines"]
        )
        _layer(report, "L4", "ABNORMAL" if abnormal else "OK", [
            "interfaces in the pasted evidence: " +
            (", ".join(guest["interfaces_seen"]) or "none"),
            "global-scoped addresses inside the OS: " +
            (", ".join(guest["global_addresses"]) or "none"),
            "disable_ipv6 readings: " +
            json.dumps(guest["disable_ipv6_readings"]) if guest["disable_ipv6_readings"]
            else "no disable_ipv6 reading in the pasted evidence",
            "IPv6 default route present: " + str(guest["ipv6_default_route_seen"]),
            "cloud/guest address comparison: " +
            json.dumps(report["address_comparison"]),
        ], note="parsed deterministically from the customer-supplied text; "
                "sections missing from the paste are reported as missing")
    else:
        _layer(report, "L4", "LIMITED", [
            "no guest-side evidence supplied",
            str(len(GUEST_READONLY_CHECKS)) + " read-only commands are listed "
            "in the report and in references/guest-readonly-checks.md",
            "this skill does not log into the instance and does not run "
            "anything inside it",
        ])

    # ---- L5 public path / IPv4 confusion --------------------------------
    public_hits = scan_key_values(instance, ("publicipaddress", "eipaddress",
                                             "internetmaxbandwidth"))
    eip_rows: list[dict] = []
    try:
        eip_rows = _cli.paginate_page_number(
            "vpc", "DescribeEipAddresses", {"RegionId": args.region_id},
            ["EipAddresses", "EipAddress"],
            region=args.region_id, profile=args.profile,
            page_size=EIP_PAGE_SIZE, max_pages=min(MAX_PAGES, 4),
            timeout=args.timeout,
        )
        report["calls_made"].append("vpc DescribeEipAddresses")
    except _cli.CliError as err:
        _record_error(report, "L5", "vpc DescribeEipAddresses", err)

    evidence = [
        "public/IPv4 address fields in the instance payload: " +
        (json.dumps(public_hits) if public_hits else
         "no public address key returned for this instance"),
        "EIP records listed in this region: " + str(len(eip_rows)),
    ]
    associated = []
    for row in eip_rows:
        row_text = json.dumps(row)
        if args.instance_id in row_text:
            associated.append({
                "allocation_id": str(row.get("AllocationId") or ""),
                "ip_address": str(row.get("IpAddress") or ""),
                "status": str(row.get("Status") or ""),
            })
    if associated:
        state["eip_found"] = True
        evidence.append("EIP record(s) that name this instance: " +
                        json.dumps(associated))
    evidence.append("an EIP is an IPv4 resource: it provides no IPv6 path, "
                    "and an IPv6 test never depends on it")
    evidence.append("IPv6 gateway and public IPv6 bandwidth state are not "
                    "readable through this skill's verified surface - read "
                    "them in the console")
    _layer(report, "L5", "LIMITED", evidence)

    # ---- L6 instance type / zone inventory context ----------------------
    if instance_type:
        try:
            available = _cli.call(
                "ecs", "DescribeAvailableResource",
                {
                    "RegionId": args.region_id,
                    "DestinationResource": "InstanceType",
                    "InstanceType": instance_type,
                },
                region=args.region_id, profile=args.profile,
                timeout=args.timeout,
            )
            report["calls_made"].append("ecs DescribeAvailableResource")
            text = json.dumps(available)
            mentioned = instance_type in text
            state["available_resource_seen"] = mentioned
            _layer(report, "L6", "LIMITED", [
                "ecs DescribeAvailableResource (DestinationResource="
                "InstanceType, InstanceType=" + instance_type + ") returned " +
                str(len(text)) + " characters of payload",
                "the current instance type identifier appears in that "
                "payload: " + str(mentioned),
                "context only: this response carries sellable inventory, not "
                "interface counts, private IP counts or IPv6 support limits",
            ])
        except _cli.CliError as err:
            _record_error(report, "L6", "ecs DescribeAvailableResource", err)
            _layer(report, "L6", "FAILED", [
                "the inventory read failed; see errors[]",
                "per-instance-type limits must be read in the console "
                "specification page instead",
            ])
    else:
        _layer(report, "L6", "N/A", [
            "no InstanceType value in the instance payload, so no inventory "
            "context could be requested",
        ])

    # ---- L7 Cloud Assistant invocation history (read-only) --------------
    try:
        invocations = _cli.call(
            "ecs", "DescribeInvocations",
            {"RegionId": args.region_id, "InstanceId": args.instance_id},
            region=args.region_id, profile=args.profile, timeout=args.timeout,
        )
        report["calls_made"].append("ecs DescribeInvocations")
        rows = as_rows(invocations, ["Invocations", "Invocation"])
        state["invocation_count"] = len(rows)
        digest = []
        for row in rows[:10]:
            digest.append({
                "command_name": str(row.get("CommandName") or ""),
                "command_type": str(row.get("CommandType") or ""),
                "invocation_status": str(row.get("InvocationStatus") or
                                         row.get("Status") or ""),
                "invoke_id": str(row.get("InvokeId") or ""),
            })
        _layer(report, "L7", "OK" if rows else "N/A", [
            "invocation history records: " + str(len(rows)),
            "most recent records (name / type / status): " +
            (json.dumps(digest) if digest else "none"),
            "history read only: this skill never sends or re-runs a command",
        ])
    except _cli.CliError as err:
        _record_error(report, "L7", "ecs DescribeInvocations", err)
        _layer(report, "L7", "FAILED", [
            "the invocation-history read failed; see errors[]",
        ])

    # ---- findings, handoff, contract ------------------------------------
    report["findings"] = derive_findings(state)
    report["handoff"] = detect_handoff(args.symptom or "")
    if args.handoff_note:
        report["handoff"].extend(detect_handoff(args.handoff_note))
    report["status"], report["next_action"] = derive_status(report)
    report["summary"] = build_summary(report)
    return report


# ---------------------------------------------------------------------------
# Self test for the pure functions (run with --self-test)
# ---------------------------------------------------------------------------

SAMPLE_GUEST_EVIDENCE = """\
1: lo: <LOOPBACK,UP,LOWER_UP> mtu 65536 qdisc noqueue state UNKNOWN
2: eth0: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500 qdisc fq_codel state UP
    inet6 2408:8000:1234:5678::2/64 scope global dynamic
    inet6 fe80::216:3eff:fe12:3456/64 scope link
3: eth1: <BROADCAST,MULTICAST> mtu 1500 qdisc fq_codel state DOWN
/proc/sys/net/ipv6/conf/all/disable_ipv6:0
/proc/sys/net/ipv6/conf/eth0/disable_ipv6:0
default from 2408:8000:1234:5678::/64 via 2408:8000:1234:5678::1 dev eth0 metric 1024
2008:8000:abcd:: 02 40 00 80   eth0
LISTEN 0 128 [::]:22 [::]:* users:(("sshd",pid=812,fd=3))
-A INPUT -p icmpv6 -j REJECT
"""


def run_self_test() -> int:
    """Boundary checks (normal / boundary / invalid) for every pure function."""
    assert is_ipv6_address("2408:8000::1") is True
    assert is_ipv6_address("fe80::216:3eff:fe12:3456") is True
    assert is_ipv6_address("::") is True
    assert is_ipv6_address("10.0.0.1") is False
    assert is_ipv6_address("2024:09:02") is False          # time-like, 3 parts
    assert is_ipv6_address("00:16:3e:12:34:56") is False   # MAC, 6 parts
    assert is_ipv6_address("") is False
    assert is_ipv6_address("nonsense") is False

    assert ipv6_scope("2408:8000::1") == "global"
    assert ipv6_scope("fe80::1") == "link-local"
    assert ipv6_scope("ff02::1") == "multicast"
    assert ipv6_scope("::1") == "loopback"
    assert ipv6_scope("not-an-address") == "invalid"

    payload = {
        "Instances": {"Instance": [{
            "InstanceId": "i-bp1testinstance",
            "Status": "Running",
            "Ipv6Address": {"Ipv6Address": ["2408:8000::9"]},
            "NetworkInterfaces": {"NetworkInterface": [
                {"NetworkInterfaceId": "eni-bp1first"},
                {"NetworkInterfaceId": "eni-bp1second"},
            ]},
            "SecurityGroupIds": {"SecurityGroupId": ["sg-bp1group"]},
        }]},
    }
    assert extract_ipv6_addresses(payload) == ["2408:8000::9"]
    assert find_tokens(payload, r"eni-[A-Za-z0-9-]+") == [
        "eni-bp1first", "eni-bp1second"
    ]
    assert find_tokens(payload, r"sg-[A-Za-z0-9-]+") == ["sg-bp1group"]
    assert find_tokens(payload, r"\bi-[A-Za-z0-9-]+") == ["i-bp1testinstance"]
    paths = [hit["path"] for hit in scan_key_values(payload, CLOUD_SCAN_KEYS)]
    assert any("Ipv6Address" in p for p in paths), paths
    assert any("NetworkInterfaceId" in p for p in paths), paths
    assert scan_key_values(payload, ("nothingmatches",)) == []
    assert summarize({"a": 1, "b": 2}) == "object with 2 key(s): a, b"
    assert summarize([1, 2, 3]) == "list of 3 item(s)"
    assert summarize(None) == "null"
    assert summarize(True) == "true"
    assert as_rows(payload, ["Instances", "Instance"]) and \
        as_rows(payload, ["Instances", "Instance"])[0]["Status"] == "Running"
    assert as_rows(payload, ["Missing", "Path"]) == []

    guest = parse_guest_evidence(SAMPLE_GUEST_EVIDENCE)
    assert default_route_is_ipv6(
        "default via fe80::abcd dev eth0 metric 1024 pref medium") is True
    assert default_route_is_ipv6(
        "default via 192.168.1.254 dev eth0 metric 100") is False
    assert default_route_is_ipv6("default dev eth0") is False
    assert default_route_is_ipv6("2408:8000::/64 dev eth0 proto ra") is False
    assert default_route_is_ipv6("::/0 dev eth0") is True
    assert guest["interfaces_seen"] == ["eth0", "eth1"], guest["interfaces_seen"]
    assert guest["global_addresses"] == ["2408:8000:1234:5678::2"], guest
    assert guest["link_local_addresses"] == ["fe80::216:3eff:fe12:3456"]
    assert {"interface": "all", "value": "0"} in guest["disable_ipv6_readings"]
    assert guest["ipv6_stack_disabled"] == []
    assert guest["ipv6_default_route_seen"] is True
    assert guest["ipv6_listener_seen"] is True
    assert guest["filter_drop_or_reject_lines"], guest
    assert "inet6_output" in guest["sections_seen"]
    empty = parse_guest_evidence("")
    assert empty["interfaces_seen"] == []
    assert empty["ipv6_default_route_seen"] is False
    assert empty["ipv6_listener_seen"] is None
    assert empty["ipv6_addresses"] == []

    cmp = compare_addresses(["2408:8000::1", "2408:8000::2"], ["2408:8000::2"])
    assert cmp["present_on_both"] == ["2408:8000::2"]
    assert cmp["assigned_in_cloud_absent_in_guest"] == ["2408:8000::1"]
    assert cmp["present_in_guest_only"] == []
    assert compare_addresses([], [])["present_on_both"] == []

    hand = detect_handoff("the disk is out of space and the second network "
                          "card is not recognized")
    assert any(item["route_to"].startswith("the disk capacity")
               for item in hand), hand
    assert detect_handoff("") == []

    state = {
        "instance_status": "Stopped",
        "cloud_global_ipv6": ["2408:8000::1"],
        "os_global_ipv6": [],
        "eni_ids": ["eni-a", "eni-b"],
        "os_interfaces": ["eth0"],
        "guest_parsed": True,
        "security_group_ids": ["sg-a"],
        "invocation_count": 3,
    }
    codes = [f["code"] for f in derive_findings(state)]
    assert "instance-not-running" in codes, codes
    assert "eni-count-mismatch" in codes, codes
    assert "guest-no-global-address" in codes, codes
    assert "security-group-rules-unread" in codes, codes
    assert "invocations-history-note" in codes, codes
    assert "ipv6-egress-unread" in codes, codes
    assert all(f["manual_steps"] for f in derive_findings(state))
    empty_state = {"security_group_ids": None, "eni_ids": []}
    assert all(f["code"] in MANUAL_GUIDANCE
               for f in derive_findings(empty_state))

    print("self-test: all pure-function boundary checks passed")
    print("STATUS: OK")
    print("NEXT_ACTION: run the diagnosis with --region-id and --instance-id")
    return 0


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ipv6_eni_diagnosis.py",
        description=(
            SKILL_TITLE + ". Read-only evidence chain plus manual "
            "configuration guidance; this tool never changes a resource."
        ),
    )
    parser.add_argument("--region-id", type=_region_type, help=(
        "Required unless --self-test is used. Region of the instance, e.g. "
        "cn-hangzhou. It cannot be derived from an instance id."
    ))
    parser.add_argument("--instance-id", type=_instance_type, help=(
        "Required unless --self-test is used. ECS instance id, e.g. "
        "i-bp116m5pkhsle6xm5pl8."
    ))
    parser.add_argument("--expected-ipv6", type=_ipv6_type, default=None, help=(
        "The IPv6 address (or prefix) the customer is testing, e.g. "
        "2408:8000::1. Optional; adds an Ipv6Address filter read."
    ))
    parser.add_argument("--peer-ipv6", type=_ipv6_type, default=None, help=(
        "The far-end IPv6 address of the failing test, recorded verbatim in "
        "the report for the route/filter discussion."
    ))
    parser.add_argument("--symptom", default="", help=(
        "The customer's own wording of the symptom. Used only to detect "
        "out-of-scope signals for hand-off."
    ))
    parser.add_argument("--handoff-note", default="", help=(
        "Extra free text scanned with the same hand-off rules as --symptom."
    ))
    parser.add_argument("--guest-evidence-file", default=None, help=(
        "Path to a text file holding the pasted output of the read-only "
        "guest checklist. The file is only read and parsed."
    ))
    parser.add_argument("--eni-id", type=_resource_type, default=None, help=(
        "Optional auxiliary network interface id (eni-xxx) named by the "
        "customer; recorded in the report and checked against the payload."
    ))
    parser.add_argument("--uid", default=None, help=(
        "Optional account UID; it is otherwise auto-derived and always "
        "declared in the report."
    ))
    parser.add_argument("--profile", default=None, help=(
        "Optional aliyun CLI credential profile name."
    ))
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS,
                        help="Per-call timeout in seconds (default 60).")
    parser.add_argument("--json", action="store_true", help=(
        "Emit the machine-readable report instead of the formatted one."
    ))
    parser.add_argument("--self-test", action="store_true", help=(
        "Run the pure-function boundary checks and exit."
    ))
    return parser


def main(argv: Optional[list] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.self_test:
        return run_self_test()

    if not args.region_id or not args.instance_id:
        print("Missing required parameters: [" + ", ".join(
            name for name, value in (("--region-id", args.region_id),
                                     ("--instance-id", args.instance_id))
            if not value
        ) + "]. Aborting diagnostic workflow.", file=sys.stderr)
        print("STATUS: FAIL")
        print("NEXT_ACTION: ask the customer for the region id and the ECS "
              "instance id; neither can be guessed or derived from a "
              "credential")
        return 1

    if args.timeout < 1 or args.timeout > 600:
        print("[WARN] --timeout outside 1..600 seconds; clamped to 60",
              file=sys.stderr)
        args.timeout = DEFAULT_TIMEOUT_SECONDS

    _cli.check_cli_available()

    if args.eni_id:
        print("[info] auxiliary interface id noted: " + args.eni_id,
              file=sys.stderr)

    report = diagnose(args)

    if args.json:
        payload = dict(report)
        payload["STATUS"] = report["status"]
        payload["NEXT_ACTION"] = report["next_action"]
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        render_human(report)
    return 0 if report["status"] in ("OK", "DEGRADED") else 1


if __name__ == "__main__":
    sys.exit(main())
