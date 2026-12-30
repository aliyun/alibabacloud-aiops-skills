#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S9/跨账号转移（P3 计费视角；44号链；W2.6）。不支持过户；计费主体不变；活动限制。"""
import re
from _anchors import cite
from _intents import dispose
from areas._bill_common import locate, money_boundary

SCENE = "migrate/跨账号转移"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "跨账号转移的计费与归属", "mechanism": None, "trigger": None, "confidence": "confirmed"}
    me = locate(client, iid, region, findings, unverified, dispositions)
    q0 = str(ctx.get("first_question") or "")
    if re.search(r"\bECS\b|云服务器\s*ECS", q0, re.I) and not re.search(r"轻量|SWAS", q0, re.I):
        root.update(object="ECS 跨账号过户边界", mechanism="客户咨询的是 ECS 实例过户，不适用轻量应用服务器跨账号规则", confidence="confirmed")
        steps = ["您描述的是 ECS 实例，不是轻量应用服务器：ECS 过户有专门的过户流程与活动实例限制，请在 ECS 控制台/工单按对应产品流程办理。",
                 "ECS 过户是否支持、退款/计费归属与活动限制需以 ECS 侧规则和专员核实为准；本技能只读的轻量规则不能替代 ECS 核实。"]
        dispositions = [dispose({"text": "核实 ECS 过户流程"}, skill_can=False, agent_can=True,
                                reason_code="OUT_OF_DOMAIN", reason="ECS 属其他产品，需转对应产品/专员"),
                        dispose({"text": "解释 ECS 与轻量过户边界"}, skill_can=True)]
        safety = ["ECS 过户前先核对数据备份与计费归属；具体以 ECS 产品规则为准。"]
        return {"scene": SCENE, "root_cause": root, "findings": [], "steps": steps, "cmds": [],
                "dispositions": dispositions, "safety": safety, "docs": [], "unverified": [],
                "api_facts": {}, "success_claim": ctx.get("success_claim"),
                "customer_evidence": ctx.get("customer_evidence")}
    if re.search(r"域名过户|域名.*过户|域名.*转让|离职|交接", q0):
        root.update(object="域名/账号资产交接边界", mechanism="域名过户不等于轻量实例过户；需按域名、服务器、备案与网站数据分别确认交接方式", confidence="confirmed")
        steps = ["域名过户属于域名持有者过户流程，不是轻量应用服务器实例过户；请在阿里云域名控制台按域名过户/持有者变更流程办理，并按需核对实名与备案信息。",
                 "服务器与网站数据交接需先确认交接资产清单（域名、轻量实例、备案、站点/数据库数据）；轻量实例与数据不支持直接跨账号过户，可采用同地域镜像共享＋目标账号新购，或由原账号保留资产并按需协作。",
                 "离职/公司资产交接建议明确账号所有权与权限：将域名和服务器迁到公司可控账号，核对 DNS 解析、备案、证书与业务数据备份后再切换。"]
        dispositions = [dispose({"text": "办理域名过户/资产交接"}, skill_can=False, agent_can=True,
                                reason_code="ACCOUNT_SECURITY_SELF_SERVICE", reason="域名过户与账号交接需客户本人/专员操作"),
                        dispose({"text": "解释域名过户与服务器交接边界"}, skill_can=True)]
        safety = ["跨账号过户涉及账号安全与实名，不代操作；操作前先备份数据并确认域名/备案归属。"]
        return {"scene": SCENE, "root_cause": root, "findings": [], "steps": steps, "cmds": [],
                "dispositions": dispositions, "safety": safety, "docs": [], "unverified": [],
                "api_facts": {}, "success_claim": ctx.get("success_claim"),
                "customer_evidence": ctx.get("customer_evidence")}
    steps.append("SWAS 实例与数据不支持跨账号直接转移/过户；替代＝同地域镜像共享＋目标账号新购（镜像操作属 P2 侧引导）")
    docs.append(cite("K-SHARE-1"))
    steps.append("计费主体不变：原账号订单/发票/优惠归属不随迁移转移；目标账号新购自费，活动资格按目标账号判定")
    steps.append("ECS 过户有专门流程与活动限制（活动实例过户受限），属 ECS 侧能力转对应专员")
    steps.append("镜像共享免费但占配额；新购实例公网IP会变化")
    docs.append(cite("K-SNAP-1"))
    money_boundary(steps, safety)
    dispositions.append(dispose({"text": "跨账号过户SWAS"}, skill_can=False,
                                reason_code="PRODUCT_CAPABILITY_LIMIT", reason="不支持直转"))
    dispositions.append(dispose({"text": "解释跨账号迁移计费归属"}, skill_can=True))
    root.update(mechanism="跨账号迁移计费属镜像共享＋新购引导域；计费主体不变", trigger="客户过户计费诉求")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "success_claim": ctx.get("success_claim"),
            "customer_evidence": ctx.get("customer_evidence")}
