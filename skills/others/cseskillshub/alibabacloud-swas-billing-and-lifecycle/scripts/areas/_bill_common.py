#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S8/S9 计费与迁移共享核心（W2.6，2026-12-16；43/44号 B-v15＋62号裁定）。

纪律：金融动作一律仅引导/禁止代执行；金额无公开试算（DescribePrice 仅 Buy）不得自算；
知识步不配接口（F2-A）；内部核查（欠费明细/活动权益/停售判定）→ GAP/handoff；
手机号等个人信息不存储，仅转述专员通道。
"""
import json

from _instance_lookup import find_instance, failure_reason
from _intents import dispose
from _reply_facts import instance_fact, instance_lookup_fact


def locate(client, iid, region, findings, unverified, dispositions, api_facts=None):
    if not iid:
        findings.append("未提供实例 ID，跳过账号侧实例核对")
        unverified.append("实例归属与到期时间（需客户提供实例 ID/地域）")
        return None
    res = find_instance(client, iid=iid, region=region)
    me = res.get("instance")
    if not me:
        if api_facts is not None:
            f = instance_lookup_fact(res)
            if f:
                api_facts["instance"] = f
        reason = failure_reason(res)
        findings.append("未能取得实例信息：" + reason)
        unverified.append("实例归属与到期时间")
        dispositions.append(dispose({"text": "核查计费诉求"}, skill_can=False,
                                    reason_code="INSTANCE_NOT_VISIBLE", reason=reason))
        return None
    if api_facts is not None:
        api_facts["instance"] = instance_fact(me, extras=("expired_time",))
    findings.append(f"实例 {iid}：套餐 {me.get('PlanId')}（{me.get('PlanType')}）状态 {me.get('Status')} "
                    f"业务状态 {me.get('BusinessStatus')} 到期 {me.get('ExpiredTime')} 地域 {me.get('RegionId')}")
    return me


def internal_gap(steps, dispositions, unverified, what):
    steps.append(f"{what}属内部账务/营销能力，公开接口不可查：转后端核实（诚实升级）")
    dispositions.append(dispose({"text": f"核实{what}"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_INTERNAL_ONLY", reason="内部账务/营销能力"))
    unverified.append(what)


def money_boundary(steps, safety):
    steps.append("可退金额/续费价格以控制台页面实时展示为准；DescribePrice 仅支持新购询价，无退款试算公开能力")
    safety.append("不得承诺具体可退金额或全额退款；不得自算金额；金融动作仅引导客户本人操作")
