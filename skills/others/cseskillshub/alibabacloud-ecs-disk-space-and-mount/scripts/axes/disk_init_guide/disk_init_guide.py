#!/usr/bin/env python3
"""Single entry point of the alibabacloud-ecs-disk-init-guide skill.

Modes
-----
identity         confirm the calling account through the local CLI profile
precheck         is re-initialization possible right now, and what blocks it
reinit-failure   why a re-initialization failed (deleted source snapshot or not)
guest-check      run ONE whitelisted inspection command inside the guest
snapshot-backup  create one snapshot before any data-clearing step
checklist        post-reset recovery checklist, optionally written to a new file
handoff          route a symptom that belongs to a neighbouring tier (no API call)

Every mode ends with a ``STATUS:`` and a ``NEXT_ACTION:`` line. Modes 4 and 5
refuse to do anything until the caller has announced the action to the customer
and passed ``--confirm``. Destructive cloud operations are never constructed
here; the script only prints manual console guidance for them.

Usage
-----
    python3 scripts/disk_init_guide.py precheck --region-id cn-chengdu \
        --instance-id i-abc123
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _cli import AliyunClient, CliError, decode_output, redact  # noqa: E402
from _constants import (  # noqa: E402
    COMMAND_TIMEOUT_SECONDS,
    COMMAND_TYPE_BY_OS,
    CONSOLE_PATH_REINIT,
    DISK_CONSOLE_URL,
    DISK_STATES_BLOCKING,
    ECS_PRODUCT,
    EXCLUDED_COMMANDS,
    HANDOFF_MAP,
    HELP_DOCS,
    LINUX_COMMAND_WHITELIST,
    MAX_ARGUMENT_COUNT,
    MAX_COMMAND_LENGTH,
    MAX_PAGE_SIZE,
    POLL_INTERVAL_SECONDS,
    POLL_MAX_ATTEMPTS,
    POST_RESET_FACTS,
    REINIT_BILLING_NOTE,
    RUNNING_STATES,
    SAFE_ARGUMENT_CHARACTERS,
    SNAPSHOT_CONSOLE_URL,
    SKILL_NAME,
    SNAPSHOT_ACCOMPLISHED,
    SNAPSHOT_UNIT_PRICE_NOTE,
    STOPPED_STATES,
    SYMPTOM_PHRASES,
    TRANSITIONAL_STATES,
    WINDOWS_COMMAND_WHITELIST,
)
from sts_token import configure_hint, fetch_identity  # noqa: E402

EXIT_OK = 0
EXIT_FAIL = 1
TERMINAL_INVOCATION_STATES = ("Finished", "Failed", "Stopped", "PartialFailed", "Error")
LOCAL_WRITE_PREFIX = "/tmp"
# Modes that answer from references/ alone and therefore search no region.
NO_QUERY_MODES = ("checklist", "handoff")


# --------------------------------------------------------------------- report
class Report(object):
    """Collects findings so the printed answer always has the same shape."""

    def __init__(self, mode: str) -> None:
        self.mode = mode
        self.account_label = "unknown"
        self.findings: List[str] = []
        self.facts: List[str] = []
        self.gaps: List[str] = []
        self.guidance: List[str] = []
        self.status = "OK"
        self.next_action = "none"

    def add_fact(self, text: str) -> None:
        self.facts.append(text)

    def add_finding(self, text: str) -> None:
        self.findings.append(text)

    def add_gap(self, text: str) -> None:
        self.gaps.append(text)
        if self.status == "OK":
            self.status = "DEGRADED"

    def add_guidance(self, text: str) -> None:
        self.guidance.append(text)

    def fail(self, text: str) -> None:
        self.gaps.append(text)
        self.status = "FAIL"

    def render(self, session_id: str, region_id: str,
               auto_filled: Sequence[str]) -> str:
        if self.mode in NO_QUERY_MODES:
            region_line = ("region: %s (this mode answers from references/ and made no "
                           "cloud query)" % region_id)
        elif self.mode == "identity":
            region_line = ("region: not applicable (the identity check is a global STS call, "
                           "not scoped to a region)")
        else:
            region_line = "region searched: %s" % region_id
        lines = [
            "# ECS disk initialization report (%s)" % self.mode,
            "skill: %s" % SKILL_NAME,
            "session: %s" % session_id,
            "account: %s" % self.account_label,
            region_line,
            "auto-filled parameters: %s" % (", ".join(auto_filled) or "none"),
            "",
            "## Resource facts",
        ]
        lines += _bullets(self.facts or ["no resource facts were collected"])
        lines += ["", "## Findings"]
        lines += _bullets(self.findings or ["no deterministic finding"])
        if self.gaps:
            lines += ["", "## Evidence gaps"]
            lines += _bullets(self.gaps)
        lines += ["", "## Recommended next steps (manual unless stated otherwise)"]
        lines += _bullets(self.guidance or [
            "report these facts to the customer and stop; do not improvise actions"])
        lines += ["", "STATUS: %s" % self.status]
        lines += ["NEXT_ACTION: %s" % self.next_action]
        return "\n".join(lines)


def _bullets(items: Sequence[str]) -> List[str]:
    return ["- %s" % item for item in items]


# ------------------------------------------------------------------ arguments
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="disk_init_guide.py",
        description="ECS disk re-initialization and system-disk reset guide.",
    )
    parser.add_argument("--log-level", default="WARNING",
                        choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    sub = parser.add_subparsers(dest="mode", required=True)

    def add_common(sp: argparse.ArgumentParser, need_instance: bool = True) -> None:
        sp.add_argument("--region-id", required=True,
                        help="region id of the resource, for example cn-hangzhou")
        sp.add_argument("--instance-id", dest="instance_ids", action="append", default=[],
                        help="instance id, repeatable" if need_instance else "instance id")
        sp.add_argument("--show-plan", action="store_true",
                        help="print the planned requests and exit without calling the API")

    p_identity = sub.add_parser("identity", help="check the calling account")
    p_identity.add_argument("--show-plan", action="store_true")

    p_pre = sub.add_parser("precheck", help="blockers and entry-point guidance")
    add_common(p_pre)
    p_pre.add_argument("--disk-id", action="append", default=[],
                       help="optional disk id filter, repeatable")

    p_fail = sub.add_parser("reinit-failure", help="diagnose a failed re-initialization")
    add_common(p_fail, need_instance=False)
    p_fail.add_argument("--disk-id", action="append", default=[],
                        help="the disk that failed to re-initialize")
    p_fail.add_argument("--snapshot-id", help="snapshot the customer believes is the source")
    p_fail.add_argument("--error-text", help="exact error text seen by the customer")

    p_guest = sub.add_parser("guest-check", help="run ONE whitelisted inspection command")
    add_common(p_guest)
    p_guest.add_argument("--os", dest="os_type", required=True,
                         choices=sorted(COMMAND_TYPE_BY_OS.keys()))
    p_guest.add_argument("--command", required=True,
                         help="one command, exactly as listed in the whitelist")
    p_guest.add_argument("--confirm", action="store_true",
                         help="the customer approved this single command after being told "
                              "what it does, which resource it touches and that it "
                              "changes nothing")

    p_snap = sub.add_parser("snapshot-backup", help="create ONE snapshot before clearing data")
    p_snap.add_argument("--region-id", required=True)
    p_snap.add_argument("--disk-id", required=True)
    p_snap.add_argument("--snapshot-name")
    p_snap.add_argument("--show-plan", action="store_true")
    p_snap.add_argument("--confirm", action="store_true",
                        help="the customer approved creating a billable snapshot")

    p_list = sub.add_parser("checklist", help="post-reset recovery checklist")
    p_list.add_argument("--region-id", required=True)
    p_list.add_argument("--os", dest="os_type", default="linux",
                        choices=sorted(COMMAND_TYPE_BY_OS.keys()))
    p_list.add_argument("--out-file",
                        help="optional new file under %s for the checklist" % LOCAL_WRITE_PREFIX)
    p_list.add_argument("--confirm", action="store_true",
                        help="required together with --out-file")

    p_handoff = sub.add_parser(
        "handoff", help="route a symptom that is not disk initialization or reset")
    p_handoff.add_argument("--symptom", required=True,
                           help="the customer's own wording, quoted verbatim")
    p_handoff.add_argument("--show-plan", action="store_true")
    return parser


# ---------------------------------------------------------------- shared steps
def open_client() -> AliyunClient:
    return AliyunClient()


def resolve_identity(client: AliyunClient, report: Report) -> str:
    identity, reason = fetch_identity(client)
    if identity:
        report.account_label = str(identity["uid_label"])
        report.add_fact("calling account %s (identity type %s)"
                        % (identity["uid_label"], identity["identity_type"]))
        return report.account_label
    report.account_label = "unknown"
    report.add_gap("identity not verified: %s" % (configure_hint(reason or "unknown"),))
    return report.account_label


def fetch_instances(client: AliyunClient, report: Report, region_id: str,
                    instance_ids: Sequence[str]) -> List[Dict[str, Any]]:
    try:
        payload = client.describe_instances(region_id, list(instance_ids) or None)
    except CliError as exc:
        report.fail("DescribeInstances failed: %s" % exc)
        return []
    instances = _dig(payload, "Instances", "Instance") or []
    if not instances:
        searched = ", ".join(instance_ids) or "every instance in the region"
        report.add_gap("DescribeInstances returned no instance for %s in %s"
                       % (searched, region_id))
    return instances


def fetch_disks(client: AliyunClient, report: Report, region_id: str,
                instance_id: Optional[str], disk_ids: Sequence[str]) -> List[Dict[str, Any]]:
    filters: Dict[str, Any] = {}
    if instance_id:
        filters["InstanceId"] = instance_id
    if disk_ids:
        filters["DiskIds"] = _json_list(disk_ids)
    try:
        payload = client.describe_disks(region_id, **filters)
    except CliError as exc:
        report.fail("DescribeDisks failed: %s" % exc)
        return []
    return _dig(payload, "Disks", "Disk") or []


def fetch_snapshots(client: AliyunClient, report: Report, region_id: str,
                    **filters: Any) -> List[Dict[str, Any]]:
    try:
        payload = client.describe_snapshots(region_id, **filters)
    except CliError as exc:
        report.add_gap("DescribeSnapshots failed: %s" % exc)
        return []
    return _dig(payload, "Snapshots", "Snapshot") or []


# ----------------------------------------------------------------- mode: precheck
def mode_precheck(client: AliyunClient, args: argparse.Namespace, report: Report) -> None:
    region_id = args.region_id
    if not args.instance_ids and not args.disk_id:
        report.fail("precheck needs a scope: pass --instance-id or --disk-id, an unscoped "
                    "query would walk every disk of %s" % region_id)
        report.next_action = "collect the region id plus the instance id or the disk id, " \
                             "then re-run precheck"
        return
    if args.show_plan:
        _print_plan(client, args)
        return
    resolve_identity(client, report)

    instances = (fetch_instances(client, report, region_id, args.instance_ids)
                 if args.instance_ids else [])
    disks: List[Dict[str, Any]] = []
    if args.disk_id:
        disks = fetch_disks(client, report, region_id, None, args.disk_id)
    else:
        for instance in instances:
            disks += fetch_disks(client, report, region_id, instance.get("InstanceId"), [])

    if not instances and disks:
        derived = sorted({str(disk.get("InstanceId")) for disk in disks if disk.get("InstanceId")})
        if derived:
            report.add_fact("instance ids taken from the resolved disks: %s" % ", ".join(derived))
            instances = fetch_instances(client, report, region_id, derived)
        else:
            report.add_gap("none of these disks is attached to an instance, so the power state "
                           "that gates the re-initialization entry could not be checked")

    if not instances and not disks:
        report.fail("nothing to precheck: no instance and no disk resolved in %s" % region_id)
        report.next_action = "collect the correct region id and instance id, then re-run precheck"
        return

    snapshots: List[Dict[str, Any]] = []
    for instance in instances:
        snapshots += fetch_snapshots(client, report, region_id,
                                     InstanceId=instance.get("InstanceId"))
    if not instances:
        for disk in disks:
            snapshots += fetch_snapshots(client, report, region_id, DiskId=disk.get("DiskId"))
    seen_snapshots = set()
    snapshots = [snap for snap in snapshots
                 if not (snap.get("SnapshotId") in seen_snapshots
                         or seen_snapshots.add(snap.get("SnapshotId")))]

    for instance in instances:
        _describe_instance(instance, report)
    for disk in disks:
        _describe_disk(disk, report)
    _describe_snapshot_coverage(snapshots, disks, report)

    report.add_fact("billing: %s" % REINIT_BILLING_NOTE)
    report.add_guidance("console entry: %s" % CONSOLE_PATH_REINIT)
    report.add_guidance("disk list of this region: %s"
                        % DISK_CONSOLE_URL.format(region_id=region_id))
    report.add_guidance("official procedure for re-initializing a system disk and a data "
                        "disk, including the effect list: %s and %s"
                        % (HELP_DOCS["reinitialize_disk"], HELP_DOCS["reinitialize_data_disk"]))
    report.add_guidance("stop, start and the re-initialize click itself are executed by the "
                        "customer; this skill never issues them")
    report.next_action = ("after the customer confirms, run one whitelisted guest-check to "
                          "verify the OS-side view, then snapshot-backup before any "
                          "data-clearing step")


def _describe_instance(instance: Dict[str, Any], report: Report) -> None:
    instance_id = instance.get("InstanceId", "?")
    status = instance.get("Status", "Unknown")
    os_name = instance.get("OSName") or instance.get("OSType") or "unknown"
    report.add_fact("instance %s status=%s os=%s image=%s charge=%s" % (
        instance_id, status, os_name, instance.get("ImageId", "-"),
        instance.get("InstanceChargeType", "-")))
    if status in RUNNING_STATES:
        report.add_finding(
            "instance %s is %s, which is why the Re-initialize Disk entry is greyed out: "
            "the instance must be stopped first (manual step, the customer clicks Stop)"
            % (instance_id, status))
    elif status in STOPPED_STATES:
        report.add_finding(
            "instance %s is %s: the re-initialization entry is available in the Block "
            "Storage tab" % (instance_id, status))
    elif status in TRANSITIONAL_STATES:
        report.add_gap(
            "instance %s is in the transitional state %s: whether the entry is available "
            "is not decided yet, re-run precheck once it reaches Running or Stopped"
            % (instance_id, status))
    else:
        report.add_gap("instance %s is in state %s; re-check after the state settles"
                       % (instance_id, status))
    security_groups = _dig(instance, "SecurityGroupIds", "SecurityGroupId") or []
    if security_groups:
        report.add_fact("instance %s security groups: %s" % (instance_id, ", ".join(security_groups)))
    public_ips = _dig(instance, "PublicIpAddress", "IpAddress") or []
    eip_section = _dig(instance, "EipAddress", "IpAddress")
    if isinstance(eip_section, str) and eip_section:
        eips = [eip_section]
    elif isinstance(eip_section, list):
        eips = [str(item) for item in eip_section if item]
    else:
        eips = []
    report.add_fact("instance %s public addresses: %s"
                    % (instance_id, ", ".join([ip for ip in public_ips + eips if ip]) or "none"))


def _describe_disk(disk: Dict[str, Any], report: Report) -> None:
    disk_id = disk.get("DiskId", "?")
    category = disk.get("Category", "unknown")
    disk_type = disk.get("Type", "unknown")
    status = disk.get("Status", "Unknown")
    report.add_fact("disk %s type=%s category=%s size=%sGiB status=%s attached-to=%s device=%s "
                    "portable=%s delete-with-instance=%s" % (
                        disk_id, disk_type, category, disk.get("Size", "?"), status,
                        disk.get("InstanceId", "-"), disk.get("Device", "-"),
                        disk.get("Portable", "-"), disk.get("DeleteWithInstance", "-")))
    if category.startswith("local_") or category.startswith("ephemeral"):
        report.add_finding("disk %s is a local %s disk: it is not a re-initializable cloud "
                           "disk, it is reset only by redeploying the instance" % (disk_id, category))
    elif status in DISK_STATES_BLOCKING:
        report.add_finding("disk %s is in state %s: wait until it returns to In_use or "
                           "Available before re-initializing" % (disk_id, status))
    if disk_type == "data" and not disk.get("InstanceId"):
        report.add_finding("disk %s is %s and not attached to any instance: the customer must "
                           "attach it in the console before the OS can see it" % (
                               disk_id, status))
    if _is_enabled(disk.get("MultiAttach")):
        report.add_gap("disk %s is MultiAttach enabled: re-initialization requires the disk to "
                       "be detached from every instance except one (manual)" % disk_id)
    if _is_enabled(disk.get("DeleteWithInstance")) and disk_type == "data":
        report.add_gap("disk %s is set to be released with the instance; record this before any "
                       "reset or replacement" % disk_id)


def _is_enabled(value: Any) -> bool:
    """True for the string and the boolean form of an enabled flag."""
    return str(value).strip().lower() in ("enabled", "true")


def _describe_snapshot_coverage(snapshots: Sequence[Dict[str, Any]],
                                disks: Sequence[Dict[str, Any]], report: Report) -> None:
    if not disks:
        return
    by_disk: Dict[str, List[Dict[str, Any]]] = {}
    for snap in snapshots:
        by_disk.setdefault(snap.get("SourceDiskId", "?"), []).append(snap)
    for disk in disks:
        disk_id = disk.get("DiskId", "?")
        related = by_disk.get(disk_id, [])
        done = [s for s in related if (s.get("Status") or "").lower() == SNAPSHOT_ACCOMPLISHED]
        if not related:
            report.add_gap("disk %s has no snapshot in this region: create one before any "
                           "data-clearing step" % disk_id)
            continue
        report.add_fact("disk %s has %d snapshot(s), %d accomplished (sources: %s)" % (
            disk_id, len(related), len(done),
            ", ".join(sorted({s.get("SnapshotType", "?") for s in related}))))
        if not done:
            report.add_gap("disk %s has no accomplished snapshot; a rolling-back or "
                           "re-initialization baseline is not available yet" % disk_id)


# ------------------------------------------------------- mode: reinit-failure
def mode_reinit_failure(client: AliyunClient, args: argparse.Namespace, report: Report) -> None:
    region_id = args.region_id
    if args.show_plan:
        _print_plan(client, args)
        return
    resolve_identity(client, report)

    disks: List[Dict[str, Any]] = []
    for instance_id in args.instance_ids:
        disks += fetch_disks(client, report, region_id, instance_id, args.disk_id)
    if args.disk_id:
        disks += fetch_disks(client, report, region_id, None, args.disk_id)
    seen = set()
    disks = [d for d in disks if not (d.get("DiskId") in seen or seen.add(d.get("DiskId")))]

    if not disks:
        report.fail("no disk resolved in %s for the ids given; the failure cannot be attributed"
                    % region_id)
        report.next_action = "ask for the disk id or the instance id in the region, then re-run"
        return

    for disk in disks:
        _describe_disk(disk, report)

    if args.snapshot_id:
        pointed = fetch_snapshots(client, report, region_id,
                                  SnapshotIds=_json_list([args.snapshot_id]))
        if not pointed:
            report.add_finding(
                "snapshot %s is not returned by DescribeSnapshots in %s: it has been deleted, "
                "which matches the reported error text about the source snapshot being gone. "
                "A disk whose source snapshot is deleted cannot be re-initialized back to that "
                "image." % (args.snapshot_id, region_id))
            report.add_fact("reference for the customer: the image of this instance was a "
                            "custom image and the snapshot behind it is unavailable")
            _report_replace_path(report)
            report.next_action = ("hand the customer the change-image path and the redeploy "
                                  "checklist; do not retry re-initialization")
            return
        report.add_fact("snapshot %s exists with status=%s progress=%s" % (
            args.snapshot_id, pointed[0].get("Status"), pointed[0].get("Progress")))

    for disk in disks:
        related = fetch_snapshots(client, report, region_id, DiskId=disk.get("DiskId"))
        if not related:
            report.add_finding("no snapshot at all is associated with disk %s in %s: the "
                               "original image or snapshot this disk was created from is no "
                               "longer available, so re-initialization cannot succeed"
                               % (disk.get("DiskId"), region_id))
            _report_replace_path(report)
        else:
            accomplished = [s for s in related
                            if (s.get("Status") or "").lower() == SNAPSHOT_ACCOMPLISHED]
            report.add_fact("disk %s lists %d snapshot(s), %d accomplished; the deleted-source-"
                            "snapshot cause is therefore not confirmed for this disk"
                            % (disk.get("DiskId"), len(related), len(accomplished)))

    if args.error_text:
        report.add_fact("customer-reported error text (verbatim): %s" % redact(args.error_text))
    report.add_gap("standard API error codes for this failure are not part of the knowledge "
                   "shipped with this skill; only the customer-visible error text was compared")
    if "snapshot" not in (args.error_text or "").lower():
        report.add_guidance("if the instance is still Running, the entry point itself is the "
                            "problem, not the snapshot: see the precheck mode")
    report.next_action = ("if the customer retried every documented step and the same error "
                          "returns, collect the error text plus the disk id and raise a human "
                          "ticket; this skill has no further supported path")


def _report_replace_path(report: Report) -> None:
    report.add_guidance(
        "the only supported way back to a clean system disk is to change the operating system "
        "to another image and redeploy the environment by hand; this is a manual console "
        "operation described at %s and %s, and this skill never calls it"
        % (HELP_DOCS["replace_system_disk_api"], HELP_DOCS["reinitialize_disk"]))
    report.add_guidance(
        "explain the dependency to the customer: deleting a custom image or the snapshot behind "
        "it removes the ability to re-initialize the system disk, and it does not recover data "
        "(%s)" % HELP_DOCS["delete_custom_image"])
    report.add_guidance(
        "clarify the concept mix-up: re-initializing a disk is not rolling it back to an "
        "arbitrary snapshot, and it is not the same as replacing the operating system")


# ----------------------------------------------------------- mode: guest-check
def mode_guest_check(client: AliyunClient, args: argparse.Namespace, report: Report) -> None:
    region_id = args.region_id
    allowed = _whitelist_for(args.os_type)
    command, rejection = _validate_guest_command(args.command, allowed, args.os_type)
    if rejection:
        report.fail("command rejected: %s" % rejection)
        report.add_fact("allowed for %s: %s" % (args.os_type, ", ".join(allowed)))
        report.add_fact("explicitly excluded even though non-mutating: %s"
                        % ", ".join(EXCLUDED_COMMANDS))
        report.add_guidance("ask the customer to run the excluded command themselves and paste "
                            "the output, and record the missing reading in the report")
        report.next_action = "pick one whitelisted command, announce it, and re-run with --confirm"
        return
    if not args.instance_ids:
        report.fail("guest-check needs at least one --instance-id")
        report.next_action = "collect the instance id and re-run"
        return

    announcement = _announce_guest_command(args, command)
    if args.show_plan:
        print(announcement)
        _print_plan(client, args)
        return
    if not args.confirm:
        print(announcement)
        report.add_gap("waiting for the explicit approval of the customer before this single "
                       "command is dispatched")
        report.next_action = "read the announcement above to the customer, obtain an explicit " \
                             "yes, then re-run this exact command once with --confirm"
        return

    command_type = COMMAND_TYPE_BY_OS[args.os_type]
    try:
        payload = client.run_command(
            region_id, args.instance_ids, command_type, command,
            "%s-inspect-%s" % (SKILL_NAME, client.session_id[:8]), COMMAND_TIMEOUT_SECONDS)
    except CliError as exc:
        _handle_guest_error(exc, report, args)
        report.next_action = ("fall back to customer-pasted output, then re-run guest-check "
                             "once the Cloud Assistant agent is reachable")
        return
    invoke_id = payload.get("InvokeId")
    report.add_fact("issued one %s command (%s) to %s, invoke id %s"
                    % (command_type, command, ", ".join(args.instance_ids), invoke_id))
    output, invocation_state, err = _poll_invocation(client, report, region_id, str(invoke_id))
    report.add_fact("invocation state: %s" % invocation_state)
    print("\n## Guest output (invocation %s)\n%s" % (invoke_id, output or "(empty)"))
    if err:
        report.add_gap("invocation did not complete normally: %s" % err)
    report.add_guidance("interpret the output with the matching step card: %s or %s"
                        % ("references/data-disk-init-linux.md",
                           "references/data-disk-init-windows.md"))
    report.next_action = ("map the reported devices to the disks from precheck, then give the "
                          "customer the manual step card for the gap found")


def _whitelist_for(os_type: str) -> Tuple[str, ...]:
    return WINDOWS_COMMAND_WHITELIST if os_type == "windows" else LINUX_COMMAND_WHITELIST


def _validate_guest_command(raw_command: str, allowed: Tuple[str, ...],
                            os_type: str) -> Tuple[str, str]:
    """Return ``(command, "")`` when it may be dispatched, else ``("", reason)``.

    A whitelisted entry is matched on whole tokens, so `stat /dev/vdb` is accepted
    while `stat-something` is not. Arguments are restricted to a safe character
    set: Cloud Assistant executes the content through a shell, and a separator,
    redirection, quote or expansion would turn one inspection command into
    something else.
    """
    command = " ".join((raw_command or "").split())
    if not command:
        return "", "no command was given"
    if len(command) > MAX_COMMAND_LENGTH:
        return "", "the command is longer than %d characters" % MAX_COMMAND_LENGTH
    tokens = command.split(" ")
    arguments: List[str] = []
    matched = False
    for entry in allowed:
        head = entry.split(" ")
        if tokens[:len(head)] == head:
            arguments = tokens[len(head):]
            matched = True
            break
    if not matched:
        return "", ("its leading command is not part of the %s inspection whitelist" % os_type)
    if len(arguments) > MAX_ARGUMENT_COUNT:
        return "", ("it carries %d arguments, more than the %d allowed"
                    % (len(arguments), MAX_ARGUMENT_COUNT))
    safe = set(SAFE_ARGUMENT_CHARACTERS)
    for argument in arguments:
        if not argument or not set(argument) <= safe:
            return "", ("the argument %s contains a character outside the safe set; shell "
                        "operators, quotes, wildcards and expansions are refused"
                        % redact(argument))
    return command, ""


def _announce_guest_command(args: argparse.Namespace, command: str) -> str:
    return (
        "What I am about to do, please confirm:\n"
        "  action:     run ONE command inside the instance through Cloud Assistant\n"
        "  command:    %s\n"
        "  target:     instance %s in region %s\n"
        "  effect:     it only reports %s state; it does not create, change or delete anything\n"
        "  reversible: nothing is modified, so there is nothing to undo\n"
        "  scope:      this approval covers this single command only; a different command "
        "needs a new confirmation"
        % (command, ", ".join(args.instance_ids) or "<missing>", args.region_id,
           "volume and drive-letter" if args.os_type == "windows" else "mount and file-system")
    )


def _handle_guest_error(exc: CliError, report: Report, args: argparse.Namespace) -> None:
    report.add_gap("RunCommand failed: %s" % exc)
    lowered = ("%s %s" % (exc.code, exc.message)).lower()
    if "nopermission" in lowered or "implicitdeny" in lowered:
        report.add_guidance("the profile lacks the RunCommand permission; see the minimal "
                            "policy snippet in references/ram-policies.md")
    elif "cloudassistant" in lowered or "notrunning" in lowered or "clientnotrunning" in lowered:
        report.add_guidance("the Cloud Assistant agent is unreachable on %s; ask the customer to "
                            "run the command in their own session and paste the output"
                            % ", ".join(args.instance_ids))
    else:
        report.add_guidance("ask the customer for a screenshot of Disk Management (Windows) or "
                            "the output of a whitelisted command (Linux) instead")


def _poll_invocation(client: AliyunClient, report: Report, region_id: str,
                     invoke_id: str) -> Tuple[str, str, Optional[str]]:
    last_state = "Pending"
    for attempt in range(POLL_MAX_ATTEMPTS):
        payload, exc = client.try_call(ECS_PRODUCT, "DescribeInvocations",
                                       {"RegionId": region_id, "InvokeId": invoke_id,
                                        "IncludeOutput": True})
        if exc is not None:
            report.add_gap("DescribeInvocations failed: %s" % exc)
            return "", last_state, str(exc)
        invocations = _dig(payload, "Invocations", "Invocation") or []
        if not invocations:
            time.sleep(POLL_INTERVAL_SECONDS)
            continue
        invocation = invocations[0]
        last_state = invocation.get("InvokeStatus") or invocation.get("InvocationStatus") or last_state
        instances = _dig(invocation, "InvokeInstances", "InvokeInstance") or []
        for item in instances:
            state = item.get("InvocationStatus") or last_state
            output = decode_output(item.get("Output"), "Base64")
            if state in TERMINAL_INVOCATION_STATES:
                error = item.get("ErrorInfo") or item.get("ErrorCode")
                return output, state, (str(error) if error and state != "Finished" else None)
        time.sleep(POLL_INTERVAL_SECONDS)
        if attempt == POLL_MAX_ATTEMPTS - 1:
            break
    report.add_gap("the invocation was still %s after %d polls (%ds)"
                   % (last_state, POLL_MAX_ATTEMPTS, POLL_INTERVAL_SECONDS * POLL_MAX_ATTEMPTS))
    return "", last_state, "timeout"


# ------------------------------------------------------- mode: snapshot-backup
def mode_snapshot_backup(client: AliyunClient, args: argparse.Namespace, report: Report) -> None:
    if args.show_plan:
        print(_announce_snapshot(args))
        _print_plan(client, args)
        return
    if not args.confirm:
        print(_announce_snapshot(args))
        report.add_gap("waiting for the explicit approval of the customer before a billable "
                       "snapshot is created")
        report.next_action = "read the announcement above to the customer, obtain an explicit " \
                             "yes, then re-run snapshot-backup with --confirm"
        return
    resolve_identity(client, report)
    snapshot_name = args.snapshot_name or "pre-reinit-%s" % client.session_id[:8]
    try:
        payload = client.create_snapshot(args.region_id, args.disk_id, snapshot_name,
                                         "created by %s before a data-clearing step" % SKILL_NAME)
    except CliError as exc:
        report.fail("CreateSnapshot failed: %s" % exc)
        lowered = ("%s %s" % (exc.code, exc.message)).lower()
        if "nopermission" in lowered or "implicitdeny" in lowered:
            report.add_guidance("grant the CreateSnapshot permission on this disk, or let the "
                                "customer create the snapshot in the console: %s"
                                % HELP_DOCS["create_snapshot"])
        report.next_action = "fall back to the documented manual snapshot procedure"
        return
    report.add_fact("created snapshot %s for disk %s (region %s)"
                    % (payload.get("SnapshotId", "?"), args.disk_id, args.region_id))
    report.add_fact("billing: %s" % SNAPSHOT_UNIT_PRICE_NOTE)
    report.add_guidance("verify the snapshot reaches status accomplished before continuing: "
                        "re-run precheck, or watch %s" % SNAPSHOT_CONSOLE_URL.format(
                            region_id=args.region_id))
    report.add_guidance("only after the snapshot is accomplished should the customer proceed "
                        "with a re-initialization or a format, in the console")
    report.add_guidance("deleting a snapshot afterwards is a manual, customer-side decision: "
                        "%s" % HELP_DOCS["delete_snapshot"])
    report.next_action = "poll the snapshot status, then hand the customer the manual " \
                         "re-initialization steps"


def _announce_snapshot(args: argparse.Namespace) -> str:
    return (
        "What I am about to do, please confirm:\n"
        "  action:     create ONE snapshot of a single disk\n"
        "  target:     disk %s in region %s\n"
        "  effect:     adds a new snapshot object; it changes nothing on the disk itself\n"
        "  cost:       snapshots are billed separately by used capacity, so this creates a "
        "recurring charge until the customer deletes it\n"
        "  reversible: yes, the customer can delete the snapshot in the console"
        % (args.disk_id, args.region_id)
    )


# --------------------------------------------------------------- mode: checklist
def mode_checklist(client: AliyunClient, args: argparse.Namespace, report: Report) -> None:
    write_approved = not args.out_file or bool(args.confirm)
    gate_pending = bool(args.out_file) and not write_approved
    if gate_pending:
        report.add_gap("file write withheld: %s is only created after the customer approves "
                       "the new file" % args.out_file)
        report.next_action = "announce the new file under %s, then re-run with --confirm" \
                             % LOCAL_WRITE_PREFIX
    lines = [
        "# Post-reset recovery checklist (%s guest, region %s)" % (args.os_type, args.region_id),
        "",
    ]
    for index, fact in enumerate(POST_RESET_FACTS, start=1):
        lines.append("%d. %s" % (index, fact))
    lines += [
        "",
        "## Verify the data disk is mounted again",
        "- Linux: run `%s` and compare the device list with the disks of the instance"
        % LINUX_COMMAND_WHITELIST[1],
        "- Windows: run `%s` and compare the volumes with the disks of the instance"
        % WINDOWS_COMMAND_WHITELIST[0],
        "- A device that exists but is not mounted still needs a manual mount or a new volume",
        "",
        "## fstab hygiene",
        "- Every entry of /etc/fstab must point at a disk that is still attached; a stale "
        "entry of an unmounted data disk can drop the instance into emergency mode",
        "- Edit the file by hand in the customer session; this skill never writes to it",
        "",
        "## If the setup screen returns after every reboot",
        "- The image likely never marked initialization as finished; collect the instance id, "
        "the image id and a VNC screenshot, then hand off to image or cloud-init support",
        "",
        "See references/post-reset-checklist.md for the full text.",
    ]
    text = "\n".join(lines)
    print(text)
    report.add_fact("checklist printed for %s" % args.os_type)
    if args.out_file and write_approved:
        written, reason = write_new_file(args.out_file, text)
        if written:
            report.add_fact("checklist written to a new file %s (existing files are never "
                            "overwritten)" % written)
        else:
            report.add_gap("checklist file not written: %s" % reason)
    report.add_guidance("walk the customer through each numbered item; every fix on this list is "
                        "a manual step in their own session")
    if not gate_pending:
        report.next_action = "confirm each item with the customer, then close the case"


def write_new_file(path: str, text: str) -> Tuple[Optional[str], str]:
    """Create one brand new file below /tmp; refuse to touch an existing one."""
    resolved = os.path.abspath(path)
    if not resolved.startswith(LOCAL_WRITE_PREFIX + os.sep):
        return None, "the target %s is not a new file under %s" % (resolved, LOCAL_WRITE_PREFIX)
    if os.path.exists(resolved):
        return None, "%s already exists; refusing to modify existing data" % resolved
    try:
        with open(resolved, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
    except OSError as exc:
        return None, redact(str(exc))
    return resolved, "written"


# ----------------------------------------------------------------- mode: handoff
def mode_handoff(client: AliyunClient, args: argparse.Namespace, report: Report) -> None:
    symptom = " ".join((args.symptom or "").split())
    if not symptom:
        report.fail("handoff needs --symptom carrying the customer's own wording")
        report.next_action = "quote what the customer wrote, then re-run handoff"
        return
    if args.show_plan:
        _print_plan(client, args)
        return
    lowered = symptom.lower()
    report.add_fact("symptom as reported by the customer, verbatim: %s" % redact(symptom))

    out_of_scope = [(key, entry, [word for word in entry["keywords"] if word in lowered])
                    for key, entry in sorted(HANDOFF_MAP.items())]
    out_of_scope = [(key, entry, hits) for key, entry, hits in out_of_scope if hits]
    in_scope = [(phrase, mode) for phrase, mode in SYMPTOM_PHRASES.items() if phrase in lowered]

    if not out_of_scope and not in_scope:
        report.add_gap("this wording matches no known out-of-scope pattern and no "
                       "initialization phrase of this skill; it is not routed on a guess")
        report.add_guidance("compare it with the boundary table in "
                            "references/handoff-boundaries.md before deciding")
        report.next_action = "ask the customer one clarifying question about which disk and " \
                             "which operation, then re-run handoff or precheck"
        return

    for key, entry, hits in out_of_scope:
        report.add_finding("out of scope (%s): matched on %s"
                           % (key, ", ".join('"%s"' % hit for hit in hits)))
        report.add_guidance("%s; the case goes to %s" % (entry["stop"], entry["target"]))
        report.add_guidance("boundary sentence to say to the customer: %s" % entry["note"])
    for phrase, mode in in_scope:
        report.add_finding('in scope: the wording contains "%s", which the %s mode answers'
                           % (phrase, mode))

    if out_of_scope and not in_scope:
        report.next_action = ("name the boundary and the destination in the same sentence, "
                              "give the manual step the customer can take now, then stop")
    elif in_scope and not out_of_scope:
        report.next_action = ("run the %s mode with the region id and the instance or disk id"
                              % in_scope[0][1])
    else:
        report.next_action = ("two axes are mixed in one case: answer the initialization part "
                              "with the %s mode and hand the rest to %s"
                              % (in_scope[0][1], out_of_scope[0][1]["target"]))


# ------------------------------------------------------------------ utilities
def _print_plan(client: AliyunClient, args: argparse.Namespace) -> None:
    print("# Planned requests (nothing was executed)")
    print("session: %s" % client.session_id)
    print("user-agent: %s" % client.user_agent)
    plans: List[Tuple[str, str, Dict[str, Any], bool]] = []
    mode = getattr(args, "mode", None)
    region = getattr(args, "region_id", None)
    if mode == "identity":
        plans.append(("sts", "GetCallerIdentity", {}, True))
    elif mode == "precheck":
        plans.append(("ecs", "DescribeInstances", {"RegionId": region}, False))
        plans.append(("ecs", "DescribeDisks", {"RegionId": region, "PageSize": MAX_PAGE_SIZE}, False))
        plans.append(("ecs", "DescribeSnapshots", {"RegionId": region, "PageSize": MAX_PAGE_SIZE}, False))
    elif mode == "reinit-failure":
        plans.append(("ecs", "DescribeDisks", {"RegionId": region, "PageSize": MAX_PAGE_SIZE}, False))
        plans.append(("ecs", "DescribeSnapshots", {"RegionId": region, "PageSize": MAX_PAGE_SIZE}, False))
    elif mode == "guest-check":
        plans.append(("ecs", "RunCommand", {
            "RegionId": region,
            "Type": COMMAND_TYPE_BY_OS.get(args.os_type),
            "CommandContent": "<one whitelisted command, base64>",
        }, False))
        plans.append(("ecs", "DescribeInvocations", {"RegionId": region}, False))
    elif mode == "snapshot-backup":
        plans.append(("ecs", "CreateSnapshot", {"RegionId": region, "DiskId": args.disk_id}, False))
    if not plans:
        print("  none: this mode answers from references/ and calls no API")
    for product, action, params, plugin in plans:
        try:
            command, _ = client.build_request(product, action, params, plugin_mode=plugin)
        except CliError as exc:
            print("  refused: %s" % exc)
            continue
        print("  %s" % " ".join(command))


def _dig(payload: Optional[Dict[str, Any]], outer: str, inner: str) -> Any:
    if not payload:
        return None
    section = payload.get(outer)
    if isinstance(section, dict):
        return section.get(inner)
    return section


def _json_list(items: Sequence[str]) -> str:
    return json.dumps(list(items))


def _auto_filled(args: argparse.Namespace) -> List[str]:
    mode = getattr(args, "mode", None)
    filled: List[str] = []
    if mode in ("precheck", "reinit-failure"):
        filled.append("PageSize=%d on every DescribeDisks and DescribeSnapshots query"
                      % MAX_PAGE_SIZE)
    if mode == "snapshot-backup" and not getattr(args, "snapshot_name", None):
        filled.append("SnapshotName=pre-reinit-<first 8 characters of the session id>")
    if mode == "guest-check":
        filled.append("Timeout=%ds, ContentEncoding=Base64, Name=%s-inspect-<session prefix>"
                      % (COMMAND_TIMEOUT_SECONDS, SKILL_NAME))
    if mode == "checklist":
        filled.append("OsType=%s" % args.os_type)
    return filled


def configure_logging(level: str) -> None:
    logging.basicConfig(level=getattr(logging, level, logging.WARNING),
                        format="%(levelname)s %(message)s", stream=sys.stderr)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    configure_logging(args.log_level)

    handlers = {
        "identity": _mode_identity,
        "precheck": mode_precheck,
        "reinit-failure": mode_reinit_failure,
        "guest-check": mode_guest_check,
        "snapshot-backup": mode_snapshot_backup,
        "checklist": mode_checklist,
        "handoff": mode_handoff,
    }
    report = Report(args.mode)
    client = open_client()
    try:
        handlers[args.mode](client, args, report)
    except CliError as exc:  # pragma: no cover - handlers normally catch
        report.fail("unexpected CLI failure: %s" % exc)
    except KeyboardInterrupt:  # pragma: no cover
        report.fail("interrupted by the operator")

    print("\n" + report.render(client.session_id,
                               getattr(args, "region_id", "n/a"),
                               _auto_filled(args)))
    return EXIT_FAIL if report.status == "FAIL" else EXIT_OK


def _mode_identity(client: AliyunClient, args: argparse.Namespace, report: Report) -> None:
    if args.show_plan:
        _print_plan(client, args)
        return
    resolve_identity(client, report)
    report.next_action = "run precheck with the region id and the instance id"


if __name__ == "__main__":
    raise SystemExit(main())
