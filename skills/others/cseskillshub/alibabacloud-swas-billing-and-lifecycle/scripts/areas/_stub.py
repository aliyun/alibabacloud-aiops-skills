#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unbuilt domain stub: direction + clarification + convergence. Never hard-answers.

Discipline (borrowed from the SAS suite's proven stub): an unbuilt area must not
pretend to diagnose, must not fabricate a root cause, and must not silently drop the
intent. It states what is known, what is needed, and where it converges.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
REF = os.path.join(os.path.dirname(os.path.dirname(HERE)), "references")


def _ownership():
    try:
        with open(os.path.join(REF, "symptom-ownership.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def run(scene, ctx):
    own = _ownership()
    fam = (own.get("unbuilt") or {}).get(scene) or {}
    q = ctx.get("first_question") or ""
    findings = [f"该子场景（{scene}）本轮尚未实现诊断链，不给出根因结论。"]
    steps = []
    if fam.get("direction"):
        steps.append("可先确认的方向：" + fam["direction"])
    need = fam.get("need_input") or ["实例ID（32位）与地域", "具体现象与报错原文", "问题开始时间"]
    steps.append("请补充：" + "；".join(need))
    dispositions = [{"intent": q or scene, "disposition": "queued",
                     "reason_code": "AREA_NOT_BUILT",
                     "reason": "子场景未实现，收敛到信息补齐后再判定",
                     "wake_condition": "客户补齐上述信息"}]
    if fam.get("handoff_target"):
        dispositions.append({"intent": q or scene, "disposition": "handoff",
                             "reason_code": "OWNERSHIP_OTHER_SKILL",
                             "reason": f"归属 {fam['handoff_target']}",
                             "excluded": [], "need_verify": need,
                             "progress_path": "转对应技能或人工"})
    safety = ["未实现诊断链时不得声称已定位或已解决；不得代执行任何变更"]
    return {"scene": scene, "root_cause": {"object": scene, "mechanism": None,
                                          "trigger": None, "confidence": "unbuilt"},
            "findings": findings, "steps": steps, "cmds": [],
            "dispositions": dispositions, "safety": safety, "docs": [],
            "unverified": ["根因", "排查路径", "解决方案"]}


def selfcheck():
    r = run("stub/未建域", {"first_question": "实例连不上"})
    assert r["root_cause"]["mechanism"] is None
    assert r["dispositions"][0]["disposition"] == "queued"
    assert any("不得声称已定位" in s for s in r["safety"])
    print("[selfcheck] _stub OK")


if __name__ == "__main__":
    selfcheck()