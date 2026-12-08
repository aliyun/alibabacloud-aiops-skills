# Responses, pagination, and recovery

Regular `--json` responses have an envelope. Read top-level `status` (`success`, `pending`, or `failure`) and extract the applicable project, job ID, or request ID from `metadata`. Use nested fields for job, semantic draft, or other service state. Report missing required fields or unrecognized states as observed.

| Task | Evidence to return |
| --- | --- |
| Query result page | `data.result.rows`, `returned_rows`, and `data.pagination` |
| Cost or execution plan | `data.analysis` |
| Table schema or sample | `data.table`, `data.sample`, or `data.profile` |
| File | The output path, row count, truncation flag, and the verified file |
| Failed operation | `error.code`, `error.suggestion`, `error.recovery_steps`, and the available `metadata.request_id` |

Reuse page cursors verbatim with the original query scope or job ID. A page's row count covers its own rows. Report unknown totals and partial results when `has_more=true`. Label `raw_task_result` as raw task output.

For CSV, NDJSON, and job JSONL, check the current command contract. Interpret progress and terminal job state separately. [Job diagnosis stream](query-jobs.md#diagnose-an-existing-job)

## Recovery

- Inspect `agent_hints.actions` and warnings. Replace placeholders with verified values and review the effect and confirmation requirements before using a suggested action.
- For permission, namespace, or partition problems, check the exact object. Perform online checks within the user's scope. After a transient connection or quota error, bound retries and preserve the authorized identity, project, and quota.
- For a read error, retry the same object and page when appropriate. For an uncertain submission, upload, publication, or other write, inspect the original job or target first. When local file output fails, report remote execution and local output separately.
