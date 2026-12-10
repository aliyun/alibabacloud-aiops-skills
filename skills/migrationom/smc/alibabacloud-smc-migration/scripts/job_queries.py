"""Job queries: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import json
import math
from typing import Optional, Dict, Any, Tuple
import runtime_logging
import credential_ops
import display_helpers
from command_registry import JOB_STATUSES
from time_display import format_timestamp_for_display
import job_views
import migration_common
import registry_bridge


_STATUS_DESCRIPTIONS = {
    "Ready": "任务已创建，等待启动",
    "Running": "迁移进行中",
    "Stopped": "任务已暂停",
    "InError": "迁移出错，需要排查",
    "Finished": "迁移完成",
    "Waiting": "增量迁移等待中",
    "Expired": "任务已过期",
    "Deleting": "任务删除中",
    "TestRunning": "迁移演练进行中",
    "TestSucceed": "迁移演练已通过",
    "TestNotPass": "迁移演练未通过，存在问题需处理",
}


def _find_replication_job(
    client: Any,
    job_id: str,
    region_id: str,
) -> Dict[str, Any]:
    """Find one exact replication job, including the API mismatch fallback."""
    data = client.call_api("describeReplicationJobs", {
        "jobId": job_id,
        "regionId": region_id,
        "pageSize": 1,
        "pageNumber": 1,
    })
    jobs = data.get("replicationJobs", [])
    if jobs and jobs[0].get("jobId") == job_id:
        return jobs[0]

    if jobs:
        runtime_logging.log.warning(
            "[query_job] API 返回的任务 ID (%s) 与请求的 (%s) 不一致，"
            "fallback 到分页遍历",
            jobs[0].get("jobId"),
            job_id,
        )
    else:
        runtime_logging.log.warning(
            "[query_job] describeReplicationJobs 未返回结果，fallback 到分页遍历"
        )
    page, page_size = 1, 50
    while True:
        data = client.call_api("describeReplicationJobs", {
            "regionId": region_id,
            "pageSize": page_size,
            "pageNumber": page,
        })
        for job in data.get("replicationJobs", []):
            if job.get("jobId") == job_id:
                runtime_logging.log.debug(
                    "[query_job] fallback 查询成功(page %s), job_id=%s",
                    page,
                    job_id,
                )
                return job
        total = data.get("totalCount", 0)
        if page * page_size >= total:
            break
        page += 1
    raise ValueError(f"未找到迁移任务: {job_id}")


def _load_formal_sync_progress_details(
    client: Any,
    job: Dict[str, Any],
    job_id: str,
    region_id: str,
) -> Dict[str, Any]:
    """Add detail progress only while a formal migration is active."""
    if job.get("status") not in {"Running", "Waiting"}:
        return job
    try:
        detail = client.call_api("describeReplicationJobDetails", {
            "jobId": job_id,
            "regionId": region_id,
        })
    except Exception as exc:
        runtime_logging.log.warning(
            "[query_job] 正式迁移详情查询失败，保留任务列表状态: %s",
            exc,
        )
        return job
    if detail.get("jobId") != job_id:
        runtime_logging.log.warning(
            "[query_job] describeReplicationJobDetails 返回的任务 ID (%s) "
            "与请求的 (%s) 不一致，保留任务列表状态",
            detail.get("jobId"),
            job_id,
        )
        return job
    return {**job, **detail}


def _parse_json_object(value: Any) -> Dict[str, Any]:
    if isinstance(value, dict):
        return value
    if not isinstance(value, str) or not value.strip():
        return {}
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _build_sync_progress_evidence(progress_info: Any) -> Dict[str, Any]:
    """Normalize DescribeReplicationJobDetails progressInfo.sync evidence."""
    parsed = _parse_json_object(progress_info)
    sync = parsed.get("sync")
    sync = sync if isinstance(sync, dict) else {}
    elapsed_seconds = display_helpers._non_negative_number(sync.get("time"))
    speed_value = sync.get("speed")
    if speed_value in (None, ""):
        # Older progress reporters used this misspelling. Keep the reader
        # tolerant while emitting the canonical speed field ourselves.
        speed_value = sync.get("spped")
    speed_bytes_per_second = display_helpers._positive_number(speed_value)
    transferred_bytes = display_helpers._non_negative_number(sync.get("size"))
    total_bytes = display_helpers._non_negative_number(sync.get("total"))
    # A boolean signal from the reporter overrides legacy sample inference.
    reliable = sync.get("total_reliable")
    remaining_bytes = (
        total_bytes - transferred_bytes
        if total_bytes is not None and transferred_bytes is not None
        and total_bytes >= transferred_bytes and reliable is not False
        else None
    )
    estimated_remaining_seconds = (
        remaining_bytes / speed_bytes_per_second
        if remaining_bytes is not None and speed_bytes_per_second is not None
        else None
    )
    return {
        "available": bool(sync),
        "source": "describeReplicationJobDetails.progressInfo.sync",
        "elapsed_seconds": elapsed_seconds,
        "speed_bytes_per_second": speed_bytes_per_second,
        "transferred_bytes": transferred_bytes,
        "total_bytes": total_bytes,
        "total_reliable": reliable if isinstance(reliable, bool) else None,
        "remaining_bytes": remaining_bytes,
        "estimated_remaining_seconds": estimated_remaining_seconds,
    }


def _build_test_run_performance_analysis(
    report_info: Dict[str, Any],
    replication_parameters: Dict[str, Any],
) -> Dict[str, Any]:
    """Turn SMC performance report items into reusable timing/diagnostic inputs."""
    item_info: Dict[str, Dict[str, Any]] = {}
    for item in report_info.get("ReportItems", []):
        test_item = str(item.get("TestItem", ""))
        if test_item in {"Sync.DoNetPerf", "Sync.DoDiskPerf"}:
            item_info[test_item] = _parse_json_object(item.get("ItemInfo"))

    net = item_info.get("Sync.DoNetPerf", {})
    disk = item_info.get("Sync.DoDiskPerf", {})
    bits_per_second = display_helpers._positive_number(net.get("bits_per_second"))
    total_used_bytes = display_helpers._positive_number(net.get("total_used_bytes"))
    disk_bytes_per_second = display_helpers._positive_number(disk.get("bw_bytes"))
    disk_iops = display_helpers._positive_number(disk.get("iops"))

    missing = []
    for field, value in (
        ("Sync.DoNetPerf.bits_per_second", bits_per_second),
        ("Sync.DoNetPerf.total_used_bytes", total_used_bytes),
        ("Sync.DoDiskPerf.bw_bytes", disk_bytes_per_second),
        ("Sync.DoDiskPerf.iops", disk_iops),
    ):
        if value is None:
            missing.append(field)

    base = {
        "available": not missing,
        "test_run_id": str(report_info.get("TestRunId", "")),
        "report_end_time": str(report_info.get("EndTime", "")),
        "missing_fields": missing,
        "metrics": {},
        "estimate": {},
        "diagnosis": {},
        "cost_estimate_inputs": {},
    }
    if missing:
        base["unavailable_reason"] = (
            "演练报告缺少有效性能字段: " + ", ".join(missing)
        )
        return base

    compress_level_value = replication_parameters.get("compress_level", 0)
    try:
        compress_level = int(compress_level_value)
    except (TypeError, ValueError):
        compress_level = 0
    compression_applied = compress_level > 0
    effective_data_ratio = 0.7 if compression_applied else 1.0
    network_bytes_per_second = bits_per_second / 8.0
    sync_minutes = math.ceil(
        total_used_bytes * effective_data_ratio
        / network_bytes_per_second
        / 60.0
    )
    processing_minutes = math.ceil(
        total_used_bytes / (100.0 * 1024 * 1024) / 60.0
    )
    overhead_minutes = 5
    total_minutes = sync_minutes + processing_minutes + overhead_minutes
    total_data_gib = round(total_used_bytes / (1024 ** 3), 3)
    iperf_mib_per_second = round(network_bytes_per_second / (1024 ** 2), 3)
    disk_mib_per_second = round(disk_bytes_per_second / (1024 ** 2), 3)
    bottleneck = (
        "network"
        if network_bytes_per_second <= disk_bytes_per_second
        else "disk"
    )

    base.update({
        "metrics": {
            "total_data_bytes": int(total_used_bytes),
            "total_data_gib": total_data_gib,
            "iperf_bits_per_second": int(bits_per_second),
            "iperf_mib_per_second": iperf_mib_per_second,
            "disk_bytes_per_second": int(disk_bytes_per_second),
            "disk_throughput_mib_per_second": disk_mib_per_second,
            "disk_iops": int(disk_iops),
        },
        "estimate": {
            "compress_level": compress_level,
            "compression_applied": compression_applied,
            "effective_data_ratio": effective_data_ratio,
            "estimated_sync_minutes": sync_minutes,
            "estimated_processing_minutes": processing_minutes,
            "fixed_overhead_minutes": overhead_minutes,
            "estimated_total_minutes": total_minutes,
            "snapshot_speed_standard_mib_per_second": 100,
            "assumption": (
                "实际传输速度与 Iperf 演练基准一致；源端持续写入、网络波动、"
                "重试和云侧处理速度变化会使实际时长不同。"
            ),
        },
        "diagnosis": {
            "likely_bottleneck": bottleneck,
            "network_to_disk_throughput_ratio": round(
                network_bytes_per_second / disk_bytes_per_second, 3
            ),
            "guidance": (
                "演练基准显示网络吞吐低于磁盘吞吐，慢迁移时优先核查源端出口"
                "带宽、链路稳定性和丢包。"
                if bottleneck == "network"
                else
                "演练基准显示磁盘吞吐低于网络吞吐，慢迁移时优先核查源盘 I/O "
                "负载、随机读性能和存储延迟。"
            ),
            "iops_caveat": "IOPS 仅作为磁盘能力证据，不能单独证明迁移瓶颈。",
        },
        "cost_estimate_inputs": {
            "actual_data_gb": total_data_gib,
            "estimated_duration_minutes": total_minutes,
            "duration_estimate_source": "test_run_report",
        },
    })
    return base


_TEST_RUN_NORMAL_RESULTS = {"normal", "pass", "passed", "success", "succeed"}


_TEST_RUN_WARNING_RESULTS = {"warn", "warning"}


_TEST_RUN_CRITICAL_RESULTS = {"critical"}


_TEST_RUN_ITEM_GUIDANCE = {
    "Source.CPUUsageExceeded": {
        "zh-CN": (
            "CPU 使用率",
            "CPU 使用率超过 90%，可能影响 SMC 客户端正常运行。",
            "根据需要关闭不需要的服务或进程。",
        ),
        "en-US": (
            "CPU utilization",
            "CPU utilization exceeds 90% and may affect the SMC client.",
            "Stop unnecessary services or processes when appropriate.",
        ),
    },
    "Source.MemoryUsageExceeded": {
        "zh-CN": (
            "内存使用率",
            "内存使用率超过 95%，可能影响 SMC 客户端正常运行。",
            "根据需要关闭不需要的服务或进程。",
        ),
        "en-US": (
            "Memory utilization",
            "Memory utilization exceeds 95% and may affect the SMC client.",
            "Stop unnecessary services or processes when appropriate.",
        ),
    },
    "Source.FilesystemTypeUnsupport": {
        "zh-CN": (
            "文件系统类型",
            "存在不支持的文件系统类型。",
            "无需手动修复；对应分区迁移时会自动重建为 ext2/3/4。",
        ),
        "en-US": (
            "Filesystem type",
            "An unsupported filesystem type was detected.",
            "No manual repair is required; the partition is rebuilt as ext2/3/4 during migration.",
        ),
    },
    "Source.InodeUsageExceeded": {
        "zh-CN": (
            "文件系统 inode 使用率",
            "文件系统 inode 使用率超过 99%，可能导致迁移失败。",
            "根据需要删除无用文件，释放 inode。",
        ),
        "en-US": (
            "Filesystem inode utilization",
            "Filesystem inode utilization exceeds 99% and may cause migration to fail.",
            "Remove unnecessary files to release inodes.",
        ),
    },
    "Source.SpaceUsageExceeded": {
        "zh-CN": (
            "文件系统空间使用率",
            "文件系统空间使用率超过 99%，可能导致迁移失败。",
            "根据需要删除无用文件并释放空间。",
        ),
        "en-US": (
            "Filesystem space utilization",
            "Filesystem space utilization exceeds 99% and may cause migration to fail.",
            "Remove unnecessary files to release space.",
        ),
    },
    "Source.FirewallEnabled": {
        "zh-CN": (
            "防火墙状态",
            "源服务器启用了防火墙，可能导致网络连通失败。",
            "检查迁移源出方向网络和 SMC 所需端口的连通性。",
        ),
        "en-US": (
            "Firewall status",
            "The source firewall is enabled and may block network connectivity.",
            "Verify outbound connectivity and the ports required by SMC.",
        ),
    },
    "Source.ProxyEnabled": {
        "zh-CN": (
            "网络代理状态",
            "源服务器启用了网络代理，可能导致网络连通失败。",
            "检查迁移源网络和代理配置，确保 SMC 所需地址与端口可访问。",
        ),
        "en-US": (
            "Network proxy status",
            "A network proxy is enabled and may block connectivity.",
            "Verify the source network and proxy configuration for the addresses and ports required by SMC.",
        ),
    },
    "Source.BootInitramfsMissing": {
        "zh-CN": (
            "initramfs 文件",
            "/boot 目录缺少 initramfs 文件，可能导致迁移后无法启动。",
            "重建 initramfs 文件。",
        ),
        "en-US": (
            "initramfs file",
            "The initramfs file is missing from /boot and the migrated system may fail to boot.",
            "Rebuild the initramfs file.",
        ),
    },
    "Source.BootVmlinuzMissing": {
        "zh-CN": (
            "vmlinuz 文件",
            "/boot 目录缺少 vmlinuz 文件，可能导致迁移后无法启动。",
            "重建 vmlinuz 文件。",
        ),
        "en-US": (
            "vmlinuz file",
            "The vmlinuz file is missing from /boot and the migrated system may fail to boot.",
            "Rebuild the vmlinuz file.",
        ),
    },
    "Source.GrubMkconfigFailed": {
        "zh-CN": (
            "Grub 配置文件重建",
            "grub-mkconfig 重建 Grub 配置文件失败。",
            "保留演练报告详情并联系阿里云技术支持。",
        ),
        "en-US": (
            "GRUB configuration rebuild",
            "grub-mkconfig failed to rebuild the GRUB configuration.",
            "Keep the report details and contact Alibaba Cloud support.",
        ),
    },
    "Source.GrubModulesMissing": {
        "zh-CN": (
            "Grub 模块",
            "缺少迁移所需的 Grub 模块。",
            "安装所需 Grub 模块；无法处理时联系阿里云技术支持。",
        ),
        "en-US": (
            "GRUB modules",
            "GRUB modules required for migration are missing.",
            "Install the required modules or contact Alibaba Cloud support.",
        ),
    },
    "Source.DockerExist": {
        "zh-CN": (
            "Docker 目录数据",
            "文件复制不支持迁移 Docker 目录数据。",
            "确认 Docker 数据所在分区是否使用块复制；否则迁移后通过镜像仓库迁移相关镜像。",
        ),
        "en-US": (
            "Docker directory data",
            "File-based copy does not migrate Docker directory data.",
            "Verify that the Docker data partition uses block copy, or move images through a registry after migration.",
        ),
    },
    "Sync.ConnectServerPort": {
        "zh-CN": (
            "网络连通性检查（中转服务）",
            "连接中转实例的中转服务端口 8080 失败。",
            "确保迁移源出方向可以访问中转实例的 8080 端口。",
        ),
        "en-US": (
            "Transit-service connectivity",
            "The source could not connect to port 8080 on the transit instance.",
            "Allow outbound access from the source to port 8080 on the transit instance.",
        ),
    },
    "Sync.ConnectSyncPort": {
        "zh-CN": (
            "网络连通性检查（数据同步）",
            "连接中转实例的数据同步端口 8703 失败。",
            "确保迁移源出方向可以访问中转实例的 8703 端口。",
        ),
        "en-US": (
            "Data-sync connectivity",
            "The source could not connect to port 8703 on the transit instance.",
            "Allow outbound access from the source to port 8703 on the transit instance.",
        ),
    },
    "Sync.InitDiskPart": {
        "zh-CN": (
            "初始化磁盘分区",
            "初始化目标磁盘分区失败。",
            "根据演练报告中的磁盘分区错误处理后重新演练。",
        ),
        "en-US": (
            "Initialize disk partitions",
            "Target disk partition initialization failed.",
            "Resolve the partition error in the report and rerun the test run.",
        ),
    },
    "Sync.GetFSBSKey": {
        "zh-CN": (
            "获取块复制传输密钥",
            "获取块复制传输密钥失败。",
            "检查数据同步密钥相关错误；必要时改用文件复制或联系阿里云技术支持。",
        ),
        "en-US": (
            "Obtain the block-copy transfer key",
            "The block-copy transfer key could not be obtained.",
            "Review the data-sync key error; use file copy when appropriate or contact Alibaba Cloud support.",
        ),
    },
    "Sync.FSBSyncHeader": {
        "zh-CN": (
            "同步磁盘分区头",
            "同步磁盘分区头失败。",
            "根据演练报告中的分区头同步错误处理后重新演练。",
        ),
        "en-US": (
            "Synchronize disk partition headers",
            "Disk partition header synchronization failed.",
            "Resolve the partition-header error in the report and rerun the test run.",
        ),
    },
    "Sync.CreateSnapshot": {
        "zh-CN": (
            "创建分区快照",
            "创建分区快照失败。",
            "根据演练报告中的快照错误处理后重新演练。",
        ),
        "en-US": (
            "Create partition snapshots",
            "Partition snapshot creation failed.",
            "Resolve the snapshot error in the report and rerun the test run.",
        ),
    },
    "Sync.FSBSyncDiskPart": {
        "zh-CN": (
            "块复制测试",
            "块复制同步分区失败。",
            "根据演练报告中的块复制错误处理后重新演练。",
        ),
        "en-US": (
            "Block-copy test",
            "Block-copy partition synchronization failed.",
            "Resolve the block-copy error in the report and rerun the test run.",
        ),
    },
    "Sync.RsyncDiskPart": {
        "zh-CN": (
            "文件复制测试",
            "文件复制同步分区失败。",
            "根据演练报告中的文件复制错误处理后重新演练。",
        ),
        "en-US": (
            "File-copy test",
            "File-copy partition synchronization failed.",
            "Resolve the file-copy error in the report and rerun the test run.",
        ),
    },
    "Sync.DoNetPerf": {
        "zh-CN": (
            "网络性能测试",
            "网络性能测试工具执行失败。",
            "请根据当前带宽和数据量自行评估迁移时间与传输速度。",
        ),
        "en-US": (
            "Network performance test",
            "The network performance test tool failed.",
            "Estimate migration duration and transfer speed from the available bandwidth and data volume.",
        ),
    },
    "Sync.DoDiskPerf": {
        "zh-CN": (
            "磁盘 IO 性能测试",
            "磁盘 IO 性能测试工具执行失败。",
            "保留演练报告详情并联系阿里云技术支持。",
        ),
        "en-US": (
            "Disk I/O performance test",
            "The disk I/O performance test tool failed.",
            "Keep the report details and contact Alibaba Cloud support.",
        ),
    },
}


def _normalized_test_run_result(report: Dict[str, Any]) -> str:
    return str(report.get("TestResult", "") or "").strip().casefold()


def _test_run_report_result_kind(report: Dict[str, Any]) -> str:
    result = _normalized_test_run_result(report)
    if result in _TEST_RUN_WARNING_RESULTS:
        return "passed_with_warnings"
    if result in _TEST_RUN_NORMAL_RESULTS:
        return "passed"
    if result in _TEST_RUN_CRITICAL_RESULTS:
        return "failed"
    return "incomplete_evidence"


def _extract_test_run_item_reason(item: Dict[str, Any]) -> str:
    for field in ("ErrorMsg", "ItemInfo"):
        value = item.get(field)
        if isinstance(value, dict):
            payload = value
        else:
            text = str(value or "").strip()
            if not text:
                continue
            try:
                payload = json.loads(text)
            except json.JSONDecodeError:
                return text[:500]
        if isinstance(payload, dict):
            for key in (
                "error_msg",
                "errorMsg",
                "message",
                "reason",
                "detail",
            ):
                text = str(payload.get(key) or "").strip()
                if text:
                    return text[:500]
    return ""


def _resolve_test_run_item_guidance(
    test_item: str,
    report_reason: str,
    language: str,
) -> Tuple[str, str, str]:
    guidance = _TEST_RUN_ITEM_GUIDANCE.get(test_item, {}).get(language)
    report_reason = str(report_reason or "").strip()
    if guidance:
        display_name, official_reason, suggestion = guidance
        if report_reason and report_reason.casefold() not in official_reason.casefold():
            reason = (
                f"{official_reason} 报告详情：{report_reason}"
                if language == "zh-CN" else
                f"{official_reason} Report details: {report_reason}"
            )
        else:
            reason = official_reason
        return display_name, reason, suggestion
    if language == "zh-CN":
        return (
            test_item or "未知演练项",
            report_reason or "演练报告未提供明确失败原因。",
            "根据演练报告详情处理；必要时联系阿里云技术支持。",
        )
    return (
        test_item or "Unknown test item",
        report_reason or "The report did not provide a specific failure reason.",
        "Follow the report details or contact Alibaba Cloud support.",
    )


def _summarize_one_test_run_report(report: Dict[str, Any]) -> Dict[str, Any]:
    items = report.get("ReportItems")
    items = items if isinstance(items, list) else []
    buckets = {"normal": 0, "warn": 0, "critical": 0, "unset": 0}
    other_statuses: Dict[str, int] = {}
    evidence_items = []
    for item in items:
        if not isinstance(item, dict):
            continue
        raw_status = str(item.get("Status", "") or "").strip().casefold()
        status = raw_status or "unset"
        if status in buckets:
            buckets[status] += 1
        else:
            other_statuses[status] = other_statuses.get(status, 0) + 1
        if status in {"warn", "critical"}:
            evidence_items.append({
                "TestItem": str(item.get("TestItem", "") or ""),
                "Status": status,
                "Summary": _extract_test_run_item_reason(item),
            })

    result_kind = _test_run_report_result_kind(report)
    if not items and not _normalized_test_run_result(report):
        result_kind = "not_run"
    return {
        "available": True,
        "test_run_id": str(report.get("TestRunId", "") or ""),
        "report_result": _normalized_test_run_result(report),
        "process_status": str(report.get("ProcessStatus", "") or ""),
        "result": result_kind,
        "total": len(items),
        "counts": {
            **buckets,
            "other": sum(other_statuses.values()),
        },
        "other_statuses": other_statuses,
        "warning_or_critical_items": evidence_items,
    }


def _test_run_report_proves_pass(report: Dict[str, Any]) -> bool:
    """Treat normal and warn reports as pass evidence; critical is failure."""
    return _test_run_report_result_kind(report) in {
        "passed",
        "passed_with_warnings",
    }


def query_test_run_reports(
    job_id: str,
    test_run_id: Optional[str] = None,
    page_number: int = 1,
    page_size: int = 10,
    region_id: Optional[str] = None,
) -> dict:
    """
    查询迁移任务的演练结果报告。

    参数说明:
        job_id: 迁移任务 ID（必填）
        test_run_id: 演练 ID（可选，不提供则查询该任务的所有演练记录）
        page_number: 页码，默认 1
        page_size: 每页大小，默认 10
        region_id: 目标地域 ID；省略时仅允许从 Migration Registry 精确解析

    返回:
        包含演练报告列表，每个报告包含测试项详情、状态、错误信息等
    """
    region_id = registry_bridge._resolve_job_region(job_id, region_id)
    client = credential_ops._get_roa_client()
    params: Dict[str, Any] = {
        "jobId": job_id,
        "regionId": region_id,
        "pageNumber": page_number,
        "pageSize": page_size,
    }
    if test_run_id:
        params["testRunId"] = test_run_id

    data = client.call_api("describeTestRunReports", params)
    replication_parameters: Dict[str, Any] = {}
    job_config_error = ""
    job_status = ""
    try:
        job = _find_replication_job(client, job_id, region_id)
        job_status = str(job.get("status", "") or "")
        replication_parameters = _parse_json_object(
            job.get("replicationParameters")
        )
    except Exception as exc:
        job_config_error = str(exc)
        runtime_logging.log.warning(
            "[query_test_run_reports] 未能读取任务配置，性能时长估算将标记不完整: %s",
            exc,
        )

    result = {
        "TotalCount": data.get("totalCount", 0),
        "PageNumber": data.get("pageNumber", 1),
        "PageSize": data.get("pageSize", 10),
        "RequestId": data.get("requestId", ""),
        "TestRunReports": [],
    }

    reports = data.get("testRunReports", [])
    for report in reports:
        report_info = {
            "TestRunId": report.get("testRunId", ""),
            "JobId": report.get("jobId", ""),
            "SourceId": report.get("sourceId", ""),
            "StartTime": report.get("startTime", ""),
            "EndTime": report.get("endTime", ""),
            "ProcessStatus": report.get("processStatus", ""),
            "ProcessBizStatus": report.get("processBizStatus", ""),
            "TestResult": report.get("testResult", ""),
            "ReportItems": [],
        }
        report_info["DisplayTimes"] = display_helpers._format_display_times(
            report_info,
            ("StartTime", "EndTime"),
        )
        for item in (report.get("details") or []):
            report_info["ReportItems"].append({
                "TestItem": item.get("testItem", ""),
                "Status": item.get("status", ""),
                "ItemInfo": item.get("itemInfo", ""),
                "ErrorMsg": item.get("errorMsg", ""),
            })
        performance = _build_test_run_performance_analysis(
            report_info,
            replication_parameters,
        )
        if job_config_error and performance.get("available"):
            performance["available"] = False
            performance["unavailable_reason"] = (
                "无法读取迁移任务压缩参数，禁止假设压缩状态: "
                + job_config_error
            )
            performance["estimate"] = {}
            performance["cost_estimate_inputs"] = {}
        report_evidence = _summarize_one_test_run_report(report_info)
        performance["test_run_outcome"] = report_evidence["result"]
        performance["test_run_report_result"] = report_evidence[
            "report_result"
        ]
        performance["warning_or_critical_items"] = list(
            report_evidence["warning_or_critical_items"]
        )
        report_info["PerformanceAnalysis"] = performance
        result["TestRunReports"].append(report_info)

    if result["TestRunReports"]:
        latest_report = max(
            result["TestRunReports"],
            key=lambda report: (
                str(report.get("EndTime", "")),
                str(report.get("StartTime", "")),
                str(report.get("TestRunId", "")),
            ),
        )
        latest_performance = latest_report["PerformanceAnalysis"]
        registry_fields: Dict[str, Any] = {
            "source_id": latest_report["SourceId"],
            "job_id": job_id,
            "region_id": region_id,
            "test_run_performance": latest_performance,
        }
        report_result_passes = _test_run_report_proves_pass(latest_report)
        report_proves_pass = (
            report_result_passes
            and job_status == "Ready"
        )
        if report_proves_pass:
            # Ready plus a normal or warn report is authoritative.
            # Persist the Stage 3 -> Stage 4 boundary in the same Registry write
            # so the next start_job estimate cannot use stale Stage 3 state.
            registry_fields["workflow_event"] = "test_passed"
        registry = registry_bridge._sync_migration_registry(
            **registry_fields,
        )
        latest_report["Registry"] = registry
        result["LatestPerformanceAnalysis"] = latest_performance
        result["Registry"] = registry
        workflow_stage = registry.get("workflow_stage")
        if report_proves_pass or (
            report_result_passes
            and isinstance(workflow_stage, int)
            and workflow_stage > 4
        ):
            result["workflow_stage"] = workflow_stage
            result["checkpoint_required"] = False
            if not isinstance(workflow_stage, int) or workflow_stage <= 4:
                result["WorkflowProgress"] = registry_bridge._derive_workflow_progress(
                    "TestSucceed"
                )
                result["next_operation"] = "present_test_run_result"
                result["next_allowed_operations"] = [
                    "present_test_run_result"
                ]
            else:
                # The report is historical evidence only. The Registry is the
                # durable workflow authority, so do not describe a Stage 5/7
                # record as waiting to present the Stage 3 test result.
                result["workflow_transition"] = "preserved_current_stage"
                result["next_operation"] = "continue_current_stage"
                result["next_allowed_operations"] = [
                    "continue_current_stage"
                ]

    return result


def query_job(
    job_id: str,
    region_id: Optional[str] = None,
    detail_level: str = "full",
    *,
    sync_registry: bool = True,
) -> dict:
    """
    查询单个迁移任务的详细信息。
    返回包含任务的所有配置、状态、进度、磁盘、网络等完整信息。

    region_id 省略时，仅按 job_id 从 Migration Registry 精确解析目标地域；
    解析不到时在调用 API 前失败，禁止回退默认地域或根据任务 ID 前缀推断。

    通用任务状态使用 describeReplicationJobs 查询。仅当列表状态表明正式迁移
    处于 Running 或 Waiting 时，才调用 describeReplicationJobDetails 取得
    progressInfo.sync 进度证据；迁移演练阶段不查询该详情接口。
    """
    if detail_level not in {"full", "monitor"}:
        raise ValueError("detail_level 必须是 full 或 monitor。")
    region_id = registry_bridge._resolve_job_region(job_id, region_id)
    runtime_logging.log.debug(f"[query_job] 查询迁移任务详情, job_id={job_id}, region={region_id}")
    client = credential_ops._get_roa_client()
    j = _find_replication_job(client, job_id, region_id)
    j = _load_formal_sync_progress_details(
        client,
        j,
        job_id,
        region_id,
    )

    status = j.get("status", "")
    status_info = j.get("statusInfo", "")
    progress_info = _parse_json_object(j.get("progressInfo"))
    sync_progress = _build_sync_progress_evidence(progress_info)
    runtime_logging.log.debug(f"[query_job] 查询成功, job_id={job_id}, status={status}, progress={j.get('progress', 0)}%")

    result = {
        "JobId": j.get("jobId", ""),
        "Name": j.get("name", ""),
        "Description": j.get("description", ""),
        "Status": status,
        "StatusDescription": _STATUS_DESCRIPTIONS.get(status, status),
        "BusinessStatus": j.get("businessStatus", ""),
        "Progress": j.get("progress", 0),
        "ErrorCode": j.get("errorCode", ""),
        "StatusInfo": status_info,

        "RegionId": j.get("regionId", "") or region_id,
        "CreationTime": j.get("creationTime", ""),
        "StartTime": j.get("startTime", ""),
        "EndTime": j.get("endTime", ""),
        "ScheduledStartTime": j.get("scheduledStartTime", ""),
        "ValidTime": j.get("validTime", ""),

        "SourceId": j.get("sourceId", ""),
        "TargetType": j.get("targetType", ""),
        "InstanceId": j.get("instanceId", ""),
        "ImageId": j.get("imageId", ""),
        "ImageName": j.get("imageName", ""),

        "RunOnce": j.get("runOnce", True),
        "Frequency": j.get("frequency", 0),
        "MaxNumberOfImageToKeep": j.get("maxNumberOfImageToKeep", 1),

        "SystemDiskSize": j.get("systemDiskSize", 0),
        "SystemDisk": {},
        "SystemDiskParts": [],
        "DataDisks": [],

        "NetMode": j.get("netMode", 0),
        "VpcId": j.get("vpcId", ""),
        "VSwitchId": j.get("vswitchId", ""),

        "InstanceType": j.get("instanceType", ""),
        "InstanceRamRole": j.get("instanceRamRole", ""),
        "TransitionInstanceId": j.get("transitionInstanceId", ""),

        "LaunchTemplateId": j.get("launchTemplateId", ""),
        "LaunchTemplateVersion": j.get("launchTemplateVersion", ""),

        "ContainerNamespace": j.get("containerNamespace", ""),
        "ContainerRepository": j.get("containerRepository", ""),
        "ContainerTag": j.get("containerTag", ""),

        "LicenseType": j.get("licenseType", ""),
        "ReplicationParameters": j.get("replicationParameters", ""),
        "ProgressInfo": progress_info,
        "SyncProgress": sync_progress,

        "ReplicationJobRuns": [],
    }
    result["DisplayTimes"] = display_helpers._format_display_times(
        result,
        (
            "CreationTime",
            "StartTime",
            "EndTime",
            "ScheduledStartTime",
            "ValidTime",
        ),
    )

    # 解析系统盘分区信息（旧格式）
    for part in (j.get("systemDiskParts") or []):
        result["SystemDiskParts"].append({
            "SizeBytes": part.get("sizeBytes", 0),
            "Block": part.get("block", False),
            "Device": part.get("device", ""),
        })

    # 解析 disks 结构
    disks = j.get("disks")
    if disks:
        system_disk = disks.get("system")
        if system_disk:
            result["SystemDisk"] = {
                "Size": system_disk.get("size", 0),
                "DiskId": system_disk.get("diskId", ""),
                "LVM": system_disk.get("lvm", False),
                "Parts": [],
            }
            for part in (system_disk.get("parts") or []):
                result["SystemDisk"]["Parts"].append({
                    "Path": part.get("path", ""),
                    "SizeBytes": part.get("sizeBytes", 0),
                    "Block": part.get("block", False),
                })
        for idx, dd in enumerate(disks.get("data") or [], start=1):
            disk_info = {
                "Index": idx,
                "Size": dd.get("size", 0),
                "DiskId": dd.get("diskId", ""),
                "LVM": dd.get("lvm", False),
                "Parts": [],
            }
            for part in (dd.get("parts") or []):
                disk_info["Parts"].append({
                    "Path": part.get("path", ""),
                    "SizeBytes": part.get("sizeBytes", 0),
                    "Block": part.get("block", False),
                })
            result["DataDisks"].append(disk_info)
    elif j.get("dataDisks"):
        for dd in j["dataDisks"]:
            disk_info = {
                "Index": dd.get("index", 0),
                "Size": dd.get("size", 0),
                "Parts": [],
            }
            for part in (dd.get("parts") or []):
                disk_info["Parts"].append({
                    "SizeBytes": part.get("sizeBytes", 0),
                    "Block": part.get("block", False),
                    "Device": part.get("device", ""),
                })
            result["DataDisks"].append(disk_info)

    # 解析任务运行记录
    for run in (j.get("replicationJobRuns") or []):
        result["ReplicationJobRuns"].append({
            "Type": run.get("type", ""),
            "EndTime": run.get("endTime", ""),
            "DisplayEndTime": format_timestamp_for_display(
                run.get("endTime", "")
            ),
        })

    result["WorkflowProgress"] = registry_bridge._derive_workflow_progress(
        status, result["BusinessStatus"]
    )
    retained_error_code = ""
    if isinstance(status_info, str) and status_info.strip():
        try:
            parsed_status_info = json.loads(status_info)
        except json.JSONDecodeError:
            parsed_status_info = None
        if isinstance(parsed_status_info, dict):
            retained_error_code = str(
                parsed_status_info.get("error_code")
                or parsed_status_info.get("errorCode")
                or ""
            ).strip()
    if status == "Running" and not result["ErrorCode"] and retained_error_code:
        result["ClientRecoveryAssessment"] = {
            "status": "client_diagnosis_required",
            "retained_error_code": retained_error_code,
            "can_claim_healthy": False,
            "required_operation": "diagnose_client_logs",
            "reason": (
                "云端任务已恢复 Running，但 StatusInfo 仍保留客户端错误；"
                "必须结合当前任务客户端日志确认故障后活动，不能仅凭 Running 声称无异常。"
            ),
        }
    # Internal historical queries must not rewrite an already completed record.
    if sync_registry:
        result["Registry"] = registry_bridge._sync_registry_from_job(result)
    else:
        result["Registry"] = {"status": "not_modified"}
    syncing = status == "Running" and result["BusinessStatus"] == "Syncing"
    if result["Registry"].get("moving_sync_total"):
        sync_progress["total_reliable"] = False
    if not syncing or sync_progress["total_reliable"] is False:
        sync_progress.update(remaining_bytes=None, estimated_remaining_seconds=None)
    if detail_level == "monitor":
        test_run_remaining = (
            display_helpers._estimate_test_run_remaining_minutes(result.get("StartTime"))
            if status == "TestRunning"
            else None
        )
        return {
            key: result.get(key)
            for key in (
                "JobId",
                "Status",
                "StatusDescription",
                "BusinessStatus",
                "Progress",
                "ErrorCode",
                "StatusInfo",
                "RegionId",
                "SourceId",
                "ImageId",
                "StartTime",
                "EndTime",
                "DisplayTimes",
                "WorkflowProgress",
                "ClientRecoveryAssessment",
                "SyncProgress",
                "Registry",
            )
        } | {
            "DetailLevel": "monitor",
            "ElapsedTimeEvidence": {
                "available": sync_progress.get("elapsed_seconds") is not None,
                "value": sync_progress.get("elapsed_seconds"),
                "unit": "seconds",
                "source": sync_progress.get("source"),
                "reason": (
                    "DescribeReplicationJobDetails progressInfo.sync.time"
                    if sync_progress.get("elapsed_seconds") is not None else
                    "DescribeReplicationJobDetails 未提供有效 sync.time。"
                ),
            },
            "RemainingTimeEstimate": {
                "available": (
                    test_run_remaining is not None
                    or sync_progress.get("estimated_remaining_seconds") is not None
                ),
                "value": (
                    test_run_remaining
                    if test_run_remaining is not None else
                    sync_progress.get("estimated_remaining_seconds")
                ),
                "unit": (
                    "minutes"
                    if test_run_remaining is not None else
                    "seconds"
                    if sync_progress.get("estimated_remaining_seconds") is not None else
                    ""
                ),
                "source": (
                    "test_run_fixed_five_minute_window"
                    if test_run_remaining is not None else
                    sync_progress.get("source")
                    if sync_progress.get("estimated_remaining_seconds") is not None else
                    "unavailable"
                ),
                "reason": (
                    "迁移演练按固定 5 分钟展示窗口减去已运行整分钟估算，"
                    "最少显示 1 分钟；该值不是 SMC API 承诺。"
                    if test_run_remaining is not None else
                    "按 DescribeReplicationJobDetails 的 "
                    "(sync.total - sync.size) / sync.speed 计算。"
                    if sync_progress.get("estimated_remaining_seconds") is not None else
                    "同步总量不可信，暂无法估算当前同步阶段的剩余时间。"
                    if syncing and sync_progress["total_reliable"] is False else
                    "DescribeReplicationJobDetails 未提供计算剩余同步时间所需的"
                    "有效 sync.size、sync.total 和 sync.speed。"
                ),
            },
            "CurrentSpeedEvidence": {
                "available": sync_progress.get("speed_bytes_per_second") is not None,
                "value": sync_progress.get("speed_bytes_per_second"),
                "unit": "bytes_per_second",
                "source": sync_progress.get("source"),
                "reason": (
                    "DescribeReplicationJobDetails progressInfo.sync.speed"
                    if sync_progress.get("speed_bytes_per_second") is not None else
                    "DescribeReplicationJobDetails 未提供有效 sync.speed。"
                ),
            },
        }
    return result


def _query_monitor_test_run_summary(
    job_id: str,
    region_id: str,
) -> Dict[str, Any]:
    try:
        reports_result = query_test_run_reports(
            job_id,
            region_id=region_id,
        )
    except Exception:
        return {
            "available": False,
            "passed": False,
            "registry_synced": False,
            "unavailable_reason": "test_run_report_query_failed",
        }
    reports = reports_result.get("TestRunReports")
    reports = reports if isinstance(reports, list) else []
    latest = (
        max(
            reports,
            key=lambda report: (
                str(report.get("EndTime", "")),
                str(report.get("StartTime", "")),
                str(report.get("TestRunId", "")),
            ),
        )
        if reports
        else {}
    )
    registry = reports_result.get("Registry")
    registry_synced = (
        isinstance(registry, dict) and registry.get("status") == "synced"
    )
    performance = reports_result.get("LatestPerformanceAnalysis")
    performance = performance if isinstance(performance, dict) else {}
    evidence = (
        _summarize_one_test_run_report(latest)
        if latest else {
            "available": False,
            "result": "not_run",
            "warning_or_critical_items": [],
        }
    )
    return {
        "available": bool(reports),
        "passed": bool(latest) and _test_run_report_proves_pass(latest),
        "critical": evidence.get("result") == "failed",
        "outcome": evidence.get("result", "not_run"),
        "evidence": evidence,
        "registry_synced": registry_synced,
        "performance": performance,
        "unavailable_reason": (
            "" if reports else "test_run_report_not_available"
        ),
    }


def _test_run_evidence_from_performance(
    performance: Dict[str, Any],
) -> Dict[str, Any]:
    outcome = str(performance.get("test_run_outcome", "") or "")
    report_result = str(
        performance.get("test_run_report_result", "") or ""
    )
    items = performance.get("warning_or_critical_items")
    items = items if isinstance(items, list) else []
    return {
        "available": bool(outcome),
        "result": outcome or "incomplete_evidence",
        "report_result": report_result,
        "warning_or_critical_items": items,
    }


def _job_list_error(error_code: str, language: str) -> Dict[str, Any]:
    """Return no partial rows when a bounded list cannot be trusted."""
    if error_code == "INVALID_PAGE_SIZE":
        message = ("每页任务数 page_size 必须是 1 到 50 的整数。"
                   if language == "zh-CN" else
                   "page_size must be an integer from 1 to 50.")
    elif error_code == "INVALID_JOB_STATUS":
        supported = ", ".join(JOB_STATUSES)
        message = (
            f"任务状态 status 无效。请使用以下状态之一：{supported}；不筛选状态时请省略 status。未执行云端查询。"
            if language == "zh-CN" else
            f"Invalid job status. Use one of: {supported}; omit status to include all states. No cloud query was performed."
        )
    else:
        message = (
            "未能确认迁移任务列表的范围和完整性，未展示部分结果，也不能据此判断没有任务。请稍后重新查询，或提供明确的任务 ID 查询单个任务。"
            if language == "zh-CN" else
            "The migration job list scope and completeness could not be verified. "
            "Partial results are withheld; this does not mean there are no jobs. "
            "Try again later or provide an exact job ID for a single-job query."
        )
    return {
        "status": "error", "error_code": error_code, "message": message,
        "retryable": error_code == "JOB_LIST_INCOMPLETE",
        "assistant_turn_terminal": True,
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
        "next_operation": "wait_for_user_request",
        "next_step": {"kind": "user_input", "name": "job_list_not_delivered",
                      "required_input": {}, "reason_code": error_code},
        "message_contract": migration_common._terminal_message_contract("list_jobs.message"),
    }


def _collect_scoped_jobs(client: Any, region_id: str, source_id: Optional[str],
                         status: Optional[str], page_size: int) -> Optional[list]:
    """Read bounded region pages and filter locally; ROA ignores scalar sourceId."""
    result = []
    seen = set()
    expected_total = None
    for page in range(1, 101):
        data = client.call_api("describeReplicationJobs", {
            "regionId": region_id, "pageSize": page_size, "pageNumber": page,
        })
        if not isinstance(data, dict):
            return None
        jobs = data.get("replicationJobs")
        total = data.get("totalCount")
        if "pageNumber" in data and (
            type(data["pageNumber"]) is not int or data["pageNumber"] != page
        ):
            return None
        if not isinstance(jobs, list) or len(jobs) > page_size:
            return None
        if total is not None:
            if type(total) is not int or total < 0:
                return None
            if expected_total is not None and total != expected_total:
                return None
            expected_total = total
        for job in jobs:
            if not isinstance(job, dict):
                return None
            job_id = job.get("jobId")
            if (not isinstance(job_id, str) or not job_id or job_id in seen
                    or job.get("regionId") != region_id
                    or not isinstance(job.get("sourceId"), str)
                    or not job["sourceId"]
                    or (status and not job.get("status"))):
                return None
            seen.add(job_id)
            if source_id and job["sourceId"] != source_id:
                continue
            if status and job.get("status") != status:
                continue
            result.append(job)
        if expected_total is not None:
            if len(seen) > expected_total:
                return None
            if len(seen) == expected_total:
                return result
            if not jobs:
                return None
        elif len(jobs) < page_size:
            return result
    return None


def list_jobs(region_id: Optional[str] = None,
              source_id: Optional[str] = None,
              status: Optional[str] = None,
              page_size: int = 50,
              locked_language: Optional[str] = None) -> Any:
    """
    查询迁移任务列表。

    参数:
        region_id: 精确目标地域 ID（必填）
        source_id: 迁移源 ID（可选），在代码内筛选，只返回该迁移源的任务
        status: 任务状态过滤（可选），使用 JOB_STATUSES；Running 为正式迁移，TestRunning 为演练
        page_size: 每次 API 请求的页大小（1–50），默认 50；最多读取 100 页

    返回:
        迁移任务列表，每个任务包含 JobId、Name、Status、Progress、SourceId 等信息

    使用建议:
        - 当查询特定迁移源的任务时，务必传入 source_id 参数
        - 全量查询仅在用户明确要求"所有任务"时使用
    """
    if not isinstance(region_id, str) or not region_id.strip():
        return {
            "status": "missing_information",
            "error_code": "REGION_ID_REQUIRED",
            "message": "查询迁移任务前必须提供已确认的精确目标地域 region_id。",
            "required_input": {
                "region_id": "已确认的 SMC 迁移任务目标地域 ID",
            },
            "next_operation": "collect_missing_information",
            "next_allowed_operations": [],
            "next_step": {
                "kind": "user_input",
                "name": "collect_region_id",
                "required_input": {
                    "region_id": "string",
                },
                "reason_code": "REGION_ID_REQUIRED",
            },
        }
    language = migration_common._validate_monitor_language(locked_language or "zh-CN")
    if type(page_size) is not int or not 1 <= page_size <= 50:
        return _job_list_error("INVALID_PAGE_SIZE", language)
    if status is not None and (
        not isinstance(status, str) or (status != "" and status not in JOB_STATUSES)
    ):
        return _job_list_error("INVALID_JOB_STATUS", language)
    client = credential_ops._get_roa_client()
    jobs = _collect_scoped_jobs(client, region_id, source_id, status, page_size)
    if jobs is None:
        return _job_list_error("JOB_LIST_INCOMPLETE", language)

    result = []
    for j in jobs:
        result.append({
            "JobId": j.get("jobId", ""),
            "Name": j.get("name", ""),
            "Status": j.get("status", ""),
            "Progress": j.get("progress", 0),
            "SourceId": j.get("sourceId", ""),
            "TargetType": j.get("targetType", ""),
            "ImageId": j.get("imageId", ""),
            "RegionId": j.get("regionId", ""),
        })
    if locked_language is None:
        return result
    language = migration_common._validate_monitor_language(locked_language)
    return {
        "status": "success",
        "jobs": result,
        "count": len(result),
        "region_id": region_id,
        "message": job_views._render_job_list_message(
            result,
            region_id=region_id,
            language=language,
        ),
        "assistant_turn_terminal": True,
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
        "next_operation": "wait_for_user_request",
        "next_step": {
            "kind": "complete",
            "name": "job_list_delivered",
            "required_input": {},
            "reason_code": "JOB_LIST_DELIVERED",
        },
        "message_contract": {
            "render": "verbatim_terminal",
            "allow_prefix": False,
            "allow_suffix": False,
            "source_field": "message",
            "authority": "list_jobs.message",
        },
    }
