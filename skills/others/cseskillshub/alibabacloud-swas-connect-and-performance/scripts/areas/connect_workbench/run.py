#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S1/Workbench连接（36号 B1–B10；W2.4b）。未归类簇 B8（桌面形态反问）不实现。"""
from _anchors import cite
from _intents import dispose
from areas._perf_common import locate_instance, state_gate_block, internal_gap
from areas._connect_common import (credential_discipline, snapshot_before_risk,
                                   rescue_guidance, workbench_caliber)
from _reply_facts import instance_fact, passwords_setting_fact

SCENE = "connect/Workbench连接"


def run(client, ctx):
    iid = ctx.get("instance_id")
    region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器 Workbench 登录链路", "mechanism": None, "trigger": None,
            "confidence": "speculative"}
    api_facts = {}
    me, _ = locate_instance(client, iid, region, findings, unverified, dispositions, api_facts=api_facts)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety, "docs": docs,
                "unverified": unverified, "api_facts": api_facts}
    api_facts["instance"] = instance_fact(me)
    if state_gate_block(me, findings, steps, safety, docs, dispositions, root, "Workbench 登录症状"):
        docs.append(cite("K-EXPIRE-1"))
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety,
                "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts}
    findings.append(f"实例公网 {me.get('PublicIpAddress')}；请客户核对连接所用 IP 与实例一致")
    ps = client.run("DescribeInstancePasswordsSetting", {"InstanceId": iid}, region=region)
    api_facts["passwords_setting"] = passwords_setting_fact(ps)
    if ps.get("_error"):
        unverified.append("密码设置状态（接口失败）")
    else:
        findings.append("已读取密码设置状态（只读）；先确认登录方式（密码/密钥）排除凭据因素")
    steps.append("请客户确认登录方式与用户名；改过端口须用新端口重测并回贴结果")
    workbench_caliber(steps, unverified)
    rescue_guidance(steps)
    steps.append("引导客户试救援模式登录验证系统响应；救援模式可连而 Workbench 不可连→收敛 Workbench 通道/浏览器侧")
    credential_discipline(steps, safety)
    snapshot_before_risk(client, iid, region, findings, steps, safety, unverified,
                           question=ctx.get("first_question"))
    steps.append("上机须客户填写官方授权表单；未登录主机前不得声称已做任何变更")
    internal_gap(steps, dispositions, unverified, "Workbench 通道后台排查")
    dispositions.append(dispose({"text": "查明 Workbench 连接失败原因"}, skill_can=True))
    if not root["mechanism"]:
        root.update(mechanism="Workbench 失败根因待排除（凭据/端口/通道/客户侧）；当前证据不足以定因",
                    confidence="speculative")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
            "cmds": cmds, "dispositions": dispositions, "safety": safety,
            "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
