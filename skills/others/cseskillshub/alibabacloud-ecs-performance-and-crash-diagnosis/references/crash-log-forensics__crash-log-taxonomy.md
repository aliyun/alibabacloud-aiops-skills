# Crash Log Taxonomy (Pattern -> Verdict -> Next Step)

Deterministic interpretation rules for crash/downtime log text. The machine
form of this table is embedded in `scripts/axes/crash_log_forensics/_constants.py` (`LOG_TAXONOMY`,
`EVENT_CRITERIA`) and applied by `scripts/axes/crash_log_forensics/crash_log_forensics.py`; this file
is the readable authority. Every verdict in the report cites the exact
matching log line(s) — a verdict without a cited line is not allowed.

Provenance: patterns and interpretations are distilled from the tier's
support-ticket evidence and the official help documents linked below. Doc
URLs were copied from the tier's verified evidence set and were NOT re-opened
during authoring; re-verify each URL before release and record the
verification date in the report you hand to the customer.

## Confidence grading (mandatory labels)

- **MEDIUM** — verdict interpreted from customer-provided log text; no
  cloud-side read-only surface can independently re-verify it.
- **LOW** — the incident scene was lost (a reboot clears memory/IO state) and
  no retained evidence was provided; only hypotheses are possible.
- Every root-cause hypothesis is additionally marked "pending customer
  verification" until the customer confirms it with new evidence.

## Linux kernel / system log patterns

| Key | Match text (customer-visible error string) | Verdict | Meaning | Next step |
|---|---|---|---|---|
| `oom-killed` | `Out of memory: Killed process <pid> (<name>)`, `oom-kill`, `memory cgroup out of memory` | OOM | The kernel OOM killer terminated a process because physical memory was exhausted; the killed process name and counters are cited from the line | Identify the memory-hungry service from the cited process name; the customer inspects and caps/resizes it (guidance only) |
| `hung-task` | `INFO: task <name>:<pid> blocked for more than 120 seconds` | hung task | A kernel task was blocked beyond the watchdog threshold, typically under severe memory pressure or saturated disk IO; the blocked task (often a kernel worker) is a symptom, not the culprit | Correlate the timestamp with atop/monitoring history; process-level attribution comes from customer-provided in-guest evidence (see the atop guide in [customer-evidence-guide.md](customer-evidence-guide.md)) |
| `kernel-panic` | `Kernel panic - not syncing`, `BUG: unable to handle kernel`, `Attempted to kill init/swapper` | kernel panic | The kernel panicked; the panic line and call trace (if present) name the faulting module | Capture the full serial console log around the timestamp (console export) and enable kdump so the next occurrence yields a vmcore |
| `fs-readonly` | `errors=remount-ro`, `Remounting filesystem read-only`, `EXT4-fs error` | filesystem errors / read-only remount | The filesystem hit errors and was remounted read-only by the ext4 error policy; writes and services fail from that point | Log reading stays in this skill; the repair itself (fsck / rescue mode) is customer-executed or handed off — high-risk in-guest writes are out of scope (see [handoff-matrix.md](handoff-matrix.md)) |
| `boot-stuck-init` | `Run /init as init process` (boot stops right after) | boot stuck after kernel init | Boot progress stops where the kernel hands over to init; with a previously read-only remounted root fs this points to root-filesystem corruption | Hand off to the boot-repair flow; snapshot first; the customer states explicitly whether data preservation is required |
| `systemd-timeout-db` | `Job for mysqld.service failed because a timeout was exceeded`, `start operation timed out` (with mysqld/mariadb/mysql) | service start killed by systemd timeout | After an InnoDB engine crash the recovery phase can take longer than the service manager's start timeout (commonly 5 minutes by default), so every start is aborted mid-recovery — a pattern confirmed in this tier's tickets | Guide the customer to raise the unit's start timeout (e.g. `TimeoutStartSec`) and to stop the service with `systemctl stop <unit>` instead of killing it; all changes are customer-executed |

## Windows event / dump patterns

| Key | Match text | Verdict | Meaning | Next step |
|---|---|---|---|---|
| `kernel-power-41` | Event ID 41 from source `Kernel-Power` | unexpected shutdown recorded | Windows recorded that the system stopped responding or lost power without a clean shutdown; this is a consequence record, NOT by itself proof of a power or cloud-platform fault | Corroborate with EventLog 6008 and the reboot-event type; configure the kernel memory dump BEFORE the next occurrence (memory.dmp never exists retroactively) |
| `eventlog-6008` | Event ID 6008, `The previous system shutdown was unexpected` | unexpected system shutdown | The event log service recorded the previous shutdown as unexpected at boot; together with Kernel-Power 41 it confirms an abnormal stop, neither names the culprit | Same branch as Kernel-Power 41: dump configuration plus wait for reproduction |
| `bugcheck` | `BugCheck`, `STOP: 0x000000xx`, `A problem has been detected and Windows has been shut down` | Windows BugCheck (bluescreen / stop code) | A stop code is present; the stop code and the named driver/module localize the fault | Record the stop code from the cited line; enable the kernel memory dump so the next bluescreen produces memory.dmp for module-level analysis |

## Application-level crash patterns

| Key | Match text | Verdict | Meaning | Next step |
|---|---|---|---|---|
| `jvm-native-crash` | `hs_err_pid<pid>.log`, `SIGSEGV`, `native frame ... libzip.so` | JVM native crash | The Java process died with a native segmentation fault captured in an `hs_err_pid<pid>.log` crash file | If the file shows JDK 8 older than update 402 and a fault inside the JDK ZIP library during concurrent class loading, it matches the known JDK-8 defects JDK-8142508 / JDK-8172418 confirmed in this tier's tickets — guidance: upgrade the JDK to 8u402 or later. Otherwise read the `# Problematic frame` and `siginfo` sections of the crash file |

## Cloud reboot-event lines (customer-provided text)

| Key | Match text | Verdict | Meaning (official event semantics) |
|---|---|---|---|
| `reboot-event-line` | `InstanceFailure.Reboot` | cloud reboot event | Alibaba Cloud detected an OS-internal failure on the instance (e.g. out-of-memory, bluescreen, hang) and automatically rebooted it. Points to an in-guest cause, NOT to platform hardware |
| `reboot-event-line` | `SystemFailure.Reboot` | cloud reboot event | A platform-side failure (underlying host or infrastructure) triggered the reboot. If this event is present, escalate to a support ticket for platform-side confirmation |

**Notification suppression rule:** the platform may suppress repeated
downtime/reboot notifications for the same instance within a short window.
Not receiving a second alert is consistent with this rule and does NOT mean
the second reboot did not happen; recommend configuring event notifications
(event subscription) in the console so every state change reaches the
customer (steps in [customer-evidence-guide.md](customer-evidence-guide.md)).

These event records are interpreted from text the customer exports (console
system events / notifications); this skill's verified read-only surface
cannot fetch the event history itself — see
[cloud-facts-playbook.md](cloud-facts-playbook.md).

## Official basis documents

| Topic | Document | URL |
|---|---|---|
| Console system log & screenshot export | View instance system logs and screenshots | https://help.aliyun.com/zh/ecs/user-guide/view-system-logs-and-screenshots.md |
| Windows event log inspection | Use logs in Windows instances | https://help.aliyun.com/zh/ecs/user-guide/use-logs-in-windows-instances.md |
| kdump service | Enable or disable the kernel crash dump service for an instance | https://help.aliyun.com/zh/ecs/user-guide/enable-or-disable-the-kernel-crash-dump-service-for-an-instance.md |
| Reserved memory (crashkernel) | View and change the size of reserved memory on a Linux instance | https://help.aliyun.com/zh/ecs/user-guide/view-and-change-the-size-of-reserved-memory-on-a-linux-instance.md |
| Dump collection after OS failure | Collect kdump information after an instance experiences an operating-system failure | https://help.aliyun.com/zh/ecs/collect-kdump-information-after-an-instance-experiences-an-operating-system-failure#section-huc-4cm-bif |
| atop monitoring | Use the atop tool to monitor Linux system metrics | https://help.aliyun.com/zh/ecs/user-guide/use-the-atop-tool-to-monitor-linux-system-metrics |
| Maintenance window / auto-reboot behavior | DescribeInstanceMaintenanceAttributes (reference for event wording only; not called by this skill) | https://help.aliyun.com/zh/ecs/developer-reference/api-ecs-2014-05-26-describeinstancemaintenanceattributes.md |
