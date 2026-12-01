# Manage ETL jobs

## Parameters

The table uses CreateETL parameter names. Dotted paths identify nested fields
in the configuration object. See the [CreateETL request](https://help.aliyun.com/zh/sls/developer-reference/api-sls-2020-12-30-createetl).

Use a read role for the source and a write role for each destination. A complete
AccessKey pair is also accepted for either scope. See [RAM permissions](ram-policies.md).

| Parameter | Type | Required | Example | Meaning |
| --- | --- | --- | --- | --- |
| `project` | string | Yes | `example-project` | Project that owns the job and its source Logstore. |
| `name` | string | Yes | `clean-app-logs` | Job name, unique within the Project. Use 4–64 lowercase letters, digits, hyphens or underscores. Start and end with a letter or digit. |
| `displayName` | string | Yes | `Clean application logs` | Job display name. |
| `description` | string | No | `Keep application error messages` | Job description. |
| `configuration` | object | Yes | [Example configuration](#create-a-job) | Complete job configuration. |
| `configuration.lang` | string | Yes for the API | `"SPL"` | Use `SPL` for new-version jobs. The CLI supplies `SPL` when omitted. |
| `configuration.script` | string | Yes | `"* \| where level = 'ERROR'"` | [SPL script](spl.md) run on records from the source. Use `""` or `"*"` to copy the raw logs unchanged. |
| `configuration.logstore` | string | Yes | `"app-logs"` | Source Logstore in the job Project. |
| `configuration.roleArn` | string | For role auth | `"acs:ram::1234567890123456:role/aliyunlogetlrole"` | Role authorized to read the source. For same-account jobs, use the [default AliyunLogETLRole](ram-policies.md#default-execution-role). |
| `configuration.accessKeyId` | string | For AccessKey auth | `"<source-access-key-id>"` | AccessKey ID for the source. Supply with `configuration.accessKeySecret`. |
| `configuration.accessKeySecret` | string | For AccessKey auth | `"<source-access-key-secret>"` | Secret paired with the source AccessKey ID. |
| `configuration.fromTime` | integer | Yes | `0` | Start of the receipt-time window in Unix seconds. `0` starts at the earliest available source data. |
| `configuration.toTime` | integer | Yes | `0` | End of the receipt-time window in Unix seconds. `0` keeps the window open. A positive value must be greater than `fromTime`. |
| `configuration.sinks` | array of objects | Yes | [`sinks` array](#create-a-job) | One or more output destinations. |
| `configuration.sinks[].name` | string | Yes | `"errors"` | Destination identifier within the job. |
| `configuration.sinks[].project` | string | Yes | `"example-project"` | Project that owns this destination. |
| `configuration.sinks[].logstore` | string | Yes | `"app-errors"` | Destination Logstore. Use a store distinct from the source to avoid processing the output again. |
| `configuration.sinks[].endpoint` | string | No | `"cn-hangzhou-intranet.log.aliyuncs.com"` | SLS endpoint for the destination region. Check the endpoint when writing across regions. |
| `configuration.sinks[].datasets` | array of strings | Yes | `["__UNNAMED__"]` | Select at least one [output dataset](spl.md#output-datasets) produced by the script. |
| `configuration.sinks[].roleArn` | string | For role auth | `"acs:ram::1234567890123456:role/aliyunlogetlrole"` | Role authorized to write to this destination. |
| `configuration.sinks[].accessKeyId` | string | For AccessKey auth | `"<destination-access-key-id>"` | AccessKey ID for this destination. Supply with `configuration.sinks[].accessKeySecret`. |
| `configuration.sinks[].accessKeySecret` | string | For AccessKey auth | `"<destination-access-key-secret>"` | Secret paired with the destination AccessKey ID. |
| `configuration.parameters` | object | No | `{"enable.auto.commit":"true"}` | Advanced settings. Use the value format documented for each key. |

See the [configuration reference](https://help.aliyun.com/zh/sls/developer-reference/api-sls-2020-12-30-struct-etlconfiguration),
[destination fields](https://help.aliyun.com/zh/sls/developer-reference/api-sls-2020-12-30-struct-etlconfigurationsink), and
[advanced parameters](https://help.aliyun.com/zh/sls/advanced-parameter-configuration).

## Create a job

This example writes `level` and `message` from error records in `app-logs` to
`app-errors`. It includes retained source data and continues with new arrivals.
Substitute your Project, existing Logstores, role ARN and destination endpoint.
Save the `configuration` object as `etl.json`. In the CLI, `--etl` sets the
job `name`. To preview transformation results or check SPL syntax, see [Preview an ETL rule](preview.md).

```json
{
  "lang": "SPL",
  "logstore": "app-logs",
  "script": "* | where level = 'ERROR' | project level, message",
  "roleArn": "acs:ram::1234567890123456:role/aliyunlogetlrole",
  "fromTime": 0,
  "toTime": 0,
  "sinks": [
    {
      "name": "errors",
      "project": "example-project",
      "logstore": "app-errors",
      "endpoint": "cn-hangzhou-intranet.log.aliyuncs.com",
      "roleArn": "acs:ram::1234567890123456:role/aliyunlogetlrole",
      "datasets": ["__UNNAMED__"]
    }
  ]
}
```

```sh
aliyun sls etl create --project example-project --etl clean-app-logs \
  --display-name 'Clean application logs' --configuration "$(cat etl.json)"
```

Add `--cli-dry-run` to inspect the request before submission. A new job starts
automatically. For a bounded backfill, set both timestamps using the period
when SLS **received** the records. A job with a positive `toTime` reaches
`SUCCEEDED` after consuming the specified range.

## Job operations

Use `aliyun sls etl <command>` with `--project`. Supply `--etl` for operations
on one job.

| Command | Behavior |
| --- | --- |
| `list` | List jobs. Filter by source with `--logstore` or request a page with `--offset` and `--size`. |
| `get` | View settings and status. Use `--format json` to extract the configuration for an update. See [Runtime diagnosis](runtime-diagnosis.md) for job states, errors and lag. |
| `update` | Replace the job configuration. Uses the same arguments as `create` and restarts a running job to apply the change. |
| `stop` | Pause the job and save its consumption position. |
| `start` | Resume processing from the saved position. |
| `delete` | Permanently remove the job. |

For a partial edit, use the settings from `get` and submit the complete
configuration, display name and existing description if present. Preserve the
source and receipt-time window. If the response masks or omits configured
AccessKey values, use the approved credential source for the replacement request.

The console's **Re-run** operation reprocesses data from the configured
start time and can write duplicates to the same destination. See
[job management in the console](https://www.alibabacloud.com/help/en/sls/manage-data-processing-new-version-job).

## Verify results

To verify the output, query the destination around the records' `__time__` and
compare the written fields with the expected results. A backfill can write
records with their original historical timestamps. See [Logstore query
execution](../query/query-execution.md#logstore) and [output checks](troubleshooting.md).
