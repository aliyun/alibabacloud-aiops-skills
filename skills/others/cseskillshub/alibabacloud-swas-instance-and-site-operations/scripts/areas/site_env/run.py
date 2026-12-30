#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S5/环境安装与配置（40号 B1–B10；W2.5a）。F2-A B2；D类 B10 凭据红线。"""
import re
from _intents import dispose
from areas._site_common import locate, snapshot_guidance, credential_redline, thirdparty, guest_probe

SCENE = "site/环境安装与配置"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器应用环境安装与配置", "mechanism": None, "trigger": None, "confidence": "speculative"}
    me = locate(client, iid, region, findings, unverified, dispositions)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": docs, "unverified": unverified}
    q0 = str(ctx.get("first_question") or "")
    if re.search(r"宝塔.*(?:地址|入口|web|面板)|面板.*(?:地址|入口)|bt\s*(?:default|地址)|宝塔.*多少", q0, re.I):
        root.update(object="宝塔面板 Web 地址查询", mechanism="宝塔面板 Web 地址需在实例内或控制台应用详情核对，只读接口无法直接读取面板地址", confidence="confirmed")
        if ctx.get("history_text") and re.search(r"提供|给我|发我|地址|入口|web", q0, re.I):
            steps = ["我当前无法直接读取您实例内的宝塔面板地址（只读接口不返回面板地址、端口和入口校验），这是只读权限边界；如需后台核实，请提交工单由专员核实。",
                     "请沿用上一条：在控制台实例详情→应用详情查看入口，或 SSH 以 root 管理员身份执行 bt default 获取地址/端口/校验。输出可能含登录凭据，只取面板 URL/端口，勿整段粘贴到工单。预装宝塔且未改配置时默认入口通常为公网IP的 8888 端口 /login 或安全入口路径（以实际输出为准）。"]
        else:
            steps = ["宝塔面板 Web 地址可在实例内通过 SSH 以 root 管理员身份执行 bt default 查看面板地址、端口和入口校验（输出可能含登录凭据，请只取面板 URL/端口，不要整段粘贴到工单）；预装宝塔且未改配置时默认入口通常为公网IP的 8888 端口 /login（以实际输出为准）；若命令不存在请先确认是否安装宝塔。",
                     "也可在轻量应用服务器控制台→实例详情→应用详情核对预装应用访问入口；无法读取实际地址时请按上述方式在服务器内自查，勿重复安装环境。如需后台核实，请提交工单由专员核实。"]
        dispositions = [dispose({"text": "解释宝塔面板地址查询方法"}, skill_can=True),
                        dispose({"text": "修改或重置宝塔面板配置"}, skill_can=False, reason_code="GUEST_CHANGE_GUIDE_ONLY", reason="客内配置仅引导")]
        return {"scene": SCENE, "root_cause": root, "findings": [], "steps": steps, "cmds": [],
                "dispositions": dispositions, "safety": [], "docs": [], "unverified": [],
                "api_facts": {}, "success_claim": ctx.get("success_claim"),
                "customer_evidence": ctx.get("customer_evidence")}
    steps.append("请先确认业务类型与所需环境（PHP/Java/Node 等；采集步，不猜测）")
    steps.append("环境安装推荐控制台应用镜像或宝塔一键环境；安装/升级属客内写，仅引导客户自行执行")
    guest_probe(steps, cmds, "php -v / 已装软件列表 / 站点配置检查")
    steps.append("PHP 漏洞修复方向：按 CVE 通告升级到对应分支安全版本（知识口径）；升级前兼容性确认＋快照")
    snapshot_guidance(client, iid, region, findings, steps, safety, unverified,
                      question=ctx.get("first_question"))
    credential_redline(steps, safety)
    thirdparty(steps, dispositions, "宝塔面板软件源与站点环境映射", "宝塔官方")
    thirdparty(steps, dispositions, "X-UI 等第三方面板安装脚本更新", "项目官方")
    steps.append("域名解析归属核查属 S11 域：解析未指向本实例时环境侧操作无效")
    dispositions.append(dispose({"text": "解释环境安装与配置路径"}, skill_can=True))
    root.update(mechanism="环境安装配置属应用层引导域；具体修复须客户侧执行或第三方支持", confidence="confirmed")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "success_claim": ctx.get("success_claim"),
            "customer_evidence": ctx.get("customer_evidence")}
