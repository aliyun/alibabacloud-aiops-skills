# `import_source_via_ssh` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Import a Linux source over a saved SSH connection
- Parameters: `connection_id:string`<br>`host:string`<br>`user:string`<br>`port:integer`<br>`password:string (sensitive)`<br>`key_file:string (sensitive)`<br>`os_type:linux|windows`<br>`access_token_id:string (sensitive)`<br>`access_token_code:string (sensitive)`<br>`download_url:https-url (sensitive)`<br>`confirmation_text:string`<br>`locked_language:zh-CN|en-US*`
- Safety: mutates=yes; destructive=no; confirmation=explicit; cloud_effect=write; registry_effect=read; availability=available
- Example args: `{"connection_id":"source-record-id","locked_language":"zh-CN"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- Atomic fallback only: call this mutation only when prepare_migration_plan explicitly names it as recovery; never replace the normal aggregate continuation with it.
- Pass only the requested exact phrase from the later new user message verbatim as `confirmation_text`.
