# Diagnose ETL job execution

## Find the runtime Logstore

Run `aliyun sls logging get` for the source Project. Read `loggingProject` and the Logstore in the ETL task runtime category, such as `etl_alert`. [Project service-log lookup](../sls-insights/service-logs.md#discover-the-destination)

`internal-diagnostic_log` is the default Logstore name. Query the resolved storage Project, region and Logstore.

If the runtime category is absent, report it as unconfigured in Project service logs. If access is denied, report the lookup permission issue. Use `aliyun sls etl get` to check the job state in either case.

## Read the runtime records

The `etl_metrics` topic records connector progress, processed and failed event counts, lag and runtime errors. Filter on the job's source `project` and `job_name` over the incident interval. Records are reported once per minute while the source has data. [ETL runtime fields and query filter](../sls-insights/diagnostic-logs/etl_metrics.md)

Read `action` in `_etl_:connector_meta` to identify the stage. Compare metrics over the same time window:

| Stage | Diagnostic signals |
| --- | --- |
| `ingest` — read from the source | Inspect read counts, per-shard lag and errors. If reads stall, compare source arrivals with the configured receipt-time window and check errors for the affected shard. |
| `deliver` — write to a destination | Inspect successful writes, failures and errors for the affected sink. If reads advance while writes stay low, check write failures and rate limits, then verify that the SPL rule emits records to the selected dataset. |

For an empty result, check the resolved Logstore, time window, runtime logging and source activity. Read the current job status with `aliyun sls etl get`. [Job commands](manage-tasks.md#job-operations) · [SPL preview](preview.md) · [Job monitoring](https://help.aliyun.com/zh/sls/observation-and-monitoring-data-processing-new-edition-job)
