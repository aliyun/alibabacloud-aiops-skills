#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S8/到期释放与保留（43号 B1–B10；W2.6）。F2-A B1/B3/B7 知识步。"""
import re
from _anchors import cite
from _intents import dispose
from areas._bill_common import locate, internal_gap

SCENE = "billing/到期释放与保留"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器到期释放与保留", "mechanism": None, "trigger": None, "confidence": "confirmed"}
    api_facts = {}
    me = locate(client, iid, region, findings, unverified, dispositions, api_facts=api_facts)
    q0 = str(ctx.get("first_question") or "")
    if re.search(r"试用|不用了|香港|4\s*核|8\s*[gG]|公网\s*IP|购买|怎么配置|删掉|做好了吗|协助我修改|申请香港", q0, re.I):
        root.update(object="试用实例处置与香港轻量实例选购", mechanism="试用实例处置与香港4核8G选购指引", trigger="试用实例处置与香港实例选购")
        steps = ["我未删除也无法代删/下单：试用实例不用时请在控制台→轻量/费用中心核对到期时间，按页面提示退订/释放或等到期释放（能否退以页面为准）。",
                 "香港4核8G：在轻量购买页选中国香港、4核8G规格并按业务峰值选带宽/镜像/时长（现有实例能否升级以升级页为准）；新实例公网IP在控制台→实例列表/概览查看（我未下单，暂无新IP）。释放前另行备份。"]
        dispositions = [dispose({"text": "解释试用实例处置与香港实例选购"}, skill_can=True),
                        dispose({"text": "代删试用实例或下单购买"}, skill_can=False, agent_can=True,
                                reason_code="COMMERCIAL_SELF_SERVICE", reason="释放/购买需客户本人在控制台操作")]
        safety = ["不能代删/释放或下单；退订/释放前先另行备份数据，是否可退以页面为准。"]
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "api_facts": api_facts,
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
    steps.append("到期立刻停服无法访问；第16天释放实例，快照与自定义镜像一并释放且不可恢复（官方口径）")
    docs.append(cite("K-EXPIRE-1"))
    steps.append("到期后登录与代取文件边界：停服后无法登录取数据；释放前续费可恢复；平台不代取文件（知识口径）")
    steps.append("公网IP到期后不支持保留（官方口径）；如需保留数据请在释放前续费或备份迁移")
    docs.append(cite("K-IP-1"))
    steps.append("首购优惠资格退订/释放后不恢复（知识口径）；优惠方案诉求转商务申请")
    docs.append(cite("K-PROMO-1"))
    internal_gap(steps, dispositions, unverified, "到期状态后台核查与优惠方案审批")
    dispositions.append(dispose({"text": "保留到期实例/IP"}, skill_can=False,
                                reason_code="PRODUCT_CAPABILITY_LIMIT", reason="到期释放与IP保留按官方口径"))
    dispositions.append(dispose({"text": "解释到期释放与保留规则"}, skill_can=True))
    root.update(mechanism="到期释放属官方规则直答域；保留诉求按能力边界答复", trigger="客户到期保留诉求")
    safety.append("不得承诺到期后数据/IP可保留；不得套用 ECS 15天保留口径")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"),
            "customer_evidence": ctx.get("customer_evidence")}
