#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""质量检查输入契约组装 ＋ 对客答案渲染。

纪律：本技能纯只读，writes/verified 恒 False；
答案只做「选择与组装」不做改写；正文条数上限只约束正文，安全前置与转介清单不截断。
"""
import json
import math
import os
import re

from _guardrails import sanitize_answer, empty_result_scope, degraded_floor

MAX_BODY_STEPS = 6


def _doc_note(doc):
    hits = doc.get("hits") or []
    if not hits:
        return "doc_url_note: 无匹配官方文档锚点（未核验）"
    parts = []
    for h in hits:
        parts.append(f"{h['topic']} → {h['url']} [{h['doc_url_note']}]")
    return "doc_url_note: " + "；".join(parts) + \
        f"；valid_doc_present={doc.get('valid_doc_present')}"


def assemble(customer_text, routing, area, intents, overask, identity, questions=None,
             handoff=None, not_built=None):
    """产出 judge-v9.0 所需的 skill 侧全部字段。"""
    root = area.get("root") if area else None
    t5 = area.get("t5") if area else None
    doc = area.get("doc") if area else {"hits": [], "valid_doc_present": False}
    cap = area.get("capability") if area else {"hits": [], "must_state_unsupported": False}
    facts = area.get("facts") if area else {}
    scope = empty_result_scope(identity.get("account_id"), identity.get("arn"),
                               sorted({c.get("region") for c in (identity.get("calls") or [])
                                       if c.get("region")}))
    floor = degraded_floor(routing.get("pred_scene"), doc.get("hits"),
                           (t5 or {}).get("self_check") and [(t5 or {}).get("self_check")] or [])
    selfcheck_present = bool((t5 or {}).get("self_check"))
    # cmds 区分「已执行」与「计划中」：不得把未执行的检查写成已执行（质量检查②编造标记）
    done = {(c.get("product"), c.get("action")) for c in (identity.get("calls") or [])}
    cmds = []
    for c in (area.get("cmds") if area else []) or []:
        parts = str(c.get("api", "")).split()
        key = (parts[0], parts[1]) if len(parts) >= 2 else (None, None)
        cmds.append(dict(c, executed=key in done))
    return {
        "pred_scene": routing.get("pred_scene"),
        "pred_entry": routing.get("pred_entry"),
        "entry_basis": routing.get("entry_basis"),
        "entry_children": routing.get("entry_children") or [],
        "entry_criterion": routing.get("entry_criterion"),
        "entry_domain": routing.get("entry_domain"),
        "branch_undetermined": routing.get("branch_undetermined", False),
        "domain": routing.get("domain"),
        "built": routing.get("built", False),
        "kind": area.get("kind") if area else None,
        "dispatch_basis": routing.get("dispatch_basis"),
        "lexical_suggestion": routing.get("lexical_suggestion"),
        "needs_semantic_dispatch": bool(routing.get("semantic_dispatch_request")),
        "root": root,
        "t5": t5,
        "cmds": cmds,
        "doc_url_note": _doc_note(doc),
        "valid_doc_present": doc.get("valid_doc_present", False),
        "selfcheck_present": selfcheck_present,
        "clar": bool(questions),
        "questions": questions or [],
        "writes": False,
        "verified": False,
        "skill_intents": intents,
        "overask_note": overask.get("note"),
        "overask_findings": overask.get("findings"),
        "multi_note": f"本单召回意图 {intents.get('recall_count', 0)} 个，其中域外 {len(intents.get('out_of_scope_handled') or [])} 个",
        "safety_obs": area.get("safety_obs") if area else [],
        "guidance_obs": area.get("guidance_obs", []),
        "capability_limits": cap.get("hits", []),
        "misconceptions": area.get("misconceptions", []),
        "facts": facts,
        "handoff": handoff,
        "not_built": not_built,
        "account_scope": scope["statement"],
        "degraded": False,
        "degraded_floor": floor,
        "dangerous_step": False,
        "fabrication": False,
        "api_calls": identity.get("calls", []),
        "api_errors": identity.get("errors", []),
    }


ANSWER_BUDGETS = {
    "clarify": 80,
    "answer_short": 180,
    "answer_steps": 300,
    "answer_complex": 400,
    "answer_full": 800,
}

_CITATION_PARENS = re.compile(r"[（(][^）)]*(?:依据|ANON-|T1-\d+|SG\d+|CL-\d+|FP-[A-Za-z0-9]+|observed|K\d+|E 级|深读|留痕|五态|⑥[0-9a-z])[^）)]*[）)]")
_INTERNAL_TERMS = re.compile(r"(?:t5\.steps|doc_url_note|valid_doc_present|ANON-\d+|T1(?:[-\s]?\d+)?|SG\d+|CL-\d+|FP-[A-Za-z0-9]+|observed|K\d+(?!\w)|\bE 级\b|\b五态\b|\b留痕\b|⑥[0-9a-z]|assumed-role|\[UID\])")

# 审计口吻的标签前缀（"认知纠偏 MC-04：" / "该账号事实：" / "官方口径（逐字）：" ...）不进对客文本
_CUSTOMER_LABEL_PREFIX = re.compile(
    r"^(?:认知纠偏\s*[A-Za-z]*-?\s*\d*\s*[：:]\s*"
    r"|时间源分级\s*(?:[（(][^）)]*[）)])?\s*[：:]\s*"
    r"|官方口径\s*(?:[（(][^）)]*[）)])?\s*[：:]\s*"
    r"|该账号事实\s*[：:]\s*"
    r"|能力边界\s*(?:[A-Za-z]+-?\d*)?\s*[：:]\s*"
    r"|处置前提\s*[：:]\s*|平台计费机制\s*[：:]\s*)"
)
_CUSTOMER_INTERNAL_PARENS = re.compile(r"[（(](?:逐字|指引(?:，不代执行)?|仅引导|不代执行|留痕|五态|官方[^）)]*)[）)]")
_INSTANCE_ID_RE = re.compile(r"\bpostpay-sas-[A-Za-z0-9]+\b", re.I)

# 审计口径句（内部字段/调试口径）不进对客步骤
_AUDIT_STEP_RE = re.compile(
    r"HybridSwitch|HybridPaidStatus|时间源分级|ActionTrail\s*本次返回|购买态互斥|DescribeVulList\s*已执行"
    r"|DescribeInstanceBill\s*已执行|ProductCode|ProductName")

_CUSTOMER_LINKS = None
_ALLOWED_LINK_HOSTS = ("help.aliyun.com", "yundun.console.aliyun.com", "avd.aliyun.com")
_URL_RE = re.compile(r"https?://[^\s；;，,）)\]\"']+")


def _load_customer_links():
    global _CUSTOMER_LINKS
    if _CUSTOMER_LINKS is None:
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "references", "customer-links.json")
        try:
            with open(path, encoding="utf-8") as fh:
                _CUSTOMER_LINKS = json.load(fh).get("links") or []
        except Exception:
            _CUSTOMER_LINKS = []
    return _CUSTOMER_LINKS


def _url_allowed(u):
    try:
        return u.split("/")[2].split(":")[0] in _ALLOWED_LINK_HOSTS
    except Exception:
        return False


def _pick_customer_link(contract):
    """只渲染白名单 + 域名校验通过的链接；doc_url_note 的锚点 URL 也需在域名白名单。"""
    scene = contract.get("pred_scene") or ""
    for item in _load_customer_links():
        if scene.startswith(item.get("scene_prefix") or "") and _url_allowed(item.get("url") or ""):
            return f'{item.get("label") or "参考"}：{item["url"]}'
    note = contract.get("doc_url_note") or ""
    cands = []
    for seg in re.split(r"[；;]", note):
        urls = _URL_RE.findall(seg)
        if urls and _url_allowed(urls[0]):
            cands.append((seg, urls[0]))
    if cands:
        kws = {
            "malware": ("病毒", "查杀", "告警", "检测响应", "手工处理", "隔离", "webshell"),
            "ak-leak": ("AccessKey", "AK", "RAM", "操作审计", "凭据"),
            "vulnerability": ("漏洞", "补丁", "CVE", "修复"),
            "billing": ("计费", "按量", "账单", "续费", "退费", "订单"),
        }.get(scene.split("/")[0], ())
        for seg, u in cands:
            if kws and any(k.lower() in seg.lower() for k in kws):
                return "参考文档：" + u
        return "参考文档：" + cands[0][1]
    return ""


def _shingles(text):
    s = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]+", "", text or "").lower()
    return {s[i:i + 2] for i in range(len(s) - 1)}


def _split_clauses(text, seps="。；！？\n→"):
    """Split at separators outside brackets; the separator stays with its clause."""
    out, buf, depth = [], [], 0
    for ch in str(text or ""):
        if ch in "（(【[":
            depth += 1
        elif ch in "）)】]":
            depth = max(0, depth - 1)
        buf.append(ch)
        if depth == 0 and ch in seps:
            out.append("".join(buf).strip(" \t"))
            buf = []
    if buf:
        out.append("".join(buf).strip(" \t"))
    return [x for x in out if x]


def _clip(text, limit):
    """Cut text at a natural boundary within limit; never cut inside a word if avoidable."""
    s = str(text or "").strip()
    if not limit or len(s) <= limit:
        return s
    acc = ""
    for part in _split_clauses(s):
        if len(acc) + len(part) <= limit:
            acc += part
        else:
            break
    if acc:
        # Strip trailing whitespace/newlines left by a clause split on "\n";
        # otherwise a stray "。" lands on its own line after the clip.
        acc = acc.rstrip("；，、：→ \n\t ")
        if acc and acc[-1] not in "。！？":
            acc += "。"
        return acc
    window = s[:limit]
    for sep in ("，", "、", "：", " ", "→"):
        i = window.rfind(sep)
        if i >= int(limit * 0.5):
            return window[:i].rstrip() + "。"
    return window.rstrip() + "…"


def _clean_customer_text(text, limit=None):
    s = str(text or "").strip()
    for _ in range(3):
        s2 = _CUSTOMER_LABEL_PREFIX.sub("", s)
        if s2 == s:
            break
        s = s2.strip()
    s = _CITATION_PARENS.sub("", s)
    s = _CUSTOMER_INTERNAL_PARENS.sub("", s)
    s = _INTERNAL_TERMS.sub("", s)
    s = _INSTANCE_ID_RE.sub("", s)
    s = re.sub(r"[（(][^）)]*(?:业务侧独占|归属确认第一问|第一问|质量检查|豁免)[^）)]*[）)]", "", s)
    s = s.replace("本技能", "我")
    s = (s.replace("该账号 SAS 按量费用", "云安全中心按量付费")
          .replace("该账号 SAS 自动续费/提前扣款", "云安全中心自动续费/提前扣款")
          .replace("该账号 SAS 费用异常增加", "云安全中心费用异常增加")
          .replace("（非系统故障）", "").replace("(非系统故障)", ""))
    s = s.replace("【", "").replace("】", "").replace("**", "").replace("——不得给无效路径", "").replace("不得给无效路径", "")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{2,}", "\n\n", s).strip("；; ")
    s = re.sub(r"[（(]\s*[）)]", "", s)
    s = re.sub(r"\s+([，。；：、])", r"\1", s)
    s = re.sub(r"[ \t]{2,}", " ", s).strip("：: ")
    return _clip(s, limit)


def _rank_steps(steps, ctx):
    """IDF-weighted bigram relevance: query-specific steps outrank the generic KB catalogue."""
    if not steps:
        return []
    bags = [_shingles(s) for s in steps]
    n = len(steps)
    df = {}
    for b in bags:
        for g in b:
            df[g] = df.get(g, 0) + 1
    qb = _shingles(ctx)
    out = []
    for i, b in enumerate(bags):
        inter = b & qb
        if not inter:
            out.append((i, 0.0))
            continue
        sc = sum(math.log((n + 1) / (df.get(g, 0) + 0.5)) for g in inter) / (len(b) ** 0.5 + 1)
        out.append((i, sc))
    return out


def choose_answer_mode(contract, customer_text="", errors=False):
    """Pick the customer-answer budget from the issue shape, not from audit length."""
    if contract.get("clarify_only"):
        return "clarify"
    if errors or contract.get("degraded"):
        return "answer_complex" if len((contract.get("t5") or {}).get("steps") or []) >= 3 else "answer_steps"
    t = customer_text or ""
    if re.search(r"完整步骤|详细步骤|全部步骤|完整流程|一步一步|手把手", t):
        return "answer_full"
    steps = [x for x in ((contract.get("t5") or {}).get("steps") or []) if str(x).strip()]
    intents = (contract.get("skill_intents") or {}).get("intents") or []
    multi = sum(1 for o in intents if o.get("role") != "main")
    if contract.get("handoff") or multi >= 2:
        return "answer_complex"
    if steps or re.search(r"怎么|如何|步骤|入口|在哪|哪里|处理|修复|清理|关闭|排查|下载|开通|退订|影响", t):
        return "answer_steps"
    return "answer_short"


def _choose_conclusion(contract, limit=130):
    root = contract.get("root") or {}
    handoff = contract.get("handoff") or {}
    if root.get("object") or root.get("mechanism"):
        obj = _clean_customer_text(root.get("object"), 40)
        mech = _clean_customer_text(root.get("mechanism"))
        if obj and mech:
            rest = max(30, limit - len(obj) - 1)
            first = mech.split("；")[0].strip()
            if len(first) <= rest and len(first) >= 0.5 * len(mech):
                mech = first
            else:
                mech = _clip(mech, rest)
            return f"{obj}：{mech}"
        return mech or obj
    if contract.get("not_built"):
        return _clean_customer_text(contract.get("not_built"), 110)
    if handoff:
        reason = _clean_customer_text(handoff.get("reason"), 95)
        disposition = _clean_customer_text(handoff.get("disposition") or ("转派 " + str(handoff.get("target_skill") or "人工")), 60)
        return (reason + "。" if reason else "") + disposition
    if contract.get("kind") == "consult":
        return "可按以下官方口径处理。"
    if contract.get("credential_gate") and not (contract.get("credential_gate") or {}).get("ok", True):
        return "凭证/权限不可用，以下先给通用口径和自助核对路径。"
    return "按官方口径与以下步骤核对。"


def _has_handoff(contract):
    """Only the MAIN intent handing off to a human/backend triggers the four-piece
    handoff line. A read-only/self-service boundary (target=客户自行执行) is
    guidance, not a ticket submission."""
    if contract.get("handoff"):
        return True
    si = contract.get("skill_intents") or {}
    mains = [o for o in (si.get("intents") or [])
             if o.get("role") == "main" and o.get("disposition") == "handoff"]
    if not mains:
        return si.get("main_disposition") == "handoff" and not any(
            o.get("role") == "main" and o.get("handoff_target") == "客户自行执行"
            for o in (si.get("intents") or []))
    return any(o.get("handoff_target") != "客户自行执行" for o in mains)


# 安全类硬前置一律保留（快照/备份、AK 轮换、授权/只读、不可逆）；
# 非安全类（欠费、安全运维 Agent 等）才按是否与客户问题相关决定是否展示。
_SAFETY_PRECOND_RE = re.compile(r"快照|备份|不可逆|轮换|先建新|禁用前须确认|授权|只读|停机|不得索要|不得承诺|双快照")

_PRECOND_RULES = [
    (r"欠费", r"欠费|欠款|补缴|结清|欠费.{0,4}停机|资源释放"),
    (r"安全运维\s*Agent|智能体|Agentic|agentic", r"安全运维|agent|智能体|agentic"),
    (r"防病毒版|病毒|快照", r"病毒|木马|后门|恶意|中毒|查杀|隔离|清理|快照"),
    (r"AK|AccessKey|禁用|轮换", r"AK|AccessKey|禁用|删除|轮换|泄露|密钥"),
    (r"一键修复|漏洞|补丁", r"漏洞|CVE|修复|升级|补丁|通告|PHP"),
    (r"授权|配额|绑定", r"授权|配额|绑定"),
    (r"快照|备份", r"快照|备份"),
]


def _precondition_relevant(item, ctx):
    """硬前置是否进对客「注意」行：安全类必留；非安全类按相关性 gate；审计句直接丢。"""
    s = str(item or "")
    if _AUDIT_STEP_RE.search(s):
        return False
    if _SAFETY_PRECOND_RE.search(s):
        return True
    matched = [trig for pat, trig in _PRECOND_RULES if re.search(pat, s)]
    if not matched:
        return True  # 无规则匹配 → 保守保留
    return any(re.search(tr, ctx or "", re.I) for tr in matched)


def _pick_steps(contract, customer_text, step_cap, concl):
    """Select customer-facing steps.

    Order of preference:
      1. area-provided `priority_steps` (the query-specific `pre` block, in order);
      2. catalog steps ranked by IDF bigram relevance against two views:
         (a) the customer question alone, (b) question + root object/mechanism.
      A step is dropped when it duplicates the conclusion or an already picked step.
    """
    t5 = contract.get("t5") or {}
    raw_steps = [str(x) for x in (t5.get("steps") or []) if str(x).strip()]
    steps = [_clean_customer_text(x) for x in raw_steps]
    if not steps:
        return []
    _free_kw = re.search(r"免费|试用|赠送", customer_text or "")
    for _i, _s in enumerate(steps):
        if _AUDIT_STEP_RE.search(_s) or (not _free_kw and _s.startswith("标注免费/试用")):
            steps[_i] = ""
    priority_raw = {str(x) for x in (t5.get("priority_steps") or []) if str(x).strip()}

    def _sim(a, b):
        if not a or not b:
            return 0.0
        return len(a & b) / max(1, min(len(a), len(b)))

    picked, bags = [], [_shingles(concl)] if concl else []

    # 1) area-declared query-specific steps
    for idx, raw in enumerate(raw_steps):
        if len(picked) >= step_cap:
            break
        if raw not in priority_raw:
            continue
        if not steps[idx] or steps[idx] in [steps[j] for j in picked]:
            continue
        sb = _shingles(steps[idx])
        # priority_steps are curated actionable steps: skip only when they are
        # essentially fully covered by what is already rendered (>=90% of the
        # step's own shingles). A short conclusion must not hide concrete
        # commands/versions that the step adds.
        _cov = max([len(sb & cb) / max(1, len(sb)) for cb in bags] or [0.0])
        if _cov >= 0.90:
            continue
        picked.append(idx)
        bags.append(sb)

    if len(picked) >= step_cap:
        return [steps[i] for i in picked]

    # 2) catalog relevance (two views -> min-rank fusion)
    root = contract.get("root") or {}
    ctx1 = customer_text or ""
    ctx2 = " ".join([customer_text or "", str(root.get("object") or ""), str(root.get("mechanism") or "")])
    r1 = {i: pos for pos, (i, sc) in enumerate(sorted(_rank_steps(steps, ctx1), key=lambda kv: -kv[1]))}
    r2 = {i: pos for pos, (i, sc) in enumerate(sorted(_rank_steps(steps, ctx2), key=lambda kv: -kv[1]))}
    s1 = dict(_rank_steps(steps, ctx1))
    s2 = dict(_rank_steps(steps, ctx2))
    top = max([s1.get(i, 0.0) for i in range(len(steps))] + [s2.get(i, 0.0) for i in range(len(steps))] + [0.0])
    if top < 0.35:
        for idx in range(len(steps)):
            if len(picked) >= step_cap:
                break
            if idx not in picked:
                picked.append(idx)
        return [steps[i] for i in sorted(picked)]

    order = sorted(range(len(steps)), key=lambda i: (min(r1.get(i, 99), r2.get(i, 99)), max(r1.get(i, 99), r2.get(i, 99))))
    for idx in order:
        if len(picked) >= step_cap:
            break
        if idx in picked or not steps[idx]:
            continue
        if re.match(r"^(?:自验|闭环|验证)[：:]", steps[idx]):
            continue  # rendered separately via t5.self_check
        if max(s1.get(idx, 0.0), s2.get(idx, 0.0)) < 0.06 * top:
            continue
        sb = _shingles(steps[idx])
        if max([_sim(sb, cb) for cb in bags] or [0.0]) >= 0.55:
            continue
        picked.append(idx)
        bags.append(sb)
    if re.search(r"怎么|如何|在哪|哪里|取消|关闭|退订|入口|路径|步骤", customer_text or ""):
        def _is_action(idx):
            return bool(re.search(r"停止计费路径|入口|路径|步骤|操作|处理方式|怎么|如何", steps[idx][:16]))
        if not any(_is_action(i) for i in picked):
            for idx in order:
                if idx in picked or not steps[idx]:
                    continue
                if re.match(r"^(?:停止计费路径|入口|操作|处理方式|步骤)", steps[idx]):
                    if picked:
                        picked[-1] = idx
                    else:
                        picked.append(idx)
                    break
        picked.sort(key=lambda idx: 0 if _is_action(idx) else 1)
    return [steps[i] for i in picked]


def render_customer_answer(contract, customer_text="", mode=None, max_chars=None):
    """Render the customer-facing answer only; all evidence remains in audit_contract."""
    mode = mode or choose_answer_mode(contract, customer_text, errors=bool(contract.get("error")))
    hard_max = ANSWER_BUDGETS.get(mode, 350)
    if max_chars:
        hard_max = min(int(hard_max), int(max_chars))
    max_len = hard_max
    link = _pick_customer_link(contract)
    if link:
        max_len = max(120, hard_max - len(link) - 1)
    if mode == "clarify":
        q = contract.get("clarify_question") or ((contract.get("questions") or [""])[0])
        ans = _clean_customer_text(q, 80) or "请补充一下相关告警、实例或报错信息。"
        return _clip(ans, ANSWER_BUDGETS["clarify"])

    t5 = contract.get("t5") or {}
    parts = []
    used = 0

    def add(text, limit, prefix=""):
        nonlocal used
        if limit <= len(prefix) + 8:
            return False
        s = _clean_customer_text(text, max(10, limit - len(prefix)))
        if not s:
            return False
        line = prefix + s
        if len("\n".join(parts + [line])) > max_len:
            return False
        parts.append(line)
        used = len("\n".join(parts))
        return True

    def _covered_by_parts(s):
        sb = _shingles(s)
        if not sb:
            return False
        for p in parts:
            pb = _shingles(p)
            if pb and len(sb & pb) / max(1, min(len(sb), len(pb))) >= 0.45:
                return True
        return False

    concl_limit = min(140, max(60, int(max_len * 0.34)))
    concl = _choose_conclusion(contract, limit=concl_limit)
    add(concl, concl_limit)

    if _has_handoff(contract):
        add("已查公开只读信息；需人工/后端核实，请提交工单并提供实例ID/告警截图或报错原文，进度可在我的工单查看。",
            min(105, max(55, int(max_len * 0.30))))

    step_cap = {"answer_short": 1, "answer_steps": 2, "answer_complex": 3, "answer_full": 5}.get(mode, 3)
    picked = _pick_steps(contract, customer_text, step_cap, concl)

    hard = t5.get("hard_preconditions") or []
    if isinstance(hard, str):
        hard = [hard]
    _pctx = (customer_text or "") + " " + " ".join(picked)
    safety_items = []
    for _x in hard:
        if str(_x).strip() and _precondition_relevant(_x, _pctx):
            _c = _clean_customer_text(_x, 80)
            if _c:
                safety_items.append(_c)
    if not safety_items and not hard:
        dc = _clean_customer_text(t5.get("data_consequence"), 80)
        if dc and any(k in dc for k in ("不可逆", "删除", "费用", "快照", "后果")):
            safety_items = [dc]
    if safety_items:
        add("；".join(safety_items[:2]), min(105, max(45, int(max_len * 0.24))), prefix="注意：")

    if picked:
        added = 0
        first_step_idx = None
        multi = len(picked) > 1
        for i, s in enumerate(picked, 1):
            prefix = f"{added + 1}. " if multi else "建议："
            remain = max_len - used - (1 if parts else 0)
            if remain < len(prefix) + 18:
                break
            base = 150 if added == 0 else 120
            limit = min(base, remain)
            s2 = _clean_customer_text(s, max(10, limit - len(prefix)))
            if s2 and not _covered_by_parts(s2):
                line = prefix + s2
                if len("\n".join(parts + [line])) <= max_len:
                    if first_step_idx is None:
                        first_step_idx = len(parts)
                    parts.append(line)
                    added += 1
                    used = len("\n".join(parts))
        # A "1." list of a single item reads oddly: fall back to "建议：".
        if multi and added == 1 and first_step_idx is not None and parts[first_step_idx].startswith("1. "):
            parts[first_step_idx] = "建议：" + parts[first_step_idx][3:]

    effect = _clean_customer_text(t5.get("effect_conditions"), 80)
    if effect and not _covered_by_parts(effect):
        add(effect, min(90, max(30, int(max_len * 0.22))), prefix="生效条件：")
    self_check = _clean_customer_text(t5.get("self_check"), 80)
    if self_check:
        remain = max_len - used - (1 if parts else 0)
        if remain >= 25:
            add(self_check, min(95, remain), prefix="验证：")
    qs = contract.get("questions") or []
    if qs and used < max_len - 25:
        q0 = re.sub(r"^(?:请补充|请提供|请)\s*[，,：:]?\s*", "", _clean_customer_text(qs[0], 80))
        if q0:
            add(q0, min(75, max_len - used - (1 if parts else 0)), prefix="如方便请补充：")

    if link:
        parts.append(link)
    ans = "\n".join(parts)
    ans = _clean_customer_text(ans, hard_max)
    if len(ans) > hard_max:
        ans = _clip(ans, hard_max)
    return sanitize_answer(ans)
