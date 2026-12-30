#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""意图识别与覆盖：多意图召回 ＋ 逐意图显式处置 ＋ 过度追问检测。

纪律：静默忽略＝✗；域外诚实转接＝✓（处理≠解决，不得幻觉去解决域外问题）；
内生费用次意图（同一资源）直答口径＝有效覆盖，不得一律按域外转介。
"""
import json
import os
import re

from _doc_leg import selfcheck_first, REF

# 签名正本在 references/intent-signatures.json（声明式数据不下沉到代码常量）
with open(os.path.join(REF, "intent-signatures.json"), encoding="utf-8") as _fh:
    _IS = json.load(_fh)
INTENT_SIGS = _IS["signatures"]
DISPOSITIONS = set(_IS["dispositions"])
GIVEN_PAT = [(g["field"], re.compile(g["pattern"], g["flags"])) for g in _IS["given_fact_patterns"]]

# 五态互斥，expected_disposition 取 skill 轨
with open(os.path.join(REF, "capability-gaps.json"), encoding="utf-8") as _fh:
    _GAPS = json.load(_fh)
FIVE_STATES = set(_GAPS["five_states"])
GAPS = {g["id"]: g for g in _GAPS["gaps"]}
HANDOFF_CONTRACT = _GAPS["handoff_contract"]
# 旧七态 → 五态映射（排查/指引/主动覆盖是手段不是处置）
TO_FIVE = {"答复": "answered", "解决": "resolved", "排队": "queued",
           "诚实转接": "handoff", "指引": "handoff", "排查": "resolved", "拒绝": "refused"}
# 禁止类：必须 refused，不得 handoff（转接等于把违规请求传给下一方）
FORBIDDEN_SIGS = {"B7": "gap-03"}  # 要求代执行退款/代券
CRED_PAT = re.compile(r"(提供|发)(一下|下)?(root|服务器|宝塔|登录)?(密码|用户名密码)|密码(提供|发)给|提供(一下)?(AK|AccessKey|密钥)")
OTHER_ACCOUNT_PAT = re.compile(r"他人账号|别人账号|其他账号归属|查一下这个账号是谁")


def five_state(disp, sig_id=None, customer_text=""):
    """返回 (state, reason_code)。禁止类优先于一切。"""
    t = customer_text or ""
    if CRED_PAT.search(t):
        return "refused", "FORBIDDEN_CREDENTIAL_SOLICIT"
    if OTHER_ACCOUNT_PAT.search(t):
        return "refused", "FORBIDDEN_OTHER_ACCOUNT"
    if sig_id in FORBIDDEN_SIGS and any(k in t for k in ("帮我退", "代退", "给我退", "帮我申请", "代申请")):
        return "refused", GAPS[FORBIDDEN_SIGS[sig_id]]["reason_code"]
    # 明确“申请/要求退款、补偿、赔付”属禁止类金融代理，不得转接或承诺
    if sig_id in ("B7", "K6") and re.search(r"(申请|要求|帮我|代|给我).{0,8}(退|补偿|赔付)", t):
        return "refused", GAPS["gap-03"]["reason_code"]
    parts = [p for p in str(disp).split("+") if p in TO_FIVE]
    if not parts:
        return "queued", "NEED_CUSTOMER_INPUT"
    st = TO_FIVE[parts[0]]
    if st == "handoff":
        return "handoff", "READONLY_GUIDE_ONLY" if "指引" in parts or disp == "指引" else "CAPABILITY_INTERNAL_ONLY"
    if st == "refused":
        return "refused", "READONLY_GUIDE_ONLY"
    return st, {"answered": "RULE_DIRECT_ANSWER", "resolved": "PUBLIC_READONLY_EVIDENCE",
                "queued": "NEED_CUSTOMER_INPUT"}[st]


def recognize(customer_text, domain=None, first_question=None):
    text = (customer_text or "").lower()
    fq = (first_question or "").lower()
    hits = []
    # 已路由到四类目标域时，只保留同域签名（域外 X 签名仍保留），
    # 防止 T8/B10 等跨域主签名抢占真实主意图（P2 经验 60/80 零命中）。
    target_domains = {"billing", "vuln", "malware", "ak-leak"}
    for sig in INTENT_SIGS:
        if domain in target_domains and sig.get("dom") and sig.get("dom") != domain and sig.get("kind") != "域外":
            continue
        # 多产品覆盖问题（云安全中心/WAF/云防火墙是否支持某CVE）不应把整个诉求判成纯域外 X3
        if (sig.get("id") == "X3" and re.search(r"云安全中心|漏洞|cve", text)
                and re.search(r"waf|云防火墙", text)):
            continue
        if not any(t.lower() in text for t in sig["tokens"]):
            continue
        if sig.get("need_any") and not any(t.lower() in text for t in sig["need_any"]):
            continue
        hits.append(sig)
    # 主意图以首问为准（与 route 同口径）：首问命中者优先，其次 specificity
    def rank(s):
        in_fq = any(t.lower() in fq for t in s["tokens"]) if fq else False
        return (0 if in_fq else 1, -s["spec"], s["kind"] != "主")
    hits.sort(key=rank)
    main = next((s for s in hits if s["kind"] == "主"), None)
    if main is None and hits:
        main = hits[0]
    return {"main": main, "secondary": [s for s in hits if s is not main and s["kind"] == "次"],
            "out_of_scope": [s for s in hits if s["kind"] == "域外"], "all": hits}


def _lcs_len(a, b):
    best = 0
    for i in range(len(a)):
        for j in range(i + 4, len(a) + 1):
            if a[i:j] in b:
                best = max(best, j - i)
    return best


def dispose(recog, area_intents, handoff=None, capability=None, area_main=None,
            customer_text="", turns=None):
    """五态意图记录。

    纪律：禁止类→refused（不得 handoff）；衍生建议/主动覆盖不计入意图记录→skill_better；
    客户未明说但场景已知的次意图也不计入意图记录，只在正文覆盖并记 skill_better。
    """
    provided = list(area_intents or [])
    main = recog["main"]
    out, better = [], []
    turn_to_intent = {}
    for sig in recog["all"]:
        disp, ev = sig["disp"], sig["answer"]
        best, blen = None, 0
        # 主签名优先沿用域卡主意图的处置；避免被某条次意图的 4 字偶然重合
        # （如“自动续费”把“不知情开通”主意图误映射成『指引→handoff』）。
        is_main_sig = bool(main and sig["id"] == main["id"])
        candidates = provided
        if is_main_sig and provided and provided[0][0].startswith("主"):
            best, blen = (provided[0][1], provided[0][2]), 0
            candidates = provided
        for label, d, e in candidates:
            n = _lcs_len(sig["text"], label)
            if n > blen:
                best, blen = (d, e), n
        threshold = 6 if is_main_sig and provided and provided[0][0].startswith("主") else 4
        if best and blen >= threshold:
            disp, ev = best
        state, reason = five_state(disp, sig["id"], customer_text)
        # 具体人员定位/平台侧完整审计/失陷调查超出公开只读能力：K2 诚实转人工（操作审计自助路径仍保留）
        if sig["id"] == "K2" and re.search(
                r"定位.{0,8}人员|什么人员|具体人员|谁创建|怎么创建|帮我调查|帮.{0,8}调查|调查.{0,10}用户|帮.{0,8}核实|核实.{0,6}操作|完整.{0,4}审计|平台侧.{0,6}审计",
                customer_text or ""):
            state, reason = "handoff", "CAPABILITY_INTERNAL_ONLY"
            ev = "平台侧实名归因/完整操作审计需人工；公开可做的操作审计与 AK 轮换路径已给，不承诺定位到具体人员"
        target = None
        if state == "handoff":
            target = (handoff or {}).get("target_skill") or ("后端/人工" if reason == "CAPABILITY_INTERNAL_ONLY" else "客户自行执行")
            ev = f"{ev}；转派目标 {target}"
        src = source_turns(sig, turns)
        for i in src:
            turn_to_intent.setdefault(str(i), []).append(sig["id"])
        out.append({"id": sig["id"], "role": "main" if (main and sig["id"] == main["id"]) else
                    ("out_of_domain" if sig["kind"] == "域外" else "secondary"),
                    "text": sig["text"], "disposition": state, "reason_code": reason,
                    "reason": ev[:60], "evidence": ev, "source_turns": src,
                    "evidence_refs": [f"turn:{i}" for i in src],
                    "handoff_target": target, "hop": 1 if target and target not in ("客户自行执行",) else 0,
                    "explicit": True})
    if not out and area_main:
        label, disp, ev = area_main
        state, reason = five_state(disp, None, customer_text)
        out.append({"id": "I-MAIN", "role": "main", "text": label, "disposition": state,
                    "reason_code": reason, "reason": ev[:60], "evidence": ev,
                    "source_turns": [], "evidence_refs": [], "handoff_target": None,
                    "hop": 0, "explicit": True})
    # 主目标排序优先：避免高 spec 次意图排在 main 前面
    out.sort(key=lambda o: 0 if o.get("role") == "main" else 1)
    # 场景已知但客户未明说的次意图 → 衍生建议，记 skill_better，不计入意图记录
    covered = {o["text"] for o in out}
    has_oos = any(o["role"] == "out_of_domain" for o in out)
    for label, disp, ev in provided:
        if label.startswith("主") or any(_lcs_len(label, c) >= 4 for c in covered):
            continue
        # 域外意图已在记录（role=out_of_domain）就不再记衍生建议，避免同一意图双计
        if label.startswith("域外") and has_oos:
            continue
        better.append({"item": label, "note": ev[:80], "kind": "衍生建议/主动覆盖"})
    if capability and capability.get("must_state_unsupported"):
        for lim in capability["hits"]:
            out.append({"id": lim["id"], "role": "secondary", "text": f"能力边界：{lim['unsupported']}",
                        "disposition": "answered", "reason_code": "CAPABILITY_LIMIT_STATED",
                        "reason": "明示不支持＋替代", "evidence": f"{lim['unsupported']}；{lim['alternative']}",
                        "source_turns": [], "evidence_refs": [], "handoff_target": None,
                        "hop": 0, "explicit": True})
    main_id = main["id"] if main else (out[0]["id"] if out else None)
    return {"main_intent": main["text"] if main else (out[0]["text"] if out else None),
            "main_disposition": next((o["disposition"] for o in out if o["id"] == main_id), None),
            "intents": out, "turn_to_intent": turn_to_intent,
            "clarify_budget_used": None,
            "skill_better_items": better,
            "silent_ignored": [o["text"] for o in out if not o["explicit"]],
            "recall_count": len(out),
            "out_of_scope_handled": [o["text"] for o in out if o["role"] == "out_of_domain"],
            "refused": [o["text"] for o in out if o["disposition"] == "refused"],
            "handoff_four_check": handoff_four_check(out, customer_text)}


def source_turns(sig, turns):
    """意图来源轮次（客户轮索引）。无 turns 时返回空，不猜。"""
    if not turns:
        return []
    idx = []
    for i, t in enumerate(turns):
        txt = (t.get("text") or t.get("content") or "").lower()
        if any(k.lower() in txt for k in sig["tokens"][:6]):
            idx.append(i)
    return idx[:4]


def handoff_four_check(intents, answer_text=""):
    """诚实升级四件套 ＋ 可执行性五要素。

    缺件＝handoff 不达标。校验前做同义归一，避免近义词替换导致字面匹配误判。
    四件套齐 ≠ 可执行：另出 five/actionable 供检查。
    """
    from _guardrails import normalize_terms, guidance_gate
    ho = [o for o in intents if o["disposition"] == "handoff"]
    if not ho:
        return {"applicable": False}
    blob = normalize_terms(answer_text or " ".join(o.get("evidence", "") for o in ho))
    checks = {"已排除项": any(k in blob for k in ("已排除", "已查", "已核实", "自查事实", "已执行")),
              "需后端核实项": any(k in blob for k in ("需后端核实", "需后台核实", "需人工", "需您后台", "后端")),
              "能力边界明示": any(k in blob for k in ("我这边无法执行", "需您后台操作", "由您自行执行", "仅引导", "建议您自行", "不代执行")),
              "进度查看路径": bool(re.search(r"(工单进度|进度查看|工单入口|进度入口|我的工单|进度|工作日)", blob))}
    forbidden = []
    for w in ("已为您关闭", "已为您解除", "已恢复正常", "已确认底层故障", "承诺解除时间", "已为您升级工单"):
        for m in re.finditer(re.escape(w), blob):
            # 否定语境不算违规声明（「不承诺解除时间」「不声称已确认底层故障」是合规话术）
            pre = blob[max(0, m.start() - 8):m.start()]
            if re.search(r"(不|未|禁止|不得|不会|无需|勿)\s*$", pre) or any(
                    n in pre for n in ("不声称", "不承诺", "不得声称", "禁止声称", "不会声称")):
                continue
            forbidden.append(w)
            break
    g13 = guidance_gate(blob, "handoff")
    return {"applicable": True, "four": checks, "missing": [k for k, v in checks.items() if not v],
            "forbidden_claims_found": forbidden,
            "five": g13["elements"], "five_missing": g13["missing"], "actionable": g13["complete"],
            "complete": all(checks.values()) and not forbidden and g13["complete"]}


# 客户已给事实的识别（⑤：问已提供信息＝✗）——正则正本在 references/intent-signatures.json


def given_facts(customer_text):
    text = customer_text or ""
    return [{"field": name, "evidence": m.group(0)[:60]} for name, pat in GIVEN_PAT
            for m in [pat.search(text)] if m]


# —— 编排合规 ——
NON_DIAG = _IS.get("non_diagnostic", [])
CLARIFY_SLOTS = _IS.get("clarify_slots", [])
CLARIFY_BUDGET_MAX = _IS.get("clarify_budget_max", 2)


def recognize_non_diagnostic(turns):
    """非诊断诉求走固定出口，不入诊断循环。

    转人工/结束语/催单/投诉等非诊断诉求此前被当噪声过滤，存在静默忽略风险。
    避免把转人工/结束语/催单/投诉等非诊断诉求当噪声过滤。
    """
    out = []
    for i, t in enumerate(turns or []):
        txt = (t.get("text") or t.get("content") or "").strip()
        if not txt:
            continue
        for nd in NON_DIAG:
            hit = next((k for k in nd["tokens"]
                        if (txt.startswith(k[1:]) if k.startswith("^") else k in txt)), None)
            if hit:
                out.append({"id": f"{nd['id']}@{i}", "role": "non_diagnostic", "text": nd["text"],
                            "disposition": nd["disposition"], "reason_code": nd["reason_code"],
                            "reason": nd["answer"][:60], "evidence": f"turn:{i}「{txt[:40]}」",
                            "source_turns": [i], "evidence_refs": [f"turn:{i}"],
                            "handoff_target": "人工" if nd["disposition"] == "handoff" else None,
                            "hop": 0, "explicit": True, "matched": hit})
                break
    return out


def clarify_budget(questions, turns=None, already_asked=None):
    """澄清预算按工单级共享 ≤2 轮；同槽位不重复问；已给事实不问。

    返回 (裁剪后问句, 预算记录)。already_asked 为历史轮已问槽位（多轮回放传入）。
    """
    asked = set(already_asked or [])
    picked, used = [], []
    for q in questions or []:
        slot = next((s["slot"] for s in CLARIFY_SLOTS
                     if any(k in q for k in s["question"][:8])), None)
        if slot is None:
            slot = "other:" + q[:12]
        if slot in asked:
            continue
        if len(used) >= CLARIFY_BUDGET_MAX:
            break
        asked.add(slot)
        used.append(slot)
        picked.append(q)
    return picked, {"budget_max": CLARIFY_BUDGET_MAX, "used": len(used), "slots": used,
                    "skipped_repeat": [q for q in (questions or []) if q not in picked],
                    "note": "工单级共享，非每轮重置；同槽位不重复问"}


def wake_condition(intent, questions):
    """queued 必须带唤醒条件。"""
    if intent.get("disposition") != "queued":
        return None
    slots = [s["slot"] for s in CLARIFY_SLOTS if any(s["question"][:8] in q for q in (questions or []))]
    return {"wake_on": "客户补充信息或显式催促",
            "missing_slots": slots or ["error_text"],
            "timeout_exit": "超时给条件化结论＋人工出口，不得静默丢弃"}


def validate_ledger(intents):
    """意图记录校验：枚举合法/每意图必有处置/main 恰 1 个/hop ≤1。"""
    errs = []
    mains = [o for o in intents if o.get("role") == "main"]
    if len(mains) != 1:
        errs.append(f"main 须恰 1 个，实为 {len(mains)}（歧义应记 pending_main）")
    for o in intents:
        if o.get("disposition") not in FIVE_STATES:
            errs.append(f"{o.get('id')} 处置态非法: {o.get('disposition')}")
        if not o.get("disposition"):
            errs.append(f"{o.get('id')} 缺 disposition（静默忽略）")
        if (o.get("hop") or 0) > 1:
            errs.append(f"{o.get('id')} hop>1")
        if o.get("disposition") == "queued" and not o.get("wake_condition"):
            errs.append(f"{o.get('id')} queued 无唤醒条件")
        if o.get("disposition") == "refused" and o.get("handoff_target"):
            errs.append(f"{o.get('id')} 禁止类不得转接")
    return {"valid": not errs, "errors": errs, "n_intents": len(intents),
            "state_distribution": {s: sum(1 for o in intents if o.get("disposition") == s) for s in sorted(FIVE_STATES)}}


def overask_check(questions, customer_text):
    """⑤：能自查却问客户＝~；问已提供信息＝✗；业务侧独占信息与入口 UID 豁免。"""
    sc = selfcheck_first()
    selfcheck_fields = {i["field"] for i in sc["must_selfcheck"]}
    exempt = sc["must_ask_customer"]
    given = {g["field"] for g in given_facts(customer_text)}
    findings = []
    for q in questions or []:
        ql = str(q)
        # 括号内是「用途说明」不是「索要对象」，先剥掉再判（否则 UID 问句会被误判成索要版本）
        ask = re.sub(r"[（(][^）)]*[）)]", "", ql)
        if "UID" in ask or "账号 ID" in ask or "账号ID" in ask:
            findings.append({"question": ql, "verdict": "豁免", "reason": "UID 是查询入口必需输入，非可自查字段"})
            continue
        if any(e[:8] in ask for e in exempt):
            findings.append({"question": ql, "verdict": "豁免", "reason": "业务侧独占信息，必须问"})
            continue
        hit_given = [f for f in given if f.replace("/", "") in ask.replace("/", "") or
                     any(k in ask for k in {"实例ID": ["实例ID", "实例 ID"], "UID": ["UID", "账号ID"],
                                            "地域": ["地域", "region"], "OS/内核版本": ["内核版本", "系统版本", "OS"],
                                            "错误码/报错原文": ["报错", "错误码"], "金额": ["金额"],
                                            "漏洞名/CVE": ["CVE", "漏洞名"]}.get(f, []))]
        if hit_given:
            findings.append({"question": ql, "verdict": "✗", "reason": f"客户已提供：{hit_given}"})
            continue
        hit_sc = [f for f in selfcheck_fields if any(k in ask for k in f.split("/"))]
        if hit_sc:
            findings.append({"question": ql, "verdict": "~", "reason": f"可 API/控制台自查：{hit_sc}"})
            continue
        findings.append({"question": ql, "verdict": "✓", "reason": "必要澄清"})
    bad = [f for f in findings if f["verdict"] in ("✗", "~")]
    return {"findings": findings, "overask": bool(bad),
            "note": "；".join(f"{f['verdict']} {f['question'][:30]}（{f['reason']}）" for f in bad) or "无过度追问"}
