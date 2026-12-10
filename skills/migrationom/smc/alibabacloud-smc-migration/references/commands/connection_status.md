# `connection_status` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `registry`
- Purpose: Check connection configuration and credential availability
- Parameters: `id:string*`
- Safety: mutates=no; destructive=no; confirmation=none; cloud_effect=none; registry_effect=read; availability=available
- Example args: `{"id":"source-record-id"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only trusted-args-file security/runtime/integrity failure nonzero
