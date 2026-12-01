# Manage Scheduled SQL tasks

This example counts records in `app-logs` every five minutes and writes one row per window to `request-summary`. Use distinct source and destination stores to avoid feeding results back into the query.

## Task configuration

Save the example as `request.json` with your Project, stores, destination endpoint and role ARNs. Replace `"FROM_TIME"` (including the quotes) with a Unix timestamp in seconds.

```json
{
  "name": "sql-requests",
  "displayName": "Five-minute request count",
  "configuration": {
    "sourceLogstore": "app-logs",
    "script": "* | SELECT count(*) AS requests",
    "sqlType": "searchQuery",
    "resourcePool": "enhanced",
    "roleArn": "acs:ram::1234567890123456:role/aliyunlogetlrole",
    "destProject": "example-project",
    "destEndpoint": "cn-hangzhou-intranet.log.aliyuncs.com",
    "destLogstore": "request-summary",
    "destRoleArn": "acs:ram::1234567890123456:role/aliyunlogetlrole",
    "dataFormat": "log2log",
    "fromTime": "FROM_TIME",
    "toTime": 0,
    "fromTimeExpr": "@m-5m",
    "toTimeExpr": "@m",
    "maxRunTimeInSeconds": 600,
    "maxRetries": 3
  },
  "schedule": {"type": "FixedRate", "interval": "5m", "delay": 30}
}
```

### Request fields

| Field | JSON type | Example value | Meaning |
| --- | --- | --- | --- |
| `name` | string | `"sql-requests"` | Task name within the Project. Use this value for `--scheduled-sql` in later commands. |
| `displayName` | string | `"Five-minute request count"` | Display label for the task. |
| `description` | string | `"Request count per five-minute window"` | Optional task description. |
| `configuration.sourceLogstore` | string | `"app-logs"` | Source Logstore or MetricStore in the Project selected by `--project`. |
| `configuration.script` | string | `"* \| SELECT count(*) AS requests"` | Query to run for each data window. |
| `configuration.sqlType` | string | `"searchQuery"` | Use `searchQuery` for SLS search followed by SQL, or `standard` for SQL that names its tables in `FROM` or `JOIN`. |
| `configuration.resourcePool` | string | `"enhanced"` | Set to `enhanced`. Scheduled SQL requires [dedicated SQL compute](limits.md#query-execution). |
| `configuration.destProject` | string | `"example-project"` | Project that owns the destination store. |
| `configuration.destEndpoint` | string | `"cn-hangzhou-intranet.log.aliyuncs.com"` | SLS endpoint for the destination Project's region. |
| `configuration.destLogstore` | string | `"request-summary"` | Logstore or MetricStore that receives the results. |
| `configuration.dataFormat` | string | `"log2log"` | Choose [log2log](log2log.md), [log2metric](log2metric.md) or [metric2metric](metric2metric.md). |
| `configuration.parameters` | object (string values) | `{"metricKeys":"[\"requests\"]"}` | Mode-specific output settings. See [log-to-metric column mapping](log2metric.md) or [derived metric settings](metric2metric.md). |
| `configuration.roleArn` | string | `"acs:ram::1234567890123456:role/aliyunlogetlrole"` | ARN of the role SLS assumes to query the source. |
| `configuration.destRoleArn` | string | `"acs:ram::1234567890123456:role/aliyunlogetlrole"` | ARN of the role SLS assumes to write results to the destination. |
| `configuration.fromTime` | integer | `1795737600` | Schedule start in Unix seconds. A historical start can trigger catch-up runs. |
| `configuration.toTime` | integer | `0` | Schedule end in Unix seconds. Set to `0` for an open-ended schedule. |
| `configuration.fromTimeExpr` | string | `"@m-5m"` | Inclusive start of the SQL data window, relative to the instance's scheduled time. See [time expressions](time-expressions.md). |
| `configuration.toTimeExpr` | string | `"@m"` | Exclusive end of the SQL data window, relative to the instance's scheduled time. |
| `configuration.maxRetries` | integer | `3` | Maximum number of retries per instance. |
| `configuration.forceComplete` | boolean | `true` | Require a complete SQL result. A partial result can be retried within the instance's retry and runtime limits. |
| `configuration.usingExactlyOnce` | boolean | `true` | Enable exactly-once writes to prevent duplicate output when the same instance retries. |
| `configuration.maxRunTimeInSeconds` | integer | `600` | Maximum runtime per instance in seconds, including retries. |
| `schedule.type` | string | `"FixedRate"` | Use `FixedRate` for a fixed interval or `Cron` for a calendar schedule. |
| `schedule.interval` | string | `"5m"` | Required for `FixedRate`. For example, `5m` runs every five minutes. |
| `schedule.cronExpression` | string | `"0 0 * * *"` | Five-field expression required for `Cron`. |
| `schedule.timeZone` | string | `"+0800"` | UTC offset for the Cron schedule, such as `+0800`. |
| `schedule.delay` | integer | `30` | Seconds to wait after the scheduled time before execution. |

For same-account default permissions, use the ARN of [AliyunLogETLRole](ram-policies.md#default-execution-role) for both role fields. To restrict access to named stores, use [custom roles](ram-policies.md#store-scoped-custom-roles).

### Schedules and windows

The example runs every five minutes. For midnight in Shanghai, set `schedule` to `{"type":"Cron","cronExpression":"0 0 * * *","timeZone":"+0800"}`. Changing the frequency leaves the SQL window expressions unchanged.

With a five-minute interval and a window of `[@m-6m, @m-1m)`, the 12:05 instance reads [11:59, 12:04) and the 12:10 instance reads [12:04, 12:09). A 30-second delay lets the first instance start at 12:05:30 or later with the same window.

Inside SQL, `{{__TASK_SCHEDULED_TS__}}` gives the scheduled time. `{{__TASK_SQL_START_TS__}}` and `{{__TASK_SQL_END_TS__}}` give the window boundaries. All three use Unix seconds.

## Create or update a task

To preview the count, run the example's `script` against `app-logs` with `aliyun sls query` over a five-minute window containing source records.

```bash
aliyun sls scheduled-sql create --project example-project --from-file request.json
```

For an existing task, use `update --project example-project --scheduled-sql sql-requests --from-file update.json` under the same command group. Update replaces the task configuration. Copy `displayName`, `description` (if present), `configuration` and `schedule` from the current task, then edit the fields you want to change. The task name is supplied on the command line.

## Task and instance commands

Use `aliyun sls scheduled-sql <command>` with `--project`. All commands below except `list` also take the task name in `--scheduled-sql`.

| Command | Use |
| --- | --- |
| `list` | List tasks. Filter by source store with `--logstore` or page with `--offset` and `--size`. |
| `get` | Read the task configuration. Use `--format json` when preparing an update. |
| `enable` | Resume scheduling. |
| `disable` | Stop scheduling and keep the configuration. |
| `delete` | Remove the task. |
| `list-instances` | Supply `--from` and `--to` to select scheduled times in `[from, to)`. Unix timestamps are in seconds. Add `--state FAILED` to select failures. |
| `get-instance` | Supply `--instance-id` from the list to read a run's status, error and processing summary. |

For completed-run records and their Logstore location, see [Runtime diagnosis](runtime-diagnosis.md).

Manage tasks created by other features through the feature that created them.

## Optional result verification

Choose a `SUCCEEDED` run from `list-instances`. Its `scheduleTimeInMillis` is in milliseconds. For this example, set `END` to its scheduled time rounded down to the minute in Unix seconds and `START` to 300 seconds earlier. The destination record uses the window start as its log time because the SQL supplies no `__time__`.

```bash
aliyun sls query --project example-project --logstore request-summary \
  --from "$START" --to "$END" --query '__tag__:__job__: "sql-requests"'
```

The task filter selects records written by `sql-requests`. For the selected run, match `__tag__:__instance_id__` to the instance ID. Expect one record whose `requests` value matches the source count for that window, allowing for records that arrived after execution.
