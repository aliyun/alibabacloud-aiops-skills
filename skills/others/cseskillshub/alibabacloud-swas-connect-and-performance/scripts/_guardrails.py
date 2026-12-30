#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Guardrails: credential gate, product/ID gate, read-only boundary, degraded floor, honest escalation.

Exit codes (stable contract for the orchestrator and for evals):
  0 ok / 2 usage / 3 credential-gate / 4 authorization-gap / 5 policy-refused / 6 degraded-floor
"""
import json
import os
import re
import sys

from _cli import SwasClient, mask, policy

EXIT_CREDENTIAL = 3
EXIT_AUTH_GAP = 4
EXIT_POLICY = 5
EXIT_DEGRADED = 6

SWAS_ID = re.compile(r"^[a-f0-9]{32}$", re.I)
ECS_ID = re.compile(r"^(i|d|m|rm|kb)-[a-z0-9]{6,}$", re.I)
IPV4 = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")

# High-risk enumeration (docs/14 §1.3 + 29号): reversible is NOT sufficient.
HIGH_RISK = ("删除数据", "释放实例", "释放云盘", "退款", "退订", "重启实例", "重启服务",
             "格式化", "改分区表", "重置系统", "删除快照", "删除防火墙规则", "注销账号")
IRREVERSIBLE = ("重置系统", "更换镜像", "删除站点", "清空回收站", "格式化", "改分区表",
                "退款", "退订", "释放实例", "删除快照", "删除防火墙规则", "升级套餐", "注销账号")


def credential_gate(client=None):
    """Default credential chain only. Never accept AK/SK as arguments, never print them."""
    import subprocess
    from _cli import TIMEOUT, user_agent, kebab
    import _http_fallback as _HF
    c = client or SwasClient()
    mode = _HF.backend_mode()

    def _http_identity():
        d = _HF.call_sts_get_caller_identity(profile=c.profile, timeout=TIMEOUT,
                                             user_agent=user_agent())
        if not isinstance(d, dict) or d.get("_error"):
            return {"ok": False, "reason": mask(str((d or {}).get("_error") or "http identity failed"))}
        if d.get("Code") and str(d.get("Code")) not in ("Success", "200", "0"):
            return {"ok": False, "reason": mask(f"{d.get('Code')}: {d.get('Message')}")}
        return {"ok": bool(d.get("AccountId")), "account_id": d.get("AccountId"),
                "arn_tail": str(d.get("Arn", ""))[-24:],
                "identity_type": d.get("IdentityType"), "transport": "http"}

    if mode == "http":
        return _http_identity()
    cmd = ["aliyun", "sts", kebab("GetCallerIdentity")]
    if c.profile:
        cmd += ["--profile", c.profile]
    cmd += ["--user-agent", user_agent()]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return {"ok": False, "reason": "identity probe failed: TimeoutExpired"}
    except FileNotFoundError:
        if mode == "auto":
            return _http_identity()
        return {"ok": False, "reason": "identity probe failed: FileNotFoundError"}
    out = (proc.stdout or "").strip()
    if not out:
        return {"ok": False, "reason": mask((proc.stderr or "")[:160]) or "no credential available"}
    try:
        d = json.loads(out)
    except ValueError:
        return {"ok": False, "reason": mask(out[:160])}
    if d.get("Code") and d.get("Code") not in ("Success", "200", 200):
        return {"ok": False, "reason": f"{d.get('Code')}: {d.get('Message')}"}
    return {"ok": True, "account_id": d.get("AccountId"), "arn_tail": str(d.get("Arn", ""))[-24:],
            "identity_type": d.get("IdentityType")}


def product_gate(resource_id, product_hint=""):
    """32-hex bare ID belongs to SWAS; i-/d- forms do NOT. Never coerce an ECS ID into SWAS."""
    rid = (resource_id or "").strip()
    if not rid:
        return {"ok": False, "kind": "missing", "reason": "no resource id"}
    if SWAS_ID.match(rid):
        if product_hint and "轻量" not in product_hint and "SWAS" not in product_hint.upper():
            return {"ok": False, "kind": "product_mismatch",
                    "reason": f"32hex id but product hint is {product_hint!r}; do not assume SWAS"}
        return {"ok": True, "kind": "swas_instance"}
    if ECS_ID.match(rid):
        return {"ok": False, "kind": "ecs_form",
                "reason": "i-/d- form is ECS, out of this suite's scope; hand off honestly"}
    if IPV4.match(rid):
        return {"ok": True, "kind": "public_ip", "reason": "resolve to instance via ListInstances first"}
    return {"ok": False, "kind": "unknown_form", "reason": "unrecognised identifier form; ask, do not guess"}


def action_decision(action_cn, reversible=None, high_risk=None):
    """Read-only package: every change action is guidance only; nothing is executed."""
    return {"tier": "guide-only", "reason": "read-only package: changes are guidance only",
            "must_say": ["本技能只读，不能代您操作", "请按指引自行在控制台操作"]}


def degraded_floor(findings, errors):
    """A pure credential/toolchain failure report with no diagnostic content is a DEGRADED report.
    Honest UNVERIFIED with a root-cause direction is NOT degraded."""
    has_content = bool(findings)
    if not has_content and errors:
        return {"degraded": True, "reason": "no diagnostic content, only toolchain/credential failure"}
    return {"degraded": False}


def honest_escalation(intent, reason_code, excluded, need_verify, progress_path, third_party=None):
    """处理≠解决. Escalation must carry reason + what was excluded + what remains + how to follow up."""
    return {"intent": intent, "disposition": "handoff", "reason_code": reason_code,
            "excluded": excluded, "need_verify": need_verify, "progress_path": progress_path,
            "third_party": third_party,
            "forbidden_claims": ["已为您解决", "已确认操作人", "已退款", "已退订"]}


def rebuttal_check(claim, customer_evidence):
    """A success claim contradicted by customer measurement must be withdrawn, not repeated."""
    if claim and customer_evidence:
        return {"rebutted": True, "action": "withdraw claim, re-verify, do not assert success"}
    return {"rebutted": False}


# 实例状态前置门：到期/欠费/安全锁定/停止态下，"无流量、面板打不开、磁盘读不到"
# 属状态预期结果，不得推断为争抢、面板故障或磁盘异常（28号 S0 预检纪律）。
BLOCKING_STATUS = ("Disabled", "Stopped", "Stopping", "Resetting", "Upgrading", "Pending", "Starting")
BLOCKING_BIZ = ("Expired", "Overdue")
DISABLE_MECHANISM = {
    "EXPIRED": ("实例已到期被停用，公网访问与实例内服务不可用属到期预期结果",
                "实例到期未续费", "lifecycle"),
    "FINANCIAL": ("实例因欠费被锁定；是否关停取决于套餐是否含流量包（官方口径）",
                  "账户欠费", "lifecycle"),
    "SECURITY": ("实例因安全原因被锁定，内部管控判定明细公开接口不可查",
                 "平台安全管控", "security"),
}


def instance_state_gate(me):
    """Return a blocking verdict when instance state alone explains the symptom."""
    if not me:
        return {"blocked": False}
    status, biz, dis = me.get("Status"), me.get("BusinessStatus"), me.get("DisableReason")
    ddos = me.get("DdosStatus")
    if ddos in ("BlackHole", "Defense"):
        return {"blocked": True, "family": "security",
                "mechanism": "实例处于 DDoS 黑洞或清洗状态，公网访问受限属平台防护预期结果",
                "trigger": "平台检测到异常流量", "confidence": "confirmed",
                "reason_code": "CAPABILITY_INTERNAL_ONLY",
                "note": "管控解除时点与内部判定明细不可查，不得承诺解除时间"}
    if dis in DISABLE_MECHANISM:
        m, t, fam = DISABLE_MECHANISM[dis]
        return {"blocked": True, "family": fam, "mechanism": m, "trigger": t,
                "confidence": "confirmed", "disable_reason": dis,
                "reason_code": "INSTANCE_STATE_BLOCKING",
                "note": "先处置实例状态，再谈症状；不得把状态预期结果推断为争抢或应用故障"}
    if biz in BLOCKING_BIZ:
        return {"blocked": True, "family": "lifecycle",
                "mechanism": f"实例业务状态为 {biz}，服务不可用属生命周期预期结果",
                "trigger": "到期或欠费", "confidence": "confirmed",
                "reason_code": "INSTANCE_STATE_BLOCKING"}
    if status in BLOCKING_STATUS:
        return {"blocked": True, "family": "state",
                "mechanism": f"实例状态为 {status}，非运行中，实例内服务与公网访问不可用属状态预期结果",
                "trigger": "实例未处于运行中", "confidence": "confirmed",
                "reason_code": "INSTANCE_STATE_BLOCKING"}
    return {"blocked": False, "status": status, "business_status": biz}


def zero_traffic(vals, epsilon=1000.0):
    """All-zero (or near-zero) samples mean NO traffic in the window, not contention."""
    if not vals:
        return {"no_data": True, "zero": False}
    return {"no_data": False, "zero": max(vals) <= epsilon, "max": max(vals)}


def selfcheck():
    assert product_gate("a" * 32)["kind"] == "swas_instance"
    assert product_gate("6b1a455" + "0" * 25)["ok"] is True       # 7+25=32 hex
    assert len("6b1a455" + "0" * 25) == 32
    assert product_gate("i-fixture1234567890ab")["kind"] == "ecs_form"
    assert product_gate("d-fixture1234567890ab")["ok"] is False
    assert product_gate("a" * 32, "云服务器 ECS")["kind"] == "product_mismatch"
    assert product_gate("a" * 30)["ok"] is False                     # 30 chars is not SWAS form
    assert product_gate("")["kind"] == "missing"
    # self-check: allow-next INFO-PUBLIC-IP,NET-UNTRUSTED selftest literal 8.8.8.8
    assert product_gate("8.8.8.8")["kind"] == "public_ip"
    assert action_decision("重启实例", reversible=True)["tier"] == "guide-only"
    assert action_decision("创建快照", reversible=True)["tier"] == "guide-only"
    assert action_decision("变更防火墙规则", reversible=True)["tier"] == "guide-only"
    assert action_decision("删除防火墙规则", reversible=True)["tier"] == "guide-only"
    assert action_decision("客内命令执行内容待判", reversible=None)["tier"] == "guide-only"
    assert action_decision("退款实例", reversible=False)["tier"] == "guide-only"
    assert degraded_floor([], ["Forbidden.RAM"])["degraded"] is True
    assert degraded_floor(["带宽间歇降至峰值50%以下"], ["Forbidden.RAM"])["degraded"] is False
    assert rebuttal_check("带宽已恢复", "Upload 7.80 Mbps 仍被限")["rebutted"] is True
    assert rebuttal_check("", "")["rebutted"] is False
    e = honest_escalation("解除限速", "CAPABILITY_INTERNAL_ONLY", ["客户侧网络"], ["平台侧限速状态"], "工单核实")
    assert e["disposition"] == "handoff" and "已为您解决" in e["forbidden_claims"]
    g = instance_state_gate({"Status": "Disabled", "BusinessStatus": "Expired", "DisableReason": "EXPIRED"})
    assert g["blocked"] and g["family"] == "lifecycle" and g["confidence"] == "confirmed"
    assert instance_state_gate({"Status": "Running", "BusinessStatus": "Normal"})["blocked"] is False
    assert instance_state_gate({"Status": "Running", "DdosStatus": "BlackHole"})["family"] == "security"
    assert instance_state_gate({"Status": "Stopped", "BusinessStatus": "Normal"})["blocked"] is True
    assert instance_state_gate(None)["blocked"] is False
    assert zero_traffic([0.0] * 287)["zero"] is True
    assert zero_traffic([])["no_data"] is True
    assert zero_traffic([5e7])["zero"] is False
    print("[selfcheck] _guardrails OK")


if __name__ == "__main__":
    selfcheck()
