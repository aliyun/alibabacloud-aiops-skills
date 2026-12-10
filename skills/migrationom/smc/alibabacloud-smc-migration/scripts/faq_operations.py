"""Faq operations: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

from typing import Dict, Any, List
import runtime_logging
import migration_common


def _faq_source_line(
    source_refs: List[Dict[str, Any]],
    language: str,
) -> str:
    links: List[str] = []
    seen = set()
    for source_ref in source_refs:
        url = str(source_ref.get("source_url") or "").strip()
        if not url or url in seen:
            continue
        seen.add(url)
        section_path = source_ref.get("section_path") or []
        section = str(section_path[-1] if section_path else "SMC")
        updated = str(source_ref.get("source_updated_at") or "").strip()
        if language == "en-US":
            label = "Official SMC documentation"
            suffix = f" (updated {updated})" if updated else ""
        else:
            label = f"阿里云SMC官网：{section}"
            suffix = f"（更新时间：{updated}）" if updated else ""
        links.append(f"[{label}]({url}){suffix}")
    if not links:
        return "Official source metadata unavailable" if language == "en-US" else "官网来源元数据不可用"
    prefix = "Source" if language == "en-US" else "来源"
    return f"{prefix}：" + "；".join(links)


def _render_smc_faq_message(
    resolution: Dict[str, Any],
    language: str,
) -> str:
    status = str(resolution.get("resolution_status") or "evidence_insufficient")
    if status == "scope_boundary":
        title = (
            "### SMC FAQ Scope Boundary"
            if language == "en-US"
            else "### SMC FAQ范围边界"
        )
        return "\n\n".join(
            [title, str(resolution.get("message") or "").strip()]
        )
    if status != "matched":
        if language == "en-US":
            return "\n\n".join([
                "### No Verified SMC FAQ Answer Found",
                "No verified entry matched this question. Please specify the Server migration feature or resource you are asking about.",
            ])
        return "\n\n".join([
            "### 未匹配到已核实条目",
            "请补充你想了解的服务器迁移功能或资源名称。",
        ])

    lines = [
        "### SMC Server Migration FAQ"
        if language == "en-US"
        else "### SMC服务器迁移 FAQ",
        "",
        (
            "Scope: agent-based Server migration (job_type=0)."
            if language == "en-US"
            else "适用范围：服务器有代理迁移（Server，job_type=0）。"
        ),
    ]
    for ordinal, item in enumerate(resolution.get("items") or [], start=1):
        title = (
            f"Verified SMC guidance {ordinal}"
            if language == "en-US"
            else str(item.get("title") or item.get("knowledge_id") or "SMC")
        )
        answer = str(item.get("answer_text") or "").strip()
        lines.extend(
            [
                "",
                f"#### {title}",
                "",
                answer,
                "",
                _faq_source_line(item.get("source_refs") or [], language),
            ]
        )
    return "\n".join(lines).strip()


def answer_smc_faq(
    question: str,
    locked_language: str,
) -> Dict[str, Any]:
    """Return one deterministic Server FAQ answer without model synthesis."""
    language = migration_common._validate_monitor_language(locked_language)
    try:
        from knowledge_resolver import get_knowledge_resolver

        resolution = get_knowledge_resolver().resolve_faq(question, language)
    except Exception as exc:
        runtime_logging.log.error("[answer_smc_faq] Bundle validation failed: %s", exc)
        message = (
            "The packaged SMC knowledge Bundle failed validation, so no FAQ answer was generated. Reinstall or update this Skill before retrying."
            if language == "en-US"
            else "打包的SMC知识Bundle校验失败，本次未生成FAQ答案。请重新安装或更新本Skill后再试。"
        )
        return {
            "ok": False,
            "status": "error",
            "error_code": "FAQ_BUNDLE_UNAVAILABLE",
            "fatal": False,
            "retryable": False,
            "assistant_turn_terminal": True,
            "additional_launcher_operations_allowed": False,
            "launcher_operation_budget_remaining": 0,
            "next_step": {
                "kind": "render",
                "name": "faq_bundle_unavailable",
                "required_input": {},
                "reason_code": "FAQ_BUNDLE_UNAVAILABLE",
            },
            "message_contract": migration_common._terminal_message_contract(
                "answer_smc_faq.message"
            ),
            "message": message,
        }

    resolution_status = str(resolution["resolution_status"])
    if resolution_status == "scope_boundary":
        next_step = {
            "kind": "workflow_route",
            "name": str(resolution.get("route") or "faq_scope_boundary"),
            "required_input": {},
            "reason_code": str(resolution.get("reason_code") or "FAQ_SCOPE_BOUNDARY"),
        }
    else:
        next_step = {
            "kind": "complete",
            "name": (
                "faq_answer_delivered"
                if resolution_status == "matched"
                else "faq_evidence_insufficient"
            ),
            "required_input": {},
            "reason_code": str(
                resolution.get("reason_code") or "FAQ_EVIDENCE_INSUFFICIENT"
            ),
        }
    return {
        "ok": True,
        "status": "success",
        "resolution_status": resolution_status,
        "intent_key": resolution.get("intent_key"),
        "route": resolution.get("route"),
        "knowledge_ids": resolution.get("knowledge_ids") or [],
        "matched_alias": resolution.get("matched_alias"),
        "match_strategy": resolution.get("match_strategy"),
        "match_score": resolution.get("match_score"),
        "match_provenance": resolution.get("match_provenance"),
        "sources": resolution.get("sources") or [],
        "action_policy": "evidence_only",
        "migration_category": "server",
        "job_type": 0,
        "next_step": next_step,
        "assistant_turn_terminal": True,
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
        "message_contract": migration_common._terminal_message_contract(
            "answer_smc_faq.message"
        ),
        "message": _render_smc_faq_message(resolution, language),
    }
