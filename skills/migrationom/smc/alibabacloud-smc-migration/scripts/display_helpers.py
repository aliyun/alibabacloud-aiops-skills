"""Display helpers: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import re
import math
from datetime import datetime, timezone
from typing import Optional, Dict, Any, Tuple
from time_display import format_timestamp_for_display


def _positive_number(value: Any) -> Optional[float]:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or number <= 0:
        return None
    return number


def _non_negative_number(value: Any) -> Optional[float]:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or number < 0:
        return None
    return number


def _sanitize_markdown_cell(value: Any, missing: str) -> str:
    text = str(value or "").strip()
    if not text:
        return missing
    return re.sub(r"\s+", " ", text).replace("|", "\\|")


def _format_display_times(
    values: Dict[str, Any],
    fields: Tuple[str, ...],
) -> Dict[str, str]:
    """Return current-timezone values for display without changing raw time."""
    return {
        field: format_timestamp_for_display(values.get(field))
        for field in fields
    }


def _format_monitor_duration(
    start_time: Any,
    end_time: Any,
    language: str,
) -> str:
    def parse(value: Any) -> Optional[datetime]:
        text = str(value or "").strip()
        if not text:
            return None
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed

    started = parse(start_time)
    ended = parse(end_time)
    if started is None or ended is None or ended < started:
        return "未获取" if language == "zh-CN" else "Not captured"
    total_minutes = int((ended - started).total_seconds() // 60)
    hours, minutes = divmod(total_minutes, 60)
    if language == "zh-CN":
        return f"{hours} 小时 {minutes} 分钟" if hours else f"{minutes} 分钟"
    return f"{hours}h {minutes}m" if hours else f"{minutes}m"


def _estimate_test_run_remaining_minutes(
    start_time: Any,
    *,
    now: Optional[datetime] = None,
) -> int:
    """Return the code-owned five-minute test-run display heuristic."""
    text = str(start_time or "").strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        started = datetime.fromisoformat(text) if text else None
    except ValueError:
        started = None
    if started is None:
        return 5
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    elapsed_minutes = max(
        0,
        int((current - started).total_seconds() // 60),
    )
    return max(1, 5 - elapsed_minutes)


def _format_duration_seconds(
    value: Any,
    language: str,
    *,
    round_up: bool = False,
) -> str:
    seconds_value = _non_negative_number(value)
    if seconds_value is None:
        return "未知" if language == "zh-CN" else "Unknown"
    seconds = (
        int(math.ceil(seconds_value))
        if round_up else int(round(seconds_value))
    )
    days, seconds = divmod(seconds, 86400)
    hours, seconds = divmod(seconds, 3600)
    minutes, seconds = divmod(seconds, 60)
    parts = []
    if language == "zh-CN":
        if days:
            parts.append(f"{days} 天")
        if hours:
            parts.append(f"{hours} 小时")
        if minutes:
            parts.append(f"{minutes} 分钟")
        if seconds or not parts:
            parts.append(f"{seconds} 秒")
    else:
        for amount, singular in (
            (days, "day"),
            (hours, "hour"),
            (minutes, "minute"),
            (seconds, "second"),
        ):
            if amount or (not parts and singular == "second"):
                parts.append(
                    f"{amount} {singular}{'' if amount == 1 else 's'}"
                )
    return " ".join(parts)


def _format_byte_rate(value: Any, language: str) -> str:
    bytes_per_second = _positive_number(value)
    if bytes_per_second is None:
        return "未提供" if language == "zh-CN" else "Not provided"
    units = ("B/s", "KiB/s", "MiB/s", "GiB/s", "TiB/s")
    scaled = bytes_per_second
    unit = units[0]
    for candidate in units[1:]:
        if scaled < 1024:
            break
        scaled /= 1024
        unit = candidate
    precision = 0 if unit == "B/s" else 2
    return f"{scaled:.{precision}f} {unit}"
