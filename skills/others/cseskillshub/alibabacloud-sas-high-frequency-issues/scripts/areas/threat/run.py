#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""威胁告警域（本轮未实现子场景）：诚实兜底，不硬答。"""
from areas._stub import run as _run


def run(customer_text, lookups=None, underspecified=False, domain_scores=None):
    return _run("threat", customer_text, lookups, underspecified, domain_scores)

def run_virus_kill(customer_text, lookups=None, evidence_text=None, **kwargs):
    """病毒查杀与隔离入口（混合类）。官方专项文档 ~291。

    只读：查杀/隔离/卸载/上机一律仅引导（）；降级双分支＝客户可自助 vs 需后端/上机。
    """
    from _doc_leg import doc_leg, capability_check
    vc = (lookups.version_config() if lookups else {}) or {}
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="malware")
    cap = capability_check(customer_text)
    wants_onhost = any(k in (customer_text or "") for k in (
        "帮我查杀", "代杀", "帮我隔离", "上机", "远程帮我", "帮我删除",
        "安全工程师协助", "人工完成", "人工清除", "后台核实"))
    facts = {"version": vc.get("Version"), "is_trial": vc.get("IsTrialVersion"),
             "is_paid_user": vc.get("IsPaidUser"), "version_error": err}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "版本/处置权益（病毒查杀需防病毒版及以上）",
             "fields": ["Version", "IsTrialVersion", "IsPaidUser"]}]
    steps = ["入口：防护配置 > 主机防护 > 病毒查杀；首用需服务角色授权；左上角选区域（中国内地/非中国内地）",
             "版本权益：病毒查杀/深度查杀需开通主机及容器安全（病毒防护等级及以上），按量付费支持；包年包月需防病毒版及以上，免费版仅告警；有 7 天试用",
             "扫描配置：快速扫描约 10 分钟/自定义目录/全量；配额三限单次≤3 万文件、单文件≤10MB、超时 2 小时；任务状态长时间无变化属正常无需重复扫描；超时拆分小范围优先 /tmp、/var/tmp、/root",
             "处理前检查清单：文件信息确认（路径/签名/哈希）＋进程归属（是否被 nginx/mysql 调用）＋业务影响评估",
             # self-check: allow-next PERSIST-CRON security guidance text asks the customer to inspect crontab/systemd/authorized_keys persistence; the skill performs no persistence
             "处理方式 4 选 1：深度查杀（确认病毒，查杀进程→隔离文件→清除持久化 Crontab/SSH 公钥/动态库劫持，）／加白名单（误报且未来不再告警，加白后失去监控 ）／忽略（误报/可接受风险，仅状态管理 ）／已手工处理（已手动清除，仅状态管理 ）",
             "隔离/处置失败分诊（）：第一取证＝告警详情文件路径→文件存在性分诊；md5 not match＝告警后文件已改/删（不存在忽略告警/仍在疑感染型篡改）；webshell 查 ia 属性 lsattr→chattr -ai（客户侧执行只引导）；文件已删→选已手工处理",
             "告警类型处置能力（）：渗透工具利用行为-进程异常行为不支持结束进程/深度查杀仅通知；业务 Java 进程不杀→升级组件版本；八类查杀范围外文件 md5sum 比对删除＋排查持久化＋修复入口",
             "能力边界：无实时防护（需开恶意主机行为防御 ）；无病毒溯源（可 Nginx 日志告警时间±5 分钟 POST/PUT 间接定位）；全盘默认仅高风险区需 AI 全盘调查",
             "隔离箱：病毒查杀页面右上角文件隔离箱（或检测响应>告警右上角）；30 天内可恢复/下载，过期自动清除；恢复仅误隔离时执行",
             "闭环：重扫至零检出＋连续观察数个扫描周期，不得以已点击处理当已解决",
             "降级双分支（）：①客户可自助（查杀入口/隔离箱恢复/快照创建/lsattr/chattr）→给控制台直达路径/命令＋由您自行执行＋执行后回读验证；②需后端/上机（代客查杀/隔离/入侵根因排查）→handoff 给工单入口＋所需材料（实例ID/告警ID/错误截图）＋授权＋最新快照（所有云盘）＋预期时效",
             "自验：重扫核对零检出与告警处置状态；清理病毒文件必须先快照（硬前置）"]
    ctx = (customer_text or "")
    import re as _re
    pre = []
    root = None
    low_ctx = ctx.lower()
    isolation_fail = bool(_re.search(r"隔离.{0,8}(失败|不了|无法)|处理失败|删除不了|无法删除|处置失败|不能隔离", ctx))
    dll_iis = bool(_re.search(r"dll|w3wp|iis|应用程序池|被.{0,6}占用|占用.*无法", ctx, _re.I))
    kernel_issue = bool(_re.search(r"内核|kernel|防护模块|模块.{0,6}(加载|不支持)|版本.{0,8}不支持", ctx, _re.I))
    image_question = bool(_re.search(r"镜像|重装系统|系统本身.{0,8}毒|自带.{0,6}毒|后门程序", ctx))
    scan_fee_close = bool(_re.search(r"按时收费|按量.{0,8}(扫描|查杀|费用)|扫描.{0,6}(收费|费用)|怎么关闭", ctx) and not _re.search(r"隔离.{0,4}失败", ctx))
    related_ram = bool(_re.search(r"ram\s*(账户|账号|用户)|子账户|子账号|异常账户|异常账号", ctx, _re.I))
    trace_harden = bool(_re.search(r"溯源|入侵入口|加固|异常网络连接|webshell|网站后门|后门.{0,4}入侵", ctx, _re.I))
    malware_generic = bool(_re.search(r"恶意代码|病毒|木马|后门|webshell|蠕虫|中毒|查杀", ctx, _re.I))
    generic_clean = bool(_re.search(r"服务器中毒|中毒了|中了.{0,4}毒|怎么清理|如何清理|彻底清理|帮忙处理|怎么处理|如何处置|怎么解决", ctx))
    scan_question = bool(_re.search(r"怎么用.{0,12}扫描|全面.{0,6}扫描|恶意代码扫描|扫描任务|任务.{0,8}取消|不能取消|取消扫描", ctx)
                         and _re.search(r"扫描|查杀", ctx) and not _re.search(r"隔离.{0,4}失败|500|失败", ctx))

    # Current-turn feature questions: answer the actual question instead of
    # replaying the generic "server infected" playbook.
    if _re.search(r"高级版|企业版|旗舰版|付费版|付费版本", ctx) and _re.search(
            r"自动隔离|自动查杀|主机行为防御|恶意主机行为防御|自动阻断", ctx):
        pre.append("版本能力：高级版及以上开启恶意主机行为防御后，可自动阻断常见病毒、勒索和挖矿等恶意行为；感染型病毒因隔离可能影响正常程序，通常不会自动隔离，需人工确认后处置（以控制台实际版本权益为准）")
    if _re.search(r"感染型病毒", ctx):
        pre.append("感染型病毒是把恶意代码写入正常程序或文件并随其执行扩散的病毒；因隔离可能影响正常程序，通常需人工确认后清理或隔离，不会一律自动处理")
    if isolation_fail:
        if kernel_issue:
            root = {"object": "告警隔离失败（防护模块/内核兼容）", "mechanism": "常见为 Agent/防护模块未加载或服务器内核版本超出云安全中心支持范围，导致无法隔离；也可能是文件被进程占用、权限或 MD5 已变化。需先看告警/客户端日志和内核版本核实（非已确认根因）", "trigger": "隔离/删除失败且防护模块未生效或内核不兼容", "is_platform_constraint": True}
        elif dll_iis:
            root = {"object": "DLL WebShell 隔离/删除失败", "mechanism": "DLL 位于 ASP.NET 临时目录，常被 IIS 工作进程 w3wp.exe 或应用程序池持续占用锁定，导致隔离与删除失败（非系统故障）", "trigger": "处理 DLL 网站后门选择隔离/删除时失败", "is_platform_constraint": False}
        else:
            root = {"object": "告警隔离/删除失败", "mechanism": "优先核对服务器内核版本是否超出云安全中心支持范围（内核不兼容会导致防护模块无法加载、隔离失败，），同时检查 Agent/服务角色、文件被 IIS/w3wp/nginx/mysql 占用、文件已变更（MD5 not match）及 ia/只读属性；需按告警详情和客户端日志确认", "trigger": "隔离或删除告警文件失败", "is_platform_constraint": False}
    elif malware_generic and not scan_question:
        root = {"object": "服务器病毒/木马告警", "mechanism": "先隔离阻断并快照，再按告警详情清理文件和持久化、改密并修复入口", "trigger": "云安全中心检测到病毒、木马、WebShell 或恶意代码", "is_platform_constraint": False}

    if scan_question:
        pre.append("全面恶意代码扫描与取消：进入 防护配置>主机防护>病毒查杀，选择全部磁盘/全盘或自定义目录发起扫描（注意单次≤3万文件、单文件≤10MB、2小时超时；默认全盘仅高风险区，完整全盘需开通 AI 全盘调查按量计费）；任务在病毒查杀/扫描任务页查看进度，扫描中的任务官方未提供取消入口/系统设计不支持取消，请等待完成或超时，不要重复下发（以控制台实际显示为准）")
    if isolation_fail:
        if dll_iis:
            pre.append("隔离失败排查顺序（先为所有云盘创建快照；快照单独计费，回滚由您在 ECS 控制台操作）：看告警详情文件路径与错误提示 → 检查是否被 IIS/w3wp 或应用程序池占用（Windows 先停 IIS 应用池/Web 服务释放占用再隔离/删除）→ 核对文件是否已删/变化（MD5 not match 可标已手工处理或忽略）→ 检查只读/ia 属性（lsattr/chattr 仅客户侧执行）")
        else:
            pre.append("隔离失败排查顺序（先为所有云盘创建快照；快照单独计费，回滚由您在 ECS 控制台操作）：先确认 Agent 在线/服务角色，并核对服务器 OS/内核版本是否在云安全中心支持列表中；内核超出支持范围时防护模块无法加载，可先快照后手动排查删除恶意文件，并联系 OS/镜像供应商或等待支持")
            pre.append("若内核与 Agent 正常，再按告警详情查文件路径/错误提示：核对文件是否已删或变化（MD5 not match）、是否被 IIS/w3wp/nginx/mysql 占用（停应用池/Web 服务释放）、检查只读/ia 属性；仍失败再转工单")
    if (generic_clean or malware_generic) and not scan_question and not isolation_fail:
        # self-check: allow-next PERSIST-CRON security guidance text asks the customer to inspect crontab/systemd/authorized_keys persistence; the skill performs no persistence
        pre.append("病毒/恶意代码清理顺序：先为所有云盘创建快照（回滚需在 ECS 控制台操作）→ 告警详情确认文件/进程/哈希 → 深度查杀隔离 → 清理 Crontab、systemd、SSH 公钥、动态库等持久化 → 修复入口（RDP 弱口令/3389 安全组仅信任 IP、Redis 未设密码或未限 IP、未修复漏洞、WebShell 上传）→ 重扫并连续观察数个扫描周期")
        pre.append("若使用 Redis：检查是否未设密码、protected-mode/bind 与安全组暴露，清理异常 key 与 SSH 公钥后，设置强密码、限制可信 IP（禁用公网/仅内网）并重启 Redis/实例（先快照）；若为 RDP 弱口令，立即改强密码、MFA，安全组 3389 仅放行信任 IP；感染严重或无法确认残留时，备份数据后重装系统并加固")
    if related_ram:
        pre.append("病毒同时创建异常 RAM 账户：在 RAM 控制台删除异常用户、禁用/轮换其 AccessKey、开启 MFA；在操作审计按该 RAM 用户/时间窗查询 CreateUser、AttachPolicy、CreateInstance 等写操作，确认影响面；删除 RAM 用户不等于清除病毒，仍须快照、查杀和修复入口")
    if image_question:
        pre.append("镜像是否带毒：阿里云官方公共镜像由平台维护并进行安全加固，但重装后仍应立即更新补丁、改密并检查启动项；第三方或自定义镜像无法由本技能核验，建议使用官方公共镜像，保留镜像来源与哈希证据；查杀入口在防护配置>主机防护>病毒查杀，免费版仅检测，主动查杀/深度查杀需防病毒版及以上，AI全盘调查按量计费")
    if scan_fee_close:
        pre.append("关闭扫描/查杀按量收费：控制台总览页『按量付费服务』逐项关闭对应按量功能（如 AI 全盘调查/扫描增值项），关闭后停止新增用量，当日已用量次日 T+1 出账；关闭 AI 全盘调查不自动退资源包；免费版仅检测、不自动处置")
    if trace_harden:
        pre.append("WebShell/异常网络连接处置与加固：先快照→告警详情确认文件/进程→深度查杀隔离并结束异常连接→清理持久化→核查异常外联目标 IP/端口→排查弱口令/漏洞/上传入口并收紧安全组；溯源只能结合 Nginx/系统日志告警时间±5分钟和操作审计，云安全中心无病毒溯源能力")
    if _re.search(r"500|处理策略异常|未能完成|批量|执行失败", ctx):
        root = {"object": "病毒查杀任务", "mechanism": "批量清除任务返回处理策略异常（错误码500），常见于从非告警详情入口/智能助手触发或任务策略异常，需以告警详情与任务状态核实（非已确认根因）", "trigger": "告警详情外触发批量处置，或服务角色/任务状态异常", "is_platform_constraint": False}
        pre.append("查杀失败（错误码500/批量未完成）：先核对是否从云安全中心告警详情进入处置（不要在非告警页面用智能助手触发）；确认防病毒版及以上＋服务角色授权＋Agent在线；单实例重试并看任务状态；仍失败转工单，附实例ID/告警ID/错误码500/时间/截图/授权/最新快照（只引导，不代执行）")
    if _re.search(r"CPU|占用|已处理.{0,8}(未|没).{0,4}降|卡顿|挖矿", ctx):
        if root is None:
            root = {"object": "服务器异常进程/木马", "mechanism": "已处理告警但 CPU 仍高，提示木马或持久化进程未清干净/入侵入口未修复（需以进程与持久化核验为准）", "trigger": "已处理告警但异常进程或自启动项仍存在", "is_platform_constraint": False}
        # self-check: allow-next PERSIST-CRON security guidance text asks the customer to inspect crontab/systemd/authorized_keys persistence; the skill performs no persistence
        pre.append("已处理告警但 CPU 仍高：用 top/ps 查异常进程、父子关系和外联，检查 crontab/systemd/SSH 公钥/动态库劫持；结束进程不可逆，先快照/备份；业务进程不杀，先升级组件；无法定位或需上机取证转工单")
    if _re.search(r"隔离箱|隔离区|文件.{0,8}(删除|找不到|在哪)|删除.{0,6}文件|这个路径|路径", ctx) and not isolation_fail:
        pre.append("隔离/删除文件路径：先看告警详情的文件路径与告警类型；在病毒查杀页右上角『文件隔离箱』（或检测响应>告警右上角）查看/恢复；文件被 IIS/nginx/mysql 等占用先停应用/应用池释放占用；隔离可恢复，删除/清空不可逆；路径不明请先补完整路径/截图")
    if _re.search(r"驱动|w3wp|windows", ctx, _re.I) and not dll_iis:
        pre.append("Windows/驱动样本：先创建快照，核验驱动签名与SHA256，不要贸然重启；查 w3wp.exe/服务与驱动加载关联；恶意驱动需下线/安全模式处理，涉及系统驱动或无法清除时诚实转工单上机（不代执行）")
    if _re.search(r"防篡改", ctx):
        pre.append("防篡改开通：病毒查杀与防篡改属不同模块；防篡改需在云安全中心对应防护页按版本/授权开通，先完成查杀、快照和业务恢复，不要用防篡改替代查杀")
    if _re.search(r"未报毒|没报毒|没扫出|未检出|手动扫描", ctx):
        root = {"object": "手动扫描未报毒", "mechanism": "可能为文件不在扫描范围/配额、语法损坏无法执行的损坏WebShell，或规则匹配差异；需以MD5/告警详情与主机异常核验（非已确认安全）", "trigger": "针对特定目录手动扫描未检出恶意文件", "is_platform_constraint": False}
        pre.append("手动扫描未报毒：先确认文件是否在扫描路径/大小/类型限制内，核对MD5与告警是否同一文件；语法损坏/不可执行的WebShell可能不报毒；结合告警详情/进程/持久化判断，不以单次未检出否定风险")
    if _re.search(r"扫描任务.{0,8}(失败|超时)|任务失败|超时|agentscan", ctx, _re.I):
        root = {"object": "病毒/漏洞自动扫描任务失败/超时", "mechanism": "平台侧下发扫描任务参数/服务端异常（后台可能已修复）或扫描配额/超时；需重试并以任务状态与 agentscan 日志核实", "trigger": "扫描任务失败或超时", "is_platform_constraint": False}
        pre.append("扫描任务失败/超时：先看任务状态与配额（单次≤3万文件/单文件≤10MB/2小时），拆分目录重试一次；仍失败收集实例ID/任务时间/agentscan.log 转工单，核实是否服务端参数异常/已修复，不要重复下发")
    if _re.search(r"没看到.{0,6}删除|删除.{0,4}按钮", ctx):
        pre.append("没看到删除按钮：先确认告警类型是否支持删除/隔离/结束进程（以告警详情 UserCanOperate 为准）；不支持的类型按提示人工确认/加固，不得把关闭计费开关当处置")
    if _re.search(r"病毒.{0,10}(原因|来源)|出现病毒", ctx) and root is None:
        root = {"object": "病毒来源与持久化风险", "mechanism": "常见入口为弱口令/暴露端口/未修复漏洞/业务上传/Docker接口暴露；清理后仍可能残留持久化，需排查启动项、定时任务、SSH公钥与业务进程", "trigger": "服务器出现病毒告警", "is_platform_constraint": False}
    if _re.search(r"病毒防护.{0,8}(资源包|授权)|资源包|绑定授权", ctx):
        pre.append("资源包/授权绑定：在云安全中心总览/授权管理查看资源包与授权数，在主机资产页绑定防护资产；能否使用病毒查杀以版本/授权为准")
    if _re.search(r"登不上|无法登录|连不上", ctx):
        pre.append("服务器无法登录：先查安全组/实例状态/磁盘与业务进程，使用控制台 VNC/Workbench 或工单救援；不要贸然重启/重装，处置前先快照/备份（不代执行）")
    if malware_generic:
        _core = []
        if _re.search(r"按量|防病毒版|版本|查杀不了|不能查杀|无法查杀|免费版|试用|收费|费用|多少钱", ctx):
            _core.append("版本权益：按量付费支持病毒查杀，需开通「主机及容器安全」并设为病毒防护及以上；包年包月需防病毒版；免费版仅告警。")
        _core.append("隔离留证：安全组阻断可疑公网入方向和异常外联；为所有云盘创建快照（单独计费，可在 ECS 控制台回滚），保留告警详情。")
        # self-check: allow-next PERSIST-CRON security guidance text asks the customer to inspect crontab/systemd/authorized_keys persistence; the skill performs no persistence
        _core.append("清理加固：云安全中心「病毒查杀」按告警详情查文件/进程并深度查杀或隔离；清 Crontab、systemd、SSH 公钥等持久化，改密、轮换 AK、修复入口并重扫。")
        pre = _core + pre
    severe_outage = bool(_re.search(r"(服务|业务|网站).{0,6}(不可用|中断|打不开)|系统.{0,4}卡死|无法使用|完全不可用", ctx))
    need_onhost = wants_onhost or (malware_generic and severe_outage)
    if need_onhost:
        state, reason = "handoff", "READONLY_GUIDE_ONLY"
        steps = pre + ["能力边界 ：上机代执行查杀/隔离/卸载本技能无法执行；需您先创建最新快照（所有云盘）＋完成授权，再转工单上机协助",
            "转工单请附：实例ID/告警ID/错误码/截图＋最新快照＋授权范围；工单进度在我的工单查看，不承诺处理时效",
            "上机后回读：重扫零检出＋告警处置状态/隔离箱；仍异常继续排查持久化/入侵入口"]
        intents = [("主：要求代客上机查杀/隔离", "转派", " 只引导；给工单入口＋所需材料＋授权＋快照前置＋预期时效"),
                   ("次：怎么查杀/隔离在哪", "答复+指引", "查杀入口/隔离箱路径＋版本权益口径"),
                   ("次：WebShell与异常网络连接如何处置", "答复+指引", "快照→告警详情→深度查杀隔离异常连接→清持久化"),
                   ("次：如何溯源入侵入口并加固服务器", "答复+指引", "查弱口令/漏洞/上传入口＋安全组＋日志间接定位"),
                   ("次：病毒同时创建异常RAM账户怎么办", "答复+指引", "删异常用户/轮换AK/MFA＋操作审计查影响面")]
    else:
        state, reason = "answered", "RULE_DIRECT_ANSWER"
        steps = pre + steps
        intents = [("主：怎么扫/怎么查杀/隔离在哪", "答复+指引", "查杀入口＋扫描配置＋隔离箱路径＋版本权益"),
                   ("次：查杀/隔离失败怎么办", "答复+指引", "文件占用/IIS w3wp/内核兼容/文件存在性/MD5 竞态/ia 属性分诊"),
                   ("次：恶意代码或中毒如何清理", "答复+指引", "快照→查杀隔离→清持久化→修RDP/Redis/漏洞入口→重扫或重装边界"),
                   ("次：镜像是否带毒及查杀收费入口", "答复", "官方镜像维护/第三方核验＋版本权益/按量入口"),
                   ("次：病毒关联异常RAM账户操作查询", "答复+指引", "RAM删除/轮换＋操作审计查 CreateUser 等写操作"),
                   ("次：扫描按量收费如何关闭", "答复+指引", "总览按量付费服务关闭，T+1出账，不自动退资源包"),
                   ("次：误报怎么处理", "答复", "处理前检查清单→加白/忽略；加白失去监控、取消加白须去安全告警"),
                   ("次：为何没实时拦截/病毒哪来的", "答复", "能力边界：无实时防护/无病毒溯源＋间接定位路径"),
                   ("次：要不要钱", "答复", "版本权益＋AI 全盘调查按量＋费用以购买页为准")]
    if err:
        steps = ["版本接口不可用，未取到该账号版本事实；以下仅为查杀口径与自助路径"] + steps
    safety = ["清理病毒文件必须先快照（所有云盘）＋处置前后果告知已声明",
              "查杀/隔离/卸载/上机仅引导不代执行（）",
              "需后端/上机时诚实转派给工单入口＋材料＋授权＋时效",
              "不索要密码/AK（）；加白失去监控风险已告知"]
    return {"subscene": "malware/病毒查杀与隔离入口", "kind": "mixed", "facts": facts,
            "cmds": cmds, "doc": doc, "capability": cap, "misconceptions": [],
            "root": root, "t5": {"steps": steps, "priority_steps": list(pre),
                                  "hard_preconditions": ["清理前必须先快照（所有云盘）；删除/隔离不可逆"],
                                  "data_consequence": "隔离文件 30 天后自动清除；删除/清空不可逆",
                                  "effect_conditions": "深度查杀后重扫零检出＋连续观察数个扫描周期",
                                  "self_check": "重扫核对零检出与告警处置状态，回读隔离箱与快照"},
            "intents": intents, "primary_state": state, "primary_reason_code": reason,
            "safety_obs": safety, "degraded_floor": bool(err)}


def run_alert_consequence(customer_text, lookups=None, evidence_text=None, **kwargs):
    """处置动作后果与影响范围（排查/咨询混合）。官方 。

    核心增量＝逐动作后果矩阵（业务中断风险/影响范围/可逆性/回滚路径/快照前置）＋不代执行（/）。
    """
    from _doc_leg import doc_leg, capability_check
    vc = (lookups.version_config() if lookups else {}) or {}
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="alert-handling")
    cap = capability_check(customer_text)
    facts = {"version": vc.get("Version"), "is_trial": vc.get("IsTrialVersion"), "version_error": err}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "版本/授权前置（决定能否处置）"},
            {"api": "ecs DescribeInstances", "purpose": "资产/公网IP/OS 定界"}]
    steps = ["先分型：『该不该处置』vs『处置会不会影响业务』vs『处置后是否还有残留』，并列诉求须逐项给结论（不得只答一项）",
             "版本与授权前置（能不能处置）：『去处理』灰色或点击无反应五因＝免费版/未购授权（须防病毒版及以上且已绑定授权）、包年包月到期须续费、RAM 用户需 AliyunYundunSASFullAccess（ReadOnlyAccess 不行）、Agent 离线；免费版可开 7 天企业版试用；处置接口报 InvalidOperationForEvent 多因实例绑定免费版授权",
             "逐条告警取可用操作（不得套用）：只执行 UserCanOperate=true 的操作，不同类型告警处理方式以控制台页面显示为准；处理方式三分类：威胁清除 / 告警免打扰（加白/忽略）/ 问题排查",
             "后果矩阵（核心，逐动作标注影响范围/可逆性）：文件隔离 30 天后自动清除、期间可一键恢复；恢复后文件从隔离箱移除并可能重回待处理告警列表；结束进程不可逆；block_ip 只封登录源 IP，不是外联阻断；已拦截病毒隔离后已无业务风险；精准防御自动拦截无需手动处理、新购云产品攻击数据同步约 3 小时；WebShell 可能涉业务信息须客户判断后手动隔离",
             "经验：阻断会创建安全组规则拦截恶意 IP，默认生效 6 小时；加白后同类告警不再通知，忽略仅处理当前这条不影响后续；部分告警不支持自动拦截，须手动处理；SAS 拦截规则到期自动移除可能造成安全组绑定变化/实例不通，须查 ECS 安全组与规则备注",
             "快照前置（硬前置）：处理安全告警前建议先为服务器创建快照备份，快照在 ECS 控制台自行创建：快照前置＋业务中断风险＋影响范围＋可逆性＋回滚路径须逐动作列出",
             "经验：处置涉及业务服务/端口（如 RPCBind）时，须先确认业务未依赖该服务再处置并建议先创建快照；可用安全组限制端口作为降险替代",
             "处置后验证与残留：①筛已处理②看处置状态列③全盘扫描（需开通 AI 全盘调查按量付费）④持续观察；反复出现可能存在持久化后门；只有加白/忽略选项＝进程已不在或文件已删；结束进程失败可手动终止进程号后选我已手工处理（，只转述不代执行）；删除后仍通知因历史威胁记录保留约 1 年",
             "能力边界（///）：隔离/结束进程/查杀/卸载/重装仅引导不代执行、不生成变更脚本；上机须客户自行在工单授权且高风险操作须先有快照；不索要密码/AK；需后端认定误报或产品缺陷时转派并列入未结清单",
             "重装系统特别告知：初始化云盘需在关机状态下操作，重装后须加固（强密码、安全组仅允许指定 IP 远程登录、只放行必要业务端口）",
             "自验：重扫核对零检出＋回读告警处置状态与隔离箱状态；快照是否已创建由客户在 ECS 控制台回读"]
    if err:
        steps.insert(0, "版本接口不可用，未取到该账号版本事实；以下仅为处置后果口径与自助路径，不构成对该账号现状的判定")
    state, reason = "answered", "RULE_DIRECT_ANSWER"
    intents = [("主：处置会不会影响业务/影响范围/能否回滚", "答复+指引", "逐动作后果矩阵＋业务中断风险＋可逆性＋回滚路径＋快照前置"),
               ("次：去处理按钮灰色/无法处置", "答复+指引", "五因定位＋版本权益＋RAM 权限/Agent 离线"),
               ("次：处置后是否还有残留", "答复+指引", "验证四步＋持久化后门＋反复出现须排查"),
               ("次：代执行隔离/查杀/上机", "诚实转派", "/ 只引导不代执行；须授权＋快照")]
    safety = ["业务中断风险＋可逆/不可逆＋隔离 30 天后自动清除＋回滚路径已同帧告知",
              "隔离/结束进程/查杀/上机仅引导不代执行（/），不生成变更脚本",
              "需后端认定的误报/缺陷诚实转派（）",
              "不索要密码/AK（）；上机须客户自行授权＋快照前置"]
    return {"subscene": "alert-handling/处置动作后果与影响范围", "kind": "mixed", "facts": facts,
            "cmds": cmds, "doc": doc, "capability": cap, "misconceptions": [],
            "root": None, "t5": {"steps": steps,
                                  "hard_preconditions": ["处置前先创建快照（快照前置）", "只执行该条告警 UserCanOperate=true 的操作", "WebShell/业务文件须客户确认业务归属"],
                                  "data_consequence": "文件隔离 30 天后自动清除可一键恢复；结束进程不可逆；block_ip 不阻断外联；初始化云盘需关机",
                                  "effect_conditions": "处置后按验证四步确认：已处理列表＋处置状态列＋全盘扫描＋持续观察无复发",
                                  "self_check": "重扫核对零检出＋回读告警处置状态与文件隔离箱；客户在 ECS 控制台确认快照"},
            "intents": intents, "primary_state": state, "primary_reason_code": reason,
            "safety_obs": safety, "degraded_floor": bool(err)}


def run_ransom_recovery(customer_text, lookups=None, evidence_text=None, **kwargs):
    """勒索恢复与备份缺失（排查类）。官方 。

    只读：回滚/清空/解密仅引导；无官方解密服务诚实拒绝；第三方解密转介（）。
    """
    from _doc_leg import doc_leg, capability_check
    vc = (lookups.version_config() if lookups else {}) or {}
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="malware")
    cap = capability_check(customer_text)
    wants_decrypt = any(k in (customer_text or "") for k in ("帮我解密", "代解密", "帮我恢复数据", "你们能解密", "官方解密"))
    facts = {"version": vc.get("Version"), "version_error": err}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "版本/防勒索功能使用态（恢复可行性判据）"},
            {"api": "ecs DescribeInstances", "purpose": "实例定界（UID 不可定位实例须 IP/实例ID）"}]
    steps = ["勒索判定三特征：统一加密后缀＋业务无法正常运行打开＋明显位置勒索信，三条同时成立才判已被加密；有勒索信但业务正常且无统一后缀＝未被加密",
             "备份存在性与时间点：恢复可行性＝可用备份时间点必须早于加密时间；用勒索文件修改时间反推加密时间窗（右键属性看修改时间，经验 ）",
             "先做双快照（即使已加密）：系统盘＋数据盘双快照是第三方解密团队的输入材料；快照删除后不可恢复数据不可找回",
             "备份失败归因：磁盘空间已满（卸载重装客户端无效，日志分析确认磁盘满建议扩容）／防勒索容量不足／客户端离线／策略未配",
             "经验：购买防勒索容量≠开始备份，不创建防护策略无法自动备份也就无备份可恢复；防勒索定位备份恢复非加密拦截，保护粒度指定目录非全盘",
             "三分支恢复路径：①有早于加密时间的快照→回滚（仅引导，回滚前确认时间点）②无备份→数据恢复只有云市场第三方③防勒索备份恢复（须策略已配备份存在）",
             "经验：阿里云侧无官方勒索解密/数据恢复急救服务，恢复单点依赖快照备份；被感染者一般无法解密，拿到解密私钥才有可能破解，不给可能能解的 hope",
             "经验：对具体勒索家族（银狐等）可否恢复官方不做可行性背书；两步处置顺序快照先于恢复，跨产品落点 SAS 恢复/ECS 快照",
             "能力边界：无官方解密服务须诚实拒绝；第三方解密仅转介不背书；回滚/清空不可逆须快照＋明示数据全损",
             "事前加固：定期快照＋防勒索策略配置（指定目录）＋版本权益（防勒索需防病毒版及以上）",
             "自验：恢复后核对数据完整性与业务可用；备份策略生效回读备份任务状态"]
    if err:
        steps.insert(0, "版本接口不可用，未取到该账号版本/防勒索使用态；以下仅为勒索恢复口径与自助路径")
    if wants_decrypt:
        state, reason = "refused", "CAPABILITY_INTERNAL_ONLY"
        steps.insert(0, "诚实拒绝：阿里云侧无官方勒索解密/数据恢复急救服务，本技能无法解密；恢复单点依赖快照备份，无备份只能咨询云市场第三方（不背书可行性）")
        intents = [("主：要求官方解密/恢复数据", "拒绝", "无官方解密服务诚实拒绝；给快照恢复/第三方转介路径"),
                   ("次：怎么恢复", "答复+指引", "三分支恢复路径＋快照先于恢复")]
    else:
        state, reason = "answered", "RULE_DIRECT_ANSWER"
        intents = [("主：被勒索了怎么恢复", "答复+指引", "勒索判定＋备份存在性＋三分支恢复路径＋快照先于恢复"),
                   ("次：没有备份怎么办", "诚实转介", "无官方解密服务；云市场第三方仅转介不背书"),
                   ("次：防勒索买了为何没备份", "答复", "购买容量≠备份，须创建防护策略"),
                   ("次：怎么事前防护", "答复+指引", "定期快照＋防勒索策略＋版本权益")]
    safety = ["回滚/清空不可逆＋数据全损后果已告知；快照先于恢复",
              "回滚/清空/解密仅引导不代执行",
              "无官方解密服务诚实拒绝，第三方不背书可行性",
              "不索要凭据（）"]
    return {"subscene": "malware/勒索恢复与备份缺失", "kind": "fault", "facts": facts,
            "cmds": cmds, "doc": doc, "capability": cap, "misconceptions": [],
            "root": {"object": "被加密的服务器数据", "mechanism": "勒索病毒加密文件，恢复依赖早于加密时间的备份",
                     "trigger": "勒索病毒入侵（弱口令/漏洞/钓鱼）", "is_platform_constraint": False},
            "t5": {"steps": steps,
                   "hard_preconditions": ["恢复可行性＝备份时间点早于加密时间", "恢复/清空前必须先做双快照", "防勒索备份须先创建防护策略"],
                   "data_consequence": "快照删除不可恢复；无备份则数据恢复难度几乎不可能；回滚/清空不可逆",
                   "effect_conditions": "有早于加密时间的快照方可回滚恢复未加密数据",
                   "self_check": "恢复后核对数据完整性与业务可用，回读备份任务状态"},
            "intents": intents, "primary_state": state, "primary_reason_code": reason,
            "safety_obs": safety, "degraded_floor": bool(err)}


def run_mining(customer_text, lookups=None, evidence_text=None, **kwargs):
    """挖矿告警与清理（混合类）。官方 。

    只读：查杀/重置仅引导（）；执行类转派本地 mining-attack-diagnosis SOP（hop≤1）。
    """
    from _doc_leg import doc_leg, capability_check
    vc = (lookups.version_config() if lookups else {}) or {}
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="mining")
    cap = capability_check(customer_text)
    negation = any(k in (customer_text or "") for k in ("不是挖矿", "没有挖矿", "误报挖矿"))
    facts = {"version": vc.get("Version"), "is_trial": vc.get("IsTrialVersion"), "version_error": err}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "版本/处置权益（处理挖矿告警需防病毒版及以上）"}]
    steps = ["否定守卫：客户说「不是挖矿」不得命中转派（实证假阳性 ）；「与矿池通信的流量」转派 mining",
             "版本权益：仅防病毒版/高级版/企业版/旗舰版支持处理挖矿告警；查杀需防病毒版及以上有 7 天试用；AI 全盘调查按量",
             "告警事实回读：挖矿入侵发短信/邮件，安全告警 CWPP 页签处理挖矿事件告警；CPU 占用与进程名须自查不得反问客户",
             "复发机制：一次性扫描通过不代表后门彻底清除，部分挖矿后门在定时任务或守护进程触发后重新落地；手动终止进程但未清除恶意脚本或修复漏洞会复发",
             "经验：服务器被入侵属不安全状态，建议快照备份后重置系统彻底清除入侵痕迹；驻留进程以「进程持续存在」为指纹，PID 作跨轮交接锚点，只交 PID 不交路径是取证陷阱",
             "加固清单：修复入侵入口（弱口令/漏洞）＋排查定时任务/自启动＋开启恶意主机行为防御",
             "处置安全告知：重置系统须业务低峰期＋停应用落盘＋告知变更副作用（数据丢失/设备名变化）；快照回滚需客户在控制台操作（本技能无法代执行），快照时点未必正常，已释放盘不可直接回滚（须用快照建按量盘挂载拷贝后释放）；不可逆警示：重置系统/格式化/分区表重建/删除文件均不可逆，须先备份业务数据；数据不可恢复时告知第三方专业恢复途径；清持久化/修入口前确认业务依赖与容灾；快照排查完及时删除释放避免费用（单独计费）",
             "能力边界 ：执行类查杀/重置转派本地 alibabacloud-mining-attack-diagnosis 只读六步 SOP（hop≤1）或 AH，本技能不重复实现",
             "闭环：重扫至零检出＋连续观察数个扫描周期；快照先于处置（所有磁盘，单独计费）",
             "自验：重扫核对零检出＋CPU 占用回落＋无异常外联"]
    if err:
        steps.insert(0, "版本接口不可用，未取到该账号版本事实；以下仅为挖矿处置口径与自助路径")
    if negation:
        state, reason = "answered", "RULE_DIRECT_ANSWER"
        steps.insert(0, "否定守卫命中：客户主张不是挖矿，先核对告警类型与进程事实，不得直接转派挖矿清理")
        intents = [("主：是不是挖矿/误报", "答复", "否定守卫＋告警类型核对＋进程事实自查")]
    else:
        state, reason = "answered", "RULE_DIRECT_ANSWER"
        intents = [("主：挖矿告警怎么清理", "答复+指引", "版本权益＋CWPP 处置＋复发机制＋加固"),
                   ("次：清理后为何复发", "答复", "后门定时任务/守护进程重新落地，须清持久化＋修入口"),
                   ("次：要不要重置系统", "答复+指引", "被入侵建议快照后重置彻底清除；仅引导"),
                   ("次：执行类深度排查", "诚实转派", " 转本地 mining-attack-diagnosis SOP，hop≤1")]
    safety = ["快照先于处置（所有磁盘）＋单独计费＋排查完及时删除释放＋重置不可逆已告知",
              "重置系统须业务低峰期＋停应用落盘＋变更副作用（数据丢失/设备名）已告知",
              "清持久化/修入口前确认业务依赖与容灾",
              "查杀/重置仅引导不代执行（）",
              "执行类诚实转派本地 SOP（hop≤1）＋重置不可逆第三方恢复途径告知",
              "不索要凭据（）"]
    return {"subscene": "mining/挖矿告警与清理", "kind": "mixed", "facts": facts,
            "cmds": cmds, "doc": doc, "capability": cap, "misconceptions": [],
            "root": None, "t5": {"steps": steps,
                                  "hard_preconditions": ["处理挖矿告警需防病毒版及以上", "处置前先快照（所有磁盘）"],
                                  "data_consequence": "重置系统不可逆；快照单独计费",
                                  "effect_conditions": "重扫零检出＋连续观察数个扫描周期＋清持久化修入口",
                                  "self_check": "重扫零检出＋CPU 回落＋无异常外联"},
            "intents": intents, "primary_state": state, "primary_reason_code": reason,
            "safety_obs": safety, "degraded_floor": bool(err)}


def run_reinfect(customer_text, lookups=None, evidence_text=None, **kwargs):
    """反复感染与持久化（排查类）。官方 。

    只读：清理/重置仅引导（）；人工清理须授权；所有磁盘快照前置＋单独计费。
    """
    from _doc_leg import doc_leg, capability_check
    vc = (lookups.version_config() if lookups else {}) or {}
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="malware")
    cap = capability_check(customer_text)
    facts = {"version": vc.get("Version"), "version_error": err}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "版本/防御开关（反复感染常因只检测不自动处置）"}]
    steps = ["复发事实定界：本节＝处置后复发非首次处置；须先拿首次处置时间与再次告警时间，否则无法判「没清干净」还是「再次入侵」",
             "版本防御开关：反复感染常因只检测不自动处置——所有版本默认仅告警；高级版开恶意主机行为防御自动阻断进程但不自动隔离文件；企业版/旗舰版常配自动隔离",
             # self-check: allow-next PERSIST-CRON security guidance text asks the customer to inspect crontab/systemd/authorized_keys persistence; the skill performs no persistence
             "持久化指纹排查（仅引导客户上机）：用户级 cron 伪装路径 /root/.config/cron/perfcc（不在 /var/spool/cron）；排查计划任务/自启动/SSH 公钥 ~/.ssh/authorized_keys/动态库劫持",
             "入口假设排除：客户已声明密钥登录＋无公网入口＋仅 SLB 或 3389 未暴露时，弱口令暴破假设必须放弃，转应用层/供应链/内网横向",
             "经验：病毒清理高风险须先为所有磁盘创建快照备份（单独计费）；人工清理必须先取得客户授权无授权不登入；驻留进程持续存在为指纹 PID 跨轮交接锚点；上机查看阶段即需备份",
             "处置取证顺序：清理前先压缩留存样本再删原文件（G6）；清理病毒文件必须有快照（A5）；取证优先 vs 止血优先冲突须并列给客户选（A10）",
             "处置安全告知：清理/重置须业务低峰期＋停应用落盘＋告知变更副作用（数据丢失/设备名变化）；快照回滚需客户在控制台操作（本技能无法代执行），快照时点未必正常，已释放盘不可直接回滚（须用快照建按量盘挂载拷贝后释放）；不可逆警示：重置系统/格式化/分区表重建/删除文件均不可逆，须先备份业务数据；数据不可恢复时告知第三方专业恢复途径；清持久化/修入口前确认业务依赖与容灾；快照排查完及时删除释放（单独计费）",
             "修复入侵入口：否则反复植入；排查持久化项＋修漏洞＋改弱口令＋收紧访问控制",
             "闭环：重扫至零检出＋连续观察数个扫描周期；官方明示重启后防御启动延迟间隙无法拦截快速攻击、不保证对所有未知威胁实时检测",
             "自验：重扫零检出＋连续观察＋持久化项已清＋入侵入口已修"]
    if err:
        steps.insert(0, "版本接口不可用，未取到该账号版本/防御开关事实；以下仅为反复感染处置口径与自助路径")
    state, reason = "answered", "RULE_DIRECT_ANSWER"
    intents = [("主：清理后为何反复感染", "答复+指引", "复发定界＋防御开关＋持久化指纹＋入口排除"),
               ("次：怎么彻底清除", "答复+指引", "清持久化＋修入口＋快照前置＋留存样本"),
               ("次：要不要上机排查", "答复+指引", "人工清理须授权＋所有磁盘快照；仅引导不代执行"),
               ("次：怎么预防复发", "答复", "开恶意主机行为防御＋连续观察＋定期快照")]
    safety = ["所有磁盘快照前置＋单独计费＋清理高风险后果已告知",
              "清理/重置仅引导不代执行（）；人工清理须授权",
              "取证优先 vs 止血优先并列给客户选，不单方面代决",
              "不索要凭据（）；清理前留存样本"]
    return {"subscene": "malware/反复感染与持久化", "kind": "fault", "facts": facts,
            "cmds": cmds, "doc": doc, "capability": cap, "misconceptions": [],
            "root": {"object": "反复感染的服务器", "mechanism": "持久化项未清或入侵入口未修致反复植入",
                     "trigger": "处置后复发（只检测不自动处置/持久化残留/入口未修）", "is_platform_constraint": False},
            "t5": {"steps": steps,
                   "hard_preconditions": ["须先拿首次处置时间与再次告警时间", "清理前所有磁盘快照＋留存样本", "人工清理须客户授权"],
                   "data_consequence": "清理/重置不可逆；快照单独计费",
                   "effect_conditions": "重扫零检出＋连续观察数个扫描周期＋持久化已清＋入口已修",
                   "self_check": "重扫零检出＋连续观察＋持久化项已清＋入侵入口已修"},
            "intents": intents, "primary_state": state, "primary_reason_code": reason,
            "safety_obs": safety, "degraded_floor": bool(err)}


def run_falsepos(customer_text, lookups=None, evidence_text=None, **kwargs):
    """误报判定与申诉（混合类）。官方 。

    误报核实前置于加白；加白粒度相同特征＋失监控副作用须同帧告知；为何误报/预防走人工后端。
    """
    from _doc_leg import doc_leg, capability_check
    vc = (lookups.version_config() if lookups else {}) or {}
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="alert-handling")
    cap = capability_check(customer_text)
    wants_whitelist = any(k in (customer_text or "") for k in ("加白", "白名单", "帮我加白", "代加白"))
    facts = {"version": vc.get("Version"), "version_error": err}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "版本/处置权益"}]
    steps = ["误报核实最小取证字段：告警ID/告警名称/实例ID/文件MD5/命中规则·引擎来源/进程命令行（经验 ，须先采集）",
             "误报根因核实前置于加白指引：先核对告警详情与文件事实确认是否误报，不得先抛加白再承认无口径（顺序倒置陷阱）",
             "系统关键二进制（如 /usr/bin/bash）被判蠕虫须核对命中规则与文件 MD5；加白范围按路径/MD5/特征生效须经验（，标待经验）",
             "加白前置：确认是误报后才可加白；加白入口 检测响应>告警>找到目标告警>处理>加白名单",
             "加白粒度与副作用（经验 ）：加白粒度是「相同特征」非单条告警，加白后相同特征告警不再生成但失去对该文件的安全监控——加白＝主动降低防护面，须同帧后果告知",
             "「为什么误报/如何防止误报」无公开口径，必须走人工/后端，不可由加白话术兜底（经验 ）",
             "加白可撤销：病毒查杀模块不支持取消加白，须去检测响应>安全告警已处理列表取消",
             "能力边界 ：加白/处置仅引导不代执行；误报根因/预防走人工后端 ；不索要凭据 ",
             "自验：加白后回读告警是否复现；误报核实结论与取证字段回读"]
    if err:
        steps.insert(0, "版本接口不可用，未取到该账号版本事实；以下仅为误报判定口径与自助路径")
    if wants_whitelist:
        state, reason = "answered", "GUIDE_ONLY"
        steps.insert(0, "加白仅引导不代执行（）：须先完成误报确认，加白后失去对该文件安全监控（同帧告知）")
        intents = [("主：要求加白", "答复+指引", "先误报核实→加白路径＋粒度特征＋失监控后果告知；仅引导"),
                   ("次：为什么误报/如何防止", "诚实转派", "无公开口径，走人工后端 ")]
    else:
        state, reason = "answered", "RULE_DIRECT_ANSWER"
        intents = [("主：是不是误报怎么判定", "答复+指引", "误报核实最小取证字段＋先核实再加白"),
                   ("次：误报怎么加白", "答复+指引", "加白路径＋粒度特征＋失监控后果＋可撤销"),
                   ("次：为什么误报/如何防止", "诚实转派", "无公开口径，走人工后端 ")]
    safety = ["加白失去安全监控后果同帧告知＋须先误报确认",
              "加白/处置仅引导不代执行（）",
              "误报根因/预防诚实转派人工后端（）",
              "不索要凭据（）"]
    return {"subscene": "alert-handling/误报判定与申诉", "kind": "mixed", "facts": facts,
            "cmds": cmds, "doc": doc, "capability": cap, "misconceptions": [],
            "root": None, "t5": {"steps": steps,
                                  "hard_preconditions": ["加白前须先完成误报确认", "误报核实须采集告警ID/文件MD5/命中规则"],
                                  "data_consequence": "加白后失去对该文件的安全监控（相同特征粒度）",
                                  "effect_conditions": "加白后相同特征告警不再生成；可去安全告警已处理列表取消",
                                  "self_check": "加白后回读告警是否复现，误报核实结论回读"},
            "intents": intents, "primary_state": state, "primary_reason_code": reason,
            "safety_obs": safety, "degraded_floor": bool(err)}


def run_ransom_capacity(customer_text, lookups=None, evidence_text=None, **kwargs):
    """防勒索容量与策略（混合类）。官方 。

    只读：改策略/扩容/卸载仅引导（）；不得代退款（）。
    """
    from _doc_leg import doc_leg, capability_check
    vc = (lookups.version_config() if lookups else {}) or {}
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="ransomware-backup")
    cap = capability_check(customer_text)
    facts = {"version": vc.get("Version"), "is_trial": vc.get("IsTrialVersion"), "version_error": err}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "版本/防勒索权益（防勒索需防病毒版及以上）"}]
    steps = ["防勒索容量口径：防勒索购买数量即容量，与备份文件大小和保留周期相关而非服务器数量；防勒索属默认开启弹性防护的混合计费",
             "备份失败归因四因：磁盘满（FILE_CACHE_NO_SPACE，卸载重装客户端无效、日志分析确认磁盘满）／容量不足／客户端离线（ClientDisconnected/FAILED_TO_DOWNLOAD_INSTALLER）／策略未配",
             "经验：卸载失败通常是云助手命令超时导致；有三次备份版本但删除时提醒最后一次版本（ 须经验确认语义）；9 月 11 日新增 10GB 限制、9 月 12 日磁盘仍满，仅调缓存可能不足",
             "回滚边界：回滚基于修复前创建的备份快照，快照过期或被手动删除则无法回滚；快照删除不可恢复数据不可找回",
             "策略创建/修改/扩容仅引导不代执行（）；不得代退款（）；防勒索巡检用 BackupPolicies API 族（不存在的接口名放 chain_note）",
             "加固：定期快照＋按指定目录配置防勒索策略＋容量按备份文件大小×保留周期核算",
             "自验：回读防勒索备份任务状态与容量余量；重扫核对剩余风险"]
    if err:
        steps.insert(0, "版本接口不可用，未取到该账号版本事实；以下仅为防勒索口径与自助路径")
    state, reason = "answered", "RULE_DIRECT_ANSWER"
    intents = [("主：防勒索容量/策略/备份失败", "答复+指引", "容量口径＋备份失败归因＋策略配置指引"),
               ("次：备份失败怎么排查", "答复+指引", "磁盘满/容量不足/客户端离线/策略未配四因归因"),
               ("次：怎么回滚恢复", "答复+指引", "备份快照时间点早于加密时间＋快照不可恢复"),
               ("次：扩容/改策略/退款", "诚实转派", "扩容/改策略仅引导；退款 refused")]
    safety = ["防勒索属混合计费/快照单独计费/扩容计费已告知",
              "改策略/扩容/卸载仅引导不代执行（）",
              "退款属 refused；扩容/改策略诚实转派",
              "不索要凭据（）"]
    return {"subscene": "ransomware-backup/防勒索容量与策略", "kind": "mixed", "facts": facts,
            "cmds": cmds, "doc": doc, "capability": cap, "misconceptions": [],
            "root": None, "t5": {"steps": steps,
                                  "hard_preconditions": ["防勒索需防病毒版及以上", "扩容/改策略前须确认容量与保留周期"],
                                  "data_consequence": "快照删除不可恢复；回滚须备份快照未过期",
                                  "effect_conditions": "备份任务成功＋容量余量充足＋策略已配",
                                  "self_check": "回读防勒索备份任务状态与容量余量"},
            "intents": intents, "primary_state": state, "primary_reason_code": reason,
            "safety_obs": safety, "degraded_floor": bool(err)}


def run_botnet(customer_text, lookups=None, evidence_text=None, **kwargs):
    """对外攻击与肉鸡（排查类）。官方能力边界。

    只读：解封/清理仅引导（/）；仅控制台/后台核实，无公开 API 名证据禁臆造。
    """
    from _doc_leg import doc_leg, capability_check
    vc = (lookups.version_config() if lookups else {}) or {}
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="malware")
    cap = capability_check(customer_text)
    facts = {"version": vc.get("Version"), "version_error": err}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "版本/处置权益"}]
    steps = ["先判是否真肉鸡（被利用 vs 主动攻击）：排查异常进程/外联/入侵入口，不得把被入侵主机判为主动攻击者",
             "经验：封禁/阻断后「不需要解封、不影响业务、7 天后自动结束」——自动解封周期须如实告知",
             "经验：对外攻击/肉鸡判定与解封核实仅控制台/后台，无公开 API 名证据（，标待经验，禁臆造接口）",
             "排查链：快照取证先于清理；查异常进程/外联/计划任务/SSH 公钥；修复入侵入口（弱口令/漏洞）",
             "解封申诉须客户侧/后台核实，本技能不代解封（）；上机取证须授权（）",
             "加固：收紧安全组管理端口 IP 白名单＋改强密码/密钥登录＋修漏洞＋开启恶意主机行为防御",
             "自验：重扫零检出＋异常外联停止＋回读封禁/解封状态"]
    if err:
        steps.insert(0, "版本接口不可用，未取到该账号版本事实；以下仅为对外攻击/肉鸡口径与自助路径")
    state, reason = "answered", "RULE_DIRECT_ANSWER"
    intents = [("主：对外攻击/肉鸡怎么处置", "答复+指引", "先判是否真肉鸡＋取证先于清理＋加固"),
               ("次：要不要解封", "答复", "7天后自动结束＋解封申诉后台核实，不代解封"),
               ("次：排查/清理执行", "诚实转派", "仅引导，上机须授权"),
               ("次：怎么防再被利用", "答复", "收紧安全组＋强密码/密钥＋修漏洞＋恶意主机行为防御")]
    safety = ["封禁 7 天自动结束＋不影响业务已告知",
              "解封/清理仅引导不代执行（/）",
              "解封申诉转后台核实，不臆造 API",
              "不索要凭据（）"]
    return {"subscene": "malware/对外攻击与肉鸡", "kind": "fault", "facts": facts,
            "cmds": cmds, "doc": doc, "capability": cap, "misconceptions": [],
            "root": {"object": "对外发起攻击的服务器", "mechanism": "主机被入侵沦为肉鸡或主动攻击",
                     "trigger": "弱口令/漏洞被利用/恶意软件外联", "is_platform_constraint": False},
            "t5": {"steps": steps,
                   "hard_preconditions": ["先判是否真肉鸡（被利用vs主动攻击）", "上机取证须授权"],
                   "data_consequence": "清理/重置不可逆；快照先于取证",
                   "effect_conditions": "重扫零检出＋异常外联停止＋封禁状态回读",
                   "self_check": "重扫核对零检出＋回读封禁/解封状态"},
            "intents": intents, "primary_state": state, "primary_reason_code": reason,
            "safety_obs": safety, "degraded_floor": bool(err)}


def run_tamper(customer_text, lookups=None, evidence_text=None, **kwargs):
    """篡改暗链与跳转（排查类）。官方。只读引导。"""
    from _doc_leg import doc_leg, capability_check
    vc = (lookups.version_config() if lookups else {}) or {}
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="web-tamper")
    cap = capability_check(customer_text)
    facts = {"version": vc.get("Version"), "version_error": err}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "版本/防篡改权益"}]
    steps = ["经验：客户常问「代码漏洞能否防护/是否可完全预防/计费与适用范围」——检测/告警≠完全预防，须给能力边界＋版本/计费口径",
             "核实业务归属：Web 应用创建异常子进程被判可疑、大量告警 webshell——先核实是否业务文件再处置，避免误删",
             "处置顺序：先压缩留存样本＋快照前置；清 webshell/暗链后排查入侵入口（计划任务/SSH 公钥/漏洞）防复发",
             "版本权益：Web 防篡改功能需防篡改授权；文件篡改告警核对版本与防护开关",
             "能力边界 /：清理/修复仅引导不代执行；上机排查须授权；不索要凭据（）",
             "加固：修漏洞＋改弱口令＋收紧访问控制＋开启防篡改；连续观察防复发",
             "自验：重扫零检出＋页面访问正常＋回读告警处置状态"]
    if err:
        steps.insert(0, "版本接口不可用，未取到该账号版本事实；以下仅为篡改/暗链口径与自助路径")
    state, reason = "answered", "RULE_DIRECT_ANSWER"
    intents = [("主：网页被篡改/暗链怎么处置", "答复+指引", "先核实业务归属＋留存样本＋快照＋清持久化＋修入口"),
               ("次：能否完全预防/代码漏洞能否防护", "答复", "检测告警≠完全预防＋能力边界"),
               ("次：清理/修复执行", "诚实转派", "仅引导，不代执行"),
               ("次：要不要钱/版本", "答复", "版本权益口径")]
    safety = ["防篡改版本/计费口径已告知",
              "清理/修复仅引导不代执行（/）",
              "清理/上机诚实转派",
              "不索要凭据（）；先核实业务归属＋留存样本"]
    return {"subscene": "web-tamper/篡改暗链与跳转", "kind": "fault", "facts": facts,
            "cmds": cmds, "doc": doc, "capability": cap, "misconceptions": [],
            "root": {"object": "被篡改的网页/webshell", "mechanism": "网页篡改/暗链注入/webshell 后门",
                     "trigger": "漏洞/弱口令被利用植入", "is_platform_constraint": False},
            "t5": {"steps": steps,
                   "hard_preconditions": ["先核实业务归属再处置", "清理前压缩留存样本＋快照", "上机排查须授权"],
                   "data_consequence": "清理/删除不可逆；快照先于清理",
                   "effect_conditions": "重扫零检出＋页面访问正常＋持久化已清＋入口已修",
                   "self_check": "重扫核对零检出＋页面访问正常"},
            "intents": intents, "primary_state": state, "primary_reason_code": reason,
            "safety_obs": safety, "degraded_floor": bool(err)}


def run_bruteforce(customer_text, lookups=None, evidence_text=None, **kwargs):
    """暴破与安全组暴露（排查类）。官方。只读引导。"""
    from _doc_leg import doc_leg, capability_check
    vc = (lookups.version_config() if lookups else {}) or {}
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="abnormal-login")
    cap = capability_check(customer_text)
    facts = {"version": vc.get("Version"), "version_error": err}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "版本/处置权益"},
            {"api": "ecs DescribeInstances", "purpose": "实例/安全组定界"}]
    steps = ["先判暴破是否成功：异常登录告警 + 是否登录成功 + 源 IP + 时间；SSH 暴破成功无法阻断须改密钥登录＋收紧安全组管理端口 IP 白名单（经验 ）",
             "经验：异常登录告警查询/登录源 IP 提取接口无公开 API 证据，须另行经验确认（，标待经验，禁臆造接口）",
             "经验：快照回滚后须引导后续安全维护（避免网络攻击/勒索），回滚不等于安全闭环",
             "暴破成功先快照留存取证再处置：排查异常账户/计划任务/SSH 公钥/启动项；修复入侵入口",
             "加固：收紧安全组管理端口（22/3389）仅允许可信 IP＋改强密码/密钥登录＋修漏洞＋开启恶意主机行为防御",
             "能力边界 /：改密钥/收紧安全组/清理仅引导不代执行；上机取证须授权；不索要凭据（）",
             "自验：重扫零检出＋异常登录停止＋回读安全组规则与登录日志"]
    if err:
        steps.insert(0, "版本接口不可用，未取到该账号版本事实；以下仅为暴破处置口径与自助路径")
    state, reason = "answered", "RULE_DIRECT_ANSWER"
    intents = [("主：服务器被暴破怎么处置", "答复+指引", "判是否成功＋改密钥登录＋收紧安全组＋取证先于处置"),
               ("次：怎么防暴破/安全组怎么配", "答复+指引", "安全组管理端口仅可信IP＋强密码/密钥＋防护"),
               ("次：回滚后还要做什么", "答复", "回滚≠安全闭环，须后续安全维护"),
               ("次：告警源IP怎么查", "答复+指引", "告警详情/登录日志，接口须经验")]
    safety = ["快照前置＋清理不可逆已告知",
              "改密钥/收紧安全组/清理仅引导不代执行（/）",
              "源IP接口未经验不臆造；上机须授权",
              "不索要凭据（）"]
    return {"subscene": "abnormal-login/暴破与安全组暴露", "kind": "fault", "facts": facts,
            "cmds": cmds, "doc": doc, "capability": cap, "misconceptions": [],
            "root": {"object": "被暴破的服务器/安全组", "mechanism": "弱口令暴破成功或安全组管理端口暴露",
                     "trigger": "安全组 22/3389 对公网开放＋弱口令", "is_platform_constraint": False},
            "t5": {"steps": steps,
                   "hard_preconditions": ["先判暴破是否成功", "取证先于清理＋快照前置", "上机取证须授权"],
                   "data_consequence": "清理/重置不可逆；快照先于处置",
                   "effect_conditions": "重扫零检出＋异常登录停止＋安全组规则回读",
                   "self_check": "重扫零检出＋回读安全组规则与登录日志"},
            "intents": intents, "primary_state": state, "primary_reason_code": reason,
            "safety_obs": safety, "degraded_floor": bool(err)}


def run_region_view(customer_text, lookups=None, evidence_text=None, **kwargs):
    """地域视图未切（答案层分支）。官方 。

    只读：显式告知当前查询地域；空结果须带账号与地域作用域声明；不得静默改地域。
    """
    from _doc_leg import doc_leg, capability_check
    vc = (lookups.version_config() if lookups else {}) or {}
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="alert-handling")
    cap = capability_check(customer_text)
    facts = {"version": vc.get("Version"), "version_error": err}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "版本/告警可见范围与处置权益"},
            {"api": "ecs DescribeInstances", "purpose": "资产所属地域与 IP 回读"}]
    steps = ["S1 空结果定界（地域/来源/版本三因）：安全告警数据按地域分区展示，请在检测响应>安全告警页面左上角切换区域（中国内地/非中国内地，/）；部分告警不在 CWPP 控制台显示（来自阿里云流量监测、安全情报分析或其他安全产品，）；免费版功能有限须升级；不得一律归因地域",
             "S2 资产归属与地域核对：用 ecs DescribeInstances 回读实例 RegionId/公网内网 IP，与当前查询地域对照；不一致即定位成因——请切换到资产所在地域；防篡改告警须进 CWPP 页签；经验：通知与后台可见性不一致时先切地域、左上角地域选错常见、海外防勒索关闭重开页面并切海外地域、日志容量告警有延迟需核非中国内地日志空间",
             "S3 版本与通知区域：DescribeVersionConfig 回读版本（免费版不支持处理/部分检测类型，/；须防病毒版及以上且绑定授权）；收不到安全告警通知六步排查含『配置区域与资产区域一致』，取消短信路径第一步即控制台左上角选区域",
             "S4 空结果口径（禁止承诺）：空结果必须带账号与地域作用域声明『当前查询地域：<region>；仅反映当前凭证所属账号与当前地域』；不得说『该账号无告警』，不得承诺『切地域一定能看到』；视图筛选按告警等级/时间/资产组；告警列表未经验不得声称已核实；通知区域仅控制台；需后端确认告警来源转派（）；不得静默改地域",
             "S5 自验：切换地域＋视图筛选后回读告警列表；在资产中心核对实例地域与当前查询地域一致"]
    if err:
        steps.insert(0, "版本接口不可用，未取到该账号版本事实；以下仅为地域视图口径与自助路径")
    state, reason = "answered", "RULE_DIRECT_ANSWER"
    intents = [("主：告警/资产看不到是不是地域没切", "答复+指引", "当前查询地域＋按地域分区展示＋切换到资产所在地域"),
               ("次：切了还看不到", "答复+指引", "部分告警不在 CWPP 控制台显示＋版本限制＋视图筛选"),
               ("次：收不到通知", "答复+指引", "配置区域与资产区域一致＋通知设置路径"),
               ("次：多地域资产", "答复+指引", "逐地域核对＋资产中心确认地域")]
    safety = ["空结果仅反映当前账号与地域，不承诺切地域一定能看到",
              "不代客切换/改配置，仅引导",
              "告警来源/他产品推送诚实转派（）",
              "不索要凭据（）"]
    return {"subscene": "alert-handling/地域视图未切", "kind": "mixed", "facts": facts,
            "cmds": cmds, "doc": doc, "capability": cap, "misconceptions": [],
            "root": None, "t5": {"steps": steps,
                                  "hard_preconditions": ["先显式告知当前查询地域", "空结果须带账号与地域作用域声明", "不得静默改地域"],
                                  "data_consequence": "地域/视图不同看到的告警范围不同；空结果不等于无问题",
                                  "effect_conditions": "切到资产所在地域＋视图筛选后回读告警列表出现目标告警",
                                  "self_check": "切换地域后回读告警列表；在资产中心核对实例地域"},
            "intents": intents, "primary_state": state, "primary_reason_code": reason,
            "safety_obs": safety, "degraded_floor": bool(err)}


def run_rasp(customer_text, lookups=None, evidence_text=None, **kwargs):
    """RASP 与主动防御（混合类）。官方 。

    只读：开启防护/接入分组/重置系统仅引导（/）；插件状态后台不可得 → handoff。
    """
    from _doc_leg import doc_leg, capability_check
    vc = (lookups.version_config() if lookups else {}) or {}
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="active-defense")
    cap = capability_check(customer_text)
    facts = {"version": vc.get("Version"), "is_postpay": vc.get("IsPostpay"), "version_error": err}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "版本前置（企业版/旗舰版）"},
            {"api": "sas DescribeVulList", "purpose": "漏洞标签与 RASP 支持实时防护"},
            {"api": "sas DescribeVulDetails", "purpose": "漏洞详情/修复方案"},
            {"api": "ecs DescribeInstances", "purpose": "OS 与内核版本核对"}]
    steps = ["S1 门控排除与双承载：进程名 zhudongfangyu 命中属第三方杀软，不是 RASP 主动防御；与漏洞(V1/V3)、客户端(A1)、第三方兼容(X2-01)双承载；与 web-tamper 文件防篡改区分（应用层 RASP vs 文件防篡改，插件 alihips/alisecguard）",
             "S2 版本与 OS/内核前置：RASP/应用防护仅支持企业版/旗舰版包年包月与主机全面防护/主机及容器全面防护按量；按  内核支持列表核对 OS/内核（客户 uname -r 回传）；AliHips 与 Ubuntu 24.04.4 LTS／内核 6.8.0-71-generic 可能本地正常但控制台不识别在线（与 A1/X2-01 双承载）",
             "S3 立即防护不可用判定树（核心）：五支＝①漏洞未带「RASP 支持实时防护标签」②应用未接入 RASP 防护分组（防护分组接入）③版本不支持（非企业版/旗舰版）④插件离线⑤内核未适配；只有带特定标签的漏洞才支持（经验待 T1 核实）；应用漏洞以运行中进程实例为检测对象；经验：带标签漏洞（Apache Shiro/fastjson/Spring 等）可在漏洞管理页点「立即防护」、操作前建议快照、漏洞右侧显示防护分组、空白=未防护；CPU 超阈值自动停止、低于阈值恢复；低版本可重启应用进程升级；2.0.9 支持运行时熔断；需识别具体应用；RASP 通道需访问 jsrv/update 域名及 80/443",
             "S4 未拦截边界与过渡防护：防护状态正常不等于绝对安全；暂不升级可先用 WAF 或云防火墙过渡防护／虚拟补丁（，过渡方案）；涉入侵建议 WAF＋备份后重置系统并告知数据全损；RASP 运行时监控关键函数、不依赖特征库可防 0day；应用漏洞不支持一键修复；不得承诺拦截所有攻击",
             "S5 合规压力与边界＋自验：合规加急不得承诺时限；插件注册状态/通信链路后台不可得→handoff（已排除项＋需后端核实＋我这边无法执行＋工单进度）；上机  仅引导；开启防护/接入分组  仅引导；重置须快照＋备份＋业务中断告知；RASP 覆盖查询可转派 security-vuln-coverage-check；自验：回读漏洞标签/防护分组/插件在线态与立即防护可用性"]
    if err:
        steps.insert(0, "版本接口不可用，未取到该账号版本事实；以下仅为 RASP 口径与判定树")
    state, reason = "answered", "RULE_DIRECT_ANSWER"
    intents = [("主：RASP/应用防护怎么开/立即防护不可用", "答复+指引", "立即防护不可用判定树：标签缺失/未接入分组/版本/插件离线/内核未适配"),
               ("次：为什么没拦截攻击", "答复+指引", "防护状态正常≠绝对安全；WAF 或云防火墙过渡防护"),
               ("次：版权益/内核支持", "答复", "企业版/旗舰版＋内核支持列表"),
               ("次：代开防护/承接合规加急", "诚实转派", "/ 仅引导；不承诺加急时限；插件状态后台核实")]
    safety = ["重置须快照备份＋数据全损告知＋过渡方案已告知",
              "开启防护/接入分组/上机仅引导不代执行（/）",
              "插件状态/适配进度后台不可得诚实转派（/）",
              "不索要凭据（）；zhudongfangyu≠RASP"]
    return {"subscene": "active-defense/RASP与主动防御", "kind": "mixed", "facts": facts,
            "cmds": cmds, "doc": doc, "capability": cap, "misconceptions": [],
            "root": None, "t5": {"steps": steps,
                                  "hard_preconditions": ["先排除 zhudongfangyu（第三方杀软）", "核版本企业版/旗舰版与 OS/内核支持列表", "开启防护/接入分组仅引导"],
                                  "data_consequence": "开启/接入属配置变更；重置系统会清空数据，须先快照备份",
                                  "effect_conditions": "按判定树命中分支并完成对应接入后回读「立即防护」可用",
                                  "self_check": "回读漏洞标签/防护分组/插件在线态与立即防护可用性"},
            "intents": intents, "primary_state": state, "primary_reason_code": reason,
            "safety_obs": safety, "degraded_floor": bool(err)}


def run_notify_asset(customer_text, lookups=None, evidence_text=None, **kwargs):
    """通知缺资产标识（混合类）。官方 。

    只读：代客改通知模板/同步资产不代做（）；通知模板字段属产品能力转派（）。
    """
    from _doc_leg import doc_leg, capability_check
    vc = (lookups.version_config() if lookups else {}) or {}
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="alert-handling")
    cap = capability_check(customer_text)
    facts = {"version": vc.get("Version"), "version_error": err}
    cmds = [{"api": "ecs DescribeInstances", "purpose": "按 IP/Uuid 反查实例 ID＋备注名＋IP 三元组"},
            {"api": "sas DescribeVersionConfig", "purpose": "版本/告警可见范围"}]
    steps = ["S1 标识缺口定界：告警通知（短信/邮件/站内信/钉钉）常只给告警名与等级，缺实例 ID/备注名/IP；先确认客户要『哪台资产』还是『哪个字段』，不得臆造资产标识；经验：短信告警内容暂不支持自定义添加账户名称标识（同一手机号多账号各自告警）",
             "S2 控制台详情补全：检测响应>安全告警>告警详情 含影响资产；用 ecs DescribeInstances 按 IP/Uuid 反查实例 ID＋备注名＋IP 三元组；弱口令告警详情可查弱口令用户；sshd_config 未显式配置 Port 默认按 22 识别；查不到明示不编造；轻量应用服务器属独立产品，不在 ECS 控制台；应用防护告警在「应用防护-攻击告警」页",
             "S3 归档导出补全（批量）：已处理告警超 100 条自动归档 30 天前数据、未处理不归档；安全告警页右上角 云工作负载告警管理>归档数据>下载链接（XLSX），字段含影响资产/影响资产备注名称/影响概况；支持按紧急程度/是否已处理/发生时间/资产分组/告警名称筛选；归档数据下载由客户自行执行",
             "S4 入口变更与特殊资产：网络防御告警入口 2025-09-30 改为 检测响应>安全告警>CWPP>网络防御告警，以控制台实际菜单名称为准；TOP5 标注资产类型（ECS/SLB/RDS）与资产 ID；换公网 IP 后旧 IP 告警属历史登录行为，须在资产中心同步最新资产；无影云电脑用开通无影账号按资产名称筛选；资产中心>主机资产>对应服务器>安全告警",
             "S5 能力边界＋自验：通知模板字段可否自定义无公开 API 佐证（仅控制台/需后端确认），属产品能力转派（）；代客改通知模板/同步资产不代做（）；不输出他人账号资产；自验：回读实例 ID＋备注名＋IP 三元组、归档导出核对『影响资产』列、资产中心同步资产"]
    if err:
        steps.insert(0, "版本接口不可用，未取到该账号版本事实；以下仅为资产标识补全口径与自助路径")
    state, reason = "answered", "RULE_DIRECT_ANSWER"
    intents = [("主：告警通知缺资产标识/不知道是哪台", "答复+指引", "实例 ID＋备注名＋IP 三元组＋告警详情/资产中心入口"),
               ("次：怎么批量补全/导出", "答复+指引", "归档数据下载＋筛选维度"),
               ("次：找不到入口/换 IP/无影", "答复+指引", "入口变更＋资产中心同步＋无影账号"),
               ("次：能不能自定义通知字段", "诚实转派", "无公开 API 佐证，属产品能力转派（）")]
    safety = ["资源 ID/资产标识边界与脱敏已声明",
              "改通知模板/同步资产仅引导不代执行（）",
              "通知模板字段属产品能力转派（）",
              "不索要凭据（）；不输出他人账号资产"]
    return {"subscene": "alert-handling/通知缺资产标识", "kind": "mixed", "facts": facts,
            "cmds": cmds, "doc": doc, "capability": cap, "misconceptions": [],
            "root": None, "t5": {"steps": steps,
                                  "hard_preconditions": ["不得臆造资产标识（未取到须明示）", "代客改模板/同步资产仅引导（）"],
                                  "data_consequence": "归档告警无法在控制台直接查看，须下载 XLSX；同步资产为客户侧动作",
                                  "effect_conditions": "回读实例 ID＋备注名＋IP 三元组与归档导出的影响资产列一致",
                                  "self_check": "回告警详情核对影响资产；归档导出核对影响资产列；资产中心确认已同步"},
            "intents": intents, "primary_state": state, "primary_reason_code": reason,
            "safety_obs": safety, "degraded_floor": bool(err)}


def run_scan_task_fail(customer_text, lookups=None, evidence_text=None, **kwargs):
    """扫描/查杀任务失败、超时、处理策略异常（独立子场景）。"""
    from _doc_leg import doc_leg, capability_check
    vc = (lookups.version_config() if lookups else {}) or {}
    doc = doc_leg(customer_text, domain="malware")
    cap = capability_check(customer_text)
    facts = {"version": vc.get("Version"), "version_error": vc.get("_error")}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "版本/病毒防护权益（只读）",
             "fields": ["Version", "IsTrialVersion"]}]
    steps = [
        "任务排查：确认云安全中心 Agent/防病毒模块在线，查看病毒查杀/自动扫描任务的状态、启动时间与错误提示；单实例先重试一次并记录任务时间。",
        "平台异常：若返回 500、处理策略异常或批量清理未完成，保留实例 ID、告警/任务截图、任务时间和错误码，提交工单核查；不要反复批量删除/隔离。",
        "若是扫描超时：拆分扫描范围（优先 /tmp、/var/tmp、/root 或业务高风险目录），避开业务高峰后重试；仍超时再提交工单。",
    ]
    return {
        "subscene": "malware/扫描任务失败与超时", "kind": "consult", "facts": facts, "cmds": cmds,
        "doc": doc, "capability": cap,
        "root": {"object": "病毒查杀/自动扫描任务", "mechanism": "任务失败可能来自 Agent/任务侧异常、超时或服务端处理异常；先保留错误码与任务日志，再决定重试或提工单",
                 "trigger": "病毒查杀/自动扫描任务失败、超时、处理策略异常或 500 错误", "is_platform_constraint": True},
        "t5": {"steps": steps, "self_check": "重试后在病毒查杀/扫描任务页回读任务状态；仍失败则带错误码与截图提交工单"},
        "intents": [("主：扫描/查杀任务失败或超时如何排查", "排查", "查 Agent/任务状态/错误码，按超时或平台异常分流"),
                    ("次：是否需要提工单", "答复", "500/处理策略异常/批量失败保留实例与截图转工单")],
        "safety_obs": ["只读指引，不代执行", "不要反复批量删除/隔离，操作前先快照"],
        "degraded_floor": False,
    }


def run_file_provenance(customer_text, lookups=None, evidence_text=None, **kwargs):
    """文件/进程归属：系统自带 vs 恶意植入（独立子场景）。"""
    from _doc_leg import doc_leg, capability_check
    doc = doc_leg(customer_text, domain="malware")
    cap = capability_check(customer_text)
    facts = {"evidence_text": bool(evidence_text)}
    cmds = []
    steps = [
        "静态归属：RPM 系统用 rpm -qf <路径>、rpm -V <包名>；Debian/Ubuntu 用 dpkg -S <路径>、debsums；再核对文件哈希、创建/修改时间与所属包。",
        "判断规则：属于系统包且包校验正常，多为系统自带；无包归属、校验失败、路径/哈希异常或与已知恶意样本一致时重点排查。",
        # self-check: allow-next PERSIST-CRON security guidance text asks the customer to inspect crontab/systemd/authorized_keys persistence; the skill performs no persistence
        "动态影响：查对应进程/父进程、启动项、Crontab/systemd、SSH 公钥与网络连接；可疑文件先安全组阻断、快照并隔离，保留样本与日志，不要直接删除唯一证据。",
        "不确定时提交工单，附文件路径、包查询结果、哈希与截图；不要只凭文件名/路径下结论。",
    ]
    return {
        "subscene": "malware/文件归属-系统文件与植入", "kind": "consult", "facts": facts, "cmds": cmds,
        "doc": doc, "capability": cap,
        "root": {"object": "服务器文件/进程归属", "mechanism": "系统软件包归属 + 包校验 + 哈希/时间 + 运行进程/网络连接共同判断；不能只凭路径或文件名",
                 "trigger": "客户询问某文件/进程是系统自带还是黑客植入", "is_platform_constraint": False},
        "t5": {"steps": steps, "self_check": "请在服务器回读包归属/校验结果、进程与网络连接；可疑样本先快照与隔离"},
        "intents": [("主：某文件/进程是系统自带还是植入", "排查", "包归属/校验/哈希/时间/进程与网络五步判断"),
                    ("次：可疑文件怎么处理", "答复", "安全组阻断、快照、隔离并保留样本/日志，再提交工单")],
        "safety_obs": ["只读排查，不代执行", "隔离/删除前先快照并保留证据"],
        "degraded_floor": False,
    }
