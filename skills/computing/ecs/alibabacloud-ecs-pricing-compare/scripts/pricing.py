#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统一计算规则 + 语义恒等式校验。

全部金额/比例用 Decimal。机器可读输出统一 6 位小数（中间结果至少 6 位），
展示层再按 4 位金额 / 2 位百分比格式化。
"""

import json
import math
import os
import re
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation

D = Decimal
ZERO = D("0")
MACHINE_SCALE = 6
# MACHINE_SCALE 位小数字符串的半格舍入误差上界（6 位 -> 5e-7）
HALF_ULP = D(5).scaleb(-(MACHINE_SCALE + 1))

PLATFORM_TO_API = {"Linux": "Linux", "Windows": "Windows"}
PLATFORM_TO_RI_API = {"Linux": "linux", "Windows": "windows"}
PLATFORM_TO_SPOT_OSTYPE = {"Linux": "linux", "Windows": "windows"}
PLATFORM_ALIASES = {
    "linux": "Linux", "Linux": "Linux", "LINUX": "Linux",
    "windows": "Windows", "Windows": "Windows", "WINDOWS": "Windows",
    "win": "Windows", "centos": "Linux", "ubuntu": "Linux", "alinux": "Linux",
}

OFFERING_TO_PAYMENT_OPTION = {
    "No Upfront": "zero",
    "Partial Upfront": "half",
    "All Upfront": "total",
}
CHARGE_TYPES = ("pay_as_you_go", "monthly", "yearly")
PAYMENT_OPTION_TO_OFFERING = {v: k for k, v in OFFERING_TO_PAYMENT_OPTION.items()}


def _payment_option_aliases():
    out = {}
    for offering, option in OFFERING_TO_PAYMENT_OPTION.items():
        for raw in (option, offering, offering.replace(" ", "-"), offering.replace(" ", "")):
            out[raw.strip().lower()] = option
    return out


PAYMENT_OPTION_ALIASES = _payment_option_aliases()


def normalize_payment_option(text):
    """内部字面量（zero/half/total）和接口字面量（No Upfront 等）都接受。

    不认的值必须抛 ValueError 让调用方结构化返回：直接拿它去查
    PAYMENT_OPTION_TO_OFFERING 会抛 KeyError，整个命令以裸 traceback 结束，
    违反「错误必须结构化」的红线。
    """
    key = str(text).strip().lower().replace("_", "-")
    option = PAYMENT_OPTION_ALIASES.get(key) or PAYMENT_OPTION_ALIASES.get(key.replace("-", ""))
    if option is None:
        raise ValueError(
            "RI payment option %r is not recognized; valid values are zero/half/total "
            "(equivalent to No Upfront/Partial Upfront/All Upfront)" % text)
    return option

OBSERVATION_PERIODS = ("P1M", "P1Y", "P3Y")
OBSERVATION_MONTHS = {"P1M": 1, "P1Y": 12, "P3Y": 36}
OBSERVATION_YEARS = {"P1M": None, "P1Y": 1, "P3Y": 3}
OBSERVATION_TO_PROVIDER_PERIOD = {"P1M": "Month:1", "P1Y": "Year:1", "P3Y": "Year:3"}
OBSERVATION_TO_SP_CONTRACT = {"P1M": "P1Y", "P1Y": "P1Y", "P3Y": "P3Y"}
SP_CONTRACT_TO_PROVIDER_CYCLE = {"P1Y": "1:Year", "P3Y": "3:Year"}

FORMULA_VERSION = "1.3.0"


class HoursConvention(object):
    """月/年小时数口径。

    文档默认 月=720(30天) / 年=8760(365天)，两者不是 12:1。用户口径为「每月按 30 天算」，
    如需内部一致可构造 HoursConvention(monthly_hours=720, annual_hours=8640)（=360 天）。
    两种口径都支持；不一致时由 build_response 写入 warning。
    """

    def __init__(self, monthly_hours=720, annual_hours=8760):
        self.monthly_hours = D(str(monthly_hours))
        self.annual_hours = D(str(annual_hours))

    def observation_hours(self, period):
        if period == "P1M":
            return self.monthly_hours
        if period == "P1Y":
            return self.annual_hours
        if period == "P3Y":
            return self.annual_hours * 3
        raise ValueError("invalid period: %r" % period)

    def sp_contract_hours(self, contract_period):
        # 按真实年限算，不是只认 1 年和 3 年：5:Year 的折扣率配 1 年小时数，会把五年
        # 承诺额少报 5 倍，而行上的 cycle 仍写着 5:Year，客户看不出这个数短了四年。
        m = re.match(r"^P(\d+)Y$", contract_period or "")
        if m and int(m.group(1)) > 0:
            return self.annual_hours * D(m.group(1))
        raise ValueError("invalid SP contract period: %r" % contract_period)

    def ri_term_hours(self, term):
        if term == "P1M":
            return self.monthly_hours
        return self.sp_contract_hours(term)

    @property
    def is_twelve_to_one(self):
        return self.annual_hours == self.monthly_hours * 12


DEFAULT_HOURS = HoursConvention()
HOURS_360DAY = HoursConvention(monthly_hours=720, annual_hours=8640)


def dec(value):
    """把 API 返回的数字/字符串转成 Decimal；空、非数字、None 一律返回 None（不冒充 0）。"""
    if value is None:
        return None
    if isinstance(value, D):
        return value
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return D(str(value))
    text = str(value).strip()
    if text == "" or text.lower() in ("null", "none", "nan"):
        return None
    try:
        return D(text)
    except InvalidOperation:
        return None


def q(value, places=MACHINE_SCALE):
    if value is None:
        return None
    return D(value).quantize(D(1).scaleb(-places), rounding=ROUND_HALF_UP)


def ds(value, places=MACHINE_SCALE):
    """Decimal -> 十进制字符串；None 原样返回 None（禁止用 0/空串冒充缺失）。"""
    r = q(value, places)
    return None if r is None else str(r)


def positive(value):
    return value is not None and value > ZERO


def cents_to_currency(value):
    """DescribePrice 同一笔让利在两个字段里单位不同：`DetailInfo[].DiscountPrice` 是元、
    `Promotion[].DiscountOff` 是分（实测 157.35 对 15735.0）。这里把分转成元。"""
    v = dec(value)
    return None if v is None else v / D(100)


def non_negative(value):
    return value is not None and value >= ZERO


def safe_div(numerator, denominator):
    if numerator is None or denominator is None or denominator == ZERO:
        return None
    return numerator / denominator


# ------------------------------------------------------------ 包月/包年归一化、乘数与 RI

def reference_quantity_total(unit_price, quantity):
    if unit_price is None:
        return None
    return unit_price * D(quantity)


# DescribePrice 的 TradePrice 是整个 Period 的总额，不是单月/单年单价（实测 2026-11-06
# cn-hangzhou ecs.g8i.large：Month:1=291.16、Month:3=873.48），所以小时数必须乘 Period。
def monthly_effective_hourly(period_trade_price, monthly_period, hours):
    """包月有效小时成本 = 周期成交价 ÷ (monthly_period × monthly_hours)"""
    return safe_div(period_trade_price, D(monthly_period) * hours.monthly_hours)


def yearly_effective_hourly(period_trade_price, yearly_period, hours):
    """包年有效小时成本 = 周期成交价 ÷ (yearly_period × annual_hours)"""
    return safe_div(period_trade_price, D(yearly_period) * hours.annual_hours)


def price_multiplier(effective_hourly, baseline_hourly):
    """价格乘数 = 有效小时成本 ÷ 按量基线小时价。基线<=0 时不计算。"""
    if not positive(baseline_hourly) or effective_hourly is None:
        return None
    return effective_hourly / baseline_hourly


def chinese_discount(multiplier):
    return None if multiplier is None else multiplier * D(10)


def savings_rate_from_multiplier(multiplier):
    return None if multiplier is None else D(1) - multiplier


def ri_term_total(upfront, recurring_hourly, term_hours, total_trade_price=None):
    """RI 单实例成本。接口给拆分时用拆分式；只给总成交价时直接摊销，拆分显示「未提供」。"""
    if upfront is not None and recurring_hourly is not None and term_hours is not None:
        return upfront + recurring_hourly * D(term_hours), True
    if total_trade_price is not None:
        return total_trade_price, False
    return None, False


def ri_effective_hourly(term_total, term_hours):
    return safe_div(term_total, D(term_hours) if term_hours is not None else None)


# ------------------------------------------------------------------ SP 折扣（按模块）

class SpDiscountTable(object):
    """QuerySavingsPlansDiscount 的 Data.Items 索引。

    「一个规格族一个折扣率」的假设是错的；实测同一 (地域,规格族,期限,付款方式) 下
    有 4 个模块、3 个不同率（实例规格 0.430 / 操作系统 0.430 / 公网带宽 0.425 /
    系统盘 0.567 或 0.850）。所以按 DescribePrice 的组件逐项取率再加权。
    """

    def __init__(self, items, module_map_path=None):
        self.items = items or []
        path = module_map_path or os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "..", "references", "spn-modules.json")
        with open(path) as handle:
            self.map = json.load(handle)
        self.by_module = {}
        for item in self.items:
            self.by_module.setdefault(item.get("ModuleName"), []).append(item)
        # 同一个组件在两个站点的 ModuleName 字面量不同（计算模块 CN「实例规格」、
        # 国际站「实例」），盘档 Spec 也有显示名与 API 码两种写法（cloud_auto）。
        # 映射表一个键可以给多个字面量，命中哪个就报哪个原文，不做归一化改名。
        self.module_names = {res: self._literals(names)
                             for res, names in self.map["resource_to_module"].items()}

    @staticmethod
    def _literals(value):
        return value if isinstance(value, list) else [value]

    @staticmethod
    def rate_defects(item):
        """逐列报折扣率的缺陷：空/非数值 与 超出 (0,1] 是两种不同问题，措辞不能混。

        缺列本身不算缺陷（另一列可能有值）；返回 [(字段, 原值, 缺陷)]。"""
        defects = []
        for field in ("DiscountRate", "ContractDiscountRate"):
            raw = item.get(field)
            if raw is None or str(raw).strip() == "":
                continue
            rate = dec(raw)
            if rate is None:
                defects.append((field, raw, "empty or non-numeric"))
            elif not (ZERO < rate <= D(1)):
                defects.append((field, raw, "outside the sensible (0,1] range"))
        return defects

    @staticmethod
    def _rate_of(item):
        """普通折扣与合同折扣同时存在时取小，不是「有合同就用合同」。

        真实抵扣是 min(普通, 合同, 按量)，没有折上折；两率相等时报 DiscountRate，
        因为此时无法从响应里证明合同率才是生效的那一条。
        超出 (0,1] 的率不是折扣，在这里就被排除，任何场景都拿不到它——校验放在共用
        入口，报告路径与计算路径就不会各判一套。"""
        rejected = {field for field, _, _ in SpDiscountTable.rate_defects(item)}
        candidates = [(r, f) for r, f in
                      ((dec(item.get("DiscountRate")), "DiscountRate"),
                       (dec(item.get("ContractDiscountRate")), "ContractDiscountRate"))
                      if r is not None and f not in rejected]
        if not candidates:
            return None, None
        best = candidates[0]
        for candidate in candidates[1:]:
            if candidate[0] < best[0]:
                best = candidate
        return best

    @staticmethod
    def raw_rates(item):
        """两个折扣原值都要回显：客户自己查 QuerySavingsPlansDiscount 也能看到这两列。"""
        return (dec(item.get("DiscountRate")), dec(item.get("ContractDiscountRate")))

    def _pick(self, modules, spec):
        """modules 是该组件的全部 ModuleName 字面量，spec 是该盘档/带宽档的全部 Spec 字面量。

        两个站点只会出现其中一种写法，所以先试哪个都不影响结果；命中项的 ModuleName
        由调用方从 item 里原样取出回显。"""
        candidates = [item for module in modules for item in self.by_module.get(module, [])]
        if not candidates:
            return None, None, None, "module_absent", None
        if spec is not None:
            for wanted in self._literals(spec):
                for item in candidates:
                    if str(item.get("Spec")) == wanted:
                        rate, field = self._rate_of(item)
                        return rate, field, wanted, "exact_spec", item
        wildcard = self.map.get("bandwidth_wildcard_spec")
        if wildcard and set(modules) & set(self.module_names["bandwidth"]):
            for item in candidates:
                if str(item.get("Spec")) == wildcard:
                    rate, field = self._rate_of(item)
                    return rate, field, wildcard, "wildcard_spec", item
        return None, None, None, "spec_unmatched", None

    def rate_for_component(self, resource, context, warnings):
        """返回 dict(rate, catalog_rate, contract_rate, source_field, module, spec, match)；
        rate 是取小后用于计算的率，catalog_rate/contract_rate 是接口的两个原值，
        rate=None 表示该组件取不到可用的 SP 折扣率。

        取不到就是取不到，没有兜底：换一个档位的率算出来的价客户拿不到。
        rate=None 的组件按它自己的按量价计入整单（无减免），match 与接口实际配了哪些
        Spec 一并留给调用方写进说明，不整行判不可比。"""
        modules = self.module_names.get(resource)
        if not modules:
            return {"rate": None, "module": None, "spec": None,
                    "source_field": None, "match": "unknown_resource", "resource": resource}

        spec, confidence = None, None
        if resource in ("instanceType", "image"):
            spec = context.get("instance_family")
        elif resource == "bandwidth":
            mbps = context.get("bandwidth_mbps")
            if mbps is not None and mbps <= self.map["bandwidth_exact_spec_max_mbps"]:
                spec = "%.2fMbps" % mbps
        elif resource == "systemDisk":
            category = context.get("system_disk_category")
            entry = self.map["system_disk_category_to_spn_spec"].get(category)
            if entry:
                spec, confidence = entry["spn_spec"], entry["confidence"]

        rate, field, matched_spec, match, item = self._pick(modules, spec)
        raw = self.raw_rates(item) if item else (None, None)
        # 命中就报接口原样返回的那个 ModuleName（国际站是「实例」，不是「实例规格」）；
        # 一条都没命中时报第一个字面量，配合 match=module_absent 说明这个模块没配率。
        module = item.get("ModuleName") if item else modules[0]
        info = {"rate": rate, "module": module, "spec": matched_spec,
                "source_field": field, "match": match, "resource": resource,
                "catalog_rate": raw[0], "contract_rate": raw[1]}

        if match == "spec_unmatched":
            info["available_specs"] = sorted(
                {str(i.get("Spec")) for m in modules for i in self.by_module.get(m, [])})

        defects = self.rate_defects(item) if item else []
        if defects:
            info["rate_defects"] = ["%s=%r is %s" % defect for defect in defects]
            if rate is not None:
                warnings.append(
                    "SP discount module '%s' Spec=%r (component %s) rejected %s; the applied rate "
                    "%s comes from %s" % (module, matched_spec, resource,
                                          "; ".join(info["rate_defects"]), rate, field))

        if confidence == "probable" and rate is not None:
            warnings.append(
                "Disk category %s → SP discount module Spec '%s' is an inferred mapping (confidence=probable); "
                "please review references/spn-modules.json" % (context.get("system_disk_category"), matched_spec))

        return info

    def blended_multiplier(self, components, context, warnings):
        """按组件加权求 SP 有效小时价，再除以按量基线，得到等价的价格乘数。

        components: [{"resource":..., "trade_price": Decimal, "original_price": Decimal}]
        真实抵扣是 min(普通折扣, 合同折扣, 按量折扣)，没有折上折：目录率只能乘目录价，
        再和该组件的按量实付价取小。乘在 TradePrice 上会把已有按量折扣的账号夸大成
        「折上折」，那是客户永远拿不到的价格。
        取不到可用率的组件按它自己的按量价计入整单——对客户来说这与「率算出来不比按量低」
        是同一件事（这部分没有减免），所以不整行判不可比，只在 warning 里点名说明。
        返回 (multiplier, effective_hourly, baseline, breakdown)；乘数为 None 只剩一种原因：
        基线不是正数，即整单压根没有可比的按量价。
        """
        baseline = ZERO
        effective = ZERO
        breakdown = []
        complete = True
        capped = []
        unrated = []
        for comp in components:
            price = comp.get("trade_price")
            if price is None:
                complete = False
                continue
            info = self.rate_for_component(comp["resource"], context, warnings)
            baseline += price
            if info["rate"] is None:
                info["component_price"] = price
                info["component_sp_price"] = price
                info["catalog_sp_price"] = None
                info["capped_by_pay_as_you_go"] = None
                effective += price
                reason = "%s (module %r, match=%s" % (comp["resource"], info["module"], info["match"])
                if info.get("available_specs"):
                    reason += ", Specs the query did configure: %s" % ", ".join(info["available_specs"])
                if info.get("rate_defects"):
                    reason += ", rejected rate: %s" % "; ".join(info["rate_defects"])
                unrated.append(reason + ")")
                breakdown.append(info)
                continue
            catalog_price = comp.get("original_price")
            info["component_price"] = price
            info["component_original_price"] = catalog_price
            if catalog_price is None:
                info["catalog_sp_price"] = None
                info["capped_by_pay_as_you_go"] = None
                sp_price = price * info["rate"]
                warnings.append(
                    "component %s has no catalog price in the response, so the pay-as-you-go floor could "
                    "not be applied; its SP figure %s is a stacked-discount estimate and may be lower than "
                    "the real deducted price" % (comp["resource"], ds(sp_price)))
            else:
                info["catalog_sp_price"] = catalog_price * info["rate"]
                sp_price = min(price, info["catalog_sp_price"])
                info["capped_by_pay_as_you_go"] = price <= info["catalog_sp_price"]
                if info["capped_by_pay_as_you_go"]:
                    capped.append(comp["resource"])
            info["component_sp_price"] = sp_price
            effective += sp_price
            breakdown.append(info)
        if capped:
            warnings.append(
                "the savings-plan discounted price is not below the pay-as-you-go price for component(s) "
                "%s, so the real deduction there is the pay-as-you-go price and the savings plan adds no "
                "reduction on those components; deduction takes the smaller value, it never stacks"
                % ", ".join(sorted(set(capped))))
        if unrated:
            warnings.append(
                "no usable savings-plan discount rate was returned for component(s) %s, so they are "
                "carried into the savings-plan total at their own pay-as-you-go price with no reduction; "
                "no rate of another Spec, tier or payment mode is substituted, and the comparison still "
                "covers the whole order" % "; ".join(unrated))
        if not complete or not positive(baseline):
            return None, None, baseline, breakdown
        return effective / baseline, effective, baseline, breakdown


def sp_effective_hourly(baseline_hourly, multiplier):
    """SP 有效小时价 = 按量基线小时价 × SP 价格乘数"""
    if baseline_hourly is None or multiplier is None:
        return None
    return baseline_hourly * multiplier


# -------------------------------------------------------------------- Spot 历史统计

def median(sorted_values):
    n = len(sorted_values)
    if n == 0:
        return None
    mid = n // 2
    if n % 2:
        return sorted_values[mid]
    return (sorted_values[mid - 1] + sorted_values[mid]) / D(2)


def p90_nearest_rank(sorted_values):
    """升序有效 SpotPrice 中第 ceil(0.90 × n) 个值（Nearest Rank）。"""
    n = len(sorted_values)
    if n == 0:
        return None
    idx = max(1, min(n, int(math.ceil(0.90 * n))))
    return sorted_values[idx - 1]


def population_stdev(values, mean):
    n = len(values)
    if n == 0 or mean is None:
        return None
    var = sum((v - mean) ** 2 for v in values) / D(n)
    return var.sqrt()


def change_count(time_ordered_values):
    return sum(1 for a, b in zip(time_ordered_values, time_ordered_values[1:]) if a != b)


def dedup_and_group(records):
    """完全重复只留一条；同 (zone,type,timestamp) 不同价格全部保留并标冲突。

    records: [{"timestamp_raw","spot_price_raw","origin_price_raw","zone_id","instance_type"}]
    返回 (kept, conflict_groups)；kept 里每条追加 duplicate/conflict/conflict_group_id。
    """
    seen = set()
    kept = []
    for rec in records:
        key = (rec.get("zone_id"), rec.get("instance_type"), rec.get("timestamp_raw"),
               rec.get("spot_price_raw"), rec.get("origin_price_raw"))
        if key in seen:
            rec["duplicate"] = True
            continue
        rec["duplicate"] = False
        seen.add(key)
        kept.append(rec)

    by_dim = {}
    for rec in kept:
        by_dim.setdefault((rec.get("zone_id"), rec.get("instance_type"),
                           rec.get("timestamp_raw")), []).append(rec)
    groups = 0
    for _, bucket in by_dim.items():
        prices = {r.get("spot_price_raw") for r in bucket}
        if len(bucket) > 1 and len(prices) > 1:
            groups += 1
            gid = "conflict-%d" % groups
            for rec in bucket:
                rec["conflict"] = True
                rec["conflict_group_id"] = gid
        elif len(bucket) == 1:
            bucket[0]["conflict"] = False
            bucket[0]["conflict_group_id"] = None
        else:
            for rec in bucket:
                rec["conflict"] = False
                rec["conflict_group_id"] = None
    return kept, groups


# ---------------------------------------------------------- 场景八：包月/包年 与 SP 对比

def build_subscription_sp_comparison(
        observation_period, unit_subscription_total, baseline_hourly, sp_multiplier,
        quantity, hours, discount_source_field, subscription_components, sp_components,
        currency, subscription_request_id=None, sp_request_id=None, sp_type="ecs",
        pay_mode="total"):
    """返回 (obj_exact, obj_serialized, identity_errors)。

    obj_exact 保留未舍入 Decimal，用于恒等式校验与结论判定；
    obj_serialized 是写入响应契约的字符串形态。
    currency 是必填项：合约警告文案里要报出金额单位，写死币种会让海外地域报错数据。
    """
    errors = []
    months = D(OBSERVATION_MONTHS[observation_period])
    years = OBSERVATION_YEARS[observation_period]
    obs_hours = hours.observation_hours(observation_period)
    contract_period = OBSERVATION_TO_SP_CONTRACT[observation_period]
    contract_hours = hours.sp_contract_hours(contract_period)
    qty = D(quantity)

    sub_unit_total = unit_subscription_total
    sub_qty_total = None if sub_unit_total is None else sub_unit_total * qty
    sub_unit_monthly = safe_div(sub_unit_total, months)
    sub_qty_monthly = safe_div(sub_qty_total, months)
    if years:
        sub_unit_annual = safe_div(sub_unit_total, D(years))
        sub_qty_annual = safe_div(sub_qty_total, D(years))
        sub_unit_annualized = sub_qty_annualized = None
    else:
        sub_unit_annual = sub_qty_annual = None
        sub_unit_annualized = None if sub_unit_monthly is None else sub_unit_monthly * D(12)
        sub_qty_annualized = None if sub_qty_monthly is None else sub_qty_monthly * D(12)

    sp_hourly = sp_effective_hourly(baseline_hourly, sp_multiplier)
    sp_unit_obs = None if sp_hourly is None else sp_hourly * obs_hours
    sp_qty_obs = None if sp_unit_obs is None else sp_unit_obs * qty
    sp_unit_monthly = safe_div(sp_unit_obs, months)
    sp_qty_monthly = safe_div(sp_qty_obs, months)
    if years:
        sp_unit_annual = safe_div(sp_unit_obs, D(years))
        sp_qty_annual = safe_div(sp_qty_obs, D(years))
        sp_unit_annualized = sp_qty_annualized = None
    else:
        sp_unit_annual = sp_qty_annual = None
        sp_unit_annualized = None if sp_unit_monthly is None else sp_unit_monthly * D(12)
        sp_qty_annualized = None if sp_qty_monthly is None else sp_qty_monthly * D(12)
    sp_unit_contract = None if sp_hourly is None else sp_hourly * contract_hours
    sp_qty_contract = None if sp_unit_contract is None else sp_unit_contract * qty
    if pay_mode == "total":
        sp_unit_upfront, sp_qty_upfront = sp_unit_contract, sp_qty_contract
    else:
        sp_unit_upfront = sp_qty_upfront = None

    unit_diff = None
    qty_diff = None
    rate = None
    if sub_unit_total is not None and sp_unit_obs is not None:
        unit_diff = sub_unit_total - sp_unit_obs
        rate = safe_div(unit_diff, sub_unit_total)
    if sub_qty_total is not None and sp_qty_obs is not None:
        qty_diff = sub_qty_total - sp_qty_obs

    if unit_diff is None:
        lower = "unknown"
    elif unit_diff > ZERO:
        lower = "savings_plan"
    elif unit_diff < ZERO:
        lower = "subscription"
    else:
        lower = "equal"

    components_equivalent = (
        set(subscription_components or []) == set(sp_components or [])
        and bool(subscription_components))
    commitment_equivalent = observation_period in ("P1Y", "P3Y") and components_equivalent
    recommendation_allowed = bool(
        commitment_equivalent and unit_diff is not None and rate is not None
        and non_negative(sp_unit_contract))
    commitment_warning = None
    if observation_period == "P1M":
        commitment_warning = (
            "You asked about one month, but a savings plan is sold only as a one-year contract: the "
            "savings-plan cost above is the share of that one-year contract attributed to this one month, "
            "not the price of a one-month product. Buying it commits you to the whole year, for a total "
            "commitment of %s %s (paid in one go when fully prepaid). A lower cost for this one month "
            "alone is not a reason to buy."
            % (ds(sp_qty_contract) if sp_qty_contract is not None else "not provided", currency))

    for name, value in [
        ("unit_period_total", sub_unit_total), ("quantity_period_total", sub_qty_total),
        ("unit_monthly_average", sub_unit_monthly), ("quantity_monthly_average", sub_qty_monthly),
        ("pay_as_you_go_hourly_baseline", baseline_hourly), ("price_multiplier", sp_multiplier),
        ("effective_hourly_cost", sp_hourly),
        ("unit_observation_period_allocated_total", sp_unit_obs),
        ("quantity_observation_period_allocated_total", sp_qty_obs),
        ("unit_contract_total_commitment", sp_unit_contract),
        ("quantity_contract_total_commitment", sp_qty_contract),
        ("unit_period_cost_difference_subscription_minus_sp", unit_diff),
        ("quantity_period_cost_difference_subscription_minus_sp", qty_diff),
        ("sp_savings_rate_vs_subscription", rate),
    ]:
        if value is None:
            errors.append("%s cannot be computed: upstream input is missing or 0; no successful comparison object is generated" % name)

    exact = {
        "observation_period": observation_period,
        "observation_months": int(months),
        "observation_hours": obs_hours,
        "quantity": int(quantity),
        "subscription": {
            "unit_period_total": sub_unit_total, "quantity_period_total": sub_qty_total,
            "unit_monthly_average": sub_unit_monthly, "quantity_monthly_average": sub_qty_monthly,
            "unit_annual_average": sub_unit_annual, "quantity_annual_average": sub_qty_annual,
            "unit_annualized_reference": sub_unit_annualized,
            "quantity_annualized_reference": sub_qty_annualized,
        },
        "savings_plan": {
            "pay_as_you_go_hourly_baseline": baseline_hourly, "price_multiplier": sp_multiplier,
            "effective_hourly_cost": sp_hourly,
            "unit_observation_period_allocated_total": sp_unit_obs,
            "quantity_observation_period_allocated_total": sp_qty_obs,
            "unit_monthly_average": sp_unit_monthly, "quantity_monthly_average": sp_qty_monthly,
            "unit_annual_average": sp_unit_annual, "quantity_annual_average": sp_qty_annual,
            "unit_annualized_reference": sp_unit_annualized,
            "quantity_annualized_reference": sp_qty_annualized,
            "unit_contract_total_commitment": sp_unit_contract,
            "quantity_contract_total_commitment": sp_qty_contract,
            "unit_upfront_cash_obligation": sp_unit_upfront,
            "quantity_upfront_cash_obligation": sp_qty_upfront,
        },
        "comparison_result": {
            "unit_period_cost_difference_subscription_minus_sp": unit_diff,
            "quantity_period_cost_difference_subscription_minus_sp": qty_diff,
            "sp_savings_rate_vs_subscription": rate,
        },
    }

    obj = {
        "observation_period": observation_period,
        "observation_months": int(months),
        "observation_hours": ds(obs_hours, 0),
        "quantity": int(quantity),
        "currency": currency,
        "subscription": {
            "price_nature": "quoted_trade_price",
            "provider_period": OBSERVATION_TO_PROVIDER_PERIOD[observation_period],
            "price_components": sorted(subscription_components or []),
            "unit_period_total": ds(sub_unit_total),
            "quantity_period_total": ds(sub_qty_total),
            "unit_monthly_average": ds(sub_unit_monthly),
            "quantity_monthly_average": ds(sub_qty_monthly),
            "unit_annual_average": ds(sub_unit_annual),
            "quantity_annual_average": ds(sub_qty_annual),
            "unit_annualized_reference": ds(sub_unit_annualized),
            "quantity_annualized_reference": ds(sub_qty_annualized),
            "request_id": subscription_request_id,
        },
        "savings_plan": {
            "price_nature": "modeled_from_discount",
            "price_components": sorted(sp_components or []),
            "sp_type": sp_type,
            "pay_mode": pay_mode,
            "contract_period": contract_period,
            "provider_cycle": SP_CONTRACT_TO_PROVIDER_CYCLE[contract_period],
            "price_multiplier": ds(sp_multiplier),
            "discount_source_field": discount_source_field,
            "pay_as_you_go_hourly_baseline": ds(baseline_hourly),
            "effective_hourly_cost": ds(sp_hourly),
            "unit_observation_period_allocated_total": ds(sp_unit_obs),
            "quantity_observation_period_allocated_total": ds(sp_qty_obs),
            "unit_monthly_average": ds(sp_unit_monthly),
            "quantity_monthly_average": ds(sp_qty_monthly),
            "unit_annual_average": ds(sp_unit_annual),
            "quantity_annual_average": ds(sp_qty_annual),
            "unit_annualized_reference": ds(sp_unit_annualized),
            "quantity_annualized_reference": ds(sp_qty_annualized),
            "unit_contract_total_commitment": ds(sp_unit_contract),
            "quantity_contract_total_commitment": ds(sp_qty_contract),
            "unit_upfront_cash_obligation": ds(sp_unit_upfront),
            "quantity_upfront_cash_obligation": ds(sp_qty_upfront),
            "utilization_assumption": "full_coverage",
            "request_id": sp_request_id,
        },
        "comparison_result": {
            "unit_period_cost_difference_subscription_minus_sp": ds(unit_diff),
            "quantity_period_cost_difference_subscription_minus_sp": ds(qty_diff),
            "sp_savings_rate_vs_subscription": ds(rate),
            "lower_period_cost_option": lower,
            "price_components_equivalent": components_equivalent,
            "commitment_equivalent": commitment_equivalent,
            "recommendation_allowed": recommendation_allowed,
            "commitment_warning": commitment_warning,
        },
    }
    return exact, obj, errors


def display_precision_tie_note(unit_diff, places=MACHINE_SCALE):
    """展示精度下差额为 0 时必须提示，排序仍基于未舍入值。

    未舍入差额本身为 0，与差额小到展示不出来，是两种不同事实，文案要分开说。
    """
    if unit_diff is None or q(unit_diff, places) != ZERO:
        return None
    if unit_diff == ZERO:
        return ("the two options are identical at display precision and also exactly equal on the "
                "unrounded values, so neither has a lower period cost")
    return ("the two options are identical at display precision: the unrounded difference is %s, "
            "below the %d-decimal display scale. Ranking and the lower-cost conclusion use the "
            "unrounded values, so identical display values alone do not prove the two prices are "
            "equal" % (format(unit_diff, "f"), places))


def validate_identities(exact, quantity, tolerance_base=D("1e-9")):
    """跨字段恒等式，跑在未舍入值上。返回失败字段说明列表。"""
    failures = []
    tol = tolerance_base
    qty = D(quantity)

    def check(label, left, right, scale=D("1")):
        if left is None or right is None:
            return
        if abs(left - right) > tol * scale:
            failures.append("%s: %s != %s (difference %s)" % (label, left, right, left - right))

    for side in ("subscription", "savings_plan"):
        blk = exact[side]
        pairs = [
            ("unit_period_total" if side == "subscription" else "unit_observation_period_allocated_total",
             "quantity_period_total" if side == "subscription" else "quantity_observation_period_allocated_total"),
            ("unit_monthly_average", "quantity_monthly_average"),
            ("unit_annual_average", "quantity_annual_average"),
            ("unit_annualized_reference", "quantity_annualized_reference"),
            ("unit_contract_total_commitment", "quantity_contract_total_commitment"),
            ("unit_upfront_cash_obligation", "quantity_upfront_cash_obligation"),
        ]
        for unit_key, qty_key in pairs:
            if unit_key in blk:
                check("%s.%s = %s × quantity" % (side, qty_key, unit_key),
                      blk.get(qty_key),
                      None if blk.get(unit_key) is None else blk[unit_key] * qty, qty)

    sub = exact["subscription"]
    sp = exact["savings_plan"]
    months = D(exact["observation_months"])
    years = OBSERVATION_YEARS[exact["observation_period"]]

    check("subscription monthly average price", sub["unit_monthly_average"], safe_div(sub["unit_period_total"], months))
    check("SP monthly average price", sp["unit_monthly_average"],
          safe_div(sp["unit_observation_period_allocated_total"], months))
    if years:
        check("subscription annual average price", sub["unit_annual_average"], safe_div(sub["unit_period_total"], D(years)))
        check("SP annual average price", sp["unit_annual_average"],
              safe_div(sp["unit_observation_period_allocated_total"], D(years)))
        if sub["unit_annualized_reference"] is not None or sp["unit_annualized_reference"] is not None:
            failures.append("annualized_reference must be null for P1Y/P3Y")
    else:
        check("subscription annualized reference price = monthly average price × 12", sub["unit_annualized_reference"],
              None if sub["unit_monthly_average"] is None else sub["unit_monthly_average"] * D(12))
        check("SP annualized reference price = monthly average price × 12", sp["unit_annualized_reference"],
              None if sp["unit_monthly_average"] is None else sp["unit_monthly_average"] * D(12))
        if sub["unit_annual_average"] is not None or sp["unit_annual_average"] is not None:
            failures.append("annual_average must be null for P1M")

    check("SP effective hourly cost = baseline × multiplier", sp["effective_hourly_cost"],
          None if sp["pay_as_you_go_hourly_baseline"] is None or sp["price_multiplier"] is None
          else sp["pay_as_you_go_hourly_baseline"] * sp["price_multiplier"])
    return failures


def validate_serialized(obj, tolerance_base=D("1e-6")):
    """对已序列化的字符串对象复核恒等式（验收要求独立复核一次）。

    字符串形态按 6 位小数舍入，每格误差 ≤ HALF_ULP。恒等式右侧把某个已舍入的操作数
    乘以 quantity 或小时数时，这格误差会被同步放大——例如有效小时成本乘 8760 小时，
    容差就必须放大到 8760 格，否则完全正确的结果会被误判为 failed_validation。
    """
    failures = []
    quantity = D(obj["quantity"])

    def tol(factor=D(1)):
        return tolerance_base + HALF_ULP * (D(1) + max(D(1), D(factor)))

    def d(v):
        return dec(v)

    def check(label, left, right, factor=D(1)):
        if left is None or right is None:
            if left is not None or right is not None:
                failures.append("%s: one side missing (%r vs %r)" % (label, left, right))
            return
        limit = tol(factor)
        if abs(left - right) > limit:
            failures.append("%s: %s != %s (difference %s, tolerance %s)" % (label, left, right, left - right, limit))

    months = D(obj["observation_months"])
    obs_hours = d(obj["observation_hours"])
    sub, sp, res = obj["subscription"], obj["savings_plan"], obj["comparison_result"]

    for unit_key, qty_key in [("unit_period_total", "quantity_period_total"),
                              ("unit_monthly_average", "quantity_monthly_average"),
                              ("unit_annual_average", "quantity_annual_average"),
                              ("unit_annualized_reference", "quantity_annualized_reference")]:
        u, t = d(sub[unit_key]), d(sub[qty_key])
        check("subscription.%s" % qty_key, t, None if u is None else u * quantity, quantity)
    for unit_key, qty_key in [
            ("unit_observation_period_allocated_total", "quantity_observation_period_allocated_total"),
            ("unit_monthly_average", "quantity_monthly_average"),
            ("unit_annual_average", "quantity_annual_average"),
            ("unit_annualized_reference", "quantity_annualized_reference"),
            ("unit_contract_total_commitment", "quantity_contract_total_commitment"),
            ("unit_upfront_cash_obligation", "quantity_upfront_cash_obligation")]:
        u, t = d(sp[unit_key]), d(sp[qty_key])
        check("savings_plan.%s" % qty_key, t, None if u is None else u * quantity, quantity)

    check("subscription monthly average price = period total ÷ months", d(sub["unit_monthly_average"]),
          safe_div(d(sub["unit_period_total"]), months))
    check("SP monthly average price = period allocated total ÷ months", d(sp["unit_monthly_average"]),
          safe_div(d(sp["unit_observation_period_allocated_total"]), months))
    years = OBSERVATION_YEARS[obj["observation_period"]]
    if years:
        check("subscription annual average price", d(sub["unit_annual_average"]),
              safe_div(d(sub["unit_period_total"]), D(years)))
        check("SP annual average price", d(sp["unit_annual_average"]),
              safe_div(d(sp["unit_observation_period_allocated_total"]), D(years)))
    else:
        check("subscription annualized reference price", d(sub["unit_annualized_reference"]),
              None if d(sub["unit_monthly_average"]) is None else d(sub["unit_monthly_average"]) * D(12),
              D(12))
        check("SP annualized reference price", d(sp["unit_annualized_reference"]),
              None if d(sp["unit_monthly_average"]) is None else d(sp["unit_monthly_average"]) * D(12),
              D(12))

    baseline, multiplier = d(sp["pay_as_you_go_hourly_baseline"]), d(sp["price_multiplier"])
    check("SP effective hourly cost = baseline × multiplier", d(sp["effective_hourly_cost"]),
          None if baseline is None or multiplier is None else baseline * multiplier,
          abs(baseline or ZERO) + abs(multiplier or ZERO))
    check("SP period allocated total = effective hourly cost × period hours",
          d(sp["unit_observation_period_allocated_total"]),
          None if d(sp["effective_hourly_cost"]) is None or obs_hours is None
          else d(sp["effective_hourly_cost"]) * obs_hours,
          obs_hours or D(1))
    contract_hours = None
    cp = sp["contract_period"]
    if cp == "P1Y":
        contract_hours = obs_hours if obj["observation_period"] == "P1Y" else None
    if cp == "P3Y":
        contract_hours = None if obs_hours is None else obs_hours
    if obj["observation_period"] == "P1M":
        contract_hours = None  # 由 annual_hours 决定，validate_serialized 无法反推，跳过
    if contract_hours is not None:
        check("SP contract total commitment = effective hourly cost × contract hours", d(sp["unit_contract_total_commitment"]),
              None if d(sp["effective_hourly_cost"]) is None
              else d(sp["effective_hourly_cost"]) * contract_hours, contract_hours)

    if sp["pay_mode"] == "total":
        check("all-upfront cash obligation = contract total commitment", d(sp["unit_upfront_cash_obligation"]),
              d(sp["unit_contract_total_commitment"]))
        check("all-upfront cash obligation (quantity) = contract total commitment (quantity)", d(sp["quantity_upfront_cash_obligation"]),
              d(sp["quantity_contract_total_commitment"]), quantity)
    else:
        if d(sp["unit_upfront_cash_obligation"]) is not None:
            failures.append("upfront_cash_obligation must not be self-estimated when pay_mode != total")

    if d(sub["unit_period_total"]) is not None and d(sp["unit_observation_period_allocated_total"]) is not None:
        check("period difference = subscription period total - SP period allocated total",
              d(res["unit_period_cost_difference_subscription_minus_sp"]),
              d(sub["unit_period_total"]) - d(sp["unit_observation_period_allocated_total"]))
        check("SP savings rate = difference ÷ subscription period total",
              d(res["sp_savings_rate_vs_subscription"]),
              safe_div(d(res["unit_period_cost_difference_subscription_minus_sp"]),
                       d(sub["unit_period_total"])))
    check("quantity difference = quantity subscription total - quantity SP allocated total",
          d(res["quantity_period_cost_difference_subscription_minus_sp"]),
          None if d(sub["quantity_period_total"]) is None or
          d(sp["quantity_observation_period_allocated_total"]) is None
          else d(sub["quantity_period_total"]) - d(sp["quantity_observation_period_allocated_total"]))

    unit_diff = d(res["unit_period_cost_difference_subscription_minus_sp"])
    expected = "unknown"
    if unit_diff is not None:
        expected = "savings_plan" if unit_diff > 0 else ("subscription" if unit_diff < 0 else "equal")
    if res["lower_period_cost_option"] != expected:
        failures.append("lower_period_cost_option=%s is inconsistent with the sign of the unrounded difference (expected %s)"
                        % (res["lower_period_cost_option"], expected))

    if set(sub["price_components"]) != set(sp["price_components"]) or not res["price_components_equivalent"]:
        failures.append("price_components sets are not equal or price_components_equivalent != true; "
                        "this result must not enter the success Schema")
    if obj["observation_period"] == "P1M":
        if res["commitment_equivalent"] is not False:
            failures.append("P1M must have commitment_equivalent=false")
        if res["recommendation_allowed"] is not False:
            failures.append("P1M must have recommendation_allowed=false")
        if not res.get("commitment_warning"):
            failures.append("P1M must return a non-empty commitment_warning")
    return failures


def distribution(values):
    """规格族汇总：min/median/max，基于未舍入值。"""
    clean = [v for v in values if v is not None]
    if not clean:
        return {"minimum": None, "median": None, "maximum": None}
    ordered = sorted(clean)
    return {"minimum": ds(ordered[0]), "median": ds(median(ordered)), "maximum": ds(ordered[-1])}
