### Stage 4 — Formal Migration (`only_test` only)

This stage is never entered when the [Stage 3 §3.0 decision table](stage-3-test-run.md#30-choose-test-run-mode)
explicitly selected `auto_running`; that mode skips Stage 4 and never calls `start_job`.
When the Stage 3 §3.0 decision table explicitly selected `auto_running`, go directly to Stage 5.

**Goal**: Obtain one formal-start confirmation, start the existing job, then hand off to Stage 5.

## Entry gate

Require authoritative test-pass evidence:

- `WorkflowProgress.test_run_completed:true`;
- `Registry.status:"synced"` and `Registry.workflow_stage:4`;
- exact `job_id`, target region, disk/network parameters, and saved performance evidence.

An ambiguous `Ready` is insufficient. Recover with one `query_test_run_reports` call before cost
estimation. Do not delete and recreate the job.

Stage 4 authorizes only formal start. It preserves the existing job's diagnostic log upload setting (enabled by default at creation).
No source import, feasibility analysis, task recreation, or free-form confirmation belongs here.

If the exact Stage 4 job was deleted outside the activation-token runtime after its test run passed,
preserve the selected Registry record and call `reset_deleted_job`. The command accepts only the
exact `blocked` / `test_passed` / `ready` record, verifies that its cloud JobId is absent, and uses a
new explicit rebuild confirmation before returning the same source record to Stage 2. Never repair
this state through `registry_upsert`, `registry_checkpoint`, `registry_delete`, or a fresh Stage 1 flow.

## Main operation: one cost gate and start

On the normal scheduled `only_test` path, `monitor_tick` has already used the persisted report
inputs to create the formal cost gate. After current-monitor cleanup, render its detailed
`message` verbatim and end the turn. Do not first render a test-pass summary or a short
confirmation, and do not call `estimate_cost` again.

For manual progress, `query_workflow_progress` owns report and cost reconciliation; Registry resume uses
`resume_migration_record` to delegate the same decision. Do not call another launcher after either terminal result. Direct `estimate_cost` below is only a code-named atomic recovery interface:

```bash
<posix_smc_launcher> estimate_cost '{"target_region":"<region>","system_disk_gb":<size>,"actual_data_gb":<actual>,"estimated_duration_minutes":<minutes>,"duration_estimate_source":"test_run_report","test_run":"only_test","locked_language":"<zh-CN_or_en-US>","registry_record_id":"<record_id>","gate_purpose":"start_job","gate_subject_id":"<job_id>"}'
```
The launcher restores `data_disks_gb`, network IDs/mode, and instance type from the consumed Stage 2
creation-cost context and rejects missing context, caller-supplied mismatch, and reconstructed defaults.
Require `status:"confirmation_required"`, `assistant_turn_terminal:true`, `requires_new_user_message:true`, an empty `next_allowed_operations`, and `message_contract.render:"verbatim_terminal"`; top-level `ok:true` means persisted, not confirmed. Guided output omits `summary`, `details`, and `cost_message`.

**Fixed formal migration confirmation output contract**: the persisted formal cost-gate `message` from
`monitor_tick` or `estimate_cost` is the sole authority and includes the localized formal-start heading, task/evidence, cost, bandwidth,
source stability, and confirmation wording. Output it byte-for-byte with no prefix, suffix, summary,
or reconstructed price, and end the assistant turn immediately. Direct authority is
`estimate_cost.message`; both paths persist identical authority. User-facing wording describes
starting formal migration; it never exposes internal launcher command or function names such as
`start_job`. Iperf measures test-run bandwidth. Use the formal migration's own measurements for its actual average speed.

Only a new `role:user` message exactly matching an accepted formal-start confirmation in the user's language (for example, `confirm start` in English) is valid. Negated, quoted, or appended text is not authorization. The atomic fallback also requires a unique Registry binding and the same stage/cost gate.
Normal scheduled path: only after the current monitor is removed, execute
`monitor_tick.post_cleanup_next_step.continuations.confirmed.next_step` once. A direct/manual
`estimate_cost` path instead executes `next_step.continuations.confirmed.next_step`. Copy its fixed
`registry_record_id` and `locked_language`, add that new message verbatim as
`confirmation_text`, and invoke `start_job_from_confirmed_plan` with short inline JSON on POSIX.
Only if the user requested a formal reminder interval for this job, include `user_interval_seconds` (1–86400, effective minimum 120). Never append it to the confirmation text.
Do not Read this workflow or a command card and do not Write an args file. The facade reloads the job, region, language binding, and pending gate from Registry, then delegates the original atomic
`start_job`. For an incomplete shadow record or a missing/invalidated gate, the facade runs one bounded `query_workflow_progress` decision internally and returns a fresh terminal confirmation or recovery boundary.
The current confirmation is never reused for the new estimate; only another later user message may authorize start. Never pass or reconstruct `cost_confirmation_fingerprint`. Generic, scheduled-task, prior, or reconstructed text is rejected. Do not call `registry_load`, `registry_cost_confirm`, or
`prepare_monitor_plan` separately, and do not emit “confirmed” or “started” intermediate messages.

Atomic recovery fallback only: if code explicitly names direct `start_job`, copy the returned
`resolved_start_parameters`, add the new `confirmation_text` and any requested `user_interval_seconds`, and use one trusted-workspace,
mode-`0600`, consumed args file. Inline confirmation JSON remains rejected for direct `start_job`,
and a scheduled monitor turn must never create this file:

```bash
# start_job_<unique_id>.json content:
{"job_id":"j-xxx","region_id":"<region>","registry_record_id":"<record_id>","confirmation_text":"<exact_new_user_message>","locked_language":"<zh-CN_or_en-US>"}
<posix_smc_launcher> start_job --args-file <trusted_workspace>/start_job_<unique_id>.json
```

Missing `locked_language` fails before mutation. Omit `monitoring_mode` and
`trusted_runtime_identity` on the normal path; the default `auto` mode uses a uniquely host-verified
persistent scheduler when available and otherwise selects `manual_query`. Use explicit
`manual_query` only when the caller disables background monitoring or trusted host policy requires
interactive checks; do not infer or supply a runtime brand. The facade delegates `start_job`, which validates and consumes the pending confirmation, starts the job,
persists `workflow_event:"formal_started"`, completes Stage 4, enters Stage 5, and returns
`MonitorPlan`. Require
`Registry.status:"synced"`. If Registry sync fails, migration may already be running:
do not retry `start_job`; repair the record through the Registry launcher.

## Single endpoint
Every `start_job.MonitorPlan` exit has `additional_launcher_operations_allowed:false` and
`launcher_operation_budget_remaining:0`; never call another SMC/Registry launcher in this turn.
For `status:"manual_query"`, render `start_job.message` verbatim and wait for a later progress request. For scheduler mode, use
only returned `MonitorPlan` with Cron to create/read back the version-2 monitor; it calls only
`monitor_tick`. If scheduler readback fails, remove the exact invalid task and switch later progress
requests to `query_workflow_progress`; never start another waiter or retry `start_job`.

Select one progress line from `locked_language`:

Use the progress line for `locked_language`. The [Chinese progress lines](../../assets/stage-progress.zh-CN.txt) are indexed by stage. English example:
```text
Current progress: [v Intent confirmed] [v Feasibility analysis] [v Migration test run] [v Formal migration] [> Progress monitoring] [ Completion report]
```
