#!/usr/bin/env python3
"""os_eol_guide.py -- single entry point of alibabacloud-ecs-os-eol-guide.

Answers one vertical question set: which operating-system version an instance
is actually running, where that release sits in its support lifecycle, which
change path (in-place migration versus system-disk replacement) fits the
request, and whether a software failure is really an OS-support question.

Subcommands
  lifecycle      Lifecycle stage of a named distribution/version (no cloud
                 call, so it also works before purchase and without creds).
  assess         Read one instance from the cloud side and assess its OS.
  inventory      Batch OS lifecycle inventory across instances in a region.
  compat         Map a software failure message onto a known OS-support fact.
  path           Compare the two change paths for a source/target OS pair.
  scope          Check whether a symptom belongs to this skill at all.
  invocations    Review what Cloud Assistant already ran, and whether it
                 really succeeded.
  guest-reading  Dispatch ONE published in-guest query reading. Gated: needs
                 a confirmation repeating that exact command.
  availability   Report region resource availability, with its limits.

Every run ends with the contract lines:
  STATUS: OK | DEGRADED | FAIL
  NEXT_ACTION: <the single next step>

Security posture: authentication comes from the aliyun CLI default credential
chain only. This script takes no credential argument, prints no secret
material, issues only the actions in API_WHITELIST, and refuses any in-guest
command that is not a published query reading or arrives without its own
confirmation.
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import sys
import time

import _cli
from _constants import (
    AVAILABILITY_NOTES,
    CLI_TIMEOUT_SECONDS,
    CODE_CLI_UNAVAILABLE,
    CODE_IMPLICIT_DENY,
    CODE_INVALID_CREDENTIAL,
    CODE_NO_PERMISSION,
    COMPAT_CASES,
    CONSOLE_PATH_MIGRATION,
    CONSOLE_PATH_REPLACE,
    CROSS_FAMILY_CAVEAT,
    ECS_API_VERSION,
    EOL_SOURCE_URLS,
    GUEST_OUTPUT_MAX_CHARS,
    GUEST_POLL_INTERVAL_SECONDS,
    GUEST_READINGS,
    GUEST_RESULT_TIMEOUT_SECONDS,
    HANDOFF_RULES,
    INVOCATION_RECENT_COUNT,
    LIFECYCLE_STAGES,
    LIFECYCLE_TABLE,
    MAX_PAGES,
    MAX_PAGE_SIZE,
    MIGRATE_OS_RISKS,
    NEVER_EXECUTED,
    OS_TEXT_MAX_CHARS,
    PRODUCT_ECS,
    REPLACE_OS_RISKS,
    SNAPSHOT_FIRST_CHECKLIST,
    SUGGESTED_SUCCESSORS,
    VERIFY_NOTE,
    is_valid_instance_id,
    is_valid_os_text,
    is_valid_region,
)

# Polling stops on any of these per-instance outcomes.
TERMINAL_INVOCATION_STATES = (
    "Success", "Finished", "Failed", "Error", "Timeout", "Stopped",
    "Cancelled", "PartialFailed")

# States that mean "still in flight", so polling continues.
PENDING_INVOCATION_STATES = (
    "Running", "Pending", "Scheduled", "Stopping", "Invoking")

# Terminal states that are not a success: what "finished" and "worked" must
# be told apart by.
UNSUCCESSFUL_TERMINAL_STATES = frozenset(
    state for state in TERMINAL_INVOCATION_STATES
    if state not in ("Success", "Finished"))

_REGION_PLACEHOLDER = "cn-hangzhou"

# Quoted error or symptom text is bounded so a run stays cheap to reason
# about; an OS label uses the shared, much tighter limit from _constants.
MAX_ERROR_TEXT_CHARS = 4000


# ---------------------------------------------------------------------------
# Small helpers.
# ---------------------------------------------------------------------------


def as_list(value):
    """RPC JSON nests a single item as an object; normalise to a list."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def doc_url(key):
    """Render a cached source reference as a name plus its official link."""
    return "%s: %s" % (key, EOL_SOURCE_URLS.get(key, "no cached link"))


# ---------------------------------------------------------------------------
# OS label parsing: a console label or customer text in, a lifecycle entry out.
# ---------------------------------------------------------------------------

_FAMILY_ALIASES = (
    ("centos", ("centos",)),
    ("ubuntu", ("ubuntu",)),
    ("debian", ("debian",)),
    ("sles", ("sles", "suse")),
    ("rhel", ("red hat", "redhat", "rhel")),
    ("rocky", ("rocky",)),
    ("anolis", ("anolis",)),
    ("alinux", ("alibaba cloud linux", "alibabacloud linux", "alinux",
                "aliyun linux")),
    ("windows-server", ("windows server", "windows core", "winserver",
                        "win2003", "win2008", "win2012", "win2016",
                        "win2019", "win2022", "win2025", "windows")),
)

_YEAR_RE = re.compile(r"(20\d{2})")
_MAJOR_RE = re.compile(r"(\d{1,2})(?:\.\d+)?")
_STREAM_RE = re.compile(r"stream\s*(\d{1,2})")


def detect_family(text):
    lowered = (text or "").lower()
    for family, aliases in _FAMILY_ALIASES:
        if any(alias in lowered for alias in aliases):
            return family
    return None


def lookup_lifecycle(os_text):
    """Return the cached lifecycle entry for a free-form OS label.

    Nothing is estimated: an unrecognised family or an un-cached version
    yields stage UNKNOWN together with the page to confirm on.
    """
    text = (os_text or "").strip()
    result = {
        "input": text,
        "family": None,
        "release": None,
        "stage": "UNKNOWN",
        "stage_text": LIFECYCLE_STAGES["UNKNOWN"],
        "milestone": "",
        "doc_key": "eol_overview",
        "basis": "no recognised distribution in the supplied text",
    }
    if not text:
        result["basis"] = "no OS text supplied"
        return result
    family = detect_family(text)
    if not family:
        return result
    table = LIFECYCLE_TABLE[family]
    result["family"] = family
    result["doc_key"] = table.get("_doc") or "eol_overview"

    lowered = text.lower()
    entry = None
    release = None
    if family == "windows-server":
        year = _YEAR_RE.search(lowered)
        release = year.group(1) if year else None
        if release:
            entry = table.get("by_year", {}).get(release)
            result["basis"] = "cached Windows Server edition year %s" % release
    elif _STREAM_RE.search(lowered):
        stream = _STREAM_RE.search(lowered).group(1)
        release = "Stream %s" % stream
        entry = table.get("stream" + stream)
        result["basis"] = "cached CentOS Stream %s entry" % stream
    else:
        major = _MAJOR_RE.search(text)
        release = major.group(1) if major else None
        if release:
            entry = table.get("major", {}).get(release)
            result["basis"] = "cached major version %s for %s" % (release,
                                                                  family)
    result["release"] = release
    if entry is None:
        entry = table.get("default", {"stage": "UNKNOWN", "milestone": ""})
        if release:
            result["basis"] = ("no cached milestone for %s %s; reported as "
                               "unverified" % (family, release))
        else:
            result["basis"] = ("distribution recognised as %s but the text "
                               "carries no version or edition; reported as "
                               "unverified" % family)
    result["stage"] = entry.get("stage", "UNKNOWN")
    result["stage_text"] = LIFECYCLE_STAGES.get(result["stage"],
                                                LIFECYCLE_STAGES["UNKNOWN"])
    result["milestone"] = entry.get("milestone", "")
    return result


def os_family_of(os_text):
    return detect_family(os_text) or "unknown"


def _run_selftest():
    """Offline regression locks for the pure decision logic that feeds every
    EOL answer (family detection, cached lifecycle lookup, OS label parsing).
    No cloud call; expected stages are the values actually cached in
    _constants.LIFECYCLE_TABLE. Returns 0 when all hold, else 1."""
    rc = 0

    def expect(name, cond):
        nonlocal rc
        print(("PASS " if cond else "FAIL ") + name)
        if not cond:
            rc = 1

    # detect_family: aliases + negative
    expect("family: centos/ubuntu/winserver/alinux detected",
           (detect_family("CentOS 7.9"), detect_family("Ubuntu 22.04 LTS"),
            detect_family("Windows Server 2012 R2"),
            detect_family("Alibaba Cloud Linux 3"))
           == ("centos", "ubuntu", "windows-server", "alinux"))
    expect("family: unrecognised -> None (no false match)",
           detect_family("FreeBSD 13") is None and detect_family("") is None)

    # lookup_lifecycle: cached stages (values read from LIFECYCLE_TABLE)
    for text, fam, rel, stage in (
            ("CentOS 7", "centos", "7", "EOS"),
            ("Windows Server 2012 R2", "windows-server", "2012", "EOS"),
            ("Windows Server 2022", "windows-server", "2022", "SUPPORTED"),
            ("Alibaba Cloud Linux 3", "alinux", "3", "SUPPORTED"),
            ("Ubuntu 14.04", "ubuntu", "14", "EOS"),
            ("Debian 9", "debian", "9", "EOS")):
        r = lookup_lifecycle(text)
        expect("lifecycle: %s -> %s/%s/%s" % (text, fam, rel, stage),
               r["family"] == fam and r["release"] == rel
               and r["stage"] == stage and r["stage"] != "UNKNOWN")

    # CentOS Stream branch: regex must capture the stream number as release
    st = lookup_lifecycle("CentOS Stream 8")
    expect("lifecycle: CentOS Stream 8 parsed as centos/Stream 8",
           st["family"] == "centos" and st["release"] == "Stream 8")

    # unknown distribution and empty input must be UNKNOWN, never a guess
    uk = lookup_lifecycle("Some Oddbox 4.5")
    expect("lifecycle: unrecognised family -> UNKNOWN, no milestone guess",
           uk["family"] is None and uk["stage"] == "UNKNOWN"
           and "no recognised distribution" in uk["basis"])
    em = lookup_lifecycle("")
    expect("lifecycle: empty text -> UNKNOWN with explicit no-OS basis",
           em["stage"] == "UNKNOWN" and "no OS text supplied" in em["basis"])

    # instance_os_label: prefer English, fall back, handle empty (parse path)
    expect("label: OSNameEn preferred over OSName",
           instance_os_label({"OSNameEn": "CentOS 7.9", "OSName": "中文名"})
           == ("CentOS 7.9", "OSNameEn"))
    expect("label: falls back to OSName when no English field",
           instance_os_label({"OSName": "Windows Server 2008"})
           == ("Windows Server 2008", "OSName"))
    expect("label: missing/None -> empty pair, no exception",
           instance_os_label(None) == ("", "")
           and instance_os_label({}) == ("", ""))
    return rc


# ---------------------------------------------------------------------------
# Report assembly.
# ---------------------------------------------------------------------------


class Report(object):
    """Accumulates sections and renders them for a human or for an agent.

    Any limitation or warning downgrades OK to DEGRADED, and a failed
    required step sets FAIL, so the contract line always matches the evidence
    actually gathered.
    """

    def __init__(self, command):
        self.command = command
        self.sections = []
        self.findings = []
        self.limitations = []
        self.warnings = []
        self.suggestions = []
        self.next_action = ""
        self.failed = False

    def section(self, title, lines=()):
        lines = [str(x) for x in lines if str(x)]
        self.sections.append((title, lines))
        return lines

    def finding(self, text):
        self.findings.append(str(text))

    def limitation(self, text):
        self.limitations.append(str(text))

    def warn(self, text):
        self.warnings.append(str(text))
        _cli.warn(text)

    def suggest(self, text):
        self.suggestions.append(str(text))

    @property
    def status(self):
        if self.failed:
            return "FAIL"
        if self.limitations or self.warnings:
            return "DEGRADED"
        return "OK"

    def to_json(self):
        return {
            "command": self.command,
            "status": self.status,
            "sections": [{"title": title, "lines": lines}
                         for title, lines in self.sections],
            "findings": self.findings,
            "limitations": self.limitations,
            "warnings": self.warnings,
            "suggestions": self.suggestions,
            "next_action": self.next_action,
        }

    def render(self, as_json=False):
        if as_json:
            print(json.dumps(self.to_json(), indent=2,
                             ensure_ascii=False))
        else:
            print("=" * 72)
            print("ECS OS version and lifecycle assessment  (%s)"
                  % self.command)
            print("=" * 72)
            for title, lines in self.sections:
                print("\n%s" % title)
                for line in lines:
                    print("  %s" % line)
            if self.findings:
                print("\nKey findings")
                for item in self.findings:
                    print("  * %s" % item)
            if self.suggestions:
                print("\nSuggested next steps (guidance only; this skill "
                      "changes nothing on its own)")
                for item in self.suggestions:
                    print("  - %s" % item)
            if self.limitations:
                print("\nEvidence gaps and limits of this answer")
                for item in self.limitations:
                    print("  ! %s" % item)
            if self.warnings:
                print("\nWarnings")
                for item in self.warnings:
                    print("  ! %s" % item)
        print("\nSTATUS: %s" % self.status)
        print("NEXT_ACTION: %s" % (self.next_action or "none"))


# ---------------------------------------------------------------------------
# Cloud evidence helpers (every call goes through _cli.run_cli).
# ---------------------------------------------------------------------------


def instance_os_label(instance):
    """Prefer the English label, and report which field it came from."""
    for field in ("OSNameEn", "OSName"):
        value = str((instance or {}).get(field) or "").strip()
        if value:
            return value, field
    return "", ""


def describe_instance(session_id, region, instance_id, timeout):
    body = _cli.run_cli(
        PRODUCT_ECS, "DescribeInstances",
        {"RegionId": region, "InstanceIds": json.dumps([instance_id]),
         "PageSize": "10", "PageNumber": "1"},
        session_id=session_id, timeout=timeout)
    items = as_list(_cli.dig(body, "Instances.Instance"))
    for item in items:
        if str(item.get("InstanceId") or "") == instance_id:
            return item
    return items[0] if items else None


def describe_instances_page(session_id, region, page, timeout):
    body = _cli.run_cli(
        PRODUCT_ECS, "DescribeInstances",
        {"RegionId": region, "PageSize": str(MAX_PAGE_SIZE),
         "PageNumber": str(page)},
        session_id=session_id, timeout=timeout)
    return as_list(_cli.dig(body, "Instances.Instance"))


def describe_status(session_id, region, instance_id, timeout):
    body = _cli.run_cli(
        PRODUCT_ECS, "DescribeInstanceStatus",
        {"RegionId": region, "InstanceId.1": instance_id, "PageSize": "10"},
        session_id=session_id, timeout=timeout)
    for item in as_list(_cli.dig(body, "InstanceStatuses.InstanceStatus")):
        if str(item.get("InstanceId") or "") == instance_id:
            return str(item.get("Status") or "")
    return ""


def cloud_assistant_status(session_id, region, instance_id, timeout, report):
    """Report agent readiness, or None when the check itself is unavailable."""
    try:
        body = _cli.run_cli(
            PRODUCT_ECS, "DescribeCloudAssistantStatus",
            {"RegionId": region, "InstanceId.1": instance_id},
            session_id=session_id, timeout=timeout)
    except _cli.CliError as exc:
        report.warn("Cloud Assistant readiness unknown (%s)" % exc.code)
        return None
    items = as_list(_cli.dig(body, "InstanceCloudAssistantStatusSet"
                                  ".InstanceCloudAssistantStatus"))
    for item in items:
        if str(item.get("InstanceId") or "") in (instance_id, ""):
            ready = str(item.get("CloudAssistantStatus") or "").lower()
            return {"ready": ready in ("true", "1"),
                    "os_type": item.get("OSType"),
                    "version": item.get("CloudAssistantVersion"),
                    "last_invoked": item.get("LastInvokedTime")}
    return {"ready": False, "os_type": None, "version": None,
            "last_invoked": None}


def decode_output(value):
    """Cloud Assistant output arrives base64-encoded or as plain text.

    Long output is cut with a visible marker instead of silently.
    """
    text = str(value or "").strip()
    if not text:
        return ""
    decoded = None
    try:
        decoded = base64.b64decode(text, validate=True).decode(
            "utf-8", "replace")
    except Exception:
        decoded = None
    if decoded is None:
        decoded = text
    decoded = _cli.mask_secrets(decoded)
    if len(decoded) > GUEST_OUTPUT_MAX_CHARS:
        decoded = (decoded[:GUEST_OUTPUT_MAX_CHARS]
                   + "\n... [truncated at %d characters]"
                   % GUEST_OUTPUT_MAX_CHARS)
    return decoded.strip()


def format_invocation(item, one, state):
    lines = [
        "InvocationStatus : %s" % state,
        "ExitCode         : %s" % one.get("ExitCode", "(not returned)"),
        "ErrorInfo        : %s" % (one.get("ErrorInfo")
                                   or one.get("ErrorDesc") or "-"),
        "Repeats          : %s" % (item.get("TimedInvocationCount")
                                   or "(not returned)"),
    ]
    output = decode_output(one.get("Output"))
    if output:
        lines.append("Output:")
        lines.extend("    %s" % line for line in output.splitlines())
    else:
        lines.append("Output: (empty)")
    return lines


def wait_for_invocation(session_id, region, invoke_id, instance_id, timeout,
                        report):
    """Poll the invocation until the target instance reaches an end state."""
    deadline = time.time() + GUEST_RESULT_TIMEOUT_SECONDS
    notified = set()
    while True:
        try:
            body = _cli.run_cli(
                PRODUCT_ECS, "DescribeInvocations",
                {"RegionId": region, "InvokeId": invoke_id,
                 "IncludeOutput": "true"},
                session_id=session_id, timeout=timeout)
        except _cli.CliError as exc:
            report.warn("result poll failed (%s); reporting what is known"
                        % exc.code)
            return None
        for item in as_list(_cli.dig(body, "Invocations.Invocation")):
            for one in as_list(_cli.dig(item,
                                         "InvokeInstances.InvokeInstance")):
                if str(one.get("InstanceId") or "") not in ("", instance_id):
                    continue
                state = str(one.get("InvocationStatus") or "")
                if state in TERMINAL_INVOCATION_STATES:
                    return {"lines": format_invocation(item, one, state),
                            "status": state}
                if state and state not in PENDING_INVOCATION_STATES \
                        and state not in notified:
                    notified.add(state)
                    report.warn("unexpected invocation status '%s'; polling "
                                "continues until the deadline" % state)
        if time.time() >= deadline:
            report.limitation("No terminal result within %ss; the command "
                              "may still be running or the agent may be "
                              "unreachable." % GUEST_RESULT_TIMEOUT_SECONDS)
            return None
        time.sleep(GUEST_POLL_INTERVAL_SECONDS)


# ---------------------------------------------------------------------------
# Knowledge-only subcommands.
# ---------------------------------------------------------------------------


def match_compat(text):
    """Return the cached OS-versus-software facts matching quoted text.

    A case matches when every marker of at least one of its groups appears,
    case-insensitively. Nothing is inferred beyond the words supplied.
    """
    lowered = (text or "").lower()
    matched = []
    for case in COMPAT_CASES:
        for group in case["markers"]:
            if all(marker.lower() in lowered for marker in group):
                matched.append(case)
                break
    return matched


def render_compat_matches(report, matched):
    lines = []
    for case in matched:
        lines.append("[%s]" % case["id"])
        lines.append("Finding : %s" % case["finding"])
        lines.append("Options : %s" % case["options"])
        lines.append("Docs    : %s" % ", ".join(doc_url(k) for k in
                                                case["doc"]))
    report.section("Known OS-versus-software facts matched", lines)
    for case in matched:
        report.finding("%s: the OS-support axis is involved; see the case "
                       "above" % case["id"])


def cmd_lifecycle(args, report, ctx):
    info = lookup_lifecycle(args.os_text)
    family = info["family"]
    report.section("Requested release", [
        "OS text       : %s" % (info["input"] or "(none)"),
        "Family        : %s" % (family or "not recognised"),
        "Release       : %s" % (info["release"] or "not recognised"),
    ])
    report.section("Lifecycle assessment", [
        "Stage         : %s" % info["stage"],
        "What it means : %s" % info["stage_text"],
        "Milestone     : %s" % (info["milestone"] or "not cached"),
        "Basis         : %s" % info["basis"],
        "Official page : %s" % doc_url(info["doc_key"]),
    ])
    report.limitation(VERIFY_NOTE)
    if family:
        report.section("Selection guidance", [
            "Successor    : %s" % SUGGESTED_SUCCESSORS.get(
                family, "not cached"),
            "Availability : %s" % AVAILABILITY_NOTES.get(
                family, AVAILABILITY_NOTES["default"]),
        ])
    else:
        report.finding("The distribution could not be recognised from the "
                       "text supplied, so no lifecycle claim is made.")
        report.suggest("Re-run with the exact label from the console, or "
                       "with an in-guest query reading such as the published "
                       "os-release reading.")
    if args.software:
        report.section("Software requirement stated", [
            "Software      : %s" % args.software,
            "How to read it: the vendor's own supported-systems matrix "
            "decides; this skill reports the OS axis only.",
        ])
        matched = match_compat("%s %s" % (args.software, args.os_text or ""))
        if matched:
            render_compat_matches(report, matched)
        else:
            report.limitation("No cached OS-versus-software fact matched "
                              "this request; the vendor matrix is the "
                              "authority and must be read there.")
    report.next_action = ("Confirm the milestone on the official page, then "
                          "compare the change paths: scripts/os_eol_guide.py "
                          "path")
    return report


def cmd_compat(args, report, ctx):
    text = args.text or ""
    if args.os_text:
        text = "%s %s" % (text, args.os_text)
    matched = match_compat(text)
    if matched:
        render_compat_matches(report, matched)
        report.limitation("Third-party support matrices belong to the "
                          "software vendor. The facts above are cached from "
                          "the public-image known-issues page and from "
                          "resolved support cases, so re-confirm the current "
                          "matrix before quoting any of them as final.")
    else:
        report.finding("No cached OS-support fact matched this text, so it "
                       "must not be attributed to the operating system.")
        report.suggest("Collect the exact error output plus the in-guest "
                       "release reading and re-run, or check the scope "
                       "subcommand to see whether the symptom belongs to a "
                       "different diagnosis path.")
    report.section("Attribution discipline", [
        "Name the cause first, then the actionable options, then the "
        "document each claim rests on.",
        "Where a fact is not evidenced, say it is unverified and give the "
        "official page instead of a date or a version number.",
    ])
    report.next_action = ("Decide the change path: python3 "
                          "scripts/os_eol_guide.py path --source-os "
                          "\"<current>\" --target-os \"<target>\"")
    return report


def cmd_path(args, report, ctx):
    source = args.source_os or ""
    target = args.target_os or ""
    source_family = os_family_of(source)
    target_family = os_family_of(target)
    source_info = lookup_lifecycle(source)
    target_info = lookup_lifecycle(target) if target else None
    report.section("Requested change", [
        "Source        : %s (family %s, stage %s)"
        % (source or "(not given)", source_family, source_info["stage"]),
        "Target        : %s%s" % (
            target or "(not given)",
            "" if not target_info else
            " (family %s, stage %s)" % (target_info["family"],
                                        target_info["stage"])),
        "Keep data     : %s" % ("yes" if args.keep_data else "not stated"),
    ])
    report.section("Option A - operating-system migration (in place)", [
        "Intent: change the OS while keeping the system disk, so data "
        "survives; still officially high-risk, so snapshot first.",
        CONSOLE_PATH_MIGRATION,
    ])
    report.section("Option A risks", ["- %s" % r for r in MIGRATE_OS_RISKS])
    report.section("Option B - replace the operating system (new image on "
                   "the system disk)", [
        "Intent: install a fresh image. Nothing inside the old system disk "
        "survives.",
        CONSOLE_PATH_REPLACE,
    ])
    report.section("Option B risks", ["- %s" % r for r in REPLACE_OS_RISKS])
    report.section("How to choose", [
        NEVER_EXECUTED,
        "Whether a specific source-and-target pair can be migrated is "
        "decided by the automatic compatibility check in the console and by "
        + doc_url("os_migration") + " - never by assumption.",
    ])
    same_lineage = (source_family == target_family
                    and source_family not in (None, "unknown"))
    cross_family = (not same_lineage
                    and "unknown" not in (source_family, target_family))
    if same_lineage:
        report.finding("Same distribution family: an in-place migration is "
                       "the path to evaluate first, subject to the console "
                       "compatibility check.")
    if cross_family:
        report.finding("Cross-family change (%s to %s): applications and "
                       "databases do not port losslessly, so plan a "
                       "reinstall on the target and confirm the target image "
                       "can actually be selected in the console."
                       % (source_family, target_family))
        report.limitation(CROSS_FAMILY_CAVEAT)
    if args.keep_data and cross_family:
        report.finding("The request is to keep data while changing family. "
                       "Say plainly that no lossless cross-family route "
                       "exists (support case 000DGRDXG9) before any snapshot "
                       "is taken.")
    report.section("Snapshot-first checklist (before either option)",
                   ["%d. %s" % (index + 1, item) for index, item
                    in enumerate(SNAPSHOT_FIRST_CHECKLIST)])
    report.section("Documentation", [doc_url(key) for key in (
        "os_migration", "replace_os", "os_migration_smc", "create_snapshot",
        "snapshot_billing")])
    if target_info and target_info["stage"] == "UNKNOWN":
        report.limitation("The target release has no cached lifecycle entry; "
                          "confirm it on the official page before "
                          "recommending it.")
    if not source or not target:
        report.limitation("Source and/or target OS was not supplied, so the "
                          "family judgement is incomplete: ask for both "
                          "labels before recommending a path.")
        report.next_action = ("Collect the current and target OS labels, "
                              "then re-run: python3 scripts/os_eol_guide.py "
                              "path --source-os \"<current>\" --target-os "
                              "\"<target>\" --keep-data")
    else:
        report.next_action = ("Give the customer the chosen path plus the "
                              "snapshot-first checklist; once the snapshot "
                              "status is Available, the customer performs "
                              "the change in the console")
    return report


def match_handoff(text):
    lowered = (text or "").lower()
    matched = []
    for rule in HANDOFF_RULES:
        for group in rule["markers"]:
            if all(marker.lower() in lowered for marker in group):
                matched.append(rule)
                break
    return matched


def cmd_scope(args, report, ctx):
    matched = match_handoff(args.text or "")
    if matched:
        lines = []
        for rule in matched:
            lines.append("[%s] -> %s" % (rule["id"], rule["target"]))
            lines.append(rule["message"])
        report.section("Out-of-scope symptoms detected", lines)
        for rule in matched:
            report.finding("%s belongs to %s" % (rule["id"], rule["target"]))
        report.next_action = ("Hand off with the message above; this skill "
                              "adds no diagnosis on that axis")
    else:
        report.finding("No out-of-scope marker found, so the request stays "
                       "on the OS-version and lifecycle axis.")
        report.next_action = ("Continue with lifecycle, assess or path, and "
                              "with compat when an error message is "
                              "available")
    return report


# ---------------------------------------------------------------------------
# Cloud-backed subcommands.
# ---------------------------------------------------------------------------


def cmd_assess(args, report, ctx):
    instance = ctx["instance"]
    label, field = instance_os_label(instance)
    info = lookup_lifecycle(label or args.os_text)
    report.section("Instance identity (cloud side)", [
        "InstanceId    : %s" % instance.get("InstanceId"),
        "Name          : %s" % (instance.get("InstanceName") or "(unnamed)"),
        "Region        : %s" % ctx["region"],
        "Zone          : %s" % (instance.get("ZoneId") or "(not returned)"),
        "Instance type : %s" % (instance.get("InstanceType")
                                or "(not returned)"),
        "ImageId       : %s" % (instance.get("ImageId") or "(not returned)"),
        "OS label      : %s [from field %s]" % (label or "(not returned)",
                                                field or "none"),
        "Status        : %s" % (ctx.get("status") or "(not returned)"),
        "Network       : %s" % (instance.get("InstanceNetworkType")
                                or "(not returned)"),
    ])
    if not label:
        report.limitation("DescribeInstances returned no OS label for this "
                          "instance, so the lifecycle stage cannot be derived "
                          "from the cloud side; an in-guest query reading is "
                          "needed.")
    if args.os_text and label and args.os_text.strip() != label.strip():
        report.section("Customer-supplied label differs", [
            "Text          : %s" % args.os_text,
            "Cloud label   : %s" % label,
            "Handling      : treat the disagreement itself as the question: "
            "first confirm the session really targets this instance, then "
            "follow references/software-os-compat-cases.md and the official "
            "calibration page (%s)." % doc_url("calibrate_os"),
        ])
    report.section("Lifecycle assessment", [
        "Family        : %s" % (info["family"] or "not recognised"),
        "Release       : %s" % (info["release"] or "not recognised"),
        "Stage         : %s" % info["stage"],
        "What it means : %s" % info["stage_text"],
        "Milestone     : %s" % (info["milestone"] or "not cached"),
        "Official page : %s" % doc_url(info["doc_key"]),
    ])
    report.limitation(VERIFY_NOTE)
    if info["family"]:
        report.section("Selection guidance", [
            "Successor    : %s" % SUGGESTED_SUCCESSORS.get(
                info["family"], "not cached"),
            "Availability : %s" % AVAILABILITY_NOTES.get(
                info["family"], AVAILABILITY_NOTES["default"]),
        ])
    state = (ctx.get("status") or "").lower()
    if state and state not in ("running", "stopped"):
        report.finding("The instance is in state %s, which is an "
                       "instance-lifecycle question rather than an "
                       "operating-system one: resolve that first, then "
                       "return here." % state)
    ca = ctx.get("assistant")
    if ca is not None:
        report.section("Cloud Assistant readiness", [
            "Agent ready   : %s" % ("yes" if ca.get("ready") else "no"),
            "Reported OS   : %s" % (ca.get("os_type") or "(unknown)"),
            "Agent version : %s" % (ca.get("version") or "(not returned)"),
            "Last invoked  : %s" % (ca.get("last_invoked")
                                    or "(not returned)"),
        ])
        if not ca.get("ready"):
            report.limitation("Cloud Assistant is not reporting ready, so an "
                              "in-guest reading may fail; ask the customer "
                              "to run the command manually and paste the "
                              "output instead.")
    report.section("Optional in-guest cross-check (gated)", [
        "The cloud label is what the image recorded, not necessarily what "
        "the running system reports. One published query reading can be "
        "dispatched, but only with a confirmation that repeats the exact "
        "command:",
        "  python3 scripts/os_eol_guide.py guest-reading --region-id %s "
        "--instance-id %s --reading <id> --confirm \"<that exact command>\""
        % (ctx["region"], instance.get("InstanceId")),
        "Published readings: %s" % ", ".join(r["id"] for r in GUEST_READINGS),
    ])
    if args.software:
        matched = match_compat("%s %s" % (args.software, label or ""))
        if matched:
            render_compat_matches(report, matched)
        else:
            report.limitation("No cached OS-versus-software fact matched "
                              "%s; the vendor matrix decides and must be "
                              "read there." % args.software)
    report.finding("%s is at lifecycle stage %s" % (label or "This OS",
                                                   info["stage"]))
    report.next_action = ("Compare the change paths before any action: "
                          "python3 scripts/os_eol_guide.py path --source-os "
                          "\"%s\" --target-os <target>"
                          % (label or info["input"] or "<current>"))
    return report


def cmd_inventory(args, report, ctx):
    items = as_list(ctx.get("instances"))
    rows = []
    counts = {}
    doc_keys = set()
    stale = []
    for item in items:
        label, field = instance_os_label(item)
        info = lookup_lifecycle(label)
        counts[info["stage"]] = counts.get(info["stage"], 0) + 1
        doc_keys.add(info["doc_key"])
        instance_id = str(item.get("InstanceId") or "?")
        rows.append("%s | %s | state=%s | %s | stage %s | %s" % (
            instance_id,
            item.get("InstanceName") or "(unnamed)",
            item.get("Status") or "?",
            label or "(no OS label returned)",
            info["stage"],
            info["family"] or "unrecognised distribution"))
        if info["stage"] in ("EOS", "ELS"):
            stale.append("%s (%s)" % (instance_id, label or "unknown OS"))
    report.section("Per-instance OS inventory (%d instance(s))" % len(rows),
                   rows or ["(no instances returned)"])
    report.section("Stage distribution",
                   ["%s: %d" % (stage, counts[stage])
                    for stage in sorted(counts)] or ["(empty)"])
    report.section("Authority for every milestone quoted",
                   [doc_url(key) for key in sorted(doc_keys)]
                   + [VERIFY_NOTE])
    if stale:
        report.finding("At end-of-support or extended-life stage, therefore "
                       "on the action list: %s" % ", ".join(stale))
    if not rows:
        report.limitation("No instances were returned for this region, so "
                          "the inventory is empty rather than all-clear.")
    report.next_action = ("Assess one instance in detail: python3 "
                          "scripts/os_eol_guide.py assess --region-id %s "
                          "--instance-id <id>" % ctx["region"])
    return report


def cmd_invocations(args, report, ctx):
    body = _cli.run_cli(
        PRODUCT_ECS, "DescribeInvocations",
        {"RegionId": ctx["region"], "InstanceId": args.instance_id,
         "PageSize": "10", "PageNumber": "1"},
        session_id=ctx["session_id"], timeout=args.timeout)
    items = as_list(_cli.dig(body, "Invocations.Invocation"))
    rows = []
    for item in items[:INVOCATION_RECENT_COUNT]:
        targets = as_list(_cli.dig(item, "InvokeInstances.InvokeInstance"))
        per_instance = ", ".join(
            "%s=%s exit=%s err=%s" % (
                one.get("InstanceId") or "?",
                one.get("InvocationStatus") or "?",
                one.get("ExitCode", "?"),
                one.get("ErrorInfo") or one.get("ErrorDesc") or "-")
            for one in targets) or "(no target reported)"
        rows.append("%s | %s | %s | invoke=%s | %s" % (
            item.get("InvokeId") or "?",
            item.get("CreateTime") or "?",
            (str(item.get("CommandName") or "?"))[:40],
            item.get("InvokeStatus") or "?",
            per_instance))
    report.section("Recent Cloud Assistant invocations on this instance",
                   rows or ["(none returned)"])
    report.section("Why this matters", [
        "A finished invocation is not necessarily a successful one: the "
        "per-instance InvocationStatus and ExitCode carry the real outcome "
        "(support case 00021RT80D, where the failing line sat above the last "
        "line of output and was missed).",
    ])
    for item, row in zip(items[:INVOCATION_RECENT_COUNT], rows):
        states = {str(one.get("InvocationStatus") or "")
                  for one in as_list(_cli.dig(
                      item, "InvokeInstances.InvokeInstance"))}
        if states & UNSUCCESSFUL_TERMINAL_STATES:
            report.finding("Invocation %s did not complete successfully; "
                           "read its error detail before concluding that the "
                           "driver, migration or install step worked."
                           % row.split(" | ")[0])
    if not rows:
        report.limitation("No invocation history was returned, so a previous "
                          "Cloud Assistant step cannot be verified from the "
                          "cloud side.")
    report.next_action = ("If the history is inconclusive, take one "
                          "published in-guest query reading (guest-reading) "
                          "or ask the customer to paste the command output")
    return report


def published_reading(reading_id):
    for reading in GUEST_READINGS:
        if reading["id"] == reading_id:
            return reading
    return None


def refuse_outside_whitelist(report, reading_id, confirm_value, reason):
    """Reject anything that is not one published reading, verbatim."""
    report.failed = True
    lines = report.section("Refused: outside the published reading list", [
        "Requested reading   : %s" % (reading_id or "(none)"),
        "Given confirmation: %s" % (confirm_value or "(none)"),
        "Reason            : %s" % reason,
        "Only the published query readings below may be dispatched, and the "
        "confirmation must repeat the chosen command exactly.",
    ])
    for reading in GUEST_READINGS:
        lines.append("%-26s %s" % (reading["id"], reading["command"]))
    report.finding("Execution refused, and nothing was sent to the instance.")
    report.suggest("Run the command inside the instance yourself and paste "
                   "the output, or pick a published reading and re-run with "
                   "--confirm set to that exact command text.")
    report.next_action = ("Re-run with --reading <published id> and "
                          "--confirm \"<that exact command>\"")


def cmd_guest_reading(args, report, ctx):
    reading = published_reading(args.reading)
    if reading is None:
        refuse_outside_whitelist(report, args.reading, args.confirm,
                                 "no published reading has this id")
        return report
    if (args.confirm or "").strip() != reading["command"].strip():
        refuse_outside_whitelist(
            report, args.reading, args.confirm,
            "the confirmation does not repeat this reading's exact command")
        return report

    assistant = ctx.get("assistant")
    if assistant is not None and not assistant.get("ready"):
        report.failed = True
        report.section("Not dispatched: Cloud Assistant is not ready", [
            "Agent reported ready : no",
            "Without a live agent the command cannot reach the instance, so "
            "no dispatch was attempted.",
        ])
        report.next_action = ("Ask the customer to run this command inside "
                              "the instance and paste the output: %s"
                              % reading["command"])
        return report

    report.section("Confirmed dispatch", [
        "Reading        : %s" % reading["id"],
        "Command        : %s" % reading["command"],
        "What it does   : %s" % reading["purpose"],
        "Change scope   : none; this query only prints values",
        "Reversibility  : nothing is written, so nothing needs undoing",
        "Target         : instance %s in %s" % (args.instance_id,
                                                ctx["region"]),
        "Confirmation   : repeats the exact command and covers this call "
        "only",
    ])
    body = _cli.run_cli(
        PRODUCT_ECS, "RunCommand",
        {"RegionId": ctx["region"],
         "Type": reading["command_type"],
         "CommandContent": reading["command"],
         "Name": "os-eol-guide-%s" % reading["id"],
         "Description": "One published OS query reading",
         "InstanceId.1": args.instance_id,
         "Timeout": str(GUEST_RESULT_TIMEOUT_SECONDS)},
        session_id=ctx["session_id"], timeout=args.timeout,
        confirmation=reading["command"])
    invoke_id = str(body.get("InvokeId") or "")
    report.section("Dispatch accepted by Cloud Assistant", [
        "InvokeId       : %s" % (invoke_id or "(not returned)"),
    ])
    if not invoke_id:
        report.failed = True
        report.limitation("No InvokeId was returned, so the result cannot be "
                          "tracked from here.")
        report.next_action = ("Open the Cloud Assistant page for this "
                              "instance in the console, and ask the customer "
                              "to run the command manually")
        return report
    outcome = wait_for_invocation(ctx["session_id"], ctx["region"], invoke_id,
                                  args.instance_id, args.timeout, report)
    if outcome is None:
        report.next_action = ("Re-run: python3 scripts/os_eol_guide.py "
                              "invocations --region-id %s --instance-id %s"
                              % (ctx["region"], args.instance_id))
        return report
    report.section("In-guest reading", outcome["lines"])
    report.section("Cross-check against the cloud label", [
        "Cloud side reports : %s" % (ctx.get("cloud_label")
                                     or "(not fetched)"),
        "If the two disagree, first confirm the session really targets this "
        "instance, then follow the official calibration flow: "
        + doc_url("calibrate_os"),
    ])
    report.next_action = ("Compare this reading with the lifecycle stage "
                          "from scripts/os_eol_guide.py assess, then give "
                          "the customer the path comparison")
    return report


def cmd_availability(args, report, ctx):
    params = {"RegionId": ctx["region"],
              "DestinationResource": args.destination_resource}
    for key, value in (("InstanceType", args.instance_type),
                       ("ZoneId", args.zone_id),
                       ("InstanceChargeType", args.instance_charge_type)):
        if value:
            params[key] = value
    body = _cli.run_cli(PRODUCT_ECS, "DescribeAvailableResource", params,
                        session_id=ctx["session_id"], timeout=args.timeout)
    lines = []
    for zone in as_list(_cli.dig(body, "AvailableZones.AvailableZone")):
        lines.append("%s | status=%s | category=%s" % (
            zone.get("ZoneId") or "(region level)",
            zone.get("Status") or "?",
            zone.get("StatusCategory") or "?"))
    report.section("Available resource (%s)" % args.destination_resource,
                   lines or ["(no availability entries returned)"])
    report.limitation("This call reports general resource availability for "
                      "the region and destination resource. It does not "
                      "confirm that a particular operating-system image or "
                      "version can be selected: "
                      + AVAILABILITY_NOTES["default"])
    report.section("Image and edition facts", [
        doc_url("public_images"),
        "Community distributions such as Anolis OS and AlmaLinux are "
        "upstream-maintained with the image site offering an entry only, "
        "and no ISO form is published for Alibaba Cloud Linux (support case "
        "000F4RP6C8; the current site notice is authoritative).",
    ])
    report.next_action = ("Verify the exact image in the console image list "
                          "for this region before promising it to the "
                          "customer")
    return report


# ---------------------------------------------------------------------------
# Shared argument validation and failure handling.
# ---------------------------------------------------------------------------


def validate_text_inputs(report, args):
    """Reject oversized free text before any work: an OS label is short, and
    an error quote gets a larger but still bounded budget."""
    for name in ("os_text", "source_os", "target_os", "software"):
        value = getattr(args, name, None)
        if value and not is_valid_os_text(value):
            report.failed = True
            report.section("Rejected: %s is too long" % name, [
                "Expected at most %d characters describing an "
                "operating system or a software stack, got %d."
                % (OS_TEXT_MAX_CHARS, len(value)),
                "No cloud call was made.",
            ])
            report.next_action = ("Shorten the value to the OS or software "
                                  "name and version, then re-run")
            return False
    text = getattr(args, "text", None)
    if text and len(text) > MAX_ERROR_TEXT_CHARS:
        report.failed = True
        report.section("Rejected: --text is too long", [
            "Expected at most %d characters of error or symptom text, got "
            "%d." % (MAX_ERROR_TEXT_CHARS, len(text)),
            "Quote the failing command output itself, not the whole log.",
            "No cloud call was made.",
        ])
        report.next_action = ("Re-run with the specific error text, or write "
                              "the log to a file and quote the failing "
                              "lines")
        return False
    return True


def record_call_failure(report, subject, exc):
    """A failed required call ends the run, naming exactly what is missing."""
    report.failed = True
    report.section("Cloud call failed: %s" % subject, [
        "Error code    : %s" % exc.code,
        "Detail        : %s" % exc.message,
    ])
    if exc.code in (CODE_NO_PERMISSION, CODE_IMPLICIT_DENY):
        report.finding("The configured identity lacks the permission named in "
                       "the detail above. Attach only the actions listed in "
                       "references/ram-policies.md; nothing else is needed by "
                       "this skill.")
        report.next_action = ("Grant the failing action, named above, to this "
                              "identity in RAM (ECS API version %s), then "
                              "re-run the same command" % ECS_API_VERSION)
    elif exc.code == CODE_INVALID_CREDENTIAL:
        report.finding("The configured credential is not usable.")
        report.next_action = ("Configure the aliyun CLI default credential "
                              "chain with aliyun configure and re-run; never "
                              "place credential values in a command line or "
                              "a file")
    elif exc.code == CODE_CLI_UNAVAILABLE:
        report.next_action = ("Install the aliyun CLI, run aliyun configure, "
                              "then re-run")
    else:
        report.next_action = ("Retry the same command; if it persists, "
                              "check the region id and the instance state in "
                              "the console")
    report.limitation("No assessment is produced without this evidence; "
                      "nothing is guessed in its place.")


def collect_instances(args, report):
    wanted = [x.strip() for x in (args.instance_ids or "").split(",")
              if x.strip()]
    bad = [x for x in wanted if not is_valid_instance_id(x)]
    if bad:
        report.failed = True
        report.section("Rejected: invalid instance ids",
                       ["Not valid ECS instance ids: %s" % ", ".join(bad)])
        report.next_action = ("Correct the ids and re-run, or list the "
                              "region with: python3 scripts/os_eol_guide.py "
                              "inventory --region-id %s" % args.region_id)
        return []
    if wanted:
        body = _cli.run_cli(
            PRODUCT_ECS, "DescribeInstances",
            {"RegionId": args.region_id, "InstanceIds": json.dumps(wanted),
             "PageSize": str(MAX_PAGE_SIZE)},
            session_id=args.session_id, timeout=args.timeout)
        return as_list(_cli.dig(body, "Instances.Instance"))
    items = []
    page = 1
    truncated = False
    while page <= MAX_PAGES:
        batch = describe_instances_page(args.session_id, args.region_id, page,
                                       args.timeout)
        items.extend(batch)
        if len(batch) < MAX_PAGE_SIZE:
            break
        page += 1
    else:
        truncated = True
    if truncated:
        report.limitation("Stopped after %d pages (%d instances), so the "
                          "inventory may be incomplete for very large "
                          "accounts; narrow it with --instance-ids."
                          % (MAX_PAGES, len(items)))
    return items


# ---------------------------------------------------------------------------
# Argument parsing.
# ---------------------------------------------------------------------------


def build_parser():
    parser = argparse.ArgumentParser(
        prog="os_eol_guide.py",
        description="Assess ECS operating-system versions: support lifecycle "
                    "stage, replacement or migration path, and OS-versus-"
                    "software compatibility facts.")
    sub = parser.add_subparsers(dest="command")

    def common(sp, cloud=False):
        sp.add_argument("--json", action="store_true",
                        help="machine-readable output")
        sp.add_argument("--timeout", type=int, default=CLI_TIMEOUT_SECONDS,
                        help="per-call timeout in seconds (default %d)"
                             % CLI_TIMEOUT_SECONDS)
        if cloud:
            sp.add_argument("--region-id", required=True,
                            help="ECS region id of the target (for example "
                                 "%s)" % _REGION_PLACEHOLDER)

    sp = sub.add_parser("lifecycle",
                        help="lifecycle stage of a named distribution")
    sp.add_argument("--os-text", required=True,
                    help="distribution and version as the console or the "
                         "customer prints it")
    sp.add_argument("--software", help="software and version to be run")
    common(sp)

    sp = sub.add_parser("assess",
                        help="read one instance and assess its OS")
    common(sp, cloud=True)
    sp.add_argument("--instance-id", required=True)
    sp.add_argument("--os-text", help="guest-side label, to compare")
    sp.add_argument("--software", help="software and version to be run")
    sp.add_argument("--with-assistant-status", action="store_true",
                    help="also report Cloud Assistant readiness")

    sp = sub.add_parser("inventory",
                        help="batch OS inventory across a region")
    common(sp, cloud=True)
    sp.add_argument("--instance-ids",
                    help="comma-separated ids to limit the inventory")

    sp = sub.add_parser("compat",
                        help="map an error message to a known OS fact")
    sp.add_argument("--text", required=True,
                    help="the error or message as the customer reports it")
    sp.add_argument("--os-text", help="current operating system label")
    common(sp)

    sp = sub.add_parser("path",
                        help="migration versus system-disk replacement")
    sp.add_argument("--source-os", help="current OS label")
    sp.add_argument("--target-os", help="requested OS label")
    sp.add_argument("--keep-data", action="store_true",
                    help="the customer must keep the existing data")
    common(sp)

    sp = sub.add_parser("scope",
                        help="does this symptom belong here at all?")
    sp.add_argument("--text", required=True, help="the reported symptom")
    common(sp)

    sp = sub.add_parser("invocations",
                        help="review prior Cloud Assistant runs")
    common(sp, cloud=True)
    sp.add_argument("--instance-id", required=True)

    sp = sub.add_parser("guest-reading",
                        help="dispatch ONE published in-guest query reading")
    common(sp, cloud=True)
    sp.add_argument("--instance-id", required=True)
    sp.add_argument("--reading", required=True,
                    help="id of a published reading: %s"
                         % ", ".join(r["id"] for r in GUEST_READINGS))
    sp.add_argument("--confirm", default="",
                    help="repeat the exact command verbatim to authorise "
                         "this one dispatch")

    sp = sub.add_parser("availability",
                        help="region resource availability, with limits")
    common(sp, cloud=True)
    sp.add_argument("--destination-resource", default="InstanceType",
                    help="for example InstanceType, SystemDisk, DataDisk, "
                         "Network, ReservedInstance")
    sp.add_argument("--instance-type")
    sp.add_argument("--zone-id")
    sp.add_argument("--instance-charge-type")

    return parser


def main(argv=None):
    if "--selftest" in (argv if argv is not None else sys.argv):
        return _run_selftest()
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        print("\nSTATUS: FAIL")
        print("NEXT_ACTION: choose a subcommand (lifecycle, assess, "
              "inventory, compat, path, scope, invocations, guest-reading, "
              "availability)")
        return 1

    args.session_id = _cli.new_session_id()
    report = Report(args.command)
    report.section("Run context", [
        "Session id    : %s (traceability label carried on every call, not a "
        "secret)" % args.session_id,
        "Credential    : resolved by the aliyun CLI default credential chain; "
        "this script takes and prints none",
    ])
    if not validate_text_inputs(report, args):
        report.render(args.json)
        return 1

    knowledge_only = args.command in ("lifecycle", "compat", "path", "scope")
    if knowledge_only:
        dispatch(args, report, {"session_id": args.session_id})
        report.render(args.json)
        return 1 if report.failed else 0

    ctx = {"session_id": args.session_id, "region": args.region_id,
           "instance_id": getattr(args, "instance_id", None)}
    if not is_valid_region(args.region_id):
        report.failed = True
        report.section("Rejected: invalid region", [
            "RegionId '%s' is not a valid region identifier (expected a value "
            "such as %s)." % (args.region_id, _REGION_PLACEHOLDER),
            "No cloud call was made.",
        ])
        report.next_action = ("Re-run with the region that actually owns the "
                              "instance")
        report.render(args.json)
        return 1

    instance_id = getattr(args, "instance_id", None)
    if (args.command in ("assess", "invocations", "guest-reading")
            and not is_valid_instance_id(instance_id or "")):
        report.failed = True
        report.section("Rejected: invalid instance id", [
            "InstanceId '%s' is not a valid ECS instance id (expected i- "
            "followed by lowercase letters and digits)."
            % (instance_id or "(none)"),
            "No cloud call was made.",
        ])
        report.next_action = ("Re-run with the correct instance id, or list "
                              "the region: python3 scripts/os_eol_guide.py "
                              "inventory --region-id %s" % args.region_id)
        report.render(args.json)
        return 1

    try:
        _cli.check_cli_available()
    except _cli.CliError as exc:
        record_call_failure(report, "aliyun CLI availability", exc)
        report.render(args.json)
        return 1

    try:
        if args.command == "inventory":
            ctx["instances"] = collect_instances(args, report)
        elif args.command == "availability":
            pass
        else:
            prepare_instance_context(args, ctx, report)
        if not report.failed:
            dispatch(args, report, ctx)
    except _cli.CliError as exc:
        record_call_failure(report, args.command, exc)
    report.render(args.json)
    return 1 if report.failed else 0


def prepare_instance_context(args, ctx, report):
    """Fetch the instance, its state, and (when asked) agent readiness."""
    instance = describe_instance(args.session_id, ctx["region"],
                                 args.instance_id, args.timeout)
    if instance is None:
        report.failed = True
        report.section("Instance not found", [
            "DescribeInstances returned no record for %s in %s."
            % (args.instance_id, ctx["region"]),
            "A wrong region is the usual cause: the instance exists, just "
            "not in the region queried.",
        ])
        report.next_action = ("Confirm the instance's region in the console, "
                              "then re-run with that --region-id")
        return
    ctx["instance"] = instance
    ctx["cloud_label"] = instance_os_label(instance)[0]
    try:
        ctx["status"] = describe_status(args.session_id, ctx["region"],
                                        args.instance_id, args.timeout)
    except _cli.CliError as exc:
        ctx["status"] = ""
        report.warn("instance state unavailable (%s)" % exc.code)
    if (args.command == "guest-reading"
            or getattr(args, "with_assistant_status", False)):
        ctx["assistant"] = cloud_assistant_status(
            args.session_id, ctx["region"], args.instance_id, args.timeout,
            report)


def dispatch(args, report, ctx):
    handlers = {
        "lifecycle": cmd_lifecycle,
        "assess": cmd_assess,
        "inventory": cmd_inventory,
        "compat": cmd_compat,
        "path": cmd_path,
        "scope": cmd_scope,
        "invocations": cmd_invocations,
        "guest-reading": cmd_guest_reading,
        "availability": cmd_availability,
    }
    return handlers[args.command](args, report, ctx)


if __name__ == "__main__":
    sys.exit(main())
