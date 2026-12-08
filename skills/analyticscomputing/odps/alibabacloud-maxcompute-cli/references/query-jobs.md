# SQL, results, and job diagnosis

## Submit and resume

When the user requests cost or a plan, use `query cost` or `query explain` and return `data.analysis`. A cost field of `null` means the estimate is unavailable. Reuse the confirmed SQL, preceding `SET` statements, and execution project. Estimate wide scans first. Apply `--cost-check` when the user provides a cost cap.

After authenticating and setting a default project that permits SQL, run either example. Use `maxc` as the prefix for a standalone installation. Both examples use constant SQL and require only access to the execution project.

```bash
aliyun maxc query cost "SELECT 1 AS ok" --json
```

```bash
aliyun maxc query "SELECT 1 AS ok" --wait 0 --json
```

Use `--file` for an existing SQL file and `--project` for an explicitly confirmed project. Use the same session identifier for cloud calls in an agent session. [Session identifier format](bootstrap-auth.md#session-identifier)

For async submission, choose one of `query --wait 0` and `job submit`. Select `--mcqa` (v1), `--maxqa` (v2), or `--no-mcqa` as appropriate to the verified settings. Use the quota confirmed by the user or the selected configuration.

| Observation | Action |
| --- | --- |
| Top-level `status=pending` or wait timeout | Retain the project and complete `metadata.job_id`. MCQA v1 IDs can contain `@`. Check the individual query with `job status` or resume waiting with `job wait`. Use `--timeout` to bound waiting. |
| `job wait` succeeds with `data.result` | Use that result, including an empty successful result. |
| Missing result, additional pages, or a specific export format | Call `job result` for the same project and ID. Pass `data.pagination.next_cursor` unchanged to `--cursor`. Use `--max-rows` to limit the read. |
| The job completes and the result read fails | Report execution and result retrieval separately. Retry the original job and page as appropriate to the error. Distinguish connection, job wait, and reader timeouts. `result_read_timeout` bounds each result-read request. |

`job wait --stream` emits buffered lifecycle JSONL at the end of the wait. Read its last record for the outcome. Cancellation is a separate remote action for the specifically authorized job ID.

## Diagnose an existing job

Use `job diagnose` for regular status and failure summaries. Use `job task-detail` for operator metrics and `job task-summary` for server-side summaries. Treat SQLRT session-level summaries as session evidence. For worker logs, get `log_id` from `job workers` and limit `job worker-log` with `--size`.

For Gateway diagnosis with progress reporting, use `job diagnose --stream` on MaxC 0.9.9 or later, with the original ID and `--project`. The flag selects the MCP Gateway path with the current MaxCompute identity. Model-based diagnosis can use MaxAgent Credits.

Read stdout as one JSON record per line. `type=progress` can include `phase`, `progress`, `total`, `message`, and `run_id`. Use the terminal `type=result` or `type=error` and its envelope for the outcome. Read `data.diagnosis.job.status` for the job state and `data.diagnosis.answer.status` and `missing_evidence` for diagnostic completeness.

The 0.9.9 Gateway connection can deliver progress in a batch or close during a long request. If the stream ends after progress with no terminal record, report an incomplete diagnosis and retain the available evidence. Include the original project and full job ID in the diagnosis summary when returning it to the requester. Within scope, use regular status or diagnosis for the same job. Check the error and existing progress before any authorized retry that may use credits.
