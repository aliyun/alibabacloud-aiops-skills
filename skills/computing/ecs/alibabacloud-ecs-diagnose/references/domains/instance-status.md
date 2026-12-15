---
domain_id: instance-status
domain_name: Instance Lifecycle Status Anomalies
sub_scenarios: [Unexpected stop, Locked, Expired, System-event impact, Start/stop failure, Windows shutdown/boot anomalies, Windows initialization not taking effect]
version: 1.1.0
---

# Instance Lifecycle Status Anomalies — Domain Investigation Guide

**Responsibility boundary:** `SKILL.md` manages questions, workflow, and compound issues; this file interprets lifecycle facts and causes only. Health `Initializing` is not lifecycle `Starting`; for vague "abnormal status/stuck starting" input, clarify the field before calling APIs.

## Available Information

Follow `collect-checklists.md` §4: L1 and S3 are required; A1 is optional.

| Command | Relevant Fields |
|------|----------|
| L1 | `Status`, `OperationLocks.LockReason`, `InstanceChargeType`, `ExpiredTime`, `StartTime`, `CreationTime` |
| S3 | Event ID, type, cycle state, `NotBefore`, execution and completion times |
| A1 | Operation name, actual resource, time, actor, `ErrorCode`, pagination marker |
| User-provided | Intended operation, full error/RequestId, incident time, manual/automated operation context |

`StartTime` is the current boot time, not creation time, and alone cannot establish the reboot cause. `StartTime=CreationTime` does not rule out guest OS reboots; uninterrupted hourly monitoring does not exclude brief reboots. Both are supplementary only, not grounds for a "no reboot" conclusion. `Stopped` is not equivalent to a crash or overdue payment. Successful empty event queries establish only "no related events in the queried results"; incomplete pagination cannot establish no events. Do not invent S3 time parameters; filter by returned event timestamps and complete pagination.

## Symptom Routing

| Symptom | Branch |
|------|------|
| Unexpected stop, instance `Stopped` | A |
| Nonempty `OperationLocks`, console lock | B |
| Prepaid instance expired | C |
| System-event notice, possible reboot/migration/maintenance impact | D |
| Start/stop/reboot error or prolonged intermediate state | E |
| Windows shutdown stuck/timed out, slow boot, Pending Reboot | F |
| Windows password reset/disk expansion/user-data/hostname initialization not taking effect | G |

For explicit OS crash, blue screen, complete unreachability, or unexpected reboot, the main file adds `instance-down`. Already `Running` but unreachable service is not automatically a start/stop failure.

## Investigation Steps

### A: Unexpected Stop

1. Reuse L1: locks → B; prepaid expiration → C. Other `Stopped` values establish only that the instance is not running.
2. Match S3 target and times; relevant events → D. Event presence alone does not establish the stop cause.
3. With A1, verify successful `StopInstance`/`StopInstances` operations on this instance during the incident. Failed records do not mean an operation took effect. Correlate with status to identify manual/automated stopping without inferring actor motives.
4. If cloud-side cause is unknown, correlate available or user-returned Linux historical shutdown logs with instance, incident time, and timezone. Shutdown sequences alone do not identify the requester; without explicit request evidence, retain "stop cause not identified". This domain does not proactively collect guest logs; do not dispatch commands while `Stopped` or start for evidence. When starting is explicitly needed and conditions allow, provide `repair.md` 4.1 commands; never start/stop unilaterally.

### B: Locked

1. Explain the returned `LockReason` verbatim, distinguishing financial/security/recycling reasons. Quote unknown values without inventing causes.
2. Recommend account handling only with explicit financial-lock evidence. For security locks or official blocking/control shutdown notices, verify target, reason, and incident time under [Platform Security Controls](../security-checks.md#platform-security-controls); unknown values do not imply violations. Without a unified blocking API, retain notice/console evidence and pending verification. Empty security alerts do not rule out controls; do not reboot or override security groups to bypass restrictions.
3. Missing fields or query failures do not establish no locks; one error does not establish overdue payment.

### C: Expired

1. Compare `ExpiredTime` with current time only for `InstanceChargeType=PrePaid`, checking timezone. Do not apply renewal advice to pay-as-you-go instances.
2. Expired does not mean released. Empty instance identification terminates under the empty-result protocol; do not assume resources are recoverable.
3. Provide renewal/account-handling steps; afterward recheck expiration, locks, and status. Extended expiration alone does not prove business recovery.

### D: System-Event Impact

1. Read all seven S3 cycle states; distinguish scheduled, executing, canceled/failed, and completed. Scheduled events are not already-executed events.
2. State a root cause only when the target matches, times overlap, and evidence supports it. Nearby times alone mean "related event/possible cause". Event completion does not establish business recovery.
3. If the user asks about abnormal reboots but successful, complete results contain no reboot-related events, use the English no-reboot-record template in SKILL.md. Reason only from actual S3 time coverage, cycle states, and completed pagination, explicitly stating that no reboot-related events within the queried scope does not mean the instance has never rebooted. Do not base a no-reboot conclusion on L1 StartTime / CreationTime or monitoring continuity. Never use the no-record conclusion after query failure, permission denial, or incomplete pagination.
4. Add R1 self-service diagnosis if needed. If the report cannot be retrieved successfully, state the evidence gap rather than guessing platform causes.

### E: Start/Stop Failure / Intermediate State

1. Verify the actual operation, resource, time, original error code, and RequestId; reuse status/events. `Starting`/`Stopping` are platform lifecycle intermediate states, not proof of an underlying operation-path failure or Linux boot hang. If existing screens/logs indicate a system anomaly, the main file routes to the applicable domain; do not expand guest collection here.
2. Classify operation failures under CLI conventions as parameters, endpoint, permissions, or state restrictions; do not repeatedly try commands.
3. Failed A1 records show that operation failed. R1 may supplement with verbatim report explanations. No dedicated external historical start/stop-path diagnostic API exists; do not fabricate results.
4. For persistent intermediate states or unexplained errors, summarize status, system events, operation errors, and RequestId and recommend support. Never automatically repeat start/stop/reboot to "verify".

### F: Windows Shutdown / Boot Anomalies

1. Guest collection for stuck/timed-out Windows shutdown, Pending Reboot, or boot duration is outside coverage. Analyze only cloud evidence (system events, audit, monitoring), mark guest items not checked, and recommend support.
2. For repeated unexpected reboots with guest crash clues, the main file adds `instance-down` ([system-crash](../guestos/windows/system-crash.md)).

### G: Windows Initialization Not Taking Effect

1. 🔍 For ineffective console password resets, disk expansion, or user-data operations, use [cloud-vminit](../guestos/windows/cloud-vminit.md) (vminit service state, initialization logs, user-data endpoint). Metadata reachability/hostname-consistency investigations are outside coverage; record gaps.
2. Unavailable disk/network after KVM migration and VirtIO driver anomalies are outside coverage; recommend support. Disk visibility can still be investigated through storage-disk in the storage domain.
3. Attribute configuration reversion after system-disk replacement or unexecuted user-data using vminit log evidence. Platform operation success follows A1/console records; report both evidence sources separately.

## Root Causes and Remediation

| Evidence / Root Cause | Handling Direction | Source |
|-------------|----------|------|
| Not running, with start prerequisites confirmed | Provide start command and risks; missing records do not identify stop cause | `repair.md` 4.1 |
| Explicit security-lock/control evidence | Remediate/review official notices and contact support; no automatic unblocking | `repair.md` Security Incident Handling Paths |
| Explicit financial lock / prepaid expiration | Top up/renew or contact support, then verify status | `repair.md` 4.1 |
| Successful manual/automated stop matches the interval | Verify task configuration and user intent | `repair.md` 4.1 |
| Supporting system-event evidence | Quote verbatim; contact support for ongoing impact | `repair.md` 5.2 |
| Explicit need for a normal reboot | Provide maintenance-window reboot plan; an anomaly alone is not sufficient grounds | `repair.md` 4.2 |

## Verification

After user remediation, query fresh L1/S2. `Running`, removed locks, and changed expiration establish only control-plane facts. Have the user verify login and original business operation. For status-only queries, finish with existing results instead of querying again.

## Coverage Gaps

Historical start/stop paths, unpaginated audit records, unavailable guest shutdown logs, unknown automation tasks, and records outside the incident window are not checked evidence. No records and no fault are not synonymous.
