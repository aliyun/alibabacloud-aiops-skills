# `prepare_post_migration_verification` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Combine evidence from the exact migration record, terminal cloud state, and target instance into a read-only verification report
- Parameters: `migration_registry_record_id:string*`<br>`connection_id:string*`<br>`locked_language:zh-CN|en-US*`<br>`user:string`<br>`port:integer`<br>`password:string (sensitive)`<br>`key_file:string (sensitive)`<br>`os_type:linux|windows`
- Safety: mutates=no; destructive=no; confirmation=none; cloud_effect=read; registry_effect=read; availability=available
- Example args: `{"migration_registry_record_id":"source-record-id","connection_id":"target-record-id","locked_language":"zh-CN"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- Use only after Stage 7 report delivery completed and the user identified a target ECS connection created from the migrated image.
- The command is read-only and owns the complete localized terminal message; render message verbatim and stop.
- It never authorizes cleanup. Only a later explicit cleanup request may enter post_migration_cleanup.
