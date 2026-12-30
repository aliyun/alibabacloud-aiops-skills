#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SWAS 共享客户视图层（_customer_view）：对客可读文本的渲染（三包同文）。

从 _report.py 抽出的对客视图（render_customer + 去重/去断言/步骤挑选）；
SAS 对齐：客户可见内容与内部审计字段分离，只消费 rep 的客户字段。
"""
import re

from _reply_facts import format_api_facts
from _scene_contracts import contract_for


def _scrub_internal_text(t):
    """Defense-in-depth: never expose internal evidence/audit wording in customer text."""
    import re as _r
    t = str(t or "")
    t = _r.sub(r"[（(][^（）()]*(?:E级|官方待核|开发前核实|小二经验|工单实证)[^（）()]*[）)]", "", t)
    t = _r.sub(r"E级|官方待核|开发前核实|小二经验性推断|工单实证口径", "", t)
    t = _r.sub(r"[（(]\s*[）)]", "", t)
    t = re.sub(r"(实例)\s+[0-9a-fA-F]{16,}\s*", r"\1", t)
    return _r.sub(r"[ \t]+", " ", t).strip()


def _clean_cust_text(t):
    t = str(t or "")
    for a, b in (("无官方锚、不得对客硬答", "以官方页面说明为准"),
                 ("不得对客硬答", "以官方页面说明为准"),
                 ("判据待核项不实现", ""),
                 ("（GAP）", "（需后台核实）"), ("GAP", "需后台核实"),
                 ("（镜像操作属 P2 侧引导）", ""), ("P2 侧引导", "对应迁移指引"), ("P2侧引导", "对应迁移指引"),
                 ("P2 侧", "对应迁移"), ("P1 侧", "对应产品"), ("P3 侧", "对应计费"),
                 ("内部不可查", "需后台核实"),
                 ("（采集步）", ""), ("(采集步)", ""), ("采集步", ""),
                 ("agent 意图清单判定需转专员/内部能力", "需转专员核实"),
                 ("（实例在当前凭证账号或地域下不可见）", ""),
                 ("实例在当前凭证账号或地域下不可见", "需先确认实例归属账号/地域"),
                 ("能力边界", ""), ("内部能力", "后台信息")):
        t = t.replace(a, b)
    return t.strip()


_CUST_STEP_KWS = ("控制台", "入口", "路径", "版本", "端口", "命令", "重启", "快照", "备份", "检查",
                  "确认", "登录", "提交", "升级", "扩容", "放行", "防火墙", "退订", "退款",
                  "专员", "工程师", "封禁", "DDoS", "黑洞", "清洗", "链路", "网络", "跨境", "规则",
                  "购买", "规格", "公网", "IP", "订单", "费用", "香港", "迁移",
                  "测速", "单位", "复发", "对比", "Cloudflare", "探测", "节点", "延迟", "续费", "保修", "退旧")


def _pick_cust_steps(steps, n=3, question=""):
    """③ 关键步骤候选（按优先级排）：第 0 条必留；其余按 关键词命中 + 与本轮问题的 n-gram 相关度 降序。
    相关度让「知识库命中（knowledge.jsonl 追加的步骤）」能进对客前 3 步。返回 [(原序, text)]。"""
    steps = [str(x) for x in steps]
    if not steps:
        return []
    if len(steps) <= n:
        return list(enumerate(steps))
    q = question or ""

    def _sc(k):
        s = steps[k]
        kw = sum(1 for w in _CUST_STEP_KWS if w in s)
        rel = _ngram_cov(q, s) if q else 0.0
        return -(kw + rel * 8.0)

    rest = sorted(range(1, len(steps)), key=lambda k: (_sc(k), k))
    return [(0, steps[0])] + [(k, steps[k]) for k in rest[:n - 1]]


_CUST_INTENT_TAGS = ("（客户澄清主诉）", "（客户补充所需信息）")


def _cust_intent(t):
    """意图文本去流程标签（「（客户澄清主诉）」等是台账字段，不是对客话术）。"""
    t = str(t or "")
    for x in _CUST_INTENT_TAGS:
        t = t.replace(x, "")
    return t.strip()


def _ngram_cov(a, b, n=4):
    """a 的 n-gram 被 b 覆盖的比例（0~1）：对客文本去重（结论/步骤/安全提示）。"""
    a, b = str(a or ""), str(b or "")
    if len(a) < 10 or len(b) < 10:
        return 0.0
    A = {a[i:i + n] for i in range(len(a) - n + 1)}
    B = {b[i:i + n] for i in range(len(b) - n + 1)}
    return (len(A & B) / len(A)) if A else 0.0


def _dedupe_cust(ranked, mech="", n=3):
    """步骤去重：按优先级遍历候选（原序,text）；与结论句/已留步骤任一方向 n-gram 覆盖 ≥0.6 时只留信息更全的一条。"""
    kept = []
    for idx, s in ranked:
        s = str(s or "").strip()
        if not s:
            continue
        if mech and _ngram_cov(s, mech) >= 0.60:
            continue
        dup = None
        for i, (_, k) in enumerate(kept):
            if _ngram_cov(s, k) >= 0.60 or _ngram_cov(k, s) >= 0.60:
                dup = i
                break
        if dup is None:
            kept.append((idx, s))
        elif len(s) > len(kept[dup][1]):
            kept[dup] = (idx, s)
        if len(kept) >= n:
            break
    return [t for _, t in sorted(kept, key=lambda x: x[0])]


def _strip_cust_iid(t):
    """对客句不带长 hex 实例 ID（「实例 19db… 的公网带宽」→「实例的公网带宽」）。"""
    import re
    return re.sub(r"(实例)\s+[0-9a-fA-F]{16,}\s*", r"\1", str(t or ""))


_KB_META_CLAUSE_RE = re.compile(r"^(?:重启顺序|操作顺序|备份顺序)[：:]")
_KB_KEY_PHRASES = ("释放进程", "5-10分钟", "15分钟", "写入云盘", "持久化", "重启顺序")


def _bigram_cov(a, b):
    """短句/问句与知识子句的字面相关度（2-gram 覆盖，用于子点选择）。"""
    a = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", str(a or ""))
    b = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", str(b or ""))
    if len(a) < 2 or len(b) < 2:
        return 0.0
    A = {a[i:i + 2] for i in range(len(a) - 1)}
    B = {b[i:i + 2] for i in range(len(b) - 1)}
    return (len(A & B) / len(A)) if A else 0.0


_KB_NOISE_RE = re.compile(r"本单站点根目录|排查实例问题先索要|索要实例ID|索要.*截图|先索要|咨询：")
_KB_COND_RULES = (
    (re.compile(r"更换轻量公网IP|换IP只能重购"), r"更换.*IP|换.*IP|重购"),
    (re.compile(r"实例无法重启"), r"重启|无法启动|无法开机"),
    (re.compile(r"bt restart|宝塔"), r"宝塔|bt\b|面板"),
    (re.compile(r"救援模式"), r"救援|VNC"),
    (re.compile(r"不支持账号间过户|过户"), r"过户|账号.*转移"),
    (re.compile(r"不支持直接变更为\s*ECS|变更为ECS"), r"ECS|ecs|升级|迁移|变更"),
    (re.compile(r"无法重启|重启恢复登录"), r"重启|恢复登录"),
    (re.compile(r"暂不支持直接退订|阿里云App"), r"退订|退款"),
    (re.compile(r"ss -s|iftop 并回贴|定位占用带宽"), r"占用|带宽|进程|iftop|ss -s"),
)


def _kb_frag_ok(frag, q):
    frag = str(frag or ""); q = str(q or "")
    if _KB_NOISE_RE.search(frag):
        return False
    for rx, need in _KB_COND_RULES:
        if rx.search(frag):
            return bool(re.search(need, q, re.I))
    return True


def _select_kb_fragments(kb_answers, question, existing, max_total=2, status="", question_terms=None):
    """把 KB 命中按「；」拆成子点，按本轮问句选 1-2 条，并用已有事实/步骤做去重。
    单句 KB 保持整句；多子点 hub 不再整段堆入对客回复。"""
    existing = [str(x) for x in (existing or []) if str(x).strip()]
    selected = []
    q = str(question or "")
    max_total = max(1, int(max_total or 2))
    for item in (kb_answers or []):
        text = re.sub(r"\s+", " ", str(item or "")).strip()
        if not text:
            continue
        parts = [x.strip(" ，,。.;；") for x in re.split(r"[；;]+", text) if x.strip(" ，,。.;；")]
        if len(parts) <= 1:
            frag = parts[0] if parts else text.rstrip("。；; ")
            if frag and not _kb_frag_ok(frag, q):
                continue
            if frag and not any(_ngram_cov(frag, e) >= 0.32 or _ngram_cov(e, frag) >= 0.32
                                for e in existing + selected):
                selected.append(frag)
            if len(selected) >= max_total:
                break
            continue
        scored = []
        for frag in parts:
            if not _kb_frag_ok(frag, q):
                continue
            if _KB_META_CLAUSE_RE.match(frag) and not re.search(r"顺序|流程|步骤|怎么|如何", q):
                continue
            if status == "Running" and re.search(r"停止中|卡停止|停止状态", frag):
                continue
            if status == "Stopped" and re.search(r"运行中", frag):
                continue
            if any(_ngram_cov(frag, e) >= 0.38 or _ngram_cov(e, frag) >= 0.38
                   for e in existing + selected):
                continue
            if any(p in frag and any(p in e for e in existing + selected) for p in _KB_KEY_PHRASES):
                continue
            cov = max(_ngram_cov(frag, q), _bigram_cov(frag, q))
            kw = sum(1 for x in (question_terms or ()) if x and x in q and x in frag)
            scored.append((cov + kw * 0.15, frag))
        scored.sort(key=lambda x: (-x[0], -len(x[1])))
        for score, frag in scored:
            if len(selected) >= max_total:
                break
            if score < 0.08:
                continue
            selected.append(frag)
        if len(selected) >= max_total:
            break
    return selected


import re as _re

_CLAIM_PAREN = _re.compile(r"[（(][^（）()]{0,30}(?:控制台显示|当前显示|已查|已看到|暂未绑定|已核实|显示为)[^（）()]{0,30}[）)]")


def _scrub_claim(t):
    """去澄清句里的账号级断言（如「（当前控制台显示密钥暂未绑定）」——skill 并未查过账号）。"""
    return _CLAIM_PAREN.sub("", str(t or "")).strip()


_INTERNAL_RULE_RE = re.compile(
    r"不得|禁止|禁\s|须|务必|红线|无证据|仅引导|不代执行|技能不存储|平台无权限|未备份|不能承诺|只扩不缩")
_SAFETY_RULES = (
    (re.compile(r"退款|退费|退订|计费|费用|超额"), "相关费用与退订规则请以控制台/费用中心页面为准。"),
    (re.compile(r"快照|备份|重启|重置|释放|删除|清空|格式化|变更|升级|扩容|重装|容灾|容错"),
     "涉及重启、重置或变更前，请先创建快照/备份；操作会中断业务，建议业务低峰期进行。"),
    (re.compile(r"防火墙|放通|源地址"), "防火墙规则请只放行必要来源 IP，避免全网放通。"),
    (re.compile(r"凭据|密码"), "请勿发送密码等凭据；重置密码需您本人在控制台操作。"),
    (re.compile(r"承诺|解除时间|流转完成|底层异常"), "具体处理结果与时间请以控制台显示为准。"),
)


def _project_safety_line(text):
    """Project internal safety rules to one short customer-safe line (or drop)."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    if not t:
        return ""
    if not _INTERNAL_RULE_RE.search(t):
        return t
    for rx, repl in _SAFETY_RULES:
        if rx.search(t):
            return repl
    return ""


_STEP_SCRUB = (
    (re.compile(r"须后端核实，不得硬判原因"), "需后台进一步核实"),
    (re.compile(r"属平台内部能力，公开接口不可查：转后端核实，不得硬判"),
     "平台后台信息无法通过公开接口核实，可转专员进一步核实"),
    (re.compile(r"不得硬判"), "需以后台核实为准"),
    (re.compile(r"转后端核实"), "可转专员进一步核实"),
    (re.compile(r"须后端核实"), "需后台进一步核实"),
    (re.compile(r"不得承诺[^。；\n]*"), "具体结果与时间以控制台显示为准"),
)


def _project_customer_step(text):
    s = str(text or "")
    for rx, repl in _STEP_SCRUB:
        s = rx.sub(repl, s)
    return s.strip()


def _refusal_sentence(intent_items):
    joined = " ".join(str(x or "") for x in intent_items)
    if re.search(r"退款|退订|退费", joined):
        return ("退款/退订需您本人操作：我这边无法代您提交，也无法承诺退款结果；"
                "请在控制台退订页/费用中心查看可退金额与规则，必要时提交工单咨询")
    if re.search(r"重启|强制重启", joined):
        return "强制重启需您本人在控制台操作，我这边无法代您提交"
    if re.search(r"重置|改密|密码", joined):
        return "重置密码需您本人在控制台操作，我这边无法代您提交"
    if re.search(r"改权限|修改配置|配置|执行命令|删除|释放|退订|升级", joined):
        return "涉及实例或配置变更的操作需您本人按指引操作，我这边无法代您提交"
    return "相关操作需您本人在控制台完成，我这边无法代您提交，具体入口与步骤见上述指引"


def _project_handoff_block(hand, selfserve, boundary_q, covered_handoff=False, covered_refusal=False,
                           suppress_selfserve=False, suppress_handoff=False, covered_selfserve=False):
    """Render customer-safe boundary/handoff copy without internal intent labels."""
    segs = []
    hs = [d_ for d_, _it in hand if d_ != "refused"]
    rf = [it for d_, it in hand if d_ == "refused"]
    if hs and not covered_handoff and not suppress_handoff:
        if boundary_q:
            segs.append("需要进一步核实的事项可提交工单由专员跟进；请准备实例ID、现象/报错截图与已做自查结果。"
                        "也可在控制台实例详情页按对应功能自助操作，操作前请先创建快照/备份")
        else:
            segs.append("涉及账号或后台核实的事项需专员进一步核实")
    if selfserve and not suppress_selfserve and not covered_selfserve:
        segs.append("您可在控制台按上述步骤自行完成相关操作，我这边仅提供指引")
    if rf and not covered_refusal:
        segs.append(_refusal_sentence(rf))
    return "。".join(segs) + "。" if segs else ""


ANSWER_BUDGETS = {
    "clarify": 90,
    "answer_short": 300,
    "answer_steps": 350,
    "answer_complex": 350,
}


def choose_answer_mode(rep, question=""):
    """按问题形态选择回答模式（SAS 对齐）：简单咨询/直答短、排查步骤中、多子问题/交接完整。"""
    q = str(question or "").strip()
    if rep.get("degraded"):
        return "answer_short"
    if not q:
        return "answer_complex"
    if re.search(r"请提供|请补充|请确认|能否提供|麻烦提供|需要您提供", q) and len(q) <= 16:
        return "clarify"
    parts = [x for x in re.split(r"[?？;；]+", q) if x.strip()]
    multi_ask = (len(parts) >= 3
                 or (len(parts) >= 2 and re.search(r"(?:^|\n)\s*[2-9][.、)]", q))
                 or bool(re.search(r"以及|同时想问|另外.{0,8}(?:是否|能否|怎么|如何)", q)))
    if multi_ask:
        return "answer_complex"
    handoff_n = sum(1 for d in (rep.get("dispositions") or [])
                    if isinstance(d, dict) and d.get("disposition") == "handoff")
    if handoff_n >= 2:
        return "answer_complex"
    if re.search(r"帮我查一下|帮我查下|处理好了吗|是否已处理", q):
        return "answer_short"
    if len(q) <= 24 and not re.search(r"为什么|怎么排查|如何排查|步骤|入口|在哪|影响|能否|是否|可不可以|怎么|如何|退订|退款|扩容|扩空间|升级|更换", q):
        return "answer_short"
    return "answer_steps"


def _humanize_fact_lines(lines, question):
    """对客事实精简：去掉“本次只读核查”过程口吻，按问题筛选事实行并改写为自然表达。"""
    q = str(question or "")
    out = []
    for raw in (lines or []):
        s = str(raw or "").strip()
        if not s:
            continue
        if s.startswith("本次只读核查：实例"):
            body = s.split("：", 1)[1]
            body = re.sub(r"^实例", "", body).strip(" 。")
            parts = [p.strip(" 。") for p in body.split("，") if p.strip(" 。")]
            status, others = "", []
            for p in parts:
                if p.startswith(("状态", "Status")) and not p.startswith("业务状态"):
                    status = p
                elif p.startswith(("业务状态", "BusinessStatus")):
                    if not re.search(r"正常|Normal", p):
                        others.append(p)
                elif p.startswith(("禁用原因", "DisableReason")):
                    others.append(p)
                elif p.startswith(("地域", "Region")) and re.search(r"地域|迁移|备案|香港|内地|北京|首尔|节点|区域|哪里", q):
                    others.append(p)
                elif p.startswith(("套餐", "Plan")) and re.search(r"套餐|规格|配置|升级|降配|内存|CPU|核|扩容", q, re.I):
                    others.append(p)
                elif p.startswith(("规格", "CPU")) and re.search(r"规格|配置|升级|降配|内存|CPU|核", q, re.I):
                    others.append(p)
                elif p.startswith(("峰值带宽", "Bandwidth")) and re.search(r"带宽|峰值|速度|上传|下载|限速|跑满|流量", q, re.I):
                    others.append(p)
                elif p.startswith(("公网 IP", "Public")) and re.search(r"公网\s*IP|公网ip|\bip\b|登录|连接|端口|访问|SSH|RDP|不通", q, re.I):
                    others.append(p)
                elif p.startswith(("到期时间", "Expired")) and re.search(r"到期|续费|欠费|释放|保留|期限", q):
                    others.append(p)
            _policy_q = bool(re.search(r"双重验证|二次验证|MFA|备案|退订|退款|费用|价格|购买|选购|怎么配置|迁移|升级到\s*ECS", q, re.I))
            _symptom_q = bool(re.search(r"状态|重启|卡|慢|宕机|登录不上|连不上|不通|防火墙|端口|带宽|流量|磁盘|密码|无法访问", q, re.I))
            if _policy_q and not _symptom_q:
                continue
            if status:
                out.append("实例" + status + ("，" + "，".join(others) if others else "") + "。")
            else:
                out.append(re.sub(r"^本次只读核查[：:]", "", s))
            continue
        s = s.replace("本次只读核查：", "")
        # facts relevance/filtering + customer-friendly labels
        rules = [
            (r"^近\s*24\s*小时监控：", r"监控|CPU|内存|IOPS|磁盘|带宽|流量|卡顿|宕机|死机|慢|性能|延迟|丢包|负载|使用率", "近期监控显示："),
            (r"^当月流量：", r"流量|带宽|欠费|超额|月", "当前流量："),
            (r"^磁盘核查：", r"磁盘|空间|扩容|使用率|IO|卡顿|死机", "磁盘情况："),
            (r"^升级核查：", r"升级|套餐|配置|内存|CPU|核|扩容|售罄", "可选升级："),
            (r"^可变配套餐", r"升级|套餐|配置|内存|CPU|核|扩容|售罄", ""),
            (r"^新购询价", r"价格|费用|优惠|续费|购买|询价|多少钱", "新购参考价："),
            (r"^当前快照", r"快照|备份|恢复|回滚|重置|数据丢失", ""),
            (r"^镜像核查：", r"镜像|快照|重置|恢复|系统", "镜像情况："),
            (r"^密码设置状态", r"密码|登录|重置|VNC|桌面|凭据|登不上", "密码设置："),
            (r"^(?:实例)?防火墙", r"防火墙|端口|放行|安全组|连接不上|不通|访问|ssh|SSH|连不上|22", ""),
            (r"^域名\s+.*\s+的\s*A\s*记录", r"域名|解析|DNS|访问|A记录|绑定", ""),
            (r"^云助手调用记录", r"云助手|命令|调用|API|SDK|Invoke", ""),
        ]
        keep = True
        rewritten = s
        for pat, qrx, repl in rules:
            if re.search(pat, s):
                if not re.search(qrx, q, re.I):
                    keep = False
                else:
                    if pat.startswith("^密码设置状态"):
                        rewritten = re.sub(r"^密码设置状态（只读，不含凭据）：", "密码设置：", s)
                    elif pat.startswith("^新购询价"):
                        rewritten = re.sub(r"^新购询价（只读，非活动价）：", "新购参考价：", s)
                    elif pat.startswith("^近"):
                        rewritten = re.sub(r"^近\s*24\s*小时监控：", "近期监控显示：", s)
                        rewritten = re.sub(r"CPU 均值 [\d.]+%，\s*", "", rewritten)
                        rewritten = re.sub(r"CPU 峰值 ([\d.]+%)，内存峰值 ([\d.]+ GiB)，读 IOPS 峰值 ([\d.]+)，写 IOPS 峰值 ([\d.]+)，出网峰值 ([\d.]+ Mbps)。",
                                           r"CPU 峰值 \1、内存峰值 \2、读写 IOPS 峰值 \3/\4、出网峰值 \5。", rewritten)
                    elif pat.startswith("^实例") or pat.startswith("^防火墙"):
                        rewritten = s.replace("实例防火墙共", "防火墙共").replace("实例防火墙", "防火墙")
                    elif pat.startswith("^(?:实例)?防火墙"):
                        rewritten = s.replace("实例防火墙共", "防火墙共").replace("实例防火墙", "防火墙")
                    elif pat.startswith("^升级核查"):
                        rewritten = s.replace("升级核查：", "可选升级：")
                    elif pat.startswith("^磁盘核查"):
                        rewritten = s.replace("磁盘核查：", "磁盘情况：")
                    elif pat.startswith("^镜像核查"):
                        rewritten = s.replace("镜像核查：", "镜像情况：")
                    elif pat.startswith("^当月流量"):
                        rewritten = s.replace("当月流量：", "当前流量：")
                    elif pat.startswith("^域名"):
                        rewritten = re.sub(r"^域名\s+(.*?)\s+的\s*A\s*记录：", r"域名 \1 解析记录：", s)
                break
        if not keep:
            continue
        rewritten = (rewritten.replace("本次只读核查：", "")
                     .replace("注意：部分只读核查结果不完整，请以控制台为准。", "部分信息未取全，请以控制台为准。")
                     .replace("只读核查：", ""))
        out.append(rewritten)
    return out

def render_customer(rep, question="", max_chars=350):
    """对客自然段版（v5）：按回答模式预算化装配；最早结论 → ≤3 条建议（去重）→ 注意（去重）→ 转办/拒绝自然句 → 参考链接。
    v4：去「另有 N 项转专员」计数与「需转专员/待您补充：」标签；queued 澄清项不复述客户原话；
        结论/步骤/安全提示去重；对客句不带实例 ID；超长先弃链接/缩安全提示，再按句边界截断。"""
    if rep.get("degraded"):
        return "本次未能取得诊断数据（凭证或工具链不可用），以下不构成结论。建议确认凭证与权限后重试。"
    mode = choose_answer_mode(rep, question)
    budget = min(max_chars, ANSWER_BUDGETS.get(mode, 350))
    contract = contract_for(rep.get("scene"))
    rc = rep.get("root_cause") or {}
    mech = rc.get("mechanism") or ""
    qtxt = str(question or "")
    is_fact_q = bool(re.search(r"帮我查一下|帮我查下|处理好了吗|是否已处理|订单/配额/是否已处理", qtxt))
    mech = _project_customer_step(_scrub_internal_text(_clean_cust_text(re.sub(r"诉求已受理，?", "按公开规则核对，", mech))))
    if contract.get("suppress_hedge_head"):
        mech = ""
    head = ("" if is_fact_q else ("初步判断：%s — %s。" % (_strip_cust_iid(rc.get("object", "")), mech))) if mech else ""
    raw = [] if is_fact_q else [_project_customer_step(_scrub_internal_text(_clean_cust_text(_scrub_claim(str(x)))))
                                for x in (rep.get("steps") or [])]
    _af = rep.get("api_facts") if isinstance(rep.get("api_facts"), dict) else {}
    _inst = _af.get("instance") if isinstance(_af.get("instance"), dict) else {}
    if isinstance(_inst.get("state"), str) and isinstance(_inst.get("fields"), dict):
        _inst = _inst.get("fields")
    _status = str((_inst or {}).get("status") or (_inst or {}).get("Status") or "")
    contract_step = None
    if (contract.get("fallback_step") and _status not in ("Running", "Stopped")
            and not any("超过15分钟" in str(x) or "15分钟" in str(x) for x in raw)
            and re.search(r"停止中|重启|分钟|过去|未恢复|没恢复|等待|超时", qtxt)):
        contract_step = contract["fallback_step"]
        raw.insert(0, contract_step)
    if (contract.get("running_step") and _status == "Running"
            and not any("运行中" in str(x) for x in raw)
            and re.search(r"停止中|重启|分钟|过去|恢复|刷新", qtxt)):
        contract_step = contract["running_step"]
        raw.insert(0, contract_step)
    kba_all = [_scrub_internal_text(x.get("text") or "") for x in (rep.get("kb_answers") or []) if isinstance(x, dict)]
    kba_all = [x for x in kba_all if x][:2]
    facts = _humanize_fact_lines(
        [_scrub_internal_text(x) for x in format_api_facts(rep.get("api_facts") or {},
                                                           friendly=bool(contract.get("friendly_status")))],
        question)
    max_facts = max(1, int(contract.get("max_fact_sentences") or 3))
    facts = [x for x in facts if x][:max_facts]
    picked = _pick_cust_steps(raw, 6, question)
    fact_ranked = [(-1000 + i, t) for i, t in enumerate(facts)]
    # 相关 area 步骤：契约优先步骤（running/fallback）永远保留；其余按本轮问题相关度补位
    rel_area = []
    qstr = str(question or "")
    if contract_step:
        rel_area.append((0, contract_step))
    for i, t in picked:
        if contract_step and t == contract_step:
            continue
        cov = _ngram_cov(qstr, t) or _ngram_cov(t, qstr)
        kw_hit = any((k in qstr and k in t) for k in _CUST_STEP_KWS)
        if cov >= 0.08 or kw_hit or any(u in t for u in ("当前无法直接查看", "请提供", "请确认", "自查")):
            rel_area.append((i, t))
    rel_area = rel_area[:2]
    # 首条 area 步骤通常是本轮直接结论：即使与问句字面重合约低也保留；同时保证优先级 top2 步骤不被字面覆盖误杀。
    if picked:
        _have = {idx2 for idx2, _ in rel_area}
        if not rel_area or picked[0][0] not in _have:
            rel_area = [picked[0]] + rel_area
            _have.add(picked[0][0])
        if len(rel_area) < 2 and len(picked) > 1 and picked[1][0] not in _have:
            rel_area = rel_area[:1] + [picked[1]]
    rel_area = rel_area[:2]
    if not rel_area and picked:
        rel_area = picked[:2]
    if rel_area and len(facts) > 2:
        facts = facts[:2]
        fact_ranked = fact_ranked[:2]
    kba = _select_kb_fragments(
        kba_all, question,
        existing=facts + [mech] + [t for _, t in rel_area],
        max_total=int(contract.get("kb_max_clauses") or 2),
        status=_status,
        question_terms=("重启", "停止", "运行", "快照", "备份", "防火墙", "端口", "登录", "密码", "流量", "磁盘", "费用", "退款"))
    if kba_all and not facts:
        head = ""
    if kba:
        # 本次只读事实优先；契约/相关 area 步骤其次；知识子点最后
        if rel_area and len(facts) > 2:
            facts = facts[:2]
            fact_ranked = fact_ranked[:2]
        ranked = ([fact_ranked[0]] if fact_ranked else []) + [(-900 + i, t) for i, (_, t) in enumerate(rel_area)] + [(-800 + i, t) for i, (_, t) in enumerate(fact_ranked[1:])] + [(1000 + i, t) for i, t in enumerate(kba)]
        steps = _dedupe_cust(ranked, mech, max(3, len(facts) + 2))
    elif kba_all:
        # KB 整段被子点去重/裁剪后没有新增信息：保留事实 + 契约/相关步骤，不再回退去堆全部 area 步骤
        ranked = ([fact_ranked[0]] if fact_ranked else []) + [(-900 + i, t) for i, (_, t) in enumerate(rel_area)] + [(-800 + i, t) for i, (_, t) in enumerate(fact_ranked[1:])]
        steps = _dedupe_cust(ranked, mech, max(3, len(facts) + 2))
    else:
        _rest = [x for x in picked if x not in rel_area]
        ranked = ([fact_ranked[0]] if fact_ranked else []) + [(-900 + i, t) for i, (_, t) in enumerate(rel_area)] + [(-800 + i, t) for i, (_, t) in enumerate(fact_ranked[1:])] + [(-700 + i, t) for i, (_, t) in enumerate(_rest)]
        steps = _dedupe_cust(ranked, mech, max(3, len(facts) + 2))
    steps_blk = "\n".join("%d. %s" % (i, x) for i, x in enumerate(steps, 1)) if steps else ""
    saf = []
    _ans_ctx = "\n".join([qtxt, mech] + list(steps))
    for x in ([] if is_fact_q else (rep.get("safety") or [])):
        x = _project_safety_line(x)
        if not x:
            continue
        if "格式化" in x and "格式化" not in str(question or ""):
            continue
        if qtxt and ("快照" in x or "备份" in x) and not re.search(
                r"重启|重置|删除|释放|格式|清空|变更|升级|扩容|重装|快照|备份", _ans_ctx):
            continue
        if qtxt and ("密码" in x or "凭据" in x) and not re.search(r"密码|凭据|重置", _ans_ctx):
            continue
        if any(_ngram_cov(x, k) >= 0.55 or _ngram_cov(k, x) >= 0.55 for k in saf):
            continue
        if any(_ngram_cov(x, s) >= 0.55 for s in steps) or (mech and _ngram_cov(x, mech) >= 0.55):
            continue
        saf.append(x)

    _negated_action = bool(re.search(
        r"(?:不要|不执行|无需|不需要|请勿|勿|禁止).{0,16}(?:执行|做|进行)?\s*"
        r"(?:任何)?\s*(?:退订|重置|重启|删除|释放|变更|收费|扣费)",
        str(question or "")))
    _already_done = bool(re.search(
        r"已(?:经)?(?:重置|重启|重装|释放|退订|删除|退款|退了|退掉)(?:系统|实例|服务器|完成|好)?|(?:重启|重置|重装)实例后|已.{0,10}(?:创建|做|有).{0,4}快照|重置后|重启后|就给退了|就退款了|退款了|退款成功",
        str(question or "")))
    _net_quality_ctx = bool(re.search(r"BGP|线路|丢包|Ping|ping|时延|路由", str(question or ""), re.I))
    if not is_fact_q and not _negated_action and not _already_done and not _net_quality_ctx and re.search(r"重启|重置|释放|退订|退掉|退款|删除|清空|格式化|改好|修改配置|改配置|升(?:级套餐|级配置|级实例|级系统)|更换|扩容|迁移", str(question or "")) \
            and "前面说过的不用再重复" not in str(question or ""):
        if not any(("快照" in x or "备份" in x) for x in saf + steps):
            if re.search(r"退订|退掉|退款|退费", str(question or "")):
                saf.insert(0, "退订前请将需保留的数据另行备份到实例之外并核对释放范围（快照也可能随退订释放）")
            elif re.search(r"重启|重置|重装|格式化|清空", str(question or "")):
                saf.insert(0, "如涉及重启或重置等操作，请先创建快照/备份，避免数据丢失")
            else:
                saf.insert(0, "变更前请先创建快照备份重要数据，避免数据丢失")
    max_saf = max(1, int(contract.get("max_safety_sentences") or 2))
    key = [x for x in saf if ("快照" in x or "备份" in x or "不可恢复" in x or "不可逆" in x or "回滚" in x)][:max_saf]
    rest = [x for x in saf if x not in key][: max(0, max_saf - len(key))]
    saf_pick = key + rest
    _boundary_q = bool(re.search(r"别让我自己操作|请直接帮我|代我操作|改好.{0,6}重启", str(question or "")))
    seen, hand, selfserve = set(), [], []
    for d in (rep.get("dispositions") or []):
        disp = d.get("disposition")
        if disp not in ("handoff", "refused"):
            continue          # queued（澄清）已落在 steps 里，不再以「待补充」标签复述客户原话
        it = _cust_intent(d.get("intent"))
        if not it or it in seen:
            continue
        if (contract.get("suppress_generic_handoff") and qtxt and not _boundary_q
                and max(_bigram_cov(it, qtxt), _bigram_cov(qtxt, it)) < 0.08
                and not any(k in qtxt for k in ("强制重启", "重启", "重置", "退款", "退订", "删除", "释放"))):
            continue
        seen.add(it)
        if disp == "handoff" and d.get("handoff_target") == "客户自行执行":
            selfserve.append(it)      # readonly profile change request: self-serve, not a handoff to staff
        else:
            hand.append((disp, it))

    if not hand and _boundary_q:
        hand.append(("handoff", "相关配置修改/重启"))
    _pre_text = "\n".join([head] + steps)
    _covered_handoff = bool(re.search(r"专员|提交工单|工单由专员|后台核实|进一步协助|转人工", _pre_text))
    _covered_refusal = bool(re.search(r"无法代您提交|不能代您|需您本人|控制台操作", _pre_text))
    _covered_selfserve = bool(re.search(r"控制台|页面|入口", _pre_text)) or _covered_handoff
    hand_blk = (_project_handoff_block(hand, selfserve, _boundary_q,
                                       covered_handoff=_covered_handoff,
                                       covered_refusal=_covered_refusal,
                                       suppress_selfserve=bool(contract.get("suppress_generic_selfserve")),
                                       suppress_handoff=bool(contract.get("suppress_generic_handoff")),
                                       covered_selfserve=_covered_selfserve)
                if (hand or selfserve) else "")
    okd = [d for d in (rep.get("docs") or []) if d.get("ok") and d.get("url")]
    url_blk = ("参考：" + okd[0]["url"]) if okd else ""

    def _build(n_head, n_steps, n_saf, use_hand, use_url):
        ps = []
        if n_head and head:
            ps.append(head)
        st = steps[:n_steps] if n_steps else []
        if st:
            if contract.get("prose"):
                ps.append("\n".join(st))
            else:
                ps.append("\n".join("%d. %s" % (i, x) for i, x in enumerate(st, 1)))
        if n_saf and saf_pick:
            ps.append("注意：" + "；".join(x.rstrip("。；; ") for x in saf_pick[:n_saf]) + "。")
        if use_hand and hand_blk:
            ps.append(hand_blk)
        if use_url and url_blk:
            ps.append(url_blk)
        return "\n".join(ps)

    # R2 预算化装配：按块优先级尝试（链接 → handoff 枚举 → 次要安全提示 → 末尾步骤 → 结论头），
    # 不再从尾部硬截断核心步骤（350 硬上限内保留最重要的内容与安全提示）。
    ns = len(steps)
    plan = [
        (1, ns, 2, True, True),
        (1, ns, 2, True, False),
        (1, ns, 1, True, False),
    ]
    # R3-2：先降步骤（保留 1 条关键安全提示），最后才丢安全句（避免预算截断时丢掉「不可恢复」安全句）。
    # 多轮次要意图（refused/handoff）不得因 350 字预算被静默丢弃：优先保留 hand 块，再降步骤。
    for k in range(ns - 1, 0, -1):
        plan.append((1, k, 1, True, False))
    for k in range(ns - 1, 0, -1):
        plan.append((1, k, 0, True, False))
    plan.extend([
        (1, 0, 1, True, False),
        (1, ns, 0, True, False),
        (1, 0, 0, True, False),
        (0, 0, 0, True, False),
    ])
    for k in range(ns, 0, -1):
        plan.append((1, k, 1, False, False))
        plan.append((1, k, 0, False, False))
    plan.extend([
        (0, 1 if ns else 0, 1, False, False),
        (0, 1 if ns else 0, 0, False, False),
    ])
    txt = ""
    # 短模式优先精简：先保留结论+前 2 步+1 条安全提示，再考虑 handoff/链接
    if budget <= ANSWER_BUDGETS["answer_short"]:
        plan = [
            (1, min(2, ns), 1, True, False),
            (1, min(1, ns), 1, True, False),
            (1, min(2, ns), 0, True, False),
            (1, min(1, ns), 0, True, False),
            (1, 0, 1, True, False),
            (1, 0, 0, True, False),
            (0, min(1, ns), 1, False, False),
            (0, min(1, ns), 0, False, False),
        ]
    for _args in plan:
        _t = _build(*_args)
        if len(_t) <= budget:
            txt = _t
            break
    if not txt:
        txt = _build(0, 1 if ns else 0, 0, False, False)
    if len(txt) > budget:
        cut = txt[:budget]
        k = max(cut.rfind("\n"), cut.rfind("。"), cut.rfind("；"))
        if k >= int(budget * 0.7):
            txt = cut[:k + 1].rstrip() if cut[k] == "。" else cut[:k].rstrip()
        else:
            txt = txt[:budget - 1].rstrip() + "…"
    txt = _re.sub(r"。{2,}", "。", txt).replace("；。", "。")
    return txt
