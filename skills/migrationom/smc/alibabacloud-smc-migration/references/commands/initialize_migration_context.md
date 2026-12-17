# `initialize_migration_context` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Initialize or reuse the Stage 1 Registry record for local, SSH, or manual import in one call
- Parameters: `source_access:local|ssh|manual*`<br>`target_region_id:string*`<br>`locked_language:zh-CN|en-US*`<br>`migration_record_decision:start_new`<br>`selected_registry_record_id:registry-record-id`<br>`expected_registry_revision:code-owned-sha256`<br>`machine_fingerprint:sha256`<br>`manual_context_id:manual-context-id`<br>`os_type:linux|windows`<br>`source_region:string`<br>`reason:ssh_unreachable|windows_agent|windows_source`<br>`host:string`<br>`user:string`<br>`port:integer`<br>`auth_type:default|password|key`<br>`password:string (sensitive)`<br>`key_file:string (sensitive)`
- Safety: mutates=yes; destructive=no; confirmation=none; cloud_effect=none; registry_effect=write; availability=available
- Example args: `{"source_access":"local","target_region_id":"cn-shanghai","locked_language":"zh-CN","machine_fingerprint":"<sha256>","os_type":"linux"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- Call only when the immediately preceding inspect_migration_context next_step names this command. For local or a complete manual context, copy next_step.arguments unchanged. For SSH or a manual missing-information continuation, combine fixed arguments with only the latest user fields named by required_input, applying SSH root/22 defaults only to SSH.
- Registry concurrency is code-owned. Never invent or calculate expected_registry_revision, read Registry files, or run a separate registry_list/hash command; copy it only when the exact code-owned continuation provides it. The initializer atomically reuses an exact context, creates after a valid selection, and otherwise returns to the Registry choice boundary.
- A start_new continuation is executable only when copied unchanged from inspect_migration_context. A single mismatched-record choice is bound by selected_registry_record_id; an explicit new request or multiple-record choice is bound by the code-owned expected_registry_revision snapshot. Never invent, calculate, omit, or reuse either value for another request.
- The command atomically initializes or reuses one local, SSH, or manual Stage 1 Registry record. Manual initialization stores no source identity or host facts, generates the platform-specific script, and returns a SourceId-only continuation bound to the same record. It does not call a cloud write API, advance beyond Stage 1, or consume any migration confirmation.
- SSH password or key input uses one consumed initialize_migration_context_<unique_id>.json args file; passwordless default authentication may use inline JSON.
- Do not call connection_save, registry_upsert, detect_platform, or detect_credentials around this command on the normal path.
- Local/SSH success returns prepare_migration_plan directly. If a newly supplied Windows platform triggers a manual-import choice, render the message and wait for the accepted reply. After the manual script returns a success-line SourceId, execute only next_step.continuations.provided.next_step with its fixed arguments and manual_source_id.
