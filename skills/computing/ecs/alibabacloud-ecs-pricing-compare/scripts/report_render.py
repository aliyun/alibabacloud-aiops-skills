# -*- coding: utf-8 -*-
"""Report renderer: turns the CLI payload into the finished customer answer.

The model relays payload["report"][lang] verbatim; it never composes the
standard answer itself. All literals live here (single authority), the
numbers come from the display mirror (truncated strings), never recomputed.
"""

import json
import os
import re

# 模块名/盘档位的唯一映射来源：references/spn-modules.json（两个账号站点字面量不同，
# 中国站「实例规格」、国际站「实例」；cloud_auto 盘两站拼写也不同）。
try:
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "..", "references", "spn-modules.json"), encoding="utf-8") as _f:
        _SPN_MAP = json.load(_f)
except (OSError, ValueError):
    _SPN_MAP = {}
_RES2MOD = _SPN_MAP.get("resource_to_module") or {
    "instanceType": ["实例规格", "实例"], "image": "操作系统",
    "bandwidth": "公网带宽", "systemDisk": "系统盘"}
_MOD2RES = {}
for _res, _names in _RES2MOD.items():
    for _n in (_names if isinstance(_names, list) else [_names]):
        _MOD2RES[_n] = _res
_DISK_SPN = _SPN_MAP.get("system_disk_category_to_spn_spec") or {}
_RES2CANON = {"instanceType": "实例规格", "image": "操作系统",
              "systemDisk": "系统盘", "bandwidth": "公网带宽"}

QUOTE_HEADER = {
    "zh": "| 资源类型 | 地域 | 计费方式 | 目录单价 | 优惠与活动 | 生效单价 | 可售状态 |",
    "en": "| Resource | Region | Billing method | Catalogue unit price | Campaigns & discounts | Effective unit price | Sellable status |",
}
COMPARE_HEADER = {
    "zh": "| 计费方式 | 地域 | 期限 | 整单期限总额 | 其中：实例规格期限总额 | 整单小时价 | 整单相对按量折扣 | 其中：仅实例规格 | 实例规格相对按量折扣 | 活动 | 可售状态 |",
    "en": "| Billing method | Region | Term | Whole-order term total | Of which: instance-spec term total | Whole-order hourly | Whole-order discount vs pay-as-you-go | Of which: instance spec only | Instance-spec discount vs pay-as-you-go | Campaign | Sellable status |",
}
SEP = "|---|---|---|---|---|---|---|"
SEP11 = "|---|---|---|---|---|---|---|---|---|---|---|"

FOOTER = {
    "zh": "按量付费价格为实时报价，实际交易价格可能因活动、协议约定或库存变化而不同；报价不是成交价，也不代表具备购买资格。",
    "en": "Pay-as-you-go prices are realtime quotes; the actual transaction price may differ due to campaigns, contractual agreements or inventory; a quote is not a transaction price and is not an entitlement to buy.",
}
FOOTER_SUB = {
    "zh": "包年包月与节省计划价格为实时报价，实际交易价格可能因活动、协议约定或库存变化而不同；报价不是成交价，也不代表具备购买资格。",
    "en": "Subscription and savings-plan prices are realtime quotes; the actual transaction price may differ due to campaigns, contractual agreements or inventory; a quote is not a transaction price and is not an entitlement to buy.",
}
NO_CAMPAIGN = {"zh": "本次查询未匹配活动规则", "en": "no campaign rule matched this query"}
SPOT_CONCESSION = {"zh": "抢占式折扣 = 按量价 × 折扣率", "en": "spot discount = pay-as-you-go price x discount rate"}
FOOTER_PART = {
    "payg": {"zh": "按量付费", "en": "pay-as-you-go"},
    "spot": {"zh": "抢占式", "en": "spot"},
    "sub": {"zh": "包年包月", "en": "subscription"},
    "ri": {"zh": "预留实例券", "en": "reserved-instance"},
    "sp": {"zh": "节省计划", "en": "savings-plan"},
}
FOOTER_ORDER = ["payg", "spot", "sub", "ri", "sp"]
FOOTER_TAIL = {
    "zh": "为实时报价，实际交易价格可能因活动、协议约定或库存变化而不同；报价不是成交价，也不代表具备购买资格。",
    "en": " are realtime quotes; the actual transaction price may differ due to campaigns, contractual "
          "agreements or inventory; a quote is not a transaction price and is not an entitlement to buy.",
}
# 表尾的承重免责部分单独抽出：节省计划腿不是询价返回的实时报价，措辞要分开，
# 但整条表尾仍是一句话，且都以这段收尾（_is_footer 靠它识别表尾）。
FOOTER_CAVEAT = {
    "zh": "实际交易价格可能因活动、协议约定或库存变化而不同；报价不是成交价，也不代表具备购买资格。",
    "en": "the actual transaction price may differ due to campaigns, contractual agreements or inventory; "
          "a quote is not a transaction price and is not an entitlement to buy.",
}
FOOTER_HIST = {
    "zh": "抢占式历史价为所选时间窗内的历史记录、不是实时报价",
    "en": "spot history prices are historical records within the requested window, not realtime quotes",
}
FOOTER_SP_NATURE = {
    "zh": "节省计划金额按本账号折扣率计算，不是询价返回的成交价",
    "en": "savings-plan amounts are calculated from this account's discount rates, not a transaction price "
          "returned by the pricing query",
}
# 活动失效限制的唯一对客载体：活动格只抄活动描述（不含限购），这条由模板补上。
CAMPAIGN_EXPIRY = {
    "zh": "活动价随活动结束而失效，并受活动描述中写明的限购条件约束。",
    "en": "Campaign prices expire when the campaign ends and are subject to the purchase-limit conditions "
          "stated in the campaign description.",
}


def _table(lang, header, sep, rows, head="", tail=""):
    """表装配唯一入口：改列数只改表头常量与分隔行，不再逐处拼。"""
    return head + "\n".join([header[lang], sep] + rows) + tail


def _footer_kinds(results):
    """表尾只点表里真有的计费方式：没查的商品写进表尾就是空指。"""
    kinds = set()
    for r in results or []:
        if r.get("result_kind") == "family_summary":
            continue
        ct = (r.get("billing") or {}).get("charge_type")
        rk = r.get("result_kind")
        comp = r.get("comparison") or {}
        # 历史腿的 charge_type 也是 spot，但它是时间窗内的历史记录，不是实时报价；
        # 混进 spot 会让表尾对历史价说「为实时报价」。
        if rk == "spot_price_history":
            kinds.add("hist")
            continue
        if rk == "ri_price" or ct == "ri" or comp.get("reserved_instance"):
            kinds.add("ri")
        if rk in ("sp_discount", "sp_discount_rate") or ct == "sp" or comp.get("savings_plan") or comp.get("sp"):
            kinds.add("sp")
        if ct in ("monthly", "yearly") or comp.get("subscription") or comp.get("monthly") or comp.get("yearly"):
            kinds.add("sub")
        if ct == "spot":
            kinds.add("spot")
        if ct == "pay_as_you_go" or comp.get("pay_as_you_go"):
            kinds.add("payg")
    return kinds


def _footer(lang, kinds):
    # 表尾按腿的性质分措辞：询价返回的（按量/抢占式/包月/包年/预留实例券）说实时报价；
    # 节省计划金额是按本账号折扣率算出来的，不能混进「实时报价」。仍是一句话、不成段。
    kinds = set(kinds or ())
    rt = [k for k in FOOTER_ORDER if k in kinds and k != "sp"]
    has_sp = "sp" in kinds
    has_hist = "hist" in kinds
    if not rt and not has_sp and not has_hist:
        rt = ["payg"]

    def _head(ks):
        parts = [FOOTER_PART[k][lang] for k in ks]
        if lang == "zh":
            return "、".join(parts[:-1]) + ("与" + parts[-1] if len(parts) > 1 else parts[-1]) + "价格"
        head = ", ".join(parts[:-1]) + (" and " + parts[-1] if len(parts) > 1 else parts[-1]) + " prices"
        return head[0].upper() + head[1:]

    if not has_sp and not has_hist:
        return _head(rt) + FOOTER_TAIL[lang]
    clauses = []
    if rt:
        clauses.append(_head(rt) + {"zh": "为实时报价", "en": " are realtime quotes"}[lang])
    if has_hist:
        hist_clause = FOOTER_HIST[lang]
        if not clauses and lang == "en":
            hist_clause = hist_clause[0].upper() + hist_clause[1:]
        clauses.append(hist_clause)
    if has_sp:
        sp_clause = FOOTER_SP_NATURE[lang]
        if not clauses and lang == "en":
            sp_clause = sp_clause[0].upper() + sp_clause[1:]
        clauses.append(sp_clause)
    return {"zh": "，", "en": "; "}[lang].join(clauses) + {"zh": "；", "en": "; "}[lang] + FOOTER_CAVEAT[lang]


def _is_footer(text, lang):
    return text.endswith(FOOTER_CAVEAT[lang])


def _footer_for(lang, results):
    """表尾的唯一组合入口：先按结果集认真查过的计费方式，再按腿性质拼措辞。
    六条布局都只调这里，不各自拼 _footer_kinds + _footer。"""
    return _footer(lang, _footer_kinds(results))


def _campaign_limit_sentence(payload, lang):
    """任何腿命中活动就输出活动失效限制句；没有活动不输出。句子自包含，不指代表里被去重的行。"""
    for r in payload.get("results") or []:
        if r.get("result_kind") == "family_summary":
            continue
        if (r.get("campaigns") or {}).get("applied_rules"):
            return CAMPAIGN_EXPIRY[lang]
        for side in (r.get("comparison") or {}).values():
            if isinstance(side, dict) and (side.get("campaigns") or {}).get("applied_rules"):
                return CAMPAIGN_EXPIRY[lang]
    return None
IMAGE_ZERO = {
    "zh": "镜像按 Linux 基准计价，价格为 0。",
    "en": "The image is priced on the Linux baseline at 0.",
}
IMAGE_ZERO_OS = {
    "zh": "镜像按 %s 基准计价，价格为 0。",
    "en": "The image is priced on the %s baseline at 0.",
}
IMAGE_ZERO_ID = {
    "zh": "镜像 %s 按 %s 基准计价，价格为 0。",
    "en": "Image %s is priced on the %s baseline at 0.",
}
# 操作系统口径查不到时（image_os 与 platform 都缺）只说价格为 0，绝不臆断 Linux。
IMAGE_ZERO_NOOS = {
    "zh": "镜像价格为 0。",
    "en": "The image is priced at 0.",
}
IMAGE_ZERO_ID_NOOS = {
    "zh": "镜像 %s 价格为 0。",
    "en": "Image %s is priced at 0.",
}


def _image_zero(lang, payload, req):
    """零价镜像句按接口返回的 image_os 出，带镜像 ID 时点名它；写死 Linux 会在
    Windows 镜像许可价为 0 时说错操作系统。OS 口径完全缺失时不印操作系统。"""
    img = ((payload.get("assumptions") or {}).get("image_priced") or [{}])[0] or {}
    os_raw = img.get("image_os") or req.get("platform")
    iid = img.get("image_id") or req.get("image_id")
    if not os_raw:
        return IMAGE_ZERO_ID_NOOS[lang] % iid if iid else IMAGE_ZERO_NOOS[lang]
    os_label = "Windows" if str(os_raw).lower().startswith("win") else "Linux"
    if iid:
        return IMAGE_ZERO_ID[lang] % (iid, os_label)
    if os_label != "Linux":
        return IMAGE_ZERO_OS[lang] % os_label
    return IMAGE_ZERO[lang]
BW_TRAFFIC = {
    "zh": "公网带宽 {mbps} Mbps 按流量计费（{strat}），流量费按实际用量另计，不含在上方小时价中。",
    "en": "public bandwidth {mbps} Mbps is billed by traffic ({strat}): the traffic fee is charged on actual usage and is not included in the hourly prices above.",
}
BW_UNCONFIGURED = {
    "zh": "未配置公网带宽，本报价不含带宽费用。",
    "en": "no public bandwidth was configured, so this quote carries no bandwidth fee.",
}
SPOT_NATURE_CLAUSE = {
    "zh": "上表抢占式价格为查询时点价，随供需浮动并按实际市价计费，折扣只作用于计算组件",
    "en": "the spot rows above are preemptible billing - the unit price is the price at query time, it floats with supply and demand and is billed at the actual market price, and the discount applies to the compute components only",
}
SPOT_PROTECTION_CLAUSE = {
    "zh": "本次保护期 {h} 小时，保护期结束后实例的保留或释放由市场价和库存决定",
    "en": "the protection period for this quote is {h} hour(s), after which retention or release is decided by the market price and stock",
}
SPOT_PROTECTION_ZERO_CLAUSE = {
    "zh": "本次未设保护期（0 小时），实例可能随时被回收，只适合可中断的负载",
    "en": "this quote has no protection period (0 hours), so the instance can be reclaimed at any moment and only interruptible workloads fit it",
}
SPOT_BID_LIMIT_CLAUSE = {
    "zh": "你给的出价上限 {limit} 只是你声明的最高价，不是成交价：询价接口不收这个参数，它不参与本次报价和折扣计算",
    "en": "your bid limit {limit} is the maximum price you stated, not a transaction price - the pricing API takes no such parameter, so it plays no part in this quote or in the discount calculation",
}
SPOT_HIST_HEADER = {
    "zh": "| 本地时间 | UTC 时间戳 | 可用区 | 抢占式价 | 按量原价 | 相对按量折扣 | 记录状态 |",
    "en": "| Local time | UTC timestamp | Zone | Spot price | Pay-as-you-go origin price | Discount vs pay-as-you-go | Record status |",
}
SPOT_STAT_HEADER = {"zh": "| 统计项 | 值 |", "en": "| Statistic | Value |"}
SEP2 = "|---|---|"
SPOT_STAT_LABEL = {
    "record_count": {"zh": "记录条数", "en": "records"},
    "latest": {"zh": "最新价", "en": "latest"},
    "minimum": {"zh": "最低价", "en": "minimum"},
    "maximum": {"zh": "最高价", "en": "maximum"},
    "arithmetic_mean": {"zh": "算术平均价", "en": "arithmetic mean"},
    "median": {"zh": "中位价", "en": "median"},
    "p90": {"zh": "P90", "en": "P90"},
    "standard_deviation": {"zh": "标准差", "en": "standard deviation"},
    "change_count": {"zh": "调价次数", "en": "price changes"},
}
SPOT_STAT_ORDER = ["record_count", "latest", "minimum", "maximum", "arithmetic_mean",
                   "median", "p90", "standard_deviation", "change_count"]
HIST_WINDOW = {
    "zh": "时间范围 {start} ~ {end}（接口按 UTC 收发），下表本地时间列按展示时区 {tz} 渲染",
    "en": "the window is {start} ~ {end} (the API exchanges UTC) and the local-time column below is rendered in the display time zone {tz}",
}
HIST_BASELINE = {
    "zh": "本次查询条件：地域 {region}、{zone}、实例规格 {type}、网络类型 {network}、操作系统口径 {ostype}、保护期 {duration} 小时；{window}。",
    "en": "Queried: region {region}, zone {zone}, instance spec {type}, network type {network}, OS type {ostype}, protection period {duration} hour(s); {window}.",
}
HIST_CONCLUSION = {
    "zh": "{where} {type} 的抢占式历史价：最新 {latest}、最低 {minimum}、最高 {maximum}、算术平均 {mean}，共 {n} 条记录。",
    "en": "spot history of {type} in {where}: latest {latest}, minimum {minimum}, maximum {maximum}, arithmetic mean {mean}, over {n} records.",
}
HIST_CONCLUSION_EMPTY = {
    "zh": "{where} {type} 在这个窗口没有返回抢占式历史记录。",
    "en": "{type} in {where} returned no spot history records in this window.",
}
HIST_CONCLUSION_MULTI = {
    "zh": "{type} 在 {k} 个可用区的抢占式历史价：算术平均{lead} {low_zone}（{low}），最高的是 {high_zone}（{high}），共 {n} 条记录。",
    "en": "spot history of {type} across {k} zones: the {lead} arithmetic mean is {low_zone} ({low}) and the highest is {high_zone} ({high}), over {n} records.",
}
HIST_CONCLUSION_MULTI_ONE = {
    "zh": "{type} 在 {k} 个可用区的抢占式历史价：{zones} 的算术平均 {mean}，共 {n} 条记录。",
    "en": "spot history of {type} across {k} zones: the arithmetic mean in {zones} is {mean}, over {n} records.",
}
HIST_CONCLUSION_MULTI_TIED = {
    "zh": "{type} 在 {k} 个可用区的抢占式历史价：{zones} 的算术平均均为 {mean}，共 {n} 条记录。",
    "en": "spot history of {type} across {k} zones: the arithmetic mean is {mean} in all of {zones}, over {n} records.",
}
HIST_MEAN = {
    "zh": "上表算术平均是接口返回记录的算术平均，不是时间加权平均，也不是结算价。",
    "en": "the arithmetic mean above is the arithmetic mean of the records the API returned - not a time-weighted average and not a settlement price.",
}
HIST_COMPUTE_ONLY = {
    "zh": "历史抢占式价与按量原价只含计算组件、带 3 位小数，而实时抢占式报价还含必选系统盘，两者不能相减或互相替代。",
    "en": "historical spot and origin prices cover compute only and carry 3 decimals, while a realtime spot quote also includes the required system disk, so the two cannot be subtracted from each other or substituted for each other.",
}
HIST_NOT_LOCKED = {
    "zh": "历史序列里每个点都是那一刻的市场价，不是锁定价格，也不构成对未来价格或中断概率的预测。",
    "en": "every point in the historical series is the market price at that moment, not a locked price, and it is not a prediction of future prices or interruption probability.",
}
HIST_UNIT_UNVERIFIED = {
    "zh": "历史价的单位未能核验，数值按接口原始单位呈现、不标注每小时；仍可作比率比较，比率不带单位。",
    "en": "the unit of the historical series could not be verified, so values are shown in the API's raw unit and are not labelled per hour; they can still be compared as a ratio, which carries no unit.",
}
HIST_UNIT_VERIFIED = {
    "zh": "历史价的单位已对照实时按量报价核验，为每小时价格。",
    "en": "the unit of the historical series was verified against a realtime pay-as-you-go quote, so these are per-hour prices.",
}
HIST_EMPTY_SCOPE = {
    "zh": "{zones} 返回 0 条；空结果不等于这些可用区没有抢占式供给，窗口、可用区、网络类型或操作系统口径都可能造成 0 条。",
    "en": "{zones} returned 0 records; an empty result does not mean these zones have no spot supply, since the window, zone, network type or OS type can all produce 0 records.",
}
HIST_EMPTY = {
    "zh": "空结果不等于这个可用区没有抢占式供给：窗口、可用区、网络类型或操作系统口径都可能造成 0 条。",
    "en": "an empty result does not mean this zone has no spot supply: the window, zone, network type or OS type can all produce 0 records.",
}
HIST_ROWS_SHOWN = {
    "zh": "共 {total} 条记录，下表按时间顺序列出最近 {shown} 条。",
    "en": "{total} records in total; the table below lists the most recent {shown} in time order.",
}
HIST_PARTIAL = {
    "zh": "这个可用区的翻页没有正常结束（偏移量停滞或触达上限），下表按部分成功呈现。",
    "en": "pagination for this zone did not end normally (the offset stalled or the limit was reached), so the table below is partial success.",
}
HIST_STATUS_COUNTED = {"zh": "计入统计", "en": "counted"}
HIST_STATUS_NO_DISCOUNT = {
    "zh": "计入统计（原价缺失或不为正，未算折扣）",
    "en": "counted (origin price missing or not positive, no discount computed)"}
HIST_STATUS_CONFLICT = {
    "zh": "未计入统计：同一可用区、规格和时间点返回了不同价格",
    "en": "excluded from the statistics: the same zone, spec and timestamp returned different prices"}
HIST_STATUS_BAD_TIME = {"zh": "未计入统计：时间戳无法解析", "en": "excluded from the statistics: the timestamp cannot be parsed"}
HIST_STATUS_BAD_SPOT = {"zh": "未计入统计：抢占式价为空或为负", "en": "excluded from the statistics: the spot price is empty or negative"}
SPOT_HIST_ROW_CAP = 50
SUB_PERIOD = {
    "P1M": {"zh": "包月（1 个月）", "en": "monthly (1 month)"},
    "P1Y": {"zh": "包年（1 年）", "en": "yearly (1 year)"},
    "P3Y": {"zh": "包年（3 年）", "en": "yearly (3 years)"},
    "P5Y": {"zh": "包年（5 年）", "en": "yearly (5 years)"},
}
SUB_TERM = {
    "P1M": {"zh": "一个月", "en": "one month"},
    "P1Y": {"zh": "一年", "en": "one year"},
    "P3Y": {"zh": "三年", "en": "three years"},
    "P5Y": {"zh": "五年", "en": "five years"},
}
RI_SCOPE = {
    "Zone": {"zh": "可用区级（有预留）", "en": "zonal (reserves capacity)"},
    "Region": {"zh": "地域级（无预留）", "en": "regional (no reservation)"},
}
RI_ROW = {"zh": "预留实例券 · {scope} · {pay}", "en": "reserved instance - {scope} - {pay}"}


def _sp_row(lang, spn, dspn, where, cur, hourly, post, share_total=None):
    """节省计划行的唯一出口：活动格与可售状态格都按 SP 裁定走各自的权威函数。"""
    cycle = spn.get("cycle") or "1:Year"
    years = cycle.split(":")[0]
    years_zh = {"1": "一", "3": "三", "5": "五"}.get(years, years)
    equal = (spn.get("contract_total_commitment") == spn.get("term_total_price"))
    term = {"zh": "%s年" % years_zh, "en": "%s year%s" % (years, "s" if years != "1" else "")}[lang]
    total_cell = _money(dspn.get("term_total_price"), cur) + (
        "" if equal else
        {"zh": "（本合同成本归因到本次对比的份额）",
         "en": " (share of the contract cost attributed to this comparison)"}[lang])
    if equal and share_total:
        # 去重只留承诺总额行，但客户问过包月：月份额写进同一格，不另起表后句。
        total_cell = {"zh": "%s（承诺总额）／%s（摊到本月）",
                      "en": "%s (whole commitment) / %s (attributed to this month)"}[lang] % (
            _money(dspn.get("term_total_price"), cur), _money(share_total, cur))
    disc, cdisc = _disc_pair(dspn, lang)
    if _no_rate(cdisc, lang) and not any("计算费率" in x or "compute rate" in x for x in post):
        post.append(SP_NO_RATE[lang])

    def _hc(v):
        return "—" if v in (None, "") else "%s %s" % (v, hourly)
    return "| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
        {"zh": "节省计划 · %s · %s" % (SP_TYPE.get(spn.get("sp_type"), SP_TYPE["ecs"])["zh"],
                                      PAY_MODE.get(spn.get("pay_mode"), PAY_MODE["zero"])["zh"]),
         "en": "savings plan - %s - %s" % (SP_TYPE.get(spn.get("sp_type"), SP_TYPE["ecs"])["en"],
                                           PAY_MODE.get(spn.get("pay_mode"), PAY_MODE["zero"])["en"])}[lang],
        where, term, total_cell,
        _money(dspn.get("compute_term_total_price"), cur),
        _hc(dspn.get("unit_hourly_price")), disc,
        _hc(dspn.get("compute_unit_hourly_price")), cdisc,
        _campaign_cell_for(lang, None, "sp"), _avail_cell(lang, None, "sp"))


FAILED_LEG = {
    "zh": "{type} 在{where}的{charge}本次查询失败，未能报出价{rid}{extra}。",
    "en": "The {charge} quote for {type} in {where} failed this query and produced no price{rid}{extra}.",
}
MISSING_SOLD_OUT = {
    "zh": "{types} 在{where}已售罄，不返回 0 价。",
    "en": "{types} are sold_out in {where}, so no 0 price is returned.",
}
MISSING_RI_ZONE = {
    "zh": "可用区级（有预留）预留实例券 {types} 在{where}没有报价：这一档要指定一个可用区才报价，本次没有替你挑。",
    "en": "The zonal (capacity-reserving) reserved instance for {types} has no quote in {where}: "
          "this kind is only quoted with one zone specified, and none was chosen on your behalf.",
}
MISSING_OTHER = {
    "zh": "{types} 在{where}没有出价（{reason}{rid}）。",
    "en": "{types} produced no price in {where} ({reason}{rid}).",
}
RI_ZONE_NOT_QUOTED = {
    "zh": "可用区级（有预留）那一档本次没有询价：它要指定一个可用区才报价，本次没有替你挑。",
    "en": "The zonal (capacity-reserving) tier was not quoted this time: it needs one specified zone, "
          "and none was chosen on your behalf.",
}
SP_NO_RATE = {
    "zh": "实例规格折扣 10.00 折＝该规格族没有配节省计划计算费率，实例部分按按量价计入、没有减免。",
    "en": "An instance-spec discount of 0.00% less means no savings-plan compute rate is configured "
          "for that instance family, so the compute part is carried at its pay-as-you-go price with no reduction.",
}
CHARGE = {
    "pay_as_you_go": {"zh": "按量付费", "en": "pay-as-you-go"},
    "monthly": {"zh": "包月", "en": "monthly"},
    "yearly": {"zh": "包年", "en": "yearly"},
    "spot": {"zh": "抢占式", "en": "spot"},
}
AVAIL = {
    "available": {"zh": "可售", "en": "available"},
    "sold_out": {"zh": "已售罄", "en": "sold_out"},
    "closed": {"zh": "已关闭", "en": "closed"},
    "unknown": {"zh": "未确认", "en": "unknown"},
}
SP_TYPE = {"ecs": {"zh": "ECS计算型（ecs）", "en": "ECS compute (ecs)"},
           "universal": {"zh": "通用型（universal）", "en": "universal (universal)"}}
PAY_MODE = {"zero": {"zh": "0预付（zero）", "en": "no upfront (zero)"},
            "half": {"zh": "半预付（half）", "en": "partial upfront (half)"},
            "total": {"zh": "全预付（total）", "en": "full upfront (total)"}}
COMPONENT = {
    "instanceType": {"zh": "实例规格", "en": "instance spec"},
    "systemDisk": {"zh": "系统盘", "en": "system disk"},
    "bandwidth": {"zh": "公网带宽", "en": "public bandwidth"},
    "image": {"zh": "镜像", "en": "image"},
}
ORDER = ["instanceType", "systemDisk", "bandwidth", "image"]

# snapshot of DescribeRegions LocalName (zh); unknown ids fall back to the raw id
REGION_ZH = {'cn-qingdao': '华北1（青岛）', 'cn-beijing': '华北2（北京）', 'cn-zhangjiakou': '华北3（张家口）', 'cn-huhehaote': '华北5（呼和浩特）', 'cn-wulanchabu': '华北6（乌兰察布）', 'cn-hangzhou': '华东1（杭州）', 'cn-shanghai': '华东2（上海）', 'cn-nanjing': '华东5（南京-本地地域）', 'cn-shenzhen': '华南1（深圳）', 'cn-heyuan': '华南2（河源）', 'cn-guangzhou': '华南3（广州）', 'cn-fuzhou': '华东6（福州-本地地域）', 'cn-wuhan-lr': '华中1（武汉-本地地域）', 'cn-zhongwei': '西北2（中卫）', 'cn-chengdu': '西南1（成都）', 'cn-hongkong': '中国香港', 'ap-northeast-1': '日本（东京）', 'ap-northeast-2': '韩国（首尔）', 'ap-southeast-1': '新加坡', 'ap-southeast-8': '马来西亚（柔佛州）', 'ap-southeast-3': '马来西亚（吉隆坡）', 'ap-southeast-6': '菲律宾（马尼拉）', 'ap-southeast-5': '印度尼西亚（雅加达）', 'ap-southeast-7': '泰国（曼谷）', 'us-east-1': '美国（弗吉尼亚）', 'us-west-1': '美国（硅谷）', 'na-south-1': '墨西哥', 'sa-east-1': '巴西（圣保罗）', 'eu-west-1': '英国（伦敦）', 'eu-west-2': '法国（巴黎）', 'eu-west-3': '荷兰（阿姆斯特丹）', 'me-east-1': '阿联酋（迪拜）', 'eu-central-1': '德国（法兰克福）'}


def _d(disp, *path):
    node = disp
    for p in path:
        if node is None:
            return None
        node = node[p] if isinstance(node, dict) and p in node else (node[p] if isinstance(node, list) and isinstance(p, int) and p < len(node) else None)
    return node


# 中文数字/英文数字：期限 1-9 个月、1-5 年都要按真实值出，不能写死「一」。
_ZH_NUM = {1: "一", 2: "二", 3: "三", 4: "四", 5: "五", 6: "六", 7: "七", 8: "八", 9: "九"}
_EN_NUM = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five",
           6: "six", 7: "seven", 8: "eight", 9: "nine"}


def _parse_period(iso, provider=None):
    """从 period_iso8601（P3M/P2Y）或 provider_period（Month:3/Year:2）解析期限。
    返回 (kind, n)：kind 为 month/year/None，n 为整数或 None；查不到绝不臆造 1。"""
    m = re.match(r"^P(\d+)([MY])$", iso or "")
    if m:
        return ("month" if m.group(2) == "M" else "year", int(m.group(1)))
    m = re.match(r"^(Month|Year):(\d+)$", provider or "")
    if m:
        return ("month" if m.group(1) == "Month" else "year", int(m.group(2)))
    return (None, None)


def _period_billing_label(lang, kind, n):
    """计费方式格的期限后缀：按真实月数/年数出；数目未知就只写「包月/包年」，不编 1。"""
    if kind == "month":
        base = {"zh": "包月", "en": "monthly"}[lang]
        if n:
            return base + {"zh": "（%s 个月）" % n, "en": " (%s month%s)" % (n, "s" if n != 1 else "")}[lang]
        return base
    if kind == "year":
        base = {"zh": "包年", "en": "yearly"}[lang]
        if n:
            return base + {"zh": "（%s 年）" % n, "en": " (%s year%s)" % (n, "s" if n != 1 else "")}[lang]
        return base
    return None


def _period_term_label(lang, kind, n):
    """期限列：未知期限写「—」，绝不写死一个月/一年。"""
    if kind == "month" and n:
        return {"zh": "%s个月" % _ZH_NUM.get(n, n),
                "en": "%s month%s" % (_EN_NUM.get(n, n), "s" if n != 1 else "")}[lang]
    if kind == "year" and n:
        return {"zh": "%s年" % _ZH_NUM.get(n, n),
                "en": "%s year%s" % (_EN_NUM.get(n, n), "s" if n != 1 else "")}[lang]
    return "—"


def _sub_labels(lang, iso, provider=None):
    """订阅行的（计费方式标签, 期限标签）：已知 ISO 沿用既有字面量，其余按真实期限生成。"""
    if iso in SUB_PERIOD:
        return SUB_PERIOD[iso][lang], SUB_TERM[iso][lang]
    kind, n = _parse_period(iso, provider)
    return (_period_billing_label(lang, kind, n) or "—"), _period_term_label(lang, kind, n)


def _cur_of(payload, legs=None):
    """币种只从载荷取：腿上 currency 优先，其次 assumptions；查不到返回 None，绝不兜底 CNY。"""
    for l in (legs if legs is not None else (payload.get("results") or [])):
        if l.get("currency"):
            return l["currency"]
    return (payload.get("assumptions") or {}).get("preferred_currency") or None


def _money(v, cur):
    """金额/单价格：空值一律「—」，绝不印 None；币种（或单位）未知就只印数字。"""
    if v in (None, ""):
        return "—"
    return "%s %s" % (v, cur) if cur else str(v)


def _hour_unit(lang, cur):
    if cur:
        return {"zh": "%s/小时" % cur, "en": "%s/hour" % cur}[lang]
    return {"zh": "/小时", "en": "/hour"}[lang]


def _nv(v):
    """表格 cell 的空值一律「—」，绝不印 None。"""
    return "—" if v in (None, "") else v


def _is_p1m(b):
    """这条腿/这一侧是不是一个月期：P1M 永不进「谁最低」候选集。"""
    kind, n = _parse_period((b or {}).get("period_iso8601"), (b or {}).get("provider_period"))
    return kind == "month" and n == 1


def _family_of(t):
    """ecs.g7.large → ecs.g7；跨规格族不得排名。"""
    parts = (t or "").split(".")
    return ".".join(parts[:2]) if len(parts) >= 3 else (t or "")


def _compare_intent(req):
    """客户是否明确问比价：所有排名/概括闸门只从这里读开关，别处不再自己 get。"""
    return bool((req or {}).get("compare_intent"))


def _rank_gate(req, types, count, need_multi=False):
    """排名闸门的唯一出口：客户明确问比价才排名；跨规格族不排名；
    候选不够（need_multi 时至少两个）也不排名。
    P1M 侧/腿在候选集构造处按 _is_p1m 排除，不计入这里的 count。"""
    if not _compare_intent(req):
        return False
    if len({_family_of(t) for t in (types or ()) if t}) > 1:
        return False
    return count >= (2 if need_multi else 1)


def _lowest_tied(items, key):
    """「谁最低/并列最低」判定的唯一实现：按原值取最小值，再收全部并列项。
    key 给出比较用的原值（Decimal 还是 float 由调用方决定），显示值只负责印。"""
    items = list(items)
    best = min(key(x) for x in items)
    return [x for x in items if key(x) == best]


RANK_LEAD = {
    "zh": {True: "最低的是", False: "并列最低的是"},
    "en": {True: "lowest: ", False: "tied for lowest: "},
}


def _cur_clause(lang, cur):
    """结论句尾的币种披露：币种未知就整段不印，绝不写死 CNY。"""
    if not cur:
        return ""
    return {"zh": "币种 %s。" % cur, "en": " Currency %s." % cur}[lang]


def _unit(lang, cur, leg):
    b = leg.get("billing") or {}
    ct = b.get("charge_type")
    cur = cur or ""
    kind, n = _parse_period(b.get("period_iso8601"), b.get("provider_period"))
    if ct == "monthly":
        # 期限总额摊的是整个期限：P3M 的总额配「/3个月」，不是「/月」。
        if n and n != 1:
            return {"zh": "%s/%s个月" % (cur, n), "en": "%s/%s months" % (cur, n)}[lang]
        return {"zh": "%s/月" % cur, "en": "%s/month" % cur}[lang]
    if ct == "yearly":
        if n and n != 1:
            return {"zh": "%s/%s年" % (cur, n), "en": "%s/%s years" % (cur, n)}[lang]
        return {"zh": "%s/年" % cur, "en": "%s/year" % cur}[lang]
    return {"zh": "%s/小时" % cur, "en": "%s/hour" % cur}[lang]


def _charge_label(lang, leg):
    b = leg.get("billing") or {}
    ct = b.get("charge_type")
    base = CHARGE.get(ct, {"zh": ct or "-", "en": ct or "-"})[lang]
    if ct in ("monthly", "yearly"):
        kind, n = _parse_period(b.get("period_iso8601"), b.get("provider_period"))
        if n:
            base = base + ({"zh": "（%s 个月）" % n, "en": " (%s month%s)" % (n, "s" if n != 1 else "")}[lang] if ct == "monthly"
                           else {"zh": "（%s 年）" % n, "en": " (%s year%s)" % (n, "s" if n != 1 else "")}[lang])
    if ct == "spot" and b.get("spot_strategy"):
        base = base + ({"zh": "·随市场价" if b["spot_strategy"] == "SpotAsPriceGo" else "·限价",
                      "en": " - %s" % b["spot_strategy"]}[lang])
    return base


def _region_label(lang, leg, req):
    rid = (leg.get("subject") or {}).get("region_id") or ""
    z = (leg.get("subject") or {}).get("zone_id")
    if lang == "zh":
        name = REGION_ZH.get(rid)
        if name:
            m = re.search(u"\uff08(.+?)\uff09", name)
            name = m.group(1) if m else name
        if z:
            return "%s 可用区%s" % (name or rid, z[-1].upper())
        return name or rid
    if z:
        return "%s zone %s" % (rid, z[-1].upper())
    return rid


def _disk_spec(assumptions):
    priced = (assumptions or {}).get("system_disk_priced") or []
    if not priced:
        return None
    p = priced[0]
    # 率表那条腿没有 DescribePrice 响应，性能级别可能为空；空值绝不印成 None。
    parts = [str(p.get("category"))]
    if p.get("size_gb") is not None:
        parts.append("%sGiB" % p.get("size_gb"))
    if p.get("performance_level"):
        parts.append(str(p.get("performance_level")))
    return " ".join(parts)


def _disk_label(lang, assumptions):
    spec = _disk_spec(assumptions)
    if not spec:
        return COMPONENT["systemDisk"][lang]
    return "%s %s" % (COMPONENT["systemDisk"][lang], spec)


def _disk_clause(lang, req, assumptions, confirmed=(), default_style="baseline"):
    """系统盘披露逐字段判：客户给了的字段照常写，没给的字段标明采用默认配置。
    PL1 单价是 PL0 两倍，盘型/档位是脚本自选时必须披露，不能整句冒充客户指定。
    全都没给时保持既有「未指定，采用默认配置」写法。没有计价盘记录返回 None。"""
    spec = _disk_spec(assumptions)
    if not spec:
        return None
    p = ((assumptions or {}).get("system_disk_priced") or [{}])[0] or {}
    keys = {str(c).strip().replace("_", "-") for c in confirmed or ()}
    # 整盘确认/旧 user_specified 标记无法逐字段归因，按客户指定整盘处理。
    whole = bool((assumptions or {}).get("system_disk_user_specified")) or bool(keys & {"system-disk", "disk"})
    fields = []
    if p.get("category"):
        fields.append((str(p["category"]), "盘型 %s" % p["category"], "category %s" % p["category"],
                       whole or bool(req.get("system_disk_category")) or "system-disk-category" in keys))
    if p.get("size_gb") is not None:
        fields.append(("%sGiB" % p["size_gb"], "容量 %sGiB" % p["size_gb"], "size %sGiB" % p["size_gb"],
                       whole or bool(req.get("system_disk_size")) or "system-disk-size" in keys))
    if p.get("performance_level"):
        fields.append((str(p["performance_level"]), str(p["performance_level"]),
                       "performance level %s" % p["performance_level"],
                       whole or bool(req.get("system_disk_performance_level") or req.get("system_disk_pl"))
                       or "system-disk-pl" in keys))
    given = [f for f in fields if f[3]]
    defaults = [f for f in fields if not f[3]]
    if not defaults:
        return {"zh": "系统盘 " + spec, "en": "system disk " + spec}[lang]
    if not given:
        if default_style == "rate":
            return {"zh": "系统盘未指定，按默认档 " + spec + " 渲染",
                    "en": "system disk not specified, rendered at the default tier " + spec}[lang]
        return {"zh": "系统盘未指定，采用默认配置 " + spec,
                "en": "system disk not specified, default configuration " + spec}[lang]
    if lang == "zh":
        dnames = [f[1] for f in defaults]
        dtail = "、".join(dnames[:-1]) + (" 与 " + dnames[-1] if len(dnames) > 1 else dnames[0])
        return "系统盘 " + " ".join(f[0] for f in given) + "（客户指定），" + dtail + " 采用默认配置"
    dnames = [f[2] for f in defaults]
    dtail = ", ".join(dnames[:-1]) + (" and " + dnames[-1] if len(dnames) > 1 else dnames[0])
    return ("system disk " + " ".join(f[0] for f in given) + " (customer-specified); " + dtail
            + (" uses" if len(dnames) == 1 else " use") + " the default configuration")


def _component_label(lang, res, leg, assumptions, req, multi_type=False):
    itype = (leg.get("subject") or {}).get("instance_type") or ""
    if res == "instanceType":
        return "%s %s" % (COMPONENT[res][lang], itype)
    if res == "systemDisk":
        s = _disk_label(lang, assumptions)
    elif res == "bandwidth":
        mb = (req or {}).get("bandwidth_mbps") or (req or {}).get("internet_max_bandwidth_out")
        strat = (req or {}).get("internet_charge_type")
        s = COMPONENT[res][lang]
        if mb:
            s += " %s Mbps" % mb
        if strat:
            s += ({"zh": "（%s 按固定带宽）" % strat, "en": " (%s)" % strat}[lang]) if strat == "PayByBandwidth" else ({"zh": "（%s）" % strat, "en": " (%s)" % strat}[lang])
    else:
        s = COMPONENT[res][lang]
    # 一次问多个规格时，盘/带宽/整单行必须点出属于哪个规格：两个规格的同价盘行否则逐字相同，客户只能靠顺序猜。
    if multi_type and itype:
        s = {"zh": "%s（%s）" % (s, itype), "en": "%s (%s)" % (s, itype)}[lang]
    return s


def _avail_cell(lang, leg, kind):
    """可售状态格的唯一出口（询价/比价/合并三套布局共用）。
    kind 是这一行的性质：只有实例规格行真查过可售状态
    （DestinationResource=InstanceType），照实写、查不到写未确认；
    RI 行与 SP 行按裁定写「—」；盘/带宽/镜像/整单合计行没查过，也写「—」，不代答。"""
    if kind != "instanceType":
        return "—"
    return AVAIL.get((leg or {}).get("availability"), AVAIL["unknown"])[lang]


def _campaign_cell_for(lang, src, kind, resource=None):
    """活动格的唯一出口（六条布局共用）。
    src 既可以是腿（取 leg.campaigns），也可以是 comparison 某一侧的 campaigns 块。
    kind 是这一行的性质：SP 行按裁定写「—」；RI 行照 leg.campaigns 真实返回；
    spot 行没有活动时印公式（已裁定维持）；其余按 campaigns 有无。
    resource 非空时只留作用于该组件的活动（询价明细行用）。"""
    if kind == "sp":
        return "—"
    src = src or {}
    camps_src = src.get("campaigns") if "campaigns" in src else src
    camps = (camps_src or {}).get("applied_rules") or []
    if resource is not None:
        camps = [c for c in camps if not c.get("price_components") or resource in c.get("price_components")]
    if camps:
        return "；".join(c.get("description") or "" for c in camps)
    return SPOT_CONCESSION[lang] if kind == "spot" else NO_CAMPAIGN[lang]


def render_quote(payload, lang, confirmed=()):
    req = payload.get("request") or {}
    assumptions = payload.get("assumptions") or {}
    disp = payload.get("display") or {}
    legs = [(i, r) for i, r in enumerate(payload.get("results") or [])
            if r.get("result_kind") not in ("discount_comparison", "family_summary")]
    cur = _cur_of(payload, [l for _i, l in legs])
    rows, post = [], []
    types_q = []
    for _i, r in legs:
        t = (r.get("subject") or {}).get("instance_type") or ""
        if t and t not in types_q:
            types_q.append(t)
    multi_type = len(types_q) > 1
    traffic_excl = _traffic_excluded(payload, req)
    for i, leg in legs:
        dleg = _d(disp, "results", i)
        is_spot = (leg.get("billing") or {}).get("charge_type") == "spot"
        quoted = (leg.get("prices") or {}).get("trade_price") is not None
        where = _region_label(lang, leg, req)
        if not quoted:
            # 失败腿句统一走 helper：带 RequestId，载荷里有重试次数就点名。
            post.append(_failed_leg_sentence(lang, leg, req))
            continue
        comps = leg.get("component_prices") or []
        dcomps = (dleg or {}).get("component_prices") or []
        idx_by_res = {}
        for j, cp in enumerate(comps):
            idx_by_res.setdefault(cp.get("resource"), j)
        for res in ORDER:
            if res not in idx_by_res:
                continue
            j = idx_by_res[res]
            cp = comps[j]
            dc = dcomps[j] if j < len(dcomps) else {}
            trade = cp.get("trade_price")
            if res == "image":
                if trade in (None, "0", "0.000000") or (dc or {}).get("trade_price") in (None, "0.0000"):
                    continue
            if res != "image" and (trade in (None, "0", "0.000000") or (dc or {}).get("trade_price") in (None, "0.0000")):
                continue
            unit = _unit(lang, cur, leg)
            orig = (dc or {}).get("original_price") or cp.get("original_price")
            rows.append("| %s | %s | %s | %s | %s | %s %s | %s |" % (
                _component_label(lang, res, leg, assumptions, req, multi_type),
                where,
                _charge_label(lang, leg),
                ("%s %s" % (orig, unit)) if orig else "—",
                _campaign_cell_for(lang, leg, "spot" if is_spot else "quote", res),
                (dc or {}).get("trade_price") or cp.get("trade_price"), unit,
                # 可售状态只查了实例规格：实例行照实写，盘/带宽/镜像行没查过，不代答。
                _avail_cell(lang, leg, res)))
        dp = (dleg or {}).get("prices") or {}
        p = leg.get("prices") or {}
        unit = _unit(lang, cur, leg)
        orig_w = dp.get("original_price") or p.get("original_price")
        total_label = {"zh": "整单合计", "en": "whole-order total"}[lang]
        if traffic_excl:
            # 按流量那档的带宽费不在小时价里，标签不能让客户读成含带宽的整单。
            total_label += {"zh": "（不含流量费）", "en": " (excludes traffic fees)"}[lang]
        it_w = (leg.get("subject") or {}).get("instance_type") or ""
        if multi_type and it_w:
            total_label = {"zh": "%s · %s" % (total_label, it_w),
                           "en": "%s - %s" % (total_label, it_w)}[lang]
        rows.append("| %s | %s | %s | %s | %s | %s %s | %s |" % (
            total_label,
            where,
            _charge_label(lang, leg),
            ("%s %s" % (orig_w, unit)) if orig_w else "—",
            _campaign_cell_for(lang, leg, "spot" if is_spot else "quote"),
            dp.get("trade_price") or p.get("trade_price"), unit,
            _avail_cell(lang, leg, "total")))
    img = (assumptions.get("image_priced") or [{}])[0]
    if (img.get("trade_price") in (None, "0", "0.000000")):
        post.insert(0, _image_zero(lang, payload, payload.get("request") or {}))
    bw_note = _bandwidth_note(payload, lang, req, confirmed)
    if bw_note:
        post.append(bw_note)
    # 活动格只抄活动描述，失效限制与限购约束必须由模板承载，不能指望模型补写。
    camp_limit = _campaign_limit_sentence(payload, lang)
    if camp_limit and camp_limit not in post:
        post.append(camp_limit)
    # 询价布局也要转达 missing_items：results 为空时缺口句是原因/错误码/RequestId 的唯一载体。
    for s in _missing_sentences(payload, lang, req):
        if s not in post:
            post.append(s)
    post.extend(_spot_sentence(payload, lang, req))
    table = _table(lang, QUOTE_HEADER, SEP, rows)
    return table, post, cur


def _err_code(m):
    """缺口/失败腿的错误码：优先显式字段，其次从 message 取（miss_from_error 写成
    「Code: ...」，也有直接给裸码的）；取不到就不印，绝不编。"""
    code = m.get("error_code") or m.get("code")
    if code:
        return str(code)
    msg = str(m.get("message") or "")
    # miss_from_error 写成「Code: X ...」，先取冒号后的真码，别把字面量 Code 当码。
    mm = re.match(r"^Code:\s*([A-Za-z][A-Za-z0-9._\-]*)", msg)
    if mm:
        return mm.group(1)
    mm = re.match(r"^([A-Za-z][A-Za-z0-9._\-]*):", msg)
    if mm:
        return mm.group(1)
    if re.match(r"^[A-Za-z][A-Za-z0-9._\-]*$", msg):
        return msg
    return None


def _failed_leg_sentence(lang, leg, req):
    """失败腿句：带 RequestId，载荷里有重试次数就一并点名（错误码在 missing_items 句里）。"""
    src = leg.get("source") or {}
    rid = src.get("request_id") or ""
    rid_s = ("（RequestId %s）" % rid) if rid and lang == "zh" else (" (RequestId %s)" % rid) if rid else ""
    extra = ""
    att = src.get("attempts")
    if att not in (None, ""):
        extra = {"zh": "，已重试 %s 次" % att, "en": ", %s attempt(s)" % att}[lang]
    return FAILED_LEG[lang].format(
        type=((leg.get("subject") or {}).get("instance_type")) or "",
        where=_region_label(lang, leg, req), charge=_charge_label(lang, leg), rid=rid_s, extra=extra)


def _missing_sentences(payload, lang, req):
    """missing_items 的固定转达句：比较布局此前没有载体，缺口只能由模型自撰或整块吞掉。"""
    groups = []
    # 扫全族时顺带遇到的售罄规格属非阻断缺口，一律不渲染（rules 第 1 节）；
    # 只有客户点名的规格才出句。
    named = set(req.get("instance_types") or []) | set(req.get("sample_instance_types") or [])
    if req.get("instance_type"):
        named.add(req["instance_type"])
    family_sweep = bool(req.get("instance_families"))
    for m in (payload.get("missing_items") or []):
        sub = m.get("subject") or {}
        reason = m.get("reason") or ""
        where = _region_label(lang, {"subject": sub}, req)
        scope = sub.get("ri_scope")
        if scope == "Zone" and reason == "invalid_parameter":
            kind, label = "rizone", ""
        elif reason in ("unavailable", "sold_out"):
            if family_sweep and sub.get("instance_type") and sub["instance_type"] not in named:
                continue
            kind, label = "soldout", ""
        else:
            kind, label = "other", reason or "—"
        name = sub.get("instance_type") or sub.get("instance_family") or "—"
        key = (kind, where, label)
        for g in groups:
            if g["key"] == key:
                g["types"].append(name)
                g["items"].append(m)
                break
        else:
            groups.append({"key": key, "where": where, "label": label, "types": [name], "items": [m]})
    out = []
    for g in groups:
        tpl = {"rizone": MISSING_RI_ZONE, "soldout": MISSING_SOLD_OUT, "other": MISSING_OTHER}[g["key"][0]]
        if g["key"][0] != "other":
            types = ("、".join(g["types"]) if lang == "zh" else ", ".join(g["types"]))
            out.append(tpl[lang].format(types=types, where=g["where"], reason=g["label"]))
            continue
        # 出价缺口逐腿出句：RequestId 是每条腿自己的，合并成一句就只剩第一条的。
        for m in g["items"]:
            sub = m.get("subject") or {}
            name = sub.get("instance_type") or sub.get("instance_family") or "—"
            rid = m.get("request_id") or ""
            rids = ("，RequestId %s" % rid) if rid and lang == "zh" else (", RequestId %s" % rid) if rid else ""
            # 缺口句必须带原因＋RequestId；错误码/重试次数载荷里有才在括号外补记，查不到不编。
            reason = m.get("reason") or "—"
            s = tpl[lang].format(types=name, where=g["where"], reason=reason, rid=rids)
            extra = ""
            code = _err_code(m)
            if code:
                extra += {"zh": "，错误码 %s" % code, "en": ", error code %s" % code}[lang]
            att = m.get("attempts")
            if att not in (None, ""):
                extra += {"zh": "，已重试 %s 次" % att, "en": ", %s attempt(s)" % att}[lang]
            if extra:
                s = s[:-1] + extra + s[-1]
            out.append(s)
    return out


def render_comparison(payload, lang):
    req = payload.get("request") or {}
    disp = payload.get("display") or {}
    legs = [(i, r) for i, r in enumerate(payload.get("results") or [])
            if r.get("result_kind") in ("discount_comparison", "subscription_sp_price_comparison",
                                        "ri_price")]
    cur = _cur_of(payload, [l for _i, l in legs])
    groups = {}
    for i, leg in legs:
        key = ((leg.get("subject") or {}).get("region_id"), (leg.get("subject") or {}).get("instance_type"))
        groups.setdefault(key, []).append((i, leg))
    tables, post = [], []
    hourly = _hour_unit(lang, cur)

    def _hc(v):
        # 小时价缺失整格「—」，不缀单位让客户以为有价。
        return "—" if v in (None, "") else "%s %s" % (v, hourly)
    for key, members in groups.items():
        first_i, first_leg = members[0]
        comp = first_leg.get("comparison") or {}
        dcomp = _d(disp, "results", first_i, "comparison") or {}
        where = _region_label(lang, first_leg, req)
        avail = _avail_cell(lang, first_leg, "instanceType")
        rows = []
        payg = comp.get("pay_as_you_go") or {}
        dpayg = dcomp.get("pay_as_you_go") or {}
        rows.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
            CHARGE["pay_as_you_go"][lang], where,
            {"zh": "一小时，无承诺", "en": "one hour, no commitment"}[lang],
            {"zh": "—（小时报价，无期限总额）", "en": "- (hourly quote, no term total)"}[lang],
            "—",
            _hc(dpayg.get("unit_hourly_price")),
            {"zh": "基准", "en": "baseline"}[lang],
            _hc(dpayg.get("compute_unit_hourly_price")),
            {"zh": "基准", "en": "baseline"}[lang],
            _campaign_cell_for(lang, payg.get("campaigns"), "payg"), avail))
        kind = first_leg.get("result_kind")
        if kind == "subscription_sp_price_comparison":
            seen_sub, sp_best, sp_share = set(), {}, {}
            for i, leg in members:
                c3 = leg.get("comparison") or {}
                d3 = _d(disp, "results", i, "comparison") or {}
                bsub = leg.get("billing") or {}
                per = bsub.get("period_iso8601")
                sub, dsub = c3.get("subscription") or {}, d3.get("subscription") or {}
                if sub.get("unit_hourly_price") and per not in seen_sub:
                    seen_sub.add(per)
                    disc, cdisc = _disc_pair(dsub, lang)
                    sub_lab, term_lab = _sub_labels(lang, per, bsub.get("provider_period"))
                    rows.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
                        sub_lab, where, term_lab,
                        _money(dsub.get("term_total_price"), cur),
                        _money(dsub.get("compute_term_total_price"), cur),
                        _hc(dsub.get("unit_hourly_price")), disc or "—",
                        _hc(dsub.get("compute_unit_hourly_price")), cdisc or "—",
                        _campaign_cell_for(lang, sub.get("campaigns") or leg.get("campaigns"), "sub"), avail))
                spn, dspn = c3.get("savings_plan") or {}, d3.get("savings_plan") or {}
                if not spn.get("unit_hourly_price"):
                    continue
                # 同一条 SP 只出一行：包月腿给的是摊到当月的份额、包年腿给的是整份承诺，
                # 两行除期限总额外逐字相同，留着只会让客户以为算错了。留承诺总额那一行。
                k3 = (spn.get("sp_type"), spn.get("pay_mode"), spn.get("cycle"))
                commit = spn.get("contract_total_commitment") == spn.get("term_total_price")
                prev = sp_best.get(k3)
                if prev is None or (commit and not prev[0]):
                    sp_best[k3] = (commit, spn, dspn)
                if not commit:
                    sp_share[k3] = dspn.get("term_total_price") or spn.get("term_total_price")
            for k3, (_commit, spn, dspn) in sp_best.items():
                rows.append(_sp_row(lang, spn, dspn, where, cur, hourly, post,
                                    share_total=sp_share.get(k3)))
        elif kind == "ri_price":
            seen_ri, sp_best3 = set(), {}
            for i, leg in members:
                c3 = leg.get("comparison") or {}
                d3 = _d(disp, "results", i, "comparison") or {}
                ri3, dri3 = c3.get("reserved_instance") or {}, d3.get("reserved_instance") or {}
                if not ri3.get("unit_hourly_price"):
                    continue
                b3 = leg.get("billing") or {}
                scope = b3.get("ri_scope") or "Region"
                pay = b3.get("payment_option") or "zero"
                per = b3.get("period_iso8601")
                # 每条腿都带同一个 reserved_instance 侧（2 种 SP 类型 × 3 种预付＝6 腿），
                # 不去重就把同一条 RI 行逐字印两遍。
                k5 = (scope, pay, per)
                dup = k5 in seen_ri
                seen_ri.add(k5)
                comp_u3 = dri3.get("compute_unit_hourly_price") or ri3.get("compute_unit_hourly_price")
                payg_comp = dpayg.get("compute_unit_hourly_price") or payg.get("compute_unit_hourly_price")
                if comp_u3 and payg_comp:
                    _rc3 = ri3.get("compute_unit_hourly_price")
                    _pc3 = payg.get("compute_unit_hourly_price")
                    cdisc3 = _disc_pair(dri3, lang, _disc_fb(
                        lang, comp_u3, comp_u3, payg_comp, payg_comp, raw=ri3,
                        raw_hours=(_rc3, _rc3, _pc3, _pc3)))[1] or "—"
                else:
                    cdisc3 = "—"
                spn, dspn = c3.get("savings_plan") or {}, d3.get("savings_plan") or {}
                if spn.get("unit_hourly_price"):
                    k3 = (spn.get("sp_type"), spn.get("pay_mode"), spn.get("cycle"))
                    commit = spn.get("contract_total_commitment") == spn.get("term_total_price")
                    prev = sp_best3.get(k3)
                    if prev is None or (commit and not prev[0]):
                        sp_best3[k3] = (commit, spn, dspn)
                if dup:
                    continue
                rows.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
                    RI_ROW[lang].format(scope=RI_SCOPE.get(scope, RI_SCOPE["Region"])[lang],
                                        pay=PAY_MODE.get(pay, PAY_MODE["zero"])[lang]),
                    where, _sub_labels(lang, per, b3.get("provider_period"))[1],
                    _money(dri3.get("term_total_price"), cur),
                    _money(dri3.get("compute_term_total_price"), cur),
                    _hc(dri3.get("unit_hourly_price")),
                    _disc_pair(dri3, lang)[0] or "—",
                    _hc(comp_u3), cdisc3,
                    _campaign_cell_for(lang, leg, "ri"), _avail_cell(lang, leg, "ri")))
            for _commit, spn, dspn in sp_best3.values():
                rows.append(_sp_row(lang, spn, dspn, where, cur, hourly, post))
        for side, charge in ((("monthly", "monthly"), ("yearly", "yearly"))
                             if kind == "discount_comparison" else ()):
            s_ = comp.get(side) or {}
            ds = dcomp.get(side) or {}
            if not s_:
                continue
            # 期限从这一侧自己的 period_iso8601/provider_period 读：P3M/P2Y 不能印成一个月/一年。
            # 注意用局部变量名，避免覆盖外层 kind（discount_comparison）。
            pk, pn = _parse_period(s_.get("period_iso8601"), s_.get("provider_period"))
            period = _period_term_label(lang, pk, pn)
            bill_lab = _period_billing_label(lang, pk, pn) or CHARGE[charge][lang]
            tag = ({"zh": "（活动价）", "en": " (campaign price)"}[lang] if s_.get("campaigns") else "")
            disc, cdisc = _disc_pair(ds, lang)
            rows.append("| %s | %s | %s | %s%s | %s | %s | %s | %s | %s | %s | %s |" % (
                bill_lab,
                where, period,
                _money(ds.get("term_total_price"), cur), tag,
                _money(ds.get("compute_term_total_price"), cur),
                _hc(ds.get("unit_hourly_price")),
                disc or ({"zh": "基准", "en": "baseline"}[lang]),
                _hc(ds.get("compute_unit_hourly_price")),
                cdisc or ({"zh": "基准", "en": "baseline"}[lang]),
                _campaign_cell_for(lang, s_.get("campaigns"), side), avail))
        for i, leg in (members if kind == "discount_comparison" else []):
            c2 = leg.get("comparison") or {}
            d2 = _d(disp, "results", i, "comparison") or {}
            sp = c2.get("sp") or {}
            dsp = d2.get("sp") or {}
            if not sp:
                continue
            # SP 行（含份额后缀、未配计算费率提示、活动/状态两格）只由 _sp_row 拼。
            rows.append(_sp_row(lang, sp, dsp, where, cur, hourly, post))
        head = ("**%s %s**\n\n" % (where, key[1])) if len(groups) > 1 else ""
        tables.append(_table(lang, COMPARE_HEADER, SEP11, rows, head=head))
    camp_limit = _campaign_limit_sentence(payload, lang)
    if camp_limit and camp_limit not in post:
        post.append(camp_limit)
    for s in _missing_sentences(payload, lang, req):
        if s not in post:
            post.append(s)
    img = (payload.get("assumptions") or {}).get("image_priced") or [{}]
    if (img[0] or {}).get("trade_price") in (None, "0", "0.000000"):
        post.append(_image_zero(lang, payload, payload.get("request") or {}))
    return tables, post, cur



RATE_HEADER_LABEL = {"zh": "模块", "en": "module"}
RATE_BASELINE = {
    "zh": "下表折扣均相对按量付费，合约周期为{cycle}；查询条件：{region}、规格族 {family}；{tail}。",
    "en": "Every rate below is relative to pay-as-you-go; contract cycle {cycle}; query: {region}, family {family}; {tail}.",
}
# 全腿失败时周期未知：不印「合约周期为—」这种占位病句，整段省略。
RATE_BASELINE_NOCYCLE = {
    "zh": "下表折扣均相对按量付费；查询条件：{region}、规格族 {family}；{tail}。",
    "en": "Every rate below is relative to pay-as-you-go; query: {region}, family {family}; {tail}.",
}
RATE_MERGED_BW = {
    "zh": "公网带宽各档位返回的费率一致，合并为一行",
    "en": "all public-bandwidth tiers returned the same rate, merged into one row",
}
RATE_PLAIN_BW = {"zh": "公网带宽取 {spec}", "en": "public bandwidth tier {spec}"}
RATE_CONFIRMED = {
    "zh": "{list}均来自你的确认",
    "en": "{list} all come from your confirmation",
}
RATE_CONFIRMED_ONE = {
    "zh": "{list}来自你的确认",
    "en": "{list} comes from your confirmation",
}


def _confirmed_clause(items, lang, seen=""):
    # items 是 (维度名, 实际取值或 None) 列表：署名必须回显值（「操作系统 Linux」），
    # 取不到值就退回只署名维度，绝不印 None，也不印内部字段名。
    # 基线句前面已经写过的值不再重复一遍（配置只说一次）。
    labs = [("%s %s" % (lab, val)) if val and val not in seen else lab
            for lab, val in items]
    tpl = RATE_CONFIRMED_ONE if len(labs) == 1 else RATE_CONFIRMED
    joined = {"zh": "、".join(labs), "en": ", ".join(labs)}[lang]
    # 中文句里值以 ASCII 字母数字收尾时（如 Linux、PL1），与「来自」之间留一个空格。
    if lang == "zh" and joined and joined[-1].isascii() and joined[-1].isalnum():
        joined += " "
    return tpl[lang].format(list=joined)


# 确认维度的取值来源（request 键按新旧两种回显写法都收）：只印值，不印键名。
_CONFIRM_VALUE_FIELDS = {
    "region": ("regions", "region_ids", "region"),
    "zone": ("zones", "zone_ids", "zone"),
    "instance-type": ("instance_types", "instance_type"),
    "instance-family": ("instance_families", "instance_family"),
    "family": ("instance_families", "instance_family"),
    "sample-instance-types": ("sample_instance_types",),
    "charge-types": ("charge_types",),
    "sp-type": ("sp_types", "sp_type"),
    "sp-pay-mode": ("sp_pay_modes", "sp_pay_mode"),
    "sp-cycle": ("sp_cycles", "sp_cycle"),
    "system-disk-category": ("system_disk_category",),
    "system-disk-size": ("system_disk_size",),
    "system-disk-pl": ("system_disk_pl", "system_disk_performance_level"),
    "system-disk": ("system_disk_category", "system_disk_size", "system_disk_pl",
                    "system_disk_performance_level"),
    "disk": ("system_disk_category", "system_disk_size", "system_disk_pl",
             "system_disk_performance_level"),
    "bandwidth": ("bandwidth_mbps", "internet_max_bandwidth_out"),
    "bandwidth-mbps": ("bandwidth_mbps", "internet_max_bandwidth_out"),
    "internet-charge-type": ("internet_charge_type",),
    "platform": ("platform",),
    "spot-strategy": ("spot_strategy",),
    "scope": ("scopes", "scope"),
    "scopes": ("scopes", "scope"),
    "term": ("term", "durations"),
    "durations": ("durations", "term"),
    "monthly-period": ("monthly_period", "durations"),
    "yearly-period": ("yearly_period", "durations"),
    "payment-options": ("payment_options",),
    "image-id": ("image_id",),
    "quantity": ("quantity",),
    "spot-price-limit": ("spot_price_limit",),
    "spot-duration": ("spot_duration",),
}
# 有对客映射的维度印映射后的可读值，避免把内部枚举原样甩给客户。
_CONFIRM_VALUE_MAPS = {
    "sp-type": SP_TYPE, "sp-pay-mode": PAY_MODE, "payment-options": PAY_MODE,
    "charge-types": CHARGE, "scope": RI_SCOPE, "scopes": RI_SCOPE,
}


def _confirm_value(key, req, lang):
    """从 request 取该确认维度的实际取值；查不到返回 None（退回只署名维度）。"""
    req = req or {}
    vals = []
    for field in _CONFIRM_VALUE_FIELDS.get(key, ()):
        v = req.get(field)
        if v in (None, "", []):
            continue
        for x in (v if isinstance(v, list) else [v]):
            if x in (None, ""):
                continue
            m = _CONFIRM_VALUE_MAPS.get(key)
            if m and str(x) in m:
                x = m[str(x)][lang]
            elif key in ("term", "durations"):
                # 期限内部码（P1Y/P1M）红线禁对客；确认句同样只写人话。
                kind, n = _parse_period(str(x))
                x = _period_term_label(lang, kind, n) if kind else str(x)
            elif key in ("monthly-period", "yearly-period") and str(x).isdigit():
                x = _period_term_label(lang, "month" if key == "monthly-period" else "year", int(x))
            elif key == "zone" and lang == "zh":
                # 维度名已是「可用区」，取值只写字母，避免「可用区 可用区H」叠词。
                x = str(x)[-1:].upper()
            elif key in ("region",) and lang == "zh" and str(x) in REGION_ZH:
                name = REGION_ZH[str(x)]
                mm = re.search(u"（(.+?)）", name)
                x = mm.group(1) if mm else name
            if str(x) not in vals:
                vals.append(str(x))
        if vals:
            break
    if not vals:
        return None
    return {"zh": "、", "en": ", "}[lang].join(vals)


def _confirmed_items(confirmed, lang, req=None):
    """(维度名, 取值) 列表，按维度名去重；取值从 request 回显。"""
    seen, out = set(), []
    for c in confirmed or ():
        key = str(c).strip().replace("_", "-")
        lab = CONFIRM_LABEL[lang].get(key)
        if not lab or lab in seen:
            continue
        seen.add(lab)
        out.append((lab, _confirm_value(key, req, lang)))
    return out
CONFIRM_LABEL = {
    "zh": {"region": "地域", "zone": "可用区", "instance-type": "实例规格", "instance-family": "规格族",
           "family": "规格族", "sample-instance-types": "抽样规格", "charge-types": "计费方式",
           "sp-type": "SP 类型", "sp-pay-mode": "预付方式", "sp-cycle": "合约周期",
           "system-disk": "系统盘", "system-disk-size": "系统盘", "system-disk-category": "系统盘",
           "system-disk-pl": "系统盘", "disk": "系统盘", "bandwidth": "公网带宽",
           "bandwidth-mbps": "公网带宽", "internet-charge-type": "带宽计费方式",
           "platform": "操作系统", "spot-strategy": "抢占式策略",
           "scope": "预留范围", "scopes": "预留范围", "term": "期限",
           "payment-options": "预付方式", "image-id": "镜像 ID",
           "durations": "期限", "quantity": "数量", "monthly-period": "期限",
           "yearly-period": "期限", "spot-price-limit": "抢占式限价", "spot-duration": "保护期"},
    "en": {"region": "region", "zone": "zone", "instance-type": "instance type",
           "instance-family": "instance family", "family": "instance family",
           "sample-instance-types": "sample types", "charge-types": "charge types",
           "sp-type": "SP type", "sp-pay-mode": "prepayment mode", "sp-cycle": "contract cycle",
           "system-disk": "system disk", "system-disk-size": "system disk",
           "system-disk-category": "system disk", "system-disk-pl": "system disk",
           "disk": "system disk", "bandwidth": "public bandwidth",
           "bandwidth-mbps": "public bandwidth", "internet-charge-type": "bandwidth billing",
           "platform": "OS", "spot-strategy": "spot strategy",
           "scope": "RI scope", "scopes": "RI scope", "term": "term",
           "payment-options": "payment option", "image-id": "image ID",
           "durations": "term", "quantity": "quantity", "monthly-period": "term",
           "yearly-period": "term", "spot-price-limit": "spot price limit",
           "spot-duration": "protection period"},
}


def _confirmed_labels(confirmed, lang):
    seen, out = set(), []
    for c in confirmed or ():
        lab = CONFIRM_LABEL[lang].get(str(c).strip().replace("_", "-"))
        if lab and lab not in seen:
            seen.add(lab)
            out.append(lab)
    return out


def _traffic_excluded(payload, req):
    """按流量计费、且表里没有非零带宽行 ⇒ 上方小时价不含流量费。"""
    if (req.get("internet_charge_type") or "") != "PayByTraffic":
        return False
    if not (req.get("bandwidth_mbps") or req.get("internet_max_bandwidth_out")):
        return False
    for r in payload.get("results") or []:
        if r.get("result_kind") in ("family_summary",):
            continue
        for cp in r.get("component_prices") or []:
            if cp.get("resource") == "bandwidth" and cp.get("trade_price") not in (None, "0", "0.000000"):
                return False
    return True


def _bandwidth_note(payload, lang, req, confirmed=()):
    """带宽按流量计费或客户确认过带宽却没配时出句；表里已有非零带宽行就不出。"""
    for r in payload.get("results") or []:
        if r.get("result_kind") in ("family_summary",):
            continue
        for cp in r.get("component_prices") or []:
            if cp.get("resource") == "bandwidth" and cp.get("trade_price") not in (None, "0", "0.000000"):
                return None
    mbps = req.get("bandwidth_mbps") or req.get("internet_max_bandwidth_out")
    strat = req.get("internet_charge_type") or ""
    if mbps and strat == "PayByTraffic":
        return BW_TRAFFIC[lang].format(mbps=mbps, strat=strat)
    labels = _confirmed_labels(confirmed, "zh") + _confirmed_labels(confirmed, "en")
    if not mbps and any(x in labels for x in ("公网带宽", "带宽计费方式", "public bandwidth", "bandwidth billing")):
        return BW_UNCONFIGURED[lang]
    return None


def _spot_sentence(payload, lang, req):
    # 只有真出了抢占式行的腿才配这句：该腿失败没行时再说「上表抢占式价格…」就是空指。
    legs = [r for r in payload.get("results") or []
            if r.get("result_kind") not in ("family_summary",)
            and (r.get("billing") or {}).get("charge_type") == "spot"
            and (r.get("prices") or {}).get("trade_price") is not None]
    if not legs:
        return []
    groups = {}
    for leg in legs:
        if (leg.get("billing") or {}).get("charge_type") != "spot":
            continue
        hours, limit = None, None
        for n in leg.get("note_codes") or []:
            prm = n.get("params") or {}
            if n.get("code") == "spot_protection":
                hours = str(prm.get("hours") or "")
            elif n.get("code") == "spot_bid_limit":
                limit = str(prm.get("limit") or "")
        if hours is None and limit is None:
            continue
        where = _region_label(lang, leg, req)
        groups.setdefault((hours, limit), [])
        if where not in groups[(hours, limit)]:
            groups[(hours, limit)].append(where)
    clauses = [SPOT_NATURE_CLAUSE[lang]]
    for (hours, limit), wheres in groups.items():
        c = (SPOT_PROTECTION_ZERO_CLAUSE if hours == "0" else SPOT_PROTECTION_CLAUSE)[lang].format(h=hours)
        if limit:
            c = c + {"zh": "；", "en": "; "}[lang] + SPOT_BID_LIMIT_CLAUSE[lang].format(limit=limit)
        if len(groups) > 1:
            c = "%s %s" % ("、".join(wheres), c)
        clauses.append(c)
    sep, end = {"zh": ("；", "。"), "en": ("; ", ".")}[lang]
    return [sep.join(clauses) + end]


MODULE_ORDER = ["实例规格", "操作系统", "系统盘", "公网带宽"]
MODULE_ORDER_EN = ["instance spec", "operating system", "system disk", "public bandwidth"]
CYCLE_ZH = {"1:Year": "一年（1:Year）", "3:Year": "三年（3:Year）", "5:Year": "五年（5:Year）"}


def _disc_pair(src, lang, fb=("", "")):
    """中文一种形态（折数），英文一种形态（百分比），同一语言绝不堆叠两种。"""
    if lang == "en":
        d = src.get("savings_rate") or fb[0]
        c = src.get("compute_savings_rate") or fb[1]
        return ((d + "% less") if d else "", (c + "% less") if c else "")
    d = src.get("chinese_discount") or fb[0]
    c = src.get("compute_chinese_discount") or fb[1]
    return ((d + " 折") if d else "", (c + " 折") if c else "")


def _no_rate(cdisc, lang):
    """实例规格折扣显示满折＝该规格族没配 SP 计算费率、实例部分按按量价计（rules 的口径）。"""
    if not cdisc:
        return False
    return cdisc.startswith("10.00 ") if lang == "zh" else cdisc.startswith("0.00%")


def _disc_fb(lang, unit, comp_u, payg_unit, payg_comp=None, raw=None, raw_hours=None):
    """display 缺值时的兜底：先截断原值折数，原值也没有才相除——相除必须用原值小时价，
    拿四位显示价相除会二次舍入（实测 0.409640/2.048200 恰好 2.00，显示价相除得 1.99）。
    原值小时价逐组件取：整单原值缺了不连累仅实例规格那一列也退回显示价相除。"""
    raw = raw or {}
    ru, rc, rpu, rpc = raw_hours or (None, None, None, None)
    du = ru if ru is not None else unit
    dc = rc if rc is not None else comp_u
    dpu = rpu if rpu is not None else payg_unit
    dpc = rpc if rpc is not None else (rpu if rpu is not None
                                       else (payg_comp if payg_comp is not None else payg_unit))
    if lang == "en":
        # 原值 savings_rate 是「省下的比例」（1−应付比例），直接 ×100 截断；
        # 再取补数就把 57% 印成 43%。
        d = (_pct_saved(raw["savings_rate"]) if raw.get("savings_rate") is not None
             else _pct_less_div(du, dpu))
        c = (_pct_saved(raw["compute_savings_rate"]) if raw.get("compute_savings_rate") is not None
             else _pct_less_div(dc, dpc))
        return (d, c)
    d = (_zhe_raw(raw["chinese_discount"]) if raw.get("chinese_discount") is not None
         else _zhe_div(du, dpu))
    c = (_zhe_raw(raw["compute_chinese_discount"]) if raw.get("compute_chinese_discount") is not None
         else _zhe_div(dc, dpc))
    return (d, c)


def _raw_hours(leg):
    """这条腿的原值小时价（整单、仅实例规格），供兜底相除用。"""
    p = leg.get("prices") or {}
    u = p.get("unit_hourly_price")
    c = leg.get("compute_unit_hourly_price")
    if not c:
        for cp in leg.get("component_prices") or []:
            if cp.get("resource") == "instanceType":
                c = cp.get("unit_hourly_price")
                break
    return u, (c or u)


def _trunc2(value):
    """显示精度的唯一权威：一律截断到两位小数（ROUND_DOWN），绝不四舍五入。
    折数、百分比、兜底相除全部经这里落地，别处不再自己 quantize。"""
    from decimal import Decimal as D, ROUND_DOWN
    return str(D(str(value)).quantize(D("0.01"), rounding=ROUND_DOWN))


def _zhe(rate):
    """rate 是应付比例（0.4300）⇒ 中文折数（4.30）。"""
    from decimal import Decimal as D
    return _trunc2(D(str(rate)) * 10)


def _zhe_raw(value):
    # 原值已是折数（5.533675），只截断到显示精度，绝不再乘 10、绝不四舍五入。
    return _trunc2(value)


def _rate_cell(lang, rate):
    """率表格子的唯一出口：中文一种形态（折数）、英文一种形态（百分比），
    同一语言绝不堆叠两种；取整一律走 _trunc2。"""
    return (_zhe(rate) + " 折") if lang == "zh" else (_pct_less(rate) + "% less")


def render_rate_table(payload, lang, confirmed=()):
    req = payload.get("request") or {}
    assumptions = payload.get("assumptions") or {}
    results = [r for r in payload.get("results") or [] if r.get("result_kind") == "sp_discount_rate"] or \
              [r for r in payload.get("results") or [] if (r.get("billing") or {}).get("charge_type") == "sp"]
    # 多地域/多合约周期必须各出一张表：挤在一张网格里后写的费率覆盖先写的，
    # 客户看到的就不是他问的那一档。
    parts = {}
    for r in results:
        b = r.get("billing") or {}
        gk = ((r.get("subject") or {}).get("region_id"), b.get("provider_period") or b.get("cycle"))
        parts.setdefault(gk, []).append(r)
    if len(parts) > 1:
        baselines, tables, post = [], [], []
        for grp in parts.values():
            sub = dict(payload)
            sub["results"] = grp
            b, t, p = render_rate_table(sub, lang, confirmed)
            baselines.append(b)
            tables.append(t)
            for x in p:
                if x not in post:
                    post.append(x)
        return "\n\n".join(baselines), "\n\n".join(tables), post
    cat = ((assumptions.get("system_disk_priced") or [{"category": "cloud_essd"}])[0] or {}).get("category") or "cloud_essd"
    iface_name = {"cloud_essd": "增强型SSD云盘", "cloud_efficiency": "高效云盘",
                  "cloud_ssd": "SSD 云盘", "cloud": "普通云盘",
                  "cloud_auto": "AutoPL云盘", "cloud_essd_entry": "cloud_essd_entry"}.get(cat, cat)
    # 盘档位字面量两站不同（cloud_auto 国际站拼作 cloud_auto）：按映射表全收。
    _entry = _DISK_SPN.get(cat) or {}
    _specs = _entry.get("spn_spec")
    disk_accept = list(_specs) if isinstance(_specs, list) else ([_specs] if _specs else [])
    if iface_name not in disk_accept:
        disk_accept.append(iface_name)
    cols = []
    seen = set()
    for r in results:
        b = r.get("billing") or {}
        key = (b.get("sp_type"), b.get("payment_option"))
        if key not in seen:
            seen.add(key)
            cols.append(key)
    col_order = [(t, m) for t in ("ecs", "universal") for m in ("zero", "half", "total") if (t, m) in seen]
    col_order += [k for k in cols if k not in col_order]
    grid = {}
    bw_specs = {}
    sources = set()
    unconfigured = []
    for r in results:
        b = r.get("billing") or {}
        key = (b.get("sp_type"), b.get("payment_option"))
        for m in (r.get("discount") or {}).get("module_breakdown") or []:
            # 模块名走 spn-modules 映射归一：国际站返回「实例」也要落到实例规格行。
            res = m.get("resource") or _MOD2RES.get(m.get("module") or "")
            mod = _RES2CANON.get(res, m.get("module") or "")
            spec = m.get("spec")
            rate = m.get("rate")
            sources.add(m.get("source_field"))
            if mod == "公网带宽":
                bw_specs.setdefault(key, {})[spec] = rate
                continue
            if mod == "系统盘" and disk_accept and spec not in disk_accept:
                continue
            if rate is None:
                unconfigured.append("%s·%s·%s" % (key[0], key[1], mod))
                continue
            grid[(key, mod)] = rate
    bw_merged = {}
    for key, specs in bw_specs.items():
        vals = set(v for v in specs.values() if v is not None)
        if len(vals) == 1:
            bw_merged[key] = (True, vals.pop(), None)
        else:
            bw_merged[key] = (False, None, specs)
    header = "| %s | %s |" % (RATE_HEADER_LABEL[lang], " | ".join(
        ("%s·%s" % (SP_TYPE.get(t, SP_TYPE["ecs"])[lang], PAY_MODE.get(m, PAY_MODE["zero"])[lang])) for t, m in col_order))
    sep = "|---|" + "---|" * len(col_order)
    rows = []
    mods = MODULE_ORDER if lang == "zh" else MODULE_ORDER_EN
    for idx, mod in enumerate(MODULE_ORDER):
        cells = []
        for key in col_order:
            if mod == "公网带宽":
                merged, rate, specs = bw_merged.get(key, (True, None, None))
                if merged and rate is not None:
                    cells.append(_rate_cell(lang, rate))
                elif specs:
                    cells.append({"zh": "／", "en": " / "}[lang].join(
                        "%s %s" % (spec, _rate_cell(lang, v))
                        for spec, v in specs.items() if v))
                else:
                    cells.append({"zh": "未配置", "en": "unconfigured"}[lang])
            else:
                rate = grid.get((key, mod))
                cells.append(_rate_cell(lang, rate) if rate is not None
                             else {"zh": "未配置", "en": "unconfigured"}[lang])
        rows.append("| %s | %s |" % (mods[idx], " | ".join(cells)))
    table = "\n".join([header, sep] + rows)
    sub0 = dict((results[0].get("subject") or {}) if results else {})
    sub0["region_id"] = sub0.get("region_id") or (req.get("region_ids") or [""])[0]
    region = _region_label(lang, {"subject": sub0}, req)
    family = "、".join(req.get("instance_families") or [])
    disk_spec = _disk_spec(assumptions) or "cloud_essd 40GiB PL1"
    # 逐字段判默认披露；没有计价盘记录时沿用旧口径兜底。
    disk = _disk_clause(lang, req, assumptions, confirmed, default_style="rate")
    if disk is None:
        named = (bool(req.get("system_disk_category") or req.get("system_disk_size")
                 or req.get("system_disk_performance_level") or req.get("system_disk_pl"))
            or bool(assumptions.get("system_disk_user_specified"))
            or "系统盘" in _confirmed_labels(confirmed, "zh")
            or "system disk" in _confirmed_labels(confirmed, "en"))
        disk = ({"zh": "系统盘 " + disk_spec, "en": "system disk " + disk_spec}[lang] if named else
                {"zh": "系统盘未指定，按默认档 " + disk_spec + " 渲染", "en": "system disk not specified, rendered at the default tier " + disk_spec}[lang])
    first_bw = bw_merged.get(col_order[0], (True, None, None)) if col_order else (True, None, None)
    bw = RATE_MERGED_BW[lang] if first_bw[0] else RATE_PLAIN_BW[lang].format(
        spec={"zh": "、", "en": ", "}[lang].join(str(x) for x in (first_bw[2] or {})))
    cycle = ((results[0].get("billing") or {}).get("provider_period")) if results else None
    clauses = [x for x in (disk, bw) if x]
    tmpl = RATE_BASELINE[lang] if cycle else RATE_BASELINE_NOCYCLE[lang]
    baseline = tmpl.format(
        cycle=CYCLE_ZH.get(cycle, cycle) if lang == "zh" else (cycle or ""),
        region=region,
        family=family,
        tail={"zh": "；".join(clauses), "en": "; ".join(clauses)}[lang])
    post = []
    post.append(_footer_for(lang, results))
    if confirmed:
        # 率查询的 API 不收 platform，操作系统不是本次查询条件，确认句也不点名它。
        os_label = {"zh": "操作系统", "en": "OS"}[lang]
        items = [it for it in _confirmed_items(confirmed, lang, req) if it[0] != os_label]
        if items:
            sep, end = {"zh": ("；", "。"), "en": ("; ", ".")}[lang]
            baseline = baseline.rstrip(end) + sep + _confirmed_clause(items, lang, baseline) + end
    return baseline, table, post


def _hist_unit(lang, cur, verified):
    # 单位没核验就绝不标每小时：这是 §2.3 的规定，也是 e21 的 forbidden 项。
    if not verified:
        return cur
    return {"zh": "%s/小时" % cur, "en": "%s/hour" % cur}[lang]


def _hist_value(dstats, stats, key, unit):
    v = dstats.get(key)
    if v is None:
        v = stats.get(key)
    if v is None:
        return None
    return "%s %s" % (v, unit) if unit else str(v)


def _hist_money(v, cur):
    if v in (None, "", "—"):
        return "—"
    return "%s %s" % (v, cur) if cur else str(v)


def _hist_origin_missing(rec):
    raw = rec.get("origin_price")
    if raw in (None, ""):
        return True
    try:
        return float(raw) <= 0
    except (TypeError, ValueError):
        return True


def _hist_status(lang, rec):
    if rec.get("record_valid"):
        return HIST_STATUS_NO_DISCOUNT[lang] if _hist_origin_missing(rec) else HIST_STATUS_COUNTED[lang]
    if rec.get("conflict"):
        return HIST_STATUS_CONFLICT[lang]
    if not rec.get("timestamp_valid"):
        return HIST_STATUS_BAD_TIME[lang]
    return HIST_STATUS_BAD_SPOT[lang]


HIST_UNIT_SCOPE = {"zh": "{zones}：{sentence}", "en": "zone(s) {zones}: {sentence}"}


def _zone_label(lang, zid):
    if not zid:
        return "—"
    return "可用区%s" % zid[-1].upper() if lang == "zh" else zid


def render_spot_history(payload, lang, confirmed=()):
    """spot 历史价的成品答案：结论句、每可用区的查询条件基线句＋统计表＋明细表、表后句。"""
    disp = payload.get("display") or {}
    req = payload.get("request") or {}
    legs = [(i, r) for i, r in enumerate(payload.get("results") or [])
            if r.get("result_kind") == "spot_price_history"]
    if not legs:
        return None
    blocks, per_leg, capped, partial = [], [], [], False
    for i, leg in legs:
        hist = leg.get("spot_history") or {}
        dhist = _d(disp, "results", i, "spot_history") or {}
        stats, dstats = hist.get("statistics") or {}, dhist.get("statistics") or {}
        records = hist.get("records") or []
        drecords = dhist.get("records") or []
        cur = leg.get("currency") or (payload.get("assumptions") or {}).get("preferred_currency") or ""
        verified = bool(hist.get("unit_verified"))
        unit = _hist_unit(lang, cur, verified)
        sub = leg.get("subject") or {}
        rid = sub.get("region_id") or (req.get("region_ids") or [""])[0]
        zid = sub.get("zone_id") or ""
        it = sub.get("instance_type") or (req.get("instance_types") or [""])[0]
        params = (leg.get("source") or {}).get("params") or {}
        billing = leg.get("billing") or {}
        duration = billing.get("spot_duration")
        if duration is None:
            duration = req.get("spot_duration")
        where = _region_label(lang, leg, req)
        baseline = HIST_BASELINE[lang].format(
            region=_region_label(lang, {"subject": {"region_id": rid}}, req),
            zone=_zone_label(lang, zid), type=it,
            network=params.get("NetworkType") or req.get("network_type") or "—",
            ostype=params.get("OSType") or "—",
            duration=duration if duration is not None else "—",
            window=HIST_WINDOW[lang].format(start=hist.get("start_time_utc") or "—",
                                            end=hist.get("end_time_utc") or "—",
                                            tz=hist.get("display_time_zone") or "—"))
        n = hist.get("record_count") or 0
        rows = []
        for key in SPOT_STAT_ORDER:
            if key == "record_count":
                val = {"zh": "%s 条" % n, "en": "%s" % n}[lang]
            elif key == "change_count":
                if stats.get("change_count") is None:
                    continue
                val = {"zh": "%s 次" % stats["change_count"], "en": "%s" % stats["change_count"]}[lang]
            else:
                val = _hist_value(dstats, stats, key, unit)
                if val is None:
                    continue
            rows.append("| %s | %s |" % (SPOT_STAT_LABEL[key][lang], val))
        block = [baseline, "\n".join([SPOT_STAT_HEADER[lang], SEP2] + rows)]
        if records:
            shown, dshown = records[-SPOT_HIST_ROW_CAP:], drecords[-SPOT_HIST_ROW_CAP:]
            if len(records) > len(shown):
                capped.append(HIST_ROWS_SHOWN[lang].format(total=len(records), shown=len(shown)))
            rrows = []
            for j, rec in enumerate(shown):
                drec = dshown[j] if j < len(dshown) else {}
                spot = drec.get("spot_price") if drec.get("spot_price") is not None else rec.get("spot_price")
                origin = drec.get("origin_price") if drec.get("origin_price") is not None else rec.get("origin_price")
                disc = _disc_pair(drec, lang)[0] or "—"
                rrows.append("| %s | %s | %s | %s | %s | %s | %s |" % (
                    rec.get("timestamp_local") or "—",
                    rec.get("timestamp_utc") or rec.get("timestamp_raw") or "—",
                    _zone_label(lang, zid), _hist_money(spot, cur), _hist_money(origin, cur), disc,
                    _hist_status(lang, rec)))
            block.append("\n".join([SPOT_HIST_HEADER[lang], SEP] + rrows))
        if hist.get("pagination_complete") is False:
            partial = True
        blocks.append("\n\n".join(block))
        per_leg.append({"where": where, "zone": _zone_label(lang, zid), "type": it, "n": n, "unit": unit,
                        "verified": verified, "stats": stats, "dstats": dstats,
                        "mean": _hist_value(dstats, stats, "arithmetic_mean", unit)})

    if len(per_leg) == 1:
        leg0 = per_leg[0]
        if not leg0["n"]:
            concl = HIST_CONCLUSION_EMPTY[lang].format(where=leg0["where"], type=leg0["type"])
        else:
            concl = HIST_CONCLUSION[lang].format(
                where=leg0["where"], type=leg0["type"], n=leg0["n"],
                latest=_hist_value(leg0["dstats"], leg0["stats"], "latest", leg0["unit"]) or "—",
                minimum=_hist_value(leg0["dstats"], leg0["stats"], "minimum", leg0["unit"]) or "—",
                maximum=_hist_value(leg0["dstats"], leg0["stats"], "maximum", leg0["unit"]) or "—",
                mean=leg0["mean"] or "—")
    else:
        ranked = [x for x in per_leg if x["mean"]]
        # 排名用原值统计：四位显示值相除/比较会把不同价判成并列。
        def _mraw(x):
            return float(x["stats"].get("arithmetic_mean") or x["dstats"].get("arithmetic_mean"))
        lows = _lowest_tied(ranked, _mraw) if ranked else []
        highs = _highest_tied(ranked, _mraw) if ranked else []
        if lows and highs:
            zjoin = {"zh": "、", "en": ", "}[lang]
            fmt = {"type": per_leg[0]["type"], "k": len(per_leg),
                   "n": sum(x["n"] for x in per_leg)}
            if len(ranked) == 1:
                concl = HIST_CONCLUSION_MULTI_ONE[lang].format(
                    zones=lows[0]["zone"], mean=lows[0]["mean"], **fmt)
            elif len(lows) == len(ranked):
                concl = HIST_CONCLUSION_MULTI_TIED[lang].format(
                    zones=zjoin.join(x["zone"] for x in lows), mean=lows[0]["mean"], **fmt)
            else:
                concl = HIST_CONCLUSION_MULTI[lang].format(
                    lead={"zh": "最低的是" if len(lows) == 1 else "并列最低的是",
                          "en": "lowest" if len(lows) == 1 else "tied lowest"}[lang],
                    low_zone=zjoin.join(x["zone"] for x in lows), low=lows[0]["mean"],
                    high_zone=zjoin.join(x["zone"] for x in highs), high=highs[0]["mean"], **fmt)
        else:
            concl = HIST_CONCLUSION_EMPTY[lang].format(where=per_leg[0]["where"], type=per_leg[0]["type"])

    post = []
    has_records = any(x["n"] for x in per_leg)
    if has_records:
        post.append(HIST_MEAN[lang])
        post.append(HIST_COMPUTE_ONLY[lang])
        post.append(HIST_NOT_LOCKED[lang])
        # 单位核验只对真出了记录的区说：0 条的区没有数值可标单位，那句是零信息。
        rec_legs = [x for x in per_leg if x["n"]]
        for flag in sorted({x["verified"] for x in rec_legs}, reverse=True):
            zones = [x["zone"] for x in rec_legs if x["verified"] is flag]
            sentence = (HIST_UNIT_VERIFIED if flag else HIST_UNIT_UNVERIFIED)[lang]
            if len(rec_legs) > 1 and len(zones) < len(rec_legs):
                sentence = HIST_UNIT_SCOPE[lang].format(zones="、".join(zones) if lang == "zh"
                                                        else ", ".join(zones), sentence=sentence)
            post.append(sentence)
    else:
        post.append(HIST_EMPTY[lang])
    if has_records:
        empty = [x["zone"] for x in per_leg if not x["n"]]
        if empty:
            post.append(HIST_EMPTY_SCOPE[lang].format(
                zones={"zh": "、", "en": ", "}[lang].join(empty)))
    if partial:
        post.append(HIST_PARTIAL[lang])
    post.extend(capped)
    return concl, blocks, post


def render_baseline(payload, lang, confirmed=()):
    req = payload.get("request") or {}
    assumptions = payload.get("assumptions") or {}
    parts = []
    fams = req.get("instance_families") or []
    norm = []
    for r in payload.get("results") or []:
        t = ((r.get("subject") or {}).get("instance_type"))
        if t and t not in norm and r.get("result_kind") not in ("family_summary",):
            norm.append(t)
    types = norm or req.get("instance_types") or req.get("sample_instance_types") or ([req["instance_type"]] if req.get("instance_type") else [])
    if types:
        parts.append({"zh": "实例规格 %s" % "、".join(types), "en": "instance type %s" % ", ".join(types)}[lang])
    elif fams:
        parts.append({"zh": "实例族 %s" % "、".join(fams), "en": "instance family %s" % ", ".join(fams)}[lang])
    parts.append({"zh": "数量 %s 台" % (req.get("quantity") or 1), "en": "quantity %s" % (req.get("quantity") or 1)}[lang])
    if assumptions.get("system_disk_priced"):
        # 逐字段判：客户只给了容量时，盘型与 PL 是脚本自选的默认值，必须标明。
        _dc = _disk_clause(lang, req, assumptions, confirmed)
        if _dc:
            parts.append(_dc)
    if req.get("bandwidth_mbps") or req.get("internet_max_bandwidth_out"):
        mb = req.get("bandwidth_mbps") or req.get("internet_max_bandwidth_out")
        strat = req.get("internet_charge_type") or ""
        conf = "公网带宽" in _confirmed_labels(confirmed, "zh") or "public bandwidth" in _confirmed_labels(confirmed, "en")
        s = {"zh": "公网带宽 %s Mbps%s" % (mb, ("（%s，来自你的确认）" % strat) if conf else ("（%s）" % strat if strat else "")),
             "en": "public bandwidth %s Mbps%s" % (mb, (" (%s, from your confirmation)" % strat) if conf else (" (%s)" % strat if strat else ""))}[lang]
        parts.append(s)
    kinds = _footer_kinds(payload.get("results"))
    # OS 默认不弹窗，基线披露；无 OS 证据不代答（IMAGE_ZERO_NOOS 红线），率表不印 OS。
    _os_evidence = req.get("platform") or ((assumptions.get("image_priced") or [{}])[0] or {}).get("image_os")
    if kinds & {"payg", "sub", "spot", "ri"} and "platform" not in (confirmed or ()) and _os_evidence:
        osv = "Windows" if str(_os_evidence).lower().startswith("win") else "Linux"
        parts.append({"zh": "操作系统 %s（默认）" % osv, "en": "OS %s (default)" % osv}[lang])
    strat = next(((r.get("billing") or {}).get("spot_strategy") for r in payload.get("results") or []
                  if (r.get("billing") or {}).get("spot_strategy")), None)
    if strat:
        parts.append({"zh": "抢占式策略 %s" % strat, "en": "spot strategy %s" % strat}[lang])
    cur = _cur_of(payload)
    if cur:
        parts.append({"zh": "币种 %s（当前账号所属站点）" % cur, "en": "currency %s (your account's site)" % cur}[lang])
    # 小时数只留 JSON：默认 360day 口径不对客披露（用户裁定 2026-12-07）。
    # 客户点名了别的口径（如财务按 365 天）才回一句，那是回答他问的事，不是主动披露。
    mh, ah = assumptions.get("monthly_hours"), assumptions.get("annual_hours")
    if mh and ah and (_footer_kinds(payload.get("results")) & {"sub", "ri", "sp"}):
        from decimal import Decimal as D
        if D(str(mh)) != D("720") or D(str(ah)) != D("8640"):
            ratio = "" if D(str(ah)) == D(str(mh)) * 12 else {"zh": "，非 12:1", "en": ", not 12:1"}[lang]
            parts.append({"zh": "期限折算按每月 %s 小时、每年 %s 小时%s" % (mh, ah, ratio),
                          "en": "term conversion uses %s hours per month and %s hours per year%s" % (mh, ah, ratio)}[lang])
    text = {"zh": "本次报价配置：" + "；".join(parts) + "。",
            "en": "Quote configuration: " + "; ".join(parts) + "."}[lang]
    # 确认过的维度必须署名并回显取值，比价/询价布局与率表同一口径；带宽已在行内署过的不重复列。
    items = _confirmed_items(confirmed, lang, req)
    if items and (req.get("bandwidth_mbps") or req.get("internet_max_bandwidth_out")):
        items = [it for it in items if it[0] not in ("公网带宽", "public bandwidth")]
    if items:
        sep, end = {"zh": ("；", "。"), "en": ("; ", ".")}[lang]
        text = text.rstrip(end) + sep + _confirmed_clause(items, lang, text) + end
    return text


def _zhe_div(num, den):
    from decimal import Decimal as D
    try:
        m = D(str(num)) / D(str(den))
    except Exception:
        return ""
    if m <= 0:
        return ""
    return _trunc2(m * 10)


def _pct_less(rate):
    """rate 是应付比例（0.430）⇒ 英文口径「便宜多少 %」，两位小数，与 display 同用截断。"""
    from decimal import Decimal as D
    return _trunc2((D(1) - D(str(rate))) * 100)


def _pct_saved(value):
    """value 已是「省下的比例」（0.57）⇒ 直接 ×100 截断，绝不取补数、绝不四舍五入。"""
    from decimal import Decimal as D
    return _trunc2(D(str(value)) * 100)


def _pct_less_div(num, den):
    from decimal import Decimal as D
    try:
        m = D(str(num)) / D(str(den))
    except Exception:
        return ""
    if m <= 0:
        return ""
    return _trunc2((D(1) - m) * 100)


def merge_payload(payloads):
    results, dres, warns, misses = [], [], [], []
    req = {}
    # 状态取各载荷里最坏的一档：有一条失败就不能整单报 success。
    rank = {"success": 0, "partial_success": 1, "partial": 1, "failed": 2}
    worst, first_err = "success", None
    for p in payloads or []:
        st = p.get("status") or "success"
        if rank.get(st, 2) > rank.get(worst, 0):
            worst = st
        if first_err is None and p.get("error") is not None:
            first_err = p.get("error")
        ds = ((p.get("display") or {}).get("results") or [])
        for i, r in enumerate(p.get("results") or []):
            if r.get("result_kind") in ("family_summary",):
                continue
            rr = dict(r)
            rr["merged_from"] = p.get("query_type")
            rr["merged_request"] = dict(p.get("request") or {})
            rr["merged_assumptions"] = dict(p.get("assumptions") or {})
            results.append(rr)
            dres.append(ds[i] if i < len(ds) else {})
        for k, v in (p.get("request") or {}).items():
            if isinstance(v, list):
                cur = req.setdefault(k, [])
                for x in v:
                    if x not in cur:
                        cur.append(x)
            elif isinstance(v, bool) or isinstance(req.get(k), bool):
                # 布尔维度（compare_intent 等）取 OR：先到的 False 不能吃掉后到的 True。
                req[k] = bool(req.get(k)) or bool(v)
            else:
                req.setdefault(k, v)
        # 澄清署名维度取并集（兼容逗号串写法）：先到先得会让后一次澄清的署名在 merge 后蒸发。
        uc = (p.get("request") or {}).get("user_confirmed") or []
        if isinstance(uc, str):
            uc = [x.strip() for x in uc.split(",") if x.strip()]
        if uc:
            cur = req.get("user_confirmed")
            if isinstance(cur, str):
                cur = [x.strip() for x in cur.split(",") if x.strip()]
            if not isinstance(cur, list):
                cur = []
            req["user_confirmed"] = cur
            for x in uc:
                if x not in cur:
                    cur.append(x)
        # 标量维度先到先得同样会漏值：17007 e14 两次单周期查询合并后基线只写 1:Year，
        # 与表里一年/三年两档不符。把这类标量汇成复数键，确认句才能列全实际查过的取值。
        for scalar, plural in (("sp_cycle", "sp_cycles"), ("sp_type", "sp_types"),
                               ("sp_pay_mode", "sp_pay_modes"), ("scope", "scopes")):
            v = (p.get("request") or {}).get(scalar)
            if v in (None, "", []):
                continue
            cur = req.get(plural)
            if isinstance(cur, str):
                cur = [cur]
            if not isinstance(cur, list):
                cur = []
                req[plural] = cur
            for x in (v if isinstance(v, list) else [v]):
                if x not in cur:
                    cur.append(x)
        for w in p.get("warnings") or []:
            if w not in warns:
                warns.append(w)
        for m in p.get("missing_items") or []:
            if m not in misses:
                misses.append(m)
    first = (payloads or [{}])[0]
    return {"query_type": "merged_comparison", "status": worst, "error": first_err,
            "request": req, "results": results, "display": {"results": dres},
            "assumptions": dict(first.get("assumptions") or {}),
            "warnings": warns, "missing_items": misses}


COMPARE_KINDS = ("discount_comparison", "subscription_sp_price_comparison", "ri_price")
SP_ROW_PREFIX = {"zh": "| 节省计划 · ", "en": "| savings plan - "}
SP_SHARE_MARK = {"zh": "本合同成本归因到本次对比的份额", "en": "share of the contract cost"}


def _comp_units(lang, dcomp, csrc, billing=None):
    """排名候选：(标签, 整单显示值, 原值, 实例规格显示值)。P1M 侧永不进候选集。"""
    out = []
    payg, dpayg = csrc.get("pay_as_you_go") or {}, dcomp.get("pay_as_you_go") or {}
    if dpayg.get("unit_hourly_price"):
        out.append((CHARGE["pay_as_you_go"][lang], dpayg.get("unit_hourly_price"),
                    payg.get("unit_hourly_price") or dpayg.get("unit_hourly_price"),
                    dpayg.get("compute_unit_hourly_price")))
    for side in ("monthly", "yearly"):
        ds, ss = dcomp.get(side) or {}, csrc.get(side) or {}
        if not (ds.get("unit_hourly_price") and ss):
            continue
        # P1M 排除只认 _is_p1m 这一个权威判定；期限标签仍按真实月数/年数出。
        if _is_p1m(ss):
            continue
        kind, n = _parse_period(ss.get("period_iso8601"), ss.get("provider_period"))
        lab = _period_billing_label(lang, kind, n) or CHARGE[side][lang]
        out.append((lab, ds.get("unit_hourly_price"),
                    ss.get("unit_hourly_price") or ds.get("unit_hourly_price"),
                    ds.get("compute_unit_hourly_price")))
    sp, dsp = csrc.get("sp") or {}, dcomp.get("sp") or {}
    if sp and dsp.get("unit_hourly_price"):
        out.append(({"zh": "节省计划 · %s · %s" % (SP_TYPE.get(sp.get("sp_type"), SP_TYPE["ecs"])["zh"],
                                                 PAY_MODE.get(sp.get("pay_mode"), PAY_MODE["zero"])["zh"]),
                     "en": "savings plan - %s - %s" % (SP_TYPE.get(sp.get("sp_type"), SP_TYPE["ecs"])["en"],
                                                      PAY_MODE.get(sp.get("pay_mode"), PAY_MODE["zero"])["en"])}[lang],
                    dsp.get("unit_hourly_price"),
                    sp.get("unit_hourly_price") or dsp.get("unit_hourly_price"),
                    dsp.get("compute_unit_hourly_price")))
    b = billing or {}
    sub, dsub = csrc.get("subscription") or {}, dcomp.get("subscription") or {}
    if sub and dsub.get("unit_hourly_price") and not _is_p1m(b):
        per = b.get("period_iso8601")
        out.append((_sub_labels(lang, per, b.get("provider_period"))[0], dsub.get("unit_hourly_price"),
                    sub.get("unit_hourly_price") or dsub.get("unit_hourly_price"),
                    dsub.get("compute_unit_hourly_price")))
    ri, dri = csrc.get("reserved_instance") or {}, dcomp.get("reserved_instance") or {}
    if ri and dri.get("unit_hourly_price"):
        out.append((RI_ROW[lang].format(
            scope=RI_SCOPE.get(b.get("ri_scope") or "Region", RI_SCOPE["Region"])[lang],
            pay=PAY_MODE.get(b.get("payment_option") or "zero", PAY_MODE["zero"])[lang]),
            dri.get("unit_hourly_price"),
            ri.get("unit_hourly_price") or dri.get("unit_hourly_price"),
            dri.get("compute_unit_hourly_price")))
    spn, dspn = csrc.get("savings_plan") or {}, dcomp.get("savings_plan") or {}
    if spn and dspn.get("unit_hourly_price"):
        out.append(({"zh": "节省计划 · %s · %s" % (SP_TYPE.get(spn.get("sp_type"), SP_TYPE["ecs"])["zh"],
                                                  PAY_MODE.get(spn.get("pay_mode"), PAY_MODE["zero"])["zh"]),
                     "en": "savings plan - %s - %s" % (SP_TYPE.get(spn.get("sp_type"), SP_TYPE["ecs"])["en"],
                                                       PAY_MODE.get(spn.get("pay_mode"), PAY_MODE["zero"])["en"])}[lang],
                    dspn.get("unit_hourly_price"),
                    spn.get("unit_hourly_price") or dspn.get("unit_hourly_price"),
                    dspn.get("compute_unit_hourly_price")))
    return out


def _config_key(leg):
    """合并的多次调用里，这条腿是按哪套计价配置查的（带宽计费方式/档位、盘、镜像口径）。"""
    req = leg.get("merged_request") or {}
    return (req.get("internet_charge_type"),
            str(req.get("bandwidth_mbps") or req.get("internet_max_bandwidth_out") or ""),
            req.get("system_disk_category"), str(req.get("system_disk_size") or ""),
            req.get("system_disk_pl") or req.get("system_disk_performance_level"),
            req.get("platform"), req.get("image_id"))


def _strip_footer(text, lang):
    parts = [p for p in text.split("\n\n") if p.strip()]
    while parts and _is_footer(parts[-1].strip(), lang):
        parts.pop()
    return "\n\n".join(parts)


def _render_merged_by_config(payload, lang, confirmed, cfg_groups):
    """各次调用的计价配置不同时，按配置分组各出一份完整报价：
    混在一张表里会让两行「按量付费」除了价格没有任何区别，还会跨配置排名。"""
    results = payload.get("results") or []
    dres = (payload.get("display") or {}).get("results") or []
    blocks = []
    first = True
    for members in cfg_groups.values():
        src = members[0][1]
        idxs = [i for i, _ in members]
        # 缺口只归它所属的那套配置：整包塞给每个分块会让同一句缺口重复 N 遍。
        subj_keys = {((l.get("subject") or {}).get("region_id"),
                      (l.get("subject") or {}).get("instance_type")) for _i, l in members}
        mis = []
        for m in payload.get("missing_items") or []:
            sub = m.get("subject") or {}
            k = (sub.get("region_id"), sub.get("instance_type"))
            if k in subj_keys or (k == (None, None) and first):
                mis.append(m)
        text = render({"query_type": src.get("merged_from") or "price_by_region",
                       "status": "success", "error": None,
                       "request": src.get("merged_request") or payload.get("request") or {},
                       "results": [results[i] for i in idxs if i < len(results)],
                       "display": {"results": [dres[i] if i < len(dres) else {} for i in idxs]},
                       "assumptions": src.get("merged_assumptions") or payload.get("assumptions") or {},
                       "warnings": payload.get("warnings") or [],
                       "missing_items": mis}, lang, tuple(confirmed or ()))
        first = False
        if text:
            blocks.append(_strip_footer(text, lang))
    grouped = {i for members in cfg_groups.values() for i, _ in members}
    hist = [(i, l) for i, l in enumerate(results)
            if l.get("result_kind") == "spot_price_history" and i not in grouped]
    if hist:
        hout = render_spot_history(
            {"results": [l for _i, l in hist],
             "display": {"results": [dres[i] if i < len(dres) else {} for i, _l in hist]},
             "request": payload.get("request") or {},
             "assumptions": payload.get("assumptions") or {}}, lang, tuple(confirmed or ()))
        if hout:
            blocks.append("\n\n".join([x for x in [hout[0]] + hout[1]
                                       + [_post_block(hout[2], lang)] if x]))
    footer = _footer_for(lang, results)
    return "\n\n".join([b for b in blocks if b] + [footer])


def render_merged(payload, lang="zh", confirmed=()):
    req = payload.get("request") or {}
    disp = payload.get("display") or {}
    legs = [(i, l) for i, l in enumerate(payload.get("results") or [])
            if l.get("result_kind") not in ("family_summary",)]
    # 历史腿没有 prices.trade_price：落进询价行/失败句路径会把整窗记录丢光、还把有记录的
    # 可用区误报成查询失败。单独交给 render_spot_history，合并块保留其结论＋分区表＋表后句。
    hist_legs = [(i, l) for i, l in legs if l.get("result_kind") == "spot_price_history"]
    legs = [(i, l) for i, l in legs if l.get("result_kind") != "spot_price_history"]
    cfg_groups = {}
    for i, l in legs:
        if l.get("merged_request"):
            cfg_groups.setdefault(_config_key(l), []).append((i, l))
    if len(cfg_groups) > 1:
        return _render_merged_by_config(payload, lang, confirmed, cfg_groups)
    cur = _cur_of(payload, [l for _i, l in legs])
    hourly = _hour_unit(lang, cur)

    def _hc(v):
        return "—" if v in (None, "") else "%s %s" % (v, hourly)
    no_term = {"zh": "—（小时报价，无期限总额）", "en": "- (hourly quote, no term total)"}[lang]
    groups = {}
    for i, l in legs:
        subj = l.get("subject") or {}
        groups.setdefault((subj.get("region_id"), subj.get("instance_type")), []).append((i, l))
    tables, post, units = [], [], []
    has_spot = False
    multi = len(groups) > 1
    for key, members in groups.items():
        rows, seen = [], set()
        payg_unit = None
        payg_comp = None
        payg_unit_raw = None
        payg_comp_raw = None
        comp_members = [m for m in members if m[1].get("result_kind") in COMPARE_KINDS]
        price_members = [m for m in members if m[1].get("result_kind") not in COMPARE_KINDS]
        detail_table = ""
        if comp_members and price_members:
            dtable, _dpost, _dcur = render_quote(
                {"results": [l for _i, l in price_members],
                 "display": {"results": [_d(disp, "results", i) or {} for i, _l in price_members]},
                 "request": req, "assumptions": payload.get("assumptions") or {}}, lang, confirmed)
            detail_table = "\n\n**%s %s%s**\n\n%s" % (
                {"zh": "模块明细", "en": "component detail"}[lang],
                ("%s " % _region_label(lang, price_members[0][1], req)) if multi else "",
                key[1], dtable)
            # 明细布局的表后句（失败腿/缺口/镜像零价）不能丢。
            for x in _dpost:
                if x not in post:
                    post.append(x)
            members = comp_members
        for i, l in members:
            ct = (l.get("billing") or {}).get("charge_type")
            d = _d(disp, "results", i) or {}
            where = _region_label(lang, l, req)
            comp = l.get("comparison") or {}
            pu = comp.get("pay_as_you_go") or {}
            dpu = (d.get("comparison") or {}).get("pay_as_you_go") or {}
            if pu.get("unit_hourly_price") and not payg_unit:
                payg_unit = dpu.get("unit_hourly_price") or pu.get("unit_hourly_price")
                payg_comp = payg_comp or (dpu.get("compute_unit_hourly_price")
                                          or pu.get("compute_unit_hourly_price"))
            if l.get("result_kind") in COMPARE_KINDS and comp:
                sub = render_comparison({"results": [l], "display": {"results": [d]},
                                         "request": req,
                                         "assumptions": payload.get("assumptions") or {}}, lang)
                for line in sub[0][0].split("\n")[2:]:
                    if line.strip() and line not in seen:
                        seen.add(line)
                        rows.append(line)
                for x in sub[1]:
                    if x not in post:
                        post.append(x)
                pu = (d.get("comparison") or {}).get("pay_as_you_go") or {}
                payg_unit = payg_unit or pu.get("unit_hourly_price")
                if not _is_p1m(l.get("billing")):
                    for lab, u, ru, cu in _comp_units(lang, d.get("comparison") or {}, comp,
                                                      l.get("billing")):
                        units.append((key[1], lab, u, where, ru, cu))
                continue
            # 失败的询价腿不出 None 行：出带 RequestId（载荷有重试次数就点名）的失败句。
            if "prices" in l and (l.get("prices") or {}).get("trade_price") is None:
                s = _failed_leg_sentence(lang, l, req)
                if s not in post:
                    post.append(s)
                continue
            avail = _avail_cell(lang, l, "instanceType")
            dp = d.get("prices") or {}
            unit = dp.get("unit_hourly_price") or d.get("unit_hourly_price")
            comp_u = d.get("compute_unit_hourly_price")
            if not comp_u:
                comps0 = l.get("component_prices") or []
                dcomps0 = d.get("component_prices") or []
                j0 = next((j for j, c in enumerate(comps0)
                           if c.get("resource") == "instanceType"), None)
                if j0 is not None:
                    comp_u = ((dcomps0[j0] if j0 < len(dcomps0) else {}).get("unit_hourly_price")
                              or comps0[j0].get("unit_hourly_price"))
            comp_u = comp_u or unit
            inst_term = None
            if ct in ("monthly", "yearly"):
                comps0 = l.get("component_prices") or []
                dcomps0 = d.get("component_prices") or []
                j0 = next((j for j, c in enumerate(comps0)
                           if c.get("resource") == "instanceType"), None)
                if j0 is not None:
                    inst_term = ((dcomps0[j0] if j0 < len(dcomps0) else {}).get("trade_price")
                                 or comps0[j0].get("trade_price"))
            ddisc = d.get("discount") or {}
            camp = _campaign_cell_for(lang, l, "spot" if ct == "spot" else "quote")
            if ct == "pay_as_you_go":
                payg_unit = payg_unit or unit
                payg_comp = payg_comp or comp_u
                _ru, _rc = _raw_hours(l)
                payg_unit_raw = payg_unit_raw or _ru
                payg_comp_raw = payg_comp_raw or _rc
                rows.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
                    CHARGE["pay_as_you_go"][lang], where,
                    {"zh": "一小时，无承诺", "en": "one hour, no commitment"}[lang], no_term,
                    "—",
                    _hc(unit), {"zh": "基准", "en": "baseline"}[lang],
                    _hc(comp_u), {"zh": "基准", "en": "baseline"}[lang], camp, avail))
            elif ct == "spot":
                has_spot = True
                _ru, _rc = _raw_hours(l)
                raw_disc = l.get("discount") or {}
                # 无供给时 CLI 刻意把乘数置空（回退价不是折扣）。相除兜底会把它复活成
                # 10.00 折，客户就读成「Spot 与按量同价＝没优惠」，所以置空即未计算。
                if "applied_price_multiplier" in raw_disc and raw_disc["applied_price_multiplier"] is None:
                    disc = cdisc = "—"
                else:
                    disc, cdisc = _disc_pair(ddisc, lang, _disc_fb(
                        lang, unit, comp_u, payg_unit, payg_comp, raw=raw_disc,
                        raw_hours=(_ru, _rc, payg_unit_raw, payg_comp_raw)))
                rows.append("| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |" % (
                    CHARGE["spot"][lang], where,
                    {"zh": "无承诺", "en": "no commitment"}[lang], no_term,
                    "—",
                    _hc(unit), disc,
                    _hc(comp_u), cdisc, camp, avail))
            else:
                # 期限从腿上的 period_iso8601/provider_period 读，查不到写「—」，不写死一个月/一年。
                b0 = l.get("billing") or {}
                kind, n = _parse_period(b0.get("period_iso8601"), b0.get("provider_period"))
                period = _period_term_label(lang, kind, n)
                bill_lab = (_period_billing_label(lang, kind, n)
                            or CHARGE.get(ct, {"zh": ct or "—", "en": ct or "—"})[lang])
                tag = ({"zh": "（活动价）", "en": " (campaign price)"}[lang]
                       if l.get("campaigns") else "")
                _ru, _rc = _raw_hours(l)
                disc, cdisc = _disc_pair(ddisc, lang, _disc_fb(
                    lang, unit, comp_u, payg_unit, payg_comp, raw=l.get("discount"),
                    raw_hours=(_ru, _rc, payg_unit_raw, payg_comp_raw)))
                rows.append("| %s | %s | %s | %s%s | %s | %s | %s | %s | %s | %s | %s |" % (
                    bill_lab,
                    where, period,
                    _money(dp.get("term_total_price") or dp.get("trade_price"), cur), tag,
                    _money(inst_term, cur),
                    _hc(unit), disc,
                    _hc(comp_u), cdisc, camp, avail))
            if unit and not _is_p1m(l.get("billing")):
                _ru0, _rc0 = _raw_hours(l)
                units.append((key[1], _charge_label(lang, l), unit, where,
                              _ru0 if _ru0 is not None else unit, comp_u))
        head = ("**%s %s**\n\n" % (_region_label(lang, members[0][1], req), key[1])) if multi else ""
        # 跨腿合并时同一条 SP 仍只留一行：单腿去重只管自己那一腿，包月腿的份额行与
        # 包年腿的承诺行会在 merge 里同时活下来，客户又看到两行一样的 SP。
        # 去重键必须带期限列：1:Year 与 3:Year 是两份合同，不能互相吞掉。
        sp_pick, sp_seen, sp_share_cell = {}, set(), {}
        for line in rows:
            if not line.startswith(SP_ROW_PREFIX[lang]):
                continue
            cols = line.split(" | ")
            k = (cols[0], cols[2] if len(cols) > 2 else "")
            share = SP_SHARE_MARK[lang] in line
            prev = sp_pick.get(k)
            if prev is None or (prev[0] and not share):
                sp_pick[k] = (share, line)
            if share and len(cols) > 3:
                sp_share_cell[k] = cols[3].split(SP_SHARE_MARK[lang])[0].rstrip("（( ")
        merged_rows = []
        for line in rows:
            if line.startswith(SP_ROW_PREFIX[lang]):
                cols = line.split(" | ")
                k = (cols[0], cols[2] if len(cols) > 2 else "")
                if k in sp_seen:
                    continue
                sp_seen.add(k)
                pick = sp_pick[k][1]
                # 承诺总额行活下来时，月份额写进同一格，客户问过的数不能丢。
                if not sp_pick[k][0] and k in sp_share_cell:
                    pc = pick.split(" | ")
                    pc[3] = {"zh": "%s（承诺总额）／%s（摊到本月）",
                             "en": "%s (whole commitment) / %s (attributed to this month)"}[lang] % (
                        pc[3], sp_share_cell[k])
                    pick = " | ".join(pc)
                merged_rows.append(pick)
            else:
                merged_rows.append(line)
        rows = merged_rows
        tables.append(_table(lang, COMPARE_HEADER, SEP11, rows, head=head, tail=detail_table))
    if has_spot:
        for x in _spot_sentence(payload, lang, req):
            if x not in post:
                post.append(x)
    camp_limit = _campaign_limit_sentence(payload, lang)
    if camp_limit and camp_limit not in post:
        post.append(camp_limit)
    for s in _missing_sentences(payload, lang, req):
        if s not in post:
            post.append(s)
    img = (payload.get("assumptions") or {}).get("image_priced") or [{}]
    _iz = _image_zero(lang, payload, req)
    if (img[0] or {}).get("trade_price") in (None, "0", "0.000000") and _iz not in post:
        post.append(_iz)
    base = render_baseline(payload, lang, confirmed)
    concl = ""
    same_type = len(set(k[1] for k in groups)) == 1
    if units and same_type and (_compare_intent(req)
                                or any(l.get("result_kind") in COMPARE_KINDS for _i, l in legs)):
        spec = next(iter(groups))[1]
        regs = list(dict.fromkeys(_region_label(lang, l, req) for _i, l in legs))
        items = [{"label": (u[1] if not multi else "%s %s" % (u[3], u[1])),
                  "whole": u[2], "comp": u[5], "raw": u[4]} for u in units]
        headx = {"zh": ("%s 在%s整单小时价" % (spec, regs[0])) if len(regs) == 1
                       else ("%s 整单小时价" % spec),
                 "en": ("For %s in %s, the whole-order hourly" % (spec, regs[0])) if len(regs) == 1
                       else ("For %s, the whole-order hourly" % spec)}[lang]
        concl = _extremes_sentence(lang, headx, items, hourly, cur, "",
                                   _rank_gate(req, [k[1] for k in groups], len(units)))
    if hist_legs:
        hout = render_spot_history(
            {"results": [l for _i, l in hist_legs],
             "display": {"results": [_d(disp, "results", i) or {} for i, _l in hist_legs]},
             "request": req, "assumptions": payload.get("assumptions") or {}}, lang, confirmed)
        if hout:
            hconcl, hblocks, hpost = hout
            tables.append("\n\n".join([hconcl] + hblocks))
            for x in hpost:
                if x not in post:
                    post.append(x)
    footer = _footer_for(lang, [l for _i, l in legs] + [l for _i, l in hist_legs])
    return "\n\n".join([x for x in [concl, base] + tables + [_post_block(post, lang), footer] if x])


def _post_block(post, lang):
    body = [p for p in post if not _is_footer(p, lang)]
    tail = [p for p in post if _is_footer(p, lang)]
    parts = []
    if body:
        parts.append("\n".join("- " + p for p in body))
    parts.extend(tail)
    return "\n\n".join(parts)


def render(payload, lang="zh", confirmed=()):
    # 确认署名优先读 payload.request.user_confirmed（merge 重渲染时命令行不再带
    # --user-confirmed），命令行作补充，两边取并集，署名句才不会在 merge 后蒸发。
    uc = (payload.get("request") or {}).get("user_confirmed") or []
    if isinstance(uc, str):
        uc = [x.strip() for x in uc.split(",") if x.strip()]
    conf = list(confirmed or ())
    for c in uc:
        c = str(c).strip()
        if c and c not in conf:
            conf.append(c)
    confirmed = tuple(conf)
    qt = payload.get("query_type")
    if qt == "merged_comparison":
        return render_merged(payload, lang, tuple(confirmed or ()))
    compare_qt = ("discount_comparison", "subscription_sp_price_comparison", "ri_price")
    quote_qt = ("price_by_region", "price_by_regions", "spot_realtime_price")
    if qt == "sp_discount":
        baseline, table, post = render_rate_table(payload, lang, confirmed)
        # 率查询的缺口（某规格族/某档没配率、查询失败）也要进成品块。
        for s in _missing_sentences(payload, lang, payload.get("request") or {}):
            if s not in post:
                post.append(s)
        return "\n\n".join([baseline, table, _post_block(post, lang)])
    if qt == "spot_price_history":
        out = render_spot_history(payload, lang, tuple(confirmed or ()))
        if not out:
            return None
        concl, blocks, post = out
        return "\n\n".join([x for x in [concl, "\n\n".join(blocks), _post_block(post, lang),
                                        _footer_for(lang, payload.get("results"))] if x])
    if qt not in compare_qt and qt not in quote_qt:
        return None
    confirmed = tuple(confirmed or ())
    req = payload.get("request") or {}
    if qt in compare_qt:
        tables, post, cur = render_comparison(payload, lang)
        body = "\n\n".join(tables)
        if qt == "ri_price":
            # 模型自己收窄 --scope Region 时脚本根本没查可用区级那一档，missing_items 是空的、
            # 缺口句没有触发条件；这里按腿上的 scope 兜底，客户才知道少了一档。
            scopes = {(r.get("billing") or {}).get("ri_scope") for r in payload.get("results") or []}
            conf_raw = {str(c).strip().replace("_", "-") for c in confirmed}
            if "Zone" not in scopes and not (conf_raw & {"scope", "scopes"}) \
                    and not any(("可用区级" in x) or ("zonal" in x) for x in post):
                post.append(RI_ZONE_NOT_QUOTED[lang])
    else:
        table, post, cur = render_quote(payload, lang, confirmed)
        body = table
    legs = [r for r in payload.get("results") or [] if r.get("result_kind") not in ("family_summary",)]
    quoted = [r for r in legs if (r.get("prices") or {}).get("trade_price") is not None]
    concl = _conclusion(payload, lang, quoted, qt)
    base = render_baseline(payload, lang, confirmed)
    footer = _footer_for(lang, payload.get("results"))
    seen = set()
    postl = []
    for p in post:
        if p not in seen:
            seen.add(p)
            postl.append(p)
    return "\n\n".join([x for x in [concl, base, body, _post_block(postl, lang), footer] if x])


def _highest_tied(items, key):
    """「谁最高/并列最高」判定：与 _lowest_tied 同口径，按原值取最大再收并列。"""
    items = list(items)
    best = max(key(x) for x in items)
    return [x for x in items if key(x) == best]


def _quote_items(payload, lang, quoted, labelfn, hourly=False):
    """多腿首句素材：整单＋实例规格模块显示价＋排名原值。hourly 句只取小时价，
    绝不把期限总额混进「/小时」；P1M 不进排名。"""
    res = payload.get("results") or []
    disp = payload.get("display") or {}
    items = []
    for r in quoted:
        i = res.index(r)
        dp = _d(disp, "results", i, "prices") or {}
        dcp = _d(disp, "results", i, "component_prices") or []
        comps = r.get("component_prices") or []
        cj = next((j for j, c in enumerate(comps) if c.get("resource") == "instanceType"), None)
        comp = None
        if cj is not None and cj < len(dcp):
            comp = (dcp[cj] or {}).get("unit_hourly_price" if hourly else "trade_price")
        p0 = r.get("prices") or {}
        ct = (r.get("billing") or {}).get("charge_type")
        rv = p0.get("unit_hourly_price")
        if rv is None and (not hourly or ct in ("pay_as_you_go", "spot")):
            rv = p0.get("trade_price")
        try:
            raw = float(rv)
        except (TypeError, ValueError):
            raw = None
        if _is_p1m(r.get("billing")):
            raw = None
        if hourly:
            whole = dp.get("unit_hourly_price")
            if not whole and ct in ("pay_as_you_go", "spot"):
                whole = dp.get("trade_price")
        else:
            whole = dp.get("trade_price") or dp.get("unit_hourly_price")
        items.append({"label": labelfn(r), "whole": whole, "comp": comp, "raw": raw})
    return items


def _pair_price_sentence(lang, head, payload, quoted, labelfn, cur, camp_tag):
    """两条腿的纯询价：各报自己的价与自己的单位，不排名、也不折成小时价。"""
    res = payload.get("results") or []
    disp = payload.get("display") or {}
    parts = []
    for r in quoted:
        i = res.index(r)
        dp = _d(disp, "results", i, "prices") or {}
        dcp = _d(disp, "results", i, "component_prices") or []
        comps = r.get("component_prices") or []
        cj = next((j for j, c in enumerate(comps) if c.get("resource") == "instanceType"), None)
        comp = (dcp[cj] or {}).get("trade_price") if cj is not None and cj < len(dcp) else None
        whole = dp.get("trade_price") or dp.get("unit_hourly_price")
        if not whole:
            continue
        u = _unit(lang, cur, r)
        lab = labelfn(r)
        gap = " " if lang == "en" or lab[-1:].isascii() else ""
        if comp:
            parts.append({"zh": "%s%s整单 %s／实例规格 %s %s",
                          "en": "%s%swhole-order %s / instance spec %s %s"}[lang]
                         % (lab, gap, whole, comp, u))
        else:
            parts.append({"zh": "%s%s整单 %s %s", "en": "%s%swhole-order %s %s"}[lang]
                         % (lab, gap, whole, u))
    if not parts:
        return ""
    tail = ("。币种 %s。" % cur) if cur else "。"
    if lang == "en":
        tail = (". Currency %s." % cur) if cur else "."
    return "%s%s%s%s%s" % (head.rstrip("：: "), "：" if lang == "zh" else ": ",
                           ("，" if lang == "zh" else ", ").join(parts), camp_tag, tail)


def _extremes_sentence(lang, head, items, unit, cur, camp_tag, intent):
    """多腿首句唯一出口：问比价→最低先行；纯询价→极值事实句；双价逐腿给。"""
    head = head.rstrip("：: ")
    def _per(it):
        if it.get("comp"):
            return ({"zh": "%s：整单 %s／实例规格 %s", "en": "%s: whole-order %s / instance spec %s"}[lang]
                    % (it["label"], it["whole"], it["comp"]))
        return ({"zh": "%s：整单 %s", "en": "%s: whole-order %s"}[lang] % (it["label"], it["whole"]))
    vals, seen = [], set()
    for it in items:
        if it.get("raw") is None or not it.get("whole"):
            continue
        k = (it["label"], it["whole"], it.get("comp"))
        if k in seen:
            continue
        seen.add(k)
        vals.append(it)
    if not vals:
        return ""
    lows = _lowest_tied(vals, lambda x: x["raw"])
    highs = _highest_tied(vals, lambda x: x["raw"])
    joiner = "，" if lang == "zh" else ", "
    tail = ("。币种 %s。" % cur) if cur else "。"
    if lang == "en":
        tail = (". Currency %s." % cur) if cur else "."
    def _gap(xs):
        return " " if lang == "zh" and xs[0]["label"][:1].isascii() else ""
    lo_txt = joiner.join(_per(x) for x in lows)
    hi_txt = joiner.join(_per(x) for x in highs)
    if intent:
        body = "%s%s%s" % (RANK_LEAD[lang][len(lows) == 1], _gap(lows), lo_txt)
    elif len(vals) == 1:
        body = "%s%s%s" % ({"zh": "为", "en": "is "}[lang], _gap(lows), lo_txt)
    elif len(lows) == len(vals):
        body = "%s%s%s" % ({"zh": "均为", "en": "all at "}[lang], _gap(lows), lo_txt)
    elif lang == "zh":
        body = "最低的是%s%s，最高的是%s%s" % (_gap(lows), lo_txt, _gap(highs), hi_txt)
    else:
        body = "lowest: %s; highest: %s" % (lo_txt, hi_txt)
    return "%s%s%s %s%s%s" % (head, " " if lang == "en" else "", body, unit, camp_tag, tail)


def _conclusion(payload, lang, quoted, qt):
    req = payload.get("request") or {}
    # 比价类载荷没有 prices 腿，quoted 为空时回落到全部 results 取币种，别丢币种句。
    cur = _cur_of(payload, quoted or None)
    if qt in ("discount_comparison", "subscription_sp_price_comparison", "ri_price"):
        disp = payload.get("display") or {}
        sides = {"subscription_sp_price_comparison": ("subscription", "savings_plan"),
                 "ri_price": ("reserved_instance", "savings_plan")}.get(
                     qt, ("pay_as_you_go", "monthly", "yearly", "sp"))
        cands = []
        for idx, r in enumerate(payload.get("results") or []):
            comp = r.get("comparison") or {}
            dcomp = _d(disp, "results", idx, "comparison") or {}
            for side in sides:
                s = comp.get(side) or {}
                v = s.get("unit_hourly_price")
                if v is None:
                    continue
                # 一个月期只报数：P1M 腿不进「谁最低」的候选集，长期腿的结论也不得
                # 推广到所有期限（结论红线）。discount_comparison 腿的 billing.period
                # 是 None，期限在侧自己的 period_iso8601/provider_period 上，从侧读。
                if _is_p1m(s) or _is_p1m(r.get("billing")):
                    continue
                cands.append((float(v), side, s, r,
                              (dcomp.get(side) or {}).get("unit_hourly_price") or v))
        types_c = []
        for rr in payload.get("results") or []:
            t = (rr.get("subject") or {}).get("instance_type") or ""
            if t and t not in types_c:
                types_c.append(t)
        all_wheres = []
        for rr in payload.get("results") or []:
            w = _region_label(lang, rr, req)
            if w and w not in all_wheres:
                all_wheres.append(w)
        def _side_label(side, s, r):
            sp_label = {"zh": "节省计划 %s %s" % (SP_TYPE.get(s.get("sp_type"), SP_TYPE["ecs"])["zh"],
                                                  PAY_MODE.get(s.get("pay_mode"), PAY_MODE["zero"])["zh"]),
                        "en": "savings plan %s %s" % (SP_TYPE.get(s.get("sp_type"), SP_TYPE["ecs"])["en"],
                                                      PAY_MODE.get(s.get("pay_mode"), PAY_MODE["zero"])["en"])}
            if side == "subscription":
                b = r.get("billing") or {}
                return _sub_labels(lang, b.get("period_iso8601"), b.get("provider_period"))[0]
            if side == "reserved_instance":
                b = r.get("billing") or {}
                return RI_ROW[lang].format(
                    scope=RI_SCOPE.get(b.get("ri_scope") or "Region", RI_SCOPE["Region"])[lang],
                    pay=PAY_MODE.get(b.get("payment_option") or "zero", PAY_MODE["zero"])[lang])
            if side == "savings_plan":
                return sp_label[lang]
            return {"pay_as_you_go": CHARGE["pay_as_you_go"], "monthly": CHARGE["monthly"],
                    "yearly": CHARGE["yearly"], "sp": sp_label}[side][lang]
        if not cands:
            return {"zh": "本次查询没有可比的整单小时价。",
                    "en": "This query produced no comparable whole-order hourly price."}[lang]
        items = []
        for fv, side, sd, r, sh in cands:
            parts = []
            if len(all_wheres) > 1:
                parts.append(_region_label(lang, r, req))
            t = (r.get("subject") or {}).get("instance_type") or ""
            if len(types_c) > 1 and t:
                parts.append(t)
            scope = " ".join(parts)
            lab = _side_label(side, sd, r)
            dside = (_d(payload.get("display") or {}, "results",
                        (payload.get("results") or []).index(r), "comparison") or {}).get(side) or {}
            items.append({"label": ({"zh": "%s 的%s", "en": "%s for %s"}[lang] % (scope, lab))
                          if scope else lab,
                          "whole": sh, "comp": dside.get("compute_unit_hourly_price"), "raw": fv})
        one = len(types_c) == 1 and len(all_wheres) == 1
        headx = {"zh": ("%s 在%s整单小时价" % (types_c[0], all_wheres[0])) if one else "整单小时价",
                 "en": ("For %s in %s, the whole-order hourly" % (types_c[0], all_wheres[0])) if one
                       else "The whole-order hourly"}[lang]
        return _extremes_sentence(lang, headx, items, _hour_unit(lang, cur), cur, "",
                                  _rank_gate(req, types_c, len(cands)))
    if not quoted:
        return {"zh": "本次查询没有任何一项报出价，原因见下表后说明。",
                "en": "No billing method produced a price; see the notes below the table."}[lang]
    segs = []
    for r in quoted:
        where = _region_label(lang, r, req)
        dp = _d(payload.get("display") or {}, "results", (payload.get("results") or []).index(r), "prices") or {}
        total = dp.get("unit_hourly_price") or dp.get("trade_price") or (r.get("prices") or {}).get("unit_hourly_price")
        segs.append({"zh": "%s %s" % (where, total), "en": "%s %s" % (where, total)}[lang])
    first = quoted[0]
    i0 = (payload.get("results") or []).index(first)
    unit = _unit(lang, cur, first)
    dp0 = _d(payload.get("display") or {}, "results", i0, "prices") or {}
    comps0 = first.get("component_prices") or []
    comp_idx = next((j for j, c in enumerate(comps0) if c.get("resource") == "instanceType"), None)
    comp0 = [] if comp_idx is None else [comps0[comp_idx]]
    ci = (_d(payload.get("display") or {}, "results", i0, "component_prices", comp_idx) or {}) \
        if comp_idx is not None else {}
    if len(quoted) == 1:
        return {"zh": "%s 在%s的%s整单价为 %s %s，其中实例规格 %s %s，可售状态 %s。" % (
            (first.get("subject") or {}).get("instance_type") or "", _region_label(lang, first, req),
            _charge_label(lang, first), dp0.get("trade_price") or dp0.get("unit_hourly_price"), unit,
            (ci or {}).get("trade_price") or (comp0[0].get("trade_price") if comp0 else "-"), unit,
            _avail_cell(lang, first, "instanceType")),
            "en": "%s in %s costs %s %s whole-order on %s, of which the instance spec is %s %s; sellable status %s." % (
            (first.get("subject") or {}).get("instance_type") or "", _region_label(lang, first, req),
            dp0.get("trade_price") or dp0.get("unit_hourly_price"), unit, _charge_label(lang, first),
            (ci or {}).get("trade_price") or (comp0[0].get("trade_price") if comp0 else "-"), unit,
            _avail_cell(lang, first, "instanceType"))}[lang]
    charges = set((r.get("billing") or {}).get("charge_type") for r in quoted)
    regions = []
    for r in quoted:
        w = _region_label(lang, r, req)
        if w not in regions:
            regions.append(w)
    multi_region = len(regions) > 1
    types = []
    for r in quoted:
        t = (r.get("subject") or {}).get("instance_type") or ""
        if t and t not in types:
            types.append(t)
    multi_type = len(types) > 1

    def _seg_label(r):
        # 同地域多规格时，价格前缀必须是规格名：写地域会让两个价格前缀一模一样、
        # 「更低」也指不出是谁。
        w = _region_label(lang, r, req)
        t = (r.get("subject") or {}).get("instance_type") or ""
        if multi_region and multi_type:
            return "%s %s" % (w, t)
        if multi_type:
            return t or w
        return w

    any_camp = any((r.get("campaigns") or {}).get("applied_rules") for r in quoted)
    camp_tag = {"zh": "（含活动让利）", "en": " (including campaign concessions)"}[lang] if any_camp else ""
    if len(charges) == 1:
        it = (first.get("subject") or {}).get("instance_type") or ""
        ch = _charge_label(lang, first)
        ct0 = (first.get("billing") or {}).get("charge_type")
        periods = set(((r.get("billing") or {}).get("period_iso8601"),
                       (r.get("billing") or {}).get("provider_period")) for r in quoted)
        hourly = ct0 in ("pay_as_you_go", "spot") or len(periods) > 1
        unit = _hour_unit(lang, cur) if hourly else _unit(lang, cur, first)
        if multi_type:
            head = {"zh": ("%s整单价：" % ch) if multi_region else ("%s的%s整单价：" % (regions[0], ch)),
                    "en": ("%s whole-order: " % ch) if multi_region else ("%s whole-order %s: " % (regions[0], ch))}[lang]
        else:
            head = {"zh": ("%s 的%s整单价：" % (it, ch)) if multi_region else ("%s 在%s的%s整单价：" % (it, regions[0], ch)),
                    "en": ("%s whole-order %s: " % (it, ch)) if multi_region else ("%s in %s whole-order %s: " % (it, regions[0], ch))}[lang]
        if not _compare_intent(req):
            if len(quoted) == 2:
                return _pair_price_sentence(lang, head, payload, quoted, _seg_label, cur, camp_tag)
            return ""
        items = _quote_items(payload, lang, quoted, _seg_label, hourly)
        return _extremes_sentence(lang, head, items, unit, cur, camp_tag,
                                  _rank_gate(req, types, sum(1 for x in items if x.get("raw") is not None),
                                             need_multi=True))
    def _mlab(r):
        cl = _charge_label(lang, r)
        if not multi_region and not multi_type:
            return cl
        return "%s %s" % (_seg_label(r), cl)
    it = (first.get("subject") or {}).get("instance_type") or ""
    if multi_type:
        head = {"zh": "整单小时价：" if multi_region else ("%s整单小时价：" % regions[0]),
                "en": "whole-order hourly: " if multi_region else ("%s whole-order hourly: " % regions[0])}[lang]
    else:
        head = {"zh": ("%s 整单小时价：" % it) if multi_region else ("%s 在%s整单小时价：" % (it, regions[0])),
                "en": ("%s whole-order hourly: " % it) if multi_region else ("%s in %s whole-order hourly: " % (it, regions[0]))}[lang]
    if not _compare_intent(req):
        if len(quoted) == 2:
            head2 = head.replace("整单小时价", "整单价").replace("whole-order hourly", "whole-order price")
            return _pair_price_sentence(lang, head2, payload, quoted, _mlab, cur, "")
        return ""
    items = _quote_items(payload, lang, quoted, _mlab, True)
    return _extremes_sentence(lang, head, items, _hour_unit(lang, cur), cur, "",
                              _rank_gate(req, types, sum(1 for x in items if x.get("raw") is not None),
                                         need_multi=True))
