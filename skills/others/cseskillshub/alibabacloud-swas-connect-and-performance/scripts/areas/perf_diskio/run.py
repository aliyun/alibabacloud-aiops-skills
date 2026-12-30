#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S4/磁盘IO跑满（39号 §2.3 B1–B10；W2.4c；非路由键）。

F2-A：B2 swap文档/B4 atop询问/B6 重启告知＝知识步不配接口；B10 凭现象硬判→禁止。
无 BPS/延迟指标；IOPS only＋客户侧 atop/iostat 自证；跨族转 S4 性能轴。
"""
from _anchors import cite
from _intents import dispose
from areas._perf_common import (locate_instance, state_gate_block, internal_gap,
                                reboot_guidance, monitor, values, GB)
from areas._connect_common import snapshot_before_risk
from _reply_facts import monitor_fact_result

SCENE = "perf/磁盘IO跑满"


def run(client, ctx):
    iid = ctx.get("instance_id")
    region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器磁盘 IO 负载", "mechanism": None, "trigger": None,
            "confidence": "speculative"}
    api_facts = {}
    me, _ = locate_instance(client, iid, region, findings, unverified, dispositions, api_facts=api_facts)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety, "docs": docs,
                "unverified": unverified, "api_facts": api_facts}
    if state_gate_block(me, findings, steps, safety, docs, dispositions, root, "IO/夯住症状"):
        docs.append(cite("K-EXPIRE-1"))
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety,
                "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts}
    spec = me.get("ResourceSpec") or {}
    d_r, pts_r = monitor(client, iid, "DISK_READ_IOPS", region)
    d_w, pts_w = monitor(client, iid, "DISK_WRITE_IOPS", region)
    d_m, pts_m = monitor(client, iid, "MEMORY_ACTUALUSEDSPACE", region)
    vr, vw, vm = values(pts_r), values(pts_w), values(pts_m)
    if vr or vw:
        findings.append(f"近24h磁盘IOPS：读峰值 {round(max(vr),1) if vr else 0} / 写峰值 {round(max(vw),1) if vw else 0} count/s"
                        "（官方无 BPS/延迟指标，不得声称测 BPS）")
    if vm and spec.get("Memory"):
        findings.append(f"近24h内存峰值 {round(max(vm)/GB,2)} GiB / 规格 {spec.get('Memory')} GiB")
        if max(vm) / GB >= 0.95 * float(spec["Memory"]):
            findings.append("内存贴顶：内存不足可致频繁换页/IO 升高，转 perf/CPU内存负载高 链协同归因")
    mfields, merrs = {}, []
    if vr:
        mfields["disk_read_iops"] = round(max(vr), 2)
    if vw:
        mfields["disk_write_iops"] = round(max(vw), 2)
    if vm:
        mfields["mem_peak_gib"] = round(max(vm) / GB, 2)
    for d, label in ((d_r, "磁盘读IOPS"), (d_w, "磁盘写IOPS"), (d_m, "内存")):
        if d.get("_error"):
            merrs.append(d["_error"])
            unverified.append(f"{label}监控（接口失败）")
    api_facts["monitor"] = monitor_fact_result(mfields, merrs)
    steps.append("请确认是否装过 atop 并索取异常时段日志（采集步）；瞬时 IO 类须主动采集 atop/iostat 证据，不硬判根因")
    from _report import cmd_record
    cmds.append(cmd_record("atop / iostat -x 1 10（客户自执行并回贴）", False, "A"))
    unverified.append("进程级 IO 来源与 BPS/延迟（无公开指标，客户侧自证）")
    steps.append("磁盘空间足够时可配置 swap 避免内存溢出卡死（官方文档路径见控制台帮助；配置属客内写仅引导）")
    steps.append("不得凭客户现象直接判定磁盘 IO 打满；须监控数值或客户侧取证支撑")
    safety.append("无证据不得硬判 IO 打满；不得声称已测 BPS/延迟")
    snapshot_before_risk(client, iid, region, findings, steps, safety, unverified,
                           question=ctx.get("first_question"))
    reboot_guidance(steps, safety, dispositions)
    internal_gap(steps, dispositions, unverified, "后台磁盘IO与宿主机存储层核查")
    dispositions.append(dispose({"text": "查明磁盘IO跑满原因"}, skill_can=True))
    if not root["mechanism"]:
        root.update(mechanism="磁盘 IO 诉求已受理；是否打满须证据支撑，当前不足以定因", confidence="speculative")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
            "cmds": cmds, "dispositions": dispositions, "safety": safety,
            "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
