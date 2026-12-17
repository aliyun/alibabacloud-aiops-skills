"""Migration entry: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import os
import re
import sys
import uuid
import json
import math
import hashlib
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, Any, List
import runtime_logging
import host_execution
import credential_ops
import job_queries
import migration_common
import entry_views
import migration_monitor
import source_operations
import migration_jobs
from command_registry import NextStepContractError
import faq_operations
import migration_diagnosis
import completion_report


class MigrationEntryRegistryIntegrityError(RuntimeError):
    """Preserve Registry integrity failures across the aggregate SMC command."""


def prepare_migration_entry(request_text: str) -> dict:
    """Detect reply language and perform the first read-only Registry operation."""
    language_result = migration_common.detect_language(request_text)
    try:
        import registry_service

        registry_result = registry_service.registry_list(
            entry_mode="guided_migration",
            locked_language=language_result["language"],
        )
    except (OSError, RuntimeError) as exc:
        raise MigrationEntryRegistryIntegrityError(str(exc)) from exc

    result = dict(language_result)
    result.update(registry_result)
    return result


_SMC_REQUEST_KINDS = frozenset({
    "migration",
    "history",
    "faq",
    "troubleshooting",
    "status",
    "client_management",
    "post_migration",
    "report_export",
    "unknown",
})


_SMC_REQUEST_WORKFLOW_ROUTES = {
    "report_export": (
        "collect_delivered_report_messages",
        "references/workflows/stage-7-report.md",
        "REPORT_EXPORT_SESSION_CONTEXT",
    ),
    "status": (
        "status_query",
        "references/workflows/status-query.md",
        "SMC_STATUS_REQUEST_SELECTED",
    ),
    "client_management": (
        "client_management",
        "references/workflows/client-management.md",
        "SMC_CLIENT_MANAGEMENT_REQUEST_SELECTED",
    ),
    "post_migration": (
        "post_migration_verification",
        "references/workflows/post-migration-verify.md",
        "SMC_POST_MIGRATION_REQUEST_SELECTED",
    ),
}


def _render_smc_request_kind_clarification(language: str) -> str:
    """Return the fixed clarification boundary for an ambiguous SMC request."""
    if language == "en-US":
        return "\n".join([
            "### Confirm the SMC Request Type",
            "",
            "Please choose one:",
            "1. Start, continue, or query a server migration.",
            "2. Ask an SMC product or FAQ question.",
            "3. Diagnose a migration error, failure, stall, slowdown, or log.",
            "",
            "Reply with the intended request and any exact error code shown in an attachment.",
        ])
    return "\n".join([
        "### SMC 请求类型确认",
        "",
        "请选择一类：",
        "1. 开始、继续或查询服务器迁移。",
        "2. 咨询 SMC 产品或常见问题。",
        "3. 排查迁移报错、失败、卡住、速度慢或客户端日志。",
        "",
        "请直接说明你的需求；如果附件中有精确错误码，也请一并提供。",
    ])


def _smc_request_entry_metadata(
    *,
    requested_kind: str,
    resolved_kind: str,
    language: str,
    route_reason: str,
    delegated_command: str = "",
) -> Dict[str, Any]:
    return {
        "schema_version": 1,
        "requested_kind": requested_kind,
        "resolved_kind": resolved_kind,
        "route_reason": route_reason,
        "locked_language": language,
        "delegated_command": delegated_command or None,
    }


def _request_exact_error_code(
    request_text: str,
    observed_error_code: str,
    observed_error_text: str,
) -> str:
    if observed_error_code:
        return observed_error_code
    try:
        from knowledge_resolver import extract_exact_codes

        codes = extract_exact_codes("\n".join(
            value for value in (observed_error_text, request_text) if value
        ))
    except Exception:
        return ""
    return codes[0] if codes else ""


def _request_matches_reviewed_faq(request_text: str, language: str) -> bool:
    """Override a semantic hint only for an exact reviewed FAQ intent."""
    try:
        from knowledge_resolver import get_knowledge_resolver

        resolution = get_knowledge_resolver().resolve_faq(request_text, language)
    except Exception:
        return False
    return bool(
        resolution.get("resolution_status") == "matched"
        and resolution.get("match_provenance") == "reviewed_intent"
        and resolution.get("match_strategy")
        in {"exact_alias", "canonical_exact_alias"}
    )


def _request_declares_identity_unavailable(request_text: str) -> bool:
    """Detect only an explicit statement that neither SourceId nor JobId exists."""
    normalized = re.sub(r"\s+", " ", request_text).strip().lower()
    generic_no_id = (
        r"(?:没有|暂无|尚未生成|未生成|拿不到|无法提供)"
        r"\s*(?:任何\s*)?(?:可用的?\s*)?(?:迁移资源\s*)?id\b"
        r"|\b(?:no|without)\s+(?:available\s+)?(?:migration\s+)?ids?\b"
        r"|\b(?:do not|don't)\s+have\s+(?:any\s+)?(?:migration\s+)?ids?\b"
    )
    if re.search(generic_no_id, normalized, flags=re.IGNORECASE):
        return True

    source_label = r"(?:source\s*id|迁移源\s*id)"
    job_label = r"(?:job\s*id|(?:迁移)?任务\s*id)"
    negative = (
        r"(?:没有|暂无|还没有|尚未生成|未生成|拿不到|无法提供|"
        r"no|without|do not have|don't have)"
    )
    separator = r".{0,24}(?:或|和|以及|、|/|\bor\b|\band\b).{0,24}"
    return bool(
        re.search(
            rf"{negative}.{{0,24}}{source_label}{separator}{job_label}",
            normalized,
            flags=re.IGNORECASE,
        )
        or re.search(
            rf"{negative}.{{0,24}}{job_label}{separator}{source_label}",
            normalized,
            flags=re.IGNORECASE,
        )
    )


def _smc_request_workflow_route(
    *,
    requested_kind: str,
    resolved_kind: str,
    language: str,
    route_reason: str,
) -> Dict[str, Any]:
    route_name, next_reference, reason_code = _SMC_REQUEST_WORKFLOW_ROUTES[
        resolved_kind
    ]
    return {
        "ok": True,
        "status": "success",
        "request_entry": _smc_request_entry_metadata(
            requested_kind=requested_kind,
            resolved_kind=resolved_kind,
            language=language,
            route_reason=route_reason,
        ),
        "next_step": {
            "kind": "workflow_route",
            "name": route_name,
            "next_reference": next_reference,
            "required_input": {},
            "reason_code": reason_code,
        },
        "assistant_turn_terminal": False,
        "additional_launcher_operations_allowed": True,
        "launcher_operation_budget_remaining": 1,
    }


def _infer_report_format(request_text: str) -> str:
    """Choose an attachment format for callers that only forward the request text."""
    flags = re.IGNORECASE | re.ASCII
    plain = r"(?<![\w-])(?:txt|plain[ -]?text)\b|纯文本"
    markdown = r"(?<![\w-])(?:markdown|md)\b"
    formats = rf"(?:{plain}|{markdown})"
    target = r"(?:改成|改为|换成|转成|转为|转换为|另存为|保存为|导出为|\b(?:as|to|in)\b)"
    rejected = r"(?:不要|不用|不需要|别|而非|不是|\b(?:no|not|don't|without|instead of|rather than)\b)"
    action = r"(?:用|使用|导出|提供|生成|\b(?:send|use|export|convert)\b)"
    modifier = r"(?:\s+an?)?\s*(?:UTF-?8\s*)?\.?"

    # Exclude only formats directly rejected by the request.
    text = re.sub(
        rf"{rejected}(?:\s*{action})?(?:\s*{target})?{modifier}{formats}",
        " ", request_text, flags=flags,
    )

    # A single destination supersedes the source. Keep Markdown for mixed alternatives.
    parts = re.split(rf"{target}(?={modifier}{formats})", text, flags=flags)
    if len(parts) == 2:
        text = parts[1]
    return "txt" if re.search(plain, text, flags) and not re.search(markdown, text, flags) else "md"


def prepare_smc_request(
    request_text: str,
    request_kind: str,
    source_access: str = "unknown",
    target_region_id: str = "",
    source_os_type: str = "",
    registry_record_id: str = "",
    diagnosis_kind: str = "error",
    resource_identity_status: str = "unknown",
    observed_error_code: str = "",
    observed_error_text: str = "",
    migration_intent: str = "",
    delivered_reports: Optional[List[str]] = None,
    report_job_id: str = "",
    report_format: str = "auto",
) -> Dict[str, Any]:
    """Route one new SMC request into an existing code-owned capability."""
    if not isinstance(request_text, str) or not request_text.strip():
        raise ValueError("request_text 必须是非空字符串。")
    if len(request_text) > 4000:
        raise ValueError("request_text 不能超过 4000 个字符。")
    if migration_intent not in {"", "auto", "new"}:
        raise ValueError("migration_intent 必须是 auto 或 new。")
    requested_kind = str(request_kind or "").strip()
    if requested_kind not in _SMC_REQUEST_KINDS:
        return {
            "status": "error",
            "error_code": "SMC_REQUEST_KIND_INVALID",
            "retryable": False,
            "message": (
                "request_kind is not supported."
                if migration_common.detect_language(request_text)["language"] == "en-US"
                else "request_kind 不受支持。"
            ),
        }

    language = migration_common.detect_language(request_text)["language"]
    observed_error_code, observed_error_text = (
        migration_diagnosis._validate_unbound_diagnosis_evidence(
            observed_error_code,
            observed_error_text,
        )
    )
    exact_error_code = _request_exact_error_code(
        request_text,
        observed_error_code,
        observed_error_text,
    )
    has_error_evidence = bool(
        observed_error_code or observed_error_text or exact_error_code
    )
    export_requested = requested_kind == "report_export" or (
        requested_kind == "unknown"
        and re.search(r"(?:完成|完整|刚才.{0,8}|这份)报告|(?:completion|completed|that|last) report", request_text, re.I)
        and re.search(r"下载|附件|导出|markdown|download|attachment|export", request_text, re.I)
    )
    if export_requested and not has_error_evidence:
        if delivered_reports is None:
            return _smc_request_workflow_route(
                requested_kind=requested_kind, resolved_kind="report_export",
                language=language, route_reason="REPORT_EXPORT_SESSION_CONTEXT",
            )
        job_match = re.search(r"(?<![A-Za-z0-9-])j-[A-Za-z0-9-]+", request_text)
        selected_job = report_job_id or (job_match[0] if job_match else "")
        if report_format == "auto":
            report_format = _infer_report_format(request_text)
        return completion_report.export_delivered_report(
            delivered_reports, selected_job, language, report_format,
        )
    reviewed_faq_match = bool(
        not has_error_evidence
        and requested_kind in {"faq", "troubleshooting", "unknown"}
        and _request_matches_reviewed_faq(request_text, language)
    )
    if has_error_evidence:
        resolved_kind = "troubleshooting"
        route_reason = "EXACT_OR_LITERAL_ERROR_EVIDENCE"
    elif reviewed_faq_match:
        resolved_kind = "faq"
        route_reason = "REVIEWED_FAQ_INTENT_MATCH"
    else:
        resolved_kind = requested_kind
        route_reason = "MODEL_SEMANTIC_REQUEST_KIND"
    resolved_identity_status = resource_identity_status
    if (
        resolved_kind == "troubleshooting"
        and resource_identity_status == "unknown"
        and _request_declares_identity_unavailable(request_text)
    ):
        resolved_identity_status = "unavailable"

    if resolved_kind == "unknown":
        return {
            "ok": True,
            "status": "user_choice_required",
            "request_entry": _smc_request_entry_metadata(
                requested_kind=requested_kind,
                resolved_kind=resolved_kind,
                language=language,
                route_reason="SMC_REQUEST_KIND_AMBIGUOUS",
            ),
            "next_step": {
                "kind": "user_input",
                "name": "smc_request_kind",
                "required_input": {
                    "request_kind": {
                        "accepted_values": [
                            "migration",
                            "faq",
                            "troubleshooting",
                        ],
                        "source": "latest_user_message",
                    }
                },
                "reason_code": "SMC_REQUEST_KIND_AMBIGUOUS",
            },
            "assistant_turn_terminal": True,
            "additional_launcher_operations_allowed": False,
            "launcher_operation_budget_remaining": 0,
            "message_contract": migration_common._terminal_message_contract(
                "prepare_smc_request.message"
            ),
            "message": _render_smc_request_kind_clarification(language),
        }

    if resolved_kind in _SMC_REQUEST_WORKFLOW_ROUTES:
        return _smc_request_workflow_route(
            requested_kind=requested_kind,
            resolved_kind=resolved_kind,
            language=language,
            route_reason=route_reason,
        )

    if resolved_kind == "migration":
        if not migration_intent:
            return {
                "ok": True,
                "status": "success",
                "request_entry": _smc_request_entry_metadata(
                    requested_kind=requested_kind, resolved_kind=resolved_kind,
                    language=language, route_reason="MIGRATION_INTENT_REQUIRED",
                ),
                "next_step": {
                    "kind": "workflow_route",
                    "name": "complete_migration_intent",
                    "next_reference": "references/workflows/request-entry.md",
                    "required_input": {
                        "migration_intent": {
                            "source": "request_text_and_conversation_semantics",
                            "accepted_values": ["new", "auto"],
                            "new": "User explicitly starts a separate new flow, including feasibility-only while preserving earlier records.",
                            "auto": "No separate new flow was requested; use the existing Registry resume/selection rules.",
                        },
                        "prepare_smc_request_arguments": {
                            "request_text": _stage1_continuation_text(language),
                            "request_kind": "migration",
                            "source_access": source_access, "target_region_id": target_region_id,
                            "source_os_type": source_os_type,
                        },
                    },
                    "reason_code": "MIGRATION_INTENT_REQUIRED",
                },
                "assistant_turn_terminal": False,
                "additional_launcher_operations_allowed": True,
                "launcher_operation_budget_remaining": 1,
            }
        delegated_command = "inspect_migration_context"
        migration_arguments: Dict[str, Any] = {}
        if migration_intent == "new":
            import registry_service

            try:
                snapshot = registry_service.registry_inspect_migration_entry(language)
            except (OSError, RuntimeError) as exc:
                raise MigrationEntryRegistryIntegrityError(str(exc)) from exc
            migration_arguments = {
                "migration_record_decision": "start_new",
                "expected_registry_revision": snapshot["registry_revision"],
            }
        delegated = inspect_migration_context(
            request_text=request_text,
            source_access=source_access,
            target_region_id=target_region_id,
            source_os_type=source_os_type,
            **migration_arguments,
        )
    elif resolved_kind == "history":
        import registry_service

        delegated_command = "registry_list"
        try:
            delegated = registry_service.registry_list(locked_language=language)
        except (OSError, RuntimeError) as exc:
            raise MigrationEntryRegistryIntegrityError(str(exc)) from exc
    elif resolved_kind == "faq":
        delegated_command = "answer_smc_faq"
        delegated = faq_operations.answer_smc_faq(
            question=request_text,
            locked_language=language,
        )
    else:
        delegated_command = "prepare_diagnosis"
        delegated = migration_diagnosis.prepare_diagnosis(
            locked_language=language,
            registry_record_id=registry_record_id,
            diagnosis_kind=diagnosis_kind,
            resource_identity_status=resolved_identity_status,
            observed_error_code=exact_error_code,
            observed_error_text=(
                observed_error_text or request_text
            ),
        )

    result = dict(delegated)
    result["request_entry"] = _smc_request_entry_metadata(
        requested_kind=requested_kind,
        resolved_kind=resolved_kind,
        language=language,
        route_reason=route_reason,
        delegated_command=delegated_command,
    )
    return result


def _local_machine_fingerprint(platform_result: Dict[str, Any]) -> str:
    """Return a stable opaque identity for local Stage 1 idempotency."""
    identity_kind = "host_fallback"
    identity_value = ""
    ecs_metadata = platform_result.get("ecs_metadata")
    if isinstance(ecs_metadata, dict) and ecs_metadata.get("instance_id"):
        identity_kind = "ecs_instance"
        identity_value = str(ecs_metadata["instance_id"])
    elif sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\Microsoft\Cryptography",
            ) as key:
                identity_value = str(winreg.QueryValueEx(key, "MachineGuid")[0])
                identity_kind = "windows_machine_guid"
        except (OSError, ImportError):
            identity_value = ""
    else:
        for candidate in (Path("/etc/machine-id"), Path("/var/lib/dbus/machine-id")):
            try:
                value = candidate.read_text(encoding="utf-8").strip()
            except OSError:
                continue
            if value:
                identity_kind = "linux_machine_id"
                identity_value = value
                break

    if not identity_value:
        identity_value = "|".join((
            str(platform_result.get("hostname") or ""),
            str(platform_result.get("os_type") or ""),
            str(platform_result.get("architecture") or ""),
        ))
    canonical = json.dumps(
        {"kind": identity_kind, "value": identity_value},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _entry_disk_snapshot() -> Dict[str, Any]:
    """Collect one optional low-cost capacity hint for the entry response."""
    import shutil

    try:
        anchor = Path.home().anchor or os.sep
        capacity = shutil.disk_usage(anchor).total
        return {
            "status": "available",
            "authority": "entry_snapshot",
            "system_disk_gb": max(1, int(math.ceil(capacity / (1024 ** 3)))),
            "data_disks": [],
        }
    except (OSError, ValueError):
        return {
            "status": "unavailable",
            "authority": "entry_snapshot",
            "system_disk_gb": None,
            "data_disks": [],
        }


def _stage1_continuation_text(language: str) -> str:
    """Only the language is needed again. Never replay free text that may contain secrets."""
    return entry_views._stage1_message(language, "继续迁移", "Continue migration")


def _stage1_inspection_reentry_arguments(
    context: Dict[str, str],
    *,
    migration_record_decision: str,
    selected_registry_record_id: str = "",
    expected_registry_revision: str = "",
) -> Dict[str, Any]:
    """Bind the structured context to a Registry choice."""
    arguments = {
        **context,
        "entry_mode": "guided_migration",
        "migration_record_decision": migration_record_decision,
    }
    if selected_registry_record_id:
        arguments["selected_registry_record_id"] = selected_registry_record_id
    if expected_registry_revision:
        arguments["expected_registry_revision"] = expected_registry_revision
    return arguments


def _stage1_registry_selection_continuations(
    *,
    candidates: List[Dict[str, Any]],
    context: Dict[str, str],
    registry_revision: str,
    language: str,
) -> Dict[str, Any]:
    """Bind each displayed record number to one exact persisted record ID."""
    continuations: Dict[str, Any] = {}
    for candidate in candidates:
        index = candidate.get("index")
        record_id = str(candidate.get("record_id") or "")
        if (
            not isinstance(index, int)
            or isinstance(index, bool)
            or index <= 0
            or not record_id
        ):
            raise NextStepContractError(
                "REGISTRY_SELECTION_RESULT_INVALID: 候选记录缺少有效序号或记录 ID。"
            )
        reply = str(index)
        continuations[reply] = {
            "accepted_user_replies": [reply],
            "next_step": migration_common._stage1_command_next_step(
                "inspect_migration_context",
                _stage1_inspection_reentry_arguments(
                    context,
                    migration_record_decision="resume_existing",
                    selected_registry_record_id=record_id,
                ),
                "REGISTRY_RECORD_SELECTED",
            ),
        }
    start_new_reply = (
        "start new migration" if language == "en-US" else "开始新迁移"
    )
    continuations["start_new"] = {
        "accepted_user_replies": [start_new_reply],
        "next_step": migration_common._stage1_command_next_step(
            "inspect_migration_context",
            _stage1_inspection_reentry_arguments(
                context,
                migration_record_decision="start_new",
                expected_registry_revision=registry_revision,
            ),
            "START_NEW_MIGRATION_CONFIRMED",
        ),
    }
    return continuations


def _render_stage1_record_mismatch_choice(
    candidate: Dict[str, Any], language: str
) -> str:
    """Render the fixed resume-or-new boundary for one mismatched record."""
    source = str(candidate.get("source") or "")
    stage = str(candidate.get("stage") or "")
    stage_state = str(candidate.get("stage_state") or "")
    resume_stage = str(candidate.get("resume_stage") or "")
    status = str(candidate.get("status") or "")
    updated_at = str(candidate.get("updated_at") or "")
    if language == "en-US":
        return "\n".join((
            "### Choose How to Continue",
            "",
            "An unfinished migration record does not exactly match the current source or target region.",
            "",
            "| Migration source | Current stage | Resume stage | Status | Updated at |",
            "|---|---|---|---|---|",
            f"| {source} | {stage}/{stage_state} | {resume_stage} | {status} | {updated_at} |",
            "",
            "- Reply `resume existing` to continue this record from its saved resume stage.",
            "- Reply `start new migration` to keep this record and create a separate migration for the current request.",
            "",
            "Reply with exactly one option above.",
        ))
    return "\n".join((
        "### 请选择迁移处理方式",
        "",
        "已有未完成迁移记录与当前迁移源或目标地域不完全匹配。",
        "",
        "| 迁移源 | 当前阶段 | 恢复阶段 | 状态 | 更新时间 |",
        "|---|---|---|---|---|",
        f"| {source} | {stage}/{stage_state} | {resume_stage} | {status} | {updated_at} |",
        "",
        "- 回复“恢复原记录”：从已保存的恢复阶段继续该记录。",
        "- 回复“开始新迁移”：保留该记录，并为当前请求创建独立迁移。",
        "",
        "请只回复上述一个选项。",
    ))


def _stage1_resume_record_next_step(
    record: Dict[str, Any], language: str, source_region: str = ""
) -> Dict[str, Any]:
    """Route one exact selected record from its authoritative resume stage."""
    record_id = str(record.get("id") or "")
    resume_stage = record.get("resume_stage")
    if not record_id or not isinstance(resume_stage, int) or isinstance(
        resume_stage, bool
    ) or not 1 <= resume_stage <= 7:
        raise NextStepContractError(
            "REGISTRY_RESUME_RESULT_INVALID: 所选记录缺少有效 ID 或 resume_stage。"
        )
    if resume_stage in {1, 2}:
        plan_args: Dict[str, Any] = {
            "registry_record_id": record_id,
            "locked_language": language,
            "net_mode": 0,
            "test_run": "only_test",
        }
        if source_region:
            plan_args["source_region"] = source_region
        return migration_common._stage1_command_next_step(
            "prepare_migration_plan",
            plan_args,
            "EXACT_UNFINISHED_RECORD_FOUND",
        )
    return migration_common._stage1_command_next_step(
        "resume_migration_record",
        {
            "registry_record_id": record_id,
            "locked_language": language,
        },
        "EXACT_UNFINISHED_RECORD_FOUND",
    )


def inspect_migration_context(
    request_text: str,
    source_access: str = "unknown",
    target_region_id: str = "",
    source_os_type: str = "",
    entry_mode: str = "guided_migration",
    migration_record_decision: str = "",
    selected_registry_record_id: str = "",
    expected_registry_revision: str = "",
    manual_reason: str = "",
) -> Dict[str, Any]:
    """Collect the bounded read-only context for a new Stage 1 migration."""
    if entry_mode != "guided_migration":
        raise ValueError("entry_mode 只支持 guided_migration。")
    if source_access not in {"local", "ssh", "manual", "unknown"}:
        raise ValueError("source_access 必须是 local、ssh、manual 或 unknown。")
    if target_region_id and not re.fullmatch(
        r"[a-z]{2}(?:-[a-z0-9]+)+", target_region_id
    ):
        raise ValueError("target_region_id 必须是规范地域 ID。")
    if source_os_type and source_os_type not in {"linux", "windows"}:
        raise ValueError("source_os_type 必须是 linux 或 windows。")
    if manual_reason and (
        source_access != "manual" or manual_reason not in {"windows_agent", "windows_source"}
    ):
        raise ValueError("manual_reason 仅用于 Windows 限制后的手动导入。")
    if migration_record_decision not in {"", "resume_existing", "start_new"}:
        raise ValueError(
            "migration_record_decision 只支持 resume_existing 或 start_new。"
        )
    selected_registry_record_id = str(selected_registry_record_id or "").strip()
    expected_registry_revision = str(expected_registry_revision or "").strip()
    if expected_registry_revision and not re.fullmatch(
        r"[0-9a-f]{64}", expected_registry_revision
    ):
        raise ValueError("expected_registry_revision 必须是 SHA-256 十六进制摘要。")
    snapshot_start_new = bool(
        migration_record_decision == "start_new"
        and expected_registry_revision
        and not selected_registry_record_id
    )
    selected_record_decision = bool(
        migration_record_decision
        and selected_registry_record_id
        and not expected_registry_revision
    )
    if migration_record_decision and not (
        snapshot_start_new or selected_record_decision
    ):
        raise ValueError(
            "迁移记录续接必须携带单记录 ID 或多记录 Registry 修订快照，且不能同时携带。"
        )
    if not migration_record_decision and (
        selected_registry_record_id or expected_registry_revision
    ):
        raise ValueError("迁移记录续接参数缺少 migration_record_decision。")

    language_result = migration_common.detect_language(request_text)
    language = language_result["language"]
    try:
        import registry_service

        registry_result = registry_service.registry_inspect_migration_entry(language)
    except (OSError, RuntimeError) as exc:
        raise MigrationEntryRegistryIntegrityError(str(exc)) from exc
    registry_revision = str(registry_result.get("registry_revision") or "")
    if not re.fullmatch(r"[0-9a-f]{64}", registry_revision):
        raise MigrationEntryRegistryIntegrityError(
            "inspect_migration_context Registry revision 缺失或格式无效。"
        )

    entry_route = registry_result.get("entry_route")
    entry_route = entry_route if isinstance(entry_route, dict) else {}
    entry_route_kind = str(entry_route.get("kind") or "ambiguous")
    registry_sources = registry_result.get("sources")
    registry_sources = registry_sources if isinstance(registry_sources, list) else []
    unfinished_sources = [
        record
        for record in registry_sources
        if isinstance(record, dict) and record.get("resume_stage") is not None
    ]
    selected_records = [
        record
        for record in unfinished_sources
        if str(record.get("id") or "") == selected_registry_record_id
    ]
    if selected_registry_record_id and len(selected_records) != 1:
        raise ValueError(
            "所选 Migration Registry 记录已不存在或不再是未完成状态，请重新选择。"
        )
    if expected_registry_revision and registry_revision != expected_registry_revision:
        raise ValueError("Migration Registry 已发生变化，请重新选择迁移记录。")
    if migration_record_decision == "start_new":
        valid_single_choice = (
            selected_record_decision
            and entry_route_kind == "single_unfinished"
            and len(unfinished_sources) == 1
        )
        valid_snapshot_choice = (
            snapshot_start_new
            and entry_route_kind in {
                "empty", "completed_only", "single_unfinished", "ambiguous"
            }
        )
        if not (valid_single_choice or valid_snapshot_choice):
            raise ValueError("start_new 续接的未完成记录选择边界已发生变化。")
    start_new_arguments: Dict[str, Any] = {}
    if migration_record_decision == "start_new":
        start_new_arguments["migration_record_decision"] = "start_new"
        if snapshot_start_new:
            start_new_arguments["expected_registry_revision"] = expected_registry_revision
        else:
            start_new_arguments["selected_registry_record_id"] = selected_registry_record_id
    context = {
        "request_text": _stage1_continuation_text(language),
        "source_access": source_access,
    }
    if target_region_id:
        context["target_region_id"] = target_region_id
    if source_os_type:
        context["source_os_type"] = source_os_type
    if manual_reason:
        context["manual_reason"] = manual_reason

    if entry_route.get("reply_required") is True and not migration_record_decision:
        candidates = entry_route.get("candidates", [])
        candidates = candidates if isinstance(candidates, list) else []
        accepted_values = [
            str(candidate.get("index"))
            for candidate in candidates
            if isinstance(candidate, dict)
        ]
        start_new_reply = str(entry_route.get("start_new_reply") or "")
        if start_new_reply:
            accepted_values.append(start_new_reply)
        return {
            "ok": True,
            "status": "user_choice_required",
            "schema_version": 1,
            "basic_infos": {
                "language": language,
                "prompt_instruction": language_result["prompt_instruction"],
                "source_access": source_access,
                "target_region_id": target_region_id,
                "captured_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            },
            "migration_registry": {
                "status": "available",
                "revision": registry_revision,
                "entry_route": entry_route.get("kind", "ambiguous"),
                "candidates": entry_route.get("candidates", []),
            },
            "initialization": {
                "required": False,
                "reason_code": "REGISTRY_SELECTION_REQUIRED",
            },
            "message": registry_result.get("message", ""),
            **entry_views._stage1_terminal_boundary(
                "registry_list.entry_route.message"
            ),
            "next_step": migration_common._stage1_user_input_next_step(
                "select_registry_record",
                {
                    "registry_record_selection": {
                        "source": "exact_latest_user_message",
                        "accepted_values": accepted_values,
                    }
                },
                "REGISTRY_SELECTION_REQUIRED",
                _stage1_registry_selection_continuations(
                    candidates=candidates,
                    context=context,
                    registry_revision=registry_revision,
                    language=language,
                ),
            ),
        }

    credentials_result = credential_ops.detect_credentials()
    platform_result = host_execution.detect_platform() if source_access != "manual" else {}
    machine_fingerprint = (
        _local_machine_fingerprint(platform_result)
        if source_access != "manual"
        else ""
    )
    ecs_metadata = platform_result.get("ecs_metadata")
    ecs_metadata = ecs_metadata if isinstance(ecs_metadata, dict) else {}
    disk_infos = (
        _entry_disk_snapshot()
        if source_access != "manual"
        else {
            "status": "not_collected",
            "authority": "manual_import_pending",
            "system_disk_gb": None,
            "data_disks": [],
        }
    )
    exact_matches = []
    expected_context = (
        {
            "source_access": "local",
            "target_region_id": target_region_id,
            "machine_fingerprint": machine_fingerprint,
        }
        if source_access == "local"
        else {}
    )
    if source_access != "unknown" and target_region_id:
        for record in unfinished_sources:
            entry_context = record.get("entry_context")
            connection = record.get("connection")
            connection = connection if isinstance(connection, dict) else {}
            # A remote method and region do not identify a source. SSH identity
            # is checked by the initializer; manual import needs an explicit choice.
            legacy_match = (
                source_access == "local"
                and not entry_context
                and connection.get("method") == source_access
                and record.get("region_id") == target_region_id
            )
            if (
                expected_context
                and registry_service.entry_context_matches_record_region(
                    record,
                    expected_context,
                    target_region_id,
                )
            ) or legacy_match:
                exact_matches.append(record)
    if migration_record_decision == "resume_existing":
        exact_matches = selected_records
    elif (
        migration_record_decision == "start_new"
        and exact_matches
        and not snapshot_start_new
    ):
        raise ValueError(
            "所选记录现已与当前迁移上下文完全匹配，请重新检查并恢复该记录。"
        )

    credential_method = credentials_result.get("method")
    credential_status = (
        "configured"
        if credential_method == "access_token"
        else "invalid"
        if credential_method == "invalid"
        else "missing"
    )
    basic_infos = {
        "language": language,
        "prompt_instruction": language_result["prompt_instruction"],
        "source_access": source_access,
        "target_region_id": target_region_id,
        "source_os_type": source_os_type,
        "captured_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    system_infos = {
        "status": (
            "not_collected" if source_access == "manual" else "available"
        ),
        "platform": platform_result.get("os_type", ""),
        "architecture": platform_result.get("architecture", ""),
        "is_privileged": bool(platform_result.get("is_privileged")),
        "is_ecs": bool(platform_result.get("is_ecs")),
        "ecs_region_id": str(ecs_metadata.get("region_id") or ""),
        "smc_client_installed": bool(platform_result.get("smc_client_installed")),
        "smc_client_status": platform_result.get("smc_client_status"),
        "disk_infos": disk_infos,
    }
    credentials = {
        "status": credential_status,
        "credential_type": "smc_activation_token",
    }
    migration_registry = {
        "status": "available",
        "revision": registry_revision,
        "entry_route": entry_route.get("kind", "empty"),
        "exact_match": (
            {key: exact_matches[0].get(key) for key in (
                "id", "stage", "stage_key", "stage_state", "resume_stage", "status"
            )}
            if len(exact_matches) == 1
            else None
        ),
        "unfinished_candidates": entry_route.get("candidates", []),
    }
    common = {
        "schema_version": 1,
        "basic_infos": basic_infos,
        "system_infos": system_infos,
        "credentials": credentials,
        "migration_registry": migration_registry,
    }

    windows_agent = platform_result.get("os_type") == "windows"
    if (source_access == "ssh" and (windows_agent or source_os_type == "windows")
            and migration_record_decision != "resume_existing"):
        manual_reason = "windows_agent" if windows_agent else "windows_source"
        reason = manual_reason + "_unsupported"
        reply = entry_views._stage1_message(language, "手动导入", "Manual import")
        subject = "当前助手运行在 Windows 上" if windows_agent else "远程迁移源是 Windows"
        subject_en = "The assistant runs on Windows" if windows_agent else "The remote source runs Windows"
        manual = migration_common._stage1_command_next_step(
            "inspect_migration_context",
            {
                **context,
                "source_access": "manual",
                "source_os_type": source_os_type,
                "manual_reason": manual_reason,
                **start_new_arguments,
            },
            "MANUAL_IMPORT_SELECTED",
        )
        return {
            **common,
            "ok": True,
            "status": "user_choice_required",
            "initialization": {"required": False, "reason_code": reason},
            "message": entry_views._stage1_message(
                language,
                f"{subject}，不支持通过 SSH 自动导入。无需提供 SSH 凭据。"
                f"如需在源机运行导入脚本，请回复“{reply}”。",
                f"{subject_en}. Automatic SSH import is not supported. "
                f"No SSH credentials are needed. Reply “{reply}” to use a script on the source.",
            ),
            **entry_views._stage1_terminal_boundary("inspect_migration_context.manual_import.message"),
            "next_step": migration_common._stage1_user_input_next_step(
                "collect_missing_information",
                {"fields": ["source_access"]},
                reason,
                {"provided": {"accepted_user_replies": [reply], "next_step": manual}},
            ),
        }

    if source_access in {"ssh", "manual"} and credential_status != "configured":
        return {
            **common,
            "ok": True,
            "status": "credential_required",
            "initialization": {
                "required": False,
                "reason_code": "SMC_ACTIVATION_TOKEN_REQUIRED",
            },
            "message": entry_views._stage1_message(
                language,
                "请提供完整的 SMC 激活码 ID 和 Code，配置完成后即可继续。",
                "Provide the complete SMC activation-token ID and code to continue.",
            ),
            **entry_views._stage1_terminal_boundary(
                "inspect_migration_context.credential_required.message"
            ),
            "next_step": migration_common._stage1_user_input_next_step(
                "provide_required_input",
                {"fields": ["access_token_id", "access_token_code"]},
                "SMC_ACTIVATION_TOKEN_REQUIRED",
            ),
        }

    if (
        migration_record_decision == "resume_existing"
        and credential_status == "configured"
    ):
        record = selected_records[0]
        return {
            **common,
            "ok": True,
            "status": "resume_existing",
            "initialization": {
                "required": False,
                "reason_code": "EXPLICIT_UNFINISHED_RECORD_SELECTED",
            },
            "next_step": _stage1_resume_record_next_step(
                record,
                language,
                str(ecs_metadata.get("region_id") or ""),
            ),
            "assistant_turn_terminal": False,
        }

    # Collect missing facts first, then resolve the existing record before writing.
    recheck_manual = (
        source_access == "manual" and bool(unfinished_sources) and not start_new_arguments
    )
    platform_field = "source_os_type" if recheck_manual else "os_type"
    required_inputs = []
    if source_access == "unknown":
        required_inputs.append("source_access")
    if not target_region_id:
        required_inputs.append("target_region_id")
    if source_access == "ssh":
        required_inputs.extend(["host", "os_type", "auth_type"])
    elif source_access == "manual" and not source_os_type:
        required_inputs.append(platform_field)
    if required_inputs:
        if source_access == "ssh":
            ssh_items_zh = []
            ssh_items_en = []
            if "target_region_id" in required_inputs:
                ssh_items_zh.append("目标地域（例如上海、北京）")
                ssh_items_en.append(
                    "Target region (for example, Shanghai or Beijing)"
                )
            ssh_items_zh.extend([
                "迁移源地址（IP 或主机名）",
                "迁移源操作系统（Linux 或 Windows）",
                "SSH 用户名（默认 root）",
                "SSH 端口（默认 22）",
                "SSH 认证方式（密码、私钥或免密）；迁移源为 Linux 时，按认证方式一并提供密码或运行助手机器上的私钥绝对路径；迁移源为 Windows 或无法使用 SSH 时，无需提供 SSH 凭据。",
            ])
            ssh_items_en.extend([
                "Source address (IP address or hostname)",
                "Source operating system (Linux or Windows)",
                "SSH username (default: root)",
                "SSH port (default: 22)",
                "SSH authentication (password, private key, or passwordless); for a Linux source, include the password or the absolute private-key path on the assistant host when applicable. Do not provide SSH credentials for a Windows source or when SSH is unavailable.",
            ])
            message = entry_views._stage1_message(
                language,
                "### 需要补充迁移信息\n\n请一次提供以下信息：\n"
                + "\n".join(f"- {item}" for item in ssh_items_zh),
                "### Migration information required\n\nProvide all of the following in one reply:\n"
                + "\n".join(f"- {item}" for item in ssh_items_en),
            )
            fixed_arguments = {
                "source_access": "ssh",
                "locked_language": language,
                "machine_fingerprint": machine_fingerprint,
                **start_new_arguments,
            }
            if target_region_id:
                fixed_arguments["target_region_id"] = target_region_id
            required_input = {
                "fields": required_inputs,
                "defaults": {"user": "root", "port": 22},
                "conditional": {
                    "password": "required_when_auth_type_password",
                    "key_file": "required_when_auth_type_key",
                },
            }
            continuations = {
                "provided": {
                    "next_step": {
                        "kind": "command",
                        "name": "initialize_migration_context",
                        "launcher": "smc",
                        "tool": "initialize_migration_context",
                        "arguments": fixed_arguments,
                        "required_input": required_input,
                        "reason_code": "SSH_CONTEXT_PROVIDED",
                    }
                }
            }
        else:
            labels_zh = {
                "source_access": "迁移源位置（本机、SSH 远程机器或手动导入）",
                "target_region_id": "目标地域（例如上海、北京）",
                platform_field: "用于生成手动导入脚本的平台（Linux 或 Windows）",
            }
            labels_en = {
                "source_access": "source location (local, remote over SSH, or manual import)",
                "target_region_id": "target region (for example, Shanghai or Beijing)",
                platform_field: "platform for the manual import script (Linux or Windows)",
            }
            message = entry_views._stage1_message(
                language,
                "### 需要补充迁移信息\n\n请一次提供："
                + "、".join(labels_zh[name] for name in required_inputs)
                + "。",
                "### Migration information required\n\nPlease provide: "
                + ", ".join(labels_en[name] for name in required_inputs)
                + ".",
            )
            required_input = {"fields": required_inputs}
            if source_access == "manual" and not recheck_manual:
                fixed_arguments = {
                    "source_access": "manual",
                    "locked_language": language,
                    "manual_context_id": f"manual-{uuid.uuid4().hex}",
                    "reason": manual_reason or "ssh_unreachable",
                    **start_new_arguments,
                }
                if target_region_id:
                    fixed_arguments["target_region_id"] = target_region_id
                if source_os_type:
                    fixed_arguments["os_type"] = source_os_type
                continuations = {
                    "provided": {
                        "next_step": {
                            "kind": "command",
                            "name": "initialize_migration_context",
                            "launcher": "smc",
                            "tool": "initialize_migration_context",
                            "arguments": fixed_arguments,
                            "required_input": required_input,
                            "reason_code": "MANUAL_CONTEXT_PROVIDED",
                        }
                    }
                }
            else:
                fixed_arguments = {**context, **start_new_arguments}
                for field in required_inputs:
                    fixed_arguments.pop(field, None)
                step = migration_common._stage1_command_next_step(
                    "inspect_migration_context", fixed_arguments, "NEW_MIGRATION_CONTEXT_PROVIDED"
                )
                step["required_input"] = required_input
                continuations = {"provided": {"next_step": step}}
        return {
            **common,
            "ok": False,
            "status": "missing_information",
            "error_code": "MIGRATION_CONTEXT_REQUIRED",
            "fatal": False,
            "retryable": True,
            "required_inputs": required_inputs,
            "initialization": {
                "required": False,
                "reason_code": "MISSING_REQUIRED_CONTEXT",
            },
            "message": message,
            **entry_views._stage1_terminal_boundary(
                "inspect_migration_context.missing_information.message"
            ),
            "next_step": migration_common._stage1_user_input_next_step(
                "collect_missing_information",
                required_input,
                "MISSING_REQUIRED_CONTEXT",
                continuations,
            ),
        }

    if source_access == "ssh":
        return {
            **common,
            "ok": True,
            "status": "compatibility_route",
            "initialization": {
                "required": False,
                "reason_code": "SSH_COMPATIBILITY_ROUTE",
            },
            "next_step": {
                "kind": "workflow_route",
                "name": "use_existing_remote_workflow",
                "required_input": {
                    "source_access": source_access,
                    "target_region_id": target_region_id,
                    "locked_language": language,
                },
                "reason_code": "SSH_COMPATIBILITY_ROUTE",
            },
            "assistant_turn_terminal": False,
        }

    if credential_status != "configured":
        return {
            **common,
            "ok": True,
            "status": "credential_required",
            "initialization": {
                "required": False,
                "reason_code": "SMC_ACTIVATION_TOKEN_REQUIRED",
            },
            "message": entry_views._stage1_message(
                language,
                "请提供完整的 SMC 激活码 ID 和 Code，配置完成后即可继续。",
                "Provide the complete SMC activation-token ID and code to continue.",
            ),
            **entry_views._stage1_terminal_boundary(
                "inspect_migration_context.credential_required.message"
            ),
            "next_step": migration_common._stage1_user_input_next_step(
                "provide_required_input",
                {"fields": ["access_token_id", "access_token_code"]},
                "SMC_ACTIVATION_TOKEN_REQUIRED",
            ),
        }

    if len(exact_matches) > 1 and not snapshot_start_new:
        return {
            **common,
            "ok": True,
            "status": "user_choice_required",
            "initialization": {
                "required": False,
                "reason_code": "MULTIPLE_EXACT_UNFINISHED_RECORDS",
            },
            "message": entry_views._stage1_message(
                language,
                "发现多条完全匹配的未完成迁移记录，请先选择要恢复的记录。",
                "Multiple exact unfinished migration records were found. Select one record to resume.",
            ),
            **entry_views._stage1_terminal_boundary(
                "inspect_migration_context.multiple_matches.message"
            ),
            "next_step": migration_common._stage1_user_input_next_step(
                "select_registry_record",
                {"fields": ["registry_record_selection"]},
                "MULTIPLE_EXACT_UNFINISHED_RECORDS",
            ),
        }

    if len(exact_matches) == 1 and not snapshot_start_new:
        record = exact_matches[0]
        return {
            **common,
            "ok": True,
            "status": "resume_existing",
            "initialization": {
                "required": False,
                "reason_code": "EXACT_UNFINISHED_RECORD_FOUND",
            },
            "next_step": _stage1_resume_record_next_step(
                record,
                language,
                str(ecs_metadata.get("region_id") or ""),
            ),
            "assistant_turn_terminal": False,
        }

    if unfinished_sources and migration_record_decision != "start_new":
        candidates = entry_route.get("candidates", [])
        candidates = candidates if isinstance(candidates, list) else []
        if len(candidates) != 1 or not isinstance(candidates[0], dict):
            raise NextStepContractError(
                "REGISTRY_MISMATCH_RESULT_INVALID: 单条未完成记录缺少固定候选信息。"
            )
        record_id = str(candidates[0].get("record_id") or "")
        resume_reply = "resume existing" if language == "en-US" else "恢复原记录"
        start_new_reply = (
            "start new migration" if language == "en-US" else "开始新迁移"
        )
        fixed_arguments = {
            decision: _stage1_inspection_reentry_arguments(
                context,
                migration_record_decision=decision,
                selected_registry_record_id=record_id,
            )
            for decision in ("resume_existing", "start_new")
        }
        return {
            **common,
            "ok": True,
            "status": "user_choice_required",
            "initialization": {
                "required": False,
                "reason_code": "UNFINISHED_RECORD_MISMATCH",
            },
            "message": _render_stage1_record_mismatch_choice(
                candidates[0], language
            ),
            **entry_views._stage1_terminal_boundary(
                "inspect_migration_context.record_mismatch.message"
            ),
            "next_step": migration_common._stage1_user_input_next_step(
                "choose_existing_or_new_migration",
                {
                    "migration_record_decision": {
                        "source": "exact_latest_user_message",
                        "accepted_values": [resume_reply, start_new_reply],
                    }
                },
                "UNFINISHED_RECORD_MISMATCH",
                {
                    "resume_existing": {
                        "accepted_user_replies": [resume_reply],
                        "next_step": migration_common._stage1_command_next_step(
                            "inspect_migration_context",
                            fixed_arguments["resume_existing"],
                            "RESUME_EXISTING_RECORD_CONFIRMED",
                        ),
                    },
                    "start_new": {
                        "accepted_user_replies": [start_new_reply],
                        "next_step": migration_common._stage1_command_next_step(
                            "inspect_migration_context",
                            fixed_arguments["start_new"],
                            "START_NEW_MIGRATION_CONFIRMED",
                        ),
                    },
                },
            ),
        }

    initialize_args: Dict[str, Any] = {
        "source_access": source_access,
        "target_region_id": target_region_id,
        "locked_language": language,
    }
    if source_access == "manual":
        initialize_args.update({
            "manual_context_id": f"manual-{uuid.uuid4().hex}",
            "os_type": source_os_type,
            "reason": manual_reason or "ssh_unreachable",
        })
    else:
        initialize_args.update({
            "machine_fingerprint": machine_fingerprint,
            "os_type": str(platform_result.get("os_type") or ""),
        })
    if source_access == "local" and ecs_metadata.get("region_id"):
        initialize_args["source_region"] = str(ecs_metadata["region_id"])
    initialize_args.update(start_new_arguments)
    return {
        **common,
        "ok": True,
        "status": "success",
        "initialization": {
            "required": True,
            "reason_code": "NO_MATCHING_RECORD",
        },
        "next_step": migration_common._stage1_command_next_step(
            "initialize_migration_context",
            initialize_args,
            "NO_MATCHING_RECORD",
        ),
        "assistant_turn_terminal": False,
    }


def resume_migration_record(
    registry_record_id: str,
    locked_language: str,
) -> Dict[str, Any]:
    """Resume one selected Stage 3-7 record through the existing mainline."""
    import registry_service

    language = migration_common._validate_monitor_language(locked_language)
    if not isinstance(registry_record_id, str) or not registry_record_id.strip():
        raise ValueError("registry_record_id 不能为空。")
    record = registry_service.registry_load(registry_record_id)
    resume_stage = record.get("resume_stage")
    if resume_stage is None:
        return entry_views._resume_record_blocked_result(
            error_code="WORKFLOW_ALREADY_COMPLETED",
            resume_stage=resume_stage,
            reason_zh="该迁移记录已完成，没有可恢复的阶段",
            reason_en="This migration record is already complete and has no resumable stage",
            next_zh="如需迁移其他机器或地域，请开始一条新迁移",
            next_en="Start a new migration for another source or target region",
            language=language,
        )
    if (
        not isinstance(resume_stage, int)
        or isinstance(resume_stage, bool)
        or resume_stage not in {3, 4, 5, 6, 7}
    ):
        return entry_views._resume_record_blocked_result(
            error_code="REGISTRY_RESUME_STAGE_INVALID",
            resume_stage=resume_stage,
            reason_zh="记录不属于可由此恢复入口处理的 Stage 3–7",
            reason_en="The record is not at a Stage 3-7 resume boundary handled by this entry",
            next_zh="重新发起迁移请求，让入口按当前 Registry 阶段重新路由",
            next_en="Start the migration request again so the entry can route from the current Registry stage",
            language=language,
        )
    job_id = str(record.get("job_id") or "").strip()
    region_id = str(record.get("region_id") or "").strip()
    if not job_id or not region_id:
        missing_zh = []
        missing_en = []
        if not job_id:
            missing_zh.append("任务 ID")
            missing_en.append("job ID")
        if not region_id:
            missing_zh.append("目标地域")
            missing_en.append("target region")
        return entry_views._resume_record_blocked_result(
            error_code="REGISTRY_RESUME_CONTEXT_REQUIRED",
            resume_stage=resume_stage,
            reason_zh=f"Registry 缺少精确绑定（{'、'.join(missing_zh)}）",
            reason_en=(
                "The Registry record lacks an exact binding "
                f"({', '.join(missing_en)})"
            ),
            next_zh="先修复该记录的稳定任务与地域绑定，再恢复迁移",
            next_en="Repair the record's stable job and region binding before resuming",
            language=language,
        )

    result = migration_monitor.query_workflow_progress(
        job_id=job_id,
        region_id=region_id,
        locked_language=language,
    )
    if (
        result.get("error_code") == "SMC_QUERY_FAILED"
        and resume_stage in {4, 5, 6}
    ):
        client = credential_ops._get_roa_client()
        try:
            job_queries._find_replication_job(client, job_id, region_id)
        except ValueError as exc:
            if str(exc) == f"未找到迁移任务: {job_id}":
                return migration_jobs.reset_deleted_job(
                    job_id=job_id,
                    region_id=region_id,
                    registry_record_id=registry_record_id,
                    locked_language=language,
                )
            runtime_logging.log.warning("[resume_migration_record] 任务缺失复核未确认删除: %s", exc)
        except Exception as exc:
            runtime_logging.log.warning("[resume_migration_record] 任务缺失复核失败: %s", exc)
    return result


def initialize_migration_context(
    source_access: str,
    target_region_id: str,
    locked_language: str,
    expected_registry_revision: str = "",
    migration_record_decision: str = "",
    selected_registry_record_id: str = "",
    machine_fingerprint: str = "",
    manual_context_id: str = "",
    os_type: str = "",
    source_region: str = "",
    reason: str = "",
    host: str = "",
    user: str = "root",
    port: int = 22,
    auth_type: str = "",
    password: str = "",
    key_file: str = "",
) -> Dict[str, Any]:
    """Atomically initialize or reuse one local, SSH, or manual Stage 1 record."""
    language = migration_common._validate_monitor_language(locked_language)
    if source_region and not re.fullmatch(
        r"[a-z]{2}(?:-[a-z0-9]+)+", source_region
    ):
        raise ValueError("source_region 必须是规范地域 ID。")
    generated_manual_script: Optional[Dict[str, Any]] = None
    if source_access == "ssh" and str(os_type).strip().lower() == "windows":
        # The source OS may arrive with the connection details. Reuse the same
        # read-only choice boundary without forwarding any connection material.
        if migration_record_decision not in {"", "start_new"}:
            raise ValueError("初始化只允许 start_new 续接。")
        return inspect_migration_context(
            request_text=_stage1_continuation_text(language),
            source_access="ssh",
            target_region_id=target_region_id,
            source_os_type="windows",
            migration_record_decision=migration_record_decision,
            selected_registry_record_id=selected_registry_record_id,
            expected_registry_revision=expected_registry_revision,
        )
    manual_reason_args = (
        {"manual_reason": reason} if reason in {"windows_agent", "windows_source"} else {}
    )
    if source_access == "manual":
        generated_manual_script = source_operations.generate_import_script(
            os_type=os_type,
            locked_language=language,
        )
        if generated_manual_script.get("status") != "success":
            return {
                "ok": False,
                "status": "blocked",
                "error_code": "MANUAL_IMPORT_SCRIPT_FAILED",
                "fatal": False,
                "retryable": True,
                "message": str(
                    generated_manual_script.get("message")
                    or generated_manual_script.get("error")
                    or "Manual import script generation failed."
                ),
                "next_step": migration_common._stage1_command_next_step(
                    "inspect_migration_context",
                    {
                        "request_text": entry_views._stage1_message(
                            language,
                            "继续手动导入迁移源",
                            "Continue the manual source import",
                        ),
                        "source_access": "manual",
                        "target_region_id": target_region_id,
                        "source_os_type": os_type,
                        **manual_reason_args,
                    },
                    "MANUAL_IMPORT_SCRIPT_FAILED",
                ),
                **entry_views._stage1_terminal_boundary(
                    "initialize_migration_context.message"
                ),
            }
    import registry_service

    initialize_args: Dict[str, Any] = {
        "source_access": source_access,
        "target_region_id": target_region_id,
        "expected_registry_revision": expected_registry_revision,
        "os_type": os_type,
    }
    if migration_record_decision:
        initialize_args.update({
            "migration_record_decision": migration_record_decision,
            "selected_registry_record_id": selected_registry_record_id,
        })
    if source_access == "manual":
        initialize_args.update({
            "manual_context_id": manual_context_id,
            "reason": reason,
        })
    else:
        initialize_args.update({
            "machine_fingerprint": machine_fingerprint,
            "platform": os_type if source_access == "local" else "",
        })
    if source_access == "ssh":
        initialize_args.update({
            "host": host,
            "user": user,
            "port": port,
            "auth_type": auth_type,
            "password": password,
            "key_file": key_file,
        })
    result = registry_service.initialize_migration_record(**initialize_args)
    if result.get("status") == "stale_migration_context":
        inspect_args = {
            "request_text": entry_views._stage1_message(
                language,
                "继续刚才的迁移",
                "Continue the migration request",
            ),
            "source_access": source_access,
            "target_region_id": target_region_id,
        }
        if source_access == "manual":
            inspect_args["source_os_type"] = os_type
            inspect_args.update(manual_reason_args)
        return {
            "ok": False,
            "status": "stale_migration_context",
            "error_code": "STALE_MIGRATION_CONTEXT",
            "fatal": False,
            "retryable": True,
            "initialized": False,
            "reused_existing": False,
            "current_registry_revision": result.get(
                "current_registry_revision", ""
            ),
            "next_step": migration_common._stage1_command_next_step(
                "inspect_migration_context",
                inspect_args,
                str(result.get("reason_code") or "REGISTRY_REVISION_CHANGED"),
            ),
            "assistant_turn_terminal": False,
        }

    record = result.get("record")
    record = record if isinstance(record, dict) else {}
    record_id = str(record.get("id") or "")
    if not record_id:
        raise NextStepContractError(
            "MIGRATION_CONTEXT_RESULT_INVALID: Registry 初始化结果缺少记录 ID。"
        )
    plan_args: Dict[str, Any] = {
        "registry_record_id": record_id,
        "locked_language": language,
        "net_mode": 0,
        "test_run": "only_test",
    }
    if source_region:
        plan_args["source_region"] = source_region
    if source_access == "manual":
        generated = generated_manual_script or {}
        required_input = {"fields": ["manual_source_id"]}
        continuation = {
            "kind": "command",
            "name": "prepare_migration_plan",
            "launcher": "smc",
            "tool": "prepare_migration_plan",
            "arguments": plan_args,
            "required_input": required_input,
            "reason_code": "MANUAL_SOURCE_ID_PROVIDED",
        }
        return {
            "ok": True,
            "status": "manual_action_required",
            "initialized": bool(result.get("initialized")),
            "reused_existing": bool(result.get("reused_existing")),
            "registry_record_id": record_id,
            "registry_revision": result.get("registry_revision", ""),
            "completed_operations": [
                "registry_initialize_migration",
                "connection_save",
                "generate_import_script",
            ],
            "message": str(generated["message"]),
            "assistant_turn_terminal": True,
            "additional_launcher_operations_allowed": False,
            "launcher_operation_budget_remaining": 0,
            "requires_new_user_message": True,
            "next_operation": "wait_for_manual_import_result",
            "next_allowed_operations": [],
            "message_contract": generated.get("message_contract"),
            "next_step": migration_common._stage1_user_input_next_step(
                "wait_for_manual_import_result",
                required_input,
                "MANUAL_SOURCE_ID_REQUIRED",
                {"provided": {"next_step": continuation}},
            ),
        }
    return {
        "ok": True,
        "status": result.get("status", "initialized"),
        "initialized": bool(result.get("initialized")),
        "reused_existing": bool(result.get("reused_existing")),
        "registry_record_id": record_id,
        "registry_revision": result.get("registry_revision", ""),
        "completed_operations": (
            ["registry_initialize_migration", "connection_save"]
            if source_access == "ssh"
            else ["registry_initialize_migration"]
        ),
        "next_step": migration_common._stage1_command_next_step(
            "prepare_migration_plan",
            plan_args,
            (
                "EXISTING_CONTEXT_REUSED"
                if result.get("reused_existing")
                else "MIGRATION_CONTEXT_INITIALIZED"
            ),
        ),
        "assistant_turn_terminal": False,
    }


def diagnose_runtime() -> dict:
    """诊断 Skill launcher 与 Python runtime，替代 Agent 直接探测 python/py/where/smc.cmd。"""
    script_dir = Path(__file__).resolve().parent
    skill_dir = script_dir.parent
    platform_root = skill_dir.parent.parent.parent
    candidates = [
        skill_dir / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python"),
        skill_dir / "runtime" / "python" / ("python.exe" if sys.platform == "win32" else "python"),
        platform_root / "runtime" / "python" / ("python.exe" if sys.platform == "win32" else "python"),
    ]
    launchers = [script_dir / name for name in ("smc.cmd", "registry.cmd", "smc.sh", "registry.sh")]
    return {
        "status": "success",
        "sys_executable": sys.executable,
        "python_version": sys.version.split()[0],
        "platform": sys.platform,
        "script_dir": str(script_dir),
        "skill_dir": str(skill_dir),
        "python_candidates": [{"path": str(path), "exists": path.exists()} for path in candidates],
        "launchers": [{"path": str(path), "exists": path.exists()} for path in launchers],
    }
