#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fact Plane v0 + customer-safe formatting for structured read-only API facts.

A fact entry may be either the legacy plain field dict (treated as state ``ok``)
or an explicit ``{"state": <state>, "fields": {...}}`` wrapper.  States:
``ok | partial | empty | unavailable | permission_denied``.  Only allow-listed
short sentences are returned; raw payloads, provenance and credentials never
reach customer text.
"""

STATES = ("ok", "partial", "empty", "unavailable", "permission_denied")

_FW_VERDICT = {
    "allowed": "已放行",
    "absent": "未放行",
    "scoped_out": "有放行规则但源范围未覆盖客户出口 IP",
    "dropped": "存在 drop 规则",
}

_FACT_LABELS = {
    "instance": "实例状态",
    "firewall": "防火墙",
    "traffic": "当月流量",
    "monitor": "近 24 小时监控",
    "disk": "磁盘",
    "snapshots": "快照",
    "images": "镜像",
    "plan_upgrade": "升配套餐",
    "price": "新购询价",
    "cloud_assistant": "云助手状态",
    "passwords_setting": "密码设置状态",
    "dns": "域名解析",
    "invocations": "云助手调用记录",
    "ip_registry": "公开 IP 注册归属查询",
}

_STATE_FALLBACK = {
    "empty": "只读核查：{label}未返回记录，不代表不存在，请以控制台为准。",
    "partial": "注意：部分只读核查结果不完整，请以控制台为准。",
    "unavailable": "只读核查：{label}当前接口不可用，无法核实，请以控制台为准。",
    "permission_denied": "只读核查：{label}当前只读凭证无权查询，无法据此判断，请以控制台或授权后核实。",
}

_PERMISSION_MARKERS = (
    "forbidden", "accessdenied", "unauthorized", "notauthorized",
    "incorrectdomainuser", "permission", "invalidauthority",
)


def fact_result(state="ok", fields=None):
    """Build a Fact Plane entry (state defaults to ``ok``)."""
    st = state if state in STATES else "unavailable"
    return {"state": st, "fields": dict(fields or {})}


def classify_error(err):
    """Map an API/CLI error string to ``permission_denied`` or ``unavailable``."""
    s = str(err or "").lower()
    if any(m in s for m in _PERMISSION_MARKERS):
        return "permission_denied"
    return "unavailable"


def instance_lookup_fact(res):
    """Map a _instance_lookup.find_instance result to a Fact Plane entry (or None if no id)."""
    if not isinstance(res, dict):
        return None
    resolution = str(res.get("resolution") or "")
    if resolution in ("no_identifier", ""):
        return None
    if resolution in ("not_found", "not_found_truncated", "not_found_timeout"):
        return fact_result("empty")
    if resolution == "api_error":
        return fact_result(classify_error(res.get("error")), {})
    if resolution in ("region_list_error", "timeout") or res.get("timeout"):
        return fact_result("unavailable")
    return None


def monitor_fact_result(fields, errors=()):
    """Combine already-normalized monitor fields and API errors into one Fact entry."""
    fields = dict(fields or {})
    errors = [e for e in (errors or ()) if e]
    if fields and errors:
        return fact_result("partial", fields)
    if fields:
        return fact_result("ok", fields)
    if errors:
        return fact_result(classify_error(errors[0]), {})
    return fact_result("empty")


def instance_fact(me, extras=()):
    """Build an ``instance`` fact from a ListInstances item (customer-safe fields only)."""
    if not isinstance(me, dict):
        return fact_result("unavailable")
    spec = me.get("ResourceSpec") or {}
    fields = {
        "region": me.get("RegionId"),
        "status": me.get("Status"),
        "business_status": me.get("BusinessStatus"),
        "disable_reason": me.get("DisableReason") or None,
        "plan_id": me.get("PlanId"),
        "cpu": spec.get("Cpu"),
        "memory_gib": spec.get("Memory"),
        "bandwidth_mbps": spec.get("Bandwidth"),
    }
    if "public_ip" in (extras or ()):
        fields["public_ip"] = me.get("PublicIpAddress")
    if "expired_time" in (extras or ()):
        fields["expired_time"] = me.get("ExpiredTime")
    return fact_result("ok", {k: v for k, v in fields.items() if v not in (None, "")})


def passwords_setting_fact(ps):
    """Build a ``passwords_setting`` fact from DescribeInstancePasswordsSetting."""
    if not isinstance(ps, dict) or ps.get("_error"):
        return fact_result(classify_error((ps or {}).get("_error")), {})
    return fact_result("ok", {
        "instance_password_set": ps.get("InstancePasswordSetting"),
        "vnc_password_set": ps.get("VncPasswordSetting"),
    })


def _fmt_num(v, digits=1):
    try:
        f = float(v)
        if abs(f - int(f)) < 1e-9:
            return str(int(f))
        return ("%." + str(digits) + "f") % f
    except (TypeError, ValueError):
        return str(v)


def _unwrap(key, entry):
    """Return (state, fields, is_wrapper) for a raw api_facts entry."""
    if isinstance(entry, dict) and entry.get("state") in STATES:
        fields = entry.get("fields")
        return entry["state"], (fields if isinstance(fields, dict) else {}), True
    if isinstance(entry, dict):
        if entry.get("_error"):
            return "unavailable", {}, True
        return "ok", entry, False
    return "unavailable", {}, True


_STATUS_ZH = {
    "Running": "运行中", "Stopped": "已停止", "Stopping": "停止中",
    "Starting": "启动中", "Pending": "处理中", "Resetting": "重置中",
    "Upgrading": "升级中", "Normal": "正常", "Overdue": "欠费",
    "Expired": "已到期", "Disable": "已禁用", "Financial": "欠费锁定",
}


def _zh_status(v):
    return _STATUS_ZH.get(str(v or "").strip(), v)


def format_api_facts(raw_facts, friendly=False):
    facts = {}
    raw_notes = []
    if not isinstance(raw_facts, dict):
        return []
    for raw_key, entry in raw_facts.items():
        key = "passwords_setting" if raw_key == "password_settings" else raw_key
        state, fields, wrapped = _unwrap(key, entry)
        if state == "ok" and wrapped and not fields:
            state = "empty"
        if state in ("ok", "partial"):
            facts[key] = fields
        if state != "ok":
            label = _FACT_LABELS.get(key, key)
            raw_notes.append(_STATE_FALLBACK[state].format(label=label))
    notes = []
    for n in raw_notes:
        if n not in notes:
            notes.append(n)
    out = []

    inst = facts.get("instance") or {}
    if inst:
        parts = []
        if inst.get("region"):
            parts.append("地域 %s" % inst["region"])
        if inst.get("status"):
            parts.append("状态 %s" % (_zh_status(inst["status"]) if friendly else inst["status"]))
        if inst.get("business_status"):
            parts.append("业务状态 %s" % (_zh_status(inst["business_status"]) if friendly else inst["business_status"]))
        if inst.get("disable_reason"):
            parts.append("禁用原因 %s" % inst["disable_reason"])
        if inst.get("plan_id"):
            parts.append("套餐 %s" % inst["plan_id"])
        if inst.get("cpu") or inst.get("memory_gib"):
            parts.append("规格 %s 核 / %s GiB" % (inst.get("cpu", "?"), inst.get("memory_gib", "?")))
        if inst.get("bandwidth_mbps") is not None:
            parts.append("峰值带宽 %s Mbps" % inst["bandwidth_mbps"])
        if inst.get("public_ip"):
            parts.append("公网 IP %s" % inst["public_ip"])
        if inst.get("expired_time"):
            parts.append("到期时间 %s（UTC）" % inst["expired_time"])
        if parts:
            out.append("本次只读核查：实例" + "，".join(parts) + "。")

    fw = facts.get("firewall") or {}
    if fw.get("port"):
        verdict = _FW_VERDICT.get(fw.get("verdict"), "状态未知")
        count = fw.get("rule_count")
        prefix = ("实例防火墙共 %s 条规则，" % count) if count is not None else "实例防火墙"
        out.append("%s端口 %s %s。" % (prefix, fw["port"], verdict))

    traffic = facts.get("traffic") or {}
    if traffic.get("used_gb") is not None or traffic.get("total_gb") is not None:
        bits = []
        if traffic.get("used_gb") is not None:
            bits.append("已用 %s GB" % _fmt_num(traffic["used_gb"], 2))
        if traffic.get("total_gb") is not None:
            bits.append("总量 %s GB" % _fmt_num(traffic["total_gb"], 2))
        if traffic.get("remaining_gb") is not None:
            bits.append("剩余 %s GB" % _fmt_num(traffic["remaining_gb"], 2))
        if traffic.get("overflow_gb") is not None:
            bits.append("超额 %s GB" % _fmt_num(traffic["overflow_gb"], 2))
        out.append("当月流量：" + "，".join(bits) + "。")

    mon = facts.get("monitor") or {}
    if mon:
        bits = []
        if mon.get("cpu_peak_pct") is not None:
            bits.append("CPU 峰值 %s%%" % _fmt_num(mon["cpu_peak_pct"], 2))
        if mon.get("cpu_avg_pct") is not None:
            bits.append("CPU 均值 %s%%" % _fmt_num(mon["cpu_avg_pct"], 2))
        if mon.get("mem_peak_gib") is not None:
            bits.append("内存峰值 %s GiB" % _fmt_num(mon["mem_peak_gib"], 2))
        if mon.get("disk_used_pct") is not None:
            bits.append("磁盘使用率 %s%%" % _fmt_num(mon["disk_used_pct"], 1))
        if mon.get("disk_read_iops") is not None:
            bits.append("读 IOPS 峰值 %s" % _fmt_num(mon["disk_read_iops"], 1))
        if mon.get("disk_write_iops") is not None:
            bits.append("写 IOPS 峰值 %s" % _fmt_num(mon["disk_write_iops"], 1))
        if mon.get("out_bw_peak_mbps") is not None:
            bits.append("出网峰值 %s Mbps" % _fmt_num(mon["out_bw_peak_mbps"], 2))
        if mon.get("in_bw_peak_mbps") is not None:
            bits.append("入网峰值 %s Mbps" % _fmt_num(mon["in_bw_peak_mbps"], 2))
        if bits:
            out.append("近 24 小时监控：" + "，".join(bits) + "。")

    reg = facts.get("ip_registry") or {}
    if reg:
        items = reg.get("items") if isinstance(reg.get("items"), list) else []
        bits, srcs = [], []
        for it in items:
            if not isinstance(it, dict):
                continue
            owner = str(it.get("owner") or "").strip()
            asn = str(it.get("asn") or "").strip()
            if len(owner) > 28:
                cut = owner[:28]
                owner = (cut.rsplit(" ", 1)[0] if " " in cut else cut).strip()
            if asn and asn not in owner:
                owner = (owner + "（%s）" % asn) if owner else asn
            if owner and owner not in bits:
                bits.append(owner)
            src = str(it.get("source") or "").strip()
            if src and src not in srcs:
                srcs.append(src)
        if bits:
            out.append("公开 IP 归属查询（%s，仅供参考）：%s。" % (
                "/".join(srcs[:1]) or "公开注册信息", "；".join(bits[:2])))

    disk = facts.get("disk") or {}
    if disk:
        bits = []
        if disk.get("system_gib") is not None:
            bits.append("系统盘 %s GiB" % disk["system_gib"])
        if disk.get("data_disks") is not None:
            dstr = "数据盘 %s 块" % disk["data_disks"]
            if disk.get("data_gib") is not None:
                dstr += "（%s GiB）" % disk["data_gib"]
            bits.append(dstr)
        if disk.get("used_pct") is not None:
            bits.append("使用率约 %s%%" % _fmt_num(disk["used_pct"], 1))
        if bits:
            out.append("磁盘核查：" + "，".join(bits) + "。")

    snaps = facts.get("snapshots") or {}
    if snaps.get("total") is not None:
        extra = ""
        if snaps.get("usable") is not None:
            extra = "，可用 %s 个" % snaps["usable"]
        out.append("当前快照 %s 个%s。" % (snaps["total"], extra))

    imgs = facts.get("images") or {}
    if imgs:
        bits = []
        if imgs.get("public_count") is not None:
            bits.append("公共镜像 %s 个" % imgs["public_count"])
        if imgs.get("custom_count") is not None:
            bits.append("自定义镜像 %s 个" % imgs["custom_count"])
        if bits:
            out.append("镜像核查：" + "，".join(bits) + "。")

    pu = facts.get("plan_upgrade") or {}
    if pu.get("top"):
        top = pu["top"] or {}
        bits = []
        if top.get("disk_gib") is not None:
            bits.append("可升至系统盘 %s GiB" % top["disk_gib"])
        if top.get("plan_id"):
            bits.append("套餐 %s" % top["plan_id"])
        if top.get("cpu") or top.get("memory_gib"):
            bits.append("CPU %s / 内存 %s GiB" % (top.get("cpu", "?"), top.get("memory_gib", "?")))
        if top.get("price") not in (None, ""):
            bits.append("原价 %s %s/月" % (top["price"], top.get("currency") or ""))
        if bits:
            out.append("升级核查：" + "，".join(bits) + "（差价以控制台升级页为准）。")
    elif pu.get("candidate_count") is not None:
        out.append("可变配套餐 %s 个（同族 %s 个）。" % (
            pu.get("candidate_count"), pu.get("same_family_count", "?")))

    price = facts.get("price") or {}
    if price.get("original") not in (None, "") or price.get("trade") not in (None, ""):
        bits = []
        if price.get("original") not in (None, ""):
            bits.append("原价 %s" % price["original"])
        if price.get("trade") not in (None, ""):
            bits.append("交易价 %s" % price["trade"])
        if price.get("currency"):
            bits.append("币种 %s" % price["currency"])
        out.append("新购询价（只读，非活动价）：" + "，".join(bits) + "。")

    ca = facts.get("cloud_assistant") or {}
    if ca.get("status") is not None:
        out.append("云助手插件：%s。" % ("运行中" if ca["status"] else "未运行"))

    ps = facts.get("passwords_setting") or {}
    if ps:
        bits = []
        if ps.get("instance_password_set") is not None:
            bits.append("实例密码%s" % ("已设置" if ps["instance_password_set"] else "未设置"))
        if ps.get("vnc_password_set") is not None:
            bits.append("VNC 密码%s" % ("已设置" if ps["vnc_password_set"] else "未设置"))
        if bits:
            out.append("密码设置状态（只读，不含凭据）：" + "，".join(bits) + "。")

    dns = facts.get("dns") or {}
    if dns.get("domain"):
        ips = dns.get("a_records") or []
        out.append("域名 %s 的 A 记录：%s。" % (dns["domain"], "、".join(ips) if ips else "无"))
        if dns.get("matches_instance") is True:
            out.append("解析指向与本实例公网 IP 一致。")
        elif dns.get("matches_instance") is False:
            out.append("解析指向与本实例公网 IP 不一致。")

    inv = facts.get("invocations") or {}
    if inv.get("total") is not None:
        out.append("云助手调用记录共 %s 条。" % inv["total"])

    return notes + out


def selfcheck():
    lines = format_api_facts({
        "instance": {"region": "cn-hangzhou", "status": "Stopping", "plan_id": "p1"},
        "firewall": {"port": "22", "verdict": "absent", "rule_count": 3},
        "traffic": {"used_gb": 12.5, "total_gb": 100, "overflow_gb": 0},
        "price": {"original": "60.00", "trade": "60.00", "currency": "CNY"},
    })
    assert len(lines) == 4 and "Stopping" in lines[0] and "22" in lines[1] and "12.5" in lines[2]
    assert "60.00" in lines[3]
    denied = format_api_facts({"dns": fact_result("permission_denied")})
    assert len(denied) == 1 and "无权" in denied[0] and "不存在" not in denied[0]
    empty = format_api_facts({"snapshots": fact_result("empty")})
    assert len(empty) == 1 and "不代表不存在" in empty[0]
    partial = format_api_facts({"dns": fact_result("partial", {
        "domain": "example.com", "a_records": ["203.0.113.7"], "matches_instance": True})})
    assert len(partial) == 3 and "不完整" in partial[0] and "example.com" in partial[1]
    inst = format_api_facts({"instance": instance_fact({
        "RegionId": "cn-hangzhou", "Status": "Running", "BusinessStatus": "Normal",
        "ResourceSpec": {"Cpu": 2, "Memory": 2.0, "Bandwidth": 30}})})
    assert "Running" in inst[0] and "2 核" in inst[0]
    ps = format_api_facts({"password_settings": passwords_setting_fact({
        "InstancePasswordSetting": True, "VncPasswordSetting": False})})
    assert "实例密码已设置" in ps[0] and "VNC 密码未设置" in ps[0]
    err = passwords_setting_fact({"_error": "IncorrectDomainUser"})
    assert err["state"] == "permission_denied"
    print("[selfcheck] _reply_facts OK")


if __name__ == "__main__":
    selfcheck()
