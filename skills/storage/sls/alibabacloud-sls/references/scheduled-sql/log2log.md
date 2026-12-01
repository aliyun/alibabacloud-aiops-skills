# Logstore to Logstore (`log2log`)

Write each SQL result row as a log in a separate destination Logstore. Select the fields to keep, filter source events, or aggregate them into summary records.

| Field | JSON type | Example value | Meaning |
| --- | --- | --- | --- |
| `configuration.dataFormat` | string | `"log2log"` | Selects this output mode. |
| `configuration.script` | string | `"* \| SELECT count(*) AS requests"` | Query evaluated for each instance. |

A window containing 27 records produces one log with `requests=27`. If the SQL returns `__time__`, SLS uses it as the destination log time. Otherwise the log time is the window start. This mode needs no metric mapping.

To verify a run, search the destination around its result time and match the task and instance tags. See the [complete request and verification example](manage-tasks.md).

See [Logstore to Logstore in Scheduled SQL](https://help.aliyun.com/zh/sls/logstore-import-logstore).
