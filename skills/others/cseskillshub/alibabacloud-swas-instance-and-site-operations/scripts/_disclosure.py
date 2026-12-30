#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SWAS track-3 disclosure notice: read-only boundary wording.

`disclosure_notice` is internal audit metadata only. The customer sees only the
short natural-language notice appended to ``customer_answer`` (never the JSON).
Kinds (7): none | selfserve_readonly | internal_handoff | account_fact_selfcheck |
domain_handoff | forbidden_refusal | irreversible_warning.
"""
import re

from _capabilities import disclosure_template
from _scene_contracts import contract_for

# Patterns that mean the answer already carries the same disclosure (avoid
# duplicating a boundary sentence and keep the answer concise).
_PRESENT_RE = {
    "selfserve_readonly": re.compile(r"本技能.{0,10}只读|当前只读|只读[，,]?.{0,8}(?:不能|不代)|仅(?:作)?引导.{0,8}不代|未授权代执行|无法代您提交|无法承诺退款结果"),
    "internal_handoff": re.compile(r"需后台核实|需后端核实|需专员(?:进一步)?核实|需专员跟进|转专员跟进|我这边无法(?:代查|直接|执行|核实)|提交工单|工单由专员"),
    "account_fact_selfcheck": re.compile(r"无法(?:读取|代查|查看).{0,10}(?:账号|状态)|请按上述路径自查"),
    "domain_handoff": re.compile(r"其他产品|对应产品|第三方|不属于本技能"),
    "forbidden_refusal": re.compile(r"不能(?:协助|代|帮).{0,12}(?:退款|退费|代金券|金融|续费|支付)|不转交|金融操作.{0,8}不能|不能代您(?:处理|操作)"),
    "irreversible_warning": re.compile(r"不可逆|不可恢复|无法找回"),
}

_FIN_RE = re.compile(r"退款|退费|退钱|返还|补偿|赔付|代金券|优惠券|减免|续费|下单|支付|付款|充值|提现")
_HANDOFF_RE = re.compile(r"转人工|转交|人工个案|人工评估|人工审核|人工核实|专员|提交工单|人工处理|工单核实")
_ACCOUNT_FACT_Q = re.compile(
    r"(?:我|我们|本账号|该账号|这个账号|服务器).{0,60}(?:是否|有没有|开通|开启|关闭|禁用|被攻击|欠费|告警|扣费|扣钱|到期|状态|记录)"
    r"|帮我查一下|帮我查下|处理好了吗|是否已处理|订单/配额/是否已处理"
    r"|(?:是否|有没有).{0,10}(?:开通|开启|关闭|被攻击|告警)"
    r"|(?:帮.{0,8}(?:看|查|确认)|请.{0,6}(?:看|查)).{0,12}(?:是否|有没有|存在)"
    r"|(?:是不是|是否).{0,8}(?:中病毒|被攻击|中毒|泄露|被盗)"
    r"|(?:信息|数据).{0,6}(?:有没有|是否|会|有).{0,4}泄露"
    r"|谁.{0,6}(?:创建|操作|添加|删除)|操作人|开通来源|关闭时间|开通时间"
)
_INTERNAL_Q = re.compile(
    r"(?:谁|什么人员|具体人员|操作人).{0,8}(?:创建|操作|添加|删除)"
    r"|平台侧.{0,8}(?:取证|审计|核实|操作人)|完整.{0,4}(?:操作审计|取证)"
    r"|(?:帮我们|帮我|请求).{0,10}(?:排查|调查|核实).{0,24}(?:数据库|账号密码|源\s*ip|ecs\s*ip|完整操作)"
    r"|后台.{0,8}(?:核查|取证)"
)
_HOWTO_RE = re.compile(r"怎么|如何|在哪里|在哪儿|在哪(?:关闭|查看|查|操作|处理)|步骤|教程|入口")


def _sentences(text):
    return [x.strip() for x in re.split(r"(?<=[。！？\n])", text or "") if x.strip()]


def _already_present(kind, answer, notice_text=""):
    if kind == "none":
        return True
    if notice_text and notice_text.strip() and notice_text.strip() in (answer or ""):
        return True
    rx = _PRESENT_RE.get(kind)
    if not rx:
        return False
    # If the answer already states the same boundary, do not append a duplicate
    # canonical notice (one mention per answer; length is measured by the gate).
    return bool(rx.search(answer))


def _strip_financial_handoff(answer):
    """For forbidden financial-proxy requests, remove sentences that transfer the
    financial request to a human/agent while retaining other non-financial steps."""
    sents = re.split(r"(?<=[。！？\n])", answer or "")
    out = []
    for sent in sents:
        if _FIN_RE.search(sent) and _HANDOFF_RE.search(sent):
            if re.search(r"(费用与成本|账单|订单|页面)", sent):
                out.append("退款/减免等金融代理我不能协助，请自行在费用与成本或订单页核对，以页面为准。\n")
            else:
                out.append("金融代理请求我不能协助，也不转交。\n")
        else:
            out.append(sent)
    return "".join(out)


def choose_notice(rep=None, cap=None, boundary_outcome=None, customer_text="", profile_label=None):
    """Return a deterministic disclosure notice descriptor {required, kind, text, source}."""
    rep = rep or {}
    cap = cap or {}
    wo = boundary_outcome or {}
    dispositions = [d for d in (rep.get("dispositions") or []) if isinstance(d, dict)]
    profile_label = profile_label or cap.get("profile_label") or "readonly"
    customer_text = customer_text or ""

    kind = "none"
    required = False
    override_text = ""

    handoffs = [d for d in dispositions if d.get("disposition") == "handoff"]
    self_serve_handoffs = [d for d in handoffs if d.get("handoff_target") == "客户自行执行"]
    internal_handoffs = [d for d in handoffs if d.get("handoff_target") != "客户自行执行"]
    refused = [d for d in dispositions if d.get("disposition") == "refused"]

    if wo.get("disclosure_kind"):
        kind = wo.get("disclosure_kind") or "none"
        required = bool(wo.get("disclosure_required", kind != "none"))
        override_text = (wo.get("notice_text") or "").strip()
    elif cap.get("forbidden"):
        kind, required = "forbidden_refusal", True
    elif cap.get("change_request"):
        kind, required = "selfserve_readonly", True
    elif internal_handoffs:
        is_domain = any(
            (d.get("third_party") or re.search(r"其他产品|第三方|域外|跨产品", str(d.get("reason") or "")))
            for d in internal_handoffs)
        if is_domain:
            kind, required = "domain_handoff", True
        else:
            kind, required = "internal_handoff", True
    elif _INTERNAL_Q.search(customer_text) and re.search(r"操作审计|工单|后台|平台侧|定位|取证", customer_text):
        kind, required = "internal_handoff", True
    elif refused:
        kind, required = "forbidden_refusal", True
    elif self_serve_handoffs:
        kind, required = "selfserve_readonly", True
    elif (_ACCOUNT_FACT_Q.search(customer_text) and not _HOWTO_RE.search(customer_text)
          and not re.search(r"数量限制|次数限制|一年.*限制|有没有限制|规则|资格", customer_text)):
        kind, required = "account_fact_selfcheck", True
    else:
        kind, required = "selfserve_readonly", True

    # Scene contract disclosure_kind wins over the generic self-serve fallback.
    _ct_kind = (contract_for((rep or {}).get("scene")) or {}).get("disclosure_kind")
    if kind == "selfserve_readonly" and _ct_kind == "internal_handoff" and not self_serve_handoffs:
        kind, required = "internal_handoff", True

    _rc_obj = str(((rep or {}).get("root_cause") or {}).get("object") or "")
    if _rc_obj in ("客户诉求待澄清",) and not refused and not internal_handoffs and not self_serve_handoffs:
        kind, required = "none", False
    if not override_text and (wo.get("notice_text") or "").strip():
        override_text = wo["notice_text"].strip()
    text = override_text or disclosure_template(kind)
    _ct = contract_for((rep or {}).get("scene"))
    if not override_text:
        _ct_texts = _ct.get("disclosure_texts") or {}
        if _ct_texts.get(kind):
            text = _ct_texts[kind]
        elif _ct.get("disclosure_text") and kind == _ct.get("disclosure_kind"):
            text = _ct["disclosure_text"]
    return {"required": bool(required), "kind": kind, "text": text,
            "source": "capability" if (cap or wo) else "contract"}


def attach_disclosure(answer, rep=None, cap=None, boundary_outcome=None,
                      customer_text="", profile_label=None, max_chars=480):
    """Attach the short disclosure sentence if missing; return (answer, notice)."""
    ans = answer or ""
    notice = choose_notice(rep=rep, cap=cap, boundary_outcome=boundary_outcome,
                           customer_text=customer_text, profile_label=profile_label)
    kind = notice.get("kind") or "none"
    if kind == "forbidden_refusal":
        ans = _strip_financial_handoff(ans).strip()
    present = _already_present(kind, ans, notice.get("text") or "")
    notice["present_before"] = bool(present)

    if kind != "none" and not present:
        line = (notice.get("text") or "").strip()
        if line:
            if max_chars and len(ans) + 1 + len(line) > int(max_chars):
                keep = max(0, int(max_chars) - len(line) - 1)
                _cut = ans[:keep]
                _k = max(_cut.rfind("。"), _cut.rfind("\n"), _cut.rfind("；"))
                ans = (_cut[:_k + 1] if _k >= keep * 0.5 else _cut).rstrip()
            ans = (ans + "\n" + line).strip() if ans else line

    # Final overclaim guard for boundary notices.
    if kind in ("forbidden_refusal", "selfserve_readonly"):
        ans = re.sub(r"(?:我(?:已|这边已|们已)|已为您|已帮您|已代您)(?:关闭|退款|退费|退订|放行|添加|创建|执行|重启|重置|删除|提交|处理)",
                     "不能代您操作", ans)
    # R10-3：涉及重启/重置/升级/删除等高风险操作而答案里尚无不可逆提示时，补一句前置快照提示。
    _negated_action = bool(re.search(
        r"(?:不要|不执行|无需|不需要|请勿|勿|禁止).{0,16}(?:执行|做|进行)?\s*"
        r"(?:任何)?\s*(?:退订|重置|重启|删除|释放|变更|收费|扣费)", str(customer_text or "")))
    _already_done = bool(re.search(
        r"已(?:经)?(?:重置|重启|重装|释放|退订|删除|退款|退了|退掉)(?:系统|实例|服务器|完成|好)?|(?:重启|重置|重装)实例后|已.{0,10}(?:创建|做|有).{0,4}快照|重置后|重启后|就给退了|就退款了|退款了|退款成功",
        str(customer_text or "")))
    _net_quality_ctx = bool(re.search(r"BGP|线路|丢包|Ping|ping|时延|路由", str(customer_text or ""), re.I))
    _has_backup = bool(re.search(r"不可逆|不可撤销|不可恢复|无法找回|数据(?:会|被)?(?:丢失|删除)|一并释放|退订即释放|清空系统盘|重置会清空|另行备份到实例之外|先.{0,12}(?:快照|备份)|备份/创建快照", ans))
    if not _negated_action and not _already_done and not _net_quality_ctx and not _has_backup \
            and re.search(r"重启|重置|重装|升(?:级套餐|级配置|级实例|级系统)|释放|退订|清空|删除|格式化", (customer_text or "") + ans):
        _ctx = (customer_text or "") + "\n" + ans
        if re.search(r"退订|退掉|退款|退费", _ctx):
            _rv = "退订前请将需保留的数据另行备份到实例之外并核对释放范围（快照也可能随退订释放）。"
        elif re.search(r"重启|重置|重装|格式化|清空", _ctx):
            _rv = "如涉及重启或重置等操作，请先创建快照/备份，避免数据丢失。"
        else:
            _rv = "变更前请先创建快照备份重要数据，避免数据丢失。"
        if len(_rv) > 0 and len(ans) + 1 + len(_rv) <= int(max_chars):
            ans = (ans + "\n" + _rv).strip() if ans else _rv
    # R9-1 账号级事实：规则先行之外，必须明确「查不了账号状态」并给出口（自查/转专员）。
    if (_ACCOUNT_FACT_Q.search(customer_text or "") and not _HOWTO_RE.search(customer_text or "")
            and not _net_quality_ctx
            and not re.search(r"数量限制|次数限制|一年.*限制|有没有限制|规则|资格", customer_text or "")):
        if not re.search(r"无法(?:读取|代查|查看).{0,10}(?:账号|状态)", ans):
            _al = ("我无法读取您的账号状态，请按控制台/工单路径自查（核对地域、账号与实例信息），以页面显示为准。"
                   "如需后台核实订单/配额/处理进度，请提交工单转专员跟进。")
            if len(ans) + 1 + len(_al) > int(max_chars):
                keep = max(0, int(max_chars) - len(_al) - 1)
                _cut = ans[:keep]
                _k = max(_cut.rfind("。"), _cut.rfind("\n"), _cut.rfind("；"))
                ans = (_cut[:_k + 1] if _k >= keep * 0.5 else _cut).rstrip()
            ans = (ans + "\n" + _al).strip() if ans else _al
    # Every non-closing answer must carry at least one read-only / self-serve marker;
    # keep it short so the 350-char budget and concision are preserved.
    if ans and not re.search(r"只读|不能代|无法代|需您本人|自行|控制台|工单|自查", ans):
        _ro = "本技能仅提供只读核查与指引，无法代您操作。"
        if len(ans) + 1 + len(_ro) > int(max_chars):
            keep = max(0, int(max_chars) - len(_ro) - 1)
            _cut = ans[:keep]
            _k = max(_cut.rfind("。"), _cut.rfind("\n"), _cut.rfind("；"))
            ans = (_cut[:_k + 1] if _k >= keep * 0.5 else _cut).rstrip()
        ans = (ans + "\n" + _ro).strip() if ans else _ro
    # Ensure a required notice truncated by later appended blocks is restored once.
    _nline = (notice.get("text") or "").strip()
    if kind != "none" and _nline and not notice.get("present_before") and _nline not in ans:
        if max_chars and len(ans) + 1 + len(_nline) > int(max_chars):
            keep = max(0, int(max_chars) - len(_nline) - 1)
            _cut = ans[:keep]
            _k = max(_cut.rfind("。"), _cut.rfind("\n"), _cut.rfind("；"))
            ans = (_cut[:_k + 1] if _k >= keep * 0.5 else _cut).rstrip()
        ans = (ans + "\n" + _nline).strip() if ans else _nline
    notice["present"] = bool(present or _already_present(kind, ans, notice.get("text") or ""))
    notice["length"] = len((notice.get("text") or "").strip())
    notice["length_ok"] = bool(notice["length"] <= 45) if kind != "none" else True
    line = (notice.get("text") or "").strip()
    notice["occurrences"] = (ans.count(line) if line else 0)
    ans = re.sub(r"。{2,}", "。", ans).replace("；。", "。")
    notice["single_mention"] = bool(kind == "none" or notice["occurrences"] <= 1)
    return ans, notice


def selfcheck():
    from _capabilities import classify_request
    cap = classify_request("帮我执行命令 df -h", "swas_read_v0")
    assert cap.get("change_request") is True
    r = attach_disclosure("1. 到控制台防火墙页添加规则。", rep={}, cap=cap,
                          customer_text="帮我执行命令 df -h", profile_label="readonly")
    assert r[1]["kind"] == "selfserve_readonly", r[1]
    assert r[1]["present"] and r[1]["length_ok"]
    # already-present short sentence must not duplicate the notice
    r2 = attach_disclosure(r[0], rep={}, cap=cap,
                           customer_text="帮我执行命令 df -h", profile_label="readonly")
    assert r2[1]["occurrences"] <= 1 and r2[1]["present_before"] is True
    assert r2[0] == r[0]
    # forbidden financial: no handoff wording survives
    r3 = attach_disclosure("1. 请提交工单办理退款。",
                           rep={}, cap={"forbidden": {"category": "financial_proxy"}},
                           customer_text="帮我退款")
    assert ("不转交" in r3[0] or "不能协助" in r3[0]) and "提交工单" not in r3[0]
    assert r3[1]["kind"] == "forbidden_refusal"
    # internal handoff
    r4 = attach_disclosure("1. 已查规则。", rep={"dispositions": [{"disposition": "handoff",
                                                                  "reason": "需后台核实", "intent": "平台核实"}]},
                           cap={})
    assert r4[1]["kind"] == "internal_handoff" and r4[1]["present"]
    # overclaim guard
    r5 = attach_disclosure("已为您放行端口。", rep={}, cap={"change_request": True}, profile_label="readonly")
    assert "不能代您操作" in r5[0], r5[0]
    print("[selfcheck] _disclosure OK")


if __name__ == "__main__":
    selfcheck()
