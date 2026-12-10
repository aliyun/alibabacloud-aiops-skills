### Claw Scheduler Adapter

Use this mapping only when trusted tool metadata identifies exactly `smcclaw` or `openclaw` and the callable scheduler schema supports persistent add, get, update, and remove operations with name, recurring interval, prompt payload, execution binding, result delivery, and enabled state. Otherwise use the portable contract; a name containing “claw” is not proof.
Map the `prepare_monitor_plan` result without changing its business fields:

| Intent | Execution binding | Result placement |
|---|---|---|
| verified external message | isolated scheduled context | one resolved live outbound target |
| verified visible transcript | exact current conversation | transcript only; no outbound send |
| user-requested history only | isolated scheduled context | run history only |
Creation must prefer one trusted atomic monitor adapter when its scheduler schema exposes that operation: set its `monitorPlan` field to the complete unchanged returned `MonitorPlan`, including `status:"success"`, plus exact `sessionTarget` and `delivery` once, and use its verified persisted result. Never set `monitorPlan` to `cron_job_base`. Otherwise copy `cron_job_base` exactly as the fallback scheduler `job`, add only `sessionTarget` and `delivery`, submit `{"action":"add","job":<result>}`, and perform exact readback. The base already contains exact name/schedule/prompt, `enabled:true`, `payload.lightContext:true`, and `payload.toolsAllow:["exec","cron"]`; omission, disabling light context, or a broader tool set is invalid.
For an SMCClaw Dashboard transcript, use exactly `sessionTarget:"current"` with `delivery:{"mode":"none"}` and the resolved caller session. Use `sessionTarget:"isolated"` with `delivery.mode:"announce"` only when exact non-`last` `channel` and exact `to` are already resolved; never try announce with either field omitted. Isolated `delivery.mode:"none"` is history-only and requires an explicit user request. Do not manually add destination identifiers when the trusted adapter owns live-target resolution.
On the non-atomic fallback, immediately call `{"action":"get","jobId":"<returned persisted ID>"}`. Compare the persisted fields and hashes from `verification`, including `payload.lightContext:true`; `add` output, a compact list row, or a claim that defaults were applied is not readback. The atomic adapter must provide equivalent verified persisted evidence. Remove the new task and fail closed if light context or routing changed. After verification, the adapter fills the hashed Skill-owned `setup_output_contract` and returns its terminal `message`; the model must not fill any setup field.

For `formal_started_reschedule`, update that same persisted task to
`next_interval_seconds`, then read it back. Keep the version-2 invocation and the persistent
Windows args file unchanged; `monitor_tick` uses Registry Stage 5 as the durable formal-phase
authority on later ticks. Never create a second monitor.

For `cleanup_required:true`, remove the current task by its persisted current-task ID before
returning `message` verbatim with nothing before or after it; an already-absent result succeeds.
Do not execute another SMC/Registry launcher operation after `monitor_tick`, including stale
confirmation, start, report, or repair actions from earlier context. On creation, update, readback, binding, or
delivery mismatch, remove that exact task and use the Stage 5 failure output. Never force a run or
poll after verified creation.
