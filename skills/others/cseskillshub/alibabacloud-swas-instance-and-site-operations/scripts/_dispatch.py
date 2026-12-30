#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Cross-pack dispatch: peer forwarding with first-touched-pack fallback (28号).

Rules:
  * Knowledge sharing is NOT a hop: consultative intents are answered locally from
    references/cross-domain-consult.json and never forwarded.
  * Execution ownership IS a hop: when a peer pack owns the scene, forward.
  * First-touched-pack fallback: if no peer owns it, this pack still answers via the
    stub (direction + clarification + convergence). Never drop the intent.
  * Forwarding is opt-in (--forward). Default emits a structured handoff record only,
    so a dry run never executes another package.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
REF = os.path.join(PKG, "references")
SUITE_ROOT = os.path.dirname(PKG)
PLATFORM_URL = "https://skills.aliyun.com"


def platform_page_url(pack_name):
    return "%s/skills/%s" % (PLATFORM_URL, pack_name)


def platform_download_url(pack_name):
    return "%s/api/public/skills/%s/download" % (PLATFORM_URL, pack_name)


_REG = None


def registry():
    global _REG
    if _REG is None:
        try:
            with open(os.path.join(REF, "pack-registry.json"), encoding="utf-8") as fh:
                _REG = json.load(fh)
        except (OSError, ValueError):
            _REG = {"self": "", "packs": []}
    return _REG


def self_name():
    return registry().get("self") or os.path.basename(PKG)


def local_pack():
    me = self_name()
    for p in registry().get("packs") or []:
        if p.get("name") == me:
            return p
    return {"name": me}


def local_pack_id():
    return local_pack().get("pack_id") or ""


def pack_by_id(pack_id):
    for p in registry().get("packs") or []:
        if p.get("pack_id") == pack_id:
            return p
    return None


def owner_of(scene):
    """Which pack owns a scene? Returns pack dict or None."""
    for p in registry().get("packs") or []:
        if scene in (p.get("built") or []):
            return p
    dom = (scene or "").split("/")[0]
    for p in registry().get("packs") or []:
        if dom in (p.get("domains") or []):
            return p
    return None


def peer_entry(pack):
    entry = pack.get("entry") if isinstance(pack, dict) else ""
    if not entry:
        return None
    path = os.path.join(SUITE_ROOT, pack["name"], "scripts", entry)
    return path if os.path.exists(path) else None


def peer_catalog():
    try:
        with open(os.path.join(REF, "peer-skills.json"), encoding="utf-8") as fh:
            return json.load(fh).get("peers") or []
    except (OSError, ValueError):
        return []


def resolve_peer_scene(pack_name, scene):
    """Map a taxonomy/routing scene to the target peer routing-table built scene."""
    if not scene:
        return scene
    built = []
    rt = os.path.join(SUITE_ROOT, pack_name, "references", "routing-table.json")
    try:
        with open(rt, encoding="utf-8") as fh:
            built = list((json.load(fh) or {}).get("built") or [])
    except (OSError, ValueError):
        built = []
    if not built:
        for p in peer_catalog():
            if p.get("name") == pack_name:
                built = list(p.get("built") or [])
                break
    if not built:
        return scene
    if scene in built:
        return scene
    suffix = str(scene).split("/", 1)[-1]
    hits = sorted(s for s in built if str(s).split("/", 1)[-1] == suffix)
    return hits[0] if hits else scene


def peer_for_decision(jd):
    """Return peer handoff plan when a dispatched joint decision belongs to another pack."""
    if not isinstance(jd, dict) or jd.get("status") != "dispatched":
        return None
    pid = jd.get("pack")
    if not pid or pid == local_pack_id():
        return None
    p = pack_by_id(pid)
    if not p or p.get("name") == self_name():
        return None
    scene = resolve_peer_scene(p["name"], jd.get("scene") or "")
    available = peer_entry(p) is not None
    out = {"action": "forward" if available else "handoff_unavailable",
           "target_pack": p["name"], "pack_id": pid, "scene": scene,
           "available": available,
           "reason": ("execution ownership belongs to peer pack" if available
                      else "peer pack entry not available in this installation")}
    if not available:
        out["platform_url"] = platform_page_url(p["name"])
        out["platform_download_url"] = platform_download_url(p["name"])
        out["install_guidance"] = ("Open %s and download %s yourself; this skill never downloads or executes another skill."
                                   % (platform_page_url(p["name"]), platform_download_url(p["name"])))
    return out


def _scan_peer_scenes(pack, scenes, low, facts):
    out = []
    built = set(pack.get("built") or (scenes or {}).keys())
    for name, spec in (scenes or {}).items():
        if name not in built:
            continue
        toks = [x for x in (spec.get("tokens") or []) if x]
        hit = [x for x in toks if x.lower() in low]
        if not hit:
            continue
        need_any = spec.get("need_any") or []
        if need_any and not any(x.lower() in low for x in need_any):
            continue
        req = spec.get("semantic_requires") or []
        missing = [r for r in req if not (facts or {}).get(r)]
        out.append({"scene": name, "pack": pack["name"], "hit_tokens": hit,
                    "semantic_ok": not missing, "missing": missing,
                    "available": peer_entry(pack) is not None})
    return out


def peer_candidates(text, facts):
    """Scan the embedded peer catalog (single-pack safe), falling back to sibling
    routing tables only when the embedded catalog is absent."""
    low = (text or "").lower()
    out = []
    me = self_name()
    catalog = peer_catalog()
    if catalog:
        for p in catalog:
            if p.get("name") == me:
                continue
            out.extend(_scan_peer_scenes(p, p.get("scenes") or {}, low, facts))
    else:
        for p in registry().get("packs") or []:
            if p["name"] == me:
                continue
            rt = os.path.join(SUITE_ROOT, p["name"], "references", "routing-table.json")
            try:
                with open(rt, encoding="utf-8") as fh:
                    table = json.load(fh)
            except (OSError, ValueError):
                continue
            out.extend(_scan_peer_scenes(p, table.get("subscenes") or {}, low, facts))
    out.sort(key=lambda x: (not x["semantic_ok"], -len(x["hit_tokens"])))
    return out


def decide(local_status, scene, candidates, text="", facts=None):
    """local_status from _routing.dispatch. Returns action for the orchestrator."""
    me = self_name()
    if local_status == "dispatched":
        return {"action": "run_local", "scene": scene}
    pool = list(candidates or [])
    if not pool or local_status in ("no_candidate", "pending_main", "ambiguous"):
        for pc in peer_candidates(text, facts):
            if pc["semantic_ok"]:
                pool.append({"scene": pc["scene"], "pack": pc["pack"]})
    unavailable = None
    for c in pool:
        sc = c.get("scene") if isinstance(c, dict) else c
        p = owner_of(sc)
        if isinstance(c, dict) and c.get("pack"):
            p = next((x for x in registry().get("packs") or [] if x["name"] == c["pack"]), p)
        if p and p["name"] != me:
            if peer_entry(p) is None:
                if unavailable is None:
                    unavailable = {"action": "handoff_unavailable", "target_pack": p["name"],
                                   "pack_id": p.get("pack_id", ""),
                                   "scene": resolve_peer_scene(p["name"], sc),
                                   "platform_url": platform_page_url(p["name"]),
                                   "platform_download_url": platform_download_url(p["name"]),
                                   "install_guidance": ("Open %s and download %s yourself; this skill never downloads or executes another skill."
                                                        % (platform_page_url(p["name"]), platform_download_url(p["name"]))),
                                   "reason": "execution ownership belongs to peer pack, but the peer package is not installed"}
                continue
            return {"action": "forward", "target_pack": p["name"], "scene": sc,
                    "reason": "execution ownership belongs to peer pack"}
    if unavailable:
        return unavailable
    if local_status == "out_of_scope":
        return {"action": "handoff_out", "reason": "product gate: not SWAS (e.g. ECS i-/d- form)"}
    return {"action": "fallback_local", "scene": (pool[0].get("scene") if pool and isinstance(pool[0], dict) else scene),
            "reason": "no peer owns it; first-touched pack answers via stub (never drop)"}


def forward(pack_name, argv, timeout=600):
    """Execute a peer pack entry. Opt-in only; returns its stdout/stderr/exit code."""
    pack = next((p for p in registry().get("packs") or [] if p["name"] == pack_name), None)
    if not pack:
        return {"ok": False, "reason": "unknown peer pack"}
    entry = peer_entry(pack)
    if not entry:
        return {"ok": False, "reason": "peer entry not found on disk", "pack": pack_name}
    cmd = [sys.executable, entry] + list(argv)
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "reason": "peer timeout", "pack": pack_name}
    return {"ok": p.returncode == 0, "pack": pack_name, "exit_code": p.returncode,
            "stdout": p.stdout, "stderr": p.stderr[:400]}


def selfcheck():
    r = registry()
    assert r.get("self") and r.get("packs"), "registry must be populated at build time"
    names = {p["name"] for p in r["packs"]}
    assert r["self"] in names
    for p in r["packs"]:
        assert p.get("pack_id") in ("P1", "P2", "P3"), "registry pack_id required"
    me = self_name()
    assert decide("dispatched", "x/ y", [])["action"] == "run_local"
    assert isinstance(peer_candidates("宝塔面板打不开", {"panel_access_or_config": True}), list)
    assert decide("out_of_scope", None, [])["action"] == "handoff_out"
    d = decide("no_candidate", None, [])
    assert d["action"] == "fallback_local"          # 兜底：绝不丢意图
    assert PLATFORM_URL == "https://skills.aliyun.com"
    assert platform_page_url("demo-pack") == "https://skills.aliyun.com/skills/demo-pack"
    assert platform_download_url("demo-pack") == "https://skills.aliyun.com/api/public/skills/demo-pack/download"
    peers = [p for p in r["packs"] if p["name"] != me]
    available = [p for p in peers if p.get("built") and peer_entry(p) is not None]
    if available:
        d2 = decide("pending_main", None, [{"scene": available[0]["built"][0]}])
        assert d2["action"] == "forward" and d2["target_pack"] == available[0]["name"]
    other_pid = next((p.get("pack_id") for p in peers), None)
    if other_pid:
        d3 = peer_for_decision({"status": "dispatched", "pack": other_pid, "scene": "S1/SSH连接失败"})
        assert d3 and d3["pack_id"] == other_pid and d3["target_pack"]
        assert "platform_url" not in d3 or d3["available"]
    assert peer_for_decision({"status": "pending_main"}) is None
    assert forward("no-such-pack", [])["ok"] is False
    print("[selfcheck] _dispatch OK")


if __name__ == "__main__":
    selfcheck()
