#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S4 性能轴共享核心（W2.4a，2026-12-16；39号 B-v15/探针链＋62号台账裁定）。

纪律：
  * F-C：DescribeMonitorData 仅 8 指标白名单；无 BPS/延迟/宿主机事件指标，不得声称可测。
  * 进程级占用无公开接口 → 通道 A 客户自执行（top/atop/ps）；atop 占用极小（E级工单实证，溯源见39号需求台账）。
  * 重启＝高危仅引导；前置＝业务低峰＋数据落盘＋快照（E级工单实证，溯源见39号需求台账）；不得代执行。
  * internal（后台监测/宿主机事件/云盘限流状态）→ GAP/handoff，不得硬判「底层异常/已解除」。
  * 知识步不配接口（62号 F2-A）；跨域步降级分支/转接（62号 F3）。
"""
import json
import time

from _guardrails import instance_state_gate
from _instance_lookup import find_instance, failure_reason
from _intents import dispose
from _report import cmd_record
from _reply_facts import instance_fact, instance_lookup_fact

GB = 1024 ** 3
ALLOWED_METRICS = {
    "MEMORY_ACTUALUSEDSPACE", "DISKUSAGE_USED", "CPU_UTILIZATION",
    "VPC_PUBLICIP_INTERNETOUT_RATE", "VPC_PUBLICIP_INTERNETIN_RATE",
    "DISK_READ_IOPS", "DISK_WRITE_IOPS", "FLOW_USED",
}


def monitor(client, iid, metric, region, hours=24, period=300):
    if metric not in ALLOWED_METRICS:
        return {"_error": f"MetricName {metric} 不在官方 8 指标白名单，拒绝透传（F-C）"}, []
    end = int(time.time()); start = end - hours * 3600
    iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
    d = client.run("DescribeMonitorData",
                   {"InstanceId": iid, "MetricName": metric, "Period": period,
                    "StartTime": iso(start), "EndTime": iso(end)}, region=region)
    raw = d.get("Datapoints")
    pts = []
    if isinstance(raw, str) and raw.strip():
        try:
            v = json.loads(raw)
            pts = v if isinstance(v, list) else []
        except ValueError:
            pts = []
    elif isinstance(raw, list):
        pts = raw
    return d, pts


def values(pts):
    out = []
    for p in pts or []:
        if not isinstance(p, dict):
            continue
        for k in ("Average", "Maximum", "Value"):
            if k in p:
                try:
                    out.append(float(p[k]))
                except (TypeError, ValueError):
                    pass
                break
    return out


def locate_instance(client, iid, region, findings, unverified, dispositions, api_facts=None):
    if not iid:
        findings.append("未提供实例 ID，跳过账号侧实例核对")
        unverified.append("实例归属与规格（需客户提供实例 ID/地域）")
        return None, None
    res = find_instance(client, iid=iid, region=region)
    me = res.get("instance")
    if not me:
        if api_facts is not None:
            f = instance_lookup_fact(res)
            if f:
                api_facts["instance"] = f
        reason = failure_reason(res)
        findings.append("未能取得实例信息：" + reason)
        unverified.append("实例归属与规格")
        dispositions.append(dispose({"text": "核对实例归属与状态"}, skill_can=False,
                                    reason_code="INSTANCE_NOT_VISIBLE", reason=reason))
        return None, None
    if api_facts is not None:
        api_facts["instance"] = instance_fact(me)
    return me, {"resolution": res.get("resolution"), "region": res.get("region")}


def state_gate_block(me, findings, steps, safety, docs, dispositions, root, symptom):
    gate = instance_state_gate(me)
    findings.append(f"实例状态 {me.get('Status')} / 业务状态 {me.get('BusinessStatus')} / DDoS {me.get('DdosStatus')}"
                    + (f" / 禁用原因 {me.get('DisableReason')}" if me.get("DisableReason") else ""))
    if gate["blocked"]:
        root.update(mechanism=gate["mechanism"], trigger=gate.get("trigger"),
                    confidence=gate.get("confidence", "confirmed"))
        findings.append("状态前置门命中：" + gate.get("note", "先处置实例状态"))
        steps.append(f"先处置实例状态（续费/解除欠费/解除锁定/启动实例），再评估{symptom}")
        safety.append(f"不得把到期/停用导致的无响应推断为平台争抢或底层异常")
        dispositions.append(dispose({"text": "恢复实例可用状态"}, skill_can=False,
                                    reason_code=gate.get("reason_code", "INSTANCE_STATE_BLOCKING"),
                                    reason="续费与解除锁定属商业/内部动作，仅引导"))
        return True
    return False


def process_locate_guidance(steps, cmds, unverified):
    steps.append("进程级占用无公开接口：请在实例内自执行只读命令定位（客户自执行并回贴）："
                 "top/ps aux --sort=-%mem 看内存、ps aux --sort=-%cpu 看CPU；持续观测用 atop")
    cmds.append(cmd_record("top / ps aux --sort=-%mem / atop（客户自执行并回贴）", False, "A"))
    steps.append("atop 是监控工具，性能占用很小，不会拖累实例；需先安装并配置记录间隔才能回溯历史异常时刻")
    unverified.append("进程级占用来源（公开接口无进程级数据，须客户侧取证）")


def reboot_guidance(steps, safety, dispositions):
    steps.append("重启属高危操作仅引导不代执行；前置三条：业务低峰期＋停止应用确保数据落盘＋先创建快照"
                 "（内存中未落盘数据重启会丢失）")
    safety.append("重启会中断该实例全部业务；未备份不得建议立即重启")
    dispositions.append(dispose({"text": "重启实例恢复"}, skill_can=False,
                                reason_code="HIGH_RISK_GUIDE_ONLY",
                                reason="重启属高危枚举，即使可逆也仅引导"))


def internal_gap(steps, dispositions, unverified, what):
    steps.append(f"{what}属平台内部能力，公开接口不可查：转后端核实，不得硬判")
    dispositions.append(dispose({"text": f"核实{what}"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_INTERNAL_ONLY",
                                reason="内部监测/宿主机事件/限流状态无公开接口"))
    unverified.append(what)
