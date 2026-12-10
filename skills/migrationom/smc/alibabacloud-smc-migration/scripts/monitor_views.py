"""Monitor views: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

from typing import Dict, Any, Tuple
import display_helpers
import job_queries


def _render_completed_job_query_message(job: Dict[str, Any], language: str) -> str:
    """Render cloud evidence without reopening a completed Registry workflow."""
    english = language == "en-US"
    missing = "Not captured" if english else "未获取"
    fields = (
        ("Job ID" if english else "任务 ID", "JobId"),
        ("Current status" if english else "当前状态", "Status"),
        ("Progress" if english else "进度", "Progress"),
        ("Target region" if english else "目标地域", "RegionId"),
        ("Image ID" if english else "镜像 ID", "ImageId"),
    )
    lines = [
        "### Migration Progress Query Result" if english else "### 迁移进度查询结果",
        "",
        "| Item | Details |" if english else "| 项目 | 内容 |",
        "|---|---|",
    ]
    for label, field in fields:
        value = job.get(field)
        if field == "Progress" and value is not None:
            value = f"{value}%"
        lines.append(f"| {label} | {display_helpers._sanitize_markdown_cell(value, missing)} |")
    lines.extend([
        "",
        "Source: current SMC query. Existing records were preserved; no report was reopened and no job was created or started."
        if english else
        "数据来源：本次 SMC 查询。已有迁移记录保持不变，未重新生成报告，未创建或启动任务。",
    ])
    return "\n".join(lines)


def _monitor_progress_bar(progress: Any) -> str:
    try:
        percent = max(0, min(100, int(float(progress))))
    except (TypeError, ValueError):
        percent = 0
    filled = percent // 10
    return "#" * filled + "-" * (10 - filled)


def _render_monitor_progress_message(
    job: Dict[str, Any],
    language: str,
) -> str:
    status = str(job.get("Status", "") or "Unknown")
    business = str(job.get("BusinessStatus", "") or "Unknown")
    progress = job.get("Progress", 0)
    test_run_in_progress = status == "TestRunning"
    image_processing = (
        not test_run_in_progress
        and business == "Processing"
    )
    test_run_remaining = display_helpers._estimate_test_run_remaining_minutes(
        job.get("StartTime")
    )
    remaining_evidence = job.get("RemainingTimeEstimate")
    remaining_evidence = (
        remaining_evidence if isinstance(remaining_evidence, dict) else {}
    )
    speed_evidence = job.get("CurrentSpeedEvidence")
    speed_evidence = (
        speed_evidence if isinstance(speed_evidence, dict) else {}
    )
    sync = job.get("SyncProgress") or {}
    syncing = status == "Running" and business == "Syncing"
    processed = sync.get("transferred_bytes") if syncing else None
    status_zh = {
        "Ready": "任务就绪",
        "TestRunning": "迁移演练进行中",
        "TestSucceed": "迁移演练已通过",
        "Running": "正式迁移进行中",
        "Waiting": "等待下一轮同步",
    }.get(status, "状态待确认")
    status_en = {
        "Ready": "Job ready",
        "TestRunning": "Migration test run in progress",
        "TestSucceed": "Migration test run passed",
        "Running": "Formal migration in progress",
        "Waiting": "Waiting for the next sync round",
    }.get(status, "Status requires review")
    business_phase_zh = {
        "Preparing": "Preparing(资源准备中)",
        "Syncing": "Syncing(数据同步中)",
        "Processing": "Processing(镜像制作中)",
        "Cleaning": "Cleaning(资源清理中)",
    }.get(business, business)
    business_phase_en = {
        "Preparing": "Preparing(Resource preparation)",
        "Syncing": "Syncing(Data synchronization)",
        "Processing": "Processing(Image creation)",
        "Cleaning": "Cleaning(Resource cleanup)",
    }.get(business, business)
    activity_zh = {
        "Preparing": "正在准备迁移所需的临时资源。",
        "Syncing": "正在把源端数据同步到云上。",
        "Processing": "数据同步已完成，正在生成目标镜像。",
        "Cleaning": "迁移主体已完成，正在进行云端收尾。",
    }.get(business, "正在等待 SMC 返回更具体的业务阶段。")
    activity_en = {
        "Preparing": "Preparing temporary resources required for migration.",
        "Syncing": "Synchronizing source data to the cloud.",
        "Processing": "Data sync is complete and the target image is being generated.",
        "Cleaning": "The main migration is complete and cloud-side finalization is running.",
    }.get(business, "Waiting for SMC to provide a more specific business phase.")
    if syncing and remaining_evidence.get("available") is True:
        activity_zh += "预计剩余时间仅指当前同步阶段。"
        activity_en += " The estimate covers the current sync phase only."
    if language == "zh-CN":
        business_text = "演练中" if test_run_in_progress else business_phase_zh
        progress_text = (
            "运行中"
            if test_run_in_progress
            else f"{progress}%  {_monitor_progress_bar(progress)}"
        )
        remaining_text = (
            f"{test_run_remaining} 分钟"
            if test_run_in_progress
            else "镜像时间暂无法预估"
            if image_processing
            else display_helpers._format_duration_seconds(
                remaining_evidence.get("value"),
                language,
                round_up=True,
            )
            if remaining_evidence.get("available") is True else
            "同步中，剩余时间暂无法估算" if syncing and sync.get("total_reliable") is False else
            "暂无法估算"
        )
        speed_text = (
            "镜像速度依赖ECS快照服务"
            if image_processing else
            display_helpers._format_byte_rate(speed_evidence.get("value"), language)
            if speed_evidence.get("available") is True else
            "未提供"
        )
        activity_text = (
            "迁移演练正在运行；SMC 演练阶段不提供百分比进度。"
            if test_run_in_progress
            else activity_zh
        )
        progress_detail_rows = (
            [f"| 预计剩余 | {remaining_text} |"]
            if test_run_in_progress else
            [
                f"| 预计剩余 | {remaining_text} |",
                f"| 当前速度 | {speed_text} |",
            ]
        )
        if processed is not None:
            progress_detail_rows.append(f"| 已处理 | {int(processed):,} 字节 |")
        return "\n".join([
            "### 迁移进度更新",
            "",
            "| 项目 | 内容 |",
            "|---|---|",
            f"| 任务 ID | {display_helpers._sanitize_markdown_cell(job.get('JobId'), '未获取')} |",
            f"| 当前状态 | {status}（{status_zh}） |",
            f"| 业务阶段 | {business_text} |",
            f"| 进度 | {progress_text} |",
            *progress_detail_rows,
            "",
            f"**当前说明**: {activity_text}",
            (
                "**源端健康**: 尚未检查。云端未返回任务错误，不代表源端客户端一定在运行；"
                "如果进度连续多次不变，请检查客户端状态。"
            ),
        ])
    business_text = (
        "Test run in progress"
        if test_run_in_progress else business_phase_en
    )
    progress_text = (
        "Running"
        if test_run_in_progress
        else f"{progress}%  {_monitor_progress_bar(progress)}"
    )
    remaining_text = (
        f"{test_run_remaining} minute{'s' if test_run_remaining != 1 else ''}"
        if test_run_in_progress
        else "Image creation time cannot currently be estimated"
        if image_processing
        else display_helpers._format_duration_seconds(
            remaining_evidence.get("value"),
            language,
            round_up=True,
        )
        if remaining_evidence.get("available") is True else
        "Synchronizing; remaining time cannot yet be estimated" if syncing and sync.get("total_reliable") is False else
        "Unavailable"
    )
    speed_text = (
        "Image creation speed depends on the ECS snapshot service"
        if image_processing else
        display_helpers._format_byte_rate(speed_evidence.get("value"), language)
        if speed_evidence.get("available") is True else
        "Not provided"
    )
    activity_text = (
        "The migration test run is running; SMC does not provide percentage progress for this phase."
        if test_run_in_progress
        else activity_en
    )
    progress_detail_rows = (
        [f"| Estimated remaining | {remaining_text} |"]
        if test_run_in_progress else
        [
            f"| Estimated remaining | {remaining_text} |",
            f"| Current speed | {speed_text} |",
        ]
    )
    if processed is not None:
        progress_detail_rows.append(f"| Processed | {int(processed):,} bytes |")
    return "\n".join([
        "### Migration Progress Update",
        "",
        "| Item | Details |",
        "|---|---|",
        f"| Job ID | {display_helpers._sanitize_markdown_cell(job.get('JobId'), 'Not captured')} |",
        f"| Status | {status} ({status_en}) |",
        f"| Phase | {business_text} |",
        f"| Progress | {progress_text} |",
        *progress_detail_rows,
        "",
        f"**Current activity**: {activity_text}",
        (
            "**Source health**: Not checked. No cloud-side job error does not prove that the "
            "source client is running; check client status if progress remains unchanged."
        ),
    ])


def _render_test_run_issue_section(
    evidence: Dict[str, Any],
    language: str,
) -> str:
    outcome = str(evidence.get("result", "") or "")
    if outcome not in {"passed_with_warnings", "failed"}:
        return ""
    items = evidence.get("warning_or_critical_items")
    items = items if isinstance(items, list) else []
    report_result = str(evidence.get("report_result", "") or "")
    rows = []
    for item in items:
        if not isinstance(item, dict):
            continue
        test_item = str(item.get("TestItem", "") or "")
        raw_reason = str(item.get("Summary", "") or "").strip()
        display_name, reason, suggestion = job_queries._resolve_test_run_item_guidance(
            test_item,
            raw_reason,
            language,
        )
        rows.append(
            "| "
            + " | ".join([
                display_helpers._sanitize_markdown_cell(display_name, "未获取" if language == "zh-CN" else "Not captured"),
                display_helpers._sanitize_markdown_cell(item.get("Status"), "未获取" if language == "zh-CN" else "Not captured"),
                display_helpers._sanitize_markdown_cell(reason, "未获取" if language == "zh-CN" else "Not captured"),
                display_helpers._sanitize_markdown_cell(suggestion, "未获取" if language == "zh-CN" else "Not captured"),
            ])
            + " |"
        )
    if language == "zh-CN":
        result_text = "通过（有警告）" if outcome == "passed_with_warnings" else "未通过"
        lines = [
            "### 迁移演练结果",
            "",
            "| 项目 | 内容 |",
            "|---|---|",
            f"| 演练结果 | {result_text} |",
            f"| 报告结果 | {display_helpers._sanitize_markdown_cell(report_result, '未获取')} |",
            "",
            "### 需要关注的演练项",
            "",
            "| 演练项 | 等级 | 原因 | 处理建议 |",
            "|---|---|---|---|",
        ]
        lines.extend(rows or ["| 未获取 | 未获取 | 演练报告未返回具体异常项 | 查看演练报告详情 |"])
        lines.extend([
            "",
            "演练项说明：https://help.aliyun.com/zh/smc/user-guide/migration-walkthrough-item-description",
        ])
        return "\n".join(lines)
    result_text = "Passed with warnings" if outcome == "passed_with_warnings" else "Failed"
    lines = [
        "### Migration Test Run Result",
        "",
        "| Item | Details |",
        "|---|---|",
        f"| Result | {result_text} |",
        f"| Report result | {display_helpers._sanitize_markdown_cell(report_result, 'Not captured')} |",
        "",
        "### Test Run Items That Need Attention",
        "",
        "| Test item | Severity | Reason | Recommendation |",
        "|---|---|---|---|",
    ]
    lines.extend(rows or ["| Not captured | Not captured | No specific item was returned | Review the test-run report |"])
    lines.extend([
        "",
        "Test item reference: https://help.aliyun.com/zh/smc/user-guide/migration-walkthrough-item-description",
    ])
    return "\n".join(lines)


def _render_performance_summary(
    summary: Dict[str, Any],
    language: str,
) -> str:
    performance = summary.get("performance")
    performance = performance if isinstance(performance, dict) else {}
    estimate = performance.get("estimate")
    estimate = estimate if isinstance(estimate, dict) else {}
    metrics = performance.get("metrics")
    metrics = metrics if isinstance(metrics, dict) else {}
    if performance.get("available") is not True:
        return (
            "性能基线暂不可用"
            if language == "zh-CN"
            else "Performance baseline is unavailable"
        )
    duration = estimate.get("estimated_total_minutes")
    network = metrics.get("iperf_mib_per_second")
    disk = metrics.get("disk_throughput_mib_per_second")
    if language == "zh-CN":
        return (
            f"预计总时长 {duration} 分钟；网络 {network} MiB/s；"
            f"磁盘 {disk} MiB/s"
        )
    return (
        f"estimated total {duration} minutes; network {network} MiB/s; "
        f"disk {disk} MiB/s"
    )


def _render_monitor_transition_message(
    job: Dict[str, Any],
    summary: Dict[str, Any],
    interval_seconds: int,
    language: str,
) -> str:
    performance = _render_performance_summary(summary, language)
    issue_section = _render_test_run_issue_section(
        summary.get("evidence") if isinstance(summary.get("evidence"), dict) else {},
        language,
    )
    if language == "zh-CN":
        message = "\n".join([
            "### 迁移阶段更新",
            "",
            "| 项目 | 内容 |",
            "|---|---|",
            f"| 任务 ID | {display_helpers._sanitize_markdown_cell(job.get('JobId'), '未获取')} |",
            "| 迁移演练 | 已通过 |",
            "| 正式迁移 | 已开始 |",
            f"| 性能基线 | {performance} |",
            f"| 下次检查 | {interval_seconds} 秒 |",
            "",
            "正式迁移已接续开始，监控任务将切换到代码返回的正式迁移间隔。",
        ])
        return f"{issue_section}\n\n{message}" if issue_section else message
    message = "\n".join([
        "### Migration Phase Update",
        "",
        "| Item | Details |",
        "|---|---|",
        f"| Job ID | {display_helpers._sanitize_markdown_cell(job.get('JobId'), 'Not captured')} |",
        "| Migration test run | Passed |",
        "| Formal migration | Started |",
        f"| Performance baseline | {performance} |",
        f"| Next check | {interval_seconds} seconds |",
        "",
        "Formal migration has started; the monitor will use the code-selected formal interval.",
    ])
    return f"{issue_section}\n\n{message}" if issue_section else message


def _render_monitor_test_passed_message(
    job: Dict[str, Any],
    summary: Dict[str, Any],
    test_run_mode: str,
    language: str,
) -> str:
    performance = _render_performance_summary(summary, language)
    issue_section = _render_test_run_issue_section(
        summary.get("evidence") if isinstance(summary.get("evidence"), dict) else {},
        language,
    )
    if language == "zh-CN":
        next_step = (
            "等待你明确确认后启动正式迁移"
            if test_run_mode == "only_test"
            else "等待 SMC 自动进入正式迁移"
        )
        message = "\n".join([
            "### 迁移演练结果",
            "",
            "| 项目 | 内容 |",
            "|---|---|",
            f"| 任务 ID | {display_helpers._sanitize_markdown_cell(job.get('JobId'), '未获取')} |",
            "| 演练结果 | 通过 |",
            f"| 性能基线 | {performance} |",
            f"| 下一步 | {next_step} |",
        ])
        return f"{issue_section}\n\n{message}" if issue_section else message
    next_step = (
        "Wait for your explicit approval before formal migration starts"
        if test_run_mode == "only_test"
        else "Wait for SMC to enter formal migration automatically"
    )
    message = "\n".join([
        "### Migration Test Run Result",
        "",
        "| Item | Details |",
        "|---|---|",
        f"| Job ID | {display_helpers._sanitize_markdown_cell(job.get('JobId'), 'Not captured')} |",
        "| Test run result | Passed |",
        f"| Performance baseline | {performance} |",
        f"| Next step | {next_step} |",
    ])
    return f"{issue_section}\n\n{message}" if issue_section else message


def _render_formal_cost_gate_failure_message(
    *,
    job_id: str,
    status: str,
    error_code: str,
    language: str,
) -> str:
    if language == "zh-CN":
        return "\n".join([
            "### 正式迁移费用确认未生成",
            "",
            "| 项目 | 内容 |",
            "|---|---|",
            f"| 任务 ID | {display_helpers._sanitize_markdown_cell(job_id, '未获取')} |",
            f"| 当前状态 | {display_helpers._sanitize_markdown_cell(status, 'Unknown')} |",
            "| 迁移演练 | 已通过 |",
            f"| 错误码 | {display_helpers._sanitize_markdown_cell(error_code, 'FORMAL_COST_GATE_FAILED')} |",
            "| 处理结果 | 已停止自动监控，未请求启动正式迁移 |",
            "| 下一步 | 修复演练性能或费用上下文后，重新生成正式迁移费用确认 |",
        ])
    return "\n".join([
        "### Formal Migration Cost Confirmation Not Generated",
        "",
        "| Item | Details |",
        "|---|---|",
        f"| Job ID | {display_helpers._sanitize_markdown_cell(job_id, 'Not captured')} |",
        f"| Current status | {display_helpers._sanitize_markdown_cell(status, 'Unknown')} |",
        "| Migration test run | Passed |",
        f"| Error code | {display_helpers._sanitize_markdown_cell(error_code, 'FORMAL_COST_GATE_FAILED')} |",
        "| Result | Automatic monitoring stopped; formal migration was not requested |",
        "| Next step | Repair the test-run performance or cost context, then regenerate the formal migration cost confirmation |",
    ])


def _render_monitor_stop_message(
    *,
    job_id: str,
    status: str,
    error_code: str,
    category: str,
    language: str,
) -> str:
    next_step, diagnosis_offer = _monitor_diagnosis_offer(status, language)
    if language == "zh-CN":
        lines = [
            "### 迁移监控已停止",
            "",
            "| 项目 | 内容 |",
            "|---|---|",
            f"| 任务 ID | {display_helpers._sanitize_markdown_cell(job_id, '未获取')} |",
            f"| 当前状态 | {display_helpers._sanitize_markdown_cell(status, 'Unknown')} |",
            f"| 诊断类别 | {display_helpers._sanitize_markdown_cell(category, '未分类')} |",
            f"| 错误码 | {display_helpers._sanitize_markdown_cell(error_code, '未提供')} |",
            f"| 下一步 | {next_step} |",
        ]
        if diagnosis_offer:
            lines.extend(["", diagnosis_offer])
        return "\n".join(lines)
    lines = [
        "### Migration Monitor Stopped",
        "",
        "| Item | Details |",
        "|---|---|",
        f"| Job ID | {display_helpers._sanitize_markdown_cell(job_id, 'Not captured')} |",
        f"| Current status | {display_helpers._sanitize_markdown_cell(status, 'Unknown')} |",
        f"| Diagnosis category | {display_helpers._sanitize_markdown_cell(category, 'Unclassified')} |",
        f"| Error code | {display_helpers._sanitize_markdown_cell(error_code, 'Not provided')} |",
        f"| Next step | {next_step} |",
    ]
    if diagnosis_offer:
        lines.extend(["", diagnosis_offer])
    return "\n".join(lines)


def _monitor_diagnosis_offer(
    status: str,
    language: str,
    *,
    monitor_stopped: bool = True,
) -> Tuple[str, str]:
    """Return one user-actionable diagnosis offer for migration error states."""
    if status not in {"TestNotPass", "InError"}:
        return (
            (
                "进入 Stage 6，并只读取该诊断类别对应的证据"
                if language == "zh-CN"
                else "Enter Stage 6 and load only the evidence for this category"
            ),
            "",
        )

    test_run_failed = status == "TestNotPass"
    if language == "zh-CN":
        situation = (
            "迁移演练未通过，正式迁移尚未开始"
            if test_run_failed
            else "正式迁移发生错误"
        )
        monitoring = "；自动监控已停止" if monitor_stopped else ""
        evidence = "演练报告和失败原因" if test_run_failed else "迁移任务错误和相关证据"
        return (
            f"等待你决定是否深入排查{'演练失败原因' if test_run_failed else '正式迁移错误'}",
            f"{situation}{monitoring}，任务不会自动继续。\n\n"
            f"是否需要我现在深入排查{evidence}，并给出处理建议？"
            "请回复“开始排查”。",
        )

    situation = (
        "The migration test run did not pass, so formal migration has not started."
        if test_run_failed
        else "Formal migration encountered an error."
    )
    monitoring = (
        " Automatic monitoring has stopped."
        if monitor_stopped
        else ""
    )
    evidence = (
        "the test-run report and failure cause"
        if test_run_failed
        else "the migration error and related evidence"
    )
    return (
        (
            "Wait for you to decide whether to investigate the test-run failure"
            if test_run_failed
            else "Wait for you to decide whether to investigate the formal migration error"
        ),
        f"{situation}{monitoring} The job will not continue automatically.\n\n"
        f"Would you like me to investigate {evidence} now and provide remediation guidance? "
        "Reply “Start diagnosis”.",
    )


def _render_monitor_test_run_critical_message(
    job: Dict[str, Any],
    summary: Dict[str, Any],
    language: str,
) -> str:
    evidence = summary.get("evidence")
    evidence = evidence if isinstance(evidence, dict) else {}
    issue_section = _render_test_run_issue_section(evidence, language)
    _, diagnosis_offer = _monitor_diagnosis_offer(
        "TestNotPass",
        language,
    )
    if language == "zh-CN":
        conclusion = "\n".join([
            "### 演练未通过",
            "",
            "正式迁移尚未开始；自动监控已停止，任务不会自动继续。",
            "",
            diagnosis_offer,
        ])
    else:
        conclusion = "\n".join([
            "### Migration Test Run Failed",
            "",
            "Formal migration has not started. Automatic monitoring stopped and the job will not continue automatically.",
            "",
            diagnosis_offer,
        ])
    return f"{issue_section}\n\n{conclusion}" if issue_section else conclusion


def _render_manual_progress_transition_message(
    *,
    job_id: str,
    status: str,
    language: str,
) -> str:
    if language == "zh-CN":
        return "\n".join([
            "### 迁移阶段更新",
            "",
            "| 项目 | 内容 |",
            "|---|---|",
            f"| 任务 ID | {display_helpers._sanitize_markdown_cell(job_id, '未获取')} |",
            "| 迁移演练 | 已通过 |",
            "| 正式迁移 | 已开始 |",
            f"| 当前状态 | {display_helpers._sanitize_markdown_cell(status, 'Unknown')} |",
            "| 下一步 | 正式迁移正在云端运行；需要时可再次查询进度 |",
        ])
    return "\n".join([
        "### Migration Phase Update",
        "",
        "| Item | Details |",
        "|---|---|",
        f"| Job ID | {display_helpers._sanitize_markdown_cell(job_id, 'Not captured')} |",
        "| Migration test run | Passed |",
        "| Formal migration | Started |",
        f"| Current status | {display_helpers._sanitize_markdown_cell(status, 'Unknown')} |",
        "| Next | Formal migration is running in the cloud; query progress again when needed |",
    ])


def _render_manual_progress_issue_message(
    *,
    job_id: str,
    status: str,
    error_code: str,
    category: str,
    formal_cost_gate_failed: bool,
    language: str,
) -> str:
    diagnosis_offer = ""
    if formal_cost_gate_failed:
        next_step = (
            "演练已通过；补全演练性能或费用上下文后，重新查询进度"
            if language == "zh-CN"
            else "The test run passed; repair its performance or cost context, then query progress again"
        )
    else:
        next_step, diagnosis_offer = _monitor_diagnosis_offer(
            status,
            language,
            monitor_stopped=False,
        )

    if language == "zh-CN":
        lines = [
            "### 迁移进度查询结果",
            "",
            "| 项目 | 内容 |",
            "|---|---|",
            f"| 任务 ID | {display_helpers._sanitize_markdown_cell(job_id, '未获取')} |",
            f"| 当前状态 | {display_helpers._sanitize_markdown_cell(status, 'Unknown')} |",
            f"| 诊断类别 | {display_helpers._sanitize_markdown_cell(category, '未分类')} |",
            f"| 错误码 | {display_helpers._sanitize_markdown_cell(error_code, '未提供')} |",
            f"| 下一步 | {next_step} |",
        ]
        if diagnosis_offer:
            lines.extend(["", diagnosis_offer])
        return "\n".join(lines)
    lines = [
        "### Migration Progress Query Result",
        "",
        "| Item | Details |",
        "|---|---|",
        f"| Job ID | {display_helpers._sanitize_markdown_cell(job_id, 'Not captured')} |",
        f"| Current status | {display_helpers._sanitize_markdown_cell(status, 'Unknown')} |",
        f"| Diagnosis category | {display_helpers._sanitize_markdown_cell(category, 'Unclassified')} |",
        f"| Error code | {display_helpers._sanitize_markdown_cell(error_code, 'Not provided')} |",
        f"| Next | {next_step} |",
    ]
    if diagnosis_offer:
        lines.extend(["", diagnosis_offer])
    return "\n".join(lines)
