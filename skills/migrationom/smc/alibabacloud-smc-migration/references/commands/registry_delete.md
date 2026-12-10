# `registry_delete` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `registry`
- Purpose: Delete one local migration record
- Parameters: `id:string*`<br>`confirm_delete:boolean:true*`<br>`confirm_cloud_binding:boolean:true`
- Safety: mutates=yes; destructive=yes; confirmation=destructive_double; cloud_effect=none; registry_effect=write; availability=available
- Example args: `{"id":"source-record-id","confirm_delete":true,"confirm_cloud_binding":true}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only trusted-args-file security/runtime/integrity failure nonzero

## Command-specific rules
- Never use deletion as workflow repair; it requires a current explicit user request.
- A delete/rebuild request for an absent persisted Stage 4/5/6 JobId routes to reset_deleted_job and never authorizes erasing the Registry record.
- A job-bound record additionally requires confirmation that the cloud task remains untouched.
