#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Internal audit contract for SWAS turns (never concatenated into customer text)."""
from _scene_contracts import contract_for

SCHEMA_VERSION = "swas_audit_contract_v1"


def build(rep):
    rep = rep or {}
    calls = []
    for c in (rep.get("api_calls") or []):
        if not isinstance(c, dict):
            continue
        calls.append({
            "action": c.get("action"),
            "region": c.get("region"),
            "form": c.get("form"),
            "tier": c.get("tier"),
            "params": c.get("params") or {},
        })
    facts = rep.get("api_facts") if isinstance(rep.get("api_facts"), dict) else {}
    fact_states = {}
    for k, v in facts.items():
        if isinstance(v, dict) and v.get("state"):
            fact_states[k] = v.get("state")
        elif isinstance(v, dict) and v.get("_error"):
            fact_states[k] = "unavailable"
        else:
            fact_states[k] = "ok"
    cap = rep.get("capability_evidence") if isinstance(rep.get("capability_evidence"), dict) else {}
    called = cap.get("read_actions_called")
    if not called:
        called = sorted({c.get("action") for c in calls if c.get("action")})
    contract = contract_for(rep.get("scene"))
    return {
        "schema_version": SCHEMA_VERSION,
        "scene": rep.get("scene"),
        "scene_contract": contract.get("disclosure_kind") or "default",
        "route": {
            "scene": rep.get("scene"),
            "routing_status": rep.get("routing_status"),
            "dispatch_decision": rep.get("dispatch_decision") or rep.get("decision") or {},
            "conv_actions": rep.get("conv_actions") or [],
        },
        "capability_evidence": {
            "plan": rep.get("capability_plan") or [],
            "called": called,
            "api_facts_states": fact_states,
            "errors": rep.get("errors") or [],
            "api_blocked": rep.get("api_blocked") or [],
            "api_fallbacks": rep.get("api_fallbacks") or [],
            "http_fallbacks": rep.get("http_fallbacks") or [],
        },
        "api_trace": calls,
        "api_facts": facts,
        "verifiable_facts": rep.get("verifiable_facts") or "",
        "dispositions": rep.get("dispositions") or [],
        "steps": rep.get("steps") or [],
        "safety": rep.get("safety") or [],
        "kb_answers": [x.get("text") for x in (rep.get("kb_answers") or [])
                       if isinstance(x, dict) and x.get("text")],
        "disclosure_notice": rep.get("disclosure_notice") or {},
        "fixture_mode": rep.get("fixture_mode") or "live_or_none",
        "fixture_mock": rep.get("fixture_mock") or {},
        "fixture_validation": rep.get("fixture_validation") or {},
        "facts_source": rep.get("facts_source") or "live_155_or_unknown",
    }


def selfcheck():
    r = build({"scene": "connect/实例启停异常",
               "api_calls": [{"action": "ListInstances", "region": "cn-hangzhou",
                              "form": "plugin", "tier": "auto-read"}],
               "api_facts": {"instance": {"status": "Stopping"}},
               "dispositions": [{"intent": "x", "disposition": "handoff"}]})
    assert r["schema_version"] == SCHEMA_VERSION
    assert r["capability_evidence"]["called"] == ["ListInstances"]
    assert r["capability_evidence"]["api_facts_states"]["instance"] == "ok"
    assert r["scene_contract"] == "internal_handoff"
    print("[selfcheck] _audit OK")


if __name__ == "__main__":
    selfcheck()
