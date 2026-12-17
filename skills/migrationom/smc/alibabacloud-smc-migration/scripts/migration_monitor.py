"""Migration monitor: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import json
import hashlib
import re
from typing import Optional, Dict, Any, List
import registry_store
import runtime_logging
import migration_constants
import display_helpers
import completion_report
import job_queries
import migration_common
import migration_costs
import monitor_planning
import monitor_views
import registry_bridge


_MONITOR_NEXT_ACTIONS = {
    "continue",
    "formal_cost_confirmation_required",
    "formal_cost_gate_failed",
    "formal_started_reschedule",
    "finished_report_ready",
    "error_stop",
    "paused_stop",
    "registry_repair_required",
}


def _monitor_action_result(
    *,
    next_action: str,
    next_interval_seconds: Optional[int],
    cleanup_required: bool,
    message: str,
    monitor_phase: str,
    observed_status: str,
    error_code: str = "",
    diagnosis_category: str = "",
    required_evidence: Optional[List[str]] = None,
) -> Dict[str, Any]:
    if next_action not in _MONITOR_NEXT_ACTIONS:
        raise RuntimeError(f"unknown monitor next_action: {next_action}")
    allowed_operations = (
        ["remove_current_monitor"]
        if cleanup_required
        else ["update_interval_if_changed", "readback_if_updated"]
    )
    confirmation_wait = next_action == "formal_cost_confirmation_required"
    result = {
        "status": "confirmation_required" if confirmation_wait else "success",
        "contract_version": migration_constants._MONITOR_CONTRACT_VERSION,
        "next_action": next_action,
        "next_interval_seconds": next_interval_seconds,
        "cleanup_required": cleanup_required,
        "message": message,
        "monitor_phase": monitor_phase,
        "observed_status": observed_status,
        "error_code": error_code,
        "diagnosis_category": diagnosis_category,
        "required_evidence": required_evidence or [],
        "next_allowed_operations": allowed_operations,
        "post_result_allowed_tool_names": ["cron"],
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
        "assistant_turn_terminal": True,
        "message_contract": migration_common._terminal_message_contract("monitor_tick.message"),
    }
    if next_interval_seconds is None:
        result["next_allowed_operations"] = []
        result["post_result_allowed_tool_names"] = []
    if confirmation_wait:
        result.update({
            "confirmation_required": True,
            "confirmation_status": "pending",
            "requires_new_user_message": True,
            "prior_user_confirmation_valid": False,
            "post_cleanup_next_operation": "wait_for_new_user_confirmation",
        })
    return result


def _monitor_tick_once(
    contract_version: int,
    job_id: str,
    monitor_phase: str,
    locked_language: str,
    region_id: Optional[str] = None,
    user_interval_seconds: Optional[int] = None,
) -> dict:
    """Run one complete monitor decision so the scheduler performs no SMC reasoning."""
    if (
        contract_version != migration_constants._MONITOR_CONTRACT_VERSION
        or isinstance(contract_version, bool)
    ):
        raise ValueError(
            "MONITOR_CONTRACT_VERSION_UNSUPPORTED: monitor_tick 仅接受 "
            "contract_version=2。"
        )
    language = migration_common._validate_monitor_language(locked_language)
    phase = migration_common._validate_monitor_phase(monitor_phase)
    requested_interval = migration_common._validate_monitor_interval(user_interval_seconds)
    fallback_interval = 120 if phase == "test_run" else 300

    try:
        resolved_region = registry_bridge._resolve_job_region(job_id, region_id)
        record = monitor_planning._load_monitor_registry_record(job_id, resolved_region)
    except Exception:
        message = monitor_views._render_monitor_stop_message(
            job_id=job_id,
            status="RegistryRepairRequired",
            error_code="REGISTRY_IDENTITY_INVALID",
            category="registry_sync_failed",
            language=language,
        )
        return _monitor_action_result(
            next_action="registry_repair_required",
            next_interval_seconds=fallback_interval,
            cleanup_required=True,
            message=message,
            monitor_phase=phase,
            observed_status="RegistryRepairRequired",
            error_code="REGISTRY_IDENTITY_INVALID",
            diagnosis_category="registry_sync_failed",
            required_evidence=[
                "exact job_id Registry record",
                "persisted region_id",
                "persisted test_run_mode",
            ],
        )

    formal_interval, _ = monitor_planning._select_formal_monitor_interval(
        record,
        requested_interval,
    )
    effective_phase = (
        "formal"
        if record.get("stage") == 5
        or (
            record.get("stage") == 6
            and record.get("return_stage") == 5
        )
        else phase
    )
    current_interval = (
        120 if effective_phase == "test_run" else formal_interval
    )
    test_run_mode = str(record["test_run_mode"])
    try:
        job = job_queries.query_job(
            job_id,
            resolved_region,
            detail_level="monitor",
        )
    except Exception:
        message = monitor_views._render_monitor_stop_message(
            job_id=job_id,
            status="QueryFailed",
            error_code="SMC_QUERY_FAILED",
            category="smc_api_query_failed",
            language=language,
        )
        return _monitor_action_result(
            next_action="error_stop",
            next_interval_seconds=current_interval,
            cleanup_required=True,
            message=message,
            monitor_phase=phase,
            observed_status="QueryFailed",
            error_code="SMC_QUERY_FAILED",
            diagnosis_category="smc_api_query_failed",
            required_evidence=[
                "launcher result envelope",
                "SMC request ID when available",
            ],
        )

    registry_result = job.get("Registry")
    if (
        not isinstance(registry_result, dict)
        or registry_result.get("status") != "synced"
    ):
        message = monitor_views._render_monitor_stop_message(
            job_id=job_id,
            status=str(job.get("Status", "") or "Unknown"),
            error_code="REGISTRY_SYNC_FAILED",
            category="registry_sync_failed",
            language=language,
        )
        return _monitor_action_result(
            next_action="registry_repair_required",
            next_interval_seconds=current_interval,
            cleanup_required=True,
            message=message,
            monitor_phase=phase,
            observed_status=str(job.get("Status", "") or "Unknown"),
            error_code="REGISTRY_SYNC_FAILED",
            diagnosis_category="registry_sync_failed",
            required_evidence=[
                "Registry error_code",
                "Registry record identity",
                "queried job snapshot",
            ],
        )

    status = str(job.get("Status", "") or "Unknown")
    workflow_progress = job.get("WorkflowProgress")
    workflow_progress = (
        workflow_progress if isinstance(workflow_progress, dict) else {}
    )

    if status == "Finished":
        prepared = completion_report.prepare_completion_report(
            job_id,
            resolved_region,
            locked_language=language,
        )
        if (
            prepared.get("report_ready") is True
            and isinstance(prepared.get("Registry"), dict)
            and prepared["Registry"].get("stage_state") == "blocked"
            and prepared["Registry"].get("resume_stage") == 7
            and prepared["Registry"].get("stage_reason")
            == "report_delivery_pending"
        ):
            return _monitor_action_result(
                next_action="finished_report_ready",
                next_interval_seconds=formal_interval,
                cleanup_required=True,
                message=str(prepared.get("message", "")),
                monitor_phase=phase,
                observed_status=status,
            )
        message = monitor_views._render_monitor_stop_message(
            job_id=job_id,
            status=status,
            error_code=str(
                prepared.get("error_code", "REPORT_PREPARATION_FAILED")
            ),
            category="completion_report_preparation_failed",
            language=language,
        )
        return _monitor_action_result(
            next_action=(
                "registry_repair_required"
                if prepared.get("error_code") == "REGISTRY_SYNC_FAILED"
                else "error_stop"
            ),
            next_interval_seconds=formal_interval,
            cleanup_required=True,
            message=message,
            monitor_phase=phase,
            observed_status=status,
            error_code=str(
                prepared.get("error_code", "REPORT_PREPARATION_FAILED")
            ),
            diagnosis_category="completion_report_preparation_failed",
            required_evidence=[
                "prepare_completion_report result envelope",
                "Stage 7 Registry checkpoint",
            ],
        )

    if status in {"InError", "TestNotPass", "Expired"}:
        category = {
            "InError": "replication_job_error",
            "TestNotPass": "test_run_failed",
            "Expired": "replication_job_expired",
        }[status]
        evidence = (
            ["ErrorCode", "StatusInfo", "relevant test-run report"]
            if status == "TestNotPass"
            else ["ErrorCode", "StatusInfo", "replication job snapshot"]
        )
        test_run_summary = (
            job_queries._query_monitor_test_run_summary(job_id, resolved_region)
            if status == "TestNotPass" else {}
        )
        message = (
            monitor_views._render_monitor_test_run_critical_message(
                job,
                test_run_summary,
                language,
            )
            if test_run_summary.get("critical") is True else
            monitor_views._render_monitor_stop_message(
                job_id=job_id,
                status=status,
                error_code=str(job.get("ErrorCode", "") or status),
                category=category,
                language=language,
            )
        )
        return _monitor_action_result(
            next_action="error_stop",
            next_interval_seconds=current_interval,
            cleanup_required=True,
            message=message,
            monitor_phase=phase,
            observed_status=status,
            error_code=str(job.get("ErrorCode", "") or status),
            diagnosis_category=category,
            required_evidence=evidence,
        )

    if status == "Stopped":
        if language == "zh-CN":
            message = "\n".join([
                "### 迁移任务已暂停",
                "",
                "| 项目 | 内容 |",
                "|---|---|",
                f"| 任务 ID | {display_helpers._sanitize_markdown_cell(job_id, '未获取')} |",
                "| 当前状态 | Stopped（任务已暂停） |",
                "| 下一步 | 等待你决定是否继续迁移 |",
            ])
        else:
            message = "\n".join([
                "### Migration Job Paused",
                "",
                "| Item | Details |",
                "|---|---|",
                f"| Job ID | {display_helpers._sanitize_markdown_cell(job_id, 'Not captured')} |",
                "| Current status | Stopped (job paused) |",
                "| Next step | Wait for your decision on whether to continue |",
            ])
        return _monitor_action_result(
            next_action="paused_stop",
            next_interval_seconds=current_interval,
            cleanup_required=True,
            message=message,
            monitor_phase=phase,
            observed_status=status,
        )

    formal_started = (
        workflow_progress.get("formal_migration_started") is True
        or record.get("stage") in {5, 7}
        or (
            record.get("stage") == 6
            and record.get("return_stage") in {5, 7}
        )
    )
    test_run_completed = workflow_progress.get("test_run_completed") is True

    if formal_started:
        if effective_phase == "test_run":
            summary = job_queries._query_monitor_test_run_summary(
                job_id,
                resolved_region,
            )
            if (
                summary.get("available") is True
                and summary.get("registry_synced") is not True
            ):
                return _monitor_action_result(
                    next_action="registry_repair_required",
                    next_interval_seconds=formal_interval,
                    cleanup_required=True,
                    message=monitor_views._render_monitor_stop_message(
                        job_id=job_id,
                        status=status,
                        error_code="TEST_RUN_REGISTRY_SYNC_FAILED",
                        category="registry_sync_failed",
                        language=language,
                    ),
                    monitor_phase=effective_phase,
                    observed_status=status,
                    error_code="TEST_RUN_REGISTRY_SYNC_FAILED",
                    diagnosis_category="registry_sync_failed",
                    required_evidence=[
                        "test-run report Registry result",
                        "exact job Registry record",
                    ],
                )
            return _monitor_action_result(
                next_action="formal_started_reschedule",
                next_interval_seconds=formal_interval,
                cleanup_required=False,
                message=monitor_views._render_monitor_transition_message(
                    job,
                    summary,
                    formal_interval,
                    language,
                ),
                monitor_phase="formal",
                observed_status=status,
            )
        return _monitor_action_result(
            next_action="continue",
            next_interval_seconds=formal_interval,
            cleanup_required=False,
            message=monitor_views._render_monitor_progress_message(job, language),
            monitor_phase="formal",
            observed_status=status,
        )

    if status in {"TestSucceed", "Ready"} or test_run_completed:
        summary = job_queries._query_monitor_test_run_summary(job_id, resolved_region)
        if (
            summary.get("available") is True
            and summary.get("registry_synced") is not True
        ):
            return _monitor_action_result(
                next_action="registry_repair_required",
                next_interval_seconds=current_interval,
                cleanup_required=True,
                message=monitor_views._render_monitor_stop_message(
                    job_id=job_id,
                    status=status,
                    error_code="TEST_RUN_REGISTRY_SYNC_FAILED",
                    category="registry_sync_failed",
                    language=language,
                ),
                monitor_phase=effective_phase,
                observed_status=status,
                error_code="TEST_RUN_REGISTRY_SYNC_FAILED",
                diagnosis_category="registry_sync_failed",
                required_evidence=[
                    "test-run report Registry result",
                    "exact job Registry record",
                ],
            )
        if summary.get("critical") is True:
            return _monitor_action_result(
                next_action="error_stop",
                next_interval_seconds=current_interval,
                cleanup_required=True,
                message=monitor_views._render_monitor_test_run_critical_message(
                    job,
                    summary,
                    language,
                ),
                monitor_phase="test_run",
                observed_status=status,
                error_code="TEST_RUN_CRITICAL",
                diagnosis_category="test_run_failed",
                required_evidence=[
                    "completed test-run report",
                    "critical report items",
                ],
            )
        pass_confirmed = (
            status == "Ready"
            and summary.get("available") is True
            and summary.get("passed") is True
        )
        if pass_confirmed:
            if test_run_mode == "only_test":
                formal_gate = migration_costs._prepare_monitor_formal_cost_confirmation(
                    record,
                    job_id,
                    summary,
                    language,
                )
                if formal_gate.get("status") != "confirmation_required":
                    error_code = str(
                        formal_gate.get("error_code", "")
                        or "FORMAL_COST_GATE_FAILED"
                    )
                    return _monitor_action_result(
                        next_action="formal_cost_gate_failed",
                        next_interval_seconds=120,
                        cleanup_required=True,
                        message=monitor_views._render_formal_cost_gate_failure_message(
                            job_id=job_id,
                            status=status,
                            error_code=error_code,
                            language=language,
                        ),
                        monitor_phase="test_run",
                        observed_status=status,
                        error_code=error_code,
                        diagnosis_category="formal_cost_gate_failed",
                        required_evidence=[
                            "test_run_performance.cost_estimate_inputs",
                            "consumed create_job cost_gate",
                        ],
                    )
                result = _monitor_action_result(
                    next_action="formal_cost_confirmation_required",
                    next_interval_seconds=120,
                    cleanup_required=True,
                    message=str(formal_gate["message"]),
                    monitor_phase="test_run",
                    observed_status=status,
                )
                resolved_start_parameters = formal_gate.get(
                    "resolved_start_parameters"
                )
                if isinstance(resolved_start_parameters, dict):
                    result["resolved_start_parameters"] = dict(
                        resolved_start_parameters
                    )
                next_step = formal_gate.get("next_step")
                if isinstance(next_step, dict):
                    result["post_cleanup_next_step"] = dict(next_step)
                return result
            message = monitor_views._render_monitor_test_passed_message(
                job,
                summary,
                test_run_mode,
                language,
            )
            return _monitor_action_result(
                next_action="continue",
                next_interval_seconds=120,
                cleanup_required=False,
                message=message,
                monitor_phase="test_run",
                observed_status=status,
            )

    return _monitor_action_result(
        next_action="continue",
        next_interval_seconds=current_interval,
        cleanup_required=False,
        message=monitor_views._render_monitor_progress_message(job, language),
        monitor_phase=effective_phase,
        observed_status=status,
    )


def _trusted_monitor_replay_enabled() -> bool:
    """Enable local replay only for a host-verified Claw scheduler runtime."""
    from launcher_contract import (
        LauncherContractError,
        verify_scheduler_runtime_identity,
    )

    try:
        verify_scheduler_runtime_identity("")
        return True
    except LauncherContractError:
        return False


def _monitor_tick_execution_key(
    contract_version: int,
    job_id: str,
    monitor_phase: str,
    locked_language: str,
    region_id: Optional[str],
    user_interval_seconds: Optional[int],
) -> str:
    payload = {
        "contract_version": contract_version,
        "job_id": job_id,
        "monitor_phase": monitor_phase,
        "locked_language": locked_language,
        "region_id": region_id or "",
        "user_interval_seconds": user_interval_seconds,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def monitor_tick(
    contract_version: int,
    job_id: str,
    monitor_phase: str,
    locked_language: str,
    region_id: Optional[str] = None,
    user_interval_seconds: Optional[int] = None,
    delivery_instance: Optional[str] = None,
) -> dict:
    """Run one monitor decision with bounded replay on verified schedulers."""
    args = (
        contract_version,
        job_id,
        monitor_phase,
        locked_language,
        region_id,
        user_interval_seconds,
    )
    if delivery_instance is not None:
        from launcher_contract import verify_scheduler_runtime_identity
        if not isinstance(delivery_instance, str) or not re.fullmatch(r"[0-9a-f]{32}", delivery_instance):
            raise ValueError("Invalid monitor delivery_instance.")
        if verify_scheduler_runtime_identity("") != "openclaw":
            raise ValueError("delivery_instance requires a native OpenClaw monitor plan.")
    if not _trusted_monitor_replay_enabled():
        return _monitor_tick_once(*args)

    # Reject invalid invocations before creating replay state.
    if contract_version != migration_constants._MONITOR_CONTRACT_VERSION or isinstance(
        contract_version, bool
    ):
        return _monitor_tick_once(*args)
    language = migration_common._validate_monitor_language(locked_language)
    phase = migration_common._validate_monitor_phase(monitor_phase)
    requested_interval = migration_common._validate_monitor_interval(user_interval_seconds)
    execution_key = _monitor_tick_execution_key(
        contract_version,
        job_id,
        phase,
        language,
        region_id,
        requested_interval,
    )

    if delivery_instance:
        execution_key = hashlib.sha256(f"{execution_key}:{delivery_instance}".encode()).hexdigest()

    with registry_store.registry_monitor_tick(execution_key) as claim:
        if claim.status == "replay":
            replay = dict(claim.result)
            if replay.get("delivery_step") == "announce":
                # OpenClaw 2026.9.1 bounds its run summary at 2000 UTF-16 units.
                body = replay["message"].strip().encode("utf-16-le")
                summary = body[:4000].decode("utf-16-le", errors="ignore")
                if len(body) > 4000:
                    summary += "…"
                replay.update(
                    delivery_step="verify", cleanup_required=True, receipt_summary=summary,
                    next_allowed_operations=["read_current_runs", "remove_current_monitor_if_delivered"],
                    post_result_allowed_tool_names=["cron"],
                )
            replay["equivalent_tick_replayed"] = True
            return replay
        if claim.status == "busy":
            # Only the lock owner can decide the cadence, including a phase transition.
            message = (
                "An equivalent monitoring tick is already running. No duplicate SMC query was sent."
                if language == "en-US"
                else "相同监控轮次正在执行，未重复查询 SMC。"
            )
            return _monitor_action_result(
                next_action="continue",
                next_interval_seconds=None,
                cleanup_required=False,
                message=message,
                monitor_phase=phase,
                observed_status="EquivalentTickInProgress",
            )
        result = _monitor_tick_once(
            contract_version, job_id, phase, language, region_id, requested_interval,
        )
        if delivery_instance and result.get("cleanup_required"):
            result.update(delivery_step="announce", cleanup_required=False,
                          next_allowed_operations=[], post_result_allowed_tool_names=[])
        elif delivery_instance:
            result["next_allowed_operations"] = ["pace_next_check_if_different_from_schedule"]
        try:
            claim.complete(result)
        except (OSError, ValueError) as exc:
            if result.get("delivery_step") == "announce":
                # Deliver the body now. Only a persisted announcement can authorize verification.
                result["delivery_retry_required"] = True
            runtime_logging.log.warning("[monitor_tick] Could not cache the monitor result: %s", exc)
        return result


def query_workflow_progress(
    job_id: str,
    locked_language: str,
    region_id: Optional[str] = None,
) -> dict:
    """Run one interactive progress decision without a persistent scheduler."""
    language = migration_common._validate_monitor_language(locked_language)
    phase = "test_run"
    completed_record = False
    unregistered_job = False
    region_required = False
    try:
        resolved_region = registry_bridge._resolve_job_region(job_id, region_id)
        record = monitor_planning._load_monitor_registry_record(job_id, resolved_region)
        completed_record = (
            record.get("stage") == 7
            and "resume_stage" in record
            and record["resume_stage"] is None
        )
        stage = record.get("stage")
        return_stage = record.get("return_stage")
        if stage in {5, 7} or (stage == 6 and return_stage in {5, 7}):
            phase = "formal"
    except registry_bridge.JobRegionRequiredError:
        region_required = True
        resolved_region = None
    except monitor_planning.MonitorRegistryRecordNotFound:
        # A one-shot cloud read does not adopt a workflow or require local history.
        unregistered_job = True
    except Exception:
        # monitor_tick owns the localized, code-rendered identity/region failure.
        resolved_region = region_id

    if completed_record or unregistered_job or region_required:
        try:
            if region_required:
                raise registry_bridge.JobRegionRequiredError()
            job = job_queries.query_job(
                job_id, resolved_region, detail_level="monitor", sync_registry=False
            )
            outcome = {
                "ok": True,
                "status": "success",
                "next_action": "cloud_job_queried" if unregistered_job else "completed_job_queried",
                "observed_status": job.get("Status", "Unknown"),
                "image_id": job.get("ImageId", ""),
                "region_id": job.get("RegionId", "") or resolved_region,
                "message": monitor_views._render_completed_job_query_message(job, language),
            }
        except registry_bridge.JobRegionRequiredError:
            outcome = {
                "ok": False,
                "status": "input_required",
                "error_code": "JOB_REGION_REQUIRED",
                "next_action": "provide_job_region",
                "requires_new_user_message": True,
                "required_inputs": ["region_id"],
                "message": (
                    "Please provide this migration job's target region. It cannot be uniquely "
                    "resolved from local records. No cloud query or record change was performed."
                    if language == "en-US" else
                    "请提供该迁移任务的目标地域（例如上海地域）。本机记录无法唯一确定目标地域，"
                    "尚未查询云端，也未修改迁移记录。"
                ),
            }
        except Exception:
            outcome = {
                "ok": False,
                "status": "error",
                "error_code": "SMC_QUERY_FAILED",
                "next_action": "error_stop",
                "observed_status": "QueryFailed",
                "message": monitor_views._render_manual_progress_issue_message(
                    job_id=job_id, status="QueryFailed", error_code="SMC_QUERY_FAILED",
                    category="smc_api_query_failed", formal_cost_gate_failed=False,
                    language=language,
                ),
            }
        return {
            **outcome,
            "contract_version": migration_constants._MONITOR_CONTRACT_VERSION,
            "job_id": job_id,
            "monitor_phase": "formal" if completed_record else "",
            "interaction_mode": "manual_query",
            "cleanup_required": False,
            "next_allowed_operations": [],
            "post_result_allowed_tool_names": [],
            "additional_launcher_operations_allowed": False,
            "launcher_operation_budget_remaining": 0,
            "assistant_turn_terminal": True,
            "message_contract": migration_common._terminal_message_contract(
                "query_workflow_progress.message"
            ),
        }

    result = monitor_tick(
        migration_constants._MONITOR_CONTRACT_VERSION,
        job_id,
        phase,
        language,
        region_id=resolved_region,
    )
    interactive = dict(result)
    interactive.update({
        "interaction_mode": "manual_query",
        "cleanup_required": False,
        "next_allowed_operations": [],
        "post_result_allowed_tool_names": [],
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
        "assistant_turn_terminal": True,
        "message_contract": migration_common._terminal_message_contract(
            "query_workflow_progress.message"
        ),
    })
    interactive.pop("post_cleanup_next_operation", None)
    interactive.pop("next_interval_seconds", None)
    if interactive.get("requires_new_user_message") is True:
        interactive["next_operation"] = "wait_for_new_user_confirmation"

    next_action = str(interactive.get("next_action", "") or "")
    status = str(interactive.get("observed_status", "") or "Unknown")
    if next_action == "formal_started_reschedule":
        interactive["next_action"] = "continue"
        interactive["message"] = monitor_views._render_manual_progress_transition_message(
            job_id=job_id,
            status=status,
            language=language,
        )
    elif next_action in {
        "formal_cost_gate_failed",
        "error_stop",
        "registry_repair_required",
    }:
        formal_cost_failure = next_action == "formal_cost_gate_failed"
        interactive["message"] = monitor_views._render_manual_progress_issue_message(
            job_id=job_id,
            status=status,
            error_code=str(
                interactive.get("error_code", "")
                or next_action.upper()
            ),
            category=str(
                interactive.get("diagnosis_category", "")
                or (
                    "formal_cost_gate_failed"
                    if formal_cost_failure
                    else "progress_query_failed"
                )
            ),
            formal_cost_gate_failed=formal_cost_failure,
            language=language,
        )
    return interactive
