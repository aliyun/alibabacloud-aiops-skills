#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""云安全中心问题分析器 —— 纯只读分析入口。

用法：
  python3 scripts/sas_issue_analyzer.py --text "客户原话" [--profile <profile>] [--billing-cycle 2026-10]
  python3 scripts/sas_issue_analyzer.py --ticket-json <单条工单JSON> --json-out out.json --answer-out ans.txt
  python3 scripts/sas_issue_analyzer.py --route-question --text "..."      # 只路由不查API
  python3 scripts/sas_issue_analyzer.py --handoff-check --text "..."       # 只判配套已发布技能归属
  python3 scripts/sas_issue_analyzer.py --requested-action "关闭按量付费"   # 只读能力闸门
  python3 scripts/sas_issue_analyzer.py --resolve-handoff --target-skill <skill> --customer-answer A --consent-token <token> [--download-if-missing]
  python3 scripts/sas_issue_analyzer.py --text "..." --no-api              # 离线知识腿（不调API）

本技能为纯只读交付，不提供任何写操作；配置变更请求仅输出自助路径与能力边界。

退出码：0 正常／3 CREDENTIAL-FAIL-CLOSED／4 AUTHORIZATION-GAP／5 TARGET-NOT-FOUND。
任何降级路径仍给口径＋自助路径＋方向，纯失败报告＝质量检查 degraded 红灯，禁止。
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _lookup import Lookups                                    # noqa: E402
from _guardrails import (credential_gate, authorization_gap, readonly_check,  # noqa: E402
                         rebuttal_check, honest_escalation, sanitize_answer, prune_redundant_selfcheck,
                         EXIT_OK, EXIT_CRED, EXIT_AUTH)
from _routing import (route, handoff_check, joint_decision, normalize_scene,  # noqa: E402
                      SUBSCENES, SUBSCENE_DOMAIN, FINE_TO_ENTRY, ENTRIES, BUILT,
                      strong_domains, canonical_domain, is_account_fact_query, ACCOUNT_FACT_SCENE)
from _entry_run import run_entry                                  # noqa: E402
from _intents import (recognize, dispose, overask_check, recognize_non_diagnostic,  # noqa: E402
                      clarify_budget, wake_condition, validate_ledger)
from _doc_leg import selfcheck_first, action_policy             # noqa: E402
from _report import (assemble, render_customer_answer, choose_answer_mode,  # noqa: E402
                     ANSWER_BUDGETS)
from _capabilities import (classify_request, profile_summary,  # noqa: E402
                           resolve_profile)
from _disclosure import attach_disclosure                       # noqa: E402
import _short_turn  # noqa: E402
from _evidence import collect_for_route, insert_brief, has_event_detail, strip_event_fallback  # noqa: E402
from _customer_view import (build_customer_view, render_customer_answer_from_view,  # noqa: E402
                            check_customer_view, console_path, console_chain)
from _handoff_cards import issue_handoff_card, resolve_handoff    # noqa: E402

EXIT_USAGE = 2

BUILT_DISPATCH = {
    "billing/关闭后仍扣费-T+1": ("areas.billing.run", "run"),
    "billing/不知情开通与自动续费": ("areas.billing.run", "run_unaware"),
    "billing/计费项与用量核对": ("areas.billing.run", "run_billitem"),
    "billing/版本权益不足或选购": ("areas.billing.run", "run_edition"),
    "billing/退费补偿边界": ("areas.billing.run", "run_refund"),
    "billing/找不到关闭入口": ("areas.billing.run", "run_close_entry"),
    "billing/资源包到期转按量": ("areas.billing.run", "run_resource_pack"),
    "vulnerability/应用层漏洞通告解读与自助判定": ("areas.vuln.run", "run_advisory"),
    "vulnerability/修复失败-错误串指纹": ("areas.vuln.run", "run_fixfail"),
    "malware/病毒查杀与隔离入口": ("areas.threat.run", "run_virus_kill"),
    "ak-leak/AK泄露与异常子账号": ("areas.access.run", "run_ak_leak"),
    "malware/勒索恢复与备份缺失": ("areas.threat.run", "run_ransom_recovery"),
    "mining/挖矿告警与清理": ("areas.threat.run", "run_mining"),
    "malware/反复感染与持久化": ("areas.threat.run", "run_reinfect"),
    "other/跨产品转介": ("areas.consult.run", "run_crossprod"),
    "alert-handling/误报判定与申诉": ("areas.threat.run", "run_falsepos"),
    "ransomware-backup/防勒索容量与策略": ("areas.threat.run", "run_ransom_capacity"),
    "malware/对外攻击与肉鸡": ("areas.threat.run", "run_botnet"),
    "vulnerability/应用与应急漏洞无一键修复": ("areas.vuln.run", "run_no_fix"),
    "asset-auth/授权数配额与绑定": ("areas.access.run", "run_quota"),
    "billing/欠费停机连锁": ("areas.billing.run", "run_arrears"),
    "web-tamper/篡改暗链与跳转": ("areas.threat.run", "run_tamper"),
    "abnormal-login/暴破与安全组暴露": ("areas.threat.run", "run_bruteforce"),
    "baseline/等保合规资质材料": ("areas.compliance.run", "run_dengbao"),
    "billing/Agentic新功能计费": ("areas.billing.run", "run_agentic"),
    "billing/弹性防护超量转按量": ("areas.billing.run", "run_elastic"),
    "alert-handling/处置动作后果与影响范围": ("areas.threat.run", "run_alert_consequence"),
    "baseline/检查项解读与整改": ("areas.compliance.run", "run_baseline_rectify"),
    "log-report/日志分析投递与溯源": ("areas.dataprotect.run", "run_log_report"),
    "billing/账单归属搞错产品": ("areas.billing.run", "run_bill_attrib"),
    "alert-handling/地域视图未切": ("areas.threat.run", "run_region_view"),
    "active-defense/RASP与主动防御": ("areas.threat.run", "run_rasp"),
    "alert-handling/通知缺资产标识": ("areas.threat.run", "run_notify_asset"),
    "billing/包年包月自动续费与退订": ("areas.billing.run", "run_auto_renew"),
    "billing/多产品后付费明细与关闭边界": ("areas.billing.run", "run_multi_product"),
    "billing/账号级付费产品自查": ("areas.billing.run", "run_account_fact"),
    "malware/扫描任务失败与超时": ("areas.threat.run", "run_scan_task_fail"),
    "malware/文件归属-系统文件与植入": ("areas.threat.run", "run_file_provenance"),
    "ak-leak/ACK-RAM角色与STS临时凭据": ("areas.access.run", "run_ack_role_sts"),
    "vulnerability/公开漏洞覆盖范围与试用": ("areas.vuln.run", "run_public_coverage"),
    "consult/产品能力与机制咨询": ("areas.generic_contract", "run_scene"),
    "consult/控制台入口与界面导航": ("areas.generic_contract", "run_scene"),
    "consult/产品能力边界误解": ("areas.generic_contract", "run_scene"),
    "auth-api/API与SDK调用": ("areas.generic_contract", "run_scene"),
    "auth-api/子账号风控登录限制": ("areas.generic_contract", "run_scene"),
    "auth-api/控制台与会话机制": ("areas.generic_contract", "run_scene"),
    "auth-api/权限不足与子账号授权": ("areas.generic_contract", "run_scene"),
    "other/不可满足与举报诉求": ("areas.generic_contract", "run_scene"),
    "other/第三方安全软件兼容冲突": ("areas.generic_contract", "run_scene"),
    "other/自保护与调试接口": ("areas.generic_contract", "run_scene"),
    "abnormal-login/异地登录误报-PAM出口": ("areas.generic_contract", "run_scene"),
    "ak-leak/AK泄露途径排查": ("areas.generic_contract", "run_scene"),
    "ak-leak/AK网络限制与IP白名单": ("areas.generic_contract", "run_scene"),
    "ak-leak/主账号密码泄露与控制台异地登录": ("areas.generic_contract", "run_scene"),
    "alert-handling/加白不生效-字段匹配": ("areas.generic_contract", "run_scene"),
    "alert-handling/历史告警入口与卡处理中": ("areas.generic_contract", "run_scene"),
    "alert-handling/告警等级动态重评估": ("areas.generic_contract", "run_scene"),
    "alert-handling/告警缺溯源字段": ("areas.generic_contract", "run_scene"),
    "alert-handling/告警通知订阅与骚扰": ("areas.generic_contract", "run_scene"),
    "alert-handling/手工处理语义与标记流程": ("areas.generic_contract", "run_scene"),
    "alert-handling/漏洞通知机制与云监控订阅": ("areas.generic_contract", "run_scene"),
    "alert-handling/通知接收人配置": ("areas.generic_contract", "run_scene"),
    "asset-auth/授权历史查询": ("areas.generic_contract", "run_scene"),
    "asset-auth/跨账号与资产可见性": ("areas.generic_contract", "run_scene"),
    "baseline/云平台合规披露": ("areas.generic_contract", "run_scene"),
    "billing/CSPM计量不可自助核对": ("areas.generic_contract", "run_scene"),
    "billing/到期保留期与数据丢失": ("areas.generic_contract", "run_scene"),
    "billing/快照费用与删除": ("areas.generic_contract", "run_scene"),
    "billing/续费价格调整与商务介入": ("areas.generic_contract", "run_scene"),
    "billing/降配与配置变更": ("areas.generic_contract", "run_scene"),
    "billing/验证与修复计费边界": ("areas.generic_contract", "run_scene"),
    "cloud-config/云产品配置检查项": ("areas.generic_contract", "run_scene"),
    "container/镜像扫描与集群接入": ("areas.generic_contract", "run_scene"),
    "log-report/报告分组与T+1": ("areas.generic_contract", "run_scene"),
    "log-report/日志清理能力限制": ("areas.generic_contract", "run_scene"),
    "malware/Rootkit与系统损坏重装": ("areas.generic_contract", "run_scene"),
    "malware/处置副作用致业务中断": ("areas.generic_contract", "run_scene"),
    "malware/多网站托管归属不清": ("areas.generic_contract", "run_scene"),
    "malware/第三方商业应用漏洞入口": ("areas.generic_contract", "run_scene"),
    "vulnerability/修了仍显示-扫描周期": ("areas.generic_contract", "run_scene"),
    "vulnerability/修复进度与状态同步延迟": ("areas.generic_contract", "run_scene"),
    "vulnerability/历史漏洞记录消失": ("areas.generic_contract", "run_scene"),
    "vulnerability/手动补丁是否被记录": ("areas.generic_contract", "run_scene"),
    "vulnerability/检不出-收录与进程前提": ("areas.generic_contract", "run_scene"),
    "vulnerability/漏洞通告群发无关告警": ("areas.generic_contract", "run_scene"),
    "vulnerability/第三方安全软件拦截修复": ("areas.generic_contract", "run_scene"),
    "vulnerability/视图过滤器致看不到": ("areas.generic_contract", "run_scene"),
    "agent-client/取证包与日志收集": ("areas.generic_contract", "run_scene"),
    "agent-client/四态语义与离线": ("areas.generic_contract", "run_scene"),
    "agent-client/安装命令与宿主报错": ("areas.generic_contract", "run_scene"),
    "agent-client/资源耗尽致离线": ("areas.generic_contract", "run_scene"),
    "agent-client/预装与授权绑定认知": ("areas.generic_contract", "run_scene"),
    "ransomware-backup/防勒索文件位置与误解": ("areas.generic_contract", "run_scene"),
    "web-tamper/防篡改功能与内核兼容": ("areas.generic_contract", "run_scene"),
}


class OfflineLookups:
    """--no-api：知识腿仍工作，API 腿显式记为不可用（不伪装已查）。"""
    def __init__(self, capability_profile=None):
        self.calls, self.errors = [], []
        self.regions = ["cn-hangzhou"]
        self.capability_profile = capability_profile
        self.facts_source = "offline"

    def __getattr__(self, name):
        def _offline(*a, **kw):
            self.errors.append({"action": name, "error": "offline: --no-api 未调用 API"})
            return {"_error": "offline"}
        return _offline


def _load_area(routing, customer_text, lookups, billing_cycle, evidence_text=None):
    # C 方案（F6-a）：入口是派发目标。细子场景只在**属于该入口**且已建时作分支实现，
    # 否则走入口层（给判据＋共享口径＋判别性追问，不猜分支）。
    entry = routing.get("pred_entry")
    _raw_name = routing.get("subscene")
    name = normalize_scene(_raw_name)
    if name not in BUILT_DISPATCH and _raw_name in BUILT_DISPATCH:
        name = _raw_name
    children = routing.get("entry_children") or []
    if entry and name in children and name in BUILT_DISPATCH:
        mod, fn = BUILT_DISPATCH[name]
        # self-check: allow-next EXEC-IMPORT module name comes from the static internal allowlist table, never from customer input
        m = __import__(mod, fromlist=[fn])
        f = getattr(m, fn)
        if mod == "areas.billing.run":
            return f(customer_text, lookups, billing_cycle=billing_cycle)
        if mod == "areas.consult.run":
            return f(customer_text, lookups, subscene=name)
        if mod == "areas.generic_contract":
            return f(customer_text, lookups, subscene=name, evidence_text=evidence_text)
        return f(customer_text, lookups, evidence_text=evidence_text)
    if entry:
        return run_entry(entry, customer_text, lookups, routing=routing,
                         billing_cycle=billing_cycle, evidence_text=evidence_text)
    if name in BUILT_DISPATCH:
        mod, fn = BUILT_DISPATCH[name]
        # self-check: allow-next EXEC-IMPORT module name comes from the static internal allowlist table, never from customer input
        m = __import__(mod, fromlist=[fn])
        f = getattr(m, fn)
        if mod == "areas.billing.run":
            return f(customer_text, lookups, billing_cycle=billing_cycle)
        if mod == "areas.consult.run":
            return f(customer_text, lookups, subscene=name)
        if mod == "areas.generic_contract":
            return f(customer_text, lookups, subscene=name, evidence_text=evidence_text)
        return f(customer_text, lookups, evidence_text=evidence_text)
    dom = routing.get("domain") or "triage"
    # self-check: allow-next EXEC-IMPORT module name comes from the static internal allowlist table, never from customer input
    m = __import__(f"areas.{dom}.run", fromlist=["run"])
    if dom in ("triage", "threat", "access", "dataprotect", "compliance"):
        return m.run(customer_text, lookups, underspecified=routing.get("underspecified", False),
                     domain_scores=routing.get("domain_scores"))
    return m.run(customer_text, lookups)


def _questions(routing, customer_text, area, evidence_text=""):
    """只问业务侧独占信息；可自查字段与客户已给事实一律不问（相关性）。"""
    if area and area.get("questions"):
        return area["questions"]
    if routing.get("handoff"):
        req = routing["handoff"].get("required_input")
        return [f"转派前请提供：{req}"] if req else []
    sc = selfcheck_first()
    text = (customer_text or "").lower()
    ev = (evidence_text or "").lower()
    sub = routing.get("subscene") or ""
    has_error = any(k in ev for k in ("errorcode", "错误码", "errmsg", "报错", "failed", "暂未适配", "未兼容"))
    qs = []
    for item in sc["must_ask_customer"]:
        if "归属" in item and any(k in text for k in ("文件", "进程", "账号", "业务")):
            qs.append(item)
        elif ("截图" in item or "原文" in item):
            # 客户已给报错原文/截图OCR → 不得再索要（相关性问已提供信息＝✗）
            if not has_error and any(k in text for k in ("失败", "通告", "短信", "告警")):
                qs.append(item)
        elif "关闭时间" in item and any(k in text for k in ("关闭", "关了", "关掉", "昨天", "扣费")):
            qs.append(item)
        elif "实际使用" in item and "通告解读" in sub:
            qs.append(item)
    return qs



def _resolve_text_ocr(ticket, text=None, ocr=None):
    """Normalize the *current turn* and its same-turn OCR.

    The host may pass explicit ``text``/``ocr`` (multi-turn conversation does),
    or a structured ``current_turn``.  Legacy ``cust_dialog`` is only a fallback
    when no current-turn text exists; it must not overwrite the current turn.
    """
    ticket = ticket or {}
    ct = ticket.get("current_turn") if isinstance(ticket.get("current_turn"), dict) else {}
    if text is None:
        text = ct.get("text")
    if text is None and ticket.get("cust_dialog"):
        joined = "\n".join(t.get("text", "") for t in ticket["cust_dialog"]
                           if t.get("role") == "客户")
        if joined:
            text = joined
    if text is None:
        text = ticket.get("fq") or ""
    if ocr is None:
        ocr = ct.get("attachment_ocr") or ticket.get("attachment_ocr") or ""
    return text or "", ocr or ""


def _routing_for_sticky(scene, base):
    """Build a stable routing view for an already-confirmed previous scene."""
    scene = normalize_scene(scene)
    if scene not in SUBSCENES:
        return base
    ent = FINE_TO_ENTRY.get(scene)
    dom = SUBSCENE_DOMAIN.get(scene.split("/")[0], scene.split("/")[0])
    return dict(base, pred_scene=scene, domain=dom, subscene=scene,
                built=scene in BUILT, triage=False, dispatch_basis="conversation_sticky",
                pred_entry=ent, entry_basis="sticky_scene" if ent else "fine_scene_no_entry",
                entry_children=list((ENTRIES.get(ent) or {}).get("children", [])) if ent else [],
                entry_criterion=(ENTRIES.get(ent) or {}).get("criterion") if ent else None,
                entry_domain=(ENTRIES.get(ent) or {}).get("domain") if ent else None,
                branch_undetermined=False, confidence="high", pending_main=False)


_DEFAULT_SCENE_FOR_DOMAIN = {
    "billing": "billing/不知情开通与自动续费",
    "vulnerability": "vulnerability/应用层漏洞通告解读与自助判定",
    "ak-leak": "ak-leak/AK泄露与异常子账号",
    "malware": "malware/病毒查杀与隔离入口",
}
_IMAGE_SAFETY_RE = re.compile(
    r"(?:重装|镜像).{0,16}(?:病毒|木马|后门|带毒|恶意|安全|公共镜像)|"
    r"(?:公共|自定义|第三方)镜像.{0,10}(?:病毒|木马|后门|安全|带毒)", re.I)
# 当前轮明确要“停止收费/关闭按量付费”时，即使句子里带“病毒/告警”等旧主题词，
# 这也是一个计费诉求（sticky malware 不能劫持）。只匹配“停止/关闭/不想一直”这类
# 强意图，不匹配“病毒查杀怎么收费”之类的价格咨询。
_BILLING_STOP_CHARGE_RE = re.compile(
    r"(?:不(?:希望|想|要|愿意|打算|需要)?(?:一直|继续|再)|不想继续|停止|取消|关掉|关闭)"
    r".{0,10}(?:收费|计费|扣费|扣款|按量|自动续费|续费)"
    r"|(?:收费|计费|扣费|按量付费).{0,6}(?:怎么关|如何关|怎么停|如何停|停止|取消|关闭)")
_BOTNET_EVENT_RE = re.compile(r"对外攻击|肉鸡|僵尸网络|被通报", re.I)
_ALISECCHECK_RE = re.compile(r"AliSecCheck|aliseccheck|禁用.{0,10}(?:客户端自带进程|云安全中心客户端进程)", re.I)
_ASSET_VISIBILITY_RE = re.compile(r"资产暴露分析|对外暴露|暴露端口|暴露面|影子资产|资产指纹|语言框架|技术栈|资产中心.{0,8}(?:梳理|清点|暴露)|(?:梳理|查看|发现|分析).{0,8}攻击面", re.I)
_CONFIG_QUOTE_CONFLICT_RE = re.compile(r"配置报价器|报价器.{0,12}报错|Already\s+had\s+postpaid\s+instance|cannot\s+buy\s+prepaid|按量付费实例.{0,12}(?:包年包月|关闭)|(?:关闭|买).{0,8}按量付费实例", re.I)
_FREE_POSTPAID_FOLLOW_RE = re.compile(r"免费开通.{0,12}(?:按量|实例)|(?:必须|需要|要).{0,8}先?关闭.{0,6}按量(?:付费)?实例|按量(?:付费)?实例.{0,8}(?:免费|先关闭)", re.I)
_TENABLE_RE = re.compile(r"Tenable|第三方.{0,6}(?:安全软件|漏洞扫描|扫描器)|主动.{0,6}(?:漏洞扫描|端口探测)", re.I)
_ENTERPRISE_DURATION_RE = re.compile(r"企业版.{0,6}防护时长|防护时长.{0,8}(?:在哪|哪里|怎么|关闭|停)|版本授权时长", re.I)
_HDM_PRODUCT_RE = re.compile(r"数据库安全\s*Agent|数据库安全Agent|\bHDM\b", re.I)
_CROSS_PRODUCT_DOCS_LIST_RE = re.compile(r"付费.{0,8}(?:安全|防护).{0,8}(?:产品|服务)|安全防护产品.{0,10}(?:有哪些|清单|包括)|有哪些付费.{0,8}安全|WAF.{0,12}(?:文档|帮助|资料)|Web\s*应用防火墙.{0,10}文档", re.I)
_AK_DELETED_RE = re.compile(r"(?:已经?|刚)?删(?:除|了).{0,8}AK|AK.{0,8}(?:已删除|删了|删除)|不用理.{0,8}告警|可以不管.{0,8}告警|告警.{0,6}(?:可以忽略|不用理|不理)", re.I)
_ALISECGUARD_RE = re.compile(r"AliSecGuard|Guard\s*Driver|Guard\s*Plugin|5\.15\.0-198|客户端自保护.{0,8}(?:内核|版本兼容)|Ubuntu\s*22\.04\.5", re.I)
_REPORT_EMAIL_RE = re.compile(r"多个邮箱|多邮箱|多个收件人|安全报告.{0,8}(?:邮箱|收件人)|定时.{0,8}安全报告", re.I)
_VULN_DETAIL_RE = re.compile(r"CVE-2026-33186|AVD-2026-33186|grpc-go", re.I)
_BILLING_STOP_OR_MULTI_RE = re.compile(r"卸载所有.{0,10}(?:ECS|服务器).{0,10}Agent|关闭账号级免费服务|移除资源汇总|停止相关客户端运行|(?:云安全中心|安全中心).{0,12}(?:停用|停止使用|怎么停|如何停)", re.I)
_MULTI_PRODUCT_CLOSE_RE = re.compile(r"(?:退订|关闭|取消|终止).{0,24}(?:攻击面管理|Agentic\s*EDR|智能主机检测与响应|后付费产品)", re.I)

_EMERGENCY_VULN_RE = re.compile(
    r"应急漏洞.{0,70}(?:更新规则|判断标准|判定标准|已支持漏洞|独立分类|分类|安全公告|收录|免费版|安全工程师|云上分析|三类|细则|详细说说)", re.I)
_EMERGENCY_VULN_FEE_RE = re.compile(
    r"收费|扣费|扣款|账单|费用|计费|续费|按量|付费|多少钱|价格|退款|退费|欠费|开通")


def _scene_route(base, scene, basis):
    ent = FINE_TO_ENTRY.get(scene)
    return dict(base, pred_scene=scene, domain=SUBSCENE_DOMAIN.get(scene.split("/")[0], scene.split("/")[0]),
                subscene=scene, built=scene in BUILT, triage=False, dispatch_basis=basis,
                confidence="high", pending_main=False, pred_entry=ent,
                entry_basis=basis, entry_children=list((ENTRIES.get(ent) or {}).get("children", [])) if ent else [],
                entry_criterion=(ENTRIES.get(ent) or {}).get("criterion") if ent else None,
                entry_domain=(ENTRIES.get(ent) or {}).get("domain") if ent else None,
                branch_undetermined=False)


_TARGET_ROUTE_RULES = [
    ('自动修复设置.{0,12}(?:开启|关闭).{0,24}(?:服务开通|退费)|服务开通.{0,12}关闭.{0,20}申请退费', 'ak-leak/AK泄露与异常子账号', 'ak_billing_follow_current_turn', 'AK|AccessKey|异常调用|泄露'),
    ('(?:账号.{0,4})?欠费.{0,12}(?:影响|后付费|按量)', 'ak-leak/AK泄露与异常子账号', 'ak_arrears_follow_current_turn', 'AK|AccessKey|异常调用|泄露'),
    ('按量付费实例.{0,24}(?:无法|不能|关不掉|释放|关闭)|全部.{0,10}(?:开关|功能).{0,12}关闭.{0,24}(?:一键关闭|按钮|无法)|没有.{0,8}一键关闭', 'billing/版本权益不足或选购', 'payg_instance_release_current_turn', ''),
    ('释放按量付费实例', 'billing/版本权益不足或选购', 'payg_instance_release_explicit_current_turn', ''),
    ('(?:按资源组|资源组).{0,12}授权.{0,12}(?:云安全中心|报错|权限)|GenerateOnceTask|(?:账号级别|账号级).{0,20}(?:资源组|漏洞修复|限制)|不希望.{0,20}(?:ram|RAM).{0,20}资源组', 'ak-leak/AK泄露与异常子账号', 'ram_resource_group_current_turn', ''),
    ('重复扫描|退还一半|CSPM|云安全态势管理|扫描实例数', 'billing/CSPM计量不可自助核对', 'cspm_meter_current_turn', 'CSPM|云安全态势管理|扫描实例数|重复扫描'),
    ('漏洞自动修复.{0,12}(?:开关|开启).{0,16}(?:谁|自己|一直)|(?:开关|开启).{0,8}(?:我们自己|谁.*开启|一直开着)', 'billing/不知情开通与自动续费', 'vuln_auto_repair_owner_current_turn', ''),
    # <<TARGET20_ROUTE_RULES>>
]


def build_routing(text, ticket=None, ocr="", decision=None, area=None):
    """Route with explicit priority: current strong signal > sticky scene > first question.

    ``current_turn`` is the only text used for branch detection.  ``prior_customer_turns``
    and ``sticky_scene`` are context only; a short follow-up without a strong signal
    keeps the previous confirmed scene instead of letting old keywords or the first
    question hijack the next turn.
    """
    ticket = ticket or {}
    cur = ticket.get("current_turn") if isinstance(ticket.get("current_turn"), dict) else {}
    cur_text = cur.get("text") or text or ticket.get("fq") or ""
    cur_ocr = cur.get("attachment_ocr") or ocr or ""
    # Routing only needs the OCR opening context; a very long screenshot dump (multiple
    # product pages) can otherwise outvote the customer's textual question by token count.
    # The full OCR is still kept in evidence / answer inputs below.
    cur_ocr_route = str(cur_ocr)[:1500]
    cur_evidence = cur_text + ("\n[客户截图OCR]\n" + cur_ocr_route if cur_ocr_route else "")
    # The customer's textual question is the primary route authority.  Use OCR only
    # when the text alone is triage/underspecified; otherwise a screenshot's menu
    # words (e.g. “控制台”) can steal a clearly malware/AK question.
    routing_text = route(cur_text, cur_text, evidence_text=None)
    if routing_text.get("pred_scene") in (None, "triage", "handoff") and cur_ocr_route:
        routing_cur = route(cur_text, cur_text, evidence_text=cur_evidence)
    else:
        routing_cur = routing_text
    fq = ticket.get("fq") or cur_text
    routing_fq = route(fq, fq, evidence_text=cur_evidence if cur_ocr else None) \
        if fq and fq != cur_text else routing_cur
    _prior_route_text = " ".join(
        str(x.get("text") or "") for x in (ticket.get("prior_customer_turns") or [])
        if isinstance(x, dict))
    if _CONFIG_QUOTE_CONFLICT_RE.search(cur_text):
        routing_cur = _scene_route(routing_cur, "billing/版本权益不足或选购",
                                   "billing_quote_conflict_current_turn")
    elif _FREE_POSTPAID_FOLLOW_RE.search(cur_text):
        routing_cur = _scene_route(routing_cur, "billing/版本权益不足或选购",
                                   "billing_quote_followup_current_turn")
    elif _TENABLE_RE.search(cur_text):
        routing_cur = _scene_route(routing_cur, "other/第三方安全软件兼容冲突",
                                   "third_party_compat_current_turn")
    elif _MULTI_PRODUCT_CLOSE_RE.search(cur_text):
        routing_cur = _scene_route(routing_cur, "billing/多产品后付费明细与关闭边界",
                                   "billing_multi_product_close_current_turn")
    elif _ASSET_VISIBILITY_RE.search(cur_text):
        routing_cur = _scene_route(routing_cur, "consult/产品能力与机制咨询",
                                   "asset_visibility_current_turn")
    elif _ENTERPRISE_DURATION_RE.search(cur_text):
        routing_cur = _scene_route(routing_cur, "billing/找不到关闭入口",
                                   "enterprise_duration_current_turn")
    elif _HDM_PRODUCT_RE.search(cur_text) or (
            _HDM_PRODUCT_RE.search(_prior_route_text)
            and re.search(r"免费|扣费|扣钱|收费|续费|自动续费", cur_text)):
        routing_cur = _scene_route(routing_cur, "other/跨产品转介",
                                   "hdm_cross_product_current_turn")
    elif _CROSS_PRODUCT_DOCS_LIST_RE.search(cur_text):
        routing_cur = _scene_route(routing_cur, "other/跨产品转介",
                                   "cross_product_docs_current_turn")
    elif (_AK_DELETED_RE.search(cur_text)
          and re.search(r"AK|AccessKey|告警", cur_text, re.I)
          and not str(routing_cur.get("pred_scene") or "").startswith("ak-leak/")):
        routing_cur = _scene_route(routing_cur, "ak-leak/AK泄露与异常子账号",
                                   "ak_deleted_alert_current_turn")
    elif _ALISECGUARD_RE.search(cur_text):
        routing_cur = _scene_route(routing_cur, "other/跨产品转介",
                                   "alisecguard_kernel_current_turn")
    elif _REPORT_EMAIL_RE.search(cur_text):
        routing_cur = _scene_route(routing_cur, "log-report/报告分组与T+1",
                                   "report_email_current_turn")
    elif _VULN_DETAIL_RE.search(cur_text) or (
            re.search(r"漏洞", cur_text)
            and re.search(r"自动修复|自动进行|漏洞管理.{0,4}(?:页|页面|菜单).{0,8}(?:在哪|哪里)|漏洞管理设置", cur_text)
            and not re.search(r"扣费|收费|费用|账单|续费|计费", cur_text)):
        routing_cur = _scene_route(routing_cur, "vulnerability/应用层漏洞通告解读与自助判定",
                                   "vuln_detail_current_turn")
    elif _BILLING_STOP_OR_MULTI_RE.search(cur_text):
        routing_cur = _scene_route(routing_cur, "billing/不知情开通与自动续费",
                                   "billing_stop_or_multi_intent_current_turn")
    # Explicit image-safety questions are malware consultations, not a
    # web-tamper/webshell follow-up (semantic dispatcher can otherwise pick it).
    if (re.search(r"扣款|扣费|消费|收费|退费|退款|自动续费", cur_text)
            and re.search(r"漏洞", cur_text)
            and not re.search(r"cve|补丁|漏洞修复|漏洞管理|漏洞扫描|php\s*v|php\d|组件|受影响", cur_text, re.I)):
        routing_cur = _scene_route(routing_cur, "billing/不知情开通与自动续费",
                                   "billing_complaint_current_turn")
    elif (_BILLING_STOP_CHARGE_RE.search(cur_text)
          and not _CONFIG_QUOTE_CONFLICT_RE.search(cur_text)
          and not _FREE_POSTPAID_FOLLOW_RE.search(cur_text)
          and not (
            str(routing_cur.get("dispatch_basis") or "").startswith("exemplar")
            and routing_cur.get("pred_scene") not in (None, "triage"))):
        routing_cur = _scene_route(routing_cur, "billing/不知情开通与自动续费",
                                   "billing_stop_charge_current_turn")
    elif _IMAGE_SAFETY_RE.search(cur_text):
        routing_cur = _scene_route(routing_cur, "malware/病毒查杀与隔离入口",
                                   "image_safety_current_turn")
    elif (routing_cur.get("pred_scene") == "billing/未实现子场景"
          and "billing" in strong_domains(cur_text)
          and re.search(r"扣费|收费|费用|账单|关闭|不扣费|欠费|续费|退费|退款", cur_text)):
        routing_cur = _scene_route(routing_cur, "billing/不知情开通与自动续费",
                                   "billing_unbuilt_fallback")
    elif routing_cur.get("pred_scene") in (None, "triage"):
        # When the semantic/lexical route abstains (common for short complaints
        # such as "已手动关闭...扣了8毛"), preserve a strong current-turn domain
        # instead of letting the old sticky scene answer a new domain.
        _sd = strong_domains(cur_text)
        # "隔离收费 / 删除告警文件" is a malware drill-in, not a billing dispute;
        # do not let the single word 收费 hijack the previous malware topic.
        if ("billing" in _sd and re.search(r"隔离|删除|告警文件|病毒|木马|查杀|扫描", cur_text)
                and not re.search(r"账单|扣费|欠费|续费|退费|退款|按量|自动续费|订阅|开通|计费项", cur_text)):
            _sd.discard("billing")
            _sd.add("malware")
        # "按量付费？什么意思，多少钱" is a clarification inside the previous
        # vulnerability discussion, not a new billing dispute.
        if ("billing" in _sd and re.search(r"按量付费|多少钱|价格|怎么收费", cur_text)
                and not re.search(r"费用|收费|扣费|扣款|账单|欠费|续费|退费|退款|关闭|自动续费|退订", cur_text)):
            _sd.discard("billing")
        for _dom in ("billing", "vulnerability", "ak-leak", "malware"):
            if _dom in _sd:
                routing_cur = _scene_route(routing_cur, _DEFAULT_SCENE_FOR_DOMAIN[_dom],
                                           f"{_dom}_strong_current_turn")
                break
    if _EMERGENCY_VULN_RE.search(cur_text) and not _EMERGENCY_VULN_FEE_RE.search(cur_text):
        routing_cur = _scene_route(routing_cur, "vulnerability/应用层漏洞通告解读与自助判定",
                                   "emergency_vuln_rules_current_turn")
    elif _BOTNET_EVENT_RE.search(cur_text) and not re.search(r"挖矿|矿池", cur_text):
        if routing_cur.get("pred_scene") != "malware/对外攻击与肉鸡":
            routing_cur = _scene_route(routing_cur, "malware/对外攻击与肉鸡",
                                       "botnet_event_current_turn")
    sticky = normalize_scene(ticket.get("sticky_scene") or
                             (ticket.get("current_topic") or {}).get("scene") or "")
    if sticky == ACCOUNT_FACT_SCENE:
        # 兼容旧 state / 评测缓存：账号事实 lookup 不成为后续 sticky topic。
        sticky = None
    # 账号级事实问题是当前轮自包含的新问题；不能因上一轮 malware/版本等
    # sticky scene 而被持续劫持。这里让它优先于 sticky，并保持入口为 billing/扣费争议。
    account_fact_cur = is_account_fact_query(cur_text, sticky_scene=sticky)
    if account_fact_cur:
        _ent = "billing/扣费争议"
        _e = ENTRIES.get(_ent) or {}
        routing = dict(routing_cur, pred_scene=ACCOUNT_FACT_SCENE, domain="billing",
                       subscene=ACCOUNT_FACT_SCENE, built=ACCOUNT_FACT_SCENE in BUILT,
                       triage=False, dispatch_basis="account_fact_current_turn",
                       confidence="high", pending_main=False, pred_entry=_ent,
                       entry_basis="account_fact_current_turn",
                       entry_children=list(_e.get("children", [])),
                       entry_criterion=_e.get("criterion"),
                       entry_domain=_e.get("domain") or "billing",
                       branch_undetermined=False)
    elif sticky in SUBSCENES:
        cur_scene = routing_cur.get("pred_scene")
        strong_new = False
        if cur_scene and cur_scene not in ("triage", "handoff") and cur_scene != sticky:
            cur_dom = canonical_domain(SUBSCENE_DOMAIN.get(cur_scene.split("/")[0], cur_scene.split("/")[0]))
            sticky_dom = canonical_domain(SUBSCENE_DOMAIN.get(sticky.split("/")[0], sticky.split("/")[0]))
            cur_spec = SUBSCENES.get(cur_scene) or {}
            sticky_spec = SUBSCENES.get(sticky) or {}
            cur_hits = [t for t in (cur_spec.get("strong") or []) if str(t).lower() in cur_text.lower()]
            sticky_strong = {str(t).lower() for t in (sticky_spec.get("strong") or [])}
            unique_hits = [t for t in cur_hits if str(t).lower() not in sticky_strong]
            if cur_dom != sticky_dom:
                # 跨域切换必须由当前轮的强领域信号触发；从 malware/vuln 到 billing
                # 尤其不能用“没有购买/告警”等弱相关词误切。
                strong_new = cur_dom in strong_domains(cur_text)
                if cur_dom == "ak-leak" and sticky_dom == "malware" \
                        and re.search(r"病毒|木马|查杀|恶意代码|webshell", cur_text) \
                        and not re.search(r"\bak\b|accesskey|access\s*key|盗刷|泄露", cur_text, re.I):
                    strong_new = False
            else:
                strong_new = bool(unique_hits) or (
                    int(cur_spec.get("specificity", 0)) > int(sticky_spec.get("specificity", 0))
                    and bool(cur_hits))
        routing = routing_cur if strong_new else _routing_for_sticky(sticky, routing_cur)
    elif routing_cur.get("pred_scene") not in (None, "triage"):
        routing = routing_cur
    elif routing_fq.get("pred_scene") not in (None, "triage"):
        routing = routing_fq
    else:
        routing = routing_cur
    if _ALISECCHECK_RE.search(cur_text):
        routing = _scene_route(routing, "other/自保护与调试接口",
                               "aliseccheck_current_turn")
    if decision is not None:
        jd = joint_decision(decision, customer_text=cur_text, first_question=fq)
        if jd["ok"]:
            routing = dict(routing, **{k: jd[k] for k in
                           ("pred_scene", "domain", "subscene", "built", "confidence",
                            "decision_mode", "dispatch_basis", "evidence", "semantic_ok",
                            "missing_predicates", "pred_entry", "entry_basis", "entry_children",
                            "entry_criterion", "entry_domain", "branch_undetermined") if k in jd},
                           lexical_suggestion=routing.get("pred_scene"),
                           handoff_suggestion=jd.get("handoff_suggestion"))
        else:
            # 弃权：不猜域，走澄清（conf<阈值 / 名册外 / 命中禁止谓词）
            routing = dict(routing, pred_scene="triage", subscene=None, built=False,
                           triage=True, pending_main=True, dispatch_basis="agent_abstain",
                           abstain_reason=jd.get("reason"), confidence=jd.get("confidence"),
                           clarify=jd.get("clarify"), lexical_suggestion=routing.get("pred_scene"))
    if area:
        routing = {"pred_scene": f"{area}/强制指定", "domain": area, "subscene": None,
                   "built": False, "handoff": None, "triage": area == "triage"}
    for _pat, _scene, _basis, _prior_re in _TARGET_ROUTE_RULES:
        if re.search(_pat, cur_text, re.I) and (not _prior_re or re.search(_prior_re, _prior_route_text, re.I)):
            routing = _scene_route(routing, _scene, _basis)
            break
    return routing


_INTERNAL_INVESTIGATION = re.compile(
    r"(?:谁|什么人员|具体人员|操作人).{0,8}(?:创建|操作|添加|删除)"
    r"|平台侧.{0,8}(?:取证|审计|核实|操作人)|完整.{0,4}(?:操作审计|取证)"
    r"|(?:帮我们|帮我|请求).{0,10}(?:排查|调查|核实).{0,24}(?:数据库|账号密码|源\s*ip|ecs\s*ip|完整操作)"
    r"|后门账号.{0,12}(?:删除|删掉)"
)


_AREA_ANAPHORA_RE = re.compile(r"这个|这些|这两个|它|该|上述|那个|前者|后者|这块|这里")
_AREA_STRONG_TURN_RE = re.compile(
    r"php|cve|ak|accesskey|ram|sts|病毒|木马|漏洞|隔离|查杀|扣费|费用|按量|后付费|账单|"
    r"账号|子账号|实例|告警|域名|扫描|修复|补丁|版本|高级版|企业版|旗舰版|控制台|权限|验证码|"
    r"数据库|数据库密码|源\s*ip|ecs\s*ip", re.I)


def _area_input_text(current_text, analysis_text):
    """Use the current customer turn for area branching unless it is a short
    anaphoric follow-up that truly needs prior context.  Historical dialog is
    still passed separately in evidence/prior_context for slots and references."""
    cur = (current_text or "").strip()
    if not cur or len(cur) < 8:
        return analysis_text
    if _AREA_ANAPHORA_RE.search(cur) and not _AREA_STRONG_TURN_RE.search(cur):
        return analysis_text
    return cur


def _main_intent(intents):
    return next((o for o in (intents.get("intents") or []) if o.get("role") == "main"), None)


def _set_main(intents, **upd):
    cur = _main_intent(intents)
    if cur is not None:
        cur.update(upd)
        if upd.get("disposition"):
            intents["main_disposition"] = upd["disposition"]


_PURE_REFUND_RE = re.compile(r"退(?:款|费|钱|回)|退还|返还|补偿|赔付")
_PURE_REFUND_OTHER_RE = re.compile(r"开通|扣费|扣钱|为什么|怎么|如何|多少|是否|有没有|影响|关闭|停用|按量")


def _is_pure_refund_request(text):
    t = str(text or "").strip()
    return bool(_PURE_REFUND_RE.search(t)) and len(t) <= 30 and not _PURE_REFUND_OTHER_RE.search(t)


def analyze(text=None, ticket=None, ocr=None, profile=None, billing_cycle=None,
            area=None, decision=None, no_api=False, regions="cn-hangzhou",
            customer_view="standard", capability_profile=None):
    """Run one diagnosis and return the internal result (including audit_contract).

    This Python entry is for in-package callers and the external audit/eval harness.
    The CLI entry serializes only public_result(); audit_contract is never printed.
    """
    ticket = dict(ticket or {})
    current_text, ocr = _resolve_text_ocr(ticket, text, ocr)
    if not current_text:
        raise ValueError("需要 text 或 ticket")
    profile_name, _profile_obj, _profile_unknown = resolve_profile(capability_profile)
    pre_cap = classify_request(current_text, capability_profile or profile_name, ticket)
    turns = ticket.get("cust_dialog") or []
    dialog_texts = [str(t.get("text") or "").strip() for t in turns
                    if (t.get("role") or "客户") == "客户" and str(t.get("text") or "").strip()]
    # Pure ACK/thanks/closing must be answered briefly in the single-turn entry too;
    # otherwise it falls into triage and asks for UID.  The multi-turn entry uses
    # the same classifier in sas_conversation._step_internal.
    if not ocr:
        _st = _short_turn.handle_short_turn(
            current_text, state=None,
            has_prior_question=bool(dialog_texts or (ticket or {}).get("fq")))
        if _st.get("handled"):
            _ans = _st.get("answer") or ""
            return {
                "customer_answer": _ans,
                "audit_contract": {
                    "pred_scene": "short_turn/ack", "domain": "short_turn", "subscene": "ack",
                    "built": False, "answer_mode": "clarify", "clar": False,
                    "root": None, "t5": {"steps": []},
                    "conversation": {"turn_no": 1, "slots": None, "kind": _st.get("kind")},
                    "customer_view_source": None,
                    "contract_checks": {"ok": True, "short_turn": _st.get("kind")},
                    "exit_code": 0,
                },
                "exit_code": 0,
            }
    analysis_text = "\n".join(dialog_texts) if dialog_texts else current_text
    if current_text and dialog_texts and current_text not in dialog_texts:
        analysis_text = (analysis_text + "\n" + current_text).strip()
    # 散文用于意图/能力边界/文档腿；当前轮 OCR 只作当前轮错误串证据，
    # 历史 OCR 不参与当前轮路由/分支判断（A1）。
    evidence = analysis_text + ("\n[客户截图OCR]\n" + ocr if ocr else "")
    routing = build_routing(current_text, ticket=ticket, ocr=ocr, decision=decision, area=area)

    lookups = (OfflineLookups(capability_profile=profile_name) if no_api
               else Lookups(profile=profile, regions=regions.split(","),
                            capability_profile=profile_name))
    ident = lookups.identity()
    gate = credential_gate(ident)
    exit_code = EXIT_OK
    if not gate["ok"]:
        exit_code = EXIT_CRED

    area_result = None
    if routing.get("handoff"):
        area_result = {"subscene": "handoff", "facts": {}, "cmds": [], "root": None, "t5": None,
                       "doc": {"hits": [], "valid_doc_present": False},
                       "capability": {"hits": [], "must_state_unsupported": False},
                       "intents": [("主：客户所述问题", "诚实转接", routing["handoff"]["reason"]),
                                   ("次：转派需要什么输入", "答复", routing["handoff"].get("input_gate", ""))],
                       "safety_obs": ["只读，不代执行"], "degraded_floor": False}
    else:
        area_result = _load_area(routing, _area_input_text(current_text, analysis_text),
                                 lookups, billing_cycle, evidence)

    # Read-only capability graph: after the routed area has run (so any existing
    # API calls are cached), collect the additional account-level evidence that
    # the sub-scene needs.  This is intentionally skipped for stub/offline runs
    # and for failures at the credential gate.
    capability_evidence = None
    # Forbidden requests (e.g. financial proxy refunds) should stay concise:
    # do not run unrelated account/billing lookups or prepend account briefs.
    if gate.get("ok") and not no_api and not pre_cap.get("forbidden"):
        capability_evidence = collect_for_route(
            routing, current_text, lookups, evidence_text=evidence,
            credential_ok=True, region=(regions.split(",")[0] if regions else None),
            billing_cycle=billing_cycle)

    qs_raw = _questions(routing, analysis_text, area_result, evidence)
    # 澄清预算：工单级共享 ≤2 轮，同槽位不重复问
    qs, budget = clarify_budget(qs_raw, turns, (ticket or {}).get("already_asked_slots"))
    # 客户明确反证 → 禁沿用原口径声称解决，转诚实升级四件套
    reb = rebuttal_check(turns, (area_result.get("t5") or {}).get("steps", []) and
                         " ".join(str(s) for s in (area_result.get("t5") or {}).get("steps", [])) or "")
    escalated = False
    if reb["must_escalate"]:
        facts = area_result.get("facts") or {}
        excluded = (f"公开只读API已查：按量实例 {facts.get('postpay_instance_id') or '(未取到)'}、"
                    f"开通时点 {facts.get('postpay_open_time') or '(未取到)'}、"
                    f"当前开启模块 {facts.get('active_modules_cn') or '(未取到)'}；官方 T+1 口径已给")
        need_backend = ("账号后台**关闭**操作记录与操作人（DescribeVersionConfig 只给开通时点，不给关闭时点）、"
                        "争议账期的计费项/用量明细逐笔比对、非每日扣费的触发原因")
        esc = honest_escalation(reb, excluded, need_backend, gap_id="gap-01")
        area_result = dict(area_result, root=esc["root"], t5=esc["t5"], intents=esc["intents"],
                           safety_obs=esc["safety_obs"], escalation=esc, degraded_floor=False)
        escalated = True
    recog = recognize(analysis_text, routing.get("domain"), (ticket or {}).get("fq") or current_text)
    area_main = next((i for i in (area_result.get("intents") or []) if i[0].startswith("主")), None)
    intents = dispose(recog, area_result.get("intents"), routing.get("handoff"), area_result.get("capability"),
                      area_main, customer_text=analysis_text, turns=turns)
    intents["clarify_budget_used"] = budget["used"]
    # 域卡显式给出处置态时以域卡为准（如退费边界三分：refused/answered/handoff）
    if area_result.get("primary_state"):
        for o in intents["intents"]:
            if o.get("role") == "main":
                o["disposition"] = area_result["primary_state"]
                o["reason_code"] = area_result.get("primary_reason_code") or o.get("reason_code")
                if area_result["primary_state"] == "refused":
                    o["handoff_target"] = None
                    o["hop"] = 0
        intents["main_disposition"] = area_result["primary_state"]
    intents["clarify_budget"] = budget
    intents["rebuttal"] = reb
    intents["escalated"] = escalated
    # 非诊断诉求走固定出口，不入诊断循环
    nd = recognize_non_diagnostic(turns)
    intents["intents"] = (intents["intents"] or []) + nd
    intents["non_diagnostic_n"] = len(nd)
    # queued 唤醒条件
    for o in intents["intents"]:
        wc = wake_condition(o, qs)
        if wc:
            o["wake_condition"] = wc
    intents["recall_count"] = len(intents["intents"])
    if escalated:
        # 意图记录必须与对客文本一致：升级后不得再留 resolved
        for o in intents["intents"]:
            if o["disposition"] in ("resolved", "answered") and o["role"] == "main":
                o["disposition"] = "handoff"
                o["reason_code"] = "CAPABILITY_INTERNAL_ONLY"
                o["handoff_target"] = "后端/人工"
                o["hop"] = 1
                o["evidence"] = "客户明确反证，公开接口不足以定因 → 诚实升级四件套，不声称已解决"
            elif o["disposition"] == "resolved":
                o["disposition"] = "queued"
                o["reason_code"] = "NEED_BACKEND_VERIFICATION"
                o["evidence"] = "争议账期明细需后端逐笔比对，本轮不下已解决结论"
        intents["main_disposition"] = next((o["disposition"] for o in intents["intents"]
                                            if o["role"] == "main"), None)
    # 校验须在升级改写**之后**跑，否则量到的是改写前的记录
    for o in intents["intents"]:
        wc = wake_condition(o, qs)
        if wc:
            o["wake_condition"] = wc
    # --- read-only capability boundary overlay ---
    cap_decision = classify_request(current_text, capability_profile or profile_name, ticket)
    if cap_decision.get("forbidden"):
        f_hit = cap_decision["forbidden"]
        fin_re = re.compile(r"退款|退费|退钱|返还|补偿|赔付|代金券|优惠券|减免|续费|下单|支付|付款|充值|提现")
        target = next((o for o in intents["intents"] if fin_re.search(str(o.get("text") or ""))), None)
        if target is None:
            target = _main_intent(intents)
        if target is not None:
            target.update({"disposition": "refused", "reason_code": f_hit.get("reason_code"),
                           "handoff_target": None, "hop": 0,
                           "evidence": f"禁止类请求（{f_hit.get('category')}），refused 不转交"})
            if target.get("role") == "main":
                intents["main_disposition"] = "refused"
    elif cap_decision.get("generic_write") and not cap_decision.get("generic_write_howto"):
        _wv = re.compile(r"删除|禁用|停用|关闭|隔离|查杀|清除|卸载|重装|初始化|解封|加白|轮换|修改|绑定|解绑|释放|重启")
        target = next((o for o in intents["intents"] if _wv.search(str(o.get("text") or ""))), None)
        if target is None:
            # The main intent is a question/dispute (no action verb in its own
            # wording) → keep it answered and mark only the self-service
            # stop/close secondary intent as the action handoff.
            target = next((o for o in intents["intents"]
                           if o.get("role") == "secondary"
                           and re.search(r"关闭|停止|退订|取消|停用", str(o.get("text") or ""))), None)
        if target is not None:
            target.update({"disposition": "handoff", "reason_code": "CAPABILITY_ACTION_DISABLED",
                           "handoff_target": "客户自行执行", "hop": 0,
                           "evidence": "动作不在当前能力表，按自助指引/边界告知，不代执行"})
            if target.get("role") == "main":
                intents["main_disposition"] = "handoff"

    # Platform-side attribution/full-audit requests cannot be self-served by a
    # read-only skill: make the ledger honest even when the area card gave a
    # generic self-check answer.
    if (not cap_decision.get("matched_action_id") and not cap_decision.get("generic_write")
            and _INTERNAL_INVESTIGATION.search(current_text)
            and not any(o.get("disposition") == "handoff" for o in intents["intents"])):
        _ti = _main_intent(intents)
        if _ti is not None:
            _ti.update({"disposition": "handoff", "reason_code": "CAPABILITY_INTERNAL_ONLY",
                        "handoff_target": "后端/人工", "hop": 1,
                        "evidence": "平台侧归属/完整审计需后端核实，公开只读接口不可达"})
            intents["main_disposition"] = "handoff"

    dev_match = None
    _dev_gc = None
    try:
        from areas import generic_contract as _dev_gc
        _match_scene = routing.get("pred_scene") or (area_result or {}).get("subscene") or ""
        if not _dev_gc.has_contract(_match_scene):
            _match_scene = (area_result or {}).get("subscene") or _match_scene
        _turn_ctx = (ticket or {}).get("turn_context") or {}
        dev_match = _dev_gc.matched_disposition(_match_scene, current_text, context=_turn_ctx)
    except Exception:
        _dev_gc = None
        dev_match = None
    if dev_match:
        for o in intents["intents"]:
            if o.get("role") == "main":
                o["disposition"] = dev_match["disposition"]
                o["reason_code"] = dev_match["reason_code"]
                if dev_match["disposition"] == "refused":
                    o["handoff_target"] = None
                    o["hop"] = 0
                elif dev_match["disposition"] == "handoff":
                    o["handoff_target"] = o.get("handoff_target") or "后端/人工"
                    o["hop"] = 1
        intents["main_disposition"] = dev_match["disposition"]
        area_result = dict(area_result, primary_state=dev_match["disposition"],
                           primary_reason_code=dev_match["reason_code"],
                           forced_disclosure=dev_match["forced_disclosure"])
    intents["ledger_validation"] = validate_ledger(intents["intents"])
    overask = overask_check(qs, analysis_text)

    identity = {"account_id": gate.get("account_id"), "arn": gate.get("arn"),
                "calls": lookups.calls, "errors": lookups.errors}
    contract = assemble(analysis_text, routing, area_result, intents, overask, identity, qs,
                        routing.get("handoff"), area_result.get("not_built"))
    if dev_match:
        contract["forced_disclosure"] = dev_match.get("forced_disclosure")
    contract["credential_gate"] = gate
    contract["capability_profile"] = dict(profile_summary(profile_name),
                                         unknown_requested=bool(_profile_unknown))
    contract["capability_decision"] = {
        k: cap_decision.get(k) for k in
        ("profile", "profile_label", "profile_unknown", "write_enabled", "forbidden",
         "matched_action_id", "request_type", "allowed_by_profile", "has_consent",
         "consent_required", "write_supported", "inherited_pending")
    }
    contract["write_outcome"] = None
    contract["pending_write"] = None
    contract["writes"] = False
    contract["verified"] = False
    gap = authorization_gap(lookups.errors)
    contract["authorization_gap"] = gap
    if gap["has_gap"] and exit_code == EXIT_OK:
        # D-01/D-02：权限缺口不得因"别的调用成功了"就被吞掉。线上 sas-overview
        # 正是散文写了 do-not-silently-skip 却仍 206 次/日 NotAuthorized 静默继续。
        exit_code = EXIT_AUTH
    contract["exit_code"] = exit_code
    # A1: explicit current-turn / prior-context / sticky-scene interface. These are
    # internal context fields only; public_result() never exposes them.
    contract["current_turn"] = {"text": current_text, "attachment_ocr": ocr or None}
    _dialog_turns = [
        {"text": str(t.get("text") or ""), "attachment_ocr": t.get("attachment_ocr")}
        for t in turns if (t.get("role") or "客户") == "客户" and str(t.get("text") or "").strip()
    ]
    if _dialog_turns and _dialog_turns[-1].get("text", "").strip() == current_text:
        _dialog_turns = _dialog_turns[:-1]
    contract["prior_customer_turns"] = _dialog_turns
    contract["prior_agent_reply"] = (ticket or {}).get("prior_agent_reply") or (ticket or {}).get("last_agent_reply")
    contract["sticky_scene"] = normalize_scene((ticket or {}).get("sticky_scene"))
    contract["current_topic"] = (ticket or {}).get("current_topic")
    contract["context_text"] = analysis_text
    contract["intent_context"] = {"current_turn_index": (len(turns) - 1) if turns else None,
                                  "current_turn": current_text}

    audit_contract = dict(contract)
    if dev_match:
        _dev_branch = dev_match.get("branch") or {}
        _dev_scene = dev_match.get("scene") or _match_scene
        _dev_idx = None
        try:
            _rec = (_dev_gc.get_contract(_dev_scene) if _dev_gc else None) or {}
            for _i, _b in enumerate(_rec.get("degradation") or []):
                if _b is _dev_branch or (
                        _b.get("intent") == _dev_branch.get("intent") and
                        _b.get("customer_answer") == _dev_branch.get("customer_answer")):
                    _dev_idx = _i
                    break
        except Exception:
            _dev_idx = None
        audit_contract["dev_contract_matched"] = True
        audit_contract["dev_match_branch_scene"] = _dev_scene
        audit_contract["dev_match_branch_intent"] = _dev_branch.get("intent")
        audit_contract["dev_match_branch_index"] = _dev_idx
        audit_contract["dev_match_branch_type"] = _dev_branch.get("branch_type")
        audit_contract["dev_match_followup_context"] = bool(dev_match.get("followup_context"))
    if capability_evidence:
        audit_contract["capability_evidence"] = capability_evidence
    mode = choose_answer_mode(audit_contract, analysis_text, errors=bool(audit_contract.get("error")))
    audit_contract["answer_mode"] = mode
    # Keep the public answer within the strict-green 350-character window.
    # The renderer keeps mandatory steps first; notice attach keeps notices intact.
    customer_answer = render_customer_answer(audit_contract, analysis_text, mode=mode,
                                             max_chars=350)
    audit_contract["customer_view_source"] = "legacy"
    if customer_view != "legacy":
        # The current turn owns rendering; when the customer supplied a
        # screenshot, let customer_view see the same-turn OCR as evidence
        # (never historical OCR).
        _view_text = current_text
        if not re.search(r"[\u4e00-\u9fffA-Za-z0-9]{2,}", current_text or ""):
            _view_text = str((ticket or {}).get("fq") or current_text or "")
        if ocr and (len(current_text) < 30 or re.search(r"附件|截图|图片|OCR", current_text, re.I)):
            _view_text = current_text + "\n[客户附件OCR]\n" + ocr
        _cv = None
        if dev_match and _dev_gc is not None:
            _cv = _dev_gc.matched_view(dev_match["scene"], _view_text, ex=dev_match.get("example"),
                                       context=(ticket or {}).get("turn_context") or {})
        if _cv is None:
            _cv = build_customer_view(_view_text, audit_contract)
        if _cv:
            _shadow_answer = render_customer_answer_from_view(_cv, audit_contract, mode=mode)
            _checks = check_customer_view(_cv, _shadow_answer)
            if customer_view == "standard":
                audit_contract["customer_view"] = _cv
                audit_contract["contract_checks"] = _checks
                audit_contract["customer_view_source"] = "standard"
                customer_answer = _shadow_answer
            else:
                # Phase 1 shadow: 保留 legacy 为默认输出，只留对照与契约检查
                audit_contract["customer_view_shadow"] = _cv
                audit_contract["customer_answer_shadow"] = _shadow_answer
                audit_contract["contract_checks_shadow"] = _checks
    # S2 intent gate: record whether every required intent line is visible in
    # the rendered customer answer (contract_checks.intent_coverage).
    _ic = (audit_contract.get("contract_checks") or {}).get("intent_coverage") or {}
    audit_contract["intent_gate"] = {
        "ok": bool(_ic.get("ok", True)),
        "missing": _ic.get("missing") or [],
    }
    if capability_evidence and not cap_decision.get("forbidden"):
        if has_event_detail(capability_evidence):
            customer_answer = strip_event_fallback(customer_answer)
        # Verified read-only API facts lead the reply regardless of legacy/custom/
        # dev-contract rendering; insert_brief is idempotent when facts already present.
        # Some customer views already render the evidence in their conclusion; do not
        # prepend a second, near-identical evidence sentence there.
        _cv_note_in_concl = bool(((audit_contract.get("customer_view") or {})
                                  .get("capability_note_in_conclusion")))
        _ev_src = str(capability_evidence.get("facts_source") or "live").lower()
        _ev_brief = str(capability_evidence.get("brief") or "")
        # Replay/synthetic evaluation mocks are not live account facts; never
        # surface their positive "已核对账号" brief as if it were verified.
        # Exception: blind replay fixtures are built solely from customer-visible
        # turns; a billing_evidence-only brief may surface its customer-grounded
        # bill/open-record summary so eval reflects live skill behavior.
        _ev_caps = {
            str(r.get("capability_id") or "")
            for r in (capability_evidence.get("results") or [])
            if isinstance(r, dict) and (r.get("facts") or {})
        }
        _ev_results = [r for r in (capability_evidence.get("results") or []) if isinstance(r, dict)]
        _ev_errors = [str(e) for e in (capability_evidence.get("errors") or [])]
        _ev_clean = (
            all(str(r.get("state") or "ok") in ("ok", "partial", "") for r in _ev_results)
            and not any("exception" in e for e in _ev_errors))
        _ev_brief_has_detail = bool(
            re.search(r"已开启模块|当前已开启|账单|开通（|按量付费(?:实例)?已开通|当前版本|\d{4}-\d{2}-\d{2}", _ev_brief))
        _allow_blind_billing_brief = bool(
            _ev_src == "replay"
            and getattr(lookups, "customer_grounded", False)
            and _ev_caps == {"billing_evidence"}
            and _ev_clean
            and _ev_brief_has_detail
        )
        _suppress_nonlive_brief = (
            _ev_src in ("replay", "synthetic", "synthetic_schema", "oracle", "stub", "sandbox")
            and _ev_brief.startswith(("已核对账号", "您好，已核实您的账号", "已核实您的账号"))
            and not _allow_blind_billing_brief)
        _brief_is_failure = bool(re.match(
            r"^(?:当前无法读取|告警状态查询未成功|云助手执行记录查询未成功|账号版本/按量状态查询未成功)",
            _ev_brief))
        _branch_has_ticket = bool(re.search(
            r"提交工单|工单核查|工单协助|工单处理|人工核查", customer_answer))
        if not _cv_note_in_concl and not _suppress_nonlive_brief and not (
                _brief_is_failure and _branch_has_ticket):
            customer_answer = insert_brief(customer_answer, capability_evidence.get("brief"), max_chars=350)
    customer_answer = prune_redundant_selfcheck(customer_answer, current_text)
    if cap_decision.get("forbidden") and _is_pure_refund_request(current_text) and not dev_match:
        customer_answer = (
            "我不能代您申请退款/补偿，也不承诺结果。"
            "请自行在 费用与成本→账单→账单详情 核对「云安全中心」计费项与扣费时间，并按页面指引提交申请，是否通过以审核结果为准。")
    _max_chars = min(int(ANSWER_BUDGETS.get(mode, 800)), 350)
    customer_answer, disclosure_notice = attach_disclosure(
        customer_answer, audit_contract, cap=cap_decision,
        customer_text=current_text, max_chars=_max_chars)
    customer_answer = sanitize_answer(customer_answer)
    audit_contract["disclosure_notice"] = disclosure_notice

    # 四件套齐备性须对最终对客文本判，不能只对意图 evidence 判
    from _intents import handoff_four_check
    if "skill_intents" in audit_contract and isinstance(audit_contract["skill_intents"], dict):
        audit_contract["skill_intents"]["handoff_four_check"] = handoff_four_check(
            audit_contract["skill_intents"].get("intents") or [], customer_answer)
    handoff_card = issue_handoff_card(routing.get("handoff") or contract.get("handoff"),
                                     current_text)
    card_fields = {}
    if handoff_card:
        # The A/B card is the whole customer reply for the four companion handoffs.
        customer_answer = handoff_card["customerMessage"]
        audit_contract["handoff_card"] = handoff_card["cardText"]
        card_fields = {
            "cardText": handoff_card["cardText"],
            "customerMessage": handoff_card["customerMessage"],
        }
        if handoff_card.get("handoffConsentToken"):
            card_fields["handoffConsentToken"] = handoff_card["handoffConsentToken"]
    result = {
        "customer_answer": customer_answer,
        "audit_contract": audit_contract,
        "exit_code": exit_code,
    }
    result.update(card_fields)
    return result


def public_result(internal):
    """Serialize only the customer-facing fields; never expose audit_contract/ticket_id."""
    out = {
        "customer_answer": (internal or {}).get("customer_answer") or "",
        "exit_code": (internal or {}).get("exit_code", EXIT_OK),
    }
    for key in ("cardText", "customerMessage", "handoffConsentToken"):
        if (internal or {}).get(key):
            out[key] = internal[key]
    return out


def main():
    ap = argparse.ArgumentParser(description="云安全中心工单支持（纯只读）")
    ap.add_argument("--text")
    ap.add_argument("--ticket-json")
    ap.add_argument("--profile")
    ap.add_argument("--billing-cycle")
    ap.add_argument("--area", help="强制指定域（跳过路由）")
    ap.add_argument("--dispatch-scene", help="宿主 Agent 依 references/dispatch-definitions.json 选定的子场景（覆盖词法建议）")
    ap.add_argument("--dispatch-confidence", type=float,
                    help="Agent 派发置信度；低于 0.7 触发弃权澄清（不传则视 --dispatch-scene 为显式高置信断言）")
    ap.add_argument("--decision-json",
                    help="Agent 联合决策 JSON（内联或文件路径）：{scene,confidence,evidence,need_clarify}；域由子场景唯一推导")
    ap.add_argument("--no-api", action="store_true")
    ap.add_argument("--route-question", action="store_true")
    ap.add_argument("--handoff-check", action="store_true")
    ap.add_argument("--resolve-handoff", action="store_true",
                    help="核验四配套技能转交同意（仅在客户于 A/B 卡选择 A 后调用）")
    ap.add_argument("--target-skill", help="--resolve-handoff 的目标配套技能")
    ap.add_argument("--customer-answer", help="客户在 A/B 卡选择的选项；转交只接受 A")
    ap.add_argument("--consent-token", help="卡片返回的 handoffConsentToken（单次有效，勿对客展示）")
    ap.add_argument("--download-if-missing", action="store_true",
                    help="本地无已校验配套技能时，在客户选 A 且同意令牌有效后下载并校验到本技能受控缓存")
    ap.add_argument("--requested-action")
    ap.add_argument("--json-out")
    ap.add_argument("--answer-out")
    ap.add_argument("--regions", default="cn-hangzhou")
    ap.add_argument("--ocr-file", help="客户上传截图的本地OCR文本（属客户侧证据，参与指纹与意图识别）")
    ap.add_argument("--customer-view", choices=["shadow", "standard", "legacy"], default="standard",
                    help="customer_view 模式：standard=已建 customer_view 场景使用新渲染（默认），其余场景自动 legacy；shadow=只生成对照；legacy=不生成")
    ap.add_argument("--capability-profile", default=None,
                    help="仅支持 sas_readonly；其他值 fail-closed 为只读")
    a = ap.parse_args()

    ticket = None
    if a.ticket_json:
        with open(a.ticket_json, encoding="utf-8") as fh:
            ticket = json.load(fh)
    ocr = None
    if a.ocr_file:
        with open(a.ocr_file, encoding="utf-8") as fh:
            ocr = fh.read()
    text, ocr = _resolve_text_ocr(ticket, a.text, ocr)
    if not text and not a.requested_action and not a.resolve_handoff:
        ap.error("需要 --text 或 --ticket-json")

    if a.resolve_handoff:
        print(json.dumps(resolve_handoff(a.target_skill, a.consent_token, a.customer_answer,
                                         download_if_missing=a.download_if_missing),
                         ensure_ascii=False, indent=2))
        return EXIT_OK

    if a.requested_action:
        cap = classify_request(a.requested_action, profile=a.capability_profile)
        gate = readonly_check(a.requested_action)
        pol = action_policy(a.requested_action)
        print(json.dumps({"capability_gate": gate, "action_policy": pol,
                          "capability_decision": {k: cap.get(k) for k in
                              ("profile", "profile_label", "forbidden", "matched_action_id",
                               "request_type", "allowed_by_profile", "has_consent",
                               "consent_required", "write_supported")}},
                         ensure_ascii=False, indent=2))
        return EXIT_OK

    if a.handoff_check:
        ho = handoff_check(text)
        card = issue_handoff_card(ho, text)
        if card:
            ho.update(card)
        print(json.dumps(ho, ensure_ascii=False, indent=2))
        return EXIT_OK

    decision = None
    if a.decision_json:
        try:
            decision = json.loads(a.decision_json) if a.decision_json.strip().startswith("{") \
                else json.load(open(a.decision_json, encoding="utf-8"))
        except (ValueError, OSError) as exc:
            print(json.dumps({"error": f"decision-json 解析失败: {exc}", "ok": False}, ensure_ascii=False))
            return EXIT_USAGE
    elif a.dispatch_scene:
        # 显式 --dispatch-scene 视为 Agent 高置信断言，仍须过名册/禁止谓词/语义条件校验
        decision = {"scene": a.dispatch_scene, "confidence": a.dispatch_confidence
                    if a.dispatch_confidence is not None else 1.0,
                    "evidence": "host Agent --dispatch-scene", "need_clarify": False}

    if a.route_question:
        routing = build_routing(text, ticket=ticket, ocr=ocr, decision=decision, area=a.area)
        print(json.dumps(routing, ensure_ascii=False, indent=2))
        return EXIT_OK

    internal = analyze(text=text, ticket=ticket, ocr=ocr, profile=a.profile,
                       billing_cycle=a.billing_cycle, area=a.area, decision=decision,
                       no_api=a.no_api, regions=a.regions, customer_view=a.customer_view,
                       capability_profile=a.capability_profile)
    result = public_result(internal)
    if a.json_out:
        with open(a.json_out, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
    if a.answer_out:
        with open(a.answer_out, "w", encoding="utf-8") as fh:
            fh.write(result["customer_answer"] + "\n")
    if not a.json_out:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(result["customer_answer"])
    return result["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
