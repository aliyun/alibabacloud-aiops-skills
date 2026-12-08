# Verification Method

Success criteria and verification commands per scenario. `PY=<skill-path>/scripts/.venv/bin/python`; scripts are invoked by absolute path, artifacts land in the current working directory; `<region>` is the user-confirmed `cn-shanghai` / `ap-southeast-1`; `{session-id}` is the session's 32-char lowercase hex identifier, injected inline as `SKILL_SESSION_ID` when invoking scripts.

## Scenario 1: Member Enumeration & DA Identity Self-Check

**Success criteria:**
1. `refresh` returns a non-empty member count and writes accounts.json;
2. Fields are complete (AccountId / DisplayName / SasVersion / enable, etc.);
3. Repeated refresh does not reset existing enable states.

**Verification steps and commands:**

```bash
SKILL_SESSION_ID={session-id} $PY <skill-path>/scripts/accounts.py refresh --region <region>
SKILL_SESSION_ID={session-id} $PY <skill-path>/scripts/accounts.py list
```

① The script prints the refreshed account count N with N > 0; ② `list` row count == N; ③ after `disable` on an account, a subsequent `refresh` keeps that account disabled (enable state preserved).

Failure criterion: empty `Accounts` → the current credentials are not the RD management account / DA, or multi-account governance is not enabled (inform the user; never perform write operations on their behalf).

## Scenario 2: F1 Multi-Account AI Asset Summary

**Success criteria:**
1. Collection counts: success + skipped + failed == member count × 1;
2. The xlsx AI asset summary sheet has the fixed 17 data columns + the two member columns + the two status columns;
3. The trailing total row sums numeric columns correctly (ratio/ID columns left empty).

**Verification steps and commands:**

```bash
SKILL_SESSION_ID={session-id} $PY <skill-path>/scripts/query.py --type ai-asset --region <region>
SKILL_SESSION_ID={session-id} $PY <skill-path>/scripts/merge.py --tmp-dir .asset-query-tmp-ai-asset-<YYYYMMDD>
```

① Check the printed collection counts against manifest.json; ② open the xlsx and check the column order (the fixed 17-column layout defined for F1); ③ spot-check any member row's `TotalAssetCnt` against the raw response (`--keep-tmp` preserves the intermediate JSON for comparison); ④ total row == the sum of each member's numeric columns.

## Scenario 3: F2 Full Asset Overview (10 blocks)

**Success criteria:**
1. All 10 data sheets + the notes sheet are present;
2. Skipped/failed members keep one row with the error code in the remark;
3. Truncated items (e.g., exposure details > 500 records) are noted in the remark and the notes sheet.

**Verification steps and commands:**

```bash
SKILL_SESSION_ID={session-id} $PY <skill-path>/scripts/query.py --type asset-overview --region <region>
SKILL_SESSION_ID={session-id} $PY <skill-path>/scripts/merge.py --tmp-dir .asset-query-tmp-asset-overview-<YYYYMMDD>
```

① Check the sheet list: cloud asset summary / server statistics / grouped instance aggregation / AI asset summary / client install ratio / CSPM check summary / backup storage / once-task / exposure statistics / exposure details (Chinese sheet names in the workbook); ② the cloud asset summary sheet contains the pre-aggregated columns `TotalInstanceCount` / `TotalRiskInstanceCount` / `CloudAssetTypeCount`; ③ the skip-reason distribution in the console summary matches the manifest error codes.

Known non-error cases (measured records): `GetClientRatioStatistic` returning NeedBuy = the member has not purchased; `GetBackupStorageCount` / `DescribeOnceTask` returning RdCheckNoPermission while other APIs succeed = the member may not have enabled the corresponding feature.

## Scenario 4: Single-Member Query

**Success criteria:** only the specified member appears in the report; DisplayName is backfilled correctly.

```bash
SKILL_SESSION_ID={session-id} $PY <skill-path>/scripts/accounts.py search <keyword>
SKILL_SESSION_ID={session-id} $PY <skill-path>/scripts/query.py --type ai-asset --region <region> --account-id <member-AccountId>
SKILL_SESSION_ID={session-id} $PY <skill-path>/scripts/merge.py
```

① The xlsx data rows contain only that member (+ the total row); ② when target == caller itself, the raw request carries no `--resource-directory-account-id` (spot-check with `--keep-tmp` or the CLI debug output).

## Scenario 5: Extended Statistic Types

**Success criteria:**
1. Sheet counts per type match the type menu (asset-extra 3 / property-detail 5 / exposure-instance 3 / vul-stat 5 / baseline-stat 2 / alert-stat 9 / auth 2);
2. Detail types: one row per record, no total row; summary types: total row present;
3. Cap truncation (500 records / 50 uuids) is marked.

**Verification steps and commands (alert-stat as the example; substitute --type for the others):**

```bash
SKILL_SESSION_ID={session-id} $PY <skill-path>/scripts/query.py --type alert-stat --region <region>
SKILL_SESSION_ID={session-id} $PY <skill-path>/scripts/merge.py --tmp-dir .asset-query-tmp-alert-stat-<YYYYMMDD>
```

① Key totals printed: total alerts / attack count / total defences; ② the `get-suspicious-statistics` request carries `--group-id-list 0`, and `get-vul-statistics` (vul-stat type) carries `--type-list cve --group-id-list 0`; ③ for exposure-instance with no exposed instances, the detail sheet remark states "no exposed instances, detail not collected" — a normal success, not a failure.

## Scenario 6: check-warnings (Per-Server Baseline Warning Details)

**Success criteria:** without `--uuid` the script aborts immediately with a missing-parameter error (no request sent); with a real uuid + risk-id it returns the details and judges truncation by TotalCount.

```bash
# Negative verification: the script must report that --type check-warnings requires --uuid
$PY <skill-path>/scripts/query.py --type check-warnings --region <region> --account-id <member>
# Positive verification (uuid/risk-id must come from the user or the member's real assets)
SKILL_SESSION_ID={session-id} $PY <skill-path>/scripts/query.py --type check-warnings --region <region> --account-id <member> --uuid <server-UUID> --risk-id <risk-item-ID>
```

Note: the RD gateway is verified open (2026-12-02); full data validation awaits a real member server uuid.

## Scenario 7: DA-View Auxiliary Queries

**Success criteria:** monitors prints the governed account count and list; rd-tree prints the directory tree JSON.

```bash
SKILL_SESSION_ID={session-id} $PY <skill-path>/scripts/accounts.py monitors --region <region>
SKILL_SESSION_ID={session-id} $PY <skill-path>/scripts/accounts.py rd-tree --region <region>
```

## General Data Integrity Checks

1. Every summary number must come from per-record parsing of the manifest / raw JSON — estimation is forbidden;
2. Field values (AccountId / DisplayName / error codes) are output verbatim — no rewriting, no transliteration;
3. After merging, verify the xlsx exists and the sheet/row counts match the manifest; report any contradiction to the user immediately;
4. In truncation scenarios, explicitly declare "output truncated" — never present an incomplete exact total.