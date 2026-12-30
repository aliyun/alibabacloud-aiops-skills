#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SAS 多轮会话编排：宿主保存 ConversationState，本脚本负责会话策略与状态更新。

典型宿主调用（每轮）：
  python3 scripts/sas_conversation.py --turn-json /tmp/turn.json \
      --profile <profile> --json-out /tmp/turn_out.json --answer-out /tmp/answer.txt

turn.json:
  {
    "state": { ... 上一轮返回的 host state，可为 null/省略 ... },
    "turn": {"text": "客户本轮原话", "attachment_ocr": "同轮截图OCR或null"},
    "prior_context": [{"text": "宿主提供的历史客户输入（可选）"}],
    "prior_agent_reply": "宿主提供的历史人工/代理回复（可选）"
  }

输出（对客/宿主可见，不含 audit_contract / ticket_id）:
  {"customer_answer": "...", "state": {...},
   "pending_question": null|{slot,text},
   "status": "clarifying|answered|handoff|awaiting_substantive|awaiting_confirmation",
   "exit_code": 0, 可选 "cardText"/"customerMessage"/"handoffConsentToken"}  # 四个配套技能转交时附 A/B 卡与单次同意令牌
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sas_issue_analyzer as _analyzer  # noqa: E402
import _short_turn  # noqa: E402
from _capabilities import classify_request, resolve_profile  # noqa: E402
from _disclosure import attach_disclosure  # noqa: E402
GREETING = {"人工", "转人工", "人工客服", "人工服务"}
ACK_OR_CLOSING = {"好的", "好", "谢谢", "感谢", "嗯", "哦", "行", "可以的", "没有了",
                  "明白", "收到", "可以", "再见", "目前不需要了", "不需要了"}
MAX_CLARIFY_TOTAL = 4
MAX_CLARIFY_PER_INTENT = 2
ACCOUNT_FACT_SCENE = "billing/账号级付费产品自查"

# ——— 轻量（SWAS）借鉴：槽位 P/C/E 三分 ———
# P = 平台事实（API/控制台可自查，不问客户）
# C = 客户决策/客户独占（必须问客户）
# E = 工程默认（显式声明默认值，不问）
SLOT_KINDS = {
    "account.uid_provided": "P",
    "asset.instance_id_present": "P",
    "asset.asset_ip_present": "P",
    "asset.os_present": "P",
    "environment.component_version": "C",
    "environment.kernel_present": "P",
    "evidence.alert_text_present": "C",
    "evidence.error_text_present": "C",
    "evidence.screenshot_ocr_present": "C",
    "evidence.bill_cycle": "C",
    "evidence.order_or_amount_present": "C",
    "environment.component": "C",
    "business.using_component": "C",
    "action.already_closed": "C",
    "action.already_disabled": "C",
    "action.already_deleted": "C",
    "action.already_upgraded": "C",
    "action.time_present": "C",
    "ak.ak_id_present": "C",
    "goal.primary": "C",
}
# 澄清问题槽位 → 类别（只有 C 类允许向客户发问；P 类交给 analyzer 自查）
QUESTION_KINDS = {
    "bill_detail": "C",
    "component": "C",
    "component_version": "C",
    "asset": "C",
    "ak_info": "C",
    "triage": "C",
}


def _txt(turn):
    return (turn.get("text") or turn.get("content") or "").strip()


def _is_ack_or_closing(text):
    t = (text or "").strip().strip("，。.!！?？ ")
    if t in ACK_OR_CLOSING:
        return True
    if len(t) <= 20 and not re.search(r"[?？]|怎么|如何|为什么|哪里|哪", t):
        return bool(re.search(r"(谢谢|谢了|不需要了|没有了|先这样|好的|明白|收到)$", t))
    return False


def new_state(ticket_id=None):
    # ticket_id is host-owned; accepted only for backward-compatible call sites.
    return {
        "schema_version": 1,
        "turn_no": 0,
        "dialog": [],
        "first_substantive_question": None,
        "route": None,
        "sticky_scene": None,
        "current_topic": None,
        "slots": {
            "account": {"uid_provided": False},
            "asset": {"instance_id_present": False, "asset_ip_present": False, "os_present": False},
            "evidence": {"alert_text_present": False, "error_text_present": False, "screenshot_ocr_present": False,
                         "bill_cycle": None, "order_or_amount_present": False},
            "environment": {"component": None, "component_version": None, "kernel_present": False},
            "business": {"using_component": None},
            "action": {"already_closed": False, "already_disabled": False, "already_deleted": False,
                       "already_upgraded": False, "time_present": False},
            "ak": {"ak_id_present": False},
            "goal": {"primary": None},
        },
        "asked_slots": [],
        "pending_question": None,
        "clarify_budget": {"max": MAX_CLARIFY_TOTAL, "used": 0, "by_intent": {}},
        "status": "new",
        "last_customer_answer": None,
        "skipped_greeting_turns": 0,
        "capability_profile": None,
        "answer_history": [],
        "last_branch": None,
        "last_disposition": None,
        "last_context_scene": None,
    }


def _has(pattern, text, flags=0):
    return bool(re.search(pattern, text or "", flags))


def extract_slots(text, ocr="", prior=None):
    """Extract only portable boolean/enum flags; raw PII stays in the host dialog."""
    raw = prior or {}
    slots = json.loads(json.dumps(raw)) if raw else new_state()["slots"]
    t = f"{text or ''}\n{ocr or ''}"
    slots.setdefault("account", {})["uid_provided"] = bool(
        slots.get("account", {}).get("uid_provided") or re.search(r"\b\d{16}\b|UID", t, re.I))
    slots.setdefault("asset", {})
    slots["asset"]["instance_id_present"] = bool(slots["asset"].get("instance_id_present") or re.search(r"\bi-[a-z0-9]{8,}\b", t, re.I))
    slots["asset"]["asset_ip_present"] = bool(slots["asset"].get("asset_ip_present") or re.search(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", t))
    slots["asset"]["os_present"] = bool(slots["asset"].get("os_present") or _has(r"CentOS|Ubuntu|Debian|Windows|Kylin|麒麟|Anolis|Alibaba Cloud Linux|Alinux", t, re.I))
    slots.setdefault("evidence", {})
    slots["evidence"]["alert_text_present"] = bool(slots["evidence"].get("alert_text_present") or _has(r"告警|短信|邮件|通知|提醒", t))
    slots["evidence"]["error_text_present"] = bool(slots["evidence"].get("error_text_present") or _has(r"报错|错误码|ErrorCode|errmsg|失败|异常码", t, re.I))
    if ocr and str(ocr).strip():
        slots["evidence"]["screenshot_ocr_present"] = True
    m = re.search(r"\b(20\d{2})[-年/](0?[1-9]|1[0-2])\b", t)
    if m:
        slots["evidence"]["bill_cycle"] = f"{m.group(1)}-{int(m.group(2)):02d}"
    slots["evidence"]["order_or_amount_present"] = bool(slots["evidence"].get("order_or_amount_present") or _has(r"订单|账期|账单|金额|元|块|扣了|费用|计费项", t))
    slots.setdefault("environment", {})
    comp = None
    for pat, name in ((r"php2shell|\bphp\b", "PHP"), (r"oracle\s*java|\bjava\b|jdk|jre", "Java"),
                      (r"druid", "Druid"), (r"nacos", "Nacos"), (r"next\.js", "Next.js"), (r"gitea", "Gitea"),
                      (r"redis", "Redis"), (r"apache|nginx", "Web组件")):
        if re.search(pat, t, re.I):
            comp = name
            break
    if comp:
        slots["environment"]["component"] = comp
    ver = None
    if re.search(r"PHP", t, re.I):
        mm = re.search(r"PHP\s*([0-9]+(?:\.[0-9]+)+)", t, re.I)
        if mm:
            ver = "PHP " + mm.group(1)
    mm = re.search(r"(?:java|jdk|jre)\s*(1\.[0-9]+(?:_[0-9]+)?|[0-9]+(?:\.[0-9]+)+)", t, re.I)
    if mm and not ver:
        ver = "Java " + mm.group(1)
    mm = re.search(r"(?:CentOS|Ubuntu|Debian|Windows|Kylin|麒麟|Anolis|Alinux|Alibaba Cloud Linux)\s*([0-9]+(?:\.[0-9]+)*)", t, re.I)
    if mm:
        slots["asset"]["os_present"] = True
    if ver:
        slots["environment"]["component_version"] = ver
    slots["environment"]["kernel_present"] = bool(slots["environment"].get("kernel_present") or _has(r"内核|kernel", t, re.I))
    slots.setdefault("business", {})
    if re.search(r"没有使用|未使用|不使用|没部署|未部署|没安装|未安装", t):
        slots["business"]["using_component"] = False
    elif re.search(r"(?:我们|我|业务|网站).{0,8}(?:使用|用了|部署|运行)|正在使用|已安装", t):
        slots["business"]["using_component"] = True
    slots.setdefault("action", {})
    slots["action"]["already_closed"] = bool(slots["action"].get("already_closed") or _has(r"已经?关闭|关了|已停用|已取消|关闭了", t))
    slots["action"]["already_disabled"] = bool(slots["action"].get("already_disabled") or _has(r"已经?禁用|已禁用|禁用了|已删除|删除了", t))
    slots["action"]["already_deleted"] = bool(slots["action"].get("already_deleted") or _has(r"已删除|删除了|删掉", t))
    slots["action"]["already_upgraded"] = bool(slots["action"].get("already_upgraded") or _has(r"已经?升级|升级过|已升级|已修复", t))
    slots["action"]["time_present"] = bool(slots["action"].get("time_present") or _has(r"20\d{2}[-年/]\d{1,2}|\d{1,2}[号日]|凌晨|今天|昨天|刚才|上午|下午", t))
    slots.setdefault("ak", {})
    slots["ak"]["ak_id_present"] = bool(slots["ak"].get("ak_id_present") or _has(r"LTAI[A-Za-z0-9]{6,}|AK\s*ID|AccessKey\s*ID|AK\s*[:：]", t, re.I))
    slots.setdefault("goal", {})
    if not slots["goal"].get("primary"):
        for pat, goal in ((r"退费|退款|退钱|返还|补偿", "refund"), (r"解禁|解封|解除限制|风控", "unblock"),
                          (r"清理|清除|查杀|隔离|杀毒|删除", "clean"), (r"是否受影响|有没有影响|是否影响|判断|确认是否|是否有这个问题", "verify"),
                          (r"溯源|操作记录|做了什么|谁创建|调查|查一下.*(?:调用|记录)", "investigate"),
                          (r"停止计费|关闭|退订|关掉|停用", "stop_billing")):
            if re.search(pat, t, re.I):
                slots["goal"]["primary"] = goal
                break
    return slots


def _first_substantive(dialog):
    for turn in dialog:
        t = _txt(turn)
        if t and t not in GREETING and len(t) >= 2:
            return t
    return None


def _needs_specific(text, ocr):
    t = f"{text or ''}\n{ocr or ''}"
    return bool(re.search(r"我这个|我的服务器|帮我|告警|短信|隔离失败|怎么排查|怎么处理|如何清理|是什么情况|被风控|无法确认|具体", t, re.I))


def _merge_asks(items, limit=2):
    """跨意图/多槽合并：一轮 1 条消息里最多合并 2 个 C 类缺口（轻量「跨意图合并槽位一起问」）。"""
    items = [x for x in items if QUESTION_KINDS.get(x[0], "C") == "C"][:limit]
    if not items:
        return []
    if len(items) == 1:
        return items
    slot = "+".join(s for s, _ in items)
    q = "".join(q_.rstrip("？?。 ") + "；" for _, q_ in items).rstrip("；")
    return [(slot, q + "？")]


def _blocking_missing(scene, slots, text, ocr, state=None):
    """Return [(slot, question)] only for information that blocks the next useful answer."""
    t = f"{text or ''}\n{ocr or ''}"
    if (state and len(state.get("dialog") or []) >= 2
            and not state.get("pending_question")
            and state.get("last_customer_answer")):
        # Follow-up turns are answered with prior context instead of re-asking
        # the first-turn generic slot question.
        return []
    out = []
    if not scene:
        return [("triage", "请补充具体告警原文/截图，或说明涉及的实例和希望处理的目标。")]
    if scene == "billing/不知情开通与自动续费":
        ev = slots.get("evidence") or {}
        # 非预期/异常扣费与使用明细核实可由只读账单/操作审计/开关接口直接核对，
        # 不应因为缺少账单截图先走澄清而阻断事实直答。
        api_verifiable = bool(re.search(
            r"非预期.{0,6}(?:扣费|费用)|异常.{0,8}(?:扣费|费用)|"
            r"具体使用明细|使用明细核实|明细核实|"
            r"先用后付|漏洞修补|修补了什么|按量付费开通|哪个服务器|具体到哪个服务|"
            r"怀疑无中生有|绑定的哪个资源|扣费的云安全中心|云安全中心.{0,4}(?:是什么|是啥)|"
            r"重复扫描|计费是否有误|费用.{0,8}超出预期", t))
        if (not api_verifiable
                and re.search(r"这笔|多少钱|一百多|扣了什么|哪个资源|具体|明细|账单", t)
                and not (ev.get("bill_cycle") or ev.get("order_or_amount_present"))):
            out.append(("bill_detail", "请补充账单账期或计费项截图，方便核对这笔费用。"))
    elif scene == "vulnerability/应用层漏洞通告解读与自助判定":
        env = slots.get("environment") or {}
        _vuln_ask = re.search(r"是否受影响|有没有影响|是否影响|帮我查|是否有这个问题|我们.*影响", t)
        _has_ocr = (slots.get("evidence") or {}).get("screenshot_ocr_present")
        if _vuln_ask and not env.get("component"):
            out.append(("component", "请补充涉及的组件（如 PHP/Java/Druid）"))
            if not env.get("component_version") and not _has_ocr:
                out.append(("component_version", "以及当前组件版本和操作系统"))
        elif _vuln_ask and env.get("component") and not env.get("component_version") and not _has_ocr:
            out.append(("component_version", "请补充当前组件版本和操作系统，方便判断是否在受影响范围。"))
    elif scene == "malware/病毒查杀与隔离入口":
        if _needs_specific(text, ocr) and not ((slots.get("asset") or {}).get("instance_id_present") or (slots.get("evidence") or {}).get("screenshot_ocr_present") or (slots.get("evidence") or {}).get("alert_text_present")):
            out.append(("asset", "请补充涉及的实例 ID，或告警类型/保护页面截图。"))
    elif scene == "ak-leak/AK泄露与异常子账号":
        ak = slots.get("ak") or {}
        # Conceptual impact / permission / key-purpose questions do not need an
        # AK ID to answer; asking for it would replace the useful answer with a
        # generic clarification.
        conceptual = bool(re.search(
            r"已操作授权|已授权|授权了|已做限制|已限制|key.{0,8}(?:用途|干嘛|干什么)|"
            r"删除.{0,10}(?:账号|用户).{0,50}(?:短信|影响)|短信.{0,24}(?:是否|会).{0,16}影响|"
            r"权限.{0,8}(?:怎么|为什么).{0,6}大|权限里只有|只有短信.{0,8}权限|没有.{0,6}ECS.{0,6}权限|提权|怎么泄露|从哪里.{0,8}ak|你们有深究|登录名称.{0,220}(?:用途|做什么)|为什么.{0,40}扫描.{0,14}(?:ECS|实例)|(?:只有|仅).{0,10}权限.{0,40}(?:扫描|调用|访问)|"
            r"不删除.{0,12}(?:账号|用户)|不删.{0,8}怎么|后门账号.{0,8}(?:删|禁用)|(?:子账号|子用户|账号|后门账号).{0,16}(?:帮我|速度|请帮).{0,8}(?:删|禁用|关闭)|帮我.{0,8}(?:删|禁用|关闭).{0,12}(?:后门|子账号|子用户)|"
            r"预存费用|预存|费用.{0,8}(?:用完|扣完)|开了.{0,12}(?:阿里云)?安全中心.{0,12}(?:啥|什么)?服务|开通.{0,8}安全中心.{0,12}(?:服务|功能)", text, re.I))
        _has_concrete_alert = bool(re.search(
            r"异常\s*IP|异常IP地址|RAM\s*用户名|异常调用时间|高权限子账户|创建高权限|异常行为",
            text or "", re.I))
        if not conceptual and not _has_concrete_alert and _needs_specific(text, ocr) and not (ak.get("ak_id_present") or (slots.get("evidence") or {}).get("screenshot_ocr_present")):
            out.append(("ak_info", "请补充告警中的 AK ID（可打码）或异常类型（异常调用/子账号创建/风控）。"))
    return _merge_asks(out)


def _can_ask(state, scene):
    b = state.get("clarify_budget") or {"max": MAX_CLARIFY_TOTAL, "used": 0, "by_intent": {}}
    if b.get("used", 0) >= b.get("max", MAX_CLARIFY_TOTAL):
        return False
    by = b.get("by_intent") or {}
    if by.get(scene, 0) >= MAX_CLARIFY_PER_INTENT:
        return False
    return True


def _record_question(state, scene, slot, question):
    state["pending_question"] = {"slot": slot, "text": question}
    state["asked_slots"] = list(dict.fromkeys((state.get("asked_slots") or []) + [slot]))
    b = state.setdefault("clarify_budget", {"max": MAX_CLARIFY_TOTAL, "used": 0, "by_intent": {}})
    b["used"] = b.get("used", 0) + 1
    by = b.setdefault("by_intent", {})
    by[scene] = by.get(scene, 0) + 1


def _partial_answer(audit):
    """从 analyzer 契约里取一句可先给的结论（信息不全不阻塞：部分结论 + 追问）。"""
    root = (audit or {}).get("root") or {}
    obj = str(root.get("object") or "").strip()
    mech = str(root.get("mechanism") or "").strip()
    s = f"{obj}：{mech}" if obj and mech else (mech or obj)
    return s[:110]


def _clarify_output(state, scene, slot, question, routing, partial=None, audit=None):
    _record_question(state, scene, slot, question)
    state["route"] = {"pred_scene": scene, "entry": (routing or {}).get("pred_entry"),
                      "basis": (routing or {}).get("dispatch_basis")}
    state["sticky_scene"] = scene
    state["current_topic"] = {"scene": scene, "entry": (routing or {}).get("pred_entry"),
                              "turn_no": state.get("turn_no")}
    state["status"] = "clarifying"
    if partial:
        customer_answer = f"初步判断：{partial}\n{question}"
    else:
        customer_answer = question
    # Verified read-only facts must lead even on a clarifying turn.
    _ev = (audit or {}).get("capability_evidence") or {}
    _brief = str(_ev.get("brief") or "").strip()
    _has_bill_items = any(
        isinstance(((r or {}).get("facts") or {}).get("bill_items"), list) and
        ((r or {}).get("facts") or {}).get("bill_items")
        for r in (_ev.get("results") or []) if isinstance(r, dict))
    if _brief and _has_bill_items:
        _bill_guide = "可在控制台「费用与成本 → 账单详情」按云安全中心核对上述计费项明细；如需确认开通来源，请补充账单截图或开通/关闭时间。"
        customer_answer = _brief + "\n" + _bill_guide
        state["pending_question"] = None
        state["status"] = "answered"
    elif _brief and _brief not in customer_answer:
        cand = _brief + "\n" + customer_answer
        customer_answer = cand if len(cand) <= 350 else customer_answer
    # A clarify turn that still carries an internal-only handoff intent must
    # state the boundary instead of only asking for more input.
    _si = ((audit or {}).get("skill_intents") or {}) if isinstance((audit or {}).get("skill_intents"), dict) else {}
    _needs_handoff = any(
        o.get("disposition") == "handoff" and str(o.get("reason_code") or "") in
        ("CAPABILITY_INTERNAL_ONLY", "INTERNAL_FACT", "ACCOUNT_FACT", "PLATFORM_INTERNAL")
        for o in (_si.get("intents") or []))
    if _needs_handoff and len(customer_answer) + 46 <= 350:
        customer_answer = customer_answer + "\n平台侧核实需提交工单并补充 ID、时间窗与截图；只读版不能代查账号历史。"
    state["last_customer_answer"] = customer_answer
    base = dict(audit or {})
    base.update({
        "pred_scene": scene, "pred_entry": (routing or {}).get("pred_entry"),
        "clarify_only": True, "clarify_question": question, "clar": True, "questions": [question],
        "answer_mode": "clarify_plus" if partial else "clarify",
        "conversation": {"turn_no": state.get("turn_no"), "slots": state.get("slots"),
                         "asked_slots": state.get("asked_slots"), "clarify_budget": state.get("clarify_budget"),
                         "slot_kinds": SLOT_KINDS, "question_kind": QUESTION_KINDS.get(slot.split("+")[0], "C")},
        "exit_code": 0,
    })
    if not partial:
        base.setdefault("root", None)
        base.setdefault("t5", {"steps": []})
        base.setdefault("cmds", [])
        base.setdefault("facts", {})
        base.setdefault("skill_intents", {"main_intent": "需要补充信息", "main_disposition": "queued", "intents": []})
    return {"customer_answer": customer_answer,
            "audit_contract": base, "state": state,
            "pending_question": state.get("pending_question"),
            "status": state.get("status") or "clarifying", "exit_code": 0}


def _conversation_ticket(state, text, ocr, prior_context=None, prior_agent_reply=None):
    """A1: expose the current turn and prior context as explicit fields.

    The analyzer uses ``current_turn`` for routing/branching and the remaining
    fields only as context (multi-intent ledger, anaphora, clarification).
    ``ticket_id`` is host-owned and is deliberately not echoed back.
    """
    dialog = [x for x in (state.get("dialog") or []) if _txt(x)]
    if dialog and _txt(dialog[-1]) == text:
        state_prior = dialog[:-1]
        current_entry = {"role": "客户", "text": text, "attachment_ocr": ocr or dialog[-1].get("attachment_ocr")}
    else:
        state_prior = dialog
        current_entry = {"role": "客户", "text": text, "attachment_ocr": ocr or None}
    prior_turns = [{"text": _txt(x), "attachment_ocr": x.get("attachment_ocr")}
                   for x in state_prior if _txt(x)]
    if prior_context:
        for item in prior_context:
            if isinstance(item, dict):
                txt = str(item.get("text") or item.get("content") or "").strip()
                ocr_i = item.get("attachment_ocr")
            else:
                txt, ocr_i = str(item).strip(), None
            if txt and not any(x.get("text") == txt for x in prior_turns):
                prior_turns.append({"text": txt, "attachment_ocr": ocr_i})
    sticky = state.get("sticky_scene") or (state.get("route") or {}).get("pred_scene")
    fq = state.get("first_substantive_question") or (prior_turns[0]["text"] if prior_turns else text)
    prior_answers = [str(x) for x in (state.get("answer_history") or []) if str(x).strip()]
    turn_context = {
        "turn_no": state.get("turn_no"),
        "prior_customer_turns": prior_turns[-4:],
        "prior_skill_answers": prior_answers[-2:],
        "last_scene": state.get("last_context_scene") or sticky or ((state.get("route") or {}).get("pred_scene")),
        "last_branch": state.get("last_branch"),
        "last_disposition": state.get("last_disposition"),
        "confirmed_slots": state.get("slots") or {},
        "pending_question": state.get("pending_question"),
    }
    return {
        "fq": fq,
        "cust_dialog": [dict(x, role="客户") for x in prior_turns] + [current_entry],
        "current_turn": {"text": text, "attachment_ocr": ocr or None},
        "prior_customer_turns": prior_turns,
        "prior_agent_reply": prior_agent_reply or state.get("last_customer_answer"),
        "turn_context": turn_context,
        "sticky_scene": sticky,
        "current_topic": state.get("current_topic"),
        "already_asked_slots": state.get("asked_slots") or [],
        "capability_profile": state.get("capability_profile"),
    }


def _call_analyzer(state, text, ocr, profile=None, regions="cn-hangzhou", billing_cycle=None,
                   no_api=False, prior_context=None, prior_agent_reply=None,
                   capability_profile=None):
    """Call the stateless analyzer with the formal current-turn/context payload."""
    ticket = _conversation_ticket(state, text, ocr, prior_context, prior_agent_reply)
    result = _analyzer.analyze(text=text, ticket=ticket, ocr=ocr, profile=profile,
                               regions=regions, billing_cycle=billing_cycle, no_api=no_api,
                               capability_profile=capability_profile or state.get("capability_profile"))
    return result, result.get("exit_code", 0)


def _step_internal(state, text, ocr=None, profile=None, regions="cn-hangzhou", billing_cycle=None,
                   no_api=False, prior_context=None, prior_agent_reply=None,
                   capability_profile=None):
    state = state or new_state()
    # Legacy states may contain ticket_id; drop it on every step so it can never
    # leak back through the public state projection.
    state.pop("ticket_id", None)
    # Profile is host state; missing/unknown resolves fail-closed to read-only.
    if capability_profile:
        state["capability_profile"] = resolve_profile(capability_profile)[0]
    elif not state.get("capability_profile"):
        state["capability_profile"] = resolve_profile(None)[0]
    _profile_name = state.get("capability_profile") or resolve_profile(None)[0]
    text = (text or "").strip()
    ocr = (ocr or "").strip()
    state["turn_no"] = int(state.get("turn_no", 0)) + 1
    state.setdefault("dialog", []).append({"role": "客户", "text": text, "attachment_ocr": ocr or None})

    if text in GREETING and not ocr:
        state["skipped_greeting_turns"] = int(state.get("skipped_greeting_turns", 0)) + 1
        state["status"] = "awaiting_substantive"
        ans = "请直接描述您遇到的云安全中心问题，我会继续为您处理。"
        state["last_customer_answer"] = ans
        return {"customer_answer": ans,
                "audit_contract": {"clar": False, "root": None, "t5": {"steps": []},
                                   "conversation": {"turn_no": state["turn_no"], "slots": state.get("slots")},
                                   "answer_mode": "clarify", "exit_code": 0},
                "state": state, "pending_question": None, "status": "awaiting_substantive", "exit_code": 0}
    if not ocr:
        _st = _short_turn.handle_short_turn(text, state=state,
                                            has_prior_question=bool(state.get("first_substantive_question")))
        if _st.get("handled"):
            state["status"] = _st.get("status") or "awaiting_substantive"
            state["pending_question"] = _st.get("pending_question")
            ans = _st.get("answer") or ""
            state["last_customer_answer"] = ans
            return {"customer_answer": ans,
                    "audit_contract": {"clar": False, "root": None, "t5": {"steps": []},
                                       "conversation": {"turn_no": state["turn_no"], "slots": state.get("slots")},
                                       "answer_mode": "clarify", "exit_code": 0},
                    "state": state, "pending_question": state.get("pending_question"),
                    "status": state["status"], "exit_code": 0}
    if not state.get("first_substantive_question") and prior_context:
        for item in prior_context:
            prior_txt = (str(item.get("text") or item.get("content") or "")
                         if isinstance(item, dict) else str(item)).strip()
            if prior_txt:
                state["first_substantive_question"] = prior_txt
                break
    if not state.get("first_substantive_question") and text:
        state["first_substantive_question"] = text
    state["slots"] = extract_slots(text, ocr, state.get("slots"))
    # A1: central route decision lives in analyzer.build_routing:
    # current strong signal > sticky scene > first question.
    ticket = _conversation_ticket(state, text, ocr, prior_context, prior_agent_reply)
    routing = _analyzer.build_routing(text, ticket=ticket, ocr=ocr)
    scene = routing.get("pred_scene") or "triage"
    _cap_pre = classify_request(text, _profile_name, ticket)
    _action_or_forbidden = bool(_cap_pre.get("generic_write") or _cap_pre.get("forbidden"))
    # An explicit contract branch with a concrete pattern-matched answer already
    # resolves the customer question; generic slot clarification must not replace
    # that answer with "please provide uid/screenshot" boilerplate.
    _pattern_answer = False
    try:
        from areas import generic_contract as _gc
        _dm = _gc.matched_disposition(scene, text, context={}) or {}
        _br = _dm.get("branch") or {}
        _pattern_answer = bool(_dm.get("pattern_match") and str(_br.get("customer_answer") or "").strip())
    except Exception:
        _pattern_answer = False
    missing = [] if (_action_or_forbidden or _pattern_answer) else _blocking_missing(
        scene, state["slots"], text, ocr, state=state)
    if missing and _can_ask(state, scene):
        slot, q = missing[0]
        if slot not in (state.get("asked_slots") or []):
            # 信息不全不阻塞：先跑只读自查给部分结论，再附追问；失败则退回纯澄清
            try:
                _pre, _rc = _call_analyzer(state, text, ocr, profile=profile, regions=regions,
                                           billing_cycle=billing_cycle, no_api=no_api,
                                           prior_context=prior_context, prior_agent_reply=prior_agent_reply,
                                           capability_profile=_profile_name)
                _audit = (_pre or {}).get("audit_contract") or {}
                _cv = _audit.get("customer_view") or _audit.get("customer_view_shadow") or {}
                _cl = _cv.get("clarify") or {}
                q = _cl.get("question") or q
                _partial = _cl.get("partial_conclusion") or _partial_answer(_audit)
                scene = _audit.get("pred_scene") or scene
            except Exception:
                _audit, _partial = None, ""
            return _clarify_output(state, scene, slot, q, routing, partial=_partial or None, audit=_audit)
    # budget exhausted or no blocking gap -> call analyzer
    _card_fields = {}
    try:
        result, rc = _call_analyzer(state, text, ocr, profile=profile, regions=regions,
                                    billing_cycle=billing_cycle, no_api=no_api,
                                    prior_context=prior_context, prior_agent_reply=prior_agent_reply,
                                    capability_profile=_profile_name)
        ans = result.get("customer_answer") or ""
        audit = result.get("audit_contract") or {}
        _card_fields = {k: result.get(k) for k in
                        ("cardText", "customerMessage", "handoffConsentToken")
                        if result.get(k)}
    except Exception as exc:
        ans = "当前无法完成只读分析，请稍后重试或提交工单，并提供实例 ID、告警截图和报错原文。"
        audit = {"error": str(exc)[:300], "clar": False, "root": None, "t5": {"steps": []},
                 "answer_mode": "answer_steps", "exit_code": 1}
        rc = 1
    audit["conversation"] = {"turn_no": state.get("turn_no"), "slots": state.get("slots"),
                             "asked_slots": state.get("asked_slots"), "clarify_budget": state.get("clarify_budget"),
                             "pending_question_resolved": bool(state.get("pending_question")),
                             "capability_profile": _profile_name}
    final_scene = audit.get("pred_scene") or scene
    state["route"] = {"pred_scene": final_scene,
                      "entry": audit.get("pred_entry") or routing.get("pred_entry"),
                      "basis": audit.get("dispatch_basis") or routing.get("dispatch_basis")}
    if final_scene == ACCOUNT_FACT_SCENE:
        # 账号事实查询是一次性 lookup，不应当成为后续轮次的 sticky topic。
        state["sticky_scene"] = None
        state["current_topic"] = None
    elif final_scene in ("triage", "handoff") or "未实现" in str(final_scene):
        # A triage/unbuilt branch must not erase the last confirmed substantive
        # topic; short follow-ups (e.g. "你们不是自己公司帮看吗") need it.
        state["current_topic"] = state.get("current_topic")
    else:
        state["sticky_scene"] = final_scene
        state["current_topic"] = {"scene": final_scene,
                                  "entry": audit.get("pred_entry") or routing.get("pred_entry"),
                                  "turn_no": state.get("turn_no")}
    state["pending_question"] = None
    if (audit.get("handoff") or any(
            o.get("disposition") == "handoff" for o in (audit.get("skill_intents") or {}).get("intents") or [])):
        state["status"] = "handoff"
    else:
        state["status"] = "answered"
    state["last_customer_answer"] = ans
    _ah = list(state.get("answer_history") or [])
    _ah.append(str(ans or "")[:700])
    state["answer_history"] = _ah[-4:]
    _si = audit.get("skill_intents") or {}
    state["last_disposition"] = _si.get("main_disposition") or audit.get("disposition")
    state["last_branch"] = audit.get("dev_match_branch_type") or state.get("last_branch")
    state["last_context_scene"] = final_scene or state.get("last_context_scene")
    if not audit.get("customer_answer") and not ans:
        ans = "当前信息不足，请补充具体告警或实例信息。"
    out = {"customer_answer": ans, "audit_contract": audit,
           "state": state, "pending_question": None, "status": state["status"], "exit_code": rc}
    out.update(_card_fields)
    return out


_PUBLIC_KEYS = ("customer_answer", "state", "pending_question", "status", "exit_code")


def public_result(internal):
    """Strip internal audit/ticket-id fields from one multi-turn step result."""
    out = {k: (internal or {}).get(k) for k in _PUBLIC_KEYS}
    for key in ("cardText", "customerMessage", "handoffConsentToken"):
        if (internal or {}).get(key):
            out[key] = internal[key]
    st = out.get("state")
    if isinstance(st, dict):
        st = dict(st)
        st.pop("ticket_id", None)
        out["state"] = st
    return out


def step(state, text, ocr=None, profile=None, regions="cn-hangzhou", billing_cycle=None, no_api=False,
         prior_context=None, prior_agent_reply=None, capability_profile=None):
    """Public multi-turn entry: returns customer-visible fields and host state only."""
    return public_result(_step_internal(state, text, ocr=ocr, profile=profile, regions=regions,
                                        billing_cycle=billing_cycle, no_api=no_api,
                                        prior_context=prior_context, prior_agent_reply=prior_agent_reply,
                                        capability_profile=capability_profile))


def _load_args():
    ap = argparse.ArgumentParser(description="SAS 多轮会话编排（宿主保存 state）")
    ap.add_argument("--turn-json", help="本轮输入 JSON：ticket_id/state/turn.text/turn.attachment_ocr")
    ap.add_argument("--text", help="单轮快捷输入（无 state 时创建新 state）")
    ap.add_argument("--ocr-file", help="同轮客户截图 OCR 文本")
    ap.add_argument("--state-file", help="可选：从文件读取 state；仅本地调试，生产由宿主传入 turn-json.state")
    ap.add_argument("--session-file", help="可选：本地调试时读写 state 文件（生产不使用）")
    ap.add_argument("--profile")
    ap.add_argument("--regions", default="cn-hangzhou")
    ap.add_argument("--billing-cycle")
    ap.add_argument("--no-api", action="store_true")
    ap.add_argument("--capability-profile", default=None,
                    help="仅支持 sas_readonly；其他值 fail-closed 为只读")
    ap.add_argument("--json-out")
    ap.add_argument("--answer-out")
    return ap.parse_args()


def main():
    a = _load_args()
    turn = {}
    state = None
    prior_context = None
    prior_agent_reply = None
    if a.turn_json:
        with open(a.turn_json, encoding="utf-8") as fh:
            req = json.load(fh)
        # ticket_id is host-owned: accepted only as ignored metadata, never echoed.
        state = req.get("state")
        turn = req.get("turn") or req
        prior_context = req.get("prior_context") or turn.get("prior_context")
        prior_agent_reply = req.get("prior_agent_reply") or turn.get("prior_agent_reply")
    if a.state_file:
        with open(a.state_file, encoding="utf-8") as fh:
            state = json.load(fh)
    if a.session_file and os.path.exists(a.session_file) and state is None:
        with open(a.session_file, encoding="utf-8") as fh:
            state = json.load(fh)
    text = a.text if a.text is not None else _txt(turn)
    ocr = turn.get("attachment_ocr") or ""
    if a.ocr_file:
        ocr = open(a.ocr_file, encoding="utf-8").read()
    if not text and not ocr:
        raise SystemExit("需要 --turn-json 或 --text")
    if state is None:
        state = new_state()
    _cp = a.capability_profile or (req.get("capability_profile") if a.turn_json else None) \
        or (turn.get("capability_profile") if isinstance(turn, dict) else None)
    out = step(state, text, ocr, profile=a.profile, regions=a.regions,
               billing_cycle=a.billing_cycle, no_api=a.no_api,
               prior_context=prior_context, prior_agent_reply=prior_agent_reply,
               capability_profile=_cp)
    if a.session_file:
        with open(a.session_file, "w", encoding="utf-8") as fh:
            json.dump(out["state"], fh, ensure_ascii=False, indent=2)
    if a.json_out:
        with open(a.json_out, "w", encoding="utf-8") as fh:
            json.dump(out, fh, ensure_ascii=False, indent=2)
    if a.answer_out:
        with open(a.answer_out, "w", encoding="utf-8") as fh:
            fh.write(out.get("customer_answer", "") + "\n")
    print(out.get("customer_answer", "") if a.json_out else json.dumps(out, ensure_ascii=False, indent=2))
    return out.get("exit_code", 0)


if __name__ == "__main__":
    sys.exit(main())
