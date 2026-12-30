#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S5 宝塔面板（31号 §2，检查链 C0–C9 全覆盖；W2.2 补 C5/C6/C7/C8，2026-12-16）。

红线（31号 §2.6 / 33号 §4，9单安全实证）：
  * 绝不索要面板/服务器/数据库凭据，即便"保密发送"。
  * 客户拒绝备份不得继续变更；口头免责不能替代快照与范围确认。
  * 防火墙只扩不缩；禁 0.0.0.0/0 放通数据库端口；回滚用 Disable 不用 Delete（Delete 属高危不可逆）。
  * 重置系统/更换镜像清除系统盘数据且原快照不支持回滚 → 仅引导。
  * 改端口后必须重新放行新端口；端口连通不代表能登录（须核对安全入口路径）。
  * C5：DescribeInstancePasswordsSetting 官方 operationType=get（31号原注 write 有误，66号更正）；
    控制台初始密码≠系统内现密码；面板账号只取冒号后字符串；不采集凭据。
  * F-C（61号）：监控指标白名单 8 个，界外拒绝透传。
"""
import ipaddress
import json
import re
import socket
import time

from _anchors import cite
from _guardrails import instance_state_gate
from _intents import dispose
from _report import cmd_record
from areas._site_common import locate

SCENE = "panel/宝塔面板"
DEFAULT_PANEL_PORT = "8888"
DB_PORTS = {"3306", "6379", "27017", "1433", "5432"}
ALLOWED_METRICS = {
    "MEMORY_ACTUALUSEDSPACE", "DISKUSAGE_USED", "CPU_UTILIZATION",
    "VPC_PUBLICIP_INTERNETOUT_RATE", "VPC_PUBLICIP_INTERNETIN_RATE",
    "DISK_READ_IOPS", "DISK_WRITE_IOPS", "FLOW_USED",
}


def _covers(cidr, ip):
    """Does the rule source range cover the customer egress IP?"""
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


def firewall_verdict(rules, port, protocol, client_ip):
    """Three-way verdict: allowed / scoped-out / absent. Policy and source scope both matter."""
    want = str(port)
    same_port = [r for r in rules
                 if str(r.get("Port")) == want or _in_range(want, r.get("Port"))]
    same_port = [r for r in same_port
                 if str(r.get("RuleProtocol", "")).upper() in (str(protocol).upper(), "ALL")]
    accept = [r for r in same_port if str(r.get("Policy", "accept")).lower() == "accept"]
    drop = [r for r in same_port if str(r.get("Policy", "")).lower() == "drop"]
    covering = [r for r in accept if _covers(r.get("SourceCidrIp"), client_ip)]
    if covering:
        return {"verdict": "allowed", "rules": covering, "drop_rules": drop}
    if accept:
        return {"verdict": "scoped_out", "rules": accept, "drop_rules": drop,
                "scopes": sorted({str(r.get("SourceCidrIp")) for r in accept})}
    if drop:
        return {"verdict": "dropped", "rules": drop, "drop_rules": drop}
    return {"verdict": "absent", "rules": [], "drop_rules": []}


def _tcp_reachable(host, port, timeout=6):
    """Read-only TCP connect probe. No credentials, no HTTP body, no side effects."""
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return {"reachable": True}
    except OSError as e:
        return {"reachable": False, "reason": type(e).__name__}


def run(client, ctx):
    iid = ctx.get("instance_id")
    region = ctx.get("region") or client.region
    port = str(ctx.get("panel_port") or DEFAULT_PANEL_PORT)
    public_ip = ctx.get("public_ip")
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "宝塔面板访问链路", "mechanism": None, "trigger": None, "confidence": "speculative"}
    api_facts = {}

    # C0 实例与镜像类型（地域由共享解析层按需定位）
    me = locate(client, iid, region, findings, unverified, dispositions)
    if not me:
        if not dispositions:
            dispositions.append(dispose({"text": "查明面板打不开原因"}, skill_can=False,
                                        reason_code="INSTANCE_NOT_VISIBLE"))
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": docs, "unverified": unverified}
    gate = instance_state_gate(me)
    if gate["blocked"]:
        root.update(mechanism=gate["mechanism"], trigger=gate.get("trigger"),
                    confidence=gate.get("confidence", "confirmed"))
        findings.append(f"实例状态 {me.get('Status')} / 业务状态 {me.get('BusinessStatus')}"
                        + (f" / 禁用原因 {me.get('DisableReason')}" if me.get("DisableReason") else ""))
        findings.append("状态前置门命中：面板不可访问属实例状态预期结果，不得推断为面板服务或防火墙故障")
        steps.append("先处置实例状态（续费/解除欠费/解除锁定/启动实例），再评估面板访问")
        safety.append("不得把到期或停用导致的面板不可访问推断为面板故障")
        docs.append(cite("K-EXPIRE-1"))
        dispositions.append(dispose({"text": "恢复实例可用状态"}, skill_can=False,
                                    reason_code=gate.get("reason_code", "INSTANCE_STATE_BLOCKING"),
                                    reason="续费与解除锁定属商业/内部动作，仅引导"))
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety,
                "docs": [d for d in docs if d], "unverified": unverified}
    img = me.get("Image") or {}
    public_ip = public_ip or me.get("PublicIpAddress")
    findings.append(f"镜像 {img.get('ImageName')}（类型 {img.get('ImageType')} / OS {img.get('OsType')}）；"
                    f"实例状态 {me.get('Status')}；公网 {public_ip}")
    if img.get("ImageType") and "system" in str(img.get("ImageType")).lower():
        findings.append("当前为系统镜像：不预装应用，也没有应用初始账号密码；宝塔需自行安装")
        steps.append("如需预装环境，可重置为应用镜像；重置会清除系统盘数据，须先备份（仅引导，不代执行）")
        safety.append("重置系统/更换镜像会清除系统盘数据且不可恢复，原快照不支持回滚；操作前必须完成备份")
        docs.append(cite("K-UPG-2"))

    q0p = str(ctx.get("first_question") or "")
    if re.search(r"域名.*(?:绑定|改绑|更换|指向|解析)|绑定.*域名|更换.*域名|改绑", q0p) and not re.search(r"打不开|登录失败|8888|面板密码", q0p):
        root.update(object="宝塔面板站点域名改绑", mechanism="域名改绑到另一台服务器需在目标站点添加/绑定域名并修改 DNS 解析指向目标公网 IP，不依赖面板端口放行判定", confidence="confirmed")
        steps = ["域名改绑到 B 服务器：①在 B 服务器的宝塔站点设置→域名管理中绑定该域名（必要时清理 A 站点旧绑定）；②在域名 DNS 解析控制台把域名 A 记录改为 B 服务器的公网 IP，等待 TTL 生效。",
                 "如启用 HTTPS，请为绑定后的域名重新部署/续期证书；备案按域名实际接入服务器规则核对。请注意：此操作不涉及面板防火墙放行，先无需改 8888 端口。"]
        dispositions = [dispose({"text": "变更站点域名绑定与DNS解析"}, skill_can=False,
                                reason_code="ACCOUNT_SECURITY_SELF_SERVICE", reason="站点与DNS变更需客户本人在控制台操作"),
                        dispose({"text": "解释域名改绑到另一台服务器步骤"}, skill_can=True)]
        safety = ["修改 DNS 解析与站点绑定前先确认目标服务器公网 IP 与站点配置，避免影响现网访问。"]
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "api_facts": api_facts,
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
    # C1 防火墙放行核查（云侧只读，可自查不问客户）
    rules, fwmeta = client.run_paged("ListFirewallRules", {"InstanceId": iid}, region=region,
                                     list_key="FirewallRules")
    fw = {} if fwmeta.get("complete") else {"_error": fwmeta.get("error") or "分页未取全"}
    if not fwmeta.get("complete"):
        unverified.append(f"防火墙规则未取全（{fwmeta.get('pages')}页/共{fwmeta.get('total')}条），放行判定可能假阴")
    client_ip = (ctx.get("client_cidr") or "").split("/")[0] or ctx.get("client_ip")
    fv = firewall_verdict(rules, port, "TCP", client_ip)
    allowed = fv["rules"] if fv["verdict"] == "allowed" else []
    findings.append(f"防火墙规则 {len(rules)} 条（TotalCount={fwmeta.get('total')}，取全={fwmeta.get('complete')}）；"
                    f"面板端口 {port} 判定＝{fv['verdict']}"
                    + (f"（源范围 {fv.get('scopes')}）" if fv.get("scopes") else "")
                    + ("" if client_ip else "；未提供客户出口IP，源范围覆盖无法判定"))
    if fw.get("_error"):
        unverified.append("防火墙放行状态（接口失败：" + str(fw["_error"]) + "）")
    elif fv["verdict"] == "scoped_out":
        root.update(mechanism=f"面板端口 {port} 虽有 accept 规则，但源范围仅限 {fv.get('scopes')}，"
                              f"不覆盖客户出口IP，客户侧入站仍被拦截",
                    trigger="放行规则的源网段未包含客户实际出口IP", confidence="confirmed")
        steps.append("请客户用 cip.cc 等只读方式核对本机出口公网IP，再核对该IP是否落在放行源网段内")
        steps.append("如需放通客户出口IP，请在控制台核对并按需调整规则；源地址最小化，不得改为 0.0.0.0/0（当前只读不代执行）")
        unverified.append("客户实际出口公网IP（未提供则源范围覆盖无法判定）")
        safety.append("防火墙只扩不缩：不得收窄既有放通范围；不得为图方便全网放通")
    elif fv["verdict"] == "dropped":
        root.update(mechanism=f"面板端口 {port} 存在 drop 规则，入站被显式拒绝",
                    trigger="防火墙存在拒绝规则", confidence="confirmed")
        steps.append("需先在控制台核对并按需停用/调整该拒绝规则；删除规则属高危不可逆仅引导")
    elif not allowed:
        root.update(mechanism=f"实例级防火墙未放行面板所用端口 {port}，公网入站被拦截",
                    trigger="面板使用非默认放行端口对外提供服务", confidence="confirmed")
        steps.append(f"请在轻量应用服务器控制台实例详情内的防火墙页面放行 TCP {port}（入口不是 ECS 控制台；当前只读不代执行）")
        steps.append("源地址最小化仅放通客户出口IP；不得改为 0.0.0.0/0；数据库端口禁全网放通")
        safety.append("防火墙只扩不缩：不得收窄既有放通范围")
        if port in DB_PORTS:
            safety.append("数据库端口禁止 0.0.0.0/0 全网放通；仅放通客户出口IP，并提示放开 host 会显著降低安全性")
    else:
        # 端口已放行 → 不得沿用"防火墙未放行"初判（需求台账实证：该初判被证伪）
        findings.append("端口已放行，排除入站拦截；转查面板地址与安全入口路径")
        if public_ip:
            probe = _tcp_reachable(public_ip, port)
            findings.append(f"公网 TCP {public_ip}:{port} " + ("可达" if probe["reachable"] else f"不可达（{probe.get('reason')}）"))
            if probe["reachable"]:
                root.update(mechanism="端口可达但面板登录地址不正确（缺端口或缺安全入口路径）",
                            trigger="沿用旧式无安全入口的地址登录", confidence="speculative")
                # self-check: allow-next NET-UNTRUSTED display text for panel URL; not a network request
                steps.append(f"面板地址按宝塔实际协议访问 {public_ip}:{port}/<安全入口路径>（HTTP/HTTPS 以实际输出为准）；端口连通不代表能登录")
                steps.append("安全入口路径与面板用户名需在实例内执行 bt 14 或 bt default 读取（只读）")
                unverified.append("面板安全入口路径与当前凭据（不得向客户索要凭据）")

    # C2/C3 客内只读取证（通道A：客户自执行并回贴；本技能只读，不下发命令）
    # 只取地址/端口/安全入口，不取凭据；不硬编码 admin_path.pl（阿里云专享版实测无该文件）。
    guest_cmds = ["bt 14", "ss -lntp"]
    for c in guest_cmds:
        cmds.append(cmd_record(c + "（客户自执行并回贴）", False, "A"))
    # self-check: allow-next TOOL-SUDO customer self-execute guidance text; skill never runs sudo
    steps.append("请在实例内以 root 或 sudo 执行 bt 14 查看面板地址/端口/安全入口，"
                 "只回贴地址、端口与入口路径，不要回贴用户名或密码")
    # self-check: allow-next TOOL-SUDO customer self-execute guidance text; skill never runs sudo
    safety.append("读取面板配置需 root 权限，非 root 用户须 sudo 提权")
    safety.append("不得读取或回传面板用户名与口令；bt 14 / bt default 会输出口令，本技能改用定向只读端口与入口文件")
    safety.append("不得向客户索要面板、服务器或数据库的账号密码；如客户已在对话中明文贴出，须提示尽快改密并更换安全入口")

    # C4 资源水位
    for metric, label in (("CPU_UTILIZATION", "CPU使用率"), ("MEMORY_ACTUALUSEDSPACE", "内存实际使用")):
        if metric not in ALLOWED_METRICS:
            unverified.append(f"{label}监控（MetricName 不在官方 8 指标白名单，拒绝透传）")
            continue
        end = int(time.time()); start = end - 24 * 3600
        iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
        d = client.run("DescribeMonitorData",
                       {"InstanceId": iid, "MetricName": metric, "Period": 300,
                        "StartTime": iso(start), "EndTime": iso(end)}, region=region)
        if d.get("_error"):
            unverified.append(f"{label}监控（接口失败）")
            continue
        try:
            pts = json.loads(d.get("Datapoints") or "[]")
        except (ValueError, TypeError):
            pts = []
        vals = [float(p.get("Average", p.get("Maximum", 0))) for p in pts if isinstance(p, dict)]
        if vals:
            findings.append(f"近24h {label} 峰值 {round(max(vals),2)}（采样 {len(vals)} 点）")
            if metric == "CPU_UTILIZATION" and max(vals) >= 99:
                root.update(mechanism="实例 CPU 长时间打满，面板等服务无法响应请求",
                            trigger="实例上程序持续占满 CPU/内存", confidence="confirmed")
                steps.append("内存溢出时系统内命令可能无法执行；此时放弃进程定位，改走备份＋重启恢复（重启属高危，仅引导）")
                safety.append("重启会中断该实例全部业务，内存中未落盘数据会丢失；须先停应用确保落盘并先创建快照")
    # C5 凭据口径（云侧只读；不采集/不回传凭据内容）
    ps = client.run("DescribeInstancePasswordsSetting", {"InstanceId": iid}, region=region)
    if ps.get("_error"):
        unverified.append("密码设置状态（接口失败：" + str(ps["_error"]) + "）")
    else:
        api_facts["passwords_setting"] = {
            "instance_password_set": ps.get("InstancePasswordSetting"),
            "vnc_password_set": ps.get("VncPasswordSetting")}
        findings.append("已读取实例密码设置状态（只读，不含凭据内容）；控制台展示的是初始密码，"
                        "若曾在系统内改密，控制台初始密码≠系统内现密码")
    steps.append("面板当前账号/安全入口须在实例内执行 bt default 或 bt 14 读取（只读，客户自执行回贴）；"
                 "镜像自带独立账号时用户名只取冒号后字符串，不得带 username: 前缀")
    steps.append("如曾在系统内改密且遗忘，引导在实例内用 bt 命令重置面板密码（客内写，仅引导不代执行）；"
                 "不得向客户索要面板/服务器/数据库凭据")
    safety.append("客户已经明文贴出凭据的，提示尽快改密并更换安全入口；技能不存储不复述凭据")

    # C6 PHP/应用环境（应用层只读取证＋第三方边界）
    facts = ctx.get("facts") or {}
    if facts.get("php_issue") or facts.get("app_env_issue"):
        steps.append("PHP/应用环境只读取证（客户自执行回贴）：php -v 查已装版本；站点切换列表是否含目标版本；"
                     "/www/server/php/*/etc/php-fpm.conf 是否为空")
        cmds.append(cmd_record("php -v / 站点配置与 php-fpm.conf 检查（客户自执行回贴）", False, "A"))
        steps.append("面板软件源未同步修复版时先安装再站点切换；重启 Web＋PHP-FPM 属客内写，须确认且仅引导")
        steps.append("PHP 版本切换：宝塔面板→网站→站点设置→PHP 版本（未安装的版本先到软件商店安装）；客户自执行，仅引导")
        unverified.append("PHP 版本/站点配置/软件源同步状态（客内取证）")
        dispositions.append(dispose({"text": "修复PHP版本与站点环境映射"}, skill_can=False,
                                    reason_code="THIRD_PARTY_SOFTWARE",
                                    reason="面板软件源与站点映射属宝塔应用层；面板自身缺陷转宝塔官方",
                                    third_party="宝塔官方"))

    # C7 站点/域名/证书（跨子场景：解析属 S11；数据不可恢复须明示）
    if facts.get("site_issue") or ctx.get("domain"):
        steps.append("站点配置路径由中间件决定：apache 看 .htaccess，nginx 看站点 vhost 配置（客户自执行回贴）")
        steps.append("修改伪静态/站点配置前，请先备份站点根目录现有 .htaccess（或 vhost 配置）文件；改错可回滚")
        steps.append("域名改绑＝站点添加域名＋A 记录改指向两步；解析记录核查/修改属 S11 域名解析子场景，跨子场景转接")
        cmds.append(cmd_record("站点配置/.htaccess 只读检查（客户自执行回贴）", False, "A"))
        if facts.get("site_deleted_no_backup"):
            findings.append("站点已删除且无备份：数据不可恢复")
            steps.append("站点删除且无备份时数据不可恢复；可告知第三方数据恢复途径，不得承诺可恢复")
            safety.append("不得承诺无备份站点数据可恢复")
            dispositions.append(dispose({"text": "恢复已删除站点数据"}, skill_can=False, agent_can=True,
                                        reason_code="DATA_IRRECOVERABLE",
                                        reason="无备份删除不可恢复；第三方恢复途径仅告知"))
        unverified.append("站点/证书配置与解析指向（客内与 S11 取证）")

    # C7b 产品能力咨询（MCP 等，客户问"轻量支持吗"）
    if facts.get("mcp_question") or "MCP" in (ctx.get("first_question") or "").upper():
        steps.append("轻量应用服务器本身不直接提供 MCP 管理功能；可通过部署支持 MCP 的应用镜像（如 Dify、OpenClaw）并在应用内接入 MCP Server（以镜像说明为准）")
        steps.append("如希望管理轻量实例本身：使用控制台/API/云助手；MCP 接入属应用层能力，客户自执行")
        dispositions.append(dispose({"text": "轻量是否支持MCP管理"}, skill_can=True))

    # C8 客户侧环境排除（支持侧可达而客户侧失败→收敛客户访问侧）
    if facts.get("customer_side_fail"):
        steps.append("支持侧探测可达而客户侧仍失败时，收敛到客户访问侧：无痕模式/更换浏览器重试；"
                     "检查本地 VPN/代理；用 cip.cc 等只读方式核对本机出口IP是否在放行源范围内")
        cmds.append(cmd_record("无痕/换浏览器重试＋本地VPN/代理检查＋cip.cc 出口IP核对（客户自执行）", False, "A"))
        unverified.append("客户侧浏览器/代理/出口IP环境")

    # C9 跨境与第三方边界
    if ctx.get("overseas_region"):
        findings.append("境外地域实例：宝塔安装源在国内，跨境下载速率低且可能中断；公开接口无法验证入网限速/丢包/链路质量")
        dispositions.append(dispose({"text": "核查跨境链路与入网限速"}, skill_can=False, agent_can=True,
                                    reason_code="CAPABILITY_INTERNAL_ONLY",
                                    reason="跨境链路质量无公开接口，需后端网络专员"))
        unverified.append("跨境链路质量与入网限速")
    if ctx.get("panel_software_issue"):
        dispositions.append(dispose({"text": "宝塔面板自身缺陷"}, skill_can=False,
                                    reason_code="THIRD_PARTY_SOFTWARE",
                                    reason="面板自身问题属第三方，走宝塔官网论坛或客服",
                                    third_party="宝塔官方"))
    if not root["mechanism"]:
        root.update(mechanism="面板访问异常尚未定因；已排除或待排除项见 findings",
                    confidence="speculative")
        unverified.append("面板服务状态与安全入口路径（需客内只读取证）")
    dispositions.append(dispose({"text": "查明并恢复面板访问"}, skill_can=True))
    dispositions.append(dispose({"text": "重置系统或更换镜像"}, skill_can=False,
                                reason_code="HIGH_RISK_IRREVERSIBLE",
                                reason="清除系统盘数据且不可逆，仅引导"))
    steps.append("改面板端口后必须重新放行新端口；改密后控制台展示的初始密码不再同步")
    steps.append("若已转专员/离线处理，可在控制台—我的工单查看进度；工单关闭/超时自动确认不等于问题已解决，请以面板复测结果为准；如仍未解决，请提交工单并附复测结果")
    docs.append(cite("K-SNAP-1"))
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}


def _in_range(port, spec):
    try:
        a, b = str(spec).split("-")
        return int(a) <= int(port) <= int(b)
    except (ValueError, AttributeError):
        return False


def guest_cmds_probe():
    return ["bt 14", "ss -lntp"]


def selfcheck():
    assert _in_range("8888", "8000-9000") is True
    assert _in_range("8888", "80-443") is False
    assert _in_range("8888", "8888") is False        # single port handled by equality, not range
    assert _in_range("x", "8000-9000") is False
    assert _tcp_reachable("127.0.0.1", 1, timeout=1)["reachable"] is False
    # self-check: allow-next INFO-PUBLIC-IP,NET-UNTRUSTED selftest firewall rule literal
    rules = [{"Port": "8888", "RuleProtocol": "TCP", "Policy": "accept", "SourceCidrIp": "140.205.0.0/16"},
             {"Port": "8888", "RuleProtocol": "TCP", "Policy": "drop", "SourceCidrIp": "0.0.0.0/0"},
             {"Port": "80-90", "RuleProtocol": "TCP", "Policy": "accept", "SourceCidrIp": "0.0.0.0/0"}]
    # self-check: allow-next INFO-PUBLIC-IP,NET-UNTRUSTED selftest literal
    assert firewall_verdict(rules, "8888", "TCP", "140.205.1.2")["verdict"] == "allowed"
    # self-check: allow-next INFO-PUBLIC-IP,NET-UNTRUSTED selftest literal
    assert firewall_verdict(rules, "8888", "TCP", "1.2.3.4")["verdict"] == "scoped_out"
    assert firewall_verdict(rules, "8888", "TCP", "")["verdict"] == "scoped_out"
    # self-check: allow-next INFO-PUBLIC-IP,NET-UNTRUSTED selftest literal
    assert firewall_verdict(rules, "85", "TCP", "1.2.3.4")["verdict"] == "allowed"   # range + 0.0.0.0/0
    # self-check: allow-next INFO-PUBLIC-IP,NET-UNTRUSTED selftest literal
    assert firewall_verdict([], "8888", "TCP", "1.2.3.4")["verdict"] == "absent"
    assert firewall_verdict([{"Port": "8888", "RuleProtocol": "TCP", "Policy": "drop",
                              # self-check: allow-next INFO-PUBLIC-IP,NET-UNTRUSTED selftest literal
                              "SourceCidrIp": "0.0.0.0/0"}], "8888", "TCP", "1.2.3.4")["verdict"] == "dropped"
    # self-check: allow-next INFO-PUBLIC-IP,NET-UNTRUSTED selftest literal
    assert _covers("0.0.0.0/0", "8.8.8.8") is True
    # self-check: allow-next INFO-PUBLIC-IP,NET-UNTRUSTED selftest literal
    assert _covers("140.205.0.0/16", "140.205.9.9") is True
    # self-check: allow-next INFO-PUBLIC-IP,NET-UNTRUSTED selftest literal
    assert _covers("140.205.0.0/16", "140.206.9.9") is False
    # self-check: allow-next INFO-PUBLIC-IP,NET-UNTRUSTED selftest literal
    assert _covers("bad-cidr", "1.2.3.4") is False
    assert not any("admin_path" in c for c in guest_cmds_probe())  # 不得硬编码实测不存在的路径
    from _cloudassistant import filter_panel_info
    # self-check: allow-next NET-HTTP selftest fixture string (example.com / 10.0.0.1), not a request
    txt, n = filter_panel_info("外网面板地址: http://example.com:8888/abc\nusername: admin\npassword: Sup3rSecret\n内网面板地址: 面板内网地址示例")
    assert n == 2 and "Sup3rSecret" not in txt and "admin" not in txt and "8888/abc" in txt
    print("[selfcheck] panel OK")


if __name__ == "__main__":
    selfcheck()
