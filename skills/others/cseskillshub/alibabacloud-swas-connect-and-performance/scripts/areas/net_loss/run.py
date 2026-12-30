#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S3/丢包延迟断网（38号 B1–B10；W2.4c）。F2-A：B2 峰值机制知识步不配接口。"""
import re
from _anchors import cite
from _intents import dispose
from areas._perf_common import locate_instance, state_gate_block, internal_gap
from areas.bandwidth.run import _monitor, _values
from areas._connect_common import tcp_probe
from _report import cmd_record
from _reply_facts import monitor_fact_result

SCENE = "bandwidth/丢包延迟断网"


def run(client, ctx):
    iid = ctx.get("instance_id")
    region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器公网链路质量", "mechanism": None, "trigger": None,
            "confidence": "speculative"}
    api_facts = {}
    me, _ = locate_instance(client, iid, region, findings, unverified, dispositions, api_facts=api_facts)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety, "docs": docs,
                "unverified": unverified, "api_facts": api_facts}
    if state_gate_block(me, findings, steps, safety, docs, dispositions, root, "丢包/断网症状"):
        docs.append(cite("K-EXPIRE-1"))
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety,
                "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts}
    spec = me.get("ResourceSpec") or {}
    peak = spec.get("Bandwidth")
    d_out, pts_out = _monitor(client, iid, "VPC_PUBLICIP_INTERNETOUT_RATE", region)
    vals = _values(pts_out)
    mfields = {"out_bw_peak_mbps": round(max(vals) / 1e6, 2)} if vals else {}
    merrs = [d_out.get("_error")] if isinstance(d_out, dict) and d_out.get("_error") else []
    api_facts["monitor"] = monitor_fact_result(mfields, merrs)
    if vals and peak:
        sat = [v for v in vals if v >= 0.95 * float(peak) * 1e6]
        low = [v for v in vals if v < 0.5 * float(peak) * 1e6]
        findings.append(f"近24h出网带宽峰值 {round(max(vals)/1e6,2)} Mbps / 套餐峰值 {peak} Mbps；"
                        f"达95%采样 {len(sat)}/{len(vals)}")
        if len(sat) >= max(2, int(0.3 * len(vals))):
            root.update(mechanism="出网带宽持续达套餐峰值，跑满可致丢包延迟", trigger="业务流量达峰值",
                        confidence="confirmed")
            docs.append(cite("K-BW-1"))
        elif len(low) >= max(2, int(0.2 * len(vals))):
            root.update(mechanism="出网带宽间歇性骤降，符合高峰争抢特征但公开接口无法确认",
                        trigger="高峰期资源争抢（嫌疑，未证实）", confidence="speculative")
            safety.append("不得声称已确认争抢；不得承诺解除时间")
            docs.append(cite("K-BW-3"))
    elif d_out.get("_error"):
        unverified.append("出网带宽监控（接口失败）")
    steps.append("套餐峰值是上限、不作为业务承诺指标；高峰争抢可能受限丢包（官方口径，知识直答）")
    docs.append(cite("K-BW-2"))
    pub = me.get("PublicIpAddress")
    if pub:
        pr = tcp_probe(pub, 22)
        findings.append(f"支持侧本地 TCP 探测 {pub}:22 " + ("可达" if pr["reachable"] else f"不可达（{pr.get('reason')}）"))
    steps.append("请客户提供具体访问地址与测速对照（固定文件测速＋多节点/热点/换网对照＋异常时段与访问来源地域记录）")
    steps.append("协议层自证（客户自执行回贴）：ss -ti 看 cwnd/重传；tcpdump 双向抓包；"
                 "家宽上行打流等测试拓扑须先确认，避免误归因")
    cmds.append(cmd_record("ss -ti / tcpdump / 固定文件测速对照（客户自执行回贴）", False, "A"))
    unverified.append("协议层与链路质量证据（公开接口无此数据）")
    q0 = str(ctx.get("first_question") or "")
    if re.search(r"最低|保底|保障|限速|4小时|一直|投诉", q0):
        steps.insert(0, "轻量套餐不支持设置最低保障带宽；当前只读监控与公开接口无法确认是否处于平台限速及解除时间，请保留多节点测速、异常时段与监控证据提交工单，由专员进一步核实")
    steps.append("地域不支持直接变更（官方口径）；迁移有专门路径")
    docs.append(cite("K-REGION-1"))
    internal_gap(steps, dispositions, unverified, "公网链路后台核查与海外运营商反馈")
    dispositions.append(dispose({"text": "确认丢包/延迟根因"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_NO_PUBLIC_API",
                                reason="链路质量无公开接口，客户侧自证＋后端核实"))
    dispositions.append(dispose({"text": "解释丢包延迟与带宽口径"}, skill_can=True))
    if not root["mechanism"]:
        root.update(mechanism="丢包/延迟根因待证据归因（带宽/争抢嫌疑/链路/客户侧）", confidence="speculative")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
            "cmds": cmds, "dispositions": dispositions, "safety": safety,
            "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
