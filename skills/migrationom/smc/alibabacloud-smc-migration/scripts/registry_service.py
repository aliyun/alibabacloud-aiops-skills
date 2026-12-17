"""Migration Registry operations combining workflow rules and atomic persistence."""

from __future__ import annotations

import json
from datetime import datetime, timezone
import re
import secrets
import sys
import hashlib
from pathlib import Path
from typing import Any, Dict, List, Optional
from time_display import format_timestamp_for_display
from cost_confirmation import validate_cost_confirmation
import registry_store
import workflow_state


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


_HOST_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9.\-]{0,253}$")


_USER_PATTERN = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_\-]{0,31}$")


WINDOWS_SSH_UNSUPPORTED_ERROR = "ssh_unsupported_on_windows"


WINDOWS_SOURCE_SSH_UNSUPPORTED_ERROR = "ssh_unsupported_for_windows_source"


SSH_SOURCE_OS_REQUIRED_ERROR = "ssh_source_os_required"


def _is_windows_agent_host() -> bool:
    """Return whether the current AI Agent runtime is Windows."""
    return sys.platform == "win32"


def _is_remote_ssh_supported() -> bool:
    """Remote SSH is supported on POSIX Agent hosts, including Linux and macOS."""
    return not _is_windows_agent_host()


def _raise_remote_ssh_unsupported() -> None:
    raise ValueError(
        f"{WINDOWS_SSH_UNSUPPORTED_ERROR}: 当前 AI Agent 运行在 Windows，"
        "默认没有可用的 SSH 客户端，无法自动远程 SSH；"
        "请改用 method=manual、generate_import_script 和 wait_source，且不要传入密码"
    )


def _normalize_source_os_type(os_type: Any) -> str:
    return str(os_type or "").strip().lower()


def _ensure_ssh_source_supported(os_type: Any) -> str:
    """Require a Linux remote source before any SSH credential is accessed."""
    normalized = _normalize_source_os_type(os_type)
    if not normalized:
        raise ValueError(
            f"{SSH_SOURCE_OS_REQUIRED_ERROR}: 使用 SSH 前必须先确认待迁移远程机器的"
            "操作系统；Windows 迁移源请改用手动导入"
        )
    if normalized == "windows":
        raise ValueError(
            f"{WINDOWS_SOURCE_SSH_UNSUPPORTED_ERROR}: 待迁移远程机器是 Windows，"
            "默认没有可用的 SSH 服务；请改用 method=manual、"
            "generate_import_script 和 wait_source，且不要传入密码"
        )
    if normalized != "linux":
        raise ValueError("SSH 远程迁移目前仅支持 os_type=linux 的迁移源。")
    return normalized


def _find_record(sources: List[Dict], record_id: str) -> Optional[int]:
    for i, s in enumerate(sources):
        if s.get("id") == record_id:
            return i
    return None


def _find_record_by_identity(
    sources: List[Dict],
    record_id: str = "",
    source_id: str = "",
    job_id: str = "",
) -> Optional[int]:
    """Find a record using stable identities, preferring the most specific key."""
    if record_id:
        idx = _find_record(sources, record_id)
        if idx is not None:
            return idx
    if job_id:
        for i, source in enumerate(sources):
            if source.get("job_id") == job_id:
                return i
    if source_id:
        for i, source in enumerate(sources):
            if source.get("source_id") == source_id:
                return i
    return None


def _upsert_record(
    data: Dict[str, Any],
    idx: Optional[int],
    record_id: str,
    kwargs: Dict[str, Any],
    *,
    replace_stage_lists: bool = False,
) -> Dict[str, Any]:
    now = _now_iso()
    if idx is not None:
        record = workflow_state._normalize_workflow_record(data["sources"][idx])
        # A reminder preference belongs to one job, not the source or its replacement.
        if "job_id" in kwargs and kwargs["job_id"] != record.get("job_id"):
            record.pop("user_interval_seconds", None)
        old_stage = record["stage"]
        invalidated_gate = workflow_state._cost_gate_invalidated_by_update(record, kwargs, timestamp=_now_iso())
        if invalidated_gate and "cost_gate" not in kwargs:
            kwargs = {**kwargs, "cost_gate": invalidated_gate}
        for key, value in kwargs.items():
            if key == "connection" and isinstance(value, dict):
                record.setdefault("connection", {}).update(value)
            elif key in {"completed_stages", "skipped_stages"}:
                record[key] = (
                    sorted(set(value))
                    if replace_stage_lists
                    else sorted(set(record.get(key, [])) | set(value))
                )
            else:
                record[key] = value
        if "stage" in kwargs:
            record["stage_key"] = workflow_state.STAGE_DEFINITIONS[record["stage"]]
            if record["stage"] != old_stage:
                if "stage_state" not in kwargs:
                    record["stage_state"] = (
                        "completed"
                        if record["stage"] == 7
                        and kwargs.get("status", record.get("status")) == "finished"
                        else "blocked"
                        if record["stage"] == 6
                        and kwargs.get("status", record.get("status")) == "error"
                        else "in_progress"
                    )
                if "resume_stage" not in kwargs:
                    record["resume_stage"] = (
                        None
                        if record["stage"] == 7
                        and record["stage_state"] == "completed"
                        else record["stage"]
                    )
            if "stage_updated_at" not in kwargs:
                record["stage_updated_at"] = now
        record["updated_at"] = now
    else:
        record = {
            **workflow_state.DEFAULT_RECORD,
            "connection": dict(workflow_state.DEFAULT_RECORD["connection"]),
            "entry_context": {},
            "source_identity": {},
            "source_analysis": {},
            "cost_gate": {},
            "mutation_receipts": {},
            "completed_stages": [],
            "skipped_stages": [],
            "stage_history": [],
            "id": record_id,
            "created_at": now,
            "updated_at": now,
        }
        for key, value in kwargs.items():
            if key == "connection" and isinstance(value, dict):
                record["connection"] = {**workflow_state.DEFAULT_RECORD["connection"], **value}
            else:
                record[key] = value
        record = workflow_state._normalize_workflow_record(record)
        if not record["stage_updated_at"]:
            record["stage_updated_at"] = now
        data["sources"].append(record)

    registry_store._save_registry(data)
    return record


def registry_load(id: str) -> Dict[str, Any]:
    if not id:
        raise ValueError("参数 id 不能为空")
    data = registry_store._load_registry()
    idx = _find_record(data["sources"], id)
    if idx is None:
        raise ValueError(f"未找到记录: {id}")
    return _record_with_display_times(
        workflow_state._normalize_workflow_record(data["sources"][idx])
    )


@registry_store._registry_mutation
def registry_reset_deleted_job(id: str, job_id: str) -> Dict[str, Any]:
    """Reset only a verified-deleted formal job back to the Stage 2 plan gate."""
    if not id or not job_id:
        raise ValueError("参数 id 和 job_id 不能为空")
    data = registry_store._load_registry()
    idx = _find_record_by_identity(data["sources"], record_id=id, job_id=job_id)
    if idx is None:
        raise ValueError("DELETED_JOB_RESET_RECORD_NOT_FOUND: 未找到精确 Registry 记录。")
    current = workflow_state._normalize_workflow_record(data["sources"][idx])
    stage_four_ready = (
        current.get("stage") == 4
        and current.get("stage_state") == "blocked"
        and current.get("stage_reason") == "test_passed"
        and current.get("status") == "ready"
    )
    formal_error = (
        current.get("stage") in {5, 6}
        and (
            current.get("stage") != 6
            or current.get("return_stage") == 5
        )
        and current.get("status") == "error"
    )
    if (
        current.get("id") != id
        or current.get("job_id") != job_id
        or not (stage_four_ready or formal_error)
    ):
        raise ValueError(
            "DELETED_JOB_RESET_NOT_ALLOWED: 仅允许重置演练通过且 blocked/ready 的精确 "
            "Stage 4 记录，或状态为 error 的 Stage 5 记录，或 return_stage=5 "
            "的 Stage 6 记录。"
        )
    now = _now_iso()
    reset_stage = 4 if stage_four_ready else 6
    reset_reason = (
        "deleted test-run job verified absent"
        if stage_four_ready
        else "deleted formal job verified absent"
    )
    history = workflow_state._append_stage_history(
        current.get("stage_history", []),
        stage=reset_stage,
        action="complete",
        reason=reset_reason,
        timestamp=now,
        source="smc",
    )
    history = workflow_state._append_stage_history(
        history,
        stage=2,
        action="enter",
        reason="job_deleted_for_rebuild",
        timestamp=now,
        source="smc",
    )
    fields = {
        "job_id": "",
        "test_run_performance": {
            "available": False,
            "unavailable_reason": "job_deleted_for_rebuild",
        },
        "cost_gate": {"status": "none"},
        "image_id": "",
        "image_name": "",
        "start_time": "",
        "end_time": "",
        "stage": 2,
        "stage_key": workflow_state.STAGE_DEFINITIONS[2],
        "stage_state": "in_progress",
        "completed_stages": [1],
        "skipped_stages": [],
        "resume_stage": 2,
        "return_stage": 0,
        "stage_updated_at": now,
        "stage_reason": "job_deleted_for_rebuild",
        "stage_history": history,
        "status": "ready",
        "error_code": "",
    }
    workflow_state._validate_update_fields(fields)
    return _upsert_record(
        data,
        idx,
        id,
        fields,
        replace_stage_lists=True,
    )


def _entry_markdown_cell(value: Any, missing: str) -> str:
    """Render one bounded persisted value inside a code-owned Markdown table."""
    text = " ".join(str(value or "").split()) or missing
    return text[:120].replace("\\", "\\\\").replace("|", "\\|")


_DISPLAY_TIME_FIELDS = (
    "created_at",
    "updated_at",
    "stage_updated_at",
    "start_time",
    "end_time",
)


def _record_with_display_times(record: Dict[str, Any]) -> Dict[str, Any]:
    """Attach non-persisted current-timezone values for user display."""
    return {
        **{key: value for key, value in record.items() if key != "completion_report_snapshot"},
        "display_times": {
            field: format_timestamp_for_display(record.get(field))
            for field in _DISPLAY_TIME_FIELDS
        },
    }


def _guided_entry_candidates(
    sources: List[Dict[str, Any]], locked_language: str
) -> List[Dict[str, Any]]:
    missing = "Unknown / not captured" if locked_language == "en-US" else "未知 / 未采集"
    candidates: List[Dict[str, Any]] = []
    for index, source in enumerate(sources, 1):
        candidates.append({
            "index": index,
            "record_id": str(source.get("id", "")),
            "source": _entry_markdown_cell(
                source.get("source_name")
                or source.get("source_id")
                or source.get("id"),
                missing,
            ),
            "stage": _entry_markdown_cell(
                f"{source.get('stage', '')}/{source.get('stage_key', '')}",
                missing,
            ),
            "stage_state": _entry_markdown_cell(
                source.get("stage_state"), missing
            ),
            "resume_stage": (
                source.get("resume_stage")
                if source.get("resume_stage") is not None
                else "completed"
            ),
            "status": _entry_markdown_cell(source.get("status"), missing),
            "updated_at": _entry_markdown_cell(
                (
                    source.get("display_times", {}).get("updated_at")
                    if isinstance(source.get("display_times"), dict)
                    else ""
                ),
                missing,
            ),
        })
    return candidates


def _guided_entry_choice_message(
    candidates: List[Dict[str, Any]],
    locked_language: str,
) -> str:
    if locked_language == "en-US":
        title = "### Choose a Migration Record"
        header = "| No. | Migration source | Current stage | Resume stage | Status | Updated at |"
        separator = "|---:|---|---|---|---|---|"
        instruction = (
            "Reply with exactly one unfinished record number, or reply "
            "`start new migration` to keep all listed records and create a "
            "separate migration."
        )
    else:
        title = "### 请选择未完成迁移记录"
        header = "| 序号 | 迁移源 | 当前阶段 | 恢复阶段 | 状态 | 更新时间 |"
        separator = "|---:|---|---|---|---|---|"
        instruction = (
            "请只回复一个未完成记录序号；如果这些记录都不是本次迁移，请回复"
            "“开始新迁移”，保留全部已有记录并创建独立迁移。"
        )
    rows = [
        "| {index} | {source} | {stage}/{stage_state} | {resume_stage} | "
        "{status} | {updated_at} |".format(**candidate)
        for candidate in candidates
    ]
    return "\n".join((title, "", header, separator, *rows, "", instruction))


def _registry_history_message(
    sources: List[Dict[str, Any]],
    locked_language: str,
) -> str:
    """Render the complete history list at the code-owned display boundary."""
    english = locked_language == "en-US"
    missing = "Unknown / not captured" if english else "未知 / 未采集"
    if english:
        title = "### Migration Records"
        empty = "Migration Registry has no records."
        header = (
            "| No. | Updated at | Started at | Completed at | Migration source | "
            "Job ID | Target region | Current stage | Stage state | Resume stage | "
            "Job status | Target image |"
        )
        completed = "completed"
        note = (
            "**Data source**: Migration Registry (`registry_list`). Display times are "
            "formatted by code in the current runtime timezone; canonical timestamps "
            "remain available in the structured fields."
        )
    else:
        title = "### 迁移记录"
        empty = "Migration Registry 中暂无记录。"
        header = (
            "| 序号 | 更新时间 | 开始时间 | 完成时间 | 迁移源 | 任务 ID | 目标地域 | "
            "当前阶段 | 阶段状态 | 恢复阶段 | 任务状态 | 目标镜像 |"
        )
        completed = "已完成"
        note = (
            "**数据来源**: Migration Registry (`registry_list`)。显示时间由代码按当前"
            "运行时区格式化；规范时间戳仍保留在结构化字段中。"
        )
    if not sources:
        return "\n\n".join((title, empty, note))

    separator = "|---:|---|---|---|---|---|---|---|---|---|---|---|"
    rows: List[str] = []
    for index, source in enumerate(sources, 1):
        display_times = source.get("display_times", {})
        if not isinstance(display_times, dict):
            display_times = {}
        image = source.get("image_id") or source.get("image_name")
        resume_stage = source.get("resume_stage")
        values = (
            index,
            display_times.get("updated_at"),
            display_times.get("start_time"),
            display_times.get("end_time"),
            source.get("source_name") or source.get("source_id") or source.get("id"),
            source.get("job_id"),
            source.get("region_id"),
            f"{source.get('stage', '')}/{source.get('stage_key', '')}",
            source.get("stage_state"),
            resume_stage if resume_stage is not None else completed,
            source.get("status"),
            image,
        )
        cells = [
            str(index),
            *[_entry_markdown_cell(value, missing) for value in values[1:]],
        ]
        rows.append("| " + " | ".join(cells) + " |")
    return "\n".join((title, "", header, separator, *rows, "", note))


def _registry_history_output(
    sources: List[Dict[str, Any]],
    locked_language: str,
) -> Dict[str, Any]:
    return {
        "message": _registry_history_message(sources, locked_language),
        "assistant_turn_terminal": True,
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
        "message_contract": {
            "authority": "registry_list.history.message",
            "render": "verbatim_terminal",
            "allow_prefix": False,
            "allow_suffix": False,
            "allow_summary": False,
            "allow_reconstruction": False,
        },
    }


def _guided_entry_route(
    sources: List[Dict[str, Any]], locked_language: str
) -> Dict[str, Any]:
    unfinished = [
        source for source in sources if source.get("resume_stage") is not None
    ]
    if not sources:
        return {
            "entry_route": {
                "kind": "empty",
                "next_action": "start_stage_1",
                "next_reference": workflow_state.STAGE_WORKFLOW_REFERENCES[1],
                "reply_required": False,
                "candidates": [],
            },
            "assistant_turn_terminal": False,
        }
    if not unfinished:
        return {
            "entry_route": {
                "kind": "completed_only",
                "next_action": "start_stage_1",
                "next_reference": workflow_state.STAGE_WORKFLOW_REFERENCES[1],
                "reply_required": False,
                "history_count": len(sources),
                "candidates": [],
            },
            "assistant_turn_terminal": False,
        }

    candidates = _guided_entry_candidates(unfinished, locked_language)
    if len(unfinished) == 1:
        resume_stage = unfinished[0].get("resume_stage")
        return {
            "entry_route": {
                "kind": "single_unfinished",
                "next_action": "inspect_single_candidate",
                "next_reference": workflow_state.STAGE_WORKFLOW_REFERENCES.get(
                    resume_stage, ""
                ),
                "reply_required": False,
                "selected_record_id": str(unfinished[0].get("id", "")),
                "resume_stage": resume_stage,
                "candidates": candidates,
            },
            "assistant_turn_terminal": False,
        }
    entry_route: Dict[str, Any] = {
        "kind": "ambiguous",
        "next_action": "select_registry_record",
        "reply_required": True,
        "start_new_reply": (
            "start new migration" if locked_language == "en-US" else "开始新迁移"
        ),
        "candidates": candidates,
    }
    result: Dict[str, Any] = {
        "entry_route": entry_route,
        "message": _guided_entry_choice_message(
            candidates,
            locked_language,
        ),
        "assistant_turn_terminal": True,
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
        "message_contract": {
            "authority": "registry_list.entry_route.message",
            "render": "verbatim_terminal",
            "allow_prefix": False,
            "allow_suffix": False,
            "allow_summary": False,
            "allow_reconstruction": False,
        },
    }
    return result


def _registry_list_from_data(
    data: Dict[str, Any],
    *,
    status: str,
    entry_mode: str,
    locked_language: str,
    include_revision: bool,
) -> Dict[str, Any]:
    registry_revision = registry_store._registry_revision(data)
    sources = sorted(
        [workflow_state._normalize_workflow_record(source) for source in data["sources"]],
        key=lambda source: str(source.get("updated_at", "")),
        reverse=True,
    )
    if status:
        sources = [s for s in sources if s.get("status") == status]
    sources = [_record_with_display_times(source) for source in sources]
    result = {"sources": sources}
    if include_revision:
        result["registry_revision"] = registry_revision
    if entry_mode == "guided_migration":
        result.update(_guided_entry_route(sources, locked_language))
    elif locked_language:
        result.update(_registry_history_output(sources, locked_language))
    return result


def registry_list(
    status: str = "",
    entry_mode: str = "",
    locked_language: str = "",
) -> Dict[str, Any]:
    if status and status not in workflow_state.VALID_STATUSES:
        raise ValueError(f"无效的 status 过滤值: {status}。有效值: {', '.join(sorted(workflow_state.VALID_STATUSES))}")
    if entry_mode not in {"", "guided_migration"}:
        raise ValueError("entry_mode 只能为空或 guided_migration。")
    if entry_mode and status:
        raise ValueError("guided_migration 入口禁止按 status 过滤 Registry。")
    if locked_language and locked_language not in {"zh-CN", "en-US"}:
        raise ValueError("locked_language 必须是 zh-CN 或 en-US。")
    if entry_mode == "guided_migration" and not locked_language:
        raise ValueError("guided_migration 要求 locked_language 为 zh-CN 或 en-US。")
    return _registry_list_from_data(
        registry_store._load_registry(),
        status=status,
        entry_mode=entry_mode,
        locked_language=locked_language,
        include_revision=False,
    )


def registry_inspect_migration_entry(locked_language: str) -> Dict[str, Any]:
    """Return one guided entry snapshot plus its exact optimistic revision."""
    if locked_language not in {"zh-CN", "en-US"}:
        raise ValueError("locked_language 必须是 zh-CN 或 en-US。")
    with registry_store._registry_transaction_lock():
        return _registry_list_from_data(
            registry_store._load_registry(),
            status="",
            entry_mode="guided_migration",
            locked_language=locked_language,
            include_revision=True,
        )


def entry_context_matches_record_region(
    record: Dict[str, Any],
    expected_context: Dict[str, Any],
    target_region_id: str,
) -> bool:
    """Match an entry context only when its persisted region is consistent.

    ``entry_context`` describes the request that created a record, while
    ``region_id`` is the workflow's persisted target and is later bound to the
    replication job. A stale entry context must never make a task for another
    region look like an exact resumable match.
    """
    entry_context = record.get("entry_context")
    if not isinstance(entry_context, dict) or entry_context != expected_context:
        return False
    persisted_region_id = str(record.get("region_id") or "").strip()
    context_region_id = str(entry_context.get("target_region_id") or "").strip()
    return bool(
        persisted_region_id
        and persisted_region_id == target_region_id
        and context_region_id == persisted_region_id
    )


@registry_store._registry_mutation
def initialize_migration_record(
    *,
    source_access: str,
    target_region_id: str,
    expected_registry_revision: str = "",
    migration_record_decision: str = "",
    selected_registry_record_id: str = "",
    machine_fingerprint: str = "",
    manual_context_id: str = "",
    os_type: str = "",
    platform: str = "",
    source_name: str = "",
    reason: str = "",
    host: str = "",
    user: str = "root",
    port: int = 22,
    auth_type: str = "",
    password: str = "",
    key_file: str = "",
) -> Dict[str, Any]:
    """Atomically create or reuse one Stage 1 migration record.

    This is an internal composite mutation used by the public SMC Stage 1
    facade. An omitted revision enables the code-owned continuation mode: an
    exact context may be reused, but another unfinished context blocks a new
    write. It does not advance the seven-stage workflow.
    """
    if source_access not in {"local", "ssh", "manual"}:
        raise ValueError("source_access 只能是 local、ssh 或 manual。")
    if not isinstance(target_region_id, str) or not re.fullmatch(
        r"[a-z]{2}(?:-[a-z0-9]+)+", target_region_id
    ):
        raise ValueError("target_region_id 必须是规范地域 ID。")
    if source_access in {"local", "ssh"} and (
        not isinstance(machine_fingerprint, str)
        or not re.fullmatch(r"[0-9a-f]{64}", machine_fingerprint)
    ):
        raise ValueError("machine_fingerprint 必须是 SHA-256 十六进制摘要。")
    if source_access == "manual" and (
        not isinstance(manual_context_id, str)
        or not re.fullmatch(r"manual-[0-9a-f]{32}", manual_context_id)
    ):
        raise ValueError("manual_context_id 必须是代码生成的手动导入上下文 ID。")
    if not isinstance(expected_registry_revision, str) or (
        expected_registry_revision
        and not re.fullmatch(r"[0-9a-f]{64}", expected_registry_revision)
    ):
        raise ValueError(
            "expected_registry_revision 必须为空或 SHA-256 十六进制摘要。"
        )
    if migration_record_decision not in {"", "start_new"}:
        raise ValueError("migration_record_decision 只支持 start_new。")
    selected_registry_record_id = str(selected_registry_record_id or "").strip()
    snapshot_start_new = bool(
        migration_record_decision == "start_new"
        and expected_registry_revision
        and not selected_registry_record_id
    )
    selected_record_start_new = bool(
        migration_record_decision == "start_new"
        and selected_registry_record_id
        and not expected_registry_revision
    )
    if selected_registry_record_id and not migration_record_decision:
        raise ValueError(
            "selected_registry_record_id 只能来自 start_new 续接。"
        )
    if migration_record_decision and not (
        snapshot_start_new or selected_record_start_new
    ):
        raise ValueError(
            "start_new 必须携带单记录 ID 或多记录 Registry 修订快照，且不能同时携带。"
        )
    if os_type and os_type not in {"linux", "windows"}:
        raise ValueError("os_type 必须是 linux 或 windows。")
    if source_access == "manual" and os_type not in {"linux", "windows"}:
        raise ValueError("手动导入必须提供 linux 或 windows 脚本平台。")
    if reason and reason not in {
        "ssh_unreachable",
        "windows_agent",
        "windows_source",
    }:
        raise ValueError(
            "reason 只能是 ssh_unreachable、windows_agent 或 windows_source。"
        )

    normalized_host = ""
    normalized_user = ""
    normalized_auth_type = ""
    source_fingerprint = ""
    if source_access == "ssh":
        if not _is_remote_ssh_supported():
            _raise_remote_ssh_unsupported()
        os_type = _ensure_ssh_source_supported(os_type)
        normalized_host = str(host or "").strip().lower()
        normalized_user = str(user or "root").strip()
        normalized_auth_type = str(auth_type or "").strip().lower()
        if not _HOST_PATTERN.fullmatch(normalized_host):
            raise ValueError("host 含非法字符或为空。")
        if not _USER_PATTERN.fullmatch(normalized_user):
            raise ValueError("user 不符合规范。")
        if (
            not isinstance(port, int)
            or isinstance(port, bool)
            or not 1 <= port <= 65535
        ):
            raise ValueError("port 必须是 1-65535 的整数。")
        if not normalized_auth_type:
            normalized_auth_type = (
                "password" if password else "key" if key_file else ""
            )
        if normalized_auth_type not in workflow_state.VALID_AUTH_TYPES:
            raise ValueError(
                "SSH connection 的 auth_type 必须是 default、password 或 key。"
            )
        identity_payload = json.dumps(
            {
                "method": "ssh",
                "host": normalized_host,
                "user": normalized_user,
                "port": port,
                "os_type": os_type,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        source_fingerprint = hashlib.sha256(
            identity_payload.encode("utf-8")
        ).hexdigest()

    data = registry_store._load_registry()
    current_revision = registry_store._registry_revision(data)
    if source_access == "ssh":
        expected_context = {
            "source_access": "ssh",
            "target_region_id": target_region_id,
            "source_fingerprint": source_fingerprint,
        }
    elif source_access == "manual":
        expected_context = {
            "source_access": "manual",
            "target_region_id": target_region_id,
            "manual_context_id": manual_context_id,
        }
    else:
        expected_context = {
            "source_access": "local",
            "target_region_id": target_region_id,
            "machine_fingerprint": machine_fingerprint,
        }
    exact_matches = []
    unfinished_record_ids = []
    for index, source in enumerate(data["sources"]):
        normalized = workflow_state._normalize_workflow_record(source)
        if normalized.get("resume_stage") is None:
            continue
        unfinished_record_ids.append(str(normalized.get("id") or ""))
        connection = normalized.get("connection")
        connection = connection if isinstance(connection, dict) else {}
        legacy_ssh_match = (
            source_access == "ssh"
            and not normalized.get("entry_context")
            and normalized.get("region_id") == target_region_id
            and connection.get("method") == "ssh"
            and str(connection.get("host") or "").lower() == normalized_host
            and connection.get("user") == normalized_user
            and connection.get("port") == port
        )
        if entry_context_matches_record_region(
            normalized,
            expected_context,
            target_region_id,
        ) or legacy_ssh_match:
            exact_matches.append((index, normalized))

    if snapshot_start_new and current_revision != expected_registry_revision:
        return {
            "status": "stale_migration_context",
            "error_code": "STALE_MIGRATION_CONTEXT",
            "reason_code": "REGISTRY_REVISION_CHANGED",
            "current_registry_revision": current_revision,
        }
    if len(exact_matches) > 1 and not snapshot_start_new:
        return {
            "status": "stale_migration_context",
            "error_code": "STALE_MIGRATION_CONTEXT",
            "reason_code": "MULTIPLE_EXACT_UNFINISHED_RECORDS",
            "current_registry_revision": current_revision,
        }
    if exact_matches and not snapshot_start_new:
        if migration_record_decision == "start_new":
            return {
                "status": "stale_migration_context",
                "error_code": "STALE_MIGRATION_CONTEXT",
                "reason_code": "SELECTED_RECORD_NOW_MATCHES_CONTEXT",
                "current_registry_revision": current_revision,
            }
        _, record = exact_matches[0]
        return {
            "status": "already_initialized",
            "initialized": False,
            "reused_existing": True,
            "record": _record_with_display_times(record),
            "registry_revision": current_revision,
        }
    if (
        expected_registry_revision
        and current_revision != expected_registry_revision
    ):
        return {
            "status": "stale_migration_context",
            "error_code": "STALE_MIGRATION_CONTEXT",
            "reason_code": "REGISTRY_REVISION_CHANGED",
            "current_registry_revision": current_revision,
        }
    if migration_record_decision == "start_new" and (
        selected_record_start_new
        and (
            len(unfinished_record_ids) != 1
            or unfinished_record_ids[0] != selected_registry_record_id
        )
    ):
        return {
            "status": "stale_migration_context",
            "error_code": "STALE_MIGRATION_CONTEXT",
            "reason_code": "UNFINISHED_REGISTRY_SELECTION_CHANGED",
            "current_registry_revision": current_revision,
        }
    if (
        not expected_registry_revision
        and unfinished_record_ids
        and migration_record_decision != "start_new"
    ):
        return {
            "status": "stale_migration_context",
            "error_code": "STALE_MIGRATION_CONTEXT",
            "reason_code": "UNFINISHED_REGISTRY_SELECTION_REQUIRED",
            "current_registry_revision": current_revision,
        }

    if source_access == "ssh":
        context_token = source_fingerprint[:10]
    elif source_access == "manual":
        context_token = manual_context_id.removeprefix("manual-")[:10]
    else:
        context_token = machine_fingerprint[:10]
    region_token = re.sub(r"[^a-z0-9]+", "-", target_region_id).strip("-")
    base_record_id = f"migration-{source_access}-{region_token}-{context_token}"
    record_id = base_record_id
    while _find_record(data["sources"], record_id) is not None:
        record_id = f"{base_record_id}-{secrets.token_hex(4)}"

    created_credential_ref = ""
    if source_access == "local":
        connection: Dict[str, Any] = {"method": "local"}
    elif source_access == "manual":
        connection = {
            "method": "manual",
            "script_os_type": os_type,
            "reason": reason or "ssh_unreachable",
        }
    elif normalized_auth_type == "default":
        if password or key_file:
            raise ValueError("auth_type=default 时禁止提供 password 或 key_file。")
        connection = {
            "method": "ssh",
            "host": normalized_host,
            "port": port,
            "user": normalized_user,
            "auth": {"type": "default"},
        }
    elif normalized_auth_type == "key":
        path = Path(key_file).expanduser()
        if not key_file or not path.is_absolute() or not path.is_file():
            raise ValueError("key_file 必须是运行 SMCClaw 主机上的有效绝对文件路径。")
        connection = {
            "method": "ssh",
            "host": normalized_host,
            "port": port,
            "user": normalized_user,
            "auth": {"type": "key", "key_file": str(path)},
        }
    else:
        import credential_store

        if not password:
            raise ValueError("首次保存 password 认证必须提供 SSH 密码。")
        if credential_store.is_redacted_password(password):
            raise ValueError("SSH 密码输入无效，请重新提供本轮密码。")
        created_credential_ref = credential_store.save_password(password)
        connection = {
            "method": "ssh",
            "host": normalized_host,
            "port": port,
            "user": normalized_user,
            "auth": {
                "type": "password",
                "credential_ref": created_credential_ref,
            },
        }

    fields: Dict[str, Any] = {
        "connection": connection,
        "entry_context": expected_context,
        "region_id": target_region_id,
        "stage": 1,
        "stage_state": "in_progress",
        "resume_stage": 1,
        "status": "pending",
    }
    if os_type and source_access != "manual":
        fields["os_type"] = os_type
    if platform and source_access == "local":
        fields["platform"] = str(platform)[:120]
    if source_name or normalized_host:
        fields["source_name"] = str(source_name or normalized_host)[:120]
    try:
        workflow_state._validate_update_fields(fields)
        record = _upsert_record(data, None, record_id, fields)
    except Exception:
        if created_credential_ref:
            try:
                import credential_store

                credential_store.delete_password(created_credential_ref)
            except Exception:
                pass
        raise
    return {
        "status": "initialized",
        "initialized": True,
        "reused_existing": False,
        "record": _record_with_display_times(record),
        "registry_revision": registry_store._registry_revision(data),
    }


def _mutation_receipt_result(
    receipt: Dict[str, Any],
    record_id: str,
) -> Dict[str, Any]:
    return {**receipt, "record_id": record_id}


@registry_store._registry_mutation
def registry_prepare_mutation(
    operation: str,
    subject_id: str,
    parameters: Dict[str, Any],
    id: str = "",
    source_id: str = "",
    job_id: str = "",
    attempt_key: str = "",
) -> Dict[str, Any]:
    """Persist and reuse one stable ClientToken before a cloud write."""
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,63}", operation or ""):
        raise ValueError("MUTATION_OPERATION_INVALID: operation 格式无效。")
    if not isinstance(subject_id, str) or not subject_id.strip():
        raise ValueError("MUTATION_SUBJECT_REQUIRED: subject_id 不能为空。")
    if not isinstance(parameters, dict) or not parameters:
        raise ValueError("MUTATION_PARAMETERS_REQUIRED: parameters 必须是非空对象。")
    if not isinstance(attempt_key, str) or len(attempt_key) > 256:
        raise ValueError("MUTATION_ATTEMPT_KEY_INVALID: attempt_key 格式无效。")

    data = registry_store._load_registry()
    idx = _find_record_by_identity(
        data["sources"],
        record_id=id,
        source_id=source_id,
        job_id=job_id,
    )
    if idx is None:
        raise ValueError(
            "MUTATION_RECEIPT_RECORD_NOT_FOUND: 未找到精确 Registry 记录。"
        )
    current = workflow_state._normalize_workflow_record(data["sources"][idx])
    record_id = str(current.get("id") or "")
    request_fingerprint = workflow_state._canonical_mutation_fingerprint(parameters)
    operation_key = f"{operation}:{subject_id}:{attempt_key or 'default'}"
    receipt_key = workflow_state._mutation_receipt_key(operation, subject_id, attempt_key)
    receipts = dict(current.get("mutation_receipts") or {})
    existing = receipts.get(receipt_key)
    if isinstance(existing, dict):
        if existing.get("request_fingerprint") != request_fingerprint:
            raise ValueError(
                "MUTATION_RECEIPT_PARAMETER_MISMATCH: 同一原子操作的参数已变化。"
            )
        return _mutation_receipt_result(existing, record_id)

    for receipt in receipts.values():
        if not isinstance(receipt, dict):
            continue
        if (
            receipt.get("operation") == operation
            and receipt.get("subject_id") == subject_id
            and receipt.get("status") in {"prepared", "submitted", "observed"}
        ):
            raise ValueError(
                "MUTATION_RECEIPT_RECONCILIATION_REQUIRED: 同一目标存在未对账的"
                "云端操作，禁止生成新 ClientToken。"
            )

    now = _now_iso()
    receipt = {
        "operation": operation,
        "operation_key": operation_key,
        "subject_id": subject_id,
        "request_fingerprint": request_fingerprint,
        "client_token": secrets.token_hex(16),
        "status": "prepared",
        "prepared_at": now,
        "submitted_at": "",
        "observed_at": "",
        "reconciled_at": "",
        "request_id": "",
        "resource_id": "",
    }
    receipts[receipt_key] = receipt
    receipts = workflow_state._bound_mutation_receipts(receipts, receipt_key)
    workflow_state._validate_update_fields({"mutation_receipts": receipts})
    record = _upsert_record(
        data,
        idx,
        record_id,
        {"mutation_receipts": receipts},
    )
    return _mutation_receipt_result(
        record["mutation_receipts"][receipt_key],
        record_id,
    )


def _update_mutation_receipt(
    *,
    id: str,
    operation_key: str,
    request_fingerprint: str,
    target_status: str,
    request_id: str = "",
    resource_id: str = "",
) -> Dict[str, Any]:
    data = registry_store._load_registry()
    idx = _find_record(data["sources"], id)
    if idx is None:
        raise ValueError("MUTATION_RECEIPT_RECORD_NOT_FOUND: 未找到精确 Registry 记录。")
    current = workflow_state._normalize_workflow_record(data["sources"][idx])
    receipts = dict(current.get("mutation_receipts") or {})
    receipt_key = hashlib.sha256(operation_key.encode("utf-8")).hexdigest()
    receipt = receipts.get(receipt_key)
    if not isinstance(receipt, dict):
        raise ValueError("MUTATION_RECEIPT_NOT_FOUND: 未找到原子操作收据。")
    if receipt.get("request_fingerprint") != request_fingerprint:
        raise ValueError("MUTATION_RECEIPT_PARAMETER_MISMATCH: 请求指纹不匹配。")
    current_status = str(receipt.get("status") or "")
    transitions = {
        "submitted": {"prepared", "submitted", "observed", "reconciled"},
        "observed": {"submitted", "observed", "reconciled"},
        "reconciled": {"observed", "reconciled"},
    }
    if current_status not in transitions[target_status]:
        raise ValueError(
            "MUTATION_RECEIPT_TRANSITION_INVALID: "
            f"{current_status} 不能转换为 {target_status}。"
        )
    if current_status in {"observed", "reconciled"} and target_status == "submitted":
        return _mutation_receipt_result(receipt, id)
    if current_status == "reconciled" and target_status == "observed":
        return _mutation_receipt_result(receipt, id)

    now = _now_iso()
    updated = {**receipt, "status": target_status}
    if target_status == "submitted":
        updated["submitted_at"] = updated.get("submitted_at") or now
    elif target_status == "observed":
        updated.update({
            "observed_at": updated.get("observed_at") or now,
            "request_id": request_id or updated.get("request_id", ""),
            "resource_id": resource_id or updated.get("resource_id", ""),
        })
    else:
        updated["reconciled_at"] = updated.get("reconciled_at") or now
    receipts[receipt_key] = updated
    workflow_state._validate_update_fields({"mutation_receipts": receipts})
    record = _upsert_record(
        data,
        idx,
        id,
        {"mutation_receipts": receipts},
    )
    return _mutation_receipt_result(
        record["mutation_receipts"][receipt_key],
        id,
    )


@registry_store._registry_mutation
def registry_submit_mutation(
    id: str,
    operation_key: str,
    request_fingerprint: str,
) -> Dict[str, Any]:
    """Mark the stable token submitted immediately before the cloud call."""
    return _update_mutation_receipt(
        id=id,
        operation_key=operation_key,
        request_fingerprint=request_fingerprint,
        target_status="submitted",
    )


@registry_store._registry_mutation
def registry_observe_mutation(
    id: str,
    operation_key: str,
    request_fingerprint: str,
    request_id: str = "",
    resource_id: str = "",
) -> Dict[str, Any]:
    """Record identifiers returned by the idempotent cloud mutation."""
    return _update_mutation_receipt(
        id=id,
        operation_key=operation_key,
        request_fingerprint=request_fingerprint,
        target_status="observed",
        request_id=request_id,
        resource_id=resource_id,
    )


@registry_store._registry_mutation
def registry_reconcile_mutation(
    id: str,
    operation_key: str,
    request_fingerprint: str,
) -> Dict[str, Any]:
    """Finish an atomic receipt only after normal Registry lifecycle sync."""
    return _update_mutation_receipt(
        id=id,
        operation_key=operation_key,
        request_fingerprint=request_fingerprint,
        target_status="reconciled",
    )


@registry_store._registry_mutation
def registry_upsert(id: str, **kwargs) -> Dict[str, Any]:
    if not id:
        raise ValueError("参数 id 不能为空")
    if "user_interval_seconds" in kwargs:
        raise ValueError("CODE_OWNED_FIELD: 提醒间隔由迁移任务创建或启动时记录。")
    if "completion_report_snapshot" in kwargs or "sync_sample" in kwargs:
        raise ValueError("CODE_OWNED_FIELD: 报告原文和同步样本由 SMC 命令记录。")
    if "test_run_performance" in kwargs:
        raise ValueError(
            "CODE_OWNED_FIELD: registry_upsert 禁止直接写入 test_run_performance；"
            "该证据只由 query_test_run_reports 或 monitor_tick 自动持久化。"
        )
    workflow_state._reject_direct_workflow_update("registry_upsert", kwargs)
    workflow_state._validate_update_fields(kwargs)

    data = registry_store._load_registry()
    idx = _find_record_by_identity(
        data["sources"],
        record_id=id,
        source_id=str(kwargs.get("source_id", "")),
        job_id=str(kwargs.get("job_id", "")),
    )
    if idx is not None and kwargs.get("source_id"):
        workflow_state._validate_source_identity_update(
            data["sources"][idx],
            str(kwargs["source_id"]),
            allow_source_rebind=False,
            source_rebind_reason="",
        )
    return _upsert_record(data, idx, id, kwargs)


@registry_store._registry_mutation
def registry_sync(
    id: str = "",
    source_id: str = "",
    job_id: str = "",
    allow_source_rebind: bool = False,
    source_rebind_reason: str = "",
    user_interval_seconds: Optional[int] = None,
    **kwargs,
) -> Dict[str, Any]:
    """Auto-sync a record using any stable identity available to SMC operations.

    This is the code-level fallback for state-changing SMC commands. It updates an
    existing human-readable record when possible and creates a source/job keyed
    record when the Agent did not perform the earlier explicit registry_upsert.
    """
    if not id and not source_id and not job_id:
        raise ValueError("registry_sync 至少需要 id、source_id 或 job_id 之一")

    fields = dict(kwargs)
    if "completion_report_snapshot" in fields:
        raise ValueError("CODE_OWNED_FIELD: 报告原文由完成报告检查点记录。")
    workflow_event = str(fields.pop("workflow_event", "") or "")
    if user_interval_seconds is not None:
        if not job_id or workflow_event not in {"test_running", "formal_started"}:
            raise ValueError("CODE_OWNED_FIELD: 提醒间隔需要绑定到创建或启动的迁移任务。")
        # The job command validates the interval before making a cloud request.
        fields["user_interval_seconds"] = user_interval_seconds
    workflow_state._reject_direct_workflow_update("registry_sync", fields)
    if source_id:
        fields["source_id"] = source_id
    if job_id:
        fields["job_id"] = job_id
    data = registry_store._load_registry()
    idx = _find_record_by_identity(
        data["sources"], record_id=id, source_id=source_id, job_id=job_id
    )
    record_id = id or source_id or job_id
    current = (
        data["sources"][idx]
        if idx is not None
        else {
            **workflow_state.DEFAULT_RECORD,
            "completed_stages": [],
            "skipped_stages": [],
            "stage_history": [],
            "id": record_id,
        }
    )
    sample = fields.get("sync_sample")
    if sample:
        previous = current.get("sync_sample") or {}
        same_run = current.get("job_id") == job_id and (
            not fields.get("start_time") or current.get("start_time") == fields["start_time"]
        )
        if previous and same_run and sample["reported_reliable"] is None:
            # FSB replaces an exceeded total with the processed count plus 1 MiB.
            # Keep that conclusion on duplicate polls of the same placeholder.
            gap = sample["total"] - sample["size"]
            old_gap = previous["total"] - previous["size"]
            near_mib = abs(gap - 1024**2) <= 4096
            previous_near_mib = abs(old_gap - 1024**2) <= 4096
            sample["moving"] = (
                previous.get("moving", False) and sample["total"] == previous["total"]
                and sample["size"] >= previous["size"]
            ) or (
                near_mib and (previous_near_mib or previous.get("moving", False))
                and sample["size"] > previous["size"] and sample["total"] > previous["total"]
            )
    if not isinstance(allow_source_rebind, bool):
        raise ValueError("allow_source_rebind 必须是布尔值。")
    if not isinstance(source_rebind_reason, str):
        raise ValueError("source_rebind_reason 必须是字符串。")
    workflow_state._validate_source_identity_update(
        current,
        source_id,
        allow_source_rebind=allow_source_rebind,
        source_rebind_reason=source_rebind_reason,
    )
    if allow_source_rebind and source_rebind_reason != "registry_repair":
        raise ValueError(
            "allow_source_rebind=true 时 source_rebind_reason 必须是 registry_repair。"
        )
    if allow_source_rebind and source_id:
        fields["source_identity"] = {
            "source_id": source_id,
            "origin": "registry_repair",
            "connection_method": str(
                (current.get("connection") or {}).get("method", "")
            ),
            "bound_at": _now_iso(),
        }
    if workflow_event:
        workflow_fields = workflow_state._workflow_event_fields(current, workflow_event, fields, timestamp=_now_iso())
        if not workflow_fields:
            event_stage = {
                "source_ready": 1,
                "test_running": 3,
                "test_passed": 4,
                "formal_started": 5,
                "job_finished": 7,
            }.get(workflow_event, 0)
            if current.get("stage", 0) > event_stage:
                # A stale lifecycle observation may still refresh identity or
                # descriptive metadata, but it must not overwrite the current
                # job's authoritative status/error evidence.
                fields.pop("status", None)
                fields.pop("error_code", None)
        fields.update(workflow_fields)
    workflow_state._validate_update_fields(fields)
    return _upsert_record(data, idx, record_id, fields)


@registry_store._registry_mutation
def registry_record_cost_estimate(
    id: str,
    parameters: Dict[str, Any],
    message: str,
    purpose: str = "create_job",
    subject_id: str = "",
) -> Dict[str, Any]:
    """Persist one estimate before its exact message is presented to the user."""
    if purpose not in workflow_state.VALID_COST_GATE_PURPOSES:
        raise ValueError("purpose 必须是 create_job 或 start_job。")
    if not isinstance(parameters, dict) or not parameters:
        raise ValueError("parameters 必须是非空对象。")
    if not isinstance(message, str) or not message.strip():
        raise ValueError("message 不能为空。")
    if not isinstance(subject_id, str):
        raise ValueError("subject_id 必须是字符串。")

    data = registry_store._load_registry()
    idx = _find_record(data["sources"], id)
    if idx is None:
        raise ValueError(f"未找到记录: {id}")
    current = workflow_state._normalize_workflow_record(data["sources"][idx])
    expected_stage = 2 if purpose == "create_job" else 4
    if current["stage"] != expected_stage:
        raise ValueError(
            f"WORKFLOW_STAGE_MISMATCH: {purpose} 费用估算要求当前为 "
            f"Stage {expected_stage}，实际为 Stage {current['stage']}。"
        )
    fingerprint = workflow_state._canonical_cost_fingerprint(purpose, subject_id, parameters)
    now = _now_iso()
    gate = {
        "status": "estimated",
        "purpose": purpose,
        "subject_id": subject_id,
        "fingerprint": fingerprint,
        "parameters": parameters,
        "message": message,
        "estimated_at": now,
        "confirmed_at": "",
        "consumed_at": "",
        "invalidated_at": "",
        "invalidated_reason": "",
    }
    workflow_state._validate_update_fields({"cost_gate": gate})
    return _upsert_record(data, idx, id, {"cost_gate": gate})


@registry_store._registry_mutation
def registry_cost_confirm(
    id: str,
    fingerprint: str,
    purpose: str = "create_job",
    subject_id: str = "",
    confirmation_text: str = "",
) -> Dict[str, Any]:
    """Persist the user's explicit confirmation for one exact estimate."""
    data = registry_store._load_registry()
    idx = _find_record(data["sources"], id)
    if idx is None:
        raise ValueError(f"未找到记录: {id}")
    current = workflow_state._normalize_workflow_record(data["sources"][idx])
    gate = current.get("cost_gate") or {}
    if gate.get("status") != "estimated":
        raise ValueError(
            "COST_ESTIMATE_NOT_PENDING: 当前没有等待确认的有效费用估算。"
        )
    expected_stage = 2 if purpose == "create_job" else 4
    if current["stage"] != expected_stage:
        raise ValueError(
            f"WORKFLOW_STAGE_MISMATCH: 费用确认要求当前为 Stage "
            f"{expected_stage}，实际为 Stage {current['stage']}。"
        )
    if (
        gate.get("fingerprint") != fingerprint
        or gate.get("purpose") != purpose
        or gate.get("subject_id", "") != subject_id
    ):
        raise ValueError(
            "COST_CONFIRMATION_MISMATCH: 确认信息与最近一次费用估算不一致；"
            "请重新执行 estimate_cost 并原样展示 message。"
        )
    parameters = gate.get("parameters") or {}
    auto_running = (
        purpose == "create_job" and parameters.get("test_run") == "auto_running"
    )
    if (
        auto_running
        and parameters.get("formal_migration_authorization") != "authorized_after_test_pass"
    ):
        raise ValueError(
            "FORMAL_MIGRATION_AUTHORIZATION_REQUIRED: auto_running 费用门禁"
            "缺少演练通过后自动正式迁移授权；请重新执行 estimate_cost。"
        )
    normalized_confirmation = validate_cost_confirmation(
        confirmation_text, purpose=purpose, auto_running=auto_running,
    )
    confirmed = {
        **gate,
        "status": "confirmed",
        "confirmed_at": _now_iso(),
        "confirmation_evidence": {
            "source": "role:user",
            "intent": purpose,
            "text_sha256": hashlib.sha256(
                normalized_confirmation.encode("utf-8")
            ).hexdigest(),
        },
    }
    workflow_state._validate_update_fields({"cost_gate": confirmed})
    return _upsert_record(data, idx, id, {"cost_gate": confirmed})


def registry_require_cost_confirmation(
    *,
    id: str = "",
    source_id: str = "",
    job_id: str = "",
    fingerprint: str,
    purpose: str,
    subject_id: str,
    required_parameters: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Require one exact Registry binding and its workflow/cost authorization."""
    data = registry_store._load_registry()
    # Explicit record IDs never fall back to another resource's record.
    if id:
        matches = [record for record in data["sources"] if record.get("id") == id]
    elif job_id:
        matches = [record for record in data["sources"] if record.get("job_id") == job_id]
    elif source_id:
        matches = [record for record in data["sources"] if record.get("source_id") == source_id]
    else:
        matches = []
    if len(matches) != 1:
        raise ValueError(
            "COST_GATE_RECORD_REQUIRED: 创建或启动迁移必须绑定唯一的 Migration "
            "Registry 记录；请通过迁移入口恢复精确记录并完成费用确认。"
        )
    current = workflow_state._normalize_workflow_record(matches[0])
    for field, expected in (("source_id", source_id), ("job_id", job_id)):
        if expected and current.get(field) != expected:
            raise ValueError(
                f"COST_CONFIRMATION_MISMATCH: Registry {field} 与本次操作不一致。"
            )
    expected_stage = 3 if purpose == "create_job" else 4
    required_completed = 2 if purpose == "create_job" else 3
    if (
        current["stage"] != expected_stage
        or required_completed not in current["completed_stages"]
    ):
        raise ValueError(
            f"WORKFLOW_STAGE_MISMATCH: {purpose} 要求当前为 Stage "
            f"{expected_stage} 且 Stage {required_completed} 已完成。"
        )
    gate = current.get("cost_gate") or {}
    if (
        gate.get("status") != "confirmed"
        or gate.get("fingerprint") != fingerprint
        or gate.get("purpose") != purpose
        or gate.get("subject_id", "") != subject_id
    ):
        raise ValueError(
            "COST_CONFIRMATION_REQUIRED: 未找到与本次操作匹配的有效费用确认；"
            "请重新执行 estimate_cost、原样展示 message 并在用户明确确认后调用 "
            "registry_cost_confirm。"
        )
    estimate_parameters = gate.get("parameters") or {}
    for key, value in (required_parameters or {}).items():
        if key not in estimate_parameters or estimate_parameters[key] != value:
            raise ValueError(
                f"COST_CONFIRMATION_MISMATCH: 参数 {key} 已在估算后变化；"
                "请重新执行 estimate_cost。"
            )
    return current


@registry_store._registry_mutation
def registry_consume_cost_confirmation(
    id: str,
    fingerprint: str,
    purpose: str,
    subject_id: str,
) -> Dict[str, Any]:
    """Mark a confirmed estimate as consumed after the cloud mutation succeeds."""
    data = registry_store._load_registry()
    idx = _find_record(data["sources"], id)
    if idx is None:
        raise ValueError(f"未找到记录: {id}")
    current = workflow_state._normalize_workflow_record(data["sources"][idx])
    gate = current.get("cost_gate") or {}
    if (
        gate.get("status") != "confirmed"
        or gate.get("fingerprint") != fingerprint
        or gate.get("purpose") != purpose
        or gate.get("subject_id", "") != subject_id
    ):
        raise ValueError("COST_CONFIRMATION_MISMATCH: 无法消费不匹配的费用确认。")
    consumed = {
        **gate,
        "status": "consumed",
        "consumed_at": _now_iso(),
    }
    return _upsert_record(data, idx, id, {"cost_gate": consumed})


def _checkpoint_response(record: Dict[str, Any]) -> Dict[str, Any]:
    """Add a machine-readable next-step contract without persisting it."""
    result = dict(record)
    result.pop("completion_report_snapshot", None)
    stage = result.get("stage")
    next_operation = {
        1: "complete_stage_1",
        2: "analyze_source",
        3: "create_job",
        4: "estimate_cost",
        5: "query_job",
        6: "diagnose_or_repair",
        7: "render_report",
    }.get(stage, "")
    if stage == 2:
        source_analysis = result.get("source_analysis") or {}
        if (
            isinstance(source_analysis, dict)
            and source_analysis.get("analyzed_at")
        ):
            next_operation = "estimate_cost"
    if (
        stage == 7
        and result.get("stage_state") == "blocked"
        and result.get("stage_reason") == "report_delivery_pending"
    ):
        next_operation = "render_or_confirm_report"
    elif (
        stage == 7
        and result.get("stage_state") == "completed"
        and result.get("resume_stage") is None
    ):
        next_operation = ""
    result["workflow_stage"] = stage
    result["checkpoint_required"] = False
    result["next_operation"] = next_operation
    result["next_allowed_operations"] = [next_operation] if next_operation else []
    return result


def _report_delivered_response(
    record: Dict[str, Any], locked_language: str
) -> Dict[str, Any]:
    """Return the code-owned terminal acknowledgement for report receipt."""
    if locked_language not in {"zh-CN", "en-US"}:
        raise ValueError("locked_language 必须是 zh-CN 或 en-US。")
    message = (
        "Complete report receipt confirmed. The migration workflow is complete."
        if locked_language == "en-US"
        else "完整报告收件已确认，迁移工作流已完成。"
    )
    result = _checkpoint_response(record)
    result.update({
        "message": message,
        "assistant_turn_terminal": True,
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
        "message_contract": {
            "authority": "registry_confirm_report_receipt.message",
            "render": "verbatim_terminal",
            "allow_prefix": False,
            "allow_suffix": False,
            "allow_summary": False,
            "allow_reconstruction": False,
        },
    })
    return result


@registry_store._registry_mutation
def registry_checkpoint(
    stage: int,
    action: str,
    id: str = "",
    source_id: str = "",
    job_id: str = "",
    next_stage: int = 0,
    reason: str = "",
    locked_language: str = "zh-CN",
) -> Dict[str, Any]:
    return _registry_checkpoint(
        stage, action, id=id, source_id=source_id, job_id=job_id,
        next_stage=next_stage, reason=reason,
    )


def _saved_completion_report(job_id: str, language: str = "", *, exact_language: bool = False) -> str:
    records = registry_store._load_registry()["sources"]
    matches = [r for r in records if r.get("job_id") == job_id]
    if len(matches) == 1:
        snapshot = matches[0].get("completion_report_snapshot") or {}
        if snapshot.get("job_id") == job_id:
            if language and snapshot.get("language") != language:
                return snapshot.get("other_languages", {}).get(
                    language, "" if exact_language else snapshot["message"],
                )
            return snapshot["message"]
    return ""


@registry_store._registry_mutation
def _checkpoint_report_delivery(job_id: str, message: str, language: str) -> Dict[str, Any]:
    return _registry_checkpoint(
        7, "block", job_id=job_id, reason="report_delivery_pending",
        report_message=message, report_language=language,
    )


def _registry_checkpoint(
    stage: int, action: str, id: str = "", source_id: str = "", job_id: str = "",
    next_stage: int = 0, reason: str = "", *, report_message: str = "",
    report_language: str = "",
) -> Dict[str, Any]:
    """Persist one validated, idempotent workflow checkpoint transition."""
    for field_name, value in (
        ("id", id),
        ("source_id", source_id),
        ("job_id", job_id),
    ):
        if not isinstance(value, str):
            raise ValueError(f"{field_name} 必须是字符串。")
        if value and (
            value != value.strip()
            or len(value) > 256
            or any(ord(char) < 32 for char in value)
        ):
            raise ValueError(
                f"{field_name} 不能包含首尾空白或控制字符，且不能超过 256 个字符。"
            )
    if not id and not source_id and not job_id:
        raise ValueError("registry_checkpoint 至少需要 id、source_id 或 job_id 之一")
    data = registry_store._load_registry()
    idx = _find_record_by_identity(
        data["sources"], record_id=id, source_id=source_id, job_id=job_id
    )
    record_id = id or source_id or job_id
    current = (
        data["sources"][idx]
        if idx is not None
        else {
            **workflow_state.DEFAULT_RECORD,
            "completed_stages": [],
            "skipped_stages": [],
            "stage_history": [],
            "id": record_id,
        }
    )
    if stage == 7 and action == "complete" and reason == "report_delivered":
        raise ValueError(
            "REPORT_RECEIPT_COMMAND_REQUIRED: Stage 7 报告收件只能由后续用户消息"
            "通过 registry_confirm_report_receipt 确认；通用 checkpoint 不接受该转换。"
        )
    if action == "complete" and stage in {3, 4, 5}:
        raise ValueError(
            "CLOUD_EVIDENCE_REQUIRED: Stage 3、4、5 只能由受控 SMC 命令根据"
            "迁移演练通过、正式迁移启动或任务完成证据推进；禁止通过 "
            "registry_checkpoint 手工完成。"
        )
    if stage == 2 and action == "complete":
        cost_gate = current.get("cost_gate") or {}
        if (
            cost_gate.get("status") != "confirmed"
            or cost_gate.get("purpose") != "create_job"
        ):
            raise ValueError(
                "COST_CONFIRMATION_REQUIRED: 完成 Stage 2 前必须执行 estimate_cost，"
                "原样展示 message，并在用户明确确认后调用 registry_cost_confirm。"
            )
    fields = workflow_state._checkpoint_fields(
        current,
        stage=stage,
        action=action,
        next_stage=next_stage,
        reason=reason,
        timestamp=_now_iso(),
    )
    if report_message:
        snapshot = current.get("completion_report_snapshot") or {}
        if snapshot.get("job_id") != job_id:
            snapshot = {}
        if snapshot.get("language") != report_language:
            # Keep the latest language/message pair readable by older launchers.
            others = dict(snapshot.get("other_languages", {}))
            original = others.pop(report_language, report_message)
            if snapshot.get("language"):
                others[snapshot["language"]] = snapshot["message"]
            fields["completion_report_snapshot"] = {
                "job_id": job_id, "language": report_language, "message": original,
            }
            if others:
                fields["completion_report_snapshot"]["other_languages"] = others
    if source_id:
        fields["source_id"] = source_id
    if job_id:
        fields["job_id"] = job_id
    workflow_state._validate_update_fields(fields)
    if not fields and idx is not None:
        record = workflow_state._normalize_workflow_record(data["sources"][idx])
    else:
        record = _upsert_record(
            data,
            idx,
            record_id,
            fields,
            replace_stage_lists=True,
        )
    result = _checkpoint_response(record)
    if report_message:
        result["report_message"] = record["completion_report_snapshot"]["message"]
    return result


def _validate_report_receipt_confirmation(
    confirmation_text: str,
    locked_language: str,
) -> str:
    if locked_language not in {"zh-CN", "en-US"}:
        raise ValueError("locked_language 必须是 zh-CN 或 en-US。")
    if not isinstance(confirmation_text, str):
        raise ValueError("confirmation_text 必须是字符串。")
    normalized = " ".join(confirmation_text.strip().split())
    if not normalized or len(normalized) > 200:
        raise ValueError("REPORT_RECEIPT_CONFIRMATION_REQUIRED: 请明确确认已收到完整报告。")
    comparable = normalized.rstrip("。.!！").casefold()
    accepted = (
        {"已收到完整报告", "我已收到完整报告", "收到完整报告"}
        if locked_language == "zh-CN"
        else {
            "i received the complete report",
            "i have received the complete report",
            "complete report received",
        }
    )
    if comparable not in accepted:
        raise ValueError(
            "REPORT_RECEIPT_CONFIRMATION_REQUIRED: confirmation_text 必须是报告输出后"
            "用户新发送的明确完整报告收件确认。"
        )
    return normalized


@registry_store._registry_mutation
def registry_confirm_report_receipt(
    confirmation_text: str,
    id: str = "",
    source_id: str = "",
    job_id: str = "",
    locked_language: str = "zh-CN",
) -> Dict[str, Any]:
    """Complete Stage 7 only from an explicit later user receipt message."""
    _validate_report_receipt_confirmation(confirmation_text, locked_language)
    for field_name, value in (
        ("id", id),
        ("source_id", source_id),
        ("job_id", job_id),
    ):
        if not isinstance(value, str):
            raise ValueError(f"{field_name} 必须是字符串。")
        if value and (
            value != value.strip()
            or len(value) > 256
            or any(ord(char) < 32 for char in value)
        ):
            raise ValueError(
                f"{field_name} 不能包含首尾空白或控制字符，且不能超过 256 个字符。"
            )
    if not id and not source_id and not job_id:
        raise ValueError(
            "registry_confirm_report_receipt 至少需要 id、source_id 或 job_id 之一"
        )
    data = registry_store._load_registry()
    idx = _find_record_by_identity(
        data["sources"], record_id=id, source_id=source_id, job_id=job_id
    )
    if idx is None:
        raise ValueError("REPORT_RECEIPT_RECORD_NOT_FOUND: 未找到精确 Registry 记录。")
    current = workflow_state._normalize_workflow_record(data["sources"][idx])
    fields = workflow_state._checkpoint_fields(
        current,
        stage=7,
        action="complete",
        reason="report_delivered",
        source="user_receipt",
        timestamp=_now_iso(),
    )
    if not fields:
        record = current
    else:
        workflow_state._validate_update_fields(fields)
        record = _upsert_record(
            data,
            idx,
            current["id"],
            fields,
            replace_stage_lists=True,
        )
    return _report_delivered_response(record, locked_language)


@registry_store._registry_mutation
def registry_reestimate(id: str) -> Dict[str, Any]:
    """Return an uncreated Stage 3 plan to Stage 2 without losing source evidence."""
    if not id:
        raise ValueError("参数 id 不能为空")
    data = registry_store._load_registry()
    idx = _find_record(data["sources"], id)
    if idx is None:
        raise ValueError(f"未找到记录: {id}")
    current = workflow_state._normalize_workflow_record(data["sources"][idx])
    if current["stage"] != 3:
        raise ValueError(
            "WORKFLOW_STAGE_MISMATCH: registry_reestimate 仅允许从 Stage 3 "
            f"返回 Stage 2，实际为 Stage {current['stage']}。"
        )
    if current.get("job_id"):
        raise ValueError(
            "JOB_ALREADY_EXISTS: 已存在迁移任务时禁止回退并重新创建；"
            "请查询该任务并按当前阶段继续。"
        )
    completed = set(current["completed_stages"])
    if 1 not in completed or 2 not in completed:
        raise ValueError(
            "WORKFLOW_CHECKPOINT_REQUIRED: 返回 Stage 2 前必须已完成 Stage 1 和 Stage 2。"
        )
    completed.discard(2)
    now = _now_iso()
    cost_gate = current.get("cost_gate") or {}
    invalidated_gate = (
        workflow_state._invalidated_cost_gate(current, "migration_parameters_changed", timestamp=_now_iso())
        if cost_gate.get("status") in {"estimated", "confirmed"}
        else cost_gate
    )
    fields = {
        "stage": 2,
        "stage_key": workflow_state.STAGE_DEFINITIONS[2],
        "stage_state": "in_progress",
        "completed_stages": sorted(completed),
        "skipped_stages": list(current["skipped_stages"]),
        "resume_stage": 2,
        "return_stage": 0,
        "stage_updated_at": now,
        "stage_reason": "migration_parameters_changed",
        "stage_history": workflow_state._append_stage_history(
            current["stage_history"],
            stage=2,
            action="return",
            reason="migration_parameters_changed",
            timestamp=now,
            source="agent",
        ),
        "cost_gate": invalidated_gate,
    }
    workflow_state._validate_update_fields(fields)
    return _checkpoint_response(
        _upsert_record(
            data,
            idx,
            id,
            fields,
            replace_stage_lists=True,
        )
    )


def _get_record(data: Dict[str, Any], record_id: str) -> Dict[str, Any]:
    idx = _find_record(data["sources"], record_id)
    if idx is None:
        raise ValueError(f"未找到记录: {record_id}")
    return data["sources"][idx]


def _credential_ref_from_connection(connection: Dict[str, Any]) -> str:
    auth = connection.get("auth", {})
    if not isinstance(auth, dict) or auth.get("type") != "password":
        return ""
    return str(auth.get("credential_ref", ""))


@registry_store._registry_mutation
def connection_save(
    id: str,
    method: str,
    host: str = "",
    port: int = 22,
    user: str = "root",
    auth_type: str = "",
    password: str = "",
    key_file: str = "",
    credential_intent: str = "",
    os_type: str = "",
    reason: str = "",
) -> Dict[str, Any]:
    """Persist connection metadata and store passwords outside Registry."""
    if not id:
        raise ValueError("参数 id 不能为空")
    method = method.strip().lower() if isinstance(method, str) else method
    auth_type = auth_type.strip().lower() if isinstance(auth_type, str) else auth_type
    credential_intent = (
        credential_intent.strip().lower()
        if isinstance(credential_intent, str)
        else credential_intent
    )
    if method not in workflow_state.VALID_CONNECTION_METHODS:
        raise ValueError(
            f"无效的 method: {method}。有效值: {', '.join(sorted(workflow_state.VALID_CONNECTION_METHODS))}"
        )
    if method == "ssh" and not _is_remote_ssh_supported():
        _raise_remote_ssh_unsupported()
    if credential_intent and credential_intent not in workflow_state.VALID_CREDENTIAL_INTENTS:
        raise ValueError("credential_intent 必须是 reuse 或 replace。")
    if method != "ssh" and credential_intent:
        raise ValueError("credential_intent 仅适用于 SSH 连接。")

    data = registry_store._load_registry()
    idx = _find_record(data["sources"], id)
    effective_os_type = os_type
    if method == "ssh" and not effective_os_type and idx is not None:
        effective_os_type = data["sources"][idx].get("os_type", "")
    if method == "ssh":
        effective_os_type = _ensure_ssh_source_supported(effective_os_type)
    old_connection: Dict[str, Any] = {}
    if idx is not None:
        existing = data["sources"][idx].get("connection", {})
        if isinstance(existing, dict):
            old_connection = existing
    old_ref = _credential_ref_from_connection(old_connection)
    old_auth = old_connection.get("auth", {})
    if not isinstance(old_auth, dict):
        old_auth = {}
    old_auth_type = str(old_auth.get("type", "")).strip().lower()
    new_ref = ""
    created_new_ref = False
    credential_action = "not_required"
    effective_credential_intent = "not_applicable"

    if method == "local":
        connection = {"method": "local"}
    elif method == "manual":
        connection = {"method": "manual"}
        if os_type:
            connection["os_type"] = os_type
        if reason:
            connection["reason"] = reason[:200]
    else:
        if not _HOST_PATTERN.fullmatch(host or ""):
            raise ValueError("host 含非法字符或为空。")
        if not _USER_PATTERN.fullmatch(user or ""):
            raise ValueError("user 不符合规范。")
        if not isinstance(port, int) or not 1 <= port <= 65535:
            raise ValueError("port 必须是 1-65535 的整数。")
        if not auth_type:
            if password or old_ref or old_auth_type == "password":
                auth_type = "password"
            elif key_file or old_auth_type == "key":
                auth_type = "key"
        if auth_type not in workflow_state.VALID_AUTH_TYPES:
            raise ValueError("SSH connection 的 auth_type 必须是 default、password 或 key。")

        auth: Dict[str, Any]
        if auth_type == "default":
            if password or key_file:
                raise ValueError("auth_type=default 时禁止提供 password 或 key_file。")
            auth = {"type": "default"}
            credential_action = "not_required"
        elif auth_type == "password":
            import credential_store

            if password and credential_store.is_redacted_password(password):
                raise ValueError(
                    "SSH 密码已被脱敏为占位符；未更新凭据，原有凭据保持不变。"
                )

            effective_credential_intent = credential_intent or (
                "replace" if password else "reuse"
            )
            if effective_credential_intent == "replace":
                if not password:
                    raise ValueError(
                        "credential_intent=replace 必须提供当前用户本轮输入的真实密码；"
                        "未更新凭据，原有凭据保持不变。"
                    )
                new_ref = credential_store.save_password(password)
                created_new_ref = True
                credential_action = "updated" if old_ref else "saved_new"
            else:
                if password:
                    raise ValueError(
                        "credential_intent=reuse 时禁止提供 password；"
                        "请省略密码以复用现有凭据。"
                    )
                new_ref = old_ref
                if not new_ref:
                    raise ValueError("首次保存 password 认证必须提供 SSH 密码。")
                status = credential_store.credential_status(new_ref)
                if not status.get("available"):
                    raise ValueError("Registry 中的 SSH 凭据引用不存在，请重新提供密码。")
                credential_action = "reused_existing"
            auth = {"type": "password", "credential_ref": new_ref}
        else:
            effective_key_file = key_file or (
                str(old_auth.get("key_file", "")) if old_auth_type == "key" else ""
            )
            path = Path(effective_key_file).expanduser()
            if not effective_key_file or not path.is_absolute() or not path.is_file():
                raise ValueError("key_file 必须是运行 SMCClaw 主机上的有效绝对文件路径。")
            auth = {"type": "key", "key_file": str(path)}
            credential_action = "reused_existing" if not key_file else "updated"

        connection = {
            "method": "ssh",
            "host": host,
            "port": port,
            "user": user,
            "auth": auth,
        }

    fields: Dict[str, Any] = {"connection": connection}
    if effective_os_type:
        fields["os_type"] = effective_os_type
    try:
        if idx is None:
            record = _upsert_record(data, idx, id, fields)
        else:
            record = data["sources"][idx]
            record["connection"] = connection
            if effective_os_type:
                record["os_type"] = effective_os_type
            record["updated_at"] = _now_iso()
            registry_store._save_registry(data)
    except Exception:
        if created_new_ref and new_ref:
            try:
                import credential_store

                credential_store.delete_password(new_ref)
            except Exception:
                pass
        raise

    if old_ref and old_ref != new_ref:
        try:
            import credential_store

            credential_store.delete_password(old_ref)
        except Exception:
            pass

    credential: Dict[str, Any] = {"required": False, "available": True}
    if method == "ssh" and auth_type == "password":
        import credential_store

        credential = credential_store.credential_status(new_ref)
        credential["required"] = True
    elif method == "ssh" and auth_type == "key":
        credential = {"required": True, "available": True, "type": "ssh_key"}
    elif method == "ssh" and auth_type == "default":
        credential = {"required": False, "available": True, "type": "ssh_default"}

    return {
        "status": "saved",
        "record_id": record["id"],
        "connection": record["connection"],
        "credential": credential,
        "credential_intent": effective_credential_intent,
        "credential_action": credential_action,
        "updated_at": record["updated_at"],
    }


def connection_status(id: str) -> Dict[str, Any]:
    """Return reusable connection metadata without decrypting passwords."""
    if not id:
        raise ValueError("参数 id 不能为空")
    record = _get_record(registry_store._load_registry(), id)
    connection = record.get("connection", {"method": "local"})
    if (
        isinstance(connection, dict)
        and connection.get("method") == "ssh"
        and not _is_remote_ssh_supported()
    ):
        return {
            "status": "unsupported_on_windows",
            "error_code": WINDOWS_SSH_UNSUPPORTED_ERROR,
            "record_id": id,
            "connection": connection,
            "credential": {
                "required": False,
                "available": False,
                "type": "unsupported",
            },
            "action": "generate_import_script",
            "reachability_checked": False,
            "status_scope": "configuration_and_credential_only",
            "updated_at": record.get("updated_at", ""),
        }
    if isinstance(connection, dict) and connection.get("method") == "ssh":
        source_os = _normalize_source_os_type(record.get("os_type", ""))
        if source_os != "linux":
            return {
                "status": (
                    "unsupported_for_windows_source"
                    if source_os == "windows"
                    else "source_os_required"
                ),
                "error_code": (
                    WINDOWS_SOURCE_SSH_UNSUPPORTED_ERROR
                    if source_os == "windows"
                    else SSH_SOURCE_OS_REQUIRED_ERROR
                ),
                "record_id": id,
                "connection": connection,
                "credential": {
                    "required": False,
                    "available": False,
                    "type": "unsupported",
                },
                "action": "generate_import_script",
                "reachability_checked": False,
                "status_scope": "configuration_and_credential_only",
                "updated_at": record.get("updated_at", ""),
            }
    credential: Dict[str, Any] = {"required": False, "available": True}
    if isinstance(connection, dict):
        credential_ref = _credential_ref_from_connection(connection)
        auth = connection.get("auth", {})
        if credential_ref:
            import credential_store

            credential = credential_store.credential_status(credential_ref)
            credential["required"] = True
        elif isinstance(auth, dict) and auth.get("type") == "password":
            credential = {
                "required": True,
                "available": False,
                "type": "ssh_password",
            }
        elif isinstance(auth, dict) and auth.get("type") == "key":
            key_file = Path(str(auth.get("key_file", ""))).expanduser()
            credential = {
                "required": True,
                "available": key_file.is_file(),
                "type": "ssh_key",
            }
        elif isinstance(auth, dict) and auth.get("type") == "default":
            credential = {
                "required": False,
                "available": True,
                "type": "ssh_default",
            }
    return {
        "status": "ready" if credential.get("available") else "credential_missing",
        "record_id": id,
        "connection": connection,
        "credential": credential,
        "reachability_checked": False,
        "status_scope": "configuration_and_credential_only",
        "updated_at": record.get("updated_at", ""),
    }


@registry_store._registry_mutation
def connection_delete_credential(
    id: str, confirm_delete: bool = False
) -> Dict[str, Any]:
    """Delete a stored SSH password and mark the connection as unavailable."""
    if not id:
        raise ValueError("参数 id 不能为空")
    if confirm_delete is not True:
        raise ValueError(
            "删除 SSH 凭据需要用户明确确认并传入 confirm_delete=true；"
            "密码更新失败或 SSH 认证失败时禁止删除现有凭据。"
        )
    data = registry_store._load_registry()
    idx = _find_record(data["sources"], id)
    if idx is None:
        raise ValueError(f"未找到记录: {id}")
    record = data["sources"][idx]
    connection = record.get("connection", {})
    if not isinstance(connection, dict):
        raise ValueError("连接配置格式无效。")
    credential_ref = _credential_ref_from_connection(connection)
    if not credential_ref:
        return {"success": True, "deleted": False, "record_id": id}

    import credential_store

    deleted = credential_store.delete_password(credential_ref)
    connection = dict(connection)
    connection["auth"] = {"type": "password", "credential_ref": ""}
    _upsert_record(data, idx, id, {"connection": connection})
    return {"success": True, "deleted": deleted, "record_id": id}


@registry_store._registry_mutation
def registry_delete(
    id: str,
    confirm_delete: bool = False,
    confirm_cloud_binding: bool = False,
) -> Dict[str, Any]:
    if not id:
        raise ValueError("参数 id 不能为空")
    if confirm_delete is not True:
        raise ValueError(
            "REGISTRY_DELETE_CONFIRMATION_REQUIRED: 删除迁移记录需要用户明确确认并传入 "
            "confirm_delete=true；禁止把删除记录用作阶段修复或重试手段。"
        )
    data = registry_store._load_registry()
    idx = _find_record(data["sources"], id)
    if idx is None:
        raise ValueError(f"未找到记录: {id}")
    current = workflow_state._normalize_workflow_record(data["sources"][idx])
    if current.get("job_id") and confirm_cloud_binding is not True:
        raise ValueError(
            "REGISTRY_CLOUD_BINDING_CONFIRMATION_REQUIRED: 记录已绑定迁移任务；"
            "再次确认仅删除本地 Registry 状态、不删除云端任务，并传入 "
            "confirm_cloud_binding=true。"
        )
    record = data["sources"].pop(idx)
    registry_store._save_registry(data)
    connection = record.get("connection", {})
    if isinstance(connection, dict):
        credential_ref = _credential_ref_from_connection(connection)
        if credential_ref:
            try:
                import credential_store

                credential_store.delete_password(credential_ref)
            except Exception:
                pass
    return {"success": True}
