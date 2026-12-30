#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S10/安全锁定与解封（45号；W2.5c）。未归类簇×3 不实现；F2-A B8/B10。"""
import re
from _intents import dispose
from areas._site_common import locate

SCENE = "security/安全锁定与解封"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器安全锁定与解封", "mechanism": None, "trigger": None, "confidence": "speculative"}
    me = locate(client, iid, region, findings, unverified, dispositions)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": docs, "unverified": unverified}
    dis = me.get("DisableReason")
    findings.append(f"实例禁用原因 {dis or '无'} / DDoS {me.get('DdosStatus')}（只读）")
    if dis == "SECURITY":
        root.update(mechanism="实例被平台安全锁定，公网访问受限属管控预期结果",
                    trigger="平台检测到安全风险", confidence="confirmed")
    q0 = str(ctx.get("first_question") or "")
    q_all = q0 + " " + str(ctx.get("history_text") or "")
    _cloudinit_req = bool(re.search(r"cloud-init|CVE-\d", q_all, re.I))
    _vuln_req = bool(re.search(r"漏洞修复|版本兼容|APT.*hold|hold\s*锁定|apt-mark|SocketMode|FIFO|hotplugd", q_all, re.I))
    _generic_notice = bool(re.search(r"异常行为|恶意行为|安全风险通知|24\s*小时内|整改|封禁", q_all))
    if _cloudinit_req or (_vuln_req and not _generic_notice):
        _cv = (re.search(r"cloud-init\s*(?:版本[：:\s]*)?(\d+\.\d+[\w.\-]*)", q_all, re.I)
               or re.search(r"版本[：:\s]*(\d+\.\d+\.\d+[\w.\-]*)", q_all)
               or re.search(r"(\d+\.\d+\.\d+[\w.\-]*)", q_all))
        _ver = _cv.group(1) if _cv else ""
        _has_hold = bool(re.search(r"APT.*hold|hold\s*锁定|被\s*hold|apt-mark|APT\s*状态.*hold", q_all, re.I))
        _fifo = bool(re.search(r"SocketMode|FIFO|drop-in|hotplugd", q_all, re.I))
        root.update(object="cloud-init 漏洞修复与版本兼容咨询", mechanism="客户咨询 cloud-init 漏洞修复/版本兼容，不是平台安全锁定", trigger="漏洞修复与版本兼容咨询", confidence="confirmed")
        _fifo_step = "当前 FIFO 已是 600 root:root 时可暂不停止/删除 FIFO，延到维护窗口重启验证 drop-in/SocketMode 持久生效；重启后在实例内用 ls -l/systemctl show 核对重建 FIFO 权限/属主、SocketMode 及 hotplugd/ntfy/Nginx；官方更新后按发布说明验证兼容即可继续用原实例（通常保留 drop-in）。"
        _q_ans = "如已按官方方案临时缓解，可评估延到维护窗口再升级验证，不必立即中断业务；升级前先快照，升级后重启并按官方说明验证。"
        _v_ans = ("cloud-init 漏洞修复咨询（" + _ver if _ver else "cloud-init 漏洞修复咨询（请先执行 cloud-init --version 确认版本）") + ("；先确认阿里云已发布该定制包受支持修复版本与升级路径，再解除 APT hold 升级；未确认前按官方通告配置临时缓解（按官方说明调整 cloud-init hotplugd 的 SocketMode 并重新加载服务配置）并评估业务影响" if _has_hold else "") + "；请对照官方 CVE-2024-11584 通告确认修复版本与回滚方案。"
        if re.search(r"已创建.{0,40}10-permissions|已执行.{0,30}systemctl\s+daemon-reload|目前实际\s*FIFO", q_all):
            steps = [_fifo_step, _q_ans]
        else:
            steps = [_v_ans, _q_ans]
        dispositions = [dispose({"text": "解释cloud-init漏洞修复与版本兼容"}, skill_can=True),
                        dispose({"text": "核实cloud-init版本与包升级兼容"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_INTERNAL_ONLY", reason="版本兼容与包验证需专员核实")]
        safety = ["升级/重启前先创建快照；是否立即重启以暴露面与维护窗口评估，具体以官方通告为准。"]
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "api_facts": {},
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
    _account_risk = bool(re.search(
        r"多账户|多个.{0,4}(?:账号|账户)|关联.{0,4}(?:账号|账户)|活动.{0,4}风控|活动.{0,4}关停|"
        r"账号下.{0,8}(?:所有|全部)?活动实例|账号级|重建.{0,8}(?:关停|锁定)|重新创建.{0,8}(?:关停|锁定)|"
        r"所有活动实例", q_all, re.I))
    _single_notice = bool(re.search(
        r"异常行为|恶意行为|安全风险通知|24\s*小时内|整改|封禁|自行关停|已经将服务器关停|已将服务器关停|"
        r"关停.{0,8}重新开机", q_all, re.I))
    if _account_risk:
        root.update(object="账号级活动风控关停",
                    mechanism="系统可能检测到多个关联阿里云账号参与活动，触发账号级活动风控，关停范围覆盖账号下所有活动实例及服务",
                    trigger="账号级多账户活动风控", confidence="speculative")
        steps = [
            "您描述的情况更接近账号级活动风控：系统可能检测到多个关联阿里云账号参与活动（不等同于账号分享或他人使用服务器）。",
            "该风控会关停账号下所有活动实例及服务（含 ECS、SWAS、百炼等），不止单台实例；重新创建实例仍可能被关停，因为判据是账号状态。",
            "请使用阿里云主账号（RAM 子账号不支持）按通知或控制台提供的活动申诉表单提交申诉，审核时效约 2 个工作日；风控判定明细属内部规则，结果以审核通知为准。需专员进一步核实。",
        ]
        dispositions = [dispose({"text": "解释账号级多账户活动风控"}, skill_can=True),
                        dispose({"text": "核实并申诉解除账号风控"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_INTERNAL_ONLY",
                                reason="风控命中明细与申诉审核属内部能力，仅能按官方活动申诉表单处理")]
        safety = ["不得披露风控判定明细；不得承诺解封时间或审核结果。"]
        if not root["mechanism"]:
            root.update(mechanism="账号级多账户活动风控可能关停账号下全部活动实例及服务，需走活动申诉", confidence="speculative")
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "api_facts": {},
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
    if _single_notice or any(k in q0 for k in ("关停", "开机", "整改", "申诉", "通知", "其他资源", "其他服务器", "影响")):
        root.update(object="异常行为安全风险通知处置",
                    mechanism="客户收到异常行为/安全风险通知，客户自行关机仅作临时降险，需在 24 小时内整改或反馈",
                    trigger="异常行为安全风险通知", confidence="speculative")
        steps = [
            "不会影响您账号下其他正常使用的资源。建议尽快排查是否存在被攻击或异常进程，防止这台服务器被关停。",
            "暂时关机不能替代整改，请在通知要求的 24 小时内完成整改或反馈；反馈入口按通知通过官网工单或电话提交。",
            "如需专员进一步核实，请提交工单并附上相关信息。",
        ]
        dispositions = [dispose({"text": "解释异常行为安全风险通知与影响范围"}, skill_can=True),
                        dispose({"text": "解释整改反馈与只读边界"}, skill_can=True)]
        safety = []
        if not root["mechanism"]:
            root.update(mechanism="请按通知要求整改或反馈，暂时关机仅临时降低风险", confidence="speculative")
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "api_facts": {},
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
    steps = [
        "请先核对通知类型：若为异常行为/安全风险通知，按单实例通知在 24 小时内整改或反馈；若为多账户参与活动/活动风控，则属账号级关停，需用主账号按活动申诉表单处理，重新创建实例也不能规避。",
        "锁定原因明细与解除时点需专员进一步核实；如需核对实例归属，请提供实例ID或公网IP，申诉后留意通知/控制台进度。",
    ]
    dispositions.append(dispose({"text": "解除安全锁定"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_INTERNAL_ONLY",
                                reason="锁定判定与解除属内部安全能力；申诉走官方表单"))
    dispositions.append(dispose({"text": "解释锁定原因与申诉路径"}, skill_can=True))
    unverified.append("锁定明细与审核进度（内部能力）")
    safety.append("不得承诺解封时间；不得解释内部判定细节")
    if not root["mechanism"]:
        root.update(mechanism="请按通知要求整改或反馈，暂时关机仅临时降低风险", confidence="speculative")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "success_claim": ctx.get("success_claim"),
            "customer_evidence": ctx.get("customer_evidence")}
