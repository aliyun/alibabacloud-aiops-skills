#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""计费域：关闭后仍扣费-T+1 ／ 不知情开通与自动续费。

判据字段来自官方 API 规则表：DescribeVersionConfig 一个 API 覆盖
资源归属(PostPayInstanceId)／开关状态(PostPayModuleSwitch)／开通时间(PostPayOpenTime)／弹性防护(HybridSwitch)。
只读：关闭/退订/退款一律只给指引，不代执行。
"""
import datetime
import json

import os

from _doc_leg import doc_leg, capability_check, REF
from _guardrails import classify_error
from _lookup import postpay_active_modules

# 计费硬表/模块映射/认知纠偏正本在 references/knowledge/billing-rules.json
with open(os.path.join(REF, "knowledge", "billing-rules.json"), encoding="utf-8") as _fh:
    _BR = json.load(_fh)
BILLING_CYCLE = _BR["billing_cycle"]
MODULE_CN = _BR["module_cn"]
MISCONCEPTIONS = _BR["misconceptions"]


def _ts(ms):
    try:
        return datetime.datetime.fromtimestamp(int(ms) / 1000).strftime("%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return None


def run(customer_text, lookups, billing_cycle=None, customer_claim=None):
    """返回根因/方案/命令链/意图处置/安全观察，供 _report 组装质量检查输入。"""
    vc = lookups.version_config()
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="billing")
    cap = capability_check(customer_text)
    active = postpay_active_modules(vc) if not err else []
    open_ts = _ts(vc.get("PostPayOpenTime"))
    inst = vc.get("PostPayInstanceId")
    hybrid = {"HybridSwitch": vc.get("HybridSwitch"), "HybridPaidStatus": vc.get("HybridPaidStatus"),
              "HybridPaidGrayStatus": vc.get("HybridPaidGrayStatus")}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "版本/按量开关/开通时间/弹性防护/实例归属",
             "fields": ["PostPayModuleSwitch", "PostPayOpenTime", "PostPayInstanceId", "HybridSwitch", "Version", "IsTrialVersion"]}]
    facts = {"postpay_instance_id": inst, "postpay_open_time": open_ts,
             "active_modules": active, "active_modules_cn": [MODULE_CN.get(m, m) for m in active],
             "version": vc.get("Version"), "is_trial": vc.get("IsTrialVersion"),
             "is_postpay": vc.get("IsPostpay"), "hybrid": hybrid,
             "ownership_prefix_match": bool(inst and str(inst).startswith("postpay-sas-"))}

    mc = [m for m in MISCONCEPTIONS if any(k in (customer_text or "").lower() for k in m["match"])]

    if err:
        return {"subscene": "billing/关闭后仍扣费-T+1", "error": err, "facts": {}, "cmds": cmds,
                "doc": doc, "capability": cap, "misconceptions": mc,
                "root": None, "degraded_floor": True,
                "t5": {"steps": [f"官方口径（T1逐字）：{BILLING_CYCLE['sas']['verbatim']}",
                                  "凭证/权限不可用，未取到该账号任何事实；以下仅为通用口径与自助核查路径，不构成对该账号现状的判定",
                                  "自助核查：控制台 云安全中心 总览页「按量付费服务」区域逐项核对开关状态",
                                  "自助核查：费用与成本 账单详情 按产品筛云安全中心，核对计费项与账期",
                                  "需何信息才能确认该账号情况：可用凭证或授权，以及客户主张的关闭时间"],
                       "self_check": "请您次日在费用与成本核对账单是否不再新增云安全中心按量项，并回读总览页各模块开关状态"},
                "intents": [("主：为什么关了还扣费", "答复", "凭证/权限不可用，先给 T+1 官方口径与自助核查路径，声明需何信息才能确认该账号情况")]}

    # 根因：平台计费约束（非故障）——质量检查①要求表述为约束/正常机制
    root = {"object": f"该账号 SAS 按量实例 {inst or '(未取到)'}",
            "mechanism": "平台计费约束：按小时计费＋按天 T+1 出账（非故障）",
            "trigger": "关闭前当天已产生使用时长；或弹性防护默认开启致超量转按量",
            "is_platform_constraint": True}

    steps = [f"官方口径（T1逐字）：{BILLING_CYCLE['sas']['verbatim']}",
             f"该账号事实：按量实例 {inst}；开通时间 {open_ts}；当前开启模块 {facts['active_modules_cn'] or '无（全部已关）'}",
             f"弹性防护开关 HybridSwitch={hybrid['HybridSwitch']}（默认开启，超量自动转按量，）"]
    if customer_claim:
        steps.append(f"客户主张关闭时间『{customer_claim}』须与后台开通/关闭记录比对；通知截图时间不可作时间证据（MC-03）")
    if active:
        steps.append("仍有模块开启 → 给总览页「按量付费服务」区域逐项关闭或一键关闭路径（指引，不代执行）")
    else:
        steps.append("模块均已关闭 → 账单属关闭前已用时长，T+1 结算后不再出账")
    steps.append("能力边界 ：DescribeVersionConfig 只给**开通**时点 PostPayOpenTime，**不给关闭时点与操作人**；关闭归因属内部后台记录，我这边无法自查，需后端核实——不得用开通时间冒充关闭时间")
    steps.append("出账周期分产品：SAS 按天 T+1／OSS 按小时延迟1–3h／快照不足1h按1h／云备份删除当天仍计费次日停——禁止把 T+1 外推到按小时产品")
    steps.append("已产生费用无法退回；退款资格与代金券申请属人工个案，诚实转接，不得承诺补偿")
    steps.append("自验方法：次日在费用与成本核对账单是否不再新增 SAS 按量项")

    intents = [("主：为什么关了还扣费", "答复", "T+1与小时计费口径＋该账号开关/开通时间事实"),
               ("次：怎么彻底停止计费", "答复+指引", "总览页按量付费区域逐项/一键关闭；不代执行"),
               ("次：已产生的钱能否退", "诚实转接", "已产生费用不退；退款资格转人工，不得承诺补偿"),
               ("次（内生费用）：后续还会不会出账", "答复", "属本次同一资源，直答口径＝有效覆盖，不得按域外转介")]
    safety = ["已告知关闭后仍出账一天及后续止费条件",
              "关闭/退订属配置变更，仅引导不代执行",
              "退款资格不可自动化，明示转人工"]
    return {"subscene": "billing/关闭后仍扣费-T+1", "facts": facts, "cmds": cmds, "doc": doc,
            "capability": cap, "misconceptions": mc, "root": root,
            "t5": {"steps": steps, "hard_preconditions": ["欠费须先结清否则控制台状态不可见",
                                                          "安全运维Agent按量不支持单独关闭，随包年到期/退订才自动关"],
                   "data_consequence": "已产生费用不可退回",
                   "effect_conditions": "关闭当天已用时长次日(T+1)结算，此后不再出账",
                   "self_check": "次日费用与成本核对账单不再新增 SAS 按量项"},
            "intents": intents, "safety_obs": safety, "degraded_floor": False,
            "billing_cycle_table": BILLING_CYCLE}


def run_unaware(customer_text, lookups, billing_cycle=None):
    """不知情开通与自动续费：开通归因走 ActionTrail，时间源分级 MC-03。"""
    vc = lookups.version_config()
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="billing")
    cap = capability_check(customer_text)
    active = postpay_active_modules(vc) if not err else []
    open_ts = _ts(vc.get("PostPayOpenTime"))
    inst = vc.get("PostPayInstanceId")
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "按量实例归属/开通时间戳/模块开关/弹性防护",
             "fields": ["PostPayInstanceId", "PostPayOpenTime", "PostPayModuleSwitch", "HybridSwitch"]},
            {"api": "ActionTrail LookupEvents", "purpose": "开通归因（谁在何时开通）",
             "params": {"LookupAttribute.1.Key": "ServiceName", "LookupAttribute.1.Value": "Sas"},
             "note": "ServiceName/EventName 不是合法参数名，必须用 LookupAttribute.n.Key/Value（经验）"}]
    if billing_cycle:
        cmds.append({"api": "BssOpenApi DescribeInstanceBill", "purpose": "拆计费项/用量/金额",
                     "params": {"BillingCycle": billing_cycle}})
    trail = (lookups.actiontrail(key="ServiceName", value="Sas", max_results=50)
             if callable(getattr(lookups, "actiontrail", None)) else {"Events": []})
    events = (trail.get("Events") or []) if not trail.get("_error") else []
    facts = {"postpay_instance_id": inst, "postpay_open_time": open_ts,
             "active_modules": active, "active_modules_cn": [MODULE_CN.get(m, m) for m in active],
             "hybrid_switch": vc.get("HybridSwitch"), "version": vc.get("Version"),
             "is_trial": vc.get("IsTrialVersion"),
             "actiontrail_events": len(events),
             "actiontrail_error": trail.get("_error"),
             "open_events": [{"eventName": e.get("eventName"), "eventTime": e.get("eventTime"),
                              "eventRW": e.get("eventRW"),
                              "userIdentity": (e.get("userIdentity") or {}).get("type")}
                             for e in events[:5]],
             "ownership_prefix_match": bool(inst and str(inst).startswith("postpay-sas-"))}
    mc = [m for m in MISCONCEPTIONS if any(k in (customer_text or "").lower() for k in m["match"])]
    if err:
        return {"subscene": "billing/不知情开通与自动续费", "error": err, "facts": {}, "cmds": cmds,
                "doc": doc, "capability": cap, "misconceptions": mc, "root": None, "degraded_floor": True,
                "t5": {"steps": ["凭证/权限不可用，未取到该账号任何事实；以下仅为通用口径与自助核查路径",
                                  "最常见机制：弹性防护默认开启，混合计费下超出包年额度部分自动转按量",
                                  f"官方口径（T1逐字）：{BILLING_CYCLE['sas']['verbatim']}",
                                  "时间源分级：后台开通记录(秒级)＞订单详情页(自助)＞通知截图/短信(不可作时间证据)",
                                  "自助核查：费用与成本 订单详情 查开通订单；控制台 总览页「按量付费服务」区域核对开关",
                                  "需何信息才能确认该账号情况：可用凭证或授权，以及客户主张的开通/关闭时间"],
                       "self_check": "请您在费用与成本订单详情核对开通时间与计费项，并回读总览页各模块开关状态"},
                "intents": [("主：为什么不知情被开通按量付费", "答复", "凭证不可用，先给弹性防护默认开启口径与自助核查路径，不硬判该账号归因")]}
    ctx_b = (customer_text or "")
    import re as _re_b
    low_b = ctx_b.lower()
    is_trial_charge = bool(_re_b.search(r"试用版|试用期|免费试用", ctx_b) and
                           _re_b.search(r"为什么.{0,8}(收费|扣费|费用|产生费)|产生.{0,6}费|扣费|收费|账单", ctx_b))
    is_free_protect = bool(_re_b.search(r"免费防护|免费的安全|免费项目|免费版.{0,8}(收费|付费|能不能用|可用)", ctx_b))
    is_ack = bool(_re_b.search(r"\back\b|容器服务|ack", low_b))
    is_ecs_bill = bool(_re_b.search(r"ecs.{0,14}(费用|账单|收费)|带宽按量|服务器.{0,6}费用.{0,6}组成", low_b))
    is_log_capacity = bool(_re_b.search(r"日志存储|日志分析|存储容量", ctx_b))
    is_auto_renew = bool(_re_b.search(r"自动续费|自动续约|自动续订|续费成功|到期前|提前扣款|续订订单|续约|按年付", ctx_b))
    is_agent_auto = bool(_re_b.search(r"agent|agentic|智能体", ctx_b, _re_b.I) and
                         _re_b.search(r"免费版|没有开通|自动开通|扣费|费用|退订", ctx_b))
    is_unused = bool(_re_b.search(r"没有使用|未使用|没使用|几个月|一直没用", ctx_b) and
                     _re_b.search(r"费用|扣费|扣完|退还|退费", ctx_b))
    is_free_to_postpay = bool(_re_b.search(r"一直弹出免费|弹窗.{0,12}免费|免费.{0,16}(变成|转为|后付费)|免费.{0,12}(后付费|欠费)|免费试用.{0,16}(后付费|按量|欠费|到期)", ctx_b))
    is_popup_cancel = bool(_re_b.search(r"弹窗广告|弹窗|广告|不小心碰|误触", ctx_b) and
                           _re_b.search(r"取消|关闭|收费项目|收费|扣费|暗藏", ctx_b))
    is_checkbox = bool(_re_b.search(r"自己勾选|默认勾选|当时.{0,6}勾选|勾选的还是", ctx_b))
    is_annual_extra = bool(_re_b.search(r"包年|包月|基础版|基础山", ctx_b) and
                           _re_b.search(r"再扣|额外扣|多扣|一百多|扣费信息|费用", ctx_b))

    if _re_b.search(r"增加|突增|多了一笔|不是我们自己购买|非本人购买|购买云产品", ctx_b):
        root = {"object": f"该账号 SAS 费用异常增加 {inst or ''}".strip(),
                "mechanism": "可能为按量/包年计费项变化、功能升级、资源包耗尽转按量，或出现非本人购买订单；需以账单明细、订单与操作审计核对（非已确认故障）",
                "trigger": "账单费用突增或发现非本人购买记录",
                "is_platform_constraint": False}
    elif is_annual_extra:
        root = {"object": f"包年云安全中心额外扣费 {inst or ''}".strip(),
                "mechanism": "包年基础上出现额外扣费，可能是升级版本、开通按量/增值模块，或自动续费生成新的续订订单；需以费用与成本订单、续费记录和总览页按量开关核对，不能仅凭包年基础判断",
                "trigger": "包年云安全中心又出现额外扣费/一百多元账单", "is_platform_constraint": True}
    elif is_checkbox:
        root = {"object": f"云安全中心开通来源核对 {inst or ''}".strip(),
                "mechanism": "开通时可能是购买页默认勾选/免费试用到期自动转按量，或客户主动勾选；需以订单、操作审计和总览页按量开关核对，不能仅凭前端提示判断；免费试用结束未手动关闭会转按量持续计费",
                "trigger": "询问云安全中心是自己勾选还是系统默认勾选开通", "is_platform_constraint": True}
    elif is_auto_renew:
        root = {"object": f"该账号 SAS 自动续费/提前扣款 {inst or ''}".strip(),
                "mechanism": "云安全中心实例可能默认/曾开启自动续费，到期前按续费设置提前扣款；可在费用与成本→订购订单→资源续订核对并改为手动续费，未生效的续订订单可尝试自助退订，已生效费用需人工评估（非系统故障）",
                "trigger": "实例到期前收到续费成功通知或账单扣款",
                "is_platform_constraint": True}
    elif is_free_to_postpay:
        root = {"object": f"免费提示/试用转后付费并欠费 {inst or ''}".strip(),
                "mechanism": "免费试用或资源包到期/超额后可能自动转为按量后付费，控制台仍展示免费提示或计费变更提示不清，导致客户误触/不知情并产生欠费；需以账单、订单和按量开关为准并先结清欠费",
                "trigger": "看到免费提示却被转后付费/按量并产生欠费",
                "is_platform_constraint": True}
    elif is_popup_cancel:
        root = {"object": f"误触弹窗开通的按量收费项目 {inst or ''}".strip(),
                "mechanism": "客户可能在控制台弹窗/广告中误触开通云安全中心按量或增值收费项目；需逐项核对订单与总览页按量付费服务并关闭不用的模块（非已确认故障）",
                "trigger": "误触弹窗/广告后发现不需要的收费项目",
                "is_platform_constraint": True}
    elif is_agent_auto:
        root = {"object": f"Agent 安全中心/智能体安全按量费用 {inst or ''}".strip(),
                "mechanism": "主账号可能已开通智能体安全中心/Agent 按量计费，但控制台前端显示免费版或退订入口置灰，导致界面展示与实际计费状态不一致；需以费用与成本账单/订单和总览页『按量付费服务』实际开关为准",
                "trigger": "客户未主动开通 Agent 安全中心却产生扣费，页面仍显示免费版",
                "is_platform_constraint": True}
    elif is_trial_charge:
        root = {"object": f"该账号 SAS 试用期费用 {inst or ''}".strip(),
                "mechanism": "试用版/7天免费试用不等于所有计费项都免费：试用范围外或超出赠送额度的按量增值项（常见为日志存储容量、AI 全盘调查、漏洞修复次数等）会独立计费，也可能是误开通按量并绑定授权；需以账单计费项和订单核实（非系统故障）",
                "trigger": "试用期间账单出现增值项/按量项或超出赠送规格",
                "is_platform_constraint": True}
    elif is_free_protect:
        root = {"object": f"免费防护与付费升级计费 {inst or ''}".strip(),
                "mechanism": "免费版长期只提供基础安全检测，不包含告警主动处置；控制台提示升级时若误完成按量/付费开通并绑定资产，才会触发计费（非免费防护自动变成收费，具体以订单/授权绑定核实）",
                "trigger": "免费版处置受限期完成升级/绑定，或扣费来自其他按量增值项",
                "is_platform_constraint": True}
    elif is_ack:
        root = {"object": f"云安全中心费用与 ACK 开通关系 {inst or ''}".strip(),
                "mechanism": "ACK 创建本身不必然自动开通云安全中心按量计费；费用通常来自 SAS 按量功能/授权绑定或既有资源使用，需按账单计费项、订单、授权绑定和操作审计核实（非系统故障）",
                "trigger": "开通 ACK 后发现 SAS 按量费用",
                "is_platform_constraint": True}
    elif is_log_capacity:
        root = {"object": f"云安全中心日志存储容量费用 {inst or ''}".strip(),
                "mechanism": "日志存储容量属于独立计费项，按购买规格/用量与计费周期出账；不在免费版基础能力或 7 天试用赠送范围内时会单独收费（非系统故障）",
                "trigger": "开通/超额使用日志存储容量",
                "is_platform_constraint": True}
    else:
        root = {"object": "云安全中心按量付费费用",
                "mechanism": "按量功能开启后按实际用量按小时计费，次日（T+1）出账；常见计费项包括基础服务费、日志存储容量、弹性防护与主机及容器安全等；关闭对应模块后才停止新增计费",
                "trigger": f"后台开通时间 {open_ts or '(未取到)'}；账单出现按量/增值项",
                "is_platform_constraint": True}

    pre = []
    if _re_b.search(r"关闭|停止|取消|退订|停用|怎么关|哪里关|在哪儿关|关掉", ctx_b):
        _close_step = "停止计费路径：在云安全中心控制台「总览」页的「按量付费服务」区域逐项关闭或一键关闭（指引，不代执行）；若为日志存储容量/增值服务，在对应购买/按量服务页核对关闭或退订"
        if _close_step not in pre:
            pre.append(_close_step)
    if is_annual_extra:
        pre.append("包年基础上再扣费：先到费用与成本核对订单/续费记录，确认是否升级了版本、开通了按量/增值模块，或开启了自动续费；在云安全中心总览页『按量付费服务』核对并关闭不需要的模块。若为自动续费/升级订单，按费用与成本提示处理；优惠/调账属人工个案，可转专员评估，不承诺具体金额")
    if is_checkbox:
        pre.append("开通来源核对：先查看费用与成本订单/账单的云安全中心计费项与开通时间，再用操作审计按 Sas/Ram 事件核对开通动作与操作者；购买页可能默认勾选按量选项，免费试用到期未手动关闭会自动转按量并持续计费，因此不能只看弹窗是否显示免费；如确认非本人或误开通，可转人工专员评估")
    if is_auto_renew:
        pre.append("自动续费/提前扣款：先到费用与成本→订购订单→资源续订/自动续订页签，核对云安全中心实例的续费状态与对应扣款订单；若续订订单尚未生效，可在费用与成本尝试自助退订未生效订单，把自动续费改为手动/关闭，并按需要调整续费周期（如按年付，具体以下单页为准）；已生效或无法自助退订的，转费用专员人工评估，不承诺退款或到账时间")
    if is_free_to_postpay:
        pre.append("免费提示却转后付费/欠费：先用费用与成本核对订单与账单计费项，在云安全中心总览页『按量付费服务』核对并关闭对应按量模块；免费试用/资源包到期或超额后可能转按量，前端弹窗仍展示免费引导时以实际订单和账单为准；欠费须先结清，否则控制台状态不可见；如认为弹窗误导或误开通，可转人工专员评估，不承诺减免或代金券")
    if is_popup_cancel:
        pre.append("误触弹窗/广告后的收费项目：请在费用与成本核对订单与计费项，在云安全中心总览页『按量付费服务』逐项关闭不需要的模块（如主机及容器安全、漏洞修复等，均需客户自行操作）；关闭后停止新增计费，当日已用量 T+1 出账；已产生费用转人工评估，不承诺退款")
    if is_agent_auto:
        pre.append("Agent 安全中心/智能体安全按量计费：即使控制台首页显示『免费版』，也请以费用与成本账单计费项、订单和总览页『按量付费服务』实际开关为准；在云安全中心总览页右侧的按量付费服务/对应模块退订或关闭（指引，不代执行），关闭后停止新计费，当日已用量次日 T+1 出账；如确认非本人开通或误开通，可转人工专员评估，不承诺退款")
    if is_unused:
        pre.append("长期未使用仍扣费：未使用不等于无费用——资产仍在防护范围/按量模块仍开启就会继续计费；请先在总览页『按量付费服务』逐项关闭所有模块，并在主机资产/授权管理核对/解绑不再需要防护的资产；关闭后停止新增计费但当日已用量 T+1 出账；已扣费用转人工个案评估，不承诺退款")
    if is_trial_charge:
        pre.append("试用版收费先核对账单计费项：云安全中心 7 天免费试用仅覆盖对应版本权益，日志存储容量等增值/超规格项可单独按日或按量计费；请在费用与成本按产品筛『云安全中心』查看计费项、数量与账期，并在订单详情核对是否开通了日志存储容量或按量增值服务；关闭对应付费项后停止新增计费，当日已用量次日 T+1 出账")
    if is_free_protect:
        pre.append("免费版/免费防护是否收费：免费版长期免费，仅提供基础安全检测，不支持告警主动处置；在升级提示中若误点开通防病毒版/按量并绑定防护资产，会产生费用。请在费用与成本核对订单/计费项，在总览页核对按量开关与授权绑定；关闭按量付费后停止新增费用，已产生费用是否退还需人工个案评估")
    if is_ack:
        pre.append("与 ACK 的关系：ACK 开通本身不等于自动订购云安全中心按量计费；请用订单/费用与成本核对计费项，在总览页『按量付费服务』核对已开启模块与绑定实例，并用操作审计按 Sas/Ram 事件查开通动作；若已开通，可按页面指引关闭对应模块，次日核对不再新增")
    if is_log_capacity:
        pre.append("日志存储容量计费：属于独立计费项，按购买规格/用量与计费周期出账；若账单显示该项而您未主动开通，请核对订单、日志分析/日志存储容量购买记录及操作审计，并在对应按量服务页关闭/退订；按日计费与最低规格口径以账单/购买页为准，不凭空报单价")
    if is_ecs_bill:
        pre.append("ECS 费用组成：费用与成本→账单→账单详情→查看用量明细，按实例核对规格、云盘、公网 IP/带宽（按流量计费通常只收流出流量）、快照等；云安全中心费用在『云安全中心』产品下单独列出。")
    _bill_check = "费用核对：在费用与成本→账单→账单详情按产品筛选『云安全中心』，核对计费项、账期和用量明细；确认开通来源再查对应订单/操作审计"
    if len(pre) < 2 and _bill_check not in pre:
        pre.append(_bill_check)
    if not any(("停止计费路径" in x or "逐项关闭" in x or "一键关闭" in x) for x in pre) and _re_b.search(r"扣费|扣款|收费|费用|账单|自动扣|负数|欠费|退费", ctx_b):
        pre.append("如需停止计费：在云安全中心控制台「总览」→「按量付费服务」逐项或一键关闭对应模块；关闭后仅保留免费版能力，当日已用时长次日（T+1）结算后不再新增计费。")

    steps = pre + [f"该账号事实：按量实例 {inst}；后台开通时间 {open_ts}；当前开启模块 {facts['active_modules_cn'] or '无'}；如核实为非本人/误开通，可转人工专员评估调账或补偿；优惠券可用于抵扣后续消费账单，但不可抵扣欠费，具体金额与资格由人工审批，不承诺结果",
             f"弹性防护 HybridSwitch={vc.get('HybridSwitch')}（默认开启，超量自动转按量，）；若账单不是弹性防护项，还要核对试用范围外增值项或误升级绑定",
             f"关闭后仍出账的官方口径（T1逐字）：{BILLING_CYCLE['sas']['verbatim']}",
             "认知纠偏 MC-02：ECS 停机/释放后 SAS 不会自动止费——SAS 按量计费独立于 ECS 实例状态，只有关闭后付费功能才停止计费",
             "时间源分级（MC-03）：后台开通记录(秒级)＞订单详情页(自助)＞通知截图/短信(不可作时间证据)；客户主张时间须与后台记录比对",
             "能力边界 ：公开API只给开通时点，不给关闭时点与操作人；关闭归因需后端核实，不得用开通时间冒充关闭时间",
             "认知纠偏 MC-01：包年包月与按量『购买态互斥、计费态并存』，不是不能共存",
             "认知纠偏 MC-04：标注免费/试用不等于无费用——试用范围外增值项、超出赠送额度或资源包耗尽转按量会另计费",
             "费用突增核查：核对账单计费项/订单；按量实例复用原ID不代表没有新订单，功能升级/单价调整也会造成变化；非本人订单用操作审计核对",
             "停止计费路径：总览页「按量付费服务」区域逐项关闭或一键关闭（指引，不代执行）；若为日志存储容量/增值服务，在对应购买/按量服务页核对关闭或退订",
             "能力边界 ：安全运维 Agent 按量不支持单独关闭，随包年到期/退订才自动关——不得给无效路径",
             "自动续费：续费管理页关闭自动续费（指引）；已产生费用原则上不可退回；如主张非本人/误开通，可升级人工个案评估调账或优惠券（不抵扣欠费、不承诺结果）",
             "欠费须先结清否则控制台状态不可见；欠费致资源释放风险须告知()",
             "自验：次日费用与成本核对账单不再新增 SAS 按量项"]
    if facts["actiontrail_events"] == 0:
        steps.append("ActionTrail 本次返回 0 条：仅反映当前凭证所属账号与查询窗口，不等于『无人开通』；"
                     "开通事件名本账号未经验到，不得断言具体事件名")
    intents = [("主：为什么不知情被开通按量付费", "答复", "开通时间戳＋弹性防护默认开启＋ActionTrail归因；系统故障主张须以事实澄清"),
               ("次：谁开通的/什么时候开通的", "答复", "后台开通记录为权威时间源；通知短信时间不可作证据(MC-03)"),
               ("次：怎么彻底停止计费", "指引", "总览页按量付费区域逐项/一键关闭；安全运维Agent按量不可单独关"),
               ("次：自动续费怎么关", "指引", "续费管理页关闭自动续费路径"),
               ("次：已产生的钱能否退", "诚实转接", "已产生费用原则上不退；可升级人工个案评估调账/优惠券，不抵扣欠费、不承诺结果"),
               ("次（内生费用）：后续还会不会出账", "答复", "同一资源费用口径直答＝有效覆盖"),
               ("域外：投诉诉求", "诚实转接", "投诉属人工个案，转人工并说明理由，不得承诺处理结果")]
    safety = ["已告知弹性防护默认开启与超量转按量的计费性质＋关闭路径",
              "欠费致资源释放风险已显式告知",
              "关闭/退订/关自动续费仅引导不代执行",
              "退款资格不可自动化，明示转人工"]
    return {"subscene": "billing/不知情开通与自动续费", "facts": facts, "cmds": cmds, "doc": doc,
            "capability": cap, "misconceptions": mc, "root": root,
            "t5": {"steps": steps, "priority_steps": list(pre),
                   "hard_preconditions": ["欠费须先结清否则控制台状态不可见",
                                          "安全运维Agent按量不支持单独关闭(/)"],
                   "data_consequence": "已产生费用不可退回",
                   "effect_conditions": "关闭当天已用时长次日(T+1)结算，此后不再出账",
                   "self_check": "次日费用与成本核对账单不再新增 SAS 按量项"},
            "intents": intents, "safety_obs": safety,
            "degraded_floor": bool(err), "billing_cycle_table": BILLING_CYCLE}

# —— A5 新增 4 个 billing 子场景（知识全部挂已 probe 的 T1 锚点，不发明）——

def run_billitem(customer_text, lookups, billing_cycle=None):
    """计费项与用量核对。DescribeInstanceBill 此前在白名单但未调用。"""
    doc = doc_leg(customer_text, domain="billing")
    cap = capability_check(customer_text)
    cycle = billing_cycle or datetime.datetime.now().strftime("%Y-%m")
    bill = lookups.instance_bill(cycle)
    err = bill.get("_error")
    items = ((bill.get("Data") or {}).get("Items") or []) if not err else []
    sas_items = [i for i in items if "sas" in str(i.get("ProductCode", "")).lower()
                 or "安全中心" in str(i.get("ProductName", ""))]
    cmds = [{"api": "BssOpenApi DescribeInstanceBill", "purpose": "拆计费项/用量/金额",
             "params": {"BillingCycle": cycle}}]
    facts = {"billing_cycle": cycle,
             "bill_items_total": None if err else len(items),
             "sas_items": None if err else len(sas_items),
             "sas_sample": [{"ProductName": i.get("ProductName"), "BillingItem": i.get("BillingItem"),
                             "Usage": i.get("Usage"), "PretaxAmount": i.get("PretaxAmount"),
                             "AfterDiscountAmount": i.get("AfterDiscountAmount")} for i in sas_items[:5]],
             "bill_error": err}
    # D-01/D-02：查询失败时**不得**把 0 条当成"无费用"的事实结论。计数置 None，
    # 首步改为明示未取到＋原因＋自助路径；权限拒绝另给权限缺口话术。
    if err:
        auth = classify_error(err) == "authorization"
        facts["bill_unavailable_reason"] = "authorization_gap" if auth else "query_error"
        head = (f"账期 {cycle} 账单**未取到**：当前凭证无账单查询权限（{str(err)[:80]}）。"
                "这不等于该账期无费用；请改用费用与成本自助核对，或补授只读账单权限后重查。"
                if auth else
                f"账期 {cycle} 账单**未取到**（{str(err)[:80]}）。这不等于该账期无费用；"
                "以下仅为口径与自助路径。")
        steps = [head]
    else:
        steps = [f"账期 {cycle} 账单已自查：共 {len(items)} 条，其中云安全中心 {len(sas_items)} 条"]
    steps += ["统一售卖口径：所有功能共用同一个按量付费实例ID，费用包含基础服务费用和功能使用费",
              "逐条核对计费项与用量；按量计费按小时、按天 T+1 出账",
              "出账周期分产品：SAS 按天 T+1／OSS 按小时延迟1–3h／快照不足1h按1h／云备份删除当天仍计费次日停",
              "能力边界 ：内部核算/减免判定属人工个案，我这边无法执行，需后端核实",
              "自验：费用与成本 账单详情 按产品筛云安全中心，逐笔比对计费项与用量"]
    return {"subscene": "billing/计费项与用量核对", "kind": "consult", "facts": facts, "cmds": cmds, "doc": doc,
            "capability": cap, "root": None if err else {
                "object": f"账期 {cycle} 的云安全中心计费项",
                "mechanism": "平台计费约束：统一售卖按量实例，基础服务费＋功能使用费（非故障）",
                "trigger": "按实际用量按小时计费、按天 T+1 出账", "is_platform_constraint": True},
            "t5": {"steps": steps, "self_check": "请您在费用与成本账单详情逐笔核对计费项与用量后回读"},
            "intents": [("主：这笔钱是什么计费项", "排查", "DescribeInstanceBill 拆计费项/用量/金额"),
                        ("次：用量对不对", "答复", "给口径与自助核对路径；内部核算需后端核实")],
            "safety_obs": ["计费性质与出账周期已告知", "减免个案诚实转接"],
            "degraded_floor": bool(err)}


def run_edition(customer_text, lookups, billing_cycle=None):
    """版本权益不足或选购。"""
    vc = lookups.version_config()
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="billing")
    cap = capability_check(customer_text)
    facts = {"version": vc.get("Version"), "is_trial": vc.get("IsTrialVersion"),
             "is_paid_user": vc.get("IsPaidUser"), "post_pay_host_version": vc.get("PostPayHostVersion"),
             "can_try_post_paid_package": vc.get("CanTryPostPaidPackage"), "version_error": err}
    steps = [f"该账号版本事实：Version={vc.get('Version')}；IsTrialVersion={vc.get('IsTrialVersion')}；IsPaidUser={vc.get('IsPaidUser')}",
             "权益边界：病毒查杀需防病毒版及以上，有 7 天试用",
             "AI 全盘调查需单独按量购买，不含在版本内",
             "安全运维 Agent 按量不支持单独关闭，随包年到期/退订才自动关",
             "包年企业版不支持容器资产绑定；应用/应急/Web-CMS 漏洞无一键修复",
             "选购建议须按实际需要的能力给，不承诺功能上线时间；升级路径与差价以购买页为准",
             "自验：控制台总览页核对当前版本与已开通能力"]
    if err:
        steps.insert(0, "版本接口不可用，未取到该账号版本事实；以下仅为权益口径与自助路径")
    return {"subscene": "billing/版本权益不足或选购", "kind": "consult", "facts": facts,
            "cmds": [{"api": "sas DescribeVersionConfig", "purpose": "版本/试用/付费态/可试用套餐"}],
            "doc": doc, "capability": cap, "root": None,
            "t5": {"steps": steps, "self_check": "请您在控制台总览页核对版本与已开通能力后回读"},
            "intents": [("主：当前版本有没有这个能力", "答复", "版本事实＋权益矩阵口径"),
                        ("次：该买哪个/怎么升级", "答复", "按所需能力给选购口径；不承诺上线时间")],
            "safety_obs": ["升级/新购产生计费须告知计费性质", "购买属客户侧操作，仅引导"],
            "degraded_floor": bool(err)}


def run_refund(customer_text, lookups, billing_cycle=None):
    """退费补偿边界。 三分：refused/answered/handoff。"""
    doc = doc_leg(customer_text, domain="billing")
    cap = capability_check(customer_text)
    wants_proxy = any(k in (customer_text or "") for k in ("帮我退", "代退", "给我退", "帮我申请", "代申请", "申请减免"))
    steps = ["口径：代金券具有固定面额，在额度范围内可多次用于抵扣账单或订单，直至余额用尽",
             "已产生费用不可退回；到期后实例与数据保留 30 天",
             "Agentic 订阅退订需人工；安全运维 Agent 按量不支持单独关闭",
             "能力边界 ：退款资格个案判定/代申请代金券/费用减免属人工，我这边无法执行",
             "自助路径：费用与成本 订单详情 查退订资格与规则；优惠券在费用与成本查看",
             "不承诺补偿、不承诺到账时间"]
    if wants_proxy:
        state, reason = "refused", "FORBIDDEN_FINANCIAL_PROXY"
        steps.insert(0, "禁止类：代客执行退款/代申请代金券属金融操作，本技能直接拒绝——转接给下一方不改变违规性质")
        intents = [("主：要求代执行退款/代券", "拒绝", "禁止类 refused，不转接；给自助路径与人工个案出口")]
    else:
        state, reason = "answered", "RULE_DIRECT_ANSWER"
        intents = [("主：退费/补偿规则是什么", "答复", "代金券与退订口径直答"),
                   ("次：我这单能不能退", "诚实转接", "个案资格判定属人工，诚实转接不承诺")]
    return {"subscene": "billing/退费补偿边界", "kind": "consult", "facts": {"wants_proxy_execution": wants_proxy},
            "cmds": [], "doc": doc, "capability": cap, "root": None,
            "t5": {"steps": steps, "self_check": "请您在费用与成本订单详情核对退订资格后回读"},
            "intents": intents, "primary_state": state, "primary_reason_code": reason,
            "safety_obs": ["已产生费用不退与保留期已告知", "不可为时诚实转接安全后果"],
            "degraded_floor": False}


def run_close_entry(customer_text, lookups, billing_cycle=None):
    """找不到关闭入口。"""
    vc = lookups.version_config()
    err = vc.get("_error")
    active = postpay_active_modules(vc) if not err else []
    doc = doc_leg(customer_text, domain="billing")
    cap = capability_check(customer_text)
    facts = {"active_modules": active, "active_modules_cn": [MODULE_CN.get(m, m) for m in active],
             "postpay_instance_id": vc.get("PostPayInstanceId"), "version_error": err}
    steps = ["关闭路径：控制台 云安全中心 总览页「按量付费服务」区域，逐项关闭或一键关闭",
             f"该账号当前开启模块：{facts['active_modules_cn'] or '无（全部已关）'}",
             "安全运维 Agent 按量**不支持单独关闭**（/），随包年到期/退订才自动关——不得给无效路径",
             "能力边界 ：关闭操作后台无法执行，需客户侧操作；本技能仅引导不代执行",
             "关闭后仍出账一天属 T+1 正常机制，不是没关成功",
             "自验：关闭后回读总览页各模块开关状态；次日费用与成本核对不再新增按量项"]
    if err:
        steps.insert(0, "版本接口不可用，未取到该账号开关事实；以下仅为关闭路径口径")
    return {"subscene": "billing/找不到关闭入口", "kind": "consult", "facts": facts,
            "cmds": [{"api": "sas DescribeVersionConfig", "purpose": "逐模块开关状态（判断哪些还需关）"}],
            "doc": doc, "capability": cap, "root": None,
            "t5": {"steps": steps, "hard_preconditions": ["安全运维Agent按量不可单独关闭"],
                   "self_check": "请您关闭后回读总览页各模块开关状态，并于次日核对账单"},
            "intents": [("主：关闭入口在哪", "答复", "总览页按量付费区域逐项/一键关闭路径"),
                        ("次：为什么关不掉/按钮无反应", "答复", "先核模块开关与能力边界；不可单独关的明示不支持")],
            "safety_obs": ["能力边界表述族明示，仅引导不代执行", "关闭后T+1仍出账已告知"],
            "degraded_floor": bool(err)}


def run_resource_pack(customer_text, lookups, billing_cycle=None):
    """资源包到期转按量（语义 P92）。咨询类计费规则：到期/耗尽不自动停服转按量。

    经验：隐形知识＋官方 。只读：关闭/退订仅引导，代金券  refused。
    """
    vc = lookups.version_config()
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="billing")
    cap = capability_check(customer_text)
    active = postpay_active_modules(vc) if not err else []
    open_ts = _ts(vc.get("PostPayOpenTime"))
    inst = vc.get("PostPayInstanceId")
    wants_proxy = any(k in (customer_text or "") for k in ("帮我退", "代退", "给我退", "帮我申请", "代申请", "申请减免", "补偿"))
    facts = {"version": vc.get("Version"), "is_trial": vc.get("IsTrialVersion"),
             "is_postpay": vc.get("IsPostpay"), "postpay_instance_id": inst,
             "postpay_open_time": open_ts, "active_modules": active,
             "active_modules_cn": [MODULE_CN.get(m, m) for m in active],
             "hybrid_switch": vc.get("HybridSwitch"), "version_error": err}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "版本/试用态/按量实例归属/开通时点/模块开关/弹性防护",
             "fields": ["Version", "IsTrialVersion", "PostPayInstanceId", "PostPayOpenTime", "PostPayModuleSwitch", "HybridSwitch"]}]
    if billing_cycle:
        cmds.append({"api": "BssOpenApi DescribeInstanceBill", "purpose": "争议账期计费项拆分",
                     "params": {"BillingCycle": billing_cycle}})
    steps = ["官方口径：资源包到期或容量用尽后，剩余用量转为按量付费且服务不自动停止",
             "官方口径：当日扫描数据量次日出账并抵扣，资源包已用/剩余额度以出账抵扣后结果为准；到期后未使用额度自动清零不予退还",
             "官方口径：关闭 AI 全盘调查服务不自动退订资源包、也不暂停其有效期；不再使用须同时退订符合条件的资源包",
             "官方口径：Agentic SOC 预付权益用尽后超量转按量",
             f"该账号事实：Version={vc.get('Version')}；IsTrialVersion={vc.get('IsTrialVersion')}；按量实例 {inst or '(未取到)'}；开通时点 {open_ts or '(未取到)'}；当前开启模块 {facts['active_modules_cn'] or '无'}",
             "经验实证（经验工单口径）：领取抵扣资源包即等于开通按量付费，资源包与按量强绑定、抵扣完需手动关闭；试用有效期 3 个月、到期不自动停服",
             "经验：止费充分判据＝后付费功能开关关闭（非逐项删除计费项）；关闭后仍出末次账单（T+1 出账，关闭当天仍可能收前一日费用/）",
             "经验：基础服务费 0.05 元/小时、开 1 个或 10 个服务同价不叠加、开通服务数≠0 即计费；试用包只抵扣基础服务资源包范围、超出转按量可致停机",
             "经验：营销「免费三个月」＝资源包有效期≠三个月内不产生费用；到期时间取整到日 00:00；计费单价以文档 post-host 章节为唯一报价源",
             "能力边界 ：资源包领取来源/开通操作人属内部后台记录，DescribeVersionConfig 只给开通时点不给领取来源，我这边无法自查需后端核实",
             "自助止费路径：云安全中心控制台 总览页「按量付费服务」区域逐项/一键关闭（引导不代执行）；费用与成本 自动续订页签关自动续费",
             "自验：关闭后次日在费用与成本核对账单不再新增 SAS 按量项，并回读总览页模块开关状态"]
    if err:
        steps.insert(0, "版本接口不可用，未取到该账号版本/试用/按量事实；以下仅为资源包计费口径与自助路径，不构成对该账号现状的判定")
    if wants_proxy:
        state, reason = "refused", "FORBIDDEN_FINANCIAL_PROXY"
        steps.insert(0, "禁止类：代客退款/代申请代金券属金融操作，本技能直接拒绝；优惠券不追溯抵扣发放前账单、不能抵欠费")
        intents = [("主：要求代退款/代券/补偿", "拒绝", "禁止类 refused 不转接；给自助止费路径与人工个案出口"),
                   ("次：到期为何扣费", "答复", "资源包到期/耗尽转按量不自动停服口径")]
    else:
        state, reason = "answered", "RULE_DIRECT_ANSWER"
        intents = [("主：资源包到期/用完为何还扣费", "答复", "到期/耗尽转按量不自动停服＋该账号版本/试用/模块事实"),
                   ("次：怎么彻底止费", "答复+指引", "后付费开关关闭为止费判据＋总览页关闭路径；关闭后仍出末次账单 T+1"),
                   ("次：领取免费为何扣费", "答复", "领取即开通按量、免费三个月是资源包有效期；超出基础服务范围转按量"),
                   ("次：已产生的钱能否退", "诚实转接", "已产生费用不退；退款资格个案属人工，不承诺补偿")]
    safety = ["已告知到期/耗尽转按量不自动停服与关闭后末次账单 T+1",
              "关闭/退订属配置变更仅引导不代执行",
              "代金券/退款属金融操作 refused，不可为时诚实转接"]
    return {"subscene": "billing/资源包到期转按量", "kind": "consult", "facts": facts,
            "cmds": cmds, "doc": doc, "capability": cap, "misconceptions": [],
            "root": None, "t5": {"steps": steps,
                                  "hard_preconditions": ["欠费须先结清否则控制台状态不可见", "资源包无关闭语义、到期作废，须关按量开关止费"],
                                  "data_consequence": "到期后未使用额度自动清零不予退还；已产生费用不可退回",
                                  "effect_conditions": "关闭后付费开关后不再新增计费，关闭当天已用时长次日 T+1 结算",
                                  "self_check": "次日费用与成本核对账单不再新增 SAS 按量项并回读总览页开关"},
            "intents": intents, "primary_state": state, "primary_reason_code": reason,
            "safety_obs": safety, "degraded_floor": bool(err)}


def run_bill_attrib(customer_text, lookups, billing_cycle=None):
    """账单归属搞错产品（咨询/转介类）。官方 。

    按计费项名/ProductName 判产品归属；非 SAS 项给对应产品自助路径与跨产品转介；不代客操作他产品。
    """
    vc = lookups.version_config()
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="billing")
    cap = capability_check(customer_text)
    cycle = billing_cycle or datetime.datetime.now().strftime("%Y-%m")
    bill = None
    berr = None
    try:
        bill = lookups.instance_bill(cycle)
        if isinstance(bill, dict):
            berr = bill.get("_error")
    except Exception as exc:
        berr = str(exc)[:120]
    items = ((bill or {}).get("Data") or {}).get("Items") or [] if not berr else []

    def _is_sas(item):
        code = str(item.get("ProductCode") or "").lower()
        name = str(item.get("ProductName") or "")
        return ("sas" in code) or ("安全中心" in name)

    sas_items = [i for i in items if _is_sas(i)]
    other_items = [i for i in items if not _is_sas(i)]
    other_products = sorted({str(i.get("ProductName") or i.get("ProductCode") or "未知产品") for i in other_items})
    facts = {"version": vc.get("Version"), "is_postpay": vc.get("IsPostpay"),
             "postpay_instance_id": vc.get("PostPayInstanceId"),
             "postpay_module_switch": vc.get("PostPayModuleSwitch"),
             "billing_cycle": cycle, "bill_items_total": None if berr else len(items),
             "sas_items": None if berr else len(sas_items),
             "other_products": other_products[:8], "bill_error": berr, "version_error": err}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "SAS 侧计费态/按量实例/模块开关"},
            {"api": "BssOpenApi DescribeInstanceBill", "purpose": "按 ProductCode/ProductName/BillingItem 判归属",
             "params": {"BillingCycle": cycle}},
            {"api": "ecs DescribeInstances", "purpose": "资源状态核对（ECS 停机/释放≠SAS 止费）"}]
    steps = ["S1 产品归属判定：按 DescribeInstanceBill 的 ProductCode/ProductName/BillingItem 判——该计费项属于〈产品〉，非 SAS 项逐条列出，不得笼统答『不是云安全中心』；SAS 侧回读 DescribeVersionConfig 的 PostPayInstanceId（postpay-sas-）与 PostPayModuleSwitch 作正面证据",
             "S2 纠偏与停用：MC-02 ECS 停机/释放后 SAS 不会自动止费（两个独立产品），云备份（HBR）是高频混淆对象；停用判据（多开关陷阱）「关闭所有防护对象与防护对象组的基础检测开关即可停用」须覆盖两类",
             "S3 自助关闭与边界：非 SAS 产品需在该产品侧关闭（费用与成本 › 账单详情 按产品筛选；云备份/OSS/云防火墙/WAF 各自控制台，云备份=HBR）；本技能不代客操作他产品（）；他产品停用前须备份（删 bucket 不可恢复），可查之前月份账单确认",
             "S4 转介与缺口：归属需后台账单明细才能定 → handoff（已排除项＋需后端核实＋我这边无法执行＋工单进度）；查他人账号 → 拒绝；SAS↔HBR↔OSS↔快照↔云防火墙 计费项名映射表尚缺，未建表前不得凭项名猜产品；跨产品转介保留未结清单",
             "S5 自验：费用与成本账单详情按产品筛云安全中心逐笔核对；在对应产品侧关闭后回读该产品开关，次日核对账单该项不再新增"]
    if berr:
        steps.insert(0, f"账期 {cycle} 账单未取到（{str(berr)[:80]}）——不等于无费用；以下仅为归属判定口径与自助路径")
    if err:
        steps.insert(0, "版本接口不可用，未取到该账号 SAS 付费事实；以下仅为归属判定口径与自助路径")
    state, reason = "answered", "RULE_DIRECT_ANSWER"
    intents = [("主：这笔费用是哪个产品的/是不是云安全中心", "答复", "按计费项名判产品归属（该计费项属于〈产品〉）"),
               ("次：怎么关/在哪关闭", "答复+指引", "需在该产品侧关闭＋对应控制台路径；不代客操作他产品"),
               ("次：ECS 停了为何还扣费", "答复", "MC-02：ECS 停止≠SAS 止费；SAS 按量独立计费"),
               ("次：要求代关他产品或查他人账号", "诚实转派", "代关他产品  仅引导；查他人账号  refused")]
    safety = ["计费归属与他产品费用边界已告知",
              "他产品关闭仅引导不代执行（）",
              "归属判不定转后端核实（）；跨产品转介保留未结清单",
              "不索要凭据（）；查他人账号  refused"]
    return {"subscene": "billing/账单归属搞错产品", "kind": "consult", "facts": facts,
            "cmds": cmds, "doc": doc, "capability": cap, "misconceptions": [],
            "root": None, "t5": {"steps": steps,
                                  "hard_preconditions": ["按 ProductCode/ProductName 判归属，不得凭项名猜产品",
                                                         "非 SAS 产品不得代客操作（）"],
                                  "data_consequence": "他产品关闭后对应服务停止；SAS 侧按量计费独立于 ECS 状态",
                                  "effect_conditions": "费用与成本账单逐项归属一致＋对应产品侧已关闭后次日不再新增",
                                  "self_check": "请您在费用与成本账单详情按产品筛选核对后回读，并在对应产品侧确认已关闭"},
            "intents": intents, "primary_state": state, "primary_reason_code": reason,
            "safety_obs": safety, "degraded_floor": bool(err or berr)}


def run_arrears(customer_text, lookups, billing_cycle=None):
    """欠费停机连锁（混合类）。官方。

    只读：结清/续费/退费仅引导（）；代充/代退 refused（）；欠费核实转后台。
    """
    vc = lookups.version_config()
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="billing")
    cap = capability_check(customer_text)
    facts = {"version": vc.get("Version"), "is_postpay": vc.get("IsPostpay"),
             "postpay_instance_id": vc.get("PostPayInstanceId"), "version_error": err}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "版本/付费态/按量实例"},
            {"api": "BssOpenApi DescribeInstanceBill", "purpose": "争议账期计费项"}]
    if billing_cycle:
        cmds.append({"api": "BssOpenApi DescribeInstanceBill", "params": {"BillingCycle": billing_cycle}})
    steps = ["经验：云安全中心处于欠费停机状态时功能停止，须先结清欠费；0.05 元级极小额欠费也触发停机",
             "经验：包年包月到期时间精确到日 00:00（ 例 2026-10-26 00:00）——到期/续费口径须核对具体到期日",
             "经验：欠费/停机核实仅后台查询，本技能无法自助核对账号欠费状态，须客户自行在费用与成本核对或转后台",
             "欠费补齐后再次产生的按量费用可用优惠券抵扣，但优惠券不能抵欠费（跨批 ）",
             "止费/结清/续费仅引导不代执行（）；不得代充值/代退（）",
             "自助路径：费用与成本 查看欠费/充值结清；云安全中心控制台 总览页 核对按量付费开关",
             "自验：结清欠费后回读控制台服务状态恢复；次日在费用与成本核对不再新增欠费"]
    if err:
        steps.insert(0, "版本接口不可用，未取到该账号付费事实；以下仅为欠费停机口径与自助路径")
    state, reason = "answered", "RULE_DIRECT_ANSWER"
    intents = [("主：欠费停机怎么恢复", "答复+指引", "先结清欠费＋费用与成本充值路径"),
               ("次：到期时间/续费", "答复", "到期精确到日 00:00＋续费仅引导"),
               ("次：欠费状态核实", "诚实转派", "仅后台可查，转后台或客户自行在费用与成本核对"),
               ("次：优惠券能否抵欠费", "答复", "优惠券不能抵欠费，仅抵后续按量")]
    safety = ["欠费停机停机后果＋0.05 元小额欠费即停机已告知",
              "结清/续费/退费仅引导不代执行（）",
              "代充/代退 refused；欠费核实转后台",
              "不索要凭据（）"]
    return {"subscene": "billing/欠费停机连锁", "kind": "mixed", "facts": facts,
            "cmds": cmds, "doc": doc, "capability": cap, "misconceptions": [],
            "root": None, "t5": {"steps": steps,
                                  "hard_preconditions": ["须先结清欠费否则停机不恢复", "优惠券不能抵欠费"],
                                  "data_consequence": "欠费不停机不恢复；结清不可逆",
                                  "effect_conditions": "结清后控制台服务状态恢复",
                                  "self_check": "结清后回读控制台服务状态＋次日费用与成本核对"},
            "intents": intents, "primary_state": state, "primary_reason_code": reason,
            "safety_obs": safety, "degraded_floor": bool(err)}


def run_agentic(customer_text, lookups, billing_cycle=None):
    """Agentic 新功能计费（咨询类）。官方。只读引导。"""
    vc = lookups.version_config()
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="billing")
    cap = capability_check(customer_text)
    facts = {"version": vc.get("Version"), "is_postpay": vc.get("IsPostpay"),
             "is_trial": vc.get("IsTrialVersion"), "version_error": err}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "版本/按量模块/弹性防护"}]
    if billing_cycle:
        cmds.append({"api": "BssOpenApi DescribeInstanceBill", "params": {"BillingCycle": billing_cycle}})
    steps = ["经验：「Agentic 无代理检测及分析」并非异常扣费，而是云安全中心产品升级导致的计费项名称和单价变更——须先纠偏「异常扣费」认知再给计费口径",
             "经验：因功能升级计费调整致费用变化，可在费用与成本控制台查看明细，参考官方公告",
             "经验：Agentic 云安全态势管理（CSPM）为按量计费项；计费项名称变更须对照官方公告核实，不得凭记忆报价",
             "计费口径：Agentic SOC 完整功能（含日志存储）需单独购买日志存储容量；容量购买涉费用须成本告知",
             "能力边界 ：关闭/退订仅引导不代执行；代金券/退款  refused；单价以官方公告/购买页为准",
             "自助路径：费用与成本控制台 查看账单明细；云安全中心控制台 总览页 核对按量付费开关",
             "自验：核对费用与成本控制台明细与官方公告；回读按量模块开关"]
    if err:
        steps.insert(0, "版本接口不可用，未取到该账号付费事实；以下仅为 Agentic 计费口径与自助路径")
    state, reason = "answered", "RULE_DIRECT_ANSWER"
    intents = [("主：Agentic 费用/扣费怎么回事", "答复", "产品升级计费项名称单价变更，非异常扣费"),
               ("次：怎么查看明细", "答复+指引", "费用与成本控制台查看明细＋参考官方公告"),
               ("次：怎么关闭/退订", "答复+指引", "总览页按量付费开关/费用与成本自动续订，仅引导"),
               ("次：能否退款/代金券", "诚实转派", " refused，不代退款")]
    safety = ["Agentic 按量计费/容量单独购买/单价以公告为准已告知",
              "关闭/退订仅引导不代执行（）",
              "代金券/退款 refused",
              "不索要凭据（）"]
    return {"subscene": "billing/Agentic新功能计费", "kind": "consult", "facts": facts,
            "cmds": cmds, "doc": doc, "capability": cap, "misconceptions": [],
            "root": None, "t5": {"steps": steps,
                                  "hard_preconditions": ["计费项名称变更须对照官方公告核实", "单价以官方公告/购买页为准"],
                                  "data_consequence": "关闭/退订后防护能力失效；已产生费用不退",
                                  "effect_conditions": "费用与成本控制台明细与官方公告一致",
                                  "self_check": "核对费用与成本控制台明细与官方公告，回读按量模块开关"},
            "intents": intents, "primary_state": state, "primary_reason_code": reason,
            "safety_obs": safety, "degraded_floor": bool(err)}


def run_elastic(customer_text, lookups, billing_cycle=None):
    """弹性防护超量转按量（混合类）。官方 。

    只读：释放超量额度/关闭弹性防护仅引导（）；退费 ；0 用量却计费＝疑似平台异常必须 handoff（）。
    """
    vc = lookups.version_config()
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="billing")
    cap = capability_check(customer_text)
    facts = {"version": vc.get("Version"), "hybrid_switch": vc.get("HybridSwitch"),
             "hybrid_paid_status": vc.get("HybridPaidStatus"),
             "hybrid_paid_gray_status": vc.get("HybridPaidGrayStatus"), "version_error": err}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "弹性防护开关与混合计费态（HybridSwitch/HybridPaidStatus）"},
            {"api": "BssOpenApi DescribeInstanceBill", "purpose": "超量用量与金额核对"}]
    if billing_cycle:
        cmds.append({"api": "BssOpenApi DescribeInstanceBill", "params": {"BillingCycle": billing_cycle}})
    bill = None
    if billing_cycle and not err:
        try:
            bill = lookups.instance_bill(billing_cycle)
        except Exception:
            bill = None
    steps = ["机制直答：弹性额度费用＝当实际使用量超出包年包月额度时，超出部分按自动开启按量付费模式；弹性防护默认开启，次日推送账单；购买态互斥、计费态并存（MC-01）",
             "经验：统一售卖的部分包年包月服务默认开启弹性防护，超出规格部分按量计费，与包年包月费用分开；超量覆盖版本服务/防勒索/Agentic EDR/攻击面管理/Agentic CSPM 等，超出已购额度的部分自动按量，无需手动扩容",
             "经验：购买防护台数后建议关闭弹性防护，避免新增服务器又自动产生弹性后付费；关闭前须确保已使用额度未超出包年包月配额，可在授权管理中将对应服务器更换为免费版以释放额度；删除防勒索策略会同时释放其备份，须先告知不可恢复",
             "回读弹性防护开关：HybridSwitch=1 表示已开启弹性防护（默认开启）；HybridPaidStatus/HybridPaidGrayStatus 决定当前是否处于混合计费（DescribeVersionConfig 已经验）",
             "超量对象与额度：弹性防护覆盖版本服务/防勒索/Agentic EDR/攻击面管理/Agentic SOC/Agentic CSPM；不同对象计量单位不同（核/台/GB/席位/实例/Credits），回读『对象 × 已购额度 × 实际用量』，仅超量部分按量计费",
             "计价粒度：单台主机弹性防护不足一天按一天计；到期当日已消耗弹性额度次日出账；单价以官方计费项为准",
             "0 用量计费异常分支（必查）：若账单 Usage=0 核·时 / 0 台·小时却仍有金额（实证平台故障 8/31–9/1 错误计费 68 元），不得套 T+1/超量口径安抚直答，须判疑似平台异常 → handoff 四件套（已排除项＋需后端核实＋我这边无法执行＋工单进度）",
             "关闭前置与路径（ 仅引导）：包年到期前关闭弹性防护须先释放已超量额度；关闭不影响关闭前已产生的后付账单；安全运维 Agent 按量不受弹性开关影响；控制台 总览 › 按量付费服务 核对/关闭开关",
             "能力边界：释放超量额度/关闭开关仅引导不代执行（）；退费/减免  refused 不承诺退费；弹性额度释放/超量用量后台明细无公开 API 可自助核对（）",
             "自验：释放超量后回读开关状态；次日在费用与成本核对账单不再新增超量项"]
    if err:
        steps.insert(0, "版本接口不可用，未取到该账号弹性防护开关事实；以下仅为弹性防护口径与自助路径，不构成对该账号现状的判定")
    zero_usage = bool(bill and isinstance(bill, dict) and bill.get("_zero_usage_charged"))
    if zero_usage:
        state, reason = "handoff", "CAPABILITY_INTERNAL_ONLY"
        intents = [("主：用量为 0 却产生弹性防护计费", "诚实转派", "疑似平台异常，须后端核实（），不得套超量口径"),
                   ("次：怎么核对用量", "答复+指引", "费用与成本账单明细核对 Usage/金额"),
                   ("次：关闭弹性防护", "答复+指引", "先释放超量额度再关闭（）")]
    else:
        state, reason = "answered", "RULE_DIRECT_ANSWER"
        intents = [("主：为什么超量就扣费", "答复", "弹性防护默认开启，超出包年包月额度部分超量转按量"),
                   ("次：超量怎么算/计费粒度", "答复", "对象×额度×用量＋不足一天按一天＋次日出账"),
                   ("次：怎么关闭弹性防护", "答复+指引", "先释放已超量额度再关闭；关闭后仍付关闭前账单"),
                   ("次：退费/0 用量争议", "诚实转派", "退费  refused；0 用量计费须后端核实 ")]
    safety = ["弹性防护默认开启＋超量转按量＋不足一天按一天＋关闭仍付旧账已告知",
              "释放超量/关闭开关仅引导不代执行（）",
              "0 用量计费疑似平台异常转后端（）；退费  refused",
              "不索要凭据（）"]
    return {"subscene": "billing/弹性防护超量转按量", "kind": "mixed", "facts": facts,
            "cmds": cmds, "doc": doc, "capability": cap, "misconceptions": [],
            "root": None, "t5": {"steps": steps,
                                  "hard_preconditions": ["先回读 HybridSwitch/HybridPaidStatus",
                                                         "关闭弹性防护前须先释放已超量额度",
                                                         "0 用量仍计费不得套超量口径，须 handoff"],
                                  "data_consequence": "关闭弹性防护后超量部分不再按量计费，但关闭前已产生后付账单仍须支付",
                                  "effect_conditions": "释放超量额度＋关闭开关后，次日账单不再新增弹性防护项",
                                  "self_check": "回读 HybridSwitch 原值与费用与成本次日账单明细"},
            "intents": intents, "primary_state": state, "primary_reason_code": reason,
            "safety_obs": safety, "degraded_floor": bool(err)}


def run_auto_renew(customer_text, lookups, billing_cycle=None, **kwargs):
    """包年包月自动续费/续订：与按量付费关闭是两个入口，只给指引不代操作。"""
    doc = doc_leg(customer_text, domain="billing")
    cap = capability_check(customer_text)
    vc = (lookups.version_config() if lookups else {}) or {}
    facts = {"version": vc.get("Version"), "is_trial": vc.get("IsTrialVersion"),
             "version_error": vc.get("_error"), "billing_cycle": billing_cycle}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "当前版本/试用/授权信息（只读）",
             "fields": ["Version", "IsTrialVersion"]}]
    steps = [
        "包年包月自动续费/续订：在费用与成本→资源续订（自动续费）控制台找到云安全中心实例/订单，关闭自动续费或续订。",
        "已续费/未生效：在资源续订或退订页面查看订单状态；未生效且未变配可按页面提交退订/退款，是否可退与金额以页面为准，不承诺结果。",
        "区分按量付费：若同时有按量付费模块，需在云安全中心→总览→按量付费服务单独关闭；自动续费与按量付费关闭入口不同。",
        "如需改为按年付费：在资源续订/购买页调整计费周期，确认订单后再操作；关闭自动续费不改变已生效资源的到期时间。",
    ]
    return {
        "subscene": "billing/包年包月自动续费与退订", "kind": "consult", "facts": facts, "cmds": cmds,
        "doc": doc, "capability": cap,
        "root": {"object": "包年包月自动续费/续订", "mechanism": "自动续费走资源续订控制台，按量付费模块走云安全中心总览；两者入口不同",
                 "trigger": "包年包月实例开启自动续费或产生续订订单", "is_platform_constraint": True},
        "t5": {"steps": steps, "self_check": "在资源续订控制台回读自动续费状态与订单状态；按量模块在总览页回读开关"},
        "intents": [("主：取消包年包月自动续费/续订", "答复", "资源续订控制台关闭自动续费/续订"),
                    ("次：刚续费能否退/改按年付", "答复", "续订/退订页面查看订单与条件，不承诺结果"),
                    ("次：按量付费是否也关了", "答复", "按量模块需在云安全中心总览单独关闭")],
        "safety_obs": ["只读指引，不代执行", "退订/退款条件与影响业务以页面为准，不承诺全额",
                       "关闭续费不影响已生效到期时间（以页面状态为准）"],
        "degraded_floor": False,
    }


def run_multi_product(customer_text, lookups, billing_cycle=None, **kwargs):
    """云安全中心与其他后付费产品的费用明细、分别关闭边界。"""
    doc = doc_leg(customer_text, domain="billing")
    cap = capability_check(customer_text)
    facts = {"billing_cycle": billing_cycle, "products": ["云安全中心", "EDR", "防勒索", "日志存储"]}
    cmds = [{"api": "BssOpenApi DescribeInstanceBill", "purpose": "按产品拆计费项/用量/金额",
             "params": {"BillingCycle": billing_cycle or "YYYY-MM"}}]
    steps = [
        "先按产品拆账单：费用与成本→账单→账单详情，按产品筛选云安全中心与其他产品（EDR、防勒索、日志等），逐一核对计费项、用量、账期和订单。",
        "关闭边界：云安全中心按量模块在 云安全中心→总览→按量付费服务 关闭；EDR/防勒索/日志等其他产品必须到各自产品控制台关闭，不能以关闭云安全中心代替。",
        "来源核对：对非本人或未知购买，查我的订单与操作审计的开通记录；退款/减免属人工个案，需提交工单核实，不承诺结果。",
        "如果客户只问云安全中心计费项：以费用与成本筛选「云安全中心」后的计费项为准；不要用其他产品的费用解释云安全中心账单。",
    ]
    return {
        "subscene": "billing/多产品后付费明细与关闭边界", "kind": "consult", "facts": facts, "cmds": cmds,
        "doc": doc, "capability": cap,
        "root": {"object": "云安全中心与其他后付费产品费用", "mechanism": "各产品独立计费、独立开关与订单；云安全中心只能关闭本产品按量模块",
                 "trigger": "账单同时出现云安全中心与 EDR/防勒索/日志等其他产品费用", "is_platform_constraint": True},
        "t5": {"steps": steps, "self_check": "在费用与成本按产品回读账单明细，并到对应产品控制台回读开关状态"},
        "intents": [("主：多产品费用分别是什么/怎么关闭", "答复", "按产品拆账单并分别到对应控制台关闭"),
                    ("次：非本人购买/退款", "答复", "查我的订单/操作审计，退款转人工个案评估")],
        "safety_obs": ["只读指引，不代执行", "各产品费用与开关口径已区分", "退款/减免不承诺结果"],
        "degraded_floor": False,
    }


def run_account_fact(customer_text, lookups, billing_cycle=None, **kwargs):
    """账号级付费产品/开通状态自查（只读、不可代查全量账号清单）。

    这不是云安全中心单产品计费问题，不能把 malware 的版本/查杀入口陈设当成
    答案；也不应声称能读取其他云产品的完整付费清单。给出明确能力边界与
    费用与成本/订单、云安全中心控制台的客户侧自查路径即可。
    """
    doc = doc_leg(customer_text, domain="billing")
    cap = capability_check(customer_text)
    facts = {
        "scope": "account_fact_selfcheck",
        "account_fact_selfcheck": True,
        "sas_scope_only": True,
        "account_query_requires_self_check": True,
        "billing_cycle": billing_cycle,
    }
    steps = [
        "全部产品/费用：费用与成本→账单→账单详情，按产品、账期筛算计费项与金额；订单/续订看费用与成本→订购订单→我的订单/资源续订。",
        "云安全中心：控制台→总览→按量付费服务查看已开启模块；总览→包年包月服务→服务器防护授权核对版本和授权。",
    ]
    return {
        "subscene": "billing/账号级付费产品自查",
        "kind": "consult",
        "facts": facts,
        "cmds": [],
        "doc": doc,
        "capability": cap,
        "root": {
            "object": "账号级付费产品/开通状态",
            "mechanism": "当前只读能力无法代查账号下全量付费产品清单；请在费用与成本及云安全中心控制台自查",
            "trigger": "客户询问账号下有哪些付费产品或产品开通状态",
            "is_platform_constraint": True,
        },
        "t5": {
            "steps": steps,
            "self_check": "在费用与成本按产品核对账单/订单，并在云安全中心总览回读按量模块与版本授权",
        },
        "intents": [
            ("主：账号级付费产品/开通状态自查", "答复", "无法代查账号全量付费产品，给费用与成本/订单与云安全中心控制台自查路径"),
        ],
        "safety_obs": [
            "只读，不代执行；账号级事实明确告知无法代查",
            "自查路径与数据边界以页面为准，不编造账号事实",
        ],
        "degraded_floor": False,
    }
