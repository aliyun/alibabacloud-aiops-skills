"""Source api: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import json
from typing import Optional, Dict, Any, Tuple
import runtime_logging
import credential_ops
import display_helpers
import migration_common
import source_views


def _parse_source_system_info(source: dict) -> Dict[str, Any]:
    """Parse the source SystemInfo object without exposing it directly."""
    if not isinstance(source, dict):
        return {}
    system_info: Any = source.get("systemInfo")
    if system_info is None:
        system_info = source.get("SystemInfo")
    if isinstance(system_info, str):
        try:
            system_info = json.loads(system_info)
        except (TypeError, ValueError):
            return {}
    return system_info if isinstance(system_info, dict) else {}


def _source_system_info_value(
    system_info: Dict[str, Any],
    *accepted_keys: str,
) -> Any:
    accepted = {
        key.strip().lower().replace("-", "_") for key in accepted_keys
    }
    for key, value in system_info.items():
        normalized_key = str(key).strip().lower().replace("-", "_")
        if normalized_key in accepted:
            return value
    return None


def _normalize_source_system_info(source: dict) -> Dict[str, Any]:
    """Return only the safe CPU and memory capacity fields from SystemInfo."""
    system_info = _parse_source_system_info(source)
    normalized: Dict[str, Any] = {}

    cpu_cores = display_helpers._positive_number(
        _source_system_info_value(system_info, "cores", "cpu_cores", "cpucores")
    )
    if cpu_cores is not None and cpu_cores.is_integer():
        normalized["CpuCores"] = int(cpu_cores)

    memory_total_gb = display_helpers._positive_number(
        _source_system_info_value(
            system_info,
            "memory",
            "memory_total_gb",
            "memorytotalgb",
        )
    )
    if memory_total_gb is not None:
        normalized["MemoryTotalGB"] = (
            int(memory_total_gb)
            if memory_total_gb.is_integer()
            else round(memory_total_gb, 2)
        )
    return normalized


def _is_ai_agent_source(source: dict) -> bool:
    """Return whether a source is an AI-agent telemetry registration.

    SMC may return SystemInfo as either an object or a JSON string. These
    registrations do not have an importable SMC client and must remain
    invisible to migration-source selection.
    """
    system_info = _parse_source_system_info(source)
    if not system_info:
        return False

    client_type = _source_system_info_value(
        system_info,
        "client_type",
        "clienttype",
    )
    return str(client_type or "").strip().lower() == "ai"


def _parse_source_info(s: dict) -> dict:
    """从 ROA 响应中的单个 source 对象解析为标准输出格式。"""
    info = {
        "SourceId": s.get("sourceId", ""),
        "Name": s.get("name") or "(未命名)",
        "State": s.get("state", ""),
        "Platform": s.get("platform", ""),
        "Architecture": s.get("architecture", ""),
        "AgentVersion": s.get("agentVersion", ""),
        "SystemDiskSize": s.get("systemDiskSize", 0),
        "CreationTime": s.get("creationTime", ""),
        "SystemInfo": _normalize_source_system_info(s),
        "SystemDisk": {},
        "DataDisks": [],
    }
    disks = s.get("disks")
    if disks:
        system_disk = disks.get("system")
        if system_disk:
            info["SystemDisk"] = {
                "Size": system_disk.get("size", 0),
                "Offset": system_disk.get("offset", 0),
                "Parts": [],
            }
            for part in (system_disk.get("parts") or []):
                info["SystemDisk"]["Parts"].append({
                    "Path": part.get("path", ""),
                    "SizeBytes": part.get("sizeBytes", 0),
                    "CanBlock": part.get("canBlock", False),
                    "Type": part.get("type", ""),
                })
        for idx, d in enumerate(disks.get("data") or [], start=1):
            disk_info = {
                "Index": d.get("index", idx),
                "Size": d.get("size", 0),
                "Offset": d.get("offset", 0),
                "Parts": [],
            }
            for part in (d.get("parts") or []):
                disk_info["Parts"].append({
                    "Path": part.get("path", ""),
                    "SizeBytes": part.get("sizeBytes", 0),
                    "CanBlock": part.get("canBlock", False),
                    "Type": part.get("type", ""),
                })
            info["DataDisks"].append(disk_info)
    elif s.get("dataDisks"):
        for d in s["dataDisks"]:
            info["DataDisks"].append({
                "Index": d.get("index", 0),
                "Size": d.get("size", 0),
                "Path": d.get("path", ""),
            })
    return info


_COMPACT_SOURCE_FIELDS = (
    "SourceId",
    "Name",
    "State",
    "Platform",
    "Architecture",
    "AgentVersion",
    "SystemDiskSize",
    "CreationTime",
)


def _fetch_source_page(
    *,
    state: Optional[str] = None,
    page_number: int = 1,
    page_size: int = 10,
    access_token_id: Optional[str] = None,
    job_type: int = 0,
    detail_level: str = "compact",
) -> Tuple[list, dict]:
    if detail_level not in {"compact", "full"}:
        raise ValueError("detail_level 仅支持 compact 或 full。")
    page_number = max(1, int(page_number))
    page_size = max(1, min(int(page_size), 50))
    client = credential_ops._get_roa_client()
    params: Dict[str, Any] = {
        "pageSize": page_size,
        "pageNumber": page_number,
    }
    if state:
        params["state"] = state
    if access_token_id:
        params["AccessTokenId"] = access_token_id
        params["jobType"] = job_type

    data = client.call_api("describeSourceServers", params)
    raw_sources = data.get("sourceServers", [])
    raw_sources = [
        source for source in raw_sources
        if not _is_ai_agent_source(source)
    ]
    sources = [_parse_source_info(source) for source in raw_sources]
    if detail_level == "compact":
        sources = [
            {key: source.get(key) for key in _COMPACT_SOURCE_FIELDS}
            for source in sources
        ]
    total_count = data.get("totalCount")
    if not isinstance(total_count, int):
        total_count = len(sources)
    pagination = {
        "page_number": data.get("pageNumber", page_number),
        "page_size": data.get("pageSize", page_size),
        "total_count": total_count,
        "has_more": page_number * page_size < total_count,
    }
    return sources, pagination


def list_sources(state: Optional[str] = None,
                 page_number: int = 1,
                 page_size: int = 10,
                 access_token_id: Optional[str] = None,
                 job_type: int = 0,
                 detail_level: str = "compact",
                 locked_language: Optional[str] = None) -> dict:
    """分页查询迁移源列表，默认只返回紧凑识别字段。

    迁移源是账号级全局对象，DescribeSourceServers 不接受 RegionId。
    传入 access_token_id 时按激活码过滤，仅返回该激活码关联的迁移源
    （用于「用户手动执行统一导入脚本后，确认该激活码是否有新关联迁移源」）。
    SystemInfo.client_type=ai 的 AI Agent 信息上报源会被静默排除，不参与选择或导入判断。
    需要磁盘详情时应对选定 SourceId 调用 get_source_detail，而不是扩大账号级列表。
    """
    runtime_logging.log.info(
        f"[list_sources] 查询迁移源列表, state={state or 'all'}, "
        f"page={page_number}, size={page_size}, detail={detail_level}, "
        f"token={'configured' if access_token_id else '-'}"
    )
    sources, pagination = _fetch_source_page(
        state=state,
        page_number=page_number,
        page_size=page_size,
        access_token_id=access_token_id,
        job_type=job_type,
        detail_level=detail_level,
    )
    runtime_logging.log.info(f"[list_sources] 查询到 {len(sources)} 个迁移源")
    result = {
        "status": "success",
        "message": "迁移源列表查询成功",
        "detail_level": detail_level,
        "data": sources,
        "pagination": pagination,
    }
    if locked_language is not None:
        language = migration_common._validate_monitor_language(locked_language)
        result.update({
            "message": source_views._render_source_list_message(
                sources,
                pagination,
                language,
            ),
            "assistant_turn_terminal": True,
            "additional_launcher_operations_allowed": False,
            "launcher_operation_budget_remaining": 0,
            "next_operation": "wait_for_user_request",
            "next_step": {
                "kind": "complete",
                "name": "source_list_delivered",
                "required_input": {},
                "reason_code": "SOURCE_LIST_DELIVERED",
            },
            "message_contract": {
                "render": "verbatim_terminal",
                "allow_prefix": False,
                "allow_suffix": False,
                "source_field": "message",
                "authority": "list_sources.message",
            },
        })
    return result


def get_source_detail(source_id: str) -> dict:
    """获取单个迁移源的详细信息。

    迁移源是账号级全局对象，DescribeSourceServers 不接受 RegionId。
    优先使用 describeSourceServers API 带 sourceId 参数查询；若 API 返回的
    sourceId 与请求不一致（已知偶发），自动 fallback 到 list_sources 遍历。
    """
    runtime_logging.log.info(f"[get_source_detail] 查询迁移源详情, source_id={source_id}")
    client = credential_ops._get_roa_client()
    data = client.call_api("describeSourceServers", {
        "sourceId": source_id,
        "pageSize": 1,
        "pageNumber": 1,
    })
    sources = data.get("sourceServers", [])
    if sources:
        s = sources[0]
        returned_id = s.get("sourceId", "")
        if returned_id == source_id:
            if _is_ai_agent_source(s):
                raise ValueError(f"未找到迁移源: {source_id}")
            runtime_logging.log.debug(f"[get_source_detail] 查询成功, source_id={source_id}, name={s.get('name', '(未命名)')}, platform={s.get('platform')}")
            return _parse_source_info(s)
        runtime_logging.log.warning(f"[get_source_detail] API 返回的源 ID ({returned_id}) 与请求的 ({source_id}) 不一致，fallback 到 list_sources 遍历")
    else:
        runtime_logging.log.warning(f"[get_source_detail] describeSourceServers 未返回结果，fallback 到 list_sources 遍历")

    # fallback: 分页遍历查找（网关 sourceId 过滤偶发不准，需全量扫描）
    client = credential_ops._get_roa_client()
    page, page_size = 1, 50
    while True:
        data = client.call_api("describeSourceServers", {
            "pageSize": page_size, "pageNumber": page,
        })
        for s in data.get("sourceServers", []):
            if (
                s.get("sourceId") == source_id
                and not _is_ai_agent_source(s)
            ):
                runtime_logging.log.debug(f"[get_source_detail] fallback 查询成功(page {page}), source_id={source_id}")
                return _parse_source_info(s)
        total = data.get("totalCount", 0)
        if page * page_size >= total:
            break
        page += 1
    raise ValueError(f"未找到迁移源: {source_id}")
