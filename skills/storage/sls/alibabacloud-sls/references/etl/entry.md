# Data transformation (ETL)

New-version data transformation consumes raw logs from a source Logstore,
applies SPL, and writes the results to one or more destinations. It supports
continuous processing and bounded backfills by log receipt time.

| Scenario | Reference |
| --- | --- |
| Create, inspect, update, start, stop or delete a job | [Job management](manage-tasks.md) |
| Look up configuration fields, types and example values | [ETL parameters](manage-tasks.md#parameters) |
| Write a rule or route results to different stores | [SPL for data transformation](spl.md) |
| Test a rule on a small sample of recent logs | [Preview an ETL rule](preview.md) |
| Configure caller, source or destination permissions | [RAM permissions](ram-policies.md) |
| Inspect job status, lag and runtime errors | [Runtime diagnosis](runtime-diagnosis.md) |
| Troubleshoot API errors or missing and duplicate output | [Troubleshooting](troubleshooting.md) |

For interactive analysis, see [Query and analysis](../query/entry.md). For
recurring SQL aggregation, see [Scheduled SQL](../scheduled-sql/entry.md).
