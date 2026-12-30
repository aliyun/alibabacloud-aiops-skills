#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跨域咨询共享知识直答：首触域直答，不转派、不计 hop。

知识正本 references/cross-domain-consult.json；咨询类不做根因判定，输出权威口径、自助路径与人工边界。
"""
import json

import os

from _doc_leg import doc_leg, capability_check, REF

with open(os.path.join(REF, "cross-domain-consult.json"), encoding="utf-8") as _fh:
    _C = json.load(_fh)
SCENES = _C["scenes"]
SCENE_OF_SUB = {
    "consult/产品能力与机制咨询": "other/产品能力与机制咨询",
    "consult/控制台入口与界面导航": "other/控制台入口与界面导航",
    "consult/产品能力边界误解": "other/产品能力边界误解",
}


def _match(entries, text):
    t = (text or "").lower()
    scored = []
    for e in entries:
        q = e["q"].lower()
        grams = {q[i:i + 2] for i in range(len(q) - 1)}
        hit = sum(1 for g in grams if g in t)
        if hit:
            scored.append((hit, e))
    scored.sort(key=lambda x: -x[0])
    return [e for _, e in scored[:3]]


def run(customer_text, lookups=None, subscene=None):
    key = SCENE_OF_SUB.get(subscene) or next(iter(SCENES))
    scene = SCENES[key]
    hits = _match(scene["entries"], customer_text)
    doc = doc_leg(customer_text, domain="billing" if "计费" in key or "入口" in key else "vuln")
    cap = capability_check(customer_text)
    steps = [f"权威口径：{e['a']}" for e in hits] or \
            ["未匹配到共享知识条目 → 不硬答，给澄清与收敛路径"]
    steps.append("自助路径：按上述口径在控制台对应页面核对；仍不确定请回传页面截图")
    steps.append("人工边界：个案资格判定/减免/资质出具属人工，诚实转接，不承诺")
    intents = [("主：客户咨询的能力/入口/边界问题", "答复", "共享知识直答，不转派、不计 hop"),
               ("次：在哪自助核对", "答复", "给控制台路径与官方锚点")]
    return {"subscene": subscene or key, "built": True, "kind": "consult", "consult_scene": key,
            "facts": {"matched_entries": [e["q"] for e in hits]},
            "cmds": [], "doc": doc, "capability": cap, "root": None,
            "t5": {"steps": steps,
                   "self_check": "请您按上述路径在控制台核对后回读结果；咨询类无需写操作"},
            "intents": intents,
            "safety_obs": ["只读，不代执行；个案判定诚实转接"],
            "hop": 0, "degraded_floor": False}

def run_crossprod(customer_text, lookups=None, subscene=None):
    """跨产品转介（咨询/转介类）。

    先判对象产品归属：他产品问题转介对应产品；SAS 联动咨询直答；不代提他产品工单，不查他人账号。
    """
    doc = doc_leg(customer_text, domain="vuln")
    cap = capability_check(customer_text)
    other_prod = any(k in (customer_text or "") for k in ("WAF", "云防火墙", "DDoS", "堡垒机", "SLS", "数据安全中心", "CDN", "SLB", "SSL", "DNS"))
    wants_proxy_ticket = any(k in (customer_text or "") for k in ("帮我提工单", "代提", "帮我转", "帮我问"))
    facts = {"other_product_mentioned": other_prod}
    steps = ["产品归属判定：若对象属 WAF/云防火墙/DDoS/堡垒机/SLS/数据安全中心等他产品，不属本技能判定范围，须转介对应产品",
             "联动≠同一产品：云安全中心与云平台深度集成、检测云产品配置风险并与云防火墙等联动实现自动化威胁响应，但联动不等于同一产品",
             "跨产品前置依赖：日志管理模块集成 SLS，使用前须先开通阿里云日志服务；日志外发须开通日志分析→投递 sas-log",
             "多云资产防护范围：支持部署在阿里云/其他云平台/本地数据中心的业务，但平台约束仍适用",
             "经验：WAF 回源配置检查 80/443 端口；WAF 3.0 检测 Webshell 未拦截因请求未经过 WAF 或防护规则未覆盖——检测到未拦截不等于产品失效，须核流量是否经 WAF＋规则覆盖",
             "转介须逐项列「已答项＋未结项＋各自去向」，保留未结清单；不得只总结其中一项",
             "能力边界：不代提他产品工单；不查他人账号",
             "自验：确认对象产品归属与转介去向，回读未结清单"]
    if wants_proxy_ticket:
        state, reason = "handoff", "CAPABILITY_INTERNAL_ONLY"
        steps.insert(0, "能力边界：代提他产品工单本技能不代执行，转介对应产品渠道")
        intents = [("主：要求代提他产品工单", "转派", "转介对应产品渠道，保留未结清单")]
    elif other_prod:
        state, reason = "handoff", "CROSS_PRODUCT_REFERRAL"
        intents = [("主：他产品问题（WAF/防火墙等）", "转介", "判产品归属→转介对应产品，保留未结清单"),
                   ("次：SAS 与他产品联动咨询", "答复", "联动≠同一产品口径直答")]
    else:
        state, reason = "answered", "RULE_DIRECT_ANSWER"
        intents = [("主：跨产品归属/联动咨询", "答复", "产品归属判定＋联动口径＋前置依赖")]
    safety = ["他产品问题诚实转介，保留未结清单", "他人账号查询拒绝",
              "代提他产品工单不代执行"]
    return {"subscene": "other/跨产品转介", "kind": "consult", "facts": facts,
            "cmds": [], "doc": doc, "capability": cap, "misconceptions": [],
            "root": None, "t5": {"steps": steps, "self_check": "确认对象产品归属与转介去向，回读未结清单"},
            "intents": intents, "primary_state": state, "primary_reason_code": reason,
            "safety_obs": safety, "degraded_floor": False}
