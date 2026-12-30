#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""知识外置层（②）：references/knowledge.jsonl（旧 37 条）+ references/kb_docs.jsonl（官方文档问答 KD-*）。

运行时**本地确定性**检索（不联网）：
  * 新 kb_docs（官方文档问答）：问句切分 → 变体覆盖 cov（去停用词 bigram）+ 关键词 kw → out["kb_answers"]
    由 render_customer 独立成段（"针对您的问题"），不再跟 area steps 抢 3 个位置。
  * 旧 knowledge.jsonl：保持原语义（scene 门槛 + 任一 kw 命中）→ 追加进 out["steps"]（与旧版一致）。
"""
import json, math, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
REF = os.path.join(os.path.dirname(HERE), "references")
_K = None

_STOP = ("轻量应用服务器", "轻量服务器", "云服务器", "阿里云", "服务器", "轻量",
         "我的", "请问", "怎么", "如何", "可以", "是否", "能不能", "一下", "这个", "那个", "为什么")

THRESH = 5.0
_IDF = None


def _norm(t, stop=True):
    s = re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]+", "", str(t or "").lower())
    if stop:
        for w in _STOP:
            s = s.replace(w, "")
    return s


def _bigrams(t):
    s = _norm(t)
    return {s[i:i + 2] for i in range(len(s) - 1)}


def load():
    global _K
    if _K is None:
        rows = []
        for fn in ("knowledge.jsonl", "kb_docs.jsonl", "kb_docs_official.jsonl"):
            p = os.path.join(REF, fn)
            if not os.path.exists(p):
                continue
            src = "kb_docs" if fn.startswith("kb_docs") else fn.split(".")[0]
            for l in open(p, encoding="utf-8"):
                if l.strip():
                    r = json.loads(l)
                    r.setdefault("_src", src)
                    rows.append(r)
        _K = rows
    return _K


_SPLIT_RE = re.compile(r"[?？\n]+|(?<=[。!！;；])")


def split_questions(text):
    t = str(text or "").strip()
    if not t:
        return []
    parts = [p.strip(" ，,。.;；") for p in _SPLIT_RE.split(t)]
    out = []
    for p in parts:
        if not p:
            continue
        if out and len(_norm(p, stop=False)) < 4:
            out[-1] = out[-1] + " " + p
        else:
            out.append(p)
    return out or [t]


_DANGER_TXT = ("删除", "卸载", "清空", "释放", "销毁", "格式化", "ufw enable", "ufw disable", "iptables -F")
_DANGER_Q = ("删", "卸载", "清空", "释放", "销毁", "格式化", "重装", "重置")
_NEG_CONSTRAINT_RE = re.compile(
    r"^(?:本次|这里|此轮|本单)?\s*(?:只|仅)?(?:咨询|排查|了解|询问|确认|讨论).{0,24}"
    r"(?:不要|不执行|不涉及|无需|请勿)|^(?:不要|请勿|勿|无需|不需要|不涉及|不执行)")


def _idf():
    """bigram 逆文档频率（按 kb_docs 条目统计）——常见词（如「实例/公网/控制台」）降权。"""
    global _IDF
    if _IDF is None:
        df, n = {}, 0
        for e in load():
            if e.get("_src") != "kb_docs":
                continue
            n += 1
            seen_b = set()
            for v in list(e.get("q") or []) + [e.get("text") or ""]:
                for b in _bigrams(v):
                    if b not in seen_b:
                        seen_b.add(b)
                        df[b] = df.get(b, 0) + 1
        _IDF = {b: math.log((n + 1) / (c + 1)) + 1.0 for b, c in df.items()}
    return _IDF


def _wcov(q, v):
    """IDF 加权覆盖度：变体 bigram 被问句覆盖的权重占比（0~1）。"""
    A, B = _bigrams(v), _bigrams(q)
    if not A or not B:
        return 0.0
    if len(A) < 3:
        return 1.0 if A <= B else 0.0
    inter = A & B
    if not inter:
        return 0.0
    t = _idf()
    wa = sum(t.get(b, 1.0) for b in A)
    wi = sum(t.get(b, 1.0) for b in inter)
    return wi / wa if wa else 0.0


_NOTICE_Q_RE = re.compile(r"异常行为|恶意行为|安全风险通知|24\s*小时内|整改|封禁与解封")


def _kb_noise_entry(e, q):
    txt = str(e.get("text") or "")
    qq = str(q or "")
    # Contract/backlog exact query hits are authoritative requirement entries;
    # noise guards still apply to paraphrased runtime questions.
    if str(e.get("id", "")).startswith("KD-REQ-"):
        nq = _norm(qq)
        if nq and any(nq == _norm(v) for v in (e.get("q") or [])):
            return False
    if "封禁类问题在线无法处理" in txt and _NOTICE_Q_RE.search(qq):
        return True
    if ("端口不用22" in txt or "禁密码改密钥" in txt) and re.search(r"/\s*0\b|来源\s*IP|来源IP|防火墙|这样改", qq):
        return True
    if "在轻量应用服务器控制台" in txt and re.search(r"\bECS\b|云服务器\s*ECS", qq, re.I):
        return True
    if "赠品作废清零" in txt and "赠品" not in qq:
        return True
    if ("不支持单独更换公网IP" in txt or "不支持直接更换公网IP" in txt or "不支持更换公网IP" in txt) \
            and re.search(r"超时|打不开|80|8080|443|网页|nginx|curl|路由", qq, re.I):
        return True
    if "不提供性能SLA保证" in txt and re.search(r"BGP|线路|丢包|Ping|学生|同配置", qq, re.I):
        return True
    if "重置仅可选本账号自定义镜像或公共/应用镜像" in txt and re.search(r"别的账号|其他账号|共享", qq):
        return True
    if "仅支持同地域账号间共享" in txt and re.search(r"重置|更换系统|别的账号|其他账号|共享.*镜像", qq):
        return True
    if "轻量应用服务器释放后" in txt and re.search(r"\bECS\b|云服务器\s*ECS|误删|系统盘.*(?:删除|恢复)", qq, re.I):
        return True
    if ("非业务承诺指标" in txt or "非业务承诺" in txt) and re.search(r"峰值|上限|不保证|跑满", qq):
        return True
    if "应用信息可在轻量服务器应用详情页查看" in txt and re.search(r"php|wordpress|镜像", qq, re.I):
        return True
    if ("PHP各分支受影响版本阈值" in txt or "受影响版本阈值" in txt) and re.search(r"php|wordpress|漏洞", qq, re.I):
        return True
    if "账号admin" in txt and re.search(r"php|版本|升级|漏洞", qq, re.I):
        return True
    return False


def _kb_score(e, q, sc):
    """kb_docs 条目打分：IDF 加权变体覆盖度 wcov（变体→问句）+ 关键词命中。
    危险动作守卫：条目在讲「删除/卸载/清空/释放/格式化/开关防火墙」而客户这轮没问相关动作 → 不直答。"""
    ql = q.lower()
    txt = e.get("text") or ""
    if _kb_noise_entry(e, q):
        return None
    if not str(e.get("id") or "").startswith("KD-REQ-"):
        if any(w in txt for w in _DANGER_TXT) and not any(w in q for w in _DANGER_Q):
            return None
    kh = sum(1 for w in (e.get("kw") or []) if w and str(w).lower() in ql)
    wc = 0.0
    for v in (e.get("q") or []):
        c = _wcov(q, v)
        if c > wc:
            wc = c
    if wc < 0.5:
        return None
    s = wc * 10.0 + min(kh, 3) * 1.0
    et = e.get("entry_type")
    is_main = et in ("hub", "qa")
    if sc and e.get("scene") == sc:
        s += 4.0 if is_main else 0.8
    if is_main and wc >= 0.5:
        s += 5.0
    if et == "qa" and wc >= 0.8:
        s += 3.0
    return s


def _primary_question(text):
    """KB 检索只使用客户主诉文本，避免附件 OCR 噪声把无关词条（如宝塔/回收站）拉进对客回复。"""
    t = str(text or "")
    core = re.split(r"[（(]\s*客户附件OCR[：:]", t, maxsplit=1)[0].strip()
    if len(_norm(core, stop=False)) >= 6:
        return core
    return t


def match(scene, question, facts=None, topk=3):
    """kb_docs（官方文档问答）命中：返回 [{id,text,url,score}] 按分数降序 ≤topk。"""
    question = _primary_question(question)
    _full_q = question
    qs = split_questions(question)
    if not qs:
        return []
    sc = (scene or "").split("/")[-1]
    rows = load()
    _ALIAS = {"镜像选择与部署": {"镜像选择与部署", "应用镜像部署", "系统镜像选择"},
              "域名绑定与注册": {"域名绑定与注册", "建站与域名绑定"}}
    allowed_scenes = {sc} | _ALIAS.get(sc, set())
    hub_scenes = {e.get("scene") for e in rows if e.get("_src") == "kb_docs" and e.get("entry_type") in ("hub", "qa")}
    strict_hub = bool(sc and (allowed_scenes & hub_scenes))
    picked, seen = [], set()
    for q in qs:
        if _NEG_CONSTRAINT_RE.search(str(q).strip()):
            continue
        best = None
        for e in rows:
            if e.get("_src") != "kb_docs":
                continue
            if _kb_noise_entry(e, q) or _kb_noise_entry(e, _full_q):
                continue
            if strict_hub and e.get("entry_type") in ("hub", "qa") and e.get("scene") not in allowed_scenes:
                continue
            s = _kb_score(e, q, sc)
            if s is None:
                continue
            if best is None or s > best[0]:
                best = (s, e)
        if best and best[0] >= THRESH:
            e = best[1]
            eid = e.get("id") or e.get("text")
            if eid in seen:
                continue
            seen.add(eid)
            picked.append({"id": e.get("id"), "text": e.get("text"),
                           "url": e.get("url") or "", "score": round(best[0], 2)})
    if not picked and sc:
        # 场景已由路由确定时，回退到该子场景的契约汇总条目（避免合同问法轻微改写时真空）
        best_fb = None
        for e in load():
            if e.get("_src") != "kb_docs" or not str(e.get("id") or "").startswith("KD-REQ-"):
                continue
            if _kb_noise_entry(e, question) or _kb_noise_entry(e, _full_q):
                continue
            if (e.get("scene") or "") != sc:
                continue
            if e.get("entry_type") != "hub":
                continue
            qb = _bigrams(question)
            eb = _bigrams(" ".join((e.get("q") or [])[:3]) + " " + (e.get("text") or ""))
            ov = len(qb & eb)
            if best_fb is None or ov > best_fb[0]:
                best_fb = (ov, e)
        if best_fb and best_fb[0] >= 2:
            e = best_fb[1]
            picked.append({"id": e.get("id"), "text": e.get("text"),
                           "url": e.get("url") or "", "score": 5.0})
    picked.sort(key=lambda x: -x["score"])
    return picked[:topk]


def match_legacy(scene, question, facts=None):
    """旧 knowledge.jsonl：仅用主诉文本匹配；未标场景的通用条目要求至少 3 字关键词，避免单词噪声。"""
    q = _primary_question(question).lower()
    out, seen = [], set()
    for k in load():
        if k.get("_src") != "knowledge":
            continue
        sc = k.get("scene") or "any"
        if sc != "any" and sc not in (scene or "") and sc not in q:
            continue
        kws = [str(w).lower() for w in (k.get("kw") or []) if w]
        hits = [w for w in kws if w in q]
        if kws and not hits:
            continue
        if sc == "any" and not any(len(w) >= 3 for w in hits):
            continue
        t = (k.get("text") or "").strip()
        if t and t not in seen:
            if ("获取目标实例的实例ID" in t or "获取目标实例的实例 ID" in t) and re.search(r"实例\s*id|[0-9a-f]{32}", q, re.I):
                continue
            if ("快照" in t and re.search(r"收费|免费|计费|多少钱|要钱", t, re.I)
                    and not re.search(r"收费|免费|计费|多少钱|要钱|价格", q, re.I)):
                continue
            if ("ss -s" in t or "iftop" in t) and re.search(r"SSH.{0,6}权限|文件访问权限", q, re.I):
                continue
            if ("轻量公网带宽为套餐" in t or "轻量套餐公网带宽是峰值" in t) and re.search(r"Cloudflare|已恢复|现在流畅|1M|200M|单位|峰值|上限|不保证|跑满", q, re.I):
                continue
            if "专属优惠券/关怀补券" in t and not re.search(r"补券|关怀补券|专属优惠", q):
                continue
            if "退订前请先为实例创建快照" in t and re.search(r"已退|退了|退款了|就给退|优惠|券|次数|限制|额度", q):
                continue
            if "轻量应用服务器不提供性能SLA保证" in t and re.search(r"BGP|线路|丢包|Ping|学生|同配置", q, re.I):
                continue
            seen.add(t); out.append(t)
        if len(out) >= 4:
            break
    return out


def apply_to_steps(out, scene, question, facts=None):
    """旧 knowledge → 追加进 steps（原样）；新 kb_docs → out['kb_answers']（独立段）。"""
    if not isinstance(out, dict):
        return out
    out = dict(out)
    steps = list(out.get("steps") or [])
    joined = "\n".join(str(x) for x in steps)
    hits = []
    for t in match_legacy(scene, question, facts):
        if t in joined:
            continue
        steps.append(t); joined += "\n" + t; hits.append(t)
    out["steps"] = steps
    if hits:
        out["kb_steps"] = hits
    kb = match(scene, question, facts)
    if kb:
        out["kb_answers"] = kb
    return out


def selfcheck():
    hs = match("bandwidth/带宽跑满与限速", "轻量服务器能单独加带宽吗\n公网带宽有上限吗")
    assert hs and all(h.get("text") for h in hs), hs
    print("[selfcheck] _knowledge OK")


if __name__ == "__main__":
    selfcheck()
