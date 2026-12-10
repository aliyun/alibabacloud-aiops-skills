# `create_job` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Create a migration job targeting an ECS image
- Parameters: `source_id:string*`<br>`region_id:string*`<br>`image_name:string`<br>`system_disk_size:integer`<br>`system_disk_part:array[object]`<br>`data_disks:array[object]`<br>`auto_fill_data_disks:boolean`<br>`net_mode:0|2`<br>`vpc_id:string`<br>`vswitch_id:string`<br>`run_once:boolean`<br>`instance_type:string`<br>`description:string`<br>`job_name:string`<br>`license_type:string`<br>`scheduled_start_time:string`<br>`frequency:integer`<br>`max_number_of_image_to_keep:integer`<br>`replication_parameters:object`<br>`launch_template_id:string`<br>`launch_template_version:string`<br>`instance_ram_role:string`<br>`test_only:boolean`<br>`test_run:only_test|auto_running`<br>`actual_system_used_gb:integer`<br>`actual_data_used_gb:object`<br>`target_type:Image`<br>`registry_record_id:string`<br>`cost_confirmation_fingerprint:sha256`<br>`shrink_plan_fingerprint:sha256`<br>`confirmation_text:string`<br>`locked_language:zh-CN|en-US*`<br>`trusted_runtime_identity:smcclaw|openclaw`<br>`monitoring_mode:auto|scheduler|manual_query`
- Safety: mutates=yes; destructive=no; confirmation=cost_hard_gate; cloud_effect=write; registry_effect=write; availability=available
- Example args: `{"source_id":"s-xxx","region_id":"cn-hangzhou","net_mode":0,"locked_language":"zh-CN"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- A unique Migration Registry binding and matching stage/cost gate are mandatory, including atomic recovery. No standalone mutation is permitted. Cost confirmation must exactly match the code-presented purpose-specific reply; negated, quoted, or appended text is rejected. Always creates an ECS image. Do not pass `target_type`; compatibility value `Image` is tolerated.
- Omitted `test_run` resolves to `only_test`; the Stage 3 decision table supplies semantic selection, while code requires the dedicated exact automatic-formal-migration authorization for `auto_running`.
- `net_mode:0` is the default and forbids VPC fields; `net_mode:2` requires both exact `vpc_id` and `vswitch_id`.
- Usage fields are top-level; omitted usage reuses the saved `analyze_source` result.
- After the code-owned estimate, write the exact later new user confirmation as `confirmation_text` in one trusted consumed `create_job_<unique_id>.json` and invoke `--args-file`; `only_test` uses the cost phrase, while `auto_running` requires the returned cost-plus-automatic-formal-migration phrase. Inline confirmation JSON is rejected. Scheduled monitor turns must never create this file. Do not call `registry_cost_confirm` or `registry_checkpoint` first.
- A guided call requires `locked_language`; normally omit `monitoring_mode` and `trusted_runtime_identity`. The default `auto` mode uses a uniquely host-verified scheduler capability when available and otherwise selects `manual_query` with zero launcher budget. Pass `manual_query` only when the caller explicitly disables background monitoring or trusted host policy requires interactive checks; never copy it as the normal Guided Migration default.
- The confirmed call is atomic and must run once. An exact accidental replay returns `idempotent_replay:true` without another cloud mutation; on any other gate error, stop and never ask for the same confirmation again.
