"""Migration diagnosis: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Optional, Dict, Any, List
import runtime_logging
import display_helpers
import job_queries
import migration_common
import connection_runtime
import client_logs
import client_operations
import faq_operations


def _diagnosis_report_signals(reports_result: Optional[Dict[str, Any]]) -> List[str]:
    signals: List[str] = []
    if not isinstance(reports_result, dict):
        return signals
    for report in reports_result.get("TestRunReports") or []:
        if not isinstance(report, dict):
            continue
        for key in ("TestResult", "ProcessStatus", "ProcessBizStatus"):
            if report.get(key):
                signals.append(str(report[key]))
        for item in report.get("ReportItems") or []:
            if not isinstance(item, dict):
                continue
            for key in ("TestItem", "Status", "ErrorCode", "ErrorMsg", "ItemInfo"):
                if item.get(key):
                    signals.append(str(item[key]))
    return signals[:200]


def _diagnosis_lifecycle_stage(
    record: Dict[str, Any], diagnosis_kind: str
) -> str:
    if diagnosis_kind == "post_migration":
        return "post_migration"
    stage = record.get("return_stage")
    if stage in (None, ""):
        stage = record.get("stage")
    if stage in {1, 2, "1", "2"}:
        return "pre_migration"
    return "in_migration"


def _diagnosis_platform(record: Dict[str, Any]) -> str:
    platform = str(record.get("os_type") or "").strip().casefold()
    return platform if platform in {"linux", "windows"} else ""


def _append_diagnosis_code(codes: List[str], value: Any) -> None:
    values = value if isinstance(value, (list, tuple, set)) else [value]
    for candidate in values:
        code = str(candidate or "").strip()
        if code and code.casefold() not in {item.casefold() for item in codes}:
            codes.append(code)


def _diagnosis_exact_codes(
    job: Dict[str, Any],
    reports_result: Optional[Dict[str, Any]],
    client_result: Optional[Dict[str, Any]] = None,
) -> List[str]:
    codes: List[str] = []
    _append_diagnosis_code(codes, job.get("ErrorCode"))
    if isinstance(reports_result, dict):
        for report in reports_result.get("TestRunReports") or []:
            if not isinstance(report, dict):
                continue
            for item in report.get("ReportItems") or []:
                if isinstance(item, dict):
                    _append_diagnosis_code(codes, item.get("ErrorCode"))
    if isinstance(client_result, dict):
        root_cause = client_result.get("root_cause_evidence") or {}
        _append_diagnosis_code(codes, root_cause.get("error_code"))
        _append_diagnosis_code(codes, client_result.get("error_codes"))
    return sorted(codes, key=lambda value: (-len(value), value.casefold()))


def _diagnosis_evidence_text(
    job: Dict[str, Any],
    reports_result: Optional[Dict[str, Any]],
    client_result: Optional[Dict[str, Any]] = None,
) -> str:
    signals = [
        str(job.get(key) or "")
        for key in ("StatusInfo", "Status", "BusinessStatus")
    ]
    signals.extend(_diagnosis_report_signals(reports_result))
    if isinstance(client_result, dict):
        root_cause = client_result.get("root_cause_evidence") or {}
        signals.extend(
            str(value)
            for value in (
                client_result.get("diagnosis_status"),
                client_result.get("summary"),
                client_result.get("matched_patterns"),
                root_cause.get("classification"),
                root_cause.get("message"),
            )
            if value
        )
    return "\n".join(signal for signal in signals if signal)[:20000]


def _resolve_diagnosis_knowledge(
    *,
    job: Dict[str, Any],
    reports_result: Optional[Dict[str, Any]],
    client_result: Optional[Dict[str, Any]],
    record: Dict[str, Any],
    language: str,
) -> Dict[str, Any]:
    exact_codes = _diagnosis_exact_codes(job, reports_result, client_result)
    try:
        from knowledge_resolver import get_knowledge_resolver

        resolution = get_knowledge_resolver().resolve_troubleshooting(
            exact_codes=exact_codes,
            evidence_text=_diagnosis_evidence_text(
                job, reports_result, client_result
            ),
            language=language,
            lifecycle_stage=_diagnosis_lifecycle_stage(record, "error"),
            platform=_diagnosis_platform(record),
        )
    except Exception as exc:
        runtime_logging.log.error("[prepare_diagnosis] Bundle resolution failed: %s", exc)
        resolution = {
            "resolution_status": "bundle_unavailable",
            "match_type": "none",
            "reason_code": "DIAGNOSIS_KNOWLEDGE_BUNDLE_UNAVAILABLE",
            "items": [],
            "sources": [],
        }
    result = dict(resolution)
    result["observed_exact_codes"] = exact_codes
    return result


def _classify_diagnosis_evidence(
    job: Dict[str, Any],
    reports_result: Optional[Dict[str, Any]],
    client_result: Optional[Dict[str, Any]],
    record: Dict[str, Any],
    knowledge_resolution: Dict[str, Any],
) -> Dict[str, Any]:
    """Summarize a verified Server Bundle match without selecting operations."""
    items = knowledge_resolution.get("items") or []
    topics = sorted(
        {
            str(topic)
            for item in items
            for topic in item.get("topics") or []
        }
    )
    knowledge_ids = list(knowledge_resolution.get("knowledge_ids") or [])
    match_type = str(knowledge_resolution.get("match_type") or "none")
    resolution_status = str(
        knowledge_resolution.get("resolution_status")
        or "evidence_insufficient"
    )
    confidence = "insufficient"
    if resolution_status == "matched":
        confidence = "high" if match_type == "exact_code" else "medium"
    return {
        "migration_category": "server",
        "job_type": 0,
        "knowledge_type": "troubleshooting",
        "lifecycle_stage": _diagnosis_lifecycle_stage(record, "error"),
        "platform": _diagnosis_platform(record) or "general",
        "topics": topics,
        "observed_codes": list(
            knowledge_resolution.get("observed_exact_codes") or []
        ),
        "matched_code": knowledge_resolution.get("matched_code"),
        "knowledge_id": knowledge_ids[0] if knowledge_ids else None,
        "knowledge_ids": knowledge_ids,
        "knowledge_title": items[0].get("title") if items else None,
        "match_strategy": match_type,
        "confidence": confidence,
        "resolution_status": resolution_status,
        "reason_code": knowledge_resolution.get("reason_code"),
        "sources": list(knowledge_resolution.get("sources") or []),
        "signals_considered": len(
            _diagnosis_report_signals(reports_result)
        ) + len(knowledge_resolution.get("observed_exact_codes") or []),
    }


def _diagnosis_requires_client_status(
    job: Dict[str, Any], knowledge_resolution: Dict[str, Any]
) -> bool:
    if job.get("Status") == "Running" and not job.get("ErrorCode"):
        return True
    observed = {
        str(code).casefold()
        for code in knowledge_resolution.get("observed_exact_codes") or []
    }
    return bool(
        observed
        & {"sourceserver.offline", "syncdata.notreport"}
    )


def _diagnosis_requires_client_logs(
    job: Dict[str, Any],
    knowledge_resolution: Dict[str, Any],
    diagnosis_kind: str,
) -> bool:
    if diagnosis_kind != "error":
        return False
    if job.get("ClientRecoveryAssessment"):
        return True
    status = str(knowledge_resolution.get("resolution_status") or "")
    if status == "bundle_unavailable":
        return False
    if status != "matched":
        return True
    matched_code = str(knowledge_resolution.get("matched_code") or "")
    if re.fullmatch(r"[SM]\d+", matched_code, flags=re.IGNORECASE):
        return True
    return matched_code.casefold() in {"s2_r255", "s10_r255"}


def _diagnosis_guidance_lines(
    knowledge_resolution: Dict[str, Any],
    classification: Dict[str, Any],
    language: str,
) -> List[str]:
    matched_code = str(classification.get("matched_code") or "-")
    guidance: List[str] = []
    for item in knowledge_resolution.get("items") or []:
        title = (
            str(item.get("title") or item.get("knowledge_id") or "SMC")
            if language == "zh-CN"
            else f"Verified guidance for {matched_code}"
        )
        guidance.extend(
            [
                f"#### {title}",
                "",
                str(item.get("answer_text") or "").strip(),
                "",
                faq_operations._faq_source_line(item.get("source_refs") or [], language),
            ]
        )
    if guidance:
        return guidance

    unknown_codes = knowledge_resolution.get("unknown_exact_codes") or []
    if language == "en-US":
        detail = (
            "The exact code is not present in the verified Server Bundle: "
            + ", ".join(str(code) for code in unknown_codes)
            + "."
            if unknown_codes
            else "The available evidence did not select one reviewed Server troubleshooting item."
        )
        return [
            "#### Evidence boundary",
            "",
            detail
            + " The resolver did not fall back to broad keywords or model memory.",
        ]
    detail = (
        "已验证的Server知识Bundle未收录精确错误码："
        + ", ".join(str(code) for code in unknown_codes)
        + "。"
        if unknown_codes
        else "现有证据未能唯一选择一条已评审的Server故障知识。"
    )
    return [
        "#### 证据边界",
        "",
        detail + "解析器未退化到宽关键词或模型记忆补答。",
    ]


def _render_prepare_diagnosis_message(
    *,
    job: Dict[str, Any],
    record: Dict[str, Any],
    classification: Dict[str, Any],
    knowledge_resolution: Dict[str, Any],
    reports_loaded: bool,
    client_status_result: Optional[Dict[str, Any]],
    client_result: Optional[Dict[str, Any]],
    next_step: Dict[str, Any],
    language: str,
) -> str:
    observed_codes = classification.get("observed_codes") or []
    error_code = ", ".join(str(code) for code in observed_codes) or "-"
    resolution_status = str(
        classification.get("resolution_status") or "evidence_insufficient"
    )
    match_strategy = str(classification.get("match_strategy") or "none")
    return_stage = record.get("return_stage")
    if return_stage in (None, ""):
        return_stage = "post-migration verification"
    root_cause = (client_result or {}).get("root_cause_evidence") or {}
    if client_result is not None:
        client_summary = str(
            root_cause.get("classification")
            or (
                (client_result or {}).get("diagnosis_status")
                if language == "en-US"
                else (client_result or {}).get("summary")
            )
            or (client_result or {}).get("message")
            or "loaded"
        )
        warnings = client_result.get("warning_checks") or []
        if warnings:
            label = "Check warnings" if language == "en-US" else "告警检查项"
            client_summary += " / " + label + ": " + ", ".join(
                f"{item['name']} ({item['status']})" for item in warnings
            )
    elif client_status_result is not None:
        client_status = str(client_status_result.get("status") or "UNKNOWN")
        client_error = str(
            client_status_result.get("error_code")
            or client_status_result.get("error")
            or ""
        )
        client_summary = (
            f"client status: {client_status}"
            if language == "en-US"
            else f"客户端状态：{client_status}"
        )
        if client_error:
            client_summary += f" ({client_error})"
    else:
        client_summary = "not loaded by condition"
    reports_summary = "loaded" if reports_loaded else "not loaded by condition"
    next_name = str(next_step.get("name") or next_step.get("kind") or "none")
    next_reason = str(next_step.get("reason_code") or "-")
    knowledge_id = str(classification.get("knowledge_id") or "-")
    matched_code = str(classification.get("matched_code") or "-")
    guidance = _diagnosis_guidance_lines(
        knowledge_resolution,
        classification,
        language,
    )

    required_input = next_step.get("required_input") or {}
    if next_step.get("kind") == "user_input" and next_name == "controlled_repair_intent":
        operation = str(required_input.get("operation") or "-")
        fix_type = str(required_input.get("fix_type") or "-")
        boundary = (
            f"Confirm whether to perform only the controlled source repair `{operation}` / `{fix_type}`. This confirmation does not retry or recreate the migration job."
            if language == "en-US"
            else f"请确认是否仅执行受控源端修复 `{operation}` / `{fix_type}`。本次确认不包含重试或重建迁移任务。"
        )
    elif next_step.get("kind") == "user_input" and next_name == "controlled_client_operation_intent":
        operation = str(required_input.get("operation") or "-")
        boundary = (
            f"Confirm whether to perform only the controlled client operation `{operation}`."
            if language == "en-US"
            else f"请确认是否仅执行受控客户端操作 `{operation}`。"
        )
    elif next_step.get("kind") == "user_input" and next_name == "manual_client_log_delivery":
        boundary = str((client_result or {}).get("message") or "")
    elif next_step.get("kind") == "command":
        boundary = (
            "Evidence collection failed. Retry the registered diagnosis command in a later turn with the returned required input."
            if language == "en-US"
            else "证据采集失败。请在后续轮次使用返回的必需参数重试已注册诊断命令。"
        )
    elif next_step.get("kind") == "render":
        boundary = (
            "Diagnosis stopped at an evidence-insufficient boundary; no operation was selected."
            if language == "en-US"
            else "诊断停在证据不足边界，未选择任何操作。"
        )
    else:
        boundary = (
            "The diagnosis is complete. Return through the typed workflow boundary; no mutation was performed in this turn."
            if language == "en-US"
            else "本次诊断已完成；请按类型化流程边界返回，本轮未执行任何变更。"
        )
    if language == "en-US":
        return "\n".join([
            "### Migration Error Diagnosis",
            "",
            "| Item | Details |",
            "|---|---|",
            f"| Job ID / current status | {display_helpers._sanitize_markdown_cell(job.get('JobId'), '-')} / {display_helpers._sanitize_markdown_cell(job.get('Status'), '-')} |",
            f"| Observed exact codes | {display_helpers._sanitize_markdown_cell(error_code, '-')} |",
            f"| Resolution / strategy | {resolution_status} / {match_strategy} |",
            f"| Matched code / knowledge | {display_helpers._sanitize_markdown_cell(matched_code, '-')} / {display_helpers._sanitize_markdown_cell(knowledge_id, '-')} |",
            f"| Mainline return stage | {display_helpers._sanitize_markdown_cell(return_stage, '-')} |",
            f"| Test-run report | {reports_summary} |",
            f"| Client evidence | {display_helpers._sanitize_markdown_cell(client_summary, '-')} |",
            f"| Next boundary | {display_helpers._sanitize_markdown_cell(next_name, 'none')} / {display_helpers._sanitize_markdown_cell(next_reason, '-')} |",
            "",
            *guidance,
            "",
            f"**Confirmation / return boundary**: {boundary}",
        ])
    return "\n".join([
        "### 迁移异常诊断",
        "",
        "| 项目 | 内容 |",
        "|---|---|",
        f"| 任务 ID / 当前状态 | {display_helpers._sanitize_markdown_cell(job.get('JobId'), '-')} / {display_helpers._sanitize_markdown_cell(job.get('Status'), '-')} |",
        f"| 观测到的精确错误码 | {display_helpers._sanitize_markdown_cell(error_code, '-')} |",
        f"| 解析状态 / 策略 | {resolution_status} / {match_strategy} |",
        f"| 命中错误码 / 知识 | {display_helpers._sanitize_markdown_cell(matched_code, '-')} / {display_helpers._sanitize_markdown_cell(knowledge_id, '-')} |",
        f"| 主线返回阶段 | {display_helpers._sanitize_markdown_cell(return_stage, '-')} |",
        f"| 演练报告 | {'已按条件读取' if reports_loaded else '条件不满足，未读取'} |",
        f"| 客户端证据 | {display_helpers._sanitize_markdown_cell(client_summary, '-')} |",
        f"| 下一边界 | {display_helpers._sanitize_markdown_cell(next_name, '无')} / {display_helpers._sanitize_markdown_cell(next_reason, '-')} |",
        "",
        *guidance,
        "",
        f"**确认 / 返回边界**：{boundary}",
    ])


def _validate_unbound_diagnosis_evidence(
    observed_error_code: Any,
    observed_error_text: Any,
) -> tuple[str, str]:
    if not isinstance(observed_error_code, str):
        raise ValueError("observed_error_code 必须是字符串。")
    if not isinstance(observed_error_text, str):
        raise ValueError("observed_error_text 必须是字符串。")
    error_code = observed_error_code.strip()
    error_text = observed_error_text.strip()
    if len(error_code) > 128 or (
        error_code
        and not re.fullmatch(r"[A-Za-z0-9_.():'-]+", error_code)
    ):
        raise ValueError("observed_error_code 格式无效或超过 128 个字符。")
    if len(error_text) > 4000:
        raise ValueError("observed_error_text 不能超过 4000 个字符。")
    return error_code, error_text


def _identity_prompt_resume_code(
    observed_error_code: str,
    observed_error_text: str,
) -> str:
    if observed_error_code:
        return observed_error_code
    try:
        from knowledge_resolver import extract_exact_codes

        codes = extract_exact_codes(observed_error_text)
    except Exception:
        return ""
    return codes[0] if codes else ""


def _prepare_diagnosis_identity_prompt(
    *,
    registry_record_id: str,
    language: str,
    diagnosis_kind: str,
    observed_error_code: str,
    observed_error_text: str,
) -> Dict[str, Any]:
    resume_arguments: Dict[str, Any] = {
        "locked_language": language,
        "diagnosis_kind": diagnosis_kind,
        "resource_identity_status": "unavailable",
    }
    if registry_record_id:
        resume_arguments["registry_record_id"] = registry_record_id
    resume_code = _identity_prompt_resume_code(
        observed_error_code,
        observed_error_text,
    )
    if resume_code:
        resume_arguments["observed_error_code"] = resume_code
    required_input = {
        "migration_resource_identity": {
            "accepted": ["JobId", "SourceId", "exact Registry record"],
            "optional_when_unavailable": True,
        },
        "resource_identity_status": {
            "accepted_values": ["unavailable"],
            "use_when": "the error happened before source import completed or no usable ID exists",
        },
    }
    message = (
        "\n\n".join(
            [
                "### Migration Resource Identity Check",
                "If available, provide the migration JobId, SourceId, or exact migration record. If the error happened before source import completed and no ID exists, reply that no ID is available. This identity question is asked once; after an unavailable reply, diagnosis continues from the supplied exact error evidence without selecting another Registry record.",
            ]
        )
        if language == "en-US"
        else "\n\n".join(
            [
                "### 迁移资源身份确认",
                "如果已有迁移任务 ID、迁移源 ID 或可唯一定位的迁移记录，请提供其中一项；如果错误发生在迁移源导入成功前、尚未生成可用 ID，请直接回复“没有 ID”。这里只询问一次；确认没有后，将依据你已提供的精确报错继续诊断，不会选择 Registry 中的其他记录代替。",
            ]
        )
    )
    return {
        "status": "success",
        "diagnosis_scope": "identity_prompt",
        "diagnosis_kind": diagnosis_kind,
        "resource_identity_status": "unknown",
        "identity_question_count": 1,
        "identity_prompt_attempts_remaining": 0,
        "evidence_provenance": "user_provided",
        "cloud_evidence_verified": False,
        "next_step": {
            "kind": "user_input",
            "name": "migration_identity_or_unavailable",
            "required_input": required_input,
            "reason_code": "DIAGNOSIS_IDENTITY_ASK_ONCE",
            "continuations": {
                "unavailable": {
                    "semantic_match": "no usable JobId or SourceId exists",
                    "next_step": {
                        "kind": "command",
                        "name": "prepare_diagnosis",
                        "launcher": "smc",
                        "tool": "prepare_diagnosis",
                        "arguments": resume_arguments,
                        "required_input": required_input,
                        "reason_code": "DIAGNOSIS_IDENTITY_UNAVAILABLE_CONFIRMED",
                    },
                }
            },
        },
        "assistant_turn_terminal": True,
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
        "message_contract": migration_common._terminal_message_contract(
            "prepare_diagnosis.message"
        ),
        "message": message,
    }


def _resolve_unbound_diagnosis_knowledge(
    *,
    observed_error_code: str,
    observed_error_text: str,
    language: str,
) -> Dict[str, Any]:
    explicit_codes = [observed_error_code] if observed_error_code else []
    try:
        from knowledge_resolver import (
            extract_exact_codes,
            get_knowledge_resolver,
        )

        detected_codes = extract_exact_codes(observed_error_text)
        resolution = get_knowledge_resolver().resolve_troubleshooting(
            exact_codes=explicit_codes,
            evidence_text=observed_error_text,
            language=language,
        )
    except Exception as exc:
        runtime_logging.log.error("[prepare_diagnosis] Unbound Bundle resolution failed: %s", exc)
        detected_codes = []
        resolution = {
            "resolution_status": "bundle_unavailable",
            "match_type": "none",
            "reason_code": "DIAGNOSIS_KNOWLEDGE_BUNDLE_UNAVAILABLE",
            "items": [],
            "sources": [],
        }
    observed_codes: List[str] = []
    _append_diagnosis_code(observed_codes, explicit_codes)
    _append_diagnosis_code(observed_codes, detected_codes)
    result = dict(resolution)
    result["observed_exact_codes"] = sorted(
        observed_codes,
        key=lambda value: (-len(value), value.casefold()),
    )
    return result


def _classify_unbound_diagnosis_evidence(
    knowledge_resolution: Dict[str, Any],
    record: Dict[str, Any],
    observed_error_text: str,
) -> Dict[str, Any]:
    source_id = str(record.get("source_id") or "").strip()
    has_source_identity = bool(re.fullmatch(r"s-[A-Za-z0-9]+", source_id))
    items = knowledge_resolution.get("items") or []
    topics = sorted(
        {
            str(topic)
            for item in items
            for topic in item.get("topics") or []
        }
    )
    knowledge_ids = list(knowledge_resolution.get("knowledge_ids") or [])
    match_type = str(knowledge_resolution.get("match_type") or "none")
    resolution_status = str(
        knowledge_resolution.get("resolution_status")
        or "evidence_insufficient"
    )
    return {
        "migration_category": "server",
        "job_type": 0,
        "knowledge_type": "troubleshooting",
        "lifecycle_stage": "pre_source_import_or_unbound",
        "platform": _diagnosis_platform(record) or "general",
        "topics": topics,
        "observed_codes": list(
            knowledge_resolution.get("observed_exact_codes") or []
        ),
        "matched_code": knowledge_resolution.get("matched_code"),
        "knowledge_id": knowledge_ids[0] if knowledge_ids else None,
        "knowledge_ids": knowledge_ids,
        "knowledge_title": items[0].get("title") if items else None,
        "match_strategy": match_type,
        "confidence": (
            "high"
            if resolution_status == "matched" and match_type == "exact_code"
            else "medium"
            if resolution_status == "matched"
            else "insufficient"
        ),
        "resolution_status": resolution_status,
        "reason_code": knowledge_resolution.get("reason_code"),
        "sources": list(knowledge_resolution.get("sources") or []),
        "signals_considered": len(
            knowledge_resolution.get("observed_exact_codes") or []
        ) + int(bool(observed_error_text)),
        "evidence_provenance": "user_provided",
        "cloud_evidence_verified": False,
        "root_cause_confirmed": False,
        "diagnostic_conclusion_level": "product_guidance",
        "resource_identity_status": (
            "source_only" if has_source_identity else "unavailable"
        ),
        "source_id": source_id if has_source_identity else None,
    }


def _render_unbound_diagnosis_message(
    *,
    classification: Dict[str, Any],
    knowledge_resolution: Dict[str, Any],
    next_step: Dict[str, Any],
    language: str,
) -> str:
    observed_codes = classification.get("observed_codes") or []
    code_text = ", ".join(str(code) for code in observed_codes) or "-"
    resolution_status = str(
        classification.get("resolution_status") or "evidence_insufficient"
    )
    match_strategy = str(classification.get("match_strategy") or "none")
    matched_code = str(classification.get("matched_code") or "-")
    knowledge_id = str(classification.get("knowledge_id") or "-")
    next_name = str(next_step.get("name") or next_step.get("kind") or "none")
    guidance = _diagnosis_guidance_lines(
        knowledge_resolution,
        classification,
        language,
    )
    matched = resolution_status == "matched"
    source_id = str(classification.get("source_id") or "")
    if language == "en-US":
        resource_identity = (
            f"SourceId `{source_id}` is bound; no JobId is available"
            if source_id
            else "unavailable; no JobId or SourceId bound"
        )
        cloud_state = (
            "job not queried; source recovery not verified"
            if source_id
            else "not queried; recovery not verified"
        )
    else:
        resource_identity = (
            f"已绑定迁移源 `{source_id}`；尚无任务 ID"
            if source_id
            else "不可用；未绑定任务 ID 或迁移源 ID"
        )
        cloud_state = (
            "未查询任务；未验证迁移源是否恢复"
            if source_id
            else "未查询；未验证是否恢复"
        )
    if language == "en-US":
        boundary = (
            "This is reviewed product guidance resolved from user-provided evidence. No cloud job was queried, so it does not prove that any job recovered, succeeded, or can be ignored."
            if matched
            else "Provide an exact error code, the complete error text, or the client Logs directory. A JobId or SourceId is not required for that follow-up."
        )
        return "\n".join([
            "### Diagnosis Without a Migration Resource ID",
            "",
            "| Item | Details |",
            "|---|---|",
            f"| Resource identity | {resource_identity} |",
            "| Evidence source | user-provided error code or message |",
            f"| Cloud state | {cloud_state} |",
            f"| Observed exact codes | {display_helpers._sanitize_markdown_cell(code_text, '-')} |",
            f"| Resolution / strategy | {resolution_status} / {match_strategy} |",
            f"| Matched code / knowledge | {display_helpers._sanitize_markdown_cell(matched_code, '-')} / {display_helpers._sanitize_markdown_cell(knowledge_id, '-')} |",
            f"| Next boundary | {display_helpers._sanitize_markdown_cell(next_name, 'none')} |",
            "",
            *guidance,
            "",
            f"**Evidence boundary**: {boundary}",
        ])
    boundary = (
        "这是依据用户提供证据解析出的已评审产品指导。由于未查询任何云端任务，它不能证明某个任务已经恢复、成功或可以忽略。"
        if matched
        else "请补充精确错误码、完整报错文本或客户端 Logs 目录；继续排查不要求先有迁移任务 ID 或迁移源 ID。"
    )
    return "\n".join([
        "### 无迁移资源 ID 诊断",
        "",
        "| 项目 | 内容 |",
        "|---|---|",
        f"| 资源身份 | {resource_identity} |",
        "| 证据来源 | 用户提供的错误码或报错文本 |",
        f"| 云端状态 | {cloud_state} |",
        f"| 观测到的精确错误码 | {display_helpers._sanitize_markdown_cell(code_text, '-')} |",
        f"| 解析状态 / 策略 | {resolution_status} / {match_strategy} |",
        f"| 命中错误码 / 知识 | {display_helpers._sanitize_markdown_cell(matched_code, '-')} / {display_helpers._sanitize_markdown_cell(knowledge_id, '-')} |",
        f"| 下一边界 | {display_helpers._sanitize_markdown_cell(next_name, '无')} |",
        "",
        *guidance,
        "",
        f"**证据边界**：{boundary}",
    ])


def _prepare_unbound_diagnosis(
    *,
    record: Dict[str, Any],
    language: str,
    observed_error_code: str,
    observed_error_text: str,
) -> Dict[str, Any]:
    knowledge_resolution = _resolve_unbound_diagnosis_knowledge(
        observed_error_code=observed_error_code,
        observed_error_text=observed_error_text,
        language=language,
    )
    classification = _classify_unbound_diagnosis_evidence(
        knowledge_resolution,
        record,
        observed_error_text,
    )
    if classification.get("resolution_status") == "matched":
        next_step = {
            "kind": "complete",
            "name": "unbound_diagnosis_guidance_delivered",
            "required_input": {},
            "reason_code": "UNBOUND_DIAGNOSIS_GUIDANCE_RENDERED",
        }
    else:
        next_step = {
            "kind": "user_input",
            "name": "client_log_or_exact_error_evidence",
            "required_input": {
                "one_of": [
                    "exact_error_code",
                    "complete_error_text",
                    "client_logs_directory",
                ]
            },
            "reason_code": str(
                classification.get("reason_code")
                or "DIAGNOSIS_USER_EVIDENCE_REQUIRED"
            ),
        }
    message = _render_unbound_diagnosis_message(
        classification=classification,
        knowledge_resolution=knowledge_resolution,
        next_step=next_step,
        language=language,
    )
    return {
        "status": "success",
        "diagnosis_scope": (
            "source_bound_without_job"
            if classification.get("resource_identity_status") == "source_only"
            else "unbound_pre_import"
        ),
        "workflow_stage": record.get("stage"),
        "return_stage": record.get("return_stage"),
        "diagnosis_kind": "error",
        "resource_identity_status": classification.get(
            "resource_identity_status"
        ),
        "evidence_provenance": "user_provided",
        "cloud_evidence_verified": False,
        "root_cause_confirmed": False,
        "job_evidence": None,
        "test_run_report_evidence": None,
        "client_status_evidence": None,
        "client_log_evidence": None,
        "knowledge_evidence": knowledge_resolution,
        "classification": classification,
        "controlled_repair": None,
        "next_step": next_step,
        "assistant_turn_terminal": True,
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
        "message_contract": migration_common._terminal_message_contract(
            "prepare_diagnosis.message"
        ),
        "message": message,
    }


def _performance_evidence(
    reports_result: Optional[Dict[str, Any]],
    record: Dict[str, Any],
) -> Dict[str, Any]:
    report_performance = (
        reports_result.get("LatestPerformanceAnalysis")
        if isinstance(reports_result, dict) else None
    )
    if isinstance(report_performance, dict):
        return report_performance
    registry_performance = record.get("test_run_performance")
    return registry_performance if isinstance(registry_performance, dict) else {}


def _render_performance_diagnosis_message(
    *,
    job: Dict[str, Any],
    record: Dict[str, Any],
    reports_result: Optional[Dict[str, Any]],
    next_step: Dict[str, Any],
    language: str,
) -> str:
    performance = _performance_evidence(reports_result, record)
    metrics = performance.get("metrics")
    metrics = metrics if isinstance(metrics, dict) else {}
    estimate = performance.get("estimate")
    estimate = estimate if isinstance(estimate, dict) else {}
    diagnosis = performance.get("diagnosis")
    diagnosis = diagnosis if isinstance(diagnosis, dict) else {}
    available = performance.get("available") is True
    missing = "Not captured" if language == "en-US" else "未获取"
    progress = job.get("Progress")
    progress_text = f"{progress}%" if progress not in (None, "") else missing
    total_data = metrics.get("total_data_gib")
    total_data_text = f"{total_data} GiB" if total_data is not None else missing
    network = metrics.get("iperf_mib_per_second")
    disk = metrics.get("disk_throughput_mib_per_second")
    iops = metrics.get("disk_iops")
    evidence_text = " / ".join(
        (
            f"{network} MiB/s" if network is not None else missing,
            f"{disk} MiB/s" if disk is not None else missing,
            str(iops) if iops is not None else missing,
        )
    )
    estimated_minutes = estimate.get("estimated_total_minutes")
    estimated_text = (
        f"{estimated_minutes} min"
        if estimated_minutes is not None else missing
    )
    now_iso = datetime.now(timezone.utc).isoformat()
    elapsed_text = display_helpers._format_monitor_duration(
        job.get("StartTime"),
        job.get("EndTime") or now_iso,
        language,
    )
    bottleneck = str(diagnosis.get("likely_bottleneck") or "")
    if not bottleneck:
        bottleneck = "insufficient_evidence"
    unavailable_reason = str(
        performance.get("unavailable_reason")
        or (reports_result or {}).get("error_code")
        or "performance_baseline_unavailable"
    )
    if available:
        if language == "zh-CN":
            assessment = (
                f"演练基线可用；当前相对瓶颈信号为 {bottleneck}。"
                "该结论仅表示网络、磁盘和数据量之间的相对信号。"
            )
        else:
            assessment = (
                f"The test-run baseline is available; the current relative "
                f"bottleneck signal is {bottleneck}. This is only a relative "
                "signal across network, disk, and data volume."
            )
    else:
        assessment = (
            f"性能基线不可用：{unavailable_reason}；证据不足，不能判定瓶颈。"
            if language == "zh-CN"
            else f"Performance baseline unavailable: {unavailable_reason}; evidence is insufficient to identify a bottleneck."
        )
    recommendations = {
        "network": (
            "保持当前任务参数，核查源端到中转链路的连续性；不要把 Iperf 当作实际平均速度。",
            "Keep the current job parameters and verify source-to-transit path continuity; do not treat Iperf as actual average speed.",
        ),
        "disk": (
            "检查源端磁盘繁忙和读吞吐证据；IOPS 不能单独证明瓶颈。",
            "Check source disk-busy and read-throughput evidence; IOPS alone does not prove a bottleneck.",
        ),
        "data_volume": (
            "按演练基线和当前数据量评估完成窗口，继续观察精确任务进度。",
            "Use the test-run baseline and current data volume to assess the completion window, then continue monitoring the exact job.",
        ),
        "insufficient_evidence": (
            "继续查询精确任务进度；若持续停滞，再进入客户端日志诊断。",
            "Continue querying the exact job; if progress remains stalled, enter client-log diagnosis.",
        ),
    }
    recommendation = recommendations.get(
        bottleneck,
        recommendations["insufficient_evidence"],
    )[1 if language == "en-US" else 0]
    next_name = str(next_step.get("name") or "none")
    if language == "en-US":
        return "\n".join([
            "### Migration Performance Diagnosis",
            "",
            "| Item | Current evidence |",
            "|---|---|",
            f"| Job / status / progress | {display_helpers._sanitize_markdown_cell(job.get('JobId'), missing)} / {display_helpers._sanitize_markdown_cell(job.get('Status'), missing)} / {progress_text} |",
            f"| Data volume | {display_helpers._sanitize_markdown_cell(total_data_text, missing)} |",
            f"| Network / disk / IOPS | {display_helpers._sanitize_markdown_cell(evidence_text, missing)} |",
            f"| Estimated total / elapsed | {display_helpers._sanitize_markdown_cell(estimated_text, missing)} / {display_helpers._sanitize_markdown_cell(elapsed_text, missing)} |",
            f"| Relative bottleneck signal | {display_helpers._sanitize_markdown_cell(bottleneck, 'insufficient_evidence')} |",
            "",
            "**Data sources**: `query_job` + code-selected test-run/Registry performance evidence",
            f"**Assessment**: {display_helpers._sanitize_markdown_cell(assessment, missing)}",
            f"**Recommendation**: {display_helpers._sanitize_markdown_cell(recommendation, missing)}",
            f"**Next**: `{display_helpers._sanitize_markdown_cell(next_name, 'none')}`",
            "",
            "Note: Iperf is a test-run network benchmark, not actual formal-migration average speed; IOPS alone cannot prove a bottleneck.",
        ])
    return "\n".join([
        "### 迁移性能诊断",
        "",
        "| 项目 | 当前证据 |",
        "|---|---|",
        f"| 任务 / 状态 / 进度 | {display_helpers._sanitize_markdown_cell(job.get('JobId'), missing)} / {display_helpers._sanitize_markdown_cell(job.get('Status'), missing)} / {progress_text} |",
        f"| 数据量 | {display_helpers._sanitize_markdown_cell(total_data_text, missing)} |",
        f"| 网络 / 磁盘 / IOPS | {display_helpers._sanitize_markdown_cell(evidence_text, missing)} |",
        f"| 预计总时长 / 当前已用时 | {display_helpers._sanitize_markdown_cell(estimated_text, missing)} / {display_helpers._sanitize_markdown_cell(elapsed_text, missing)} |",
        f"| 相对瓶颈信号 | {display_helpers._sanitize_markdown_cell(bottleneck, 'insufficient_evidence')} |",
        "",
        "**数据来源**：`query_job` + 代码选择的演练/Registry 性能证据",
        f"**判断**：{display_helpers._sanitize_markdown_cell(assessment, missing)}",
        f"**建议**：{display_helpers._sanitize_markdown_cell(recommendation, missing)}",
        f"**下一步**：`{display_helpers._sanitize_markdown_cell(next_name, 'none')}`",
        "",
        "说明：Iperf 是演练网络基准，不是正式迁移实际平均速度；IOPS 不能单独证明瓶颈。",
    ])


def prepare_diagnosis(
    locked_language: str,
    registry_record_id: str = "",
    diagnosis_kind: str = "error",
    resource_identity_status: str = "unknown",
    observed_error_code: str = "",
    observed_error_text: str = "",
) -> Dict[str, Any]:
    """Run one bound or unbound Stage 6 diagnosis and stop before mutation."""
    import registry_service

    language = migration_common._validate_monitor_language(locked_language)
    if diagnosis_kind not in {"error", "performance", "post_migration"}:
        return {
            "status": "error",
            "error_code": "DIAGNOSIS_KIND_INVALID",
            "retryable": False,
            "message": (
                "diagnosis_kind supports only error, performance, or post_migration."
                if language == "en-US"
                else "diagnosis_kind 仅支持 error、performance 或 post_migration。"
            ),
        }
    identity_status = str(resource_identity_status or "unknown").strip()
    if identity_status not in {"unknown", "unavailable"}:
        return {
            "status": "error",
            "error_code": "DIAGNOSIS_IDENTITY_STATUS_INVALID",
            "retryable": False,
            "message": (
                "resource_identity_status supports only unknown or unavailable."
                if language == "en-US"
                else "resource_identity_status 仅支持 unknown 或 unavailable。"
            ),
        }
    if not isinstance(registry_record_id, str):
        return {
            "status": "error",
            "error_code": "DIAGNOSIS_REGISTRY_RECORD_INVALID",
            "retryable": False,
            "message": (
                "registry_record_id must be a string."
                if language == "en-US"
                else "registry_record_id 必须是字符串。"
            ),
        }
    registry_record_id = registry_record_id.strip()
    try:
        observed_error_code, observed_error_text = (
            _validate_unbound_diagnosis_evidence(
                observed_error_code,
                observed_error_text,
            )
        )
    except ValueError as exc:
        return {
            "status": "error",
            "error_code": "DIAGNOSIS_USER_EVIDENCE_INVALID",
            "retryable": False,
            "message": str(exc),
        }

    record: Dict[str, Any] = {}
    if registry_record_id:
        record = registry_service.registry_load(registry_record_id)
    job_id = str(record.get("job_id") or "")
    region_id = str(record.get("region_id") or "")
    source_id = str(record.get("source_id") or "")
    has_source_context = bool(re.fullmatch(r"s-[A-Za-z0-9]+", source_id))
    has_exact_job_context = bool(
        re.fullmatch(r"j-[A-Za-z0-9]+", job_id) and region_id
    )
    if has_exact_job_context and identity_status == "unavailable":
        return {
            "status": "error",
            "error_code": "DIAGNOSIS_IDENTITY_CONFLICT",
            "retryable": False,
            "message": (
                "The selected Registry record already contains an exact job. Do not mark its resource identity unavailable."
                if language == "en-US"
                else "所选 Registry 记录已包含精确迁移任务，不能同时标记资源身份不可用。"
            ),
        }
    if not has_exact_job_context:
        if has_source_context and diagnosis_kind == "error":
            return _prepare_unbound_diagnosis(
                record=record,
                language=language,
                observed_error_code=observed_error_code,
                observed_error_text=observed_error_text,
            )
        if identity_status == "unknown":
            return _prepare_diagnosis_identity_prompt(
                registry_record_id=registry_record_id,
                language=language,
                diagnosis_kind=diagnosis_kind,
                observed_error_code=observed_error_code,
                observed_error_text=observed_error_text,
            )
        if diagnosis_kind == "error":
            return _prepare_unbound_diagnosis(
                record=record,
                language=language,
                observed_error_code=observed_error_code,
                observed_error_text=observed_error_text,
            )
        return {
            "status": "error",
            "error_code": "DIAGNOSIS_JOB_CONTEXT_REQUIRED",
            "retryable": False,
            "message": (
                "Performance and post-migration diagnosis require an exact job context. Error diagnosis can continue without one."
                if language == "en-US"
                else "性能和迁移后诊断需要精确任务上下文；错误诊断可以在没有资源 ID 时继续。"
            ),
            "next_step": {
                "kind": "render",
                "name": "diagnosis_job_context_required",
                "required_input": {},
                "reason_code": "DIAGNOSIS_JOB_CONTEXT_REQUIRED",
            },
        }

    try:
        job = job_queries.query_job(job_id, region_id, detail_level="full")
    except Exception:
        retry_arguments = {
            "registry_record_id": registry_record_id,
            "locked_language": language,
            "diagnosis_kind": diagnosis_kind,
        }
        return {
            "status": "error",
            "error_code": "DIAGNOSIS_JOB_QUERY_FAILED",
            "retryable": True,
            "message": (
                "The exact migration job could not be queried. Retry the registered diagnosis command later with the returned arguments."
                if language == "en-US"
                else "无法查询精确迁移任务。请稍后使用返回参数重试已注册的诊断命令。"
            ),
            "next_step": {
                "kind": "command",
                "name": "prepare_diagnosis",
                "launcher": "smc",
                "tool": "prepare_diagnosis",
                "arguments": retry_arguments,
                "required_input": retry_arguments,
                "reason_code": "DIAGNOSIS_JOB_QUERY_FAILED",
            },
        }
    reports_result: Optional[Dict[str, Any]] = None
    reports_required = (
        diagnosis_kind == "performance"
        or job.get("Status") == "TestNotPass"
        or (
            diagnosis_kind == "error"
            and not job.get("ErrorCode")
            and job.get("Status") in {"Ready", "TestRunning", "TestSucceed"}
        )
    )
    if reports_required:
        try:
            reports_result = job_queries.query_test_run_reports(
                job_id=job_id,
                region_id=region_id,
            )
        except Exception as exc:
            reports_result = {
                "status": "error",
                "error_code": "DIAGNOSIS_TEST_REPORT_QUERY_FAILED",
                "error": str(exc),
            }
    refreshed_record = registry_service.registry_load(registry_record_id)

    if diagnosis_kind == "performance":
        classification = {
            "migration_category": "server",
            "job_type": 0,
            "knowledge_type": "diagnosis_reference",
            "lifecycle_stage": _diagnosis_lifecycle_stage(
                refreshed_record, diagnosis_kind
            ),
            "platform": _diagnosis_platform(refreshed_record) or "general",
            "topics": ["performance"],
            "match_strategy": "code_owned_performance_evidence",
            "confidence": (
                "high"
                if _performance_evidence(reports_result, refreshed_record).get(
                    "available"
                ) is True
                else "insufficient"
            ),
            "resolution_status": "matched",
            "signals_considered": len(_diagnosis_report_signals(reports_result)),
        }
        knowledge_resolution = {
            "resolution_status": "not_applicable",
            "match_type": "performance_evidence",
            "reason_code": "PERFORMANCE_DIAGNOSIS_SELECTED",
            "items": [],
            "sources": [],
            "observed_exact_codes": _diagnosis_exact_codes(
                job, reports_result
            ),
        }
    elif diagnosis_kind == "post_migration":
        classification = {
            "migration_category": "server",
            "job_type": 0,
            "knowledge_type": "troubleshooting",
            "lifecycle_stage": "post_migration",
            "platform": _diagnosis_platform(refreshed_record) or "general",
            "topics": ["post_migration_verification"],
            "observed_codes": _diagnosis_exact_codes(job, reports_result),
            "matched_code": None,
            "knowledge_id": None,
            "knowledge_ids": [],
            "match_strategy": "post_migration_verification_boundary",
            "confidence": "insufficient",
            "resolution_status": "workflow_boundary",
            "reason_code": "POST_MIGRATION_VERIFICATION_REQUIRED",
            "sources": [],
            "signals_considered": 1,
        }
        knowledge_resolution = {
            "resolution_status": "workflow_boundary",
            "match_type": "post_migration_verification_boundary",
            "reason_code": "POST_MIGRATION_VERIFICATION_REQUIRED",
            "items": [],
            "sources": [],
            "observed_exact_codes": classification["observed_codes"],
        }
    else:
        knowledge_resolution = _resolve_diagnosis_knowledge(
            job=job,
            reports_result=reports_result,
            client_result=None,
            record=refreshed_record,
            language=language,
        )
        classification = _classify_diagnosis_evidence(
            job,
            reports_result,
            None,
            refreshed_record,
            knowledge_resolution,
        )

    client_status_result: Optional[Dict[str, Any]] = None
    stopped_client_operation = ""
    if (
        diagnosis_kind == "error"
        and _diagnosis_requires_client_status(job, knowledge_resolution)
    ):
        try:
            status_args = connection_runtime._expand_connection_args(
                "check_client_status",
                {"connection_id": registry_record_id},
            )
            client_status_result = client_operations.check_client_status(**status_args)
        except Exception as exc:
            client_status_result = {
                "status": "ERROR",
                "error": str(exc),
            }
        if (client_status_result or {}).get("status") in {
            "STOPPED", "UNINSTALLED", "NOT_FOUND"
        }:
            stopped_client_operation = "start_client"

    client_result: Optional[Dict[str, Any]] = None
    if not stopped_client_operation and _diagnosis_requires_client_logs(
        job, knowledge_resolution, diagnosis_kind
    ):
        try:
            connection_args = connection_runtime._expand_connection_args(
                "diagnose_client_logs",
                {
                    "connection_id": registry_record_id,
                    "job_id": job_id,
                    "region_id": region_id,
                },
            )
            client_result = client_logs.diagnose_client_logs(
                **connection_args,
                job_snapshot=job,
                locked_language=language,
            )
        except Exception as exc:
            client_result = {
                "status": "error",
                "error_code": "DIAGNOSIS_CLIENT_LOG_FAILED",
                "error": str(exc),
            }
        knowledge_resolution = _resolve_diagnosis_knowledge(
            job=job,
            reports_result=reports_result,
            client_result=client_result,
            record=refreshed_record,
            language=language,
        )
        classification = _classify_diagnosis_evidence(
            job,
            reports_result,
            client_result,
            refreshed_record,
            knowledge_resolution,
        )

    controlled_repair = (
        (client_result or {}).get("root_cause_evidence") or {}
    ).get("controlled_repair")
    if stopped_client_operation:
        next_step = {
            "kind": "user_input",
            "name": "controlled_client_operation_intent",
            "required_input": {
                "operation": stopped_client_operation,
                "registry_record_id": registry_record_id,
            },
            "reason_code": "CLIENT_NOT_RUNNING",
        }
    elif isinstance(controlled_repair, dict) and controlled_repair.get("operation"):
        next_step = {
            "kind": "user_input",
            "name": "controlled_repair_intent",
            "required_input": {
                "operation": controlled_repair.get("operation"),
                "fix_type": controlled_repair.get("fix_type"),
                "registry_record_id": registry_record_id,
            },
            "reason_code": "MUTATION_CONFIRMATION_REQUIRED",
        }
    elif (client_result or {}).get("status") == "manual_action_required":
        next_step = {
            "kind": "user_input",
            "name": "manual_client_log_delivery",
            "required_input": (client_result or {}).get("manual_delivery", {}),
            "reason_code": "CLIENT_LOG_MANUAL_ACTION_REQUIRED",
        }
    elif (
        client_result is None
        and str((client_status_result or {}).get("status") or "").casefold()
        == "error"
    ):
        retry_arguments = {
            "registry_record_id": registry_record_id,
            "locked_language": language,
            "diagnosis_kind": diagnosis_kind,
        }
        next_step = {
            "kind": "command",
            "name": "prepare_diagnosis",
            "launcher": "smc",
            "tool": "prepare_diagnosis",
            "arguments": retry_arguments,
            "required_input": retry_arguments,
            "reason_code": str(
                (client_status_result or {}).get("error_code")
                or "DIAGNOSIS_CLIENT_STATUS_FAILED"
            ),
        }
    elif (
        (reports_result or {}).get("status") == "error"
        or (client_result or {}).get("status") == "error"
    ):
        evidence_error = (
            client_result
            if (client_result or {}).get("status") == "error"
            else reports_result
        ) or {}
        retry_arguments = {
            "registry_record_id": registry_record_id,
            "locked_language": language,
            "diagnosis_kind": diagnosis_kind,
        }
        next_step = {
            "kind": "command",
            "name": "prepare_diagnosis",
            "launcher": "smc",
            "tool": "prepare_diagnosis",
            "arguments": retry_arguments,
            "required_input": retry_arguments,
            "reason_code": str(
                evidence_error.get("error_code")
                or "DIAGNOSIS_EVIDENCE_QUERY_FAILED"
            ),
        }
    elif diagnosis_kind == "performance":
        next_step = {
            "kind": "workflow_route",
            "name": "return_to_persisted_migration_stage",
            "required_input": {},
            "reason_code": "PERFORMANCE_DIAGNOSIS_RENDERED",
        }
    elif diagnosis_kind == "post_migration":
        next_step = {
            "kind": "workflow_route",
            "name": "post_migration_verification",
            "required_input": {},
            "reason_code": "POST_MIGRATION_VERIFICATION_REQUIRED",
        }
    elif classification.get("resolution_status") == "matched":
        next_step = {
            "kind": "workflow_route",
            "name": "return_to_persisted_migration_stage",
            "required_input": {},
            "reason_code": "DIAGNOSIS_EVIDENCE_RENDERED",
        }
    else:
        next_step = {
            "kind": "render",
            "name": "diagnosis_evidence_insufficient",
            "required_input": {},
            "reason_code": str(
                classification.get("reason_code")
                or "DIAGNOSIS_EVIDENCE_INSUFFICIENT"
            ),
        }

    if diagnosis_kind == "performance":
        message = _render_performance_diagnosis_message(
            job=job,
            record=refreshed_record,
            reports_result=reports_result,
            next_step=next_step,
            language=language,
        )
    else:
        message = _render_prepare_diagnosis_message(
            job=job,
            record=refreshed_record,
            classification=classification,
            knowledge_resolution=knowledge_resolution,
            reports_loaded=reports_result is not None,
            client_status_result=client_status_result,
            client_result=client_result,
            next_step=next_step,
            language=language,
        )
    return {
        "status": "success",
        "workflow_stage": refreshed_record.get("stage"),
        "return_stage": refreshed_record.get("return_stage"),
        "diagnosis_kind": diagnosis_kind,
        "job_evidence": job,
        "test_run_report_evidence": reports_result,
        "client_status_evidence": client_status_result,
        "client_log_evidence": client_result,
        "knowledge_evidence": knowledge_resolution,
        "classification": classification,
        "controlled_repair": controlled_repair,
        "next_step": next_step,
        "assistant_turn_terminal": True,
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
        "message_contract": migration_common._terminal_message_contract(
            "prepare_diagnosis.message"
        ),
        "message": message,
    }
