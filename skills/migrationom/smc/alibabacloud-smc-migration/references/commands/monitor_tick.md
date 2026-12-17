# `monitor_tick` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Run one monitoring check and return the action, interval, cleanup flag, and message
- Parameters: `contract_version:integer:2*`<br>`job_id:string*`<br>`region_id:string`<br>`monitor_phase:test_run|formal*`<br>`locked_language:zh-CN|en-US*`<br>`user_interval_seconds:integer`<br>`delivery_instance:string`
- Safety: mutates=yes; destructive=no; confirmation=none; cloud_effect=read; registry_effect=write; availability=available
- Example args: `{"contract_version":2,"job_id":"j-xxx","region_id":"cn-hangzhou","monitor_phase":"test_run","locked_language":"zh-CN"}`
- Success: top-level ok=true; fixed next_action; next_interval_seconds; cleanup_required; message; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- When next_interval_seconds is null, another tick owns the decision. Return message without calling the scheduler.
- Active equivalent ticks retain exclusive ownership until exit, independently of the 60-second completed-result cache. Guard failures never execute an unprotected tick. A host-verified Claw scheduler replays the first code-owned result for equivalent arguments within 60 seconds, so an accidental duplicate launcher call sends no second SMC query. Generic Agent behavior is unchanged.
- Every result sets `assistant_turn_terminal:true`, `additional_launcher_operations_allowed:false`, `launcher_operation_budget_remaining:0`, and `message_contract.render:verbatim_terminal`; never use exec again in that scheduled turn.
- Perform only the listed scheduler operations. Return `message` verbatim. For a deferred monitor, `announce` returns it immediately; `verify` follows the plan’s current-job receipt check and silent cleanup.
- `requires_new_user_message:true` rejects every prior or scheduled-task message as formal-start authorization.
