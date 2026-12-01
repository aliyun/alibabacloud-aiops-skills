# Customer Evidence Guide (Preservation Steps, Customer-Executed)

Every step in this guide is executed BY THE CUSTOMER inside their own
instance or console. This skill never runs any of them and never executes
anything inside an instance. MANDATORY delivery discipline: state WHAT the
step does, its IMPACT (reboot required / billed separately / disk usage),
and whether it is reversible, then WAIT for the customer's explicit intent
before walking through details.

Section ids (S1, L1..L5, W1..W3) are cited verbatim by the evidence-gap
checklist of `scripts/axes/crash_log_forensics/crash_log_forensics.py`.

Doc URLs were copied from the tier's verified evidence set and were not
re-opened during authoring; re-verify each URL before release and record the
verification date when quoting a step as current.

## S1 — Snapshot before any change (all OS, always first)

- **Why:** every recovery/config flow starts with a disk snapshot so a failed
  change is reversible; it also freezes the current on-disk evidence.
- **Steps (customer):** in the ECS console, create a snapshot of every disk
  of the instance before enabling dumps, editing boot parameters or any
  repair attempt.
- **Impact:** snapshots are billed separately while retained; delete
  unneeded snapshots promptly.
- **Re-check:** customer reports the snapshot id / completion state.
- **Docs:** create — https://help.aliyun.com/document_detail/25455.html ;
  billing — https://help.aliyun.com/document_detail/56159.html ;
  delete — https://help.aliyun.com/document_detail/128131.html

## L1 — Enable the kernel crash dump service (kdump, Linux)

- **Why:** without kdump a kernel crash leaves no vmcore, so the crash reason
  can never be determined retroactively ("rebooted with no log" stays
  unsolved). Enabling it now does NOT back-generate any past dump.
- **Steps (customer):** follow the official guide to check the kdump service
  state, enable it, and confirm the dump target directory; then reboot within
  a maintenance window to activate.
- **Impact:** activation requires a reboot; snapshot first (S1).
- **Re-check:** after the next occurrence the customer provides the listing
  of `/var/crash/<timestamp>/` (vmcore presence) for re-verification.
- **Doc:** https://help.aliyun.com/zh/ecs/user-guide/enable-or-disable-the-kernel-crash-dump-service-for-an-instance.md
  and post-failure collection: https://help.aliyun.com/zh/ecs/collect-kdump-information-after-an-instance-experiences-an-operating-system-failure#section-huc-4cm-bif

## L2 — Reserved memory for kdump (crashkernel, Linux)

- **Why:** kdump enabled but a too-small crashkernel reservation also results
  in NO vmcore; this is the standard fix when a crash produced no dump
  despite kdump being on.
- **Steps (customer):** view the current reserved-memory setting and adjust
  it per the official sizing guide; a reboot applies the new reservation.
- **Impact:** the reserved memory is unavailable to workloads; reboot
  required; snapshot first (S1).
- **Re-check:** customer provides the reserved-memory setting output after
  the reboot.
- **Doc:** https://help.aliyun.com/zh/ecs/user-guide/view-and-change-the-size-of-reserved-memory-on-a-linux-instance.md

## L3 — atop historical monitoring (Linux)

- **Why:** resource-exhaustion scenes (memory pressure, disk-IO saturation,
  hung tasks) are lost on reboot; atop keeps per-process history so the next
  event is reconstructable. The default sampling interval is often too coarse
  to pinpoint the crash minute.
- **Steps (customer):** install atop per the official guide; shorten the
  recording interval to 60 seconds; if disk usage is a concern, lower
  `LOGGENERATIONS` (rotation count) rather than lengthening the interval.
- **Impact:** atop records consume disk space; tune interval and rotation.
- **Re-check:** after the next incident the customer provides the `atop -r`
  output covering the crash minute.
- **Doc:** https://help.aliyun.com/zh/ecs/user-guide/use-the-atop-tool-to-monitor-linux-system-metrics

## L4 — Console system log and screenshot export (all OS)

- **Why:** the ECS console shows the serial-console system log and the
  instance screen; for "died with no log" and boot-stuck cases this is the
  first-hand evidence. This skill cannot fetch it through its verified
  read-only surface — the customer exports and provides the text.
- **Steps (customer):** in the ECS console open the instance's system log /
  screenshot view, select the incident window, and copy or download the
  content; provide it as text for `--log-file`.
- **Impact:** console read operation only; no instance impact.
- **Re-check:** log text covering the incident window is re-analyzed by the
  entry script.
- **Doc:** https://help.aliyun.com/zh/ecs/user-guide/view-system-logs-and-screenshots.md

## L5 — Event notification subscription (Linux instances)

- **Why:** repeated downtime/reboot notifications for the same instance can
  be suppressed within a short window; subscribing to instance state-change
  events (and event notifications in Message Center) makes every reboot
  visible to the customer.
- **Steps (customer):** in the console, configure system-event subscription /
  notification contacts for instance state-change and exception events.
- **Impact:** console configuration only; no instance impact.
- **Re-check:** future state-change notifications arrive; compare their
  timestamps with the customer's incident log.

## W1 — Windows kernel memory dump (memory.dmp)

- **Why:** without the kernel memory dump setting, a bluescreen or unexpected
  stop leaves no `C:\Windows\MEMORY.DMP`, so kernel-level analysis is
  impossible. Generation also depends on a suitably sized pagefile (virtual
  memory) able to hold the dump content.
- **Steps (customer):** configure the kernel memory dump per the official
  guidance and verify the pagefile/virtual-memory size on the system drive;
  a reboot applies the setting.
- **Impact:** applying the setting requires a reboot; snapshot first (S1,
  billed separately); the dump file consumes disk space.
- **Re-check:** customer confirms the setting and reports whether MEMORY.DMP
  appears after the next stop; then provide the file for analysis through a
  support ticket (the file itself is in-guest data this skill cannot read).
- **Doc:** https://help.aliyun.com/zh/ecs/collect-kdump-information-after-an-instance-experiences-an-operating-system-failure#section-huc-4cm-bif

## W2 — Windows Event Viewer export

- **Why:** the crash-minute system events (Kernel-Power 41, EventLog 6008,
  BugCheck records) live in the Windows Event Viewer; the cloud read-only
  surface does not include them, so the customer exports the text.
- **Steps (customer):** open Event Viewer, filter the System log around the
  incident time for sources Kernel-Power / EventLog / BugCheck, and export or
  copy the matching entries; provide as text for `--log-file`.
- **Impact:** read-only export by the customer; no instance impact.
- **Re-check:** exported event text is re-analyzed by the entry script.
- **Doc:** https://help.aliyun.com/zh/ecs/user-guide/use-logs-in-windows-instances.md

## W3 — Event notification subscription (Windows instances)

Same purpose and steps as L5 (console-side event subscription); the OS does
not change the console configuration path. Cross-check delivered
notifications against the Event Viewer timeline from W2.

## Workbench self-service note

Workbench system management offers customer self-service views for instance
diagnostics and logs
(https://help.aliyun.com/zh/ecs/user-guide/workbench-system-management.md).
It is listed here as a customer entry point only — this skill never executes
any command through Workbench or any other in-guest channel.
