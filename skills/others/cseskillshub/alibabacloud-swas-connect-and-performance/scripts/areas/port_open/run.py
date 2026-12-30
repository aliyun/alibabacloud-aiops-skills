#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S2/端口放行（37号 B1–B10；W2.7；素材 20 单含复用 12，75号）。

端口三层核查：云侧防火墙放行 → 客内服务监听 → OS 防火墙（OS内防火墙节点承载）。
本技能只读：放行/停用/删除防火墙规则均给控制台指引，不代执行；配额预检（64号）；
未归类 B4/B6 不实现；CRIT 判据待核不实现。
"""
import json
import re

from _intents import dispose
from _report import cmd_record
from areas._perf_common import locate_instance, state_gate_block, internal_gap
from areas._connect_common import firewall_verdict, tcp_probe

SCENE = "firewall/端口放行"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器端口放行三层链路", "mechanism": None, "trigger": None, "confidence": "speculative"}
    me, _ = locate_instance(client, iid, region, findings, unverified, dispositions)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": docs, "unverified": unverified}
    if state_gate_block(me, findings, steps, safety, docs, dispositions, root, "端口不通症状"):
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d], "unverified": unverified}
    pub = me.get("PublicIpAddress")
    facts = ctx.get("facts") or {}
    q0 = str(ctx.get("first_question") or "")
    port = str(ctx.get("panel_port") or facts.get("port") or "").strip()
    proto = str(ctx.get("protocol") or facts.get("protocol") or "TCP").strip().upper()
    if not port:
        _m = re.search(r"(TCP|UDP|ICMP)\s*([0-9][0-9/,，、\s]*)", q0, re.I)
        if _m:
            proto = _m.group(1).upper()
            port = re.split(r"[/,，、\s]+", _m.group(2).strip())[0]
        else:
            _m2 = re.search(r"端口\s*(\d{1,5})", q0)
            if _m2:
                port = _m2.group(1)
    _already_open = bool(re.search(r"已放行|已添加|已经放行", q0))
    # 协议范围口径：轻量防火墙仅支持 TCP/UDP/ICMP，不支持自定义 IP 协议（如 6in4/协议号41）
    if proto not in ("TCP", "UDP", "ICMP"):
        findings.append(f"轻量防火墙仅支持 TCP/UDP/ICMP 三种协议规则，不支持自定义 IP 协议（如 6in4/协议号41）；协议 {proto} 无法配置放行")
        steps.append("如实告知协议范围：轻量防火墙与 ECS 安全组均不支持自定义 IP 协议；如需隧道/非标准协议请评估替代方案")
        dispositions.append(dispose({"text": "咨询非标准协议放行"}, skill_can=True,
                                    reason_code="RULE_DIRECT_ANSWER", reason="协议范围规则"))
        root.update(mechanism="防火墙规则仅支持 TCP/UDP/ICMP，非标准协议无法配置", confidence="confirmed")
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d], "unverified": unverified}
    if _already_open and proto == "UDP":
        steps.append("您已说明防火墙放行 UDP 端口且 tcpdump 无包：请在外部指定来源用 nc -u/UDP 发包，同时在实例内 tcpdump -ni any udp port <端口> 同步抓包，区分客内服务监听/OS 防火墙/云侧拦截；仅凭当前只读信息无法确认平台侧是否拦截，可提交工单由网络专员核实。")
        dispositions.append(dispose({"text": "核实 UDP 入站是否被平台拦截"}, skill_can=False, agent_can=True,
                                    reason_code="CAPABILITY_NO_PUBLIC_API", reason="平台侧拦截核实无公开接口"))
        dispositions.append(dispose({"text": "解释 UDP 端口分层排查"}, skill_can=True))
        root.update(mechanism="UDP 端口已放行但入站无包：需按客内监听/OS防火墙/云侧分层排查；平台侧是否拦截需专员核实", confidence="speculative")
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "api_facts": {}, "success_claim": ctx.get("success_claim"),
                "customer_evidence": ctx.get("customer_evidence")}
    if not port:
        # 不得默认 8888：端口未知时先问（真实工单里 8888 常被误判为面板端口，如 X-UI 是 28154）
        steps.append("请提供要放行的端口（面板或业务端口；不同面板/业务端口不同，不能默认 8888）")
        findings.append("未提供要放行的端口，暂无法判定云侧/客内拦截层")
        unverified.append("要放行的端口号（面板/业务端口）")
        dispositions.append(dispose({"text": "确认要放行的端口", "expect": "queued"}, skill_can=False,
                                    reason_code="WAITING_CUSTOMER", reason="缺少要放行的端口"))
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": docs, "unverified": unverified}
    client_ip = ctx.get("client_cidr")
    # 层1 云侧防火墙放行
    rules, meta = client.run_paged("ListFirewallRules", {"InstanceId": iid}, region=region, list_key="FirewallRules")
    fv = {"verdict": "unknown"}
    api_facts = {}
    if meta.get("complete"):
        fv = firewall_verdict(rules, port, client_ip, protocol=proto)
        api_facts["firewall"] = {"port": port, "verdict": fv.get("verdict"),
                                 "rule_count": len(rules), "complete": True}
        findings.append(f"层1 云侧防火墙：规则 {len(rules)} 条（取全），端口 {port} 判定＝{fv['verdict']}"
                        + (f"（源范围 {fv.get('scopes')}）" if fv.get("scopes") else ""))
        if fv["verdict"] == "absent":
            root.update(mechanism=f"云侧防火墙未放行端口 {port}，公网入站被拦截", trigger="端口未放行", confidence="confirmed")
        elif fv["verdict"] == "scoped_out":
            root.update(mechanism=f"端口 {port} 放行源范围不覆盖客户出口IP", trigger="源网段未含客户出口IP", confidence="confirmed")
            steps.append("请客户用 cip.cc 核对出口IP，最小化放通（禁 0.0.0.0/0）")
            unverified.append("客户实际出口公网IP")
        elif fv["verdict"] == "dropped":
            steps.append(f"端口 {port} 存在 drop 规则；停用属可逆变更须确认（复裁升档），删除高危仅引导")
    else:
        unverified.append("防火墙规则清单（未取全）")
    # 层2 公网可达探测（支持侧本地只读；UDP/ICMP 不做 TCP 连接探测）
    if pub and proto == "TCP":
        pr = tcp_probe(pub, port)
        findings.append(f"层2 支持侧本地 TCP 探测 {pub}:{port} " + ("可达" if pr["reachable"] else f"不可达（{pr.get('reason')}）"))
        cmds.append(cmd_record(f"本地 telnet/nc {pub} {port}（支持侧只读探测）", True, "local-probe",
                               output=json.dumps(pr, ensure_ascii=False)))
    elif pub:
        findings.append(f"层2 {proto} 端口不做 TCP 连接探测：支持侧可用 nc -u 或请客户在实例内 tcpdump 抓包取证")
        unverified.append(f"客户侧 {proto} 抓包/监听证据（未取证前不得断定平台拦截）")
    # 层3 客内监听＋OS防火墙（通道A，转 OS内防火墙节点）
    steps.append("层3 客内核查（客户自执行回贴）：ss -lntp 看端口监听；服务未起→启动服务（客内写仅引导）")
    steps.append("OS 防火墙核查转 firewall/OS内防火墙 节点：ufw/iptables/firewalld/Windows防火墙（客户自执行）")
    cmds.append(cmd_record("ss -lntp / OS防火墙状态（客户自执行回贴）", False, "A"))
    unverified.append("客内服务监听与 OS 防火墙状态（客户侧取证）")
    if fv.get("verdict") in ("absent", "scoped_out") and not _already_open:
        steps.append("如需放行：控制台实例详情→防火墙添加规则（入口非 ECS 安全组）；当前只读不代执行；只扩不缩、源最小化仅客户出口IP、禁 0.0.0.0/0，数据库端口禁全网放通")
        steps.append("规则数达到上限（FirewallRuleLimitExceed）时需先清理旧规则；删除规则属高危不可逆，仅给指引不代删")
    elif fv.get("verdict") == "dropped":
        steps.append("端口存在 drop 拒绝规则：请在控制台核对并按需停用/调整；删除规则属高危不可逆仅给指引")
    safety.append("防火墙只扩不缩；源地址最小化禁 0.0.0.0/0；不得为图方便全网放通")
    internal_gap(steps, dispositions, unverified, "平台侧端口策略与后台探测核实")
    dispositions.append(dispose({"text": "删除防火墙规则"}, skill_can=False,
                                reason_code="HIGH_RISK_IRREVERSIBLE", reason="删除不可逆仅引导"))
    dispositions.append(dispose({"text": "查明端口不通原因并放行"}, skill_can=True))
    if not root["mechanism"]:
        root.update(mechanism="端口不通须按三层（云侧/客内监听/OS防火墙）逐层排除；当前证据不足以定因", confidence="speculative")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d], "unverified": unverified,
            "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
