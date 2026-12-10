# `query_test_run_reports` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Query test-run checks and derive performance and duration baselines for diagnosing slow migrations
- Parameters: `job_id:string*`<br>`test_run_id:string`<br>`page_number:integer`<br>`page_size:integer`<br>`region_id:string`
- Safety: mutates=no; destructive=no; confirmation=none; cloud_effect=read; registry_effect=write; availability=available
- Example args: `{"job_id":"j-xxx","region_id":"cn-hangzhou"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- Use each report's DisplayTimes for user-visible start and completion timestamps; never ask the model to convert raw cloud timestamps.
