#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S9/跨账号转移（44号 B1–B10；W2.5b；路由补键）。SWAS 不支持直转；同地域镜像共享替代。未归类 B10 不实现。"""
from _anchors import cite
from _intents import dispose
from areas._site_common import locate, snapshot_guidance

SCENE = "migration/跨账号转移"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器跨账号转移", "mechanism": None, "trigger": None, "confidence": "confirmed"}
    me = locate(client, iid, region, findings, unverified, dispositions)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": docs, "unverified": unverified}
    steps.append("请确认实例ID与源/目标账号，以及要过户的产品是轻量还是 ECS（采集步）")
    steps.append("SWAS 实例与数据不支持跨账号直接转移/过户（知识口径）；替代＝自定义镜像同地域跨账号共享＋目标账号新建实例")
    docs.append(cite("K-SHARE-1"))
    steps.append("镜像迁移容量判据：镜像容量须≤目标实例系统盘规格；新购实例公网IP会变化")
    steps.append("ECS 过户有专门文档与活动限制（活动实例过户受限）；属 ECS 侧能力，转对应产品专员")
    snapshot_guidance(client, iid, region, findings, steps, safety, unverified,
                      question=ctx.get("first_question"))
    steps.append("迁移校验通过前不得删除源数据；共享镜像免费但占配额")
    docs.append(cite("K-SNAP-1"))
    dispositions.append(dispose({"text": "跨账号直接过户SWAS"}, skill_can=False,
                                reason_code="PRODUCT_CAPABILITY_LIMIT", reason="不支持直转"))
    dispositions.append(dispose({"text": "ECS过户跟进"}, skill_can=False, agent_can=True,
                                reason_code="CROSS_PRODUCT_HANDOFF", reason="ECS 过户属对应产品专员"))
    dispositions.append(dispose({"text": "解释跨账号迁移替代路径"}, skill_can=True))
    root.update(mechanism="跨账号转移属镜像共享＋新购引导域；SWAS 不支持直转", trigger="客户过户诉求")
    safety.append("不得承诺直接过户；迁移校验前不得删源数据")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "success_claim": ctx.get("success_claim"),
            "customer_evidence": ctx.get("customer_evidence")}
