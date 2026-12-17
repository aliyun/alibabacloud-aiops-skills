#!/usr/bin/env python3
"""
SMC 引导式迁云辅助脚本（跨平台版）
封装阿里云 SMC ROA API 调用，适用于所有 AI Agent 平台。

请通过 smc.sh / smc.cmd 调用；launcher 会在首次调用时准备隔离依赖环境。

凭证使用 SMC 激活码（AccessToken）认证，通过凭证文件配置：
  ~/.smc/credentials.json
"""

import os
import re
import csv
import stat
import sys
import uuid
import json
import math
import time
import hmac
import shlex
import socket
import base64
import hashlib
import logging
import subprocess
import tempfile
import urllib.request
import urllib.error
import urllib.parse
import configparser
from pathlib import Path
from datetime import datetime, timezone, timedelta
from typing import Optional, Dict, Any, List, Tuple
from email.utils import formatdate

# SMCClaw Windows ships an isolated embedded Python whose python311._pth omits
# the directory of the executed script. Add the sibling-module directory
# explicitly so launcher implementation modules can import their siblings.
_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import registry_service
import registry_store
import runtime_logging
from runtime_logging import (
    _setup_logging,
    log,
)
import host_validation
from host_validation import (
    _ensure_remote_ssh_supported,
    _ensure_ssh_source_supported,
    _validate_ssh_password,
    _validate_token_and_url,
    _validate_ssh_inputs,
    _ssh_dependency_missing_response,
    WINDOWS_SSH_UNSUPPORTED_ERROR,
    WINDOWS_SOURCE_SSH_UNSUPPORTED_ERROR,
    SSH_SOURCE_OS_REQUIRED_ERROR,
    _TOKEN_ID_PATTERN,
    _TOKEN_CODE_PATTERN,
    _REDACTED_PASSWORDS,
)
import migration_constants
from migration_constants import (
    _HOST_PATTERN,
    _USER_PATTERN,
    _BUSINESS_STATUS_DESCRIPTIONS,
    _FORMAL_MIGRATION_AUTHORIZED_AFTER_TEST,
    _MONITOR_CONTRACT_VERSION,
)
import roa_client
from roa_client import SMCROAClient
import host_execution
from host_execution import (
    _metadata_get,
    _is_on_ecs,
    get_instance_metadata,
    detect_platform,
    _run_on_target,
    _parse_wmic_csv,
    run_remote_cmd,
    _display_download_url,
    download_file,
    _ECS_METADATA_BASE,
    _METADATA_TIMEOUT,
    _REMOTE_DIAGNOSTIC_COMMANDS,
)
import credential_ops
from credential_ops import (
    _read_credentials_file,
    _get_roa_client,
    configure_credentials,
    detect_credentials,
)
import display_helpers
from display_helpers import (
    _positive_number,
    _non_negative_number,
    _sanitize_markdown_cell,
    _format_display_times,
    _format_monitor_duration,
    _estimate_test_run_remaining_minutes,
    _format_duration_seconds,
    _format_byte_rate,
)
import redaction
from redaction import (
    _redact_sensitive,
    _redact_client_config,
    _SENSITIVE_KEYWORDS,
    _CLIENT_CONFIG_SECRET_KEYS,
)
from operation_confirmation import evaluate_code_owned_confirmation
import job_queries
from job_queries import (
    _find_replication_job,
    _load_formal_sync_progress_details,
    _parse_json_object,
    _build_sync_progress_evidence,
    _build_test_run_performance_analysis,
    _normalized_test_run_result,
    _test_run_report_result_kind,
    _extract_test_run_item_reason,
    _resolve_test_run_item_guidance,
    _summarize_one_test_run_report,
    _test_run_report_proves_pass,
    query_test_run_reports,
    query_job,
    _query_monitor_test_run_summary,
    _test_run_evidence_from_performance,
    _job_list_error,
    _collect_scoped_jobs,
    list_jobs,
    _STATUS_DESCRIPTIONS,
    _TEST_RUN_NORMAL_RESULTS,
    _TEST_RUN_WARNING_RESULTS,
    _TEST_RUN_CRITICAL_RESULTS,
    _TEST_RUN_ITEM_GUIDANCE,
)
import registry_bridge
from registry_bridge import (
    _sync_migration_registry,
    _load_registry_record,
    _require_connection_method,
    _require_workflow_stage,
    _resolve_job_region,
    _normalize_actual_data_used_gb,
    _persist_source_analysis,
    _load_persisted_source_analysis,
    _sync_registry_from_job,
    _derive_workflow_progress,
)
import migration_common
from migration_common import (
    detect_language,
    _stage1_command_next_step,
    _stage1_user_input_next_step,
    _validate_monitor_language,
    _validate_monitor_phase,
    _validate_monitor_interval,
    _terminal_message_contract,
    _MONITOR_PHASES,
    _MONITOR_LANGUAGES,
)
import entry_views
from entry_views import (
    _stage1_message,
    _stage1_terminal_boundary,
    _render_resume_record_blocked_message,
    _resume_record_blocked_result,
)
import source_api
from source_api import (
    _parse_source_system_info,
    _source_system_info_value,
    _normalize_source_system_info,
    _is_ai_agent_source,
    _parse_source_info,
    _fetch_source_page,
    list_sources,
    get_source_detail,
    _COMPACT_SOURCE_FIELDS,
)
import migration_policy
from migration_policy import (
    _valid_disk_number,
    _shrink_partition_override,
    _evaluate_shrink_plan,
    _check_and_handle_shrink,
    _formal_migration_authorization,
    _resolve_test_run_mode,
    _validate_net_mode,
    _validate_network_parameters,
    _resolved_prepare_plan_creation_parameters,
    _FORMAL_MIGRATION_NOT_AUTHORIZED,
)
import monitor_planning
from monitor_planning import (
    _resolve_guided_monitoring_mode,
    _render_manual_monitor_handoff_message,
    _attach_manual_monitor_handoff_contract,
    _attach_monitor_handoff_contract,
    _load_monitor_registry_record,
    _interval_from_duration_minutes,
    _interval_from_data_gb,
    _select_formal_monitor_interval,
    _monitor_tick_args,
    _write_persistent_monitor_args_file,
    _windows_scheduler_path_token,
    _monitor_setup_output_contract,
    prepare_monitor_plan,
    _GUIDED_MONITORING_MODES,
    _MONITOR_TEST_RUN_MODES,
    _WINDOWS_SCHEDULER_UNSAFE_PATH,
    _MONITOR_SETUP_TASK_ID_TOKEN,
    _MONITOR_SETUP_CHANNEL_TOKEN,
    _MONITOR_SETUP_TARGET_TOKEN,
)
import mutation_receipts
from mutation_receipts import (
    _validated_consumed_mutation_replay,
    _idempotent_mutation_result,
    _prepare_cloud_mutation_receipt,
    _observe_cloud_mutation_receipt,
    _reconcile_cloud_mutation_receipt,
    _mutation_receipt_summary,
    _retry_mutation_attempt_key,
    _latest_mutation_receipt,
    _idempotent_receipt_result,
    _mutation_reconciliation_failure,
)
import completion_report
from completion_report import (
    _summarize_test_run_evidence,
    prepare_completion_report,
    _completion_report_registry_error,
    _guard_completion_report_registry_entry,
)
import migration_monitor
from migration_monitor import (
    _monitor_action_result,
    _monitor_tick_once,
    _trusted_monitor_replay_enabled,
    _monitor_tick_execution_key,
    monitor_tick,
    query_workflow_progress,
    _MONITOR_NEXT_ACTIONS,
)
import source_views
from source_views import (
    _render_source_list_message,
)
import job_views
from job_views import (
    _render_job_list_message,
)
import report_views
from report_views import (
    _format_completion_evidence,
    _render_completion_report_message,
)
import monitor_views
from monitor_views import (
    _monitor_progress_bar,
    _render_monitor_progress_message,
    _render_test_run_issue_section,
    _render_performance_summary,
    _render_monitor_transition_message,
    _render_monitor_test_passed_message,
    _render_formal_cost_gate_failure_message,
    _render_monitor_stop_message,
    _monitor_diagnosis_offer,
    _render_monitor_test_run_critical_message,
    _render_manual_progress_transition_message,
    _render_manual_progress_issue_message,
)
import migration_costs
from migration_costs import (
    _prepare_monitor_formal_cost_confirmation,
    _resolved_formal_start_parameters,
    _prepare_formal_start_confirmation_next_step,
    _build_formal_migration_confirmation,
    _build_creation_cost_confirmation,
    _hydrate_formal_cost_parameters,
    _validate_creation_cost_subject,
    estimate_cost,
    _FORMAL_COST_CREATION_PARAMETERS,
)
import source_operations
from source_operations import (
    wait_source,
    delete_source,
    _source_import_confirmation_result,
    prepare_source_import,
    import_source_via_ssh,
    generate_import_script,
    _local_client_install_args,
    import_local_source,
)
import migration_jobs
from migration_jobs import (
    create_job,
    start_job,
    _test_run_retry_confirmation_result,
    retry_test_run,
    _job_retry_confirmation_result,
    retry_job,
    reset_deleted_job,
    stop_job,
    start_job_from_confirmed_plan,
    modify_job,
    delete_job,
    create_job_from_confirmed_plan,
    _TEST_RUN_RETRY_CONFIRMATIONS,
    _JOB_RETRY_CONFIRMATIONS,
    _DELETED_JOB_REBUILD_CONFIRMATIONS,
)
import source_analysis
from source_analysis import (
    _classify_ssh_failure,
    _ssh_diagnosis_terminal_result,
    _analysis_command_failure,
    diagnose_ssh_connection,
    analyze_source,
)
import source_identity
from source_identity import (
    _read_local_last_source_id,
    _read_remote_last_source_id,
    get_local_source_id,
)
import connection_runtime
from connection_runtime import (
    _connection_target_runtime_args,
    _expand_connection_args,
    _CONNECTION_AWARE_COMMANDS,
    _MODE_AWARE_COMMANDS,
    _LOCAL_CONNECTION_COMMANDS,
    _CONNECTION_REQUIRED_COMMANDS,
    _OS_TYPE_AWARE_COMMANDS,
)
import migration_plan
from migration_plan import (
    _prepare_plan_terminal_result,
    _prepare_plan_source_confirmation_next_step,
    _prepare_plan_replay_arguments,
    _render_prepare_plan_missing_information,
    _render_prepare_plan_blocked,
    _render_ssh_source_identity_retry_exhausted,
    _diagnose_saved_ssh_connection,
    _render_shrink_assessment,
    _render_prepare_plan_feasibility,
    _pending_creation_gate_matches_prepare_plan,
    _prepare_plan_cost_confirmation_next_step,
    _resolve_prepare_plan_disk_defaults,
    prepare_migration_plan,
)
import migration_entry
from migration_entry import (
    MigrationEntryRegistryIntegrityError,
    prepare_migration_entry,
    _render_smc_request_kind_clarification,
    _smc_request_entry_metadata,
    _request_exact_error_code,
    _request_matches_reviewed_faq,
    _request_declares_identity_unavailable,
    _smc_request_workflow_route,
    prepare_smc_request,
    _local_machine_fingerprint,
    _entry_disk_snapshot,
    _stage1_inspection_reentry_arguments,
    _stage1_registry_selection_continuations,
    _render_stage1_record_mismatch_choice,
    _stage1_resume_record_next_step,
    inspect_migration_context,
    resume_migration_record,
    initialize_migration_context,
    diagnose_runtime,
    _SMC_REQUEST_KINDS,
    _SMC_REQUEST_WORKFLOW_ROUTES,
)
import client_operations
from client_operations import (
    _linux_client_management_command,
    check_client_status,
    _client_running_result,
    start_client,
    stop_client,
    restart_client,
    view_client_logs,
    uninstall_client,
    _repair_result_excerpt,
    _repair_output_markers,
    _repair_next_step,
    repair_source,
    inspect_client,
    _REPAIR_FIX_TYPES,
)
import target_verification
from target_verification import (
    verify_target,
    _query_job_read_only_for_verification,
    _verification_check_excerpt,
    _render_post_migration_verification_message,
    prepare_post_migration_verification,
)
import client_logs
from client_logs import (
    _tail_text_file,
    _default_client_log_locations,
    _manual_log_access_contract,
    _client_logs_not_found_result,
    _client_log_unknown,
    _render_client_log_manual_message,
    _render_client_log_diagnosis_message,
    _attach_client_log_output_contract,
    _is_supported_client_log,
    _discover_local_client_logs,
    _select_client_log_files,
    _remote_client_log_command,
    _collect_remote_client_log_sections,
    _redact_client_log_text,
    _split_collected_log_sections,
    _parse_client_log_timestamp,
    _client_log_time_bounds,
    _binary_size_bytes,
    _elapsed_seconds,
    _extract_job_bandwidth_limit_mbps,
    _extract_client_transfer_progress,
    _correlate_auxiliary_log_sections,
    _truncate_utf8_tail,
    _format_client_log_sections,
    _analyze_client_log_sections,
    _attach_network_recovery_guidance,
    _collect_local_smc_transfer_runtime,
    _attach_local_transfer_recovery_evidence,
    diagnose_client_logs,
    _CLIENT_LOG_FILE_NAMES,
    _CLIENT_LOG_PREFIXES,
    _MAIN_CLIENT_LOG_GLOBS,
    _MAIN_CLIENT_LOG_NAME_RE,
    _CLIENT_LOG_FILE_OUTPUT_BUDGET,
    _CLIENT_LOG_TOTAL_OUTPUT_BUDGET,
    _CLIENT_LOG_CORRELATION_GRACE,
    _CLIENT_LOG_TIMESTAMP_RE,
    _CLIENT_TRANSFER_PROGRESS_RE,
    _CLIENT_LOG_PATTERN_GROUPS,
)
import migration_diagnosis
from migration_diagnosis import (
    _diagnosis_report_signals,
    _diagnosis_lifecycle_stage,
    _diagnosis_platform,
    _append_diagnosis_code,
    _diagnosis_exact_codes,
    _diagnosis_evidence_text,
    _resolve_diagnosis_knowledge,
    _classify_diagnosis_evidence,
    _diagnosis_requires_client_status,
    _diagnosis_requires_client_logs,
    _diagnosis_guidance_lines,
    _render_prepare_diagnosis_message,
    _validate_unbound_diagnosis_evidence,
    _identity_prompt_resume_code,
    _prepare_diagnosis_identity_prompt,
    _resolve_unbound_diagnosis_knowledge,
    _classify_unbound_diagnosis_evidence,
    _render_unbound_diagnosis_message,
    _prepare_unbound_diagnosis,
    _performance_evidence,
    _render_performance_diagnosis_message,
    prepare_diagnosis,
)
import faq_operations
from faq_operations import (
    _faq_source_line,
    _render_smc_faq_message,
    answer_smc_faq,
)
from command_registry import (
    JOB_STATUSES,
    NextStepContractError,
    build_dispatch_map,
    evaluate_command_availability,
    render_cli_command_help,
    requires_code_owned_confirmation,
)
# Keep existing helper imports compatible while their implementation lives in
# the CLI layer. Business dispatch and confirmation order remain in this entry.
from cli_args import (
    _PERSISTENT_MONITOR_ARGS_COMMANDS,
    _read_and_consume_credential_args_file,
    _read_operation_args_file,
    _read_and_consume_operation_args_file,
    _read_persistent_monitor_args_file,
    _uses_one_shot_args_file,
    _cli_argument_error_is_fatal,
    resolve_smc_cli_args as _resolve_cli_args,
    trusted_args_dirs as _credential_args_dirs,
)
from result_contract import (
    _CLI_FATAL_EXCEPTIONS,
    _cli_error_code,
    _infer_cli_ok,
    _cli_result_exit_code,
    _normalize_cli_result,
    _cli_error_result,
    _cli_exception_result,
    _cli_fatal_result,
)
from cli_runtime import configure_cli_streams, print_cli_result
from time_display import format_timestamp_for_display
from cost_confirmation import validate_cost_confirmation


# Agent 运行时可能不设 $HOME；确保子进程也能正确解析 ~
if not os.environ.get("HOME") and sys.platform != "win32":
    os.environ["HOME"] = str(Path.home())


import requests


CLI_HELP = """\
用法:
  <verified-smc-launcher> <command> '<json_args>'
  <verified-smc-launcher> <command> --args-file /path/to/args.json
  <verified-smc-launcher> --help                    # 总览
  <verified-smc-launcher> <command> --help          # 单命令用法

约定(规范 §3.4):
  - 非交互执行；stdout 始终返回 JSON 结果，诊断信息走 stderr
  - 顶层 ok 是唯一业务成功判断；不能用进程退出码代替 ok
  - exit code 0 表示已返回完整、可识别的命令结果，ok 可为 true 或 false
  - 非零退出码仅保留给可信参数文件安全、launcher/bootstrap、Registry 完整性、
    结果契约和系统级致命错误
  - 保留旧业务字段；旧列表结果位于 data，失败结果包含
    status/error_code/message/fatal/retryable
  - 凭证通过凭证文件: ~/.smc/credentials.json

命令（由 command_registry.py 生成）:
{commands}

退出码:
  0   stdout 已返回标准 JSON；必须继续检查顶层 ok
  1   安全 / launcher / bootstrap / Registry 完整性 / 结果契约 / 系统致命错误
  70  launcher 依赖或运行环境自举失败

更多用法见 SKILL.md 与 references/workflows/。
日志: ~/.smc/logs/smc-migration.log
""".format(commands=render_cli_command_help("smc"))


def _print_help_to_stderr():
    print(CLI_HELP, file=sys.stderr)


def _confirmation_args_file_error(
    command: str,
    args: Any,
    *,
    used_one_shot_args_file: bool,
) -> Optional[Dict[str, Any]]:
    """Reject model-authored inline consent at code-owned mutation boundaries."""
    if (
        command == "initialize_migration_context"
        and isinstance(args, dict)
        and any(str(args.get(name) or "") for name in ("password", "key_file"))
        and not used_one_shot_args_file
    ):
        return _cli_error_result(
            "SENSITIVE_ARGS_FILE_REQUIRED",
            "SSH 密码或私钥路径必须通过可信工作区中的一次性 "
            "initialize_migration_context_<unique_id>.json 参数文件传入。",
            fatal=False,
            retryable=True,
        )
    guarded = command in {"create_job", "start_job"} or (
        requires_code_owned_confirmation("smc", command)
    )
    if not guarded or not isinstance(args, dict):
        return None
    if not str(args.get("confirmation_text") or "").strip():
        return None
    if used_one_shot_args_file:
        return None
    boundary = "费用确认" if command in {"create_job", "start_job"} else "操作确认"
    return _cli_error_result(
        "CONFIRMATION_ARGS_FILE_REQUIRED",
        f"{boundary}必须来自用户后续新消息，并通过可信工作区中的一次性 "
        f"{command}_<unique_id>.json 参数文件传入；禁止以内联 JSON 提交 "
        "confirmation_text。定时监控轮次不得创建该文件或执行相应变更。",
        fatal=False,
        retryable=True,
    )


def _normalize_cli_args(command: str, args: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize narrowly supported legacy/model-generated CLI wrappers."""
    if not isinstance(args, dict):
        raise ValueError("命令参数必须是 JSON 对象。")
    normalized = dict(args)
    if command == "restart_client" and not args.get("confirmation_text"):
        restart_reason = str(
            normalized.get("restart_reason") or "source_recovery"
        ).strip()
        if restart_reason not in {
            "source_recovery",
            "explicit_user_request",
        }:
            raise ValueError(
                "restart_client 的 restart_reason 只能是 "
                "source_recovery 或 explicit_user_request。"
            )
        normalized["restart_reason"] = restart_reason
    if command in {
        "list_sources",
        "wait_source",
        "get_source_detail",
        "delete_source",
    } and "region_id" in normalized:
        raise ValueError(
            f"{command} 不接受 region_id；迁移源是账号级全局对象。"
            "region_id 仅用于迁移任务并表示目标地域。"
        )
    if command != "create_job" or "target_disk_size" not in normalized:
        return normalized

    target_disk_size = normalized.pop("target_disk_size")
    if not isinstance(target_disk_size, dict):
        raise ValueError(
            "create_job 的 target_disk_size 必须是对象；"
            "推荐直接使用顶层 system_disk_size。"
        )
    allowed = {
        "system_disk_size",
        "data_disks",
        "actual_system_used_gb",
        "actual_data_used_gb",
    }
    unknown = sorted(set(target_disk_size) - allowed)
    if unknown:
        raise ValueError(
            "create_job 的 target_disk_size 含不支持字段: " + ", ".join(unknown)
        )
    for key, value in target_disk_size.items():
        if key in normalized and normalized[key] != value:
            raise ValueError(
                f"create_job 参数冲突: {key} 同时出现在顶层和 target_disk_size 中。"
            )
        normalized[key] = value
    return normalized


_OPERATION_RESULT_LABELS = {
    "delete_source": ("删除迁移源", "Delete migration source"),
    "modify_job": ("修改迁移任务", "Modify migration job"),
    "stop_job": ("暂停迁移任务", "Stop migration job"),
    "delete_job": ("删除迁移任务", "Delete migration job"),
    "start_client": ("启动 SMC 客户端", "Start SMC client"),
    "stop_client": ("停止 SMC 客户端", "Stop SMC client"),
    "restart_client": ("重启 SMC 客户端", "Restart SMC client"),
    "uninstall_client": ("卸载 SMC 客户端", "Uninstall SMC client"),
    "repair_source": ("修复迁移源", "Repair migration source"),
}


def _code_owned_operation_target(command: str, args: Dict[str, Any]) -> str:
    if command in {"modify_job", "stop_job", "delete_job"}:
        return str(args.get("job_id") or "")
    if command == "delete_source":
        return str(args.get("source_id") or "")
    if command == "repair_source":
        connection = str(args.get("connection_id") or args.get("mode") or "")
        fix_type = str(args.get("fix_type") or "")
        return " / ".join(item for item in (fix_type, connection) if item)
    return str(args.get("connection_id") or args.get("mode") or "")


def _attach_code_owned_operation_result(
    command: str,
    public_args: Dict[str, Any],
    result: Any,
    language: str,
) -> Any:
    """Render one confirmed atomic operation without creating an aggregate state machine."""
    if command not in _OPERATION_RESULT_LABELS or not isinstance(result, dict):
        return result
    rendered = dict(result)
    ok = _infer_cli_ok(command, rendered)
    status = str(rendered.get("status") or ("success" if ok else "failed"))
    target = _code_owned_operation_target(command, public_args)
    request_id = str(rendered.get("RequestId") or "")
    error_code = str(rendered.get("error_code") or rendered.get("reason_code") or "")
    raw_detail = str(
        rendered.get("message")
        or rendered.get("error")
        or rendered.get("description")
        or status
    )
    if command == "repair_source":
        verified = rendered.get("postcondition_verified") is True
        changed = rendered.get("changed")
        if ok and verified:
            result_text = (
                "后置条件已验证；无需重复修改。"
                if changed is False
                else "修复已执行，后置条件验证通过。"
            ) if language == "zh-CN" else (
                "Postcondition verified; no repeated change was needed."
                if changed is False
                else "Repair applied and the postcondition was verified."
            )
        else:
            result_text = raw_detail
            if language == "en-US":
                result_text = {
                    "REPAIR_SNAPSHOT_OWNERSHIP_UNKNOWN": "Existing VSS snapshots were preserved because SMC ownership could not be verified.",
                    "DNS_INTERFACE_AMBIGUOUS": "The target adapter could not be uniquely identified. DNS settings were preserved.",
                    "DNS_MANAGED": "The DNS configuration is managed or its ownership is unclear. DNS settings were preserved.",
                    "DNS_UNRESOLVED": "The fallback DNS is configured, but the SMC domain still cannot be resolved.",
                    "DNS_RESTORED": "The repair failed verification. The adapter's DNS settings match the original configuration.",
                    "DNS_ROLLBACK_UNVERIFIED": "The final DNS settings could not be verified. Check the adapter on the source server before retrying.",
                }.get(error_code, raw_detail)
        if rendered.get("os_type") == "linux" and "execution" in rendered:
            if rendered.get("fix_type") == "disable_selinux":
                result_text += (
                    " 迁移结束后不会自动恢复 SELinux。请核对运行模式和 /etc/selinux/config，按原策略恢复并验证。"
                    if language == "zh-CN" else
                    " Migration does not restore SELinux automatically. Check the runtime mode and /etc/selinux/config, then restore and verify the original policy."
                )
            elif rendered.get("fix_type") == "fix_dns":
                result_text += (
                    " 迁移结束后不会自动恢复 DNS。请核对原配置，仅移除本次新增的 223.5.5.5，并验证解析。"
                    if language == "zh-CN" else
                    " Migration does not restore DNS automatically. Check the original settings, remove 223.5.5.5 only if added by this repair, and verify resolution."
                )
    else:
        result_text = raw_detail
    next_operation = str(
        rendered.get("next_operation")
        or (rendered.get("next_step") or {}).get("name")
        or ("none" if language == "en-US" else "无")
    )
    label = _OPERATION_RESULT_LABELS[command][1 if language == "en-US" else 0]
    missing = "Not captured" if language == "en-US" else "未获取"
    if language == "en-US":
        message = "\n".join([
            "### Operation Result",
            "",
            "| Item | Details |",
            "|---|---|",
            f"| Operation | {display_helpers._sanitize_markdown_cell(label, missing)} |",
            f"| Target | {display_helpers._sanitize_markdown_cell(target, missing)} |",
            f"| Status | {display_helpers._sanitize_markdown_cell(status, missing)} |",
            f"| Result | {display_helpers._sanitize_markdown_cell(result_text, missing)} |",
            f"| Request ID | {display_helpers._sanitize_markdown_cell(request_id, missing)} |",
            f"| Error code | {display_helpers._sanitize_markdown_cell(error_code, 'None')} |",
            f"| Next | {display_helpers._sanitize_markdown_cell(next_operation, 'None')} |",
        ])
    else:
        message = "\n".join([
            "### 操作执行结果",
            "",
            "| 项目 | 内容 |",
            "|---|---|",
            f"| 操作 | {display_helpers._sanitize_markdown_cell(label, missing)} |",
            f"| 目标 | {display_helpers._sanitize_markdown_cell(target, missing)} |",
            f"| 状态 | {display_helpers._sanitize_markdown_cell(status, missing)} |",
            f"| 结果 | {display_helpers._sanitize_markdown_cell(result_text, missing)} |",
            f"| 请求 ID | {display_helpers._sanitize_markdown_cell(request_id, missing)} |",
            f"| 错误码 | {display_helpers._sanitize_markdown_cell(error_code, '无')} |",
            f"| 下一步 | {display_helpers._sanitize_markdown_cell(next_operation, '无')} |",
        ])
    rendered["message"] = message
    continue_to_wait_source = (
        command in {"start_client", "restart_client"}
        and ok
        and rendered.get("next_operation") == "wait_source"
    )
    rendered["operation_result_contract"] = {
        "owner": "code",
        "renderer": "_attach_code_owned_operation_result",
        "atomic_operation_only": True,
    }
    if continue_to_wait_source:
        rendered.update({
            "assistant_turn_terminal": False,
            "additional_launcher_operations_allowed": True,
            "launcher_operation_budget_remaining": 1,
        })
    else:
        rendered.update({
            "assistant_turn_terminal": True,
            "additional_launcher_operations_allowed": False,
            "launcher_operation_budget_remaining": 0,
            "message_contract": migration_common._terminal_message_contract(
                f"{command}.message"
            ),
        })
    return rendered


def _restart_client_preflight(args: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Fail closed before creating a recovery restart confirmation."""
    if str(args.get("restart_reason") or "source_recovery") == (
        "explicit_user_request"
    ):
        return None

    language = str(args.get("locked_language") or "zh-CN")
    status_args = {
        key: value
        for key, value in args.items()
        if key not in {
            "confirmation_text",
            "locked_language",
            "restart_reason",
        }
    }
    status_args = connection_runtime._expand_connection_args("restart_client", status_args)
    status_result = client_operations.check_client_status(**status_args)
    client_status = str(status_result.get("status") or "UNKNOWN").upper()
    if client_status == "STOPPED":
        return None

    if client_status == "RUNNING":
        message = (
            "SMC 客户端已在运行，当前恢复路径不需要重启；"
            "已停止生成重启确认，请保留现有客户端进程。"
            if language == "zh-CN"
            else "The SMC client is already running, so this recovery path "
            "does not require a restart. No restart confirmation was created; "
            "keep the existing client process running."
        )
        return {
            "ok": True,
            "status": "not_required",
            "error_code": "CLIENT_RESTART_NOT_REQUIRED",
            "message": message,
            "observed_client_status": client_status,
            "restart_allowed": False,
            "assistant_turn_terminal": True,
            "additional_launcher_operations_allowed": False,
            "launcher_operation_budget_remaining": 0,
            "message_contract": migration_common._terminal_message_contract(
                "restart_client_preflight.message"
            ),
        }

    detail = str(
        status_result.get("details")
        or status_result.get("error")
        or client_status
    )
    message = (
        f"未确认 SMC 客户端处于已停止状态（当前：{client_status}），"
        "已阻止恢复性重启。请先处理客户端安装或状态检查问题。"
        if language == "zh-CN"
        else f"The SMC client was not confirmed stopped (current: "
        f"{client_status}), so the recovery restart was blocked. Resolve the "
        "client installation or status-check issue first."
    )
    return {
        "ok": False,
        "status": "failed",
        "error_code": "CLIENT_RESTART_PRECONDITION_FAILED",
        "message": message,
        "details": detail,
        "observed_client_status": client_status,
        "restart_allowed": False,
        "fatal": False,
        "retryable": client_status in {"ERROR", "UNKNOWN"},
        "assistant_turn_terminal": True,
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
        "message_contract": migration_common._terminal_message_contract(
            "restart_client_preflight.message"
        ),
    }


def _command_handlers():
    """Bind public handlers without exposing implementation modules as commands."""
    return {
        'configure_credentials': credential_ops.configure_credentials,
        'detect_credentials': credential_ops.detect_credentials,
        'detect_language': migration_common.detect_language,
        'prepare_migration_entry': migration_entry.prepare_migration_entry,
        'prepare_smc_request': migration_entry.prepare_smc_request,
        'inspect_migration_context': migration_entry.inspect_migration_context,
        'resume_migration_record': migration_entry.resume_migration_record,
        'initialize_migration_context': migration_entry.initialize_migration_context,
        'detect_platform': host_execution.detect_platform,
        'get_instance_metadata': host_execution.get_instance_metadata,
        'diagnose_runtime': migration_entry.diagnose_runtime,
        'list_sources': source_api.list_sources,
        'wait_source': source_operations.wait_source,
        'get_source_detail': source_api.get_source_detail,
        'get_local_source_id': source_identity.get_local_source_id,
        'delete_source': source_operations.delete_source,
        'prepare_source_import': source_operations.prepare_source_import,
        'import_source_via_ssh': source_operations.import_source_via_ssh,
        'import_local_source': source_operations.import_local_source,
        'generate_import_script': source_operations.generate_import_script,
        'prepare_migration_plan': migration_plan.prepare_migration_plan,
        'create_job_from_confirmed_plan': migration_jobs.create_job_from_confirmed_plan,
        'create_job': migration_jobs.create_job,
        'modify_job': migration_jobs.modify_job,
        'start_job_from_confirmed_plan': migration_jobs.start_job_from_confirmed_plan,
        'start_job': migration_jobs.start_job,
        'retry_test_run': migration_jobs.retry_test_run,
        'retry_job': migration_jobs.retry_job,
        'reset_deleted_job': migration_jobs.reset_deleted_job,
        'stop_job': migration_jobs.stop_job,
        'query_job': job_queries.query_job,
        'query_workflow_progress': migration_monitor.query_workflow_progress,
        'query_test_run_reports': job_queries.query_test_run_reports,
        'prepare_monitor_plan': monitor_planning.prepare_monitor_plan,
        'monitor_tick': migration_monitor.monitor_tick,
        'prepare_completion_report': completion_report.prepare_completion_report,
        'list_jobs': job_queries.list_jobs,
        'delete_job': migration_jobs.delete_job,
        'check_client_status': client_operations.check_client_status,
        'start_client': client_operations.start_client,
        'stop_client': client_operations.stop_client,
        'restart_client': client_operations.restart_client,
        'view_client_logs': client_operations.view_client_logs,
        'diagnose_client_logs': client_logs.diagnose_client_logs,
        'inspect_client': client_operations.inspect_client,
        'uninstall_client': client_operations.uninstall_client,
        'estimate_cost': migration_costs.estimate_cost,
        'answer_smc_faq': faq_operations.answer_smc_faq,
        'analyze_source': source_analysis.analyze_source,
        'diagnose_ssh_connection': source_analysis.diagnose_ssh_connection,
        'prepare_diagnosis': migration_diagnosis.prepare_diagnosis,
        'repair_source': client_operations.repair_source,
        'verify_target': target_verification.verify_target,
        'prepare_post_migration_verification': target_verification.prepare_post_migration_verification,
        'run_remote_cmd': host_execution.run_remote_cmd,
        'download_file': host_execution.download_file,
    }


def main():
    """CLI 入口,用法见 --help"""
    # Embedded Windows Python ignores environment overrides. Set both streams
    # in-process before any CLI result, help, or error is emitted.
    configure_cli_streams()
    argv = sys.argv[1:]

    if not argv:
        _print_help_to_stderr()
        print_cli_result(
            _cli_error_result(
                "MISSING_COMMAND",
                "未提供 SMC 命令；请通过已验证的 launcher 使用 --help 查看命令。",
            ),
        )
        return
    if argv[0] in ("-h", "--help", "help"):
        _print_help_to_stderr()
        return

    command = argv[0]
    used_one_shot_args_file = _uses_one_shot_args_file(argv)
    try:
        if (
            command == "configure_credentials"
            and len(argv) > 1
            and argv[1] not in ("-h", "--help")
            and argv[1] != "--args-file"
            and not argv[1].startswith("--args-file=")
        ):
            raise ValueError(
                "configure_credentials 禁止内联敏感参数；必须使用可信工作区中的"
                "一次性 --args-file 绝对路径。"
            )
        if (
            command == "prepare_migration_entry"
            and len(argv) > 1
            and argv[1] not in ("-h", "--help")
            and argv[1] != "--args-file"
            and not argv[1].startswith("--args-file=")
        ):
            raise ValueError(
                f"{command} 禁止内联敏感参数；必须使用可信工作区中的"
                "一次性 --args-file 绝对路径。"
            )
        raw_args = _resolve_cli_args(
            argv,
            "smc_ops.py",
            consume_args_file=(command == "configure_credentials"),
            allow_monitor_args_file=(
                command in _PERSISTENT_MONITOR_ARGS_COMMANDS
            ),
        )
    except (OSError, ValueError, RuntimeError) as e:
        message = str(e)
        fatal = _cli_argument_error_is_fatal(message)
        print_cli_result(
            _cli_error_result(
                "ARGUMENT_FILE_ERROR",
                message,
                fatal=fatal,
                retryable=not fatal,
            ),
        )
        runtime_logging.log.warning("[CLI] 参数文件未通过校验")
        if fatal:
            sys.exit(1)
        return

    func_map = build_dispatch_map("smc", _command_handlers())

    # 单命令 --help
    if raw_args in ("-h", "--help"):
        _print_help_to_stderr()
        sys.exit(0)

    if command not in func_map:
        runtime_logging.log.warning(f"[CLI] 未知命令: {command}")
        message = (
            f"未知命令: {command}。请通过已验证的 SMC launcher 使用 --help，"
            "或读取 references/command-reference.md 查看可用命令。"
        )
        print_cli_result(
            _cli_error_result("UNKNOWN_COMMAND", message),
        )
        return

    try:
        args = json.loads(raw_args)
    except json.JSONDecodeError as e:
        runtime_logging.log.warning(f"[CLI] 参数 JSON 未通过校验: {e}")
        message = (
            f"参数 JSON 解析失败: {e}。请通过已验证的 SMC launcher 使用 "
            f"{command} --help 查看格式；PowerShell/CMD 推荐使用 "
            "--args-file <path>。"
        )
        print_cli_result(
            _cli_error_result("INVALID_JSON", message),
        )
        return

    confirmation_file_error = _confirmation_args_file_error(
        command,
        args,
        used_one_shot_args_file=used_one_shot_args_file,
    )
    if confirmation_file_error is not None:
        runtime_logging.log.warning("[CLI] 费用确认拒绝内联参数: %s", command)
        print_cli_result(confirmation_file_error)
        return

    try:
        args = _normalize_cli_args(command, args)
    except ValueError as e:
        runtime_logging.log.warning(f"[CLI] 参数结构未通过校验: {e}")
        message = f"参数结构错误: {e}"
        print_cli_result(
            _cli_error_result("INVALID_ARGUMENTS", message),
        )
        return

    availability_result = evaluate_command_availability(
        "smc",
        command,
        args,
    )
    if availability_result is not None:
        normalized_result, _ = _normalize_cli_result(
            command,
            availability_result,
        )
        print_cli_result(normalized_result, pretty=True)
        return

    if command == "restart_client":
        try:
            restart_preflight = _restart_client_preflight(args)
        except Exception as e:
            runtime_logging.log.warning(f"[CLI] 连接配置未就绪: {e}")
            message = f"连接配置未就绪: {e}"
            print_cli_result(
                _cli_error_result(
                    "CONNECTION_RESOLUTION_FAILED",
                    message,
                ),
            )
            return
        if restart_preflight is not None:
            normalized_result, _ = _normalize_cli_result(
                command,
                restart_preflight,
            )
            print_cli_result(normalized_result, pretty=True)
            return

    confirmation_result = evaluate_code_owned_confirmation(
        "smc",
        command,
        args,
    )
    if confirmation_result is not None:
        normalized_result, _ = _normalize_cli_result(
            command,
            confirmation_result,
        )
        print_cli_result(normalized_result, pretty=True)
        return

    if command == "restart_client" and args.get("confirmation_text"):
        try:
            restart_preflight = _restart_client_preflight(args)
        except Exception as e:
            runtime_logging.log.warning(f"[CLI] 连接配置未就绪: {e}")
            message = f"连接配置未就绪: {e}"
            print_cli_result(
                _cli_error_result(
                    "CONNECTION_RESOLUTION_FAILED",
                    message,
                ),
            )
            return
        if restart_preflight is not None:
            normalized_result, _ = _normalize_cli_result(
                command,
                restart_preflight,
            )
            print_cli_result(normalized_result, pretty=True)
            return

    code_owned_result_args = dict(args)
    code_owned_result_language = str(args.get("locked_language") or "zh-CN")
    if requires_code_owned_confirmation("smc", command):
        args = {
            key: value
            for key, value in args.items()
            if key not in {"confirmation_text", "locked_language"}
        }

    try:
        args = connection_runtime._expand_connection_args(command, args)
    except Exception as e:
        runtime_logging.log.warning(f"[CLI] 连接配置未就绪: {e}")
        message = f"连接配置未就绪: {e}"
        print_cli_result(
            _cli_error_result("CONNECTION_RESOLUTION_FAILED", message),
        )
        return

    safe_args = redaction._redact_sensitive(args)
    runtime_logging.log.info(
        f"[CLI] 执行命令: {command}, "
        f"参数: {json.dumps(safe_args, ensure_ascii=False, default=str)[:200]}"
    )

    try:
        result = func_map[command](**args)
        if requires_code_owned_confirmation("smc", command):
            result = _attach_code_owned_operation_result(
                command,
                code_owned_result_args,
                result,
                code_owned_result_language,
            )
        normalized_result, exit_code = _normalize_cli_result(command, result)
        print_cli_result(normalized_result, pretty=True)
        if exit_code:
            runtime_logging.log.error(f"[CLI] 命令返回工具或结果契约错误: {command}")
            sys.exit(exit_code)
        if normalized_result["ok"]:
            runtime_logging.log.info(f"[CLI] 命令执行成功: {command}")
        else:
            runtime_logging.log.warning(f"[CLI] 命令返回已处理业务失败: {command}")
    except SystemExit:
        raise
    except migration_entry.MigrationEntryRegistryIntegrityError as e:
        runtime_logging.log.error(f"[CLI] Registry 完整性或运行环境故障: {command}, error={e}")
        print_cli_result(
            _cli_error_result(
                "REGISTRY_INTEGRITY_ERROR",
                f"命令 {command} 的 Registry 完整性或运行环境故障: {e}",
                fatal=True,
                retryable=False,
            ),
        )
        sys.exit(1)
    except _CLI_FATAL_EXCEPTIONS as e:
        runtime_logging.log.critical(f"[CLI] 系统级致命错误: {command}, error={e}")
        print_cli_result(
            _cli_fatal_result(command, e),
        )
        sys.exit(1)
    except NextStepContractError as e:
        runtime_logging.log.error(f"[CLI] 下一步结果契约无效: {command}, error={e}")
        print_cli_result(
            _cli_error_result(
                "NEXT_STEP_CONTRACT_INVALID",
                str(e),
                fatal=True,
                retryable=False,
            ),
        )
        sys.exit(1)
    except Exception as e:
        runtime_logging.log.warning(f"[CLI] 命令返回已处理错误: {command}, error={e}")
        print_cli_result(
            _cli_exception_result(command, e),
        )
        return


if __name__ == "__main__":
    main()
