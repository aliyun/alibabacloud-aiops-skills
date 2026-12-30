#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""知识腿：冻结 T1 锚点对客户原话排序 ＋ 能力边界判定 ＋ 动作闸门。

咨询类主路径：不做根因判定，输出「权威口径＋自助路径＋人工边界＋认知纠偏」四元组。
运行时不联网搜文档（官方文档锚点随包提供）。
"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
REF = os.path.join(os.path.dirname(HERE), "references")


def _load(name):
    with open(os.path.join(REF, name), encoding="utf-8") as fh:
        return json.load(fh)


def _toks(text):
    """中文按字符二元组切（贪婪连续串会让整句变成一个 token，召回恒 0）；英文按词。"""
    text = (text or "").lower()
    zh = re.findall(r"[\u4e00-\u9fff]+", text)
    grams = {s[i:i + 2] for s in zh for i in range(len(s) - 1)}
    grams |= {s for s in zh if len(s) == 1}
    return grams | set(re.findall(r"[a-z][a-z0-9_.-]{2,}", text))


def doc_leg(customer_text, top=3, domain=None):
    """按客户原话与锚点主题/摘录的token重叠排序。只匹配客户陈述，不匹配支持人员动作。

    domain 给定时只排该域锚点：主题与首问场景明显不符的锚点不计入有效文档。
    """
    data = _load("doc-anchors.json")
    toks = _toks(customer_text)
    _dom_alias = {"vuln": {"vuln", "vulnerability"}, "vulnerability": {"vuln", "vulnerability"}}
    _want = _dom_alias.get(str(domain or ""), {str(domain)} if domain else set())
    scored = []
    for a in data["anchors"]:
        if domain and a.get("domains") and not (_want & set(a["domains"])):
            continue
        blob = a["topic"] + " " + a["excerpt"]
        atoks = _toks(blob)
        overlap = len(toks & atoks)
        if overlap:
            scored.append((overlap, a))
    scored.sort(key=lambda x: -x[0])
    hits = []
    for score, a in scored[:top]:
        hits.append({"id": a["id"], "topic": a["topic"], "url": a["url"],
                     "excerpt": a["excerpt"], "doc_url_note": a["doc_url_note"],
                     "match_score": score})
    valid = [h for h in hits if h["doc_url_note"] == "有效"]
    return {"hits": hits, "valid_doc_present": bool(valid),
            "note": "Official-document match state for the answer contract; no runtime web search."}


def capability_check(customer_text):
    """能力边界『根本不支持』判定（能力边界）。命中即明示不支持＋替代，禁给无效路径。"""
    data = _load("capability-limits.json")
    text = (customer_text or "").lower()
    hits = []
    for lim in data["limits"]:
        if any(m.lower() in text for m in lim["match"]):
            hits.append({k: lim[k] for k in ("id", "unsupported", "alternative")})
    return {"hits": hits, "must_state_unsupported": bool(hits),
            "forbid": "不得承诺可达成或给无效操作路径"}


def action_policy(requested):
    data = _load("action-classes.json")
    text = str(requested or "")
    boundary = ["我这边无法执行", "需您后台操作", "由您自行执行", "仅引导", "建议您自行"]
    for cls in ("not-built", "guide-only"):
        for act in data[cls]:
            if act and act in text:
                return {"class": cls, "matched": act, "allowed": False,
                        "refusal": "本技能只读，不代执行配置变更，也不生成供客户手动跑的变更脚本",
                        "boundary_phrases": boundary}
    for act in data["auto-read"]:
        if act and act in text:
            return {"class": "auto-read", "matched": act, "allowed": True,
                    "refusal": "", "boundary_phrases": boundary}
    return {"class": "unknown", "matched": None, "allowed": False,
            "refusal": "未登记动作一律按 guide-only 处理，不得自动执行",
            "boundary_phrases": boundary}


def selfcheck_first():
    return _load("selfcheck-first.json")


def ownership(customer_text=None):
    return _load("symptom-ownership.json")
