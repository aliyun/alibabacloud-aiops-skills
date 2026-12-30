#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S8/购买与优惠资格（43号 B1–B10；W2.6）。F2-A B4/B9；活动资格内部 GAP。"""
import re
from _anchors import cite
from _intents import dispose
from areas._bill_common import locate, internal_gap, money_boundary

SCENE = "billing/购买与优惠资格"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器购买与优惠资格", "mechanism": None, "trigger": None, "confidence": "confirmed"}
    api_facts = {}
    me = locate(client, iid, region, findings, unverified, dispositions)
    q0 = str(ctx.get("first_question") or "")
    if re.search(r"选错地域|买错.*地域|首尔|韩国|北京.*首尔|买下来是北京", q0):
        root.update(object="误选地域的轻量实例处理", mechanism="已创建的轻量实例不支持直接修改地域；如需首尔实例需在首尔地域重新购买并迁移数据", confidence="confirmed")
        steps = ["已创建的轻量实例不支持从北京直接改到首尔；如需首尔地域实例，请在首尔重新购买并迁移业务数据（可用自定义镜像复制到首尔后新建实例）。",
                 "原北京实例请先核对是否满足退订条件：在费用中心退订页查看可退金额与规则，提前备份数据；如不满足退订也可保留原实例至到期。",
                 "迁移前请确认目标地域库存与镜像复制支持；公网IP会变化，迁移校验通过前不要删除原数据。"]
        dispositions = [dispose({"text": "解释买错地域的迁移与退订路径"}, skill_can=True),
                        dispose({"text": "代客退订或新购实例"}, skill_can=False,
                                reason_code="COMMERCIAL_SELF_SERVICE", reason="退订/新购需客户本人操作")]
        safety = ["退订不可逆且活动资格可能不恢复；重新购买与迁移前先备份数据。"]
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "api_facts": api_facts,
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
    steps.append("活动价（如首购特惠）仅限新购首年；续费按正常定价，不支持活动价续费（官方口径）")
    docs.append(cite("K-PROMO-1"))
    steps.append("请提供实例ID/订单号与同地域截图以核对购买信息（采集步，不配计费接口）")
    steps.append("新购价格可用 DescribePrice 询价（OrderType=Buy）；活动资格判定无公开接口")
    if region and me:
        price = client.run("DescribePrice", {"RegionId": region, "CommodityType": "Server",
                                             "PlanId": me.get("PlanId") or "swas.s.c2m2s40b1.linux",
                                             "Period": 1, "OrderType": "Buy"}, region=region)
        if not price.get("_error"):
            p = (price.get("PriceInfo") or {}).get("Price") or {}
            api_facts["price"] = {"original": p.get("OriginalPrice"), "trade": p.get("TradePrice"),
                                  "currency": p.get("Currency")}
            findings.append(f"新购询价（只读，非活动价）：原价 {p.get('OriginalPrice')} / 交易价 {p.get('TradePrice')} {p.get('Currency')}")
        else:
            unverified.append("新购询价（接口失败）")
    else:
        unverified.append("新购询价（未定位实例/地域，跳过询价）")
    internal_gap(steps, dispositions, unverified, "活动优惠资格与首购属性核查")
    steps.append("优惠争议/加急诉求：转商务经理核实（手机号等个人信息仅转述专员通道，技能不存储）")
    money_boundary(steps, safety)
    dispositions.append(dispose({"text": "恢复活动优惠资格"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_INTERNAL_ONLY", reason="资格恢复属内部营销审批"))
    dispositions.append(dispose({"text": "解释购买与优惠规则"}, skill_can=True))
    root.update(mechanism="购买优惠属规则直答域；资格判定内部不可查", trigger="客户优惠资格诉求")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
