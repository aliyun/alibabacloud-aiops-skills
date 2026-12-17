"""Migration costs: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, Any
import migration_constants
import display_helpers
import job_queries
import migration_common
import migration_policy
import monitor_views


def _prepare_monitor_formal_cost_confirmation(
    record: Dict[str, Any],
    job_id: str,
    summary: Dict[str, Any],
    language: str,
) -> Dict[str, Any]:
    """Create or reuse the one formal-start cost gate at the test-pass boundary."""
    import registry_service

    record_id = str(record.get("id", "") or "")
    if not record_id:
        return {
            "status": "error",
            "error_code": "FORMAL_COST_REGISTRY_ID_MISSING",
        }
    try:
        latest = registry_service.registry_load(record_id)
    except Exception:
        return {
            "status": "error",
            "error_code": "FORMAL_COST_REGISTRY_LOAD_FAILED",
        }
    gate = latest.get("cost_gate")
    gate = gate if isinstance(gate, dict) else {}
    if (
        gate.get("purpose") == "start_job"
        and gate.get("subject_id") == job_id
        and gate.get("status") in {"estimated", "confirmed"}
        and isinstance(gate.get("message"), str)
        and gate.get("message")
    ):
        resolved_start_parameters = _resolved_formal_start_parameters(
            record_id=record_id,
            job_id=job_id,
            gate=gate,
            language=language,
        )
        return {
            "status": "confirmation_required",
            "message": gate["message"],
            "message_contract": migration_common._terminal_message_contract(
                "persisted_cost_gate.message"
            ),
            "assistant_turn_terminal": True,
            "requires_new_user_message": True,
            "prior_user_confirmation_valid": False,
            "next_operation": "wait_for_new_user_confirmation",
            "next_allowed_operations": [],
            "cost_confirmation_context": {
                "record_id": record_id,
                "purpose": gate.get("purpose", ""),
                "subject_id": gate.get("subject_id", ""),
                "status": gate.get("status", ""),
                "fingerprint_bound": True,
            },
            "resolved_start_parameters": resolved_start_parameters,
            "next_step": _prepare_formal_start_confirmation_next_step(
                registry_record_id=record_id,
                locked_language=language,
            ),
            "reused": True,
        }

    performance = summary.get("performance")
    performance = performance if isinstance(performance, dict) else {}
    inputs = performance.get("cost_estimate_inputs")
    inputs = inputs if isinstance(inputs, dict) else {}
    actual_data_gb = display_helpers._positive_number(inputs.get("actual_data_gb"))
    duration_minutes = display_helpers._positive_number(
        inputs.get("estimated_duration_minutes")
    )
    if (
        performance.get("available") is not True
        or actual_data_gb is None
        or duration_minutes is None
        or inputs.get("duration_estimate_source") != "test_run_report"
    ):
        return {
            "status": "error",
            "error_code": "FORMAL_COST_TEST_RUN_EVIDENCE_INCOMPLETE",
        }

    return estimate_cost(
        actual_data_gb=actual_data_gb,
        estimated_duration_minutes=duration_minutes,
        duration_estimate_source="test_run_report",
        locked_language=language,
        registry_record_id=record_id,
        gate_purpose="start_job",
        gate_subject_id=job_id,
    )


def _resolved_formal_start_parameters(
    *,
    record_id: str,
    job_id: str,
    gate: Dict[str, Any],
    language: str,
) -> Dict[str, Any]:
    """Return exact Agent-visible start args without exposing the gate digest."""
    parameters = gate.get("parameters")
    parameters = parameters if isinstance(parameters, dict) else {}
    region_id = str(parameters.get("target_region", "") or "")
    if not record_id or not job_id or not region_id:
        raise ValueError(
            "FORMAL_COST_CONTEXT_REQUIRED: 正式迁移费用门禁缺少精确启动参数。"
        )
    return {
        "job_id": job_id,
        "region_id": region_id,
        "registry_record_id": record_id,
        "locked_language": migration_common._validate_monitor_language(language),
    }


def _prepare_formal_start_confirmation_next_step(
    *,
    registry_record_id: str,
    locked_language: str,
) -> Dict[str, Any]:
    """Return the minimal deferred Stage 4 command after start confirmation."""
    language = migration_common._validate_monitor_language(locked_language)
    confirmation_phrase = "confirm start" if language == "en-US" else "确认启动"
    required_input = {
        "confirmation_text": {
            "source": "exact_latest_user_message",
            "accepted_values": [confirmation_phrase],
        }
    }
    return {
        "kind": "user_input",
        "name": "confirm_formal_migration",
        "required_input": required_input,
        "reason_code": "FORMAL_START_CONFIRMATION_REQUIRED",
        "continuations": {
            "confirmed": {
                "accepted_user_replies": [confirmation_phrase],
                "next_step": {
                    "kind": "command",
                    "name": "start_job_from_confirmed_plan",
                    "tool": "start_job_from_confirmed_plan",
                    "launcher": "smc",
                    "arguments": {
                        "registry_record_id": registry_record_id,
                        "locked_language": language,
                    },
                    "required_input": required_input,
                },
            }
        },
    }


def _build_formal_migration_confirmation(
    cost_message: str,
    parameters: Dict[str, Any],
    record: Dict[str, Any],
    job_id: str,
) -> str:
    """Build the exact three-part formal migration confirmation gate."""
    locked_language = str(parameters.get("locked_language", "zh-CN") or "zh-CN")
    if locked_language not in {"zh-CN", "en-US"}:
        raise ValueError("locked_language must be zh-CN or en-US")
    performance = record.get("test_run_performance")
    performance = performance if isinstance(performance, dict) else {}
    issue_section = monitor_views._render_test_run_issue_section(
        job_queries._test_run_evidence_from_performance(performance),
        locked_language,
    )
    metrics = performance.get("metrics")
    metrics = metrics if isinstance(metrics, dict) else {}
    estimate = performance.get("estimate")
    estimate = estimate if isinstance(estimate, dict) else {}
    iperf = metrics.get("iperf_mib_per_second")
    duration = parameters.get("estimated_duration_minutes")
    if duration is None:
        duration = estimate.get("estimated_total_minutes")
    missing_text = "Not captured" if locked_language == "en-US" else "未获取"
    source_id = str(record.get("source_id", "") or missing_text)
    source_name = str(record.get("source_name", "") or missing_text)
    data_disks = parameters.get("data_disks_gb")
    data_disks = data_disks if isinstance(data_disks, list) else []
    data_summary = (
        ("None" if locked_language == "en-US" else "无")
        if not data_disks
        else (", " if locked_language == "en-US" else "、").join(
            f"{size:g} GB" for size in data_disks
        )
    )
    net_mode = parameters.get("net_mode", 0)
    network_mode = (
        ("Private VPC" if net_mode == 2 else "Public network")
        if locked_language == "en-US"
        else ("私网 VPC" if net_mode == 2 else "公网")
    )
    benchmark = (
        f"{iperf:g} MiB/s" if isinstance(iperf, (int, float)) else missing_text
    )
    duration_text = (
        f"{duration:g} {'minutes' if locked_language == 'en-US' else '分钟'}"
        if isinstance(duration, (int, float))
        else missing_text
    )
    if locked_language == "en-US":
        message = "\n".join([
            "### Formal Migration Start Confirmation",
            "",
            "| Item | Details |",
            "|---|---|",
            f"| Job ID | {job_id} |",
            f"| Migration source | {source_id} ({source_name}) |",
            "| Current status | Ready (test run passed; awaiting formal migration) |",
            f"| Target region | {parameters.get('target_region', missing_text)} |",
            "| Target type | ECS image (Image) |",
            (
                f"| System / data disks | System disk "
                f"{parameters.get('system_disk_gb', missing_text)} GB; "
                f"data disks {data_summary} |"
            ),
            f"| Network mode | {network_mode} |",
            f"| Test-run network benchmark | {benchmark} |",
            f"| Estimated total test-run duration | {duration_text} |",
            "",
            cost_message,
            "",
            (
                f"**Target region**: This migration job is already bound to "
                f"`{parameters.get('target_region', missing_text)}` and formal migration "
                "cannot switch it; a different destination requires a new job."
            ),
            (
                "**Bandwidth reminder**: Iperf is a test-run benchmark, not the actual "
                "average speed. Formal migration consumes source outbound bandwidth; "
                "avoid business peak hours."
            ),
            (
                "**Source stability**: Avoid heavy writes, software reinstallation, or "
                "partition changes during migration. Stop database services or enable "
                "maintenance mode, and pause writes for large-file applications."
            ),
            "",
            (
                "Reply explicitly with \"confirm start\" before I start the "
                "formal migration; \"okay/got it\" does not count as confirmation."
            ),
        ])
        return f"{issue_section}\n\n{message}" if issue_section else message
    message = "\n".join([
        "### 正式迁移启动确认",
        "",
        "| 项目 | 内容 |",
        "|---|---|",
        f"| 任务 ID | {job_id} |",
        f"| 迁移源 | {source_id}（{source_name}） |",
        "| 当前状态 | Ready（演练通过，等待正式迁移） |",
        f"| 目标地域 | {parameters.get('target_region', '未获取')} |",
        "| 目标类型 | ECS 镜像（Image） |",
        (
            f"| 系统盘 / 数据盘 | 系统盘 "
            f"{parameters.get('system_disk_gb', '未获取')} GB；"
            f"数据盘 {data_summary} |"
        ),
        f"| 网络模式 | {network_mode} |",
        f"| 演练网络基准 | {benchmark} |",
        f"| 演练预计总时长 | {duration_text} |",
        "",
        cost_message,
        "",
        (
            f"**目标地域**：当前迁移任务已绑定 "
            f"`{parameters.get('target_region', '未获取')}`，正式迁移不能切换地域；"
            "如需更换目标地域，必须新建迁移任务。"
        ),
        (
            "**带宽提醒**: Iperf 是演练基准而非实际平均速度；正式迁移会占用"
            "源端出口带宽，建议避开业务高峰。"
        ),
        (
            "**源端稳定性**: 迁移期间避免大量写入、重装软件或调整分区；"
            "数据库应用建议停止服务或启用维护模式，大文件应用建议暂停写入。"
        ),
        "",
        (
            "请明确回复“确认启动”，确认后我才会启动正式迁移；"
            "“好的/嗯/知道了”不算确认。"
        ),
    ])
    return f"{issue_section}\n\n{message}" if issue_section else message


def _with_diagnostic_log_notice(message: str, language: str) -> str:
    """Also cover pending creation estimates saved before the notice was added."""
    notice = (
        "By default, creating the job enables uploads of source diagnostic logs to SMC for troubleshooting."
        if language == "en-US"
        else "创建任务时默认开启源服务器诊断日志上报，日志将上传至阿里云 SMC 用于故障排查。"
    )
    if notice in message:
        return message
    return f"{notice}\n\n{message}"


def _build_creation_cost_confirmation(
    cost_message: str,
    locked_language: str,
    test_run: str,
) -> str:
    """Append the exact create-job authorization sentence to code-owned cost output."""
    authorization = migration_policy._formal_migration_authorization(test_run)
    if (
        authorization == migration_constants._FORMAL_MIGRATION_AUTHORIZED_AFTER_TEST
        and locked_language == "en-US"
    ):
        confirmation = (
            "Reply exactly with \"confirm cost and authorize automatic formal "
            "migration after test run\" before I create the test-run job. If the "
            "test run passes, SMC will automatically start formal migration without "
            "a separate Stage 4 start confirmation."
        )
    elif authorization == migration_constants._FORMAL_MIGRATION_AUTHORIZED_AFTER_TEST:
        confirmation = (
            "请准确回复“确认费用并授权演练通过后自动正式迁移”，我才会创建迁移演练任务。"
            "演练通过后，SMC 将自动启动正式迁移，不再经过 Stage 4 的另一次启动确认。"
        )
    elif locked_language == "en-US":
        confirmation = (
            "Reply explicitly with \"confirm cost\" before I "
            "create the migration test-run job; \"okay/got it\" does not count "
            "as confirmation."
        )
    else:
        confirmation = (
            "请明确回复“确认费用”，我才会创建迁移演练任务；"
            "“好的/嗯/知道了”不算确认。"
        )
    return f"{cost_message.rstrip()}\n\n{_with_diagnostic_log_notice(confirmation, locked_language)}"


_FORMAL_COST_CREATION_PARAMETERS = (
    "target_region",
    "system_disk_gb",
    "data_disks_gb",
    "net_mode",
    "vpc_id",
    "vswitch_id",
    "instance_type",
    "source_region",
    "os_type",
    "test_run",
)


def _hydrate_formal_cost_parameters(
    normalized: Dict[str, Any],
    record: Dict[str, Any],
    job_id: str,
) -> None:
    """Bind a formal-start estimate to the job's consumed creation estimate."""
    if str(record.get("job_id", "") or "") != job_id:
        raise ValueError(
            "FORMAL_COST_JOB_MISMATCH: gate_subject_id 与 Registry 任务不一致。"
        )
    creation_gate = record.get("cost_gate")
    creation_gate = creation_gate if isinstance(creation_gate, dict) else {}
    creation_parameters = creation_gate.get("parameters")
    creation_parameters = (
        creation_parameters if isinstance(creation_parameters, dict) else {}
    )
    consumed_creation_context = (
        creation_gate.get("purpose") == "create_job"
        and creation_gate.get("status") == "consumed"
        and bool(creation_parameters)
    )
    recoverable_invalidated_formal_context = (
        creation_gate.get("purpose") == "start_job"
        and creation_gate.get("status") == "invalidated"
        and creation_gate.get("subject_id") == job_id
        and record.get("stage") == 4
        and record.get("stage_state") == "blocked"
        and record.get("status") == "ready"
        and 3 in (record.get("completed_stages") or [])
        and str(record.get("region_id", "") or "").strip()
        == str(creation_parameters.get("target_region", "") or "").strip()
        and creation_parameters.get("test_run") == "only_test"
        and bool(creation_parameters)
    )
    if not (
        consumed_creation_context or recoverable_invalidated_formal_context
    ):
        raise ValueError(
            "FORMAL_COST_CONTEXT_REQUIRED: 正式迁移估价缺少已消费的创建费用上下文；"
            "禁止使用默认磁盘或网络参数估价。"
        )
    required = {
        "target_region",
        "system_disk_gb",
        "data_disks_gb",
        "net_mode",
        "vpc_id",
        "vswitch_id",
        "instance_type",
        "test_run",
    }
    missing = sorted(required - creation_parameters.keys())
    if missing:
        raise ValueError(
            "FORMAL_COST_CONTEXT_INCOMPLETE: 创建费用上下文缺少参数 "
            + ", ".join(missing)
            + "；请先修复 Registry，禁止回落到估价默认值。"
        )
    for key in _FORMAL_COST_CREATION_PARAMETERS:
        if key not in creation_parameters:
            continue
        canonical_value = creation_parameters[key]
        if key in normalized and normalized[key] != canonical_value:
            raise ValueError(
                f"FORMAL_COST_PARAMETER_MISMATCH: 参数 {key} 与已创建任务不一致。"
            )
        normalized[key] = canonical_value


def _validate_creation_cost_subject(
    record: Dict[str, Any],
    source_id: str,
) -> None:
    """Bind a creation estimate to the exact Registry migration source."""
    bound_source_id = str(record.get("source_id", "") or "")
    if not bound_source_id:
        raise ValueError(
            "CREATION_COST_SOURCE_REQUIRED: Registry 尚未绑定迁移源；"
            "禁止生成创建任务费用确认。"
        )
    if source_id != bound_source_id:
        raise ValueError(
            "CREATION_COST_SOURCE_MISMATCH: gate_subject_id 与 Registry 迁移源不一致。"
        )


def estimate_cost(**kwargs) -> dict:
    """通过 smc_ops 入口执行动态费用估算。

    source_region 仅接受调用方明确提供的源端基础设施地域。不得用当前
    SMCClaw 主机元数据自动补齐，因为远程迁移时两者不是同一台机器。
    """
    registry_record_id = str(kwargs.pop("registry_record_id", "") or "")
    gate_purpose = str(kwargs.pop("gate_purpose", "create_job") or "create_job")
    gate_subject_id = str(kwargs.pop("gate_subject_id", "") or "")
    if registry_record_id and not gate_subject_id:
        return {
            "status": "error",
            "error_code": "COST_GATE_SUBJECT_REQUIRED",
            "error": "Guided Migration 费用估算必须提供 gate_subject_id。",
        }
    alias_map = {
        "region": "target_region",
        "system_disk": "system_disk_gb",
        "actual_data": "actual_data_gb",
        "cpu_cores": "source_cpu_cores",
    }
    normalized = dict(kwargs)
    for alias, target in alias_map.items():
        if alias in normalized and target not in normalized:
            normalized[target] = normalized.pop(alias)
    data_disk_indexes = normalized.pop("data_disk_indexes", None)
    shrink_plan_fingerprint = str(
        normalized.pop("shrink_plan_fingerprint", "") or ""
    )
    if shrink_plan_fingerprint and not re.fullmatch(
        r"[0-9a-f]{64}", shrink_plan_fingerprint
    ):
        return {
            "status": "error",
            "error_code": "SHRINK_PLAN_FINGERPRINT_INVALID",
            "error": "费用估算失败: shrink_plan_fingerprint 必须是小写 SHA-256。",
        }
    record_before_gate = None
    try:
        if gate_purpose == "start_job" and registry_record_id:
            import registry_service

            record_before_gate = registry_service.registry_load(registry_record_id)
            _hydrate_formal_cost_parameters(
                normalized,
                record_before_gate,
                gate_subject_id,
            )
        elif gate_purpose == "create_job" and registry_record_id:
            import registry_service

            record_before_gate = registry_service.registry_load(registry_record_id)
            _validate_creation_cost_subject(
                record_before_gate,
                gate_subject_id,
            )
    except Exception as e:
        message = str(e)
        error_code = (
            message.split(":", 1)[0]
            if re.match(r"^[A-Z][A-Z0-9_]+:", message)
            else "COST_ESTIMATE_FAILED"
        )
        return {
            "status": "error",
            "error_code": error_code,
            "error": f"费用估算失败: {message}",
        }

    normalized.setdefault("data_disks_gb", [])
    normalized.setdefault("net_mode", 0)
    normalized.setdefault("vpc_id", "")
    normalized.setdefault("vswitch_id", "")
    normalized.setdefault("test_run", "only_test")
    normalized.setdefault("instance_type", "")
    normalized.setdefault("locked_language", "zh-CN")
    try:
        normalized["test_run"] = migration_policy._resolve_test_run_mode(
            normalized["test_run"],
            False,
        )
    except ValueError as exc:
        return {
            "status": "error",
            "error_code": "TEST_RUN_MODE_INVALID",
            "error": f"费用估算失败: {exc}",
        }

    if data_disk_indexes is not None:
        if (
            not isinstance(data_disk_indexes, list)
            or len(data_disk_indexes) != len(normalized["data_disks_gb"])
            or any(
                not isinstance(index, int)
                or isinstance(index, bool)
                or index < 1
                for index in data_disk_indexes
            )
            or len(set(data_disk_indexes)) != len(data_disk_indexes)
        ):
            return {
                "status": "error",
                "error_code": "DATA_DISK_INDEXES_INVALID",
                "error": "费用估算失败: 数据盘 Index 必须是与容量数组等长的唯一正整数数组。",
            }
    persisted_parameters = dict(normalized)
    persisted_parameters["formal_migration_authorization"] = (
        migration_policy._formal_migration_authorization(normalized["test_run"])
    )
    if data_disk_indexes is not None:
        persisted_parameters["data_disk_indexes"] = list(data_disk_indexes)
    if shrink_plan_fingerprint:
        persisted_parameters["shrink_plan_fingerprint"] = (
            shrink_plan_fingerprint
        )

    try:
        migration_policy._validate_network_parameters(
            normalized["net_mode"],
            normalized["vpc_id"],
            normalized["vswitch_id"],
        )
        import importlib.util
        module_path = Path(__file__).resolve().parent / "estimate_cost.py"
        spec = importlib.util.spec_from_file_location("smc_estimate_cost", module_path)
        if spec is None or spec.loader is None:
            return {"status": "error", "error": f"无法加载费用估算脚本: {module_path}"}
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        result = module.estimate_cost(**normalized)
        if registry_record_id:
            import registry_service

            cost_message = str(result.get("message", ""))
            if gate_purpose == "start_job":
                if record_before_gate is None:
                    raise RuntimeError(
                        "FORMAL_COST_CONTEXT_REQUIRED: 未加载正式迁移费用上下文。"
                    )
                result["cost_message"] = cost_message
                result["message"] = _build_formal_migration_confirmation(
                    cost_message,
                    normalized,
                    record_before_gate,
                    gate_subject_id,
                )
            elif gate_purpose == "create_job":
                result["cost_message"] = cost_message
                result["message"] = _build_creation_cost_confirmation(
                    cost_message,
                    str(normalized.get("locked_language", "zh-CN")),
                    str(normalized.get("test_run", "only_test")),
                )
            record = registry_service.registry_record_cost_estimate(
                id=registry_record_id,
                parameters=persisted_parameters,
                message=str(result.get("message", "")),
                purpose=gate_purpose,
                subject_id=gate_subject_id,
            )
            gate = record["cost_gate"]
            result["cost_confirmation_context"] = {
                "record_id": registry_record_id,
                "purpose": gate["purpose"],
                "subject_id": gate["subject_id"],
                "status": gate["status"],
            }
            if gate_purpose == "start_job":
                result["cost_confirmation_context"]["fingerprint_bound"] = True
                result["resolved_start_parameters"] = (
                    _resolved_formal_start_parameters(
                        record_id=registry_record_id,
                        job_id=gate_subject_id,
                        gate=gate,
                        language=str(normalized.get("locked_language", "zh-CN")),
                    )
                )
                result["next_step"] = (
                    _prepare_formal_start_confirmation_next_step(
                        registry_record_id=registry_record_id,
                        locked_language=str(
                            normalized.get("locked_language", "zh-CN")
                        ),
                    )
                )
            else:
                result["cost_confirmation_context"]["fingerprint"] = gate[
                    "fingerprint"
                ]
                result["cost_confirmation_context"][
                    "formal_migration_authorization"
                ] = persisted_parameters["formal_migration_authorization"]
            result["Registry"] = {
                "status": "synced",
                "record_id": record.get("id", ""),
                "updated_at": record.get("updated_at", ""),
            }
            # A guided estimate has exactly one user-facing authority.  The
            # standalone estimator's summary/details are intentionally removed
            # here so an agent cannot use them to reconstruct or supplement the
            # persisted confirmation message.
            result.pop("cost_message", None)
            result.pop("summary", None)
            result.pop("details", None)
            result["message_contract"] = migration_common._terminal_message_contract(
                "estimate_cost.message"
            )
        result["workflow_stage"] = 2 if gate_purpose == "create_job" else 4
        if registry_record_id:
            # A successful estimate is not a successful confirmation.  Make the
            # conversational boundary machine-readable so an earlier user
            # approval cannot be reused for this newly-created cost gate.
            result["confirmation_required"] = True
            result["confirmation_status"] = "pending"
            result["assistant_turn_terminal"] = True
            result["requires_new_user_message"] = True
            result["prior_user_confirmation_valid"] = False
            result["checkpoint_required"] = False
            result["checkpoint_blocked_until_confirmation"] = True
            result["next_operation"] = "wait_for_new_user_confirmation"
            result["next_allowed_operations"] = []
            result["status"] = "confirmation_required"
        else:
            result["checkpoint_required"] = False
            result["next_operation"] = "present_cost_message"
            result["next_allowed_operations"] = []
            result["status"] = "success"
        return result
    except TypeError as e:
        return {"status": "error", "error": f"费用估算参数错误: {e}"}
    except Exception as e:
        message = str(e)
        error_code = (
            message.split(":", 1)[0]
            if re.match(r"^[A-Z][A-Z0-9_]+:", message)
            else "COST_ESTIMATE_FAILED"
        )
        return {
            "status": "error",
            "error_code": error_code,
            "error": f"费用估算失败: {message}",
        }
