#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S5/应用层错误（40号 B1–B10；W2.5a）。F2-A B1/B5/B9；F2-B B3 快照拆步；D类 B8。"""
from _intents import dispose
from areas._site_common import locate, snapshot_guidance, credential_redline, thirdparty, guest_probe

SCENE = "site/应用层错误"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器应用层错误", "mechanism": None, "trigger": None, "confidence": "speculative"}
    me = locate(client, iid, region, findings, unverified, dispositions)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": docs, "unverified": unverified}
    steps.append("请客户提供报错页面截图与访问地址（采集步，不索取凭据）")
    steps.append("应用层错误分层：Web 服务状态→站点配置→PHP/运行时→数据库连接（客户自执行回贴）")
    guest_probe(steps, cmds, "systemctl status nginx/apache / 站点错误日志 / php-fpm 状态检查")
    steps.append("对当前状态创建快照后再做变更（告知＋快照拆步）；重启 Web/PHP 属客内写仅引导")
    snapshot_guidance(client, iid, region, findings, steps, safety, unverified,
                      question=ctx.get("first_question"))
    credential_redline(steps, safety)
    thirdparty(steps, dispositions, "宝塔面板自身缺陷", "宝塔官方")
    steps.append("域名解析/证书问题属 S11 域；后台访问受限须确认是否有 IP 限制（客户自证）")
    dispositions.append(dispose({"text": "排查应用层错误"}, skill_can=True))
    root.update(mechanism="应用层错误属第三方/客户侧引导域；技能只读取证＋指引，不代修复", confidence="confirmed")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "success_claim": ctx.get("success_claim"),
            "customer_evidence": ctx.get("customer_evidence")}
