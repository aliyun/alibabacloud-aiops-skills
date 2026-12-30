#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic read-only capability evidence.

This module turns verified customer-authorized read APIs into a small,
customer-safe evidence brief.  It never writes, never returns raw API payloads
or credentials to the customer, and is disabled for the ticket-facts stub and
offline providers used by the 60-ticket regression harness.

The capability list in ``references/read-capabilities.json`` is the contract;
this module is the implementation side of the diagnostic graph.
"""
import json
import os
import re

from _lookup import mask

HERE = os.path.dirname(os.path.abspath(__file__))
REF = os.path.dirname(HERE)
CAP_PATH = os.path.join(REF, "references", "read-capabilities.json")
_ACTIVE_SOURCES = {"live", "sandbox", "replay", "synthetic"}

_CAPABILITY_BY_DOMAIN = {
    "malware": "alert_scan",
    "threat": "alert_scan",
    "alert-handling": "alert_scan",
    "mining": "alert_scan",
    "web-tamper": "alert_scan",
    "active-defense": "alert_scan",
    "ransomware-backup": "alert_scan",
    "vulnerability": "vuln_impact",
    "vuln": "vuln_impact",
    "ak-leak": "ak_audit_ram",
    "access": "ak_audit_ram",
    "asset-auth": "auth_quota",
    "abnormal-login": "asset_exposure",
    "baseline": "baseline_compliance",
    "compliance": "baseline_compliance",
    "billing": "billing_evidence",
    "agent-client": "cloud_assistant_readback",
}
_DOMAIN_ORDER = ("alert_scan", "ak_audit_ram", "vuln_impact", "asset_exposure", "baseline_compliance", "billing_evidence")


def load_capabilities():
    try:
        with open(CAP_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def provider_source(lookups):
    return str(getattr(lookups, "facts_source", "live") or "live").lower()


def provider_active(lookups, credential_ok=True):
    return bool(credential_ok and lookups is not None and provider_source(lookups) in _ACTIVE_SOURCES)


def _err(value):
    return isinstance(value, dict) and (value.get("_error") or value.get("_code"))


def _ok(value):
    return isinstance(value, dict) and not _err(value)


def _replay_missing(value):
    return isinstance(value, dict) and value.get("_error_code") == "REPLAY_MISSING"


def _first_list(obj, *keys):
    for key in keys:
        cur = obj.get(key) if isinstance(obj, dict) else None
        if isinstance(cur, list):
            return cur
        if isinstance(cur, dict):
            for nested in ("Instance", "Snapshot", "SecurityGroup", "Permission", "User", "AccessKey", "Policy"):
                v = cur.get(nested)
                if isinstance(v, list):
                    return v
    return []


def _int(value, default=None):
    try:
        return int(value)
    except Exception:
        return default


def _count(obj, list_keys=(), total_keys=("TotalCount", "Count")):
    if not _ok(obj):
        return None
    for k in list_keys:
        v = obj.get(k)
        if isinstance(v, list):
            # Prefer server-reported totals when they are consistent; a page can
            # legitimately be empty while TotalCount > 0 (pagination semantics).
            for tk in total_keys:
                t = _int(obj.get(tk))
                if t is not None:
                    return t
            return len(v)
    for tk in total_keys:
        t = _int(obj.get(tk))
        if t is not None:
            return t
    nested = obj.get("PageInfo") if isinstance(obj.get("PageInfo"), dict) else {}
    if nested:
        t = _int(nested.get("TotalCount"))
        if t is not None:
            return t
    return None


def _result_state(result):
    """Fact Plane state: ok | partial | unavailable | empty."""
    facts = {k: v for k, v in (result.get("facts") or {}).items() if v is not None}
    errs = list(result.get("errors") or [])
    if facts and not errs:
        return "ok"
    if facts and errs:
        return "partial"
    if errs:
        return "unavailable"
    return "empty"


def _safe_count_line(parts):
    return "；".join(x for x in parts if x)


def _brief_with_sources(parts, source):
    # Keep the customer-facing evidence sentence short and source-agnostic;
    # provider provenance (live/sandbox/replay/synthetic) stays in the internal
    # audit contract and must never leak into customer text.
    line = _safe_count_line(parts)
    if not line:
        return ""
    prefix = "" if line.startswith("按事件 ID") else "您好，已核实您的账号："
    return mask(prefix + line + "。")


_EVENT_UUID_RE = re.compile(r"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])", re.I)
_EVENT_CAUSE_TAG_RE = re.compile(r"<[^>]+>")


def _clip_event_text(value, limit=80):
    text = _EVENT_CAUSE_TAG_RE.sub(" ", str(value or ""))
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return text
    return text[:max(0, limit - 1)].rstrip() + "…"


def _format_event_time(value):
    if value in (None, "", 0, "0"):
        return ""
    try:
        from datetime import datetime, timedelta, timezone
        ms = int(float(value))
        dt = datetime.fromtimestamp(ms / 1000.0, tz=timezone(timedelta(hours=8)))
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return ""


def _extract_event_cause(raw, limit=2):
    out = []
    for item in (raw.get("CauseDetails") or []) if isinstance(raw, dict) else []:
        if not isinstance(item, dict):
            continue
        for val in (item.get("Value") or []):
            if isinstance(val, dict):
                text = _clip_event_text(val.get("Value"), 56)
                name = _clip_event_text(val.get("Name") or item.get("Key"), 18)
                if text:
                    out.append(f"{name} {text}" if name else text)
            else:
                text = _clip_event_text(val, 56)
                if text:
                    out.append(text)
            if len(out) >= limit:
                return out
    return out


def _extract_event_detail(payload, event_id=""):
    """Extract customer-safe event fields from DescribeAlarmEventDetail.Data."""
    if isinstance(payload, dict) and "Data" in payload:
        raw = payload.get("Data")
    else:
        raw = payload
    if not isinstance(raw, dict) or not raw:
        return {}
    name = (raw.get("AlarmEventAliasName") or raw.get("AlarmEventNameDisplay")
            or raw.get("AlarmEventName") or raw.get("EventName") or raw.get("Type") or "")
    type_ = raw.get("Type") or raw.get("EventType") or ""
    instance = raw.get("InstanceName") or raw.get("Uuid") or ""
    internet_ip = raw.get("InternetIp") or ""
    intranet_ip = raw.get("IntranetIp") or ""
    desc = _clip_event_text(raw.get("AlarmEventDesc") or raw.get("Description"), 70)
    solution = _clip_event_text(raw.get("Solution"), 70)
    start = _format_event_time(raw.get("StartTime"))
    end = _format_event_time(raw.get("EndTime"))
    level = raw.get("Level") or ""
    cause = "；".join(_extract_event_cause(raw))
    info = {
        "event_id": str(event_id or raw.get("AlarmUniqueInfo") or ""),
        "name": _clip_event_text(name, 50),
        "type": _clip_event_text(type_, 40),
        "instance": _clip_event_text(instance, 40),
        "internet_ip": _clip_event_text(internet_ip, 40),
        "intranet_ip": _clip_event_text(intranet_ip, 40),
        "level": _clip_event_text(level, 20),
        "start_time": start,
        "end_time": end,
        "desc": desc,
        "solution": solution,
        "cause": cause,
    }
    detail = {k: v for k, v in info.items() if v}
    if not any(k != "event_id" for k in detail):
        return {}
    return detail


def _event_detail_line(info):
    if not info:
        return ""
    parts = []
    if info.get("name"):
        parts.append(f"事件「{info['name']}」")
    if info.get("type"):
        parts.append(f"类型 {info['type']}")
    if info.get("instance"):
        parts.append(f"实例 {info['instance']}")
    if info.get("internet_ip"):
        parts.append(f"公网 IP {info['internet_ip']}")
    if info.get("start_time"):
        parts.append(f"时间 {info['start_time']}")
    if info.get("cause"):
        parts.append(f"详情 {info['cause']}")
    elif info.get("desc"):
        parts.append(f"描述 {info['desc']}")
    if not parts:
        return ""
    return "按事件 ID 查询到" + "，".join(parts)


def _collect_alert_scan(lookups, text, evidence_text, region, detail_limit=1):
    facts, errors, called = {}, [], []
    both = lookups.susp_events_both(page_size=5, region=region) if callable(getattr(lookups, "susp_events_both", None)) else None
    if isinstance(both, dict):
        u, h = both.get("unhandled"), both.get("handled")
        cu, ch = _count(u, ("SuspEvents",), ("TotalCount", "Count")), _count(h, ("SuspEvents",), ("TotalCount", "Count"))
        if _ok(u) or _ok(h):
            called.append("sas:DescribeSuspEvents")
            facts["alerts_unhandled"] = cu
            facts["alerts_handled"] = ch
            if _ok(u) and _ok(h):
                facts["alerts_scope"] = region or "cn-hangzhou"
            else:
                errors.append("alerts_partial")
        elif _err(u) and _err(h):
            errors.append("alerts_unavailable")
        alerts = []
        if _ok(u):
            alerts.extend(_first_list(u, "SuspEvents"))
        if _ok(h):
            alerts.extend(_first_list(h, "SuspEvents"))
        # One detail call is enough to prove the detail path; never fan out over
        # all alerts in a ticket turn.
        for a in alerts[:max(0, detail_limit)]:
            if not isinstance(a, dict):
                continue
            aui = a.get("AlarmUniqueInfo") or a.get("AlarmUniqueInfoId")
            sid = a.get("Id") or a.get("SuspiciousEventId")
            if aui and callable(getattr(lookups, "alarm_event_detail", None)):
                d = lookups.alarm_event_detail(aui, region=region)
                if _ok(d):
                    called.append("sas:DescribeAlarmEventDetail")
                    facts["alert_detail_sampled"] = True
            elif sid and callable(getattr(lookups, "susp_event_detail", None)):
                d = lookups.susp_event_detail(sid, region=region)
                if _ok(d):
                    called.append("sas:DescribeSuspEventDetail")
                    facts["alert_detail_sampled"] = True
    # A 32-hex alert/event UUID (provided by the customer or a notification) can
    # be looked up read-only through the alarm-detail API. Only do this when the
    # ID is present in the customer text and the provider exposes the method.
    m_event = _EVENT_UUID_RE.search(text or "")
    if m_event and callable(getattr(lookups, "alarm_event_detail", None)):
        d = lookups.alarm_event_detail(m_event.group(0), region=region)
        if _ok(d):
            called.append("sas:DescribeAlarmEventDetail")
            facts["alert_detail_sampled"] = True
            facts["alert_event_uuid_lookup"] = True
            info = _extract_event_detail(d, m_event.group(0))
            if info:
                facts["alert_event"] = info
            else:
                facts["alert_event_empty"] = True
        elif _err(d) and not _replay_missing(d):
            errors.append("alert_detail_unavailable")
    tasks = lookups.virus_scan_tasks(page_size=5, region=region) if callable(getattr(lookups, "virus_scan_tasks", None)) else None
    if tasks is not None:
        if _ok(tasks):
            called.append("sas:ListVirusScanTask")
            t = None
            if isinstance(tasks.get("PageInfo"), dict):
                t = _int(tasks["PageInfo"].get("TotalCount"))
            if t is None:
                t = _count(tasks, ("List",), ("TotalCount",))
            facts["scan_task_total"] = t
        elif _err(tasks):
            errors.append("scan_tasks_unavailable")
    quara = lookups.susp_event_quara_files(page_size=5, region=region) if callable(getattr(lookups, "susp_event_quara_files", None)) else None
    if quara is not None:
        if _ok(quara):
            called.append("sas:DescribeSuspEventQuaraFiles")
            facts["quarantine_total"] = _count(quara, ("QuaraFiles",), ("TotalCount", "Count"))
        elif _err(quara):
            errors.append("quarantine_unavailable")
    m = re.search(r"\bi-[a-z0-9-]{6,}\b", text or "", re.I)
    if m and callable(getattr(lookups, "snapshots", None)):
        snaps = lookups.snapshots(instance_id=m.group(0), page_size=5, region=region)
        if _ok(snaps):
            called.append("ecs:DescribeSnapshots")
            facts["snapshot_total"] = _count(snaps, ("Snapshots",), ("TotalCount",))
        elif _err(snaps):
            errors.append("snapshots_unavailable")
    parts = []
    event_line = _event_detail_line(facts.get("alert_event") or {})
    event_focused = bool(event_line)
    if event_line:
        parts.append(event_line)
    elif facts.get("alert_event_empty"):
        parts.append("未查到该事件 ID 对应的事件详情")
    if (not event_focused) and (facts.get("alerts_unhandled") is not None or facts.get("alerts_handled") is not None):
        u, h = facts.get("alerts_unhandled"), facts.get("alerts_handled")
        if u is None or h is None:
            parts.append(f"告警仅部分查询成功（未处理 {u if u is not None else '未取到'}、已处理 {h if h is not None else '未取到'}）")
        elif u == 0 and h == 0:
            parts.append("未处理/已处理告警均返回 0（仅当前账号与地域范围）")
        else:
            parts.append(f"未处理告警 {u}、已处理 {h}")
    elif any(x in errors for x in ("alerts_partial",)):
        parts.append("告警查询仅部分成功")
    if not event_focused:
        if facts.get("scan_task_total") is not None:
            parts.append(f"扫描任务 {facts['scan_task_total']}")
        if facts.get("quarantine_total") is not None:
            parts.append(f"隔离文件 {facts['quarantine_total']}")
    if facts.get("snapshot_total") is not None:
        parts.append(f"快照 {facts['snapshot_total']}")
    if not parts:
        if errors:
            # Do not label a timeout as a permission problem (or vice versa).
            # The negative branch must preserve the actual failure class so the
            # customer knows whether to retry later or request RAM access.
            error_objs = [x for x in (both, tasks, quara) if _err(x)]
            is_timeout = any(
                str(x.get("_error_code") or "").upper().startswith("TIMEOUT")
                or "timeout" in str(x.get("_error") or "").lower()
                or "超时" in str(x.get("_error") or "")
                for x in error_objs
            )
            reason = "接口超时" if is_timeout else "权限/接口范围限制"
            return {"capability_id": "alert_scan", "facts": facts, "errors": errors,
                    "called": sorted(set(called)),
                    "brief": f"告警状态查询未成功（{reason}）；请到云安全中心控制台核对告警，如需人工核查可提交工单。"}
        return {"capability_id": "alert_scan", "facts": facts, "errors": errors,
                "called": sorted(set(called)), "brief": ""}
    return {"capability_id": "alert_scan", "facts": facts, "errors": errors,
            "called": sorted(set(called)), "brief": _brief_with_sources(parts, provider_source(lookups))}


_AK_EVENT_DESC = {
    "CreateUser": "创建 RAM 子用户",
    "CreateLoginProfile": "设置子用户登录配置",
    "AttachPolicyToUser": "授予子用户权限",
    "CreateAccessKey": "创建 AccessKey",
    "ConsoleSignin": "登录控制台",
    "ConsoleSignout": "退出控制台",
    "GetAccountAlias": "查看账号别名",
    "CreateServiceLinkedRole": "创建服务关联角色",
    "UpdateAccessKey": "修改 AccessKey 状态",
    "CreatePolicy": "创建权限策略",
    "CreateRole": "创建 RAM 角色",
    "DeleteUser": "删除 RAM 子用户",
    "DeleteAccessKey": "删除 AccessKey",
}


def _extract_ak_events(events):
    out, seen = [], set()
    for ev in events or []:
        if not isinstance(ev, dict):
            continue
        name = str(ev.get("EventName") or "").strip()
        if not name:
            continue
        tm = _fmt_trail_time(ev.get("EventTime") or ev.get("CreateDate"))
        key = (tm, name)
        if key in seen:
            continue
        seen.add(key)
        desc = _AK_EVENT_DESC.get(name, "")
        out.append({"time": tm, "event": name, "desc": desc})
    return out[:8]


def _collect_ak_audit_ram(lookups, text, evidence_text, region):
    facts, errors, called, parts = {}, [], [], []
    hard_error = False
    trail = []
    if callable(getattr(lookups, "actiontrail_for_service", None)):
        for service in ("Ram", "Sas"):
            r = lookups.actiontrail_for_service(service, max_results=10)
            if _ok(r):
                called.append("actiontrail:LookupEvents")
                ev = _first_list(r, "Events")
                trail.extend([x for x in ev if isinstance(x, dict)])
                facts[f"actiontrail_{service.lower()}_count"] = _int(r.get("TotalCount"), len(ev))
            elif _err(r):
                errors.append("actiontrail_unavailable")
                hard_error = hard_error or not _replay_missing(r)
    if trail:
        _seen_trail, _uniq_trail = set(), []
        for _ev in trail:
            _k = (_ev.get("EventId"), _ev.get("EventName"), _ev.get("EventTime"))
            if _k in _seen_trail:
                continue
            _seen_trail.add(_k)
            _uniq_trail.append(_ev)
        trail = _uniq_trail
        facts["trail_event_count"] = len(trail)
        parts.append(f"审计事件 {len(trail)}")
        ak_events = _extract_ak_events(trail)
        if ak_events:
            facts["trail_events"] = ak_events
            _groups = []
            for x in ak_events[:8]:
                _tm, _nm = x.get("time") or "", str(x.get("event") or "")
                if not _nm:
                    continue
                if _groups and _groups[-1][0] == _tm:
                    _groups[-1][1].append(_nm)
                else:
                    _groups.append((_tm, [_nm]))
            _ev_txt = "；".join(((_tm + " ") if _tm else "") + "/".join(_nms)
                                for _tm, _nms in _groups)
            if _ev_txt:
                parts.append("操作审计：" + _ev_txt)
    login = None
    if re.search(r"登录|MFA|mfa|登录保护|异常登录|登录开关|安全设置|认证", text or ""):
        login = lookups.login_switch_configs(region=region) if callable(getattr(lookups, "login_switch_configs", None)) else None
    if login is not None:
        if _ok(login):
            called.append("sas:DescribeLoginSwitchConfigs")
            facts["login_switch_count"] = _count(login, ("ConfigList",), ("Count",))
        elif _err(login):
            errors.append("login_switch_unavailable")
            hard_error = hard_error or not _replay_missing(login)
    users = lookups.ram_list_users(max_items=20) if callable(getattr(lookups, "ram_list_users", None)) else None
    if users is not None:
        if _ok(users):
            called.append("ram:ListUsers")
            user_list = _first_list(users, "Users")
            facts["ram_user_count"] = len(user_list)
            parts.append(f"RAM 用户 {len(user_list)}")
            key_total = policy_total = 0
            for idx, u in enumerate(user_list[:2]):
                name = u.get("UserName") if isinstance(u, dict) else None
                if not name:
                    continue
                if callable(getattr(lookups, "ram_list_access_keys", None)):
                    kr = lookups.ram_list_access_keys(name)
                    if _ok(kr):
                        called.append("ram:ListAccessKeys")
                        ks = _first_list(kr, "AccessKeys")
                        key_total += len(ks)
                        # Last-used evidence only for the first sampled user to
                        # keep the per-turn API budget bounded.
                        if idx == 0 and ks and callable(getattr(lookups, "ram_get_access_key_last_used", None)):
                            kid = ks[0].get("AccessKeyId") if isinstance(ks[0], dict) else None
                            if kid:
                                lu = lookups.ram_get_access_key_last_used(name, kid)
                                if _ok(lu):
                                    called.append("ram:GetAccessKeyLastUsed")
                if callable(getattr(lookups, "ram_list_policies_for_user", None)):
                    pr = lookups.ram_list_policies_for_user(name)
                    if _ok(pr):
                        called.append("ram:ListPoliciesForUser")
                        policy_total += len(_first_list(pr, "Policies"))
                if callable(getattr(lookups, "ram_get_user_mfa_info", None)):
                    mr = lookups.ram_get_user_mfa_info(name)
                    if _ok(mr) or (isinstance(mr, dict) and mr.get("_no_mfa")):
                        called.append("ram:GetUserMFAInfo")
                if idx == 0 and callable(getattr(lookups, "ram_get_user", None)):
                    ur = lookups.ram_get_user(name)
                    if _ok(ur):
                        called.append("ram:GetUser")
            facts["access_key_sample_count"] = key_total
            facts["policy_binding_sample_count"] = policy_total
            if key_total:
                parts.append(f"密钥样本 {key_total}")
        elif _err(users):
            errors.append("ram_users_unavailable")
            hard_error = hard_error or not _replay_missing(users)
    if not parts and hard_error:
        parts.append("账号事实查询部分受权限或接口范围限制")
    return {"capability_id": "ak_audit_ram", "facts": facts, "errors": errors,
            "called": sorted(set(called)),
            "brief": _brief_with_sources(parts, provider_source(lookups)) if parts else ""}


def _collect_vuln_impact(lookups, text, evidence_text, region):
    facts, errors, called, parts = {}, [], [], []
    vl = lookups.vul_list(vul_type="cve", page_size=5, region=region) if callable(getattr(lookups, "vul_list", None)) else None
    if vl is not None and _ok(vl):
        called.append("sas:DescribeVulList")
        total = _count(vl, ("VulRecords",), ("TotalCount",))
        recs = _first_list(vl, "VulRecords")
        facts["vul_record_total"] = total
        facts["vul_records_sampled"] = len(recs)
        facts["vul_can_fix_yes"] = sum(1 for x in recs if isinstance(x, dict) and str(x.get("CanFix")).lower() in ("yes", "true", "1"))
        if total is not None:
            parts.append(f"漏洞 {total} 条")
        elif recs:
            parts.append(f"漏洞样本 {len(recs)}")
    elif vl is not None and _err(vl):
        errors.append("vul_list_unavailable")
    if callable(getattr(lookups, "grouped_vul", None)):
        gv = lookups.grouped_vul(vul_type="cve", dealed="n")
        if _ok(gv):
            called.append("sas:DescribeGroupedVul")
            facts["grouped_vul_total"] = _count(gv, ("GroupedVulItems",), ("TotalCount",))
            # Keep grouped count in facts but omit it from the customer brief;
            # the total count already carries the useful account-level signal.
        elif _err(gv):
            errors.append("grouped_vul_unavailable")
    for name, method, key in (("auth_summary", "auth_summary", "sas:GetAuthSummary"),
                              ("auth_ver", "auth_version_statistic", "sas:GetAuthVersionStatistic")):
        if callable(getattr(lookups, method, None)):
            r = getattr(lookups, method)(region=region)
            if _ok(r):
                called.append(key)
                facts[name + "_available"] = True
            elif _err(r):
                errors.append(name + "_unavailable")
    if not parts:
        parts.append("当前授权范围内未取到漏洞列表")
    return {"capability_id": "vuln_impact", "facts": facts, "errors": errors,
            "called": sorted(set(called)), "brief": _brief_with_sources(parts, provider_source(lookups))}


def _collect_asset_exposure(lookups, text, evidence_text, region):
    facts, errors, called, parts = {}, [], [], []
    inst = lookups.instances(page_size=5, region=region) if callable(getattr(lookups, "instances", None)) else None
    if inst is not None:
        if _ok(inst):
            called.append("ecs:DescribeInstances")
            facts["instance_total"] = _count(inst, ("Instances",), ("TotalCount",))
            if facts["instance_total"] is not None:
                parts.append(f"实例 {facts['instance_total']}")
        elif _err(inst):
            errors.append("instances_unavailable")
    sgs = lookups.security_groups(page_size=5, region=region) if callable(getattr(lookups, "security_groups", None)) else None
    if sgs is not None:
        if _ok(sgs):
            called.append("ecs:DescribeSecurityGroups")
            facts["security_group_total"] = _count(sgs, ("SecurityGroups",), ("TotalCount",))
            if facts["security_group_total"] is not None:
                parts.append(f"安全组 {facts['security_group_total']}")
            sg_items = _first_list(sgs, "SecurityGroups")
            if sg_items and callable(getattr(lookups, "security_group_attribute", None)):
                sgid = sg_items[0].get("SecurityGroupId") if isinstance(sg_items[0], dict) else None
                if sgid:
                    attr = lookups.security_group_attribute(sgid, region=region)
                    if _ok(attr):
                        called.append("ecs:DescribeSecurityGroupAttribute")
                        facts["security_group_rule_sample"] = len(_first_list(attr, "Permissions"))
        elif _err(sgs):
            errors.append("security_groups_unavailable")
    if re.search(r"快照|snapshot", text or "", re.I) and callable(getattr(lookups, "snapshots", None)):
        snaps = lookups.snapshots(page_size=5, region=region)
        if _ok(snaps):
            called.append("ecs:DescribeSnapshots")
            facts["snapshot_total"] = _count(snaps, ("Snapshots",), ("TotalCount",))
            if facts["snapshot_total"] is not None:
                parts.append(f"快照 {facts['snapshot_total']}")
        elif _err(snaps):
            errors.append("snapshots_unavailable")
    exposed = lookups.exposed_instances(page_size=5, current_page=1, region=region) if callable(getattr(lookups, "exposed_instances", None)) else None
    if exposed is not None:
        if _ok(exposed):
            called.append("sas:DescribeExposedInstanceList")
            pi = exposed.get("PageInfo") if isinstance(exposed.get("PageInfo"), dict) else {}
            facts["exposed_total"] = _int(pi.get("TotalCount"), _count(exposed, ("ExposedInstances",), ("TotalCount",)))
            if facts["exposed_total"] is not None:
                parts.append(f"暴露 {facts['exposed_total']}")
        elif _err(exposed):
            errors.append("exposed_unavailable")
    return {"capability_id": "asset_exposure", "facts": facts, "errors": errors,
            "called": sorted(set(called)), "brief": _brief_with_sources(parts, provider_source(lookups)) if parts else ""}


def _collect_auth_quota(lookups, text, evidence_text, region):
    facts, errors, called, parts = {}, [], [], []
    for label, method, api in (("auth", "auth_summary", "sas:GetAuthSummary"),
                               ("auth_version", "auth_version_statistic", "sas:GetAuthVersionStatistic")):
        if callable(getattr(lookups, method, None)):
            r = getattr(lookups, method)(region=region)
            if _ok(r):
                called.append(api)
                if label == "auth":
                    edr = r.get("EdrSummary") if isinstance(r.get("EdrSummary"), dict) else {}
                    if isinstance(edr.get("BoundCount"), (int, float)):
                        facts["auth_bound_count"] = int(edr["BoundCount"])
                        parts.append(f"绑定授权 {facts['auth_bound_count']}")
                    else:
                        facts["auth_summary_available"] = True
                else:
                    stats = r.get("Statistics")
                    if isinstance(stats, list):
                        facts["auth_version_series"] = len(stats)
                        parts.append(f"授权版本统计 {len(stats)} 类")
            elif _err(r):
                errors.append(method + "_unavailable")
    if not parts and not errors:
        parts.append("授权统计未返回明细")
    return {"capability_id": "auth_quota", "facts": facts, "errors": errors,
            "called": sorted(set(called)),
            "brief": ("您好，已核实您的账号：" + "；".join(parts) + "。") if parts else ""}


def _collect_baseline(lookups, text, evidence_text, region):
    facts, errors, called, parts = {}, [], [], []
    for label, method, api, list_key in (
        ("baseline", "check_warning_summary", "sas:DescribeCheckWarningSummary", "WarningSummarys"),
        ("field", "field_statistics", "sas:DescribeFieldStatistics", "GroupedFields"),
    ):
        if callable(getattr(lookups, method, None)):
            r = getattr(lookups, method)(region=region)
            if _ok(r):
                called.append(api)
                c = _count(r, (list_key,), ("TotalCount", "Count"))
                facts[label + "_total"] = c
                if c is not None:
                    parts.append(f"{'基线摘要' if label == 'baseline' else '资产分组'} {c} 项")
            elif _err(r):
                errors.append(method + "_unavailable")
    if callable(getattr(lookups, "security_stat_info", None)):
        r = lookups.security_stat_info(region=region)
        if _ok(r):
            called.append("sas:DescribeSecurityStatInfo")
            se = r.get("SecurityEvent") if isinstance(r.get("SecurityEvent"), dict) else {}
            vu = r.get("Vulnerability") if isinstance(r.get("Vulnerability"), dict) else {}
            for key, obj, label in (("security_event_total", se, "安全告警"),
                                    ("vulnerability_total", vu, "漏洞")):
                v = obj.get("TotalCount")
                if isinstance(v, (int, float)):
                    facts[key] = int(v)
                    parts.append(f"{label} {facts[key]} 条")
        elif _err(r):
            errors.append("security_stat_info_unavailable")
    return {"capability_id": "baseline_compliance", "facts": facts, "errors": errors,
            "called": sorted(set(called)), "brief": _brief_with_sources(parts, provider_source(lookups)) if parts else ""}


_CLOUD_ASSISTANT_QUERY_RE = re.compile(
    r"(?:云助手|批量命令|命令执行|invocation|脚本执行).{0,12}(?:记录|结果|状态|历史|失败|成功了吗|执行了吗|有哪些)|"
    r"(?:执行记录|命令结果|invocation).{0,8}(?:有哪些|查看|查询|核对)", re.I)


def _collect_cloud_assistant(lookups, text, evidence_text, region):
    facts, errors, called, parts = {}, [], [], []
    if callable(getattr(lookups, "invocations", None)):
        r = lookups.invocations(page_size=5, region=region)
        if _ok(r):
            called.append("ecs:DescribeInvocations")
            c = _count(r, (), ("TotalCount", "Count"))
            if c is not None:
                facts["invocation_total"] = c
                parts.append(f"云助手执行记录 {c} 条")
                inv = r.get("Invocations") if isinstance(r.get("Invocations"), dict) else {}
                items = inv.get("Invocation") if isinstance(inv.get("Invocation"), list) else []
                last = items[0] if items and isinstance(items[0], dict) else {}
                iid = last.get("InvokeId")
                if iid and callable(getattr(lookups, "invocation_results", None)):
                    rr = lookups.invocation_results(iid, page_size=5, region=region)
                    if _ok(rr):
                        called.append("ecs:DescribeInvocationResults")
                        inv_obj = rr.get("Invocation") if isinstance(rr.get("Invocation"), dict) else {}
                        rc = _count(inv_obj, (), ("TotalCount", "Count"))
                        if rc is not None:
                            facts["last_invocation_result_total"] = rc
        elif _err(r):
            errors.append("invocations_unavailable")
    if not parts:
        if errors:
            return {"capability_id": "cloud_assistant_readback", "facts": facts, "errors": errors,
                    "called": sorted(set(called)), "brief": "云助手执行记录查询未成功；请在控制台查看执行记录，如需人工核查可提交工单。"}
        return {"capability_id": "cloud_assistant_readback", "facts": facts, "errors": errors,
                "called": sorted(set(called)), "brief": ""}
    return {"capability_id": "cloud_assistant_readback", "facts": facts, "errors": errors,
            "called": sorted(set(called)),
            "brief": _brief_with_sources(parts, provider_source(lookups))}


_BILLING_ACCOUNT_QUERY_RE = re.compile(
    r"是否.{0,6}开通|有没有.{0,6}开通|开通.{0,8}(?:时间|来源|了吗|了没|状态)|"
    r"按量.{0,8}(?:开关|状态|已开|没开|未开)|账单|扣费|扣钱|欠费|"
    r"自动续费|续订|续费|退订|不知情|没开过|没开通|没有开通|未开通|"
    r"多了一笔|额外.{0,6}(?:扣费|费用|扣款)|"
    r"哪些付费产品|付费产品列表|已开通.{0,6}服务|订阅了?哪些|"
    r"预存费用|预存.{0,8}(?:用完|扣完|没了|扣光)|"
    r"开了.{0,12}(?:阿里云)?安全中心.{0,12}(?:啥|什么|哪个)?服务|"
    r"(?:开通|开了).{0,12}安全中心.{0,16}(?:服务|功能).{0,12}(?:费用|扣费|用完|扣完)|"
    r"按小时计费|按量计费|关闭.{0,16}(?:又|重新).{0,6}(?:开启|打开)|"
    r"(?:又|重新).{0,4}开启|为何又开启|"
    r"还.{0,4}(?:有|会|产生|继续).{0,8}(?:费用|收费|计费|扣费|账单)|"
    r"后续.{0,8}(?:还|继续).{0,8}(?:收费|扣费|计费|产生费用)|"
    r"每天.{0,8}(?:还|费用|扣费|收费)|一天.{0,6}(?:十几|多少|费用|收费|扣费)|"
    r"(?:刚|刚刚|已经|已)?关(?:了|过|闭|掉).{0,30}(?:费用|收费|计费|扣费|账单)|"
    r"计费.{0,8}(?:有误|问题|异常|超出|不符|核对)|费用.{0,8}(?:超出|有误|异常|不符|较大)|"
    r"金额.{0,8}(?:有误|不对|超出|核对)|单价|逐日.{0,6}(?:费用|金额|用量)|每日用量|"
    r"(?:之后|以后|后续).{0,12}(?:不再|不会).{0,8}(?:产生|出|收).{0,40}(?:费用|账单|计费)|"
    r"确认.{0,40}(?:不再|后续|费用|账单|计费)|"
    r"绑定.{0,8}哪个资源|绑定的哪个资源|哪个资源.{0,8}(?:按量|绑定)|按量.{0,8}绑定", re.I)
_VERSION_ACCOUNT_QUERY_RE = re.compile(
    r"(?:我|我的|当前|现在|账号).{0,10}(?:版本|授权(?:数|数量|配额)?|按量|后付费)|"
    r"(?:是什么|是哪个|是哪一个)版本|授权(?:数|数量|配额)|"
    r"(?:按量|后付费).{0,12}(?:开了哪些|开了什么|开通了吗|开了没|开了没有|开关状态|状态)|"
    r"付费产品|哪些付费", re.I)


def _collect_version_config(lookups, text, evidence_text, region):
    """Direct version/edition/postpay-module facts for account-scoped questions."""
    facts, errors, called, parts = {}, [], [], []
    if callable(getattr(lookups, "identity", None)):
        try:
            ident = lookups.identity()
            if isinstance(ident, dict) and not _err(ident):
                called.append("sts:GetCallerIdentity")
            elif _err(ident):
                errors.append("identity_unavailable")
        except Exception as exc:  # noqa: BLE001
            errors.append("identity_exception:" + type(exc).__name__)
    vc = None
    if callable(getattr(lookups, "version_config", None)):
        try:
            vc = lookups.version_config() or {}
        except Exception as exc:  # noqa: BLE001
            errors.append("version_config_exception:" + type(exc).__name__)
    if isinstance(vc, dict) and _err(vc):
        errors.append("version_config_unavailable")
        vc = None
    if isinstance(vc, dict) and not _err(vc):
        called.append("sas:DescribeVersionConfig")
        v = vc.get("Version")
        if v not in (None, "", 0, "0"):
            facts["version"] = v
            parts.append(f"当前版本 {v}")
        if vc.get("IsTrialVersion") is True:
            facts["is_trial_version"] = True
            parts.append("试用版本")
        if vc.get("IsPaidUser") is not None:
            facts["is_paid_user"] = bool(vc.get("IsPaidUser"))
        if vc.get("IsPostpay") is not None:
            facts["is_postpay"] = bool(vc.get("IsPostpay"))
        if vc.get("PostPayOpenTime"):
            facts["postpay_open_time"] = vc.get("PostPayOpenTime")
        try:
            from _lookup import postpay_active_modules
            active = postpay_active_modules(vc) if isinstance(vc.get("PostPayModuleSwitch"), (dict, str)) else []
        except Exception:  # noqa: BLE001
            active = []
        if active:
            facts["active_modules"] = active
            parts.append("当前已开启 " + "、".join(active[:3]))
    if not parts:
        if errors:
            return {"capability_id": "version_config", "facts": facts, "errors": errors,
                    "called": sorted(set(called)), "brief": "账号版本/按量状态查询未成功；请在控制台总览与费用与成本核对，如需人工核查可提交工单。"}
        return {"capability_id": "version_config", "facts": facts, "errors": errors,
                "called": sorted(set(called)), "brief": ""}
    return {"capability_id": "version_config", "facts": facts, "errors": errors,
            "called": sorted(set(called)),
            "brief": _brief_with_sources(parts, provider_source(lookups))}


def _resolve_billing_cycle(text, billing_cycle=None):
    """Normalize an explicit cycle, then text mention, then current month."""
    import datetime
    if billing_cycle:
        m = re.match(r"^\s*(20\d{2})[-/年](1[0-2]|0?[1-9])\s*$", str(billing_cycle))
        if m:
            return f"{m.group(1)}-{int(m.group(2)):02d}"
    m = re.search(r"(20\d{2})[-/年](1[0-2]|0?[1-9])(?!\d)", text or "")
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}"
    m2 = re.search(r"(?<!\d)(1[0-2]|0?[1-9])\s*月(?!\d)", text or "")
    if m2:
        return f"{datetime.datetime.now().year}-{int(m2.group(1)):02d}"
    return datetime.datetime.now().strftime("%Y-%m")


def _fmt_trail_time(raw):
    s = str(raw or "").strip()
    if not s:
        return ""
    try:
        import datetime
        if s.isdigit():
            n = int(s)
            dt = datetime.datetime.fromtimestamp(n / 1000 if n > 1e12 else n, datetime.timezone.utc)
        else:
            dt = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(datetime.timezone(datetime.timedelta(hours=8))).strftime("%m-%d %H:%M")
    except Exception:
        return s[:16]


_TRAIL_RELEVANT_RE = re.compile(
    r"postpay|post.?pay|module|switch|按量|关闭|开启|漏洞修复|退费|退款|续费|计费", re.I)


def _extract_trail_events(raw):
    events = raw.get("Events") if isinstance(raw, dict) else None
    if not isinstance(events, list):
        return []
    out = []
    for ev in events:
        if not isinstance(ev, dict):
            continue
        name = str(ev.get("EventName") or ev.get("EventNameCn") or "").strip()
        if not name:
            continue
        blob = name + " " + str(ev.get("EventSource") or "") + " " + str(ev.get("EventContent") or "")[:300]
        relevant = bool(_TRAIL_RELEVANT_RE.search(blob))
        out.append({"time": _fmt_trail_time(ev.get("EventTime")),
                    "name": name[:80], "relevant": relevant})
    relevant_rows = [x for x in out if x["relevant"]]
    return relevant_rows[:5] if relevant_rows else out[:3]


_BILLING_MODULE_CN = None


def _billing_module_cn():
    global _BILLING_MODULE_CN
    if _BILLING_MODULE_CN is None:
        try:
            with open(os.path.join(REF, "references", "knowledge", "billing-rules.json"),
                      encoding="utf-8") as fh:
                _BILLING_MODULE_CN = (json.load(fh) or {}).get("module_cn") or {}
        except Exception:
            _BILLING_MODULE_CN = {}
    return _BILLING_MODULE_CN


def _collect_billing_evidence(lookups, text, evidence_text, region, billing_cycle=None):
    """Fact Plane billing collector: version/postpay/open-time (+ bill totals)."""
    facts, errors, called, parts, attempted = {}, [], [], [], []
    t_all = (text or "") + " " + (evidence_text or "")
    vc = None
    _pure_metering = bool(re.search(
        r"计量规则|计量单位|检查项|授权消耗|用量构成|资源包",
        t_all)) and not bool(re.search(
        r"开通|关闭|开关|版本|按量|后付费|模块|当前状态|续费|退订", t_all))
    if (not _pure_metering) and callable(getattr(lookups, "version_config", None)):
        attempted.append("sas:DescribeVersionConfig")
        try:
            vc = lookups.version_config() or {}
        except Exception as exc:  # noqa: BLE001
            errors.append("version_config_exception:" + type(exc).__name__)
    if isinstance(vc, dict) and _err(vc):
        errors.append("version_config_unavailable")
        vc = None
    if isinstance(vc, dict) and not _err(vc):
        called.append("sas:DescribeVersionConfig")
        if vc.get("Version") not in (None, 0, "0"):
            facts["version"] = vc.get("Version")
        if vc.get("IsPostpay") is not None:
            facts["is_postpay"] = vc.get("IsPostpay")
        inst = vc.get("PostPayInstanceId")
        if inst:
            facts["postpay_instance_id"] = inst
        ot = vc.get("PostPayOpenTime")
        if ot:
            facts["postpay_open_time"] = ot
        try:
            from _lookup import postpay_active_modules
            active = postpay_active_modules(vc) if isinstance(vc.get("PostPayModuleSwitch"), (dict, str)) else []
        except Exception:
            active = []
        _sw_raw = vc.get("PostPayModuleSwitch")
        if active:
            facts["active_modules"] = active
            _mcn = _billing_module_cn()
            facts["active_modules_cn"] = [_mcn.get(m, m) for m in active]
        elif isinstance(_sw_raw, (dict, str)) and _sw_raw:
            facts["active_modules"] = []
            try:
                from _lookup import parse_module_switch
                _sw = parse_module_switch(_sw_raw)
            except Exception:
                _sw = _sw_raw if isinstance(_sw_raw, dict) else {}
            if _sw and not any(str(v) not in ("0", "False", "false", "") for v in _sw.values()):
                facts["postpay_modules_closed"] = True
    # Billing totals are optional: only when the customer asks about charges.
    _bill_state = "not_requested"
    _t_bill = text or ""
    _bill_detail_ask = bool(re.search(
        r"什么|哪些|哪项|明细|金额|多少钱|为什么|为何|核对|有误|用量|单价|计费项|清单",
        _t_bill))
    _close_or_impact_only = bool(re.search(
        r"(?:如何|怎么|哪里|在哪|怎样).{0,8}(?:手动)?关闭|关闭.{0,4}(?:链接|入口|按钮)|"
        r"欠费.{0,8}(?:会)?影响|影响.{0,4}(?:欠费|后付费)", _t_bill)) and not _bill_detail_ask
    if not _close_or_impact_only and re.search(r"账单|计费项|明细|扣费|扣钱|扣了什么|多少钱|欠费|多了一笔|非预期|"
                 r"异常.{0,4}扣费|出账.{0,8}(?:金额|多少)|为什么.{0,8}(?:扣|费用)|"
                 r"为何.{0,8}(?:扣|费用|多)|费用.{0,8}(?:突增|增长|暴涨|多)|"
                 r"计费.{0,8}(?:有误|问题|异常|超出|不符|核对)|费用.{0,8}(?:超出|有误|异常|较大)|"
                 r"金额.{0,8}(?:有误|不对|超出|核对)|单价|逐日.{0,6}(?:费用|金额|用量)|每日用量|"
                 r"(?:之后|以后|后续).{0,12}(?:不再|不会).{0,8}(?:产生|出|收).{0,40}(?:费用|账单|计费)|"
                 r"确认.{0,40}(?:不再|后续|费用|账单|计费)|"
                 r"绑定.{0,8}哪个资源|绑定的哪个资源|哪个资源.{0,8}(?:按量|绑定)|"
                 r"计费产品|开通.{0,10}(?:计费|按量|后付费)", text or ""):
        if callable(getattr(lookups, "instance_bill", None)):
            attempted.append("bssopenapi:DescribeInstanceBill")
            cycle = _resolve_billing_cycle(text, billing_cycle)
            items, bill_error, pages, next_token, returned_cycle = [], False, 0, None, ""
            for _page in range(20):
                try:
                    try:
                        bill = lookups.instance_bill(cycle, max_results=300, next_token=next_token) or {}
                    except TypeError:
                        bill = lookups.instance_bill(cycle) or {}
                except Exception as exc:  # noqa: BLE001
                    bill = {"_error": f"bill_exception:{type(exc).__name__}"}
                if not isinstance(bill, dict) or _err(bill):
                    if pages == 0:
                        bill_error = True
                    else:
                        errors.append("instance_bill_partial")
                    break
                pages += 1
                bill_data = bill.get("Data") if isinstance(bill.get("Data"), dict) else {}
                if not returned_cycle and bill_data.get("BillingCycle"):
                    returned_cycle = str(bill_data.get("BillingCycle"))
                page_items = bill_data.get("Items") if isinstance(bill_data.get("Items"), list) else []
                items.extend(page_items)
                next_token = bill_data.get("NextToken") or None
                if not next_token or pages >= 20:
                    break
            if bill_error:
                errors.append("instance_bill_unavailable")
                _bill_state = "unavailable"
            else:
                called.append("bssopenapi:DescribeInstanceBill")
                facts["bill_cycle"] = returned_cycle or cycle
                facts["bill_pages"] = pages
                sas_items = [i for i in items if isinstance(i, dict) and (
                    "安全中心" in str(i.get("ProductName") or "")
                    or "sas" in str(i.get("ProductCode") or "").lower())]
                if sas_items:
                    _bill_state = "ok"
                    _bill_items = []
                    _amounts = []
                    for i in sas_items[:6]:
                        _amt = None
                        for _ak in ("PretaxAmount", "AfterDiscountAmount"):
                            _raw_amt = i.get(_ak)
                            if _raw_amt not in (None, ""):
                                try:
                                    _amt = round(float(_raw_amt), 2)
                                    break
                                except Exception:
                                    pass
                        _usage = None
                        _raw_usage = i.get("Usage")
                        if _raw_usage not in (None, ""):
                            try:
                                _usage = float(_raw_usage)
                                if _usage.is_integer():
                                    _usage = int(_usage)
                            except Exception:
                                _usage = None
                        _amounts.append(_amt)
                        _row = {
                            "billing_item": str(i.get("BillingItem") or "未命名计费项")[:60],
                            "product": str(i.get("ProductName") or "云安全中心")[:40],
                            "amount": _amt,
                        }
                        if _usage is not None:
                            _row["usage"] = _usage
                            _row["usage_unit"] = str(i.get("UsageUnit") or "")[:20]
                        _lp = i.get("ListPrice")
                        if _lp not in (None, ""):
                            _row["list_price"] = str(_lp)[:40]
                            _row["list_price_unit"] = str(i.get("ListPriceUnit") or "")[:20]
                        _bill_items.append(_row)
                    facts["bill_item_count"] = len(sas_items)
                    if _amounts and all(a is not None for a in _amounts):
                        facts["bill_amount"] = round(sum(_amounts), 2)
                    elif any(a is not None for a in _amounts):
                        facts["bill_amount_partial"] = True
                        _bill_state = "partial"
                    else:
                        facts["bill_amount_missing"] = True
                        _bill_state = "partial"
                    facts["bill_items"] = _bill_items
                else:
                    _bill_state = "empty"
    facts["bill_state"] = _bill_state
    _need_trail = bool(re.search(
        r"关闭.{0,8}(?:又|重新).{0,4}开启|重新开启|又开启|为何.{0,6}开启|关过|开关记录|"
        r"谁.{0,6}(?:开启|关闭|操作)|关闭时点|关闭时间|停止.{0,6}又|"
        r"费用.{0,8}(?:增长|突增|涨|多)|扣这么多|为何.{0,8}(?:扣|费用|多)|"
        r"按量.{0,8}(?:开通|关闭).{0,16}(?:原因|为何|为什么|多)|"
        r"非预期.{0,6}(?:扣费|费用)|异常.{0,6}(?:扣费|费用)|"
        r"具体使用明细|使用明细核实|明细核实|开启.{0,12}关闭|关闭.{0,12}开启", t_all))
    if _need_trail:
        _trail_state = "not_requested"
        if callable(getattr(lookups, "actiontrail_for_service", None)):
            attempted.append("actiontrail:LookupEvents")
            try:
                trail = lookups.actiontrail_for_service("Sas", max_results=20) or {}
            except Exception as exc:  # noqa: BLE001
                trail = {"_error": f"actiontrail_exception:{type(exc).__name__}"}
            if not isinstance(trail, dict) or _err(trail):
                errors.append("actiontrail_unavailable")
                _trail_state = "unavailable"
            else:
                called.append("actiontrail:LookupEvents")
                trail_events = _extract_trail_events(trail)
                facts["trail_event_count"] = len(trail_events)
                if trail_events:
                    _trail_state = "ok"
                    facts["trail_events"] = [
                        {"time": x["time"], "name": x["name"]} for x in trail_events
                    ]
                else:
                    _trail_state = "empty"
        facts["trail_state"] = _trail_state
    _open_time_disp = ""
    if facts.get("postpay_open_time"):
        _ot = facts.get("postpay_open_time")
        if isinstance(_ot, (int, float)) or (isinstance(_ot, str) and _ot.isdigit()):
            try:
                import datetime
                _num = int(float(_ot))
                _dt = datetime.datetime.fromtimestamp(
                    _num / 1000 if _num > 1e12 else _num,
                    datetime.timezone(datetime.timedelta(hours=8)))
                if _dt.hour == 0 and _dt.minute == 0 and _dt.second == 0:
                    _open_time_disp = _dt.strftime("%Y-%m-%d")
                else:
                    _open_time_disp = _dt.strftime("%Y-%m-%d %H:%M")
            except Exception:
                _open_time_disp = ""
        else:
            _open_time_disp = _fmt_trail_time(_ot) or str(_ot)
    if facts.get("postpay_modules_closed"):
        parts.append("当前按量付费功能已全部关闭" + (f"（{_open_time_disp} 开通）"
                                                    if _open_time_disp else ""))
    elif facts.get("postpay_instance_id"):
        parts.append("按量付费实例已开通" + (f"（{_open_time_disp} 开通）"
                                                 if _open_time_disp else ""))
    elif _open_time_disp:
        parts.append(f"按量付费开通时间 {_open_time_disp}")
    elif isinstance(vc, dict) and vc.get("IsPostpay") is True:
        parts.append("按量付费已开通")
    if facts.get("version") not in (None, "", 0, "0"):
        parts.append(f"当前版本 {facts['version']}")
    if facts.get("active_modules"):
        parts.append("当前已开启 " + "、".join(facts.get("active_modules_cn") or
                                                facts["active_modules"])[:60])
    elif isinstance(vc, dict) and vc.get("PostPayModuleSwitch") is not None \
            and not facts.get("postpay_modules_closed"):
        parts.append("当前未查到已开启的按量付费模块")
    _bcycle = facts.get("bill_cycle") or "本期"
    _bi_all = facts.get("bill_items") or []

    def _fmt_bill_item(x):
        label = str(x.get("billing_item") or "")
        extras = []
        if x.get("usage") is not None:
            extras.append(f"用量 {x.get('usage')}{x.get('usage_unit') or ''}")
        if x.get("amount") is not None:
            extras.append(f"{x.get('amount')} 元")
        if x.get("list_price") not in (None, ""):
            extras.append(f"单价 {x.get('list_price')}{x.get('list_price_unit') or ''}")
        return label + (("（" + "，".join(extras) + "）") if extras and label else "")

    if facts.get("bill_amount") is not None:
        _bitems = "、".join(_fmt_bill_item(x) for x in _bi_all[:3] if x.get("billing_item"))
        if _bitems:
            _extra = f"等 {len(_bi_all)} 项" if len(_bi_all) > 3 else ""
            parts.append(f"{_bcycle}账单 {facts['bill_amount']} 元（计费项：{_bitems}{_extra}）")
        else:
            parts.append(f"{_bcycle}账单 {facts['bill_amount']} 元（{facts.get('bill_item_count', 0)} 个计费项）")
    elif _bill_state == "partial" or _bi_all:
        _bitems = "、".join(_fmt_bill_item(x) for x in _bi_all[:3] if x.get("billing_item"))
        if _bitems:
            _extra = f"等 {len(_bi_all)} 项" if len(_bi_all) > 3 else ""
            _missing = []
            if facts.get("bill_amount_missing") or facts.get("bill_amount_partial"):
                _missing.append("金额")
            if any(x.get("usage") is None for x in _bi_all if isinstance(x, dict)):
                _missing.append("用量")
            _note = (f"（{'/'.join(_missing)}未取到，以费用与成本账单为准）" if _missing else "")
            parts.append(f"{_bcycle}账单包含计费项：{_bitems}{_extra}{_note}")
    elif _bill_state == "empty":
        parts.append(f"{facts.get('bill_cycle') or '本'}账期当前授权账号未查到云安全中心计费项")
    if facts.get("trail_events"):
        _te = "；".join(
            ((x.get("time") + " " if x.get("time") else "") + str(x.get("name") or ""))
            for x in facts["trail_events"][:3] if x.get("name"))
        if _te:
            parts.append("操作审计记录：" + _te)
    elif facts.get("trail_state") == "empty":
        parts.append("操作审计未查到该账号近期相关开关记录")
    if not parts:
        if errors:
            return {"capability_id": "billing_evidence", "facts": facts, "errors": errors,
                    "called": sorted(set(called)),
                    "attempted": sorted(set(attempted)),
                    "brief": "当前无法读取账号按量开通/账单状态；如需人工核查可提交工单。"}
        return {"capability_id": "billing_evidence", "facts": facts, "errors": errors,
                "called": sorted(set(called)),
                "attempted": sorted(set(attempted)),
                "brief": ""}
    return {"capability_id": "billing_evidence", "facts": facts, "errors": errors,
            "called": sorted(set(called)),
            "attempted": sorted(set(attempted)),
            "brief": _brief_with_sources(parts, provider_source(lookups))}


_NON_DIAGNOSTIC_TURN_RE = re.compile(
    r"^\s*(?:收到|好的|谢谢|感谢|嗯|哦|行|可以|明白了?|已操作授权|已授权|已操作|已处理|已完成|重启完了|没有了?)[。.!！,，;；\s]*$",
    re.I)
_AUTH_FOLLOWUP_RE = re.compile(r"^\s*(?:已操作授权|已授权|授权了|已操作)\s*[。.!！,，;；]*$", re.I)
_NAVIGATION_TURN_RE = re.compile(
    r"(?:没有|没)找到|找不到|菜单|入口|在哪个|在哪里|怎么打开|控制台路径|页面里", re.I)
_ACCOUNT_FACT_RE = re.compile(
    r"(?:告警|漏洞|账单|费用|AK|AccessKey|子账号|RAM).{0,12}(?:多少|几条|状态|是否|有没有|开通|关闭|来源|记录)", re.I)
_DIAGNOSTIC_HINT_RE = re.compile(
    r"告警|病毒|木马|勒索|漏洞|CVE|修复|AK|AccessKey|RAM|子账号|操作审计|来源|泄露|"
    r"账单|扣费|费用|开通|关闭|核对|多少|是否|有没有|怎么|为什么|影响|处理|风险|扫描|隔离|快照|安全组|端口|"
    r"版本|付费|授权|配额|哪些", re.I)
_QUESTION_HINT_RE = re.compile(r"[?？]|吗|呢|怎么|如何|是否|有没有|帮|查|看", re.I)
_VULN_ACCOUNT_QUERY_RE = re.compile(
    r"我这些|后台.{0,8}(?:有|是否|有没有)|当前.{0,8}漏洞|账号.{0,8}漏洞|是否受影响|"
    r"有没有这个|是否存在.{0,12}(?:这个|该)?\s*(?:PHP|应用|系统)?\s*漏洞|"
    r"查一下.{0,8}漏洞|漏洞.{0,6}(?:多少|几条|需要修复)|需不需要修复|是否需要修复|我的.{0,6}漏洞", re.I)
_ALERT_ACCOUNT_QUERY_RE = re.compile(
    r"告警|待处理|扫描任务|隔离文件|当前.{0,8}(?:告警|扫描)|是否还有.{0,8}(?:告警|病毒|木马)|"
    r"帮我.{0,8}看.{0,8}(?:告警|病毒|木马)|处理不了|一直.{0,8}告警|扫描结果|"
    r"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])|事件\s*ID|事件ID|对外攻击|网络阻断", re.I)
_AK_ACCOUNT_QUERY_RE = re.compile(
    r"帮我.{0,10}(?:查|核|核实|排查)|查.{0,8}(?:看|一下|询)?\s*(?:AK|密钥|子账号|RAM|审计)|"
    r"操作审计|调用记录|创建.{0,10}(?:高权限)?(?:子账号|子账户|RAM|用户)|"
    r"来源|源\s*IP|泄露.{0,8}(?:来源|记录|操作)|权限.{0,8}(?:大|提权)|"
    r"怎么.{0,8}泄露|谁.{0,8}(?:创建|操作)|做了什么|访问密钥|"
    r"异常\s*IP|异常IP|异常调用时间|高权限子账户|异常创建", re.I)
_BASELINE_ACCOUNT_QUERY_RE = re.compile(
    r"基线|检查项|弱口令|合规项|等保|巡检|检查结果|风险项|"
    r"CSPM.{0,12}(?:基线|检查项|检查结果|合规|风险项|巡检|检查范围)", re.I)
_BASELINE_BILLING_TERMS_RE = re.compile(
    r"账单|扣费|计费|费用|收费|金额|用量|扫描实例数|重复扫描", re.I)


def plan_capabilities(routing, text, evidence_text=""):
    """Bounded deterministic capability planner.

    The primary capability comes from the routed scene; up to two secondary
    capabilities may be added only for explicit multi-intent keywords.  This is
    intentionally not a free-form tool planner.
    """
    t = str(text or "")
    ctx = str(evidence_text or "")
    _auth_followup = bool(
        _AUTH_FOLLOWUP_RE.fullmatch(t.strip())
        and re.search(r"AK|AccessKey|操作审计|审计|异常|高权限|RAM|子账号|子用户|IP", ctx, re.I))
    if _NON_DIAGNOSTIC_TURN_RE.fullmatch(t.strip()) and not _auth_followup:
        return []
    # Short conversational statements/acknowledgements ("这个是我自己创建的",
    # "还被修改记录了") do not justify an account-level API lookup by themselves.
    if len(t.strip()) <= 16 and not _DIAGNOSTIC_HINT_RE.search(t) and not _QUESTION_HINT_RE.search(t):
        return []
    # A pure UI-navigation question ("where is the menu / I cannot find it")
    # is not an account-fact lookup; running and printing API counts would be
    # irrelevant and can hide the navigation answer.
    if _NAVIGATION_TURN_RE.search(t) and not _ACCOUNT_FACT_RE.search(t):
        return []
    plan = []
    dom = (routing or {}).get("domain") or ""
    primary = _CAPABILITY_BY_DOMAIN.get(dom)
    # Use the current customer message for relevance guards. Prior customer
    # turns/OCR may contain unrelated account-fact words and must not make a
    # generic advisory or navigation question trigger an API call.
    hay = t
    # Only query account facts when the question is about this account's
    # state; a general "what does this advisory mean?" question should not get
    # an unrelated account count appended.
    if primary == "vuln_impact" and not _VULN_ACCOUNT_QUERY_RE.search(hay):
        primary = None
    elif primary == "alert_scan" and not _ALERT_ACCOUNT_QUERY_RE.search(hay):
        primary = None
    elif primary == "ak_audit_ram" and not (_AK_ACCOUNT_QUERY_RE.search(hay) or _auth_followup):
        primary = None
    elif primary == "billing_evidence" and not _BILLING_ACCOUNT_QUERY_RE.search(hay):
        primary = None
    elif primary == "baseline_compliance" and not _BASELINE_ACCOUNT_QUERY_RE.search(hay):
        primary = None
    elif primary == "cloud_assistant_readback" and not _CLOUD_ASSISTANT_QUERY_RE.search(hay):
        primary = None
    if primary:
        plan.append(primary)
    if _auth_followup and "ak_audit_ram" not in plan:
        plan.insert(0, "ak_audit_ram")
    hints = []
    if re.search(r"AK|AccessKey|子账号|子用户|RAM|操作审计|提权", t, re.I) and _AK_ACCOUNT_QUERY_RE.search(hay):
        hints.append("ak_audit_ram")
    if re.search(r"漏洞|CVE|补丁|PHP|应用漏洞|应急漏洞", t, re.I) and _VULN_ACCOUNT_QUERY_RE.search(hay):
        hints.append("vuln_impact")
    if re.search(r"安全组|端口|公网暴露|暴露面|快照", t, re.I):
        hints.append("asset_exposure")
    if _BASELINE_ACCOUNT_QUERY_RE.search(t):
        _billing_context = bool("billing_evidence" in plan or (
            _BASELINE_BILLING_TERMS_RE.search(t)
            and not re.search(r"基线|检查项|合规|风险项|巡检|弱口令", t)))
        if not _billing_context:
            hints.append("baseline_compliance")
    if (_VERSION_ACCOUNT_QUERY_RE.search(hay) and "billing_evidence" not in plan
            and "auth_quota" not in plan):
        hints.append("version_config")
    if ("billing_evidence" not in plan and _BILLING_ACCOUNT_QUERY_RE.search(hay)
            and re.search(r"安全中心|SAS", hay, re.I)):
        hints.append("billing_evidence")
    if _CLOUD_ASSISTANT_QUERY_RE.search(hay) and "cloud_assistant_readback" not in plan:
        hints.append("cloud_assistant_readback")
    for c in hints:
        if c not in plan:
            plan.append(c)
    return plan[:2]


def collect_for_route(routing, text, lookups, evidence_text="", credential_ok=True, region=None, billing_cycle=None):
    if not provider_active(lookups, credential_ok):
        return None
    plan = plan_capabilities(routing, text, evidence_text=evidence_text)
    if not plan:
        return None
    region = region or (getattr(lookups, "regions", None) or ["cn-hangzhou"])[0]
    results = []
    for cap in plan:
        try:
            if cap == "alert_scan":
                r = _collect_alert_scan(lookups, text, evidence_text, region)
            elif cap == "ak_audit_ram":
                r = _collect_ak_audit_ram(lookups, text, evidence_text, region)
            elif cap == "vuln_impact":
                r = _collect_vuln_impact(lookups, text, evidence_text, region)
            elif cap == "asset_exposure":
                r = _collect_asset_exposure(lookups, text, evidence_text, region)
            elif cap == "auth_quota":
                r = _collect_auth_quota(lookups, text, evidence_text, region)
            elif cap == "baseline_compliance":
                r = _collect_baseline(lookups, text, evidence_text, region)
            elif cap == "cloud_assistant_readback":
                r = _collect_cloud_assistant(lookups, text, evidence_text, region)
            elif cap == "version_config":
                r = _collect_version_config(lookups, text, evidence_text, region)
            elif cap == "billing_evidence":
                r = _collect_billing_evidence(lookups, text, evidence_text, region, billing_cycle=billing_cycle)
            else:
                r = None
            if r and (r.get("brief") or r.get("facts")):
                results.append(r)
        except Exception as exc:
            results.append({"capability_id": cap, "facts": {}, "errors": ["collector_exception:" + type(exc).__name__],
                            "called": [], "brief": ""})
    if not results:
        return None
    briefs = [r.get("brief") for r in results if r.get("brief")]
    for r in results:
        r["state"] = _result_state(r)
    _states = [r.get("state") for r in results]
    if any(x == "ok" for x in _states):
        overall = "ok"
    elif any(x == "partial" for x in _states):
        overall = "partial"
    elif any(x == "unavailable" for x in _states):
        overall = "unavailable"
    else:
        overall = "empty"
    _src = provider_source(lookups)
    if getattr(lookups, "bill_api_mock", False):
        _fact_src = "bill_api_mock"
    elif getattr(lookups, "version_api_mock", False):
        _fact_src = "version_api_mock"
    elif getattr(lookups, "customer_grounded", False):
        _fact_src = "ticket_extracted_customer"
    else:
        _fact_src = _src
    return {
        "schema_version": "capability_evidence",
        "facts_source": _src,
        "fact_provenance": _fact_src,
        "plan": plan,
        "results": results,
        "state": overall,
        "brief": " ".join(dict.fromkeys(briefs))[:260],
        "errors": sorted({e for r in results for e in (r.get("errors") or [])}),
        "called": sorted({c for r in results for c in (r.get("called") or [])}),
        "attempted": sorted({c for r in results for c in (r.get("attempted") or [])}),
    }


_EVENT_FALLBACK_RE = re.compile(
    r"(?:该\s*)?32\s*位字符串是告警/事件\s*ID[^。]*。?|"
    r"扫描未发现病毒不代表没有外联[^。]*。?"
)


def has_event_detail(capability_evidence):
    for r in ((capability_evidence or {}).get("results") or []):
        if isinstance(r, dict) and isinstance((r.get("facts") or {}).get("alert_event"), dict):
            return True
    return False


def strip_event_fallback(answer):
    """When event detail facts are present, drop the static UUID fallback explanation."""
    return re.sub(r"\s+", " ", _EVENT_FALLBACK_RE.sub("", str(answer or ""))).strip()


def insert_brief(answer, brief, max_chars=350):
    """Insert a brief evidence sentence only when it fits; never displace safety."""
    text = str(answer or "")
    b = str(brief or "").strip()
    if not text or not b or b in text:
        return text
    if b.startswith(("已核对账号", "您好，已核实您的账号", "已核实您的账号")) or b.startswith("当前无法读取") or "无法读取账号" in b:
        kept = []
        for sent in re.split(r"(?<=[。！？\n])", text):
            st = sent.strip()
            if (st.startswith("仅当前授权账号范围") and "以控制台页面为准" in st) or \
                    st in ("具体以控制台页面为准。", "仅当前授权账号范围。"):
                continue
            kept.append(sent)
        text = "".join(kept).strip() or text
    if b.startswith("您好，已核实您的账号："):
        for _p in ("您好，已核实您的账号：", "您好，已核实您的账号。"):
            if text.startswith(_p):
                text = text[len(_p):].lstrip()
                break
    if b.startswith("您好，已核实您的账号") and text.startswith(("您好，", "您好：", "您好,")):
        text = re.sub(r"^您好[，,：:]\s*", "", text, count=1)
    candidate = b + "\n" + text
    if len(candidate) <= int(max_chars):
        return candidate
    return text
