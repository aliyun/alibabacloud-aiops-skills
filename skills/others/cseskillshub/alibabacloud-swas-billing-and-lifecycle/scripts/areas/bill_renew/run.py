#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S8/续费与价格（43号 B1–B10；W2.6）。F2-A B1 续费取数据建议＝知识步。"""
from _anchors import cite
from _intents import dispose
from areas._bill_common import locate, internal_gap, money_boundary

SCENE = "billing/续费与价格"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器续费与价格", "mechanism": None, "trigger": None, "confidence": "confirmed"}
    api_facts = {}
    me = locate(client, iid, region, findings, unverified, dispositions, api_facts=api_facts)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": docs, "unverified": unverified,
                "api_facts": api_facts}
    steps.append("续费入口：控制台实例列表→续费（或费用中心续费管理）；价格以续费页实时展示为准")
    steps.append("自动续费：设置后次日生效，到期前9天开始扣款，失败次日续扣至到期前1天（官方口径）")
    docs.append(cite("K-RENEW-1"))
    steps.append("到期前建议先备份/取回数据；到期立刻停服无法登录，第16天释放且快照镜像一并释放不可恢复")
    docs.append(cite("K-EXPIRE-1"))
    steps.append("请确认实例规格族（通用型/容量型等）以核对续费档位（采集步）；续费操作卡点请提供截图")
    internal_gap(steps, dispositions, unverified, "会员账号欠费状态与续费优惠明细")
    money_boundary(steps, safety)
    dispositions.append(dispose({"text": "代客续费"}, skill_can=False,
                                reason_code="COMMERCIAL_SELF_SERVICE", reason="续费属金融动作客户本人操作"))
    dispositions.append(dispose({"text": "解释续费规则与价格口径"}, skill_can=True))
    root.update(mechanism="续费属规则直答＋自助引导域；价格以页面实时为准", trigger="客户续费诉求")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"),
            "customer_evidence": ctx.get("customer_evidence")}
