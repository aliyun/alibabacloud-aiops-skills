#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S3/网站服务访问不通（38号 B1–B10；W2.4c；非路由键转正）。

分层：解析指向（B11 同口径）→ 80/443 放行 → 本地探测 → 资源水位 → 跨域转 S5/S11。
"""
from _anchors import cite
from _intents import dispose
from areas._perf_common import locate_instance, state_gate_block, internal_gap, monitor, values, GB
from areas.bandwidth.run import _alidns_records
from areas._connect_common import port_check, tcp_probe
from _reply_facts import classify_error, fact_result, instance_fact

SCENE = "bandwidth/网站服务访问不通"


def run(client, ctx):
    iid = ctx.get("instance_id")
    region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器网站访问链路", "mechanism": None, "trigger": None,
            "confidence": "speculative"}
    api_facts = {}
    me, _ = locate_instance(client, iid, region, findings, unverified, dispositions, api_facts=api_facts)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety, "docs": docs,
                "unverified": unverified, "api_facts": api_facts}
    api_facts["instance"] = instance_fact(me)
    if state_gate_block(me, findings, steps, safety, docs, dispositions, root, "网站访问症状"):
        docs.append(cite("K-EXPIRE-1"))
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety,
                "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts}
    pub = me.get("PublicIpAddress")
    # 解析指向
    domain = ctx.get("domain") or (ctx.get("facts") or {}).get("domain")
    if domain:
        recs = _alidns_records(client, domain)
        if recs.get("_error"):
            state = recs.get("_state") or classify_error(recs.get("_error"))
            api_facts["dns"] = fact_result(state, {})
            unverified.append("解析记录只读核查（alidns 不可用：" + str(recs["_error"]) + "）")
            steps.append(f"请本地 dig {domain} 回贴解析结果，核对是否指向本实例公网IP {pub}")
        else:
            ips = recs["ips"]
            state = recs.get("_state") or ("ok" if recs.get("complete", True) else "partial")
            api_facts["dns"] = fact_result(state, {
                "domain": domain, "a_records": ips,
                "matches_instance": (pub in ips) if (pub and ips) else None})
            findings.append(f"域名 {domain} A记录：{', '.join(ips) if ips else '无'}")
            if pub and ips and pub not in ips:
                root.update(mechanism="域名解析未指向本实例公网IP，请求未到达轻量服务器",
                            trigger="解析指向其他资源", confidence="confirmed")
                steps.append("解析指向错误转 S11 域名解析子场景；轻量侧重启无效")
                dispositions.append(dispose({"text": "修正解析指向"}, skill_can=False,
                                            reason_code="CROSS_DOMAIN_DNS", reason="属 S11 域"))
    # 端口与探测
    for port in ("80", "443"):
        port_check(client, iid, region, port, ctx.get("client_cidr"), findings, steps, safety, unverified, cmds, ctx=ctx)
    if pub:
        pr = tcp_probe(pub, 80)
        findings.append(f"支持侧本地 TCP 探测 {pub}:80 " + ("可达" if pr["reachable"] else f"不可达（{pr.get('reason')}）"))
        if pr["reachable"]:
            steps.append("端口可达而网站不通→收敛应用层（Web 服务/站点配置/证书）：转 S5 建站与应用部署链")
            dispositions.append(dispose({"text": "排查网站应用层错误"}, skill_can=False,
                                        reason_code="CROSS_DOMAIN_APP", reason="应用层属 S5 域"))
    # 资源排除
    d_cpu, pts_cpu = monitor(client, iid, "CPU_UTILIZATION", region)
    vc = values(pts_cpu)
    if d_cpu.get("_error"):
        api_facts["monitor"] = fact_result(classify_error(d_cpu.get("_error")), {})
    elif vc:
        api_facts["monitor"] = fact_result("ok", {
            "cpu_peak_pct": round(max(vc), 2),
            "cpu_avg_pct": round(sum(vc) / len(vc), 2)})
    else:
        api_facts["monitor"] = fact_result("empty", {})
    if vc and max(vc) >= 99:
        findings.append("CPU 持续打满可致网站无响应：转 perf/CPU内存负载高 链")
    internal_gap(steps, dispositions, unverified, "平台侧链路后台核查")
    dispositions.append(dispose({"text": "查明网站访问不通原因"}, skill_can=True))
    if not root["mechanism"]:
        root.update(mechanism="网站访问不通根因待分层排除（解析/端口/应用/资源）", confidence="speculative")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
            "cmds": cmds, "dispositions": dispositions, "safety": safety,
            "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
