#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S1/Windows远程桌面（36号 B1–B10；W2.4b）。

F2-A：B3 索要报错截图＝采集步不配接口。凭据红线：B1 授权＋索取账号密码→仅官方表单。
会话超时/锁定策略＝客户侧自证（B5/B9/B10 知识/指引，不配监控接口）。
"""
import re
from _anchors import cite
from _intents import dispose
from areas._perf_common import locate_instance, state_gate_block, internal_gap, reboot_guidance
from areas._connect_common import (port_check, tcp_probe, credential_discipline,
                                   snapshot_before_risk, rescue_guidance)
from _reply_facts import instance_fact, passwords_setting_fact

SCENE = "connect/Windows远程桌面"


def run(client, ctx):
    iid = ctx.get("instance_id")
    region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器 Windows RDP 登录链路", "mechanism": None, "trigger": None,
            "confidence": "speculative"}
    api_facts = {}
    me, _ = locate_instance(client, iid, region, findings, unverified, dispositions, api_facts=api_facts)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety, "docs": docs,
                "unverified": unverified, "api_facts": api_facts}
    api_facts["instance"] = instance_fact(me)
    if state_gate_block(me, findings, steps, safety, docs, dispositions, root, "RDP 登录症状"):
        docs.append(cite("K-EXPIRE-1"))
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety,
                "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts}
    pub = me.get("PublicIpAddress")
    port_check(client, iid, region, "3389", ctx.get("client_cidr"), findings, steps, safety, unverified, cmds, ctx=ctx)
    if pub:
        pr = tcp_probe(pub, 3389)
        findings.append(f"支持侧本地 TCP 探测 {pub}:3389 " + ("可达" if pr["reachable"] else f"不可达（{pr.get('reason')}）"))
    q0 = str(ctx.get("first_question") or "")
    if re.search(r"重置.*密码|密码.*重置|重置过|还是访问不了|无法.*桌面|桌面.*访问不了", q0):
        steps.insert(0, "已重置密码仍无法访问桌面：请确认远程桌面使用正确的管理员账号与重置后的新密码、实例已重启使密码生效；再从外部网络测试 3389 端口是否可达，并检查 Windows 远程桌面是否启用/防火墙是否放行。")
        steps.insert(1, "如仍失败：可用控制台 VNC 登录查看锁定的账号/会话或远程桌面服务状态，必要时使用救援模式核验 Windows 登录；这些操作需您本人在控制台完成。")
    steps.append("请客户提供远程连接报错截图与错误码（采集步，不索取凭据）")
    steps.append("端口可达仍失败：核查会话空闲超时策略与账号锁定策略（客户自执行回贴：本地安全策略/组策略；"
                 "服务器端超时配置对比）；多次密码错误可致账号锁定")
    from _report import cmd_record
    cmds.append(cmd_record("会话超时/锁定策略核查（客户自执行回贴）", False, "A"))
    steps.append("客户否认错误登录而提示锁定→疑似外部爆破：建议改强密码、收敛 3389 来源IP、"
                 "核查安全日志（客户自执行）；安全事件深入转 S10")
    ps = client.run("DescribeInstancePasswordsSetting", {"InstanceId": iid}, region=region)
    api_facts["passwords_setting"] = passwords_setting_fact(ps)
    if ps.get("_error"):
        unverified.append("密码设置状态（接口失败）")
    steps.append("忘记密码：控制台重置实例密码（重置后须重启生效，重启高危仅引导）；VNC 密码与实例密码分别管理")
    credential_discipline(steps, safety)
    snapshot_before_risk(client, iid, region, findings, steps, safety, unverified,
                           question=ctx.get("first_question"))
    reboot_guidance(steps, safety, dispositions)
    rescue_guidance(steps)
    steps.append("救援模式可用于改锁定策略等离线修复；上机须官方授权表单")
    internal_gap(steps, dispositions, unverified, "RDP 后台排查与爆破溯源")
    dispositions.append(dispose({"text": "查明远程桌面连接失败原因"}, skill_can=True))
    if not root["mechanism"]:
        root.update(mechanism="RDP 失败根因待排除（端口/凭据/锁定策略/客户侧）；当前证据不足以定因",
                    confidence="speculative")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
            "cmds": cmds, "dispositions": dispositions, "safety": safety,
            "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
