#!/usr/bin/env python3
r"""Single entry point for read-only ECS scheduled-job diagnosis (RO+G).

What this program does:
  Gate security indicators in every piece of pasted text, before any cloud read; a hard
     match halts the diagnosis and emits a handoff only
  S0 collect inputs, refuse to guess when a required one is missing
  S1 read-only cloud facts (the only two ECS actions this skill owns)
  S2 normalise time references: customer timezone, cron expression, event timestamps, and
     separate "no record produced" from "ran and failed"
  S3 state what this skill cannot obtain at all, and who has to supply it
  S4 print the read-only self-check pack for the customer to run and paste back
  S5 list hidden scheduled activity to rule in or out, plus region-parameterised entrances
  S6 give the re-verification steps for the next trigger time
  S7 decide handoff when the symptom belongs to a neighbouring skill

What this program never does:
  * it does not touch anything inside the customer instance, so every guest-side number in
    its output is labelled as still unverified;
  * it does not call any write/change API, and prints no change commands;
  * it does not invent values when a query comes back empty.

Exit code: 0 = report produced with a complete cloud fact pass, 2 = a report was produced but a
required input was missing, the cloud read was unusable, or the case was routed elsewhere.

Examples (relative to this skill directory):
    python3 scripts/cron_diagnosis.py --region-id <region> --instance-id <id> \
        --task-type linux-cron --symptom not-generated \
        --expected-trigger-time "2026-08-17 13:36" --customer-timezone "UTC-7"
    python3 scripts/cron_diagnosis.py --offline --task-type oos --symptom triggered-failed \
        --cron-expression "0 7 * * 1-5" --customer-timezone "UTC-7" \
        --expected-trigger-time "2026-08-20 07:00"
"""

import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta

try:
    from _cli import AliyunCli, CliError, mask_secrets, new_session_id
    from _constants import (
        CONSTANT_SHIFT_HOURS,
        CRON_CHECK_RULES,
        DISK_PERFORMANCE_DIMENSIONS,
        EVENT_IO_LIMIT_NAME,
        EVENT_IO_LIMIT_TYPE,
        EVENT_REASON_CODE_SYS_DISK_IOPS,
        EVENT_TIME_FIELDS_UTC,
        HANDOFF_TARGETS,
        HIDDEN_SCHEDULED_SOURCES,
        REFERENCE_URLS,
        SCHEDULING_REFERENCE_OFFSET_HOURS,
        SECURITY_ADVISORY_INDICATORS,
        SECURITY_HALT_INDICATORS,
        SELFCHECK_LINUX,
        SELFCHECK_WINDOWS,
        SKILL_NAME,
        STATUS_DEGRADED,
        STATUS_FAIL,
        STATUS_OK,
        SYMPTOM_STATES,
        TASK_TYPES,
        TIMEZONE_OFFSET_HOURS,
    )
except ImportError:  # pragma: no cover - run as `python3 scripts/cron_diagnosis.py`
    from scripts._cli import AliyunCli, CliError, mask_secrets, new_session_id  # type: ignore
    from scripts._constants import (  # type: ignore
        CONSTANT_SHIFT_HOURS,
        CRON_CHECK_RULES,
        DISK_PERFORMANCE_DIMENSIONS,
        EVENT_IO_LIMIT_NAME,
        EVENT_IO_LIMIT_TYPE,
        EVENT_REASON_CODE_SYS_DISK_IOPS,
        EVENT_TIME_FIELDS_UTC,
        HANDOFF_TARGETS,
        HIDDEN_SCHEDULED_SOURCES,
        REFERENCE_URLS,
        SCHEDULING_REFERENCE_OFFSET_HOURS,
        SECURITY_ADVISORY_INDICATORS,
        SECURITY_HALT_INDICATORS,
        SELFCHECK_LINUX,
        SELFCHECK_WINDOWS,
        SKILL_NAME,
        STATUS_DEGRADED,
        STATUS_FAIL,
        STATUS_OK,
        SYMPTOM_STATES,
        TASK_TYPES,
        TIMEZONE_OFFSET_HOURS,
    )

# A customer-supplied timestamp is only useful once we know which clock wrote it.
_TS_PATTERNS = (
    "%Y-%m-%dT%H:%M:%S%z",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S%z",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d %H:%M",
)

_ISO_Z = re.compile(r"^\s*\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2})?Z\s*$")

_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun",
           "jul", "aug", "sep", "oct", "nov", "dec")
_WEEKDAYS = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")

# Minimum information needed before any conclusion is offered.
MINIMAL_INFO_REQUEST = (
    "1. Instance id (or the private/public IP together with its region) and the RegionId.",
    "2. Which kind of scheduled job it is: crontab line, systemd timer, at job, Windows "
    "scheduled task, OOS template, automatic snapshot policy, file-backup plan, Cloud "
    "Assistant timed command, or 'not sure'.",
    "3. The expected trigger time exactly as the customer reads it, plus the timezone of "
    "the clock they are reading it from.",
    "4. What was actually observed, as one of: no record produced / record produced and "
    "failed / ran but took an abnormal time / ran but produced nothing.",
    "5. The schedule line or expression itself pasted from the configuration screen, not "
    "paraphrased.",
)


# --------------------------------------------------------------------------- parsing


def parse_timestamp(text):
    """Parse a customer/event timestamp. Returns (datetime, is_utc_marked).

    A trailing Z means UTC. A naive value means 'whatever clock wrote it' and must be
    interpreted with the declared customer timezone, never silently assumed to be local.
    """
    if not text:
        return None, False
    raw = text.strip()
    utc_marked = bool(_ISO_Z.match(raw))
    normalised = raw.replace("Z", "+0000") if utc_marked else raw
    for pattern in _TS_PATTERNS:
        try:
            return datetime.strptime(normalised, pattern), utc_marked
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(normalised), utc_marked
    except ValueError:
        return None, False


def tz_offset_hours(name):
    if name is None:
        return None
    key = str(name).strip()
    if key in TIMEZONE_OFFSET_HOURS:
        return TIMEZONE_OFFSET_HOURS[key]
    match = re.match(r"(?i)^(?:UTC|GMT)?([+-])(\d{1,2})(?::?(\d{2}))?$", key)
    if match:
        sign = -1 if match.group(1) == "-" else 1
        return sign * (int(match.group(2)) + int(match.group(3) or 0) / 60.0)
    return None


def normalise_reference(value, customer_tz):
    """Render one timestamp in the three frames that matter, and surface a fixed shift.

    Frames: as written by the customer, UTC, and the console scheduling reference.
    A constant 15h / 8h gap between what a customer reports and what the console recorded
    is a timezone artefact, not a scheduler fault.
    """
    moment, utc_marked = parse_timestamp(value)
    if moment is None:
        return {"input": value, "parsed": False}
    # All arithmetic and rendering below happens on naive wall clocks, so an aware value can
    # never meet a naive one in a subtraction. The zone is kept only to convert to UTC.
    as_written = moment.replace(tzinfo=None)

    if utc_marked:
        utc_moment = as_written
        source = "UTC (the value carried a trailing Z)"
    elif moment.tzinfo is not None:
        utc_moment = (moment - moment.utcoffset()).replace(tzinfo=None)
        source = "explicit offset carried in the value"
    else:
        offset = tz_offset_hours(customer_tz)
        if offset is None:
            return {
                "input": value,
                "parsed": True,
                "ambiguous": True,
                "note": ("No timezone was declared for this value, so it cannot be placed on "
                         "the scheduling reference. Ask which clock wrote it."),
            }
        utc_moment = as_written - timedelta(hours=offset)
        source = "customer clock at {} ({}h from UTC)".format(customer_tz, offset)

    reference = utc_moment + timedelta(hours=SCHEDULING_REFERENCE_OFFSET_HOURS)
    shift = (reference - as_written).total_seconds() / 3600.0
    return {
        "input": value,
        "parsed": True,
        "as_written": as_written.strftime("%Y-%m-%d %H:%M:%S"),
        "utc": utc_moment.strftime("%Y-%m-%d %H:%M:%S"),
        "scheduling_reference": reference.strftime("%Y-%m-%d %H:%M:%S"),
        "source_interpretation": source,
        "shift_hours_to_reference": round(shift, 2),
        "fixed_shift_suspected": (abs(shift) == abs(round(shift))
                                  and abs(round(shift)) in CONSTANT_SHIFT_HOURS),
    }


def _expand_field(expr, low, high, names=None, name_base=0):
    """Expand one cron field into concrete values. Returns (values|None, notes)."""
    expr = str(expr).strip()
    if expr in ("*", "?"):
        return None, ["wildcard: every value in {}..{}".format(low, high)]
    values = set()
    notes = []
    for part in expr.split(","):
        part = part.strip()
        if not part:
            continue
        step = 1
        if "/" in part:
            part, _, step_text = part.partition("/")
            try:
                step = int(step_text)
            except ValueError:
                notes.append("non-numeric step in '{}'".format(part))
                continue
            if step <= 0:
                notes.append("step must be >= 1 in '{}'".format(part))
                continue
        if part in ("*", "?", ""):
            start, end = low, high
        elif "-" in part[1:]:
            start_text, _, end_text = part.partition("-")
            start = _cron_atom(start_text, low, high, names, name_base, notes)
            end = _cron_atom(end_text, low, high, names, name_base, notes)
            if start is None or end is None:
                continue
        else:
            single = _cron_atom(part, low, high, names, name_base, notes)
            if single is None:
                continue
            if step == 1:
                values.add(single)
                continue
            start, end = single, high
        if start > end:
            notes.append("range '{}' wraps; treated as {}..{}".format(part, start, high))
            end = high
        values.update(range(start, end + 1, step))
    if not values:
        return None, notes or ["no value could be expanded"]
    return sorted(v for v in values if low <= v <= high), notes


def _cron_atom(text, low, high, names, name_base, notes):
    text = text.strip()
    if names:
        for index, name in enumerate(names):
            if text.lower().startswith(name):
                return name_base + index
    try:
        value = int(text)
    except ValueError:
        notes.append("cannot read '{}' as a number or a name".format(text))
        return None
    if value < low or value > high:
        notes.append("'{}' is outside the valid {}..{}".format(value, low, high))
        return None
    return value


def parse_cron(expression):
    """Mechanically expand a cron expression into the days it can fire on.

    This reports what the pasted fields cover. The scheduler's own numbering convention
    must still be confirmed against the official Cloud Assistant cron topic before the
    wording is quoted to a customer.
    """
    result = {"expression": expression, "fields": [], "findings": [], "notes": []}
    if not expression:
        result["absent"] = True
        return result

    parts = str(expression).split()
    if len(parts) not in (5, 6, 7):
        result["findings"].append(
            "Field count is {}, which is not 5 (minute..weekday), 6 (second..weekday) or "
            "7 (second..year). Confirm the text was pasted completely.".format(len(parts)))
        return result

    spec = [("second", (0, 59)), ("minute", (0, 59)), ("hour", (0, 23)),
            ("day-of-month", (1, 31)), ("month", (1, 12)), ("day-of-week", (0, 7))]
    if len(parts) == 5:
        spec = spec[1:]          # no seconds field: minute hour dom month dow
    else:
        result["notes"].append("Leading seconds field detected.")
    if len(parts) == 7:
        result["notes"].append("Trailing year field present; it is not expanded here.")

    spec = spec[:len(parts) if len(parts) == 5 else min(6, len(parts))]
    expanded = {}
    for (label, (low, high)), token in zip(spec, parts):
        names, name_base = None, 0
        if label == "month":
            names, name_base = _MONTHS, 1
        elif label == "day-of-week":
            names, name_base = _WEEKDAYS, 0
        values, notes = _expand_field(token, low, high, names, name_base)
        expanded[label] = values
        result["fields"].append({"label": label, "raw": token, "values": values,
                                 "wildcard": values is None, "bounds": [low, high]})
        for note in notes:
            result["notes"].append("{}: {}".format(label, note))

    dom = expanded.get("day-of-month")
    dow = expanded.get("day-of-week")
    if dom is not None and dow is not None:
        result["findings"].append(
            "Both day-of-month ({}) and day-of-week ({}) are restricted. How the two combine "
            "is scheduler-specific and must be confirmed against the official cron topic "
            "before being stated to a customer; this is the classic source of 'it ran on the "
            "wrong day'.".format(",".join(map(str, dom)), ",".join(map(str, dow))))

    if dow is not None:
        normalised = {0 if v == 7 else v for v in dow}
        covered_vixie = [_WEEKDAYS[d].upper() for d in sorted(normalised)]
        result["weekdays_covered_vixie"] = covered_vixie
        missing = [_WEEKDAYS[d].upper() for d in range(0, 7) if d not in normalised]
        result["weekdays_missing_vixie"] = missing
        if missing:
            result["findings"].append(
                "This expression can never fire on: {}. Numbering assumed is the Vixie "
                "convention 0=Sunday..6=Saturday (0 and 7 both Sunday). Under the "
                "Quartz-style 1=Sunday..7=Saturday convention used by some schedulers, the "
                "same numbers mean something else - Saturday is 6 in the first and 7 in the "
                "second. Confirm the convention of the job's own product before quoting "
                "this.".format(", ".join(missing)))
    else:
        result["weekdays_covered_vixie"] = list(_WEEKDAYS)

    hour = expanded.get("hour")
    minute = expanded.get("minute")
    if hour and minute and len(hour) == 1 and len(minute) == 1:
        result["firing_times"] = ["{:02d}:{:02d}".format(hour[0], minute[0])]
    elif hour:
        result["firing_hours"] = hour

    unusual_tz = re.findall(r"(?i)\b(?:Antarctica|Etc/GMT[+-]|Pacific/|America/)\S+",
                            str(expression))
    if unusual_tz:
        result["findings"].append(
            "A timezone-like token appears in the pasted text: {}. A timezone field that is "
            "not the customer's working zone shifts every trigger.".format(
                ", ".join(sorted(set(unusual_tz)))))
    return result


def classify_symptom(state, record_count=None, duration_seconds=None, result_amount=None):
    """Separate 'no record' from 'ran and failed' from 'ran and produced nothing'.

    Conflating these is the single most common wrong turn in this tier: a plan the
    customer overwrote later looks identical to a scheduler that never fired.
    """
    out = {"declared": state}
    evidence = []
    if record_count is not None:
        evidence.append("record count = {}".format(record_count))
    if duration_seconds is not None:
        evidence.append("duration = {}s".format(duration_seconds))
    if result_amount is not None:
        evidence.append("result amount = {}".format(result_amount))
    out["evidence"] = evidence

    if record_count == 0:
        out["assessed"] = "not-generated"
        out["meaning"] = ("No record at that time. Two causes remain open and this skill "
                          "cannot separate them: the schedule never fired, or the plan was "
                          "overwritten / not yet due because the customer edited it. The "
                          "server-side dispatch record is the only thing that settles it, "
                          "and that needs a support ticket to the platform.")
    elif record_count and duration_seconds is not None and result_amount == 0:
        out["assessed"] = "ran-empty"
        out["meaning"] = ("It fired and finished abnormally fast with an empty result. That is "
                          "a triggered-and-did-nothing run, not a missing trigger: look at what "
                          "was alive on the instance at that instant.")
    elif record_count:
        out["assessed"] = state if state != "unknown" else "triggered-failed"
        out["meaning"] = ("A record exists, so the scheduler did fire. The question moves to "
                          "the run itself, not to the schedule.")
    else:
        out["assessed"] = state
        out["meaning"] = ("Insufficient record fields to confirm; the classification above is "
                          "the customer's own wording and stays unverified.")
    return out


def parse_event_blob(blob):
    """Read the alarm JSON a customer pastes, and normalise its time fields.

    Only fields present in the input are reported. Absent fields stay absent.
    """
    if not blob:
        return {"absent": True}
    data = None
    try:
        data = json.loads(blob)
    except (ValueError, TypeError):
        data = None
    if data is None:
        pairs = dict(re.findall(r"(?im)[\"']?([A-Za-z][A-Za-z0-9_.]{1,30})[\"']?\s*[:=]\s*"
                                r"[\"']?([^\"',\n}]+)[\"']?", blob))
        data = pairs
    if not isinstance(data, dict):
        return {"unparseable": True}

    flat = {}
    for key, value in data.items():
        if isinstance(value, (str, int, float)):
            flat[str(key)] = value
        elif isinstance(value, dict):
            for inner, ivalue in value.items():
                if isinstance(ivalue, (str, int, float)):
                    flat["{}.{}".format(key, inner)] = ivalue

    event = {"fields": {}, "interpretation": [], "times": {}}
    interesting = ("eventType", "name", "reasonCode", "reason", "level", "status",
                   "instanceId", "zoneId", "regionId", "privateIpAddress", "product",
                   "content", "time", "publishTime")
    for key in interesting:
        for actual in [k for k in flat if k.lower() == key.lower() or k == key]:
            event["fields"][actual] = flat[actual]

    for key, value in flat.items():
        if any(key.lower() == tf.lower() or key.lower().endswith(tf.lower())
               for tf in EVENT_TIME_FIELDS_UTC):
            rendered = normalise_reference(str(value), None)
            if rendered.get("parsed"):
                event["times"][key] = rendered

    text_blob = " ".join(str(v) for v in event["fields"].values())
    if EVENT_IO_LIMIT_TYPE in text_blob or EVENT_IO_LIMIT_NAME in text_blob:
        event["interpretation"].append(
            "'{}' means the disk hit a specification ceiling at that moment. It does not say "
            "which dimension saturated.".format(EVENT_IO_LIMIT_TYPE))
        event["interpretation"].append(
            "reasonCode '{}' names the system disk IOPS dimension. A customer whose IOPS curve "
            "looks far below the nominal ceiling can still be saturating the throughput (MB/s) "
            "dimension; the two have separate limits for the same disk class. Read both from "
            "the block-storage performance topic, at minute resolution.".format(
                EVENT_REASON_CODE_SYS_DISK_IOPS))
    elif EVENT_REASON_CODE_SYS_DISK_IOPS in text_blob:
        event["interpretation"].append(
            "The alarm is on the system disk. Check throughput as well as IOPS.")
    if "level" in event["fields"]:
        event["interpretation"].append(
            "level field is a severity marker on the event, not a statement that the disk "
            "became unusable.")
    for key in event["times"]:
        event["interpretation"].append(
            "'{}' is typically expressed in UTC (a trailing Z). Convert before comparing it "
            "with a log line the customer read from their own console.".format(key))
    return event


def detect_security_indicators(*chunks):
    """Return (halt_hits, advisory_hits) found in customer-supplied text.

    Only a halt hit stops the diagnosis. An advisory hit is normal in healthy output, so it
    is reported as something for the customer to confirm rather than as evidence.
    """
    blob = "\n".join(str(c) for c in chunks if c)
    lowered = blob.lower()

    def _scan(table):
        return [{"indicator": item["pattern"], "why": item["why"]}
                for item in table if item["pattern"].lower() in lowered]

    return _scan(SECURITY_HALT_INDICATORS), _scan(SECURITY_ADVISORY_INDICATORS)


def detect_non_ecs(*chunks):
    blob = " ".join(str(c) for c in chunks if c).lower()
    markers = ("simple application server", "swas", "lightweight server",
               "container service", "ack worker", "rds instance", "polardb")
    return [m for m in markers if m in blob]


def detect_no_job_context(text):
    """A symptom with no job at all behind it is a neighbouring skill, not this one."""
    if not text:
        return False
    lowered = text.lower()
    probe_markers = ("health check", "healthcheck", "probe timeout", "listener",
                     "backend server group")
    return any(marker in lowered for marker in probe_markers)


def match_trigger_window(event_times, planned_times, window_minutes):
    """Align alarm moments with planned trigger times within +/- window."""
    matches = []
    for label, moment in event_times:
        for plan_label, plan_moment in planned_times:
            delta = abs((moment - plan_moment).total_seconds()) / 60.0
            if delta <= window_minutes:
                matches.append({"event": label, "planned": plan_label,
                                "delta_minutes": round(delta, 1)})
    return matches


# --------------------------------------------------------------------------- cloud side


def gather_cloud_facts(cli, args, notes):
    """S1. Region-scoped and account-scoped, by construction."""
    facts = {"queried": False, "instances": [], "status": {}, "errors": []}
    if args.skip_cloud:
        notes.append("Cloud read skipped on request (--offline). Every instance-side "
                     "statement below is therefore unverified.")
        return facts

    region = args.region_id
    if not region:
        notes.append("RegionId not supplied, so no cloud read was attempted. These APIs are "
                     "region-scoped: a private or public IP alone cannot be resolved across "
                     "regions. Ask the customer which region the instance is in.")
        return facts

    ids = _split_list(args.instance_id)
    private_ips = _split_list(args.private_ip)
    public_ips = _split_list(args.public_ip)
    if not (ids or private_ips or public_ips):
        notes.append("RegionId given but no instance id or IP to look for.")
        return facts

    facts["queried"] = True
    try:
        body = cli.describe_instances(region, instance_ids=ids or None,
                                      private_ips=private_ips or None,
                                      public_ips=public_ips or None)
    except CliError as exc:
        facts["errors"].append(mask_secrets(str(exc)))
        notes.append("DescribeInstances failed: {}. No instance-side fact is asserted below."
                     .format(exc.code))
        return facts

    items = (((body or {}).get("Instances") or {}).get("Instance") or [])
    facts["total_count"] = (body or {}).get("TotalCount")
    for item in items:
        inner_ips = ((item.get("VpcAttributes") or {}).get("PrivateIpAddress") or {}).get(
            "IpAddress") or []
        summary = {
            "instance_id": item.get("InstanceId"),
            "name": item.get("InstanceName"),
            "region_id": item.get("RegionId"),
            "zone_id": item.get("ZoneId"),
            "status": item.get("Status"),
            "instance_network_type": item.get("InstanceNetworkType"),
            "private_ip_addresses": inner_ips,
            "public_ip_addresses": ((item.get("PublicIpAddress") or {}).get("IpAddress") or []),
            "eip_address": (item.get("EipAddress") or {}).get("IpAddress"),
            "security_group_ids": ((item.get("SecurityGroupIds") or {}).get("SecurityGroupId")
                                   or []),
            "instance_created_time": item.get("CreationTime"),
            "expired_time": item.get("ExpiredTime"),
            "instance_type": item.get("InstanceType"),
        }
        facts["instances"].append({k: v for k, v in summary.items() if v not in (None, [], "")})

    if not facts["instances"]:
        notes.append("DescribeInstances returned no instance for this region and account. "
                     "Confirm the RegionId, the account the credential belongs to, and whether "
                     "the resource still exists. Do not proceed on an assumption about it.")
        return facts

    looked_up = [i["instance_id"] for i in facts["instances"] if i.get("instance_id")]
    if looked_up:
        try:
            status_body = cli.describe_instance_status(region, instance_ids=looked_up,
                                                       zone_id=args.zone_id)
        except CliError as exc:
            facts["errors"].append(mask_secrets(str(exc)))
            notes.append("DescribeInstanceStatus failed: {}; running state left unverified."
                         .format(exc.code))
        else:
            for item in ((status_body or {}).get("InstanceStatuses") or {}).get(
                    "InstanceStatus") or []:
                facts["status"][item.get("InstanceId")] = item.get("Status")
    return facts


def _split_list(value):
    if not value:
        return []
    if isinstance(value, (list, tuple)):
        return [str(v).strip() for v in value if str(v).strip()]
    return [part.strip() for part in re.split(r"[,\s]+", str(value)) if part.strip()]


# --------------------------------------------------------------------------- report


def text_report(session_id, user_agent, args, facts, notes, status, next_actions, analysis,
                handoff, halted=False):
    rep = []
    ap = rep.append
    ap("=" * 72)
    ap("ECS scheduled-job diagnosis - read-only report")
    ap("session id : {}".format(session_id))
    ap("user-agent : {}".format(user_agent))
    ap("=" * 72)

    ap("")
    ap("## S0  Inputs and completeness")
    ap("region        : {}".format(args.region_id or "NOT SUPPLIED (required for any cloud read)"))
    ap("object        : {}".format(args.instance_id or args.private_ip or args.public_ip
                                   or "NOT SUPPLIED"))
    ap("task type     : {}".format(args.task_type or "not stated"))
    ap("symptom state : {}".format(args.symptom or "not stated"))
    ap("expected at   : {}  ({})".format(args.expected_trigger_time or "not stated",
                                         args.customer_timezone or "timezone of that value "
                                                                  "not stated"))
    if not _inputs_sufficient(args):
        ap("")
        ap("A root cause is deliberately NOT offered. Bring back these 5 items:")
        for line in MINIMAL_INFO_REQUEST:
            ap("  " + line)

    ap("")
    ap("## S1  Cloud facts (read-only)")
    if not facts.get("queried"):
        ap("No cloud read performed. Reason is in the notes below.")
    else:
        ap("DescribeInstances ->")
        if facts.get("instances"):
            for instance in facts["instances"]:
                ap("  - " + json.dumps(instance, ensure_ascii=False))
        else:
            ap("  (no instance matched in this region under this account)")
        ap("DescribeInstanceStatus ->")
        if facts.get("status"):
            for key, value in facts["status"].items():
                ap("  - {} : {} (state as returned now, not at the trigger time)".format(
                    key, value))
        else:
            ap("  (no status returned)")
        ap("")
        ap("Scope limit: these two APIs prove existence, region, zone, network identity, "
           "current running state and which security groups are attached. They cannot prove "
           "that any job fired, what it did, or what the disk spec ceiling is.")
        ap("Note that a status read now is not a status read at the trigger time. To place "
           "the instance state at that instant the customer must supply boot time / uptime, "
           "or the console change history.")

    ap("")
    ap("## S2  Time reference normalisation")
    if analysis.get("symptom"):
        symptom = analysis["symptom"]
        ap("Task state classification (this decides which branch the evidence must serve):")
        ap("  declared by customer : {}".format(symptom.get("declared")))
        ap("  assessed             : {}".format(symptom.get("assessed")))
        if symptom.get("evidence"):
            ap("  record fields used   : " + "; ".join(symptom["evidence"]))
        ap("  meaning              : {}".format(symptom.get("meaning")))
        ap("")
    if analysis["timezone"]:
        for entry in analysis["timezone"]:
            ap("  " + json.dumps(entry, ensure_ascii=False))
    elif halted:
        ap("Not performed: the diagnosis stopped at the security gate before any timestamp was "
           "normalised.")
    else:
        ap("Nothing to normalise: no timestamp or timezone was supplied.")
    if analysis["cron"]:
        cron = analysis["cron"]
        ap("")
        ap("Cron expression : {}".format(cron.get("expression")))
        for field in cron.get("fields", []):
            ap("  - {:<14} {:<8} -> {}".format(
                field["label"], field["raw"],
                "any" if field["wildcard"] else ",".join(map(str, field["values"] or []))))
        for note in cron.get("notes", []):
            ap("  [note] " + note)
        for finding in cron.get("findings", []):
            ap("  [check] " + finding)
        if not cron.get("fields"):
            ap("  (could not expand this expression)")
        ap("")
        ap("Also worth checking, in order:")
        for rule in CRON_CHECK_RULES:
            ap("  - " + rule)
    if analysis["event"]:
        event = analysis["event"]
        ap("")
        ap("Event / alarm fields as pasted:")
        for key, value in (event.get("fields") or {}).items():
            ap("  - {} = {}".format(key, value))
        for key, value in (event.get("times") or {}).items():
            ap("  - {} = {}  -> as written {} / UTC {} / scheduling reference {}".format(
                key, value.get("input"), value.get("as_written"), value.get("utc"),
                value.get("scheduling_reference")))
            ap("    interpreted as: {}".format(value.get("source_interpretation") or
                                              "zone of this value not declared"))
        for line in event.get("interpretation", []):
            ap("  [read] " + line)
        ap("")
        ap("Dimensions to compare on the disk: " + "; ".join(DISK_PERFORMANCE_DIMENSIONS))
        ap("Monitoring window trap: a wide window averages the curve and hides a brief "
           "saturation. Re-read the metric at minute resolution around the trigger time.")
    if analysis["matches"]:
        ap("")
        ap("Trigger-time alignment (+/- {} min):".format(args.match_window_minutes))
        for match in analysis["matches"]:
            ap("  - {} aligns with {} ({} min apart)".format(
                match["event"], match["planned"], match["delta_minutes"]))
        ap("  An alignment is a correlation, not a cause. Confirm what the job actually did "
           "in that window before concluding.")

    ap("")
    ap("## S3  Facts this skill cannot obtain, and who has to supply them")
    ap("Every line below is a gap, not a conclusion. Nothing here was executed by this skill.")
    for line in analysis["gaps"]:
        ap("  - " + line)

    ap("")
    ap("## S4  Customer read-only self-check pack")
    if analysis["selfcheck"]:
        for item in analysis["selfcheck"]:
            ap("  # {}".format(item["purpose"]))
            ap("  $ {}".format(item["command"]))
            ap("  report back: {}".format(item["read_back"]))
            ap("")
        ap("Paste the printed output back as text. Do not upload whole log files: a large "
           "archive usually fails to transfer and stalls the case. Quote the lines covering "
           "the trigger minute only.")
    else:
        ap("Skipped: the case was halted at the security gate, so no inspection pack is "
           "offered. The reason and the route are in the handoff section below.")

    ap("")
    ap("## S5  Hidden scheduled activity to rule in or out")
    if analysis["hidden"]:
        for source in analysis["hidden"]:
            ap("  [ ] {}".format(source["label"]))
            ap("      where    : {}".format(source["where_to_look"]))
            ap("      expect   : {}".format(source["expected_finding"]))
            ap("      caution  : {}".format(source["note"]))
    else:
        if halted:
            ap("Not listed: the diagnosis was halted at the security gate before any source "
               "enumeration. See S7 for the reason and the route.")
        else:
            ap("Not listed: the task type was already identified explicitly, so there is no "
               "hidden source left to enumerate.")

    ap("")
    ap("## S5b Entrances and topics (region-parameterised, never a hard-coded zone)")
    for line in _entrance_lines(args):
        ap("  - " + line)
    ap("  Topics above were copied from the evidence of this tier and were not re-checked for")
    ap("  reachability or wording in the build environment. Confirm before quoting to a customer.")

    ap("")
    ap("## S6  Re-verification (read-only, after the customer acts)")
    if analysis["reverify"]:
        for line in analysis["reverify"]:
            ap("  - " + line)
    elif halted:
        ap("  Not reached: the diagnosis stopped at the security gate, so there is no finding "
           "of this skill to re-verify. Re-verification belongs to the channel it was routed "
           "to.")

    if handoff:
        ap("")
        ap("## S7  Handoff")
        for line in handoff:
            ap("  " + line)

    ap("")
    ap("## Notes and limits")
    for note in notes:
        ap("  * " + note)
    for error in facts.get("errors", []):
        ap("  * CLI: " + error)

    ap("")
    ap("STATUS: " + status)
    for action in next_actions:
        ap("NEXT_ACTION: " + action)
    return "\n".join(rep) + "\n"


# --------------------------------------------------------------------------- helpers


def _entrance_lines(args):
    """Console entrances and topics, parameterised by the customer's own region."""
    region = args.region_id or "{region_id}"
    ids = _split_list(args.instance_id)
    instance = ids[0] if len(ids) == 1 else "{instance_id}"
    lines = []
    for key, url in sorted(REFERENCE_URLS.items()):
        rendered = url.replace("{region_id}", region).replace("{instance_id}", instance)
        suffix = "" if args.region_id else "  (region still to be confirmed with the customer)"
        lines.append("{}: {}{}".format(key.replace("_", " "), rendered, suffix))
    if not args.region_id:
        lines.append("Nothing above can be resolved to a concrete entrance until the RegionId is "
                     "confirmed; a link pointed at the wrong region sends the customer to an empty "
                     "task list, which is how a missing region gets mistaken for a missing job.")
    return lines


def _inputs_sufficient(args):
    has_object = bool(args.instance_id or args.private_ip or args.public_ip)
    return bool(has_object and args.region_id and args.task_type
                and args.symptom and args.expected_trigger_time)


def _planned_moments(args, notes):
    """Place the planned trigger in the scheduling-reference frame.

    Comparing a customer-local wall clock against a UTC-marked event without converting
    first produces an alignment that means nothing, so an undeclared zone yields no moments.
    """
    value = args.expected_trigger_time
    if not value:
        return []
    rendered = normalise_reference(value, args.customer_timezone)
    if not rendered.get("parsed"):
        notes.append("Expected trigger time '{}' could not be parsed; no time alignment was "
                     "attempted.".format(value))
        return []
    reference = rendered.get("scheduling_reference")
    if not reference:
        notes.append("Expected trigger time has no declared timezone, so alarm-to-schedule "
                     "alignment was skipped. Ask which clock wrote it.")
        return []
    moment, _ = parse_timestamp(reference)
    if moment is None:
        return []
    label = "planned trigger ({} -> scheduling reference)".format(
        rendered.get("source_interpretation") or "as written")
    return [(label, moment)]


def _reverify_lines(args, analysis, facts):
    lines = []
    if analysis["cron"] and analysis["cron"].get("weekdays_missing_vixie"):
        lines.append("After the customer corrects the expression, read the next planned "
                     "trigger back from the same configuration screen and compare it with the "
                     "weekday list this report printed. Do not trust a remembered value.")
    lines.append("Re-run this script against the next trigger time and compare the record "
                 "count, duration and result amount with the values reported above.")
    if facts.get("instances"):
        lines.append("Re-read DescribeInstances for the same region and confirm the object is "
                     "still the one under discussion (id, zone, private IP unchanged).")
    lines.append("If the customer changed a job that deletes or overwrites data, confirm they "
                 "took their own snapshot or backup first, and remind them snapshots are "
                 "billed separately and can be removed once verified.")
    lines.append("Ask the customer to state the timezone of the clock they are reading, then "
                 "re-check the shift reported in S2. A constant offset means a display "
                 "artefact, not a scheduler fault.")
    return lines


def _gap_lines(args, analysis):
    gaps = [
        "Crontab / systemd timer / at / Windows Task Scheduler contents: only readable "
        "inside the guest. This skill does not go there - the customer runs the S4 pack and "
        "pastes the output, or the case moves to the Cloud Assistant / remote-connection "
        "skill.",
        "Server-side dispatch records for backup, OOS and Cloud Assistant jobs are platform "
        "internal data. When the question is 'was the job even handed out', this skill states "
        "that and the case needs a support ticket.",
        "Disk specification ceilings (IOPS and throughput) are not returned by the two read "
        "APIs used here. Point the customer at the block-storage performance topic and their "
        "own monitoring page instead of quoting a number.",
        "Which process consumed resources at a past minute can only be answered if process "
        "monitoring or atop was already running then. If it was not, say plainly that the "
        "history cannot be reconstructed.",
        "System clock and NTP state: needs `date` / `timedatectl` from the customer. A drifting "
        "clock silently invalidates every time comparison in this report.",
        "Whether the Cloud Agent service was alive at the trigger instant cannot be inferred "
        "from its state now; it needs the service start time from the customer.",
    ]
    if not analysis["timezone"]:
        gaps.insert(0, "No timezone was declared for the reported time, so no conclusion about "
                      "a missed trigger is possible yet.")
    if not (args.instance_id or args.private_ip or args.public_ip):
        gaps.insert(0, "No object identified, so even existence in the region is unverified.")
    return gaps


# --------------------------------------------------------------------------- main


def build_parser():
    parser = argparse.ArgumentParser(
        prog="cron_diagnosis.py",
        description=("Read-only diagnosis and manual guidance for ECS scheduled jobs that did "
                     "not run as expected. Never changes anything, on the cloud side or inside "
                     "the instance."),
        epilog=__doc__.split("Examples")[0] if __doc__ else None,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    identification = parser.add_argument_group("object identification")
    identification.add_argument("--instance-id",
                                help="instance id(s), comma or space separated")
    identification.add_argument("--private-ip", help="private IP(s) of the instance")
    identification.add_argument("--public-ip", help="public IP(s) of the instance")
    identification.add_argument("--region-id",
                                help="region of the instance; required for any cloud read, "
                                     "because these APIs are region-scoped")
    identification.add_argument("--zone-id", help="optional zone narrowing")

    symptom = parser.add_argument_group("symptom")
    symptom.add_argument("--task-type", choices=TASK_TYPES)
    symptom.add_argument("--symptom", choices=SYMPTOM_STATES)
    symptom.add_argument("--expected-trigger-time",
                         help='planned trigger as the customer reads it, e.g. "2026-08-17 13:36"')
    symptom.add_argument("--customer-timezone",
                         help='zone of the clock the customer read, e.g. "UTC-7", "UTC+8", '
                              '"Asia/Singapore"')
    symptom.add_argument("--observed-at",
                         help='actual observation / alarm moment, same rules as above')
    symptom.add_argument("--cron-expression",
                         help="schedule line pasted verbatim from the configuration screen")
    symptom.add_argument("--event-json", help="alarm / event JSON or key:value text as pasted")
    symptom.add_argument("--event-json-file", help="path to a local file holding the above")
    symptom.add_argument("--self-check-text",
                         help="output the customer pasted back from the read-only pack")
    symptom.add_argument("--self-check-file", help="path to a local file holding the above")
    symptom.add_argument("--problem-description",
                         help="the customer's own words, used for routing checks")
    symptom.add_argument("--record-count", type=int,
                         help="number of task records seen at the expected time")
    symptom.add_argument("--duration-seconds", type=int,
                         help="duration of the run, if a record exists")
    symptom.add_argument("--result-amount", type=int,
                         help="size of the run's result (files, rows, bytes), if known")
    symptom.add_argument("--os", choices=("linux", "windows"), default="linux",
                        help="selects the self-check pack; Windows hosts need schtasks")

    execution = parser.add_argument_group("execution")
    execution.add_argument("--match-window-minutes", type=int, default=10,
                           help="alignment tolerance between alarm and planned trigger")
    execution.add_argument("--offline", dest="skip_cloud", action="store_true",
                           help="skip the cloud read; reasoning only, clearly labelled")
    execution.add_argument("--format", choices=("text", "json"), default="text")
    execution.add_argument("--timeout", type=int, default=None,
                           help="per-call CLI timeout in seconds")
    return parser


def _run_selftest():
    """Offline boundary locks for the cron/timezone interpretation core.

    A mis-parsed schedule or a mis-placed timestamp turns into a wrong "your job
    did/did not fire" conclusion shown to the customer, so the weekday convention,
    range wraparound, seconds-field shift, and the constant-shift-vs-fault call are
    all pinned here. Pure functions only - no cloud calls, no credentials.
    """
    import datetime

    rc = 0

    def expect(name, cond):
        nonlocal rc
        print("PASS" if cond else "FAIL", name)
        if not cond:
            rc = 1

    # _expand_field: ranges, steps, lists, names, wraparound, and rejects.
    expect("ef_step", _expand_field("*/15", 0, 59) == ([0, 15, 30, 45], []))
    expect("ef_range", _expand_field("1-5", 0, 7) == ([1, 2, 3, 4, 5], []))
    expect("ef_list", _expand_field("1,3,5", 0, 7)[0] == [1, 3, 5])
    wrap_vals, wrap_notes = _expand_field("5-2", 0, 7)
    expect("ef_wrap_clamps_high", wrap_vals == [5, 6, 7])
    expect("ef_wrap_noted", any("wraps" in n for n in wrap_notes))
    expect("ef_wildcard_none", _expand_field("*", 1, 31)[0] is None)
    expect("ef_names", _expand_field("MON-FRI", 0, 7, _WEEKDAYS, 0)[0] == [1, 2, 3, 4, 5])
    expect("ef_zero_step_reject", _expand_field("*/0", 0, 59)[0] is None)
    expect("ef_oob_reject", _expand_field("99", 0, 59)[0] is None)

    # parse_cron: weekday convention, firing time, seconds shift, field-count.
    weekdays = parse_cron("0 9 * * 1-5")
    expect("pc_firing_time", weekdays.get("firing_times") == ["09:00"])
    expect("pc_covered_upper", weekdays.get("weekdays_covered_vixie")
           == ["MON", "TUE", "WED", "THU", "FRI"])
    expect("pc_missing", weekdays.get("weekdays_missing_vixie") == ["SUN", "SAT"])
    expect("pc_mon_name", parse_cron("30 8 * * MON").get("firing_times") == ["08:30"])
    expect("pc_field_count", any("Field count is 1" in f for f in parse_cron("bad")["findings"]))
    expect("pc_seconds_note",
           any("Leading seconds field" in n for n in parse_cron("* * * * * *")["notes"]))
    expect("pc_dom_dow_conflict",
           any("Both day-of-month" in f for f in parse_cron("0 0 1 * 1")["findings"]))
    expect("pc_absent", parse_cron("").get("absent") is True)
    expect("pc_hour_oob",
           any("outside" in n and "hour" in n for n in parse_cron("0 25 * * *")["notes"]))
    expect("pc_wildcard_dow_lower",
           parse_cron("0 9 * * *")["weekdays_covered_vixie"] == list(_WEEKDAYS))

    # parse_timestamp / tz_offset_hours.
    moment, is_utc = parse_timestamp("2026-01-01T12:00:00Z")
    expect("pt_utc_marked", is_utc is True and moment is not None)
    naive, naive_utc = parse_timestamp("2026-01-01 12:00:00")
    expect("pt_naive_unmarked", naive_utc is False and naive.tzinfo is None)
    expect("pt_empty", parse_timestamp("") == (None, False))
    expect("tz_named", tz_offset_hours("UTC+8") == 8)
    expect("tz_fractional", tz_offset_hours("-0530") == -5.5)
    expect("tz_utc_zero", tz_offset_hours("UTC") == 0)
    expect("tz_none", tz_offset_hours(None) is None)
    expect("tz_unresolvable", tz_offset_hours("Asia/Shanghai") is None)

    # normalise_reference: a constant whole-hour shift is a timezone artefact.
    z = normalise_reference("2026-01-01T12:00:00Z", None)
    expect("nr_shift8", z.get("shift_hours_to_reference") == 8.0)
    expect("nr_fixed_suspected", z.get("fixed_shift_suspected") is True)
    expect("nr_reference_render", z.get("scheduling_reference") == "2026-01-01 20:00:00")
    cst = normalise_reference("2026-01-01 12:00:00", "UTC+8")
    expect("nr_cst_to_utc", cst.get("utc") == "2026-01-01 04:00:00")
    expect("nr_cst_not_fixed", cst.get("fixed_shift_suspected") is False)
    expect("nr_ambiguous", normalise_reference("2026-01-01 12:00:00", None).get("ambiguous") is True)
    expect("nr_garbage", normalise_reference("garbage", None).get("parsed") is False)

    # classify_symptom: the three outcomes must not be conflated.
    expect("cs_not_generated", classify_symptom("unknown", record_count=0)["assessed"] == "not-generated")
    expect("cs_ran_empty",
           classify_symptom("failed", record_count=1, duration_seconds=1, result_amount=0)["assessed"]
           == "ran-empty")
    expect("cs_triggered_failed",
           classify_symptom("unknown", record_count=3)["assessed"] == "triggered-failed")
    expect("cs_insufficient",
           classify_symptom("custom", record_count=None)["assessed"] == "custom")

    # match_trigger_window: only plans inside +/- window pair up.
    event = [("e1", datetime.datetime(2026, 1, 1, 12, 0, 0))]
    plans = [("p1", datetime.datetime(2026, 1, 1, 12, 3, 0)),
             ("p2", datetime.datetime(2026, 1, 1, 13, 0, 0))]
    hits = match_trigger_window(event, plans, 5)
    expect("mtw_only_near", len(hits) == 1 and hits[0]["planned"] == "p1")
    expect("mtw_delta", hits and hits[0]["delta_minutes"] == 3.0)

    # routing guards.
    expect("non_ecs_ack", "ack worker" in detect_non_ecs("this is an ACK worker node"))
    expect("no_job_true", detect_no_job_context("health check failing") is True)
    expect("no_job_false", detect_no_job_context("") is False)
    expect("platform_managed_true", _is_platform_managed("hbr-file-backup") is True)
    expect("platform_managed_false", _is_platform_managed("cron") is False)

    print("SELFTEST:", "PASS" if rc == 0 else "FAIL")
    return rc


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if "--selftest" in argv:
        return _run_selftest()
    args = build_parser().parse_args(argv)
    session_id = new_session_id()
    notes = []

    cli_kwargs = {}
    if args.timeout:
        if args.timeout <= 0:
            sys.stderr.write("[WARN] --timeout must be positive; using the built-in default\n")
        else:
            cli_kwargs["timeout"] = args.timeout
    cli = AliyunCli(session_id=session_id, **cli_kwargs)

    blob = args.event_json or ""
    if args.event_json_file:
        blob = blob + "\n" + _read_local(args.event_json_file, notes)
    pasted = args.self_check_text or ""
    if args.self_check_file:
        pasted = pasted + "\n" + _read_local(args.self_check_file, notes)

    # ---- security gate: runs before any cloud read and before any advice ---------
    halt_hits, advisory_hits = detect_security_indicators(blob, pasted,
                                                          args.problem_description,
                                                          args.cron_expression)
    handoff = []
    for hit in advisory_hits:
        notes.append("Advisory sign present in the pasted text: {} - {}. Not treated as "
                     "evidence on its own.".format(hit["indicator"], hit["why"]))
    if halt_hits:
        handoff.append("Security indicators were present in the pasted evidence. This skill "
                       "stops here on purpose: it identifies, it does not clean up.")
        for hit in halt_hits:
            handoff.append("indicator: {} - {}".format(hit["indicator"], hit["why"]))
        handoff.append("An unexpected scheduled job plus one of these indicators is persistence, "
                       "not a misconfiguration. Continuing to advise removal step by step on a "
                       "production host risks a second outage.")
        handoff.append("Route: " + _target_for("intrusion") + ". Before any change, the "
                       "customer should take their own snapshot of every disk (billed "
                       "separately) so the state can be recovered.")
        handoff.append("Also hand over this already-collected context so the customer does not "
                       "repeat themselves: " + json.dumps(
                           {"region": args.region_id, "object": args.instance_id
                            or args.private_ip or args.public_ip,
                            "indicators": [h["indicator"] for h in halt_hits]},
                           ensure_ascii=False))
        report = text_report(session_id, cli.user_agent, args,
                            {"queried": False, "instances": [], "status": {}, "errors": []},
                            notes + ["Diagnosis halted at the security gate; no cloud read was "
                                     "attempted."],
                            STATUS_DEGRADED,
                            ["Escalate to the security incident response channel with the "
                             "indicator list above and the customer's own words attached. Do "
                             "not send removal commands.",
                             "If the customer wants the platform to inspect the instance "
                             "directly, that goes through the ticket authorisation flow; this "
                             "skill neither requests nor performs it."],
                            {"timezone": [], "cron": None, "event": None, "matches": [],
                             "symptom": None, "gaps": [], "selfcheck": [], "hidden": [],
                             "reverify": []},
                            handoff, halted=True)
        sys.stdout.write(report)
        return 2

    # ---- neighbour routing -------------------------------------------------------
    if detect_no_job_context(args.problem_description):
        handoff.append("The symptom describes a load-balancer health check with no job behind "
                       "it. That is outside this skill: " + _target_for("load-balancer"))
    non_ecs = detect_non_ecs(args.problem_description, blob, pasted)
    if non_ecs:
        handoff.append("The object does not look like an ECS instance ({} was mentioned). "
                       "Route to that product: {}".format(", ".join(non_ecs),
                                                          _target_for("non-ecs-product")))

    # ---- S1 cloud facts ---------------------------------------------------------
    facts = gather_cloud_facts(cli, args, notes)

    # ---- S2 reasoning -----------------------------------------------------------
    timezone_entries = []
    for value in (args.expected_trigger_time, args.observed_at):
        if value:
            entry = normalise_reference(value, args.customer_timezone)
            entry["label"] = "expected" if value == args.expected_trigger_time else "observed"
            timezone_entries.append(entry)
            if entry.get("fixed_shift_suspected"):
                notes.append("A whole-hour shift of {}h between the reported time and the "
                             "scheduling reference was computed. Before treating a missing "
                             "record as a fault, ask the customer which timezone their console "
                             "displays.".format(entry["shift_hours_to_reference"]))
    if args.expected_trigger_time and not args.customer_timezone:
        notes.append("No customer timezone declared. Emit a two-column comparison instead of a "
                     "single answer: the same record list read in the customer's zone and in "
                     "the scheduling reference.")

    cron_analysis = parse_cron(args.cron_expression)
    if not cron_analysis.get("absent") and not cron_analysis.get("fields"):
        notes.append("The cron text could not be expanded; ask for it pasted from the "
                     "configuration screen rather than described in words.")

    event_analysis = parse_event_blob(blob)
    if event_analysis.get("unparseable"):
        notes.append("The pasted alarm text was not machine-readable; request the raw JSON or a "
                     "full screenshot including the hover tooltip.")

    planned = _planned_moments(args, notes)
    observed = []
    for key, entry in (event_analysis.get("times") or {}).items():
        moment, _ = parse_timestamp(entry.get("scheduling_reference"))
        if moment is not None:
            observed.append(("{} (scheduling reference)".format(key), moment))
    if args.observed_at:
        rendered = normalise_reference(args.observed_at, args.customer_timezone)
        moment, _ = parse_timestamp(rendered.get("scheduling_reference"))
        if moment is not None:
            observed.append(("observed-at (scheduling reference)", moment))
        else:
            notes.append("--observed-at could not be placed on the scheduling reference; "
                         "no alignment attempted for it.")

    matches = match_trigger_window(observed, planned, args.match_window_minutes) \
        if observed and planned else []

    symptom_class = None
    if args.symptom or args.record_count is not None:
        symptom_class = classify_symptom(args.symptom or "unknown", args.record_count,
                                         args.duration_seconds, args.result_amount)

    analysis = {
        "timezone": timezone_entries,
        "cron": None if cron_analysis.get("absent") else cron_analysis,
        "event": None if event_analysis.get("absent") else event_analysis,
        "matches": matches,
        "symptom": symptom_class,
        "gaps": _gap_lines(args, {"timezone": timezone_entries}),
        "selfcheck": SELFCHECK_WINDOWS if args.os == "windows" else SELFCHECK_LINUX,
        "hidden": [] if args.task_type and args.task_type not in ("unknown",) else _all_sources(),
        "reverify": _reverify_lines(args, {"cron": cron_analysis}, facts),
    }
    if args.task_type in ("unknown", None, ""):
        notes.append("Task type unknown, so the hidden-source checklist is the primary output: "
                     "a host with no customer-authored schedule can still have six timers on it.")
    elif _is_platform_managed(args.task_type):
        analysis["hidden"] = [s for s in _all_sources() if s["key"] == args.task_type]

    if analysis["hidden"]:
        handoff_or_hint = ("If a listed source is confirmed as the trigger of the load or the "
                           "missed run, its own policy settings belong to its own product team "
                           "and console; this skill only points at the entry.")
        analysis["gaps"].append(handoff_or_hint)

    # ---- status + next actions --------------------------------------------------
    status, next_actions = _decide_status(args, facts, analysis, notes)

    if args.format == "json":
        payload = {
            "skill": SKILL_NAME,
            "session_id": session_id,
            "user_agent": cli.user_agent,
            "inputs": {
                "region_id": args.region_id,
                "object": args.instance_id or args.private_ip or args.public_ip,
                "task_type": args.task_type,
                "symptom": args.symptom,
                "expected_trigger_time": args.expected_trigger_time,
                "customer_timezone": args.customer_timezone,
                "os": args.os,
            },
            "cloud_facts": facts,
            "analysis": analysis,
            "entrances": _entrance_lines(args),
            "handoff": handoff,
            "notes": notes,
            "status": status,
            "next_actions": next_actions,
            "read_only_declaration": ("No write or change API is available to this skill. "
                                      "Guidance is for a human to perform."),
        }
        sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    else:
        sys.stdout.write(text_report(session_id, cli.user_agent, args, facts, notes, status,
                                     next_actions, analysis, handoff))
    return 0 if status == STATUS_OK else 2


def _decide_status(args, facts, analysis, notes):
    """OK only when the cloud fact pass succeeded; DEGRADED whenever a conclusion leans on
    customer-supplied or platform-internal data; FAIL when nothing usable came in."""
    if not any((args.instance_id, args.private_ip, args.public_ip, args.cron_expression,
                args.event_json, args.event_json_file, args.problem_description,
                args.expected_trigger_time)):
        return STATUS_FAIL, ["Collect the 5 items of S0 before running again; no analysis was "
                             "possible."]
    if facts.get("instances") and not facts.get("errors"):
        status = STATUS_OK
    elif args.skip_cloud:
        status = STATUS_DEGRADED
    else:
        status = STATUS_DEGRADED
    actions = []
    if not facts.get("queried"):
        actions.append("Obtain the RegionId from the customer, then re-run without --offline so "
                       "existence, zone and current state are verified rather than assumed.")
    if analysis["selfcheck"] and not (args.self_check_text or args.self_check_file):
        actions.append("Send the S4 read-only pack to the customer and re-run with its output; "
                       "every guest-side conclusion stays unverified until then.")
    if analysis["cron"] and analysis["cron"].get("findings"):
        actions.append("Have the customer correct the expression from the configuration screen "
                       "themselves, then re-read the printed next trigger time back from the "
                       "same screen.")
    if not actions:
        actions.append("Compare the next scheduled trigger against the record list at minute "
                       "resolution; this skill takes no corrective action of its own.")
    return status, actions


def _all_sources():
    return list(HIDDEN_SCHEDULED_SOURCES)


def _is_platform_managed(task_type):
    return task_type in ("oos", "auto-snapshot-policy", "hbr-file-backup",
                         "cloud-assistant-timed", "security-center-agent", "os-auto-update")


def _target_for(key):
    for item in HANDOFF_TARGETS:
        if item["key"] == key:
            return item["target"]
    return "the matching neighbouring skill"


def _read_local(path, notes):
    """Read a customer-provided evidence file. Local text only; never a config source."""
    if not os.path.isfile(path):
        notes.append("Evidence file not found: {}. Skipped.".format(mask_secrets(path)))
        return ""
    if os.path.getsize(path) > 2 * 1024 * 1024:
        notes.append("Evidence file larger than 2 MB: {}. Only the head was read.".format(path))
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read(2 * 1024 * 1024)
    except OSError as exc:
        notes.append("Evidence file unreadable: {} ({})".format(path, exc.strerror or exc))
        return ""


if __name__ == "__main__":
    sys.exit(main())
