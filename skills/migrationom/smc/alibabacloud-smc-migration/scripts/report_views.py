"""Report views: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

from typing import Dict, Any, List
import display_helpers
import job_queries


def _format_completion_evidence(
    evidence: Dict[str, Any],
    language: str,
) -> List[str]:
    if evidence.get("available") is not True:
        if language == "zh-CN":
            return [
                "| 项目 | 详情 |",
                "|---|---|",
                "| 演练证据 | 未获取；不据此判断演练是否全部通过 |",
            ]
        return [
            "| Item | Details |",
            "|---|---|",
            (
                "| Test run evidence | Not captured; this does not establish "
                "that every check passed |"
            ),
        ]

    result_labels = {
        "zh-CN": {
            "passed": "通过",
            "passed_with_warnings": "通过但有告警",
            "failed": "未通过",
            "incomplete_evidence": "证据不完整",
            "not_run": "未执行",
        },
        "en-US": {
            "passed": "Passed",
            "passed_with_warnings": "Passed with warnings",
            "failed": "Failed",
            "incomplete_evidence": "Incomplete evidence",
            "not_run": "Not run",
        },
    }
    label = result_labels[language].get(
        str(evidence.get("result", "")),
        (
            "证据不完整"
            if language == "zh-CN"
            else "Incomplete evidence"
        ),
    )
    counts = evidence.get("counts")
    counts = counts if isinstance(counts, dict) else {}
    total = evidence.get("total", 0)
    other_statuses = evidence.get("other_statuses")
    other_statuses = (
        other_statuses if isinstance(other_statuses, dict) else {}
    )
    if language == "zh-CN":
        checks = (
            f"总数 {total}；normal {counts.get('normal', 0)}；"
            f"warn {counts.get('warn', 0)}；"
            f"critical {counts.get('critical', 0)}；"
            f"未标状态 {counts.get('unset', 0)}；"
            f"其他状态 {counts.get('other', 0)}"
        )
    else:
        checks = (
            f"total {total}; normal {counts.get('normal', 0)}; "
            f"warn {counts.get('warn', 0)}; "
            f"critical {counts.get('critical', 0)}; "
            f"unset {counts.get('unset', 0)}; "
            f"other {counts.get('other', 0)}"
        )
    if other_statuses:
        suffix = "; ".join(
            f"{display_helpers._sanitize_markdown_cell(key, 'unset')} {value}"
            for key, value in sorted(other_statuses.items())
        )
        checks += f"（{suffix}）" if language == "zh-CN" else f" ({suffix})"

    items = evidence.get("warning_or_critical_items")
    items = items if isinstance(items, list) else []
    formatted_items = []
    missing = "未获取" if language == "zh-CN" else "Not captured"
    for item in items:
        if not isinstance(item, dict):
            continue
        test_item = str(item.get("TestItem", "") or "")
        display_name, reason, suggestion = job_queries._resolve_test_run_item_guidance(
            test_item,
            str(item.get("Summary", "") or ""),
            language,
        )
        name = display_helpers._sanitize_markdown_cell(display_name, missing)
        status = display_helpers._sanitize_markdown_cell(item.get("Status"), missing)
        reason_text = display_helpers._sanitize_markdown_cell(reason, missing)
        suggestion_text = display_helpers._sanitize_markdown_cell(suggestion, missing)
        formatted_items.append(
            f"{name} [{status}]：{reason_text}；{suggestion_text}"
            if language == "zh-CN" else
            f"{name} [{status}]: {reason_text}; {suggestion_text}"
        )
    item_text = "<br>".join(formatted_items) if formatted_items else (
        "无" if language == "zh-CN" else "None"
    )
    if language == "zh-CN":
        return [
            "| 项目 | 详情 |",
            "|---|---|",
            f"| 演练结果 | {label} |",
            f"| 报告结果 | {display_helpers._sanitize_markdown_cell(evidence.get('report_result'), missing)} |",
            f"| 检查项 | {checks} |",
            f"| 告警/严重项 | {item_text} |",
        ]
    return [
        "| Item | Details |",
        "|---|---|",
        f"| Test run result | {label} |",
        f"| Report result | {display_helpers._sanitize_markdown_cell(evidence.get('report_result'), missing)} |",
        f"| Checks | {checks} |",
        f"| Warning/critical items | {item_text} |",
    ]


def _render_completion_report_message(
    prepared: Dict[str, Any],
    language: str,
) -> str:
    job = prepared.get("Job")
    job = job if isinstance(job, dict) else {}
    source = prepared.get("Source")
    source = source if isinstance(source, dict) else {}
    evidence = prepared.get("TestRunEvidence")
    evidence = evidence if isinstance(evidence, dict) else {}
    missing = "未获取" if language == "zh-CN" else "Not captured"
    job_id = display_helpers._sanitize_markdown_cell(job.get("JobId"), missing)
    source_id = display_helpers._sanitize_markdown_cell(source.get("SourceId"), missing)
    source_name = display_helpers._sanitize_markdown_cell(source.get("SourceName"), missing)
    source_os = display_helpers._sanitize_markdown_cell(source.get("OSType"), missing)
    region_id = display_helpers._sanitize_markdown_cell(job.get("RegionId"), missing)
    image_id = display_helpers._sanitize_markdown_cell(job.get("ImageId"), missing)
    image_name = display_helpers._sanitize_markdown_cell(job.get("ImageName"), missing)
    system_disk = job.get("SystemDiskSize")
    system_disk_text = (
        f"{system_disk} GB"
        if isinstance(system_disk, (int, float))
        and not isinstance(system_disk, bool)
        and system_disk > 0
        else missing
    )
    data_disks = job.get("DataDisks")
    if isinstance(data_disks, list):
        disk_parts = []
        for index, disk in enumerate(data_disks, start=1):
            if not isinstance(disk, dict):
                continue
            disk_index = disk.get("Index", index)
            size = disk.get("Size")
            if (
                isinstance(size, (int, float))
                and not isinstance(size, bool)
                and size > 0
            ):
                disk_parts.append(f"{disk_index}: {size} GB")
        data_disk_text = (
            "、".join(disk_parts)
            if disk_parts and language == "zh-CN"
            else ", ".join(disk_parts)
            if disk_parts
            else "无"
            if language == "zh-CN"
            else "None"
        )
    else:
        data_disk_text = missing
    duration = display_helpers._format_monitor_duration(
        job.get("StartTime"),
        job.get("EndTime"),
        language,
    )
    display_times = job.get("DisplayTimes")
    display_times = (
        display_times
        if isinstance(display_times, dict)
        else display_helpers._format_display_times(job, ("StartTime", "EndTime"))
    )
    started_at = display_helpers._sanitize_markdown_cell(
        display_times.get("StartTime"), missing
    )
    completed_at = display_helpers._sanitize_markdown_cell(
        display_times.get("EndTime"), missing
    )
    evidence_lines = _format_completion_evidence(evidence, language)

    if language == "zh-CN":
        lines = [
            "# 迁移完成报告",
            "",
            "## 基本信息",
            "| 项目 | 详情 |",
            "|---|---|",
            f"| 任务 ID | {job_id} |",
            f"| 迁移源 | {source_id}（{source_name}） |",
            f"| 源端系统 | {source_os} |",
            f"| 目标地域 | {region_id} |",
            "| 目标类型 | ECS 镜像（Image） |",
            "",
            "## 迁移结果",
            "| 项目 | 详情 |",
            "|---|---|",
            "| 状态 | ✅ 迁移成功 |",
            f"| 镜像 ID | {image_id} |",
            f"| 镜像名称 | {image_name} |",
            f"| 系统盘 | {system_disk_text} |",
            f"| 数据盘 | {data_disk_text} |",
            f"| 耗时 | {duration} |",
            f"| 开始时间 | {started_at} |",
            f"| 完成时间 | {completed_at} |",
            "",
            "## 演练记录",
            *evidence_lines,
            "",
            "## 下一步",
            (
                "1. **创建测试实例**：先在 ECS 控制台查看当前价格，再使用镜像 "
                f"`{image_id}` 创建测试实例"
            ),
            "2. **验证系统**：登录新实例，检查系统、数据和应用是否完整",
            "3. **确认后投产**：验证通过后，再按你的发布流程投入生产使用",
            "",
            "## 迁移后检查清单",
            "- [ ] 系统盘数据完整",
            "- [ ] 数据盘完整（Linux 检查挂载，Windows 检查盘符）",
            "- [ ] 网络服务正常",
            "- [ ] 应用服务正常启动",
            "- [ ] 主机名和域名配置正确",
            "- [ ] Windows 系统已激活（如适用）",
            "- [ ] Linux SELinux/防火墙配置符合预期（如适用）",
            "- [ ] 如曾修复 Linux 源端，按原策略核对并恢复 SELinux 运行模式与启动配置，仅撤销本次 DNS 变更。迁移不会自动恢复这些设置。",
            "",
            (
                "当前进度：[v 意图确认] [v 可行性分析] [v 迁移演练] "
                "[v 正式迁移] [v 进度监控] [> 完成报告确认]"
            ),
            (
                "迁移任务已完成；请回复“已收到完整报告”，"
                "我会完成迁移记录的报告交付检查点。"
            ),
        ]
    else:
        lines = [
            "# Migration Completion Report",
            "",
            "## Basic Information",
            "| Item | Details |",
            "|---|---|",
            f"| Job ID | {job_id} |",
            f"| Migration source | {source_id} ({source_name}) |",
            f"| Source OS | {source_os} |",
            f"| Target region | {region_id} |",
            "| Target type | ECS image (Image) |",
            "",
            "## Migration Result",
            "| Item | Details |",
            "|---|---|",
            "| Status | ✅ Migration succeeded |",
            f"| Image ID | {image_id} |",
            f"| Image name | {image_name} |",
            f"| System disk | {system_disk_text} |",
            f"| Data disks | {data_disk_text} |",
            f"| Duration | {duration} |",
            f"| Started at | {started_at} |",
            f"| Completed at | {completed_at} |",
            "",
            "## Test Run Record",
            *evidence_lines,
            "",
            "## Next Steps",
            (
                "1. **Create a test instance**: Check the current price in the "
                f"ECS console, then create a test instance from image `{image_id}`"
            ),
            (
                "2. **Verify the system**: Log in and verify the operating system, "
                "data, and applications"
            ),
            (
                "3. **Move to production after verification**: Follow your release "
                "process only after the test instance passes verification"
            ),
            "",
            "## Post-Migration Checklist",
            "- [ ] System disk data is complete",
            (
                "- [ ] Data disks are complete (check mounts on Linux and drive "
                "letters on Windows)"
            ),
            "- [ ] Network services work normally",
            "- [ ] Application services start normally",
            "- [ ] Hostname and domain settings are correct",
            "- [ ] Windows is activated (if applicable)",
            "- [ ] Linux SELinux/firewall settings are as expected (if applicable)",
            "- [ ] If the Linux source was repaired, restore its original SELinux runtime and boot settings and undo only DNS changes made for this migration. These settings are not restored automatically.",
            "",
            (
                "Current progress: [v Intent confirmed] [v Feasibility analysis] "
                "[v Migration test run] [v Formal migration] "
                "[v Progress monitoring] [> Completion report confirmation]"
            ),
            (
                "The migration job is complete. Reply “I received the complete "
                "report” so I can complete the report-delivery checkpoint in the "
                "migration record."
            ),
        ]
    return "\n".join(lines)
