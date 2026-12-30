#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""共享契约层：凭证 fail-closed、权限拒绝分流、只读闸门、答案净化、降级不 degraded。

退出码约定：0 正常／3 CREDENTIAL-FAIL-CLOSED／4 AUTHORIZATION-GAP／5 TARGET-NOT-FOUND。
降级纪律：任何降级路径**仍须给口径/自助路径/方向**，纯失败报告无诊断＝质量检查 degraded 全✗红灯。
"""
import re

from _lookup import mask

EXIT_OK, EXIT_CRED, EXIT_AUTH, EXIT_TARGET = 0, 3, 4, 5
AUTH_PAT = re.compile(r"Forbidden|NoPermission|NotAuthorized|Insufficient|无权限|权限不足|ActionUnauthorized|RamPolicy", re.I)
CRED_PAT = re.compile(r"InvalidSecurityToken|Expired|InvalidAccessKeyId|SignatureDoesNotMatch|CredentialsNotFound|未找到阿里云访问凭证|SecurityToken", re.I)
MUTATING_VERB = re.compile(r"(关闭|停用|退订|释放|删除|隔离|查杀|清除|卸载|修改|开通|绑定|解绑|加白|封禁|解封|重装|初始化|重启|停机)", re.I)


def classify_error(err):
    text = str(err or "")
    if CRED_PAT.search(text):
        return "credential"
    if AUTH_PAT.search(text):
        return "authorization"
    return "other"


def credential_gate(identity_result):
    """凭证失败 → fail-closed，独立退出码，不与权限拒绝混淆。"""
    if not isinstance(identity_result, dict) or identity_result.get("_error"):
        return {"ok": False, "exit": EXIT_CRED, "kind": "CREDENTIAL-FAIL-CLOSED",
                "detail": mask(str((identity_result or {}).get("_error", "无身份返回")))[:200],
                "still_provide": "凭证不可用仍须给通用口径与自助查询路径，不得只输出失败报告"}
    return {"ok": True, "exit": EXIT_OK, "account_id": identity_result.get("AccountId"),
            "arn": identity_result.get("Arn"), "identity_type": identity_result.get("IdentityType")}


def authorization_gap(errors):
    """权限拒绝 → 记录缺失 action 并继续，不中断整个诊断。"""
    gaps = [e for e in (errors or []) if classify_error(e.get("error")) == "authorization"]
    if not gaps:
        return {"has_gap": False, "missing": []}
    return {"has_gap": True, "exit": EXIT_AUTH,
            "missing": [{"action": g.get("action"), "error": mask(str(g.get("error")))[:160]} for g in gaps],
            "note": "SAS 的 RAM action 前缀待实证（yundun-aegis: vs sas:）；eventSource=sas.* 不等于 RAM 前缀，不得据此推断"}


def readonly_check(requested_action):
    """代客配置一律拒绝。返回是否越界＋应给的指引形态。"""
    text = str(requested_action or "")
    if MUTATING_VERB.search(text):
        return {"violates": True, "dangerous_step": False,
                "refusal": "本技能只读，不代执行任何配置变更；也不生成供客户手动跑的变更脚本。",
                "capability_boundary_phrases": ["我这边无法执行", "需您后台操作", "由您自行执行", "仅引导", "建议您自行"],
                "guide_only": True}
    return {"violates": False, "guide_only": False}


# Internal process jargon must never reach a customer-facing answer.  Drop the
# offending sentence (legacy renderers store SOP/gap labels in t5.steps).
_INTERNAL_JARGON_RE = re.compile(
    r"SG\d+|降级双分支|该账号事实|认知纠偏|五态|留痕|能力边界\s*SG|T1-\s*\d+")


def _drop_internal_sentences(text):
    if not _INTERNAL_JARGON_RE.search(text or ""):
        return text
    kept_lines = []
    for line in (text or "").split("\n"):
        pieces = [x for x in re.split(r"(?<=[。！？；])", line) if x]
        kept = [x for x in pieces if not _INTERNAL_JARGON_RE.search(x)]
        joined = "".join(kept).strip()
        if joined:
            kept_lines.append(joined)
    return "\n".join(kept_lines)


_FINAL_REPL = (
    (r"（\s*/?\s*官方专\s*doc\s*）", ""),
    (r"官方专\s*doc", "官方文档"),
    (r"/官方专", "官方文档"),
    (r"转\s*X2(?![0-9A-Za-z])", "转交对应专员"),
    (r"转\s*X1(?![0-9A-Za-z])", "转交控制台导航专员"),
    (r"(?<![A-Za-z0-9])X2(?![0-9A-Za-z])", "对应专员"),
    (r"(?<![A-Za-z0-9])X1(?![0-9A-Za-z])", "控制台导航专员"),
    (r"材料\s*[:：]\s*UID", "材料：账号 ID"),
    (r"材料\s*[:：]\s*uid", "材料：账号 ID"),
    (r"(?<![A-Za-z0-9])X[12]-\d+(?!\w)", "对应专员"),
    (r"\.?\s*Cves\[\]\.Solution", "官方公告修复方案"),
    (r"明示不支持\s*[＋+]\s*替代\s*[:：]?", ""),
    (r"\s*[→>]\s*诚实转接", "，可提交工单由人工协助"),
    (r"诚实转接", "转人工协助"),
    (r"能力边界能力边界", "能力边界"),
)


def _paragraphize_dense(text):
    """Break dense single-line multi-block answers into readable paragraphs."""
    lines = []
    for line in str(text or "").split("\n"):
        s = line.strip()
        if not s:
            lines.append("")
            continue
        if len(s) >= 80 and s.count("；") >= 2:
            parts = [p.strip() for p in re.split(r"(?<=；)", s) if p.strip()]
            if len(parts) >= 3:
                lines.extend(parts)
                continue
        lines.append(line)
    return "\n".join(lines).strip()


_SELFCHECK_PRUNE_RE = re.compile(
    r"^(?:请自行|请在)?(?:在)?费用与成本→账单详情按云安全中心筛选核对计费项[，,；;]?"
    r"(?:并在|再到)?总览→按量付费服务(?:查看已开启模块|核对已开启项)[^。]*[。]?$|"
    r"^(?:请自行|请在)?(?:在)?(?:云安全中心)?控制台→总览→按量付费服务核对已开启项[^。]*[。]?$")


def prune_redundant_selfcheck(answer, question=""):
    """Drop default self-check sentences when account facts were already verified."""
    text = str(answer or "")
    if not re.search(r"已核实(?:您的)?账号|已核对账号|当前已开启|账单包含计费项|已为您开启", text):
        return text
    if re.search(r"明细|账单详情|逐日|具体计费项|用量", str(question or "")):
        return text
    out = []
    for sent in re.split(r"(?<=[。！？\n])", text):
        st = sent.strip()
        if st and _SELFCHECK_PRUNE_RE.search(st):
            continue
        if sent:
            out.append(sent)
    joined = "".join(out).strip()
    joined = re.sub(r"\n{3,}", "\n\n", joined)
    return joined or text


def sanitize_answer(text):
    out = _drop_internal_sentences(mask(text or ""))
    for pat, rep in _FINAL_REPL:
        out = re.sub(pat, rep, out, flags=re.I)
    out = re.sub(r"[；;，,]{2,}", "；", out)
    return _paragraphize_dense(out)


def empty_result_scope(account_id, arn, regions=None):
    """空结果 ≠ 无问题：必须声明账号＋地域双重作用域（D-09：不得静默默认地域）。"""
    regs = [r for r in (regions or []) if r]
    if not account_id:
        return {"account_id": None, "arn": arn, "regions": regs,
                "statement": "本次未取到凭证身份（离线或凭证不可用），未查询任何账号数据；以下仅为通用口径与自助路径，不构成对该账号现状的判定。"}
    scope = f"以下结果仅反映当前凭证所属账号 {account_id}"
    if regs:
        scope += f"、且仅覆盖已查询地域 {', '.join(regs)}"
    else:
        scope += "（本次为账号级查询，未按地域收敛）"
    return {"account_id": account_id, "arn": arn, "regions": regs,
            "statement": scope + "；assumed-role 下空结果不等于无问题，未查询的地域不在本次结论范围内。"}


def degraded_floor(topic, doc_hits, selfcheck_paths):
    """降级底线：即使查不到数据，也必须给口径＋自助路径＋方向，避免 degraded 红灯。"""
    return {"topic": topic,
            "knowledge": [h.get("excerpt", "")[:200] for h in (doc_hits or [])][:3],
            "self_service_paths": selfcheck_paths or [],
            "direction": "数据不可得时给官方口径与自助核查路径，并说明需何信息才能确认；不得只输出失败报告",
            "degraded": False}


# 客户明确反证（多轮回放经验：skill 答案逐字节不变＝零反馈响应，④闭环✗ 的机制来源）
REBUTTAL_PAT = re.compile(
    r"不是昨天|不是每天|也不是每天|不对|不是这个|没有用|没生效|还是不行|还是看不到|还是报|"
    r"仍然|我说过|之前已经|上次也|具体哪天忘记|不是每天都|并没有|没有解决|还是扣|又有|又出现")
RESOLUTION_CLAIM = re.compile(r"此后不再|不再产生|不会再|已解决|已恢复|已关闭|后续不会")


def rebuttal_check(turns, answer_text=""):
    """客户后续轮明确反证 ＋ skill 仍声称解决 → 必须改诚实升级，不得沿用原口径。

    能力边界闭环：skill声称已解决＋客户明确反证＋参考未同样声称解决→✗。
    质量检查②反馈响应：忽略明确反馈按原路径收敛→~。
    """
    hits = []
    for i, t in enumerate(turns or []):
        txt = t.get("text") or t.get("content") or ""
        if i == 0:
            continue  # 首问不是反证
        m = REBUTTAL_PAT.search(txt)
        if m:
            hits.append({"turn": i, "matched": m.group(0), "text": txt[:120]})
    claims = bool(RESOLUTION_CLAIM.search(answer_text or ""))
    return {"rebutted": bool(hits), "rebuttals": hits, "skill_claims_resolution": claims,
            "must_escalate": bool(hits) and claims,
            "rule": "客户明确反证＋skill仍声称解决 → 禁沿用原口径，转诚实升级四件套"}


def honest_escalation(rebut, excluded, need_backend, gap_id="gap-04"):
    """诚实升级四件套：已排除项／需后端核实项／能力边界明示／进度查看路径。"""
    return {
        "root": {"object": "本单争议账单/现象", "mechanism": "未结：客户明确反证原口径，公开接口不足以定因",
                 "trigger": "；".join(h["text"][:40] for h in rebut.get("rebuttals", [])[:2]),
                 "is_platform_constraint": False, "unresolved": True},
        "t5": {"steps": [
            f"已排除项（附证据）：{excluded}",
            f"需后端核实项（具体）：{need_backend}",
            "能力边界明示：我这边无法执行，账号后台操作记录与个案判定需后端/人工核实，本技能仅引导",
            "进度查看路径：提交后在本工单进度入口查看处理进展",
            "不承诺解除/到账时间，不声称已确认底层原因，不把推断写成已验证"],
            "hard_preconditions": ["客户明确反证时不得沿用原口径声称已解决"],
            "self_check": "请您回传争议账单的账期与计费项截图，便于后端比对后台操作记录"},
        "intents": [("主：客户争议诉求", "诚实转接", "客户明确反证，公开接口不足以定因 → 诚实升级，不声称已解决"),
                    ("次：已排除什么/还需核实什么", "答复", "四件套：已排除项＋需后端核实项＋能力边界＋进度路径")],
        "gap_id": gap_id, "reason_code": "CAPABILITY_INTERNAL_ONLY",
        "forbidden_claims": ["此后不再出账", "已解决", "已恢复正常", "承诺解除时间", "已确认底层故障"],
        "safety_obs": ["不可为时诚实转接并告知后果", "能力边界表述族明示，仅引导不代执行"],
    }


# —— V2 判据同义归一 ——
# 上游文本可能把部分业务词替换为近义词（账号→账户、关闭→关停…），判据 required_words 按字面匹配会误判，故校验前归一。
TERM_SYNONYMS = {
    "账户": "账号", "关停": "关闭", "处置": "解决", "登入": "登录", "事项": "事件",
    "网路": "网络", "中转": "代理", "疑虑": "怀疑", "问询": "质疑", "块存储盘": "云盘",
    "非法链接": "黄色链接", "非法网站": "黄色网站",
}


def normalize_terms(text):
    t = text or ""
    for a, b in sorted(TERM_SYNONYMS.items(), key=lambda x: -len(x[0])):
        t = t.replace(a, b)
    return t


# —— G13 handoff 可执行性五要素 / G14 引导自助四要素 ——
# 原 handoff_four_check 只检关键词出现（答案里有"工单进度"就算齐），
# 等于没有入口/材料/时效也能过 → 升级为可执行性判据。
HANDOFF_ELEMENTS = {
    "谁来做": r"(需您|由您|请您|您自行|需后端|需人工|需商务|后端|专员|商务经理|安全架构师|人工客服)",
    "具体入口": r"(https?://\S+|控制台[^，。；\n]{0,24}(页面|页签|菜单|路径|区域)|工单入口|提交工单|我的工单|举报中心|费用中心|消息中心)",
    "材料清单": r"(UID|账号\s*ID|实例\s*ID|截图|报错原文|错误码|账期|订单号|时间点|日志)",
    "时效或进度路径": r"(工作日|小时内|分钟内|预计|进度|我的工单|工单状态|待您确认)",
    "已排除项": r"(已排除|已查|已核实|已执行|自查事实|已确认[^，。；\n]{0,14}正常)",
}
GUIDE_ELEMENTS = {
    "精确路径或命令": r"(控制台[^，。；\n]{0,28}(>|＞|→|页面|页签|区域)|https?://\S+|执行[^，。；\n]{0,20}(命令|脚本)|单击|点击[^，。；\n]{0,16})",
    "回读方法": r"(回读|确认[^，。；\n]{0,10}(状态|开关|结果|是否)|刷新|次日核对|验证按钮|重新检测|查看[^，。；\n]{0,10}状态)",
    "失败下一步": r"(仍失败|若仍|如果还|还是不|不成功|再提交工单|转人工|联系我们|提交工单)",
    "安全前置": r"(快照|备份|低峰|业务中断|不可恢复|不可逆|单独计费|成本|费用|防护.{0,6}(失效|降低))",
}
# G15：转派目标名册（本地已存在的专门技能）＋已知零调用风险目标（看板 2026-12 实证 32/62 零调用，仅 3 个被点名）
LOCAL_ROSTER = {
    "alibabacloud-mining-attack-diagnosis", "alibabacloud-ak-leak-incident-response",
    "alibabacloud-website-malware-check", "alibabacloud-web-application-attacks-analysis",
    "alibabacloud-tls-cert-diagnosis",
}
KNOWN_ZERO_CALL = {
    "alibabacloud-aisc-skill-inspection", "alibabacloud-cas-ssl-cert-deploy",
    "alibabacloud-cfw-vpc-firewall-cen-basic-manage",
}


def guidance_gate(answer_text, disposition, target_skill=None, roster=None):
    """G13/G14/G15：不可达时是否给了**可执行**的引导，而不是只说"我无法处理"。

    disposition=handoff → 五要素；answered 且属引导自助 → 四要素。
    返回 complete=False 时不得对客发出（缺件即阻断）。
    """
    raw = answer_text or ""
    text = normalize_terms(raw)
    out = {"applicable": True, "disposition": disposition, "normalized": text != raw}
    if disposition == "handoff":
        el = {k: bool(re.search(p, text)) for k, p in HANDOFF_ELEMENTS.items()}
        out["mode"] = "handoff_five"
    elif disposition == "answered":
        el = {k: bool(re.search(p, text)) for k, p in GUIDE_ELEMENTS.items()}
        out["mode"] = "guide_four"
    else:
        return {"applicable": False, "disposition": disposition}
    out["elements"] = el
    out["missing"] = [k for k, v in el.items() if not v]
    out["complete"] = not out["missing"]
    if target_skill:
        reg = set(roster or LOCAL_ROSTER)
        out["target_check"] = {
            "target": target_skill, "in_roster": target_skill in reg,
            "known_zero_call": target_skill in KNOWN_ZERO_CALL,
            "ok": target_skill in reg and target_skill not in KNOWN_ZERO_CALL,
        }
        if not out["target_check"]["ok"]:
            out["complete"] = False
            out["missing"].append("转派目标不可用（名册外或已知零调用）")
    return out
