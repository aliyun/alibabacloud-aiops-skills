#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Frozen document anchors: build-time verified, runtime never fetches.

Each anchor carries url + excerpt + sha256(excerpt) + probe status + verified_date.
A truncated slug is fabrication; an unverified full URL is an unverified defect
(neither fabricated nor reachable). Only probe-OK anchors may be cited to customers.
"""
import hashlib
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
REF = os.path.join(os.path.dirname(HERE), "references")
_ANCHORS = None
# self-check: allow-next NET-UNTRUSTED URL extraction regex only; runtime never fetches; no network client in package
URL_RE = re.compile(r"https://help\.aliyun\.com/[^\s\"'<>）)】,，;；」]+")


def anchors():
    global _ANCHORS
    if _ANCHORS is None:
        try:
            with open(os.path.join(REF, "doc-anchors.json"), encoding="utf-8") as fh:
                _ANCHORS = json.load(fh)
        except (OSError, ValueError):
            _ANCHORS = {"anchors": []}
    return _ANCHORS


def by_id(anchor_id):
    for a in anchors().get("anchors") or []:
        if a.get("id") == anchor_id:
            return a
    return None


def sha_ok(a):
    if not a or not a.get("excerpt") or not a.get("sha256"):
        return False
    return hashlib.sha256(a["excerpt"].encode("utf-8")).hexdigest() == a["sha256"]


def cite(anchor_id):
    """Return a customer-citable link only when the anchor is probe-OK and hash-intact."""
    a = by_id(anchor_id)
    if not a:
        return {"ok": False, "reason": "unknown anchor id", "url": None}
    if not sha_ok(a):
        return {"ok": False, "reason": "excerpt hash mismatch (anchor tampered or stale)", "url": None}
    if a.get("probe") != "OK":
        return {"ok": False, "reason": f"anchor not probe-OK ({a.get('probe')})", "url": None}
    return {"ok": True, "url": a["url"], "title": a.get("title", ""), "excerpt": a["excerpt"]}


def doc_url_note(urls):
    """Offline reachability note for a set of URLs appearing in skill output."""
    known = {a.get("url"): a for a in anchors().get("anchors") or []}
    parts, n_ok, n_bad, n_unk = [], 0, 0, 0
    for u in sorted(set(urls or [])):
        a = known.get(u)
        if not a:
            n_unk += 1
            parts.append(f"{u} → unknown(未核验/不在冻结锚点内)")
        elif a.get("probe") == "OK" and sha_ok(a):
            n_ok += 1
            parts.append(f"{u} → 有效「{a.get('title','')[:24]}」")
        elif a.get("probe") == "BAD":
            n_bad += 1
            parts.append(f"{u} → 无效(软404)")
        else:
            n_unk += 1
            parts.append(f"{u} → unknown({a.get('probe')})")
    return {"note": "；".join(parts) or "skill输出未含帮助文档链接",
            "ok": n_ok, "bad": n_bad, "unknown": n_unk}


def selfcheck():
    a = {"id": "T1", "url": "https://help.aliyun.com/zh/simple-application-server/x",
         "excerpt": "一台轻量应用服务器实例只能挂载一块数据盘", "probe": "OK", "title": "挂载数据盘"}
    a["sha256"] = hashlib.sha256(a["excerpt"].encode()).hexdigest()
    assert sha_ok(a) is True
    bad = dict(a, excerpt="一台轻量应用服务器实例只能挂载两块数据盘")
    assert sha_ok(bad) is False
    assert sha_ok({"id": "x"}) is False
    n = doc_url_note(["https://help.aliyun.com/zh/simple-application-server/never-probed"])
    assert n["unknown"] == 1 and n["ok"] == 0
    assert doc_url_note([])["ok"] == 0
    print("[selfcheck] _anchors OK")


if __name__ == "__main__":
    selfcheck()
