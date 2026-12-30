#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S1 连接轴共享核心（W2.4b，2026-12-16；36号 B-v15 链＋62号台账裁定）。

纪律：
  * 凭据红线：不索要/不采集/不存储密码密钥；授权仅官方表单；客户已贴凭据→提示改密。
  * 本包严格只读：所有变更动作一律仅控制台指引，不代执行。
  * 重启前置＝低峰＋落盘＋快照（E级工单实证，溯源见39号需求台账）；快照仅引导。
  * internal（后台排查/拨测/request id 分析/系统引导状态）→ GAP/handoff。
  * 未归类簇（SSH B10/Workbench B8/实例启停 B?）不实现，须人工判读。
  * Workbench 放行网段仅工单实证无官方锚 → 不得硬答具体网段。
"""
import ipaddress
import json
import re
import socket

from _intents import dispose
from _report import cmd_record


def covers(cidr, ip):
    if not cidr:
        return False
    if str(cidr).strip() in ("0.0.0.0/0", "::/0"):
        return True
    if not ip:
        return False
    try:
        return ipaddress.ip_address(ip) in ipaddress.ip_network(str(cidr).strip(), strict=False)
    except ValueError:
        return False


def _port_match(port_expr, want):
    """防火墙 Port 支持单端口("8080")或范围("8080/8090"、"1/65535")。"""
    s = str(port_expr or "").strip()
    w = str(want).strip()
    if s == w:
        return True
    if "/" in s:
        a, b = s.split("/", 1)
        try:
            return int(a) <= int(w) <= int(b)
        except ValueError:
            return False
    return False


def _proto_match(rule_proto, protocol):
    rp = str(rule_proto or "").upper()
    if rp in ("", "ALL"):
        return True
    return protocol.upper() in [x.strip() for x in rp.replace("+", "/").split("/") if x.strip()]


def firewall_verdict(rules, port, client_ip, protocol="TCP"):
    want = str(port)
    same = [r for r in rules if _port_match(r.get("Port"), want)
            and _proto_match(r.get("RuleProtocol", ""), protocol)]
    accept = [r for r in same if str(r.get("Policy", "accept")).lower() == "accept"]
    drop = [r for r in same if str(r.get("Policy", "")).lower() == "drop"]
    covering = [r for r in accept if covers(r.get("SourceCidrIp"), client_ip)]
    if covering:
        return {"verdict": "allowed", "rules": covering}
    if accept:
        return {"verdict": "scoped_out", "rules": accept,
                "scopes": sorted({str(r.get("SourceCidrIp")) for r in accept})}
    if drop:
        return {"verdict": "dropped", "rules": drop}
    return {"verdict": "absent", "rules": []}


def tcp_probe(host, port, timeout=5):
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return {"reachable": True}
    except OSError as e:
        return {"reachable": False, "reason": type(e).__name__}


def port_check(client, iid, region, port, client_ip, findings, steps, safety, unverified, cmds, ctx=None):
    """防火墙放行三态＋本地只读 TCP 探测（direct_local，不进客户机）。"""
    rules, meta = client.run_paged("ListFirewallRules", {"InstanceId": iid}, region=region,
                                   list_key="FirewallRules")
    if meta.get("complete"):
        fv = firewall_verdict(rules, port, client_ip)
        findings.append(f"防火墙规则 {len(rules)} 条（取全）；端口 {port} 判定＝{fv['verdict']}"
                        + (f"（源范围 {fv.get('scopes')}）" if fv.get("scopes") else ""))
        if fv["verdict"] == "scoped_out":
            steps.append(f"端口 {port} 放行源范围不覆盖客户出口IP；请客户用 cip.cc 核对出口IP后最小化放通（禁 0.0.0.0/0）")
            unverified.append("客户实际出口公网IP")
            safety.append("防火墙只扩不缩；源地址最小化，不得全网放通")
        elif fv["verdict"] == "dropped":
            steps.append(f"端口 {port} 存在 drop 规则；请在控制台核对并按需停用/调整，删除属高危仅引导")
        elif fv["verdict"] == "absent":
            steps.append(f"端口 {port} 未放行：请在控制台防火墙页面放行（入口不是 ECS 控制台；当前只读，不代执行）")
        return fv
    unverified.append("防火墙放行状态（清单未取全）")
    return {"verdict": "unknown"}


def credential_discipline(steps, safety):
    steps.append("不索要/不采集面板、服务器或数据库凭据；上机授权仅走官方授权表单；"
                 "客户已在对话明文贴出凭据的，提示尽快改密并更换安全入口")
    safety.append("凭据红线：技能不存储不复述凭据内容；平台无权限代改客户密码，重置须客户本人在控制台操作")


_SNAPSHOT_ASK_RE = re.compile(r"快照|备份|回滚")
_RISK_ACTION_REQ_RE = re.compile(
    r"(?:能|可以|请|麻烦|帮我|帮忙|需要|想要|要|准备|马上|立即|直接|代为|代我).{0,18}"
    r"(?:重启|重置|删除|释放|升级|扩容|重装|迁移|变更|降配|格式化|清空)"
    r"|(?:创建|做|打|生成|立即).{0,6}(?:快照|备份)")


def snapshot_needed(question):
    """仅本轮明确请求风险操作或询问快照/备份时，才拉取 ListSnapshots。"""
    q = str(question or "").strip()
    if not q:
        return False
    if _SNAPSHOT_ASK_RE.search(q):
        return True
    return bool(_RISK_ACTION_REQ_RE.search(q))


def snapshot_before_risk(client, iid, region, findings, steps, safety, unverified, question=None):
    """按需核查快照：question 明确传入且非风险/快照相关时跳过 API 与提示。"""
    if question is not None and not snapshot_needed(question):
        return False
    snaps, meta = client.run_paged("ListSnapshots", {"InstanceId": iid}, region=region,
                                   list_key="Snapshots")
    if meta.get("complete"):
        findings.append(f"现有快照 {len(snaps)} 个（免费配额单台≤3）")
    else:
        unverified.append("快照清单（未取全）")
    steps.append("风险操作（重启/重置/上机变更）前必须先创建快照；快照不构成重置系统后的回滚能力"
                 "（重置清除系统盘数据且原快照不支持回滚）")
    safety.append("未备份不得推进风险操作；重启须业务低峰＋停应用确保数据落盘")
    return True


def rescue_guidance(steps):
    steps.append("救援模式入口在控制台远程连接菜单内；救援登录用于离线修复，原系统盘挂救援机后禁从该盘启动、禁运行其中任何程序")


def workbench_caliber(steps, unverified):
    steps.append("Workbench 连接异常可先核对实例状态/凭据/端口；其所需放行网段仅工单实证、无官方锚，不得对客硬答具体网段")
    unverified.append("Workbench 所需放行网段（无官方锚，不硬答）")
