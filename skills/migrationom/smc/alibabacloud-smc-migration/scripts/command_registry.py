#!/usr/bin/env python3
"""Single source of truth for public SMC and Registry CLI commands."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Mapping, Optional


CONFIRMATION_TYPES = {
    "none",
    "credential_notice",
    "code_owned_boundaries",
    "explicit",
    "cost_hard_gate",
    "destructive_double",
}

NEXT_STEP_KINDS = {
    "command",
    "user_input",
    "render",
    "workflow_route",
    "scheduler_action",
    "complete",
    "none",
}

JOB_STATUSES = (
    "Ready", "Running", "Stopped", "InError", "Finished", "Waiting",
    "Expired", "Deleting", "TestRunning", "TestSucceed", "TestNotPass",
)

_USER_INPUT_OPERATIONS = {
    "collect_missing_information",
    "wait_for_manual_import_result",
    "wait_for_new_user_confirmation",
    "wait_for_user_progress_request",
}
_RENDER_OPERATIONS = {
    "present_cost_message",
    "present_test_run_result",
    "render_or_confirm_report",
    "render_report",
    "report_monitor_setup_unavailable",
}
_SCHEDULER_OPERATIONS = {
    "create_monitor_from_plan",
    "remove_current_monitor",
}

EFFECT_TYPES = {"none", "read", "write"}

# Effects describe the maximum work a public command may perform.  ``write``
# includes read-modify-write.  Legacy ``mutating`` remains for compatibility
# and also covers source-host/local filesystem changes outside these axes.
_COMMAND_EFFECTS: dict[str, tuple[str, str]] = {
    # command: (cloud_effect, registry_effect)
    "prepare_smc_request": ("read", "write"),
    "inspect_migration_context": ("none", "read"),
    "resume_migration_record": ("read", "write"),
    "initialize_migration_context": ("none", "write"),
    "prepare_migration_entry": ("none", "read"),
    "list_sources": ("read", "none"),
    "wait_source": ("read", "write"),
    "get_source_detail": ("read", "none"),
    "get_local_source_id": ("none", "write"),
    "delete_source": ("write", "none"),
    "import_source_via_ssh": ("write", "read"),
    "import_local_source": ("write", "read"),
    "prepare_migration_plan": ("write", "write"),
    "create_job_from_confirmed_plan": ("write", "write"),
    "create_job": ("write", "write"),
    "modify_job": ("write", "write"),
    "start_job_from_confirmed_plan": ("write", "write"),
    "start_job": ("write", "write"),
    "retry_test_run": ("write", "write"),
    "retry_job": ("write", "write"),
    "reset_deleted_job": ("read", "write"),
    "stop_job": ("write", "read"),
    "query_job": ("read", "write"),
    "query_workflow_progress": ("read", "write"),
    "query_test_run_reports": ("read", "write"),
    "prepare_monitor_plan": ("none", "read"),
    "monitor_tick": ("read", "write"),
    "prepare_completion_report": ("read", "write"),
    "list_jobs": ("read", "none"),
    "delete_job": ("write", "read"),
    "check_client_status": ("none", "read"),
    "start_client": ("none", "read"),
    "stop_client": ("none", "read"),
    "restart_client": ("none", "read"),
    "view_client_logs": ("none", "read"),
    "diagnose_client_logs": ("read", "read"),
    "inspect_client": ("none", "read"),
    "uninstall_client": ("none", "read"),
    "estimate_cost": ("read", "write"),
    "answer_smc_faq": ("none", "none"),
    "analyze_source": ("none", "write"),
    "diagnose_ssh_connection": ("none", "read"),
    "prepare_diagnosis": ("read", "write"),
    "repair_source": ("none", "read"),
    "verify_target": ("none", "read"),
    "prepare_post_migration_verification": ("read", "read"),
    "run_remote_cmd": ("none", "read"),
    "registry_load": ("none", "read"),
    "registry_list": ("none", "read"),
    "registry_upsert": ("none", "write"),
    "registry_sync": ("none", "write"),
    "registry_checkpoint": ("none", "write"),
    "registry_confirm_report_receipt": ("none", "write"),
    "registry_reestimate": ("none", "write"),
    "registry_cost_confirm": ("none", "write"),
    "registry_delete": ("none", "write"),
    "connection_save": ("none", "write"),
    "connection_status": ("none", "read"),
    "connection_delete_credential": ("none", "write"),
}

_COMMAND_AVAILABILITY: dict[str, tuple[bool, bool, str]] = {
    "delete_source": (
        False,
        True,
        "ACTIVATION_TOKEN_ACTION_UNSUPPORTED",
    ),
    "modify_job": (
        False,
        True,
        "ACTIVATION_TOKEN_ACTION_UNSUPPORTED",
    ),
    "delete_job": (
        False,
        True,
        "ACTIVATION_TOKEN_ACTION_UNSUPPORTED",
    ),
}


class NextStepContractError(RuntimeError):
    """Raised when a public result advertises an unsafe next-step shape."""


@dataclass(frozen=True)
class ParameterSpec:
    name: str
    type: str
    required: bool = False
    sensitive: bool = False


@dataclass(frozen=True)
class CommandSpec:
    name: str
    handler: str
    group: str
    summary: str
    parameters: tuple[ParameterSpec, ...] = ()
    example: str = "{}"
    mutating: bool = False
    destructive: bool = False
    confirmation: str = "none"
    cloud_effect: str = "none"
    registry_effect: str = "none"
    available: bool = True
    manual_boundary: bool = False
    availability_reason_code: str = ""
    allow_additional_parameters: bool = False
    success_contract: str = "top-level ok=true; exit 0"
    failure_contract: str = (
        "top-level ok=false; structured handled failure exit 0; "
        "only fatal runtime/integrity/result-contract failure nonzero"
    )


def parameter(
    name: str,
    type: str,
    *,
    required: bool = False,
    sensitive: bool = False,
) -> ParameterSpec:
    return ParameterSpec(
        name=name,
        type=type,
        required=required,
        sensitive=sensitive,
    )


def command(
    name: str,
    group: str,
    summary: str,
    *,
    parameters: tuple[ParameterSpec, ...] = (),
    example: str = "{}",
    mutating: bool = False,
    destructive: bool = False,
    confirmation: str = "none",
    cloud_effect: Optional[str] = None,
    registry_effect: Optional[str] = None,
    available: Optional[bool] = None,
    manual_boundary: Optional[bool] = None,
    availability_reason_code: Optional[str] = None,
    allow_additional_parameters: bool = False,
    handler: str = "",
    success_contract: str = "top-level ok=true; exit 0",
    failure_contract: str = (
        "top-level ok=false; structured handled failure exit 0; "
        "only fatal runtime/integrity/result-contract failure nonzero"
    ),
) -> CommandSpec:
    inferred_cloud, inferred_registry = _COMMAND_EFFECTS.get(
        name,
        ("none", "none"),
    )
    inferred_available, inferred_manual, inferred_reason = (
        _COMMAND_AVAILABILITY.get(name, (True, False, ""))
    )
    return CommandSpec(
        name=name,
        handler=handler or name,
        group=group,
        summary=summary,
        parameters=parameters,
        example=example,
        mutating=mutating,
        destructive=destructive,
        confirmation=confirmation,
        cloud_effect=cloud_effect or inferred_cloud,
        registry_effect=registry_effect or inferred_registry,
        available=(inferred_available if available is None else available),
        manual_boundary=(
            inferred_manual if manual_boundary is None else manual_boundary
        ),
        availability_reason_code=(
            inferred_reason
            if availability_reason_code is None
            else availability_reason_code
        ),
        allow_additional_parameters=allow_additional_parameters,
        success_contract=success_contract,
        failure_contract=failure_contract,
    )


def registry_command(
    name: str,
    group: str,
    summary: str,
    **kwargs: Any,
) -> CommandSpec:
    return command(
        name,
        group,
        summary,
        success_contract="top-level ok=true; exit 0",
        failure_contract=(
            "top-level ok=false; structured handled failure exit 0; "
            "only trusted-args-file security/runtime/integrity failure nonzero"
        ),
        **kwargs,
    )


P_ID = parameter("id", "string", required=True)
P_SOURCE_ID = parameter("source_id", "string", required=True)
P_JOB_ID = parameter("job_id", "string", required=True)
P_REGION_ID = parameter("region_id", "string")
P_REGION_ID_REQUIRED = parameter("region_id", "string", required=True)
P_CONNECTION_ID = parameter("connection_id", "string")
P_OS_TYPE = parameter("os_type", "linux|windows")
P_MODE = parameter("mode", "local|ssh")
P_HOST = parameter("host", "string")
P_USER = parameter("user", "string")
P_PORT = parameter("port", "integer")
P_PASSWORD = parameter("password", "string", sensitive=True)
P_KEY_FILE = parameter("key_file", "string", sensitive=True)
P_SSH_CONNECTION = (
    P_CONNECTION_ID,
    P_HOST,
    P_USER,
    P_PORT,
    P_PASSWORD,
    P_KEY_FILE,
    P_OS_TYPE,
)
P_CLIENT_CONNECTION = P_SSH_CONNECTION + (P_MODE,)
P_TOKEN_ID = parameter("access_token_id", "string", sensitive=True)
P_TOKEN_CODE = parameter("access_token_code", "string", sensitive=True)
P_DOWNLOAD_URL = parameter("download_url", "https-url", sensitive=True)
P_CODE_CONFIRMATION = (
    parameter("confirmation_text", "string"),
    parameter("locked_language", "zh-CN|en-US", required=True),
)


CODE_OWNED_CONFIRMATION_COMMANDS = frozenset({
    "delete_source",
    "modify_job",
    "stop_job",
    "delete_job",
    "start_client",
    "stop_client",
    "restart_client",
    "uninstall_client",
    "repair_source",
})


SMC_COMMANDS = (
    command(
        "configure_credentials",
        "凭证与平台",
        "Configure the SMC activation token supplied by the user",
        parameters=(
            parameter("access_token_id", "string", required=True, sensitive=True),
            parameter("access_token_code", "string", required=True, sensitive=True),
        ),
        example='{"access_token_id":"at-xxx","access_token_code":"xxx"}',
        mutating=True,
        confirmation="credential_notice",
    ),
    command("detect_credentials", "凭证与平台", "Check whether an activation token is configured"),
    command(
        "detect_language",
        "凭证与平台",
        "Detect Chinese or English from the first migration request and return the reply-language instruction",
        parameters=(
            parameter("request_text", "string", required=True, sensitive=True),
        ),
        example='{"request_text":"把这台服务器迁移到上海"}',
    ),
    command(
        "prepare_migration_entry",
        "凭证与平台",
        "Detect the initial migration language and select the read-only Registry entry route in one call",
        parameters=(
            parameter("request_text", "string", required=True, sensitive=True),
        ),
        example='{"request_text":"把这台服务器迁移到上海"}',
    ),
    command(
        "prepare_smc_request",
        "请求入口",
        "Route a new SMC request to migration, history, FAQ, or diagnosis",
        parameters=(
            parameter("request_text", "string", required=True),
            parameter(
                "request_kind",
                "migration|history|faq|troubleshooting|status|client_management|post_migration|unknown|report_export",
                required=True,
            ),
            parameter("source_access", "local|ssh|manual|unknown"),
            parameter("target_region_id", "string"),
            parameter("source_os_type", "linux|windows"),
            parameter("migration_intent", "auto|new"),
            parameter("registry_record_id", "string"),
            parameter("diagnosis_kind", "error|performance|post_migration"),
            parameter("resource_identity_status", "unknown|unavailable"),
            parameter("observed_error_code", "string"),
            parameter("observed_error_text", "string"),
            parameter("delivered_reports", "array[string]", sensitive=True),
            parameter("report_job_id", "string"),
            parameter("report_format", "auto|md|txt"),
        ),
        example=(
            '{"request_text":"What does this error mean?","request_kind":"troubleshooting",'
            '"observed_error_code":"S4_105"}'
        ),
        success_contract=(
            "top-level ok=true; delegated terminal message or one typed workflow route; exit 0"
        ),
    ),
    command(
        "inspect_migration_context",
        "凭证与平台",
        "Read the Stage 1 language, Registry, credential status, and local platform in one call",
        parameters=(
            parameter("request_text", "string", required=True),
            parameter(
                "source_access",
                "local|ssh|manual|unknown",
            ),
            parameter("target_region_id", "string"),
            parameter("source_os_type", "linux|windows"),
            parameter("manual_reason", "windows_agent|windows_source"),
            parameter("entry_mode", "guided_migration"),
            parameter(
                "migration_record_decision",
                "resume_existing|start_new",
            ),
            parameter("selected_registry_record_id", "registry-record-id"),
            parameter("expected_registry_revision", "code-owned-sha256"),
        ),
        example=(
            '{"request_text":"How do I migrate this machine to Shanghai?",'
            '"source_access":"local","target_region_id":"cn-shanghai"}'
        ),
    ),
    command(
        "resume_migration_record",
        "迁移记录",
        "Use the Registry resume stage to determine the next migration step",
        parameters=(
            parameter("registry_record_id", "string", required=True),
            parameter("locked_language", "zh-CN|en-US", required=True),
        ),
        example=(
            '{"registry_record_id":"migration-local-cn-shanghai-example",'
            '"locked_language":"zh-CN"}'
        ),
        mutating=True,
        success_contract=(
            "top-level ok=true; delegates the existing seven-stage command; "
            "code-owned terminal message; exit 0"
        ),
    ),
    command(
        "initialize_migration_context",
        "凭证与平台",
        "Initialize or reuse the Stage 1 Registry record for local, SSH, or manual import in one call",
        parameters=(
            parameter("source_access", "local|ssh|manual", required=True),
            parameter("target_region_id", "string", required=True),
            parameter("locked_language", "zh-CN|en-US", required=True),
            parameter("migration_record_decision", "start_new"),
            parameter("selected_registry_record_id", "registry-record-id"),
            parameter("expected_registry_revision", "code-owned-sha256"),
            parameter("machine_fingerprint", "sha256"),
            parameter("manual_context_id", "manual-context-id"),
            parameter("os_type", "linux|windows"),
            parameter("source_region", "string"),
            parameter(
                "reason",
                "ssh_unreachable|windows_agent|windows_source",
            ),
            P_HOST,
            P_USER,
            P_PORT,
            parameter("auth_type", "default|password|key"),
            P_PASSWORD,
            P_KEY_FILE,
        ),
        example=(
            '{"source_access":"local","target_region_id":"cn-shanghai",'
            '"locked_language":"zh-CN",'
            '"machine_fingerprint":"<sha256>","os_type":"linux"}'
        ),
        mutating=True,
    ),
    command("detect_platform", "凭证与平台", "Detect the host platform, privileges, and ECS metadata"),
    command("get_instance_metadata", "凭证与平台", "Read ECS instance metadata for the current host"),
    command("diagnose_runtime", "凭证与平台", "Diagnose the launcher and Python runtime"),
    command(
        "list_sources",
        "迁移源",
        "List migration sources across the account",
        parameters=(
            parameter("state", "string"),
            parameter("page_number", "integer"),
            parameter("page_size", "integer"),
            P_TOKEN_ID,
            parameter("job_type", "integer"),
            parameter("detail_level", "compact|full"),
            parameter("locked_language", "zh-CN|en-US", required=True),
        ),
        example='{"page_number":1,"page_size":10,"detail_level":"compact","locked_language":"zh-CN"}',
    ),
    command(
        "wait_source",
        "迁移源",
        "Wait for a source to register or come online within a time limit",
        parameters=(
            parameter("source_id", "string"),
            P_CONNECTION_ID,
            parameter("name_contains", "string"),
            parameter("previous_source_ids", "array[string]"),
            parameter("desired_states", "array[string]"),
            parameter("recovery_mode", "boolean"),
            P_TOKEN_ID,
            parameter("use_configured_access_token", "boolean"),
            parameter("job_type", "integer"),
            parameter("timeout", "integer"),
            parameter("interval", "integer"),
            parameter("page_size", "integer"),
        ),
        example='{"connection_id":"source-record-id","timeout":180,"interval":15}',
    ),
    command(
        "get_source_detail",
        "迁移源",
        "Read details for one migration source",
        parameters=(P_SOURCE_ID,),
        example='{"source_id":"s-xxx"}',
    ),
    command(
        "get_local_source_id",
        "迁移源",
        "Resolve the source ID from local SMC client data",
        parameters=(
            P_OS_TYPE,
            parameter("timeout", "integer"),
            parameter("interval", "integer"),
            P_CONNECTION_ID,
        ),
        example='{"connection_id":"source-record-id"}',
    ),
    command(
        "delete_source",
        "迁移源",
        "Delete a migration source",
        parameters=(P_SOURCE_ID, parameter("force", "boolean"))
        + P_CODE_CONFIRMATION,
        example='{"source_id":"s-xxx","locked_language":"zh-CN"}',
        mutating=True,
        destructive=True,
        confirmation="destructive_double",
    ),
    command(
        "prepare_source_import",
        "迁移源",
        "Prepare the confirmation for installing the SMC client and registering the source",
        parameters=(
            P_CONNECTION_ID,
            parameter("locked_language", "zh-CN|en-US", required=True),
        ),
        example='{"connection_id":"source-record-id","locked_language":"zh-CN"}',
    ),
    command(
        "import_source_via_ssh",
        "迁移源",
        "Import a Linux source over a saved SSH connection",
        parameters=P_SSH_CONNECTION + (
            P_TOKEN_ID,
            P_TOKEN_CODE,
            P_DOWNLOAD_URL,
            parameter("confirmation_text", "string"),
            parameter("locked_language", "zh-CN|en-US", required=True),
        ),
        example=(
            '{"connection_id":"source-record-id",'
            '"locked_language":"zh-CN"}'
        ),
        mutating=True,
        confirmation="explicit",
    ),
    command(
        "import_local_source",
        "迁移源",
        "Import the current host as a migration source",
        parameters=(
            P_CONNECTION_ID,
            P_TOKEN_ID,
            P_TOKEN_CODE,
            P_DOWNLOAD_URL,
            parameter("confirmation_text", "string"),
            parameter("locked_language", "zh-CN|en-US", required=True),
        ),
        example=(
            '{"connection_id":"source-record-id",'
            '"locked_language":"zh-CN"}'
        ),
        mutating=True,
        confirmation="explicit",
    ),
    command(
        "generate_import_script",
        "迁移源",
        "Generate an import script for the user to run on the source server",
        parameters=(
            P_TOKEN_ID,
            P_TOKEN_CODE,
            P_OS_TYPE,
            P_DOWNLOAD_URL,
            parameter("source_host", "string"),
            parameter("locked_language", "zh-CN|en-US", required=True),
        ),
        example='{"os_type":"linux","locked_language":"zh-CN"}',
    ),
    command(
        "prepare_migration_plan",
        "迁移工作流",
        "Run Stages 1 and 2 of the seven-stage Registry workflow up to the next confirmation",
        parameters=(
            parameter("registry_record_id", "string", required=True),
            parameter("locked_language", "zh-CN|en-US", required=True),
            parameter("system_disk_gb", "integer"),
            parameter("data_disks_gb", "array[number]"),
            parameter("net_mode", "0|2"),
            parameter("vpc_id", "string"),
            parameter("vswitch_id", "string"),
            parameter("test_run", "only_test|auto_running"),
            parameter("instance_type", "string"),
            parameter("bandwidth_mbps", "integer"),
            parameter("source_region", "string"),
            parameter("confirmation_text", "string"),
            parameter("manual_source_id", "string"),
            parameter("source_wait_timeout", "integer"),
        ),
        example=(
            '{"registry_record_id":"source-record-id","net_mode":0,'
            '"test_run":"only_test",'
            '"locked_language":"zh-CN"}'
        ),
        mutating=True,
        confirmation="code_owned_boundaries",
        success_contract=(
            "top-level ok=true at a code-owned confirmation/resume boundary; "
            "same Registry seven-stage authority; exit 0"
        ),
    ),
    command(
        "create_job_from_confirmed_plan",
        "迁移任务",
        "Create a migration job from a confirmed Registry plan",
        parameters=(
            parameter("registry_record_id", "string", required=True),
            parameter("confirmation_text", "string", required=True),
            parameter("locked_language", "zh-CN|en-US", required=True),
            parameter("monitoring_mode", "auto|scheduler|manual_query"),
            parameter("user_interval_seconds", "integer"),
        ),
        example=(
            '{"registry_record_id":"source-record-id",'
            '"confirmation_text":"confirm cost","locked_language":"en-US"}'
        ),
        mutating=True,
        confirmation="cost_hard_gate",
    ),
    command(
        "create_job",
        "迁移任务",
        "Create a migration job targeting an ECS image",
        parameters=(
            P_SOURCE_ID,
            parameter("region_id", "string", required=True),
            parameter("image_name", "string"),
            parameter("system_disk_size", "integer"),
            parameter("system_disk_part", "array[object]"),
            parameter("data_disks", "array[object]"),
            parameter("auto_fill_data_disks", "boolean"),
            parameter("net_mode", "0|2"),
            parameter("vpc_id", "string"),
            parameter("vswitch_id", "string"),
            parameter("run_once", "boolean"),
            parameter("instance_type", "string"),
            parameter("description", "string"),
            parameter("job_name", "string"),
            parameter("license_type", "string"),
            parameter("scheduled_start_time", "string"),
            parameter("frequency", "integer"),
            parameter("max_number_of_image_to_keep", "integer"),
            parameter("replication_parameters", "object"),
            parameter("launch_template_id", "string"),
            parameter("launch_template_version", "string"),
            parameter("instance_ram_role", "string"),
            parameter("test_only", "boolean"),
            parameter("test_run", "only_test|auto_running"),
            parameter("actual_system_used_gb", "integer"),
            parameter("actual_data_used_gb", "object"),
            parameter("target_type", "Image"),
            parameter("registry_record_id", "string"),
            parameter("cost_confirmation_fingerprint", "sha256"),
            parameter("shrink_plan_fingerprint", "sha256"),
            parameter("confirmation_text", "string"),
            parameter("locked_language", "zh-CN|en-US", required=True),
            parameter("trusted_runtime_identity", "smcclaw|openclaw"),
            parameter("monitoring_mode", "auto|scheduler|manual_query"),
            parameter("user_interval_seconds", "integer"),
        ),
        example=(
            '{"source_id":"s-xxx","region_id":"cn-hangzhou","net_mode":0,'
            '"locked_language":"zh-CN"}'
        ),
        mutating=True,
        confirmation="cost_hard_gate",
    ),
    command(
        "modify_job",
        "迁移任务",
        "Modify supported migration job properties",
        parameters=(
            P_JOB_ID,
            P_REGION_ID,
            parameter("name", "string"),
            parameter("description", "string"),
            parameter("image_name", "string"),
            parameter("system_disk_size", "integer"),
            parameter("system_disk_part", "array[object]"),
            parameter("data_disks", "array[object]"),
            parameter("net_mode", "0|2"),
            parameter("vpc_id", "string"),
            parameter("vswitch_id", "string"),
            parameter("scheduled_start_time", "string"),
            parameter("frequency", "integer"),
            parameter("max_number_of_image_to_keep", "integer"),
            parameter("instance_type", "string"),
            parameter("instance_ram_role", "string"),
            parameter("launch_template_id", "string"),
            parameter("launch_template_version", "string"),
            parameter("valid_time", "string"),
            parameter("replication_parameters", "object"),
            parameter("registry_record_id", "string"),
        )
        + P_CODE_CONFIRMATION,
        example=(
            '{"job_id":"j-xxx","region_id":"cn-hangzhou","name":"new",'
            '"locked_language":"zh-CN"}'
        ),
        mutating=True,
        confirmation="explicit",
    ),
    command(
        "start_job_from_confirmed_plan",
        "迁移任务",
        "Start formal migration from a confirmed Registry plan",
        parameters=(
            parameter("registry_record_id", "string", required=True),
            parameter("confirmation_text", "string", required=True),
            parameter("locked_language", "zh-CN|en-US", required=True),
            parameter("monitoring_mode", "auto|scheduler|manual_query"),
            parameter("user_interval_seconds", "integer"),
        ),
        example=(
            '{"registry_record_id":"source-record-id",'
            '"confirmation_text":"confirm start","locked_language":"en-US"}'
        ),
        mutating=True,
        confirmation="cost_hard_gate",
    ),
    command(
        "start_job",
        "迁移任务",
        "Start a job after the test run passes and the user confirms formal migration",
        parameters=(
            P_JOB_ID,
            P_REGION_ID,
            parameter("registry_record_id", "string"),
            parameter("confirmation_text", "string"),
            parameter("locked_language", "zh-CN|en-US", required=True),
            parameter("trusted_runtime_identity", "smcclaw|openclaw"),
            parameter("monitoring_mode", "auto|scheduler|manual_query"),
            parameter("user_interval_seconds", "integer"),
        ),
        example=(
            '{"job_id":"j-xxx","region_id":"cn-hangzhou",'
            '"locked_language":"zh-CN"}'
        ),
        mutating=True,
        confirmation="cost_hard_gate",
    ),
    command(
        "retry_test_run",
        "迁移任务",
        "Retry a failed test run on the same migration job",
        parameters=(
            P_JOB_ID,
            P_REGION_ID,
            parameter("registry_record_id", "string", required=True),
            parameter("confirmation_text", "string"),
            parameter("locked_language", "zh-CN|en-US", required=True),
            parameter("trusted_runtime_identity", "smcclaw|openclaw"),
            parameter("monitoring_mode", "auto|scheduler|manual_query"),
        ),
        example=(
            '{"job_id":"j-xxx","region_id":"cn-hangzhou",'
            '"registry_record_id":"local","locked_language":"zh-CN"}'
        ),
        mutating=True,
        confirmation="explicit",
    ),
    command(
        "retry_job",
        "迁移任务",
        "Retry a failed formal migration job in Stage 6",
        parameters=(
            P_JOB_ID,
            P_REGION_ID,
            parameter("registry_record_id", "string", required=True),
            parameter("confirmation_text", "string"),
            parameter("locked_language", "zh-CN|en-US", required=True),
            parameter("trusted_runtime_identity", "smcclaw|openclaw"),
            parameter("monitoring_mode", "auto|scheduler|manual_query"),
        ),
        example=(
            '{"job_id":"j-xxx","region_id":"cn-hangzhou",'
            '"registry_record_id":"local","locked_language":"zh-CN"}'
        ),
        mutating=True,
        confirmation="explicit",
    ),
    command(
        "reset_deleted_job",
        "迁移任务",
        "Verify that the old job was deleted and return the workflow to Stage 2",
        parameters=(
            P_JOB_ID,
            P_REGION_ID,
            parameter("registry_record_id", "string", required=True),
            parameter("confirmation_text", "string"),
            parameter("locked_language", "zh-CN|en-US", required=True),
        ),
        example=(
            '{"job_id":"j-xxx","region_id":"cn-hangzhou",'
            '"registry_record_id":"local","locked_language":"zh-CN"}'
        ),
        mutating=True,
        confirmation="explicit",
    ),
    command(
        "stop_job",
        "迁移任务",
        "Pause a migration job and initiate the associated resource cleanup",
        parameters=(P_JOB_ID, P_REGION_ID) + P_CODE_CONFIRMATION,
        example=(
            '{"job_id":"j-xxx","region_id":"cn-hangzhou",'
            '"locked_language":"zh-CN"}'
        ),
        mutating=True,
        destructive=True,
        confirmation="destructive_double",
    ),
    command(
        "query_job",
        "迁移任务",
        "Query job status and workflow progress",
        parameters=(
            P_JOB_ID,
            P_REGION_ID,
            parameter("detail_level", "full|monitor"),
        ),
        example='{"job_id":"j-xxx","region_id":"cn-hangzhou","detail_level":"monitor"}',
    ),
    command(
        "query_workflow_progress",
        "迁移任务",
        "Determine current progress and the next step in one call without a persistent scheduler",
        parameters=(
            P_JOB_ID,
            P_REGION_ID,
            parameter("locked_language", "zh-CN|en-US", required=True),
        ),
        example=(
            '{"job_id":"j-xxx","region_id":"cn-hangzhou",'
            '"locked_language":"zh-CN"}'
        ),
        mutating=True,
        success_contract=(
            "top-level ok=true; code-owned terminal message; no scheduler work; "
            "exit 0"
        ),
    ),
    command(
        "query_test_run_reports",
        "迁移任务",
        "Query test-run checks and derive performance and duration baselines for diagnosing slow migrations",
        parameters=(
            P_JOB_ID,
            parameter("test_run_id", "string"),
            parameter("page_number", "integer"),
            parameter("page_size", "integer"),
            P_REGION_ID,
        ),
        example='{"job_id":"j-xxx","region_id":"cn-hangzhou"}',
    ),
    command(
        "prepare_monitor_plan",
        "迁移任务",
        "Generate a versioned monitoring plan with a code-selected interval and a short scheduler prompt",
        parameters=(
            P_JOB_ID,
            P_REGION_ID,
            parameter("monitor_phase", "test_run|formal", required=True),
            parameter("locked_language", "zh-CN|en-US", required=True),
            parameter("user_interval_seconds", "integer"),
            parameter("trusted_runtime_identity", "scheduler-adapter-identity"),
        ),
        example=(
            '{"job_id":"j-xxx","region_id":"cn-hangzhou",'
            '"monitor_phase":"test_run","locked_language":"zh-CN"}'
        ),
        success_contract=(
            "top-level ok=true; contract_version=2; scheduler_prompt<=20 lines; "
            "exit 0"
        ),
        mutating=True,
    ),
    command(
        "monitor_tick",
        "迁移任务",
        "Run one monitoring check and return the action, interval, cleanup flag, and message",
        parameters=(
            parameter("contract_version", "integer:2", required=True),
            P_JOB_ID,
            P_REGION_ID,
            parameter("monitor_phase", "test_run|formal", required=True),
            parameter("locked_language", "zh-CN|en-US", required=True),
            parameter("user_interval_seconds", "integer"),
            parameter("delivery_instance", "string"),
        ),
        example=(
            '{"contract_version":2,"job_id":"j-xxx",'
            '"region_id":"cn-hangzhou","monitor_phase":"test_run",'
            '"locked_language":"zh-CN"}'
        ),
        mutating=True,
        success_contract=(
            "top-level ok=true; fixed next_action; next_interval_seconds; "
            "cleanup_required; message; exit 0"
        ),
    ),
    command(
        "prepare_completion_report",
        "迁移任务",
        "Verify the terminal state, collect evidence, save the pending-delivery checkpoint, and generate the localized report",
        parameters=(
            P_JOB_ID,
            P_REGION_ID,
            parameter("locked_language", "zh-CN|en-US", required=True),
        ),
        example=(
            '{"job_id":"j-xxx","region_id":"cn-hangzhou",'
            '"locked_language":"zh-CN"}'
        ),
        mutating=True,
        success_contract=(
            "top-level ok=true; report_ready=true; fixed next_action; "
            "cleanup_required=true; localized complete message; exit 0"
        ),
    ),
    command(
        "list_jobs",
        "迁移任务",
        "List migration jobs in a target region",
        parameters=(
            P_REGION_ID_REQUIRED,
            parameter("source_id", "string"),
            parameter("status", "|".join(JOB_STATUSES)),
            parameter("page_size", "integer"),
            parameter("locked_language", "zh-CN|en-US", required=True),
        ),
        example='{"region_id":"cn-hangzhou","locked_language":"zh-CN"}',
    ),
    command(
        "delete_job",
        "迁移任务",
        "Delete a migration job",
        parameters=(P_JOB_ID, P_REGION_ID) + P_CODE_CONFIRMATION,
        example=(
            '{"job_id":"j-xxx","region_id":"cn-hangzhou",'
            '"locked_language":"zh-CN"}'
        ),
        mutating=True,
        destructive=True,
        confirmation="destructive_double",
    ),
    command(
        "check_client_status",
        "客户端管理",
        "Check the SMC client status",
        parameters=P_CLIENT_CONNECTION,
        example='{"connection_id":"source-record-id"}',
    ),
    command(
        "start_client",
        "客户端管理",
        "Start the SMC client",
        parameters=P_CLIENT_CONNECTION + P_CODE_CONFIRMATION,
        example=(
            '{"connection_id":"source-record-id","locked_language":"zh-CN"}'
        ),
        mutating=True,
        confirmation="explicit",
    ),
    command(
        "stop_client",
        "客户端管理",
        "Stop the SMC client",
        parameters=P_CLIENT_CONNECTION + P_CODE_CONFIRMATION,
        example=(
            '{"connection_id":"source-record-id","locked_language":"zh-CN"}'
        ),
        mutating=True,
        confirmation="explicit",
    ),
    command(
        "restart_client",
        "客户端管理",
        "Restart the SMC client",
        parameters=P_CLIENT_CONNECTION
        + (
            parameter(
                "restart_reason",
                "source_recovery|explicit_user_request",
            ),
        )
        + P_CODE_CONFIRMATION,
        example=(
            '{"connection_id":"source-record-id",'
            '"restart_reason":"source_recovery","locked_language":"zh-CN"}'
        ),
        mutating=True,
        confirmation="explicit",
    ),
    command(
        "view_client_logs",
        "客户端管理",
        "Read a size-limited client log tail; earlier errors may fall outside the returned text",
        parameters=P_CLIENT_CONNECTION
        + (
            parameter("lines", "integer"),
            parameter("log_type", "string"),
        ),
        example='{"connection_id":"source-record-id","lines":50}',
    ),
    command(
        "diagnose_client_logs",
        "客户端管理",
        "Diagnose the most recent client run and route its evidence",
        parameters=P_CLIENT_CONNECTION
        + (
            parameter("lines", "integer"),
            parameter("logs_path", "string"),
            parameter("bandwidth_mbps", "integer"),
            parameter("job_id", "string"),
            P_REGION_ID,
            parameter("locked_language", "zh-CN|en-US", required=True),
        ),
        example=(
            '{"connection_id":"source-record-id",'
            '"job_id":"j-123","region_id":"cn-shanghai",'
            '"locked_language":"zh-CN"}'
        ),
    ),
    command(
        "inspect_client",
        "客户端管理",
        "Inspect the local client directory, configuration, and logs",
        parameters=(
            P_MODE,
            P_OS_TYPE,
            parameter("lines", "integer"),
            parameter("include_config", "boolean"),
        ),
        example='{"mode":"local","lines":30}',
    ),
    command(
        "uninstall_client",
        "客户端管理",
        "Uninstall the SMC client",
        parameters=P_CLIENT_CONNECTION + P_CODE_CONFIRMATION,
        example=(
            '{"connection_id":"source-record-id","locked_language":"zh-CN"}'
        ),
        mutating=True,
        destructive=True,
        confirmation="explicit",
    ),
    command(
        "estimate_cost",
        "分析、修复与验证",
        "Generate the cost estimate and stop for a new user confirmation",
        parameters=(
            parameter("target_region", "string", required=True),
            parameter("system_disk_gb", "integer", required=True),
            parameter("actual_data_gb", "number", required=True),
            parameter("source_region", "string"),
            parameter("data_disks_gb", "array[number]"),
            parameter("net_mode", "0|2"),
            parameter("vpc_id", "string"),
            parameter("vswitch_id", "string"),
            parameter("source_cpu_cores", "integer"),
            P_OS_TYPE,
            parameter("test_run", "only_test|auto_running"),
            parameter("bandwidth_mbps", "integer"),
            parameter("estimated_duration_minutes", "number"),
            parameter(
                "duration_estimate_source",
                "test_run_report",
            ),
            parameter("instance_type", "string"),
            parameter("locked_language", "zh-CN|en-US", required=True),
            parameter("registry_record_id", "string"),
            parameter("gate_purpose", "create_job|start_job"),
            parameter("gate_subject_id", "string"),
        ),
        example=(
            '{"target_region":"cn-hangzhou","system_disk_gb":60,'
            '"actual_data_gb":10,"locked_language":"zh-CN"}'
        ),
    ),
    command(
        "answer_smc_faq",
        "FAQ与知识",
        "Return the full FAQ answer or scope boundary from the verified Server/job_type=0 bundle",
        parameters=(
            parameter("question", "string", required=True),
            parameter("locked_language", "zh-CN|en-US", required=True),
        ),
        example='{"question":"How is SMC billed?","locked_language":"en-US"}',
        success_contract=(
            "top-level ok=true; code-owned terminal message with source links; exit 0"
        ),
    ),
    command(
        "analyze_source",
        "分析、修复与验证",
        "Collect and persist resource usage on the source server",
        parameters=P_SSH_CONNECTION
        + (
            parameter("mode", "local|ssh|manual"),
            parameter("registry_record_id", "string"),
        ),
        example='{"connection_id":"source-record-id"}',
    ),
    command(
        "diagnose_ssh_connection",
        "分析、修复与验证",
        "Perform one controlled SSH handshake and classify the result",
        parameters=P_SSH_CONNECTION + (
            parameter("locked_language", "zh-CN|en-US", required=True),
            parameter("retry_exhausted", "boolean"),
        ),
        example=(
            '{"connection_id":"source-record-id",'
            '"locked_language":"zh-CN"}'
        ),
    ),
    command(
        "prepare_diagnosis",
        "分析、修复与验证",
        "Use available identity or error evidence to resolve the Server bundle and return a full Stage 6 diagnosis",
        parameters=(
            parameter("registry_record_id", "string"),
            parameter("locked_language", "zh-CN|en-US", required=True),
            parameter("diagnosis_kind", "error|performance|post_migration"),
            parameter("resource_identity_status", "unknown|unavailable"),
            parameter("observed_error_code", "string"),
            parameter("observed_error_text", "string"),
        ),
        example=(
            '{"locked_language":"zh-CN","diagnosis_kind":"error",'
            '"resource_identity_status":"unavailable",'
            '"observed_error_code":"S4_105"}'
        ),
        success_contract=(
            "top-level ok=true; code-owned terminal diagnosis with typed next boundary; exit 0"
        ),
    ),
    command(
        "repair_source",
        "分析、修复与验证",
        "Perform one predefined source repair with precondition and postcondition checks",
        parameters=(
            parameter("fix_type", "string", required=True),
        )
        + P_CLIENT_CONNECTION
        + P_CODE_CONFIRMATION,
        example=(
            '{"fix_type":"install_rsync","connection_id":"source-record-id",'
            '"locked_language":"zh-CN"}'
        ),
        mutating=True,
        destructive=True,
        confirmation="explicit",
    ),
    command(
        "verify_target",
        "分析、修复与验证",
        "Run controlled post-migration verification",
        parameters=P_SSH_CONNECTION,
        example='{"connection_id":"target-record-id","os_type":"linux"}',
    ),
    command(
        "prepare_post_migration_verification",
        "分析、修复与验证",
        "Combine evidence from the exact migration record, terminal cloud state, and target instance into a read-only verification report",
        parameters=(
            parameter("migration_registry_record_id", "string", required=True),
            parameter("connection_id", "string", required=True),
            parameter("locked_language", "zh-CN|en-US", required=True),
            P_USER,
            P_PORT,
            P_PASSWORD,
            P_KEY_FILE,
            P_OS_TYPE,
        ),
        example=(
            '{"migration_registry_record_id":"source-record-id",'
            '"connection_id":"target-record-id","locked_language":"zh-CN"}'
        ),
    ),
    command(
        "run_remote_cmd",
        "分析、修复与验证",
        "Run one predefined remote diagnostic command",
        parameters=(parameter("cmd_name", "string", required=True),)
        + P_CLIENT_CONNECTION
        + (parameter("target", "string"),),
        example='{"cmd_name":"test_ssh","connection_id":"source-record-id"}',
    ),
    command(
        "download_file",
        "分析、修复与验证",
        "Download a file directly from the official SMC artifact directory over HTTPS without redirects",
        parameters=(
            parameter("url", "https-url", required=True, sensitive=True),
            parameter("dest", "path", required=True),
            parameter("max_size_mb", "integer"),
        ),
        example='{"url":"https://p2v-tools.oss-cn-hangzhou.aliyuncs.com/smc/run_smc_client.sh","dest":"/tmp/file"}',
        mutating=True,
    ),
)


REGISTRY_COMMANDS = (
    registry_command(
        "registry_load",
        "迁移记录",
        "Read one migration record",
        parameters=(P_ID,),
        example='{"id":"source-record-id"}',
    ),
    registry_command(
        "registry_list",
        "迁移记录",
        "List migration records with an optional status filter",
        parameters=(
            parameter("status", "string"),
            parameter("entry_mode", "guided_migration"),
            parameter("locked_language", "zh-CN|en-US", required=True),
        ),
        example=(
            '{"entry_mode":"guided_migration",'
            '"locked_language":"zh-CN"}'
        ),
    ),
    registry_command(
        "registry_upsert",
        "迁移记录",
        "Create a migration record or merge updates into it",
        parameters=(
            P_ID,
            parameter("region_id", "string"),
            parameter("os_type", "linux|windows"),
            parameter("os_name", "string"),
            parameter("source_id", "string"),
            parameter("source_name", "string"),
            parameter("connection", "object"),
        ),
        example=(
            '{"id":"source-record-id","region_id":"cn-shanghai",'
            '"os_type":"linux"}'
        ),
        mutating=True,
        allow_additional_parameters=True,
    ),
    registry_command(
        "registry_sync",
        "迁移记录",
        "Synchronize a migration record using stable source or job identifiers",
        parameters=(
            parameter("id", "string"),
            parameter("source_id", "string"),
            parameter("job_id", "string"),
        ),
        example=(
            '{"source_id":"s-xxx","job_id":"j-xxx",'
            '"workflow_event":"test_running","status":"testing"}'
        ),
        mutating=True,
        allow_additional_parameters=True,
    ),
    registry_command(
        "registry_checkpoint",
        "迁移记录",
        "Validate and record a workflow stage checkpoint",
        parameters=(
            parameter("stage", "integer:1-7", required=True),
            parameter(
                "action",
                "enter|complete|block|skip|reopen",
                required=True,
            ),
            parameter("id", "string"),
            parameter("source_id", "string"),
            parameter("job_id", "string"),
            parameter("next_stage", "integer:1-7"),
            parameter("locked_language", "zh-CN|en-US", required=True),
            parameter(
                "reason",
                "intent_confirmed|feasibility_completed|test_run_passed|"
                "formal_migration_started|monitoring_started|job_error|"
                "user_paused|repair_succeeded|job_finished|"
                "report_delivery_pending|report_missing|"
                "registry_repair",
            ),
        ),
        example=(
            '{"id":"source-record-id","stage":2,'
            '"action":"complete","next_stage":3,'
            '"locked_language":"zh-CN"}'
        ),
        mutating=True,
    ),
    registry_command(
        "registry_confirm_report_receipt",
        "迁移记录",
        "Complete Stage 7 only after a new user message explicitly acknowledges receipt of the report",
        parameters=(
            parameter("id", "string"),
            parameter("source_id", "string"),
            parameter("job_id", "string"),
            parameter("locked_language", "zh-CN|en-US", required=True),
            parameter(
                "confirmation_text",
                "string",
                required=True,
                sensitive=True,
            ),
        ),
        example=(
            '{"job_id":"j-xxx","locked_language":"zh-CN",'
            '"confirmation_text":"已收到完整报告"}'
        ),
        mutating=True,
        confirmation="explicit",
    ),
    registry_command(
        "registry_reestimate",
        "迁移记录",
        "Preserve source evidence and return from Stage 3 to Stage 2 for a new estimate if parameters change before job creation",
        parameters=(P_ID,),
        example='{"id":"source-record-id"}',
        mutating=True,
    ),
    registry_command(
        "registry_cost_confirm",
        "迁移记录",
        "Record cost approval only after a new user message explicitly confirms the estimate",
        parameters=(
            P_ID,
            parameter("fingerprint", "sha256", required=True),
            parameter("purpose", "create_job|start_job"),
            parameter("subject_id", "string"),
            parameter("confirmation_text", "string", required=True),
        ),
        example=(
            '{"id":"source-record-id","fingerprint":"<sha256>",'
            '"purpose":"create_job","subject_id":"s-xxx",'
            '"confirmation_text":"confirm cost"}'
        ),
        mutating=True,
        confirmation="explicit",
    ),
    registry_command(
        "registry_delete",
        "迁移记录",
        "Delete one local migration record",
        parameters=(
            P_ID,
            parameter("confirm_delete", "boolean:true", required=True),
            parameter("confirm_cloud_binding", "boolean:true"),
        ),
        example=(
            '{"id":"source-record-id","confirm_delete":true,'
            '"confirm_cloud_binding":true}'
        ),
        mutating=True,
        destructive=True,
        confirmation="destructive_double",
    ),
    registry_command(
        "connection_save",
        "连接配置",
        "Save reusable connection metadata and the encrypted SSH password",
        parameters=(
            P_ID,
            parameter("method", "local|ssh|manual", required=True),
            P_HOST,
            P_PORT,
            P_USER,
            parameter("auth_type", "default|password|key"),
            P_PASSWORD,
            P_KEY_FILE,
            parameter("credential_intent", "reuse|replace"),
            P_OS_TYPE,
            parameter("reason", "string"),
        ),
        example='{"id":"source-record-id","method":"local","os_type":"linux"}',
        mutating=True,
        confirmation="credential_notice",
    ),
    registry_command(
        "connection_status",
        "连接配置",
        "Check connection configuration and credential availability",
        parameters=(P_ID,),
        example='{"id":"source-record-id"}',
    ),
    registry_command(
        "connection_delete_credential",
        "连接配置",
        "Delete a saved SSH password",
        parameters=(
            P_ID,
            parameter("confirm_delete", "boolean", required=True),
        ),
        example='{"id":"source-record-id","confirm_delete":true}',
        mutating=True,
        destructive=True,
        confirmation="explicit",
    ),
)


COMMAND_SETS = {
    "smc": SMC_COMMANDS,
    "registry": REGISTRY_COMMANDS,
}

CODE_OWNED_CONFIRMATION_NOTES = (
    "The first call validates the registered inputs and returns the sole code-owned confirmation message; render `message` verbatim and end the turn.",
    "Only a later exact user reply may be copied into `confirmation_text` together with the unchanged arguments in one trusted consumed `<command>_<unique_id>.json` args file; inline confirmation is rejected.",
    "The launcher binds a single-use 30-minute challenge to the argument digest. A mismatch, replay, expiry, or any argument change stops execution and requires a new first call; never compose a substitute confirmation in Assistant prose.",
    "After confirmed execution, code owns the localized atomic result message. When assistant_turn_terminal:true, render message verbatim and stop; start/restart may remain nonterminal only to run their declared bounded wait_source continuation.",
)

_CREATE_MONITOR_INTERVAL_NOTE = (
    "Pass explicitly requested formal reminders as `user_interval_seconds` (1-86400, effective minimum 120) "
    "at creation for `auto_running` or at formal start for `only_test`. Test runs keep a 120-second interval."
)


COMMAND_NOTES: dict[str, tuple[str, ...]] = {
    "get_local_source_id": (
        "With connection_id, code binds only local source identity to that exact Stage 2 record and preserves its current job_id and target region_id. prepare_migration_plan supplies this record ID for every new local migration.",
        "Returned job_id and last_job_region_id are client history observations, not the selected migration's current task. Downstream operations use the exact Registry record; Stage 5/6 formal recovery only verifies its existing SourceId and never syncs client history.",
        "Without connection_id, legacy lookup may sync the historical job and its region. This compatibility form is not the entry point for a new migration of the same source.",
    ),
    "prepare_smc_request": (
        "This is the mandatory first launcher command for a new SMC-domain request when no typed continuation is active. Before it, emit no Assistant text and do not read, list, search, or diagnose from model memory.",
        "The model owns semantic request_kind and minimal facts. Pass request_text unchanged and only literal user/attachment error evidence. Every migration request supplies migration_intent:new for an explicitly separate flow, auto otherwise. Missing intent returns a silent mapping route before Registry access: fill the field from existing user intent and call once, without asking the user again. New intent binds the current Registry revision and original confirmation gates; never invent IDs/revisions.",
        "Code gives exact error evidence priority over the model hint, detects language once, and delegates migration to inspect_migration_context, history to read-only registry_list, FAQ to answer_smc_faq, and troubleshooting to prepare_diagnosis. It creates no second migration state machine.",
        "Use history for local migration records, migration history, or Migration Registry queries; use status for live cloud task progress. History needs no SourceId, JobId, target region, credential probe, or host inspection; code renders the existing Registry history message and stops.",
        "A delegated terminal result keeps its original message_contract; render message verbatim and stop. A nonterminal status/client/post-migration route is silent and permits only the returned next_reference/next_step.",
        "For report_export set report_format=txt for UTF-8 plain text or md for Markdown. When omitted, auto recognizes a plain text request and otherwise defaults to Markdown. Keep the format when selecting a report or providing a legacy message. Pass the quoted report in delivered_reports to select its language. Without a quote, pass the referenced JobId or this conversation's delivered report JobIds. On use_delivered_report_text pass the selected original message for a legacy report. On attach_report use the host attachment channel with the exact returned filename and content, including the original line endings. A download is not a receipt.",
        "For unknown, follow a returned export route or render the clarification verbatim. Never default an uncertain request to Guided Migration. After a typed user-input boundary, execute its returned continuation directly.",
    ),
    "inspect_migration_context": (
        "This is the only normal Stage 1 read entry. It detects language, performs registry_list as the first Registry operation, and then returns the bounded credential, platform, disk-hint, Registry, and initialization decision in one result.",
        "For initial inspection, map source_access, target_region_id, and an explicitly known source_os_type even when the access method is unknown. Copy request_text and manual_reason from a continuation exactly as supplied. On POSIX, pass the launcher's single inline JSON argument and never invent named flags, --args-stdin, stdin, a heredoc, or an args-file write. Windows keeps one consumed inspect_migration_context_<unique_id>.json file.",
        "Completed records are history only and never create a new-migration choice gate. Only unfinished candidates participate in recovery routing; never select a completed record for the current source. Never probe the host or run a raw shell command.",
        "At a Registry choice, render message verbatim and stop. Only the accepted record choice authorizes resume. Choosing manual import only selects the method. Execute the matching next_step.continuations entry with its structured context unchanged. Never rerun inspection from the short choice reply, reconstruct a record ID or Registry revision, or issue registry_list separately.",
        "For SSH or manual-import missing information, render message verbatim and end the turn. If Windows prevents SSH import, wait for the accepted manual-import reply and never request SSH credentials. After the reply, execute only next_step.continuations.provided.next_step by combining its fixed arguments with the named user fields and defaults; do not issue separate target, source, or credential questions.",
        "For a new migration request, prepare_smc_request delegates here directly. For a typed continuation, call it only when that continuation names it. Do not search files or read launcher core, command-reference, detect_platform.md, detect_credentials.md, or this generated card first.",
        "Copy an executable next_step.arguments object unchanged into the named registered tool. A terminal result owns its user boundary and forbids another launcher operation in the same turn.",
    ),
    "resume_migration_record": (
        "Call only when inspect_migration_context returns this exact command for a selected unfinished Stage 3-7 record. Copy next_step.arguments unchanged; do not read workflow, command-reference, command cards, directories, or Registry lists first.",
        "The command loads the exact Registry record, validates resume_stage, job_id, and persisted target region, then delegates one existing query_workflow_progress decision. It does not create another migration state machine or bypass any confirmation gate.",
        "If the same job has one incomplete shadow record, code selects only the unique Stage 3-7 record with matching persisted region and valid test_run_mode; multiple complete candidates still fail closed without merging or deleting records.",
        "Every result is terminal for the current assistant turn. Render message verbatim and stop; never call list_jobs, registry_list, estimate_cost, registry_sync, reset_deleted_job, or a raw shell search afterward unless a later code-owned next_step names a registered command.",
    ),
    "initialize_migration_context": (
        "Call only when the immediately preceding inspect_migration_context next_step names this command. For local or a complete manual context, copy next_step.arguments unchanged. For SSH or a manual missing-information continuation, combine fixed arguments with only the latest user fields named by required_input, applying SSH root/22 defaults only to SSH.",
        "Registry concurrency is code-owned. Never invent or calculate expected_registry_revision, read Registry files, or run a separate registry_list/hash command; copy it only when the exact code-owned continuation provides it. The initializer atomically reuses an exact context, creates after a valid selection, and otherwise returns to the Registry choice boundary.",
        "A start_new continuation is executable only when copied unchanged from inspect_migration_context. A single mismatched-record choice is bound by selected_registry_record_id; an explicit new request or multiple-record choice is bound by the code-owned expected_registry_revision snapshot. Never invent, calculate, omit, or reuse either value for another request.",
        "The command atomically initializes or reuses one local, SSH, or manual Stage 1 Registry record. Manual initialization stores no source identity or host facts, generates the platform-specific script, and returns a SourceId-only continuation bound to the same record. It does not call a cloud write API, advance beyond Stage 1, or consume any migration confirmation.",
        "SSH password or key input uses one consumed initialize_migration_context_<unique_id>.json args file; passwordless default authentication may use inline JSON.",
        "Do not call connection_save, registry_upsert, detect_platform, or detect_credentials around this command on the normal path.",
        "Local/SSH success returns prepare_migration_plan directly. If a newly supplied Windows platform triggers a manual-import choice, render the message and wait for the accepted reply. After the manual script returns a success-line SourceId, execute only next_step.continuations.provided.next_step with its fixed arguments and manual_source_id.",
    ),
    "detect_language": (
        "Put only the first migration request under the exact `request_text` key in a private consumed one-shot args file; no other key is accepted.",
        "Run the selected SMC wrapper exactly once on the normal path immediately after reading this card. Never emit equivalent or parallel detect_language calls; any ok result exhausts this command for the conversation.",
        "Only after one handled validation error, retry it at most once using this unchanged card, sequentially and with corrected arguments; never reuse the rejected argument shape; never try `text`, `message`, `--help`, direct Python, a directory change, or another launcher prefix.",
        "If the corrected retry fails, render its `message` verbatim and stop. An approval request or non-JSON result stops immediately without an alternate command.",
    ),
    "prepare_migration_entry": (
        "Put only the first migration request under the exact `request_text` key in a private consumed one-shot args file; inline JSON and every other key are forbidden.",
        "This one read-only command owns language detection and the first Registry operation. On its normal path, never call detect_language or registry_list separately, in parallel, or afterward.",
        "Use the literal filename `prepare_migration_entry_request-1.json` (or the same pattern with a different literal counter). Never generate a filename with `$()`, backticks, an environment variable, a shell expression, or another command.",
        "Do not read, list, stat, test, probe, or otherwise inspect the selected wrapper. Write the args file and execute the wrapper directly; its bootstrap owns integrity and executable checks.",
        "Before this result, never search, enumerate, or discover Skill files and never read the launcher core or command index. A nonterminal result returns the exact `entry_route.next_reference`; read only that file next without a filesystem search.",
        "Read this card exactly once, create exactly one uniquely named args file exactly once, then immediately run the selected SMC wrapper exactly once. Never reread this card or rewrite/recreate that file. Any ok result exhausts this command; only one handled validation error permits one sequential retry with corrected arguments and a new one-shot args file.",
        "Use `prompt_instruction` for every later Agent prompt. When `entry_route.reply_required:true`, render `message` verbatim and stop; otherwise follow `entry_route.next_action` without asking the user to continue.",
        "An approval request, non-JSON result, Registry integrity failure, or second handled failure stops immediately without an alternate launcher path.",
    ),
    "query_job": (
        "When ClientRecoveryAssessment.status is client_diagnosis_required, do not claim healthy or recovered from Running alone; call diagnose_client_logs for the exact job and region.",
        "Use DisplayTimes for user-visible task timestamps. They are formatted by code in the current runtime timezone; never ask the model to convert raw cloud timestamps.",
    ),
    "query_test_run_reports": (
        "Use each report's DisplayTimes for user-visible start and completion timestamps; never ask the model to convert raw cloud timestamps.",
    ),
    "list_jobs": (
        "Pass an exact confirmed target `region_id`; omission returns a code-owned user-input boundary and never falls back to a default region.",
        "Omit status for all states; Running means formal migration in progress and TestRunning means a test run in progress. Unsupported status values return INVALID_JOB_STATUS before any cloud query; never interpret an invalid filter as no jobs.",
        "The command checks region identity and filters source_id/status across at most 100 API pages. page_size (1–50, default 50) controls each request, not the result limit. Incomplete or inconsistent pages return JOB_LIST_INCOMPLETE without partial rows; never interpret that error as no jobs or paginate with extra launcher calls.",
        "For a user-visible list, render the returned terminal `message` verbatim; the command owns rows, missing values, and the empty-list result.",
    ),
    "prepare_completion_report": (
        "Use only when the exact Migration Registry record has resume_stage:5 from finished monitoring or resume_stage:7 for pending report delivery.",
        "A record with resume_stage:null is workflow-complete: the command returns code-owned WORKFLOW_ALREADY_COMPLETED before any cloud or report query. Render message verbatim and stop; only an explicit report_missing reopen restores resume_stage:7.",
    ),
    "list_sources": (
        "Migration sources are account-level global objects; do not pass `region_id`.",
        'Defaults to `page_number:1`, `page_size:10`, and `detail_level:"compact"`.',
        "Follow `pagination.has_more` for another page; use `get_source_detail` for one selected source and never use an account-wide full result to identify the current machine.",
        "For a user-visible list, render the returned terminal `message` verbatim; internal source matching continues to consume structured `data` and `pagination`.",
    ),
    "wait_source": (
        "Migration sources are account-level global objects; do not pass `region_id`.",
        "For recovery after `start_client` or `restart_client`, pass `recovery_mode:true`, the exact Registry `source_id`, and `desired_states:[\"Available\",\"Online\"]`; this bounded wait supports local sources and resumes through Registry instead of restarting Stage 2.",
        "With an SSH connection, the command reads the exact SourceId from that target client's `client_data`; it never selects the latest account source.",
        "With a manual connection, pass the exact `source_id` from the source-side successful import line; omitting it returns `MANUAL_SOURCE_ID_REQUIRED`.",
    ),
    "get_source_detail": (
        "Migration sources are account-level global objects; do not pass `region_id`.",
        "This is a one-shot detail query, not a polling primitive; after client start/restart use one bounded `wait_source` call instead of chaining it with sleep or repeatedly calling it.",
    ),
    "start_client": (
        "On success, immediately follow the returned `next_operation` and call `wait_source` with the exact Registry `source_id`; never add raw sleep, timeout, shell chaining, or repeated `get_source_detail` polling.",
        "If the host tool times out or returns no valid launcher JSON, call `check_client_status` once; RUNNING routes to the same bounded `wait_source`, while any other result is reported without raw polling.",
    ),
    "restart_client": (
        "For source recovery, omit `restart_reason` or pass `source_recovery`; the launcher checks status before confirmation and returns a terminal no-op when the client is already RUNNING. Use `explicit_user_request` only when the user explicitly asked to restart a running client; never use it to bypass recovery preconditions after an API or source-state error.",
        "On success, immediately follow the returned `next_operation` and call `wait_source` with the exact Registry `source_id`; never add raw sleep, timeout, shell chaining, or repeated `get_source_detail` polling.",
        "Use a host execution timeout of at least 90 seconds. If the host still returns no valid launcher JSON, call `check_client_status` once; RUNNING routes to the same bounded `wait_source`, while any other result is reported without raw polling.",
    ),
    "delete_source": (
        "Migration sources are account-level global objects; do not pass `region_id`.",
    ),
    "prepare_source_import": (
        "Atomic fallback only: use this read-only confirmation owner only when prepare_migration_plan explicitly names that recovery route; the normal bounded path must not call it.",
        "Return `message` verbatim and end the turn. Only the requested exact phrase in a later new user message authorizes one import command.",
    ),
    "import_source_via_ssh": (
        "Atomic fallback only: call this mutation only when prepare_migration_plan explicitly names it as recovery; never replace the normal aggregate continuation with it.",
        "Pass only the requested exact phrase from the later new user message verbatim as `confirmation_text`.",
    ),
    "import_local_source": (
        "Atomic fallback only: call this mutation only when prepare_migration_plan explicitly names it as recovery; never replace the normal aggregate continuation with it.",
        "Pass only the requested exact phrase from the later new user message verbatim as `confirmation_text`.",
    ),
    "generate_import_script": (
        "Supply only the platform, language and optional source label. Legacy token arguments are ignored; the command prompts on the source.",
        "Render `message` verbatim and end the turn; it already contains the exact generated command and the complete manual instructions.",
        "Never prefix or suffix the message, and do not add a credential reminder after it.",
    ),
    "prepare_migration_plan": (
        "Use only after registry_list ran alone and one Registry record plus connection were selected or created.",
        "Omitted disk parameters use the exact bound source capacities as a no-shrink default; an explicit empty data_disks_gb is not the same as omission.",
        "At the creation-cost boundary, use only next_step.continuations.confirmed.next_step after the later accepted reply; add the exact latest user message as confirmation_text and do not read another card or workflow.",
        "This is a bounded Stage 1-2 facade over the original atomic commands; Registry resume_stage remains authoritative and Stage 3-7 always returns to the original workflow. For SSH, it owns import, exact remote SourceId reading, one controlled diagnosis after a read failure, and at most one SourceId-only retry; never call connection_status, diagnose_ssh_connection, or wait_source around it or replay installation after an identity-read failure.",
        "It never consumes cost confirmation or creates a job. Render its terminal message verbatim and obey only its machine-readable next_step after a later user message when required.",
        "At a source-import confirmation, render message verbatim and end the turn. After the later accepted reply, execute next_step.continuations.confirmed.next_step exactly once: copy its arguments, add only the exact latest user message as confirmation_text according to required_input, and do not read another card or workflow or switch to an atomic command unless the aggregate explicitly names that atomic fallback recovery operation.",
        "Do not persist or infer a second guided/fast-path state; replay is determined only from the existing source identity, source_analysis, cost_gate, and workflow stage.",
    ),
    "create_job_from_confirmed_plan": (
        "The creation estimate discloses that SMC receives source diagnostic logs by default. Do not submit a job if the user declines.",
        "Execute prepare_migration_plan.next_step.continuations.confirmed.next_step exactly once after the accepted later reply. Copy its fixed arguments and add the exact latest user message as confirmation_text.",
        _CREATE_MONITOR_INTERVAL_NOTE,
        "On POSIX, pass this minimal object as inline JSON; do not read a command card or workflow and do not write an args file. The command reconstructs every target parameter from the Registry cost gate and delegates the original create_job atomically.",
        "Omit monitoring_mode unless the caller explicitly disables background monitoring or trusted host policy requires a specific supported mode.",
        "The direct create_job command remains the atomic fallback and keeps its one-shot args-file confirmation contract.",
    ),
    "analyze_source": (
        "A manual connection uses the bound SourceId and returns a conservative source-capacity upper bound; it never asks the user to run raw disk commands.",
        "The manual upper bound is valid for cost estimation only and cannot authorize disk shrink.",
    ),
    "create_job": (
        "A unique Migration Registry binding and matching stage/cost gate are mandatory, including atomic recovery. No standalone mutation is permitted. "
        "Cost confirmation must exactly match the code-presented purpose-specific reply; negated, quoted, or appended text is rejected. "
        "Always creates an ECS image. Do not pass `target_type`; compatibility value `Image` is tolerated.",
        "Omitted `test_run` resolves to `only_test`. Code requires the dedicated exact automatic-formal-migration authorization for `auto_running`. "
        + _CREATE_MONITOR_INTERVAL_NOTE,
        "`net_mode:0` is the default and forbids VPC fields; `net_mode:2` requires both exact `vpc_id` and `vswitch_id`.",
        "Usage fields are top-level. Omitted usage reuses the saved `analyze_source` result. "
        "Creation enables source diagnostic log uploads to SMC by default. Set `replication_parameters.upload_logs_enable=false` to disable them.",
        "After the code-owned estimate, write the exact later new user confirmation as `confirmation_text` in one trusted consumed `create_job_<unique_id>.json` and invoke `--args-file`; `only_test` uses the cost phrase, while `auto_running` requires the returned cost-plus-automatic-formal-migration phrase. Inline confirmation JSON is rejected. Scheduled monitor turns must never create this file. Do not call `registry_cost_confirm` or `registry_checkpoint` first.",
        "A guided call requires `locked_language`; normally omit `monitoring_mode` and `trusted_runtime_identity`. The default `auto` mode uses a uniquely host-verified scheduler capability when available and otherwise selects `manual_query` with zero launcher budget. Pass `manual_query` only when the caller explicitly disables background monitoring or trusted host policy requires interactive checks; never copy it as the normal Guided Migration default.",
        "The confirmed call is atomic and must run once. An exact accidental replay returns `idempotent_replay:true` without another cloud mutation; on any other gate error, stop and never ask for the same confirmation again.",
    ),
    "estimate_cost": (
        "`source_region` is accepted only when the source infrastructure location was independently confirmed.",
        "`net_mode:0` forbids VPC fields; `net_mode:2` requires exact target-region `vpc_id` and `vswitch_id`, which are bound into the confirmation fingerprint.",
        "For a guided migration, require `status:confirmation_required` and `message_contract.render:verbatim_terminal`; the complete assistant output must equal returned `message` byte-for-byte, then end the turn immediately.",
        "Guided output intentionally omits `summary`, `details`, and `cost_message`; never derive, repeat, summarize, prefix, or suffix prices from machine fields.",
        "`requires_new_user_message:true` rejects every user message received before this estimate; do not call any other operation in the same assistant turn.",
        "Never add a static price.",
    ),
    "answer_smc_faq": (
        "Use only for a general Server/job_type=0 product fact or FAQ. Pass the user's natural-language question; never pass an intent key, knowledge_id, or legacy sequence number.",
        "Render `message` verbatim and stop. The command owns matching, localization, scope boundaries, evidence-insufficient handling, and source links.",
        "Current job status, migration plan changes, OS migration, and troubleshooting follow the typed boundary or their existing workflow; never answer them from model memory.",
    ),
    "monitor_tick": (
        "When next_interval_seconds is null, another tick owns the decision. Return message without calling the scheduler.",
        "Active equivalent ticks retain exclusive ownership until exit, independently of the 60-second completed-result cache. Guard failures never execute an unprotected tick. "
        "A host-verified Claw scheduler replays the first code-owned result for equivalent arguments within 60 seconds, so an accidental duplicate launcher call sends no second SMC query. Generic Agent behavior is unchanged.",
        "Every result sets `assistant_turn_terminal:true`, `additional_launcher_operations_allowed:false`, `launcher_operation_budget_remaining:0`, and `message_contract.render:verbatim_terminal`; never use exec again in that scheduled turn.",
        "Perform only the listed scheduler operations. Return `message` verbatim. For a deferred monitor, `announce` returns it immediately; `verify` follows the plan’s current-job receipt check and silent cleanup.",
        "`requires_new_user_message:true` rejects every prior or scheduled-task message as formal-start authorization.",
    ),
    "registry_confirm_report_receipt": (
        "Use only the exact explicit receipt from a later new user message after the complete report was rendered; scheduled monitor turns and Assistant-authored text are invalid.",
        "Put `confirmation_text` plus one exact record identity and `locked_language` in a trusted consumed one-shot args file. Inline JSON is rejected and the text is never persisted.",
        "Generic `registry_checkpoint` rejects `report_delivered`; this command alone owns that Stage 7 completion and returns a verbatim terminal acknowledgement.",
    ),
    "query_workflow_progress": (
        "Use for an exact-job progress request when no verified persistent scheduler is active. Omit region_id unless already verified: code resolves the exact Registry job_id match internally. Do not run a separate registry_list to obtain it; the complete decision takes one launcher operation.",
        "A completed Stage 7 record with resume_stage:null uses a read-only live query, returns current Status/Progress/RegionId/ImageId, and preserves Registry. It never reopens Stage 7, prepares a report, or runs scheduler cleanup. Missing ImageId remains uncaptured; API errors stop as query failures.",
        "It may reconcile an ambiguous Ready state with test-run reports, persist cloud-owned Registry progress, and prepare the formal-start cost gate, but it never starts a migration or creates/updates/removes a scheduler task.",
        "Every result is terminal for the current assistant turn. Render `message` verbatim with nothing before or after it; never call `query_job`, `query_test_run_reports`, or another launcher operation in the same turn.",
        "When `requires_new_user_message:true`, only a later new user message may authorize formal migration.",
    ),
    "prepare_monitor_plan": (
        "Normally omit `trusted_runtime_identity`; the launcher adapter selects a uniquely host-verified scheduler capability without model brand inference.",
        "The optional identity is compatibility-only and must match the host capability when supplied; a JSON value alone is untrusted.",
        "When the trusted scheduler schema exposes one atomic monitor adapter, pass this complete unchanged result plus verified binding once; do not issue separate create or readback calls.",
        "Copy the selected plan variant’s `cron_job_base` without removing `payload.lightContext:true`; a persisted false or missing value is a routing failure and the new monitor must be removed.",
        "Apply the host-verified `claw_binding_contract.bound_transcript` to the creating conversation. Native OpenClaw requires current + announce and a conversation-only delivery preview. External announce requires an exact channel and recipient.",
        "On Windows this may create the trusted persistent non-sensitive monitor args file returned in the plan.",
    ),
    "start_job_from_confirmed_plan": (
        "Only for an explicit reminder interval requested for this formal migration, include user_interval_seconds (1-86400, minimum effective 120). Otherwise omit it. Keep the exact confirmation separate.",
        "Normal Stage 4 route only: after monitor cleanup use monitor_tick.post_cleanup_next_step, or on a direct/manual estimate use estimate_cost.next_step; execute its confirmed continuation once after the accepted later reply, copy fixed arguments, and use the exact latest user message as confirmation_text.",
        "On POSIX, pass this minimal object as inline JSON; do not read a command card or workflow and do not write an args file. The command reconstructs the job and region from the Registry cost gate and delegates the original start_job atomically.",
        "If the selected record is an incomplete shadow or its formal estimate is missing/invalidated, this same command performs one bounded mainline reconciliation and returns a fresh terminal cost confirmation or recovery boundary. It never reuses the current confirmation for a newly generated estimate; render message verbatim, stop, and require the declared later new user reply.",
        "Omit monitoring_mode unless the caller explicitly disables background monitoring or trusted host policy requires a specific supported mode.",
        "The direct start_job command remains the atomic fallback and keeps its one-shot args-file confirmation contract.",
    ),
    "start_job": (
        "Only for an explicit reminder interval requested for this formal migration, include user_interval_seconds (1-86400, minimum effective 120). Otherwise omit it. Keep the exact confirmation separate.",
        "A unique Migration Registry binding and matching stage/cost gate are mandatory, including atomic recovery. No standalone mutation is permitted. "
        "Cost confirmation must exactly match the code-presented purpose-specific reply; negated, quoted, or appended text is rejected. "
        "Copy returned `resolved_start_parameters` unchanged, add the exact later new formal-start `confirmation_text`, write one trusted consumed `start_job_<unique_id>.json`, and invoke `--args-file`. Never supply or reconstruct a cost fingerprint; start_job derives it from Registry. Inline confirmation JSON is rejected. Scheduled monitor turns must never create this file. Do not preconfirm or call `prepare_monitor_plan` separately.",
        "A guided call requires `locked_language`; normally omit `monitoring_mode` and `trusted_runtime_identity`. The default `auto` mode selects a uniquely host-verified scheduler or safely falls back to `manual_query`. Pass `manual_query` only when the caller explicitly disables background monitoring or trusted host policy requires interactive checks; never copy it as the normal Guided Migration default.",
        "After success, obey only returned `MonitorPlan`: scheduler mode permits its Cron work, while manual-query mode waits for a later progress request; launcher budget is zero.",
        "An exact accidental replay after the start gate was consumed returns `idempotent_replay:true` without calling the cloud API again.",
    ),
    "retry_test_run": (
        "Use only for the exact Registry Stage 3 record, or Stage 6 record with return_stage=3, when the same cloud job is TestNotPass.",
        "Render the first call's code-owned message verbatim and stop; pass only a later exact user reply as confirmation_text.",
        "A successful retry calls StartReplicationJob with testRun:true, keeps the same JobId, returns to Stage 3, and provides the sole test-run MonitorPlan.",
        "Never estimate cost, call start_job/retry_job, checkpoint Stage 3 manually, or delete/recreate the task for this recovery.",
    ),
    "retry_job": (
        "Use only for the exact Registry Stage 6 record with return_stage=5 when the same cloud job is InError.",
        "Render the first call's code-owned message verbatim and stop; pass only a later exact user reply as confirmation_text.",
        "A successful retry returns the record to Stage 5 and provides the sole formal MonitorPlan; it never reopens or bypasses the original start_job cost gate.",
    ),
    "reset_deleted_job": (
        "Use only after the user chose rebuild and the exact Stage 4 test-passed job or Stage 5/6 formal job was deleted outside the activation-token runtime.",
        "In resumed or new conversations, an absent exact cloud JobId must route here while preserving the selected Registry record; never use registry_delete, registry_upsert, or a fresh Stage 1 flow.",
        "The command verifies that the exact cloud JobId is absent before clearing job evidence and returning the same source record to Stage 2.",
        "Render the first call's terminal message verbatim; only a later exact confirmation may execute next_step.continuations.confirmed.next_step with its fixed arguments plus confirmation_text, reset the record, and reopen the normal plan/cost gate. Do not read a command card or search for a reset command between those turns.",
    ),
    "diagnose_client_logs": (
        "The command owns the complete localized terminal message; render `message` verbatim and stop without rebuilding any field.",
        "Use one access scenario: `local_direct`, `ssh_remote`, or `manual_user_execution`.",
        "For speed or stalled-progress questions, pass the exact job_id and region_id; the command atomically queries ReplicationParameters before reading logs, and query_job alone is incomplete evidence.",
        "Raw follow-up output is limited to 12 KiB per file and 64 KiB total.",
        "For 8080/8703 failures while the exact job is still Running, obey `network_recovery_guidance`: attribute only a path failure, wait for client retry and recheck, and never suggest stop/recreate or promise a new transit instance. Escalate only after retry exhaustion and exact InError evidence.",
        "When runtime_recovery_evidence.status is active_transfer_observed_after_error, report that transfer has resumed after the retained log error; do not call the current attempt failed, and do not call it fully healthy before progress or completion evidence.",
    ),
    "prepare_diagnosis": (
        "With an exact Registry record, code owns the single Job query, conditional report, exact-code Server Bundle resolution, conditional client status/log evidence, and the final second resolution.",
        "A Registry record with an exact SourceId but no JobId continues directly as source-bound product-guidance diagnosis; do not ask for identity again or invent a job association.",
        "Without a usable JobId or SourceId, call once with resource_identity_status:unknown so code asks the identity question exactly once. If the user says no ID exists or the failure happened before source import completed, execute only next_step.continuations.unavailable.next_step; never select another Registry record by recency, timestamp, host, or symptom.",
        "The unavailable continuation accepts only literal user-provided error evidence. It returns reviewed product guidance with cloud_evidence_verified:false and never claims that a cloud job recovered, succeeded, or can be ignored. Unknown or missing evidence asks for an exact code, complete error text, or client Logs directory without requiring a resource ID.",
        "Render `message` verbatim and stop. Never inspect Bundle JSON, load legacy error Markdown, invent a category, translate guidance, or replace an unknown exact code with broad symptom keywords.",
        "Obey only the returned typed `next_step`. A `user_input` boundary never authorizes a repair in the same turn; post-migration diagnosis remains Server/job_type=0 and returns to verification.",
    ),
    "diagnose_ssh_connection": (
        "The command owns the complete localized terminal message for success, classified failure, dependency absence, and Windows automatic-SSH boundaries.",
        "Set retry_exhausted:true only after one corrected retry of the original controlled operation failed; code then routes directly to manual import.",
        "Render message verbatim and stop; never rebuild checks, expose stderr, or suggest a raw probe.",
    ),
    "prepare_post_migration_verification": (
        "Use only after Stage 7 report delivery completed and the user identified a target ECS connection created from the migrated image.",
        "The command is read-only and owns the complete localized terminal message; render message verbatim and stop.",
        "It never authorizes cleanup. Only a later explicit cleanup request may enter post_migration_cleanup.",
    ),
    "registry_list": (
        "For a new migration-record/history request, call prepare_smc_request with request_kind:history; entry code invokes registry_list with the detected language and renders its terminal message.",
        "For a new migration request, prepare_smc_request delegates to inspect_migration_context, which owns the first Registry read. Do not call registry_list separately before or after request entry.",
        "Direct registry_list is only for a code-named atomic fallback or typed continuation. Copy its supplied arguments; entry_mode:guided_migration is a compatibility mode, never an alternative new-request entry, and must not filter status.",
        "For a code-named direct query, inspect `entry_route`; when `reply_required:true` or the result is terminal, render `message` verbatim and stop. Otherwise obey its typed next_step without asking the user to continue.",
        "Never rebuild the history table or convert raw timestamps in model prose; the message already uses code-generated display_times in the current runtime timezone.",
    ),
    "registry_upsert": (
        "Additional validated record fields are accepted; direct checkpoint fields and code-owned test-run performance evidence are rejected.",
        "For Guided Migration, reuse the exact same id previously passed to connection_save; there is no separate connection_id link between two Registry records.",
        "Persist the target region only as region_id; never use target_region or target_region_id. The connection field, when supplied, must be an object such as {\"method\":\"local\"}, never a string.",
    ),
    "registry_cost_confirm": (
        "Cost confirmation must exactly match the code-presented purpose-specific reply; negated, quoted, or appended text is rejected. "
        "Call only from an assistant turn triggered by a new `role:user` message received after the pending estimate message was rendered.",
        "Pass that latest user message verbatim as `confirmation_text`; code requires purpose-specific wording and stores only its SHA-256 evidence hash.",
        "For `auto_running`, a generic cost confirmation is invalid; code accepts only the exact cost-plus-automatic-formal-migration authorization returned by the current estimate.",
        "Never reuse an earlier installation, import, parameter, or generic confirmation for a later cost gate.",
    ),
    "registry_sync": (
        "Additional validated record fields are accepted; direct checkpoint fields are rejected.",
        "Repair Registry state without retrying an already-successful cloud mutation.",
    ),
    "registry_reestimate": (
        "Use only before create_job when Stage 3 parameters differ from the confirmed Stage 2 estimate.",
        "Preserves source identity and analysis; never replace it with checkpoint, upsert, or delete operations.",
    ),
    "registry_delete": (
        "Never use deletion as workflow repair; it requires a current explicit user request.",
        "A delete/rebuild request for an absent persisted Stage 4/5/6 JobId routes to reset_deleted_job and never authorizes erasing the Registry record.",
        "A job-bound record additionally requires confirmation that the cloud task remains untouched.",
    ),
    "connection_save": (
        "Inline JSON is allowed only without password/private-key material; sensitive input uses a consumed one-shot args file.",
    ),
}


# Single ownership registry for user-visible workflow boundaries. This is not a
# workflow state machine: it records who fills dynamic output fields and which
# existing command/adapter owns the renderer.
USER_OUTPUT_CONTRACTS: dict[str, dict[str, Any]] = {
    "smc_request_kind_clarification": {
        "owner": "code", "command": "prepare_smc_request",
        "renderer": "_render_smc_request_kind_clarification", "terminal": True,
    },
    "missing_information": {
        "owner": "code", "command": "prepare_migration_plan",
        "renderer": "_render_prepare_plan_missing_information", "terminal": True,
    },
    "manual_import": {
        "owner": "code", "command": "generate_import_script",
        "renderer": "generate_import_script.message", "terminal": True,
    },
    "registry_entry_choice": {
        "owner": "code", "command": "registry_list",
        "renderer": "_guided_entry_choice_message", "terminal": True,
    },
    "registry_history": {
        "owner": "code", "command": "registry_list",
        "renderer": "_registry_history_message", "terminal": True,
    },
    "migration_record_resume": {
        "owner": "code", "command": "resume_migration_record",
        "renderer": "_render_resume_record_blocked_message or delegated query_workflow_progress.message",
        "terminal": True,
    },
    "source_list": {
        "owner": "code", "command": "list_sources",
        "renderer": "_render_source_list_message", "terminal": True,
    },
    "job_list": {
        "owner": "code", "command": "list_jobs",
        "renderer": "_render_job_list_message", "terminal": True,
    },
    "ssh_diagnosis": {
        "owner": "code", "command": "diagnose_ssh_connection",
        "renderer": "_attach_ssh_diagnosis_contract", "terminal": True,
    },
    "client_log_diagnosis": {
        "owner": "code", "command": "diagnose_client_logs",
        "renderer": "_attach_client_log_output_contract", "terminal": True,
    },
    "performance_diagnosis": {
        "owner": "code", "command": "prepare_diagnosis",
        "renderer": "_render_performance_diagnosis_message", "terminal": True,
    },
    "stage6_error_diagnosis": {
        "owner": "code", "command": "prepare_diagnosis",
        "renderer": "_render_prepare_diagnosis_message", "terminal": True,
    },
    "faq_answer": {
        "owner": "code", "command": "answer_smc_faq",
        "renderer": "_render_smc_faq_message", "terminal": True,
    },
    "exact_progress_query": {
        "owner": "code", "command": "query_workflow_progress",
        "renderer": "query_workflow_progress.message", "terminal": True,
    },
    "completion_report": {
        "owner": "code", "command": "prepare_completion_report",
        "renderer": "_render_completion_report_message", "terminal": True,
    },
    "post_migration_verification": {
        "owner": "code", "command": "prepare_post_migration_verification",
        "renderer": "_render_post_migration_verification_message", "terminal": True,
    },
    "confirmed_atomic_operation": {
        "owner": "code", "command": "__common_confirmed_mutation__",
        "renderer": "_attach_code_owned_operation_result", "terminal": True,
    },
    "scheduler_setup": {
        "owner": "host", "command": "__scheduler_adapter__",
        "renderer": "cron.apply_smc_monitor.message", "terminal": True,
    },
    "import_mode_choice": {
        "owner": "model_semantic", "command": "",
        "renderer": "assets/import-mode.txt", "terminal": True,
        "reason": "The user must semantically choose current, remote, or existing source before a unique tool input exists.",
    },
}


def validate_user_output_contracts() -> list[str]:
    problems: list[str] = []
    registered = {
        spec.name for specs in COMMAND_SETS.values() for spec in specs
    }
    allowed_owners = {"code", "host", "user", "model_semantic"}
    special_commands = {
        "__common_confirmed_mutation__", "__scheduler_adapter__",
    }
    for scenario, contract in USER_OUTPUT_CONTRACTS.items():
        owner = contract.get("owner")
        command_name = str(contract.get("command") or "")
        renderer = str(contract.get("renderer") or "")
        if owner not in allowed_owners:
            problems.append(f"output {scenario}: unknown owner {owner}")
        if not renderer:
            problems.append(f"output {scenario}: renderer is required")
        if owner == "code" and (
            not command_name
            or command_name not in registered | special_commands
        ):
            problems.append(
                f"output {scenario}: code owner lacks registered command"
            )
        if owner == "host" and command_name != "__scheduler_adapter__":
            problems.append(
                f"output {scenario}: host owner must bind the scheduler adapter"
            )
        if owner == "model_semantic" and not str(contract.get("reason") or ""):
            problems.append(
                f"output {scenario}: model_semantic owner lacks retained reason"
            )
        if not isinstance(contract.get("terminal"), bool):
            problems.append(f"output {scenario}: terminal must be boolean")
    return problems


def get_commands(kind: str) -> tuple[CommandSpec, ...]:
    try:
        return COMMAND_SETS[kind]
    except KeyError as exc:
        raise ValueError(f"unknown command registry kind: {kind}") from exc


def command_names(kind: str) -> tuple[str, ...]:
    return tuple(spec.name for spec in get_commands(kind))


def _next_step_required_input(payload: Mapping[str, Any]) -> dict[str, Any]:
    direct = payload.get("next_operation_args")
    if isinstance(direct, dict):
        return dict(direct)
    required = payload.get("required_input")
    if isinstance(required, dict):
        return dict(required)
    if isinstance(required, list):
        return {"fields": required}
    if isinstance(required, str) and required:
        return {"field": required}
    return {}


def _next_step_reason_code(payload: Mapping[str, Any], kind: str) -> str:
    existing = payload.get("reason_code") or payload.get("error_code")
    if isinstance(existing, str) and existing.strip():
        return re.sub(r"[^A-Za-z0-9]+", "_", existing).strip("_").upper()
    return {
        "command": "NEXT_COMMAND_AVAILABLE",
        "user_input": "USER_INPUT_REQUIRED",
        "render": "RENDER_REQUIRED",
        "workflow_route": "WORKFLOW_ROUTE_SELECTED",
        "scheduler_action": "SCHEDULER_ACTION_REQUIRED",
        "none": "NO_FURTHER_ACTION",
    }[kind]


def _classify_next_operation(name: str) -> str:
    if not name:
        return "none"
    registered = {
        command_name
        for command_kind in COMMAND_SETS
        for command_name in command_names(command_kind)
    }
    if name in registered:
        return "command"
    if name in _USER_INPUT_OPERATIONS:
        return "user_input"
    if name in _RENDER_OPERATIONS:
        return "render"
    if name in _SCHEDULER_OPERATIONS:
        return "scheduler_action"
    return "workflow_route"


def attach_typed_next_step(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Add and validate the additive public next-step contract.

    Legacy ``next_operation`` fields remain unchanged for compatibility.  A
    command next step is executable only when its name is registered; every
    other value is explicitly classified as a non-command boundary.
    """
    result = dict(payload)
    existing = result.get("next_step")
    if existing is None:
        operation = str(result.get("next_operation") or "").strip()
        kind = _classify_next_operation(operation)
        if not operation and (
            result.get("confirmation_required") is True
            or result.get("requires_new_user_message") is True
        ):
            kind = "user_input"
            operation = "provide_required_input"
        result["next_step"] = {
            "kind": kind,
            "name": operation,
            "required_input": _next_step_required_input(result),
            "reason_code": _next_step_reason_code(result, kind),
        }
        return result

    if not isinstance(existing, dict):
        raise NextStepContractError(
            "NEXT_STEP_CONTRACT_INVALID: next_step 必须是对象。"
        )
    kind = str(existing.get("kind") or "")
    name = str(existing.get("name") or "")
    required_input = existing.get("required_input")
    reason_code = str(existing.get("reason_code") or "")
    if kind not in NEXT_STEP_KINDS:
        raise NextStepContractError(
            f"NEXT_STEP_CONTRACT_INVALID: 未知 next_step.kind: {kind or '<empty>'}。"
        )
    if kind == "command":
        registered = {
            command_name
            for command_kind in COMMAND_SETS
            for command_name in command_names(command_kind)
        }
        if name not in registered:
            raise NextStepContractError(
                f"NEXT_STEP_CONTRACT_INVALID: command 未注册: {name or '<empty>'}。"
            )
        additive_fields = {
            "launcher": existing.get("launcher"),
            "tool": existing.get("tool"),
            "arguments": existing.get("arguments"),
        }
        if any(value is not None for value in additive_fields.values()):
            launcher = str(additive_fields["launcher"] or "")
            tool = str(additive_fields["tool"] or "")
            arguments = additive_fields["arguments"]
            if tool != name:
                raise NextStepContractError(
                    "NEXT_STEP_CONTRACT_INVALID: next_step.tool 必须与 name 一致。"
                )
            if launcher not in COMMAND_SETS:
                raise NextStepContractError(
                    "NEXT_STEP_CONTRACT_INVALID: next_step.launcher 无效。"
                )
            if name not in command_names(launcher):
                raise NextStepContractError(
                    "NEXT_STEP_CONTRACT_INVALID: tool 不属于指定 launcher。"
                )
            if not isinstance(arguments, dict):
                raise NextStepContractError(
                    "NEXT_STEP_CONTRACT_INVALID: next_step.arguments 必须是对象。"
                )
            if arguments != required_input:
                raise NextStepContractError(
                    "NEXT_STEP_CONTRACT_INVALID: arguments 必须与 required_input 一致。"
                )
    if kind != "none" and not name:
        raise NextStepContractError(
            "NEXT_STEP_CONTRACT_INVALID: next_step.name 不能为空。"
        )
    if not isinstance(required_input, dict):
        raise NextStepContractError(
            "NEXT_STEP_CONTRACT_INVALID: next_step.required_input 必须是对象。"
        )
    if not reason_code:
        raise NextStepContractError(
            "NEXT_STEP_CONTRACT_INVALID: next_step.reason_code 不能为空。"
        )
    return result


def get_command(kind: str, name: str) -> CommandSpec:
    """Return one registered public command."""
    for spec in get_commands(kind):
        if spec.name == name:
            return spec
    raise ValueError(f"unknown {kind} command: {name}")


def evaluate_command_availability(
    kind: str,
    name: str,
    args: Mapping[str, Any],
) -> Optional[dict[str, Any]]:
    """Return a typed manual boundary before an unavailable handler runs."""
    spec = get_command(kind, name)
    if spec.available:
        return None
    language = str(args.get("locked_language") or "zh-CN")
    if language == "en-US":
        message = (
            f"`{name}` is unavailable in the activation-token runtime. "
            "The operation has stopped at a manual boundary."
        )
    else:
        message = (
            f"激活码运行时不支持 `{name}`；该操作已停在手动处理边界，"
            "未调用云端接口。"
        )
    return {
        "ok": False,
        "status": "manual_action_required",
        "error_code": spec.availability_reason_code,
        "message": message,
        "fatal": False,
        "retryable": False,
        "available": False,
        "manual_boundary": spec.manual_boundary,
        "next_step": {
            "kind": "user_input",
            "name": "manual_boundary",
            "required_input": {"operation": name},
            "reason_code": spec.availability_reason_code,
        },
    }


def requires_code_owned_confirmation(kind: str, name: str) -> bool:
    """Return whether the public command uses the common launcher gate."""
    return kind == "smc" and name in CODE_OWNED_CONFIRMATION_COMMANDS


def build_dispatch_map(
    kind: str,
    namespace: Mapping[str, Any],
) -> dict[str, Any]:
    dispatch: dict[str, Any] = {}
    for spec in get_commands(kind):
        handler = namespace.get(spec.handler)
        if not callable(handler):
            raise RuntimeError(
                f"{kind} command {spec.name} handler is unavailable: {spec.handler}"
            )
        dispatch[spec.name] = handler
    return dispatch


def render_cli_command_help(kind: str) -> str:
    lines: list[str] = []
    current_group = ""
    for spec in get_commands(kind):
        if spec.group != current_group:
            if lines:
                lines.append("")
            lines.append(f"{spec.group}:")
            current_group = spec.group
        flags = []
        if spec.mutating:
            flags.append("write")
        if spec.destructive:
            flags.append("destructive")
        if spec.confirmation != "none":
            flags.append(f"confirm={spec.confirmation}")
        flags.append(f"cloud={spec.cloud_effect}")
        flags.append(f"registry={spec.registry_effect}")
        if not spec.available:
            flags.append(
                f"unavailable={spec.availability_reason_code}"
            )
        suffix = f" [{', '.join(flags)}]" if flags else ""
        lines.append(f"  {spec.name:<30} {spec.summary}{suffix}")
        if spec.name == "configure_credentials":
            rendered_example = (
                "--args-file <trusted_workspace>/configure_credentials_args.json"
            )
        elif spec.name == "prepare_migration_entry":
            rendered_example = (
                "--args-file <trusted_workspace>/"
                f"{spec.name}_request-1.json"
            )
        elif spec.name == "detect_language":
            rendered_example = (
                f"--args-file <trusted_workspace>/{spec.name}_<unique_id>.json"
            )
        elif spec.name == "connection_save":
            rendered_example = (
                "--args-file "
                "<trusted_workspace>/connection_save_<safe_record_id>.json"
            )
        elif spec.name == "registry_confirm_report_receipt":
            rendered_example = (
                "--args-file <trusted_workspace>/"
                "registry_confirm_report_receipt_<unique_id>.json"
            )
        else:
            rendered_example = spec.example
        lines.append(f"    args: {rendered_example}")
    return "\n".join(lines)


def _render_parameters(spec: CommandSpec) -> str:
    values = []
    for item in spec.parameters:
        suffix = "*" if item.required else ""
        if item.sensitive:
            suffix += " (sensitive)"
        values.append(f"`{item.name}:{item.type}{suffix}`")
    if spec.allow_additional_parameters:
        values.append(
            "`additional validated record fields; direct checkpoint fields rejected`"
        )
    return "<br>".join(values) if values else "—"


def render_markdown_command_table(kind: str) -> str:
    lines = [
        "| Command | Purpose | Parameter schema | Cloud effect | Registry effect | Availability | Mutates | Destructive | Confirmation | Result contract |",
        "|---|---|---|---|---|---|:---:|:---:|---|---|",
    ]
    for spec in get_commands(kind):
        lines.append(
            f"| `{spec.name}` | {spec.summary} | {_render_parameters(spec)} | "
            f"`{spec.cloud_effect}` | `{spec.registry_effect}` | "
            f"`{'available' if spec.available else 'manual_boundary:' + spec.availability_reason_code}` | "
            f"{'yes' if spec.mutating else 'no'} | "
            f"{'yes' if spec.destructive else 'no'} | `{spec.confirmation}` |"
            f" success: {spec.success_contract}<br>failure: {spec.failure_contract} |"
        )
    return "\n".join(lines)


def render_markdown_command_card(kind: str, spec: CommandSpec) -> str:
    launcher = "smc" if kind == "smc" else "registry"
    if spec.name == "configure_credentials":
        example = (
            "--args-file <trusted_workspace>/configure_credentials_<unique_id>.json"
        )
    elif spec.name == "prepare_migration_entry":
        example = (
            "--args-file <trusted_workspace>/"
            f"{spec.name}_request-1.json"
        )
    elif spec.name == "detect_language":
        example = (
            f"--args-file <trusted_workspace>/{spec.name}_<unique_id>.json"
        )
    elif spec.name == "connection_save":
        example = (
            "--args-file <trusted_workspace>/connection_save_<safe_record_id>.json"
        )
    elif spec.name == "registry_confirm_report_receipt":
        example = (
            "--args-file <trusted_workspace>/"
            "registry_confirm_report_receipt_<unique_id>.json"
        )
    else:
        example = spec.example
    flags = (
        f"mutates={'yes' if spec.mutating else 'no'}; "
        f"destructive={'yes' if spec.destructive else 'no'}; "
        f"confirmation={spec.confirmation}; cloud_effect={spec.cloud_effect}; "
        f"registry_effect={spec.registry_effect}; "
        f"availability={'available' if spec.available else 'manual_boundary'}"
    )
    if not spec.available:
        flags += f" ({spec.availability_reason_code})"
    lines = [
        f"# `{spec.name}` Command Card",
        "",
        "<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->",
        "",
        f"- Launcher: `{launcher}`",
        f"- Purpose: {spec.summary}",
        f"- Parameters: {_render_parameters(spec)}",
        f"- Safety: {flags}",
        f"- Example args: `{example}`",
        f"- Success: {spec.success_contract}. Next step: obey top-level `next_step`; "
        "`kind:command` is executable only when `name` is registered; "
        "`next_operation` is compatibility-only.",
        f"- Failure: {spec.failure_contract}",
    ]
    notes = COMMAND_NOTES.get(spec.name, ())
    if requires_code_owned_confirmation(kind, spec.name):
        notes = CODE_OWNED_CONFIRMATION_NOTES + notes
    if notes:
        lines.extend(("", "## Command-specific rules"))
        lines.extend(f"- {note}" for note in notes)
    return "\n".join(lines) + "\n"


def render_markdown_command_index() -> str:
    lines = [
        "# Command Card Index",
        "",
        "This generated index is for command discovery only. Read the launcher core, then exactly the",
        "card for each command about to run; never load every card as fixed context.",
        "",
        "| Command | Launcher | Purpose | Card |",
        "|---|---|---|---|",
    ]
    for kind in ("smc", "registry"):
        for spec in get_commands(kind):
            lines.append(
                f"| `{spec.name}` | `{kind}` | {spec.summary} | "
                f"[card]({spec.name}.md) |"
            )
    return "\n".join(lines) + "\n"


def render_markdown_whitelist() -> str:
    lines = [
        "- `scripts/smc.sh` / `scripts\\smc.cmd`: "
        + ", ".join(f"`{name}`" for name in command_names("smc")),
        "- `scripts/registry.sh` / `scripts\\registry.cmd`: "
        + ", ".join(f"`{name}`" for name in command_names("registry")),
    ]
    return "\n".join(lines)


def validate_registry() -> list[str]:
    problems: list[str] = []
    all_names: set[str] = set()
    for kind, specs in COMMAND_SETS.items():
        local_names: set[str] = set()
        for spec in specs:
            if spec.name in local_names:
                problems.append(f"{kind}: duplicate command {spec.name}")
            local_names.add(spec.name)
            if spec.name in all_names:
                problems.append(f"cross-registry duplicate command {spec.name}")
            all_names.add(spec.name)
            if spec.confirmation not in CONFIRMATION_TYPES:
                problems.append(
                    f"{kind}.{spec.name}: unknown confirmation {spec.confirmation}"
                )
            if spec.cloud_effect not in EFFECT_TYPES:
                problems.append(
                    f"{kind}.{spec.name}: unknown cloud effect {spec.cloud_effect}"
                )
            if spec.registry_effect not in EFFECT_TYPES:
                problems.append(
                    f"{kind}.{spec.name}: unknown Registry effect {spec.registry_effect}"
                )
            if not spec.available and (
                not spec.manual_boundary or not spec.availability_reason_code
            ):
                problems.append(
                    f"{kind}.{spec.name}: unavailable command lacks manual boundary"
                )
            if spec.available and (
                spec.manual_boundary or spec.availability_reason_code
            ):
                problems.append(
                    f"{kind}.{spec.name}: available command has unavailable metadata"
                )
            if not spec.success_contract or not spec.failure_contract:
                problems.append(
                    f"{kind}.{spec.name}: result contract is incomplete"
                )
            if spec.destructive and spec.confirmation == "none":
                problems.append(
                    f"{kind}.{spec.name}: destructive command has no confirmation"
                )
            if spec.destructive and not spec.mutating:
                problems.append(
                    f"{kind}.{spec.name}: destructive command is not mutating"
                )
            parameter_names: set[str] = set()
            for item in spec.parameters:
                if item.name in parameter_names:
                    problems.append(
                        f"{kind}.{spec.name}: duplicate parameter {item.name}"
                    )
                parameter_names.add(item.name)
                if item.name in {
                    "password",
                    "access_token_id",
                    "access_token_code",
                    "key_file",
                    "url",
                    "download_url",
                } and not item.sensitive:
                    problems.append(
                        f"{kind}.{spec.name}: sensitive parameter is unmarked "
                        f"{item.name}"
                    )
            if requires_code_owned_confirmation(kind, spec.name):
                required_confirmation_parameters = {
                    "confirmation_text",
                    "locked_language",
                }
                missing_confirmation_parameters = (
                    required_confirmation_parameters - parameter_names
                )
                if missing_confirmation_parameters:
                    problems.append(
                        f"{kind}.{spec.name}: code-owned confirmation missing "
                        + ", ".join(sorted(missing_confirmation_parameters))
                    )
                language_parameter = next(
                    (
                        item
                        for item in spec.parameters
                        if item.name == "locked_language"
                    ),
                    None,
                )
                if language_parameter is not None and not language_parameter.required:
                    problems.append(
                        f"{kind}.{spec.name}: locked_language must be required"
                    )
                if not spec.mutating or spec.confirmation == "none":
                    problems.append(
                        f"{kind}.{spec.name}: guarded command lacks mutation/confirmation metadata"
                    )
            if kind == "smc" and spec.name == "list_jobs":
                region_parameter = next(
                    (
                        item
                        for item in spec.parameters
                        if item.name == "region_id"
                    ),
                    None,
                )
                if region_parameter is None or not region_parameter.required:
                    problems.append(
                        "smc.list_jobs: region_id must be required"
                    )
    problems.extend(validate_user_output_contracts())
    return problems
