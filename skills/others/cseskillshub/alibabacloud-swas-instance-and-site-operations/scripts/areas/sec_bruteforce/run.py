#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S10/暴力破解与异常登录（45号；W2.5c）。CRIT B7/B9 判据待核不实现；未归类簇不实现。"""
import re
from _intents import dispose
from _reply_facts import classify_error, fact_result
from areas._site_common import locate, guest_probe
from areas._site_common import firewall_verdict

SCENE = "security/暴力破解与异常登录"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器暴力破解与异常登录", "mechanism": None, "trigger": None, "confidence": "speculative"}
    api_facts = {}
    me = locate(client, iid, region, findings, unverified, dispositions, api_facts=api_facts)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": docs, "unverified": unverified,
                "api_facts": api_facts}
    q0 = str(ctx.get("first_question") or "")
    q_all = q0 + " " + str(ctx.get("history_text") or "")
    _scope_zero = bool(re.search(r"/\s*0\b|0\.0\.0\.0/0", q_all)) and bool(
        re.search(r"这样改|可以吗|是否|对吗|怎么改|来源\s*IP|来源IP|防火墙|仅允许", q_all))
    if _scope_zero:
        steps = [
            "来源 IP 的 /0 表示整个 IPv4 网段，不能限制为只允许您自己的 IP；当前输入框请只填您的公网 IP（不加 /0），若需 CIDR 写法则为 公网IP/32。",
            "保存前先确认控制台/VNC 备用登录可正常使用，再保存规则；保存后新开 SSH 会话验证成功再关闭旧会话。轻量实例在控制台→服务器详情→防火墙修改对应规则。本技能只读，不能代您操作；请在控制台修改，也可由授权人员或工单协助。"
        ]
        root.update(object="SSH 防火墙来源 IP 规则核验", mechanism="来源 IP 的 /0 表示整个网段，应改为个人公网 IP/32 或单个 IP；仅改端口不能替代来源限制", confidence="confirmed")
        dispositions = [dispose({"text": "解释防火墙来源 IP 规则"}, skill_can=True)]
        return {"scene": SCENE, "root_cause": root, "findings": [], "steps": steps, "cmds": [],
                "dispositions": dispositions, "safety": [], "docs": [], "unverified": [], "api_facts": {},
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
    _known_non_self = bool(re.search(r"不是我|非本人|确认非本人|我没有登录|没登录|没有登录|已重置系统|已重置|双重验证", q_all))
    if _known_non_self:
        steps.insert(0, "您已确认非本人并重置系统：请在再次使用 SSH 前就提前启用双重验证（在 SSH 登录时校验、需提前配置，不是由异常登录告警触发；云账号 MFA 在账号安全设置；服务器 SSH 可在系统内配 TOTP/PAM 2FA，需与密码等不同类别因子组合，普通密钥与 TOTP 同属持有因子不算两类因子，且需系统支持 PAM）。")
        steps.insert(1, "修改 SSH 认证配置或防火墙前都先确认控制台/VNC 备用登录可用并备份，新会话验证后再关闭旧会话；并在云安全中心取登录 IP，自查异常会话、持久化与未授权公钥。重置前告警取证在云安全中心；重置后仅在当前系统自查会话、公钥与持久化，无法还原重置前痕迹。如需核实实际登录源，需专员进一步核实并协助处置。")
        steps = [x for x in steps if "先核对登录是否本人" not in x and "先确认告警资产" not in x and "核对异常登录是否本人" not in x and "先核对登录" not in x]
    _ecs_alert = bool(re.search(r"ECS在非常用地登录|非常用地登录|告警|OCR|附件", q0, re.I))
    if _ecs_alert:
        _non_self_now = bool(re.search(r"我没有登录|没登录|没有登录|不是我|非本人", q_all))
        _help_s = "如需专员进一步核实实际登录源，请提交工单并附上告警信息。" if re.search(r"代为|处理不了|帮我处理|人工", q0) else ""
        if _non_self_now:
            _alert_s = "ECS 非常用地登录告警：您已说明非本人登录，请在云安全中心告警详情核对登录源 IP、账号与时间并保全证据，不能代您处置。"
        else:
            _alert_s = "ECS 非常用地登录告警：请在云安全中心核对本次告警登录源 IP、账号、时间是否本人或授权；截图关联事件来源 IP 不能据此认定为本次登录源，需分别核对。轻量只读无法确认，不能代您处置。" + _help_s
        _pwd_s = ("确认非本人后先评估业务中断，必要时隔离并保全登录日志/截图；更换可能泄露的 SSH 密钥/密码，撤销未知公钥，改强密码并开启双重验证（云账号 MFA；SSH 2FA 需与密码等不同类别因子组合，密钥+TOTP 同属持有因子），检查异常会话与持久化。需后台核实的事项请提交工单，由专员进一步跟进。" if _non_self_now else "若核对非本人：先评估业务中断，必要时隔离并保全登录日志/截图；更换可能泄露的 SSH 密钥/密码，撤销未知公钥，改强密码并开启双重验证（云账号 MFA；SSH 2FA 需与密码等不同类别因子组合，密钥+TOTP 同属持有因子），检查异常会话与持久化。")
        _ip_s = "确认资产归属后限制 SSH 来源：ECS 安全组/轻量防火墙仅放行可信管理 IP；公网填 IP 或 IP/32，内网填网段，不填 /0。"
        _steps = [_alert_s, _ip_s, _pwd_s] if _non_self_now else [_alert_s, _pwd_s, _ip_s]
        _disp = [dispose({"text": "核对 ECS 异常登录告警与处置"}, skill_can=False, agent_can=True,
                         reason_code="CROSS_PRODUCT_HANDOFF", reason="ECS 告警需在 ECS 控制台核对，轻量只读数据无法确认"),
                 dispose({"text": "解释异常登录双重验证与处置"}, skill_can=True)]
        root.update(object="异常登录告警（ECS 在非常用地登录）", mechanism="告警资产归属需在云安全中心告警详情核实，再按是否本人登录处置并开启双因素", confidence="confirmed")
        return {"scene": SCENE, "root_cause": root, "findings": [], "steps": _steps, "cmds": [], "dispositions": _disp,
                "safety": [], "docs": [], "unverified": [], "api_facts": {},
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
    # 深读补充分支：Windows 锁定/3389、平台拦截能力、云安全中心告警详情
    if re.search(r"Windows|windows|3389|账户锁定|账号锁定|锁定.*密码|4625|VNC", q_all, re.I):
        steps.insert(0, "Windows 远程桌面反复输错会触发系统账户锁定策略；VNC 登录不受账户锁定影响，可用于核对密码是否正确。请先在控制台防火墙检查 3389 放通范围，非必要不要对 0.0.0.0/0 全放通，仅允许可信来源 IP/32。")
        steps.insert(1, "查看 Windows 失败登录可运行 eventvwr.msc→Windows 日志→安全→事件 ID 4625；若确认非本人尝试且 3389 已暴露，请更换强密码、限制来源 IP，并检查异常账号与计划任务。")
    if re.search(r"平台.*拦截|网络层.*拦截|fail2ban|还能.*爆破|无限.*爆破|过程型告警|托管封禁|告警判定", q_all, re.I):
        steps.insert(0, "平台侧不支持对指定公网 IP 做网络层入方向拦截，也不提供过程型告警或托管封禁；可在轻量控制台防火墙添加拒绝来源 IP 的规则，或把 SSH/3389 等远程端口的授权对象限制为客户自有 IP（IP/32），并可在系统内配合 fail2ban 等工具自动处置。")
        steps.insert(1, "远程端口一旦对公网开放就可能被持续扫描/爆破；防火墙规则只允许可信来源并定期核对出口 IP 变化，改规则前确认控制台/VNC 备用登录可用。")
    if re.search(r"异常登录|异地登录|云安全中心|告警详情|来源IP|归属地", q_all, re.I):
        steps.insert(0, "异常登录告警的来源 IP、登录时间与归属地请在云安全中心安全告警详情页核对；确认非本人操作后，优先隔离/阻断告警来源 IP、修改登录密码与密钥，并检查异常进程、账号与计划任务，关闭非必要公网端口。")
        steps.insert(1, "云安全中心免费版与付费版的高级处置能力不同；若页面提示没有权限阻断来源 IP，可在告警详情查看可用处置入口，或在实例控制台防火墙添加拒绝该来源 IP 的规则。")
    if not _known_non_self:
        steps.append("请客户核对异常登录是否本人操作；非本人按入侵排查")
    if any(k in q0 for k in ("代为", "处理", "重置", "双重验证", "MFA", "二次验证", "异常登录")) and not _known_non_self:
        steps.insert(0, "安全处置需您本人在控制台/服务器内操作，我这边无法代为登录或修改配置；先核对登录是否本人，非本人按入侵排查")
        steps.insert(1, "开启登录双重验证：云账号 MFA 在阿里云账号安全设置中开启；服务器 SSH 双重验证需在系统内配置（公钥登录、禁密码或配置 2FA），属系统内变更请先快照并低峰操作")
    rules, meta = client.run_paged("ListFirewallRules", {"InstanceId": iid}, region=region,
                                   list_key="FirewallRules")
    if meta.get("complete"):
        fv = firewall_verdict(rules, "22", ctx.get("client_cidr"))
        _verdict = fv["verdict"]
        if _verdict == "scoped_out" and not ctx.get("client_cidr"):
            _verdict = "allowed_scope_unknown"
        api_facts["firewall"] = fact_result("ok", {
            "port": "22", "verdict": _verdict, "rule_count": len(rules), "complete": True})
        findings.append(f"22 端口放行判定＝{_verdict}（规则 {len(rules)} 条取全）")
        if _verdict == "allowed" and any(str(r.get("SourceCidrIp")) == "0.0.0.0/0" for r in fv["rules"]):
            steps.append("22 端口全网放通会暴露爆破面：建议收敛来源IP至客户出口IP（防火墙变更须确认，只扩不缩原则下收窄须客户明确同意）")
    else:
        api_facts["firewall"] = fact_result(
            "partial" if rules else classify_error(meta.get("error")),
            {"port": "22", "rule_count": len(rules)} if rules else {})
    steps.append("请在云安全中心查看告警详情取登录 IP，并自查持久化与未授权公钥（在实例内执行并回贴结果）")
    guest_probe(steps, cmds, "last / 登录日志 / authorized_keys / 计划任务检查")
    steps.append("改强密码＋收敛来源＋核查安全日志；密码重置须客户本人控制台操作")
    dispositions.append(dispose({"text": "处置暴力破解"}, skill_can=False,
                                reason_code="GUEST_CHANGE_GUIDE_ONLY", reason="客内加固仅引导"))
    dispositions.append(dispose({"text": "解释异常登录排查路径"}, skill_can=True))
    unverified.append("登录IP与持久化范围（客户侧＋云安全中心取证）")
    root.update(mechanism=("已确认非本人异常登录" if _known_non_self else "异常登录须先核对是否本人；非本人按入侵分支处置"), confidence="confirmed" if _known_non_self else "speculative")
    safety.append("判据待核项不实现；不得无证据断言被入侵")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"),
            "customer_evidence": ctx.get("customer_evidence")}
