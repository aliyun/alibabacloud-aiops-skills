#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S5/S6 site/image 共享核心（W2.5a，2026-12-16；40/41号 B-v15＋62号裁定）。

纪律：写动作一律 guide-only（系统重置接口 高危；自定义镜像创建接口 等未实测）；
凭据红线（D 类步仅官方授权表单）；知识步不配接口（F2-A）；第三方（宝塔/PHP官方）诚实转接；
未归类簇不实现。
"""
import json
import re

from _instance_lookup import find_instance, failure_reason
from _intents import dispose
from _report import cmd_record
from _reply_facts import classify_error, fact_result, instance_fact, instance_lookup_fact


def locate(client, iid, region, findings, unverified, dispositions, api_facts=None):
    if not iid:
        findings.append("未提供实例 ID，跳过账号侧实例核对")
        unverified.append("实例归属与镜像类型（需客户提供实例 ID/地域）")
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
        unverified.append("实例归属与镜像类型")
        dispositions.append(dispose({"text": "核对实例归属与状态"}, skill_can=False,
                                    reason_code="INSTANCE_NOT_VISIBLE", reason=reason))
        return None
    if api_facts is not None:
        api_facts["instance"] = instance_fact(me)
    img = me.get("Image") or {}
    findings.append(f"实例 {iid}：镜像 {img.get('ImageName')}（{img.get('ImageType')}/{img.get('OsType')}）"
                    f" 状态 {me.get('Status')} 地域 {me.get('RegionId')}")
    return me


_SNAPSHOT_RELEVANT_RE = re.compile(
    r"快照|备份|回滚|重启|重置|删除|释放|扩容|升级|重装|迁移|格式化|清空|变更|修改|改权限|创建镜像|更换|恢复")


def snapshot_needed(question):
    q = str(question or "").strip()
    if not q:
        return False
    _rule_only = (re.search(r"不能选择|能否|是否|能不能|可以吗|支持.*吗|吗[？?]?$|规则|资格|限制", q)
                  and not re.search(r"帮我|请帮|我要|准备|立即|马上|现在|执行|操作", q))
    if _rule_only:
        return False
    return bool(_SNAPSHOT_RELEVANT_RE.search(q))


def snapshot_guidance(client, iid, region, findings, steps, safety, unverified, api_facts=None, question=None):
    if question is not None and not snapshot_needed(question):
        return False
    snaps, meta = client.run_paged("ListSnapshots", {"InstanceId": iid}, region=region,
                                   list_key="Snapshots")
    if api_facts is not None:
        usable = sum(1 for s in snaps if isinstance(s, dict) and s.get("Status") == "accomplished")
        fields = {"total": len(snaps), "usable": usable}
        if meta.get("complete"):
            api_facts["snapshots"] = fact_result("ok", fields) if snaps else fact_result("empty")
        elif snaps:
            api_facts["snapshots"] = fact_result("partial", fields)
        else:
            api_facts["snapshots"] = fact_result(classify_error(meta.get("error")), {})
    if meta.get("complete"):
        findings.append(f"现有快照 {len(snaps)} 个（免费配额单台≤3）")
    else:
        unverified.append("快照清单（未取全）")
    steps.append("环境变更/升级/重置前必须先创建快照；重置系统清除系统盘数据且原快照不支持回滚")
    safety.append("未备份不得推进变更；客户拒绝备份不得继续")
    return True


def credential_redline(steps, safety):
    steps.append("不索要/不采集面板、服务器、数据库凭据或邮箱代重置；授权仅官方授权表单；"
                 "客户已贴凭据→提示尽快改密")
    safety.append("凭据红线：技能不存储不复述凭据；代重置密码属禁止类")


def thirdparty(steps, dispositions, what, target):
    steps.append(f"{what}属第三方应用层：技能只给只读取证指引，修复由客户自行执行或转{target}")
    dispositions.append(dispose({"text": f"修复{what}"}, skill_can=False,
                                reason_code="THIRD_PARTY_SOFTWARE",
                                reason=f"属第三方，转{target}", third_party=target))


def guest_probe(steps, cmds, label):
    steps.append(f"客内只读取证（客户自执行并回贴）：{label}")
    cmds.append(cmd_record(f"{label}（客户自执行回贴）", False, "A"))


def alidns_records(client, domain):
    """跨产品只读核查（alidns DescribeDomainRecords），分页取全并区分权限/失败状态。"""
    all_recs, total, page = [], None, 1
    perms = ("forbidden", "accessdenied", "unauthorized", "notauthorized",
             "incorrectdomainuser", "permission")
    while page <= 5:
        data = client.run_cross("alidns", "DescribeDomainRecords",
                                {"DomainName": domain, "PageSize": "500", "PageNumber": str(page)})
        if not isinstance(data, dict) or data.get("_error"):
            err = str((data or {}).get("_error") or "alidns failed")[:160]
            code = str((data or {}).get("_code") or "")
            state = "permission_denied" if any(m in (err + " " + code).lower() for m in perms) else "unavailable"
            return {"_error": err, "_state": state, "code": code}
        batch = (data.get("DomainRecords") or {}).get("Record") or []
        all_recs.extend(batch)
        total = data.get("TotalCount")
        if total is not None and len(all_recs) >= int(total):
            break
        if not batch:
            break
        page += 1
    complete = total is None or len(all_recs) >= int(total)
    ips = [r.get("Value") for r in all_recs
           if isinstance(r, dict) and r.get("Type") == "A" and r.get("Value")]
    return {"ips": ips, "total": total if total is not None else len(all_recs),
             "complete": complete, "_state": "ok" if complete else "partial"}

def covers(cidr, ip):
    import ipaddress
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


def firewall_verdict(rules, port, client_ip, protocol="TCP"):
    want = str(port)
    same = [r for r in rules if str(r.get("Port")) == want
            and str(r.get("RuleProtocol", "")).upper() in (protocol.upper(), "ALL")]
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
