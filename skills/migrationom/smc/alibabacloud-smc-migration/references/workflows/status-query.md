## Workflow: One-Shot Status Query

Trigger phrases: how's the migration going / check progress / task status / query task / list tasks.

**Scope**: Perform one bounded task-list or exact-task query decision, render one code-owned
response, and stop. This workflow never schedules, polls, waits in the background, starts formal
migration, or executes a returned diagnostic route.

For migration history, use Migration Registry instead of this task-progress workflow.

A user report that progress has remained unchanged across repeated observations (for example,
"stuck" or "not moving") is a troubleshooting request even when no error code is visible. Route it
to Stage 6; do not reinterpret repeated cloud snapshots as proof that the source client is healthy.

## Choose one query

List only when requested:

```bash
<posix_smc_launcher> list_jobs '{"source_id":"s-xxx","region_id":"cn-hangzhou","locked_language":"zh-CN"}'
<posix_smc_launcher> list_jobs '{"region_id":"cn-hangzhou","locked_language":"zh-CN"}'
<posix_smc_launcher> list_jobs '{"status":"Running","region_id":"cn-hangzhou","locked_language":"zh-CN"}'
```

- Pass `source_id` when the user selected a source.
- List all jobs only after an explicit all-tasks request.
- Target region is mandatory for a list.
- Use `Running` for formal migration in progress and `TestRunning` for a test run in progress.
  Omit `status` for all states. Unsupported values return `INVALID_JOB_STATUS` before any cloud
  query; render the code-owned parameter error, never an empty-list interpretation.

For one exact job with no verified persistent monitor, call `query_workflow_progress`
once. Pass `region_id` only if already verified; otherwise omit it. Code resolves
the exact Registry `job_id` match internally. If no unique region is available,
`JOB_REGION_REQUIRED` asks the user for the target region and ends the turn without a cloud query.
Do not issue a separate `registry_list` or infer a region. This is the interactive
workflow query, not the raw cloud-state query:

```bash
<posix_smc_launcher> query_workflow_progress '{"job_id":"j-xxx","region_id":"cn-hangzhou","locked_language":"zh-CN"}'
```

Pass the conversation's literal `locked_language`. Do not issue a second launcher operation in the
same workflow.

If a verified persistent monitor is already active, do not run a parallel interactive decision;
keep its persisted task identity and route ongoing updates to `stage_5_monitoring`.

## Exact-job fixed status query output contract

The operation owns the complete localized response. Require
`assistant_turn_terminal:true`, `additional_launcher_operations_allowed:false`,
`launcher_operation_budget_remaining:0`, and `message_contract.render:"verbatim_terminal"`.
Make the complete Assistant output equal returned `message` byte-for-byte, then end the turn.

- `Ready` is ambiguous cloud state, never proof that the test run has not started. The operation
  reconciles it with the latest test-run report and Registry checkpoint internally. Completion
  requires `Ready`, an existing report, and report-level `TestResult` `normal` or
  `warn`; `critical` is a failed test run. Code renders warning/critical item reasons and
  recommendations from the official migration test-run item mapping.
- When an `only_test` run has passed, the same operation persists the cloud-evidence transition and
  returns the single detailed formal-start cost confirmation. A later new user message is required
  to authorize formal migration.
- When the test-run report is not yet available, the response stays conservative and tells the user
  the current state without inventing queueing, client-offline, elapsed-time, ETA, or speed claims.
- The cloud business phase and Registry checkpoint answer different questions; do not replace one with the other or infer `resume_stage` from `Status`.
- For a completed Stage 7 record (`resume_stage:null`), the same command performs
  a read-only cloud query and returns current status, progress, target region and
  ImageId. It does not write Registry, prepare a report, reopen Stage 7 or schedule
  anything. A missing ImageId stays uncaptured; API failure is a terminal query
  error, not a report-recovery request.
- A job absent from local Registry also uses this read-only cloud query when its target region
  is supplied. This supports historical tasks queried from a new machine without importing or
  creating a local workflow. Invalid or ambiguous existing records still require repair;
  scheduled monitoring still requires a valid local identity.

### Completed-record query template

Owner: `code`; renderer: `_render_completed_job_query_message`. The fixed title
is the localized `### Migration Progress Query Result`, followed by one
two-column table in this order: JobId, current Status, Progress, RegionId, ImageId.
Every value comes from the current cloud response; missing values are
the localized `Not captured` placeholder. A final code-owned source note states that existing
records were preserved and no report was reopened or job created/started.
Render the returned message verbatim; no model-filled fields or confirmation.

## Code-owned task-list output

`list_jobs` returns the complete localized terminal `message`. It owns row selection, field order,
missing values, empty results, and the next instruction. Render it verbatim and stop; never fill or
rebuild the table from `jobs`.

The command owns bounded pagination and exact source/status filtering. `page_size` controls each
API request, not the total result limit. It checks up to 100 pages and withholds partial rows when
scope or completeness cannot be verified (`JOB_LIST_INCOMPLETE`). This error is not an empty
list. Render its code-owned terminal message; do not add pagination calls or infer no jobs.

The code renderer owns the localized title, JobId, SourceId, status, progress, target region,
missing-value policy, data-source label and next instruction. The workflow contains no second copy
of that dynamic table.

## Route-only result

- Ordinary nonterminal state → end after the returned message.
- A returned formal-start confirmation → wait for a later new user message.
- Error/test failure → `next_route:"stage_6_diagnosis"` and end.
- User separately requests ongoing updates and a verified scheduler exists →
  `next_route:"stage_5_monitoring"` and end.
- Without a verified scheduler, continue using this one-shot query whenever the user asks.

Never execute the returned route inside this one-shot workflow.
