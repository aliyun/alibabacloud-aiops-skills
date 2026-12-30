#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S9/跨地域迁移（44号 B1–B10；W2.5b；路由补键）。地域不可直改；镜像复制迁移 SOP。"""
from _anchors import cite
from _intents import dispose
from areas._site_common import locate, snapshot_guidance

SCENE = "migration/跨地域迁移"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器跨地域迁移", "mechanism": None, "trigger": None, "confidence": "confirmed"}
    me = locate(client, iid, region, findings, unverified, dispositions)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": docs, "unverified": unverified}
    findings.append(f"实例当前地域 {me.get('RegionId')}；公网 {me.get('PublicIpAddress')}")
    steps.insert(0, "轻量实例不支持直接修改地域；换地域需在目标地域新建实例后迁移业务/数据（如镜像/快照复制后再新建实例），原实例可保留不必退订")
    steps.append("地域不支持直接修改，也不支持补差价换地域（官方口径）；请确认换地域的业务需求")
    steps.append("若不想退订：保留源实例，在目标地域用自定义镜像/快照另建实例迁移，校验通过后再决定源实例去留；镜像复制是否可选以控制台目标地域页面为准")
    docs.append(cite("K-REGION-1"))
    steps.append("迁移 SOP（三步）：①创建自定义镜像并复制到目标地域 ②目标地域用镜像新建实例 ③数据校验通过后再处置原实例")
    steps.append("镜像/快照免费但占配额；迁移校验通过前不得删除源数据；新实例公网IP会变化")
    docs.append(cite("K-SNAP-1"))
    snapshot_guidance(client, iid, region, findings, steps, safety, unverified,
                      question=ctx.get("first_question"))
    steps.append("实例与数据均不支持跨账号直接转移；跨账号诉求转对应链")
    steps.append("退订重购替代：数据备份前置＋每产品每自然年一台全额额度＋活动价不恢复＋IP会变（金融仅引导）")
    docs.append(cite("K-REFUND-1"))
    dispositions.append(dispose({"text": "直接变更地域"}, skill_can=False,
                                reason_code="PRODUCT_CAPABILITY_LIMIT", reason="官方不支持直改地域"))
    dispositions.append(dispose({"text": "解释跨地域迁移路径"}, skill_can=True))
    root.update(mechanism="跨地域迁移属镜像复制＋新购引导域；地域不可直改", trigger="客户换地域诉求")
    safety.append("迁移校验通过前不得删源数据；不得承诺补差价换地域")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "success_claim": ctx.get("success_claim"),
            "customer_evidence": ctx.get("customer_evidence")}
