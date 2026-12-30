#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S9/跨地域迁移（P3 计费视角；44号链；W2.6）。不补差价；退订重购计费后果。"""
import re
from _anchors import cite
from _intents import dispose
from areas._bill_common import locate, money_boundary

SCENE = "migrate/跨地域迁移"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "跨地域迁移的计费与退款", "mechanism": None, "trigger": None, "confidence": "confirmed"}
    me = locate(client, iid, region, findings, unverified, dispositions)
    q0 = str(ctx.get("first_question") or "")
    steps.append("轻量实例不支持直接修改地域，也不支持补差价换地域；换地域需在目标地域新建实例后迁移数据（原实例可保留，不必退订）")
    if re.search(r"不想退订|不退订|保留|重新部署", q0):
        steps.insert(0, "不想退订可保留源实例：先在控制台创建自定义镜像并复制到目标地域（快照用于先创建自定义镜像），目标地域用复制后的自定义镜像新建实例，完成数据与业务校验后再决定源实例去留；迁移校验前不要删除源数据")
    steps.append("如接受退订重购：需自行评估数据备份、活动价不恢复与公网IP变化；退订重购替代并非必须")
    docs.append(cite("K-REGION-1"))
    steps.append("退订重购计费后果：数据备份前置＋每产品每自然年一台全额额度＋活动价不恢复＋新购按当前定价＋IP会变")
    docs.append(cite("K-REFUND-1"))
    docs.append(cite("K-PROMO-1"))
    steps.append("镜像复制迁移本身免费（镜像/快照免费但占配额）；目标地域新购价格以购买页为准")
    docs.append(cite("K-SNAP-1"))
    money_boundary(steps, safety)
    dispositions.append(dispose({"text": "补差价换地域"}, skill_can=False,
                                reason_code="PRODUCT_CAPABILITY_LIMIT", reason="官方不支持"))
    dispositions.append(dispose({"text": "解释跨地域迁移计费后果"}, skill_can=True))
    root.update(mechanism="跨地域迁移计费属退订重购引导域", trigger="客户换地域计费诉求")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "success_claim": ctx.get("success_claim"),
            "customer_evidence": ctx.get("customer_evidence")}
