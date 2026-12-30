#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""vulnerability/应用层漏洞通告解读与自助判定 的 customer_view。"""
import re

from _customer_view import conclusion, safety, step, clarify, console_path, console_chain

SCENE = "vulnerability/应用层漏洞通告解读与自助判定"
SCENES = {SCENE, "vulnerability/公开漏洞覆盖范围与试用"}


def build(customer_text, contract):
    pred_scene = (contract or {}).get("pred_scene")
    if pred_scene not in SCENES:
        return None
    t = customer_text or ""
    _vm = console_path("vulnerability.vuln_management")
    _vm_full = console_chain("vulnerability.vuln_management", "云安全中心")
    _img = console_path("sas.image_scan")
    _auth = console_chain("sas.authorization.subscription", "云安全中心")
    is_php = bool(re.search(r"php|php2shell|cve-2026-109618|cve-2026-109619", t, re.I))
    php_old = bool(re.search(r"php\s*5|php5|5\.6|5\.4", t, re.I))
    asks_waf = bool(re.search(r"waf|云防火墙|web应用防火墙", t, re.I))
    asks_how = bool(re.search(r"怎么修|如何修|升级|缓解|怎么处理|如何处理|怎么自查|如何自查|要怎处理|要修复", t))
    asks_affect = bool(re.search(r"是否受影响|有没有影响|是否影响|受影响|帮查|是否有这个问题|需不需要修复|这些是否需要修复", t))
    asks_waf_only = asks_waf and not asks_how and not asks_affect
    asks_windows_screenshot = bool(
        not is_php and re.search(r"windows.{0,8}系统漏洞|系统漏洞.{0,8}页签|应用漏洞.{0,10}(?:带锁|有锁|锁)", t, re.I))
    cur = str(((contract or {}).get("current_turn") or {}).get("text") or t)
    if re.search(r"应急漏洞", cur):
        if re.search(r"具体.*(?:升级|修复)步骤|逐条.*步骤|具体判断细则", cur) and not re.search(r"更新规则|判断标准|判定标准|免费版|三类", cur):
            return {
                "template_id": "vuln.emergency-handoff",
                "conclusion": conclusion(
                    "具体应急漏洞判断细则和逐条升级步骤我这边无法直接提供，需人工协助核实。",
                    must_mention=["无法直接提供", "人工"]),
                "must_mention": [],
                "steps": [
                    step("ticket_materials",
                         "请提交工单并提供漏洞通告/CVE、组件与版本、资产清单和已尝试步骤，按工单流程跟进进度。",
                         priority=1, mandatory=True, kind="handoff",
                         must_mention=["工单", "组件|版本", "资产清单"]),
                    step("official_alternative",
                         "也可先按官方公告的修复方案升级到目标版本或采取临时缓解（临时缓解未根治，操作前先创建快照并评估业务中断）。",
                         priority=2, mandatory=True, kind="action",
                         must_mention=["官方公告", "升级|缓解", "快照"]),
                ],
                "safety": [safety("readonly", "只读指引，不代升级或修改服务器内软件", mandatory=True)],
                "clarify": clarify(),
                "constraints": {"suppress_intent_plan": True}}
        if re.search(r"更新规则|安全公告|公告内的漏洞|都会更新|同步到", cur) and not re.search(r"判断标准|判定标准|已支持漏洞|免费版|安全工程师|三类|收录标准", cur):
            return {
                "template_id": "vuln.emergency-update-rules",
                "conclusion": conclusion(
                    "安全公告里的漏洞不会全部同步到应急漏洞页签，两者没有一一对应关系；应急漏洞只收录经阿里云安全工程师确认的高危应急漏洞（如 Fastjson、Apache Dubbo 等应用/中间件漏洞），检测靠版本对比和 POC 验证，只有正式披露且厂商发布补丁后才更新检测规则。",
                    must_mention=["安全公告|通告", "不会.*同步|没有一一对应", "安全工程师", "版本对比|POC"]),
                "must_mention": [],
                "steps": [step(
                    "emergency_scope",
                    "是否收录请以 风险治理 > 漏洞管理 > 应急漏洞 页签实际展示为准；如需核对某个漏洞，可提供漏洞通告/CVE、组件与版本、资产清单。",
                    priority=1, mandatory=True, kind="action",
                    must_mention=["漏洞管理", "应急漏洞", "实际展示|页签"])],
                "safety": [safety("readonly", "只读指引，不代修复；应用/应急漏洞无一键修复", mandatory=True)],
                "clarify": clarify(),
                "constraints": {"suppress_intent_plan": True}}
        if re.search(r"判断标准|判定标准|已支持漏洞|分类|免费版|安全工程师|云上分析|三类|收录|细则|判断|详细说说", cur):
            return {
                "template_id": "vuln.emergency-criteria",
                "conclusion": conclusion(
                    "应急漏洞是独立分类，与 Linux/Windows/应用漏洞并列，有单独页签；判定标准是云上分析确认的高危漏洞，不是按 CVE 编号自动收录，多由阿里云安全工程师确认高危后收录，检测靠版本对比和 POC 验证，具体判断细则无法透出。",
                    must_mention=["独立分类", "不是按 CVE 编号", "安全工程师", "版本对比|POC"]),
                "must_mention": [],
                "steps": [
                    step("emergency_boundary",
                         "该页签仅检测、不支持一键修复，免费版也可用；待防护/已防护为云防火墙虚拟补丁状态，自身状态含未修复、修复中、已忽略、已失效（90 天未再检测即失效）。",
                         priority=1, mandatory=True, kind="action",
                         must_mention=["免费版", "不支持一键修复", "90 天|失效"]),
                    step("official_alternative",
                         "如需具体升级步骤，可按官方公告的修复方案升级到目标版本或临时缓解（缓解未根治，先快照），也可提交工单由人工协助。",
                         priority=2, mandatory=True, kind="handoff",
                         must_mention=["官方公告", "快照", "工单|人工"]),
                ],
                "safety": [safety("readonly", "只读指引，不代修复", mandatory=True)],
                "clarify": clarify(),
                "constraints": {"suppress_intent_plan": True}}
    asks_owner_boundary = bool(re.search(
        r"(?:你们|阿里云|平台).{0,12}(?:帮看|负责|管|代查|代修|只是租|只负责租|就是租)|"
        r"自己公司.{0,8}(?:帮看|负责)|谁负责", cur))
    asks_switch_fail = bool(re.search(
        r"(?:漏洞修复|漏洞管理).{0,12}(?:开关|关闭).{0,14}(?:无反应|关不掉|无法关闭|关闭不了|失败)|"
        r"点击.{0,8}关闭.{0,8}无反应", cur))
    asks_risk = bool(re.search(r"不处理|不管|会有什么影响|有影响吗|后果|风险.*吗", cur))

    if asks_owner_boundary:
        _pushback = bool(re.search(r"就是租|就这|管不了|推脱|你们就|不管了|太差", cur))
        _rb = ("理解您的感受；责任边界确实如此：云平台不代查看或代修服务器内的 PHP/业务软件，"
               "也不代客户升级；云安全中心负责漏洞检测、告警与产品能力说明，服务器内版本和升级需您或运维处理。"
               if _pushback else
               "云平台不代查看或代修服务器内的 PHP/业务软件，也不代客户升级；云安全中心负责漏洞检测、告警与产品能力说明，服务器内版本和升级需您或运维处理。")
        return {
            "template_id": "vuln.responsibility-boundary",
            "conclusion": conclusion(
                _rb,
                must_mention=["不代", "服务器内|业务", "漏洞检测|告警"]),
            "must_mention": [],
            "steps": [
                step("owner_scope",
                     f"责任边界：PHP 版本/应用代码和服务器内修复由您或运维维护；先在服务器执行 php -v 并查看 {_vm} 的漏洞记录，确认是否受影响。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["php -v", "漏洞管理", "您|运维"]),
                step("platform_scope",
                     "平台可协助：核对云安全中心告警/版本权益、漏洞公告与产品故障；如需人工核查产品侧记录，请提交工单并附实例 ID、告警截图和时间。",
                     priority=2, mandatory=True, kind="handoff",
                     must_mention=["工单|告警", "实例|时间"]),
            ],
            "safety": [safety("readonly", "只读指引，不代客户升级或修改服务器内软件", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    if asks_switch_fail:
        return {
            "template_id": "vuln.switch-close-failure",
            "conclusion": conclusion(
                "漏洞修复开关点击关闭无反应：先确认入口和账号变更权限，再换浏览器/电脑端重试；仍无反应时保留页面与报错提交工单核查，不要误把计费开关当成漏洞修复开关。",
                must_mention=["开关", "浏览器|电脑端", "工单"]),
            "must_mention": [],
            "steps": [
                step("check_entry_permission",
                     f"核对入口：{_vm_full}→按量付费服务/漏洞管理，确认当前账号有变更权限，并核对是「漏洞修复/漏洞管理」开关还是按量计费开关。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["漏洞管理|按量付费服务", "权限", "开关"]),
                step("retry_or_ticket",
                     "重试：换 Chrome/Edge 或电脑端操作，关闭拦截插件后重试；仍点击无反应时截图页面/报错并提交工单，附账号 UID、时间和模块名称。",
                     priority=2, mandatory=True, kind="handoff",
                     must_mention=["浏览器|电脑端", "截图|报错", "工单"]),
            ],
            "safety": [safety("readonly", "只读指引，不代执行开关变更", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    # R15: “我没有找到风险治理这个功能” — give the console menu path, the edition
    # boundary (free edition has no application-vuln scanning), and a self-check
    # fallback instead of replaying the generic advisory template.
    _asks_menu_not_found = bool(re.search(
        r"(?:找不到|没找到|没有找到|看不到|看不见|没有看到|没看到).{0,8}(?:风险治理|漏洞管理|应急漏洞|漏洞修复|这个功能|菜单|入口)|"
        r"(?:风险治理|漏洞管理|应急漏洞).{0,8}(?:找不到|没找到|没有|看不到|在哪|哪里|怎么进)", cur))
    if _asks_menu_not_found and not re.search(r"开关|关闭|收费|付费|多少钱", cur):
        return {
            "template_id": "vuln.menu-not-found",
            "conclusion": conclusion(
                f"找不到入口：登录云安全中心控制台后，在左侧导航栏展开「{_vm}」→「应急漏洞」（或应用漏洞）页签；若左侧确实没有该菜单，多为当前版本/权益不支持（免费版不支持应用漏洞扫描）。",
                must_mention=["风险治理|漏洞管理", "版本|免费版", "应急漏洞"]),
            "must_mention": [],
            "steps": [
                step("menu_entry_and_edition",
                     f"入口与版本：在 {_vm_full} 左侧导航进入；免费版通常没有应用漏洞扫描/应急漏洞菜单，应用漏洞可能带锁，属于版本权益限制而不是故障。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["左侧导航|控制台", "免费版", "权益|带锁"]),
                step("fallback_manual_check",
                     "兜底：仍看不到就截图左侧菜单并提交工单确认；同时登录服务器执行 php -v 看是否安装及版本，按官方公告判断是否受影响。",
                     priority=2, mandatory=True, kind="handoff",
                     must_mention=["截图|工单", "php -v", "官方公告|受影响"]),
            ],
            "safety": [safety("readonly", "只读指引，不代修复；应用层漏洞无一键修复", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    # Attachment-only screenshot after a prior PHP advisory turn: OCR contains
    # Windows update/CVE items but not the previous PHP message.  Connect the
    # prior context and separate Windows patching from PHP application version
    # checks instead of emitting a generic advisory template.
    _ctx = str(((contract or {}).get("context_text") or t))
    _has_round_ocr = bool(str(((contract or {}).get("current_turn") or {}).get("attachment_ocr") or "").strip())
    _ocr_windows_vuln = bool(_has_round_ocr
                              and re.search(r"windows|windows server", t, re.I)
                              and re.search(r"漏洞|CVE|补丁|累积更新", t, re.I))
    _prior_php = bool(re.search(r"php|php2shell|cve-2026-109618|cve-2026-109619", _ctx, re.I))
    if _ocr_windows_vuln and _prior_php:
        return {
            "template_id": "vuln.screenshot-windows-vs-prior-php",
            "conclusion": conclusion(
                "截图显示的是 Windows 系统漏洞页签，不是 PHP 应用漏洞；两类要分开判断。",
                must_mention=["Windows", "PHP", "应用漏洞"]),
            "must_mention": [],
            "steps": [
                step("windows_patch",
                     "Windows 漏洞：登录服务器按 Windows Update/补丁更新，操作前先备份/快照，完成后重新扫描确认。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["Windows", "更新|补丁", "重新扫描"]),
                step("php_selfcheck",
                     "PHP 漏洞：截图不能证明服务器没有 PHP 漏洞；先在服务器执行 php -v 或核对组件版本，按公告升级；当前版本/权益不支持应用漏洞检测时，应用漏洞可能带锁。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["php -v", "PHP", "应用漏洞"]),
            ],
            "safety": [safety("readonly", "只读指引，不代修复；修复前先备份或快照；应用层漏洞无一键修复", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    # "能不能帮我看一下我这个账号用了没" in a component advisory thread asks
    # whether the component (e.g. PHP) is installed on the server, not whether a
    # paid product is opened.  Answer with the self-check path instead of billing.
    asks_account_component_usage = bool(re.search(
        r"(?:账号|账户|服务器|我).{0,12}(?:用了没|用过没|装了没|装没装|有没有(?:使用|安装|在用)|"
        r"是否(?:使用|安装)|(?:安装|使用)了吗)", cur))
    if asks_account_component_usage and not re.search(r"付费|收费|开通|订阅|续费|扣费|账单", cur):
        # The component name usually lives in the prior turns (context_text), not
        # in this short follow-up, so look at the whole context for PHP.
        _ctx_php = bool(is_php or re.search(r"php|php2shell", _ctx or "", re.I))
        _comp_label = "PHP" if _ctx_php else "该组件"
        _check_cmd = "php -v" if _ctx_php else "组件版本命令"
        return {
            "template_id": "vuln.account-component-usage",
            "conclusion": conclusion(
                f"我这边无法直接查看您账号下服务器内是否安装 {_comp_label}；建议在 {_vm_full} 的「应急漏洞」页签查看是否有对应漏洞的检测记录，也可登录服务器自查版本。",
                must_mention=["无法.{0,6}查看", "应急漏洞", "漏洞管理"]),
            "must_mention": [],
            "steps": [
                step("check_vuln_records",
                     f"查检测记录：进入 {_vm_full} →「应急漏洞」（或应用漏洞）页签，看是否有{_comp_label} 漏洞的检测记录；无告警说明未检测到风险（受资产是否接入与扫描范围影响）。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["应急漏洞|应用漏洞", "检测记录|告警"]),
                step("selfcheck_version",
                     f"服务器自查：登录服务器执行 {_check_cmd} 确认是否安装及版本；已安装受影响版本按官方公告升级到安全版本，未安装可忽略该通告。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["php -v|版本", "升级|忽略"]),
            ],
            "safety": [safety("readonly", "只读指引，不代客户登录服务器或修改软件", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    # Account-level "do these need fixing?" follow-up: use the live/replay
    # capability fact when available, but never turn a total count into an
    # automatic "all must be fixed" conclusion.
    from _customer_view import capability_facts as _capability_facts
    _vul_facts, _vul_state = _capability_facts(contract, "vuln_impact")
    _vul_total = _vul_facts.get("vul_record_total") if _vul_state in ("ok", "partial") else None
    if _vul_total is not None and re.search(r"我这些|这些.{0,6}(?:是否|需不需要|需要).{0,6}修复|是否需要修复|要不要修", cur):
        return {
            "template_id": "vuln.account-impact-decision",
            "conclusion": conclusion(
                f"当前授权账号查到 {_vul_total} 条漏洞记录；不能只看总数，需按通告中的组件/CVE与受影响资产逐项确认是否需要修复。",
                must_mention=["漏洞记录", "组件|CVE", "需要修复|逐项确认"]),
            "must_mention": [],
            "steps": [
                step("filter_account_vulns",
                     f"核对范围：在 {_vm_full}按 CVE、状态和实例筛选，确认截图/通告对应条目；优先处理高危、可被利用且已部署的组件，未安装或未命中的可忽略。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["漏洞管理", "CVE|状态", "高危|利用", "可忽略|未安装"]),
                step("fix_by_type",
                     "按类型处置：系统漏洞按补丁/系统更新修复；应用层漏洞无一键修复，按官方公告升级或临时缓解；修复前先快照/备份，完成后复扫确认。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["系统漏洞|补丁", "应用层|升级", "快照|备份", "复扫"]),
            ],
            "safety": [safety("readonly", "只读指引，不代修复；应用层漏洞无一键修复", mandatory=True)],
            "clarify": clarify(),
            "constraints": {"suppress_intent_plan": True}}

    if asks_windows_screenshot:
        return {
            "template_id": "vuln.screenshot-windows-vs-app",
            "conclusion": conclusion(
                "截图显示的是 Windows 系统漏洞页签，不是应用层 PHP 漏洞；Windows 系统漏洞按系统更新/补丁修复，应用漏洞带锁通常表示当前版本权益不支持应用漏洞检测，二者需要分开判断。",
                must_mention=["Windows|系统漏洞", "应用漏洞", "版本|权益"]),
            "must_mention": [],
            "steps": [
                step("windows_patch",
                     "先修复截图中的 Windows 系统漏洞：按系统更新/补丁方式处理，操作前做好业务备份或快照，完成后重新扫描验证。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["Windows", "更新|补丁", "重新扫描|复扫"]),
                step("app_vuln_lock",
                     "应用漏洞带锁表示当前云安全中心版本/权益不支持应用漏洞检测；这不等于服务器不存在 PHP 漏洞，仍需只读核对 PHP 版本并按官方公告判断是否受影响。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["应用漏洞", "不支持|带锁", "PHP|组件"]),
            ],
            "safety": [safety("readonly", "只读指引，不代修复；修复前先备份或快照", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    # 只问 WAF/云防火墙/云安全中心是否支持：直接按产品给规则/口径，不硬塞 PHP 升级步骤
    if asks_waf_only:
        return {
            "template_id": "vuln.php2shell.waf",
            "conclusion": conclusion(
                "php2shell 检测与防护：WAF 与云防火墙的规则覆盖需按各自公告核对；WAF 已发布应急规则，云安全中心是否覆盖以漏洞管理为准。",
                must_mention=["WAF", "云防火墙"]),
            "must_mention": [],
            "steps": [step(
                "waf_cfw_coverage",
                f"检测与防护：WAF 2.0/3.0 已发布 php2shell 应急规则（规则 ID 901222，可在核心防护规则查看），接入即可拦截；云防火墙 IPS 规则 41000594（以控制台为准）；云安全中心是否覆盖以「{_vm}」公告为准。",
                priority=1, mandatory=True, kind="action",
                short_text="WAF 已支持 php2shell（规则 ID 901222，核心防护规则查看）；云防火墙 IPS 41000594；云安全中心看漏洞管理公告。",
                must_mention=["901222", "41000594", "云安全中心"],
                source_refs=[])],
            "safety": [safety("no-oneclick", "应用层漏洞无一键修复", mandatory=False)],
            "clarify": clarify(),
            "constraints": {}}

    # 应用层 PHP/php2shell 通告
    if is_php:
        if re.search(r"windows", t, re.I):
            _cant_upgrade = bool(re.search(
                r"无法升级|不能升级|暂时.{0,4}(?:无法|不能)升级|升不了|无法更新|兼容性", cur))
            _win_concl = (
                "Windows Server 上暂不能升级 PHP 时：先确认版本并做临时缓解（见下），仍应尽快升级。"
                if _cant_upgrade else
                "是。Windows Server 上的 PHP 同样受影响，取决于 PHP 版本；低于 8.2.35/8.3.36/8.4.27/8.5.12 需升级。")
            _win_must = (["Windows", "版本", "缓解", "升级"]
                         if _cant_upgrade else
                         ["Windows", "PHP", "8.2.35", "8.3.36", "8.4.27", "8.5.12"])
            if _cant_upgrade:
                _win_steps = [
                    step("windows_php_check",
                         "确认版本：Windows 执行 php -v；低于 8.2.35/8.3.36/8.4.27/8.5.12 受影响。",
                         priority=1, mandatory=True, kind="action",
                         must_mention=["php -v", "8.2.35"]),
                    step("windows_php_mitigation",
                         "临时缓解：109618 memory_limit=-1；109619 session.upload_progress.enabled=0；重启 PHP 工作进程/W3SVC。",
                         priority=2, mandatory=True, kind="action",
                         must_mention=["memory_limit=-1", "session.upload_progress.enabled=0", "重启"]),
                ]
            else:
                _win_steps = [
                    step("windows_php_check",
                         "在 Windows 服务器执行 php -v 确认版本，并在云安全中心控制台漏洞管理核对；低于上述版本需升级 PHP，升级前先快照/备份并先在测试环境验证代码兼容性。",
                         priority=1, mandatory=True, kind="action",
                         short_text="在 Windows 执行 php -v；受影响就升级，先备份并验证兼容性。",
                         must_mention=["php -v", "升级", "快照|备份", "兼容"]),
                    step("windows_php_mitigation",
                         "暂不能升级：109618 设置 memory_limit=-1；109619 设置 session.upload_progress.enabled=0，并重启全部 PHP 工作进程/W3SVC；临时缓解不能替代升级，可配合 WAF/云防火墙规则降低风险。",
                         priority=2, mandatory=True, kind="action",
                         short_text="不能升级：memory_limit=-1；session.upload_progress.enabled=0；重启 PHP 工作进程。",
                         must_mention=["memory_limit=-1", "session.upload_progress.enabled=0", "重启"]),
                ]
            return {
                "template_id": "vuln.php2shell.windows",
                "conclusion": conclusion(_win_concl, must_mention=_win_must),
                "must_mention": [],
                "steps": _win_steps,
                "safety": [safety("no-oneclick", "只读指引，不代升级；应用层漏洞无一键修复，升级前备份并验证兼容性", mandatory=True)],
                "clarify": clarify(),
                "constraints": {"suppress_intent_plan": True}}
        if php_old:
            up_text = ("升级版本：8.2.35+/8.3.36+/8.4.27+/8.5.12+；"
                       "AL2 升到 php-5.4.16-48.2.al7+，AL3 升到 php-7.4.33-8.0.1.al8+。")
            up_short = ("升级版本：8.2.35+/8.3.36+/8.4.27+/8.5.12+；"
                        "AL2 用 php-5.4.16-48.2.al7+，AL3 用 php-7.4.33-8.0.1.al8+。")
            up_must = ["8.2.35+", "php-5.4.16-48.2.al7+", "php-7.4.33-8.0.1.al8+"]
        else:
            up_text = (f"自查与升级：执行 php -v 确认版本（或问运维）；未安装可在 云安全中心控制台→{_vm} 忽略告警；"
                       "受影响先快照，升级到 8.2.35+/8.3.36+/8.4.27+/8.5.12+，重启 PHP-FPM/Web 后复扫。")
            up_short = ("处理：php -v 确认版本；未使用/未安装可在漏洞管理忽略；"
                        "受影响先快照，升级到 8.2.35+/8.3.36+/8.4.27+/8.5.12+ 并重启复扫。")
            up_must = ["php -v", "8.2.35+", "8.3.36+", "8.4.27+", "8.5.12+", "忽略|无需"]

        steps = [
            step("self_check_upgrade", up_text, priority=1, mandatory=True, kind="action",
                 short_text=up_short, must_mention=up_must,
                 source_refs=[]),
            step("temporary_mitigation",
                 "临时缓解：109618 memory_limit=-1；109619 session.upload_progress.enabled=0；重启 PHP。",
                 priority=1, mandatory=True, kind="action",
                 short_text="临时缓解：109618 memory_limit=-1；109619 session.upload_progress.enabled=0；重启 PHP。",
                 must_mention=["memory_limit=-1", "session.upload_progress.enabled=0", "重启 PHP"],
                 source_refs=[]),
        ]
        asks_vendor = bool(re.search(r"云厂商|厂商|平台.{0,4}负责|谁负责|你们.{0,6}(?:处理|解决)|云平台.{0,4}负责|阿里云.{0,6}(?:负责|解决|给解决)|云厂商.{0,4}解决", t, re.I))
        if asks_vendor and not php_old:
            steps.append(step(
                "responsibility",
                "责任边界：PHP 是业务自行安装维护的应用层组件，云平台不代客户升级；需您或运维按官方版本升级，云安全中心提供检测与公告。",
                priority=2, mandatory=False, kind="explanation",
                must_mention=["升级", "云平台|负责"], source_refs=[]))
        asks_app_scan = bool(re.search(
            r"应用漏洞.{0,6}(扫描|检测)|(扫描|检测).{0,6}应用漏洞|是否需要开启.{0,10}(扫描|检测)|要开.{0,4}(?:应用漏洞)?扫描", t))
        if asks_waf:
            steps.append(step(
                "waf_cfw_coverage",
                "另：WAF 2.0/3.0 已发布 php2shell 应急规则（规则 ID 901222，核心防护规则查看）；云防火墙 IPS 规则 41000594（以控制台为准）。",
                priority=3, mandatory=False, kind="tip",
                must_mention=["901222"], source_refs=[]))
        if php_old and asks_vendor:
            concl_php = "当前使用 PHP 5.6 已停维且受这两个漏洞影响：云平台不代客户升级，请升级到安全版本；临时缓解不能替代升级。"
            safety_php = "应用层漏洞无一键修复；升级前先快照，重启 PHP/Web 后复扫"
            must_php = ["PHP 5", "升级", "云平台|不代"]
        elif php_old:
            concl_php = "当前使用 PHP 5.6 已停维且受这两个漏洞影响：请升级到安全版本；临时缓解不能替代升级。"
            safety_php = "应用层漏洞无一键修复；升级前先快照，重启 PHP/Web 后复扫"
            must_php = ["PHP 5", "升级"]
        else:
            concl_php = "PHP 安全风险通告（php2shell）：未使用 PHP 可忽略；受影响按公告升级，临时缓解不能替代升级。"
            safety_php = "只读指引，不代升级；应用层漏洞无一键修复，需您或运维操作"
            must_php = ["PHP", "升级"]
        if asks_app_scan and not php_old and "企业版" not in concl_php:
            # 步骤上限 2 步（answer_steps），把“要不要开应用漏洞扫描”并入结论直答
            concl_php = concl_php.rstrip("。") + "；应用漏洞扫描需企业版/旗舰版（自动检测运行中进程），在漏洞管理→应用漏洞 查看。"
        return {
            "template_id": "vuln.php2shell",
            "conclusion": conclusion(concl_php, must_mention=must_php),
            "must_mention": [],
            "steps": steps,
            "safety": [safety("no-oneclick", safety_php, mandatory=True)],
            "optional_notes": [],
            "clarify": clarify(),
            "constraints": {}}

    if asks_risk:
        return {
            "template_id": "vuln.risk-consequence",
            "conclusion": conclusion(
                "不处理可能被攻击者利用执行任意代码、窃取数据或导致业务中断；是否受影响取决于是否实际安装受影响组件及版本，建议尽快修复或先实施临时缓解。",
                must_mention=["任意代码|数据泄露|业务中断", "修复|缓解"]),
            "must_mention": [],
            "steps": [
                step("risk_first",
                     f"先确认影响面：在 {_vm} 核对 CVE/组件与本账号资产；已安装受影响版本时按公告升级，暂不能升级先用临时缓解并限制外部访问。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["漏洞管理", "升级|缓解"]),
            ],
            "safety": [safety("no-oneclick", "应用层漏洞无一键修复；缓解措施不能替代升级", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}

    # R3: named third-party component question (e.g. "kkfileview 漏洞能修复掉吗")
    _named_vuln = re.search(r"([A-Za-z][A-Za-z0-9._-]{2})\s*(?:的)?\s*漏洞", cur)
    if _named_vuln and re.search(r"能修|修复|修得掉|怎么修|如何修|修不了", cur) and not is_php:
        _comp = _named_vuln.group(1)
        return {
            "template_id": "vuln.named-component-fix",
            "conclusion": conclusion(
                f"可以修复：{_comp} 漏洞需按官方公告升级到安全版本；云安全中心应用漏洞无一键修复，需您或运维自行升级，升级前先快照备份。",
                must_mention=[_comp, "升级", "安全版本", "快照|备份"]),
            "must_mention": [],
            "steps": [
                step("named_component_version",
                     f"确认版本：核对服务器上 {_comp} 的实际版本，对照官方公告确认受影响范围（未安装可忽略）。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=[_comp, "版本", "公告"]),
                step("named_component_upgrade",
                     f"升级：按官方公告升级 {_comp} 到安全版本（建议直接升到最新版本），先备份/快照并在测试环境验证兼容性，重启相关服务后复扫确认。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["升级", "安全版本", "复扫|重新扫描"]),
            ],
            "safety": [safety("readonly", "只读指引，不代升级；升级前先快照/备份", mandatory=True)],
            "clarify": clarify(),
            "constraints": {"suppress_intent_plan": True}}

    # 未指明组件/CVE 的漏洞通告短信：不猜具体组件，先给通用处置 + 追问短信内容
    asks_fee_or_trial = bool(re.search(r"付费|收费|免费试用|试用|得开启|要钱|花钱|开通.{0,6}(付费|试用|版本)", t))
    asks_all_vulns = bool(re.search(r"所有.{0,6}(公开)?漏洞|全部.{0,6}(公开)?漏洞|都能查到|都能查|覆盖全部", t))
    asks_export = bool(re.search(r"批量.{0,6}(导出|下载)|导出.{0,10}(漏洞|详情|列表)|漏洞.{0,8}导出", t))
    asks_image_scan = bool(re.search(r"镜像.{0,8}(漏洞|安全扫描|扫描)|docker.{0,8}镜像|镜像系统漏洞", t, re.I))
    asks_trial_count = bool(re.search(r"试用.{0,8}(次数|额度|20次)|修复.{0,8}次数|免费.{0,8}(修复|次数|20)", t))
    asks_coverage_detail = bool(re.search(r"漏洞管理.{0,12}(扫描|覆盖|范围)|扫描.{0,6}(哪些|什么)|哪些漏洞|哪种类型|"
                                          r"能扫描|能扫到|支持.{0,6}(检测|扫描)|node\.?js|jdk|所有.{0,6}应用服务器", t, re.I))
    # “这个需要收费吗 / 漏洞修复收费吗” inside a vulnerability thread: answer
    # version-based pricing (one-click fix is a paid add-on on free/AV editions;
    # ECS free protection is shown in 授权管理) instead of a coverage answer.
    asks_fix_fee = bool(re.search(
        r"(?:漏洞修复|漏洞管理|修复|这个|那个|这|那).{0,8}(?:需要|要)?\s*(?:收费|付费|花钱|要钱)|"
        r"(?:收费|付费|要钱|花钱)吗", cur))
    if asks_fix_fee and not asks_trial_count and not asks_coverage_detail and not asks_all_vulns:
        return {
            "template_id": "vuln.fix-fee",
            "conclusion": conclusion(
                "漏洞修复是否收费取决于版本：免费版/防病毒版等需单独开通「漏洞修复」增值服务才能一键修复（按量计费，约 2 元/次）；高级版及以上按版本权益；ECS 赠送的基础防护可在控制台「授权管理」查看。",
                must_mention=["版本", "漏洞修复", "按量|增值服务"]),
            "must_mention": [],
            "steps": [
                step("check_edition_billing",
                     f"核对版本与计费：在 {_auth} 查看当前版本（含 ECS 赠送防护）；按量开通的功能关闭后仅保留免费版能力，并会按小时结算当天已用时长，次日不再新增。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["授权管理|版本", "按量|关闭"]),
                step("free_fix_path",
                     "低成本修复：系统漏洞可直接用 Windows Update 或系统包管理器打补丁，不依赖一键修复；操作前先为所有云盘创建快照，修复后复扫验证。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["Windows Update|系统更新|补丁", "快照"]),
            ],
            "safety": [safety("readonly", "只读指引，不代开通或关闭按量服务；费用以购买页与账单为准", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}
    if pred_scene == "vulnerability/公开漏洞覆盖范围与试用" or asks_fee_or_trial or asks_all_vulns:
        if asks_export:
            return {
                "template_id": "vuln.scope.export",
                "conclusion": conclusion(
                    f"批量导出漏洞详情不用逐台点开：在{_vm_full}，按条件筛选后点列表右上角导出图标；导出的是当前账号已接入资产的结果，不是全网公开漏洞库。",
                    must_mention=["漏洞管理", "导出", "已接入|资产"]),
                "must_mention": [],
                "steps": [
                    step("export_list",
                         f"导出步骤：进入{_vm}，按风险等级/状态/实例筛选后，点击列表右上角导出图标并按页面提示下载。",
                         priority=1, mandatory=True, kind="action",
                         must_mention=["漏洞管理", "导出"]),
                    step("export_scope",
                         "范围核对：只包含已接入云安全中心且被扫描命中的资产/漏洞；未接入、离线或未扫描的资产可能不在列表，先核对资产接入状态。",
                         priority=2, mandatory=True, kind="action",
                         must_mention=["已接入|资产", "扫描|离线"]),
                ],
                "safety": [safety("readonly", "只读指引，不代导出；导出文件含资产信息请按内部规范保管", mandatory=True)],
                "clarify": clarify(),
                "constraints": {}}
        if asks_image_scan:
            return {
                "template_id": "vuln.scope.image-scan",
                "conclusion": conclusion(
                    f"镜像系统漏洞扫描是独立能力：入口在 {_img}；目前镜像系统漏洞对 Debian 支持到 Debian 10，Debian 11/12 暂不支持，后续以官方文档为准。",
                    must_mention=["镜像安全扫描", "版本|支持", "漏洞管理|主机"]),
                "must_mention": [],
                "steps": [
                    step("image_scan_scope",
                         f"查看支持范围：{_img}，核对当前镜像类型/系统版本是否在支持范围内；暂不支持可按页面提示提交需求并关注文档更新。",
                         priority=1, mandatory=True, kind="action",
                         must_mention=["镜像安全扫描", "支持|版本"]),
                    step("host_fallback",
                         f"替代核查：镜像扫描不支持或未接入时，可在运行该镜像的主机上用「{_vm}」查系统漏洞，并升级基础镜像/手动补丁；不能仅凭镜像扫描无记录判定安全。",
                         priority=2, mandatory=True, kind="action",
                         must_mention=["漏洞管理|主机", "升级|补丁"]),
                ],
                "safety": [safety("readonly", "只读指引，不代扫描；镜像安全扫描与主机漏洞管理是两套能力", mandatory=True)],
                "clarify": clarify(),
                "constraints": {}}
        if asks_trial_count:
            return {
                "template_id": "vuln.scope.trial-quota",
                "conclusion": conclusion(
                    "试用修复次数/额度以购买页和试用规则为准；次数用完或超出后继续自动修复需购买付费版，不做无限次承诺。",
                    must_mention=["试用", "次数|额度", "付费版|购买"]),
                "must_mention": [],
                "steps": [
                    step("check_trial_quota",
                         f"核对权益：{_auth}，查看当前版本、试用状态和剩余修复次数，具体次数以页面显示为准。",
                         priority=1, mandatory=True, kind="action",
                         must_mention=["授权|总览", "修复次数|试用"]),
                    step("after_quota",
                         "次数用完后：按需购买对应版本继续使用；也可按官方公告手动升级组件/打补丁，修复前先创建快照。",
                         priority=2, mandatory=True, kind="action",
                         must_mention=["购买|升级", "快照"]),
                ],
                "safety": [safety("readonly", "只读指引，不代修复；修复前先快照", mandatory=True)],
                "clarify": clarify(),
                "constraints": {}}
        if asks_coverage_detail:
            return {
                "template_id": "vuln.scope.coverage-detail",
                "conclusion": conclusion(
                    "漏洞管理扫描已接入且装了客户端的主机资产，覆盖 Linux 软件漏洞、Windows 系统漏洞、应用漏洞和应急漏洞，不支持 Web 应用层漏洞扫描；具体 CVE 看「已支持漏洞」和版本权益。",
                    must_mention=["已接入|客户端", "系统漏洞|应用漏洞", "版本|已支持"]),
                "must_mention": [],
                "steps": [
                    step("coverage_check",
                         f"确认覆盖：在 {_vm} 查看已接入主机和扫描结果；未安装 Agent 的资产需先接入，已接入且扫描完成才会出现在列表。",
                         priority=1, mandatory=True, kind="action",
                         must_mention=["漏洞管理", "Agent|接入"]),
                    step("cve_coverage",
                         "确认某 CVE/组件：用官方公告的组件/CVE 在「已支持漏洞」和漏洞管理核对；PHP/php2shell 属应用漏洞，应用漏洞通常受企业版/旗舰版等版本权益限制，是否支持以控制台/购买页为准。",
                         priority=2, mandatory=True, kind="action",
                         must_mention=["已支持漏洞|CVE", "版本权益|企业版|购买页"]),
                ],
                "safety": [safety("no-oneclick", "只读指引，不代扫描；未检出或未覆盖不能等同于无风险", mandatory=True)],
                "clarify": clarify(),
                "constraints": {}}
        return {
            "template_id": "vuln.advisory.scope-fee",
            "conclusion": conclusion(
                "云安全中心漏洞管理可查已接入资产的漏洞记录；是否需付费/试用取决于版本与扫描范围，不能保证覆盖所有公开漏洞。",
                must_mention=["漏洞管理", "付费|试用|版本", "覆盖|已接入"]),
            "must_mention": [],
            "steps": [
                step("trial_and_version",
                     f"查看与试用：在 {_vm_full} 查看已接入资产记录；如账号尚无应用/系统漏洞扫描能力，可按控制台提示使用试用/升级到对应版本，费用与权益以购买页为准。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["漏洞管理", "试用|升级|版本"]),
                step("coverage_scope",
                     "覆盖范围：只能覆盖已接入云安全中心且被检测规则命中的资产/漏洞；未接入资产、未上线规则或未扫描的公开漏洞可能查不到，需结合资产清单与官方公告核对。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["已接入", "规则|公告"]),
            ],
            "safety": [safety("no-oneclick", "应用层漏洞无一键修复；未接入资产/未命中规则可能查不到，不要仅凭未查到判定安全", mandatory=True)],
            "clarify": clarify(),
            "constraints": {}}
    # 客户没看懂 / 追问“网站能打开是不是就不用管” → 用大白话直答，不重复短信原文
    if (re.search(r"不太?懂|看?不懂|没明白|不明白|什么意思|简单说|通俗|还是不懂", cur)
            and len(cur) <= 60 and not re.search(r"CVE-\d{4}", cur)
            and not re.search(r"收费|付费|多少钱|出钱|按量|价格", cur)):
        return {
            "template_id": "vuln.advisory.plain",
            "conclusion": conclusion(
                "简单说：这条通告说的是 PHP 的安全风险。服务器没装 PHP（或没装通告所指组件）可以忽略；装了受影响版本，建议先快照再升级到安全版本。网站能正常打开不代表没受影响。",
                must_mention=["PHP", "忽略", "升级", "网站|能打开"]),
            "must_mention": [],
            "steps": [
                step("plain_check",
                     f"怎么确认：执行 php -v 看是否安装及版本（或问运维 / 在 {_vm} 查本账号记录）。",
                     priority=1, mandatory=True, kind="action",
                     must_mention=["php -v", "版本|漏洞管理"]),
                step("plain_action",
                     "怎么处理：装了受影响版本 → 先快照，再升级到安全版本并重启 PHP；暂时不能升级 → 按官方公告改 php.ini 配置缓解（临时缓解不能替代升级）。",
                     priority=2, mandatory=True, kind="action",
                     must_mention=["快照", "升级|缓解"]),
            ],
            "safety": [safety("no-oneclick", "应用层漏洞无一键修复；升级前先快照", mandatory=True)],
            "clarify": clarify(),
            "constraints": {"suppress_intent_plan": True}}

    return {
        "template_id": "vuln.advisory.generic",
        "conclusion": conclusion(
            f"漏洞通告短信：是否受影响看是否实际安装受影响组件（不是看操作系统）；先核对短信中的组件/CVE，再到云安全中心「{_vm}」查本账号记录；未部署可忽略，已部署按公告升级或缓解。",
            must_mention=["漏洞管理", "组件|CVE", "操作系统|组件"]),
        "must_mention": [],
        "steps": [step(
            "generic_advisory_flow",
            f"处置顺序：先在 {_vm}（应用漏洞/应急漏洞）查本账号记录；再确认服务器是否安装短信所指组件（如 PHP 可用 php -v）；已安装且版本受影响按公告升级，暂无法升级按官方缓解措施处理。",
            priority=1, mandatory=True, kind="action",
            short_text=f"先在 {_vm} 查本账号记录；确认是否安装短信所指组件；已安装且版本受影响按公告升级或缓解。",
            must_mention=["漏洞管理"], source_refs=[])],
        "safety": [safety("no-oneclick", "应用层漏洞无一键修复", mandatory=True)],
        "clarify": clarify(
            required=True, slot="component",
            question="请补充漏洞通告中的组件名/CVE（原文/截图均可），我再判断是否受影响并给升级/缓解方案。",
            partial="漏洞通告需先确认具体组件与 CVE，再判断本账号是否受影响。"),
        "constraints": {}}
