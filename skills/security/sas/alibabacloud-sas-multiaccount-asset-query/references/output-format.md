# Output Format (merge.py)

xlsx column layout, flattening/total rules, and the console summary structure. Every sheet starts with the two member columns (`成员AccountId | 成员DisplayName`) and ends with `采集状态 | 备注` (collection status | remark). Sheet names and these column headers are Chinese literals in the generated workbook — output them verbatim, never translate or rename them.

## 1. Output Files

- F1: `ai-asset-summary-merged-{YYYYMMDD}.xlsx`
- Other types: `{type}-merged-{YYYYMMDD}.xlsx`
- Written to the agent's current working directory; after a successful merge the script prints the absolute `file://` path and a console summary.

## 2. F1 Sheet `AI资产总览` — Fixed Column Order (17 data columns)

```
成员AccountId | 成员DisplayName | TotalAssetCnt | PaiInstanceCnt | PaiServerlessAssetCnt | PaiContainerCnt | LingjunAssetCnt | EcsAssetCnt | ImageAssetCnt | SnapshotAssetCnt | AispmRiskAssetCnt | VulRiskAssetCnt | ExposedRiskAssetCnt | TotalRiskCnt | SensitiveSummary_TotalCnt | SensitiveSummary_EcsCnt | SensitiveSummary_SnapshotCnt | SensitiveSummary_ImageCnt | SensitiveSummary_ContainerImageCnt | 采集状态 | 备注
```

`SensitiveSummary_*` columns are expanded from the response `Data.SensitiveSummary`.

## 3. F2 Sheet Names (Chinese block names, verbatim)

`云资产概要` / `服务器统计` / `资产分组聚合` / `AI资产总览` / `客户端安装率` / `配置检查CSPM` / `备份存储量` / `一次性任务` / `暴露面统计` / `暴露面明细`.

Extended-type sheet names are defined in query.py `API_REGISTRY` (asset summary / region distribution / container statistics; the 5 fingerprint detail blocks; exposed instance list / criteria / detail; vulnerability statistics / count / fix; image risk level / image asset statistics; baseline check item summary / risk check summary / per-server warning details; alert count / security event / event level / event stage / instance alarm / alarmed machine / attack count / attack path / defence count statistics; authorization summary / edition statistics).

## 4. Flattening & Total Rules

- **Generic recursive flattening** (summary types): nested dicts joined with underscore prefixes (`A_B_C`), lists serialized as JSON strings, null left empty; one row per member; columns are the union of all member responses (ordered by first appearance).
- **Cloud asset summary exception**: `GroupedFields.CloudAssetSummaryMetas[]` is pre-aggregated into dedicated numeric columns `TotalInstanceCount` / `TotalRiskInstanceCount` / `CloudAssetTypeCount` (server-side `InstanceCountTotal` / `InstanceRiskCountTotal` preferred; per-record summation when missing).
- **Detail types** (exposure-detail / grouped-vul / grouped-instances / once-task / property-detail / exposure-instance / the baseline-stat warning list / check-warnings): one row per record + the two member columns; no total row.
- **Total row** (summary types only): numeric columns summed; ratio/percentage/timestamp/version/ID fields are not summed — the **last-segment field name** of the column is camelCase-tokenized and whole-word-matched against `ratio/rate/percent/percentage/time/date/stamp/timestamp/datetime/version/uuid/id` (last-segment-only avoids `InstallRatio_TotalCount` being wrongly excluded by its prefix; whole-word matching avoids `UpdateCount` / `CandidateCount` being wrongly excluded for containing the "date" substring).
- **Key totals** (printed in the console summary only when present): AI asset total `TotalAssetCnt`, AI risk assets `TotalRiskCnt`, cloud asset total `TotalInstanceCount`, exposed assets/ports/components, backup storage usage (bytes), total alerts `TotalCount`, urgent-fix vulnerabilities `VulAsapSum`, image asset count `InstanceCount`, attack count `Count`, total defences `DefenceCountTotal`.

## 5. Status & Notes

- Failed/skipped members keep one row: `采集状态` = skipped/failed, `备注` = error code (with a note: `error-code: note`).
- Member-level classification: any success = success (plus a count of partial skips); no success but any failure = failed; otherwise = skipped.
- The `说明` (notes) sheet records uncollected items and truncation notes; the summary prints the skip-reason distribution by error_code (free edition / not governed / RAM unauthorized / feature not enabled, etc.).
- Top risk members: top 3 by `TotalRiskCnt` descending (printed only when > 0; all-zero prints "no risk assets"; types without the AI asset summary sheet omit this line).

## 6. Console Summary Structure

The script prints an English console summary with these fields (relay the values verbatim; answer the user in the user's language). Status cell values in the `采集状态` column are `success` / `skipped` / `failed` / `not executed`, and the total row label is `Total`:

```
Multi-account asset summary (region=..., DA=<AccountId>, type=...)
Member accounts: total N, success X (incl. P partial-success+partial-skip), skipped Y, failed Z (per call: success x / skipped y / failed z)
Skip-reason distribution (per call): free edition 2; not governed / no delegated permission 1
Collected blocks: <sheet names> (K data sheets + notes sheet)
Key totals: AI asset total T; AI risk assets R; cloud asset total C; exposed assets E
Top risk members: {AccountId}({DisplayName}) TotalRiskCnt=n; ...
Report: file:///path/to/{type}-merged-{YYYYMMDD}.xlsx
```

## 7. Cleanup Guard

After a successful merge the intermediate JSON is cleaned up: whole-directory deletion only when the name matches the `.asset-query-tmp-*` convention; otherwise only manifest.json and the registered result files are deleted. `--keep-tmp` preserves the intermediate JSON for debugging.