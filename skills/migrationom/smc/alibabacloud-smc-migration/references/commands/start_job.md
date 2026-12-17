# `start_job` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Start a job after the test run passes and the user confirms formal migration
- Parameters: `job_id:string*`<br>`region_id:string`<br>`registry_record_id:string`<br>`confirmation_text:string`<br>`locked_language:zh-CN|en-US*`<br>`trusted_runtime_identity:smcclaw|openclaw`<br>`monitoring_mode:auto|scheduler|manual_query`<br>`user_interval_seconds:integer`
- Safety: mutates=yes; destructive=no; confirmation=cost_hard_gate; cloud_effect=write; registry_effect=write; availability=available
- Example args: `{"job_id":"j-xxx","region_id":"cn-hangzhou","locked_language":"zh-CN"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- Only for an explicit reminder interval requested for this formal migration, include user_interval_seconds (1-86400, minimum effective 120). Otherwise omit it. Keep the exact confirmation separate.
- A unique Migration Registry binding and matching stage/cost gate are mandatory, including atomic recovery. No standalone mutation is permitted. Cost confirmation must exactly match the code-presented purpose-specific reply; negated, quoted, or appended text is rejected. Copy returned `resolved_start_parameters` unchanged, add the exact later new formal-start `confirmation_text`, write one trusted consumed `start_job_<unique_id>.json`, and invoke `--args-file`. Never supply or reconstruct a cost fingerprint; start_job derives it from Registry. Inline confirmation JSON is rejected. Scheduled monitor turns must never create this file. Do not preconfirm or call `prepare_monitor_plan` separately.
- A guided call requires `locked_language`; normally omit `monitoring_mode` and `trusted_runtime_identity`. The default `auto` mode selects a uniquely host-verified scheduler or safely falls back to `manual_query`. Pass `manual_query` only when the caller explicitly disables background monitoring or trusted host policy requires interactive checks; never copy it as the normal Guided Migration default.
- After success, obey only returned `MonitorPlan`: scheduler mode permits its Cron work, while manual-query mode waits for a later progress request; launcher budget is zero.
- An exact accidental replay after the start gate was consumed returns `idempotent_replay:true` without calling the cloud API again.
