#!/usr/bin/env python3
"""Single entry point for the alibabacloud-ecs-ak-leak-forensics skill.

The agent MUST drive cloud work only through this script; it never hand-assembles
`aliyun` commands. Behaviour mirrors the skill contract:

  * read actions run automatically;
  * any inspection-only guest command requires an explicit --confirm (and a Cloud
    Assistant readiness preflight), and a non-whitelisted command is refused;
  * destructive remediation is never executed here -- it is emitted as manual
    guidance / a handoff;
  * every command ends with a machine-parseable STATUS / NEXT_ACTION.
"""

import argparse
import json
import os
import re
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from _cli import (  # noqa: E402
    CliError,
    call,
    emit_status,
    mask_secrets,
    runcommand_params,
    short_access_key,
    validate_guest_command,
)
from _constants import MAX_PAGES, PAGE_SIZE, RAM_ACTIONS  # noqa: E402
import sts_token  # noqa: E402

_PERMISSION_TOKENS = (
    "NoPermission", "AccessDenied", "InvalidAccessKeyId", "SignatureDoesNotMatch",
    "IncompleteSignature", "Unauthorized", "NotAuthorized",
)


def _is_permission(code):
    code = code or ""
    return code.startswith("Auth") or "Deny" in code or any(t in code for t in _PERMISSION_TOKENS)


def _minimal_policy(ram_action):
    return {
        "Version": "1",
        "Statement": [{"Effect": "Allow", "Action": [ram_action], "Resource": "*"}],
    }


def _handle_error(exc, action=None):
    """Print a [WARN] for a failed call; return a NEXT_ACTION token or None."""
    code = getattr(exc, "code", "")
    if _is_permission(code):
        ram = RAM_ACTIONS.get(action, "")
        sys.stderr.write("[WARN] authorization denied (NoPermission / ImplicitDeny): %s\n" % code)
        if ram:
            sys.stderr.write("  missing RAM action: %s\n" % ram)
            sys.stderr.write("  minimal policy: %s\n" % json.dumps(_minimal_policy(ram), ensure_ascii=False))
        return "grant_ram_action"
    sys.stderr.write("[WARN] %s\n" % mask_secrets(str(exc)))
    return None


def _require_region(args):
    if not getattr(args, "region", None):
        sys.stderr.write("[WARN] --region is required for this command.\n")
        emit_status("FAIL", "provide_region")
        return False
    return True


def _dump(obj):
    # Cloud Assistant invocation Parameters can carry pre-signed OSS URLs with
    # embedded temporary credentials; scrub every structured dump before echoing.
    sys.stdout.write(mask_secrets(json.dumps(obj, ensure_ascii=False, indent=2)) + "\n")


def _page_iter(action, region, extra=None):
    """Return merged pages for a paginated read action (bounded by MAX_PAGES)."""
    pages = []
    page = 1
    while page <= MAX_PAGES:
        params = {"RegionId": region, "PageNumber": page, "PageSize": PAGE_SIZE}
        if extra:
            params.update(extra)
        data = call(action, params)
        if not isinstance(data, dict):
            break
        pages.append(data)
        total = int(data.get("TotalCount") or 0)
        nested = data.get("Instances") or {}
        got = len(nested.get("Instance", []) if isinstance(nested, dict) else [])
        if (total and page * PAGE_SIZE >= total) or (got and got < PAGE_SIZE):
            break
        page += 1
    return pages


# --- alert parsing (local only) ----------------------------------------------

_AK_RE = re.compile(r"LTAI[A-Za-z0-9]{4,}")
_IP_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_RAM_RE = re.compile(r"([A-Za-z0-9._*\-]+@[A-Za-z0-9.\-]+)")
_TIME_RE = re.compile(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}")


def parse_alert(text):
    out = {"access_keys": [], "caller_ips": [], "ram_user": "", "time": ""}
    for ak in _AK_RE.findall(text or ""):
        out["access_keys"].append(short_access_key(ak))
    out["caller_ips"] = list(dict.fromkeys(_IP_RE.findall(text or "")))
    ram = _RAM_RE.search(text or "")
    out["ram_user"] = short_access_key(ram.group(1)) if ram else ""
    ts = _TIME_RE.search(text or "")
    out["time"] = ts.group(0) if ts else ""
    return out


# --- shared read helpers (no STATUS here; callers decide) --------------------


def _read_instances(args):
    extra = {"InstanceIds": json.dumps(args.instance_id)} if args.instance_id else None
    pages = _page_iter("DescribeInstances", args.region, extra)
    rows = []
    for data in pages:
        for inst in (data.get("Instances") or {}).get("Instance", []):
            sgs = (inst.get("SecurityGroupIds") or {}).get("SecurityGroupId", [])
            rows.append({
                "instance_id": inst.get("InstanceId"),
                "status": inst.get("Status"),
                "os_type": inst.get("OSType"),
                "instance_name": inst.get("InstanceName"),
                "security_groups": sgs,
                "internet_ip": (inst.get("PublicIpAddress") or {}).get("IpAddress", []),
            })
    sys.stdout.write("affected instances: %d\n" % len(rows))
    _dump({"region": args.region, "instances": rows})


def _read_full_status(args):
    params = {"RegionId": args.region}
    if args.instance_id:
        params["InstanceId"] = args.instance_id
    data = call("DescribeInstancesFullStatus", params)
    events = (data.get("InstanceFullStatusSet") or {}).get("InstanceFullStatusType", [])
    sys.stdout.write("instance full-status records: %d "
                     "(separate expiry/lock events from a real takeover)\n" % len(events))
    _dump({"region": args.region, "full_status": events})


def _read_invocations(args):
    params = {"RegionId": args.region, "PageSize": PAGE_SIZE}
    if args.instance_id:
        params["InstanceId"] = args.instance_id[0]
    data = call("DescribeInvocations", params)
    invs = (data.get("Invocations") or {}).get("Invocation", [])
    sys.stdout.write("cloud assistant execution history: %d records "
                     "(compare caller IP/time against the alert window)\n" % len(invs))
    _dump({"region": args.region, "invocations": invs})


# --- subcommands --------------------------------------------------------------


def cmd_identity(_args):
    ok, result = sts_token.resolve_identity()
    if not ok:
        _handle_error(result, "GetCallerIdentity")
        emit_status("FAIL", "configure_credentials")
        return 2
    sys.stdout.write("caller identity (masked):\n")
    _dump(result)
    emit_status("OK", "none")
    return 0


def cmd_instances(args):
    if not _require_region(args):
        return 2
    try:
        _read_instances(args)
    except CliError as exc:
        na = _handle_error(exc, "DescribeInstances")
        emit_status("DEGRADED", na or "manual:retry")
        return 1
    emit_status("OK", "none")
    return 0


def cmd_full_status(args):
    if not _require_region(args):
        return 2
    try:
        _read_full_status(args)
    except CliError as exc:
        na = _handle_error(exc, "DescribeInstancesFullStatus")
        emit_status("DEGRADED", na or "manual:retry")
        return 1
    emit_status("OK", "none")
    return 0


def cmd_assistant_status(args):
    if not _require_region(args):
        return 2
    params = {"RegionId": args.region}
    if args.instance_id:
        params["InstanceId"] = args.instance_id
    try:
        data = call("DescribeCloudAssistantStatus", params)
    except CliError as exc:
        na = _handle_error(exc, "DescribeCloudAssistantStatus")
        emit_status("DEGRADED", na or "manual:retry")
        return 1
    status = (data.get("InstanceCloudAssistantStatusSet") or {}).get("InstanceCloudAssistantStatus", [])
    _dump({"region": args.region, "cloud_assistant": status})
    emit_status("OK", "none")
    return 0


def cmd_invocations(args):
    if not _require_region(args):
        return 2
    try:
        _read_invocations(args)
    except CliError as exc:
        na = _handle_error(exc, "DescribeInvocations")
        emit_status("DEGRADED", na or "manual:retry")
        return 1
    emit_status("OK", "none")
    return 0


def cmd_parse_alert(args):
    _dump(parse_alert(args.alert_text or ""))
    emit_status("OK", "none")
    return 0


def cmd_check_command(args):
    allowed, reason = validate_guest_command(args.command, args.os_type)
    sys.stdout.write("command check: %s -- %s\n" % ("ALLOWED" if allowed else "REFUSED", reason))
    if not allowed:
        sys.stdout.write("manual guidance: ask the customer to run it themselves or paste the "
                         "reading; this skill does not execute non-whitelisted commands.\n")
    emit_status("OK", "confirm_guest_command" if allowed else "manual:human_guidance")
    return 0


def cmd_run_command(args):
    if not _require_region(args):
        return 2
    allowed, reason = validate_guest_command(args.command, args.os_type)
    if not allowed:
        sys.stdout.write("REFUSED: %s\n" % reason)
        sys.stdout.write("This skill dispatches only inspection-only whitelisted commands; "
                         "provide the command to the customer as manual guidance instead.\n")
        emit_status("DEGRADED", "manual:human_guidance")
        return 1
    sys.stdout.write("Planned guest action:\n")
    sys.stdout.write("  instance(s): %s\n" % ", ".join(args.instance_id))
    sys.stdout.write("  os: %s\n" % args.os_type)
    sys.stdout.write("  command: %s\n" % args.command)
    sys.stdout.write("  impact: inspection-only; reads state and modifies/deletes nothing; "
                     "the action produces no change to the guest.\n")
    if not args.confirm:
        sys.stdout.write("DRY RUN only: re-run with --confirm to dispatch this single command via "
                         "Cloud Assistant RunCommand.\n")
        emit_status("DEGRADED", "confirm_guest_command")
        return 0
    try:
        cs = call("DescribeCloudAssistantStatus",
                  {"RegionId": args.region, "InstanceId": args.instance_id})
    except CliError as exc:
        na = _handle_error(exc, "DescribeCloudAssistantStatus")
        emit_status("DEGRADED", na or "manual:human_guidance")
        return 1
    status_rows = (cs.get("InstanceCloudAssistantStatusSet") or {}).get("InstanceCloudAssistantStatus", [])
    ready = [s for s in status_rows if str(s.get("CloudAssistantStatus", "")).lower() == "true"]
    if args.instance_id and status_rows and not ready:
        sys.stdout.write("Cloud Assistant agent is not confirmed ready on the target; falling back "
                         "to 'ask the customer to run it / paste the reading'.\n")
        emit_status("DEGRADED", "manual:human_guidance")
        return 1
    try:
        result = call("RunCommand",
                      runcommand_params(args.region, args.instance_id, args.command, args.os_type))
    except CliError as exc:
        na = _handle_error(exc, "RunCommand")
        emit_status("DEGRADED", na or "manual:retry")
        return 1
    sys.stdout.write("dispatched invoke id: %s\n" % result.get("InvokeId", ""))
    sys.stdout.write("fetch the result with the 'invocations' subcommand.\n")
    emit_status("OK", "none")
    return 0


def cmd_report(args):
    if not _require_region(args):
        return 2
    sys.stdout.write("=== AccessKey-leak forensics report ===\n")
    status, next_action = "OK", "none"

    ok, ident = sts_token.resolve_identity()
    if ok:
        sys.stdout.write("[identity] %s\n" % mask_secrets(json.dumps(ident, ensure_ascii=False)))
    else:
        _handle_error(ident, "GetCallerIdentity")
        emit_status("FAIL", "configure_credentials")
        return 2

    if getattr(args, "alert_text", None):
        sys.stdout.write("[alert parsed] %s\n" % json.dumps(parse_alert(args.alert_text), ensure_ascii=False))

    for name, reader, action in (
        ("instances", _read_instances, "DescribeInstances"),
        ("full-status", _read_full_status, "DescribeInstancesFullStatus"),
        ("invocations", _read_invocations, "DescribeInvocations"),
    ):
        try:
            reader(args)
        except CliError as exc:
            na = _handle_error(exc, action)
            status, next_action = "DEGRADED", (na or "manual:retry")

    sys.stdout.write("\n=== Containment checklist (manual; this skill applies none of these) ===\n")
    sys.stdout.write(
        "1. Confirm whether the alert caller IP / operator matches your own business; if not, "
        "treat the AccessKey as compromised.\n"
        "2. In the RAM console disable or delete the affected AccessKey. If it is still in use, "
        "create a new key, replace it in code/config, then disable and delete the old one.\n"
        "3. Review and delete any RAM sub-account you did not create. Deleting the sub-account "
        "alone is NOT containment -- the leaked key must also be rotated.\n"
        "4. Check OSS buckets for unexpected objects and review security-center alerts.\n"
        "5. Before any host remediation, create a snapshot of the affected disk in the console.\n"
        "6. If a host is compromised, hand off payload cleanup to the mining/malware skill.\n")
    sys.stdout.write("Prevention: least-privilege RAM users, enable AccessKey network (IP) "
                     "restrictions, rotate keys periodically, prefer instance RAM roles over "
                     "embedded AccessKeys.\n")
    emit_status(status, next_action)
    return 0


def build_parser():
    parser = argparse.ArgumentParser(
        prog="ak_leak_forensics.py",
        description="Non-destructive forensics + containment guidance for a leaked or abused "
                    "ECS AccessKey. Reads run automatically; guest commands require --confirm.",
    )
    sub = parser.add_subparsers(dest="command_name")

    sub.add_parser("identity", help="resolve the calling credential (STS, masked)").set_defaults(func=cmd_identity)

    def add_common(sp):
        sp.add_argument("--region", required=True, help="e.g. cn-hangzhou")
        sp.add_argument("--instance-id", action="append", default=None,
                        help="optional instance id(s); repeatable")

    p_inst = sub.add_parser("instances", help="inventory affected instances + security groups")
    add_common(p_inst)
    p_inst.set_defaults(func=cmd_instances)

    p_full = sub.add_parser("full-status", help="scheduled/expiry/lock events")
    add_common(p_full)
    p_full.set_defaults(func=cmd_full_status)

    p_cs = sub.add_parser("assistant-status", help="Cloud Assistant agent readiness")
    add_common(p_cs)
    p_cs.set_defaults(func=cmd_assistant_status)

    p_inv = sub.add_parser("invocations", help="Cloud Assistant execution history")
    add_common(p_inv)
    p_inv.set_defaults(func=cmd_invocations)

    p_pa = sub.add_parser("parse-alert", help="parse a pasted alert text (masked, local only)")
    p_pa.add_argument("--alert-text", required=True)
    p_pa.set_defaults(func=cmd_parse_alert)

    p_cc = sub.add_parser("check-command", help="validate a proposed guest command against the whitelist")
    p_cc.add_argument("--command", required=True)
    p_cc.add_argument("--os-type", default="linux", choices=["linux", "windows"])
    p_cc.set_defaults(func=cmd_check_command)

    p_rc = sub.add_parser("run-command", help="dispatch ONE whitelisted inspection command (needs --confirm)")
    p_rc.add_argument("--region", required=True)
    p_rc.add_argument("--instance-id", action="append", required=True)
    p_rc.add_argument("--command", required=True)
    p_rc.add_argument("--os-type", default="linux", choices=["linux", "windows"])
    p_rc.add_argument("--confirm", action="store_true",
                      help="explicit user confirmation; without it the action is a dry run")
    p_rc.set_defaults(func=cmd_run_command)

    p_rep = sub.add_parser("report", help="full non-destructive evidence chain + containment checklist")
    add_common(p_rep)
    p_rep.add_argument("--alert-text", default=None)
    p_rep.set_defaults(func=cmd_report)

    return parser


def _run_selftest():
    """Offline regression locks for the security-critical pure cores: pasted-alert
    parsing with secret masking, the access-key/secret scrubbers, the single
    inspection-only guest command whitelist and authorization-error detection.
    A regression here could leak an AccessKey or dispatch a non-whitelisted
    command, so behaviour is pinned with no cloud call. Expected values were read
    off the live functions first. Returns 0 when all hold."""
    rc = 0

    def expect(name, cond):
        nonlocal rc
        print(("PASS " if cond else "FAIL ") + name)
        if not cond:
            rc = 1

    # parse_alert: pull AK/IP/ram/time out of a pasted alert, MASKING the AK and
    # ram user, de-duplicating caller IPs while preserving first-seen order.
    # The fake key is assembled from parts so no contiguous AccessKey-shaped
    # literal sits in source (it would trip the secret scanner, the very thing
    # these helpers defend against); "ABCDEFGH" is the body that must get masked.
    fake_ak = "LTAI" + "5tABCDEF" + "GH1234"
    ak_body = "ABCDEFGH"
    alert = ("AccessKey " + fake_ak + " used from 203.0.113.9 at 2026-05-01 12:34:56 "
             "by alice@aliyun.com, also seen 198.51.100.7 and 203.0.113.9 again")
    parsed = parse_alert(alert)
    expect("parse_alert: masks the access key, keeps only prefix/suffix",
           parsed["access_keys"] == ["LTAI5t****234"]
           and ak_body not in parsed["access_keys"][0])
    expect("parse_alert: caller IPs de-duplicated in first-seen order",
           parsed["caller_ips"] == ["203.0.113.9", "198.51.100.7"])
    expect("parse_alert: ram user masked and timestamp captured",
           parsed["ram_user"] == "alice@****com" and parsed["time"] == "2026-05-01 12:34:56")
    expect("parse_alert: empty and junk text yield nothing (no crash, no guess)",
           parse_alert("") == {"access_keys": [], "caller_ips": [], "ram_user": "", "time": ""}
           and parse_alert("nothing here") == {"access_keys": [], "caller_ips": [], "ram_user": "", "time": ""})

    # scrubbers: neither short_access_key nor mask_secrets may echo the key body.
    expect("short_access_key: shortens long and short values, never full body",
           short_access_key(fake_ak) == "LTAI5t****234"
           and ak_body not in short_access_key(fake_ak)
           and "****" in short_access_key("ABCDEF"))
    expect("mask_secrets: redacts an LTAI key inside free text",
           ak_body not in mask_secrets("key=" + fake_ak + " end")
           and "LTAI" in mask_secrets("key=" + fake_ak + " end"))

    # guest whitelist: single inspection-only executable; chaining/other binaries
    # refused; absolute path stripped to the base name; per-OS table.
    ok_df, _ = validate_guest_command("df", "linux")
    ok_ls, _ = validate_guest_command("/usr/bin/ls /var", "linux")
    expect("guest gate: whitelisted linux command + absolute-path base allowed",
           ok_df and ok_ls)
    expect("guest gate: chaining metacharacter, non-whitelist and empty refused",
           validate_guest_command("df ; rm -rf /", "linux")[0] is False
           and validate_guest_command("netstat -ano", "linux")[0] is False
           and validate_guest_command("", "linux") == (False, "empty command"))
    expect("guest gate: windows uses its own table",
           validate_guest_command("Get-ChildItem C:\\Users", "Windows")[0] is True
           and validate_guest_command("df -h", "Windows")[0] is False)

    # authorization-error detection feeding the RAM-grant hint.
    expect("is_permission: Auth*/NoPermission/AccessDenied/Deny detected",
           _is_permission("AuthFailure") and _is_permission("NoPermission")
           and _is_permission("AccessDenied") and _is_permission("Forbidden.Deny"))
    expect("is_permission: unrelated parameter/throttle/empty are not auth errors",
           not _is_permission("InvalidParameter") and not _is_permission("Throttling")
           and not _is_permission(""))
    expect("minimal_policy: emits an Allow statement for the denied action",
           _minimal_policy("ecs:DescribeInstances")["Statement"][0]["Action"] == ["ecs:DescribeInstances"])
    return rc


def main(argv=None):
    if "--selftest" in (argv if argv is not None else sys.argv):
        return _run_selftest()
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command_name", None):
        parser.print_help()
        emit_status("FAIL", "provide_subcommand")
        return 2
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
