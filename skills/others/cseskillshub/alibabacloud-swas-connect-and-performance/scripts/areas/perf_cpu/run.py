#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S4/CPU内存负载高（39号 §2.1 B1–B10；W2.4a）。

分界：本子场景＝给出占用数值但未卡死；卡死/无响应→perf/卡顿宕机崩溃；与规格对比→perf/性能不达预期。
判据：CPU≥99% 持续＝打满（39号探针 K3）；内存≥95%×规格＝贴顶（62号 B10 口径）。
"""
from _anchors import cite
from _intents import dispose
from areas._perf_common import (GB, monitor, values, locate_instance, state_gate_block,
                                process_locate_guidance, reboot_guidance, internal_gap)

SCENE = "perf/CPU内存负载高"


def run(client, ctx):
    iid = ctx.get("instance_id")
    region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器实例 CPU/内存负载", "mechanism": None, "trigger": None,
            "confidence": "speculative"}
    api_facts = {}
    me, _ = locate_instance(client, iid, region, findings, unverified, dispositions)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety, "docs": docs,
                "unverified": unverified}
    spec = me.get("ResourceSpec") or {}
    findings.append(f"套餐规格：CPU {spec.get('Cpu')} 核 / 内存 {spec.get('Memory')} GiB / 峰值带宽 {spec.get('Bandwidth')} Mbps")
    root["object"] = f"实例 {iid} 的 CPU/内存负载（规格 {spec.get('Cpu')} 核 / {spec.get('Memory')} GiB）"
    api_facts["instance"] = {"region": me.get("RegionId") or region, "status": me.get("Status"),
                             "cpu": spec.get("Cpu"), "memory_gib": spec.get("Memory"),
                             "bandwidth_mbps": spec.get("Bandwidth")}
    if state_gate_block(me, findings, steps, safety, docs, dispositions, root, "负载症状"):
        docs.append(cite("K-EXPIRE-1"))
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety,
                "docs": [d for d in docs if d], "unverified": unverified}

    d_cpu, pts_cpu = monitor(client, iid, "CPU_UTILIZATION", region)
    d_mem, pts_mem = monitor(client, iid, "MEMORY_ACTUALUSEDSPACE", region)
    vc, vm = values(pts_cpu), values(pts_mem)
    cpu_high = mem_high = False
    api_facts["monitor"] = {}
    if vc:
        api_facts["monitor"]["cpu_peak_pct"] = round(max(vc), 2)
        api_facts["monitor"]["cpu_avg_pct"] = round(sum(vc) / len(vc), 2)
        findings.append(f"近24h CPU 峰值 {round(max(vc),2)}% / 均值 {round(sum(vc)/len(vc),2)}%（采样 {len(vc)} 点）")
        cpu_high = max(vc) >= 99
    elif d_cpu.get("_error"):
        unverified.append("CPU监控（接口失败：" + str(d_cpu["_error"]) + "）")
    if vm and spec.get("Memory"):
        mem_gib = max(vm) / GB
        api_facts["monitor"]["mem_peak_gib"] = round(mem_gib, 2)
        findings.append(f"近24h内存实际使用峰值 {round(mem_gib,2)} GiB / 规格 {spec.get('Memory')} GiB")
        try:
            mem_high = mem_gib >= 0.95 * float(spec["Memory"])
        except (TypeError, ValueError):
            pass
    elif d_mem.get("_error"):
        unverified.append("内存监控（接口失败：" + str(d_mem["_error"]) + "）")

    if cpu_high or mem_high:
        what = "CPU" if cpu_high else "内存"
        root.update(mechanism=f"实例 {what} 持续贴近/达到规格上限，业务进程占用超出套餐规格承载",
                    trigger="业务进程资源占用超出规格", confidence="confirmed")
        steps.append("已确认资源贴顶；进程级归因须客户侧取证（公开接口无进程级数据）")
        process_locate_guidance(steps, cmds, unverified)
        if mem_high:
            steps.append("磁盘空间足够时可配置 swap 分区避免内存溢出卡死（swap 即虚拟内存，用磁盘空间充当内存）；"
                         "配置属客内写操作，仅引导客户自行执行")
            safety.append("swap 会占用磁盘 IO，频繁使用影响性能；生产环境优先升级内存规格")
        reboot_guidance(steps, safety, dispositions)
        internal_gap(steps, dispositions, unverified, "后台资源监测与宿主机层判定")
        dispositions.append(dispose({"text": "临时放宽性能上限"}, skill_can=False,
                                    reason_code="POLICY_LIMIT",
                                    reason="无临时放宽能力；承载不足引导升级配置（商业动作仅引导）"))
        steps.append("规格承载不足时引导升级套餐配置（仅升不降、跨族禁止、升级会重启，差价以控制台升级页为准）")
        docs.append(cite("K-UPG-1"))
    else:
        findings.append("监控未见 CPU/内存贴顶证据；不支持「资源跑满」结论")
        root.update(mechanism="监控未见 CPU/内存贴顶证据；负载症状根因待客户侧取证或后端核实",
                    confidence="speculative")
        steps.append("请提供异常发生的具体时间窗口与现象（卡死/无响应→转卡顿宕机崩溃链；与规格对比→性能不达预期链）")
        unverified.append("客户感知异常的具体时间窗口与现象")
        process_locate_guidance(steps, cmds, unverified)
    dispositions.append(dispose({"text": "解释负载高原因与规格承载"}, skill_can=True))
    safety.append("对实例或数据做修改变更等风险操作前务必确保容灾容错与数据安全")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
            "cmds": cmds, "dispositions": dispositions, "safety": safety,
            "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
