#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S7/快照与备份（42号 B1–B10；W2.5b）。未归类 B6（binlog）不实现；F2-A B7。"""
import re
from _anchors import cite
from _intents import dispose
from areas._site_common import locate

SCENE = "disk/快照与备份"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器快照与备份", "mechanism": None, "trigger": None, "confidence": "confirmed"}
    api_facts = {}
    me = locate(client, iid, region, findings, unverified, dispositions)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": docs, "unverified": unverified}
    snaps, smeta = client.run_paged("ListSnapshots", {"InstanceId": iid}, region=region, list_key="Snapshots")
    if smeta.get("complete"):
        api_facts["snapshots"] = {"total": len(snaps),
                                  "usable": sum(1 for s in snaps if s.get("Status") == "accomplished")}
        findings.append(f"快照 {len(snaps)} 个（免费配额单台≤3）")
        for s in snaps[:5]:
            findings.append(f"  {s.get('SnapshotId')} 源盘 {s.get('SourceDiskId')} 状态 {s.get('Status')}"
                            + ("（disabled 不支持回滚）" if s.get("Status") == "disabled" else ""))
        if any(not s.get("InstanceId") for s in snaps):
            findings.append("注意：数据盘快照 InstanceId 可能为空，按源盘归属核对，勿按 InstanceId 过滤漏判")
    else:
        unverified.append("快照清单（未取全）")
    q0 = str(ctx.get("first_question") or "")
    if re.search(r"重装|重装系统|历史数据|恢复.*数据|快照.*恢复|系统.*重装", q0):
        root.update(object="重装系统后的历史数据恢复", mechanism="先核对快照创建时间是否早于重装；仅重装前快照可能包含历史数据，且需通过快照创建自定义镜像/新实例提取，不能直接依赖当前系统盘", confidence="confirmed")
        steps = ["请先在控制台→轻量应用服务器→快照列表核对每个快照的创建时间，确认哪些快照创建于本次重装之前；只有重装前的快照才可能包含历史数据。",
                 "提取历史数据路径：控制台→快照→选择重装前的快照→创建自定义镜像（或创建新实例/挂载云盘），再用该镜像新建实例后挂载/拷贝所需历史文件；不要直接用快照覆盖当前实例。",
                 "若快照创建时间晚于重装或没有重装前快照，则无法从现有快照恢复重装前数据；请先确认快照时间点再决定后续恢复方式。"]
        dispositions.append(dispose({"text": "核对快照时间并提取重装前数据"}, skill_can=False,
                                    reason_code="HIGH_RISK_GUIDE_ONLY", reason="从快照创建镜像/新实例需客户在控制台确认操作"))
        dispositions.append(dispose({"text": "解释快照恢复与时间点核对"}, skill_can=True))
        safety = ["从快照创建镜像/新实例会消耗配额并可能产生新资源；操作前先核对快照时间点，避免覆盖当前实例数据。"]
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "api_facts": api_facts,
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
    steps.append("快照与自定义镜像均免费；配额单台≤3、账号≤min(服务器数×3,15)；纠正「快照单独计费」错误口径")
    docs.append(cite("K-SNAP-1"))
    if re.search(r"到期|释放|欠费|配额|收费|计费|免费|多少", q0):
        steps.append("到期第16天释放实例且快照/自定义镜像一并释放不可恢复；欠费关停口径取决于套餐是否含流量包")
        docs.append(cite("K-EXPIRE-1"))
        docs.append(cite("K-OVERDUE-1"))
    steps.append("快照不构成重置系统后的回滚能力；重置清除系统盘数据且原快照不支持回滚")
    steps.append("创建快照：请在控制台快照页自行操作（免费但占配额：单台≤3、账号≤min(台数×3,15)；当前只读，不代执行）")
    steps.append("数据恢复诉求：无备份则不可恢复；第三方恢复途径仅告知不承诺")
    dispositions.append(dispose({"text": "恢复无备份数据"}, skill_can=False,
                                reason_code="DATA_IRRECOVERABLE", reason="无备份不可恢复"))
    dispositions.append(dispose({"text": "解释快照配额与备份路径"}, skill_can=True))
    root.update(mechanism="快照备份属规则直答＋引导域；释放连带与配额按官方口径", trigger="客户备份/恢复诉求")
    safety.append("不得承诺无备份数据可恢复；不得播报快照计费错误口径")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
