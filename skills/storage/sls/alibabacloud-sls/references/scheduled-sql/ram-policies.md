# Scheduled SQL permissions

Logstores and MetricStores both use the `logstore` resource type.

## API caller permissions

Grant the identity that calls the API the actions for its operations. For a RAM user, attach these grants to the user through a RAM policy.

| Operation | RAM actions | Resource |
| --- | --- | --- |
| `create` | `log:CreateScheduledSQL` | `acs:log:<region>:<account-id>:project/<project>/scheduledsql/<scheduledsql>` |
| `update` | `log:UpdateScheduledSQL` | `acs:log:<region>:<account-id>:project/<project>/scheduledsql/<scheduledsql>` |
| `enable` | `log:EnableScheduledSQL` | `acs:log:<region>:<account-id>:project/<project>/scheduledsql/<scheduledsql>` |
| `disable` | `log:DisableScheduledSQL` | `acs:log:<region>:<account-id>:project/<project>/scheduledsql/<scheduledsql>` |
| `delete` | `log:DeleteScheduledSQL` | `acs:log:<region>:<account-id>:project/<project>/scheduledsql/<scheduledsql>` |
| `list` | `log:ListScheduledSQLs` | `acs:log:<region>:<account-id>:project/<project>/scheduledsql/*` |
| `get` | `log:GetScheduledSQL` | `acs:log:<region>:<account-id>:project/<project>/scheduledsql/<scheduledsql>` |
| `list-instances` | `log:ListJobInstances` | `acs:log:<region>:<account-id>:project/<project>/job/*/jobinstance/*` |
| `get-instance` | `log:GetJobInstance` | `acs:log:<region>:<account-id>:project/<project>/job/*/jobinstance/*` |
| Retry an instance in the console | `log:ModifyJobInstanceState` | `acs:log:<region>:<account-id>:project/<project>/job/*/jobinstance/*` |
| Pass an execution role to SLS | `ram:PassRole` | Each approved role ARN, for example `acs:ram::<account-id>:role/aliyunlogetlrole` |
| Preview source SQL or verify destination logs with `sls query` | `log:GetLogStoreLogs` | `acs:log:<region>:<account-id>:project/<project>/logstore/<store>` for each queried store |

For a task author, grant task creation, update and read access, instance reads, and permission to pass the configured roles. Add query access to each store the author uses for interactive verification. Grant enable, disable, delete or retry actions to operators who perform them.

### Optional caller permissions

| Operation | RAM actions | Resource |
| --- | --- | --- |
| Browse stores, saved searches and dashboards | `log:ListLogStores`, `log:ListSavedSearch`, `log:ListDashboard` | `acs:log:<region>:<account-id>:project/<project>/*` |
| Inspect store metadata, index or histogram | `log:GetLogStore`, `log:GetIndex`, `log:GetLogStoreHistogram` | `acs:log:<region>:<account-id>:project/<project>/logstore/<store>` |
| Look up roles | `ram:GetRole`, `ram:ListRoles` | The console example uses `*`. |
| Create the alert Project | `log:CreateProject` | `acs:log:<region>:<account-id>:project/sls-alert-*` |
| Set up the alert store and index | `log:CreateLogStore`, `log:CreateIndex`, `log:UpdateIndex` | `acs:log:<region>:<account-id>:project/sls-alert-*/logstore/internal-alert-center-log` |
| Manage alert dashboards and charts | `log:CreateDashboard`, `log:CreateChart`, `log:UpdateDashboard` | `acs:log:<region>:<account-id>:project/sls-alert-*/dashboard/*` |

For alert rule management, see [Alerting permissions](../alerting/ram-policies.md). For the full caller policy, see the [RAM user policy example](https://help.aliyun.com/zh/sls/authorize-a-ram-user-to-manage-scheduled-sql-tasks).


### Official caller policy example

This example grants management access to every Scheduled SQL task in `<project>`, including deletion and instance retries. It also grants `ram:PassRole` on all roles and permissions to create alert resources in Projects matching `sls-alert-*`. Replace `<project>` and `<store>` with your resource names.

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "log:GetJobInstance",
        "log:ModifyJobInstanceState",
        "log:ListJobInstances"
      ],
      "Resource": "acs:log:*:*:project/<project>/job/*/jobinstance/*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "log:CreateScheduledSQL",
        "log:ListScheduledSQLs",
        "log:GetScheduledSQL",
        "log:UpdateScheduledSQL",
        "log:DeleteScheduledSQL",
        "log:EnableScheduledSQL",
        "log:DisableScheduledSQL"

      ],
      "Resource": "acs:log:*:*:project/<project>/scheduledsql/*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "log:ListLogStores",
        "log:ListSavedSearch",
        "log:ListDashboard"
      ],
      "Resource": "acs:log:*:*:project/<project>/*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "log:GetLogStore",
        "log:GetIndex",
        "log:GetLogStoreHistogram",
        "log:GetLogStoreLogs"
      ],
      "Resource": "acs:log:*:*:project/<project>/logstore/<store>"
    },
    {
      "Effect": "Allow",
      "Action": [
        "ram:PassRole",
        "ram:GetRole",
        "ram:ListRoles"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "log:CreateLogStore",
        "log:CreateIndex",
        "log:UpdateIndex"
      ],
      "Resource": [
        "acs:log:*:*:project/sls-alert-*/logstore/internal-alert-center-log"
      ]
    },
    {
      "Effect": "Allow",
      "Action": [
        "log:CreateDashboard",
        "log:CreateChart",
        "log:UpdateDashboard"
      ],
      "Resource": [
        "acs:log:*:*:project/sls-alert-*/dashboard/*"
      ]
    },
    {
      "Effect": "Allow",
      "Action": [
        "log:CreateProject"
      ],
      "Resource": [
        "acs:log:*:*:project/sls-alert-*"
      ]
    }
  ]
}
```

## SLS task execution permissions

During a run, SLS assumes the role specified by `configuration.roleArn` to query the source and execute SQL in the source Project. It assumes the role specified by `configuration.destRoleArn` to write results to the destination.

### Default execution role

For a same-account task using the default permissions, set both role fields to the ARN of `AliyunLogETLRole`. It includes source SQL analysis and destination writes. An account owner or RAM administrator can authorize the role once and reuse it for subsequent tasks. See [Default role setup](https://help.aliyun.com/zh/sls/use-the-default-role-to-create-a-scheduled-sql-task).

### Store-scoped custom roles

For a task restricted to named stores, use a source query role and a destination write role. Grant these actions on the indicated resources, using each resource's region and owning account in the ARN.

| Task field | RAM actions | Resource |
| --- | --- | --- |
| `configuration.roleArn` | `log:PostProjectQuery` | `acs:log:<region>:<account-id>:project/<source-project>/logstore/<source-store>` |
| `configuration.roleArn` | `log:GetProjectQuery`, `log:PutProjectQuery`, `log:DeleteProjectQuery` | `acs:log:<region>:<account-id>:project/<source-project>` |
| `configuration.destRoleArn` | `log:PostLogStoreLogs`, `log:PostProjectQuery` | `acs:log:<region>:<account-id>:project/<destination-project>/logstore/<destination-store>` |

Both roles must allow the service principal `log.aliyuncs.com` to perform `sts:AssumeRole`. For a cross-account destination, create the write role in the destination account and include `<source-account-id>@log.aliyuncs.com` alongside `log.aliyuncs.com` in its trust policy. See [Custom role policies and cross-account trust](https://help.aliyun.com/zh/sls/use-a-custom-role-to-create-a-scheduled-sql-task).
