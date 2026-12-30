#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S3/公网IP与网络属性（38号 B1–B10；W2.4c）。F2-A：B3/B4 知识步不配接口。"""
import re
from _anchors import cite
from _intents import dispose
from areas._perf_common import locate_instance, internal_gap
from _reply_facts import fact_result, instance_fact
from areas import _route_evidence as RE

SCENE = "bandwidth/公网IP与网络属性"


def run(client, ctx):
    iid = ctx.get("instance_id")
    region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器公网IP与地域网络属性", "mechanism": None, "trigger": None,
            "confidence": "confirmed"}
    api_facts = {}
    me, _ = locate_instance(client, iid, region, findings, unverified, dispositions, api_facts=api_facts)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety, "docs": docs,
                "unverified": unverified, "api_facts": api_facts}
    api_facts["instance"] = instance_fact(me, extras=("public_ip",))
    findings.append(f"实例公网IP {me.get('PublicIpAddress')} / 内网 {me.get('InnerIpAddress')} / 地域 {me.get('RegionId')}")
    q0 = str(ctx.get("first_question") or "")
    q_all = q0 + " " + str(ctx.get("history_text") or "")
    _route_ev = RE.extract_route_evidence(q0)
    if not _route_ev.get("has_trace"):
        _route_ev = RE.extract_route_evidence(q_all)
    if _route_ev.get("has_trace"):
        _facts = {}
        if _route_ev.get("ocr"):
            _s1 = "已看到路由截图（OCR）：多跳 Request timed out 是路径线索；中间跳不回包也可能是限速/过滤，不能据此判断目标端口可达；OCR 列错位，无法可靠对应跳点与 IP。"
        else:
            _s1 = "已看到路由追踪结果：多跳 Request timed out 是路径线索；中间跳不回包也可能是限速/过滤，不能据此判断目标端口可达。"
        _s2 = "本技能不联网查询跳点归属，不能判断运营商或国际出口；如需核对可查公开IP注册信息或由专员核实。请贴原始 tracetcp/tracert 文本，用不同运营商/境外节点对 80/8080 做同端口对照并同步实例 tcpdump。需专员进一步核实。"
        steps = [_s1, _s2]
        dispositions = [dispose({"text": "核查公网路径超时与跳点归属"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_NO_PUBLIC_API", reason="公网链路与平台侧入口需专员核实"),
                        dispose({"text": "解释路由截图与跳点归属线索"}, skill_can=True)]
        root.update(object="路由追踪与跳点归属",
                    mechanism="跳点超时不能证明端口可达；归属仅公开线索，不硬判跨境/平台故障",
                    trigger="tracetcp/路由截图")
        safety = []
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "api_facts": _facts, "success_claim": ctx.get("success_claim"),
                "customer_evidence": ctx.get("customer_evidence")}
    if re.search(r"\.pcapng?\b|pcapng|pcap\s*分析|抓包分析", q_all, re.I):
        steps = [
            "本技能不直接解析二进制 pcap/pcapng；请提供实际 .pcap/.pcapng 文件路径，并使用线上抓包分析工具 alibabacloud-pcap-analyzer 做本地只读分析（基于 scapy，不联网、不上传文件）。",
            "该工具可分析 TCP 吞吐/窗口/RTT/重传、FIN/RST、失败握手、IPsec/IKE、MTU/大包、DNS、TLS 握手、ICMP、零窗口等；加密应用负载不可见，准确握手/RTT 需包含 SYN/SYN-ACK，大文件先用 --src/--dst/--port 缩小范围。",
            "如您只有 tcpdump 文本或路由截图，请直接粘贴文本/截图继续核对端口、时间点与握手情况。",
        ]
        dispositions = [dispose({"text": "解析 pcap 抓包文件"}, skill_can=False, agent_can=True,
                                reason_code="OUT_OF_DOMAIN", reason="二进制抓包文件交由线上 pcap 分析工具/专员处理"),
                        dispose({"text": "解释 pcap 分析工具能力与输入要求"}, skill_can=True)]
        root.update(object="pcap 抓包文件分析能力边界",
                    mechanism="二进制 pcap/pcapng 交由线上抓包分析工具本地只读分析；本技能只处理文本/OCR 证据",
                    trigger="pcap 抓包分析")
        safety = ["不得声称已解析未提供的 pcap 文件；请勿上传包含敏感信息的抓包文件。"]
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "api_facts": {}, "success_claim": ctx.get("success_claim"),
                "customer_evidence": ctx.get("customer_evidence")}
    _web_ctx = bool(re.search(r"80|8080|443|http|nginx|网页|网站|浏览器|手机.*打不开|手机还是打不开", q_all, re.I))
    if _web_ctx and re.search(r"ERR_CONNECTION|TIMED_OUT|timed\s*out|超时|打不开|手机.*打开|访问.*失败|无法访问|路由", q_all, re.I):
        _post_route = bool(re.search(r"还是打不开|路由|Request timed|中间跳", q0, re.I)) and not bool(
            re.search(r"curl|ss 确认|ERR_CONNECTION", q0, re.I))
        _already_checked = bool(re.search(r"ss\s*确认|已放行|已添加.*防火墙|已启用|curl.*返回\s*200", q_all, re.I))
        if _post_route:
            steps = ["已有手机/电脑多网络超时，本轮不再换网络重测；中间跳超时不证明跨境链路或入口故障。",
                     "请回传上一轮 80/8080 探测与实例内同步抓包结果（如 tcpdump -ni any 'tcp port 80 or tcp port 8080'）。需把入站 SYN 与本次探测的源 IP、时间、目标端口对应，仅同端口其他流量不算；抓到 SYN 也不能排除后续入站丢包，需结合握手与 Nginx 日志。抓不到不能排除客户端/中间链路，也不直接等于入口/防火墙故障。请补充探测时间、来源网络与目标端口。需专员进一步核实，请提交工单。"]
        elif _already_checked:
            steps = ["您已确认本机 curl 返回 200、Nginx 监听 80/8080 且防火墙规则已启用，本轮不再重复监听与防火墙自查。",
                     "请公网侧分别测 80 与 8080：用 curl 访问 公网IP:80 与 公网IP:8080（HTTP 测试命令前补 http:// 前缀；PowerShell 用 Test-NetConnection 公网IP -Port 80 与 -Port 8080 两条命令），记录超时或拒绝；实例内同步执行 tcpdump -ni any 'tcp port 80 or tcp port 8080' 观察是否收到请求，以区分公网入口、实例侧与回程。公网入口与云防火墙规则实际生效状态需专员进一步核实。"]
        else:
            steps = ["先确认排查的是 Web 端口而非 SSH：请在本地/手机流量分别测试 HTTP 80/8080（如用 curl 访问 公网IP:8080，命令前补 http:// 前缀；或 nc -vz 公网IP 8080），保留连接超时还是拒绝的结果。",
                     "核对控制台防火墙：确认 80/8080/443 规则已启用、来源范围正确且无其他规则拦截；实例内执行 ss -lntp 确认 Nginx 监听地址不是仅 127.0.0.1。",
                     "若实例内 curl 本机返回 200、公网/手机仍超时，说明请求未到达实例；请用多网络/多节点对照并提交工单由专员核实底层网络/链路，勿将超时直接归因为第三方或平台封禁。"]
        dispositions = [dispose({"text": "核查 Web 端口公网访问超时"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_NO_PUBLIC_API", reason="公网链路与平台侧拦截需专员核实"),
                        dispose({"text": "解释 Web 端口排查步骤"}, skill_can=True)]
        root.update(object="轻量应用服务器公网访问与 Web 端口可达性", mechanism="需区分客户端探测与平台侧入口/防火墙核查", trigger="客户 Web 访问超时")
        safety = ["请勿把未证实的超时直接归因为第三方或平台封禁。"]
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "api_facts": {}, "success_claim": ctx.get("success_claim"),
                "customer_evidence": ctx.get("customer_evidence")}
    _symptom_re = re.compile(r"端口|超时|打不开|访问不通|连不上|手机.*超时|路由|登录不上|上不去|不通|无法访问|不可达|ssh.*(?:失败|不上|不通)", re.I)
    if re.search(r"端口|超时|打不开|访问不通|连不上|手机.*超时|路由|登录不上|上不去|不通|无法访问|不可达|ssh.*(?:失败|不上|不通)", q_all, re.I) and not re.search(r"更换.*IP|换.*IP|公网IP.*属性|IP.*在哪", q0):
        _reg = str(me.get("RegionId") or region or "")
        _region_zh = "中国香港" if ("hk" in _reg.lower() or "hongkong" in _reg.lower()) else (_reg or "当前地域")
        _follow = not _symptom_re.search(q0)
        if _follow and re.search(r"[0-9a-fA-F]{32}|资源|ID|id", q0):
            steps = ["已收到资源ID，实例状态 %s、地域%s。请分别从中国大陆与境外节点执行 nc -vz <公网IP> 22：①仅中国大陆不通、境外可通→多为跨境链路/运营商侧，保留多节点结果与路由截图；②各节点均不通→核对控制台防火墙是否放行22及实例内 sshd/系统防火墙；③端口通但 SSH 报错→回贴 ssh -v 报错排查凭据/权限。" % (
                me.get("Status") or "Running", _region_zh),
                     "请回贴各节点探测结果（通/不通）与 SSH 报错；仍异常可进一步核实公网链路或提交工单。"]
        else:
            steps = ["先区分公网不可达与 SSH 故障：在手机流量/另一宽带的电脑执行 nc -vz <公网IP> 22 或 telnet <公网IP> 22（ping 不能验证端口），并核对控制台防火墙是否放行 22、实例内 sshd 与系统防火墙。",
                     "结合地域（%s）对比中国大陆与境外节点结果：仅大陆不通多为跨境链路；各节点均不通查防火墙/sshd；端口通但 SSH 报错回贴报错（密码/密钥/权限）；多节点均不通可提供探测结果与路由截图进一步核实。" % _region_zh]
        dispositions = [dispose({"text": "核查公网访问超时与端口可达性"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_NO_PUBLIC_API", reason="公网链路与平台侧拦截需专员核实"),
                        dispose({"text": "解释公网IP只读数据的边界与排查步骤"}, skill_can=True)]
        root.update(object="轻量应用服务器公网访问与端口可达性", mechanism="需先区分公网不可达与 SSH/服务故障：按地域与多节点探测结果分层定位", trigger="客户 SSH 登录失败/公网访问不通")
        safety = ["请勿把未证实的超时直接归因为第三方或平台封禁。"]
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "api_facts": api_facts,
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
    steps.append("公网IP不支持更换，到期后不支持保留（官方口径）")
    docs.append(cite("K-IP-1"))
    steps.append("地域不支持直接修改；如需换地域/换IP：退订重购（数据备份前置＋每产品每自然年一台全额额度＋"
                 "活动价不恢复＋IP会变）或迁移路径")
    docs.append(cite("K-REGION-1"))
    docs.append(cite("K-REFUND-1"))
    steps.append("套餐峰值带宽是上限、不作为业务承诺指标（官方口径，知识直答）")
    docs.append(cite("K-BW-2"))
    steps.append("请确认实例是否部署 VPN/穿透代理（客户自述，采集步）；本地出口IP可用 cip.cc 核对")
    steps.append("强保障诉求官方推荐固定公网带宽计费的 ECS；迁移属跨产品商业动作仅引导")
    dispositions.append(dispose({"text": "更换公网IP"}, skill_can=False,
                                reason_code="PRODUCT_CAPABILITY_LIMIT",
                                reason="官方不支持更换IP；替代＝退订重购或迁移ECS（仅引导）"))
    dispositions.append(dispose({"text": "迁移ECS并换IP"}, skill_can=False,
                                reason_code="CROSS_PRODUCT_PURCHASE", reason="ECS 购买/迁移需转 ECS 专员跟进"))
    internal_gap(steps, dispositions, unverified, "地域出口属性与运营商侧核实")
    dispositions.append(dispose({"text": "解释公网IP与地域网络属性"}, skill_can=True))
    root.update(mechanism="公网IP/地域属性属产品能力边界问题，按官方口径直答", trigger="客户诉求超出产品能力")
    safety.append("不得承诺可更换IP或保留到期IP；退订重购须先告知数据与优惠后果")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
            "cmds": cmds, "dispositions": dispositions, "safety": safety,
            "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
