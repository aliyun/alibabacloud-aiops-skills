#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S5/建站与域名绑定（40号 B1–B10；W2.5a）。D类 B5 凭据红线；F2 B9 计费接口误配移除。"""
from _intents import dispose
from areas._site_common import locate, snapshot_guidance, credential_redline, guest_probe

SCENE = "site/域名绑定与注册"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器建站与域名绑定", "mechanism": None, "trigger": None, "confidence": "speculative"}
    me = locate(client, iid, region, findings, unverified, dispositions)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": docs, "unverified": unverified}
    steps.append("请客户提供环境截图/报错附件以辨明所需环境（采集步，不猜测 LNMP/宝塔）")
    steps.append("域名绑定两步：站点添加域名＋A 记录改指向；解析记录核查/修改属 S11 域名解析域")
    steps.append("证书状态凭客户附件/站点配置判定（客户自执行回贴）；HTTPS 配置属应用层引导")
    guest_probe(steps, cmds, "站点配置/证书文件/中间件类型检查（apache→.htaccess，nginx→vhost）")
    steps.append("端口冲突（如 Apache 占用 Nginx）须客内取证确认；修复属客内写仅引导")
    steps.append("目录属主与 Web 运行用户比对（客户自执行回贴）；不配计费接口（知识/采集步）")
    snapshot_guidance(client, iid, region, findings, steps, safety, unverified,
                      question=ctx.get("first_question"))
    credential_redline(steps, safety)
    steps.append("上机操作须客户官方授权表单授权；复杂站点问题转专员离线引导")
    dispositions.append(dispose({"text": "排查建站与域名绑定问题"}, skill_can=True))
    dispositions.append(dispose({"text": "修改解析记录"}, skill_can=False,
                                reason_code="CROSS_DOMAIN_DNS", reason="属 S11 域，跨子场景转接"))
    root.update(mechanism="建站与域名绑定属应用层引导域；解析属 S11、修复须客户侧执行", confidence="confirmed")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "success_claim": ctx.get("success_claim"),
            "customer_evidence": ctx.get("customer_evidence")}
