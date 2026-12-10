# `reset_deleted_job` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Verify that the old job was deleted and return the workflow to Stage 2
- Parameters: `job_id:string*`<br>`region_id:string`<br>`registry_record_id:string*`<br>`confirmation_text:string`<br>`locked_language:zh-CN|en-US*`
- Safety: mutates=yes; destructive=no; confirmation=explicit; cloud_effect=read; registry_effect=write; availability=available
- Example args: `{"job_id":"j-xxx","region_id":"cn-hangzhou","registry_record_id":"local","locked_language":"zh-CN"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- Use only after the user chose rebuild and the exact Stage 4 test-passed job or Stage 5/6 formal job was deleted outside the activation-token runtime.
- In resumed or new conversations, an absent exact cloud JobId must route here while preserving the selected Registry record; never use registry_delete, registry_upsert, or a fresh Stage 1 flow.
- The command verifies that the exact cloud JobId is absent before clearing job evidence and returning the same source record to Stage 2.
- Render the first call's terminal message verbatim; only a later exact confirmation may execute next_step.continuations.confirmed.next_step with its fixed arguments plus confirmation_text, reset the record, and reopen the normal plan/cost gate. Do not read a command card or search for a reset command between those turns.
