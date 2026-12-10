#!/usr/bin/env python3
"""
SMC 迁移费用估算脚本
根据实际迁移参数估算中转实例、中转磁盘等按量付费资源费用。

用法:
  JSON 模式:
    python3 scripts/estimate_cost.py '{"target_region":"cn-shanghai","system_disk_gb":30,"actual_data_gb":18}'
  flag 模式:
    python3 scripts/estimate_cost.py --region cn-shanghai --system-disk 30 --actual-data 18

参数说明:
  target_region:       目标地域（必填），如 cn-shanghai
  source_region:       已确认的源端基础设施地域（可选），不是迁移源属性
  system_disk_gb:      目标系统盘大小 GB（必填）
  data_disks_gb:       数据盘大小列表 GB（可选），如 [100, 200]
  actual_data_gb:      实际数据量 GB（必填，通过 df 命令获取的实际使用量）
  net_mode:            传输模式，0=公网(默认)，2=内网VPC
  source_cpu_cores:    已废弃（忽略）——中转实例固定按 2 核中位数规格（ecs.c6.large）估算，不再读取源端 CPU/内存
  os_type:             操作系统类型，linux(默认)/windows
  test_run:            演练模式，only_test/auto_running(默认)
  bandwidth_mbps:      公网带宽 Mbps（可选，默认 100）
  estimated_duration_minutes: 演练报告估算的迁移总时长（分钟，可选）
  duration_estimate_source: 时长来源；使用演练报告时固定为 test_run_report
  instance_type:       指定中转实例规格（可选，覆盖自动选择），如 ecs.c6.large
  locked_language:     用户可见消息语言，zh-CN(默认)/en-US

输出:
  JSON 格式的费用估算明细，包含各项费用及建议余额。
"""

import json
import math
import os
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# 内置价格表（当完整价格 JSON 文件不可用时使用）
# 数据来源: instance_price.json / disk_price.json (2026-06-23 版本)
# ---------------------------------------------------------------------------

# 中转实例按量小时价格 (CNY/小时)
# SMC 中转实例通常不超过 8c16g 规格，此处覆盖 ecs.c6 系列
_DEFAULT_INSTANCE_PRICES = {
    "cn-hangzhou":     {"ecs.c6.large": 0.39,  "ecs.c6.xlarge": 0.78,  "ecs.c6.2xlarge": 1.56,  "ecs.c6.4xlarge": 3.12},
    "cn-shanghai":     {"ecs.c6.large": 0.39,  "ecs.c6.xlarge": 0.78,  "ecs.c6.2xlarge": 1.56,  "ecs.c6.4xlarge": 3.12},
    "cn-beijing":      {"ecs.c6.large": 0.39,  "ecs.c6.xlarge": 0.78,  "ecs.c6.2xlarge": 1.56,  "ecs.c6.4xlarge": 3.12},
    "cn-shenzhen":     {"ecs.c6.large": 0.39,  "ecs.c6.xlarge": 0.78,  "ecs.c6.2xlarge": 1.56,  "ecs.c6.4xlarge": 3.12},
    "cn-guangzhou":    {"ecs.c6.large": 0.39,  "ecs.c6.xlarge": 0.78,  "ecs.c6.2xlarge": 1.56,  "ecs.c6.4xlarge": 3.12},
    "cn-zhangjiakou":  {"ecs.c6.large": 0.27,  "ecs.c6.xlarge": 0.55,  "ecs.c6.2xlarge": 1.09,  "ecs.c6.4xlarge": 2.18},
    "cn-heyuan":       {"ecs.c6.large": 0.351, "ecs.c6.xlarge": 0.702, "ecs.c6.2xlarge": 1.404, "ecs.c6.4xlarge": 2.808},
    "cn-chengdu":      {"ecs.c6.large": 0.35,  "ecs.c6.xlarge": 0.7,   "ecs.c6.2xlarge": 1.4,   "ecs.c6.4xlarge": 2.81},
    "cn-huhehaote":    {"ecs.c6.large": 0.35,  "ecs.c6.xlarge": 0.7,   "ecs.c6.2xlarge": 1.4,   "ecs.c6.4xlarge": 2.81},
    "cn-wulanchabu":   {"ecs.c6.large": 0.351, "ecs.c6.xlarge": 0.702, "ecs.c6.2xlarge": 1.404, "ecs.c6.4xlarge": 2.808},
}

# ESSD 按量小时价格 (CNY/GB/小时)，SMC 默认使用 ESSD PL1
_DEFAULT_DISK_PRICES = {
    # 所有中国内地地域 ESSD 价格一致
    "cn-hangzhou":     {"PL0": 0.00105, "PL1": 0.0021, "PL2": 0.0042, "PL3": 0.0084},
    "cn-shanghai":     {"PL0": 0.00105, "PL1": 0.0021, "PL2": 0.0042, "PL3": 0.0084},
    "cn-beijing":      {"PL0": 0.00105, "PL1": 0.0021, "PL2": 0.0042, "PL3": 0.0084},
    "cn-shenzhen":     {"PL0": 0.00105, "PL1": 0.0021, "PL2": 0.0042, "PL3": 0.0084},
    "cn-guangzhou":    {"PL0": 0.00105, "PL1": 0.0021, "PL2": 0.0042, "PL3": 0.0084},
    "cn-zhangjiakou":  {"PL0": 0.00105, "PL1": 0.0021, "PL2": 0.0042, "PL3": 0.0084},
    "cn-heyuan":       {"PL0": 0.00105, "PL1": 0.0021, "PL2": 0.0042, "PL3": 0.0084},
    "cn-chengdu":      {"PL0": 0.00105, "PL1": 0.0021, "PL2": 0.0042, "PL3": 0.0084},
    "cn-huhehaote":    {"PL0": 0.00105, "PL1": 0.0021, "PL2": 0.0042, "PL3": 0.0084},
    "cn-wulanchabu":   {"PL0": 0.00105, "PL1": 0.0021, "PL2": 0.0042, "PL3": 0.0084},
}

# 网络流量按量单价 (CNY/GB)，仅公网传输模式(NetMode=0)产生
# 阿里云公网入口带宽免费，实际收费流量占比约 2%
_NETWORK_TRAFFIC_RATE = 0.8  # CNY/GB
_NETWORK_TRAFFIC_CHARGEABLE_RATIO = 0.02  # 实际收费比例（公网入口免费）

# 按量付费资源最低账户余额要求（阿里云通用门槛）
_MIN_BALANCE_THRESHOLD = 100  # CNY

# SMC 中转实例固定规格（不再根据源端 CPU/内存动态选择）
# SMC 中转实例仅用于数据中转，不跑业务负载，统一按 2 核中位数规格估算即可。
_FIXED_TRANSIT_INSTANCE_TYPE = "ecs.c6.large"  # 2 核规格，作为中转实例固定估算规格


def _find_price_files():
    """查找 instance_price.json 和 disk_price.json"""
    script_dir = Path(__file__).resolve().parent
    search_paths = [
        script_dir,                          # scripts/
        script_dir.parent,                   # alibabacloud-smc-migration/
        script_dir.parent.parent,            # workspace root
        Path.cwd(),                          # current working directory
    ]
    instance_file = None
    disk_file = None
    for p in search_paths:
        if instance_file is None and (p / "instance_price.json").exists():
            instance_file = p / "instance_price.json"
        if disk_file is None and (p / "disk_price.json").exists():
            disk_file = p / "disk_price.json"
        if instance_file and disk_file:
            break
    return instance_file, disk_file


def _load_instance_price(region: str, instance_type: str, os_type: str = "linux") -> float:
    """从价格文件或内置默认值获取实例按量小时价格"""
    instance_file, _ = _find_price_files()

    if instance_file:
        try:
            with open(instance_file, "r") as f:
                data = json.load(f)
            pi = data.get("pricingInfo", {})
            # key format: {region}::{instance_type}::vpc::{os}::optimized
            key = f"{region}::{instance_type}::vpc::{os_type}::optimized"
            if key in pi:
                hours = pi[key].get("hours", [])
                if hours:
                    return float(hours[0].get("price", 0))
        except Exception:
            pass  # 回退到默认值

    # 使用内置默认值
    region_prices = _DEFAULT_INSTANCE_PRICES.get(region, {})
    if instance_type in region_prices:
        return region_prices[instance_type]

    # 如果指定地域无数据，回退到 cn-hangzhou（中国内地价格基本一致）
    fallback = _DEFAULT_INSTANCE_PRICES.get("cn-hangzhou", {})
    return fallback.get(instance_type, 0.39)


def _load_disk_price(region: str, disk_type: str = "cloud_essd",
                     pl: str = "PL1", usage: str = "system") -> float:
    """从价格文件或内置默认值获取磁盘按量小时价格 (CNY/GB/小时)"""
    _, disk_file = _find_price_files()

    if disk_file:
        try:
            with open(disk_file, "r") as f:
                data = json.load(f)
            pi = data.get("pricingInfo", {})
            # ESSD key format: {region}::{disk_type}::{usage}::{pl}
            key = f"{region}::{disk_type}::{usage}::{pl}"
            if key in pi:
                hours = pi[key].get("hours", [])
                if hours:
                    return float(hours[0].get("price", 0))
            # 尝试不带 PL 级别的磁盘类型
            key_no_pl = f"{region}::{disk_type}::{usage}"
            if key_no_pl in pi:
                hours = pi[key_no_pl].get("hours", [])
                if hours:
                    return float(hours[0].get("price", 0))
        except Exception:
            pass  # 回退到默认值

    # 使用内置默认值
    region_prices = _DEFAULT_DISK_PRICES.get(region, {})
    return region_prices.get(pl, 0.0021)


def _select_instance_type(source_cpu_cores: int = 2) -> str:
    """返回中转实例固定规格（不再依赖源端 CPU 核数）。保留参数仅为向后兼容。"""
    return _FIXED_TRANSIT_INSTANCE_TYPE


def _estimate_migration_hours(actual_data_gb: float, bandwidth_mbps: int = 100) -> float:
    """
    估算迁移时长（小时）
    基于实际数据量和公网带宽，含 30% 开销系数。
    带宽上限 100Mbps（阿里云侧公网入口带宽最大 100Mbps）。
    最小 1 小时（按量计费最小单位）。
    """
    if actual_data_gb <= 0:
        return 1.0
    # 阿里云侧公网入口带宽上限 100Mbps
    bandwidth_mbps = min(max(bandwidth_mbps, 1), 100)
    # 带宽换算: Mbps -> MB/s (1 byte = 8 bits)
    effective_bandwidth_mbs = bandwidth_mbps / 8.0
    # 数据量换算: GB -> MB
    data_mb = actual_data_gb * 1024
    # 基础时长 + 30% 开销（rsync 校验、压缩、重试等）
    base_hours = data_mb / (effective_bandwidth_mbs * 3600)
    estimated_hours = base_hours * 1.3
    return max(1.0, round(estimated_hours, 2))


def estimate_cost(
    target_region: str,
    system_disk_gb: int,
    actual_data_gb: float,
    source_region: str = "",
    data_disks_gb: list = None,
    net_mode: int = 0,
    vpc_id: str = "",
    vswitch_id: str = "",
    source_cpu_cores: int = 2,
    os_type: str = "linux",
    test_run: str = "auto_running",
    bandwidth_mbps: int = 100,
    estimated_duration_minutes: float = None,
    duration_estimate_source: str = "",
    instance_type: str = "",
    locked_language: str = "zh-CN",
) -> dict:
    """
    估算 SMC 迁移费用。

    source_region 仅表示调用方独立确认的源端基础设施位置。迁移源本身没有
    地域属性，调用方未知时应保持空值。
    返回包含费用明细的字典。
    """
    if data_disks_gb is None:
        data_disks_gb = []
    if locked_language not in {"zh-CN", "en-US"}:
        raise ValueError("locked_language must be zh-CN or en-US")

    # 1. 确定中转实例规格（固定 2 核中位数规格，不再根据源端 CPU 选择）
    if not instance_type:
        instance_type = _FIXED_TRANSIT_INSTANCE_TYPE

    # 2. 获取实例和磁盘价格
    instance_hourly = _load_instance_price(target_region, instance_type, os_type)
    disk_pl = "PL1"  # SMC 默认使用 ESSD PL1
    disk_hourly_per_gb = _load_disk_price(target_region, "cloud_essd", disk_pl, "system")

    # 3. 计算中转磁盘大小（源磁盘总大小 + 固定 40GB 中转系统盘开销）
    total_disk_gb = system_disk_gb + sum(data_disks_gb) + 40

    # 4. 估算迁移时长。演练报告时长优先于演练前的通用带宽模型。
    duration_source = "bandwidth_model"
    raw_estimated_hours = None
    if estimated_duration_minutes is not None:
        if (
            isinstance(estimated_duration_minutes, bool)
            or not isinstance(estimated_duration_minutes, (int, float))
            or not math.isfinite(float(estimated_duration_minutes))
            or estimated_duration_minutes <= 0
        ):
            raise ValueError("estimated_duration_minutes 必须是正数。")
        if duration_estimate_source != "test_run_report":
            raise ValueError(
                "提供 estimated_duration_minutes 时，"
                "duration_estimate_source 必须是 test_run_report。"
            )
        raw_estimated_hours = round(float(estimated_duration_minutes) / 60.0, 2)
        migration_hours = max(1.0, raw_estimated_hours)
        duration_source = "test_run_report"
    else:
        if duration_estimate_source:
            raise ValueError(
                "未提供 estimated_duration_minutes 时不得设置 "
                "duration_estimate_source。"
            )
        migration_hours = _estimate_migration_hours(actual_data_gb, bandwidth_mbps)

    # 5. 计算各项费用
    # 5a. 中转实例费用
    transit_instance_cost = round(instance_hourly * migration_hours, 2)

    # 5b. 中转磁盘费用
    transit_disk_cost = round(total_disk_gb * disk_hourly_per_gb * migration_hours, 2)

    # 5c. 网络流量费用（仅公网传输模式 NetMode=0）
    # 阿里云侧公网入口带宽免费，实际产生费用的大部分是免费的
    # 按 0.02 系数估算实际收费流量
    is_cross_region = bool(source_region) and source_region != target_region
    traffic_cost = 0.0
    traffic_note = ""
    if net_mode == 0:
        # 公网传输模式：网络流量按量计费
        raw_traffic = actual_data_gb * _NETWORK_TRAFFIC_RATE
        traffic_cost = round(raw_traffic * _NETWORK_TRAFFIC_CHARGEABLE_RATIO, 2)
        if locked_language == "en-US":
            traffic_note = (
                f"Network traffic: {actual_data_gb} GB × CNY "
                f"{_NETWORK_TRAFFIC_RATE}/GB × 2% (Alibaba Cloud public inbound "
                "traffic is free; the estimated chargeable ratio is about 2%)"
            )
        else:
            traffic_note = (
                f"网络流量：{actual_data_gb}GB × {_NETWORK_TRAFFIC_RATE}元/GB × 2%"
                f"（阿里云公网入口免费，实际收费比例约2%）"
            )
    elif net_mode == 2:
        traffic_note = (
            "Private VPC mode: traffic charges depend on the VPC configuration "
            "(same-region VPC traffic is usually free; cross-region traffic "
            "requires a CEN bandwidth plan)"
            if locked_language == "en-US"
            else "内网VPC模式：流量费取决于 VPC 网络配置（同地域 VPC 通常免费，跨地域需 CEN 带宽包）"
        )

    # 6. 汇总
    total_estimated = round(transit_instance_cost + transit_disk_cost + traffic_cost, 2)

    # 7. 建议余额
    # 按量付费资源需要账户余额 ≥ 100 元才能创建，这是门槛条件而非实际消耗
    # 建议余额 = 门槛(100) + 预估费用取整
    recommended_balance = int(_MIN_BALANCE_THRESHOLD + math.ceil(total_estimated))

    # 8. 构造结果
    result = {
        "summary": {
            "total_estimated_cost": total_estimated,
            "transit_instance_cost": transit_instance_cost,
            "transit_disk_cost": transit_disk_cost,
            "traffic_cost": traffic_cost,
            "estimated_hours": migration_hours,
            "estimated_duration_minutes": estimated_duration_minutes,
            "raw_estimated_hours": raw_estimated_hours,
            "duration_estimate_source": duration_source,
            "min_balance_threshold": _MIN_BALANCE_THRESHOLD,
            "recommended_balance": int(recommended_balance),
        },
        "details": {
            "instance_type": instance_type,
            "instance_hourly_price": instance_hourly,
            "disk_type": "cloud_essd",
            "disk_performance_level": disk_pl,
            "disk_hourly_per_gb": disk_hourly_per_gb,
            "total_disk_gb": total_disk_gb,
            "system_disk_gb": system_disk_gb,
            "data_disks_gb": data_disks_gb,
            "actual_data_gb": actual_data_gb,
            "bandwidth_mbps": bandwidth_mbps,
            "estimated_duration_minutes": estimated_duration_minutes,
            "duration_estimate_source": duration_source,
            "net_mode": net_mode,
            "vpc_id": vpc_id,
            "vswitch_id": vswitch_id,
            "net_mode_desc": (
                ("Public network" if net_mode == 0 else "Private VPC")
                if locked_language == "en-US"
                else ("公网传输" if net_mode == 0 else "内网VPC传输")
            ),
            "test_run_mode": test_run,
            "is_cross_region": is_cross_region,
            "traffic_note": traffic_note,
        },
        "message": _build_message(
            total_estimated, transit_instance_cost, transit_disk_cost, traffic_cost,
            migration_hours, instance_type, instance_hourly, total_disk_gb,
            disk_hourly_per_gb, disk_pl, recommended_balance, test_run,
            actual_data_gb, traffic_note, estimated_duration_minutes,
            duration_source, locked_language,
        ),
    }

    return result


def _build_message(
    total, inst_cost, disk_cost, traffic_cost, hours, inst_type, inst_hourly,
    total_disk_gb, disk_rate, disk_pl, recommended_balance, test_run,
    actual_data_gb, traffic_note,
    estimated_duration_minutes, duration_source,
    locked_language,
) -> str:
    """构造人类可读的费用估算说明"""
    if locked_language == "en-US":
        lines = [
            "### Migration Cost Estimate",
            "",
            "Based on your migration configuration, the estimated costs are:",
            "",
            "| Billing item | Calculation | Estimated cost |",
            "|---|---|---|",
            (
                f"| Transit instance | {inst_type} (CNY {inst_hourly}/hour) × "
                f"{hours} hours | CNY {inst_cost:.2f} |"
            ),
            (
                f"| Transit disks | {total_disk_gb} GB (source disks "
                f"{int(total_disk_gb - 40)} GB + 40 GB transit system disk) × "
                f"ESSD {disk_pl} (CNY {disk_rate}/GB/hour) × {hours} hours | "
                f"CNY {disk_cost:.2f} |"
            ),
        ]
        if traffic_cost > 0:
            lines.append(
                f"| Network traffic | {traffic_note} | CNY {traffic_cost:.2f} |"
            )
        lines.extend([
            f"| **Total** | | **CNY {total:.2f}** |",
            "",
            "**Notes:**",
        ])
        if duration_source == "test_run_report":
            lines.extend([
                (
                    "- The billable duration is based on the test-run report's "
                    f"estimated total duration of **{estimated_duration_minutes:g} "
                    "minutes**; the current model still applies a minimum one-hour "
                    "resource-usage estimate."
                ),
                (
                    "- The duration assumes actual transfer speed matches the Iperf "
                    "benchmark. Source writes, network fluctuation, retries, and cloud "
                    "processing changes can affect actual duration and cost."
                ),
            ])
        else:
            lines.append(
                "- The duration comes from the pre-test-run general bandwidth model. "
                "After the test run, estimate again using its performance and duration data."
            )
        lines.extend([
            (
                "- These are estimated PAYG resource costs during migration. The transit "
                "instance and disks are automatically released after migration, ending charges."
            ),
            (
                f"- The account balance must be at least CNY {_MIN_BALANCE_THRESHOLD} "
                "to create PAYG resources. This is an account-balance threshold, not "
                "the expected consumption."
            ),
            (
                f"- Keep a recommended balance of **CNY {int(recommended_balance)}** "
                f"(CNY {int(_MIN_BALANCE_THRESHOLD)} threshold plus rounded estimated "
                "cost); actual consumption is usually much lower."
            ),
        ])
        if test_run == "only_test":
            lines.append(
                "- You selected test run before migration. The test run also incurs a "
                "small amount of transit-resource charges; formal migration costs are above."
            )
        lines.extend([
            "",
            "Pricing details: https://help.aliyun.com/zh/smc/product-overview/pricing",
        ])
        return "\n".join(lines)

    lines = []
    lines.append(f"### 迁移费用估算")
    lines.append(f"")
    lines.append(f"基于您的迁移配置，预估费用明细如下：")
    lines.append(f"")
    lines.append(f"| 计费项 | 计算 | 预估费用 |")
    lines.append(f"|--------|------|----------|")
    lines.append(f"| 中转实例 | {inst_type}（{inst_hourly}元/小时）× {hours}小时 | {inst_cost:.2f} 元 |")
    lines.append(f"| 中转磁盘 | {total_disk_gb}GB（源磁盘{int(total_disk_gb - 40)}GB + 40GB中转系统盘）× ESSD {disk_pl}（{disk_rate}元/GB/小时）× {hours}小时 | {disk_cost:.2f} 元 |")
    if traffic_cost > 0:
        lines.append(f"| 网络流量 | {traffic_note} | {traffic_cost:.2f} 元 |")
    lines.append(f"| **合计** | | **{total:.2f} 元** |")
    lines.append(f"")
    lines.append(f"**说明：**")
    if duration_source == "test_run_report":
        lines.append(
            f"- 计费时长基于迁移演练报告的预计总时长 "
            f"**{estimated_duration_minutes:g} 分钟**；费用计算仍按当前模型的"
            f"最低 1 小时资源占用口径估算。"
        )
        lines.append(
            "- 演练时长假设实际传输速度与 Iperf 基准一致；源端持续写入、"
            "网络波动、重试和云侧处理速度变化会影响实际时长与费用。"
        )
    else:
        lines.append(
            "- 迁移时长来自演练前的通用带宽模型；演练完成后应优先改用"
            "演练报告的性能与时长数据重新估算。"
        )
    lines.append(f"- 以上为迁移过程中按量付费资源的预估费用，迁移完成后中转实例和磁盘会自动释放，费用即停止产生。")
    lines.append(f"- 账户余额需 ≥ {_MIN_BALANCE_THRESHOLD} 元才能创建按量付费资源（这是阿里云按量资源的余额门槛条件，并非实际消耗金额）。")
    lines.append(f"- 建议账户余额预留 **{int(recommended_balance)} 元**（门槛 {int(_MIN_BALANCE_THRESHOLD)} 元 + 预估费用取整，实际消耗通常远低于此金额）。")
    if test_run == "only_test":
        lines.append(f"- 您选择的是「先演练再迁移」模式，演练阶段也会产生少量中转资源费用（通常 1-2 元内），正式迁移费用如上表。")
    lines.append(f"")
    lines.append(f"完整定价详情：https://help.aliyun.com/zh/smc/product-overview/pricing")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI 入口
# ---------------------------------------------------------------------------

def _print_help():
    help_text = """
SMC 迁移费用估算脚本

用法:
  python3 scripts/estimate_cost.py '<JSON参数>'

参数 (JSON 格式):
  target_region:       目标地域（必填），如 cn-shanghai
  source_region:       已确认的源端基础设施地域（可选），不是迁移源属性
  system_disk_gb:      目标系统盘大小 GB（必填）
  data_disks_gb:       数据盘大小列表 GB（可选），如 [100, 200]
  actual_data_gb:      实际数据量 GB（必填，df 命令获取的实际使用量）
  net_mode:            传输模式，0=公网(默认)，2=内网VPC
  vpc_id:              net_mode=2 时必填的目标 VPC ID
  vswitch_id:          net_mode=2 时必填的目标 VSwitch ID
  source_cpu_cores:    已废弃（忽略）——中转实例固定按 2 核中位数规格估算
  os_type:             操作系统，linux(默认)/windows
  test_run:            演练模式，only_test/auto_running(默认)
  bandwidth_mbps:      公网带宽 Mbps（可选，默认 100）
  estimated_duration_minutes: 演练报告估算的迁移总时长（分钟，可选）
  duration_estimate_source: 时长来源；与上项一起使用时必须为 test_run_report
  instance_type:       指定中转实例规格（可选，默认 ecs.c6.large / 2核）
  locked_language:     用户可见消息语言，zh-CN(默认)/en-US

示例:
  JSON 模式:
    python3 scripts/estimate_cost.py '{"target_region":"cn-shanghai","system_disk_gb":30,"actual_data_gb":18}'
    python3 scripts/estimate_cost.py '{"target_region":"cn-shanghai","source_region":"cn-hangzhou","system_disk_gb":40,"data_disks_gb":[100],"actual_data_gb":53}'
  flag 模式:
    python3 scripts/estimate_cost.py --region cn-shanghai --system-disk 30 --actual-data 18
    python3 scripts/estimate_cost.py --region cn-shanghai --source-region cn-hangzhou --system-disk 40 --data-disks 100,200 --actual-data 53
"""
    print(help_text, file=sys.stderr)


# flag 名称到参数名的映射（兼容 Agent 可能使用的各种 flag 写法）
_FLAG_MAP = {
    "--target-region": "target_region",
    "--target_region": "target_region",
    "--region": "target_region",
    "--source-region": "source_region",
    "--source_region": "source_region",
    "--system-disk": "system_disk_gb",
    "--system_disk": "system_disk_gb",
    "--system-disk-gb": "system_disk_gb",
    "--data-disks": "data_disks_gb",
    "--data_disks": "data_disks_gb",
    "--data-disks-gb": "data_disks_gb",
    "--actual-data": "actual_data_gb",
    "--actual-data-gb": "actual_data_gb",
    "--actual_data_gb": "actual_data_gb",
    "--actual-system-used-gb": "actual_data_gb",
    "--net-mode": "net_mode",
    "--net_mode": "net_mode",
    "--vpc-id": "vpc_id",
    "--vpc_id": "vpc_id",
    "--vswitch-id": "vswitch_id",
    "--vswitch_id": "vswitch_id",
    "--cpu": "source_cpu_cores",
    "--cpu-cores": "source_cpu_cores",
    "--source-cpu": "source_cpu_cores",
    "--source-cpu-cores": "source_cpu_cores",
    "--source_cpu_cores": "source_cpu_cores",
    "--os": "os_type",
    "--os-type": "os_type",
    "--os_type": "os_type",
    "--test-run": "test_run",
    "--test_run": "test_run",
    "--bandwidth": "bandwidth_mbps",
    "--bandwidth-mbps": "bandwidth_mbps",
    "--bandwidth_mbps": "bandwidth_mbps",
    "--estimated-duration-minutes": "estimated_duration_minutes",
    "--estimated_duration_minutes": "estimated_duration_minutes",
    "--duration-estimate-source": "duration_estimate_source",
    "--duration_estimate_source": "duration_estimate_source",
    "--instance-type": "instance_type",
    "--instance_type": "instance_type",
    "--locked-language": "locked_language",
    "--locked_language": "locked_language",
    # --source-id 不是真实参数，但 Agent 可能传入，忽略即可
    "--source-id": None,
    "--source_id": None,
}


def _parse_flag_args(argv: list) -> dict:
    """解析 --flag value 形式的 CLI 参数，返回与 JSON 模式相同的 dict。"""
    args = {}
    i = 0
    while i < len(argv):
        token = argv[i]
        if token.startswith("--"):
            flag_key = _FLAG_MAP.get(token)
            if flag_key is None and token in ("--source-id", "--source_id"):
                # 跳过 source-id 的值
                i += 2
                continue
            if flag_key is None:
                print(f"未知参数: {token}, 忽略", file=sys.stderr)
                i += 1
                continue
            if i + 1 >= len(argv):
                print(f"参数 {token} 缺少值", file=sys.stderr)
                i += 1
                continue
            value = argv[i + 1]
            # 类型转换
            if flag_key in ("system_disk_gb", "source_cpu_cores", "net_mode", "bandwidth_mbps"):
                try:
                    value = int(value)
                except ValueError:
                    value = float(value)
            elif flag_key in ("actual_data_gb", "estimated_duration_minutes"):
                value = float(value)
            elif flag_key == "data_disks_gb":
                # 支持 --data-disks 100,200 格式
                value = [float(x) for x in value.split(",")]
            elif flag_key == "net_mode":
                value = int(value)
            args[flag_key] = value
            i += 2
        else:
            i += 1
    return args


def main():
    raw_args = " ".join(sys.argv[1:]).strip()

    if raw_args in ("-h", "--help", ""):
        _print_help()
        sys.exit(0)

    # 判断是 JSON 模式还是 flag 模式
    if raw_args.startswith("--") or any(a.startswith("--") for a in sys.argv[1:]):
        args = _parse_flag_args(sys.argv[1:])
    else:
        try:
            args = json.loads(raw_args)
        except json.JSONDecodeError as e:
            print(f"参数解析失败: {e}", file=sys.stderr)
            print(f"支持两种调用方式:", file=sys.stderr)
            print(f"  JSON:  python3 estimate_cost.py '{{\"target_region\":\"cn-shanghai\",...}}'", file=sys.stderr)
            print(f"  flags: python3 estimate_cost.py --region cn-shanghai --system-disk 30 --actual-data 18", file=sys.stderr)
            print(json.dumps({"error": f"invalid arguments: {e}"}, ensure_ascii=False))
            sys.exit(1)

    # 必填参数校验
    required = ["target_region", "system_disk_gb", "actual_data_gb"]
    for r in required:
        if r not in args:
            print(f"缺少必填参数: {r}", file=sys.stderr)
            print(json.dumps({"error": f"missing required parameter: {r}"}, ensure_ascii=False))
            sys.exit(1)

    try:
        result = estimate_cost(**args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except Exception as e:
        print(f"费用估算失败: {e}", file=sys.stderr)
        print(json.dumps({"error": str(e)}, ensure_ascii=False))
        sys.exit(1)


if __name__ == "__main__":
    main()
