# `query_workflow_progress` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Determine current progress and the next step in one call without a persistent scheduler
- Parameters: `job_id:string*`<br>`region_id:string`<br>`locked_language:zh-CN|en-US*`
- Safety: mutates=yes; destructive=no; confirmation=none; cloud_effect=read; registry_effect=write; availability=available
- Example args: `{"job_id":"j-xxx","region_id":"cn-hangzhou","locked_language":"zh-CN"}`
- Success: top-level ok=true; code-owned terminal message; no scheduler work; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- Use for an exact-job progress request when no verified persistent scheduler is active. Omit region_id unless already verified: code resolves the exact Registry job_id match internally. Do not run a separate registry_list to obtain it; the complete decision takes one launcher operation.
- A completed Stage 7 record with resume_stage:null uses a read-only live query, returns current Status/Progress/RegionId/ImageId, and preserves Registry. It never reopens Stage 7, prepares a report, or runs scheduler cleanup. Missing ImageId remains uncaptured; API errors stop as query failures.
- It may reconcile an ambiguous Ready state with test-run reports, persist cloud-owned Registry progress, and prepare the formal-start cost gate, but it never starts a migration or creates/updates/removes a scheduler task.
- Every result is terminal for the current assistant turn. Render `message` verbatim with nothing before or after it; never call `query_job`, `query_test_run_reports`, or another launcher operation in the same turn.
- When `requires_new_user_message:true`, only a later new user message may authorize formal migration.
