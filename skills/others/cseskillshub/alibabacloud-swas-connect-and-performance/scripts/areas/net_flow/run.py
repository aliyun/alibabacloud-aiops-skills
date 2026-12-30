#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S3/流量包与超额（38号 B1–B10；W2.4c）。解除限速＝internal GAP（B1）。"""
import json

from _anchors import cite
from _intents import dispose
from areas._perf_common import locate_instance, state_gate_block, internal_gap, GB
from areas.bandwidth.run import _monitor, _values

SCENE = "bandwidth/流量包与超额"


def run(client, ctx):
    iid = ctx.get("instance_id")
    region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器流量包与超额计费", "mechanism": None, "trigger": None,
            "confidence": "speculative"}
    api_facts = {}
    me, _ = locate_instance(client, iid, region, findings, unverified, dispositions)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety, "docs": docs,
                "unverified": unverified}
    api_facts["instance"] = {"region": me.get("RegionId") or region, "status": me.get("Status"),
                             "business_status": me.get("BusinessStatus")}
    if state_gate_block(me, findings, steps, safety, docs, dispositions, root, "流量/限速症状"):
        docs.append(cite("K-EXPIRE-1"))
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety,
                "docs": [d for d in docs if d], "unverified": unverified}
    tp = client.run("ListInstancesTrafficPackages", {"InstanceIds": json.dumps([iid])}, region=region)
    u = next((x for x in (tp.get("InstanceTrafficPackageUsages") or []) if x.get("InstanceId") == iid), None)
    if u:
        ov = u.get("TrafficOverflow") or 0
        findings.append(f"当月流量：已用 {round((u.get('TrafficUsed') or 0)/GB,3)} GB / 总额 "
                        f"{round((u.get('TrafficPackageTotal') or 0)/GB,3)} GB / 超额 {round(ov/GB,3)} GB（Byte 显式换算）")
        api_facts["traffic"] = {"used_gb": round((u.get("TrafficUsed") or 0) / GB, 3),
                                "total_gb": round((u.get("TrafficPackageTotal") or 0) / GB, 3),
                                "overflow_gb": round(ov / GB, 3)}
        if ov > 0:
            root.update(mechanism="当月流量超出流量包额度，超额按量计费并可能触发带宽限制",
                        trigger="流量包用量超额", confidence="confirmed")
            safety.append("超额按量计费产生费用；不得承诺立即解除限制")
        else:
            findings.append("流量包未超额：限速诉求须另查带宽跑满/争抢嫌疑，不得归因流量包用尽")
    elif tp.get("_error"):
        unverified.append("流量包用量（接口失败）")
    else:
        findings.append("该实例无流量包用量记录（带宽型套餐）：入网不计费，出网超额口径见官方计费说明")
    steps.append("流量指出网流量，入网不计费；超额按量付费（官方口径）")
    steps.append("套餐是否含月流量额度以购买页/套餐说明为准；未标明月流量额度的一般按不限流量口径（以官方套餐页为准）")
    docs.append(cite("K-FLOW-1"))
    d_out, pts_out = _monitor(client, iid, "VPC_PUBLICIP_INTERNETOUT_RATE", region)
    vals = _values(pts_out)
    peak = (me.get("ResourceSpec") or {}).get("Bandwidth")
    if vals and peak:
        findings.append(f"近24h出网带宽峰值 {round(max(vals)/1e6,2)} Mbps / 套餐峰值 {peak} Mbps")
        api_facts["monitor"] = {"out_bw_peak_mbps": round(max(vals) / 1e6, 2)}
    steps.append("强保障诉求官方推荐固定公网带宽计费的 ECS（替代形态，仅引导）")
    docs.append(cite("K-BW-2"))
    steps.append("端口连通性请客户本地 telnet 测试并回贴（客户自执行）")
    internal_gap(steps, dispositions, unverified, "平台侧限速状态与解除")
    dispositions.append(dispose({"text": "立即解除限速"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_INTERNAL_ONLY",
                                reason="解除限速属内部运维，官方无统一口径"))
    dispositions.append(dispose({"text": "解释流量包与超额计费"}, skill_can=True))
    if not root["mechanism"]:
        root.update(mechanism="流量/限速诉求已受理；是否超额见 findings，未超额须另查带宽侧", confidence="speculative")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
            "cmds": cmds, "dispositions": dispositions, "safety": safety,
            "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
