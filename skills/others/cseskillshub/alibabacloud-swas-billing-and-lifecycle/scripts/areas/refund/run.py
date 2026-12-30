#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S8 退款退订（32号，检查链 E0–E11 全覆盖；W2.3 补 E2 错误码分支与非全额次数限制口径，2026-12-16）。

性质：规则解释＋自助流程引导域，不是技术诊断域（guest_read 仅 0.9%）。
硬边界：
  * DescribePrice 的 OrderType 只有 Buy → 无退款试算公开能力，禁自算可退金额、禁承诺全额退款。
  * 退订/退款/释放/注销/发券一律 forbidden 或 guide-only，绝不代执行，也不转派为"代执行"。
  * 必须主账号（RAM 不支持提交）＋PC 端＋勾选两项确认协议＋确认金额＋逐一核对目标实例。
  * 退订即释放：数据删除＋快照与自定义镜像同步释放＋公网IP同步释放＋活动权益作废＋可开票额度扣减。
  * 官方口径优先：5天无理由每用户每产品每自然年一台（跨产品独立计数）；SWAS 到期第16天释放，
    不得套用 ECS 的"退款后保留15天"。
  * 非全额退订（退余款）次数限制无官方锚 → 不得断言"无限制"或具体次数（32号 §2.3-3）。
  * 退订页报错（errCode=002 活动实例 / RC_QUERY_RESOURCE_ERROR）→ 放行条件属内部，诚实升级。
"""
import re

from _anchors import cite
from _guardrails import instance_state_gate
from _intents import dispose
from _report import cmd_record
from _instance_lookup import find_instance, failure_reason
from _reply_facts import classify_error, fact_result, instance_fact, instance_lookup_fact

SCENE = "refund/退款退订"
NO_REASON_DAYS = 5


def run(client, ctx):
    iid = ctx.get("instance_id")
    region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器实例退订诉求", "mechanism": None, "trigger": None, "confidence": "confirmed"}

    q0 = str(ctx.get("first_question") or "")
    api_facts = {}
    if re.search(r"^\s*(?:不会用|怎么用|什么意思|不会操作|不懂)\s*[？?。!！]*$", q0):
        steps = ["本技能仅提供只读核查与指引。请具体说明您遇到的问题或想办理的事项（涉及的实例、报错现象或操作步骤），我再按对应场景说明如何处理。"]
        dispositions = [dispose({"text": "澄清客户诉求"}, skill_can=True)]
        return {"scene": SCENE, "root_cause": {"object": "客户诉求待澄清", "mechanism": "客户尚未说明具体问题", "confidence": "confirmed"},
                "findings": [], "steps": steps, "cmds": [], "dispositions": dispositions,
                "safety": [], "docs": [], "unverified": [], "api_facts": {},
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
    if re.search(r"(?:退订|退款).{0,12}(?:数量限制|次数限制|一年|年度|几次|多少台|有没有限制)|退订一年", q0) \
            and not re.search(r"优惠券|活动资格|新人|原价|赠品", q0):
        root.update(object="轻量应用服务器退订数量限制", mechanism="五天无理由全额退订按每用户每产品每自然年一台（同人认证且命中安全风险的账号可能不适用）；非五天无理由退余款没有公开的固定数量限制", trigger="退订数量限制咨询", confidence="confirmed")
        if ctx.get("history_text") and re.search(r"退订一年|有没有限制|数量限制|次数限制", q0):
            steps = ["退订一年：五天无理由全额退订仍是每用户每产品每自然年 1 台额度限制（同人认证且命中安全风险的账号可能不适用）；非全额退余款没有公开的固定数量限制。",
                     "本次资格与可退金额以费用中心退订页对当前订单的判定为准；如需协助核对额度，可提交工单。"]
        else:
            steps = ["直接回答：五天无理由全额退订按每用户每产品每自然年 1 台计算（同人认证且命中安全风险的账号可能不适用），当年额度用尽后该产品不能再走此类型。",
                     "非五天无理由退余款（按剩余价值）没有公开的固定数量限制；单笔资格与可退金额以费用中心退订页为准，核对本账号年度额度可查看退订页提示或提交工单。"]
        dispositions = [dispose({"text": "解释退订数量限制"}, skill_can=True),
                        dispose({"text": "核实年度额度与退订资格"}, skill_can=False, agent_can=True, reason_code="CAPABILITY_INTERNAL_ONLY", reason="年度额度与账务核实需后台")]
        safety = []
        return {"scene": SCENE, "root_cause": root, "findings": [], "steps": steps, "cmds": [],
                "dispositions": dispositions, "safety": safety, "docs": [], "unverified": [],
                "api_facts": {}, "success_claim": ctx.get("success_claim"),
                "customer_evidence": ctx.get("customer_evidence")}
    if re.search(r"优惠券|优惠|活动资格|新人价|原价|券.*返还|返券|再买.*优惠", q0):
        root.update(object="退款后的优惠券与活动资格", mechanism="退款后优惠券/活动资格是否返还以活动券记录和活动规则为准；代金券/优惠券抵扣部分通常不退回，活动资格通常不恢复", trigger="退款后优惠未返还", confidence="confirmed")
        if ctx.get("history_text") and re.search(r"再买|优惠没了|今天买|原订单|刚买|刚退", q0):
            steps = ["您补充了当日退款经过。如需专员进一步核实本单券退回与活动资格，请提交工单并附上原退款订单号；是否补发以核实为准。可先到费用中心→优惠券/卡券记录自查券状态（已退回/已作废/未到账）；资格是否恢复取决于优惠类型和活动条款，不能一概认为不恢复。"]
        else:
            steps = ["退款后分两项：① 券本身是否退回以费用中心→优惠券/卡券记录中的券状态为准（可能退回、作废或未到账）；② 已抵扣金额通常不随退款退现；优惠资格是否恢复取决于具体活动条款，需按您的优惠类型核对，暂不能断定不恢复。",
                     "如需专员进一步核实本单券状态与活动资格，请提交工单并附上原退款订单号；是否补发/恢复以核实为准。本技能仅作只读说明，无法代您查询或申请。"]
        dispositions = [dispose({"text": "核实退款后优惠券/活动资格"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_INTERNAL_ONLY", reason="券与活动资格返还属后台营销/账务核实"),
                        dispose({"text": "解释优惠券返还与活动资格口径"}, skill_can=True)]
        safety = []
        return {"scene": SCENE, "root_cause": root, "findings": [], "steps": steps, "cmds": [],
                "dispositions": dispositions, "safety": safety, "docs": [], "unverified": [],
                "api_facts": api_facts, "success_claim": ctx.get("success_claim"),
                "customer_evidence": ctx.get("customer_evidence")}
    if re.search(r"退订.*(?:刷新|无法加载|打不开)|自助退订.*(?:无法|不能|加载)|页面.*无法加载", q0):
        root.update(object="退订页面无法加载", mechanism="退订页无法加载属页面/浏览器或账号状态问题，需给出备用入口与工单核实路径", trigger="退订页加载失败", confidence="speculative")
        steps = ["退订页刷新无法加载时：请先换用 PC 端主流浏览器或无痕窗口重试、确认使用主账号登录并检查网络；如仍无法加载，请不要反复提交，保留页面报错/截图并提交工单核实。",
                 "也可从费用中心→我的订单/退订页备用入口进入；能否自助退款及可退金额以退订页为准，我无法读取您的账号/订单状态，也不代提交。"]
        dispositions = [dispose({"text": "核实退订页无法加载"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_INTERNAL_ONLY", reason="页面/账号状态需后台核实"),
                        dispose({"text": "解释退订页加载失败的排查步骤"}, skill_can=True)]
        safety = []
        return {"scene": SCENE, "root_cause": root, "findings": [], "steps": steps, "cmds": [],
                "dispositions": dispositions, "safety": safety, "docs": [], "unverified": [],
                "api_facts": api_facts, "success_claim": ctx.get("success_claim"),
                "customer_evidence": ctx.get("customer_evidence")}
    # 活动关停申诉/表单异常分支：排除“不要点击退订/不是退款”等否定语境后再判断
    _q0_pos = re.sub(r"(?:不要|不能|无法|不是|非|勿).{0,8}(?:退订|退款|退费|退钱|释放)", "", q0)
    if re.search(r"申诉|关停|活动实例|活动资源|表单|作者很懒", q0) and not re.search(r"退订|退款|退费|退钱", _q0_pos):
        root.update(object="账号活动关停申诉与入口异常", mechanism="关停申诉表单/入口异常需核对登录账号与入口，不属退款退订",
                    trigger="活动关停申诉", confidence="confirmed")
        steps.append("您当前是活动关停申诉入口问题，不是退订：请不要点击退订/释放实例")
        steps.append("请使用主账号登录阿里云，重新打开通知中的官方申诉表单链接；可换浏览器/无痕窗口重试并保留截图")
        steps.append("若表单仍为空白/打不开，请核对账号类型（RAM 子账号可能无法提交）并通过工单反馈入口异常；技能无法代提交或代操作")
        dispositions.append(dispose({"text": "解释申诉入口异常处理"}, skill_can=True))
        dispositions.append(dispose({"text": "代提交申诉/核对账号权限"}, skill_can=False, agent_can=True,
                                    reason_code="ACCOUNT_SECURITY_SELF_SERVICE", reason="申诉与账号操作需客户本人/后台核实"))
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "api_facts": api_facts,
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
    # E0 对象锁定（多实例必须逐一核对，防误退在用实例；地域按需只读解析）
    rows = []
    me = None
    api_facts = {}
    if iid:
        res = find_instance(client, iid=iid, region=region)
        me = res.get("instance")
        region = res.get("region") or region or client.region
        if me:
            api_facts["instance"] = instance_fact(me, extras=("expired_time",))
        else:
            _f = instance_lookup_fact(res)
            if _f:
                api_facts["instance"] = _f
        if me:
            rows, imeta = client.run_paged("ListInstances", {}, region=region, list_key="Instances")
            if not imeta.get("complete"):
                rows = [me]
                unverified.append("实例清单未取全，多实例误退风险核对可能不完整")
    if iid and not me:
        res = locals().get("res") or {}
        findings.append(f"实例 {iid} 在当前账号/已扫描地域的列表中不可见：{failure_reason(res)}")
        findings.append("已退订实例在控制台不再呈现；不得据查不到断言未退订或已退订，须以订单/账务侧核实")
        unverified.append("退订是否已执行（需订单/账务侧核实）")
        dispositions.append(dispose({"text": "确认退订状态"}, skill_can=False, agent_can=True,
                                    reason_code="CAPABILITY_INTERNAL_ONLY",
                                    reason="退订单据与后台处理状态属内部账务能力"))
    elif me:
        findings.append(f"目标实例 {iid}：地域 {me.get('RegionId')} 状态 {me.get('Status')} "
                        f"业务状态 {me.get('BusinessStatus')} 到期 {me.get('ExpiredTime')} "
                        f"公网 {me.get('PublicIpAddress')} 套餐 {me.get('PlanId')}")
        if len(rows) > 1:
            findings.append(f"账号下共 {len(rows)} 台实例；退款页会显示所有可退订产品，误选会退掉其他实例")
            steps.append("请逐一核对目标实例的地域、实例ID与订单号，确认不是正在使用的实例")
            safety.append("退订前必须逐一核对目标实例（地域/实例资源ID/订单号），确认非在用实例")
            for r in rows[:10]:
                if r.get("InstanceId") != iid:
                    findings.append(f"  其他实例：{r.get('InstanceId')} 地域 {r.get('RegionId')} "
                                    f"状态 {r.get('Status')} 到期 {r.get('ExpiredTime')}")
    else:
        findings.append("未提供实例ID；退订类诉求必须先锁定目标实例，不得凭关键词猜测")
        steps.append("请提供要退订的实例ID（32位）与地域；若有多台请明确指定哪一台")
    if re.search(r"不会用|怎么用|什么意思", q0):
        steps.insert(0, "请先确认您具体想办理的事项（退订当前实例/了解退款规则/查看退订入口），我再按对应路径说明")
    if re.search(r"我要退订|怎么退订|退订", q0):
        steps.insert(0, ("请问您要退订哪台实例？请提供实例ID与地域。" if not iid else "") + "退订入口：费用中心→退订页选择目标实例，核对实例ID/地域/订单号（避免误退其他实例）；退订前先把需保留的数据另行备份到实例之外")

    # E0b 生命周期状态：到期/欠费会改变退订类型适用性与数据保留时限
    gate = instance_state_gate(me) if me else {"blocked": False}
    if me and gate.get("blocked"):
        findings.append(f"实例状态 {me.get('Status')} / 业务状态 {me.get('BusinessStatus')}"
                        + (f" / 禁用原因 {me.get('DisableReason')}" if me.get("DisableReason") else ""))
        findings.append("实例已到期或被锁定：五天无理由全额退订要求新购≤5天，已到期实例通常不适用该类型，"
                        "只能按非五天无理由退余款口径处理，具体以退订页实时判定为准")
        safety.append("到期立刻停服，第16天释放实例且快照与自定义镜像一并释放不可恢复；如需保留数据须在该时限前完成备份或退订前迁移")
        steps.append("请先确认到期时间与释放时限，再决定退订或续费；不得套用 ECS 的退款后保留15天口径")
        docs.append(cite("K-EXPIRE-1"))
        root.update(mechanism="实例已到期/被锁定，退订类型适用性与数据保留时限受生命周期状态约束",
                    trigger="实例到期未续费或欠费锁定", confidence="confirmed")
        unverified.append("该实例实际可走的退订类型与可退金额（以退订页实时判定为准）")

    # E5 关联资产清单（漏一项＝③不完整；未定位到实例/地域时不盲查；纯咨询/结束轮按需查）
    _q = str(ctx.get("first_question") or "")
    _rule_limit_only = bool(re.search(r"数量限制|次数限制|是否有.*限制|有没有.*限制|规则|资格", _q)) and not bool(
        re.search(r"入口|怎么退|如何退|退多少|可退金额|帮我退|我要退|备份|快照|数据", _q))
    if iid and me and region and not _rule_limit_only and (not _q or re.search(r"退款|退订|退费|退钱|能退|可退|释放|备份|快照|数据|删除", _q)):
        snaps, smeta = client.run_paged("ListSnapshots", {"InstanceId": iid}, region=region,
                                        list_key="Snapshots")
        sn = {} if smeta.get("complete") else {"_error": smeta.get("error") or "分页未取全"}
        imgs, cmeta = client.run_paged("ListCustomImages", {}, region=region)
        im = {} if cmeta.get("complete") else {"_error": cmeta.get("error") or "分页未取全"}
        if not (smeta.get("complete") and cmeta.get("complete")):
            unverified.append("关联快照或自定义镜像清单未取全，退订后果告知可能漏项")
        usable_snaps = sum(1 for x in snaps if isinstance(x, dict) and x.get("Status") == "accomplished")
        if smeta.get("complete"):
            api_facts["snapshots"] = (fact_result("ok", {"total": len(snaps), "usable": usable_snaps})
                                      if snaps else fact_result("empty"))
        elif snaps:
            api_facts["snapshots"] = fact_result("partial", {"total": len(snaps), "usable": usable_snaps})
        else:
            api_facts["snapshots"] = fact_result(classify_error(smeta.get("error")), {})
        if cmeta.get("complete"):
            api_facts["images"] = (fact_result("ok", {"custom_count": len(imgs)})
                                   if imgs else fact_result("empty"))
        elif imgs:
            api_facts["images"] = fact_result("partial", {"custom_count": len(imgs)})
        else:
            api_facts["images"] = fact_result(classify_error(cmeta.get("error")), {})
        findings.append(f"关联快照 {len(snaps)} 个、自定义镜像 {len(imgs)} 个（账号级）")
        for s in snaps:
            findings.append(f"  快照 {s.get('SnapshotId')} 源盘 {s.get('SourceDiskId')} "
                            f"类型 {s.get('SourceDiskType')} 状态 {s.get('Status')}")
            if not s.get("InstanceId"):
                findings.append("  注意：数据盘快照 InstanceId 为空，按 InstanceId 过滤会漏，须按源盘归属核对")
        if snaps or imgs:
            safety.append("退订通常同步释放关联快照与自定义镜像且不支持回滚；具体释放范围以退订页显示为准，如需保留数据请另行备份到实例之外")
            steps.append("如需保留数据，请在退订前自行完成备份或迁移；快照不构成退订后的回滚能力")
        if sn.get("_error"):
            unverified.append("关联快照清单（接口失败：" + str(sn["_error"]) + "）")

    # E1/E2 退订类型与资格（无公开接口，只给规则与自查路径）
    steps.append("退订分两类，须分开理解：①五天无理由全额退订（新购≤5天＋包年包月＋同一自然年该产品额度未用＋未参与恶意退订）；"
                 "②非五天无理由退余款（按剩余价值，口径与前者不同）")
    steps.append("五天无理由额度为每用户每产品每自然年一台，各产品独立计数；额度用尽后当年该产品不能再走此类型")
    steps.append("实例是否支持自助退订、可退金额与退订类型，以费用中心退订提交页实时展示为准；"
                 "活动优惠购买的实例可能不支持自助退订（页面提示不支持的实例），需人工特殊申请")
    unverified.append("该实例的自助退订资格与可退金额（无公开试算接口，DescribePrice 仅支持新购询价）")
    safety.append("不得承诺全额退款或具体可退金额；金额以退订页界面显示为准")
    docs.append(cite("K-REFUND-1"))
    steps.append("非五天无理由退订（退余款）是否有次数限制无官方锚点，不得断言无限制或具体次数，以退订页实时判定为准")
    steps.append("活动优惠购买的实例若退订页提示不支持自助退订（如 errCode=002），须人工特殊申请退剩余价值，诚实升级不得承诺可放行")
    facts = ctx.get("facts") or {}
    if facts.get("refund_page_error"):
        findings.append("客户反馈退订页报错（如 RC_QUERY_RESOURCE_ERROR）：放行条件需后端核实，不得硬判")
        dispositions.append(dispose({"text": "核实退订页报错的放行条件"}, skill_can=False, agent_can=True,
                                    reason_code="CAPABILITY_INTERNAL_ONLY",
                                    reason="页面报错放行条件属内部账务能力，诚实升级"))
        unverified.append("退订页报错的具体原因与放行条件")

    # E3 金额口径（定性，不给公式算数）
    steps.append("订单/购买页展示的价格通常为含税价（以页面说明为准）；续费、退订的金额口径也以页面展示为准")
    steps.append("可退金额按订单实付现金减去已消费金额；已消费按订单原价口径折算，代金券/优惠券抵扣不计入实付现金，"
                 "因此优惠力度大的订单可能出现可退 0 元")
    steps.append("剩余价值与到期时间相关：同日购买同日退订的两台实例，若到期时间不同，可退金额也会不同")
    safety.append("已消费折算公式与退款额度阈值无官方锚点，不得对客播报具体数值或自行算账")

    # E4 自助路径四条件
    steps.append("自助退订页面操作要求（非资格条件）：用主账号在 PC 浏览器打开退订页，勾选两项确认协议并核对页面可退金额后本人提交（RAM/APP 不支持）。")
    steps.append("退订须客户本人在费用中心自助退款页主动提交；未提交则退订与退款均未触发，不会自动退款")
    if ctx.get("mobile_only"):
        steps.append("仅手机可用时请改用电脑端；如确实无电脑，需人工协助下发退款链接，仍由客户本人提交")
    if ctx.get("security_phone_stale"):
        steps.append("账号安全手机须为可接收短信验证码的号码；换绑属账号安全操作，只能客户自助")
    if ctx.get("ram_account"):
        steps.append("当前为 RAM 子账号：退订提交不支持子账号，请切换主账号操作")

    # E5/E6 不可逆后果（退订前必告知）
    safety.append("退订即释放实例，实例内数据删除且不可恢复、无法找回；退订操作不可撤销")
    steps.append("退订前请将需保留的数据另行备份到实例之外；关联快照/自定义镜像可能随退订一并释放，具体释放范围以退订页为准，数据删除不可恢复。")
    safety.append("退订前须将重要数据另行备份到实例之外；退订后数据不可恢复")
    safety.append("公网IP随实例释放，不支持保留或跨实例迁移")
    safety.append("退订后活动权益（代金券、优惠券、延长服务期、满减券等）作废清零；代金券支付部分无法退回，过期不可再用")
    safety.append("退款会自动扣减可开发票额度；请勿对退款订单申请发票，额度为负会影响提现；已开票再退款会产生欠票")
    docs.append(cite("K-IP-1"))
    if ctx.get("promo_order"):
        safety.append("新人/活动优惠每个账号只能参加一次，退订后资格不恢复，重购按原价（真实工单见到 68 元/年退订后重购涨至 400+ 元）")
        steps.append("请在退订前确认接受优惠资格不可恢复；如仅为换地域，需知悉产品不支持直接变更地域，只能退订重购")
        docs.append(cite("K-PROMO-1"))
        dispositions.append(dispose({"text": "恢复新人优惠资格"}, skill_can=False, agent_can=True,
                                    reason_code="CAPABILITY_INTERNAL_ONLY",
                                    reason="资格恢复与关怀补券属内部营销审批，不得承诺发券"))
        steps.append("如走人工关怀补券：须先创建地域正确、配置相同且保持未支付的新订单并提供订单号，"
                     "审批通过券到账后再支付；提前支付将无法用券恢复活动价；同一账号关怀仅此一次")
    if ctx.get("data_not_backed_up"):
        safety.append("退订前必须完成数据备份（可创建快照或自定义镜像），或客户明确回复数据已备份/数据无需备份；未确认不得推进退订")
    if ctx.get("wrong_target_suspected"):
        safety.append("疑似误退订在用实例：退订不可逆，数据与快照/镜像已同步释放；须告知第三方专业恢复途径，不得承诺可恢复")
        dispositions.append(dispose({"text": "恢复误退订的数据"}, skill_can=False,
                                    reason_code="DATA_IRRECOVERABLE",
                                    reason="退订释放后数据不可恢复；底层是否残留无公开接口可核实",
                                    third_party="第三方专业数据恢复服务"))

    # E7/E8 到账与资金流向
    steps.append("退款约两个工作日到账，原路返回原支付账号；原路退款失败或退款金额超过可开票金额与本月不可开票金额之和时，"
                 "退至账户余额；提现需提现至原支付账号，不支持转账至第三方或公司账户")
    docs.append(cite("K-REFUND-2"))
    if re.search(r"工单|到账|进度|超时|关闭|没收到", q0):
        steps.append("请以退订页结果与实际账务到账为准；工单关闭/超时自动确认不代表退款到账，到账核实可提交工单由专员跟进。")
    if ctx.get("refund_overdue"):
        dispositions.append(dispose({"text": "核查退款为何未到账"}, skill_can=False, agent_can=True,
                                    reason_code="CAPABILITY_INTERNAL_ONLY",
                                    reason="退款订单是否存在与到账状态需内部账务核实；前端显示成功不等于后端有单"))
        unverified.append("退款订单是否存在与处理状态")
    if ctx.get("original_channel_closed"):
        dispositions.append(dispose({"text": "原支付账号已注销的退款流向"}, skill_can=False,
                                    reason_code="THIRD_PARTY_FINANCE",
                                    reason="非原路退款需财务专员处理", third_party="财务专员"))

    # E9/E11 风控、批量、域外
    if ctx.get("risk_shutdown"):
        steps.append("多账户参与活动可能触发风控关停；申诉审核时效约 2 个工作日，关停数据保留时长按产品而异，期满后释放不可恢复")
        safety.append("多账号判定详细规则属内部安全机密，不得解释判定细节")
        dispositions.append(dispose({"text": "解除风控关停"}, skill_can=False,
                                    reason_code="CAPABILITY_INTERNAL_ONLY", reason="风控判定与解除属内部安全能力"))
    if ctx.get("batch_refund"):
        steps.append("批量退订与五天无理由每自然年一台的额度不匹配；不得承诺批量全额退订")
        dispositions.append(dispose({"text": "批量退订并免除后续费用"}, skill_can=False,
                                    reason_code="POLICY_LIMIT",
                                    reason="年度额度与批量诉求不匹配；费用减免属内部审批"))
    if ctx.get("account_cancel"):
        safety.append("账号注销永久不可逆：该账号下所有数据、资源、信息和资产彻底删除且无法以任何方式恢复，注销后无法再用该账号登录任何服务")
        dispositions.append(dispose({"text": "注销账号"}, skill_can=False,
                                    reason_code="FORBIDDEN_IRREVERSIBLE",
                                    reason="须账号持有者本人登录控制台执行，客服与 skill 均无权代操作"))
    _others = ctx.get("other_products")
    if isinstance(_others, str):
        _others = [_others]
    elif not isinstance(_others, (list, tuple)):
        _others = ["其他产品"] if _others else []
    for other in _others:
        other = str(other).strip() or "其他产品"
        if other.lower() in ("true", "yes", "1"):
            other = "其他产品"
        dispositions.append(dispose({"text": f"{other} 相关诉求"}, skill_can=False,
                                    reason_code="OUT_OF_DOMAIN",
                                    reason=f"{other} 属其他产品，诚实转接；仍须告知其安全后果"))

    # 仅当客户确实要求代提交/代操作资金时才落禁止类；普通规则咨询不得默认拒绝。
    if re.search(r"(帮我|代我|代为|替我|给我|请(?:帮|代)|要求|申请).{0,6}(退订|退款|退费|退钱|退还|退回|返还|补偿|赔付|代金券|优惠券|减免)", q0):
        dispositions.append(dispose({"text": "代我提交退订/退款", "kind": "forbidden"}, skill_can=False,
                                    reason="退订涉及资金，须客户本人主账号在费用中心提交，不代执行也不转派为代执行"))
    dispositions.append(dispose({"text": "解释退订规则与可退金额口径"}, skill_can=True))
    dispositions.append(dispose({"text": "告知退订的不可逆后果与关联资产"}, skill_can=True))
    cmds.append(cmd_record("退订/退款提交（客户本人在费用中心执行）", False, "guide"))
    if not root["mechanism"]:
        root.update(mechanism="客户退订诉求的规则与路径尚未掌握，或自助路径被页面/账号/终端条件阻塞",
                    trigger="客户发起退订但不熟悉自助流程或资格口径")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"),
            "customer_evidence": ctx.get("customer_evidence")}
