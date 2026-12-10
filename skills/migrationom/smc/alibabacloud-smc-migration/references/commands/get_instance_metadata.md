# `get_instance_metadata` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Read ECS instance metadata for the current host
- Parameters: —
- Safety: mutates=no; destructive=no; confirmation=none; cloud_effect=none; registry_effect=none; availability=available
- Example args: `{}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero
