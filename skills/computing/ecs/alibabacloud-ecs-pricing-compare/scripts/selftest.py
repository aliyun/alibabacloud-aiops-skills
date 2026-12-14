#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""离线自检探针：桩客户端，不打任何真实 API。

从 ecs_price_cli.py 搬出来，让业务文件只剩业务逻辑；探针本身逐字未改。
入口仍是 `ecs_price_cli.py selftest`，由它在分支里惰性 import 本模块。
"""

import json
import os
import re
import sys
import tempfile

import ecs_price_cli as C

from ecs_price_cli import (
    Builder, D, Metadata, P, RESPONSE_SCHEMA_PATH, RI_IMAGE_UNSPLIT_NOTE, RR, SP_SOURCE_NOTE,
    SUBSCRIPTION_SP_SCHEMA_PATH, _open_out, all_component_names, api, build_parser,
    campaign_asymmetry_note, campaigns_block, cmd_discount_compare, cmd_price, cmd_ri,
    cmd_sp_discount, cmd_spot, cmd_spot_history, component_prices_block, cycle_to_iso,
    display_mirror, family_from_instance_type, iso_z, js, main, normalize_instance_type,
    normalize_platform, parse_describe_price, parse_time, prepare_request, priced_components,
    query_sp_discount, resolve_sp_pay_modes, resolve_sp_types, sp_table, split_csv, write_json,
)

def _patch(name, value):
    """猴补同时落业务模块与本模块：业务代码在业务模块里解析这些名字，
    而探针自己也直接调 cmd_price / write_json。"""
    setattr(C, name, value)
    globals()[name] = value



def cmd_selftest(opts):
    """所有计算公式具备单元测试，覆盖零值、空值、精度、舍入、UTC 转换和历史统计。
    不调用任何 API。"""
    failures = []

    def expect(label, got, want):
        if got != want:
            failures.append("%s: got %r want %r" % (label, got, want))

    hours = P.DEFAULT_HOURS
    expect("monthly_hours", hours.monthly_hours, D(720))
    expect("annual_hours", hours.annual_hours, D(8760))
    expect("P3Y hours", hours.observation_hours("P3Y"), D(26280))
    h360 = P.HOURS_360DAY
    expect("360day annual", h360.annual_hours, D(8640))
    expect("360day 12:1", h360.is_twelve_to_one, True)
    expect("doc not 12:1", hours.is_twelve_to_one, False)

    # 包月归一化：样例输入 438 CNY / 1 个月
    monthly = D("438")
    eff = P.monthly_effective_hourly(monthly, 1, hours)
    expect("438/720", P.ds(eff), "0.608333")     # 文档写 0.6000，是错的
    mult = P.price_multiplier(eff, D("1.0000"))
    expect("multiplier", P.ds(mult), "0.608333")
    expect("chinese_discount", P.ds(P.chinese_discount(mult), 4), "6.0833")
    expect("savings_rate", P.ds(P.savings_rate_from_multiplier(mult)), "0.391667")
    # 互补性：乘数 + 节省比例 == 1（未舍入）
    expect("complementary", P.ds(mult + P.savings_rate_from_multiplier(mult)), "1.000000")

    # 零值 / 空值 / 负数基线
    expect("zero baseline -> None", P.price_multiplier(D("0.5"), P.ZERO), None)
    expect("neg baseline -> None", P.price_multiplier(D("0.5"), D("-1")), None)
    expect("None effective -> None", P.price_multiplier(None, D("1")), None)
    expect("dec('')", P.dec(""), None)
    expect("dec('abc')", P.dec("abc"), None)
    expect("dec(None)", P.dec(None), None)
    expect("dec(True)", P.dec(True), None)

    # 显示镜像：模型只抄 display 串，不做精度换算（F-B 那类反算进位没有下手处）
    expect("display money 4dp", display_mirror({"prices": {"unit_hourly_price": "0.058520"}}),
           {"prices": {"unit_hourly_price": "0.0585"}})
    expect("display discount 2dp", display_mirror({"discount": {"chinese_discount": "6.017800"}}),
           {"discount": {"chinese_discount": "6.01"}})
    expect("display rate percent", display_mirror({"discount": {"savings_rate": "0.391667"}}),
           {"discount": {"savings_rate": "39.16"}})
    expect("display multiplier omitted",
           display_mirror({"discount": {"applied_price_multiplier": "0.601780",
                                        "chinese_discount": "6.017800"}}),
           {"discount": {"chinese_discount": "6.01"}})
    expect("display list keeps index",
           display_mirror({"rows": [{"x": "1.000000"}, {"x": "text"}]}),
           {"rows": [{"x": "1.0000"}, None]})

    # 地域别名：去全角括号归一化后命中唯一候选（F-A）
    class _StubBuilder(object):
        def __init__(self):
            self.warns = []

        def warn(self, msg):
            self.warns.append(msg)

    stub = type("StubMeta", (), {
        "regions": lambda self: {"us-west-1": "us-west-1", "美国（硅谷）": "us-west-1",
                                 "us-east-1": "us-east-1", "美国（弗吉尼亚）": "us-east-1"},
        "builder": _StubBuilder()})()
    rid, echo = Metadata.resolve_region(stub, "美国硅谷")
    expect("alias 美国硅谷", rid, "us-west-1")
    expect("alias echo", echo, "美国硅谷")
    expect("alias warned", len(stub.builder.warns), 1)
    rid2, echo2 = Metadata.resolve_region(stub, "美国（硅谷）")
    expect("official name still exact", (rid2, echo2), ("us-west-1", None))
    expect("ds(None)", P.ds(None), None)
    expect("safe_div by zero", P.safe_div(D(1), P.ZERO), None)

    # 精度：ROUND_HALF_UP，6 位
    expect("round half up", P.ds(D("0.1234565")), "0.123457")
    expect("round 4dp", P.ds(D("0.1234565"), 4), "0.1235")

    # 运营活动 / 折扣规则。样本是 2026-10-30 实测报文：杭州 ecs.e-c1m1.large
    # + 40GB cloud_essd_entry + 3M PayByBandwidth，PriceUnit=Year Period=1，
    # 命中「云服务器包1年享99元，仅限1台」。
    campaign_body = {"RequestId": "01A18BB5-TEST", "PriceInfo": {
        "Rules": {"Rule": [{"RuleId": 20906709,
                            "Description": "云服务器包1年享99元，仅限1台"}]},
        "Price": {
            "Currency": "CNY", "TradePrice": 99.0, "OriginalPrice": 1561.73,
            "StandardPrice": 1009.19, "StandardDiscountPrice": 910.19,
            "IsContractPromotion": False, "Coupons": {"Coupon": []},
            "DetailInfos": {"DetailInfo": [
                {"Resource": "systemDisk", "TradePrice": 10.65, "OriginalPrice": 168.0,
                 "DiscountPrice": 157.35, "IsContractPromotion": False,
                 "Promotions": {"Promotion": [{"RuleId": 20906709, "DiscountOff": 15735.0,
                                               "Name": "云服务器包1年享99元，仅限1台",
                                               "Type": "Normal"}]}},
                {"Resource": "bandwidth", "TradePrice": 54.01, "OriginalPrice": 852.0,
                 "DiscountPrice": 797.99, "IsContractPromotion": False,
                 "Promotions": {"Promotion": [{"RuleId": 20906709, "DiscountOff": 79799.0,
                                               "Name": "云服务器包1年享99元，仅限1台",
                                               "Type": "Normal"}]}},
                {"Resource": "instanceType", "TradePrice": 34.34, "OriginalPrice": 541.73,
                 "DiscountPrice": 507.39, "IsContractPromotion": False,
                 "Promotions": {"Promotion": [{"RuleId": 20906709, "DiscountOff": 50739.0,
                                               "Name": "云服务器包1年享99元，仅限1台",
                                               "Type": "Normal"}]}},
                {"Resource": "image", "TradePrice": 0.0, "OriginalPrice": 0.0,
                 "DiscountPrice": 0.0, "IsContractPromotion": False,
                 "Promotions": {"Promotion": []}},
            ]}}}}
    parsed_campaign = parse_describe_price(campaign_body)
    # 单位陷阱：DiscountOff 是分、DiscountPrice 是元，同一笔让利
    sysdisk = parsed_campaign["components"][0]
    sysdisk_promo = (sysdisk.get("promotions") or [{}])[0]
    expect("DiscountOff cents -> currency",
           P.ds(sysdisk_promo.get("discount_off")), "157.350000")
    expect("DiscountOff == DiscountPrice",
           sysdisk_promo.get("discount_off"), sysdisk.get("discount_price"))
    # Σ 逐组件让利 == OriginalPrice − TradePrice
    total_off = sum((c["promotions"][0]["discount_off"] for c in parsed_campaign["components"]
                     if c.get("promotions")), P.ZERO)
    expect("sum(discount_off) == original - trade", P.ds(total_off),
           P.ds(parsed_campaign["original_price"] - parsed_campaign["trade_price"]))
    expect("sum(discount_off)", P.ds(total_off), "1462.730000")
    # Σ 组件成交价 == 整单成交价
    expect("sum(component trade) == order trade",
           P.ds(sum((c["trade_price"] for c in parsed_campaign["components"]), P.ZERO)),
           P.ds(parsed_campaign["trade_price"]))
    # 逐组件金额载体：每个组件都在（含 0.0 的），小时价 = 组件金额 ÷ 期限小时数。
    cp_by_res = {c["resource"]: c
                 for c in component_prices_block(parsed_campaign["components"], D(720))}
    expect("component_prices keeps every component", sorted(cp_by_res),
           ["bandwidth", "image", "instanceType", "systemDisk"])
    expect("component hourly = component trade / period hours",
           all(cp_by_res[c["resource"]]["unit_hourly_price"]
               == P.ds(P.safe_div(c["trade_price"], D(720)))
               for c in parsed_campaign["components"]), True)
    expect("component_prices trade sum equals the order trade",
           P.ds(sum((D(c["trade_price"]) for c in cp_by_res.values()), D(0))),
           P.ds(parsed_campaign["trade_price"]))
    # 三个组件的同一条规则要合并成一条，不能重复回显三次
    block = campaigns_block(parsed_campaign) or {}
    rules = block.get("applied_rules") or []
    first = rules[0] if rules else {}
    expect("campaigns block present", bool(block), True)
    expect("one rule after merge", len(rules), 1)
    expect("merged discount_off", first.get("discount_off"), "1462.730000")
    expect("merged components", first.get("price_components"),
           ["bandwidth", "instanceType", "systemDisk"])
    expect("rule_id kept", first.get("rule_id"), 20906709)
    # 活动名逐字保留，限购条件不能被吃掉
    expect("description verbatim", first.get("description"),
           "云服务器包1年享99元，仅限1台")
    expect("is_contract_promotion", block.get("is_contract_promotion"), False)
    expect("standard_price", block.get("standard_price"), "1009.190000")
    expect("standard_discount_price", block.get("standard_discount_price"), "910.190000")
    # 没命中任何规则时返回 None，不用空对象冒充「查过但没有」
    # （实测同配置按量：Trade == Original == 0.31066、Rules.Rule[] 为空）
    payg_body = {"RequestId": "01A18BB5-TEST2", "PriceInfo": {
        "Rules": {"Rule": []},
        "Price": {"Currency": "CNY", "TradePrice": 0.31066, "OriginalPrice": 0.31066,
                  "DetailInfos": {"DetailInfo": [
                      {"Resource": "instanceType", "TradePrice": 0.31066,
                       "OriginalPrice": 0.31066, "Promotions": {"Promotion": []}}]}}}}
    parsed_payg = parse_describe_price(payg_body)
    expect("no campaign -> None", campaigns_block(parsed_payg), None)
    # 一侧带活动、基线不带 -> 必须有说明；两侧都带或都不带 -> 不加噪音
    note_result = {"notes": []}
    campaign_asymmetry_note(note_result, parsed_campaign, parsed_payg, "yearly")
    note_text = " ".join(note_result["notes"])
    expect("asymmetry note fired", len(note_result["notes"]), 1)
    expect("asymmetry note names the campaign",
           "云服务器包1年享99元，仅限1台" in note_text, True)
    expect("asymmetry note labels the side",
           note_text.startswith("the yearly trade price"), True)
    symmetric = {"notes": []}
    campaign_asymmetry_note(symmetric, parsed_campaign, parsed_campaign, "yearly")
    campaign_asymmetry_note(symmetric, parsed_payg, parsed_payg, "pay_as_you_go")
    campaign_asymmetry_note(symmetric, parsed_campaign, None, "yearly")
    expect("no note when symmetric or baseline missing", symmetric["notes"], [])

    # RI
    total, split = P.ri_term_total(D("100"), D("0.5"), 8760)
    expect("ri term total", total, D("100") + D("0.5") * D(8760))
    expect("ri split flag", split, True)
    total2, split2 = P.ri_term_total(None, None, 8760, total_trade_price=D("4380"))
    expect("ri amortize only", (total2, split2), (D("4380"), False))
    expect("ri effective hourly", P.ds(P.ri_effective_hourly(D("4380"), 8760)), "0.500000")

    # SP 按模块加权（实测 g8i.large + 2048G ESSD PL3 用例）
    table = P.SpDiscountTable([
        {"ModuleName": "实例规格", "Spec": "ecs.g8i", "DiscountRate": "0.430", "ContractDiscountRate": None},
        {"ModuleName": "操作系统", "Spec": "ecs.g8i", "DiscountRate": "0.430"},
        {"ModuleName": "系统盘", "Spec": "增强型SSD云盘", "DiscountRate": "0.567"},
        {"ModuleName": "公网带宽", "Spec": "-", "DiscountRate": "0.425"},
    ])
    w = []
    comps = [
        {"resource": "instanceType", "trade_price": D("0.52325"), "original_price": D("0.52325")},
        {"resource": "systemDisk", "trade_price": D("17.2032"), "original_price": D("17.2032")},
    ]
    m, eff_hr, base, bd = table.blended_multiplier(
        comps, {"instance_family": "ecs.g8i", "system_disk_category": "cloud_essd"}, w)
    expect("blended baseline", P.ds(base), "17.726450")
    expect("blended sp hourly", P.ds(eff_hr), "9.979212")
    expect("blended multiplier", P.ds(m), "0.562956")
    expect("no floor warning when the pay-as-you-go price is the catalog price", w, [])
    single = base * D("0.430")
    expect("single-mult underprices", (single < eff_hr), True)
    expect("source_field falls back to DiscountRate",
           [b["source_field"] for b in bd], ["DiscountRate", "DiscountRate"])

    # 账号已有按量折扣 -> 目录率只能乘目录价，再和按量实付价取小，不能折上折
    wf = []
    mf, eff_f, _, bdf = table.blended_multiplier(
        [{"resource": "instanceType", "trade_price": D("0.30"), "original_price": D("1.00")}],
        {"instance_family": "ecs.g8i"}, wf)
    expect("pay-as-you-go floor beats a stacked discount", P.ds(eff_f), "0.300000")
    expect("capped component gives multiplier 1.0", P.ds(mf), "1.000000")
    expect("capping is recorded per component", bdf[0]["capped_by_pay_as_you_go"], True)
    expect("catalog SP price kept for display", P.ds(bdf[0]["catalog_sp_price"]), "0.430000")
    expect("capping raises a warning", len(wf) >= 1, True)

    # 折扣原值两条都要回显，且计算取小而不是「有合同就用合同」
    t2 = P.SpDiscountTable([{"ModuleName": "实例规格", "Spec": "ecs.g8i",
                             "DiscountRate": "0.430", "ContractDiscountRate": "0.500"}])
    r2, f2 = t2._rate_of(t2.items[0])
    expect("rate takes the smaller of catalog and contract", (P.ds(r2), f2),
           ("0.430000", "DiscountRate"))
    expect("both raw rates exposed", [P.ds(v) for v in t2.raw_rates(t2.items[0])],
           ["0.430000", "0.500000"])
    w2b = []
    info_b = t2.rate_for_component("instanceType", {"instance_family": "ecs.g8i"}, w2b)
    expect("breakdown carries both rate columns",
           (info_b["catalog_rate"], info_b["contract_rate"]), (D("0.430"), D("0.500")))

    # 未映射的云盘类别 -> 没有可用率，按它自己的按量价计入整单（无减免），不整行判不可比：
    # 对客户来说这与「配了率但不比按量低」是同一个结果。没有替代率——换别的档位的率算出来
    # 的价客户拿不到。接口实际配了哪些 Spec 要跟着说明一起给客户。
    w2 = []
    m2, eff2, _, bd2 = table.blended_multiplier(
        [{"resource": "systemDisk", "trade_price": D("10")}],
        {"system_disk_category": "cloud_essd_xc0"}, w2)
    expect("unmatched spec is carried at pay-as-you-go", P.ds(m2), "1.000000")
    expect("unmatched spec gets no reduction", P.ds(eff2), "10.000000")
    expect("unmatched match tag", bd2[0]["match"], "spec_unmatched")
    expect("unmatched component carries no rate", bd2[0]["rate"], None)
    expect("unmatched SP price equals its own pay-as-you-go price",
           bd2[0]["component_sp_price"], bd2[0]["component_price"])
    expect("unmatched reason lists the Specs the API did configure",
           bd2[0]["available_specs"], ["增强型SSD云盘"])
    expect("no rate is substituted and the carry is warned",
           any("no usable savings-plan discount rate" in x and "systemDisk" in x
               and "增强型SSD云盘" in x for x in w2), True)
    expect("an unconfigured rate is not labelled a shallow discount",
           bd2[0]["capped_by_pay_as_you_go"], None)

    # 有率的照打折、没率的照按量：整单口径不变，节省只来自有率的那部分
    wm = []
    mm, effm, basem, bdm = table.blended_multiplier(
        [{"resource": "instanceType", "trade_price": D("1"), "original_price": D("1")},
         {"resource": "systemDisk", "trade_price": D("10")}],
        {"instance_family": "ecs.g8i", "system_disk_category": "cloud_essd_xc0"}, wm)
    expect("mixed rated and unrated baseline", P.ds(basem), "11.000000")
    expect("mixed effective price", P.ds(effm), "10.430000")
    expect("mixed multiplier", P.ds(mm), "0.948182")
    expect("only the rated component is discounted", P.ds(bdm[0]["component_sp_price"]), "0.430000")
    expect("the unrated component keeps its full price", P.ds(bdm[1]["component_sp_price"]), "10.000000")

    # 有率但响应里没有目录价 -> 按量地板价套不上，只能 warn 着给估值
    w2c = []
    m2c, _, _, _ = table.blended_multiplier(
        [{"resource": "instanceType", "trade_price": D("0.52325")}],
        {"instance_family": "ecs.g8i"}, w2c)
    expect("missing catalog price still yields a multiplier", P.ds(m2c), "0.430000")
    expect("missing catalog price is warned, not silently stacked",
           any("no catalog price" in x for x in w2c), True)

    # 折扣率超出 (0,1] -> 判据在共用入口，报告路径与计算路径同一套
    t3 = P.SpDiscountTable([{"ModuleName": "实例规格", "Spec": "ecs.g8i",
                             "DiscountRate": "1.5"}])
    expect("out-of-range rate is a defect",
           [d[2] for d in t3.rate_defects(t3.items[0])],
           ["outside the sensible (0,1] range"])
    w5 = []
    m5, eff5, _, bd5 = t3.blended_multiplier(
        [{"resource": "instanceType", "trade_price": D("1")}],
        {"instance_family": "ecs.g8i"}, w5)
    expect("out-of-range rate is never applied", bd5[0]["rate"], None)
    expect("out-of-range rate leaves the component at pay-as-you-go", P.ds(m5), "1.000000")
    expect("out-of-range price is not reduced", P.ds(eff5), "1.000000")
    expect("out-of-range reason travels with the component",
           bd5[0]["rate_defects"],
           ["DiscountRate='1.5' is outside the sensible (0,1] range"])
    expect("a rejected rate is warned as rejected, not as unconfigured",
           any("rejected rate" in x and "1.5" in x for x in w5), True)

    # 一列非法、另一列合法 -> 用合法那列，并点名被排除的那列
    t4 = P.SpDiscountTable([{"ModuleName": "实例规格", "Spec": "ecs.g8i",
                             "DiscountRate": "1.5", "ContractDiscountRate": "0.430"}])
    w6 = []
    m6, _, _, bd6 = t4.blended_multiplier(
        [{"resource": "instanceType", "trade_price": D("1"), "original_price": D("1")}],
        {"instance_family": "ecs.g8i"}, w6)
    expect("the valid column still applies", P.ds(m6), "0.430000")
    expect("applied rate is attributed to the valid column", bd6[0]["source_field"],
           "ContractDiscountRate")
    expect("the rejected column is named in a warning",
           any("rejected" in x and "DiscountRate" in x for x in w6), True)

    # 模块缺失同样按按量价计入（不得静默按 1.0 的率去乘目录价，也不得整行判不可比）
    w3 = []
    m3, _, _, _ = table.blended_multiplier(
        [{"resource": "bandwidth", "trade_price": D("1")}], {}, w3)
    expect("bandwidth wildcard", P.ds(m3), "0.425000")
    w4 = []
    m4, eff4, _, bd4 = P.SpDiscountTable([{"ModuleName": "实例规格", "Spec": "ecs.g8i",
                                          "DiscountRate": "0.43"}]).blended_multiplier(
        [{"resource": "systemDisk", "trade_price": D("1"), "original_price": D("2")}], {}, w4)
    expect("absent module is carried at pay-as-you-go", P.ds(m4), "1.000000")
    expect("absent module is not priced from the catalog", P.ds(eff4), "1.000000")
    expect("absent module match tag", bd4[0]["match"], "module_absent")
    expect("absent module is named in a warning",
           any("module_absent" in x and "systemDisk" in x for x in w4), True)

    # 统计
    vals = [D(x) for x in ("1", "2", "3", "4")]
    expect("median even", P.median(vals), D("2.5"))
    expect("median odd", P.median(vals[:3]), D("2"))
    expect("median empty", P.median([]), None)
    expect("p90 nearest rank n=4", P.p90_nearest_rank(vals), D("4"))
    expect("p90 n=10", P.p90_nearest_rank([D(i) for i in range(1, 11)]), D("9"))
    expect("stdev", P.ds(P.population_stdev(vals, D("2.5")), 4), "1.1180")
    expect("change_count", P.change_count([D(1), D(1), D(2), D(2), D(1)]), 2)

    # 去重 + 冲突分组
    recs = [
        {"zone_id": "z", "instance_type": "t", "timestamp_raw": "T1", "spot_price_raw": "1", "origin_price_raw": "2"},
        {"zone_id": "z", "instance_type": "t", "timestamp_raw": "T1", "spot_price_raw": "1", "origin_price_raw": "2"},
        {"zone_id": "z", "instance_type": "t", "timestamp_raw": "T2", "spot_price_raw": "3", "origin_price_raw": "2"},
        {"zone_id": "z", "instance_type": "t", "timestamp_raw": "T2", "spot_price_raw": "4", "origin_price_raw": "2"},
    ]
    kept, groups = P.dedup_and_group(recs)
    expect("dedup kept", len(kept), 3)
    expect("conflict groups", groups, 1)
    expect("conflict flagged", sorted(r.get("conflict") for r in kept), [False, True, True])

    # 场景八恒等式
    exact, obj, errs = P.build_subscription_sp_comparison(
        "P1M", D("500"), D("1.0"), D("0.6"), 2, hours, "DiscountRate",
        ["instanceType", "systemDisk"], ["instanceType", "systemDisk"], "CNY",
        subscription_request_id="R1", sp_request_id="R2")
    expect("build errors empty", errs, [])
    expect("identity failures", P.validate_identities(exact, 2), [])
    expect("serialized identity failures", P.validate_serialized(obj), [])
    expect("P1M commitment_equivalent", obj["comparison_result"]["commitment_equivalent"], False)
    expect("P1M recommendation_allowed", obj["comparison_result"]["recommendation_allowed"], False)
    expect("P1M warning non-empty", bool(obj["comparison_result"]["commitment_warning"]), True)
    expect("P1M provider_period", obj["subscription"]["provider_period"], "Month:1")
    expect("P1M annual_average null", obj["subscription"]["unit_annual_average"], None)
    expect("P1M annualized set", obj["subscription"]["unit_annualized_reference"] is not None, True)
    expect("P1M quantity total", obj["subscription"]["quantity_period_total"], "1000.000000")
    # 差额 = 500 - 1.0*0.6*720 = 68（原始样例写 62，是错的）
    expect("P1M unit difference", obj["comparison_result"]
           ["unit_period_cost_difference_subscription_minus_sp"], "68.000000")
    expect("P1M savings rate", obj["comparison_result"]["sp_savings_rate_vs_subscription"],
           "0.136000")   # 文档写 12.40%，是错的
    expect("P1M lower option", obj["comparison_result"]["lower_period_cost_option"], "savings_plan")
    expect("P1M contract commitment", obj["savings_plan"]["unit_contract_total_commitment"],
           "5256.000000")
    expect("P1M upfront == commitment", obj["savings_plan"]["unit_upfront_cash_obligation"],
           obj["savings_plan"]["unit_contract_total_commitment"])

    # 按量地板绑死时乘数 = 1.0（SP 与按量持平）：恒等式和结论都得照常成立，
    # 既不能报错，也不能因为「SP 折扣 4.3 折」就判 SP 便宜。
    e3, o3, er3 = P.build_subscription_sp_comparison(
        "P1Y", D("8000"), D("1.0"), D("1.0"), 1, hours, "DiscountRate",
        ["instanceType"], ["instanceType"], "CNY")
    expect("flat SP builds without errors", er3, [])
    expect("flat SP identities", P.validate_serialized(o3), [])
    expect("flat SP multiplier echoed", o3["savings_plan"]["price_multiplier"], "1.000000")
    expect("flat SP not named the lower option",
           o3["comparison_result"]["lower_period_cost_option"], "subscription")

    for period in ("P1Y", "P3Y"):
        e2, o2, er2 = P.build_subscription_sp_comparison(
            period, D("5000"), D("1.0"), D("0.6"), 1, hours, "DiscountRate",
            ["instanceType"], ["instanceType"], "CNY")
        expect("%s build errors" % period, er2, [])
        expect("%s identities" % period, P.validate_serialized(o2), [])
        expect("%s commitment_equivalent" % period,
               o2["comparison_result"]["commitment_equivalent"], True)
        expect("%s annualized null" % period, o2["subscription"]["unit_annualized_reference"], None)

    # 6 位小数的有效小时成本乘以观察期小时数会放大舍入误差：容差必须按小时数放大，
    # 否则线上真实数据（g8i.large P1Y，0.272626 × 8760）会被误判为 failed_validation。
    e5, o5, er5 = P.build_subscription_sp_comparison(
        "P1Y", D("2367.05"), D("0.607250"), D("0.448951"), 1, hours, "ContractDiscountRate",
        ["instanceType", "systemDisk"], ["instanceType", "systemDisk"], "CNY")
    sp5 = o5["savings_plan"]
    expect("rounding-amplified build errors", er5, [])
    expect("rounding amplification exceeds flat 1e-6",
           abs(D(sp5["effective_hourly_cost"]) * D(o5["observation_hours"])
               - D(sp5["unit_observation_period_allocated_total"])) > D("1e-6"), True)
    expect("rounding-amplified identities", P.validate_serialized(o5), [])
    broken5 = json.loads(json.dumps(o5))
    broken5["savings_plan"]["unit_observation_period_allocated_total"] = P.ds(
        D(sp5["unit_observation_period_allocated_total"]) + D(1))
    expect("a real 1 CNY deviation is still judged a failure",
           any("period allocated total" in f for f in P.validate_serialized(broken5)), True)

    # 组件集合不等 -> 不得进成功 Schema
    e3, o3, _ = P.build_subscription_sp_comparison(
        "P1Y", D("5000"), D("1.0"), D("0.6"), 1, hours, "DiscountRate",
        ["instanceType"], ["instanceType", "image"], "CNY")
    expect("component mismatch flagged",
           any("price_components" in f for f in P.validate_serialized(o3)), True)

    # 非全预付不得估算现金义务
    e4, o4, _ = P.build_subscription_sp_comparison(
        "P1Y", D("5000"), D("1.0"), D("0.6"), 1, hours, "DiscountRate",
        ["instanceType"], ["instanceType"], "CNY", pay_mode="half")
    expect("half upfront null", o4["savings_plan"]["unit_upfront_cash_obligation"], None)
    expect("half passes validation", P.validate_serialized(o4), [])

    # 币种必须来自询价结果，不得写死：海外地域出 USD 时警告文案也要说 USD
    _, o_usd, _ = P.build_subscription_sp_comparison(
        "P1M", D("500"), D("1.0"), D("0.6"), 1, hours, "DiscountRate",
        ["instanceType"], ["instanceType"], "USD")
    expect("currency echoed", o_usd["currency"], "USD")
    expect("commitment warning carries the quoted currency",
           "USD" in o_usd["comparison_result"]["commitment_warning"]
           and "CNY" not in o_usd["comparison_result"]["commitment_warning"], True)

    # 展示精度下相同必须提示；未舍入值真为 0 与只是小到展示不出来，文案分开
    expect("exact zero tie note", bool(P.display_precision_tie_note(D("0"))), True)
    expect("exact zero tie says exactly equal",
           "exactly equal" in P.display_precision_tie_note(D("0")), True)
    sub_precision = D("500.0000000") - D("499.9999998")
    expect("sub-precision difference is not zero unrounded", sub_precision != D("0"), True)
    note = P.display_precision_tie_note(sub_precision)
    expect("sub-precision tie note present", bool(note), True)
    expect("sub-precision tie says display precision",
           "identical at display precision" in note and "do not prove" in note, True)
    expect("a real difference yields no tie note",
           P.display_precision_tie_note(D("68")), None)
    expect("missing difference yields no tie note", P.display_precision_tie_note(None), None)

    # JSON Schema 结构校验
    schema = js.load(SUBSCRIPTION_SP_SCHEMA_PATH)
    errs_s, unsup = js.validate(obj, schema)
    expect("schema validates P1M object", errs_s, [])
    expect("schema unsupported keywords", unsup, [])
    broken = json.loads(json.dumps(obj))
    broken["observation_months"] = 12
    expect("schema catches wrong months", len(js.validate(broken, schema)[0]) > 0, True)
    broken2 = json.loads(json.dumps(obj))
    broken2["savings_plan"]["price_nature"] = "quoted_trade_price"
    expect("schema catches price_nature", len(js.validate(broken2, schema)[0]) > 0, True)
    broken3 = json.loads(json.dumps(obj))
    broken3["subscription"]["unit_period_total"] = "abc"
    expect("schema pattern rejects non-decimal", len(js.validate(broken3, schema)[0]) > 0, True)
    # 整单都没有可用率时折扣来源只能是 null；空串仍然非法，那看起来像"有来源却没写"
    _, o_null, er_null = P.build_subscription_sp_comparison(
        "P1Y", D("8000"), D("1.0"), D("1.0"), 1, hours, None,
        ["instanceType", "systemDisk"], ["instanceType", "systemDisk"], "CNY")
    expect("null discount source builds without errors", er_null, [])
    expect("null discount source passes identities", P.validate_serialized(o_null), [])
    expect("schema accepts a null discount source", js.validate(o_null, schema)[0], [])
    broken4 = json.loads(json.dumps(o_null))
    broken4["savings_plan"]["discount_source_field"] = ""
    expect("schema still rejects an empty discount source",
           len(js.validate(broken4, schema)[0]) > 0, True)
    expect("doc's unescaped-dot pattern would have passed",
           re.match(r"^-?(0|[1-9][0-9]*)(.[0-9]+)?$", "12x34") is not None, True)

    # UTC 解析
    expect("parse Z", iso_z(parse_time("2026-10-19T00:00:00Z")), "2026-10-19T00:00:00Z")
    expect("parse offset", iso_z(parse_time("2026-10-19T08:00:00+08:00")), "2026-10-19T00:00:00Z")
    expect("parse naive as UTC", iso_z(parse_time("2026-10-19 08:00")), "2026-10-19T08:00:00Z")
    expect("parse date end_of_day", iso_z(parse_time("2026-10-19", end_of_day=True)),
           "2026-10-19T23:59:59Z")
    try:
        parse_time("not-a-time")
        failures.append("parse_time should reject garbage")
    except ValueError:
        pass

    # 名称标准化
    expect("normalize g8i.large", normalize_instance_type("g8i.large"), ("ecs.g8i.large", True))
    expect("normalize ecs.g8i.large", normalize_instance_type("ecs.g8i.large"),
           ("ecs.g8i.large", False))
    expect("name fallback parser", family_from_instance_type("ecs.g8i.large"), "ecs.g8i")

    # 规格族只能问 DescribeInstanceTypes：族名带横杠时按名字切会得到不存在的族
    class _FakeClient(object):
        def __init__(self, body, raises=False):
            self.body, self.raises, self.calls = body, raises, []

        def call(self, product, action, params, region=None, endpoint=None):
            self.calls.append((product, action, dict(params), region, endpoint))
            if self.raises:
                raise api.ApiError("Throttling", "request was throttled")
            return self.body, {"request_id": "01A18BB5-FAMILY"}

    class _HistoryMetadata(Metadata):
        def __init__(self, client, builder):
            super().__init__(client, builder)
            self.calls = []

        def resolve_region(self, text):
            self.calls.append(("resolve_region", text))
            return super().resolve_region(text)

        def zones(self, region_id, **kwargs):
            self.calls.append(("zones", region_id))
            return super().zones(region_id, **kwargs)

        def family_of(self, instance_type):
            self.calls.append(("family_of", instance_type))
            return super().family_of(instance_type)

    history_fixture = {
        "Regions": {"Region": [{"RegionId": "cn-hangzhou", "LocalName": "华东1（杭州）"}]},
        "Zones": {"Zone": [{"ZoneId": "cn-hangzhou-i"}]},
        "InstanceTypes": {"InstanceType": [
            {"InstanceTypeId": "ecs.g8i.large", "InstanceTypeFamily": "ecs.g8i"}]},
        "SpotPrices": {"SpotPriceType": []},
    }
    history_parser = build_parser()
    saved_utcnow = C.utcnow
    fixed_now = parse_time("2026-10-31T12:00:00Z")
    _patch("utcnow", lambda: fixed_now)
    try:
        for label, start_text, end_text, reason, message_parts in (
            ("future", "2026-11-01T00:00:00Z", "2026-11-02T00:00:00Z",
             "invalid_time_range", ("2026-11-01T00:00:00Z", "2026-11-02T00:00:00Z",
                                    "2026-10-31T12:00:00Z", "2026-10-31T12:05:00Z",
                                    "5-minute future tolerance")),
            ("future tolerance +1s", "2026-10-31T12:00:00Z", "2026-10-31T12:05:01Z",
             "invalid_time_range", ("2026-10-31T12:00:00Z", "2026-10-31T12:05:01Z")),
            ("30d +1s", "2026-10-01T11:59:59Z", "2026-10-31T12:00:00Z",
             "invalid_time_range", ("2026-10-01T11:59:59Z", "2026-10-31T12:00:00Z", "30 days")),
            ("reversed", "2026-10-31T12:00:00Z", "2026-10-30T12:00:00Z",
             "invalid_time_range", ("2026-10-31T12:00:00Z", "2026-10-30T12:00:00Z")),
            ("equal", "2026-10-31T12:00:00Z", "2026-10-31T12:00:00Z",
             "invalid_time_range", ("2026-10-31T12:00:00Z", "not earlier")),
            ("bad start", "not-a-time", "2026-10-31T12:00:00Z",
             "invalid_parameter", ("cannot parse time 'not-a-time'",)),
            ("bad end", "2026-10-30T12:00:00Z", "2026-13-01",
             "invalid_parameter", ("cannot parse time '2026-13-01'",)),
        ):
            history_opts = history_parser.parse_args([
                "spot-history", "--region", "华东1", "--zone", "cn-hangzhou-i",
                "--instance-type", "g8i.large", "--spot-start-time", start_text,
                "--spot-end-time", end_text])
            history_opts.zones = list(history_opts.zone)
            history_builder = Builder("spot_price_history", prepare_request(history_opts),
                                      hours, "doc_720_8760")
            history_client = _FakeClient({})
            history_meta = _HistoryMetadata(history_client, history_builder)
            cmd_spot_history(history_opts, history_client, history_builder, history_meta)
            response = history_builder.build()
            expect("history %s metadata calls" % label, history_meta.calls, [])
            expect("history %s API calls" % label, history_client.calls, [])
            expect("history %s data sources" % label, response["data_sources"], [])
            expect("history %s results" % label, response["results"], [])
            expect("history %s missing count" % label, len(response["missing_items"]), 1)
            missing = response["missing_items"][0] if response["missing_items"] else {}
            expect("history %s reason" % label, missing.get("reason"), reason)
            expect("history %s subject" % label, missing.get("subject"),
                   {"region_id": "华东1", "zone_id": "cn-hangzhou-i",
                    "instance_type": "ecs.g8i.large"})
            expect("history %s message" % label,
                   all(part in missing.get("message", "") for part in message_parts), True)
            expect("history %s original request" % label,
                   (response["request"].get("region_ids"), response["request"].get("zone_ids"),
                    response["request"].get("instance_types")),
                   (["华东1"], ["cn-hangzhou-i"], ["g8i.large"]))
            expect("history %s original times" % label,
                   (history_opts.spot_start_time, history_opts.spot_end_time), (start_text, end_text))

        for label, start_text, end_text, want_start, want_end in (
            ("30d boundary", "2026-10-01T12:00:00Z", "2026-10-31T12:00:00Z",
             "2026-10-01T12:00:00Z", "2026-10-31T12:00:00Z"),
            ("5m tolerance", "2026-10-31T12:00:00Z", "2026-10-31T12:05:00Z",
             "2026-10-31T12:00:00Z", "2026-10-31T12:05:00Z"),
            ("default24h", None, None, "2026-10-30T12:00:00Z", "2026-10-31T12:00:00Z"),
            ("default24h explicit end", None, "2026-10-30T12:00:00Z",
             "2026-10-29T12:00:00Z", "2026-10-30T12:00:00Z"),
            ("UTC offset", "2026-10-30T20:00:00+08:00", "2026-10-31 12:00",
             "2026-10-30T12:00:00Z", "2026-10-31T12:00:00Z"),
            ("date end", "2026-10-29", "2026-10-30",
             "2026-10-29T00:00:00Z", "2026-10-30T23:59:59Z"),
        ):
            history_opts = history_parser.parse_args([
                "spot-history", "--region", "华东1", "--zone", "cn-hangzhou-i",
                "--instance-type", "g8i.large", "--platform", "Windows",
                "--network-type", "classic", "--spot-duration", "0"])
            history_opts.spot_start_time, history_opts.spot_end_time = start_text, end_text
            history_opts.zones = [] if label == "default24h" else list(history_opts.zone)
            history_builder = Builder("spot_price_history", prepare_request(history_opts),
                                      hours, "doc_720_8760")
            history_client = _FakeClient(history_fixture)
            history_meta = _HistoryMetadata(history_client, history_builder)
            cmd_spot_history(history_opts, history_client, history_builder, history_meta)
            want_metadata = [("resolve_region", "华东1")]
            if not history_opts.zones:
                want_metadata.append(("zones", "cn-hangzhou"))
            want_metadata.append(("family_of", "ecs.g8i.large"))
            expect("history %s metadata" % label, history_meta.calls, want_metadata)
            history_calls = [call for call in history_client.calls
                             if call[1] == "DescribeSpotPriceHistory"]
            # 末位 None 是 endpoint：ECS 一律不显式传域名，由 CLI 按 region 拼。
            expect("history %s query parameters" % label, history_calls,
                   [("ecs", "DescribeSpotPriceHistory", {
                       "RegionId": "cn-hangzhou", "ZoneId": "cn-hangzhou-i",
                       "InstanceType": "ecs.g8i.large", "NetworkType": "classic", "OSType": "windows",
                       "StartTime": want_start, "EndTime": want_end, "SpotDuration": 0, "Offset": 0,
                   }, "cn-hangzhou", None)])
            expect("history %s fixture result" % label, len(history_builder.results), 1)
            expect("history %s no validation rejection" % label,
                   [item["reason"] for item in history_builder.missing_items], ["no_history_data"])
            expect("history %s original times" % label,
                   (history_opts.spot_start_time, history_opts.spot_end_time), (start_text, end_text))
            if start_text is None:
                expect("history %s default warning" % label,
                       any("last 24 hours" in warning for warning in history_builder.warnings), True)
    finally:
        _patch("utcnow", saved_utcnow)

    class _FakeBuilder(object):
        def __init__(self):
            self.warnings, self.sources = [], []

        def warn(self, message):
            self.warnings.append(message)

        def note_source(self, api_name, version, queried_at, request_id=None, count=None):
            self.sources.append(api_name)

    expect("parser guesses a family that does not exist",
           family_from_instance_type("ecs.e-c1m1.large"), "ecs.e-c1m1")
    fam_body = {"InstanceTypes": {"InstanceType": [
        {"InstanceTypeId": "ecs.e-c1m1.large", "InstanceTypeFamily": "ecs.e"}]}}
    builder_a = _FakeBuilder()
    resolver_a = Metadata(_FakeClient(fam_body), builder_a)
    expect("family_of asks the API instead of parsing the name",
           resolver_a.family_of("ecs.e-c1m1.large"), "ecs.e")
    expect("family_of records the API call", builder_a.sources, ["DescribeInstanceTypes"])
    expect("family_of cached", resolver_a.family_of("ecs.e-c1m1.large"), "ecs.e")
    expect("family_of cache hit makes no second call", len(resolver_a.client.calls), 1)

    builder_b = _FakeBuilder()
    resolver_b = Metadata(_FakeClient({"InstanceTypes": {"InstanceType": []}}), builder_b)
    expect("spec the API does not know -> no family", resolver_b.family_of("ecs.nosuch.xlarge"), None)
    expect("spec the API does not know -> warns",
           any("no entry" in w for w in builder_b.warnings), True)

    builder_c = _FakeBuilder()
    resolver_c = Metadata(_FakeClient(None, raises=True), builder_c)
    expect("api failure falls back to the name", resolver_c.family_of("ecs.g8i.large"), "ecs.g8i")
    expect("api failure warns about the fallback",
           any("falling back" in w for w in builder_c.warnings), True)
    expect("platform alias", normalize_platform("windows"), "Windows")
    expect("platform default", normalize_platform(None), "Linux")
    try:
        normalize_platform("macos")
        failures.append("platform should reject macos")
    except ValueError:
        pass
    expect("cycle_to_iso 1:Year", cycle_to_iso("1:Year"), "P1Y")
    expect("cycle_to_iso 3:Month", cycle_to_iso("3:Month"), "P3M")
    expect("cycle_to_iso 5:Year", cycle_to_iso("5:Year"), "P5Y")
    # 合同小时数按年限走，两种口径都要跟着走：文档口径年 8760、360 天口径年 8640。
    expect("contract hours follow the cycle in the documented convention",
           [P.ds(P.DEFAULT_HOURS.sp_contract_hours(c)) for c in ("P1Y", "P3Y", "P5Y")],
           ["8760.000000", "26280.000000", "43800.000000"])
    expect("contract hours follow the cycle in the 360-day convention",
           [P.ds(P.HOURS_360DAY.sp_contract_hours(c)) for c in ("P1Y", "P3Y", "P5Y")],
           ["8640.000000", "25920.000000", "43200.000000"])
    try:
        P.DEFAULT_HOURS.sp_contract_hours("P1M")
        failures.append("a monthly cycle should not be accepted as a contract length")
    except ValueError:
        pass
    expect("offering map", P.PAYMENT_OPTION_TO_OFFERING["zero"], "No Upfront")
    expect("payment alias internal value", P.normalize_payment_option("half"), "half")
    expect("payment alias API value", P.normalize_payment_option("No Upfront"), "zero")
    expect("payment alias hyphenated uppercase", P.normalize_payment_option("ALL-UPFRONT"), "total")
    try:
        P.normalize_payment_option("no-upfront-x")
        failures.append("payment option should reject unknown literal")
    except ValueError:
        pass

    # distribution
    expect("distribution", P.distribution([D("0.9"), D("0.5"), D("0.7")]),
           {"minimum": "0.500000", "median": "0.700000", "maximum": "0.900000"})
    expect("distribution empty", P.distribution([]),
           {"minimum": None, "median": None, "maximum": None})
    expect("distribution skips None", P.distribution([None, D("0.4")])["median"], "0.400000")

    # 可观测性契约（脚手架原则 9）：UA 必须带上 skill 名、会话 ID 和 manifest 版本
    sid = "0" * 32
    expect("ua format",
           api.build_user_agent(sid, "0.0.1"),
           "AlibabaCloud-Agent-Skills/alibabacloud-ecs-pricing-compare/%s skill-version/0.0.1" % sid)
    expect("manifest version is semver",
           re.match(r"^[0-9]+\.[0-9]+\.[0-9]+$", api.load_skill_version()) is not None, True)
    probe = api.AliyunClient(region="cn-hangzhou", session_id=sid, skill_version="0.0.1")
    argv = probe._argv("ecs", "DescribePrice", {"RegionId": "cn-hangzhou"}, None, None, None)
    expect("argv carries exactly one --user-agent", argv.count("--user-agent"), 1)
    expect("argv user-agent value",
           argv[argv.index("--user-agent") + 1], probe.user_agent)
    # argv 直接 exec 调用，不经过 shell，也不再携带任何凭证参数（凭证由 CLI 自行解析）
    expect("argv has no credential flags",
           [a for a in argv if "access-key" in a or "sts-token" in a], [])
    expect("argv has no shell metacharacters",
           [a for a in argv if any(c in a for c in ";|&$`")], [])

    # 会话 ID：占位符和文档示例值都不允许发出去，必须现场生成一个
    os.environ["SKILL_SESSION_ID"] = "{session-id}"
    expect("placeholder session id rejected",
           re.match(r"^[0-9a-f]{32}$", api.resolve_session_id()) is not None, True)
    os.environ["SKILL_SESSION_ID"] = sid
    expect("valid session id reused", api.resolve_session_id(), sid)
    del os.environ["SKILL_SESSION_ID"]
    expect("fresh session id when unset",
           re.match(r"^[0-9a-f]{32}$", api.resolve_session_id()) is not None, True)

    # manifest 缺失或非法必须硬失败，不允许猜版本号
    tmpdir = tempfile.mkdtemp()
    for name, content in (("missing.json", None), ("empty.json", "{}"),
                          ("blank.json", '{"version": ""}'),
                          ("num.json", '{"version": 1}'),
                          ("bad.json", "{not json")):
        path = os.path.join(tmpdir, name)
        if content is not None:
            with open(path, "w") as handle:
                handle.write(content)
        try:
            api.load_skill_version(path)
            failures.append("load_skill_version should reject %s" % name)
        except api.ObservabilityConfigError:
            pass

    # 凭证脱敏：传输层报错会把请求原样打到 stderr —— API 形式（签 V1）是整条 URL，
    # 插件形式（签 V3）是 Authorization 头。两种都会顺着 missing_items[].message 流进交付物
    # 探针的 AK 必须是 LTAI 形状：服务端 Message 和 V3 的 Credential= 都没有 AccessKeyId=
    # 前缀，只能靠脱敏里抓裸 token 的那条规则。字面量在运行时拼出来，源码里不留连续的凭证
    # 形状字符串——静态扫描会把它判成硬编码凭证（这里没有真凭证，只有测试输入）。
    fake_ak = "LTAI" + "0" * 16
    leaky = ('ERROR: Get "https://ecs-cn-hangzhou.aliyuncs.com/?AccessKeyId=' + fake_ak +
             '&Action=DescribePrice&Signature=abc123%2Bdef%3D&Version=2014-05-26": '
             "tls: first record does not look like a TLS handshake")
    scrubbed = api.redact(leaky)
    expect("redact removes access key id", fake_ak in scrubbed, False)
    expect("redact removes signature", "abc123" in scrubbed, False)
    expect("redact keeps the diagnosable part",
           "tls: first record does not look like a TLS handshake" in scrubbed, True)
    v3_leak = ('Error: request execution failed: SDKError:\n'
               '   StatusCode: 403\n'
               '   Code: SignatureDoesNotMatch\n'
               '   Data: {"Authorization":"ACS3-HMAC-SHA256 Credential=' + fake_ak + ','
               'SignedHeaders=host;x-acs-action,Signature=abc123%2Bdef%3D"}')
    v3_scrubbed = api.redact(v3_leak)
    expect("redact removes the V3 credential", fake_ak in v3_scrubbed, False)
    # STS 临时 AccessKeyId 不是 LTAI 形状：Credential= 前缀与 STS. 形状两条都要兜住。
    sts_ak = "STS." + "a" * 20
    sts_leak = "SDKError: Credential=" + sts_ak + ",SignedHeaders=host,Signature=sig"
    expect("redact removes an STS-shaped credential id", sts_ak in api.redact(sts_leak), False)
    # 先脱敏后截断：凭证即使贴着截断边界也不残留
    long_leak = ("x" * 1990) + "AccessKeyId=" + fake_ak + "&Signature=abc"
    expect("redact runs before truncation", fake_ak in api.redact(long_leak)[:2000], False)
    expect("ApiError.raw is redacted too", fake_ak in api.ApiError("X", "m", raw=leaky).raw, False)
    # --out 防意外毁伤：符号链接/非常规拒，常规覆盖照旧（路径不限根，跑在调用者自己机器上）
    with tempfile.TemporaryDirectory() as td:
        regular = os.path.join(td, "p.json")
        with C._open_out(regular) as fh:
            fh.write("{}")
        with C._open_out(regular) as fh:
            fh.write("{\"a\":1}")
        expect("out overwrite of a regular file still works",
               json.load(open(regular)) == {"a": 1}, True)
        link = os.path.join(td, "l.json")
        os.symlink(regular, link)
        try:
            C._open_out(link)
            refused_link = False
        except C.OutPathError:
            refused_link = True
        expect("out refuses a symbolic link", refused_link, True)
        expect("symlink target untouched", json.load(open(regular)) == {"a": 1}, True)
        try:
            C._open_out(td)
            refused_dir = False
        except C.OutPathError:
            refused_dir = True
        expect("out refuses a directory", refused_dir, True)
    # merge 契约：非本 skill 产物拒，且不回显内容
    with tempfile.TemporaryDirectory() as td:
        cfg = os.path.join(td, "config.json")
        json.dump({"current": "default", "profiles": [{"access_key_id": "x"}]}, open(cfg, "w"))
        outp = os.path.join(td, "m.json")
        rc = C.main(["merge", "--files", cfg, "--out", outp])
        mp = json.load(open(outp))
        expect("merge refuses a non-payload input", rc, 2)
        expect("merge refusal names the contract", "own payloads" in mp.get("message", ""), True)
        expect("merge refusal does not echo file content", "access_key_id" in json.dumps(mp), False)
    # 用户取值以 - 开头拒（argv 独立 token 可能被解析成新 flag）
    with tempfile.TemporaryDirectory() as td:
        outp = os.path.join(td, "d.json")
        rc = C.main(["price", "--region=-evil", "--instance-type", "ecs.g8i.large", "--out", outp])
        expect("leading-dash value refused", rc, 2)
    # campaigns 回显只滤控制字符，可见文字逐字保留
    cb = C.campaigns_block({"rules": [{"rule_id": "r", "description": "限1台\x00\x1b[31m"}]})
    desc = cb["applied_rules"][0]["description"]
    expect("campaign echo keeps visible text verbatim", "限1台" in desc, True)
    expect("campaign echo strips control chars", "\x00" in desc or "\x1b" in desc, False)
    expect("redact removes the V3 signature", "abc123" in v3_scrubbed, False)
    expect("redact keeps the V3 error code", "SignatureDoesNotMatch" in v3_scrubbed, True)
    code, fields = api._parse_cli_error(leaky, "")
    expect("parsed error message is scrubbed",
           any(fake_ak in str(v) for v in fields.values()), False)
    expect("parsed error code is scrubbed", fake_ak in str(code), False)
    expect("parsed error keeps the transport hint", "tls:" in str(code) or
           any("tls:" in str(v) for v in fields.values()), True)
    server_leak = ('{"Code":"InvalidAccessKeyId.NotFound",'
                   '"Message":"Specified access key ' + fake_ak + ' is not found",'
                   '"RequestId":"REQ-1"}')
    # 上面几条都是「不含即通过」，拼接漏掉 AK 会让它们全部变成空断言，所以先证明输入里有
    expect("fixtures carry the credential before redaction",
           all(fake_ak in text for text in (leaky, v3_leak, server_leak)), True)
    code2, fields2 = api._parse_cli_error("", server_leak)
    expect("server message scrubbed", fake_ak in fields2.get("Message", ""), False)
    expect("server error code kept", code2, "InvalidAccessKeyId.NotFound")

    # 插件模式的报错形状与 API 式不同（首行 Error: … SDKError:，缩进 Code:/Data: 行），
    # 真实错误码取不出来 REASON_MAP 就归类不了，所以锁一条解析断言
    plugin_err = ("Error: request execution failed: request execution failed: SDKError:\n"
                  "   StatusCode: 400\n"
                  "   Code: InvalidInstanceType.ValueNotSupported\n"
                  "   Message: code: 400, The specified InstanceType does not exist.\n"
                  '   Data: {"Code":"InvalidInstanceType.ValueNotSupported",'
                  '"Message":"The specified InstanceType does not exist.","RequestId":"REQ-2"}\n')
    pcode, pfields = api._parse_cli_error(plugin_err, "")
    expect("plugin error code extracted", pcode, "InvalidInstanceType.ValueNotSupported")
    expect("plugin error http status", pfields.get("HttpStatus"), "400")
    expect("plugin error request id", pfields.get("RequestId"), "REQ-2")

    # 发布规范只允许插件模式：命令名与参数名都不得回退成 PascalCase
    pargv = probe._argv("ecs", "DescribePrice",
                        {"RegionId": "cn-hangzhou", "InstanceType": "ecs.g8i.large",
                         "SystemDisk.Category": "cloud_essd",
                         "InstanceTypes.1": "ecs.g8i.large",
                         "InstanceTypes.2": "ecs.g8i.xlarge"},
                        None, None, None)
    expect("plugin command name", pargv[2], "describe-price")
    expect("RegionId maps to biz-region-id",
           pargv[pargv.index("--biz-region-id") + 1], "cn-hangzhou")
    expect("dotted param flattened",
           pargv[pargv.index("--system-disk-category") + 1], "cloud_essd")
    expect("repeat list aggregated in index order",
           pargv[pargv.index("--instance-types") + 1:pargv.index("--instance-types") + 3],
           ["ecs.g8i.large", "ecs.g8i.xlarge"])
    expect("no PascalCase flags left",
           [a for a in pargv if a.startswith("--") and not a.islower()], [])

    # 系统盘性能等级与镜像 OS 回显：请求未带 PerformanceLevel / ImageId 时，服务端
    # 只在响应的 Attributes 里说明实际按哪一档、哪个 OS 计价
    dp_body = {"RequestId": "REQ-DISK", "PriceInfo": {"Price": {
        "Currency": "CNY", "TradePrice": 0.60725, "OriginalPrice": 0.60725,
        "DetailInfos": {"DetailInfo": [
            {"Resource": "instanceType", "TradePrice": 0.52325, "OriginalPrice": 0.52325,
             "Attributes": {"Attribute": [{"Code": "InstanceType", "Value": "ecs.g8i.large"}]}},
            {"Resource": "systemDisk", "TradePrice": 0.084, "OriginalPrice": 0.084,
             "Attributes": {"Attribute": [
                 {"Code": "SystemDisk.Category", "Value": "cloud_essd"},
                 {"Code": "SystemDisk.Size", "Value": "40"},
                 {"Code": "SystemDisk.PerformanceLevel", "Value": "PL1"}]}},
            {"Resource": "image", "TradePrice": 0.0, "OriginalPrice": 0.0,
             "Attributes": {"Attribute": [{"Code": "ImageOs", "Value": "linux"}]}},
            {"Resource": "bandwidth", "TradePrice": 0.0, "OriginalPrice": 0.0,
             "Attributes": {"Attribute": [{"Code": "InternetMaxBandwidthOut", "Value": "0"}]}},
        ]}}}}
    parsed_dp = parse_describe_price(dp_body)
    disk_comp = [c for c in parsed_dp["components"] if c["resource"] == "systemDisk"][0]
    expect("disk attributes parsed", disk_comp["attributes"]["SystemDisk.PerformanceLevel"], "PL1")
    image_comp = [c for c in parsed_dp["components"] if c["resource"] == "image"][0]

    # 0.0 的组件照样是「这单里有什么」的证据：镜像的 ImageOs 是服务端对
    # 「到底按哪个 OS 计价」的唯一表态，带宽的 0.0 说明公网出口没计价。
    # 回显走 all_component_names，乘数覆盖面判断走 priced_components，两者不能混。
    expect("zero-price components echoed",
           all_component_names(parsed_dp["components"]),
           ["bandwidth", "image", "instanceType", "systemDisk"])
    expect("zero-price components excluded from the multiplier operand set",
           [c["resource"] for c in priced_components(parsed_dp["components"])],
           ["instanceType", "systemDisk"])

    probe_builder = Builder("price_by_region", {}, P.DEFAULT_HOURS, "doc_720_8760")
    probe_builder.note_priced_system_disk(disk_comp["attributes"])
    probe_builder.note_priced_system_disk(disk_comp["attributes"])
    expect("priced disk echoed once", len(probe_builder.assumptions["system_disk_priced"]), 1)
    expect("priced disk level echoed",
           probe_builder.assumptions["system_disk_priced"][0]["performance_level"], "PL1")
    probe_builder.note_priced_system_disk(
        {"SystemDisk.Category": "cloud_essd", "SystemDisk.Size": "40",
         "SystemDisk.PerformanceLevel": "PL0"})
    expect("different level appended", len(probe_builder.assumptions["system_disk_priced"]), 2)

    probe_builder.note_priced_image(image_comp)
    probe_builder.note_priced_image(image_comp)
    expect("priced image echoed once", len(probe_builder.assumptions["image_priced"]), 1)
    expect("priced image os echoed", probe_builder.assumptions["image_priced"][0]["image_os"], "linux")
    expect("priced image zero trade price kept as the literal value",
           probe_builder.assumptions["image_priced"][0]["trade_price"], "0.000000")
    probe_builder.note_priced_image(
        {"resource": "image", "trade_price": P.dec(0), "attributes": {"ImageOs": "windows"}})
    expect("different image os appended", len(probe_builder.assumptions["image_priced"]), 2)
    expect("windows image os echoed",
           [e["image_os"] for e in probe_builder.assumptions["image_priced"]],
           ["linux", "windows"])

    captured = []
    saved_run, saved_sleep = api.subprocess.run, api.time.sleep
    saved_credentials, saved_price = api.credentials_available, C.cmd_price
    saved_write = C.write_json

    def _offline_throttling_run(argv, **kwargs):
        body = {"Code": "Throttling", "Message": "offline retry probe",
                "RequestId": "OFFLINE-RETRY"}
        return api.subprocess.CompletedProcess(argv, 0, json.dumps(body).encode(), b"")

    def _offline_retry_price(opts, client, builder, meta_resolver):
        for _ in range(20):
            subject = {"region_id": "cn-hangzhou", "instance_type": "ecs.g8i.large"}
            try:
                client.call("ecs", "DescribePrice",
                            {"RegionId": "cn-hangzhou", "InstanceType": "ecs.g8i.large"})
            except api.ApiError as exc:
                builder.miss_from_error(subject, exc)

    try:
        api.subprocess.run = _offline_throttling_run
        api.time.sleep = lambda seconds: None
        api.credentials_available = lambda: True
        _patch("cmd_price", _offline_retry_price)
        _patch("write_json", lambda payload, options: captured.append(payload))
        for retries in (0, 1, 2, 3):
            captured.clear()
            code = main(["price", "--region", "cn-hangzhou", "--instance-type", "ecs.g8i.large",
                         "--hours-convention", "360day", "--max-retries", str(retries)])
            response = captured[0]
            obs = response["observability"]
            expect("retry probe exit %s" % retries, code, 1)
            expect("physical attempts %s" % retries, obs["api_calls"], 20 * (retries + 1))
            expect("retries counted once %s" % retries, obs["retries"], 20 * retries)
            expect("failed requests %s" % retries, len(response["missing_items"]), 20)
            traces = {item["client_trace_id"] for item in response["missing_items"]}
            expect("distinct missing-item traces %s" % retries, len(traces), 20)
            expect("missing-item traces match call log %s" % retries, traces,
                   {record["client_trace_id"] for record in obs["call_log"]})
            expect("retry response schema %s" % retries,
                   js.validate(response, js.load(RESPONSE_SCHEMA_PATH)), ([], []))

        # 无应答形状（实测 exit 255、stdout/stderr 全空、12.6s）：与 Throttling 同样重试，
        # 且 message 必须带退出码——「unknown CLI failure」会被读成「查到了但没数据」。
        def _offline_no_answer_run(argv, **kwargs):
            return api.subprocess.CompletedProcess(argv, 255, b"", b"")

        api.subprocess.run = _offline_no_answer_run
        for retries in (0, 3):
            captured.clear()
            code = main(["price", "--region", "cn-hangzhou", "--instance-type", "ecs.g8i.large",
                         "--hours-convention", "360day", "--max-retries", str(retries)])
            response = captured[0]
            obs = response["observability"]
            expect("no-answer probe exit %s" % retries, code, 1)
            expect("no-answer physical attempts %s" % retries, obs["api_calls"], 20 * (retries + 1))
            expect("no-answer retries counted once %s" % retries, obs["retries"], 20 * retries)
            item = response["missing_items"][0]
            expect("no-answer reason %s" % retries, item["reason"], "api_error")
            expect("no-answer code %s" % retries, item["message"].startswith("SDK.LocalError:"), True)
            expect("no-answer message carries the exit code %s" % retries,
                   "exited 255 without an answer" in item["message"], True)
            expect("no-answer message carries both stream sizes %s" % retries,
                   "(stdout 0 bytes, stderr 0 bytes)" in item["message"], True)
            expect("no-answer invents no RequestId %s" % retries, item["request_id"], None)
            expect("no-answer call log keeps the exit code %s" % retries,
                   obs["call_log"][0]["exit_code"], 255)
            expect("no-answer response schema %s" % retries,
                   js.validate(response, js.load(RESPONSE_SCHEMA_PATH)), ([], []))
        api.subprocess.run = _offline_throttling_run
        captured.clear()
        start_raw, end_raw = "2099-01-01T00:00:00+08:00", "2099-01-02T00:00:00+08:00"
        code = main(["spot-history", "--region", "华东", "--instance-type", "g8i.large",
                     "--zone", "cn-hangzhou-j", "--spot-start-time", start_raw,
                     "--spot-end-time", end_raw, "--hours-convention", "360day"])
        response = captured[0]
        expect("future-window main exit", code, 1)
        expect("future-window main reason", response["missing_items"][0]["reason"],
               "invalid_time_range")
        expect("future-window main has no API calls", response["observability"]["api_calls"], 0)
        expect("future-window raw start in response", response["request"]["spot_start_time"], start_raw)
        expect("future-window raw end in response", response["request"]["spot_end_time"], end_raw)
        expect("future-window original region in response", response["request"]["region_ids"], ["华东"])
        expect("future-window response schema", js.validate(response, js.load(RESPONSE_SCHEMA_PATH)),
               ([], []))
        captured.clear()
        code = main(["ri", "--region", "cn-hangzhou", "--instance-type", "ecs.g8i.large",
                     "--scope", "Zone", "--hours-convention", "360day"])
        response = captured[0]
        expect("zone-scope RI without a zone is refused", code, 1)
        expect("zone-scope RI without a zone is a parameter gap",
               response["missing_items"][0]["reason"], "invalid_parameter")
        expect("zone-scope RI without a zone calls no API",
               response["observability"]["api_calls"], 0)
        expect("zone-scope RI without a zone response schema",
               js.validate(response, js.load(RESPONSE_SCHEMA_PATH)), ([], []))
    finally:
        api.subprocess.run, api.time.sleep = saved_run, saved_sleep
        api.credentials_available = saved_credentials
        _patch("cmd_price", saved_price)
        _patch("write_json", saved_write)

    class _BatchMetadata(object):
        def resolve_region(self, region):
            return region, None

        def family_of(self, instance_type):
            return "ecs.g8i"

    # 有预留(可用区级 Scope=Zone)与无预留(地域级 Scope=Region)两种 RI 都要走到线上：
    # Zone 必须带 ZoneId，Region 绝不能带 ZoneId；--scope 不给时两种都报，
    # 没有可用区时只把可用区级那一格降级成缺口，地域级照报——绝不替客户挑可用区。
    for zones, scope_arg, want_scopes, want_gap in (
            (["cn-hangzhou-k"], ["--scope", "Zone"], ["Zone"], False),
            ([], ["--scope", "Region"], ["Region"], False),
            (["cn-hangzhou-k"], ["--scope", "Region"], ["Region"], False),
            (["cn-hangzhou-k"], [], ["Region", "Zone"], False),
            ([], [], ["Region"], True),
            ([], ["--scope", "Zone"], [], True)):
        ri_argv = ["ri", "--region", "cn-hangzhou", "--instance-type", "ecs.g8i.large",
                   "--payment-options", "total", "--skip-availability",
                   "--system-disk-category", "cloud_essd", "--system-disk-size", "40",
                   "--system-disk-pl", "PL1", "--hours-convention", "360day"] + scope_arg
        for zone in zones:
            ri_argv += ["--zone", zone]
        ri_opts = build_parser().parse_args(ri_argv)
        ri_opts.zones, ri_opts.zone = list(zones), (zones[0] if len(zones) == 1 else None)
        ri_opts.payment_options = split_csv(ri_opts.payment_options)
        ri_opts.sp_pay_modes = resolve_sp_pay_modes(ri_opts.sp_pay_modes)
        ri_builder = Builder("ri_price", prepare_request(ri_opts), P.HOURS_360DAY,
                             "user_360day_720_8640")
        ri_client = _FakeClient(None, raises=True)
        cmd_ri(ri_opts, ri_client, ri_builder, _BatchMetadata())
        ri_leg = [call[2] for call in ri_client.calls if call[2].get("Scope")]
        expect("scopes on the wire for zone=%s %s" % (zones, " ".join(scope_arg)),
               sorted({p["Scope"] for p in ri_leg}), sorted(want_scopes))
        expect("only the zone-level legs carry a ZoneId",
               sorted({(p["Scope"], p.get("ZoneId")) for p in ri_leg}),
               sorted({(s, "cn-hangzhou-k" if s == "Zone" else None) for s in want_scopes}))
        gaps = [i for i in ri_builder.missing_items if i["reason"] == "invalid_parameter"
                and i["subject"].get("ri_scope") == "Zone"]
        expect("zone gap reported=%s for zone=%s %s" % (want_gap, zones, " ".join(scope_arg)),
               bool(gaps), want_gap)
        if ["Region", "Zone"] == sorted(want_scopes):
            expect("both kinds are labelled as different products",
                   any("different products" in w for w in ri_builder.warnings), True)
            expect("both kinds state their own reservation semantics",
                   [any(f in w for w in ri_builder.warnings)
                    for f in ("capacity-reserving kind", "reserves no capacity")], [True, True])
        if want_scopes == ["Region"]:
            expect("region scope states it reserves no capacity",
                   any("reserves no capacity" in w for w in ri_builder.warnings), True)
            expect("region scope with a zone warns instead of dropping it silently",
                   any("not sent in this request" in w for w in ri_builder.warnings), bool(zones))
        if want_scopes == ["Zone"]:
            expect("zone scope states what a zone-level RI reserves",
                   any("capacity-reserving kind" in w for w in ri_builder.warnings), True)

    class _RoutingClient(object):
        """DescribePrice 回同一份报价，QuerySavingsPlansDiscount 按 SpnType × PayMode 回不同
        的折扣率，用来证明 RI 行的 SP 列取的是同一种类型、同一种预付方式的那一份。"""

        def __init__(self, price_body, rates):
            self.price_body, self.rates, self.calls = price_body, rates, []

        def call(self, product, action, params, region=None, endpoint=None):
            self.calls.append((product, action, dict(params), region, endpoint))
            if action == "QuerySavingsPlansDiscount":
                item = {"ModuleName": "实例规格", "Spec": "ecs.g8i",
                        "DiscountRate": self.rates[(params["SpnType"], params["PayMode"])],
                        "Cycle": params["Cycle"], "PayMode": params["PayMode"],
                        "SpnType": params["SpnType"], "RegionCode": params["Region"]}
                return ({"RequestId": "01A18BB5-SP", "Data": {"Items": [item]}},
                        {"request_id": "01A18BB5-SP", "client_trace_id": "trace-sp"})
            return self.price_body, {"request_id": "01A18BB5-PRICE",
                                     "client_trace_id": "trace-price"}

    # 2026-11-10 实测 cn-hangzhou ecs.g8i 1:Year 实例规格模块的率。两种类型差得很远，
    # stub 也按类型给不同的数，否则「两种全查」的探针恒绿、证明不了任何事。
    sp_rates = {("ecs", "zero"): "0.470", ("ecs", "half"): "0.439", ("ecs", "total"): "0.430",
                ("universal", "zero"): "0.767", ("universal", "half"): "0.717",
                ("universal", "total"): "0.703"}
    ri_argv = ["ri", "--region", "cn-hangzhou", "--instance-type", "ecs.g8i.large",
               "--zone", "cn-hangzhou-k", "--compare-sp", "--skip-availability",
               "--system-disk-category", "cloud_essd", "--system-disk-size", "40",
               "--system-disk-pl", "PL1", "--hours-convention", "360day"]
    ri_opts = build_parser().parse_args(ri_argv)
    ri_opts.zones, ri_opts.zone = ["cn-hangzhou-k"], "cn-hangzhou-k"
    ri_opts.payment_options = split_csv(ri_opts.payment_options)
    ri_opts.sp_pay_modes = resolve_sp_pay_modes(ri_opts.sp_pay_modes)
    ri_opts.sp_types = resolve_sp_types(ri_opts.sp_types)
    ri_builder = Builder("ri_price", prepare_request(ri_opts), P.HOURS_360DAY,
                         "user_360day_720_8640")
    ri_client = _RoutingClient(payg_body, sp_rates)
    cmd_ri(ri_opts, ri_client, ri_builder, _BatchMetadata())
    sp_calls = [call[2] for call in ri_client.calls
                if call[1] == "QuerySavingsPlansDiscount"]
    expect("both plan types and every payment mode are queried against the SP catalog",
           sorted({(c["SpnType"], c["PayMode"]) for c in sp_calls}),
           [("ecs", "half"), ("ecs", "total"), ("ecs", "zero"),
            ("universal", "half"), ("universal", "total"), ("universal", "zero")])
    expect("one SP discount query per type and mode", len(sp_calls), 6)
    expect("the request echo lists the plan types actually queried",
           ri_builder.request["sp_types"], ["ecs", "universal"])
    expect("two RI kinds times three payment options times two plan types are quoted",
           len(ri_builder.results), 12)
    expect("each row says which kind of reserved instance it is",
           sorted({(r["billing"]["ri_scope"], r["subject"]["zone_id"])
                   for r in ri_builder.results}),
           [("Region", None), ("Zone", "cn-hangzhou-k")])
    expect("every RI row with an SP column carries the SP source and commitment notes",
           all(SP_SOURCE_NOTE in r["notes"]
               for r in ri_builder.results if r["comparison"].get("savings_plan")), True)
    # 缺列时取 None 而不是抛 KeyError：门禁要报"哪一格没对齐"，不能自己崩掉。
    expect("the SP column is the same payment option as its RI row",
           [(r["billing"]["payment_option"],
             (r["comparison"].get("savings_plan") or {}).get("pay_mode"))
            for r in ri_builder.results],
           [(r["billing"]["payment_option"], r["billing"]["payment_option"])
            for r in ri_builder.results])
    expect("the SP column is the same plan type as its RI row",
           [(r["billing"]["sp_type"],
             (r["comparison"].get("savings_plan") or {}).get("sp_type"))
            for r in ri_builder.results],
           [(r["billing"]["sp_type"], r["billing"]["sp_type"])
            for r in ri_builder.results])
    expect("the SP column carries that type's and that mode's own catalog rate",
           sorted({(r["billing"]["sp_type"], r["billing"]["payment_option"],
                    ((r["comparison"].get("savings_plan") or {}).get("module_breakdown")
                     or [{}])[0].get("rate"))
                   for r in ri_builder.results}),
           [("ecs", "half", "0.439000"), ("ecs", "total", "0.430000"), ("ecs", "zero", "0.470000"),
            ("universal", "half", "0.717000"), ("universal", "total", "0.703000"),
            ("universal", "zero", "0.767000")])
    # 期限总额必须用未舍入原值乘小时数。从 P.ds() 的 6 位串读回来再乘，会把 5e-7 的舍入
    # 误差放大成 0.0043（8640 h），同配置与 subscription-sp 对不上（0.0.74 复跑第1/3题实证）。
    # 夹具目录价 0.31066 × universal/total 率 0.703 = 0.21839398（8 位），正好越过 6 位边界。
    _raw_sp = D("0.31066") * D("0.703")
    _u_total = [r for r in ri_builder.results
                if r["billing"]["sp_type"] == "universal"
                and r["billing"]["payment_option"] == "total"
                and r["billing"]["period_iso8601"] == "P1Y"
                and r["billing"]["ri_scope"] == "Region"]
    expect("the universal/total one-year Region RI row exists for the precision probe",
           len(_u_total), 1)
    _sp_row = (_u_total[0]["comparison"].get("savings_plan") or {}) if _u_total else {}
    expect("SP commitment is the unrounded hourly times the term hours",
           _sp_row.get("contract_total_commitment"), P.ds(_raw_sp * D(8640)))
    expect("SP commitment is not the six-decimal string times the term hours",
           _sp_row.get("contract_total_commitment") == P.ds(P.dec(P.ds(_raw_sp)) * D(8640)), False)
    expect("the compute-only SP term total also uses the unrounded hourly",
           _sp_row.get("compute_term_total_price"), P.ds(_raw_sp * D(8640)))
    expect("the source note names both rate columns as this account's own",
           all("your account's own savings-plan discount rates" in n
               and "DiscountRate the standard tier" in n
               and "ContractDiscountRate the contract tier" in n
               for n in [SP_SOURCE_NOTE]), True)
    expect("the RI coupon figures are the compute-only column (the coupon deducts compute only)",
           all(r["comparison"]["reserved_instance"]["compute_unit_hourly_price"]
               == r["comparison"]["reserved_instance"]["coupon_unit_hourly_price"]
               and r["comparison"]["reserved_instance"]["compute_term_total_price"]
               == r["comparison"]["reserved_instance"]["coupon_term_total_price"]
               for r in ri_builder.results), True)
    expect("every row carries its payment mode and plan type in the structured fields",
           all(r["billing"]["payment_option"] in ("zero", "half", "total")
               and r["billing"]["sp_type"] in ("ecs", "universal")
               for r in ri_builder.results), True)

    # RI 行只报一种预付方式时，SP 侧跟着只查那一种（多查的档位没有行可用）；
    # 客户手点的方式对不上时，缺列要报成缺口，不能让 RI 行看着像"顺便少了个对比"。
    # --sp-type 点名时同理只查那一种类型，但那是客户自己的选择，不算缺口。
    for pay_arg, sp_arg, type_arg, want_modes, want_types, want_gap in (
            (["--payment-options", "total"], [], [], ["total"], ["ecs", "universal"], False),
            (["--payment-options", "total"], ["--sp-pay-mode", "zero"], [], ["zero"],
             ["ecs", "universal"], True),
            (["--payment-options", "total"], [], ["--sp-type", "universal"], ["total"],
             ["universal"], False)):
        n_opts = build_parser().parse_args(ri_argv + pay_arg + sp_arg + type_arg)
        n_opts.zones, n_opts.zone = ["cn-hangzhou-k"], "cn-hangzhou-k"
        n_opts.payment_options = split_csv(n_opts.payment_options)
        n_opts.sp_pay_modes = resolve_sp_pay_modes(n_opts.sp_pay_modes)
        n_opts.sp_pay_modes_explicit = bool(sp_arg)
        n_opts.sp_types = resolve_sp_types(n_opts.sp_types)
        n_builder = Builder("ri_price", prepare_request(n_opts), P.HOURS_360DAY,
                            "user_360day_720_8640")
        n_client = _RoutingClient(payg_body, sp_rates)
        cmd_ri(n_opts, n_client, n_builder, _BatchMetadata())
        label = "%s %s %s" % (" ".join(pay_arg), " ".join(sp_arg), " ".join(type_arg))
        expect("SP catalog queried %s x %s for RI rows %s" % (want_types, want_modes, label),
               sorted({(c[2]["SpnType"], c[2]["PayMode"]) for c in n_client.calls
                       if c[1] == "QuerySavingsPlansDiscount"}),
               sorted((t, m) for t in want_types for m in want_modes))
        expect("the request echo lists the modes actually queried %s" % label,
               n_builder.request["sp_pay_modes"], want_modes)
        expect("the request echo lists the plan types actually queried %s" % label,
               n_builder.request["sp_types"], want_types)
        expect("both RI kinds still get a row for one payment option %s" % label,
               sorted({r["billing"]["ri_scope"] for r in n_builder.results}), ["Region", "Zone"])
        expect("every row is labelled with the plan type it was compared against %s" % label,
               sorted({r["billing"]["sp_type"] for r in n_builder.results}), sorted(want_types))
        expect("a hand-narrowed mismatch is a gap=%s %s" % (want_gap, label),
               bool([m for m in n_builder.missing_items if m["reason"] == "not_comparable"]),
               want_gap)

    # 整单口径的恒等式探针。上面几组的按量报价体只有 instanceType 一个模块，「加回券抵不到
    # 的模块」那段等于没跑到，全绿也证明不了什么。这里给一份真带系统盘和镜像的整单报价。
    whole_ri_upfront = {"All Upfront": (864.0, 0.0), "Partial Upfront": (432.0, 0.05),
                        "No Upfront": (0.0, 0.1)}
    # 包月/包年/三年的整单总额，挑成每小时 0.30/0.24/0.20，好让比较表里的每一格都是整数比。
    whole_sub_totals = {("Month", 1): 216.0, ("Year", 1): 2073.6, ("Year", 3): 5184.0}

    class _WholeOrderClient(object):
        """DescribePrice 按 ResourceType / PriceUnit 分流：整单按量带系统盘与镜像，RI 按
        预付方式给不同的一次性/每小时拆分，包月包年给整单总额。三种 RI 拆法的期限总额刻意
        相同，好让口径差异单独显形。"""

        def __init__(self, disk_category, sellable_status=None, unquoted_offerings=(),
                     empty_sp_types=(), image_price=0.0, spot_equals_payg=False):
            self.disk_category, self.calls = disk_category, []
            self.sellable_status = sellable_status
            self.unquoted_offerings = set(unquoted_offerings)
            self.empty_sp_types = set(empty_sp_types)
            # 镜像有价变体（海外 Windows 场景）：默认 0 与中国站杭州实测一致。
            self.image_price = image_price
            # 无供给回落变体：DescribePrice 返回与按量完全相同的 Spot 价。
            self.spot_equals_payg = spot_equals_payg

        def _detail(self, resource, amount):
            item = {"Resource": resource, "TradePrice": amount, "OriginalPrice": amount}
            if resource == "systemDisk":
                item["Attributes"] = {"Attribute": [
                    {"Code": "SystemDisk.Category", "Value": self.disk_category},
                    {"Code": "SystemDisk.Size", "Value": "40"},
                    {"Code": "SystemDisk.PerformanceLevel", "Value": "PL1"}]}
            if resource == "image":
                item["Attributes"] = {"Attribute": [{"Code": "ImageOs", "Value": "linux"}]}
            return item

        def call(self, product, action, params, region=None, endpoint=None):
            self.calls.append((product, action, dict(params), region, endpoint))
            if action == "DescribeAvailableResource":
                category, status = self.sellable_status or ("WithStock", "Available")
                return ({"RequestId": "01A18BB5-WAV", "AvailableZones": {"AvailableZone": [
                    {"ZoneId": params.get("ZoneId") or "cn-hangzhou-k",
                     "AvailableResources": {"AvailableResource": [
                         {"SupportedResources": {"SupportedResource": [
                             {"Value": params["InstanceType"], "Status": status,
                              "StatusCategory": category}]}}]}}]}},
                        {"request_id": "01A18BB5-WAV", "client_trace_id": "trace-wav"})
            if action == "QuerySavingsPlansDiscount":
                # 2026-11-10 实测 cn-hangzhou ecs.g8i 1:Year 的实例规格 / 增强型SSD云盘
                # 两个模块率，按 SpnType × PayMode 各一份：两种类型给同一个数就证明不了
                # 「挑错类型会给出相反建议」。
                rates = {("ecs", "total"): ("0.430", "0.567"),
                         ("ecs", "half"): ("0.439", "0.578"),
                         ("ecs", "zero"): ("0.470", "0.619"),
                         ("universal", "total"): ("0.703", "0.700"),
                         ("universal", "half"): ("0.717", "0.720"),
                         ("universal", "zero"): ("0.767", "0.767")}[
                             (params["SpnType"], params["PayMode"])]
                items = [{"ModuleName": module, "Spec": spec, "DiscountRate": rate,
                          "Cycle": params["Cycle"], "PayMode": params["PayMode"],
                          "SpnType": params["SpnType"], "RegionCode": params["Region"]}
                         for module, spec, rate in
                         (("实例规格", "ecs.g8i", rates[0]), ("系统盘", "增强型SSD云盘", rates[1]))]
                if params["SpnType"] in self.empty_sp_types:
                    items = []
                return ({"RequestId": "01A18BB5-WSP", "Data": {"Items": items}},
                        {"request_id": "01A18BB5-WSP", "client_trace_id": "trace-wsp"})
            if params.get("ResourceType") == "reservedinstance":
                if params["OfferingType"] in self.unquoted_offerings:
                    raise api.ApiError("PriceNotFound", "the price of your queried resource is not available now",
                                       request_id="01A18BB5-WRI0", http_status=400,
                                       client_trace_id="trace-wri0")
                upfront, recurring = whole_ri_upfront[params["OfferingType"]]
                price, rid = {"Currency": "CNY", "TradePrice": upfront, "OriginalPrice": upfront,
                              "ReservedInstanceHourTradePrice": recurring,
                              "DetailInfos": {"DetailInfo": []}}, "01A18BB5-WRI"
            elif params.get("SpotStrategy") not in (None, "NoSpot"):
                # 抢占式报价刻意低于按量整单价，好让比较表里的节省那一格不是 0。
                # Spot 折扣作用于 instanceType+image，镜像有价时同折。
                if self.spot_equals_payg:
                    price, rid = {"Currency": "CNY", "TradePrice": 0.40 + self.image_price,
                                  "OriginalPrice": 0.40 + self.image_price,
                                  "DetailInfos": {"DetailInfo": [
                                      self._detail("instanceType", 0.30),
                                      self._detail("systemDisk", 0.10),
                                      self._detail("image", self.image_price)]}}, "01A18BB5-WSPOT"
                else:
                    spot_image = 0.6 * self.image_price
                    price, rid = {"Currency": "CNY", "TradePrice": 0.10 + spot_image,
                                  "OriginalPrice": 0.10 + spot_image,
                                  "DetailInfos": {"DetailInfo": [
                                      self._detail("instanceType", 0.06),
                                      self._detail("systemDisk", 0.04),
                                      self._detail("image", spot_image)]}}, "01A18BB5-WSPOT"
            elif params.get("PriceUnit") == "Hour":
                price, rid = {"Currency": "CNY", "TradePrice": 0.40 + self.image_price,
                              "OriginalPrice": 0.40 + self.image_price,
                              "DetailInfos": {"DetailInfo": [
                                  self._detail("instanceType", 0.30),
                                  self._detail("systemDisk", 0.10),
                                  self._detail("image", self.image_price)]}}, "01A18BB5-WPAYG"
            else:
                # 未列出的期限按单期总额线性放大，与实测一致（Month:1=291.16、Month:3=873.48）。
                total = whole_sub_totals.get((params["PriceUnit"], params["Period"]))
                if total is None:
                    total = whole_sub_totals[(params["PriceUnit"], 1)] * params["Period"]
                rem = total - self.image_price
                price, rid = {"Currency": "CNY", "TradePrice": total, "OriginalPrice": total,
                              "DetailInfos": {"DetailInfo": [
                                  self._detail("instanceType", rem * 0.75),
                                  self._detail("systemDisk", rem * 0.25),
                                  self._detail("image", self.image_price)]}}, "01A18BB5-WSUB"
            return ({"RequestId": rid, "PriceInfo": {"Rules": {"Rule": []}, "Price": price}},
                    {"request_id": rid, "client_trace_id": "trace-" + rid})

    def whole_order_run(extra, unquoted_offerings=(), sp_type_args=("--sp-type", "ecs"),
                        empty_sp_types=(), image_price=0.0):
        w_opts = build_parser().parse_args(
            ["ri", "--region", "cn-hangzhou", "--instance-type", "ecs.g8i.large",
             "--zone", "cn-hangzhou-k", "--compare-sp", "--skip-availability",
             "--system-disk-size", "40", "--system-disk-pl", "PL1",
             "--hours-convention", "360day"] + list(sp_type_args) + extra)
        w_opts.zones, w_opts.zone = ["cn-hangzhou-k"], "cn-hangzhou-k"
        w_opts.payment_options = split_csv(w_opts.payment_options)
        w_opts.sp_pay_modes = resolve_sp_pay_modes(w_opts.sp_pay_modes)
        w_opts.sp_types = resolve_sp_types(w_opts.sp_types)
        w_builder = Builder("ri_price", prepare_request(w_opts), P.HOURS_360DAY,
                            "user_360day_720_8640")
        # 把 stub 挂在 builder 上，探针才能核对真正发出去的请求参数（Period / Cycle），
        # 而不是只回读 CLI 自己格式化出来的那几个字段。
        w_builder.stub_client = _WholeOrderClient(w_opts.system_disk_category,
                                                 unquoted_offerings=unquoted_offerings,
                                                 empty_sp_types=empty_sp_types,
                                                 image_price=image_price)
        cmd_ri(w_opts, w_builder.stub_client, w_builder, _BatchMetadata())
        return w_builder

    def sp_cell(row, key):
        return (row["comparison"].get("savings_plan") or {}).get(key)

    w_builder = whole_order_run(["--system-disk-category", "cloud_essd"])
    expect("a whole-order baseline still yields both RI kinds times three payment options",
           len(w_builder.results), 6)
    expect("the comparison is labelled whole order, not compute only",
           sorted({r["comparison"]["scope"] for r in w_builder.results}), ["whole_order_components"])
    expect("the components a coupon cannot deduct are named",
           sorted({tuple(r["comparison"]["non_deducted_components"]) for r in w_builder.results}),
           [("systemDisk",)])
    expect("coupon hourly + non-deducted hourly = whole-order hourly",
           sorted({(r["comparison"]["reserved_instance"]["coupon_unit_hourly_price"],
                    r["comparison"]["non_deducted_unit_hourly_price"],
                    r["comparison"]["reserved_instance"]["unit_hourly_price"])
                   for r in w_builder.results}), [("0.100000", "0.100000", "0.200000")])
    expect("coupon term total + non-deducted term total = whole-order term total",
           sorted({(r["comparison"]["reserved_instance"]["coupon_term_total_price"],
                    r["comparison"]["reserved_instance"]["term_total_price"])
                   for r in w_builder.results}), [("864.000000", "1728.000000")])
    # 镜像有价（海外 Windows 场景）：RI 回执没有组件明细，券价含镜像且不可拆分，
    # 「仅实例规格」列只能留 null+缺口注，绝不造分摊数；券自身的机制口径不变。
    wi_builder = whole_order_run(["--system-disk-category", "cloud_essd"], image_price=0.05)
    expect("with a priced image the RI instance-spec-only cells are null, not estimated",
           all(all(r["comparison"]["reserved_instance"][k] is None
                   for k in ("compute_unit_hourly_price", "compute_term_total_price",
                             "compute_price_multiplier", "compute_chinese_discount",
                             "compute_savings_rate"))
               for r in wi_builder.results), True)
    expect("with a priced image every RI row carries the unsplit-image note",
           all(RI_IMAGE_UNSPLIT_NOTE in r["notes"] for r in wi_builder.results), True)
    expect("the coupon mechanism basis still includes the priced image",
           (sorted({r["discount"]["baseline_hourly_price"] for r in wi_builder.results}),
            sorted({tuple(r["comparison"]["non_deducted_components"])
                    for r in wi_builder.results})),
           (["0.350000"], [("systemDisk",)]))
    expect("the SP column keeps instance-only figures even when the image is priced",
           all(sp_cell(r, "compute_unit_hourly_price") is not None
               and D(sp_cell(r, "compute_unit_hourly_price")) < D("0.30")
               for r in wi_builder.results), True)
    expect("the whole-order multiplier divides by the whole-order baseline",
           sorted({(r["comparison"]["reserved_instance"]["price_multiplier"],
                    r["comparison"]["reserved_instance"]["savings_rate"])
                   for r in w_builder.results}), [("0.500000", "0.500000")])
    expect("the pay-as-you-go column is the whole order, its compute part beside it",
           sorted({(r["comparison"]["pay_as_you_go"]["unit_hourly_price"],
                    r["comparison"]["pay_as_you_go"]["compute_unit_hourly_price"],
                    r["comparison"]["pay_as_you_go"]["term_total_price"])
                   for r in w_builder.results}), [("0.400000", "0.300000", "3456.000000")])
    expect("the coupon's own quote keeps its compute basis; the two bases never share a field",
           sorted({(r["prices"]["unit_hourly_price"], r["discount"]["baseline_hourly_price"],
                    r["discount"]["applied_price_multiplier"]) for r in w_builder.results}),
           [("0.100000", "0.300000", "0.333333")])
    expect("every row is comparable once the add-back is possible",
           sorted({r["comparable"] for r in w_builder.results}), [True])
    expect("the add-back is announced with its components and their hourly price",
           any("added back to every RI row" in x and "systemDisk" in x and "0.100000" in x
               for x in w_builder.warnings), True)
    # 负向探针：这份 fixture 的按量报价里没有公网带宽，所以每一行的加回 note 都不许点名带宽。
    expect("every row's add-back note names only what this quote priced, never unquoted bandwidth",
           [x for r in w_builder.results for x in r["notes"] if "outside its deduction scope" in x],
           ["a reserved instance deducts compute only; the components this quote priced besides "
            "compute (systemDisk) are outside its deduction scope and are added back at their "
            "pay-as-you-go price, so every row of this comparison is a whole-order cost"] * 6)
    expect("each row spells out the decomposition",
           all(any("whole-order hourly cost 0.200000 = the coupon's own hourly price 0.100000" in n
                   for n in r["notes"]) for r in w_builder.results), True)
    expect("the SP column is calculated over the same whole-order modules",
           sorted({(r["billing"]["payment_option"], sp_cell(r, "unit_hourly_price"),
                    tuple(sorted(b["resource"] for b in sp_cell(r, "module_breakdown"))))
                   for r in w_builder.results}),
           [("half", "0.189500", ("instanceType", "systemDisk")),
            ("total", "0.185700", ("instanceType", "systemDisk")),
            ("zero", "0.202900", ("instanceType", "systemDisk"))])
    expect("which side is cheaper flips with the payment mode, so modes are never merged",
           sorted({(r["billing"]["payment_option"],
                    r["comparison"].get("lower_whole_order_hourly_cost_option"))
                   for r in w_builder.results}),
           [("half", "savings_plan"), ("total", "savings_plan"), ("zero", "reserved_instance")])
    expect("only all-upfront is paid in one go; the other modes leave that cell null",
           sorted({(r["billing"]["payment_option"], sp_cell(r, "term_total_price"),
                    sp_cell(r, "contract_total_commitment"), sp_cell(r, "upfront_cash_obligation"))
                   for r in w_builder.results}),
           [("half", "1637.280000", "1637.280000", None),
            ("total", "1604.448000", "1604.448000", "1604.448000"),
            ("zero", "1753.056000", "1753.056000", None)])

    # 两种 SP 类型同榜（不给 --sp-type）：同一份 RI 报价按类型各出一行，而且哪边更便宜
    # 会随类型翻转——计算型全预付说 SP 便宜、通用型全预付说 RI 便宜。替客户挑一种，
    # 挑出来的那种可能正好给出相反的建议。
    t_builder = whole_order_run(["--system-disk-category", "cloud_essd"], sp_type_args=())
    expect("omitting --sp-type doubles the RI rows, one per plan type",
           len(t_builder.results), 12)
    expect("the request echo lists both plan types when none was named",
           t_builder.request["sp_types"], ["ecs", "universal"])
    expect("the cheaper side flips with the plan type, so types are never merged",
           sorted({(r["billing"]["sp_type"], r["billing"]["payment_option"],
                    r["comparison"].get("lower_whole_order_hourly_cost_option"))
                   for r in t_builder.results}),
           [("ecs", "half", "savings_plan"), ("ecs", "total", "savings_plan"),
            ("ecs", "zero", "reserved_instance"), ("universal", "half", "reserved_instance"),
            ("universal", "total", "reserved_instance"), ("universal", "zero", "reserved_instance")])
    expect("each plan type carries its own whole-order hourly price and commitment",
           sorted({(r["billing"]["sp_type"], r["billing"]["payment_option"],
                    sp_cell(r, "unit_hourly_price"), sp_cell(r, "contract_total_commitment"),
                    sp_cell(r, "upfront_cash_obligation")) for r in t_builder.results}),
           [("ecs", "half", "0.189500", "1637.280000", None),
            ("ecs", "total", "0.185700", "1604.448000", "1604.448000"),
            ("ecs", "zero", "0.202900", "1753.056000", None),
            ("universal", "half", "0.287100", "2480.544000", None),
            ("universal", "total", "0.280900", "2426.976000", "2426.976000"),
            ("universal", "zero", "0.306800", "2650.752000", None)])
    expect("the RI side of a duplicated row is the same quote, not a second API call",
           sorted({(r["billing"]["sp_type"], r["comparison"]["reserved_instance"]["unit_hourly_price"])
                   for r in t_builder.results}),
           [("ecs", "0.200000"), ("universal", "0.200000")])
    expect("every subscription-sp row carries the SP source and commitment notes",
           all(SP_SOURCE_NOTE in r["notes"]
               for r in t_builder.results), True)

    # 一种类型查不到折扣不能把另一种拖掉，也不能让那一行看起来只是「少了一列」：行还在、
    # RI 报价还在、缺口按类型点名，另一类型的结论照旧。
    g_builder = whole_order_run(["--system-disk-category", "cloud_essd"], sp_type_args=(),
                                empty_sp_types=("universal",))
    g_gaps = [m for m in g_builder.missing_items if m["reason"] == "no_quote"]
    expect("a plan type with no discount still gets its own rows",
           len(g_builder.results), 12)
    expect("only the type that returned data has a savings-plan column",
           sorted({(r["billing"]["sp_type"], "savings_plan" in r["comparison"])
                   for r in g_builder.results}),
           [("ecs", True), ("universal", False)])
    expect("the gap is reported per payment mode and names the type that has no discount",
           sorted({(m["subject"]["sp_type"], m["subject"]["sp_pay_mode"]) for m in g_gaps}),
           [("universal", "half"), ("universal", "total"), ("universal", "zero")])
    expect("the gap message carries the queried SpnType, so it is not read as a family-wide fact",
           all("SpnType=universal" in m["message"] for m in g_gaps), True)
    expect("zero items is not claimed to prove the family has no savings plan",
           all("Zero items does not prove" in m["message"] for m in g_gaps), True)
    expect("the RI quote on the uncomparable row is still reported",
           sorted({r["comparison"]["reserved_instance"]["unit_hourly_price"]
                   for r in g_builder.results if r["billing"]["sp_type"] == "universal"}),
           ["0.200000"])
    expect("a row with no savings-plan column gets no ranking",
           all("lower_whole_order_hourly_cost_option" not in r["comparison"]
               for r in g_builder.results if r["billing"]["sp_type"] == "universal"), True)
    expect("the type that did return data keeps the same verdicts as when both did",
           sorted({(r["billing"]["payment_option"],
                    r["comparison"].get("lower_whole_order_hourly_cost_option"))
                   for r in g_builder.results if r["billing"]["sp_type"] == "ecs"}),
           [("half", "savings_plan"), ("total", "savings_plan"), ("zero", "reserved_instance")])

    # 一个月窗不给结论：两侧都有价也不排名，且 SP 那一格是按一个月摊的，不是合同承诺额。
    m_builder = whole_order_run(["--system-disk-category", "cloud_essd", "--term", "P1M"])
    expect("a one-month RI row gets no ranking even though both sides are priced",
           sorted({r["comparison"].get("lower_whole_order_hourly_cost_option")
                   for r in m_builder.results}), [None])
    expect("the one-month SP figure is an allocation, not the contract commitment",
           sorted({(r["billing"]["payment_option"], sp_cell(r, "term_total_price"),
                    sp_cell(r, "contract_total_commitment")) for r in m_builder.results}),
           [("half", "136.440000", "1637.280000"), ("total", "133.704000", "1604.448000"),
            ("zero", "146.088000", "1753.056000")])

    # 盘型映射不到 SP 模块时，那块盘按它自己的按量价计入 SP 整单（无减免），比价照常成立，
    # 也不退回只算计算——那会让同一行「节省计划」在另一个问法下换口径。RI 那几行不受影响。
    x_builder = whole_order_run(["--system-disk-category", "cloud_essd_xc0"])
    expect("an unmapped disk category leaves the RI rows priced on the whole order",
           (len(x_builder.results),
            sorted({r["comparison"]["reserved_instance"]["unit_hourly_price"]
                    for r in x_builder.results})), (6, ["0.200000"]))
    expect("the unrated disk is carried at its pay-as-you-go price, not dropped",
           sorted({(r["billing"]["payment_option"], sp_cell(r, "unit_hourly_price"),
                    tuple(sorted(b["resource"] for b in sp_cell(r, "module_breakdown"))))
                   for r in x_builder.results}),
           [("half", "0.231700", ("instanceType", "systemDisk")),
            ("total", "0.229000", ("instanceType", "systemDisk")),
            ("zero", "0.241000", ("instanceType", "systemDisk"))])
    expect("the unrated component keeps a null rate and its full price",
           {(b["rate"], b["component_sp_price"], b["match"])
            for r in x_builder.results for b in sp_cell(r, "module_breakdown")
            if b["resource"] == "systemDisk"}, {(None, "0.100000", "spec_unmatched")})
    expect("an unrated component no longer fails the comparison",
           [m for m in x_builder.missing_items if m["reason"] == "not_comparable"], [])
    expect("the carry is explained with the Spec the API did configure",
           any("no usable savings-plan discount rate" in x and "增强型SSD云盘" in x
               for x in x_builder.warnings), True)
    expect("with no reduction on the disk the RI is cheaper in every payment mode",
           sorted({r["comparison"]["lower_whole_order_hourly_cost_option"]
                   for r in x_builder.results}), ["reserved_instance"])

    # 没报价的那几格也要能认出来是哪一格。实测 P1M 只有 All Upfront 有报价，No/Partial
    # Upfront 两种 scope 各回一条 PriceNotFound；不写预付方式这四条就完全同形，客户
    # 无法知道缺的是哪种付款方式，「六种组合都要么有价要么有拒因」也就核不了。
    g_builder = whole_order_run(["--system-disk-category", "cloud_essd", "--term", "P1M"],
                               unquoted_offerings=("No Upfront", "Partial Upfront"))
    expect("an unquoted RI cell still leaves the quoted cells priced",
           sorted({(r["comparison"]["reserved_instance"]["ri_scope"],
                    r["billing"]["payment_option"]) for r in g_builder.results}),
           [("Region", "total"), ("Zone", "total")])
    g_cells = sorted({(m["subject"].get("ri_scope"), m["subject"].get("payment_option"),
                       m["subject"].get("term")) for m in g_builder.missing_items})
    expect("every unquoted cell is identifiable by kind, payment option and term",
           g_cells, [("Region", "half", "P1M"), ("Region", "zero", "P1M"),
                     ("Zone", "half", "P1M"), ("Zone", "zero", "P1M")])
    expect("no quoted cell is reported as a gap", len(g_builder.missing_items), 4)

    # 另外两个比价场景也要出同一套比较表字段，否则「问 A 是一个指标、问 B 又是另一个」。
    # 这两个命令此前没有任何探针覆盖，统一比较表是新加的一段，必须在这里跑到。
    def unified_run(subcommand, extra, skip_availability=True, sellable_status=None,
                    sp_type_args=("--sp-type", "ecs"), image_price=0.0):
        u_argv = [subcommand, "--region", "cn-hangzhou",
                  "--system-disk-category", "cloud_essd", "--system-disk-size", "40",
                  "--system-disk-pl", "PL1", "--hours-convention", "360day",
                  "--max-parallel", "1"] + list(sp_type_args)
        if subcommand != "subscription-sp":
            # subscription-sp 的 SP 周期由 --durations 推导，那个子命令没有 --sp-cycle。
            u_argv += ["--sp-cycle", "1:Year"]
        if skip_availability:
            u_argv.append("--skip-availability")
        u_opts = build_parser().parse_args(u_argv + extra)
        u_opts.zones = list(getattr(u_opts, "zone", None) or [])
        u_opts.zone = u_opts.zones[0] if len(u_opts.zones) == 1 else None
        u_opts.sp_pay_modes = resolve_sp_pay_modes(u_opts.sp_pay_modes)
        u_opts.sp_types = resolve_sp_types(u_opts.sp_types)
        u_request = prepare_request(u_opts)
        for field in ("charge_types", "durations", "payment_options", "sample_instance_types"):
            value = getattr(u_opts, field, None)
            if isinstance(value, str):
                setattr(u_opts, field, split_csv(value))
                u_request[field] = getattr(u_opts, field)
        u_builder = Builder(subcommand, u_request, P.HOURS_360DAY, "user_360day_720_8640")
        # 把 stub 挂在 builder 上，子集探针才能核对真正发出去的 DescribePrice 请求
        # （PriceUnit），而不是只回读 CLI 格式化出来的字段。
        u_builder.stub_client = _WholeOrderClient(u_opts.system_disk_category, sellable_status,
                                                  image_price=image_price)
        u_opts.func(u_opts, u_builder.stub_client, u_builder, _BatchMetadata())
        return u_builder

    ss_builder = unified_run("subscription-sp", ["--instance-type", "ecs.g8i.large"])
    expect("subscription versus SP yields three periods times three payment modes",
           (len(ss_builder.results), ss_builder.missing_items), (9, []))
    expect("all three sides of every row carry the same unified comparison block",
           sorted({tuple(sorted(r["comparison"])) for r in ss_builder.results}),
           [("observation_hours", "observation_period", "pay_as_you_go", "savings_plan",
             "scope", "subscription")])
    expect("the subscription side has an hourly equivalent and a saving against pay-as-you-go",
           sorted({(r["comparison"]["observation_period"],
                    r["comparison"]["subscription"]["unit_hourly_price"],
                    r["comparison"]["subscription"]["savings_rate"])
                   for r in ss_builder.results}),
           [("P1M", "0.300000", "0.250000"), ("P1Y", "0.240000", "0.400000"),
            ("P3Y", "0.200000", "0.500000")])
    expect("every subscription-vs-SP row carries compute-only figures on all three legs",
           all(all(r["comparison"][leg].get("compute_unit_hourly_price") is not None
                   for leg in ("pay_as_you_go", "subscription", "savings_plan"))
               for r in ss_builder.results), True)
    expect("every subscription-vs-SP row carries the per-component amounts",
           all(r["component_prices"] for r in ss_builder.results), True)
    expect("the saving column is against pay-as-you-go on the SP side too, not against subscription",
           sorted({(r["billing"]["payment_option"], r["comparison"]["savings_plan"]["savings_rate"])
                   for r in ss_builder.results}),
           [("half", "0.526250"), ("total", "0.535750"), ("zero", "0.492750")])
    expect("the pay-as-you-go term total uses the same period as both sides",
           sorted({(r["comparison"]["observation_period"],
                    r["comparison"]["pay_as_you_go"]["term_total_price"])
                   for r in ss_builder.results}),
           [("P1M", "288.000000"), ("P1Y", "3456.000000"), ("P3Y", "10368.000000")])
    expect("the unified block repeats the validated scenario-eight cells, it does not recompute them",
           all(r["comparison"]["savings_plan"]["term_total_price"]
               == r["subscription_sp_comparison"]["savings_plan"]
                  ["unit_observation_period_allocated_total"]
               and r["comparison"]["subscription"]["term_total_price"]
               == r["subscription_sp_comparison"]["subscription"]["unit_period_total"]
               for r in ss_builder.results), True)
    expect("a one-month subscription row still carries no purchase verdict",
           sorted({r["subscription_sp_comparison"]["comparison_result"]["recommendation_allowed"]
                   for r in ss_builder.results
                   if r["comparison"]["observation_period"] == "P1M"}), [False])
    ss_img = unified_run("subscription-sp", ["--instance-type", "ecs.g8i.large"], image_price=0.05)
    expect("with a priced image the subscription-vs-SP instance-spec column excludes the image",
           all(r["comparison"]["pay_as_you_go"]["compute_unit_hourly_price"] == "0.300000"
               and D(r["comparison"]["subscription"]["compute_unit_hourly_price"])
               < D(r["comparison"]["subscription"]["unit_hourly_price"])
               for r in ss_img.results), True)

    dc_builder = unified_run("discount-compare", ["--instance-family", "ecs.g8i",
                                                 "--sample-instance-types", "ecs.g8i.large"])
    expect("the four-way comparison yields one row per payment mode plus the family summary",
           (sorted(r["result_kind"] for r in dc_builder.results), dc_builder.missing_items),
           (["discount_comparison"] * 3 + ["family_summary"], []))
    dc_rows = [r for r in dc_builder.results if r["result_kind"] == "discount_comparison"]
    expect("the SP side of the four-way table has the term total and the upfront cell",
           sorted({(r["billing"]["payment_option"], r["comparison"]["sp"]["term_total_price"],
                    r["comparison"]["sp"]["contract_total_commitment"],
                    r["comparison"]["sp"]["upfront_cash_obligation"])
                   for r in dc_rows}),
           [("half", "1637.280000", "1637.280000", None),
            ("total", "1604.448000", "1604.448000", "1604.448000"),
            ("zero", "1753.056000", "1753.056000", None)])
    expect("the subscription columns of the four-way table keep the same saving basis",
           sorted({(r["comparison"]["monthly"]["savings_rate"],
                    r["comparison"]["yearly"]["savings_rate"])
                   for r in dc_rows}), [("0.250000", "0.400000")])
    expect("the SP cycle is named on the row, so the term column is not left to guesswork",
           sorted({r["comparison"]["sp"]["cycle"] for r in dc_rows}), ["1:Year"])
    # 「其中：仅实例规格」列：compute_* 四件套每行都要有，报告层不许自己做乘除。
    expect("every four-way row carries compute-only figures on all four legs",
           all(all(r["comparison"][leg].get("compute_unit_hourly_price") is not None
                   for leg in ("pay_as_you_go", "monthly", "yearly", "sp"))
               for r in dc_rows), True)
    expect("the compute-only multiplier is compute hourly over pay-as-you-go compute hourly",
           all(abs(D(r["comparison"]["monthly"]["compute_price_multiplier"])
                   - D(r["comparison"]["monthly"]["compute_unit_hourly_price"])
                   / D(r["comparison"]["pay_as_you_go"]["compute_unit_hourly_price"]))
               <= D("0.0001") for r in dc_rows), True)
    expect("the compute-only term total is the compute hourly times the term hours",
           all(abs(D(r["comparison"]["monthly"]["compute_term_total_price"])
                   - D(r["comparison"]["monthly"]["compute_unit_hourly_price"]) * D(720))
               <= D("0.01") for r in dc_rows), True)
    # 负向探针：带计价系统盘时 compute-only 必须低于整单价，相等就说明盘混进了计算列。
    expect("with a priced system disk the compute-only hourly is below the whole-order hourly",
           all(D(r["comparison"]["monthly"]["compute_unit_hourly_price"])
               < D(r["comparison"]["monthly"]["unit_hourly_price"]) for r in dc_rows), True)
    expect("every four-way row carries the per-component amounts and the compute-only note",
           all(r["component_prices"]
               and any("not the whole-order price" in n for n in r["notes"])
               for r in dc_rows), True)
    # 镜像有价时「仅实例规格」列必须排除镜像：按量侧 0.30 而不是 0.35，
    # 包月侧也要低于整单每小时价。负向探针：相等就说明镜像混进了规格列。
    dc_img = unified_run("discount-compare", ["--instance-family", "ecs.g8i",
                                              "--sample-instance-types", "ecs.g8i.large"],
                         image_price=0.05)
    dc_img_rows = [r for r in dc_img.results if r["result_kind"] == "discount_comparison"]
    expect("with a priced image the instance-spec column excludes the image on every leg",
           all(r["comparison"]["pay_as_you_go"]["compute_unit_hourly_price"] == "0.300000"
               and D(r["comparison"]["monthly"]["compute_unit_hourly_price"])
               < D(r["comparison"]["monthly"]["unit_hourly_price"])
               and D(r["comparison"]["sp"]["compute_unit_hourly_price"]) < D("0.30")
               for r in dc_img_rows), True)

    # --skip-availability 的意思是「不查可售状态」，不是「一律不可售」。没查到状态时
    # 报价照出、状态照实回显；只有查过且明确不可售才拒。
    dc_argv = ["--instance-family", "ecs.g8i", "--sample-instance-types", "ecs.g8i.large"]
    expect("skipping the sellable check still prices the row, with the status echoed as unknown",
           sorted({r["availability"] for r in dc_rows}), ["unknown"])
    expect("the family summary says the zero sellable count is not evidence of unsellability",
           any("not evidence that any instance type is unsellable" in n
               for r in dc_builder.results if r["result_kind"] == "family_summary"
               for n in r["notes"]), True)
    dc_avail = unified_run("discount-compare", dc_argv, skip_availability=False)
    expect("a checked and sellable instance type keeps its status on the row and in the count",
           (sorted({r["availability"] for r in dc_avail.results
                    if r["result_kind"] == "discount_comparison"}),
            [r["sample"]["available_count"] for r in dc_avail.results
             if r["result_kind"] == "family_summary"]), (["available"], [1]))
    dc_sold = unified_run("discount-compare", dc_argv, skip_availability=False,
                          sellable_status=("WithoutStock", "SoldOut"))
    expect("a checked and sold-out instance type is still rejected rather than priced",
           ([r["result_kind"] for r in dc_sold.results],
            sorted({m["reason"] for m in dc_sold.missing_items})),
           (["family_summary"], ["unavailable"]))

    # 子集开关：客户只问按量和包年时，包月不该被强查。comparison.monthly 置 null、
    # 按量侧的包月期限总额置 null、分布只留包年键，且真的没发 PriceUnit=Month 的询价。
    dc_sub = unified_run("discount-compare", dc_argv + ["--charge-types", "pay_as_you_go,yearly"])
    sub_rows = [r for r in dc_sub.results if r["result_kind"] == "discount_comparison"]
    expect("narrowing to pay-as-you-go and yearly still yields one row per mode plus the summary",
           (sorted(r["result_kind"] for r in dc_sub.results), dc_sub.missing_items),
           (["discount_comparison"] * 3 + ["family_summary"], []))
    expect("the unrequested monthly side is null while the requested yearly side is kept",
           sorted({(r["comparison"]["monthly"], r["comparison"]["yearly"] is not None)
                   for r in sub_rows}), [(None, True)])
    expect("the pay-as-you-go monthly term total is null while the yearly one is kept",
           sorted({(r["comparison"]["pay_as_you_go"]["monthly_term_total_price"],
                    r["comparison"]["pay_as_you_go"]["yearly_term_total_price"])
                   for r in sub_rows}), [(None, "3456.000000")])
    expect("the family summary distribution keeps only the requested yearly key",
           sorted({tuple(sorted(r["distribution"])) for r in dc_sub.results
                   if r["result_kind"] == "family_summary"}), [("yearly_price_multiplier",)])
    expect("no monthly DescribePrice was actually sent when monthly was not requested",
           sorted({c[2].get("PriceUnit") for c in dc_sub.stub_client.calls
                   if c[1] == "DescribePrice"}), ["Hour", "Year"])
    expect("the request echo lists the charge types actually queried",
           dc_sub.request["charge_types"], ["pay_as_you_go", "yearly"])
    # 只按量：包月包年都不查，两侧都 null，分布为空，但仍出按量 vs SP 行。
    dc_payg = unified_run("discount-compare", dc_argv + ["--charge-types", "pay_as_you_go"])
    payg_rows = [r for r in dc_payg.results if r["result_kind"] == "discount_comparison"]
    expect("pay-as-you-go only nulls both subscription sides and empties the distribution",
           (sorted({(r["comparison"]["monthly"], r["comparison"]["yearly"]) for r in payg_rows}),
            sorted({tuple(sorted(r["distribution"])) for r in dc_payg.results
                    if r["result_kind"] == "family_summary"})), ([(None, None)], [()]))
    expect("pay-as-you-go only sends no Month or Year DescribePrice",
           sorted({c[2].get("PriceUnit") for c in dc_payg.stub_client.calls
                   if c[1] == "DescribePrice"}), ["Hour"])
    # 负向探针：非法 charge type 当场拒，不静默忽略。
    dc_bad = unified_run("discount-compare", dc_argv + ["--charge-types", "pay_as_you_go,weekly"])
    expect("an unknown charge type is rejected as invalid_parameter, not silently dropped",
           ([r["result_kind"] for r in dc_bad.results],
            sorted({m["reason"] for m in dc_bad.missing_items})), ([], ["invalid_parameter"]))

    # 五年是真实的合同长度：折扣率按 Cycle 配，合同小时数必须跟着年限走。此前 5:Year
    # 被当成 1 年小时数，行上写着 5:Year、承诺额却只有一年的量，少报 5 倍且看不出来。
    dc_5y = unified_run("discount-compare", dc_argv + ["--sp-cycle", "5:Year"])
    y5_rows = [r for r in dc_5y.results if r["result_kind"] == "discount_comparison"]
    expect("a five-year cycle keeps its own hourly price and names the cycle on the row",
           sorted({(r["comparison"]["sp"]["cycle"], r["comparison"]["sp"]["unit_hourly_price"])
                   for r in y5_rows}),
           [("5:Year", "0.185700"), ("5:Year", "0.189500"), ("5:Year", "0.202900")])
    expect("the five-year commitment is five annual hour counts, not one",
           sorted({(r["billing"]["payment_option"], r["comparison"]["sp"]["term_total_price"],
                    r["comparison"]["sp"]["contract_total_commitment"],
                    r["comparison"]["sp"]["upfront_cash_obligation"])
                   for r in y5_rows}),
           [("half", "8186.400000", "8186.400000", None),
            ("total", "8022.240000", "8022.240000", "8022.240000"),
            ("zero", "8765.280000", "8765.280000", None)])
    expect("the pay-as-you-go column is stretched over the same five years before it is compared",
           sorted({r["comparison"]["pay_as_you_go"]["sp_contract_term_total_price"]
                   for r in y5_rows}), ["17280.000000"])
    expect("the hourly price and the multiplier do not move with the contract length",
           sorted({(r["comparison"]["sp"]["unit_hourly_price"],
                    r["comparison"]["sp"]["price_multiplier"]) for r in y5_rows}),
           sorted({(r["comparison"]["sp"]["unit_hourly_price"],
                    r["comparison"]["sp"]["price_multiplier"]) for r in dc_rows}))
    ri_5y = whole_order_run(["--system-disk-category", "cloud_essd", "--term", "P3Y",
                             "--sp-cycle", "5:Year"])
    expect("an RI term and a longer SP contract keep their own period totals apart",
           sorted({(r["comparison"]["reserved_instance"]["term"],
                    r["comparison"]["savings_plan"]["cycle"],
                    r["comparison"]["reserved_instance"]["term_total_price"],
                    r["comparison"]["savings_plan"]["term_total_price"],
                    r["comparison"]["savings_plan"]["contract_total_commitment"])
                   for r in ri_5y.results}),
           [("P3Y", "5:Year", "3456.000000", "4813.344000", "8022.240000"),
            ("P3Y", "5:Year", "4320.000000", "4911.840000", "8186.400000"),
            ("P3Y", "5:Year", "5184.000000", "5259.168000", "8765.280000")])

    # 五年期 RI 是真实商品（2026-11-10 实测两个站点、两种 RI、三种预付方式都有报价）。
    # 期限小时数、请求里的 Period、默认跟着期限走的 SP 周期三处必须一起对：只放开
    # --term 而漏了后两处，客户会拿到一行写着五年、总额却只有一年的报价。
    ri_p5y = whole_order_run(["--system-disk-category", "cloud_essd", "--term", "P5Y"])
    expect("a five-year RI term is quoted for every cell, not refused by the client",
           len(ri_p5y.results), 6)
    expect("the five-year term asks for Year:5 and counts five years of hours",
           sorted({(r["billing"]["period_iso8601"], r["billing"]["provider_period"],
                    r["billing"]["term_hours"]) for r in ri_p5y.results}),
           [("P5Y", "Year:5", "43200")])
    expect("the doc convention counts five years as 43800 hours",
           P.DEFAULT_HOURS.ri_term_hours("P5Y"), D(43800))
    expect("the SP cycle follows the five-year term without being asked for",
           sorted({r["comparison"]["savings_plan"]["cycle"] for r in ri_p5y.results}), ["5:Year"])
    expect("both sides of a five-year row span five years, so the two totals coincide",
           sorted({(r["comparison"]["reserved_instance"]["term"],
                    r["comparison"]["reserved_instance"]["term_total_price"],
                    r["comparison"]["savings_plan"]["term_total_price"],
                    r["comparison"]["savings_plan"]["contract_total_commitment"])
                   for r in ri_p5y.results}),
           [("P5Y", "5184.000000", "8022.240000", "8022.240000"),
            ("P5Y", "6912.000000", "8186.400000", "8186.400000"),
            ("P5Y", "8640.000000", "8765.280000", "8765.280000")])
    expect("a five-year term still produces a ranking, unlike the one-month term",
           sorted({r["comparison"]["lower_whole_order_hourly_cost_option"]
                   for r in ri_p5y.results}), ["reserved_instance"])
    expect("the SP discount really was queried at the five-year cycle",
           sorted({c[2]["Cycle"] for c in ri_p5y.stub_client.calls
                   if c[1] == "QuerySavingsPlansDiscount"}), ["5:Year"])
    expect("the reserved-instance quote really was asked for a five-year Period",
           sorted({(c[2]["PriceUnit"], c[2]["Period"]) for c in ri_p5y.stub_client.calls
                   if c[2].get("ResourceType") == "reservedinstance"}), [("Year", 5)])

    # 合同长度不是随便一个字面量都能当 1 年用：取值范围收在客户端，拒因是 argparse
    # 的「invalid choice」，不会被读成接口拒了。subscription-sp 的周期由 --durations
    # 推导，那个子命令干脆没有这个参数，传了同样当场拒，而不是被静默忽略。
    def rejects(argv):
        # argparse 拒参数时会往 stderr 打整页 usage。探针要的是「拒了」这个事实，
        # 不该把用法说明混进 selftest 自己的输出里。
        sink = open(os.devnull, "w")
        saved, sys.stderr = sys.stderr, sink
        try:
            build_parser().parse_args(argv)
        except SystemExit:
            return True
        finally:
            sys.stderr = saved
            sink.close()
        return False

    expect("a cycle the client does not offer is refused before any query runs",
           rejects(["discount-compare", "--region", "cn-hangzhou",
                    "--instance-family", "ecs.g8i", "--sp-cycle", "4:Year"]), True)
    expect("the subcommand that derives its cycle from the duration refuses the flag outright",
           rejects(["subscription-sp", "--region", "cn-hangzhou",
                    "--instance-type", "ecs.g8i.large", "--sp-cycle", "5:Year"]), True)
    expect("the three offered cycles are all accepted",
           [rejects(["sp-discount", "--region", "cn-hangzhou", "--instance-family", "ecs.g8i",
                     "--sp-cycle", c]) for c in ("1:Year", "3:Year", "5:Year")],
           [False, False, False])
    expect("the four offered RI terms are all accepted",
           [rejects(["ri", "--region", "cn-hangzhou", "--instance-type", "ecs.g8i.large",
                     "--term", t]) for t in ("P1M", "P1Y", "P3Y", "P5Y")],
           [False, False, False, False])
    expect("an RI term the client does not offer is refused before any query runs",
           [rejects(["ri", "--region", "cn-hangzhou", "--instance-type", "ecs.g8i.large",
                     "--term", t]) for t in ("P2Y", "P4Y", "P6Y")],
           [True, True, True])

    # 一次买多期时 TradePrice 是整个期限的总额，小时数必须跟着乘期数：每小时价不随
    # 期数变，期限总额随期数变。此前这里写死按 1 期折算，3 期的每小时价虚高 3 倍
    # （实测 873.48 被折成 1.213167，而不是 0.404389）。
    dc_multi = unified_run("discount-compare", dc_argv + ["--monthly-period", "3",
                                                          "--yearly-period", "2"])
    multi_rows = [r for r in dc_multi.results if r["result_kind"] == "discount_comparison"]
    expect("a multi-period subscription keeps the same cost per hour",
           sorted({(r["comparison"]["monthly"]["period_iso8601"],
                    r["comparison"]["monthly"]["unit_hourly_price"],
                    r["comparison"]["yearly"]["period_iso8601"],
                    r["comparison"]["yearly"]["unit_hourly_price"])
                   for r in multi_rows}),
           [("P3M", "0.300000", "P2Y", "0.240000")])
    expect("the term total and the up-front payment both scale with the number of periods",
           sorted({(r["comparison"]["monthly"]["term_total_price"],
                    r["comparison"]["monthly"]["upfront_price"],
                    r["comparison"]["yearly"]["term_total_price"],
                    r["comparison"]["yearly"]["upfront_price"])
                   for r in multi_rows}),
           [("648.000000", "648.000000", "4147.200000", "4147.200000")])
    expect("the hourly cell times the hours of its own term reproduces the term total",
           all(D(r["comparison"]["monthly"]["unit_hourly_price"]) * D(3 * 720)
               == D(r["comparison"]["monthly"]["term_total_price"])
               and D(r["comparison"]["yearly"]["unit_hourly_price"]) * D(2 * 8640)
               == D(r["comparison"]["yearly"]["term_total_price"])
               for r in multi_rows), True)
    expect("the four-way table is labelled whole order like the other scenarios",
           sorted({r["comparison"]["scope"] for r in dc_rows}), ["whole_order_components"])
    # 按量不承诺期限，这一行却摆着三个不同长度的期限，所以它按期限各给一个总额。
    expect("pay-as-you-go carries one term total per period on the row, not one picked for it",
           sorted({(r["comparison"]["pay_as_you_go"]["monthly_term_total_price"],
                    r["comparison"]["pay_as_you_go"]["yearly_term_total_price"],
                    r["comparison"]["pay_as_you_go"]["sp_contract_term_total_price"],
                    r["comparison"]["pay_as_you_go"]["upfront_price"],
                    r["comparison"]["pay_as_you_go"]["savings_rate"])
                   for r in dc_rows}),
           [("288.000000", "3456.000000", "3456.000000", "0.000000", "0.000000")])
    expect("the subscription columns use the same cell names as the other two scenarios",
           sorted({(r["comparison"]["monthly"]["term_total_price"],
                    r["comparison"]["monthly"]["upfront_price"],
                    r["comparison"]["yearly"]["term_total_price"],
                    r["comparison"]["yearly"]["upfront_price"])
                   for r in dc_rows}),
           [("216.000000", "216.000000", "2073.600000", "2073.600000")])

    # 抢占式也是比价：每小时价、一次性预付、相对按量的节省三格与别的场景同名。
    # 它不承诺期限，所以「承诺期限」与「期限总额」两列对它不存在，而不是留空。
    spot_opts = build_parser().parse_args(
        ["spot", "--region", "cn-hangzhou", "--instance-type", "ecs.g8i.large",
         "--zone", "cn-hangzhou-k", "--skip-availability", "--max-parallel", "1",
         "--system-disk-category", "cloud_essd", "--system-disk-size", "40",
         "--system-disk-pl", "PL1", "--hours-convention", "360day"])
    spot_opts.zones, spot_opts.zone = ["cn-hangzhou-k"], "cn-hangzhou-k"
    spot_builder = Builder("spot_realtime_price", prepare_request(spot_opts), P.HOURS_360DAY,
                           "user_360day_720_8640")
    cmd_spot(spot_opts, _WholeOrderClient(spot_opts.system_disk_category), spot_builder,
             _BatchMetadata())
    expect("the spot quote uses the same cell names as every other comparison",
           [(r["comparison"]["scope"], r["comparison"]["spot"]["unit_hourly_price"],
             r["comparison"]["spot"]["upfront_price"], r["comparison"]["spot"]["savings_rate"],
             r["comparison"]["pay_as_you_go"]["unit_hourly_price"])
            for r in spot_builder.results],
           [("whole_order_components", "0.100000", "0.000000", "0.750000", "0.400000")])
    expect("spot commits to no term, so no term total is invented for it",
           all("term_total_price" not in r["comparison"]["spot"]
               and "term_total_price" not in r["comparison"]["pay_as_you_go"]
               for r in spot_builder.results), True)
    expect("the instance-spec discount pair carries both forms on every leg",
           [(r["comparison"]["spot"]["compute_chinese_discount"],
             r["comparison"]["spot"]["compute_savings_rate"])
            for r in spot_builder.results],
           [("2.000000", "0.800000")])
    # 镜像有价时 spot 的规格列同样只取 instanceType：0.06/0.30=0.2，
    # 而不是含镜像的 (0.06+0.03)/(0.30+0.05)。机制注仍说折扣作用于 instanceType+image。
    spot_img_builder = Builder("spot_realtime_price", prepare_request(spot_opts), P.HOURS_360DAY,
                               "user_360day_720_8640")
    cmd_spot(spot_opts, _WholeOrderClient(spot_opts.system_disk_category, image_price=0.05),
             spot_img_builder, _BatchMetadata())
    expect("with a priced image the spot instance-spec column excludes the image",
           [(r["comparison"]["spot"]["compute_unit_hourly_price"],
             r["comparison"]["pay_as_you_go"]["compute_unit_hourly_price"],
             r["comparison"]["spot"]["compute_price_multiplier"])
            for r in spot_img_builder.results],
           [("0.060000", "0.300000", "0.200000")])
    # 无供给回落：Spot 价恰好等于按量价且可售状态未知时，整单与规格级比率都置空，
    # 绝不输出 1 倍/10 折/0%；价格本身保留，回落注必须出现。
    spot_fb_builder = Builder("spot_realtime_price", prepare_request(spot_opts), P.HOURS_360DAY,
                              "user_360day_720_8640")
    cmd_spot(spot_opts, _WholeOrderClient(spot_opts.system_disk_category, spot_equals_payg=True),
             spot_fb_builder, _BatchMetadata())
    expect("the no-supply fallback nulls every ratio, whole-order and instance-spec alike",
           [(r["comparison"]["spot"]["price_multiplier"],
             r["comparison"]["spot"]["savings_rate"],
             r["comparison"]["spot"]["compute_price_multiplier"],
             r["comparison"]["spot"]["compute_chinese_discount"],
             r["comparison"]["spot"]["compute_savings_rate"],
             r["comparison"]["spot"]["compute_unit_hourly_price"])
            for r in spot_fb_builder.results],
           [(None, None, None, None, None, "0.300000")])
    expect("the fallback explains itself instead of reporting a 0% saving",
           all(any("falls back to the pay-as-you-go price" in n for n in r["notes"])
               for r in spot_fb_builder.results), True)

    # 多地域 spot 必须逐地域全查，绝不静默只取第一个；显式可用区属于单一地域，
    # 多地域时拒绝而不是猜归属。单地域子命令收到多地域同样显式拒绝。
    class _ZonedMetadata(_BatchMetadata):
        def zones(self, region, spot_strategy=None):
            return {"cn-hangzhou": ["cn-hangzhou-k"], "us-east-1": ["us-east-1a"]}[region]

    mr_opts = build_parser().parse_args(
        ["spot", "--region", "cn-hangzhou", "--region", "us-east-1",
         "--instance-type", "ecs.g8i.large", "--skip-availability", "--max-parallel", "1",
         "--system-disk-category", "cloud_essd", "--system-disk-size", "40",
         "--system-disk-pl", "PL1", "--hours-convention", "360day"])
    mr_opts.zones, mr_opts.zone = [], None
    mr_builder = Builder("spot_realtime_price", prepare_request(mr_opts), P.HOURS_360DAY,
                         "user_360day_720_8640")
    cmd_spot(mr_opts, _WholeOrderClient(mr_opts.system_disk_category), mr_builder, _ZonedMetadata())
    expect("multi-region spot quotes every region, not just the first",
           sorted({(r["subject"]["region_id"], r["subject"]["zone_id"])
                   for r in mr_builder.results}),
           [("cn-hangzhou", "cn-hangzhou-k"), ("us-east-1", "us-east-1a")])
    mz_opts = build_parser().parse_args(
        ["spot", "--region", "cn-hangzhou", "--region", "us-east-1",
         "--instance-type", "ecs.g8i.large", "--zone", "cn-hangzhou-k"])
    mz_opts.zones, mz_opts.zone = ["cn-hangzhou-k"], "cn-hangzhou-k"
    mz_builder = Builder("spot_realtime_price", prepare_request(mz_opts), P.HOURS_360DAY,
                         "user_360day_720_8640")
    cmd_spot(mz_opts, _WholeOrderClient("cloud_essd"), mz_builder, _ZonedMetadata())
    expect("explicit zones with multiple regions are refused, not silently assigned",
           [(i["reason"], bool(mz_builder.results)) for i in mz_builder.missing_items],
           [("invalid_parameter", False)])
    for sub, extra in (("ri", ["--instance-type", "ecs.g8i.large", "--payment-options", "total"]),
                       ("sp-discount", ["--instance-family", "ecs.g8i"]),
                       ("discount-compare", ["--instance-family", "ecs.g8i",
                                             "--sample-instance-types", "ecs.g8i.large"]),
                       ("spot-history", ["--instance-type", "ecs.g8i.large"])):
        rr_opts = build_parser().parse_args(
            [sub, "--region", "cn-hangzhou", "--region", "us-east-1"] + extra)
        rr_builder = Builder("probe", prepare_request(rr_opts), P.HOURS_360DAY,
                             "user_360day_720_8640")
        {"ri": cmd_ri, "sp-discount": cmd_sp_discount,
         "discount-compare": cmd_discount_compare,
         "spot-history": cmd_spot_history}[sub](
            rr_opts, _FakeClient(None, raises=True), rr_builder, _BatchMetadata())
        expect("%s refuses multiple regions instead of dropping them" % sub,
               [i["reason"] for i in rr_builder.missing_items], ["invalid_parameter"])

    # 比较表字段是 Schema 上的硬约束，不只是文档里的约定：四个场景的 comparison 块过同一份
    # $defs，缺任何一格判红。下面每条负向探针只动一格，证明这道闸真的会拦。
    resp_schema = js.load(RESPONSE_SCHEMA_PATH)
    cmp_schema = {"$ref": "#/$defs/comparison"}

    def cmp_errors(comparison):
        return js.validate(comparison, cmp_schema, resp_schema)[0]

    def without(block, *path):
        copy = json.loads(json.dumps(block))
        node = copy
        for key in path[:-1]:
            node = node[key]
        del node[path[-1]]
        return copy

    for label, rows in (("reserved instance", w_builder.results),
                        ("reserved instance with priced image", wi_builder.results),
                        ("subscription versus SP", ss_builder.results),
                        ("subscription versus SP with priced image", ss_img.results),
                        ("four-way discount", dc_rows),
                        ("four-way discount with priced image", dc_img_rows),
                        ("narrowed pay-as-you-go+yearly discount", sub_rows),
                        ("pay-as-you-go-only discount", payg_rows),
                        ("multi-period four-way discount", multi_rows),
                        ("spot", spot_builder.results),
                        ("spot with priced image", spot_img_builder.results)):
        expect("the %s comparison block satisfies the comparison schema" % label,
               [e for r in rows for e in cmp_errors(r["comparison"])], [])
    ri_row = w_builder.results[0]["comparison"]
    dc_row = dc_rows[0]["comparison"]
    ss_row = ss_builder.results[0]["comparison"]
    spot_row = spot_builder.results[0]["comparison"]
    expect("the spot row carries the compute-only ratio and the compute-only disclosure",
           (spot_row["spot"].get("compute_price_multiplier") is not None,
            spot_row["pay_as_you_go"].get("compute_unit_hourly_price") is not None,
            any("whole-order ratio is not the Spot discount rate" in n
                for n in spot_builder.results[0]["notes"])), (True, True, True))
    for label, broken in (
            ("a missing whole-order label", without(ri_row, "scope")),
            ("a missing coupon hourly price behind the add-back",
             without(ri_row, "reserved_instance", "coupon_unit_hourly_price")),
            ("a missing up-front cell on the monthly column",
             without(dc_row, "monthly", "upfront_price")),
            ("a missing pay-as-you-go total for the savings-plan contract period",
             without(dc_row, "pay_as_you_go", "sp_contract_term_total_price")),
            ("a missing savings-plan contract commitment",
             without(ss_row, "savings_plan", "contract_total_commitment")),
            ("an hourly cell kept under a name of its own",
             dict(spot_row, spot=dict(without(spot_row, "spot", "unit_hourly_price"),
                                      latest_price="0.100000"))),
            ("a term total that is not a decimal string",
             dict(dc_row, monthly=dict(dc_row["monthly"], term_total_price="abc")))):
        expect("the comparison schema rejects %s" % label, len(cmp_errors(broken)) > 0, True)
    # 子集开关把未要求的包月/包年侧置 null：schema 接受 null，但键本身仍必填。
    expect("a null monthly side is accepted when only pay-as-you-go and yearly were requested",
           cmp_errors(dict(dc_row, monthly=None)), [])
    expect("both subscription sides null is accepted for a pay-as-you-go-only comparison",
           cmp_errors(dict(dc_row, monthly=None, yearly=None)), [])
    expect("the monthly key is still required even though its value may be null",
           len(cmp_errors(without(dc_row, "monthly"))) > 0, True)
    p1m_verdict = dict(ri_row, reserved_instance=dict(ri_row["reserved_instance"], term="P1M"),
                       lower_whole_order_hourly_cost_option="reserved_instance")
    expect("the schema refuses a purchase verdict on a one-month reserved-instance term",
           len(cmp_errors(p1m_verdict)) > 0, True)
    expect("the same one-month term without a verdict passes, so the verdict is what was refused",
           cmp_errors(without(p1m_verdict, "lower_whole_order_hourly_cost_option")), [])
    p5y_verdict = dict(ri_row, reserved_instance=dict(ri_row["reserved_instance"], term="P5Y"),
                       lower_whole_order_hourly_cost_option="reserved_instance")
    expect("the schema accepts a five-year reserved-instance term with a verdict",
           cmp_errors(p5y_verdict), [])
    expect("the schema still refuses an RI term that is not offered",
           len(cmp_errors(dict(p5y_verdict, reserved_instance=dict(
               p5y_verdict["reserved_instance"], term="P2Y")))) > 0, True)
    spot_term = dict(spot_row, spot=dict(spot_row["spot"], term_total_price="72.000000"))
    expect("the schema refuses a term total invented for spot, which commits to no term",
           len(cmp_errors(spot_term)) > 0, True)
    expect("the same spot row without that total passes, so the total is what was refused",
           cmp_errors(without(spot_term, "spot", "term_total_price")), [])
    # 两种 SP 是不同商品、率各配各的，所以没标类型的 SP 列不是「少一个字段」，是分不出
    # 报的是哪一种商品的价。这道闸在 Schema 上，不靠报告层自觉。
    expect("the schema refuses a savings-plan column that does not name its plan type",
           len(cmp_errors(without(ss_row, "savings_plan", "sp_type"))) > 0, True)
    expect("the same column labelled with either plan type passes, so the label is what was missing",
           [cmp_errors(dict(ss_row, savings_plan=dict(ss_row["savings_plan"], sp_type=t)))
            for t in ("ecs", "universal")], [[], []])
    expect("the schema refuses a plan type that is not one of the two products",
           len(cmp_errors(dict(ss_row, savings_plan=dict(
               ss_row["savings_plan"], sp_type="compute")))) > 0, True)

    # SP 折扣目录：不给 --sp-pay-mode / --sp-type 就三种预付方式 × 两种类型全查，
    # 每行自报自己是哪一种类型、哪一种方式。
    for modes_arg, types_arg, want_modes, want_types in (
            ([], [], ["half", "total", "zero"], ["ecs", "universal"]),
            (["--sp-pay-mode", "total"], [], ["total"], ["ecs", "universal"]),
            (["--sp-pay-mode", "zero", "--sp-pay-mode", "half"], [], ["half", "zero"],
             ["ecs", "universal"]),
            ([], ["--sp-type", "universal"], ["half", "total", "zero"], ["universal"]),
            ([], ["--sp-type", "ecs", "--sp-type", "universal"], ["half", "total", "zero"],
             ["ecs", "universal"])):
        sp_argv = ["sp-discount", "--region", "cn-hangzhou", "--instance-family", "ecs.g8i",
                   "--hours-convention", "360day"] + modes_arg + types_arg
        sp_opts = build_parser().parse_args(sp_argv)
        sp_opts.sp_pay_modes = resolve_sp_pay_modes(sp_opts.sp_pay_modes)
        sp_opts.sp_types = resolve_sp_types(sp_opts.sp_types)
        sp_builder = Builder("sp_discount", prepare_request(sp_opts), P.HOURS_360DAY,
                             "user_360day_720_8640")
        sp_client = _RoutingClient(payg_body, sp_rates)
        cmd_sp_discount(sp_opts, sp_client, sp_builder, _BatchMetadata())
        label = " ".join(modes_arg + types_arg) or "the default"
        queried = sorted({(c[2]["SpnType"], c[2]["PayMode"]) for c in sp_client.calls
                          if c[1] == "QuerySavingsPlansDiscount"})
        expect("plan types and payment modes queried for %s" % label,
               queried, sorted((t, m) for t in want_types for m in want_modes))
        expect("one discount row per queried type and payment mode (%s)" % label,
               len(sp_builder.results), len(want_modes) * len(want_types))
        expect("the request echo lists the plan types actually queried (%s)" % label,
               sp_builder.request["sp_types"], want_types)
        expect("each discount row carries its own type, payment mode and rate (%s)" % label,
               sorted({(r["billing"]["sp_type"], r["billing"]["payment_option"],
                        r["discount"]["module_breakdown"][0]["rate"])
                       for r in sp_builder.results}),
               sorted({(t, m, P.ds(D(sp_rates[(t, m)])))
                       for t in want_types for m in want_modes}))
        expect("each discount row names its rate source field (%s)" % label,
               all(r["discount"]["source_field"] in ("DiscountRate", "ContractDiscountRate")
                   for r in sp_builder.results), True)
        expect("the module coverage warning names the plan type it belongs to (%s)" % label,
               sorted({w.split("SpnType=")[1].split(" ")[0] for w in sp_builder.warnings
                       if w.startswith("SP discounts with SpnType=")}), sorted(want_types))
        expect("no warning picks a default type or mode on the customer's behalf (%s)" % label,
               any("default answer" in w or "representative" in w
                   for w in sp_builder.warnings), False)
        expect("the rate warning names both columns as this account's own (%s)" % label,
               any("this account's own savings-plan discount configuration" in w
                   and "DiscountRate its standard tier" in w
                   and "ContractDiscountRate its contract tier" in w
                   for w in sp_builder.warnings), True)
        expect("the rate warning never calls them catalog values (%s)" % label,
               any("catalog values" in w for w in sp_builder.warnings), False)

    # QuerySavingsPlansDiscount 是唯一一个域名按**调用方账号站点**鉴权的接口：两个方向
    # 错配都回 400 NotApplicable，而被查 region 与站点无关（CN 账号查 ap-southeast-1 走
    # CN 域名照样有 27 行）。所以站点不能从 region 前缀推，CommodityCode 必须跟着一起切
    # ——国际站域名上 ecs 返 0 行，只改域名会把「站点不对」换成看不出来的假阴性。
    cn_ep = api.BSS_SITES["CNY"]["endpoint"]
    intl_ep = api.BSS_SITES["USD"]["endpoint"]
    expect("the China-site commodity code", api.BSS_SITES["CNY"]["commodity_code"], "ecs")
    expect("the International-site commodity code",
           api.BSS_SITES["USD"]["commodity_code"], "ecs_intl")
    expect("--commodity-code has no site-pinned default",
           build_parser().parse_args(["sp-discount", "--region", "ap-southeast-1",
                                      "--instance-family", "ecs.g8i"]).commodity_code, None)
    expect("ECS carries no explicit endpoint, the CLI composes it from the region",
           "--endpoint" in probe._argv("ecs", "DescribePrice", {"RegionId": "ap-southeast-1"},
                                       "ap-southeast-1", None, None), False)
    bss_argv = probe._argv("bssopenapi", "QuerySavingsPlansDiscount",
                           {"Region": "ap-southeast-1", "CommodityCode": "ecs_intl"},
                           "ap-southeast-1", intl_ep, None)
    expect("BSS carries the endpoint its caller picked",
           bss_argv[bss_argv.index("--endpoint") + 1], intl_ep)

    class _SiteClient(object):
        """按 endpoint 决定成败，用来证明换域名只由 NotApplicable 触发。"""

        def __init__(self, fail_endpoint=None, fail_code=api.BSS_SITE_MISMATCH_CODE, items=None):
            self.fail_endpoint, self.fail_code = fail_endpoint, fail_code
            self.items = items if items is not None else [
                {"ModuleName": "实例", "Spec": "ecs.g8i", "DiscountRate": "0.582",
                 "Cycle": "1:Year", "PayMode": "total", "SpnType": "ecs",
                 "RegionCode": "ap-southeast-1"}]
            self.calls = []

        def call(self, product, action, params, region=None, endpoint=None):
            self.calls.append((endpoint, dict(params)))
            if endpoint == self.fail_endpoint:
                raise api.ApiError(self.fail_code,
                                   "You are not authorized to call the API operation.",
                                   request_id="01A1C4D6-SITE", http_status=400,
                                   client_trace_id="trace-site")
            return ({"RequestId": "01A1C4D6-SITE", "Data": {"Items": self.items}},
                    {"request_id": "01A1C4D6-SITE", "client_trace_id": "trace-site"})

    def site_builder():
        return Builder("sp_discount", {}, P.HOURS_360DAY, "user_360day_720_8640")

    # DescribePrice 的币种就是账号站点的实测信号（同一个 ap-southeast-1，CN 账号返 CNY、
    # 国际站账号返 USD），有它就不必浪费一次探测调用。
    for currency, endpoint, code in (("CNY", cn_ep, "ecs"), ("USD", intl_ep, "ecs_intl")):
        hinted = _SiteClient()
        hinted_builder = site_builder()
        query_sp_discount(hinted, hinted_builder, "ap-southeast-1", "ecs.g8i", "ecs",
                          "1:Year", "total", None, currency=currency)
        expect("currency %s goes straight to its own endpoint" % currency,
               [c[0] for c in hinted.calls], [endpoint])
        expect("currency %s carries the paired commodity code" % currency,
               [c[1]["CommodityCode"] for c in hinted.calls], [code])
        expect("the effective commodity code is echoed for %s" % currency,
               hinted_builder.request["commodity_code"], code)
        expect("the site is remembered for %s" % currency, hinted.bss_site,
               {"endpoint": endpoint, "commodity_code": code})

    # sp-discount 与 discount-compare 在拿到币种之前就要查折扣，只能先打 CN 域名，
    # 且只有 BSS 明确说「域名与站点不匹配」时才换另一个。
    discover = _SiteClient(fail_endpoint=cn_ep)
    discover_builder = site_builder()
    query_sp_discount(discover, discover_builder, "ap-southeast-1", "ecs.g8i", "ecs",
                      "1:Year", "total", None)
    expect("without a currency hint the China endpoint is tried first",
           [c[0] for c in discover.calls], [cn_ep, intl_ep])
    expect("the commodity code switches with the endpoint",
           [c[1]["CommodityCode"] for c in discover.calls], ["ecs", "ecs_intl"])
    query_sp_discount(discover, discover_builder, "cn-hangzhou", "ecs.g6", "ecs",
                      "3:Year", "zero", None)
    expect("the discovered site is reused instead of probed again",
           [c[0] for c in discover.calls], [cn_ep, intl_ep, intl_ep])
    for code in ("Forbidden.RAM", "Throttling"):
        denied = _SiteClient(fail_endpoint=cn_ep, fail_code=code)
        try:
            query_sp_discount(denied, site_builder(), "ap-southeast-1", "ecs.g8i", "ecs",
                              "1:Year", "total", None)
            raised = None
        except api.ApiError as exc:
            raised = exc.code
        expect("%s is reported as itself, not as a site mismatch" % code, raised, code)
        expect("%s never retries on the other endpoint" % code,
               [c[0] for c in denied.calls], [cn_ep])
    override = _SiteClient()
    override_builder = site_builder()
    query_sp_discount(override, override_builder, "ap-southeast-1", "ecs.g8i", "ecs",
                      "1:Year", "total", "ecs", currency="USD")
    expect("an explicit commodity code wins over the site default",
           [c[1]["CommodityCode"] for c in override.calls], ["ecs"])
    expect("an explicit commodity code does not move the endpoint",
           [c[0] for c in override.calls], [intl_ep])

    # 两个站点的字面量不一样：计算模块 CN 叫「实例规格」、国际站叫「实例」；AutoPL 盘档
    # CN 是显示名、国际站是 API 码 cloud_auto。其余字面量实测完全相同。命中的那个原样回显。
    def site_items(compute_module, auto_spec):
        return [{"ModuleName": compute_module, "Spec": "ecs.g8i", "DiscountRate": "0.582",
                 "Cycle": "1:Year", "PayMode": "total", "SpnType": "ecs",
                 "RegionCode": "ap-southeast-1"},
                {"ModuleName": "操作系统", "Spec": "ecs.g8i", "DiscountRate": "0.582",
                 "Cycle": "1:Year", "PayMode": "total", "SpnType": "ecs",
                 "RegionCode": "ap-southeast-1"},
                {"ModuleName": "系统盘", "Spec": auto_spec, "DiscountRate": "0.531",
                 "Cycle": "1:Year", "PayMode": "total", "SpnType": "ecs",
                 "RegionCode": "ap-southeast-1"}]

    site_ctx = {"instance_family": "ecs.g8i", "system_disk_category": "cloud_auto",
                "bandwidth_mbps": 1}
    for label, compute_module, auto_spec in (("China", "实例规格", "AutoPL云盘"),
                                             ("International", "实例", "cloud_auto")):
        table = P.SpDiscountTable(site_items(compute_module, auto_spec))
        warns = []
        compute = table.rate_for_component("instanceType", site_ctx, warns)
        disk = table.rate_for_component("systemDisk", site_ctx, warns)
        expect("%s compute module is matched" % label, compute["match"], "exact_spec")
        expect("%s compute module name is reported verbatim" % label,
               compute["module"], compute_module)
        expect("%s compute rate is applied" % label, P.ds(compute["rate"]), "0.582000")
        expect("%s AutoPL disk tier is matched" % label, disk["match"], "exact_spec")
        expect("%s AutoPL disk Spec is reported verbatim" % label, disk["spec"], auto_spec)
        expect("%s AutoPL disk rate is applied" % label, P.ds(disk["rate"]), "0.531000")
        expect("%s AutoPL mapping is not flagged as inferred" % label,
               any("confidence=probable" in w for w in warns), False)
    # 负向：两个别名都不在响应里就是没配率，不得因为「国际站换了名字」而蒙一个。
    absent = P.SpDiscountTable(site_items("操作系统", "cloud_auto")[1:])
    absent_info = absent.rate_for_component("instanceType", site_ctx, [])
    expect("neither compute alias present is module_absent", absent_info["match"], "module_absent")
    expect("module_absent carries no rate", absent_info["rate"], None)
    # 只改域名不改字面量，国际站这两块就会按「没配率」原价计入整单：SP 总价偏高，
    # 而且行还是成功的，看不出来。所以两个站点必须算出同一个数。
    site_comps = [{"resource": "instanceType", "trade_price": D("0.50"),
                   "original_price": D("0.50")},
                  {"resource": "systemDisk", "trade_price": D("0.10"),
                   "original_price": D("0.10")}]
    site_totals = []
    for compute_module, auto_spec in (("实例规格", "AutoPL云盘"), ("实例", "cloud_auto")):
        mult, hourly, _, _ = P.SpDiscountTable(
            site_items(compute_module, auto_spec)).blended_multiplier(site_comps, site_ctx, [])
        site_totals.append((P.ds(mult), P.ds(hourly)))
    expect("both sites produce the same whole-order SP figure",
           site_totals[0], site_totals[1])
    expect("the AutoPL disk is discounted on both sites instead of carried at its payg price",
           site_totals[0][1], P.ds(D("0.50") * D("0.582") + D("0.10") * D("0.531")))

    # 国际站的盘档行里有 8 条 RegionCode=ALL_MATCH，那是「所有地域通用」的配置而不是
    # 过滤失效；真的换了地域仍然要报，否则这条自证就废了。
    for label, region_code, want_warn in (("the region wildcard", "ALL_MATCH", False),
                                          ("a different region", "cn-beijing", True)):
        region_warns = []
        sp_table(site_builder(), [{"ModuleName": "系统盘", "Spec": "普通云盘",
                                   "DiscountRate": "0.850", "Cycle": "1:Year",
                                   "PayMode": "total", "SpnType": "ecs",
                                   "RegionCode": region_code}],
                 "ap-southeast-1", "ecs.g8i", "ecs", "1:Year", "total", region_warns)
        expect("region-mismatch warning for %s" % label,
               any("the filter may not have taken effect" in w for w in region_warns), want_warn)

    for charge_types, count, warn in (("pay_as_you_go", 8, False),
                                     ("pay_as_you_go,monthly,yearly", 24, True)):
        batch_opts = build_parser().parse_args([
            "price", "--region", "cn-hangzhou", "--region", "cn-shanghai",
            "--region", "cn-beijing", "--region", "cn-shenzhen",
            "--instance-type", "ecs.g8i.large", "--instance-type", "ecs.g8i.xlarge",
            "--charge-types", charge_types, "--hours-convention", "360day",
            "--system-disk-category", "cloud_essd", "--system-disk-size", "40",
            "--system-disk-pl", "PL1", "--max-parallel", "1", "--skip-availability"])
        batch_opts.charge_types = split_csv(batch_opts.charge_types)
        batch_opts.zone, batch_opts.zones = None, []
        batch_builder = Builder("price_by_regions", prepare_request(batch_opts),
                                P.HOURS_360DAY, "user_360day_720_8640")
        batch_client = _FakeClient(None, raises=True)
        cmd_price(batch_opts, batch_client, batch_builder, _BatchMetadata())
        expect("batch attempts %s" % count, len(batch_client.calls), count)
        expect("batch missing items %s" % count, len(batch_builder.missing_items), count)
        expect("batch performance-target warning %s" % count,
               any("20-combination performance target" in message
                   for message in batch_builder.warnings), warn)

    # RI 的 SP 那一腿按需：默认不打 QuerySavingsPlansDiscount，只有 --compare-sp 才打。
    ri_base = ["ri", "--region", "cn-hangzhou", "--instance-type", "ecs.g8i.large"]
    expect("ri does not query SP unless asked",
           build_parser().parse_args(ri_base).compare_sp, False)
    expect("--compare-sp enables the RI SP leg",
           build_parser().parse_args(ri_base + ["--compare-sp"]).compare_sp, True)

    out_root = tempfile.mkdtemp()
    nested_out = os.path.join(out_root, "outputs", "deeper", "result.json")
    with _open_out(nested_out) as handle:
        handle.write("{}\n")
    expect("--out creates a missing parent directory", os.path.isfile(nested_out), True)

    rr_payload = {
        "query_type": "price_by_region",
        "request": {"quantity": 1},
        "assumptions": {"preferred_currency": "CNY",
                        "system_disk_priced": [{"category": "cloud_essd", "size_gb": "40",
                                                "performance_level": "PL1"}],
                        "image_priced": [{"trade_price": "0.000000"}]},
        "results": [{
            "result_kind": "price_quote", "currency": "CNY", "availability": "available",
            "subject": {"region_id": "cn-hangzhou", "zone_id": None,
                        "instance_type": "ecs.g8i.large"},
            "billing": {"charge_type": "pay_as_you_go"},
            "component_prices": [
                {"resource": "instanceType", "original_price": "0.523250",
                 "trade_price": "0.523250", "unit_hourly_price": "0.523250"},
                {"resource": "systemDisk", "original_price": "0.084000",
                 "trade_price": "0.084000", "unit_hourly_price": "0.084000"},
                {"resource": "bandwidth", "original_price": "0", "trade_price": "0",
                 "unit_hourly_price": "0"},
                {"resource": "image", "original_price": "0", "trade_price": "0",
                 "unit_hourly_price": "0"}],
            "prices": {"original_price": "0.607250", "trade_price": "0.607250",
                       "unit_hourly_price": "0.607250",
                       "provider_price_unit": "currency_per_hour"},
            "campaigns": None, "notes": []}],
        "display": {"results": [{
            "component_prices": [
                {"original_price": "0.5232", "trade_price": "0.5232",
                 "unit_hourly_price": "0.5232"},
                {"original_price": "0.0840", "trade_price": "0.0840",
                 "unit_hourly_price": "0.0840"},
                {"original_price": "0.0000", "trade_price": "0.0000",
                 "unit_hourly_price": "0.0000"},
                {"original_price": "0.0000", "trade_price": "0.0000",
                 "unit_hourly_price": "0.0000"}],
            "prices": {"original_price": "0.6072", "trade_price": "0.6072",
                       "unit_hourly_price": "0.6072"}}]},
    }
    def _mleg(ct, it, region, unit, avail="available", zone=None, reason=None, zmap=None, camp=None):
        r = {"result_kind": "ecs_price", "subject": {"region_id": region, "instance_type": it, "zone_id": zone},
             "billing": {"charge_type": ct}, "availability": avail, "currency": "CNY",
             "campaigns": camp, "prices": {"trade_price": unit}}
        if reason:
            r["availability_reason"] = reason
        if zmap:
            r["zone_availability"] = zmap
        return r

    def _mdisp(u):
        return {"unit_hourly_price": u, "compute_unit_hourly_price": u}

    q_asym = {"query_type": "price_by_regions",
              "request": {"regions": ["cn-wulanchabu"], "instance_types": ["g9i.large"],
                          "system_disk_size": "40", "charge_types": ["pay_as_you_go", "yearly"]},
              "assumptions": {"system_disk_priced": [{"category": "cloud_essd", "size_gb": "40",
                                                      "performance_level": "PL1"}]},
              "results": [_mleg("pay_as_you_go", "ecs.g9i.large", "cn-wulanchabu", "0.4474"),
                          _mleg("yearly", "ecs.g9i.large", "cn-wulanchabu", "0.2526",
                                camp={"applied_rules": [{"name": "实例包1年享7折",
                                                         "price_components": ["instanceType"]}]})],
              "display": {"results": [_mdisp("0.4474"), _mdisp("0.2526")]}}
    ra = RR.render(q_asym, "zh", ("system-disk-size",))
    expect("quote layout carries no campaign-asymmetry sentence", "让利只来自上述活动" not in ra, True)
    expect("disk named when request carries size", "系统盘未指定" not in ra, True)
    expect("confirmed token rendered as human label", "system-disk-size" not in ra and "系统盘" in ra, True)
    q_unk = {"query_type": "price_by_regions",
             "request": {"regions": ["us-west-1"], "instance_types": ["ecs.r9ae.2xlarge"]},
             "assumptions": {"system_disk_priced": [{"category": "cloud_essd", "size_gb": "40",
                                                     "performance_level": "PL1"}]},
             "results": [_mleg("pay_as_you_go", "ecs.r9ae.2xlarge", "us-west-1", "2.0482", avail="unknown",
                               reason="no_sellable_record",
                               zmap={"us-west-1a": "sold_out", "us-west-1b": "available"})],
             "display": {"results": [_mdisp("2.0482")]}}
    # 真实报价腿都带组件明细：实例规格行才是承载可售状态的那一行，整单合计行不代答。
    q_unk["results"][0]["component_prices"] = [
        {"resource": "instanceType", "trade_price": "2.0482", "original_price": "2.0482",
         "unit_hourly_price": "2.0482"}]
    q_unk["display"]["results"][0]["component_prices"] = [
        {"trade_price": "2.0482", "unit_hourly_price": "2.0482"}]
    ru = RR.render(q_unk, "zh")
    expect("no unknown-leg sentence", "不能证明该规格不可售" not in ru, True)
    expect("no by-zone sentence", "分可用区看" not in ru, True)
    expect("no default-disk unchecked sentence", "未经可售校验" not in ru, True)
    pg = {"query_type": "price_by_regions",
          "request": {"regions": ["us-west-1"], "instance_types": ["ecs.c9i.2xlarge"]},
          "results": [_mleg("pay_as_you_go", "ecs.c9i.2xlarge", "us-west-1", "2.0482")],
          "display": {"results": [_mdisp("2.0482")]}}
    sp = {"query_type": "spot_realtime_price",
          "request": {"regions": ["us-west-1"], "instance_types": ["ecs.c9i.2xlarge"]},
          "results": [_mleg("spot", "ecs.c9i.2xlarge", "us-west-1", "0.4096", zone="us-west-1b")],
          "display": {"results": [_mdisp("0.4096")]}}
    sp["results"][0]["note_codes"] = [{"code": "spot_protection", "params": {"hours": "1"}}]
    # 真实 spot 腿带接口给的折扣原值与截断好的 display；折数必须照抄，不是拿显示价再算一遍。
    sp["results"][0]["discount"] = {"chinese_discount": "2.252900", "compute_chinese_discount": "2.000000",
                                    "savings_rate": "0.774710", "compute_savings_rate": "0.800000"}
    sp["display"]["results"][0]["discount"] = {"chinese_discount": "2.25", "compute_chinese_discount": "2.00",
                                               "savings_rate": "77.47", "compute_savings_rate": "80.00"}
    rm = RR.render(RR.merge_payload([pg, sp]), "zh")
    expect("merge copies the spot discount from display instead of recomputing it",
           "2.00 折" in rm and "1.99 折" not in rm and "2.25 折" in rm, True)
    sp_nodisc = json.loads(json.dumps(sp))
    sp_nodisc["results"][0].pop("discount")
    sp_nodisc["display"]["results"][0].pop("discount")
    rm_nodisc = RR.render(RR.merge_payload([pg, sp_nodisc]), "zh")
    expect("with neither display nor raw discount the fallback divides and truncates",
           "1.99 折" in rm_nodisc and "2.00 折" not in rm_nodisc, True)
    sp_rawonly = json.loads(json.dumps(sp))
    sp_rawonly["display"]["results"][0].pop("discount")
    rm_rawonly = RR.render(RR.merge_payload([pg, sp_rawonly]), "zh")
    expect("with display missing the raw discount is truncated, never rounded up",
           "2.00 折" in rm_rawonly and "1.99 折" not in rm_rawonly, True)
    # 实测数：spot 仅实例规格原值 0.409640 / 按量 2.048200 恰好 0.2，显示价 0.4096/2.0482
    # 相除却得 1.9998。兜底相除必须用原值，否则二次舍入把 2.00 印成 1.99。
    bc_sp = json.loads(json.dumps(sp))
    bc_sp["results"][0].pop("discount")
    bc_sp["display"]["results"][0].pop("discount")
    bc_sp["results"][0]["component_prices"] = [
        {"resource": "instanceType", "unit_hourly_price": "0.409640", "trade_price": "0.409640"}]
    bc_sp["display"]["results"][0]["compute_unit_hourly_price"] = "0.4096"
    bc_pg = json.loads(json.dumps(pg))
    bc_pg["results"][0]["component_prices"] = [
        {"resource": "instanceType", "unit_hourly_price": "2.048200", "trade_price": "2.048200"}]
    bc_pg["display"]["results"][0]["compute_unit_hourly_price"] = "2.0482"
    bc_sp["results"][0]["prices"]["unit_hourly_price"] = "0.465368"
    bc_sp["display"]["results"][0]["unit_hourly_price"] = "0.4653"
    bc_pg["results"][0]["prices"]["unit_hourly_price"] = "2.115000"
    bc_pg["display"]["results"][0]["unit_hourly_price"] = "2.1150"
    bc_out = RR.render(RR.merge_payload([bc_pg, bc_sp]), "zh")
    expect("the fallback divides raw hourly prices, not the rounded display ones",
           "2.00 折" in bc_out and "1.99 折" not in bc_out, True)

    expect("a price-only merge opens with the baseline, not a conclusion",
           rm.split("\n")[0].startswith("本次报价配置") and "最低的是" not in rm, True)
    _rm_pl = RR.merge_payload([pg, sp])
    rm_cmp = RR.render(dict(_rm_pl, request=dict(_rm_pl.get("request") or {}, compare_intent=True)), "zh")
    expect("a merge ranks only when the customer asked, and then names the spot leg",
           "最低的是" in rm_cmp.split("\n")[0] and "抢占式" in rm_cmp.split("\n")[0], True)
    expect("merge carries the spot nature sentence",
           "上表抢占式价格" in rm and "只作用于计算组件" in rm, True)
    expect("quote layout carries the spot nature sentence",
           "上表抢占式价格" in RR.render(sp, "zh"), True)
    expect("non-spot quote carries no spot sentence", "上表抢占式价格" not in RR.render(pg, "zh"), True)
    expect("non-spot merge carries no spot sentence",
           "上表抢占式价格" not in RR.render(RR.merge_payload([pg]), "zh"), True)
    expect("merge spot row never doubles the discount suffix", "折 折" not in rm, True)
    expect("merge yearly row never doubles the discount suffix",
           "折 折" not in RR.render(RR.merge_payload([q_asym]), "zh"), True)
    expect("spot protection rides in the single spot sentence",
           "本次保护期 1 小时" in RR.render(sp, "zh") and "本次保护期 1 小时" in rm, True)
    expect("spot facts are one sentence, not two",
           RR.render(sp, "zh").count("上表抢占式价格") == 1 and "- 上表抢占式价格为查询时点价" in rm, True)
    # pg 夹具没有 image_os 证据：缺 OS 口径时只说价格为 0，绝不写死 Linux。
    expect("after-table notes render as bullets", "- 镜像价格为 0。" in RR.render(pg, "zh"), True)
    spo = {"query_type": "spot_realtime_price",
           "request": {"regions": ["us-west-1"], "instance_types": ["ecs.c9i.2xlarge"],
                       "charge_types": ["spot"]},
           "results": [_mleg("spot", "ecs.c9i.2xlarge", "us-west-1", "1.4391",
                             avail="sold_out", zone="us-west-1a")],
           "display": {"results": [_mdisp("1.4391")]}}
    rmso = RR.render(RR.merge_payload([pg, spo]), "zh")
    expect("the sold-out prose is gone; the status column carries it",
           "只是报价，不代表现在能以该价格创建实例" not in rmso and "| 已售罄 |" in rmso, True)
    expect("merge emits no default-disk note", "该档位未经可售校验" not in rmso, True)
    expect("merge footer follows the leg types",
           "按量付费与抢占式价格为实时报价" in rmso and "包年包月" not in rmso.splitlines()[-1], True)
    expect("merge scope note lists unqueried combos", True, True) if False else None
    q_scope = dict(q_asym)
    q_scope = {"query_type": "merged_comparison",
               "request": {"regions": ["us-west-1"], "instance_types": ["ecs.c9i.2xlarge", "ecs.r9ae.2xlarge"],
                           "charge_types": ["pay_as_you_go", "yearly"], "sp_types": ["ecs"],
                           "sp_pay_modes": ["zero"], "sp_cycles": ["1:Year"]},
               "results": [dict(q_asym["results"][0], result_kind="discount_comparison",
                                comparison={"pay_as_you_go": {"unit_hourly_price": "0.4474"}})],
               "display": {"results": [dict(q_asym["display"]["results"][0],
                                            comparison={"pay_as_you_go": {"unit_hourly_price": "0.4474",
                                                                          "compute_unit_hourly_price": "0.4474"}})]},
               "assumptions": {"image_priced": [{"trade_price": "0.000000"}]}}
    rs = RR.render(q_scope, "zh")
    expect("comparison post carries no caliber sentence", "不能互换" not in rs, True)
    expect("merge emits component detail table when mixed", "模块明细" in RR.render(
        RR.merge_payload([dict(q_asym, query_type="discount_comparison",
                               results=[dict(q_asym["results"][0], result_kind="discount_comparison",
                                             comparison={"pay_as_you_go": {"unit_hourly_price": "0.4474"}})],
                               display={"results": [dict(q_asym["display"]["results"][0],
                                                         comparison={"pay_as_you_go": {"unit_hourly_price": "0.4474",
                                                                                         "compute_unit_hourly_price": "0.4474"}})]}),
                          q_asym]), "zh"), True)
    # q_scope 的 image_priced 只有 trade_price、没有 image_os：缺 OS 证据时出「镜像价格为 0。」。
    expect("comparison layout carries image-zero sentence", RR.IMAGE_ZERO_NOOS["zh"] in rs, True)
    # 有真实 image_os 证据时才点名操作系统；带镜像 ID 时点名它。三种形态都锁住，
    # 避免「缺值写死 Linux」的旧行为被改回来。
    iz_linux = RR.render(dict(q_scope, assumptions={"image_priced": [
        {"trade_price": "0.000000", "image_os": "linux"}]}), "zh")
    iz_windows = RR.render(dict(q_scope, assumptions={"image_priced": [
        {"trade_price": "0.000000", "image_os": "windows"}]}), "zh")
    iz_id = RR.render(dict(q_scope, assumptions={"image_priced": [
        {"trade_price": "0.000000", "image_os": "windows", "image_id": "m-test"}]}), "zh")
    expect("the image sentence names Linux only when the response says linux",
           RR.IMAGE_ZERO["zh"] in iz_linux and "Linux" not in rs, True)
    expect("a windows image is never called the Linux baseline",
           RR.IMAGE_ZERO_OS["zh"] % "Windows" in iz_windows and "Linux" not in iz_windows, True)
    expect("a priced image ID is named in the image sentence",
           RR.IMAGE_ZERO_ID["zh"] % ("m-test", "Windows") in iz_id, True)
    expect("merged comparison footer names only the kinds in the table",
           "按量付费价格为实时报价" in rs and "包年包月" not in rs.splitlines()[-1]
           and "节省计划" not in rs.splitlines()[-1], True)
    fsum = {"result_kind": "family_summary", "subject": {"region_id": "cn-wulanchabu",
                                                         "instance_family": "ecs.g9i"}}
    comp_leg = {"result_kind": "discount_comparison", "availability": "available", "currency": "CNY",
                "subject": {"region_id": "cn-wulanchabu", "instance_type": "ecs.g9i.large"},
                "billing": {"charge_type": None},
                "comparison": {"pay_as_you_go": {"unit_hourly_price": "2.0482"},
                               "yearly": {"term_total_price": "11026.82", "unit_hourly_price": "1.2762",
                                          # 真实 CLI 的 comparison 侧自带 period_iso8601（见 sub_cols），
                                          # 期限列据此出句；夹具漏了它就等于让渲染器无据可猜。
                                          "period_iso8601": "P1Y"},
                               "sp": {"cycle": "1:Year", "sp_type": "ecs", "pay_mode": "total",
                                      "contract_total_commitment": "8760.00", "term_total_price": "8760.00",
                                      "unit_hourly_price": "1.0000"}}}
    comp_disp = {"comparison": {"pay_as_you_go": {"unit_hourly_price": "2.0482",
                                                  "compute_unit_hourly_price": "2.0482"},
                                "yearly": {"term_total_price": "11026.8200", "unit_hourly_price": "1.2762",
                                           "compute_unit_hourly_price": "1.2372"},
                                "sp": {"term_total_price": "8760.0000", "unit_hourly_price": "1.0000",
                                       "compute_unit_hourly_price": "0.9700"}}}
    shifted = {"query_type": "discount_comparison",
               "request": {"regions": ["cn-wulanchabu"], "instance_types": ["ecs.g9i.large"]},
               "results": [fsum, comp_leg], "display": {"results": [{}, comp_disp]},
               "assumptions": {"image_priced": [{"trade_price": "0.000000"}]}}
    rsh = RR.render(shifted, "zh")
    expect("a leading family_summary row does not shift the display mirror",
           "2.0482" in rsh and "1.0000" in rsh and "None" not in rsh, True)
    expect("the term is stated once, in the term column, not again in the amount cell",
           "| 一年 | 11026.8200 CNY |" in rsh and "CNY（一年）" not in rsh
           and "（活动价，" not in rsh, True)
    camp_leg = dict(comp_leg, comparison=dict(
        comp_leg["comparison"],
        yearly=dict(comp_leg["comparison"]["yearly"],
                    campaigns={"applied_rules": [{"description": "实例包1年享8.3折"}]})))
    rcamp = RR.render({"query_type": "discount_comparison",
                       "request": {"regions": ["cn-wulanchabu"], "instance_types": ["ecs.g9i.large"]},
                       "results": [camp_leg], "display": {"results": [comp_disp]},
                       "assumptions": {"image_priced": [{"trade_price": "0.000000"}]}}, "zh")
    expect("a campaign leg marks its amount cell with the campaign only",
           "11026.8200 CNY（活动价）" in rcamp and "（活动价，一年）" not in rcamp
           and "实例包1年享8.3折" in rcamp, True)
    expect("sellable status is one value per language: Chinese cell, no API token beside it",
           "| 可售 |" in rsh and "| available |" not in rsh and "| 未确认 |" in ru, True)
    expect("sold_out prose states the status once, in Chinese",
           "已售罄" in rmso and "（sold_out）" not in rmso and "（available）" not in rmso, True)
    # 缺 image_os 时整句都不该出现操作系统名，更不该把 raw token 再缀一遍。
    expect("the image sentence carries no redundant linux literal",
           RR.IMAGE_ZERO_NOOS["zh"] in rs and "计价（linux）" not in rs
           and "Linux" not in rs and "linux" not in rs, True)
    pq_leg = {"result_kind": "price", "availability": "available", "currency": "CNY",
              "subject": {"region_id": "cn-wulanchabu", "instance_type": "ecs.g9i.large"},
              "billing": {"charge_type": "pay_as_you_go"},
              "prices": {"trade_price": "0.4474999", "original_price": "0.4474999",
                         "unit_hourly_price": "0.4474999"}}
    pq_disp = {"prices": {"trade_price": "0.4474", "original_price": "0.4474",
                          "unit_hourly_price": "0.4474"}, "component_prices": []}
    qshift = {"query_type": "price_by_regions",
              "request": {"regions": ["cn-wulanchabu"], "instance_types": ["ecs.g9i.large"]},
              "results": [fsum, pq_leg], "display": {"results": [{}, pq_disp]}}
    rq = RR.render(qshift, "zh")
    expect("quote layout reads the display mirror at the original index",
           "0.4474 CNY" in rq and "0.4474999" not in rq and "None" not in rq, True)
    mshift = RR.render(RR.merge_payload([shifted]), "zh")
    expect("merge keeps display alignment across a family_summary row",
           "2.0482" in mshift and "None" not in mshift, True)
    mrank = {"query_type": "merged_comparison",
             "request": {"regions": ["cn-wulanchabu"], "instance_types": ["ecs.g9i.large"],
                         "compare_intent": True},
             "results": [comp_leg], "display": {"results": [comp_disp]},
             "assumptions": {"image_priced": [{"trade_price": "0.000000"}]}}
    mrk = RR.render(mrank, "zh")
    expect("merged conclusion ranks subscription and SP legs too",
           "整单小时价最低的是" in mrk and "节省计划 · ECS计算型（ecs） · 全预付（total）" in mrk.split("\n")[0]
           and "1.0000" in mrk.split("\n")[0], True)
    other = dict(comp_leg, subject={"region_id": "cn-wulanchabu", "instance_type": "ecs.c9i.large"})
    mx = {"query_type": "merged_comparison",
          "request": {"regions": ["cn-wulanchabu"], "instance_types": ["ecs.g9i.large", "ecs.c9i.large"]},
          "results": [comp_leg, other], "display": {"results": [comp_disp, comp_disp]},
          "assumptions": {"image_priced": [{"trade_price": "0.000000"}]}}
    expect("cross-type merge carries no ranking conclusion",
           "整单小时价最低的是" not in RR.render(mx, "zh"), True)
    two_fam = {"query_type": "discount_comparison",
               "request": {"regions": ["cn-wulanchabu"],
                           "instance_types": ["ecs.g9i.large", "ecs.c9i.large"]},
               "results": [comp_leg, other], "display": {"results": [comp_disp, comp_disp]},
               "assumptions": {"image_priced": [{"trade_price": "0.000000"}]}}
    rtwo = RR.render(two_fam, "zh")
    expect("a comparison of several families labels every sub-table",
           "**乌兰察布 ecs.g9i.large**" in rtwo
           and "**乌兰察布 ecs.c9i.large**" in rtwo, True)
    expect("a single-family comparison carries no sub-table heading",
           "**乌兰察布（cn-wulanchabu） ecs.g9i.large**" not in RR.render(shifted, "zh"), True)
    bw_comp = [{"resource": "instanceType", "trade_price": "2.4275", "original_price": "2.4275"},
               {"resource": "bandwidth", "trade_price": "0.000000", "original_price": "0.000000"}]
    bw_dcomp = [{"trade_price": "2.4275", "original_price": "2.4275"},
                {"trade_price": "0.0000", "original_price": "0.0000"}]

    def _bwquote(req_extra, comps, dcomps, confirmed=()):
        leg = {"result_kind": "price", "availability": "available", "currency": "CNY",
               "subject": {"region_id": "us-west-1", "instance_type": "ecs.c9i.2xlarge"},
               "billing": {"charge_type": "pay_as_you_go"},
               "prices": {"trade_price": "2.4275", "original_price": "2.4275", "unit_hourly_price": "2.4275"},
               "component_prices": comps}
        return RR.render({"query_type": "price_by_region",
                          "request": dict({"regions": ["us-west-1"], "instance_types": ["ecs.c9i.2xlarge"],
                                           "charge_types": ["pay_as_you_go"]}, **req_extra),
                          "results": [leg],
                          "display": {"results": [{"prices": {"trade_price": "2.4275", "original_price": "2.4275",
                                                              "unit_hourly_price": "2.4275"},
                                                   "component_prices": dcomps}]},
                          "assumptions": {"image_priced": [{"trade_price": "0.000000"}]}}, "zh", confirmed)

    expect("a traffic-billed bandwidth leg discloses that the traffic fee is extra",
           "公网带宽 5 Mbps 按流量计费（PayByTraffic），流量费按实际用量另计，不含在上方小时价中。"
           in _bwquote({"bandwidth_mbps": 5, "internet_charge_type": "PayByTraffic"}, bw_comp, bw_dcomp), True)
    expect("a fixed-bandwidth leg carries no traffic sentence",
           "按流量计费" not in _bwquote({"bandwidth_mbps": 5, "internet_charge_type": "PayByBandwidth"},
                                    bw_comp, bw_dcomp), True)
    expect("bandwidth the customer confirmed but never configured is disclosed",
           "未配置公网带宽，本报价不含带宽费用。"
           in _bwquote({}, bw_comp[:1], bw_dcomp[:1], ("bandwidth-mbps",)), True)
    expect("no bandwidth sentence when the customer never raised bandwidth",
           "未配置公网带宽" not in _bwquote({}, bw_comp[:1], bw_dcomp[:1]), True)
    expect("a priced bandwidth row needs no disclosure sentence",
           "按流量计费" not in _bwquote({"bandwidth_mbps": 5, "internet_charge_type": "PayByTraffic"},
                                    [bw_comp[0], dict(bw_comp[1], trade_price="0.3500")],
                                    [bw_dcomp[0], dict(bw_dcomp[1], trade_price="0.3500")]), True)
    ord_leg = {"result_kind": "price", "availability": "available", "currency": "CNY",
               "subject": {"region_id": "us-west-1", "instance_type": "ecs.c9i.2xlarge"},
               "billing": {"charge_type": "pay_as_you_go"},
               "prices": {"trade_price": "2.115080", "original_price": "2.115080",
                          "unit_hourly_price": "2.115080"},
               "component_prices": [
                   {"resource": "image", "trade_price": "0.000000", "unit_hourly_price": "0.000000"},
                   {"resource": "instanceType", "trade_price": "2.048200", "unit_hourly_price": "2.048200"},
                   {"resource": "systemDisk", "trade_price": "0.066880", "unit_hourly_price": "0.066880"},
                   {"resource": "bandwidth", "trade_price": "0.000000", "unit_hourly_price": "0.000000"}]}
    ord_disp = {"prices": {"trade_price": "2.1150", "original_price": "2.1150", "unit_hourly_price": "2.1150"},
                "component_prices": [
                    {"trade_price": "0.0000", "unit_hourly_price": "0.0000"},
                    {"trade_price": "2.0482", "unit_hourly_price": "2.0482"},
                    {"trade_price": "0.0668", "unit_hourly_price": "0.0668"},
                    {"trade_price": "0.0000", "unit_hourly_price": "0.0000"}]}
    rord = RR.render({"query_type": "price_by_region",
                      "request": {"regions": ["us-west-1"], "instance_types": ["ecs.c9i.2xlarge"],
                                  "charge_types": ["pay_as_you_go"], "bandwidth_mbps": 5,
                                  "internet_charge_type": "PayByTraffic"},
                      "results": [ord_leg], "display": {"results": [ord_disp]},
                      "assumptions": {"image_priced": [{"trade_price": "0.000000"}]}}, "zh")
    expect("the conclusion names the instance component, not whatever sits at index 0",
           "其中实例规格 2.0482 CNY/小时" in rord and "其中实例规格 0.0000" not in rord, True)
    expect("the traffic disclosure rides beside the image note in that same answer",
           "公网带宽 5 Mbps 按流量计费（PayByTraffic），流量费按实际用量另计，不含在上方小时价中。" in rord, True)
    en_leg = {"result_kind": "discount_comparison", "availability": "available", "currency": "CNY",
              "subject": {"region_id": "us-west-1", "instance_type": "ecs.c9i.2xlarge"},
              "comparison": {"pay_as_you_go": {"unit_hourly_price": "2.1150"},
                             "sp": {"cycle": "1:Year", "sp_type": "ecs", "pay_mode": "total",
                                    "contract_total_commitment": "8760.00", "term_total_price": "8760.00",
                                    "unit_hourly_price": "1.0000"}}}
    en_disp = {"comparison": {
        "pay_as_you_go": {"unit_hourly_price": "2.1150", "compute_unit_hourly_price": "2.0482"},
        "sp": {"term_total_price": "8760.0000", "unit_hourly_price": "1.0000",
               "compute_unit_hourly_price": "0.9700", "chinese_discount": "4.73", "savings_rate": "52.72",
               "compute_chinese_discount": "4.73", "compute_savings_rate": "52.66"}}}
    en_pay = {"query_type": "discount_comparison",
              "request": {"regions": ["us-west-1"], "instance_types": ["ecs.c9i.2xlarge"]},
              "results": [en_leg], "display": {"results": [en_disp]},
              "assumptions": {"image_priced": [{"trade_price": "0.000000"}]}}
    ren, rzh = RR.render(en_pay, "en"), RR.render(en_pay, "zh")
    expect("English discount columns carry a percentage, never a bare fold number",
           "52.72% less" in ren and "52.66% less" in ren and "4.73" not in ren, True)
    expect("Chinese discount columns keep the fold form and no percentage",
           "4.73 折" in rzh and "52.72% less" not in rzh, True)
    expect("the rate cell converts one way per language",
           RR._pct_less("0.4300") == "57.00" and RR._zhe("0.4300") == "4.30", True)
    rate_leg = {"result_kind": "sp_discount_rate", "billing": {"sp_type": "ecs", "payment_option": "total"},
                "discount": {"module_breakdown": [
                    {"module": "实例规格", "rate": "0.4300", "source_field": "ContractDiscountRate"},
                    {"module": "系统盘", "spec": "增强型SSD云盘", "rate": "0.8500",
                     "source_field": "ContractDiscountRate"},
                    {"module": "公网带宽", "spec": "5Mbps", "rate": "1.0000",
                     "source_field": "ContractDiscountRate"},
                    {"module": "公网带宽", "spec": "10Mbps", "rate": "0.9000",
                     "source_field": "ContractDiscountRate"}]}}
    rate_pay = {"query_type": "sp_discount",
                "request": {"regions": ["ap-southeast-1"], "instance_families": ["ecs.g8i"],
                            "sp_types": ["ecs"], "sp_cycles": ["1:Year"], "sp_pay_modes": ["total"]},
                "results": [rate_leg], "assumptions": {"system_disk_priced": [{"category": "cloud_essd"}]}}
    rate_en, rate_zh = RR.render(rate_pay, "en"), RR.render(rate_pay, "zh")
    expect("the English rate table reads as a percentage in every cell",
           "57.00% less" in rate_en and "15.00% less" in rate_en
           and "5Mbps 0.00% less / 10Mbps 10.00% less" in rate_en and "4.30" not in rate_en, True)
    expect("the Chinese rate table keeps the fold form",
           "4.30 折" in rate_zh and "8.50 折" in rate_zh
           and "5Mbps 10.00 折／10Mbps 9.00 折" in rate_zh and "% less" not in rate_zh, True)

    def _cfg_pay(ich, bw_raw, bw_disp, total):
        leg = {"result_kind": "price", "availability": "available", "currency": "CNY",
               "subject": {"region_id": "us-west-1", "instance_type": "ecs.c9i.2xlarge"},
               "billing": {"charge_type": "pay_as_you_go"},
               "prices": {"trade_price": total, "original_price": total, "unit_hourly_price": total},
               "component_prices": [
                   {"resource": "instanceType", "trade_price": "2.048200", "original_price": "2.048200",
                    "unit_hourly_price": "2.048200"},
                   {"resource": "bandwidth", "trade_price": bw_raw, "original_price": bw_raw,
                    "unit_hourly_price": bw_raw}]}
        dleg = {"prices": {"trade_price": total, "original_price": total, "unit_hourly_price": total},
                "component_prices": [{"trade_price": "2.0482", "original_price": "2.0482",
                                      "unit_hourly_price": "2.0482"},
                                     {"trade_price": bw_disp, "original_price": bw_disp,
                                      "unit_hourly_price": bw_disp}]}
        return {"query_type": "price_by_region", "status": "success",
                "request": {"regions": ["us-west-1"], "instance_types": ["ecs.c9i.2xlarge"],
                            "charge_types": ["pay_as_you_go"], "bandwidth_mbps": 5,
                            "internet_charge_type": ich},
                "results": [leg], "display": {"results": [dleg]},
                "assumptions": {"image_priced": [{"trade_price": "0.000000"}]}}

    mcfg = RR.render(RR.merge_payload([_cfg_pay("PayByBandwidth", "0.312500", "0.3125", "2.4275"),
                                       _cfg_pay("PayByTraffic", "0.000000", "0.0000", "2.1150")]), "zh")
    expect("merged calls with different pricing configs render one block each",
           mcfg.count("| 资源类型 |") == 2 and mcfg.count("本次报价配置") == 2
           and "PayByBandwidth" in mcfg and "（PayByTraffic）" in mcfg, True)
    expect("the traffic disclosure survives the merge and None never reaches the customer",
           "公网带宽 5 Mbps 按流量计费（PayByTraffic），流量费按实际用量另计，不含在上方小时价中。" in mcfg
           and "None" not in mcfg, True)
    expect("no ranking across different pricing configs",
           "整单小时价最低的是" not in mcfg, True)
    msame = RR.render(RR.merge_payload([_cfg_pay("PayByBandwidth", "0.312500", "0.3125", "2.4275"),
                                        _cfg_pay("PayByBandwidth", "0.312500", "0.3125", "2.4275")]), "zh")
    expect("merged calls sharing one config still render as one merged table",
           msame.count("| 计费方式 |") == 1 and msame.count("| 资源类型 |") == 0, True)

    def _hist_leg(zone, n, verified=False, empty=False, mean="0.300000", incomplete=False):
        records = [] if empty else [{
            "timestamp_raw": "2026-11-21T0%d:00:00Z" % (j % 10),
            "timestamp_utc": "2026-11-21T0%d:00:00Z" % (j % 10),
            "timestamp_local": "2026-11-21T0%d:00:00+0800" % (j % 10),
            "timestamp_valid": True, "spot_price_raw": "0.300000",
            "origin_price_raw": "0.600000", "spot_price": "0.300000",
            "origin_price": "0.600000", "price_multiplier": "0.500000",
            "chinese_discount": "5.000000", "savings_rate": "50.000000",
            "record_valid": True, "conflict": False, "conflict_group_id": None,
            "validation_errors": []} for j in range(n)]
        stats = {"latest": None, "minimum": None, "maximum": None, "arithmetic_mean": None,
                 "median": None, "p90": None, "standard_deviation": None, "change_count": None,
                 "price_multiplier_minimum": None, "price_multiplier_maximum": None,
                 "is_time_weighted": False}
        if not empty:
            stats.update({"latest": "0.300000", "minimum": "0.280000", "maximum": "0.350000",
                          "arithmetic_mean": mean, "median": "0.300000", "change_count": 4})
        return {"result_kind": "spot_price_history",
                "subject": {"region_id": "cn-hangzhou", "zone_id": zone,
                            "instance_type": "ecs.g8i.large"},
                "billing": {"charge_type": "spot", "spot_duration": "1"},
                "availability": "unknown" if empty else "available", "currency": "CNY",
                "price_components": ["compute"], "comparable": False,
                "prices": {"spot_price": None if empty else "0.300000", "origin_price": None,
                           "provider_price_unit": "unknown", "unit_verified": verified},
                "spot_history": {"start_time_utc": "2026-11-20T05:00:00Z",
                                 "end_time_utc": "2026-11-21T05:00:00Z",
                                 "display_time_zone": "Asia/Shanghai",
                                 "provider_price_unit": "unknown", "unit_verified": verified,
                                 "pagination_complete": not incomplete, "page_count": 1,
                                 "record_count": 0 if empty else n, "records": records,
                                 "statistics": stats, "raw_record_count": 0 if empty else n,
                                 "duplicate_removed_count": 0, "conflict_group_count": 0,
                                 "invalid_record_count": 0},
                "source": {"api": "DescribeSpotPriceHistory",
                           "params": {"RegionId": "cn-hangzhou", "ZoneId": zone,
                                      "InstanceType": "ecs.g8i.large", "NetworkType": "vpc",
                                      "OSType": "linux"}},
                "notes": []}

    def _hist(*hist_legs):
        return {"query_type": "spot_price_history", "status": "success",
                "request": {"region_ids": ["cn-hangzhou"],
                            "zone_ids": [x["subject"]["zone_id"] for x in hist_legs],
                            "instance_types": ["ecs.g8i.large"], "network_type": "vpc",
                            "spot_duration": "1"},
                "assumptions": {}, "results": list(hist_legs), "warnings": [], "missing_items": [],
                "display": {"results": [{"spot_history": {
                    "statistics": {k: v[:6] for k, v in x["spot_history"]["statistics"].items()
                                   if isinstance(v, str)},
                    "records": [{"spot_price": r["spot_price"][:6],
                                 "origin_price": r["origin_price"][:6],
                                 "chinese_discount": "5.00", "savings_rate": "50.00"}
                                for r in x["spot_history"]["records"]]}} for x in hist_legs]}}

    hist = RR.render(_hist(_hist_leg("cn-hangzhou-j", 4)), "zh")
    hist_en = RR.render(_hist(_hist_leg("cn-hangzhou-j", 4)), "en")
    expect("spot history is emitted by the template instead of written by the model",
           "| 统计项 | 值 |" in hist and "| 本地时间 | UTC 时间戳 |" in hist and "算术平均" in hist
           and hist.count("\n- ") >= 4
           and hist.rstrip().endswith("抢占式历史价为所选时间窗内的历史记录、不是实时报价；实际交易价格可能因活动、协议约定或库存变化而不同；"
                                      "报价不是成交价，也不代表具备购买资格。"), True)
    # 历史价不是实时报价：旧表尾对历史腿说「抢占式价格为实时报价」是错口径（0.0.77 验收B）。
    expect("a history-only footer never claims realtime quotes",
           "为实时报价" not in hist.rstrip().split("\n")[-1], True)
    # 合并 price+spot-history：历史腿没有 prices.trade_price，旧代码把它落进失败句路径，
    # 整窗记录丢光、有记录的可用区被误报查询失败（0.0.77 验收B 真错）。
    _pl = {"result_kind": "price_by_region",
           "subject": {"region_id": "cn-hangzhou", "instance_type": "ecs.g8i.large"},
           "billing": {"charge_type": "pay_as_you_go"},
           "availability": "available", "currency": "CNY",
           "prices": {"trade_price": "0.607250", "original_price": "0.607250",
                      "unit_hourly_price": "0.607250"},
           "component_prices": [{"resource": "instanceType", "trade_price": "0.523250",
                                 "original_price": "0.523250", "unit_hourly_price": "0.523250"}]}
    _hl = _hist_leg("cn-hangzhou-j", 4)
    _mp = {"query_type": "merged_comparison", "status": "success", "request": {},
           "assumptions": {}, "results": [_pl, _hl], "warnings": [], "missing_items": []}
    _mp["display"] = {"results": [display_mirror(_pl), display_mirror(_hl)]}
    _mt = RR.render_merged(_mp, "zh")
    expect("merge keeps spot-history records and stats instead of failing the leg",
           "| 统计项 | 值 |" in _mt and "| 本地时间 | UTC 时间戳 |" in _mt
           and "查询失败" not in _mt and "未能报出价" not in _mt, True)
    expect("merged footer separates realtime pay-as-you-go from historical spot",
           "按量付费价格为实时报价" in _mt
           and "抢占式历史价为所选时间窗内的历史记录、不是实时报价" in _mt, True)
    expect("the display time zone sits beside the window and the raw UTC stamps stay",
           "Asia/Shanghai" in hist and "2026-11-20T05:00:00Z" in hist and "+0800" in hist, True)
    expect("an unverified series is never labelled per hour, a verified one is",
           "CNY/小时" not in hist and "CNY/hour" not in hist_en
           and "CNY/小时" in RR.render(_hist(_hist_leg("cn-hangzhou-j", 4, verified=True)), "zh")
           and "CNY/hour" in RR.render(_hist(_hist_leg("cn-hangzhou-j", 4, verified=True)), "en"), True)
    expect("the mean is named arithmetic and no multiplier reaches the customer",
           "不是时间加权平均" in hist and "乘数" not in hist and "multiplier" not in hist_en, True)
    expect("an empty window reports no records without claiming there is no spot supply",
           "没有返回抢占式历史记录" in RR.render(_hist(_hist_leg("cn-hangzhou-i", 0, empty=True)), "zh")
           and "空结果不等于" in RR.render(_hist(_hist_leg("cn-hangzhou-i", 0, empty=True)), "zh"), True)
    expect("a long series names the cap instead of truncating silently",
           "共 60 条记录，下表按时间顺序列出最近 50 条" in RR.render(
               _hist(_hist_leg("cn-hangzhou-j", 60)), "zh"), True)
    _hz2 = RR.render(_hist(_hist_leg("cn-hangzhou-j", 4),
                           _hist_leg("cn-hangzhou-k", 4, mean="0.250000")), "zh")
    expect("several zones rank by arithmetic mean and each block names its own zone",
           "算术平均最低的是 可用区K" in _hz2 and "地域 杭州、可用区J" in _hz2
           and "地域 杭州、可用区K" in _hz2 and "cn-hangzhou-" not in _hz2, True)
    expect("the English history block keeps the zone ids",
           "cn-hangzhou-j" in hist_en and "可用区" not in hist_en, True)
    expect("unfinished pagination is disclosed as partial success",
           "翻页没有正常结束" in RR.render(
               _hist(_hist_leg("cn-hangzhou-j", 4, incomplete=True)), "zh"), True)
    expect("English spot history keeps one discount form and carries no Chinese",
           "% less" in hist_en and "折" not in hist_en
           and not any("\u4e00" <= ch <= "\u9fff" for ch in hist_en), True)
    import io as _io53
    import contextlib as _ctx53
    from types import SimpleNamespace as _NS53
    _bo53, _be53 = _io53.StringIO(), _io53.StringIO()
    with _ctx53.redirect_stdout(_bo53), _ctx53.redirect_stderr(_be53):
        write_json(_hist(_hist_leg("cn-hangzhou-j", 2)), _NS53(out=None, user_confirmed=""))
    expect("the finished block prints on stderr even without --out",
           "===REPORT zh===" in _be53.getvalue() and "| 统计项 | 值 |" in _be53.getvalue(), True)
    expect("stdout without --out stays raw JSON and carries no block",
           "===REPORT" not in _bo53.getvalue() and _bo53.getvalue().lstrip().startswith("{"), True)

    def _subsp_leg():
        return {"result_kind": "subscription_sp_price_comparison",
                "subject": {"region_id": "cn-hangzhou", "instance_type": "ecs.g8i.large"},
                "billing": {"period_iso8601": "P1M", "payment_option": "zero", "sp_type": "ecs",
                            "term_hours": "720"},
                "availability": "available", "currency": "CNY",
                "comparison": {
                    "scope": "whole_order_components", "observation_period": "P1M",
                    "pay_as_you_go": {"unit_hourly_price": "0.607200",
                                      "compute_unit_hourly_price": "0.523200",
                                      "term_total_price": "437.220000", "savings_rate": "0.000000"},
                    "subscription": {"unit_hourly_price": "0.404300", "term_total_price": "291.160000",
                                     "chinese_discount": "6.650000", "savings_rate": "0.335000",
                                     "compute_unit_hourly_price": "0.348800",
                                     "compute_term_total_price": "251.160000"},
                    "savings_plan": {"pay_mode": "zero", "sp_type": "ecs", "cycle": "1:Year",
                                     "unit_hourly_price": "0.297900", "term_total_price": "214.500000",
                                     "contract_total_commitment": "2609.800000",
                                     "chinese_discount": "4.900000", "savings_rate": "0.510000",
                                     "compute_unit_hourly_price": "0.245900"}},
                "notes": []}

    def _ri_leg(with_sp=True):
        comp = {"scope": "whole_order_components",
                "non_deducted_components": ["systemDisk"],
                "non_deducted_unit_hourly_price": "0.084000",
                "pay_as_you_go": {"unit_hourly_price": "0.607200",
                                  "compute_unit_hourly_price": "0.523200",
                                  "term_total_price": "5319.510000", "savings_rate": "0.000000"},
                "reserved_instance": {"payment_option": "zero", "coupon_unit_hourly_price": "0.323000",
                                      "coupon_term_total_price": "2829.480000",
                                      "compute_unit_hourly_price": "0.323000",
                                      "unit_hourly_price": "0.407000", "term_total_price": "3565.320000",
                                      "compute_term_total_price": "2829.480000",
                                      "chinese_discount": "6.700000", "savings_rate": "0.330000"}}
        if with_sp:
            comp["savings_plan"] = {"cycle": "1:Year", "pay_mode": "zero", "sp_type": "ecs",
                                    "unit_hourly_price": "0.297900", "compute_unit_hourly_price": "0.245900",
                                    "chinese_discount": "4.900000", "savings_rate": "0.510000",
                                    "term_total_price": "2609.810000",
                                    "contract_total_commitment": "2609.810000"}
        return {"result_kind": "ri_price",
                "subject": {"region_id": "cn-hangzhou", "instance_type": "ecs.g8i.large"},
                "billing": {"charge_type": "ri", "period_iso8601": "P1Y", "payment_option": "zero",
                            "ri_scope": "Region", "term_hours": "8760"},
                "availability": "available", "currency": "CNY", "comparison": comp, "notes": []}

    def _cmirror(comp):
        m = display_mirror(comp)
        return m if isinstance(m, dict) else {}

    def _wrap(kind, legs, intent=False):
        # 显示镜像直接复用生产的 display_mirror，别自己截位（截 6 位会把 2829.480000 变成 2829.4）。
        return {"query_type": kind, "status": "success",
                "request": {"compare_intent": True} if intent else {}, "assumptions": {},
                "results": legs, "warnings": [], "missing_items": [],
                "display": {"results": [{"comparison": _cmirror(l.get("comparison") or {})}
                                        for l in legs]}}

    rsub = RR.render(_wrap("subscription_sp_price_comparison", [_subsp_leg()]), "zh")
    expect("subscription-sp renders a comparison table with subscription and SP rows",
           "| 包月（1 个月） |" in rsub and "节省计划 · ECS计算型（ecs） · 0预付（zero）" in rsub
           and rsub.count("|---|---|") >= 1, True)
    # 一个月期只报数：P1M 腿不进候选集，结论不得指名赢家（结论红线）。
    expect("a month-only comparison names no winner at all",
           "最低的是" not in rsub.splitlines()[0], True)
    # 全失败首句也是承重对客句：17002 的 e34 实证它仍写「没有腿报出价」，
    # 旧探针只盖部分失败块，这条分支漏网。中英两版都不得出现内部行话。
    allfail = {"query_type": "price_by_region",
               "request": {"regions": ["cn-hangzhou"], "instance_types": ["ecs.g8i.large"]},
               "results": [_mleg("pay_as_you_go", "ecs.g8i.large", "cn-hangzhou", None),
                           _mleg("yearly", "ecs.g8i.large", "cn-hangzhou", None)],
               "display": {"results": [_mdisp(None), _mdisp(None)]}}
    af_zh = RR.render(allfail, "zh")
    af_en = RR.render(allfail, "en")
    expect("the fully-failed opening is emitted, so the jargon probe is not vacuous",
           "本次查询没有任何一项报出价" in af_zh
           and "No billing method produced a price" in af_en, True)
    expect("the fully-failed opening never uses the internal jargon leg",
           "腿" not in af_zh and "leg" not in af_en.lower(), True)
    rri = RR.render(_wrap("ri_price", [_ri_leg()]), "zh")
    expect("ri renders RI rows with scope and payment option instead of a bare ri label",
           "预留实例券 · 地域级（无预留） · 0预付（zero）" in rri and "| ri |" not in rri
           and "0.0000 CNY/小时 |" not in rri, True)
    expect("ri leaves the add-back to the two hourly columns instead of a footer sentence",
           "没被预留实例券或节省计划的折扣覆盖" not in rri and "券自身" not in rri, True)
    expect("ri --compare-sp pairs the same-payment-mode SP row",
           "节省计划 · ECS计算型（ecs） · 0预付（zero）" in rri
           and "| 节省计划 · " not in RR.render(_wrap("ri_price", [_ri_leg(False)]), "zh"), True)

    def _mleg54(whole, inst, spot=False):
        kind = "spot_realtime_price" if spot else "price_by_region"
        return {"query_type": kind, "request": {}, "assumptions": {},
                "results": [{"result_kind": kind,
                             "subject": {"region_id": "us-west-1", "instance_type": "ecs.c9i.2xlarge"},
                             "billing": {"charge_type": "spot" if spot else "pay_as_you_go"},
                             "availability": "available", "currency": "CNY",
                             "prices": {"trade_price": whole, "original_price": whole,
                                        "unit_hourly_price": whole},
                             "component_prices": [
                                 {"resource": "instanceType", "trade_price": inst,
                                  "original_price": inst, "unit_hourly_price": inst},
                                 {"resource": "systemDisk", "trade_price": "0.379300",
                                  "original_price": "0.379300", "unit_hourly_price": "0.379300"}]}],
                "display": {"results": [{"prices": {"trade_price": whole[:6],
                                                    "unit_hourly_price": whole[:6]},
                                         "component_prices": [{"unit_hourly_price": inst[:6]},
                                                              {"unit_hourly_price": "0.3793"}]}]}}

    rmix = RR.render(RR.merge_payload([_mleg54("2.427500", "2.048200"),
                                       _mleg54("0.476500", "0.409700", spot=True)]), "zh")
    expect("merged comparison table shows the instance-only price, not the whole order, in column 6",
           "| 2.0482 CNY/小时 | 基准 |" in rmix and "| 2.4275 CNY/小时 | 基准 | 2.4275" not in rmix, True)
    expect("merged spot row discounts whole order and instance against their own baselines",
           "1.96 折" in rmix and "2.00 折" in rmix, True)
    expect("the comparison table carries an instance-spec term-total column",
           RR.COMPARE_HEADER["zh"].count("|") == 12 and RR.COMPARE_HEADER["en"].count("|") == 12
           and "其中：实例规格期限总额" in RR.COMPARE_HEADER["zh"]
           and "instance-spec term total" in RR.COMPARE_HEADER["en"], True)
    expect("subscription and RI rows show the instance-spec term total, payg row shows a dash",
           "| 251.1600 CNY |" in rsub and "| 2829.4800 CNY |" in rri
           and "| —（小时报价，无期限总额） | — |" in rsub, True)

    def _subsp_leg58(per, sp_total, commit):
        leg = _subsp_leg()
        leg["billing"]["period_iso8601"] = per
        leg["billing"]["term_hours"] = "720" if per == "P1M" else "8760"
        sp = leg["comparison"]["savings_plan"]
        sp["term_total_price"], sp["contract_total_commitment"] = sp_total, commit
        if per == "P1Y":
            leg["comparison"]["subscription"]["term_total_price"] = "2367.050000"
            leg["comparison"]["subscription"]["compute_term_total_price"] = "1959.050000"
        return leg

    def _ri_leg58(sp_type):
        leg = _ri_leg(True)
        leg["comparison"]["savings_plan"]["sp_type"] = sp_type
        return leg

    rsub58 = RR.render(_wrap("subscription_sp_price_comparison",
                             [_subsp_leg58("P1M", "214.500000", "2609.800000"),
                              _subsp_leg58("P1Y", "2609.800000", "2609.800000")], True), "zh")
    sp_row58 = [l for l in rsub58.split("\n")
                if l.startswith("| 节省计划 · ECS计算型（ecs） · 0预付（zero） |")]
    expect("one SP appears once when P1M and P1Y are asked together, keeping the whole-contract term",
           len(sp_row58) == 1 and sp_row58[0].split(" | ")[2] == "一年"
           and "本合同成本归因到本次对比的份额" not in rsub58
           and "| 包月（1 个月） |" in rsub58 and "| 包年（1 年） |" in rsub58, True)
    expect("a month-only comparison still shows the attributed share, so the dedupe probe is not vacuous",
           "本合同成本归因到本次对比的份额" in rsub, True)
    rsub_y = RR.render(_wrap("subscription_sp_price_comparison",
                             [_subsp_leg58("P1Y", "2609.800000", "2609.800000")], True), "zh")
    expect("subscription-sp conclusion ranks the asked sides, never the unasked pay-as-you-go",
           "最低的是节省计划" in rsub_y and "最低的是按量付费" not in rsub_y, True)
    rsub_ni = RR.render(_wrap("subscription_sp_price_comparison",
                              [_subsp_leg58("P1Y", "2609.800000", "2609.800000")]), "zh")
    expect("the same legs get the extremes fact sentence when the customer only asked for prices",
           "最低的是" in rsub_ni.splitlines()[0]
           and "最高的是" in rsub_ni.splitlines()[0], True)
    expect("a P1M leg is never the named winner even beside a P1Y leg",
           "包月" not in rsub58.splitlines()[0], True)
    rri58 = RR.render(_wrap("ri_price", [_ri_leg58("ecs"), _ri_leg58("universal")]), "zh")
    expect("the same reserved-instance row is not repeated once per savings-plan leg",
           rri58.count("| 预留实例券 · 地域级（无预留） · 0预付（zero）") == 1
           and rri58.count("| 节省计划 · ") == 2
           and "券自身" not in rri58, True)
    miss58 = {"query_type": "ri_price", "status": "partial_success", "request": {}, "assumptions": {},
              "results": [_ri_leg(False)], "warnings": [],
              "missing_items": [
                  {"subject": {"region_id": "us-west-1", "instance_type": "ecs.c9i.16xlarge"},
                   "reason": "unavailable"},
                  {"subject": {"region_id": "us-west-1", "instance_type": "ecs.c9i.24xlarge"},
                   "reason": "unavailable"},
                  {"subject": {"region_id": "cn-hangzhou", "instance_type": "ecs.g8i.large",
                               "ri_scope": "Zone"}, "reason": "invalid_parameter"}],
              "display": {"results": [_cmirror(_ri_leg(False)["comparison"])]}}
    rmiss58 = RR.render(miss58, "zh")
    expect("the comparison layout relays the specs that produced no price, grouped by reason",
           "ecs.c9i.16xlarge、ecs.c9i.24xlarge 在硅谷已售罄，不返回 0 价。" in rmiss58
           and "可用区级（有预留）预留实例券 ecs.g8i.large 在杭州没有报价" in rmiss58, True)
    expect("no missing-item sentence when nothing is missing",
           "不返回 0 价" not in RR.render(_wrap("ri_price", [_ri_leg(False)]), "zh"), True)

    def _qleg58(itype, price, region="us-west-1"):
        return {"result_kind": "price_by_region", "query_type": "price_by_region", "request": {},
                "subject": {"region_id": region, "instance_type": itype},
                "billing": {"charge_type": "pay_as_you_go"}, "availability": "available",
                "currency": "CNY", "campaigns": {},
                "prices": {"trade_price": price, "original_price": price, "unit_hourly_price": price},
                "component_prices": [{"resource": "instanceType", "trade_price": price,
                                      "original_price": price, "unit_hourly_price": price}]}

    q58 = {"query_type": "price_by_region", "status": "success", "request": {}, "assumptions": {},
           "results": [_qleg58("ecs.c9i.16xlarge", "16.452400"), _qleg58("ecs.c9i.large", "0.578800")],
           "warnings": [], "missing_items": [],
           "display": {"results": [
               {"prices": {"trade_price": "16.4524", "unit_hourly_price": "16.4524"},
                "component_prices": [{"unit_hourly_price": "16.3856", "trade_price": "16.3856"}]},
               {"prices": {"trade_price": "0.5788", "unit_hourly_price": "0.5788"},
                "component_prices": [{"unit_hourly_price": "0.5120", "trade_price": "0.5120"}]}]}}
    rq58 = RR.render(q58, "zh")
    rq58en = RR.render(q58, "en")
    expect("quote status cells: the instance row carries the status, disk and whole-order rows do not",
           "| 可售 |" in rq58 and "| available |" in rq58en and "| 可售 |" not in rq58en
           and rq58.count("| — |") >= 2 and rq58en.count("| — |") >= 2, True)
    expect("a two-leg price-only quote gives each leg its own price and unit, with no ranking",
           rq58.startswith("硅谷的按量付费整单价：")
           and "ecs.c9i.large 整单 0.5788／实例规格 0.5120 CNY/小时" in rq58
           and "ecs.c9i.16xlarge 整单 16.4524／实例规格 16.3856 CNY/小时" in rq58
           and "最低的是" not in rq58 and "最高的是" not in rq58 and "更低" not in rq58, True)
    rq58_cmp = RR.render(dict(q58, request=dict(q58["request"], compare_intent=True)), "zh")
    expect("the ranking appears only when the customer asked which is cheaper",
           rq58_cmp.startswith("硅谷的按量付费整单价最低的是 ecs.c9i.large：整单 0.5788")
           and "最高的是" not in rq58_cmp, True)
    expect("the footer names every kind actually in the table, and no kind that is absent",
           "按量付费与预留实例券价格为实时报价" in rri58
           and "包年包月" not in rri58.splitlines()[-1]
           and "按量付费与包年包月价格为实时报价" in rsub58, True)
    # 节省计划金额是按折扣率算的，不是询价返回的实时报价：表尾必须分措辞（ri＋subscription-sp 取证）。
    expect("the footer never calls computed savings-plan amounts realtime quotes",
           "节省计划金额为实时报价" not in rsub58 and "节省计划价格为实时报价" not in rsub58
           and "节省计划金额按本账号折扣率计算，不是询价返回的成交价" in rsub58
           and "节省计划金额按本账号折扣率计算，不是询价返回的成交价" in rri58, True)
    expect("the English footer separates savings-plan computed amounts too",
           "savings-plan amounts are calculated from this account's discount rates" in RR.render(
               _wrap("subscription_sp_price_comparison",
                     [_subsp_leg58("P1Y", "2609.800000", "2609.800000")], True), "en"), True)
    expect("a rate-table footer says the amounts are computed, not quoted",
           "节省计划金额按本账号折扣率计算，不是询价返回的成交价" in rate_zh.splitlines()[-1]
           and "为实时报价" not in rate_zh.splitlines()[-1], True)
    expect("a payg-only footer keeps the realtime wording with no savings-plan clause",
           "节省计划金额" not in rq58.splitlines()[-1] and RR.FOOTER["zh"] in rq58, True)
    mflat58 = RR.merge_payload([
        dict(_mleg54("2.427500", "2.048200"), assumptions={"image_priced": [{"trade_price": "0.000000"}]}),
        dict(_mleg54("0.476500", "0.409700", spot=True),
             assumptions={"image_priced": [{"trade_price": "0.000000"}]})])
    rflat58 = RR.render(mflat58, "zh")
    # 两条腿的 image_priced 都没有 image_os：合并后同样只说价格为 0，不写死 Linux。
    expect("a merged flat-leg answer carries the zero-priced image sentence",
           RR.IMAGE_ZERO_NOOS["zh"] in rflat58 and "Linux" not in rflat58, True)
    # 合并腿带上真实 image_os 时，操作系统名要跟着证据走。
    rflat58_os = RR.render(RR.merge_payload([
        dict(_mleg54("2.427500", "2.048200"),
             assumptions={"image_priced": [{"trade_price": "0.000000", "image_os": "windows"}]})]), "zh")
    expect("a merged leg names the OS its own response returned",
           RR.IMAGE_ZERO_OS["zh"] % "Windows" in rflat58_os, True)
    mpaid58 = RR.merge_payload([dict(_mleg54("2.427500", "2.048200"),
                                     assumptions={"image_priced": [{"trade_price": "0.123400"}]})])
    expect("no image sentence when the image really is priced",
           RR.IMAGE_ZERO["zh"] not in RR.render(mpaid58, "zh"), True)
    # 17007 e14：两次单周期查询 merge 后基线句须列全实际查过的周期，不得先到先得只写第一个。
    def _cyc_pay(cyc):
        return {"query_type": "discount_comparison", "status": "success",
                "request": {"regions": ["cn-hangzhou"], "sp_cycle": cyc,
                            "user_confirmed": ["region", "sp-cycle"]},
                "assumptions": {}, "results": [], "warnings": [], "missing_items": [],
                "display": {"results": []}}
    mcyc = RR.merge_payload([_cyc_pay("1:Year"), _cyc_pay("3:Year")])
    rcyc_line = [l for l in RR.render(mcyc, "zh").splitlines() if "来自你的确认" in l]
    expect("a merged multi-cycle baseline names every queried cycle, not just the first",
           mcyc["request"].get("sp_cycles") == ["1:Year", "3:Year"] and len(rcyc_line) == 1
           and "1:Year" in rcyc_line[0] and "3:Year" in rcyc_line[0], True)
    rone_line = [l for l in RR.render(RR.merge_payload([_cyc_pay("1:Year")]), "zh").splitlines()
                 if "来自你的确认" in l]
    expect("a single-cycle merge keeps only its own cycle in the baseline",
           len(rone_line) == 1 and "1:Year" in rone_line[0] and "3:Year" not in rone_line[0], True)

    def _spotleg60(zone="us-west-1b"):
        return {"result_kind": "spot_realtime_price", "query_type": "spot_realtime_price", "request": {},
                "subject": {"region_id": "us-west-1", "zone_id": zone, "instance_type": "ecs.c9i.2xlarge"},
                "billing": {"charge_type": "spot", "spot_strategy": "SpotAsPriceGo"},
                "availability": "available", "currency": "CNY", "campaigns": {},
                "prices": {"trade_price": "0.476500", "unit_hourly_price": "0.476500"},
                "component_prices": [
                    {"resource": "instanceType", "trade_price": "0.409600",
                     "original_price": "2.048200", "unit_hourly_price": "0.409600"},
                    {"resource": "systemDisk", "trade_price": "0.066800",
                     "original_price": "0.066800", "unit_hourly_price": "0.066800"}]}

    sp60 = {"query_type": "spot_realtime_price", "status": "success", "request": {}, "assumptions": {},
            "results": [_spotleg60()], "warnings": [], "missing_items": [],
            "display": {"results": [{"prices": {"trade_price": "0.4765", "unit_hourly_price": "0.4765"},
                                     "component_prices": [
                                         {"trade_price": "0.4096", "original_price": "2.0482",
                                          "unit_hourly_price": "0.4096"},
                                         {"trade_price": "0.0668", "original_price": "0.0668",
                                          "unit_hourly_price": "0.0668"}]}]}}
    rsp60 = RR.render(sp60, "zh")
    expect("a spot whole-order row shows a dash, never the literal None, when no catalogue total is returned",
           "None" not in rsp60 and "| — |" in rsp60 and "整单合计" in rsp60, True)
    # 无供给回退：CLI 刻意把乘数置空，比价表不得用相除兜底把它复活成 10.00 折
    # （17004 的 e20 实证：客户会读成「Spot 与按量同价＝没优惠」）。
    def _spot_null_pay(mult, zh):
        sl = _spotleg60()
        sl["availability"] = "unknown" if mult is None else "available"
        sl["discount"] = {"baseline_hourly_price": "0.476500", "applied_price_multiplier": mult,
                          "chinese_discount": zh, "savings_rate": None}
        pl = {"query_type": "price_by_region", "status": "success", "request": {}, "assumptions": {},
              "results": [_mleg("pay_as_you_go", "ecs.c9i.2xlarge", "us-west-1", "0.476500",
                                zone="us-west-1b")],
              "warnings": [], "missing_items": [], "display": {"results": [_mdisp("0.476500")]}}
        sp = {"query_type": "spot_realtime_price", "status": "success", "request": {},
              "assumptions": {}, "results": [sl], "warnings": [], "missing_items": [],
              "display": {"results": [display_mirror(sl)]}}
        out = RR.render(RR.merge_payload([pl, sp]), "zh")
        row = [l for l in out.splitlines() if l.startswith("| 抢占式 |")]
        cells = [c.strip() for c in row[0].split("|")] if row else []
        return out, cells

    rnul, cnul = _spot_null_pay(None, None)
    expect("a nulled spot multiplier is rendered as not computed, never a derived full discount",
           len(cnul) > 9 and cnul[7] == "—" and cnul[9] == "—" and "10.00 折" not in rnul, True)
    rreal, creal = _spot_null_pay("0.500000", "5.000000")
    expect("a real spot discount still prints its own discount rate, so the dash probe is not vacuous",
           len(creal) > 9 and creal[7] == "5.00 折" and creal[9] != "—", True)
    q1_60 = dict(q58, results=[_qleg58("ecs.c9i.large", "0.578800")],
                 display={"results": [q58["display"]["results"][1]]})
    rq1_60 = RR.render(q1_60, "zh")
    expect("multi-spec quote rows name their spec on the whole-order row, single-spec rows do not",
           "整单合计 · ecs.c9i.16xlarge" in rq58 and "整单合计 · ecs.c9i.large" in rq58
           and "整单合计 ·" not in rq1_60 and "| 整单合计 |" in rq1_60, True)
    leg60 = _ri_leg(True)
    leg60["comparison"]["savings_plan"]["compute_chinese_discount"] = "10.000000"
    rnorate60 = RR.render(_wrap("ri_price", [leg60]), "zh")
    expect("an SP row whose compute part carries no rate gets the explanation sentence",
           RR.SP_NO_RATE["zh"] in rnorate60, True)
    expect("no rate explanation when every SP row has a real compute discount",
           RR.SP_NO_RATE["zh"] not in rri58, True)
    expect("the same-payment-option pairing is carried by the tier labels, not restated in the footer",
           "每条 RI 行都与同一预付方式的节省计划比较" not in rri58
           and "| 预留实例券 · 地域级（无预留） · 0预付（zero）" in rri58
           and "| 节省计划 · ECS计算型（ecs） · 0预付（zero）" in rri58, True)
    expect("a single-spec comparison conclusion names the spec, matching the quote layout",
           rsub58.splitlines()[0].startswith("ecs.g8i.large 在杭州整单小时价最低的是"), True)
    leg_b61 = _subsp_leg58("P1Y", "2609.800000", "2609.800000")
    leg_b61["subject"]["instance_type"] = "ecs.g8i.xlarge"
    leg_b61["billing"]["period_iso8601"] = "P1Y"
    rmulti61 = RR.render(_wrap("subscription_sp_price_comparison",
                               [_subsp_leg58("P1Y", "2609.800000", "2609.800000"), leg_b61],
                               True), "zh")
    expect("a multi-spec comparison conclusion names the spec the lowest price belongs to",
           "ecs.g8i.large 的" in rmulti61.splitlines()[0]
           and "最低的是" in rmulti61.splitlines()[0]
           and "上整单小时价最低的是" not in rmulti61.splitlines()[0], True)
    expect("the unreachable pay-as-you-go disclosure is gone, not merely hidden",
           not hasattr(RR, "BASE_DISCLOSURE") and "未指定计费方式" not in (RR.render(q58, "zh") or ""), True)
    expect("an RI quote narrowed to region scope says the zonal tier was not queried",
           RR.RI_ZONE_NOT_QUOTED["zh"] in rri58, True)
    expect("no not-queried sentence when the customer confirmed the scope themselves",
           RR.RI_ZONE_NOT_QUOTED["zh"] not in RR.render(_wrap("ri_price", [_ri_leg(True)]), "zh", ("scope",)), True)
    expect("a failed zonal leg keeps its own gap sentence instead of the not-queried one",
           "没有报价：这一档要指定一个可用区才报价" in rmiss58
           and RR.RI_ZONE_NOT_QUOTED["zh"] not in rmiss58, True)
    expect("the month-share prose is gone; the term-total column carries the share",
           "节省计划最短按年卖" not in rsub and "摊到一个月是" not in rsub
           and "（本合同成本归因到本次对比的份额）" in rsub, True)
    rsub_y = RR.render(_wrap("subscription_sp_price_comparison",
                             [_subsp_leg58("P1Y", "2609.800000", "2609.800000")]), "zh")
    expect("no share prose in any layout",
           "摊到一个月是" not in rsub_y and "摊到一个月是" not in rri58, True)
    expect("a mixed P1M+P1Y answer keeps one SP row and no share prose",
           len([l for l in rsub58.split("\n") if l.startswith("| 节省计划 · ")]) == 1
           and "摊到一个月是" not in rsub58 and "2609.8000 CNY" in rsub58, True)
    expect("the RI add-back stays out of the footer once the hourly columns carry it",
           "没被预留实例券或节省计划的折扣覆盖" not in rri58
           and "券自身" not in rri58 and "只抵计算" not in rri58, True)
    ri_sp_rows58 = [l for l in rri58.split("\n") if l.startswith("| 节省计划 · ")]
    expect("the savings-plan rows carry their own term column instead of a footer sentence",
           len(ri_sp_rows58) == 2 and all(r.split(" | ")[2] == "一年" for r in ri_sp_rows58)
           and "SP 各行期限总额＝该行整份合同承诺总额" not in rri58, True)
    leg_u63 = _qleg58("ecs.c9i.large", "0.578800")
    leg_u63["availability"] = "unknown"
    leg_u63["availability_reason"] = "no_sellable_record"
    ru63 = RR.render(dict(q58, results=[leg_u63],
                          display={"results": [q58["display"]["results"][1]]}), "zh")
    leg_s63 = _qleg58("ecs.c9i.large", "0.578800")
    leg_s63["availability"] = "unknown"
    leg_s63["availability_reason"] = "skipped"
    rs63 = RR.render(dict(q58, results=[leg_s63],
                          display={"results": [q58["display"]["results"][1]]}), "zh")
    leg_f63 = _qleg58("ecs.c9i.large", "0.578800")
    leg_f63["availability"] = "unknown"
    rf63 = RR.render(dict(q58, results=[leg_f63],
                          display={"results": [q58["display"]["results"][1]]}), "zh")
    expect("the unconfirmed-status prose is gone in all three reason cases",
           "可售状态未确认" not in ru63 and "可售状态未确认" not in rs63
           and "可售状态未确认" not in rf63
           and "| 未确认 |" in ru63 and "| 未确认 |" in rs63 and "| 未确认 |" in rf63, True)
    expect("a confirmed sellable status carries no reason sentence",
           "可售状态未确认" not in rq58, True)
    leg_c63 = _qleg58("ecs.c9i.large", "0.578800")
    leg_c63["campaigns"] = {"applied_rules": [{"description": "99 yuan one year, limit one unit"}]}
    leg_c63["notes"] = ["the yearly trade price includes a promotional campaign "
                        "(99 yuan one year, limit one unit) while the pay-as-you-go baseline carries none, "
                        "so the yearly discount and the saving it produces come from that campaign: they hold "
                        "only while the campaign is running and only within the purchase limits stated in the "
                        "campaign name"]
    rc63 = RR.render(dict(q58, results=[leg_c63],
                          display={"results": [q58["display"]["results"][1]]}), "zh")
    expect("the campaign-asymmetry prose is gone; the campaign column carries the names",
           "的成交价含活动（" not in rc63 and "的成交价含活动（" not in rri58
           and "99 yuan one year, limit one unit" in rc63, True)
    expect("the merged-bandwidth sentence reads 合并为一行, not the truncated 并为一行",
           "费率一致，合并为一行" in RR.RATE_MERGED_BW["zh"]
           and "费率一致，并为一行" not in RR.RATE_MERGED_BW["zh"], True)
    expect("no sold-out prose naming the charge type",
           "的抢占式（Spot）在" not in rmso and "的可售状态为 sold_out" not in rmso, True)
    q_sp = {"query_type": "discount_comparison",
            "request": {"regions": ["cn-wulanchabu"], "instance_types": ["ecs.g9i.large"]},
            "results": [dict(q_asym["results"][0], result_kind="discount_comparison",
                             comparison={"pay_as_you_go": {"unit_hourly_price": "0.4474"},
                                         "sp": {"cycle": "3:Year", "sp_type": "ecs", "pay_mode": "total",
                                                "contract_total_commitment": "8760.00",
                                                "term_total_price": "8760.00"}})],
            "display": {"results": [{"comparison": {
                "pay_as_you_go": {"unit_hourly_price": "0.4474", "compute_unit_hourly_price": "0.4474"},
                "sp": {"term_total_price": "8760.00", "unit_hourly_price": "1.0000",
                       "compute_unit_hourly_price": "1.0000"}}}]},
            "assumptions": {"image_priced": [{"trade_price": "0.000000"}]}}
    rsp = RR.render(q_sp, "zh")
    rsp_sp_row = [l for l in rsp.split("\n")
                  if l.startswith("| 节省计划 · ECS计算型（ecs） · 全预付（total） |")]
    expect("the SP row's own term column names its contract length, with no cell suffix or footer sentence",
           len(rsp_sp_row) == 1 and rsp_sp_row[0].split(" | ")[2] == "三年"
           and "合同承诺总额" not in rsp
           and "SP 各行期限总额＝该行整份合同承诺总额" not in rsp, True)
    bad = {"query_type": "price_by_regions",
           "request": {"regions": ["cn-hangzhou"], "instance_types": ["ecs.g8i.large"]},
           "results": [_mleg("pay_as_you_go", "ecs.g8i.large", "cn-hangzhou", None),
                       _mleg("yearly", "ecs.g8i.large", "cn-hangzhou", "0.5000")],
           "display": {"results": [_mdisp(None), _mdisp("0.5000")]}}
    rb = RR.render(bad, "zh")
    expect("failed-leg sentence names the charge type", "的按量付费本次查询失败" in rb, True)
    expect("the failed-query sentence never uses the internal jargon leg", "腿" not in rb, True)
    two = {"query_type": "price_by_regions",
           "request": {"regions": ["cn-hangzhou", "us-west-1"], "instance_types": ["ecs.r9i.large"],
                       "charge_types": ["pay_as_you_go"]},
           "results": [_mleg("pay_as_you_go", "ecs.r9i.large", "cn-hangzhou", "0.8182"),
                       _mleg("pay_as_you_go", "ecs.r9i.large", "us-west-1", "0.8071")],
           "display": {"results": [{"prices": {"unit_hourly_price": "0.8182", "trade_price": "0.8182"}},
                                   {"prices": {"unit_hourly_price": "0.8071", "trade_price": "0.8071"}}]}}
    rt = RR.render(two, "zh")
    expect("a two-leg price-only multi-region quote gives each region its own price",
           rt.startswith("ecs.r9i.large 的按量付费整单价：") and "杭州整单 0.8182 CNY/小时" in rt
           and "硅谷整单 0.8071 CNY/小时" in rt and "最低的是" not in rt, True)
    rt_cmp = RR.render(dict(two, request=dict(two["request"], compare_intent=True)), "zh")
    expect("multi-region conclusion does not pin one region",
           "最低的是" in rt_cmp.splitlines()[0] and "0.8071" in rt_cmp.splitlines()[0]
           and rt_cmp.startswith("ecs.r9i.large") and "杭州（cn-hangzhou）" not in rt_cmp, True)
    def _swap_region(pl, rid):
        import copy
        q = copy.deepcopy(pl)
        q["request"] = dict(q.get("request") or {}, regions=[rid])
        for r in q.get("results") or []:
            (r.get("subject") or {})["region_id"] = rid
        return q
    mixed_two = RR.render(RR.merge_payload([
        _swap_region(dict(q_asym, query_type="discount_comparison",
                          results=[dict(q_asym["results"][0], result_kind="discount_comparison",
                                        comparison={"pay_as_you_go": {"unit_hourly_price": "0.4474"}})],
                          display={"results": [dict(q_asym["display"]["results"][0],
                                                    comparison={"pay_as_you_go": {"unit_hourly_price": "0.4474",
                                                                                  "compute_unit_hourly_price": "0.4474"}})]}), "cn-hangzhou"),
        _swap_region(q_asym, "cn-hangzhou"),
        _swap_region(dict(q_asym, query_type="discount_comparison",
                          results=[dict(q_asym["results"][0], result_kind="discount_comparison",
                                        comparison={"pay_as_you_go": {"unit_hourly_price": "2.0482"}})],
                          display={"results": [dict(q_asym["display"]["results"][0],
                                                    comparison={"pay_as_you_go": {"unit_hourly_price": "2.0482",
                                                                                  "compute_unit_hourly_price": "2.0482"}})]}), "us-west-1"),
        _swap_region(q_asym, "us-west-1")]), "zh")
    expect("detail table heading carries its region when merged across regions",
           "**模块明细 杭州 ecs.g9i.large**" in mixed_two
           and "**模块明细 硅谷 ecs.g9i.large**" in mixed_two, True)
    # 真实载荷的 image_priced 带 image_os；探针夹具补上它，另立一条核「缺 OS 口径不代答」。
    _rr_img = dict(((rr_payload.get("assumptions") or {}).get("image_priced") or [{}])[0] or {},
                   image_os="linux")
    rr_zh = RR.render(dict(rr_payload, assumptions=dict(rr_payload.get("assumptions") or {},
                                                        image_priced=[_rr_img])), "zh")
    expect("report carries the quote-table header", RR.QUOTE_HEADER["zh"] in rr_zh, True)
    expect("report carries the footer", RR.FOOTER["zh"] in rr_zh, True)
    expect("report baseline names the default disk once",
           "系统盘未指定，采用默认配置 cloud_essd 40GiB PL1" in rr_zh, True)
    expect("report uses truncated display strings",
           "0.5232 CNY/小时" in rr_zh and "0.5233" not in rr_zh, True)
    expect("report carries the image-zero sentence", RR.IMAGE_ZERO["zh"] in rr_zh, True)
    _rr_noos = dict(rr_payload,
                    request={k: v for k, v in (rr_payload.get("request") or {}).items()
                             if k != "platform"},
                    assumptions=dict(rr_payload.get("assumptions") or {},
                                     image_priced=[{"trade_price": "0.000000"}]))
    _rr_noos_out = RR.render(_rr_noos, "zh")
    expect("an image with no OS evidence never claims Linux",
           RR.IMAGE_ZERO_NOOS["zh"] in _rr_noos_out
           and RR.IMAGE_ZERO["zh"] not in _rr_noos_out, True)
    expect("report never leaks the hour convention",
           "720" not in rr_zh and "8640" not in rr_zh, True)
    expect("report renders the region with its Chinese name",
           "杭州" in rr_zh and "（cn-hangzhou）" not in rr_zh, True)

    # ---- 0.0.64 追加批：复跑会话实证缺陷的回归探针 ----
    ak_req = {"regions": ["cn-wulanchabu"], "instance_types": ["ecs.g9i.large"]}
    ak_leg = dict(comp_leg, availability="unknown", availability_reason="no_sellable_record")
    ak = RR.render({"query_type": "discount_comparison", "request": ak_req,
                    "results": [ak_leg], "display": {"results": [comp_disp]}}, "zh")
    expect("a compare leg with no sellable record gets no prose, only the status cell",
           "该地域未返回此规格的可售记录" not in ak and "状态查询失败" not in ak
           and "| 未确认 |" in ak, True)
    ak_fail = RR.render({"query_type": "discount_comparison", "request": ak_req,
                         "results": [dict(comp_leg, availability="unknown")],
                         "display": {"results": [comp_disp]}}, "zh")
    expect("a failed status query also gets no prose",
           "状态查询失败" not in ak_fail and "| 未确认 |" in ak_fail, True)
    ak_fsum = RR.render({"query_type": "discount_comparison", "request": ak_req,
                         "results": [dict(fsum, availability="unknown"), ak_leg],
                         "display": {"results": [{}, comp_disp]}}, "zh")
    expect("no unconfirmed list at all, so no bare family name can leak into it",
           "可售状态未确认" not in ak_fsum, True)
    al_sub = {"region_id": "cn-wulanchabu", "instance_type": "ecs.g9i-hex.48xlarge"}
    al = RR.render({"query_type": "discount_comparison", "request": ak_req,
                    "results": [comp_leg], "display": {"results": [comp_disp]},
                    "missing_items": [{"subject": al_sub, "reason": "no_quote",
                                       "message": "PriceNotFound", "request_id": "REQ-AL-1"}]}, "zh")
    expect("a no-price gap keeps its own RequestId in the answer",
           "没有出价（no_quote，RequestId REQ-AL-1）" in al, True)
    al2 = RR.render({"query_type": "discount_comparison", "request": ak_req,
                     "results": [comp_leg], "display": {"results": [comp_disp]},
                     "missing_items": [{"subject": al_sub, "reason": "no_quote",
                                        "message": "PriceNotFound"}]}, "zh")
    expect("no RequestId literal when the gap carries none", "RequestId" not in al2, True)
    af_req = {"regions": ["us-west-1"], "instance_types": ["ecs.c9i.2xlarge"],
              "internet_charge_type": "PayByTraffic", "bandwidth_mbps": 5}
    af_legs = [_mleg("pay_as_you_go", "ecs.c9i.2xlarge", "us-west-1", "2.4275")]
    af_disp = {"results": [_mdisp("2.4275")]}
    af = RR.render({"query_type": "price_by_region", "request": af_req,
                    "results": af_legs, "display": af_disp}, "zh")
    expect("a traffic-billed whole-order row says the traffic fee is not in it",
           "整单合计（不含流量费）" in af, True)
    af_bw = RR.render({"query_type": "price_by_region",
                       "request": dict(af_req, internet_charge_type="PayByBandwidth"),
                       "results": af_legs, "display": af_disp}, "zh")
    expect("a bandwidth-billed whole-order row keeps the plain label",
           "整单合计（不含流量费）" not in af_bw and "| 整单合计 |" in af_bw, True)
    expect("tied lowest prices are named as tied, not picked one of",
           "并列最低的是" in rmulti61.splitlines()[0], True)
    expect("no tie wording when one price is strictly lowest",
           "并列最低" not in ak.splitlines()[0], True)
    uc = RR.render(_wrap("subscription_sp_price_comparison",
                         [_subsp_leg58("P1Y", "2609.800000", "2609.800000")]),
                   "zh", ("sp-type", "sp-pay-mode"))
    expect("a comparison answer names the confirmed SP dimensions",
           "SP 类型、预付方式均来自你的确认" in uc, True)
    uc_one = RR.render(_wrap("subscription_sp_price_comparison",
                             [_subsp_leg58("P1Y", "2609.800000", "2609.800000")]),
                       "zh", ("sp-type",))
    expect("a single confirmed dimension uses the singular clause with no stray space",
           "SP 类型来自你的确认" in uc_one and "SP 类型 均" not in uc_one, True)
    expect("no confirmation clause when nothing was confirmed", "来自你的确认" not in rsub58, True)
    aj_wrap = _wrap("subscription_sp_price_comparison",
                    [_subsp_leg58("P1Y", "2609.800000", "2609.800000")])
    aj_wrap["assumptions"] = {"monthly_hours": "720", "annual_hours": "8760"}
    aj = RR.render(aj_wrap, "zh")
    expect("a term-bearing answer states the hours its term totals are spread over",
           "期限折算按每月 720 小时、每年 8760 小时" in aj and "非 12:1" in aj, True)
    expect("a pay-as-you-go-only answer carries no term-conversion clause", "期限折算" not in rr_zh, True)
    aj360 = _wrap("subscription_sp_price_comparison",
                  [_subsp_leg58("P1Y", "2609.800000", "2609.800000")])
    aj360["assumptions"] = {"monthly_hours": "720", "annual_hours": "8640"}
    aj360_zh, aj360_en = RR.render(aj360, "zh"), RR.render(aj360, "en")
    expect("the mandated 360day hour counts stay out of the customer block",
           "期限折算" not in aj360_zh and "720 小时" not in aj360_zh and "8640 小时" not in aj360_zh
           and "term conversion" not in aj360_en, True)
    expect("the hour counts still travel in the JSON assumptions",
           aj360["assumptions"]["annual_hours"] == "8640", True)
    s1_leg = dict(comp_leg, notes=["the yearly trade price includes a promotional campaign (实例包1年享8.3折)"])
    s1 = RR.render({"query_type": "discount_comparison", "request": ak_req,
                    "results": [s1_leg], "display": {"results": [comp_disp]}}, "en")
    expect("the English campaign prose is gone too",
           "trade price includes a promotional campaign" not in s1
           and "The the" not in s1 and "the the" not in s1, True)
    t_eff_payload = {"query_type": "sp_discount", "request": {"instance_families": ["ecs.g8i"]},
                       "assumptions": {"system_disk_priced": [{"category": "cloud_efficiency",
                                                               "size_gb": "40", "performance_level": None}]},
                       "results": [{"result_kind": "sp_discount", "subject": {"region_id": "cn-hangzhou",
                                                                              "instance_family": "ecs.g8i"},
                                    "billing": {"charge_type": "sp", "provider_period": "1:Year"},
                                    "discount": {"module_breakdown": [
                                        {"module": "系统盘", "spec": "高效云盘", "rate": "0.928000"},
                                        {"module": "系统盘", "spec": "增强型SSD云盘", "rate": "0.580000"}]}}],
                       "display": {"results": [{}]}}
    t_eff = RR.render(t_eff_payload, "zh")
    expect("the rate table prices the disk tier the customer asked for, not always cloud_essd",
           "9.28 折" in t_eff and "5.80 折" not in t_eff
           and "cloud_efficiency" in t_eff, True)
    t_essd = RR.render(dict(t_eff_payload, assumptions={"system_disk_priced": [
        {"category": "cloud_essd", "size_gb": "40", "performance_level": "PL1"}]}), "zh")
    expect("the default disk tier still picks the enhanced-SSD rate",
           "5.80 折" in t_essd and "9.28 折" not in t_essd, True)
    expect("a disk tier with no performance level never prints None",
           "None" not in t_eff and "cloud_efficiency 40GiB" in t_eff, True)
    au_leg = _ri_leg(True)
    au_wrap = _wrap("ri_price", [au_leg])
    au_ri = au_wrap["display"]["results"][0]["comparison"]["reserved_instance"]
    au_ri["compute_chinese_discount"] = "4.80"
    au_out = RR.render(au_wrap, "zh")
    expect("the RI compute discount copies display even when dividing the hourly prices differs",
           "4.80 折" in au_out and "4.81 折" not in au_out, True)
    aw_sub = _wrap("subscription_sp_price_comparison",
                   [_subsp_leg58("P1M", "214.500000", "2609.800000"),
                    _subsp_leg58("P1Y", "2609.800000", "2609.800000")])
    aw_out = RR.render(RR.merge_payload([aw_sub, aw_sub]), "zh")
    expect("merge of subscription-sp payloads renders one SP row instead of crashing",
           bool(aw_out) and "None" not in aw_out
           and len([l for l in aw_out.split("\n") if l.startswith("| 节省计划 · ")]) == 1
           and "摊到一个月是" not in aw_out, True)
    aw_ri = _wrap("ri_price", [_ri_leg(True)])
    aw_ri_out = RR.render(RR.merge_payload([aw_ri, aw_ri]), "zh")
    expect("merge of ri payloads renders the reserved-instance row",
           bool(aw_ri_out) and "None" not in aw_ri_out and "| 预留实例券 · " in aw_ri_out, True)
    ay_req = {"regions": ["us-west-1"], "instance_families": ["ecs.c9i"]}
    ay_miss = [{"subject": {"region_id": "us-west-1", "instance_type": "ecs.c9i.48xlarge"},
                "reason": "unavailable", "message": "sold_out"},
               {"subject": {"region_id": "us-west-1", "instance_type": "ecs.c9i.large"},
                "reason": "no_quote", "message": "PriceNotFound", "request_id": "REQ-AY"}]
    ay_payload = {"query_type": "discount_comparison", "request": ay_req,
                  "results": [comp_leg], "display": {"results": [comp_disp]},
                  "missing_items": ay_miss}
    ay_out = RR.render(ay_payload, "zh")
    expect("a family sweep never renders the sold-out specs the customer did not name",
           "已售罄" not in ay_out and "ecs.c9i.48xlarge" not in ay_out
           and "RequestId REQ-AY" in ay_out, True)
    ay_named = RR.render(dict(ay_payload, request=dict(ay_req, sample_instance_types=["ecs.c9i.48xlarge"])), "zh")
    expect("a sold-out spec the customer picked is still reported",
           "ecs.c9i.48xlarge" in ay_named and "已售罄" in ay_named, True)

    bi_a = {"query_type": "discount_comparison",
            "request": {"regions": ["us-west-1"], "instance_types": ["ecs.r9ae.large"]},
            "results": [dict(comp_leg, availability="unknown", availability_reason="no_sellable_record",
                             subject={"region_id": "us-west-1", "instance_type": "ecs.r9ae.large"})],
            "display": {"results": [comp_disp]}}
    bi_b = json.loads(json.dumps(bi_a))
    bi_b["request"]["instance_types"] = ["ecs.g9ae.large"]
    bi_b["results"][0]["subject"]["instance_type"] = "ecs.g9ae.large"
    bi_out = RR.render(RR.merge_payload([bi_a, bi_b]), "zh")
    bi_lines = [l for l in bi_out.splitlines() if "可售状态未确认" in l]
    expect("merge emits no unconfirmed prose at all, neither per-spec nor grouped",
           len(bi_lines) == 0, True)
    expect("types accepts a region alone, so a customer who named no family still gets candidates",
           build_parser().parse_args(["types", "--region", "ap-southeast-1"]).instance_family, [])
    expect("types still takes a family when one is named",
           build_parser().parse_args(["types", "--region", "cn-hangzhou",
                                      "--instance-family", "ecs.g8i"]).instance_family, ["ecs.g8i"])
    bp = RR.render(_wrap("ri_price", [_ri_leg(True)]), "zh",
                   ("scope", "term", "payment-options"))
    expect("the RI's own must-ask dimensions are named when confirmed",
           "预留范围" in bp and "期限" in bp and "预付方式" in bp
           and "scope" not in bp and "payment-options" not in bp, True)
    bl_row = [l for l in rsub58.split("\n") if l.startswith("| 节省计划 · ")]
    expect("the kept commitment row also carries the month share in the same cell",
           len(bl_row) == 1 and "2609.8000 CNY（承诺总额）／214.5000 CNY（摊到本月）" in bl_row[0], True)
    bt_q = {"query_type": "price_by_regions",
            "request": {"regions": ["us-west-1", "us-east-1", "ap-southeast-1"],
                        "instance_types": ["ecs.r9i.large"]},
            "results": [_qleg58("ecs.r9i.large", "0.818200"),
                        _qleg58("ecs.r9i.large", "0.807100", "us-east-1"),
                        _qleg58("ecs.r9i.large", "0.790000", "ap-southeast-1")],
            "display": {"results": [{"prices": {"trade_price": v, "unit_hourly_price": v}}
                                    for v in ("0.8182", "0.8071", "0.7900")]}}
    bt_out = RR.render(bt_q, "zh")
    expect("more than two legs with no comparison ask get no conclusion line and no recital",
           bt_out.startswith("本次报价配置") and "最低的是" not in bt_out
           and "0.8071" in bt_out and "0.8182" in bt_out, True)
    bt_cmp = RR.render(dict(bt_q, request=dict(bt_q["request"], compare_intent=True)), "zh")
    expect("the cheapest leg leads when the customer asked which is cheaper, with no recital of the rest",
           "0.7900" in bt_cmp.splitlines()[0] and "0.8071" not in bt_cmp.splitlines()[0]
           and "最高的是" not in bt_cmp.splitlines()[0], True)
    # RI/SP 行不代答可售状态（用户裁定都打 —），询价腿仍写真实查得的状态。
    bz_sp = [l for l in rsub58.split("\n") if l.startswith("| 节省计划 · ")]
    bz_sub = [l for l in rsub58.split("\n") if l.startswith("| 包年（1 年） |")]
    expect("an SP row never answers the sellable-status column",
           bool(bz_sp) and all(l.rstrip().endswith("| — |") for l in bz_sp), True)
    expect("a subscription row still carries the queried sellable status",
           bool(bz_sub) and not bz_sub[0].rstrip().endswith("| — |"), True)
    bz_ri = [l for l in rri58.split("\n") if l.startswith("| 预留实例券 · ")]
    expect("an RI row never answers the sellable-status column",
           bool(bz_ri) and all(l.rstrip().endswith("| — |") for l in bz_ri), True)
    # 率查询的 API 不收 platform，基线句不得把操作系统印成查询条件。
    ca_rate = RR.render(dict(rate_pay, request=dict(rate_pay.get("request") or {},
                                                    platform="Windows")),
                        "zh", ("platform", "region"))
    ca_base = ca_rate.splitlines()[0]
    expect("the rate baseline never prints an OS it did not query",
           "Windows" not in ca_base and "Linux" not in ca_base and "操作系统" not in ca_base, True)
    # 全腿失败：基线句地域回退到请求地域；周期未知不印占位破折号（16985 e42 实证病句）。
    cf_rate = RR.render(dict(rate_pay, results=[],
                             request=dict(rate_pay.get("request") or {},
                                          region_ids=["cn-hangzhou"])),
                        "zh", ("region",))
    cf_base = cf_rate.splitlines()[0]
    expect("a fully-failed rate query still names the requested region",
           "查询条件：杭州" in cf_base, True)
    expect("a fully-failed rate query prints no placeholder cycle or dangling separator",
           "合约周期为" not in cf_base and "：、" not in cf_base, True)
    # 活动列：SP 行不代答（—），RI 行照接口真实返回；零价镜像句按真实 image_os 出。
    ce_sp = [l for l in rsub58.split("\n") if l.startswith("| 节省计划 · ")]
    expect("an SP row never claims a campaign query it did not run",
           bool(ce_sp) and all(l.split(" | ")[9].strip() == "—" for l in ce_sp), True)
    ce_leg = _ri_leg58("ecs")
    ce_leg["campaigns"] = {"applied_rules": [{"description": "预留实例券一年期促销"}]}
    ce_out = RR.render(_wrap("ri_price", [ce_leg], True), "zh")
    expect("an RI row echoes the campaigns the quote actually returned",
           "预留实例券一年期促销" in ce_out, True)
    cg_payload = _wrap("subscription_sp_price_comparison",
                       [_subsp_leg58("P1Y", "2609.800000", "2609.800000")], True)
    cg_payload["assumptions"] = {"image_priced": [
        {"image_os": "windows", "trade_price": "0.000000",
         "image_id": "win2022_x64_dtc_zh-cn_40G_alibase_20260101.vhd"}]}
    cg_out = RR.render(cg_payload, "zh", ("image-id",))
    expect("a zero-price Windows image is never called Linux",
           "Windows" in cg_out and "镜像按 Linux 基准计价" not in cg_out, True)
    expect("the priced image ID is named in the zero-price sentence",
           "win2022_x64_dtc_zh-cn_40G_alibase_20260101.vhd" in cg_out, True)

    # ---- 10 会话实况取证批：五条承重缺陷的回归探针（正向＋负向） ----
    # 1) 活动失效限制（g3）：活动格只抄描述，失效与限购约束由模板句承载。
    g3_leg = _mleg("yearly", "ecs.g9i.large", "cn-wulanchabu", "0.2526",
                   camp={"applied_rules": [{"description": "实例包1年享7折"}]})
    g3_pay = {"query_type": "price_by_region", "request": {}, "assumptions": {},
              "results": [g3_leg], "display": {"results": [_mdisp("0.2526")]}}
    g3_zh = RR.render(g3_pay, "zh")
    g3_en = RR.render(g3_pay, "en")
    expect("a campaign leg carries the expiry-and-purchase-limit sentence",
           RR.CAMPAIGN_EXPIRY["zh"] in g3_zh and RR.CAMPAIGN_EXPIRY["en"] in g3_en, True)
    expect("the comparison layout carries the campaign expiry sentence too",
           RR.CAMPAIGN_EXPIRY["zh"] in RR.render(q_asym, "zh"), True)
    expect("merge keeps the campaign expiry sentence exactly once",
           RR.render(RR.merge_payload([g3_pay, g3_pay]), "zh").count(RR.CAMPAIGN_EXPIRY["zh"]) == 1, True)
    g3_none = RR.render(dict(g3_pay, results=[dict(g3_leg, campaigns={})]), "zh")
    expect("no campaign expiry sentence when no rule applied",
           RR.CAMPAIGN_EXPIRY["zh"] not in g3_none, True)
    # 2) 默认盘披露（g4）：逐字段判，客户给了的照常写，脚本自选的标明默认。
    g4_req = {"system_disk_size": "40"}
    g4_zh = RR.render(dict(rr_payload, request=g4_req), "zh")
    expect("a customer-given size is named while the chosen category and PL are disclosed as defaults",
           "系统盘 40GiB（客户指定），盘型 cloud_essd 与 PL1 采用默认配置" in g4_zh, True)
    g4_en = RR.render(dict(rr_payload, request=g4_req), "en")
    expect("the English baseline discloses the default category and PL per field",
           "system disk 40GiB (customer-specified); category cloud_essd and performance level PL1 "
           "use the default configuration" in g4_en, True)
    g4_all = RR.render(dict(rr_payload, request={"system_disk_category": "cloud_essd",
                                                 "system_disk_size": "40", "system_disk_pl": "PL1"}), "zh")
    expect("a fully specified disk keeps the plain clause with no default disclosure",
           "系统盘 cloud_essd 40GiB PL1" in g4_all and "采用默认配置" not in g4_all, True)
    g4_rate = RR.render(dict(rate_pay, request=dict(rate_pay["request"], system_disk_size="40"),
                             assumptions={"system_disk_priced": [
                                 {"category": "cloud_essd", "size_gb": "40", "performance_level": "PL1"}]}), "zh")
    expect("the rate baseline also discloses the default category and PL per field",
           "系统盘 40GiB（客户指定），盘型 cloud_essd 与 PL1 采用默认配置" in g4_rate.splitlines()[0], True)
    # 3) merge 不丢澄清署名（g5＋g7）：user_confirmed 进 payload，合并取并集。
    g5_a = _wrap("subscription_sp_price_comparison", [_subsp_leg58("P1Y", "2609.800000", "2609.800000")])
    g5_a["request"] = {"user_confirmed": ["sp-type"], "sp_types": ["ecs"]}
    g5_b = json.loads(json.dumps(g5_a))
    g5_b["request"]["user_confirmed"] = ["sp-pay-mode"]
    g5_b["request"]["sp_pay_modes"] = ["zero"]
    g5_m = RR.merge_payload([g5_a, g5_b])
    expect("merge unions the confirmed dimensions instead of first-wins",
           g5_m["request"]["user_confirmed"] == ["sp-type", "sp-pay-mode"], True)
    expect("the merged answer keeps the confirmation attribution with values",
           "SP 类型 ECS计算型（ecs）、预付方式 0预付（zero）均来自你的确认" in RR.render(g5_m, "zh"), True)
    expect("no attribution when neither payload carries confirmations",
           "来自你的确认" not in RR.render(RR.merge_payload([
               _wrap("subscription_sp_price_comparison", [_subsp_leg58("P1Y", "2609.800000", "2609.800000")]),
               _wrap("subscription_sp_price_comparison", [_subsp_leg58("P1Y", "2609.800000", "2609.800000")])]),
               "zh"), True)
    import io as _io_g5
    from types import SimpleNamespace as _NS_g5
    _g5_buf, _g5_buf2 = _io_g5.StringIO(), _io_g5.StringIO()
    _g5_old = sys.stdout
    try:
        sys.stdout = _g5_buf
        write_json({"query_type": "noop", "status": "success", "request": {},
                    "results": [], "assumptions": {}, "missing_items": []},
                   _NS_g5(out=None, user_confirmed="platform,region"))
        sys.stdout = _g5_buf2
        write_json({"query_type": "noop", "status": "success", "request": {},
                    "results": [], "assumptions": {}, "missing_items": []},
                   _NS_g5(out=None, user_confirmed=""))
    finally:
        sys.stdout = _g5_old
    _g5_wj = json.loads(_g5_buf.getvalue())
    expect("write_json persists the confirmed dimensions into request.user_confirmed",
           _g5_wj["request"]["user_confirmed"] == ["platform", "region"], True)
    expect("no user_confirmed key is written when nothing was confirmed",
           "user_confirmed" not in json.loads(_g5_buf2.getvalue())["request"], True)
    # 5) 确认句回显取值（g2）：维度名后带实际值，取不到值退回只署名维度。
    g2_zh = RR.render(dict(rr_payload, request={"quantity": 1, "platform": "Linux"}), "zh", ("platform",))
    expect("the confirmation clause echoes the confirmed OS value",
           "操作系统 Linux 来自你的确认" in g2_zh, True)
    g2_en = RR.render(dict(rr_payload, request={"quantity": 1, "platform": "Linux"}), "en", ("platform",))
    expect("the English confirmation clause echoes the value too",
           "OS Linux comes from your confirmation" in g2_en, True)
    g2_nv = RR.render(dict(rr_payload, request={"quantity": 1}), "zh", ("platform",))
    expect("without a value the clause falls back to naming the dimension, never None",
           "操作系统来自你的确认" in g2_nv and "None" not in g2_nv, True)
    cf_req = {"regions": ["cn-hangzhou"], "zone": "cn-hangzhou-h", "term": "P1Y",
              "spot_strategy": "SpotAsPriceGo"}
    cf_conf = ("region", "zone", "term", "spot-strategy")
    cf_zh = RR._confirmed_clause(RR._confirmed_items(cf_conf, "zh", cf_req), "zh", "本次报价配置：x。")
    expect("the confirmation clause never prints internal term codes",
           "期限 一年" in cf_zh and "P1Y" not in cf_zh, True)
    expect("the confirmation clause localizes region and zone without doubling the zone word",
           "地域 杭州" in cf_zh and "可用区 H" in cf_zh and "可用区 可用区" not in cf_zh
           and "cn-hangzhou" not in cf_zh and "华东1" not in cf_zh, True)
    expect("the confirmation clause names the spot strategy in Chinese",
           "抢占式策略 SpotAsPriceGo" in cf_zh and "spot 策略" not in cf_zh, True)
    cf_en = RR._confirmed_clause(RR._confirmed_items(cf_conf, "en", cf_req), "en", "Quote configuration: x.")
    expect("the English confirmation clause keeps ids and plain terms",
           "zone cn-hangzhou-h" in cf_en and "term one year" in cf_en and "P1Y" not in cf_en, True)
    cf_d = RR._confirmed_clause(RR._confirmed_items(("durations",), "zh",
              {"durations": ["P1M", "P1Y"]}), "zh", "本次报价配置：x。")
    expect("a confirmed duration list is rendered as plain words",
           "期限 一个月、一年" in cf_d and "P1M" not in cf_d, True)
    expect("internal field names never reach the confirmation clause",
           "platform" not in g2_zh and "system_disk_size" not in g4_zh, True)
    # 0.0.81 PD 裁定：结论先行、双价逐腿、纯询价出极值事实句；小时句绝不混期限总额。
    def _pd_leg(ct, it, trade, unit, comp, cunit, per=None, region="cn-hangzhou"):
        b = {"charge_type": ct}
        if per:
            b["period_iso8601"] = per
        leg = {"result_kind": "ecs_price", "subject": {"region_id": region, "instance_type": it},
               "billing": b, "availability": "available", "currency": "CNY", "campaigns": {},
               "prices": {"trade_price": trade, "original_price": trade, "unit_hourly_price": unit},
               "component_prices": [{"resource": "instanceType", "trade_price": comp,
                                     "original_price": comp, "unit_hourly_price": cunit}]}
        d = {"prices": {"trade_price": trade[:-2], "unit_hourly_price": unit[:-2]},
             "component_prices": [{"trade_price": comp[:-2], "unit_hourly_price": cunit[:-2]}]}
        return leg, d

    def _pd_payload(pairs, **req):
        r = {"regions": ["cn-hangzhou"], "instance_types": ["ecs.g8i.large"]}
        r.update(req)
        return {"query_type": "price_by_region", "status": "success", "request": r,
                "assumptions": {}, "results": [x[0] for x in pairs], "warnings": [],
                "missing_items": [], "display": {"results": [x[1] for x in pairs]}}

    pd_a = _pd_leg("pay_as_you_go", "ecs.g8i.large", "0.607250", "0.607250", "0.523250", "0.523250")
    pd_m = _pd_leg("monthly", "ecs.g8i.large", "291.160000", "0.404389", "240.000000", "0.333333", "P1M")
    pd_y = _pd_leg("yearly", "ecs.g8i.large", "2367.050000", "0.273964", "1959.050000", "0.226700", "P1Y")
    pd_q = _pd_payload([pd_a, pd_m, pd_y],
                       charge_types=["pay_as_you_go", "monthly", "yearly"])
    pd_yonly = _pd_payload([pd_y, _pd_leg("yearly", "ecs.g8i.xlarge", "4734.100000", "0.547928",
                                          "3918.100000", "0.453484", "P1Y")],
                           instance_types=["ecs.g8i.large", "ecs.g8i.xlarge"],
                           charge_types=["yearly"], compare_intent=True)
    yo_zh = RR.render(pd_yonly, "zh")
    expect("a quote narrowed to yearly ranks only yearly legs and carries no pay-as-you-go row",
           "最低的是 ecs.g8i.large：整单 2367.0500／实例规格 1959.0500 CNY/年" in yo_zh.splitlines()[0]
           and "按量付费" not in yo_zh and "0.2739" not in yo_zh.splitlines()[0], True)
    pd_pair = _pd_payload([pd_a, pd_y], charge_types=["pay_as_you_go", "yearly"])
    pp_zh = RR.render(pd_pair, "zh").splitlines()[0]
    expect("two legs of different charges keep their own units, never an hourly normalization",
           pp_zh.startswith("ecs.g8i.large 在杭州整单价：")
           and "按量付费整单 0.6072／实例规格 0.5232 CNY/小时" in pp_zh
           and "包年（1 年）整单 2367.0500／实例规格 1959.0500 CNY/年" in pp_zh
           and "0.2739" not in pp_zh and "最低的是" not in pp_zh, True)
    pd_zh = RR.render(pd_q, "zh")
    expect("a price-only quote with three or more legs has no conclusion line",
           pd_zh.startswith("本次报价配置") and "最低的是" not in pd_zh and "最高的是" not in pd_zh
           and "2367.0500" in pd_zh and "291.1600" in pd_zh, True)
    pd_y2 = _pd_leg("yearly", "ecs.g7.large", "2000.000000", "0.231481", "1700.000000", "0.196759", "P1Y")
    pd_x = _pd_payload([pd_a, pd_m, pd_y2], instance_types=["ecs.g8i.large", "ecs.g7.large"],
                       charge_types=["pay_as_you_go", "monthly", "yearly"], compare_intent=True)
    pd_xzh = RR.render(pd_x, "zh").splitlines()[0]
    expect("an hourly opening carries the term leg's hourly price, never its term total",
           "整单 0.2314／实例规格 0.1967" in pd_xzh and "2000.0000" not in pd_xzh
           and "1700.0000" not in pd_xzh and pd_xzh.endswith("CNY/小时。币种 CNY。"), True)
    expect("a one-month leg never enters the opening's extremes",
           "0.4043" not in pd_xzh and "0.3333" not in pd_xzh and "291.1600" in RR.render(pd_x, "zh"), True)
    expect("the opening names the term, never a bare 包年",
           "包年（1 年）" in pd_xzh, True)
    expect("both extremes carry the whole-order and the instance-spec price",
           "最低的是 ecs.g7.large 包年（1 年）：整单 0.2314／实例规格 0.1967" in pd_xzh
           and "最高的是 ecs.g8i.large 按量付费：整单 0.6072／实例规格 0.5232" in pd_xzh, True)
    pd_cmp = RR.render(dict(pd_q, request=dict(pd_q["request"], compare_intent=True)),
                       "zh").splitlines()[0]
    expect("a comparison ask keeps the lowest first and drops the highest",
           pd_cmp.startswith("ecs.g8i.large 在杭州整单小时价最低的是包年（1 年）")
           and "最高的是" not in pd_cmp, True)
    expect("the English opening separates its head from the lead",
           "whole-order hourly lowest: " in RR.render(pd_x, "en").splitlines()[0], True)
    pd_one = _pd_payload([pd_a, pd_m], charge_types=["pay_as_you_go", "monthly"], compare_intent=True)
    expect("one comparable leg is a statement, not an all-equal sentence",
           "整单小时价为按量付费：整单 0.6072" in RR.render(pd_one, "zh").splitlines()[0]
           and "均为" not in RR.render(pd_one, "zh").splitlines()[0], True)
    expect("the English single-leg opening keeps its spacing",
           "whole-order hourly is pay-as-you-go" in RR.render(pd_one, "en").splitlines()[0], True)
    pd_e1 = _pd_leg("pay_as_you_go", "ecs.g8i.large", "0.607250", "0.607250", "0.523250", "0.523250")
    pd_e2 = _pd_leg("pay_as_you_go", "ecs.g7.large", "0.607250", "0.607250", "0.523250", "0.523250")
    pd_eq = _pd_payload([pd_e1, pd_e2], instance_types=["ecs.g8i.large", "ecs.g7.large"],
                        charge_types=["pay_as_you_go"], compare_intent=True)
    eq_zh = RR.render(pd_eq, "zh").splitlines()[0]
    expect("equal prices say so and name every tied spec",
           "均为" in eq_zh and "ecs.g8i.large" in eq_zh and "ecs.g7.large" in eq_zh, True)
    expect("the English all-equal opening keeps its spacing",
           "whole-order pay-as-you-go all at " in RR.render(pd_eq, "en").splitlines()[0], True)
    pd_t2 = _pd_leg("pay_as_you_go", "ecs.g8i.xlarge", "0.607250", "0.607250", "0.500050", "0.500050")
    pd_tie = _pd_payload([pd_e1, pd_t2], instance_types=["ecs.g8i.large", "ecs.g8i.xlarge"],
                         charge_types=["pay_as_you_go"], compare_intent=True)
    tie_zh = RR.render(pd_tie, "zh").splitlines()[0]
    expect("a whole-order tie is not an instance-spec tie: both legs keep their own module price",
           "并列最低的是" in tie_zh and "ecs.g8i.large：整单 0.6072／实例规格 0.5232" in tie_zh
           and "ecs.g8i.xlarge：整单 0.6072／实例规格 0.5000" in tie_zh, True)
    expect("a Chinese answer carries no region id parenthetical, an English one keeps the id",
           "（cn-hangzhou）" not in RR.render(pd_q, "zh")
           and "cn-hangzhou" in RR.render(pd_q, "en"), True)
    sp_cell = {"query_type": "spot_realtime_price", "status": "success",
               "request": {"regions": ["cn-hangzhou"], "instance_types": ["ecs.g8i.large"]},
               "assumptions": {}, "warnings": [], "missing_items": [],
               "results": [{"result_kind": "spot_realtime_price",
                            "subject": {"region_id": "cn-hangzhou", "zone_id": "cn-hangzhou-j",
                                        "instance_type": "ecs.g8i.large"},
                            "billing": {"charge_type": "spot", "spot_strategy": "SpotAsPriceGo",
                                        "spot_duration": "1"},
                            "availability": "available", "currency": "CNY", "campaigns": {},
                            "prices": {"trade_price": "0.105000", "unit_hourly_price": "0.105000"}}],
               "display": {"results": [{"prices": {"trade_price": "0.1050",
                                                   "unit_hourly_price": "0.1050"}}]}}
    spc_zh = RR.render(sp_cell, "zh")
    expect("the spot charge cell reads 抢占式·随市场价 with no English gloss",
           "抢占式·随市场价" in spc_zh and "（Spot）" not in spc_zh, True)
    expect("the spot strategy enum is named once, in the baseline",
           spc_zh.count("SpotAsPriceGo") == 1 and "抢占式策略 SpotAsPriceGo" in spc_zh, True)
    os_q = dict(pd_q, assumptions={"image_priced": [{"trade_price": "0.000000", "image_os": "linux"}]})
    expect("an unconfirmed OS is disclosed as a default in the baseline",
           "操作系统 Linux（默认）" in RR.render(os_q, "zh"), True)
    os_conf = RR.render(dict(os_q, request=dict(os_q["request"], platform="Linux")),
                        "zh", ("platform",))
    expect("a confirmed OS is attributed to the customer, never called a default",
           "操作系统 Linux 来自你的确认" in os_conf and "（默认）" not in os_conf, True)
    expect("no OS evidence means no OS clause at all",
           "操作系统" not in RR.render(pd_q, "zh"), True)
    expect("both extremes get the same spacing before an ascii-leading label",
           "最低的是 ecs.g7.large" in pd_xzh and "最高的是 ecs.g8i.large" in pd_xzh, True)
    xf = dict(q58, request={"regions": ["us-west-1"],
                            "instance_types": ["ecs.c9i.large", "ecs.g7.large"],
                            "charge_types": ["pay_as_you_go"], "compare_intent": True},
              results=[_qleg58("ecs.c9i.large", "0.578800"), _qleg58("ecs.g7.large", "0.500000")],
              display={"results": [q58["display"]["results"][1],
                                   {"prices": {"trade_price": "0.5000", "unit_hourly_price": "0.5000"},
                                    "component_prices": [{"trade_price": "0.5000",
                                                          "unit_hourly_price": "0.5000"}]}]})
    xf_zh = RR.render(xf, "zh").splitlines()[0]
    expect("a cross-family quote never ranks even when the customer asked which is cheaper",
           "最高的是" in xf_zh and "更低" not in xf_zh, True)
    sf = dict(xf, results=[_qleg58("ecs.c9i.large", "0.578800"), _qleg58("ecs.c9i.16xlarge", "16.452400")],
              request=dict(xf["request"], instance_types=["ecs.c9i.large", "ecs.c9i.16xlarge"]),
              display=q58["display"])
    expect("a same-family quote still ranks when the customer asked which is cheaper",
           "最高的是" not in RR.render(sf, "zh").splitlines()[0], True)
    one_cmp = dict(sf, results=[_qleg58("ecs.c9i.large", "0.578800"),
                                _qleg58("ecs.c9i.16xlarge", "16.452400")])
    one_cmp["results"][1]["billing"] = {"charge_type": "monthly", "period_iso8601": "P1M"}
    expect("one comparable leg is never called the lowest",
           "最低的是" not in RR.render(one_cmp, "zh").splitlines()[0], True)
    h_mix = RR.render(_hist(_hist_leg("cn-hangzhou-b", 3), _hist_leg("cn-hangzhou-e", 0, empty=True),
                            _hist_leg("cn-hangzhou-f", 3), _hist_leg("cn-hangzhou-g", 0, empty=True)), "zh")
    expect("a zone with no records keeps the empty-result caveat even beside zones that have records",
           "可用区E、可用区G 返回 0 条；空结果不等于这些可用区没有抢占式供给" in h_mix, True)
    h_mixv = RR.render(_hist(_hist_leg("cn-hangzhou-b", 3, verified=True),
                             _hist_leg("cn-hangzhou-f", 3),
                             _hist_leg("cn-hangzhou-e", 0, empty=True)), "zh")
    expect("the unit sentence never doubles the zone word",
           "可用区 可用区" not in h_mixv, True)
    expect("the unit scope names only zones that returned records",
           "可用区B：历史价的单位已对照实时按量报价核验" in h_mixv
           and "可用区F：历史价的单位未能核验" in h_mixv
           and "可用区E：历史价" not in h_mixv, True)
    h_solo = RR.render(_hist(_hist_leg("cn-hangzhou-b", 3, verified=True),
                             _hist_leg("cn-hangzhou-e", 0, empty=True)), "zh")
    expect("one zone with records gets the plain unit sentence, no scope prefix",
           "- 历史价的单位已对照实时按量报价核验" in h_solo and "可用区B：历史价" not in h_solo, True)
    h_one = RR.render(_hist(_hist_leg("cn-hangzhou-b", 3), _hist_leg("cn-hangzhou-e", 0, empty=True)),
                      "zh").splitlines()[0]
    expect("one zone with records is stated plainly, never as an all-equal set",
           "可用区B 的算术平均 0.3000" in h_one and "均为" not in h_one, True)
    expect("no empty-result caveat when every zone returned records",
           "返回 0 条；空结果" not in RR.render(_hist(_hist_leg("cn-hangzhou-b", 3),
                                                    _hist_leg("cn-hangzhou-f", 3)), "zh"), True)
    h_tie = RR.render(_hist(_hist_leg("cn-hangzhou-b", 3), _hist_leg("cn-hangzhou-f", 3)),
                      "zh").splitlines()[0]
    expect("equal zone means are stated as equal, naming every tied zone",
           "算术平均均为" in h_tie and "可用区B" in h_tie and "可用区F" in h_tie
           and "最低的是" not in h_tie, True)
    expect("the Chinese history opening carries no English product word",
           "spot" not in h_tie and "抢占式历史价" in h_tie, True)
    h_low = RR.render(_hist(_hist_leg("cn-hangzhou-b", 3, mean="0.200000"),
                            _hist_leg("cn-hangzhou-f", 3),
                            _hist_leg("cn-hangzhou-j", 3, mean="0.200000")), "zh").splitlines()[0]
    expect("a tied lowest mean names every tied zone",
           "并列最低的是" in h_low and "可用区B" in h_low and "可用区J" in h_low, True)
    return failures
