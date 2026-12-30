#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S8/欠费与账单（43号 B1–B10；W2.6）。F2-A B2/B7；账单自助查询引导。"""
import re
from _anchors import cite
from _intents import dispose
from areas._bill_common import locate, internal_gap

SCENE = "billing/欠费与账单"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器欠费与账单", "mechanism": None, "trigger": None, "confidence": "confirmed"}
    api_facts = {}
    me = locate(client, iid, region, findings, unverified, dispositions, api_facts=api_facts)
    if me and me.get("BusinessStatus") == "Overdue":
        findings.append("实例业务状态 Overdue（只读）")
    q0 = str(ctx.get("first_question") or "")
    if re.search(r"支付成功|已支付|对公汇款|订单.*不更新|订单未更新|汇款", q0):
        steps = ["对公汇款与订单支付成功不同：对公汇款需等待银行到账并完成确认，订单不会仅因发起汇款自动更新；若为对公汇款，请核对汇款是否已到账，并在费用中心→我的订单查看是否需要手动支付/确认。",
                 "若已扣款或订单仍显示未支付：请在费用中心→我的订单核对订单状态与支付记录；如确认已支付但订单状态仍异常，请凭订单号提交工单由专员核实（我无法读取您的订单/账务状态，也不代操作支付）。"]
        dispositions = [dispose({"text": "核实订单支付状态"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_INTERNAL_ONLY", reason="订单入账核实属账务后台能力"),
                        dispose({"text": "解释对公汇款与订单更新规则"}, skill_can=True)]
        root.update(mechanism="已支付/对公汇款后订单未更新：需区分到账确认与手动支付，核对订单状态或转专员核实", trigger="订单支付后未更新")
        safety = ["账务状态以费用中心订单页为准，不承诺到账时间或代操作支付。"]
        return {"scene": SCENE, "root_cause": root, "findings": [], "steps": steps, "cmds": [],
                "dispositions": dispositions, "safety": safety, "docs": [], "unverified": [],
                "api_facts": api_facts, "success_claim": ctx.get("success_claim"),
                "customer_evidence": ctx.get("customer_evidence")}
    if re.search(r"包月|24元|怎么.*欠费|为什么.*欠费|费用明细", q0):
        steps.append("包月费之外仍可能产生按量费用：套餐标注月流量配额时，超出流量包额度的出网流量会按量计费，从而出现欠费；请核对账单中具体计费项（流量超额/其他按量资源）与账期。")
        steps.append("请到费用中心→账单详情/用量明细核对流量超额用量与金额；如对计费项有疑问，可凭账单/订单号提交工单由专员核实，我无法直接读取您的账单明细或代操作账务。")
    steps.append("欠费是否停机取决于套餐是否含流量包：不含流量包已预付可正常使用；含流量包欠费将关停禁用（官方口径）")
    docs.append(cite("K-OVERDUE-1"))
    steps.append("账单/用量自助查询：费用中心→账单详情/用量明细（技能不代操作账务）")
    steps.append("超额流量按量计费；流量指出网流量入网不计费（官方口径）")
    docs.append(cite("K-FLOW-1"))
    internal_gap(steps, dispositions, unverified, "活动权益与欠费明细核查")
    dispositions.append(dispose({"text": "代客处理欠费/账单"}, skill_can=False,
                                reason_code="COMMERCIAL_SELF_SERVICE", reason="账务操作客户本人自助"))
    dispositions.append(dispose({"text": "解释欠费与账单规则"}, skill_can=True))
    root.update(mechanism="欠费账单属规则直答＋自助引导域；明细内部不可查", trigger="客户欠费账单诉求")
    safety.append("不得代操作账务；不得承诺费用减免")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"),
            "customer_evidence": ctx.get("customer_evidence")}
