# `wait_source` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Wait for a source to register or come online within a time limit
- Parameters: `source_id:string`<br>`connection_id:string`<br>`name_contains:string`<br>`previous_source_ids:array[string]`<br>`desired_states:array[string]`<br>`recovery_mode:boolean`<br>`access_token_id:string (sensitive)`<br>`use_configured_access_token:boolean`<br>`job_type:integer`<br>`timeout:integer`<br>`interval:integer`<br>`page_size:integer`
- Safety: mutates=no; destructive=no; confirmation=none; cloud_effect=read; registry_effect=write; availability=available
- Example args: `{"connection_id":"source-record-id","timeout":180,"interval":15}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- Migration sources are account-level global objects; do not pass `region_id`.
- For recovery after `start_client` or `restart_client`, pass `recovery_mode:true`, the exact Registry `source_id`, and `desired_states:["Available","Online"]`; this bounded wait supports local sources and resumes through Registry instead of restarting Stage 2.
- With an SSH connection, the command reads the exact SourceId from that target client's `client_data`; it never selects the latest account source.
- With a manual connection, pass the exact `source_id` from the source-side successful import line; omitting it returns `MANUAL_SOURCE_ID_REQUIRED`.
