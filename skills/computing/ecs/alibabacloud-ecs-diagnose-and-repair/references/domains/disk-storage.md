---
domain_id: disk-storage
domain_name: Disk and Storage Issues
sub_scenarios: [Insufficient space, inode exhaustion, Slow IO / high iowait, Windows disk and partition anomalies]
version: 1.1.0
---

# Disk and Storage Issues — Domain Investigation Guide

**Responsibility boundary:** `SKILL.md` orchestrates parameter collection and compound issues; remediation is in `repair.md`. Guest OS collection follows [Cloud Assistant Agent](../cloud-assistant.md); check L1 `OSType` first. For Linux, execute only the linked sections below; for Windows, follow the relevant topic checklist in [guestos/windows/](../guestos/windows/_index.md) and return results to this branch. Insufficient space and IO performance are different issues; do not run every branch unconditionally.

## Available Information

For the first round, use the space / IO checklists in `collect-checklists.md` §3.

| Command | Relevant Information |
|------|----------|
| L1 | Status, OS, specifications |
| M4 (required for space issues) | `diskusage_utilization`; distinguish `device` and time; empty data = UNKNOWN |
| G1 (required for space issues) | Decoded `df -hT`, `df -i`, one-level `du` ranking of the affected directory (one collection); for Windows collect disks/partitions/volumes under [storage-disk](../guestos/windows/storage-disk.md) |
| D1 | `DiskId`, `Type`, `Category`, `PerformanceLevel`, `Size`, `Status`, `Device`, `InstanceId`; complete pagination using `TotalCount` |
| D2 | Target-disk IOPS, BPS, latency; verify incident window, units, and missing points |
| D3 (required for IO issues) | EBS performance report status, events, severity, and recommendations |
| M1 | Instance-level BPS/IOPS to assess instance specification bottlenecks; not target-disk metrics |
| User-provided | Actual affected path/disk, error, time, file system, and application write scenario |

`Size` is configured capacity, not used space. `Device` may differ from the guest device name; verify with `lsblk`/`findmnt` and mount mappings. A cloud disk list does not establish which file system is full.

## Symptom Routing

| Symptom | Branch |
|------|------|
| No space left on device, disk full, writes fail | A; also check inodes |
| Free bytes remain but files cannot be created; inodes full | B |
| Slow IO, high iowait, IOPS/throughput/latency issues | C |
| Windows disk invisible/offline, missing partition, inaccessible volume, file system corruption | D |

## Investigation Steps

### A: Insufficient Space

1. Both M4 and G1 are required. Preserve unknown status if M4 has no data; do not omit G1. If Cloud Assistant is unavailable, provide the same commands to the user, mark "guest OS collection incomplete", and do not claim required evaluation checks passed.
2. On Linux, check the original error path under [Space and Mounts](../guestos/linux/disk-storage.md#space-and-mounts), reusing G1 and filling only path/mapping gaps. On Windows, use [storage-disk](../guestos/windows/storage-disk.md) (volume space usage and file system health) and compare volume capacity with Cluster Size limits for expansion failures. Utilization ≥80% merits a reminder and ≥90% attention; write failures still require available-byte and file-size correlation.
3. Exhausted bytes → root cause 1; exhausted inodes → B. If both remain available, check quota, container writable layers, tmpfs, read-only mounts, and permissions; do not force a disk-full diagnosis. For Linux read-only/I/O errors, check [File System Logs](../guestos/linux/disk-storage.md#file-system-logs); confirmed corruption or abnormal read-only remount → root cause 4.
4. Read G1 `du` results first. For detailed large-directory checks or df/du differences on Linux, supplement bounded evidence under [Directory Usage](../guestos/linux/disk-storage.md#directory-usage). Mark timeout/truncation "incomplete"; no whole-disk scans, automatic deletion, or process termination.
5. If expansion is needed, verify disk-to-partition/file-system mapping; changing cloud disk size alone does not complete guest expansion.

### B: inode Exhaustion

1. Reuse Linux G1 inode results; if affected-path evidence is missing, add only inode/mount checks under [Space and Mounts](../guestos/linux/disk-storage.md#space-and-mounts). Confirm exhaustion corresponds to file-creation failure; free bytes do not establish normal operation. Do not apply Linux inode checks to Windows.
2. Ask the user to identify the application directory generating small files. Do not enumerate all files recursively without bounds or recommend wildcard bulk deletion.
3. Define retention only for files the user confirms can be cleaned. Capacity expansion may not resolve inode problems in an existing file system. Explicit evidence → root cause 2.

### C: Slow IO / High iowait

1. For DiskId-only input, follow the SKILL.md disk exception: validate by disk ID. Skip instance checks for an explicitly disk-only request; otherwise identify the associated instance from returned InstanceId. Terminate immediately if the disk does not exist. Never guess instance/disk IDs.
2. Identify the target disk: use the supplied ID, or list in-use disks from D1 for user selection. Select the first `In_use` disk only with explicit authorization. Execute D3 (creation + report polling) under `ebs-disk-performance-diagnose-design.md`; it must not be omitted.
3. After successful D3 completion, interpret under `ebs-diagnosis-events.md`. Incomplete/failed/permission-denied reports cannot establish "no performance issues". Record disk evidence with the supported findings in Diagnostic Details and put supported actions in Remediation Recommendations; do not add a report heading.
4. For historical evidence, use D2 target-disk IOPS/BPS/latency. Missing points are not 0; peaks/averages do not establish duration. Explicitly pass the user-confirmed EBS window: if no time is supplied, ask before creation (the last hour may be suggested). Do not rely on server defaults; see CLI conventions for format.
5. Compare target-disk metrics against its type, size, performance level, and instance specification limits. High IOPS or iowait alone does not prove a bottleneck or disk damage. For Linux guest evidence, check target devices/processes under [IO Sampling](../guestos/linux/disk-storage.md#io-sampling). This does not replace D3; no stress testing or tool installation. **Read-dominant saturation check**: when `IOPSRead`/`BPSRead` are pinned at the ceiling with `LatencyRead` rising while writes stay low, check incident-window memory pressure (M3; guest `MemAvailable` if collected) before attributing the load to business IO. Memory pressure preceding the read saturation matches the memory-driven read-IO pattern in `domains/performance-issue.md` step B6 (high probability on ≤ 8 GB specifications); the main file adds `performance-issue` and remediation follows `repair.md` 2.2, not IO-pattern tuning alone.
6. For Linux file system anomalies, use [File System Logs](../guestos/linux/disk-storage.md#file-system-logs). Console output or incident-window logs explicitly supporting target file system corruption/abnormal read-only remount → root cause 4. Errors on another device cannot be attributed to the target disk.
7. Close under `common.md` if evidence is insufficient. If EBS CLI is unavailable, follow the design document's SDK fallback; read-only semantics, region, UA, polling, and report requirements remain unchanged.

### D: Windows Disk / Partition Anomalies

1. 🔍 Under [storage-disk](../guestos/windows/storage-disk.md), check online/offline state, SAN policy, dynamic/foreign disks, partition-table type (2TB limit), partition mounts, and volume state. Reuse D1 to compare platform capacity with guest visibility.
2. Storage controllers/disk driver stacks/registry filter-driver remnants and VirtIO driver-package investigations are outside coverage. For invisible disks, record storage-event clues (VirtIO errors, device-removal failure) as evidence gaps and recommend a support ticket.
3. File system corruption evidence (events 55/98, read-only chkdsk scan results) → root cause 4. Recommend snapshot backup first; never force online repair. Attribute offline/SAN-policy or partition-table anomalies to guest configuration (root cause 4 direction) only with evidence, or preserve the platform-side gap.

## Root Causes and Remediation

| Root Cause | Required Evidence | Remediation Direction | Source |
|------|----------|----------|------|
| 1 Insufficient byte space | Insufficient available space on the affected path matches write failure | Bounded cleanup or disk/file-system expansion assessment; deletion is irreversible | `repair.md` 3.1 |
| 2 inode exhaustion | Inodes exhausted on the corresponding file system | Clean confirmed disposable small files; correct generation/retention policies | `repair.md` 3.2 |
| 3 IO bottleneck | Target report/metrics match disk or instance limits and incident time | Adjust IO patterns/concurrency; assess performance-tier/specification costs | `repair.md` 3.3 |
| 4 File system anomaly | Target-device logs/screen explicitly support corruption or abnormal read-only remount | Recommend snapshot backup, then an appropriate rescue environment; never force online repair | `repair.md` 3.3 |

Provide commands only by default; delegated execution follows the SKILL.md write protocol. Data deletion, formatting, and file system repair are not authorized by read-only Cloud Assistant consent.

## Verification

After remediation, obtain fresh `df`/inode samples or relevant IO metrics and have the user retry application writes on the original path. Increased disk `Size`, lower latency, or instance `Running` alone does not prove a writable file system or business recovery.

## Coverage Gaps

- Declined/unavailable Cloud Assistant, no CMS agent data, reports unavailable through SDK/CLI.
- Unverified volume mappings, quotas, container layers, application IO patterns, and file system/process history.
- Incomplete disk pagination, monitoring outside the incident window, and performance of other disks cannot be reported as ruled out.
