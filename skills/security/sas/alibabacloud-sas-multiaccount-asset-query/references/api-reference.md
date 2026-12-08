# API Reference (verified against local aliyun CLI 3.4.11 + aliyun-cli-sas 0.9.25 `--help` and real calls)

Conventions:
- CLI action name = API name converted to kebab-case (`GetCloudAssetSummary` → `get-cloud-asset-summary`)
- Parameter flags are kebab-case as well (`MachineTypes` → `--machine-types`); PascalCase flags fail with `unknown flag`
- RD delegated queries use the gateway-level common parameter `--resource-directory-account-id <member-AccountId>`; omitted when the target account == the caller itself
- Endpoints: `cn-shanghai` (Chinese mainland) / `ap-southeast-1` (international) only
- Verification dates: 2026-11-27 (self account); 2026-11-30 real MA credentials, DA delegated query passed (cn-shanghai, MA 1940388363513312 querying member 1368419825718068, F1 + F2); 2026-12-02 extended types batch-verified with real DA credentials (31 of 33 candidates usable, included — see Section 4); numeric consistency between delegated query and member-direct query still pending verification

---

## 1. Member Enumeration

### ListAccountsInResourceDirectory → `list-accounts-in-resource-directory`

| Parameter | Verified behavior |
|---|---|
| `--resource-directory-account-id` | int, optional; when omitted, returns the full member list `Accounts[]` |

Response `Accounts[]` fields: `AccountId` / `DisplayName` / `FolderId` / `SasVersion` (0/1 = free edition, 2/3 = enterprise, 5 = advanced, 6 = anti-virus, 7 = ultimate) / `IsSasDaAccount` / `IsMaAccount` / `SaleInstance` / `ChargeType`.

Empty `Accounts` → the current credentials are not a DA, or multi-account governance is not enabled.

### DescribeMonitorAccounts → `describe-monitor-accounts` (accounts.py `monitors`)

- DA-self-view query (**no RD parameter**), no required business parameters. RD supported ✅ (verified 2026-12-02).
- Response `AccountIdInfos[]` (governed accounts); the script prints the AccountId + DisplayName list.

### GetRdTree → `get-rd-tree` (accounts.py `rd-tree`)

- DA-self-view query (**no RD parameter**). RD supported ✅ (verified 2026-12-02).
- Response `Data{}` (resource directory tree); the script prints the raw JSON.

---

## 2. F1 / F2 APIs

### DescribeAIAssetSummary → `describe-ai-asset-summary` (F1, AI asset summary sheet)

- Parameters: only `--resource-directory-account-id` (int). RD supported ✅ (the flag exists only in plugin >= 0.9.25).
- Response `Data` has 12 top-level count fields + nested `SensitiveSummary` (5 fields); merge expands them into the fixed 17 data columns (see the output format reference).

### GetCloudAssetSummary → `get-cloud-asset-summary` (cloud asset summary sheet)

- Parameters (all optional): `--vendors` (list, vendor codes), `--cloud-asset-types` (structured list: `AssetSubType=a AssetType=b Vendor=c`), `--is-sale-data` (bool).
- The script passes no filter parameters by default (all vendors/types). RD supported ✅.
- Response (self-account verified): `GroupedFields.CloudAssetSummaryMetas[]` (per cloud product: `AssetType` / `AssetSubType` / `Vendor` / `InstanceCount` / `InstanceRiskCount`) + server-side totals `InstanceCountTotal` / `InstanceRiskCountTotal`. Merge pre-aggregates into dedicated numeric columns `TotalInstanceCount` / `TotalRiskInstanceCount` / `CloudAssetTypeCount`; the cloud asset total enters the console key totals.

### DescribeFieldStatistics → `describe-field-statistics` (server statistics sheet)

- Parameters: `--machine-types` (string: `ecs` / `cloud_product`), `--biz-region-id` (string, the server's business region).
- **Discrepancy with the developer documentation**: docs say `RegionId`, but the verified flag is `--biz-region-id` (business-region filter, not the endpoint). The script passes `--machine-types ecs` and no business region. RD supported ✅.

### DescribeGroupedInstances → `describe-grouped-instances` (grouped instance aggregation sheet)

- Parameters: `--group-field` (string, **required**), `--current-page` / `--page-size` (default 20), `--no-page` (bool), `--machine-types`, `--field-value`, `--vendor` / `--vendors`, `--sale-version-check-code`, `--lang`.
- **Discrepancy with the --help enum**: help lists only `groupId` / `regionId` / `vpcInstanceId`; the script follows the developer documentation / console and passes `--group-field osName --page-size 100`. osName **verified on the self account (cn-shanghai, 2026-11-27)**; RD delegated consistency pending joint verification with real DA credentials; if a parameter error occurs, fall back to `groupId`. RD supported ✅.
- Response (self-account verified): `Instances[]` (`Os` / `InstanceCount` / `RiskInstanceCount` / `AsapVulInstanceCount`, etc.) + `PageInfo.TotalCount`. Registered as a **detail** type (one row per record); single page of 100 — when `TotalCount` exceeds the collected count, a truncated marker and note are written (same mechanism as exposure-detail).

### GetClientRatioStatistic → `get-client-ratio-statistic` (client install ratio sheet)

- Parameters: `--time-start` / `--time-end` (int, **millisecond timestamps**), `--statistic-types` (list, optional).
- The script defaults to the last 7 days (now-7d ~ now) and passes no `--statistic-types` (the enum is not given in help; whether it is needed is pending verification). RD supported ✅.
- **DA delegated verification (2026-11-30)**: returned `NeedBuy` (400, "This service shoule be purchased first") — the member has not purchased the service/edition capability; not an RD rejection. Numeric verification requires the member to purchase first.

### GetCheckSummary → `get-check-summary` (CSPM check summary sheet)

- Parameters: `--is-item-statistic` (bool, default false), `--vendors` (list), `--task-sources` (list), `--lang`.
- **Note**: this API's `--resource-directory-account-id` is typed **string** in help (int for the other APIs); the value is passed the same way.
- The script passes `--is-item-statistic true` and no vendors/task-sources (all). RD supported ✅.

### GetBackupStorageCount → `get-backup-storage-count` (backup storage sheet)

- Parameters: only `--resource-directory-account-id` (int). RD supported ✅ (server-side confirmed, 2026-11-30).
- **DA delegated verification (2026-11-30)**: returned `RdCheckNoPermission` (400); the server side confirmed this API supports RD delegated queries — presumed the member has not enabled anti-ransomware (re-verify after enabling); not an RD-unsupported API.
- Response (self-account verified): `BackupStorageCount.{BuyStorageByte, UsageStorageByte, EcsUsageStorageByte, UniUsageStorageByte, Overflow}`; the key total uses `BackupStorageCount_UsageStorageByte` (backup storage usage in bytes).

### DescribeOnceTask → `describe-once-task` (once-task sheet)

- Parameters: at least one of `--task-type` / `--root-task-id` is **required**, otherwise HTTP 400 / Code -101; also `--current-page` / `--page-size` / `--task-id` / `--source` / `--start-time-query` / `--end-time-query`.
- **Discrepancy with the --help enum**: help lists TaskType values `VUL_CHECK_TASK` / `CLIENT_PROBLEM_CHECK` / `CLIENT_DEV_OPS` / `ASSET_SECURITY_CHECK` / `ASSET_REFRESH_HOST` without `ASSET_EXPOSURE_SCAN`; the script follows the developer documentation and passes `--task-type ASSET_EXPOSURE_SCAN`, **verified on the self account (cn-shanghai, 2026-11-27)**. RD supported ✅ (server-side confirmed, 2026-11-30).
- **DA delegated verification (2026-11-30)**: returned `RdCheckNoPermission` (400); the server side confirmed RD support — the exact rejection reason is pending confirmation (suspected: the member has not enabled the corresponding feature).
- Response (self-account verified): `TaskManageResponseList[]` (`TaskId` / `TaskName` / `TaskStatusText` / `Progress` / `SuccessCount` / `FailCount`, etc.), registered as a **detail** type (one row per record); the script passes `--page-size 100` with `--pager path=TaskManageResponseList` (the CLI cannot auto-detect this API's collection path — explicit path required; self-account verified).

### DescribeExposedStatistics → `describe-exposed-statistics` (exposure statistics sheet)

- Parameters: only `--resource-directory-account-id` (int). RD supported ✅.

### DescribeExposedStatisticsDetail → `describe-exposed-statistics-detail` (exposure detail sheet)

- Parameters: `--statistics-type` (string, **required**: `exposureType` gateway assets / `exposurePort` ports / `exposureComponent` components / `exposureIp` public IPs), `--current-page` / `--page-size` (default 20), `--criteria`, `--uuid`, `--instance-id`, `--exposure-ip`, `--statistics-type-gateway-type` (SLB/DNAT), `--statistics-type-instance-value`.
- The script iterates the 4 statistics-types with manual paging `--page-size 100`, **cap 500 records per member in total** (truncation needs an exact record cap, which the native CLI `--pager` cannot enforce); each record gets an injected `StatisticsType` field; truncation is noted in the remark column and the notes sheet. RD supported ✅.

---

## 3. Optional Types

### DescribeVersionConfig → `describe-version-config` (edition & purchase sheet)

- Parameters: `--resource-directory-account-id` (int), `--source-ip` (string, optional, not passed). RD supported ✅.

### DescribeGroupedVul → `describe-grouped-vul` (grouped vulnerability list sheet)

- Parameters: `--type` (default `cve`; options `sys` / `cms` / `app` / `sca`), `--dealed` (y/n), `--necessity` (`asap,later,nntf`), `--attach-types` (sca/app, application vulnerabilities only), `--asset-type` (ECS/CONTAINER), `--current-page` / `--page-size` (default 10), `--lang`, `--alias-name` / `--cve-id` / `--uuids` / `--group-id` and other filters.
- Script defaults: `--type cve --dealed n --necessity asap,later,nntf --lang zh --page-size 100`; paging uses the native CLI `--pager` auto-merge. RD supported ✅.

---

## 4. Extended Types (included after real-DA delegated verification on 2026-12-02, cn-shanghai)

Batch verification result: 31 of 33 candidates usable and included; `get-check-time-dimension-statistic` returned "The user did not purchase this product" (the member has not purchased the capability) — **NOT included**; that message keyword was added to the not-enabled fallback skip list (`_NOT_OPEN_HINTS`).

### --type asset-extra (extended asset statistics, 3 summaries)

| API | CLI action | Sheet content | Required params | Response shape |
|---|---|---|---|---|
| DescribeAssetSummary | `describe-asset-summary` | Asset summary | none | nested dict (flattened) |
| DescribeAllRegionsStatistics | `describe-all-regions-statistics` | Region distribution statistics | none | nested dict |
| DescribeContainerFieldStatistics | `describe-container-field-statistics` | Container asset statistics | none | nested dict |

### --type property-detail (asset fingerprint details, 5 detail blocks)

`describe-property-port-detail` / `describe-property-proc-detail` / `describe-property-user-detail` / `describe-property-sca-detail` / `describe-property-cron-detail` (port / process / account / middleware / scheduled-task fingerprint details; one sheet per block).

- No required business parameters; runtime manual paging with incrementing `--current-page` + `--page-size 100`, **cap 500 records per member per block**; truncation writes a truncated marker and note.
- Response `Propertys[]` (server-side original spelling) + `PageInfo`; the collection side wraps uniformly into `Records` / `CollectedCount` / `Truncated`.

### --type exposure-instance (exposed instances, 3 detail blocks)

| API | CLI action | Sheet content | Collection method |
|---|---|---|---|
| DescribeExposedInstanceList | `describe-exposed-instance-list` | Exposed instance list | manual paging, cap 500; response `ExposedInstances[]` + `PageInfo` |
| DescribeExposedInstanceCriteria | `describe-exposed-instance-criteria` | Exposed instance filter criteria | single page; response `CriteriaList[]` |
| DescribeExposedInstanceDetail | `describe-exposed-instance-detail` | Exposed instance detail | `--uuid` **required**: at runtime, first query the exposed instance list for uuids, then collect per uuid in a chain (**cap 50 uuids**); a single-uuid failure only counts and never aborts; the result carries a `Note` (no exposed instances / n uuids failed) |

### --type vul-stat (vulnerability / image statistics, 5 summaries)

| API | CLI action | Sheet content | Required params / response shape |
|---|---|---|---|
| GetVulStatistics | `get-vul-statistics` | Vulnerability statistics | `--type-list` / `--group-id-list` **required**; the script passes `--type-list cve --group-id-list 0` (0 = all groups, verified) |
| DescribeVulNumStatistics | `describe-vul-num-statistics` | Vulnerability count statistics | key total uses `VulAsapSum` (urgent-fix vulnerabilities) |
| DescribeVulFixStatistics | `describe-vul-fix-statistics` | Vulnerability fix statistics | `FixStat[]` + `FixTotal{}` (lists serialized as JSON strings) |
| DescribeImageRiskLevelStatistic | `describe-image-risk-level-statistic` | Image risk level statistics | nested dict. **Re-verification discrepancy**: the 2026-12-02 batch test with RD succeeded (`ImageRiskLevelList: []`, RequestId 01A23592-5A07-5FE0-904B-DF54DCDE6BE1), but the same-day end-to-end re-verification stably returned `RdCheckNoPermission` (RequestId 01A2359B-859B-5207-9691-F9EAC06CFA38, among others); DA-self view works. Kept included (handled as skip in the error matrix), pending server-side confirmation |
| DescribeImageStatistics | `describe-image-statistics` | Image asset statistics | `InstanceCount` scalar; key total uses `InstanceCount` (image asset count) |

### --type baseline-stat (baseline statistics, detail + summary)

| API | CLI action | Sheet content | kind | Notes |
|---|---|---|---|---|
| ListCheckItemWarningSummary | `list-check-item-warning-summary` | Baseline check item summary | detail | `--current-page 1 --page-size 100`; response `List[]` + `PageInfo`; truncation judged by `TotalCount` |
| DescribeRiskCheckSummary | `describe-risk-check-summary` | Risk check summary | summary | nested dict |

### --type check-warnings (per-server baseline warning details, detail)

- `describe-check-warnings`: CLI-local `--uuid` **required** (passed via the script's `--uuid`; missing → immediate error); the server side also requires `risk-id` (the script's `--risk-id` is optional but recommended). `--page-size 100`; truncation judged by `PageInfo.TotalCount`.
- RD gateway verified open (2026-12-02: a placeholder uuid returned UnknownError instead of RdCheckNoPermission); **full data validation pending a real member server uuid + risk-id**.

### --type alert-stat (alert / event statistics, 9 summaries)

| API | CLI action | Sheet content | Required params / response shape |
|---|---|---|---|
| GetSuspiciousStatistics | `get-suspicious-statistics` | Alert count statistics | `--group-id-list` **required**, pass `0` (all groups); key total uses `TotalCount` (total alerts) |
| DescribeSuspiciousSecurityEventyStatistics | `describe-suspicious-security-eventy-statistics` | Security event statistics | the server-side original name contains "Eventy" — not a typo |
| DescribeEventLevelCount | `describe-event-level-count` | Event level statistics | — |
| DescribeEventOnStage | `describe-event-on-stage` | Event stage statistics | — |
| GetInstanceAlarmStatistics | `get-instance-alarm-statistics` | Instance alarm statistics | — |
| GetAlarmMachineCount | `get-alarm-machine-count` | Alarmed machine count | — |
| QueryAttackCount | `query-attack-count` | Attack count statistics | `Count` + `Data[]`; key total uses `Count` (attack count) |
| GetAttackPathEventStatistics | `get-attack-path-event-statistics` | Attack path statistics | — |
| GetDefenceCount | `get-defence-count` | Defence count statistics | key total uses `DefenceCountTotal` (total defences) |

### --type auth (authorization statistics, 2 summaries)

- `get-auth-summary` (authorization summary), `get-auth-version-statistic` (authorization edition statistics; response `Statistics[]` serialized as a JSON string).

---

## 5. RD Support Matrix

| API | RD delegated query | Collection type |
|---|---|---|
| ListAccountsInResourceDirectory | ✅ (enumeration entry) | accounts |
| DescribeAIAssetSummary | ✅ | ai-asset / asset-overview |
| GetCloudAssetSummary | ✅ | cloud-asset / asset-overview |
| DescribeFieldStatistics | ✅ | field-statistics / asset-overview |
| DescribeGroupedInstances | ✅ | grouped-instances / asset-overview |
| GetClientRatioStatistic | ✅ | client-ratio / asset-overview |
| GetCheckSummary | ✅ | cspm / asset-overview |
| GetBackupStorageCount | ✅ | backup-storage / asset-overview |
| DescribeOnceTask | ✅ | once-task / asset-overview |
| DescribeExposedStatistics | ✅ | exposure / asset-overview |
| DescribeExposedStatisticsDetail | ✅ | exposure-detail / asset-overview |
| DescribeVersionConfig | ✅ | version-config |
| DescribeGroupedVul | ✅ | grouped-vul |
| DescribeAssetSummary | ✅ | asset-extra |
| DescribeAllRegionsStatistics | ✅ | asset-extra |
| DescribeContainerFieldStatistics | ✅ | asset-extra |
| DescribePropertyPortDetail | ✅ | property-detail |
| DescribePropertyProcDetail | ✅ | property-detail |
| DescribePropertyUserDetail | ✅ | property-detail |
| DescribePropertyScaDetail | ✅ | property-detail |
| DescribePropertyCronDetail | ✅ | property-detail |
| DescribeExposedInstanceList | ✅ | exposure-instance |
| DescribeExposedInstanceCriteria | ✅ | exposure-instance |
| DescribeExposedInstanceDetail | ✅ | exposure-instance |
| GetVulStatistics | ✅ | vul-stat |
| DescribeVulNumStatistics | ✅ | vul-stat |
| DescribeVulFixStatistics | ✅ | vul-stat |
| DescribeImageRiskLevelStatistic | ✅ (batch test passed; same-day re-verification returned RdCheckNoPermission, pending server-side confirmation) | vul-stat |
| DescribeImageStatistics | ✅ | vul-stat |
| ListCheckItemWarningSummary | ✅ | baseline-stat |
| DescribeRiskCheckSummary | ✅ | baseline-stat |
| DescribeCheckWarnings | ✅ (gateway open, data pending re-verification) | check-warnings |
| GetSuspiciousStatistics | ✅ | alert-stat |
| DescribeSuspiciousSecurityEventyStatistics | ✅ | alert-stat |
| DescribeEventLevelCount | ✅ | alert-stat |
| DescribeEventOnStage | ✅ | alert-stat |
| GetInstanceAlarmStatistics | ✅ | alert-stat |
| GetAlarmMachineCount | ✅ | alert-stat |
| QueryAttackCount | ✅ | alert-stat |
| GetAttackPathEventStatistics | ✅ | alert-stat |
| GetDefenceCount | ✅ | alert-stat |
| GetAuthSummary | ✅ | auth |
| GetAuthVersionStatistic | ✅ | auth |
| DescribeMonitorAccounts | ✅ (DA-self view) | accounts monitors |
| GetRdTree | ✅ (DA-self view) | accounts rd-tree |

NOT included: `GetCheckTimeDimensionStatistic` (the plugin has the RD flag, but the real call returned "did not purchase", 2026-12-02); `DescribePropertyUsageTop` (server-side confirmed RD-unsupported; removed from the skill on 2026-11-30).

---

## 6. Response Flattening Rules (merge.py)

- **F1 exception**: `Data` uses the fixed 17 columns; `SensitiveSummary.*` expands into dedicated `SensitiveSummary_*` columns.
- **Cloud asset summary exception**: `GroupedFields.CloudAssetSummaryMetas[]` is not serialized as a whole; it is pre-aggregated into three dedicated numeric columns `TotalInstanceCount` / `TotalRiskInstanceCount` / `CloudAssetTypeCount` (server-side total fields preferred; per-record summation when missing).
- **Summary types** (the remaining summary APIs): generic recursive flattening — nested dicts joined with underscore prefixes (`A_B_C`), lists serialized as JSON strings, null left empty; one row per member; columns are the union of all member responses (ordered by first appearance).
- **Detail types** (exposure-detail / grouped-vul / grouped-instances / once-task / property-detail / exposure-instance / the baseline-stat warning list / check-warnings): extract the record list (prefer `Records`, then the longest dict list at the top/second level of the response, matching `Instances[]` / `TaskManageResponseList[]`); one row per record + the two member columns, flattened per record, no total row.
- **Total row** (summary types only): numeric columns summed; columns whose **last-segment field name**, after camelCase tokenization, whole-word-matches `ratio/rate/percent/percentage/time/date/stamp/timestamp/datetime/version/uuid/id`, or columns containing non-numeric values, are not summed (left empty). Last-segment-only matching avoids `InstallRatio_TotalCount` being wrongly excluded by its prefix; whole-word matching avoids `UpdateCount` / `CandidateCount` being wrongly excluded for containing the "date" substring.
- Failed/skipped members keep one row: collection status = skipped/failed, remark = error code.
- Member-level classification: any success = success (with a note on partial skips); the summary prints the skip-reason distribution by error_code and the Top risk members by `TotalRiskCnt` descending (top 3, only when > 0; all-zero prints "no risk assets").
- Cleanup guard: whole-directory deletion only when the name matches the `.asset-query-tmp-*` convention; otherwise only manifest.json and the registered *.json result files are deleted.

---

## 7. Paging & Rate Limiting

- Paging prefers the native CLI `--pager` / `--all-pages` (auto page merge); exposure-detail uses manual paging because of the 500-record cap; describe-once-task passes `--page-size 100` + `--pager path=TaskManageResponseList` (explicit collection path required).
- Manual paging (`fetch_paged`, page-size 100): the 5 property-detail blocks and exposed-instance-list cap at 500 records per member; exposed-instance-detail chained collection caps at 50 uuids. All truncation writes a truncated marker and note.
- Single-page collection judges truncation by `PageInfo.TotalCount`: describe-grouped-instances / list-check-item-warning-summary / describe-check-warnings (`PAGE_TRUNCATION_SLUGS`).
- QPS <= 5 (asyncio.Semaphore); `Throttling` / `flow control` exponential backoff, max 2 retries (1s / 2s); still failing → recorded as failed. **Lowering concurrency is a manual operation (`--concurrency`); no automatic reduction.**
- CLI debugging aids: `--cli-dry-run` (print the request without calling), `--cli-query <jmespath>` (filter the output).