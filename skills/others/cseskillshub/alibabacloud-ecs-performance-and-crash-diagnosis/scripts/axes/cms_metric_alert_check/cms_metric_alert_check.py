#!/usr/bin/env python3
"""Single entry point for the alibabacloud-ecs-performance-and-crash-diagnosis: cms-metric-alert-check skill.

The agent runs this script instead of composing cloud calls by hand.  It walks
the triage tree of this tier:

  1. is the instance visible to the current identity, and what is its state;
  2. is the metric still producing data points, and when;
  3. does an alarm value match the instance-type ceiling that applies;
  4. can a non-mutating in-guest check be run, and was it confirmed;
  5. otherwise: explain the wording of the alarm, point at the console step a
     human must take, and hand off symptoms that belong to another tier.

It changes nothing.  Output ends with a STATUS line (OK, DEGRADED, or FAIL) and
a NEXT_ACTION line.

Usage examples (relative to the skill directory):

  python3 scripts/cms_metric_alert_check.py --region-id cn-hangzhou --instance-ids i-example1,i-example2 --symptom no_data --metric-key cpu

  python3 scripts/cms_metric_alert_check.py --region-id cn-hangzhou --instance-ids i-example1 --symptom disk_throttle --alarm-text "cloud disk BPS exceeds the upper limit" --guest-command findmnt --confirmed
"""

import argparse
import base64
import json
import re
import sys
import time

import _cli
import _constants as C
import sts_token


class Report(object):
    """Collects the printed report plus the degradation ledger."""

    def __init__(self, session_id):
        self.session_id = session_id
        self.lines = []
        self.degradations = []
        self.failures = []

    def line(self, text=""):
        self.lines.append(text)

    def section(self, title):
        self.lines.append("")
        self.lines.append("## " + title)

    def bullet(self, text):
        self.lines.append("- " + text)

    def degrade(self, reason):
        if reason not in self.degradations:
            self.degradations.append(reason)
            self.lines.append("- [DEGRADED] " + reason)

    def fail(self, reason):
        if reason not in self.failures:
            self.failures.append(reason)
            self.lines.append("- [FAIL] " + reason)

    def render(self):
        return "\n".join(self.lines)


def build_parser():
    parser = argparse.ArgumentParser(
        prog="cms_metric_alert_check.py",
        description="Query-only check of ECS CloudMonitor metrics and alarm "
                    "configuration. Performs no resource changes.",
    )
    parser.add_argument("--region-id", required=True,
                        help="RegionId of the instance, e.g. cn-hangzhou")
    parser.add_argument("--instance-ids", default="",
                        help="Comma separated instance ids; several ids run the "
                             "same checks side by side for comparison")
    parser.add_argument("--symptom", default="unknown", choices=C.SYMPTOMS,
                        help="What the customer actually reported")
    parser.add_argument("--alarm-text", default="",
                        help="Verbatim alarm or console wording supplied by the "
                             "customer; recorded as evidence")
    parser.add_argument("--namespace", default="",
                        help="CloudMonitor Namespace (required to query metrics)")
    parser.add_argument("--metric-name", default="",
                        help="CloudMonitor MetricName (required to query metrics)")
    parser.add_argument("--metric-key", default="",
                        choices=sorted(C.METRIC_CANDIDATES),
                        help="Convenience alias for a candidate Namespace and "
                             "MetricName; results using it are marked unverified")
    parser.add_argument("--disk-id", default="",
                        help="Disk id from the alarm, e.g. d-example, added to "
                             "the metric dimensions")
    parser.add_argument("--start-time", default="",
                        help="Optional start of the window, passed verbatim")
    parser.add_argument("--end-time", default="",
                        help="Optional end of the window, passed verbatim")
    parser.add_argument("--os-type", default="linux", choices=("linux", "windows"),
                        help="Guest operating system, selects the command form")
    parser.add_argument("--guest-command", default="",
                        help="One non-mutating in-guest command taken from the "
                             "accepted list; anything else is refused and shown "
                             "as refused")
    parser.add_argument("--guest-command-path", default="",
                        help="Single absolute path argument for the commands "
                             "that need one")
    parser.add_argument("--confirmed", action="store_true",
                        help="The customer confirmed the in-guest command for "
                             "this run only")
    parser.add_argument("--caller-check", dest="caller_check",
                        action="store_true", default=True,
                        help="Resolve the caller identity first (default on)")
    parser.add_argument("--no-caller-check", dest="caller_check",
                        action="store_false")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print what would be called and what is needed, "
                             "without any cloud call")
    return parser


def split_ids(raw):
    return [item.strip() for item in (raw or "").split(",") if item.strip()]


def validate_path(value, os_type):
    """Accept exactly one shell-quoting-free path; reject everything else."""
    if not value:
        return None, "this command needs --guest-command-path with one absolute path"
    if len(value) > 128:
        return None, "path is longer than 128 characters"
    if value[0] == "-":
        return None, "path must not start with a dash"
    allowed = C.SAFE_PATH_CHARS_WINDOWS if os_type == "windows" else C.SAFE_PATH_CHARS
    charset = "[A-Za-z0-9._:\\-]" if os_type == "windows" else "[A-Za-z0-9._/-]"
    if any(ch not in allowed for ch in value):
        return None, ("path contains characters outside %s, so it is rejected "
                      "instead of being sent to the guest" % charset)
    return value, None


def gate_command(requested):
    """Return the accepted key for a requested in-guest command, else None.

    Deny by default: anything not on the accepted list, and anything that looks
    like a compound command, is refused rather than sanitized.
    """
    name = (requested or "").strip().lower()
    if not name:
        return None
    if any(ch in name for ch in ";|&$><`\n\\"):
        return None
    collapsed = re.sub(r"-{2,}", "-", re.sub(r"\s+", "-", name))
    if collapsed in C.GUEST_COMMAND_WHITELIST:
        return collapsed
    head = name.split()[0]
    return head if head in C.GUEST_COMMAND_WHITELIST else None


def refusal_detail(requested):
    """Say whether a refused command is listed as refused or simply unknown."""
    raw = (requested or "").strip()
    tokens = [token for token in raw.lower().split() if token]
    head = tokens[0].strip("-") if tokens else ""
    if head in C.REFUSED_GUEST_COMMANDS:
        return ("'%s' is named on the refused list of this skill: it either changes "
                "state, has to be installed first, or is a long-running interactive "
                "observation that this delivery path cannot host" % raw)
    return ("'%s' is not on the accepted list of non-mutating in-guest commands"
            % (raw or "(empty)"))


def missing_action_line(action, note=""):
    """Build the denial line from the declared action point of one API."""
    meta = C.API_META[action]
    line = ("Missing action: %s%s; request the smallest policy that contains it. "
            "Expected literal on denial: NoPermission or ImplicitDeny"
            % (meta["ram_action"], note))
    if not meta.get("ram_action_verified", True):
        line += ("; this action point was left unpublished by the verified contract "
                 "of this tier, so it follows the product naming convention and is "
                 "reported as unconfirmed rather than as fact")
    return line


def planned_call(action):
    """Render one action as the product, version and name actually declared."""
    meta = C.API_META[action]
    return "%s/%s %s" % (meta["product"], meta["version"], action)


def compose_guest_command(name, os_type, path, report):
    entry = C.GUEST_COMMAND_WHITELIST[name]
    command = entry.get(os_type)
    if not command:
        report.degrade("accepted command '%s' has no supported form for os-type "
                       "'%s'; ask the customer to run the equivalent and paste the "
                       "output" % (name, os_type))
        return None
    if entry["needs_path"]:
        checked, error = validate_path(path, os_type)
        if error:
            report.degrade("guest command '%s' not run: %s" % (name, error))
            return None
        return "%s %s" % (command, checked)
    return command


def notice_text(name, command, instance_id, region_id):
    entry = C.GUEST_COMMAND_WHITELIST[name]
    return (
        "In-guest command notice (all four elements must be shown before running):\n"
        "  command:   %s\n"
        "  target:    instance %s in region %s, nothing else\n"
        "  effect:    %s; the command only prints state, it writes no file, changes "
        "no setting, starts no service\n"
        "  reversible: nothing to roll back, because nothing is changed"
        % (command, instance_id, region_id, entry["reads"])
    )


def resolve_namespace_and_metric(args, report):
    namespace = args.namespace
    metric = args.metric_name
    verified = True
    if not namespace and not metric and args.metric_key:
        candidate = C.METRIC_CANDIDATES[args.metric_key]
        namespace = candidate["namespace"]
        metric = candidate["metric_name"]
        verified = bool(candidate.get("verified"))
    if not namespace or not metric:
        report.degrade("no Namespace and MetricName: the metric query is skipped. "
                       "The verified contract of this tier publishes the required "
                       "parameter names but not the legal values, so this script "
                       "will not guess one; take both values from the metric chart "
                       "in the CloudMonitor console and pass --namespace and "
                       "--metric-name")
        return None, None, False
    if not verified:
        report.degrade("Namespace '%s' and MetricName '%s' come from the built-in "
                       "candidate list, not from a verified contract; confirm them "
                       "in the CloudMonitor metric list before treating an empty "
                       "result as 'no data collected'" % (namespace, metric))
    return namespace, metric, True


def fetch_instances(args, session_id, report):
    ids = split_ids(args.instance_ids)
    params = {"RegionId": args.region_id}
    if ids:
        params["InstanceIds"] = json.dumps(ids)
    body = _cli.call("DescribeInstances", params, session_id)
    pages = body.get("Instances") or {}
    instances = pages.get("Instance") or []
    found = [str(item.get("InstanceId", "")) for item in instances]
    for wanted in ids:
        if wanted not in found:
            report.bullet("%s: NOT VISIBLE under the current identity and region "
                          "%s (this is a visibility finding, not proof that the "
                          "instance does not exist)" % (wanted, args.region_id))
    if ids:
        # The alert review covers the ids the operator named; records for other
        # instances are listed nowhere, so no alert state is claimed for them.
        wanted_ids = {str(i) for i in ids}
        instances = [item for item in instances
                     if str(item.get("InstanceId", "")) in wanted_ids]
    return instances


def describe_one_instance(instance, report):
    instance_id = str(instance.get("InstanceId", "?"))
    state = str(instance.get("Status", "unknown"))
    type_name = str(instance.get("InstanceType", ""))
    fields = ["state=" + state]
    if type_name:
        fields.append("instanceType=" + type_name)
    for key in ("ResourceGroupId", "ZoneId", "InstanceNetworkType", "OSType",
                "InstanceChargeType", "InternetMaxBandwidthOut"):
        value = instance.get(key)
        if value not in (None, "", 0):
            fields.append("%s=%s" % (key, value))
    report.bullet("%s: %s" % (instance_id, " ".join(fields)))
    return instance_id, state, type_name


def metric_dimensions(instance_id, args):
    dims = {}
    if instance_id:
        dims["instanceId"] = instance_id
    if args.disk_id:
        dims["diskId"] = args.disk_id
    return json.dumps(dims) if dims else ""


def fetch_metric(args, session_id, instance_id, namespace, metric, report):
    params = {"Namespace": namespace, "MetricName": metric}
    dimensions = metric_dimensions(instance_id, args)
    if dimensions:
        params["Dimensions"] = dimensions
    if args.start_time:
        params["StartTime"] = args.start_time
    if args.end_time:
        params["EndTime"] = args.end_time
    body = _cli.call("DescribeMetricLast", params, session_id)
    raw = body.get("Datapoints", body.get("DatapointsStr", ""))
    if isinstance(raw, str):
        try:
            points = json.loads(raw) if raw.strip() else []
        except ValueError:
            report.degrade("metric response was not a JSON list; recorded raw")
            points = []
    else:
        points = raw or []
    period = body.get("Period", "")
    return points, period


def summarize_metric(instance_id, namespace, metric, points, period, args, report):
    label = "%s/%s" % (namespace, metric)
    if not points:
        report.bullet("%s for %s: NO data point returned for the queried window"
                      " (empty result)" % (label, instance_id or "scope"))
        return "empty"
    stamps = []
    values = {}
    for point in points:
        if not isinstance(point, dict):
            continue
        stamp = point.get("timestamp") or point.get("Timestamp")
        if stamp:
            stamps.append(int(stamp))
        for key in ("Average", "Maximum", "Minimum", "Value", "Sum", "Count"):
            if key in point and isinstance(point[key], (int, float)):
                values.setdefault(key, []).append(point[key])
    summary = []
    if stamps:
        summary.append("latest point %s" % max(stamps))
    for key in ("Average", "Maximum", "Minimum", "Value"):
        if values.get(key):
            summary.append("%s=%.2f (max of returned points %.2f)"
                           % (key, sum(values[key]) / len(values[key]),
                              max(values[key])))
    summary.append("%d point(s)" % len(points))
    if period:
        summary.append("period=%s" % period)
    if args.disk_id:
        summary.append("filtered to disk %s" % args.disk_id)
    report.bullet("%s for %s: %s" % (label, instance_id or "scope",
                                      "; ".join(summary)))
    return "data"


def fetch_ceilings(instance_types, session_id, report):
    ceilings = {}
    pending = [name for name in sorted(set(instance_types)) if name]
    if not pending:
        return ceilings
    params = {}
    for index, name in enumerate(pending[:10], start=1):
        params["InstanceTypes.%d" % index] = name
    body = _cli.call("DescribeInstanceTypes", params, session_id)
    listed = (body.get("InstanceTypes") or {}).get("InstanceType") or []
    for item in listed:
        name = str(item.get("InstanceTypeId", ""))
        matched = {}
        for key, value in sorted(item.items()):
            lowered = key.lower()
            if any(hint in lowered for hint in C.CEILING_KEY_HINTS):
                if value in (None, "", 0):
                    continue
                matched[key] = value
        ceilings[name] = matched
        report.bullet("instance type %s: %s"
                      % (name or "?",
                         json.dumps(matched, sort_keys=True) if matched
                         else "no ceiling field in this response; read the disk "
                              "category limit from the console disk detail page"))
    return ceilings


def fetch_agent_status(args, session_id, instance_ids, report):
    params = {"RegionId": args.region_id}
    for index, instance_id in enumerate(instance_ids[:10], start=1):
        params["InstanceId.%d" % index] = instance_id
    body = _cli.call("DescribeCloudAssistantStatus", params, session_id)
    records = (body.get("InstanceCloudAssistantStatusSet") or {}).get(
        "InstanceCloudAssistantStatus") or []
    online = {}
    for record in records:
        instance_id = str(record.get("InstanceId", ""))
        state = str(record.get("CloudAssistantStatus", ""))
        online[instance_id] = state == "true"
        report.bullet("cloud assistant agent on %s: %s (version %s, heartbeat %s)"
                      % (instance_id or "?", state or "unknown",
                         record.get("CloudAssistantVersion", "?"),
                         record.get("LastHeartbeatTime", "?")))
    for instance_id in instance_ids:
        if instance_id not in online:
            report.bullet("cloud assistant agent on %s: no record returned"
                          % instance_id)
            online[instance_id] = False
    report.bullet("Note: this is the Cloud Assistant agent, which is NOT the "
                  "CloudMonitor plug-in. No verified action in this tier reports "
                  "the plug-in state, so the plug-in must be checked by the "
                  "customer in the CloudMonitor console host monitoring page.")
    return online


def run_guest_command(command, args, instance_id, session_id, report):
    params = {
        "RegionId": args.region_id,
        "Type": "RunPowerShellScript" if args.os_type == "windows" else "RunShellScript",
        "CommandContent": command,
        "ContentEncoding": "PlainText",
        "Name": C.SKILL_NAME + "-inspection",
        "Description": "non-mutating inspection command, confirmed by the customer",
        "Timeout": "60",
        "InstanceId.1": instance_id,
    }
    body = _cli.call("RunCommand", params, session_id)
    invoke_id = str(body.get("InvokeId", ""))
    if not invoke_id:
        report.degrade("RunCommand returned no invoke id, so the command output "
                       "cannot be read back; treat the reading as missing")
        return None
    report.bullet("InvokeId %s created for one confirmed non-mutating command"
                  % invoke_id)
    return invoke_id


def read_invocation(args, instance_id, invoke_id, session_id, report):
    params = {
        "RegionId": args.region_id,
        "InvokeId": invoke_id,
        "IncludeOutput": "true",
    }
    deadline = time.time() + C.COMMAND_ROUNDTRIP_TIMEOUT_SECONDS
    attempt = 0
    while time.time() < deadline:
        attempt += 1
        body = _cli.call("DescribeInvocations", params, session_id)
        invocations = (body.get("Invocations") or {}).get("Invocation") or []
        finished = []
        for invocation in invocations:
            instances = (invocation.get("InvokeInstances") or {}).get(
                "InvokeInstance") or []
            for record in instances:
                status = str(record.get("InvocationStatus",
                                        invocation.get("InvocationStatus", "")))
                output = record.get("Output", "")
                finished.append((status, output, record))
        if finished and all(status.lower() not in ("running", "pending",
                                                   "scheduling")
                            for status, _, _ in finished):
            for status, output, record in finished:
                report.bullet("guest output for %s: status=%s exitCode=%s"
                              % (record.get("InstanceId", instance_id), status,
                                 record.get("ExitCode", "?")))
                report.line(decode_output(output))
            return True
        report.bullet("invocation still in flight (poll %d), waiting" % attempt)
        time.sleep(5)
    report.degrade("in-guest command output was not available before the poll "
                   "window closed; the customer can paste the output of the same "
                   "command instead")
    return False


def decode_output(output):
    if not output:
        return "(no output returned)"
    try:
        decoded = base64.b64decode(str(output), validate=False)
        text = decoded.decode("utf-8", "replace")
    except (ValueError, TypeError, UnicodeDecodeError):
        text = str(output)
    if not text.strip():
        return "(output empty)"
    indented = "\n".join("    " + line for line in text.strip().splitlines())
    return "    " + _cli.mask_secrets(indented)


def guidance_for(symptom):
    if symptom == "no_data":
        return (
            "Three different causes share the wording 'no data', and they are told "
            "apart by the evidence above: (a) the instance is stopped or not visible "
            "under this identity, so no metric is produced or returned; (b) the "
            "metric depends on the CloudMonitor host plug-in, which may be absent or "
            "stopped, and no verified action reports its state; (c) the query "
            "window is outside the retention of the console chart, so history simply "
            "is not on the page. The chart granularity also follows the window: a "
            "wider range returns coarser points, which is a display rule, not a "
            "collection fault. Next human step: open CloudMonitor console, host "
            "monitoring, plug-in status for this instance; if it shows not installed "
            "or stopped, use the install entry offered on that page and confirm the "
            "current path in the official CloudMonitor plug-in document, then re-run "
            "this check to confirm data points return. This skill does not install "
            "or restart the plug-in.")
    if symptom == "metric_mismatch":
        return (
            "An alarm value that is higher than what the customer sees inside the "
            "instance is normally a scope difference rather than a false alarm: the "
            "aggregated CPU usage published by CloudMonitor includes time spent "
            "waiting on IO, while the CPU column of an interactive per-process view "
            "does not account for processes blocked in uninterruptible IO wait, and "
            "an alarm is evaluated on the maximum of a period instead of an instant. "
            "Compare the same window on both sides: keep the metric points above, and "
            "ask the customer to paste the output of their own per-process view for "
            "the alarm minute. This skill does not run process level tools: top, "
            "htop, iotop, atop, ps and journalctl are outside the accepted command "
            "list, so process attribution goes to the resource bottleneck tier. No "
            "user-space-only CPU metric was confirmed for this tier; do not promise "
            "one.")
    if symptom == "disk_throttle":
        return (
            "A disk BPS or IOPS alarm is a throttling notice at the performance limit "
            "of the disk category and instance type, not a hardware fault. Cross check "
            "three numbers: the reading of the metric above, the ceiling published by "
            "DescribeInstanceTypes when this action returns one, and the device to "
            "mount point mapping from a confirmed in-guest findmnt. The alarm names a "
            "disk id, while the customer only knows a directory, so that mapping is "
            "the answer to 'which disk'. Whether the load is occasional or sustained is "
            "a business judgement and upgrading the disk is a change the customer "
            "makes in the console; this skill recommends neither an upgrade nor a "
            "disk swap, and hands sustained IO analysis to the disk performance tier.")
    if symptom == "alert_not_delivered":
        return (
            "Decide which layer is blocked before touching any setting: the rule did "
            "not fire, it fired but the channel rejected it, or it arrived in a channel "
            "the customer is not watching. A DingTalk robot rejects a callback with "
            "'ip not in the whitelist' when the callback address list carries more "
            "entries than the robot allow list accepts; the allow list size recorded "
            "in this tier evidence is %d, and it must be re-checked against the "
            "current official documents of both products. Duplicated ranges make "
            "that unrecoverable, so the workable route is the keyword or signature "
            "security mode of the robot instead of an address allow list; the exact "
            "current address list must be taken from the official document at the time "
            "of the case and is deliberately not hard-coded here. Note also that an "
            "account balance alert and a resource over-quota alarm are two independent "
            "mechanisms, so receiving one does not mean the other is configured. This "
            "skill has no verified action to read or change alarm rules and "
            "notification channels; it produces the console steps and re-verifies the "
            "metric side afterwards." % C.DINGTALK_ROBOT_IP_LIMIT)
    if symptom == "visibility":
        return (
            "Distinguish 'nothing was collected' from 'this identity cannot see it'. "
            "The instance list above is scoped to the account of the current "
            "credentials, the region that was passed, and the resource group selected "
            "in the console; a missing row is a visibility result. When the metric "
            "query returns points while the customer sees nothing, treat it as a "
            "console context problem: switch the resource group selector in the top "
            "bar, then re-open the monitoring tab. Creating or amending a RAM policy "
            "is outside this skill and goes to the RAM policy tier.")
    return (
        "Symptom not classified, so only the collected evidence is reported. Restate "
        "the customer sentence and the verbatim alarm wording, then re-run with the "
        "matching --symptom value.")


def handoff_hits(alarm_text):
    """Return [(matched wording, owning tier)] for text outside this symptom axis."""
    lowered = (alarm_text or "").lower()
    hits = []
    if not lowered:
        return hits
    for target, keywords in C.HANDOFF_MAP:
        for keyword in keywords:
            if keyword in lowered:
                hits.append((keyword, target))
                break
    return hits


def suggest_symptom(alarm_text):
    """Route unclassified work from the verbatim alarm wording, else ''."""
    lowered = (alarm_text or "").lower()
    for phrase, target in C.SIGNAL_PHRASES.items():
        if phrase in lowered:
            return target
    return ""


def parse_args(argv=None):
    return build_parser().parse_args(argv)


# ---------------------------------------------------------------------------
# Offline regression lock (no cloud, no subprocess): run with
#   python3 scripts/cms_metric_alert_check.py --selftest
# The command gate (gate_command / validate_path / compose_guest_command) is the
# fail-closed security boundary in front of the single Cloud Assistant RunCommand
# this skill may deliver: an accepted name must always resolve to a whitelisted
# key and a path must never carry shell metacharacters or a leading dash, or an
# arbitrary command could run inside the customer's instance. Lock those
# invariants plus the metric-summary and routing helpers.
# ---------------------------------------------------------------------------

def _run_selftest() -> int:
    rc = 0
    checked: list = []

    def expect(name, cond):
        nonlocal rc
        checked.append(name)
        print(("PASS " if cond else "FAIL ") + name)
        if not cond:
            rc = 1

    class _Rep:
        def __init__(self):
            self.degrades = []
        def degrade(self, reason):
            self.degrades.append(reason)
        def bullet(self, text):
            pass

    import argparse
    args_empty = argparse.Namespace(disk_id=None)

    # --- split_ids --------------------------------------------------------
    expect("split_ids", split_ids("a, b ,,c") == ["a", "b", "c"])
    expect("split_ids_empty", split_ids("") == [])

    # --- gate_command (fail-closed security gate) -------------------------
    expect("gate_collapsed_df", gate_command("df -h") == "df-h")
    expect("gate_head_ls", gate_command("ls /data") == "ls")
    expect("gate_metachar_refused", gate_command("; rm -rf /") is None)
    expect("gate_unknown_head", gate_command("systemctl restart nginx") is None)
    expect("gate_not_whitelisted", gate_command("ss -tlnp") is None)
    expect("gate_empty", gate_command("") is None)
    expect("gate_accepted_always_in_whitelist",
           all(gate_command(c) in C.GUEST_COMMAND_WHITELIST
               for c in ["df -h", "wc -l", "findmnt", "stat /data", "ls -l /tmp"]
               if gate_command(c) is not None))

    # --- validate_path (injection defense) --------------------------------
    ok, err = validate_path("/data/report.log", "linux")
    expect("vpath_abs_ok", ok == "/data/report.log" and err is None)
    expect("vpath_empty_err", validate_path("", "linux")[1] is not None)
    expect("vpath_dash_err", validate_path("-rf", "linux")[1] is not None)
    expect("vpath_metachar_err", validate_path("a;b", "linux")[1] is not None)
    expect("vpath_space_err", validate_path("a b", "linux")[1] is not None)
    expect("vpath_too_long_err", validate_path("/" + "x" * 200, "linux")[1] is not None)

    # --- compose_guest_command --------------------------------------------
    expect("compose_nopath", compose_guest_command("findmnt", "linux", "", _Rep()) == "findmnt")
    rep = _Rep()
    expect("compose_missing_os_form",
           compose_guest_command("findmnt", "windows", "", rep) is None and rep.degrades)
    rep2 = _Rep()
    expect("compose_path_err_degrades",
           compose_guest_command("ls", "linux", "", rep2) is None and rep2.degrades)
    expect("compose_with_path",
           compose_guest_command("ls", "linux", "/data", _Rep()) == "ls -l /data")

    # --- summarize_metric -------------------------------------------------
    expect("summarize_empty", summarize_metric("i-1", "ns", "m", [], 60, args_empty, _Rep()) == "empty")
    expect("summarize_data",
           summarize_metric("i-1", "ns", "m",
                            [{"timestamp": 100, "Average": 5.0},
                             {"timestamp": 200, "Average": 7.0}], 60, args_empty, _Rep()) == "data")

    # --- routing helpers (pick real members so the test tracks the data) --
    phrase = next(iter(C.SIGNAL_PHRASES))
    expect("suggest_symptom_hit", suggest_symptom("prefix " + phrase + " suffix") == C.SIGNAL_PHRASES[phrase])
    expect("suggest_symptom_miss", suggest_symptom("nothing relevant at all zzz") == "")
    target, keywords = C.HANDOFF_MAP[0]
    expect("handoff_hits_kw",
           (keywords[0], target) in handoff_hits("word " + keywords[0] + " x"))
    expect("handoff_hits_empty", handoff_hits("") == [])

    # --- refusal_detail ---------------------------------------------------
    refused = C.REFUSED_GUEST_COMMANDS[0]
    expect("refusal_named_refused", "refused list" in refusal_detail(refused))
    expect("refusal_unknown_wording", "not on the accepted list" in refusal_detail("zzznotacommand"))

    print("SELFTEST: {} ({} checks)".format(
        "PASS" if rc == 0 else "FAIL", len(checked)))
    return rc


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        return _run_selftest()
    args = parse_args(argv)
    session_id = _cli.new_session_id()
    report = Report(session_id)

    report.line("# ECS CloudMonitor metric and alarm check")
    report.line("Session-Id: " + session_id)
    report.line("User-Agent: " + _cli.user_agent(session_id))
    report.line("Region: %s | symptom: %s | instances: %s"
                % (args.region_id, args.symptom, args.instance_ids or "(none given)"))
    if args.alarm_text:
        report.line("Verbatim customer wording: " + args.alarm_text)

    report.section("Scope of this run")
    report.bullet("cloud calls: query actions only, plus RunCommand used strictly to "
                  "deliver one confirmed non-mutating inspection command")
    report.bullet("no resource is created, changed, released, restarted, installed or "
                  "deleted by this skill")
    report.bullet("accepted in-guest commands (one per run, after confirmation): %s"
                  % ", ".join(sorted(C.GUEST_COMMAND_WHITELIST)))
    for keyword, target in handoff_hits(args.alarm_text):
        report.bullet("[HANDOFF] wording '%s' belongs to the %s; this skill keeps only "
                      "the metric and alarm side of the case" % (keyword, target))

    if args.dry_run:
        report.section("Planned calls (dry run, nothing was called)")
        if args.caller_check:
            report.bullet("sts/%s %s (plugin mode, lower-case hyphenated)"
                          % (C.API_META["GetCallerIdentity"]["version"],
                             C.STS_ACTION_STYLE))
        report.bullet("%s RegionId=%s InstanceIds=%s"
                      % (planned_call("DescribeInstances"), args.region_id,
                         args.instance_ids or "-"))
        report.bullet("%s Namespace/MetricName from args"
                      % planned_call("DescribeMetricLast"))
        report.bullet("%s RegionId=%s"
                      % (planned_call("DescribeCloudAssistantStatus"), args.region_id))
        report.bullet("%s InstanceTypes.n when an instance type is known"
                      % planned_call("DescribeInstanceTypes"))
        if args.guest_command:
            report.bullet("%s once, only with --confirmed: %s"
                          % (planned_call("RunCommand"), args.guest_command))
            report.bullet("%s to read the output of that one command back"
                          % planned_call("DescribeInvocations"))
        report.line("")
        report.line("STATUS: " + C.STATUS_OK)
        report.line("NEXT_ACTION: re-run without --dry-run once RegionId and at least "
                    "one instance id are known")
        print(report.render())
        return 0

    if args.caller_check:
        report.section("Credential context")
        identity = sts_token.get_caller_identity(session_id)
        report.line(sts_token.describe(identity))
        if not identity:
            report.degrade("caller identity unavailable, so an empty instance list "
                           "cannot be attributed to a specific account")

    instance_ids = split_ids(args.instance_ids)
    if not instance_ids:
        report.fail("no --instance-ids given; this skill does not guess a resource")

    instances = []
    states = {}
    type_names = []
    if instance_ids:
        report.section("Evidence 1: instance state and visibility")
        try:
            instances = fetch_instances(args, session_id, report)
            for instance in instances:
                instance_id, state, type_name = describe_one_instance(instance, report)
                states[instance_id] = state
                if type_name:
                    type_names.append(type_name)
        except _cli.CliError as exc:
            report.fail("DescribeInstances failed (%s)" % exc)
            if "Permission" in str(exc.code) or "Denied" in str(exc.code):
                report.line(missing_action_line("DescribeInstances"))
                report.degrade("check whether the console context is the resource "
                               "group that holds these instances")

    stopped = sorted([key for key, value in states.items() if value != "Running"])
    if stopped:
        report.section("Finding: instance state")
        report.bullet("not in Running state: %s - a stopped instance stops producing "
                      "host level metric points, which explains 'no data' without any "
                      "collection fault" % ", ".join(stopped))

    namespace, metric, metric_ready = resolve_namespace_and_metric(args, report)
    metric_results = {}
    if metric_ready:
        report.section("Evidence 2: metric data points")
        targets = instance_ids or [""]
        for instance_id in targets:
            try:
                points, period = fetch_metric(args, session_id, instance_id,
                                              namespace, metric, report)
                outcome = summarize_metric(instance_id, namespace, metric, points,
                                           period, args, report)
                metric_results[instance_id or "scope"] = outcome
            except _cli.CliError as exc:
                report.fail("DescribeMetricLast failed for %s (%s)"
                            % (instance_id or "scope", exc))
                if "Permission" in str(exc.code) or "Denied" in str(exc.code):
                    report.line(missing_action_line(
                        "DescribeMetricLast",
                        " (the RAM action point differs from the API name "
                        "DescribeMetricLast)"))

    if type_names:
        report.section("Evidence 3: instance type performance ceiling")
        try:
            fetch_ceilings(type_names, session_id, report)
        except _cli.CliError as exc:
            if "Permission" in str(exc.code) or "Denied" in str(exc.code):
                report.line(missing_action_line("DescribeInstanceTypes"))
            report.degrade("DescribeInstanceTypes failed (%s); the ceiling comparison "
                           "must be done from the console disk detail page" % exc)

    report.section("Evidence 4: can an in-guest reading be fetched")
    agent_online = {}
    if instance_ids and instances:
        try:
            agent_online = fetch_agent_status(args, session_id, instance_ids, report)
        except _cli.CliError as exc:
            report.degrade("DescribeCloudAssistantStatus failed (%s); treat the agent "
                           "state as unknown and ask the customer for the in-guest "
                           "output" % exc)
    else:
        report.degrade("no visible instance under the current identity, so no in-guest "
                       "command can be dispatched")

    if args.guest_command:
        report.section("In-guest non-mutating check")
        accepted = gate_command(args.guest_command)
        if accepted is None:
            report.bullet("[REFUSED] %s, so this skill does not send it. Reading "
                          "process tables, IO attribution or service state (top, htop, "
                          "iotop, atop, ps, systemctl, journalctl) and every compound "
                          "or side-effecting form are deliberately excluded."
                          % refusal_detail(args.guest_command))
            report.bullet("customer side path: ask the customer to run it for the alarm "
                          "minute and paste the output; this skill then compares it with "
                          "the metric points above. Naming the process behind the load is "
                          "handed to the resource bottleneck tier.")
            report.degrade("requested in-guest command refused; the conclusion stops at "
                           "what the cloud side shows until the customer pastes the "
                           "missing reading")
        else:
            command = compose_guest_command(accepted, args.os_type,
                                            args.guest_command_path, report)
            if command:
                target = instance_ids[0] if instance_ids else ""
                report.line(notice_text(accepted, command, target, args.region_id))
                if not args.confirmed:
                    report.degrade("confirmation missing: show the four elements above "
                                   "to the customer and re-run with --confirmed; the "
                                   "confirmation is valid for this single command only")
                    report.bullet("customer side alternative: the customer can run "
                                  "`%s` and paste the output, which this skill then "
                                  "compares with the metric above" % command)
                elif not agent_online.get(target, False):
                    report.degrade("Cloud Assistant agent on %s is not confirmed online, "
                                   "so the command was not dispatched; ask the customer "
                                   "to paste the output of `%s` instead"
                                   % (target, command))
                else:
                    try:
                        invoke_id = run_guest_command(command, args, target, session_id,
                                                      report)
                        if invoke_id:
                            read_invocation(args, target, invoke_id, session_id, report)
                    except _cli.CliError as exc:
                        report.degrade("in-guest command could not be dispatched (%s); "
                                       "fall back to asking the customer for the output "
                                       "of `%s`" % (exc, command))

    report.section("Conclusion and next human step")
    effective = args.symptom
    if effective == "unknown" and args.alarm_text:
        suggested = suggest_symptom(args.alarm_text)
        if suggested:
            effective = suggested
            report.bullet("[ROUTING] symptom taken from the verbatim alarm wording: "
                          "%s" % effective)
    if effective == "unknown" and metric_results:
        if all(value == "empty" for value in metric_results.values()):
            effective = "no_data"
    visible_data = any(value == "data" for value in metric_results.values())
    if instances and visible_data and effective in ("no_data", "visibility", "unknown"):
        report.bullet("The metric does return points under this identity while the "
                      "customer sees no data, so the visible symptom is most likely a "
                      "console context or window problem, not a collection problem: "
                      "re-check the resource group selector, the region selector, and "
                      "the time range before suspecting the plug-in.")
    if effective == "alert_not_delivered":
        report.bullet("Independent alert mechanisms that are routinely confused with "
                      "each other; each has its own settings and its own owner:")
        for mechanism, note in C.ALERT_MECHANISM_MAP:
            report.bullet("  %s - %s" % (mechanism, note))
    report.line(guidance_for(effective))

    report.section("Re-verification after any human change")
    report.bullet("After the customer installs or starts the CloudMonitor plug-in, or "
                  "switches the resource group, re-run this same command and compare "
                  "the data point count and the latest point timestamp.")
    report.bullet("Anything that needs a change (plug-in install, VPC system route, "
                  "security group rule, alarm rule, notification channel, capacity or "
                  "disk change, snapshot, reboot, clean-up) is performed by a human in "
                  "the console; this skill neither runs it nor claims it was done.")

    report.line("")
    if report.failures:
        report.line("STATUS: " + C.STATUS_FAIL)
        report.line("DETAIL: " + " | ".join(report.failures))
        report.line("NEXT_ACTION: supply the missing input (RegionId and at least one "
                    "instance id, or Namespace plus MetricName for a metric question) "
                    "and re-run; do not interpret an empty result yet")
    elif report.degradations:
        report.line("STATUS: " + C.STATUS_DEGRADED)
        report.line("NEXT_ACTION: ask the customer for the readings listed under "
                    "[DEGRADED] above and for the verbatim alarm text, then re-run; "
                    "each missing reading is named, and no conclusion is drawn in its "
                    "place")
    else:
        report.line("STATUS: " + C.STATUS_OK)
        report.line("NEXT_ACTION: report the evidence above with the conclusion, and "
                    "re-run this script after the customer completes a manual step to "
                    "verify the change took effect")
    print(report.render())
    return 0


if __name__ == "__main__":
    sys.exit(main())
