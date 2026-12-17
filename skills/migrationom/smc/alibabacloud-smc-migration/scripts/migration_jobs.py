"""Migration jobs: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import json
import hashlib
from datetime import datetime, timezone
from typing import Optional, Dict, Any, List
import runtime_logging
import credential_ops
import job_queries
import registry_bridge
import migration_common
import entry_views
import source_api
import migration_policy
import monitor_planning
import mutation_receipts
import migration_monitor
import migration_costs
from cost_confirmation import validate_cost_confirmation


def create_job(
    source_id: str,
    region_id: str,
    image_name: Optional[str] = None,
    system_disk_size: Optional[int] = None,
    system_disk_part: Optional[list] = None,
    data_disks: Optional[list] = None,
    auto_fill_data_disks: bool = True,
    net_mode: int = 0,
    vpc_id: Optional[str] = None,
    vswitch_id: Optional[str] = None,
    run_once: bool = True,
    instance_type: Optional[str] = None,
    description: Optional[str] = None,
    job_name: Optional[str] = None,
    license_type: str = "",
    scheduled_start_time: Optional[str] = None,
    frequency: int = 0,
    max_number_of_image_to_keep: int = 1,
    replication_parameters: Optional[dict] = None,
    launch_template_id: Optional[str] = None,
    launch_template_version: Optional[str] = None,
    instance_ram_role: Optional[str] = None,
    test_only: bool = False,
    test_run: str = "only_test",
    actual_system_used_gb: Optional[int] = None,
    actual_data_used_gb: Optional[dict] = None,
    target_type: str = "Image",
    registry_record_id: str = "",
    cost_confirmation_fingerprint: str = "",
    shrink_plan_fingerprint: str = "",
    confirmation_text: str = "",
    locked_language: str = "",
    trusted_runtime_identity: str = "",
    monitoring_mode: str = "auto",
    user_interval_seconds: Optional[int] = None,
) -> dict:
    """
    为指定迁移源创建迁移任务。

    本 Skill 固定生成 ECS 镜像(target_type=Image),不支持 TargetInstance / ContainerImage
    模式(TargetInstance 会抹掉目标实例数据,风险极高)。如需这些高危目标类型,请直接在 SMC
    控制台手动配置:https://smcnext.console.aliyun.com

    参数说明:
        source_id: 迁移源 ID（必填）
        region_id: 目标地域（必填）
        target_type: 兼容字段，仅允许 "Image"；建议调用方省略
        image_name: 目标镜像名称（不填则自动生成 smc-<源端名>-<时间戳>）
        system_disk_size: 系统盘大小(GB)，默认等于源端磁盘大小
        system_disk_part: 系统盘分区配置，自动从源端填充；也可手动指定如 [{"size": 40, "block": True}]
        data_disks: 数据盘配置列表，如 [{"Index": 1, "Size": 100}]
        auto_fill_data_disks: 是否根据迁移源自动填充数据盘配置，默认 True
        net_mode: 传输模式，0=公网(默认)，2=内网VPC
        vpc_id: 内网迁移时的 VPC ID
        vswitch_id: 内网迁移时的 VSwitch ID（NetMode=2时必填）
        run_once: 是否一次性迁移，True=仅全量(默认)，False=支持增量
        instance_type: 中转实例规格，如 ecs.c6.large
        description: 任务描述，2-128字符
        job_name: 任务名称，2-128字符
        license_type: 许可证类型，""=阿里云许可证(默认)，BYOL=自带许可
        scheduled_start_time: 计划开始时间，格式 "2026-03-15T10:00:00Z"
        frequency: 增量同步频率(小时)，仅 run_once=False 时有效，范围1-168
        max_number_of_image_to_keep: 保留的最大镜像数，范围1-10，默认1
        replication_parameters: 复制驱动器参数，如 {"bandwidth_limit":0,"compress_level":1,"checksum":true}
        launch_template_id: 实例启动模板 ID
        launch_template_version: 实例启动模板版本
        instance_ram_role: 中转实例 RAM 角色名称
        test_run: 演练模式（默认 "only_test"，演练为必选流程）:
            "only_test" — 安全默认值；仅演练，通过后需用户确认并调用 start_job
            "auto_running" — 仅在用户明确要求直接迁移且全部硬门禁通过时显式使用；
                             演练通过后自动进入正式迁移
        test_only: 向后兼容，True 等价于 test_run="only_test"
        actual_system_used_gb: 系统盘实际已用数据量(GB)，由 AI Agent 通过受控的
            analyze_source 命令获取。提供后缩容校验将使用此值而非 API 返回的分区
            SizeBytes（分区容量）。
        actual_data_used_gb: 各数据盘实际已用数据量，格式为 {disk_index: used_gb}，
            如 {1: 35, 2: 60}。
        注意: replication_parameters 会自动注入以下默认值（用户传入的同名键会覆盖默认值）:
            compress_level=7（压缩等级）, image_check=true（镜像检测）,
            upload_logs_enable=true（诊断日志上报）
    """
    if target_type != "Image":
        raise ValueError(
            "create_job 仅支持 target_type=Image；禁止 TargetInstance / ContainerImage"
        )
    effective_test_run = migration_policy._resolve_test_run_mode(test_run, test_only)
    migration_common._validate_monitor_interval(user_interval_seconds)
    if effective_test_run == "auto_running" and not registry_record_id:
        raise ValueError(
            "FORMAL_MIGRATION_AUTHORIZATION_REQUIRED: auto_running 必须绑定"
            "现有 Migration Registry Stage 2 费用门禁及专用用户授权。"
        )
    if confirmation_text:
        validate_cost_confirmation(
            confirmation_text, purpose="create_job",
            auto_running=effective_test_run == "auto_running",
        )
    migration_policy._validate_network_parameters(net_mode, vpc_id, vswitch_id)
    resolved_monitoring_mode = monitor_planning._resolve_guided_monitoring_mode(
        bool(registry_record_id),
        locked_language,
        trusted_runtime_identity,
        monitoring_mode,
    )

    runtime_logging.log.info(f"[create_job] 创建迁移任务, source_id={source_id}, region={region_id}, target_type=Image")

    # 获取迁移源详情用于计算默认值
    source = source_api.get_source_detail(source_id)
    runtime_logging.log.debug(f"[create_job] 迁移源详情: name={source.get('Name')}, platform={source.get('Platform')}")

    if registry_record_id and data_disks is not None:
        import registry_service

        pending_gate = registry_service.registry_load(registry_record_id).get(
            "cost_gate", {}
        )
        pending_parameters = (
            pending_gate.get("parameters", {})
            if isinstance(pending_gate, dict)
            else {}
        )
        expected_indexes = pending_parameters.get("data_disk_indexes")
        if isinstance(expected_indexes, list):
            requested_indexes = [
                disk.get("Index", position)
                for position, disk in enumerate(data_disks, start=1)
                if isinstance(disk, dict)
            ]
            if requested_indexes != expected_indexes:
                raise ValueError(
                    "COST_CONFIRMATION_MISMATCH: 数据盘 Index 已在估算后变化；"
                    "请重新执行 estimate_cost。"
                )

    if (
        actual_data_used_gb is not None
        and not isinstance(actual_data_used_gb, (dict, list))
        and not (source.get("DataDisks") or [])
    ):
        runtime_logging.log.warning(
            "[create_job] 源端没有数据盘，已忽略非结构化 actual_data_used_gb；"
            "该值不会被解释为系统盘或数据盘用量。"
        )
        actual_data_used_gb = {}

    # 系统盘大小：默认等于源端磁盘大小
    if system_disk_size is None:
        system_disk_size = source.get("SystemDiskSize", 20)

    # 缩容参数优先使用调用方显式值；缺失时自动复用同一 source_id 最近一次受控分析。
    persisted_analysis = None
    loaded_persisted_usage = False
    if actual_system_used_gb is None or actual_data_used_gb is None:
        persisted_analysis = registry_bridge._load_persisted_source_analysis(source_id)
        if persisted_analysis:
            if actual_system_used_gb is None:
                actual_system_used_gb = persisted_analysis["actual_system_used_gb"]
                loaded_persisted_usage = True
            if actual_data_used_gb is None:
                actual_data_used_gb = persisted_analysis["actual_data_used_gb"]
                loaded_persisted_usage = True
            runtime_logging.log.info(
                "[create_job] 已从 Migration Registry 复用源端分析结果, "
                f"record_id={persisted_analysis.get('record_id', '')}, "
                f"analyzed_at={persisted_analysis.get('analyzed_at', '')}"
            )
    actual_data_used_gb = registry_bridge._normalize_actual_data_used_gb(actual_data_used_gb)

    assessment_data_disks = data_disks
    if data_disks is None and not auto_fill_data_disks:
        assessment_data_disks = []
    shrink_assessment = migration_policy._evaluate_shrink_plan(
        source=source,
        target_system_disk_gb=system_disk_size,
        target_data_disks=assessment_data_disks,
        actual_system_used_gb=actual_system_used_gb,
        actual_data_used_gb=actual_data_used_gb,
        usage_is_exact=(
            not loaded_persisted_usage
            or bool((persisted_analysis or {}).get("usage_is_exact", True))
        ),
    )
    if shrink_assessment["status"] == "blocked":
        blocked = next(
            row for row in shrink_assessment["disks"] if row["result"] == "blocked"
        )
        raise ValueError(
            f"{blocked['reason_code']}: create_job 最终缩容校验未通过；"
            "请回到 Stage 2 使用返回的最小容量或补齐受控分析。"
        )
    if shrink_assessment["shrink_required"] and effective_test_run != "only_test":
        raise ValueError(
            "SHRINK_REQUIRES_ONLY_TEST: 磁盘缩容必须使用 only_test，"
            "不得授权演练通过后自动正式迁移。"
        )
    computed_shrink_fingerprint = str(shrink_assessment.get("fingerprint") or "")
    if (
        shrink_plan_fingerprint
        and shrink_plan_fingerprint != computed_shrink_fingerprint
    ):
        raise ValueError(
            "SHRINK_PLAN_FINGERPRINT_MISMATCH: 缩容证据或目标容量已变化；"
            "请返回 Stage 2 重新评估费用。"
        )
    if shrink_assessment["shrink_required"] and not computed_shrink_fingerprint:
        raise ValueError("SHRINK_PLAN_FINGERPRINT_MISSING: 缩容评估缺少代码指纹。")
    shrink_plan_fingerprint = computed_shrink_fingerprint
    data_disks = shrink_assessment["data_disks"]
    if shrink_assessment.get("system_disk_part") is not None:
        system_disk_part = shrink_assessment["system_disk_part"]

    # 自动生成镜像名称
    if image_name is None:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M")
        source_name = source.get("Name", "unknown").replace(" ", "-").replace("_", "-")[:20]
        image_name = f"smc-{source_name}-{timestamp}"

    # 自动填充系统盘配置（根据迁移源信息）
    source_system_disk = source.get("SystemDisk", {})
    if source_system_disk and not system_disk_part:
        # 如果迁移源有系统盘分区信息，使用它来填充
        source_system_parts = source_system_disk.get("Parts", [])
        if source_system_parts:
            system_disk_part = []
            # 缩容场景：使用目标磁盘大小-1GB作为分区大小
            is_shrink = system_disk_size < source.get("SystemDiskSize", 20)
            for part in source_system_parts:
                if is_shrink:
                    size_bytes = (system_disk_size - 1) * (1024 ** 3)
                else:
                    size_bytes = part.get("SizeBytes")
                system_disk_part.append({
                    "size_bytes": size_bytes,
                    "block": part.get("CanBlock", True),
                    "path": part.get("Path", ""),
                })

    # 自动填充数据盘配置（根据迁移源信息）
    if auto_fill_data_disks and data_disks is None:
        source_data_disks = source.get("DataDisks", [])
        if source_data_disks:
            data_disks = []
            for idx, disk in enumerate(source_data_disks, start=1):
                # 数据盘大小等于源端磁盘大小，最小20GB
                raw_disk_size = disk.get("Size", 20)
                disk_size = max(raw_disk_size, 20)
                disk_size = min(disk_size, 32768)  # 最大32TB
                # 构建数据盘配置，包含分区信息
                disk_config = {
                    "Index": disk.get("Index", idx),
                    "Size": disk_size,
                }
                # 如果有分区信息，也一并填充
                source_parts = disk.get("Parts", [])
                if source_parts:
                    disk_config["Part"] = []
                    # 缩容场景：使用目标磁盘大小-1GB作为分区大小
                    is_disk_shrink = disk_size < disk.get("Size", 20)
                    for part in source_parts:
                        if is_disk_shrink:
                            part_size_bytes = (disk_size - 1) * (1024 ** 3)
                        else:
                            part_size_bytes = part.get("SizeBytes")
                        disk_config["Part"].append({
                            "size_bytes": part_size_bytes,
                            "block": part.get("CanBlock", True),
                            "path": part.get("Path", ""),
                        })
                data_disks.append(disk_config)

    # 数据盘合法性校验：拦截调用方误把系统根分区塞进 data_disks 的场景
    if data_disks:
        source_data_count = len(source.get("DataDisks") or [])
        if len(data_disks) > source_data_count:
            raise ValueError(
                f"data_disks 数量 ({len(data_disks)}) 超过源端数据盘数量 ({source_data_count})。"
                f"常见错误是把系统盘的分区误打包成额外的数据盘。"
                f"建议: 不传 data_disks 让 auto_fill_data_disks 自动从源端填充, 或仅修改 Size 字段。"
            )
        for dd in data_disks:
            for part in (dd.get("Part") or []):
                path = (part.get("path") or part.get("Path") or "").strip()
                if path == "/":
                    raise ValueError(
                        f"data_disks 中包含路径为 '/' 的分区 (Index={dd.get('Index')})。"
                        f"根分区 '/' 属于系统盘, 应通过 system_disk_part 提交, 不应放在 data_disks。"
                        f"建议: 不传 data_disks 让代码自动从源端 DataDisks 填充。"
                    )

    import registry_service

    required_cost_parameters = {
        "target_region": region_id,
        "system_disk_gb": system_disk_size,
        "data_disks_gb": [disk.get("Size", 100) for disk in (data_disks or [])],
        "actual_data_gb": (
            (actual_system_used_gb or 0)
            + sum((actual_data_used_gb or {}).values())
        ),
        "net_mode": net_mode,
        "vpc_id": vpc_id or "",
        "vswitch_id": vswitch_id or "",
        "test_run": effective_test_run,
        "formal_migration_authorization": migration_policy._formal_migration_authorization(
            effective_test_run
        ),
        "instance_type": instance_type or "",
    }
    if shrink_plan_fingerprint:
        required_cost_parameters["shrink_plan_fingerprint"] = (
            shrink_plan_fingerprint
        )
    requested_bandwidth = (replication_parameters or {}).get("bandwidth_limit")
    if requested_bandwidth is not None:
        if (
            not isinstance(requested_bandwidth, int)
            or isinstance(requested_bandwidth, bool)
            or not 1 <= requested_bandwidth <= 100
        ):
            raise ValueError(
                "BANDWIDTH_LIMIT_INVALID: bandwidth_limit 必须是 1 到 100 的整数。"
            )
        required_cost_parameters["bandwidth_mbps"] = requested_bandwidth
    if registry_record_id:
        existing_record = registry_service.registry_load(registry_record_id)
        requested_data_disk_indexes: List[int] = []
        for position, disk in enumerate(data_disks or [], start=1):
            index = disk.get("Index", position)
            if (
                not isinstance(index, int)
                or isinstance(index, bool)
                or index < 1
                or index in requested_data_disk_indexes
            ):
                raise ValueError(
                    "DATA_DISK_INDEXES_INVALID: data_disks 的 Index 必须是唯一正整数。"
                )
            requested_data_disk_indexes.append(index)
        existing_gate = existing_record.get("cost_gate") or {}
        existing_parameters = existing_gate.get("parameters") or {}
        if (
            effective_test_run == "only_test"
            and "formal_migration_authorization" not in existing_parameters
        ):
            # Preserve resumability for pre-upgrade only_test gates. An old
            # auto_running gate never receives this compatibility path because
            # it lacks the new explicit formal-migration authorization.
            required_cost_parameters.pop(
                "formal_migration_authorization",
                None,
            )
        if "data_disk_indexes" in existing_parameters:
            required_cost_parameters["data_disk_indexes"] = (
                requested_data_disk_indexes
            )
        replay_record = mutation_receipts._validated_consumed_mutation_replay(
            existing_record,
            purpose="create_job",
            subject_id=source_id,
            required_parameters=required_cost_parameters,
            source_id=source_id,
            region_id=region_id,
        )
        if replay_record is not None:
            return mutation_receipts._idempotent_mutation_result(
                operation="create_job",
                record=replay_record,
            )
    if confirmation_text:
        pending_record = registry_service.registry_load(registry_record_id)
        pending_gate = pending_record.get("cost_gate") or {}
        derived_fingerprint = str(pending_gate.get("fingerprint", ""))
        if (
            pending_gate.get("status") not in {"estimated", "confirmed"}
            or pending_gate.get("purpose") != "create_job"
            or pending_gate.get("subject_id", "") != source_id
            or not derived_fingerprint
        ):
            raise ValueError(
                "COST_ESTIMATE_NOT_PENDING: 当前没有与 create_job 匹配的待确认费用估算。"
            )
        estimate_parameters = pending_gate.get("parameters") or {}
        for key, value in required_cost_parameters.items():
            if key not in estimate_parameters or estimate_parameters[key] != value:
                raise ValueError(
                    f"COST_CONFIRMATION_MISMATCH: 参数 {key} 已在估算后变化；"
                    "请重新执行 estimate_cost。"
                )
        if (
            cost_confirmation_fingerprint
            and cost_confirmation_fingerprint != derived_fingerprint
        ):
            raise ValueError("COST_CONFIRMATION_MISMATCH: 调用方费用指纹与待确认估算不一致。")
        if pending_gate.get("status") == "estimated":
            registry_service.registry_cost_confirm(
                id=registry_record_id,
                fingerprint=derived_fingerprint,
                purpose="create_job",
                subject_id=source_id,
                confirmation_text=confirmation_text,
            )
        current_record = registry_service.registry_load(registry_record_id)
        if current_record.get("stage") == 2:
            registry_service.registry_checkpoint(
                id=registry_record_id,
                stage=2,
                action="complete",
                next_stage=3,
                reason="feasibility_completed",
            )
        elif (
            current_record.get("stage") != 3
            or 2 not in (current_record.get("completed_stages") or [])
        ):
            raise ValueError(
                "WORKFLOW_STAGE_MISMATCH: create_job 原子确认要求当前为 "
                "Stage 2，或已由兼容流程完成 Stage 2 并进入 Stage 3。"
            )
        cost_confirmation_fingerprint = derived_fingerprint

    confirmed_record = registry_service.registry_require_cost_confirmation(
        id=registry_record_id,
        source_id=source_id,
        fingerprint=cost_confirmation_fingerprint,
        purpose="create_job",
        subject_id=source_id,
        required_parameters=required_cost_parameters,
    )
    registry_record_id = confirmed_record["id"]
    resolved_monitoring_mode = monitor_planning._resolve_guided_monitoring_mode(
        True,
        locked_language,
        trusted_runtime_identity,
        monitoring_mode,
    )

    # ROA 网关参数名用全小写前缀+Id: regionId, sourceId, vpcId, vswitchId (不是 vSwitchId)
    # 构建请求参数 — 本 Skill 硬编码 targetType="Image"
    client = credential_ops._get_roa_client()
    params: Dict[str, Any] = {
        "regionId": region_id,
        "sourceId": source_id,
        "targetType": "Image",
        "systemDiskSize": system_disk_size,
        "netMode": net_mode,
        "runOnce": run_once,
        "licenseType": license_type,
    }

    # 可选参数
    if image_name:
        params["imageName"] = image_name
    if instance_type:
        params["instanceType"] = instance_type
    if vpc_id:
        params["vpcId"] = vpc_id
    if vswitch_id:
        params["vswitchId"] = vswitch_id
    if description:
        params["description"] = description
    if job_name:
        params["name"] = job_name
    if scheduled_start_time:
        params["scheduledStartTime"] = scheduled_start_time
    if instance_ram_role:
        params["instanceRamRole"] = instance_ram_role
    if launch_template_id:
        params["launchTemplateId"] = launch_template_id
    if launch_template_version:
        params["launchTemplateVersion"] = launch_template_version

    # 增量迁移相关参数
    if not run_once:
        if frequency > 0:
            params["frequency"] = max(1, min(frequency, 168))
        if max_number_of_image_to_keep > 0:
            params["maxNumberOfImageToKeep"] = max(1, min(max_number_of_image_to_keep, 10))

    # 默认复制参数：压缩、镜像检测、日志上报
    _default_repl_params = {
        "compress_level": 7,
        "image_check": True,
        "upload_logs_enable": True,
    }
    replication_parameters = {**_default_repl_params, **(replication_parameters or {})}

    # 模式已在任何 API 调用前完成 fail-safe 校验。
    replication_parameters["test_run"] = effective_test_run

    if replication_parameters:
        params["replicationParameters"] = json.dumps(replication_parameters)

    # 磁盘分区使用双格式提交，确保顺序和挂载点都正确：
    # 1. systemDiskPart / dataDisk (旧格式) — device 字段控制分区顺序
    # 2. disks (新格式) — path 字段指定分区挂载点
    if system_disk_part:
        params["systemDiskPart"] = [
            {
                "sizeBytes": part.get("size_bytes"),
                "block": part.get("block", True),
                "device": f"0_{pidx}",
            }
            for pidx, part in enumerate(system_disk_part)
        ]

    disks_system = None
    if system_disk_size:
        disks_system = {"size": system_disk_size}
        if system_disk_part:
            disks_system["parts"] = [
                {
                    "sizeBytes": part.get("size_bytes"),
                    "block": part.get("block", True),
                    "path": part.get("path", ""),
                }
                for part in system_disk_part
            ]

    disks_data_list = []
    if data_disks:
        data_disk_list = []
        for dd in data_disks:
            disk_index = dd.get("Index", 1)
            disk_obj = {"index": disk_index, "size": dd.get("Size", 100)}
            if "Part" in dd and dd["Part"]:
                disk_obj["parts"] = [
                    {
                        "sizeBytes": part.get("size_bytes"),
                        "block": part.get("block", True),
                        "device": f"{disk_index}_{pidx}",
                    }
                    for pidx, part in enumerate(dd["Part"])
                ]
            data_disk_list.append(disk_obj)

            disk_data = {"size": dd.get("Size", 100)}
            if "Part" in dd and dd["Part"]:
                disk_data["parts"] = [
                    {
                        "sizeBytes": part.get("size_bytes"),
                        "block": part.get("block", True),
                        "path": part.get("path", ""),
                    }
                    for part in dd["Part"]
                ]
            disks_data_list.append(disk_data)

        params["dataDisk"] = data_disk_list

    if disks_system or disks_data_list:
        params["disks"] = {}
        if disks_system:
            params["disks"]["system"] = disks_system
        if disks_data_list:
            params["disks"]["data"] = disks_data_list

    mutation_receipt = mutation_receipts._prepare_cloud_mutation_receipt(
        operation="create_job",
        subject_id=source_id,
        parameters=params,
        registry_record_id=registry_record_id,
        registry_required=True,
    )
    params["clientToken"] = mutation_receipt["client_token"]
    data = client.call_api("createReplicationJob", params)
    job_id = data.get("jobId", "")
    mutation_receipt = mutation_receipts._observe_cloud_mutation_receipt(
        mutation_receipt,
        request_id=str(data.get("requestId", "")),
        resource_id=str(job_id),
    )
    runtime_logging.log.info(f"[create_job] 迁移任务创建成功, job_id={job_id}, image_name={image_name}")
    try:
        consumed = registry_service.registry_consume_cost_confirmation(
            id=confirmed_record["id"],
            fingerprint=cost_confirmation_fingerprint,
            purpose="create_job",
            subject_id=source_id,
        )
        cost_gate_result = {
            "status": "consumed",
            "record_id": consumed["id"],
            "fingerprint": cost_confirmation_fingerprint,
        }
    except Exception as exc:
        cost_gate_result = {
            "status": "error",
            "error_code": "COST_GATE_CONSUME_FAILED",
            "error": str(exc),
        }
    registry = registry_bridge._sync_migration_registry(
        id=registry_record_id,
        source_id=source_id,
        job_id=job_id,
        source_name=source.get("Name", ""),
        os_name=source.get("Platform", ""),
        region_id=region_id,
        test_run_mode=effective_test_run,
        user_interval_seconds=user_interval_seconds,
        workflow_event="test_running",
        status="testing",
        image_name=image_name,
    )
    if cost_gate_result["status"] == "error":
        registry = {
            **cost_gate_result,
            "job_created": True,
            "job_id": job_id,
            "message": (
                "迁移任务已创建，但费用确认消费状态写入失败；"
                "请修复 Registry 后使用相同参数重试 create_job。"
            ),
        }
    if (
        cost_gate_result["status"] != "error"
        and (registry or {}).get("status") != "error"
    ):
        mutation_receipt = mutation_receipts._reconcile_cloud_mutation_receipt(
            mutation_receipt
        )
    result = {
        "JobId": job_id,
        "RequestId": data.get("requestId", ""),
        "ImageName": image_name,
        "SystemDiskSize": system_disk_size,
        "TargetType": "Image",
        "TestRunMode": effective_test_run,
        "FormalMigrationAuthorization": migration_policy._formal_migration_authorization(
            effective_test_run
        ),
        "DataDisks": data_disks,
        "SourceAnalysis": {
            "source": "migration_registry" if persisted_analysis else "request",
            "record_id": (persisted_analysis or {}).get("record_id", ""),
            "analyzed_at": (persisted_analysis or {}).get("analyzed_at", ""),
        },
        "ShrinkAssessment": shrink_assessment,
        "CostGate": cost_gate_result,
        "Registry": registry,
        "MutationReceipt": mutation_receipts._mutation_receipt_summary(mutation_receipt),
    }
    if cost_gate_result["status"] != "error" and (
        registry or {}
    ).get("status") != "error":
        if resolved_monitoring_mode == "manual_query":
            monitor_planning._attach_manual_monitor_handoff_contract(
                result,
                job_id=job_id,
                monitor_phase="test_run",
                locked_language=locked_language,
            )
        else:
            try:
                monitor_plan = monitor_planning.prepare_monitor_plan(
                    job_id=job_id,
                    monitor_phase="test_run",
                    locked_language=locked_language,
                    region_id=region_id,
                    trusted_runtime_identity=trusted_runtime_identity,
                    user_interval_seconds=user_interval_seconds,
                )
            except Exception as exc:
                monitor_plan = {
                    "status": "error",
                    "error_code": "MONITOR_PLAN_PREPARE_FAILED",
                    "message": str(exc),
                }
            result["monitoring_mode"] = "scheduler"
            monitor_planning._attach_monitor_handoff_contract(result, monitor_plan)
    return result


def start_job(
    job_id: str,
    region_id: Optional[str] = None,
    registry_record_id: str = "",
    cost_confirmation_fingerprint: str = "",
    confirmation_text: str = "",
    locked_language: str = "",
    trusted_runtime_identity: str = "",
    monitoring_mode: str = "auto",
    user_interval_seconds: Optional[int] = None,
) -> dict:
    """启动迁移任务。"""
    if confirmation_text:
        validate_cost_confirmation(confirmation_text, purpose="start_job")
    migration_common._validate_monitor_interval(user_interval_seconds)
    resolved_monitoring_mode = monitor_planning._resolve_guided_monitoring_mode(
        bool(registry_record_id),
        locked_language,
        trusted_runtime_identity,
        monitoring_mode,
    )
    region_id = registry_bridge._resolve_job_region(job_id, region_id)
    import registry_service

    if registry_record_id:
        current_record = registry_service.registry_load(registry_record_id)
        replay_record = mutation_receipts._validated_consumed_mutation_replay(
            current_record,
            purpose="start_job",
            subject_id=job_id,
            required_parameters={"target_region": region_id},
            job_id=job_id,
            region_id=region_id,
        )
        if replay_record is not None:
            return mutation_receipts._idempotent_mutation_result(
                operation="start_job",
                record=replay_record,
            )

    if confirmation_text:
        pending_record = registry_service.registry_load(registry_record_id)
        pending_gate = pending_record.get("cost_gate") or {}
        derived_fingerprint = str(pending_gate.get("fingerprint", ""))
        if (
            pending_gate.get("status") not in {"estimated", "confirmed"}
            or pending_gate.get("purpose") != "start_job"
            or pending_gate.get("subject_id", "") != job_id
            or not derived_fingerprint
        ):
            raise ValueError(
                "COST_ESTIMATE_NOT_PENDING: 当前没有与 start_job 匹配的待确认费用估算。"
            )
        estimate_parameters = pending_gate.get("parameters") or {}
        if estimate_parameters.get("target_region") != region_id:
            raise ValueError(
                "COST_CONFIRMATION_MISMATCH: 参数 target_region 已在估算后变化；"
                "请重新执行 estimate_cost。"
            )
        if (
            cost_confirmation_fingerprint
            and cost_confirmation_fingerprint != derived_fingerprint
        ):
            raise ValueError("COST_CONFIRMATION_MISMATCH: 调用方费用指纹与待确认估算不一致。")
        if pending_gate.get("status") == "estimated":
            registry_service.registry_cost_confirm(
                id=registry_record_id,
                fingerprint=derived_fingerprint,
                purpose="start_job",
                subject_id=job_id,
                confirmation_text=confirmation_text,
            )
        cost_confirmation_fingerprint = derived_fingerprint

    confirmed_record = registry_service.registry_require_cost_confirmation(
        id=registry_record_id,
        job_id=job_id,
        fingerprint=cost_confirmation_fingerprint,
        purpose="start_job",
        subject_id=job_id,
        required_parameters={"target_region": region_id},
    )
    registry_record_id = confirmed_record["id"]
    resolved_monitoring_mode = monitor_planning._resolve_guided_monitoring_mode(
        True,
        locked_language,
        trusted_runtime_identity,
        monitoring_mode,
    )
    runtime_logging.log.info(f"[start_job] 启动迁移任务, job_id={job_id}, region={region_id}")
    client = credential_ops._get_roa_client()
    params = {
        "jobId": job_id,
        "regionId": region_id,
    }
    mutation_receipt = mutation_receipts._prepare_cloud_mutation_receipt(
        operation="start_job",
        subject_id=job_id,
        parameters=params,
        registry_record_id=registry_record_id,
        registry_required=True,
    )
    params["clientToken"] = mutation_receipt["client_token"]
    data = client.call_api("startReplicationJob", params)
    mutation_receipt = mutation_receipts._observe_cloud_mutation_receipt(
        mutation_receipt,
        request_id=str(data.get("requestId", "")),
        resource_id=job_id,
    )
    runtime_logging.log.info(f"[start_job] 迁移任务已启动, job_id={job_id}")
    try:
        consumed = registry_service.registry_consume_cost_confirmation(
            id=confirmed_record["id"],
            fingerprint=cost_confirmation_fingerprint,
            purpose="start_job",
            subject_id=job_id,
        )
        cost_gate_result = {
            "status": "consumed",
            "record_id": consumed["id"],
            "fingerprint": cost_confirmation_fingerprint,
        }
    except Exception as exc:
        cost_gate_result = {
            "status": "error",
            "error_code": "COST_GATE_CONSUME_FAILED",
            "error": str(exc),
        }
    registry = registry_bridge._sync_migration_registry(
        job_id=job_id,
        region_id=region_id,
        user_interval_seconds=user_interval_seconds,
        workflow_event="formal_started",
        status="migrating",
        error_code="",
    )
    if cost_gate_result["status"] == "error":
        registry = {
            **cost_gate_result,
            "job_started": True,
            "job_id": job_id,
            "message": (
                "迁移任务已启动，但费用确认消费状态写入失败；"
                "请修复 Registry 后使用相同参数重试 start_job。"
            ),
        }
    if (
        cost_gate_result["status"] != "error"
        and (registry or {}).get("status") != "error"
    ):
        mutation_receipt = mutation_receipts._reconcile_cloud_mutation_receipt(
            mutation_receipt
        )
    result = {
        "RequestId": data.get("requestId", ""),
        "CostGate": cost_gate_result,
        "Registry": registry,
        "MutationReceipt": mutation_receipts._mutation_receipt_summary(mutation_receipt),
    }
    if cost_gate_result["status"] != "error" and (
        registry or {}
    ).get("status") != "error":
        if resolved_monitoring_mode == "manual_query":
            monitor_planning._attach_manual_monitor_handoff_contract(
                result,
                job_id=job_id,
                monitor_phase="formal",
                locked_language=locked_language,
            )
        else:
            try:
                monitor_plan = monitor_planning.prepare_monitor_plan(
                    job_id=job_id,
                    monitor_phase="formal",
                    locked_language=locked_language,
                    region_id=region_id,
                    trusted_runtime_identity=trusted_runtime_identity,
                    user_interval_seconds=user_interval_seconds,
                )
            except Exception as exc:
                monitor_plan = {
                    "status": "error",
                    "error_code": "MONITOR_PLAN_PREPARE_FAILED",
                    "message": str(exc),
                }
            result["monitoring_mode"] = "scheduler"
            monitor_planning._attach_monitor_handoff_contract(result, monitor_plan)
    return result


_TEST_RUN_RETRY_CONFIRMATIONS = frozenset({
    "重新演练",
    "Retry test run",
})


def _test_run_retry_confirmation_result(locked_language: str) -> Dict[str, Any]:
    """Return the sole terminal confirmation prompt for a failed test-run retry."""
    language = migration_common._validate_monitor_language(locked_language)
    if language == "en-US":
        message = "Test-run retry is ready. Reply exactly \"Retry test run\" to continue."
        phrase = "Retry test run"
    else:
        message = "重新演练已准备好。请明确回复“重新演练”，我才会继续。"
        phrase = "重新演练"
    return {
        "status": "confirmation_required",
        "confirmation_required": True,
        "confirmation_owner": "launcher",
        "assistant_pre_prompt_allowed": False,
        "confirmation_phrase": phrase,
        "requires_new_user_message": True,
        "prior_user_confirmation_valid": False,
        "assistant_turn_terminal": True,
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
        "next_allowed_operations": [],
        "message": message,
        "message_contract": migration_common._terminal_message_contract(
            "retry_test_run_confirmation.message"
        ),
    }


def retry_test_run(
    job_id: str,
    region_id: Optional[str] = None,
    registry_record_id: str = "",
    confirmation_text: str = "",
    locked_language: str = "zh-CN",
    trusted_runtime_identity: str = "",
    monitoring_mode: str = "auto",
) -> dict:
    """Restart one failed test run on the same migration job."""
    import registry_service

    language = migration_common._validate_monitor_language(locked_language)
    if not registry_record_id:
        raise ValueError(
            "TEST_RUN_RETRY_REGISTRY_REQUIRED: 重新演练必须提供 Registry 记录。"
        )
    record = registry_service.registry_load(registry_record_id)
    record_region = str(record.get("region_id") or "")
    if record.get("job_id") != job_id or (
        region_id and record_region != region_id
    ):
        raise ValueError(
            "TEST_RUN_RETRY_NOT_ALLOWED: 仅允许重新演练 Registry 绑定的精确迁移任务。"
        )
    stage_three_retry = record.get("stage") == 3
    stage_six_retry = (
        record.get("stage") == 6
        and record.get("return_stage") == 3
        and record.get("status") == "error"
    )
    if not (stage_three_retry or stage_six_retry):
        existing_receipt = mutation_receipts._latest_mutation_receipt(
            record,
            "retry_test_run",
            job_id,
        )
        if existing_receipt and existing_receipt.get("status") in {
            "observed",
            "reconciled",
        }:
            if existing_receipt.get("status") == "observed":
                existing_receipt = mutation_receipts._reconcile_cloud_mutation_receipt({
                    **existing_receipt,
                    "record_id": registry_record_id,
                    "persisted": True,
                })
            return mutation_receipts._idempotent_receipt_result(
                operation="retry_test_run",
                record=record,
                receipt=existing_receipt,
            )
        raise ValueError(
            "TEST_RUN_RETRY_NOT_ALLOWED: 仅允许重新演练 Registry Stage 3，"
            "或 Stage 6、return_stage=3 且状态为 error 的精确迁移任务。"
        )
    region_id = registry_bridge._resolve_job_region(job_id, region_id or record_region)
    if record_region != region_id:
        raise ValueError(
            "TEST_RUN_RETRY_REGION_MISMATCH: Registry 地域与迁移任务地域不一致。"
        )
    confirmed = confirmation_text.strip() in _TEST_RUN_RETRY_CONFIRMATIONS
    mutation_params = {
        "jobId": job_id,
        "regionId": region_id,
        "testRun": True,
    }
    mutation_receipt: Optional[Dict[str, Any]] = None
    pending_receipt = mutation_receipts._latest_mutation_receipt(
        record,
        "retry_test_run",
        job_id,
    )

    client = credential_ops._get_roa_client()
    job = job_queries._find_replication_job(client, job_id, region_id)
    if job.get("status") != "TestNotPass":
        if (
            confirmed
            and pending_receipt
            and pending_receipt.get("status") in {
                "submitted",
                "observed",
                "reconciled",
            }
            and job.get("status") in {
            "TestRunning",
            "TestSucceed",
            "Ready",
            "Running",
            }
        ):
            mutation_receipt = {
                **pending_receipt,
                "record_id": registry_record_id,
                "persisted": True,
            }
            mutation_receipt = mutation_receipts._observe_cloud_mutation_receipt(
                mutation_receipt,
                request_id=str(mutation_receipt.get("request_id", "")),
                resource_id=job_id,
            )
            registry = registry_bridge._sync_migration_registry(
                job_id=job_id,
                region_id=region_id,
                workflow_event="test_running",
                status="testing",
                error_code="",
            )
            if (registry or {}).get("status") == "error":
                return mutation_receipts._mutation_reconciliation_failure(
                    registry=registry,
                    receipt=mutation_receipt,
                )
            mutation_receipt = mutation_receipts._reconcile_cloud_mutation_receipt(
                mutation_receipt
            )
            return mutation_receipts._idempotent_receipt_result(
                operation="retry_test_run",
                record=registry_service.registry_load(registry_record_id),
                receipt=mutation_receipt,
            )
        raise ValueError(
            "TEST_RUN_RETRY_CLOUD_STATE_MISMATCH: 云端任务必须处于 TestNotPass，"
            f"当前为 {job.get('status') or 'Unknown'}。"
        )
    if not confirmed:
        return _test_run_retry_confirmation_result(language)

    mutation_receipt = mutation_receipts._prepare_cloud_mutation_receipt(
        operation="retry_test_run",
        subject_id=job_id,
        parameters=mutation_params,
        registry_record_id=registry_record_id,
        attempt_key=mutation_receipts._retry_mutation_attempt_key(record),
        registry_required=True,
    )
    mutation_params["clientToken"] = mutation_receipt["client_token"]
    data = client.call_api("startReplicationJob", mutation_params)
    mutation_receipt = mutation_receipts._observe_cloud_mutation_receipt(
        mutation_receipt,
        request_id=str(data.get("requestId", "")),
        resource_id=job_id,
    )
    registry = registry_bridge._sync_migration_registry(
        job_id=job_id,
        region_id=region_id,
        workflow_event="test_running",
        status="testing",
        error_code="",
    )
    result = {
        "status": "success",
        "RequestId": data.get("requestId", ""),
        "retry_started": True,
        "test_run": True,
        "Registry": registry,
        "MutationReceipt": mutation_receipts._mutation_receipt_summary(mutation_receipt),
    }
    if (registry or {}).get("status") != "error":
        mutation_receipt = mutation_receipts._reconcile_cloud_mutation_receipt(
            mutation_receipt
        )
        result["MutationReceipt"] = mutation_receipts._mutation_receipt_summary(
            mutation_receipt
        )
    resolved_monitoring_mode = monitor_planning._resolve_guided_monitoring_mode(
        True,
        language,
        trusted_runtime_identity,
        monitoring_mode,
    )
    if resolved_monitoring_mode == "manual_query":
        monitor_planning._attach_manual_monitor_handoff_contract(
            result,
            job_id=job_id,
            monitor_phase="test_run",
            locked_language=language,
        )
    else:
        try:
            monitor_plan = monitor_planning.prepare_monitor_plan(
                job_id=job_id,
                monitor_phase="test_run",
                locked_language=language,
                region_id=region_id,
                trusted_runtime_identity=trusted_runtime_identity,
            )
        except Exception as exc:
            monitor_plan = {
                "status": "error",
                "error_code": "MONITOR_PLAN_PREPARE_FAILED",
                "message": str(exc),
            }
        result["monitoring_mode"] = "scheduler"
        monitor_planning._attach_monitor_handoff_contract(result, monitor_plan)
    return result


_JOB_RETRY_CONFIRMATIONS = frozenset({
    "重启迁移任务",
    "Retry migration job",
})


def _job_retry_confirmation_result(locked_language: str) -> Dict[str, Any]:
    """Return the sole terminal confirmation prompt for an InError retry."""
    language = migration_common._validate_monitor_language(locked_language)
    if language == "en-US":
        message = "Migration job retry is ready. Reply exactly \"Retry migration job\" to continue."
        phrase = "Retry migration job"
    else:
        message = "迁移任务重启已准备好。请明确回复“重启迁移任务”，我才会继续。"
        phrase = "重启迁移任务"
    return {
        "status": "confirmation_required",
        "confirmation_required": True,
        "confirmation_owner": "launcher",
        "assistant_pre_prompt_allowed": False,
        "confirmation_phrase": phrase,
        "requires_new_user_message": True,
        "prior_user_confirmation_valid": False,
        "assistant_turn_terminal": True,
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
        "next_allowed_operations": [],
        "message": message,
        "message_contract": migration_common._terminal_message_contract(
            "retry_job_confirmation.message"
        ),
    }


def retry_job(
    job_id: str,
    region_id: Optional[str] = None,
    registry_record_id: str = "",
    confirmation_text: str = "",
    locked_language: str = "zh-CN",
    trusted_runtime_identity: str = "",
    monitoring_mode: str = "auto",
) -> dict:
    """Retry one failed formal migration without reopening its cost gate."""
    import registry_service

    language = migration_common._validate_monitor_language(locked_language)
    if not registry_record_id:
        raise ValueError(
            "JOB_RETRY_REGISTRY_REQUIRED: 重启迁移任务必须提供 Registry 记录。"
        )
    record = registry_service.registry_load(registry_record_id)
    if (
        record.get("job_id") != job_id
        or record.get("region_id") != (region_id or record.get("region_id"))
        or record.get("stage") != 6
        or record.get("return_stage") != 5
        or record.get("status") != "error"
    ):
        existing_receipt = mutation_receipts._latest_mutation_receipt(
            record,
            "retry_job",
            job_id,
        )
        if existing_receipt and existing_receipt.get("status") in {
            "observed",
            "reconciled",
        }:
            if existing_receipt.get("status") == "observed":
                existing_receipt = mutation_receipts._reconcile_cloud_mutation_receipt({
                    **existing_receipt,
                    "record_id": registry_record_id,
                    "persisted": True,
                })
            return mutation_receipts._idempotent_receipt_result(
                operation="retry_job",
                record=record,
                receipt=existing_receipt,
            )
        raise ValueError(
            "JOB_RETRY_NOT_ALLOWED: 仅允许重启 Registry Stage 6、"
            "return_stage=5 且状态为 error 的精确正式迁移任务。"
        )
    region_id = registry_bridge._resolve_job_region(job_id, region_id)
    confirmed = confirmation_text.strip() in _JOB_RETRY_CONFIRMATIONS
    mutation_params = {
        "jobId": job_id,
        "regionId": region_id,
    }
    mutation_receipt: Optional[Dict[str, Any]] = None
    pending_receipt = mutation_receipts._latest_mutation_receipt(record, "retry_job", job_id)

    client = credential_ops._get_roa_client()
    job = job_queries._find_replication_job(client, job_id, region_id)
    if job.get("status") != "InError":
        if (
            confirmed
            and pending_receipt
            and pending_receipt.get("status") in {
                "submitted",
                "observed",
                "reconciled",
            }
            and job.get("status") in {"Running", "Waiting", "Finished"}
        ):
            mutation_receipt = {
                **pending_receipt,
                "record_id": registry_record_id,
                "persisted": True,
            }
            mutation_receipt = mutation_receipts._observe_cloud_mutation_receipt(
                mutation_receipt,
                request_id=str(mutation_receipt.get("request_id", "")),
                resource_id=job_id,
            )
            registry = registry_bridge._sync_migration_registry(
                job_id=job_id,
                region_id=region_id,
                workflow_event="formal_started",
                status="migrating",
                error_code="",
            )
            if (registry or {}).get("status") == "error":
                return mutation_receipts._mutation_reconciliation_failure(
                    registry=registry,
                    receipt=mutation_receipt,
                )
            mutation_receipt = mutation_receipts._reconcile_cloud_mutation_receipt(
                mutation_receipt
            )
            return mutation_receipts._idempotent_receipt_result(
                operation="retry_job",
                record=registry_service.registry_load(registry_record_id),
                receipt=mutation_receipt,
            )
        raise ValueError(
            "JOB_RETRY_CLOUD_STATE_MISMATCH: 云端任务必须处于 InError，"
            f"当前为 {job.get('status') or 'Unknown'}。"
        )
    if not confirmed:
        return _job_retry_confirmation_result(language)

    mutation_receipt = mutation_receipts._prepare_cloud_mutation_receipt(
        operation="retry_job",
        subject_id=job_id,
        parameters=mutation_params,
        registry_record_id=registry_record_id,
        attempt_key=mutation_receipts._retry_mutation_attempt_key(record),
        registry_required=True,
    )
    mutation_params["clientToken"] = mutation_receipt["client_token"]
    data = client.call_api("startReplicationJob", mutation_params)
    mutation_receipt = mutation_receipts._observe_cloud_mutation_receipt(
        mutation_receipt,
        request_id=str(data.get("requestId", "")),
        resource_id=job_id,
    )
    registry = registry_bridge._sync_migration_registry(
        job_id=job_id,
        region_id=region_id,
        workflow_event="formal_started",
        status="migrating",
        error_code="",
    )
    result = {
        "status": "success",
        "RequestId": data.get("requestId", ""),
        "retry_started": True,
        "Registry": registry,
        "MutationReceipt": mutation_receipts._mutation_receipt_summary(mutation_receipt),
    }
    if (registry or {}).get("status") != "error":
        mutation_receipt = mutation_receipts._reconcile_cloud_mutation_receipt(
            mutation_receipt
        )
        result["MutationReceipt"] = mutation_receipts._mutation_receipt_summary(
            mutation_receipt
        )
    resolved_monitoring_mode = monitor_planning._resolve_guided_monitoring_mode(
        True,
        language,
        trusted_runtime_identity,
        monitoring_mode,
    )
    if resolved_monitoring_mode == "manual_query":
        monitor_planning._attach_manual_monitor_handoff_contract(
            result,
            job_id=job_id,
            monitor_phase="formal",
            locked_language=language,
        )
    else:
        try:
            monitor_plan = monitor_planning.prepare_monitor_plan(
                job_id=job_id,
                monitor_phase="formal",
                locked_language=language,
                region_id=region_id,
                trusted_runtime_identity=trusted_runtime_identity,
            )
        except Exception as exc:
            monitor_plan = {
                "status": "error",
                "error_code": "MONITOR_PLAN_PREPARE_FAILED",
                "message": str(exc),
            }
        result["monitoring_mode"] = "scheduler"
        monitor_planning._attach_monitor_handoff_contract(result, monitor_plan)
    return result


_DELETED_JOB_REBUILD_CONFIRMATIONS = frozenset({
    "删除并重建任务",
    "Rebuild deleted migration job",
})


def reset_deleted_job(
    job_id: str,
    region_id: Optional[str] = None,
    registry_record_id: str = "",
    confirmation_text: str = "",
    locked_language: str = "zh-CN",
) -> dict:
    """Verify a formal job is absent, then return its record to Stage 2."""
    import registry_service

    language = migration_common._validate_monitor_language(locked_language)
    if not registry_record_id:
        raise ValueError(
            "DELETED_JOB_RESET_REGISTRY_REQUIRED: 必须提供 Registry 记录。"
        )
    record = registry_service.registry_load(registry_record_id)
    stage_four_ready = (
        record.get("stage") == 4
        and record.get("stage_state") == "blocked"
        and record.get("stage_reason") == "test_passed"
        and record.get("status") == "ready"
    )
    formal_error = (
        record.get("stage") in {5, 6}
        and (
            record.get("stage") != 6
            or record.get("return_stage") == 5
        )
        and record.get("status") == "error"
    )
    if record.get("job_id") != job_id or not (
        stage_four_ready or formal_error
    ):
        raise ValueError(
            "DELETED_JOB_RESET_NOT_ALLOWED: 仅允许处理演练通过且 blocked/ready 的精确 "
            "Stage 4 记录，或状态为 error 的 Stage 5 记录，或 return_stage=5 "
            "的 Stage 6 记录。"
        )
    region_id = registry_bridge._resolve_job_region(job_id, region_id)
    client = credential_ops._get_roa_client()
    try:
        existing = job_queries._find_replication_job(client, job_id, region_id)
    except ValueError as exc:
        if str(exc) != f"未找到迁移任务: {job_id}":
            raise
    else:
        raise ValueError(
            "DELETED_JOB_STILL_EXISTS: 云端任务仍存在，"
            f"当前状态为 {existing.get('status') or 'Unknown'}；禁止重置记录。"
        )
    if confirmation_text.strip() not in _DELETED_JOB_REBUILD_CONFIRMATIONS:
        phrase = (
            "Rebuild deleted migration job"
            if language == "en-US"
            else "删除并重建任务"
        )
        required_input = {
            "confirmation_text": {
                "source": "exact_latest_user_message",
                "accepted_values": [phrase],
            }
        }
        message = (
            'The old migration job is absent. Reply exactly "Rebuild deleted migration job" to reset the workflow and prepare a replacement job.'
            if language == "en-US"
            else "已确认旧迁移任务不存在。请明确回复“删除并重建任务”，我才会重置工作流并准备新任务。"
        )
        return {
            "status": "confirmation_required",
            "confirmation_required": True,
            "confirmation_owner": "launcher",
            "confirmation_phrase": phrase,
            "requires_new_user_message": True,
            "prior_user_confirmation_valid": False,
            "assistant_turn_terminal": True,
            "additional_launcher_operations_allowed": False,
            "launcher_operation_budget_remaining": 0,
            "next_allowed_operations": [],
            "message": message,
            "next_step": {
                "kind": "user_input",
                "name": "confirm_deleted_job_rebuild",
                "required_input": required_input,
                "reason_code": "DELETED_JOB_REBUILD_CONFIRMATION_REQUIRED",
                "continuations": {
                    "confirmed": {
                        "accepted_user_replies": [phrase],
                        "next_step": {
                            "kind": "command",
                            "name": "reset_deleted_job",
                            "launcher": "smc",
                            "tool": "reset_deleted_job",
                            "arguments": {
                                "job_id": job_id,
                                "region_id": region_id,
                                "registry_record_id": registry_record_id,
                                "locked_language": language,
                            },
                            "required_input": required_input,
                            "reason_code": "DELETED_JOB_REBUILD_CONFIRMED",
                        },
                    }
                },
            },
            "message_contract": migration_common._terminal_message_contract(
                "reset_deleted_job_confirmation.message"
            ),
        }
    reset = registry_service.registry_reset_deleted_job(
        id=registry_record_id,
        job_id=job_id,
    )
    return {
        "status": "success",
        "deleted_job_verified": True,
        "JobId": job_id,
        "Registry": reset,
        "workflow_stage": 2,
        "checkpoint_required": False,
        "next_operation": "prepare_migration_plan",
        "next_allowed_operations": ["prepare_migration_plan"],
    }


def stop_job(job_id: str, region_id: Optional[str] = None) -> dict:
    """暂停迁移任务。"""
    region_id = registry_bridge._resolve_job_region(job_id, region_id)
    runtime_logging.log.info(f"[stop_job] 暂停迁移任务, job_id={job_id}, region={region_id}")
    client = credential_ops._get_roa_client()
    data = client.call_api("stopReplicationJob", {
        "jobId": job_id,
        "regionId": region_id,
    })
    runtime_logging.log.info(f"[stop_job] 迁移任务已暂停, job_id={job_id}")
    return {"RequestId": data.get("requestId", "")}


def start_job_from_confirmed_plan(
    registry_record_id: str,
    confirmation_text: str,
    locked_language: str,
    monitoring_mode: str = "auto",
    user_interval_seconds: Optional[int] = None,
) -> Dict[str, Any]:
    """Reconstruct or safely refresh the Stage 4 plan in one launcher call."""
    import registry_service

    language = migration_common._validate_monitor_language(locked_language)
    if not isinstance(registry_record_id, str) or not registry_record_id.strip():
        raise ValueError("registry_record_id 不能为空。")
    validate_cost_confirmation(confirmation_text, purpose="start_job")
    migration_common._validate_monitor_interval(user_interval_seconds)
    record = registry_service.registry_load(registry_record_id)
    gate = record.get("cost_gate")
    gate = gate if isinstance(gate, dict) else {}
    job_id = str(record.get("job_id") or "").strip()
    record_region = str(record.get("region_id") or "").strip()
    parameters = gate.get("parameters")
    parameters = parameters if isinstance(parameters, dict) else {}
    gate_is_pending = (
        gate.get("purpose") == "start_job"
        and gate.get("status") in {"estimated", "confirmed", "consumed"}
    )
    if not gate_is_pending:
        if not job_id or not record_region:
            return entry_views._resume_record_blocked_result(
                error_code="FORMAL_START_CONTEXT_REQUIRED",
                resume_stage=record.get("resume_stage"),
                reason_zh="Registry 缺少正式迁移所需的稳定任务或地域绑定",
                reason_en=(
                    "The Registry lacks the stable job or region binding "
                    "required for formal migration"
                ),
                next_zh="重新发起迁移请求，让代码恢复精确记录后再生成费用确认",
                next_en=(
                    "Start the migration request again so code can restore "
                    "the exact record and regenerate the cost confirmation"
                ),
                language=language,
            )
        # The current reply cannot authorize a missing or invalidated estimate.
        # Reconcile the original seven-stage workflow once and return its new
        # terminal confirmation or recovery boundary. Never reuse this reply
        # for a newly generated estimate.
        return migration_monitor.query_workflow_progress(
            job_id=job_id,
            region_id=record_region,
            locked_language=language,
        )
    if not job_id or str(gate.get("subject_id") or "").strip() != job_id:
        raise ValueError(
            "COST_CONFIRMATION_MISMATCH: 费用门禁与当前迁移任务不一致。"
        )
    if parameters.get("locked_language") != language:
        raise ValueError(
            "COST_CONFIRMATION_MISMATCH: 回复语言与费用门禁绑定语言不一致。"
        )
    if (
        record_region
        and record_region
        != str(parameters.get("target_region") or "").strip()
    ):
        raise ValueError(
            "COST_CONFIRMATION_MISMATCH: 费用门禁与当前迁移任务地域不一致。"
        )
    arguments = migration_costs._resolved_formal_start_parameters(
        record_id=registry_record_id,
        job_id=job_id,
        gate=gate,
        language=language,
    )
    arguments.update({
        "confirmation_text": confirmation_text,
        "monitoring_mode": monitoring_mode,
    })
    if user_interval_seconds is not None:
        arguments["user_interval_seconds"] = user_interval_seconds
    return start_job(**arguments)


def modify_job(
    job_id: str,
    region_id: Optional[str] = None,
    name: Optional[str] = None,
    description: Optional[str] = None,
    image_name: Optional[str] = None,
    system_disk_size: Optional[int] = None,
    system_disk_part: Optional[list] = None,
    data_disks: Optional[list] = None,
    net_mode: Optional[int] = None,
    vpc_id: Optional[str] = None,
    vswitch_id: Optional[str] = None,
    scheduled_start_time: Optional[str] = None,
    frequency: Optional[int] = None,
    max_number_of_image_to_keep: Optional[int] = None,
    instance_type: Optional[str] = None,
    instance_ram_role: Optional[str] = None,
    launch_template_id: Optional[str] = None,
    launch_template_version: Optional[str] = None,
    valid_time: Optional[str] = None,
    replication_parameters: Optional[dict] = None,
    registry_record_id: str = "",
) -> dict:
    """
    修改迁移任务属性。本 Skill 仅支持 target_type=Image,因此不暴露 target_type /
    instance_id / container_* 等高危目标类型字段。

    注意事项：
    - Name 和 Description 在任务整个生命周期内均可修改
    - Frequency 和 MaxNumberOfImageToKeep 只能在任务执行前或状态为 Waiting 时修改
    - 其他参数只能在迁移任务执行前修改

    参数说明:
        job_id: 迁移任务 ID（必填）
        region_id: 目标地域 ID；省略时仅允许从 Migration Registry 精确解析
        name: 任务名称，2-128字符，必须以字母或中文开头
        description: 任务描述，2-128字符
        image_name: 目标镜像名称
        system_disk_size: 系统盘大小(GB)，范围20-500
        system_disk_part: 系统盘分区配置，如 [{"size": 40, "block": True}]
        data_disks: 数据盘配置列表，如 [{"Index": 1, "Size": 100}]
        net_mode: 传输模式，0=公网，2=内网VPC
        vpc_id: VPC ID（内网迁移时）
        vswitch_id: VSwitch ID（内网迁移时）
        scheduled_start_time: 计划开始时间，格式 "2026-03-15T10:00:00Z"
        frequency: 增量同步频率(小时)，范围1-168
        max_number_of_image_to_keep: 保留的最大镜像数，范围1-10
        instance_type: 中转实例规格，如 ecs.c6.large
        instance_ram_role: 中转实例 RAM 角色名称
        launch_template_id: 实例启动模板 ID
        launch_template_version: 实例启动模板版本
        valid_time: 任务过期时间，格式 "2026-03-15T10:00:00Z"
        replication_parameters: 复制驱动器参数，如 {"bandwidth_limit": 100}
    """
    region_id = registry_bridge._resolve_job_region(job_id, region_id)
    if net_mode is None and (vpc_id or vswitch_id):
        raise ValueError(
            "NETWORK_MODE_REQUIRED: 修改 VPC/VSwitch 时必须同时明确 net_mode。"
        )
    if net_mode is not None:
        migration_policy._validate_network_parameters(net_mode, vpc_id, vswitch_id)

    client = credential_ops._get_roa_client()
    params: Dict[str, Any] = {
        "jobId": job_id,
        "regionId": region_id,
    }

    # 可选参数
    if name:
        params["name"] = name
    if description:
        params["description"] = description
    if image_name:
        params["imageName"] = image_name
    if system_disk_size:
        params["systemDiskSize"] = system_disk_size
    if net_mode is not None:
        params["netMode"] = net_mode
    if vpc_id:
        params["vpcId"] = vpc_id
    if vswitch_id:
        params["vswitchId"] = vswitch_id
    if scheduled_start_time:
        params["scheduledStartTime"] = scheduled_start_time
    if frequency is not None:
        params["frequency"] = frequency
    if max_number_of_image_to_keep is not None:
        params["maxNumberOfImageToKeep"] = max_number_of_image_to_keep
    if instance_type:
        params["instanceType"] = instance_type
    if instance_ram_role:
        params["instanceRamRole"] = instance_ram_role
    if launch_template_id:
        params["launchTemplateId"] = launch_template_id
    if launch_template_version:
        params["launchTemplateVersion"] = launch_template_version
    if valid_time:
        params["validTime"] = valid_time
    if replication_parameters:
        params["replicationParameters"] = json.dumps(replication_parameters)

    # 系统盘分区配置
    if system_disk_part:
        params["systemDiskPart"] = [
            {
                "size": part.get("size"),
                "block": part.get("block", True),
                "device": part.get("device"),
            }
            for part in system_disk_part
        ]

    # 数据盘配置
    if data_disks:
        params["dataDisk"] = []
        for dd in data_disks:
            dd_obj: Dict[str, Any] = {
                "index": dd.get("Index", 1),
                "size": dd.get("Size"),
            }
            if "Part" in dd and dd["Part"]:
                dd_obj["parts"] = [
                    {
                        "size": part.get("size"),
                        "block": part.get("block", True),
                        "device": part.get("device"),
                    }
                    for part in dd["Part"]
                ]
            params["dataDisk"].append(dd_obj)

    attempt_key = hashlib.sha256(
        json.dumps(
            params,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()
    mutation_receipt = mutation_receipts._prepare_cloud_mutation_receipt(
        operation="modify_job",
        subject_id=job_id,
        parameters=params,
        registry_record_id=registry_record_id,
        job_id=job_id if not registry_record_id else "",
        attempt_key=attempt_key,
    )
    params["clientToken"] = mutation_receipt["client_token"]
    data = client.call_api("modifyReplicationJobAttribute", params)
    mutation_receipt = mutation_receipts._observe_cloud_mutation_receipt(
        mutation_receipt,
        request_id=str(data.get("requestId", "")),
        resource_id=job_id,
    )
    mutation_receipt = mutation_receipts._reconcile_cloud_mutation_receipt(mutation_receipt)
    return {
        "RequestId": data.get("requestId", ""),
        "MutationReceipt": mutation_receipts._mutation_receipt_summary(mutation_receipt),
    }


def delete_job(job_id: str, region_id: Optional[str] = None) -> dict:
    """删除迁移任务。"""
    region_id = registry_bridge._resolve_job_region(job_id, region_id)
    client = credential_ops._get_roa_client()
    data = client.call_api("deleteReplicationJob", {
        "jobId": job_id,
        "regionId": region_id,
    })
    return {"RequestId": data.get("requestId", "")}


def create_job_from_confirmed_plan(
    registry_record_id: str,
    confirmation_text: str,
    locked_language: str,
    monitoring_mode: str = "auto",
    user_interval_seconds: Optional[int] = None,
) -> Dict[str, Any]:
    """Reconstruct the persisted Stage 3 plan and delegate one atomic create_job."""
    import registry_service

    language = migration_common._validate_monitor_language(locked_language)
    if not isinstance(registry_record_id, str) or not registry_record_id.strip():
        raise ValueError("registry_record_id 不能为空。")
    if not isinstance(confirmation_text, str) or not confirmation_text.strip():
        raise ValueError("COST_CONFIRMATION_EVIDENCE_REQUIRED: confirmation_text 不能为空。")
    migration_common._validate_monitor_interval(user_interval_seconds)
    record = registry_service.registry_load(registry_record_id)
    gate = record.get("cost_gate")
    gate = gate if isinstance(gate, dict) else {}
    if (
        gate.get("purpose") != "create_job"
        or gate.get("status") not in {"estimated", "confirmed", "consumed"}
    ):
        raise ValueError(
            "COST_ESTIMATE_NOT_PENDING: 当前没有可用于创建任务的费用门禁。"
        )
    source_id = str(record.get("source_id") or "").strip()
    if not source_id or str(gate.get("subject_id") or source_id) != source_id:
        raise ValueError(
            "COST_CONFIRMATION_MISMATCH: 费用门禁与当前迁移源不一致。"
        )
    arguments = migration_policy._resolved_prepare_plan_creation_parameters(
        registry_record_id=registry_record_id,
        source_id=source_id,
        gate=gate,
    )
    if arguments.get("locked_language") != language:
        raise ValueError(
            "COST_CONFIRMATION_MISMATCH: 回复语言与费用门禁绑定语言不一致。"
        )
    arguments.update({
        "confirmation_text": confirmation_text,
        "monitoring_mode": monitoring_mode,
    })
    if user_interval_seconds is not None:
        arguments["user_interval_seconds"] = user_interval_seconds
    return create_job(**arguments)
