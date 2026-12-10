"""Code-owned timestamp parsing and current-timezone display formatting."""

from __future__ import annotations

from datetime import datetime, timezone, tzinfo
from typing import Any, Optional


def _parse_timestamp(value: Any) -> Optional[datetime]:
    if isinstance(value, datetime):
        parsed = value
    else:
        text = str(value or "").strip()
        if not text:
            return None
        if text.endswith(("Z", "z")):
            text = text[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except (TypeError, ValueError):
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _utc_offset_label(value: datetime) -> str:
    offset = value.utcoffset()
    if offset is None:
        return "UTC"
    total_minutes = int(offset.total_seconds() // 60)
    sign = "+" if total_minutes >= 0 else "-"
    hours, minutes = divmod(abs(total_minutes), 60)
    return f"UTC{sign}{hours:02d}:{minutes:02d}"


def format_timestamp_for_display(
    value: Any,
    missing: str = "",
    *,
    target_timezone: Optional[tzinfo] = None,
) -> str:
    """Render one instant in the current runtime timezone.

    Cloud and Registry values remain canonical UTC strings. A timestamp without
    an explicit offset is interpreted as UTC for compatibility with existing
    SMC/Registry values. ``target_timezone`` exists for deterministic tests;
    production callers omit it so ``astimezone()`` uses the runtime's current
    timezone, including the offset applicable to the represented instant.
    """
    parsed = _parse_timestamp(value)
    if parsed is None:
        return missing
    localized = (
        parsed.astimezone(target_timezone)
        if target_timezone is not None
        else parsed.astimezone()
    )
    return (
        f"{localized.strftime('%Y-%m-%d %H:%M:%S')} "
        f"{_utc_offset_label(localized)}"
    )
