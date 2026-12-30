#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S1/密码重置与凭据（36号 B1–B10；W2.4b）。

F2-A：B2 平台无权限改密/B10 换网络或救援建议＝知识步不配接口；F2-B：B5 拆「告知＋快照」。
凭据红线：不采集凭据；重置须客户本人控制台操作；重启生效＝高危仅引导。
"""
import re
from _anchors import cite
from _intents import dispose
from areas._perf_common import locate_instance, state_gate_block, internal_gap, reboot_guidance
from areas._connect_common import (credential_discipline, snapshot_before_risk,
                                   rescue_guidance, tcp_probe)
from _reply_facts import instance_fact, passwords_setting_fact

SCENE = "connect/密码重置与凭据"


def run(client, ctx):
    iid = ctx.get("instance_id")
    region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器实例凭据与重置路径", "mechanism": None, "trigger": None,
            "confidence": "speculative"}
    api_facts = {}
    me, _ = locate_instance(client, iid, region, findings, unverified, dispositions, api_facts=api_facts)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety, "docs": docs,
                "unverified": unverified, "api_facts": api_facts}
    api_facts["instance"] = instance_fact(me)
    if state_gate_block(me, findings, steps, safety, docs, dispositions, root, "凭据症状"):
        docs.append(cite("K-EXPIRE-1"))
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety,
                "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts}
    ps = client.run("DescribeInstancePasswordsSetting", {"InstanceId": iid}, region=region)
    api_facts["passwords_setting"] = passwords_setting_fact(ps)
    if ps.get("_error"):
        unverified.append("密码设置状态（接口失败）")
    else:
        findings.append("已读取密码设置状态（只读，不含凭据内容）")
    q0 = str(ctx.get("first_question") or "")
    _login_unknown = bool(re.search(r"登录不上|登录不了|无法登录|登陆不上|登不上|登录失败", q0 + " " + str(ctx.get("history_text") or "")))
    if _login_unknown:
        steps.insert(0, "请先确认您是通过 SSH、VNC/控制台远程连接还是阿里云账号登录，并回贴具体报错或截图；不同入口排查方式不同。")
        steps.insert(1, "只读核查可看下方密码设置状态：如实例密码已设置、VNC 密码未设置，可据此分别核对实例密码与 VNC 登录；重置实例密码需在控制台操作并重启生效，VNC 密码可单独设置或重置。")
        steps.insert(2, "在确认登录入口和报错前先不要反复重置或进入救援模式；若怀疑 22 端口/SSH 服务问题，再核对防火墙放行与实例内 sshd 状态。")
    steps.append("平台无权限代改客户密码；重置须客户本人在控制台操作（实例密码与 VNC 密码分别管理）")
    steps.append("控制台重置实例密码后须重启实例生效；重启属高危仅引导，前置＝低峰＋落盘＋快照")
    steps.append("请客户提供登录失败报错截图（不索取密码本身）；核对用户名（Linux root / Windows administrator）"
                 "与是否误带前缀")
    pub = me.get("PublicIpAddress")
    if pub:
        pr = tcp_probe(pub, 22)
        findings.append(f"支持侧本地 TCP 探测 {pub}:22 " + ("可达" if pr["reachable"] else f"不可达（{pr.get('reason')}）"))
        if pr["reachable"]:
            steps.append("端口拨测正常→建议换本地网络对照或救援模式登录验证（知识指引）")
    credential_discipline(steps, safety)
    snapshot_before_risk(client, iid, region, findings, steps, safety, unverified,
                           question=ctx.get("first_question"))
    reboot_guidance(steps, safety, dispositions)
    if not _login_unknown:
        rescue_guidance(steps)
    internal_gap(steps, dispositions, unverified, "按 request id 的内部失败原因分析与后台修复盘")
    dispositions.append(dispose({"text": "重置密码"}, skill_can=False,
                                reason_code="CREDENTIAL_SELF_SERVICE",
                                reason="凭据操作须客户本人控制台执行，技能不代操作不采集"))
    dispositions.append(dispose({"text": "解释密码重置路径与生效条件"}, skill_can=True))
    if not root["mechanism"]:
        root.update(mechanism="凭据问题根因待排除（密码错误/锁定/重置未生效/客户侧）；当前证据不足以定因",
                    confidence="speculative")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
            "cmds": cmds, "dispositions": dispositions, "safety": safety,
            "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
