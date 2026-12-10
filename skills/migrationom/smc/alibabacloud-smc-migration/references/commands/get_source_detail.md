# `get_source_detail` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Read details for one migration source
- Parameters: `source_id:string*`
- Safety: mutates=no; destructive=no; confirmation=none; cloud_effect=read; registry_effect=none; availability=available
- Example args: `{"source_id":"s-xxx"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- Migration sources are account-level global objects; do not pass `region_id`.
- This is a one-shot detail query, not a polling primitive; after client start/restart use one bounded `wait_source` call instead of chaining it with sleep or repeatedly calling it.
