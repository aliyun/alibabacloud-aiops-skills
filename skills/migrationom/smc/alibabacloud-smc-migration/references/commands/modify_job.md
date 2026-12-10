# `modify_job` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Modify supported migration job properties
- Parameters: `job_id:string*`<br>`region_id:string`<br>`name:string`<br>`description:string`<br>`image_name:string`<br>`system_disk_size:integer`<br>`system_disk_part:array[object]`<br>`data_disks:array[object]`<br>`net_mode:0|2`<br>`vpc_id:string`<br>`vswitch_id:string`<br>`scheduled_start_time:string`<br>`frequency:integer`<br>`max_number_of_image_to_keep:integer`<br>`instance_type:string`<br>`instance_ram_role:string`<br>`launch_template_id:string`<br>`launch_template_version:string`<br>`valid_time:string`<br>`replication_parameters:object`<br>`registry_record_id:string`<br>`confirmation_text:string`<br>`locked_language:zh-CN|en-US*`
- Safety: mutates=yes; destructive=no; confirmation=explicit; cloud_effect=write; registry_effect=write; availability=manual_boundary (ACTIVATION_TOKEN_ACTION_UNSUPPORTED)
- Example args: `{"job_id":"j-xxx","region_id":"cn-hangzhou","name":"new","locked_language":"zh-CN"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- The first call validates the registered inputs and returns the sole code-owned confirmation message; render `message` verbatim and end the turn.
- Only a later exact user reply may be copied into `confirmation_text` together with the unchanged arguments in one trusted consumed `<command>_<unique_id>.json` args file; inline confirmation is rejected.
- The launcher binds a single-use 30-minute challenge to the argument digest. A mismatch, replay, expiry, or any argument change stops execution and requires a new first call; never compose a substitute confirmation in Assistant prose.
- After confirmed execution, code owns the localized atomic result message. When assistant_turn_terminal:true, render message verbatim and stop; start/restart may remain nonterminal only to run their declared bounded wait_source continuation.
