# `verify_target` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Run controlled post-migration verification
- Parameters: `connection_id:string`<br>`host:string`<br>`user:string`<br>`port:integer`<br>`password:string (sensitive)`<br>`key_file:string (sensitive)`<br>`os_type:linux|windows`
- Safety: mutates=no; destructive=no; confirmation=none; cloud_effect=none; registry_effect=read; availability=available
- Example args: `{"connection_id":"target-record-id","os_type":"linux"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero
