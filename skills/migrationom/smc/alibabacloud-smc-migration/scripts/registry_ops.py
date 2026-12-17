#!/usr/bin/env python3
"""Migration Registry — local JSON storage for migration state across sessions.

Usage:
    python3 scripts/registry_ops.py <command> '<json_args>'
    python3 scripts/registry_ops.py <command> --args-file /path/to/args.json

Commands:
    registry_load     Read one record by id
    registry_list     List all records (optional status filter)
    registry_upsert   Create or update a record (merge semantics)
    registry_sync     Auto-sync a record by id/source_id/job_id
    registry_checkpoint  Persist one validated workflow-stage transition
    registry_delete   Remove one record by id
    connection_save   Save connection metadata and encrypted SSH credentials
    connection_status Read reusable connection and credential availability
    connection_delete_credential  Delete one stored SSH password
"""
from __future__ import annotations

import contextlib
import functools
import json
import os
import re
import secrets
import stat
import sys
import tempfile
import hashlib
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import registry_store
from registry_store import (
    REGISTRY_PATH,
    REGISTRY_LOCK_TIMEOUT_SECONDS,
    REGISTRY_LOCK_POLL_SECONDS,
    _REGISTRY_THREAD_LOCK,
    _REGISTRY_LOCK_LOCAL,
    _load_registry,
    _registry_revision,
    RegistryBusyError,
    _registry_lock_timeout,
    _registry_lock_path,
    _registry_transaction_lock,
    _registry_mutation,
    _save_registry,
    registry_monitor_tick,
)
import workflow_state
from workflow_state import (
    VALID_STATUSES,
    STAGE_DEFINITIONS,
    STAGE_WORKFLOW_REFERENCES,
    VALID_STAGE_STATES,
    VALID_CHECKPOINT_ACTIONS,
    VALID_CHECKPOINT_REASONS,
    VALID_WORKFLOW_EVENTS,
    MAX_STAGE_HISTORY,
    VALID_CONNECTION_METHODS,
    VALID_AUTH_TYPES,
    VALID_CREDENTIAL_INTENTS,
    VALID_SOURCE_IDENTITY_ORIGINS,
    VALID_COST_GATE_STATUSES,
    VALID_COST_GATE_PURPOSES,
    VALID_MUTATION_RECEIPT_STATUSES,
    MAX_MUTATION_RECEIPTS,
    WORKFLOW_CHECKPOINT_FIELDS,
    DEFAULT_RECORD,
    _valid_stage_number,
    _normalize_stage_list,
    _normalize_workflow_record,
    _canonical_cost_fingerprint,
    _canonical_mutation_fingerprint,
    _mutation_receipt_key,
    _bound_mutation_receipts,
    _invalidated_cost_gate,
    _cost_gate_invalidated_by_update,
    _validate_source_identity_update,
    _reject_direct_workflow_update,
    _append_stage_history,
    _checkpoint_fields,
    _workflow_event_fields,
    _validate_update_fields,
    _contains_sensitive_key,
)
import registry_service
from registry_service import (
    _now_iso,
    _HOST_PATTERN,
    _USER_PATTERN,
    WINDOWS_SSH_UNSUPPORTED_ERROR,
    WINDOWS_SOURCE_SSH_UNSUPPORTED_ERROR,
    SSH_SOURCE_OS_REQUIRED_ERROR,
    _is_windows_agent_host,
    _is_remote_ssh_supported,
    _raise_remote_ssh_unsupported,
    _normalize_source_os_type,
    _ensure_ssh_source_supported,
    _find_record,
    _find_record_by_identity,
    _upsert_record,
    registry_load,
    registry_reset_deleted_job,
    _entry_markdown_cell,
    _DISPLAY_TIME_FIELDS,
    _record_with_display_times,
    _guided_entry_candidates,
    _guided_entry_choice_message,
    _registry_history_message,
    _registry_history_output,
    _guided_entry_route,
    _registry_list_from_data,
    registry_list,
    registry_inspect_migration_entry,
    entry_context_matches_record_region,
    initialize_migration_record,
    _mutation_receipt_result,
    registry_prepare_mutation,
    _update_mutation_receipt,
    registry_submit_mutation,
    registry_observe_mutation,
    registry_reconcile_mutation,
    registry_upsert,
    registry_sync,
    registry_record_cost_estimate,
    registry_cost_confirm,
    registry_require_cost_confirmation,
    registry_consume_cost_confirmation,
    _checkpoint_response,
    _report_delivered_response,
    registry_checkpoint,
    _validate_report_receipt_confirmation,
    registry_confirm_report_receipt,
    registry_reestimate,
    _get_record,
    _credential_ref_from_connection,
    connection_save,
    connection_status,
    connection_delete_credential,
    registry_delete,
)
from command_registry import (
    build_dispatch_map,
    evaluate_command_availability,
    render_cli_command_help,
)
# Re-export existing helpers without a reverse dependency from the CLI layer.
from cli_args import (
    _read_and_consume_connection_args_file,
    _read_and_consume_registry_args_file,
    _registry_argument_error_is_fatal,
    resolve_registry_cli_args as _resolve_cli_args,
    trusted_args_dirs as _connection_args_dirs,
)
from result_contract import (
    _registry_cli_success,
    _registry_cli_error,
)
from cli_runtime import configure_cli_streams, print_cli_result
from time_display import format_timestamp_for_display
from cost_confirmation import validate_cost_confirmation
from file_lock import (
    try_lock_file as _try_lock_registry_file,
    unlock_file as _unlock_registry_file,
)
from monitor_guard import monitor_tick_guard


CLI_HELP = """Migration Registry — 迁移记录管理

用法:
  <verified-registry-launcher> <command> '<json_args>'
  <verified-registry-launcher> <command> --args-file /path/to/args.json

约定:
  - stdout 始终返回一个 JSON 对象；顶层 ok 是唯一业务成功判断
  - exit code 0 表示已返回完整、可识别的结果，ok 可为 true 或 false
  - 已识别的阶段、费用、身份和确认门禁失败返回 ok=false + error_code/message
  - 未知命令、参数协议和可处理执行错误返回 ok=false、fatal=false、exit 0
  - 仅可信参数文件安全、Registry 完整性或运行环境致命故障保持非零退出码

命令（由 command_registry.py 生成）:
{commands}

数据文件: ~/.smc/migration_registry.json
加密凭据: Linux root 默认 /var/lib/smcclaw/secrets（可用 SMC_SECRET_DIR 覆盖）
""".format(commands=render_cli_command_help("registry"))


def _normalize_connection_save_args(args: Dict[str, Any]) -> Dict[str, Any]:
    """Accept the Registry output-shaped connection wrapper without ambiguity."""
    if not isinstance(args, dict):
        raise ValueError("connection_save 参数必须是 JSON 对象。")
    normalized = dict(args)
    connection = normalized.pop("connection", None)
    if connection is None:
        return normalized
    if not isinstance(connection, dict):
        raise ValueError("connection_save 的 connection 必须是 JSON 对象。")

    allowed = {"method", "host", "port", "user", "os_type", "reason", "auth"}
    unknown = sorted(set(connection) - allowed)
    if unknown:
        raise ValueError(
            "connection_save 的 connection 含不支持字段: " + ", ".join(unknown)
        )

    auth = connection.get("auth")
    flattened = {key: value for key, value in connection.items() if key != "auth"}
    if auth is not None:
        if not isinstance(auth, dict):
            raise ValueError("connection_save 的 connection.auth 必须是 JSON 对象。")
        auth_allowed = {"type", "password", "key_file"}
        auth_unknown = sorted(set(auth) - auth_allowed)
        if auth_unknown:
            raise ValueError(
                "connection_save 的 connection.auth 含不支持字段: "
                + ", ".join(auth_unknown)
            )
        if "type" in auth:
            flattened["auth_type"] = auth["type"]
        for key in ("password", "key_file"):
            if key in auth:
                flattened[key] = auth[key]

    for key, value in flattened.items():
        if key in normalized and normalized[key] != value:
            raise ValueError(
                f"connection_save 参数冲突: {key} 同时出现在顶层和 connection 中。"
            )
        normalized[key] = value
    return normalized


def _print_registry_cli_result(result: Dict[str, Any]) -> None:
    print_cli_result(result, pretty=True)


def main():
    # Keep the same UTF-8 wire contract even in isolated embedded Python.
    configure_cli_streams()
    argv = sys.argv[1:]

    if not argv:
        print(CLI_HELP, file=sys.stderr)
        _print_registry_cli_result(
            _registry_cli_error(
                ValueError(
                    "未提供 Registry 命令；请通过已验证的 launcher "
                    "使用 --help 查看命令。"
                ),
                fallback_code="MISSING_COMMAND",
            )
        )
        return
    if argv[0] in ("-h", "--help", "help"):
        print(CLI_HELP, file=sys.stderr)
        return

    command = argv[0]
    try:
        raw_args, _from_args_file = _resolve_cli_args(
            argv,
            "registry_ops.py",
            consume_args_file=(command == "connection_save"),
        )
    except (OSError, ValueError, RuntimeError) as e:
        message = f"Registry 参数文件处理失败: {e}"
        fatal = _registry_argument_error_is_fatal(message)
        _print_registry_cli_result(
            _registry_cli_error(
                ValueError(message),
                fallback_code="ARGUMENT_FILE_ERROR",
                fatal=fatal,
                retryable=not fatal,
            )
        )
        if fatal:
            print(message, file=sys.stderr)
            sys.exit(1)
        return

    func_map = build_dispatch_map("registry", vars(registry_service))

    if raw_args in ("-h", "--help"):
        print(CLI_HELP, file=sys.stderr)
        sys.exit(0)

    if command not in func_map:
        message = (
            f"未知命令: {command}。请通过已验证的 Registry launcher 使用 --help，"
            "或读取 references/command-reference.md 查看可用命令。"
        )
        _print_registry_cli_result(
            _registry_cli_error(
                ValueError(message),
                fallback_code="UNKNOWN_COMMAND",
            )
        )
        return

    try:
        args = json.loads(raw_args)
    except json.JSONDecodeError as e:
        message = (
            f"参数 JSON 解析失败: {e}。PowerShell/CMD 推荐使用 --args-file <path>"
        )
        _print_registry_cli_result(
            _registry_cli_error(
                ValueError(message),
                fallback_code="INVALID_JSON",
            )
        )
        return

    if command == "connection_save":
        try:
            args = _normalize_connection_save_args(args)
            if not _from_args_file and any(
                args.get(key) not in (None, "")
                for key in ("password", "key_file")
            ):
                raise ValueError(
                    "connection_save 禁止内联密码或私钥路径；必须使用可信工作区中的"
                    "一次性 --args-file 绝对路径。"
                )
        except ValueError as e:
            message = f"connection_save 参数结构错误: {e}"
            fatal = _registry_argument_error_is_fatal(message)
            _print_registry_cli_result(
                _registry_cli_error(
                    ValueError(message),
                    fallback_code="INVALID_ARGUMENTS",
                    fatal=fatal,
                    retryable=not fatal,
                )
            )
            if fatal:
                print(message, file=sys.stderr)
                sys.exit(1)
            return

    if command == "registry_confirm_report_receipt" and not _from_args_file:
        _print_registry_cli_result(
            _registry_cli_error(
                ValueError(
                    "registry_confirm_report_receipt 禁止内联 confirmation_text；"
                    "必须使用可信工作区中已消费的一次性 --args-file。"
                ),
                fallback_code="INVALID_ARGUMENTS",
            )
        )
        return

    availability_result = evaluate_command_availability(
        "registry",
        command,
        args if isinstance(args, dict) else {},
    )
    if availability_result is not None:
        _print_registry_cli_result(availability_result)
        return

    try:
        if command == "registry_sync" and isinstance(args, dict) and "user_interval_seconds" in args:
            raise ValueError("CODE_OWNED_FIELD: 提醒间隔由迁移任务创建或启动时记录。")
        result = func_map[command](**args)
        _print_registry_cli_result(_registry_cli_success(result))
    except ValueError as e:
        _print_registry_cli_result(
            _registry_cli_error(
                e,
                fallback_code="REGISTRY_BUSINESS_ERROR",
            )
        )
        sys.exit(0)
    except (OSError, RuntimeError) as e:
        message = f"命令 {command} 的 Registry 完整性或运行环境故障: {e}"
        print(message, file=sys.stderr)
        _print_registry_cli_result(
            _registry_cli_error(
                e,
                fallback_code="REGISTRY_INTEGRITY_ERROR",
                fatal=True,
                retryable=False,
            )
        )
        sys.exit(1)
    except Exception as e:
        message = f"命令 {command} 未完成: {e}"
        _print_registry_cli_result(
            _registry_cli_error(
                RuntimeError(message),
                fallback_code="REGISTRY_EXECUTION_ERROR",
            )
        )
        return


if __name__ == "__main__":
    main()
