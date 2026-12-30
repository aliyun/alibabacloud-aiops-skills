#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S10/攻击与防护（45号 B1–B10；W2.5c）。F2-C B5 客户自查；CRIT B6 判据待核不实现。"""
from _intents import dispose
from areas._site_common import locate, snapshot_guidance, guest_probe

SCENE = "security/攻击与防护"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器攻击与防护", "mechanism": None, "trigger": None, "confidence": "speculative"}
    me = locate(client, iid, region, findings, unverified, dispositions)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": docs, "unverified": unverified}
    steps.append("请客户描述被攻击具体现象与数据丢失表现/时间/文件路径（采集步）")
    steps.append("指引云安全中心查告警与查杀（知识口径）；读取客户截图/短信告警内容（采集步，不配监控接口）")
    steps.append("引导客户自查异常进程（客户自执行回贴）；PHP 升级与 php.ini 缓解两条修复路径属客内写仅引导")
    guest_probe(steps, cmds, "top/ps 异常进程 / 计划任务 / 异常文件检查")
    snapshot_guidance(client, iid, region, findings, steps, safety, unverified,
                      question=ctx.get("first_question"))
    steps.append("重置前必须快照备份；DDoS 清洗/黑洞状态以实例 DdosStatus 只读为准")
    findings.append(f"实例 DDoS 状态 {me.get('DdosStatus')}（只读）")
    dispositions.append(dispose({"text": "查杀与修复被攻击系统"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_INTERNAL_ONLY",
                                reason="深度查杀属云安全中心/后端能力；技能只读取证＋引导"))
    dispositions.append(dispose({"text": "解释攻击防护与处置路径"}, skill_can=True))
    unverified.append("攻击类型与入侵范围（客户侧＋云安全中心取证）")
    root.update(mechanism="攻击处置属取证＋引导域；深度查杀转云安全中心/后端", confidence="speculative")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "success_claim": ctx.get("success_claim"),
            "customer_evidence": ctx.get("customer_evidence")}
