#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S6/更换操作系统（41号 B1–B10；W2.5a）。系统重置接口 高危仅引导；F2-A B8。"""
import re
from _anchors import cite
from _intents import dispose
from areas._site_common import locate, snapshot_guidance

SCENE = "image/更换操作系统"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器操作系统更换", "mechanism": None, "trigger": None, "confidence": "confirmed"}
    api_facts = {}
    me = locate(client, iid, region, findings, unverified, dispositions)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": docs, "unverified": unverified}
    q0 = str(ctx.get("first_question") or "")
    if re.search(r"共享|别的账号|其他账号|其他.*镜像|自定义镜像.*(?:可用|支持|选择)|重置.*镜像", q0):
        root.update(object="重置系统与自定义镜像范围", mechanism="重置系统不支持选择其他账号共享的自定义镜像；仅支持公共镜像与当前账号自定义镜像", confidence="confirmed")
        steps = ["直接回答：重置系统不支持选择其他账号共享的自定义镜像；可选范围为公共镜像（含系统镜像/应用镜像）和当前账号下的自定义镜像。",
                 "请在控制台→轻量应用服务器→实例详情→更换操作系统/重置系统→镜像选择查看当前可用镜像；重置会清空系统盘数据且不可恢复，操作前先备份/创建快照。"]
        dispositions = [dispose({"text": "解释重置系统可用镜像范围与高危边界"}, skill_can=True)]
        safety = ["重置系统会清空系统盘数据且不可恢复，操作前先备份/创建快照。"]
        return {"scene": SCENE, "root_cause": root, "findings": [], "steps": steps, "cmds": [],
                "dispositions": dispositions, "safety": safety, "docs": [], "unverified": [],
                "api_facts": {}, "success_claim": ctx.get("success_claim"),
                "customer_evidence": ctx.get("customer_evidence")}
    imgs = client.run("ListImages", {"RegionId": region}, region=region)
    if not imgs.get("_error"):
        api_facts["images"] = {"public_count": len(imgs.get("Images") or [])}
        findings.append("已读取地域公共镜像列表（只读）；目标镜像须与客户确认（如 Ubuntu 24）")
    cimgs = client.run("ListCustomImages", {"RegionId": region}, region=region)
    if not cimgs.get("_error"):
        api_facts.setdefault("images", {})["custom_count"] = len(cimgs.get("CustomImages") or [])
        findings.append(f"自定义镜像 {len(cimgs.get('CustomImages') or [])} 个（只读）")
    steps.append("更换操作系统＝重置系统：清除系统盘数据且不可恢复，原快照不支持回滚；属高危仅引导不代执行")
    steps.append("重置前必须完成数据备份或迁移；请客户确认目标镜像与数据处置")
    snapshot_guidance(client, iid, region, findings, steps, safety, unverified,
                      question=ctx.get("first_question"))
    steps.append("替代路径：退订重购（数据备份前置＋年度额度＋活动价不恢复＋IP会变）；退订属金融动作仅引导")
    docs.append(cite("K-REFUND-1"))
    steps.append("退款资格/金额无公开试算接口，以退订页实时判定为准（采集订单号核实属内部）")
    dispositions.append(dispose({"text": "重置系统更换操作系统"}, skill_can=False,
                                reason_code="HIGH_RISK_IRREVERSIBLE", reason="清除数据不可逆，仅引导"))
    dispositions.append(dispose({"text": "解释更换操作系统路径与后果"}, skill_can=True))
    root.update(mechanism="更换操作系统属高危不可逆动作；技能仅引导＋备份前置", trigger="客户诉求更换OS")
    safety.append("不得代执行 系统重置接口；不得承诺重置后可回滚")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
