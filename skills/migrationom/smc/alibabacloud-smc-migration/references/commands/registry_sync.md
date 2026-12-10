# `registry_sync` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `registry`
- Purpose: Synchronize a migration record using stable source or job identifiers
- Parameters: `id:string`<br>`source_id:string`<br>`job_id:string`<br>`additional validated record fields; direct checkpoint fields rejected`
- Safety: mutates=yes; destructive=no; confirmation=none; cloud_effect=none; registry_effect=write; availability=available
- Example args: `{"source_id":"s-xxx","job_id":"j-xxx","workflow_event":"test_running","status":"testing"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only trusted-args-file security/runtime/integrity failure nonzero

## Command-specific rules
- Additional validated record fields are accepted; direct checkpoint fields are rejected.
- Repair Registry state without retrying an already-successful cloud mutation.
