#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Short turn (ACK/thanks/closing) classification and context-aware replies.

Shared by the multi-turn conversation entry and the single-turn analyzer so that
"好的/可以/谢谢/收到/嗯/行/没有了" never falls into triage or loses a pending
clarification question.
"""
import re

# Pure acknowledgements that may also act as affirmative answers when a
# confirmation is pending.  Weak tokens (嗯/哦) are intentionally excluded from
# explicit confirmations of risky operations.
ACK_TOKENS = {
    "好的", "好的好的", "好", "好吧", "好滴", "好嘞", "收到", "明白了", "明白", "知道了", "了解",
    "嗯", "嗯嗯", "哦", "行", "可以", "可以的", "没问题", "ok", "okay", "sure",
    "同意", "确认", "是的", "是", "允许",
}
THANKS_TOKENS = {
    "谢谢", "感谢", "非常感谢", "谢谢啦", "谢谢您", "感谢您", "多谢", "谢啦", "thanks", "thankyou",
}
CLOSING_TOKENS = {
    "没有了", "没有", "不用了", "不需要了", "暂时不需要了", "目前不需要了", "先这样",
    "先这样吧", "再见", "拜拜", "结束", "没问题了", "可以了",
}
NEGATIVE_TOKENS = {"不用", "不要", "暂不", "暂时不", "取消", "不同意", "不可以", "算了", "不处理"}

# A short message touching these topics is not an ACK; let normal routing handle it.
TECH_GUARD = re.compile(
    r"怎么|如何|为什么|为何|哪里|哪儿|哪个|哪些|是否|能不能|可不可以|请帮|帮忙|看一下|查一下|"
    r"告警|漏洞|cve|补丁|病毒|木马|查杀|隔离|扫描|实例|费用|扣费|账单|计费|续费|退款|"
    r"入侵|后门|webshell|权限|账号|ak|ram|sts|安全组|端口|日志|文档|报错|错误码|"
    r"控制台|版本|配置|规则|快照|实例\s*id|i-[a-z0-9]|iZ[a-z0-9]|关闭|开启|禁用|删除|恢复|重装|授权|续订|到期|按量|包年|付费|免费|试用", re.I)
WEAK_CONFIRM_TOKENS = {"嗯", "嗯嗯", "哦", "知道了", "了解", "明白", "明白了", "收到"}


def normalize(text):
    t = str(text or "").strip()
    t = t.strip(" \t\r\n，。.!！?？~～、:：;；\"'“”")
    t = re.sub(r"\s+", "", t)
    return t


def _closing_pattern(text):
    """Clause-level closing ACK variants missed by exact token matching."""
    raw = str(text or "").strip()
    if re.search(r"[?？]", raw):
        return None
    c = re.sub(r"[，,.。!！?？~～、:：;；\s]+", "", raw).lower()
    if not c or len(c) > 34:
        return None
    if re.fullmatch(
            r"(?:行|好的|好|收到|明白|知道了)?(?:那)?(?:我)?(?:就)?(?:没有|没)(?:其他|别的|别的什么|什么)?问题(?:了|啦)?"
            r"(?:谢谢|感谢)(?:你|您)?(?:啦|哈)?", c):
        return "closing"
    if re.fullmatch(
            r"(?:好的|行|收到|明白|知道了)(?:我)?(?:明天|稍后|回头|晚点|过会|之后)?(?:再|会)?"
            r"(?:看|查|核对|确认)(?:下|一下)?(?:账单|情况|后台|结果|页面)?", c):
        return "closing"
    if re.fullmatch(
            r"(?:已|已经)(?:做|处理|限制|操作|完成)(?:了)?(?:限制|处理|操作)?(?:感谢|谢谢|多谢)?(?:你|您)?(?:啦|哈)?", c):
        return "ack"
    if re.fullmatch(r"(?:谢谢|感谢|多谢|谢啦|非常感谢|谢谢您|感谢您)(?:啦|了|您|哈)?", c):
        return "thanks"
    if re.fullmatch(r"(?:了解|明白了?|知道|收到|好的?|行|可以)(?:了|啦)?(?:谢谢|感谢|多谢)(?:你|您)?(?:啦|哈)?", c):
        return "thanks"
    if re.fullmatch(r"(?:好的?|行|可以)?(?:已经?)?(?:解决|处理好|处理完|搞定|完成了?|没问题)(?:了)?(?:谢谢|感谢|多谢)?(?:你|您)?(?:啦|哈)?", c):
        return "closing"
    if re.fullmatch(r"(?:好的?|行|收到|明白|知道了)?(?:那)?(?:我)?(?:就)?(?:没有(?:其他|别的|什么)?问题(?:了|啦)?)(?:谢谢|感谢|多谢)?(?:你|您)?(?:啦|哈)?", c):
        return "closing"
    if re.fullmatch(r"(?:没有了|没有|不用了|不需要了|暂时不需要了|目前不需要了|先这样吧?|再见|拜拜|结束|没问题了|可以了)(?:哈|啦|了)?", c):
        return "closing"
    return None


def classify(text):
    """Return {'kind': ack|thanks|closing|negative|none, 'affirmative': bool, 'norm': str}.

    ACK tokens such as 好的/可以/行 are marked affirmative=True as well, so a
    caller with a pending confirmation can treat them as an affirmative answer
    rather than blindly closing the conversation.
    """
    t = normalize(text)
    low = t.lower()
    special = _closing_pattern(text)
    if special:
        return {"kind": special, "affirmative": False, "norm": t}
    if not t or len(t) > 24 or TECH_GUARD.search(t):
        return {"kind": "none", "affirmative": False, "norm": t}
    if low in {x.lower() for x in CLOSING_TOKENS}:
        return {"kind": "closing", "affirmative": False, "norm": t}
    if low in {x.lower() for x in THANKS_TOKENS}:
        return {"kind": "thanks", "affirmative": False, "norm": t}
    if low in {x.lower() for x in NEGATIVE_TOKENS}:
        return {"kind": "negative", "affirmative": False, "norm": t}
    if low in {x.lower() for x in ACK_TOKENS}:
        affirmative = low not in {x.lower() for x in WEAK_CONFIRM_TOKENS}
        return {"kind": "ack", "affirmative": affirmative, "norm": t}
    # Short natural variants: require a full-match (never substring match: "已经执行了"
    # or "执行完成" must not be mistaken for ACK just because it contains "行").
    if len(t) <= 12 and not re.search(r"[?？]", t):
        if re.fullmatch(r"(?:谢谢|感谢|多谢|谢啦|非常感谢|谢谢您|感谢您|thanks|thankyou)(?:啦|了|您|哈)?", low):
            return {"kind": "thanks", "affirmative": False, "norm": t}
        if re.fullmatch(r"(?:没有了|不用了|不需要了|暂时不需要了|目前不需要了|先这样吧?|再见|拜拜|结束|没问题了|可以了)(?:哈|啦|了)?", low):
            return {"kind": "closing", "affirmative": False, "norm": t}
        if re.fullmatch(r"(?:好的?|好的好的|好滴|好嘞|好吧|可以|可以的|收到|明白|明白了|知道了|了解|嗯+|哦+|行|同意|确认|是的|是|允许|没问题|ok|okay|sure)(?:呀|啦|哈|呢|的)?", low):
            return {"kind": "ack", "affirmative": not bool(re.search(r"^(?:嗯|哦)", low)), "norm": t}
    return {"kind": "none", "affirmative": False, "norm": t}


def is_pure_ack(text):
    """True for pure ACK/thanks/closing turns (used to keep them out of skill state)."""
    return classify(text).get("kind") in ("ack", "thanks", "closing")


def pending_kind(pending):
    if not pending:
        return "none"
    if isinstance(pending, dict) and pending.get("kind"):
        return str(pending["kind"])
    text = (pending.get("text") if isinstance(pending, dict) else str(pending)) or ""
    text = str(text)
    if re.search(r"是否|能否|要不要|同意|确认|授权|允许|继续吗|可以吗|行吗|确认吗", text):
        return "confirm"
    if re.search(r"还是|哪一个|哪个|选择|选哪|哪项", text):
        return "choice"
    return "slot"


def _pending_text(pending):
    if isinstance(pending, dict):
        return str(pending.get("text") or "").strip()
    return str(pending or "").strip()


def handle_short_turn(text, state=None, has_prior_question=None):
    """Context-aware response for a pure ACK/thanks/closing turn.

    Returns {'handled': False} for substantive text.  For handled turns it
    returns the customer-facing answer plus the effective state fields.  The
    caller is responsible for persisting state/pending_question.
    """
    cls = classify(text)
    kind = cls.get("kind")
    if kind == "none":
        return {"handled": False, "kind": "none"}
    state = state or {}
    pending = state.get("pending_question")
    pkind = pending_kind(pending)
    if has_prior_question is None:
        has_prior_question = bool(state.get("first_substantive_question"))
    token = cls.get("norm", "")

    # 3) pending confirmation / choice: "可以/好的/行" is an affirmative answer,
    # not a closing ACK.  Weak "嗯" is not accepted for a risky confirmation.
    if pkind == "confirm":
        if kind == "closing" or kind == "negative":
            return {"handled": True, "kind": "negative", "status": "awaiting_substantive",
                    "pending_question": None, "answer": "好的，已记录您的选择；如后续有云安全中心问题可继续咨询。"}
        if kind == "ack" and cls.get("affirmative"):
            return {"handled": True, "kind": "affirmative", "status": "answered",
                    "pending_question": None, "answer": "好的，已记录您的确认，接下来按您的选择继续处理。"}
        # weak acknowledgement / thanks: do not treat as authorization; ask once more.
        q = _pending_text(pending) or "请明确回复“同意”或“暂不处理”。"
        return {"handled": True, "kind": "clarify", "status": "clarifying",
                "pending_question": pending, "answer": "请明确回复「同意」或「暂不处理」后再继续。"}

    if pkind == "choice":
        if kind in ("closing", "negative"):
            return {"handled": True, "kind": "negative", "status": "awaiting_substantive",
                    "pending_question": None, "answer": "好的，已记录您的选择；如后续有问题可继续咨询。"}
        q = _pending_text(pending) or "请从上述选项中选择一项。"
        return {"handled": True, "kind": "clarify", "status": "clarifying",
                "pending_question": pending, "answer": f"好的，请先确认一下：{q}"}

    # 2) pending information slot: ACK does not satisfy the question; keep pending.
    if pkind == "slot":
        if kind in ("closing", "negative"):
            return {"handled": True, "kind": "closing", "status": "awaiting_substantive",
                    "pending_question": None, "answer": "好的，后续如需协助可继续咨询。"}
        q = _pending_text(pending) or "请补充所需信息。"
        return {"handled": True, "kind": "clarify", "status": "clarifying",
                "pending_question": pending, "answer": f"好的，{q}"}

    # 1) no pending question: first-turn or standalone ACK/thanks/closing.
    if kind == "closing":
        return {"handled": True, "kind": "closing", "status": "awaiting_substantive",
                "pending_question": None, "answer": "好的，后续如需协助可继续咨询。"}
    if kind == "thanks":
        return {"handled": True, "kind": "thanks", "status": "awaiting_substantive",
                "pending_question": None, "answer": "不客气，如后续有问题可继续咨询。"}
    # ACK without pending: brief acknowledgement; if a substantive conversation
    # already happened keep it short, otherwise tell how to start.
    if has_prior_question:
        ans = "好的，如还有问题请继续描述。"
    else:
        ans = "好的，如有云安全中心问题，请直接描述告警内容、实例 ID 或报错。"
    return {"handled": True, "kind": "ack", "status": "awaiting_substantive",
            "pending_question": None, "answer": ans}
