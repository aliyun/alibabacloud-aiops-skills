# `query_job` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Query job status and workflow progress
- Parameters: `job_id:string*`<br>`region_id:string`<br>`detail_level:full|monitor`
- Safety: mutates=no; destructive=no; confirmation=none; cloud_effect=read; registry_effect=write; availability=available
- Example args: `{"job_id":"j-xxx","region_id":"cn-hangzhou","detail_level":"monitor"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- When ClientRecoveryAssessment.status is client_diagnosis_required, do not claim healthy or recovered from Running alone; call diagnose_client_logs for the exact job and region.
- Use DisplayTimes for user-visible task timestamps. They are formatted by code in the current runtime timezone; never ask the model to convert raw cloud timestamps.
