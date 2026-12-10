# `configure_credentials` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Configure the SMC activation token supplied by the user
- Parameters: `access_token_id:string* (sensitive)`<br>`access_token_code:string* (sensitive)`
- Safety: mutates=yes; destructive=no; confirmation=credential_notice; cloud_effect=none; registry_effect=none; availability=available
- Example args: `--args-file <trusted_workspace>/configure_credentials_<unique_id>.json`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero
