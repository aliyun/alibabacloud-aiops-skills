"""Migration common: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import re
from typing import Optional, Dict, Any


def detect_language(request_text: str) -> dict:
    """Choose Chinese or English once from the first migration request."""
    if not isinstance(request_text, str) or not request_text.strip():
        raise ValueError("request_text 必须是首次迁移请求的非空文本。")
    language = (
        "zh-CN"
        if re.search(r"[\u3400-\u4dbf\u4e00-\u9fff]", request_text)
        else "en-US"
    )
    return {
        "status": "success",
        "language": language,
        "prompt_instruction": (
            "请用中文回复。" if language == "zh-CN" else "Reply in English."
        ),
    }


def _stage1_command_next_step(
    tool: str,
    arguments: Dict[str, Any],
    reason_code: str,
) -> Dict[str, Any]:
    """Build the additive executable next-step shape used by Stage 1 facades."""
    return {
        "kind": "command",
        "name": tool,
        "launcher": "smc",
        "tool": tool,
        "arguments": dict(arguments),
        "required_input": dict(arguments),
        "reason_code": reason_code,
    }


def _stage1_user_input_next_step(
    name: str,
    required_input: Dict[str, Any],
    reason_code: str,
    continuations: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    result = {
        "kind": "user_input",
        "name": name,
        "required_input": dict(required_input),
        "reason_code": reason_code,
    }
    if continuations:
        result["continuations"] = dict(continuations)
    return result


_MONITOR_PHASES = {"test_run", "formal"}


_MONITOR_LANGUAGES = {"zh-CN", "en-US"}


def _validate_monitor_language(locked_language: str) -> str:
    if locked_language not in _MONITOR_LANGUAGES:
        raise ValueError("locked_language 必须是 zh-CN 或 en-US。")
    return locked_language


def _validate_monitor_phase(monitor_phase: str) -> str:
    if monitor_phase not in _MONITOR_PHASES:
        raise ValueError("monitor_phase 必须是 test_run 或 formal。")
    return monitor_phase


def _validate_monitor_interval(
    user_interval_seconds: Optional[int],
) -> Optional[int]:
    if user_interval_seconds is None:
        return None
    if (
        not isinstance(user_interval_seconds, int)
        or isinstance(user_interval_seconds, bool)
        or user_interval_seconds <= 0
        or user_interval_seconds > 86400
    ):
        raise ValueError("user_interval_seconds 必须是 1-86400 的整数。")
    return user_interval_seconds


def _terminal_message_contract(authority: str) -> Dict[str, Any]:
    """Describe a complete code-owned assistant message that must not be edited."""
    return {
        "authority": authority,
        "render": "verbatim_terminal",
        "allow_prefix": False,
        "allow_suffix": False,
        "allow_summary": False,
        "allow_reconstruction": False,
    }
