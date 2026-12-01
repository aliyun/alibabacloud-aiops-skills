#!/usr/bin/env python3
"""Entry point of the alibabacloud-ecs-os-basic-config-check skill.

Two configuration axes are checked on one or more ECS instances:

* axis ``repo``  -- which software repository the image really uses and whether it answers;
* axis ``time``  -- which time service is installed, plus the clock, timezone and offset.

Cloud-side facts come from query APIs. In-guest facts come from a fixed whitelist of
non-mutating commands delivered through Cloud Assistant, and every command needs its own
confirmation token (``--allow-guest-cmd``). Without a token the command is only planned and
is reported as a missing reading, so the whole check still completes in a degraded mode.

Usage:
    python3 ecs_os_basic_config_check.py --region-id cn-hangzhou \
        --instance-id i-example01 --axis auto
    python3 ecs_os_basic_config_check.py --region-id cn-hangzhou \
        --instance-id i-example01 --axis time --allow-guest-cmd clock-now \
        --allow-guest-cmd timedate-status
    python3 ecs_os_basic_config_check.py --list-guest-commands
"""

import argparse
import json
import re
import sys

import _cli
from _cli import CliError, compose_guest_command, mask, new_session_id
from _constants import (
    CONSOLE_ENTRY,
    DOC_LINKS,
    DOC_LINKS_UNVERIFIED,
    END_OF_LIFE_RULES,
    EXPECTED_TIMEZONE_CN,
    FAMILY_BY_ID,
    GUEST_COMMANDS,
    GUEST_COMMAND_TIMEOUT_SECONDS,
    HANDOFF_SIGNATURES,
    MAX_INSTANCES,
    MIRROR_HOSTS,
    MIRROR_INTERNAL,
    MIRROR_PUBLIC,
    NTP_PORT,
    REPO_SIGNAL_PATTERNS,
    REFUSAL_PATTERNS,
    TIME_OFFSET_REPORT_SECONDS,
    TIME_SIGNAL_PATTERNS,
    UA_PREFIX,
    UA_TEMPLATE,
    UPSTREAM_REPO_HOSTS,
)

SKILL_LABEL = "alibabacloud-ecs-os-basic-config-check"

REPO_PLAN_LINUX = (
    "os-release",
    "architecture",
    "repo-dir",
    "repolist-yum",
    "repolist-dnf",
    "apt-sources-list",
    "apt-sources-dir",
    "apt-policy",
    "apt-config-dump",
    "apt-hold-state",
    "rpm-provider-yum",
    "resolver-config",
    "resolve-host",
    "http-probe",
    "http-probe-verbose",
    "firewall-iptables",
    "firewall-ufw",
)

TIME_PLAN_LINUX = (
    "clock-now",
    "timedate-status",
    "chrony-sources",
    "chrony-tracking",
    "chrony-conf",
    "chrony-conf-debian",
    "ntp-peers",
    "service-active-chronyd",
    "service-active-timesyncd",
    "listen-udp-123",
    "ntp-query",
    "resolve-host",
    "firewall-iptables",
    "firewall-ufw",
    "firewall-nft",
)

TIME_PLAN_WINDOWS = (
    "win-clock",
    "win-timezone",
    "win-w32tm-status",
    "win-w32tm-peers",
    "win-service-w32time",
)

RPM_FAMILY_IDS = ("alinux", "aliyun", "anolis", "centos", "rhel", "rocky", "almalinux", "fedora")
URL_HOST_PATTERN = re.compile(r"https?://([A-Za-z0-9._-]+)", re.IGNORECASE)
EL_PATH_PATTERN = re.compile(r"\bel(\d{1,2})\b|/centos/(\d{1,2})\b|/(\d{1,2})/os\b", re.IGNORECASE)
PACKAGE_NOT_AVAILABLE = dict(REPO_SIGNAL_PATTERNS).get("no-package-available", "")


class Report(object):
    """Collects instance facts, evidence, findings, handoffs and missing readings."""

    def __init__(self, session_id, region_id, axis, instance_ids):
        self.session_id = session_id
        self.region_id = region_id
        self.axis = axis
        self.instance_ids = list(instance_ids)
        self.identity = {"uidTag": "uid-unknown"}
        self.instances = []
        self.statuses = {}
        self.readings = []
        self.findings = []
        self.missing = []
        self.handoffs = []
        self.notes = []
        self.symptom = ""
        self.axes = []
        self.planned_but_not_allowed = []
        self.status = "OK"
        self.finding_seq = 0

    @property
    def readings_blob(self):
        return "\n".join(reading["output"] or "" for reading in self.readings)

    def add_finding(self, klass, summary, evidence=None, guidance=None, confidence="high"):
        self.finding_seq += 1
        finding = {
            "id": "F-%02d" % self.finding_seq,
            "class": klass,
            "summary": summary,
            "evidence": list(evidence or []),
            "guidance": list(guidance or []),
            "confidence": confidence,
        }
        self.findings.append(finding)
        return finding

    def add_missing(self, what, reason, how_to_get):
        self.missing.append({"what": what, "reason": reason, "howToProvide": how_to_get})
        if self.status == "OK":
            self.status = "DEGRADED"

    def add_fail(self, what, reason, how_to_get):
        self.add_missing(what, reason, how_to_get)
        self.status = "FAIL"

    def evidence(self, source, text):
        """One evidence line: the source of the value and a verbatim excerpt."""
        cleaned = re.sub(r"[ \t]+", " ", (text or "").strip())
        return "%s :: %s" % (source, cleaned[:600] if cleaned else "(no output captured)")


# ---------------------------------------------------------------------------
# Parsers. Every conclusion quotes a captured line instead of a remembered value.
# ---------------------------------------------------------------------------

def parse_os_release(text):
    fields = {}
    for line in (text or "").splitlines():
        if "=" not in line or line.lstrip().startswith("#"):
            continue
        key, _, value = line.partition("=")
        fields[key.strip().lower()] = value.strip().strip('"').strip("'")
    return fields


def hosts_in_text(text):
    return sorted({match.group(1).lower() for match in URL_HOST_PATTERN.finditer(text or "")})


def classify_host(host):
    host = (host or "").lower()
    if host in MIRROR_HOSTS:
        return MIRROR_HOSTS[host]
    for known in UPSTREAM_REPO_HOSTS:
        if host == known or host.endswith("." + known):
            return "upstream"
    return "other"


def matched_signal(patterns, text):
    for name, pattern in patterns:
        if re.search(pattern, text or "", re.MULTILINE):
            return name
    return None


def search(pattern, text, flags=0):
    match = re.search(pattern, text or "", flags)
    return match.group(1).strip() if match and match.groups() else None


def as_float(value):
    if value is None:
        return None
    try:
        return float(str(value).strip().rstrip("s").replace("+", ""))
    except ValueError:
        return None


def excerpt(text, limit=240):
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    return cleaned[:limit]


# ---------------------------------------------------------------------------
# Class A stage: account, instances, region
# ---------------------------------------------------------------------------

def collect_identity(report):
    import sts_token

    try:
        report.identity = sts_token.resolve_identity(report.session_id)
    except Exception as error:  # the identity pre-check must never abort the run
        report.identity = {"uidTag": "uid-unknown", "error": type(error).__name__}
    if report.identity.get("error"):
        report.add_missing(
            "calling account",
            "the identity pre-check failed with %s" % report.identity["error"],
            report.identity.get("nextAction") or "configure the local CLI profile",
        )


def collect_instances(report):
    payload, error = _cli.query_instances(report.region_id, report.instance_ids,
                                          report.session_id)
    if payload is None:
        report.add_fail(
            "instance facts",
            "DescribeInstances failed with %s" % (error.code if error else "no response"),
            "check --region-id and the instance ids, and confirm the profile can call "
            "ecs:DescribeInstances",
        )
        return

    found = {}
    for instance in nested(payload, "Instances", "Instance") or []:
        found[instance.get("InstanceId")] = instance

    for instance_id in report.instance_ids:
        instance = found.get(instance_id)
        if instance is None:
            report.add_missing(
                "facts of %s" % instance_id,
                "the id was not returned in region %s" % report.region_id,
                "confirm the id and its region; a machine owned by another account is invisible "
                "to this credential, and the account tag above shows whose view this is",
            )
            continue
        groups = nested(instance, "SecurityGroupIds", "SecurityGroup") or []
        report.instances.append(
            {
                "instanceId": instance_id,
                "status": instance.get("Status"),
                "zoneId": instance.get("ZoneId"),
                "osName": instance.get("OSName"),
                "osType": (instance.get("OSType") or "").lower(),
                "imageId": instance.get("ImageId") or nested(instance, "Image", "ImageId"),
                "instanceType": instance.get("InstanceType"),
                "networkType": instance.get("InstanceNetworkType"),
                "instanceChargeType": instance.get("InstanceChargeType"),
                "securityGroupIds": [group.get("SecurityGroupId") for group in groups
                                     if isinstance(group, dict) and group.get("SecurityGroupId")],
                "uidTag": report.identity.get("uidTag"),
            }
        )

    status_payload, status_error = _cli.query_instance_status(report.region_id,
                                                             report.instance_ids,
                                                             report.session_id)
    if status_error is None:
        for row in nested(status_payload, "InstanceStatuses", "InstanceStatus") or []:
            report.statuses[row.get("InstanceId")] = row.get("Status")

    available, available_error = _cli.query_region_resource(report.region_id, report.session_id)
    if available_error is not None:
        report.notes.append(
            "region servability is unverified (%s); do not state whether this location is "
            "offered" % available_error.code
        )
    else:
        zones = nested(available, "AvailableZones", "AvailableZone") or []
        report.notes.append(
            "region %s answered %s zone entry/entries for the calling account"
            % (report.region_id, len(zones))
        )


def nested(payload, *keys):
    current = payload
    for key in keys:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


# ---------------------------------------------------------------------------
# Class B stage: the confirmation gate in code
# ---------------------------------------------------------------------------

def build_plan(report, args):
    axes = ["repo", "time"] if args.axis == "auto" else [args.axis]
    planned = []
    for axis in axes:
        for cmd_id in plan_ids(report, axis, args.platform):
            if cmd_id not in planned:
                planned.append(cmd_id)
    return axes, planned


def plan_ids(report, axis, platform):
    windows = platform == "windows" or any(
        instance.get("osType") == "windows" for instance in report.instances
    )
    if axis == "repo":
        return () if windows else REPO_PLAN_LINUX
    return TIME_PLAN_WINDOWS if windows else TIME_PLAN_LINUX


def resolve_param(args, report, param_name):
    """Placeholder value order: explicit --param, then --target, then a captured reading."""
    values = args.param_values.get(param_name, [])
    if values:
        return values[0]
    if param_name == "url":
        for target in args.target:
            if target.lower().startswith("http"):
                return target
        host = first_seen_repo_host(report)
        return "http://%s/" % host if host else None
    if param_name == "host":
        if args.target:
            return URL_HOST_PATTERN.search(args.target[0]).group(1) if URL_HOST_PATTERN.search(
                args.target[0]) else args.target[0]
        return first_seen_time_host(report)
    return None


def first_seen_repo_host(report):
    for reading in report.readings:
        if reading["cmdId"] in ("repolist-yum", "repolist-dnf", "apt-policy", "repo-file",
                                "apt-source-file", "apt-sources-list"):
            for host in hosts_in_text(reading["output"]):
                if classify_host(host) in ("internal", "public", "upstream"):
                    return host
    return None


def first_seen_time_host(report):
    for reading in report.readings:
        if reading["cmdId"] in ("chrony-conf", "chrony-conf-debian"):
            host = search(r"^\s*server\s+([A-Za-z0-9._-]+)", reading["output"], re.MULTILINE)
            if host:
                return host
        if reading["cmdId"] == "chrony-sources":
            host = search(r"^\s*[\^*+]\s+(\S+)", reading["output"], re.MULTILINE)
            if host:
                return host
    return None


def running_instances(report, entry):
    wanted = entry.get("platform")
    selected = []
    for instance in report.instances:
        if instance.get("status") != "Running":
            continue
        if wanted == "windows" and instance.get("osType") not in ("windows", ""):
            continue
        if wanted == "linux" and instance.get("osType") == "windows":
            continue
        selected.append(instance["instanceId"])
    return selected


def execute_guest_command(report, args, cmd_id, entry):
    """Deliver one already-confirmed whitelisted command."""
    param_name = entry.get("param")
    param_value = resolve_param(args, report, param_name) if param_name else None
    try:
        command = compose_guest_command(entry["command"], param_name, param_value)
    except CliError as error:
        if error.code in ("MissingParameter", "InvalidParameter", "UnexpectedParameter"):
            report.add_missing(
                "reading of %s" % cmd_id,
                "%s (parameter gate)" % error.message,
                "rerun with --param %s=<value>, using a host or file the customer named or one "
                "already visible in a captured reading" % (param_name or "file"),
            )
        else:
            report.add_finding(
                "REFUSED",
                "the request for %s was refused by the gate: %s" % (cmd_id, error.message),
                evidence=[report.evidence("refusal gate", error.message)],
                guidance=["Give the customer the manual step instead; the skill performs no "
                          "configuration change."],
            )
        return

    targets = running_instances(report, entry)
    if not targets:
        report.add_missing(
            "reading of %s" % cmd_id,
            "no in-scope instance is reported as Running for this command's platform",
            "the skill never starts an instance; point --instance-id at a running instance or "
            "ask the customer to paste the output of: %s" % command,
        )
        return

    invoke_id, deliver_error = deliver_command(report, cmd_id, entry, command, targets)
    if deliver_error is not None or not invoke_id:
        report.add_missing(
            "reading of %s" % cmd_id,
            "Cloud Assistant did not accept the command (%s)"
            % (deliver_error.code if deliver_error else "no invoke id returned"),
            "check that the Cloud Assistant agent is installed and online, then rerun with "
            "--allow-guest-cmd %s" % cmd_id,
        )
        return

    payload, poll_error = _cli.wait_for_invocation(invoke_id, report.region_id, report.session_id)
    rows = _cli.invocation_rows(payload)
    if not rows:
        report.add_missing(
            "reading of %s" % cmd_id,
            "the invocation returned no output (%s)"
            % (poll_error.code if poll_error else "empty result set"),
            "the agent may be offline or the execution user may lack permission; ask the "
            "customer for the output of `%s` as a permitted user" % command,
        )
        return

    for row in rows:
        report.readings.append(
            {
                "cmdId": cmd_id,
                "command": command,
                "instanceId": row["instanceId"],
                "status": row["status"],
                "exitCode": row["exitCode"],
                "output": row["output"],
                "external": bool(entry.get("external")),
                "purpose": entry.get("why"),
            }
        )
        if row["status"] not in ("Success", "Finished"):
            report.add_missing(
                "reading of %s on %s" % (cmd_id, row["instanceId"]),
                "invocation status %s with exit code %s" % (row["status"], row["exitCode"]),
                "paste the output of `%s` run as a permitted user; a permission shortfall "
                "inside the guest is common and is not a network fault" % command,
            )


def deliver_command(report, cmd_id, entry, command, instance_ids):
    script_type = "RunPowerShellScript" if entry.get("platform") == "windows" else "RunShellScript"
    params = {
        "RegionId": report.region_id,
        "Type": script_type,
        "CommandContent": command,
        "Name": "os-basic-config-%s" % cmd_id,
        "Description": "Non-mutating configuration reading requested by %s" % SKILL_LABEL,
        "Timeout": GUEST_COMMAND_TIMEOUT_SECONDS,
        "ClientToken": ("%s-%s" % (report.session_id[:16], cmd_id))[:64],
    }
    for index, instance_id in enumerate(instance_ids, start=1):
        params["InstanceId.%s" % index] = instance_id
    payload, error = _cli.safe_call("ecs", "RunCommand", params,
                                    session_id=report.session_id,
                                    region_id=report.region_id)
    return (payload or {}).get("InvokeId"), error


def confirmation_prompt(cmd_id, entry, param_value):
    """The wording the agent must show the customer before asking for confirmation."""
    lines = [
        "command: %s" % entry["command"],
        "target: the listed instance(s); resolved value: %s" % (param_value or "none"),
        "effect: information only, it writes nothing and changes no configuration",
    ]
    if entry.get("external"):
        lines.append(
            "note: this command sends requests from the instance to a host outside it (%s), "
            "which can be slow or unanswered from a mainland region"
            % (param_value or "the configured target")
        )
    lines.append("purpose: %s" % entry.get("why"))
    lines.append("one yes covers this command only; rerun with --allow-guest-cmd %s" % cmd_id)
    return "; ".join(lines)


# ---------------------------------------------------------------------------
# Analysis: repository axis
# ---------------------------------------------------------------------------

def analyze_repo(report):
    os_release = parse_os_release(output_of(report, "os-release"))
    distro_id = (os_release.get("id") or "").lower()
    version = (os_release.get("version_id") or os_release.get("version") or "").lower()
    pretty = os_release.get("pretty_name") or os_release.get("name")

    if pretty:
        report.add_finding(
            "OBSERVED",
            "the guest reports %s (id %s, version %s)" % (pretty, distro_id or "unknown",
                                                          version or "unknown"),
            evidence=[report.evidence("os-release", output_of(report, "os-release"))],
        )
    else:
        report.add_missing(
            "distribution identity",
            "no os-release reading was captured",
            "allow the os-release command, or paste the content of /etc/os-release",
        )

    family = FAMILY_BY_ID.get(distro_id, "other")
    for rule in END_OF_LIFE_RULES:
        if rule["match"][0] == distro_id and str(rule["match"][1]) in version:
            report.add_finding(
                "UPSTREAM",
                "%s: %s" % (pretty or distro_id, rule["note"]),
                evidence=[report.evidence("os-release", "ID=%s VERSION_ID=%s" % (distro_id, version))],
                guidance=[
                    "Hand over the archived repository procedure in %s; the customer applies it."
                    % DOC_LINKS["software-repositories"],
                    "Expect a name resolution failure for a dead distribution host, which is not "
                    "an Alibaba Cloud fault and not a security group fault.",
                ],
            )
            break

    analyze_repo_pointers(report, family, version)
    analyze_repo_probes(report)
    analyze_package_state(report)


def analyze_repo_pointers(report, family, version):
    text = "\n".join(
        output_of(report, cmd_id)
        for cmd_id in ("repolist-yum", "repolist-dnf", "apt-policy", "repo-file",
                       "apt-source-file", "apt-sources-list", "apt-config-dump")
    )
    hosts = hosts_in_text(text)
    if not hosts:
        report.add_missing(
            "effective repository addresses",
            "no repolist or apt reading was captured",
            "allow repolist-yum or repolist-dnf on rpm images, or apt-policy on debian and "
            "ubuntu images, then rerun",
        )
        return

    buckets = {"internal": [], "public": [], "upstream": [], "other": []}
    for host in hosts:
        buckets[classify_host(host)].append(host)
    report.add_finding(
        "OBSERVED",
        "repository hosts in use: %s Alibaba Cloud internal, %s Alibaba Cloud public, "
        "%s upstream or third-party"
        % (len(buckets["internal"]), len(buckets["public"]),
           len(buckets["upstream"]) + len(buckets["other"])),
        evidence=[report.evidence("repository readings", ", ".join(hosts))],
        guidance=["Baseline for comparison: internal %s, public %s. A mirror that resolves to a "
                  "family the customer did not choose is a configuration question, not a network "
                  "one." % (MIRROR_INTERNAL, MIRROR_PUBLIC)],
    )

    outside = buckets["upstream"] + buckets["other"]
    if outside:
        report.add_finding(
            "CONFIG",
            "these repositories point outside the Alibaba Cloud mirrors: %s" % ", ".join(outside),
            evidence=[report.evidence("repository readings", ", ".join(outside))],
            guidance=[
                "Before blaming the image, compare with another instance of the same image; an "
                "upstream default is often exactly what that image ships.",
                "If the customer wants the Alibaba Cloud mirror instead, hand over %s and let "
                "the customer edit the file." % DOC_LINKS["software-repositories"],
            ],
        )

    blob = report.readings_blob
    generation = None
    for match in EL_PATH_PATTERN.finditer(blob or ""):
        generation = next((group for group in match.groups() if group), None)
        if generation:
            break
    if family in RPM_FAMILY_IDS and generation and version:
        major = version.split(".")[0]
        if generation != major:
            report.add_finding(
                "CONFIG",
                "a repository path declares release %s while the guest reports %s; the path "
                "generation and the distribution do not match" % (generation, family + " " + version),
                evidence=[report.evidence("repository readings", excerpt(blob, 300))],
                guidance=["Tell the customer that a mismatched third-party path answers with a "
                          "missing metadata file rather than a timeout; the fix is a repository "
                          "set published for this distribution, applied by the customer."],
                confidence="medium",
            )


def analyze_repo_probes(report):
    for reading in report.readings:
        cmd_id = reading["cmdId"]
        output = reading["output"] or ""
        target = (reading["command"] or "").rsplit(" ", 1)[-1]

        if cmd_id == "resolve-host":
            if not output.strip() or re.search(r"not found|servname", output, re.IGNORECASE):
                report.add_finding(
                    "UPSTREAM",
                    "name resolution answered nothing for %s" % target,
                    evidence=[report.evidence("resolve-host", output or "(empty output)")],
                    guidance=[
                        "Separate the two causes: a retired domain of an unsupported release, or "
                        "UDP port 53 not permitted. The resolver reading and the end-of-life "
                        "table decide which.",
                    ],
                )
            continue

        if cmd_id == "http-probe":
            code = search(r"^(\d{3})", output)
            seconds = as_float(search(r"^\d{3}\s+([0-9.]+)", output))
            if code in (None, "000"):
                report.add_finding(
                    "CLOUD-GATE",
                    "the probe of %s produced no HTTP status at all (curl reported %s)"
                    % (target, code or "no status"),
                    evidence=[report.evidence("http-probe", output)],
                    guidance=[
                        "Compare with the local firewall readings and the attached security group "
                        "ids of this report; rule contents are checked by the customer in %s"
                        % CONSOLE_ENTRY,
                    ],
                )
            elif code == "404":
                report.add_finding(
                    "CONFIG",
                    "the probe of %s answered HTTP 404: the host answers, the path does not exist"
                    % target,
                    evidence=[report.evidence("http-probe", output)],
                    guidance=["A missing path is a content question for the repository owner, "
                              "not a connectivity question; no rule change will help."],
                )
            elif code in ("403", "429", "503"):
                report.add_finding(
                    "PLATFORM-POLICY",
                    "the probe of %s answered HTTP %s, which is an access decision made by the "
                    "far end" % (target, code),
                    evidence=[report.evidence("http-probe", output)],
                    guidance=["If the host is an Alibaba Cloud mirror, escalate: mirror-side "
                              "address lists and public download policies are neither readable "
                              "nor changeable by this skill."],
                )
            elif code and code.startswith("2") and seconds is not None and seconds > 10:
                report.add_finding(
                    "UPSTREAM",
                    "the probe of %s answered HTTP %s in %s seconds, which matches a slow "
                    "intercontinental or rate-limited path" % (target, code, seconds),
                    evidence=[report.evidence("http-probe", output)],
                    guidance=["Suggest the internal or public mirror, or a nearer deployment. "
                              "A third-party path is not something Alibaba Cloud can tune on "
                              "request."],
                )
            continue

        if cmd_id == "http-probe-verbose":
            signal = matched_signal(REPO_SIGNAL_PATTERNS, output)
            stage = {
                "name-resolution-failure": "name resolution",
                "connection-timeout": "connection setup",
                "connection-refused-or-reset": "connection teardown at or beyond the far end",
                "tls-handshake-failure": "the TLS handshake",
                "http-not-found": "the HTTP response",
            }.get(signal)
            if stage:
                report.add_finding(
                    "CLOUD-GATE" if signal == "connection-timeout" else "UPSTREAM",
                    "the verbose probe stops during %s (%s)" % (stage, signal),
                    evidence=[report.evidence("http-probe-verbose", excerpt(output, 400))],
                    guidance=["State which layer failed: each layer has a different owner, and "
                              "only a gateway layer on the Alibaba Cloud side can be influenced "
                              "by a customer rule change."],
                )


def analyze_package_state(report):
    hold_output = output_of(report, "apt-hold-state")
    if hold_output.strip():
        report.add_finding(
            "CONFIG",
            "these packages are pinned by the image, which is a different problem from an "
            "unreachable repository: %s" % excerpt(hold_output, 200),
            evidence=[report.evidence("apt-hold-state", hold_output)],
            guidance=[
                "Explain that a pinned package is an image default that protects a platform "
                "component; unpinning is a customer-run change and the customer decides about a "
                "snapshot beforehand.",
            ],
        )
    if PACKAGE_NOT_AVAILABLE and re.search(PACKAGE_NOT_AVAILABLE, report.readings_blob, re.MULTILINE):
        report.add_finding(
            "CONFIG",
            "a reading reports the package as not available, so the repository answers but has "
            "no such content",
            evidence=[report.evidence("package manager output", excerpt(report.readings_blob, 300))],
            guidance=["Say explicitly that this is a content question for the repository owner "
                      "and not a network fault, which is the most common misdiagnosis of this "
                      "shape."],
            confidence="medium",
        )


def output_of(report, cmd_id):
    return "\n".join(reading["output"] or "" for reading in report.readings
                     if reading["cmdId"] == cmd_id)


# ---------------------------------------------------------------------------
# Analysis: time axis
# ---------------------------------------------------------------------------

def analyze_time(report):
    windows_only = bool(report.instances) and all(
        instance.get("osType") == "windows" for instance in report.instances
    )
    if windows_only:
        analyze_windows_time(report)
    else:
        analyze_linux_time(report)
    analyze_local_gateway(report)


def analyze_linux_time(report):
    timedate = output_of(report, "timedate-status")
    tracking = output_of(report, "chrony-tracking")
    sources = output_of(report, "chrony-sources")
    clock = output_of(report, "clock-now")

    if clock:
        report.add_finding(
            "OBSERVED",
            "the guest clock reads %s" % excerpt(clock, 80),
            evidence=[report.evidence("clock-now", clock)],
        )

    timezone = search(r"Time zone:\s*(\S+)", timedate) or search(r"(\w+/\w+)", clock)
    if timezone:
        unexpected = timezone.upper().endswith("UTC") or timezone.upper() == "ETC/UTC"
        report.add_finding(
            "CONFIG" if unexpected else "OBSERVED",
            "the guest timezone is %s%s" % (timezone,
                                            "" if unexpected
                                            else ", which is not UTC"),
            evidence=[report.evidence("timedate-status", timedate or clock)],
            guidance=[
                "Reporting the timezone is where this skill stops: setting it is a customer-run "
                "change.",
                "If the customer says the timezone changed on its own, the origin of the change "
                "needs an audit trail this skill cannot read; escalate as a manual review.",
            ] if unexpected else None,
        )
    else:
        report.add_missing(
            "timezone reading",
            "no timedatectl or date reading was captured",
            "allow --allow-guest-cmd timedate-status, or paste the output of timedatectl status",
        )

    implementation = detect_time_implementation(report)
    report.add_finding(
        "OBSERVED",
        "time service visible in the captured readings: %s" % implementation,
        evidence=[report.evidence("service and configuration readings",
                                  excerpt(timedate or sources or tracking or "(none)", 300))],
        guidance=["Give the customer the procedure that matches the implementation actually "
                  "present; a command written for another one fails in a confusing way."],
    )

    signal = matched_signal(TIME_SIGNAL_PATTERNS, report.readings_blob)
    if signal == "ntp-unsupported-by-implementation":
        report.add_finding(
            "CONFIG",
            "the customer ran a systemd-timesyncd control command on an image whose "
            "synchroniser is chrony; that mismatch is what the reported error means",
            evidence=[report.evidence("captured output", excerpt(report.readings_blob, 300))],
            guidance=[
                "Clarify the three Linux implementations and the Windows service: they are "
                "different programs, and a correctly running chrony needs nothing from set-ntp.",
            ],
        )
    elif signal:
        report.notes.append("the captured time readings matched the known signal %s" % signal)

    offset = as_float(search(r"System time\s*:\s*([-\d.]+)\s*seconds", tracking))
    if offset is None:
        offset = as_float(search(r"Last offset\s*:\s*([-\d.]+)\s*seconds", tracking))
    if offset is not None and abs(offset) > TIME_OFFSET_REPORT_SECONDS:
        report.add_finding(
            "UNDETERMINED",
            "the reported offset is %s seconds, larger than the %s second tolerance used here "
            "for ordinary drift" % (offset, TIME_OFFSET_REPORT_SECONDS),
            evidence=[report.evidence("chrony-tracking", tracking)],
            guidance=[
                "Correcting a clock is customer-run. If the configuration, the listener and the "
                "probes all look normal and the clock is still wrong, the cause is below the "
                "guest: report STATUS as DEGRADED and escalate to a human.",
            ],
            confidence="medium",
        )

    if sources:
        answering = bool(re.search(r"^\s*\*", sources, re.MULTILINE))
        report.add_finding(
            "OBSERVED" if answering else "CONFIG",
            "chrony reports %s" % ("a selected and answering server" if answering
                                   else "no selected and answering server"),
            evidence=[report.evidence("chrony-sources", excerpt(sources, 400))],
            guidance=None if answering else [
                "No answering server means the configured servers never reply: decide between "
                "resolution, the local filter, and the attached security groups using the other "
                "readings of this report.",
            ],
        )

    peers = output_of(report, "ntp-peers")
    if peers:
        report.add_finding(
            "OBSERVED",
            "the ntpd peer table was captured",
            evidence=[report.evidence("ntp-peers", excerpt(peers, 300))],
        )


def detect_time_implementation(report):
    found = []
    if any(output_of(report, cmd_id).strip() for cmd_id in
           ("chrony-sources", "chrony-tracking", "chrony-conf", "chrony-conf-debian")):
        found.append("chronyd")
    if output_of(report, "ntp-peers").strip():
        found.append("ntpd")
    if output_of(report, "service-active-timesyncd").strip():
        found.append("systemd-timesyncd")
    if output_of(report, "win-w32tm-status").strip():
        found.append("w32time")
    if search(r"^(\S+)", output_of(report, "service-active-chronyd")) == "active" \
            and "chronyd" not in found:
        found.append("chronyd")
    return ", ".join(found) if found else "not confirmed from captured readings"


def analyze_windows_time(report):
    status = output_of(report, "win-w32tm-status")
    if status:
        source = search(r"Source\s*:\s*(.+)", status)
        stratum = search(r"Stratum\s*:\s*(\d+)", status)
        last_sync = search(r"Last Sync Time\s*:\s*(.+)", status)
        external_source = bool(source) and "local" not in source.lower()
        report.add_finding(
            "OBSERVED" if external_source else "CONFIG",
            "the Windows time source is %s, stratum %s, last successful sync %s"
            % (source or "unread", stratum or "unread", last_sync or "unread"),
            evidence=[report.evidence("win-w32tm-status", status)],
            guidance=None if external_source else [
                "An image that is not an Alibaba Cloud published image usually ships without a "
                "configured time source. Hand over the peer configuration procedure; the "
                "customer applies it.",
            ],
        )
    else:
        report.add_missing(
            "Windows time state",
            "no w32tm status reading was captured",
            "allow --allow-guest-cmd win-w32tm-status, or paste the output of w32tm /query /status",
        )

    reading = (output_of(report, "win-timezone") or output_of(report, "win-clock")).strip()
    if reading:
        report.add_finding(
            "OBSERVED",
            "the Windows clock and timezone readings were captured",
            evidence=[report.evidence("win-clock or win-timezone", excerpt(reading, 200))],
        )
    service = output_of(report, "win-service-w32time").strip()
    if service:
        report.notes.append("the W32Time service state was captured: %s" % excerpt(service, 120))


def analyze_local_gateway(report):
    ufw = output_of(report, "firewall-ufw")
    if ufw:
        inactive = bool(re.search(r"Status:\s*inactive", ufw, re.IGNORECASE))
        report.add_finding(
            "OBSERVED",
            "the in-guest firewall front-end is %s" % ("inactive" if inactive else "active"),
            evidence=[report.evidence("firewall-ufw", excerpt(ufw, 200))],
            guidance=["An inactive in-guest firewall does not clear the cloud side: the two "
                      "layers are independent and both can block."],
        )

    iptables = output_of(report, "firewall-iptables")
    if iptables:
        blocking = len(re.findall(r"\b(?:REJECT|DROP)\b", iptables))
        report.add_finding(
            "OBSERVED" if blocking == 0 else "CLOUD-GATE",
            "the in-guest filter table contains %s explicit reject or drop rules" % blocking,
            evidence=[report.evidence("firewall-iptables", excerpt(iptables, 300))],
            guidance=None if blocking == 0 else [
                "Quote the rules verbatim to the customer; removing or reordering them is a "
                "customer-run change.",
            ],
        )

    listening = output_of(report, "listen-udp-123")
    if listening:
        answering = bool(re.search(r":%s\b" % NTP_PORT, listening))
        report.add_finding(
            "OBSERVED" if answering else "CONFIG",
            "UDP port %s is %s inside the guest" % (NTP_PORT,
                                                    "listening" if answering else "not listening"),
            evidence=[report.evidence("listen-udp-123", excerpt(listening, 300))],
            guidance=None if answering else [
                "A self-hosted time server that does not listen explains silence even when every "
                "rule is right. A plain client needs no listener at all, so confirm the role of "
                "the instance before drawing a conclusion.",
            ],
        )


# ---------------------------------------------------------------------------
# Cloud-side alignment, comparison, handoff
# ---------------------------------------------------------------------------

def analyze_cloud_side(report):
    """State what the query APIs can prove, and say plainly what they cannot."""
    attached = sorted({group for instance in report.instances
                       for group in (instance.get("securityGroupIds") or [])})
    if not report.instances:
        return
    if not attached:
        report.add_missing(
            "attached security groups",
            "DescribeInstances returned no security group ids for the in-scope instances",
            "ask the customer which groups the instance shows in the console, then have them "
            "check the rules there",
        )
        return

    report.add_finding(
        "OBSERVED",
        "the instance(s) are attached to %s security group(s): %s"
        % (len(attached), ", ".join(attached)),
        evidence=[report.evidence("DescribeInstances", ", ".join(attached))],
        guidance=[
            "Have the customer verify the rule in each group listed above. A rule added to a "
            "different group of the same region has no effect on this instance, which is the "
            "single most common dead end in this tier.",
            "Have them look for a deny entry that overlaps a permit, and for an egress default "
            "that allows only part of the traffic.",
            "What must be reachable for this tier: HTTP or HTTPS to the mirror host, UDP 53 for "
            "name resolution, UDP %s to the time server. Procedure: %s"
            % (NTP_PORT, DOC_LINKS["security-group-guide"]),
        ],
    )
    report.notes.append(
        "Rule contents are outside the API set this skill may call, so the cloud-side verdict "
        "stops at which groups are attached; reading the rules stays a customer or human step."
    )


def compare_across_instances(report):
    if len(report.instances) < 2:
        return
    grouped = {}
    for reading in report.readings:
        grouped.setdefault(reading["cmdId"], set()).add(excerpt(reading["output"], 120))
    differing = sorted(cmd_id for cmd_id, values in grouped.items() if len(values) > 1)
    report.add_finding(
        "OBSERVED",
        "the comparison across %s instance(s) in %s covers readings that differ on: %s"
        % (len(report.instances), report.region_id, ", ".join(differing) or "nothing"),
        evidence=[report.evidence("comparison", ", ".join(differing)) if differing
                  else report.evidence("comparison", "all captured readings agree")],
        guidance=[
            "Identical readings with the same failure on every instance and region point away "
            "from the instance and towards the far end or a shared rule; a difference isolates "
            "the machine or its region.",
        ],
    )


def scan_handoff(report):
    blob = " ".join([report.symptom] + [reading["output"] or "" for reading in report.readings])
    for name, pattern, target in HANDOFF_SIGNATURES:
        match = re.search(pattern, blob, re.IGNORECASE)
        if not match:
            continue
        report.handoffs.append(
            {"symptom": name, "matchedText": mask(match.group(0))[:80], "target": target}
        )
        report.add_finding(
            "OUT-OF-SCOPE",
            "a symptom of the %s domain is present, and this skill does not diagnose it" % name,
            evidence=[report.evidence("symptom scan", mask(match.group(0)))],
            guidance=[
                "Hand off to %s together with the evidence already captured." % target,
                "Use the sentence pattern of references/handoff-matrix.md and stop there.",
            ],
        )


def scan_negative_samples(report):
    """Wording that looks like this tier but belongs elsewhere."""
    lowered = report.symptom.lower()
    if "clock" in lowered and any(word in lowered for word in
                                  ("certificate", "https", "browser", "ssl")):
        report.add_finding(
            "OUT-OF-SCOPE",
            "this is a browser clock complaint, whose usual cause is an expired certificate "
            "rather than a guest clock",
            guidance=["Check certificate validity through the certificate channel before "
                      "touching time configuration."],
            confidence="medium",
        )
    if "clock" in lowered and any(word in lowered for word in ("instance type", "vivado", "fpga")):
        report.add_finding(
            "OUT-OF-SCOPE",
            "the word clock here belongs to a hardware or instance type question",
            guidance=["Route to commercial or product support."],
            confidence="medium",
        )


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def next_action(report):
    if report.status == "FAIL":
        return ("repair the scope: a valid --region-id and --instance-id, and a profile that can "
                "call ecs:DescribeInstances")
    if report.handoffs:
        return ("hand off to %s and send the captured evidence with it"
                % report.handoffs[0]["target"])
    gated = [finding for finding in report.findings if finding["class"] == "CLOUD-GATE"]
    if gated:
        return ("ask the customer to review the attached security group ids listed in this "
                "report in the console, and to compare them with the group they edited; this "
                "skill writes no rule")
    if report.planned_but_not_allowed:
        return ("still missing %s reading(s): show the customer the confirmation text of each "
                "and rerun with one --allow-guest-cmd token per agreed command, starting with %s"
                % (len(report.planned_but_not_allowed), report.planned_but_not_allowed[0]))
    if report.missing:
        return ("ask the customer to paste the specific missing readings listed above, then "
                "rerun to keep the classification evidence-based")
    return ("give the customer each finding with its class and manual procedure; this skill "
            "applies no change")


def render_text(report):
    lines = ["ECS OS basic configuration check",
             "skill: %s" % SKILL_LABEL,
             "user agent: %s" % UA_TEMPLATE.format(prefix=UA_PREFIX, skill=SKILL_LABEL,
                                                   session_id=report.session_id),
             "region: %s   axis: %s   account tag: %s"
             % (report.region_id, "/".join(report.axes) or report.axis,
                report.identity.get("uidTag", "uid-unknown")),
             ""]

    lines.append("Instance facts")
    if not report.instances:
        lines.append("  none returned")
    for instance in report.instances:
        lines.append("  %s status=%s zone=%s os=%s type=%s network=%s charge=%s"
                     % (instance["instanceId"],
                        report.statuses.get(instance["instanceId"]) or instance.get("status"),
                        instance.get("zoneId"), instance.get("osName") or instance.get("osType"),
                        instance.get("instanceType"), instance.get("networkType"),
                        instance.get("instanceChargeType")))
        lines.append("      image=%s security groups=%s"
                     % (instance.get("imageId"),
                        ", ".join(instance.get("securityGroupIds") or []) or "none returned"))
    lines.append("")

    lines.append("Captured readings (%d)" % len(report.readings))
    for reading in report.readings:
        lines.append("  [%s] %s on %s status=%s exit=%s"
                     % (reading["cmdId"], reading["command"], reading["instanceId"],
                        reading["status"], reading["exitCode"]))
        for row in (reading["output"] or "(empty)").splitlines()[:12]:
            lines.append("      | %s" % mask(row))
    if not report.readings:
        lines.append("  none: no in-guest command was confirmed")
    lines.append("")

    lines.append("Findings")
    if not report.findings:
        lines.append("  none: nothing was available to interpret")
    for finding in report.findings:
        lines.append("  %s [%s] %s (confidence %s)"
                     % (finding["id"], finding["class"], finding["summary"],
                        finding["confidence"]))
        for evidence in finding["evidence"]:
            lines.append("      evidence: %s" % mask(evidence))
        for guidance in finding["guidance"]:
            lines.append("      guidance: %s" % mask(guidance))
    lines.append("")

    if report.handoffs:
        lines.append("Handoffs")
        for handoff in report.handoffs:
            lines.append("  %s -> %s (matched text: %s)"
                         % (handoff["symptom"], handoff["target"], handoff["matchedText"]))
        lines.append("")

    if report.missing:
        lines.append("Missing readings")
        for item in report.missing:
            lines.append("  %s: %s" % (item["what"], item["reason"]))
            lines.append("      how: %s" % item["howToProvide"])
        lines.append("")

    if report.notes:
        lines.append("Notes")
        for note in report.notes:
            lines.append("  %s" % note)
        lines.append("")

    counts = {}
    for finding in report.findings:
        counts[finding["class"]] = counts.get(finding["class"], 0) + 1
    lines.append("Summary")
    lines.append("  findings by class: %s"
                 % (", ".join("%s=%s" % item for item in sorted(counts.items())) or "none"))
    lines.append("  documentation used: %s" % ", ".join("%s=%s" % item for item in
                                                        sorted(DOC_LINKS.items())))
    lines.append("  referenced in tickets, verify before quoting: %s"
                 % ", ".join(sorted(DOC_LINKS_UNVERIFIED.values())))
    lines.append("  customer-run changes start at the console: %s" % CONSOLE_ENTRY)
    lines.append("")
    lines.append("STATUS: %s" % report.status)
    lines.append("NEXT_ACTION: %s" % next_action(report))
    return "\n".join(lines)


def render_json(report):
    return json.dumps(
        {
            "skill": SKILL_LABEL,
            "sessionId": report.session_id,
            "userAgent": UA_TEMPLATE.format(prefix=UA_PREFIX, skill=SKILL_LABEL,
                                            session_id=report.session_id),
            "regionId": report.region_id,
            "axes": report.axes,
            "identity": report.identity,
            "instances": report.instances,
            "instanceStatuses": report.statuses,
            "readings": report.readings,
            "findings": report.findings,
            "handoffs": report.handoffs,
            "missing": report.missing,
            "notes": report.notes,
            "documentation": DOC_LINKS,
            "status": report.status,
            "nextAction": next_action(report),
        },
        indent=2,
        sort_keys=True,
    )


# ---------------------------------------------------------------------------
# Argument handling
# ---------------------------------------------------------------------------

def parse_args(argv):
    parser = argparse.ArgumentParser(
        prog="ecs_os_basic_config_check.py",
        description="Non-mutating check of ECS software repository and time configuration.",
    )
    parser.add_argument("--region-id", help="region of the instance, for example cn-hangzhou")
    parser.add_argument("--instance-id", action="append", default=[],
                        help="instance id, repeat to compare instances")
    parser.add_argument("--axis", choices=("repo", "time", "auto"), default="auto")
    parser.add_argument("--platform", choices=("auto", "linux", "windows"), default="auto")
    parser.add_argument("--target", action="append", default=[],
                        help="host or URL the customer asked about")
    parser.add_argument("--symptom", default="",
                        help="customer wording, used for handoff triage only")
    parser.add_argument("--allow-guest-cmd", action="append", default=[],
                        help="confirmation token for one whitelisted in-guest command")
    parser.add_argument("--param", action="append", default=[],
                        help="placeholder value as file=NAME, host=NAME or url=URL")
    parser.add_argument("--session-id", help="override the generated session id, for tests")
    parser.add_argument("--output", choices=("text", "json"), default="text")
    parser.add_argument("--list-guest-commands", action="store_true",
                        help="print the whitelist and the refusal patterns, then exit")
    parser.add_argument("--explain-command", metavar="CMD",
                        help="print the confirmation message of one whitelisted command")
    parser.add_argument("--timeout", type=int,
                        help="per-call timeout in seconds for the CLI layer")
    return parser.parse_args(argv)


def parse_params(values):
    bucket = {}
    for item in values or []:
        key, separator, value = item.partition("=")
        if not separator or key not in ("file", "host", "url") or not value:
            print("[WARN] ignoring an unusable --param value: %s" % item)
            continue
        bucket.setdefault(key, []).append(value)
    return bucket


def list_guest_commands():
    print("Whitelisted in-guest commands, one line each:")
    for cmd_id in sorted(GUEST_COMMANDS):
        entry = GUEST_COMMANDS[cmd_id]
        print("  %-24s platform=%-7s external=%-5s %s"
              % (cmd_id, entry["platform"], entry["external"], entry["command"]))
        print("  %-24s %s" % ("", entry["why"]))
    print("\nRefusal patterns applied to the composed command:")
    for pattern in REFUSAL_PATTERNS:
        print("  %s" % pattern)
    return 0


def explain_command(cmd_id):
    entry = GUEST_COMMANDS.get(cmd_id)
    if entry is None:
        print("Refused: %s is not on the whitelist." % cmd_id)
        print("Nothing outside references/guest-diagnostic-commands.md is ever executed.")
        return 2
    print("command id: %s" % cmd_id)
    print("  %s" % confirmation_prompt(cmd_id, entry, None))
    return 0


def _run_selftest():
    """Offline boundary locks for the pure parsing / host-classification core.

    ``classify_host`` decides whether a captured repo URL is an Alibaba mirror,
    a trusted upstream or an unrecognised host -- the whole "is this repo
    legitimate" conclusion rests on it, so the subdomain dot-boundary must not
    regress (a suffix without the dot would let an attacker host like
    ``notarchive.ubuntu.com`` masquerade as an upstream). ``parse_os_release``,
    ``hosts_in_text``, ``search`` and ``as_float`` normalise raw captured text.
    Pure logic only - no cloud, no credentials, no subprocess.
    """
    rc = 0

    def expect(name, cond):
        nonlocal rc
        if cond:
            print("PASS {0}".format(name))
        else:
            print("FAIL {0}".format(name))
            rc = 1

    # --- classify_host: exact mirror map, upstream with a hard dot boundary
    expect("ch_mirror_exact_public", classify_host("mirrors.aliyun.com") == "public")
    expect("ch_mirror_exact_internal", classify_host("mirrors.cloud.aliyuncs.com") == "internal")
    expect("ch_mirror_case_insensitive", classify_host("MIRRORS.ALIYUN.COM") == "public")
    expect("ch_upstream_exact", classify_host("archive.ubuntu.com") == "upstream")
    expect("ch_upstream_subdomain", classify_host("cdn.archive.ubuntu.com") == "upstream")
    # dot-boundary safety: these MUST NOT be mislabelled upstream
    expect("ch_no_dot_boundary_upstream", classify_host("notarchive.ubuntu.com") == "other")
    expect("ch_suffix_then_attacker", classify_host("archive.ubuntu.com.evil.net") == "other")
    expect("ch_mirror_subdomain_other", classify_host("x.mirrors.aliyun.com") == "other")
    expect("ch_unknown_host_other", classify_host("github.com") == "other")
    expect("ch_empty_other", classify_host("") == "other")

    # --- hosts_in_text: extract + lowercase + dedup https/http hosts
    expect("hit_dedup_lower", hosts_in_text(
        "https://Example.COM/a http://foo.bar/x https://Example.COM/y")
        == ["example.com", "foo.bar"])
    expect("hit_none_empty", hosts_in_text("") == [])

    # --- parse_os_release: skips comments / non-kv lines, strips quotes
    parsed = parse_os_release(
        '# comment\nNAME="Ubuntu"\nVERSION_ID=\'22.04\'\nBAD_LINE\nID=ubuntu')
    expect("pr_kv_quotes", parsed.get("name") == "Ubuntu" and parsed.get("version_id") == "22.04")
    expect("pr_lowercases_key", "id" in parsed and parsed["id"] == "ubuntu")
    expect("pr_skips_junk", "bad_line" not in parsed)
    # a commented assignment ('# ID=x') still carries '=', so only the comment guard
    # (not the '=' test) can drop it -- this is the case that pins that guard.
    commented = parse_os_release("# ID=commented_out\nID=real")
    expect("pr_skips_commented_kv", commented == {"id": "real"} and "# id" not in commented)
    expect("pr_empty_dict", parse_os_release("") == {})

    # --- as_float: strips trailing 's' and leading '+', None on junk/empty
    expect("af_plain", as_float("1.5") == 1.5)
    expect("af_strip_seconds", as_float("0.001s") == 0.001)
    expect("af_strip_plus", as_float("+0.02") == 0.02)
    expect("af_junk_none", as_float("abc") is None)
    expect("af_empty_none", as_float("") is None)
    expect("af_none_none", as_float(None) is None)

    # --- search: returns group(1) only, None when no group or no match
    expect("se_group1", search(r"key=(\w+)", "xx key=abc yy") == "abc")
    expect("se_no_group_none", search(r"\d+", "abc123") is None)
    expect("se_nomatch_none", search(r"key=(\w+)", "nothing") is None)

    print("SELFTEST: {0}".format("PASS" if rc == 0 else "FAIL"))
    return rc


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        return _run_selftest()
    args = parse_args(argv)
    if args.list_guest_commands:
        return list_guest_commands()
    if args.explain_command:
        return explain_command(args.explain_command)

    instance_ids = [item.strip() for item in args.instance_id if item.strip()]
    if not args.region_id or not instance_ids:
        print("Refused: --region-id and at least one --instance-id are required, so a "
              "conclusion can never be attached to the wrong machine.", file=sys.stderr)
        print("STATUS: FAIL")
        print("NEXT_ACTION: rerun with --region-id and one or more --instance-id")
        return 2
    if len(instance_ids) > MAX_INSTANCES:
        print("Refused: %s instance ids exceed the %s instance batch limit of this skill."
              % (len(instance_ids), MAX_INSTANCES), file=sys.stderr)
        print("STATUS: FAIL")
        print("NEXT_ACTION: rerun on a smaller set of instances")
        return 2

    args.param_values = parse_params(args.param)
    report = Report(args.session_id or new_session_id(), args.region_id, args.axis, instance_ids)
    report.symptom = mask(args.symptom)[:500]

    collect_identity(report)
    collect_instances(report)
    if args.timeout:
        report.notes.append("an explicit per-call timeout of %s seconds was used" % args.timeout)
    report.axes, planned = build_plan(report, args)

    allowed = [cmd_id for cmd_id in args.allow_guest_cmd if cmd_id in GUEST_COMMANDS]
    for cmd_id in args.allow_guest_cmd:
        if cmd_id not in GUEST_COMMANDS:
            report.add_finding(
                "REFUSED",
                "%s is not a whitelisted command id, so nothing ran for it" % cmd_id,
                guidance=["Choose an id from references/guest-diagnostic-commands.md, or ask "
                          "the customer to run the step and paste the output."],
            )

    for cmd_id in planned:
        if cmd_id in allowed:
            execute_guest_command(report, args, cmd_id, GUEST_COMMANDS[cmd_id])
            continue
        entry = GUEST_COMMANDS[cmd_id]
        report.planned_but_not_allowed.append(cmd_id)
        report.add_missing(
            "reading of %s" % cmd_id,
            "no confirmation token was supplied for this command",
            "show this to the customer first: %s" % confirmation_prompt(
                cmd_id, entry, resolve_param(args, report, entry.get("param"))
                if entry.get("param") else None),
        )

    if "repo" in report.axes:
        analyze_repo(report)
    if "time" in report.axes:
        analyze_time(report)
    analyze_cloud_side(report)
    compare_across_instances(report)
    scan_negative_samples(report)
    scan_handoff(report)

    print(render_text(report) if args.output == "text" else render_json(report))
    return 0 if report.status in ("OK", "DEGRADED") else 1


if __name__ == "__main__":
    sys.exit(main())
