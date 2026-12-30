#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S10/漏洞通告与修复（45号 B1–B10；W2.5c）。F2-C B3 客户自执行；F2-A B9；CRIT B8 判据待核不实现。"""
import re
from _intents import dispose
from areas._site_common import locate, snapshot_guidance, guest_probe

SCENE = "security/漏洞通告与修复"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器漏洞通告与修复", "mechanism": None, "trigger": None, "confidence": "speculative"}
    me = locate(client, iid, region, findings, unverified, dispositions)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": docs, "unverified": unverified}
    steps.append("请客户提供告警短信/通告截图以核实通告内容（采集步）；阻断机制与入侵推测属知识口径，须证据支撑不硬判")
    q0 = str(ctx.get("first_question") or "")
    if re.search(r"更换操作系统|换系统|重装系统|更换系统|换服务器", q0) and not re.search(r"漏洞|PHP|风险通告", q0, re.I):
        root.update(object="轻量应用服务器更换操作系统/更换服务器", mechanism="更换操作系统需在控制台重置系统/更换镜像（会清空系统盘，需先快照）；如需换服务器/换地域则不支持直接变更，需新建实例迁移", confidence="confirmed")
        steps = ["更换操作系统入口：控制台→轻量应用服务器→实例详情→重置系统/更换镜像（或在创建/更换时选择目标系统镜像）；该操作会清空系统盘数据，操作前必须先为实例创建快照/备份重要数据。",
                 "若客户说的“换服务器”是更换实例/公网IP/地域：轻量实例不支持直接改名换地域或换IP，需在目标地域重新购买并迁移数据；请先确认想更换的是操作系统、实例还是IP。"]
        dispositions = [dispose({"text": "更换操作系统或实例"}, skill_can=False,
                                reason_code="HIGH_RISK_GUIDE_ONLY", reason="重置系统/更换镜像属高风险操作仅引导"),
                        dispose({"text": "解释更换操作系统/服务器边界"}, skill_can=True)]
        safety = ["重置/更换系统会清空系统盘数据；先快照备份并确认业务低峰期操作。"]
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "api_facts": {},
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
    steps.append("先核对业务实际使用的 PHP 版本（Web 服务/FPM 使用的版本可能与命令行 php -v 不同，请同时通过 php -v、php-fpm -v 或站点探针核对），再对照官方通告确认是否在受影响范围")
    guest_probe(steps, cmds, "php -v / 组件版本核查")
    steps.append("如受影响：先在控制台创建快照/备份重要数据，再将对应 PHP 分支升级/更新到官方安全版本，重启 Web/FPM 服务后再次核对版本并复验漏洞修复")
    snapshot_guidance(client, iid, region, findings, steps, safety, unverified,
                      question=ctx.get("first_question"))
    steps.append("重置系统属高危仅引导；是否 DDoS 等攻击类型须客户侧证据确认（采集步）")
    dispositions.append(dispose({"text": "修复漏洞"}, skill_can=False,
                                reason_code="GUEST_CHANGE_GUIDE_ONLY", reason="客内写仅引导"))
    dispositions.append(dispose({"text": "解释漏洞通告与修复路径"}, skill_can=True))
    unverified.append("通告属实性与环境版本（客户侧取证）")
    root.update(mechanism="漏洞修复属知识＋客户侧执行引导域；先核对实际运行版本与官方通告受影响范围，再备份升级复验", confidence="speculative")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "success_claim": ctx.get("success_claim"),
            "customer_evidence": ctx.get("customer_evidence")}
