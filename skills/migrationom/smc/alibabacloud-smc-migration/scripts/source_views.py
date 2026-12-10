"""Source views: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

from typing import Dict, Any, List
import display_helpers
from time_display import format_timestamp_for_display


def _render_source_list_message(
    sources: List[Dict[str, Any]],
    pagination: Dict[str, Any],
    language: str,
) -> str:
    missing = "未采集" if language == "zh-CN" else "Not captured"
    if language == "zh-CN":
        lines = [
            "### 迁移源列表",
            "",
            "| 迁移源 ID | 名称 | 状态 | 平台 / 架构 | 系统盘 | 创建时间 |",
            "|---|---|---|---|---:|---|",
        ]
    else:
        lines = [
            "### Migration Source List",
            "",
            "| Source ID | Name | Status | Platform / architecture | System disk | Created at |",
            "|---|---|---|---|---:|---|",
        ]
    if sources:
        for source in sources:
            disk_size = source.get("SystemDiskSize")
            disk_display = (
                f"{display_helpers._sanitize_markdown_cell(disk_size, missing)} GiB"
                if disk_size not in (None, "")
                else missing
            )
            created_at = format_timestamp_for_display(source.get("CreationTime"))
            lines.append(
                "| "
                + " | ".join([
                    display_helpers._sanitize_markdown_cell(source.get("SourceId"), missing),
                    display_helpers._sanitize_markdown_cell(source.get("Name"), missing),
                    display_helpers._sanitize_markdown_cell(source.get("State"), missing),
                    (
                        f"{display_helpers._sanitize_markdown_cell(source.get('Platform'), missing)} / "
                        f"{display_helpers._sanitize_markdown_cell(source.get('Architecture'), missing)}"
                    ),
                    disk_display,
                    display_helpers._sanitize_markdown_cell(created_at, missing),
                ])
                + " |"
            )
    else:
        empty = "当前没有可展示的迁移源。" if language == "zh-CN" else "No migration sources are available to display."
        lines.extend(["", empty])
    page = pagination.get("page_number", 1)
    total = pagination.get("total_count", len(sources))
    has_more = bool(pagination.get("has_more"))
    if language == "zh-CN":
        lines.extend([
            "",
            f"**分页**：第 {display_helpers._sanitize_markdown_cell(page, '1')} 页；共 {display_helpers._sanitize_markdown_cell(total, '0')} 条；{'还有下一页' if has_more else '已到末页'}。",
            "**数据来源**：`list_sources`",
        ])
    else:
        lines.extend([
            "",
            f"**Pagination**: page {display_helpers._sanitize_markdown_cell(page, '1')}; {display_helpers._sanitize_markdown_cell(total, '0')} total; {'more pages available' if has_more else 'last page'}.",
            "**Data source**: `list_sources`",
        ])
    return "\n".join(lines)
