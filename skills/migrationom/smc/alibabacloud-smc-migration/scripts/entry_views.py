"""Entry views: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

from typing import Dict, Any
import migration_common


def _stage1_message(
    language: str,
    chinese: str,
    english: str,
) -> str:
    return english if language == "en-US" else chinese


def _stage1_terminal_boundary(authority: str) -> Dict[str, Any]:
    return {
        "assistant_turn_terminal": True,
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
        "message_contract": {
            "authority": authority,
            "render": "verbatim_terminal",
            "allow_prefix": False,
            "allow_suffix": False,
            "allow_summary": False,
            "allow_reconstruction": False,
        },
    }


def _render_resume_record_blocked_message(
    *,
    resume_stage: Any,
    reason: str,
    next_step: str,
    language: str,
) -> str:
    """Render the fixed terminal boundary for an invalid persisted resume context."""
    stage = (
        f"Stage {resume_stage}"
        if isinstance(resume_stage, int) and not isinstance(resume_stage, bool)
        else ("Not captured" if language == "en-US" else "未获取")
    )
    if language == "en-US":
        return "\n".join((
            "### Migration Record Resume Result",
            "",
            "| Item | Details |",
            "|---|---|",
            f"| Saved resume stage | {stage} |",
            "| Resume status | Automatic resume is blocked |",
            f"| Reason | {reason} |",
            f"| Next | {next_step} |",
        ))
    return "\n".join((
        "### 迁移记录恢复结果",
        "",
        "| 项目 | 内容 |",
        "|---|---|",
        f"| 已保存恢复阶段 | {stage} |",
        "| 恢复状态 | 无法自动恢复 |",
        f"| 原因 | {reason} |",
        f"| 下一步 | {next_step} |",
    ))


def _resume_record_blocked_result(
    *,
    error_code: str,
    resume_stage: Any,
    reason_zh: str,
    reason_en: str,
    next_zh: str,
    next_en: str,
    language: str,
) -> Dict[str, Any]:
    """Return one handled, code-owned resume boundary without another tool call."""
    message = _render_resume_record_blocked_message(
        resume_stage=resume_stage,
        reason=reason_en if language == "en-US" else reason_zh,
        next_step=next_en if language == "en-US" else next_zh,
        language=language,
    )
    return {
        "ok": False,
        "status": "blocked",
        "error_code": error_code,
        "fatal": False,
        "retryable": False,
        "message": message,
        "assistant_turn_terminal": True,
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
        "next_allowed_operations": [],
        "post_result_allowed_tool_names": [],
        "next_step": {
            "kind": "none",
            "name": "",
            "required_input": {},
            "reason_code": error_code,
        },
        "message_contract": migration_common._terminal_message_contract(
            "resume_migration_record.message"
        ),
    }
