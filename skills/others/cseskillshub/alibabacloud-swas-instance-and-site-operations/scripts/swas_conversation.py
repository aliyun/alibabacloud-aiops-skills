#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SWAS 多轮会话状态策略（swas_conversation）。

借鉴 storage_conversation / sas_conversation：宿主保存 state，本模块只做状态与策略：
  * 跳过纯寒暄（人工/转人工/好的/谢谢…）→ awaiting_substantive
  * 澄清预算：pending_main（clarify）每单最多 MAX_CLARIFY_TOTAL 次；超限 → escalated（不再无限澄清）
  * 重复答复守卫：同场景且答复与上一轮完全相同 → 简短跟进（不原样重发同一段话）
  * 已提供字段不再追问：客户已给实例ID/订单号/手机号 → 去掉对应「请提供…」步骤
  * 跨轮意图累积：同单多轮里出现过的意图文本合并去重
SWAS 的 skill 入口是无状态的；多轮由本模块在宿主侧维护，每轮把 state 以 --state-json 传入。

对外：
  new_state(ticket_id) / record(...)            # 旧版回放用（保留）
  extract_provided(text)                        # 从客户文本抽取已提供字段
  apply_turn(rep, state, question) -> (answer, new_state, actions)   # 本轮入口用（render_customer 之后）
"""
import copy
import re

from _scene_contracts import contract_for

MAX_CLARIFY_TOTAL = 2
GREETING = {"人工", "转人工", "人工客服", "人工服务", "人工服务人员"}
ACK = {"好的", "好", "谢谢", "嗯", "哦", "行", "可以的", "没有了", "再见", "你好"}

_ORDER_RE = re.compile(r'(?<!\d)(\d{16,20})(?!\d)')
_IID_RE = re.compile(r'(?<![0-9a-fA-F])[0-9a-fA-F]{32}(?![0-9a-fA-F])')
_PHONE_RE = re.compile(r'(?<!\d)1\d{10}(?!\d)')


def new_state(ticket_id=None):
    return {"schema_version": 2, "ticket_id": ticket_id, "turn_no": 0, "history": [],
            "answered_scenes": [], "clarify_used": 0, "last_answer": None, "last_scene": None,
            "pending_clarify": False, "intents": [], "status": None,
            "provided": {}, "repeat_guard_used": 0, "actions": [], "auth_context": []}


_AUTH_ONLY_RAW_RE = re.compile(
    r"^(?:(?:我)?(?:已|已经|刚刚|刚)?(?:操作|完成|提交|同意|确认|弄好|搞定)?(?:了)?"
    r"(?:授权|授权操作|服务授权|授权确认|远程授权)|"
    r"(?:同意|确认|完成|操作)(?:了)?授权|"
    r"授权(?:已)?(?:完成|好了|完毕|成功|操作完成|确认)|"
    r"(?:已|已经)?授权(?:了|你们|给小二|给专员)?|"
    r"(?:你们|你|可以)(?:登录|上机|远程)(?:了|查看)?)$")
_AUTH_REJECT_RE = re.compile(
    r"怎么|如何|为什么|入口|在哪|哪里|失败|不了|不行|无法|未能|没有|没授权|未授权|吗|？|\?|"
    r"请|帮|需要|是否|能不能|权限|策略|RAM|子账号|403|登录不上|重启|重置|退款|退订|"
    r"带宽|磁盘|防火墙|端口|密码|备案|域名|费用|续费|ECS|快照|工单.*(?:创建|提交|进度)")
_READONLY_AUTH_ACTIONS = (
    "ListRegions", "ListInstances", "DescribeInstancePasswordsSetting", "ListDisks",
    "ListInstancePlansModification", "ListSnapshots", "DescribeMonitorData", "ListPlans",
    "ListCustomImages", "AlidnsDescribeDomainRecords")


def is_authorization_turn(text):
    """授权确认轮：客户仅告知已给工单小二/专员授权，无新的业务问题。"""
    raw = str(text or "").strip()
    if not raw or len(raw) > 80:
        return False
    if _AUTH_REJECT_RE.search(raw):
        return False
    t = re.sub(r"[\s，,。.!！~～、;；:：]+", "", raw)
    t = re.sub(r"(?:谢谢|感谢|辛苦您?了?|麻烦了?|好的|嗯|行|ok|OK)$", "", t, flags=re.I)
    return bool(t and _AUTH_ONLY_RAW_RE.fullmatch(t))


def auth_context_for(text, state=None):
    """解析授权轮上下文：授权对象/用途 + 只读API可查询性（不可查）。"""
    hist = []
    if isinstance(state, dict):
        hist = [str(h.get("text") or "") for h in (state.get("history") or []) if isinstance(h, dict)]
    prior = " ".join(hist[-4:])
    purpose = "工单内上机排查（以工单授权页实际内容为准）"
    if re.search(r"死机|宕机|卡死|性能|atop|iostat|日志|OOM|内存", prior, re.I):
        purpose = "工单内上机排查（历史死机/性能与系统日志分析，以工单授权页为准）"
    return {
        "ignored": True,
        "reply": False,
        "granted_to": "工单小二/专员",
        "purpose": purpose,
        "customer_statement": str(text or "")[:200],
        "readonly_queryable": False,
        "query_api": None,
        "reason": "SWAS 公开只读 API 不提供工单授权/服务授权记录或授权内容查询；授权内容仅工单侧可见，Skill 无法读取或核验授权状态。",
        "apis_checked": list(_READONLY_AUTH_ACTIONS),
    }


def auth_turn_rep(question, state=None):
    """授权轮最小报告：忽略且不回复，仅保留授权上下文与只读可查性结论。"""
    auth = auth_context_for(question, state)
    return {
        "scene": "auth/authorization_turn",
        "root_cause": {"object": "授权确认轮", "mechanism": "授权轮已忽略，不生成对客回复",
                       "trigger": "客户告知已给工单小二授权", "confidence": "confirmed"},
        "findings": [], "steps": [], "cmds": [], "dispositions": [], "safety": [], "docs": [],
        "unverified": [], "api_facts": {}, "kb_answers": [], "customer_answer": "",
        "routing_status": "ignored_auth_turn", "ignored_auth_turn": True,
        "auth_context": auth, "capability_applied": True,
    }


def is_trivial(text):
    t = (text or "").strip()
    return (not t) or t in GREETING or t in ACK or len(t) < 6


def record(state, turn_text, scene, answer, abstain=False, intents=None):
    """把一轮结果写入 state（旧版回放用）；返回 (new_state, status)。"""
    st = copy.deepcopy(state or new_state())
    st["turn_no"] += 1
    st["history"].append({"turn": st["turn_no"], "text": turn_text})
    if is_trivial(turn_text):
        st["status"] = "awaiting_substantive"
        return st, "awaiting_substantive"
    for x in (intents or []):
        t = (x.get("intent") or x.get("text") or "").strip() if isinstance(x, dict) else str(x).strip()
        if t and t not in st["intents"]:
            st["intents"].append(t)
    is_clarify = (scene == "pending_main") or bool(abstain)
    if scene and scene != "pending_main" and scene not in st["answered_scenes"]:
        st["answered_scenes"].append(scene)
    if is_clarify:
        st["clarify_used"] += 1
        if st["clarify_used"] > MAX_CLARIFY_TOTAL:
            st["status"] = "escalated"
            return st, "escalated"
        st["status"] = "clarifying"
        return st, "clarifying"
    if answer and answer == st.get("last_answer") and scene == st.get("last_scene"):
        st["status"] = "repeat_guard"
        return st, "repeat_guard"
    st["last_answer"] = answer
    st["last_scene"] = scene
    st["status"] = "answered"
    return st, "answered"


# ---------------------------------------------------------------- 入口用（state 接入）

def extract_provided(text):
    """从客户文本抽取「已提供字段」：32 位 hex 实例ID / 16-20 位订单号 / 11 位手机号。"""
    t = str(text or "")
    out = {}
    m = _IID_RE.search(t)
    if m:
        out["instance_id"] = m.group(0)
    m = _ORDER_RE.search(t)
    if m:
        out["order_no"] = m.group(0)
    m = _PHONE_RE.search(t)
    if m:
        out["phone"] = m.group(0)
    return out


_ASK_CUES = ("请提供", "请补充", "请告知", "请确认", "提供一下", "告知一下", "麻烦提供", "麻烦告知")


def _drop_answered_asks(answer, provided):
    """把「已经提供过的字段」对应的追问步骤去掉（并重新编号）。"""
    if not provided or not answer:
        return answer
    lines = answer.split("\n")
    out, dropped = [], False
    for ln in lines:
        m = re.match(r'^\s*(\d+)\.\s*(.*)$', ln)
        if m:
            s = m.group(2)
            asky = any(c in s for c in _ASK_CUES)
            if asky and provided.get("instance_id") and ("实例ID" in s or "实例 ID" in s or "实例id" in s.lower() or "实例 ID" in s):
                dropped = True
                continue
            if asky and provided.get("order_no") and "订单号" in s:
                dropped = True
                continue
            if asky and provided.get("phone") and ("手机号" in s or "手机" in s or "电话" in s):
                dropped = True
                continue
        out.append(ln)
    if not dropped:
        return answer
    res, n = [], 0
    for ln in out:
        m = re.match(r'^\s*(\d+)\.\s*(.*)$', ln)
        if m:
            n += 1
            res.append("%d. %s" % (n, m.group(2)))
        else:
            res.append(ln)
    return "\n".join(res)


_FOLLOWUP_TMPL = (
    "上一条已为您说明「{obj}」；如仍异常，请补充异常时段、测试方向与复测结果，需核实可转专员。",
    "「{q}」已收到；{obj}说明见上一条，如仍未解决可补充现象或转专员核实。",
    "理解您补充的（{q}）；{obj}要点见上一条，仍异常请说明现象或转专员处理。",
)


def _bg(t):
    t = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", str(t or ""))
    return {t[i:i + 2] for i in range(len(t) - 1)}


def _cov(a, b):
    A, B = _bg(a), _bg(b)
    return (len(A & B) / len(A)) if A else 0.0


def _current_status(rep):
    af = rep.get("api_facts") if isinstance(rep.get("api_facts"), dict) else {}
    inst = af.get("instance") if isinstance(af.get("instance"), dict) else {}
    if isinstance(inst.get("fields"), dict):
        inst = inst.get("fields")
    return str((inst or {}).get("status") or (inst or {}).get("Status") or "")


def _current_fact_line(rep, contract=None):
    try:
        from _reply_facts import format_api_facts
        lines = format_api_facts(rep.get("api_facts") or {},
                                 friendly=bool((contract or {}).get("friendly_status")))
        return lines[0] if lines else ""
    except Exception:
        return ""


def _followup_answer(rep, question, shown=None):
    """重复场景下，按本轮问题从 steps 里挑最相关的 1–2 条（问题条件化，避免原样复读）。
    shown: 之前 requery 已用过的步骤（优先换没讲过的）。"""
    steps = [str(x).strip() for x in (rep.get("steps") or []) if str(x).strip()]
    q = (question or "").strip()
    if not steps or not q:
        return None
    _scene = str(rep.get("scene") or "")
    _af = rep.get("api_facts") if isinstance(rep.get("api_facts"), dict) else {}
    _mon = _af.get("monitor") if isinstance(_af.get("monitor"), dict) else {}
    _inst = _af.get("instance") if isinstance(_af.get("instance"), dict) else {}
    if isinstance(_inst.get("fields"), dict):
        _inst = _inst["fields"]
    if _scene.endswith("退款退订") and re.search(r"限制|一年|次数|数量", q):
        return ("若您问的是今年还能否继续退订：五天无理由全额退订仍有每用户每产品每自然年 1 台额度限制；"
                "非全额退余款没有公开的固定数量限制。本次能否退、能退多少，请以费用中心退订页对当前订单的实时判定为准。")
    if _scene.endswith("带宽跑满与限速") and _mon.get("out_bw_peak_mbps") is not None \
            and re.search(r"慢|下载|速度|网速", q):
        return ("当前只读数据仅能取到近期出网监控：只有峰值读数，未提供带宽上限或阈值，不能判断是否跑满，也不能直接判定下载慢的原因或排除入方向、高峰时段；"
                "请补充今天异常的时段、下载/上传方向与复测结果。需专员进一步核实，请提交工单。")
    shown = set(shown or [])
    scored = sorted(enumerate(steps), key=lambda kv: -_cov(q, kv[1]))
    rel = []
    for _i, s in scored:
        if _cov(q, s) < 0.05:
            continue
        if any(_cov(s, t) >= 0.6 or _cov(t, s) >= 0.6 for t in rel):
            continue            # 近重复步骤只留一条（避免 requery 把同一句话列两遍）
        rel.append(s)
    fresh = [s for s in rel if s not in shown]
    picked = (fresh or rel)[:2]
    if not picked:
        return None
    qs = q.replace("\n", " ")[:28]
    ct = contract_for(rep.get("scene"))
    if ct.get("suppress_hedge_head"):
        fact = _current_fact_line(rep, ct)
        status = _current_status(rep)
        step = ct.get("running_step") if status == "Running" else (
            ct.get("fallback_step") if status not in ("Running", "Stopped") else None)
        if step:
            return "\n".join(([fact] if fact else []) + [step])
        picked = [x for x in picked if "超过15分钟" in x or "运行中" in x or "刷新" in x] or picked
        lines = ([fact] if fact else []) + picked[:1 if fact else 2]
        return "\n".join(lines)
    rc = rep.get("root_cause") or {}
    head = ("初步判断：%s — %s。\n" % (rc.get("object") or "", rc.get("mechanism"))) if rc.get("mechanism") else ""
    if len(picked) == 1:
        return head + "针对您补充的「%s」：%s" % (qs, picked[0])
    return head + "针对您补充的「%s」：\n1. %s\n2. %s" % (qs, picked[0], picked[1])


def _followup_short(rep, question, n=0):
    obj = ((rep.get("root_cause") or {}).get("object") or "").strip() or "该问题"
    q = (question or "").strip().replace("\n", " ")[:24] or "您补充的情况"
    return _FOLLOWUP_TMPL[n % len(_FOLLOWUP_TMPL)].format(obj=obj[:24], q=q)


# ------------------------------ 第 9 轮：收尾/致谢短轮（短确认）

_CLOSE_ACK = ("好的", "好滴", "好嘞", "嗯", "哦", "谢谢", "感谢", "辛苦", "明白", "知道", "了解", "收到",
              "没有了", "没了", "暂时没有", "没问题", "可以了", "正常了", "好了", "再见", "行吧",
              "ok", "OK", "我试试", "试试", "试一下", "我来弄", "我再试", "我先再试", "看到了", "在测试",
              "不用了", "不需要了", "完成了", "登入了", "登入了", "解决了", "多谢", "非常感谢")
_CLOSE_BLOCK = ("麻烦", "帮", "请", "赠送", "处理", "答复", "确认", "删", "改", "查", "发", "给",
                "买", "退", "设置", "有做", "备份", "日志", "不知道", "不明白", "没解决", "未解决", "不行",
                "无法", "不能", "失败", "异常", "不通", "漏洞", "故障", "崩溃", "卡住", "停止", "更新",
                "升级", "购买", "付费", "续费", "到期", "释放", "备案", "域名", "登录")
_CLOSE_ASK = ("吗", "?", "？", "什么", "哪", "多少", "几", "是否", "能不能", "要不要", "有没有",
              "怎么", "如何", "为什么")
_CLOSING_TMPL = (
    "好的，后续如有其他问题，可随时联系我们继续只读核查或指引。",
    "好的，收到；如后续还需只读核查或控制台指引，随时发我。",
)


def _norm_close(t):
    return re.sub(r'[\s，,。.！!~～…;；:：\-_*()（）\[\]【】"“”\'‘’]+', "", str(t or ""))


_CLOSE_THANKS_RE = re.compile(
    r"^(?:谢谢|感谢|多谢|非常感谢|谢谢您|感谢您|辛苦了?)(?:您|你)?(?:的)?(?:周到)?"
    r"(?:服务|支持|帮助|回复|解答)?(?:啦|了|哈)?$")
_CLOSE_DONE_RE = re.compile(
    r"^(?:已经|已)?(?:做|处理|完成|登[录入]?|正常|好|可以|解决|没问题)(?:了|啦|哈)?"
    r"[，,]?(?:需要时候一定请教)?[，,]?(?:谢谢|感谢|多谢)(?:您|你)?(?:的)?"
    r"(?:周到)?(?:服务|支持|帮助|回复|解答)?(?:啦|了|哈)?$")
_CLOSE_TECH_RE = re.compile(
    r"帮我|请帮|帮忙|查一下|看一下|处理一下|重启|重置|退订|退款|账单|端口|报错|错误|实例|账号|订单|费用|密码|备份|日志"
    r"|无法|不能|失败|异常|不通|漏洞|故障|崩溃|卡住|停止|更新|升级|购买|付费|续费|到期|释放|备案|域名|登录")


_CLOSE_HEAD_BLOCK_RE = re.compile(
    r"[?？]|帮我|帮忙|请帮|请提供|请确认|怎么|如何|为什么|能否|是否|能不能|有没有"
    r"|无法|不能|失败|异常|不通|漏洞|故障|崩溃|卡住|停止|重启|重置|退订|退款|报错|错误|查一下|看一下|处理")


def _closing_target(raw):
    """多行合并消息（历史+新反馈）只按末行判断收尾；前文含诉求/问题则不视为收尾。"""
    lines = [ln.strip() for ln in str(raw or "").splitlines() if ln.strip()]
    if len(lines) <= 1:
        return str(raw or "").strip()
    head = " ".join(lines[:-1])
    if _CLOSE_HEAD_BLOCK_RE.search(head):
        return ""
    return lines[-1]


def is_closing(text):
    """客户收尾/致谢短轮（无新诉求）：回一句短确认即可，不重复整段答复、不计澄清预算。"""
    raw = _closing_target(str(text or "").strip())
    if not raw:
        return False
    s = _norm_close(raw)
    if not s:
        return False
    if re.search(r"[?？]|吗|什么|怎么|如何|是否|能不能|有没有", raw):
        return False
    if _CLOSE_THANKS_RE.fullmatch(s) or _CLOSE_DONE_RE.fullmatch(s):
        return True
    if len(s) > 35:
        return False
    # Completion/thanks mini-variants: "可以了，感谢" / "谢谢不用了" / "登入了，谢谢"
    if (re.search(r"可以了|正常了|登[录入]|完成|解决|不用了|没有了|好了", s)
            and re.search(r"谢谢|感谢|多谢|不用了|没有了|可以了|好了|正常了|登[录入]|完成|解决", s)
            and not _CLOSE_TECH_RE.search(s)):
        return True
    if any(x in s for x in _CLOSE_ASK):
        return False
    if any(x in s for x in _CLOSE_BLOCK):
        return False
    if not any(x in s for x in _CLOSE_ACK):
        return False
    r = s
    for c in sorted(_CLOSE_ACK, key=len, reverse=True):
        r = r.replace(c, "")
    return len(r) <= 6



_NUM_LINE_RE = re.compile(r"^\s*\d+[.、]\s*")
_ASK_LINE_RE = re.compile(
    r"^(?:请(?:补充|确认|说明|提供|描述|告知|明确)|能否(?:提供|说明)|您(?:是指|想确认|是想要))|请提供|请确认原|请补充")


def _substantive_clarify_answer(ans, rep=None):
    """R2-b：pending_main 的答复里是否已含「非问句的编号建议/知识直答」。

    纯澄清 = 全是问句 / 「请补充…」；一旦已有可用步骤（如知识直答），
    这轮就该记 answered（附追问不算 queued）。
    """
    if isinstance(rep, dict) and (rep.get("kb_answers") or []):
        return True
    n = 0
    for ln in str(ans or "").split("\n"):
        s = ln.strip()
        if not _NUM_LINE_RE.match(s):
            continue
        body = _NUM_LINE_RE.sub("", s).strip()
        if not body or body.endswith(("？", "?", "：", ":")):
            continue
        if _ASK_LINE_RE.search(body):
            continue
        n += 1
    return n >= 1


_KEEP_SAFETY = ("快照", "备份", "不可恢复", "不可逆", "回滚", "数据丢失", "业务低峰")
_KEEP_DISCLOSURE = re.compile(r"只读|需专员|需后台|需后端|提交工单|无法读取|无法代查|自行操作|按上述路径|请按上述")


def _dedupe_shown_lines(ans, st, drop=True):
    """R9-2 跨轮复读治理：删掉与已展示过的段落近同（bigram 覆盖 ≥0.72）的行，重编号。
    安全句（快照/不可恢复）与披露句不删；首轮只记录不删。返回 (new_ans, dropped_count)。"""
    shown = st.setdefault("shown_lines", [])
    lines = str(ans or "").split("\n")
    kept, dropped = [], 0
    for ln in lines:
        s = ln.strip()
        body = re.sub(r"^\s*\d+[.、]\s*", "", s)
        if not body:
            kept.append(ln)
            continue
        protect = any(k in body for k in _KEEP_SAFETY) or bool(_KEEP_DISCLOSURE.search(body))
        if drop and not protect and len(body) >= 10 and any(
                _cov(body, p) >= 0.72 or _cov(p, body) >= 0.72 for p in shown):
            dropped += 1
            continue
        kept.append(ln)
    num, out = 0, []
    for ln in kept:
        m = re.match(r"^(\s*)(\d+)([.、]\s*)(.*)$", ln)
        if m:
            num += 1
            out.append("%s%d%s%s" % (m.group(1), num, m.group(3), m.group(4)))
        elif ln.strip():
            out.append(ln)
    new = "\n".join(out).strip()
    if not new:
        return ans, 0
    # 若本轮步骤全部与上轮近同而被删空，只留事实行会让后续变成“已说明”敷衍；至少保留一条原步骤。
    _body_lines = [ln for ln in out if re.sub(r"^\s*\d+[.、]\s*", "", ln.strip())]
    _step_lines = [ln for ln in _body_lines if re.match(r"^\s*\d+[.、]\s*", ln)]
    if not _step_lines and any(re.match(r"^\s*\d+[.、]\s*", ln.strip()) for ln in lines):
        return ans, 0
    for ln in out:
        b = re.sub(r"^\s*\d+[.、]\s*", "", ln).strip()
        if len(b) >= 10 and b not in shown:
            shown.append(b)
    if len(shown) > 120:
        del shown[:-120]
    return new, dropped


def apply_turn(rep, state, question):
    """本轮（render_customer 之后）套用会话态。

    返回 (answer, new_state, actions)。
      * 已提供字段（实例ID/订单号/手机号）→ 去掉对应「请提供…」步骤
      * pending_main 澄清超过 MAX_CLARIFY_TOTAL 次 → 改为转专员（不再无限澄清）
      * 与上一轮答复逐字相同 → 换成简短跟进（不原样重发）
    """
    st = copy.deepcopy(state) if isinstance(state, dict) else new_state()
    for k, v in new_state().items():
        st.setdefault(k, v)
    st["turn_no"] = int(st.get("turn_no") or 0) + 1
    st.setdefault("provided", {})
    st["provided"].update(extract_provided(question))
    # 逐轮历史（最近 12 轮）：供下一轮 capability 分类做历史感知（写意图/禁止类续问）
    _hist = st.setdefault("history", [])
    if isinstance(_hist, list):
        _hist.append({"turn": st["turn_no"], "text": str(question or "")[:200]})
        if len(_hist) > 12:
            del _hist[:-12]

    # 0a) 授权确认轮：Skill 忽略该轮、不回复，仅记录授权对象/用途与只读可查性
    if is_authorization_turn(question):
        auth = auth_context_for(question, st)
        st["status"] = "ignored_auth_turn"
        st["actions"] = ["ignore_auth_turn"]
        if not isinstance(st.get("auth_context"), list):
            st["auth_context"] = []
        st["auth_context"].append(auth)
        if isinstance(rep, dict):
            rep["ignored_auth_turn"] = True
            rep["auth_context"] = auth
            rep["customer_answer"] = ""
        return "", st, ["ignore_auth_turn"]

    # 0) 收尾/致谢短轮：短确认（不复述整段、不计澄清预算、不进 escalated）
    if is_closing(question):
        ans = _CLOSING_TMPL[int(st["turn_no"]) % len(_CLOSING_TMPL)]
        st["status"] = "closed_ack"
        st["actions"] = ["closing_ack"]
        return ans, st, ["closing_ack"]

    scene = (rep.get("scene") or "").strip()
    ans = (rep.get("customer_answer") or "").strip()
    actions = []

    # 1) 已提供字段：不再追问
    na = _drop_answered_asks(ans, st["provided"])
    if na != ans:
        actions.append("drop_answered_ask")
        ans = na

    # 1b) R9-2 跨轮复读治理：仅在客户基本重复同一问时删减已展示行；新追问/补充不得被删成空泛回复。
    _prevq = (st.get("questions_by_scene") or {}).get(scene) if scene else None
    _qsame_prev = bool(_prevq and question and max(_cov(question, _prevq), _cov(_prevq, question)) >= 0.78)
    ans, _nd = _dedupe_shown_lines(ans, st, drop=(int(st.get("turn_no") or 0) > 1 and _qsame_prev))
    if _nd:
        actions.append("dedupe_shown")

    # 2) 澄清预算：pending_main 澄清超过 2 次 → escalate
    is_clarify = (scene == "pending_main") or bool(rep.get("abstain"))
    if is_clarify and _substantive_clarify_answer(ans, rep):
        # R2-b：已给出实质建议（知识直答/编号步骤）→ 记为 answered，不把「答+追问」算成纯澄清
        actions.append("clarify_as_answer")
        for _d in (rep.get("dispositions") or []):
            if isinstance(_d, dict) and _d.get("disposition") == "queued":
                _d["disposition"] = "answered"
                if _d.get("reason_code") in (None, "ROUTE_LOW_CONFIDENCE", "MAIN_TARGET_AMBIGUOUS", "WAITING_CUSTOMER"):
                    _d["reason_code"] = "ANSWERED_WITH_GUIDANCE"
        is_clarify = False
    if is_clarify:
        st["clarify_used"] = int(st.get("clarify_used") or 0) + 1
        st["pending_clarify"] = True
        if st["clarify_used"] > MAX_CLARIFY_TOTAL:
            _q = (question or "").strip().replace("\n", " ")[:20] or "该问题"
            if st.get("status") == "escalated":
                ans = "已为您转接专员进一步核实，请稍候；如需补充信息可直接在此留言，专员会一并查看。"
            else:
                _prep = []
                if not (st.get("provided") or {}).get("instance_id"):
                    _prep.append("实例 ID")
                _prep.append("报错原文或截图")
                ans = ("关于「%s」：已多次向您确认仍未能定位到具体问题，这边为您转接专员进一步核实；"
                       "请一并准备%s，方便专员跟进。" % (_q, "、".join(_prep)))
            st["status"] = "escalated"
            actions.append("clarify_escalate")
            st["last_scene"] = scene
            st["last_answer"] = ans
            st["actions"] = actions
            return ans, st, actions
        st["status"] = "clarifying"
    else:
        st["pending_clarify"] = False

    # 3) 与上一轮（或同场景此前答复）逐字相同 → 简短跟进（重复守卫，措辞轮换）
    by_scene = st.setdefault("answers_by_scene", {})
    prev_scene = by_scene.get(scene)
    last = st.get("last_answer")
    # R5-2：相似度守卫只在「客户基本重复同一问」时触发（同场景问题 bigram 覆盖 ≥0.5 且答复相似 ≥0.65）
    qmap = st.setdefault("questions_by_scene", {})
    prev_q = qmap.get(scene)
    _qsim = 0.0
    if prev_q and question:
        _qsim = max(_cov(question, prev_q), _cov(prev_q, question))
    _asim = 0.0
    if ans and not is_clarify:
        for _ref in (last, prev_scene):
            if _ref:
                _asim = max(_asim, _cov(ans, _ref), _cov(_ref, ans))
    same = bool(ans) and not is_clarify and (
        (last is not None and ans == last) or (prev_scene is not None and ans == prev_scene)
        or (_qsim >= 0.72 and _asim >= 0.78))
    if scene and scene != "pending_main":
        qmap[scene] = question
    if same:
        n_rep = int(st.get("repeat_guard_used") or 0)
        qa = _followup_answer(rep, question, st.get("shown_steps") or st.get("requery_steps"))
        if qa:
            ans = qa
            actions.append("repeat_guard_requery")
            st.setdefault("requery_steps", [])
            for sx in (rep.get("steps") or []):
                sx = str(sx).strip()
                if sx and sx in qa and sx not in st["requery_steps"]:
                    st["requery_steps"].append(sx)
        else:
            ans = _followup_short(rep, question, n_rep)
            actions.append("repeat_guard")
        st["repeat_guard_used"] = n_rep + 1
        st["status"] = "repeat_guard"
    else:
        st["last_answer"] = ans
        if scene and scene != "pending_main":
            by_scene[scene] = ans
        if not is_clarify:
            st["status"] = "answered"

    # 增量回答：记录已展示过的步骤，下一轮重复场景不再复述（只答新增）
    _shown = st.setdefault("shown_steps", [])
    for sx in (rep.get("steps") or []):
        sx = str(sx).strip()
        if sx and sx in ans and sx not in _shown:
            _shown.append(sx)
    if len(_shown) > 60:
        del _shown[:-60]
    # current_topic：最近一个非 pending_main 的 scene（sticky）
    if scene and scene != "pending_main":
        st["current_topic"] = scene

    st["last_scene"] = scene
    if scene and scene != "pending_main" and scene not in st["answered_scenes"]:
        st["answered_scenes"].append(scene)
    for d in (rep.get("dispositions") or []):
        it = (d.get("intent") or "").strip() if isinstance(d, dict) else ""
        if it and it not in st["intents"]:
            st["intents"].append(it)
    st["actions"] = actions
    return ans, st, actions


def selfcheck():
    s = new_state("t")
    s, st = record(s, "人工服务", None, "")
    assert st == "awaiting_substantive", st
    s, st = record(s, "我的带宽只有 50M 怎么办", "bandwidth/带宽跑满与限速", "A")
    assert st == "answered" and s["last_answer"] == "A"
    s, st = record(s, "还是不行啊还是不行", "bandwidth/带宽跑满与限速", "A")
    assert st == "repeat_guard", st
    for i in range(3):
        s, st = record(s, "补充信息 %d 好长好长" % i, "pending_main", "请问具体现象？")
    assert st == "escalated" and s["clarify_used"] == 3, (st, s["clarify_used"])

    # apply_turn：已提供字段不再追问 / 重复 → 简短跟进 / 澄清超限 → 转专员
    st0 = new_state("t2")
    rep = {"scene": "billing/购买与优惠资格", "customer_answer": "1. 请提供订单号和截图\n2. 活动价仅限新购首年\n3. 可询价",
           "root_cause": {"object": "轻量实例购买优惠"}}
    a1, st1, ac1 = apply_turn(rep, st0, "帮我看看")
    assert a1 == rep["customer_answer"] and not ac1
    a2, st2, ac2 = apply_turn(rep, st1, "2006828844310364")
    assert "drop_answered_ask" in ac2 and "请提供订单号" not in a2, a2
    a3, st3, ac3 = apply_turn(rep, st2, "还是这个")
    assert "repeat_guard" in ac3 and ("上一条已为您说明" in a3 or "已收到" in a3 or "理解您的补充" in a3), a3
    st4 = new_state("t3"); st4["clarify_used"] = 2
    repc = {"scene": "pending_main", "customer_answer": "1. 请补充具体现象", "root_cause": {}}
    ace, st5, ac5 = apply_turn(repc, st4, "还是不知道")
    assert "clarify_escalate" in ac5 and "转接专员" in ace, ace

    # 第 9 轮：收尾短轮（短确认，不转专员/不复述）/ 近似重复守卫 / 已给实例ID不再追问
    assert is_closing("没有了，谢谢") and is_closing("好的，我试试第一种方式，谢谢啦") and is_closing("可以了 能正常访问了 谢谢")
    assert not is_closing("好了吗") and not is_closing("好的，麻烦赠送一下") and not is_closing("怎么绑定域名")
    ac_, stc, acc = apply_turn(repc, st4, "没有了，谢谢")
    assert "closing_ack" in acc and "随时" in ac_ and "转接专员" not in ac_, ac_
    st_ = new_state("t6")
    _a1, st_, _ = apply_turn(rep, st_, "订单为什么退不了")
    _a2, st_, ac2_ = apply_turn(rep, st_, "还有别的问题")
    assert any(x.startswith("repeat_guard") for x in ac2_), ac2_
    st7 = new_state("t7"); st7["clarify_used"] = 2; st7["provided"] = {"instance_id": "a" * 32}
    _ae, _st7, _ace = apply_turn(repc, st7, "还是不知道啊")
    assert "clarify_escalate" in _ace and "实例 ID" not in _ae, _ae
    st8 = new_state("t8"); st8["clarify_used"] = 3; st8["status"] = "escalated"
    _ae2, _st8, _ace2 = apply_turn(repc, st8, "还是不知道啊")
    assert "已为您转接专员" in _ae2 and "多次向您确认" not in _ae2, _ae2
    print("[selfcheck] swas_conversation OK")


if __name__ == "__main__":
    selfcheck()
