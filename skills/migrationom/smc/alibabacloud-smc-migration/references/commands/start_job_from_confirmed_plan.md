# `start_job_from_confirmed_plan` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Start formal migration from a confirmed Registry plan
- Parameters: `registry_record_id:string*`<br>`confirmation_text:string*`<br>`locked_language:zh-CN|en-US*`<br>`monitoring_mode:auto|scheduler|manual_query`<br>`user_interval_seconds:integer`
- Safety: mutates=yes; destructive=no; confirmation=cost_hard_gate; cloud_effect=write; registry_effect=write; availability=available
- Example args: `{"registry_record_id":"source-record-id","confirmation_text":"confirm start","locked_language":"en-US"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- Only for an explicit reminder interval requested for this formal migration, include user_interval_seconds (1-86400, minimum effective 120). Otherwise omit it. Keep the exact confirmation separate.
- Normal Stage 4 route only: after monitor cleanup use monitor_tick.post_cleanup_next_step, or on a direct/manual estimate use estimate_cost.next_step; execute its confirmed continuation once after the accepted later reply, copy fixed arguments, and use the exact latest user message as confirmation_text.
- On POSIX, pass this minimal object as inline JSON; do not read a command card or workflow and do not write an args file. The command reconstructs the job and region from the Registry cost gate and delegates the original start_job atomically.
- If the selected record is an incomplete shadow or its formal estimate is missing/invalidated, this same command performs one bounded mainline reconciliation and returns a fresh terminal cost confirmation or recovery boundary. It never reuses the current confirmation for a newly generated estimate; render message verbatim, stop, and require the declared later new user reply.
- Omit monitoring_mode unless the caller explicitly disables background monitoring or trusted host policy requires a specific supported mode.
- The direct start_job command remains the atomic fallback and keeps its one-shot args-file confirmation contract.
