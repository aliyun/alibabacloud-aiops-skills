#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S11/备案（46号；W2.5c）。K-ICP-1 官方口径直答＋流程引导。"""
from _anchors import cite
import re
from _intents import dispose
from areas._site_common import locate

SCENE = "domain/备案"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器 ICP 备案", "mechanism": None, "trigger": None, "confidence": "confirmed"}
    me = locate(client, iid, region, findings, unverified, dispositions)
    if me:
        findings.append(f"实例地域 {me.get('RegionId')}（备案要求与地域相关）")
    q0 = str(ctx.get("first_question") or "")
    if re.search(r"多个备案主体|备案主体|迁入备案|另一个账户|另一个账号|新账号.*备案|其他账号.*备案|备案服务码|管理多个账户|管理多个账号|多账号|新注册|另注册|账户.*备案|账号.*备案|购买.*服务器.*备案", q0):
        root.update(object="备案主体数量与跨账号授权备案", mechanism="一个账号仅有一个备案主体；跨账号备案需用企业实名购机账号生成服务码授权", confidence="confirmed")
        if "迁入" in q0:
            steps = ["同一阿里云账号默认仅能有一个备案主体（单位或个人），同一主体下可备案多个网站/App；如需同账号管理多个不同主体，可了解“企业级备案信息管理服务”（适用条件以备案控制台为准），它不是普通迁入备案的必经步骤。",
                     "已有备案接入当前账号：在备案控制台→备案接入/新增网站提交主体材料并绑定服务器备案服务码；跨账号主体迁入/迁移：在目标账号按备案控制台指引提交迁入申请与主体材料，入口与条件以页面提示为准。"]
        else:
            steps = ["先确认限制：跨账号备案服务码授权仅适用于企业实名（不含个体工商户）账号购买的 ECS；轻量服务器不支持该跨账号授权方式，请勿按轻量购买方案预期。",
                     "可行时路径：企业实名账号购买 ECS→备案控制台生成备案服务码→授权给新注册账号→新账号用服务码提交备案；同账号管理多个主体可了解“企业级备案信息管理服务”，具体以备案控制台为准。"]
        dispositions = [dispose({"text": "解释备案主体数量与跨账号授权"}, skill_can=True),
                        dispose({"text": "代办备案/资格审批"}, skill_can=False, agent_can=True,
                                reason_code="SELF_SERVICE_ONLY", reason="备案与授权需客户本人实名提交")]
        safety = ["备案主体数量、授权条件与所需服务以阿里云备案控制台/官方规则为准，不承诺审核结果。"]
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "api_facts": api_facts if 'api_facts' in locals() else {},
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
    if re.search(r"地域.*选择|选哪.*地域|哪个地域|备案.*地域|香港.*备案|中国内地|首尔|北京", q0):
        root.update(object="轻量应用服务器地域选择与ICP备案", mechanism="需在该实例办理ICP备案时应选中国内地地域；香港/海外地域不支持ICP备案", confidence="confirmed")
        steps = ["需要在阿里云办理 ICP 备案：请选择中国内地地域（如北京、杭州等）的轻量应用服务器；中国香港/海外地域不支持 ICP 备案。",
                 "已购实例不支持直接修改地域；如已买错地域，需在目标内地地域重新购买并迁移数据，原实例按退订/到期规则处理。",
                 "备案还需域名实名、服务器绑定备案服务码等条件，具体以备案控制台提示为准。"]
        dispositions = [dispose({"text": "解释备案地域选择"}, skill_can=True),
                        dispose({"text": "变更实例地域或重新购买"}, skill_can=False, agent_can=True,
                                reason_code="COMMERCIAL_SELF_SERVICE", reason="新购/退订需客户自行操作")]
        safety = ["已创建实例不能直接改地域，重新购买前先评估数据迁移与费用。"]
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "api_facts": api_facts if 'api_facts' in locals() else {},
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
    steps.append("中国内地地域服务器对外提供网站服务前须 ICP 备案；非中国内地地域不需要备案（官方口径）")
    steps.append("备案服务号：中国内地地域且购买时长≥3个月（含续费累计），每台服务器最多可申请 5 个（官方口径）")
    docs.append(cite("K-ICP-1"))
    steps.append("备案流程走阿里云备案系统自助提交（初审/管局审核）；时长以管局为准，不承诺具体天数")
    steps.append("备案与域名解析是两件事：备案通过前域名解析到内地服务器可能被阻断；解析配置属域名解析子场景")
    dispositions.append(dispose({"text": "代办备案"}, skill_can=False,
                                reason_code="SELF_SERVICE_ONLY", reason="备案须客户本人实名提交"))
    dispositions.append(dispose({"text": "解释备案要求与流程"}, skill_can=True))
    root.update(mechanism="备案属规则直答＋自助流程引导域", trigger="客户备案诉求")
    safety.append("不得承诺备案通过或审核时长")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "success_claim": ctx.get("success_claim"),
            "customer_evidence": ctx.get("customer_evidence")}
