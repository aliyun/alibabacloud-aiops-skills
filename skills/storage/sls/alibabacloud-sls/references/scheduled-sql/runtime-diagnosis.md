# Diagnose Scheduled SQL runs

## Find the runtime Logstore

Run `aliyun sls logging get` for the source Project. Read `loggingProject` and the Logstore for the `scheduled_sql_alert` runtime category. [Project service-log lookup](../sls-insights/service-logs.md#discover-the-destination)

`internal-diagnostic_log` is the default Logstore name. Query the resolved storage Project, region and Logstore.

If the runtime category is absent, report it as unconfigured in Project service logs. If access is denied, report the lookup permission issue. Use `list-instances` and `get-instance` to check the run in either case.

## Read the runtime records

The `scheduled_sql_alert` topic records one outcome for each completed instance, including its status, written row count, error details, scheduled and actual start times, and scheduling delay. Filter on the task's source `project` and `job_name`. Add `instance_id` for a single run and include its finish time in the query window. [Scheduled SQL runtime fields and query filter](../sls-insights/diagnostic-logs/scheduled_sql_alert.md)

If the query returns no completion record, check the time window and current instance state. [Task and instance commands](manage-tasks.md#task-and-instance-commands)
