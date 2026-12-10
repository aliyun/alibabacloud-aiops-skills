# `prepare_completion_report` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Verify the terminal state, collect evidence, save the pending-delivery checkpoint, and generate the localized report
- Parameters: `job_id:string*`<br>`region_id:string`<br>`locked_language:zh-CN|en-US*`
- Safety: mutates=yes; destructive=no; confirmation=none; cloud_effect=read; registry_effect=write; availability=available
- Example args: `{"job_id":"j-xxx","region_id":"cn-hangzhou","locked_language":"zh-CN"}`
- Success: top-level ok=true; report_ready=true; fixed next_action; cleanup_required=true; localized complete message; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- Use only when the exact Migration Registry record has resume_stage:5 from finished monitoring or resume_stage:7 for pending report delivery.
- A record with resume_stage:null is workflow-complete: the command returns code-owned WORKFLOW_ALREADY_COMPLETED before any cloud or report query. Render message verbatim and stop; only an explicit report_missing reopen restores resume_stage:7.
