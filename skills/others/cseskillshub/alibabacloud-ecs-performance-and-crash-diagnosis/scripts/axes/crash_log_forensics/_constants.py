#!/usr/bin/env python3
"""
_constants.py -- Embedded static data for ECS Crash & Downtime Log Forensics
============================================================================
SECURITY: This skill is strictly READ-ONLY. It never reads or writes any
credentials; authentication is resolved exclusively by the aliyun CLI default
credential chain. No AK/SK handling anywhere in this module.

Per platform rule MUST 1.1.2, scripts/ may only contain executable code, so
all static reference data (API metadata, query limits, the crash/kernel/event
log taxonomy, evidence-gap checklists, handoff signals and official-document
URLs distilled from the tier's verified help documents and support-ticket
evidence) is embedded here as Python constants. There are NO data files in
this skill.

Provenance discipline (anti-hallucination): every doc URL below is copied
verbatim from the official help-site hits or the links support engineers
actually quoted in the underlying tickets. URLs were NOT re-opened during
this development round; re-verify each link before release and record the
verification date (see references/customer-evidence-guide.md).
"""

# ---------------------------------------------------------------------------
# Skill identity & observability
# ---------------------------------------------------------------------------

SKILL_NAME = "alibabacloud-ecs-performance-and-crash-diagnosis: crash-log-forensics"
UA_TEMPLATE = "AlibabaCloud-Agent-Skills/{skill}/{session_id}"

# ---------------------------------------------------------------------------
# API / CLI metadata (all verified against the tier api-info contract)
# ---------------------------------------------------------------------------

# Central STS endpoint (region-less).
STS_ENDPOINT = "sts.aliyuncs.com"

# API versions actually invoked (the aliyun CLI carries its own metadata;
# these values are declared in related_apis.yaml and used in the report).
API_VERSIONS = {
    "ecs": "2014-05-26",
    "sts": "2015-04-01",
}

# Per-call timeout in seconds applied to EVERY subprocess API invocation
# (platform MUST 7.6.1).
DEFAULT_TIMEOUT = 60

# Batch guardrails.
MAX_INSTANCES = 50        # instance ids accepted in one run (API page size)
MAX_LOG_BYTES = 2_000_000  # customer-provided log file size cap (2 MB)
MAX_EVIDENCE_LINES = 4    # cited evidence lines kept per matched pattern
LINE_PREVIEW_CHARS = 220  # truncation width for a cited log line

# ---------------------------------------------------------------------------
# Official help documents (verbatim from the tier's verified evidence set)
# ---------------------------------------------------------------------------

DOCS = {
    # A. Console self-service evidence entry points (customer performs)
    "system_logs": ("View instance system logs and screenshots",
                    "https://help.aliyun.com/zh/ecs/user-guide/"
                    "view-system-logs-and-screenshots.md"),
    "windows_logs": ("Use logs in Windows instances (Event Viewer)",
                     "https://help.aliyun.com/zh/ecs/user-guide/"
                     "use-logs-in-windows-instances.md"),
    # B. Kdump / crash-dump preservation (customer performs)
    "kdump": ("Enable or disable the kernel crash dump (kdump) service",
              "https://help.aliyun.com/zh/ecs/user-guide/"
              "enable-or-disable-the-kernel-crash-dump-service-for-an-instance.md"),
    "reserved_memory": ("View and change the size of reserved memory "
                        "(crashkernel) on a Linux instance",
                        "https://help.aliyun.com/zh/ecs/user-guide/"
                        "view-and-change-the-size-of-reserved-memory-on-a-linux-instance.md"),
    "workbench_sys": ("Workbench system management (self-service dump/log "
                      "viewing entry)",
                      "https://help.aliyun.com/zh/ecs/user-guide/"
                      "workbench-system-management.md"),
    # C. Maintenance attributes / drills (criteria references)
    "maintenance_attrs": ("DescribeInstanceMaintenanceAttributes "
                          "(maintenance-window and auto-reboot behavior)",
                          "https://help.aliyun.com/zh/ecs/developer-reference/"
                          "api-ecs-2014-05-26-describeinstancemaintenanceattributes.md"),
    "downtime_drill": ("Downtime drill (reproduce the crash-forensics chain "
                       "in a controlled way)",
                       "https://help.aliyun.com/zh/ecs/user-guide/"
                       "downtime-drill.md"),
    "fault_drill": ("ECS disaster-tolerance fault drill",
                    "https://help.aliyun.com/zh/ecs/user-guide/"
                    "ecs-disaster-tolerance-fault-drill.md"),
    # D. Dump collection & atop (links actually quoted by support engineers
    #    in the underlying tickets)
    "collect_kdump": ("Collect kdump information after an instance "
                      "experiences an operating-system failure",
                      "https://help.aliyun.com/zh/ecs/collect-kdump-information-after-an-instance-experiences-an-operating-system-failure"
                      "#section-huc-4cm-bif"),
    "atop": ("Use the atop tool to monitor Linux system metrics",
             "https://help.aliyun.com/zh/ecs/user-guide/"
             "use-the-atop-tool-to-monitor-linux-system-metrics"),
    # E. Scene protection (snapshot) pre-step, customer performs
    "snapshot": ("How to create a snapshot",
                 "https://help.aliyun.com/document_detail/25455.html"),
    "snapshot_billing": ("Snapshot billing rules",
                         "https://help.aliyun.com/document_detail/56159.html"),
    "snapshot_delete": ("Delete a snapshot",
                        "https://help.aliyun.com/document_detail/128131.html"),
    # F. Adjacent-tier pointer (network-layer symptoms; handoff only)
    "net_capture": ("Packet capture under abnormal network conditions",
                    "https://help.aliyun.com/zh/ecs/user-guide/"
                    "how-to-grab-data-packets-when-the-network-is-abnormal.md"),
}

# ---------------------------------------------------------------------------
# Event / status-line criteria (interpretation rules, official wording
# semantics distilled in references/cloud-facts-playbook.md)
# ---------------------------------------------------------------------------

EVENT_CRITERIA = {
    "InstanceFailure.Reboot": (
        "Alibaba Cloud detected an OS-internal failure on the instance "
        "(e.g. out-of-memory, bluescreen, hang) and automatically rebooted "
        "it. Points to an in-guest cause, NOT to platform hardware."),
    "SystemFailure.Reboot": (
        "A platform-side failure (underlying host or infrastructure) "
        "triggered the instance reboot. If this event is present, escalate "
        "to a support ticket for platform-side confirmation."),
    "notification_suppression": (
        "The platform may suppress repeated downtime/reboot notifications "
        "for the same instance within a short window. Not receiving a "
        "second alert is consistent with this rule; configure event "
        "notifications (event subscription) in the console so every state "
        "change reaches you."),
}

# ---------------------------------------------------------------------------
# Crash / kernel / application log taxonomy (references/ crash-log-taxonomy.md
# holds the readable version; this table is the machine form).
#
# "and_groups" = OR of AND-groups: a line matches when EVERY regex in one
# inner group matches the same line. "sub" marks a pattern needing a
# secondary extraction check inside the entry script.
# confidence basis (requirements doc 6.4): text evidence read from
# customer-supplied logs is graded MEDIUM (no independent cloud-side
# corroboration); a hypothesis without retained evidence is LOW.
# ---------------------------------------------------------------------------

LOG_TAXONOMY = [
    {
        "key": "oom-killed",
        "os": "linux",
        "and_groups": [[r"out of memory:\s*killed process"],
                       [r"oom-kill"],
                       [r"memory cgroup out of memory"]],
        "verdict": "OOM",
        "meaning": ("The kernel OOM killer terminated a process because "
                    "physical memory was exhausted. The killed process name "
                    "and memory counters are cited from the log line."),
        "sub": "oom-victim",
        "basis": "kdump",
        "next": ("Identify the memory-hungry service from the cited process "
                 "name, then either cap it or resize memory; this skill only "
                 "guides -- the customer inspects and acts."),
    },
    {
        "key": "hung-task",
        "os": "linux",
        "and_groups": [[r"blocked for more than \d+ seconds"]],
        "verdict": "hung task",
        "meaning": ("A kernel task was blocked for over the watchdog "
                    "threshold (usually 120s), typically under severe "
                    "memory pressure or saturated disk IO. The blocked task "
                    "itself (e.g. a kernel worker) is a symptom, not the "
                    "culprit process."),
        "sub": "hung-task-name",
        "basis": "",
        "next": ("Correlate the timestamp with atop/monitoring history; "
                 "resource-exhaustion root-cause belongs to the customer's "
                 "in-guest evidence (see the atop guide)."),
    },
    {
        "key": "kernel-panic",
        "os": "linux",
        "and_groups": [[r"kernel panic - not syncing"],
                       [r"bug:? unable to handle kernel"],
                       [r"attempted to kill (init|swapper)"]],
        "verdict": "kernel panic",
        "meaning": ("The Linux kernel panicked. The panic line and the call "
                    "trace (if present) name the faulting module."),
        "sub": "panic-module",
        "basis": "kdump",
        "next": ("Capture the full serial console log around the timestamp "
                 "(console system-log doc) and enable kdump so the next "
                 "occurrence yields a vmcore."),
    },
    {
        "key": "fs-readonly",
        "os": "linux",
        "and_groups": [[r"errors=remount-ro"],
                       [r"remounting filesystem read-only"],
                       [r"ext4-fs error"]],
        "verdict": "filesystem errors / read-only remount",
        "meaning": ("The root (or other) filesystem hit errors and was "
                    "remounted read-only by the ext4 error policy; write "
                    "operations and services fail from this point on."),
        "basis": "",
        "next": ("Log reading and evidence citation stay in this skill; "
                 "the repair itself (fsck / rescue mode) must be executed "
                 "by the customer or handed off -- high-risk in-guest "
                 "writes are out of this skill's scope."),
    },
    {
        "key": "boot-stuck-init",
        "os": "linux",
        "and_groups": [[r"run /init as init process"]],
        "verdict": "boot stuck after kernel init",
        "meaning": ("Boot progress stops right after the kernel hands over "
                    "to init; with a previously remounted-read-only root "
                    "fs this points to a corrupted root filesystem."),
        "basis": "",
        "next": ("This is a boot-repair scenario: hand off to the system "
                 "boot/filesystem repair flow. Take a snapshot first; the "
                 "customer must state explicitly whether data preservation "
                 "is required."),
        "handoff": "boot-repair",
    },
    {
        "key": "kernel-power-41",
        "os": "windows",
        "and_groups": [[r"kernel[-\s]?power.{0,40}\b41\b|"
                        r"\b41\b.{0,40}kernel[-\s]?power"]],
        "verdict": "unexpected shutdown recorded (Kernel-Power 41)",
        "meaning": ("Windows recorded that the system stopped responding or "
                    "was powered off without a clean shutdown. This is a "
                    "consequence record, NOT by itself proof of a power or "
                    "cloud-platform fault."),
        "basis": "windows_logs",
        "next": ("Corroborate with EventLog 6008 and the reboot-event type; "
                 "configure the kernel memory dump before the next "
                 "occurrence (memory.dmp does not exist retroactively)."),
    },
    {
        "key": "eventlog-6008",
        "os": "windows",
        "and_groups": [[r"event[-\s]?log.{0,40}\b6008\b|"
                        r"\b6008\b.{0,40}event[-\s]?log"],
                       [r"previous system shutdown was.{0,40}unexpected"]],
        "verdict": "unexpected system shutdown (EventLog 6008)",
        "meaning": ("The EventLog service recorded the previous shutdown as "
                    "unexpected at boot time. Together with Kernel-Power 41 "
                    "it confirms an abnormal stop; neither names the "
                    "culprit component."),
        "basis": "windows_logs",
        "next": "See the Kernel-Power 41 branch: dump configuration + wait for reproduction.",
    },
    {
        "key": "bugcheck",
        "os": "windows",
        "and_groups": [[r"bugcheck"],
                       [r"stop code:\s*0x[0-9a-f]{7,8}"],
                       [r"a problem has been detected and windows has been shut down"]],
        "verdict": "Windows BugCheck (bluescreen / stop code)",
        "meaning": ("A Windows stop code (bugcheck) is present. The stop "
                    "code and the named driver/module in the bugcheck "
                    "parameters localize the fault."),
        "sub": "bugcheck-code",
        "basis": "collect_kdump",
        "next": ("Record the stop code shown in the cited line; enable the "
                 "kernel memory dump so the next bluescreen produces "
                 "memory.dmp for module-level analysis."),
    },
    {
        "key": "jvm-native-crash",
        "os": "any",
        "and_groups": [[r"hs_err_pid\d+\.log"],
                       [r"sigsegv"],
                       [r"native frame.*libzip|libzip\.so"]],
        "verdict": "JVM native crash (hs_err_pid log)",
        "meaning": ("The Java process died with a native SIGSEGV captured "
                    "in an hs_err_pid<pid>.log crash file."),
        "sub": "jdk-known-defect",
        "basis": "",
        "next": ("If the crash file belongs to the JDK ZIP-library defect "
                 "identified in support tickets (JDK-8142508 / JDK-8172418, "
                 "triggered by concurrent class loading), the fix is to "
                 "upgrade the JDK (8u402 or later per the ticket guidance); "
                 "otherwise read the # Problematic frame / siginfo section "
                 "of the crash file."),
    },
    {
        "key": "systemd-timeout-db",
        "os": "linux",
        "and_groups": [[r"timeout was exceeded",
                        r"mysqld|mariadb|mysql"],
                       [r"start operation timed out",
                        r"mysqld|mariadb|mysql"]],
        "verdict": "service start killed by systemd timeout",
        "meaning": ("The database service was killed by systemd's default "
                    "start timeout before finishing recovery. After an "
                    "InnoDB engine crash the recovery phase can take "
                    "longer than the default 5 minutes, so every start is "
                    "aborted mid-recovery (pattern confirmed in support "
                    "tickets)."),
        "basis": "",
        "next": ("Guide the customer to raise the unit's start timeout "
                 "(e.g. TimeoutStartSec) and to shut the service down with "
                 "systemctl stop instead of killing it; all steps are "
                 "executed by the customer -- this skill never changes "
                 "anything."),
    },
    {
        "key": "reboot-event-line",
        "os": "any",
        "and_groups": [[r"instancefailure\.reboot"],
                       [r"systemfailure\.reboot"]],
        "verdict": "cloud reboot event (customer-provided text)",
        "meaning": ("The pasted content contains an ECS reboot event record; "
                    "see EVENT_CRITERIA for the InstanceFailure vs "
                    "SystemFailure distinction."),
        "sub": "event-name",
        "basis": "maintenance_attrs",
        "next": ("State the event-type meaning and check whether repeated "
                 "notifications were suppressed (see the event criteria)."),
    },
]

# ---------------------------------------------------------------------------
# Handoff signals (requirements doc 1.4): out-of-scope symptom phrases found
# in the customer's own wording. Detection prints a HANDOFF line pointing to
# references/handoff-matrix.md; it never hard-blocks the read-only checks
# already running (a crashed instance may legitimately also show these).
# ---------------------------------------------------------------------------

HANDOFF_SIGNALS = [
    (r"cannot (ping|reach|connect)|connection (timed out|refused)|"
     r"packet loss|health check.{0,30}timeout|inbound.{0,30}(fail|timeout)",
     "network-layer interruption without crash evidence",
     "network-quality / VPC connectivity skill"),
    (r"\b502\b|\b504\b|bad gateway|\b404\b",
     "web-application-layer failure with no OS crash/reboot evidence",
     "website inaccessible / slow (layered) skill"),
    (r"no space left on device|disk.{0,20}(full|100%)|usage suddenly "
     r"(dropped|decreased)",
     "disk capacity / cleanup mechanism symptom, not crash forensics",
     "disk capacity & inode governance skill"),
    (r"bandwidth.{0,20}(full|max|saturate|exceeded)|traffic spike.{0,30}"
     r"(slow|stall)",
     "public bandwidth saturated during traffic spikes (often mistaken "
     "for a database or instance crash)",
     "network bandwidth diagnosis skill"),
    (r"cc attack|ddos|malicious ip|brute.?force|alipsecc?guard|"
     r"alisecprocfilter|security (guardian|module)",
     "attack / security-component suspicion",
     "host-intrusion cleanup / cloud security center skill"),
    (r"lightweight application server|simple application server|"
     r"web hosting|web site hosting",
     "non-ECS product form (Lightweight Application Server / Web "
     "hosting) -- the verified ECS read-only contract cannot see it",
     "that product line's diagnosis channel"),
    (r"fsck|rescue mode|recovery mode|grub|boot(ed)? (into a )?(loop|fail)",
     "in-guest boot/filesystem repair required (out of this skill)",
     "system boot-repair flow (customer or authorized on-machine path)"),
]

# ---------------------------------------------------------------------------
# Evidence-gap checklist (requirements doc 6.1 capability 3 / 6.6). Every
# step is executed BY THE CUSTOMER; each item carries impact notes and the
# re-check point this skill can verify afterwards from customer-provided
# output. detection = how the entry script decides whether to print the gap.
# ---------------------------------------------------------------------------

EVIDENCE_GAPS = [
    {
        "id": "linux-kdump-off",
        "os": "linux",
        "when": "no-panic-evidence",
        "title": "Kernel crash dump (kdump) state unknown or disabled",
        "detail": ("Without kdump, a kernel crash leaves no vmcore, so the "
                   "crash reason cannot be determined retroactively."),
        "steps_ref": "references/customer-evidence-guide.md (section L1)",
        "doc": "kdump",
        "impact": ("Configuration changes only take effect after a reboot; "
                   "schedule within a maintenance window and snapshot the "
                   "disks first (snapshots are billed separately)."),
        "recheck": ("After enabling, next occurrence writes "
                    "/var/crash/<timestamp>/vmcore; provide that directory "
                    "listing for re-verification."),
    },
    {
        "id": "linux-crashkernel-small",
        "os": "linux",
        "when": "no-panic-evidence",
        "title": "Reserved memory for kdump (crashkernel) may be too small",
        "detail": ("kdump enabled but crashkernel reservation smaller than "
                   "the required size also results in NO vmcore; check the "
                   "reserved-memory document."),
        "steps_ref": "references/customer-evidence-guide.md (section L2)",
        "doc": "reserved_memory",
        "impact": "Changing crashkernel requires a reboot.",
        "recheck": "Customer provides the reserved-memory setting output.",
    },
    {
        "id": "linux-atop-missing",
        "os": "linux",
        "when": "resource-or-hang",
        "title": "No historical process-level data (atop) to trace the crash",
        "detail": ("Resource exhaustion (memory/disk-IO) scenes are lost on "
                   "reboot. Install atop and shorten the sample interval to "
                   "60s (lower LOGGENERATIONS if worried about file size) "
                   "so the next event is reconstructable."),
        "steps_ref": "references/customer-evidence-guide.md (section L3)",
        "doc": "atop",
        "impact": ("atop records consume disk space; tune interval and "
                   "rotation."),
        "recheck": "After the next incident: atop -r <date> output around "
                    "the crash minute, provided by the customer.",
    },
    {
        "id": "win-dump-not-configured",
        "os": "windows",
        "when": "no-dump-evidence",
        "title": "Windows kernel memory dump not configured "
                 "(no memory.dmp)",
        "detail": ("Without the kernel memory dump setting, a bluescreen / "
                   "unexpected stop leaves no C:\\Windows\\MEMORY.DMP, so "
                   "kernel-level analysis is impossible; the dump depends "
                   "on a suitably sized pagefile (virtual memory) that can "
                   "hold the memory contents."),
        "steps_ref": "references/customer-evidence-guide.md (section W1)",
        "doc": "collect_kdump",
        "impact": ("Applying the dump setting requires a reboot to take "
                   "effect; snapshot first (billed)."),
        "recheck": "Customer confirms the setting and reports whether "
                    "MEMORY.DMP appears after the next stop.",
    },
    {
        "id": "win-eventviewer-export",
        "os": "windows",
        "when": "always",
        "title": "System/Application event log export not provided",
        "detail": ("System events around the crash minute (Kernel-Power 41, "
                   "EventLog 6008, BugCheck) come from Windows Event "
                   "Viewer; the cloud read-only surface does not include "
                   "them, so export and provide the text."),
        "steps_ref": "references/customer-evidence-guide.md (section W2)",
        "doc": "windows_logs",
        "impact": "Read-only export by the customer; no instance impact.",
        "recheck": "Paste/export the filtered events for re-analysis.",
    },
    {
        "id": "linux-console-log",
        "os": "linux",
        "when": "always",
        "title": "Console system log / screenshot not provided",
        "detail": ("The ECS console can show the serial-console system log "
                   "and screen around the incident time; it is the "
                   "first-hand evidence for 'died with no log' and "
                   "boot-stuck cases. Not readable by this skill -- the "
                   "customer exports it from the console."),
        "steps_ref": "references/customer-evidence-guide.md (section L4)",
        "doc": "system_logs",
        "impact": "Console read operation by the customer; no instance impact.",
        "recheck": "Provide the log text covering the incident window.",
    },
    {
        "id": "event-notification",
        "os": "any",
        "when": "rebooted-multiple",
        "title": "Event notifications may have been suppressed",
        "detail": ("Repeated downtime/reboot events for the same instance "
                   "within a short window can be notification-suppressed; "
                   "configure event subscription in the console for all "
                   "instance state-change events."),
        "steps_ref": "references/customer-evidence-guide.md (section L5/W3)",
        "doc": "",
        "impact": "Console configuration by the customer only.",
        "recheck": "Confirm future state-change notifications arrive.",
    },
    {
        "id": "snapshot-before-change",
        "os": "any",
        "when": "always",
        "title": "No snapshot taken before any repair/reconfig attempt",
        "detail": ("Every ticket-grade recovery flow starts with a disk "
                   "snapshot so a failed change is reversible."),
        "steps_ref": "references/customer-evidence-guide.md (section S1)",
        "doc": "snapshot",
        "impact": ("Snapshots are billed separately (see billing doc); "
                   "delete unneeded ones promptly."),
        "recheck": "Snapshot id / completion reported by the customer.",
    },
]

# ---------------------------------------------------------------------------
# Standing misconception-correction lines (output report carries them
# verbatim; requirements doc 2.3 / section 5 comparison table).
# ---------------------------------------------------------------------------

MISCONCEPTIONS = [
    ("Kernel-Power 41 / EventLog 6008 prove a power-supply or cloud-platform "
     "fault.", "No: they only record that the previous stop was unexpected. "
     "In the underlying tickets the platform side checked the host and "
     "found nothing abnormal; in-guest causes (resource exhaustion, driver "
     "or software conflict) were the more likely explanation, and the final "
     "root cause needs a dump or reproduction."),
    ("Alibaba Cloud must have logs for every downtime and can always "
     "identify the cause on the spot.", "Not always: for 'died with no log' "
     "reboots the cloud-side record may be empty, and host-level "
     "verification is a manual platform process (support ticket), not "
     "customer self-service."),
    ("Enabling kdump / kernel dump now will recover the last crash.", "No: "
     "dump configuration only captures FUTURE occurrences; the historical "
     "scene cannot be back-generated."),
    ("Huge application/site log files caused the disk IO to saturate and "
     "the system to hang.", "Generally no: large log files mainly consume "
     "disk CAPACITY; the support evidence in this tier found no case where "
     "log volume alone saturated disk IO. Suspect specific high-IO "
     "operations (backups, scheduled jobs, program defects) instead."),
    ("A 'database crashed' / 'website crashed' report is a database or "
     "web-server fault.", "Verify the layer first: the underlying tickets "
     "include a case where the DB was healthy and the ECS public bandwidth "
     "was saturated, and cases where 502s traced to abnormal-source "
     "traffic. If the instance never rebooted and no crash log exists, "
     "this skill hands off."),
    ("The support channel can fix everything on our behalf.", "This skill "
     "is strictly read-only: it gathers cloud facts, interprets the logs "
     "YOU provide, and lists steps YOU execute. No command is ever run "
     "inside the instance and no cloud resource is changed."),
]

# ---------------------------------------------------------------------------
# Structural self-checks (inline boundary assertions, run at import):
# a broken table here would silently degrade every report.
# ---------------------------------------------------------------------------

for _t in LOG_TAXONOMY:
    assert _t["and_groups"], _t["key"]
    import re as _re
    for _grp in _t["and_groups"]:
        for _pat in _grp:
            _re.compile(_pat)  # must compile
for _d in DOCS.values():
    assert _d[1].startswith("https://help.aliyun.com/"), _d
assert MAX_INSTANCES == 50 and DEFAULT_TIMEOUT > 0
