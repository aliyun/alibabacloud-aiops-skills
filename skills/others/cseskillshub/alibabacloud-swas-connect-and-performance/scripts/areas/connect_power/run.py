#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S1/实例启停异常（36号 B1–B10；W2.4b）。

F2-A：B1 停止中耗时机制解释/B7 atop 建议＝知识步不配接口；F2-B：B9 拆「告知＋快照」。
启动/停止＝写操作未实测→guide-only；重启＝高危仅引导；卡停止/卡启动→internal GAP。
"""
import re

from _anchors import cite
from _intents import dispose
from areas._perf_common import locate_instance, internal_gap, reboot_guidance
from areas._connect_common import snapshot_before_risk, credential_discipline, snapshot_needed

SCENE = "connect/实例启停异常"


def run(client, ctx):
    iid = ctx.get("instance_id")
    region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器实例启停状态", "mechanism": None, "trigger": None,
            "confidence": "speculative"}
    api_facts = {}
    me, _ = locate_instance(client, iid, region, findings, unverified, dispositions)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety, "docs": docs,
                "unverified": unverified}
    status, biz = me.get("Status"), me.get("BusinessStatus")
    q0 = str(ctx.get("first_question") or "")
    need_risk = snapshot_needed(q0)
    if status in ("Stopping", "Starting", "Pending", "Resetting", "Upgrading") or re.search(r"重启|停止中|强制重启", q0):
        steps.insert(0, "重启卡在停止中一般5-10分钟、最长不超过15分钟，期间在释放进程和内存，无法人工干预；"
                        "强制重启需您本人在控制台操作。请刷新控制台查看，超过15分钟仍未恢复请在此反馈或提交工单，"
                        "由专员进一步核实处理。")
    api_facts["instance"] = {"region": me.get("RegionId") or region, "status": status,
                             "business_status": biz, "disable_reason": me.get("DisableReason")}
    findings.append(f"实例状态 {status} / 业务状态 {biz}"
                    + (f" / 禁用原因 {me.get('DisableReason')}" if me.get("DisableReason") else ""))
    if status in ("Stopping", "Starting", "Pending", "Resetting", "Upgrading"):
        root.update(mechanism=f"实例处于 {status} 过渡态；状态流转耗时属平台底层机制，公开接口无进度明细",
                    trigger="实例状态流转中", confidence="confirmed")
        steps.append("过渡态（停止中/启动中等）的底层耗时机制：状态流转需要时间，期间操作可能排队；"
                     "长时间卡滞属异常，须后端核实，不得硬判原因")
        internal_gap(steps, dispositions, unverified, "实例卡状态流转的后台排查")
        safety.append("不得在过渡态反复下发启停指令；不得承诺流转完成时间")
    elif status == "Stopped":
        steps.append("实例已停止：启动属写操作（未实测前仅引导）——请客户在控制台启动实例；"
                     "启动后确认状态 Running 再验证业务")
        dispositions.append(dispose({"text": "启动实例"}, skill_can=False,
                                    reason_code="CHANGE_UNVERIFIED_GUIDE_ONLY",
                                    reason="实例启动接口 未经 W1.2 实测，仅引导"))
    elif biz == "Overdue" or me.get("DisableReason") == "FINANCIAL":
        steps.append("欠费/锁定导致不可用：是否关停取决于套餐是否含流量包；先结清欠费再启动")
        docs.append(cite("K-OVERDUE-1"))
    elif status == "Running":
        findings.append("实例 Running：启停诉求可能已自行恢复或属客户侧感知；请客户确认当前现象")
        steps.append("请客户侧确认实例状态与业务是否已恢复；如仍异常按现象转对应链（登录/性能）")
    if need_risk or status in ("Stopping", "Starting", "Pending", "Resetting", "Upgrading"):
        steps.append("停止实例会中断全部业务；重启属高危仅引导；任何启停操作前确认数据落盘")
    snapshot_before_risk(client, iid, region, findings, steps, safety, unverified, question=q0)
    if need_risk:
        reboot_guidance(steps, safety, dispositions)
    steps.append("持续观测建议客户安装配置 atop 监控（知识建议，不代执行）")
    credential_discipline(steps, safety)
    dispositions.append(dispose({"text": "解释启停状态与恢复路径"}, skill_can=True))
    if not root["mechanism"]:
        root.update(mechanism="启停异常根因待核（状态/欠费/客户侧感知）；当前证据不足以定因",
                    confidence="speculative")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
            "cmds": cmds, "dispositions": dispositions, "safety": safety,
            "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
