# RAM Permission Policies

This skill calls Alibaba Cloud Security Center (SAS) and Security Token Service (STS) through the aliyun CLI. The running identity (a RAM user or RAM role under the RD management account / SAS delegated administrator, DA) must be granted the following minimum permissions. **All operations in this skill are read-only; no write operations are included.**

> **Note**: SAS RAM authorization is at **SERVICE level** — resource-level authorization is not supported, so `Resource` must be `"*"`.

---

## Required RAM Actions

### Security Token Service (STS)

| Action | Calling script | Purpose |
|--------|----------|------|
| `sts:GetCallerIdentity` | `accounts.py`, `query.py` | Resolve the caller's master AccountId to decide whether to omit `--resource-directory-account-id` |

### Security Center (SAS)

RAM code: `yundun-sas` (synonym aliases: `threatdetection`, `yundun-aegis`)

| Action | Calling script | Access level | Purpose |
|--------|----------|----------|------|
| `yundun-sas:ListAccountsInResourceDirectory` | `accounts.py` | Read | Enumerate the full RD member account list |
| `yundun-sas:DescribeAIAssetSummary` | `query.py` | Read | AI asset summary (F1, 17 data columns) |
| `yundun-sas:GetCloudAssetSummary` | `query.py` | Read | Cloud asset summary (per cloud product) |
| `yundun-sas:DescribeFieldStatistics` | `query.py` | Read | Server asset statistics (counts by status/group) |
| `yundun-sas:DescribeGroupedInstances` | `query.py` | Read | Grouped instance aggregation (counts by dimension) |
| `yundun-sas:GetClientRatioStatistic` | `query.py` | Read | Client install/online ratio statistics |
| `yundun-sas:GetCheckSummary` | `query.py` | Read | Configuration check (CSPM) summary |
| `yundun-sas:GetBackupStorageCount` | `query.py` | Read | Backup storage usage (anti-ransomware) |
| `yundun-sas:DescribeOnceTask` | `query.py` | Read | Once-task status (exposure scan, etc.) |
| `yundun-sas:DescribeExposedStatistics` | `query.py` | Read | Exposure statistics |
| `yundun-sas:DescribeExposedStatisticsDetail` | `query.py` | Read | Exposure details (paged, cap 500/member) |
| `yundun-sas:DescribeVersionConfig` | `query.py` | Read | Member SAS edition / purchase (optional type) |
| `yundun-sas:DescribeGroupedVul` | `query.py` | Read | Grouped vulnerability list (optional type, paged) |
| `yundun-sas:DescribeMonitorAccounts` | `accounts.py` | Read | Governed account list (monitors, DA-self view) |
| `yundun-sas:GetRdTree` | `accounts.py` | Read | Resource directory tree (rd-tree, DA-self view) |

Extended types (included after real-DA delegated verification on 2026-12-02; all read-only):

| Action | Belongs to --type | Purpose |
|--------|-------------|------|
| `yundun-sas:DescribeAssetSummary` | asset-extra | Asset summary |
| `yundun-sas:DescribeAllRegionsStatistics` | asset-extra | Region distribution statistics |
| `yundun-sas:DescribeContainerFieldStatistics` | asset-extra | Container asset statistics |
| `yundun-sas:DescribePropertyPortDetail` | property-detail | Port fingerprint details (paged, cap 500/member) |
| `yundun-sas:DescribePropertyProcDetail` | property-detail | Process fingerprint details (same cap) |
| `yundun-sas:DescribePropertyUserDetail` | property-detail | Account fingerprint details (same cap) |
| `yundun-sas:DescribePropertyScaDetail` | property-detail | Middleware fingerprint details (same cap) |
| `yundun-sas:DescribePropertyCronDetail` | property-detail | Scheduled-task fingerprint details (same cap) |
| `yundun-sas:DescribeExposedInstanceList` | exposure-instance | Exposed instance list (paged, cap 500) |
| `yundun-sas:DescribeExposedInstanceCriteria` | exposure-instance | Exposed instance filter criteria |
| `yundun-sas:DescribeExposedInstanceDetail` | exposure-instance | Exposed instance detail (chained per uuid, cap 50 uuids) |
| `yundun-sas:GetVulStatistics` | vul-stat | Vulnerability statistics |
| `yundun-sas:DescribeVulNumStatistics` | vul-stat | Vulnerability count statistics |
| `yundun-sas:DescribeVulFixStatistics` | vul-stat | Vulnerability fix statistics |
| `yundun-sas:DescribeImageRiskLevelStatistic` | vul-stat | Image risk level statistics |
| `yundun-sas:DescribeImageStatistics` | vul-stat | Image asset statistics |
| `yundun-sas:ListCheckItemWarningSummary` | baseline-stat | Baseline check item summary |
| `yundun-sas:DescribeRiskCheckSummary` | baseline-stat | Risk check summary |
| `yundun-sas:DescribeCheckWarnings` | check-warnings | Per-server baseline warning details (requires uuid/risk-id) |
| `yundun-sas:GetSuspiciousStatistics` | alert-stat | Alert count statistics |
| `yundun-sas:DescribeSuspiciousSecurityEventyStatistics` | alert-stat | Security event statistics (server-side name contains "Eventy") |
| `yundun-sas:DescribeEventLevelCount` | alert-stat | Event level statistics |
| `yundun-sas:DescribeEventOnStage` | alert-stat | Event stage statistics |
| `yundun-sas:GetInstanceAlarmStatistics` | alert-stat | Instance alarm statistics |
| `yundun-sas:GetAlarmMachineCount` | alert-stat | Alarmed machine count |
| `yundun-sas:QueryAttackCount` | alert-stat | Attack count statistics |
| `yundun-sas:GetAttackPathEventStatistics` | alert-stat | Attack path statistics |
| `yundun-sas:GetDefenceCount` | alert-stat | Defence count statistics |
| `yundun-sas:GetAuthSummary` | auth | Authorization summary |
| `yundun-sas:GetAuthVersionStatistic` | auth | Authorization edition statistics |

---

## Minimal Policy Example

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "sts:GetCallerIdentity"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "yundun-sas:ListAccountsInResourceDirectory",
        "yundun-sas:DescribeAIAssetSummary",
        "yundun-sas:GetCloudAssetSummary",
        "yundun-sas:DescribeFieldStatistics",
        "yundun-sas:DescribeGroupedInstances",
        "yundun-sas:GetClientRatioStatistic",
        "yundun-sas:GetCheckSummary",
        "yundun-sas:GetBackupStorageCount",
        "yundun-sas:DescribeOnceTask",
        "yundun-sas:DescribeExposedStatistics",
        "yundun-sas:DescribeExposedStatisticsDetail",
        "yundun-sas:DescribeVersionConfig",
        "yundun-sas:DescribeGroupedVul",
        "yundun-sas:DescribeMonitorAccounts",
        "yundun-sas:GetRdTree",
        "yundun-sas:DescribeAssetSummary",
        "yundun-sas:DescribeAllRegionsStatistics",
        "yundun-sas:DescribeContainerFieldStatistics",
        "yundun-sas:DescribePropertyPortDetail",
        "yundun-sas:DescribePropertyProcDetail",
        "yundun-sas:DescribePropertyUserDetail",
        "yundun-sas:DescribePropertyScaDetail",
        "yundun-sas:DescribePropertyCronDetail",
        "yundun-sas:DescribeExposedInstanceList",
        "yundun-sas:DescribeExposedInstanceCriteria",
        "yundun-sas:DescribeExposedInstanceDetail",
        "yundun-sas:GetVulStatistics",
        "yundun-sas:DescribeVulNumStatistics",
        "yundun-sas:DescribeVulFixStatistics",
        "yundun-sas:DescribeImageRiskLevelStatistic",
        "yundun-sas:DescribeImageStatistics",
        "yundun-sas:ListCheckItemWarningSummary",
        "yundun-sas:DescribeRiskCheckSummary",
        "yundun-sas:DescribeCheckWarnings",
        "yundun-sas:GetSuspiciousStatistics",
        "yundun-sas:DescribeSuspiciousSecurityEventyStatistics",
        "yundun-sas:DescribeEventLevelCount",
        "yundun-sas:DescribeEventOnStage",
        "yundun-sas:GetInstanceAlarmStatistics",
        "yundun-sas:GetAlarmMachineCount",
        "yundun-sas:QueryAttackCount",
        "yundun-sas:GetAttackPathEventStatistics",
        "yundun-sas:GetDefenceCount",
        "yundun-sas:GetAuthSummary",
        "yundun-sas:GetAuthVersionStatistic"
      ],
      "Resource": "*"
    }
  ]
}
```

**Recommended approach**: for read-only scenarios, attach the system policy `AliyunYundunSASReadOnlyAccess` to the DA-side running identity (it covers all `yundun-sas:Describe*` / `Get*` / `List*` / `Query*` actions), plus one `sts:GetCallerIdentity` statement — no need to maintain a per-action custom policy.

---

## Multi-Account Access Notes

This tool is designed to run under the **Resource Directory management account or the SAS delegated administrator (DA)**, querying member account data through the gateway-level common parameter `ResourceDirectoryAccountId` (CLI flag `--resource-directory-account-id`).

- The running credentials must belong to the RD management account or the SAS DA, with SAS multi-account governance enabled
- No extra role creation and no assume-role on the member side
- When the target account == the caller itself, the scripts omit the RD parameter automatically
- If ALL members return `RdCheckNoPermission`, the current account may not be a DA or multi-account governance is not enabled (enabling requires `EnableServiceAccessResourceDirectory`, a write operation this skill does NOT execute)

---

## Authorization Notes

- All actions in this skill are **read operations** (`Describe*` / `Get*` / `List*` / `Query*` / `GetCallerIdentity`); no resource or configuration is modified
- Because SAS does not support resource-level authorization, `Resource` for every `yundun-sas` action must be `"*"`

---

## References

- [SAS RAM authorization](https://www.alibabacloud.com/help/en/security-center/developer-reference/api-sas-2018-12-03-ram)
- [STS GetCallerIdentity](https://www.alibabacloud.com/help/en/resource-access-management/latest/getcalleridentity)
- [RAM custom policies](https://help.aliyun.com/zh/ram/user-guide/create-a-custom-policy)