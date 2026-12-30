#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""路由：先判配套已发布技能归属 → 7域收敛 → 子场景 → triage 兜底（不得直接拒答）。

只匹配客户陈述，不匹配支持人员动作/根因文本（避免全域过匹配）。
tie-break：最小场景优先（更specific者胜），与 OSS router 先例同语义。
"""
import json
import math
import os
import re
from collections import Counter

from _doc_leg import ownership, REF

# 词表正本在 references/routing-table.json（声明式数据不下沉到代码常量）
with open(os.path.join(REF, "routing-table.json"), encoding="utf-8") as _fh:
    _RT = json.load(_fh)
DOMAINS = _RT["domains"]
SUBSCENES = _RT["subscenes"]
SUBSCENE_DOMAIN = _RT["subscene_domain"]
CROSS_DOMAIN_NS = set(_RT.get("cross_domain_namespaces", []))
NS_ALIASES = _RT.get("namespace_aliases", {})
ENTRIES = _RT.get("entries", {})
DISC = _RT.get("billing_entry_discriminator", {})
# 细子场景 → 粗入口（C 方案：入口是派发目标，子场景降为入口内分支）
FINE_TO_ENTRY = {}
for _e, _v in ENTRIES.items():
    for _c in _v.get("children", []):
        FINE_TO_ENTRY[_c] = _e
BUILT = set(_RT["built"])
DEICTIC = re.compile(_RT["deictic_pattern"])
OBJECT_NOUN = _RT["object_nouns"]


# 当前轮“强领域信号”：用于多轮 sticky 场景的切换守卫。
# 只有当前轮出现强信号，才允许覆盖上一轮已确认场景；否则保持 sticky，首问仅作兜底。
STRONG_DOMAIN_RE = {
    "billing": re.compile(r"费用|扣费|扣款|扣钱|账单|计费|收费|续费|续订|欠费|退款|退费|自动续费|资源续订|按量付费|后付费|多少钱|价格|付费(?:产品|服务)|已开通(?:产品|服务)|订阅(?:产品|服务)|哪些付费|付费产品清单", re.I),
    "vulnerability": re.compile(r"漏洞|cve|补丁|php|java|组件|通告|公告|受影响|php2shell", re.I),
    "ak-leak": re.compile(r"\bak\b|access\s*key|子账号|ram|sts|操作审计|盗刷|泄露|凭据|appkey", re.I),
    "malware": re.compile(r"病毒|木马|查杀|隔离|恶意|webshell|后门|中毒|扫描任务|文件归属|植入", re.I),
    "threat": re.compile(r"异常登录|暴破|暴力破解|挖矿|勒索|篡改|防篡改|误报|假阳性|加白|白名单|地域视图|资产标识", re.I),
    "alert-handling": re.compile(r"误报|假阳性|加白|白名单|处置后果|可逆|影响范围|地域视图|资产标识", re.I),
    "access": re.compile(r"授权数|配额|授权绑定|客户端离线|agent离线|不在线|安装.{0,4}agent|卸载.{0,4}agent", re.I),
    "dataprotect": re.compile(r"防勒索.{0,6}(容量|策略|备份)|日志分析|日志投递|日志存储|安全报告|快照恢复|备份策略|云备份", re.I),
    "compliance": re.compile(r"等保|合规|基线|检查项|资质", re.I),
}

# 账号事实类问题：当前轮本身已是完整的新问题，不能被上一轮的 malware/ak
# sticky scene 继续劫持。这里只匹配客户明确询问“我/账号下有哪些付费产品/
# 开通状态”的表达，避免把“病毒查杀需要开通什么版本”等能力咨询误判。
ACCOUNT_PAID_PRODUCTS_RE = re.compile(
    r"(?:我的|我|我们|本账号|当前账号|这个账号|账号下|账户下).{0,16}"
    r"(?:现在|目前|当前|都|还|到底|一共)?\s*(?:有|开通了?|订阅了?|买了?|在用).{0,10}"
    r"(?:哪些|哪几个|什么|几个).{0,10}(?:付费|收费|已购|订阅|开通)?(?:产品|服务|模块|功能|资源)"
    r"|(?:我的|我|我们|本账号|当前账号|账号下|账户下).{0,12}"
    r"(?:付费|收费|已购|订阅|已开通)(?:产品|服务|模块).{0,10}(?:有哪些|是哪些|清单|列表|有什么|怎么查|在哪看)"
    r"|(?:帮我|帮忙).{0,6}(?:查|看|确认).{0,12}(?:我的|账号下|账户下).{0,8}"
    r"(?:付费产品|已开通产品|订阅产品|开通了哪些)",
    re.I,
)
ACCOUNT_OPEN_STATUS_RE = re.compile(
    r"^[^，,。？?；;]{0,4}(?:我|我们|本账号|当前账号|这个账号|账号下|账户下)[^。？?；;]{0,12}"
    r"(?:开通|开启)[^。？?；;]{0,12}(?:了吗|了没|没有|吗|哪些|哪几个|状态)"
    r"|(?:^|[，,。？?；;\s])(?:我|我们|本账号|当前账号|这个账号|账号下|账户下)[^。？?；;]{0,12}"
    r"(?:是否|有没有)\s*(?:开通|开启)"
    r"|^(?:是否|有没有)(?:已|已经)?(?:开通|开启)了?(?:病毒防护|主机安全|云安全中心|安全中心)",
    re.I,
)
ACCOUNT_USAGE_RE = re.compile(
    r"(?:我的|我|我们|本账号|当前账号|账号|账户).{0,16}(?:用了没|用过没|使用(?:情况|状态|过没)|有没有(?:使用|在用)|还没用)|"
    r"账号.{0,10}(?:使用状态|用了哪些|是否使用)", re.I
)
ACCOUNT_FACT_SCENE = "billing/账号级付费产品自查"


def is_account_fact_query(text, sticky_scene=None):
    t = text or ""
    if ACCOUNT_PAID_PRODUCTS_RE.search(t) or ACCOUNT_OPEN_STATUS_RE.search(t):
        return True
    if ACCOUNT_USAGE_RE.search(t):
        # “账号用了没/用过没”在漏洞或组件通告语境里问的是“服务器有没有装该组件”，
        # 不是“账号开通/使用了哪些付费产品”，不能劫持到账号事实自查场景。
        if sticky_scene and "vulnerability" in str(sticky_scene).lower():
            return False
        return True
    return False


def canonical_domain(domain):
    """Normalize the routing-table short alias to the strong-signal domain name."""
    d = str(domain or "")
    return {"vuln": "vulnerability", "threat": "malware"}.get(d, d)


def strong_domains(text):
    # URLs and resource/file identifiers are noise for domain confidence:
    # a URL ending in .php must not turn a malware deletion question into a
    # vulnerability question.
    t = strip_noise(text or "")
    out = {canonical_domain(d) for d, pat in STRONG_DOMAIN_RE.items() if pat.search(t)}
    # "有什么漏洞吗" inside an AK/permission question is not a vulnerability
    # advisory request unless it also carries a real vulnerability signal.
    if ("vulnerability" in out and re.search(r"\bak\b|accesskey|权限|ram|子账号|子用户|泄露|提权", t, re.I)
            and not re.search(r"cve|补丁|漏洞修复|漏洞管理|漏洞扫描|受影响|通告|公告|php\s*v|php\d|组件", t, re.I)):
        out.discard("vulnerability")
    return out


def has_strong_signal(scene, text):
    """Return True when current turn carries a strong signal for the scene/domain."""
    if not scene:
        return False
    dom = canonical_domain(SUBSCENE_DOMAIN.get(scene.split("/")[0], scene.split("/")[0]))
    if dom in strong_domains(text):
        return True
    spec = SUBSCENES.get(scene) or {}
    low = (text or "").lower()
    return any(str(tok).lower() in low for tok in (spec.get("strong") or []))


def normalize_scene(name):
    """命名空间别名归一（Z3）。req/ 与覆盖表用 other/，名册用 consult/，是同一批子场景。

    不归一的后果：宿主决策或目标结论写 other/x 会被判"名册外"而弃权，域命中率也会因
    两侧前缀不一致出假数字。只改前缀，子场景名本身不动。
    """
    if not name or "/" not in str(name):
        return name
    ns, rest = str(name).split("/", 1)
    return f"{NS_ALIASES.get(ns, ns)}/{rest}"

# 词表硬修：匹配前剥 URL 与资源标识串（既有纪律：URL 里的 https 会干扰词表匹配；
# 裸数字 token 会命中 IP 段，经验 \b133\b 的 10 次命中里 5 次是 IP 误召）
_NOISE = [
    re.compile(r"https?://[^\s\u4e00-\u9fff，。！？；、（）【】]+", re.I),
    re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b"),
    re.compile(r"\b(?:i|sas|d|m|rm|lb|vpc|vsw|sg|edr)-[a-z0-9]{6,}\b", re.I),
    re.compile(r"\b[0-9a-f]{16,}\b", re.I),
    re.compile(r"\b\d{10,}\b"),
]
# 否定守卫：客户明确否认时不得据此转派（经验 「不是挖矿」被误命中）
_NEG = re.compile(r"(不是|并非|没有|不存在|不涉及|排除|非)\s*$")


def strip_noise(text):
    t = text or ""
    for p in _NOISE:
        t = p.sub(" ", t)
    return t


def _negated(text, token):
    """token 出现处是否处于否定语境（前 6 字内有否定词）。"""
    t = (text or "").lower()
    k = token.lower()
    for m in re.finditer(re.escape(k), t):
        pre = t[max(0, m.start() - 6):m.start()]
        if _NEG.search(pre):
            return True
    return False


def underspecified(customer_text, evidence_text=None):
    """有指代提问但全文无具体对象名词 → 不得猜域，走 triage 澄清。"""
    text = (customer_text or "").lower()
    if not DEICTIC.search(text):
        return False
    if any(o in text for o in OBJECT_NOUN):
        return False
    # 客户用指代提问且指向附件时，**截图OCR 就是问题对象**（经验 ：
    # 散文只有"这个是什么意思"，对象在客户上传的通告截图里）→ 不算指代不明
    ev = (evidence_text or "").lower()
    if ev and any(o in ev for o in OBJECT_NOUN):
        return False
    return True


def handoff_check(customer_text, first_question=None):
    """转派候选判定（**只作建议，不前置短路**；最终裁定在 route() 末尾）。

    硬修：①匹配前剥 URL/资源串/IP ②否定守卫（「不是挖矿」不得命中）
    ③标注 in_fq＝是否首问命中，供主意图权重使用（顺带提到 WAF 不等于主诉是 WAF）。
    """
    own = ownership()
    text = strip_noise((customer_text or "").lower())
    fq = strip_noise((first_question or "").lower())

    def _compact(s):
        return re.sub(r"\s+", "", s or "")

    compact_text = _compact(text)
    compact_fq = _compact(fq)

    def _hit(token):
        k = (token or "").lower()
        if k and k in text:
            return not _negated(text, token)
        ck = _compact(k)
        if not ck or ck not in compact_text:
            return False
        for m in re.finditer(re.escape(ck), compact_text):
            pre = compact_text[max(0, m.start() - 6):m.start()]
            if not _NEG.search(pre):
                return True
        return False

    def _in_fq(token):
        k = (token or "").lower()
        return bool(k and (k in fq or _compact(k) in compact_fq))

    for fam in own["handoff"]:
        hit = [t for t in fam["tokens"] if _hit(t)]
        if hit:
            return {"is_handoff": True, "target_skill": fam["target"], "family": fam["family"],
                    "matched_tokens": hit, "required_input": fam["required_input"],
                    "in_fq": any(_in_fq(t) for t in hit),
                    "reason": f"症状属『{fam['family']}』，线上技能已覆盖，本技能不重复实现",
                    "input_gate": f"转派前必须确认已具备：{fam['required_input']}；缺则先澄清，不得盲转"}
    for kw in own["cross_product"]:
        if _hit(kw):
            return {"is_handoff": True, "target_skill": None, "family": "跨产品",
                    "matched_tokens": [kw], "in_fq": _in_fq(kw),
                    "reason": f"问题主体属 {kw}，非云安全中心本体",
                    "disposition": "诚实转介（处理≠解决，不得幻觉去解决域外问题）"}
    for kw in own["human_boundary"]:
        if _hit(kw):
            return {"is_handoff": True, "target_skill": None, "family": "人工边界",
                    "matched_tokens": [kw], "in_fq": _in_fq(kw),
                    "reason": f"{kw} 属人工个案，不得承诺",
                    "disposition": "诚实转接人工"}
    return {"is_handoff": False}


DISPATCH_DEF = None


def _dispatch_def():
    global DISPATCH_DEF
    if DISPATCH_DEF is None:
        with open(os.path.join(REF, "dispatch-definitions.json"), encoding="utf-8") as fh:
            DISPATCH_DEF = json.load(fh)
    return DISPATCH_DEF


def semantic_dispatch_request(domain, pred_scene):
    """billing 簇：脚本只召回，派发交宿主 Agent 依定义选定。"""
    if domain != "billing":
        return None
    d = _dispatch_def()
    return {"needs_semantic_dispatch": True, "candidates": list(d["scenes"]),
            "definitions": d["scenes"], "rules": d["rules"], "exits": d["exits"],
            "lexical_suggestion": pred_scene,
            "note": "词法建议仅供参考，不得直接派发；须依 definitions 选首问主诉求"}


_EX_NORM_RE = re.compile(r"[\s\W_]+", re.UNICODE)
_EX_INDEX = None


def _ex_norm(text):
    return _EX_NORM_RE.sub("", str(text or "").lower())


def _ex_feats(text):
    s = _ex_norm(text)
    f = Counter()
    for n, w in ((1, 0.4), (2, 1.0), (3, 1.1)):
        for i in range(len(s) - n + 1):
            f[s[i:i + n]] += w
    return f


def _ex_build():
    global _EX_INDEX
    if _EX_INDEX is not None:
        return _EX_INDEX
    docs = []
    raw = {}
    exact_pos = {}
    exact_neg = set()
    for name, spec in SUBSCENES.items():
        pos = [str(p) for p in (spec.get("examples") or []) if p]
        neg = [str(p) for p in (spec.get("negative_examples") or []) if p]
        if not pos and not neg:
            continue
        raw[name] = (pos, neg)
        for p in pos:
            exact_pos.setdefault(p, []).append(name)
            docs.append(_ex_feats(p))
        for p in neg:
            exact_neg.add((name, p))
    df = Counter()
    for d in docs:
        for k in d:
            df[k] += 1
    total = len(docs)
    idf = {k: math.log((total + 1) / (v + 1)) + 1.0 for k, v in df.items()}

    def vec(text):
        d = _ex_feats(text)
        v = {k: x * idf.get(k, 1.0) for k, x in d.items()}
        n = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return v, n

    index = {}
    for name, (pos, neg) in raw.items():
        pvs = [(p, *vec(p)) for p in pos]
        nvs = [(p, *vec(p)) for p in neg]
        index[name] = (pvs, nvs)
    _EX_INDEX = (index, exact_pos, exact_neg, vec)
    return _EX_INDEX


def _ex_cos(qv, qn, pv, pn):
    if not qv or not pv:
        return 0.0
    dot = 0.0
    if len(qv) > len(pv):
        qv, pv = pv, qv
    for k, x in qv.items():
        y = pv.get(k)
        if y:
            dot += x * y
    return dot / (qn * pn)


def _kw_score(spec, ntext):
    score = 0.0
    seen = set()
    for field, wt in (("strong", 2.4), ("strong_any", 2.4), ("tokens", 1.0),
                      ("include_any", 1.0), ("need_any", 1.0)):
        for tok in spec.get(field) or []:
            t = _ex_norm(tok)
            if not t or t in seen or len(t) < 2:
                continue
            seen.add(t)
            if t in ntext:
                score += wt * min(len(t), 8) / 4.0
    for tok in spec.get("exclude_any") or []:
        t = _ex_norm(tok)
        if t and len(t) >= 2 and t in ntext:
            score -= 2.5
    return score


def _route_exemplar(customer_text):
    """用声明式正/反例问法做意图匹配；未见问法回退关键词与旧规则。"""
    raw = str(customer_text or "").strip()
    if not raw:
        return None
    index, exact_pos, exact_neg, vec = _ex_build()
    ntext = _ex_norm(raw)
    exact_scenes = [s for s in exact_pos.get(raw, []) if (s, raw) not in exact_neg]
    if exact_scenes:
        best = max(exact_scenes, key=lambda s: SUBSCENES[s].get("specificity", 0))
        dom = SUBSCENE_DOMAIN.get(best.split("/")[0], best.split("/")[0])
        return {"pred_scene": best, "domain": dom, "subscene": best,
                "built": best in BUILT, "scenes": [best], "secondary_scenes": [],
                "matched_tokens": [], "domain_scores": {}, "domain_hint": dom,
                "triage": False, "handoff": None, "handoff_suggestion": None,
                "dispatch_basis": "exemplar_exact", "confidence": "high",
                "candidates": [], "pending_main": False,
                "decision_mode": "exemplar_intent"}
    qv, qn = vec(raw)
    scored = []
    for name, (pvs, nvs) in index.items():
        if (name, raw) in exact_neg:
            continue
        spec = SUBSCENES[name]
        if nvs and any(p == raw for p, _, _ in nvs):
            continue
        sims = sorted((_ex_cos(qv, qn, pv, pn) for p, pv, pn in pvs), reverse=True)
        if not sims:
            pm = 0.0
        else:
            pm = 0.72 * sims[0] + 0.28 * (sum(sims[:2]) / min(2, len(sims)))
        nsims = sorted((_ex_cos(qv, qn, nv, nn) for p, nv, nn in nvs), reverse=True)
        nm = nsims[0] if nsims else 0.0
        if nm > 0 and nm > pm * 1.25 and nm > 0.30:
            continue
        kw = _kw_score(spec, ntext)
        score = pm + 0.09 * max(-3.0, min(4.0, kw)) - 0.35 * nm
        if pm < 0.16 and kw < 2.5:
            continue
        scored.append((score, pm, nm, kw, name))
    if not scored:
        return None
    scored.sort(key=lambda x: (-x[0], -SUBSCENES[x[4]].get("specificity", 0)))
    top = scored[0]
    if top[0] < 0.24:
        return None
    if len(scored) > 1 and top[0] - scored[1][0] < 0.015 and top[1] < 0.95:
        return None
    name = top[4]
    dom = SUBSCENE_DOMAIN.get(name.split("/")[0], name.split("/")[0])
    best = scored[0]
    others = [x[4] for x in scored[1:4] if x[0] >= 0.24]
    return {"pred_scene": name, "domain": dom, "subscene": name,
            "built": name in BUILT, "scenes": [name] + others,
            "secondary_scenes": others, "matched_tokens": [],
            "domain_scores": {}, "domain_hint": dom, "triage": False,
            "handoff": None, "handoff_suggestion": None,
            "dispatch_basis": "exemplar_intent", "confidence": "high" if best[1] >= 0.55 else "medium",
            "candidates": [], "pending_main": False,
            "decision_mode": "exemplar_intent"}


def _route_fine(customer_text, first_question=None, evidence_text=None):
    """语义主导＋联合决策＋handoff 后置裁定。

    词法只出**提示**（hints），不作准入门：候选为空或全不过语义条件时，
    扩到全量子场景做语义派发（原架构只在词法候选内派发，词法候选有召回上限）。
    域由派发到的子场景**唯一推导**（联合决策），不再独立算域，避免两级衰减。
    handoff 作**最终裁定**：仅当无 in-scope 场景可派发时生效，不得前置短路
    （handoff 后置裁定：仅当无 in-scope 场景可派发时生效，避免正文顺带提到 WAF/挖矿就被前置劫持）。
    """
    text = strip_noise((customer_text or "").lower())
    ho = handoff_check(customer_text, first_question)
    # 四个配套安全 Skill 的症状家族唯一归属本技能不实现，命中即走转交卡。
    if ho.get("is_handoff") and ho.get("target_skill"):
        return {"pred_scene": "handoff", "domain": "triage", "subscene": None,
                "built": False, "triage": False, "handoff": ho,
                "dispatch_basis": "handoff_family_priority",
                "candidates": [], "domain_hint": None}
    ex = _route_exemplar(customer_text)
    if ex:
        return ex
    if underspecified(customer_text, evidence_text):
        return {"pred_scene": "triage", "domain": "triage", "subscene": None, "built": False,
                "triage": True, "handoff": None, "underspecified": True,
                "honest": "客户用指代提问（这个是什么意思/需要处理吗）但全文无具体对象名词：主目标歧义须先澄清，不得猜域硬判"}
    base = strip_noise((first_question or customer_text or "").lower())
    ev = strip_noise((evidence_text or "").lower())
    # 候选召回用**全量可见 prose**（首问常只说"扣费"，对象与细节在后续轮）；
    # 主意图排序仍以首问为准（semantic_dispatch 的 in_fq 优先）。
    # 全文口径召回高于仅首问口径。
    # 回放时 prose 已截断到 turns[0..t]，无未来轮泄漏。
    scope = base + " " + text + " " + ev
    scores = {}
    for dom, toks in DOMAINS.items():
        n = sum(1 for t in toks if t in base)
        if n:
            scores[dom] = n
    if not scores:
        for dom, toks in DOMAINS.items():
            n = sum(1 for t in toks if t in text)
            if n:
                scores[dom] = n
    if not scores and ev:
        for dom, toks in DOMAINS.items():
            n = sum(1 for t in toks if t in ev)
            if n:
                scores[dom] = n
    domain_hint = max(scores, key=lambda d: scores[d]) if scores else None
    sub_hits = []
    for name, spec in SUBSCENES.items():
        # 三类词分离：配置对象/排查细节（check_node）不参与候选召回，只作检查链节点
        cn = set(spec.get("check_node_tokens") or [])
        toks = [t for t in spec["tokens"] if t not in cn]
        tok_hit = [t for t in toks if t.lower() in scope]
        need_hit = [t for t in spec["need_any"] if t.lower() in scope]
        if tok_hit and need_hit:
            strong_hit = [t for t in spec.get("strong", []) if t.lower() in scope]
            sub_hits.append((spec["specificity"] + (6 if strong_hit else 0), len(tok_hit), name, tok_hit))
    if sub_hits:
        sub_hits.sort(key=lambda x: (-x[0], -x[1]))
    prose = text + " " + ev
    sd = semantic_dispatch(sub_hits, prose, base) if sub_hits else {
        "dispatch": None, "basis": "no_lexical_candidate", "candidates": [], "pending_main": False,
        "reason": "词法零候选"}
    if not sd["dispatch"]:
        # 语义主导：词法降为提示，扩到全量子场景（仍须过语义条件与禁止谓词，不猜域）
        full = [(SUBSCENES[n]["specificity"], 0, n, []) for n in SUBSCENES]
        sd2 = semantic_dispatch(full, prose, base)
        if sd2["dispatch"]:
            sd2["basis"] = "semantic_led_beyond_lexical"
            sd2["lexical_hint_miss"] = True
            sd = sd2
        elif any(c.get("semantic_ok") for c in sd2.get("candidates", [])):
            # 存在语义可成立的 in-scope 候选（只是歧义未派发）→ 记录并交 triage 澄清，
            # 不得让 handoff 后置裁定把 in-scope 歧义单误转派（G16 over-handoff 回归）。
            sd2["basis"] = sd2.get("basis") or "ambiguous"
            sd = sd2
    if sd["dispatch"]:
        name = sd["dispatch"]
        dom = SUBSCENE_DOMAIN.get(name.split("/")[0], name.split("/")[0])
        # 多标签：一单可多入口，主意图取首问强判别词优先，
        # 其余通过语义条件的候选作次入口交意图台账承载，不强迫二选一
        scenes = [c["scene"] for c in sd["candidates"] if c.get("semantic_ok")]
        if name in scenes:
            scenes.remove(name)
        return {"pred_scene": name, "domain": dom, "subscene": name, "built": name in BUILT,
                "scenes": [name] + scenes, "secondary_scenes": scenes,
                "semantic_dispatch_request": semantic_dispatch_request(dom, name),
                "matched_tokens": next((c["token_hits"] for c in sd["candidates"] if c["scene"] == name), []),
                "domain_scores": scores, "domain_hint": domain_hint, "triage": False,
                "handoff": None, "handoff_suggestion": ho if ho["is_handoff"] else None,
                "dispatch_basis": sd["basis"], "confidence": sd["confidence"],
                "candidates": sd["candidates"], "pending_main": False,
                "decision_mode": "joint_semantic"}
    # 无 in-scope 场景可派发 → handoff 后置裁定生效；若仍有语义可成立的 in-scope 候选，
    # 优先 triage 澄清（不猜域也不误转派）。
    if ho["is_handoff"] and not any(c.get("semantic_ok") for c in sd.get("candidates", [])):
        return {"pred_scene": "handoff", "domain": "triage", "subscene": None, "handoff": ho,
                "built": False, "triage": False, "dispatch_basis": "handoff_final_adjudication",
                "candidates": sd["candidates"], "domain_hint": domain_hint}
    if sd["candidates"]:
        return {"pred_scene": "triage", "domain": domain_hint or "triage", "subscene": None, "built": False,
                "triage": True, "handoff": None, "pending_main": sd["pending_main"],
                "semantic_dispatch_request": semantic_dispatch_request(domain_hint, "triage"),
                "dispatch_basis": sd["basis"], "candidates": sd["candidates"],
                "domain_scores": scores, "domain_hint": domain_hint, "underspecified": False,
                "honest": sd["reason"]}
    if domain_hint:
        return {"pred_scene": f"{domain_hint}/未实现子场景", "domain": domain_hint, "subscene": None,
                "built": False, "domain_scores": scores, "domain_hint": domain_hint,
                "triage": False, "handoff": None,
                "semantic_dispatch_request": semantic_dispatch_request(domain_hint, f"{domain_hint}/未实现子场景"),
                "honest": f"已收敛到 {domain_hint} 域，但该子场景本轮未实现；给方向＋澄清，不得静默忽略或硬答"}
    return {"pred_scene": "triage", "domain": "triage", "subscene": None, "built": False,
            "triage": True, "handoff": None,
            "honest": "无法归入任何已知域：给初步方向＋澄清问题＋收敛路径，不得直接拒答（entry-triage 必备轴）"}


CONF_THRESHOLD = 0.7


def entry_of(fine):
    """细子场景 → 粗入口；不在表内则原样返回（未建入口的域保持诚实兜底）。"""
    f = normalize_scene(fine)
    return FINE_TO_ENTRY.get(f, f)


def billing_entry(first_question):
    """billing 簇判别器（优先级臂）。只由 resolve_entry 在 billing 门内调用。

    billing 簇判别器（优先级臂）。只由 resolve_entry 在 billing 门内调用。
    按首问诉求词判定入口，避免把泛泛费用问题误派到具体入口。
    """
    fq = first_question or ""
    pats = DISC.get("patterns") or {}
    guard = DISC.get("consult_guard")
    for key, ent in DISC.get("order", []):
        pat = pats.get(key)
        if not pat:
            continue
        # 问退款规则/能不能退属咨询不是诉求，DEMAND 不得据此派发
        if key == "DEMAND" and guard and re.search(guard, fq):
            continue
        if re.search(pat, fq):
            return ent
    return None


def resolve_entry(routing, first_question=None):
    """返回 (入口, 依据)。C 方案下入口是派发目标，细子场景是入口内分支。"""
    pred = normalize_scene(routing.get("pred_scene"))
    recall = set(routing.get("scenes") or [])
    # 只把**语义条件通过**的候选计入入口门：纯词法误召（semantic_ok=False）不得把非 billing
    # 场景的诉求劫持到 billing 入口（经验 log-report 含『怎么开通』被唤出 billing/扣费争议）。
    recall |= {c.get("scene") for c in (routing.get("candidates") or [])
               if c.get("scene") and c.get("semantic_ok", True)}
    recall |= set((routing.get("semantic_dispatch_request") or {}).get("candidates") or [])
    recall = {normalize_scene(x) for x in recall if x}
    # 高置信细场景优先：pred 已是 built 细场景且首问命中其 strong 词时，使用其父入口
    # 让该细场景自己的 runner 执行；不得被 billing_entry 按“怎么关闭”等次诉求改派到别的入口。
    _fq_low = (first_question or "").lower()
    if pred in FINE_TO_ENTRY and pred in BUILT and any(
            str(s).lower() in _fq_low for s in (SUBSCENES.get(pred) or {}).get("strong", [])):
        return FINE_TO_ENTRY[pred], "fine_strong_priority"
    # A3 独立子场景（specificity>=20）经语义派发后，入口必须回落到其父入口，
    # 不能被 billing discriminator 等按次诉求改派到其他入口（否则会跑错 builder/runner）。
    if pred in FINE_TO_ENTRY and pred in BUILT and \
            int((SUBSCENES.get(pred) or {}).get("specificity", 0)) >= 20:
        return FINE_TO_ENTRY[pred], "fine_high_specificity_priority"
    # 门只看召回与预测，不看目标结论（用目标结论当门是标签泄漏）。
    # 入口劫持守卫（P2 经验 ANON）：只有预测本身是 billing，或预测 triage 且语义候选全是
    # billing 时，billing discriminator 才可以选定 billing 入口；不得用“关闭/找不到入口”等
    # billing 次候选劫持已明确判到 malware/vuln/ak 的细场景（否则会跑错 runner）。
    recall_billing = [str(x) for x in recall if str(x).startswith("billing/")]
    recall_non_billing = [str(x) for x in recall if not str(x).startswith("billing/")]
    billing_gate = str(pred).startswith("billing/") or (
        pred in (None, "triage") and bool(recall_billing) and not recall_non_billing)
    if billing_gate:
        e = billing_entry(first_question)
        if e:
            return e, "billing_discriminator"
    if pred in ENTRIES:
        return pred, "entry_direct"
    if pred in FINE_TO_ENTRY:
        return FINE_TO_ENTRY[pred], "fine_to_entry"
    # 已注册的细子场景若不属于任何入口（如 alert-handling / active-defense 各场景），
    # 不得借用其它候选（如 consult/能力与规则咨询）的入口，否则 run_entry 会劫持已建 runner
    # （经验 : pred=地域视图未切 被 entry_consensus 到 consult 入口 → 走通用入口层 RED）。
    if pred in SUBSCENES:
        return None, "fine_scene_no_entry"
    ents = {FINE_TO_ENTRY[x] for x in recall if x in FINE_TO_ENTRY}
    if len(ents) == 1:
        return next(iter(ents)), "entry_consensus"
    return None, "undetermined"


def route(customer_text, first_question=None, evidence_text=None):
    """C 方案（F6-a，用户 2026-12-15 裁定启用）：粗入口为派发目标。

    细子场景仍照常算出（知识组织单元不变），但只作**入口内分支**：入口与细分支
    不一致时以入口为准，细分支降为待定，由入口层给判据＋澄清，不猜。
    """
    r = _route_fine(customer_text, first_question, evidence_text)
    fq = first_question if first_question is not None else customer_text
    ent, basis = resolve_entry(r, fq)
    fine = normalize_scene(r.get("pred_scene"))
    r["pred_entry"] = ent
    r["entry_basis"] = basis
    r["entry_children"] = list((ENTRIES.get(ent) or {}).get("children", [])) if ent else []
    r["entry_criterion"] = (ENTRIES.get(ent) or {}).get("criterion") if ent else None
    r["entry_domain"] = (ENTRIES.get(ent) or {}).get("domain") if ent else None
    r["branch_undetermined"] = bool(ent) and fine not in r["entry_children"]
    return r


def joint_decision(decision, customer_text="", first_question=None):
    """校验宿主 Agent 的语义决策（语义主导路径）。

    decision = {scene, confidence, evidence, need_clarify}。
    联合决策：**域由子场景唯一推导**，不接受独立域字段（避免两级独立分类器 0.95×0.95 衰减）。
    conf < CONF_THRESHOLD 或 scene 不在名册 → pending_main＋澄清，**不猜**。
    """
    if not isinstance(decision, dict):
        return {"ok": False, "pred_scene": "triage", "pending_main": True,
                "reason": "decision 非对象 → 弃权澄清"}
    scene = normalize_scene(decision.get("scene"))
    try:
        conf = float(decision.get("confidence"))
    except (TypeError, ValueError):
        conf = 0.0
    is_entry = scene in ENTRIES
    if decision.get("need_clarify") or conf < CONF_THRESHOLD or (scene not in SUBSCENES and not is_entry):
        return {"ok": False, "pred_scene": "triage", "pending_main": True, "confidence": conf,
                "reason": ("置信低于阈值" if conf < CONF_THRESHOLD else
                           "场景/入口不在名册" if scene not in SUBSCENES and not is_entry
                           else "Agent 请求澄清") + " → 弃权澄清，不猜域",
                "clarify": triage_questions(customer_text)}
    if is_entry:
        # C 方案：宿主可直接派发**入口**（细分支未定）。不猜细子场景，交入口层给判据＋追问。
        ent = ENTRIES[scene]
        dom = ent.get("domain") or SUBSCENE_DOMAIN.get(scene.split("/")[0], scene.split("/")[0])
        kids = list(ent.get("children", []))
        return {"ok": True, "pred_scene": None, "domain": dom, "subscene": None,
                "built": any(c in BUILT for c in kids), "confidence": conf,
                "decision_mode": "joint_semantic_agent", "dispatch_basis": "agent_semantic_entry",
                "evidence": decision.get("evidence"), "semantic_ok": True, "missing_predicates": [],
                "pred_entry": scene, "entry_basis": "agent_entry", "entry_children": kids,
                "entry_criterion": ent.get("criterion"), "entry_domain": dom,
                "branch_undetermined": True,
                "handoff_suggestion": handoff_check(customer_text) if handoff_check(customer_text)["is_handoff"] else None}
    ok, missing, _ = semantic_eval(scene, (customer_text or "").lower())
    forb = [p for p in (SUBSCENES[scene].get("semantic_forbids") or [])
            if PREDICATES.get(p, lambda t: False)((customer_text or "").lower())]
    if forb:
        return {"ok": False, "pred_scene": "triage", "pending_main": True,
                "reason": f"命中禁止谓词 {forb} → 不得派发（否定守卫）"}
    dom = SUBSCENE_DOMAIN.get(scene.split("/")[0], scene.split("/")[0])
    out = {"ok": True, "pred_scene": scene, "domain": dom, "subscene": scene,
           "built": scene in BUILT, "confidence": conf, "decision_mode": "joint_semantic_agent",
           "dispatch_basis": "agent_semantic", "evidence": decision.get("evidence"),
           "semantic_ok": ok, "missing_predicates": missing,
           "handoff_suggestion": handoff_check(customer_text) if handoff_check(customer_text)["is_handoff"] else None}
    ent, basis = resolve_entry(out, first_question if first_question is not None else customer_text)
    out["pred_entry"] = ent
    out["entry_basis"] = basis
    out["entry_children"] = list((ENTRIES.get(ent) or {}).get("children", [])) if ent else []
    out["entry_criterion"] = (ENTRIES.get(ent) or {}).get("criterion") if ent else None
    out["entry_domain"] = (ENTRIES.get(ent) or {}).get("domain") if ent else None
    out["branch_undetermined"] = bool(ent) and scene not in out["entry_children"]
    return out


def triage_questions(customer_text):
    return ["请提供阿里云账号 UID（查询入口必需输入，用于定位该账号的版本/授权/按量开关）",
            "请补充：具体现象或报错原文/截图、涉及的实例或资产、首次出现时间",
            "请说明期望达成的目标（停止计费/修复漏洞/确认是否受影响/处置告警）"]


# —— 语义派发层（词法只召回，永不派发）——
PREDICATES = {
    "account_paid_products_query": lambda t: is_account_fact_query(t),
    "closure_claim": lambda t: bool(re.search(r"(?:关闭|关了|关掉|停用|退订|停掉)(?:了|后)?.{0,16}(?:还|仍|继续|又|依然|重复|再次|怎么还|为什么还)|(?:已|已经|都|全部)(?:关闭|停用|关掉).{0,16}(?:扣|收费|计费|账单|还|仍|继续|又|重复)|(?:关闭|关了|关掉)(?:了)?(?:还|仍|继续)", t)),
    "billing_complaint": lambda t: bool(re.search(r"扣费|扣款|扣钱|账单|费用|计费|出账|支出|收费", t)),
    "unexpected_activation": lambda t: bool(re.search(r"((?:莫名其妙|不知情|非预期|未经同意|不经过人同意|无明确提示).{0,16}(?:开通|开启|扣费|扣款|收费|费用|欠费|续费|服务|按量|后付费|付费|账单)|(?:被|给我|替我|帮我).{0,4}(?:开通|开启)|不小心.{0,8}(?:开通|开发|开启|点)|(?:不需要|不想|没想).{0,4}(?:开通|开启|订阅|付费)|(?:以为是免费|以为免费|显示免费|写着免费|标注免费|免费领取|权益领取)|开通.{0,12}(?:了?吗|了吗)|(?:我|是不是).{0,4}开通.{0,4}(?:了|吗)|(?:以前|一直).{0,4}(?:没有|没).{0,6}(?:费用|扣费|扣钱|收费)|(?:突然|怎么).{0,4}(?:多出|增加|出现).{0,6}(?:费用|扣费|账单)|(?:查看|点进去|点开).{0,10}(?:就被开通|就开通|就扣|就收费)|(?:不知道|不知|不知大).{0,6}(?:怎么|为什么).{0,4}(?:开通|扣费|收费)|(?:不合理|莫名其妙).{0,6}(?:费用|扣费|收费|扣钱)|为什么有个.{0,16}(?:扣|收费|费用)|为什么.{0,8}(?:每天|一直|持续|自动|天天).{0,6}(?:扣|收费|计费|费用)|(?:是什么东西|什么东西).{0,20}(?:扣|收费|费用|计费)|(?:以前|之前|原来|平时).{0,6}(?:都没|没有).{0,8}(?:这么多|这些|这么高|扣|收费)|(?:扣费|费用|账单).{0,12}(?:怎么回事|什么情况).{0,16}(?:以前|之前|原来|平时).{0,8}(?:没|不|少|多)|(?:这几天|最近|近期).{0,12}(?:有|出现).{0,6}(?:扣费|费用|账单).{0,12}(?:是什么|什么|怎么回事)|(?:包年|包月|已购|已续费).{0,10}(?:基础|之[外上]|再|额外|另外).{0,8}(?:扣费|收费|计费|费用|扣款)|找不到.{0,4}退订|一直在扣|误开通|误开启|误点|误操作|没有操作过|没记得|没有订购|没有订阅|没订阅|没有购买|没购买|未购买|没有申请|未申请|没有开通|未开通|没开通|没开过|没有开过|没有开(?!放|始|发)|没开(?!放|始|发)|没有使用|未使用|没使用|自动开通|自动开启|自动扣费|自动扣款|自动续费|默认开通|默认开启|默认扣费|谁配置|谁给我开|谁开通|谁操作|不知道.{0,8}(开通|开启|开过|订阅|订购|收费规则|收费说明|为什么收费)|(?:不知道|不清楚).{0,12}(什么情况|怎么回事).{0,6}(产生|扣|收费|费用)|不知道.{0,12}什么(?:东西|费用|服务).{0,8}(?:扣|收费|产生)|(?:没有|没)用.{0,16}(?:扣|收费|费用|扣走)|免费.{0,10}(点进去|变|成|变成).{0,8}(付费|收费)|收费不说明|开通不要钱|开通.{0,4}免费.{0,6}收费|(?:不是|并非).{0,4}(自己|我们|本人).{0,4}购买|怎么会.{0,8}(增加|多).{0,8}(费用|扣费)|不明扣费|未使用却|怎么会有|开通路径|如何开通|什么时候开通|何时开通|为什么.{0,6}开通|(?:被开通|被自动开通)|给我开通|开通了什么|未收到.{0,8}(?:短信|通知).{0,20}(?:费用|扣费|收费)|不知.{0,4}产品.{0,12}(?:费用|扣费)|没有自动续约|没有自动续费|打开.{0,4}(?:安全|服务).{0,8}(?:乱收费|收费|扣费)|乱收费|(?:开通前)?(?:显示|写着).{0,4}免费.{0,12}(?:变|成|改).{0,8}(?:收费|付费|按量)|按天按量|不是.{0,4}试用.{0,12}费用|试用版.{0,8}费用|免费.{0,16}(?:自动|变|改).{0,8}(?:收费|付费)|自动改成收费|点了.{0,4}一下.{0,12}开通|看到消息.{0,8}开通|不要.{0,4}这个.{0,4}服务|都没有.{0,4}(?:ecs|服务器).{0,12}(?:扣费|费用|收费)|不知道.{0,6}为啥.{0,4}扣|扣费之前.{0,10}(?:提示|说明)|不知道在哪里关闭|不需要.{0,8}(?:扣|收费|付费|费用)|一下怎么扣了这么多|自己勾选|默认勾选|后付费.{0,16}(?:怎么开|不知道怎么开|帮忙关|关闭|欠费)|(?:并未|没有|未).{0,6}(?:定义|开通).{0,12}(?:云安全|安全中心).{0,12}(?:扣费|费用|收费)|(?:弹窗|广告|一直弹出免费|弹出免费).{0,30}(?:误触|不小心|碰到|后付费|欠费|收费项目)|(?:误触|不小心碰|误触开启|误点).{0,20}(?:免费试用|漏洞修复|按量|收费项目))", t)),
    "item_query": lambda t: bool(re.search(r"是什么(费用|东西|扣费)|什么扣费|扣的是什么|计费项|明细|用量|多少钱|帮我看一下|为什么会有|什么原因|查不到|费用都是0|怎么会有|费用产生|计费规则|单价", t)),
    "edition_or_capability_query": lambda t: bool(re.search(r"版本|权益|买哪个|选购|防病毒版|高级版|企业版|旗舰版|功能没有|入口看不到|不支持该功能", t)),
    "refund_request": lambda t: bool(re.search(r"退款|退费|退钱|减免|补偿|代金券|优惠券|能不能退|申请退", t)),
    "closure_intent": lambda t: bool(re.search(r"关闭|关掉|停用|退订|怎么关|如何关|停掉", t)),
    "entry_problem": lambda t: bool(re.search(r"找不到|在哪|哪里关|入口|按钮无反应|无法操作|不显示|看不到", t)),
    "vuln_advisory_or_impact": lambda t: not (re.search(r"扣费|扣款|收费|费用|账单|欠费|免费试用|误触|按量", t) and re.search(r"云安全中心|安全中心", t) and not re.search(r"cve|通告|公告|漏洞短信|漏洞通告|受影响|是否影响|php2shell|远程代码执行|修复方案|怎么修复|如何修复", t)) and bool(re.search(r"(通告|公告|漏洞.{0,12}(短信|邮件|通知|通告|公告|修复|处理|处置|排查|是否|要不要|需要|怎么|如何|影响|风险)|漏断|php2shell|远程代码执行|\brce\b|受影响|是否影响|有没有影响|是否涉及|扫描|补丁|脏牛|dirty cow|涉及|php|组件|麒麟|kylin|cve|还是有提示|还是旧的|怎样修复|怎么修复|如何修复|如何处置以下|以下漏洞|检测与防护|redis.{0,20}漏洞|druid|nacos|next\.js|gitea|oracle\s*java|java.{0,8}漏洞|监控组件.{0,8}漏洞|提示.{0,8}升级)", t)),
    "fix_failure": lambda t: bool(re.search(r"修复.{0,8}失败|修复不成功|无法修复|修复不了|不成功|卡在|卡住|不匹配|未兼容|暂未适配|错误码|errorcode|修复.{0,6}不了", t)),
    "rule_question": lambda t: bool(re.search(r"怎么计费|如何计费|计费规则|多久|周期|能否共存|能不能同时|保留多久|保留期|是否包含|含不含|收费吗|怎么算|能不能停", t)),
    "navigation_question": lambda t: bool(re.search(r"在哪|哪里看|怎么找|页面|菜单|路径|看不到|控制台|(?:入口|按钮).{0,8}(?:在哪|哪里|找不到|没有|不显示|无反应)|(?:关闭|退订|隔离|购买|升级)入口", t)),
    "capability_question": lambda t: bool(re.search(r"(?:功能|版本|防病毒版|高级版|企业版|旗舰版|授权|支持).{0,8}(?:能不能|能否|是否支持|支持吗|可以吗)|(?:能不能|能否|是否支持).{0,8}(?:查杀|隔离|扫描|支持|功能|一键修复|选择性清理)|一键修复|选择性清理|指定单台|上传源码|按国家", t)) and not bool(re.search(r"帮我|直接|怎么|如何|需要怎么", t)),
    "feature_failure": lambda t: bool(re.search(r"防篡改|失效|不生效|没生效|插件.{0,8}(在线|生效)|客户端.{0,8}离线", t)),
    "resource_pack_expiry": lambda t: bool(re.search(r"(资源包|试用|额度|余量|资源).{0,12}(到期|用完|用尽|耗尽|过期|不足|抵扣完)|到期.{0,8}转按量|免费试用.{0,8}(到期|结束)", t)),
    "mining_activity": lambda t: bool(re.search(r"挖矿|矿池|xmrig|挖矿程序|挖矿病毒", t)),
    "virus_kill_query": lambda t: bool(re.search(r"(查杀|杀毒|病毒.{0,30}(清理|清除|处理|查杀|扫描|怎么|如何|收费|付费|入口|版本|删除|隔离|解决|风险|原因|来源|后续|防护)|(清理|清除|处理|查杀|扫描).{0,10}(病毒|木马|恶意)|木马.{0,30}(查杀|清理|清除|处理|隔离|删除|杀|怎么|如何|解决)|后门.{0,30}(处理|清除|查杀|隔离|删除|修复|怎么|如何|漏洞)|webshell.{0,30}(处理|清除|查杀|隔离|删除|怎么|如何)|恶意(代码|程序|文件|进程).{0,20}(清理|清除|查杀|隔离|处理|扫描|关闭)|怎么.{0,8}(清除|清理|查杀|扫描|隔离).{0,10}(病毒|木马|后门|恶意)|如何.{0,8}(清除|清理|查杀|扫描|隔离).{0,10}(病毒|木马|后门|恶意)|病毒查杀|木马查杀|扫描.{0,20}(病毒|木马|后门|恶意|文件|ECS|服务器)|中毒.{0,12}(怎么|如何|清理|处理|风险|解决)|隔离.{0,12}(文件|失败|箱|恢复|恶意|进程|关闭|或)|(?:修复|清除|处理).{0,20}(后门|webshell)|怎么.{0,6}隔离.{0,8}(?:这|该)?(?:webshell|病毒|木马|后门)|隔离.{0,8}(?:这|该)?(?:webshell|病毒|木马|后门)|(?:删除|没看到).{0,8}(?:按钮|文件|病毒|木马)|病毒防护.{0,12}(?:资源包|页面|在哪|入口|绑定|授权)|(?:蠕虫|木马|病毒).{0,16}(请帮|帮忙|解决|怎么办|如何处理|杀毒|查杀)|恶意代码|webshell.{0,20}(?:告警|高危|后门|入侵)|网站后门|后门.{0,10}告警|隔离.{0,8}失败|删除不了|删不掉|内核版本|防护模块|文件被占用|文件占用|击穿|在线扫毒|扫毒)", t)),
    "ak_leak_event": lambda t: bool(re.search(r"((?:ak|accesskey|access\s*key|api访问凭据|api凭据|密钥|appkey).{0,12}(?:泄露|异常|被盗|禁用|删除|轮换|告警|日志|调用|访问|使用|创建|含义|处理|排查|进度|限制)|(?:泄露|异常|被盗用|被盗刷|异常调用).{0,12}(?:ak|accesskey|access\s*key|密钥|凭据)|(?:异常|恶意).{0,6}(?:子账号|子账户|ram\s*用户|子用户|调用|创建|密钥访问|访问|使用|ak)|(?:子账号|子账户).{0,4}后门|(?:ram\s*用户|ram\s*角色|ram访问控制|子账号|子账户|子用户).{0,16}(?:新建|创建|被创建|异常|删除|禁用|莫名其妙|多出来|增加|注册)|(?:ram|访问控制).{0,20}(?:增加|多出|多出来|新建|创建|莫名其妙).{0,8}(?:一个)?(?:用户|子账号|子账户)|(?:增加|多出|多出来|新建|创建|注册).{0,6}(?:了)?(?:一个)?(?:ram\s*用户|子账号|子账户|子用户)|(?:短信|告警|系统).{0,20}(?:注册|创建|新增).{0,4}用户.{0,12}(?:没操作|非本人|未操作|不是我)|(?:sts|ststoken|临时凭证).{0,12}(?:角色|凭证|轮换|撤销|泄露|排查)|(?:ram\s*角色).{0,10}(?:sts|临时凭证|泄露)|账号.{0,8}(?:被盗|异常|被盗刷|被盗用)|(?:被盗刷|盗刷|被盗用).{0,10}(?:资源|余额|账号|费用|服务器|实例)|(?:非正常|不是正常|非本人|未授权).{0,10}(?:创建|操作|调用|资源)|(?:用户|账号).{0,6}注册.{0,4}来源|注册来源|查询.{0,4}(?:用户|账号).{0,4}来源|(?:访问控制|ram).{0,40}(?:账户|用户|账号)|(?:账号|账户).{0,16}扫描.{0,12}(?:ecs|资源)|(?:谁|怎么).{0,4}创建.{0,8}(?:用户|账号|子账号|ram|raw)|创建.{0,4}一个.{0,4}(?:raw|ram|子)?用户|(?:有人登录.{0,20}(?:创建|做了什么|创建的什么)|他们创建|创建.{0,6}了?什么|accesskey.{0,6}被?风控|风控.{0,6}(?:解禁|解封|解除)|accesskey.{0,8}(?:限制|解禁|解封)|凭据.{0,6}(?:被?窃取|泄露)|被.{0,4}凭据.{0,4}窃取|(?:账户|账号|用户).{0,8}(?:如何|怎么|为何).{0,4}创建|创建.{0,8}(?:最高权限|高权限)(?:账号|账户|子账号)|最高权限.{0,4}(?:账号|账户)|(?:ack|集群).{0,12}(?:ram\s*角色|角色).{0,8}(?:恶意|异常|获取)|sts\s*token.{0,12}(?:获取|泄露|被盗|排查)|临时凭证.{0,12}获取|ram.{0,6}(?:子用户|用户|角色).{0,8}(?:添加|创建|策略)|操作审计.{0,12}createuser|接口.{0,4}创建.{0,8}用户|每天都有添加|(?:key|appkey).{0,12}(?:在哪里有使用|在哪里使用|泄漏|泄露)|(?:不是本人|不是我).{0,8}(?:操作|登录).{0,20}(?:dns|删除|短信)|删除了.{0,6}dns|被黑了?吗))", t)),
    "ransom_encrypt": lambda t: bool(re.search(r"(?<!防)勒索|被加密|加密.{0,6}(文件|数据|恢复|了)|解密|数据.{0,6}被封锁|被黑.{0,15}(备份|恢复)|没有备份.{0,10}恢复|被入侵.{0,10}恢复", t)),
    "reinfect_recurrence": lambda t: bool(re.search(r"反复.{0,6}(感染|中毒|告警|出现)|复发|又.{0,4}(感染|中毒|出现|有)|清理不掉|删了又有|再次告警", t)),
    "intrusion_investigation": lambda t: bool(re.search(r"被攻击|被入侵|入侵调查|矿池.{0,6}通信|数据.{0,6}被封锁|遭受.{0,6}攻击|被黑", t)),
    "cross_product_object": lambda t: bool(re.search(r"waf|云防火墙|ddos|堡垒机|sls|数据安全中心|cdn|slb|ssl|证书|dns|云解析|nessus", t)),
    "falsepos_claim": lambda t: bool(re.search(r"误报|假阳性|不是病毒|正版.{0,8}(报|告警|蠕虫)|申诉|冤枉", t)),
    "ransom_capacity": lambda t: bool(re.search(r"防勒索.{0,8}(容量|策略|备份|失败)|备份容量|备份策略|扩容|file_cache_no_space", t)),
    "botnet_attack": lambda t: bool(re.search(r"对外攻击|肉鸡|僵尸网络|被通报|外联|出方向|发起攻击", t)),
    "no_fix": lambda t: bool(re.search(r"(应急漏洞|应用漏洞|web-cms).{0,10}(一键修复|无|不支持|手动|没有)|无一键修复|不支持一键修复|一键修复.{0,6}(没有|无|入口|不支持)", t)),
    "auth_quota": lambda t: bool(re.search(r"授权数|配额|超配|自动绑定|解绑|授权.{0,6}绑定|绑定.{0,6}授权|核数.{0,6}授权", t)),
    "arrears_suspend": lambda t: bool(re.search(r"欠费.{0,8}(停机|停服|状态|停)|停机.{0,8}(欠费|停服)|因欠费|结清欠费|延停|欠费.{0,4}恢复|欠费.{0,4}充值", t)),
    "tamper_hack": lambda t: bool(re.search(r"被黑|篡改|暗链|黑链|跳转|title被改|赌博|色情|webshell|后门", t)),
    "brute_force": lambda t: bool(re.search(r"暴破|暴力破解|爆破|账号锁定|安全组.{0,6}(暴露|开放)|端口.{0,6}暴露|ssh.{0,6}(暴破|破解)|rdp.{0,6}(暴破|破解)", t)),
    "dengbao_material": lambda t: bool(re.search(r"等保|等级保护|测评|资质|渗透测试报告|合规材料|安全证书", t)),
    "agentic_billing": lambda t: bool(re.search(r"agentic|无代理检测|ai全盘|攻击面管理|ai平行沙箱", t))
        and bool(re.search(r"扣费|账单|计费|费用|收费|多少钱|单价|定价|明细|升级", t)),
    "consequence_query": lambda t: bool(re.search(r"隔离|查杀|结束进程|封ip|加白|标记|阻断|处置|处理告警|去处理|处理按钮|告警处理", t))
        and bool(re.search(r"影响|后果|回滚|恢复|中断|可逆|会怎样|会不会|还能|风险|范围", t)),
    "baseline_item": lambda t: bool(re.search(r"弱口令|基线检查|检查项|合规项|cspm|态势管理|安全基线|基线整改|整改", t)),
    "log_object": lambda t: bool(re.search(r"日志分析|日志投递|日志服务|sls|sas-log|日志存储|日志留存|日志检索|日志溯源|日志.{0,4}投递|投递.{0,4}日志|检索.{0,4}日志|日志.{0,8}溯源", t)),
    "elastic_overage": lambda t: bool(re.search(r"弹性防护|弹性额度", t))
        or (bool(re.search(r"超量|超出.{0,8}(额度|包年|套餐|授权|核数|台数)", t)) and bool(re.search(r"额度|包年包月|按量|扣费|费用|账单", t))),
    "bill_attribution": lambda t: bool(re.search(r"不是云安全中心|不是安全中心|不属于云安全|账单归属|归属哪个产品|别的产品|不是这个产品|产品归属", t))
        or (bool(re.search(r"账单|扣费|费用|计费", t)) and bool(re.search(r"云备份|hbr|oss|快照|云防火墙|waf", t)))
        or bool(re.search(r"ecs.{0,8}(停|关|释放).{0,12}(扣费|计费|费用|账单)", t)),
    "region_view": lambda t: bool(re.search(r"看不到|没有|为空|找不到|不显示|没数据", t))
        and bool(re.search(r"告警|资产|列表", t))
        and bool(re.search(r"地域|region|区域|视图|切换|中国内地|非中国内地|资产列表|告警列表", t)),
    "rasp_defense": lambda t: bool(re.search(r"rasp|应用防护|主动防御|立即防护|实时防护|防护分组|alihips", t))
        and not (bool(re.search(r"zhudongfangyu", t)) and not re.search(r"rasp|应用防护|立即防护|实时防护|防护分组", t)),
    "notify_asset": lambda t: bool(re.search(r"短信|通知|邮件|站内信|钉钉|告警通知", t))
        and bool(re.search(r"哪台|实例|资产|标识|找不到|备注名|主机名|不知道", t)),
    "auto_renew_request": lambda t: bool(re.search(r"自动续费|自动续订|取消续费|取消自动续费|资源续订|续费成功|续费订单|按年付|续订.*(?:退|取消|关闭)", t)),
    "multi_product_billing": lambda t: (
        bool(re.search(r"费用|扣费|账单|计费|后付费|支出", t))
        and (
            len(set(re.findall(r"edr|防勒索|日志存储|日志", t, re.I))) >= 2
            or (bool(re.search(r"edr|防勒索|日志存储|日志", t, re.I))
                and bool(re.search(r"分别|各自|多产品|多个后付费|多笔费用|按产品|账单|明细|额外费用|其他后付费", t, re.I)))
            or (bool(re.search(r"edr|防勒索|日志存储|日志", t, re.I))
                and bool(re.search(r"关闭|停用|取消", t)))
        )
    ),
    "scan_task_failure": lambda t: bool(re.search(r"(?:扫描任务|查杀任务|自动扫描|病毒查杀).{0,12}(?:失败|超时)|处理策略异常|错误码\s*[:：]?\s*500|批量.{0,10}(?:清除|查杀).{0,8}(?:失败|未能完成)", t)),
    "file_provenance": lambda t: bool(
        re.search(r"(?:文件|进程|路径).{0,18}(?:系统自带|系统文件|自带|植入|黑客|病毒伪装|阿里云.{0,4}(?:防护|服务|进程)|白骑士)"
                  r"|(?:系统自带|系统文件|植入|黑客|病毒伪装|阿里云.{0,4}(?:防护|服务|进程)|白骑士).{0,18}(?:文件|进程|路径)"
                  r"|系统文件.{0,8}(?:篡改|告警|异常|可疑)", t)
    ),
    "ack_role_sts": lambda t: bool(re.search(r"(?:ack|集群).{0,14}(?:ram\s*角色|角色)|(?:ram\s*角色|sts|sts\s*token|临时凭证).{0,14}(?:获取|泄露|盗用|异常|轮换)", t, re.I)),
    "public_coverage_trial": lambda t: (
        not bool(re.search(r"查杀|病毒|木马|隔离|扫描任务|文件归属", t))
        and bool(re.search(r"漏洞|cve|漏洞管理|公开漏洞", t, re.I))
        and bool(re.search(r"所有|全部|覆盖|试用|试用版|能查到|查得到|看全部|支持扫描|支持检测|"
                           r"扫描哪些|扫哪些|哪些漏洞|能扫描|能扫到|能检出|镜像安全扫描|"
                           r"修复漏洞次数|漏洞.*(?:次数|额度|范围|哪些)|导出.*漏洞", t, re.I))
    ),
}



# 防跨域：裸“没有使用/未使用/未开通”等短语不能单独把漏洞/恶意代码对话劫持到 billing。
_BILLING_CONTEXT_RE = re.compile(r"云安全|安全中心|费用|扣费|扣款|扣钱|账单|计费|收费|续费|按量|付费|免费|订阅|订购|开通|关闭|退订|欠费")
_BILLING_STRONG_RE = re.compile(r"费用|扣费|扣款|扣钱|账单|计费|收费|续费|欠费|退款|退费|自动续费")
_ACTIONSCOPE_RE = re.compile(r"查杀|病毒|木马|隔离|扫描|删除.{0,6}(?:文件|病毒)|漏洞|防篡改")
_UNEXPECTED_ACTIVATION_RAW = PREDICATES["unexpected_activation"]


def _unexpected_activation_guarded(t):
    if not _UNEXPECTED_ACTIVATION_RAW(t):
        return False
    if re.search(r"没有使用|未使用|没使用|没有开通|未开通|没开通|没开过|没有开过", t) and not _BILLING_CONTEXT_RE.search(t):
        return False
    # “没有购买云安全中心 + 能手动删除/查杀吗”是处置能力咨询，不是计费投诉，
    # 没有强计费词时不得把 malware/vuln 场景劫持到 billing。
    if _ACTIONSCOPE_RE.search(t) and not _BILLING_STRONG_RE.search(t):
        return False
    return True


PREDICATES["unexpected_activation"] = _unexpected_activation_guarded

def semantic_eval(name, text):
    """派发前须满足该子场景的全部语义条件；返回 (满足?, 缺哪些, 置信)。"""
    req = SUBSCENES[name].get("semantic_requires") or []
    missing = [p for p in req if not PREDICATES.get(p, lambda t: False)(text)]
    # 禁止谓词：命中即不得派发（防跨域召回把功能故障单误派到咨询场景，经验 ）
    forbidden = [p for p in (SUBSCENES[name].get("semantic_forbids") or [])
                 if PREDICATES.get(p, lambda t: False)(text)]
    if forbidden:
        return False, missing + ["FORBIDDEN:" + p for p in forbidden], "low"
    strong = any(s.lower() in text for s in SUBSCENES[name].get("strong", []))
    conf = "high" if (not missing and strong) else ("medium" if not missing else "low")
    return not missing, missing, conf


def semantic_dispatch(candidates, text, first_question=None):
    """candidates 为词法召回结果（只建议）。派发须过语义条件；歧义→pending_main＋澄清。"""
    passed = []
    for spec, tokn, name, tok in candidates:
        ok, missing, conf = semantic_eval(name, text)
        passed.append({"scene": name, "lexical_spec": spec, "token_hits": tok,
                       "semantic_ok": ok, "missing_predicates": missing, "confidence": conf})
    usable = [c for c in passed if c["semantic_ok"]]
    fq = (first_question or "").lower()
    # 主意图以首问为准：首问命中者优先，其次置信度，其次 specificity
    # （经验 ：OCR 菜单含"找不到/入口"把 specificity 13 的关闭入口场景压过首问的 T+1）
    def in_fq(c):
        return 0 if any(t.lower() in fq for t in SUBSCENES[c["scene"]]["tokens"]) else 1

    def strong_in_fq(c):
        # 主意图以首问的**强判别词**为准（经验 ：首问"莫名其妙开通"是强判别，
        # "试图充值关闭"只是普通 token，全文后续轮的 T+1 强词不得压过首问主诉）
        return 0 if any(s.lower() in fq for s in SUBSCENES[c["scene"]].get("strong", [])) else 1

    usable.sort(key=lambda c: (strong_in_fq(c), in_fq(c),
                               0 if c["confidence"] == "high" else 1, -c["lexical_spec"],
                               -len(c.get("token_hits") or [])))
    if not usable:
        # 单候选＋strong token 命中＋无竞争 → 允许**带假设派发**，但须记录缺失谓词并在答案里明示假设。
        # 依据：词法仍不作派发依据，派发依据是"唯一候选且高判别力token"这一语义条件；
        # 多候选或无 strong 时仍不派发（不猜域）。
        # 带假设派发也须尊重禁止谓词：被 FORBIDDEN 的候选不得靠 strong token 复活
        strong_sole = [c for c in passed
                       if not any(str(m).startswith("FORBIDDEN:") for m in c["missing_predicates"])
                       and any(s.lower() in text for s in SUBSCENES[c["scene"]].get("strong", []))]
        if len(strong_sole) == 1:
            c = strong_sole[0]
            return {"dispatch": c["scene"], "basis": "rule_semantic_assumed", "confidence": "medium",
                    "candidates": passed, "pending_main": False, "model_path_used": False,
                    "assumption_missing_predicates": c["missing_predicates"],
                    "reason": "唯一候选且 strong token 命中 → 带假设派发，答案须明示该假设；缺失谓词已留痕"}
        return {"dispatch": None, "basis": "no_candidate_passed_semantic", "candidates": passed,
                "pending_main": bool(passed),
                "reason": "词法有候选但语义条件不全且非唯一强候选 → 不派发，先澄清（不得猜域）"}
    top_hits = len(usable[0].get("token_hits") or [])
    second_hits = len(usable[1].get("token_hits") or []) if len(usable) > 1 else 0
    lexically_dominant = top_hits >= 2 and top_hits >= max(2, second_hits * 2)
    if len(usable) > 1 and usable[0]["confidence"] != "high" and \
            usable[0]["lexical_spec"] - usable[1]["lexical_spec"] <= 2 and not lexically_dominant:
        return {"dispatch": None, "basis": "ambiguous", "candidates": passed, "pending_main": True,
                "reason": "两候选置信接近且证据强度接近 → pending_main＋澄清，不猜域"}
    top = usable[0]
    return {"dispatch": top["scene"], "basis": "rule_semantic", "confidence": top["confidence"],
            "candidates": passed, "pending_main": False,
            "model_path_used": False,
            "reason": "词法召回候选 → 语义条件全满足 → 派发（词法本身不作派发依据）"}
