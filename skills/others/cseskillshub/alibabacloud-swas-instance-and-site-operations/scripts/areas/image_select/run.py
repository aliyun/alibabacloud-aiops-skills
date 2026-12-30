#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S6/系统镜像选择（41号 B1–B10；W2.5a）。F2-A B2/B6/B7/B9 知识/采集步不配接口。"""
import json

from _intents import dispose
from areas._site_common import locate

SCENE = "image/系统镜像选择"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器系统镜像选择", "mechanism": None, "trigger": None, "confidence": "confirmed"}
    api_facts = {}
    me = locate(client, iid, region, findings, unverified, dispositions)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": docs, "unverified": unverified}
    imgs = client.run("ListImages", {"RegionId": region}, region=region)
    if imgs.get("_error"):
        unverified.append("公共镜像列表（接口失败）")
    else:
        names = [i.get("ImageName") for i in (imgs.get("Images") or [])][:12]
        api_facts["images"] = {"public_count": len(imgs.get("Images") or [])}
        findings.append(f"地域 {region} 公共镜像（部分）：{', '.join(n for n in names if n)}")
    steps.append("SWAS 支持 Windows Server 镜像（知识口径）；活动页无 Windows 选项属活动套餐限制，非产品不支持")
    steps.append("地域边界：镜像列表按地域展示；境外地域与内地镜像供应存在差异（采集客户场景后澄清）")
    steps.append("低占用版本建议按客户截图配置给出（知识建议）；请客户提供场景描述与报错附件（采集步）")
    steps.append("核实实例请提供订单号或实例ID（采集步，不配计费接口）")
    dispositions.append(dispose({"text": "解释镜像选择与地域/活动边界"}, skill_can=True))
    root.update(mechanism="镜像选择属规则直答域；活动/地域边界按官方口径澄清", trigger="客户对镜像供应有疑问")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
