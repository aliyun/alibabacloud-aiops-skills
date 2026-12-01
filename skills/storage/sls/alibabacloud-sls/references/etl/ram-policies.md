# ETL permissions

**CLI caller permissions** allow the calling identity to manage ETL jobs through
the API. At runtime, SLS assumes the **job roles** to read the source Logstore
and write to the destination Logstores.

## CLI caller

| Operation | RAM action | Resource |
| --- | --- | --- |
| `create` | `log:CreateETL` | `acs:log:<region>:<account-id>:project/<project>/etl/<job>` |
| `update` | `log:UpdateETL` | `acs:log:<region>:<account-id>:project/<project>/etl/<job>` |
| `get` | `log:GetETL` | `acs:log:<region>:<account-id>:project/<project>/etl/<job>` |
| `list` | `log:ListETLs` | `acs:log:<region>:<account-id>:project/<project>/etl/*` |
| `start` | `log:StartETL` | `acs:log:<region>:<account-id>:project/<project>/etl/<job>` |
| `stop` | `log:StopETL` | `acs:log:<region>:<account-id>:project/<project>/etl/<job>` |
| `delete` | `log:DeleteETL` | `acs:log:<region>:<account-id>:project/<project>/etl/<job>` |
| Pass an execution role | `ram:PassRole` | `acs:ram::<account-id>:role/<role-name>` for each approved role |
| Query input, output or diagnostic logs | `log:GetLogStoreLogs` | `acs:log:<region>:<account-id>:project/<project>/logstore/<logstore>` for each queried Logstore |

See the [ETL API authorization reference](https://help.aliyun.com/zh/sls/developer-reference/api-sls-2020-12-30-dir-data-transformation).

### Example caller policy

This policy lists jobs in `example-project`, manages `clean-app-logs`, and
allows passing `AliyunLogETLRole` to the job. Replace the region, account ID,
Project and job name for your environment.

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": "log:ListETLs",
      "Resource": "acs:log:cn-hangzhou:1234567890123456:project/example-project/etl/*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "log:CreateETL",
        "log:GetETL",
        "log:UpdateETL",
        "log:StartETL",
        "log:StopETL",
        "log:DeleteETL"
      ],
      "Resource": "acs:log:cn-hangzhou:1234567890123456:project/example-project/etl/clean-app-logs"
    },
    {
      "Effect": "Allow",
      "Action": "ram:PassRole",
      "Resource": "acs:ram::1234567890123456:role/aliyunlogetlrole"
    }
  ]
}
```

For CLI previews and result verification, grant `log:GetLogStoreLogs` on the Logstores the caller
queries. For console preview and dashboards, see the
[official console operator policy](https://help.aliyun.com/zh/sls/data-processing-task-permission-configuration).

## Job roles

### Default execution role

For same-account transfers, use the ARN of `AliyunLogETLRole` in
`configuration.roleArn` and each `configuration.sinks[].roleArn`. The role can
read the source and write to destinations in the same account. An Alibaba Cloud
account owner can authorize the role once if it is missing. See
[Set up the default role](https://help.aliyun.com/zh/sls/scenario-1-use-the-default-role-to-complete-the-data-transfer-of-the-same-account-of-new-version).

### Custom execution roles

Use custom roles to scope access to particular Logstores or write across accounts.

| Role | Permissions and trust |
| --- | --- |
| Source reader | Grant the source read and consumer-group actions on the source Logstore and its subresources. Trust `log.aliyuncs.com`. |
| Destination writer, same account | Grant `log:Post*` on the target Logstore. Trust `log.aliyuncs.com`. |
| Destination writer, another account | Grant `log:Post*` on the target Logstore. Authorize `<source-account-id>@log.aliyuncs.com` to assume the role. Use the ARN of this role in `sinks[].roleArn`. |

The source policy uses `log:ListShards`, `log:GetCursorOrData`,
`log:ListConsumerGroup`, `log:CreateConsumerGroup`, `log:UpdateConsumerGroup`,
`log:ConsumerGroupHeartBeat`, `log:GetConsumerGroupCheckPoint` and
`log:ConsumerGroupUpdateCheckPoint`. See the policy and trust examples in
[task permissions](https://help.aliyun.com/zh/sls/data-processing-task-permission-configuration).
