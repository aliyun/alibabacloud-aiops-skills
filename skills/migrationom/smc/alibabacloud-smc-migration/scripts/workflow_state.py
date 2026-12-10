"""Migration Registry schema, validation and workflow transition rules."""

from __future__ import annotations

import json
import re
import hashlib
from typing import Any, Dict, List


VALID_STATUSES = {"pending", "importing", "ready", "testing", "migrating", "finished", "error"}


STAGE_DEFINITIONS = {
    1: "intent",
    2: "feasibility",
    3: "test_run",
    4: "migration",
    5: "monitoring",
    6: "diagnosis",
    7: "report",
}


STAGE_WORKFLOW_REFERENCES = {
    1: "references/workflows/stage-1-intent.md",
    2: "references/workflows/stage-2-feasibility.md",
    3: "references/workflows/stage-3-test-run.md",
    4: "references/workflows/stage-4-migration.md",
    5: "references/workflows/stage-5-monitoring.md",
    6: "references/workflows/stage-6-diagnosis.md",
    7: "references/workflows/stage-7-report.md",
}


VALID_STAGE_STATES = {"in_progress", "blocked", "completed"}


VALID_CHECKPOINT_ACTIONS = {"enter", "complete", "block", "skip", "reopen"}


VALID_CHECKPOINT_REASONS = {
    "intent_confirmed",
    "feasibility_completed",
    "test_run_passed",
    "formal_migration_started",
    "monitoring_started",
    "job_error",
    "user_paused",
    "repair_succeeded",
    "job_finished",
    "report_delivery_pending",
    "report_delivered",
    "report_missing",
    "registry_repair",
}


VALID_WORKFLOW_EVENTS = {
    "source_ready",
    "test_running",
    "test_passed",
    "formal_started",
    "job_error",
    "job_finished",
}


MAX_STAGE_HISTORY = 100


VALID_CONNECTION_METHODS = {"local", "ssh", "manual"}


VALID_AUTH_TYPES = {"default", "password", "key"}


VALID_CREDENTIAL_INTENTS = {"reuse", "replace"}


VALID_SOURCE_IDENTITY_ORIGINS = {
    "local_client",
    "manual_user_report",
    "remote_client",
    "token_wait",
    "smc_job",
    "registry_repair",
}


VALID_COST_GATE_STATUSES = {
    "none",
    "estimated",
    "confirmed",
    "consumed",
    "invalidated",
}


VALID_COST_GATE_PURPOSES = {"create_job", "start_job"}


VALID_MUTATION_RECEIPT_STATUSES = {
    "prepared",
    "submitted",
    "observed",
    "reconciled",
}


MAX_MUTATION_RECEIPTS = 20


WORKFLOW_CHECKPOINT_FIELDS = {
    "stage",
    "stage_key",
    "stage_state",
    "completed_stages",
    "skipped_stages",
    "resume_stage",
    "return_stage",
    "stage_updated_at",
    "stage_reason",
    "stage_history",
}


DEFAULT_RECORD = {
    "id": "",
    "source_id": "",
    "source_name": "",
    "os_type": "",
    "os_name": "",
    "platform": "",
    "connection": {"method": "local"},
    "entry_context": {},
    "source_identity": {},
    "source_analysis": {},
    "test_run_performance": {},
    "cost_gate": {},
    "mutation_receipts": {},
    "job_id": "",
    "region_id": "",
    "test_run_mode": "",
    "stage": 1,
    "stage_key": "intent",
    "stage_state": "in_progress",
    "completed_stages": [],
    "skipped_stages": [],
    "resume_stage": 1,
    "return_stage": 0,
    "stage_updated_at": "",
    "stage_reason": "",
    "stage_history": [],
    "status": "pending",
    "error_code": "",
    "image_id": "",
    "image_name": "",
    "start_time": "",
    "end_time": "",
    "created_at": "",
    "updated_at": "",
    "notes": "",
}


def _valid_stage_number(value: Any, *, allow_zero: bool = False) -> bool:
    if not isinstance(value, int) or isinstance(value, bool):
        return False
    return value == 0 if allow_zero and value == 0 else value in STAGE_DEFINITIONS


def _normalize_stage_list(value: Any) -> List[int]:
    if not isinstance(value, list):
        return []
    return sorted(
        {
            stage
            for stage in value
            if _valid_stage_number(stage)
        }
    )


def _normalize_workflow_record(record: Dict[str, Any]) -> Dict[str, Any]:
    """Add the v2 checkpoint view without guessing beyond a legacy stage."""
    stage = record.get("stage", 1)
    if not _valid_stage_number(stage):
        stage = 1
    record["stage"] = stage
    record["stage_key"] = STAGE_DEFINITIONS[stage]

    stage_state = record.get("stage_state")
    if stage_state not in VALID_STAGE_STATES:
        stage_state = (
            "completed"
            if stage == 7 and record.get("status") == "finished"
            else "blocked"
            if stage == 6 and record.get("status") == "error"
            else "in_progress"
        )
    record["stage_state"] = stage_state
    record["completed_stages"] = _normalize_stage_list(
        record.get("completed_stages")
    )
    record["skipped_stages"] = _normalize_stage_list(record.get("skipped_stages"))

    resume_stage = record.get("resume_stage")
    if stage == 7 and stage_state == "completed":
        resume_stage = None
    elif not _valid_stage_number(resume_stage):
        resume_stage = stage
    record["resume_stage"] = resume_stage

    return_stage = record.get("return_stage", 0)
    if not _valid_stage_number(return_stage, allow_zero=True) or return_stage > 5:
        return_stage = 0
    record["return_stage"] = return_stage
    record.setdefault("stage_updated_at", record.get("updated_at", ""))
    record.setdefault("stage_reason", "")
    history = record.get("stage_history")
    record["stage_history"] = (
        history[-MAX_STAGE_HISTORY:] if isinstance(history, list) else []
    )
    if not isinstance(record.get("source_identity"), dict):
        record["source_identity"] = {}
    if not isinstance(record.get("entry_context"), dict):
        record["entry_context"] = {}
    if not isinstance(record.get("cost_gate"), dict):
        record["cost_gate"] = {}
    if not isinstance(record.get("mutation_receipts"), dict):
        record["mutation_receipts"] = {}
    return record


def _canonical_cost_fingerprint(
    purpose: str,
    subject_id: str,
    parameters: Dict[str, Any],
) -> str:
    """Return a stable digest binding one confirmation to one cost estimate."""
    payload = {
        "purpose": purpose,
        "subject_id": subject_id,
        "parameters": parameters,
    }
    canonical = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _canonical_mutation_fingerprint(parameters: Dict[str, Any]) -> str:
    canonical = json.dumps(
        parameters,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _mutation_receipt_key(
    operation: str,
    subject_id: str,
    attempt_key: str,
) -> str:
    raw = f"{operation}:{subject_id}:{attempt_key or 'default'}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _bound_mutation_receipts(
    receipts: Dict[str, Dict[str, Any]],
    keep_key: str,
) -> Dict[str, Dict[str, Any]]:
    """Prune only reconciled evidence; never discard an in-flight mutation."""
    bounded = dict(receipts)
    if len(bounded) <= MAX_MUTATION_RECEIPTS:
        return bounded
    reconciled = sorted(
        (
            (key, receipt)
            for key, receipt in bounded.items()
            if key != keep_key and receipt.get("status") == "reconciled"
        ),
        key=lambda item: str(item[1].get("prepared_at", "")),
    )
    for key, _receipt in reconciled:
        if len(bounded) <= MAX_MUTATION_RECEIPTS:
            break
        bounded.pop(key, None)
    if len(bounded) > MAX_MUTATION_RECEIPTS:
        raise ValueError(
            "MUTATION_RECEIPT_CAPACITY_EXCEEDED: 未对账的云端操作已达到保留上限。"
        )
    return bounded


def _invalidated_cost_gate(
    current: Dict[str, Any],
    reason: str,
    *,
    timestamp: str,
) -> Dict[str, Any]:
    gate = current.get("cost_gate")
    if not isinstance(gate, dict) or gate.get("status") not in {
        "estimated",
        "confirmed",
    }:
        return {}
    return {
        **gate,
        "status": "invalidated",
        "invalidated_at": timestamp,
        "invalidated_reason": reason,
        "confirmed_at": "",
    }


def _cost_gate_invalidated_by_update(
    current: Dict[str, Any],
    fields: Dict[str, Any],
    *,
    timestamp: str,
) -> Dict[str, Any]:
    """Invalidate a pending confirmation when cost/identity inputs change."""
    watched = {
        "source_id",
        "source_analysis",
        "test_run_performance",
        "region_id",
        "test_run_mode",
    }
    changed = sorted(
        key
        for key in watched
        if key in fields and fields[key] != current.get(key)
    )
    if not changed:
        return {}
    return _invalidated_cost_gate(
        current,
        "registry_fields_changed:" + ",".join(changed),
        timestamp=timestamp,
    )


def _validate_source_identity_update(
    current: Dict[str, Any],
    incoming_source_id: str,
    *,
    allow_source_rebind: bool,
    source_rebind_reason: str,
) -> None:
    existing_source_id = str(current.get("source_id", "") or "")
    if not existing_source_id or not incoming_source_id:
        return
    if existing_source_id == incoming_source_id:
        return
    if allow_source_rebind and source_rebind_reason == "registry_repair":
        return
    raise ValueError(
        "SOURCE_IDENTITY_CONFLICT: Migration Registry 已绑定其他 SourceId；"
        "已保留原值。确认迁移对象身份后，必须通过 registry_sync 显式传入 "
        "allow_source_rebind=true 和 source_rebind_reason=registry_repair 修复。"
    )


def _reject_direct_workflow_update(
    command: str,
    fields: Dict[str, Any],
) -> None:
    direct = sorted(WORKFLOW_CHECKPOINT_FIELDS & set(fields))
    if direct:
        raise ValueError(
            f"WORKFLOW_CHECKPOINT_REQUIRED: {command} 禁止直接更新工作流字段 "
            f"{', '.join(direct)}；请使用 registry_checkpoint，或由 SMC 命令提供"
            "受控 workflow_event。"
        )


def _append_stage_history(
    history: Any,
    *,
    stage: int,
    action: str,
    reason: str,
    timestamp: str,
    source: str,
) -> List[Dict[str, Any]]:
    normalized = list(history) if isinstance(history, list) else []
    event = {
        "stage": stage,
        "stage_key": STAGE_DEFINITIONS[stage],
        "action": action,
        "reason": reason[:200],
        "timestamp": timestamp,
        "source": source,
    }
    if normalized:
        last = normalized[-1]
        if all(
            last.get(key) == event[key]
            for key in ("stage", "stage_key", "action", "reason", "source")
        ):
            return normalized[-MAX_STAGE_HISTORY:]
    normalized.append(event)
    return normalized[-MAX_STAGE_HISTORY:]


def _checkpoint_fields(
    record: Dict[str, Any],
    *,
    stage: int,
    action: str,
    next_stage: int = 0,
    reason: str = "",
    source: str = "agent",
    timestamp: str,
) -> Dict[str, Any]:
    """Validate and materialize one resumable workflow transition."""
    current = _normalize_workflow_record(dict(record))
    current_stage = current["stage"]
    completed = set(current["completed_stages"])
    skipped = set(current["skipped_stages"])
    now = timestamp

    if not _valid_stage_number(stage):
        raise ValueError(f"stage 必须为 1-7 的整数,收到: {stage}")
    if not isinstance(action, str) or action not in VALID_CHECKPOINT_ACTIONS:
        raise ValueError(
            "action 必须是 enter、complete、block、skip 或 reopen。"
        )
    if next_stage and not _valid_stage_number(next_stage):
        raise ValueError("next_stage 必须为 1-7 的整数。")
    if not isinstance(reason, str):
        raise ValueError("reason 必须是字符串原因码。")
    if reason and reason not in VALID_CHECKPOINT_REASONS:
        raise ValueError(
            "reason 必须是受控原因码: "
            + ", ".join(sorted(VALID_CHECKPOINT_REASONS))
        )

    if action == "reopen":
        if (
            stage == 7
            and current_stage == 7
            and current["stage_state"] == "blocked"
            and current.get("resume_stage") == 7
            and current.get("stage_reason") == "report_missing"
            and reason == "report_missing"
            and 7 not in completed
            and not next_stage
        ):
            return {}
        if next_stage:
            raise ValueError("action=reopen 时禁止传 next_stage。")
        legacy_terminal = (
            current["stage_state"] == "completed"
            and current.get("resume_stage") is None
            and 7 in completed
        )
        inconsistent_legacy_repair = (
            current.get("resume_stage") == 7
            and 7 in completed
        )
        if (
            stage != 7
            or current_stage != 7
            or reason != "report_missing"
            or not (legacy_terminal or inconsistent_legacy_repair)
        ):
            raise ValueError(
                "reopen 仅允许在用户明确反馈报告缺失时，以 "
                "stage=7、reason=report_missing 重开已完成的 Stage 7。"
            )
        completed.discard(7)
        return {
            "stage": 7,
            "stage_key": STAGE_DEFINITIONS[7],
            "stage_state": "blocked",
            "completed_stages": sorted(completed),
            "skipped_stages": sorted(skipped),
            "resume_stage": 7,
            "return_stage": 0,
            "stage_updated_at": now,
            "stage_reason": reason,
            "stage_history": _append_stage_history(
                current["stage_history"],
                stage=7,
                action="reopen",
                reason=reason,
                timestamp=now,
                source=source,
            ),
        }

    if action in {"enter", "block"}:
        if next_stage:
            raise ValueError(f"action={action} 时禁止传 next_stage。")
        if stage == 7 and 7 in completed:
            raise ValueError(
                "REPORT_REOPEN_REQUIRED: Stage 7 仍带有完成标记；用户反馈报告缺失时"
                "必须先以 action=reopen、reason=report_missing 撤销旧完成标记。"
            )
        if stage != current_stage and not (
            stage == 6 and current_stage in {3, 4, 5}
        ):
            raise ValueError(
                f"不能从 Stage {current_stage} 直接进入 Stage {stage}。"
            )
        return_stage = (
            current_stage
            if stage == 6 and current_stage in {3, 4, 5}
            else current.get("return_stage", 0)
        )
        state = "blocked" if action == "block" else "in_progress"
        if (
            current_stage == stage
            and current["stage_state"] == state
            and current.get("stage_reason", "") == reason
        ):
            return {}
        return {
            "stage": stage,
            "stage_key": STAGE_DEFINITIONS[stage],
            "stage_state": state,
            "resume_stage": stage,
            "return_stage": return_stage,
            "stage_updated_at": now,
            "stage_reason": reason,
            "stage_history": _append_stage_history(
                current["stage_history"],
                stage=stage,
                action=action,
                reason=reason,
                timestamp=now,
                source=source,
            ),
        }

    if action == "skip":
        if stage == 4 and stage in skipped and current_stage == 5 and next_stage == 5:
            return {}
        if stage != 4 or current_stage not in {3, 4} or next_stage != 5:
            raise ValueError("只允许在 auto_running 流程中跳过 Stage 4 并进入 Stage 5。")
        if current.get("test_run_mode") != "auto_running":
            raise ValueError("仅 test_run_mode=auto_running 可以跳过 Stage 4。")
        if current_stage == 3 and 3 not in completed:
            raise ValueError("跳过 Stage 4 前必须先完成 Stage 3。")
        skipped.add(4)
        history = _append_stage_history(
            current["stage_history"],
            stage=4,
            action="skip",
            reason=reason,
            timestamp=now,
            source=source,
        )
        history = _append_stage_history(
            history,
            stage=5,
            action="enter",
            reason=reason,
            timestamp=now,
            source=source,
        )
        return {
            "stage": 5,
            "stage_key": STAGE_DEFINITIONS[5],
            "stage_state": "in_progress",
            "completed_stages": sorted(completed),
            "skipped_stages": sorted(skipped),
            "resume_stage": 5,
            "return_stage": 0,
            "stage_updated_at": now,
            "stage_reason": reason,
            "stage_history": history,
        }

    # action == "complete"
    if (
        stage == 7
        and current_stage == 7
        and current["stage_state"] == "completed"
        and current.get("resume_stage") is None
        and 7 in completed
        and reason == "report_delivered"
        and not next_stage
    ):
        return {}
    if stage in completed and current_stage == next_stage:
        return {}
    if (
        stage == 6
        and stage in completed
        and current_stage in {3, 4, 5}
        and not next_stage
        and not current.get("return_stage")
    ):
        return {}
    if stage != current_stage:
        raise ValueError(
            f"只能完成当前 Stage {current_stage}，收到 Stage {stage}。"
        )
    if stage == 7:
        if next_stage:
            raise ValueError("Stage 7 完成后禁止传 next_stage。")
        if reason != "report_delivered":
            raise ValueError(
                "REPORT_DELIVERY_CONFIRMATION_REQUIRED: Stage 7 只能在用户明确确认"
                "已看到完整报告后，以 reason=report_delivered 完成。"
            )
        if (
            current["stage_state"] != "blocked"
            or current.get("stage_reason") != "report_delivery_pending"
        ):
            raise ValueError(
                "REPORT_DELIVERY_NOT_PENDING: 完成 Stage 7 前必须先以 "
                "action=block、reason=report_delivery_pending 保存可恢复检查点，"
                "然后输出固定报告并等待用户确认。"
            )
    elif stage == 6:
        expected_return = current.get("return_stage", 0)
        if not next_stage:
            next_stage = expected_return
        if not next_stage or next_stage not in {3, 4, 5}:
            raise ValueError("完成 Stage 6 时必须返回先前被诊断中断的 Stage 3、4 或 5。")
        if expected_return and next_stage != expected_return:
            raise ValueError(
                f"Stage 6 必须返回被中断的 Stage {expected_return}。"
            )
    else:
        allowed_next = {
            1: {2},
            2: {3},
            3: {4, 5},
            4: {5},
            5: {7},
        }[stage]
        if next_stage not in allowed_next:
            raise ValueError(
                f"Stage {stage} 的 next_stage 必须是 "
                f"{', '.join(str(item) for item in sorted(allowed_next))}。"
            )
        if (
            stage == 3
            and next_stage == 5
            and current.get("test_run_mode") != "auto_running"
        ):
            raise ValueError("Stage 3 只能在 auto_running 模式下直接进入 Stage 5。")

    completed.add(stage)
    history = _append_stage_history(
        current["stage_history"],
        stage=stage,
        action="complete",
        reason=reason,
        timestamp=now,
        source=source,
    )
    if stage == 3 and next_stage == 5:
        skipped.add(4)
        history = _append_stage_history(
            history,
            stage=4,
            action="skip",
            reason="auto_running",
            timestamp=now,
            source=source,
        )
    if stage == 7:
        return {
            "stage": 7,
            "stage_key": STAGE_DEFINITIONS[7],
            "stage_state": "completed",
            "completed_stages": sorted(completed),
            "skipped_stages": sorted(skipped),
            "resume_stage": None,
            "return_stage": 0,
            "stage_updated_at": now,
            "stage_reason": reason,
            "stage_history": history,
        }

    history = _append_stage_history(
        history,
        stage=next_stage,
        action="enter",
        reason=reason,
        timestamp=now,
        source=source,
    )
    return {
        "stage": next_stage,
        "stage_key": STAGE_DEFINITIONS[next_stage],
        "stage_state": "in_progress",
        "completed_stages": sorted(completed),
        "skipped_stages": sorted(skipped),
        "resume_stage": next_stage,
        "return_stage": 0 if stage == 6 else current.get("return_stage", 0),
        "stage_updated_at": now,
        "stage_reason": reason,
        "stage_history": history,
    }


def _workflow_event_fields(
    record: Dict[str, Any],
    event: str,
    incoming: Dict[str, Any],
    *,
    timestamp: str,
) -> Dict[str, Any]:
    """Translate authoritative SMC lifecycle evidence into a checkpoint."""
    if event not in VALID_WORKFLOW_EVENTS:
        raise ValueError(
            f"无效的 workflow_event: {event}。"
        )
    current = _normalize_workflow_record(dict(record))
    completed = set(current["completed_stages"])
    skipped = set(current["skipped_stages"])
    history = current["stage_history"]
    now = timestamp
    test_run_mode = str(
        incoming.get("test_run_mode") or current.get("test_run_mode") or ""
    )

    def add(stage_number: int, action: str, reason: str) -> None:
        nonlocal history
        target_set = skipped if action == "skip" else completed
        if action in {"complete", "skip"} and stage_number in target_set:
            return
        if action == "complete":
            completed.add(stage_number)
        elif action == "skip":
            skipped.add(stage_number)
        history = _append_stage_history(
            history,
            stage=stage_number,
            action=action,
            reason=reason,
            timestamp=now,
            source="smc",
        )

    # Cloud evidence can arrive out of order. In particular, querying an old
    # test-run report after formal migration has started or finished must not
    # move the durable workflow checkpoint backwards. Stage 6 is recoverable,
    # but only an event at or after the interrupted stage may leave it.
    event_stage = {
        "source_ready": 1,
        "test_running": 3,
        "test_passed": 4,
        "formal_started": 5,
        "job_finished": 7,
    }.get(event)
    current_stage = current["stage"]
    if event_stage is not None:
        if current_stage == 7 and event_stage < 7:
            return {}
        if current_stage != 6 and current_stage > event_stage:
            return {}
        if current_stage == event_stage and event != "job_finished":
            return {}
        if (
            current_stage == 6
            and current.get("return_stage", 0)
            and event_stage < current["return_stage"]
        ):
            return {}

    if event == "source_ready":
        stage, stage_state, resume_stage, return_stage = 1, "in_progress", 1, 0
    elif event == "test_running":
        if current["stage"] == 6:
            add(6, "complete", "job left error state")
        add(1, "complete", "migration job exists")
        add(2, "complete", "migration job exists")
        stage, stage_state, resume_stage, return_stage = 3, "in_progress", 3, 0
    elif event == "test_passed":
        if current["stage"] == 6:
            add(6, "complete", "job left error state")
        add(1, "complete", "migration job exists")
        add(2, "complete", "migration job exists")
        add(3, "complete", "test run passed")
        if test_run_mode == "auto_running":
            # Formal start has not yet been observed. Stay at the test-run
            # boundary so a resumed session queries live state instead of
            # incorrectly asking for an only_test start confirmation.
            stage, stage_state, resume_stage, return_stage = 3, "blocked", 3, 0
        else:
            stage, stage_state, resume_stage, return_stage = 4, "blocked", 4, 0
    elif event == "formal_started":
        if current["stage"] == 6:
            add(6, "complete", "job left error state")
        add(1, "complete", "migration job exists")
        add(2, "complete", "migration job exists")
        add(3, "complete", "test run passed")
        if test_run_mode == "auto_running":
            add(4, "skip", "auto_running")
        else:
            add(4, "complete", "formal migration started")
        stage, stage_state, resume_stage, return_stage = 5, "in_progress", 5, 0
    elif event == "job_error":
        interrupted = (
            current["stage"]
            if current["stage"] in {3, 4, 5}
            else current.get("return_stage", 0)
        )
        stage, stage_state, resume_stage, return_stage = 6, "in_progress", 6, interrupted
    else:
        if current["stage"] == 7:
            return {}
        if current["stage"] == 6:
            add(6, "complete", "job left error state")
        add(1, "complete", "migration job finished")
        add(2, "complete", "migration job finished")
        add(3, "complete", "migration job finished")
        if test_run_mode == "auto_running":
            add(4, "skip", "auto_running")
        else:
            add(4, "complete", "migration job finished")
        add(5, "complete", "migration job finished")
        stage, stage_state, resume_stage, return_stage = 7, "in_progress", 7, 0

    if (
        current["stage"] != stage
        or current["stage_state"] != stage_state
        or current.get("resume_stage") != resume_stage
    ):
        history = _append_stage_history(
            history,
            stage=stage,
            action="block" if stage_state == "blocked" else "enter",
            reason=event,
            timestamp=now,
            source="smc",
        )
    return {
        "stage": stage,
        "stage_key": STAGE_DEFINITIONS[stage],
        "stage_state": stage_state,
        "completed_stages": sorted(completed),
        "skipped_stages": sorted(skipped),
        "resume_stage": resume_stage,
        "return_stage": return_stage,
        "stage_updated_at": now,
        "stage_reason": event,
        "stage_history": history,
    }


def _validate_update_fields(kwargs: Dict[str, Any]) -> None:
    if "status" in kwargs and kwargs["status"] not in VALID_STATUSES:
        raise ValueError(f"无效的 status: {kwargs['status']}。有效值: {', '.join(sorted(VALID_STATUSES))}")
    if "stage" in kwargs:
        stage = kwargs["stage"]
        if not _valid_stage_number(stage):
            raise ValueError(f"stage 必须为 1-7 的整数,收到: {stage}")
    if "stage_state" in kwargs and kwargs["stage_state"] not in VALID_STAGE_STATES:
        raise ValueError("stage_state 必须是 in_progress、blocked 或 completed。")
    for field in ("completed_stages", "skipped_stages"):
        if field in kwargs:
            value = kwargs[field]
            if not isinstance(value, list) or any(
                not _valid_stage_number(item) for item in value
            ):
                raise ValueError(f"{field} 必须是只包含 1-7 整数的数组。")
    if "resume_stage" in kwargs:
        value = kwargs["resume_stage"]
        if value is not None and not _valid_stage_number(value):
            raise ValueError("resume_stage 必须为 null 或 1-7 的整数。")
    if "return_stage" in kwargs:
        value = kwargs["return_stage"]
        if not _valid_stage_number(value, allow_zero=True) or value > 5:
            raise ValueError("return_stage 必须为 0 或 1-5 的整数。")
    if _contains_sensitive_key(kwargs):
        raise ValueError(
            "Migration Registry 禁止保存 password/ciphertext/master_key；"
            "SSH 密码必须通过 connection_save 写入独立加密仓库。"
        )
    connection = kwargs.get("connection")
    if connection is not None:
        if not isinstance(connection, dict):
            raise ValueError("connection 必须是对象。")
        method = connection.get("method", "")
        if method and method not in VALID_CONNECTION_METHODS:
            raise ValueError(
                f"无效的 connection.method: {method}。"
                f"有效值: {', '.join(sorted(VALID_CONNECTION_METHODS))}"
            )
    entry_context = kwargs.get("entry_context")
    if entry_context is not None:
        if not isinstance(entry_context, dict):
            raise ValueError("entry_context 必须是对象。")
        allowed_entry_fields = {
            "source_access",
            "target_region_id",
            "machine_fingerprint",
            "source_fingerprint",
            "manual_context_id",
        }
        unknown_entry_fields = sorted(set(entry_context) - allowed_entry_fields)
        if unknown_entry_fields:
            raise ValueError(
                "entry_context 含不支持字段: "
                + ", ".join(unknown_entry_fields)
            )
        if entry_context.get("source_access") not in VALID_CONNECTION_METHODS:
            raise ValueError("entry_context.source_access 无效。")
        target_region_id = entry_context.get("target_region_id")
        if not isinstance(target_region_id, str) or not target_region_id:
            raise ValueError("entry_context.target_region_id 不能为空。")
        source_access = entry_context.get("source_access")
        if source_access == "manual":
            manual_context_id = entry_context.get("manual_context_id")
            if not isinstance(manual_context_id, str) or not re.fullmatch(
                r"manual-[0-9a-f]{32}", manual_context_id
            ):
                raise ValueError(
                    "entry_context.manual_context_id 必须是代码生成的手动导入上下文 ID。"
                )
        else:
            fingerprint_field = (
                "source_fingerprint"
                if source_access == "ssh"
                else "machine_fingerprint"
            )
            fingerprint = entry_context.get(fingerprint_field)
            if not isinstance(fingerprint, str) or not re.fullmatch(
                r"[0-9a-f]{64}", fingerprint
            ):
                raise ValueError(
                    f"entry_context.{fingerprint_field} 必须是 SHA-256 十六进制摘要。"
                )
    source_identity = kwargs.get("source_identity")
    if source_identity is not None:
        if not isinstance(source_identity, dict):
            raise ValueError("source_identity 必须是对象。")
        origin = source_identity.get("origin", "")
        if origin not in VALID_SOURCE_IDENTITY_ORIGINS:
            raise ValueError(
                "source_identity.origin 必须是: "
                + ", ".join(sorted(VALID_SOURCE_IDENTITY_ORIGINS))
            )
        identity_source_id = source_identity.get("source_id", "")
        if not isinstance(identity_source_id, str) or not identity_source_id:
            raise ValueError("source_identity.source_id 不能为空。")
        method = source_identity.get("connection_method", "")
        if method and method not in VALID_CONNECTION_METHODS:
            raise ValueError("source_identity.connection_method 无效。")
        bound_at = source_identity.get("bound_at", "")
        if not isinstance(bound_at, str) or not bound_at:
            raise ValueError("source_identity.bound_at 不能为空。")
    source_analysis = kwargs.get("source_analysis")
    if source_analysis is not None:
        if not isinstance(source_analysis, dict):
            raise ValueError("source_analysis 必须是对象。")
        system_used = source_analysis.get("actual_system_used_gb")
        if (
            not isinstance(system_used, (int, float))
            or isinstance(system_used, bool)
            or system_used < 0
        ):
            raise ValueError("source_analysis.actual_system_used_gb 必须是非负数。")
        data_used = source_analysis.get("actual_data_used_gb")
        if not isinstance(data_used, dict):
            raise ValueError("source_analysis.actual_data_used_gb 必须是对象。")
        for disk_index, used_gb in data_used.items():
            if not str(disk_index).isdigit() or int(disk_index) < 1:
                raise ValueError("source_analysis.actual_data_used_gb 的盘索引必须是正整数。")
            if (
                not isinstance(used_gb, (int, float))
                or isinstance(used_gb, bool)
                or used_gb < 0
            ):
                raise ValueError("source_analysis.actual_data_used_gb 的用量必须是非负数。")
        analyzed_at = source_analysis.get("analyzed_at")
        if not isinstance(analyzed_at, str) or not analyzed_at:
            raise ValueError("source_analysis.analyzed_at 不能为空。")
    test_run_performance = kwargs.get("test_run_performance")
    if test_run_performance is not None:
        if not isinstance(test_run_performance, dict):
            raise ValueError("test_run_performance 必须是对象。")
        available = test_run_performance.get("available")
        if not isinstance(available, bool):
            raise ValueError("test_run_performance.available 必须是布尔值。")
        if not available:
            reason = test_run_performance.get("unavailable_reason")
            if not isinstance(reason, str) or not reason:
                raise ValueError(
                    "available=false 时 test_run_performance.unavailable_reason "
                    "不能为空。"
                )
        else:
            metrics = test_run_performance.get("metrics")
            estimate = test_run_performance.get("estimate")
            cost_inputs = test_run_performance.get("cost_estimate_inputs")
            if not isinstance(metrics, dict) or not isinstance(estimate, dict):
                raise ValueError("test_run_performance 缺少 metrics 或 estimate。")
            if not isinstance(cost_inputs, dict):
                raise ValueError(
                    "test_run_performance.cost_estimate_inputs 必须是对象。"
                )
            for field in (
                "total_data_gib",
                "iperf_mib_per_second",
                "disk_throughput_mib_per_second",
                "disk_iops",
            ):
                value = metrics.get(field)
                if (
                    not isinstance(value, (int, float))
                    or isinstance(value, bool)
                    or value <= 0
                ):
                    raise ValueError(
                        f"test_run_performance.metrics.{field} 必须是正数。"
                    )
            total_minutes = estimate.get("estimated_total_minutes")
            if (
                not isinstance(total_minutes, int)
                or isinstance(total_minutes, bool)
                or total_minutes <= 0
            ):
                raise ValueError(
                    "test_run_performance.estimate.estimated_total_minutes "
                    "必须是正整数。"
                )
            if cost_inputs.get("duration_estimate_source") != "test_run_report":
                raise ValueError(
                    "test_run_performance.cost_estimate_inputs."
                    "duration_estimate_source 必须是 test_run_report。"
                )
    cost_gate = kwargs.get("cost_gate")
    if cost_gate is not None:
        if not isinstance(cost_gate, dict):
            raise ValueError("cost_gate 必须是对象。")
        status = cost_gate.get("status", "")
        if status not in VALID_COST_GATE_STATUSES:
            raise ValueError("cost_gate.status 无效。")
        purpose = cost_gate.get("purpose", "")
        if purpose and purpose not in VALID_COST_GATE_PURPOSES:
            raise ValueError("cost_gate.purpose 无效。")
        if status != "none":
            fingerprint = cost_gate.get("fingerprint", "")
            if (
                not isinstance(fingerprint, str)
                or not re.fullmatch(r"[0-9a-f]{64}", fingerprint)
            ):
                raise ValueError("cost_gate.fingerprint 必须是 SHA-256 十六进制摘要。")
            if not isinstance(cost_gate.get("parameters"), dict):
                raise ValueError("cost_gate.parameters 必须是对象。")
            parameters = cost_gate["parameters"]
            test_run = parameters.get("test_run", "only_test")
            authorization = parameters.get("formal_migration_authorization")
            if test_run == "auto_running" and (
                authorization != "authorized_after_test_pass"
            ):
                raise ValueError(
                    "auto_running cost_gate 必须包含"
                    " formal_migration_authorization=authorized_after_test_pass。"
                )
            if test_run == "only_test" and authorization not in {
                None,
                "not_authorized",
            }:
                raise ValueError(
                    "only_test cost_gate 不得包含正式迁移自动授权。"
                )
    mutation_receipts = kwargs.get("mutation_receipts")
    if mutation_receipts is not None:
        if not isinstance(mutation_receipts, dict):
            raise ValueError("mutation_receipts 必须是对象。")
        if len(mutation_receipts) > MAX_MUTATION_RECEIPTS:
            raise ValueError("mutation_receipts 超过保留上限。")
        for receipt_key, receipt in mutation_receipts.items():
            if not re.fullmatch(r"[0-9a-f]{64}", str(receipt_key)):
                raise ValueError("mutation receipt key 必须是 SHA-256 摘要。")
            if not isinstance(receipt, dict):
                raise ValueError("mutation receipt 必须是对象。")
            if receipt.get("status") not in VALID_MUTATION_RECEIPT_STATUSES:
                raise ValueError("mutation receipt status 无效。")
            for field in ("operation", "operation_key", "subject_id"):
                if not isinstance(receipt.get(field), str) or not receipt[field]:
                    raise ValueError(f"mutation receipt {field} 不能为空。")
            for field in ("request_fingerprint", "client_token"):
                value = receipt.get(field)
                if not isinstance(value, str) or not re.fullmatch(
                    r"[0-9a-f]{64}" if field == "request_fingerprint" else r"[0-9a-f]{32}",
                    value,
                ):
                    raise ValueError(f"mutation receipt {field} 格式无效。")


def _contains_sensitive_key(value: Any) -> bool:
    sensitive = {"password", "ciphertext", "master_key", "masterkey"}
    if isinstance(value, dict):
        for key, child in value.items():
            if str(key).lower() in sensitive or _contains_sensitive_key(child):
                return True
    elif isinstance(value, list):
        return any(_contains_sensitive_key(item) for item in value)
    return False
