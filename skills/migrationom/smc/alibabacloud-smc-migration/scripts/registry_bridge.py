"""Registry bridge: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Optional, Dict, Any
import runtime_logging


def _sync_migration_registry(**kwargs) -> dict:
    """Persist SMC state without making cloud operations depend on Agent memory."""
    try:
        import registry_service

        record = registry_service.registry_sync(**kwargs)
        synced = {
            "status": "synced",
            "record_id": record.get("id", ""),
            "updated_at": record.get("updated_at", ""),
        }
        for key in (
            "stage",
            "stage_key",
            "stage_state",
            "resume_stage",
            "completed_stages",
            "skipped_stages",
        ):
            if key in record:
                synced[key] = record[key]
        if "stage" in record:
            synced["workflow_stage"] = record["stage"]
        if kwargs.get("sync_sample") and record.get("sync_sample", {}).get("moving"):
            synced["moving_sync_total"] = True
        return synced
    except Exception as exc:
        runtime_logging.log.error(f"[migration_registry] 自动同步失败: {exc}")
        message = str(exc)
        error_code = (
            message.split(":", 1)[0]
            if re.match(r"^[A-Z][A-Z0-9_]+:", message)
            else "REGISTRY_SYNC_FAILED"
        )
        return {
            "status": "error",
            "error_code": error_code,
            "error": message,
        }


def _load_registry_record(record_id: str) -> Dict[str, Any]:
    if not isinstance(record_id, str) or not record_id:
        raise ValueError("connection_id 必须是非空 Migration Registry 记录 ID。")
    import registry_service

    return registry_service.registry_load(record_id)


def _require_connection_method(
    record_id: str,
    *,
    command: str,
    allowed_methods: set,
) -> Dict[str, Any]:
    record = _load_registry_record(record_id)
    connection = record.get("connection")
    if not isinstance(connection, dict):
        raise ValueError(f"连接记录 {record_id} 的 connection 格式无效。")
    method = str(connection.get("method", "local"))
    if method not in allowed_methods:
        if command == "wait_source" and method == "local":
            raise ValueError(
                "LOCAL_SOURCE_REQUIRES_GET_LOCAL_SOURCE_ID: local connection "
                "只能调用 get_local_source_id，禁止使用 token/latest-created 选择迁移源。"
            )
        if command == "get_local_source_id":
            raise ValueError(
                "LOCAL_SOURCE_ID_REQUIRES_LOCAL_CONNECTION: "
                "get_local_source_id 仅允许 method=local 的连接记录。"
            )
        raise ValueError(
            f"命令 {command} 不支持 connection.method={method}。"
        )
    return record


def _require_workflow_stage(
    record: Dict[str, Any],
    *,
    command: str,
    stage: int,
    completed_stage: int = 0,
) -> None:
    completed = record.get("completed_stages")
    completed = completed if isinstance(completed, list) else []
    if record.get("stage") != stage or (
        completed_stage and completed_stage not in completed
    ):
        suffix = (
            f" 且 Stage {completed_stage} 已完成"
            if completed_stage
            else ""
        )
        raise ValueError(
            f"WORKFLOW_STAGE_MISMATCH: 命令 {command} 要求当前为 "
            f"Stage {stage}{suffix}，实际为 Stage {record.get('stage')}。"
        )


class JobRegionRequiredError(ValueError):
    """The caller must supply a region before an exact cloud query is possible."""


def _resolve_job_region(
    job_id: str,
    region_id: Optional[str] = None,
) -> str:
    """Resolve a job's target region without guessing or using a default region."""
    if not isinstance(job_id, str) or not job_id.strip():
        raise ValueError("job_id 不能为空。")
    if region_id is not None and not isinstance(region_id, str):
        raise ValueError("region_id 必须是字符串。")

    explicit_region = (region_id or "").strip()
    if explicit_region:
        return explicit_region

    try:
        import registry_service

        records = registry_service.registry_list().get("sources", [])
    except Exception as exc:
        raise ValueError(
            f"任务 {job_id} 未提供 region_id，且 Migration Registry 读取失败；"
            "请提供该任务的目标地域。禁止使用默认地域或根据任务 ID 前缀推断。"
        ) from exc

    matched_regions = sorted(
        {
            str(record.get("region_id", "")).strip()
            for record in records
            if isinstance(record, dict)
            and record.get("job_id") == job_id
            and str(record.get("region_id", "")).strip()
        }
    )
    if len(matched_regions) == 1:
        resolved_region = matched_regions[0]
        runtime_logging.log.info(
            f"[job_region] 从 Migration Registry 解析目标地域, "
            f"job_id={job_id}, region={resolved_region}"
        )
        return resolved_region
    if len(matched_regions) > 1:
        raise JobRegionRequiredError(
            f"任务 {job_id} 在 Migration Registry 中对应多个目标地域："
            f"{', '.join(matched_regions)}；请明确提供 region_id。"
        )
    raise JobRegionRequiredError(
        f"任务 {job_id} 未提供 region_id，Migration Registry 中也没有该任务的"
        "目标地域；请提供 region_id。禁止使用默认地域或根据任务 ID 前缀推断。"
    )


def _normalize_actual_data_used_gb(value: Any) -> Optional[Dict[str, float]]:
    """Return the canonical JSON shape: {"1": used_gb, "2": used_gb}."""
    if value is None:
        return None
    if isinstance(value, list):
        value = {str(index): used for index, used in enumerate(value, start=1)}
    if not isinstance(value, dict):
        raise ValueError(
            "actual_data_used_gb 必须是按数据盘索引组织的对象，"
            "例如 {\"1\": 35, \"2\": 60}；禁止传入单个数字。"
        )
    normalized: Dict[str, float] = {}
    for raw_index, raw_used in value.items():
        index = str(raw_index)
        if not index.isdigit() or int(index) < 1:
            raise ValueError("actual_data_used_gb 的数据盘索引必须是正整数。")
        if not isinstance(raw_used, (int, float)) or isinstance(raw_used, bool) or raw_used < 0:
            raise ValueError(f"actual_data_used_gb[{index}] 必须是非负数。")
        normalized[str(int(index))] = raw_used
    return normalized


def _persist_source_analysis(record_id: str, result: Dict[str, Any]) -> Dict[str, Any]:
    """Persist a successful controlled analysis before the workflow can continue."""
    canonical_data = _normalize_actual_data_used_gb(
        result.get("actual_data_used_gb", {})
    ) or {}
    result["actual_data_used_gb"] = canonical_data
    result["workflow_stage"] = 2
    result["checkpoint_required"] = False
    result["next_operation"] = "estimate_cost"
    result["next_allowed_operations"] = ["estimate_cost"]
    if not record_id:
        return result
    analyzed_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    source_analysis = {
        "actual_system_used_gb": result.get("actual_system_used_gb", 0),
        "actual_data_used_gb": canonical_data,
        "total_actual_data_gb": result.get("total_actual_data_gb", 0),
        "os_type": result.get("os_type", ""),
        "analyzed_at": analyzed_at,
    }
    for key in (
        "analysis_basis",
        "usage_is_exact",
        "system_disk_capacity_gb",
        "data_disk_capacities_gb",
        "cpu_cores",
        "memory_total_gb",
    ):
        if key in result:
            source_analysis[key] = result[key]
    registry = _sync_migration_registry(
        id=record_id,
        os_type=result.get("os_type", ""),
        source_analysis=source_analysis,
    )
    if registry.get("status") != "synced":
        return {
            "status": "error",
            "error_code": "source_analysis_registry_sync_failed",
            "error": "源端分析已完成，但结果写入 Migration Registry 失败；已停止后续迁移流程。",
            "Registry": registry,
        }
    result["Registry"] = registry
    return result


def _load_persisted_source_analysis(source_id: str) -> Optional[Dict[str, Any]]:
    """Load the last controlled analysis associated with an imported source."""
    try:
        import registry_service

        for record in registry_service.registry_list().get("sources", []):
            if record.get("source_id") != source_id:
                continue
            analysis = record.get("source_analysis")
            if not isinstance(analysis, dict) or not analysis:
                return None
            data_used = _normalize_actual_data_used_gb(
                analysis.get("actual_data_used_gb", {})
            ) or {}
            system_used = analysis.get("actual_system_used_gb")
            if not isinstance(system_used, (int, float)) or system_used < 0:
                return None
            return {
                **analysis,
                "actual_system_used_gb": system_used,
                "actual_data_used_gb": data_used,
                "record_id": record.get("id", ""),
            }
    except Exception as exc:
        runtime_logging.log.warning(f"[create_job] 读取已保存源端分析失败: {exc}")
    return None


def _sync_registry_from_job(job: dict) -> dict:
    """Map an SMC job snapshot to the Migration Registry lifecycle schema."""
    status = str(job.get("Status", ""))
    workflow_progress = job.get("WorkflowProgress")
    if not isinstance(workflow_progress, dict):
        workflow_progress = _derive_workflow_progress(
            status, str(job.get("BusinessStatus", ""))
        )
    fields: Dict[str, Any] = {
        "source_id": job.get("SourceId", ""),
        "job_id": job.get("JobId", ""),
        "region_id": job.get("RegionId", ""),
    }
    for registry_key, job_key in (
        ("image_id", "ImageId"),
        ("image_name", "ImageName"),
        ("start_time", "StartTime"),
        ("end_time", "EndTime"),
    ):
        if job.get(job_key):
            fields[registry_key] = job[job_key]

    sync = job.get("SyncProgress") or {}
    if status == "Running" and job.get("BusinessStatus") == "Syncing":
        if sync.get("total_bytes") is not None and sync.get("transferred_bytes") is not None:
            fields["sync_sample"] = {
                "size": sync["transferred_bytes"], "total": sync["total_bytes"],
                "reported_reliable": sync.get("total_reliable"),
            }
    else:
        fields["sync_sample"] = {}

    if status == "Finished":
        fields.update(
            workflow_event="job_finished",
            status="finished",
            error_code="",
        )
    elif status in {"InError", "TestNotPass", "Stopped", "Expired"}:
        fields.update(
            workflow_event="job_error",
            status="error",
            error_code=job.get("ErrorCode", "") or status,
        )
    elif status in {"TestRunning"}:
        fields.update(
            workflow_event="test_running",
            status="testing",
            error_code="",
        )
    elif status == "TestSucceed":
        fields.update(
            workflow_event="test_passed",
            status="ready",
            error_code="",
        )
    elif status == "Ready":
        # Ready alone does not prove whether the test run has passed.
        fields.update(status="ready", error_code="")
    elif (
        status in {"Running", "Waiting"}
        and workflow_progress.get("formal_migration_started") is True
    ):
        fields.update(
            workflow_event="formal_started",
            status="migrating",
            error_code="",
        )

    return _sync_migration_registry(**fields)


def _derive_workflow_progress(status: str, business_status: str = "") -> dict:
    """Return conservative stage markers so TestRunning is never shown as complete."""
    if status == "TestRunning":
        return {
            "phase": "test_running",
            "test_run_state": "in_progress",
            "test_run_completed": False,
            "formal_migration_started": False,
            "progress_marker": "[> Migration test run]",
        }
    if status == "TestSucceed":
        return {
            "phase": "test_passed",
            "test_run_state": "passed",
            "test_run_completed": True,
            "formal_migration_started": False,
            "progress_marker": "[v Migration test run] [ Formal migration]",
        }
    if status == "Waiting" or (
        status == "Running" and business_status in {"Syncing", "Processing", "Cleaning"}
    ):
        return {
            "phase": "formal_migration",
            "test_run_state": "passed",
            "test_run_completed": True,
            "formal_migration_started": True,
            "progress_marker": "[v Migration test run] [> Formal migration]",
        }
    if status == "Running":
        return {
            "phase": "running_unknown",
            "test_run_state": "unknown",
            "test_run_completed": None,
            "formal_migration_started": None,
            "progress_marker": "[> Migration test run]",
            "evidence_required": "Use BusinessStatus or test-run report/history before advancing the stage.",
        }
    if status == "Finished":
        return {
            "phase": "finished",
            "test_run_state": "passed",
            "test_run_completed": True,
            "formal_migration_started": True,
            "progress_marker": "[v Migration test run] [v Formal migration]",
        }
    if status == "TestNotPass":
        return {
            "phase": "test_failed",
            "test_run_state": "failed",
            "test_run_completed": False,
            "formal_migration_started": False,
            "progress_marker": "[! Migration test run]",
        }
    if status == "Ready":
        return {
            "phase": "ready",
            "test_run_state": "unknown",
            "test_run_completed": None,
            "formal_migration_started": False,
            "progress_marker": "[ Migration test run]",
            "evidence_required": "Use test-run report/history before claiming the test run passed.",
        }
    return {
        "phase": "unknown",
        "test_run_state": "unknown",
        "test_run_completed": None,
        "formal_migration_started": False,
        "progress_marker": "[ Migration test run]",
    }
