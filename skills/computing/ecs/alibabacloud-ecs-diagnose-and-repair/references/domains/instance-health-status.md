---
domain_id: instance-health-status
domain_name: Instance Health Status
sub_scenarios: [Current health status, Historical-query capability limits, Impaired cause pending verification, Non-Impaired status explanation]
version: 1.0.1
---

# Instance Health Status — Domain Investigation Guide

**Responsibility boundary:** Query and explain health only; never change the instance. `SKILL.md` clarifies lifecycle/health ambiguity and orchestrates compound issues. System events provide related-event evidence only; they neither replace health records nor prove the impairment cause.

## Available Information and Capability Boundaries

Follow `collect-checklists.md` §6: L1 identification, required S4 `describe-instances-full-status`, optional S3 system events.

| Source | Valid Information |
|------|----------|
| L1 | Instance, region, lifecycle status, OS, specifications |
| S4 | Matching instance's `HealthStatus.Name` in `InstanceFullStatusSet.InstanceFullStatusType[]` (and verbatim API explanation, if any), current `Status`, system events |
| S3 | Related system-event types, cycle states, IDs, times; not health history |
| Existing session records | Each actually obtained health snapshot and query time; do not repeatedly query to manufacture recovery evidence |

**No external historical health-status query API exists.** Do not fabricate historical curves, status start/end times, or cause fields. S4 query time must be labeled "query time", not "anomaly start time". User-supplied historical snapshots may be cited as user evidence, never as API history.

- Current `Ok` does not prove no prior impairment or recovery.
- Only if **this session actually observed `Impaired`, then observed `Ok` in a fresh snapshot after a user-requested recheck or remediation**, say "This session observed health change from Impaired to Ok". This still does not prove business recovery or justify guessing alert/cache causes.
- For missing data, failed calls, or no matching instance, state "A valid current health status is temporarily unavailable"; do not guess using another field.
- Quote unknown values verbatim rather than classifying them as normal; lifecycle `Status` cannot replace health.

## Symptom Routing

| User Intent / Symptom | Branch |
|------------------|------|
| Is the instance currently healthy? | A |
| Historical changes or when impairment began | B |
| Current `Impaired` or asking why it is impaired | C |
| Explain a non-`Impaired` status | D |

For explicit `Stopped`/locked/expired or lifecycle `Starting`, the main file adds the status domain; for blue screen/complete unreachability/unexpected reboot, add the crash domain. Clarify vague "abnormal status/stuck starting" first; do not speculatively retrieve screenshots or reports.

## Investigation Steps

### A: Current Health Status

1. Reuse S4, match by instance ID, and state query time.
2. `Impaired` → C; other known values → D; no valid record → data-unavailable template.
3. If the user reports impairment but the current value is not impaired, say only "The current query did not reproduce the reported anomaly". State historical-evidence limits; do not infer recovery.

### B: Historical-Query Capability Limits

1. Explain that only current snapshots can be queried; health-change history for a user-specified interval is not directly available.
2. For a particular incident, reuse relevant S3 events or user-provided alerts/historical screenshots, labeling each source and time. Do not name an event table "health status history".
3. State that historical impairment start/end, duration, and cause cannot be determined when unavailable. A normal current query does not rule out historical impairment.

### C: Impaired Cause

1. Report `Impaired` verbatim. If S4 provides only status, use: **"The current health status is Impaired. This query did not provide a specific impairment cause. Check business impact and contact Alibaba Cloud technical support if the anomaly persists."**
2. Quote any human-readable API explanation word for word. Status enums and event IDs are not specific causes.
3. Report S3 related events separately from the health snapshot; do not combine them into proven causality or infer unpublished platform internals.
4. Recommend observation if business is unaffected. For persistent impairment or business impact, provide instance, region, query time, and event summary for contacting support; do not automatically start/stop/migrate.
5. If the user explicitly requests guest investigation, the instance is `Running`, and Cloud Assistant session consent exists, use relevant Windows topics under [guestos/windows/](../guestos/windows/_index.md) for read-only collection (no global baseline topic; select by symptom). List results as supplementary evidence; they neither replace health nor establish the impairment cause. On Linux, use the relevant domain subdocuments.

### D: Non-Impaired Status Explanation

| Health Value | Meaning | Explanation |
|--------|------|------|
| `Ok` | Healthy | Current health check is normal; describes query-time state only, not recovery from a prior anomaly or business recovery. |
| `Initializing` | Initializing | Health checks are initializing; this alone does not establish lifecycle stuck in Starting or OS failure. |
| `InsufficientData` | Insufficient data | Current data is insufficient to determine health; interpret with lifecycle status, not as standalone proof of shutdown. |
| `NotApplicable` | Not applicable | The current health check is not applicable; this means neither normal nor abnormal business operation. |

## Root Causes and Recommendations

This domain cannot identify a root cause from status alone. For `Impaired`, state that the cause needs verification and provide support guidance; explain other values under D and report missing data honestly. See `repair.md` 6.1 / 6.2; do not provide start/stop remediation to "improve" health values.

## Verification and Output

For query-only requests, finish with the existing snapshot; do not repeat calls for verification. For explicit rechecks or after user changes, obtain a fresh snapshot and record query time. Describe transitions under the session-evidence rules above; the user separately verifies business recovery.

Include at least: instance / region, query time, current health, verbatim API explanation (if any), related events (separately), historical capability limits, and business-verification status. For unavailable data, write:

> No valid current health-status data was obtained: <actual error or no-record explanation>. Available evidence cannot determine current health status.

## Coverage Gaps

Health-change history, exact impairment start/end, causes not returned by the API, business status, and current values from failed queries. System events cannot fill these missing health-evidence gaps.
