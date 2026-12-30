#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S9/升级到ECS（P3 计费视角；44号链；W2.6）。退款前置＋新购询价＋跨产品转接。"""
import re
from _anchors import cite
from _intents import dispose
from areas._bill_common import locate, money_boundary

SCENE = "migrate/升级到ECS"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量升级到 ECS 的计费与退款", "mechanism": None, "trigger": None, "confidence": "confirmed"}
    q0 = str(ctx.get("first_question") or "")
    me = locate(client, iid, region, findings, unverified, dispositions)
    if re.search(r"退掉|退订|买错|退款|能不能退|能退|退了吗|退费", q0):
        root.update(object="轻量退订与重购 ECS", mechanism="轻量能否退订以费用中心退订页为准；需要 ECS 需重新购买", trigger="客户想退掉轻量重买 ECS")
        steps = ["能否退订直接看这里：阿里云控制台→费用与成本→退订/退款页选中该轻量实例，页面会显示是否支持自助退订与可退金额（受新购时限/活动规则约束）；核对实例ID、地域、订单号后由您本人提交。",
                 "退订前请将需保留的数据另行备份到实例之外（快照/镜像可能随实例释放）；如仍需 ECS，可先在目标 ECS 购买页确认优惠与镜像资格并验证迁移后再退旧机，我这边仅提供指引、不能代提交。"]
        dispositions = [dispose({"text": "解释退订与重购ECS路径"}, skill_can=True),
                        dispose({"text": "代客提交退订或购买ECS"}, skill_can=False, agent_can=True,
                                reason_code="COMMERCIAL_SELF_SERVICE", reason="退订/新购需客户本人操作，不代提交")]
        safety = ["退订前先另行备份数据并核对释放范围；退订资格与可退金额以退订页为准。"]
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "success_claim": ctx.get("success_claim"),
                "customer_evidence": ctx.get("customer_evidence")}
    steps.append("轻量不支持直接变更为 ECS：先确认目标活动 ECS 是否支持用自定义镜像新购，准备目标 ECS 并用自定义镜像共享/迁移验证业务，确认后再考虑退旧机")
    steps.append("如考虑退订重购：数据先另行备份；仅符合新购时限等条件才可能全额退订（以退订页实时判定），活动优惠资格是否恢复以活动规则为准，重购IP会变")
    docs.append(cite("K-REFUND-1"))
    docs.append(cite("K-PROMO-1"))
    steps.append("如何判断能否自助退订：费用中心→退订页选中目标轻量实例，页面会显示是否支持自助退订与可退金额；退订前先备份数据")
    steps.append("购买 ECS 优惠套餐需在购买页核对活动规则（如是否支持用自定义镜像新购及资格），具体价格与选型由 ECS 专员跟进")
    money_boundary(steps, safety)
    dispositions.append(dispose({"text": "代客退订/新购ECS"}, skill_can=False,
                                reason_code="COMMERCIAL_SELF_SERVICE", reason="金融动作客户本人操作"))
    dispositions.append(dispose({"text": "ECS选型部署跟进"}, skill_can=False, agent_can=True,
                                reason_code="CROSS_PRODUCT_HANDOFF", reason="ECS 购买/选型需转 ECS 专员跟进"))
    dispositions.append(dispose({"text": "解释升级ECS的计费后果"}, skill_can=True))
    root.update(mechanism="轻量不能直接变更为 ECS；可先准备目标 ECS 并验证迁移，再决定是否退旧机", trigger="客户转 ECS 计费诉求")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "success_claim": ctx.get("success_claim"),
            "customer_evidence": ctx.get("customer_evidence")}
