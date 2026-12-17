"""Connection runtime: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Dict, Any
import host_validation
import migration_constants
import registry_bridge


def _connection_target_runtime_args(connection_id: str) -> Dict[str, Any]:
    """Resolve one saved connection to only the arguments accepted by the runner.

    Connection-aware public commands may receive command-specific fields such as
    ``connection_record_id`` and ``os_type``.  Those fields must never leak into
    ``_run_on_target`` calls, whose contract is deliberately narrower.
    """
    expanded = _expand_connection_args(
        "check_client_status",
        {"connection_id": connection_id},
    )
    allowed = ("mode", "host", "user", "port", "password", "key_file")
    return {name: expanded[name] for name in allowed if name in expanded}


_CONNECTION_AWARE_COMMANDS = {
    "import_source_via_ssh",
    "import_local_source",
    "check_client_status",
    "start_client",
    "stop_client",
    "restart_client",
    "view_client_logs",
    "diagnose_client_logs",
    "uninstall_client",
    "analyze_source",
    "diagnose_ssh_connection",
    "repair_source",
    "verify_target",
    "prepare_post_migration_verification",
    "run_remote_cmd",
}


_MODE_AWARE_COMMANDS = _CONNECTION_AWARE_COMMANDS - {
    "import_source_via_ssh",
    "import_local_source",
    "diagnose_ssh_connection",
    "verify_target",
    "prepare_post_migration_verification",
}


_LOCAL_CONNECTION_COMMANDS = _MODE_AWARE_COMMANDS | {"import_local_source"}


_CONNECTION_REQUIRED_COMMANDS = {
    "analyze_source",
    "import_source_via_ssh",
    "import_local_source",
    "prepare_post_migration_verification",
}


_OS_TYPE_AWARE_COMMANDS = _CONNECTION_AWARE_COMMANDS - {
    "import_local_source",
    "diagnose_ssh_connection",
}


def _expand_connection_args(command: str, args: Dict[str, Any]) -> Dict[str, Any]:
    """Resolve a Registry connection_id into runtime-only SSH parameters."""
    if command not in _CONNECTION_AWARE_COMMANDS:
        return args

    expanded = dict(args)
    connection_id = expanded.pop("connection_id", "")
    if not connection_id:
        if command in _CONNECTION_REQUIRED_COMMANDS:
            raise ValueError(
                f"connection_not_saved: 命令 {command} 必须使用已通过 connection_save "
                "保存的 connection_id；已停止执行。"
            )
        host_validation._validate_ssh_password(expanded.get("password"))
        if command in _MODE_AWARE_COMMANDS and expanded.get("mode", "ssh") == "ssh":
            host_validation._ensure_remote_ssh_supported()
            expanded["os_type"] = host_validation._ensure_ssh_source_supported(
                expanded.get("os_type", "")
            )
        elif command == "diagnose_ssh_connection":
            # The handler owns the localized Windows-agent/source boundary.
            expanded["os_type"] = str(expanded.get("os_type") or "linux")
        return expanded
    if not isinstance(connection_id, str):
        raise ValueError("connection_id 必须是 Migration Registry 记录 ID。")

    conflicting = {
        key for key in ("host", "user", "port", "password", "key_file", "mode")
        if key in expanded
    }
    if conflicting:
        raise ValueError(
            "使用 connection_id 时禁止同时传入连接参数: "
            + ", ".join(sorted(conflicting))
        )

    import registry_service

    record = registry_service.registry_load(connection_id)
    if command in {"analyze_source", "import_source_via_ssh"}:
        registry_bridge._require_workflow_stage(
            record,
            command=command,
            stage=2,
            completed_stage=1,
        )
    elif command == "import_local_source":
        if "recovery_source_id" in expanded:
            raise ValueError("recovery_source_id 只能由 Migration Registry 注入。")
        stage = record.get("stage")
        completed = record.get("completed_stages")
        completed = completed if isinstance(completed, list) else []
        recovery_allowed = (
            stage == 5
            or (stage == 6 and record.get("return_stage") == 5)
        )
        source_id = str(record.get("source_id", "") or "")
        job_id = str(record.get("job_id", "") or "")
        if stage == 2 and 1 in completed:
            pass
        elif (
            recovery_allowed
            and 1 in completed
            and re.fullmatch(r"s-[A-Za-z0-9]+", source_id)
            and re.fullmatch(r"j-[A-Za-z0-9]+", job_id)
        ):
            # Stage 5/6 仅允许恢复 Registry 已绑定的原迁移源，避免重装后
            # 注册出一个与运行中任务无关的新 SourceId。
            expanded["recovery_source_id"] = source_id
        else:
            raise ValueError(
                "WORKFLOW_STAGE_MISMATCH: LOCAL_REIMPORT_RECOVERY_NOT_ALLOWED: "
                "import_local_source 仅允许在 "
                "Stage 2，或持有精确 SourceId/JobId 的 Stage 5（含 return_stage=5 的 "
                f"Stage 6）执行；实际为 Stage {stage}。"
            )
    connection = record.get("connection", {})
    if not isinstance(connection, dict):
        raise ValueError(f"连接记录 {connection_id} 的 connection 格式无效。")
    method = connection.get("method", "local")

    if command in {"import_local_source", "import_source_via_ssh"}:
        expanded["connection_id"] = connection_id
    if method == "manual":
        if command == "diagnose_client_logs":
            expanded["mode"] = "manual"
            if record.get("os_type") and "os_type" not in expanded:
                expanded["os_type"] = record["os_type"]
            return expanded
        if command == "analyze_source":
            source_id = str(record.get("source_id", "")).strip()
            if not source_id:
                raise ValueError(
                    "MANUAL_SOURCE_ID_REQUIRED: 手动连接必须先通过 wait_source "
                    "绑定成功行中的精确 SourceId。"
                )
            expanded.update({
                "mode": "manual",
                "registry_record_id": connection_id,
                "source_id": source_id,
            })
            if record.get("os_type") and "os_type" not in expanded:
                expanded["os_type"] = record["os_type"]
            return expanded
        raise ValueError(
            f"连接记录 {connection_id} 使用 manual 模式，无法自动执行远程命令；"
            "请调用 generate_import_script 并让用户在源服务器手动执行。"
        )
    if command == "import_local_source" and method != "local":
        raise ValueError("import_local_source 仅允许使用 method=local 的连接记录。")
    if command == "import_source_via_ssh" and method != "ssh":
        raise ValueError("import_source_via_ssh 仅允许使用 method=ssh 的连接记录。")
    if method == "local":
        if command not in _LOCAL_CONNECTION_COMMANDS:
            raise ValueError(f"命令 {command} 不支持 local 连接记录。")
        if command in _MODE_AWARE_COMMANDS:
            expanded["mode"] = "local"
        if command == "analyze_source":
            expanded["registry_record_id"] = connection_id
        if (
            command in _OS_TYPE_AWARE_COMMANDS
            and record.get("os_type")
            and "os_type" not in expanded
        ):
            expanded["os_type"] = record["os_type"]
        return expanded
    if method != "ssh":
        raise ValueError(f"不支持的连接方式: {method!r}")
    if command == "diagnose_ssh_connection":
        source_os_type = str(record.get("os_type") or "linux").strip().lower()
        expanded["connection_record_id"] = connection_id
    else:
        host_validation._ensure_remote_ssh_supported()
        source_os_type = host_validation._ensure_ssh_source_supported(record.get("os_type", ""))

    host = connection.get("host", "")
    user = connection.get("user", "root")
    port = connection.get("port", 22)
    if not migration_constants._HOST_PATTERN.fullmatch(str(host)):
        raise ValueError(f"连接记录 {connection_id} 的 host 无效。")
    if not migration_constants._USER_PATTERN.fullmatch(str(user)):
        raise ValueError(f"连接记录 {connection_id} 的 user 无效。")
    if not isinstance(port, int) or not 1 <= port <= 65535:
        raise ValueError(f"连接记录 {connection_id} 的 port 无效。")

    expanded.update({"host": host, "user": user, "port": port})
    if command == "prepare_post_migration_verification":
        expanded["target_connection_id"] = connection_id
    if command == "diagnose_ssh_connection" and (
        sys.platform == "win32" or source_os_type == "windows"
    ):
        expanded["os_type"] = source_os_type
        return expanded
    auth = connection.get("auth", {})
    if not isinstance(auth, dict):
        raise ValueError(f"连接记录 {connection_id} 的 auth 格式无效。")
    auth_type = auth.get("type", "")
    if auth_type == "password":
        credential_ref = str(auth.get("credential_ref", ""))
        if not credential_ref:
            raise ValueError("保存的 SSH 密码已删除或缺失，请重新执行 connection_save。")
        import credential_store

        expanded["password"] = credential_store.load_password(credential_ref)
    elif auth_type == "key":
        key_file = str(auth.get("key_file", ""))
        if not key_file or not Path(key_file).expanduser().is_file():
            raise ValueError("保存的 SSH 私钥路径不存在，请更新连接配置。")
        expanded["key_file"] = key_file
    elif auth_type == "default":
        # Reuse normal OpenSSH identity resolution. BatchMode prevents an
        # unattended Agent turn from hanging on a password prompt.
        pass
    else:
        raise ValueError(f"不支持的 SSH 认证方式: {auth_type!r}")

    if command in _MODE_AWARE_COMMANDS:
        expanded["mode"] = "ssh"
    if command == "analyze_source":
        expanded["registry_record_id"] = connection_id
    if command == "diagnose_ssh_connection":
        expanded["os_type"] = source_os_type
    elif (
        command in _OS_TYPE_AWARE_COMMANDS
        and source_os_type
        and "os_type" not in expanded
    ):
        expanded["os_type"] = source_os_type
    return expanded
