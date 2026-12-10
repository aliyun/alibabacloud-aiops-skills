"""Source identity: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import re
import sys
import json
import time
from pathlib import Path
from datetime import datetime, timezone
from typing import Optional, Dict, Any
import runtime_logging
import host_execution
import registry_bridge
import connection_runtime


def _read_local_last_source_id(os_type: Optional[str] = None) -> dict:
    r"""从本地 SMC 客户端目录的 client_data(JSON) 读取 status.last_source_id。

    本机导入场景下用于精确定位「本机」注册的迁移源，避免用 list_sources 全量
    扫描 + hostname 猜测（无法区分本机源与其他源）。
    client_data.status.last_region_id 仅与 last_job_id 配对为历史任务目标地域，
    绝不解释为迁移源地域。
    client_data 路径：Linux /smc/go2aliyun_client*/client_data，
    Windows C:\smc\go2aliyun_client*\client_data。
    """
    os_type = os_type or ("windows" if sys.platform == "win32" else "linux")
    roots = ([Path("C:/smc"), Path("C:/Program Files/smc"), Path.home() / ".smc"]
             if os_type.lower() == "windows"
             else [Path("/smc"), Path.home() / ".smc"])

    candidates = []
    for root in roots:
        if not root.exists() or not root.is_dir():
            continue
        try:
            for child in root.iterdir():
                if child.is_dir() and "go2aliyun" in child.name.lower():
                    cd = child / "client_data"
                    if cd.is_file():
                        candidates.append(cd)
        except OSError:
            continue

    result = {
        "source_id": "",
        "last_job_region_id": "",
        "job_id": "",
        "client_data_path": "",
    }
    # 取 mtime 最新且含 last_source_id 的 client_data
    for cd in sorted(candidates, key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            data = json.loads(cd.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            continue
        status = (data or {}).get("status") or {}
        sid = status.get("last_source_id") or ""
        if sid:
            return {
                "source_id": sid,
                "last_job_region_id": status.get("last_region_id") or "",
                "job_id": status.get("last_job_id") or "",
                "client_data_path": str(cd),
            }
        # 记录第一个存在但无 source_id 的路径，便于诊断
        if not result["client_data_path"]:
            result["client_data_path"] = str(cd)
    return result


def _read_remote_last_source_id(connection_id: str,
                                os_type: str = "linux") -> dict:
    """通过已保存的 SSH 连接精确读取目标机 client_data.last_source_id。

    远端命令由代码固定定义，且只输出合法 SourceId；不会把 client_data 全文、
    SSH 凭据或其他目标机信息带回调用结果。
    """
    connection_args = connection_runtime._connection_target_runtime_args(connection_id)
    if os_type.lower() == "windows":
        command = (
            'powershell -NoProfile -NonInteractive -Command '
            '"$files=Get-ChildItem -Path '
            "'C:\\smc\\go2aliyun_client*\\client_data' "
            '-File -ErrorAction SilentlyContinue | '
            'Sort-Object LastWriteTime -Descending; '
            'foreach($f in $files){try{$data=Get-Content -Raw '
            '-LiteralPath $f.FullName | ConvertFrom-Json; '
            '$sid=[string]$data.status.last_source_id; '
            "if($sid -match '^s-[A-Za-z0-9]+$'){Write-Output $sid;break}}catch{}}\""
        )
    else:
        command = (
            "for f in $(ls -1t /smc/go2aliyun_client*/client_data 2>/dev/null); do "
            "sid=$(grep -aoE '\"last_source_id\"[[:space:]]*:[[:space:]]*"
            "\"s-[A-Za-z0-9]+\"' \"$f\" | head -n 1 | "
            "sed -E 's/.*\"(s-[A-Za-z0-9]+)\".*/\\1/'); "
            "if [ -n \"$sid\" ]; then printf '%s\\n' \"$sid\"; break; fi; done"
        )
    try:
        result = host_execution._run_on_target(command, timeout=30, **connection_args)
    except Exception as exc:
        runtime_logging.log.warning(
            "[wait_source] 远端 client_data 读取失败: %s",
            type(exc).__name__,
        )
        return {"status": "error"}
    if result.get("returncode") != 0:
        return {"status": "error"}
    for line in str(result.get("stdout", "")).splitlines():
        candidate = line.strip()
        if re.fullmatch(r"s-[A-Za-z0-9]+", candidate):
            return {"status": "success", "source_id": candidate}
    return {"status": "not_found"}


def get_local_source_id(os_type: Optional[str] = None,
                        timeout: int = 60,
                        interval: int = 5,
                        connection_id: str = "") -> dict:
    """有界等待并读取本机 SMC 客户端 client_data 中的 last_source_id。

    本机导入迁移源后用此命令精确获取「本机」的 SourceId，
    禁止用 list_sources 全量扫描 + hostname 猜测本机源。
    指定 connection_id 时只绑定源身份，保留该记录的任务和目标地域；
    返回的 job_id、last_job_region_id 仅为客户端历史观测值。
    """
    recovery_record: Dict[str, Any] = {}
    recovery_expected_source_id = ""
    if connection_id:
        record = registry_bridge._require_connection_method(
            connection_id,
            command="get_local_source_id",
            allowed_methods={"local"},
        )
        stage = record.get("stage")
        recovery_allowed = (
            stage == 5
            or (stage == 6 and record.get("return_stage") == 5)
        )
        expected_source_id = str(record.get("source_id", "") or "")
        if recovery_allowed and re.fullmatch(r"s-[A-Za-z0-9]+", expected_source_id):
            recovery_record = record
            recovery_expected_source_id = expected_source_id
        else:
            registry_bridge._require_workflow_stage(
                record,
                command="get_local_source_id",
                stage=2,
                completed_stage=1,
            )
    timeout = max(0, min(int(timeout), 600))
    interval = max(1, min(int(interval), 30))
    started_at = time.monotonic()
    attempts = 0
    info = {
        "source_id": "",
        "last_job_region_id": "",
        "job_id": "",
        "client_data_path": "",
    }
    while True:
        attempts += 1
        info = _read_local_last_source_id(os_type)
        if info.get("source_id"):
            if recovery_expected_source_id:
                observed_source_id = str(info["source_id"])
                if observed_source_id != recovery_expected_source_id:
                    return {
                        "status": "failed",
                        "error_code": "LOCAL_RECOVERY_SOURCE_ID_MISMATCH",
                        "message": (
                            "本机客户端 SourceId 与 Registry 中的正式迁移源不一致；"
                            "已停止恢复，禁止将当前客户端误绑定到原任务。"
                        ),
                        "expected_source_id": recovery_expected_source_id,
                        "observed_source_id": observed_source_id,
                        "attempts": attempts,
                    }
                return {
                    "status": "success",
                    "message": f"本机客户端仍绑定原迁移源 {observed_source_id}",
                    "SourceId": observed_source_id,
                    "last_job_region_id": info.get("last_job_region_id", ""),
                    "job_id": info.get("job_id", ""),
                    "client_data_path": info.get("client_data_path", ""),
                    "attempts": attempts,
                    "elapsed_seconds": round(time.monotonic() - started_at, 1),
                    "Registry": {
                        "status": "verified",
                        "record_id": connection_id,
                        "stage": recovery_record.get("stage"),
                        "return_stage": recovery_record.get("return_stage"),
                    },
                    "workflow_stage": recovery_record.get("stage"),
                    "checkpoint_required": False,
                    "next_operation": "check_client_status",
                    "next_allowed_operations": ["check_client_status"],
                }
            registry_fields = dict(
                source_id=info["source_id"],
                source_identity={
                    "source_id": info["source_id"],
                    "origin": "local_client",
                    "connection_method": "local",
                    "bound_at": datetime.now(timezone.utc).strftime(
                        "%Y-%m-%dT%H:%M:%S"
                    ),
                },
                workflow_event="source_ready",
                status="ready",
            )
            if connection_id:
                registry_fields["id"] = connection_id
            else:
                # Preserve legacy lookup behavior without an explicit record.
                # Client history never owns a selected migration's job/region.
                last_job_id = info.get("job_id", "")
                if last_job_id:
                    registry_fields["job_id"] = last_job_id
                    last_job_region_id = info.get("last_job_region_id", "")
                    if last_job_region_id:
                        registry_fields["region_id"] = last_job_region_id
            registry = registry_bridge._sync_migration_registry(**registry_fields)
            return {
                "status": "success",
                "message": f"本机迁移源为 {info['source_id']}（取自 SMC 客户端 client_data）",
                "SourceId": info["source_id"],
                "last_job_region_id": info.get("last_job_region_id", ""),
                "job_id": info.get("job_id", ""),
                "client_data_path": info.get("client_data_path", ""),
                "attempts": attempts,
                "elapsed_seconds": round(time.monotonic() - started_at, 1),
                "Registry": registry,
                "workflow_stage": 2,
                "checkpoint_required": False,
                "next_operation": "analyze_source",
                "next_allowed_operations": ["analyze_source"],
            }
        if time.monotonic() - started_at >= timeout:
            return {
                "status": "not_found",
                "message": "未在本机 SMC 客户端 client_data 中找到 last_source_id。"
                           "请确认本机导入已完成（客户端注册成功），或改用远程/激活码方式确认。",
                "client_data_path": info.get("client_data_path", ""),
                "attempts": attempts,
                "elapsed_seconds": round(time.monotonic() - started_at, 1),
            }
        time.sleep(interval)
