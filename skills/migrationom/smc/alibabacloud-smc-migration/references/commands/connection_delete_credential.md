# `connection_delete_credential` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `registry`
- Purpose: Delete a saved SSH password
- Parameters: `id:string*`<br>`confirm_delete:boolean*`
- Safety: mutates=yes; destructive=yes; confirmation=explicit; cloud_effect=none; registry_effect=write; availability=available
- Example args: `{"id":"source-record-id","confirm_delete":true}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only trusted-args-file security/runtime/integrity failure nonzero
