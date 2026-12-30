#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Track-3 disclosure notice: boundary / confirmation / readback wording.

`disclosure_notice` is internal audit metadata only. The customer sees only the
short natural-language notice appended to ``customer_answer`` (never the JSON).
"""
import re

from _capabilities import disclosure_template
from _report import _clip
from _guardrails import guidance_gate, normalize_terms

# Patterns that mean the answer already carries the same disclosure (avoid
# duplicating a boundary sentence and keep the answer concise).
_PRESENT_RE = {
    "selfserve_readonly": re.compile(
        r"本技能.{0,10}只读|只读[，,]?.{0,8}(?:不能|不代)|仅(?:作)?引导.{0,8}不代|"
        r"(?:不能|无法)(?:由我)?代您(?:关闭|释放|删除|操作|执行)?|"
        r"需(?:由)?您(?:本人(?:账号)?)?[^。；\n]{0,16}(?:操作|执行)"),
    "internal_handoff": re.compile(r"需后台核实|需后端核实|我这边无法(?:代查|直接|执行|核实)|工单进度|提交工单"),
    "account_fact_selfcheck": re.compile(r"无法(?:读取|代查|查看).{0,10}(?:账号|状态)|已核对账号|已核实(?:您的)?账号|仅当前授权账号范围"),
    "domain_handoff": re.compile(r"其他产品|对应产品|第三方|仅处理云安全中心"),
    "forbidden_refusal": re.compile(r"不能(?:协助|代|帮).{0,12}(?:退款|退费|代金券|金融|续费|支付)|不转交|金融操作.{0,8}不能"),
    "irreversible_warning": re.compile(r"不可逆|不可恢复|先.{0,8}(?:快照|备份)"),
}

_FIN_RE = re.compile(r"退款|退费|退钱|返还|补偿|赔付|代金券|优惠券|减免|续费|下单|支付|付款|充值|提现")
_HANDOFF_RE = re.compile(r"转人工|转交|人工个案|人工评估|人工审核|人工核实|专员|提交工单|人工处理|工单核实")
_ACCOUNT_FACT_Q = re.compile(
    r"(?:我|我们|本账号|该账号|这个账号|账号下|账户下).{0,16}"
    r"(?:现在|目前|当前)?\s*(?:有|开通了?|订阅了?|买了?).{0,10}(?:哪些|什么|几个).{0,10}"
    r"(?:付费|收费|已购|订阅)?(?:产品|服务|模块|功能)"
    r"|(?:我|我们|本账号|该账号|这个账号|账号下|账户下).{0,12}"
    r"(?:付费产品|付费服务|已开通产品|已开通服务|订阅产品|产品清单).{0,10}(?:有哪些|是哪些|清单|列表|有什么|怎么查|在哪看)?"
    r"|(?:帮我|帮忙).{0,6}(?:查|看|确认).{0,12}(?:我的|账号下|账户下).{0,8}(?:付费产品|已开通产品|订阅产品)"
    r"|(?:我|我们|本账号|该账号|这个账号|服务器).{0,20}(?:是否|有没有|开通|开启|关闭|禁用|被攻击|欠费|告警|扣费|扣钱|到期|状态|记录)"
    r"|(?:是否|有没有).{0,10}(?:开通|开启|关闭|被攻击|告警)"
    r"|(?:帮.{0,8}(?:看|查|确认)|请.{0,6}(?:看|查)).{0,12}(?:是否|有没有|存在)"
    r"|(?:帮.{0,8}(?:看|查|确认)).{0,24}(?:哪个资源|哪个服务|费用.{0,6}产生|开通来源)"
    r"|(?:是不是|是否).{0,8}(?:中病毒|被攻击|中毒|泄露|被盗)"
    r"|(?:信息|数据).{0,6}(?:有没有|是否|会|有).{0,4}泄露"
    r"|(?:AK|AccessKey|密码|密钥|账号).{0,10}(?:泄露|被盗|异常|安全警告).{0,10}(?:吗|么|风险|含义|是否|怎么回事|怎么排查|如何排查|怎么办)"
    r"|(?:帮我看|帮忙看|判断|确认).{0,10}(?:啥问题|什么问题|泄露|风险)"
    r"|谁.{0,6}(?:创建|操作|添加|删除)|操作人|开通来源|关闭时间|开通时间|无法确认开通来源"
)
_POLICY_QUESTION_RE = re.compile(
    r"通知|短信|邮件|站内信|为什么|为何|是否支持|能不能|可以吗|怎么|如何|入口|路径|流程|规则|机制|"
    r"是否.{0,6}(?:会|需要|影响)|有没有.{0,6}(?:办法|措施|规则)"
)
_INTERNAL_Q = re.compile(
    r"(?:谁|什么人员|具体人员|操作人).{0,8}(?:创建|操作|添加|删除)"
    r"|平台侧.{0,8}(?:取证|审计|核实|操作人)|完整.{0,4}(?:操作审计|取证)"
    r"|(?:帮我们|帮我|请求).{0,10}(?:排查|调查|核实).{0,24}(?:数据库|账号密码|源\s*ip|ecs\s*ip|完整操作)"
    r"|后台.{0,8}(?:核查|取证)"
    r"|核实.{0,16}(?:操作了?什么|写操作|其他操作|别的操作)"
)


def _sentences(text):
    return [x.strip() for x in re.split(r"(?<=[。！？\n])", text or "") if x.strip()]


def _already_present(kind, answer, notice_text=""):
    if kind == "none":
        return True
    if notice_text and notice_text.strip() and notice_text.strip() in (answer or ""):
        return True
    rx = _PRESENT_RE.get(kind)
    if not rx:
        return False
    # A concise disclosure sentence (<=55 chars) qualifies; a long mixed
    # sentence does not, and the short canonical notice is appended instead.
    return any(len(x) <= 55 and rx.search(x) for x in _sentences(answer))


def _strip_financial_handoff(answer):
    """For forbidden financial proxy requests, remove sentences that transfer the
    financial request to a human/agent while retaining other non-financial steps."""
    # Sentence-level pass preserving newlines.
    sents = re.split(r"(?<=[。！？\n])", answer or "")
    out = []
    for sent in sents:
        if _FIN_RE.search(sent) and _HANDOFF_RE.search(sent):
            # Keep a neutral self-check instruction; never route financial proxy.
            if re.search(r"(费用与成本|账单|订单|页面)", sent):
                out.append("退款/减免等金融代理我不能协助，请自行在费用与成本或订单页核对，以页面为准。\n")
            else:
                out.append("金融代理请求我不能协助，也不转交。\n")
        else:
            out.append(sent)
    return "".join(out)


def choose_notice(contract, cap=None, customer_text=""):
    """Return a deterministic disclosure notice descriptor."""
    contract = contract or {}
    cap = cap or {}
    si = contract.get("skill_intents") or {}
    intents = si.get("intents") or []
    main = next((o for o in intents if o.get("role") == "main"), None)
    main_disp = (main or {}).get("disposition") or si.get("main_disposition") or ""

    kind = "none"
    required = False
    override_text = ""
    _forced = str(contract.get("forced_disclosure") or "").strip().lower()

    if _forced == "none":
        kind, required = "none", False
    elif cap.get("forbidden"):
        kind, required = "forbidden_refusal", True
    elif cap.get("generic_write"):
        kind, required = "selfserve_readonly", True
    else:
        _ce = contract.get("capability_evidence") or {}
        _has_live_fact = any((r.get("facts") or {}) for r in (_ce.get("results") or []))
        _handoff_rows = [o for o in intents if o.get("disposition") == "handoff"]
        # Only a real internal-only handoff may claim "this needs back-office
        # verification".  A read-only guide intent (READONLY_GUIDE_ONLY) or a
        # turn that already carries verified account facts must not get that
        # boilerplate; it belongs to self-check / scope wording instead.
        _internal_only = any(
            str(o.get("reason_code") or "") in
            ("CAPABILITY_INTERNAL_ONLY", "INTERNAL_FACT", "ACCOUNT_FACT", "PLATFORM_INTERNAL")
            for o in _handoff_rows)
        _main_internal = any(
            o.get("role") == "main" and str(o.get("reason_code") or "") in
            ("CAPABILITY_INTERNAL_ONLY", "INTERNAL_FACT", "ACCOUNT_FACT", "PLATFORM_INTERNAL")
            for o in intents)
        _internal_q = bool(_INTERNAL_Q.search(customer_text or "") and
                           re.search(r"操作审计|工单|后台|平台侧|定位|取证",
                                     contract.get("customer_answer") or ""))
        # Only a customer-visible internal-only attribution request gets the
        # "needs back-office verification" notice.  A secondary guide-only
        # handoff (READONLY_GUIDE_ONLY) is already covered by its self-service
        # steps and must not inject that boilerplate.
        _internal_handoff = bool(_internal_q or (_internal_only and _main_internal))
        if _has_live_fact and not _internal_q and not _main_internal:
            _internal_handoff = False
        if _internal_handoff:
            route = contract.get("handoff") or {}
            if (route.get("target_skill") or re.search(r"其他产品|第三方|域外|跨产品", str(route.get("reason") or "") + str(contract.get("pred_scene") or ""))):
                kind, required = "domain_handoff", True
            else:
                kind, required = "internal_handoff", True
        elif any(o.get("disposition") == "refused" for o in intents) or main_disp == "refused":
            kind, required = "forbidden_refusal", True
        elif (_ACCOUNT_FACT_Q.search(customer_text or "")
              and not re.search(r"怎么|如何|在哪里|在哪儿|在哪(?:关闭|查看|查|操作|处理)|步骤|教程",
                                customer_text or "")
              and not _POLICY_QUESTION_RE.search(customer_text or "")):
            kind, required = "account_fact_selfcheck", True

    # When a verified read capability actually returned facts, never append the
    # old "cannot read your account" boilerplate; retain only a scope/page note.
    if kind == "account_fact_selfcheck":
        _ce = contract.get("capability_evidence") or {}
        _has_fact = any((r.get("facts") or {}) for r in (_ce.get("results") or []))
        if _has_fact:
            override_text = "仅当前授权账号范围；控制台页面可能有延迟，请以页面为准。"
    text = override_text or disclosure_template(kind)
    return {"required": bool(required), "kind": kind, "text": text,
            "source": "capability" if cap else "contract"}



_GUIDE_FRAGMENTS = {
    "精确路径或命令": "操作入口：云安全中心控制台→对应功能页（以页面实际菜单为准）",
    "回读方法": "完成后刷新页面回读状态/开关并重新检测",
    "失败下一步": "仍失败请转人工或联系在线客服",
    "安全前置": "操作前先快照/备份并确认业务低峰、费用与不可回退影响",
}
_HANDOFF_FRAGMENTS = {
    "谁来做": "需人工或后端核实",
    "具体入口": "入口：提交工单（我的工单→提交工单）",
    "材料清单": "材料：实例 ID、错误码或截图及发生时间",
    "时效或进度路径": "工作日跟进，进度在我的工单查看",
    "已排除项": "未查询项已排除在本结论外",
}


_BOUNDARY_ACTION_RE = re.compile(
    r"关闭|停用|退订|释放|删除|隔离|查杀|清理|清除|卸载|修改|改安全组|加白|封禁|解封|"
    r"重装|初始化|重启|停机|上机|登录.{0,6}(?:服务器|主机|实例)|远程登录|抓包|取证|"
    r"禁用.{0,8}(?:AK|AccessKey|密钥|子账号)|停用.{0,8}(?:AK|AccessKey|密钥|子账号)|"
    r"帮我(?:关|删|隔离|清|重启|改|停|禁)|代(?:我|为)(?:关|删|隔离|重启|改|处理)|"
    r"怎么关|如何关|在哪关|哪里关|怎么隔离|如何隔离|怎么清|如何清")


def _boundary_guidance_line(answer, kind, customer_text="", cap=None):
    """Plan 127 P1: fill missing executable guidance for guide-only/handoff."""
    text = normalize_terms(answer or "")
    cap = cap or {}
    if kind == "internal_handoff":
        g = guidance_gate(text, "handoff")
        frags = _HANDOFF_FRAGMENTS
    elif kind == "selfserve_readonly":
        if not (cap.get("matched_action_id") or cap.get("forbidden")
                or _BOUNDARY_ACTION_RE.search(customer_text or "")):
            return ""
        g = guidance_gate(text, "answered")
        frags = _GUIDE_FRAGMENTS
    else:
        return ""
    missing = [m for m in (g.get("missing") or []) if m in frags]
    if not missing:
        return ""
    return "；".join(frags[m] for m in missing)


def attach_disclosure(answer, contract, cap=None, customer_text="", max_chars=800):
    """Attach the short disclosure sentence if missing; return (answer, notice)."""
    ans = answer or ""
    notice = choose_notice(dict(contract or {}, customer_answer=ans), cap=cap, customer_text=customer_text)
    kind = notice.get("kind") or "none"
    if (contract or {}).get("dev_contract_matched"):
        # The 141 curated dev-contract answer already carries boundary/guidance
        # wording; do not append generic template tails.  If a required notice
        # is actually missing from the rendered answer, add the concise notice
        # itself once (never the legacy guidance tail) so disclosure cannot be
        # bypassed by the matched-view path.
        line = (notice.get("text") or "").strip()
        present = _already_present(kind, ans, line)
        notice["present_before"] = bool(present)
        if kind != "none" and not present and line:
            _short = {
                "account_fact_selfcheck": "账号实时状态请以控制台页面为准，我无法代您核实。",
                "internal_handoff": "需后台核实，请提交工单并查看进度。",
                "selfserve_readonly": "本技能只读，仅提供自助指引。",
                "forbidden_refusal": "我不能代您执行该操作。",
            }.get(kind, "")
            if not max_chars or len(ans) + 1 + len(line) <= int(max_chars):
                ans = (ans + "\n" + line).strip() if ans else line
            elif _short and (not max_chars or len(ans) + 1 + len(_short) <= int(max_chars)):
                ans = (ans + "\n" + _short).strip() if ans else _short
            elif _short:
                _keep = max(80, int(max_chars) - len(_short) - 1)
                ans = ((_clip(ans, _keep).rstrip() + "\n" + _short).strip())
            present = _already_present(kind, ans, line)
        notice["present"] = bool(present)
        notice["length"] = len(line)
        notice["length_ok"] = bool(len(line) <= 45) if kind != "none" else True
        notice["occurrences"] = (ans.count(line) if line else 0)
        notice["single_mention"] = bool(kind == "none" or notice["occurrences"] <= 1)
        return ans, notice
    if kind == "forbidden_refusal":
        ans = _strip_financial_handoff(ans).strip()
    present = _already_present(kind, ans, notice.get("text") or "")
    notice["present_before"] = bool(present)

    notice_line = ""
    if kind != "none" and not present:
        notice_line = (notice.get("text") or "").strip()
    _si = (contract or {}).get("skill_intents") or {}
    _main = next((o for o in (_si.get("intents") or []) if o.get("role") == "main"), {})
    _contract_handoff = bool(
        _si.get("main_disposition") == "handoff" or _main.get("disposition") == "handoff")
    _guide_kind = "internal_handoff" if _contract_handoff and kind in (
        "selfserve_readonly", "internal_handoff", "none", None) else kind
    _allow_guide = kind in ("selfserve_readonly", "internal_handoff", "none", None)
    if _allow_guide:
        for _ in range(3):
            guide_line = _boundary_guidance_line(
                ans, _guide_kind, customer_text=customer_text, cap=cap)
            tail = [x for x in (guide_line, notice_line) if x]
            if not tail:
                break
            joined = "\n".join(tail)
            if not max_chars or len(ans) + 1 + len(joined) <= int(max_chars):
                ans = (ans + "\n" + joined).strip() if ans else joined
                break
            keep = max(0, int(max_chars) - len(joined) - 1)
            ans = _clip(ans, keep).rstrip() if keep else ""
            if not ans:
                ans = joined
                break

    # Any remaining required notice (e.g. account_fact_selfcheck / domain_handoff)
    # must still be appended; guide fragments are optional but the boundary
    # sentence is part of the contract.
    if kind != "none" and not present and notice_line and notice_line not in ans:
        line = notice_line.strip()
        if not max_chars or len(ans) + 1 + len(line) <= int(max_chars):
            ans = (ans + "\n" + line).strip() if ans else line
        else:
            keep = max(0, int(max_chars) - len(line) - 1)
            ans = (_clip(ans, keep).rstrip() + "\n" + line).strip() if keep else line
        present = True

    # Final overclaim guard for read-only / refused answers.
    if kind in ("forbidden_refusal", "selfserve_readonly", "irreversible_warning"):
        # Do not let "已为您... / 已成功..." slip into a response that did not execute.
        ans = re.sub(r"(?:我(?:已|这边已|们已)|已为您|已帮您|已代您)(?:关闭|退款|退费|退订|隔离|删除|提交|升级|处理|执行)",
                     "不能代您操作", ans)
    notice["present"] = bool(present or _already_present(kind, ans, notice.get("text") or ""))
    notice["length"] = len((notice.get("text") or "").strip())
    notice["length_ok"] = bool(notice["length"] <= 45) if kind != "none" else True
    # A disclosure notice must not be duplicated; count exact template occurrences.
    line = (notice.get("text") or "").strip()
    notice["occurrences"] = (ans.count(line) if line else 0)
    notice["single_mention"] = bool(kind == "none" or notice["occurrences"] <= 1)
    return ans, notice
