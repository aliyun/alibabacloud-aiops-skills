---
domain_id: instance-down
domain_name: Instance Crashes and System Failures
sub_scenarios: [Crash / unresponsive, OS crash / blue screen, Underlying hardware failure / unexpected reboot]
version: 1.1.0
---

# Instance Crashes and System Failures — Domain Investigation Guide

**Responsibility boundary:** `SKILL.md` orchestrates questions and compound issues. This file handles complete unresponsiveness, crashes, blue screens, and unexpected reboots. If only SSH/RDP/a single service is unavailable while the system responds, prefer the network domain; do not directly classify it as a crash.

## Available Information

Follow `collect-checklists.md` §5: L1, S4, and S3 are required; others are conditional/optional.

| Command | Relevant Information |
|------|----------|
| L1 | `Status`, locks, OS, specifications, boot time |
| S4 | This instance's `HealthStatus.Name`, `Status`, scheduled events; current snapshot only |
| S3 | IDs, cycle states, and times of reboot/migration/maintenance events |
| V1 | Decoded instance screen: blue screen, panic, boot/update, login screen |
| V2 | Decoded console output: panic, lockup, OOM, file system errors; verify log times |
| M1 | CPU/network/IO over the last 24 hours (period 600), matched to the incident window |
| R1 | Diagnostic items and verbatim recommendations from a completed report |
| User-provided | Incident time, affected scope, original error, recent changes, console login availability |

A screenshot proves only the screen at capture time; no serial output does not mean normal. `Running`/`Ok` does not establish healthy OS/business operation; `InsufficientData` alone does not prove shutdown. All-zero traffic is insufficient evidence of a crash.

## Symptom Routing

| Symptom | Branch |
|------|------|
| Entire instance unresponsive/hung, all connections fail | A |
| Explicit blue screen, Kernel panic, OS crash (including Windows BSOD) | B |
| Unexpected reboot, suspected underlying hardware failure | C |

The main file adds `instance-status` for non-`Running` or locked instances. For impaired health without system-failure symptoms, use the health domain; do not force-reboot based only on `Impaired`.

## Investigation Steps

Linux guest evidence follows [Cloud Assistant Agent](../cloud-assistant.md) session consent and per-instance probes; execute only linked sections. Windows uses the relevant [guestos/windows/](../guestos/windows/_index.md) topic and returns results to this branch. Dispatch only when currently `Running` and the probe succeeds. If stopped or the probe fails, analyze existing evidence only; never start/reboot for collection.

### A: Crash / Unresponsive

1. Reuse L1/S4/S3 to distinguish non-running lifecycle state, related system events, whole-system unresponsiveness, and single-service issues.
2. For `Running`, inspect V1/V2. Mark permission-denied/unavailable items not checked; do not invent screen contents. Boot/update screens alone do not prove a hang.
3. Inspect incident-window monitoring. The main file adds performance for high CPU, disks for IO waits, or networking for security-group/single-port issues. Reuse facts across parallel domains without asserting causality first.
4. Test Cloud Assistant `PROBE_OK` under session consent. Success proves only current script execution; failure may reflect agent/permission/timeout issues and does not alone prove a crash. On Linux, when the above conditions hold, fill gaps under [Incident-Window Kernel Logs](../guestos/linux/instance-down.md#incident-window-kernel-logs) and check for this incident's system anomalies. Current command execution does not rule out historical crashes. For responsive Windows with a black screen/no desktop, use [desktop-shell](../guestos/windows/desktop-shell.md) (login Shell, Explorer, Console session); for VNC black/white screens use [vnc-login-failed](../guestos/windows/vnc-login-failed.md).
5. Read R1 if needed; without a diagnosis, summarize evidence under `common.md`. If the console is unavailable and business remains unreachable, recommend support, not a default reboot.

### B: OS Crash / Blue Screen

1. Confirm the specific error and time using screenshots, console logs, or the user's original screen. Do not treat historical logs as this crash. If Linux evidence is currently available, supplement [Incident-Window Kernel Logs](../guestos/linux/instance-down.md#incident-window-kernel-logs), reusing same-window results. On Windows, use [system-crash](../guestos/windows/system-crash.md) (BugCheck 1001 events, Crash Dump configuration, dump metadata).
2. Kernel panic, explicit blue screen/kernel hang support a system failure → root cause 1. OOM needs matching kernel/container evidence; the main file adds performance. High memory use alone does not establish OOM.
3. EXT4/XFS errors or rescue prompts must match the affected device. Confirmed corruption → root cause 4. Recommend snapshot backup first, then an appropriate rescue environment; never directly repair a mounted file system.
4. Preserve error codes, stacks, and change clues for user driver/kernel/application investigation. If Linux evidence is available and crash-file retention needs confirmation, check [Crash File Metadata](../guestos/linux/instance-down.md#crash-file-metadata); never read or upload dump contents. Windows dump configuration/metadata follows [system-crash](../guestos/windows/system-crash.md); deep dump analysis (WinDbg) is user guidance only. Recovery after reboot alone does not identify the root cause; never reboot automatically.

### C: Unexpected Reboot / Underlying Hardware Failure

1. S3 must query all cycle states, filter the incident window, and complete pagination. Quote explicit underlying-hardware findings from system events/R1 verbatim; do not guess platform internals.
2. Nearby event times establish correlation only. State root cause 2/3 only when target, interval, and other evidence support it. Completed events do not establish business recovery.
3. Add A1 if needed to verify successful manual/automated reboots. Missing audit/cloud events does not mean no guest-initiated reboot. If Linux collection is currently available, check [Boot and Shutdown Records](../guestos/linux/instance-down.md#boot-and-shutdown-records), correlating boot facts and shutdown sequences with cloud records; shutdown sequences alone do not establish the requester. Windows guest boot/shutdown-event collection is outside coverage; mark not checked.
4. If no reboot-related events are found in a successful, fully paginated query, follow the localized no-record rule in SKILL.md, limited to actual query coverage and cycle states. It does not establish that the instance has never rebooted. If logs and user symptoms remain insufficient, state in the report language that the reboot cause is unconfirmed.
5. For persistent/recurring issues with explicit platform evidence, recommend a support ticket with instance, region, event/report IDs, and times; do not migrate on the user's behalf.

## Root Causes and Remediation

| Root Cause | Evidence Boundary | Remediation Direction | Source |
|------|----------|----------|------|
| 1 OS crash / kernel hang | This incident's screen/logs explicitly support it | Assess normal reboot after collection; consider force only if normal reboot cannot complete | `repair.md` 4.2 / 5.1 |
| 2 Underlying hardware failure | Explicit system-event/report evidence matches the incident | Contact support if business remains affected; no high-risk action if unaffected | `repair.md` 5.2 |
| 3 System-event impact | Target/interval/evidence support causality | Follow verbatim event recommendations; contact support for persistent anomalies | `repair.md` 5.2 |
| 4 File system corruption | Affected-device logs/screen explicitly support it | Snapshot first, then an appropriate rescue environment | `repair.md` 3.3 |

Reboots cannot undo business interruption or unwritten-data risks. This skill can only provide such irreversible commands for the user to execute; "fix it for me" does not authorize an automatic reboot.

## Verification

After user remediation, fresh L1/S4 and necessary screenshots/logs may be queried. Health becoming `Ok` describes only that health check. OS login, original-business retesting, and user confirmation together close the loop. Describe historical recovery only from actually observed evidence.

## Coverage Gaps

No external underlying-hardware diagnostic history or automatic migration capability exists. Do not claim to have checked incident-time screens, unretained kernel/blue-screen logs, guest state after Cloud Assistant becomes unavailable, or intervals outside report coverage.
