#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S10/入侵与挖矿（45号；深读 30 单）。低支撑簇仅分支提示；引导取证与隔离，不硬判。"""
import re
from _intents import dispose
from areas._site_common import locate, snapshot_guidance, guest_probe

SCENE = "security/入侵与挖矿"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器入侵与挖矿处置", "mechanism": None, "trigger": None, "confidence": "speculative"}
    api_facts = {}
    me = locate(client, iid, region, findings, unverified, dispositions, api_facts=api_facts)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": docs, "unverified": unverified}
    q0 = str(ctx.get("first_question") or "")
    q_all = q0 + " " + str(ctx.get("history_text") or "")

    # 1) Webshell / 网站被篡改
    if re.search(r"webshell|后门|篡改|恶意代码|木马文件|网页.*改", q_all, re.I):
        steps = ["云安全中心提示 Webshell/后门时，回滚快照只能恢复当时的数据，不能消除被利用的漏洞入口，攻击者可能再次植入；请先保留告警截图与文件路径作为证据，再排查并修复网站/插件漏洞。",
                 "处置顺序：限制公网访问或隔离业务→修复漏洞并删除后门文件（可在云安全中心按量开通主机安全防护做查杀）→更换服务器登录密码/SSH 密钥及网站后台密码→核查计划任务、启动项与异常进程。",
                 "若 CPU 已跑满、SSH/面板无法操作，先通过控制台查看实例状态并尝试救援模式/VNC 取证；不要直接重启导致内存取证丢失；如无法自行处置，如需专员进一步核实，请提交工单并附上告警截图与时间。"]
        dispositions = [dispose({"text": "清除 Webshell 与修复漏洞"}, skill_can=False,
                                reason_code="GUEST_CHANGE_GUIDE_ONLY", reason="客内清除/修复属写操作仅引导"),
                        dispose({"text": "解释 Webshell 处置顺序"}, skill_can=True)]
        safety = ["勿只回滚快照而不修漏洞；处置前保留证据，重置/重装前确认数据备份"]
        root.update(object="Webshell/网站篡改处置", mechanism="攻击者利用Web漏洞植入后门；快照回滚只恢复数据不修复入口", confidence="confirmed")
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [], "unverified": ["后门文件具体路径与Web日志（客户侧取证）"],
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}

    # 2) 勒索病毒/需要备份恢复
    if re.search(r"勒索|加密.*文件|文件.*加密|备份.*快照|快照.*备份", q_all):
        steps = ["遭遇勒索/疑似加密时先隔离实例：停止对外服务、保留实例与日志作为证据，不要贸然重装或覆盖磁盘；检查是否有事件前的快照可用。",
                 "轻量每实例最多支持 3 个快照，快照单独存放、不占实例资源且无固定保存时长（不删除且未欠费即保留）；若有可用快照可先用快照创建新实例验证数据，再决定是否恢复，避免直接覆盖当前实例。",
                 "若没有快照或本地备份，勒索加密后的数据无法通过只读接口恢复；如需进一步核实或安全处置建议，请提交工单并附上告警/文件特征。"]
        dispositions = [dispose({"text": "恢复勒索加密数据"}, skill_can=False,
                                reason_code="PRODUCT_CAPABILITY_LIMIT", reason="无备份/快照无法恢复"),
                        dispose({"text": "解释快照保留与隔离顺序"}, skill_can=True)]
        safety = ["先隔离并保留证据，勿轻易重装/覆盖；快照回滚前先验证备份可用"]
        root.update(object="勒索病毒与快照恢复", mechanism="无事件前快照/备份时无法回滚加密数据；快照最多3个且独立存放", confidence="confirmed")
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [], "unverified": ["加密文件范围与事件时间（客户侧取证）"],
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}

    # 3) 异常队列/异常进程/CPU 100%/疑似挖矿
    if re.search(r"未知.*队列|多了一个.*队列|RabbitMQ|MQ|CPU.*100|占用.*100|异常进程|挖矿|矿机|xmrig", q_all, re.I):
        steps = ["先按入侵迹象取证：核对云安全中心告警与时间，在实例内执行 top / ps auxf / netstat -antp，检查异常进程、外连 IP、计划任务、启动项与未知公钥；Redis/RabbitMQ 等中间件若暴露公网要检查弱口令与未授权访问并限制来源。",
                 "若确认被植入恶意程序或 CPU 被异常占用，单纯结束进程或只做一次查杀可能再次中招；请先对磁盘创建快照留存证据并备份业务数据，再彻底清理或重置系统盘为干净镜像。",
                 "重置系统会清除系统盘数据，务必先验证快照/备份；如需安全专员协助研判，请提交工单并附上进程/告警截图。"]
        dispositions = [dispose({"text": "清除恶意进程与挖矿程序"}, skill_can=False,
                                reason_code="HIGH_RISK_GUIDE_ONLY", reason="清除/重置属高危客内写仅引导"),
                        dispose({"text": "解释入侵取证与重置路径"}, skill_can=True)]
        safety = ["先取证并创建快照，再清理或重置；不得承诺查杀一次即彻底清除"]
        root.update(object="异常进程/入侵排查", mechanism="异常队列、异常进程或 CPU 100% 可能来自暴露服务被利用或入侵植入，需取证确认", confidence="speculative")
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [], "unverified": ["异常进程/外连/持久化证据（客户侧取证）"],
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}

    # 4) 举报阿里云 IP 攻击 / 对外爆破
    if re.search(r"举报|攻击.*阿里云|阿里云.*IP.*爆破|爆破.*IP|是否.*贵司用户", q_all):
        steps = ["收到其他 IP（包括可能是阿里云 IP）攻击/爆破时，售后工单不能直接对第三方实例做封禁；可通过阿里云举报中心提交举报，由安全团队核查处置。",
                 "举报建议附上：云安全中心告警截图、攻击源 IP/时间、目标端口、进程或连接日志；同时先在轻量控制台防火墙收窄 SSH 等管理端口的来源 IP（只允许可信 IP 或 IP/32），关闭 0.0.0.0/0 全端口放行。",
                 "云上 IP 可能是用户主动发起，也可能是被入侵后作为跳板；是否属于阿里云用户及处置结果由举报中心核实，不对客承诺封禁结果。"]
        dispositions = [dispose({"text": "封禁第三方攻击源IP"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_INTERNAL_ONLY", reason="第三方处置需举报中心/安全团队"),
                        dispose({"text": "指导举报材料与防火墙收窄"}, skill_can=True)]
        safety = ["不得在对话中要求提供他人账号信息；只提供公开举报路径"]
        root.update(object="攻击源举报与暴露面收敛", mechanism="售后无法直接封禁第三方IP；通过举报中心提交证据并收窄自身防火墙", confidence="confirmed")
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [], "unverified": ["攻击源归属与处置结果（举报中心核实）"],
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}

    # 5) 域名/站点因违规内容被封停（安全事件交叉）
    if re.search(r"违法不良信息|内容.*封禁|站点.*停封|被停封|封停", q_all):
        steps = ["内容违规封禁与主机入侵是两条处置线：封禁判定依据与解封需按通知中的申诉/整改通道处理，售后只读无法直接解除；同时建议自查站点是否被植入恶意页面或跳转。",
                 "排查站点文件、Web 日志与计划任务是否有异常改动；若怀疑被入侵，先取证并修复漏洞后再提交整改/申诉材料。"]
        dispositions = [dispose({"text": "解除内容违规封停"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_INTERNAL_ONLY", reason="违规封禁判定与解除需安全/内容团队"),
                        dispose({"text": "解释封停申诉与自查路径"}, skill_can=True)]
        root.update(object="站点内容封停与入侵自查", mechanism="内容封禁按违规处置通道申诉，需同时排查站点是否被入侵篡改", confidence="speculative")
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": ["不对封禁结果作承诺；不以只读接口臆造违规证据"], "docs": [],
                "unverified": ["封禁具体依据（需按通知/专员核实）"],
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}

    findings.append("本链深读已扩充至 30 单，但仍以分支提示为主，不作决定性判据")
    steps.append("请客户说明需调取的日志类型与入侵源方式（采集步）；确认实例IP，救援模式登录执行 top 排查（客户自执行）")
    guest_probe(steps, cmds, "top / 异常进程 / 计划任务 / 应用日志目录检查（救援模式或客户自执行）")
    steps.append("账号封禁通报来源核查属内部能力，转后端（GAP）；封禁规则按官方口径答复，不予承诺解封")
    dispositions.append(dispose({"text": "核查封禁来源与解封"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_INTERNAL_ONLY", reason="封禁判定与解除属内部安全能力"))
    steps.append("平台安全协议责任义务按官方条款解释（知识口径）；后续快照备份建议（告知＋快照拆步）")
    snapshot_guidance(client, iid, region, findings, steps, safety, unverified,
                      question=ctx.get("first_question"))
    steps.append("挖矿/后门清除属客内写且高危：仅引导客户自行处置或重装（重置高危仅引导）；不得代执行清除")
    dispositions.append(dispose({"text": "清除挖矿/后门"}, skill_can=False,
                                reason_code="HIGH_RISK_GUIDE_ONLY", reason="清除属高危客内写仅引导"))
    dispositions.append(dispose({"text": "解释入侵处置路径"}, skill_can=True))
    unverified.append("入侵源与持久化范围（须客户侧取证）")
    root.update(mechanism="入侵处置属引导链；根因须客户侧取证，不硬判", confidence="speculative")
    safety.append("不得作决定性判据；不得承诺解封或清除效果")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
