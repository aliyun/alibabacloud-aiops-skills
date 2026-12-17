# `create_job_from_confirmed_plan` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Create a migration job from a confirmed Registry plan
- Parameters: `registry_record_id:string*`<br>`confirmation_text:string*`<br>`locked_language:zh-CN|en-US*`<br>`monitoring_mode:auto|scheduler|manual_query`<br>`user_interval_seconds:integer`
- Safety: mutates=yes; destructive=no; confirmation=cost_hard_gate; cloud_effect=write; registry_effect=write; availability=available
- Example args: `{"registry_record_id":"source-record-id","confirmation_text":"confirm cost","locked_language":"en-US"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- The creation estimate discloses that SMC receives source diagnostic logs by default. Do not submit a job if the user declines.
- Execute prepare_migration_plan.next_step.continuations.confirmed.next_step exactly once after the accepted later reply. Copy its fixed arguments and add the exact latest user message as confirmation_text.
- Pass explicitly requested formal reminders as `user_interval_seconds` (1-86400, effective minimum 120) at creation for `auto_running` or at formal start for `only_test`. Test runs keep a 120-second interval.
- On POSIX, pass this minimal object as inline JSON; do not read a command card or workflow and do not write an args file. The command reconstructs every target parameter from the Registry cost gate and delegates the original create_job atomically.
- Omit monitoring_mode unless the caller explicitly disables background monitoring or trusted host policy requires a specific supported mode.
- The direct create_job command remains the atomic fallback and keeps its one-shot args-file confirmation contract.
