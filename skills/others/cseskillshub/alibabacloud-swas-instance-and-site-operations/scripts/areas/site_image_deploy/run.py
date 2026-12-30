#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S5/镜像选择与部署（40号应用镜像部署 B1–B10；W2.5a）。未归类 B5 不实现；F2-A B4/B9。"""
import re
from _intents import dispose
from areas._site_common import locate, snapshot_guidance, credential_redline, thirdparty, guest_probe

SCENE = "site/镜像选择与部署"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器应用镜像部署", "mechanism": None, "trigger": None, "confidence": "speculative"}
    me = locate(client, iid, region, findings, unverified, dispositions)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": docs, "unverified": unverified}
    q0 = str(ctx.get("first_question") or "")
    if re.search(r"Windows\s*Server|windows\s*20\d{2}|数据中心版|图形界面|图形化", q0, re.I):
        _wm = re.search(r"(Windows\s*Server\s*(?:20\d{2})?)", q0, re.I)
        _wver = _wm.group(1).strip() if _wm else "Windows Server"
        if not re.search(r"20\d{2}", _wver, re.I):
            _wm2 = re.search(r"20\d{2}", q0)
            _wver = (_wver + " " + _wm2.group(0)) if _wm2 else _wver
        root.update(object=f"{_wver} 镜像图形界面", mechanism=f"阿里云轻量提供的 {_wver} 数据中心版镜像默认带桌面体验（图形界面）", confidence="confirmed")
        steps = [f"{_wver} 数据中心版镜像默认带图形界面（桌面体验），购买后可通过远程桌面连接；如购买页有备注/实例名称等按需填写即可，不影响系统镜像。",
                 "首次登录需在控制台重置密码后使用远程桌面（RDP 3389）；请仅在防火墙按需放行必要来源 IP，具体以购买页/镜像说明为准。"]
        dispositions.append(dispose({"text": "解释 Windows Server 2025 镜像与图形界面"}, skill_can=True))
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [], "unverified": [],
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
    if re.search(r"php|PHP|wordpress|WordPress", q0):
        _nophp = bool(re.search(r"command.*不存在|命令不存在|not found|找不到.*php", q0, re.I))
        root.update(object="WordPress 镜像 PHP 版本查看与升级", mechanism="", confidence="confirmed")
        if _nophp:
            steps = ["先看运行版本：WordPress 后台→工具→站点健康→服务器查看 PHP 版本；php -v 不存在不代表未预装，可看控制台应用详情镜像类型，并用 ps -ef | grep php-fpm、whereis php 定位后执行 /路径/php -v 或 php-fpm -v。",
                     "辨别部署：看应用详情、php-fpm 路径或 /www/server/php（宝塔）。通用步骤：先快照备份站点/数据库→按 PHP 官方安全公告与下载页选修复版（修复线如 8.2.35+、8.3.36+、8.4.27+、8.5.12+，以公告为准；8.1及更早停更）→预装镜像按指引原地升级或迁移/重建（重置清空系统盘）→升级后核对 php -v、站点健康及功能。需专员核实时请补充镜像类型、PHP 版本与已尝试方式。"]
        else:
            steps = ["查 PHP 版本：SSH php -v 与站点健康/php-fpm 对照；站内升级非云控制台，只读不代操作。",
                     "看应用详情或 /www/server/php（宝塔）辨别部署。请补充漏洞通告/编号，按 PHP 官方安全公告与下载页核对修复线与最低版本（如 8.2.35+、8.3.36+、8.4.27+、8.5.12+，8.1及更早停更，以公告为准）：预装镜像先确认原地升级，否则迁移/重建（重置清空系统盘，先备份站点/数据库）；宝塔先装目标 PHP 再切换；系统包确认修复版后升级；升级后核对 php -v、站点健康及功能；升级前先快照。需专员进一步核实。"]
        dispositions = [dispose({"text": "解释WordPress镜像PHP版本查看与升级路径"}, skill_can=True),
                        dispose({"text": "代客户升级PHP或修改系统配置"}, skill_can=False, agent_can=True,
                                reason_code="GUEST_WRITE_CHANNEL_PENDING", reason="客内软件升级仅引导")]
        safety = []
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [], "unverified": [],
                "api_facts": {},
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
    steps.append("应用镜像信息在控制台实例详情→应用详情查看（应用初始账号/入口）；请客户确认是否宝塔安装的 WordPress 等（采集步）")
    steps.append("PHP 各分支安全版本基线按官方通告（知识口径）；升级属客内写仅引导")
    guest_probe(steps, cmds, "应用版本/站点配置/报错日志检查")
    steps.append("升级前兼容性确认＋快照备份；官方预装镜像的应用层问题仍归业务侧/第三方")
    snapshot_guidance(client, iid, region, findings, steps, safety, unverified,
                      question=ctx.get("first_question"))
    credential_redline(steps, safety)
    thirdparty(steps, dispositions, "应用镜像内软件缺陷", "应用官方/宝塔官方")
    steps.append("在线无法定位的部署问题转离线工单继续排查（诚实升级）")
    dispositions.append(dispose({"text": "排查应用镜像部署问题"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_INTERNAL_ONLY", reason="深层部署问题需离线排查"))
    dispositions.append(dispose({"text": "解释应用镜像部署路径"}, skill_can=True))
    root.update(mechanism="应用镜像部署问题属应用层引导域，需客户侧执行或提交工单进一步排查", confidence="confirmed")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "success_claim": ctx.get("success_claim"),
            "customer_evidence": ctx.get("customer_evidence")}
