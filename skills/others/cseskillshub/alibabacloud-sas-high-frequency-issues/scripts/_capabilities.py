#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Read-only capability gate for the SAS support skill.

The table is the single source of truth for:
- which read actions may cross the OpenAPI throat;
- forbidden financial-proxy / credential / other-account categories;
- generic mutating-request detection so every change request receives an
  honest self-service boundary instead of a fabricated execution.

This skill is pure read-only: it declares no write actions and has no write
execution path. Unknown capability profiles fail closed to read-only.
"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
REF = os.path.join(os.path.dirname(HERE), "references")
CAP_PATH = os.path.join(REF, "action-capabilities.json")

_CAP = None


def load():
    global _CAP
    if _CAP is None:
        with open(CAP_PATH, encoding="utf-8") as fh:
            _CAP = json.load(fh)
    return _CAP


def default_profile():
    return load().get("default_profile") or "sas_readonly"


def resolve_profile(profile=None):
    """Return (canonical_name, profile_obj, unknown_requested).

    Only the read-only profile exists; any unknown or formerly write-capable
    profile name fails closed to read-only and is reported as unknown.
    """
    data = load()
    requested = (profile or os.environ.get("SAS_CAPABILITY_PROFILE") or "").strip()
    name = default_profile()
    if not requested:
        return name, data["profiles"].get(name) or {}, False
    aliases = data.get("profile_aliases") or {}
    canonical = aliases.get(requested) or (requested if requested in data.get("profiles", {}) else "")
    if canonical != name:
        return name, data["profiles"].get(name) or {}, True
    return name, data["profiles"].get(name) or {}, False


def profile_label(profile=None):
    _, obj, _ = resolve_profile(profile)
    return obj.get("label") or "readonly"


def profile_summary(profile=None):
    name, obj, unknown = resolve_profile(profile)
    return {
        "profile": name,
        "label": obj.get("label") or "readonly",
        "write_enabled": False,
        "allowed_actions": [],
        "unknown_requested": bool(unknown),
        "default_profile": default_profile(),
    }


def allowed_read_actions():
    return {x["action"] for x in (load().get("read_actions") or []) if x.get("action")}


def _any(patterns, text):
    for pat in patterns or []:
        m = re.search(pat, text or "", re.I)
        if m:
            return m.group(0)
    return ""


def forbidden_match(text, profile=None):
    """Return first forbidden category hit, or None. Independent of profile."""
    text = str(text or "")
    for cat, spec in (load().get("forbidden_categories") or {}).items():
        excluded = _any(spec.get("excludes") or [], text)
        for pat in spec.get("patterns") or []:
            m = re.search(pat, text, re.I)
            if not m:
                continue
            hit = m.group(0)
            # "取消自动续费" is a legitimate configuration question, not a
            # financial proxy. Only skip when the matched span is cancellation,
            # not when it explicitly asks for refund/voucher/payment.
            if excluded and re.search(r"(退款|退费|退钱|退还|退回|返还|返回|补偿|赔付|代金券|优惠券|减免|下单|支付|付款|充值|提现)", hit) is None:
                if re.search(r"(关闭|取消|停用|终止).{0,8}(自动续费|续订|续约|续费)", hit):
                    continue
            return {"category": cat, "matched": hit,
                    "reason_code": spec.get("reason_code"),
                    "disclosure_kind": spec.get("disclosure_kind") or "forbidden_refusal"}
    return None


def classify_request(text, profile=None, ticket=None):
    """Classify a customer utterance against the read-only capability boundary.

    Returns a dict with profile, forbidden hit, generic mutating-request flags,
    and read-only capability fields kept for audit compatibility.
    """
    data = load()
    name, obj, unknown = resolve_profile(profile)
    text = str(text or "")
    forbidden = forbidden_match(text)
    generic_write = False
    generic_write_howto = False
    if not forbidden:
        _wi = data.get("write_intent_patterns") or {}
        _verbs = _wi.get("mutating_verbs") or r"关闭|停用|删除|隔离|查杀|扫描|修复|升级|重装|轮换|禁用|解绑|重启|停掉"
        _req = _wi.get("request_markers") or r"帮我|请帮|代我|代为|替我|请求|请协助|请先|要求|人工|直接"
        _how = _wi.get("howto_markers") or r"怎么|如何|在哪|哪里|入口|步骤|流程|教程"
        _wire = re.compile(rf"(?:{_req}).{{0,16}}(?:{_verbs})|^(?:请|麻烦)?(?:{_verbs})")
        _howto_write = bool(re.search(_how, text) and re.search(_verbs, text))
        if (_wire.search(text) or _howto_write):
            generic_write = True
            generic_write_howto = bool(_howto_write and not re.search(_req, text))
    return {
        "profile": name,
        "profile_label": obj.get("label") or "readonly",
        "profile_unknown": bool(unknown),
        "write_enabled": False,
        "forbidden": forbidden,
        "matched_action_id": None,
        "matched_action": None,
        "request_type": "none",
        "inherited_pending": False,
        "allowed_by_profile": False,
        "has_consent": False,
        "consent_required": False,
        "write_supported": False,
        "generic_write": generic_write,
        "generic_write_howto": bool(generic_write_howto),
    }


def disclosure_template(kind):
    return (load().get("disclosure_templates") or {}).get(kind) or ""


def disclosure_kinds():
    return list(load().get("disclosure_kinds") or ["none"])
