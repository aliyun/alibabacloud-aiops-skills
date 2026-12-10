"""Migration policy: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import re
import json
import math
import hashlib
from typing import Optional, Dict, Any, List, Tuple
import migration_constants
import registry_bridge


def _valid_disk_number(value: Any, *, allow_zero: bool = False) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
        and (value >= 0 if allow_zero else value > 0)
    )


def _shrink_partition_override(
    parts: Any,
    target_size_gb: float,
) -> Tuple[Optional[List[Dict[str, Any]]], str]:
    """Return one representable partition override or a stable blocking reason."""
    if not parts:
        return None, ""
    if not isinstance(parts, list) or len(parts) != 1 or not isinstance(parts[0], dict):
        return None, "SHRINK_PARTITION_LAYOUT_UNSUPPORTED"
    part = parts[0]
    if part.get("CanBlock", False):
        return None, "SHRINK_BLOCK_COPY_UNSUPPORTED"
    size_bytes = part.get("SizeBytes")
    if not _valid_disk_number(size_bytes):
        return None, "SHRINK_PARTITION_LAYOUT_UNSUPPORTED"
    if target_size_gb <= 1:
        return None, "SHRINK_TARGET_TOO_SMALL"
    return ([{
        "size_bytes": int((float(target_size_gb) - 1) * (1024 ** 3)),
        "block": False,
        "path": str(part.get("Path", "") or ""),
    }], "")


def _evaluate_shrink_plan(
    *,
    source: Dict[str, Any],
    target_system_disk_gb: int,
    target_data_disks: Optional[List[Dict[str, Any]]],
    actual_system_used_gb: Optional[float],
    actual_data_used_gb: Optional[Dict[str, float]],
    usage_is_exact: bool = True,
) -> Dict[str, Any]:
    """Evaluate every target disk by stable Index without changing workflow state."""
    if not _valid_disk_number(target_system_disk_gb):
        raise ValueError("SYSTEM_DISK_SIZE_INVALID: 目标系统盘必须是正数。")
    source_system_size = source.get("SystemDiskSize")
    if not _valid_disk_number(source_system_size):
        raise ValueError("SOURCE_DISK_CAPACITY_UNAVAILABLE: 源系统盘容量无效。")
    normalized_usage = registry_bridge._normalize_actual_data_used_gb(actual_data_used_gb) or {}

    source_data: Dict[int, Dict[str, Any]] = {}
    for position, disk in enumerate(source.get("DataDisks") or [], start=1):
        if not isinstance(disk, dict):
            raise ValueError("SOURCE_DISK_CAPACITY_UNAVAILABLE: 源数据盘结构无效。")
        index = disk.get("Index", position)
        size = disk.get("Size")
        if (
            not isinstance(index, int)
            or isinstance(index, bool)
            or index < 1
            or index in source_data
            or not _valid_disk_number(size)
        ):
            raise ValueError("SOURCE_DISK_CAPACITY_UNAVAILABLE: 源数据盘 Index 或容量无效。")
        source_data[index] = disk

    explicit_data_plan = target_data_disks is not None
    normalized_targets: Dict[int, Dict[str, Any]] = {}
    for position, disk in enumerate(target_data_disks or [], start=1):
        if not isinstance(disk, dict):
            raise ValueError("DATA_DISK_PLAN_INVALID: data_disks 必须是对象数组。")
        index = disk.get("Index", position)
        size = disk.get("Size")
        if (
            not isinstance(index, int)
            or isinstance(index, bool)
            or index < 1
            or index in normalized_targets
            or not _valid_disk_number(size)
        ):
            raise ValueError("DATA_DISK_PLAN_INVALID: 数据盘 Index 必须唯一且容量必须为正数。")
        normalized_targets[index] = dict(disk)
    if not explicit_data_plan:
        normalized_targets = {}
        for index, disk in source_data.items():
            target = {"Index": index, "Size": disk["Size"]}
            parts = disk.get("Parts") or []
            if parts:
                target["Part"] = [
                    {
                        "size_bytes": part.get("SizeBytes"),
                        "block": part.get("CanBlock", True),
                        "path": part.get("Path", ""),
                    }
                    for part in parts
                ]
            normalized_targets[index] = target

    rows: List[Dict[str, Any]] = []
    required_input: List[Dict[str, Any]] = []

    def evaluate_disk(
        *,
        disk_kind: str,
        disk_index: int,
        source_size: float,
        target_size: float,
        actual_used: Optional[float],
        parts: Any,
    ) -> Tuple[Dict[str, Any], Optional[List[Dict[str, Any]]]]:
        shrinking = float(target_size) < float(source_size)
        row: Dict[str, Any] = {
            "disk_kind": disk_kind,
            "disk_index": disk_index,
            "source_size_gb": source_size,
            "target_size_gb": target_size,
            "shrinking": shrinking,
            "actual_used_gb": actual_used,
            "minimum_safe_size_gb": None,
            "result": "not_shrinking",
            "reason_code": "SHRINK_NOT_REQUIRED",
        }
        if not shrinking:
            return row, None
        if not usage_is_exact or not _valid_disk_number(actual_used, allow_zero=True):
            row.update(result="blocked", reason_code="SHRINK_USAGE_EVIDENCE_REQUIRED")
            required_input.append({
                "field": (
                    "actual_system_used_gb"
                    if disk_kind == "system"
                    else f"actual_data_used_gb.{disk_index}"
                ),
                "disk_index": disk_index,
            })
            return row, None
        minimum = int(math.ceil(float(actual_used) + 1))
        row["minimum_safe_size_gb"] = minimum
        if float(target_size) < minimum:
            row.update(result="blocked", reason_code="SHRINK_TARGET_TOO_SMALL")
            required_input.append({
                "field": (
                    "system_disk_gb"
                    if disk_kind == "system"
                    else f"data_disks_gb.{disk_index}"
                ),
                "disk_index": disk_index,
                "minimum_gb": minimum,
            })
            return row, None
        override, reason = _shrink_partition_override(parts, target_size)
        if reason:
            row.update(result="blocked", reason_code=reason)
            return row, None
        row.update(result="eligible", reason_code="SHRINK_ELIGIBLE")
        return row, override

    system_row, system_override = evaluate_disk(
        disk_kind="system",
        disk_index=0,
        source_size=source_system_size,
        target_size=target_system_disk_gb,
        actual_used=actual_system_used_gb,
        parts=(source.get("SystemDisk") or {}).get("Parts", []),
    )
    rows.append(system_row)

    data_overrides: Dict[int, List[Dict[str, Any]]] = {}
    for index in sorted(source_data):
        source_disk = source_data[index]
        target = normalized_targets.get(index)
        if target is None:
            rows.append({
                "disk_kind": "data",
                "disk_index": index,
                "source_size_gb": source_disk["Size"],
                "target_size_gb": None,
                "shrinking": True,
                "actual_used_gb": normalized_usage.get(str(index)),
                "minimum_safe_size_gb": None,
                "result": "blocked",
                "reason_code": "TARGET_DATA_DISK_MISSING",
            })
            required_input.append({
                "field": f"data_disks_gb.{index}",
                "disk_index": index,
                "minimum_gb": source_disk["Size"],
            })
            continue
        row, override = evaluate_disk(
            disk_kind="data",
            disk_index=index,
            source_size=source_disk["Size"],
            target_size=target["Size"],
            actual_used=normalized_usage.get(str(index)),
            parts=source_disk.get("Parts", []),
        )
        rows.append(row)
        if override is not None:
            data_overrides[index] = override

    for index in sorted(set(normalized_targets) - set(source_data)):
        target = normalized_targets[index]
        rows.append({
            "disk_kind": "data",
            "disk_index": index,
            "source_size_gb": None,
            "target_size_gb": target["Size"],
            "shrinking": False,
            "actual_used_gb": None,
            "minimum_safe_size_gb": None,
            "result": "blocked",
            "reason_code": "TARGET_DATA_DISK_UNKNOWN",
        })

    shrinking_rows = [row for row in rows if row["shrinking"]]
    blocked_rows = [row for row in rows if row["result"] == "blocked"]
    status = (
        "blocked" if blocked_rows
        else "eligible" if shrinking_rows
        else "not_required"
    )
    normalized_data = [normalized_targets[index] for index in sorted(normalized_targets)]
    for disk in normalized_data:
        if disk["Index"] in data_overrides:
            disk["Part"] = data_overrides[disk["Index"]]

    fingerprint = ""
    if shrinking_rows:
        fingerprint_payload = {
            "source_id": source.get("SourceId", ""),
            "rows": rows,
            "system_partition_override": system_override,
            "data_partition_overrides": data_overrides,
            "required_test_run": "only_test",
        }
        fingerprint = hashlib.sha256(
            json.dumps(
                fingerprint_payload,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        ).hexdigest()
    return {
        "status": status,
        "shrink_required": bool(shrinking_rows),
        "required_test_run": "only_test" if shrinking_rows else None,
        "postcondition": "all_shrinking_disks_eligible",
        "disks": rows,
        "required_input": required_input,
        "system_disk_part": system_override,
        "data_disks": normalized_data,
        "fingerprint": fingerprint,
    }


def _check_and_handle_shrink(source: dict, target_disk_size: int,
                              data_disks: Optional[list] = None,
                              actual_system_used_gb: Optional[int] = None,
                              actual_data_used_gb: Optional[dict] = None):
    """Compatibility wrapper around the shared Stage 2/3 shrink evaluator."""
    assessment = _evaluate_shrink_plan(
        source=source,
        target_system_disk_gb=target_disk_size,
        target_data_disks=data_disks,
        actual_system_used_gb=actual_system_used_gb,
        actual_data_used_gb=actual_data_used_gb,
        usage_is_exact=True,
    )
    if assessment["status"] == "blocked":
        first = next(
            row for row in assessment["disks"] if row["result"] == "blocked"
        )
        if first["reason_code"] == "SHRINK_TARGET_TOO_SMALL":
            raise ValueError(
                "缩容失败：目标磁盘容量小于实际使用量加 1GB 缓冲；"
                f"建议至少 {first['minimum_safe_size_gb']}GB。"
            )
        if first["reason_code"] == "SHRINK_USAGE_EVIDENCE_REQUIRED":
            field = (
                "actual_system_used_gb"
                if first["disk_kind"] == "system"
                else f"actual_data_used_gb.{first['disk_index']}"
            )
            raise ValueError(
                f"SHRINK_USAGE_EVIDENCE_REQUIRED: 缩容场景必须提供 {field}。"
            )
        raise ValueError(
            f"{first['reason_code']}: 缩容计划缺少可验证的实际用量或分区结构。"
        )
    warnings = [
        (
            f"缩容检测到：{row['disk_kind']}盘 {row['disk_index']} "
            f"{row['source_size_gb']}GB → {row['target_size_gb']}GB，"
            f"最小安全容量 {row['minimum_safe_size_gb']}GB"
        )
        for row in assessment["disks"]
        if row["result"] == "eligible"
    ]
    return target_disk_size, assessment["data_disks"], warnings


_FORMAL_MIGRATION_NOT_AUTHORIZED = "not_authorized"


def _formal_migration_authorization(test_run: str) -> str:
    """Bind automatic formal migration authority to the selected test-run mode."""
    if test_run == "only_test":
        return _FORMAL_MIGRATION_NOT_AUTHORIZED
    if test_run == "auto_running":
        return migration_constants._FORMAL_MIGRATION_AUTHORIZED_AFTER_TEST
    raise ValueError("test_run 仅支持 only_test 或 auto_running。")


def _resolve_test_run_mode(test_run: str, test_only: bool) -> str:
    """Resolve the compatibility flag into one validated, fail-safe mode."""
    if not isinstance(test_only, bool):
        raise ValueError("test_only 必须是布尔值。")
    if test_only:
        return "only_test"
    if not isinstance(test_run, str) or test_run not in {
        "only_test",
        "auto_running",
    }:
        raise ValueError(
            "test_run 仅支持 only_test 或 auto_running；"
            "省略时使用安全默认值 only_test。"
        )
    return test_run


def _validate_net_mode(net_mode: int) -> None:
    """Reject undocumented transfer modes before any API or source lookup."""
    if isinstance(net_mode, bool) or net_mode not in {0, 2}:
        raise ValueError("net_mode 仅支持 0（公网）或 2（私网 VPC）。")


def _validate_network_parameters(
    net_mode: int,
    vpc_id: Optional[str],
    vswitch_id: Optional[str],
) -> None:
    """Validate the complete transfer-network contract before any API call."""
    _validate_net_mode(net_mode)
    for field_name, value, pattern in (
        ("vpc_id", vpc_id, r"vpc-[a-zA-Z0-9]+"),
        ("vswitch_id", vswitch_id, r"vsw-[a-zA-Z0-9]+"),
    ):
        if value in (None, ""):
            continue
        if (
            not isinstance(value, str)
            or value != value.strip()
            or not re.fullmatch(pattern, value)
        ):
            raise ValueError(
                f"{field_name} 格式无效；必须使用目标地域中有效的阿里云资源 ID。"
            )
    if net_mode == 2 and (not vpc_id or not vswitch_id):
        raise ValueError(
            "PRIVATE_NETWORK_PARAMETERS_REQUIRED: net_mode=2 必须同时提供目标地域的 "
            "vpc_id 和 vswitch_id；缺少任一参数时请保持默认公网 net_mode=0。"
        )
    if net_mode == 0 and (vpc_id or vswitch_id):
        raise ValueError(
            "PUBLIC_NETWORK_PARAMETER_CONFLICT: net_mode=0 禁止携带 vpc_id 或 "
            "vswitch_id；请移除私网参数后重新估价。"
        )


def _resolved_prepare_plan_creation_parameters(
    *,
    registry_record_id: str,
    source_id: str,
    gate: Dict[str, Any],
) -> Dict[str, Any]:
    """Return the exact non-sensitive Stage 3 parameters bound by the cost gate."""
    parameters = gate.get("parameters")
    if not isinstance(parameters, dict):
        raise ValueError("COST_GATE_PARAMETERS_MISSING: 费用门禁缺少创建参数。")
    system_disk = parameters.get("system_disk_gb")
    data_disks = parameters.get("data_disks_gb")
    data_disk_indexes = parameters.get("data_disk_indexes")
    region_id = parameters.get("target_region")
    if (
        not isinstance(system_disk, int)
        or isinstance(system_disk, bool)
        or system_disk <= 0
        or not isinstance(data_disks, list)
        or not isinstance(region_id, str)
        or not region_id
    ):
        raise ValueError("COST_GATE_PARAMETERS_INVALID: 费用门禁创建参数不完整。")
    if data_disk_indexes is None:
        # Compatibility for cost gates created before Index was persisted.
        data_disk_indexes = list(range(1, len(data_disks) + 1))
    if (
        not isinstance(data_disk_indexes, list)
        or len(data_disk_indexes) != len(data_disks)
        or any(
            not isinstance(index, int)
            or isinstance(index, bool)
            or index < 1
            for index in data_disk_indexes
        )
        or len(set(data_disk_indexes)) != len(data_disk_indexes)
    ):
        raise ValueError("COST_GATE_PARAMETERS_INVALID: 数据盘 Index 与容量计划不一致。")
    return {
        "source_id": source_id,
        "region_id": region_id,
        "system_disk_size": system_disk,
        "data_disks": [
            {"Index": index, "Size": size}
            for index, size in zip(data_disk_indexes, data_disks)
        ],
        "auto_fill_data_disks": False,
        "net_mode": parameters.get("net_mode", 0),
        "vpc_id": parameters.get("vpc_id", ""),
        "vswitch_id": parameters.get("vswitch_id", ""),
        "instance_type": parameters.get("instance_type", ""),
        "test_run": parameters.get("test_run", "only_test"),
        "registry_record_id": registry_record_id,
        "cost_confirmation_fingerprint": str(gate.get("fingerprint", "")),
        **(
            {"shrink_plan_fingerprint": parameters["shrink_plan_fingerprint"]}
            if parameters.get("shrink_plan_fingerprint")
            else {}
        ),
        "locked_language": parameters.get("locked_language", "zh-CN"),
        **(
            {
                "replication_parameters": {
                    "bandwidth_limit": parameters["bandwidth_mbps"]
                }
            }
            if "bandwidth_mbps" in parameters
            else {}
        ),
    }
