#!/usr/bin/env python3
"""
ecs_operation_audit.py -- single entry point of the ECS operation audit and
change-trace skill (STRICTLY READ-ONLY).

SECURITY:
  * READ-ONLY: the only cloud actions invoked are DescribeInstances,
    DescribeInstancesFullStatus and DescribeCloudAssistantStatus (product
    ecs, API version 2014-05-26) plus the STS caller-identity check. No
    mutating action of any product is ever called, and no command is ever
    executed inside a customer instance -- this skill has no remote
    execution channel.
  * Guest-OS login-record commands are OUTPUT AS SELF-CHECK GUIDANCE for the
    customer to run in their own session (see references/guest-log-guide.md).
  * No explicit credential handling: authentication is resolved by the
    aliyun CLI default credential chain. Credentials are never read,
    printed, cached or accepted as arguments.

What it does (one run):
  1. Verifies the caller identity (UID traceability label).
  2. Verifies the target instance: existence, REAL region, OS type, status,
     charge type and expiry (region auto-discovery when not provided).
  3. Queries planned system events (maintenance / expiry / release) for the
     three-source discrimination of "stopped by itself, no record".
  4. Reports Cloud Assistant agent readiness as a fact (whether remote
     assisted inspection is even possible).
  5. Maps the operation intent to the audit event name (verified entries
     only), checks the 90-day retention window, and outputs the exact
     audit-console query entries plus the ordered no-record checklist.

Output contract: a structured report ending with
    STATUS: OK|DEGRADED|FAIL
    NEXT_ACTION: <instruction>
Exit codes: 0 = OK/DEGRADED, 1 = FAIL, 2 = argparse usage error.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, timedelta

import _cli
from _cli import CliError
from _constants import (
    ACTIONTRAIL_EVENT_FILTER_URL,
    ACTIONTRAIL_EVENTS_URL,
    COMMON_REGIONS,
    DEFAULT_TIMEOUT,
    DOC_AUDIT_EVENTS_OF_ECS,
    DOC_ECS_ACTIONTRAIL_GUIDE,
    DOC_MONITORING_LOGGING,
    DOC_USE_ACTIONTRAIL,
    DOC_VIEW_OPERATION_RECORDS,
    ECS_CONSOLE_INSTANCE_LIST_URL,
    EVENT_MAP,
    INTENT_ALIASES,
    NO_RECORD_CHECKLIST,
    RETENTION_DAYS,
    SECURITY_CENTER_CONSOLE_URL,
    SKILL_NAME,
    THREE_SOURCE_MODEL,
)

BANNER = "READ-ONLY SKILL - NO CHANGES WERE MADE"

INSTANCE_ID_RE = re.compile(r"^i-[a-z0-9]{6,34}$")
RESOURCE_ID_RE = re.compile(r"^[a-z]{1,12}-[a-z0-9]{6,40}$")
EVENT_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9]{2,64}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def warn(msg: str, log: list[str]) -> None:
    """Record a degradation entry and echo it to stderr ([WARN] contract)."""
    print(f"[WARN] {msg}", file=sys.stderr)
    log.append(msg)


def normalize_intent(raw: str | None) -> str | None:
    """Normalize a free-text intent to an EVENT_MAP key (or None)."""
    if not raw:
        return None
    token = raw.strip().lower()
    if token in EVENT_MAP:
        return token
    if token in INTENT_ALIASES:
        return INTENT_ALIASES[token]
    for word in re.split(r"[^a-z]+", token):
        if word in INTENT_ALIASES:
            return INTENT_ALIASES[word]
    return None


# ---------------------------------------------------------------------------
# Read-only evidence steps
# ---------------------------------------------------------------------------

def locate_instance(profile, instance_id, regions, log):
    """Find the instance via read-only DescribeInstances.

    Returns (region, instance_dict, ok_calls, failed_calls). Probes the
    provided region first; without one, walks COMMON_REGIONS in order.
    """
    ok = failed = 0
    base = {"InstanceIds": json.dumps([instance_id]), "PageSize": "10"}
    for region in regions:
        params = dict(base)
        params["RegionId"] = region
        try:
            body = _cli.call("ecs", "DescribeInstances", params,
                             region=region, profile=profile,
                             timeout=DEFAULT_TIMEOUT)
            ok += 1
        except CliError as e:
            failed += 1
            warn(f"DescribeInstances in {region} failed: "
                 f"{e.code or 'Unknown'}: {e}", log)
            continue
        rows = _cli.dig(body, ["Instances", "Instance"])
        if isinstance(rows, list) and rows:
            return region, rows[0], ok, failed
    return None, None, ok, failed


def instance_facts(inst: dict) -> dict:
    """Extract the evidence fields used by the report (defensive)."""
    return {
        "instance_id": inst.get("InstanceId"),
        "instance_name": inst.get("InstanceName"),
        "region_id": inst.get("RegionId"),
        "zone_id": inst.get("ZoneId"),
        "status": inst.get("Status"),
        "os_type": (inst.get("OSType") or "").lower() or None,
        "os_name": inst.get("OSName"),
        "creation_time": inst.get("CreationTime"),
        "expired_time": inst.get("ExpiredTime"),
        "charge_type": inst.get("InstanceChargeType"),
    }


def fetch_full_status(profile, region, instance_id, log):
    """Read-only planned-system-event query (DescribeInstancesFullStatus).

    Returns (result_dict_or_None, ok, failed).
    """
    params = {"RegionId": region, "InstanceId.1": instance_id}
    try:
        body = _cli.call("ecs", "DescribeInstancesFullStatus", params,
                         region=region, profile=profile,
                         timeout=DEFAULT_TIMEOUT)
    except CliError as e:
        warn(f"DescribeInstancesFullStatus failed: {e.code or 'Unknown'}: {e}",
             log)
        return None, 0, 1
    rows = _cli.dig(body, ["InstanceFullStatusSet", "InstanceFullStatusType"])
    result = {"health_status": None, "scheduled_events": []}
    if isinstance(rows, list) and rows:
        row = rows[0]
        health = row.get("HealthStatus")
        if isinstance(health, dict):
            result["health_status"] = health.get("Name") or health.get("Code")
        sched = _cli.dig(row, ["ScheduledEvents", "ScheduledEventType"])
        if isinstance(sched, list):
            for ev in sched:
                if not isinstance(ev, dict):
                    continue
                etype = ev.get("EventType") or {}
                cycle = ev.get("EventCycleStatus") or {}
                result["scheduled_events"].append({
                    "event_id": ev.get("EventId"),
                    "type": etype.get("Name") or etype.get("Code"),
                    "publish_time": ev.get("EventPublishTime"),
                    "not_before": ev.get("NotBefore"),
                    "not_after": ev.get("NotAfter"),
                    "cycle_status": cycle.get("Name") or cycle.get("Code"),
                })
    return result, 1, 0


def fetch_cloud_assistant(profile, region, instance_id, log):
    """Read-only Cloud Assistant readiness pre-check.

    Returns (result_dict_or_None, ok, failed). This skill never executes
    guest commands; the readiness fact only explains whether remote assisted
    inspection by support would be possible at all.
    """
    params = {"RegionId": region, "InstanceId.1": instance_id}
    try:
        body = _cli.call("ecs", "DescribeCloudAssistantStatus", params,
                         region=region, profile=profile,
                         timeout=DEFAULT_TIMEOUT)
    except CliError as e:
        warn(f"DescribeCloudAssistantStatus failed: "
             f"{e.code or 'Unknown'}: {e}", log)
        return None, 0, 1
    rows = _cli.dig(body, ["InstanceCloudAssistantStatusSet",
                           "InstanceCloudAssistantStatus"])
    if isinstance(rows, list) and rows and isinstance(rows[0], dict):
        row = rows[0]
        return {
            "agent_status": row.get("CloudAssistantStatus"),
            "agent_version": row.get("CloudAssistantVersion"),
            "os_type": row.get("OSType"),
            "support_session_manager": row.get("SupportSessionManager"),
            "last_invoked_time": row.get("LastInvokedTime"),
        }, 1, 0
    return {"agent_status": None}, 1, 0


# ---------------------------------------------------------------------------
# Guidance builders (no API calls)
# ---------------------------------------------------------------------------

def build_event_guidance(region: str | None, intent_key: str | None,
                         event_name: str | None) -> dict:
    """Map intent -> event name (verified entries only) and build the exact
    audit-console query entries."""
    reg = region or "{region}"
    entry = EVENT_MAP.get(intent_key) if intent_key else None
    resolved = event_name
    notes: list[str] = []
    if entry:
        if entry.get("verified") and entry.get("event_name"):
            resolved = resolved or entry["event_name"]
            notes.append(
                f"Intent '{entry['label']}' maps to the VERIFIED audit "
                f"event name: {resolved}. {entry['note']}")
        else:
            notes.append(
                f"Intent '{entry['label']}' has NO verified event name in "
                f"this skill's evidence -- do not assert one. {entry['note']}")
            cands = entry.get("candidates") or []
            if cands:
                notes.append("Unverified candidates to try in the console "
                             "search box: " + ", ".join(cands))
    urls = []
    if resolved:
        urls.append(ACTIONTRAIL_EVENT_FILTER_URL.format(
            region=reg, event_name=resolved))
    urls.append(ACTIONTRAIL_EVENTS_URL.format(region=reg))
    guidance = {
        "event_name": resolved,
        "event_name_verified": bool(entry and entry.get("verified"))
        if not event_name else "user-provided (verify against the official "
                               "audit-events catalog)",
        "notes": notes,
        "audit_console_urls": urls,
        "resource_name_search": (
            "In the audit console, additionally filter by resource name "
            "(instance / disk / EIP ID). Resource-name search does not "
            "depend on guessing the event name and is the recommended "
            "first pass."),
        "ecs_operation_records_tab": (
            f"ECS console -> instance list ({ECS_CONSOLE_INSTANCE_LIST_URL}) "
            "-> target instance details -> 'Operation Records' tab "
            f"(last {RETENTION_DAYS} days; steps: {DOC_VIEW_OPERATION_RECORDS})"),
        "authoritative_event_catalog": DOC_AUDIT_EVENTS_OF_ECS,
        "related_docs": [DOC_ECS_ACTIONTRAIL_GUIDE, DOC_USE_ACTIONTRAIL,
                         DOC_MONITORING_LOGGING],
    }
    return guidance


def build_login_routing(os_type: str | None) -> dict:
    """Layered login-record routing (cloud layer vs Workbench layer vs guest
    OS layer). Guest commands are customer-run guidance only."""
    common = {
        "layer_model": (
            "Login/access records live in different layers: (1) cloud API "
            "operation layer -- audit trail / ECS Operation Records tab "
            "(records API and console actions with operator and time, NOT "
            "OS logins); (2) platform session layer -- Workbench login "
            "history in the ECS console (System Management > Login "
            "History); (3) guest OS layer -- commands below, run by the "
            "customer; (4) corroborating layer -- Security Center abnormal "
            "logon / brute-force alerts "
            f"({SECURITY_CENTER_CONSOLE_URL}, Detection & Response > "
            "Security Alerts)."),
        "boundary": (
            "The audit trail does NOT record operating-system logins. "
            "Absence of records does not prove absence of access: guest "
            "logs may be rotated or deleted, and deleted guest logs cannot "
            "be recovered from the platform side."),
        "guidance_file": "references/guest-log-guide.md",
        "execution_rule": (
            "This skill NEVER executes guest commands. Output the commands "
            "as self-check guidance; the customer runs them in their own "
            "Workbench / VNC / SSH session and pastes the readings back."),
    }
    if os_type == "windows":
        common["os_branch"] = (
            "Windows: Event Viewer -> Windows Logs -> Security; filter "
            "logon events (4624 success / 4625 failure / 4740 lockout). "
            "Details: references/guest-log-guide.md")
    elif os_type == "linux":
        common["os_branch"] = (
            "Linux: run 'last' / 'lastb' and inspect the SSH authentication "
            "log. Exact commands and log paths: "
            "references/guest-log-guide.md")
    else:
        common["os_branch"] = (
            "OS type unknown: give BOTH the Linux and the Windows branches "
            "from references/guest-log-guide.md")
    return common


def window_findings(start: str | None, end: str | None) -> list[str]:
    """90-day retention window verdict for the requested time range."""
    today = date.today()
    out = []
    if start:
        s = date.fromisoformat(start)
        age = (today - s).days
        if age > RETENTION_DAYS:
            out.append(
                f"Requested start {start} is {age} days ago -- beyond the "
                f"default {RETENTION_DAYS}-day console retention window. "
                "Older operations are only retrievable if a trail was "
                "created IN ADVANCE to deliver audit logs to OSS or SLS "
                "(manual, console-side setup; this read-only skill only "
                "points to the path). Do not present the missing window as "
                "'nothing happened'.")
        else:
            out.append(
                f"Requested window {start}..{end or today.isoformat()} is "
                f"within the default {RETENTION_DAYS}-day retention window.")
    else:
        out.append(
            f"No date range provided; auto-filled window = last "
            f"{RETENTION_DAYS} days "
            f"({(today - timedelta(days=RETENTION_DAYS)).isoformat()} .. "
            f"{today.isoformat()}).")
    return out


# ---------------------------------------------------------------------------
# Report rendering
# ---------------------------------------------------------------------------

def print_kv(title: str, value) -> None:
    print(f"  {title:<22}: {value if value not in (None, '') else 'N/A'}")


def render_text(rep: dict) -> None:
    print("=" * 72)
    print(BANNER)
    print(f"ECS operation audit / change-trace report ({SKILL_NAME})")
    print("=" * 72)

    print("\n[1] Identity and scope")
    print_kv("Account UID", rep["identity"]["uid"])
    print_kv("UID source", rep["identity"]["source"])
    print_kv("Credential scope note",
             "results reflect ONLY the account of the current credential")

    print("\n[2] Information sources (auto-filled parameters declared)")
    if rep["auto_filled"]:
        for item in rep["auto_filled"]:
            print(f"  - {item}")
    else:
        print("  - none (all parameters were user-provided)")

    print("\n[3] Instance facts (read-only DescribeInstances)")
    facts = rep["instance"]
    if facts:
        for key in ("instance_id", "instance_name", "region_id", "zone_id",
                    "status", "os_type", "os_name", "creation_time",
                    "expired_time", "charge_type"):
            print_kv(key, facts.get(key))
    else:
        print("  " + rep["instance_not_found_note"])

    print("\n[4] Planned system events (read-only DescribeInstancesFullStatus)")
    fs = rep["full_status"]
    if fs is None:
        print("  Not available (query failed or instance not located) -- "
              "see Graceful Degradation Log.")
    else:
        print_kv("health status", fs.get("health_status"))
        events = fs.get("scheduled_events") or []
        if events:
            for ev in events:
                print(f"  - {ev.get('type')} | id={ev.get('event_id')} | "
                      f"published={ev.get('publish_time')} | "
                      f"not_before={ev.get('not_before')} | "
                      f"cycle={ev.get('cycle_status')}")
        else:
            print("  No planned system event reported for this instance.")

    print("\n[5] Cloud Assistant readiness (read-only pre-check, fact only)")
    ca = rep["cloud_assistant"]
    if ca is None:
        print("  Not available (query failed or instance not located) -- "
              "see Graceful Degradation Log.")
    else:
        print_kv("agent status", ca.get("agent_status"))
        print_kv("agent version", ca.get("agent_version"))
        print_kv("session manager", ca.get("support_session_manager"))
        print("  Note: this skill has NO remote execution channel; the "
              "readiness fact only states whether assisted inspection by "
              "support would be possible at all.")

    print("\n[6] Audit event name mapping and query entries")
    g = rep["event_guidance"]
    print_kv("resolved event name", g.get("event_name"))
    print_kv("verification", g.get("event_name_verified"))
    for note in g.get("notes", []):
        print(f"  - {note}")
    print("  Query entries:")
    for url in g.get("audit_console_urls", []):
        print(f"  - {url}")
    print(f"  - {g.get('resource_name_search')}")
    print(f"  - {g.get('ecs_operation_records_tab')}")
    print(f"  - Authoritative event-name catalog: "
          f"{g.get('authoritative_event_catalog')}")

    print("\n[7] Retention window verdict")
    for line in rep["window"]:
        print(f"  - {line}")

    print("\n[8] If no records are found, walk this checklist in order")
    for title, detail in NO_RECORD_CHECKLIST:
        print(f"  - {title}: {detail}")

    print("\n[9] Three-source discrimination ('changed/stopped by itself')")
    for title, detail in THREE_SOURCE_MODEL:
        print(f"  - {title}: {detail}")

    print("\n[10] Login-record routing (customer-run guidance only)")
    lr = rep["login_routing"]
    print(f"  - {lr['layer_model']}")
    print(f"  - {lr['os_branch']}")
    print(f"  - {lr['boundary']}")
    print(f"  - {lr['execution_rule']}")

    print("\n[11] Graceful Degradation Log")
    if rep["degradation_log"]:
        for item in rep["degradation_log"]:
            print(f"  - [WARN] {item}")
    else:
        print("  - none (every read-only query succeeded)")

    print("\nSummary")
    print("-------")
    print(rep["summary"])

    print(f"\nSTATUS: {rep['status']}")
    print(f"NEXT_ACTION: {rep['next_action']}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="ecs_operation_audit.py",
        description="Read-only ECS operation audit / change trace: verify "
                    "the instance and its real region, query planned system "
                    "events, map the intent to the audit event name, and "
                    "output the exact audit-console query entries with the "
                    "no-record checklist.",
    )
    p.add_argument("--instance-id",
                   help="Target ECS instance ID (i-...); primary input")
    p.add_argument("--resource-id",
                   help="Other resource ID to search as the audit resource "
                        "name (d-..., eip-..., ...)")
    p.add_argument("--region",
                   help="Region of the resource; auto-discovered by probing "
                        "common regions when omitted (auto-fill is declared)")
    p.add_argument("--intent",
                   help="Operation intent, e.g. instance-stop, "
                        "bandwidth-change, snapshot-rollback, instance-start,"
                        " replace-system-disk (free text is normalized)")
    p.add_argument("--event-name",
                   help="Explicit audit event name to build the console "
                        "deep link (PascalCase; use only when the customer "
                        "or the official catalog provides it)")
    p.add_argument("--start", help="Window start date YYYY-MM-DD")
    p.add_argument("--end", help="Window end date YYYY-MM-DD")
    p.add_argument("--os-type", choices=["linux", "windows"],
                   help="Override the guest guidance branch when the "
                        "instance OS cannot be queried")
    p.add_argument("--list-intents", action="store_true",
                   help="Print the embedded intent -> event-name map and "
                        "exit (no API calls)")
    p.add_argument("--json", action="store_true", help="JSON output")
    p.add_argument("--profile",
                   help="Optional aliyun CLI credential profile name")
    return p


def emit(rep: dict, as_json: bool, exit_fail: bool) -> None:
    if as_json:
        print(json.dumps(rep, indent=2, ensure_ascii=True))
    else:
        render_text(rep)
    sys.exit(1 if exit_fail else 0)


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    # ---- input validation (fail fast, exit 2 on malformed input) --------
    if args.instance_id and not INSTANCE_ID_RE.match(args.instance_id):
        parser.error("--instance-id must look like i-<lowercase alnum>")
    if args.resource_id and not RESOURCE_ID_RE.match(args.resource_id):
        parser.error("--resource-id must look like <prefix>-<alnum>, "
                     "e.g. d-... or eip-...")
    if args.event_name and not EVENT_NAME_RE.match(args.event_name):
        parser.error("--event-name must be a PascalCase event name")
    for label, value in (("--start", args.start), ("--end", args.end)):
        if value and not DATE_RE.match(value):
            parser.error(f"{label} must be YYYY-MM-DD")
        if value:
            try:
                date.fromisoformat(value)
            except ValueError:
                parser.error(f"{label} is not a real calendar date")

    # ---- mode: list embedded intents (no API calls) ----------------------
    if args.list_intents:
        print("=" * 72)
        print(BANNER)
        print("Embedded intent -> audit event name map (verified entries only)")
        print("=" * 72)
        for key, entry in EVENT_MAP.items():
            name = entry.get("event_name") or "(not verified - see note)"
            print(f"\n  intent: {key}\n"
                  f"  label : {entry['label']}\n"
                  f"  event : {name}\n"
                  f"  verified: {entry['verified']}\n"
                  f"  note  : {entry['note']}")
        print(f"\n  Authoritative catalog: {DOC_AUDIT_EVENTS_OF_ECS}")
        print("\nSTATUS: OK")
        print("NEXT_ACTION: rerun with --instance-id (and --intent) to "
              "gather evidence and the exact query entries")
        sys.exit(0)

    intent_key = normalize_intent(args.intent)
    if args.intent and intent_key is None:
        print(f"[WARN] intent '{args.intent}' did not match the embedded "
              f"map; falling back to resource-name search guidance",
              file=sys.stderr)

    # A target is required: an instance, or guidance inputs.
    guidance_only = False
    if not args.instance_id:
        if args.region and (intent_key or args.event_name or args.resource_id):
            guidance_only = True
        else:
            print(
                "[ERROR] missing target. Provide --instance-id i-... "
                "(preferred), or run guidance-only mode with --region plus "
                "one of --intent / --event-name / --resource-id.\n"
                "STATUS: FAIL\n"
                "NEXT_ACTION: ask the customer for the instance ID "
                "(and the region / time window / what operation they "
                "suspect), then rerun this script",
                file=sys.stderr,
            )
            sys.exit(1)

    _cli.check_cli_available()
    log: list[str] = []
    auto_filled: list[str] = []
    ok_calls = failed_calls = 0

    # ---- identity (UID traceability label, auto-filled) ------------------
    uid = _cli.resolve_account_id(profile=args.profile)
    if uid:
        ok_calls += 1
        auto_filled.append(
            f"UID auto-derived via sts get-caller-identity: {uid}")
    else:
        warn("caller identity unresolved (sts get-caller-identity failed); "
             "continuing without the UID label", log)

    facts = None
    region = args.region
    full_status = None
    cloud_assistant = None
    not_found_note = ""

    if not guidance_only:
        # ---- locate the instance (region auto-discovery when omitted) ----
        regions = [region] if region else COMMON_REGIONS
        found_region, inst, ok, failed = locate_instance(
            args.profile, args.instance_id, regions, log)
        ok_calls += ok
        failed_calls += failed
        if inst:
            facts = instance_facts(inst)
            if not region:
                region = found_region
                auto_filled.append(
                    f"Region auto-discovered via DescribeInstances: {region}")
        else:
            not_found_note = (
                f"Instance {args.instance_id} is NOT visible under the "
                f"current credential in the region(s) probed "
                f"({region or str(len(COMMON_REGIONS)) + ' common regions'}). "
                "Honest interpretations: the instance was released or "
                "expired, it belongs to another account, or the region is "
                "different from every probed one. This is a valid finding, "
                "not an error to work around -- never react to it with any "
                "write action. Check the Orders page for the purchasing "
                "account, or rerun with the exact --region.")
            if region and failed_calls == 0:
                auto_filled.append(
                    "No region probed beyond the user-provided one; rerun "
                    "without --region to auto-discover")

        os_type = args.os_type or (facts or {}).get("os_type")

        # ---- planned system events + Cloud Assistant readiness -----------
        effective_region = region or (facts or {}).get("region_id")
        if effective_region:
            full_status, ok, failed = fetch_full_status(
                args.profile, effective_region, args.instance_id, log)
            ok_calls += ok
            failed_calls += failed
            cloud_assistant, ok, failed = fetch_cloud_assistant(
                args.profile, effective_region, args.instance_id, log)
            ok_calls += ok
            failed_calls += failed
    else:
        os_type = args.os_type
        if not region:
            region = None

    # ---- guidance (no API calls) ------------------------------------------
    event_guidance = build_event_guidance(region, intent_key, args.event_name)
    if args.resource_id:
        event_guidance["resource_name_search"] += (
            f" Target resource ID from the customer: {args.resource_id}")
    login_routing = build_login_routing(os_type)
    window = window_findings(args.start, args.end)

    # ---- status decision ---------------------------------------------------
    if ok_calls == 0 and failed_calls > 0:
        status = "FAIL"
        next_action = (
            "every cloud query failed (credential / permission / network). "
            "Run `aliyun configure` to fix the credential chain, or grant "
            "the missing read-only actions listed in "
            "references/ram-policies.md (report permission failures as "
            "NoPermission / ImplicitDeny with the missing action), then "
            "rerun this script")
    elif log or (facts is None and not guidance_only):
        status = "DEGRADED"
        next_action = (
            "relay the report as-is including the Graceful Degradation "
            "Log; open the audit-console query entry for the verified "
            "region, filter by resource name, and walk the no-record "
            "checklist in order")
    else:
        status = "OK"
        next_action = (
            "give the customer the audit-console deep link and the ECS "
            "Operation Records tab path for the verified region, the "
            "mapped event name (only if verified), the retention-window "
            "verdict, and the login-record routing; declare every "
            "auto-filled parameter")

    # ---- summary -----------------------------------------------------------
    pieces = []
    if facts:
        pieces.append(
            f"Instance {facts['instance_id']} verified in region "
            f"{facts['region_id']} (status: {facts['status']}, OS: "
            f"{facts.get('os_name') or facts.get('os_type') or 'N/A'}).")
    elif not guidance_only:
        pieces.append(
            f"Instance {args.instance_id} was not visible under the current "
            f"credential in the probed regions.")
    if full_status is not None:
        n = len(full_status.get("scheduled_events") or [])
        if n:
            pieces.append(f"Planned system events: {n} reported.")
        else:
            pieces.append(
                "Planned system events: none reported -- no scheduled "
                "maintenance / expiry event explains a shutdown by itself, "
                "so check the audit trail for a human operation next.")
    if event_guidance.get("event_name"):
        pieces.append(
            f"Audit query entry prepared with event name "
            f"{event_guidance['event_name']} for region "
            f"{region or '<region>'}.")
    else:
        pieces.append(
            "No verified event name for this intent -- use resource-name "
            "search in the audit console and the official event catalog.")
    pieces.append(
        f"Console retention window is {RETENTION_DAYS} days by default; "
        "older history requires a pre-created trail delivering to OSS/SLS.")
    summary = " ".join(pieces)

    rep = {
        "skill": SKILL_NAME,
        "banner": BANNER,
        "identity": {
            "uid": uid or "N/A",
            "source": "auto-derived via sts get-caller-identity"
            if uid else "unresolved",
        },
        "auto_filled": auto_filled,
        "inputs": {
            "instance_id": args.instance_id,
            "resource_id": args.resource_id,
            "region": region,
            "intent": intent_key or args.intent,
            "event_name": args.event_name,
            "start": args.start,
            "end": args.end,
            "mode": "guidance-only" if guidance_only else "instance-trace",
        },
        "instance": facts,
        "instance_not_found_note": not_found_note,
        "full_status": full_status,
        "cloud_assistant": cloud_assistant,
        "event_guidance": event_guidance,
        "window": window,
        "login_routing": login_routing,
        "degradation_log": log,
        "summary": summary,
        "status": status,
        "next_action": next_action,
    }
    emit(rep, args.json, exit_fail=(status == "FAIL"))


if __name__ == "__main__":
    main()
