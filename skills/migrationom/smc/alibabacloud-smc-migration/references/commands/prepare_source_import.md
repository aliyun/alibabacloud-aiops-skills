# `prepare_source_import` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Prepare the confirmation for installing the SMC client and registering the source
- Parameters: `connection_id:string`<br>`locked_language:zh-CN|en-US*`
- Safety: mutates=no; destructive=no; confirmation=none; cloud_effect=none; registry_effect=none; availability=available
- Example args: `{"connection_id":"source-record-id","locked_language":"zh-CN"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- Atomic fallback only: use this read-only confirmation owner only when prepare_migration_plan explicitly names that recovery route; the normal bounded path must not call it.
- Return `message` verbatim and end the turn. Only the requested exact phrase in a later new user message authorizes one import command.
