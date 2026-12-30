#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S1/SSH连接失败（36号 B1–B10；W2.4b）。未归类簇 B10（客户自行换OS）不实现。"""
from _anchors import cite
from _intents import dispose
from areas._perf_common import locate_instance, state_gate_block, internal_gap, reboot_guidance
from areas._connect_common import (port_check, tcp_probe, credential_discipline,
                                   snapshot_before_risk, rescue_guidance)

SCENE = "connect/SSH连接失败"


def run(client, ctx):
    iid = ctx.get("instance_id")
    region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器 SSH 登录链路", "mechanism": None, "trigger": None,
            "confidence": "speculative"}
    api_facts = {}
    me, _ = locate_instance(client, iid, region, findings, unverified, dispositions)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety, "docs": docs,
                "unverified": unverified}
    if state_gate_block(me, findings, steps, safety, docs, dispositions, root, "SSH 登录症状"):
        docs.append(cite("K-EXPIRE-1"))
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety,
                "docs": [d for d in docs if d], "unverified": unverified}
    pub = me.get("PublicIpAddress")
    port_check(client, iid, region, "22", ctx.get("client_cidr"), findings, steps, safety, unverified, cmds, ctx=ctx)
    if pub:
        pr = tcp_probe(pub, 22)
        findings.append(f"支持侧本地 TCP 探测 {pub}:22 " + ("可达" if pr["reachable"] else f"不可达（{pr.get('reason')}）"))
    # B4 控制台可连 vs 外部 SSH 不通 → 收敛客户侧/凭据/sshd
    steps.append("请客户对照：控制台 VNC/Workbench 能否登录。控制台可连而外部 SSH 不通→收敛本地网络/出口IP/ssh 配置；"
                 "控制台也不通→转凭据或系统层排查")
    ps = client.run("DescribeInstancePasswordsSetting", {"InstanceId": iid}, region=region)
    if ps.get("_error"):
        unverified.append("密码设置状态（接口失败）")
    else:
        api_facts["passwords_setting"] = {
            "instance_password_set": ps.get("InstancePasswordSetting"),
            "vnc_password_set": ps.get("VncPasswordSetting")}
        findings.append("已读取密码设置状态（只读，不含凭据内容）")
    steps.append("怀疑密码错误：引导客户在控制台重置实例密码（用户名 root；重置后须重启生效，重启高危仅引导）；"
                 "平台无权限代改密码")
    steps.append("ssh 服务/配置核查（客户自执行回贴）：systemctl status sshd；ss -lntp 看 22 监听；"
                 "/etc/ssh/sshd_config 是否改端口/禁 root/禁密码登录")
    from _report import cmd_record
    cmds.append(cmd_record("systemctl status sshd / ss -lntp / sshd_config 检查（客户自执行回贴）", False, "A"))
    credential_discipline(steps, safety)
    snapshot_before_risk(client, iid, region, findings, steps, safety, unverified,
                           question=ctx.get("first_question"))
    reboot_guidance(steps, safety, dispositions)
    rescue_guidance(steps)
    internal_gap(steps, dispositions, unverified, "支持侧拨测与后台登录凭据核查")
    steps.append("请客户确认现象是否仍存在并重试（改端口/换网络后复测）")
    dispositions.append(dispose({"text": "查明 SSH 连接失败原因"}, skill_can=True))
    if not root["mechanism"]:
        root.update(mechanism="SSH 失败根因待分层排除（端口/凭据/sshd/客户侧网络）；当前证据不足以定因",
                    confidence="speculative")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
            "cmds": cmds, "dispositions": dispositions, "safety": safety,
            "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
