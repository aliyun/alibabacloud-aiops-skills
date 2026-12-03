#!/usr/bin/env python3
"""
openapi_error_triage.py -- Offline triage of an API-flavoured failure
=====================================================================
Why this script calls nothing
-----------------------------
In this tier most tickets that mention "the API fails" are about the
customer's own business API, not an Alibaba Cloud OpenAPI call. Sending a cloud
request would answer the wrong question, so this entry point is deliberately
offline: it classifies the wording, attributes a known error code, states the
endpoint / parameter mechanism that explains it, and assembles the evidence
pack a human or a support ticket needs. Cloud facts come from
``collect_integration_context.py`` instead.

SECURITY: no network access at all, no credential handling, no customer
password is ever requested (the report explicitly warns against pasting panel
or server credentials into a ticket).

Usage (one command per line, shown indented for readability):
  python3 scripts/openapi_error_triage.py --error-code NotEnoughBalance
  python3 scripts/openapi_error_triage.py --os-type linux --json
      --text "the mini program calls my api and reports ERR_CONNECTION_CLOSED"
      --request-id 473469C7-AA6F-4DC5-B3DB-A3DC0DE3C83E
  python3 scripts/openapi_error_triage.py --error-code InvalidOperation.Conflict
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Optional

from _constants import (
    ALIYUN_HOST_MARKERS,
    EVIDENCE_COMMANDS_LINUX,
    EVIDENCE_COMMANDS_WINDOWS,
    ERROR_TABLE,
    find_error_entry,
    looks_like_openapi_request_id,
    match_handoff,
)

# Wording that only ever appears on the customer's own application layer.
# Customer reports arrive in several languages; translate the wording into
# these English categories before passing it in, so this table stays ASCII.
SELF_API_MARKERS = (
    "my api", "our api", "the interface", "mini program", "webservice",
    "web service", "postman", "php", "java program", "python script",
    "net::", "err_connection", "err_name",
    "connection closed", "connection reset", "handshake", "curl ",
    "timeout", "timed out", "404", "403", "502", "500",
)

# Wording that only ever appears on an Alibaba Cloud OpenAPI / SDK response.
CLOUD_API_MARKERS = (
    "requestid", "request id", "aliyuncs.com", "openapi", "sdk",
    "endpoint", "regionid", "accesskey", "throttling", "popcode",
    "cloud assistant", "x-acs-request-id", "product code",
)


def classify_channel(text: str, request_id: str, endpoint: str) -> dict:
    """Decide whose API the failure belongs to: the cloud's or the customer's.

    Pure function over the supplied wording. A well-formed RequestId or an
    ``aliyuncs.com`` host is decisive evidence for the OpenAPI side; their
    absence is not proof, so the verdict carries its confidence.
    """
    haystack = " ".join([text or "", endpoint or ""]).lower()
    cloud_hits = [token for token in CLOUD_API_MARKERS if token in haystack]
    self_hits = [token for token in SELF_API_MARKERS if token in haystack]
    marker_endpoint = any(
        token in (endpoint or "").lower() or token in haystack
        for token in ALIYUN_HOST_MARKERS
    )

    if request_id and looks_like_openapi_request_id(request_id):
        return {
            "channel": "alibaba-cloud-openapi",
            "confidence": "high",
            "basis": ["the supplied RequestId has the shape of an OpenAPI "
                      "request identifier, which the server issues for a call "
                      "that reached it"],
        }
    if marker_endpoint:
        return {
            "channel": "alibaba-cloud-openapi",
            "confidence": "medium",
            "basis": ["the host in the wording is an Alibaba Cloud service "
                      "endpoint"],
        }
    if cloud_hits and not self_hits:
        return {
            "channel": "alibaba-cloud-openapi",
            "confidence": "low",
            "basis": [f"only OpenAPI vocabulary present ({', '.join(cloud_hits)})"],
        }
    if self_hits and not cloud_hits:
        return {
            "channel": "customer-business-api",
            "confidence": "medium",
            "basis": [f"only application-layer wording present "
                      f"({', '.join(self_hits[:4])})"],
        }
    if self_hits and cloud_hits:
        return {
            "channel": "unclear",
            "confidence": "low",
            "basis": [
                f"cloud vocabulary ({', '.join(cloud_hits[:3])}) mixed with "
                f"application vocabulary ({', '.join(self_hits[:3])})",
                "ask one question: what host does the failing call address, and "
                "is there a RequestId in the response body?",
            ],
        }
    return {
        "channel": "unclear",
        "confidence": "low",
        "basis": ["nothing in the wording identifies whose interface failed"],
    }


def parameter_mechanism(text: str) -> list[str]:
    """Explain the region-parameter trap that produces most 'API rejects me' reports."""
    haystack = (text or "").lower()
    notes: list[str] = []
    if "regionid" in haystack or "regionid".replace("_", "") in haystack.replace("_", ""):
        notes.append(
            "ECS-family RPC APIs require the region as an explicit request "
            "parameter; omitting it, or letting the CLI default region win, is "
            "reported as an endpoint or parameter fault, not as 'wrong region'"
        )
    if any(token in haystack for token in ("oss", "bucket", "endpoint")):
        notes.append(
            "OSS addresses the region inside the endpoint host, so an OSS call "
            "has no region parameter to add; a duplicated or mistyped bucket "
            "segment in that host is what makes the request fail or never "
            "resolve"
        )
    if "cli" in haystack or "--" in (text or ""):
        notes.append(
            "the parameter flag of a CLI call must match the API parameter name "
            "of that product; a differently-cased variant is parsed as an "
            "unknown or missing parameter and can surface as an endpoint-level "
            "error"
        )
    return notes


def build_evidence_pack(channel: str, os_type: str, has_ticket: bool) -> list[str]:
    """What to collect before a human or a support ticket takes over."""
    pack = list(
        EVIDENCE_COMMANDS_WINDOWS if os_type == "windows" else EVIDENCE_COMMANDS_LINUX
    )
    if channel == "customer-business-api":
        pack = [
            "the exact error text and HTTP status, plus the response headers of "
            "one failing request (the Server header names the component that "
            "answered)",
            "the same request replayed from a browser, from curl and from the "
            "customer's own server: which of the three fail is the finding",
            "the egress address the far side sees, so a counterparty whitelist "
            "can be compared against it",
            "the domain's current resolution and, for a mainland-facing service, "
            "its filing state",
        ] + pack
    if has_ticket:
        pack.append(
            "the RequestId of at least one failing call: it lets the product "
            "side pull the exact server-side record"
        )
    return pack


def triage(args: argparse.Namespace) -> dict[str, Any]:
    """Produce the whole triage verdict for one failure report."""
    combined = " ".join(
        part for part in (args.text, args.error_code, args.error_message) if part
    )
    entry = find_error_entry(args.error_code or "") or find_error_entry(args.text or "")
    channel = classify_channel(combined, args.request_id or "", args.endpoint or "")
    handoff_rule = match_handoff(combined)

    findings: list[str] = []
    suggestions: list[str] = []

    if entry:
        findings.append(
            f"matched known error: {entry['code']} -> {entry['cause']} "
            f"(evidence basis: {entry['confidence']})"
        )
        suggestions.append(f"check first: {entry['check_first']}")
        suggestions.append(f"next step: {entry['next_step']}")
        if entry["handoff"] not in ("none",):
            suggestions.append(f"boundary: {entry['handoff']}")
    else:
        findings.append(
            "no entry in this skill's known-error table matches the wording, so "
            "no cause may be asserted; the classification below is the only "
            "conclusion the evidence supports"
        )
        suggestions.append(
            "capture the verbatim error text and one RequestId, then escalate "
            "with the evidence pack instead of guessing a cause"
        )

    if channel["channel"] == "customer-business-api":
        findings.append(
            "the failing interface is the customer's own application endpoint, "
            "not an Alibaba Cloud OpenAPI call: cloud-side reads cannot see it "
            "and this skill will not pretend to diagnose it"
        )
        suggestions.append(
            "route: reachability, web-server or application layer first inside "
            "the guest, counterparty blocking second, network quality across "
            "borders last"
        )
    elif channel["channel"] == "alibaba-cloud-openapi":
        findings.append(
            "the failure is on the OpenAPI channel, so the parameter and "
            "endpoint mechanism applies before any resource-level conclusion"
        )
        for note in parameter_mechanism(combined):
            findings.append(note)
    else:
        findings.append(
            "channel unresolved; the single question that settles it is what "
            "host the failing call addressed"
        )

    if handoff_rule:
        findings.append(
            f"the wording also carries a symptom owned elsewhere -> {handoff_rule['target']}"
        )

    degraded = entry is None or channel["confidence"] == "low"
    return {
        "inputs": {
            "error_code": args.error_code or None,
            "endpoint": args.endpoint or None,
            "request_id_present": bool(args.request_id),
            "product_hint": args.product or None,
            "guest_os_assumed": args.os_type,
        },
        "channel": channel,
        "known_error": entry,
        "handoff_suggested": handoff_rule["target"] if handoff_rule else None,
        "handoff_note": handoff_rule["note"] if handoff_rule else None,
        "evidence_pack": build_evidence_pack(
            channel["channel"], args.os_type, bool(args.request_id)
        ),
        "summary": {
            "what_was_checked": (
                "offline classification of the supplied wording against this "
                "skill's known-error table and channel rules"
            ),
            "key_findings": findings,
            "suggestions": suggestions + [
                "credentials: never ask the customer for a panel, server or "
                "database password, and never let one stand in a ticket log",
                "if a containment or clean-up step is needed, it is a manual "
                "console action taken after a snapshot exists",
            ],
        },
        "known_error_count": len(ERROR_TABLE),
        "status": "DEGRADED" if degraded else "OK",
        "next_action": (
            "collect the evidence pack above and state only what it shows"
            if degraded else
            "answer from the matched error entry, quoting its cause and the "
            "first check verbatim"
        ),
    }


def print_text(report: dict[str, Any]) -> None:
    print("=" * 72)
    print("API failure triage (offline classification)")
    print("=" * 72)
    channel = report["channel"]
    print(f"  Channel      : {channel['channel']}  (confidence: "
          f"{channel['confidence']})")
    for basis in channel["basis"]:
        print(f"    - {basis}")
    if report["known_error"]:
        entry = report["known_error"]
        print(f"  Known error  : {entry['code']}")
        print(f"    cause      : {entry['cause']}")
        print(f"    check first: {entry['check_first']}")
        print(f"    next step  : {entry['next_step']}")
        print(f"    boundary   : {entry['handoff']}")
    else:
        print("  Known error  : (no match in the built-in table)")
    if report["handoff_suggested"]:
        print(f"  Hand off to  : {report['handoff_suggested']}")
        print(f"    why        : {report['handoff_note']}")
    print("-" * 72)
    print("Evidence pack")
    for item in report["evidence_pack"]:
        print(f"  - {item}")
    print("-" * 72)
    print("Summary")
    print("-------")
    print(report["summary"]["what_was_checked"])
    for line in report["summary"]["key_findings"]:
        print(f"  - {line}")
    for line in report["summary"]["suggestions"]:
        print(f"  - {line}")


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Classify an API-flavoured failure offline: whose interface, "
                    "which known error, what to collect next.",
    )
    parser.add_argument("--text", default="",
                        help="Customer wording, verbatim")
    parser.add_argument("--error-code", default="",
                        help="Error code as printed by the failing call")
    parser.add_argument("--error-message", default="",
                        help="Message text that came with the code")
    parser.add_argument("--request-id", default="",
                        help="RequestId from the response, when the customer has one")
    parser.add_argument("--endpoint", default="",
                        help="Host the failing call addressed")
    parser.add_argument("--product", default="",
                        help="Product the customer believes they called")
    parser.add_argument("--os-type", default="linux", choices=("linux", "windows"),
                        help="Guest command family for the evidence pack")
    parser.add_argument("--json", action="store_true", help="JSON output")
    args = parser.parse_args(argv)
    if args.error_message:
        args.text = f"{args.text} {args.error_message}".strip()
    return args


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    if not any((args.text, args.error_code, args.request_id, args.endpoint)):
        print("[ERROR] nothing to classify: supply --text, --error-code, "
              "--endpoint or --request-id", file=sys.stderr)
        print("\nSTATUS: FAIL")
        print("NEXT_ACTION: ask the customer for the verbatim error text, the "
              "host the call addressed and one RequestId")
        return 1

    report = triage(args)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print_text(report)
    print(f"\nSTATUS: {report['status']}")
    print(f"NEXT_ACTION: {report['next_action']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
