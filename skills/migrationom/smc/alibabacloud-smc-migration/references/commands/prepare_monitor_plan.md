# `prepare_monitor_plan` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Generate a versioned monitoring plan with a code-selected interval and a short scheduler prompt
- Parameters: `job_id:string*`<br>`region_id:string`<br>`monitor_phase:test_run|formal*`<br>`locked_language:zh-CN|en-US*`<br>`user_interval_seconds:integer`<br>`trusted_runtime_identity:scheduler-adapter-identity`
- Safety: mutates=yes; destructive=no; confirmation=none; cloud_effect=none; registry_effect=read; availability=available
- Example args: `{"job_id":"j-xxx","region_id":"cn-hangzhou","monitor_phase":"test_run","locked_language":"zh-CN"}`
- Success: top-level ok=true; contract_version=2; scheduler_prompt<=20 lines; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- Normally omit `trusted_runtime_identity`; the launcher adapter selects a uniquely host-verified scheduler capability without model brand inference.
- The optional identity is compatibility-only and must match the host capability when supplied; a JSON value alone is untrusted.
- When the trusted scheduler schema exposes one atomic monitor adapter, pass this complete unchanged result plus verified binding once; do not issue separate create or readback calls.
- Copy the selected plan variant’s `cron_job_base` without removing `payload.lightContext:true`; a persisted false or missing value is a routing failure and the new monitor must be removed.
- Apply the host-verified `claw_binding_contract.bound_transcript` to the creating conversation. Native OpenClaw requires current + announce and a conversation-only delivery preview. External announce requires an exact channel and recipient.
- On Windows this may create the trusted persistent non-sensitive monitor args file returned in the plan.
