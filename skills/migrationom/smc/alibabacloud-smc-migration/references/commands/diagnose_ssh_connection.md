# `diagnose_ssh_connection` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Perform one controlled SSH handshake and classify the result
- Parameters: `connection_id:string`<br>`host:string`<br>`user:string`<br>`port:integer`<br>`password:string (sensitive)`<br>`key_file:string (sensitive)`<br>`os_type:linux|windows`<br>`locked_language:zh-CN|en-US*`<br>`retry_exhausted:boolean`
- Safety: mutates=no; destructive=no; confirmation=none; cloud_effect=none; registry_effect=read; availability=available
- Example args: `{"connection_id":"source-record-id","locked_language":"zh-CN"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- The command owns the complete localized terminal message for success, classified failure, dependency absence, and Windows automatic-SSH boundaries.
- Set retry_exhausted:true only after one corrected retry of the original controlled operation failed; code then routes directly to manual import.
- Render message verbatim and stop; never rebuild checks, expose stderr, or suggest a raw probe.
