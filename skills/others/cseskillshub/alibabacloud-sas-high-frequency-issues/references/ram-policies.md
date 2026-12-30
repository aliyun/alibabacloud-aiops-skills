# Capability-gated RAM Actions and Unverified Items

**This delivery is read-only and declares no write permission.** Policies list specific actions; wildcard action patterns are forbidden.

## Read-only call set (v0.6 expanded diagnostic capabilities)

| Product | Action | Purpose |
|---|---|---|
| sas | `DescribeVersionConfig` | edition / payment type / per-module pay-as-you-go switches / activation timestamp / instance ownership / elastic protection |
| sas | `DescribeVulList` | vulnerability type, `CanFix`, `RealRisk`, `Related`, `Necessity`, `Level`, `Status`, `LastTs` |
| sas | `DescribeVulDetails` | `Cves[].Solution` official fix source (`Lang` required) |
| ecs | `DescribeInstances` | account-level asset OS/region inventory (advisory impact assessment) |
| ActionTrail | `LookupEvents` | activation attribution (`LookupAttribute.n.Key/Value`) |
| sts | `GetCallerIdentity` | credential gate and account-scope statement |
| BssOpenApi | `DescribeInstanceBill` | billing-item / usage / amount breakdown for the billing-item reconciliation sub-scene (`BillingCycle` required) |
| sas | `DescribeSuspEvents` | unhandled + handled alert list (must query `Dealed=N` and `Dealed=Y`) |
| sas | `DescribeAlarmEventDetail` | alert detail by `AlarmUniqueInfo` when present |
| sas | `DescribeSuspEventDetail` | suspicious-event detail for a concrete event ID |
| sas | `DescribeSuspEventQuaraFiles` | quarantined file inventory |
| sas | `DescribeGroupedVul` | grouped vulnerability counts and aliases |
| sas | `DescribeCheckWarningSummary` | baseline check summary |
| sas | `DescribeFieldStatistics` | asset field statistics |
| sas | `DescribeLoginSwitchConfigs` | abnormal-login switch configuration |
| sas | `GetAuthSummary` / `GetAuthVersionStatistic` | authorization and version statistics |
| sas | `DescribeExposedInstanceList` | internet-exposed asset inventory |
| sas | `ListVirusScanTask` | virus scan task status and readback |
| sas | `GetAssetSelectionConfig` | read-only scan asset selection scope |
| ecs | `DescribeSnapshots` / `DescribeSecurityGroups` / `DescribeSecurityGroupAttribute` | snapshot, security-group and rule evidence |
| ram | `ListUsers` / `GetUser` / `ListAccessKeys` / `ListPoliciesForUser` / `GetUserMFAInfo` / `GetAccessKeyLastUsed` | RAM user, credential, policy and MFA evidence (customer-authorized, current account only) |

All of the above are read-only. `GetUserMFAInfo` returning `EntityNotExist.User.MFADevice` means the user exists but has no MFA device; the provider converts that 404 into a valid negative fact rather than an API failure. `ListVirusScanTask` may return a page with an empty `List` while `PageInfo.TotalCount > 0`; the normalizer reports the server total and never treats an empty page as "no tasks".

### Bill-query permission

Some read-only bill queries can return `NotAuthorized` when the caller lacks permission for them. `DescribeInstanceBill`,
`QueryBill`, and `QueryBillOverview` are documented read-only actions; a deliberately invalid action name is rejected
client-side (negative control).

This skill calls **only `DescribeInstanceBill`**. `QueryBill` / `QueryBillOverview` are verified to exist but are
**not in the call set and therefore not declared** (least privilege; note their payload shape differs —
`Data.Items.Item[]` nested, versus `Data.Items[]` flat for `DescribeInstanceBill` — so they are not drop-in swaps).
If a later sub-scene adopts either, declare it here **before** wiring the call.

A successful call under broad read-only permissions **cannot** reveal the exact RAM action prefix. The BssOpenApi
prefix stays **unverified** under the same rule as the SAS prefix below: confirm it from a real permission-denied payload
before asserting it.

Code gate (not prose): a bill query that fails with an authorization error sets
`facts.bill_items_total = null` / `facts.sas_items = null` (**never `0`**), marks
`bill_unavailable_reason = authorization_gap`, states that the bill was **not retrieved** and that this
**does not mean the cycle had no charges**, gives the Billing Center self-service path, and the run exits
`EXIT_AUTH` (4) **even when other calls succeeded**. Boundary assertions cover success / authorization-denied /
other-error, plus negative controls proving the success path never emits the "not retrieved" wording.

## Read-only allowlist (gate boundary, wider than the current call set)

`READONLY_ALLOW` in `scripts/_lookup.py` is the **single throat allowlist**; anything outside it raises
`PermissionError`. The allowlist is wider than the current call set to reserve room for later sub-scenes; being listed
**does not mean the call has been exercised**:

- sas: `DescribeAlarmEventDetail`, `DescribeSuspEventDetail`, `DescribeSuspEvents`, `DescribeCheckWarningSummary`,
  `DescribeFieldStatistics`, `DescribeSecurityStatInfo`, `DescribeLoginSwitchConfigs`, `DescribeGroupedVul`,
  `DescribeExposedInstanceList`, `GetAuthSummary`, `GetAuthVersionStatistic`
- ecs: `DescribeSnapshots`

`DescribeGroupedVul` appears as a **planned** check in some sub-scenes' `cmds`; the contract marks
`cmds[].executed=false` explicitly, and it must not be treated as executed. `DescribeInstanceBill` is no longer
planned — it is exercised by the billing-item reconciliation sub-scene and is listed in the actual call set above.

## Unverified items (do not assert from these)

1. **The SAS RAM action prefix** (`yundun-aegis:` vs `sas:`) is **unverified**. The reported `eventSource` is
   `sas.cn-hangzhou.aliyuncs.com`, but **eventSource is not the RAM prefix** and must not be used to infer it. This
   document uses product names as placeholders; confirm the prefix from a real permission-denied payload before publishing.
2. **Activation/binding write-event names**: no matching event records were found in the read-only check, so
   **no specific event name may be asserted**.
3. `GetCommonSwitchConfig` requires a `type` parameter; the parameter shape of the instance-bill query variant is unverified.

## Credential discipline

- Default credential chain only (env / credentials file / CLI profile); **never hardcode or prompt for AK/SK**.
- Complete `ALIBABA_CLOUD_ACCESS_KEY_ID/SECRET` env credentials (optional `ALIBABA_CLOUD_SECURITY_TOKEN`) are passed only via child-process env with `ALIBABA_CLOUD_IGNORE_PROFILE=TRUE`; incomplete env pairs are ignored (never used) and the entry falls back to an explicit `--profile` or the default CLI profile with inherited env credential aliases stripped; if no usable identity exists it fails closed.
- Use the caller's default credential chain or a short-lived assumed role; never use a long-lived AK as a substitute
  for the runtime credential path.
- Before querying, call `sts GetCallerIdentity` to confirm AccountId / Arn / IdentityType and STS duration.
- Never print credentials in clear text; masking lives in `_lookup.mask()` (AK / secret / token / UID / phone / email).
- Every API and subprocess call has a timeout (`SAS_API_TIMEOUT`, default 60s); transient errors retry twice.

## CLI form and observability

Calls use the core `aliyun` CLI RPC form: product, action name and parameter names are passed as separate arguments,
with no product plugin required. The ecs product takes `--RegionId`; other products take `--region` (sts and ram take
no region). Every call carries `--user-agent` with
`AlibabaCloud-Agent-Skills/alibabacloud-sas-high-frequency-issues/{session-id} skill-version/{version}`, where session-id is a
32-character hex string from `uuid4().hex` and version is read from `references/manifest.json`.
