---
domain_id: performance-issue
domain_name: Instance Performance Anomalies
sub_scenarios: [High CPU / load, High memory / OOM, Sluggish instance / slow response]
version: 1.1.0
---

# Instance Performance Anomalies — Domain Investigation Guide

**Responsibility boundary:** `SKILL.md` orchestrates questions, phases, and compound issues. This file provides evidence interpretation and branches; remediation is in `repair.md`. Read-only guest evidence follows [Cloud Assistant Agent](../cloud-assistant.md); if unavailable, ask the user to execute and return redacted output. Select commands using L1 `OSType`; Linux executes only linked sections below, Windows follows the relevant topic checklist under [guestos/windows/](../guestos/windows/_index.md). Return results here and reuse same-window samples.

## Available Information

First round follows `collect-checklists.md` §2; reuse results without identical-parameter queries.

| Command | Relevant Information |
|------|----------|
| L1 | `Status`, lock reason, `OSType`, `InstanceType`, `Cpu`, `Memory` (capacity, not utilization) |
| M2 | CMS `CPUUtilization`; parse `Datapoints` and verify timestamps |
| M3 (for memory symptoms) | `memory_usedutilization`; empty data does not mean normal |
| M1 (optional) | Incident-window `CPU`, BPS/IOPS, public/private network metrics; burstable `CPUCreditBalance`/`CPUCreditUsage` |
| User-provided | Incident interval, whole-system versus specific-business slowness, recent configuration/load changes |

Latest values describe sample time only. For historical issues, query the corresponding interval using `describe-metric-list` under `cli-commands.md` §3.4; M1 has no memory utilization. Missing points are not 0; peaks/averages do not prove duration. Load includes runnable tasks and some IO waits, not just CPU utilization.

## Symptom Routing

| Symptom | Branch |
|------|------|
| High CPU/load, identifying CPU-consuming processes | A |
| High memory, OOM, killed processes | B |
| General sluggishness/slow response without a clear resource bottleneck | C |

For a single slow URL/service, also verify network/service evidence; do not assume whole-instance failure. The main file adds `instance-status` for non-`Running`/locked instances and `instance-down` for explicit blue screen/crash/unexpected reboot. Windows stuck/timed-out shutdown, slow boot, and Pending Reboot guest collection is outside coverage; add `instance-status` for cloud evidence only.

## Investigation Steps

### A: High CPU / Load

1. Reuse M2/M1 and verify incident coverage. CPU ≥70% merits attention; ≥90% is high. These are clues, not proof of an abnormal process.
2. Linux: obtain short samples under [CPU and Load](../guestos/linux/performance-issue.md#cpu-and-load) to distinguish CPU queues, waits, and consuming processes. Windows: [performance-slow](../guestos/windows/performance-slow.md) (CPU sampling, process usage, handle counts). `Get-Process.CPU` is cumulative CPU time, not current percentage; interval sampling is required for current consumption.
3. For high load without high CPU, correlate Linux R/D states and wait metrics. If disk-level evidence is needed, the main file adds `disk-storage`; D state or iowait alone does not prove disk damage.
4. For burstable instances, check depleted credits against specification mode and incident time. Low credits alone do not prove throttling; do not guess performance mode.
5. With an identified PID, ask the user to confirm workload, task, and concurrency. Without process evidence, report CPU pressure only; do not invent process names or recommend direct termination.

### B: High Memory / OOM

1. Reuse M3; no CMS data means unknown. Linux: inspect available memory, process use, and paging under [Memory and Paging](../guestos/linux/performance-issue.md#memory-and-paging), correlated with business behavior. Low free memory or large caches alone do not establish insufficient memory.
2. For killed Linux processes or suspected OOM, check incident logs, cgroup/unit limits, victim kill priority (`oom_score_adj`), and the overcommit policy under [OOM](../guestos/linux/performance-issue.md#oom). Missing permission/log coverage means not checked. Current low usage or absent logs cannot rule out past OOM. If Cloud Assistant is unavailable or the instance is unreachable, use the console-output fallback in that section to confirm OOM occurrence and time; it does not replace the limit/priority checks.
3. Distinguish host OOM from container limits: reuse logs/limits; if missing, ask for redacted affected-container/event evidence. Container OOM does not establish insufficient host capacity.
4. Windows: use [performance-slow](../guestos/windows/performance-slow.md) (memory/handles, page file, hardware-reserved memory, BCD memory limits) and relevant event logs, checking units/times. Beware SMBIOS artifacts in hardware-reserved memory; platform specifications are authoritative for instance memory.
5. State OS/container OOM only with explicit records. High utilization without logs means memory pressure pending verification.
6. **Memory-driven read-IO pattern (inferred, cross-domain)**: when ① incident-window memory pressure (M3 high with low available memory, or guest `MemAvailable` evidence), ③ read-dominant IO saturation on the target disk (D2 `IOPSRead`/`BPSRead` pinned at the type/size/PL or instance ceiling with `LatencyRead` rising; D3 throttling events support it), and ④ memory pressure precedes the IO saturation all hold, infer memory pressure → page reclaim/refault → read-IO saturation. On instances with specification memory ≤ 8 GB (L1 `Memory` ≤ 8192 MB) this pattern is a high-probability root cause; state it as an inferred conclusion and note that direct paging evidence (swap si/so or refault counters) was not collected. The main file adds `disk-storage` for D2/D3; do not assert the chain if any of ①③④ is missing or unverified. Verify by remediation response: read IOPS/latency falling as memory pressure is relieved supports the inference.

### C: Sluggishness / Slow Response

1. Interpret existing CPU, memory, disk, and network metrics together and correlate with slow-response times. An arbitrary exceeded threshold is not automatically the root cause.
2. Linux: fill missing current samples under [CPU and Load](../guestos/linux/performance-issue.md#cpu-and-load) and [Memory and Paging](../guestos/linux/performance-issue.md#memory-and-paging), looking for CPU queues, memory pressure, or waits. Do not repeat evidence or install missing tools. Windows: add hyper-threading, power-plan, and third-party file-system filter checks under [performance-slow](../guestos/windows/performance-slow.md).
3. CPU → A; memory → B. The main file adds `disk-storage` for explicit IO symptoms or `network-connectivity` for path/service symptoms, reusing shared collection.
4. Add R1 if needed, quoting its own explanations/recommendations only without broadening coverage.
5. If resources show no anomalies but business remains slow, ask the user to inspect application logs, dependencies, databases, and blocked threads. "No resource anomaly observed" is not "business normal". Close under `common.md` if no new evidence emerges.

## Conditional Security Clue Checks

For user-provided intrusion/mining alerts or suspicious processes/communications in samples, query instance-associated alerts under [Security Center](../security-checks.md#security-center). High CPU or an unfamiliar process name alone does not prove mining; match alerts to asset/time and correlate performance evidence. Preserve gaps for inactive service/offline agent/no data. Do not automatically kill, isolate, or delete; deep malware collection belongs to security personnel. Ordinary high CPU does not justify account-wide alert scans.

## Root Causes and Remediation

| Evidence | Conclusion / Remediation Direction | Risk | Source |
|------|-----------------|------|------|
| Incident-window high CPU with process samples matching workload | Identify process and adjust tasks/concurrency; user verifies whether process is abnormal | 🟡; termination 🔴 | `repair.md` 2.1 |
| Memory pressure or matching host/container OOM evidence | Correct leaks, limits, or concurrency; assess capacity if needed | 🟡; termination 🔴 | `repair.md` 2.2 |
| ①③④ memory-driven read-IO pattern (step B6), especially ≤ 8 GB specifications | Relieve memory pressure first (user-executed only; agent provides commands and read-only verification); read IO is expected to fall as pressure is relieved; swap recommendable under the 2.2 exception (confirmed B6 pattern + ≤ 8 GB + no swap; no OOM required) | 🟡 | `repair.md` 2.2 |
| Burstable credits match specification-throttling evidence | Adjust load or assess specifications, mode, and costs | 🟡 | `repair.md` 2.1 |
| Supporting IO / network evidence | Main file orchestrates the relevant domain; do not assert causality prematurely | Per corresponding plan | Relevant domain document |

## Verification

After user remediation, obtain fresh short-window metrics or guest samples and combine with original-business retesting. Lower CPU/memory, `Running`, or `Ok` is insufficient proof of recovery. Separately report historical evidence, current samples, unchecked items, and user confirmation.

## Coverage Gaps

- Missing/unavailable monitoring agents and guest tools; failed Cloud Assistant collection.
- Unavailable process history, container limits, application call chains, database slow queries.
- Duration beyond a single sample; exact throttling cause when specifications/credit mode remain unverified.
