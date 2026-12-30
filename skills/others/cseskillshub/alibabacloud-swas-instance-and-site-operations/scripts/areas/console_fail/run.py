#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S12/控制台操作失败（47号；W2.5c）。地域选择核对＋产品归属＋订单/后台 GAP。"""
from _intents import dispose
from areas._site_common import locate

SCENE = "console/控制台操作失败"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器控制台操作", "mechanism": None, "trigger": None, "confidence": "speculative"}
    me = locate(client, iid, region, findings, unverified, dispositions)
    if me:
        findings.append(f"实例实际地域 {me.get('RegionId')}；请核对控制台左上角地域选择是否一致")
        steps.append("控制台看不到实例：先核实地域选择与登录账号是否为购买账号（产品归属：轻量≠ECS，入口不同）")
    steps.append("控制台看不到实例：请在轻量应用服务器控制台左上角切换地域到实例所在地域，并确认登录的是购买账号（轻量≠ECS 入口不同）")
    steps.append("请提供现象描述与截图附件（采集步）；控制台前端异常可先换浏览器/无痕模式对照")
    steps.append("订单记录与后台实例状态核实属内部能力，公开接口不可查部分转离线工单后端排查（诚实升级）")
    steps.append("若已转离线工单：请在控制台—工单—我的工单查看处理进度并回复；在线会话关闭/超时自动确认不等于问题已解决，请以工单回复与复测结果为准")
    dispositions.append(dispose({"text": "核实订单与后台状态"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_INTERNAL_ONLY", reason="订单/后台明细属内部账务"))
    dispositions.append(dispose({"text": "解释控制台操作路径"}, skill_can=True))
    unverified.append("控制台前端报错具体原因（截图取证）")
    root.update(mechanism="控制台找不到实例/操作失败先核对地域、账号与产品归属，再按前端/后台分流", confidence="speculative")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "success_claim": ctx.get("success_claim"),
            "customer_evidence": ctx.get("customer_evidence")}
