#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""alibabacloud-ecs-pricing-compare 场景执行器（八类询价与对比场景）。

LLM 只负责把自然语言映射成下面的子命令与参数，并把输出的统一契约 JSON 渲染成中文表格。
所有金额计算、恒等式校验、Schema 校验都在本脚本内完成，不经过模型。

用法示例：
  ecs_price_cli.py price --region 华东1 --instance-type ecs.g8i.large --charge-types pay_as_you_go,monthly
  ecs_price_cli.py ri --region cn-hangzhou --instance-type ecs.g8i.large --term P1Y --scope Region
  ecs_price_cli.py sp-discount --region cn-hangzhou --instance-family ecs.g8i --sp-cycle 1:Year
  ecs_price_cli.py subscription-sp --region cn-hangzhou --instance-type ecs.g8i.large --durations P1M,P1Y,P3Y
"""

import argparse
import datetime
import json
import os
import re
import sys
import tempfile
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import ROUND_DOWN, Decimal as D

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL_ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import aliyun_api as api          # noqa: E402
import jsonschema_mini as js      # noqa: E402
import pricing as P               # noqa: E402
import report_render as RR        # noqa: E402

ECS_VERSION = "2014-05-26"
BSS_VERSION = "2017-12-14"
SCHEMA_VERSION = "1.3"

RESPONSE_SCHEMA_PATH = os.path.join(SKILL_ROOT, "references", "response.schema.json")
SUBSCRIPTION_SP_SCHEMA_PATH = os.path.join(SKILL_ROOT, "references", "subscription_sp.schema.json")

CHARGE_TYPES = ("pay_as_you_go", "monthly", "yearly")

DEFAULT_SYSTEM_DISK_CATEGORY = "cloud_essd"
DEFAULT_SYSTEM_DISK_SIZE = 40
SYSTEM_DISK_PREFERENCE = ("cloud_essd", "cloud_auto", "cloud_efficiency",
                          "cloud_ssd", "cloud_essd_entry", "cloud")

_BUILDER_LOCK = threading.RLock()
_GLOBAL_MEMO = {}


def memo(builder, key, loader):
    """并发 job 之间复用只读元数据查询（默认盘型、可售状态）。锁跨 loader 持有：
    同参数的重复调用被合并成一次 API 请求，而不是各自打一遍再覆盖缓存。"""
    cache = builder.memo if builder is not None else _GLOBAL_MEMO
    with _BUILDER_LOCK:
        if key not in cache:
            cache[key] = loader()
        return cache[key]

REASON_MAP = {
    "InvalidRegionId.NotFound": "invalid_parameter",
    "InvalidRegionId.Malformed": "invalid_parameter",
    "InvalidInstanceType.NotFound": "invalid_parameter",
    "InvalidInstanceType.ValueNotSupported": "invalid_parameter",
    "InvalidParameter": "invalid_parameter",
    "InvalidParameter.Malformed": "invalid_parameter",
    "MissingParameter": "invalid_parameter",
    "InvalidZoneId.NotFound": "invalid_parameter",
    "InvalidSystemDiskCategory.ValueNotSupported": "invalid_parameter",
    "InvalidDataDiskCategory.ValueNotSupported": "invalid_parameter",
    "ClientTimeout": "timeout",
    "CAN_NOT_FIND_INSTANCE": "invalid_parameter",
    "PRICE.PRICING_PLAN_RESULT_NOT_FOUND": "no_quote",
    "PriceNotFound": "no_quote",
    "InvalidPriceResource.NotFound": "no_quote",
    "OperationDenied.NoStock": "unavailable",
    "OperationDenied": "unavailable",
    "Zone.NotOnSale": "unavailable",
    "Forbidden": "permission_denied",
    "Forbidden.RAM": "permission_denied",
    "NoPermission": "permission_denied",
    "InvalidAccessKeyId.NotFound": "permission_denied",
    "SignatureDoesNotMatch": "permission_denied",
    "Throttling": "timeout",
    "Throttling.User": "timeout",
    "SDK.ServerUnreachable": "timeout",
    "SDK.HttpError": "timeout",
    "ServiceUnavailable": "api_error",
    "InternalError": "api_error",
}

RI_NO_UPFRONT_HINT = (
    "No-upfront RI needs an entitlement on your account. Without it the pricing query returns "
    "PRICE.PRICING_PLAN_RESULT_NOT_FOUND / HTTP 500 instead of a dedicated \"not entitled\" error "
    "code. Your line is treated as no quotation here, and the cause may be that your account has "
    "not been granted no-upfront RI entitlement.")


def utcnow():
    return datetime.datetime.now(datetime.timezone.utc)


def iso_z(dt):
    return dt.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(text, end_of_day=False):
    """接受 ISO-8601 或 'YYYY-MM-DD[ HH:MM[:SS]]'；无时区视为 UTC。"""
    if text is None:
        return None
    text = text.strip()
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S",
                "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            dt = datetime.datetime.strptime(text, fmt)
            break
        except ValueError:
            continue
    else:
        raise ValueError("cannot parse time %r" % text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    if fmt == "%Y-%m-%d" and end_of_day:
        dt = dt + datetime.timedelta(days=1) - datetime.timedelta(seconds=1)
    return dt.astimezone(datetime.timezone.utc)


def normalize_instance_type(text):
    """规格名归一化：g8i.large -> ecs.g8i.large；已带前缀或明显不是规格的原样返回。"""
    text = text.strip()
    if text.startswith("ecs."):
        return text, False
    if re.match(r"^[a-z0-9]+\.[a-z0-9]+$", text):
        return "ecs." + text, True
    return text, False


def normalize_family(text):
    text = text.strip()
    if not text.startswith("ecs."):
        text = "ecs." + text
    return text


def family_from_instance_type(instance_type):
    """按名字猜规格族，只在 DescribeInstanceTypes 调不通时兜底。

    族名带横杠就会猜错（`ecs.e-c1m1.large` 属于 `ecs.e`，这里会得到 `ecs.e-c1m1`），
    所以权威口径是 Metadata.family_of，不要直接调这个函数。"""
    parts = instance_type.split(".")
    return ".".join(parts[:2]) if len(parts) >= 3 else None


def normalize_platform(text):
    if text is None:
        return "Linux"
    mapped = P.PLATFORM_ALIASES.get(text.strip())
    if mapped is None:
        mapped = P.PLATFORM_ALIASES.get(text.strip().lower())
    if mapped is None:
        raise ValueError("platform %r is not recognized; only Linux / Windows are supported" % text)
    return mapped


def split_csv(text):
    if not text:
        return []
    return [x.strip() for x in text.split(",") if x.strip()]


def resolve_scopes(scope):
    """RI 的 --scope 不传时两种都询价：有预留(可用区级)和无预留(地域级)是两个商品，
    默认只报一种就是替客户选了；报了哪一种由每行的 billing.ri_scope 和告警说清楚。"""
    if scope in (None, "Both"):
        return ["Region", "Zone"]
    return [scope]


def resolve_sp_pay_modes(modes):
    """SP 的 --sp-pay-mode 可重复；不给就是三种全查（折扣率按预付方式配得不同）。
    值本身已由 argparse 的 choices 挡住，这里只做 all 展开与去重。"""
    if not modes or "all" in modes:
        return ["zero", "half", "total"]
    out = []
    for mode in modes:
        if mode not in out:
            out.append(mode)
    return out


def resolve_sp_types(types):
    """SP 的 --sp-type 可重复；不给就是计算型与通用型两种全查。

    同一个模块两种类型的率差得很远（2026-11-10 实测 cn-hangzhou ecs.g8i 1:Year 全预付：
    实例规格 计算型 0.430 / 通用型 0.703），只报一种就是替客户挑了商品，而且挑出来的
    那种可能正是更贵的那一种。"""
    if not types or "all" in types:
        return ["ecs", "universal"]
    out = []
    for sp_type in types:
        if sp_type not in out:
            out.append(sp_type)
    return out


# SP 表旁固定短句（0.0.18 精简）：只保留影响报价理解的事实，类型/预付语义等表头已承载
# 的说明不再逐行重复。措辞在各场景之间保持一致。
SP_SOURCE_NOTE = (
    "the savings-plan amount is calculated from your account's own savings-plan discount rates, "
    "because there is no savings-plan price query; when both rate columns are present the smaller "
    "is taken (ties report DiscountRate) and discount.source_field names the rate column "
    "used (DiscountRate the standard tier, ContractDiscountRate the contract tier). "
    "It is not a transaction price")
RI_IMAGE_UNSPLIT_NOTE = (
    "the image component carries a price in this query, and the reserved-instance quote returns "
    "no per-component breakdown: the coupon price covers the instance specification and the image "
    "together and cannot be split, so the instance-spec-only figures are not provided for this row "
    "rather than estimated")


# ------------------------------------------------------------------ 响应装配

def empty_result():
    return {
        "result_kind": None,
        "subject": {"region_id": None, "zone_id": None, "instance_type": None,
                    "instance_family": None, "platform": None},
        "billing": {"charge_type": None, "period_iso8601": None, "provider_period": None,
                    "payment_option": None, "ri_scope": None, "sp_type": None,
                    "spot_strategy": None,
                    "spot_duration": None, "spot_price_limit": None, "term_hours": None,
                    "effective_start": None, "effective_end": None},
        "availability": "unknown",
        "comparable": False,
        "price_components": [],
        "component_prices": None,
        "currency": None,
        "prices": {"original_price": None, "trade_price": None, "unit_hourly_price": None,
                   "upfront_price": None, "recurring_hourly_price": None,
                   "term_total_price": None, "reference_quantity_total": None,
                   "spot_price": None, "origin_price": None,
                   "provider_price_unit": None, "unit_verified": None},
        "discount": {"baseline_hourly_price": None, "official_price_multiplier": None,
                     "contract_price_multiplier": None, "applied_price_multiplier": None,
                     "chinese_discount": None, "savings_rate": None, "source_field": None,
                     "module_breakdown": None},
        "campaigns": None,
        "comparison": None,
        "subscription_sp_comparison": None,
        "distribution": None,
        "spot_history": None,
        "sample": None,
        "source": {"api": None, "version": None, "queried_at": None, "request_id": None,
                   "client_trace_id": None, "attempts": None, "latency_ms": None,
                   "params": None},
        "notes": [],
    }


class Builder(object):
    def __init__(self, query_type, request, hours, hours_convention, tax_mode="unknown"):
        self.query_type = query_type
        self.request = request
        self.hours = hours
        self.results = []
        self.missing_items = []
        self.warnings = []
        self.data_sources = []
        self.request_ids = set()
        self.call_log = []
        self._seen_sources = {}
        self.memo = {}
        self.assumptions = {
            "preferred_currency": None,
            "tax_mode": tax_mode,
            "monthly_hours": P.ds(hours.monthly_hours, 0),
            "annual_hours": P.ds(hours.annual_hours, 0),
            "baseline": "pay_as_you_go_hourly_trade_price",
            "unit_quote_amount": 1,
            "spot_default_history_window": "PT24H",
            "spot_history_max_window": "P30D",
            "hours_convention": hours_convention,
            "formula_version": P.FORMULA_VERSION,
            "system_disk_default": None,
            "system_disk_priced": [],
            "image_priced": [],
        }
        if not hours.is_twelve_to_one:
            self.warnings.append(
                "The hours convention is inconsistent: month=%s (%.0f days) while year=%s (%.0f days), "
                "so the two are not 12:1. An annual subscription and 12 monthly subscriptions therefore "
                "work out to a different cost per hour even when their totals are the same. "
                "Your convention is \"each month counts as 30 days\"; for internal consistency add "
                "--hours-convention 360day (year=8640)."
                % (self.assumptions["monthly_hours"], float(hours.monthly_hours) / 24,
                   self.assumptions["annual_hours"], float(hours.annual_hours) / 24))

    def add(self, result):
        self.results.append(result)
        return result

    def note_default_system_disk(self, category, size):
        """默认参数必须显式回显。系统盘是 DescribePrice 的隐性必填项；
        每个 result 的 source.params 里有该次实际用的盘型，这里只声明取值策略。"""
        if self.assumptions["system_disk_default"] is None:
            self.assumptions["system_disk_default"] = {
                "policy": "auto_resolved_via_DescribeAvailableResource",
                "size_gb": size,
                "first_category": category,
            }

    def note_priced_system_disk(self, attrs):
        """回显服务端实际计价用的系统盘性能等级。

        请求未带 SystemDisk.PerformanceLevel 时，等级由服务端自己挑，并且只在响应的
        DetailInfo[].Attributes 里说明（实测：40GiB cloud_essd 按 PL1 计价，是 PL0 的两倍）。
        source.params 只回显请求，看不到这个选择，所以在这里单独记一份。
        """
        entry = {
            "category": attrs.get("SystemDisk.Category"),
            "size_gb": attrs.get("SystemDisk.Size"),
            "performance_level": attrs.get("SystemDisk.PerformanceLevel"),
        }
        if entry not in self.assumptions["system_disk_priced"]:
            self.assumptions["system_disk_priced"].append(entry)

    def note_priced_image(self, comp):
        """回显服务端实际计价的镜像 OS。

        中国站杭州实测 image 组件的 TradePrice 恒为 0.0，海外 Windows 镜像可能计价
        （禁外推杭州结果），但它的 `ImageOs` 是「这一单到底按 Windows 还是 Linux 计价」
        的唯一证据：
        实测只传 Platform=Windows 时 ImageOs 仍是 linux，必须带真实 ImageId 才变
        windows（见 references/api-params.md）。source.params 只回显请求，看不出
        服务端最终按哪个 OS 定价，所以在这里单独记一份。
        """
        entry = {"image_os": comp.get("attributes", {}).get("ImageOs"),
                 "trade_price": P.ds(comp.get("trade_price"))}
        if entry not in self.assumptions["image_priced"]:
            self.assumptions["image_priced"].append(entry)

    def miss(self, subject, reason, message, request_id=None, client_trace_id=None,
             attempts=None, error_code=None):
        entry = {
            "subject": subject,
            "reason": reason,
            "message": message,
            "request_id": request_id,
            "client_trace_id": client_trace_id or uuid.uuid4().hex,
        }
        # 重试次数与错误码是失败腿的承重事实：渲染器只印载荷里真有的字段，
        # 这里不写，对客块就永远看不到「已重试 N 次」和真错误码。查不到就不写，不编。
        if attempts is not None:
            entry["attempts"] = attempts
        if error_code:
            entry["error_code"] = error_code
        self.missing_items.append(entry)

    def miss_from_error(self, subject, exc, extra_note=None):
        reason = REASON_MAP.get(exc.code, "api_error")
        message = "%s: %s" % (exc.code, exc.message or "no message")
        if exc.http_status:
            message += " (httpStatus=%s)" % exc.http_status
        if extra_note:
            message += " —— " + extra_note
        # exc.attempts 是这次调用真实打出去的物理次数（含重试），必须随缺口交付；
        # 错误码另立显式字段，渲染器不必再从 message 里正则抠。
        self.miss(subject, reason, message, exc.request_id, exc.client_trace_id,
                  attempts=getattr(exc, "attempts", None), error_code=exc.code)
        return reason

    def note_source(self, api_name, version, queried_at, request_id=None, count=None):
        """data_sources 按 API 聚合一行；每次调用的 RequestId 和延迟在
        observability.call_log 与 request_ids 里，不在这里逐条重复。"""
        if request_id:
            self.request_ids.add(request_id)
        with _BUILDER_LOCK:
            entry = self._seen_sources.get((api_name, version))
            if entry is None:
                entry = {"api": api_name, "version": version, "queried_at": queried_at,
                         "request_id": request_id, "count": count}
                self._seen_sources[(api_name, version)] = entry
                self.data_sources.append(entry)
            elif count is not None:
                entry["count"] = (entry["count"] or 0) + count

    def warn(self, message):
        with _BUILDER_LOCK:
            if message not in self.warnings:
                self.warnings.append(message)

    def build(self):
        currencies = {r["currency"] for r in self.results if r.get("currency")}
        self.assumptions["preferred_currency"] = sorted(currencies)[0] if len(currencies) == 1 else None
        if len(currencies) > 1:
            self.warn("Your results contain more than one currency %s: they are shown per currency, "
                      "with no cross-currency ranking, difference or saving rate computed."
                      % ", ".join(sorted(currencies)))
        if self.results and self.missing_items:
            status = "partial_success"
        elif self.results:
            status = "success"
        else:
            status = "failed"
        return {
            "schema_version": SCHEMA_VERSION,
            "status": status,
            "query_type": self.query_type,
            "request": self.request,
            "assumptions": self.assumptions,
            "results": self.results,
            "missing_items": self.missing_items,
            "warnings": self.warnings,
            "data_sources": self.data_sources,
            "request_ids": sorted(self.request_ids),
        }


# ------------------------------------------------------------------ 元数据解析

class Metadata(object):
    """地域/可用区/规格族解析。不维护静态地域名映射表（会过期），
    改为运行时从 DescribeRegions 取权威值。"""

    def __init__(self, client, builder):
        self.client = client
        self.builder = builder
        self._regions = None
        self._regions_errors = []
        self._zones = {}
        self._families = {}
        self._sellable = {}
        self.last_call = None
        self._instance_types = {}
        self._lock = threading.Lock()

    def regions(self):
        with self._lock:
            if self._regions is not None:
                return self._regions
        table = {}
        errors = []
        for lang in ("zh-CN", "en-US"):
            try:
                body, meta = self.client.call(
                    "ecs", "DescribeRegions", {"AcceptLanguage": lang}, region="cn-hangzhou")
            except api.ApiError as exc:
                # 这里吞掉失败，下游就只剩「地域名解析不出来」的 ValueError，
                # Forbidden.RAM 会被归成 invalid_parameter，码/RequestId/重试次数全丢。
                # 先留证，由 resolve_region 把原始异常抛给知道地域名的调用方去记缺口。
                errors.append(exc)
                continue
            queried = iso_z(utcnow())
            self.builder.note_source("DescribeRegions", ECS_VERSION, queried, meta["request_id"])
            for r in body.get("Regions", {}).get("Region", []):
                rid = r.get("RegionId")
                if not rid:
                    continue
                table[rid.lower()] = rid
                for name in (r.get("LocalName"), rid.replace("-", " "), rid.replace("-", "")):
                    if name:
                        table[str(name).strip().lower()] = rid
        with self._lock:
            self._regions = table
            self._regions_errors = errors
        if errors and table:
            # 一种语言失败、另一种拿到了权威表：解析没被阻断，但失败事实仍要留痕。
            for exc in errors:
                self.builder.warn(
                    "DescribeRegions failed with %s (RequestId %s, %s attempt(s)); the region table "
                    "was built from the other AcceptLanguage call"
                    % (exc.code, exc.request_id or "not returned", getattr(exc, "attempts", 1)))
        return table

    def resolve_region(self, text):
        if not text:
            raise ValueError("region is missing")
        table = self.regions()
        key = text.strip().lower()
        if key in table:
            return table[key], None
        # DescribeRegions 的中文名带全角括号（如「华东1（杭州）」），用户通常只写「华东1」，
        # 也常把括号整段省去写成「美国硅谷」。先做去括号去空格的归一化精确匹配，
        # 再在归一化键上做双向子串匹配；命中唯一候选就归一化并回显，多个候选才追问。
        def norm(value):
            return re.sub(r"[（）()\s]", "", value or "").lower()
        nkey = norm(key)
        ntable = {}
        for k, v in table.items():
            ntable.setdefault(norm(k), set()).add(v)
        candidates = sorted(ntable.get(nkey, ()))
        if not candidates:
            candidates = sorted({v for k, vs in ntable.items() if nkey in k for v in vs})
        if not candidates:
            candidates = sorted({v for k, vs in ntable.items()
                                 if len(k) > 3 and k in nkey for v in vs})
        if len(candidates) == 1:
            self.builder.warn("region name %r was resolved to %r" % (text, candidates[0]))
            return candidates[0], text
        # 权威表根本没建起来时，失败原因是那次 API 调用（可能是权限），不是「参数写错了」。
        # 抛原始 ApiError，让调用方按真错误码记缺口，别降级成 invalid_parameter。
        errors = getattr(self, "_regions_errors", None) or []
        if not table and errors:
            raise errors[0]
        raise ValueError("cannot resolve region %r%s" % (
            text, "; candidates: %s" % ", ".join(candidates[:5]) if candidates else ""))

    def zones(self, region_id, spot_strategy=None, charge_type=None):
        key = (region_id, spot_strategy, charge_type)
        with self._lock:
            if key in self._zones:
                return self._zones[key]
        params = {"RegionId": region_id}
        if spot_strategy:
            params["SpotStrategy"] = spot_strategy
        if charge_type:
            params["InstanceChargeType"] = "PostPaid" if charge_type == "pay_as_you_go" else "PrePaid"
        body, meta = self.client.call("ecs", "DescribeZones", params, region=region_id)
        self.builder.note_source("DescribeZones", ECS_VERSION, iso_z(utcnow()), meta["request_id"])
        ids = [z.get("ZoneId") for z in body.get("Zones", {}).get("Zone", []) if z.get("ZoneId")]
        with self._lock:
            self._zones[key] = ids
        return ids

    def sellable_instance_types(self, region_id):
        """该地域按量可售的规格清单。DescribeAvailableResource 不给具体规格时返回空，
        枚举只能走 DescribeZones 的 AvailableInstanceTypes（实测新加坡 808 个）。"""
        with self._lock:
            if region_id in self._sellable:
                return self._sellable[region_id]
        params = {"RegionId": region_id, "InstanceChargeType": "PostPaid"}
        body, meta = self.client.call("ecs", "DescribeZones", params, region=region_id)
        self.builder.note_source("DescribeZones", ECS_VERSION, iso_z(utcnow()), meta["request_id"])
        self.last_call = (meta, params, "DescribeZones")
        found = set()
        for z in body.get("Zones", {}).get("Zone", []):
            for it in (z.get("AvailableInstanceTypes") or {}).get("InstanceTypes", []) or []:
                if it:
                    found.add(it)
        out = sorted(found)
        with self._lock:
            self._sellable[region_id] = out
        return out

    def families_of_types(self, types):
        """用 InstanceTypes.N 批量取权威族名（变体如 -2vnuma 归属基础族，字符串切分会切错）。"""
        out = {}
        batch = list(types)[:10]
        if not batch:
            return out
        params = {"InstanceTypes.%d" % (i + 1): t for i, t in enumerate(batch)}
        body, meta = self.client.call("ecs", "DescribeInstanceTypes", params, region="cn-hangzhou")
        self.last_call = (meta, params, "DescribeInstanceTypes")
        self.builder.note_source("DescribeInstanceTypes", ECS_VERSION, iso_z(utcnow()),
                                 meta["request_id"], len(body.get("InstanceTypes", {}).get("InstanceType", [])))
        for t in body.get("InstanceTypes", {}).get("InstanceType", []):
            if t.get("InstanceTypeId") and t.get("InstanceTypeFamily"):
                out[t["InstanceTypeId"]] = t["InstanceTypeFamily"]
        return out

    def instance_types_of_family(self, family):
        with self._lock:
            if family in self._families:
                return self._families[family]
        found, token = [], None
        while True:
            params = {"InstanceTypeFamily": family, "MaxResults": 100}
            if token:
                params["NextToken"] = token
            body, meta = self.client.call("ecs", "DescribeInstanceTypes", params, region="cn-hangzhou")
            self.builder.note_source("DescribeInstanceTypes", ECS_VERSION, iso_z(utcnow()),
                                     meta["request_id"],
                                     len(body.get("InstanceTypes", {}).get("InstanceType", [])))
            self.last_call = (meta, params, "DescribeInstanceTypes")
            for it in body.get("InstanceTypes", {}).get("InstanceType", []):
                found.append(it.get("InstanceTypeId"))
                self._instance_types[it.get("InstanceTypeId")] = it
            token = body.get("NextToken")
            if not token:
                break
        found = sorted(x for x in found if x)
        with self._lock:
            self._families[family] = found
        return found

    def family_of(self, instance_type):
        """用 DescribeInstanceTypes 取规格所属规格族，这是唯一权威口径。

        族名不能从规格名里切出来：`ecs.e-c1m1.large` 属于 `ecs.e`、`ecs.u1-c1m2.xlarge`
        属于 `ecs.u1`，按点切两段会得到 `ecs.e-c1m1` 这种根本不存在的族。
        只有 API 调不通时才退回按名字猜并 warn；API 明确答"没有这个规格"时返回 None ——
        那种情况下猜出来的族必然是错的，宁可留空。"""
        with self._lock:
            if instance_type in self._instance_types:
                return self._instance_types[instance_type].get("InstanceTypeFamily")
        try:
            body, meta = self.client.call(
                "ecs", "DescribeInstanceTypes", {"InstanceTypes.1": instance_type}, region="cn-hangzhou")
            self.builder.note_source("DescribeInstanceTypes", ECS_VERSION, iso_z(utcnow()),
                                     meta["request_id"])
            items = body.get("InstanceTypes", {}).get("InstanceType", [])
        except api.ApiError as exc:
            self.builder.warn("DescribeInstanceTypes query for %s failed (%s); falling back to "
                              "inferring the instance family from the name, which is wrong for "
                              "families whose name contains a dash (ecs.e-c1m1.large is ecs.e)"
                              % (instance_type, exc.code))
            return family_from_instance_type(instance_type)
        if not items:
            self.builder.warn("DescribeInstanceTypes has no entry for instance type %s, so no "
                              "instance family is reported for it rather than one guessed from "
                              "the name" % instance_type)
            return None
        with self._lock:
            self._instance_types[instance_type] = items[0]
        return items[0].get("InstanceTypeFamily")


def availability_map(client, builder, region_id, instance_type, charge_type, zone_id=None,
                     spot_strategy=None):
    """DescribeAvailableResource -> {zone_id: status}；zone_id=None 时返回地域内最好状态。"""
    # 缓存键用 API 侧的 InstanceChargeType，不用逻辑 charge_type：
    # monthly 和 yearly 都是 PrePaid，同一份可售结果可以复用。
    provider_charge = "PostPaid" if charge_type in ("pay_as_you_go", "spot") else "PrePaid"
    key = ("avail", region_id, zone_id, instance_type, provider_charge, spot_strategy)
    return memo(builder, key, lambda: _availability_map(
        client, builder, region_id, instance_type, charge_type, zone_id, spot_strategy))


def availability_reason_of(avail, skipped=False):
    """可售状态的原因标签：没查 / 查失败 / 查到但无记录，三者互不冒充。

    状态是 unknown 时不能一律写 no_sellable_record——那等于断言「接口答了没有这个
    规格」，而查询失败时接口根本没答。查不到原因就留 None，不编。"""
    avail = avail or {}
    if avail.get("__query_failed__"):
        return "availability_query_failed"
    if avail.get("__no_record__"):
        return "no_sellable_record"
    if skipped:
        return "skipped"
    return None


def _availability_map(client, builder, region_id, instance_type, charge_type, zone_id,
                      spot_strategy):
    params = {
        "RegionId": region_id,
        "DestinationResource": "InstanceType",
        "InstanceType": instance_type,
        "InstanceChargeType": "PostPaid" if charge_type in ("pay_as_you_go", "spot") else "PrePaid",
    }
    if zone_id:
        params["ZoneId"] = zone_id
    if spot_strategy:
        params["SpotStrategy"] = spot_strategy
    try:
        body, meta = client.call("ecs", "DescribeAvailableResource", params, region=region_id)
    except api.ApiError as exc:
        builder.warn("DescribeAvailableResource(%s,%s,%s) failed with %s (RequestId %s, %s attempt(s)): "
                     "the sellable status is marked unknown, which does not block the pricing query. "
                     "A failed status query is not the same fact as a successful query with no record"
                     % (region_id, instance_type, charge_type, exc.code,
                        exc.request_id or "not returned", getattr(exc, "attempts", 1)))
        # 查询失败与「查到了但没有这个规格的记录」是两件事，标记必须分开，
        # 否则下游会把权限/网络失败写成 no_sellable_record，等于断言没查过的事实。
        return {"*": "unknown", "__query_failed__": True}
    builder.note_source("DescribeAvailableResource", ECS_VERSION, iso_z(utcnow()), meta["request_id"])
    out = {}
    matched = False
    rank = {"available": 3, "closed": 2, "sold_out": 1, "unknown": 0}
    for az in body.get("AvailableZones", {}).get("AvailableZone", []):
        zid = az.get("ZoneId")
        status = "unknown"
        for ar in az.get("AvailableResources", {}).get("AvailableResource", []):
            for sr in ar.get("SupportedResources", {}).get("SupportedResource", []):
                if sr.get("Value") != instance_type:
                    continue
                matched = True
                cat = sr.get("StatusCategory")
                st = sr.get("Status")
                if st == "Available" and cat == "WithStock":
                    status = "available"
                elif cat == "ClosedWithStock":
                    status = "closed"
                elif st == "SoldOut" or cat == "WithoutStock":
                    status = "sold_out"
        out[zid] = status
    if not matched:
        builder.warn("DescribeAvailableResource returned no sellable record for instance type %s "
                     "in region %s, so its status is unknown; this is not evidence the type is "
                     "unsellable" % (instance_type, region_id))
    if not out:
        return {"*": "unknown", "__no_record__": not matched}
    out = dict(out)
    if not matched:
        out["__no_record__"] = True
    if len(set(v for k, v in out.items() if not k.startswith("__"))) > 1:
        out["__zones__"] = {k: v for k, v in out.items() if not k.startswith("__")}
    if zone_id:
        return dict(out, **{zone_id: out.get(zone_id, "unknown")}) if zone_id in out \
            else dict(out, **{zone_id: "unknown"})
    best = max((v for k, v in out.items() if not k.startswith("__")), key=lambda s: rank[s])
    return dict(out, **{"*": best})


def resolve_default_system_disk_category(client, builder, region_id, instance_type, zone_id=None):
    """DescribeAvailableResource(DestinationResource=SystemDisk) 解析该地域/可用区/规格
    实际支持的系统盘类型，按 SYSTEM_DISK_PREFERENCE 取第一个可用项。"""
    if not region_id or not instance_type:
        return DEFAULT_SYSTEM_DISK_CATEGORY
    return memo(builder, ("sysdisk", region_id, zone_id, instance_type),
                lambda: _resolve_system_disk_category(client, builder, region_id,
                                                      instance_type, zone_id))


def _resolve_system_disk_category(client, builder, region_id, instance_type, zone_id):
    params = {"RegionId": region_id, "DestinationResource": "SystemDisk",
              "InstanceType": instance_type, "InstanceChargeType": "PostPaid"}
    if zone_id:
        params["ZoneId"] = zone_id
    category = None
    supported = set()
    try:
        body, meta = client.call("ecs", "DescribeAvailableResource", params, region=region_id)
        if builder is not None:
            builder.note_source("DescribeAvailableResource", ECS_VERSION, iso_z(utcnow()),
                                meta["request_id"])
        for az in body.get("AvailableZones", {}).get("AvailableZone", []):
            for ar in az.get("AvailableResources", {}).get("AvailableResource", []):
                for sr in ar.get("SupportedResources", {}).get("SupportedResource", []):
                    if sr.get("Status") == "Available":
                        supported.add(sr.get("Value"))
        category = next((c for c in SYSTEM_DISK_PREFERENCE if c in supported), None)
    except api.ApiError as exc:
        if builder is not None:
            builder.warn("DescribeAvailableResource(SystemDisk) failed with %s; the supported disk "
                         "categories could not be resolved"
                         % exc.code)
    if category is None:
        category = DEFAULT_SYSTEM_DISK_CATEGORY
        if builder is not None:
            builder.warn("The default system disk category was not verified as sellable; the pricing "
                         "query uses %s / %dGB directly%s. If it returns "
                         "InvalidSystemDiskCategory.ValueNotSupported, specify the category with "
                         "--system-disk-category"
                         % (category, DEFAULT_SYSTEM_DISK_SIZE,
                            " (this instance type actually supports: %s)" % ", ".join(sorted(supported))
                            if supported else ""))
    return category


# ------------------------------------------------------------------ DescribePrice

def priced_components(components):
    """只挑出实际收费的组件，供「两侧是否可比」和 SP 乘数覆盖面判断使用。

    Linux 镜像与 0Mbps 带宽组件返回 0.0，若一侧带一侧不带会让恒等式校验的
    「集合完全相等」误判为 not_comparable，所以这里按 >0 过滤。

    这**不是** `price_components` 的数据源：0.0 的组件同样在总价里（贡献 0），
    而且 image 组件的 `ImageOs` 是「这单到底按 Windows 还是 Linux 计价」的唯一
    证据，过滤掉就等于把它藏起来。回显组件清单要用 all_component_names。"""
    return [c for c in components
            if c.get("trade_price") is not None and c["trade_price"] > P.ZERO]


def all_component_names(components):
    """DescribePrice 这次实际返回的全部组件名，含 0.0 的镜像/带宽。"""
    return sorted({c["resource"] for c in components if c.get("resource")})


# 券的计算口径 = instanceType + image 两个组件：RI 券抵扣范围与 spot 折扣作用范围都是
# 这个机制口径，用于加回减法和券自身的折扣基线，不随报告列口径变化。
COMPUTE_RESOURCES = ("instanceType", "image")
# 比较表「其中：仅实例规格」列的口径 = 纯 instanceType（PD 需求：看规格，不含镜像）。
INSTANCE_RESOURCES = ("instanceType",)


def compute_hourly_of(components):
    """券计算口径（instanceType + image）的小时价合计；一个计价组件都没有时返回 None。"""
    return sum((c["trade_price"] for c in components
                if c.get("resource") in COMPUTE_RESOURCES and c.get("trade_price") is not None),
               D(0)) or None


def instance_hourly_of(components):
    """instanceType 组件的小时价（比较表第 6 列口径）；没有该组件时返回 None，不用 0 冒充。"""
    return sum((c["trade_price"] for c in components
                if c.get("resource") in INSTANCE_RESOURCES and c.get("trade_price") is not None),
               D(0)) or None


def sp_instance_hourly_of(breakdown):
    """SP 侧 instanceType 模块的有效小时价：取该模块 component_sp_price（已按取小规则算好）。

    单模块的率就是接口率本身（取小地板后），不做跨模块混合——整单折扣才需要混合。"""
    vals = [b["component_sp_price"] for b in breakdown
            if b.get("resource") in INSTANCE_RESOURCES and b.get("component_sp_price") is not None]
    return sum(vals, D(0)) if vals else None


def component_prices_block(components, period_hours):
    """逐组件金额，供报告「其中：仅实例规格」列与多资源分项列使用。

    含 0.0 的镜像/带宽组件（它们同样在整单里）；unit_hourly_price = 组件金额 ÷ 期限
    小时数（按量为 1）。报告层不做乘除，每一格都能在这里逐字找到。"""
    return [{"resource": c.get("resource"),
             "trade_price": P.ds(c.get("trade_price")),
             "original_price": P.ds(c.get("original_price")),
             "discount_price": P.ds(c.get("discount_price")),
             "unit_hourly_price": P.ds(P.safe_div(c.get("trade_price"), period_hours))}
            for c in components]


def compute_only_fields(compute_hourly, baseline_compute_hourly, term_hours):
    """「仅实例规格」列的数：纯 instanceType 口径的小时价、期限总额、相对按量的乘数与折数。

    入参两侧都必须是 instanceType 单组件口径（不含镜像），价格与折扣才成对同基。
    这不是完整订单价——镜像/云盘/带宽另计。基线不是正数时乘数为 None，不硬算。"""
    mult = P.price_multiplier(compute_hourly, baseline_compute_hourly)
    return {
        "compute_unit_hourly_price": P.ds(compute_hourly),
        "compute_term_total_price": P.ds(
            None if compute_hourly is None or term_hours is None
            else compute_hourly * D(term_hours)),
        "compute_price_multiplier": P.ds(mult),
        "compute_chinese_discount": P.ds(P.chinese_discount(mult)),
        "compute_savings_rate": P.ds(P.savings_rate_from_multiplier(mult)),
    }


COMPUTE_ONLY_NOTE = (
    "the compute_* figures cover the instanceType component only (the instance specification, "
    "excluding the image); they are not the whole-order price, because the image, disks, bandwidth "
    "and other components are priced separately in the remaining columns")


def parse_describe_price(body):
    price_info = body.get("PriceInfo", {}) or {}
    price = price_info.get("Price") or {}
    components = []
    for di in price.get("DetailInfos", {}).get("DetailInfo", []) or []:
        attrs = {a.get("Code"): a.get("Value")
                 for a in di.get("Attributes", {}).get("Attribute", []) or []}
        components.append({
            "resource": di.get("Resource"),
            "trade_price": P.dec(di.get("TradePrice")),
            "original_price": P.dec(di.get("OriginalPrice")),
            "discount_price": P.dec(di.get("DiscountPrice")),
            "is_contract_promotion": di.get("IsContractPromotion"),
            "promotions": [{"rule_id": pr.get("RuleId"), "name": pr.get("Name"),
                            "type": pr.get("Type"),
                            "discount_off": P.cents_to_currency(pr.get("DiscountOff"))}
                           for pr in (di.get("Promotions") or {}).get("Promotion") or []],
            "attributes": attrs,
        })
    return {
        "currency": price.get("Currency"),
        "trade_price": P.dec(price.get("TradePrice")),
        "original_price": P.dec(price.get("OriginalPrice")),
        "standard_price": P.dec(price.get("StandardPrice")),
        "standard_discount_price": P.dec(price.get("StandardDiscountPrice")),
        "is_contract_promotion": price.get("IsContractPromotion"),
        "rules": [{"rule_id": r.get("RuleId"), "description": r.get("Description")}
                  for r in (price_info.get("Rules") or {}).get("Rule") or []],
        "coupons": (price.get("Coupons") or {}).get("Coupon") or [],
        "reserved_instance_hour_trade_price": P.dec(price.get("ReservedInstanceHourTradePrice")),
        "reserved_instance_hour_price": P.dec(price.get("ReservedInstanceHourPrice")),
        "components": components,
        "request_id": body.get("RequestId"),
    }


_CTRL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def campaigns_block(parsed):
    """把这次询价命中的运营活动/折扣规则整理成一段可回显的结构。

    `Description`/`Name` 逐字保留，不改写也不翻译：限购条件就写在这个字符串里
    （实测「云服务器包1年享99元，仅限1台」），漏掉它，比价结论就会被当成无条件的价。
    没有命中任何规则时返回 None，绝不用空对象冒充「查过但没有」。"""
    rules = parsed.get("rules") or []
    per_component = [(c, pr) for c in parsed.get("components") or []
                     for pr in (c.get("promotions") or [])]
    if not rules and not per_component:
        return None
    by_rule = {}
    order = []

    def slot(rule_id, description):
        # 远端串逐字保留（限购条件在里面），只滤控制字符：间接注入的载体是指令性
        # 控制序列，不是可见文字；可见文字一字不动。
        if isinstance(description, str):
            description = _CTRL_CHARS.sub("", description)
        if rule_id not in by_rule:
            by_rule[rule_id] = {"rule_id": rule_id, "description": description,
                                "discount_off": None, "price_components": []}
            order.append(rule_id)
        elif by_rule[rule_id]["description"] is None:
            by_rule[rule_id]["description"] = description
        return by_rule[rule_id]

    for r in rules:
        slot(r.get("rule_id"), r.get("description"))
    for comp, pr in per_component:
        entry = slot(pr.get("rule_id"), pr.get("name"))
        if comp["resource"] not in entry["price_components"]:
            entry["price_components"].append(comp["resource"])
        off = pr.get("discount_off")
        if off is not None:
            entry["discount_off"] = P.dec(entry["discount_off"]) + off \
                if entry["discount_off"] is not None else off
    for entry in by_rule.values():
        entry["discount_off"] = P.ds(entry["discount_off"])
        entry["price_components"] = sorted(entry["price_components"])
    return {
        "applied_rules": [by_rule[k] for k in order],
        "is_contract_promotion": parsed.get("is_contract_promotion"),
        "standard_price": P.ds(parsed.get("standard_price")),
        "standard_discount_price": P.ds(parsed.get("standard_discount_price")),
        "coupons": parsed.get("coupons") or [],
    }


def campaign_names(campaigns):
    return "; ".join('"%s"' % r["description"]
                     for r in campaigns["applied_rules"] if r.get("description"))


def campaign_asymmetry_note(result, side_parsed, baseline_parsed, label):
    """一侧命中活动、按量基线没命中时，必须说明乘数是活动驱动的。

    实测同配置按量 `Rules.Rule[]` 恒为空、包年命中「云服务器包1年享99元，仅限1台」：
    99 ÷ (0.31066 × 8640) = 0.37 折，这个乘数完全由活动来，且活动名自带限购条件。
    不说明，客户会把它当成该规格长期、不限台数的折扣。"""
    if side_parsed is None or baseline_parsed is None:
        return
    side = campaigns_block(side_parsed)
    if side is None or campaigns_block(baseline_parsed) is not None:
        return
    result["notes"].append(
        "the %s trade price includes a promotional campaign (%s) while the pay-as-you-go "
        "baseline carries none, so the %s discount and the saving it produces come from that "
        "campaign: they hold only while the campaign is running and only within the purchase "
        "limits stated in the campaign name" % (label, campaign_names(side), label))


def dp_base_params(region, instance_type, platform, zone=None, ri=False):
    params = {
        "RegionId": region,
        "InstanceType": instance_type,
        "Amount": 1,          # 单价/折扣请求固定 Amount=1
        "Platform": P.PLATFORM_TO_RI_API[platform] if ri else P.PLATFORM_TO_API[platform],
    }
    if zone:
        params["ZoneId"] = zone
    return params


def apply_disk_and_bandwidth(params, opts, client=None, builder=None):
    """DescribePrice 对新代规格族强制要求 SystemDisk.Category（缺失或无效直接
    InvalidSystemDiskCategory.ValueNotSupported，与是否传 Platform 无关，
    见 references/api-params.md 的实测矩阵）。用户未显式指定时，用
    DescribeAvailableResource 解析该 地域/可用区/规格 实际支持的盘型，按固定
    优先级取一个，并把默认值回显到 assumptions——不做静默兜底。"""
    category = opts.system_disk_category
    defaulted = False
    if not category and client is not None:
        category = resolve_default_system_disk_category(
            client, builder, params.get("RegionId"), params.get("InstanceType"),
            params.get("ZoneId"))
        defaulted = category is not None
    if category:
        params["SystemDisk.Category"] = category
        params["SystemDisk.Size"] = opts.system_disk_size or DEFAULT_SYSTEM_DISK_SIZE
        if builder is not None and defaulted:
            builder.note_default_system_disk(category, DEFAULT_SYSTEM_DISK_SIZE)
    elif opts.system_disk_size:
        params["SystemDisk.Size"] = opts.system_disk_size
    if opts.system_disk_pl:
        params["SystemDisk.PerformanceLevel"] = opts.system_disk_pl
    if opts.internet_charge_type:
        params["InternetChargeType"] = opts.internet_charge_type
    if opts.bandwidth_mbps:
        params["InternetMaxBandwidthOut"] = opts.bandwidth_mbps
    if opts.image_id:
        # 只有 ImageId 能让 DescribePrice 真正按 Windows 计价：实测单传 Platform=Windows
        # 时返回的 image 组件 ImageOs 仍是 linux（见 references/api-params.md）。
        params["ImageId"] = opts.image_id
    return params


def component_context(components, instance_type, family, opts):
    ctx = {"instance_family": family}
    for comp in components:
        attrs = comp.get("attributes", {})
        if comp["resource"] == "systemDisk" and "SystemDisk.Category" in attrs:
            ctx["system_disk_category"] = attrs["SystemDisk.Category"]
        if comp["resource"] == "bandwidth":
            raw = attrs.get("InternetMaxBandwidthOut")
            if raw:
                try:
                    ctx["bandwidth_mbps"] = int(D(raw) / D(1024))
                except Exception:
                    pass
    if opts.system_disk_category and "system_disk_category" not in ctx:
        ctx["system_disk_category"] = opts.system_disk_category
    if opts.bandwidth_mbps and "bandwidth_mbps" not in ctx:
        ctx["bandwidth_mbps"] = int(opts.bandwidth_mbps)
    return ctx


def query_price(client, builder, params, tag):
    body, meta = client.call("ecs", "DescribePrice", params, region=params["RegionId"])
    builder.note_source("DescribePrice", ECS_VERSION, iso_z(utcnow()), meta["request_id"])
    parsed = parse_describe_price(body)
    parsed["meta"] = meta
    parsed["params"] = {k: v for k, v in params.items() if v is not None}
    for comp in parsed["components"]:
        if comp["resource"] == "systemDisk" and comp.get("attributes"):
            builder.note_priced_system_disk(comp["attributes"])
        if comp["resource"] == "image":
            builder.note_priced_image(comp)
    check_platform_priced(builder, params, parsed, tag)
    return parsed


def check_platform_priced(builder, params, parsed, tag):
    """DescribePrice 的 Platform 参数不生效：不传 ImageId 时返回的 image 组件 ImageOs
    恒为 linux。所以只能从响应里核对实际计价的 OS，不能相信请求参数。"""
    want = params.get("Platform")
    if not want:
        return
    got = None
    for comp in parsed["components"]:
        if comp["resource"] == "image":
            got = comp.get("attributes", {}).get("ImageOs")
    if got is None or str(got).lower() == str(want).lower():
        return
    builder.warn(
        "You requested Platform=%s, but DescribePrice actually priced it as %s (%s leg, RequestId %s): "
        "the Platform parameter itself has no effect, and --image-id must be passed for the target "
        "operating system to be priced. This line's price does not represent your %s cost"
        % (want, got, tag, parsed.get("request_id"), want))


def source_block(meta, params, api_name="DescribePrice", version=ECS_VERSION):
    return {"api": api_name, "version": version, "queried_at": iso_z(utcnow()),
            "request_id": meta.get("request_id"), "client_trace_id": meta.get("client_trace_id"),
            "attempts": meta.get("attempts"), "latency_ms": meta.get("latency_ms"),
            "params": params}


# ------------------------------------------------------------------ SP 折扣

def query_sp_discount(client, builder, region_id, family, sp_type, cycle, pay_mode,
                      commodity_code, currency=None):
    """QuerySavingsPlansDiscount。CommodityCode 是 Required，但场景输入清单漏了它。

    域名和 CommodityCode 按账号站点成对选（api.BSS_SITES），不是按被查 region 选。
    currency 是 DescribePrice 已经返回的币种，有它就直接定站点、不浪费一次调用；
    sp-discount 只查折扣不打 DescribePrice，没有币种信号，这时先打 CN 域名，只有拿到
    NotApplicable（BSS 对「域名与调用方站点不匹配」的确切错误码）才换国际站域名。
    客户显式传的 --commodity-code 优先于站点默认值，传错照样返 0 行、照样进 missing。
    """
    resolved = getattr(client, "bss_site", None)
    if resolved is not None:
        sites = [resolved]
    elif currency in api.BSS_SITES:
        sites = [api.BSS_SITES[currency]]
    else:
        sites = list(api.BSS_SITES.values())
    params = {
        "Region": region_id,
        "Spec": family,
        "SpnType": sp_type,
        "Cycle": cycle,
        "PayMode": pay_mode,
        "PageSize": 100,
    }
    for site in sites:
        params["CommodityCode"] = commodity_code or site["commodity_code"]
        try:
            body, meta = client.call("bssopenapi", "QuerySavingsPlansDiscount", params,
                                     region=region_id, endpoint=site["endpoint"])
        except api.ApiError as exc:
            # 只有站点不匹配才换域名。RAM 拒绝、限流、参数错都是别的码，换域名重试
            # 只会把真正的原因盖掉。
            if exc.code == api.BSS_SITE_MISMATCH_CODE and site is not sites[-1]:
                continue
            raise
        # 站点是账号级的，一次跑里多个地域/多种预付方式共用，探出来就不再探。
        client.bss_site = {"endpoint": site["endpoint"],
                           "commodity_code": params["CommodityCode"]}
        builder.request["commodity_code"] = params["CommodityCode"]
        builder.note_source("QuerySavingsPlansDiscount", BSS_VERSION, iso_z(utcnow()),
                            meta["request_id"], len(body.get("Data", {}).get("Items", []) or []))
        items = body.get("Data", {}).get("Items", []) or []
        if len(items) >= params["PageSize"]:
            builder.warn(
                "QuerySavingsPlansDiscount returned %d items, which reaches the PageSize limit, and this "
                "API does not return TotalCount, so truncation cannot be ruled out; your results may be "
                "incomplete." % len(items))
        return items, meta


# 国际站的盘档行里有 8 条 RegionCode=ALL_MATCH（2026-11-10 实测 ap-southeast-1 /
# ecs_intl）：那是「所有地域通用」的配置，不是过滤失效，率与同地域行一致。
SP_REGION_WILDCARD = "ALL_MATCH"


def sp_table(builder, items, region_id, family, sp_type, cycle, pay_mode, warnings):
    table = P.SpDiscountTable(items)
    # 响应不回显 CommodityCode / SpnCommodityCode，只能用回显的其他维度自证过滤是否生效
    for item in items:
        code = item.get("RegionCode")
        if code and code != region_id and code != SP_REGION_WILDCARD:
            warnings.append("SP discounts returned a record for region %s, which is not your target "
                            "region; the filter may not have taken effect" % code)
            break
    for item in items:
        if item.get("Cycle") and item["Cycle"] != cycle:
            warnings.append("SP discounts returned a record with Cycle=%s, which does not match the "
                            "requested %s" % (item["Cycle"], cycle))
            break
    for item in items:
        if item.get("PayMode") and item["PayMode"] != pay_mode:
            warnings.append("SP discounts returned a record with PayMode=%s, which does not match the "
                            "requested %s" % (item["PayMode"], pay_mode))
            break
    for item in items:
        if item.get("SpnType") and item["SpnType"] != sp_type:
            warnings.append("SP discounts returned a record with SpnType=%s, which does not match the "
                            "requested %s" % (item["SpnType"], sp_type))
            break
    return table


# ------------------------------------------------------------------ 场景一 / 二

def resolve_single_region(meta_resolver, builder, raw):
    try:
        return meta_resolver.resolve_region(raw)[0]
    except api.ApiError as exc:
        # 地域权威表没建起来（如 Forbidden.RAM）：按真错误码记缺口，带上 RequestId 与重试次数。
        builder.miss_from_error({"region_id": raw}, exc,
                                extra_note="DescribeRegions failed, so this region name could not be resolved")
        return None
    except ValueError as exc:
        builder.miss({"region_id": raw}, "invalid_parameter", str(exc))
        return None


def cmd_types(opts, client, builder, meta_resolver):
    """只读枚举：澄清阶段取候选用。不询价、不出对客成品块，结果只进 JSON 供弹窗列候选。"""
    if reject_extra_regions(opts, builder):
        return
    rid = resolve_single_region(meta_resolver, builder, opts.region[0])
    if rid is None:
        return
    if not opts.instance_family:
        # 客户连族都没给（「查新加坡的 sp 折扣」）：先列可售规格最多的族作候选，
        # 族名由接口权威返回，不靠字符串切分；其它族客户可直接填写。
        try:
            sellable = meta_resolver.sellable_instance_types(rid)
        except api.ApiError as exc:
            builder.miss_from_error({"region_id": rid}, exc)
            return
        enum_source = meta_resolver.last_call
        prefixes = {}
        for it in sellable:
            pre = it.split(".")[0] + "." + it.split(".")[1] if it.count(".") >= 1 else it
            prefixes.setdefault(pre, []).append(it)
        # 全量聚合：只取前 10 个前缀会让排在后面的族整个从候选里消失，族可售数也少算。
        # 每个前缀取一个代表规格，再按接口 InstanceTypes.N 的 10 个上限分批问权威族名。
        ordered = sorted(prefixes.items(), key=lambda kv: (-len(kv[1]), kv[0]))
        reps = [items[0] for _pre, items in ordered]
        fam_map = {}
        for start in range(0, len(reps), 10):
            try:
                fam_map.update(meta_resolver.families_of_types(reps[start:start + 10]))
            except api.ApiError as exc:
                builder.miss_from_error({"region_id": rid}, exc,
                                        extra_note="DescribeInstanceTypes failed, so the sellable types "
                                                   "could not be grouped into authoritative families")
                return
        enum_source = meta_resolver.last_call or enum_source
        counts, unresolved = {}, []
        for pre, items in ordered:
            fam = fam_map.get(items[0])
            if not fam and len(items) > 1:
                # 代表规格没被接口返回时换同组其它规格再批一次，别静默少给候选。
                rest = items[1:6]
                try:
                    more = meta_resolver.families_of_types(rest)
                except api.ApiError:
                    more = {}
                fam = next((more[t] for t in rest if more.get(t)), None)
            if fam:
                counts[fam] = counts.get(fam, 0) + len(items)
            else:
                unresolved.append((pre, len(items)))
        for pre, n in unresolved:
            builder.warn("the %d sellable types under %s could not be resolved to an authoritative "
                         "instance family by DescribeInstanceTypes, so that family is absent from the "
                         "candidate list; the list is incomplete and the customer may still name it"
                         % (n, pre))
        for fam, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
            result = empty_result()
            result["result_kind"] = "instance_family_candidate"
            result["subject"] = {"region_id": rid, "zone_id": None, "instance_type": None,
                                 "instance_family": fam, "platform": opts.platform}
            result["sellable_type_count"] = n
            if enum_source:
                result["source"] = source_block(enum_source[0], enum_source[1],
                                                api_name=enum_source[2])
            builder.add(result)
        return
    for family in [normalize_family(f) for f in opts.instance_family]:
        try:
            types = meta_resolver.instance_types_of_family(family)
        except api.ApiError as exc:
            builder.miss_from_error({"region_id": rid, "instance_family": family}, exc)
            continue
        type_source = meta_resolver.last_call
        for it in types:
            avail = availability_map(client, builder, rid, it, "pay_as_you_go", None)
            result = empty_result()
            result["result_kind"] = "instance_type_candidate"
            result["subject"] = {"region_id": rid, "zone_id": None, "instance_type": it,
                                 "instance_family": family, "platform": opts.platform}
            result["availability"] = avail.get("*", "unknown")
            reason = availability_reason_of(avail)
            if reason:
                result["availability_reason"] = reason
            if type_source:
                result["source"] = source_block(type_source[0], type_source[1],
                                                api_name=type_source[2])
            builder.add(result)


def cmd_price(opts, client, builder, meta_resolver):
    charge_types = []
    for ct in (opts.charge_types or ["pay_as_you_go"]):
        if ct not in P.CHARGE_TYPES:
            # 拼错的计费方式若落到分支兜底会被静默按包年询价，产出「看起来成功」的错误数字。
            builder.miss({"charge_type": ct}, "invalid_parameter",
                         "charge type %r is not recognized; valid values are %s"
                         % (ct, "/".join(P.CHARGE_TYPES)))
        elif ct not in charge_types:
            charge_types.append(ct)
    resolved_regions = []
    for text in opts.region:
        try:
            rid, _ = meta_resolver.resolve_region(text)
            resolved_regions.append(rid)
        except api.ApiError as exc:
            builder.miss_from_error({"region_id": text}, exc,
                                    extra_note="DescribeRegions failed, so this region name could not be resolved")
        except ValueError as exc:
            builder.miss({"region_id": text}, "invalid_parameter", str(exc))
    instance_types = []
    for text in opts.instance_type:
        norm, changed = normalize_instance_type(text)
        if changed:
            builder.warn("instance type name %r was normalized to %r" % (text, norm))
        instance_types.append(norm)

    # 规格族在并发之外一次解析完：family_of 要打 DescribeInstanceTypes，放进 run() 里
    # 会让多个线程同时写 builder，而且同一个规格会按 地域×计费方式 重复解析。
    family_by_type = dict((it, meta_resolver.family_of(it)) for it in instance_types)

    jobs = []
    for rid in resolved_regions:
        for it in instance_types:
            for ct in charge_types:
                jobs.append((rid, it, ct))
    if len(jobs) > 20:
        builder.warn("This run has %d pricing-query combinations, which exceeds the 20-combination "
                     "performance target; they will run with controlled concurrency." % len(jobs))

    def run(job):
        rid, it, ct = job
        subject = {"region_id": rid, "zone_id": opts.zone, "instance_type": it,
                   "instance_family": family_by_type[it], "platform": opts.platform}
        params = dp_base_params(rid, it, opts.platform, opts.zone)
        apply_disk_and_bandwidth(params, opts, client, builder)
        if ct == "pay_as_you_go":
            params.update({"ResourceType": "instance", "PriceUnit": "Hour", "Period": 1})
        elif ct == "monthly":
            params.update({"PriceUnit": "Month", "Period": opts.monthly_period})
        else:
            params.update({"PriceUnit": "Year", "Period": opts.yearly_period})
        try:
            parsed = query_price(client, builder, params, ct)
        except api.ApiError as exc:
            return ("miss", subject, exc, None, ct, params)
        avail = availability_map(client, builder, rid, it, ct, opts.zone) \
            if not opts.skip_availability else {"*": "unknown"}
        return ("ok", subject, parsed, avail, ct, params)

    outcomes = parallel(run, jobs, opts.max_parallel)

    baselines = {}
    for kind, subject, payload, avail, ct, params in outcomes:
        if kind == "ok" and ct == "pay_as_you_go":
            baselines[(subject["region_id"], subject["zone_id"], subject["instance_type"])] = payload

    for kind, subject, payload, avail, ct, params in outcomes:
        if kind == "miss":
            builder.miss_from_error(subject, payload)
            continue
        parsed = payload
        if parsed["trade_price"] is None:
            builder.miss(subject, "no_quote",
                         "DescribePrice returned no TradePrice; OriginalPrice must not be passed off "
                         "as the trade price. Request parameters %s, RequestId %s"
                         % (json.dumps(params, ensure_ascii=False),
                            parsed["request_id"]),
                         parsed["request_id"], parsed["meta"]["client_trace_id"])
            continue
        if parsed["trade_price"] <= P.ZERO:
            builder.miss(subject, "no_quote",
                         "TradePrice=%s (0 or negative): the raw value is kept and flagged as a data "
                         "anomaly; no division, discount or ranking is performed"
                         % parsed["trade_price"])
            continue

        result = empty_result()
        result["result_kind"] = "ecs_price"
        result["subject"] = subject
        result["billing"]["charge_type"] = ct
        result["availability"] = (avail or {}).get(opts.zone or "*", "unknown")
        reason = availability_reason_of(avail, skipped=opts.skip_availability)
        if reason:
            result["availability_reason"] = reason
        zmap = (avail or {}).get("__zones__")
        if zmap:
            result["zone_availability"] = zmap
        result["currency"] = parsed["currency"]
        result["price_components"] = all_component_names(parsed["components"])
        period_hours = (D(1) if ct == "pay_as_you_go" else
                        D(opts.monthly_period) * builder.hours.monthly_hours if ct == "monthly" else
                        D(opts.yearly_period) * builder.hours.annual_hours)
        result["component_prices"] = component_prices_block(parsed["components"], period_hours)
        result["prices"]["trade_price"] = P.ds(parsed["trade_price"])
        result["prices"]["original_price"] = P.ds(parsed["original_price"])
        result["prices"]["reference_quantity_total"] = P.ds(
            P.reference_quantity_total(parsed["trade_price"], opts.quantity))
        result["campaigns"] = campaigns_block(parsed)
        result["source"] = source_block(parsed["meta"], parsed["params"])

        if ct == "pay_as_you_go":
            result["billing"]["period_iso8601"] = None
            result["billing"]["provider_period"] = "Hour:1"
            result["prices"]["unit_hourly_price"] = P.ds(parsed["trade_price"])
            result["prices"]["provider_price_unit"] = "currency_per_hour"
            result["prices"]["unit_verified"] = True
            result["comparable"] = True
        else:
            periods = opts.monthly_period if ct == "monthly" else opts.yearly_period
            hourly = (P.monthly_effective_hourly(parsed["trade_price"], periods, builder.hours)
                      if ct == "monthly" else
                      P.yearly_effective_hourly(parsed["trade_price"], periods, builder.hours))
            result["billing"]["provider_period"] = "%s:%s" % ("Month" if ct == "monthly" else "Year", periods)
            result["billing"]["period_iso8601"] = iso_duration(ct, periods)
            result["prices"]["unit_hourly_price"] = P.ds(hourly)
            result["prices"]["provider_price_unit"] = "currency_per_hour"
            result["prices"]["unit_verified"] = True
            key = (subject["region_id"], subject["zone_id"], subject["instance_type"])
            base = baselines.get(key)
            if base is None and not opts.skip_availability:
                try:
                    bparams = dp_base_params(subject["region_id"], subject["instance_type"],
                                             opts.platform, subject["zone_id"])
                    apply_disk_and_bandwidth(bparams, opts, client, builder)
                    bparams.update({"ResourceType": "instance", "PriceUnit": "Hour", "Period": 1})
                    base = query_price(client, builder, bparams, "baseline")
                    baselines[key] = base
                except api.ApiError as exc:
                    builder.warn("the pay-as-you-go baseline query failed (%s), so %s %s cannot be "
                                 "compared with pay-as-you-go"
                                 % (exc.code, subject["instance_type"], ct))
            if base is not None:
                bcomp = {c["resource"] for c in priced_components(base["components"])}
                scomp = {c["resource"] for c in priced_components(parsed["components"])}
                if bcomp != scomp:
                    result["notes"].append(
                        "the pay-as-you-go price covers %s while this side covers %s, so the two cannot "
                        "be compared (both sides must price the same parts of the order)"
                        % (sorted(bcomp), sorted(scomp)))
                else:
                    mult = P.price_multiplier(hourly, base["trade_price"])
                    result["discount"]["baseline_hourly_price"] = P.ds(base["trade_price"])
                    result["discount"]["applied_price_multiplier"] = P.ds(mult)
                    result["discount"]["chinese_discount"] = P.ds(P.chinese_discount(mult))
                    result["discount"]["savings_rate"] = P.ds(P.savings_rate_from_multiplier(mult))
                    result["discount"]["source_field"] = "DescribePrice.TradePrice"
                result["comparable"] = result["discount"]["applied_price_multiplier"] is not None
                campaign_asymmetry_note(result, parsed, base, ct)
            elif opts.skip_availability:
                result["notes"].append(
                    "--skip-availability also skipped the pay-as-you-go baseline query, so this row "
                    "carries no saving rate against pay-as-you-go; re-run without --skip-availability "
                    "to get one")
            if result["availability"] == "sold_out":
                result["notes"].append("this instance type is sold out in this region/zone: the price "
                                       "can still be queried, but it cannot be ordered")
        if opts.quantity != 1:
            result["notes"].append(
                "the reference quantity total is the single-instance price × %d; volume discounts "
                "that change the unit price are not supported in this release"
                % opts.quantity)
        builder.add(result)


def iso_duration(charge_type, periods):
    periods = int(periods)
    if charge_type == "monthly":
        return "P%dM" % periods
    return "P%dY" % periods


# ------------------------------------------------------------------ 场景三 RI

def reject_extra_regions(opts, builder):
    """这些子命令一次只报一个地域；多地域显式拒绝，绝不静默只取第一个。"""
    if len(opts.region) > 1:
        builder.miss({"region_id": ", ".join(opts.region)}, "invalid_parameter",
                     "this subcommand quotes one region per run; got %d regions (%s). Run it once "
                     "per region — extra regions are not silently dropped"
                     % (len(opts.region), ", ".join(opts.region)))
        return True
    return False


def _leg_availability(opts, client, builder, subject):
    """RI/SP 腿所在规格的可售状态：真查一次（memo 复用），没查过就不代答。"""
    if getattr(opts, "skip_availability", False):
        return "unknown", "skipped"
    zid = subject.get("zone_id")
    avail = availability_map(client, builder, subject.get("region_id"),
                             subject.get("instance_type"), "pay_as_you_go", zid)
    st = (avail or {}).get(zid or "*", "unknown")
    # unknown 有两种成因：接口答了但没这个规格（no_sellable_record），或接口根本没答成
    # （availability_query_failed）。一律写前者等于把权限/网络失败说成「查过，没有记录」。
    return st, availability_reason_of(avail)


def cmd_ri(opts, client, builder, meta_resolver):
    if reject_extra_regions(opts, builder):
        return
    scopes = resolve_scopes(getattr(opts, "scope", None))
    # 可用区级那一腿没有具体可用区就不可能成立，报缺口让客户补，绝不替他挑一个：
    # 实测服务端对不带 ZoneId 的 Scope=Zone 照样给价，那只是戴着可用区标签的地域价。
    if "Zone" in scopes and not getattr(opts, "zone", None):
        builder.miss({"region_id": opts.region[0], "instance_type": opts.instance_type[0],
                      "ri_scope": "Zone"}, "invalid_parameter",
                     "a zone-scope reserved instance is the capacity-reserving kind and is quoted per "
                     "zone, so it needs exactly one --zone; got %s. No zone is chosen on your behalf, and "
                     "a quote sent as Scope=Zone without one would only be the region price wearing a zone "
                     "label" % ("no zone" if not opts.zones else "these zones: " + ", ".join(opts.zones)))
        scopes = [s for s in scopes if s != "Zone"]
        if not scopes:
            return
    rid = resolve_single_region(meta_resolver, builder, opts.region[0])
    if rid is None:
        return
    it, changed = normalize_instance_type(opts.instance_type[0])
    if changed:
        builder.warn("instance type name was normalized to %r" % it)
    family = meta_resolver.family_of(it)
    # 地域级报价不带可用区：请求里带了 zone 也不能悄悄发出去，否则 subject 说没有可用区、
    # 线上却带着一个，两边对不上。
    if scopes == ["Region"] and opts.zone:
        builder.warn("the zone %s you gave is not sent in this request: Scope=Region is the reserved "
                     "instance kind that reserves no capacity and deducts across every zone of the region, "
                     "so no zone belongs in its quote; for the capacity-reserving kind re-run with "
                     "--scope Zone --zone %s" % (opts.zone, opts.zone))
    if "Zone" in scopes:
        builder.warn("Scope=Zone is the capacity-reserving kind of reserved instance: the quote reserves "
                     "capacity in %s, deducts only pay-as-you-go instances in that zone, and is bound to "
                     "the instance type %s rather than to the family" % (opts.zone, it))
    if "Region" in scopes:
        builder.warn("Scope=Region is the reserved instance kind that reserves no capacity: the quote is "
                     "not tied to a zone, deducts pay-as-you-go instances in any zone of %s and can be "
                     "applied across instance types inside the family, with no inventory guarantee behind "
                     "it" % rid)
    if len(scopes) > 1:
        builder.warn("two kinds of reserved instance are quoted here and they are different products: the "
                     "zone-level one reserves capacity in %s and is bound to %s, the region-level one "
                     "reserves nothing and is interchangeable inside family %s. An equal amount does not "
                     "make them interchangeable; each row names its own scope" % (opts.zone, it, family))

    options = []
    try:
        for raw in (opts.payment_options or ["zero", "half", "total"]):
            option = P.normalize_payment_option(raw)
            if option not in options:
                options.append(option)
    except ValueError as exc:
        builder.miss({"region_id": rid, "instance_type": it}, "invalid_parameter", str(exc))
        return
    term = opts.term
    if term == "P1M":
        price_unit, period = "Month", 1
    elif term == "P1Y":
        price_unit, period = "Year", 1
    elif term == "P3Y":
        price_unit, period = "Year", 3
    elif term == "P5Y":
        price_unit, period = "Year", 5
    else:
        builder.miss({"region_id": rid, "instance_type": it}, "invalid_parameter",
                     "RI term supports only P1M/P1Y/P3Y/P5Y; got %r. The closest term is not chosen on "
                     "your behalf" % term)
        return
    term_hours = builder.hours.ri_term_hours(term)
    # 每一格（预付方式 × RI 种类）都是一次独立询价：只报其中一格就是替客户挑了付款方式
    # 或挑了有没有预留，所以默认全打，客户点名要哪种时才缩小。
    pairs = [(option, scope) for scope in scopes for option in options]

    baseline = None
    try:
        bparams = dp_base_params(rid, it, opts.platform, opts.zone)
        apply_disk_and_bandwidth(bparams, opts, client, builder)
        bparams.update({"ResourceType": "instance", "PriceUnit": "Hour", "Period": 1})
        baseline = query_price(client, builder, bparams, "ri-baseline")
    except api.ApiError as exc:
        builder.miss_from_error({"region_id": rid, "instance_type": it}, exc,
                                extra_note="the pay-as-you-go baseline required for the RI comparison failed")

    base_hourly = baseline["trade_price"] if baseline else None
    base_components = sorted({c["resource"] for c in priced_components(baseline["components"])}) \
        if baseline else []
    # 同表比较统一整单口径。RI 只抵计算，云盘/公网带宽抵不到，所以券的小时价
    # 要加上这些模块的按量小时价，才是客户每小时真正付的钱。只把分母换成整单、分子不加
    # 回，节省比例会被算高——分子分母必须一起换。券本身的报价仍留在 prices/discount 里，
    # 两套口径不混在同一字段上。
    # 券的计算口径取 instanceType + image 两个组件，所以加回清单里不含 image：中国站杭州
    # 实测镜像组件恒 0.0，券价与纯实例规格价相等；海外 Windows 镜像可能计价（禁外推），
    # 而 RI 回执没有组件明细（实测 DetailInfo 为空），镜像有价时券价含镜像且不可拆分，
    # 「仅实例规格」列只能留缺口注，绝不造分摊数。
    compute_hourly = None
    instance_hourly = None
    image_priced = False
    if baseline:
        compute_hourly = compute_hourly_of(baseline["components"])
        instance_hourly = instance_hourly_of(baseline["components"])
        image_priced = any(c.get("resource") == "image"
                           and c.get("trade_price") is not None
                           and c["trade_price"] > P.ZERO
                           for c in baseline["components"])
    non_deducted_hourly = None
    if base_hourly is not None and compute_hourly is not None:
        non_deducted_hourly = base_hourly - compute_hourly
    non_deducted_names = sorted(set(base_components) - {"instanceType", "image"})
    if non_deducted_hourly is not None and non_deducted_hourly > P.ZERO:
        builder.warn(
            "the comparison is on the whole order: a reserved instance deducts compute only, so the "
            "components it cannot deduct (%s) are added back to every RI row at their pay-as-you-go "
            "price of %s per hour; the coupon's own hourly price is reported beside that sum"
            % (", ".join(non_deducted_names) or "non-compute components", P.ds(non_deducted_hourly)))

    # SP 除了计算还抵公网带宽和系统盘，所以 SP 那一腿按整单模块建模，与 RI 加回后的整单
    # 口径对齐。某个模块拿不到折扣率就按它自己的按量价计入（无减免）并点名说明，不退回
    # 只算计算——那会让同一个「节省计划」行在不同问法下是不同口径。
    subject_base = {"region_id": rid, "zone_id": None,
                    "instance_type": it, "instance_family": family, "platform": opts.platform}
    sp_cycle = opts.sp_cycle or {"P3Y": "3:Year", "P5Y": "5:Year"}.get(term, "1:Year")
    # 与 priced_components 同口径：只保留真正计过价的组件。中国站杭州实测镜像恒 0.0，
    # 留它会产出一行「SP 在镜像上没有降价」的无意义封顶告警；海外 Windows 镜像有价时照常计入。
    sp_comps = priced_components(baseline["components"]) if baseline else []
    sp_ctx = component_context(baseline["components"], it, family, opts) if baseline \
        else {"instance_family": family}
    sp_by_type_mode = {}
    # 原值 Decimal 另存一份，不进发布契约：下面那份 dict 的值会被 dict() 抄进输出行，
    # 而 P.ds() 已按 6 位舍过。期限总额若从舍过的串读回来再乘小时数，误差会被放大
    # （5e-7 × 8640 ≈ 0.0043），与 subscription-sp 用原值乘的结果对不上。
    sp_raw_hourly = {}
    if opts.compare_sp and sp_comps and not getattr(opts, "sp_pay_modes_explicit", False):
        # 客户没点名 SP 的预付方式时，查哪几档由这次实际报出去的 RI 档位决定：一档 RI
        # 配一份同档折扣，多查的那几档没有行可用，纯属多打接口。客户点名了才听点名。
        if list(options) != list(opts.sp_pay_modes):
            opts.sp_pay_modes = list(options)
            builder.request["sp_pay_modes"] = opts.sp_pay_modes
    if opts.compare_sp and sp_comps:
        # 折扣率既按预付方式配也按 SP 类型配（实测 ecs.g8i 1:Year total 实例规格模块：
        # 计算型 0.430 / 通用型 0.703），所以两种类型 × 每种预付方式各查一次。RI 行只与
        # 同类型同预付方式的那份并列——全预付的 RI 摆在半预付的 SP 旁边就是错的价格对比，
        # 计算型的 SP 摆在通用型那一列同理。
        for sp_type in opts.sp_types:
            for pay_mode in opts.sp_pay_modes:
                sp_subject = dict(subject_base, sp_cycle=sp_cycle, sp_pay_mode=pay_mode,
                                  sp_type=sp_type)
                try:
                    sitems, smeta = query_sp_discount(client, builder, rid, family, sp_type,
                                                      sp_cycle, pay_mode, opts.commodity_code,
                                                      currency=baseline["currency"])
                except api.ApiError as exc:
                    # SP 侧拿不到不能把 RI 报价一起拖掉：RI 那一列照样是有效答案。
                    builder.miss_from_error(sp_subject, exc,
                                            extra_note="the SP discount query needed for the RI comparison failed; "
                                                       "the RI quotes themselves are unaffected")
                    continue
                if not sitems:
                    builder.miss(sp_subject, "no_quote",
                                 "QuerySavingsPlansDiscount returned 0 items for Spec=%s Region=%s SpnType=%s "
                                 "Cycle=%s PayMode=%s, so the RI quote has no SP counterpart on the same "
                                 "whole-order basis; the RI prices are still reported. Zero items does not prove "
                                 "the family has no SP: an account with no SP discount configured simply has none here"
                                 % (family, rid, sp_type, sp_cycle, pay_mode),
                                 smeta["request_id"], smeta["client_trace_id"])
                    continue
                w = []
                stable = sp_table(builder, sitems, rid, family, sp_type, sp_cycle, pay_mode, w)
                for x in w:
                    builder.warn(x)
                smult, shourly, sbase, sbreakdown = stable.blended_multiplier(
                    sp_comps, sp_ctx, builder.warnings)
                if smult is None:
                    builder.miss(sp_subject, "not_comparable",
                                 "the pay-as-you-go baseline of components %s is %s per hour, which is not a "
                                 "positive price, so no whole-order SP hourly price can be placed beside the "
                                 "RI quote; a component with no configured discount rate is carried at its own "
                                 "pay-as-you-go price and is not a reason for this gap"
                                 % (sorted({c["resource"] for c in sp_comps}), P.ds(sbase)))
                    continue
                scompute = sp_instance_hourly_of(sbreakdown)
                sp_raw_hourly[(sp_type, pay_mode)] = (shourly, scompute)
                sp_by_type_mode[(sp_type, pay_mode)] = {
                    "basis": "modeled_from_catalog_discount_floored_at_pay_as_you_go",
                    "cycle": sp_cycle,
                    "pay_mode": pay_mode, "sp_type": sp_type,
                    "baseline_hourly_price": P.ds(sbase),
                    "unit_hourly_price": P.ds(shourly),
                    "compute_unit_hourly_price": P.ds(scompute),
                    "price_multiplier": P.ds(smult),
                    "chinese_discount": P.ds(P.chinese_discount(smult)),
                    "savings_rate": P.ds(P.savings_rate_from_multiplier(smult)),
                    "request_id": smeta["request_id"],
                    "module_breakdown": [serialize_breakdown(b) for b in sbreakdown]}

    if opts.compare_sp and sp_comps:
        # 客户自己把两边收窄成不同的预付方式时，那一行没有 SP 列不是因为查不到，
        # 是因为压根没查——报缺口，不能让 RI 行看起来只是"少了个对比列"。
        unqueried = [o for o in options if o not in opts.sp_pay_modes]
        if unqueried:
            builder.miss(dict(subject_base, ri_payment_options=unqueried), "not_comparable",
                         "the reserved-instance payment options %s have no savings-plan column: "
                         "--sp-pay-mode queried only %s, and a savings plan of another payment mode "
                         "is a different price (the discount rate differs by mode), so it is not placed "
                         "beside them. Re-run with --sp-pay-mode for the same options as --payment-options"
                         % (", ".join(unqueried), ", ".join(opts.sp_pay_modes)))

    def run(pair):
        option, scope = pair
        zone = opts.zone if scope == "Zone" else None
        params = dp_base_params(rid, it, opts.platform, zone, ri=True)
        apply_disk_and_bandwidth(params, opts, client, builder)
        params.update({
            "ResourceType": "reservedinstance",
            "OfferingType": P.PAYMENT_OPTION_TO_OFFERING[option],
            "Scope": scope,
            "PriceUnit": price_unit,
            "Period": period,
            "InstanceAmount": 1,   # 默认按单实例请求，数量总额在客户端线性外推
        })
        try:
            return ("ok", option, scope, zone, params, query_price(client, builder, params, "ri"))
        except api.ApiError as exc:
            return ("err", option, scope, zone, params, exc)

    # 没开 --compare-sp 时 SP 不是这次答案的一部分，RI 行不按 SP 类型复制。
    ri_sp_types = list(opts.sp_types) if (opts.compare_sp and sp_comps) else [None]

    for kind, option, scope, zone, params, payload in parallel(run, pairs, opts.max_parallel):
        subject = dict(subject_base, zone_id=zone)
        # results 的 subject 是封闭字段集，带格子的这份只给 missing_items：否则同一 scope 下三个档位的 no_quote 分不出来。
        miss_subject = dict(subject, payment_option=option, term=term, ri_scope=scope)
        if kind == "err":
            # 商品由后端按账号站点路由，地域前缀推不出站点；无定价计划是组合级事实，不挂站点级结论。
            note = RI_NO_UPFRONT_HINT if (
                payload.code == "PRICE.PRICING_PLAN_RESULT_NOT_FOUND" and option == "zero") else None
            builder.miss_from_error(miss_subject, payload, extra_note=note)
            continue
        parsed = payload
        upfront = parsed["trade_price"]
        recurring = parsed["reserved_instance_hour_trade_price"]
        has_split = upfront is not None and recurring is not None and (
            upfront > P.ZERO or recurring > P.ZERO)
        if has_split:
            term_total = upfront + recurring * D(term_hours)
        elif upfront is not None:
            term_total, has_split = upfront, False
        else:
            builder.miss(miss_subject, "no_quote", "the RI pricing query returned no amount at all, RequestId %s" % parsed["request_id"],
                         parsed["request_id"], parsed["meta"]["client_trace_id"])
            continue
        effective = P.ri_effective_hourly(term_total, term_hours)
        mult = P.price_multiplier(effective, compute_hourly)
        # 整单口径：券只抵计算，抵不到的模块按量照付，所以加回去才是客户每小时付的钱。
        # 加回用的是同一次按量询价里那些模块的实付价，不是另一个档位的估算。
        whole_hourly = whole_total = whole_mult = None
        if effective is not None and non_deducted_hourly is not None:
            whole_hourly = effective + non_deducted_hourly
            whole_total = term_total + non_deducted_hourly * D(term_hours)
            whole_mult = P.price_multiplier(whole_hourly, base_hourly)
        # 同类型同预付方式才并列：全预付的 RI 行只跟全预付的 SP 数字同桌，计算型的对比
        # 只跟计算型的 SP 同桌。两种 SP 都查时，同一份 RI 报价按类型各出一行——一行只能
        # 有一个结论，把两种商品塞进一行就得替客户挑一种。
        for sp_type in ri_sp_types:
            sp_compare = sp_by_type_mode.get((sp_type, option)) if sp_type else None

            result = empty_result()
            result["result_kind"] = "ri_price"
            result["subject"] = subject
            result["billing"].update({
                "charge_type": "ri", "period_iso8601": term,
                "provider_period": "%s:%s" % (price_unit, period),
                "payment_option": option, "ri_scope": scope, "sp_type": sp_type,
                "term_hours": P.ds(D(term_hours), 0),
                "effective_start": None, "effective_end": None,
            })
            result["availability"], result["availability_reason"] = _leg_availability(
                opts, client, builder, subject)
            result["currency"] = parsed["currency"]
            # 组件清单只能来自这次响应真返回的 DetailInfo：RI 通道实测 DetailInfo 为 0 条，
            # 写死 ["compute"] 等于替接口编了一份它没给的明细。券抵扣范围由 notes 说明。
            result["price_components"] = all_component_names(parsed["components"])
            result["prices"].update({
                "trade_price": P.ds(parsed["trade_price"]),
                "original_price": P.ds(parsed["original_price"]),
                "upfront_price": P.ds(upfront) if has_split else None,
                "recurring_hourly_price": P.ds(recurring) if has_split else None,
                "term_total_price": P.ds(term_total),
                "unit_hourly_price": P.ds(effective),
                "reference_quantity_total": P.ds(term_total * D(opts.ri_instance_amount)),
                "provider_price_unit": "currency_per_hour",
                "unit_verified": True,
            })
            result["discount"].update({
                "baseline_hourly_price": P.ds(compute_hourly),
                "applied_price_multiplier": P.ds(mult),
                "chinese_discount": P.ds(P.chinese_discount(mult)),
                "savings_rate": P.ds(P.savings_rate_from_multiplier(mult)),
                "source_field": "DescribePrice(reservedinstance).ReservedInstanceHourTradePrice",
            })
            result["comparable"] = whole_mult is not None
            # 表里每一格都要能在 JSON 里逐字找到，所以期限总额在这里算好，不让报告层做乘法。
            payg_total = None if base_hourly is None else base_hourly * D(term_hours)
            comparison = {
                "scope": "whole_order_components",
                "non_deducted_components": non_deducted_names,
                "non_deducted_unit_hourly_price": P.ds(non_deducted_hourly),
                "pay_as_you_go": {"unit_hourly_price": P.ds(base_hourly),
                                  "compute_unit_hourly_price": P.ds(instance_hourly),
                                  "compute_term_total_price": P.ds(
                                      None if instance_hourly is None else instance_hourly * D(term_hours)),
                                  "term_total_price": P.ds(payg_total),
                                  "upfront_price": P.ds(D(0)),
                                  "savings_rate": P.ds(D(0))},
                "reserved_instance": {
                    "payment_option": option, "term": term, "ri_scope": scope,
                    "coupon_unit_hourly_price": P.ds(effective),
                    "coupon_term_total_price": P.ds(term_total),
                    # 「仅实例规格」列是纯 instanceType 口径：镜像为 0 时券价等于实例价，
                    # compute_* 与 coupon_* 同值；镜像有价时（海外 Windows）RI 回执没有
                    # 组件明细，券价含镜像且不可拆分，此列留 null 并注缺口，绝不造分摊数。
                    "compute_unit_hourly_price": None if image_priced else P.ds(effective),
                    "compute_term_total_price": None if image_priced else P.ds(term_total),
                    "compute_price_multiplier": None if image_priced else P.ds(mult),
                    "compute_chinese_discount": None if image_priced else P.ds(P.chinese_discount(mult)),
                    "compute_savings_rate": None if image_priced else P.ds(P.savings_rate_from_multiplier(mult)),
                    "unit_hourly_price": P.ds(whole_hourly),
                    "term_total_price": P.ds(whole_total),
                    "reference_quantity_total":
                        P.ds(whole_total * D(opts.ri_instance_amount)) if whole_total is not None else None,
                    "upfront_price": P.ds(upfront) if has_split else None,
                    "price_multiplier": P.ds(whole_mult),
                    "chinese_discount": P.ds(P.chinese_discount(whole_mult)),
                    "savings_rate": P.ds(P.savings_rate_from_multiplier(whole_mult))},
            }
            if sp_compare:
                sp_row = dict(sp_compare)
                sp_hourly, sp_compute_hourly = sp_raw_hourly.get((sp_type, option), (None, None))
                sp_contract_hours = builder.hours.sp_contract_hours(
                    cycle_to_iso(sp_compare["cycle"]))
                sp_term_total = None if sp_hourly is None else sp_hourly * D(term_hours)
                sp_contract_total = None if sp_hourly is None else sp_hourly * D(sp_contract_hours)
                sp_row["term_total_price"] = P.ds(sp_term_total)
                sp_row["contract_total_commitment"] = P.ds(sp_contract_total)
                # 只有全预付才是一次付清；半预付/0预付的这个字段刻意留 null，报告要写
                # 「不适用」而不是「无」——那会被读成不用预付。
                sp_row["upfront_cash_obligation"] = (
                    P.ds(sp_contract_total) if sp_compare["pay_mode"] == "total" else None)
                sp_row.update(compute_only_fields(
                    sp_compute_hourly, instance_hourly, term_hours))
                comparison["savings_plan"] = sp_row
                if term != "P1M" and whole_hourly is not None and sp_hourly is not None:
                    comparison["lower_whole_order_hourly_cost_option"] = (
                        "equal" if sp_hourly == whole_hourly else
                        ("reserved_instance" if whole_hourly < sp_hourly else "savings_plan"))
            result["comparison"] = comparison
            result["campaigns"] = campaigns_block(parsed)
            result["source"] = source_block(parsed["meta"], parsed["params"])
            campaign_asymmetry_note(result, parsed, baseline, "RI")
            if not has_split:
                result["notes"].append("the API returned only the total trade price and no upfront/recurring "
                                       "breakdown, so both are shown as \"not provided\"")
            if not result["price_components"]:
                result["notes"].append(
                    "the reserved-instance pricing response returned no per-component breakdown "
                    "(DetailInfo count 0), so no component list is asserted for this row; the coupon "
                    "deducts the compute components (instanceType and image) of the pay-as-you-go "
                    "quote, and everything else is added back at its pay-as-you-go price")
            # 加回清单只点名本次报价真计过价的组件：没指定公网带宽时点名带宽，等于在交付物里凭空多一项。
            if non_deducted_names:
                result["notes"].append(
                    "a reserved instance deducts compute only; the components this quote priced "
                    "besides compute (%s) are outside its deduction scope and are added back at "
                    "their pay-as-you-go price, so every row of this comparison is a whole-order "
                    "cost" % ", ".join(non_deducted_names))
            # 两种 RI 同榜时报，每一行都得自报是哪一种：只看金额分不出有没有锁库存。
            result["notes"].append(
                "this row is the %s: %s" % (
                    "capacity-reserving zone-level kind of reserved instance" if scope == "Zone"
                    else "reserved instance kind that reserves no capacity",
                    ("it reserves capacity in %s, deducts only pay-as-you-go instances in that zone, and is bound "
                     "to instance type %s rather than to the family") % (zone, it) if scope == "Zone" else
                    ("it reserves no inventory, deducts pay-as-you-go instances in any zone of %s, and can be "
                     "applied across instance types inside family %s") % (rid, family)))
            if sp_compare:
                result["notes"].append(SP_SOURCE_NOTE)
                if term == "P1M":
                    result["notes"].append(
                        "your RI term is one month but the SP contract queried is %s, so the two columns do not "
                        "cover the same period and no ranking is produced for the one-month RI" % sp_cycle)
            if whole_hourly is not None and non_deducted_hourly is not None and non_deducted_hourly > P.ZERO:
                result["notes"].append(
                    "whole-order hourly cost %s = the coupon's own hourly price %s + %s per hour for the "
                    "components the coupon cannot deduct (%s), which stay pay-as-you-go; for reference the "
                    "whole-order pay-as-you-go hourly price is %s"
                    % (P.ds(whole_hourly), P.ds(effective), P.ds(non_deducted_hourly),
                       ", ".join(non_deducted_names) or "non-compute components",
                       P.ds(base_hourly)))
            if opts.ri_instance_amount != 1:
                result["notes"].append("the reference quantity total cost is the single-instance price "
                                       "× %d; all discounts are still based on the single-instance cost"
                                       % opts.ri_instance_amount)
            result["notes"].append(COMPUTE_ONLY_NOTE)
            if image_priced:
                result["notes"].append(RI_IMAGE_UNSPLIT_NOTE)
            builder.add(result)


# ------------------------------------------------------------------ 场景四 SP 折扣

def cmd_sp_discount(opts, client, builder, meta_resolver):
    if reject_extra_regions(opts, builder):
        return
    rid = resolve_single_region(meta_resolver, builder, opts.region[0])
    if rid is None:
        return
    families = [normalize_family(f) for f in opts.instance_family]
    # 这条腿不打 DescribePrice，盘档不会从响应里回显；客户指定了哪一档就记哪一档，
    # 否则率表永远按 cloud_essd 选模块行，客户选高效云盘会拿到别档的折扣。
    if opts.system_disk_category:
        builder.note_priced_system_disk({
            "SystemDisk.Category": opts.system_disk_category,
            "SystemDisk.Size": opts.system_disk_size or DEFAULT_SYSTEM_DISK_SIZE,
            "SystemDisk.PerformanceLevel": opts.system_disk_pl,
        })
    builder.warn("the rates below are this account's own savings-plan discount configuration returned by "
                 "QuerySavingsPlansDiscount, DiscountRate its standard tier and ContractDiscountRate its "
                 "contract tier, the smaller of the two is taken when both are present (ties report "
                 "DiscountRate); real deduction takes the smaller of the discounted price and this "
                 "account's pay-as-you-go price and never stacks, so a rate alone is not the reduction "
                 "on the bill you pay today")
    for family in families:
        for sp_type in opts.sp_types:
            for pay_mode in opts.sp_pay_modes:
                subject = {"region_id": rid, "zone_id": None, "instance_type": None,
                           "instance_family": family, "platform": opts.platform}
                try:
                    items, meta = query_sp_discount(client, builder, rid, family, sp_type,
                                                    opts.sp_cycle, pay_mode, opts.commodity_code)
                except api.ApiError as exc:
                    builder.miss_from_error(dict(subject, sp_pay_mode=pay_mode, sp_type=sp_type), exc,
                                            extra_note="a response is accepted only when Success, Code and "
                                                       "Message agree; this call produced no acceptable response")
                    continue
                if not items:
                    builder.miss(dict(subject, sp_pay_mode=pay_mode, sp_type=sp_type), "no_quote",
                                 "QuerySavingsPlansDiscount returned 0 items: CommodityCode=%s Region=%s Spec=%s "
                                 "SpnType=%s Cycle=%s PayMode=%s. This API does not echo CommodityCode, so "
                                 "first check the commodity code and the instance family spelling; do not "
                                 "conclude from this that the instance family does not support SP"
                                 % (client.bss_site["commodity_code"], rid, family, sp_type,
                                    opts.sp_cycle, pay_mode),
                                 meta["request_id"], meta["client_trace_id"])
                    continue
                warnings = []
                table = sp_table(builder, items, rid, family, sp_type, opts.sp_cycle,
                                 pay_mode, warnings)
                for w in warnings:
                    builder.warn(w)
                seen_modules = set()
                for item in items:
                    module = item.get("ModuleName")
                    rate, field = table._rate_of(item)
                    if rate is None:
                        defects = table.rate_defects(item)
                        builder.miss(dict(subject, sp_pay_mode=pay_mode, sp_type=sp_type,
                                          sp_module=module, sp_spec=item.get("Spec")),
                                     "invalid_parameter",
                                     "no usable discount rate (%s): DiscountRate=%r "
                                     "ContractDiscountRate=%r; it is marked as an invalid discount and excluded "
                                     "from the comparison, with the raw fields kept for troubleshooting"
                                     % ("; ".join("%s is %s" % (f, why) for f, _, why in defects)
                                        or "both rate columns are absent",
                                        item.get("DiscountRate"), item.get("ContractDiscountRate")))
                        continue
                    result = empty_result()
                    result["result_kind"] = "sp_discount"
                    result["subject"] = subject
                    result["billing"].update({
                        "charge_type": "sp",
                        "period_iso8601": cycle_to_iso(item.get("Cycle") or opts.sp_cycle),
                        "provider_period": item.get("Cycle") or opts.sp_cycle,
                        "payment_option": (item.get("PayMode") or pay_mode),
                        "sp_type": sp_type,
                    })
                    # 率查询不打 DescribePrice、也不查可售性；状态只在 JSON 里留「未查询」，
                    # 率表本身没有状态列，merge 进比较表时由渲染器按商品类型处理。
                    result["availability"] = "unknown"
                    result["availability_reason"] = "skipped"
                    result["currency"] = None
                    result["price_components"] = [module]
                    official = P.dec(item.get("DiscountRate"))
                    contract = P.dec(item.get("ContractDiscountRate"))
                    result["discount"].update({
                        "official_price_multiplier": P.ds(official),
                        "contract_price_multiplier": P.ds(contract),
                        "applied_price_multiplier": P.ds(rate),
                        "chinese_discount": P.ds(P.chinese_discount(rate)),
                        "savings_rate": P.ds(P.savings_rate_from_multiplier(rate)),
                        "source_field": field,
                        "module_breakdown": [{"resource": None, "module": module,
                                              "spec": item.get("Spec"), "rate": P.ds(rate),
                                              "source_field": field, "match": "exact_spec"}],
                    })
                    # 率表这条腿只查了折扣率，没打 DescribePrice、也没有按量基线：
                    # 没有两侧价格就谈不上「可比」，comparable=True 是断言没查过的事实。
                    result["comparable"] = False
                    result["source"] = source_block(meta, {"CommodityCode": client.bss_site["commodity_code"],
                                                           "Region": rid, "Spec": family,
                                                           "SpnType": sp_type,
                                                           "Cycle": opts.sp_cycle,
                                                           "PayMode": pay_mode},
                                                    api_name="QuerySavingsPlansDiscount",
                                                    version=BSS_VERSION)
                    if field == "ContractDiscountRate":
                        result["notes"].append("the contract discount rate was used; the TradePrice basis already "
                                               "includes the contract price, so do not read the two as stacked")
                    seen_modules.add(module)
                    builder.add(result)
                builder.warn("SP discounts with SpnType=%s PayMode=%s for instance family %s in %s cover these "
                             "modules: %s (%d detail items in total; the API does not return TotalCount)"
                             % (sp_type, pay_mode, family, rid, ", ".join(sorted(seen_modules)), len(items)))


def cycle_to_iso(cycle):
    if not cycle:
        return None
    m = re.match(r"^(\d+):(Year|Month)$", cycle)
    if not m:
        return None
    return "P%s%s" % (m.group(1), "Y" if m.group(2) == "Year" else "M")


# ------------------------------------------------------------------ 场景五



def cmd_discount_compare(opts, client, builder, meta_resolver):
    if reject_extra_regions(opts, builder):
        return
    rid = resolve_single_region(meta_resolver, builder, opts.region[0])
    if rid is None:
        return
    families = [normalize_family(f) for f in opts.instance_family]
    sample_specs = [normalize_instance_type(s)[0] for s in (opts.sample_instance_types or [])]

    requested = list(opts.charge_types or CHARGE_TYPES)
    invalid = [c for c in requested if c not in CHARGE_TYPES]
    if invalid:
        builder.miss({"charge_types": ",".join(invalid)}, "invalid_parameter",
                     "unknown charge type(s) %s; only pay_as_you_go, monthly and yearly are supported"
                     % ", ".join(invalid))
        return
    # 按量是归一化基准，永远要查；客户没点名也补上，否则折扣没有参照。只查只报用户
    # 要求的付费方式：monthly/yearly 没被点名就不查，comparison 里对应侧置 null。
    if "pay_as_you_go" not in requested:
        requested.append("pay_as_you_go")
    requested = [m for m in CHARGE_TYPES if m in requested]
    sub_modes = [m for m in ("monthly", "yearly") if m in requested]

    for family in families:
        if sample_specs:
            # 用 family_of（走 DescribeInstanceTypes）而不是按名字切：族名带横杠时
            # 切出来的是 ecs.e-c1m1 这种不存在的族，合法的样本规格会被整批判为不属于该族。
            specs = [s for s in sample_specs if meta_resolver.family_of(s) == family]
            scope = "specified_subset"
            if not specs:
                builder.miss({"region_id": rid, "instance_family": family}, "invalid_parameter",
                             "none of the specified sample instance types %s belong to instance family %s"
                             % (sample_specs, family))
                continue
        else:
            # 族内规格枚举失败需要自己的缺口：裸抛会落到 main 的兜底，subject 丢成 {}，
            # 客户看不出是哪个地域的哪个族没枚举成。
            try:
                specs = meta_resolver.instance_types_of_family(family)
            except api.ApiError as exc:
                builder.miss_from_error({"region_id": rid, "instance_family": family}, exc,
                                        extra_note="DescribeInstanceTypes failed, so this family's "
                                                   "instance types could not be enumerated")
                continue
            scope = "full_family"
            if not specs:
                builder.miss({"region_id": rid, "instance_family": family}, "invalid_parameter",
                             "DescribeInstanceTypes returned no instance type for instance family %s" % family)
                continue
        candidate_count = len(specs)

        # 折扣率既按预付方式配也按 SP 类型配，所以每个「类型 × 方式」一张表；比价行
        # 按这个组合各出一条，客户要哪种自己说，这里不替他挑。
        tables = {}
        sp_keys = [(t, m) for t in opts.sp_types for m in opts.sp_pay_modes]
        for sp_type, pay_mode in sp_keys:
            try:
                items, meta = query_sp_discount(client, builder, rid, family, sp_type,
                                                opts.sp_cycle, pay_mode, opts.commodity_code)
            except api.ApiError as exc:
                builder.miss_from_error({"region_id": rid, "instance_family": family,
                                         "sp_pay_mode": pay_mode, "sp_type": sp_type}, exc)
                tables[(sp_type, pay_mode)] = None
                continue
            sp_warnings = []
            tables[(sp_type, pay_mode)] = sp_table(builder, items, rid, family, sp_type, opts.sp_cycle,
                                                   pay_mode, sp_warnings) if items else None
            for w in sp_warnings:
                builder.warn(w)
            if tables[(sp_type, pay_mode)] is None:
                builder.warn("instance family %s has no SP discount data with SpnType=%s PayMode=%s, so no "
                             "four-way comparison is produced for that plan type and payment mode and every "
                             "sampled instance type goes into missing_items for it; static marketing-page "
                             "discounts or discounts from other plan types, payment modes or regions are not "
                             "used" % (family, sp_type, pay_mode))

        def run(spec):
            return spec, collect_three_prices(client, builder, meta_resolver, rid, spec, opts, family,
                                              requested)

        collected = dict(parallel(run, specs, opts.max_parallel))
        available_count = 0
        intersection = []
        monthly_mults, yearly_mults = [], []
        for spec in specs:
            data = collected[spec]
            subject = {"region_id": rid, "zone_id": opts.zone, "instance_type": spec,
                       "instance_family": family, "platform": opts.platform}
            if data["error"]:
                builder.miss_from_error(subject, data["error"])
                continue
            # unknown 不是不可售的证据：要么 --skip-availability 根本没查，要么
            # DescribeAvailableResource 自己失败了（那条已经 warn 过）。只有查过且明确
            # 不可售才拒；没查到状态时报价照出、状态照实回显，与 price 子命令一致。
            if data["availability"] not in ("available", "unknown"):
                builder.miss(subject, "unavailable",
                             "the instance type's status in region %s is %s; no 0 price is returned"
                             % (rid, data["availability"]))
                continue
            if data["availability"] == "available":
                available_count += 1
            missing_modes = [k for k in requested if data.get(k) is None]
            if missing_modes:
                builder.miss(subject, "not_comparable",
                             "the trade price is missing for these charge types: %s; this instance type "
                             "goes into missing_items and is excluded from the unified summary"
                             % ", ".join(missing_modes))
                continue
            baseline = data["pay_as_you_go"]["trade_price"]
            baseline_compute = instance_hourly_of(data["pay_as_you_go"]["components"])
            ctx = component_context(data["pay_as_you_go"]["components"], spec, family, opts)
            comps = priced_components(data["pay_as_you_go"]["components"])
            monthly_hours = builder.hours.monthly_hours * D(opts.monthly_period)
            yearly_hours = builder.hours.annual_hours * D(opts.yearly_period)
            sp_contract_hours = builder.hours.sp_contract_hours(cycle_to_iso(opts.sp_cycle))
            sub_cols = {}
            for mode in sub_modes:
                periods = opts.monthly_period if mode == "monthly" else opts.yearly_period
                paid = data[mode]
                # 同一行的第 3 列与第 4 列必须用同一份期限小时数，否则每小时价乘回
                # 期限小时数对不上期限总额。
                hourly = P.safe_div(paid["trade_price"],
                                    monthly_hours if mode == "monthly" else yearly_hours)
                m = P.price_multiplier(hourly, baseline)
                if mode == "monthly":
                    monthly_mults.append(m)
                else:
                    yearly_mults.append(m)
                sub_cols[mode] = {
                    "period_iso8601": iso_duration(mode, periods),
                    "unit_hourly_price": P.ds(hourly),
                    "term_total_price": P.ds(paid["trade_price"]),
                    # 包月/包年一次付清整个期限，所以预付额与期限总额是同一个数。
                    "upfront_price": P.ds(paid["trade_price"]),
                    "price_multiplier": P.ds(m),
                    "chinese_discount": P.ds(P.chinese_discount(m)),
                    "savings_rate": P.ds(P.savings_rate_from_multiplier(m)),
                    "campaigns": campaigns_block(paid),
                }
                sub_cols[mode].update(compute_only_fields(
                    P.safe_div(instance_hourly_of(paid["components"]),
                               monthly_hours if mode == "monthly" else yearly_hours),
                    baseline_compute, monthly_hours if mode == "monthly" else yearly_hours))
            row_added = False
            # 每个「SP 类型 × 预付方式」一条比价行：率既按方式配也按类型配，只报一种
            # 就是替客户挑了商品和付款方式。
            for sp_type, pay_mode in sp_keys:
                table = tables[(sp_type, pay_mode)]
                miss_subject = dict(subject, sp_pay_mode=pay_mode, sp_type=sp_type)
                if table is None:
                    builder.miss(miss_subject, "not_comparable",
                                 "the instance family has no SP discount data with SpnType=%s PayMode=%s, so "
                                 "the four-way comparison cannot be built for that plan type and payment mode"
                                 % (sp_type, pay_mode))
                    continue
                mult, sp_hourly, _, breakdown = table.blended_multiplier(comps, ctx, builder.warnings)
                if mult is None:
                    builder.miss(miss_subject, "not_comparable",
                                 "the pay-as-you-go baseline of components %s is %s per hour, which is not "
                                 "a positive price, so the four-way comparison cannot be built for "
                                 "SpnType=%s PayMode=%s"
                                 % (sorted({c["resource"] for c in comps}), P.ds(baseline),
                                    sp_type, pay_mode))
                    continue

                result = empty_result()
                result["result_kind"] = "discount_comparison"
                result["subject"] = subject
                result["billing"]["charge_type"] = None
                result["billing"]["payment_option"] = pay_mode
                result["billing"]["sp_type"] = sp_type
                result["availability"] = data["availability"]
                if data.get("availability_reason"):
                    result["availability_reason"] = data["availability_reason"]
                result["currency"] = data["pay_as_you_go"]["currency"]
                result["price_components"] = all_component_names(data["pay_as_you_go"]["components"])
                result["component_prices"] = component_prices_block(
                    data["pay_as_you_go"]["components"], D(1))
                result["prices"].update({
                    "trade_price": P.ds(baseline), "unit_hourly_price": P.ds(baseline),
                    "reference_quantity_total": P.ds(baseline * D(opts.quantity)),
                    "provider_price_unit": "currency_per_hour", "unit_verified": True,
                })
                result["source"] = source_block(data["pay_as_you_go"]["meta"],
                                                data["pay_as_you_go"]["params"])

                # 比较表：这一行同时摆着包月、包年和 SP 合同三个不同长度的期限，
                # 所以期限总额各自带期限名，跨期限排名只看每小时那一列。
                sp_contract_total = None if sp_hourly is None else sp_hourly * sp_contract_hours
                comparison = {
                    "scope": "whole_order_components",
                    # 按量不承诺任何期限，没有"自己的"期限总额可报，因此三个期限各给
                    # 一个，不挑其中一个当代表。
                    "pay_as_you_go": {
                        "unit_hourly_price": P.ds(baseline),
                        "compute_unit_hourly_price": P.ds(baseline_compute),
                        "monthly_term_total_price": (
                            P.ds(baseline * monthly_hours) if "monthly" in sub_modes else None),
                        "yearly_term_total_price": (
                            P.ds(baseline * yearly_hours) if "yearly" in sub_modes else None),
                        "sp_contract_term_total_price": P.ds(baseline * sp_contract_hours),
                        "upfront_price": P.ds(D(0)),
                        "savings_rate": P.ds(D(0)),
                        "campaigns": campaigns_block(data["pay_as_you_go"])},
                    "sp": {
                        "pay_mode": pay_mode,
                        "sp_type": sp_type,
                        "cycle": opts.sp_cycle,
                        "unit_hourly_price": P.ds(sp_hourly),
                        "term_total_price": P.ds(sp_contract_total),
                        "contract_total_commitment": P.ds(sp_contract_total),
                        # 只有全预付才一次付清；半预付/0 预付刻意留 null，报告写
                        # 「不适用」而不是「无」——那会被读成不用预付。
                        "upfront_cash_obligation": (
                            P.ds(sp_contract_total) if pay_mode == "total" else None),
                        "price_multiplier": P.ds(mult),
                        "chinese_discount": P.ds(P.chinese_discount(mult)),
                        "savings_rate": P.ds(P.savings_rate_from_multiplier(mult)),
                        "source_field": ",".join(sorted({b["source_field"] for b in breakdown
                                                         if b.get("source_field")})) or None,
                    },
                }
                comparison["sp"].update(compute_only_fields(
                    sp_instance_hourly_of(breakdown), baseline_compute, sp_contract_hours))
                comparison.update(sub_cols)
                for mode in ("monthly", "yearly"):
                    if mode not in sub_modes:
                        comparison[mode] = None
                result["comparison"] = comparison
                result["campaigns"] = campaigns_block(data["pay_as_you_go"])
                for mode in sub_modes:
                    campaign_asymmetry_note(result, data[mode], data["pay_as_you_go"], mode)
                result["discount"].update({
                    "baseline_hourly_price": P.ds(baseline),
                    "applied_price_multiplier": P.ds(mult),
                    "chinese_discount": P.ds(P.chinese_discount(mult)),
                    "savings_rate": P.ds(P.savings_rate_from_multiplier(mult)),
                    "source_field": comparison["sp"]["source_field"],
                    "module_breakdown": [serialize_breakdown(b) for b in breakdown],
                })
                result["comparable"] = True
                result["sample"] = {"scope": "single", "candidate_count": None,
                                    "available_count": None, "intersection_count": None,
                                    "missing_count": None}
                result["notes"].append(SP_SOURCE_NOTE)
                result["notes"].append(COMPUTE_ONLY_NOTE)
                if data["availability"] == "unknown":
                    result["notes"].append(
                        "the sellable status of this instance type is unknown and was not confirmed "
                        "either way; every amount below is a quotation, which says nothing about "
                        "whether it can be bought")
                builder.add(result)
                row_added = True
            if row_added:
                intersection.append(spec)

        summary = empty_result()
        summary["result_kind"] = "family_summary"
        summary["subject"] = {"region_id": rid, "zone_id": None, "instance_type": None,
                              "instance_family": family, "platform": opts.platform}
        summary["availability"] = "unknown"
        summary["price_components"] = []
        distribution = {}
        if "monthly" in sub_modes:
            distribution["monthly_price_multiplier"] = P.distribution(monthly_mults)
        if "yearly" in sub_modes:
            distribution["yearly_price_multiplier"] = P.distribution(yearly_mults)
        summary["distribution"] = distribution
        summary["sample"] = {
            "scope": scope,
            "candidate_count": candidate_count,
            "available_count": available_count,
            "intersection_count": len(intersection),
            "missing_count": candidate_count - len(intersection),
        }
        summary["source"] = {"api": "DescribeInstanceTypes+DescribePrice+QuerySavingsPlansDiscount",
                             "version": ECS_VERSION, "queried_at": iso_z(utcnow()),
                             "request_id": None, "client_trace_id": uuid.uuid4().hex,
                             "attempts": None, "latency_ms": None, "params": None}
        if scope == "specified_subset":
            summary["notes"].append("this summary is based on the %d instance types in your specified "
                                    "sample, not a whole-family conclusion"
                                    % len(intersection))
        if not intersection:
            label = "/".join({"pay_as_you_go": "pay-as-you-go", "monthly": "monthly",
                              "yearly": "annual"}[m] for m in requested)
            summary["notes"].append("the %s intersection sample is 0, so no "
                                    "instance-family discount ranking is produced" % label)
        summary["notes"].append(
            "the sellable instance-type count %d and the intersection sample count %d are two different "
            "bases and must not be mixed; missing instance types = candidates - intersection = %d"
            % (available_count, len(intersection), candidate_count - len(intersection)))
        if opts.skip_availability:
            summary["notes"].append(
                "--skip-availability was set, so no sellable status was queried: the sellable "
                "instance-type count is 0 by construction and every priced row carries availability "
                "unknown. That 0 is not evidence that any instance type is unsellable")
        builder.add(summary)


def serialize_breakdown(b):
    out = {"resource": b.get("resource"), "module": b.get("module"), "spec": b.get("spec"),
           "rate": P.ds(b.get("rate")), "source_field": b.get("source_field"),
           "match": b.get("match"),
           "catalog_rate": P.ds(b.get("catalog_rate")),
           "contract_rate": P.ds(b.get("contract_rate")),
           "component_original_price": P.ds(b.get("component_original_price")),
           "catalog_sp_price": P.ds(b.get("catalog_sp_price")),
           "capped_by_pay_as_you_go": b.get("capped_by_pay_as_you_go")}
    if "component_price" in b:
        out["component_price"] = P.ds(b["component_price"])
    if "component_sp_price" in b:
        out["component_sp_price"] = P.ds(b["component_sp_price"])
    return out


def collect_three_prices(client, builder, meta_resolver, rid, spec, opts, family, modes=CHARGE_TYPES):
    out = {"error": None, "availability": "unknown"}
    for mode in modes:
        params = dp_base_params(rid, spec, opts.platform, opts.zone)
        apply_disk_and_bandwidth(params, opts, client, builder)
        if mode == "pay_as_you_go":
            params.update({"ResourceType": "instance", "PriceUnit": "Hour", "Period": 1})
        elif mode == "monthly":
            params.update({"PriceUnit": "Month", "Period": opts.monthly_period})
        else:
            params.update({"PriceUnit": "Year", "Period": opts.yearly_period})
        try:
            out[mode] = query_price(client, builder, params, mode)
        except api.ApiError as exc:
            out["error"] = exc
            return out
    # 可售状态按实际计价的付费方式查：有包月/包年就用 PrePaid，只按量就用 PostPaid。
    avail_charge = "monthly" if ("monthly" in modes or "yearly" in modes) else "pay_as_you_go"
    if opts.skip_availability:
        out["availability"], out["availability_reason"] = "unknown", "skipped"
        return out
    avail = availability_map(client, builder, rid, spec, avail_charge, opts.zone)
    out["availability"] = avail.get(opts.zone or "*", "unknown")
    # 原因必须跟着状态走：丢了它，渲染器会把「查询成功但没有可售记录」写成「状态查询失败」；
    # 反过来把查询失败写成 no_sellable_record 同样是断言没查过的事实。
    reason = availability_reason_of(avail)
    if reason:
        out["availability_reason"] = reason
    return out


# ------------------------------------------------------------------ 场景八

def cmd_subscription_sp(opts, client, builder, meta_resolver):
    durations = list(opts.durations or ["P1M", "P1Y", "P3Y"])
    sp_keys = [(t, m) for t in opts.sp_types for m in opts.sp_pay_modes]
    valid = []
    for dur in durations:
        if dur in P.OBSERVATION_PERIODS:
            valid.append(dur)
        else:
            builder.miss({}, "invalid_parameter",
                         "comparison period %r is invalid; only P1M/P1Y/P3Y are supported, and the "
                         "closest period is not chosen on your behalf" % dur)
    durations = valid
    if not durations:
        return
    regions = []
    region_api_failed = False
    for text in opts.region:
        try:
            regions.append(meta_resolver.resolve_region(text)[0])
        except api.ApiError as exc:
            region_api_failed = True
            builder.miss_from_error({"region_id": text}, exc,
                                    extra_note="DescribeRegions failed, so this region name could not be resolved")
        except ValueError as exc:
            builder.miss({"region_id": text}, "invalid_parameter", str(exc))
    if not regions:
        # 地域解析被 API 失败挡住时，缺口已经是那条真错误码，不能再补一句「参数没给地域」。
        if not region_api_failed:
            builder.miss({}, "invalid_parameter",
                         "the subscription vs SP comparison requires a region and has no implicit region "
                         "; ask the user for one")
        return

    schema = js.load(SUBSCRIPTION_SP_SCHEMA_PATH)
    patched = patch_schema_hours(schema, builder.hours)
    if patched != schema:
        schema = patched
        builder.warn("--hours-convention set the hours used for the structural check to %s per month, "
                     "%s per year and %s for three years, so the check uses the same numbers as the "
                     "prices reported here"
                     % (builder.hours.observation_hours("P1M"),
                        builder.hours.observation_hours("P1Y"),
                        builder.hours.observation_hours("P3Y")))

    for rid in regions:
        for text in opts.instance_type:
            it, changed = normalize_instance_type(text)
            if changed:
                builder.warn("instance type name %r was normalized to %r" % (text, it))
            subject = {"region_id": rid, "zone_id": opts.zone, "instance_type": it,
                       "instance_family": None, "platform": opts.platform}
            family = meta_resolver.family_of(it)
            if not family:
                builder.miss(subject, "invalid_parameter",
                             "the instance family of instance type %s cannot be resolved: it cannot be "
                             "used in an SP comparison, and the discount of a similar-named family is "
                             "not borrowed" % it)
                continue
            subject["instance_family"] = family

            def subscription_quote(dur):
                """独立查一次包月/包年价：它与按量基线是两枪，基线失败不该连带丢掉它。"""
                ppu, pp = (("Month", 1) if dur == "P1M" else
                           (("Year", 1) if dur == "P1Y" else ("Year", 3)))
                sparams = dp_base_params(rid, it, opts.platform, opts.zone)
                apply_disk_and_bandwidth(sparams, opts, client, builder)
                sparams.update({"PriceUnit": ppu, "Period": pp})
                try:
                    sub = query_price(client, builder, sparams, "subscription")
                except api.ApiError as exc:
                    builder.miss_from_error(dict(subject, observation_period=dur), exc,
                                            extra_note="the direct subscription pricing query failed; a short-period price multiplied up is not used as a substitute")
                    return None
                if sub["trade_price"] is None:
                    builder.miss(dict(subject, observation_period=dur), "no_quote",
                                 "the subscription %s/%s has no TradePrice, so no comparison is "
                                 "produced for the period you asked about, and the savings-plan amount "
                                 "calculated from the discount rate is not presented as a comparison result"
                                 % (ppu, pp), sub["request_id"], sub["meta"]["client_trace_id"])
                    return None
                return sub

            def subscription_only_leg(dur, sub):
                """基线腿失败时的订阅腿：只报已经查到的包月/包年价，可比性标 false。"""
                obs_hours = builder.hours.observation_hours(dur)
                sub_hourly = P.safe_div(sub["trade_price"], obs_hours)
                sub_compute = instance_hourly_of(sub["components"])
                result = empty_result()
                result["result_kind"] = "subscription_sp_price_comparison"
                result["subject"] = dict(subject)
                result["billing"].update({
                    "charge_type": None, "period_iso8601": dur,
                    "provider_period": P.OBSERVATION_TO_PROVIDER_PERIOD[dur],
                    "term_hours": P.ds(obs_hours, 0),
                })
                result["availability"], result["availability_reason"] = _leg_availability(
                    opts, client, builder, subject)
                result["comparable"] = False
                result["currency"] = sub["currency"]
                result["price_components"] = all_component_names(sub["components"])
                result["component_prices"] = component_prices_block(sub["components"], obs_hours)
                result["prices"].update({
                    "trade_price": P.ds(sub["trade_price"]),
                    "term_total_price": P.ds(sub["trade_price"]),
                    "unit_hourly_price": P.ds(sub_hourly),
                    "provider_price_unit": "currency_per_hour", "unit_verified": True,
                })
                result["comparison"] = {
                    "scope": "whole_order_components",
                    "observation_period": dur,
                    "observation_hours": P.ds(obs_hours, 0),
                    "pay_as_you_go": {"unit_hourly_price": None, "compute_unit_hourly_price": None,
                                      "compute_term_total_price": None, "term_total_price": None,
                                      "upfront_price": None, "savings_rate": None},
                    "subscription": {
                        "term": dur, "unit_hourly_price": P.ds(sub_hourly),
                        "term_total_price": P.ds(sub["trade_price"]),
                        "upfront_price": P.ds(sub["trade_price"]),
                        "price_multiplier": None, "chinese_discount": None, "savings_rate": None,
                        "compute_unit_hourly_price": P.ds(
                            None if sub_compute is None else sub_compute / obs_hours),
                        "compute_term_total_price": P.ds(sub_compute),
                        "compute_price_multiplier": None, "compute_chinese_discount": None,
                        "compute_savings_rate": None},
                }
                result["campaigns"] = campaigns_block(sub)
                result["source"] = source_block(sub["meta"], sub["params"])
                result["notes"].append(
                    "the pay-as-you-go baseline leg produced no usable price, so this row reports only "
                    "the subscription price the API returned for %s; no saving rate, difference or "
                    "ranking against pay-as-you-go is computed, and the savings-plan side was not "
                    "calculated because it needs that baseline" % dur)
                builder.add(result)

            baseline = None
            try:
                baseline = query_payg(client, builder, rid, it, opts)
            except api.ApiError as exc:
                builder.miss_from_error(
                    subject, exc,
                    extra_note="the pay-as-you-go baseline failed; the subscription legs are still "
                               "quoted, only the comparison against pay-as-you-go is lost")
            if baseline is not None and not P.positive(baseline["trade_price"]):
                builder.miss(subject, "no_quote",
                             "the pay-as-you-go baseline TradePrice=%s (missing/0/negative); no division "
                             "or discount calculation is performed"
                             % baseline["trade_price"])
                baseline = None
            if baseline is None:
                # 基线失败不再整行丢弃：包月/包年价是独立查到的事实，该出就出，只把可比性标 false。
                for dur in durations:
                    sub = subscription_quote(dur)
                    if sub is not None:
                        subscription_only_leg(dur, sub)
                continue
            base_components = priced_components(baseline["components"])
            base_names = sorted({c["resource"] for c in base_components})

            tables_cache = {}

            def sp_tables(cycle):
                # 每个「SP 类型 × 预付方式」一张折扣表：率既按方式配也按类型配，只算
                # 一种等于替客户挑了商品和付款方式。
                out, metas, reported = {}, {}, set()
                for sp_type, pay_mode in sp_keys:
                    key = (cycle, sp_type, pay_mode)
                    cell = (sp_type, pay_mode)
                    if key in tables_cache:
                        cached, cached_meta, was_reported = tables_cache[key]
                        out[cell], metas[cell] = cached, cached_meta
                        if was_reported:
                            reported.add(cell)
                        continue
                    try:
                        citems, cmeta = query_sp_discount(client, builder, rid, family, sp_type,
                                                          cycle, pay_mode, opts.commodity_code,
                                                          currency=baseline["currency"])
                    except api.ApiError as exc:
                        builder.miss_from_error(dict(subject, sp_cycle=cycle, sp_pay_mode=pay_mode,
                                                     sp_type=sp_type),
                                                exc, extra_note="the SP discount query failed")
                        out[cell], metas[cell] = None, None
                        reported.add(cell)
                        tables_cache[key] = (None, None, True)
                        continue
                    w = []
                    out[cell] = sp_table(builder, citems, rid, family, sp_type, cycle,
                                         pay_mode, w) if citems else None
                    metas[cell] = cmeta
                    for x in w:
                        builder.warn(x)
                    tables_cache[key] = (out[cell], cmeta, False)
                return out, metas, reported

            for dur in durations:
                cycle = "1:Year" if dur in ("P1M", "P1Y") else "3:Year"
                tables, sp_metas, reported = sp_tables(cycle)
                ctx = component_context(baseline["components"], it, family, opts)

                sub = subscription_quote(dur)
                if sub is None:
                    continue
                sub_components = sorted({c["resource"] for c in priced_components(sub["components"])})
                if sub_components != base_names:
                    builder.miss(dict(subject, observation_period=dur), "not_comparable",
                                 "the subscription price components %s do not match the pay-as-you-go "
                                 "baseline components %s (a Windows image or different system-disk "
                                 "defaults can both cause this), so no difference is computed"
                                 % (sub_components, base_names))
                    continue
                if sub["currency"] != baseline["currency"]:
                    builder.miss(dict(subject, observation_period=dur), "not_comparable",
                                 "the currencies differ (pay-as-you-go %s vs subscription %s), so no "
                                 "difference or saving rate is computed"
                                 % (baseline["currency"], sub["currency"]))
                    continue

                # 订阅那一列与 SP 的类型和预付方式都无关，上面查一次；SP 那一列按
                # 「类型 × 方式」各出一条。
                for sp_type, pay_mode in sp_keys:
                    cell = (sp_type, pay_mode)
                    miss_subject = dict(subject, observation_period=dur, sp_cycle=cycle,
                                        sp_pay_mode=pay_mode, sp_type=sp_type)
                    table = tables.get(cell)
                    if table is None:
                        if cell not in reported:
                            builder.miss(miss_subject, "not_comparable",
                                         "instance family %s in %s has no SP discount with SpnType=%s "
                                         "Cycle=%s PayMode=%s, so no comparison is produced for this period, "
                                         "plan type and payment mode; discounts from a marketing page, or "
                                         "discounts of another plan type or payment mode, are not used"
                                         % (family, rid, sp_type, cycle, pay_mode))
                        continue
                    mult, sp_hourly, _, breakdown = table.blended_multiplier(
                        base_components, ctx, builder.warnings)
                    if mult is None:
                        builder.miss(miss_subject, "not_comparable",
                                     "the pay-as-you-go baseline of components %s is %s per hour, which "
                                     "is not a positive price, so the savings-plan amount cannot be "
                                     "calculated for SpnType=%s PayMode=%s"
                                     % (base_names, P.ds(baseline["trade_price"]), sp_type, pay_mode))
                        continue

                    exact, obj, identity_errors = P.build_subscription_sp_comparison(
                        dur, sub["trade_price"], baseline["trade_price"], mult, opts.quantity,
                        builder.hours,
                        ",".join(sorted({b["source_field"] for b in breakdown
                                         if b.get("source_field")})) or None,
                        base_names, base_names, sub["currency"],
                        subscription_request_id=sub["request_id"],
                        sp_request_id=(sp_metas.get(cell) or {}).get("request_id"),
                        sp_type=sp_type, pay_mode=pay_mode)
                    identity_errors.extend(P.validate_identities(exact, opts.quantity))
                    if identity_errors:
                        builder.miss(miss_subject, "failed_validation",
                                     "identity validation failed, so no successful comparison object is "
                                     "generated: %s"
                                     % "; ".join(identity_errors),
                                     sub["request_id"], sub["meta"]["client_trace_id"])
                        continue

                    sem_errors = P.validate_serialized(obj)
                    struct_errors, unsupported = js.validate(obj, schema)
                    if struct_errors or sem_errors:
                        detail = "; ".join(struct_errors + sem_errors)
                        if unsupported:
                            builder.warn("keywords not implemented by the Schema validator: %s" % "; ".join(unsupported))
                        builder.miss(miss_subject, "failed_validation",
                                     "the Scenario 8 structural/semantic validation did not pass, so no "
                                     "lower-cost option or saving conclusion is produced: %s"
                                     % detail, sub["request_id"], sub["meta"]["client_trace_id"])
                        continue

                    result = empty_result()
                    result["result_kind"] = "subscription_sp_price_comparison"
                    result["subject"] = dict(subject)
                    result["billing"].update({
                        "charge_type": None,
                        "period_iso8601": dur,
                        "provider_period": P.OBSERVATION_TO_PROVIDER_PERIOD[dur],
                        "payment_option": pay_mode,
                        "sp_type": sp_type,
                        "term_hours": P.ds(builder.hours.observation_hours(dur), 0),
                    })
                    result["availability"], result["availability_reason"] = _leg_availability(
                        opts, client, builder, subject)
                    result["comparable"] = True
                    result["currency"] = sub["currency"]
                    result["price_components"] = base_names
                    result["component_prices"] = component_prices_block(baseline["components"], D(1))
                    result["prices"].update({
                        "trade_price": P.ds(baseline["trade_price"]),
                        "unit_hourly_price": P.ds(baseline["trade_price"]),
                        "reference_quantity_total": P.ds(baseline["trade_price"] * D(opts.quantity)),
                        "provider_price_unit": "currency_per_hour", "unit_verified": True,
                    })
                    result["discount"].update({
                        "baseline_hourly_price": P.ds(baseline["trade_price"]),
                        "applied_price_multiplier": P.ds(mult),
                        "chinese_discount": P.ds(P.chinese_discount(mult)),
                        "savings_rate": P.ds(P.savings_rate_from_multiplier(mult)),
                        "source_field": obj["savings_plan"]["discount_source_field"],
                        "module_breakdown": [serialize_breakdown(b) for b in breakdown],
                    })
                    result["subscription_sp_comparison"] = obj
                    # 统一比较表：ri / discount-compare / subscription-sp 三个场景的同名
                    # 同义，报告层只读这一块，不再各场景挑一套指标。这里三方共用同一个观察窗，
                    # 所以同一行内的期限总额可比；跨期限仍然只比每小时。
                    obs_hours = builder.hours.observation_hours(dur)
                    base_hourly = baseline["trade_price"]
                    baseline_compute = instance_hourly_of(baseline["components"])
                    sub_hourly = P.safe_div(P.dec(obj["subscription"]["unit_period_total"]), obs_hours)
                    sub_mult = P.price_multiplier(sub_hourly, base_hourly)
                    result["comparison"] = {
                        "scope": "whole_order_components",
                        "observation_period": dur,
                        "observation_hours": P.ds(obs_hours, 0),
                        "pay_as_you_go": {
                            "unit_hourly_price": P.ds(base_hourly),
                            "compute_unit_hourly_price": P.ds(baseline_compute),
                            "compute_term_total_price": P.ds(
                                None if baseline_compute is None else baseline_compute * obs_hours),
                            "term_total_price":
                                P.ds(None if base_hourly is None else base_hourly * obs_hours),
                            "upfront_price": P.ds(D(0)),
                            "savings_rate": P.ds(D(0))},
                        "subscription": {
                            "term": dur,
                            "unit_hourly_price": P.ds(sub_hourly),
                            "term_total_price": obj["subscription"]["unit_period_total"],
                            # 包月/包年是一次付清整个期限，所以预付额就是期限总额。
                            "upfront_price": obj["subscription"]["unit_period_total"],
                            "price_multiplier": P.ds(sub_mult),
                            "chinese_discount": P.ds(P.chinese_discount(sub_mult)),
                            "savings_rate": P.ds(P.savings_rate_from_multiplier(sub_mult))},
                        "savings_plan": {
                            "pay_mode": pay_mode, "sp_type": sp_type, "cycle": cycle, "term": dur,
                            "contract_period": obj["savings_plan"]["contract_period"],
                            "unit_hourly_price": obj["savings_plan"]["effective_hourly_cost"],
                            "term_total_price":
                                obj["savings_plan"]["unit_observation_period_allocated_total"],
                            "contract_total_commitment":
                                obj["savings_plan"]["unit_contract_total_commitment"],
                            "upfront_cash_obligation":
                                obj["savings_plan"]["unit_upfront_cash_obligation"],
                            "price_multiplier": obj["savings_plan"]["price_multiplier"],
                            "chinese_discount": P.ds(P.chinese_discount(mult)),
                            "savings_rate": P.ds(P.savings_rate_from_multiplier(mult))},
                    }
                    result["comparison"]["subscription"].update(compute_only_fields(
                        P.safe_div(instance_hourly_of(sub["components"]), obs_hours),
                        baseline_compute, obs_hours))
                    result["comparison"]["savings_plan"].update(compute_only_fields(
                        sp_instance_hourly_of(breakdown), baseline_compute, obs_hours))
                    result["campaigns"] = campaigns_block(sub)
                    result["source"] = source_block(baseline["meta"], baseline["params"])
                    campaign_asymmetry_note(result, sub, baseline, "subscription")
                    result["notes"].append(SP_SOURCE_NOTE)
                    result["notes"].append(COMPUTE_ONLY_NOTE)
                    if dur == "P1M":
                        result["notes"].append(obj["comparison_result"]["commitment_warning"])
                    tie_note = P.display_precision_tie_note(
                        exact["comparison_result"]
                        ["unit_period_cost_difference_subscription_minus_sp"])
                    if tie_note:
                        result["notes"].append(tie_note)
                    if opts.quantity != 1:
                        result["notes"].append("unit_* fields are the price of one instance; quantity_* "
                                               "fields are that price × %d instances"
                                               % opts.quantity)
                    builder.add(result)


def query_payg(client, builder, rid, it, opts):
    params = dp_base_params(rid, it, opts.platform, opts.zone)
    apply_disk_and_bandwidth(params, opts, client, builder)
    params.update({"ResourceType": "instance", "PriceUnit": "Hour", "Period": 1})
    return query_price(client, builder, params, "payg")


def patch_schema_hours(schema, hours):
    text = json.dumps(schema, ensure_ascii=False)
    for period in P.OBSERVATION_PERIODS:
        value = hours.observation_hours(period)
        doc_value = {"P1M": "720", "P1Y": "8760", "P3Y": "26280"}[period]
        text = text.replace('{"const": "%s"}' % doc_value,
                            '{"const": "%s"}' % P.ds(value, 0))
    return json.loads(text)


# ------------------------------------------------------------------ 场景六 Spot 实时

def cmd_spot(opts, client, builder, meta_resolver):
    # --region 可重复：逐地域解析并全部询价，绝不静默只取第一个。
    resolved_regions = []
    for text in opts.region:
        try:
            rid, _ = meta_resolver.resolve_region(text)
            resolved_regions.append(rid)
        except api.ApiError as exc:
            builder.miss_from_error({"region_id": text}, exc,
                                    extra_note="DescribeRegions failed, so this region name could not be resolved")
        except ValueError as exc:
            builder.miss({"region_id": text}, "invalid_parameter", str(exc))
    if not resolved_regions:
        return
    if opts.zones and len(resolved_regions) > 1:
        builder.miss({"region_id": ", ".join(resolved_regions)}, "invalid_parameter",
                     "explicit --zone values belong to one region, but %d regions were requested; "
                     "run spot once per region with that region's zones, or omit --zone so each "
                     "region's zones are enumerated" % len(resolved_regions))
        return
    rid = resolved_regions[0]
    if opts.spot_strategy == "SpotWithPriceLimit":
        limit = P.dec(opts.spot_price_limit)
        if limit is None or limit <= P.ZERO:
            builder.miss({"region_id": rid}, "invalid_parameter",
                         "SpotWithPriceLimit requires a spot_price_limit greater than 0; that "
                         "requirement is this Skill's own convention — DescribePrice takes no "
                         "SpotPriceLimit parameter, so the cap never reaches a pricing query")
            return
        if -limit.as_tuple().exponent > 3:
            # 这条是本 Skill 自己的约定，不是接口约束：DescribePrice 根本没有 SpotPriceLimit
            # 这个参数，下单侧对位数的要求也没实测过，所以拒因必须自带依据，
            # 否则回答会把它说成"接口拒了这个价"。
            builder.miss({"region_id": rid}, "invalid_parameter",
                         "spot_price_limit accepts at most 3 decimal places; got %r. That limit is "
                         "this Skill's own convention — quoted spot prices carry 3 decimals, and "
                         "DescribePrice takes no SpotPriceLimit parameter, so the cap never reaches "
                         "a pricing query — not an API rejection of the value" % opts.spot_price_limit)
            return
    elif opts.spot_price_limit:
        builder.warn("with spot_strategy=%s your spot_price_limit is echoed as a display field only; it "
                     "takes no part in the pricing query or the discount calculation. DescribePrice has "
                     "no SpotPriceLimit parameter (measured)" % opts.spot_strategy)

    family_by_type = {}
    instance_types = []
    for it_text in opts.instance_type:
        it, changed = normalize_instance_type(it_text)
        if changed:
            builder.warn("instance type name %r was normalized to %r" % (it_text, it))
        family_by_type[it] = meta_resolver.family_of(it)
        instance_types.append(it)

    jobs = []
    for rid in resolved_regions:
        zone_ids = list(opts.zones) if opts.zones else []
        if not zone_ids:
            try:
                zone_ids = meta_resolver.zones(rid, spot_strategy=opts.spot_strategy)
            except api.ApiError as exc:
                builder.miss_from_error({"region_id": rid}, exc, extra_note="zone enumeration failed")
                continue
            if not zone_ids:
                builder.miss({"region_id": rid}, "unavailable",
                             "DescribeZones returned no zone; no pseudo region-wide uniform price is returned")
                continue
            builder.warn("no zone was specified: DescribeZones(SpotStrategy=%s) enumerated %d candidate "
                         "zones, which were queried zone by zone"
                         % (opts.spot_strategy, len(zone_ids)))
        for it in instance_types:
            for zid in zone_ids:
                jobs.append((rid, zid, it))

    def run(job):
        rid, zid, it = job
        out = {"region_id": rid, "zone_id": zid, "instance_type": it, "errors": []}
        for label, strategy in (("spot", opts.spot_strategy), ("baseline", "NoSpot")):
            params = dp_base_params(rid, it, opts.platform, zid)
            apply_disk_and_bandwidth(params, opts, client, builder)
            params.update({"ResourceType": "instance", "PriceUnit": "Hour", "Period": 1,
                           "SpotStrategy": strategy, "SpotDuration": opts.spot_duration})
            try:
                out[label] = query_price(client, builder, params, label)
            except api.ApiError as exc:
                out["errors"].append((label, exc))
        if not opts.skip_availability:
            avail = availability_map(client, builder, rid, it, "spot", zid, opts.spot_strategy)
            out["availability"] = avail.get(zid, "unknown")
            reason = availability_reason_of(avail)
            if reason:
                out["availability_reason"] = reason
        else:
            out["availability"] = "unknown"
            out["availability_reason"] = "skipped"
        return out

    for out in parallel(run, jobs, opts.max_parallel):
        subject = {"region_id": out["region_id"], "zone_id": out["zone_id"], "instance_type": out["instance_type"],
                   "instance_family": family_by_type[out["instance_type"]],
                   "platform": opts.platform}
        for label, exc in out["errors"]:
            builder.miss_from_error(dict(subject, leg=label), exc)
        if "spot" not in out:
            continue
        spot = out["spot"]
        # 基线腿失败（或币种不同）只影响可比性，不该连带丢掉已经查到的 spot 价：
        # spot 行照出，comparable=false，按量那一侧留 null。
        base = out.get("baseline")
        if spot["trade_price"] is None:
            builder.miss(subject, "no_quote",
                         "Spot has no latest quotation: your bid limit, the original price and the "
                         "latest historical value are not used as substitutes. RequestId %s"
                         % spot["request_id"], spot["request_id"], spot["meta"]["client_trace_id"])
            continue
        currency_mismatch = base is not None and spot["currency"] != base["currency"]
        if currency_mismatch:
            builder.miss(subject, "not_comparable",
                         "the Spot currency (%s) differs from the pay-as-you-go baseline currency (%s), "
                         "so no discount is computed; the Spot quotation itself is still reported" %
                         (spot["currency"], base["currency"]))
        if base is None:
            builder.miss(subject, "not_comparable",
                         "the pay-as-you-go baseline leg produced no price, so this Spot quotation has "
                         "nothing to be compared against; the Spot price itself is still reported and "
                         "the baseline side is left empty")
        spot_comps = sorted({c["resource"] for c in priced_components(spot["components"])})
        base_comps = sorted({c["resource"] for c in priced_components(base["components"])}) \
            if base is not None else []

        result = empty_result()
        result["result_kind"] = "spot_realtime_price"
        result["subject"] = subject
        result["billing"].update({
            "charge_type": "spot", "provider_period": "Hour:1",
            "spot_strategy": opts.spot_strategy, "spot_duration": str(opts.spot_duration),
            "spot_price_limit": P.ds(P.dec(opts.spot_price_limit)) if opts.spot_strategy ==
            "SpotWithPriceLimit" else None,
        })
        result["availability"] = out["availability"]
        if out.get("availability_reason"):
            result["availability_reason"] = out["availability_reason"]
        result["currency"] = spot["currency"]
        result["price_components"] = all_component_names(spot["components"])
        result["component_prices"] = component_prices_block(spot["components"], D(1))
        result["prices"].update({
            "trade_price": P.ds(spot["trade_price"]),
            "spot_price": P.ds(spot["trade_price"]),
            "origin_price": P.ds(base["trade_price"]) if base is not None else None,
            "unit_hourly_price": P.ds(spot["trade_price"]),
            "reference_quantity_total": P.ds(spot["trade_price"] * D(opts.quantity)),
            "provider_price_unit": "currency_per_hour", "unit_verified": True,
        })
        mult = None
        if base is not None and not currency_mismatch and spot_comps == base_comps \
                and P.positive(base["trade_price"]):
            mult = P.price_multiplier(spot["trade_price"], base["trade_price"])
        else:
            if base is None:
                result["notes"].append("the pay-as-you-go baseline query failed, so no discount is "
                                       "computed; the Spot quotation above is still the price the API "
                                       "returned for this zone")
            elif currency_mismatch:
                result["notes"].append("the Spot currency (%s) differs from the pay-as-you-go baseline "
                                       "currency (%s), so no discount is computed"
                                       % (spot["currency"], base["currency"]))
            elif spot_comps != base_comps:
                result["notes"].append("the Spot components %s do not match the pay-as-you-go baseline "
                                       "components %s, so no discount is computed"
                                       % (spot_comps, base_comps))
            if base is not None and not P.positive(base["trade_price"]):
                result["notes"].append("the pay-as-you-go baseline is 0/missing, so no discount is computed")
        # 该可用区无 Spot 供给时 DescribePrice 回落为按量价，乘数恰好为 1、节省 0%，
        # 照原样展示会被读成「Spot 与按量同价」。结合可售状态识别回落。
        if mult == D(1) and out["availability"] not in ("available", "closed"):
            mult = None
            result["notes"].append(
                "the Spot sellable status of this zone is %s and the Spot quotation is exactly the same "
                "as the pay-as-you-go baseline (%s): when there is no Spot supply, DescribePrice falls "
                "back to the pay-as-you-go price, which is not a real Spot discount, so no price "
                "multiplier is computed"
                % (out["availability"], P.ds(spot["trade_price"])))
        # 反过来也成立：拿到了看似真实的折扣，但该可用区并不在售（ClosedWithStock）。
        # DescribePrice 既不校验库存也不校验售卖状态，照原样展示会被读成
        # 「现在就能按这个价买到」。
        if mult is not None and out["availability"] != "available":
            result["notes"].append(
                "the Spot sellable status of this zone is %s (not available): %s is only a quotation and "
                "does not mean you can create a Spot instance at this price right now"
                % (out["availability"], P.ds(spot["trade_price"])))
        result["discount"].update({
            "baseline_hourly_price": P.ds(base["trade_price"]) if base is not None else None,
            "applied_price_multiplier": P.ds(mult),
            "chinese_discount": P.ds(P.chinese_discount(mult)),
            "savings_rate": P.ds(P.savings_rate_from_multiplier(mult)),
            "source_field": "DescribePrice(SpotStrategy).TradePrice",
        })
        # 抢占式实例不承诺任何期限，所以比较表里的「时长」与「总价」两列对它
        # 不存在，不是查不到：这里只给每小时价、一次性预付和相对按量的节省。
        spot_compute = instance_hourly_of(spot["components"])
        base_compute = instance_hourly_of(base["components"]) if base is not None else None
        result["comparison"] = {
            "scope": "whole_order_components",
            "pay_as_you_go": {"unit_hourly_price": P.ds(base["trade_price"]) if base is not None else None,
                              "compute_unit_hourly_price": P.ds(base_compute),
                              "upfront_price": P.ds(D(0)) if base is not None else None,
                              "savings_rate": P.ds(D(0)) if base is not None else None},
            "spot": {
                "unit_hourly_price": P.ds(spot["trade_price"]),
                "upfront_price": P.ds(D(0)),
                "price_multiplier": P.ds(mult),
                "chinese_discount": P.ds(P.chinese_discount(mult)),
                "savings_rate": P.ds(P.savings_rate_from_multiplier(mult)),
                "quoted_at": iso_z(utcnow()),
                "is_price_lock": False,
            },
        }
        # 整单乘数置空（无供给回落/组件不齐）时，仅实例规格列的比率同步置空：
        # 回落价恰好等于按量，照算会输出 1 倍/10 折/0%，被读成「Spot 没优惠」。
        spot_compute_mult = P.price_multiplier(spot_compute, base_compute) if mult is not None else None
        result["comparison"]["spot"].update({
            "compute_unit_hourly_price": P.ds(spot_compute),
            "compute_price_multiplier": P.ds(spot_compute_mult),
            "compute_chinese_discount": P.ds(P.chinese_discount(spot_compute_mult)),
            "compute_savings_rate": P.ds(P.savings_rate_from_multiplier(spot_compute_mult)),
        })
        result["comparable"] = mult is not None
        result["source"] = source_block(spot["meta"], spot["params"])
        result["notes"].append("the latest Spot quotation is not a price lock; the actual creation "
                               "price, running price and stock can change")
        result["notes"].append(
            "the Spot discount applies to the compute components (instanceType and image) only: "
            "the system disk and any priced bandwidth keep their pay-as-you-go prices, so the "
            "whole-order ratio is not the Spot discount rate; compute_price_multiplier is the "
            "instanceType-component ratio against the pay-as-you-go instanceType component")
        if opts.spot_duration == 0:
            result["notes"].append("the protection period is 0 hours: the instance can be reclaimed "
                                   "at any moment, so only interruptible workloads fit it")
        else:
            result["notes"].append("the protection period is %s hours; after it ends, retention or "
                                   "release is decided by the market price and stock"
                                   % opts.spot_duration)
        if opts.spot_strategy == "SpotWithPriceLimit":
            result["notes"].append("your bid limit %s is the maximum price you stated, not the actual "
                                   "trade price: DescribePrice takes no SpotPriceLimit parameter, so it "
                                   "takes no part in this quote or in the discount calculation"
                                   % opts.spot_price_limit)
        result["note_codes"] = [{"code": "spot_protection",
                                 "params": {"hours": str(opts.spot_duration)}}]
        if opts.spot_strategy == "SpotWithPriceLimit":
            result["note_codes"].append({"code": "spot_bid_limit",
                                         "params": {"limit": P.ds(P.dec(opts.spot_price_limit))}})
        builder.add(result)


# ------------------------------------------------------------------ 场景七 Spot 历史

def cmd_spot_history(opts, client, builder, meta_resolver):
    if reject_extra_regions(opts, builder):
        return
    it, changed = normalize_instance_type(opts.instance_type[0])
    if changed:
        builder.warn("instance type name %r was normalized to %r" % (opts.instance_type[0], it))
    subject = {"region_id": opts.region[0],
               "zone_id": opts.zones[0] if len(opts.zones) == 1 else None, "instance_type": it}
    now = utcnow()
    try:
        end = parse_time(opts.spot_end_time, end_of_day=True) if opts.spot_end_time else now
        start = parse_time(opts.spot_start_time) if opts.spot_start_time \
            else end - datetime.timedelta(hours=24)
    except ValueError as exc:
        builder.miss(subject, "invalid_parameter", str(exc))
        return
    if start >= end:
        builder.miss(subject, "invalid_time_range",
                     "the start time %s is not earlier than the end time %s" % (iso_z(start), iso_z(end)))
        return
    # 边界判在跨度上，不判在「起点距 now 多久」上：后者锚定在执行时刻，
    # 一个正好 30 天的区间会因为命令跑晚了几分钟而被拒，验收要求的
    # 「30 天精确边界通过 / 超过边界 1 秒失败」就无法确定性验证。
    span = end - start
    if span > datetime.timedelta(days=30):
        builder.miss(subject, "invalid_time_range",
                     "the Spot history range is capped at 30 days; your requested span of %d days %d "
                     "seconds (%s ~ %s) exceeds it. Shorten the range — it is not silently trimmed"
                     % (span.days, span.seconds, iso_z(start), iso_z(end)))
        return
    if end > now + datetime.timedelta(minutes=5):
        builder.miss(subject, "invalid_time_range",
                     "the requested Spot history range (%s ~ %s) is in the future: the end time "
                     "exceeds the current UTC time %s plus the 5-minute future tolerance "
                     "(latest allowed end time %s); the requested range is not silently changed"
                     % (iso_z(start), iso_z(end), iso_z(now),
                        iso_z(now + datetime.timedelta(minutes=5))))
        return
    rid = resolve_single_region(meta_resolver, builder, opts.region[0])
    if rid is None:
        return
    if not opts.spot_start_time:
        builder.warn("no start time was specified: the last 24 hours are used by default and "
                     "**StartTime is passed explicitly**. The server-side default StartTime of "
                     "DescribeSpotPriceHistory is EndTime-3 hours, so omitting it would silently lose "
                     "21 hours of data.")

    zone_ids = list(opts.zones) if opts.zones else []
    if not zone_ids:
        # 可用区枚举失败要带地域/规格记缺口，不能让异常裸抛到 main 把 subject 丢成 {}。
        try:
            zone_ids = meta_resolver.zones(rid, spot_strategy="SpotAsPriceGo")
        except api.ApiError as exc:
            builder.miss_from_error({"region_id": rid, "instance_type": it}, exc,
                                    extra_note="DescribeZones failed, so no zone could be enumerated "
                                               "for the history query")
            return
        if not zone_ids:
            builder.miss({"region_id": rid, "instance_type": it}, "unavailable",
                         "DescribeZones returned no zone; the history query is not sent without a zone "
                         "and no region-wide uniform price is substituted")
            return
        builder.warn("no zone was specified: %d zones were enumerated and returned per zone; the "
                     "API-undefined \"range returned when ZoneId is omitted\" behaviour is not relied "
                     "on" % len(zone_ids))

    ostype = P.PLATFORM_TO_SPOT_OSTYPE[opts.platform]
    display_tz = datetime.timezone(datetime.timedelta(hours=opts.display_utc_offset),
                                    name="UTC%+d" % opts.display_utc_offset)
    family = meta_resolver.family_of(it)

    for zid in zone_ids:
        subject = {"region_id": rid, "zone_id": zid, "instance_type": it,
                   "instance_family": family, "platform": opts.platform}
        records, pages, next_offset, seen_offsets = [], 0, 0, set()
        last_request_id, last_trace = None, None
        currency = None
        error = None
        stalled = False
        while True:
            params = {
                "RegionId": rid, "ZoneId": zid, "InstanceType": it,
                "NetworkType": opts.network_type,   # Required，场景输入清单漏了
                "OSType": ostype,
                "StartTime": iso_z(start), "EndTime": iso_z(end),
                "SpotDuration": opts.spot_duration, "Offset": next_offset,
            }
            try:
                body, meta = client.call("ecs", "DescribeSpotPriceHistory", params, region=rid)
            except api.ApiError as exc:
                error = exc
                break
            builder.note_source("DescribeSpotPriceHistory", ECS_VERSION, iso_z(utcnow()),
                                meta["request_id"])
            pages += 1
            last_request_id, last_trace = meta["request_id"], meta.get("client_trace_id")
            currency = currency or body.get("Currency")
            batch = body.get("SpotPrices", {}).get("SpotPriceType", []) or []
            for raw in batch:
                records.append({
                    "zone_id": raw.get("ZoneId") or zid,
                    "instance_type": raw.get("InstanceType") or it,
                    "timestamp_raw": raw.get("Timestamp"),
                    "spot_price_raw": raw.get("SpotPrice"),
                    "origin_price_raw": raw.get("OriginPrice"),
                    "io_optimized": raw.get("IoOptimized"),
                })
            new_offset = body.get("NextOffset")
            if new_offset is None or new_offset == next_offset or new_offset in seen_offsets:
                if new_offset in seen_offsets:
                    stalled = True
                break
            seen_offsets.add(new_offset)
            next_offset = new_offset
            if len(records) >= opts.max_records:
                builder.warn("zone %s has accumulated %d records, reaching the --max-records limit, so "
                             "paging stopped; pagination is incomplete and this zone's results are not "
                             "cached" % (zid, len(records)))
                stalled = True
                break
        if error is not None:
            builder.miss_from_error(subject, error)
            continue
        if stalled:
            builder.warn("pagination for zone %s did not end normally (NextOffset stalled or the limit "
                         "was reached); it is treated as partial success and the client_trace_id is "
                         "recorded" % zid)

        kept, conflict_groups = P.dedup_and_group(records)
        parsed_records = []
        for rec in kept:
            ts_utc = None
            ts_valid = False
            try:
                ts_utc = parse_time(rec["timestamp_raw"])
                ts_valid = True
            except (ValueError, TypeError):
                pass
            spot = P.dec(rec["spot_price_raw"])
            origin = P.dec(rec["origin_price_raw"])
            mult = None
            if spot is not None and P.positive(origin) and origin > P.ZERO:
                mult = spot / origin
            errs = []
            if not ts_valid:
                errs.append("timestamp_raw cannot be parsed as a valid time")
            if spot is None:
                errs.append("SpotPrice is empty or non-numeric")
            elif spot < P.ZERO:
                errs.append("SpotPrice is negative")
            if origin is None:
                errs.append("OriginPrice is empty or non-numeric; no discount is computed for this point "
                            "but SpotPrice is kept")
            elif origin <= P.ZERO:
                errs.append("OriginPrice <= 0; no discount is computed for this point but SpotPrice is kept")
            valid = ts_valid and spot is not None and spot >= P.ZERO and not rec.get("conflict")
            parsed_records.append({
                "timestamp_raw": rec["timestamp_raw"],
                "timestamp_utc": iso_z(ts_utc) if ts_valid else None,
                "timestamp_local": ts_utc.astimezone(display_tz).strftime("%Y-%m-%dT%H:%M:%S%z")
                if ts_valid else None,
                "timestamp_valid": ts_valid,
                "spot_price_raw": None if rec["spot_price_raw"] is None else str(rec["spot_price_raw"]),
                "origin_price_raw": None if rec["origin_price_raw"] is None else str(rec["origin_price_raw"]),
                "spot_price": P.ds(spot),
                "origin_price": P.ds(origin),
                "price_multiplier": P.ds(mult),
                "chinese_discount": P.ds(P.chinese_discount(mult)),
                "savings_rate": P.ds(P.savings_rate_from_multiplier(mult)),
                "record_valid": valid,
                "conflict": bool(rec.get("conflict")),
                "conflict_group_id": rec.get("conflict_group_id"),
                "validation_errors": errs,
                "_duplicate": rec.get("duplicate", False),
                "_ts": ts_utc,
            })

        valid_records = [r for r in parsed_records if r["record_valid"] and r["_ts"] is not None]
        valid_records.sort(key=lambda r: r["_ts"])
        invalid_records = [r for r in parsed_records if not (r["record_valid"] and r["_ts"] is not None)]
        ordered = valid_records + invalid_records   # 非法时间记录追加在合法记录之后

        prices = [P.dec(r["spot_price"]) for r in valid_records]
        prices = [p for p in prices if p is not None]
        mults = [P.dec(r["price_multiplier"]) for r in valid_records]
        mults = [m for m in mults if m is not None]
        stats = {
            "latest": None, "minimum": None, "maximum": None, "arithmetic_mean": None,
            "median": None, "p90": None, "standard_deviation": None, "change_count": None,
            "price_multiplier_minimum": None, "price_multiplier_maximum": None,
            "is_time_weighted": False,
        }
        if prices:
            mean = sum(prices) / D(len(prices))
            ordered_prices = sorted(prices)
            stats.update({
                "latest": P.ds(prices[-1]),   # valid_records 已按时间升序，末位即最大 Timestamp
                "minimum": P.ds(ordered_prices[0]),
                "maximum": P.ds(ordered_prices[-1]),
                "arithmetic_mean": P.ds(mean),
                "median": P.ds(P.median(ordered_prices)),
            })
            if opts.extended_stats:
                stats["p90"] = P.ds(P.p90_nearest_rank(ordered_prices))
                stats["standard_deviation"] = P.ds(P.population_stdev(prices, mean))
                stats["change_count"] = P.change_count(prices)
            if mults:
                stats["price_multiplier_minimum"] = P.ds(min(mults))
                stats["price_multiplier_maximum"] = P.ds(max(mults))

        unit_verified = False
        provider_unit = "unknown"
        if opts.verify_unit:
            latest_origin = P.dec(valid_records[-1]["origin_price"]) if valid_records else None
            unit_verified, provider_unit = verify_spot_unit(
                client, builder, rid, zid, it, opts, latest_origin)

        for rec in ordered:
            rec.pop("_ts", None)
            rec.pop("_duplicate", None)

        result = empty_result()
        result["result_kind"] = "spot_price_history"
        result["subject"] = subject
        result["billing"].update({"charge_type": "spot", "spot_duration": str(opts.spot_duration)})
        # 这条腿只打 DescribeSpotPriceHistory，从不查可售性：有历史记录不等于「现在可售」，
        # 没记录也不等于「不可售」。状态一律 unknown，原因写明本次没查。
        result["availability"] = "unknown"
        result["availability_reason"] = "not_queried"
        result["currency"] = currency
        # 该接口不返回组件明细（没有 DetailInfo），所以不写死组件清单；
        # 「历史价只覆盖计算资源」这条口径由下面的 notes 承载。
        result["price_components"] = []
        result["prices"].update({
            "spot_price": stats["latest"], "origin_price": None,
            "provider_price_unit": provider_unit, "unit_verified": unit_verified,
        })
        result["comparable"] = bool(ordered) and unit_verified
        result["spot_history"] = {
            "start_time_utc": iso_z(start),
            "end_time_utc": iso_z(end),
            "display_time_zone": opts.display_time_zone_label,
            "provider_price_unit": provider_unit,
            "unit_verified": unit_verified,
            "pagination_complete": not stalled,
            "page_count": pages,
            "record_count": len(ordered),
            "records": ordered if not opts.summarize_records else [],
            "statistics": stats,
            "raw_record_count": len(records),
            "duplicate_removed_count": len(records) - len(kept),
            "conflict_group_count": conflict_groups,
            "invalid_record_count": len(invalid_records),
        }
        result["source"] = {"api": "DescribeSpotPriceHistory", "version": ECS_VERSION,
                            "queried_at": iso_z(utcnow()),
                            # 一个可用区可能翻页多次，这里回填最后一页的 RequestId，
                            # 全部页的 RequestId/延迟在 observability.call_log 与 request_ids
                            "request_id": last_request_id,
                            "client_trace_id": last_trace or uuid.uuid4().hex,
                            "attempts": pages,
                            "latency_ms": None,
                            "params": {"RegionId": rid, "ZoneId": zid, "InstanceType": it,
                                       "NetworkType": opts.network_type, "OSType": ostype,
                                       "StartTime": iso_z(start), "EndTime": iso_z(end)}}
        result["notes"].append("the mean is the arithmetic mean of the records the API returned, not a "
                               "time-weighted average price; no fixed sampling interval is officially "
                               "defined, so it must not be called the \"actual average settlement price "
                               "of the range\"")
        result["notes"].append("no linear interpolation is done between adjacent records, the record "
                               "count is not interpreted as a fixed sampling frequency, and no future "
                               "price or interruption probability is predicted from the historical data "
                               "")
        result["notes"].append("historical SpotPrice/OriginPrice cover compute resources only and carry "
                               "3 decimal places, while the realtime Spot quotation from DescribePrice "
                               "also includes the required system disk; the two cannot be subtracted "
                               "from each other or substituted for each other")
        result["notes"].append("each record carries timestamp_raw, timestamp_utc and timestamp_local; "
                               "timestamp_local is rendered in %s (UTC%+d) while the API's own "
                               "StartTime/EndTime are UTC"
                               % (opts.display_time_zone_label, opts.display_utc_offset))
        if not unit_verified:
            result["notes"].append("the price unit is not verified (unit_verified=false): values are "
                                   "shown in the provider's raw unit and are not labelled /hour; the two "
                                   "can still be compared as a ratio, which carries no unit. "
                                   "Add --verify-unit to cross-check the unit against a realtime "
                                   "pay-as-you-go baseline")
        if not ordered:
            result["notes"].append("no historical data: an empty array and the full query dimensions are "
                                   "returned, and no 0-valued statistics are generated")
            builder.miss(
                subject, "no_history_data",
                "DescribeSpotPriceHistory succeeded but returned 0 records for \"network type=%s, "
                "OSType=%s, SpotDuration=%s, %s ~ %s\" (%d pages). An empty result does not mean this "
                "zone has no Spot supply: querying classic for a vpc-only instance family, or a "
                "Windows/protection-period combination with no corresponding commodity, both return "
                "empty. Do not conclude \"no Spot\" before re-checking with other dimensions"
                % (opts.network_type, ostype, opts.spot_duration, iso_z(start), iso_z(end), pages),
                last_request_id, last_trace)
        if conflict_groups:
            result["notes"].append("%d conflict groups were found with the same zone/instance "
                                   "type/timestamp but different prices: all are kept, marked "
                                   "conflict=true and record_valid=false, and excluded from the "
                                   "statistics"
                                   % conflict_groups)
        builder.add(result)


def verify_spot_unit(client, builder, rid, zid, it, opts, latest_origin):
    """用实时按量小时基线交叉验证历史 OriginPrice 的单位（单位未验证只能受限发布）。

    实测：DescribeSpotPriceHistory 的 OriginPrice/SpotPrice 只覆盖计算资源（instanceType），
    不含系统盘，而 DescribePrice 的 TradePrice 含必填的系统盘。所以这里必须用计算组件
    的按量小时价做基准，否则比值会被系统盘拉偏，验证形同虚设。
    """
    if latest_origin is None or latest_origin <= P.ZERO:
        builder.warn("no usable OriginPrice in the historical records, so the unit cannot be "
                     "cross-checked; unit_verified=false")
        return False, "unknown"
    params = dp_base_params(rid, it, opts.platform, zid)
    apply_disk_and_bandwidth(params, opts, client, builder)
    params.update({"ResourceType": "instance", "PriceUnit": "Hour", "Period": 1,
                   "SpotStrategy": "NoSpot"})
    try:
        parsed = query_price(client, builder, params, "unit-verify")
    except api.ApiError as exc:
        builder.warn("the pay-as-you-go baseline query for the unit cross-check failed (%s); "
                     "unit_verified stays false" % exc.code)
        return False, "unknown"
    baseline = sum((c["trade_price"] for c in parsed["components"]
                    if c["resource"] in ("instanceType", "image")
                    and c.get("trade_price") is not None), D(0))
    if baseline <= P.ZERO:
        builder.warn("the pay-as-you-go baseline has no compute-component price, so the unit cannot be "
                     "cross-checked; unit_verified=false")
        return False, "unknown"
    ratio = latest_origin / baseline
    builder.warn("Spot history unit cross-check: latest OriginPrice %s ÷ realtime compute-component "
                 "pay-as-you-go hourly price %s = %s (criterion [0.8,1.25]). Historical prices cover "
                 "compute resources only and carry 3 decimal places, so they cannot be subtracted "
                 "directly from the DescribePrice realtime Spot quotation, which includes the system disk"
                 % (P.ds(latest_origin), P.ds(baseline), P.ds(ratio)))
    if D("0.8") <= ratio <= D("1.25"):
        return True, "currency_per_hour"
    builder.warn("the ratio of the latest historical OriginPrice(%s) to the realtime pay-as-you-go "
                 "hourly price(%s) is %s, which is outside [0.8,1.25], so the unit cannot be confirmed "
                 "as CNY per hour; unit_verified=false" % (latest_origin, baseline, ratio))
    return False, "unknown"


# ------------------------------------------------------------------ 并发

def parallel(fn, items, max_parallel):
    items = list(items)
    if not items:
        return []
    if max_parallel <= 1 or len(items) == 1:
        return [fn(x) for x in items]
    with ThreadPoolExecutor(max_workers=min(max_parallel, len(items))) as pool:
        return list(pool.map(fn, items))


# ------------------------------------------------------------------ 离线自检



# ------------------------------------------------------------------ CLI

def build_parser():
    parser = argparse.ArgumentParser(
        prog="ecs_price_cli.py",
        description="ECS price query and cost comparison (the eight supported scenarios)")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(sp):
        sp.add_argument("--region", action="append", default=[], help="region ID or Chinese region name; repeatable for price/spot/subscription-sp, one region only for the other subcommands")
        sp.add_argument("--zone", action="append", default=[], help="zone; repeatable")
        sp.add_argument("--platform", default="Linux", help="Linux | Windows, default Linux")
        sp.add_argument("--quantity", type=int, default=1, help="instance quantity, default 1; the single-instance price is multiplied by it")
        sp.add_argument("--system-disk-category", default=None, help="system disk category, e.g. cloud_essd or cloud_efficiency; omitted leaves the API default")
        sp.add_argument("--system-disk-size", type=int, default=None, help="system disk size in GiB; omitted leaves the API default")
        sp.add_argument("--system-disk-pl", default=None, help="ESSD performance level PL0/PL1/PL2/PL3")
        sp.add_argument("--internet-charge-type", default=None, help="PayByTraffic | PayByBandwidth")
        sp.add_argument("--bandwidth-mbps", type=int, default=None, help="public bandwidth cap in Mbps, sent as InternetMaxBandwidthOut; use with --internet-charge-type PayByBandwidth")
        sp.add_argument("--image-id", default=None,
                        help="image ID. The Platform parameter of DescribePrice has no effect; only "
                             "passing ImageId makes it really price the target operating system "
                             "(especially needed for Windows)")
        sp.add_argument("--skip-availability", action="store_true",
                        help="skip the DescribeAvailableResource sellable-status check. In the price "
                             "subcommand this also skips the pay-as-you-go baseline query, so a "
                             "subscription row then carries no saving rate against pay-as-you-go")
        sp.add_argument("--max-parallel", type=int, default=5, help="maximum concurrent API calls, default 5")
        sp.add_argument("--hours-convention", choices=["doc", "360day"], default="doc",
                        help="doc=month 720/year 8760 (the documented convention); 360day=month 720/year 8640 (the internally consistent version of your \"each month is 30 days\" convention)")
        sp.add_argument("--monthly-hours", type=int, default=None, help="override the hours per month used to turn a term total into an hourly price; default follows --hours-convention")
        sp.add_argument("--annual-hours", type=int, default=None, help="override the hours per year used to turn a term total into an hourly price; default follows --hours-convention")
        sp.add_argument("--tax-mode", default="unknown",
                        help="tax basis. The pricing APIs do not expose one, so it defaults to unknown "
                             "and is echoed in the output")
        sp.add_argument("--max-retries", type=int, default=3, help="retries per API call on a transport or throttling error, default 3")
        sp.add_argument("--out", default=None, help="write the result to a file instead of stdout")
        sp.add_argument("--user-confirmed", default="",
                        help="comma-separated parameter names the user confirmed in clarification")

    def sp_common(sp, cycle=True):
        # 率也按 SP 类型配（2026-11-10 实测 ecs.g8i / cn-hangzhou / 1:Year / total
        # 实例规格组件：计算型 0.430、通用型 0.703），两种是不同商品，只查一种等于替
        # 客户挑了商品，所以默认两种全查；重复 --sp-type 才缩小范围。
        sp.add_argument("--sp-type", action="append", dest="sp_types", default=None,
                        choices=["ecs", "universal", "all"],
                        help="savings-plan type; repeatable to query a subset. The default "
                             "queries both because the rate is configured per type as well (measured "
                             "2026-11-10 for ecs.g8i 1:Year All Upfront in cn-hangzhou on the compute "
                             "component: ecs 0.430, universal 0.703), and the cheaper side is not fixed")
        if cycle:
            # 合同小时数按这个年限算，所以取值必须是真的合同长度，不能是一个会被
            # 悄悄当成 1 年的字面量。subscription-sp 的周期由 --durations 决定，
            # 那里不提供这个参数（传了会被 argparse 拒，而不是被忽略）。
            sp.add_argument("--sp-cycle", default="1:Year", choices=["1:Year", "3:Year", "5:Year"],
                            help="savings-plan contract length; the contract total is this many years "
                                 "of hours at the rate quoted for this cycle")
        # 折扣率是按预付方式配的（2026-11-04 实测 ecs.g8i / 1:Year 实例规格组件
        # zero 0.470、half 0.439、total 0.430），只查一种等于替客户挑了付款方式，
        # 所以默认三种全查；重复 --sp-pay-mode 才缩小范围。
        sp.add_argument("--sp-pay-mode", action="append", dest="sp_pay_modes", default=None,
                        choices=["zero", "half", "total", "all"],
                        help="SP payment mode; repeatable to query a subset. The default queries "
                             "all three because the discount rate differs by mode (measured "
                             "2026-11-04 for ecs.g8i 1:Year on the compute component: zero 0.470, "
                             "half 0.439, total 0.430)")
        # 站点默认值由 api.BSS_SITES 按账号站点给（CN ecs / 国际站 ecs_intl）。
        # 这里给 "ecs" 当默认就会把国际站钉死在 0 行，所以必须是 None。
        sp.add_argument("--commodity-code", default=None,
                        help="override the commodity code used for QuerySavingsPlansDiscount; "
                             "the default follows your account site")

    p = sub.add_parser("price", help="Scenarios 1/2: pay-as-you-go, monthly and annual subscription prices")
    common(p)
    p.add_argument("--instance-type", action="append", default=[], required=True, help="instance type such as ecs.g8i.large; required, repeatable for a cross-type comparison")
    p.add_argument("--charge-types", default="pay_as_you_go,monthly,yearly",
                   help="comma-separated: pay_as_you_go,monthly,yearly; omitted means all three. "
                        "Narrow it to exactly the methods the customer named: a narrowed quote carries no "
                        "pay-as-you-go rows and no pay-as-you-go in its conclusion (the normalization "
                        "baseline belongs to the comparison subcommands only)")
    p.add_argument("--compare-intent", action="store_true",
                   help="pass when the customer asks to compare options or which is cheaper; without it a "
                        "two-leg quote gives each leg its own price and unit and three or more legs open "
                        "with the baseline; neither ranks")
    p.add_argument("--monthly-period", type=int, default=1, help="monthly subscription period; PriceUnit=Month supports 1-9")
    p.add_argument("--yearly-period", type=int, default=1, help="annual subscription period; PriceUnit=Year supports 1-5")
    p.set_defaults(func=cmd_price)

    p = sub.add_parser("types", help="read-only: clarification candidates - a family's instance types with sellable status, or the region's sellable families when no family is given (no pricing)")
    common(p)
    p.add_argument("--instance-family", action="append", default=[], help="instance family such as ecs.g8i; repeatable. Omit it to list the region's sellable families instead")
    p.set_defaults(func=cmd_types)

    p = sub.add_parser("ri", help="Scenario 3: the three RI payment options")
    common(p)
    sp_common(p)
    # SP 那一列要额外打一次 QuerySavingsPlansDiscount：用户没问 RI 对比 SP 时不该白打这一枪，
    # 所以默认关，只有显式 --compare-sp 才查。--term 决定默认查哪个 SP 周期，
    # 因此这里不能沿用 sp_common 的 1:Year 默认值。
    p.add_argument("--compare-sp", action="store_true",
                   help="also query the SP discount and put a whole-order SP column beside the RI quote")
    p.set_defaults(sp_cycle=None)
    p.add_argument("--instance-type", action="append", default=[], required=True, help="instance type such as ecs.g8i.large; required, repeatable")
    p.add_argument("--scope", default=None, choices=["Region", "Zone", "Both"],
                   help="which kind of reserved instance to quote. Region = the kind that reserves no "
                        "capacity: deducts pay-as-you-go instances in any zone of the region, "
                        "interchangeable inside the instance family, never carries a ZoneId. Zone = the "
                        "capacity-reserving kind: reserves capacity in one zone, deducts only that zone and "
                        "is bound to the instance type, so it requires exactly one --zone. Both, the default "
                        "when --scope is omitted, quotes every kind that is quotable and reports the other "
                        "kind as a missing item instead of silently choosing one")
    p.add_argument("--term", default="P1Y", choices=["P1M", "P1Y", "P3Y", "P5Y"], help="RI contract term, default P1Y; a one-month term gets no purchase verdict")
    p.add_argument("--payment-options", default=None, help="comma-separated: zero,half,total; defaults to all")
    p.add_argument("--ri-instance-amount", type=int, default=1,
                   help="RI reference quantity; used only for the RI total and not multiplied by --quantity")
    p.add_argument("--compare-intent", action="store_true",
                   help="pass when the customer asks to compare options or which is cheaper; without it a "
                        "multi-leg answer states the lowest and highest as facts, never a ranking")
    p.set_defaults(func=cmd_ri)

    p = sub.add_parser("sp-discount", help="Scenario 4: instance-family SP discounts (by module)")
    common(p)
    sp_common(p)
    p.add_argument("--instance-family", action="append", default=[], required=True, help="instance family such as ecs.g8i; required, repeatable")
    p.set_defaults(func=cmd_sp_discount)

    p = sub.add_parser("discount-compare", help="Scenario 5: SP/monthly/annual compared against pay-as-you-go")
    common(p)
    sp_common(p)
    p.add_argument("--instance-family", action="append", default=[], required=True, help="instance family such as ecs.g8i; required, repeatable")
    p.add_argument("--sample-instance-types", default=None, help="comma-separated sample instance types; when given, only these are output")
    p.add_argument("--monthly-period", type=int, default=1, help="monthly subscription period, default 1; PriceUnit=Month supports 1-9")
    p.add_argument("--yearly-period", type=int, default=1, help="annual subscription period, default 1; PriceUnit=Year supports 1-5")
    p.add_argument("--charge-types", default="pay_as_you_go,monthly,yearly",
                   help="comma-separated subset of pay_as_you_go,monthly,yearly to query and report. "
                        "pay_as_you_go is always the normalization baseline and is queried even when "
                        "omitted; monthly/yearly are queried only when listed. The default queries all "
                        "three — narrow it to exactly the billing methods the customer asked about")
    p.add_argument("--compare-intent", action="store_true",
                   help="pass when the customer asks to compare options or which is cheaper; without it a "
                        "multi-leg answer states the lowest and highest as facts, never a ranking")
    p.set_defaults(func=cmd_discount_compare)

    p = sub.add_parser("subscription-sp", help="Scenario 8: subscription vs SP for a specific instance type")
    common(p)
    sp_common(p, cycle=False)
    p.add_argument("--instance-type", action="append", default=[], required=True, help="instance type such as ecs.g8i.large; required, repeatable")
    p.add_argument("--durations", default="P1M,P1Y,P3Y", help="comma-separated: P1M,P1Y,P3Y")
    p.add_argument("--compare-intent", action="store_true",
                   help="pass when the customer asks to compare options or which is cheaper; without it a "
                        "multi-leg answer states the lowest and highest as facts, never a ranking")
    p.set_defaults(func=cmd_subscription_sp)

    p = sub.add_parser("spot", help="Scenario 6: Spot realtime prices")
    common(p)
    p.add_argument("--instance-type", action="append", default=[], required=True, help="instance type such as ecs.g8i.large; required, repeatable")
    p.add_argument("--spot-strategy", default="SpotAsPriceGo",
                   choices=["SpotAsPriceGo", "SpotWithPriceLimit"], help="SpotAsPriceGo (default) follows the market price; SpotWithPriceLimit bids up to your ceiling")
    p.add_argument("--spot-duration", type=int, default=1, choices=[0, 1], help="protection period in hours, 0 or 1, default 1; 0 means no protection")
    p.add_argument("--spot-price-limit", default=None,
                   help="required only for SpotWithPriceLimit; DescribePrice has no such parameter, so it is echoed for display only")
    p.add_argument("--compare-intent", action="store_true",
                   help="pass when the customer asks to compare options or which is cheaper; without it a "
                        "multi-leg answer states the lowest and highest as facts, never a ranking")
    p.set_defaults(func=cmd_spot)

    p = sub.add_parser("spot-history", help="Scenario 7: Spot historical prices")
    common(p)
    p.add_argument("--instance-type", action="append", default=[], required=True, help="instance type such as ecs.g8i.large; required, repeatable")
    p.add_argument("--spot-start-time", default=None, help="history window start, ISO 8601; omitted means the default lookback window")
    p.add_argument("--spot-end-time", default=None, help="history window end, ISO 8601; omitted means now")
    p.add_argument("--network-type", default="vpc", choices=["vpc", "classic"],
                   help="a Required parameter of DescribeSpotPriceHistory that the scenario input list omits")
    p.add_argument("--spot-duration", type=int, default=1, choices=[0, 1], help="protection period in hours, 0 or 1, default 1; sent as SpotDuration with the history query")
    p.add_argument("--display-utc-offset", type=int, default=8, help="display time zone offset, default +8=Asia/Shanghai")
    p.add_argument("--display-time-zone-label", default="Asia/Shanghai", help="time zone label shown beside history timestamps, default Asia/Shanghai")
    p.add_argument("--extended-stats", action="store_true",
                   help="additionally compute P90/standard deviation/price change count (enable only when the user explicitly asks)")
    p.add_argument("--verify-unit", action="store_true",
                   help="cross-check the historical price unit against a realtime pay-as-you-go baseline and set unit_verified=true")
    p.add_argument("--max-records", type=int, default=2000, help="maximum history records to fetch, default 2000")
    p.add_argument("--summarize-records", action="store_true", help="return statistics only, not the detail array")
    p.set_defaults(func=cmd_spot_history)

    p = sub.add_parser("merge", help="offline: combine saved query payloads into one templated comparison answer")
    p.add_argument("--files", required=True, help="comma-separated payload json files")
    p.add_argument("--out", default=None, help="write the merged payload to a file instead of stdout")
    p.add_argument("--user-confirmed", default="", help="comma-separated parameter names the user confirmed in clarification")
    p = sub.add_parser("selftest", help="offline formula unit tests (no API calls)")
    p.set_defaults(func=lambda opts, client, builder, meta: None)
    p.add_argument("--out", default=None, help="write the selftest report to a file instead of stdout")
    return parser


def resolve_hours(opts):
    if opts.monthly_hours or opts.annual_hours:
        monthly = opts.monthly_hours or 720
        annual = opts.annual_hours or 8760
        return P.HoursConvention(monthly, annual), "custom_%s_%s" % (monthly, annual)
    if opts.hours_convention == "360day":
        return P.HOURS_360DAY, "user_360day_720_8640"
    return P.DEFAULT_HOURS, "doc_720_8760"


def prepare_request(opts):
    """回显本次子命令真正用到的参数。

    回显了没用的参数，读 JSON 的人会以为本次查过它（types/sp-discount 不询价，
    quantity 与小时口径对它们毫无作用）；漏回显用了的参数，客户确认过的取值就在
    产物里找不到（--skip-availability/--verify-unit 等此前完全不回显）。
    """
    command = getattr(opts, "command", None)
    disk_fields = ("system_disk_category", "system_disk_size", "system_disk_pl",
                   "internet_charge_type", "bandwidth_mbps", "image_id")
    sp_fields = ("sp_types", "sp_pay_modes", "sp_cycle", "commodity_code")
    echo = {
        "price": ("quantity", "charge_types", "monthly_period", "yearly_period",
                  "compare_intent", "skip_availability", "hours_convention") + disk_fields,
        # types 只做只读枚举：不询价、不算小时价、也不看盘档与数量。
        "types": (),
        "ri": ("term", "scope", "scopes", "payment_options", "ri_instance_amount",
               "compare_sp", "compare_intent", "skip_availability",
               "hours_convention") + sp_fields + disk_fields,
        # 率表只查折扣率：盘档要回显（率表按客户点名的盘档取率），数量与小时口径不用。
        "sp-discount": ("sp_types", "sp_pay_modes", "sp_cycle", "commodity_code",
                        "system_disk_category", "system_disk_size", "system_disk_pl"),
        "discount-compare": ("quantity", "charge_types", "monthly_period", "yearly_period",
                             "sample_instance_types", "compare_intent", "skip_availability",
                             "hours_convention") + sp_fields + disk_fields,
        "subscription-sp": ("quantity", "durations", "compare_intent", "skip_availability",
                            "hours_convention", "sp_types", "sp_pay_modes",
                            "commodity_code") + disk_fields,
        "spot": ("quantity", "spot_strategy", "spot_duration", "spot_price_limit",
                 "compare_intent", "skip_availability") + disk_fields,
        "spot-history": ("spot_start_time", "spot_end_time", "spot_duration", "network_type",
                         "display_utc_offset", "display_time_zone_label", "extended_stats",
                         "verify_unit", "max_records", "summarize_records"),
    }.get(command, ())
    # 只有 --verify-unit 那条交叉验证腿会真把盘档/带宽/镜像发出去，别的腿不发就不回显。
    if command == "spot-history" and getattr(opts, "verify_unit", False):
        echo = echo + disk_fields
    # 可用区：types 与 sp-discount 的 subject 恒为 zone_id=None，收了 --zone 也不发。
    zone_commands = ("price", "ri", "discount-compare", "subscription-sp", "spot", "spot-history")
    req = {}
    for key, name in (("region", "region_ids"), ("zones", "zone_ids"),
                      ("instance_type", "instance_types"), ("instance_family", "instance_families")):
        if name == "zone_ids" and command not in zone_commands:
            continue
        value = getattr(opts, key, None)
        if value:
            req[name] = list(value)
    for key in ("platform",) + tuple(echo):
        if getattr(opts, key, None) is not None:
            req[key] = getattr(opts, key)
    return req


class OutPathError(ValueError):
    """--out 指向符号链接或非常规文件：写下去会毁掉调用者没点名的东西。"""


def _unsafe_param(opts):
    """用户取值以 - 开头或为负：argv 里是独立 token，可能被解析成新 flag。"""
    for k, v in vars(opts).items():
        vals = v if isinstance(v, (list, tuple)) else [v]
        for x in vals:
            if isinstance(x, str) and x.startswith("-"):
                return k, x
            if isinstance(x, (int, float, D)) and not isinstance(x, bool) and x < 0:
                return k, x
    return None


def _open_out(path):
    # 结果写不出去时，已经发生的云上调用（含被注入的错误）就丢了，调用方只能重跑。
    # 路径由调用者自选（skill 跑在调用者自己的机器上），不限根目录；只防意外毁伤：
    # 符号链接会截断链接目标、非常规文件（目录/设备/fifo）不是可写载体。祖先目录是
    # 链接不管（macOS 的 /tmp 本身就是链接）。覆盖已有常规文件是调用者的意图，保留。
    if os.path.islink(path):
        raise OutPathError("--out path %r is a symbolic link; writing through it would truncate "
                           "its target, which the caller did not name. Give a regular file path."
                           % path)
    if os.path.exists(path) and not os.path.isfile(path):
        raise OutPathError("--out path %r is not a regular file." % path)
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    return os.fdopen(fd, "w")


_NUM6 = re.compile(r"^-?\d+\.\d{6}$")
_MISSING = object()


def _trunc6(value, nd):
    sign = "-" if value.startswith("-") else ""
    body = value[1:] if sign else value
    return sign + body[: body.index(".") + 1 + nd]


def _display_leaf(key, value):
    # 显示串与原始串同路径同刻度，只有 savings_rate 例外：对客呈现是百分数数字（不带 % 号）。
    if key and "multiplier" in key:
        return None
    if key and "savings_rate" in key:
        return str((D(value) * 100).quantize(D("0.01"), rounding=ROUND_DOWN))
    return _trunc6(value, 2 if (key and "chinese_discount" in key) else 4)


def display_mirror(node, key=None):
    """把 6 位小数字符串镜像成截断好的显示串：金额/小时价 4 位、折数 2 位。

    模型只抄显示串、不做精度换算，F-B 那类「拿显示值反算再进位」的错误就没有下手处。
    乘数不给显示串（它不是对客形态）；列表保留下标，缺位填 null。
    """
    if isinstance(node, str) and _NUM6.match(node):
        leaf = _display_leaf(key, node)
        return _MISSING if leaf is None else leaf
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            child = display_mirror(v, k)
            if child is not _MISSING:
                out[k] = child
        return out if out else _MISSING
    if isinstance(node, list):
        out = []
        for v in node:
            child = display_mirror(v, key)
            out.append(None if child is _MISSING else child)
        return out if any(x is not None for x in out) else _MISSING
    return _MISSING


def write_json(payload, opts):
    """所有出口都走这里：带 --out 就写文件，否则写 stdout。

    大 JSON 直接打到 stdout 会撑爆调用方上下文，所以失败信封也必须遵守 --out；
    否则「成功写文件、失败刷屏」会让调用方漏掉错误。
    """
    mirror = display_mirror(payload)
    if isinstance(mirror, dict) and mirror:
        payload = dict(payload)
        payload["display"] = mirror
    confirmed = tuple(x.strip() for x in (getattr(opts, "user_confirmed", "") or "").split(",") if x.strip())
    payload = dict(payload)
    # 确认维度写进 payload.request.user_confirmed：merge 重渲染时命令行不再带
    # --user-confirmed，署名句只能靠载荷里的这份清单活下来（渲染器取并集）。
    if confirmed:
        req = dict(payload.get("request") or {})
        uc = req.get("user_confirmed") or []
        if isinstance(uc, str):
            uc = [x.strip() for x in uc.split(",") if x.strip()]
        uc = list(uc)
        for c in confirmed:
            if c not in uc:
                uc.append(c)
        req["user_confirmed"] = uc
        payload["request"] = req
    rep = {k: v for k, v in (("zh", RR.render(payload, "zh", confirmed)),
                            ("en", RR.render(payload, "en", confirmed))) if v}
    if rep:
        payload["report"] = rep
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if getattr(opts, "out", None):
        try:
            handle = _open_out(opts.out)
        except OutPathError as exc:
            # --out 本身不可写时 stdout 是唯一出口；失败信封不能丢。
            sys.stderr.write(str(exc) + "\n")
            print(text)
            return
        with handle:
            handle.write(text + "\n")
        sys.stderr.write("written %s (status=%s results=%d missing=%d)\n"
                         % (opts.out, payload.get("status"),
                            len(payload.get("results") or []),
                            len(payload.get("missing_items") or [])))
    else:
        print(text)
    # 成品块不依赖 --out：模型漏带参数时手里也必须有一份可逐字抄的答案，
    # 否则对客版式退化成自由发挥（0.0.53，PD 截图的根因）。
    for lang in ("zh", "en"):
        if rep.get(lang):
            sys.stderr.write("===REPORT %s===\n%s\n===END REPORT %s===\n"
                             % (lang, rep[lang], lang))


def complete_merged_payload(merged, payloads):
    """merge 产物也要满足统一响应契约：补齐必填字段并走同一份 Schema 自校验。

    渲染器的 merge_payload 只管对客字面量，不产 schema_version/data_sources/request_ids；
    缺了它们，下游按契约校验会直接失败，RequestId 与数据来源也在合并后蒸发。
    """
    merged = dict(merged)
    merged.setdefault("schema_version", SCHEMA_VERSION)
    # 数据来源按 API 聚合，计数相加；RequestId 取各载荷的并集，一条都不丢。
    sources, seen = [], {}
    request_ids = set()
    for p in payloads or []:
        for rid in p.get("request_ids") or []:
            if rid:
                request_ids.add(rid)
        for ds in p.get("data_sources") or []:
            if not isinstance(ds, dict):
                continue
            if ds.get("request_id"):
                request_ids.add(ds["request_id"])
            key = (ds.get("api"), ds.get("version"))
            entry = seen.get(key)
            if entry is None:
                entry = dict(ds)
                seen[key] = entry
                sources.append(entry)
            elif ds.get("count") is not None:
                entry["count"] = (entry.get("count") or 0) + ds["count"]
    merged["data_sources"] = sources
    merged["request_ids"] = sorted(request_ids)
    # assumptions 取第一份载荷的口径，缺的必填项按契约默认值补齐；口径不一致要明说。
    assumptions = dict(merged.get("assumptions") or {})
    defaults = {
        "preferred_currency": None, "tax_mode": "unknown",
        "monthly_hours": P.ds(P.HOURS_360DAY.monthly_hours, 0),
        "annual_hours": P.ds(P.HOURS_360DAY.annual_hours, 0),
        "baseline": "pay_as_you_go_hourly_trade_price", "unit_quote_amount": 1,
        "spot_default_history_window": "PT24H", "spot_history_max_window": "P30D",
        "hours_convention": "user_360day_720_8640", "formula_version": P.FORMULA_VERSION,
    }
    for key, value in defaults.items():
        assumptions.setdefault(key, value)
    conventions = {(p.get("assumptions") or {}).get("hours_convention") for p in payloads or []}
    conventions.discard(None)
    if len(conventions) > 1:
        merged.setdefault("warnings", []).append(
            "the merged payloads were produced under different hours conventions (%s); the merged "
            "assumptions keep the first one, so hourly figures across those payloads are not on the "
            "same basis" % ", ".join(sorted(conventions)))
    merged["assumptions"] = assumptions
    merged.setdefault("warnings", [])
    merged.setdefault("missing_items", [])
    schema_errors, unsupported = js.validate(merged, js.load(RESPONSE_SCHEMA_PATH))
    if unsupported:
        merged["warnings"].append(
            "keywords not implemented by the response Schema validator: %s" % "; ".join(unsupported))
    if schema_errors:
        merged["warnings"].extend(
            ["the merged response did not pass the unified-contract Schema validation: %s" % e
             for e in schema_errors[:20]])
    return merged


def main(argv=None):
    parser = build_parser()
    opts = parser.parse_args(argv)

    bad = _unsafe_param(opts)
    if bad:
        write_json({"status": "failed",
                    "message": "parameter %s value %r is a leading-dash or negative value; values "
                               "travel as separate argv tokens and a leading dash could be parsed "
                               "as a flag. Give a plain value." % bad}, opts)
        return 2

    if opts.command == "merge":
        payloads = []
        for f in (opts.files or "").split(","):
            f = f.strip()
            if not f:
                continue
            try:
                with open(f, encoding="utf-8") as fh:
                    doc = json.load(fh)
            except (OSError, ValueError) as exc:
                write_json({"status": "failed",
                            "message": "merge input %r is not readable JSON: %s" % (f, exc)}, opts)
                return 2
            # merge 的契约是合并本 skill 自己的载荷，不是读任意 JSON：
            # 非产物文件（例如凭证配置）在这里被拒，内容不进合并链路也不进报错。
            if not isinstance(doc, dict) or not all(
                    k in doc for k in ("schema_version", "query_type", "results")):
                write_json({"status": "failed",
                            "message": "merge input %r is not a payload produced by this Skill "
                                       "(needs schema_version/query_type/results); merge only "
                                       "combines this Skill's own payloads" % f}, opts)
                return 2
            payloads.append(doc)
        write_json(complete_merged_payload(RR.merge_payload(payloads), payloads), opts)
        return 0
    if opts.command == "selftest":
        # 以脚本方式运行时本模块名是 __main__，先登记原名，
        # 免得 selftest 再 import 出一份平行实例、缓存与桩状态各自一套。
        sys.modules.setdefault("ecs_price_cli", sys.modules[__name__])
        from selftest import cmd_selftest
        failures = cmd_selftest(opts)
        payload = {"status": "success" if not failures else "failed",
                   "checks_failed": len(failures), "failures": failures}
        text = json.dumps(payload, ensure_ascii=False, indent=2)
        if getattr(opts, "out", None):
            try:
                with _open_out(opts.out) as handle:
                    handle.write(text + "\n")
            except OutPathError as exc:
                sys.stderr.write(str(exc) + "\n")
                print(text)
        else:
            print(text)
        return 0 if not failures else 1

    query_type = {
        "price": "price_by_regions" if len(getattr(opts, "region", None) or []) > 1
                 else "price_by_region",
        "ri": "ri_price", "sp-discount": "sp_discount",
        "discount-compare": "discount_comparison",
        "subscription-sp": "subscription_sp_price_comparison",
        "spot": "spot_realtime_price", "spot-history": "spot_price_history",
        "types": "instance_type_candidates",
    }[opts.command]

    # 脚手架原则 9：UA 里的 skill-version 只能来自 references/manifest.json；
    # 读不到就停下来，不允许猜一个版本号把调用发出去。
    try:
        session_id = api.resolve_session_id()
        skill_version = api.load_skill_version()
    except api.ObservabilityConfigError as exc:
        write_json({"status": "failed", "message": str(exc)}, opts)
        return 2

    if not api.credentials_available():
        write_json({
            "schema_version": SCHEMA_VERSION, "status": "failed",
            "query_type": query_type, "request": {}, "assumptions": {},
            "results": [], "warnings": [],
            "data_sources": [], "request_ids": [],
            "missing_items": [{
                "subject": {}, "reason": "permission_denied",
                "message": "no credentials were detected: neither the ALIBABA_CLOUD_ACCESS_KEY_ID / "
                           "_SECRET environment variables nor a configured aliyun CLI profile "
                           "(~/.aliyun/config.json). Run aliyun configure to set up a profile, or "
                           "export those two environment variables in your runtime. Credentials are "
                           "never written into skill files or logs.",
                "request_id": None, "client_trace_id": uuid.uuid4().hex}],
        }, opts)
        return 2

    try:
        opts.platform = normalize_platform(opts.platform)
    except ValueError as exc:
        write_json({"status": "failed", "message": str(exc)}, opts)
        return 2

    hours, convention = resolve_hours(opts)
    opts.zones = list(getattr(opts, "zone", None) or [])
    opts.zone = opts.zones[0] if len(opts.zones) == 1 else None
    sp_modes_arg = list(getattr(opts, "sp_pay_modes", None) or [])
    opts.sp_pay_modes = resolve_sp_pay_modes(sp_modes_arg)
    opts.sp_pay_modes_explicit = bool(sp_modes_arg)
    if hasattr(opts, "sp_types"):
        sp_types_arg = list(opts.sp_types or [])
        opts.sp_types = resolve_sp_types(sp_types_arg)
        opts.sp_types_explicit = bool(sp_types_arg)
    if hasattr(opts, "scope"):
        opts.scopes = resolve_scopes(opts.scope)
    request = prepare_request(opts)
    # 不查 SP 的子命令不该在 request 里回显 SP 维度默认全集：那会让读 JSON 的人
    # 以为本次查过三种预付方式。运行期取值不变，只修回显。
    if opts.command not in ("sp-discount", "discount-compare", "subscription-sp", "ri"):
        for k in ("sp_types", "sp_pay_modes", "sp_cycle"):
            request.pop(k, None)
    for extra in ("charge_types", "durations", "payment_options", "sample_instance_types"):
        value = getattr(opts, extra, None)
        if isinstance(value, str):
            setattr(opts, extra, split_csv(value))
            request[extra] = getattr(opts, extra)
    builder = Builder(query_type, request, hours, convention, opts.tax_mode)
    if len(opts.zones) > 1 and opts.command not in ("spot", "spot-history"):
        builder.warn("Scenario %s supports a single zone only; got %s. The pricing query used the "
                     "region basis and no zone filter"
                     % (opts.command, ",".join(opts.zones)))
        opts.zone = None

    client = api.AliyunClient(region=(opts.region[0] if opts.region and
                                     re.match(r"^[a-z]{2}-", opts.region[0]) else "cn-hangzhou"),
                             max_retries=opts.max_retries, call_log=builder.call_log,
                             session_id=session_id, skill_version=skill_version)
    meta_resolver = Metadata(client, builder)

    try:
        # 八个场景全部需要地域，且没有任何隐式默认值：不给地域就一条价都查不出来。
        # 这里统一拦，一是让 status=failed 的响应带上原因（missing_items 为空等于让
        # 用户自己猜），二是避免各场景里 opts.region[0] 直接 IndexError 把栈吐出去。
        if not opts.region:
            builder.miss({}, "invalid_parameter",
                         "no region was given, and this Skill never assumes one: ask the user which "
                         "region to price. A price from another region is not a substitute")
        else:
            opts.func(opts, client, builder, meta_resolver)
    except api.ApiError as exc:
        builder.miss({}, REASON_MAP.get(exc.code, "api_error"),
                     "%s: %s" % (exc.code, exc.message), exc.request_id, exc.client_trace_id)
    except ValueError as exc:
        builder.miss({}, "invalid_parameter", str(exc))

    response = builder.build()

    response["observability"] = {
        "query_type": query_type,
        "api_calls": len(builder.call_log),
        "api_errors": sum(1 for c in builder.call_log if c.get("error_code")),
        "retries": sum(1 for c in builder.call_log if c.get("attempt", 1) > 1),
        "total_latency_ms": sum(c.get("latency_ms", 0) for c in builder.call_log),
        "results": len(response["results"]),
        "missing": len(response["missing_items"]),
        "formula_version": P.FORMULA_VERSION,
        "hours_convention": convention,
        "skill_name": api.SKILL_NAME,
        "skill_version": client.skill_version,
        "session_id": client.session_id,
        "call_log": builder.call_log,
    }

    # 校验放在 observability 块装配之后：交付出去的 JSON 必须整体满足自己声明的
    # Schema（顶层 additionalProperties=false），否则下游 Schema 校验会直接失败。
    schema_errors, unsupported = js.validate(response, js.load(RESPONSE_SCHEMA_PATH))
    if unsupported:
        builder.warn("keywords not implemented by the response Schema validator: %s" % "; ".join(unsupported))
    if schema_errors:
        response["warnings"].extend(["the response did not pass the unified-contract Schema validation: %s" % e for e in schema_errors[:20]])

    write_json(response, opts)
    return 0 if response["status"] != "failed" else 1


if __name__ == "__main__":
    sys.exit(main())
