# `prepare_migration_plan` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Run Stages 1 and 2 of the seven-stage Registry workflow up to the next confirmation
- Parameters: `registry_record_id:string*`<br>`locked_language:zh-CN|en-US*`<br>`system_disk_gb:integer`<br>`data_disks_gb:array[number]`<br>`net_mode:0|2`<br>`vpc_id:string`<br>`vswitch_id:string`<br>`test_run:only_test|auto_running`<br>`instance_type:string`<br>`bandwidth_mbps:integer`<br>`source_region:string`<br>`confirmation_text:string`<br>`manual_source_id:string`<br>`source_wait_timeout:integer`
- Safety: mutates=yes; destructive=no; confirmation=code_owned_boundaries; cloud_effect=write; registry_effect=write; availability=available
- Example args: `{"registry_record_id":"source-record-id","net_mode":0,"test_run":"only_test","locked_language":"zh-CN"}`
- Success: top-level ok=true at a code-owned confirmation/resume boundary; same Registry seven-stage authority; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- Use only after registry_list ran alone and one Registry record plus connection were selected or created.
- Omitted disk parameters use the exact bound source capacities as a no-shrink default; an explicit empty data_disks_gb is not the same as omission.
- At the creation-cost boundary, use only next_step.continuations.confirmed.next_step after the later accepted reply; add the exact latest user message as confirmation_text and do not read another card or workflow.
- This is a bounded Stage 1-2 facade over the original atomic commands; Registry resume_stage remains authoritative and Stage 3-7 always returns to the original workflow. For SSH, it owns import, exact remote SourceId reading, one controlled diagnosis after a read failure, and at most one SourceId-only retry; never call connection_status, diagnose_ssh_connection, or wait_source around it or replay installation after an identity-read failure.
- It never consumes cost confirmation or creates a job. Render its terminal message verbatim and obey only its machine-readable next_step after a later user message when required.
- At a source-import confirmation, render message verbatim and end the turn. After the later accepted reply, execute next_step.continuations.confirmed.next_step exactly once: copy its arguments, add only the exact latest user message as confirmation_text according to required_input, and do not read another card or workflow or switch to an atomic command unless the aggregate explicitly names that atomic fallback recovery operation.
- Do not persist or infer a second guided/fast-path state; replay is determined only from the existing source identity, source_analysis, cost_gate, and workflow stage.
