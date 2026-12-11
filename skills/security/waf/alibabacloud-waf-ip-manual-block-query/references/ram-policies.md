# Minimum Read-Only RAM Permissions

This document only describes the required permissions; it does not grant them. The source is ramActions in the official API metadata behind the read-only API contract list declared by SKILL.md; WAF2 DescribeDomainList and DescribeProtectionModuleStatus are supplemented from the product-level ram.ramActions for the same version.

Reduce the Action list to match the version the user actually uses. The following example allows only these 17 read actions. Resource uses `*` as specified by the official metadata (operation-level authorization), which **does not permit cross-account access or expand the confirmed query scope**. If resource group restrictions or other conditions are required, have a RAM administrator configure them according to enterprise requirements.

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "yundun-waf:DescribeInstanceInfo",
        "yundun-waf:DescribeDomainList",
        "yundun-waf:DescribeDomain",
        "yundun-waf:DescribeProtectionModuleRules",
        "yundun-waf:DescribeProtectionModuleStatus",
        "yundun-waf:DescribeInstance",
        "yundun-waf:DescribeDefenseResources",
        "yundun-waf:DescribeDefenseResource",
        "yundun-waf:DescribeDefenseTemplates",
        "yundun-waf:DescribeDefenseTemplate",
        "yundun-waf:DescribeDefenseRules",
        "yundun-waf:DescribeDefenseRule",
        "yundun-waf:DescribeDefenseResourceTemplates",
        "yundun-waf:DescribeTemplateResources",
        "yundun-waf:DescribeAddresses",
        "yundun-waf:DescribePauseProtectionStatus",
        "yundun-waf:DescribeMajorProtectionBlackIps"
      ],
      "Resource": "*"
    }
  ]
}
```

| Version | Action Group |
| --- | --- |
| WAF2 | First 5: instances, domains, rules, and module switches |
| WAF3 | Last 12: instances, resources, templates, rules, references, pause status, and major-event protection |

If a permission error occurs, record the API name, version, RequestId, and a safe-to-disclose error code; consult this table and request the corresponding read-only permissions. If the environment provides `ram-permission-diagnose`, it may be called to guide the request; otherwise, hand the issue to an administrator and pause. Do not bypass missing permissions by using FullAccess, modifying an allowlist, or switching to another account.

This policy cannot fill gaps in unpublished legacy BOT/major-event protection APIs, nor can it prove that a user has purchased a feature. Missing product capabilities and insufficient permissions must be recorded separately.
