# `registry_upsert` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `registry`
- Purpose: Create a migration record or merge updates into it
- Parameters: `id:string*`<br>`region_id:string`<br>`os_type:linux|windows`<br>`os_name:string`<br>`source_id:string`<br>`source_name:string`<br>`connection:object`<br>`additional validated record fields; direct checkpoint fields rejected`
- Safety: mutates=yes; destructive=no; confirmation=none; cloud_effect=none; registry_effect=write; availability=available
- Example args: `{"id":"source-record-id","region_id":"cn-shanghai","os_type":"linux"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only trusted-args-file security/runtime/integrity failure nonzero

## Command-specific rules
- Additional validated record fields are accepted; direct checkpoint fields and code-owned test-run performance evidence are rejected.
- For Guided Migration, reuse the exact same id previously passed to connection_save; there is no separate connection_id link between two Registry records.
- Persist the target region only as region_id; never use target_region or target_region_id. The connection field, when supplied, must be an object such as {"method":"local"}, never a string.
