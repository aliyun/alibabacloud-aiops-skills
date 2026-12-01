# Scheduled SQL troubleshooting

## Status and runtime logs

For the runtime Logstore, completed-run outcomes, errors and scheduling delays, see [Runtime diagnosis](runtime-diagnosis.md).

## Common symptoms

| Symptom | What to check |
| --- | --- |
| No instance in the expected range | Check the task's enabled state, start and end times, interval or Cron time zone. [List instances](manage-tasks.md#task-and-instance-commands) around the expected **scheduled time** with both range endpoints and no state filter. |
| Instance failed | Read the instance error and summary. For a SQL error, run the script on the source for the instance's window. For a destination error, verify the destination Project, region endpoint, store and output mapping. For access errors, identify the [role for the failing operation](ram-policies.md). |
| Instance succeeded but no result is visible | For Logstore output, query around the `__time__` returned by the SQL. `SELECT *` preserves the source log time. If the result omits `__time__`, it uses the window start: a catch-up run that just finished can write records dated in its historical SQL window. Query that window in the destination. For metric output, check the time column, metric name and labels. Compare the source query for the same window. |
| Count is lower than expected | If the same window returns more records later, check when the source data was indexed. Where available, subtract the event time (`__time__`) from the receive time (`__tag__:__receive_time__`) to estimate arrival delay. Allow for late data with `schedule.delay` or shift [both window boundaries](time-expressions.md#common-windows) earlier. For partial SQL results, set `configuration.forceComplete` to `true` to retry within the instance's retry and runtime limits. |
| Records appear more than once | Check `configuration.usingExactlyOnce`. When enabled, retries of the same instance do not duplicate its output. For records from different instances, check whether their SQL windows overlap. |
| Expected groups are missing | Compare the number of groups with the query's `LIMIT` and the [row and size limits](limits.md#sql-results). |
| Instance timed out or later runs started late | Check the [SQL timeout](limits.md#query-execution) and [instance runtime and retry limits](limits.md#instance-execution-and-writes). Later runs keep their scheduled times but may start late while catching up. On destination logs, subtract `__tag__:__schedule_time__` from `__tag__:__trigger_time__` to measure the start delay in seconds, including the configured `schedule.delay`. |

For Logstore queries, the task SQL depends on the source index configuration. Searches and SQL on the saved results use the destination index configuration.

For Logstore output, compare the rows read, rows returned by SQL and rows written in the instance summary. A `count(*)` over 10,000 source rows returns one result row. If SQL returned one row and zero were written, check the destination write error.

For failure or delay notifications, see [Alerting](../alerting/entry.md).

See the [Scheduled SQL FAQ](https://help.aliyun.com/zh/sls/scheduledsql-faq) for examples of late arrivals, execution delays and result timestamps.
