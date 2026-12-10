"""Client logs: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import os
import re
import sys
import json
import shlex
import tempfile
from pathlib import Path
from datetime import datetime, timedelta
from typing import Optional, Dict, Any
import host_execution
import display_helpers
import job_queries
import migration_common
import source_analysis


def _tail_text_file(path: Path, lines: int = 30, max_chars: int = 4000) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except UnicodeDecodeError:
        text = path.read_text(encoding="gbk", errors="replace")
    except OSError as e:
        return f"READ_FAILED: {e}"
    selected = "\n".join(text.splitlines()[-lines:])
    return selected[-max_chars:]


_CLIENT_LOG_FILE_NAMES = {
    "go2aliyun_client.out", "sync.log", "sync.log.error.log", "FSBitmap.log",
    "smcss.log", "OSMProgress.json", "client_check.log", "osm.log",
    "osm_err.log", "a2c.log", "a2c_err.log", "p2vs_node.log",
    "p2vs_node_module.log", "p2vs_tool.log", "p2vs_tool_err.log",
    "p2vs_cr_image.log", "app2container.log",
    "leapp-report.json", "state.json", "centostoanolis.json", "centostoalinux.json",
}


_CLIENT_LOG_PREFIXES = (
    "go2aliyun_client_", "go2aliyun_client_crash_", "FSBClient_", "FSBServer_",
)


_MAIN_CLIENT_LOG_GLOBS = (
    "go2aliyun_client_????-??-??.log",
    "go2aliyun_client_????????.log",
)


_MAIN_CLIENT_LOG_NAME_RE = re.compile(
    r"^go2aliyun_client_(\d{4}(?:-\d{2}-\d{2}|\d{4}))\.log$"
)


_CLIENT_LOG_FILE_OUTPUT_BUDGET = 12 * 1024


_CLIENT_LOG_TOTAL_OUTPUT_BUDGET = 64 * 1024


_CLIENT_LOG_CORRELATION_GRACE = timedelta(minutes=5)


_CLIENT_LOG_TIMESTAMP_RE = re.compile(
    r"\[(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d{1,6})?)\]"
)


_CLIENT_TRANSFER_PROGRESS_RE = re.compile(
    r"Stage\((?P<stage>\d+/\d+)\)\s+Sync Size:\s*"
    r"(?P<sync_size>\d+(?:\.\d+)?)(?P<sync_size_unit>[KMGT]?B),\s*"
    r"speed:\s*(?P<speed>\d+(?:\.\d+)?)(?P<speed_unit>[KMGT]?B)/s,\s*"
    r"progress:\s*(?P<progress>\d+(?:\.\d+)?)%,\s*"
    r"time:\s*(?P<elapsed>[0-9hms]+)",
    re.I,
)


_CLIENT_LOG_PATTERN_GROUPS = {
    "client": (*_MAIN_CLIENT_LOG_GLOBS, "go2aliyun_client.out"),
    "sync": ("sync.log", "FSBClient_*.log", "FSBServer_*.log", "FSBitmap.log"),
    "error": ("sync.log.error.log", "p2vs_tool_err.log", "osm_err.log"),
    "all": (
        *_MAIN_CLIENT_LOG_GLOBS, "go2aliyun_client_crash_*.log",
        "sync.log.error.log", "sync.log", "client_check.log", "FSBClient_*.log",
        "FSBServer_*.log", "p2vs_tool_err.log", "p2vs_tool.log",
        "p2vs_node_module.log", "p2vs_node.log", "smcss.log", "osm_err.log",
        "osm.log", "OSMProgress.json", "go2aliyun_client.out",
        "var/log/leapp/leapp-report.json", "var/tmp/state.json",
        "centostoanolis.json", "centostoalinux.json",
    ),
}


def _default_client_log_locations(os_type: str) -> list:
    if os_type.lower() == "windows":
        return [r"C:\smc\go2aliyun_client*\Logs"]
    return ["/smc/go2aliyun_client*/Logs", "/root/go2aliyun_client*/Logs"]


def _manual_log_access_contract(os_type: str, previous_access_scenario: str = "") -> dict:
    locations = _default_client_log_locations(os_type)
    windows = os_type.lower() == "windows"
    result = {
        "access_scenario": "manual_user_execution",
        "automatic_retrieval": "unavailable",
        "manual_execution_required": True,
        "manual_delivery_required": False,
        "delivery_fallback_available": True,
        "manual_execution": {
            "execute_on": "SMC 迁移源服务器本机",
            "launcher": (
                r"<install>\lib\skills\alibabacloud-smc-migration\scripts\smc.cmd "
                r"diagnose_client_logs --args-file <diagnose_client_logs_args_path>"
                if windows
                else "scripts/smc.sh diagnose_client_logs '{\"mode\":\"local\"}'"
            ),
            "args_file_content": {"mode": "local"} if windows else None,
            "return_to_agent": "diagnose_client_logs 返回的完整 JSON 结果",
            "confirmation_required": False,
        },
        "manual_delivery": {
            "locations_in_order": locations,
            "deliver": "完整 Logs 目录（保留原文件名），不要只复制随意截取的最后若干行",
            "fallback": "若默认位置都不存在，请提供最初运行 SMC 客户端的目录；不要猜测其他日志路径",
            "after_delivery": (
                "将 Logs 目录复制到当前工作区后，通过 launcher 调用 "
                "diagnose_client_logs，并把 logs_path 指向该目录"
            ),
        },
    }
    if previous_access_scenario:
        result["previous_access_scenario"] = previous_access_scenario
    return result


def _client_logs_not_found_result(
    os_type: str, searched_locations: list, access_scenario: str
) -> dict:
    result = {
        "status": "not_found",
        "error_code": "smc_client_logs_not_found",
        "message": "未在 SMC 客户端默认位置找到主日志，不能根据猜测路径继续诊断。",
        "searched_locations": searched_locations,
    }
    manual = _manual_log_access_contract(os_type, previous_access_scenario=access_scenario)
    result.update(manual)
    if access_scenario == "manual_user_execution":
        result.pop("previous_access_scenario", None)
    return result


def _client_log_unknown(language: str) -> str:
    return "未获取" if language == "zh-CN" else "Unknown / not captured"


def _render_client_log_manual_message(result: dict, language: str) -> str:
    """Render the complete manual-source boundary without model-filled fields."""
    unknown = _client_log_unknown(language)
    previous = str(result.get("previous_access_scenario") or "manual connection")
    reason = str(
        result.get("reason_code")
        or result.get("error_code")
        or result.get("error")
        or result.get("message")
        or unknown
    )
    os_type = str(result.get("os_type") or "linux").lower()
    if os_type == "windows":
        launcher = (
            r"<install>\lib\skills\alibabacloud-smc-migration\scripts\smc.cmd "
            r"diagnose_client_logs --args-file "
            r"<trusted_workspace>\diagnose_client_logs_<unique_id>.json"
        )
        invocation = '{"mode":"local","locked_language":"' + language + '"}'
    else:
        launcher = "scripts/smc.sh diagnose_client_logs"
        invocation = '{"mode":"local","locked_language":"' + language + '"}'
    if language == "en-US":
        return "\n".join([
            "### Run SMC Log Diagnosis on the Source",
            "",
            "| Item | Details |",
            "|---|---|",
            f"| Original access scenario | {display_helpers._sanitize_markdown_cell(previous, unknown)} |",
            "| Current access scenario | manual_user_execution |",
            f"| Automatic read | {display_helpers._sanitize_markdown_cell(reason, unknown)} |",
            "| Execution location | SMC migration source server |",
            f"| Controlled entry point | {display_helpers._sanitize_markdown_cell(launcher, unknown)} |",
            f"| Input JSON | `{invocation}` |",
            r"| Windows default | `C:\smc\go2aliyun_client*\Logs` |",
            "| Linux defaults | `/smc/go2aliyun_client*/Logs`; then `/root/go2aliyun_client*/Logs` |",
            "| Return value | Complete `diagnose_client_logs` JSON |",
            "| Fallback delivery | If the Skill is unavailable on the source, provide the complete Logs directory with original names and timestamps |",
            "",
            "Run log diagnosis through the controlled launcher on the source and return the complete JSON. If the launcher is unavailable, provide the entire Logs directory. If neither default location exists, tell me the original SMC client directory.",
        ])
    return "\n".join([
        "### SMC 日志需用户执行",
        "",
        "| 项目 | 内容 |",
        "|---|---|",
        f"| 原接入场景 | {display_helpers._sanitize_markdown_cell(previous, unknown)} |",
        "| 当前接入场景 | manual_user_execution |",
        f"| 自动读取 | {display_helpers._sanitize_markdown_cell(reason, unknown)} |",
        "| 执行位置 | SMC 迁移源服务器本机 |",
        f"| 受控入口 | {display_helpers._sanitize_markdown_cell(launcher, unknown)} |",
        f"| 输入 JSON | `{invocation}` |",
        r"| Windows 默认位置 | `C:\smc\go2aliyun_client*\Logs` |",
        "| Linux 默认位置 | `/smc/go2aliyun_client*/Logs`；然后 `/root/go2aliyun_client*/Logs` |",
        "| 返回内容 | 完整的 `diagnose_client_logs` JSON |",
        "| 交付兜底 | 若源端没有技能环境，提供完整 Logs 目录并保留原文件名和时间信息 |",
        "",
        "请在迁移源本机通过受控 launcher 执行日志诊断并返回完整 JSON。若源端无法运行 launcher，请提供整个 Logs 目录；若默认位置都不存在，请告诉我最初运行 SMC 客户端的目录。",
    ])


def _render_client_log_diagnosis_message(result: dict, language: str) -> str:
    """Render deterministic client-log evidence as the sole user-facing report."""
    unknown = _client_log_unknown(language)
    stage = result.get("lifecycle_stage") or {}
    window = result.get("run_window") or {}
    transfer = result.get("transfer_progress") or {}
    consistency = transfer.get("bandwidth_consistency") or {}
    job = result.get("job_evidence") or {}
    root_cause = result.get("root_cause_evidence") or {}
    directories = result.get("log_directories") or []
    logs_directory = ", ".join(str(item) for item in directories) or unknown
    run_window = (
        f"{window.get('start')} -> {window.get('end')}"
        if window.get("start") or window.get("end") else unknown
    )
    stage_text = " / ".join(
        str(value) for value in (
            stage.get("number"), stage.get("name"), stage.get("last_marker")
        ) if value not in (None, "")
    ) or unknown
    none = "无" if language == "zh-CN" else "None"
    error_codes = ", ".join(result.get("error_codes") or []) or (
        none if "error_codes" in result else unknown
    )
    warning_checks = ", ".join(
        f"{item['name']} ({item['status']})" for item in result.get("warning_checks") or []
    ) or (none if "warning_checks" in result else unknown)
    if transfer:
        transfer_text = ", ".join(
            f"{key}={value}" for key, value in (
                ("stage", transfer.get("stage")),
                ("sync_size", transfer.get("sync_size")),
                ("progress", transfer.get("progress_percent")),
                ("speed", transfer.get("speed")),
                ("elapsed_seconds", transfer.get("elapsed_seconds")),
            ) if value not in (None, "")
        ) or unknown
    else:
        transfer_text = unknown
    configured_limit = job.get("configured_bandwidth_mbps")
    if configured_limit is None:
        configured_limit = consistency.get("configured_bandwidth_mbps")
    configured_text = f"{configured_limit} Mbps" if configured_limit is not None else unknown
    consistency_text = " / ".join(
        str(value) for value in (
            consistency.get("status"), consistency.get("classification")
        ) if value
    ) or unknown
    conclusion = str(root_cause.get("message") or result.get("summary") or result.get("message") or unknown)
    remaining = transfer.get("estimated_remaining_seconds_at_observed_speed")
    if remaining is None:
        duration_risk = unknown
    elif language == "zh-CN":
        duration_risk = f"按当前观测样本估算剩余约 {remaining} 秒；配置限速不代表实际吞吐。"
    else:
        duration_risk = f"Approximately {remaining} seconds remain from the observed sample; the configured limit is not observed throughput."
    evidence = result.get("error_evidence") or result.get("warning_evidence") or []
    evidence_lines = [
        f"- `{display_helpers._sanitize_markdown_cell(Path(str(result.get('primary_log') or unknown)).name, unknown)}`: {display_helpers._sanitize_markdown_cell(item, unknown)}"
        for item in evidence[:5]
    ] or [f"- {unknown}"]
    correlated = [Path(str(item)).name for item in result.get("correlated_files") or []]
    missing = result.get("missing_recommended_logs") or []
    uncorrelated = result.get("uncorrelated_evidence") or []
    uncorrelated_lines = [
        f"- `{display_helpers._sanitize_markdown_cell(Path(str(item.get('file') or unknown)).name, unknown)}`: {display_helpers._sanitize_markdown_cell(item.get('reason'), unknown)}"
        for item in uncorrelated[:5] if isinstance(item, dict)
    ] or [f"- {unknown if uncorrelated else ('无' if language == 'zh-CN' else 'None')}"]
    controlled_repair = root_cause.get("controlled_repair") or {}
    recovery = result.get("network_recovery_guidance") or {}
    if controlled_repair.get("operation"):
        next_code = "request_controlled_repair_confirmation"
    elif recovery.get("recommended_action"):
        next_code = str(recovery["recommended_action"])
    elif result.get("diagnosis_status") == "completed":
        next_code = "return_to_job_monitoring"
    elif missing:
        next_code = "return_to_stage_6_with_missing_auxiliary_logs"
    else:
        next_code = "return_to_stage_6_diagnosis"
    if language == "en-US":
        lines = [
            "### SMC Client Log Diagnosis", "", "| Item | Details |", "|---|---|",
            f"| Access scenario | {display_helpers._sanitize_markdown_cell(result.get('access_scenario'), unknown)} |",
            f"| Data source | {display_helpers._sanitize_markdown_cell(result.get('data_source'), unknown)} |",
            f"| Logs directory | {display_helpers._sanitize_markdown_cell(logs_directory, unknown)} |",
            f"| Primary log | {display_helpers._sanitize_markdown_cell(result.get('primary_log'), unknown)} |",
            f"| Current-run start | line {display_helpers._sanitize_markdown_cell(result.get('run_start_line_in_excerpt'), unknown)} |",
            f"| Current-run time window | {display_helpers._sanitize_markdown_cell(run_window, unknown)} |",
            f"| Auxiliary-log correlation | {display_helpers._sanitize_markdown_cell(result.get('correlation_status'), unknown)} |",
            f"| Last lifecycle stage | {display_helpers._sanitize_markdown_cell(stage_text, unknown)} |",
            f"| Diagnosis status | {display_helpers._sanitize_markdown_cell(result.get('diagnosis_status'), unknown)} |",
            f"| Error code | {display_helpers._sanitize_markdown_cell(error_codes, unknown)} |",
            f"| Check warnings | {display_helpers._sanitize_markdown_cell(warning_checks, unknown)} |",
            f"| Transfer sample | {display_helpers._sanitize_markdown_cell(transfer_text, unknown)} |",
            f"| Configured limit | {display_helpers._sanitize_markdown_cell(configured_text, unknown)} |",
            f"| Bandwidth consistency | {display_helpers._sanitize_markdown_cell(consistency_text, unknown)} |",
            "", f"**Problem statement**: {display_helpers._sanitize_markdown_cell(conclusion, unknown)}",
            "", f"**Duration risk**: {display_helpers._sanitize_markdown_cell(duration_risk, unknown)}",
            "", "**Key evidence**:", *evidence_lines,
            "", "**Auxiliary-log correlation**:",
            f"- Read: {display_helpers._sanitize_markdown_cell(', '.join(correlated), 'None')}",
            f"- Missing recommended logs: {display_helpers._sanitize_markdown_cell(', '.join(str(item) for item in missing), 'None')}",
            "", "**Uncorrelated evidence**:", *uncorrelated_lines,
            "", f"**Next**: `{next_code}`",
        ]
        return "\n".join(lines)
    lines = [
        "### SMC 客户端日志诊断", "", "| 项目 | 内容 |", "|---|---|",
        f"| 接入场景 | {display_helpers._sanitize_markdown_cell(result.get('access_scenario'), unknown)} |",
        f"| 数据来源 | {display_helpers._sanitize_markdown_cell(result.get('data_source'), unknown)} |",
        f"| Logs 目录 | {display_helpers._sanitize_markdown_cell(logs_directory, unknown)} |",
        f"| 主日志 | {display_helpers._sanitize_markdown_cell(result.get('primary_log'), unknown)} |",
        f"| 本次运行起始 | 摘录第 {display_helpers._sanitize_markdown_cell(result.get('run_start_line_in_excerpt'), unknown)} 行 |",
        f"| 本次运行时间窗 | {display_helpers._sanitize_markdown_cell(run_window, unknown)} |",
        f"| 辅助日志关联状态 | {display_helpers._sanitize_markdown_cell(result.get('correlation_status'), unknown)} |",
        f"| 最后生命周期阶段 | {display_helpers._sanitize_markdown_cell(stage_text, unknown)} |",
        f"| 诊断状态 | {display_helpers._sanitize_markdown_cell(result.get('diagnosis_status'), unknown)} |",
        f"| 错误码 | {display_helpers._sanitize_markdown_cell(error_codes, unknown)} |",
        f"| 告警检查项 | {display_helpers._sanitize_markdown_cell(warning_checks, unknown)} |",
        f"| 传输样本 | {display_helpers._sanitize_markdown_cell(transfer_text, unknown)} |",
        f"| 配置限速 | {display_helpers._sanitize_markdown_cell(configured_text, unknown)} |",
        f"| 带宽一致性 | {display_helpers._sanitize_markdown_cell(consistency_text, unknown)} |",
        "", f"**问题说明**：{display_helpers._sanitize_markdown_cell(conclusion, unknown)}",
        "", f"**时长风险**：{display_helpers._sanitize_markdown_cell(duration_risk, unknown)}",
        "", "**关键证据**：", *evidence_lines,
        "", "**辅助日志联查**：",
        f"- 已读取：{display_helpers._sanitize_markdown_cell(', '.join(correlated), '无')}",
        f"- 建议补充：{display_helpers._sanitize_markdown_cell(', '.join(str(item) for item in missing), '无')}",
        "", "**未关联证据**：", *uncorrelated_lines,
        "", f"**下一步**：`{next_code}`",
    ]
    return "\n".join(lines)


def _attach_client_log_output_contract(result: dict, language: str) -> dict:
    rendered = dict(result)
    manual_boundary = bool(
        rendered.get("manual_execution_required")
        or rendered.get("access_scenario") == "manual_user_execution"
        and rendered.get("status") in {"manual_action_required", "not_found"}
    )
    if manual_boundary:
        manual = rendered.get("manual_execution")
        if isinstance(manual, dict):
            manual["args_file_content"] = {
                "mode": "local", "locked_language": language
            }
        rendered["message"] = _render_client_log_manual_message(rendered, language)
        rendered["next_step"] = {
            "kind": "user_input",
            "name": "manual_client_log_result",
            "required_input": {"complete_diagnose_client_logs_json": True},
            "reason_code": "CLIENT_LOG_MANUAL_ACTION_REQUIRED",
        }
    else:
        rendered["message"] = _render_client_log_diagnosis_message(rendered, language)
        rendered["next_step"] = {
            "kind": "workflow_route",
            "name": "stage_6_diagnosis_or_job_monitoring",
            "required_input": {},
            "reason_code": "CLIENT_LOG_DIAGNOSIS_RENDERED",
        }
    rendered.update({
        "assistant_turn_terminal": True,
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
        "message_contract": migration_common._terminal_message_contract(
            "diagnose_client_logs.message"
        ),
    })
    return rendered


def _is_supported_client_log(path: Path) -> bool:
    name = path.name
    return (
        name in _CLIENT_LOG_FILE_NAMES
        or any(name.startswith(prefix) and name.endswith(".log") for prefix in _CLIENT_LOG_PREFIXES)
    )


def _discover_local_client_logs(os_type: str, logs_path: Optional[str] = None) -> dict:
    """按 SMC 客户端发布目录约定定位 Logs，避免猜测任意日志路径。"""
    searched = []
    log_dirs = []

    if logs_path:
        supplied = Path(logs_path).expanduser().resolve()
        searched.append(str(supplied))
        allowed_roots = [Path.cwd().resolve(), Path(tempfile.gettempdir()).resolve()]
        in_controlled_root = any(supplied == root or root in supplied.parents for root in allowed_roots)
        client_named_path = (
            (supplied.name.lower() == "logs" and supplied.parent.name.lower().startswith("go2aliyun_client"))
            or supplied.name.lower().startswith("go2aliyun_client")
        )
        if not in_controlled_root and not client_named_path:
            raise ValueError(
                "logs_path 必须位于当前工作区/系统临时目录，或匹配 go2aliyun_client*/Logs 客户端目录结构"
            )
        if supplied.is_file():
            raise ValueError("logs_path 必须指向完整 Logs 目录，不接受单个日志文件")
        if not supplied.is_dir():
            return {"searched_locations": searched, "log_directories": [], "files": []}
        if supplied.name.lower() == "logs":
            log_dirs.append(supplied)
        elif (supplied / "Logs").is_dir():
            log_dirs.append(supplied / "Logs")
        else:
            try:
                log_dirs.extend(path for path in supplied.glob("go2aliyun_client*/Logs") if path.is_dir())
            except OSError:
                pass
    else:
        roots = (
            [Path("C:/smc")]
            if os_type.lower() == "windows"
            else [Path("/smc"), Path("/root")]
        )
        for root in roots:
            searched.append(str(root / "go2aliyun_client*" / "Logs"))
            if not root.is_dir():
                continue
            try:
                log_dirs.extend(path for path in root.glob("go2aliyun_client*/Logs") if path.is_dir())
            except OSError:
                continue

    files = []
    for log_dir in dict.fromkeys(log_dirs):
        try:
            resolved_dir = log_dir.resolve()
            files.extend(
                path for path in log_dir.rglob("*")
                if path.is_file()
                and not path.is_symlink()
                and resolved_dir in path.resolve().parents
                and _is_supported_client_log(path)
            )
        except OSError:
            continue
    files.sort(key=lambda path: path.stat().st_mtime, reverse=True)
    return {
        "searched_locations": searched,
        "log_directories": [str(path) for path in dict.fromkeys(log_dirs)],
        "files": files,
    }


def _select_client_log_files(files: list, log_type: str) -> list:
    patterns = _CLIENT_LOG_PATTERN_GROUPS[log_type]
    selected = []
    for pattern in patterns:
        matches = [path for path in files if path.match(pattern)]
        if matches:
            selected.append(max(matches, key=lambda path: path.stat().st_mtime))
    return list(dict.fromkeys(selected))


def _remote_client_log_command(os_type: str, lines: int, log_type: str) -> str:
    """生成仅含固定路径和固定日志文件模式的远端采集命令。"""
    patterns = _CLIENT_LOG_PATTERN_GROUPS[log_type]
    if os_type.lower() == "windows":
        quoted_patterns = ",".join(f"'{pattern}'" for pattern in patterns)
        return (
            "$roots=@('C:\\smc');"
            f"$patterns=@({quoted_patterns});"
            "foreach($pattern in $patterns){"
            "$files=foreach($root in $roots){Get-ChildItem -Path "
            "(Join-Path $root ('go2aliyun_client*\\Logs\\'+$pattern)) "
            "-File -ErrorAction SilentlyContinue};"
            "$file=$files|Sort-Object LastWriteTime -Descending|Select-Object -First 1;"
            "if($file){Write-Output ('===SMC_LOG_FILE:'+$file.FullName+'===');"
            f"Get-Content -LiteralPath $file.FullName -Tail {lines}}}}}"
        )

    pattern_words = " ".join(shlex.quote(pattern) for pattern in patterns)
    return (
        f"for pattern in {pattern_words}; do "
        "file=$(ls -1t /smc/go2aliyun_client*/Logs/$pattern "
        "/root/go2aliyun_client*/Logs/$pattern 2>/dev/null | head -n 1); "
        "if [ -n \"$file\" ]; then printf '===SMC_LOG_FILE:%s===\\n' \"$file\"; "
        f"tail -n {lines} -- \"$file\"; fi; done"
    )


def _collect_remote_client_log_sections(
    host: Optional[str],
    user: str,
    port: int,
    password: Optional[str],
    key_file: Optional[str],
    os_type: str,
    lines: int,
    log_type: str,
) -> dict:
    """远端采集内部结构；原始 sections 仅供诊断，用户输出另行执行预算裁剪。"""
    searched_locations = _default_client_log_locations(os_type)
    command = _remote_client_log_command(os_type, lines, log_type)
    try:
        result = host_execution._run_on_target(
            command, mode="ssh", host=host, user=user, port=port,
            password=password, key_file=key_file, timeout=30,
        )
    except Exception as exc:
        manual = _manual_log_access_contract(
            os_type, previous_access_scenario="ssh_remote"
        )
        return {"status": "manual_action_required", "error": str(exc), **manual}
    if result.get("returncode", 1) != 0:
        failure = source_analysis._classify_ssh_failure(
            result.get("returncode", 1), result.get("stderr", "")
        )
        manual = _manual_log_access_contract(
            os_type, previous_access_scenario="ssh_remote"
        )
        return {"status": "manual_action_required", **failure, **manual}

    output = _redact_client_log_text(result.get("stdout", "") or "")
    sections = _split_collected_log_sections(output)
    if not sections:
        return _client_logs_not_found_result(
            os_type, searched_locations, "ssh_remote"
        )
    return {
        "status": "success",
        "access_scenario": "ssh_remote",
        "searched_locations": searched_locations,
        "sections": sections,
    }


def _redact_client_log_text(text: str) -> str:
    """在返回 Agent 前完整遮蔽日志中可能出现的云凭据或激活码。"""
    assignments = re.compile(
        r"(?i)((?:access[_-]?(?:token|key)[_-]?(?:id|code|secret)?|"
        r"accesskeyid|accesskeysecret)\s*[\"']?\s*[:=]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;]+)"
    )
    flags = re.compile(
        r"(?i)(-{1,2}(?:access[_-]?(?:token|key)[_-]?(?:id|code|secret)?|"
        r"accesskeyid|accesskeysecret)(?:=|\s+))[^\s]+"
    )
    return flags.sub(r"\1***", assignments.sub(r"\1***", text))


def _split_collected_log_sections(text: str) -> dict:
    parts = re.split(r"(?m)^===SMC_LOG_FILE:(.+?)===\r?$", text)
    sections = {}
    for index in range(1, len(parts), 2):
        sections[parts[index].strip()] = parts[index + 1].strip()
    return sections


def _parse_client_log_timestamp(line: str) -> Optional[datetime]:
    match = _CLIENT_LOG_TIMESTAMP_RE.search(line)
    if not match:
        return None
    value = match.group(1).replace("T", " ").replace(",", ".")
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _client_log_time_bounds(text: str) -> tuple:
    timestamps = [
        timestamp
        for line in text.splitlines()
        if (timestamp := _parse_client_log_timestamp(line)) is not None
    ]
    if not timestamps:
        return None, None
    return min(timestamps), max(timestamps)


def _binary_size_bytes(value: float, unit: str) -> float:
    factors = {
        "B": 1,
        "KB": 1024,
        "MB": 1024 ** 2,
        "GB": 1024 ** 3,
        "TB": 1024 ** 4,
    }
    return value * factors[unit.upper()]


def _elapsed_seconds(value: str) -> int:
    parts = {
        unit: int(amount)
        for amount, unit in re.findall(r"(\d+)([hms])", value.lower())
    }
    return parts.get("h", 0) * 3600 + parts.get("m", 0) * 60 + parts.get("s", 0)


def _extract_job_bandwidth_limit_mbps(job: dict) -> Optional[int]:
    """Read the current API bandwidth limit without trusting an Agent-supplied copy."""
    raw = job.get("ReplicationParameters")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw) if raw.strip() else {}
        except json.JSONDecodeError:
            return None
    if not isinstance(raw, dict):
        return None
    value = next(
        (
            raw[key]
            for key in ("bandwidth_limit", "bandwidthLimit", "BandwidthLimit")
            if key in raw
        ),
        None,
    )
    if isinstance(value, str) and value.isdigit():
        value = int(value)
    if (
        not isinstance(value, int)
        or isinstance(value, bool)
        or not 1 <= value <= 100
    ):
        return None
    return value


def _extract_client_transfer_progress(
    sections: dict,
    bandwidth_mbps: Optional[int] = None,
) -> Optional[dict]:
    """Extract the latest bounded stdout progress and compare it with the API Mbps limit."""
    ordered_paths = sorted(
        sections,
        key=lambda path: (Path(path).name != "go2aliyun_client.out", path),
    )
    selected_path = None
    selected_match = None
    for path in ordered_paths:
        matches = list(_CLIENT_TRANSFER_PROGRESS_RE.finditer(sections[path]))
        if matches:
            selected_path = path
            selected_match = matches[-1]
            break
    if selected_match is None or selected_path is None:
        return None

    sync_size = float(selected_match.group("sync_size"))
    speed = float(selected_match.group("speed"))
    progress = float(selected_match.group("progress"))
    sync_size_bytes = _binary_size_bytes(
        sync_size, selected_match.group("sync_size_unit")
    )
    speed_bytes_per_second = _binary_size_bytes(
        speed, selected_match.group("speed_unit")
    )
    estimated_total_bytes = (
        sync_size_bytes / (progress / 100.0) if progress > 0 else None
    )
    estimated_remaining_seconds = (
        max(estimated_total_bytes - sync_size_bytes, 0) / speed_bytes_per_second
        if estimated_total_bytes is not None and speed_bytes_per_second > 0
        else None
    )
    result = {
        "source_file": selected_path,
        "stage": selected_match.group("stage"),
        "sync_size": f"{selected_match.group('sync_size')}{selected_match.group('sync_size_unit').upper()}",
        "sync_size_bytes": round(sync_size_bytes),
        "speed": f"{selected_match.group('speed')}{selected_match.group('speed_unit').upper()}/s",
        "speed_bytes_per_second": round(speed_bytes_per_second),
        "progress_percent": progress,
        "elapsed": selected_match.group("elapsed"),
        "elapsed_seconds": _elapsed_seconds(selected_match.group("elapsed")),
        "estimated_total_bytes": (
            round(estimated_total_bytes) if estimated_total_bytes is not None else None
        ),
        "estimated_remaining_seconds_at_observed_speed": (
            round(estimated_remaining_seconds)
            if estimated_remaining_seconds is not None else None
        ),
    }

    if bandwidth_mbps is not None:
        configured_bytes_per_second = bandwidth_mbps * 1_000_000 / 8.0
        ratio = speed_bytes_per_second / configured_bytes_per_second
        observed_kib_per_second = speed_bytes_per_second / 1024.0
        numeric_unit_match = (
            result["elapsed_seconds"] >= 60
            and ratio < 0.1
            and bandwidth_mbps * 0.5
            <= observed_kib_per_second
            <= bandwidth_mbps * 1.5
        )
        result["bandwidth_consistency"] = {
            "configured_limit_mbps": bandwidth_mbps,
            "configured_limit_bytes_per_second": round(configured_bytes_per_second),
            "observed_to_configured_ratio": round(ratio, 4),
            "status": (
                "unit_mismatch_suspected"
                if numeric_unit_match else "not_proven_from_limit_alone"
            ),
            "classification": (
                "unconfirmed_external_unit_behavior_candidate"
                if numeric_unit_match else "insufficient_evidence"
            ),
            "confirmed_root_cause": False,
            "configured_limit_is_expected_throughput": False,
            "message": (
                "观测到的 KiB/s 数值接近配置的 Mbps 数值，疑似复制驱动限速单位不一致；"
                "限速是上限而非预期速度，需结合客户端版本和驱动证据确认。"
                "只能称为未确认的外部候选，不能断言客户端缺陷或正常应达到上限；"
                "除非用户另行要求，不得建议更改或取消限速。"
                if numeric_unit_match
                else "限速是上限而非保底速度，仅凭低于上限不能判定带宽异常。"
            ),
        }
    return result


def _correlate_auxiliary_log_sections(
    sections: dict,
    primary_path: str,
    run_start_at: Optional[datetime],
    run_end_at: Optional[datetime],
    section_mtimes: Optional[dict] = None,
) -> tuple:
    """只让能通过行时间戳或受限文件 mtime 证明属于本次运行的辅助日志参与诊断。"""
    correlated = {}
    uncorrelated = []
    window_end = (
        run_end_at + _CLIENT_LOG_CORRELATION_GRACE
        if run_end_at is not None
        else None
    )

    for path, content in sections.items():
        if path == primary_path:
            continue
        first_at, last_at = _client_log_time_bounds(content)
        if run_start_at is None or window_end is None:
            reason = "current_run_timestamp_unavailable"
        elif first_at is None or last_at is None:
            file_mtime = (section_mtimes or {}).get(path)
            mtime_correlatable = (
                Path(path).name == "sync.log.error.log"
                and isinstance(file_mtime, datetime)
                and run_start_at <= file_mtime <= window_end
            )
            if mtime_correlatable:
                correlated[path] = content
                continue
            reason = (
                "auxiliary_mtime_outside_current_run_window"
                if isinstance(file_mtime, datetime)
                else "auxiliary_timestamp_unavailable"
            )
        elif last_at < run_start_at or first_at > window_end:
            reason = "outside_current_run_window"
        else:
            relevant_lines = []
            active_timestamp = None
            for line in content.splitlines():
                timestamp = _parse_client_log_timestamp(line)
                if timestamp is not None:
                    active_timestamp = timestamp
                if (
                    active_timestamp is not None
                    and run_start_at <= active_timestamp <= window_end
                ):
                    relevant_lines.append(line)
            if relevant_lines:
                correlated[path] = "\n".join(relevant_lines)
                continue
            reason = "no_evidence_in_current_run_window"

        uncorrelated.append({
            "file": path,
            "reason": reason,
            "first_timestamp": first_at.isoformat(sep=" ", timespec="milliseconds") if first_at else None,
            "last_timestamp": last_at.isoformat(sep=" ", timespec="milliseconds") if last_at else None,
        })

    return correlated, uncorrelated


def _truncate_utf8_tail(text: str, max_bytes: int) -> tuple:
    encoded = text.encode("utf-8")
    if len(encoded) <= max_bytes:
        return text, False
    return encoded[-max_bytes:].decode("utf-8", errors="ignore"), True


def _format_client_log_sections(sections: dict) -> dict:
    """按单文件 12 KiB、合计 64 KiB 的预算格式化原始日志输出。"""
    output_parts = []
    truncated_files = []
    omitted_files = []
    used_bytes = 0

    for path, content in sections.items():
        separator = "\n" if output_parts else ""
        separator_bytes = len(separator.encode("utf-8"))
        header = f"===SMC_LOG_FILE:{path}===\n"
        header_bytes = len(header.encode("utf-8"))
        remaining = (
            _CLIENT_LOG_TOTAL_OUTPUT_BUDGET - used_bytes - separator_bytes
        )
        if remaining <= header_bytes:
            omitted_files.append(path)
            continue

        limited, file_truncated = _truncate_utf8_tail(
            content, _CLIENT_LOG_FILE_OUTPUT_BUDGET
        )
        content_budget = remaining - header_bytes
        limited, total_truncated = _truncate_utf8_tail(limited, content_budget)
        if file_truncated or total_truncated:
            truncated_files.append(path)
        part = separator + header + limited
        output_parts.append(part)
        used_bytes += len(part.encode("utf-8"))

    return {
        "logs": "".join(output_parts),
        "truncated": bool(truncated_files or omitted_files),
        "output_bytes": used_bytes,
        "output_budget_bytes": _CLIENT_LOG_TOTAL_OUTPUT_BUDGET,
        "per_file_budget_bytes": _CLIENT_LOG_FILE_OUTPUT_BUDGET,
        "truncated_files": truncated_files,
        "omitted_files": omitted_files,
    }


_LOG_CODE = re.compile(
    r"\b(?:[SM]\d+_(?:[RFMN]?\d+)|CODE_ERROR_[A-Z0-9_]+(?:\(\d+\))?|"
    r"(?:Customer|Client|SourceServer|Source|SyncData|GUESTOS)\.[A-Za-z0-9_.]*[A-Za-z0-9_])"
)
_CHECK_NAME = re.compile(
    r"""\b(?:Do (?:Source|Sync) Test \[|TestItem["']?\s*[:=]\s*["']?)([\w.]+)""", re.I
)
_CHECK_PREFIX = re.compile(r"\b(Source\.\w+):")
_CHECK_STATUS = re.compile(r"""\bStatus["']?\s*[:=]\s*["']?(\w+)""", re.I)
_LOG_LEVEL = re.compile(r"\[(Info|Warn|Warning|Error|Fatal|Debug)\]", re.I)
_CODE_FIELD = re.compile(r"""\b(error_?code|code)["']?\s*[:=]\s*["']?\s*$""", re.I)
_FAULT_MESSAGE = re.compile(r"\b(?:failed|failure)\b", re.I)


def _client_log_code_evidence(text: str) -> dict:
    checks = {}
    errors = {}
    for line in text.splitlines():
        level_match = _LOG_LEVEL.search(line)
        level = level_match[1] if level_match else ""
        check = _CHECK_NAME.search(line)
        if not check and level.lower() == "info":
            check = _CHECK_PREFIX.search(line)
        if check:
            status = _CHECK_STATUS.search(line)
            value = status[1].lower() if status else ""
            checks[(check[1], value)] = {
                "name": check[1], "status": value, "level": level, "field": "TestItem",
            }
        fault_line = level.lower() in {"error", "fatal"} or (
            not check and _FAULT_MESSAGE.search(line) is not None
        )
        for match in _LOG_CODE.finditer(line):
            if check and match.start() == check.start(1):
                continue
            field = _CODE_FIELD.search(line[:match.start()])
            if field or fault_line:
                code = match[0]
                errors.setdefault(code, {
                    "code": code, "level": level,
                    "field": field[1] if field else "message",
                })
    return {
        "check_items": list(checks.values()),
        "warning_checks": [item for item in checks.values() if item["status"] in {"warn", "warning", "critical"}],
        "error_codes": list(errors)[:20],
        "error_code_evidence": list(errors.values())[:20],
    }


def _analyze_client_log_sections(
    sections: dict,
    bandwidth_mbps: Optional[int] = None,
    job_id: Optional[str] = None,
    section_mtimes: Optional[dict] = None,
) -> dict:
    dated_main_candidates = [
        path for path in sections
        if _MAIN_CLIENT_LOG_NAME_RE.match(Path(path).name)
    ]
    stdout_candidates = [
        path for path in sections if Path(path).name == "go2aliyun_client.out"
    ]
    main_candidates = dated_main_candidates + stdout_candidates
    if not main_candidates:
        return {
            "status": "partial",
            "error_code": "smc_main_log_missing",
            "message": "已找到辅助日志，但缺少 go2aliyun_client_YYYY-MM-DD.log 或 go2aliyun_client_YYYYMMDD.log 主日志，无法可靠判定生命周期阶段。",
            "available_files": list(sections),
            "required_files": [
                "go2aliyun_client_YYYY-MM-DD.log",
                "go2aliyun_client_YYYYMMDD.log",
            ],
        }

    job_bound_candidates = (
        [path for path in main_candidates if job_id and job_id in sections[path]]
        if job_id else []
    )
    eligible_candidates = job_bound_candidates or main_candidates

    def primary_score(path: str) -> tuple:
        _, last_at = _client_log_time_bounds(sections[path])
        return (
            last_at or datetime.min,
            1 if _MAIN_CLIENT_LOG_NAME_RE.match(Path(path).name) else 0,
        )

    primary_path = max(eligible_candidates, key=primary_score)
    main_text = sections[primary_path]
    main_lines = main_text.splitlines()
    version_re = re.compile(r"go2aliyun_client\s+\d+(?:\.\d+)+", re.I)
    run_start = 0
    run_start_at = None
    for index, line in enumerate(main_lines):
        if version_re.search(line):
            run_start = index
            run_start_at = _parse_client_log_timestamp(line)
    if job_id:
        job_indices = [
            index for index, line in enumerate(main_lines) if job_id in line
        ]
        if job_indices:
            run_start = job_indices[0]
            run_start_at = _parse_client_log_timestamp(main_lines[run_start])
    run_lines = main_lines[run_start:]
    run_timestamps = [
        timestamp
        for line in run_lines
        if (timestamp := _parse_client_log_timestamp(line)) is not None
    ]
    run_end_at = max(run_timestamps) if run_start_at is not None and run_timestamps else None
    severity_re = re.compile(r"\[(?:Fatal|Error)\]", re.I)
    error_indices = [
        index for index, line in enumerate(run_lines) if severity_re.search(line)
    ]
    errors = [run_lines[index].strip() for index in error_indices[-20:]]
    warnings = [line.strip() for line in run_lines if "[Warn]" in line][-10:]
    first_error_index = error_indices[0] if error_indices else None
    latest_error_index = error_indices[-1] if error_indices else None
    latest_error_at = (
        _parse_client_log_timestamp(run_lines[latest_error_index])
        if latest_error_index is not None else None
    )
    latest_activity_at = max(run_timestamps) if run_timestamps else None
    post_error_activity = (
        [
            line.strip()
            for line in run_lines[latest_error_index + 1:]
            if _parse_client_log_timestamp(line) is not None
            and not severity_re.search(line)
        ][-5:]
        if latest_error_index is not None else []
    )
    stage_scan_lines = (
        run_lines[:first_error_index + 1] if first_error_index is not None else run_lines
    )

    stages = [
        (0, "启动初始化", ("go2aliyun_client ", "Running Background Mode")),
        (1, "加载配置", ("Load Client Data", "Load User Config", "Recreate User Config Error")),
        (2, "用户认证", ("Verify User Account",)),
        (3, "环境检查", ("Check Source Server", "Import Source Server")),
        (4, "任务状态轮询", ("Goto Aliyun Begin", "Replication Job")),
        (5, "数据同步", ("Do P2V Work", "DoOSMSync", "InitDiskPart", "PrepareSyncDisk", "DoGrub")),
        (6, "完成", ("Goto Aliyun Finished",)),
    ]
    stage_number = 0
    stage_name = "启动初始化"
    last_marker = ""
    for line in stage_scan_lines:
        for number, name, markers in stages:
            matched = next((marker for marker in markers if marker.lower() in line.lower()), None)
            if matched and number >= stage_number:
                stage_number, stage_name, last_marker = number, name, matched

    correlated_sections, uncorrelated_evidence = _correlate_auxiliary_log_sections(
        sections, primary_path, run_start_at, run_end_at,
        section_mtimes=section_mtimes,
    )
    auxiliary_text = list(correlated_sections.values())
    joined = "\n".join(run_lines + auxiliary_text)
    code_evidence = _client_log_code_evidence(joined)
    error_codes = code_evidence["error_codes"]
    retry_re = re.compile(
        r"Sync Error, retry again, count\s+(\d+)\s+\(max\s+(\d+)\s+times\)",
        re.I,
    )
    retry_matches = [
        (int(current), int(maximum))
        for current, maximum in retry_re.findall(joined)
    ]
    crash_files = [
        path for path in correlated_sections if "_crash_" in Path(path).name
    ]
    crash_evidence = {}
    for path in crash_files:
        evidence = [
            line.strip() for line in correlated_sections[path].splitlines()
            if re.search(r"(?i)\b(signal|fault_addr|build_id|backtrace)\b", line)
        ][:20]
        crash_evidence[path] = evidence

    auxiliary_error_evidence = {}
    auxiliary_error_re = re.compile(
        r"(?i)(\[(?:fatal|error)\]|\berror\b|failed|no space|disk full|"
        r"permission denied|connection (?:refused|closed)|timed? ?out|inhibitor)"
    )
    for path, content in correlated_sections.items():
        if path in crash_files:
            continue
        evidence = [
            line.strip() for line in content.splitlines()
            if line.strip() and auxiliary_error_re.search(line)
        ][:10]
        if not evidence and Path(path).name in {"sync.log.error.log", "p2vs_tool_err.log", "osm_err.log"}:
            evidence = [line.strip() for line in content.splitlines() if line.strip()][-10:]
        if evidence:
            auxiliary_error_evidence[path] = evidence

    aux = []
    lowered = joined.lower()
    if crash_files:
        aux.extend(Path(path).name for path in crash_files)
    if any(word in lowered for word in ("client check", "doclientcheck", "checksysteminfo")):
        aux.append("client_check.log")
    if any(word in lowered for word in ("initdiskpart", "preparesyncdisk", "updatedisk", "do grub", "dogrub")):
        aux.extend(["p2vs_tool_err.log", "p2vs_tool.log", "p2vs_node_module.log", "p2vs_node.log"])
    if any(word in lowered for word in ("fsbclient", "fsbc", "syncstuck", "synccrash")):
        aux.extend(["sync.log.error.log", "sync.log", "FSBClient_YYYY-MM-DD.log", "FSBServer_YYYY-MM-DD.log"])
    if "rsync" in lowered or any(code.startswith(("S2_", "S10_")) for code in error_codes):
        aux.extend(["sync.log.error.log", "sync.log"])
    if any(word in lowered for word in ("doosmsync", "osm", "leapp", "convert2rhel")):
        aux.extend(["osm_err.log", "osm.log", "OSMProgress.json", "var/log/leapp/leapp-report.json"])
    if "snapshot" in lowered or "smcss" in lowered:
        aux.append("smcss.log")
    aux = list(dict.fromkeys(aux))
    available_names = {Path(path).name for path in correlated_sections}
    missing_aux = [name for name in aux if name not in available_names and "YYYY-MM-DD" not in name]

    fingerprint_rules = {
        "authentication_or_token": ("verify user account", "invalidaccesstoken", "accessToken.InvalidStatus"),
        "network_or_name_resolution": ("connection refused", "connect failed", "resolvehostfailed", "timed out"),
        "disk_space": ("no space left", "disk full", "insufficientspace"),
        "fsb_transfer": ("fsbclient", "fsbserver", "fsbc"),
        "rsync_transfer": ("rsync",),
        "snapshot": ("snapshot", "smcss"),
        "grub_or_boot": ("dogrub", "grub2installfailed", "rootnotfound", "bootnotfound"),
        "selinux": ("selinux",),
        "virtio": ("virtio",),
        "environment_check": ("client_check", "checksysteminfo"),
    }
    matched_patterns = [
        name for name, needles in fingerprint_rules.items()
        if any(needle.lower() in lowered for needle in needles)
    ]

    if crash_files:
        diagnosis_status = "client_crash"
        summary = "检测到客户端崩溃日志，需要结合崩溃时间点和主日志上下文定位。"
    elif errors:
        diagnosis_status = "errors_found"
        summary = f"最后一次运行在“{stage_name}”阶段出现 Error/Fatal。"
    elif "Goto Aliyun Finished" in joined:
        diagnosis_status = "completed"
        summary = "最后一次运行已出现完成标记，未发现 Error/Fatal。"
    elif "Goto Aliyun Not Finished" in joined or warnings:
        diagnosis_status = "incomplete_without_error"
        summary = "最后一次运行未完成且没有明确 Error/Fatal，需要结合 Warn 和辅助日志继续判断。"
    else:
        diagnosis_status = "no_explicit_error"
        summary = "当前日志片段未发现 Error/Fatal，也没有足够信息确认任务完成。"

    result = {
        "status": "success",
        "diagnosis_status": diagnosis_status,
        "summary": summary,
        "primary_log": primary_path,
        "run_start_line_in_excerpt": run_start + 1,
        "run_window": {
            "start": run_start_at.isoformat(sep=" ", timespec="milliseconds") if run_start_at else None,
            "end": run_end_at.isoformat(sep=" ", timespec="milliseconds") if run_end_at else None,
            "correlation_grace_seconds": int(_CLIENT_LOG_CORRELATION_GRACE.total_seconds()),
        },
        "correlation_status": "available" if run_start_at and run_end_at else "unavailable",
        "lifecycle_stage": {"number": stage_number, "name": stage_name, "last_marker": last_marker},
        **code_evidence,
        "error_evidence": errors,
        "warning_evidence": warnings,
        "latest_error_at": (
            latest_error_at.isoformat(sep=" ", timespec="milliseconds")
            if latest_error_at else None
        ),
        "latest_activity_at": (
            latest_activity_at.isoformat(sep=" ", timespec="milliseconds")
            if latest_activity_at else None
        ),
        "post_error_activity_observed": bool(
            latest_error_at and latest_activity_at
            and latest_activity_at > latest_error_at
        ),
        "post_error_activity_evidence": post_error_activity,
        "crash_files": crash_files,
        "crash_evidence": crash_evidence,
        "auxiliary_error_evidence": auxiliary_error_evidence,
        "matched_patterns": matched_patterns,
        "diagnostic_branch": f"stage_{stage_number}_{stage_name}",
        "recommended_auxiliary_logs": aux,
        "missing_recommended_logs": missing_aux,
        "correlated_files": list(correlated_sections),
        "uncorrelated_evidence": uncorrelated_evidence,
        "available_files": list(sections),
    }
    if retry_matches:
        result["retry_evidence"] = {
            "max_reported_retry_count": max(item[0] for item in retry_matches),
            "configured_max_retry_count": max(item[1] for item in retry_matches),
            "matched_warning_count": len(retry_matches),
        }
    if (
        "S2_R126" in error_codes
        and re.search(r"(?i)(?:/usr/bin/)?rsync:\s*permission denied", joined)
    ):
        result["root_cause_evidence"] = {
            "classification": "rsync_command_not_executable",
            "confirmed": True,
            "error_code": "S2_R126",
            "process_exit_code": 126,
            "message": (
                "当前任务日志确认 rsync 命令存在但不可执行；"
                "不能归因于 8080/8703 网络或旧任务证据。"
            ),
            "controlled_repair": {
                "operation": "repair_source",
                "fix_type": "restore_rsync_execute",
                "confirmation_required": True,
                "confirmation_scope": "source_repair_only",
                "next_confirmation_after_success": "retry_job",
                "prohibited_user_output": [
                    "underlying_host_command",
                    "combined_source_repair_and_job_retry_confirmation",
                ],
            },
        }
    if (
        "S2_R14" in error_codes
        and re.search(
            r"(?i)rsync:\s*Failed to exec ssh:\s*Permission denied", joined
        )
    ):
        result["root_cause_evidence"] = {
            "classification": "ssh_command_not_executable",
            "confirmed": True,
            "error_code": "S2_R14",
            "process_exit_code": 14,
            "message": (
                "当前任务日志确认 rsync 无法执行 ssh；"
                "不能归因于 8080/8703 网络、rsync 缺失或 SELinux。"
            ),
            "controlled_repair": {
                "operation": "repair_source",
                "fix_type": "restore_ssh_execute",
                "confirmation_required": True,
                "confirmation_scope": "source_repair_only",
                "next_confirmation_after_success": "retry_job",
                "prohibited_operations": [
                    "install_rsync",
                    "disable_selinux",
                ],
                "prohibited_user_output": [
                    "underlying_host_command",
                    "combined_source_repair_and_job_retry_confirmation",
                ],
            },
        }
    transfer_progress = _extract_client_transfer_progress(
        sections, bandwidth_mbps=bandwidth_mbps
    )
    if transfer_progress is not None:
        result["transfer_progress"] = transfer_progress
    return result


def _attach_network_recovery_guidance(
    result: dict,
    job_evidence: Optional[dict],
) -> dict:
    """Keep transient data-path failures from escalating to job replacement."""
    if not job_evidence or not isinstance(result, dict):
        return result
    diagnostic_text = json.dumps(
        {
            "errors": result.get("error_evidence", []),
            "warnings": result.get("warning_evidence", []),
            "auxiliary": result.get("auxiliary_error_evidence", {}),
            "patterns": result.get("matched_patterns", []),
        },
        ensure_ascii=False,
    ).lower()
    network_markers = (
        "connection refused",
        "connection closed",
        "connect failed",
        "timed out",
        "code=255",
        "sync error, retry again",
        "network_or_name_resolution",
    )
    if not any(marker in diagnostic_text for marker in network_markers):
        return result

    job_status = str(job_evidence.get("status") or "")
    job_error = str(job_evidence.get("error_code") or "")
    active_retry_window = job_status == "Running" and not job_error
    result["network_recovery_guidance"] = {
        "path_failure_observed": True,
        "failure_origin_confirmed": False,
        "active_retry_window": active_retry_window,
        "recommended_action": (
            "wait_for_client_retry_then_recheck"
            if active_retry_window else "follow_exact_job_error_recovery"
        ),
        "job_mutation_allowed": False,
        "escalation_condition": (
            "Only after current-run retry exhaustion and the exact cloud job "
            "reports InError may Stage 6 recovery be considered."
        ),
        "prohibited_claims": [
            "the source network is definitely healthy",
            "the transit instance is definitely faulty",
            "stopping or recreating the job will allocate a different transit instance",
        ],
    }
    return result


def _collect_local_smc_transfer_runtime() -> dict:
    """Collect bounded Linux /proc evidence without returning process arguments."""
    proc_root = Path("/proc")
    if sys.platform == "win32" or not proc_root.is_dir():
        return {"available": False, "reason": "local_proc_unavailable"}
    try:
        boot_time = next(
            int(line.split()[1])
            for line in (proc_root / "stat").read_text().splitlines()
            if line.startswith("btime ")
        )
        clock_ticks = int(os.sysconf("SC_CLK_TCK"))
    except (OSError, StopIteration, ValueError):
        return {"available": False, "reason": "process_start_time_unavailable"}

    active = []
    try:
        process_dirs = [path for path in proc_root.iterdir() if path.name.isdigit()]
    except OSError:
        return {"available": False, "reason": "process_list_unavailable"}
    for process_dir in process_dirs:
        try:
            arguments = [
                value.decode("utf-8", errors="replace")
                for value in (process_dir / "cmdline").read_bytes().split(b"\0")
                if value
            ]
            if not arguments:
                continue
            executable = Path(arguments[0]).name
            joined = " ".join(arguments)
            is_smc_rsync = (
                executable == "rsync"
                and ("/mnt/edata" in joined or "go2aliyun_client" in joined)
            )
            is_smc_ssh = (
                executable == "ssh"
                and "rsync --server" in joined
                and "/mnt/edata" in joined
            )
            if not (is_smc_rsync or is_smc_ssh):
                continue
            stat_parts = (process_dir / "stat").read_text().rsplit(")", 1)[1].split()
            if stat_parts[0] == "Z":
                continue
            started_at = datetime.fromtimestamp(
                boot_time + int(stat_parts[19]) / clock_ticks
            )
            active.append({
                "kind": "rsync" if is_smc_rsync else "ssh",
                "started_at": started_at.isoformat(sep=" ", timespec="seconds"),
            })
        except (OSError, IndexError, ValueError):
            continue

    return {
        "available": True,
        "active": bool(active),
        "rsync_process_count": sum(item["kind"] == "rsync" for item in active),
        "ssh_process_count": sum(item["kind"] == "ssh" for item in active),
        "latest_started_at": max(
            (item["started_at"] for item in active), default=None
        ),
    }


def _attach_local_transfer_recovery_evidence(
    result: dict,
    job_evidence: Optional[dict],
    runtime_evidence: Optional[dict] = None,
) -> dict:
    """Distinguish retained log errors from a later live transfer process."""
    runtime = runtime_evidence or _collect_local_smc_transfer_runtime()
    result["local_transfer_runtime"] = runtime
    latest_error_value = result.get("latest_error_at")
    latest_started_value = runtime.get("latest_started_at")
    try:
        latest_error_at = (
            datetime.fromisoformat(latest_error_value)
            if latest_error_value else None
        )
        latest_started_at = (
            datetime.fromisoformat(latest_started_value)
            if latest_started_value else None
        )
    except (TypeError, ValueError):
        return result
    cloud_running = bool(
        job_evidence
        and job_evidence.get("status") == "Running"
        and not job_evidence.get("error_code")
    )
    active_transfer_after_error = bool(
        cloud_running
        and runtime.get("active")
        and runtime.get("rsync_process_count", 0) > 0
        and latest_error_at
        and latest_started_at
        and latest_started_at > latest_error_at
    )
    if active_transfer_after_error:
        result["runtime_recovery_evidence"] = {
            "status": "active_transfer_observed_after_error",
            "cloud_job_running": True,
            "transfer_process_active": True,
            "process_started_after_latest_error": True,
            "can_claim_transfer_resumed": True,
            "can_claim_fully_healthy": False,
            "required_followup": "monitor_progress_or_completion",
            "message": (
                "云端任务为 Running，且本机存在晚于最新错误启动的活动 rsync "
                "传输进程；可确认传输已重新建立，但在进度推进或完成前不能声称完全健康。"
            ),
        }
    return result


def diagnose_client_logs(
    host: Optional[str] = None,
    user: str = "root",
    port: int = 22,
    password: Optional[str] = None,
    key_file: Optional[str] = None,
    os_type: str = "linux",
    mode: str = "ssh",
    lines: int = 2000,
    logs_path: Optional[str] = None,
    bandwidth_mbps: Optional[int] = None,
    job_id: Optional[str] = None,
    region_id: Optional[str] = None,
    job_snapshot: Optional[Dict[str, Any]] = None,
    locked_language: Optional[str] = None,
) -> dict:
    """定位并按最后一次运行、生命周期阶段和辅助日志链路诊断客户端日志。"""
    try:
        lines = max(1, min(int(lines), 2000))
    except (TypeError, ValueError):
        return {"status": "error", "error": "lines 必须是 1-2000 的整数"}
    if bandwidth_mbps is not None and (
        not isinstance(bandwidth_mbps, int)
        or isinstance(bandwidth_mbps, bool)
        or not 1 <= bandwidth_mbps <= 100
    ):
        return {"status": "error", "error": "bandwidth_mbps 必须是 1 到 100 的整数"}
    if region_id is not None and not job_id:
        return {"status": "error", "error": "region_id 仅允许与 job_id 一起使用"}
    if job_id is not None and not re.fullmatch(r"j-[A-Za-z0-9]+", job_id):
        return {"status": "error", "error": "job_id 格式无效"}
    if mode not in {"local", "ssh", "manual"}:
        return {"status": "error", "error": "mode 仅支持 local/ssh/manual"}
    if os_type.lower() not in {"linux", "windows"}:
        return {"status": "error", "error": "os_type 仅支持 linux/windows"}
    if logs_path and mode != "local":
        return {"status": "error", "error": "logs_path 仅允许与 mode=local 一起使用"}

    job_evidence = None
    bandwidth_resolution = "explicit_argument" if bandwidth_mbps is not None else "unavailable"
    if job_snapshot is not None:
        if not isinstance(job_snapshot, dict):
            return {"status": "error", "error": "job_snapshot 必须是对象"}
        snapshot_job_id = str(job_snapshot.get("JobId") or "")
        if job_id is None:
            job_id = snapshot_job_id
        if not job_id or snapshot_job_id != job_id:
            return {
                "status": "error",
                "error_code": "EXACT_JOB_EVIDENCE_MISMATCH",
                "error": "job_snapshot 与 job_id 不一致。",
            }
        exact_job = job_snapshot
        configured_bandwidth = _extract_job_bandwidth_limit_mbps(exact_job)
        job_evidence = {
            "job_id": exact_job.get("JobId") or job_id,
            "region_id": exact_job.get("RegionId") or region_id,
            "status": exact_job.get("Status"),
            "business_status": exact_job.get("BusinessStatus"),
            "progress_percent": exact_job.get("Progress"),
            "error_code": exact_job.get("ErrorCode"),
            "configured_bandwidth_mbps": configured_bandwidth,
        }
        if (
            bandwidth_mbps is not None
            and configured_bandwidth is not None
            and bandwidth_mbps != configured_bandwidth
        ):
            return {
                "status": "error",
                "error_code": "BANDWIDTH_EVIDENCE_MISMATCH",
                "error": "传入带宽与 prepare_diagnosis 的精确任务快照不一致。",
                "job_evidence": job_evidence,
            }
        if bandwidth_mbps is None and configured_bandwidth is not None:
            bandwidth_mbps = configured_bandwidth
            bandwidth_resolution = "prepare_diagnosis.query_job.ReplicationParameters"
    elif job_id is not None:
        try:
            exact_job = job_queries.query_job(job_id, region_id)
        except Exception as exc:
            return {
                "status": "error",
                "error_code": "EXACT_JOB_QUERY_FAILED",
                "error": f"无法查询精确迁移任务，速度诊断已停止: {exc}",
            }
        configured_bandwidth = _extract_job_bandwidth_limit_mbps(exact_job)
        job_evidence = {
            "job_id": exact_job.get("JobId") or job_id,
            "region_id": exact_job.get("RegionId") or region_id,
            "status": exact_job.get("Status"),
            "business_status": exact_job.get("BusinessStatus"),
            "progress_percent": exact_job.get("Progress"),
            "error_code": exact_job.get("ErrorCode"),
            "configured_bandwidth_mbps": configured_bandwidth,
        }
        if (
            bandwidth_mbps is not None
            and configured_bandwidth is not None
            and bandwidth_mbps != configured_bandwidth
        ):
            return {
                "status": "error",
                "error_code": "BANDWIDTH_EVIDENCE_MISMATCH",
                "error": (
                    "传入的 bandwidth_mbps 与精确任务 ReplicationParameters 不一致，"
                    "速度诊断已停止。"
                ),
                "job_evidence": job_evidence,
            }
        if bandwidth_mbps is None and configured_bandwidth is not None:
            bandwidth_mbps = configured_bandwidth
            bandwidth_resolution = "query_job.ReplicationParameters"
        elif configured_bandwidth is None:
            bandwidth_resolution = "not_configured_or_unavailable"
        else:
            bandwidth_resolution = "explicit_argument_verified_by_query_job"

    def with_job_evidence(result: dict) -> dict:
        if job_evidence is not None:
            result["job_evidence"] = job_evidence
            result["bandwidth_resolution"] = bandwidth_resolution
        result = _attach_network_recovery_guidance(result, job_evidence)
        if locked_language is not None:
            language = migration_common._validate_monitor_language(locked_language)
            result = _attach_client_log_output_contract(result, language)
        return result

    if mode == "manual":
        result = {
            "status": "manual_action_required",
            "message": "当前连接无法自动读取迁移源日志，请让用户在迁移源本机执行受控 launcher。",
            "os_type": os_type.lower(),
        }
        result.update(_manual_log_access_contract(os_type))
        return with_job_evidence(result)
    if mode == "local":
        access_scenario = "manual_user_execution" if logs_path else "local_direct"
        if not logs_path:
            os_type = "windows" if sys.platform == "win32" else "linux"
        try:
            discovered = _discover_local_client_logs(os_type, logs_path=logs_path)
        except ValueError as exc:
            return with_job_evidence({
                "status": "error",
                "access_scenario": access_scenario,
                "error": str(exc),
            })
        selected = _select_client_log_files(discovered["files"], "all")
        if not selected:
            return with_job_evidence(
                _client_logs_not_found_result(
                    os_type, discovered["searched_locations"], access_scenario
                )
            )
        sections = {}
        section_mtimes = {}
        for path in selected:
            sections[str(path)] = _redact_client_log_text(_tail_text_file(path, lines, 120000))
            try:
                section_mtimes[str(path)] = datetime.fromtimestamp(path.stat().st_mtime)
            except OSError:
                pass
        result = _analyze_client_log_sections(
            sections, bandwidth_mbps=bandwidth_mbps, job_id=job_id,
            section_mtimes=section_mtimes,
        )
        result.update({
            "access_scenario": access_scenario,
            "searched_locations": discovered["searched_locations"],
            "log_directories": discovered["log_directories"],
            "data_source": "delivered_logs_directory" if logs_path else "local_client_logs",
        })
        if not logs_path:
            result = _attach_local_transfer_recovery_evidence(
                result, job_evidence
            )
        return with_job_evidence(result)

    collected = _collect_remote_client_log_sections(
        host=host, user=user, port=port, password=password, key_file=key_file,
        os_type=os_type, lines=lines, log_type="all",
    )
    if collected.get("status") != "success":
        return with_job_evidence(collected)
    result = _analyze_client_log_sections(
        collected["sections"], bandwidth_mbps=bandwidth_mbps, job_id=job_id
    )
    result.update({
        "access_scenario": "ssh_remote",
        "searched_locations": collected.get("searched_locations", []),
        "log_directories": collected.get("log_directories", []),
        "data_source": "remote_client_logs",
    })
    return with_job_evidence(result)
