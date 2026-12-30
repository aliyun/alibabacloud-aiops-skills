#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S1/无法登录泛诉（36号 B1–B10；W2.4b；错例最多，triage 入口）。

F2-A：B3/B6 知识步不配接口；F3：B7/B8 后台资源查看→GAP＋只读替代；internal B5 系统引导状态→handoff。
"""
import json

from _anchors import cite
from _intents import dispose
from areas._perf_common import (monitor, values, locate_instance, state_gate_block,
                                reboot_guidance, internal_gap, GB)
from areas._connect_common import (port_check, tcp_probe, credential_discipline,
                                   snapshot_before_risk, rescue_guidance)
from _reply_facts import monitor_fact_result

SCENE = "connect/无法登录泛诉"


def run(client, ctx):
    iid = ctx.get("instance_id")
    region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器远程登录链路", "mechanism": None, "trigger": None,
            "confidence": "speculative"}
    api_facts = {}
    me, _ = locate_instance(client, iid, region, findings, unverified, dispositions, api_facts=api_facts)
    if not me:
        steps.append("请提供实例ID（32位）或公网IP与地域以定位实例")
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety, "docs": docs,
                "unverified": unverified, "api_facts": api_facts}
    if state_gate_block(me, findings, steps, safety, docs, dispositions, root, "登录症状"):
        docs.append(cite("K-EXPIRE-1"))
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety,
                "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts}
    spec = me.get("ResourceSpec") or {}
    pub = me.get("PublicIpAddress")
    findings.append(f"实例 Running 确认；公网 {pub}；规格 {spec.get('Cpu')} 核/{spec.get('Memory')} GiB")

    # 资源水位只读排除（B7/B8 的公开替代；后台明细仍 GAP）
    d_cpu, pts_cpu = monitor(client, iid, "CPU_UTILIZATION", region)
    d_mem, pts_mem = monitor(client, iid, "MEMORY_ACTUALUSEDSPACE", region)
    vc, vm = values(pts_cpu), values(pts_mem)
    if vc and max(vc) >= 99:
        findings.append(f"近24h CPU 峰值 {round(max(vc),2)}%：资源打满可致无法登录，转 perf/CPU内存负载高 链")
    if vm and spec.get("Memory") and max(vm) / GB >= 0.95 * float(spec["Memory"]):
        findings.append("内存贴顶：内存溢出可致系统无响应；swap/升配建议见性能轴（知识口径，不在此硬判）")
    mfields, merrs = {}, []
    if vc:
        mfields["cpu_peak_pct"] = round(max(vc), 2)
        mfields["cpu_avg_pct"] = round(sum(vc) / len(vc), 2)
    if vm:
        mfields["mem_peak_gib"] = round(max(vm) / GB, 2)
    for d, label in ((d_cpu, "CPU"), (d_mem, "内存")):
        if d.get("_error"):
            merrs.append(d["_error"])
            unverified.append(f"{label}监控（接口失败）")
    api_facts["monitor"] = monitor_fact_result(mfields, merrs)
    internal_gap(steps, dispositions, unverified, "后台资源占用明细与系统引导状态")

    # 端口与本地探测（按登录方式）
    method = (ctx.get("facts") or {}).get("login_method") or "ssh"
    port = "3389" if method == "rdp" else "22"
    port_check(client, iid, region, port, ctx.get("client_cidr"), findings, steps, safety, unverified, cmds, ctx=ctx)
    if pub:
        pr = tcp_probe(pub, port)
        findings.append(f"支持侧本地 TCP 探测 {pub}:{port} " + ("可达" if pr["reachable"] else f"不可达（{pr.get('reason')}）"))
        cmds.append(cmd_record_probe(f"本地 telnet/nc {pub} {port}（支持侧只读探测）", pr))
        if pr["reachable"]:
            steps.append("端口可达仍登录失败→收敛凭据/服务配置/客户侧环境；按登录方式转对应链（SSH/Workbench/Windows/密码重置）")
    credential_discipline(steps, safety)
    snapshot_before_risk(client, iid, region, findings, steps, safety, unverified,
                           question=ctx.get("first_question"))
    reboot_guidance(steps, safety, dispositions)
    rescue_guidance(steps)
    steps.append("上机排查须客户在官方授权表单授权；授权后核查仍无公开接口的部分转后端")
    dispositions.append(dispose({"text": "查明无法登录原因"}, skill_can=True))
    if not root["mechanism"]:
        root.update(mechanism="登录失败根因待分层排除（状态/资源/端口/凭据/客户侧）；当前证据不足以定因",
                    confidence="speculative")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
            "cmds": cmds, "dispositions": dispositions, "safety": safety,
            "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}


def cmd_record_probe(label, pr):
    from _report import cmd_record
    return cmd_record(label, True, "local-probe", output=json.dumps(pr, ensure_ascii=False))
