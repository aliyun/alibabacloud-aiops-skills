# `estimate_cost` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Generate the cost estimate and stop for a new user confirmation
- Parameters: `target_region:string*`<br>`system_disk_gb:integer*`<br>`actual_data_gb:number*`<br>`source_region:string`<br>`data_disks_gb:array[number]`<br>`net_mode:0|2`<br>`vpc_id:string`<br>`vswitch_id:string`<br>`source_cpu_cores:integer`<br>`os_type:linux|windows`<br>`test_run:only_test|auto_running`<br>`bandwidth_mbps:integer`<br>`estimated_duration_minutes:number`<br>`duration_estimate_source:test_run_report`<br>`instance_type:string`<br>`locked_language:zh-CN|en-US*`<br>`registry_record_id:string`<br>`gate_purpose:create_job|start_job`<br>`gate_subject_id:string`
- Safety: mutates=no; destructive=no; confirmation=none; cloud_effect=read; registry_effect=write; availability=available
- Example args: `{"target_region":"cn-hangzhou","system_disk_gb":60,"actual_data_gb":10,"locked_language":"zh-CN"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- `source_region` is accepted only when the source infrastructure location was independently confirmed.
- `net_mode:0` forbids VPC fields; `net_mode:2` requires exact target-region `vpc_id` and `vswitch_id`, which are bound into the confirmation fingerprint.
- For a guided migration, require `status:confirmation_required` and `message_contract.render:verbatim_terminal`; the complete assistant output must equal returned `message` byte-for-byte, then end the turn immediately.
- Guided output intentionally omits `summary`, `details`, and `cost_message`; never derive, repeat, summarize, prefix, or suffix prices from machine fields.
- `requires_new_user_message:true` rejects every user message received before this estimate; do not call any other operation in the same assistant turn.
- Never add a static price.
