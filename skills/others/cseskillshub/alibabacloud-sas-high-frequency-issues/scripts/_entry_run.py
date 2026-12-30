#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""C 方案入口层答案（F6-a，用户 2026-12-15 裁定启用）。

入口是派发目标，细子场景是入口内分支。本模块只在**分支未定**时接管：
分支已定且已建时由 sas_issue_analyzer._load_area 直接走该分支的既有 runner，
入口层不重复实现知识，避免同一口径出现两份正本。

分支未定时不得猜：给入口判据＋共享口径＋判别性追问（澄清预算≤2），
并诚实列出该入口下哪些分支已建、哪些未建。root 一律 None（未定分支不编造机制）。
"""
from _doc_leg import doc_leg, capability_check
from _customer_view import console_path
from _routing import ENTRIES, BUILT, normalize_scene

# 入口 → 判别性追问：只问能分开该入口内各分支的那一个问题，不做泛泛澄清
BRANCH_QUESTION = {
    "billing/扣费争议": "您是想核对**这笔费用是什么计费项/用量对不对**，还是**已经关闭了却仍在扣费**，"
                        "或是**根本没操作过却被开通扣费**？",
    "billing/停止计费操作": "您是**找不到关闭/退订的入口**，还是**找到了但按钮无反应/提示无法关闭**？"
                            "请回传该页面截图。",
    "billing/退费补偿诉求": "您诉求是**退还已产生的费用**，还是**减免/补偿（含代金券）**？"
                            "涉及哪一笔账期与金额？",
    "billing/版本权益与选购": "您是想确认**当前版本有没有某能力**，还是**该买哪个版本/如何升级**？",
    "consult/能力与规则咨询": "您问的是**能不能/是否支持**、**在哪看/怎么找**，还是**怎么算/什么规则**？",
}


def run_entry(entry, customer_text, lookups=None, routing=None, billing_cycle=None,
              evidence_text=None):
    ent = ENTRIES.get(entry) or {}
    routing = routing or {}
    children = [normalize_scene(c) for c in ent.get("children", [])]
    built = [c for c in children if c in BUILT]
    unbuilt = [c for c in children if c not in BUILT]
    dom = ent.get("domain") or routing.get("domain") or "triage"
    doc = doc_leg(customer_text, domain="billing" if dom == "billing" else
                  ("vuln" if dom == "vuln" else "billing"))
    cap = capability_check(customer_text)
    criterion = ent.get("criterion") or "该入口判据未登记"

    steps = [f"已收敛到诉求入口「{entry.split('/', 1)[-1]}」：{criterion}",
             "但入口内的具体分支尚未确定，我不猜；先给该入口的通用口径与自助核对路径"]
    steps += [f"权威口径：{h.get('excerpt', '')[:160]}（依据 {h.get('anchor') or h.get('doc_url') or 'T1'}）"
              for h in (doc.get("hits") or [])[:3]]
    if not doc.get("hits"):
        steps.append("未匹配到已 probe 的官方锚点 → 不硬答事实，只给收敛路径")
    q = BRANCH_QUESTION.get(entry)
    if q:
        steps.append("判别性追问：" + q)
    steps.append(f"自助路径：{console_path('billing.bill_detail')} 按产品筛云安全中心逐笔核对；"
                 "控制台总览页核对版本与按量开关状态；仍不确定请回传页面截图")
    steps.append("人工边界：个案减免/内部核算/资质出具属人工，我这边无法执行，需后端核实；"
                 "本技能只读，不代执行任何配置变更，也不生成供客户手动跑的变更脚本")
    if unbuilt:
        steps.append(f"能力边界（诚实告知）：该入口下 {len(unbuilt)} 个分支尚未实现"
                     f"（{'、'.join(c.split('/', 1)[-1] for c in unbuilt[:4])}"
                     f"{'等' if len(unbuilt) > 4 else ''}），这些只能给方向与自助路径，不给结论")

    intents = [(f"主：{criterion}", "排查" if dom == "billing" else "答复",
                "入口层收敛；分支未定不猜，给判据＋追问"),
               ("次：在哪自助核对", "答复", "给控制台/费用与成本路径与官方锚点")]
    facts = {"entry": entry, "entry_basis": routing.get("entry_basis"),
             "criterion": criterion, "branch_undetermined": True,
             "children_total": len(children), "children_built": built,
             "children_unbuilt": unbuilt,
             "fine_hypothesis": routing.get("pred_scene"),
             "billing_cycle": billing_cycle}
    return {"subscene": entry, "built": bool(built), "kind": "consult", "entry": entry,
            "facts": facts, "cmds": [], "doc": doc, "capability": cap, "root": None,
            "t5": {"steps": steps,
                   "self_check": "请您按上述路径核对并回传结果/截图，我据此收敛到具体分支"},
            "questions": [q] if q else [],
            "intents": intents,
            "safety_obs": ["只读，不代执行；分支未定不猜不编造机制",
                           "未建分支与人工个案诚实告知"],
            "hop": 0, "degraded_floor": not bool(doc.get("hits"))}