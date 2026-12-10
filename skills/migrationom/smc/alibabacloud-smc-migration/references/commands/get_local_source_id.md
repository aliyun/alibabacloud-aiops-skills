# `get_local_source_id` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Resolve the source ID from local SMC client data
- Parameters: `os_type:linux|windows`<br>`timeout:integer`<br>`interval:integer`<br>`connection_id:string`
- Safety: mutates=no; destructive=no; confirmation=none; cloud_effect=none; registry_effect=write; availability=available
- Example args: `{"connection_id":"source-record-id"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- With connection_id, code binds only local source identity to that exact Stage 2 record and preserves its current job_id and target region_id. prepare_migration_plan supplies this record ID for every new local migration.
- Returned job_id and last_job_region_id are client history observations, not the selected migration's current task. Downstream operations use the exact Registry record; Stage 5/6 formal recovery only verifies its existing SourceId and never syncs client history.
- Without connection_id, legacy lookup may sync the historical job and its region. This compatibility form is not the entry point for a new migration of the same source.
