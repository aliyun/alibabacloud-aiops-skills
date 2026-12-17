"""Completion report: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import re
from typing import Optional, Dict, Any
import job_queries
import migration_common
import report_views


def export_delivered_report(
    reports: list[str], selected_job: str, language: str, report_format: str = "md",
) -> dict:
    """Prepare a host attachment from messages already delivered in this conversation."""
    if report_format not in ("md", "txt"):
        raise ValueError("report_format 必须是 md 或 txt。")
    if not isinstance(reports, list) or not all(isinstance(body, str) for body in reports):
        raise ValueError("delivered_reports 必须是当前会话已投递报告的字符串数组。")
    if not isinstance(selected_job, str):
        raise ValueError("report_job_id 必须是字符串。")
    by_job = {}
    for body in reports:
        if re.fullmatch(r"j-[A-Za-z0-9-]+", body):
            by_job.setdefault(body, "")
            continue
        if not body.startswith(("# 迁移完成报告\n", "# Migration Completion Report\n",
                                "# 迁移完成报告\r\n", "# Migration Completion Report\r\n")):
            continue
        identity = re.search(r"^\| (?:任务 ID|Job ID) \| (j-[A-Za-z0-9-]+) \|\r?$", body, re.M)
        if identity:
            by_job[identity[1]] = body
    if not selected_job and len(by_job) == 1:
        selected_job = next(iter(by_job))
    english = language == "en-US"
    if selected_job not in by_job:
        if not selected_job and len(by_job) > 1:
            choices = ", ".join(by_job)
            message = (f"Which job's report would you like to download? {choices}" if english
                       else f"要下载哪个任务的报告？{choices}")
            required_input = {"report_job_id": list(by_job)}
        else:
            message = ("Please quote the delivered completion report." if english
                       else "请引用要下载的那份完成报告。")
            required_input = {"delivered_reports": {"source": "quoted_report_message"}}
        return {
            "ok": True, "status": "user_choice_required", "candidate_job_ids": list(by_job),
            "next_step": {"kind": "user_input", "name": "select_report",
                          "required_input": required_input,
                          "reason_code": "REPORT_SELECTION_REQUIRED"},
            "assistant_turn_terminal": True, "additional_launcher_operations_allowed": False,
            "launcher_operation_budget_remaining": 0, "message": message,
            "message_contract": migration_common._terminal_message_contract("prepare_smc_request.message"),
        }
    import registry_service

    # A quote identifies the delivered language even when the download request
    # is in another language. A job ID alone can use its only saved version.
    quoted = by_job[selected_job]
    report_language = language
    if quoted:
        report_language = "zh-CN" if quoted.startswith("# 迁移完成报告") else "en-US"
    content = registry_service._saved_completion_report(
        selected_job, report_language, exact_language=bool(quoted),
    ) or quoted
    if not content:
        return {
            "ok": True, "status": "success", "report_job_id": selected_job,
            "next_step": {"kind": "workflow_route", "name": "use_delivered_report_text",
                          "next_reference": "references/workflows/stage-7-report.md",
                          "required_input": {"report_job_id": selected_job},
                          "reason_code": "LEGACY_REPORT_TEXT_REQUIRED"},
            "assistant_turn_terminal": False, "additional_launcher_operations_allowed": True,
            "launcher_operation_budget_remaining": 1,
        }
    media_type = "text/plain" if report_format == "txt" else "text/markdown"
    return {
        "ok": True, "status": "success",
        "attachment": {"filename": f"migration-completion-report-{selected_job}.{report_format}",
                       "content_type": f"{media_type}; charset=utf-8", "content": content},
        "next_step": {"kind": "render", "name": "attach_report", "required_input": {},
                      "reason_code": "REPORT_ATTACHMENT_READY"},
        "assistant_turn_terminal": False, "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
    }


def _summarize_test_run_evidence(reports_result: Dict[str, Any]) -> dict:
    """Return the fixed completion-report evidence without full report payloads."""
    reports = reports_result.get("TestRunReports")
    if not isinstance(reports, list) or not reports:
        return {
            "available": True,
            "result": "not_run",
            "total": 0,
            "counts": {
                "normal": 0,
                "warn": 0,
                "critical": 0,
                "unset": 0,
                "other": 0,
            },
            "other_statuses": {},
            "warning_or_critical_items": [],
        }

    latest_report = max(
        reports,
        key=lambda report: (
            str(report.get("EndTime", "")),
            str(report.get("StartTime", "")),
            str(report.get("TestRunId", "")),
        ),
    )
    return job_queries._summarize_one_test_run_report(latest_report)


def prepare_completion_report(
    job_id: str,
    region_id: Optional[str] = None,
    locked_language: str = "",
) -> dict:
    """Prepare deterministic Stage 7 evidence, checkpoint, and fixed report."""
    language = migration_common._validate_monitor_language(locked_language)
    registry_guard = _guard_completion_report_registry_entry(job_id, language)
    if registry_guard is not None:
        return registry_guard
    job = job_queries.query_job(job_id, region_id)
    registry_sync = job.get("Registry")
    if not isinstance(registry_sync, dict) or registry_sync.get("status") != "synced":
        return {
            "ok": False,
            "status": "error",
            "error_code": "REGISTRY_SYNC_FAILED",
            "message": "任务状态已查询，但 Migration Registry 同步失败。",
            "Registry": registry_sync or {"status": "error"},
        }
    if job.get("Status") != "Finished":
        return {
            "ok": False,
            "status": "error",
            "error_code": "JOB_NOT_FINISHED",
            "message": (
                f"任务 {job_id} 当前状态为 {job.get('Status') or 'Unknown'}，"
                "尚不能准备完成报告。"
            ),
        }

    try:
        reports_result = job_queries.query_test_run_reports(job_id, region_id=region_id)
        evidence = _summarize_test_run_evidence(reports_result)
    except Exception as exc:
        evidence = {
            "available": False,
            "result": "unavailable",
            "message": str(exc),
        }

    import registry_service

    records = registry_service.registry_list().get("sources", [])
    record = next(
        (
            item
            for item in records
            if isinstance(item, dict) and item.get("job_id") == job_id
        ),
        {},
    )
    result = {
        "status": "success",
        "report_ready": True,
        "Job": {
            key: job.get(key)
            for key in (
                "JobId",
                "SourceId",
                "RegionId",
                "ImageId",
                "ImageName",
                "SystemDiskSize",
                "SystemDisk",
                "DataDisks",
                "StartTime",
                "EndTime",
                "DisplayTimes",
                "Status",
            )
        },
        "Source": {
            "SourceId": job.get("SourceId", ""),
            "SourceName": record.get("source_name", ""),
            "OSType": record.get("os_type", ""),
        },
        "TestRunEvidence": evidence,
        "next_action": "remove_current_monitor",
        "cleanup_required": True,
        "next_operation": "remove_current_monitor",
        "next_allowed_operations": ["remove_current_monitor"],
    }
    message = report_views._render_completion_report_message(result, language)
    checkpoint = registry_service._checkpoint_report_delivery(job_id, message, language)
    if checkpoint.get("stage_state") != "blocked" or checkpoint.get("resume_stage") != 7:
        raise RuntimeError("REPORT_DELIVERY_CHECKPOINT_FAILED: Stage 7 未保持为待交付状态。")
    result["Registry"] = {
        "status": "synced",
        "record_id": checkpoint.get("id", ""),
        "workflow_stage": checkpoint.get("workflow_stage"),
        "stage_state": checkpoint.get("stage_state"),
        "resume_stage": checkpoint.get("resume_stage"),
        "stage_reason": checkpoint.get("stage_reason"),
    }
    result["message"] = checkpoint["report_message"]
    return result


def _completion_report_registry_error(
    error_code: str,
    message: str,
) -> Dict[str, Any]:
    """Return a handled terminal error for an invalid Stage 7 entry."""
    return {
        "ok": False,
        "status": "error",
        "error_code": error_code,
        "message": message,
        "fatal": False,
        "retryable": False,
        "assistant_turn_terminal": True,
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
        "next_allowed_operations": [],
        "post_result_allowed_tool_names": [],
        "message_contract": migration_common._terminal_message_contract(
            "prepare_completion_report.guard.message"
        ),
    }


def _guard_completion_report_registry_entry(
    job_id: str,
    language: str,
) -> Optional[Dict[str, Any]]:
    """Fail closed unless one unfinished record may enter report preparation."""
    import registry_service

    records = registry_service.registry_list().get("sources", [])
    matches = [
        record
        for record in records
        if isinstance(record, dict) and record.get("job_id") == job_id
    ]
    if len(matches) != 1:
        if language == "en-US":
            message = (
                f"No unique Migration Registry record was found for job {job_id}; "
                "the completion report cannot be prepared."
            )
        else:
            message = (
                f"未找到与任务 {job_id} 唯一匹配的 Migration Registry 记录，"
                "无法准备完成报告。"
            )
        return _completion_report_registry_error(
            "REGISTRY_RECORD_NOT_FOUND",
            message,
        )

    resume_stage = matches[0].get("resume_stage")
    if resume_stage is None:
        if language == "en-US":
            message = (
                "This migration record is already complete and cannot automatically "
                "re-enter Stage 7. Only an explicit report-missing request may first "
                "reopen it through the controlled report_missing flow."
            )
        else:
            message = (
                "迁移记录已完成，不能自动重新进入 Stage 7。只有用户明确反馈未收到报告后，"
                "才能先通过受控的 report_missing 流程重开。"
            )
        return _completion_report_registry_error(
            "WORKFLOW_ALREADY_COMPLETED",
            message,
        )

    if resume_stage not in {5, 7}:
        if language == "en-US":
            message = (
                f"This migration record must resume from Stage {resume_stage}, so the "
                "completion report cannot be prepared. Continue from that stage."
            )
        else:
            message = (
                f"迁移记录当前应从 Stage {resume_stage} 恢复，不能准备完成报告；"
                "请从该阶段继续。"
            )
        return _completion_report_registry_error(
            "WORKFLOW_STAGE_MISMATCH",
            message,
        )
    return None
