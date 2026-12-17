"""Migration plan: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import re
import math
from typing import Optional, Dict, Any, List, Tuple
import display_helpers
import migration_common
import source_api
import migration_policy
import migration_costs
import connection_runtime
import source_analysis
import source_identity
import source_operations


def _prepare_plan_terminal_result(
    *,
    status: str,
    record: Dict[str, Any],
    message: str,
    next_operation: str,
    completed_operations: Optional[List[str]] = None,
    ok: Optional[bool] = None,
    error_code: str = "",
    confirmation_purpose: str = "",
    next_step: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Return one code-owned boundary without creating another workflow state."""
    result: Dict[str, Any] = {
        "status": status,
        "workflow_stage": record.get("stage"),
        "resume_stage": record.get("resume_stage"),
        "stage_key": record.get("stage_key", ""),
        "stage_state": record.get("stage_state", ""),
        "next_operation": next_operation,
        "completed_operations": list(completed_operations or []),
        "assistant_turn_terminal": True,
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
        "next_allowed_operations": [],
        "post_result_allowed_tool_names": [],
        "message_contract": migration_common._terminal_message_contract(
            "prepare_migration_plan.message"
        ),
        "message": message,
    }
    if ok is not None:
        result["ok"] = ok
    if error_code:
        result["error_code"] = error_code
    if confirmation_purpose:
        result.update({
            "confirmation_required": True,
            "confirmation_status": "pending",
            "confirmation_purpose": confirmation_purpose,
            "requires_new_user_message": True,
            "prior_user_confirmation_valid": False,
        })
    if next_step:
        result["next_step"] = dict(next_step)
    return result


def _prepare_plan_source_confirmation_next_step(
    *,
    arguments: Dict[str, Any],
    confirmation_phrase: str,
) -> Dict[str, Any]:
    """Describe the one deferred aggregate call without pre-filling consent."""
    required_input = {
        "confirmation_text": {
            "source": "exact_latest_user_message",
            "accepted_values": [confirmation_phrase],
        }
    }
    command_step = {
        "kind": "command",
        "name": "prepare_migration_plan",
        "launcher": "smc",
        "tool": "prepare_migration_plan",
        "arguments": dict(arguments),
        "required_input": required_input,
        "argument_mapping": {
            "confirmation_text": "exact_latest_user_message",
        },
        "reason_code": "SOURCE_IMPORT_CONFIRMED",
    }
    return migration_common._stage1_user_input_next_step(
        "confirm_source_import",
        required_input,
        "SOURCE_IMPORT_CONFIRMATION_REQUIRED",
        continuations={
            "confirmed": {
                "accepted_user_replies": [confirmation_phrase],
                "next_step": command_step,
            }
        },
    )


def _prepare_plan_replay_arguments(
    *,
    registry_record_id: str,
    locked_language: str,
    system_disk_gb: Optional[int],
    data_disks_gb: Optional[List[float]],
    net_mode: int,
    vpc_id: str,
    vswitch_id: str,
    test_run: str,
    instance_type: str,
    bandwidth_mbps: Optional[int],
    source_region: str,
    manual_source_id: str,
    source_wait_timeout: int,
) -> Dict[str, Any]:
    """Return the normalized plan parameters that survive a confirmation turn."""
    arguments: Dict[str, Any] = {
        "registry_record_id": registry_record_id,
        "locked_language": locked_language,
        "net_mode": net_mode,
        "test_run": test_run,
        "source_wait_timeout": source_wait_timeout,
    }
    if system_disk_gb is not None:
        arguments["system_disk_gb"] = system_disk_gb
    if data_disks_gb is not None:
        arguments["data_disks_gb"] = list(data_disks_gb)
    for key, value in (
        ("vpc_id", vpc_id),
        ("vswitch_id", vswitch_id),
        ("instance_type", instance_type),
        ("source_region", source_region),
        ("manual_source_id", manual_source_id),
    ):
        if value:
            arguments[key] = value
    if bandwidth_mbps is not None:
        arguments["bandwidth_mbps"] = bandwidth_mbps
    return arguments


def _render_prepare_plan_missing_information(
    field: str,
    reason: str,
    reply_with: str,
    language: str,
) -> str:
    if language == "en-US":
        return "\n".join([
            "### Migration Information Required",
            "",
            "| Item | Details |",
            "|---|---|",
            f"| Missing or conflicting fact | {display_helpers._sanitize_markdown_cell(field, 'Not captured')} |",
            f"| Why it is required | {display_helpers._sanitize_markdown_cell(reason, 'Required for safe migration')} |",
            f"| Reply with | {display_helpers._sanitize_markdown_cell(reply_with, 'One exact value')} |",
        ])
    return "\n".join([
        "### 迁移信息待补充",
        "",
        "| 项目 | 内容 |",
        "|---|---|",
        f"| 需补充或更正 | {display_helpers._sanitize_markdown_cell(field, '未获取')} |",
        f"| 原因 | {display_helpers._sanitize_markdown_cell(reason, '安全迁移需要该信息')} |",
        f"| 请回复 | {display_helpers._sanitize_markdown_cell(reply_with, '一个精确值')} |",
    ])


def _render_prepare_plan_blocked(
    *,
    reason: str,
    next_route: str,
    language: str,
) -> str:
    if language == "en-US":
        return "\n".join([
            "### Migration Plan Requires Review",
            "",
            "| Item | Details |",
            "|---|---|",
            f"| Blocking reason | {display_helpers._sanitize_markdown_cell(reason, 'Review required')} |",
            f"| Safe next route | {display_helpers._sanitize_markdown_cell(next_route, 'Original seven-stage workflow')} |",
            "| Result | No cost gate or migration job was created by this attempt |",
        ])
    return "\n".join([
        "### 迁移方案需要复核",
        "",
        "| 项目 | 内容 |",
        "|---|---|",
        f"| 阻塞原因 | {display_helpers._sanitize_markdown_cell(reason, '需要复核')} |",
        f"| 安全后续路径 | {display_helpers._sanitize_markdown_cell(next_route, '原七阶段流程')} |",
        "| 本次结果 | 未由本次调用生成费用门禁或迁移任务 |",
    ])


def _render_ssh_source_identity_retry_exhausted(
    *,
    error_code: str,
    language: str,
) -> str:
    """Render the fixed boundary after code-owned SSH identity recovery."""
    safe_code = display_helpers._sanitize_markdown_cell(
        error_code,
        "REMOTE_SOURCE_ID_UNAVAILABLE",
    )
    if language == "en-US":
        return "\n".join([
            "### SSH Source Identity Was Not Resolved",
            "",
            "| Item | Result |",
            "|---|---|",
            "| SSH connection and authentication | Successful |",
            "| SourceId recovery | One code-owned retry completed |",
            f"| Final result code | {safe_code} |",
            "| Identity boundary | Stopped without listing or selecting another account source |",
            "| Next | Use the unified manual import path |",
        ])
    return "\n".join([
        "### SSH 迁移源身份未解析完成",
        "",
        "| 项目 | 结果 |",
        "|---|---|",
        "| SSH 连接与身份认证 | 成功 |",
        "| SourceId 恢复 | 已完成一次代码内重试 |",
        f"| 最终结果码 | {safe_code} |",
        "| 身份边界 | 已停止，未查询或选择账号中的其他迁移源 |",
        "| 下一步 | 改用统一手工导入路径 |",
    ])


def _diagnose_saved_ssh_connection(
    registry_record_id: str,
    language: str,
) -> Dict[str, Any]:
    """Run the registered diagnosis internally for one saved SSH record."""
    diagnosis_args = connection_runtime._expand_connection_args(
        "diagnose_ssh_connection",
        {
            "connection_id": registry_record_id,
            "locked_language": language,
        },
    )
    return source_analysis.diagnose_ssh_connection(**diagnosis_args)


def _render_shrink_assessment(
    assessment: Dict[str, Any],
    language: str,
) -> str:
    """Render the code-owned per-disk shrink result without model recomputation."""
    rows = [
        row
        for row in assessment.get("disks", [])
        if row.get("shrinking") or row.get("result") == "blocked"
    ]
    if language == "en-US":
        lines = [
            "### Disk Shrink Assessment",
            "",
            "| Disk | Source | Used | Target | Minimum | Result |",
            "|---|---:|---:|---:|---:|---|",
        ]
        labels = {"system": "System", "data": "Data"}
        result_labels = {
            "eligible": "Eligible (only_test required)",
            "blocked": "Blocked",
        }
    else:
        lines = [
            "### 磁盘缩容评估",
            "",
            "| 磁盘 | 源盘容量 | 实际使用 | 目标容量 | 最小安全容量 | 结果 |",
            "|---|---:|---:|---:|---:|---|",
        ]
        labels = {"system": "系统盘", "data": "数据盘"}
        result_labels = {
            "eligible": "可缩容（强制 only_test）",
            "blocked": "未通过",
        }
    for row in rows:
        kind = str(row.get("disk_kind", ""))
        index = row.get("disk_index")
        disk_label = labels.get(kind, kind)
        if kind == "data":
            disk_label = f"{disk_label} {index}"
        values = [
            disk_label,
            row.get("source_size_gb"),
            row.get("actual_used_gb"),
            row.get("target_size_gb"),
            row.get("minimum_safe_size_gb"),
            result_labels.get(str(row.get("result")), str(row.get("result"))),
        ]
        lines.append(
            "| " + " | ".join(
                display_helpers._sanitize_markdown_cell(value, "-") for value in values
            ) + " |"
        )
        if row.get("result") == "blocked":
            reason_label = "Reason" if language == "en-US" else "原因"
            lines.append(
                f"| {reason_label} | {row.get('reason_code', '')} |  |  |  |  |"
            )
    if assessment.get("status") == "blocked":
        ending = (
            "**Next step**: Stay in Stage 2 and provide the exact fields in `required_input`."
            if language == "en-US"
            else "**下一步**：停留在 Stage 2，仅补充或调整 `required_input` 中的精确字段。"
        )
    else:
        ending = (
            "**Next step**: Continue the existing Stage 2 cost gate with `only_test`."
            if language == "en-US"
            else "**下一步**：以 `only_test` 继续现有 Stage 2 费用门禁。"
        )
    lines.extend(["", ending])
    return "\n".join(lines)


def _render_prepare_plan_feasibility(
    *,
    record: Dict[str, Any],
    analysis: Dict[str, Any],
    system_disk_gb: int,
    data_disks_gb: List[float],
    net_mode: int,
    test_run: str,
    language: str,
    bandwidth_mbps: Optional[int] = None,
) -> str:
    missing = "Not captured" if language == "en-US" else "未获取"
    source_id = display_helpers._sanitize_markdown_cell(record.get("source_id"), missing)
    source_name = display_helpers._sanitize_markdown_cell(record.get("source_name"), missing)
    os_name = display_helpers._sanitize_markdown_cell(
        record.get("os_name") or analysis.get("os_type"),
        missing,
    )
    cpu = display_helpers._sanitize_markdown_cell(analysis.get("cpu_cores"), missing)
    memory = display_helpers._sanitize_markdown_cell(
        analysis.get("memory_total_gb"),
        missing,
    )
    actual = display_helpers._sanitize_markdown_cell(
        analysis.get("total_actual_data_gb"),
        missing,
    )
    disk_plan = f"system {system_disk_gb} GB; data {data_disks_gb}; analyzed {actual} GB"
    network = "private VPC" if net_mode == 2 else "public network"
    basis = str(analysis.get("analysis_basis", "controlled_exact_usage") or "")
    source_os_evidence = " ".join(
        str(value or "")
        for value in (
            record.get("os_type"),
            record.get("os_name"),
            analysis.get("os_type"),
        )
    ).lower()
    is_windows = "windows" in source_os_evidence
    region = display_helpers._sanitize_markdown_cell(record.get("region_id"), missing)
    risk = (
        "Conservative capacity upper bound; disk shrink is not authorized"
        if basis == "source_capacity_upper_bound"
        else "No blocking risk found by the controlled source analysis"
    )
    if language == "en-US":
        lines = [
            "### Migration Source and Feasibility Assessment",
            "",
            "| Item | Details |",
            "|---|---|",
            f"| Migration source | {source_id} / {source_name} |",
            f"| OS and resources | {os_name}; CPU {cpu}; memory {memory} GB |",
            f"| Disks | {disk_plan} |",
            f"| Target region and network | {region} / {network} |",
            f"| Recommended test-run mode | {test_run} |",
            "| Assessment | Suitable for an SMC image migration |",
            f"| Risks | {risk} |",
            "",
            (
                f"**Target region**: `{region}` is bound when the migration job is "
                "created and cannot be changed on that job; a different destination "
                "requires a new migration job."
            ),
        ]
        if is_windows:
            lines.append(
                "**Windows licensing**: Confirm that Windows and commercial software "
                "licenses permit migration; hardware-bound licenses may require "
                "reactivation after migration."
            )
        return "\n".join(lines)
    disk_plan_zh = f"系统盘 {system_disk_gb} GB；数据盘 {data_disks_gb}；分析数据量 {actual} GB"
    network_zh = "私网 VPC" if net_mode == 2 else "公网"
    risk_zh = (
        "当前为磁盘容量上限保守估算，不能据此授权磁盘缩容"
        if basis == "source_capacity_upper_bound"
        else "受控源端分析未发现阻塞风险"
    )
    lines = [
        "### 迁移源信息与可行性评估",
        "",
        "| 项目 | 内容 |",
        "|---|---|",
        f"| 迁移源 | {source_id} / {source_name} |",
        f"| 系统与资源 | {os_name}；CPU {cpu}；内存 {memory} GB |",
        f"| 磁盘 | {disk_plan_zh} |",
        f"| 目标地域与网络 | {region} / {network_zh} |",
        f"| 带宽限制 | {f'{bandwidth_mbps} Mbps' if bandwidth_mbps is not None else '未设置'} |",
        f"| 推荐演练模式 | {test_run} |",
        "| 评估结论 | 适合通过 SMC 迁移为 ECS 镜像 |",
        f"| 风险 | {risk_zh} |",
        "",
        (
            f"**目标地域**：迁移任务创建后将绑定 `{region}`，该任务不能再切换地域；"
            "如需更换目标地域，必须新建迁移任务。"
        ),
    ]
    if is_windows:
        lines.append(
            "**Windows 授权**：请确认 Windows 与商业软件许可证允许迁移；"
            "绑定硬件的许可证在迁移后可能需要重新激活。"
        )
    return "\n".join(lines)


def _pending_creation_gate_matches_prepare_plan(
    gate: Dict[str, Any],
    *,
    region_id: str,
    system_disk_gb: int,
    data_disks_gb: List[float],
    net_mode: int,
    vpc_id: str,
    vswitch_id: str,
    test_run: str,
    instance_type: str,
    source_region: str,
    locked_language: str,
    bandwidth_mbps: Optional[int] = None,
    shrink_plan_fingerprint: str = "",
) -> bool:
    """Replay only a gate that still describes the requested target plan."""
    parameters = gate.get("parameters")
    if not isinstance(parameters, dict):
        return False
    expected = {
        "target_region": region_id,
        "system_disk_gb": system_disk_gb,
        "data_disks_gb": data_disks_gb,
        "net_mode": net_mode,
        "vpc_id": vpc_id,
        "vswitch_id": vswitch_id,
        "test_run": test_run,
        "instance_type": instance_type,
        "source_region": source_region,
        "locked_language": locked_language,
        "bandwidth_mbps": bandwidth_mbps,
    }
    if shrink_plan_fingerprint:
        expected["shrink_plan_fingerprint"] = shrink_plan_fingerprint
    elif "shrink_plan_fingerprint" in parameters:
        return False
    return all(
        parameters.get(key, "" if key == "source_region" else None) == value
        for key, value in expected.items()
    )


def _prepare_plan_cost_confirmation_next_step(
    *,
    registry_record_id: str,
    locked_language: str,
    gate: Dict[str, Any],
) -> Dict[str, Any]:
    """Return the minimal deferred Stage 3 command after cost confirmation."""
    parameters = gate.get("parameters")
    parameters = parameters if isinstance(parameters, dict) else {}
    if parameters.get("test_run") == "auto_running":
        confirmation_phrase = (
            "confirm cost and authorize automatic formal migration after test run"
            if locked_language == "en-US"
            else "确认费用并授权演练通过后自动正式迁移"
        )
    else:
        confirmation_phrase = "confirm cost" if locked_language == "en-US" else "确认费用"
    required_input = {
        "confirmation_text": {
            "source": "exact_latest_user_message",
            "accepted_values": [confirmation_phrase],
        }
    }
    return {
        "kind": "user_input",
        "name": "confirm_cost",
        "required_input": required_input,
        "reason_code": "COST_CONFIRMATION_REQUIRED",
        "continuations": {
            "confirmed": {
                "accepted_user_replies": [confirmation_phrase],
                "next_step": {
                    "kind": "command",
                    "name": "create_job_from_confirmed_plan",
                    "tool": "create_job_from_confirmed_plan",
                    "launcher": "smc",
                    "arguments": {
                        "registry_record_id": registry_record_id,
                        "locked_language": locked_language,
                    },
                    "required_input": required_input,
                },
            }
        },
    }


def _resolve_prepare_plan_disk_defaults(
    *,
    source_id: str,
    analysis: Dict[str, Any],
    system_disk_gb: Optional[int],
    data_disks_gb: Optional[List[float]],
    source: Optional[Dict[str, Any]] = None,
) -> Tuple[int, List[float], List[int]]:
    """Use exact source capacities when the caller omitted a target disk plan."""
    resolved_system = system_disk_gb
    resolved_data = data_disks_gb
    source = dict(source or {})

    if resolved_system is None:
        system_capacity = analysis.get("system_disk_capacity_gb")
        if (
            not isinstance(system_capacity, (int, float))
            or isinstance(system_capacity, bool)
            or not math.isfinite(float(system_capacity))
            or system_capacity <= 0
        ):
            source = source_api.get_source_detail(source_id)
            system_capacity = source.get("SystemDiskSize")
        if (
            not isinstance(system_capacity, (int, float))
            or isinstance(system_capacity, bool)
            or not math.isfinite(float(system_capacity))
            or system_capacity <= 0
        ):
            raise ValueError(
                "SOURCE_DISK_CAPACITY_UNAVAILABLE: 无法从精确迁移源详情推导系统盘容量。"
            )
        resolved_system = int(math.ceil(float(system_capacity)))

    capacity_map = analysis.get("data_disk_capacities_gb")
    indexed_capacities: List[Tuple[int, float]] = []
    if isinstance(capacity_map, dict):
        for raw_index, raw_size in capacity_map.items():
            try:
                index = int(str(raw_index))
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    "SOURCE_DISK_CAPACITY_UNAVAILABLE: 迁移源数据盘索引无效。"
                ) from exc
            if (
                index < 1
                or not isinstance(raw_size, (int, float))
                or isinstance(raw_size, bool)
                or not math.isfinite(float(raw_size))
                or raw_size <= 0
            ):
                raise ValueError(
                    "SOURCE_DISK_CAPACITY_UNAVAILABLE: 迁移源数据盘容量无效。"
                )
            indexed_capacities.append((index, float(raw_size)))
    elif resolved_data == []:
        # A controlled analysis with no data-disk usage plus an explicit empty
        # target list needs no extra source-detail lookup.
        indexed_capacities = []
    else:
        if not source:
            source = source_api.get_source_detail(source_id)
        for position, disk in enumerate(source.get("DataDisks") or [], start=1):
            if not isinstance(disk, dict):
                raise ValueError(
                    "SOURCE_DISK_CAPACITY_UNAVAILABLE: 迁移源数据盘结构无效。"
                )
            raw_index = disk.get("Index", position)
            raw_size = disk.get("Size")
            if (
                not isinstance(raw_index, int)
                or isinstance(raw_index, bool)
                or raw_index < 1
                or not isinstance(raw_size, (int, float))
                or isinstance(raw_size, bool)
                or not math.isfinite(float(raw_size))
                or raw_size <= 0
            ):
                raise ValueError(
                    "SOURCE_DISK_CAPACITY_UNAVAILABLE: 迁移源数据盘容量无效。"
                )
            indexed_capacities.append(
                (raw_index, float(math.ceil(float(raw_size))))
            )
    if len({index for index, _ in indexed_capacities}) != len(indexed_capacities):
        raise ValueError("SOURCE_DISK_CAPACITY_UNAVAILABLE: 迁移源数据盘 Index 重复。")
    indexed_capacities.sort(key=lambda item: item[0])
    data_disk_indexes = [index for index, _ in indexed_capacities]
    if resolved_data is None:
        resolved_data = [size for _, size in indexed_capacities]
    if len(resolved_data) > len(data_disk_indexes):
        raise ValueError(
            "SOURCE_DISK_PLAN_MISMATCH: 目标数据盘数量不能超过迁移源数据盘数量。"
        )

    return resolved_system, list(resolved_data), data_disk_indexes


def prepare_migration_plan(
    registry_record_id: str,
    locked_language: str,
    system_disk_gb: Optional[int] = None,
    data_disks_gb: Optional[List[float]] = None,
    net_mode: int = 0,
    vpc_id: str = "",
    vswitch_id: str = "",
    test_run: str = "only_test",
    instance_type: str = "",
    bandwidth_mbps: Optional[int] = None,
    source_region: str = "",
    confirmation_text: str = "",
    manual_source_id: str = "",
    source_wait_timeout: int = 60,
) -> Dict[str, Any]:
    """Advance the existing seven-stage mainline only as far as the cost gate."""
    import registry_service

    language = migration_common._validate_monitor_language(locked_language)
    if not isinstance(registry_record_id, str) or not registry_record_id.strip():
        raise ValueError("registry_record_id 不能为空。")
    if system_disk_gb is not None and (
        not isinstance(system_disk_gb, int)
        or isinstance(system_disk_gb, bool)
        or system_disk_gb <= 0
    ):
        record = registry_service.registry_load(registry_record_id)
        return _prepare_plan_terminal_result(
            status="missing_information",
            record=record,
            message=_render_prepare_plan_missing_information(
                "Target system disk size in GB",
                "The cost gate must bind one positive target disk size",
                "A positive integer such as 40",
                language,
            ),
            next_operation="collect_missing_information",
            ok=False,
            error_code="SYSTEM_DISK_SIZE_REQUIRED",
        )
    disks = None if data_disks_gb is None else list(data_disks_gb)
    if disks is not None and any(
        not isinstance(size, (int, float))
        or isinstance(size, bool)
        or size <= 0
        for size in disks
    ):
        raise ValueError("data_disks_gb 必须是正数数组。")
    migration_policy._validate_network_parameters(net_mode, vpc_id, vswitch_id)
    if test_run not in {"only_test", "auto_running"}:
        raise ValueError("test_run 必须是 only_test 或 auto_running。")
    if bandwidth_mbps is not None and (
        not isinstance(bandwidth_mbps, int)
        or isinstance(bandwidth_mbps, bool)
        or not 1 <= bandwidth_mbps <= 100
    ):
        raise ValueError("bandwidth_mbps 必须是 1 到 100 的整数。")
    if not isinstance(source_wait_timeout, int) or isinstance(source_wait_timeout, bool):
        raise ValueError("source_wait_timeout 必须是整数。")
    source_wait_timeout = max(5, min(source_wait_timeout, 1800))

    completed_operations: List[str] = []
    record = registry_service.registry_load(registry_record_id)
    stage = record.get("stage")
    resume_stage = record.get("resume_stage")
    if not isinstance(stage, int) or isinstance(stage, bool) or not 1 <= stage <= 7:
        return _prepare_plan_terminal_result(
            status="blocked",
            record=record,
            message=_render_prepare_plan_blocked(
                reason="Registry stage is invalid",
                next_route="migration-registry repair",
                language=language,
            ),
            next_operation="registry_sync",
            ok=False,
            error_code="REGISTRY_STATE_INVALID",
        )
    if stage < 3 and resume_stage is None:
        return _prepare_plan_terminal_result(
            status="blocked",
            record=record,
            message=_render_prepare_plan_blocked(
                reason=f"Registry Stage {stage} has no resume_stage",
                next_route="migration-registry repair",
                language=language,
            ),
            next_operation="registry_sync",
            ok=False,
            error_code="REGISTRY_STATE_INVALID",
        )
    if stage >= 3:
        message = _render_prepare_plan_blocked(
            reason=f"Registry 当前恢复阶段为 Stage {stage}",
            next_route="按 Registry next_operation 恢复原七阶段流程",
            language=language,
        )
        return _prepare_plan_terminal_result(
            status="resume_existing_workflow",
            record=record,
            message=message,
            next_operation="resume_from_registry",
            ok=True,
        )

    gate = record.get("cost_gate")
    gate = gate if isinstance(gate, dict) else {}
    region_id = str(record.get("region_id", "") or "").strip()
    gate_parameters = gate.get("parameters")
    gate_parameters = gate_parameters if isinstance(gate_parameters, dict) else {}
    if gate.get("status") == "estimated" and gate.get("purpose") == "create_job":
        if system_disk_gb is None:
            pending_system_disk = gate_parameters.get("system_disk_gb")
            if isinstance(pending_system_disk, int) and not isinstance(
                pending_system_disk, bool
            ):
                system_disk_gb = pending_system_disk
        if disks is None:
            pending_data_disks = gate_parameters.get("data_disks_gb")
            if isinstance(pending_data_disks, list):
                disks = list(pending_data_disks)
    if (
        stage == 2
        and gate.get("status") == "estimated"
        and gate.get("purpose") == "create_job"
        and isinstance(gate.get("message"), str)
        and gate.get("message")
        and system_disk_gb is not None
        and disks is not None
        and _pending_creation_gate_matches_prepare_plan(
            gate,
            region_id=region_id,
            system_disk_gb=system_disk_gb,
            data_disks_gb=disks,
            net_mode=net_mode,
            vpc_id=vpc_id,
            vswitch_id=vswitch_id,
            test_run=test_run,
            instance_type=instance_type,
            source_region=source_region,
            locked_language=language,
            bandwidth_mbps=bandwidth_mbps,
        )
    ):
        result = _prepare_plan_terminal_result(
            status="confirmation_required",
            record=record,
            message=migration_costs._with_diagnostic_log_notice(gate["message"], language),
            next_operation="wait_for_new_user_confirmation",
            completed_operations=completed_operations,
            ok=True,
            confirmation_purpose="create_job",
            next_step=_prepare_plan_cost_confirmation_next_step(
                registry_record_id=registry_record_id,
                locked_language=language,
                gate=gate,
            ),
        )
        result["resolved_creation_parameters"] = (
            migration_policy._resolved_prepare_plan_creation_parameters(
                registry_record_id=registry_record_id,
                source_id=str(record.get("source_id", "") or ""),
                gate=gate,
            )
        )
        return result
    connection = record.get("connection")
    connection = connection if isinstance(connection, dict) else {}
    method = str(connection.get("method", "") or "")
    if not region_id:
        return _prepare_plan_terminal_result(
            status="missing_information",
            record=record,
            message=_render_prepare_plan_missing_information(
                "Target region",
                "Migration jobs, cost estimates, and network resources belong to the target region",
                "An exact region ID such as cn-shanghai",
                language,
            ),
            next_operation="collect_missing_information",
            ok=False,
            error_code="TARGET_REGION_REQUIRED",
        )
    if method not in {"local", "ssh", "manual"}:
        return _prepare_plan_terminal_result(
            status="missing_information",
            record=record,
            message=_render_prepare_plan_missing_information(
                "Source access method",
                "The original import and source-analysis path depends on a saved connection",
                "local, ssh, or manual",
                language,
            ),
            next_operation="connection_save",
            ok=False,
            error_code="CONNECTION_METHOD_REQUIRED",
        )

    if stage == 1:
        checkpoint = registry_service.registry_checkpoint(
            id=registry_record_id,
            stage=1,
            action="complete",
            next_stage=2,
            reason="intent_confirmed",
        )
        completed_operations.append("registry_checkpoint:stage_1")
        record = registry_service.registry_load(registry_record_id)
        if checkpoint.get("workflow_stage") != 2:
            return _prepare_plan_terminal_result(
                status="blocked",
                record=record,
                message=_render_prepare_plan_blocked(
                    reason="Stage 1 checkpoint did not enter Stage 2",
                    next_route="migration-registry repair",
                    language=language,
                ),
                next_operation="registry_sync",
                completed_operations=completed_operations,
                ok=False,
                error_code="STAGE_ONE_CHECKPOINT_FAILED",
            )

    source_id = str(record.get("source_id", "") or "")
    if not source_id:
        def request_import_confirmation(confirmation_gate):
            continuation_arguments = _prepare_plan_replay_arguments(
                registry_record_id=registry_record_id,
                locked_language=language,
                system_disk_gb=system_disk_gb,
                data_disks_gb=disks,
                net_mode=net_mode,
                vpc_id=vpc_id,
                vswitch_id=vswitch_id,
                test_run=test_run,
                instance_type=instance_type,
                bandwidth_mbps=bandwidth_mbps,
                source_region=source_region,
                manual_source_id=manual_source_id,
                source_wait_timeout=source_wait_timeout,
            )
            return _prepare_plan_terminal_result(
                status="confirmation_required",
                record=record,
                message=str(confirmation_gate.get("message", "")),
                next_operation="wait_for_new_user_confirmation",
                completed_operations=completed_operations,
                ok=True,
                confirmation_purpose="source_import",
                next_step=_prepare_plan_source_confirmation_next_step(
                    arguments=continuation_arguments,
                    confirmation_phrase=str(
                        confirmation_gate.get("confirmation_phrase", "")
                    ),
                ),
            )

        if method == "manual" and not manual_source_id:
            gate = source_operations._source_import_confirmation_result(
                confirmation_text, language, method=method, connection_id=registry_record_id,
                os_type=connection.get("script_os_type") or connection.get("os_type") or record.get("os_type"),
            )
            if gate is not None:
                return request_import_confirmation(gate)
        elif method != "manual" and not confirmation_text:
            return request_import_confirmation(
                source_operations.prepare_source_import(language, registry_record_id)
            )

        if method == "manual":
            if not manual_source_id:
                generated = source_operations.generate_import_script(
                    os_type=str(
                        connection.get("script_os_type")
                        or connection.get("os_type")
                        or record.get("os_type")
                        or "linux"
                    ),
                    locked_language=language,
                )
                if generated.get("status") != "success":
                    return _prepare_plan_terminal_result(
                        status="blocked",
                        record=record,
                        message=str(
                            generated.get("message")
                            or generated.get("error")
                            or "Manual import script generation failed."
                        ),
                        next_operation="configure_credentials",
                        completed_operations=completed_operations,
                        ok=False,
                        error_code="MANUAL_IMPORT_SCRIPT_FAILED",
                    )
                completed_operations.append("generate_import_script")
                result = _prepare_plan_terminal_result(
                    status="manual_action_required",
                    record=record,
                    message=str(generated["message"]),
                    next_operation="wait_for_manual_import_result",
                    completed_operations=completed_operations,
                    ok=True,
                )
                result["required_input"] = "manual_source_id"
                return result
            if not re.fullmatch(r"s-[A-Za-z0-9]+", manual_source_id):
                return _prepare_plan_terminal_result(
                    status="missing_information",
                    record=record,
                    message=_render_prepare_plan_missing_information(
                        "SourceId from the successful import line",
                        "Manual import is fail-closed and never selects the latest account source",
                        "The exact s-... value",
                        language,
                    ),
                    next_operation="collect_missing_information",
                    completed_operations=completed_operations,
                    ok=False,
                    error_code="MANUAL_SOURCE_ID_INVALID",
                )
            source_result = source_operations.wait_source(
                source_id=manual_source_id,
                connection_id=registry_record_id,
                timeout=source_wait_timeout,
                interval=5,
            )
            completed_operations.append("wait_source:manual")
        elif method == "local":
            import_args = connection_runtime._expand_connection_args(
                "import_local_source",
                {
                    "connection_id": registry_record_id,
                    "confirmation_text": confirmation_text,
                    "locked_language": language,
                },
            )
            imported = source_operations.import_local_source(**import_args)
            if imported.get("status") == "confirmation_required":
                return request_import_confirmation(imported)
            if imported.get("status") not in {"success", "skipped", "partial"}:
                return _prepare_plan_terminal_result(
                    status="blocked",
                    record=record,
                    message=str(
                        imported.get("message")
                        or imported.get("error")
                        or "Local source import failed."
                    ),
                    next_operation="import_source_recovery",
                    completed_operations=completed_operations,
                    ok=False,
                    error_code=str(
                        imported.get("error_code") or "LOCAL_SOURCE_IMPORT_FAILED"
                    ),
                )
            completed_operations.append("import_local_source")
            source_result = source_identity.get_local_source_id(
                timeout=source_wait_timeout,
                interval=5,
                connection_id=registry_record_id,
            )
            completed_operations.append("get_local_source_id")
        else:
            import_args = connection_runtime._expand_connection_args(
                "import_source_via_ssh",
                {
                    "connection_id": registry_record_id,
                    "confirmation_text": confirmation_text,
                    "locked_language": language,
                },
            )
            imported = source_operations.import_source_via_ssh(**import_args)
            if imported.get("status") == "confirmation_required":
                return request_import_confirmation(imported)
            if imported.get("status") not in {"success", "partial"}:
                return _prepare_plan_terminal_result(
                    status="blocked",
                    record=record,
                    message=str(
                        imported.get("message")
                        or imported.get("error")
                        or "SSH source import failed."
                    ),
                    next_operation="diagnose_ssh_connection",
                    completed_operations=completed_operations,
                    ok=False,
                    error_code=str(
                        imported.get("error_code") or "SSH_SOURCE_IMPORT_FAILED"
                    ),
                )
            completed_operations.append("import_source_via_ssh")
            source_result = source_operations.wait_source(
                connection_id=registry_record_id,
                timeout=source_wait_timeout,
                interval=5,
            )
            completed_operations.append("wait_source:ssh")
            if source_result.get("error_code") == "REMOTE_SOURCE_ID_UNAVAILABLE":
                diagnosis = _diagnose_saved_ssh_connection(
                    registry_record_id,
                    language,
                )
                completed_operations.append("diagnose_ssh_connection")
                if diagnosis.get("status") == "ready":
                    source_result = source_operations.wait_source(
                        connection_id=registry_record_id,
                        timeout=source_wait_timeout,
                        interval=5,
                    )
                    completed_operations.append("wait_source:ssh_retry")
                    if source_result.get("status") != "success":
                        return _prepare_plan_terminal_result(
                            status="blocked",
                            record=registry_service.registry_load(registry_record_id),
                            message=_render_ssh_source_identity_retry_exhausted(
                                error_code=str(
                                    source_result.get("error_code")
                                    or "REMOTE_SOURCE_ID_UNAVAILABLE"
                                ),
                                language=language,
                            ),
                            next_operation="manual_import",
                            completed_operations=completed_operations,
                            ok=False,
                            error_code=str(
                                source_result.get("error_code")
                                or "REMOTE_SOURCE_ID_UNAVAILABLE"
                            ),
                            next_step={
                                "kind": "workflow_route",
                                "name": "manual_import",
                                "required_input": {},
                                "reason_code": "REMOTE_SOURCE_ID_RETRY_EXHAUSTED",
                            },
                        )
                else:
                    return _prepare_plan_terminal_result(
                        status="blocked",
                        record=registry_service.registry_load(registry_record_id),
                        message=str(
                            diagnosis.get("message")
                            or source_result.get("message")
                            or "SSH source identity diagnosis failed."
                        ),
                        next_operation=str(
                            diagnosis.get("next_operation")
                            or "correct_connection_or_manual_import"
                        ),
                        completed_operations=completed_operations,
                        ok=False,
                        error_code=str(
                            diagnosis.get("error_code")
                            or source_result.get("error_code")
                            or "SSH_CONNECTION_DIAGNOSIS_FAILED"
                        ),
                        next_step=(
                            diagnosis.get("next_step")
                            if isinstance(diagnosis.get("next_step"), dict)
                            else {
                                "kind": "workflow_route",
                                "name": "manual_import",
                                "required_input": {},
                                "reason_code": "SSH_CONNECTION_DIAGNOSIS_FAILED",
                            }
                        ),
                    )

        if source_result.get("status") != "success":
            return _prepare_plan_terminal_result(
                status="blocked",
                record=registry_service.registry_load(registry_record_id),
                message=str(
                    source_result.get("message")
                    or "The exact migration SourceId is not available yet."
                ),
                next_operation=str(
                    source_result.get("next_operation")
                    or (
                        "get_local_source_id"
                        if method == "local"
                        else "wait_source"
                    )
                ),
                completed_operations=completed_operations,
                ok=False,
                error_code=str(
                    source_result.get("error_code") or "SOURCE_ID_NOT_READY"
                ),
            )
        source_registry = source_result.get("Registry")
        if isinstance(source_registry, dict) and source_registry.get("status") == "error":
            return _prepare_plan_terminal_result(
                status="blocked",
                record=registry_service.registry_load(registry_record_id),
                message=str(
                    source_registry.get("error")
                    or "Source identity was resolved, but Registry synchronization failed."
                ),
                next_operation="registry_sync",
                completed_operations=completed_operations,
                ok=False,
                error_code=str(
                    source_registry.get("error_code") or "REGISTRY_SYNC_FAILED"
                ),
            )
        record = registry_service.registry_load(registry_record_id)
        source_id = str(record.get("source_id", "") or "")

    if not source_id:
        return _prepare_plan_terminal_result(
            status="blocked",
            record=record,
            message=_render_prepare_plan_blocked(
                reason="Registry has no stable SourceId after the import path",
                next_route="source identity repair",
                language=language,
            ),
            next_operation="registry_sync",
            completed_operations=completed_operations,
            ok=False,
            error_code="SOURCE_IDENTITY_MISSING",
        )

    analysis = record.get("source_analysis")
    analysis = analysis if isinstance(analysis, dict) else {}
    if not analysis.get("analyzed_at"):
        analysis_args = connection_runtime._expand_connection_args(
            "analyze_source",
            {"connection_id": registry_record_id},
        )
        analyzed = source_analysis.analyze_source(**analysis_args)
        if analyzed.get("status") != "success":
            return _prepare_plan_terminal_result(
                status="blocked",
                record=registry_service.registry_load(registry_record_id),
                message=str(
                    analyzed.get("message")
                    or analyzed.get("error")
                    or "Controlled source analysis failed."
                ),
                next_operation=(
                    "diagnose_ssh_connection"
                    if method == "ssh"
                    else "source_analysis_recovery"
                ),
                completed_operations=completed_operations,
                ok=False,
                error_code=str(
                    analyzed.get("error_code") or "SOURCE_ANALYSIS_FAILED"
                ),
            )
        completed_operations.append("analyze_source")
        record = registry_service.registry_load(registry_record_id)
        analysis = record.get("source_analysis") or {}
    else:
        completed_operations.append("reuse_source_analysis")

    try:
        source_detail = source_api.get_source_detail(source_id)
        completed_operations.append("get_source_detail")
        system_disk_gb, disks, data_disk_indexes = _resolve_prepare_plan_disk_defaults(
            source_id=source_id,
            analysis=analysis,
            system_disk_gb=system_disk_gb,
            data_disks_gb=disks,
            source=source_detail,
        )
    except Exception as exc:
        message = str(exc)
        return _prepare_plan_terminal_result(
            status="blocked",
            record=record,
            message=_render_prepare_plan_blocked(
                reason=message,
                next_route="get_source_detail",
                language=language,
            ),
            next_operation="get_source_detail",
            completed_operations=completed_operations,
            ok=False,
            error_code=(
                message.split(":", 1)[0]
                if re.match(r"^[A-Z][A-Z0-9_]+:", message)
                else "SOURCE_DISK_CAPACITY_UNAVAILABLE"
            ),
        )

    shrink_assessment = migration_policy._evaluate_shrink_plan(
        source=source_detail,
        target_system_disk_gb=system_disk_gb,
        target_data_disks=[
            {"Index": index, "Size": size}
            for index, size in zip(data_disk_indexes, disks)
        ],
        actual_system_used_gb=analysis.get("actual_system_used_gb"),
        actual_data_used_gb=analysis.get("actual_data_used_gb"),
        usage_is_exact=(
            analysis.get("usage_is_exact", True) is not False
            and analysis.get("analysis_basis") != "source_capacity_upper_bound"
        ),
    )
    completed_operations.append("evaluate_shrink_plan")
    shrink_message = ""
    if shrink_assessment["shrink_required"]:
        shrink_message = _render_shrink_assessment(shrink_assessment, language)
    if shrink_assessment["status"] == "blocked":
        result = _prepare_plan_terminal_result(
            status="blocked",
            record=record,
            message=shrink_message,
            next_operation="collect_missing_information",
            completed_operations=completed_operations,
            ok=False,
            error_code=str(
                next(
                    row["reason_code"]
                    for row in shrink_assessment["disks"]
                    if row["result"] == "blocked"
                )
            ),
        )
        result["shrink_assessment"] = shrink_assessment
        result["required_input"] = shrink_assessment["required_input"]
        return result
    if shrink_assessment["shrink_required"]:
        test_run = "only_test"

    shrink_plan_fingerprint = str(
        shrink_assessment.get("fingerprint") or ""
    )
    current_gate = record.get("cost_gate")
    current_gate = current_gate if isinstance(current_gate, dict) else {}
    if (
        current_gate.get("status") == "estimated"
        and current_gate.get("purpose") == "create_job"
        and isinstance(current_gate.get("message"), str)
        and current_gate.get("message")
        and _pending_creation_gate_matches_prepare_plan(
            current_gate,
            region_id=region_id,
            system_disk_gb=system_disk_gb,
            data_disks_gb=disks,
            net_mode=net_mode,
            vpc_id=vpc_id,
            vswitch_id=vswitch_id,
            test_run=test_run,
            instance_type=instance_type,
            source_region=source_region,
            locked_language=language,
            bandwidth_mbps=bandwidth_mbps,
            shrink_plan_fingerprint=shrink_plan_fingerprint,
        )
    ):
        result = _prepare_plan_terminal_result(
            status="confirmation_required",
            record=record,
            message=migration_costs._with_diagnostic_log_notice(current_gate["message"], language),
            next_operation="wait_for_new_user_confirmation",
            completed_operations=completed_operations,
            ok=True,
            confirmation_purpose="create_job",
            next_step=_prepare_plan_cost_confirmation_next_step(
                registry_record_id=registry_record_id,
                locked_language=language,
                gate=current_gate,
            ),
        )
        result["resolved_creation_parameters"] = (
            migration_policy._resolved_prepare_plan_creation_parameters(
                registry_record_id=registry_record_id,
                source_id=source_id,
                gate=current_gate,
            )
        )
        result["shrink_assessment"] = shrink_assessment
        return result

    estimate_args = {
        "target_region": region_id,
        "system_disk_gb": system_disk_gb,
        "data_disks_gb": disks,
        "data_disk_indexes": data_disk_indexes,
        "actual_data_gb": analysis.get("total_actual_data_gb", 0),
        "source_region": source_region,
        "net_mode": net_mode,
        "vpc_id": vpc_id,
        "vswitch_id": vswitch_id,
        "source_cpu_cores": analysis.get("cpu_cores", 2) or 2,
        "os_type": str(analysis.get("os_type") or record.get("os_type") or "linux"),
        "test_run": test_run,
        "instance_type": instance_type,
        "locked_language": language,
        "registry_record_id": registry_record_id,
        "gate_purpose": "create_job",
        "gate_subject_id": source_id,
    }
    if shrink_plan_fingerprint:
        estimate_args["shrink_plan_fingerprint"] = shrink_plan_fingerprint
    if bandwidth_mbps is not None:
        estimate_args["bandwidth_mbps"] = bandwidth_mbps
    estimate = migration_costs.estimate_cost(**estimate_args)
    if estimate.get("status") != "confirmation_required":
        return _prepare_plan_terminal_result(
            status="blocked",
            record=registry_service.registry_load(registry_record_id),
            message=str(
                estimate.get("message")
                or estimate.get("error")
                or "Cost estimation did not create a confirmation gate."
            ),
            next_operation="estimate_cost",
            completed_operations=completed_operations,
            ok=False,
            error_code=str(
                estimate.get("error_code") or "COST_ESTIMATE_FAILED"
            ),
        )
    completed_operations.append("estimate_cost")
    record = registry_service.registry_load(registry_record_id)
    feasibility = _render_prepare_plan_feasibility(
        record=record,
        analysis=analysis,
        system_disk_gb=system_disk_gb,
        data_disks_gb=disks,
        net_mode=net_mode,
        test_run=test_run,
        language=language,
        bandwidth_mbps=bandwidth_mbps,
    )
    combined_message = "\n\n".join(
        part for part in (feasibility, shrink_message, estimate["message"])
        if part
    )
    gate = dict(record.get("cost_gate") or {})
    gate["message"] = combined_message
    registry_service.registry_upsert(id=registry_record_id, cost_gate=gate)
    record = registry_service.registry_load(registry_record_id)
    result = _prepare_plan_terminal_result(
        status="confirmation_required",
        record=record,
        message=combined_message,
        next_operation="wait_for_new_user_confirmation",
        completed_operations=completed_operations,
        ok=True,
        confirmation_purpose="create_job",
        next_step=_prepare_plan_cost_confirmation_next_step(
            registry_record_id=registry_record_id,
            locked_language=language,
            gate=dict(record.get("cost_gate") or {}),
        ),
    )
    result["cost_confirmation_context"] = estimate.get(
        "cost_confirmation_context", {}
    )
    result["resolved_creation_parameters"] = (
        migration_policy._resolved_prepare_plan_creation_parameters(
            registry_record_id=registry_record_id,
            source_id=source_id,
            gate=dict(record.get("cost_gate") or {}),
        )
    )
    result["shrink_assessment"] = shrink_assessment
    return result
