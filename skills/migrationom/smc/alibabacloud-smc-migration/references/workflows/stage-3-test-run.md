### Stage 3 — Migration Test Run
**Goal**: Select one test-run mode, create one job, and hand monitoring to Stage 5.

## 3.0 Choose Test Run Mode

This table is the **single authority** for `test_run`.

| Evidence | Mode |
|---|---|
| First/uncertain migration, compatibility risk, complex disk/boot/LVM, or shrink | `only_test` |
| User wants verification without authorizing automatic formal migration | `only_test` |
| Explicit direct-migration intent + standard supported configuration + matching full gate | `auto_running` |
| Intent or risk classification is ambiguous | `only_test` |

Omission resolves to `only_test`. Generic migration intent does not authorize `auto_running`. Compatibility wording such as “fast track” stays in the mainline and cannot authorize `auto_running` until the table and hard gate both pass. Large data volume alone never selects it.
Never call `start_job` for an `auto_running` job.

If any selected mode, disk, region, or network parameter differs from the Stage 2 cost gate, do not call `create_job` and do not use generic checkpoint/upsert/delete operations as repair. Call the single controlled rollback, which preserves identity and source analysis, invalidates the old gate, and returns the record to Stage 2:

```bash
<posix_registry_launcher> registry_reestimate '{"id":"<record_id>"}'
```

Then run one fresh estimate and confirmation. `registry_reestimate` rejects records that already have a `job_id`; an existing cloud job must be queried and continued, never recreated.

## 3.1 One confirmed creation operation

After the code-owned cost message, `only_test` requires a later exact localized reply (`confirm cost` in English). `auto_running` instead requires the exact dedicated phrase returned by code: `confirm cost and authorize automatic formal migration after test run` in English. A generic cost confirmation cannot authorize automatic formal migration; do not call `registry_cost_confirm` or `registry_checkpoint` separately or emit “cost confirmed”.

Normal path: after the accepted later reply, execute
`prepare_migration_plan.next_step.continuations.confirmed.next_step` exactly once. Copy its fixed
`registry_record_id` and `locked_language`, add the exact latest user message as
`confirmation_text`, and invoke `create_job_from_confirmed_plan` with short inline JSON on POSIX.
Do not Read this workflow or a command card, do not Write an args file, and do not copy target
parameters from `resolved_creation_parameters`. Code reloads the fingerprint-bound plan from
Registry, validates it, and delegates the original atomic `create_job`. Omit `monitoring_mode` so
the host adapter selects automatic monitoring or its safe fallback.

The complete reply must match the code-presented confirmation. Negated, quoted, or appended text is not authorization. Both creation entry points require the same unique Registry binding, stage, and cost gate. For `auto_running`, pass an explicitly requested formal reminder interval separately as `user_interval_seconds` (1–86400, effective minimum 120). Test runs stay at 120 seconds. For `only_test`, pass the interval at formal start.

Atomic recovery fallback only: if code explicitly names direct `create_job`, call it once:

```bash
# create_job_<unique_id>.json content:
{"source_id":"<resolved>","region_id":"<resolved>","system_disk_size":<resolved>,"data_disks":[<resolved>],"auto_fill_data_disks":false,"net_mode":<resolved>,"vpc_id":"<resolved>","vswitch_id":"<resolved>","instance_type":"<resolved>","test_run":"<resolved>","registry_record_id":"<resolved>","cost_confirmation_fingerprint":"<resolved>","locked_language":"<resolved>","confirmation_text":"<exact_new_user_message>"}
<posix_smc_launcher> create_job --args-file <trusted_workspace>/create_job_<unique_id>.json
```

Every `<resolved>` value comes directly from the preceding
`prepare_migration_plan.resolved_creation_parameters`. Copy it unchanged and add `confirmation_text`
and any requested interval as above in that trusted, mode-`0600`, consumed one-shot args file. Inline confirmation
JSON is rejected for direct `create_job`, and scheduled monitor turns must never create this file.
Do not parse values from the displayed cost message.

Do not pass `target_type`; the fixed target is an ECS image. Shrink usage comes only from controlled `analyze_source` or matching Registry `source_analysis`.

Missing `locked_language` fails before cloud mutation. Omitted `monitoring_mode` defaults to `auto`,
which uses a uniquely host-verified persistent scheduler when available and otherwise selects
`manual_query`; an explicit `scheduler` selection fails closed when that capability is unavailable.
Use explicit `manual_query` only when the caller disables background monitoring or trusted host
policy requires interactive checks. Do not infer or supply a runtime brand. Scheduler capability
never blocks job creation. The facade delegates `create_job`, which completes Stage 2, creates the job, consumes the
gate, persists `workflow_event:"test_running"`, and returns the selected `MonitorPlan`. Require
`Registry.status:"synced"`.
On sync failure, do **not** retry `create_job`; repair by stable IDs. Stage 3 completion is code-owned; `registry_checkpoint` cannot complete Stages 3–5.

## 3.2 Result ownership

Every `create_job.MonitorPlan` exit has `additional_launcher_operations_allowed:false` and `launcher_operation_budget_remaining:0`; do not call another SMC/Registry launcher. For `status:"manual_query"`, render `create_job.message` verbatim, stop, and use one `query_workflow_progress` only after a later user request. For scheduler mode, use only returned `MonitorPlan` with Cron. Do not call `prepare_monitor_plan` separately. After successful Cron readback, render only the scheduler adapter's code-owned setup `message` and end the turn.
`TestRunning` always returns `phase:"test_running"` and remains in progress. Do not add a `WorkflowProgress` line or claim the test passed/formal migration started until `formal_cost_confirmation_required` or other authoritative report evidence advances Registry; the localized `[v Migration test run]` marker is forbidden before then.

After `Ready`, call `query_test_run_reports` once. Code owns the completion decision: the job must
be `Ready`, a report must exist, and the report-level
`TestResult` must be `normal` or `warn`. `normal` passes, `warn` passes with warnings, and
`critical` fails; a missing or unknown result cannot advance the workflow. Code must count all `ReportItems` by exact `Status`, map warning/critical items to fixed reasons and recommendations from
the [official migration test-run item reference](https://help.aliyun.com/zh/smc/user-guide/migration-walkthrough-item-description),
and renders those details without model interpretation. The command returns
`LatestPerformanceAnalysis`, persists the cross-session baseline, and only for `normal` / `warn`
persists `workflow_event:"test_passed"`.

For `only_test`, require `WorkflowProgress.test_run_completed:true`,
`Registry.status:"synced"`, and `Registry.workflow_stage:4`; then Stage 4 is the sole next
operation. For `auto_running`, formal-start evidence records Stage 4 in `skipped_stages` and enters
Stage 5. Errors enter Stage 6 with the interrupted stage in `return_stage`.

Performance evidence is part of the code-owned test-run result returned by `monitor_tick` or
`query_workflow_progress`. Do not render a second performance template or fill metrics in model
prose. A direct report query must reuse the same code renderer before becoming user-visible.

Use `PerformanceAnalysis.cost_estimate_inputs` for Stage 4. Iperf measures network performance during the test run. It cannot establish the average speed of formal migration. Use the reported value directly. If the cross-session baseline did not persist,
repair Registry before advancing.

Select one progress line only after authoritative pass evidence:

Use the progress line for `locked_language`. The [Chinese progress lines](../../assets/stage-progress.zh-CN.txt) are indexed by stage. English example:
```text
Current progress: [v Intent confirmed] [v Feasibility analysis] [v Migration test run] [> Formal migration] [ Progress monitoring] [ Completion report]
```
