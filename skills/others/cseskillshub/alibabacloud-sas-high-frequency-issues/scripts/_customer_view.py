#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""对客答案契约（Answer Contract / customer_view）。

- 对客只输出 customer_answer；本文件的意图计划、引用和校验均属内部审计；
- 事实来自 audit_contract（API facts / root / t5）与确定性场景模板；
- 模板输出带 source_refs，并对 must_mention / 意图覆盖 / 禁用词 / 长度校验；
- 已接入部分子场景的确定性模板，未接入场景回退 legacy。
"""
import re

from _guardrails import sanitize_answer
from _report import ANSWER_BUDGETS, _clean_customer_text, _clip, _pick_customer_link

SCHEMA_VERSION = 1

_CONSOLE_PATHS = None

def _load_console_paths():
    global _CONSOLE_PATHS
    if _CONSOLE_PATHS is None:
        import json, os
        fp = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "references", "console-paths.json")
        try:
            with open(fp, encoding="utf-8") as f:
                _CONSOLE_PATHS = (json.load(f) or {}).get("paths") or {}
        except Exception:
            _CONSOLE_PATHS = {}
    return _CONSOLE_PATHS

def console_path(key):
    """Versioned console path lookup from references/console-paths.json.

    The KB is the single source of truth for customer-facing console paths.
    Never pass a hardcoded path here: if the entry is missing/inactive the KB
    fallback wording is returned instead.
    """
    item = _load_console_paths().get(key) or {}
    if item.get("status") == "active" and item.get("path"):
        return item["path"]
    return item.get("fallback") or ""


def console_chain(key, root=""):
    """Compact customer-facing chain, e.g. '云安全中心→总览→按量付费服务'."""
    p = console_path(key)
    if not p:
        return root
    chain = "→".join(x.strip() for x in p.split(">") if x.strip())
    return f"{root}→{chain}" if root else chain


def console_entry(key):
    """Path + fallback clause for customer-facing guidance."""
    item = _load_console_paths().get(key) or {}
    p = console_path(key)
    fb = item.get("fallback") or ""
    return f"{p}（{fb}）" if fb else p

# 对客文本中绝不允许出现的内部/审计词
FORBIDDEN_RE = re.compile(
    r"T1-\d+|ANON-\d+|SG\d+|CL-\d+|FP-[A-Za-z0-9]+|observed|HybridSwitch|HybridPaidStatus|认知纠偏|该账号事实|五态|留痕|深读|E 级|K\d+(?!\w)"
)

BUILDER_MODULES = {
    "billing/不知情开通与自动续费": ("areas.billing.customer_view", "build"),
    "billing/包年包月自动续费与退订": ("areas.billing.customer_view", "build"),
    "billing/多产品后付费明细与关闭边界": ("areas.billing.customer_view", "build"),
    "billing/账号级付费产品自查": ("areas.billing.customer_view", "build"),
    "billing/Agentic新功能计费": ("areas.billing.customer_view", "build"),
    "vulnerability/应用层漏洞通告解读与自助判定": ("areas.vuln.customer_view", "build"),
    "vulnerability/公开漏洞覆盖范围与试用": ("areas.vuln.customer_view", "build"),
    "malware/病毒查杀与隔离入口": ("areas.threat.customer_view", "build"),
    "malware/扫描任务失败与超时": ("areas.threat.customer_view", "build"),
    "malware/文件归属-系统文件与植入": ("areas.threat.customer_view", "build"),
    "web-tamper/篡改暗链与跳转": ("areas.threat.customer_view", "build"),
    "ak-leak/AK泄露与异常子账号": ("areas.access.customer_view", "build"),
    "ak-leak/ACK-RAM角色与STS临时凭据": ("areas.access.customer_view", "build"),
}

MODE_STEP_CAP = {
    "answer_short": 1,
    "answer_steps": 2,
    "answer_complex": 3,
    "answer_full": 5,
    "clarify": 0,
    "clarify_plus": 0,
}

# 意图记录 -> 对客可见句（每条含可见答案与契约 must_mention）。
# 这里按意图语义（intent id）固化，避免过拟合；文本保持短句以守住长度上限。
INTENT_SPECS = {
    "B1": ("关闭后仍扣费多为关闭前当日用量按 T+1 结算，次日不再新增；核对关闭时间与账单。", "T+1|次日|关闭时间"),
    "B2": ("按量付费按小时计费、次日 T+1 出账；包年包月与按量模块可并存，以账单计费项为准。", "T+1|账单|按量"),
    "B3": ("关闭后当日已用时长会在次日 T+1 结算，之后不再新增按量费用。", "T+1|不再|次日"),
    "B4": (f"停止计费：{console_chain('billing.postpay_services', '云安全中心')}→逐项/一键关闭。", "总览|按量付费服务|关闭"),
    "B5": (f"到{console_chain('billing.postpay_services', '云安全中心')}核对各模块开关并逐项关闭。", "总览|模块|关闭"),
    "B6": (f"自动续费/到期扣费：到{console_path('billing.resource_renewal')}（自动续费）找到云安全中心订单并关闭。", "资源续订|自动续费|关闭"),
    "B7": ("退费/补偿需按订单状态与账单人工评估，不承诺结果。", "退费|退款|人工"),
    "B8": ("欠费状态以费用与成本为准；关闭按量后仅保留免费版能力，是否结清按您的账单状态处理。", "欠费|费用与成本|免费版"),
    "B9": (f"费用明细：{console_path('billing.bill_detail')}→按产品筛云安全中心，核对计费项与用量。", "账单详情|计费项|用量"),
    "B10": ("账单按产品筛选确认归属；云安全中心费用只在「云安全中心」产品下列出。", "按产品|账单|云安全中心"),
    "B11": (f"模块开通/关闭：在{console_chain('billing.postpay_services', '云安全中心')}核对并关闭对应模块。", "总览|模块|关闭"),
    "B12": (f"开通时间/来源：{console_path('billing.orders')}看开通时间，{console_path('actiontrail.events')}查开通操作。", "订单|操作审计|开通"),
    "B13": ("异常告警/后门提示与扣费无直接对应关系，以账单计费项和开通记录为准。", "告警|账单|计费项"),
    "B14": ("免费版/试用版仅基础能力；产生费用以账单计费项和当前版本权益为准。", "免费版|试用|账单"),
    "B15": (f"ECS 费用：{console_path('billing.bill_detail')}→用量明细按实例看规格/云盘/带宽/快照，SAS 单独列。", "ECS|用量明细|带宽"),
    "B16": (f"费用对应资源：{console_path('billing.bill_detail')}按产品与资源核对；ACK 是否开通以账单和操作审计为准。", "资源|账单|ACK"),
    "B17": ("免费防护不自动升级收费；免费版仅基础能力，额外扣费看账单计费项。", "免费版|自动|账单"),
    "B18": (f"自动续费在{console_path('billing.resource_renewal')}关闭；已续费订单按页面退订，退款以页面为准。", "资源续订|自动续费|退订"),
    "B19": (f"误触弹窗后的收费项目：到{console_path('billing.postpay_services')}逐项关闭，再到账单核对计费项。", "总览|按量付费服务|关闭"),
    "B20": (f"开通是否默认勾选以订单/操作审计记录为准；可在{console_path('billing.orders')}与操作审计核对。", "订单|操作审计|开通"),
    "B21": (f"开通按量/后付费：{console_chain('billing.postpay_services', '控制台')}选择功能并确认计费说明。", "总览|按量付费|开通"),
    "B22": (f"关闭按量/后付费：{console_chain('billing.postpay_services', '云安全中心')}→逐项/一键关闭。", "总览|按量付费服务|关闭"),
    "V1": ("是否受影响看是否实际安装受影响组件及版本，不是看操作系统。", "组件|版本|影响"),
    "V2": ("未检出先确认资产已接入、组件在扫描范围，再看漏洞管理记录与扫描周期。", "资产|漏洞管理|扫描"),
    "V3": ("修复按公告升级组件/打补丁；暂不能升级用官方缓解，修复前先快照。", "升级|补丁|缓解"),
    "V4": ("修了仍报先确认已升级到不受影响版本、重启生效，并在漏洞管理复扫。", "版本|重启|复扫"),
    "V5": ("容器内组件需单独核对，宿主机扫描结果不能代表容器内组件。", "容器|组件"),
    "V6": ("漏洞扫描周期/开关以控制台漏洞管理设置为准。", "漏洞管理|扫描|周期"),
    "V7": ("安全报告/评分可在云安全中心安全报告/安全评分页查看，按资产汇总。", "安全报告|评分"),
    "V8": ("未装该组件仍收到通告：先确认资产清单与安装路径，再在漏洞管理忽略。", "资产|忽略|漏洞管理"),
    "V9": ("自查 PHP：服务器执行 php -v 或 rpm/dpkg 查询，确认实际运行版本。", "php|版本"),
    "V10": ("通告发送范围由官方公告和资产匹配决定；未安装组件的资产通常无实际影响。", "通告|组件|资产"),
    "V11": (f"是否开启漏洞扫描在{console_chain('vulnerability.vuln_management', '云安全中心')}查看，可发起扫描或等待周期扫描。", "漏洞管理|扫描"),
    "V12": ("漏洞修复是否收费/能否一键修复取决于版本和漏洞类型；应用/应急漏洞通常需手动。", "版本|一键修复|手动"),
    "V13": ("确认未安装受影响组件且不在影响范围，可在漏洞管理忽略该告警。", "忽略|漏洞管理"),
    "V14": ("云安全中心覆盖在漏洞管理/已支持漏洞核对；WAF/云防火墙以各自公告为准。", "漏洞管理|WAF|云防火墙"),
    "V15": ("服务器升级由您执行：先快照，再按公告命令升级组件，最后复扫验证。", "快照|升级|复扫"),
    "V16": ("第三方工具不能替代官方升级方案；按公告手动修复或转人工支持，不承诺代升级。", "官方|升级|人工"),
    "V17": ("通告说明组件漏洞的影响与修复要求；是否影响本账号看实际安装情况。", "组件|版本|影响"),
    "V18": ("PHP 漏洞修复：确认实际版本后按公告升级到不受影响版本并重启，再复扫。", "PHP|升级|复扫"),
    "V19": ("确认业务是否使用 PHP 及版本：检查 Web 配置与实际进程/版本，不要只看是否安装。", "PHP|版本|进程"),
    "V20": ("协助升级/回拨需人工评估，本技能只给升级与验证步骤。", "人工|升级"),
    "V21": ("安全防御报告在云安全中心报表/报告页查看，账号漏洞记录在漏洞管理查看。", "报告|漏洞管理"),
    "V22": ("后台/网站是否受 PHP 漏洞影响，需确认实际运行组件和版本；无法查看后台内容。", "组件|版本"),
    "V23": ("CVE 是否影响业务看资产是否使用受影响组件及暴露面，不能只凭 CVE 名称判断。", "CVE|组件|影响"),
    "V24": ("漏洞风险取决于组件暴露与可被利用条件；先确认资产影响范围再修复。", "组件|影响|修复"),
    "V25": ("漏洞提醒不等于已被入侵；是潜在风险提示，是否被利用需查告警和日志。", "漏洞|告警|日志"),
    "V26": ("漏洞修复责任：云平台负责平台与扫描能力，客户负责资产内组件升级。", "平台|客户|升级"),
    "V27": ("Java/Druid 等组件漏洞：确认实际版本，按公告升级到不受影响版本并复扫。", "版本|升级|复扫"),
    "F1": ("修复失败按错误码/截图定位原因，常见为第三方主动防御拦截、内核不匹配或组件问题。", "错误码|原因|内核"),
    "F2": ("修复失败后先确认阻塞进程/内核支持，再重试；修前先快照。", "重试|内核|快照"),
    "F3": ("修复失败是否影响核心防护，以告警详情和版本权益为准，不能一概而论。", "核心|版本|告警"),
    "F4": ("客户端版本与升级方式在云安全中心 Agent 管理页查看，按页面升级。", "Agent|版本|升级"),
    "F5": ("应用/应急漏洞通常无一键修复；是否支持取决于漏洞类型和版本权益。", "一键修复|版本|手动"),
    "T1": (f"查杀入口：{console_path('malware.virus_scan')}→告警详情，可隔离/删除/标记已手工处理。", "病毒查杀|隔离|删除"),
    "T2": ("查杀/隔离失败：先确认 Agent 在线、磁盘空间与权限，再看任务错误码或提交工单。", "Agent|错误码|工单"),
    "T3": ("病毒查杀/隔离需主机及容器安全（病毒防护及以上）；免费版仅告警。", "主机及容器安全|病毒防护|免费版"),
    "T4": (f"文件删除入口：{console_path('malware.virus_scan')}→告警详情看文件路径；无路径按网络连接告警查进程。", "病毒查杀|文件路径|进程"),
    "T5": ("病毒来源常见为网站漏洞、上传入口或 WebShell；隔离后清持久化并重扫。", "漏洞|上传|WebShell"),
    "T9": ("文件防篡改在对应模块开通/配置；先确认版本权益，再在防护策略中启用。", "防篡改|版本|策略"),
    "T10": ("任务进度/取消看病毒查杀页右上角「任务管理」。", "进度|取消"),
    "T11": ("处置后无法登录：先检查安全组/登录方式与是否误阻断，再通过快照恢复或工单核实。", "安全组|快照|工单"),
    "T12": ("关闭「超过7天未全面扫描」提醒：在通知/告警设置中调整通知项。", "扫描|通知|设置"),
    "T13": (f"病毒防护资源包/授权绑定在{console_chain('sas.authorization.subscription', '云安全中心')}查看和绑定。", "资源包|授权|绑定"),
    "T14": ("木马/后门文件可在病毒查杀告警详情隔离/删除；批量一键查杀以版本和页面能力为准。", "病毒查杀|隔离|删除"),
    "T15": ("镜像是否带毒看镜像来源与制作过程；可疑镜像先快照并在隔离环境核查。", "镜像|来源|快照"),
    "T17": ("病毒创建异常 RAM 用户：在 RAM 控制台查用户与 AK，操作审计查创建来源并轮换。", "RAM|操作审计|轮换"),
    "T18": ("WebShell/异常外联：先安全组阻断并快照，查进程/连接，清理后改密并重扫。", "安全组|快照|进程"),
    "T19": (f"查杀/隔离按量费用：{console_chain('billing.postpay_services', '云安全中心')}查看并关闭对应模块。", "总览|按量付费|关闭"),
    "T20": ("恶意代码处置：先隔离阻断并快照，再查文件/进程、清持久化、改密并重扫。", "隔离|快照|重扫"),
    "T22": (f"全面恶意代码扫描：{console_path('malware.virus_scan')}→发起扫描/查看任务；取消以页面为准。", "病毒查杀|扫描|任务"),
    "T23": ("服务器被入侵后先隔离快照，再查进程/持久化/外联，清理后改密重扫；取证转工单。", "快照|进程|重扫"),
    "K1": ("AK 泄露处置：先禁用/删除异常 AK 与子账号，再轮换仍在使用凭据，查操作审计影响面。", "AK|禁用|操作审计"),
    "K2": ("定位创建者：操作审计按时间窗查 CreateUser/AttachPolicy；平台侧实名归因转工单。", "操作审计|CreateUser|工单"),
    "K3": ("处置顺序：先建新 AK 替换验证，再禁用/删除旧 AK，开 MFA、最小权限。", "禁用|轮换|MFA"),
    "K4": ("影响面看异常调用是否成功及是否写操作；无告警不等于无风险。", "调用|影响面|风险"),
    "K5": ("审计证据：操作审计按 AK、时间窗、事件名查 CreateUser/AttachPolicy/RunCommand/DNS 修改。", "操作审计|时间窗|事件"),
    "K6": ("异常消费退款/赔付属人工个案，需提交工单核实，不承诺结果。", "退款|赔付|工单"),
    "K7": ("账号被风控限制需按提示提交申诉/解禁材料，是否解除以人工审核为准。", "风控|解禁|人工"),
    "K8": (f"异常账单：{console_path('billing.bill_detail')}按产品与账期核对，结合操作审计定位异常调用与资源。", "账单|操作审计"),
    "K9": ("RAM 用户创建时间/方式：操作审计查 CreateUser/RamCreateUser 记录，控制台查看创建时间。", "操作审计|RAM|创建时间"),
    "K10": ("RAM 用户登录后能否查看 AccessKey 以 RAM 权限为准；AK 只在创建时显示一次。", "AccessKey|RAM|权限"),
    "K11": ("AppKey/来源 IP：查操作审计与网络日志确认调用来源；平台侧追查转工单。", "AppKey|来源|工单"),
    "K12": ("执行 ID/AccessKey 使用位置：操作审计按 AccessKey 和时间窗查调用记录。", "AccessKey|操作审计|时间窗"),
    "K13": ("被删除/变更的 DNS 记录：在云解析 DNS 的操作日志与操作审计核对修改记录。", "DNS|操作日志|操作审计"),
    "K14": ("是否被黑/MFA 绕过：查登录与操作审计记录，确认 MFA 开启情况和异常入口。", "登录|操作审计|MFA"),
    "K15": ("ACK 角色/STS 凭据泄露：轮换角色与临时凭据，查信任策略、RBAC 和操作审计。", "RAM角色|STS|操作审计"),
    "K16": ("凭据被窃取原因：查泄露页面的调用来源、主机进程和 AccessKey 使用记录。", "调用|AccessKey|进程"),
    "K17": ("ECS 被攻击后先隔离快照并查进程/外联，清持久化改密重扫；取证转工单。", "快照|进程|重扫"),
    "K18": ("被风控冻结：按提示提交申诉/解禁材料，人工审核结果为准。", "风控|申诉|人工"),
    "K19": ("不代删后门账号/异常 RAM 用户；请在 RAM 控制台确认后自行禁用删除并轮换。", "不代|RAM|自行"),
    "K20": ("异常调用未告警：查操作审计与告警设置，确认是否在监控范围和时间内。", "操作审计|告警|监控"),
    "K21": ("最小权限/STS：按需授予最小权限并用 STS 临时凭据，避免长期 AK。", "最小权限|STS|临时凭据"),
    "K23": ("AK 已禁用仍告警：旧调用失败告警可能延迟，核对告警时间和调用是否全部失败。", "AK|告警|时间"),
    "X1": ("该诉求超出本技能范围，需对应产品/人工渠道处理，本技能仅处理云安全中心。", "超出|人工|对应产品|云安全中心"),
    "X2": ("该诉求涉及第三方/外部厂商，需对应渠道处理，本技能仅处理云安全中心。", "第三方|外部|云安全中心"),
    "X3": ("该诉求属于其他云产品，本技能仅处理云安全中心，请联系对应产品支持。", "其他云产品|对应产品|云安全中心"),
}


def _clean(text):
    return _clean_customer_text(text or "")


def capability_facts(contract, capability_id=None):
    """Fact Plane accessor: (facts, state) for one capability or all results.

    state comes from _evidence._result_state: ok | partial | unavailable | empty.
    """
    ev = (contract or {}).get("capability_evidence") or {}
    facts, states = {}, []
    for r in ev.get("results") or []:
        if capability_id and r.get("capability_id") != capability_id:
            continue
        states.append(r.get("state") or "unknown")
        facts.update(r.get("facts") or {})
    if states:
        state = states[0]
    else:
        state = ev.get("state") or "none"
    return facts, state


def step(sid, text, priority=1, mandatory=False, kind="action", short_text=None,
         must_mention=None, source_refs=None):
    return {
        "id": sid,
        "priority": priority,
        "mandatory": bool(mandatory),
        "kind": kind,
        "text": _clean(text),
        "short_text": _clean(short_text) if short_text else None,
        "must_mention": list(must_mention or []),
        "source_refs": list(source_refs or []),
    }


def conclusion(text, must_mention=None):
    return {"text": _clean(text), "must_mention": list(must_mention or [])}


def safety(code, text, mandatory=True, when=None):
    return {"code": code, "mandatory": bool(mandatory), "text": _clean(text),
            "when": list(when or [])}


def clarify(required=False, slot=None, question=None, partial=None):
    return {"required": bool(required), "slot": slot,
            "question": _clean(question) if question else None,
            "partial_conclusion": _clean(partial) if partial else None}


def _load_builder(scene):
    spec = BUILDER_MODULES.get(scene)
    if spec:
        mod_name, fn_name = spec
        try:
            # self-check: allow-next EXEC-IMPORT module name comes from the static internal allowlist table, never from customer input
            mod = __import__(mod_name, fromlist=[fn_name])
            return getattr(mod, fn_name)
        except Exception:
            return None
    try:
        # self-check: allow-next EXEC-IMPORT generic contract builder is a static internal module
        from areas.generic_contract import has_contract, customer_view
        if has_contract(scene):
            return customer_view
    except Exception:
        pass
    return None


_CLARIFY_REQ_RE = re.compile(r"^(?:请补充|请提供|请)\s*[，,：:]?\s*")


def _clarify_line(q):
    """Render a single-turn clarification line without doubling the request prefix."""
    q = _clean(q or "")
    q = _CLARIFY_REQ_RE.sub("", q)
    return ("如方便请补充：" + q) if q else ""


def build_customer_view(customer_text, contract):
    """Return customer_view dict for supported scenes, else None (legacy fallback)."""
    contract = contract or {}
    scene = contract.get("pred_scene") or ""
    builder = _load_builder(scene)
    if not builder:
        return None
    # In multi-turn conversations, `text` can be the concatenation of all customer
    # turns; branch detection must use the current (last) turn, otherwise an earlier
    # turn's keyword can keep hijacking later answers (e.g. file-provenance -> malware).
    lines = [x.strip() for x in str(customer_text or "").splitlines() if x.strip()]
    # A pasted official-doc URL often occupies the last line; it must not hide the
    # actual question line from branch detection.  When the caller passes the
    # current turn explicitly (and may append same-turn OCR), keep the whole
    # current message: a multi-line message is still one customer turn.
    current_hint = str(((contract.get("current_turn") or {}).get("text")) or "").strip()
    raw_text = str(customer_text or "")
    if current_hint and raw_text.strip().startswith(current_hint):
        builder_text = raw_text
    else:
        meaningful = [x for x in lines if not re.match(r"^https?://", x, re.I)]
        builder_text = meaningful[-1] if meaningful else (lines[-1] if lines else raw_text)
    context_text = contract.get("context_text") or customer_text or ""
    def _needs_context_fallback(t):
        # History may disambiguate a short anaphoric follow-up, but must not
        # re-inject an old branch into a new substantive customer turn.
        t = (t or "").strip()
        if not t:
            return True
        return len(t) <= 12 and bool(re.search(r"这个|那个|这条|它|这样|怎么|如何|为什么|吗|呢|不|没|[?？]", t))

    try:
        view = builder(builder_text, contract)
        if not view and builder_text != context_text and _needs_context_fallback(builder_text):
            # A1: current turn remains the branch authority; use prior context
            # only for short anaphora/continuity follow-ups.
            view = builder(context_text, contract)
    except Exception:
        return None
    if not view:
        return None
    view = dict(view)
    mode = contract.get("answer_mode") or view.get("mode") or "answer_steps"
    view["schema_version"] = SCHEMA_VERSION
    view["scene"] = scene
    view["mode"] = mode
    view.setdefault("template_id", scene.split("/")[0] + "")
    constraints = dict(view.get("constraints") or {})
    # Keep all customer_view answers within the strict-green 350-character
    # window; modes such as answer_complex used to allow 400. Mandatory steps
    # retain priority and optional steps/links are dropped first by the renderer.
    constraints.setdefault("max_chars", min(int(ANSWER_BUDGETS.get(mode, 300)), 350))
    constraints.setdefault("max_actions", MODE_STEP_CAP.get(mode, 3))
    constraints.setdefault("forbidden_terms", [])
    view["constraints"] = constraints
    # 降级/凭证不可用：必须显式说明未取到账号事实（与 audit_contract 一致）
    cg = contract.get("credential_gate") or {}
    if contract.get("degraded") or cg.get("ok") is False:
        # 只作可选说明：不挤占 mandatory 的答案步骤，也不触碰禁用词
        view.setdefault("optional_notes", []).insert(
            0, "说明：未取到账号数据，以下为通用口径与自助路径")
    # 链接复用现有白名单（只在渲染时决定是否放得下）
    link = "" if view.get("no_doc_link") else _pick_customer_link(contract)
    if link:
        view["link_text"] = link
    # Read-only capability evidence is a customer-safe, bounded fact sentence.
    # The renderer appends optional notes only when the answer budget allows;
    # it never displaces mandatory safety or action steps.
    _cev = (contract or {}).get("capability_evidence") or {}
    view["capability_state"] = _cev.get("state") or "none"
    cap_brief = str((_cev or {}).get("brief") or "").strip()
    if cap_brief:
        # Keep the evidence note separate so the renderer can reserve budget for
        # it instead of appending it only after mandatory steps have consumed
        # the whole 350-character strict-green window.
        # The account-impact decision template already states the count in its
        # conclusion; do not repeat the evidence sentence there.
        if (view.get("template_id") != "vuln.account-impact-decision"
                and not view.get("capability_note_in_conclusion")):
            view["capability_evidence_note"] = cap_brief
        notes = view.setdefault("optional_notes", [])
        if cap_brief in notes:
            notes.remove(cap_brief)
        constraints["max_chars"] = min(int(constraints.get("max_chars") or 350), 350)
    # 内部意图记录 -> 对客可见意图计划。
    view["intent_plan"] = ([] if (view.get("constraints") or {}).get("suppress_intent_plan")
                           else _intent_plan_from_contract(contract))
    # 客户已明确使用 PHP 5.x 时，“通告发送范围/未安装组件无影响”不是当前诉求，避免补充行造成冗余。
    if view.get("template_id") == "vuln.php2shell" and re.search(r"php\s*5|php5|5\.6|5\.4", builder_text, re.I):
        view["intent_plan"] = [p for p in view["intent_plan"] if p.get("intent_id") != "V10"]
    return view


def _intent_covered(text, must_mention):
    low = (text or "").lower()
    alts = [a.strip().lower() for a in str(must_mention or "").split("|") if a.strip()]
    return (not alts) or any(a in low for a in alts)


def _clean_intent_evidence(intent):
    s = _clean((intent or {}).get("evidence") or (intent or {}).get("reason") or "")
    s = re.sub(r"[；;，,]?\s*转派目标[^；。]*", "", s)
    s = re.sub(r"(?:handoff_target|handoff|转人工|不代执行|仅引导|该账号事实|五态|留痕|T1-?\d+)",
               "", s, flags=re.I)
    s = re.sub(r"\b(?:Describe|List|Get|Lookup|Create|Delete|Update)[A-Za-z0-9_]+\b", "", s)
    s = re.sub(r"\.?\s*Cves\[\]\.Solution", "官方公告修复方案", s, flags=re.I)
    s = re.sub(r"明示不支持\s*[＋+]\s*替代\s*[:：]?", "", s)
    s = re.sub(r"\s*[→>]\s*诚实转接", "，可提交工单由人工协助", s)
    s = re.sub(r"诚实转接", "转人工协助", s)
    s = re.sub(r"[；;，,]{2,}", "；", s).strip("；，。 ")
    return _clip(s, 72)


_INTENT_KEYWORDS = [
    "费用", "扣费", "账单", "开通", "关闭", "续费", "退款", "退费", "欠费", "按量",
    "漏洞", "修复", "受影响", "忽略", "试用", "CVE", "PHP",
    "病毒", "查杀", "隔离", "扫描", "木马", "植入", "文件", "进程", "系统",
    "AK", "RAM", "STS", "操作审计", "凭据", "子账号", "创建", "轮换", "集群",
    "篡改", "暗链", "跳转", "网页", "告警", "日志", "资产", "授权", "基线", "处置",
]


def _intent_visible(intent):
    iid = str((intent or {}).get("id") or "")
    spec = INTENT_SPECS.get(iid)
    if spec:
        return _clean(spec[0]), spec[1]
    if iid == "I-MAIN":
        topic = re.sub(r"^主[：:]\s*", "", str((intent or {}).get("text") or "")).strip()
        topic = _clean(topic)
        if "账号级付费产品" in topic:
            # This template already carries the complete boundary + self-check
            # path; do not append a generic “关于…” supplement.
            return "费用与成本/账单/订单与云安全中心控制台自查", "费用与成本|账单|总览"
        if topic:
            answer = f"关于「{_clip(topic, 28)}」：请按上述官方路径核对，并以控制台/账单实际记录为准。"
            low = topic.lower()
            hits = [k for k in _INTENT_KEYWORDS if k.lower() in low]
            if hits:
                must = "|".join(list(dict.fromkeys(hits[:3])))
            else:
                parts = [x for x in re.split(r"[/、，；,;。\s]+", topic) if len(x) >= 2]
                must = "|".join(parts[:3]) if parts else _clean(topic)[:8]
            return answer, must
    answer = _clean_intent_evidence(intent)
    if not answer:
        topic = _clean((intent or {}).get("text") or "")
        if topic:
            answer = f"关于「{_clip(topic, 24)}」，请按上述步骤核对。"
    if not answer:
        return "", ""
    # Fallback coverage uses concrete content chunks (not an ellipsis-truncated
    # string), so renderer/check agree for area-specific I-MAIN entries.
    parts = [x for x in re.split(r"[/、，；,;。\s]+", answer) if len(x) >= 2]
    must = "|".join(parts[:3]) if parts else answer[:8]
    return answer, must


def _intent_plan_from_contract(contract):
    """Turn the internal intent record into visible customer obligations."""
    si = (contract or {}).get("skill_intents") or {}
    ctx = (contract or {}).get("intent_context") or {}
    cur_idx = ctx.get("current_turn_index")
    rows = []
    for o in si.get("intents") or []:
        role = o.get("role")
        disp = o.get("disposition") or ""
        if role == "non_diagnostic":
            continue
        # Capability-limit diagnostics (CL-*) are internal guard observations, not
        # customer intents; X* out-of-domain entries below still get explicit bounds.
        if str(o.get("id") or "").startswith("CL-"):
            continue
        # Do not replay an old secondary intent on every later turn. Keep main
        # intents and intents tied to the current turn (or without source index).
        src = o.get("source_turns") or []
        if role != "main" and cur_idx is not None and src and cur_idx not in src:
            continue
        if role == "main":
            required = True
        elif role in ("secondary", "out_of_domain"):
            required = disp in ("answered", "resolved", "handoff", "refused")
            if disp == "queued":
                required = False
        else:
            required = False
        answer, must = _intent_visible(o)
        if disp == "queued" and role == "main" and answer:
            required = True
        if not answer:
            required = False
        kind = ("boundary" if disp == "refused" or role == "out_of_domain" else
                ("clarify" if disp == "queued" else "answer"))
        rows.append({
            "intent_id": o.get("id"),
            "role": role,
            "disposition": disp,
            "reason_code": o.get("reason_code"),
            "kind": kind,
            "topic": _clean(o.get("text") or ""),
            "answer": answer,
            "must_mention": must,
            "required": required,
        })
    order = {"main": 0, "out_of_domain": 1, "secondary": 2}
    rows.sort(key=lambda r: (order.get(r.get("role"), 9), 0 if r.get("required") else 1))
    return rows


def _required_missing_plan(view, text):
    return [p for p in (view.get("intent_plan") or [])
            if p.get("required") and not _intent_covered(text, p.get("must_mention"))]


def render_customer_answer_from_view(view, contract=None, mode=None):
    """Deterministic render of customer_view; used in shadow or standard."""
    if not view:
        return ""
    contract = contract or {}
    mode = mode or view.get("mode") or contract.get("answer_mode") or "answer_steps"
    constraints = view.get("constraints") or {}
    hard_max = int(constraints.get("max_chars") or ANSWER_BUDGETS.get(mode, 300))
    link = "" if view.get("no_doc_link") else (view.get("link_text") or _pick_customer_link(contract) or "")
    body_limit = hard_max
    evidence_note = _clean(view.get("capability_evidence_note") or "")
    evidence_reserve = min(len(evidence_note) + 1, 80) if evidence_note else 0
    max_actions = int(constraints.get("max_actions") or MODE_STEP_CAP.get(mode, 3))

    # Reserve space only for required intent lines that the template content does
    # not already cover.  Optional intent lines and doc links never crowd out them.
    steps = [x for x in (view.get("steps") or []) if x.get("text")]
    steps.sort(key=lambda x: (0 if x.get("mandatory") else 1, int(x.get("priority", 9))))
    pre_parts = []
    concl = (view.get("conclusion") or {}).get("text") or ""
    if concl:
        pre_parts.append(_clean(concl))
    for x in (view.get("safety") or []):
        if x.get("mandatory", True) and x.get("text"):
            pre_parts.append(_clean(x.get("text")))
    for st in steps:
        pre_parts.append(_clean(st.get("text") or ""))
    for extra in view.get("optional_notes") or []:
        pre_parts.append(_clean(extra))
    cl = view.get("clarify") or {}
    if cl.get("required") and cl.get("question"):
        pre_parts.append(_clean(cl.get("question")))
    missing_plan = _required_missing_plan(view, "\n".join(pre_parts))
    plan_lines = []
    for p in missing_plan:
        ans = _clean(p.get("answer") or "")
        if not ans:
            continue
        prefix = "边界：" if p.get("kind") == "boundary" else "补充："
        plan_lines.append((p, prefix + ans))
    reserve = sum(len(line) + 1 for _, line in plan_lines)
    reserve = min(reserve, int(body_limit * 0.45))
    content_limit = max(100, body_limit - reserve - evidence_reserve)

    parts = []

    def _total(extra, limit=None):
        return len("\n".join(parts + [extra])) if parts else len(extra)

    def _append(text, prefix="", limit=None):
        s = _clean(text)
        if not s:
            return False, ""
        line = prefix + s
        if _total(line) > (limit or body_limit):
            return False, line
        parts.append(line)
        return True, line

    _append(concl, limit=content_limit)

    saf = [x for x in (view.get("safety") or []) if x.get("mandatory", True) and x.get("text")]
    if saf:
        _append("；".join(x["text"] for x in saf[:2]), prefix="注意：", limit=content_limit)

    mandatory_n = sum(1 for x in steps if x.get("mandatory"))
    max_actions = max(max_actions, mandatory_n)
    multi = min(len(steps), max_actions) > 1
    added = 0
    first_step_idx = None

    def _min_len(st, prefix):
        t = st.get("short_text") or st.get("text") or ""
        return len(_clean(t)) + len(prefix) + 1

    for idx, st in enumerate(steps):
        if added >= max_actions:
            break
        prefix = f"{added + 1}. " if multi else "建议："
        later = steps[idx + 1:]
        reserve_steps = sum(_min_len(x, f"{added + 2}. ") for x in later if x.get("mandatory"))
        avail = content_limit - (len("\n".join(parts)) + 1 if parts else 0) - len(prefix) - reserve_steps
        full = _clean(st.get("text"))
        short = _clean(st.get("short_text")) if st.get("short_text") else ""
        chosen = full if full and len(full) <= avail else (short if short and len(short) <= avail else None)
        if chosen is None:
            if not st.get("mandatory"):
                continue
            chosen = short or full
            if not chosen:
                continue
            remain = content_limit - (len("\n".join(parts)) + 1 if parts else 0) - len(prefix)
            if remain < 18:
                break
            chosen = _clip(chosen, remain)
        ok, _ = _append(chosen, prefix=prefix, limit=content_limit)
        if ok:
            if first_step_idx is None:
                first_step_idx = len(parts) - 1
            added += 1

    # A "1." list of a single item reads oddly: fall back to "建议：".
    if multi and added == 1 and first_step_idx is not None and parts[first_step_idx].startswith("1. "):
        parts[first_step_idx] = "建议：" + parts[first_step_idx][3:]

    # Required intent lines: add only if the template did not already cover them.
    current_text = "\n".join(parts)
    for p, line in plan_lines:
        if _intent_covered(current_text, p.get("must_mention")):
            continue
        if _total(line) <= body_limit:
            parts.append(line)
            current_text = "\n".join(parts)
        else:
            remain = body_limit - (len(current_text) + 1 if current_text else 0)
            if remain >= 24:
                parts.append(_clip(line, remain))
                current_text = "\n".join(parts)

    # Verified read-only facts are the primary targeted answer: put them right
    # after the conclusion (before generic steps), not at the tail.
    if evidence_note and _total(evidence_note) <= body_limit:
        _ins = 1 if parts else 0
        # Keep a leading 注意/安全 line predictable only when conclusion is absent.
        if not concl:
            _ins = 0
        parts.insert(_ins, evidence_note)
    # Optional notes only when budget remains.
    for extra in view.get("optional_notes") or []:
        if _total(extra) <= body_limit:
            parts.append(extra)

    # single-turn optional clarification: only if budget remains
    q = cl.get("question")
    if cl.get("required") and q:
        line = _clarify_line(q)
        if line and _total(line) <= body_limit:
            parts.append(line)

    # Link is optional: append only if it still fits within the hard cap.
    if link and _total(link) <= hard_max:
        parts.append(link)

    ans = "\n".join(parts)
    if len(ans) > hard_max:
        ans = _clip(ans, hard_max)
    return sanitize_answer(ans)


def check_customer_view(view, answer):
    """Auxiliary contract checks (must_mention / forbidden / length)."""
    view = view or {}
    ans = answer or ""
    low = ans.lower()
    groups = list(view.get("must_mention") or [])
    # only mandatory steps are contractually required; optional steps may be dropped
    # by the budget without failing the contract.
    for st in view.get("steps") or []:
        if st.get("mandatory"):
            groups.extend(st.get("must_mention") or [])
    groups = list(dict.fromkeys(groups))
    missing = []
    for g in groups:
        alts = [a.strip().lower() for a in str(g).split("|") if a.strip()]
        if alts and not any(a in low for a in alts):
            missing.append(g)
    forbidden = sorted(set(FORBIDDEN_RE.findall(ans)))
    for term in (view.get("constraints") or {}).get("forbidden_terms") or []:
        if term and term.lower() in low:
            forbidden.append(term)
    forbidden = sorted(set(forbidden))
    max_chars = int((view.get("constraints") or {}).get("max_chars") or 0)
    plan = [p for p in (view.get("intent_plan") or []) if p.get("required")]
    missing_intents = []
    for p in plan:
        if not _intent_covered(ans, p.get("must_mention")):
            missing_intents.append({"intent_id": p.get("intent_id"),
                                    "role": p.get("role"),
                                    "must_mention": p.get("must_mention")})
    violations = []
    if missing:
        violations.append({"type": "must_mention_missing", "items": missing})
    if missing_intents:
        violations.append({"type": "intent_coverage_missing", "items": missing_intents})
    if forbidden:
        violations.append({"type": "forbidden_terms", "items": forbidden})
    if max_chars and len(ans) > max_chars:
        violations.append({"type": "length_exceeded", "length": len(ans), "max_chars": max_chars})
    return {
        "ok": not violations,
        "must_mention_total": len(groups),
        "must_mention_missing": missing,
        "must_mention_coverage": round((len(groups) - len(missing)) / len(groups), 3) if groups else 1.0,
        "intent_coverage": {
            "total": len(plan),
            "missing": missing_intents,
            "ok": not missing_intents,
            "coverage": round((len(plan) - len(missing_intents)) / len(plan), 3) if plan else 1.0,
        },
        "forbidden_hits": forbidden,
        "length": len(ans),
        "max_chars": max_chars,
        "violations": violations,
    }
