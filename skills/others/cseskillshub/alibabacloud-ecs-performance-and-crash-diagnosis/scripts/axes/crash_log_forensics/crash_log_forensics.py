#!/usr/bin/env python3
"""
crash_log_forensics.py -- single entry point for ECS crash/downtime log
=======================================================================
forensics (read-only)

SECURITY: This script performs READ-ONLY evidence collection only. It calls
exclusively the whitelisted read APIs (sts GetCallerIdentity,
ecs DescribeInstances, ecs DescribeInstanceStatus) through the shared aliyun
CLI layer, and analyzes log TEXT SUPPLIED BY THE CUSTOMER (a local file it
reads -- it never executes anything inside any instance, and it never calls
any mutating API). Credentials are resolved only by the aliyun CLI default
credential chain; no AK/SK is ever read, printed or passed.

What it does (the tier decision tree):
  Step 1  identity: derive the caller UID (traceability label only).
  Step 2  cloud facts: instance existence / region visibility / attributes
          (DescribeInstances) + batch running state (DescribeInstanceStatus).
  Step 3  optional customer-supplied log text: deterministic pattern
          interpretation against the embedded taxonomy (OOM, hung task,
          kernel panic, ext4 read-only remount, boot-stuck, Kernel-Power 41,
          EventLog 6008, BugCheck, JVM hs_err/SIGSEGV incl. the known JDK-8
          libzip defect check, systemd-timeout x database recovery, reboot
          event lines), each verdict cited by exact log line.
  Step 4  adjacent-symptom detection -> HANDOFF lines (never hard-blocks).
  Step 5  evidence-gap checklist with CUSTOMER-PERFORMED preservation steps
          (kdump/crashkernel/atop/Windows kernel dump/console logs/event
          notifications/snapshot), each with impact notes and re-check.
  Step 6  STATUS: OK|DEGRADED|FAIL + NEXT_ACTION contract line.

Honesty rules baked in: cloud-side system-event / serial-console-log reads
are NOT part of this skill's verified surface, so the script never pretends
to fetch them -- it states the gap and points to the console self-service
documentation. Root-cause verdicts from customer text are labelled with a
confidence grade because they cannot be corroborated cloud-side.

Usage:
  python3 crash_log_forensics.py --region-id cn-hangzhou \
      --instance-ids i-xxx,i-yyy [--os-type auto|linux|windows] \
      [--incident-time "2026-08-15 00:58 UTC"] [--log-file <path>] \
      [--symptom-text "<customer wording>"] [--json] [--profile <name>] [--uid <label>]

Exit codes (contract):
  0  a usable conclusion was produced (STATUS: OK or DEGRADED)
  1  no usable conclusion (STATUS: FAIL: required calls all failed and no
     log text was provided); the error is on stderr with NEXT_ACTION
  2  argparse usage error only (a diagnosed condition never exits 2)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

import _cli
from _constants import (
    API_VERSIONS,
    DOCS,
    EVENT_CRITERIA,
    EVIDENCE_GAPS,
    HANDOFF_SIGNALS,
    LINE_PREVIEW_CHARS,
    LOG_TAXONOMY,
    MAX_EVIDENCE_LINES,
    MAX_INSTANCES,
    MAX_LOG_BYTES,
    MISCONCEPTIONS,
)

# Precompile the taxonomy and handoff patterns once at import.
_TAXONOMY_COMPILED = [
    (t, [[re.compile(p, re.IGNORECASE) for p in grp] for grp in t["and_groups"]])
    for t in LOG_TAXONOMY
]
_HANDOFF_COMPILED = [
    (re.compile(rx, re.IGNORECASE), desc, dest) for rx, desc, dest in HANDOFF_SIGNALS
]

# Secondary extraction helpers (pure functions).
_OOM_VICTIM_RE = re.compile(r"killed process \d+ \(([^)]+)\)", re.IGNORECASE)
_HUNG_TASK_RE = re.compile(r"info: task (\S+)", re.IGNORECASE)
_TRACE_MODULE_RE = re.compile(r"\[([A-Za-z][A-Za-z0-9_.-]{1,40})\]")
_BUGCHECK_RE = re.compile(
    r"(?:stop code:?\s*(0x[0-9a-f]{7,8})|bugcheck\s*\(?\s*(0x[0-9a-f]{7,8}))",
    re.IGNORECASE)
_JDK8_UPDATE_RE = re.compile(r"1\.8\.0[_-](\d{1,3})", re.IGNORECASE)
_EVENT_NAME_RE = re.compile(r"(instancefailure\.reboot|systemfailure\.reboot)",
                            re.IGNORECASE)
_INSTANCE_ID_RE = re.compile(r"^i-[A-Za-z0-9]{4,50}$")
_REGION_RE = re.compile(r"^[a-z0-9][a-z0-9-]{2,23}$")

# EVENT_CRITERIA keys are display-cased; map lowercase forms for lookup.
_EVENT_CRITERIA_BY_LOWER = {k.lower(): (k, v) for k, v
                            in EVENT_CRITERIA.items() if "." in k}

# Keys treated as "decisive crash evidence" (suppresses the corresponding
# dump-config gap when present).
_PANIC_KEYS = {"kernel-panic", "bugcheck"}
_REBOOT_EVENT_KEYS = {"reboot-event-line"}

CONF_TEXT = ("confidence: MEDIUM -- interpreted from customer-provided text; "
             "no cloud-side read-only surface can independently re-verify it")
CONF_NO_SCENE = ("confidence: LOW -- incident scene was lost (reboot clears "
                 "memory/IO state) and no retained evidence was provided")


def warn(degradations: list[str], message: str) -> None:
    """Log a degradation both to stderr ([WARN], visible to the agent) and
    into the report's Graceful Degradation Log (dual-channel per the
    degradation-observability rule)."""
    line = f"[WARN] {message}"
    print(line, file=sys.stderr)
    degradations.append(line)


# ---------------------------------------------------------------------------
# Pure-function building blocks (unit-checked at module bottom)
# ---------------------------------------------------------------------------

def split_instance_ids(raw_ids: list[str]) -> tuple[list[str], list[str]]:
    """Return (well-formed ids, odd tokens). Odd tokens are not queried with
    a cloud call: an invalid shape is answered from the shape check itself
    (typically the customer pasted the instance HOSTNAME)."""
    ok, odd = [], []
    for tok in raw_ids:
        if _INSTANCE_ID_RE.match(tok):
            ok.append(tok)
        else:
            odd.append(tok)
    return ok, odd


def match_taxonomy_line(line: str) -> str | None:
    """Return the taxonomy key whose pattern groups match this line."""
    for entry, compiled in _TAXONOMY_COMPILED:
        for grp in compiled:
            if all(rx.search(line) for rx in grp):
                return entry["key"]
    return None


def detect_handoff(text: str) -> list[tuple[str, str]]:
    """Return [(out-of-scope symptom description, suggested destination)]
    for signals found in the customer's own wording."""
    found, seen = [], set()
    for rx, desc, dest in _HANDOFF_COMPILED:
        if rx.search(text) and desc not in seen:
            seen.add(desc)
            found.append((desc, dest))
    return found


def extract_details(key: str, evidence_lines: list[tuple[int, str]],
                    full_text: str) -> str:
    """Pattern-specific extraction appended to the verdict line."""
    joined = "\n".join(t for _, t in evidence_lines)
    if key == "oom-killed":
        m = _OOM_VICTIM_RE.search(joined) or _OOM_VICTIM_RE.search(full_text)
        return (f"killed process: {m.group(1)}" if m
                else "process name not recoverable from the pasted lines")
    if key == "hung-task":
        m = _HUNG_TASK_RE.search(joined)
        return (f"blocked task: {m.group(1)} (a kernel worker name is a "
                f"symptom, not the culprit)" if m
                else "blocked task name not recoverable")
    if key == "kernel-panic":
        mods: list[str] = []
        for _, t in evidence_lines:
            for m in _TRACE_MODULE_RE.finditer(t):
                tok = m.group(1)
                if tok not in mods:
                    mods.append(tok)
        return ("modules seen near the panic/call trace: "
                + ", ".join(mods[:6]) if mods else
                "no module bracket token in the pasted lines; full serial "
                "log around the timestamp is needed")
    if key == "bugcheck":
        m = _BUGCHECK_RE.search(joined) or _BUGCHECK_RE.search(full_text)
        return f"stop code: {m.group(1) or m.group(2)}" if m else \
            "stop code not present in the pasted lines"
    if key == "jvm-native-crash":
        m = _JDK8_UPDATE_RE.search(full_text)
        if m:
            upd = int(m.group(1))
            if upd < 402:
                return (f"JDK version 1.8.0_{upd} found; the concurrent-"
                        f"class-loading SIGSEGV inside the JDK ZIP library "
                        f"is a known JDK-8 defect (JDK-8142508 / "
                        f"JDK-8172418, confirmed in support tickets of this "
                        f"tier); guidance from that resolution: upgrade the "
                        f"JDK to 8u402 or later")
            return (f"JDK version 1.8.0_{upd} is outside the affected "
                    f"range seen in tickets; read the '# Problematic "
                    f"frame' and 'siginfo' sections of the crash file")
        return "JDK version line not found in the pasted text"
    if key == "reboot-event-line":
        low = {m.group(0) for m in _EVENT_NAME_RE.finditer(joined)}
        shown, crits = [], []
        for name in sorted(low):
            disp, crit = _EVENT_CRITERIA_BY_LOWER.get(name, (name, ""))
            shown.append(disp)
            if crit:
                crits.append(f"{disp}: {crit}")
        return (f"event(s) present: {', '.join(shown)} -- "
                + " | ".join(crits)) if shown else ""
    return ""


# ---------------------------------------------------------------------------
# Cloud fact collection (read-only; graceful degradation everywhere)
# ---------------------------------------------------------------------------

def fetch_instances(region: str, ids: list[str], profile: str | None,
                    degradations: list[str]) -> dict[str, dict]:
    """DescribeInstances (chunked, <=50 per call) -> per-instance facts."""
    facts: dict[str, dict] = {}
    for start in range(0, len(ids), MAX_INSTANCES):
        chunk = ids[start:start + MAX_INSTANCES]
        try:
            body = _cli.call("ecs", "DescribeInstances", {
                "RegionId": region,
                "InstanceIds": json.dumps(chunk),
                "PageSize": MAX_INSTANCES,
                "PageNumber": 1,
            }, region=region, profile=profile)
        except _cli.CliError as e:
            warn(degradations,
                 f"DescribeInstances failed for chunk "
                 f"{chunk[:3]}{'...' if len(chunk) > 3 else ''}: "
                 f"{e.code or 'unknown'} -- {e}; instance facts for this "
                 f"chunk are unavailable (permission errors: see "
                 f"references/ram-policies.md)")
            continue
        items = (body.get("Instances") or {}).get("Instance") or []
        for it in items:
            iid = str(it.get("InstanceId") or "")
            if iid:
                facts[iid] = {
                    "visible": True,
                    "status": str(it.get("Status") or ""),
                    "os_type": str(it.get("OSType") or "").lower(),
                    "name": str(it.get("InstanceName") or ""),
                    "zone": str(it.get("ZoneId") or ""),
                }
        for iid in chunk:
            facts.setdefault(iid, {"visible": False})
    return facts


def fetch_statuses(region: str, visible_ids: list[str], profile: str | None,
                   degradations: list[str]) -> dict[str, str]:
    """DescribeInstanceStatus (batch) -> {instance_id: Status}."""
    statuses: dict[str, str] = {}
    if not visible_ids:
        return statuses
    for start in range(0, len(visible_ids), MAX_INSTANCES):
        chunk = visible_ids[start:start + MAX_INSTANCES]
        params: dict = {"RegionId": region, "PageSize": MAX_INSTANCES,
                        "PageNumber": 1}
        for idx, iid in enumerate(chunk, 1):
            params[f"InstanceId.{idx}"] = iid
        try:
            body = _cli.call("ecs", "DescribeInstanceStatus", params,
                             region=region, profile=profile)
        except _cli.CliError as e:
            warn(degradations,
                 f"DescribeInstanceStatus failed: {e.code or 'unknown'} -- "
                 f"{e}; running-state column stays N/A")
            continue
        items = (body.get("InstanceStatuses") or {}).get("InstanceStatus") or []
        for it in items:
            iid = str(it.get("InstanceId") or "")
            if iid:
                statuses[iid] = str(it.get("Status") or "")
    return statuses


# ---------------------------------------------------------------------------
# Log-text interpretation
# ---------------------------------------------------------------------------

def read_customer_log(path: str,
                      degradations: list[str]) -> list[str] | None:
    """Read a customer-provided log file (bounded size, never executed)."""
    try:
        if os.path.getsize(path) > MAX_LOG_BYTES:
            warn(degradations,
                 f"log file exceeds the {MAX_LOG_BYTES // 1000} KB cap; "
                 f"only the head is analyzed -- ask the customer to trim "
                 f"to the incident window")
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read(MAX_LOG_BYTES)
    except OSError as e:
        warn(degradations,
             f"log file {path!r} could not be read: {e} -- log-text "
             f"interpretation is skipped; ask the customer to paste the "
             f"incident-window excerpt")
        return None
    return text.splitlines()


def analyze_log(lines: list[str]) -> list[dict]:
    """Deterministic taxonomy pass with per-line evidence citations."""
    full_text = "\n".join(lines)
    hits: dict[str, list[tuple[int, str]]] = {}
    for no, line in enumerate(lines, 1):
        key = match_taxonomy_line(line)
        if key:
            hits.setdefault(key, []).append(
                (no, line[:LINE_PREVIEW_CHARS]))
    out: list[dict] = []
    for entry, _ in _TAXONOMY_COMPILED:
        key = entry["key"]
        if key not in hits:
            continue
        evidence = hits[key][:MAX_EVIDENCE_LINES]
        out.append({
            "key": key,
            "verdict": entry["verdict"],
            "os_scope": entry["os"],
            "meaning": entry["meaning"],
            "details": extract_details(key, evidence, full_text),
            "evidence": [{"line_no": n, "text": t} for n, t in evidence],
            "matched_lines": len(hits[key]),
            "basis_doc": DOCS[entry["basis"]][1] if entry["basis"] else "",
            "next": entry["next"],
            "handoff": entry.get("handoff", ""),
            "confidence": CONF_TEXT,
        })
    return out


# ---------------------------------------------------------------------------
# Evidence-gap selection (decision tree branch "scene lost / gaps")
# ---------------------------------------------------------------------------

def pick_evidence_gaps(os_type: str, matches: list[dict],
                       symptom_text: str) -> list[dict]:
    hit_keys = {m["key"] for m in matches}
    has_panic = bool(hit_keys & _PANIC_KEYS)
    reboot_events = sum(m["matched_lines"] for m in matches
                        if m["key"] in _REBOOT_EVENT_KEYS)
    crashish = bool(re.search(
        r"crash|down|reboot|freeze|froze|hang|bluescreen|panic|"
        r"unexpected (shutdown|restart)", symptom_text, re.IGNORECASE))
    out: list[dict] = []
    for gap in EVIDENCE_GAPS:
        when = gap["when"]
        apply_os = gap["os"]
        if apply_os != "any" and os_type in ("linux", "windows") \
                and apply_os != os_type:
            continue
        if when == "always":
            out.append(gap)
        elif when == "no-panic-evidence" and not has_panic:
            out.append(gap)
        elif when == "no-dump-evidence" and not has_panic:
            out.append(gap)
        elif when == "resource-or-hang" and (hit_keys or crashish):
            out.append(gap)
        elif when == "rebooted-multiple" and (
                reboot_events >= 2 or re.search(
                    r"twice|three times|\d+ times|repeated(ly)?|multiple|"
                    r"again and again", symptom_text, re.IGNORECASE)):
            out.append(gap)
    return out


# ---------------------------------------------------------------------------
# Report rendering
# ---------------------------------------------------------------------------

BANNER = ("ECS CRASH / DOWNTIME LOG FORENSICS -- READ-ONLY REPORT -- "
          "NO CLOUD RESOURCE WAS CHANGED AND NOTHING WAS EXECUTED INSIDE "
          "ANY INSTANCE")

DATA_BOUNDARY = (
    "Data boundary (fixed wording): visible scope = ECS instances of the "
    "current credential account inside the requested region only. NOT "
    "visible to this skill: in-guest files (MEMORY.DMP / vmcore / journalctl "
    "/ syslog / atop history), the customer's local network or ISP, and "
    "platform back-end records (underlying-host health, security-agent "
    "version pushes, manual on-machine actions). Instance system-event "
    "history and the console serial log are NOT readable through this "
    "skill's verified read-only surface -- the customer exports them from "
    "the console (see the console system-log document) and provides the "
    "text. Non-ECS product forms (Lightweight Application Server, Web "
    "hosting) are outside the verified contract: identify the product form "
    "and hand off; never apply ECS conclusions to them.")


def render_human(rep: dict) -> None:
    print("=" * 72)
    print(BANNER)
    print("=" * 72)
    print(f"Region          : {rep['region']}")
    print(f"Caller UID      : {rep['uid'] or 'unresolved'}{rep['uid_note']}")
    print(f"Incident time   : {rep['incident_time'] or 'not provided'}")
    print(f"OS type in use  : {rep['os_type']}{rep['os_note']}")

    print("\n[I] Cloud facts (read-only)")
    if not rep["instances"]:
        print("  (no instance facts available -- see the degradation log)")
    for iid, f in rep["instances"].items():
        if f.get("visible"):
            print(f"  {iid}: visible=yes  state={f.get('status') or 'N/A'}  "
                  f"os={f.get('os_type') or 'N/A'}  "
                  f"name={f.get('name') or 'N/A'}  "
                  f"zone={f.get('zone') or 'N/A'}")
        elif f.get("bad_shape"):
            print(f"  {iid}: NOT QUERIED -- not a valid instance-id shape; "
                  f"looks like a console hostname. Ask the customer for the "
                  f"real InstanceId.")
        else:
            print(f"  {iid}: not visible in this account/region -- check "
                  f"RegionId and the credential's account (a not-found "
                  f"result is a valid finding, never a write trigger)")
    print("  NOTE: reboot/downtime SYSTEM EVENTS and the SERIAL CONSOLE LOG "
          "were not fetched: not part of this skill's verified read-only "
          "surface. The customer checks them in the console "
          f"({DOCS['system_logs'][1]}).")

    print("\n[II] Event & log interpretation (customer-provided text)")
    if rep["log_source"]:
        print(f"  source: {rep['log_source']}")
    if not rep["matches"]:
        print("  no recognized crash/event pattern in the provided text "
              f"(or none was provided). {CONF_NO_SCENE}")
    for m in rep["matches"]:
        print(f"  [{m['key']}] verdict: {m['verdict']}")
        print(f"      meaning  : {m['meaning']}")
        if m["details"]:
            print(f"      detail   : {m['details']}")
        for e in m["evidence"]:
            print(f"      evidence : L{e['line_no']}: {e['text']}")
        if m["matched_lines"] > len(m["evidence"]):
            print(f"      ... {m['matched_lines'] - len(m['evidence'])} "
                  f"further matching lines omitted")
        if m["basis_doc"]:
            print(f"      official basis: {m['basis_doc']}")
        print(f"      {m['confidence']}")
        print(f"      next     : {m['next']}")
    if rep["handoff_signals"]:
        print("  HANDOFF signals found in the customer's own wording "
              "(this skill only forensics crash/downtime logs):")
        for desc, dest in rep["handoff_signals"]:
            print(f"    - {desc} -> {dest} "
                  f"(criteria: references/handoff-matrix.md)")

    print("\n[III] Evidence gaps & preservation steps (executed BY THE "
          "CUSTOMER -- this skill never performs them)")
    for g in rep["evidence_gaps"]:
        print(f"  - [{g['id']}] {g['title']}")
        print(f"      why   : {g['detail']}")
        print(f"      steps : {g['steps_ref']}")
        if g["doc_url"]:
            print(f"      doc   : {g['doc_url']}")
        print(f"      impact: {g['impact']}")
        print(f"      recheck: {g['recheck']}")
    print("  General impact reminders: dump/kdump configuration takes "
          "effect only after a reboot (plan a maintenance window); "
          f"snapshots are billed separately ({DOCS['snapshot_billing'][1]}, "
          f"cleanup: {DOCS['snapshot_delete'][1]}); enabling kdump AFTER a "
          "crash never back-generates the missed vmcore/memory.dmp.")

    print("\n[IV] Differences & misconceptions (fixed corrections)")
    for wrong, right in rep["misconceptions"]:
        print(f"  - claim: {wrong}")
        print(f"    fact : {right}")

    print("\n[V] Next steps")
    for line in rep["next_steps"]:
        print(f"  - {line}")

    print(f"\n{DATA_BOUNDARY}")

    if rep["degradations"]:
        print("\n## Graceful Degradation Log")
        for line in rep["degradations"]:
            print(f"  {line}")

    print(f"\nSTATUS: {rep['status']}")
    print(f"NEXT_ACTION: {rep['next_action']}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def build_report(args: argparse.Namespace) -> dict:
    degradations: list[str] = []
    uid = args.uid.strip() if args.uid else ""
    uid_note = ""
    user_uid = uid
    derived = _cli.resolve_account_id(region=args.region_id,
                                      profile=args.profile)
    if derived:
        uid = derived
        uid_note = (" (auto-derived via STS GetCallerIdentity; used as a "
                    "traceability label only)")
        if user_uid and user_uid != derived:
            uid_note += (f" -- user-provided label {user_uid} differs from "
                         f"the credential account; queries ran under the "
                         f"credential")
    else:
        warn(degradations,
             "caller identity could not be resolved (STS "
             "GetCallerIdentity failed): the credential chain may be "
             "unconfigured or the account lacks the identity call -- "
             "results only reflect whatever the ECS queries can see")

    ids = [t.strip() for t in re.split(r"[,\s]+", args.instance_ids)
           if t.strip()]
    if len(ids) > MAX_INSTANCES:
        warn(degradations,
             f"{len(ids)} instance ids given; only the first {MAX_INSTANCES} "
             f"are queried per run")
        ids = ids[:MAX_INSTANCES]
    ok_ids, odd_ids = split_instance_ids(ids)

    instances = fetch_instances(args.region_id, ok_ids, args.profile,
                                degradations)
    for tok in odd_ids:
        instances[tok] = {"visible": False, "bad_shape": True}
    visible_ids = sorted(i for i, f in instances.items() if f.get("visible"))
    # The state read also covers ids the customer named but DescribeInstances
    # did not show: "the status call ran and answered nothing" is evidence,
    # while skipping it hides whether the instance exists in another account.
    status_ids = sorted(set(visible_ids) | set(ok_ids))[:MAX_INSTANCES]
    statuses = fetch_statuses(args.region_id, status_ids, args.profile,
                              degradations)
    for iid, f in instances.items():
        if iid in statuses:
            f["status"] = statuses[iid]

    # Effective OS: API OSType wins over the flag (facts over guesses).
    api_os = ""
    for f in instances.values():
        if f.get("visible") and f.get("os_type") in ("linux", "windows"):
            api_os = f["os_type"]
            break
    os_type, os_note = args.os_type, ""
    if api_os and args.os_type not in ("auto", api_os):
        os_note = (f" (auto-detected from DescribeInstances OSType "
                   f"{api_os}; the --os-type flag was overridden by the "
                   f"fact)")
        os_type = api_os
    elif args.os_type == "auto":
        os_type = api_os or "unknown"
        os_note = "" if api_os else (" (could not be determined; only "
                                     "OS-agnostic gap steps are shown)")

    lines = read_customer_log(args.log_file, degradations) \
        if args.log_file else None
    matches = analyze_log(lines) if lines else []
    symptom_text = " ".join(filter(None, [
        args.symptom_text or "",
        "\n".join(lines[:200]) if lines else "",
    ]))
    handoff_signals = detect_handoff(args.symptom_text or "")
    # taxonomy-level handoff markers (e.g. boot-stuck-init) are signals too
    for m in matches:
        if m["handoff"] and m["handoff"] not in [s[0] for s in handoff_signals]:
            handoff_signals.append(
                (m["handoff"], "see references/handoff-matrix.md"))

    gaps = []
    for g in pick_evidence_gaps(os_type, matches, symptom_text):
        if os_type == "unknown" and g["os"] in ("linux", "windows"):
            continue  # only OS-agnostic gaps when the OS is unknown
        gaps.append({
            "id": g["id"], "title": g["title"], "detail": g["detail"],
            "steps_ref": g["steps_ref"],
            "doc_url": DOCS[g["doc"]][1] if g["doc"] else "",
            "impact": g["impact"], "recheck": g["recheck"],
        })

    # ---- STATUS determination ----------------------------------------
    any_cloud = any(f.get("visible") for f in instances.values())
    cloud_failed = bool(ok_ids) and not instances and any(
        "failed" in d for d in degradations)
    have_evidence = bool(uid) or any_cloud or matches or (
        bool(ok_ids) and not cloud_failed)
    if not have_evidence:
        status = "FAIL"
    elif degradations or not (any_cloud or matches):
        status = "DEGRADED"
    else:
        status = "OK"

    next_steps: list[str] = []
    if status == "FAIL":
        next_action = ("configure the aliyun CLI default credential chain "
                       "(aliyun configure; never pass AK/SK explicitly), "
                       "verify the region/account, and re-run")
    else:
        if matches:
            next_steps.append("report the [II] verdicts with their cited "
                              "evidence lines to the customer")
        if gaps:
            next_steps.append("walk the customer through the [III] gap "
                              "steps (customer executes; state impact and "
                              "wait for the customer's explicit intent "
                              "before giving console details)")
        if not any_cloud and not matches:
            next_steps.append("ask the customer for (a) the console system "
                              "log excerpt around the incident time and "
                              "(b) in-guest log text (journalctl/dmesg/"
                              "Event Viewer export/hs_err file), then "
                              "re-run with --log-file")
        next_steps.append("after the next occurrence, re-run on the newly "
                          "provided logs/dump inventory for re-verification")
        if handoff_signals:
            next_steps.append("for the HANDOFF signals, apply the "
                              "handoff-matrix criteria and transfer the "
                              "case (with the checked-out facts) instead "
                              "of continuing here")
        next_action = next_steps[0] if next_steps else \
            "render the report and wait for customer-provided evidence"

    return {
        "region": args.region_id,
        "uid": uid,
        "uid_note": uid_note,
        "incident_time": args.incident_time or "",
        "os_type": os_type,
        "os_note": os_note,
        "instances": instances,
        "log_source": args.log_file or "",
        "matches": matches,
        "handoff_signals": handoff_signals,
        "evidence_gaps": gaps,
        "misconceptions": MISCONCEPTIONS,
        "next_steps": next_steps,
        "degradations": degradations,
        "status": status,
        "next_action": next_action,
        "api_versions": API_VERSIONS,
    }


def _run_selftest():
    """Offline regression lock: taxonomy, extraction, splitting, handoff."""
    results = {"pass": 0, "fail": 0}

    def check(name, got, want):
        if got == want:
            results["pass"] += 1
        else:
            results["fail"] += 1
            print("FAIL {0}: got {1!r} want {2!r}".format(name, got, want))

    # --- split_instance_ids ---
    ok, odd = split_instance_ids(["i-bp1abc123", "iZj6cgh5i6zo4", "bad id!"])
    check("split_ok", ok, ["i-bp1abc123"])
    check("split_odd", len(odd), 2)
    check("split_empty", split_instance_ids([]), ([], []))

    # --- match_taxonomy_line ---
    check("tax_oom", match_taxonomy_line(
        "Out of memory: Killed process 91 (node) total-vm:2048kB"), "oom-killed")
    check("tax_hung", match_taxonomy_line(
        "INFO: task jbd2/vda1-8 blocked for more than 120 seconds"), "hung-task")
    check("tax_panic", match_taxonomy_line(
        "Kernel panic - not syncing: Fatal exception"), "kernel-panic")
    check("tax_none", match_taxonomy_line("nothing interesting here"), None)
    check("tax_empty", match_taxonomy_line(""), None)

    # --- extract_details ---
    check("det_oom", extract_details("oom-killed",
          [(1, "Out of memory: Killed process 91 (node)")], "") ==
          "killed process: node", True)
    check("det_jvm_old", "8u402" in extract_details("jvm-native-crash",
          [(1, "# SIGSEGV")], 'java version "1.8.0_144"'), True)
    check("det_jvm_new", "outside" in extract_details("jvm-native-crash",
          [(1, "# SIGSEGV")], 'java version "1.8.0_500"'), True)
    check("det_empty", extract_details("unknown-key", [], ""), "")

    # --- detect_handoff ---
    check("handoff_502", len(detect_handoff(
        "the site returns 502 after my instance crashed")), 1)
    check("handoff_empty", detect_handoff(""), [])
    check("handoff_no_match", detect_handoff("kernel panic on boot"), [])

    # --- analyze_log ---
    lines = [
        "systemd[1]: Started MySQL Server.",
        "Out of memory: Killed process 91 (node) total-vm:2048000kB",
        "INFO: task jbd2/vda1-8 blocked for more than 120 seconds",
        "Out of memory: Killed process 100 (java) total-vm:4096000kB",
    ]
    matches = analyze_log(lines)
    keys = [m["key"] for m in matches]
    check("analyze_count", len(matches) >= 2, True)
    check("analyze_oom_present", "oom-killed" in keys, True)
    check("analyze_oom_evidence_count",
          next(m["matched_lines"] for m in matches if m["key"] == "oom-killed"), 2)

    # --- pick_evidence_gaps ---
    gaps = pick_evidence_gaps("linux", matches, "my server crashed")
    check("gaps_not_empty", len(gaps) > 0, True)
    gaps_clean = pick_evidence_gaps("linux", [], "just a normal reboot")
    check("gaps_clean_has_always", any(g["when"] == "always" for g in gaps_clean), True)

    # --- read_customer_log (nonexistent path degrades) ---
    degr = []
    result = read_customer_log("/nonexistent/file.log", degr)
    check("read_log_none", result, None)
    check("read_log_warned", len(degr) > 0, True)

    # --- contract guard ---
    src = open(__file__, encoding="utf-8").read()
    check("exit_via_sys", "sys.exit(0 if" in src, True)

    print("selftest: {0} passed, {1} failed".format(results["pass"], results["fail"]))
    return 1 if results["fail"] else 0


def main() -> None:
    if "--selftest" in sys.argv:
        sys.exit(_run_selftest())
    parser = argparse.ArgumentParser(
        prog="crash_log_forensics.py",
        description=("Read-only crash/downtime log forensics for Alibaba "
                     "Cloud ECS: instance facts, customer-log "
                     "interpretation, evidence-gap guidance"),
    )
    parser.add_argument("--region-id", required=True,
                        help="ECS region id, e.g. cn-hangzhou")
    parser.add_argument("--instance-ids", required=True,
                        help="comma/space-separated ECS instance ids "
                             "(up to 50 per run)")
    parser.add_argument("--os-type", choices=("auto", "linux", "windows"),
                        default="auto",
                        help="guest OS family; auto = read from "
                             "DescribeInstances OSType")
    parser.add_argument("--incident-time", default="",
                        help="free-text incident time window from the "
                             "customer (echoed in the report)")
    parser.add_argument("--log-file", default="",
                        help="path to a text file containing "
                             "customer-provided log content (serial log, "
                             "journalctl/dmesg output, Event Viewer "
                             "export, hs_err_pid*.log ...). Read-only; "
                             "never executed")
    parser.add_argument("--symptom-text", default="",
                        help="the customer's own symptom wording (used "
                             "for adjacent-symptom/handoff detection)")
    parser.add_argument("--uid", default="",
                        help="optional account-UID label (auto-derived "
                             "when omitted and the derivation is declared)")
    parser.add_argument("--profile", default=None,
                        help="optional aliyun CLI credential profile name")
    parser.add_argument("--json", action="store_true",
                        help="emit the structured report as JSON")
    args = parser.parse_args()

    if not _REGION_RE.match(args.region_id):
        print("[ERROR] --region-id must be a plain region id like "
              "cn-hangzhou", file=sys.stderr)
        sys.exit(1)

    _cli.check_cli_available()

    rep = build_report(args)
    if args.json:
        print(json.dumps(rep, indent=2, default=str))
    else:
        render_human(rep)
    sys.exit(0 if rep["status"] in ("OK", "DEGRADED") else 1)


# ---------------------------------------------------------------------------
# Inline boundary assertions for the pure functions (normal / boundary /
# invalid inputs) -- a cheap contract test that runs on every import.
# ---------------------------------------------------------------------------

assert match_taxonomy_line("Out of memory: Killed process 1234 (node)") \
    == "oom-killed"
assert match_taxonomy_line("[ 2417.194189] INFO: task kcompactd0:32 blocked "
                           "for more than 120 seconds.") == "hung-task"
assert match_taxonomy_line("EXT4-fs (vda1): Remounting filesystem read-only") \
    == "fs-readonly"
assert match_taxonomy_line("EXT4-fs error (device vda1): errors=remount-ro") \
    == "fs-readonly"
assert match_taxonomy_line("Error 41, Kernel-Power: The system has "
                           "powered down unexpectedly") == "kernel-power-41"
assert match_taxonomy_line("Event Log 6008: the previous system shutdown "
                           "was unexpected") == "eventlog-6008"
assert match_taxonomy_line("# SIGSEGV (0xb) at pc=0x00007f..., pid=15572, "
                           "libzip.so") == "jvm-native-crash"
assert match_taxonomy_line("A fatal error has been detected by the Java "
                           "Runtime Environment: hs_err_pid15572.log") \
    == "jvm-native-crash"
assert match_taxonomy_line("Kernel panic - not syncing: VFS: Unable to "
                           "mount root fs") == "kernel-panic"
assert match_taxonomy_line("Run /init as init process") == "boot-stuck-init"
assert match_taxonomy_line("2026-08-12T22:32:00 InstanceFailure.Reboot "
                           "instance restart") == "reboot-event-line"
assert match_taxonomy_line("Job for mysqld.service failed because a timeout "
                           "was exceeded") == "systemd-timeout-db"
assert match_taxonomy_line("nothing interesting here") is None
assert match_taxonomy_line("") is None
assert split_instance_ids(["i-bp1abc123", "iZj6cgh5i6zo4", "bad id!"])[0] \
    == ["i-bp1abc123"]
assert extract_details("oom-killed",
                       [(1, "Out of memory: Killed process 91 (node)")],
                       "") == "killed process: node"
assert "8u402" in extract_details("jvm-native-crash",
                                  [(1, "# SIGSEGV")],
                                  'java version "1.8.0_144"')
assert "InstanceFailure.Reboot" in extract_details(
    "reboot-event-line",
    [(1, "InstanceFailure.Reboot recorded")], "")
assert detect_handoff("the site returns 502 after my instance crashed")
assert detect_handoff("") == []

if __name__ == "__main__":
    main()
