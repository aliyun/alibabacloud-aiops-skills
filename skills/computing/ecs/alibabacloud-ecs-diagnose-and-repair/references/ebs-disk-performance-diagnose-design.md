# Alibaba Cloud ECS Disk Performance / IO Bottleneck Diagnostic Guide

## Overview

Sections: Prerequisites → Parameter Confirmation → Steps 1–5 → Python SDK Fallback → Error Handling → Cleanup. Workflow and authorization follow `SKILL.md`; all CLI parameters follow `cli-conventions.md`.

This guide provides the specialized diagnostic design for the **Disk Performance /
IO Bottleneck** scenario of the ECS Instance Diagnostics Skill. It leverages the EBS
(Elastic Block Storage) diagnosis service (CloudLens for EBS) to automatically detect
IO latency, IOPS/throughput limits, instance-disk spec mismatches, IO hang, slow IO,
and cost-optimization opportunities on cloud disks, and outputs actionable
recommendations into the unified ECS diagnostic report.

**EBS API basics** (invoked through the `aliyun` CLI, `aliyun-cli-ebs` plugin):

| Item | Value |
| ------ | ------- |
| popCode | `ebs` |
| API Version | `2021-07-30` |
| Endpoint | `ebs.{region}.aliyuncs.com` |
| APIs used | `DescribeLensMonitorDisks` / `CreateDiagnoseReport` / `DescribeDiagnoseReport` |
| CLI commands | `aliyun ebs describe-lens-monitor-disks` / `aliyun ebs create-diagnose-report` / `aliyun ebs describe-diagnose-report` |

> **[MUST] Use the `aliyun` CLI as the primary path.** All three EBS diagnosis APIs are
> exposed by the `aliyun-cli-ebs` plugin, which `SKILL.md`'s pre-checks install
> automatically (`aliyun configure set --auto-plugin-install true` + `aliyun plugin update`).
> The CLI reuses the already-validated CLI credentials and the unified `--user-agent`,
> so it must be preferred over the Python SDK. The Python SDK path
> (§ *Python SDK Fallback*) is only for environments where the plugin cannot be installed.

---

## Prerequisites & Graceful Degradation

**Pre-check command:**

```bash
# EBS plugin available? (installed by SKILL.md pre-checks)
aliyun ebs create-diagnose-report --help
```

If the command prints its parameter list, the CLI path is ready — proceed to Step 1.

> **Fallback order is subordinate to error-handling gates.** CLI → SDK below applies only to environmental obstacles such as inability to install the plugin, never to bypass permission denial or resend failed creation. D3 permission denial stops subsequent diagnosis. For creation `InternalError`, timeout, or unknown outcome, follow Error Handling: preserve the error, use authorized IO metrics to narrow findings, and ask the user; do not create again in this turn.
>
> **[MUST] Degradation order** — never abandon the scenario at the first obstacle:
>
> 1. **CLI (primary).** If the plugin is missing, run
>    `aliyun configure set --auto-plugin-install true` and `aliyun plugin update`, then retry.
> 2. **Python SDK (fallback).** Only if the plugin still cannot be installed:
>    `pip install -r scripts/requirements.txt`, then use `scripts/diagnose_ebs_disk.py`
>    (see § *Python SDK Fallback*).
> 3. **Available-evidence fallback.** If neither CLI nor SDK is available, use target-disk D2 / instance M1 IO metrics. Guest OS collection follows Cloud Assistant consent and the allowlist. Add `diskusage_utilization` / `df` only for space-related symptoms; space metrics cannot replace an IO performance report. Explicitly mark EBS diagnosis incomplete; do not claim the required D3 check passed.
>
> When the EBS CLI plugin is available, Steps 1–3 below MUST be attempted through the
> CLI before considering CMS fallback. When the plugin cannot be installed, proceed
> directly through the SDK and then CMS fallback order above. Reporting "diagnosis not
> executed" without attempting the highest available diagnosis path is not acceptable.

Credentials follow the same security rules as `SKILL.md` (never read/echo AK/SK;
only `aliyun configure list` to check status). The CLI path uses the CLI profile
directly. The Python SDK fallback auto-discovers credentials from:

1. Environment variables: `ALIBABA_CLOUD_ACCESS_KEY_***` / `ALIBABA_CLOUD_ACCESS_KEY_***`
2. Credentials file: `~/.alibabacloud/credentials`
3. ECS RAM role (when running on Alibaba Cloud ECS)

> **Note:** the SDK does **not** read the `aliyun` CLI profile (`~/.aliyun/config.json`).
> In sessions where credentials only exist in the CLI profile, the SDK path will fail to
> authenticate — another reason the CLI is the primary path.

**[MUST] CLI User-Agent** — use this template for every `aliyun` cloud API call.
Replace both placeholders using the session ID and skill version as described
under "Observability" in `SKILL.md`. Omit the flag on local commands.

```
--user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

The bundled Python SDK fallback reads the same version automatically and retains
its own User-Agent format via `Config(user_agent=...)`.

**[MUST] SDK session ID** — pass the same diagnostic session ID defined in `SKILL.md`
to all invocations of `scripts/diagnose_ebs_disk.py` via `--session-id` or
`SKILL_SESSION_ID`; the script does not generate an ID.

---

## Parameter Confirmation

> Instance/disk IDs and regions must come from the user or verified API results. Do not reconfirm supplied parameters. If no time is given, ask for the diagnostic interval before creating a report (suggest the last hour if appropriate; use it if the user accepts the default). Do not create before the answer; explicitly pass the window on creation. Without a disk ID, follow Step 1; never select the first disk without authorization.

| Parameter Name | Required/Optional | Description | Default Value |
| ---------------- | ------------------- | ------------- | --------------- |
| `RegionId` | Required | The region where the disk is located | User must specify |
| `DiskId` | Required | The ID of the disk to diagnose | User must specify or select from list |
| `StartTime` | Required by this skill | ISO8601 UTC, seconds 00 | Start of the user-confirmed interval; ask if absent and use the last hour only after acceptance |
| `EndTime` | Required by this skill | ISO8601 UTC, seconds 00 | No later than the current minute |

**Time range constraints:**

- Do not rely on the server's default window; explicitly pass the user-confirmed interval
- This skill limits each window to 3 days; agree on segments for longer intervals, never silently shorten them
- This skill does not query data older than 30 days. Current API documentation does not specify the server default window or all range limits; old examples are not verified constraints
- Time format: ISO 8601 UTC (e.g., `2026-08-20T00:00:00Z`)

---

## Step 1: Identify Target Disk

For a user-supplied DiskId, first validate under `cli-commands.md` §5. Reuse checks already completed in this session rather than relisting. If absent, immediately terminate under the empty-result protocol. An explicitly disk-only request does not require locating a released instance.

With an identified instance, reuse complete D1 pagination and display only its disks. If Lens is needed as supplementary evidence, scope the request with `EcsInstanceId` and complete pagination (current DiskInfos has no InstanceId; reuse D1 mapping). Never display disks of unrelated instances. Region-wide candidates are allowed only if the user explicitly scopes the request to disks, no valid instance exists, and the user consents to region-wide selection.

```bash
# CloudLens-monitored disks (preferred — same data source as the diagnosis service)
aliyun ebs describe-lens-monitor-disks \
  --region <region> --biz-region-id <region> \
  --ecs-instance-id <instance-id> --max-results 100 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# Fallback listing (also used to verify a user-supplied DiskId exists)
aliyun ecs describe-disks \
  --region <region> --biz-region-id <region> \
  --disk-ids '["d-xxx"]' \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

Current Lens responses contain `DiskInfos[]`, `NextToken`, and `TotalCount`. Continue with `--next-token <token>` when present; repeated tokens or missing list fields mean incomplete queries. Omit the instance filter only with explicit region-wide selection consent. Legacy `Data[]` is supported only for compatibility.

A successful empty list does not prove CloudLens is not activated. Reuse or validate the authorized target with ECS describe-disks; if visible there but absent from Lens, report creation for that disk may still be attempted. Pause and request permissions on denial; do not bypass through another API.

**Display format:** present the candidate disks in a Markdown table and ask the user
to select one:

| DiskId | Size (GB) | Type | Category | Status | Instance |
|--------|-----------|------|----------|--------|----------|
| d-xxx1 | 100 | cloud_essd | PL1 | In_use | i-xxx1 |
| d-xxx2 | 500 | cloud_ssd | - | In_use | i-xxx1 |

The bundled Python fallback script supports listing too:

```bash
python3 scripts/diagnose_ebs_disk.py --region <region> --list-disks \
  --instance-id <instance-id> --session-id <session-id>
```

## Step 2: Initiate Diagnosis

After obtaining the verified DiskId, region, and window, call `CreateDiagnoseReport`:

```bash
aliyun ebs create-diagnose-report \
  --region <region> --biz-region-id <region> \
  --diagnose-type Performance \
  --resource-type Disk \
  --resource-id <disk-id> --start-time <start> --end-time <end> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

| Parameter | CLI flag | Value |
| ----------- | ---------- | ------- |
| `RegionId` | `--biz-region-id` | Confirmed region |
| `DiagnoseType` | `--diagnose-type` | `Performance` |
| `ResourceType` | `--resource-type` | `Disk` (note the capital 'D') |
| `ResourceId` | `--resource-id` | Confirmed DiskId |
| `StartTime` / `EndTime` | `--start-time` / `--end-time` | Time window explicitly supplied by this skill |

A successful call returns a `ReportId` used for polling in Step 3.

For creation service errors such as `InternalError`, timeouts, or unknown outcomes, go directly to the creation branch in Error Handling. Do not resend or switch to SDK to recreate; query only with a reliable ReportId.

## Step 3: Poll Diagnosis Status

Poll `DescribeDiagnoseReport` **every 1 second**, with a client-side timeout of
**5 minutes** (300 seconds):

```bash
aliyun ebs describe-diagnose-report --region <region> --biz-region-id <region> \
  --diagnose-type Performance --report-ids <report-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

Match `Reports` by the actual ReportId, never take the first entry blindly. For empty lists, missing or unknown status, continue bounded waiting without treating it as success; handle permission failure immediately under CLI conventions. Total client waiting is 300 seconds; analyze only `Success`. Polling is an exception to the no-identical-repeat rule, not permission to recreate reports.

> `--report-ids` is a **list** flag: space-separated values, not a JSON array.

**Status values:**

| Status | Meaning | Action |
| -------- | --------- | -------- |
| `Running` | Diagnosis in progress | Continue polling |
| `Success` | Diagnosis completed | Proceed to Step 4 |
| `Fail` | Diagnosis failed | Inform user and terminate this scenario |
| `TimeOut` | Service-side timeout | Inform the user that the report is incomplete; suggest diagnosing later if appropriate, but do not automatically shorten the window or create a new report |

## Step 4: Analyze Diagnosis Results

Once status is `Success`, parse the report's `Severity` and `Events` fields.

**Severity levels:**

| Severity | Meaning | User Action |
| ---------- | --------- | ------------- |
| **Normal** (only when actually returned) | No issues found within report coverage | Does not establish business recovery; never substitute Normal for missing severity |
| **Info** | Related information, may be associated with anomalies | Highlight for user attention (cost, alignment, etc.) |
| **Warn** | Warning, may cause performance issues | Provide optimization recommendations |
| **Critical** | Critical issue affecting performance | Strongly recommend immediate action |

**Common diagnosis events (quick reference):**

| EventName | Severity | Recommendation |
| ----------- | ---------- | ---------------- |
| InstanceIOPSExceedInstanceMaxLimit / InstanceBPSExceedInstanceMaxLimit | Warn | Monitor business impact; upgrade instance if needed |
| DiskIOPSExceedInstanceMaxLimit / DiskBPSExceedInstanceMaxLimit | Warn | Monitor business impact |
| DiskIOPSExceedDiskMaxLimit / DiskBPSExceedDiskMaxLimit | Warn | Reduce IO frequency or upgrade disk type / expand capacity |
| DiskSpecNotMatchedWithInstance | Warn | Upgrade instance spec based on business needs |
| DiskIOHang | Warn/Critical | Check performance metrics and OS-level IO issues |
| SlowIO | Warn | Monitor business impact and investigate IO bottlenecks |
| CostOptimization / DiskIONo4kAligned / BurstIO / BurstIOFeeSealing | Info | Cost / alignment / burst-fee review |
| NoSnapshot | Warn | Create snapshots to protect data |

Quote only actual EventName, Severity, Description, RecommendAction, and `RecommendParams`. Event StartTime uses milliseconds; report CreationTime/FinishedTime/DiagnoseStartTime/DiagnoseEndTime use seconds. Label units when formatting. Historical names in the table are not an exhaustive official enumeration; preserve unknown events verbatim without borrowing meanings from similar events.

## Step 5: Provide Recommendations (Report Integration)

Follow the Diagnostic Report section in SKILL.md. In Diagnostic Details, include the disk ID, queried window, ReportId, outcome, returned severity, and relevant events with their occurrence times and descriptions as evidence for the applicable findings. Use the report language for explanations and preserve actual identifiers and evidence verbatim. Put supported actions in Remediation Recommendations. Do not add a standalone disk heading.

Recommendation guidance by event category:

1. **IOPS/BPS limit issues**: consider upgrading instance or disk specifications
2. **Spec mismatch**: recommend matching instance and disk specs
3. **Cost optimization**: suggest adjusting ESSD AutoPL performance levels
4. **IO hang / slow IO**: check application-level IO patterns and OS configuration
   (can be combined with Deep Diagnostics via Cloud Assistant, e.g. `iostat`, `iotop`)
5. **Snapshot warnings**: suggest creating automatic snapshot policies

Include relevant Warn/Critical evidence and justified recommendations under the unified report structure. Normal means no issues found within this report's coverage, not proven business recovery.

---

## Python SDK Fallback

> Use this **only** when the `aliyun-cli-ebs` plugin cannot be installed. Prefer the
> bundled script `scripts/diagnose_ebs_disk.py` over ad-hoc code.

**[MUST] SDK pitfalls** (each of these has caused a real failure — do not "fix" the
template back to the broken forms):

| Pitfall | Wrong | Correct |
| --------- | ------- | --------- |
| `RuntimeOptions` location | `open_api_models.RuntimeOptions(...)` → `AttributeError` | `from alibabacloud_tea_util import models as util_models` → `util_models.RuntimeOptions()` |
| User-Agent injection | `RuntimeOptions(headers={'User-Agent': ...})` → `TypeError: unexpected keyword argument 'headers'` | `open_api_models.Config(..., user_agent=UA)` |
| Query value types | `{'MaxResults': 100}` (int) → `TypeError: quote() doesn't support 'encoding' for bytes` | every value a **string**: `{'MaxResults': '100'}` |
| List parameters | `{'ReportIds': [report_id]}` (Python list) | flattened index form: `{'ReportIds.1': report_id}` |

```bash
python3 -c "import alibabacloud_tea_openapi"
pip install -r scripts/requirements.txt              # install if missing
```

Prefer the bundled script; do not rewrite an ad-hoc SDK client. It supports dictionary, string, or byte response bodies, completes list pagination, and matches reports by ReportId. A missing or invalid session ID or skill version prevents requests. No events with unknown severity must not be reported as normal.

Equivalent script usage:

```bash
python3 scripts/diagnose_ebs_disk.py \
  --region <region> --disk-id <disk-id> --session-id <session-id> \
  --start-time <start> --end-time <end> --yes --raw-report
```

Use the final JSON object as tool evidence and render the unified localized report under SKILL.md. Do not send the script's English progress messages or optional terminal summary as the diagnosis report.

> `--yes` skips the script's interactive prompt. Parameters MUST already have been
> confirmed with the user; without `--yes` the script blocks waiting on stdin.

---

## Error Handling

For CLI calls, inspect the printed `Code` / `Message` / `RequestId`. For the Python
fallback, catch `TeaException` and inspect `e.code` / `e.message`:

```python
try:
    result = call(action, queries)
except TeaException as e:
    print(f'API Error: {e.code} - {e.message}')
```

### General Errors (Check Permissions and Parameters First; Not Every Service Error Is Retryable)

| Error | Handling |
|------|------|
| `403` / `Forbidden.RAM` / `Forbidden.Unauthorized` / `NoPermission` (including permission-error subcodes) | Pause under the permission flow below and the main-file gates; do not bypass through another API, region, identity, or SDK. Both D3 creation and retrieval are required IO checks; permission failure stops all subsequent calls in the entire diagnosis |
| `unknown flag` / `InvalidParameter` / `MissingParameter` | Only for explicit parameter-validation failures, read `--help` once under CLI parameter self-correction rules, correct, and retry once. This does not authorize automatic service-error retries; `InternalError`, timeouts, or unknown outcomes must not enter this branch |
| `NoSuchResource` (404) / `InvalidDiskId.NotFound` | Reuse validated results; validate using `cli-commands.md` §5 only if not already checked. Terminate on empty results under the CLI empty-result protocol; never substitute another disk |
| No Lens data / service not activated | An empty list alone does not prove non-activation; report activation status only from explicit errors. Ask the user to verify in the console; do not activate automatically. For non-permission failures, fall back to target-disk D2 / instance M1 IO metrics |

### CreateDiagnoseReport: Never Automatically Retry Failed Creation

Classifying diagnostic reports as automatically executable means no per-remediation consent is required; it **does not mean creation has no persistent state or is safe to repeat**. These rules apply to both CLI and SDK and override fallback order and required-check requirements.

| Creation result | Next action |
|------|------|
| `InternalError` / `ServiceUnavailable` / `Throttling.User` | Do not call `CreateDiagnoseReport` again in this turn or apply 1s / 2s / 4s backoff. Even without a returned ReportId, the server may have created a report |
| Network/client timeout, missing ReportId, or unknown creation outcome | Do not resend creation, switch to SDK, or rebuild with different parameters/windows. With a reliable ReportId, query only that report; without one, do not guess or enter polling |

Closure flow for creation service errors or unknown outcomes:
1. Retain the first error code, message, and RequestId (state honestly if absent); do not assume a transient fault has recovered.
2. Reuse or collect still-authorized target-disk D2 / instance M1 IO metrics; guest OS evidence requires Cloud Assistant consent. If another required check is denied, immediately apply the permission gate and stop fallback collection.
3. In the reply offering the retry choice, explicitly state in the applicable language that EBS diagnosis is incomplete, and include the error. The retry choice is not itself a diagnostic conclusion. When issuing a Diagnostic Report, record the incomplete check and error in Diagnostic Details. Do not claim D3 passed, the report completed, or performance is normal; metrics are partial evidence only.
4. End the turn with a question in the user's language and numbered choices. For English, for example:
   ```
   Which next step would you like to take?
   1. Diagnose again: create one new report for the same disk, diagnosis type, and time window
   2. Submit a support ticket yourself with the error code and RequestId above
   ```
   After this question, make no further calls or append summaries/conclusions in this turn; wait for the answer. Do not automatically recreate reports or submit tickets. Advice without a question gives the user no explicit decision point and cannot lead to confirmed recreation.
5. Only after the user explicitly chooses to diagnose again, create once for the original disk, original `--diagnose-type`, and original window, then poll under DescribeDiagnoseReport rules. If this creation also fails, return to steps 1–4 without automatic recreation.
6. After recreation, the final chat reply itself (not just a report file) MUST include the first failure's verbatim error code (e.g., `InternalError`) and RequestId, the fact that diagnosis was repeated after user confirmation, and the new report's ReportId and outcome. Keep error codes verbatim regardless of output language; merely saying that recreation succeeded loses the original failure context and RequestId traceability.

### DescribeDiagnoseReport: Bounded Backoff for Queries Only

| Query result | Next action |
|------|------|
| `ServiceUnavailable` / `InternalError` / `Throttling.User` | Only for queries with an existing ReportId, allow at most 3 backoff retries (1s / 2s / 4s) within the total 300-second timeout; do not reset the timeout or call Create again |
| Permission denied | Immediately stop subsequent calls under the required-check permission flow; no backoff or API switching |
| Empty list, missing or unknown status | Wait within Step 3 limits; not success. Mark incomplete on timeout; do not recreate |
| Returned report `Status: Fail` ("Insufficient monitoring data") | Mark failed; allow one new report only after explicit user confirmation of a new window. Do not replace the original incident time with a default window. This is the user-confirmed branch for a known failed report, not an automatic creation-error retry |
| Report `Status: TimeOut` or total client timeout | Mark incomplete and inform the user; suggest diagnosing later if appropriate, but do not automatically shorten the window or create a report |

### Permission Failure Flow

1. Identify missing permissions from the actual denied EBS action, read `ram-policies.md`, and explain the error, missing action, and administrator request process.
2. After D3 creation or retrieval permission failure, immediately stop subsequent calls across the entire diagnosis. Do not substitute D2 / M1 metrics for D3 and continue or bypass through CLI/SDK switching. Results of parallel calls already issued in the same turn may be recorded.
3. Summarize available evidence, unchecked items, and evidence gaps. Ask and wait for explicit user confirmation that permissions have been granted before resuming; do not automatically change permissions or create service-linked roles.

Required EBS actions (category ① diagnosis under this skill, not a claim that every RAM action is classified as read):
`ebs:DescribeLensMonitorDisks`, `ebs:CreateDiagnoseReport`, `ebs:DescribeDiagnoseReport`. For `NoPermission.SLR`, ask the user's administrator to prepare AliyunServiceLinkedRoleForEBS; do not automatically create roles or expand permissions.

Official structure references: [Lens listing](https://help.aliyun.com/zh/ecs/developer-reference/api-ebs-2021-07-30-describelensmonitordisks), [Create report](https://help.aliyun.com/zh/ecs/developer-reference/api-ebs-2021-07-30-creatediagnosereport), [Query report](https://help.aliyun.com/zh/ecs/developer-reference/api-ebs-2021-07-30-describediagnosereport). Local --help remains authoritative for plugin flags.

## Cleanup

No user-billable resources are created, so no resource cleanup is needed. EBS manages diagnostic reports and retains report records; reports are not zero-persistent-state operations. Remediation still follows per-command confirmation and change logging in SKILL.md.
