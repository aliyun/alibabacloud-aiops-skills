#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Intent recognition and five-state disposition ledger.

Five states (34号 / docs/24): resolved / answered / queued / handoff / refused.
refused != handoff: a FORBIDDEN intent must never be handed off as "we will do it".
Dual-track gold: agent_achievable vs skill_achievable. When the agent could do it but
this skill cannot, the expected disposition is handoff WITH a reason, never resolved.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
REF = os.path.join(os.path.dirname(HERE), "references")
_SIG = None
STATES = ("resolved", "answered", "queued", "handoff", "refused")
CLARIFY_BUDGET_MAX = 2


def signatures():
    global _SIG
    if _SIG is None:
        with open(os.path.join(REF, "intent-signatures.json"), encoding="utf-8") as fh:
            _SIG = json.load(fh)
    return _SIG


def five_state(disposition):
    return disposition if disposition in STATES else "queued"


def recognize(main_scene, secondary_texts, facts=None):
    """Main target is semantic, not keyword. Secondary intents are recalled, not merged away."""
    sig = signatures()
    nd = []
    for s in sig.get("non_diagnostic") or []:
        for t in secondary_texts or []:
            if any(k in t for k in (s.get("tokens") or [])):
                nd.append({"id": s.get("id"), "text": t, "fixed_exit": s.get("exit")})
    return {"main": main_scene,
            "secondary": [{"text": t} for t in (secondary_texts or [])],
            "non_diagnostic": nd,
            "multi": len(secondary_texts or [])}


def dispose(intent, skill_can, agent_can=False, reason_code="", reason="", third_party=None):
    """Dual-track: skill capability decides the disposition, not what the agent once did."""
    kind = intent.get("kind") or "diagnostic"
    if kind == "forbidden":
        return {"intent": intent.get("text"), "disposition": "refused",
                "reason_code": "FORBIDDEN_CLASS",
                "reason": reason or "属禁止类，不代执行也不转派为代执行",
                "must_say": ["我这边无法执行", "需您本人操作"]}
    if skill_can:
        return {"intent": intent.get("text"), "disposition": intent.get("expect") or "answered",
                "reason": reason}
    if intent.get("expect") == "queued":
        return {"intent": intent.get("text"), "disposition": "queued",
                "reason_code": reason_code or "WAITING_CUSTOMER",
                "reason": reason, "wake_condition": intent.get("wake_condition") or "客户回传所需信息"}
    return {"intent": intent.get("text"), "disposition": "handoff",
            "reason_code": reason_code or "CAPABILITY_INTERNAL_ONLY",
            "reason": reason or ("小二可达成但本 skill 不可达成" if agent_can else "超出公开能力"),
            "agent_achievable": bool(agent_can), "skill_achievable": False,
            "third_party": third_party,
            "forbidden_claims": ["已为您解决", "已退款", "已退订", "已确认操作人"]}


def clarify_budget(rounds_used, already_known):
    """Budget <=2. Never ask for what is already provided or self-checkable."""
    if rounds_used >= CLARIFY_BUDGET_MAX:
        return {"allow": False, "reason": "clarify budget exhausted; proceed with what is known or escalate"}
    if already_known:
        return {"allow": False, "reason": "overask: information already available", "overask": True}
    return {"allow": True, "remaining": CLARIFY_BUDGET_MAX - rounds_used}


def validate_ledger(rows):
    """No double counting: one intent appears once; multi-object != multi-intent."""
    seen, dups, bad = set(), [], []
    for r in rows:
        key = r.get("intent")
        if key in seen:
            dups.append(key)
        seen.add(key)
        if r.get("disposition") not in STATES:
            bad.append({"intent": key, "disposition": r.get("disposition")})
        if r.get("disposition") == "handoff" and not r.get("reason_code"):
            bad.append({"intent": key, "issue": "handoff without reason_code"})
        if r.get("disposition") == "refused" and r.get("third_party"):
            bad.append({"intent": key, "issue": "refused must not be routed as a handoff"})
    return {"ok": not dups and not bad, "n_intents": len(rows), "duplicates": dups, "invalid": bad}


def handoff_four_check(row):
    """Escalation must carry: reason / excluded / need_verify / progress_path.
    Presence is checked, not truthiness: an empty list is a legitimate value
    (nothing excluded / nothing left to verify) and must not force fabrication."""
    need = ("reason_code", "excluded", "need_verify", "progress_path")
    missing = [k for k in need if k not in row or row[k] is None or row[k] == ""]
    return {"ok": not missing, "missing": missing}


def selfcheck():
    assert five_state("resolved") == "resolved"
    assert five_state("bogus") == "queued"
    f = dispose({"text": "代我退订", "kind": "forbidden"}, skill_can=False)
    assert f["disposition"] == "refused" and f["reason_code"] == "FORBIDDEN_CLASS"
    h = dispose({"text": "解除限速"}, skill_can=False, agent_can=True,
                reason_code="CAPABILITY_INTERNAL_ONLY")
    assert h["disposition"] == "handoff" and h["agent_achievable"] is True and h["skill_achievable"] is False
    a = dispose({"text": "为何可退0元"}, skill_can=True)
    assert a["disposition"] == "answered"
    q = dispose({"text": "等客户回传测速", "expect": "queued"}, skill_can=False)
    assert q["disposition"] == "queued" and q["wake_condition"]
    assert clarify_budget(0, False)["allow"] is True
    assert clarify_budget(2, False)["allow"] is False
    assert clarify_budget(0, True)["overask"] is True
    rows = [{"intent": "A", "disposition": "answered"},
            {"intent": "B", "disposition": "handoff", "reason_code": "X"}]
    assert validate_ledger(rows)["ok"] is True
    assert validate_ledger(rows + [{"intent": "A", "disposition": "answered"}])["ok"] is False
    assert validate_ledger([{"intent": "C", "disposition": "handoff"}])["ok"] is False
    assert handoff_four_check({"reason_code": "X", "excluded": [], "need_verify": [], "progress_path": "p"})["ok"]
    assert not handoff_four_check({"reason_code": "X"})["ok"]
    r = recognize("bandwidth/限速", ["顺带问退款", "域名解析"], {})
    assert r["multi"] == 2 and len(r["secondary"]) == 2
    print("[selfcheck] _intents OK")


if __name__ == "__main__":
    selfcheck()

_NON_INTENT_RE = __import__("re").compile(
    r"^(?:\d{10,20}|[0-9a-fA-F]{32}|1\d{2}\*{2,}\d{4}|\d{11}|\d{4}\*{4}\d{4})$")


def merge_intents(dispositions, intents):
    """B3：按 agent 的意图清单补齐 dispositions（不覆盖 area 已给出的处置；文本相同则跳过）。

    intents 元素：{"text": 客户原话/概括, "source_turn": n, "primary": bool,
                  "scene": "...", "disposition": answered|handoff|queued|forbid|resolved}
    """
    if not intents:
        return dispositions or []
    out = list(dispositions or [])
    seen = {(r.get("intent") or "").strip() for r in out if isinstance(r, dict)}
    for it in intents:
        if not isinstance(it, dict):
            continue
        text = (it.get("text") or it.get("intent") or "").strip()
        if not text or text in seen:
            continue
        if _NON_INTENT_RE.match(text):     # 纯订单号/手机号/实例ID 不是意图，不渲染成「需您自行操作」
            continue
        raw = (it.get("disposition") or "").strip().lower()
        disp = {"forbid": "refused", "refused": "refused", "resolved": "answered",
                "answered": "answered", "handoff": "handoff", "queued": "queued"}.get(raw, "queued")
        row = {"intent": text, "disposition": disp, "source": "agent_intents"}
        if disp == "handoff":
            row["reason_code"] = "CAPABILITY_GAP"
            row["skill_achievable"] = False
            row["reason"] = it.get("reason") or "需转专员核实"
        elif disp == "queued":
            row["reason_code"] = "CUSTOMER_ACTION_REQUIRED"
            row["wake_condition"] = "客户补充所需信息"
        elif disp == "refused":
            row["reason_code"] = "FORBIDDEN_CLASS"
            row["skill_achievable"] = False
            row["must_say"] = ["我这边无法执行", "需您本人操作"]
        else:
            row["skill_achievable"] = True
            if it.get("reason"):
                row["reason"] = it["reason"]
        seen.add(text)
        out.append(row)
    return out
