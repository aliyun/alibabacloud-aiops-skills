# Command Card Index

This generated index is for command discovery only. Read the launcher core, then exactly the
card for each command about to run; never load every card as fixed context.

| Command | Launcher | Purpose | Card |
|---|---|---|---|
| `configure_credentials` | `smc` | Configure the SMC activation token supplied by the user | [card](configure_credentials.md) |
| `detect_credentials` | `smc` | Check whether an activation token is configured | [card](detect_credentials.md) |
| `detect_language` | `smc` | Detect Chinese or English from the first migration request and return the reply-language instruction | [card](detect_language.md) |
| `prepare_migration_entry` | `smc` | Detect the initial migration language and select the read-only Registry entry route in one call | [card](prepare_migration_entry.md) |
| `prepare_smc_request` | `smc` | Route a new SMC request to migration, history, FAQ, or diagnosis | [card](prepare_smc_request.md) |
| `inspect_migration_context` | `smc` | Read the Stage 1 language, Registry, credential status, and local platform in one call | [card](inspect_migration_context.md) |
| `resume_migration_record` | `smc` | Use the Registry resume stage to determine the next migration step | [card](resume_migration_record.md) |
| `initialize_migration_context` | `smc` | Initialize or reuse the Stage 1 Registry record for local, SSH, or manual import in one call | [card](initialize_migration_context.md) |
| `detect_platform` | `smc` | Detect the host platform, privileges, and ECS metadata | [card](detect_platform.md) |
| `get_instance_metadata` | `smc` | Read ECS instance metadata for the current host | [card](get_instance_metadata.md) |
| `diagnose_runtime` | `smc` | Diagnose the launcher and Python runtime | [card](diagnose_runtime.md) |
| `list_sources` | `smc` | List migration sources across the account | [card](list_sources.md) |
| `wait_source` | `smc` | Wait for a source to register or come online within a time limit | [card](wait_source.md) |
| `get_source_detail` | `smc` | Read details for one migration source | [card](get_source_detail.md) |
| `get_local_source_id` | `smc` | Resolve the source ID from local SMC client data | [card](get_local_source_id.md) |
| `delete_source` | `smc` | Delete a migration source | [card](delete_source.md) |
| `prepare_source_import` | `smc` | Prepare the confirmation for installing the SMC client and registering the source | [card](prepare_source_import.md) |
| `import_source_via_ssh` | `smc` | Import a Linux source over a saved SSH connection | [card](import_source_via_ssh.md) |
| `import_local_source` | `smc` | Import the current host as a migration source | [card](import_local_source.md) |
| `generate_import_script` | `smc` | Generate an import script for the user to run on the source server | [card](generate_import_script.md) |
| `prepare_migration_plan` | `smc` | Run Stages 1 and 2 of the seven-stage Registry workflow up to the next confirmation | [card](prepare_migration_plan.md) |
| `create_job_from_confirmed_plan` | `smc` | Create a migration job from a confirmed Registry plan | [card](create_job_from_confirmed_plan.md) |
| `create_job` | `smc` | Create a migration job targeting an ECS image | [card](create_job.md) |
| `modify_job` | `smc` | Modify supported migration job properties | [card](modify_job.md) |
| `start_job_from_confirmed_plan` | `smc` | Start formal migration from a confirmed Registry plan | [card](start_job_from_confirmed_plan.md) |
| `start_job` | `smc` | Start a job after the test run passes and the user confirms formal migration | [card](start_job.md) |
| `retry_test_run` | `smc` | Retry a failed test run on the same migration job | [card](retry_test_run.md) |
| `retry_job` | `smc` | Retry a failed formal migration job in Stage 6 | [card](retry_job.md) |
| `reset_deleted_job` | `smc` | Verify that the old job was deleted and return the workflow to Stage 2 | [card](reset_deleted_job.md) |
| `stop_job` | `smc` | Pause a migration job and initiate the associated resource cleanup | [card](stop_job.md) |
| `query_job` | `smc` | Query job status and workflow progress | [card](query_job.md) |
| `query_workflow_progress` | `smc` | Determine current progress and the next step in one call without a persistent scheduler | [card](query_workflow_progress.md) |
| `query_test_run_reports` | `smc` | Query test-run checks and derive performance and duration baselines for diagnosing slow migrations | [card](query_test_run_reports.md) |
| `prepare_monitor_plan` | `smc` | Generate a versioned monitoring plan with a code-selected interval and a short scheduler prompt | [card](prepare_monitor_plan.md) |
| `monitor_tick` | `smc` | Run one monitoring check and return the action, interval, cleanup flag, and message | [card](monitor_tick.md) |
| `prepare_completion_report` | `smc` | Verify the terminal state, collect evidence, save the pending-delivery checkpoint, and generate the localized report | [card](prepare_completion_report.md) |
| `list_jobs` | `smc` | List migration jobs in a target region | [card](list_jobs.md) |
| `delete_job` | `smc` | Delete a migration job | [card](delete_job.md) |
| `check_client_status` | `smc` | Check the SMC client status | [card](check_client_status.md) |
| `start_client` | `smc` | Start the SMC client | [card](start_client.md) |
| `stop_client` | `smc` | Stop the SMC client | [card](stop_client.md) |
| `restart_client` | `smc` | Restart the SMC client | [card](restart_client.md) |
| `view_client_logs` | `smc` | Read a size-limited client log tail; earlier errors may fall outside the returned text | [card](view_client_logs.md) |
| `diagnose_client_logs` | `smc` | Diagnose the most recent client run and route its evidence | [card](diagnose_client_logs.md) |
| `inspect_client` | `smc` | Inspect the local client directory, configuration, and logs | [card](inspect_client.md) |
| `uninstall_client` | `smc` | Uninstall the SMC client | [card](uninstall_client.md) |
| `estimate_cost` | `smc` | Generate the cost estimate and stop for a new user confirmation | [card](estimate_cost.md) |
| `answer_smc_faq` | `smc` | Return the full FAQ answer or scope boundary from the verified Server/job_type=0 bundle | [card](answer_smc_faq.md) |
| `analyze_source` | `smc` | Collect and persist resource usage on the source server | [card](analyze_source.md) |
| `diagnose_ssh_connection` | `smc` | Perform one controlled SSH handshake and classify the result | [card](diagnose_ssh_connection.md) |
| `prepare_diagnosis` | `smc` | Use available identity or error evidence to resolve the Server bundle and return a full Stage 6 diagnosis | [card](prepare_diagnosis.md) |
| `repair_source` | `smc` | Perform one predefined source repair with precondition and postcondition checks | [card](repair_source.md) |
| `verify_target` | `smc` | Run controlled post-migration verification | [card](verify_target.md) |
| `prepare_post_migration_verification` | `smc` | Combine evidence from the exact migration record, terminal cloud state, and target instance into a read-only verification report | [card](prepare_post_migration_verification.md) |
| `run_remote_cmd` | `smc` | Run one predefined remote diagnostic command | [card](run_remote_cmd.md) |
| `download_file` | `smc` | Download a file directly from the official SMC artifact directory over HTTPS without redirects | [card](download_file.md) |
| `registry_load` | `registry` | Read one migration record | [card](registry_load.md) |
| `registry_list` | `registry` | List migration records with an optional status filter | [card](registry_list.md) |
| `registry_upsert` | `registry` | Create a migration record or merge updates into it | [card](registry_upsert.md) |
| `registry_sync` | `registry` | Synchronize a migration record using stable source or job identifiers | [card](registry_sync.md) |
| `registry_checkpoint` | `registry` | Validate and record a workflow stage checkpoint | [card](registry_checkpoint.md) |
| `registry_confirm_report_receipt` | `registry` | Complete Stage 7 only after a new user message explicitly acknowledges receipt of the report | [card](registry_confirm_report_receipt.md) |
| `registry_reestimate` | `registry` | Preserve source evidence and return from Stage 3 to Stage 2 for a new estimate if parameters change before job creation | [card](registry_reestimate.md) |
| `registry_cost_confirm` | `registry` | Record cost approval only after a new user message explicitly confirms the estimate | [card](registry_cost_confirm.md) |
| `registry_delete` | `registry` | Delete one local migration record | [card](registry_delete.md) |
| `connection_save` | `registry` | Save reusable connection metadata and the encrypted SSH password | [card](connection_save.md) |
| `connection_status` | `registry` | Check connection configuration and credential availability | [card](connection_status.md) |
| `connection_delete_credential` | `registry` | Delete a saved SSH password | [card](connection_delete_credential.md) |
