# `diagnose_client_logs` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Diagnose the most recent client run and route its evidence
- Parameters: `connection_id:string`<br>`host:string`<br>`user:string`<br>`port:integer`<br>`password:string (sensitive)`<br>`key_file:string (sensitive)`<br>`os_type:linux|windows`<br>`mode:local|ssh`<br>`lines:integer`<br>`logs_path:string`<br>`bandwidth_mbps:integer`<br>`job_id:string`<br>`region_id:string`<br>`locked_language:zh-CN|en-US*`
- Safety: mutates=no; destructive=no; confirmation=none; cloud_effect=read; registry_effect=read; availability=available
- Example args: `{"connection_id":"source-record-id","job_id":"j-123","region_id":"cn-shanghai","locked_language":"zh-CN"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- The command owns the complete localized terminal message; render `message` verbatim and stop without rebuilding any field.
- Use one access scenario: `local_direct`, `ssh_remote`, or `manual_user_execution`.
- For speed or stalled-progress questions, pass the exact job_id and region_id; the command atomically queries ReplicationParameters before reading logs, and query_job alone is incomplete evidence.
- Raw follow-up output is limited to 12 KiB per file and 64 KiB total.
- For 8080/8703 failures while the exact job is still Running, obey `network_recovery_guidance`: attribute only a path failure, wait for client retry and recheck, and never suggest stop/recreate or promise a new transit instance. Escalate only after retry exhaustion and exact InError evidence.
- When runtime_recovery_evidence.status is active_transfer_observed_after_error, report that transfer has resumed after the retained log error; do not call the current attempt failed, and do not call it fully healthy before progress or completion evidence.
