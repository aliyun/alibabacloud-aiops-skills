"""Purpose-specific consent shared by Registry and workflow entry points.

Only the complete code-presented reply authorizes a mutation. Natural-language
intent remains the Agent's responsibility; substring matches are not consent.
"""

from typing import Any


def validate_cost_confirmation(
    confirmation_text: Any,
    *,
    purpose: str,
    auto_running: bool = False,
) -> str:
    """Return normalized evidence or reject without changing workflow state."""
    if not isinstance(confirmation_text, str) or not confirmation_text.strip():
        raise ValueError(
            "COST_CONFIRMATION_EVIDENCE_REQUIRED: 必须原样传入费用消息之后"
            "新收到的用户确认文本。"
        )
    normalized = " ".join(confirmation_text.strip().split())
    if len(normalized) > 200:
        raise ValueError(
            "COST_CONFIRMATION_EVIDENCE_INVALID: 用户确认文本不得超过 200 个字符。"
        )
    if purpose == "create_job" and auto_running:
        accepted = (
            "确认费用并授权演练通过后自动正式迁移",
            "confirm cost and authorize automatic formal migration after test run",
        )
        error_code = "FORMAL_MIGRATION_AUTHORIZATION_MISMATCH"
    elif purpose == "create_job":
        accepted = ("确认费用", "confirm cost")
        error_code = "COST_CONFIRMATION_INTENT_MISMATCH"
    elif purpose == "start_job":
        accepted = ("确认启动", "确认正式迁移", "confirm start")
        error_code = "COST_CONFIRMATION_INTENT_MISMATCH"
    else:
        raise ValueError("COST_CONFIRMATION_PURPOSE_INVALID: 不支持的费用确认用途。")
    if normalized.casefold() not in accepted:
        raise ValueError(
            f"{error_code}: 必须精确回复 {' / '.join(accepted)}；"
            "不得包含否定、引用或其他附加内容。"
        )
    return normalized
