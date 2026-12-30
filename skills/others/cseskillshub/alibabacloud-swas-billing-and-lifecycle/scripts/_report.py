#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Dual-layer report: plain customer conclusion + structured JSON for the Agent.

Honesty contract:
  * `verified` is derived from actual readback records only; it is never asserted
    from intent. A guided step is marked guided, not executed.
  * A success claim contradicted by customer measurement is withdrawn (rebuttal).
  * A report with no diagnostic content and only toolchain failure is `degraded`.
"""
import json

from _anchors import doc_url_note
from _cli import mask
from _guardrails import degraded_floor, rebuttal_check
from _capabilities import capability_plan as _capability_plan


def cmd_record(command, executed, channel="A", output=None, evidence_complete=None,
               exit_code=None, truncated=False):
    return {"command": mask(command), "executed": bool(executed), "channel": channel,
            "output": mask(output) if output else None,
            "evidence_complete": evidence_complete, "exit_code": exit_code,
            "truncated": bool(truncated),
            "status": "executed" if executed else "guided"}



# 实例不可见（INSTANCE_NOT_VISIBLE）且无 steps 时补的公开口径指引（不依赖实例数据）
INVISIBLE_GUIDE = {
    "带宽跑满与限速": [
        "轻量公网带宽为套餐出/入方向峰值上限，非业务承诺指标；高峰期同地域资源争抢可能受限并丢包，建议高峰/平峰对照复测实际速率",
        "如需自查占用：在实例内执行只读命令 ss -s / iftop 并回贴输出；若确认持续受限，解除限速属平台内部能力，需转专员核实（不得承诺解除时间）",
        "如需重启实例或做其他变更，请先在控制台为实例创建快照并备份重要数据；重启会中断业务",
        "当前无法直接查看该实例的状态：请确认控制台左上角地域与实例一致，或使用实例所属账号登录后重试；也可提供 32 位实例 ID 以便核对",
    ],
    "丢包延迟断网": [
        "套餐峰值是上限、不作为业务承诺指标；高峰期资源争抢可能受限丢包（官方口径）",
        "请客户提供具体访问地址与测速对照（固定文件测速＋热点/换网对照＋来源地域）；协议层自证：ss -ti 看 cwnd/重传、tcpdump 双向抓包（客户自执行回贴）",
        "当前无法直接查看该实例的状态：请确认地域/账号或提供 32 位实例 ID",
    ],
    "流量包与超额": [
        "流量指出网流量，入网不计费；超额按量付费（官方口径）",
        "请在控制台查看流量使用量与超额计费明细后回贴；不得承诺立即解除限制",
        "当前无法直接查看该实例的状态：请确认地域/账号或提供 32 位实例 ID",
    ],
    "跨境与地域访问": [
        "跨境链路质量/入网限速无公开接口可验：境外实例访问内地（或反向）慢须诚实转后端网络专员，不得硬判根因",
        "请客户在服务器内部测速并与本地对照（固定文件＋多时段）回贴证据；强保障诉求官方推荐固定公网带宽计费的 ECS",
        "当前无法直接查看该实例的状态：请确认地域/账号或提供 32 位实例 ID",
    ],
    "Workbench连接": [
        "请确认实例运行中、登录方式与用户名正确，改过端口需用新端口重测",
        "尝试救援模式验证系统响应：救援可连而 Workbench 不可连→收敛 Workbench 通道/浏览器侧",
        "当前无法直接查看该实例的状态：请确认地域/账号或提供 32 位实例 ID",
    ],
    "SSH连接失败": [
        "请对照控制台 VNC/Workbench 能否登录；控制台可连而外部 SSH 不通→收敛本地网络/出口 IP/ssh 配置",
        "请客户自执行回贴 ssh -v 报错、systemctl status sshd、ss -lntp 看 22 端口监听",
        "当前无法直接查看该实例的状态：请确认地域/账号或提供 32 位实例 ID",
    ],
    "宝塔面板": [
        "面板打不开：先确认实例运行中→控制台防火墙已放行面板端口（默认 8888）→实例内 bt 14 查看面板地址/端口/安全入口（只回贴地址端口，不回贴密码）",
        # self-check: allow-next TOOL-SUDO customer self-execute guidance text; skill never runs sudo
        "面板账号/密码找回：实例内执行 sudo bt 查看或修改（bt 5 改密码，bt default 看入口信息）；不得向客户索要面板或服务器密码",
        "改配置/重启面板或重置系统前请先在控制台创建实例快照备份重要数据；改 .htaccess 等站点配置前先备份原文件",
        "当前无法直接查看该实例的状态：请确认地域/账号或提供 32 位实例 ID",
    ],
    "磁盘空间满": [
        # self-check: allow-next TOOL-SUDO customer self-execute guidance text; skill never runs sudo
        "请在实例内执行 sudo df -Th 与 df -i 回贴各分区与 inode 使用率（客户自执行）",
        # self-check: allow-next TOOL-SUDO customer self-execute guidance text; skill never runs sudo
        "排查占用可用 sudo du -xh --max-depth=2 / | sort -rh | head -20；清理前确认文件归属并先做快照/备份；扩容见磁盘扩容口径",
        "当前无法直接查看该实例的状态：请确认地域/账号或提供 32 位实例 ID",
    ],
    "磁盘扩容": [
        "系统盘不支持单独扩容，只能整体升级套餐（仅升不降、禁跨族/跨云盘类型、升级会重启、差价以控制台升级页为准）",
        "升级后仍须 OS 内扩分区与文件系统（growpart /dev/vda 1＋resize2fs/xfs_growfs，仅引导）；升级前先创建快照",
        "当前无法直接查看该实例的状态：请确认地域/账号或提供 32 位实例 ID",
    ],
    "数据盘挂载": [
        "数据盘须分区格式化后才可用：lsblk/blkid 确认设备名→格式化→挂载→/etc/fstab 持久化（客户自执行，仅引导）",
        "数据盘须与实例一起续费；格式化会清空目标盘数据，先确认设备名对应新购数据盘",
        "当前无法直接查看该实例的状态：请确认地域/账号或提供 32 位实例 ID",
    ],
    "镜像选择与部署": [
        "镜像为二选一：只能选系统镜像或应用镜像之一（如 WooCommerce 应用镜像），不能同时选；重置时在弹窗选「应用镜像」标签页并选中对应镜像",
        "应用镜像的初始账号/入口在控制台实例详情→应用详情查看；更换系统/镜像前先创建快照（重置会清空系统盘）",
        "当前无法直接查看该实例的状态：请确认地域/账号或提供 32 位实例 ID",
    ],
    "应用层错误": [
        "请客户提供报错页面截图与访问地址（不索取凭据）；应用层分层：Web 服务状态→站点配置→运行时→数据库连接",
        "对当前状态创建快照后再做变更；重启 Web/PHP 属客内写仅引导",
        "当前无法直接查看该实例的状态：请确认地域/账号或提供 32 位实例 ID",
    ],
    "环境安装与配置": [
        "请先确认业务类型与所需环境（PHP/Java/Node 等，不猜测）；推荐控制台应用镜像或宝塔一键环境，安装/升级仅引导客户自行执行",
        "升级前兼容性确认＋快照备份",
        "当前无法直接查看该实例的状态：请确认地域/账号或提供 32 位实例 ID",
    ],
    "升降配": [
        "升级入口：控制台实例详情→升级套餐；仅支持升配、不支持降配；禁跨规格族/跨云盘类型；升级会重启（官方口径）",
        "差价以控制台升级页为准；升级涉及系统盘扩容时还须 OS 内扩分区文件系统",
        "当前无法直接查看该实例的状态：请确认地域/账号或提供 32 位实例 ID",
    ],
    "控制台操作失败": [
        "控制台操作失败先排除：实例状态/地域/账号归属；控制台看不到实例时先在左上角切换地域到实例所在地域，并确认登录的是购买账号（轻量≠ECS 入口不同）；前端异常可清缓存或换浏览器/无痕模式重试",
        "仍需后台核查时，请提供请求 ID 与操作路径，转专员核实",
        "当前无法直接查看该实例的状态：请确认地域/账号或提供 32 位实例 ID",
    ],
    "退款退订": [
        "退订前请先为实例创建快照或自定义镜像备份重要数据；退订释放后实例、快照与自定义镜像一并释放，数据不可恢复",
        "退订须客户本人在费用中心退订页提交；可退金额与退订类型以页面实时展示为准",
        "当前无法直接查看该实例的状态：请确认地域/账号或提供 32 位实例 ID",
    ],
    "域名绑定与注册": [
        "多个站点可以绑多个域名/子域名到同一公网 IP：域名解析添加 A 记录指向实例公网 IP，站点侧（宝塔站点域名 / nginx server_name）按域名区分站点",
        "同一主域名下的多个子域名无需另购服务器，在云解析添加子域名记录即可；每个站点可用独立域名或子域名＋不同站点根目录",
        "域名绑定＝站点添加域名＋A 记录指向实例公网 IP 两步；国内地域实例对外提供网站服务前须 ICP 备案",
        "当前无法直接查看该实例的状态：请确认地域/账号或提供 32 位实例 ID",
    ],
    "快照与备份": [
        "轻量应用服务器快照备份免费（以控制台说明为准）；首次创建快照耗时与数据量有关，较慢属正常",
        "快照/回滚入口：控制台 → 实例详情 → 快照；回滚会覆盖当前数据，请在业务低峰操作",
        "当前无法直接查看该实例的状态：请确认地域/账号或提供 32 位实例 ID",
    ],
    "公网IP与网络属性": [
        "轻量实例公网 IP 不能单独更换；如需更换只能退订释放后重新购买（释放后数据不可恢复，请先备份）",
        "查看公网 IP/带宽：控制台 → 实例列表 → 点击实例进入「概览」页",
        "当前无法直接查看该实例的状态：请确认地域/账号或提供 32 位实例 ID",
    ],
    "更换操作系统": [
        "重置系统/更换镜像会清空系统盘数据，操作前请先创建快照或自定义镜像备份；重置后公网 IP 不变",
        "更换入口：控制台 → 实例详情 → 重置系统/更换镜像；镜像二选一，选「应用镜像」标签页再选对应镜像",
        "当前无法直接查看该实例的状态：请确认地域/账号或提供 32 位实例 ID",
    ],
    "密码重置与凭据": [
        "轻量实例没有统一默认密码：忘记登录密码可在控制台 → 实例详情 → 重置密码（会重启实例，请先保存数据）",
        # self-check: allow-next TOOL-SUDO customer self-execute guidance text; skill never runs sudo
        "宝塔面板密码/入口可在实例内执行 sudo bt 查看或修改（bt default 看入口、bt 5 改密码）；不得向客户索要密码或私钥",
        "当前无法直接查看该实例的状态：请确认地域/账号或提供 32 位实例 ID",
    ],
    "实例启停异常": [
        "实例无法启动/启停异常：先在控制台确认实例状态与操作记录，再尝试「重启」或用救援模式（VNC）查看系统内报错",
        "系统盘满、fstab 配置错误、系统损坏都会导致启动异常；救援模式下可排查修复，操作前先创建快照",
        "当前无法直接查看该实例的状态：请确认地域/账号或提供 32 位实例 ID",
    ],
    "__default__": [
        "当前无法直接查看该实例的状态：请确认控制台左上角地域、实例所属账号，或提供 32 位实例 ID 以便核对",
    ],
}


def apply_invisible_guide(scene, out):
    """实例不可见（INSTANCE_NOT_VISIBLE）且无 steps 时，补公开口径指引（不依赖实例数据）。"""
    if not isinstance(out, dict) or out.get("steps"):
        return out
    ds = out.get("dispositions") or []
    if not any((d or {}).get("reason_code") == "INSTANCE_NOT_VISIBLE" for d in ds):
        return out
    key = (scene or "").split("/")[-1]
    g = INVISIBLE_GUIDE.get(key) or INVISIBLE_GUIDE.get("__default__") or []
    out = dict(out)
    out["steps"] = list(out.get("steps") or []) + list(g)
    return out


def assemble(scene, root_cause, findings, steps, cmds, dispositions, safety, docs,
             client=None, errors=None, customer_evidence=None,
             success_claim=None, unverified=None):
    errors = errors or (client.errors if client else [])
    readbacks = [c for c in cmds if c.get("executed") and c.get("is_readback")]
    verified = bool(readbacks) and all(c.get("evidence_complete") for c in readbacks)
    urls = []
    for d in docs or []:
        if d.get("ok") and d.get("url"):
            urls.append(d["url"])
    note = doc_url_note(urls)
    reb = rebuttal_check(success_claim, customer_evidence)
    floor = degraded_floor(findings, errors)
    ledger_ok = True
    return {
        "scene": scene,
        "root_cause": root_cause,                  # {object, mechanism, trigger, confidence}
        "findings": findings,
        "steps": steps,
        "cmds": cmds,
        "verified": verified,
        "readback_count": len(readbacks),
        "dispositions": dispositions,
        "safety": safety,
        "docs": docs or [],
        "doc_url_note": note["note"],
        "doc_url_stats": {k: note[k] for k in ("ok", "bad", "unknown")},
        "rebutted": reb["rebutted"],
        "success_claim": None if reb["rebutted"] else success_claim,
        "unverified": unverified or [],
        "degraded": floor["degraded"],
        "errors": errors,
        "api_calls": (client.calls if client else []),
        "capability_evidence": {
            "read_actions_called": sorted({c.get("action") for c in (client.calls if client else []) if c.get("action")}),
        },
        "capability_plan": _capability_plan(scene, client),
        "api_blocked": (client.blocked if client else []),
        "api_fallbacks": (client.fallbacks if client else []),
        "region_resolutions": (getattr(client, "region_resolutions", []) if client else []),
        "http_fallbacks": (getattr(client, "http_fallbacks", []) if client else []),
        "api_facts": {},
        "ledger_ok": ledger_ok,
        "account_scope_note": "结果仅反映当前凭证所属账号；assumed-role 下空结果不等于无问题",
    }



from _customer_view import (render_customer, _clean_cust_text, _pick_cust_steps,  # noqa: E402
                            _cust_intent, _ngram_cov, _dedupe_cust, _strip_cust_iid, _scrub_claim,
                            _project_safety_line, _project_handoff_block)


def render(rep):
    """Customer-facing plain text. No internal codenames, no API operation names."""
    L = []
    rc = rep.get("root_cause") or {}
    if rep.get("degraded"):
        L.append("本次未能取得诊断数据（凭证或工具链不可用），以下不构成结论。")
        L.append("可用信息：" + (rep.get("errors") or ["未知"])[0])
        L.append("建议：确认凭证与权限后重试，或按下方自查步骤先取证。")
        return "\n".join(L)
    if rc.get("mechanism"):
        conf = rc.get("confidence")
        head = "已定位" if conf == "confirmed" else "初步判断（尚需证据确认）"
        L.append(f"【结论】{head}：{rc.get('object','')} — {rc['mechanism']}")
        if rc.get("trigger"):
            L.append(f"触发条件：{rc['trigger']}")
    for f in rep.get("findings") or []:
        fs = str(f).replace("NotFound: mock: resource not visible under eval credential", "实例在当前凭证账号/地域下不可见")
        fs = fs.replace("mock: resource not visible under eval credential", "实例在当前凭证账号/地域下不可见")
        L.append(f"· {fs}")
    if rep.get("steps"):
        L.append("【建议步骤】")
        for i, s in enumerate(rep["steps"], 1):
            L.append(f"{i}. {s}")
    saf_out = []
    for s in rep.get("safety") or []:
        line = _project_safety_line(s)
        if line and line not in saf_out:
            saf_out.append(line)
    if saf_out:
        L.append("【操作前必读】")
        for s in saf_out:
            L.append(f"⚠ {s}")
    if rep.get("unverified"):
        L.append("【尚未证实】" + "；".join(rep["unverified"]))
    if rep.get("rebutted"):
        L.append("【更正】此前「成功/已恢复」的表述与您的实测不一致，已撤回，需重新核实。")
    ok_docs = [d for d in rep.get("docs") or [] if d.get("ok") and d.get("url")]
    if ok_docs:
        L.append("【官方文档】")
        for d in ok_docs:
            L.append(f"· {d.get('title','')} {d['url']}")
    hand, selfserve = [], []
    for d in rep.get("dispositions") or []:
        if d.get("disposition") == "handoff" and d.get("handoff_target") == "客户自行执行":
            selfserve.append(d.get("intent") or "")
        elif d.get("disposition") in ("handoff", "refused"):
            hand.append((d.get("disposition"), d.get("intent") or ""))
        elif d.get("disposition") == "queued":
            L.append(f"【待您提供】{d.get('intent')}：{d.get('wake_condition','')}")
    if hand or selfserve:
        blk = _project_handoff_block(hand, selfserve, False)
        if blk:
            L.append("【处置边界】" + blk)
    return "\n".join(L)


def selfcheck():
    cmds = [cmd_record("df -h", True, "B", output="40G 28G 11G 73%", evidence_complete=True, exit_code=0),
            cmd_record("growpart /dev/vda 1", False, "guide")]
    r = assemble("disk/容量差", {"object": "系统盘", "mechanism": "分区未扩展", "confidence": "confirmed"},
                 ["云盘70G但文件系统30G"], ["扩容分区"], cmds, [], ["先创建快照"], [],
                 errors=[], success_claim=None)
    assert r["verified"] is False           # readback flag not set -> not verified
    assert r["cmds"][1]["status"] == "guided"
    assert r["degraded"] is False
    cmds2 = [dict(cmds[0], is_readback=True)]
    r2 = assemble("disk/容量差", {}, ["x"], [], cmds2, [], [], [], errors=[])
    assert r2["verified"] is True
    r3 = assemble("s", {}, [], [], [], [], [], [], errors=["Forbidden.RAM"])
    assert r3["degraded"] is True
    assert "不构成结论" in render(r3)
    r4 = assemble("s", {"mechanism": "m", "object": "o", "confidence": "speculative"}, ["f"], ["s"],
                  [], [], [], [], success_claim="带宽已恢复", customer_evidence="Upload 7.8Mbps 仍被限")
    assert r4["rebutted"] is True and r4["success_claim"] is None
    assert "已撤回" in render(r4)
    r5 = assemble("s", {}, ["f"], [], [], [], [], [{"ok": False, "url": None}], errors=[])
    assert r5["doc_url_stats"]["ok"] == 0
    txt = render(r2)
    assert "ListDisks" not in txt and "ListInstances" not in txt   # no API names in customer text
    print("[selfcheck] _report OK")


if __name__ == "__main__":
    selfcheck()
