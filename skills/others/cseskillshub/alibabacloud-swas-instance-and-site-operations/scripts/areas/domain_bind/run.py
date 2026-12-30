#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S11/域名绑定与注册（46号；W2.5c）。D类 B5 凭据红线；F2-A B10。"""
from _intents import dispose
from _reply_facts import classify_error, fact_result
from areas._site_common import locate, credential_redline, guest_probe, alidns_records

SCENE = "domain/域名绑定与注册"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "域名绑定与注册", "mechanism": None, "trigger": None, "confidence": "confirmed"}
    api_facts = {}
    me = locate(client, iid, region, findings, unverified, dispositions, api_facts=api_facts)
    steps.append("域名注册在阿里云域名服务自助完成；绑定＝站点添加域名＋A 记录指向实例公网IP 两步")
    steps.append("解析记录在云解析控制台添加（知识口径）；站点侧绑定按中间件配置（apache/nginx/宝塔）")
    domain = ctx.get("domain") or (ctx.get("facts") or {}).get("domain")
    if domain and me:
        recs = alidns_records(client, domain)
        if not recs.get("_error"):
            pub = me.get("PublicIpAddress")
            ips = recs["ips"]
            state = recs.get("_state") or ("ok" if recs.get("complete", True) else "partial")
            api_facts["dns"] = fact_result(state, {
                "domain": domain, "a_records": ips,
                "matches_instance": (pub in ips) if (pub and ips) else None})
            findings.append(f"域名 {domain} A记录：{', '.join(ips) if ips else '无'}；实例公网 {pub}")
            if pub and ips and pub not in ips:
                steps.append("解析未指向本实例：先改 A 记录再做站点绑定")
        else:
            api_facts["dns"] = fact_result(recs.get("_state") or classify_error(recs.get("_error")), {})
    guest_probe(steps, cmds, "站点配置/证书状态/中间件类型检查（客户自执行回贴）")
    credential_redline(steps, safety)
    steps.append("镜像恢复等操作细节请客户说明（采集步）；端口冲突（Apache 占 Nginx）须客内取证，修复仅引导")
    dispositions.append(dispose({"text": "域名绑定配置"}, skill_can=False,
                                reason_code="GUEST_CHANGE_GUIDE_ONLY", reason="站点配置仅引导"))
    dispositions.append(dispose({"text": "解释域名绑定与注册路径"}, skill_can=True))
    root.update(mechanism="域名绑定属注册＋解析＋站点配置引导域", trigger="客户域名绑定诉求")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"),
            "customer_evidence": ctx.get("customer_evidence")}
