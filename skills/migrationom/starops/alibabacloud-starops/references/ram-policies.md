# Permissions

Check caller identity using [checks.md](checks.md) before cloud workflows. Fix missing permissions after denial; do not switch accounts until something succeeds.

Assess two permission layers separately: caller RAM permissions govern employee, conversation, and configuration management; the employee's RAM role governs business data access during execution. Being able to save configuration does not grant the employee access to every target.

Creating a custom employee requires an explicit roleArn. The caller may also need ram:PassRole for that role, which permits assigning it to the service but does not grant business data permissions. See official documentation for system/custom employee differences:

- [Caller permissions](https://help.aliyun.com/zh/starops/user-guide/permission-configuration/)
- [Employee permissions](https://help.aliyun.com/zh/starops/user-guide/digital-employee-permission-configuration)

Grant only the APIs and resource scope required. STAROps management and CMS notifications are different services; choose Action, Resource, and conditions from each API's official authorization details. Do not mechanically replace starops: with cms: or treat API names as verified RAM policies.

Find supported APIs through the [SKILL group indexes](../SKILL.md). GetCreditQuota/SetCreditQuota have no script entry points and are not required permissions for this Skill. Tickets and artifact upload credentials have their own permissions and effects; query access does not imply permission to execute them.

To inspect employee role policies, use separately authorized RAM capabilities or user-provided non-sensitive policies. This project does not wrap RAM policy queries/updates. Documentation cannot verify account policies, and STAROps configuration checks are not a complete permission audit.

On failure, read error.kind: authentication means rejected credentials; permission means missing permissions; subscription means unmet plan conditions. Report error_code, request_id, and suggestion safely, then address the cause. Do not output raw authentication responses or expand permissions to bypass errors.

Role scope, MCP per-tool confirmation, and Satellite extension execution policies all constrain execution; none replaces another. See [MCP](resources/mcp.md) and [Extensions](resources/extensions.md) for confirmation policies.
