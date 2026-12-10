# `retry_job` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Retry a failed formal migration job in Stage 6
- Parameters: `job_id:string*`<br>`region_id:string`<br>`registry_record_id:string*`<br>`confirmation_text:string`<br>`locked_language:zh-CN|en-US*`<br>`trusted_runtime_identity:smcclaw|openclaw`<br>`monitoring_mode:auto|scheduler|manual_query`
- Safety: mutates=yes; destructive=no; confirmation=explicit; cloud_effect=write; registry_effect=write; availability=available
- Example args: `{"job_id":"j-xxx","region_id":"cn-hangzhou","registry_record_id":"local","locked_language":"zh-CN"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- Use only for the exact Registry Stage 6 record with return_stage=5 when the same cloud job is InError.
- Render the first call's code-owned message verbatim and stop; pass only a later exact user reply as confirmation_text.
- A successful retry returns the record to Stage 5 and provides the sole formal MonitorPlan; it never reopens or bypasses the original start_job cost gate.
