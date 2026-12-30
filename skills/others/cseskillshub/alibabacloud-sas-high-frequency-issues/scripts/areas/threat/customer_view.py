#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""malware/病毒查杀与隔离入口 的 customer_view。"""
import re

from _customer_view import conclusion, safety, step, clarify, console_path, console_chain, capability_facts

SCENE = "malware/病毒查杀与隔离入口"
SCENES = {
    SCENE,
    "malware/扫描任务失败与超时",
    "malware/文件归属-系统文件与植入",
    "web-tamper/篡改暗链与跳转"}


def _cap_facts(contract, cap_id):
    """Return facts only when the Fact-Plane state is usable (ok/partial)."""
    facts, state = capability_facts(contract, cap_id)
    if state not in ("ok", "partial"):
        return {}
    return facts


def build(customer_text, contract):
    pred_scene = (contract or {}).get("pred_scene")
    if pred_scene not in SCENES:
        return None
    t = customer_text or ""
    _ct = (contract or {}).get("current_turn") or {}
    cur = str(_ct.get("text") or t)
    cur_blob = cur + "\n" + str(_ct.get("attachment_ocr") or "")
    _scan = console_path("malware.virus_scan")
    _tasks = console_path("malware.scan_tasks")
    _alert = console_path("sas.alert")
    isolation_fail = bool(re.search(r"隔离.{0,8}(失败|不了|无法)|处理失败|删除不了|无法删除|处置失败|不能隔离", t))
    asks_version = bool(re.search(r"按量|防病毒版|版本|查杀不了|不能查杀|无法查杀|免费版|试用|收费|费用|多少钱|怎么收费", t))
    asks_onhost = bool(re.search(r"帮我查杀|帮我处理|帮忙处理|协助处理|帮处理|代杀|代处理|代清除|上机|远程帮我|帮我删除|人工完成|人工清除|后台核实", t))
    asks_source = bool(re.search(r"源头|来源|网站程序|程序漏洞|上传|漏洞.{0,6}(引起|导致|攻击)|一直被攻击|反复|攻击原因", t))
    asks_trace = bool(re.search(r"溯源|入侵入口|攻击路径|攻击溯源|链路图|入侵.{0,4}入口|怎么进来的", t))
    asks_reinstall = bool(re.search(r"如何处理|怎么处理|怎么办|如何彻底|彻底清除|重装|初始化", t))
    asks_delete_path = bool(re.search(r"不知道在哪删|不知道哪里删|删除.{0,4}文件.{0,6}(在哪|哪里)|怎么删|删不掉|无法删除", t))
    asks_scan_how = bool(re.search(r"怎么.{0,4}(扫描|查杀)|如何.{0,4}(扫描|查杀)|病毒查杀.{0,6}(在哪|入口|怎么用)|怎么通过阿里云.{0,4}扫描|不是专业运维.{0,6}(查杀|扫描)", t))
    asks_trial_auto = bool(re.search(r"试用|自动查杀|会自动.{0,6}查杀|点了试用", t))
    asks_image = bool(re.search(r"重装.{0,6}镜像|重装系统|镜像.{0,8}(毒|后门)|自带.{0,4}(毒|后门)|后门程序", t))
    asks_scan_task_fail = bool(re.search(r"(扫描任务|自动扫描|查杀任务|病毒查杀).{0,10}(失败|超时)|处理策略异常|错误码\s*[:：]?\s*500|批量.{0,10}(清除|查杀).{0,8}(失败|未能完成)", t))
    asks_alert_gap = bool(re.search(r"告警.{0,8}(?:没有显示|没显示|没有找到|没找到|看不到|是\s*6\s*月|为什么|不弹)|为什么.{0,8}(?:扫完|扫描).{0,8}(?:没有|没检出)|为什么.{0,6}卡在这|最新的.{0,8}没有.{0,6}告警", t))
    asks_authorization = bool(re.search(r"密钥对|没有密码|怎么授权|如何授权|授权方式", t))
    asks_manual_miss = bool(re.search(r"(手动扫描|指定目录).{0,12}(未发现|没发现|未检出)|为什么.{0,10}未发现病毒|规则不匹配", t))
    asks_file_provenance = bool(
        re.search(r"(?:文件|进程|路径).{0,18}(?:系统自带|系统文件|自带|植入|黑客|病毒伪装|阿里云.{0,4}(?:防护|服务|进程)|白骑士)"
                  r"|(?:系统自带|系统文件|植入|黑客|病毒伪装|阿里云.{0,4}(?:防护|服务|进程)|白骑士).{0,18}(?:文件|进程|路径)"
                  r"|系统文件.{0,8}(?:篡改|告警|异常|可疑)", t)
    )
    has_details = bool(re.search(r"i-[a-z0-9]{8}|iZ[a-z0-9]{6}|\[实例ID\]|实例\s*ID\s*[:：]?|告警\s*id|告警截图|截图|文件路径|/www/|/tmp/|\.php|\.exe|进程|哈希|md5", t, re.I))
    generic = bool(re.search(r"恶意代码|病毒|木马|后门|webshell|蠕虫|中毒|查杀|隔离|植入", t, re.I))
    asks_version_auto = bool(re.search(r"高级版|企业版|旗舰版|付费版|付费版本", t) and re.search(
        r"自动隔离|自动查杀|主机行为防御|恶意主机行为防御|自动阻断|自动删除", t))
    asks_infected_virus = bool(re.search(r"感染型病毒", t))

    cur_credential = bool(re.search(r"登录阿里云.{0,8}账号|阿里云账号.{0,8}密码|实例.{0,6}(?:账号|密码)|重置.{0,6}密码|不是.*阿里云账号", cur, re.I))
    cur_restart_done = bool(re.search(r"重启完|已重启|重启好了|重启完成|重启后", cur))
    cur_website_down = bool(re.search(r"网站.{0,8}(?:无法访问|打不开|访问不了|故障)|无法访问|数据库.{0,8}连接失败", cur))
    cur_outbound_rollback = bool(re.search(r"回滚|快照.{0,8}昨天|外连进程|异常外联|外联进程", cur))
    # R16: customer says they cannot handle it themselves (former vendor gone /
    # 不懂 / 不会操作) → offer the authorized on-host handoff path.
    cur_help_handoff = bool(re.search(
        r"(?:以前|原).{0,4}(?:合作商|服务商|搭建方|供应商)|第三方搭建|不懂|不会操作|不会弄|"
        r"没人.{0,4}帮|没有.{0,4}运维", cur))
    cur_auto_handle = bool(re.search(r"不自动处置|设置后呢|设置成.{0,12}(?:不)?自动|自动处置.{0,8}设置", cur))
    cur_isolation_delete = bool(re.search(r"隔离.{0,8}(?:收费|删除|删除不了)|隔离箱|隔离文件", cur))

    # R3: "will it auto-delete the virus file?" (version-agnostic and paid-edition)
    if re.search(r"自动删除|会自动删|自动清除|自动删掉", cur):
        _paid = bool(re.search(r"高级版|企业版|旗舰版|付费版|付费版本|付费", cur))
        _concl = ("不会自动删除。付费版本（企业版/旗舰版）同样不会自动删除或隔离木马文件；"
                  "扫描发现默认仅告警，需管理员评估后手动隔离。"
                  if _paid else
                  "不会自动删除。云安全中心扫描到木马默认仅告警，需确认文件性质后手动隔离或查杀；"
                  "高级版及以上开启恶意主机行为防御可自动阻断，但文件隔离通常仍需人工确认。")
        return {
            "template_id": "malware.auto-delete",
            "conclusion": conclusion(_concl, must_mention=["不会自动删除", "告警", "手动|人工"]),
            "must_mention": [],
            "steps": [
                step("auto_delete_handle",
                     "处置：在告警详情查看文件路径/进程→确认归属后手动隔离或深度查杀；清理前先快照，完成后重扫复验。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["告警详情", "隔离|查杀", "快照"]),
                step("auto_block_version",
                     "自动阻断不等于删除：高级版及以上可在 防护配置→主机防护/恶意主机行为防御 开启自动阻断（按版本权益，以控制台为准）。",
                     priority=2, mandatory=False, kind="tip",
                     must_mention=["自动阻断", "版本"]),
            ],
            "safety": [safety("readonly", "只读指引，不代执行；清理/隔离前先快照", mandatory=True)],
            "clarify": clarify(),
            "constraints": {"suppress_intent_plan": True}}

    # R3: cross-account IP seen in security-group allow-list
    if re.search(r"其他账号.{0,6}IP|别的账号.{0,6}IP|跨账号.{0,4}IP|他账号.{0,4}IP", cur, re.I):
        return {
            "template_id": "malware.cross-account-ip",
            "conclusion": conclusion(
                "若是其他账号下的 IP：确认是否为业务需要的访问；不需要则在安全组限制该 IP 对对应端口的访问，并排查其他安全组放行规则是否有类似暴露/转发配置。",
                must_mention=["安全组", "限制|收紧", "端口", "排查"]),
            "must_mention": [],
            "steps": [
                step("sg_restrict_ip",
                     "收紧入方向：在 ECS 安全组→入方向规则中删除或限制放行该 IP 的端口（如 8012），只保留业务必需来源。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["安全组", "入方向", "端口"]),
                step("sg_audit_others",
                     "同时核查其余安全组放行规则（0.0.0.0/0、其他账号 IP、非常用端口），记录变更并复测端口连通性。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["放行规则", "复核|排查"]),
            ],
            "safety": [safety("readonly", "只读指引，不代修改安全组；调整前确认业务依赖", mandatory=True)],
            "clarify": clarify(),
            "constraints": {"suppress_intent_plan": True}}

    # Short "please take a look" hand-off: do not replay the long generic
    # malware cleanup template.  A read-only skill cannot inspect host files
    # or processes; acknowledge the context and state the exact handoff.
    if re.search(r"^\s*(?:辛苦|麻烦|帮忙)?\s*(?:看下|看一下|帮看下|帮看一下)\s*[。.!！?？]*\s*$", cur):
        return {
            "template_id": "malware.short-review-handoff",
            "conclusion": conclusion(
                "已收到。当前只读版不能上机查看服务器进程/文件，也不能代您执行隔离或删除；请按上一轮告警继续核对。",
                must_mention=["只读", "不能.*上机", "告警"]),
            "must_mention": [],
            "steps": [
                step("preserve_and_handoff",
                     "确认告警是否仍为待处理，保留最新告警截图、文件路径/进程和实例 ID；如需上机排查，请提交工单并说明授权范围。",
                     priority=1, mandatory=True, kind="handoff",
                     must_mention=["待处理|告警", "截图|路径|进程", "工单", "授权"]),
            ],
            "safety": [safety("readonly", "只读指引，不代上机；删除/隔离前先快照", mandatory=True)],
            "clarify": clarify(),
            "constraints": {"suppress_intent_plan": True}}

    if re.search(r"(?:我的阿里云|账号|后台).{0,12}(?:显示|有|还是).{0,8}(?:待处理|事件|提醒)|待处理事件", cur):
        _ap = _cap_facts(contract, "alert_scan")
        _unh = _ap.get("alerts_unhandled")
        if _unh is not None:
            _hd = _ap.get("alerts_handled")
            _hd = 0 if _hd is None else _hd
            return {
                "template_id": "malware.account-pending-events",
                "conclusion": conclusion(
                    f"当前授权账号查到未处理告警 {_unh} 条、已处理 {_hd} 条；请在云安全中心告警列表逐条核对并处理/忽略后刷新。",
                    must_mention=["未处理告警", "告警", "处理|忽略|刷新"]),
                "must_mention": [],
                "steps": [
                    step("filter_pending_events",
                         f"核对入口：{_alert}，按状态筛选待处理，确认事件类型、实例和发生时间；不要只看首页数字，点进列表核对。",
                         priority=1, mandatory=True, kind="action",
                         must_mention=["告警", "待处理", "实例|时间"]),
                    step("handle_and_refresh",
                         "逐条处理后刷新：确认文件/进程归属再隔离或忽略；处理后仍显示或与页面不一致时，保留告警截图和时间提交工单核对。",
                         priority=2, mandatory=True, kind="handoff",
                         must_mention=["处理|忽略", "刷新", "工单"]),
                ],
                "safety": [safety("readonly", "只读指引，不代处理告警；删除/隔离前先快照", mandatory=True)],
                "clarify": clarify(),
                "capability_note_in_conclusion": True,
                "no_doc_link": True,
                "constraints": {}}
        return {
            "template_id": "malware.account-pending-events",
            "conclusion": conclusion(
                "未取到账号实时告警数据，无法代查当前状态；请在云安全中心告警列表查看「待处理」事件，逐条确认处理/忽略/加白后刷新状态；若处理后仍显示，保留告警截图和时间提交工单核对。",
                must_mention=["无法代查", "告警", "待处理", "处理|忽略|刷新"]),
            "must_mention": [],
            "steps": [
                step("filter_pending_events",
                     f"核对入口：{_alert}，按状态筛选待处理，确认事件类型、实例和发生时间；不要只看首页数字，点进列表核对。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["告警", "待处理", "实例|时间"]),
                step("handle_and_refresh",
                     "逐条处理后刷新：确认文件/进程归属再隔离或忽略；若事件已不存在或状态不刷新，截图并提交工单，附实例 ID 与事件时间。",
                     priority=2, mandatory=True, kind="handoff",
                     must_mention=["处理|忽略", "刷新", "工单"]),
            ],
            "safety": [safety("readonly", "只读指引，不代处理告警；删除/隔离前先快照", mandatory=True)],
            "clarify": clarify(),
            "no_doc_link": True,
            "constraints": {}}

    cur_virus_fee = bool(re.search(r"病毒查杀.{0,10}(?:收费|费用|多少钱|免费)|(?:收费|费用).{0,10}病毒查杀", cur_blob))
    cur_purchase_page = bool(re.search(r"快速购买|连续包月|配置费用|购买页|购买.{0,6}(?:哪个|什么|套餐)|高级版.{0,16}(?:购买|价格|费用|授权|席位)", cur_blob))

    if cur_virus_fee:
        return {
            "template_id": "malware.virus-scan-fee",
            "conclusion": conclusion(
                "病毒查杀并非全部免费：免费版通常仅告警，病毒防护/查杀需病毒防护及以上权益（包年包月防病毒版，或按量「主机及容器安全」病毒防护及以上）；具体费用以购买页/账单为准。",
                must_mention=["不是全部免费", "免费版|仅告警", "病毒防护|防病毒版|主机及容器安全", "购买页|账单"]),
            "must_mention": [],
            "steps": [
                step("check_virus_rights",
                     f"核对权益：{console_path('sas.authorization.postpay')} 查看主机及容器安全/病毒防护是否开启；包年包月看防病毒版及以上，按量按实际防护用量计费。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["主机及容器安全|防病毒版", "病毒防护|包年包月|按量"]),
                step("choose_billing",
                     "如仅做临时处置，可在按量模块开启并在完成后关闭；长期使用按包年包月/版本权益评估，关闭后仅保留免费版能力。",
                     priority=2, mandatory=False, kind="tip",
                     must_mention=["按量|包年包月", "关闭|免费版"]),
            ],
            "safety": [safety("readonly", "只读指引，不代开通或关闭；费用以购买页/账单为准", mandatory=True)],
            "clarify": clarify(),
            "constraints": {"suppress_intent_plan": True}}

    if cur_purchase_page:
        return {
            "template_id": "malware.purchase-page",
            "conclusion": conclusion(
                "截图中高级版/连续包月配置是否包含病毒查杀，以购买页「版本权益/包含功能」清单为准；若权益包含主机及容器安全（病毒防护）即可使用病毒查杀，不要与按量计费模块混淆。",
                must_mention=["高级版|版本权益", "病毒查杀", "购买页|权益", "按量|包年包月"]),
            "must_mention": [],
            "steps": [
                step("verify_purchase_rights",
                     "购买前核对：展开版本权益/服务协议，确认包含病毒查杀/主机及容器安全；1 台主机通常按 1 个授权/席位计费，连续包月与按量不要重复开通。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["版本权益", "病毒查杀", "授权|席位", "连续包月|按量"]),
                step("after_purchase_scan",
                     f"开通后：到 {console_path('malware.virus_scan')} 选择实例发起扫描；清理/隔离前先快照，按告警详情处理。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["病毒查杀", "扫描", "快照"]),
            ],
            "safety": [safety("readonly", "只读指引，不代下单；购买前确认版本权益与计费方式", mandatory=True)],
            "clarify": clarify(),
            "constraints": {"suppress_intent_plan": True}}

    if cur_credential:
        return {
            "template_id": "malware.instance-credential",
            "conclusion": conclusion(
                "不是。您登录阿里云的账号密码，与登录 ECS/主机操作系统的实例账号密码不是同一个凭证；系统默认用户名通常为 root（Linux）或 Administrator（Windows），可在 ECS 控制台对实例执行“重置实例密码”。",
                must_mention=["阿里云账号", "实例", "root|Administrator", "重置实例密码"]),
            "must_mention": [],
            "steps": [
                step("reset_instance_password",
                     "如需上机排查：在 ECS 控制台找到对应实例，使用“重置实例密码”（优先在线重置，按提示重启生效），再通过 SSH/RDP 登录验证；不要在对话中发送阿里云登录密码或 AK。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["ECS 控制台", "重置实例密码", "SSH|RDP", "不要.*密码"]),
                step("preserve_snapshot",
                     "操作前先为云盘创建快照并保留告警详情；登录后只查看告警文件/进程，清理前再次确认业务归属。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["快照", "告警", "业务归属"]),
            ],
            "safety": [safety("readonly", "只读指引，不代登录或重置密码；不要把阿里云登录密码、AK/SK 发给他人", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    if cur_restart_done:
        return {
            "template_id": "malware.restart-continuation",
            "conclusion": conclusion(
                "收到，重启后先确认实例已恢复、云安全中心 Agent 在线，再核对告警状态与扫描结果；若仍卡死或无法访问，先看实例状态/云监控并保留截图，避免反复重启。",
                must_mention=["实例", "Agent", "告警|扫描", "卡死|无法访问"]),
            "must_mention": [],
            "steps": [
                step("post_restart_check",
                     f"确认状态：ECS 控制台实例状态正常，云安全中心主机 Agent 在线；在 {_alert} 或 {_scan} 查看告警是否刷新、扫描任务是否完成。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["实例状态", "Agent", "告警|扫描"]),
                step("if_still_stuck",
                     "仍卡死/无法访问：先保留告警与实例截图，检查 CPU/内存/磁盘和云监控；不反复重启，必要时提交工单附实例 ID、时间和快照信息。",
                     priority=2, mandatory=True, kind="handoff",
                     must_mention=["截图|日志", "工单", "快照|实例"]),
            ],
            "safety": [safety("readonly", "只读指引，不代重启或改配置；继续操作前先确认快照和业务影响", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    if cur_website_down and not re.search(r"病毒|木马|查杀|隔离|webshell", cur, re.I):
        return {
            "template_id": "malware.website-down-boundary",
            "conclusion": conclusion(
                "网站无法访问不一定是病毒文件导致：先按站点/数据库服务状态、端口、应用错误日志和云监控排查；云安全中心告警只作线索，不能直接等同于故障根因。",
                must_mention=["网站|数据库", "服务|端口|日志", "告警|线索"]),
            "must_mention": [],
            "steps": [
                step("site_service_triage",
                     "先查服务：确认 Nginx/Apache、PHP-FPM、MySQL 等服务是否运行，80/443/数据库端口是否监听，查看应用近期错误日志和云监控；如由第三方搭建，联系搭建方核对配置。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["服务", "端口|日志", "云监控"]),
                step("security_cross_check",
                     "再看安全：在 ECS 控制台确认实例状态和磁盘/CPU，在云安全中心查看同时间告警；仅当告警与故障时间吻合时再按病毒路径处置，且先快照。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["ECS 控制台", "告警", "快照"]),
            ],
            "safety": [safety("readonly", "只读指引，不代修改业务配置；重启或修复前先确认备份", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    if cur_outbound_rollback:
        return {
            "template_id": "malware.rollback-outbound",
            "conclusion": conclusion(
                "回滚到昨天快照后，恶意文件可能仍在快照内，不能把“已回滚”当成已清除；需要重新核对告警、扫描结果和异常外连进程，再按告警逐项清理并验证。",
                must_mention=["回滚", "不能.*清除", "外连|外联", "重扫|验证"]),
            "must_mention": [],
            "steps": [
                step("verify_after_rollback",
                     f"核对状态：在 {_alert} 和 {_scan} 确认回滚后的告警与文件路径/进程；Linux 用 ss -tnp 或 lsof -i 查外连对应 PID（Windows 用 netstat -ano 查 PID→tasklist /FI \"PID eq <PID>\"），保留日志后再隔离或清理。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["告警|扫描", "外连|外联|端口", "隔离|清理"]),
                step("protect_and_rescan",
                     # self-check: allow-next PERSIST-CRON security guidance text asks the customer to inspect crontab/systemd/authorized_keys persistence; the skill performs no persistence
                     "先快照并限制异常外联，清理持久化（Crontab/systemd/SSH 公钥）并改密、轮换 AK 后重扫；若无法定位外连进程，提交工单附告警、进程/端口截图和快照。",
                     priority=2, mandatory=True, kind="handoff",
                     must_mention=["快照", "持久化|改密|轮换", "工单"]),
            ],
            "safety": [safety("readonly", "只读指引，不代执行；删除/隔离前先快照，保留日志", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    if re.search(r"是不是.{0,30}(?:后门|病毒|黑客|攻击).{0,16}(?:导致|引起)|应该就是.{0,50}(?:后门|病毒|攻击)|大概率.{0,30}(?:后门|病毒|攻击)", cur):
        return {
            "template_id": "malware.causal-confirm",
            "conclusion": conclusion(
                "有可能是网站后门或程序漏洞被利用，但不能仅凭告警下结论；以告警详情的文件路径、进程、命令/网络外联和服务器日志为准，先保留证据再清理。",
                must_mention=["可能", "告警详情|文件|进程", "日志|证据"]),
            "must_mention": [],
            "steps": [
                step("confirm_cause",
                     f"核对证据：在 {_alert} 查看文件路径/进程/父进程、首次发现时间和外联 IP；在 {_scan} 查扫描任务结果，必要时查 Web 访问日志。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["告警详情", "进程|文件", "日志|外联"]),
                step("contain_and_recheck",
                     "确认后先快照、隔离/删除恶意文件并修入口（补丁、上传限制、改密、轮换 AK），再重扫；无法确认时提交工单附证据。",
                     priority=2, mandatory=True, kind="handoff",
                     must_mention=["快照", "修入口|改密|轮换", "重扫|工单"]),
            ],
            "safety": [safety("readonly", "只读指引，不代执行；删除/隔离前先快照", mandatory=True)],
            "clarify": clarify(),
            "constraints": {"suppress_intent_plan": True}}

    if re.search(r"这里看到|这里看到的是|这个页面看到", cur):
        _ctx_all = str((contract or {}).get("context_text") or t)
        _edr_ctx = bool(re.search(r"agentic|edr|异常进程|恶意进程", _ctx_all, re.I))
        if _edr_ctx:
            return {
                "template_id": "malware.edr-process-alert",
                "conclusion": conclusion(
                    "这是 Agentic EDR 的异常进程告警，不是文件查杀告警；可在 Agentic EDR/Agentic SOC 告警详情核对进程和命令行。",
                    must_mention=["Agentic EDR", "异常进程", "告警"]),
                "must_mention": [],
                "steps": [
                    step("edr_disposition_mode",
                         "处置方式：如只需告警，在告警/处置设置改为「不自动处置」；需要拦截则到 Agentic EDR 控制台按版本开启自动阻断/管控，注意按量计费。",
                         priority=1, mandatory=True, kind="action",
                         must_mention=["不自动处置", "Agentic EDR", "按量"]),
                    step("edr_confirm_process",
                         "确认进程归属：核对命令行、父进程、文件路径与网络连接；不要直接结束业务进程，处置前先快照并保留告警截图。",
                         priority=2, mandatory=True, kind="action",
                         must_mention=["进程", "快照|截图"]),
                ],
                "safety": [safety("readonly", "只读指引，不代执行；自动处置前确认版本和业务影响", mandatory=True)],
                "clarify": clarify(),
                "constraints": {"suppress_intent_plan": True}}
        return {
            "template_id": "malware.contexted-alert-location",
            "conclusion": conclusion(
                "如您是在云安全中心告警详情看到，请优先按该告警的类型核对：主机/文件类告警看检测响应或病毒查杀，异常进程类告警看 Agentic SOC/EDR 告警，并以页面显示为准。",
                must_mention=["告警详情", "检测响应|病毒查杀|Agentic SOC", "页面"]),
            "must_mention": [],
            "steps": [
                step("identify_alert_source",
                     "请确认页面顶部产品名、告警类型和告警 ID；不同入口的处置路径不同，先不要混用病毒查杀与 EDR 异常进程告警。",
                     priority=1, mandatory=True, kind="clarify",
                     must_mention=["产品名", "告警类型|告警 ID", "不要混用"]),
                step("route_by_type",
                     "文件/木马告警在病毒查杀中处理；异常进程/外联告警在 Agentic SOC/EDR 中确认进程和网络连接，处置前先快照。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["病毒查杀", "Agentic SOC|EDR", "快照"]),
            ],
            "safety": [safety("readonly", "只读指引，不代执行；先保留告警截图", mandatory=True)],
            "clarify": clarify(required=True, slot="triage", question="请提供告警截图或页面产品名/告警类型，方便定位入口。"),
            "constraints": {"suppress_intent_plan": True}}

    if cur_auto_handle:
        _ctx_all = str((contract or {}).get("context_text") or t)
        _edr_ctx = bool(re.search(r"agentic|edr|异常进程|恶意进程", _ctx_all, re.I))
        if _edr_ctx:
            return {
                "template_id": "malware.edr-auto-disposition",
                "conclusion": conclusion(
                    "设置「不自动处置」后只告警、不拦截异常进程；要自动拦截，到 Agentic EDR 控制台→主机情况→切换模式→选择管控模块（按量计费，以开通页为准）。",
                    must_mention=["不自动处置", "只告警", "Agentic EDR", "按量"]),
                "must_mention": [],
                "steps": [
                    step("edr_auto_block_entry",
                         "配置入口：Agentic EDR 控制台→主机情况→切换模式→选择管控模块；开启后会产生按量费用，操作前先在开通页核对计费说明。",
                         priority=1, mandatory=True, kind="action",
                         must_mention=["Agentic EDR", "切换模式|管控模块", "按量|费用"]),
                    step("edr_verify_state",
                         "验证：保存后在告警详情确认处置方式已生效，观察是否仍有异常进程；只读版不代执行，操作前评估业务影响。",
                         priority=2, mandatory=True, kind="action",
                         must_mention=["告警详情", "生效", "业务影响"]),
                ],
                "safety": [safety("readonly", "只读指引，不代执行；开启自动阻断前确认业务影响和费用", mandatory=True)],
                "clarify": clarify(),
                "constraints": {"suppress_intent_plan": True}}
        return {
            "template_id": "malware.auto-disposition",
            "conclusion": conclusion(
                "设置“不自动处置”后通常只保留告警，不会自动隔离/删除文件；自动阻断或自动处理需按版本权益和防护配置开启，具体以控制台为准。",
                must_mention=["不自动处置", "只告警|不自动隔离", "版本|防护配置"]),
            "must_mention": [],
            "steps": [
                step("check_auto_policy",
                     f"核对配置：在 {_scan} 的告警/处置策略里确认自动隔离、自动阻断或自动处置开关；高级版及以上才可能支持相关自动能力，感染型病毒通常仍需人工确认。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["自动隔离|自动阻断", "版本", "人工确认"]),
                step("manual_after_alert",
                     "需要处置时按告警详情确认文件/进程，先快照再隔离/删除，并回读状态；不要把仅为告警当成已处理。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["告警详情", "快照", "回读|确认"]),
            ],
            "safety": [safety("readonly", "只读指引，不代执行；自动处置前确认版本和业务影响", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    if cur_isolation_delete:
        return {
            "template_id": "malware.isolation-delete",
            "conclusion": conclusion(
                "隔离箱中的文件可按告警详情恢复或删除；请自行在文件隔离箱核对路径/哈希和业务归属，删除前先保留必要样本并做快照。",
                must_mention=["隔离箱|隔离", "恢复|删除", "业务归属", "快照"]),
            "must_mention": [],
            "steps": [
                step("isolation_box_action",
                     f"在 {console_path('malware.isolation_box')} 找到对应文件，先核对哈希/路径和业务归属；可恢复则恢复，确认恶意且无需留存则删除。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["文件隔离箱|隔离箱", "哈希|路径", "恢复|删除"]),
                step("cost_and_verify",
                     "隔离/存储是否收费以控制台计费说明为准；操作后回读告警/隔离箱状态并重扫，异常时保留日志提交工单。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["计费|收费", "回读|重扫", "工单"]),
            ],
            "safety": [safety("readonly", "只读指引，不代删除；删除前先快照并保留证据", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    if (not asks_version_auto and re.search(r"自动隔离|自动查杀|自动处理|自动处置", cur)):
        return {
            "template_id": "malware.auto-question",
            "conclusion": conclusion(
                "是否自动隔离/自动查杀取决于版本权益和防护配置；高级版及以上可能支持自动阻断/自动查杀，感染型病毒或文件隔离通常仍需人工确认，具体以控制台为准。",
                must_mention=["自动隔离|自动查杀", "版本|防护配置", "人工确认", "控制台"]),
            "must_mention": [],
            "steps": [
                step("check_auto_setting",
                     f"在 {_scan} 或防护配置查看自动阻断/自动查杀开关；确认当前版本是否含相关权益，不要只凭告警判断已自动处理。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["自动阻断|自动查杀", "版本", "配置"]),
                step("manual_confirm",
                     "需要隔离/删除时按告警详情确认文件/进程，先快照再操作并回读状态；不确定时提交工单。",
                     priority=2, mandatory=True, kind="handoff",
                     must_mention=["告警详情", "快照", "回读|工单"]),
            ],
            "safety": [safety("readonly", "只读指引，不代执行；自动处置前确认版本和业务影响", mandatory=True)],
            "clarify": clarify(),
            "constraints": {"suppress_intent_plan": True}}

    if asks_version_auto and pred_scene == SCENE:
        _confirm = bool(re.search(r"对吗|是吧|对吧|是不是|就是说|确认一下|是这样吗", cur))
        # Official wording: 企业版/旗舰版 support 病毒自动隔离（即病毒自动查杀）；
        # 高级版/防病毒版 only 自动阻断.  Answer the edition the customer actually
        # asked about instead of a blanket "高级版及以上" statement.
        _pro = bool(re.search(r"企业版|旗舰版", cur))
        _basic = bool(re.search(r"高级版|防病毒版", cur))
        if _basic and not _pro:
            _concl = ("对：高级版/防病毒版开启恶意主机行为防御后只支持自动阻断常见恶意行为，"
                      "不支持自动隔离查杀；企业版和旗舰版才支持病毒自动隔离（即病毒自动查杀）。"
                      "感染型病毒不会自动隔离，需手动处理。"
                      if _confirm else
                      "高级版/防病毒版开启恶意主机行为防御后只支持自动阻断常见恶意行为，不支持自动隔离查杀；"
                      "企业版和旗舰版才支持病毒自动隔离（即病毒自动查杀）。感染型病毒不会自动隔离，需手动处理。")
            _concl_must = ["高级版|防病毒版", "自动阻断", "企业版|旗舰版", "感染型病毒"]
        elif _pro and not _basic:
            _concl = ("确认：企业版和旗舰版开启恶意主机行为防御后，支持对常见网络病毒自动隔离查杀（即病毒自动查杀）；"
                      "但感染型病毒仍不会自动隔离，需手动处理。高级版/防病毒版仅自动阻断，以控制台版本权益为准。")
            _concl_must = ["企业版|旗舰版", "自动隔离|自动查杀", "感染型病毒"]
        else:
            _concl = ("企业版和旗舰版开启恶意主机行为防御后支持病毒自动隔离查杀（即病毒自动查杀）；"
                      "高级版/防病毒版仅自动阻断、不含自动隔离。感染型病毒不会自动隔离，需手动处理。")
            _concl_must = ["企业版|旗舰版", "自动隔离|自动查杀", "感染型病毒"]
        return {
            "template_id": "malware.version-auto-isolate",
            "conclusion": conclusion(_concl, must_mention=_concl_must),
            "must_mention": [],
            "steps": [
                step("version_auto_block",
                     f"核对版本与开关：企业版/旗舰版支持自动隔离查杀，高级版/防病毒版仅自动阻断；在 防护配置 的「恶意主机行为防御」开启后生效，查杀入口见 {_scan}。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["版本", "恶意主机行为防御", "自动阻断|自动隔离"]),
                step("infected_virus_definition",
                     "感染型病毒是把恶意代码写入正常程序/文件并随其执行扩散的病毒，不会自动隔离，需人工确认后清理或隔离；操作前先为所有云盘创建快照。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["感染型病毒", "人工确认|手动", "隔离"]),
            ],
            "safety": [safety("readonly", "只读指引，不代执行；隔离/删除前先为所有云盘创建快照", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}
    # R14: “按量版（本）查杀不了吗 / 按量付费能查杀吗” → direct answer: 按量
    # supports 病毒查杀 only after enabling 主机及容器安全 (病毒防护及以上);
    # otherwise manual delete + 标记我已手工处理.
    asks_payg_scan = bool(
        re.search(r"按量|按量付费|按量版", cur)
        and re.search(r"查杀|病毒|木马|隔离|扫描", cur)
        and not re.search(r"收费|费用|多少钱|价格|退费|扣费|账单", cur))
    if asks_payg_scan and pred_scene == SCENE:
        return {
            "template_id": "malware.payg-scan",
            "conclusion": conclusion(
                "按量付费版支持病毒查杀，但需开通「主机及容器安全」并将防护等级设为病毒防护及以上；免费版仅告警，不能查杀。",
                must_mention=["按量", "主机及容器安全", "病毒防护"]),
            "must_mention": [],
            "steps": [
                step("payg_enable_scan",
                     f"开通与查杀：云安全中心→总览→按量付费服务→开通「主机及容器安全」并选病毒防护及以上，再到 {_scan} 发起查杀。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["主机及容器安全", "病毒防护", "病毒查杀"]),
                step("manual_delete_fallback",
                     f"暂不开通时：可登录服务器手动删除恶意文件（先为所有云盘创建快照），再在 {_alert} 把该告警标记「我已手工处理」。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["手动删除", "已手工处理", "快照"]),
            ],
            "safety": [safety("readonly", "只读指引，不代开通、删除或隔离；删除/隔离前先为所有云盘创建快照", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    if asks_infected_virus and pred_scene == SCENE and not asks_onhost:
        return {
            "template_id": "malware.infected-virus",
            "conclusion": conclusion(
                "感染型病毒是把恶意代码写入正常程序或文件并随其执行扩散的病毒；因隔离可能影响正常程序，通常需人工确认后清理或隔离，不会一律自动处理。",
                must_mention=["感染型病毒", "正常程序|文件", "人工确认|手动"]),
            "must_mention": [],
            "steps": [step("infected_definition",
                           "确认文件是否为业务文件、是否需要保留证据；按告警详情走深度查杀或隔离，清理前先快照。",
                           priority=1, mandatory=True, kind="action",
                           must_mention=["告警详情", "深度查杀|隔离", "快照"])],
            "safety": [safety("readonly", "只读指引，不代执行；隔离/删除前先快照", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    # 客户确认“快照已创建/够了”：确认快照后进入下一步（只读版不能上机/重启）
    if re.search(r"(?:快照.{0,8}(?:够了|已创建|有了|完成|可以))|(?:(?:已经|已).{0,4}快照)", cur):
        _asset_f, _asset_st = capability_facts(contract, "asset_exposure")
        _snap_n = _asset_f.get("snapshot_total") if _asset_st in ("ok", "partial") else None
        _snap_prefix = (f"您好，已核实您的账号：快照 {_snap_n} 个。" if isinstance(_snap_n, int) and _snap_n > 0 else "")
        return {
            "template_id": "malware.snapshot-confirmed",
            "conclusion": conclusion(
                _snap_prefix + "已收到快照确认。下一步可核对服务器上的可疑进程/文件，但当前只读版不能上机操作或重启服务器。",
                must_mention=["快照", "只读", "不能上机|不代"]),
            "must_mention": [],
            "steps": [
                step("selfcheck_after_snapshot",
                     "客户侧核对：ECS 控制台→实例→远程连接（Workbench/SSH），用 ps -ef、ls -l 查看异常进程/文件，记录路径和命令行；不要直接运行可疑文件。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["远程连接|SSH", "进程|文件", "不要直接运行|勿执行"]),
                step("restart_or_handoff",
                     "需要上机排查或重启服务器时，请先在工单说明授权范围、实例 ID 和已做快照，并评估业务影响；重启前确认业务可中断。",
                     priority=2, mandatory=True, kind="handoff",
                     must_mention=["工单", "授权", "重启|业务影响"]),
            ],
            "safety": [safety("readonly", "只读指引，不代上机或重启；清理/删除前先快照", mandatory=True)],
            "clarify": clarify(),
            "capability_note_in_conclusion": True,
            "constraints": {"suppress_intent_plan": True}}

    # 如何登录服务器查看告警文件是否存在（自助 SSH/Workbench 指引）
    if re.search(r"(?:如何|怎么|怎样|哪里).{0,8}(?:登录|登陆).{0,6}(?:服务器|实例)|"
                 r"(?:登录|登陆).{0,6}(?:服务器|实例|系统).{0,12}(?:查看|检查|看)|"
                 r"(?:如何|怎么).{0,8}(?:查看|检查).{0,10}(?:路径|文件).{0,8}(?:是否存在|有没有)|"
                 r"查看.{0,8}文件.{0,6}是否存在", cur):
        return {
            "template_id": "malware.login-check-file",
            "conclusion": conclusion(
                "可自行登录服务器只读核对：ECS 控制台→实例→远程连接/Workbench（或 SSH）；用 ls/stat 查看文件是否存在，不要直接运行可疑文件。",
                must_mention=["远程连接|Workbench|SSH", "ls", "不要直接运行|勿执行"]),
            "must_mention": [],
            "steps": [
                step("ssh_login",
                     "登录方式：ECS 控制台找到实例→远程连接（Workbench/SSH）；忘记实例密码可在 ECS 控制台重置，实例密码不是阿里云账号密码。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["ECS 控制台", "重置", "阿里云账号"]),
                step("check_file_readonly",
                     "核对并清除：执行 ls -l /路径、stat /路径、file /路径、sha256sum /路径 核对文件与哈希（文本文件用 cat/head 看，保留截图）；确认恶意后先创建快照，再隔离/删除并修复入口、改密、重扫；只读版不代登录或执行。",
                     priority=2, mandatory=True, kind="action",
                     short_text="核对并清除：ls -l/stat/sha256sum 核对文件与哈希，保留截图；确认恶意先快照，再隔离/删除、改密并重扫。",
                     must_mention=["ls -l|stat", "sha256sum|哈希", "快照", "隔离|删除", "重扫"]),
                step("clean_after_confirm",
                     "确认恶意后先创建快照，再隔离/删除并修复入口、改密、重扫；只读版不代登录或执行。",
                     priority=3, mandatory=False, kind="action",
                     must_mention=["快照", "隔离|删除", "重扫"]),
            ],
            "safety": [safety("readonly", "只读指引，不代登录或删除；清理前先快照，删除/隔离不可逆", mandatory=True)],
            "clarify": clarify(),
            "constraints": {"suppress_intent_plan": True}}

    # 用哪个产品可以根除 Webshell / 是否自动隔离
    if re.search(r"(?:哪个|什么|哪款|哪种|那个|这个|啥)产品.{0,10}(?:根除|清除|查杀|处理|能)|"
                 r"用.{0,8}产品.{0,10}(?:根除|清除)|可以根除|能根除", cur):
        _ctx_all = str((contract or {}).get("context_text") or t)
        if re.search(r"webshell|后门|木马|病毒|查杀|隔离", _ctx_all + cur, re.I):
            return {
                "template_id": "malware.webshell-product",
                "conclusion": conclusion(
                    "用云安全中心的病毒查杀/主机防护可检测、隔离和清理 WebShell，但不能保证 100% 根除；高级版自动阻断需开启恶意主机行为防御，常见 WebShell 仍需按告警详情手动处置。",
                    must_mention=["云安全中心|病毒查杀", "根除", "自动隔离|自动阻断"]),
                "must_mention": [],
                "steps": [
                    step("webshell_scan_isolate",
                         f"查杀隔离：{_scan}→选择实例/目录→立即扫描/查杀，告警详情里隔离或删除；操作前先快照并保留样本。",
                         priority=1, mandatory=True, kind="action",
                         must_mention=["病毒查杀", "隔离|删除", "快照"]),
                    step("webshell_root_cause",
                         "防复发/根除：清理 webshell 文件和计划任务/SSH 公钥等持久化，修复被利用的漏洞或弱口令，改密轮换 AK，完成后重扫零检并观察。",
                         priority=2, mandatory=True, kind="action",
                         must_mention=["持久化|计划任务|公钥", "漏洞|弱口令", "重扫|复扫"]),
                ],
                "safety": [safety("readonly", "只读指引，不代清理；删除/隔离前先快照", mandatory=True)],
                "clarify": clarify(),
                "constraints": {"suppress_intent_plan": True}}

    # R14: server unreachable (remote desktop fails / instance stopped) — cannot
    # delete alert files until the instance is reachable again; point to ECS
    # instance state first instead of replaying the generic cleanup playbook.
    _ctx_all = str((contract or {}).get("context_text") or "")
    _remote_unreachable = bool(re.search(
        r"远程桌面连不上|远程连不上|远程连接.{0,4}失败|无法远程|连不上服务器|"
        r"服务器.{0,4}(?:被?关闭|关机|停机)|恢复开机", _ctx_all, re.I))
    if (_remote_unreachable and pred_scene == SCENE
            and re.search(r"删除|清除|清理|处理|怎么操作|怎么办", cur)):
        return {
            "template_id": "malware.server-unreachable-delete",
            "conclusion": conclusion(
                "服务器远程桌面连不上时无法进去删除文件：先到 ECS 控制台确认实例状态，已停止/关机先启动实例；仍连不上或提示欠费/安全锁定，请提交工单核查。",
                must_mention=["远程", "实例状态|ECS", "工单"]),
            "must_mention": [],
            "steps": [
                step("check_instance_state",
                     "确认实例状态：在 ECS 控制台→实例 查看目标实例状态（运行中/已停止/欠费）与安全组 3389（Windows）/22（Linux）放行；已停止先启动实例，欠费先结清。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["实例", "安全组|3389|22", "启动|欠费"]),
                step("delete_after_login",
                     "连上后再清理：登录后按告警详情的文件路径核对并删除（删除前先为所有云盘创建快照），完成后到告警列表标记「我已手工处理」；远程仍失败请提交工单。",
                     priority=2, mandatory=True, kind="handoff",
                     must_mention=["告警详情|文件路径", "快照", "我已手工处理|工单"]),
            ],
            "safety": [safety("readonly", "只读指引，不代启动实例或删除；删除前先为所有云盘创建快照", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    # R14: “手动在服务器上清理/删除告警文件，怎么删除” — confirm the file
    # (path + MD5) on the host first, then delete; keep it before the generic gate.
    _asks_manual_delete = bool(
        re.search(r"手动|登录服务器|在服务器上|自己.{0,4}(?:清理|删除)", cur)
        and re.search(r"删除|清理", cur) and re.search(r"告警|文件", cur))
    if _asks_manual_delete and pred_scene == SCENE:
        return {
            "template_id": "malware.manual-delete-alert-file",
            "conclusion": conclusion(
                "手动删除告警文件：先登录服务器核对告警中的文件路径是否存在，并比对告警 MD5，确认是恶意文件后再删除；删除前先为所有云盘创建快照。",
                must_mention=["文件路径", "MD5", "快照"]),
            "must_mention": [],
            "steps": [
                step("confirm_alert_file",
                     f"确认文件：在 {_alert} 复制文件路径与 MD5，登录服务器 ls -l 与 md5sum 对照（Windows 用 dir 与 certutil -hashfile 路径 MD5）；确属恶意且非业务文件再删。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["告警详情|路径", "md5sum|certutil", "业务文件|恶意"]),
                step("delete_and_readback",
                     "删除并回读：删除该文件（被 IIS/nginx/mysql 占用先停应用/应用池），再到告警列表标记「我已手工处理」；存疑先别删，提交工单确认。",
                     priority=2, mandatory=True, kind="handoff",
                     must_mention=["已手工处理", "占用|应用池", "工单"]),
            ],
            "safety": [safety("readonly", "只读指引，不代执行；删除前先为所有云盘创建快照，删除不可逆", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    # R14: “每种都不一样，是可以都登录服务器删除吗” — confirm each alert file is
    # not a business file before deleting; do not blanket-delete every alert.
    _asks_delete_each = bool(re.search(r"(?:都|全部|每种).{0,12}(?:登录服务器|删除|清理)", cur))
    if _asks_delete_each and pred_scene == SCENE:
        return {
            "template_id": "malware.delete-each-alert-confirm",
            "conclusion": conclusion(
                "先逐一确认每个告警文件是否为正常业务文件：确认不是业务文件的，可登录服务器手动删除；不确定归属的先别删，按告警详情核对后再定。",
                must_mention=["业务文件", "手动删除|删除", "告警详情"]),
            "must_mention": [],
            "steps": [
                step("confirm_each_alert",
                     f"逐个确认：在 {_alert} 点开每条告警看文件路径、进程与 MD5，登录服务器 ls -l/md5sum 核对是否真实存在、是否属于业务文件。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["告警", "文件路径|进程|MD5", "业务文件"]),
                step("delete_and_readback",
                     "删除与回读：确认后可手动删除（删除前先为所有云盘创建快照；被应用占用的先停应用/应用池），再到告警列表标记「我已手工处理」；归属存疑先提交工单。",
                     priority=2, mandatory=True, kind="handoff",
                     must_mention=["快照", "我已手工处理", "工单"]),
            ],
            "safety": [safety("readonly", "只读指引，不代执行；删除前先为所有云盘创建快照，删除不可逆", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    if pred_scene == SCENE and not generic and not asks_scan_task_fail and not asks_file_provenance and not asks_alert_gap and not isolation_fail:
        return None

    if re.search(r"一直卡在|卡在\s*0|扫描.{0,10}(?:卡住|不动|0%)|任务.{0,8}卡住", cur):
        return {
            "template_id": "malware.scan-stuck",
            "conclusion": conclusion(
                "扫描任务长时间卡在 0%/无变化，常见原因是任务未真正启动、Agent/服务角色离线、病毒库更新失败、扫描范围过大或任务超时；我无法代查账号任务状态，请先在任务管理核对并必要时取消重跑小目录。",
                must_mention=["卡在 0%|无变化", "Agent|任务状态", "范围|超时", "取消|重跑"]),
            "must_mention": [],
            "steps": [
                step("scan_task_check",
                     f"在 {_tasks} 确认任务状态、开始时间和目标实例；在主机确认 Agent 在线、病毒库更新正常；检查是否有超时/配额/权限报错。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["任务管理", "Agent", "病毒库|超时|报错"]),
                step("retry_small_scope",
                     "如长时间无进度：保留任务截图/报错，取消后先对 /tmp、/var/tmp、网站目录等小范围重跑；仍失败提交工单附实例和任务 ID。",
                     priority=2, mandatory=True, kind="handoff",
                     must_mention=["截图|报错", "小范围|目录", "工单|任务 ID"]),
            ],
            "safety": [safety("readonly", "只读指引，不代取消或执行扫描；先确认快照", mandatory=True)],
            "clarify": clarify(),
            "constraints": {"suppress_intent_plan": True}}

    if re.search(r"扫完.{0,6}(?:又)?没有|扫描.{0,6}(?:未检出|没有).{0,8}(?:又|告警)|未检出.{0,8}(?:为什么|原因)", cur):
        return {
            "template_id": "malware.scan-miss-alert-explain",
            "conclusion": conclusion(
                "扫描未检出可能是恶意文件已清理/未落地、扫描目录未覆盖、Agent/病毒库未更新，或告警属于网络外联/历史告警而非文件落地；这不等于可以忽略，需结合告警时间、类型和进程核对。",
                must_mention=["未检出", "已清理|目录|病毒库", "网络外联|历史告警", "不等于"]),
            "must_mention": [],
            "steps": [
                step("compare_alert_scan",
                     f"对照告警：在 {_alert} 查看告警时间/类型/文件路径/进程与外联 IP，在 {_scan} 确认扫描目录、任务完成和病毒库；区分文件检出与网络连接类告警。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["告警时间|类型", "文件|进程|外联", "扫描目录|病毒库"]),
                step("verify_not_safe",
                     "若曾发现勒索/后门，先保留快照、日志和告警证据，查异常进程/持久化并重扫；不能仅凭一次未检出判定安全，必要时提交工单。",
                     priority=2, mandatory=True, kind="handoff",
                     must_mention=["快照|日志", "进程|持久化", "工单|复扫"]),
            ],
            "safety": [safety("readonly", "只读指引，不代执行；清理前先快照，未检出不能等同无风险", mandatory=True)],
            "clarify": clarify(),
            "constraints": {"suppress_intent_plan": True}}

    # 告警列表看不到/历史告警/自定义扫描未检出：先核对时间、范围与任务状态
    if pred_scene == SCENE and asks_alert_gap:
        return {
            "template_id": "malware.alert-gap",
            "conclusion": conclusion(
                "先核对告警时间、过滤条件与扫描任务：截图可能是历史告警；自定义扫描未检出需确认目录、Agent/病毒库和任务是否完成，不能只凭未检出判定安全。",
                must_mention=["告警|时间", "扫描|目录", "Agent|任务"]),
            "must_mention": [],
            "steps": [
                step("alert_time_scope",
                     f"告警核对：在 {_alert} 或 {_scan} 按时间、实例、状态筛选，确认历史告警与当前告警；旧告警不代表当前仍有病毒文件。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["告警", "时间|实例|状态"]),
                step("scan_log_check",
                     "扫描核对：确认自定义扫描目录、任务是否完成、Agent/病毒库状态；查看任务日志/隔离区，未检出时可补充网络外联类告警检查，不能仅凭一次未检出判定安全。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["扫描", "目录|日志|Agent", "未检出|安全"]),
            ],
            "safety": [safety("readonly", "本技能只读，不代执行；清理/删除/隔离前先快照并保留日志", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    # 单个文件是系统自带还是植入：先查包归属/校验/哈希，不要按路径猜
    if pred_scene == "malware/文件归属-系统文件与植入" or asks_file_provenance:
        aegis_kw = bool(re.search(r"aegis|防勒索|诱饵|阿里云.{0,6}(?:防护|组件|服务)", t, re.I))
        white_knight_kw = bool(re.search(r"白骑士", t))
        sys_tamper_kw = bool(re.search(r"系统文件.{0,8}(?:篡改|告警|异常)|/usr/bin|/bin/|/usr/lib", t))
        if white_knight_kw:
            concl_fp = "云安全中心/白骑士不会在 /tmp 生成文件；/tmp/motd 类文件若不在 /usr/local/aegis 或防勒索诱饵路径，通常不是云安全中心组件，重点查定时任务/启动脚本和入侵痕迹。"
            static_fp = "静态归属：RPM 用 rpm -qf/rpm -V，Debian 用 dpkg -S/debsums；核对是否属于系统包或云安全中心安装目录（/usr/local/aegis）。"
            runtime_fp = "异常处理：无包归属且位于 /tmp 等目录时，查定时任务、启动脚本、进程与网络连接；先快照并隔离留证。"
            must_fp = ["白骑士|云安全中心", "包归属|校验"]
        elif aegis_kw:
            concl_fp = "若是 AegisTrapFile/防勒索诱饵或位于 /usr/local/aegis，属于阿里云防护功能，不是病毒伪装，建议保留；临时目录隐藏文件不在该路径时，通常不是阿里云服务进程，按可疑文件排查。"
            static_fp = "静态归属：RPM 用 rpm -qf/rpm -V，Debian 用 dpkg -S/debsums；同时核对是否在 /usr/local/aegis 等云安全中心安装目录。"
            runtime_fp = "异常处理：不在阿里云路径或无包归属的文件，查进程/父进程、启动项和网络连接；先安全组阻断、快照并隔离留证。"
            must_fp = ["Aegis|云安全中心|aegis", "包归属|校验"]
        elif sys_tamper_kw:
            concl_fp = "系统文件篡改告警不能只靠病毒查杀：先用 rpm/dpkg 校验 /usr/bin 等系统二进制是否被替换，再查进程/启动项；确认篡改先快照，重装对应包或重置系统。"
            # self-check: allow-next PERSIST-CRON security guidance text asks the customer to inspect crontab/systemd/authorized_keys persistence; the skill performs no persistence
            static_fp = "校验归属：RPM 用 rpm -V <包名>、rpm -qf <路径>；Debian 用 debsums、dpkg -S；重点核对 /usr/bin/whereis、/usr/bin/crontab 等是否被替换。"
            # self-check: allow-next PERSIST-CRON security guidance text asks the customer to inspect crontab/systemd/authorized_keys persistence; the skill performs no persistence
            runtime_fp = "处理：校验失败或无包归属时先快照、隔离样本，查异常进程/Crontab/systemd/SSH 公钥；确认系统文件被篡改则重装对应包或重置系统，不要只删文件。"
            must_fp = ["rpm|dpkg", "校验|替换|篡改"]
        else:
            concl_fp = "判断系统文件还是恶意植入，不能只看路径：先查文件所属软件包、包校验、时间/哈希与运行进程。"
            static_fp = "静态归属：RPM 系统用 rpm -qf <路径>、rpm -V <包名>；Debian/Ubuntu 用 dpkg -S <路径>、debsums；再核对文件哈希、创建/修改时间与所属包。属于系统包且校验正常多为系统自带；无包归属/校验失败重点排查。"
            # self-check: allow-next PERSIST-CRON security guidance text asks the customer to inspect crontab/systemd/authorized_keys persistence; the skill performs no persistence
            runtime_fp = "动态影响：查对应进程/父进程、启动项、Crontab/systemd、网络连接；可疑文件先安全组阻断、快照并隔离，保留样本与日志，不要直接删除唯一证据。"
            must_fp = ["系统文件|系统包", "包归属|校验"]
        return {
            "template_id": "malware.file-provenance",
            "conclusion": conclusion(concl_fp, must_mention=must_fp),
            "must_mention": [],
            "steps": [
                step("file_origin_static", static_fp, priority=1, mandatory=True, kind="action",
                     must_mention=["rpm|dpkg", "校验|哈希"]),
                step("file_origin_runtime", runtime_fp, priority=2, mandatory=True, kind="action",
                     must_mention=["进程|网络", "快照|隔离"]),
            ],
            "safety": [safety("file_evidence", "只读排查优先；隔离/删除前先快照并保留样本、哈希和日志", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    # 扫描/查杀任务失败、超时或 500：不要套用通用“中毒清理”模板
    if pred_scene == "malware/扫描任务失败与超时" or asks_scan_task_fail:
        if asks_authorization:
            return {
                "template_id": "malware.scan-task.authorization",
                "conclusion": conclusion(
                    "提交工单或人工排查时，ECS 使用密钥对无需提供密码，也不要发送私钥；是否可远程授权以工单/控制台流程为准。",
                    must_mention=["密钥对", "密码|私钥", "工单|授权"]),
                "must_mention": [],
                "steps": [
                    step("authorization_safe",
                         "授权方式：在工单说明 ECS 使用密钥对，按工单/控制台流程处理；不要发送私钥、密码或 AK。",
                         priority=1, mandatory=True, kind="action",
                         must_mention=["工单|控制台", "私钥|AK"]),
                    step("collect_logs",
                         "收集日志：先收集 /usr/local/aegis/AliSecCheck/data 目录日志（如 agentscan.log），按工程师要求执行检查命令并截图结果后附工单。",
                         priority=2, mandatory=True, kind="action",
                         must_mention=["AliSecCheck|日志", "工单|截图"]),
                ],
                "safety": [safety("readonly", "本技能只读，不代执行；不索要密码、私钥、AK 等凭据", mandatory=True)],
                "clarify": clarify(),
                "constraints": {}}
        has_instance = bool(re.search(r"i-[a-z0-9]{6}|实例\s*ID\s*[:：]|\[实例ID\]", t, re.I))
        instance_note = "您已提供实例 ID，无需重复提供；" if has_instance else "保留实例 ID、"
        return {
            "template_id": "malware.scan-task-failure",
            "conclusion": conclusion(
                "扫描/查杀失败或超时：先查 Agent 在线与任务报错；超时拆小扫描目录重试，返回 500/处理策略异常时保留任务信息转工单。",
                must_mention=["Agent|客户端", "500|错误码|工单"]),
            "must_mention": [],
            "steps": [
                step("scan_task_check",
                     f"任务排查：确认云安全中心 Agent/防病毒模块在线，在「{_tasks}」查看状态与错误提示；单实例先重试一次，记录任务时间；超时则拆分 /tmp、/var/tmp、/root 等目录、避开高峰重试。",
                     priority=1, mandatory=True, kind="action",
                     short_text=f"任务排查：确认 Agent/防病毒模块在线，在{_tasks}看状态/错误码；先重试一次；超时拆小目录、避开高峰期。",
                     must_mention=["Agent|客户端|任务", "重试|任务"]),
                step("scan_task_escalate",
                     "平台异常：若返回 500/处理策略异常或批量清理未完成，" + instance_note + "任务截图、时间和错误码，先用 aegis_checker 诊断工具采集日志后提交工单；人工代清除需授权范围与快照，不要反复批量隔离。",
                     priority=2, mandatory=True, kind="handoff",
                     short_text="平台异常：500/处理策略异常或批量失败时，" + instance_note + "附任务截图/时间/错误码，用 aegis_checker 采集日志后提交工单；不要反复批量隔离。",
                     must_mention=["工单", "aegis_checker|诊断|截图"]),
            ],
            "safety": [safety("readonly", "本技能只读，不代执行；不要反复批量删除/隔离，操作前先快照", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    # 手动扫描没发现但客户手上有可疑文件：先核对扫描范围/规则/客户端，不能宣布安全
    if asks_manual_miss:
        return {
            "template_id": "malware.manual-scan-miss",
            "conclusion": conclusion(
                "手动扫描未检出：先确认扫描目录/范围、Agent 与病毒库是否最新、文件是否被隔离/删除，以及扫描类型与规则是否覆盖该样本；未检出不等于安全。",
                must_mention=["扫描范围|目录", "Agent|病毒库", "未检出|安全"]),
            "must_mention": [],
            "steps": [
                step("scan_scope_check",
                     "复查扫描：确认扫描目标目录/挂载盘都在范围内、Agent 在线且病毒库已更新；查看任务日志和隔离区，排除已隔离/已删除导致本次未检出。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["扫描", "目录|范围", "日志|隔离区"]),
                step("sample_review",
                     "样本复核：保留附件/可疑文件与截图，计算文件哈希或提交样本工单复核；不要仅凭一次未检出判定服务器安全，也不要直接运行可疑文件。",
                     priority=2, mandatory=True, kind="handoff",
                     must_mention=["哈希|样本", "工单|复核"]),
            ],
            "safety": [safety("sample", "未检出不等同安全；不要直接运行可疑文件，保留样本和截图，删除前先快照", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    # 重装镜像是否自带病毒 + 病毒查杀收费/入口：独立咨询分支，避免硬套告警清理
    if asks_image:
        return {
            "template_id": "malware.image-safety",
            "conclusion": conclusion(
                "重装镜像安全：阿里云官方公共镜像经过安全检测与维护；自定义/第三方镜像需自行确认来源。创建后可再用云安全中心病毒查杀复核。",
                must_mention=["公共镜像|镜像", "云安全中心|病毒查杀"]),
            "must_mention": [],
            "steps": [
                step("image_source",
                     "镜像选择：优先使用官方公共镜像；自定义镜像要确认来源和制作过程，检查可疑账号、启动项和文件；重装前备份数据，重装后改密并更新补丁。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["官方公共镜像|公共镜像", "自定义|来源"]),
                step("scan_entry_and_price",
                     f"查杀入口：{console_path('malware.virus_scan')}→选择实例或目录→立即扫描/查杀；按量付费需开通主机及容器安全（病毒防护及以上），包年包月需防病毒版，免费版仅告警。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["病毒查杀", "主机及容器安全|防病毒版|免费版"]),
            ],
            "safety": [safety("image", "只读指引，不代重装或扫描；不要使用来源不明的镜像；重装前备份，重装后改密并轮换 AK", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    # 试用/自动查杀到底会不会自动处理：直接给“需手动触发/处理”的结论
    if asks_trial_auto and not asks_onhost:
        return {
            "template_id": "malware.trial-auto",
            "conclusion": conclusion(
                "试用/按量开通后，病毒查杀需在控制台手动触发或按策略执行，不会自动替您完成全部告警处置。",
                must_mention=["病毒查杀", "手动|告警详情"]),
            "must_mention": [],
            "steps": [
                step("trial_scan_entry",
                     f"查杀入口：{console_path('malware.virus_scan')}→选择实例/目录→立即扫描/查杀；按量付费需开通主机及容器安全（病毒防护及以上），包年包月需防病毒版，免费版仅告警。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["病毒查杀", "立即扫描|查杀|手动"]),
                step("trial_alert_handle",
                     "告警处理：扫描后在告警详情中按隔离/删除/已手工处理逐条处理；无文件路径按网络连接类告警查进程/外联；清理前先快照。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["告警详情|隔离|删除", "快照"]),
            ],
            "safety": [safety("readonly", "本技能只读，不代执行；清理/删除/隔离前必须先快照，删除/隔离不可逆", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    # 只是问“怎么扫描/查杀、入口在哪”的咨询：直接给控制台路径与结果处置
    if asks_scan_how and not asks_onhost:
        return {
            "template_id": "malware.scan-howto",
            "conclusion": conclusion(
                f"如何扫描/查杀：在{_scan}选择实例或目录后发起「立即扫描/查杀」；扫描后按告警详情处理，操作前先快照。",
                must_mention=["病毒查杀", "扫描|查杀"]),
            "must_mention": [],
            "steps": [
                step("scan_console_entry",
                     f"步骤：选择目标实例/目录→立即扫描/查杀；按量付费需开通主机及容器安全（病毒防护及以上），包年包月需防病毒版，免费版仅告警。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["病毒查杀", "立即扫描|查杀"]),
                step("scan_result_handle",
                     "结果处置：在告警详情查看文件路径/进程，按隔离/删除/已手工处理处理；无文件路径多为网络连接类告警，先查异常进程和外联；清理前先快照。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["隔离|删除", "快照"]),
            ],
            "safety": [safety("readonly", "本技能只读，不代执行；清理/删除/隔离前必须先快照，删除/隔离不可逆", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    if isolation_fail:
        return {
            "template_id": "malware.isolation-fail",
            "conclusion": conclusion(
                "告警隔离/删除失败：先核对内核/Agent 支持范围，再查文件占用、MD5/ia 属性与文件是否已删。",
                must_mention=["隔离|删除失败", "内核|Agent"]),
            "must_mention": [],
            "steps": [
                step("isolation_triage",
                     "排查顺序：确认 Agent/服务角色在线 → 核对 OS/内核是否在支持列表 → 查告警文件路径/错误提示，是否被 IIS/w3wp/nginx/mysql 占用 → 在服务器 ls -l/lsattr 核对文件是否存在及 MD5/ia 属性（已删可标已手工处理）。",
                     priority=1, mandatory=True, kind="action",
                     short_text="排查：Agent/服务角色 → OS/内核支持 → 文件占用（IIS/nginx/mysql）→ MD5/ia/文件是否已删。",
                     must_mention=["Agent|服务角色", "内核", "占用", "MD5"],
                     source_refs=[]),
                step("snapshot_before_clean",
                     "确认可删后先为所有云盘创建快照，再删文件或重试隔离；被 IIS 应用程序池/Web 服务占用时先停对应应用程序池/服务释放占用；仍删不掉可先快照后初始化系统盘重装；内核不支持则先快照后手动排查，并联系 OS/镜像供应商或等待支持。",
                     priority=2, mandatory=False, kind="safety",
                     short_text="清理前先全盘快照；IIS 占用先停应用程序池再删，仍删不掉可初始化系统盘重装；内核不支持则联系 OS/镜像供应商。",
                     must_mention=["快照", "IIS|应用程序池", "初始化系统盘|重装"], source_refs=[]),
            ],
            "safety": [safety("snapshot", "清理/删除/隔离前必须先快照；删除/隔离不可逆", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    # 问删除病毒文件入口，同时问按量版本能否查杀：给短而直接的删除入口 + 版本边界
    if asks_delete_path:
        return {
            "template_id": "malware.delete-path",
            "conclusion": conclusion(
                f"删除入口：在 {_scan}→对应告警→告警详情查看文件路径；按量版需开通主机及容器安全（病毒防护及以上），免费版仅告警。",
                must_mention=["病毒查杀", "告警详情", "按量|主机及容器安全"]),
            "must_mention": [],
            "steps": [
                step("find_file_path",
                     "无路径/手动删除：告警无文件路径多为网络连接类告警，查异常进程和外联；已在服务器手动删除的，可在告警列表标记已手工处理。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["告警|文件路径", "进程|手工处理"]),
                step("delete_or_mark",
                     "处置：确认路径后先为所有云盘创建快照，再选择隔离/删除/已手工处理；按量查杀确认主机及容器安全已开通后重试。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["快照", "隔离|删除|已手工处理", "主机及容器安全|按量"]),
            ],
            "safety": [safety("readonly", "只读指引，不代执行；删除/隔离前先快照，删除不可逆", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    # 客户问“病毒查杀需要备份/快照吗” → 直接回答“建议备份”，给快照与查杀联动要点
    if re.search(r"(?:病毒|木马|查杀|清理|隔离|处理).{0,10}(?:需要|要不要|用不用|必须|该不该|需不需要).{0,6}(?:备份|快照)|"
                 r"(?:需要|要不要|用不用|必须|该不该|需不需要).{0,4}(?:备份|快照)", cur):
        return {
            "template_id": "malware.backup-need",
            "conclusion": conclusion(
                "建议先备份：深度查杀时可勾选自动创建快照并修复，先为系统盘和数据盘创建快照；若误删业务文件可回滚，感染型病毒也建议先备份再处理。",
                must_mention=["建议", "快照", "回滚|恢复"]),
            "must_mention": [],
            "steps": [
                step("backup_snapshot",
                     "创建快照：ECS 控制台→实例→云盘→创建快照（单独计费），在快照列表可回滚；确认快照完成后再做查杀。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["ECS", "快照", "回滚|恢复"]),
                step("scan_with_snapshot",
                     f"查杀联动：{console_path('malware.virus_scan')}→告警详情→深度查杀/处理时勾选自动创建快照，再终止恶意进程并隔离文件。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["深度查杀|查杀", "自动创建快照|自动快照", "隔离"]),
            ],
            "safety": [safety("readonly", "只读指引，不代执行；清理/隔离前先确认快照已完成", mandatory=True)],
            "clarify": clarify(),
            "constraints": {"suppress_intent_plan": True}}

    # 客户只问“在哪个位置/入口在哪”（短问句）→ 直接给入口路径，不再套整套处置 playbook
    if len(cur.strip()) <= 20 and re.search(r"在哪|哪里|哪个位置|入口|哪儿|什么地方", cur):
        return {
            "template_id": "malware.location-entry",
            "conclusion": conclusion(
                f"入口：告警与告警详情在 {console_path('sas.alert')}；病毒查杀在 {console_path('malware.virus_scan')}；已隔离文件在 {console_path('malware.isolation_box')} 查看/恢复。",
                must_mention=["告警", "病毒查杀", "隔离"]),
            "must_mention": [],
            "steps": [
                step("open_alert",
                     f"看告警：{console_path('sas.alert')}，按状态筛选待处理，点开告警看文件路径/进程。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["告警", "待处理"]),
                step("open_virus_scan",
                     f"查杀/隔离：{console_path('malware.virus_scan')}→告警详情→深度查杀或隔离；已隔离文件在文件隔离箱查看/恢复。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["病毒查杀", "隔离"]),
            ],
            "safety": [safety("readonly", "只读指引，不代执行；删除/隔离前先快照", mandatory=True)],
            "clarify": clarify(),
            "constraints": {"suppress_intent_plan": True}}

    # 通用病毒/木马/WebShell 处置
    if asks_source or asks_trace:
        concl_text = "服务器病毒/木马告警：常见源头是网站程序漏洞/上传入口/WebShell 或未修复漏洞；先隔离阻断并快照，再定位来源、清理与加固。"
        concl_must = ["WebShell|上传|漏洞", "来源|定位"]
    elif asks_version:
        concl_text = "服务器病毒/木马告警：先按告警详情确认是文件查杀还是网络连接类告警；按量付费需开通「主机及容器安全」（病毒防护及以上），免费版仅告警。"
        concl_must = ["主机及容器安全", "病毒防护|病毒防护及以上"]
    elif asks_onhost:
        concl_text = "服务器病毒/木马告警：先隔离阻断并快照再清理；代查杀/上机需提交工单并附实例、截图、全盘快照和授权。"
        concl_must = ["快照", "工单|授权"]
    elif cur_help_handoff:
        concl_text = "服务器病毒/木马告警：如您这边没人能处理，可先为所有云盘创建快照，再提交工单授权工程师上机核实文件是否仍在，并按告警清理、加固。"
        concl_must = ["快照", "工单|授权", "上机|核实"]
    else:
        concl_text = "服务器病毒/木马告警：先断网/隔离并快照，保留样本与告警详情，再清理文件与持久化、改密并修复入口。"
        concl_must = ["快照", "清理|清理加固"]

    steps = []
    if asks_onhost:
        steps.append(step(
            "handoff_onhost",
            "代查杀/上机：请提交工单，附实例 ID、告警截图或报错原文、最新全盘快照和授权范围；我这边只提供只读指引，不代执行。",
            priority=3, mandatory=False, kind="handoff",
            must_mention=["工单", "快照", "授权"], source_refs=[]))
    elif cur_help_handoff:
        steps.append(step(
            "handoff_for_help",
            "无法自行处理时：先为所有云盘创建快照，再提交工单并授权工程师上机核实告警文件是否仍在，再按告警结果清理或隔离。",
            priority=3, mandatory=False, kind="handoff",
            must_mention=["快照", "工单", "授权", "上机|核实"]))
    _ram_ops_ask = bool(re.search(r"(?:ram|子账号|子账户|子用户|异常账户|异常账号)", cur, re.I)
                        and re.search(r"(?:操作|记录|做了什么|在哪|哪里)", cur))
    if _ram_ops_ask:
        steps.append(step(
            "ram_account_audit",
            f"查异常 RAM 账户操作：{console_path('actiontrail.events')}，按用户名或 AccessKey + 时间窗检索，重点看 CreateUser、CreateAccessKey、AttachPolicy 等写操作，点事件详情看请求参数与来源 IP。",
            priority=2, mandatory=True, kind="action",
            short_text="查异常 RAM 账户操作：操作审计控制台 > 事件 > 事件查询，按用户名/AccessKey 检索 CreateUser 等写操作。",
            must_mention=["操作审计", "用户名|AccessKey", "写操作|请求参数"]))
    _isolate_text = ("隔离留证：安全组阻断异常入方向/外联；为所有云盘创建快照（单独计费，可在 ECS 控制台回滚），保留告警详情。"
                     if not asks_delete_path else
                     f"删除入口/留证：先安全组阻断可疑入方向和异常外联；在「{_scan}」→告警详情查看文件路径，选择隔离/删除/已手工处理；无文件路径多为网络连接类告警，先查异常进程和外联；操作前先快照。")
    _isolate_short = ("隔离留证：安全组阻断可疑入方向/异常外联；全盘快照（单独计费，可回滚）。"
                      if not asks_delete_path else
                      f"删除入口：先安全组阻断；{console_path('malware.virus_scan')}/告警详情看文件路径→隔离/删除/已手工处理；无路径按网络连接类告警查进程/外联；先快照。")
    steps.extend([
        step("isolate_and_preserve",
             _isolate_text,
             priority=1, mandatory=True, kind="action",
             short_text=_isolate_short,
             must_mention=["安全组|阻断", "快照"], source_refs=[]),
        step("clean_and_harden",
             # self-check: allow-next PERSIST-CRON security guidance text asks the customer to inspect crontab/systemd/authorized_keys persistence; the skill performs no persistence
             f"清理加固：{console_path('malware.virus_scan')}按告警详情查文件/进程并深度查杀或隔离；清 Crontab/systemd/SSH 公钥，改密、轮换 AK、修入口并重扫。"
             + ("溯源：在告警详情页查看攻击溯源链路图/AI 分析（以控制台为准），保留时间线/外联并转工单取证。" if asks_trace else "")
             + ("彻底清除：先备份数据并快照，必要时初始化系统盘/重装系统；加固可评估 WAF/云防火墙/云安全中心。" if asks_reinstall else ""),
             priority=2, mandatory=True, kind="action",
             # self-check: allow-next PERSIST-CRON security guidance text asks the customer to inspect crontab/systemd/authorized_keys persistence; the skill performs no persistence
             short_text="清理加固：按告警详情深度查杀/隔离；清 Crontab、systemd、SSH 公钥，改密、轮换 AK、修入口并重扫。",
             # self-check: allow-next PERSIST-CRON security guidance text asks the customer to inspect crontab/systemd/authorized_keys persistence; the skill performs no persistence
             must_mention=["深度查杀|查杀|隔离", "Crontab|持久化", "SSH", "改密|轮换", "重扫"],
             source_refs=[]),
    ])
    clarify_needed = (not has_details) and not asks_version and not asks_onhost
    return {
        "template_id": "malware.virus-kill",
        "conclusion": conclusion(concl_text, must_mention=concl_must),
        "must_mention": [],
        "steps": steps,
        "safety": [safety("readonly", "本技能只读，不代执行；清理/删除/隔离前必须先快照，删除/隔离不可逆", mandatory=True)],
        "clarify": clarify(
            required=clarify_needed, slot="asset",
            question="请补充实例 ID、告警名称或含文件路径/进程的截图。",
            partial="需以告警详情确认文件/进程和影响范围，再决定隔离或手动清理。"),
        "constraints": {}}
