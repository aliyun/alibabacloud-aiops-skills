# `inspect_migration_context` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Read the Stage 1 language, Registry, credential status, and local platform in one call
- Parameters: `request_text:string*`<br>`source_access:local|ssh|manual|unknown`<br>`target_region_id:string`<br>`source_os_type:linux|windows`<br>`manual_reason:windows_agent|windows_source`<br>`entry_mode:guided_migration`<br>`migration_record_decision:resume_existing|start_new`<br>`selected_registry_record_id:registry-record-id`<br>`expected_registry_revision:code-owned-sha256`
- Safety: mutates=no; destructive=no; confirmation=none; cloud_effect=none; registry_effect=read; availability=available
- Example args: `{"request_text":"How do I migrate this machine to Shanghai?","source_access":"local","target_region_id":"cn-shanghai"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- This is the only normal Stage 1 read entry. It detects language, performs registry_list as the first Registry operation, and then returns the bounded credential, platform, disk-hint, Registry, and initialization decision in one result.
- For initial inspection, map source_access, target_region_id, and an explicitly known source_os_type even when the access method is unknown. Copy request_text and manual_reason from a continuation exactly as supplied. On POSIX, pass the launcher's single inline JSON argument and never invent named flags, --args-stdin, stdin, a heredoc, or an args-file write. Windows keeps one consumed inspect_migration_context_<unique_id>.json file.
- Completed records are history only and never create a new-migration choice gate. Only unfinished candidates participate in recovery routing; never select a completed record for the current source. Never probe the host or run a raw shell command.
- At a Registry choice, render message verbatim and stop. Only the accepted record choice authorizes resume. Choosing manual import only selects the method. Execute the matching next_step.continuations entry with its structured context unchanged. Never rerun inspection from the short choice reply, reconstruct a record ID or Registry revision, or issue registry_list separately.
- For SSH or manual-import missing information, render message verbatim and end the turn. If Windows prevents SSH import, wait for the accepted manual-import reply and never request SSH credentials. After the reply, execute only next_step.continuations.provided.next_step by combining its fixed arguments with the named user fields and defaults; do not issue separate target, source, or credential questions.
- For a new migration request, prepare_smc_request delegates here directly. For a typed continuation, call it only when that continuation names it. Do not search files or read launcher core, command-reference, detect_platform.md, detect_credentials.md, or this generated card first.
- Copy an executable next_step.arguments object unchanged into the named registered tool. A terminal result owns its user boundary and forbids another launcher operation in the same turn.
