# RAM Permissions — Authorization by Diagnostic Scenario

Contents: basic queries, guest OS evidence, EBS, paired remediation permissions, requests and errors.

API names, CLI subcommands, and RAM Actions are not necessarily identical. In particular, CMS requires `cms:QueryMetricLast` / `cms:QueryMetricList`, not DescribeMetricLast/List. The JSON below is organized by capability, not an instruction to request all permissions automatically. Prefer supported resource, region, and identity constraints. `Resource: "*"` is example scope; administrators must narrow it for production using each API's authorization documentation.

## Basic Queries and Supplementary Evidence

Identification with `ecs:DescribeInstances` is required for all instance scenarios. When the target region is missing, Resource Center location also needs `resourcecenter:SearchResources` and visibility of the target ECS instance. This action does not support resource-level authorization; request only that action where needed, not broad Resource Center privileges. An explicit denial (including HTTP 400 `NoPermission`) stops automatic location; do not switch APIs or credentials to bypass it. `ecs:DescribeRegions` is used only for the user-authorized regional fallback. Other requirements follow `collect-checklists.md`. Mark optional permission failures not checked; required failures terminate pending explicit confirmation of authorization.

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeInstances",
        "ecs:DescribeInstanceAttribute",
        "ecs:DescribeInstanceStatus",
        "ecs:DescribeInstancesFullStatus",
        "ecs:DescribeInstanceHistoryEvents",
        "ecs:DescribeSecurityGroupAttribute",
        "ecs:DescribeSecurityGroups",
        "ecs:DescribeRegions",
        "ecs:DescribeInstanceMonitorData",
        "ecs:DescribeDiskMonitorData",
        "ecs:DescribeDisks",
        "ecs:GetInstanceScreenshot",
        "ecs:GetInstanceConsoleOutput",
        "ecs:CreateDiagnosticReport",
        "ecs:DescribeDiagnosticReportAttributes",
        "ecs:DescribeDiagnosticReports"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "vpc:DescribeVpcs",
        "vpc:DescribeVSwitchAttributes",
        "vpc:DescribeNatGateways",
        "vpc:DescribeEipAddresses",
        "vpc:DescribeEipMonitorData"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": ["cms:QueryMetricLast", "cms:QueryMetricList"],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": "actiontrail:LookupEvents",
      "Resource": "*"
    }
  ]
}
```

This is an aggregate of query capabilities, not a claimed minimal policy. For health-only scenarios, narrow to identification and full status; for networking, retain every security group and status/events; for performance, retain CMS. Space scenarios also need Cloud Assistant permissions below; IO scenarios need EBS. Grant audit, screenshot, and additional monitoring only when actually needed.

`CreateDiagnosticReport` generates reports rather than repairing resources in this workflow, but default metrics may collect GuestOS evidence and **must respect Cloud Assistant session consent**. For `Forbidden.CreateSLR`, the user's administrator prepares the service-linked role; do not automatically expand into IAM administration or claim report creation leaves no persistent records.

## Additional Cloud Assistant Permissions

RAM permission for `RunCommand` cannot enforce read-only scripts. The executor must still follow the script allowlist and per-write protocol. Administrators should restrict permissions by instance resource.

```json
{
  "Version": "1",
  "Statement": [{
    "Effect": "Allow",
    "Action": [
      "ecs:DescribeCloudAssistantStatus",
      "ecs:RunCommand",
      "ecs:DescribeInvocationResults",
      "ecs:DescribeInvocations"
    ],
    "Resource": "*"
  }]
}
```

## Additional EBS Performance Diagnosis Permissions

IO scenarios need report creation/query; Lens listing is needed only for disk selection. These actions do not modify disks, but retain report records. CreateDiagnoseReport has RAM access level create; this skill classifies it as category ① diagnosis, not an assertion that all actions are read. For NoPermission.SLR, an administrator prepares AliyunServiceLinkedRoleForEBS; do not create it automatically.

```json
{
  "Version": "1",
  "Statement": [{
    "Effect": "Allow",
    "Action": [
      "ebs:DescribeLensMonitorDisks",
      "ebs:CreateDiagnoseReport",
      "ebs:DescribeDiagnoseReport"
    ],
    "Resource": "*"
  }]
}
```

## Conditional Security Permissions (Not Part of the Base Policy)

Select products under [security-checks.md](security-checks.md). Request only read-only Actions for this check, not FullAccess, blackhole release, allowlisting, rule changes, log enablement, or agent installation. API versions and RAM Actions differ from CLI product names; verify with official authorization tables.

| Officially verified API | Query Action |
|---------------|------------|
| DDoS DescribeInstanceIpAddress | `yundun-ddos:DescribeInstanceIpAddress` |
| DDoS DescribeDdosEventList | `yundun-ddos:DescribeDdosEventList` |
| WAF 3.0 DescribeSecurityEventLogs | `yundun-waf:DescribeSecurityEventLogs` |
| Security Center DescribeCriteria (target search criteria) | Verify the official authorization table before use; do not infer from product name |
| Security Center DescribeCloudCenterInstances (asset mapping) | `yundun-sas:DescribeCloudCenterInstances`; supports Asset resource type, constrained per official documentation |
| Security Center DescribeSuspEvents | `yundun-sas:DescribeSuspEvents` |

The two DDoS APIs' official authorization tables specify all resources. Administrators may further constrain supported conditions, but must not invent resource-level restrictions. For Cloud Firewall policies/events, asset mapping, and other detail APIs, read current authorization tables before requesting Actions; do not guess prefixes. SLS query permissions must be limited to user-confirmed projects/logstores, not the entire account.

These are conditional checks: on permission failure, mark the security item not checked, provide the missing Action/request path, and continue permitted original-domain queries. Termination for failed ECS identification or required original checks remains unchanged. Inactive services/no data do not mean no security issue; do not automatically create roles or broaden permissions.

## Additional Remediation Permissions (Only Explicitly Delegated, Reversible Operations)

Remediation permissions are not included in diagnostic policies. Request the paired permissions for the exact operation only; diagnostic consent is not write authorization.

| Operation | Paired permissions | Rollback boundary |
|------|----------|----------|
| Add inbound rule | `ecs:AuthorizeSecurityGroup` + `ecs:RevokeSecurityGroup` | Revoke only the exact rule added in this session; never remove existing rules |
| Add outbound rule | `ecs:AuthorizeSecurityGroupEgress` + `ecs:RevokeSecurityGroupEgress` | Same as above |
| Allocate EIP | `vpc:AllocateEipAddress` + `vpc:ReleaseEipAddress` | Incurred charges cannot be refunded; release only a newly created EIP not retained by the user |
| Associate EIP | `vpc:AssociateEipAddress` + `vpc:UnassociateEipAddress` | Affects this public path; disassociation also requires confirmation |
| Start instance | `ecs:StartInstance` + `ecs:StopInstance` | Reversing status does not guarantee application state or costs can be rolled back; without safe rollback, provide commands only |

Example for paired inbound-rule permissions only; narrow to the target security group and supported resource scope:

```json
{
  "Version": "1",
  "Statement": [{
    "Effect": "Allow",
    "Action": ["ecs:AuthorizeSecurityGroup", "ecs:RevokeSecurityGroup"],
    "Resource": "*"
  }]
}
```

`ecs:RebootInstance`, password reset via `ecs:ModifyInstanceAttribute`, data deletion, and file-system repair cannot truly be rolled back. This skill provides user-executed plans only and does not request these permissions for delegated execution. Snapshots, resizing, and migration are not automatically executed.

## Request and Verification

1. The user's administrator creates/updates a custom RAM policy, adding only missing Actions for required checks, and attaches it to the correct user/role.
2. Do not call `ram create-policy`, attach policies, read credentials, or request AK/SK during diagnosis.
3. After the user confirms configuration, retry the original check with the same resource/region/parameters, not other instances as permission probes. Use `cli-commands.md` templates and UA.
4. For invalid credentials, guide out-of-session setup. Distinguish required/optional permission errors under CLI conventions. Contact support for account security locks; do not bypass through broader permissions.
5. Use RAM users/roles, necessary MFA, and resource constraints. Reports show only error codes, missing permissions, and resource identifiers, never credentials or unsanitized logs.

[RAM documentation](https://www.alibabacloud.com/help/ram) · [ECS API](https://www.alibabacloud.com/help/ecs/developer-reference/api-overview) · [CMS API](https://www.alibabacloud.com/help/cms/developer-reference/api-overview)
