#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S2/OS内防火墙（37号；深读 30 单）。端口三层核查的客内层节点。

云侧放行（端口放行承载节）→客内监听→OS防火墙。
客内命令走通道 A 客户自执行；OS防火墙变更属客内写仅引导；不独立立链。
"""
import re

from _intents import dispose
from _report import cmd_record
from areas._perf_common import locate_instance, internal_gap

SCENE = "firewall/OS内防火墙"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器 OS 内防火墙（客内层节点）", "mechanism": None, "trigger": None, "confidence": "speculative"}
    me, _ = locate_instance(client, iid, region, findings, unverified, dispositions)
    q0 = str(ctx.get("first_question") or "")
    q_all = q0 + " " + str(ctx.get("history_text") or "")
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": docs, "unverified": unverified}

    findings.append("客内 OS 防火墙层核查：ufw / iptables / firewalld / Windows 防火墙")
    # 1) iptables-persistent 的 IPv6 保存交互：轻量无 IPv6，选项不影响业务
    if re.search(r"iptables-persistent|IPv6|ipv6|ip6tables", q_all):
        steps.append("这是 iptables-persistent 在询问是否保存当前 IPv6 规则：轻量实例不提供 IPv6，Yes/No 都不影响现有 IPv4 防火墙与端口通断；若已配置 IPv6 规则可选 Yes，未配置或不需要可选 No。")
        steps.append("选择后当前 IPv4 规则会自动持久化，重启后仍生效；可在实例内用 iptables -S 核对规则、ss -lntp 核对监听。")
        dispositions.append(dispose({"text": "解释 IPv6 规则保存提示"}, skill_can=True,
                                    reason_code="RULE_DIRECT_ANSWER", reason="轻量无 IPv6 的产品边界"))
        root.update(mechanism="轻量无 IPv6，iptables-persistent 的 IPv6 保存选项不影响 IPv4 规则；选后自动持久化", confidence="confirmed")
        safety.append("客内命令仅客户自执行；不得索要或记录 root 密码等凭据")
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d], "unverified": unverified,
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}

    # 2) 宝塔/ufw/firewalld 并存：只放行了一个防火墙，另一个仍可能拦截
    if re.search(r"宝塔|bt|firewalld|ufw", q_all, re.I) and re.search(r"仍|还是|不生效|访问不了|拦截|冲突|两个|同时", q_all):
        steps.append("宝塔等面板可能同时启用 firewalld，而您只在 ufw 放行端口：请在实例内分别执行 ufw status 与 firewall-cmd --list-all（以 root 管理员身份），确认两套防火墙中目标端口均已放行或停用不用的那一套。")
        steps.append("firewalld 放行示例：firewall-cmd --permanent --add-port=<端口>/tcp 后 firewall-cmd --reload；若确认只使用一套，可停用并禁用另一套，改完新开连接验证，变更前确认控制台/VNC 可备用登录。")
        safety.append("停用或修改客内防火墙可能造成断连，属客内写仅引导；变更前确认备用登录与影响范围")
        dispositions.append(dispose({"text": "排查宝塔/firewalld与ufw规则冲突"}, skill_can=True,
                                    reason_code="GUEST_READ_GUIDE", reason="客内只读核查引导"))
        root.update(mechanism="宝塔可能同步启用 firewalld，与 ufw 并存导致端口只在一套防火墙放行仍被另一套拦截", confidence="speculative")

    # 3) 规则不生效：拒绝规则优先于允许规则、来源掩码 /0 与 /32
    if re.search(r"规则.*(?:不生效|没生效|无效)|添加.*规则|放行.*(?:无效|不通)|拒绝|/0|/32|掩码", q_all):
        steps.append("防火墙规则按优先级生效：若存在源地址 0.0.0.0/0 的拒绝规则，会覆盖范围更宽的放行规则；请核对控制台是否有拒绝 7001-7010 等端口段的规则，删除或调整后再复测。")
        steps.append("只允许单个 IP 时来源填公网IP/32 或单个公网IP，不要填 /0（/0 表示全部 IPv4）；变更后先确认控制台/VNC 备用登录，再新开连接验证。")
        dispositions.append(dispose({"text": "核对防火墙规则优先级与来源掩码"}, skill_can=True,
                                    reason_code="RULE_DIRECT_ANSWER", reason="防火墙规则优先级与掩码规则"))
        root.update(mechanism="拒绝规则优先于放行规则；来源 /0 表示全部 IPv4，单 IP 应使用 /32", confidence="confirmed")

    # 4) 超时 vs 拒接：TCP timeout 与 connection refused 指向不同层
    if re.search(r"超时|timeout|TIMEOUT|拒绝连接|connection refused|Connection refused|REFUSED", q_all, re.I):
        steps.append("先区分超时与拒接：TCP timeout 多为云侧防火墙/链路拦截或回包未达；Connection refused 多为请求已到主机但端口未监听或 OS 防火墙主动拒绝，请执行 ss -lntp（Linux）或 netstat -ano（Windows）核对业务端口是否 LISTEN。")
        steps.append("若 22/80/8080 等已知放行端口也不通，需同时核对云侧防火墙是否放行对应 TCP 协议与端口，以及实例是否只放行 ICMP；仅凭 ping 通不能说明 TCP 业务端口已放行。")
        root.update(mechanism="TCP timeout 与 refused 分层不同：timeout 查云侧/链路，refused 查客内监听或 OS 防火墙拒绝", confidence="speculative")

    if not steps:
        steps.append("OS 防火墙核查（客户自执行回贴）：Linux ufw status / iptables -L -n / firewall-cmd --list-all；Windows 高级安全防火墙入站规则")
    steps.append("云侧已放行但客内 OS 防火墙拦截→放行对应端口（客内写仅引导，须客户确认）；先确认云侧放行（承载节）再查客内")
    steps.append("OS 防火墙变更属客内写：仅引导客户自行执行，技能不代下发；变更前列出影响范围")
    cmds.append(cmd_record("ufw status / iptables -L -n / firewall-cmd --list-all / ss -lntp / Windows防火墙（客户自执行回贴）", False, "A"))
    unverified.append("OS 防火墙规则、端口监听与抓包状态（客户侧取证）")
    internal_gap(steps, dispositions, unverified, "平台侧底层端口策略核实")
    dispositions.append(dispose({"text": "代客修改OS防火墙"}, skill_can=False,
                                reason_code="GUEST_CHANGE_GUIDE_ONLY", reason="客内写仅引导"))
    dispositions.append(dispose({"text": "指引OS防火墙核查"}, skill_can=True))
    if not root["mechanism"]:
        root.update(mechanism="OS 防火墙属客内层节点；核查由客户自执行，云侧放行见承载节", confidence="speculative")
    safety.append("客内写仅引导不代执行；不得臆造 OS 防火墙状态；不得索要明文密码")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d], "unverified": unverified,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
