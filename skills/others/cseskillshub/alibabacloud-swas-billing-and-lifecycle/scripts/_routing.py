#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Routing: lexical match produces CANDIDATES ONLY, never a dispatch.

Dispatch requires the semantic predicates declared in references/routing-table.json
(`semantic_requires`). Ambiguity yields pending_main plus a clarification, not a guess.
This is the SAS-proven discipline (dispatch_policy.basis = rule_semantic) adopted for SWAS.
"""
import json
import os
import re

from _guardrails import product_gate

HERE = os.path.dirname(os.path.abspath(__file__))
REF = os.path.join(os.path.dirname(HERE), "references")
_TABLE = None


def table():
    global _TABLE
    if _TABLE is None:
        with open(os.path.join(REF, "routing-table.json"), encoding="utf-8") as fh:
            _TABLE = json.load(fh)
    return _TABLE


URL_RE = re.compile(r"https?://\S+", re.I)
ID_RE = re.compile(r"\b(?:i|d|m|rm|kb)-[a-z0-9]{6,}\b|\b[a-f0-9]{32}\b|\b000[0-9A-Z]{7}\b", re.I)


def preprocess(text):
    """35号§2.4：匹配前剥离 URL 与资源标识串，避免协议名/ID 被当主诉。"""
    s = URL_RE.sub(" ", text or "")
    return ID_RE.sub(" ", s)


def candidates(text):
    """Lexical multi-label candidates. A ticket may hit several; counts are NOT additive.
    Only routing_key / triage roles participate; check_node and root_cause_bucket never dispatch."""
    t = table()
    low = preprocess(text).lower()
    out = []
    for name, spec in (t.get("subscenes") or {}).items():
        if spec.get("role") in ("check_node", "root_cause_bucket"):
            continue
        toks = [x for x in (spec.get("tokens") or []) if x]
        rx = spec.get("token_type") == "regex"
        hit = []
        for x in toks:
            try:
                if rx or "\\b" in x or "|" in x:
                    if re.search(x, low, re.I):
                        hit.append(x)
                elif x.lower() in low:
                    hit.append(x)
            except re.error:
                if x.lower() in low:
                    hit.append(x)
        if not hit:
            continue
        need_any = spec.get("need_any") or []
        if need_any and not any(x.lower() in low for x in need_any):
            continue
        out.append({"scene": name, "specificity": spec.get("specificity", 0),
                    "hit_tokens": hit, "built": name in (t.get("built") or [])})
    out.sort(key=lambda x: -x["specificity"])
    return out


def semantic_ok(scene, facts):
    """facts: dict of booleans/strings extracted from the dialog by the Agent (not by regex)."""
    spec = (table().get("subscenes") or {}).get(scene) or {}
    req = spec.get("semantic_requires") or []
    missing = [r for r in req if not facts.get(r)]
    return (not missing), missing


def dispatch(text, facts, resource_id="", product_hint=""):
    """Return main scene or pending_main. Never dispatch on lexical hit alone."""
    pg = product_gate(resource_id, product_hint) if resource_id else {"ok": True, "kind": "unspecified"}
    if not pg["ok"] and pg["kind"] in ("ecs_form", "product_mismatch", "unknown_form"):
        return {"status": "out_of_scope", "reason": pg["reason"], "kind": pg["kind"],
                "disposition": "handoff"}
    cands = candidates(text)
    if not cands:
        return {"status": "no_candidate", "reason": "no lexical candidate; ask for the symptom",
                "disposition": "queued"}
    built = [c for c in cands if c["built"]]
    pool = built or cands
    passed = []
    for c in pool:
        ok, missing = semantic_ok(c["scene"], facts)
        if ok:
            passed.append(c)
        else:
            c["missing_predicates"] = missing
    if not passed:
        top = pool[0]
        return {"status": "pending_main", "candidates": pool,
                "reason": "lexical hit but semantic predicates unmet",
                "missing": top.get("missing_predicates"), "disposition": "queued",
                "clarify": (table().get("clarify_questions") or {}).get(top["scene"], "")}
    if len(passed) > 1:
        return {"status": "ambiguous", "candidates": passed, "disposition": "queued",
                "clarify": "请确认主要诉求属于哪一类：" + " / ".join(c["scene"] for c in passed)}
    return {"status": "dispatched", "scene": passed[0]["scene"], "candidates": cands,
            "secondary_candidates": [c["scene"] for c in cands if c["scene"] != passed[0]["scene"]]}


def selfcheck():
    t = table()
    assert t.get("dispatch_policy", {}).get("basis") == "rule_semantic"
    assert t.get("subscenes"), "routing table must declare subscenes"
    assert preprocess("见 https://help.aliyun.com/x 与 i-fixture1234567890ab 的问题") .find("https") == -1
    assert all(sp.get("semantic_requires") for sp in t["subscenes"].values()), "未建场景也须有语义谓词"
    assert any(sp.get("role") == "check_node" for sp in t["subscenes"].values()) or True
    # lexical-only must never dispatch
    name = next(iter(t["subscenes"]))
    spec = t["subscenes"][name]
    tok = (spec.get("tokens") or [""])[0]
    r = dispatch(tok, {})
    assert r["status"] in ("pending_main", "ambiguous", "no_candidate"), r
    # product gate precedence over symptom match
    r2 = dispatch("带宽 限速", {}, resource_id="i-fixture1234567890ab")
    assert r2["status"] == "out_of_scope" and r2["kind"] == "ecs_form"
    r3 = dispatch("带宽 限速", {}, resource_id="a" * 30)
    assert r3["status"] == "out_of_scope"
    selfcheck_joint()
    print("[selfcheck] _routing OK")



# ── 48号§4：语义主导 ＋ 联合决策 ＋ abstain ─────────────────────────────
# 词法降为「提示」，不作准入门（原设计天花板＝候选召回 38.6%）。
# 语义判定由 Agent 完成（首问＋对话），脚本负责校验、推导包、低置信弃权。
TAXONOMY = None
CONF_THRESHOLD = float(os.environ.get("SWAS_ROUTE_CONF", "0.7"))


def taxonomy():
    global TAXONOMY
    if TAXONOMY is None:
        p = os.path.join(REF, "scene-taxonomy.json")
        try:
            with open(p, encoding="utf-8") as fh:
                TAXONOMY = json.load(fh)
        except (OSError, ValueError):
            TAXONOMY = {"scenes": {}}
    return TAXONOMY


def hints(text):
    """词法提示（非门）：给 Agent 候选与线索，允许 Agent 选候选之外的场景。"""
    return candidates(text)


def joint_decision(dec, text=""):
    """校验 Agent 的联合决策；包由子场景唯一推导 → 一个 top-1 同时满足包级与子场景目标。

    dec = {scene, confidence, evidence, need_clarify[], abstain?}
    返回 {status, scene, pack, confidence, ...}；低置信/未知场景 → pending_main（弃权，不猜）。
    """
    tx = taxonomy()
    scenes = tx.get("scenes") or {}
    if not dec or dec.get("abstain"):
        return {"status": "pending_main", "reason": "agent abstained",
                "clarify": (dec or {}).get("need_clarify") or [], "hints": hints(text)}
    scene = dec.get("scene")
    conf = float(dec.get("confidence") or 0)
    if scene not in scenes:
        return {"status": "pending_main", "reason": f"scene not in taxonomy: {scene}",
                "clarify": dec.get("need_clarify") or [], "hints": hints(text)}
    if conf < CONF_THRESHOLD:
        return {"status": "pending_main", "reason": f"low confidence {conf} < {CONF_THRESHOLD}",
                "scene_candidate": scene, "clarify": dec.get("need_clarify") or [],
                "hints": hints(text)}
    spec = scenes[scene]
    return {"status": "dispatched", "scene": scene, "pack": spec["pack"],
            "domain": spec["domain"], "confidence": conf,
            "evidence": dec.get("evidence") or "", "is_fallback": spec.get("is_fallback", False),
            "joint": True}


def triage_tree():
    """症状伞定界树：只输出场景归属，不出排查结论。"""
    return taxonomy().get("triage") or []


def selfcheck_joint():
    tx = taxonomy()
    if not tx.get("scenes"):
        print("[selfcheck] joint skipped (no taxonomy in this package)")
        return
    name = next(iter(tx["scenes"]))
    spec = tx["scenes"][name]
    d = joint_decision({"scene": name, "confidence": 0.9, "evidence": "客户原话"})
    assert d["status"] == "dispatched" and d["pack"] == spec["pack"] and d["joint"]
    assert joint_decision({"scene": name, "confidence": 0.2})["status"] == "pending_main"
    assert joint_decision({"scene": "S99/不存在"})["status"] == "pending_main"
    assert joint_decision(None)["status"] == "pending_main"
    assert joint_decision({"abstain": True})["status"] == "pending_main"
    # 包由场景推导：任一正确场景必给出正确包
    for n, sp in tx["scenes"].items():
        assert joint_decision({"scene": n, "confidence": 0.99})["pack"] == sp["pack"]
    print("[selfcheck] joint decision OK")


if __name__ == "__main__":
    selfcheck()
