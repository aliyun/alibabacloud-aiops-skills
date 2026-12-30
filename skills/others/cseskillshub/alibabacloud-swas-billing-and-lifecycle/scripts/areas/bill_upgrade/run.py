#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S8/升降配（43号 B1–B10；W2.6）。F2-A B3；停售判定内部 GAP。"""
import re
from _anchors import cite
from _capabilities import plan_metadata, same_family_modification_plans
from _intents import dispose
from areas._bill_common import locate, internal_gap, money_boundary

SCENE = "billing/升降配"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器升降配", "mechanism": None, "trigger": None, "confidence": "confirmed"}
    api_facts = {}
    me = locate(client, iid, region, findings, unverified, dispositions)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": docs, "unverified": unverified}
    q0 = str(ctx.get("first_question") or "")
    if re.fullmatch(r"\s*轻量(?:应用)?服务器\s*", q0):
        root.update(object="轻量应用服务器升降配咨询", mechanism="客户仅提供产品名称，需先澄清具体升降配需求", trigger="待澄清")
        steps = ["请告诉我您想了解或办理的具体事项（例如调整套餐、扩大内存/CPU 或目标规格），我再按对应规则和入口说明。"]
        dispositions = [dispose({"text": "澄清升降配需求"}, skill_can=True)]
        return {"scene": SCENE, "root_cause": root, "findings": [], "steps": steps, "cmds": [],
                "dispositions": dispositions, "safety": [], "docs": [], "unverified": [],
                "api_facts": {}, "success_claim": ctx.get("success_claim"),
                "customer_evidence": ctx.get("customer_evidence")}
    if re.search(r"售罄|已售罄|没有想要|无库存|没货|库存不足", q0):
        steps.append("升级入口：控制台→轻量应用服务器→实例详情→升级套餐/变更配置；同规格族内选择更高规格的套餐；仅支持升配不支持降配；禁跨规格族/跨云盘类型。")
        steps.insert(0, "目标档位显示已售罄时，当前升级页无法选择该档位；可等待补货、查看同规格族其他可选档位，或提交工单确认库存与替代方案。停售/库存状态需后台核实，不承诺补货时间。")
        steps.insert(1, "如考虑换规格族/更换实例，已购实例不支持直接跨族升级，可先评估数据迁移再新购；升级前先创建快照备份。")
        dispositions.append(dispose({"text": "解释售罄档位与替代路径"}, skill_can=True))
        dispositions.append(dispose({"text": "代客升级或新购"}, skill_can=False,
                                    reason_code="COMMERCIAL_SELF_SERVICE", reason="升级/新购需客户自行操作"))
        root.update(mechanism="目标规格已售罄，升级页不可选；可等待补货/查看同族其他档位或提交工单确认", trigger="升级档位售罄")
        safety.append("升级前先快照；升级会重启实例，可升级规格与库存以控制台升级页为准。")
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "api_facts": api_facts,
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
    if re.search(r"8\s*核|八核|cpu\s*.*\d+\s*核|cpu.*升级|cpu.*8|扩内存|内存.*升|升.*内存|内存.*\d+\s*GB", q0, re.I):
        _km = re.search(r"8\s*核|八核|cpu\s*.*?\b8\b", q0, re.I)
        if _km:
            steps.insert(0, "内存/CPU 不能单独扩容，需通过套餐升级同时提升；请在控制台实例详情→升级套餐页选择含 8 核（及所需内存）的同规格族套餐。若列表中没有 8 核档位，说明当前实例无法通过该入口升到 8 核（跨规格族不支持），可评估迁移/重新购买或提交工单确认。")
        else:
            _mm = re.search(r"(\d+)\s*(?:GB|G|g)\b", q0)
            _tgt = ("目标内存约 " + _mm.group(1) + " GB") if _mm else "目标内存规格"
            steps.insert(0, f"内存不能单独扩容，需通过套餐升级同时提升；请在控制台实例详情→升级套餐页选择满足{_tgt}的可升级套餐（以页面实际展示的可升级套餐为准）。若目标档位未列出或已售罄，可提交工单确认库存/替代方案，或评估重新购买。")
        steps.insert(1, "选中目标套餐后点击“去支付/确认升级”并按页面提示支付差价；操作会重启实例，建议业务低峰期进行，差价以页面显示为准。")
        dispositions.append(dispose({"text": "解释CPU/内存升级路径"}, skill_can=True))
        dispositions.append(dispose({"text": "代客升级套餐"}, skill_can=False,
                                    reason_code="COMMERCIAL_IRREVERSIBLE", reason="计费且不可降配仅引导"))
        root.update(mechanism="内存/CPU 需通过套餐升级同时提升，具体可升级套餐以控制台升级页实际展示为准", trigger="客户升级CPU/内存诉求")
        safety.append("升级前先创建快照备份重要数据。")
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "api_facts": api_facts,
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
    steps.append("升级入口：控制台→轻量应用服务器→实例详情→升级套餐/变更配置；同规格族内选择更高规格的套餐；仅支持升配不支持降配；禁跨规格族/跨云盘类型；升级会重启（官方口径）")
    docs.append(cite("K-UPG-1"))
    pm = client.run("ListInstancePlansModification", {"InstanceId": iid}, region=region)
    if not pm.get("_error"):
        plans = pm.get("Plans") or []
        meta = plan_metadata(client, region)
        cur = me.get("PlanType") or (meta.get(me.get("PlanId")) or {}).get("PlanType")
        same = same_family_modification_plans(plans, me, meta)
        api_facts["plan_upgrade"] = {"candidate_count": len(plans), "same_family_count": len(same)}
        findings.append(f"可变配套餐 {len(plans)} 个，同族({cur}) {len(same)} 个（跨族已剔除）")
        if not same:
            steps.append("同族无可升档位：可能当前套餐已停售或已达族内最高；停售判定属内部，转后端核实")
            internal_gap(steps, dispositions, unverified, "套餐停售与可升配判定")
    else:
        unverified.append("可变配套餐清单（接口失败）")
    steps.append("请提供目标升级规格与报错页面截图（采集步）；差价以控制台升级页为准")
    steps.append("升级涉及系统盘扩容时，升级后仍须 OS 内扩分区文件系统；重置系统支持情况按控制台路径核对")
    docs.append(cite("K-UPG-2"))
    money_boundary(steps, safety)
    dispositions.append(dispose({"text": "代客升级/降配"}, skill_can=False,
                                reason_code="COMMERCIAL_IRREVERSIBLE", reason="计费且不可降配仅引导"))
    dispositions.append(dispose({"text": "解释升降配规则"}, skill_can=True))
    root.update(mechanism="升降配属规则直答＋自助引导域；停售判定内部不可查", trigger="客户升降配诉求")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
