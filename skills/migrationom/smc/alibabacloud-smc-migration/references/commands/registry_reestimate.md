# `registry_reestimate` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `registry`
- Purpose: Preserve source evidence and return from Stage 3 to Stage 2 for a new estimate if parameters change before job creation
- Parameters: `id:string*`
- Safety: mutates=yes; destructive=no; confirmation=none; cloud_effect=none; registry_effect=write; availability=available
- Example args: `{"id":"source-record-id"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only trusted-args-file security/runtime/integrity failure nonzero

## Command-specific rules
- Use only before create_job when Stage 3 parameters differ from the confirmed Stage 2 estimate.
- Preserves source identity and analysis; never replace it with checkpoint, upsert, or delete operations.
