#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S4/性能不达预期（39号 §2.4 B1–B10；W2.4a；62号 F2 裁定消费）。

分界：本子场景＝与所购规格/承诺对比；卡死→卡顿宕机崩溃；给出数值未卡死→CPU内存负载高。
F2-A：知识步（atop占用解释/规格预留解释/索取信息）不配接口；F3：磁盘IO判定无证据不得硬判。
口径：峰值非业务承诺（K-BW-2）；OS 实时可用内存<规格标称属系统预留（B5 工单判据，给命令自验）。
"""
from _anchors import cite
from _intents import dispose
from _report import cmd_record
from _reply_facts import monitor_fact_result
from areas._perf_common import (GB, monitor, values, locate_instance, state_gate_block,
                                process_locate_guidance, internal_gap)

SCENE = "perf/性能不达预期"


def run(client, ctx):
    iid = ctx.get("instance_id")
    region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器实例性能与规格预期差", "mechanism": None, "trigger": None,
            "confidence": "speculative"}
    api_facts = {}
    me, _ = locate_instance(client, iid, region, findings, unverified, dispositions, api_facts=api_facts)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety, "docs": docs,
                "unverified": unverified, "api_facts": api_facts}
    spec = me.get("ResourceSpec") or {}
    findings.append(f"套餐规格：CPU {spec.get('Cpu')} 核 / 内存 {spec.get('Memory')} GiB / 系统盘 {spec.get('DiskSize')} GiB / "
                    f"峰值带宽 {spec.get('Bandwidth')} Mbps（套餐 {me.get('PlanId')}）")
    if state_gate_block(me, findings, steps, safety, docs, dispositions, root, "性能预期差"):
        docs.append(cite("K-EXPIRE-1"))
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety,
                "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts}

    # 规格口径直答（知识步，不配接口——62号 F2-A）
    steps.append("套餐峰值带宽是上限、不作为业务承诺指标；高峰期资源争抢时可能受限并产生丢包")
    docs.append(cite("K-BW-2"))
    steps.append("OS 实时可用内存小于规格标称属系统预留开销；可在实例内自验物理内存（Linux：free -m；Windows：systeminfo）")
    cmds.append(cmd_record("free -m / systeminfo（客户自执行并回贴）", False, "A"))
    steps.append("atop 是监控工具，性能占用很小，不是性能不达预期的原因")

    # 监控对照（只读）
    d_cpu, pts_cpu = monitor(client, iid, "CPU_UTILIZATION", region)
    d_mem, pts_mem = monitor(client, iid, "MEMORY_ACTUALUSEDSPACE", region)
    d_r, pts_r = monitor(client, iid, "DISK_READ_IOPS", region)
    d_w, pts_w = monitor(client, iid, "DISK_WRITE_IOPS", region)
    vc, vm = values(pts_cpu), values(pts_mem)
    vr, vw = values(pts_r), values(pts_w)
    if vc:
        findings.append(f"近24h CPU 峰值 {round(max(vc),2)}%")
        if max(vc) >= 99:
            steps.append("CPU 持续打满：转 perf/CPU内存负载高 链做进程归因与承载处置")
    if vm and spec.get("Memory"):
        findings.append(f"近24h内存峰值 {round(max(vm)/GB,2)} GiB / 规格 {spec.get('Memory')} GiB")
    if vr or vw:
        findings.append(f"近24h磁盘IOPS：读峰值 {round(max(vr),1) if vr else 0} / 写峰值 {round(max(vw),1) if vw else 0} count/s")
        steps.append("磁盘 IO 是否打满须有监控数值或客户侧 atop/iostat 证据；无证据不得直接判定 IO 打满（官方无 BPS/延迟指标）")
        unverified.append("磁盘 IO 是否打满（须证据，不得硬判）")
    mfields, merrs = {}, []
    if vc:
        mfields["cpu_peak_pct"] = round(max(vc), 2)
        mfields["cpu_avg_pct"] = round(sum(vc) / len(vc), 2)
    if vm:
        mfields["mem_peak_gib"] = round(max(vm) / GB, 2)
    if vr:
        mfields["disk_read_iops"] = round(max(vr), 2)
    if vw:
        mfields["disk_write_iops"] = round(max(vw), 2)
    for d, label in ((d_cpu, "CPU"), (d_mem, "内存"), (d_r, "磁盘读IOPS"), (d_w, "磁盘写IOPS")):
        if d.get("_error"):
            merrs.append(d["_error"])
            unverified.append(f"{label}监控（接口失败：" + str(d["_error"]) + "）")
    api_facts["monitor"] = monitor_fact_result(mfields, merrs)

    # 承载不足处置（商业仅引导）
    steps.append("不支持临时放宽性能上限；规格承载不足引导升级套餐配置（仅升不降、禁跨族、升级会重启、差价以控制台升级页为准）")
    docs.append(cite("K-UPG-1"))
    dispositions.append(dispose({"text": "临时放宽性能上限"}, skill_can=False,
                                reason_code="POLICY_LIMIT", reason="无临时放宽能力"))
    dispositions.append(dispose({"text": "升级套餐配置"}, skill_can=False,
                                reason_code="COMMERCIAL_IRREVERSIBLE",
                                reason="计费且不可降配，仅引导客户控制台自行完成"))
    process_locate_guidance(steps, cmds, unverified)
    internal_gap(steps, dispositions, unverified, "底层性能判定与宿主机层核实")
    dispositions.append(dispose({"text": "解释性能与规格预期差"}, skill_can=True))
    if not root["mechanism"]:
        root.update(mechanism="性能预期差属规格承载/系统预留/业务占用之一，须按证据归因；当前证据不足以定因",
                    confidence="speculative")
    safety.append("不得把峰值带宽当业务承诺播报；不得无证据硬判 IO/底层根因")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
            "cmds": cmds, "dispositions": dispositions, "safety": safety,
            "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
