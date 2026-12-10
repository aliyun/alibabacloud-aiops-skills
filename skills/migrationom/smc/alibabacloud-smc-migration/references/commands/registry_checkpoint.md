# `registry_checkpoint` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `registry`
- Purpose: Validate and record a workflow stage checkpoint
- Parameters: `stage:integer:1-7*`<br>`action:enter|complete|block|skip|reopen*`<br>`id:string`<br>`source_id:string`<br>`job_id:string`<br>`next_stage:integer:1-7`<br>`locked_language:zh-CN|en-US*`<br>`reason:intent_confirmed|feasibility_completed|test_run_passed|formal_migration_started|monitoring_started|job_error|user_paused|repair_succeeded|job_finished|report_delivery_pending|report_missing|registry_repair`
- Safety: mutates=yes; destructive=no; confirmation=none; cloud_effect=none; registry_effect=write; availability=available
- Example args: `{"id":"source-record-id","stage":2,"action":"complete","next_stage":3,"locked_language":"zh-CN"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only trusted-args-file security/runtime/integrity failure nonzero
