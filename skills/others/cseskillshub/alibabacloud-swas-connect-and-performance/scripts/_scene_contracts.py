#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SWAS 场景回复契约（P0）：高频场景的事实展示/边界句/去套话约束。

只放高频代表场景；未登记场景使用全局默认（不改变现有行为）。
脚本内常量（scripts/ 仅允许可执行代码），由 sync_core 同步到三包。
"""
import re

CONTRACTS = {
    "connect/实例启停异常": {
        "friendly_status": True,
        "max_fact_sentences": 1,
        "suppress_hedge_head": True,
        "suppress_generic_selfserve": True,
        "suppress_generic_handoff": True,
        "prose": True,
        "kb_max_clauses": 1,
        "max_safety_sentences": 1,
        "fallback_step": "重启卡在停止中一般5-10分钟、最长不超过15分钟，期间在释放进程和内存，无法人工干预；"
                         "强制重启需您本人在控制台操作。请刷新控制台查看，超过15分钟仍未恢复请在此反馈或提交工单，"
                         "由专员进一步核实处理。",
        "running_step": "控制台已显示运行中，请刷新页面确认状态后继续业务；如仍无法访问，再按登录/业务异常排查。",
        "disclosure_kind": "internal_handoff",
        "disclosure_text": "如超过15分钟仍未恢复，请在此反馈或提交工单。",
        "disclosure_texts": {
            "internal_handoff": "如超过15分钟仍未恢复，请在此反馈或提交工单。",
            "selfserve_readonly": "只读核查，不能代您操作；请在控制台刷新确认状态。",
        },
        "must_not_claim": ["已代您重启", "已强制重启"],
    },
    "firewall/端口放行": {
        "friendly_status": True,
        "max_fact_sentences": 1,
        "suppress_hedge_head": True,
        "suppress_generic_selfserve": True,
        "disclosure_kind": "selfserve_readonly",
        "disclosure_text": "只读核查，不能代您操作；请在控制台按上述步骤配置并确认生效。",
        "must_not_claim": ["已为您放行端口", "已添加防火墙规则"],
    },
    "firewall/防火墙规则配置": {
        "friendly_status": True,
        "max_fact_sentences": 1,
        "suppress_hedge_head": True,
        "suppress_generic_selfserve": True,
        "disclosure_kind": "selfserve_readonly",
        "disclosure_text": "只读核查，不能代您操作；请在控制台按上述步骤配置并确认生效。",
        "must_not_claim": ["已为您修改防火墙规则"],
    },
    "security/安全锁定与解封": {
        "suppress_hedge_head": True,
        "max_fact_sentences": 1,
        "max_safety_sentences": 1,
        "disclosure_kind": "internal_handoff",
        "disclosure_text": "如需专员进一步核实，请提交工单并附上相关信息。",
        "must_not_claim": ["已代您解封", "已代您申诉"],
    },
    "bandwidth/带宽跑满与限速": {
        "suppress_hedge_head": True,
        "max_fact_sentences": 1,
        "max_safety_sentences": 1,
        "disclosure_kind": "selfserve_readonly",
        "disclosure_text": "具体规格以控制台页面为准。",
        "must_not_claim": ["已为您解除限速", "已确认平台限速"],
    },
    "billing/升降配": {
        "suppress_hedge_head": True,
        "max_fact_sentences": 1,
        "max_safety_sentences": 1,
        "disclosure_kind": "selfserve_readonly",
        "must_not_claim": ["已代您升级", "已代您降配"],
    },
    "site/环境安装与配置": {
        "suppress_hedge_head": True,
        "max_fact_sentences": 1,
        "max_safety_sentences": 1,
        "disclosure_kind": "selfserve_readonly",
        "must_not_claim": ["已代您安装", "已代您修复"],
    },
    "security/暴力破解与异常登录": {
        "suppress_hedge_head": True,
        "max_fact_sentences": 1,
        "max_safety_sentences": 1,
        "disclosure_kind": "internal_handoff",
        "must_not_claim": ["已代您封禁", "已代您修改防火墙"],
    },
    "image/更换操作系统": {
        "suppress_hedge_head": True,
        "suppress_generic_selfserve": True,
        "max_fact_sentences": 1,
        "max_safety_sentences": 1,
        "disclosure_kind": "internal_handoff",
        "must_not_claim": ["已代您重置系统", "已代您更换操作系统"],
    },
    "connect/SSH连接失败": {
        "friendly_status": True,
        "max_fact_sentences": 1,
        "suppress_hedge_head": True,
        "suppress_generic_selfserve": True,
        "disclosure_kind": "selfserve_readonly",
        "disclosure_text": "只读核查，不能代您操作；请在控制台按上述步骤核对并确认生效。",
        "must_not_claim": ["已代您登录", "已修复SSH"],
    },
    "bandwidth/跨境与地域访问": {
        "friendly_status": True,
        "max_fact_sentences": 1,
        "suppress_hedge_head": True,
        "suppress_generic_selfserve": True,
        "disclosure_kind": "internal_handoff",
        "disclosure_text": "跨境链路与封禁明细需专员核实，请提交工单由网络工程师跟进。",
        "must_not_claim": ["已确认IP被封", "已解除封禁"],
    },
    "disk/快照与备份": {
        "friendly_status": True,
        "max_fact_sentences": 1,
        "suppress_hedge_head": True,
        "suppress_generic_selfserve": True,
        "disclosure_kind": "selfserve_readonly",
        "disclosure_text": "只读核查，不能代您操作；请在控制台按上述步骤操作并确认快照状态。",
        "must_not_claim": ["已代您创建快照", "已回滚"],
    },
    "refund/退款退订": {
        "max_fact_sentences": 1,
        "suppress_hedge_head": True,
        "suppress_generic_selfserve": True,
        "disclosure_kind": "selfserve_readonly",
        "disclosure_text": "优惠券退回与活动资格以费用中心页面为准，我这边无法代您查询或申请。",
        "must_not_claim": ["已为您退款", "已代您退订"],
    },
    "billing/到期释放与保留": {
        "max_fact_sentences": 1,
        "suppress_hedge_head": True,
        "suppress_generic_selfserve": True,
        "disclosure_kind": "selfserve_readonly",
        "disclosure_text": "只读核查，不能代您操作；具体到期/释放状态请以控制台显示为准。",
        "must_not_claim": ["已为您保留数据", "已恢复实例"],
    },
}


def contract_for(scene):
    """按场景取契约；支持 S 码/路由命名空间按子场景名后缀匹配。"""
    s = str(scene or "")
    if s in CONTRACTS:
        return CONTRACTS[s]
    suffix = s.split("/", 1)[-1] if "/" in s else s
    for k, v in CONTRACTS.items():
        if k.split("/", 1)[-1] == suffix:
            return v
    return {}


def validate_contracts():
    errs = []
    for scene, c in CONTRACTS.items():
        if not scene or "/" not in scene:
            errs.append("bad scene: %r" % scene)
        dt = c.get("disclosure_text") or ""
        if dt and len(dt) > 45:
            errs.append("%s disclosure_text too long (%d)" % (scene, len(dt)))
        for bad in c.get("must_not_claim") or []:
            if "已代" in bad and not c.get("must_not_claim"):
                errs.append("%s bad must_not_claim" % scene)
        if c.get("disclosure_kind") not in (None, "internal_handoff", "selfserve_readonly"):
            errs.append("%s bad disclosure_kind" % scene)
        if not isinstance(c.get("max_fact_sentences", 1), int):
            errs.append("%s max_fact_sentences must be int" % scene)
    return errs


if __name__ == "__main__":
    e = validate_contracts()
    assert not e, e
    assert contract_for("S1/实例启停异常") == CONTRACTS["connect/实例启停异常"]
    assert contract_for("unknown/场景") == {}
    print("[selfcheck] _scene_contracts OK (%d scenes)" % len(CONTRACTS))
