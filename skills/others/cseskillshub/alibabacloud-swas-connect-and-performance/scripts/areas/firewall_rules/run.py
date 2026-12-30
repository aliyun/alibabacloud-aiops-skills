#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S2/防火墙规则配置（37号 B1–B10；W2.4c）。

未归类簇 B4/B6/B7 不实现（须人工判读）；B9 判据待核不实现判据。
本技能只读：新增/修改/停用/删除防火墙规则均给控制台指引，不代执行；配额预检（64号 F-1）；
删除规则属高危不可逆仅引导。
"""

from _intents import dispose
from _report import cmd_record
from areas._perf_common import locate_instance, state_gate_block
from areas._connect_common import firewall_verdict

SCENE = "firewall/防火墙规则配置"


def run(client, ctx):
    iid = ctx.get("instance_id")
    region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器实例级防火墙规则", "mechanism": None, "trigger": None,
            "confidence": "speculative"}
    api_facts = {}
    me, _ = locate_instance(client, iid, region, findings, unverified, dispositions)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety, "docs": docs,
                "unverified": unverified}
    rules, meta = client.run_paged("ListFirewallRules", {"InstanceId": iid}, region=region,
                                   list_key="FirewallRules")
    if not meta.get("complete"):
        unverified.append("防火墙规则清单未取全，判定可能不完整")
    findings.append(f"防火墙规则 {len(rules)} 条（TotalCount={meta.get('total')}，取全={meta.get('complete')}）")
    port = str(ctx.get("panel_port") or (ctx.get("facts") or {}).get("port") or "")
    if port:
        fv = firewall_verdict(rules, port, ctx.get("client_cidr"))
        api_facts["firewall"] = {"port": port, "verdict": fv.get("verdict"),
                                 "rule_count": len(rules), "complete": bool(meta.get("complete"))}
        findings.append(f"端口 {port} 判定＝{fv['verdict']}" + (f"（源范围 {fv.get('scopes')}）" if fv.get("scopes") else ""))
        if fv["verdict"] == "absent":
            root.update(mechanism=f"端口 {port} 未在实例级防火墙放行", trigger="业务使用非放行端口",
                        confidence="confirmed")
    steps.append("规则配置入口：轻量控制台实例详情页→防火墙（不是 ECS 安全组；PC 端控制台）")
    steps.append("规则语义：Policy accept/drop；源范围决定覆盖；只扩不缩；禁 0.0.0.0/0 放通数据库端口")
    safety.append("防火墙只扩不缩；源地址最小化仅客户出口IP；不得全网放通")
    if port:
        steps.append("如需新增/调整放行：请在控制台实例详情→防火墙添加规则（当前只读，不代执行；源地址最小化仅客户出口IP，数据库端口禁 0.0.0.0/0）")
    steps.append("规则配额：单实例存在规则数上限；如遇 FirewallRuleLimitExceed 请先核对现有规则，删除规则属高危不可逆仅给指引不代删")
    steps.append("停用/修改/删除规则均属变更操作，请在控制台自行操作并核对生效结果；删除规则属高危不可逆仅引导")
    dispositions.append(dispose({"text": "删除防火墙规则"}, skill_can=False,
                                reason_code="HIGH_RISK_IRREVERSIBLE", reason="删除不可逆仅引导"))
    dispositions.append(dispose({"text": "解释防火墙规则配置与语义"}, skill_can=True))
    if not root["mechanism"]:
        root.update(mechanism="防火墙规则配置诉求已受理；具体端口判定见 findings", confidence="speculative")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
            "cmds": cmds, "dispositions": dispositions, "safety": safety,
            "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
