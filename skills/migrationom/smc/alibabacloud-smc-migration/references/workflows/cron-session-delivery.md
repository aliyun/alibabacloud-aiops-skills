### Scheduler Session and Delivery Contract
This portable adapter contract owns scheduling and delivery only; it never interprets SMC state. Before creating a monitor, read Stage 5 and require:

- persistent recurring tasks, exact prompt/name/interval, readback, current-task update, and
  idempotent removal by persisted ID;
- one verified result placement: the exact bound transcript, one complete live outbound target,
  or run history only when the user explicitly requests no notification;
- safe interval update with readback and duplicate prevention.
Do not infer a conversation or destination from owner, provider name, route metadata, recent,
default, or last-used state. Outbound mode requires every live destination dimension and exactly
one platform delivery; the scheduled task returns text and sends no second message. Bound
transcript mode requires proof that results are visible there without sending externally, using the verified host’s transcript binding.
Creation is fail-closed: find exact-name matches, apply the version-2 legacy replacement order from
`prepare_monitor_plan`, create once, then re-read the persisted task. Verify the plan's
`verification` object plus binding and result placement. On mismatch, remove the exact returned
task ID and report in the user's language that automatic monitoring was not enabled.
The returned `cron_job_base` is the scheduler payload authority. When the trusted scheduler schema
exposes one atomic monitor adapter, pass the complete unchanged plan plus verified execution
binding and delivery fields once and use its verified persisted result. Otherwise copy
`cron_job_base` unchanged, add only those verified fields, and require exact readback. Never
rebuild the monitor invocation, remove `payload.lightContext:true`, widen `payload.toolsAllow`,
omit `enabled:true`, or treat `add` as verification. A bound transcript is valid only when the
scheduled turn is context-isolated; missing or false light context is a routing failure, so remove
that exact task and fail closed instead of inheriting pending chat intent.

During a tick, run only the prompt returned by `prepare_monitor_plan`; prior confirmations,
pending actions, and tool results are stale. The exact `monitor_tick` invocation is the only exec
operation allowed. If `next_interval_seconds` is null, return `message` without a scheduler call.
Follow the verified adapter’s deferred receipt check when present. Otherwise when `cleanup_required:true`, remove the current task by its persisted current-task ID before returning `message`. Never ask for a task ID. For ongoing monitoring only, apply a changed `next_interval_seconds` to the same task with readback.
Return `message` verbatim with nothing before or after it. Already absent is success. A successful query with failed delivery is a delivery failure, not an
SMC query failure; clean up the invalid monitor.

After verified creation, return the scheduler adapter's code-owned terminal `message` and end the
creator turn. Its persisted task ID, placement and delivery verification come from real readback;
the model fills no setup fields. No manual poll, delayed process, sleep, forced run, or waiter is
allowed.
