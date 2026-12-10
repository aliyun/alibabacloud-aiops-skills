"""Job views: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

from typing import Dict, Any, List
import display_helpers


def _render_job_list_message(
    jobs: List[Dict[str, Any]],
    *,
    region_id: str,
    language: str,
) -> str:
    missing = "未采集" if language == "zh-CN" else "Not captured"
    if language == "zh-CN":
        lines = [
            "### 迁移任务列表",
            "",
            "| 任务 ID | 迁移源 | 当前状态 | 进度 | 目标地域 | 目标镜像 |",
            "|---|---|---|---:|---|---|",
        ]
    else:
        lines = [
            "### Migration Job List",
            "",
            "| Job ID | Source | Status | Progress | Target region | Target image |",
            "|---|---|---|---:|---|---|",
        ]
    if jobs:
        for job in jobs:
            progress = job.get("Progress")
            progress_display = (
                f"{display_helpers._sanitize_markdown_cell(progress, '0')}%"
                if progress not in (None, "")
                else missing
            )
            lines.append(
                "| "
                + " | ".join([
                    display_helpers._sanitize_markdown_cell(job.get("JobId"), missing),
                    display_helpers._sanitize_markdown_cell(job.get("SourceId"), missing),
                    display_helpers._sanitize_markdown_cell(job.get("Status"), missing),
                    progress_display,
                    display_helpers._sanitize_markdown_cell(job.get("RegionId") or region_id, missing),
                    display_helpers._sanitize_markdown_cell(job.get("ImageId"), missing),
                ])
                + " |"
            )
    else:
        empty = (
            f"目标地域 `{display_helpers._sanitize_markdown_cell(region_id, missing)}` 中没有符合条件的迁移任务。"
            if language == "zh-CN"
            else f"No matching migration jobs were found in `{display_helpers._sanitize_markdown_cell(region_id, missing)}`."
        )
        lines.extend(["", empty])
    if language == "zh-CN":
        lines.extend([
            "",
            "**数据来源**：`list_jobs`",
            "**下一步**：如需深入判断，请指定一个任务 ID。",
        ])
    else:
        lines.extend([
            "",
            "**Data source**: `list_jobs`",
            "**Next**: Specify one job ID for a complete progress decision.",
        ])
    return "\n".join(lines)
