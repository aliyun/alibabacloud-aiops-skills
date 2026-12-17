"""Monitor planning: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import os
import re
import stat
import json
import shlex
import hashlib
import tempfile
import uuid
from pathlib import Path
from typing import Optional, Dict, Any, Tuple
import migration_constants
import display_helpers
from cli_args import trusted_args_dirs as _credential_args_dirs
import migration_common
import registry_bridge


_SCRIPT_DIR = Path(__file__).resolve().parent


_GUIDED_MONITORING_MODES = {"auto", "scheduler", "manual_query"}


def _resolve_guided_monitoring_mode(
    guided_record: bool,
    locked_language: str,
    trusted_runtime_identity: str,
    monitoring_mode: str,
) -> str:
    """Separate migration authorization from optional scheduler capability."""
    if not guided_record:
        return "none"
    if locked_language not in {"zh-CN", "en-US"}:
        raise ValueError(
            "MONITOR_HANDOFF_CONTEXT_REQUIRED: guided create_job/start_job "
            "必须提供 locked_language=zh-CN 或 en-US；云端操作尚未执行。"
        )
    if monitoring_mode not in _GUIDED_MONITORING_MODES:
        raise ValueError(
            "monitoring_mode 必须是 auto、scheduler 或 manual_query。"
        )

    from launcher_contract import (
        LauncherContractError,
        verify_scheduler_runtime_identity,
    )

    try:
        verify_scheduler_runtime_identity(trusted_runtime_identity)
        identity_verified = True
    except LauncherContractError:
        identity_verified = False
    resolved = monitoring_mode
    if monitoring_mode == "auto":
        resolved = "scheduler" if identity_verified else "manual_query"
    if resolved == "scheduler" and not identity_verified:
        raise ValueError(
            "MONITOR_HANDOFF_CONTEXT_REQUIRED: scheduler 模式需要宿主提供唯一且已验证的 "
            "调度能力；云端操作尚未执行。"
        )
    return resolved


def _render_manual_monitor_handoff_message(
    *,
    job_id: str,
    monitor_phase: str,
    locked_language: str,
) -> str:
    phase = "正式迁移" if monitor_phase == "formal" else "迁移演练"
    phase_en = "formal migration" if monitor_phase == "formal" else "migration test run"
    if locked_language == "en-US":
        return "\n".join([
            "### Migration Started — Manual Progress Checks",
            "",
            "| Item | Details |",
            "|---|---|",
            f"| Migration job | {display_helpers._sanitize_markdown_cell(job_id, 'Not captured')} |",
            f"| Current phase | {phase_en} |",
            "| Automatic monitoring | Not enabled |",
            "| Next option | Migration continues in the cloud; ask me for the latest progress at any time |",
        ])
    return "\n".join([
        "### 迁移已启动—人工查询进度",
        "",
        "| 项目 | 内容 |",
        "|---|---|",
        f"| 迁移任务 | {display_helpers._sanitize_markdown_cell(job_id, '未获取')} |",
        f"| 当前阶段 | {phase} |",
        "| 自动监控 | 未开启 |",
        "| 后续方式 | 迁移仍在云端运行；请随时让我查询最新进度 |",
    ])


def _attach_manual_monitor_handoff_contract(
    result: dict,
    *,
    job_id: str,
    monitor_phase: str,
    locked_language: str,
) -> dict:
    """Return a terminal, scheduler-free continuation for generic Agents."""
    result["MonitorPlan"] = {
        "status": "manual_query",
        "monitoring_mode": "manual_query",
        "job_id": job_id,
        "monitor_phase": monitor_phase,
        "query_command": "query_workflow_progress",
    }
    result.update({
        "monitoring_mode": "manual_query",
        "next_operation": "wait_for_user_progress_request",
        "next_allowed_operations": [],
        "post_result_allowed_tool_names": [],
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
        "assistant_turn_terminal": True,
        "message_contract": migration_common._terminal_message_contract(
            "manual_monitor_handoff.message"
        ),
        "message": _render_manual_monitor_handoff_message(
            job_id=job_id,
            monitor_phase=monitor_phase,
            locked_language=locked_language,
        ),
    })
    return result


def _attach_monitor_handoff_contract(result: dict, monitor_plan: dict) -> dict:
    """Make the post-mutation launcher boundary explicit and machine-readable."""
    result["MonitorPlan"] = monitor_plan
    result["additional_launcher_operations_allowed"] = False
    result["launcher_operation_budget_remaining"] = 0
    if monitor_plan.get("status") == "success":
        result["next_operation"] = "create_monitor_from_plan"
        result["next_allowed_operations"] = [
            "cron_add",
            "cron_get",
            "cron_remove_failed_new_task",
        ]
        if "terminal_self_removal" in monitor_plan.get("cron_adapter_contract", {}):
            result["next_allowed_operations"].append("cron_list")
        result["post_result_allowed_tool_names"] = ["cron"]
    else:
        result["next_operation"] = "report_monitor_setup_unavailable"
        result["next_allowed_operations"] = []
        result["post_result_allowed_tool_names"] = []
    return result


_MONITOR_TEST_RUN_MODES = {"only_test", "auto_running"}


class MonitorRegistryRecordNotFound(ValueError):
    """No local workflow owns this job; scheduled monitoring still requires one."""


def _load_monitor_registry_record(
    job_id: str,
    region_id: str,
) -> Dict[str, Any]:
    """Load the one workflow-authoritative Registry record for a monitor.

    A previous entry attempt can leave a shadow record bound to the same job
    before its Stage 3 identity is complete. That incomplete record must not
    make an otherwise exact Stage 3-7 record unusable. Accept duplicates only
    when exactly one record has the persisted region, workflow stage, and
    test-run mode required by the original mainline. Nothing is merged or
    deleted here.
    """
    import registry_service

    records = registry_service.registry_list().get("sources", [])
    matches = [
        record
        for record in records
        if isinstance(record, dict) and record.get("job_id") == job_id
    ]
    authoritative = [
        record
        for record in matches
        if str(record.get("region_id", "") or "").strip() == region_id
        and record.get("stage") in {3, 4, 5, 6, 7}
        and str(record.get("test_run_mode", "") or "")
        in _MONITOR_TEST_RUN_MODES
    ]
    if len(authoritative) == 1:
        return authoritative[0]
    if len(matches) != 1:
        reason = "不存在" if not matches else "存在重复记录"
        error_type = MonitorRegistryRecordNotFound if not matches else ValueError
        raise error_type(
            f"MONITOR_REGISTRY_IDENTITY_INVALID: 任务 {job_id} 在 "
            f"Migration Registry 中{reason}；监控已停止，需先修复记录。"
        )
    record = matches[0]
    persisted_region = str(record.get("region_id", "") or "").strip()
    if not persisted_region or persisted_region != region_id:
        raise ValueError(
            "MONITOR_REGISTRY_REGION_MISMATCH: 监控地域与 Migration Registry "
            "中的任务地域不一致；需先修复记录。"
        )
    test_run_mode = str(record.get("test_run_mode", "") or "")
    if test_run_mode not in _MONITOR_TEST_RUN_MODES:
        raise ValueError(
            "MONITOR_TEST_RUN_MODE_MISSING: Migration Registry 未保存有效的 "
            "test_run_mode；需先修复记录。"
        )
    return record


def _interval_from_duration_minutes(duration_minutes: float) -> int:
    if duration_minutes <= 60:
        return 120
    if duration_minutes <= 180:
        return 180
    if duration_minutes <= 360:
        return 300
    if duration_minutes <= 720:
        return 600
    return 900


def _interval_from_data_gb(total_data_gb: float) -> int:
    if total_data_gb <= 50:
        return 120
    if total_data_gb <= 200:
        return 180
    if total_data_gb <= 500:
        return 300
    if total_data_gb <= 1024:
        return 600
    return 900


def _select_formal_monitor_interval(
    record: Dict[str, Any],
    user_interval_seconds: Optional[int] = None,
) -> Tuple[int, str]:
    """Choose the formal interval from persisted evidence in fixed precedence."""
    requested = migration_common._validate_monitor_interval(user_interval_seconds)
    if requested is not None:
        if requested < 120:
            return 120, "user_minimum_120_seconds"
        return requested, "user_interval_seconds"

    performance = record.get("test_run_performance")
    performance = performance if isinstance(performance, dict) else {}
    estimate = performance.get("estimate")
    estimate = estimate if isinstance(estimate, dict) else {}
    duration = display_helpers._positive_number(estimate.get("estimated_total_minutes"))
    if performance.get("available") is True and duration is not None:
        return (
            _interval_from_duration_minutes(duration),
            "test_run_performance.estimate.estimated_total_minutes",
        )

    cost_gate = record.get("cost_gate")
    cost_gate = cost_gate if isinstance(cost_gate, dict) else {}
    parameters = cost_gate.get("parameters")
    parameters = parameters if isinstance(parameters, dict) else {}
    duration = display_helpers._positive_number(parameters.get("estimated_duration_minutes"))
    if duration is not None:
        return (
            _interval_from_duration_minutes(duration),
            "cost_gate.parameters.estimated_duration_minutes",
        )

    source_analysis = record.get("source_analysis")
    source_analysis = (
        source_analysis if isinstance(source_analysis, dict) else {}
    )
    total_data_gb = display_helpers._positive_number(
        source_analysis.get("total_actual_data_gb")
    )
    if total_data_gb is not None:
        return (
            _interval_from_data_gb(total_data_gb),
            "source_analysis.total_actual_data_gb",
        )
    return 300, "formal_fallback"


def _monitor_tick_args(
    *,
    job_id: str,
    region_id: str,
    monitor_phase: str,
    locked_language: str,
    user_interval_seconds: Optional[int],
) -> Dict[str, Any]:
    args: Dict[str, Any] = {
        "contract_version": migration_constants._MONITOR_CONTRACT_VERSION,
        "job_id": job_id,
        "region_id": region_id,
        "monitor_phase": monitor_phase,
        "locked_language": locked_language,
    }
    if user_interval_seconds is not None:
        args["user_interval_seconds"] = user_interval_seconds
    return args


def _write_persistent_monitor_args_file(
    file_name: str,
    canonical_args: str,
) -> Tuple[Path, bool]:
    """Create one non-sensitive Windows monitor args file without overwriting."""
    trusted_dir = None
    for candidate in _credential_args_dirs():
        try:
            resolved = candidate.resolve(strict=True)
        except OSError:
            continue
        if resolved.is_dir():
            trusted_dir = resolved
            break
    if trusted_dir is None:
        raise ValueError(
            "MONITOR_ARGS_DIR_UNAVAILABLE: Windows 监控需要可验证的 AI Agent 工作区；"
            "请通过 SMC_CONNECTION_ARGS_DIR 指定已存在目录。"
        )
    target = trusted_dir / file_name
    if target.is_symlink():
        raise ValueError("监控参数文件禁止使用符号链接。")
    if target.exists():
        if target.is_file() and target.read_text(encoding="utf-8") == canonical_args:
            return target, False
        raise ValueError(
            "MONITOR_ARGS_CONFLICT: 同名持久监控参数文件已存在且内容不同；"
            "禁止覆盖可能仍被调度任务使用的文件。"
        )
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{file_name}.",
        dir=str(trusted_dir),
    )
    temp_path = Path(temp_name)
    moved = False
    try:
        with os.fdopen(fd, "wb") as stream:
            if os.name != "nt":
                os.fchmod(stream.fileno(), 0o600)
            stream.write(canonical_args.encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        # On Windows rename never replaces the target. Publishing a hard link
        # there lets concurrent readers block deletion of the temporary name.
        if os.name == "nt":
            os.rename(temp_path, target)
            moved = True
        else:
            os.link(temp_path, target)
    except FileExistsError:
        if (
            not target.is_symlink()
            and target.is_file()
            and target.read_text(encoding="utf-8") == canonical_args
        ):
            return target, False
        raise ValueError(
            "MONITOR_ARGS_CONFLICT: 并发创建了内容不同的同名监控参数文件。"
        )
    finally:
        if not moved:
            temp_path.unlink(missing_ok=True)
    return target, True


_WINDOWS_SCHEDULER_UNSAFE_PATH = re.compile(
    r"[\s\"'`$&|;<>(){}\[\]*?!#%,]"
)


def _windows_scheduler_path_token(path: Path, field_name: str) -> str:
    """Return one PowerShell-safe, directly executable absolute path token."""
    token = str(path)
    if (
        not token
        or token != token.strip()
        or not path.is_absolute()
        or _WINDOWS_SCHEDULER_UNSAFE_PATH.search(token)
    ):
        raise ValueError(
            "MONITOR_WINDOWS_EXEC_PATH_UNSAFE: Windows 自动监控要求 "
            f"{field_name} 使用无需 shell 引号的安全绝对路径；请改用无空格路径安装，"
            "或使用人工进度查询。"
        )
    return token


_MONITOR_SETUP_TASK_ID_TOKEN = "<<SMC_PERSISTED_MONITOR_TASK_ID>>"


_MONITOR_SETUP_CHANNEL_TOKEN = "<<SMC_VERIFIED_CHANNEL>>"


_MONITOR_SETUP_TARGET_TOKEN = "<<SMC_VERIFIED_TARGET>>"


def _monitor_setup_output_contract(
    *,
    job_id: str,
    monitor_phase: str,
    interval_seconds: int,
    interval_source: str,
    language: str,
) -> Dict[str, Any]:
    """Declare Skill-owned copy that only a verified host readback may complete."""
    if language == "en-US":
        phase = "test run" if monitor_phase == "test_run" else "formal migration"
        labels = ("Item", "Details", "Migration job", "Monitor task", "Monitoring phase",
                  "Check interval", "Selection basis", "Result location", "Delivery verification")
        locations = {
            "bound_transcript": ("current conversation", "passed (no external delivery)"),
            "history_only": ("scheduler run history", "passed (history-only mode)"),
            "external_message": (
                f"external target: channel={_MONITOR_SETUP_CHANNEL_TOKEN}, "
                f"to={_MONITOR_SETUP_TARGET_TOKEN}",
                "passed (one exact external target)",
            ),
        }
        ending = (
            "I will update progress at the location above and clean up the monitor "
            "by its persisted task ID at a terminal state."
        )
    else:
        phase = "迁移演练" if monitor_phase == "test_run" else "正式迁移"
        labels = ("项目", "内容", "迁移任务", "监控任务", "监控阶段", "检查间隔",
                  "选择依据", "结果位置", "投递校验")
        locations = {
            "bound_transcript": ("当前对话", "已通过（无外部投递）"),
            "history_only": ("调度运行历史", "已通过（仅保留运行历史）"),
            "external_message": (
                f"外部目标: channel={_MONITOR_SETUP_CHANNEL_TOKEN}, "
                f"to={_MONITOR_SETUP_TARGET_TOKEN}",
                "已通过（单一精确外部目标）",
            ),
        }
        ending = "我会按上述位置更新进度；终态会使用当前任务的持久化 ID 清理监控。"

    def message(result_location: str, delivery_verification: str) -> str:
        seconds = "seconds" if language == "en-US" else "秒"
        title = "Automatic Monitoring Enabled" if language == "en-US" else "自动监控已开启"
        return "\n".join([
            f"### {title}", "", f"| {labels[0]} | {labels[1]} |", "|---|---|",
            f"| {labels[2]} | {job_id} |",
            f"| {labels[3]} | {_MONITOR_SETUP_TASK_ID_TOKEN} |",
            f"| {labels[4]} | {phase} |",
            f"| {labels[5]} | {interval_seconds} {seconds} |",
            f"| {labels[6]} | {interval_source} |",
            f"| {labels[7]} | {result_location} |",
            f"| {labels[8]} | {delivery_verification} |", "", ending,
        ])
    return {
        "authority": "scheduler_adapter.after_verified_readback",
        "render": "verbatim_terminal",
        "messages": {
            key: message(*values) for key, values in locations.items()
        },
        "tokens": {
            "persisted_task_id": _MONITOR_SETUP_TASK_ID_TOKEN,
            "channel": _MONITOR_SETUP_CHANNEL_TOKEN,
            "target": _MONITOR_SETUP_TARGET_TOKEN,
        },
    }


def _monitor_launcher(tick_args, job_id, phase, verified_runtime_identity):
    canonical_args = json.dumps(
        tick_args,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    safe_job_token = re.sub(r"[^a-zA-Z0-9._-]", "", job_id)
    if safe_job_token != job_id or not safe_job_token:
        raise ValueError("job_id 含不能用于监控参数文件名的字符。")
    # Immutable artifacts belong to the exact tick arguments, not just the job.
    # Retain old files: a persisted scheduler may still reference any of them.
    args_digest = hashlib.sha256(canonical_args.encode("utf-8")).hexdigest()
    windows_args_file = {
        "name": f"monitor_tick_{safe_job_token}_{phase}_{args_digest}.json",
        "content": tick_args,
        "persistent": True,
        "created": False,
    }
    if os.name == "nt":
        launcher_token = _windows_scheduler_path_token(
            _SCRIPT_DIR / "smc.cmd",
            "smc.cmd",
        )
        args_path, args_created = _write_persistent_monitor_args_file(
            windows_args_file["name"],
            canonical_args,
        )
        try:
            args_path_token = _windows_scheduler_path_token(
                args_path,
                "monitor args file",
            )
        except ValueError:
            if args_created:
                try:
                    args_path.unlink()
                except OSError:
                    pass
            raise
        windows_args_file["path"] = str(args_path)
        windows_args_file["created"] = args_created
        monitor_tick_invocation = (
            f"{launcher_token} monitor_tick "
            f"--monitor-args-file {args_path_token}"
        )
        invocation_platform = "windows"
    else:
        from launcher_contract import select_posix_launcher

        wrapper_path = _SCRIPT_DIR / "smc.sh"
        selection = select_posix_launcher(
            trusted_runtime_identity=verified_runtime_identity,
            skill_root=str(_SCRIPT_DIR.parent),
            wrapper="smc.sh",
            wrapper_mode=stat.S_IMODE(wrapper_path.stat().st_mode),
        )
        monitor_tick_invocation = shlex.join(
            (*selection.argv_prefix, "monitor_tick", canonical_args)
        )
        invocation_platform = selection.runtime_identity
    return monitor_tick_invocation, invocation_platform, windows_args_file, args_digest


def _build_monitor_job(tick_args, runtime, task_name, test_run_mode, interval):
    language = tick_args["locked_language"]
    phase = tick_args["monitor_phase"]
    deferred = "delivery_instance" in tick_args
    invocation, platform, artifact, args_digest = _monitor_launcher(
        tick_args, tick_args["job_id"], phase, runtime,
    )
    if language == "zh-CN":
        prompt_lines = [
            "请用中文回复。",
            "MONITOR_CONTRACT_VERSION=2",
            f"MONITOR_PHASE={phase}",
            f"TEST_RUN_MODE={test_run_mode}",
            "这是隔离上下文的定时监控轮次；忽略此前对话，不要继续任何待处理的聊天动作。",
            "第一步：只执行一次下面这条 launcher 命令：",
            invocation,
            "此前的确认、待处理动作和工具结果均已过期；本次 monitor_tick 结果是唯一依据。",
            "结果会耗尽本轮 launcher 预算：additional_launcher_operations_allowed=false，launcher_operation_budget_remaining=0。",
            "第一步之后禁止再次调用 exec；只允许执行结果要求的 cron 清理、更新或回读。",
            "没有有效的 monitor_tick JSON 结果时，不得调用 cron、修改任务或推断 SMC 状态；直接结束本轮。",
            ("终态 delivery_step=announce 时立即原样返回 message，不调用调度工具。"
             if deferred else "cleanup_required=true 时，使用当前任务持久化 ID 删除当前任务；任务已不存在也视为成功。"),
            "cleanup_required=false 时，禁止删除、停止或替换当前任务。next_interval_seconds=null 时不调用调度工具，直接返回 message。",
            (f"非终态 next_interval_seconds 不等于基础间隔 {interval} 秒时，调用当前任务的 next_check，in 使用该秒数加 s；检查返回的 delayMs。"
             if deferred else "仅当 next_interval_seconds 变化时更新当前任务间隔，然后回读确认。按当前调度工具的 update 定义，用 job 或 patch 中的一个传入 schedule。"),
            "assistant_turn_terminal=true：完成必要的 cron 操作后，只原样返回 monitor_tick.message，前后不得添加内容。",
            "不得自行解释 SMC 状态，也不得调用其他 SMC 或 Registry 命令。",
            "不得在 message 外添加耗时、剩余时间、速度、摘要或建议。",
        ]
    else:
        prompt_lines = [
            "Reply in English.",
            "MONITOR_CONTRACT_VERSION=2",
            f"MONITOR_PHASE={phase}",
            f"TEST_RUN_MODE={test_run_mode}",
            "This is a context-isolated scheduled monitor turn; ignore every conversation message and never continue a pending chat action.",
            "FIRST ACTION: execute exactly this launcher operation once:",
            invocation,
            "Treat prior confirmations, pending actions, and tool results as stale; this tick result is the sole authority.",
            "The result exhausts this turn's launcher budget: additional_launcher_operations_allowed=false and launcher_operation_budget_remaining=0.",
            "After FIRST ACTION, never use exec again; only the result's required cron cleanup/update/readback is allowed.",
            "Without a valid monitor_tick JSON result, never call cron, remove/update this task, or infer SMC state; end this turn.",
            ("For terminal delivery_step=announce return message verbatim immediately without a scheduler call."
             if deferred else "If cleanup_required=true, remove this current task by its persisted current-task ID; already absent is success."),
            "Never remove, stop, or replace the task when cleanup_required=false. For next_interval_seconds=null, return message without scheduler calls.",
            (f"For nonterminal intervals other than the base {interval} seconds, call this job’s next_check with in set to the returned seconds followed by s; verify delayMs."
             if deferred else "Otherwise update its interval only when next_interval_seconds changed, then read it back. Pass schedule under the update tool’s declared job or patch field, using only one."),
            "assistant_turn_terminal=true: return monitor_tick.message verbatim after required cron work, with nothing before or after it.",
            "Never infer SMC state or call another SMC or Registry command.",
            "Never add elapsed, remaining-time, speed, summary, or advice outside message.",
        ]
    if deferred:
        prompt_lines.extend([
            "delivery_step=verify 时，只查当前任务持久化 ID 的 runs。与 receipt_summary 一致且 deliveryStatus=delivered：只删除当前任务，静默结束（NO_REPLY）。"
            if language == "zh-CN" else
            "For delivery_step=verify, read runs for this current persisted task ID only. If receipt_summary matches a delivered run, remove only this task and end silently (NO_REPLY).",
            "匹配且明确未送达时只重发 message；证据不明确或 runs 读取失败时保留任务、只返回 NO_REPLY。verify 分支优先于一般的 message 输出要求。"
            if language == "zh-CN" else
            "If explicitly not delivered, retry message only. For ambiguous or unreadable evidence keep the job and return NO_REPLY. This verify branch overrides normal message rendering.",
        ])
    scheduler_prompt = "\n".join(prompt_lines)
    prompt_line_count = len(scheduler_prompt.splitlines())
    if prompt_line_count > 20:
        raise RuntimeError("MONITOR_PROMPT_TOO_LONG: 调度提示超过 20 行。")
    cron_job_base = {
        "name": task_name,
        "schedule": {"kind": "every", "everyMs": interval * 1000},
        "payload": {
            "kind": "agentTurn",
            "message": scheduler_prompt,
            "lightContext": True,
            "toolsAllow": ["exec", "cron"],
        },
        "enabled": True,
    }
    if deferred:
        # Native scheduled turns can pace themselves but cannot patch their job.
        cron_job_base["pacing"] = {"min": "120s"}
    canonical_job_base = json.dumps(
        cron_job_base,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return {
        "scheduler_prompt": scheduler_prompt,
        "monitor_tick_args": tick_args,
        "monitor_tick_invocation": invocation,
        "invocation_platform": platform,
        "windows_args_file": artifact,
        "cron_job_base": cron_job_base,
        "verification": {
            "prompt_line_count": prompt_line_count,
            "prompt_args_sha256": args_digest,
            "cron_job_base_sha256": hashlib.sha256(canonical_job_base.encode("utf-8")).hexdigest(),
        },
    }


def prepare_monitor_plan(
    job_id: str,
    monitor_phase: str,
    locked_language: str,
    region_id: Optional[str] = None,
    user_interval_seconds: Optional[int] = None,
    trusted_runtime_identity: str = "",
) -> dict:
    """Build scheduler payloads and hashes without cloud polling."""
    language = migration_common._validate_monitor_language(locked_language)
    phase = migration_common._validate_monitor_phase(monitor_phase)
    requested_interval = migration_common._validate_monitor_interval(user_interval_seconds)
    resolved_region = registry_bridge._resolve_job_region(job_id, region_id)
    record = _load_monitor_registry_record(job_id, resolved_region)
    # Retries rebuild the schedule for the same job without a new interval argument.
    if requested_interval is None:
        requested_interval = migration_common._validate_monitor_interval(record.get("user_interval_seconds"))
    formal_interval, formal_interval_source = (
        _select_formal_monitor_interval(record, requested_interval)
    )
    interval = 120 if phase == "test_run" else formal_interval
    interval_source = (
        "test_run_fixed_120_seconds"
        if phase == "test_run"
        else formal_interval_source
    )
    test_run_mode = str(record["test_run_mode"])
    task_name = (
        f"迁移进度监控 - {job_id}"
        if language == "zh-CN"
        else f"Migration progress monitor - {job_id}"
    )
    tick_args = _monitor_tick_args(
        job_id=job_id,
        region_id=resolved_region,
        monitor_phase=phase,
        locked_language=language,
        user_interval_seconds=requested_interval,
    )
    from launcher_contract import (
        LauncherContractError,
        verify_scheduler_runtime_identity,
    )

    try:
        verified_runtime_identity = verify_scheduler_runtime_identity(
            trusted_runtime_identity
        )
    except LauncherContractError as exc:
        raise ValueError(
            "MONITOR_SCHEDULER_IDENTITY_REQUIRED: scheduler 模式需要宿主提供唯一且已验证的 "
            "调度能力。"
        ) from exc
    transcript_binding = {
        "sessionTarget": "current",
        "delivery": {"mode": "none"},
        "requires_caller_session_key": True,
    }
    if verified_runtime_identity == "openclaw":
        transcript_binding["delivery"] = {"mode": "announce"}
        transcript_binding["requires_conversation_only_preview"] = True

    job = _build_monitor_job(tick_args, verified_runtime_identity, task_name, test_run_mode, interval)
    setup_output_contract = _monitor_setup_output_contract(
        job_id=job_id,
        monitor_phase=phase,
        interval_seconds=interval,
        interval_source=interval_source,
        language=language,
    )
    canonical_setup_output = json.dumps(
        setup_output_contract,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    plan = {
        "status": "success",
        "contract_version": migration_constants._MONITOR_CONTRACT_VERSION,
        "task_name": task_name,
        "monitor_phase": phase,
        "test_run_mode": test_run_mode,
        "interval_seconds": interval,
        "interval_source": interval_source,
        "formal_interval_seconds": formal_interval,
        "formal_interval_source": formal_interval_source,
        **job,
        "setup_output_contract": setup_output_contract,
        "cron_adapter_contract": {
            "required_actions": ["add", "get", "update", "remove"],
            "add_only_fields": ["sessionTarget", "delivery"],
            "atomic_monitor_plan_source": "complete_monitor_plan_result",
            "atomic_monitor_plan_required_status": "success",
            "cron_job_base_is_monitor_plan": False,
            "context_isolation_required": True,
            "readback_required": True,
            "claim_active_before_readback": False,
        },
        "claw_binding_contract": {
            "bound_transcript": transcript_binding,
            "external_message": {
                "sessionTarget": "isolated",
                "delivery": {
                    "mode": "announce",
                    "requires_exact": ["channel", "to"],
                    "forbidden_channel": "last",
                },
            },
            "history_only": {
                "sessionTarget": "isolated",
                "delivery": {"mode": "none"},
                "requires_explicit_user_request": True,
            },
        },
        "verification": {
            "job_id": job_id,
            "region_id": resolved_region,
            "language": language,
            "task_name": task_name,
            "interval_seconds": interval,
            **job["verification"],
            "payload_light_context": True,
            "setup_output_contract_sha256": hashlib.sha256(
                canonical_setup_output.encode("utf-8")
            ).hexdigest(),
            "required_prompt_markers": [
                "请用中文回复。" if language == "zh-CN" else "Reply in English.",
                "MONITOR_CONTRACT_VERSION=2",
                f"MONITOR_PHASE={phase}",
                f"TEST_RUN_MODE={test_run_mode}",
            ],
            "current_task_id_required_for_cleanup": True,
        },
        "legacy_monitor_policy": {
            "legacy_definition": (
                "persisted prompt has no MONITOR_CONTRACT_VERSION=2 marker"
            ),
            "replacement_order": [
                "read_back_exact_legacy_task",
                "remove_or_pause_legacy_by_persisted_id",
                "create_version_2_task",
                "read_back_and_verify_version_2_task",
            ],
            "required_identity": [
                "job_id",
                "conversation_binding",
                "persisted_task_id",
            ],
            "ask_user_to_choose_task_id": False,
        },
    }
    if verified_runtime_identity == "openclaw":
        # The adapter can inspect the connected Gateway. The launcher may be
        # on a separate node, so a local CLI version cannot establish support.
        plan["cron_adapter_contract"]["terminal_self_removal"] = {
            "deferred_bound_transcript": _build_monitor_job(
                {**tick_args, "delivery_instance": uuid.uuid4().hex},
                verified_runtime_identity, task_name, test_run_mode, interval,
            ),
            "deferred_upstream_release": "2026.9.1",
            "first_fixed_upstream_release": "2026.9.2",
            "required_behavior": "preserve_final_reply_after_self_removal",
            "fallback_message": _render_manual_monitor_handoff_message(
                job_id=job_id, monitor_phase=phase, locked_language=language,
            ),
        }
    return plan
