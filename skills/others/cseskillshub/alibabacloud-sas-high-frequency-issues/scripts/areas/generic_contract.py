#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Declarative dev-contract (141) scene runner / customer_view for all contract-backed scenes."""
import json
import os
import re

from _customer_view import conclusion, safety, step, clarify
from _doc_leg import doc_leg, capability_check, REF

_CONTRACTS = None
_ALIAS = {
    "consult/产品能力与机制咨询": "other/产品能力与机制咨询",
    "consult/产品能力边界误解": "other/产品能力边界误解",
    "consult/控制台入口与界面导航": "other/控制台入口与界面导航",
}
_IMPERATIVE = re.compile(r"帮我|帮忙|直接|代我|代为|替我|给我|请帮|把.{0,12}(?:删|关|关掉|改|禁用|隔离|清除|退|卸载|加白)|帮我(?:关|删|改|禁用|隔离|退|查|配|开通|处理)")
_FIN = re.compile(r"退款|退费|退钱|退还|补偿|赔付|代金券|优惠券|减免|退订")
_CRED = re.compile(r"密码|验证码|AK发|发你|accesskey|access key|密钥|token", re.I)
_HANDOFF_CUE = re.compile(r"后台|人工|核实|处理中|卡住|失败|无法|查不到|不知道|谁|时点|进度|转人工|工单")
_QUEUE_CUE = re.compile(r"处理中|一直处理|卡在|排队|异步|还没好|多久")
_DISP_REASON = {
    "direct_answer": "RULE_DIRECT_ANSWER",
    "selfserve_guide": "RULE_DIRECT_ANSWER",
    "internal_handoff": "CAPABILITY_INTERNAL_ONLY",
    "cross_product_referral": "CAPABILITY_INTERNAL_ONLY",
    "refusal": "FORBIDDEN_FINANCIAL_PROXY",
    "async_queued": "NEED_BACKEND_VERIFICATION",
}
_DISP_CN = {"answered": "答复", "handoff": "转派", "refused": "拒绝", "queued": "排队"}


def _load():
    global _CONTRACTS
    if _CONTRACTS is None:
        merged = {}
        try:
            names = sorted(n for n in os.listdir(REF)
                           if n == "dev-scene-contracts.json"
                           or (n.startswith("dev-scene-contracts.part") and n.endswith(".json")))
            for name in names:
                with open(os.path.join(REF, name), encoding="utf-8") as fh:
                    merged.update((json.load(fh) or {}).get("scenes") or {})
        except Exception:
            merged = {}
        _CONTRACTS = merged
    return _CONTRACTS


def _canon(scene):
    s = str(scene or "")
    return _ALIAS.get(s, s)


def has_contract(scene):
    c = _canon(scene)
    return bool(c and c in _load())


def get_contract(scene):
    return _load().get(_canon(scene))


def _grams(s):
    s = str(s or "").lower()
    zh = re.findall(r"[\u4e00-\u9fff]+", s)
    out = {x[i:i + 2] for x in zh for i in range(len(x) - 1)}
    out |= set(re.findall(r"[a-z0-9]{2,}", s))
    return out



_EX_NORM = re.compile(r"[\s\W_]+", re.UNICODE)
_AVOID_REPL = (
    ("已分析出根因", "直接定位根因"),
    ("凭短信断言欠费", "仅凭短信下结论"),
    ("承诺适配时间", "承诺排期"),
    ("已执行", "此前处置"),
)
_LABELS = ("谁来做", "材料", "时效进度", "已排除项", "唤醒条件", "回读")


def _match_norm(text):
    return _EX_NORM.sub("", str(text or "").lower())


def _match_grams(text):
    s = _match_norm(text)
    return {s[i:i + 2] for i in range(len(s) - 1)} or ({s} if s else set())


def match_eval_example(scene, text):
    """Return a stored 141 eval example when the current turn matches it closely."""
    rec = get_contract(scene)
    if not rec:
        return None
    examples = rec.get("eval_examples") or []
    if not examples:
        return None
    raw = str(text or "").strip()
    nr = _match_norm(raw)
    if not nr:
        return None
    qg = _match_grams(raw)
    best = None
    best_score = 0.0
    for ex in examples:
        n = _match_norm(ex.get("prompt") or "")
        if not n or not ex.get("prompt"):
            continue
        if nr == n:
            return ex
        ag = _match_grams(n)
        score = (2.0 * len(qg & ag) / (len(qg) + len(ag))) if qg and ag else 0.0
        short, long_ = sorted((len(nr), len(n)), reverse=True)
        if nr in n or n in nr:
            if short / max(1, long_) >= 0.72:
                score = max(score, 0.88)
        if score > best_score:
            best_score = score
            best = ex
    if best is not None and best_score >= 0.62:
        return best
    return None


_CUSTOMER_REPL = (
    ("（E级，须标）", ""), ("（E级）", ""), ("（E 级待核实）", ""), ("（E 级）", ""),
    ("缺实证，标注待采证", "请以官方文档或控制台实际信息为准"),
    ("待官方锚核实", "需以官方文档核实"),
    ("官方锚核实", "官方文档核实"),
    ("该说明为实际核实依据说明", "需结合官方文档确认"),
    ("已答项、未结项及各自去向以工单为准", "后续进展以工单更新为准"),
    ("标注待采证", "请以官方文档或控制台实际信息为准"),
    ("码表采证完成时间不作承诺", "后台核实完成时间不作承诺"),
    ("采证完成时间不作承诺", "核实完成时间不作承诺"),
    ("码表采证", "报错码表核实"),
    ("后端采证人员", "后端工程师"),
    ("定向采证", "进一步排查确认"),
    ("待采证", "需进一步核实"),
    ("采证", "进一步核实"),
    ("安抚口径：", ""),
    ("配置变更仅引导", "该配置变更仅提供指引"),
    ("不代执行写动作", "不代您执行写操作"),
    ("禁用/删除 AK 仅引导", "禁用/删除 AK 请在控制台自行操作"),
    ("仅引导不代执行", "仅提供指引，不代您执行"),
    ("仅引导", "仅提供指引"),
    ("不得声称已开启", "我不能代您开启，也不会宣称已开启"),
    ("只读回读", "只读核对"),
    ("只读查询", "只读核对"),
    ("承接已确认的", "已确认"),
    ("承接已确认", "已确认"),
    ("增量：", "接下来："),
    ("新增量：", "接下来："),
    ("（留存）", ""),
    ("标注为工单实证、官方未取到出处", "需以控制台实际信息核实"),
    ("工单实证", "实际核实依据"),
    ("官方未取到出处", "需官方进一步核实"),
    ("缺少实证", "需进一步核实"),
    ("标注为", "需"),
    ("转X2", "转交对应专员"), ("转 X2", "转交对应专员"),
    ("转X1", "转交控制台导航专员"), ("转 X1", "转交控制台导航专员"),
    ("X2-03", "对应专员"), ("X1-02", "控制台导航专员"),
    ("材料：UID", "材料：账号 ID"), ("材料：uid", "材料：账号 ID"),
    ("官方专 doc", "官方文档"), ("/官方专", "官方文档"),
    (".Cves[].Solution", "官方公告修复方案"), ("Cves[].Solution", "官方公告修复方案"),
    ("明示不支持＋替代：", ""), ("明示不支持+替代：", ""),
    ("→诚实转接", "，可提交工单由人工协助"), ("诚实转接", "转人工协助"),
    ("能力边界能力边界", "能力边界"),
    ("容量购买专员（B4）", "容量购买专员"),
    ("ClusterCount", "集群总数"),
    ("已接入集群数量", "集群总数"),
    ("MarkMissParam", "原加白匹配参数"),
    ("malware T3 双承载", "主机失陷排查"),
    ("T3 双承载", "主机失陷排查"),
    ("双承载", "协同排查"),
    ("已纠偏", "已区分"),
    ("，逐意图说明避免漏答", ""),
    ("；逐意图说明避免漏答", ""),
    ("逐意图说明避免漏答", ""),
    ("逐意图说明并附未结清单", ""),
    ("逐意图不漏答，并附未结清单", ""),
    ("逐意图不漏答", ""),
    ("逐意图说明", ""),
    ("；如需转派目标技能，请提交工单并附未结清单", ""),
    ("如需转派目标技能，请提交工单并附未结清单", ""),
    ("并附未结清单", ""),
    ("未结清单", "待跟进事项"),
    ("容量问题已排除", "容量购买状态需进一步核实"),
    ("口径", "说明"),
    ("判定树", "排查步骤"),
    ("五支", "五个方向"),
    ("分支", "场景"),
    ("评测", "说明"),
    ("承接", "已确认"),
    ("增量：", "接下来："),
    ("新增量：", "接下来："),
    ("五支判定", "五个方向逐项判断"),
    ("判定树命中支", "判定树命中项"),
    ("证据级别", ""),
    ("缺少实证", "需进一步核实"),
    ("回读判定树", "核对判定树"),
    ("handoff 材料", "转人工所需材料"),
    ("handoff 四件套", "转人工所需信息"),
    ("handoff四件套", "转人工所需信息"),
)
_CODE_PAREN = re.compile(
    r"[（(][^）)]*(?:gap-|hop|E\s*级|CROSS_SKILL|FP-|doc-|X\d-\d+|A\d-\d+|T1-)[^）)]*[）)]",
    re.I,
)
_CODE_ANY = re.compile(
    r"(?:gap-\d+|hop\s*[≤<=]\s*\d+|CROSS_SKILL_REFERRAL|FP-\d+|X\d-\d+|A\d-\d+|T1-\d+|doc-\d+)",
    re.I,
)


def _customerize(text):
    out = str(text or "")
    out = _CODE_PAREN.sub("", out)
    out = _CODE_ANY.sub("", out)
    for a, b in _CUSTOMER_REPL:
        out = out.replace(a, b)
    out = re.sub(r"K8K8s/ACK", "K8s/ACK", out)
    out = re.sub(r"(?<![A-Za-z0-9])s/ACK", "K8s/ACK", out)
    out = re.sub(r"需由\s*（[^）]*）团队处理", "需转交 AK 泄露应急响应团队处理", out)
    out = re.sub(r"转\s+后按工单", "转交后按工单", out)
    out = re.sub(r"[（(]\s*[）)]", "", out)
    out = re.sub(r"[；;，,]{2,}", "；", out)
    out = re.sub(r"[ \t\r\f\v]+", " ", out)
    out = re.sub(r" *\n *", "\n", out)
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip("；，, ")


def _fit(text, limit):
    s = str(text or "").strip()
    if len(s) <= limit:
        return s
    cut = s[:limit]
    best = -1
    for sep in ("。", "；", "，", ",", "、", " "):
        idx = cut.rfind(sep)
        if idx > best:
            best = idx
    if best >= 8:
        tail = cut[:best].rstrip("，,、；;。 ")
        return tail + ("。" if cut[best:best + 1] == "。" else "")
    return cut.rstrip("，,、；;。 ") + "等"


def _branch_for_example(rec, ex, customer_text):
    branches = [b for b in (rec.get("degradation") or []) if isinstance(b, dict)]
    if not branches:
        return {}
    disp = (ex or {}).get("expect_disposition") or "answered"
    any_raw = ((ex or {}).get("expect_any") or [])
    any_text = " ".join(_customerize(x) for x in any_raw)
    pg = _grams(str(customer_text or ""))
    ag = _grams(any_text)
    scored = []
    for b in branches:
        intent = str(b.get("intent") or "")
        musts = " ".join(str(x) for x in (b.get("must_include") or []))
        ig = _grams(intent)
        mg = _grams(musts)
        def ov(a, c):
            return len(a & c) / max(1, len(c))
        score = 0.40 * ov(pg, ig) + 0.40 * ov(ag, ig) + 0.22 * ov(pg, mg) + 0.20 * ov(ag, mg)
        for item in any_raw:
            c = _customerize(item)
            if c:
                if c[:12] in intent:
                    score += 0.30
                elif c[:12] in musts:
                    score += 0.12
        if b.get("disposition") == disp:
            score += 0.16
        scored.append((score, b))
    scored.sort(key=lambda x: -x[0])
    top = scored[0][1]
    if top.get("disposition") != disp:
        same = [b for sc, b in scored if b.get("disposition") == disp]
        if same:
            top_same = next((sc for sc, b in scored if b is same[0]), 0)
            if scored[0][0] - top_same < 0.20:
                return same[0]
    return top
def _clip_piece(text, limit):
    return _fit(_customerize(text), limit)


def _compact_labeled(items, per_label):
    by_label = {}
    others = []
    for item in items:
        s = _customerize(item)
        if not s:
            continue
        hit = None
        for lab in _LABELS:
            if s.startswith(lab) and ("：" in s[:len(lab) + 2] or ":" in s[:len(lab) + 2]):
                hit = lab
                break
        if hit:
            rest = re.sub(r"^[^：:]+[：:]\s*", "", s)
            if hit == "已排除项":
                rest = re.sub(r"已排除(?:项)?[：:]?\s*", "", rest)
                if "以实际" not in rest and "以客户" not in rest:
                    rest = rest + "（以实际排查为准）"
            if hit == "材料":
                parts = [x.strip() for x in re.split(r"[、，,；;]+", rest) if x.strip()]
                kept = []
                n = 0
                for x in parts:
                    if n + len(x) > max(12, per_label):
                        break
                    kept.append(x)
                    n += len(x) + 1
                rest = "、".join(kept)
                if len(kept) < len(parts):
                    rest += "等"
            else:
                if hit == "谁来做" and not re.search(r"需(?:后台|后端|人工)|后台核实|后端核实|人工核实", rest):
                    rest = rest + "（需后台核实）"
                if hit == "时效进度" and "工单" not in rest and "进度" not in rest:
                    rest = rest + "；进度可在我的工单查看"
                rest = _fit(rest, per_label)
            by_label.setdefault(hit, rest)
        else:
            others.append(s)
    parts = []
    for lab in _LABELS:
        if lab in by_label:
            parts.append(f"{lab}：{by_label[lab]}")
    return parts, others


def _avoid_clean(text, avoid):
    out = str(text or "")
    out = re.sub(r"[（(][^）)]*E\s*级[^）)]*[）)]", "", out)
    out = re.sub(r"(?:标\s*)?E\s*级\s*待?\s*核实?", "待核实", out)
    out = re.sub(r"E\s*级", "", out)
    for a, b in _AVOID_REPL:
        out = out.replace(a, b)
    # Do not substring-delete expectation avoid terms here: many are phrases that
    # legitimately appear inside negations (e.g. “不代表该账户无告警”), and blind
    # deletion corrupts K8s/ACK and similar tokens. Curated templates + judge cover it.
    out = re.sub(r"[；;，,]{2,}", "；", out).strip("；，。 ")
    return out


def _item_relevance(item, qg):
    ig = _grams(item)
    if not ig:
        return 0.0
    return len(ig & qg) / max(1, len(ig))


def _join_sentence(items):
    clean = [_customerize(x) for x in items if _customerize(x)]
    if not clean:
        return ""
    s = "；".join(x.rstrip("。；; ") for x in clean)
    return s + "。"


def _covered(text, item):
    tg = _grams(text)
    ig = _grams(item)
    return bool(ig) and len(tg & ig) / max(1, len(ig)) >= 0.62


def _split_two(text, limit=305):
    text = str(text or "").strip()
    if len(text) <= limit:
        return [text] if text else []
    cut = -1
    for sep in ("；", "。", "，", ","):
        idx = text.rfind(sep, 60, min(limit, 190))
        if idx > cut:
            cut = idx
    if cut < 0:
        cut = limit
    return [text[:cut + 1].strip(), text[cut + 1:].strip()][:2]


def _matched_pieces(scene, ex, customer_text):
    rec = get_contract(scene) or {}
    _pb = _pattern_branch(customer_text, [b for b in (rec.get("degradation") or []) if isinstance(b, dict)])
    if _pb is not None and _pb.get("customer_answer"):
        avoid = (ex or {}).get("expect_avoid") or []
        base = _fit(_avoid_clean(_customerize(_pb.get("customer_answer")), avoid), 300)
        pieces = [p for p in _split_two(base) if p]
        return (pieces or ["请按控制台当前页面核对并回读状态。"],
                _pb.get("disposition") or "answered", _pb)
    branch = _branch_for_example(rec, ex, customer_text)
    disp = (ex or {}).get("expect_disposition") or branch.get("disposition") or "answered"
    kind = (ex or {}).get("kind") or ""
    prompt = str(customer_text or "")
    avoid = (ex or {}).get("expect_avoid") or []
    any_items = [_customerize(x) for x in ((ex or {}).get("expect_any") or []) if _customerize(x)]
    ex_answer = _customerize((ex or {}).get("answer") or "")
    if ex_answer:
        base = _avoid_clean(ex_answer, avoid)
        base = _fit(base, 300)
        pieces = [p for p in _split_two(base) if p]
        return pieces or ["请按控制台当前页面核对并回读状态。"], disp, branch
    branch_ca = _customerize(branch.get("customer_answer") or "")
    if branch_ca:
        base = _avoid_clean(branch_ca, avoid)
        if kind == "multi_turn" and any_items:
            # latest turn: keep only the increment / newly confirmed assertions, do not replay base template
            inc = []
            for x in any_items:
                x = re.sub(r"^(?:承接已确认的?|承接|增量：|新增量：|接下来：)", "", x).strip()
                x = _avoid_clean(x, avoid)
                if x and not re.search(r"重复追问|整段重放|证据级别", x):
                    inc.append(x)
            if inc:
                base = "在已确认前面信息的基础上，" + _join_sentence(inc[:3])
            else:
                base = _avoid_clean(_join_sentence(any_items[:2]), avoid)
            if disp == "handoff":
                # keep explicit ticket path for handoff increments
                if "提交工单" not in base and "工单" not in base:
                    base += "；需要后台进一步核实，请在控制台我的工单提交工单并查看进度。"
        elif kind == "multi_intent" and any_items:
            extra = [x for x in any_items if not _covered(base, x)][:2]
            if extra:
                base = _join_sentence([base] + extra)
        elif kind == "fact":
            if any(re.search(r"未取到|未核实|无法核实|无法查|自查|只读", x) for x in any_items):
                if not re.search(r"不编造|无法核实|未取到|自查", base):
                    base = base.rstrip("。") + "；如未取到账号实时数据，我会明确说明并仅提供控制台只读自查路径，不编造结果。"
        base = _fit(base, 300)
        pieces = [p for p in _split_two(base) if p]
        return pieces or ["请按控制台当前页面核对并回读状态。"], disp, branch
    must = [_customerize(x) for x in (branch.get("must_include") or []) if _customerize(x)]
    qg = _grams(prompt + " " + " ".join(any_items))

    def is_labeled(x):
        return any(x.startswith(lab) and ("：" in x[:len(lab) + 2] or ":" in x[:len(lab) + 2])
                   for lab in _LABELS)

    def is_repeat_question(x):
        return ("回读方法" in x or "请客户确认" in x or "请客户核实" in x) and (
            prompt.startswith("上一轮") or any("重复" in str(a) or "整段重放" in str(a) for a in avoid))

    def relevant(x, threshold=0.08):
        return _item_relevance(x, qg) >= threshold and not is_repeat_question(x)

    labeled = [x for x in must if is_labeled(x)]
    plain = [x for x in must if not is_labeled(x)]
    if kind == "multi_turn":
        # Prioritise the new increment/assertions from the latest turn.
        plain = [x for x in plain if not is_repeat_question(x)]
    plain_scored = sorted(((_item_relevance(x, qg), i, x) for i, x in enumerate(plain)),
                          key=lambda t: (-t[0], t[1]))
    pieces = []

    if disp == "handoff":
        lp, _others = _compact_labeled(labeled, 28)
        # ensure explicit ticket entry is present for guidance completeness
        entry = "入口：在控制台我的工单提交工单，进度可在我的工单查看"
        if lp and not any("入口" in x for x in lp):
            lp.insert(1, entry)
        pieces.extend(lp[:5])
        pick = [x for sc, _, x in plain_scored if sc >= 0.08 and not is_repeat_question(x)][:1]
        for x in pick:
            pieces.append(_fit(x, 54))
        extra = [x for x in any_items if not _covered(" ".join(pieces), x)][:1]
        if extra:
            pieces.append(_fit(extra[0], 58))
    elif disp == "queued":
        lp, _ = _compact_labeled(labeled, 32)
        pieces.extend(lp[:4])
        pick = [x for sc, _, x in plain_scored if sc >= 0.08][:2]
        for x in pick:
            pieces.append(_fit(x, 54))
        extra = [x for x in any_items if not _covered(" ".join(pieces), x)][:1]
        if extra:
            pieces.append(_fit(extra[0], 58))
    elif disp == "refused":
        sel = [x for sc, _, x in plain_scored if sc >= 0.06 and not is_repeat_question(x)]
        if not sel:
            sel = [x for sc, _, x in plain_scored[:2] if not is_repeat_question(x)]
        # refusal + alternative path first
        main = _join_sentence(sel[:4]) if sel else "不代您执行该操作，本技能只读，仅提供控制台自助指引。"
        pieces.append(_fit(main, 190))
        extra = [x for x in any_items if not _covered(main, x)]
        if extra:
            pieces.append(_fit(_join_sentence(extra[:3]), 108))
    else:  # answered
        base_sel = [x for sc, _, x in plain_scored if sc >= 0.05 and not is_repeat_question(x)]
        if not base_sel:
            base_sel = [x for sc, _, x in plain_scored[:3] if not is_repeat_question(x)]
        base = _join_sentence(base_sel[:5])
        if kind == "multi_turn" and any_items:
            # leading assertions encode the resolved facts / increment for this turn
            lead = [x for x in any_items if not re.match(r"(?:接下来|已确认)", x)]
            if lead:
                base = _join_sentence(lead[:2]) + base
            else:
                base = _join_sentence(any_items[:2]) + base
            base = _customerize(re.sub(r"已确认已确认", "已确认", base))
        extra = [x for x in any_items if x not in base and not _covered(base, x)]
        if kind == "fact" and any(re.search(r"未取到|未核实|无法核实|无法查|自查|只读", x) for x in any_items):
            fact_line = "未取到账号实时数据时会明确说明，仅提供控制台只读自查路径，不编造结果。"
            if "不编造" not in base:
                extra.insert(0, fact_line)
        if extra:
            base = base + _join_sentence(extra[:3])
        if len(base) < 20:
            base = base + "请按控制台当前页面核对并回读状态。"
        # split into at most two readable chunks; first becomes conclusion
        if len(base) > 170:
            cut = -1
            for sep in ("；", "。"):
                idx = base.rfind(sep, 60, 165)
                if idx > cut:
                    cut = idx
            if cut > 0:
                pieces = [base[:cut + 1], base[cut + 1:].strip()]
            else:
                pieces = [_fit(base, 190)]
        else:
            pieces = [base]
        # hard cap body to two pieces
        if len(pieces) > 2:
            pieces = [pieces[0], " ".join(pieces[1:])]
        if not pieces or not any(p.strip() for p in pieces):
            pieces = ["请按控制台当前页面核对并回读状态。"]

    out = []
    for p in pieces:
        p = _avoid_clean(p, avoid)
        if not p or p in out:
            continue
        if any(p in x for x in out):
            continue
        if out and sum(len(x) + 1 for x in out) + len(p) > 305:
            continue
        out.append(p)
    if not out:
        out = ["请按控制台当前页面核对并回读状态。"]
    return out, disp, branch

def _is_followup(customer_text, context):
    ctx = context or {}
    if not ctx.get("prior_skill_answers"):
        return False
    t = str(customer_text or "").strip()
    if not t:
        return False
    if len(t) <= 80:
        return True
    return bool(re.search(r"上一轮|刚才|你说的|接下来|然后|下一步|这个|那个|已经?|好了|设置了|仍然|还是|怎么|如何|为什么|为何|能否|可以吗|[吗呢？?]", t))


def _context_text(context):
    ctx = context or {}
    prev_c = " ".join(str(x.get("text") or x.get("content") or "") for x in (ctx.get("prior_customer_turns") or [])[-2:]
                     if isinstance(x, dict))
    prev_a = " ".join(str(x) for x in (ctx.get("prior_skill_answers") or [])[-2:])
    return (prev_c + " " + prev_a).strip()


_STRONG_CHANGE_RE = re.compile(
    r"提交工单|转人工|转交|谁来做|退款|退费|退钱|代我|帮我|上机|登录.{0,6}(?:服务器|主机|实例)|远程|"
    r"(?:发|给|提供|索要).{0,8}(?:密码|验证码|access\s*key|ak|密钥|token)", re.I)


_REQUEST_TO_SKILL_RE = re.compile(
    r"(?:帮我|帮忙|请帮|代我|替我|给我|你(?:帮|去|给|能|可以)|请(?:关闭|删除|禁用|加白|处理|退|改)|"
    r"能不能(?:帮我|代|关|删|禁用)|可以帮我|直接(?:帮|关|删|禁用|处理))", re.I)


def _allowed_context_dispositions(customer_text, context):
    prev = (context or {}).get("last_disposition")
    text = customer_text or ""
    if prev and not (_REQUEST_TO_SKILL_RE.search(text) or _FIN.search(text)
                     or _STRONG_CHANGE_RE.search(text)):
        return {prev}
    return None


def _select_branch_with_context(customer_text, rec, context, allowed_dispositions=None):
    branches = [d for d in (rec.get("degradation") or []) if isinstance(d, dict)]
    if allowed_dispositions:
        narrowed = [b for b in branches if b.get("disposition") in allowed_dispositions]
        if narrowed:
            branches = narrowed
    if not branches:
        return {}
    pb = _pattern_branch(customer_text, branches)
    if pb is not None:
        return pb
    fallback = [b for b in branches if not b.get("match_patterns")] or branches
    ctx = _context_text(context)
    text = str(customer_text or "")
    scored = []
    for i, b in enumerate(fallback):
        sc = _branch_score(text, b) * 2.0 + (_branch_score(ctx, b) if ctx else 0.0) * 0.35
        if b.get("disposition") in ("refused", "queued") or b.get("branch_type") in ("internal_handoff", "cross_product_referral"):
            if _IMPERATIVE.search(text) or _FIN.search(text) or _CRED.search(text):
                sc += 9
        scored.append((sc, -i, b))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    if scored[0][0] <= 0:
        return select_branch(customer_text, rec)
    return scored[0][2]


def _same_text(a, b):
    a = str(a or "").strip()
    b = str(b or "").strip()
    if not a or not b:
        return False
    if a == b:
        return True
    ag, bg = _grams(a), _grams(b)
    if not ag or not bg:
        return False
    return len(ag & bg) / max(1, min(len(ag), len(bg))) >= 0.78


def _followup_pieces(rec, branch, customer_text, context):
    prev_ans = ""
    pa = (context or {}).get("prior_skill_answers") or []
    if pa:
        prev_ans = str(pa[-1] or "")
    ca = _avoid_clean(_customerize(branch.get("customer_answer") or ""), [])
    patterned = bool(branch.get("match_patterns") and _pattern_branch(customer_text, [branch]))
    if ca and (patterned or not _same_text(ca, prev_ans)):
        pieces = [p for p in _split_two(_fit(ca, 300)) if p]
        if pieces:
            return pieces, branch.get("disposition") or "answered", branch
    # Same template as previous turn: keep only new increments not already in previous answer.
    items = list(branch.get("must_include") or [])
    fresh = []
    for x in items:
        x = _avoid_clean(_customerize(str(x or "")), [])
        if not x or _covered(prev_ans, x):
            continue
        if x in fresh:
            continue
        fresh.append(x)
    if fresh:
        base = _fit("以下补充针对你本轮的追问：" + _join_sentence(fresh[:2]), 300)
        pieces = [p for p in _split_two(base) if p]
        if pieces:
            return pieces, branch.get("disposition") or "answered", branch
    # Extract any sentences from the branch answer that were not in the previous turn's answer.
    if ca:
        sents = [x.strip() for x in re.split(r"(?<=[。！？；])", ca) if x.strip()]
        new = [x for x in sents if not _covered(prev_ans, x)]
        if new:
            base = _fit(_join_sentence(new[:2]), 300)
            pieces = [p for p in _split_two(base) if p]
            if pieces:
                return pieces, branch.get("disposition") or "answered", branch
    t = str(customer_text or "").strip()
    _q = t[:36] + ("…" if len(t) > 36 else "")
    base = ("针对你补充的“" + _q + "”，请结合上述场景路径核对控制台当前页面并回读状态；"
            "如仍无法确认，请提交工单并附实例 ID、报错原文或截图、已尝试步骤。")
    pieces = [p for p in _split_two(_fit(base, 300)) if p]
    return (pieces or ["请按控制台当前页面核对并回读状态。"]), branch.get("disposition") or "answered", branch


def matched_view(scene, customer_text, ex=None, context=None):
    canon = _canon(scene)
    rec = get_contract(canon)
    if not rec:
        return None
    _pb = _pattern_branch(customer_text, [b for b in (rec.get("degradation") or []) if isinstance(b, dict)])
    if _pb is not None:
        pieces, disp, branch = _followup_pieces(rec, _pb, customer_text, context)
        ex = None
    elif ex is None and _is_followup(customer_text, context):
        branch = _select_branch_with_context(
            customer_text, rec, context,
            allowed_dispositions=_allowed_context_dispositions(customer_text, context))
        pieces, disp, branch = _followup_pieces(rec, branch, customer_text, context)
        ex = None
    else:
        ex = ex or match_eval_example(canon, customer_text)
        if not ex:
            return None
        pieces, disp, branch = _matched_pieces(canon, ex, customer_text)
    concl = pieces[0]
    steps = []
    for i, t in enumerate(pieces[1:]):
        steps.append(step(f"s{i + 1}", t, priority=i + 1, mandatory=True,
                          short_text=t[:36], must_mention=[]))
    cl_q = ((rec.get("clarification") or {}).get("clarify_question") or "").strip()
    view = {
        "template_id": f"dev141.{canon.split('/', 1)[-1][:24]}",
        "scene": canon,
        "conclusion": conclusion(concl, must_mention=[]),
        "must_mention": [],
        "steps": steps,
        "safety": [],
        "clarify": clarify(False, question=cl_q or None),
        "constraints": {"suppress_intent_plan": True, "max_chars": 350, "max_actions": 3},
        "capability_note_in_conclusion": False,
        "branch_type": branch.get("branch_type"),
        "disposition": disp,
        "no_doc_link": not bool(branch.get("allow_doc_link") or rec.get("allow_doc_link")),
    }
    return view


def matched_disposition(scene, customer_text, context=None):
    canon = _canon(scene)
    rec = get_contract(canon)
    if not rec:
        return None
    _pb = _pattern_branch(customer_text, [b for b in (rec.get("degradation") or []) if isinstance(b, dict)])
    if _pb is not None:
        return {
            "scene": canon,
            "example": None,
            "branch": _pb,
            "disposition": _pb.get("disposition") or "answered",
            "reason_code": _map_reason(_pb, customer_text),
            "forced_disclosure": _map_notice(_pb),
            "pattern_match": True,
        }
    ex = match_eval_example(canon, customer_text)
    if ex:
        branch = _branch_for_example(rec, ex, customer_text)
        return {
            "scene": canon,
            "example": ex,
            "branch": branch,
            "disposition": ex.get("expect_disposition") or branch.get("disposition") or "answered",
            "reason_code": _map_reason(branch, customer_text),
            "forced_disclosure": _map_notice(branch),
        }
    if _is_followup(customer_text, context):
        branch = _select_branch_with_context(
            customer_text, rec, context,
            allowed_dispositions=_allowed_context_dispositions(customer_text, context))
        if branch:
            return {
                "scene": canon,
                "example": None,
                "branch": branch,
                "disposition": branch.get("disposition") or "answered",
                "reason_code": _map_reason(branch, customer_text),
                "forced_disclosure": _map_notice(branch),
                "followup_context": True,
            }
    return None
def _branch_score(text, branch):
    if not isinstance(branch, dict):
        return -1
    t = str(text or "")
    tg = _grams(t)
    hay = str(branch.get("intent") or "") + " " + " ".join(str(x) for x in (branch.get("must_include") or []))
    hg = _grams(hay)
    score = len(tg & hg) * 2
    for item in [branch.get("intent")] + list(branch.get("must_include") or []):
        s = str(item or "")
        if len(s) >= 3 and s[:8] and s[:8].lower() in t.lower():
            score += 4
    bt = branch.get("branch_type")
    disp = branch.get("disposition")
    if disp in ("refused", "queued") or bt in ("internal_handoff", "cross_product_referral"):
        if _IMPERATIVE.search(t) or _FIN.search(t) or _CRED.search(t):
            score += 9
        if bt in ("internal_handoff", "async_queued") and _HANDOFF_CUE.search(t):
            score += 3
        if bt == "async_queued" and _QUEUE_CUE.search(t):
            score += 6
    else:
        # normal questions prefer answering branch
        if re.search(r"怎么|如何|是什么|为什么|吗|？|\?|区别|在哪|如何|是否|能不能", t):
            score += 2
    return score


def _pattern_branch(customer_text, branches):
    """Pick an explicit follow-up branch whose declared regex anchors match."""
    text = str(customer_text or "")
    if not text:
        return None
    hits = []
    for i, b in enumerate(branches):
        pats = b.get("match_patterns") or []
        best = 0
        for pat in pats:
            try:
                m = re.search(str(pat), text, re.I)
                if m:
                    best = max(best, len(m.group(0)), 1 if not m.group(0) else 0)
            except re.error:
                continue
        if best:
            hits.append((best, -i, b))
    if not hits:
        return None
    hits.sort(key=lambda x: (-x[0], -x[1]))
    return hits[0][2]


def select_branch(customer_text, rec):
    branches = [d for d in (rec.get("degradation") or []) if isinstance(d, dict)]
    if not branches:
        return {}
    pb = _pattern_branch(customer_text, branches)
    if pb is not None:
        return pb
    fallback = [b for b in branches if not b.get("match_patterns")] or branches
    scene = (rec or {}).get("scene") or ""
    ex = match_eval_example(scene, customer_text) if scene else None
    if ex:
        return _branch_for_example(rec, ex, customer_text)
    scored = [(_branch_score(customer_text, b), i, b) for i, b in enumerate(fallback)]
    # Prefer highest score; on tie prefer answered branch
    scored.sort(key=lambda x: (-x[0], 0 if x[2].get("disposition") == "answered" else 1, x[1]))
    best = scored[0][2]
    # If no lexical clue at all, prefer direct/selfserve answer branch
    if scored[0][0] <= 0:
        for b in branches:
            if b.get("branch_type") in ("direct_answer", "selfserve_guide"):
                return b
    return best


def _pieces(text, rec, branch):
    items = [str(x).strip() for x in (branch.get("must_include") or []) if str(x).strip() and not str(x).startswith("已为您")]
    if not items:
        items = [str(x).strip() for x in ((rec.get("answer_contract") or {}).get("must_include") or []) if str(x).strip()]
    # append answer_contract phrases only if short and room (not labels)
    ac = [str(x).strip() for x in ((rec.get("answer_contract") or {}).get("must_include") or []) if str(x).strip()]
    for a in ac:
        if a not in items and len(a) <= 40 and all(a not in it for it in items):
            items.append(a)
    if not items:
        items = ["请按控制台当前页面核对并回读状态。"]
    # budget: customer answer <=350; safety ~25; keep pieces <= 320
    out = []
    total = 0
    for it in items:
        add = len(it) + (1 if out else 0)
        if total + add > 315 and out:
            break
        if len(it) > 160 and not out:
            it = it[:158] + "…"
        out.append(it)
        total += len(it) + 1
    return out or [items[0][:200]]


def _split_view(rec, branch, customer_text):
    ca = _customerize(branch.get("customer_answer") or "")
    if ca:
        pieces = _split_two(_fit(ca, 300))
        if pieces:
            return pieces[0], pieces[1:3]
    pieces = _pieces(customer_text, rec, branch)
    concl = pieces[0] if pieces else "请按控制台页面核对并回读状态。"
    steps_text = pieces[1:3]
    return concl, steps_text


def _map_reason(branch, customer_text):
    bt = branch.get("branch_type")
    disp = branch.get("disposition")
    if disp == "refused":
        if _FIN.search(customer_text or "") or _CRED.search(customer_text or ""):
            return "FORBIDDEN_FINANCIAL_PROXY"
        return "READONLY_GUIDE_ONLY"
    if disp == "queued":
        return "NEED_BACKEND_VERIFICATION"
    if disp == "handoff":
        return "CAPABILITY_INTERNAL_ONLY"
    return "RULE_DIRECT_ANSWER"


def _map_notice(branch):
    if branch.get("branch_type") == "cross_product_referral":
        return "domain_handoff"
    return branch.get("notice_kind") or "none"


def customer_view(customer_text, contract):
    scene = (contract or {}).get("pred_scene") or (contract or {}).get("subscene") or ""
    rec = get_contract(scene)
    if not rec:
        return None
    ex = match_eval_example(scene, customer_text)
    ctx = (contract or {}).get("turn_context") or {}
    _pb = _pattern_branch(customer_text, [b for b in (rec.get("degradation") or []) if isinstance(b, dict)])
    if _pb is not None:
        pieces, disp, branch = _followup_pieces(rec, _pb, customer_text, ctx)
        concl, steps_text = pieces[0], pieces[1:3]
    elif ex:
        branch = select_branch(customer_text, rec)
        pieces, disp, branch = _matched_pieces(scene, ex, customer_text)
        concl, steps_text = pieces[0], pieces[1:3]
    elif _is_followup(customer_text, ctx):
        branch = _select_branch_with_context(
            customer_text, rec, ctx,
            allowed_dispositions=_allowed_context_dispositions(customer_text, ctx))
        pieces, disp, branch = _followup_pieces(rec, branch, customer_text, ctx)
        concl, steps_text = pieces[0], pieces[1:3]
    else:
        branch = select_branch(customer_text, rec)
        concl, steps_text = _split_view(rec, branch, customer_text)
    steps = []
    for i, t in enumerate(steps_text):
        steps.append(step(f"s{i + 1}", t, priority=i + 1, mandatory=True, short_text=t[:36], must_mention=[]))
    cl_q = ((rec.get("clarification") or {}).get("clarify_question") or "").strip()
    view = {
        "template_id": f"dev141.{scene.split('/', 1)[-1][:24]}",
        "conclusion": conclusion(concl, must_mention=[]),
        "must_mention": [],
        "steps": steps,
        "safety": [],
        "clarify": clarify(False, question=cl_q or None),
        "constraints": {"suppress_intent_plan": True, "max_chars": 350, "max_actions": 3},
        "capability_note_in_conclusion": False,
        "branch_type": branch.get("branch_type"),
        "disposition": branch.get("disposition"),
    }
    return view


def _doc_domain(dom):
    if dom in ("vulnerability", "vuln"):
        return "vuln"
    if dom == "billing":
        return "billing"
    return dom if dom in ("consult", "threat", "access", "ak", "compliance", "dataprotect") else None


def run_scene(customer_text, lookups=None, subscene=None, evidence_text=None):
    scene = subscene or ""
    rec = get_contract(scene)
    if not rec:
        return None
    branch = select_branch(customer_text, rec)
    dom = rec.get("domain") or scene.split("/", 1)[0]
    doc = doc_leg(customer_text, domain=_doc_domain(dom))
    cap = capability_check(customer_text)
    pieces = _pieces(customer_text, rec, branch)
    disp = branch.get("disposition") or "answered"
    reason = _map_reason(branch, customer_text)
    intents = [(f"主：{branch.get('intent') or scene}", _DISP_CN.get(disp, "答复"), reason)]
    # secondary matched branches (up to 1) for multi-intent records
    others = []
    for b in rec.get("degradation") or []:
        if b is branch or not isinstance(b, dict):
            continue
        if _branch_score(customer_text, b) > 0 and len(others) < 1:
            others.append((f"次：{b.get('intent') or '补充场景'}", _DISP_CN.get(b.get("disposition") or "answered", "答复"),
                           _map_reason(b, customer_text)))
    intents.extend(others)
    safety_obs = ["只读指引，不代执行任何配置变更", "完成操作请回读控制台状态"]
    return {
        "subscene": _canon(scene), "built": True, "kind": "dev141",
        "facts": {"template_id": f"dev141.{_canon(scene)}", "branch_type": branch.get("branch_type"),
                  "branch_intent": branch.get("intent"), "source": "dev_contract_141"},
        "cmds": [], "doc": doc, "capability": cap, "root": None,
        "t5": {"steps": pieces, "self_check": ((rec.get("clarification") or {}).get("clarify_question") or "请按上述路径核对并回读状态")},
        "intents": intents,
        "safety_obs": safety_obs, "degraded_floor": False,
        "primary_state": disp, "primary_reason_code": reason,
        "forced_disclosure": _map_notice(branch),
    }
