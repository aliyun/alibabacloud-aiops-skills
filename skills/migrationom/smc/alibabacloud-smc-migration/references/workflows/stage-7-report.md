### Stage 7 — Completion Report Delivery

**Goal**: Deliver the code-generated report exactly once per pending delivery, then wait for an
explicit receipt in a later user turn.

## Entry contract

For preparation and delivery: Read this workflow only when Registry has `resume_stage:7` or a valid monitor result has
`next_action:"finished_report_ready"`. A completed record with `stage:7`,
`stage_state:"completed"`, and `resume_stage:null` forbids this read; route every other record from
its exact non-null `resume_stage` instead.

Stage 7 begins only from authoritative `Finished` evidence with `Registry.status:"synced"`.
Never infer completion from progress, image fields, `Cleaning`, or elapsed time.

The monitor prepares the report before returning `finished_report_ready`. On manual resume use the exact job, target region and conversation language:

```bash
<posix_smc_launcher> prepare_completion_report '{"job_id":"j-xxx","region_id":"<region>","locked_language":"<zh-CN_or_en-US>"}'
```

The command rechecks `Finished`, compacts the latest test-run evidence, persists
`action:"block"` + `reason:"report_delivery_pending"`, and returns:

- `report_ready:true`, `Registry.stage_state:"blocked"` and `Registry.resume_stage:7`;
- `cleanup_required:true`, `next_action:"remove_current_monitor"` and the localized, complete fixed report in `message`.

Before cloud/report queries, require one exact record with `resume_stage:5` or `resume_stage:7`. Completed `resume_stage:null` returns `WORKFLOW_ALREADY_COMPLETED`; render `message` verbatim and stop.
Only explicit `report_missing` reopen below may make it eligible again.

Do not call `query_test_run_reports`, create another checkpoint, or rebuild/translate the report.

## Data-source contract

`prepare_completion_report` is the Required data sources authority:

- `Job` supplies task/result fields;
- `Source` supplies Registry-backed source identity;
- `TestRunEvidence` supplies exact evidence buckets;
- `message` is the only user-visible report.

`Job.DisplayTimes` supplies user-visible start/completion times in the current Agent runtime
timezone with an explicit UTC offset. Raw values remain canonical evidence. Never convert, infer,
or rewrite report times in model prose.

The code mechanically counts every item by exact status. Blank status becomes `unset`; unexpected
statuses remain separate. A report is passed only when every non-empty item is `normal`.
`Sync.DoNetPerf` is a benchmark, not observed average speed.

The fixed message contains exactly these localized sections: basic information, migration result,
test-run record, next steps, post-migration checklist, progress, and the receipt request. It uses
the localized `Not captured` placeholder for unavailable evidence. Do not add process analysis, performance
conclusions, cost claims, cleanup claims, congratulations, or questions around it.
Post-migration ECS pricing is separate. Do not make a price promise.

## Serialized delivery

Terminal actions are order-sensitive. On a deferred scheduled result, follow its `delivery_step`: render the prepared body first and silently clean up only after the matching scheduler receipt. Only a later explicit user receipt completes Stage 7. For immediate cleanup:

1. Call `prepare_completion_report` (or accept the already-prepared `monitor_tick` result).
2. Verify `report_delivery_pending` and `next_action:"remove_current_monitor"`.
3. Remove the current monitor by its persisted current-task ID; already absent is idempotent
   success. Cleanup must occur before report output.
4. Render exactly `message`, with output nothing before or after it, and end the turn.
5. Only a later explicit receipt may complete Stage 7.

If the turn stops before step 4, `resume_stage:7` remains authoritative and the report is rendered
again on resume. Never ask which monitor to remove.

## Download an already delivered report

Treat a download request as a new `report_export` request even while receipt is pending. Never reconstruct the file from chat. A saved snapshot for the same job and language takes precedence over a quoted copy.

On `collect_delivered_report_messages`, call the SMC launcher's `prepare_smc_request` with `request_kind:"report_export"` in the same turn. In `delivered_reports`, pass the quoted report's original Markdown to select its language. Without a quote, pass the referenced JobId or the JobIds of reports delivered in this conversation. Pass an empty list if none are visible. Code prefers the request language for a JobId alone. On `use_delivered_report_text`, pass the selected legacy report's exact visible Markdown in the same field.
On `select_report`, ask the returned question and use the chosen `report_job_id` on the same action. For TXT or plain text, keep `report_format:"txt"` across all export steps. For Markdown use `md`. When omitted, `auto` recognizes plain text requests and otherwise defaults to Markdown. Both formats preserve the same UTF-8 body.
On `attach_report`, publish `attachment.content` unchanged with `attachment.filename` using the host's downloadable-file tool. Preserve quotes, line endings and the presence or absence of a final newline. Return its clickable attachment after success. Repeated downloads use the same action.

## Receipt endpoint

The controlled completion reason is `reason:"report_delivered"`, but generic `registry_checkpoint` rejects it. When a later user explicitly confirms receipt, put only the exact new user text as `confirmation_text`, one record identity, and `locked_language` in a trusted consumed `registry_confirm_report_receipt_<unique_id>.json`, then call `registry_confirm_report_receipt`.
The args file is exactly `{"job_id":"j-xxx","locked_language":"<zh-CN_or_en-US>","confirmation_text":"<later_exact_user_receipt>"}`.

```bash
<posix_registry_launcher> registry_confirm_report_receipt --args-file <trusted_workspace>/registry_confirm_report_receipt_<unique_id>.json
```

Inline confirmation JSON, scheduled-monitor or Assistant-authored text, generic “ok”, and a pre-report receipt are invalid. The command never persists raw text.

Require `stage_state:"completed"`, `resume_stage:null`, `assistant_turn_terminal:true`, `additional_launcher_operations_allowed:false`, `launcher_operation_budget_remaining:0`, and
`message_contract.render:"verbatim_terminal"`. Render returned `message` byte-for-byte and end the
turn. Do not repeat, summarize, reconstruct, prefix, or suffix the report or add next steps. This is
the sole workflow-complete endpoint. A generic acknowledgement that does not confirm report
visibility is insufficient.

If the user says a legacy completed report was missing, first call `registry_checkpoint` with
`action:"reopen"` and `reason:"report_missing"`, then repeat preparation, current-monitor cleanup,
and exact `message` delivery. Never use legacy `reason:"report_rendered"` as proof of receipt.

If the user requests post-migration checks, enter `post-migration-verify.md` only after the report
delivery boundary; destructive cleanup remains separately confirmed.
