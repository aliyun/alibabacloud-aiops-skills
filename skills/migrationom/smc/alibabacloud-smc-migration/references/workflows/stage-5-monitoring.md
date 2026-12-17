### Stage 5 — Progress Monitoring
**Goal**: Continue with either one verified persistent monitor or user-triggered bounded progress queries. SMC state interpretation belongs to code.

## 1. Setup

When `create_job` / `start_job` returns `MonitorPlan.status:"manual_query"`, do not call `prepare_monitor_plan` or any scheduler tool. Render its terminal `message` and stop. On each later explicit progress request, route to `status-query.md` and call `query_workflow_progress` once; it can reconcile ambiguous `Ready` evidence and prepare the formal gate.
The Registry keeps the requested formal interval for retries of the same job. Test runs use 120 seconds. A replacement job gets its own interval.

For scheduler mode, read this file and [cron-session-delivery.md](cron-session-delivery.md), then branch only on trusted adapter evidence: a verified SMCClaw/OpenClaw-compatible identity plus the required schema reads [claw-cron-templates.md](claw-cron-templates.md) and prefers its atomic `apply_smc_monitor` path; another verified scheduler uses portable create + exact readback; without a verified scheduler, the job command already returned `manual_query`, so do not call Cron.
This is an adapter branch, not a migration workflow branch. Resolve `region_id` from the successful job result or one exact Registry `job_id` match; never guess it.

Call `prepare_monitor_plan` through the verified launcher. Scheduler capability is resolved by the launcher adapter, not by the model:

```bash
<posix_smc_launcher> prepare_monitor_plan '{"job_id":"j-xxx","region_id":"cn-hangzhou","monitor_phase":"test_run","locked_language":"zh-CN"}'
```

It returns `contract_version:2`, localized `task_name`, code-selected `interval_seconds`, a fully substituted `scheduler_prompt`, exact `monitor_tick_invocation`, `cron_job_base`, and readback
checks. Require top-level `ok:true`. The prompt starts with the direct reply-language instruction (`Reply in English.` for English), contains the complete version-2 arguments, and has no
placeholder or SMC status matrix. The optional `trusted_runtime_identity` is compatibility-only; omit
it in normal calls, and never guess a product name. Never reconstruct or edit the launcher line. On Windows the
command has already created a non-sensitive persistent args file identified by job, phase, and SHA-256 of the complete tick arguments in the trusted
workspace. Identical retries reuse it; phase or argument changes create a separate immutable file. Conflicting content at the same path still fails. Code retains legacy and earlier files because persisted monitors may reference them; no automatic deletion or model rewrite is required for phase transitions. Never rewrite or reuse a file for another command.

Before creation, inspect exact-name matches. A prompt without `MONITOR_CONTRACT_VERSION=2` is legacy. Replace it only after readback proves the same `job_id`, conversation binding, and persisted task ID: remove or pause that exact old task first, then create and verify one version-2 task. Never ask the user which task ID to delete and never leave two concurrent monitors.

When the trusted scheduler schema exposes one atomic monitor adapter, pass the complete unchanged returned `MonitorPlan`, including `status:"success"`, as its `monitorPlan` field plus verified binding and delivery once; never pass `cron_job_base` as `monitorPlan`. Otherwise
create by copying every field in `cron_job_base` exactly, adding only the verified `sessionTarget`
and `delivery` fields, and performing exact readback. Do not omit `enabled:true` or change
`payload.lightContext:true` or `payload.toolsAllow:["exec","cron"]`.
Check native terminal self-removal support as described in the Claw template before any scheduler mutation. For a verified Dashboard transcript apply the plan’s `claw_binding_contract.bound_transcript` and verify conversation-only placement as described in the Claw template; announce from an isolated session only with exact channel and recipient. Never fall back to a non-isolated current-session turn. Then call scheduler `get` with the returned persisted ID.
Verify exact name, interval, enabled state, allowed tools, result destination, complete prompt, light-context isolation, version/reply-instruction/phase/mode markers, and both hashes under `verification`. An atomic adapter must return equivalent verified persisted evidence. An `add` response alone is not readback. On mismatch, remove the new task by its returned ID and report setup failure.

After successful readback, the scheduler adapter returns the complete localized setup `message` from
the Skill-owned `setup_output_contract`. Render it verbatim and nothing else. Do not add `WorkflowProgress`, a custom success summary, or a claim that the test run completed/formal migration started. End the turn; do not poll, wait, force a run, or call `query_job`.

## 2. Scheduled tick

The scheduled turn performs exactly this sequence:

1. Invoke only `monitor_tick` with the persisted version-2 arguments.
   Treat every earlier confirmation, pending action, and tool result as stale. After this invocation,
   require `assistant_turn_terminal:true`, `additional_launcher_operations_allowed:false`,
   `launcher_operation_budget_remaining:0`, and `message_contract.render:verbatim_terminal`;
   no second `exec` call is allowed in the scheduled turn.
2. If `next_interval_seconds` is null, return `message` without any scheduler call.
   Apply the generated `delivery_step` when present (see Claw template). With `delivery_retry_required:true`, return the full `message` and leave the monitor active for the next tick. Otherwise if `cleanup_required:true`, remove this current task by its persisted current-task ID. Treat already absent as success.
3. For ongoing monitoring only, update the current task when the interval changed and read it back.
   Registry Stage 5 makes later ticks treat the same version-2 invocation as formal monitoring.
4. Return only `message` verbatim, with nothing before or after it, after the required update or cleanup succeeds.

The first and only exec in every scheduled turn must be the exact `monitor_tick` invocation. A host-verified Claw scheduler replays equivalent arguments received within 60 seconds without a second SMC query; generic Agent behavior is unchanged. An active tick retains exclusive execution until it exits, even after 60 seconds. If its guard is unavailable, code returns a handled failure without querying SMC; do not change the scheduler from that failure. Never remove,
stop, replace, or prepare a completion report before that current tick returns
`cleanup_required:true`. When it is false, removal is a contract failure even when progress appears
near completion.
An approval request, shell/parser failure, timeout, or non-JSON exec result is not a valid
`monitor_tick` result. In that case do not call cron, remove or update the task, infer SMC state, or
invent user-facing migration status; end the scheduled turn without another tool call.

Do not call `query_job`, `query_test_run_reports`, `estimate_cost`, `prepare_completion_report`, `registry_cost_confirm`, `start_job`, or any Registry command separately. Do not interpret SMC statuses. `monitor_tick` owns the fixed `next_action` enum, Registry progression, report lookup, the `only_test` formal cost gate, interval choice, diagnosis category, and localized user copy. For `formal_cost_confirmation_required`, require `status:"confirmation_required"`, `assistant_turn_terminal:true`, and `requires_new_user_message:true`; it has already persisted the single detailed formal-start confirmation. Cleanup and exact delivery end the turn, and only a later new user confirmation may authorize start. For `finished_report_ready`, it has already executed `prepare_completion_report`, persisted `report_delivery_pending`, and returned the fixed completion report. Cleanup must occur before rendering that message for immediate-cleanup plans. A deferred plan renders first and removes the task only after a matching scheduler delivery receipt; only a later explicit receipt may complete Stage 7.

## 3. Code-owned setup output

`prepare_monitor_plan` supplies a hashed `setup_output_contract`; the scheduler adapter alone fills
the persisted task ID and verified placement fields after exact readback. Its successful
`apply_smc_monitor.message` is terminal and must be rendered verbatim. The Agent never fills,
localizes, or rebuilds the setup table.

If scheduler persistence, result placement, readback, or current-task cleanup cannot be verified,
remove the exact invalid task and stop. Do not create a waiter. Later user progress requests use
`query_workflow_progress`; scheduler failure does not alter the cloud migration or authorize a
second `create_job` / `start_job` call.

`monitor_tick.message` is the only scheduled user-output authority. Every result exhausts the
scheduled turn's launcher budget; only the listed cron cleanup/update/readback remains allowed.
It returns the fixed localized `### Migration Progress Update`, test-result, phase-transition,
pause/error, Registry-repair, or completion-report template selected by that language.
Code-generated progress bars use ASCII `#` / `-` only so Windows code pages can render the exact message.
During an active test run, code uses `DescribeReplicationJobs` only, never calls `DescribeReplicationJobDetails`, and renders localized rows for `Phase | Test run in progress` and `Progress | Running`, plus a display-only remaining time computed as `max(1, 5 - elapsed whole minutes)`; the fixed five-minute window is a UI heuristic, not an SMC API promise. Because SMC provides no sync detail for this phase, the test-run progress template omits elapsed time, current speed, and the output/product row.
Only during active formal migration (`Running` / `Waiting`) does `monitor_tick` obtain transferred/total bytes and speed from `DescribeReplicationJobDetails.progressInfo.sync`. During Syncing, code calculates remaining sync time as `(sync.total - sync.size) / sync.speed` with a credible total. A boolean `sync.total_reliable` takes priority. For older reporters, successive increases in both counts with a persistent 1 MiB gap identify a moving total. The remaining-time row then reads the localized message `Synchronizing; remaining time cannot yet be estimated`. Speed and processed bytes remain visible. The structured result retains `sync.time` as diagnostic evidence.
The business-phase row is code-owned from the exact `BusinessStatus`: each language has fixed labels. English renders `Preparing(Resource preparation)`, `Syncing(Data synchronization)`, `Processing(Image creation)`, or `Cleaning(Resource cleanup)`. The Agent never translates or rewrites these values.
When `BusinessStatus=Processing`, client data synchronization has finished and ECS snapshot-backed image creation is running. Code must ignore sync ETA/speed evidence for those two rows and render localized image-creation information. The English rows are `Estimated remaining | Image creation time cannot currently be estimated` and `Current speed | Image creation speed depends on the ECS snapshot service`. These values are owned entirely by code from the exact business status, never inferred or rewritten by the Agent.
When required detail fields are absent or invalid, the corresponding fixed placeholder remains. Do not add or recalculate elapsed time, remaining time, speed, headings, summaries, advice, separators, ETA, or emoji.
The progress template omits the elapsed-time row in every phase. Never reconstruct the template. Every error template must say
that monitor cleanup does not repair or resume the migration, ask whether the user wants an in-depth
diagnosis, and include the exact localized reply phrase that enters Stage 6 diagnosis only after a later user message.

The cloud ready state alone remains ambiguous. Code queries the latest report: `normal` and `warn` pass; `critical` fails. Warning and critical items, reasons, and recommendations are rendered by code
from the [official migration test-run item reference](https://help.aliyun.com/zh/smc/user-guide/migration-walkthrough-item-description).
