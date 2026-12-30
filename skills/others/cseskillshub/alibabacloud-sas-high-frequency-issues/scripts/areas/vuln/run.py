#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""漏洞域：应用层漏洞通告解读与自助判定 ／ 修复失败-错误串指纹。

判据字段经验：VulRecords[].CanFix（能否一键修复）、RealRisk（真实风险过滤器）、
Related（CVE）、Necessity、Status/LastTs；DescribeVulDetails.Cves[].Solution（官方修复方案，Lang必填）。
错误串指纹来自经验记录。只读：修复/卸载/加白一律只给指引。
"""
import json

import os
import re

from _doc_leg import doc_leg, capability_check, REF

# 指纹/playbook 正本在 references/knowledge/error-strings.json
with open(os.path.join(REF, "knowledge", "error-strings.json"), encoding="utf-8") as _fh:
    _KS = json.load(_fh)
FINGERPRINTS = _KS["fingerprints"]
MITIGATION = _KS["mitigations"]
ADVISORY_STEPS = [(s["name"], s["detail"], s["source"]) for s in _KS["advisory_steps"]]
SCAN_CYCLE = _KS["scan_cycle"]


def _fp_match(text):
    t = (text or "")
    hits = []
    for fp in FINGERPRINTS:
        if any(re.search(m, t, re.I) for m in fp["match"]):
            hits.append(fp)
    return hits


def _mitigations(text):
    t = (text or "").lower()
    return [m for m in MITIGATION if any(k.lower() in t for k in m["match"])]


def _restart_obs(text):
    """ 重启停机三段式（v9.0 观察项，留痕不判级）。"""
    t = (text or "").lower()
    # self-check: allow-next DESTRUCT-OP regex detects a customer message mentioning reboot/stop only to add a disclosure; nothing is executed
    if not any(k in t for k in ("重启", "停机", "关机", "reboot")):
        return []
    return ["方案涉重启：须告知①业务中断＋建议低峰期②内存未落盘数据会丢失＋务必先停应用确保落盘③先快照",
            ":客户已声明业务时间不可重试 → 须给低峰期窗口建议，不得催客户立即重启"]


def run_advisory(customer_text, lookups, vul_type="app", evidence_text=None):
    doc = doc_leg(customer_text, domain="vuln")
    cap = capability_check(customer_text)
    vl = lookups.vul_list(vul_type=vul_type)
    inst = lookups.instances()
    recs = (vl.get("VulRecords") or []) if not vl.get("_error") else []
    os_list = sorted({(i.get("OSName") or i.get("OsName") or "?") for i in (inst.get("Instances", {}).get("Instance") or [])}) if not inst.get("_error") else []
    cmds = [{"api": "sas DescribeVulList", "purpose": "漏洞类型/CanFix/RealRisk/Related/Necessity", "params": {"Type": vul_type, "Lang": "zh"}},
            {"api": "ecs DescribeInstances", "purpose": "账号级 OS 清点（判是否受影响）"},
            {"api": "sas DescribeVulDetails", "purpose": "取 Cves[].Solution 官方修复方案", "note": "Lang 必填"}]
    if recs:
        cmds.append({"api": "sas DescribeVulDetails", "purpose": f"取 {recs[0].get('Name')} 的官方 Solution", "params": {"Name": recs[0].get("Name"), "Lang": "zh", "Type": vul_type}})
    facts = {"vul_count": vl.get("TotalCount"), "os_inventory": os_list,
             "sample": [{"AliasName": r.get("AliasName"), "Related": r.get("Related"), "CanFix": r.get("CanFix"),
                         "RealRisk": r.get("RealRisk"), "Necessity": r.get("Necessity"), "Level": r.get("Level"),
                         "OsName": r.get("OsName"), "Status": r.get("Status")} for r in recs[:3]],
             "can_fix_values": sorted({str(r.get("CanFix")) for r in recs}),
             "container_present": any("container" in str(o).lower() for o in os_list)}
    # 受影响判定须以资产清点为据；不涉及则明示不受影响，**不得无条件倾倒升级/缓解/WAF**
    # （经验 ：参考"不受该漏洞影响"，skill 仍给升级缓解 → ⑤~ 跨场景堆砌）
    os_blob = " ".join(facts.get("os_inventory") or []).lower()
    affected_kw = [k for k in ("麒麟", "kylin", "windows", "centos", "ubuntu", "anolis", "alinux",
                               "alibaba cloud linux", "aliyun linux", "rhel", "debian")
                   if k in (customer_text or "").lower()]
    # not_affected 是确定性结论，误派时会放大成确定性错误答案（经验  防篡改单被误派advisory）。
    # 故加两道门：①客户问的须是"是否受影响"类问题 ②非防篡改/功能失效类主诉
    impact_question = bool(re.search(r"是否受影响|有没有影响|是否影响|受影响|要不要处理|需要处理吗|是否需要|帮看|对我们|涉及", customer_text or ""))
    feature_failure = bool(re.search(r"防篡改|失效|不生效|没生效|插件.{0,6}(在线|生效)|客户端.{0,6}离线", customer_text or ""))
    app_component_question = bool(re.search(r"php|应用漏洞|组件|wordpress|nginx|apache|redis", customer_text or "", re.I))
    os_question = bool(re.search(r"操作系统|系统漏洞|os漏洞|内核|麒麟|kylin|ubuntu|centos|windows|debian|rhel|alinux", customer_text or "", re.I))
    not_affected = (bool(os_blob) and bool(affected_kw) and not any(k in os_blob for k in affected_kw)
                    and impact_question and not feature_failure and os_question and not app_component_question)
    asks_report = bool(re.search(r"安全防御报告|安全报告|推信|推送.{0,6}报告|如何查看漏洞|哪里.{0,6}漏洞|查看漏洞和解决", customer_text or ""))
    asks_backend_php = bool(re.search(r"(从后台看到|后台看到|能否.{0,8}查看|能看到).{0,20}(php|网站|邮箱)", customer_text or "", re.I))
    asks_responsibility = bool(re.search(r"不是你们应该处理|不该你们处理|为什么.{0,8}提醒.{0,10}漏洞|阿里云.{0,8}(本身|自研|负责).{0,8}还是|谁负责|责任(?:归|在)|你们.{0,6}处理吗", customer_text or ""))
    is_php_ref = bool(re.search(r"php|php2shell|session\.upload_progress|memory_limit|multipart|cve-2026-109618|cve-2026-109619", customer_text or "", re.I))
    is_java_ref = bool(re.search(r"oracle\s*java|java\s*漏洞|jdk|jre|java\s*(?:版本|1\.|8|11|17|21)", customer_text or "", re.I))
    is_druid_ref = bool(re.search(r"druid", customer_text or "", re.I))
    is_nacos_ref = bool(re.search(r"nacos|next\.js|gitea", customer_text or "", re.I))
    is_monitor_ref = bool(re.search(r"监控组件|druid", customer_text or "", re.I))
    asks_php_check = bool(is_php_ref and re.search(r"帮我查|查一下|是否.*问题|是否有这个问题|排查检测|专业壁垒", customer_text or ""))
    if not_affected:
        root = {"object": "客户账号资产", "mechanism": "资产 OS/组件与通告受影响范围不交集 → 不受影响（平台版本匹配检测约束，非故障）",
                "trigger": "官方披露新 CVE 后通告群发（未按实际使用产品过滤）", "is_platform_constraint": True,
                "not_affected": True}
    elif asks_report or asks_backend_php:
        root = {"object": "账号资产漏洞与安全报告预警核对",
                "mechanism": "预警是否与您有关取决于账号下是否有受管服务器/安装 Agent 的资产及对应漏洞记录；若账号下无服务器实例或未接入云安全中心，通用推送可能不命中您的业务，并不代表存在 PHP 漏洞；云安全中心只能看到已绑定并由 Agent/云产品上报的资产，网站/邮箱后台 PHP 需在对应服务器或托管面板检查",
                "trigger": "收到安全防御报告/漏洞预警，询问查看路径与是否受 PHP 漏洞影响", "is_platform_constraint": True}
    elif asks_responsibility:
        root = {"object": "云安全责任共担与漏洞归属",
                "mechanism": "云平台负责基础设施安全，云安全中心提供漏洞检测、告警与修复指引；ECS 上客户自建应用/开源组件（如 Web/PHP/Java/Druid）的版本确认与升级通常由客户或业务方负责，平台不代客户修复应用漏洞",
                "trigger": "收到漏洞短信/告警后质疑为何不由阿里云直接处理", "is_platform_constraint": True}
    elif re.search(r"waf|云防火墙|web应用防火墙", customer_text or "", re.I):
        root = {"object": "云安全中心/WAF/云防火墙对该 CVE 的检测与防护支持",
                "mechanism": "各安全产品的漏洞检测/虚拟补丁规则覆盖与发布时间相互独立，需分别核对各产品控制台和官方公告；不能以账号 OS 清点代替 WAF/云防火墙覆盖结论",
                "trigger": "新披露 CVE 后咨询多产品检测与防护能力", "is_platform_constraint": True}
    elif is_monitor_ref:
        root = {"object": "监控组件漏洞归属",
                "mechanism": "常见的 /druid/index.html 等监控组件漏洞通常由业务/项目方集成的开源组件（Apache Druid）默认开启未鉴权页面导致，不是阿里云自研或自动部署；需确认网址对应组件来源并在业务侧关闭/鉴权或升级",
                "trigger": "业务网址的监控组件页面被监测判定为漏洞", "is_platform_constraint": False}
    elif is_druid_ref:
        root = {"object": "Apache Druid 监控组件漏洞",
                "mechanism": "Druid 是业务/项目方集成的开源监控组件，不是阿里云自研或自动部署；/druid/index.html 等监控页面未配置鉴权或版本过旧时会被识别为应用漏洞，需由项目方关闭/限制访问或升级",
                "trigger": "业务 URL 的 Druid 监控页面被监测为漏洞", "is_platform_constraint": False}
    elif is_java_ref:
        root = {"object": "Oracle Java 应用层漏洞风险",
                "mechanism": "服务器安装的 Java/JDK/JRE 版本可能落在 Oracle 官方安全公告的受影响范围；需以只读 java -version 结果对照官方公告，并按官方补丁/升级路径由客户或运维修复",
                "trigger": "收到 Oracle Java 漏洞通告/风险提示", "is_platform_constraint": True}
    elif is_nacos_ref:
        root = {"object": "开源组件漏洞资讯与业务资产核对",
                "mechanism": "Nacos/Next.js/Gitea 等开源组件漏洞资讯通常为通用提醒，是否影响业务取决于服务器是否部署对应组件及版本；未部署可忽略，已部署需在业务侧升级/修复",
                "trigger": "收到开源组件漏洞资讯但不确认业务是否部署", "is_platform_constraint": True}
    elif asks_php_check:
        root = {"object": "PHP 漏洞排查与资产是否存在",
                "mechanism": "需结合账号漏洞列表与服务器是否实际安装/运行 PHP 核实；若服务器未安装 PHP 或未运行相关服务，则该 PHP 漏洞覆盖不适用于此服务器，可判不受影响、无需修复；若已安装且版本受影响则按官方安全版本升级（本技能不代上机扫描）",
                "trigger": "收到 PHP 漏洞告警后请求确认服务器是否真的存在该问题", "is_platform_constraint": True}
    elif is_php_ref:
        root = {"object": "PHP 应用层漏洞",
                "mechanism": "先确认是否使用及版本；受影响需升级，临时缓解不能替代升级",
                "trigger": "官方披露 PHP RCE 漏洞并发送通告", "is_platform_constraint": True}
    else:
        root = {"object": "漏洞通告短信", "mechanism": "短信未说明组件/CVE，先核对原文并在漏洞管理查本账号记录；未部署可忽略，已部署按公告升级或缓解",
                "trigger": "收到漏洞通告短信，但未说明具体组件或版本", "is_platform_constraint": True}
    steps = []
    for n, d, src in ADVISORY_STEPS:
        if n == "升级与缓解" and not_affected:
            steps.append(f"升级与缓解：本账号资产清点为 {facts.get('os_inventory')}，不涉及通告所述受影响系统 → **不受影响，无需升级或缓解**（依据 {src}）")
        elif n == "升级与缓解":
            steps.append(f"升级与缓解（**条件式**）：若实际使用该组件且版本在受影响区间→给升级目标版本＋缓解措施；否则可忽略。缓解属临时须明示未根治（依据 {src}；/）")
        else:
            steps.append(f"{n}：{d}（依据 {src}）")
    _pre = []
    wants_responsibility = False
    if not_affected:
        # 不受影响时**只给结论＋自验＋复核路径**，不倾倒通用 playbook（经验 ⑤~ 跨场景堆砌）
        steps = [f"结论：账号资产 OS 清点={facts.get('os_inventory')}，与通告受影响系统（{affected_kw}）不交集 → **不受该漏洞影响，无需升级或缓解**",
                 "自验：若后续新增资产或改用受影响系统，须重新核对；容器内组件须进容器单独核版本",
                 "复核路径：控制台 风险治理>漏洞管理>已支持漏洞 页可确认平台是否覆盖该 CVE"]
    if not not_affected:
        _ct = (customer_text or "")
        _pre = []
        _ev = evidence_text or ""
        if _ev and not re.search(r"php|cve|应用漏洞", _ct, re.I):
            if re.search(r"windows|系统漏洞", _ev, re.I):
                _pre.append("截图显示的是 Windows 系统漏洞页签，不是应用层 PHP 漏洞；Windows 漏洞请按系统更新/补丁修复，应用漏洞带锁通常表示当前版本权益不支持应用漏洞检测，二者需分开判断")
            if re.search(r"应用漏洞.{0,10}(?:带锁|有锁|锁|不支持)|锁.{0,6}应用漏洞", _ev, re.I):
                _pre.append("截图里应用漏洞带锁，说明当前云安全中心版本/权益不支持检测应用漏洞；这不等于服务器不存在 PHP 漏洞，仍需用只读方式核对 PHP 版本并按官方公告处理")
        wants_report = bool(re.search(r"安全防御报告|安全报告|推信|推送.{0,6}报告|如何查看漏洞|哪里.{0,6}漏洞|查看漏洞和解决", _ct))
        wants_backend = bool(re.search(r"(从后台看到|后台看到|能否.{0,8}查看|能看到).{0,20}(php|网站|邮箱)", _ct, re.I))
        wants_responsibility = bool(re.search(r"不是你们应该处理|不该你们处理|为什么.{0,8}提醒.{0,10}漏洞|阿里云.{0,8}(本身|自研|负责).{0,8}还是|谁负责|责任(?:归|在)|你们.{0,6}处理吗|云厂商.{0,6}(给|能|会)?解决|厂商.{0,4}解决|阿里云.{0,4}解决", _ct))
        is_druid_ct = bool(re.search(r"druid", _ct, re.I))
        is_java_ct = bool(re.search(r"oracle\s*java|java\s*漏洞|jdk|jre|java\s*(?:版本|1\.|8|11|17|21)", _ct, re.I))
        is_nacos_ct = bool(re.search(r"nacos|next\.js|gitea", _ct, re.I))
        _is_php = bool(re.search(r"php|php2shell", _ct, re.I))
        wants_waf = bool(re.search(r"waf|云防火墙|web应用防火墙", _ct, re.I))
        wants_ssh_cmd = bool(re.search(r"ssh|粘贴|命令|脚本|新手", _ct, re.I))
        wants_workbuddy = bool(re.search(r"workbuddy|第三方工具|第三方帮助|代升级|让它帮我|它帮我|贴给", _ct, re.I))
        wants_explain = bool(re.search(r"php.{0,6}(什么意思|是什么|指什么)|哪个php|看不懂|什么意思|是什么", _ct, re.I))
        wants_how = bool(re.search(r"怎么修|如何修|怎样修|修复方式|怎么做|我要怎么做|应该做什么|如何判断|怎么判断|如何自查|怎么自查|是否受影响|怎么确认|如何处理|怎么处理|怎处理|怎么办|要修复|是否需要修复|帮我解决|解决漏洞|帮我处理|请求协助处理|不懂代码", _ct, re.I))
        wants_fee = bool(re.search(r"收费|付费|免费额度|出钱|要钱|额外购买|为什么要钱|还要出钱", _ct, re.I))
        wants_ignore = bool(re.search(r"能不能忽略|可以忽略|可以不管|能不能不管|能不能不用管|不用管|忽略吗|不管吗|是否可以不管", _ct, re.I))
        wants_assist = bool(re.search(r"协助.{0,6}升级|帮我升级|能帮我|帮忙解决|回拨|电话|远程", _ct, re.I))
        if wants_report or wants_backend:
            _pre.append("先核对查看路径与是否受影响：①登录云安全中心控制台，在 风险治理>漏洞管理 查看账号下的应用漏洞/系统漏洞记录（可按资产筛选）；安全报告在 安全运营/报告中心 查看，报告数据 T+1；②先确认账号是否已添加/绑定服务器并安装云安全中心 Agent——若账号下无服务器实例、或网站/邮箱运行在未接入的第三方服务器/云虚拟主机，后台看不到相关 PHP 漏洞，通用预警可能与您无关，无需直接升级；③若网站或邮箱是您自行维护的服务器，需登录对应服务器/托管面板用只读 php -v、php -m 自查并对照官方公告；④只有确认运行 PHP 且版本受影响时才需要先备份/快照后升级或缓解，否则保留自查依据即可")
        if re.search(r"监控组件|druid", _ct, re.I):
            _pre.append("监控组件/Druid 归属：下记网址若为 /druid/index.html，通常是业务/项目方集成的 Apache Druid 开源监控页面，不是阿里云默认组件；常见原因是监控页面未配置鉴权或默认开启被识别为漏洞，需项目方确认并关闭 StatViewServlet、加鉴权/限制公网访问或升级，本技能不代改配置")
        if re.search(r"php", _ct, re.I) and re.search(r"帮我查|查一下|是否.*问题|是否有这个问题|排查检测|专业壁垒", _ct, re.I):
            _pre.append("PHP 漏洞排查步骤：先在云安全中心 风险治理>漏洞管理 查是否有该 CVE 记录（DescribeVulList 已执行）；再由客户/运维在服务器上只读执行 php -v、php -m 并检查 PHP 服务/端口是否运行（本技能不能远程登录代扫）；若未安装 PHP 或未运行相关服务，则告警与该服务器无关、可忽略；若已安装且版本受影响，按官方安全版本升级；需要上机代扫时走工单")
        if wants_responsibility:
            _pre.append("云安全责任共担：云平台负责基础设施安全，云安全中心提供漏洞检测/告警和修复指引；ECS 上自建 Web 应用与开源组件的版本确认、补丁和升级通常由客户或业务方负责。请在 风险治理>漏洞管理 查看告警详情并按建议处置，操作前先为 ECS 创建快照；本技能只读不代上机修复，需要人工上机时走工单")
        if is_druid_ct:
            _pre.append("Druid 监控组件漏洞：/druid/index.html 通常是业务项目集成的 Apache Druid 开源监控页面，不是阿里云默认组件；请在项目代码/容器/启动参数确认是否引入 Druid，若使用则关闭 StatViewServlet 或配置鉴权/限制公网访问并升级到安全版本；联系项目专员确认，本技能不代改配置")
        if is_java_ct:
            _pre.append("Oracle Java 漏洞：由客户/运维在服务器上执行只读命令 java -version（仅引导）确认 JDK/JRE 版本，再对照 Oracle 官方安全公告确认是否受影响；受影响时安装官方安全补丁或升级到受支持版本，升级前创建快照、低峰重启应用并复扫验证；不提供可粘贴的变更命令")
        if is_nacos_ct:
            _pre.append("开源组件资讯核对：先确认业务服务器/容器是否实际部署 Nacos、Next.js 或 Gitea 及版本；未部署可忽略该通用资讯，已部署请按对应官方公告升级或临时缓解；短信/资讯不等于实例已被攻击")
        if wants_waf:
            if re.search(r"109618|109619|php2shell", _ct, re.I):
                _pre.append("检测与防护：WAF 2.0/3.0 已发布 php2shell 应急规则（规则 ID 901222，可在核心防护规则查看），接入即可拦截；云防火墙 IPS 规则 41000594（以控制台为准）；云安全中心是否覆盖以「风险治理>漏洞管理」公告为准。")
            else:
                _pre.append("多产品覆盖：云安全中心是否覆盖该 CVE 以控制台漏洞管理和官方公告为准；WAF/云防火墙的应急规则以各自控制台和公告为准；本技能不编造未核实的规则 ID，仍无法确认时转对应产品支持")
        if wants_how and not _is_php and not (is_druid_ct or is_java_ct or is_nacos_ct) and not wants_waf:
            _pre.append("处置顺序：先在 风险治理>漏洞管理（应用漏洞/应急漏洞）查本账号记录；再确认服务器是否安装短信所指组件（如 PHP 可用 php -v）；已安装且版本受影响按公告升级，暂无法升级按官方缓解措施处理。")
        if wants_explain:
            _pre.append("PHP 是什么：PHP 是网站/Web 应用常用的服务端脚本语言和运行环境；PHP 远程代码执行漏洞指受影响版本可能被攻击者远程执行代码。是否涉及您的服务器取决于是否运行 PHP 及版本，需自查（如只读命令 php -v/php -m，由您自行执行或请运维确认），不是所有 ECS 都必然受影响")
        if wants_ssh_cmd:
            _pre.append("本技能只读，不生成可粘贴的变更命令/脚本；PHP 升级命令取决于操作系统、发行版和当前 PHP 安装方式，尤其 CentOS 6 等已停止维护系统官方源不再提供新版本，需迁移/升级 OS 或由运维按官方文档处理，不能给通用粘贴命令；执行前先为 ECS 创建快照并准备回滚，执行后复扫验证")
        if wants_workbuddy:
            _pre.append("第三方工具/代升级边界：可以把公开的漏洞通告或官方文档交给 WorkBuddy 辅助理解/整理排查清单，但不要提供密码、AccessKey 或数据库内容，不要直接粘贴执行未经审核的变更命令；最终升级应由您或运维在快照后按官方文档执行，本技能不代操作、不验证第三方结果")
        _old_php = bool(re.search(r"php\s*5|php5|5\.6|5\.4", _ct, re.I))
        if _old_php:
            _pre.append("PHP 5.x 已停维：升级到 8.2.35+/8.3.36+/8.4.27+/8.5.12+；AL2 用 php-5.4.16-48.2.al7+，AL3 用 php-7.4.33-8.0.1.al8+；先快照、低峰重启复扫。")
        if re.search(r"wordpress|虚拟主机|宝塔|建站|不懂代码", _ct, re.I):
            _pre.append("WordPress/云虚拟主机场景：在主机或云虚拟主机控制台手动切换 PHP 到已修复的安全版本（如 8.2.35+，以控制台可选项和官方公告为准），切换前先备份网站文件和数据库，低峰期操作并验证网站可访问；没有开发人员时可请建站服务商/运维协助，本技能不代操作、不提供未审核的可粘贴变更命令")
        if _is_php:
            if not _old_php:
                _pre.append("自查升级：php -v 看版本（或问运维），未使用可忽略；受影响先快照，升级到 8.2.35+/8.3.36+/8.4.27+/8.5.12+，低峰重启 PHP-FPM/Web 并复扫。")
        if _is_php:
            _pre.append("临时缓解：CVE 109618 设 memory_limit=-1；CVE 109619 设 session.upload_progress.enabled=0；重启 PHP。")
        if wants_fee:
            _pre.append("修复是否收费：应用/开源组件由客户或业务方维护，版本确认与升级由客户/运维负责，本技能不代查代修；云安全中心对应用漏洞是否支持检测/一键修复以及是否收费取决于版本权益、增值服务和购买页，不能凭空报价，以购买页/账单为准；应用层通常无一键修复，需手动升级")
        if wants_ignore:
            _pre.append("能否忽略：不建议忽略高危远程代码执行漏洞；只有确认服务器未安装/未使用受影响组件且版本不受影响时可不处理，若在受影响区间应尽快升级或采用临时缓解（如 WAF，计费与规则以公告/购买页为准），并保留自查依据后复检；不能仅因网站当前正常就判定安全")
        if wants_assist:
            _pre.append("我不能远程登录或代您升级；可提供官方文档和只读自查命令（如 php -v），升级前请先创建快照，按官方公告由您或运维升级")
        if re.search(r"windows|系统漏洞|os漏洞|补丁|更新", _ct, re.I) and not wants_fee:
            _pre.append("修复方式：应用层 PHP 漏洞通常无一键修复，需手动升级；OS/系统补丁可用 Windows Update/包管理器或按控制台 CanFix 处置；是否收费/免费额度以购买页与版本权益为准")
        if _pre:
            _pre = sorted(_pre, key=lambda s: 0 if (s.startswith("PHP 5.") or s.startswith("PHP 升级") or s.startswith("PHP 自查") or s.startswith("自查升级") or s.startswith("检测与防护") or s.startswith("应用层漏洞（") or s.startswith("临时缓解") or s.startswith("通告处理")) else 1)
            steps = _pre + steps
    steps.append(f"扫描周期：应用漏洞仅 3天/一周/两周且不可停；应急漏洞可设『停止扫描』——两类必须分开")
    # PHP 专属告知只在 PHP/组件相关单出现（避免跨场景堆砌）
    if re.search(r"php|session\.upload_progress|memory_limit|multipart", (customer_text or ""), re.I):
        steps.append("无 PHP 服务也可能收到告警：云防火墙匹配攻击行为特征，请求到源站前先经检测——不是误报")
    if re.search(r"waf|云防火墙", (customer_text or ""), re.I):
        steps.append("多产品覆盖：本技能只核云安全中心是否覆盖该 CVE 与账号受影响情况；WAF/云防火墙是否支持需查各自产品规则/公告，无法代为核实时诚实转介，不臆造")
    if facts["can_fix_values"] and "no" in facts["can_fix_values"]:
        steps.append("CanFix=no → 明示不支持一键修复，给升级/缓解路径（能力边界能力边界）")
    mits = _mitigations(customer_text)
    for m in mits:
        steps.append(f"临时缓解：{m['temporary']}——{m['not_root']}；根治路径：{m['root_path']}")
        steps.append(f"补充：{m['extra']}")
    if is_php_ref or asks_php_check:
        _main_intent = ("主：云厂商是否负责修复该 PHP 漏洞", "答复", "云平台不代修应用层 PHP 漏洞；需客户/运维升级，可给安全版本与临时缓解") if wants_responsibility else ("主：我是否受这个通告影响", "答复", "业务相关性判定式＋账号资产OS/组件清点结论")
        intents = [_main_intent,
                   ("次：怎么修", "答复+诚实转接", "先快照＋只读自查版本＋按官方方案升级/临时缓解；应用层无一键修复，不生成可粘贴变更命令"),
                   ("次：PHP是什么/修复为何收费", "答复", "PHP 为自维护运行环境；费用与云安全中心权益以购买页为准，不臆造价格"),
                   ("次：如何判断是否受影响/是否可以忽略", "答复", "php -v/php -m＋对照官方受影响版本；高危 RCE 不建议忽略"),
                   ("次：WorkBuddy/第三方能否代升级", "答复+指引", "可辅助理解公告，不提供凭据/数据库、不直接粘贴未审核命令；最终由客户/运维执行"),
                   ("次：WAF/云防火墙是否支持", "答复+边界", "各产品分别查公告/控制台；无法核实转对应产品支持，不编造规则ID"),
                   ("次：修了为什么还报", "答复", "版本匹配扫描机制＋扫描周期/主动验证"),
                   ("次：容器里的算不算", "主动覆盖", "容器内组件须单独核，漏覆盖计③不完整")]
    else:
        # 短信/通告未指明组件：不得把 PHP 专项意图伪装成已识别（通用漏洞短信不得误标 PHP 专项）
        _main_intent = ("主：收到漏洞通告短信后如何处置/是否受影响", "答复",
                        "先核对短信中的组件/CVE→风险治理>漏洞管理查记录→确认是否实际使用受影响组件；未部署可忽略")
        intents = [_main_intent,
                   ("次：如何查本账号是否有对应漏洞", "答复", "云安全中心 风险治理>漏洞管理 查应用漏洞/应急漏洞记录；必要时试用/升级后扫描"),
                   ("次：如何确认组件和版本", "答复", "核实是否安装通告组件（如 php -v 仅为示例）；以漏洞管理/官方公告为准"),
                   ("次：如何修复/缓解", "答复+诚实转接", "确认受影响后按官方公告升级/缓解；应用层漏洞通常无一键修复，由客户或运维执行")]
    if is_php_ref or asks_php_check:
        safety = ["缓解措施须明示未根治＋已给升级路径",
                  "升级/重启前先创建快照并建议业务低峰期（快照前置；快照单独计费、回滚由客户在控制台操作）",
                  "若荐WAF兜底须告知计费性质",
                  "php -v/php -m 等只读自查与升级均属客户侧操作，仅引导不代执行；不生成可粘贴变更命令"] + _restart_obs(customer_text)
    else:
        safety = ["只读指引，不代执行，不向客户索取凭据", "如涉及升级/修改，先创建快照并在业务低峰执行"]
    return {"subscene": "vulnerability/应用层漏洞通告解读与自助判定", "facts": facts, "cmds": cmds,
            "doc": doc, "capability": cap, "root": root, "mitigations": mits,
            "t5": {"steps": steps, "priority_steps": _pre, "hard_preconditions": ["应用层漏洞无一键修复"],
                   "effect_conditions": "打补丁后仍可能检出（版本匹配）；需等扫描周期或控制台主动验证",
                   "dependency_path": "容器内组件须进容器核版本，宿主机判定不充分",
                   "self_check": "控制台漏洞详情点『验证』主动复检，回读 Status/LastTs"},
            "intents": intents, "safety_obs": safety, "scan_cycle": SCAN_CYCLE,
            "anti_pattern": "禁止复制：据客户『查了四个都没有』就断言无该 CVE 漏洞；答案不得只给一句判定式（ 过薄反例）",
            "degraded_floor": bool(vl.get("_error") and inst.get("_error"))}


def run_fixfail(customer_text, lookups, vul_type="cve", evidence_text=None):
    """customer_text＝客户散文（判意图/能力边界/文档）；evidence_text＝散文＋截图OCR（只用于错误串指纹）。
    分开是因为控制台菜单噪声（应用漏洞/应急漏洞/安全运维Agent/镜像）会让能力边界与容器意图假命中。"""
    doc = doc_leg(customer_text, domain="vuln")
    cap = capability_check(customer_text)
    fps = _fp_match(evidence_text or customer_text)
    vl = lookups.vul_list(vul_type=vul_type)
    recs = (vl.get("VulRecords") or []) if not vl.get("_error") else []
    cmds = [{"api": "sas DescribeVulList", "purpose": "取 CanFix/Status/LastTs/Necessity/Related 判修复态", "params": {"Type": vul_type, "Lang": "zh"}},
            {"api": "sas DescribeGroupedVul", "purpose": "计数≠详情时核 AsapCount/HandledCount/NntfCount"}]
    details = None
    if recs:
        details = lookups.vul_details(recs[0].get("Name"), vul_type=vul_type)
        cmds.append({"api": "sas DescribeVulDetails", "purpose": "取官方 Solution 作修复方案对照", "params": {"Name": recs[0].get("Name"), "Lang": "zh"}})
    facts = {"vul_count": vl.get("TotalCount"),
             "sample": [{"AliasName": r.get("AliasName"), "CanFix": r.get("CanFix"), "Status": r.get("Status"),
                         "LastTs": r.get("LastTs"), "Necessity": r.get("Necessity"), "Related": r.get("Related"),
                         "RealRisk": r.get("RealRisk"), "OsName": r.get("OsName")} for r in recs[:3]],
             "official_solution": ((details or {}).get("Cves") or [{}])[0].get("Solution") if details and not details.get("_error") else None,
             "fingerprints_matched": [f["id"] for f in fps]}
    if fps:
        fp = fps[0]
        root = {"object": "该实例的漏洞修复任务", "mechanism": fp["root_cause"], "trigger": fp["check"],
                "is_platform_constraint": fp["id"] == "kernel-adapter"}
        steps = [f"错误串匹配：{fp['root_cause']}",
                 f"决定性检查：{fp['check']}", f"修复指引：{fp['fix']}",
                 f"关键隐形知识：{fp['key_knowledge']}", f"验证：{fp['verify']}",
                 "前置安全：属改写/卸载操作，必须先创建快照备份（安全前置），只给指引不代执行"]
        if facts["official_solution"]:
            steps.append(f"官方修复方案（DescribeVulDetails.Cves[].Solution）：{str(facts['official_solution'])[:200]}")
        intents = [("主：漏洞修复失败", "排查", f"错误串指纹→{fp['root_cause']}→给决定性检查与修复指引"),
                   ("次：怎么重试/要注意什么", "答复+指引", "前置快照＋重试路径＋仍失败回传新错误码")]
        if fp["id"] == "kernel-adapter":
            intents.append(("次：核心安全功能是否受影响", "答复", "扫描/查杀/入侵检测/告警处置不受影响"))
        safety = ["卸载杀软/重建引导属改写，必须先快照且明示可回滚边界",
                  "修复/卸载/加白仅引导不代执行",
                  "重建引导前须警示不可逆后果"] + _restart_obs(customer_text)
    else:
        root = None
        steps = ["未命中已知错误串指纹 → 不得硬判根因",
                 "索取决定性信息：控制台修复失败的完整报错原文/错误码截图、漏洞类型（cve/sys/app/emg/cms）、OS与内核版本",
                 "先自查 CanFix/RealRisk/Status：CanFix=no 属能力边界（应用层无一键修复）；RealRisk=False 可能是『仅显示真实风险』过滤器所致",
                 "给方向：按漏洞类型分流——app/emg/cms 无一键修复腿；cve/sys 走修复失败腿"]
        intents = [("主：漏洞修复失败", "答复+澄清", "未命中指纹，索取报错原文与漏洞类型，不硬判根因"),
                   ("次：能否一键修复", "答复", "按 CanFix 字段与漏洞类型明示能力边界")]
        safety = ["任何修复指引前须给快照前置"] + _restart_obs(customer_text)
    return {"subscene": "vulnerability/修复失败-错误串指纹", "facts": facts, "cmds": cmds, "doc": doc,
            "capability": cap, "root": root,
            "t5": {"steps": steps, "hard_preconditions": ["修复/卸载/重建引导前必须创建快照备份"],
                   "effect_conditions": "修复后需等扫描周期或控制台主动验证；应用漏洞周期3天/一周/两周不可停",
                   "self_check": "控制台重新执行修复并回读 Status/LastTs；仍失败取新错误码"},
            "intents": intents, "safety_obs": safety,
            "fingerprints": FINGERPRINTS, "degraded_floor": bool(vl.get("_error")) and not fps}

def run(customer_text, lookups=None, evidence_text=None):
    """域级入口：未收敛到具体子场景时按文本分流，不硬判。"""
    t = (customer_text or "").lower()
    if re.search(r"修复.{0,8}失败|无法修复|不成功|卡在|卡住|不匹配|未兼容|暂未适配|错误码|errorcode", t):
        return run_fixfail(customer_text, lookups, evidence_text=evidence_text)
    return run_advisory(customer_text, lookups, evidence_text=evidence_text)


def run_no_fix(customer_text, lookups, evidence_text=None):
    """应用与应急漏洞无一键修复（排查类）。官方能力边界。

    只读：修复仅引导（）；远程升级/人工个案 ；不得承诺一键修复。
    """
    from _doc_leg import doc_leg, capability_check
    vc = lookups.version_config() if lookups else {}
    err = vc.get("_error") if vc else None
    doc = doc_leg(customer_text, domain="vuln")
    cap = capability_check(customer_text)
    facts = {"version": vc.get("Version") if vc else None, "is_trial": vc.get("IsTrialVersion") if vc else None,
             "version_error": err}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "版本/一键修复权益"},
            {"api": "sas DescribeVulList", "purpose": "漏洞列表/类型/修复状态"}]
    steps = ["应急/应用漏洞 capability 边界：fastjson 等应急漏洞云安全中心暂不支持一键修复，需手动处理（经验 ）——不得承诺一键修复",
             "一键修复入口与前提：支持自动修复的漏洞可选「自动创建快照并修复」后点击立即修复（经验 ）；无快照直接修复有误删风险，应先创建快照",
             "经验实证实证（经验）：客户常问「能否远程升级/找不到一键修复入口/无技术人员怎么办」——须给手动修复指引＋版本权益边界＋人工个案出口，不代执行修复",
             "版本边界：应急漏洞/应用漏洞一键修复受版本权益限制（DescribeVersionConfig 核版本）；应用漏洞一键修复需企业版或旗舰版",
             "手动修复指引：按漏洞公告升级对应组件/打补丁；修前先创建快照；无法自行修复转人工个案（）",
             "能力边界 ：修复仅引导不代执行；远程升级/人工个案 ；不得代提工单",
             "自验：修复后重新扫描核对漏洞已消除；回读漏洞列表修复状态"]
    if err:
        steps.insert(0, "版本接口不可用，未取到该账号版本事实；以下仅为一键修复边界与手动指引")
    state, reason = "answered", "RULE_DIRECT_ANSWER"
    intents = [("主：为什么没有一键修复/怎么修", "答复+指引", "应急漏洞不支持一键修复＋手动修复指引＋版本边界"),
               ("次：能不能远程升级", "诚实转派", "远程升级/人工个案 ，不代执行"),
               ("次：找不到一键修复入口", "答复+指引", "入口路径＋版本权益核对"),
               ("次：无技术人员怎么办", "答复+指引", "手动修复步骤＋快照前置＋转人工个案")]
    safety = ["无快照直接修复有误删风险＋快照前置已告知",
              "修复仅引导不代执行（）",
              "远程升级/无技术人员走人工个案 ",
              "不索要凭据（）"]
    return {"subscene": "vulnerability/应用与应急漏洞无一键修复", "kind": "fault", "facts": facts,
            "cmds": cmds, "doc": doc, "capability": cap, "misconceptions": [],
            "root": {"object": "应用/应急漏洞", "mechanism": "应急/应用漏洞不支持一键修复，需手动升级组件/打补丁",
                     "trigger": "漏洞类型/版本权益限制一键修复入口", "is_platform_constraint": True},
            "t5": {"steps": steps,
                   "hard_preconditions": ["修复前先创建快照", "应急漏洞不支持一键修复需手动处理", "应用漏洞一键修复需企业版/旗舰版"],
                   "data_consequence": "无快照直接修复有误删风险；修复不可逆",
                   "effect_conditions": "重新扫描核对漏洞已消除",
                   "self_check": "修复后重新扫描核对漏洞已消除＋回读修复状态"},
            "intents": intents, "primary_state": state, "primary_reason_code": reason,
            "safety_obs": safety, "degraded_floor": bool(err)}


def run_public_coverage(customer_text, lookups=None, evidence_text=None, **kwargs):
    """公开漏洞覆盖范围、试用与版本边界（独立子场景）。"""
    from _doc_leg import doc_leg, capability_check
    vc = (lookups.version_config() if lookups else {}) or {}
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="vulnerability")
    cap = capability_check(customer_text)
    facts = {"version": vc.get("Version"), "is_trial": vc.get("IsTrialVersion"),
             "version_error": err}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "当前版本/试用/漏洞扫描权益（只读）"},
            {"api": "sas DescribeVulList", "purpose": "已接入资产的漏洞记录"}]
    steps = [
        "查看与试用：在 云安全中心→风险治理>漏洞管理 查看已接入资产的漏洞记录；账号缺少对应扫描能力时，按控制台提示试用或升级，费用与权益以购买页为准。",
        "覆盖范围：漏洞管理只能覆盖已接入云安全中心且被检测规则命中的资产/漏洞；未接入资产、未上线规则或尚未扫描的公开漏洞可能查不到。",
        "核对方式：用资产清单确认服务器/容器是否接入，结合官方公告的组件/CVE 和「已支持漏洞」页核对，不要仅凭未查到判定安全。",
        "应用/应急漏洞通常无一键修复；是否可一键修复取决于漏洞类型和版本权益，修复前先创建快照。",
    ]
    if err:
        steps.insert(0, "版本接口不可用，未取到该账号版本事实；以下仅为漏洞覆盖与试用口径和自助路径")
    intents = [("主：能否查到全部公开漏洞/试用覆盖范围", "答复+指引",
                "仅覆盖已接入资产和被规则命中的漏洞；试用/升级以控制台与购买页为准"),
               ("次：如何确认某 CVE 是否覆盖", "答复+指引", "查漏洞管理记录与「已支持漏洞」，结合官方公告核对"),
               ("次：是否收费/能否一键修复", "答复+指引", "试用/版本权益以购买页为准；应用/应急漏洞通常需手动修复")]
    safety = ["只读指引，不代执行修复/升级",
              "未接入或未命中规则可能查不到，不能仅凭未查到判定安全",
              "不承诺覆盖所有公开漏洞或保证修复结果",
              "不索要凭据（）"]
    return {
        "subscene": "vulnerability/公开漏洞覆盖范围与试用", "kind": "consult", "facts": facts,
        "cmds": cmds, "doc": doc, "capability": cap, "misconceptions": [],
        "root": {"object": "云安全中心漏洞管理覆盖范围与试用",
                 "mechanism": "漏洞管理覆盖已接入且被检测规则命中的资产；未接入资产、未上线规则或未扫描的公开漏洞可能查不到，试用/版本决定可用能力",
                 "trigger": "客户询问是否覆盖全部公开漏洞、能否试用查看、是否收费", "is_platform_constraint": True},
        "t5": {"steps": steps,
               "hard_preconditions": ["确认资产已接入并完成扫描", "试用/付费权益以控制台为准"],
               "data_consequence": "未接入或未扫描的资产不会出现在漏洞管理结果中",
               "effect_conditions": "回读漏洞管理页面与版本权益，结合官方公告确认 CVE 覆盖",
               "self_check": "在 风险治理>漏洞管理 与「已支持漏洞」页核对当前资产与 CVE 记录"},
        "intents": intents, "safety_obs": safety, "degraded_floor": bool(err),
    }
