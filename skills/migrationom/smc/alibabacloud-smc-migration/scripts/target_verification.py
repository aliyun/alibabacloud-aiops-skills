"""Target verification: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import os
import re
from typing import Optional, Dict, Any
import runtime_logging
import host_validation
import migration_constants
import host_execution
import credential_ops
import display_helpers
import job_queries
import migration_common


def verify_target(
    host: str,
    user: str = "root",
    port: int = 22,
    password: Optional[str] = None,
    key_file: Optional[str] = None,
    os_type: str = "linux",
) -> dict:
    """
    迁移后对目标 ECS 实例执行验证检查，返回结构化验证清单。

    替代 AI Agent 直接执行 lsblk/mount/hostname 等裸 shell 命令。
    所有命令为固定字符串（规范 §1.3.1）。
    仅支持 SSH 模式（验证的是迁移后的新实例）。

    Args:
        host:     目标 ECS 实例 IP（必填）
        os_type:  linux 或 windows

    Returns:
        {"status": "success", "os_type": "...", "checks": {...}, "recommendations": [...]}
    """
    # 输入校验
    if not host:
        return {"status": "error", "error": "必须提供目标 ECS 实例的 host 参数"}
    if not migration_constants._HOST_PATTERN.match(host):
        return {"status": "error", "error": f"host 含非法字符: {host!r}"}
    if not migration_constants._USER_PATTERN.match(user):
        return {"status": "error", "error": f"user 不符合规范: {user!r}"}
    if not (isinstance(port, int) and 1 <= port <= 65535):
        return {"status": "error", "error": f"port 必须是 1-65535 的整数: {port!r}"}
    if key_file and not os.path.isfile(key_file):
        return {"status": "error", "error": f"key_file 文件不存在: {key_file}"}

    runtime_logging.log.info(f"[verify_target] 开始验证目标实例, host={host}, os_type={os_type}")

    if os_type.lower() == "linux":
        # 固定命令
        lsblk_cmd = "lsblk -o NAME,SIZE,TYPE,MOUNTPOINT,FSTYPE 2>/dev/null"
        mount_cmd = "mount 2>/dev/null | grep -v cgroup | grep -v tmpfs | grep -v proc | grep -v sysfs"
        svc_cmd = "systemctl list-units --type=service --state=running --no-pager 2>/dev/null | head -20"
        hostname_cmd = "hostname 2>/dev/null"
        net_cmd = "ip addr show 2>/dev/null | grep 'inet ' || ifconfig 2>/dev/null | grep 'inet '"

        commands = {
            "disk_devices": lsblk_cmd,
            "mount_status": mount_cmd,
            "running_services": svc_cmd,
            "hostname": hostname_cmd,
            "network_interfaces": net_cmd,
        }
    else:
        # Windows 固定命令
        commands = {
            "disk_devices": "Get-Disk 2>&1",
            "mount_status": "Get-Volume 2>&1",
            "running_services": "Get-Service | Where-Object Status -eq Running | Select-Object -First 20 2>&1",
            "hostname": "hostname 2>&1",
            "network_interfaces": "ipconfig 2>&1",
        }

    checks = {}
    recommendations = []

    for check_name, cmd in commands.items():
        try:
            result = host_execution._run_on_target(
                cmd, mode="ssh", host=host, user=user, port=port,
                password=password, key_file=key_file, timeout=15,
            )
            output = (result.get("stdout") or "").strip()
            checks[check_name] = output[-3000:] if len(output) > 3000 else output
        except FileNotFoundError:
            return host_validation._ssh_dependency_missing_response()
        except Exception as e:
            checks[check_name] = f"ERROR: {e}"

    # 生成建议（Linux）
    if os_type.lower() == "linux":
        mount_output = checks.get("mount_status", "")
        disk_output = checks.get("disk_devices", "")
        # 检查是否有未挂载的数据盘
        if disk_output and "vdb" in disk_output and "/data" not in mount_output:
            recommendations.append("检测到数据盘 /dev/vdb 可能未挂载，建议手动 mount 并配置 /etc/fstab")
        if disk_output and "vdc" in disk_output and "vdc" not in mount_output:
            recommendations.append("检测到数据盘 /dev/vdc 可能未挂载，建议手动 mount 并配置 /etc/fstab")
    else:
        volume_output = checks.get("mount_status", "")
        if "No Media" in volume_output or "RAW" in volume_output:
            recommendations.append("检测到部分卷未格式化或未分配盘符，建议在磁盘管理 (diskmgmt.msc) 中检查")

    runtime_logging.log.info(f"[verify_target] 验证完成, 建议={len(recommendations)} 条")

    return {
        "status": "success",
        "os_type": os_type,
        "checks": checks,
        "recommendations": recommendations,
    }


def _query_job_read_only_for_verification(job_id: str, region_id: str) -> dict:
    """Read the exact cloud job without synchronizing or reopening Registry state."""
    client = credential_ops._get_roa_client()
    job = job_queries._find_replication_job(client, job_id, region_id)
    result = {
        "JobId": job.get("jobId", ""),
        "Status": job.get("status", ""),
        "Progress": job.get("progress", 0),
        "ErrorCode": job.get("errorCode", ""),
        "RegionId": job.get("regionId", "") or region_id,
        "SourceId": job.get("sourceId", ""),
        "ImageId": job.get("imageId", ""),
        "ImageName": job.get("imageName", ""),
        "StartTime": job.get("startTime", ""),
        "EndTime": job.get("endTime", ""),
    }
    result["DisplayTimes"] = display_helpers._format_display_times(
        result, ("StartTime", "EndTime")
    )
    return result


def _verification_check_excerpt(value: Any, missing: str) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return display_helpers._sanitize_markdown_cell(text[:500], missing)


def _render_post_migration_verification_message(
    *,
    record: Dict[str, Any],
    job: Optional[Dict[str, Any]],
    target_connection_id: str,
    target_result: Optional[Dict[str, Any]],
    overall_result: str,
    next_route: str,
    language: str,
) -> str:
    missing = "Not captured" if language == "en-US" else "未获取"
    job = job if isinstance(job, dict) else {}
    target_result = target_result if isinstance(target_result, dict) else {}
    checks = target_result.get("checks")
    checks = checks if isinstance(checks, dict) else {}
    job_id = job.get("JobId") or record.get("job_id")
    image_id = job.get("ImageId") or record.get("image_id")
    disks = _verification_check_excerpt(checks.get("disk_devices"), missing)
    mounts = _verification_check_excerpt(checks.get("mount_status"), missing)
    network = _verification_check_excerpt(checks.get("network_interfaces"), missing)
    hostname = _verification_check_excerpt(checks.get("hostname"), missing)
    services = _verification_check_excerpt(checks.get("running_services"), missing)
    recommendations = target_result.get("recommendations")
    recommendations = recommendations if isinstance(recommendations, list) else []
    if language == "en-US":
        lines = [
            "### Post-Migration Verification Results", "", "| Item | Result |", "|---|---|",
            f"| Migration job / image | {display_helpers._sanitize_markdown_cell(job_id, missing)} / {display_helpers._sanitize_markdown_cell(image_id, missing)} |",
            f"| Target connection | {display_helpers._sanitize_markdown_cell(target_connection_id, missing)} |",
            f"| System / data disks | {disks} |",
            f"| Mounts or drive letters | {mounts} |",
            f"| Network / hostname | {network} / {hostname} |",
            f"| Application services | {services} |",
            f"| Overall result | {display_helpers._sanitize_markdown_cell(overall_result, missing)} |",
            "", "**Data sources**: Migration Registry + exact read-only cloud job + `verify_target`",
        ]
        if recommendations:
            lines.extend([
                "**Actions required**: "
                + display_helpers._sanitize_markdown_cell("; ".join(str(item) for item in recommendations), missing)
            ])
        lines.append(f"**Next**: `{display_helpers._sanitize_markdown_cell(next_route, 'none')}`")
        return "\n".join(lines)
    lines = [
        "### 迁移后验证结果", "", "| 项目 | 结果 |", "|---|---|",
        f"| 迁移任务 / 镜像 | {display_helpers._sanitize_markdown_cell(job_id, missing)} / {display_helpers._sanitize_markdown_cell(image_id, missing)} |",
        f"| 目标连接 | {display_helpers._sanitize_markdown_cell(target_connection_id, missing)} |",
        f"| 系统盘 / 数据盘 | {disks} |",
        f"| 挂载或盘符 | {mounts} |",
        f"| 网络 / 主机名 | {network} / {hostname} |",
        f"| 应用服务 | {services} |",
        f"| 总体结论 | {display_helpers._sanitize_markdown_cell(overall_result, missing)} |",
        "", "**数据来源**：Migration Registry + 精确只读云端任务 + `verify_target`",
    ]
    if recommendations:
        lines.extend([
            "**待处理项**："
            + display_helpers._sanitize_markdown_cell("；".join(str(item) for item in recommendations), missing)
        ])
    lines.append(f"**下一步**：`{display_helpers._sanitize_markdown_cell(next_route, 'none')}`")
    return "\n".join(lines)


def prepare_post_migration_verification(
    migration_registry_record_id: str,
    locked_language: str,
    host: str,
    user: str = "root",
    port: int = 22,
    password: Optional[str] = None,
    key_file: Optional[str] = None,
    os_type: str = "linux",
    target_connection_id: str = "",
) -> dict:
    """Aggregate read-only Stage 7, exact-job, and target-host evidence."""
    import registry_service

    language = migration_common._validate_monitor_language(locked_language)
    record = registry_service.registry_load(migration_registry_record_id)
    completed = record.get("completed_stages")
    completed = completed if isinstance(completed, list) else []
    if record.get("resume_stage") == 7:
        overall_result = "报告待交付" if language == "zh-CN" else "report delivery pending"
        next_route = "stage_7_report"
        message = _render_post_migration_verification_message(
            record=record, job=None,
            target_connection_id=target_connection_id,
            target_result=None, overall_result=overall_result,
            next_route=next_route, language=language,
        )
        return {
            "status": "action_required",
            "overall_result": "insufficient_evidence",
            "next_route": next_route,
            "next_step": {
                "kind": "workflow_route", "name": next_route,
                "required_input": {}, "reason_code": "REPORT_DELIVERY_PENDING",
            },
            "message": message,
            "assistant_turn_terminal": True,
            "additional_launcher_operations_allowed": False,
            "launcher_operation_budget_remaining": 0,
            "message_contract": migration_common._terminal_message_contract(
                "prepare_post_migration_verification.message"
            ),
        }
    terminal_record = (
        record.get("stage") == 7
        and record.get("stage_state") == "completed"
        and record.get("resume_stage") is None
        and 7 in completed
    )
    if not terminal_record:
        overall_result = "迁移记录尚未完成" if language == "zh-CN" else "migration record is not complete"
        next_route = "stage_7_report"
        message = _render_post_migration_verification_message(
            record=record, job=None,
            target_connection_id=target_connection_id,
            target_result=None, overall_result=overall_result,
            next_route=next_route, language=language,
        )
        return {
            "status": "action_required",
            "overall_result": "insufficient_evidence",
            "next_route": next_route,
            "next_step": {
                "kind": "workflow_route", "name": next_route,
                "required_input": {}, "reason_code": "MIGRATION_NOT_COMPLETE",
            },
            "message": message,
            "assistant_turn_terminal": True,
            "additional_launcher_operations_allowed": False,
            "launcher_operation_budget_remaining": 0,
            "message_contract": migration_common._terminal_message_contract(
                "prepare_post_migration_verification.message"
            ),
        }
    job_id = str(record.get("job_id") or "")
    region_id = str(record.get("region_id") or "")
    if not re.fullmatch(r"j-[A-Za-z0-9]+", job_id) or not region_id:
        raise ValueError(
            "POST_VERIFY_JOB_CONTEXT_REQUIRED: 完成记录缺少精确 JobId 或目标地域。"
        )
    job = _query_job_read_only_for_verification(job_id, region_id)
    target_result = verify_target(
        host=host, user=user, port=port, password=password,
        key_file=key_file, os_type=os_type,
    )
    checks = target_result.get("checks")
    checks = checks if isinstance(checks, dict) else {}
    required_checks = (
        "disk_devices", "mount_status", "running_services",
        "hostname", "network_interfaces",
    )
    missing_checks = [
        name for name in required_checks
        if not str(checks.get(name) or "").strip()
        or str(checks.get(name) or "").startswith("ERROR:")
    ]
    image_matches = bool(job.get("ImageId")) and (
        not record.get("image_id") or job.get("ImageId") == record.get("image_id")
    )
    job_terminal = job.get("Status") == "Finished" and image_matches
    recommendations = target_result.get("recommendations")
    recommendations = recommendations if isinstance(recommendations, list) else []
    if not job_terminal or target_result.get("status") != "success" or missing_checks:
        overall_result = "insufficient_evidence"
        next_route = "stage_6_diagnosis"
    elif recommendations:
        overall_result = "action_required"
        next_route = "stage_6_diagnosis"
    else:
        overall_result = "passed"
        next_route = "none"
    message = _render_post_migration_verification_message(
        record=record, job=job,
        target_connection_id=target_connection_id,
        target_result=target_result, overall_result=overall_result,
        next_route=next_route, language=language,
    )
    return {
        "status": "success",
        "overall_result": overall_result,
        "next_route": next_route,
        "registry_evidence": {
            "record_id": migration_registry_record_id,
            "stage": record.get("stage"),
            "stage_state": record.get("stage_state"),
            "resume_stage": record.get("resume_stage"),
        },
        "job_evidence": job,
        "target_evidence": target_result,
        "missing_checks": missing_checks,
        "next_step": {
            "kind": "workflow_route",
            "name": next_route,
            "required_input": (
                {"diagnosis_kind": "post_migration"}
                if next_route == "stage_6_diagnosis" else {}
            ),
            "reason_code": "POST_MIGRATION_VERIFICATION_COMPLETE",
        },
        "message": message,
        "assistant_turn_terminal": True,
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
        "message_contract": migration_common._terminal_message_contract(
            "prepare_post_migration_verification.message"
        ),
    }
