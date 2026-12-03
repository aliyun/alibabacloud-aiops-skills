#!/usr/bin/env python3
"""
guest_evidence.py -- Plan a guest-side read-only check (this skill runs nothing)
===============================================================================
Why this script exists
----------------------
A few facts in this tier exist only inside the instance: whether an object
storage mount is really present, which mount options the kernel recorded,
whether a file the application just wrote can be stat'ed, which port the web
service actually listens on, what the guest firewall allows, what the guest
itself reports about a volume. No cloud read returns any of them, so this is the
step where a report either gains evidence or has to state that it cannot.

ABSOLUTE PROHIBITION -- read-only enforcement
---------------------------------------------
This skill holds NO capability to execute anything inside a customer instance
and never acquires one. Its whole API surface is the query-class whitelist in
``_constants.ALLOWED_ACTIONS`` (names beginning with ``Describe`` or ``Get``),
enforced in ``_cli.assert_action_permitted`` before a request leaves the
process. There is therefore no confirmation gate to pass here: there is nothing
this script could do even if the customer agreed to it.

What this script does instead, in two read-only halves:

1. OFFLINE (no network at all): print the built-in checklist of read-only
   inspection commands for the guest's platform family, one at a time, with what
   each command proves. The customer runs it in their own Workbench, VNC or SSH
   session and pastes the output back. The command text is data, not a request:
   nothing assembles, validates or dispatches it.

2. CLOUD READS (query-class only): report whether the Cloud Assistant channel is
   available on that instance -- which decides whether the customer can use the
   console command runner or must use Workbench/VNC -- and list the metadata of
   recent invocations the customer already produced themselves, so an existing
   reading is reused instead of requested twice. Invocation output is never
   fetched (``IncludeOutput`` is not sent); the customer reads their own output
   in the console.

Credentials: none are read, printed, cached or accepted; the ``aliyun`` CLI
default credential chain resolves authentication. No panel, server, database or
console password is ever requested, and the printed preamble tells the customer
not to paste one into a ticket.

Usage:
  python3 scripts/guest_evidence.py --list-checklist --os-type linux
  python3 scripts/guest_evidence.py --check mounts --os-type linux
  python3 scripts/guest_evidence.py --region cn-qingdao \\
      --instance-id i-m5e0bwf05ha3example
  python3 scripts/guest_evidence.py --region cn-qingdao \\
      --instance-id i-m5e0bwf05ha3example --os-type windows --json

Exit codes: 0 = OK or DEGRADED conclusion produced; 1 = no usable conclusion;
2 = argparse usage error.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import sys
from typing import Any, Optional

import _cli
from _constants import (
    GUEST_CHECKLIST_PREAMBLE,
    GUEST_EVIDENCE_RULES,
    INVOCATION_HISTORY_PAGE_SIZE,
    checklist_for,
    checklist_names,
    cloud_assistant_ready,
    get_checklist_entry,
    is_valid_instance_id,
    is_valid_region,
    normalise_os_type,
)


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------

def decode_b64(value: str) -> str:
    """Best-effort decode of a Base64 command content field.

    Cloud Assistant stores the command text Base64-encoded. Decoding is done to
    *read* what the customer already ran, never to run anything: the result is
    printed as text and is not passed to a shell by any code in this skill.
    """
    raw = (value or "").strip()
    if not raw:
        return ""
    try:
        return base64.b64decode(raw + "=" * (-len(raw) % 4)).decode("utf-8", "replace")
    except (binascii.Error, ValueError):
        return raw


assert decode_b64("ZGYgLWg=") == "df -h"
assert decode_b64("") == ""
assert decode_b64("not base64!!") == "not base64!!"


def unwrap_list(body: Any, path: str) -> list:
    """Dig a dotted path out of a response, flattening the wrapped list shape.

    ECS list responses are commonly ``{"Instances": {"Instance": [...]}}``.
    Returns ``[]`` when the path is missing, so a shape change degrades to "no
    rows" instead of raising.
    """
    node = body
    for part in path.split("."):
        if not isinstance(node, dict):
            return []
        node = node.get(part)
    if isinstance(node, dict):
        inner = node.get("Item") or node.get("Invocation") or node.get(
            "InstanceCloudAssistantStatus")
        node = inner if isinstance(inner, list) else []
    return node if isinstance(node, list) else []


assert unwrap_list({"A": {"B": [1, 2]}}, "A.B") == [1, 2]
assert unwrap_list({"A": {"B": {"Item": [3]}}}, "A.B") == [3]
assert unwrap_list({"A": {}}, "A.B") == []
assert unwrap_list(None, "A.B") == []


def summarise_invocation(row: dict) -> dict:
    """Project one invocation row onto the metadata fields worth reporting."""
    if not isinstance(row, dict):
        return {}
    params = row.get("CommandContent") or row.get("Params") or ""
    return {
        "invoke_id": str(row.get("InvokeId", "") or "") or "n/a",
        "command_name": str(row.get("CommandName", "") or "") or "n/a",
        "command_type": str(row.get("Type", "") or row.get("CommandType", "") or "") or "n/a",
        "invoke_status": str(row.get("InvocationStatus", "")
                             or row.get("InvokeStatus", "") or "") or "n/a",
        "creation_time": str(row.get("CreationTime", "") or "") or "n/a",
        "repeat_mode": str(row.get("RepeatMode", "") or "") or "n/a",
        "command_read_back": decode_b64(str(params)),
    }


# ---------------------------------------------------------------------------
# Cloud reads (query-class only)
# ---------------------------------------------------------------------------

def read_assistant_status(region: str, instance_id: str,
                          profile: Optional[str]) -> tuple:
    """Read Cloud Assistant availability for one instance."""
    errors: list = []
    try:
        body = _cli.call(
            "ecs", "DescribeCloudAssistantStatus",
            {"RegionId": region, "InstanceId.1": instance_id,
             "PageSize": INVOCATION_HISTORY_PAGE_SIZE},
            region=region, profile=profile,
        )
    except _cli.ActionNotPermitted as err:
        return [], [f"blocked by the skill API whitelist: {err}"]
    except _cli.CliError as err:
        errors.append(f"DescribeCloudAssistantStatus failed: {err}")
        return [], errors
    rows = unwrap_list(body, "InstanceCloudAssistantStatusSet.InstanceCloudAssistantStatus")
    if not rows:
        errors.append("DescribeCloudAssistantStatus returned no row for "
                      f"{instance_id}: channel availability unknown")
    return rows, errors


def read_invocation_history(region: str, instance_id: str,
                            profile: Optional[str]) -> tuple:
    """List metadata of recent Cloud Assistant invocations on one instance.

    Only metadata is read. ``IncludeOutput`` is deliberately never sent: the
    result of a command belongs to the customer and is read by them in the
    console, not pulled into this report.
    """
    errors: list = []
    try:
        body = _cli.call(
            "ecs", "DescribeInvocations",
            {"RegionId": region, "InstanceId": instance_id,
             "PageNumber": 1, "PageSize": INVOCATION_HISTORY_PAGE_SIZE},
            region=region, profile=profile,
        )
    except _cli.ActionNotPermitted as err:
        return [], [f"blocked by the skill API whitelist: {err}"]
    except _cli.CliError as err:
        errors.append(f"DescribeInvocations failed: {err}")
        return [], errors
    rows = unwrap_list(body, "Invocations.Invocation")
    return [summarise_invocation(row) for row in rows if isinstance(row, dict)], errors


# ---------------------------------------------------------------------------
# Report assembly
# ---------------------------------------------------------------------------

def _rendered(entries: list) -> list:
    """Checklist entries as printed rows, with the path placeholder opened up."""
    return [
        {
            "name": entry["name"],
            "command": entry["command"].replace("{path}", "<path>"),
            "takes_path": bool(entry.get("path_arg")),
            "purpose": entry["shows"],
        }
        for entry in entries
    ]


def build_report(args: argparse.Namespace) -> dict:
    """Assemble the checklist plus, when an instance was named, the channel facts."""
    errors: list = []
    os_type = normalise_os_type(args.os_type)
    entries = checklist_for(os_type)
    if args.check:
        try:
            entries = [get_checklist_entry(args.check, os_type)]
        except KeyError as err:
            return {
                "mode": "guest-evidence-checklist",
                "status": "FAIL",
                "errors": [str(err)],
                "checklist": [],
                "next_action": ("rerun with --list-checklist to see the "
                                "available read-only entries"),
            }

    report: dict = {
        "mode": "guest-evidence-checklist",
        "os_type": os_type,
        "executed_by_this_skill": False,
        "preamble": GUEST_CHECKLIST_PREAMBLE.format(
            instance_id=args.instance_id or "<the instance under discussion>",
            region_id=args.region or "<region>",
            os_type=os_type,
        ),
        "rules": list(GUEST_EVIDENCE_RULES),
        "checklist": _rendered(entries),
        "available_entries": checklist_names(os_type),
        "cloud_assistant": None,
        "invocation_history": None,
    }

    if not (args.region and args.instance_id):
        report["status"] = "OK"
        report["next_action"] = (
            "give the customer ONE command from the checklist with its purpose, "
            "ask them to paste the output, and state which conclusion is "
            "unavailable until that reading arrives"
        )
        return report

    _cli.check_cli_available()
    rows, status_errors = read_assistant_status(args.region, args.instance_id,
                                                args.profile)
    errors.extend(status_errors)
    if rows:
        row = rows[0]
        report["cloud_assistant"] = {
            "instance_id": str(row.get("InstanceId", args.instance_id)),
            "ready": cloud_assistant_ready(row),
            "version": str(row.get("CloudAssistantVersion", "") or "") or "n/a",
            "os_type_reported": str(row.get("OSType", "") or "") or "n/a",
            "session_manager": str(row.get("SupportSessionManager", "") or "") or "n/a",
        }
        # A guest whose own OS family differs from the assumed one changes which
        # checklist applies; surface that instead of silently using the wrong one.
        reported = normalise_os_type(str(row.get("OSType", "") or ""))
        if str(row.get("OSType", "") or "") and reported != os_type:
            report["os_type_mismatch"] = (
                f"the instance reports OS type {row.get('OSType')!r}, so the "
                f"{reported} checklist applies, not the {os_type} one"
            )
            report["checklist"] = _rendered(checklist_for(reported))
            report["os_type"] = reported
    else:
        report["cloud_assistant"] = {"ready": None,
                                     "reason": "no status row returned"}

    history, history_errors = read_invocation_history(args.region,
                                                      args.instance_id,
                                                      args.profile)
    errors.extend(history_errors)
    report["invocation_history"] = history

    assistant = report["cloud_assistant"]
    if assistant.get("ready") is None:
        channel = ("Cloud Assistant availability could not be read, so use "
                   "Workbench or VNC and paste the output")
    elif assistant["ready"]:
        channel = ("Cloud Assistant is available on this instance, so the "
                   "customer can run one read-only checklist command through the "
                   "console command runner and read its output there")
    else:
        channel = ("Cloud Assistant is not ready on this instance, so the "
                   "customer must use Workbench or VNC and paste the output")

    report["errors"] = errors
    report["status"] = "DEGRADED" if errors else "OK"
    report["summary"] = {
        "key_findings": [
            f"checklist family: {report['os_type']} "
            f"({len(report['checklist'])} read-only entries)",
            channel,
            (f"{len(history)} recent invocation record(s) found; output is read "
             "by the customer in the console, never fetched here")
            if history else
            "no previous invocation record on this instance: reuse nothing and "
            "ask for one fresh reading",
            "this skill executed nothing inside the instance and cannot",
        ],
        "suggestions": [
            "Print ONE checklist entry at a time with its purpose; never the whole list at once.",
            "When the reading arrives, restate it verbatim before drawing any conclusion from it.",
            "If the reading cannot be obtained, mark the dependent conclusion unavailable.",
        ],
    }
    report["next_action"] = (
        "hand the customer the single checklist command that answers the open "
        "question, then combine their pasted output with the cloud facts from "
        "collect_integration_context.py before stating a conclusion"
    )
    return report


def print_text(report: dict) -> None:
    """Human-readable rendering of the same facts the JSON mode carries."""
    if "preamble" not in report:
        # Lookup-failure path: only the errors and the next action are meaningful.
        print("=" * 72)
        print("Guest evidence checklist - lookup failed")
        print("=" * 72)
        for err in report.get("errors", []):
            print(f"  [ERROR] {err}")
        return
    print("=" * 72)
    print("Guest evidence checklist (read-only; run by the customer, not by this skill)")
    print("=" * 72)
    print(report["preamble"])
    print("-" * 72)
    for entry in report["checklist"]:
        marker = "  (needs one path)" if entry["takes_path"] else ""
        print(f"  [{entry['name']}] {entry['command']}{marker}")
        print(f"      shows: {entry['purpose']}")
    print("-" * 72)
    print("Rules this skill follows for guest facts")
    print("----------------------------------------")
    for rule in report["rules"]:
        print(f"  - {rule}")

    assistant = report.get("cloud_assistant")
    if assistant:
        print("-" * 72)
        print("Cloud Assistant channel (read from the cloud, query-class)")
        if assistant.get("ready") is None:
            print("  availability : not returned by the read")
        else:
            print(f"  availability : {'ready' if assistant['ready'] else 'NOT ready'}")
            print(f"  agent version: {assistant.get('version', 'n/a')}")
            print(f"  OS reported  : {assistant.get('os_type_reported', 'n/a')}")
            print(f"  session mgr  : {assistant.get('session_manager', 'n/a')}")

    history = report.get("invocation_history")
    if history is not None:
        print("-" * 72)
        print(f"Recent invocation records (metadata only, {len(history)} row(s))")
        if not history:
            print("  none - no previous reading to reuse")
        for row in history:
            print(f"  {row['creation_time']}  {row['invoke_id']}  "
                  f"{row['command_name']} ({row['command_type']})  "
                  f"-> {row['invoke_status']}")
            if row["command_read_back"]:
                print(f"      command read back: {row['command_read_back']}")
        print("  Output of those runs is read by the customer in the console; "
              "this skill does not fetch it.")

    if report.get("os_type_mismatch"):
        print("-" * 72)
        print(f"NOTE: {report['os_type_mismatch']}")

    summary = report.get("summary")
    if summary:
        print("-" * 72)
        print("Summary")
        print("-------")
        for line in summary["key_findings"]:
            print(f"  - {line}")
        for tip in summary["suggestions"]:
            print(f"  > {tip}")
    for err in report.get("errors", []):
        print(f"  [WARN] {err}")


def parse_args(argv: Optional[list] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Print the read-only guest inspection checklist for the "
                    "customer to run, and report whether the Cloud Assistant "
                    "channel is available. This skill executes nothing inside "
                    "an instance.",
    )
    parser.add_argument("--list-checklist", action="store_true",
                        help="print every read-only checklist entry for the OS family")
    parser.add_argument("--check", default=None,
                        help="print one checklist entry in detail (by name)")
    parser.add_argument("--os-type", default="linux",
                        help="guest platform family of the checklist (linux or windows)")
    parser.add_argument("--region", default=None,
                        help="region id of the instance, to read channel availability")
    parser.add_argument("--instance-id", default=None,
                        help="instance id, to read channel availability and invocation metadata")
    parser.add_argument("--profile", default=None,
                        help="optional aliyun CLI credential profile name")
    parser.add_argument("--json", action="store_true", help="JSON output")
    args = parser.parse_args(argv)

    if args.region and not is_valid_region(args.region):
        parser.error(f"--region {args.region!r} is not a valid region id")
    if args.instance_id and not is_valid_instance_id(args.instance_id):
        parser.error(f"--instance-id {args.instance_id!r} is not a valid instance id")
    if bool(args.region) != bool(args.instance_id):
        parser.error("--region and --instance-id are used together")
    if args.check and args.list_checklist:
        parser.error("--check and --list-checklist are mutually exclusive")
    return args


def main(argv: Optional[list] = None) -> int:
    args = parse_args(argv)
    report = build_report(args)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print_text(report)
    print(f"\nSTATUS: {report['status']}")
    print(f"NEXT_ACTION: {report['next_action']}")
    return 0 if report["status"] in ("OK", "DEGRADED") else 1


if __name__ == "__main__":
    sys.exit(main())
