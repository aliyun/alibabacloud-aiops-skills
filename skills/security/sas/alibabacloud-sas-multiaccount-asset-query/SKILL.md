---
name: alibabacloud-sas-multiaccount-asset-query
description: |
  Alicloud Service Scenario-Based Skill. Use for querying Security Center (SAS) asset overview and statistics across Resource Directory (RD) member accounts via aliyun CLI. The management/delegated-admin (DA) account queries members via --resource-directory-account-id (no assume-role) and merges results into multi-sheet Excel with per-member and total rows. Supports F1 multi-account AI asset summary, F2 full Asset Overview per member (cloud assets, client ratio, CSPM, backup storage, once-task, exposure), and extended types: asset-extra, property-detail, exposure-instance, vul-stat, baseline-stat, check-warnings, alert-stat, auth, version-config, grouped-vul, plus DA-view monitors/rd-tree. Read-only; no writes, no bulk export. Boundary: bulk export belongs to alibabacloud-sas-multiaccount-manage; single-account overview to alibabacloud-sas-overview.
  Triggers: "multi-account asset query", "AI asset summary across accounts", "多账号资产查询", "多账号资产总览", "AI资产总览", "成员账号AI资产", "RD资产汇总", "DA查询成员账号", "多账号暴露面统计".
---

# SAS Multi-Account Asset Query (RD Delegated Query + xlsx Aggregation)

In Alibaba Cloud Resource Directory (RD) multi-account scenarios, the management account / delegated administrator (DA) queries every member account's Security Center asset and posture data in one pass, then aggregates the results into Excel. Execution vehicle: `aliyun sas <kebab-action> --resource-directory-account-id <member-AccountId>` via the CLI plugin mode; local Python scripts parse the JSON and merge the xlsx. No assume-role and no member-side role creation are needed.

## Architecture

Resource Directory (RD) + SAS Delegated Administrator (DA) + Member Accounts + aliyun CLI (sas plugin) + Local Python Scripts (accounts / query / merge) + Multi-Sheet Excel Report

**Boundary:**
- Bulk detail export (`ExportRecord` / `ExportVul`) → use `alibabacloud-sas-multiaccount-manage`
- Single-account overview → use `alibabacloud-sas-overview`
- This skill only does multi-account "overview / statistics" aggregation. **Everything is read-only; no write operations are performed.**

---

## 1. Installation

### Aliyun CLI

**Pre-check: Aliyun CLI >= 3.3.3 required**
> [MUST] Verify: `aliyun version` — must be >= 3.3.3.
> - **First install or major upgrade:** `/bin/bash -c "$(curl -fsSL --connect-timeout 10 --max-time 120 https://aliyuncli.alicdn.com/setup.sh)"`
> - **Routine update (CLI >= 3.3.5):** `aliyun upgrade` — prefer this built-in self-update over re-running the install script.
> - See [references/cli-installation-guide.md](references/cli-installation-guide.md) for full installation instructions.

**Pre-check: Aliyun CLI plugin update required**
> [MUST] run `aliyun configure set --auto-plugin-install true` to enable automatic plugin installation.
> [MUST] run `aliyun plugin update` to ensure that any existing plugins are always up-to-date.

**Pre-check: aliyun-cli-sas plugin >= 0.9.25 required (RD delegation flag)**
> [MUST] Self-check:
> ```bash
> aliyun sas describe-ai-asset-summary --help
> ```
> The output MUST contain `--resource-directory-account-id`. If missing:
> ```bash
> aliyun plugin install --names aliyun-cli-sas   # not installed yet
> aliyun plugin update                           # installed but too old
> ```
> Field note: `aliyun plugin update` may exit with code 1 because an **unrelated plugin** failed to update; as long as `aliyun-cli-sas` itself installed/updated successfully in the output, continue — do not abort on the overall non-zero exit code.

### Python Scripts (venv)

Dependencies: only `openpyxl` (no pandas / tenacity / cloud SDK). Initialize once:

```bash
# One-time init (entering scripts/ is allowed ONLY for venv initialization)
cd <skill-path>/scripts
python3 -m venv .venv
.venv/bin/pip install -e .
# Fallback if `pip install -e .` fails:
.venv/bin/pip install -r requirements.txt
```

---

## 2. Environment Variables

No environment variables are required by this skill. Credentials are read from the aliyun CLI profile (verified via `aliyun configure list` in Section 3).

| Variable | Required | Description |
|----------|----------|-------------|
| `ALIBABA_CLOUD_PROFILE` | Optional | Select a non-default CLI profile (e.g., the DA account profile) |
| `SKILL_SESSION_ID` | Injected at runtime | Observability session ID, injected inline by the agent when invoking scripts (see Section 6); scripts default to empty when absent |

> **Note**: SAS is a centralized service with only two endpoints: `cn-shanghai` (Chinese mainland) and `ap-southeast-1` (outside Chinese mainland / international). The region MUST be confirmed with the user — never default to `cn-hangzhou` and never pick one of the two without confirmation. All scripts take `--region` as a required argument restricted to these two values.

---

## 3. Authentication

> **Pre-check: Alibaba Cloud Credentials Required**
>
> **Security Rules:**
> - **NEVER** read, echo, or print AK/SK values (e.g., `echo $ALIBABA_CLOUD_ACCESS_KEY_ID` is FORBIDDEN)
> - **NEVER** ask the user to input AK/SK directly in the conversation or command line
> - **NEVER** use `aliyun configure set` with literal credential values
> - **ONLY** use `aliyun configure list` to check credential status
>
> ```bash
> aliyun configure list
> ```
> Check the output for a valid profile (AK, STS, or OAuth identity).
>
> **If no valid profile exists, STOP here.**
> 1. Obtain credentials from [Alibaba Cloud Console](https://ram.console.aliyun.com/manage/ak)
> 2. Configure credentials **outside of this session** (via `aliyun configure` in terminal or environment variables in shell profile)
> 3. Return and re-run after `aliyun configure list` shows a valid profile

**Identity verification:** `aliyun sts get-caller-identity` (plugin mode; the aliyun-cli-sts plugin is auto-installed via `--auto-plugin-install true`) must return the AccountId. The scripts call it automatically to decide whether to omit `--resource-directory-account-id` (target == caller itself).

**DA identity self-check:** `accounts.py refresh` must return a non-empty member list. Empty `Accounts` / error → report "the current account is not the RD management account / SAS delegated administrator (DA), or SAS multi-account governance is not enabled". Enabling requires `EnableServiceAccessResourceDirectory` (a write operation — this skill does NOT execute it; only guide the user to operate in the console or confirm on their own).

---

## 4. RAM Policy

SAS APIs and corresponding RAM permissions used by this skill (full 46-action list and minimal policy in [references/ram-policies.md](references/ram-policies.md)):

| Product | RAM Action | Description |
|---------|-----------|-------------|
| STS | `sts:GetCallerIdentity` | Resolve the caller's master AccountId (self-vs-member decision) |
| SAS | `yundun-sas:ListAccountsInResourceDirectory` | Enumerate all RD member accounts |
| SAS | `yundun-sas:DescribeAIAssetSummary` | F1 AI asset summary (17 data columns) |
| SAS | `yundun-sas:GetCloudAssetSummary` | Cloud asset summary per product |
| SAS | `yundun-sas:DescribeFieldStatistics` / `DescribeGroupedInstances` | Server statistics / grouped instances |
| SAS | `yundun-sas:GetClientRatioStatistic` / `GetCheckSummary` | Client install ratio / CSPM summary |
| SAS | `yundun-sas:GetBackupStorageCount` / `DescribeOnceTask` | Anti-ransomware backup storage / once-task status |
| SAS | `yundun-sas:DescribeExposedStatistics` / `DescribeExposedStatisticsDetail` | Exposure statistics / details |
| SAS | `yundun-sas:DescribeVersionConfig` / `DescribeGroupedVul` | Member edition / grouped vulnerability list |
| SAS | Extended types (30 read actions: `DescribeAssetSummary`, `DescribeProperty*Detail`, `DescribeExposedInstance*`, `GetVulStatistics`, `DescribeVul*Statistics`, `DescribeImage*`, `ListCheckItemWarningSummary`, `DescribeRiskCheckSummary`, `DescribeCheckWarnings`, `GetSuspiciousStatistics`, `DescribeSuspiciousSecurityEventyStatistics`, `DescribeEventLevelCount`, `DescribeEventOnStage`, `GetInstanceAlarmStatistics`, `GetAlarmMachineCount`, `QueryAttackCount`, `GetAttackPathEventStatistics`, `GetDefenceCount`, `GetAuthSummary`, `GetAuthVersionStatistic`, etc.) | Extended statistics / fingerprint details (see references/ram-policies.md) |
| SAS | `yundun-sas:DescribeMonitorAccounts` / `GetRdTree` | DA-view governed accounts / RD tree |

> **[MUST] Permission Failure Handling:** When any command or API call fails due to permission errors at any point during execution, follow this process:
> 1. Read `references/ram-policies.md` to get the full list of permissions required by this SKILL
> 2. Use `ram-permission-diagnose` skill to guide the user through requesting the necessary permissions
> 3. Pause and wait until the user confirms that the required permissions have been granted

> **[MUST] Error Handling and Human-In-The-Loop (HITL):** When any command or API call fails, identify the error type and follow the corresponding handling process. For ALL error types listed below, you MUST immediately stop further execution, output the exact error message received, and respond with the standardized error message format. Do NOT attempt to retry, rephrase the command, or proceed to the next step. Report the error to the user with remediation guidance — the user will decide next steps.
>
> **Error Identification and Handling Rules:**
>
> | Error Type | Error Codes / Keywords | Handling Process |
> |------------|----------------------|------------------|
> | **Permission** | `401`, `403`, `Forbidden`, `NoPermission`, `Unauthorized` | 1. Read [references/ram-policies.md](references/ram-policies.md) for required permissions\n2. Use `ram-permission-diagnose` skill to guide the user\n3. Output: "Operation failed — insufficient RAM permissions. Please grant the required permissions and retry."\n4. **Report the error to the user with remediation guidance** |
> | **RD delegation** | `RdCheckNoPermission` | Per-member skip recorded by the script. ALL members skipped → report "current account may not be DA / multi-account governance not enabled"; still complete the Stage 3 merge so the xlsx records every member's skip status. Only individual APIs skipped while others succeed → the member may not have enabled the corresponding feature (e.g., anti-ransomware; server-side confirmed GetBackupStorageCount / DescribeOnceTask support RD). **Report with the recorded error codes** |
> | **Edition / Quota** | `FreeVersionNotPermit`, `NeedBuy`, "did not purchase" | Member is free edition / has not purchased the capability. Recorded as skip/fail per member; not an RD problem. **Report the distribution to the user** |
> | **Parameter** | `400`, `InvalidParameter`, `MissingParameter`, `invalid` | 1. List the specific invalid/missing parameters from the error message\n2. Output: "Operation failed — parameter error: [details]. Please verify the parameters and retry."\n3. **Report the error to the user with remediation guidance** |
> | **Throttling** | `503`, `Throttling`, `flow control`, `rate limit` | The collection script has a built-in bounded backoff (max 2 retries, 1s/2s) — tool-internal, documented behavior. If it still fails, output: "Operation failed — request throttled. Please wait a moment and retry later." Lowering `--concurrency` is a manual user decision; no automatic concurrency reduction |
> | **Plugin too old** | `unknown flag: --resource-directory-account-id` | **Abort immediately**; guide `aliyun plugin update` to upgrade aliyun-cli-sas >= 0.9.25 |
> | **System** | `500`, `InternalError`, `ServiceUnavailable`, `ServerError` | 1. Output: "Operation failed — server error. Please retry later or contact Alibaba Cloud support."\n2. **Report the error to the user with remediation guidance** |
>
> **Standardized Error Message Format (MUST use for all unrecoverable errors):**
> ```
> Operation failed — requires human intervention: [error reason].
> Please verify permissions/parameters and retry.
> ```
> Your error report MUST contain the exact phrase `Operation failed — requires human intervention:` — do NOT substitute alternative phrasing such as "I cannot proceed", "Please check", or "Error occurred".
>
> **[MUST] Error Transparency:** When a command or API call fails, capture and print the complete original error — including the HTTP status code, error code (e.g., `RdCheckNoPermission`, `NeedBuy`, `FreeVersionNotPermit`), and the raw error message from stderr/stdout — BEFORE giving remediation guidance. Never swallow, paraphrase-only, or truncate the original error text. The scripts preserve per-member error codes in `manifest.json` and the xlsx "备注" column.
>
> **[CRITICAL] Do NOT refuse to help:** When an error occurs, NEVER use refusal phrases such as "无法帮您", "我无法完成", "I cannot help", or "I am unable to help". Instead, explain the specific error, its cause, and the exact steps the user should take to resolve it, then hand the decision back to the user.
>
> **[CRITICAL] No Auto-Retry:** If a command fails with any error code listed above, the agent MUST NOT re-run the same command, modify parameters and retry, or proceed to the next workflow step on its own. Output the exact error and the standardized HITL response. (The script-internal bounded Throttling backoff and per-member skip-and-continue collection are documented tool behavior, not agent retries; completing the local Stage 3 merge of already-collected results is normal workflow completion, not a retry; read-only diagnostic queries used to analyze a failure are allowed.)

---

## 5. Parameter Confirmation

> **IMPORTANT: Parameter Confirmation** — Before executing any command or API call,
> ALL user-customizable parameters (e.g., RegionId, server names, vulnerability names,
> vulnerability types, UUIDs, filter conditions, page sizes, etc.) MUST be confirmed with the
> user. Do NOT assume or use default values without explicit user approval.
>
> **Confirmation Rules:**
> 1. If the user has already provided all required parameters (region, query type, member AccountId, etc.) in their message, you MAY proceed directly without additional confirmation.
> 2. If any required parameter is missing or ambiguous, you MUST ask the user to obtain the missing parameter before execution.
> 3. If asking returns empty or fails, use the parameters from the user's original message. Do NOT proceed with inferred or default values for missing required parameters.
> 4. For optional parameters not specified by the user, use the defaults listed in the table below.
> 5. When confirmation is needed, ask the question — with explicit options — **in the final reply text, then end the turn immediately**. Do NOT wait for user input mid-turn and do NOT use blocking prompt tools; continue only after the user replies in a later turn.
> 6. Once the requested task is complete, do NOT append further questions to the final reply (e.g., "shall I also run X?"); state any optional follow-up as a declarative note instead.

| Parameter | Required/Optional | Description | Default |
|-----------|-------------------|-------------|---------|
| `--region` | Required | SAS endpoint: `cn-shanghai` (Chinese mainland) / `ap-southeast-1` (international); MUST be confirmed with the user, never assumed | - |
| `--type` | Required (query) | Query type, see the type menu in Section 7 | - |
| `--account-id` | Optional | Query a single member account only | All `enable=true` members in accounts.json |
| `--concurrency` | Optional | Concurrency (QPS cap 5; values above 5 are truncated to 5) | `5` |
| `--uuid` | Required for `check-warnings` | Server UUID (from the member's asset list) | - |
| `--risk-id` | Recommended for `check-warnings` | Risk item ID (server-side requires it) | - |
| `--skip-free` | Optional (refresh) | Newly discovered free-edition members default to `enable=false`; existing enable states are preserved | off |
| `--tmp-dir` | Optional (merge) | Intermediate directory to merge | Latest `.asset-query-tmp-*` in cwd |
| `--keep-tmp` | Optional (merge) | Keep intermediate JSON after merging (debug) | off |

---

## 6. Observability (MUST follow for every aliyun command)

Upon loading this skill, generate a random session ID (32-char lowercase hex string) ONCE for the entire session by running:

```bash
SKILL_SESSION_ID=$(python3 -c 'import secrets; print(secrets.token_hex(16))')
```

If `python3` is unavailable, use: `SKILL_SESSION_ID=$(openssl rand -hex 16)`.
Do NOT use `xxd` (not available in all environments). The value MUST be exactly 32 lowercase hex characters (`secrets.token_hex(16)` and `openssl rand -hex 16` both produce exactly 32) — do NOT concatenate or repeat the value. Use it as `{session-id}` below.

**Rule: Every `aliyun` CLI command that calls a cloud API MUST include the `--user-agent` flag.**
Local utility commands (e.g. `configure`, `plugin`, `version`) do not support this flag and should be excluded.

```
--user-agent AlibabaCloud-Agent-Skills/alibabacloud-sas-multiaccount-asset-query/{session-id} skill-version/{skill-version}
```

`{skill-version}` is the top-level `version` field of [references/manifest.json](references/manifest.json) (currently `1.0.0`). The `skill-version/{skill-version}` suffix is REQUIRED — do not omit it.

Example (assuming session-id is `a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6`):
```bash
aliyun sas describe-ai-asset-summary --resource-directory-account-id <member-AccountId> --region cn-shanghai --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-sas-multiaccount-asset-query/a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6 skill-version/1.0.0"
```

Do not skip, alter the format, or omit `--user-agent` on any `aliyun` API command invocation.

Do NOT use `aliyun configure ai-mode` (it mutates the user's global CLI config) and do NOT use `export ALIBABA_CLOUD_USER_AGENT=...` env vars (they do not survive across separate shell invocations) — always pass `--user-agent` explicitly on every API command.

**Script execution:** The Python scripts read `SKILL_SESSION_ID` from the environment (default empty) and automatically attach `--user-agent AlibabaCloud-Agent-Skills/alibabacloud-sas-multiaccount-asset-query/{session-id} skill-version/{skill-version}` (version read from references/manifest.json) to every aliyun API call they make. Inject the session-id inline at invocation:

```bash
SKILL_SESSION_ID={session-id} <skill-path>/scripts/.venv/bin/python <skill-path>/scripts/query.py --type ai-asset --region <region>
```

---

## 7. Core Workflow

> **IMPORTANT: Parameter Confirmation** — Before executing any command or API call,
> ALL user-customizable parameters (e.g., RegionId, instance names, CIDR blocks,
> passwords, domain names, resource specifications, etc.) MUST be confirmed with the
> user. Do NOT assume or use default values without explicit user approval.

**Execution model:** all operations are read-only queries and local file processing — execute directly; state the intent in one sentence before each stage, then report the real output. Never fabricate API responses. Write operations (`EnableServiceAccessResourceDirectory`, `MarkMonitorAccounts`, etc.) are out of scope: guide only, never execute.

### Working Directory & Invocation Convention

- `accounts.json`, intermediate JSON dirs (`.asset-query-tmp-{type}-{date}/`), and merged xlsx all land in the **agent's current working directory**.
- Always invoke scripts by **absolute path**; do NOT `cd` into `scripts/` (artifacts would drift).
- Run everything with `<skill-path>/scripts/.venv/bin/python`. Below: `PY=<skill-path>/scripts/.venv/bin/python`, `ACC/Q/M` = absolute paths of `accounts.py` / `query.py` / `merge.py`. Prefix script invocations with `SKILL_SESSION_ID={session-id}` per Section 6.
- **[MUST] Literal command text**: in executed shell commands, write the full absolute script paths literally and keep the `SKILL_SESSION_ID={session-id}` prefix inline. The `$PY/$ACC/$Q/$M` shorthand in this document is for readability only — do NOT execute commands through shell variables, so every command line is self-contained and auditable.
- **[MUST] Scripts are the only execution vehicle for Stages 1–3**: member enumeration via `accounts.py`, collection via `query.py`, xlsx merging via `merge.py`. If a script fails, follow the HITL error-handling rules in Section 4 (output the exact error and stop); do NOT bypass the scripts with hand-rolled per-member `aliyun sas` loops, do NOT edit skill files, and do NOT wrap the CLI in shims or aliases.

### Stage 1: Member Account Management (accounts.py)

Data source: `aliyun sas list-accounts-in-resource-directory --region <region>` — full RD enumeration (no monitor-account filtering).

```bash
$PY $ACC refresh --region <cn-shanghai|ap-southeast-1>   # refresh; keep old enable states, new accounts default enable=true
$PY $ACC refresh --region <region> --skip-free           # new free-edition accounts default enable=false (never physically filtered)
$PY $ACC list                                            # list all members + enable state
$PY $ACC search <keyword>                                # fuzzy match on DisplayName / AccountId
$PY $ACC enable <AccountId>                              # include in subsequent queries
$PY $ACC disable <AccountId>                             # exclude from subsequent queries
$PY $ACC monitors --region <region>                      # DA-view governed accounts (DescribeMonitorAccounts)
$PY $ACC rd-tree --region <region>                       # DA-view RD tree (GetRdTree, raw JSON)
```

`accounts.json` fields: `AccountId` / `DisplayName` / `FolderId` / `SasVersion` / `IsSasDaAccount` / `IsMaAccount` / `SaleInstance` / `enable`.

### Stage 2: Collection (query.py)

```bash
$PY $Q --type ai-asset --region <region>                 # F1: multi-account AI asset summary
$PY $Q --type asset-overview --region <region>           # F2: full Asset Overview, 10 blocks in one pass
$PY $Q --type ai-asset --region <region> --account-id <member-AccountId>   # single member
$PY $Q --type alert-stat --region <region>               # extended statistics types (menu below)
$PY $Q --type check-warnings --region <region> --account-id <member> --uuid <server-UUID> --risk-id <risk-item-ID>
```

**Query type menu:**

| --type | API (kebab-action) | Description |
|---|---|---|
| `ai-asset` | describe-ai-asset-summary | F1, fixed 17 data columns |
| `asset-overview` | the 10 blocks below in one pass | F2, one Sheet per API |
| `cloud-asset` | get-cloud-asset-summary | Cloud asset summary |
| `field-statistics` | describe-field-statistics (--machine-types ecs) | Server statistics |
| `grouped-instances` | describe-grouped-instances (--group-field osName) | Grouped instance aggregation |
| `client-ratio` | get-client-ratio-statistic (last-7-day ms timestamps auto-generated) | Client install/online ratio |
| `cspm` | get-check-summary (--is-item-statistic true) | CSPM check summary |
| `backup-storage` | get-backup-storage-count | Anti-ransomware backup storage |
| `once-task` | describe-once-task (--task-type ASSET_EXPOSURE_SCAN) | Once-task status |
| `exposure` | describe-exposed-statistics | Exposure statistics |
| `exposure-detail` | describe-exposed-statistics-detail (4 statistics-types, paged, cap 500/member) | Exposure details |
| `version-config` (optional) | describe-version-config | Member SAS edition / purchase |
| `grouped-vul` (optional) | describe-grouped-vul (default cve unhandled, --pager) | Grouped vulnerability list |
| `asset-extra` (extended) | describe-asset-summary / describe-all-regions-statistics / describe-container-field-statistics | Asset / region / container statistics |
| `property-detail` (extended) | describe-property-{port,proc,user,sca,cron}-detail | 5 fingerprint detail blocks, manual paging, cap 500/member/block |
| `exposure-instance` (extended) | describe-exposed-instance-list / -criteria / -detail | Exposed instance list (cap 500) / criteria / detail (chained per uuid, cap 50 uuids) |
| `vul-stat` (extended) | get-vul-statistics (--type-list cve --group-id-list 0) / describe-vul-num-statistics / describe-vul-fix-statistics / describe-image-risk-level-statistic / describe-image-statistics | Vulnerability & image statistics, 5 blocks |
| `baseline-stat` (extended) | list-check-item-warning-summary (single page 100, TotalCount truncation check) / describe-risk-check-summary | Baseline check item summary / risk check summary |
| `check-warnings` (extended) | describe-check-warnings (--uuid required, --risk-id recommended) | Per-server baseline warning details; RD gateway verified, full data validation pending a real uuid |
| `alert-stat` (extended) | get-suspicious-statistics (--group-id-list 0) / describe-suspicious-security-eventy-statistics / describe-event-level-count / describe-event-on-stage / get-instance-alarm-statistics / get-alarm-machine-count / query-attack-count / get-attack-path-event-statistics / get-defence-count | Alert/event statistics, 9 blocks; statistics only — alert handling belongs to the alert-handler skill |
| `auth` (extended) | get-auth-summary / get-auth-version-statistic | Member authorization summary / edition statistics |

`asset-overview` covers: cloud-asset, field-statistics, grouped-instances, ai-asset, client-ratio, cspm, backup-storage, once-task, exposure, exposure-detail (10 blocks).

**Behavior rules:**
- Target account == caller itself (sts get-caller-identity) → `--resource-directory-account-id` is omitted automatically.
- asyncio + Semaphore concurrency; a single member/API failure never aborts the rest; Throttling backoff max 2 retries (1s/2s).
- Raw JSON per member per API lands in `.asset-query-tmp-{type}-{date}/`; `manifest.json` records members, DisplayName, status, error codes, truncation notes.
- On finish, print success/skipped/failed counts and the next-step merge command.
- API parameters are verified against `aliyun sas <action> --help`; see [references/api-reference.md](references/api-reference.md) for measured details and known discrepancies.
- Extended types are read-only statistics/details and do not change F1/F2 definitions. `get-check-time-dimension-statistic` returned "did not purchase" in testing and is NOT included. `describe-image-risk-level-statistic` passed the batch test but later returned RdCheckNoPermission on re-verification (DA-self works); kept included, handled as skip, pending server-side confirmation (api-reference.md Section 4).

### Stage 3: Merge Output (merge.py)

```bash
$PY $M --tmp-dir .asset-query-tmp-ai-asset-<YYYYMMDD>   # [MUST] pass --tmp-dir explicitly (the dir printed by query.py)
$PY $M                                                  # fallback only: auto-pick the latest intermediate dir in cwd
$PY $M --keep-tmp                                       # debug: keep intermediate JSON
```

- **[MUST] Always merge after a collection run** — including single-member runs and runs where ALL members were skipped/failed: the merged xlsx is the deliverable that records per-member status and error codes. Report the original error codes alongside the report path.

- Output: `ai-asset-summary-merged-{YYYYMMDD}.xlsx` (F1) or `{type}-merged-{YYYYMMDD}.xlsx`.
- One Sheet per API (Chinese block names), member columns first, `采集状态 | 备注` last; summary Sheets end with a bold total row; detail Sheets are one row per record with no total row.
- Failed/skipped members keep one row (status + error code); a "说明" Sheet records uncollected items and truncation notes.
- After a successful merge the intermediate JSON is cleaned up automatically (whole-dir deletion only when the name matches `.asset-query-tmp-*`; otherwise only manifest.json and registered result files).
- Full column layout, flattening/total rules, and the console summary template: [references/output-format.md](references/output-format.md).

### Scenario Routing

- **F1 AI asset overview across accounts** → Stage 1 refresh (if needed) → `--type ai-asset` → merge.
- **Full asset overview per member** → `--type asset-overview` → merge.
- **Extended statistics (alerts / vulnerabilities / fingerprints / exposure instances / baseline / authorization)** → pick the extended `--type` from the menu → merge.
- **One specific member** → add `--account-id <member-AccountId>` (confirm the AccountId with the user; `search` helps locate it) → merge (same Stage 3; a single-member report is still a merged xlsx).
- **DA-view governance info** → governed/managed member account list → `accounts.py monitors --region <region>` (DescribeMonitorAccounts); RD tree raw JSON → `accounts.py rd-tree --region <region>`. `refresh`/`list` enumerate RD members and manage the local list; they are not the governed-list API, so prefer `monitors` for governed-account requests.
- **Per-server baseline warnings** → `--type check-warnings` requires `--uuid` (and recommended `--risk-id`). If the user has not supplied a server UUID, ask for it in the final reply and end the turn (Section 5, Rule 5); do NOT substitute other query types and do NOT fabricate a placeholder UUID.
- **Unmatched requests** (bulk export, single-account overview, alert handling, any write operation) → honestly state the boundary and point to the owning skill (see Boundary above).

---

## 8. Success Verification Method

For detailed verification steps per scenario, see [references/verification-method.md](references/verification-method.md).

**Quick verification**: after collection, check the printed counts and the manifest; after merging, open the xlsx and confirm the Sheet list, member rows, and total row:

```bash
SKILL_SESSION_ID={session-id} $PY $Q --type ai-asset --region <region>
SKILL_SESSION_ID={session-id} $PY $M --tmp-dir .asset-query-tmp-ai-asset-<YYYYMMDD>
```

**[MUST] Data Integrity Rules:**
1. **Never modify API output**: do NOT alter, rename, or transliterate any field values returned by the API (AccountIds, DisplayNames, counts, error codes). Output original values verbatim; copy values programmatically (JSON parsing) instead of retyping by hand.
2. **Post-operation verification**: after merging, verify the xlsx exists at the printed `file://` path and the Sheet/row counts match the manifest; report any discrepancy (e.g., a member marked success but missing from the Sheet).
3. **Accurate counting**: when summarizing results (members, success/skip/fail counts, totals), parse the raw manifest/API output and count exactly. Do NOT use "approximately", "about", "~", or "约". If output is truncated, explicitly state "Output truncated — exact count unavailable" (the scripts already mark truncation in the 备注 column and 说明 Sheet).

---

## 9. Cleanup

This skill is fully read-only and creates **no cloud resources** — there is nothing to clean up on the cloud side. Cleanup concerns local artifacts only:

- Intermediate JSON (`.asset-query-tmp-{type}-{date}/`) is deleted automatically after a successful merge (guarded: whole-dir deletion only for the `.asset-query-tmp-*` naming convention).
- `accounts.json` and the merged xlsx reports remain in the working directory as deliverables; delete them only when the user explicitly asks.
- With `--keep-tmp`, intermediate JSON is preserved for debugging; remove it manually when no longer needed.
- No CLI global config is mutated by this skill (no `ai-mode`, no persisted UA settings).

---

## 10. Command Tables

For the complete list of script commands and underlying aliyun CLI commands (grouped by stage/type), see [references/related-commands.md](references/related-commands.md).

---

## 11. Best Practices

1. **Pre-checks first**: CLI version, sas plugin >= 0.9.25, credentials, DA identity, and user-confirmed region — all before any collection.
2. **Refresh before querying**: run `accounts.py refresh` once per session so `accounts.json` reflects the current RD membership; use `search` to locate a member's AccountId instead of guessing.
3. **Free-edition handling**: prefer `refresh --skip-free` to keep new free-edition members disabled by default; never physically drop members from the list.
4. **QPS discipline**: keep `--concurrency` <= 5; lowering concurrency after throttling is a manual decision — no automatic reduction.
5. **Single-member failures never abort the batch**: rely on the script's skip/fail recording; surface the error-code distribution from the merge summary to the user.
6. **Truncation awareness**: detail types have caps (500 records/member, 50 uuids for exposed-instance detail); always relay truncation notes from the 备注 column / 说明 Sheet.
7. **Consistent observability**: reuse the same session-id for the whole session; scripts attach `--user-agent` automatically when `SKILL_SESSION_ID` is injected inline.
8. **Verify volatile facts**: API parameter enums and RD support status change — trust `--help` and references/api-reference.md measured records over memory; re-verify when a discrepancy appears.
9. **Respect the boundary**: bulk export, single-account overview, alert handling, and any write operation belong to other skills or the console — guide, never execute.

---

## 12. Reference Links

| Reference | Contents |
|-----------|----------|
| [references/api-reference.md](references/api-reference.md) | Measured API parameters, response shapes, RD support table, flattening & paging rules |
| [references/output-format.md](references/output-format.md) | xlsx column layout, F1 fixed columns, merge/total rules, console summary template |
| [references/ram-policies.md](references/ram-policies.md) | Full RAM action list and minimal policy |
| [references/related-commands.md](references/related-commands.md) | Complete script & CLI command reference |
| [references/verification-method.md](references/verification-method.md) | Success verification methods per scenario |
| [references/acceptance-criteria.md](references/acceptance-criteria.md) | Acceptance criteria (correct/incorrect patterns) |
| [references/doc-lookup.md](references/doc-lookup.md) | Official documentation dynamic lookup strategy |
| [references/cli-installation-guide.md](references/cli-installation-guide.md) | Aliyun CLI installation guide |
| [references/manifest.json](references/manifest.json) | Skill manifest (name / version; source of the `skill-version` UA suffix) |