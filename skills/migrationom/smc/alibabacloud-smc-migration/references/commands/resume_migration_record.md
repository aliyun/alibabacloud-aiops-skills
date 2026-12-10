# `resume_migration_record` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Use the Registry resume stage to determine the next migration step
- Parameters: `registry_record_id:string*`<br>`locked_language:zh-CN|en-US*`
- Safety: mutates=yes; destructive=no; confirmation=none; cloud_effect=read; registry_effect=write; availability=available
- Example args: `{"registry_record_id":"migration-local-cn-shanghai-example","locked_language":"zh-CN"}`
- Success: top-level ok=true; delegates the existing seven-stage command; code-owned terminal message; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- Call only when inspect_migration_context returns this exact command for a selected unfinished Stage 3-7 record. Copy next_step.arguments unchanged; do not read workflow, command-reference, command cards, directories, or Registry lists first.
- The command loads the exact Registry record, validates resume_stage, job_id, and persisted target region, then delegates one existing query_workflow_progress decision. It does not create another migration state machine or bypass any confirmation gate.
- If the same job has one incomplete shadow record, code selects only the unique Stage 3-7 record with matching persisted region and valid test_run_mode; multiple complete candidates still fail closed without merging or deleting records.
- Every result is terminal for the current assistant turn. Render message verbatim and stop; never call list_jobs, registry_list, estimate_cost, registry_sync, reset_deleted_job, or a raw shell search afterward unless a later code-owned next_step names a registered command.
