# `generate_import_script` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Generate an import script for the user to run on the source server
- Parameters: `access_token_id:string (sensitive)`<br>`access_token_code:string (sensitive)`<br>`os_type:linux|windows`<br>`download_url:https-url (sensitive)`<br>`source_host:string`<br>`locked_language:zh-CN|en-US*`
- Safety: mutates=no; destructive=no; confirmation=none; cloud_effect=none; registry_effect=none; availability=available
- Example args: `{"os_type":"linux","locked_language":"zh-CN"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- Supply only the platform, language and optional source label. Legacy token arguments are ignored; the command prompts on the source.
- Render `message` verbatim and end the turn; it already contains the exact generated command and the complete manual instructions.
- Never prefix or suffix the message, and do not add a credential reminder after it.
