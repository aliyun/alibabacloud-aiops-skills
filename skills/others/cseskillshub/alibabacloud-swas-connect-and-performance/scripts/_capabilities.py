#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SWAS capability profile + action capability gate (strictly read-only delivery).

The capability table (references/action-capabilities.base.json) is the single
source of truth for:

- which read actions may cross the OpenAPI throat;
- forbidden financial-proxy / credential / other-account categories;
- read-only boundary guidance for change requests (never executed).

Only ``swas_read_v0`` exists. Any unknown profile name fails closed to
``swas_read_v0``; this package performs read-only diagnostics only.
"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
REF = os.path.join(os.path.dirname(HERE), "references")
CAP_PATH = os.path.join(REF, "action-capabilities.json")
BASE_PATH = os.path.join(REF, "action-capabilities.base.json")

DEFAULT_PROFILE = "swas_read_v0"
_CAP = None


def load():
    global _CAP
    if _CAP is None:
        path = CAP_PATH if os.path.exists(CAP_PATH) else BASE_PATH
        with open(path, encoding="utf-8") as fh:
            _CAP = json.load(fh)
    return _CAP


def default_profile():
    return load().get("default_profile") or DEFAULT_PROFILE


def resolve_profile(profile=None):
    """Return (canonical_name, profile_obj, unknown_requested).

    Only the default read-only profile is valid; any other requested profile
    fails closed with unknown_requested=True.
    """
    data = load()
    requested = (profile or os.environ.get("SWAS_CAPABILITY_PROFILE") or "").strip()
    name = default_profile()
    if not requested or requested == name:
        return name, data.get("profiles", {}).get(name) or {}, False
    return name, data.get("profiles", {}).get(name) or {}, True


def profile_label(profile=None):
    _, obj, _ = resolve_profile(profile)
    return obj.get("label") or "readonly"


def profile_summary(profile=None):
    name, obj, unknown = resolve_profile(profile)
    return {
        "profile": name,
        "label": obj.get("label") or "readonly",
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
            # "取消自动续费 / 关闭续费" is a legitimate self-service configuration
            # question, not a financial proxy. Only skip when the matched span is a
            # cancellation, not when it explicitly asks for refund/voucher/payment.
            if excluded and re.search(r"(退款|退费|退钱|退还|退回|返还|返回|补偿|赔付|代金券|优惠券|减免|下单|支付|付款|充值|提现)", hit) is None:
                if re.search(r"(关闭|取消|停用|终止).{0,8}(自动续费|续订|续约|续费)", hit):
                    continue
            return {"category": cat, "matched": hit,
                    "reason_code": spec.get("reason_code"),
                    "disclosure_kind": spec.get("disclosure_kind") or "forbidden_refusal"}
    return None


def _change_signal(text, data):
    """Return (change_request, change_request_howto) from one text."""
    t = str(text or "")
    _wi = (data or {}).get("change_request_patterns") or {}
    _verbs = _wi.get("mutating_verbs") or (
        r"关闭|关掉|停掉|停止|取消|释放|删除|删掉|重启|重装|重置|初始化|放行|开放|添加|新增|"
        r"创建|修改|变更|升级|降配|扩容|续费|续订|退订|退款|解绑|绑定|禁用|启用|执行|运行|"
        r"安装|卸载|快照|备份|回滚|还原|迁移|过户")
    _req = _wi.get("request_markers") or (
        r"帮我|请帮|代我|代为|替我|你们帮|请求|请协助|请先|要求|人工|直接")
    _wire = re.compile(rf"(?:{_req}).{{0,16}}(?:{_verbs})|^(?:请|麻烦)?(?:{_verbs})")
    _howto = re.compile(rf"(?:怎么|如何|在哪|哪里|入口|步骤|教程).{{0,16}}(?:{_verbs})"
                        rf"|(?:{_verbs}).{{0,8}}(?:怎么|如何|在哪|哪里|入口|步骤)")
    _ask = re.compile(rf"(?:可以|能否|能不能|是否|要不要|需要|想|打算).{{0,8}}(?:{_verbs})")
    _howto_change = bool(_howto.search(t))
    _ask_change = bool(_ask.search(t))
    if _wire.search(t) or _howto_change or _ask_change:
        return True, bool(_howto_change and not _wire.search(t) and not _ask_change)
    return False, False


def classify_request(text, profile=None, ticket=None):
    """Classify an utterance for the strictly read-only capability profile.

    Only forbidden classes and a generic change-intent signal are evaluated; no
    action is ever marked executable.
    """
    data = load()
    name, obj, unknown = resolve_profile(profile)
    text = str(text or "")
    ticket = ticket or {}
    forbidden = forbidden_match(text)
    change_req, change_req_howto = False, False
    if not forbidden:
        change_req, change_req_howto = _change_signal(text, data)
        _ctx_fin = re.compile(r"退款|退费|退钱|退货|退换|退订|续费|续订|支付|付款|充值|代金券|优惠券|补偿|赔付|额度|券|款")
        _tlen = len(re.sub(r"\s+", "", text))
        if not change_req and ticket.get("history"):
            for _h in list(ticket.get("history"))[-4:]:
                if not isinstance(_h, str) or not _h.strip():
                    continue
                _fm = forbidden_match(_h)
                if _fm and (_ctx_fin.search(text) or _tlen <= 16):
                    forbidden = _fm
                    break
                if not change_req and _tlen <= 20 and _change_signal(_h, data)[0]:
                    change_req = True
    return {
        "profile": name,
        "profile_label": obj.get("label") or "readonly",
        "profile_unknown": bool(unknown),
        "forbidden": forbidden,
        "change_request": change_req,
        "change_request_howto": bool(change_req_howto),
    }


# ── R3-4 capability plan（能力计划 → 取证覆盖）────────────────────────────
# 对齐 references/selfcheck-first.json 的「可自查的客观信息」：每个域首轮该做的只读取证。
_DOMAIN_READ_PLAN = {
    "S1": ["ListInstances", "DescribeCloudAssistantStatus"],
    "S2": ["ListInstances", "ListFirewallRules"],
    "S3": ["ListInstances", "ListInstancesTrafficPackages", "DescribeMonitorData", "ListFirewallRules"],
    "S4": ["ListInstances", "DescribeMonitorData"],
    "S5": ["ListInstances", "ListDisks", "ListFirewallRules"],
    "S6": ["ListInstances", "ListImages", "ListCustomImages"],
    "S7": ["ListInstances", "ListDisks", "ListSnapshots", "DescribeMonitorData"],
    "S8": ["ListInstances", "ListInstancePlansModification"],
    "S9": ["ListInstances", "ListRegions"],
    "S10": ["ListInstances", "ListFirewallRules"],
    "S11": ["ListInstances", "ListFirewallRules"],
}
_AREA_DOMAIN = {"bandwidth": "S3", "firewall": "S2", "disk": "S7", "connect": "S1",
                "panel": "S5", "site": "S5", "refund": "S8", "billing": "S8",
                "migrate": "S9", "domain": "S11", "console": "S5", "security": "S10"}


def read_plan(scene=None):
    """R3-4：按场景域给出首轮只读取证计划（taxonomy 'S3/..' 或 area 'bandwidth/..' 均可）。"""
    sc = str(scene or "")
    dom = sc.split("/", 1)[0]
    code = dom if dom in _DOMAIN_READ_PLAN else _AREA_DOMAIN.get(dom)
    return list(_DOMAIN_READ_PLAN.get(code or "") or ["ListInstances"])


_ACTION_EVIDENCE = {
    "ListInstances": "已核对当前凭证账号下的实例列表",
    "ListDisks": "已核对磁盘清单",
    "ListSnapshots": "已核对快照列表",
    "ListCustomImages": "已核对自定义镜像",
    "ListImages": "已核对镜像列表",
    "ListFirewallRules": "已核对防火墙规则",
    "ListInstancesTrafficPackages": "已核对流量包",
    "DescribeMonitorData": "已核对监控数据",
    "DescribeCloudAssistantStatus": "已核对云助手状态",
    "DescribeInvocationResult": "已核对云助手执行结果",
    "ListInstancePlansModification": "已核对可升级套餐",
    "ListPlans": "已核对套餐规格",
    "ListRegions": "已核对地域列表",
    "DescribePrice": "已询价",
}


def capability_plan(scene=None, client=None):
    """R3-4/R4-4：能力计划 → 实际取证 → 证据覆盖 + 客户可读证据句（审计字段，不进对客文案）。"""
    called = sorted({c.get("action") for c in (client.calls if client else []) if c.get("action")})
    planned = read_plan(scene)
    missing = [a for a in planned if a not in called]
    cov = round(len(set(planned) & set(called)) / len(planned), 2) if planned else None
    prof = getattr(client, "capability_profile", None) or default_profile()
    lines = [_ACTION_EVIDENCE.get(a) or ("已核对 " + a) for a in called]
    return {"profile": prof, "scene": scene, "planned_reads": planned,
            "read_actions_called": called, "missing_reads": missing, "coverage": cov,
            "evidence_lines": lines}

def plan_metadata(client, region):
    """Fetch ListPlans once and map PlanId -> plan metadata (PlanType/DiskType/...)."""
    if client is None:
        return {}
    plans, _ = client.run_paged("ListPlans", {}, region=region, list_key="Plans")
    return {p.get("PlanId"): p for p in plans if isinstance(p, dict) and p.get("PlanId")}


def same_family_modification_plans(plans, me, meta):
    """Filter ListInstancePlansModification items by current PlanType via ListPlans meta.

    ListInstancePlansModification items do NOT carry PlanType (live-verified
    2026-12-22); callers must map PlanId -> PlanType through ListPlans.
    """
    me = me or {}
    meta = meta or {}
    cur_type = me.get("PlanType") or (meta.get(me.get("PlanId")) or {}).get("PlanType")
    if not cur_type:
        return []
    return [x for x in (plans or [])
            if isinstance(x, dict)
            and ((meta.get(x.get("PlanId")) or {}).get("PlanType") or x.get("PlanType")) == cur_type]


def disclosure_template(kind):
    return (load().get("disclosure_templates") or {}).get(kind) or ""


def disclosure_kinds():
    return list(load().get("disclosure_kinds") or ["none"])


def capability_turn(rep, question, profile=None, state=None, client=None, ctx=None):
    """Apply the read-only capability decision to an assembled SWAS report.

    - forbidden category (any profile)   -> refused (never handoff)
    - change request                     -> READONLY_GUIDE_ONLY self-serve guidance
    No change API call is ever attempted.
    """
    rep = dict(rep or {})
    st = state if isinstance(state, dict) else {}
    ctx = dict(ctx or {})
    name, obj, unknown = resolve_profile(profile)
    label = obj.get("label") or "readonly"
    _hist = []
    for _h in (st.get("history") or [])[-4:]:
        _t = _h.get("text") if isinstance(_h, dict) else str(_h or "")
        if _t and _t.strip():
            _hist.append(_t.strip())
    cap = classify_request(question, name, {"history": _hist})

    rep["capability_profile"] = name
    rep["capability_decision"] = {
        "profile": name,
        "profile_label": label,
        "profile_unknown": bool(unknown),
        "forbidden_category": (cap.get("forbidden") or {}).get("category"),
        "forbidden_reason_code": (cap.get("forbidden") or {}).get("reason_code"),
        "change_request": bool(cap.get("change_request")),
    }

    dispositions = list(rep.get("dispositions") or [])

    def _has_disp(kind, codes=None):
        for d in dispositions:
            if not isinstance(d, dict) or d.get("disposition") != kind:
                continue
            if codes is None or d.get("reason_code") in codes:
                return True
        return False

    if cap.get("forbidden"):
        f = cap["forbidden"]
        dispositions = [d for d in dispositions
                        if not (isinstance(d, dict) and d.get("disposition") == "handoff")]
        if not any(isinstance(d, dict) and d.get("disposition") == "refused" for d in dispositions):
            dispositions.append({
                "intent": str(question or "")[:60],
                "disposition": "refused",
                "reason_code": f.get("reason_code") or "FORBIDDEN_CLASS",
                "reason": "属禁止类，不代执行也不转派为代执行",
                "must_say": ["我这边无法执行", "需您本人操作"],
            })

    elif cap.get("change_request"):
        code = "READONLY_GUIDE_ONLY"
        if not _has_disp("handoff", (code,)):
            dispositions.append({
                "intent": str(question or "")[:60],
                "disposition": "handoff",
                "reason_code": code,
                "reason": "本技能当前只读，不能代您操作",
                "handoff_target": "客户自行执行",
            })
        rep["action_boundary"] = {
            "status": "not_allowed",
            "executed": False,
            "reason": code,
            "disclosure_kind": "selfserve_readonly",
            "disclosure_required": True,
        }

    rep["dispositions"] = dispositions
    return rep


def selfcheck():
    assert default_profile() == "swas_read_v0"
    n, o, unk = resolve_profile(None)
    assert n == "swas_read_v0" and unk is False
    n2, o2, unk2 = resolve_profile("does-not-exist")
    assert n2 == "swas_read_v0" and unk2 is True
    n3, o3, unk3 = resolve_profile("legacy_unknown")
    assert n3 == "swas_read_v0" and unk3 is True
    assert forbidden_match("请帮我申请退款").get("category") == "financial_proxy"
    assert forbidden_match("帮我取消自动续费") is None
    assert forbidden_match("把密码发我一下").get("category") == "credential"
    assert forbidden_match("帮我查一下别人的账号").get("category") == "other_account"
    r2 = classify_request("帮我放行 TCP 22 端口", "swas_read_v0")
    assert r2["change_request"] is True
    assert disclosure_template("selfserve_readonly")
    assert "selfserve_readonly" in disclosure_kinds()
    print("[selfcheck] _capabilities OK")


if __name__ == "__main__":
    selfcheck()
