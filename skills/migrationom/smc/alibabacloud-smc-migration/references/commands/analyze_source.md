# `analyze_source` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Collect and persist resource usage on the source server
- Parameters: `connection_id:string`<br>`host:string`<br>`user:string`<br>`port:integer`<br>`password:string (sensitive)`<br>`key_file:string (sensitive)`<br>`os_type:linux|windows`<br>`mode:local|ssh|manual`<br>`registry_record_id:string`
- Safety: mutates=no; destructive=no; confirmation=none; cloud_effect=none; registry_effect=write; availability=available
- Example args: `{"connection_id":"source-record-id"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- A manual connection uses the bound SourceId and returns a conservative source-capacity upper bound; it never asks the user to run raw disk commands.
- The manual upper bound is valid for cost estimation only and cannot authorize disk shrink.
