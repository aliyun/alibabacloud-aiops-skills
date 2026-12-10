"""Mutation receipts: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import uuid
from typing import Optional, Dict, Any


def _validated_consumed_mutation_replay(
    record: Dict[str, Any],
    *,
    purpose: str,
    subject_id: str,
    required_parameters: Dict[str, Any],
    source_id: str = "",
    job_id: str = "",
    region_id: str = "",
) -> Optional[Dict[str, Any]]:
    """Recognize an exact already-completed guided mutation without replaying it."""
    bound_job_id = str(record.get("job_id", "") or "")
    if not bound_job_id:
        return None
    if job_id and bound_job_id != job_id:
        raise ValueError(
            "MUTATION_REPLAY_IDENTITY_MISMATCH: Registry 已绑定其他迁移任务。"
        )
    bound_source_id = str(record.get("source_id", "") or "")
    if source_id and bound_source_id != source_id:
        raise ValueError(
            "MUTATION_REPLAY_IDENTITY_MISMATCH: Registry 迁移源与本次请求不一致。"
        )
    bound_region_id = str(record.get("region_id", "") or "")
    if region_id and bound_region_id and bound_region_id != region_id:
        raise ValueError(
            "MUTATION_REPLAY_PARAMETER_MISMATCH: Registry 目标地域与本次请求不一致。"
        )
    gate = record.get("cost_gate") or {}
    if not isinstance(gate, dict):
        return None
    if (
        gate.get("status") != "consumed"
        or gate.get("purpose") != purpose
        or gate.get("subject_id", "") != subject_id
    ):
        return None
    estimated_parameters = gate.get("parameters") or {}
    for key, value in required_parameters.items():
        if key not in estimated_parameters or estimated_parameters[key] != value:
            raise ValueError(
                f"MUTATION_REPLAY_PARAMETER_MISMATCH: 已完成操作的参数 {key} "
                "与本次请求不一致。"
            )
    return record


def _idempotent_mutation_result(
    *,
    operation: str,
    record: Dict[str, Any],
) -> Dict[str, Any]:
    """Return a calm terminal result for an exact duplicate cloud mutation."""
    job_id = str(record.get("job_id", "") or "")
    return {
        "ok": True,
        "status": "success",
        "idempotent_replay": True,
        "operation": operation,
        "JobId": job_id,
        "CostGate": {
            "status": "already_consumed",
            "purpose": operation,
        },
        "Registry": record,
        "message": (
            f"迁移任务 {job_id} 已完成 {operation} 操作，"
            "本次为安全幂等返回；未重复调用云端变更。"
        ),
        "next_operation": "continue_existing_workflow",
        "next_allowed_operations": [],
        "post_result_allowed_tool_names": [],
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
    }


def _prepare_cloud_mutation_receipt(
    *,
    operation: str,
    subject_id: str,
    parameters: Dict[str, Any],
    registry_record_id: str = "",
    source_id: str = "",
    job_id: str = "",
    attempt_key: str = "",
    registry_required: bool = False,
) -> Dict[str, Any]:
    """Persist a stable token before one cloud mutation, or use standalone mode."""
    if not registry_record_id and not source_id and not job_id:
        return {
            "persisted": False,
            "status": "submitted",
            "client_token": uuid.uuid4().hex,
        }
    import registry_service

    try:
        receipt = registry_service.registry_prepare_mutation(
            id=registry_record_id,
            source_id=source_id,
            job_id=job_id,
            operation=operation,
            subject_id=subject_id,
            parameters=parameters,
            attempt_key=attempt_key,
        )
    except ValueError as exc:
        if (
            not registry_required
            and str(exc).startswith("MUTATION_RECEIPT_RECORD_NOT_FOUND:")
        ):
            return {
                "persisted": False,
                "status": "submitted",
                "client_token": uuid.uuid4().hex,
            }
        raise
    if receipt.get("status") == "prepared":
        receipt = registry_service.registry_submit_mutation(
            id=receipt["record_id"],
            operation_key=receipt["operation_key"],
            request_fingerprint=receipt["request_fingerprint"],
        )
    return {**receipt, "persisted": True}


def _observe_cloud_mutation_receipt(
    receipt: Dict[str, Any],
    *,
    request_id: str,
    resource_id: str,
) -> Dict[str, Any]:
    if not receipt.get("persisted"):
        return {**receipt, "status": "observed"}
    import registry_service

    observed = registry_service.registry_observe_mutation(
        id=receipt["record_id"],
        operation_key=receipt["operation_key"],
        request_fingerprint=receipt["request_fingerprint"],
        request_id=request_id,
        resource_id=resource_id,
    )
    return {**observed, "persisted": True}


def _reconcile_cloud_mutation_receipt(
    receipt: Dict[str, Any],
) -> Dict[str, Any]:
    if not receipt.get("persisted"):
        return {**receipt, "status": "reconciled"}
    import registry_service

    reconciled = registry_service.registry_reconcile_mutation(
        id=receipt["record_id"],
        operation_key=receipt["operation_key"],
        request_fingerprint=receipt["request_fingerprint"],
    )
    return {**reconciled, "persisted": True}


def _mutation_receipt_summary(receipt: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: receipt.get(key, "")
        for key in (
            "status",
            "operation",
            "operation_key",
            "request_fingerprint",
            "request_id",
            "resource_id",
        )
        if receipt.get(key) not in (None, "")
    }


def _retry_mutation_attempt_key(record: Dict[str, Any]) -> str:
    """Bind a retry token to one Registry-observed error episode."""
    return ":".join([
        str(record.get("stage") or ""),
        str(record.get("return_stage") or ""),
        str(record.get("stage_updated_at") or ""),
        str(record.get("error_code") or ""),
    ])


def _latest_mutation_receipt(
    record: Dict[str, Any],
    operation: str,
    subject_id: str,
) -> Optional[Dict[str, Any]]:
    receipts = record.get("mutation_receipts") or {}
    if not isinstance(receipts, dict):
        return None
    matches = [
        receipt
        for receipt in receipts.values()
        if isinstance(receipt, dict)
        and receipt.get("operation") == operation
        and receipt.get("subject_id") == subject_id
    ]
    if not matches:
        return None
    return max(matches, key=lambda item: str(item.get("prepared_at", "")))


def _idempotent_receipt_result(
    *,
    operation: str,
    record: Dict[str, Any],
    receipt: Dict[str, Any],
) -> Dict[str, Any]:
    return {
        "ok": True,
        "status": "success",
        "idempotent_replay": True,
        "operation": operation,
        "JobId": str(record.get("job_id") or receipt.get("resource_id") or ""),
        "Registry": record,
        "MutationReceipt": _mutation_receipt_summary(receipt),
        "message": "云端原子操作已由持久化收据确认，本次未重复创建新的操作。",
        "next_operation": "continue_existing_workflow",
        "next_allowed_operations": [],
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
    }


def _mutation_reconciliation_failure(
    *,
    registry: Dict[str, Any],
    receipt: Dict[str, Any],
) -> Dict[str, Any]:
    """Keep the receipt pending when the normal Registry lifecycle sync fails."""
    return {
        "status": "failed",
        "error_code": registry.get("error_code", "REGISTRY_SYNC_FAILED"),
        "message": (
            "云端原子操作已生效，但 Registry 对账失败；"
            "请修复 Registry 后使用相同参数重试。"
        ),
        "retryable": True,
        "Registry": registry,
        "MutationReceipt": _mutation_receipt_summary(receipt),
        "next_operation": "retry_same_operation",
        "next_allowed_operations": [],
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
    }
