# `connection_save` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `registry`
- Purpose: Save reusable connection metadata and the encrypted SSH password
- Parameters: `id:string*`<br>`method:local|ssh|manual*`<br>`host:string`<br>`port:integer`<br>`user:string`<br>`auth_type:default|password|key`<br>`password:string (sensitive)`<br>`key_file:string (sensitive)`<br>`credential_intent:reuse|replace`<br>`os_type:linux|windows`<br>`reason:string`
- Safety: mutates=yes; destructive=no; confirmation=credential_notice; cloud_effect=none; registry_effect=write; availability=available
- Example args: `--args-file <trusted_workspace>/connection_save_<safe_record_id>.json`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only trusted-args-file security/runtime/integrity failure nonzero

## Command-specific rules
- Inline JSON is allowed only without password/private-key material; sensitive input uses a consumed one-shot args file.
