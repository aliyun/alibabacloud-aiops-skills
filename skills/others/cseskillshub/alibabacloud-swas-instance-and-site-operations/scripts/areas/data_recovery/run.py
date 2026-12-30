#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S7/数据丢失与恢复（42号 B1–B10；W2.7；素材 26 单含复用 18，75号）。

归因（误删/释放/覆盖/勒索）→备份核查→有快照恢复引导/无备份不可恢复＋第三方告知。
快照回滚（磁盘回滚接口）高危仅引导；释放后不可恢复（K-EXPIRE-1）；未归类 B8 不实现。
"""
import re
from _anchors import cite
from _intents import dispose
from areas._site_common import locate, guest_probe

SCENE = "disk/数据丢失与恢复"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器数据丢失与恢复", "mechanism": None, "trigger": None, "confidence": "speculative"}
    api_facts = {}
    me = locate(client, iid, region, findings, unverified, dispositions)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": docs, "unverified": unverified}
    q0 = str(ctx.get("first_question") or "")
    if re.search(r"\bECS\b|云服务器\s*ECS|系统盘.*删除|误删", q0, re.I) and re.search(r"\bECS\b|云服务器\s*ECS", q0, re.I):
        root.update(object="ECS 实例数据恢复边界", mechanism="客户数据在 ECS 系统盘，轻量只读核查无法替代 ECS 快照/云盘核实", confidence="confirmed")
        steps = ["您描述的是 ECS 系统盘，不属于轻量恢复范围；请停止对源盘写入，不要覆盖；补齐快照 ID 并核对创建成功、源盘为原系统盘。",
                 "在 ECS 控制台核对快照是否早于误删时间，用误删前快照建独立云盘只读挂载提取；误删后快照不能还原旧文件，可建副本只读扫描，找回 dev.db/uploads 写入另一块盘；若无事前快照，先保全当前盘，再从副本尝试扫描恢复；恢复不保证找回，可提交 ECS 工单。"]
        dispositions = [dispose({"text": "核实 ECS 数据恢复"}, skill_can=False, agent_can=True,
                                reason_code="OUT_OF_DOMAIN", reason="ECS 属其他产品，需转对应产品/专员"),
                        dispose({"text": "解释 ECS 数据恢复边界"}, skill_can=True)]
        safety = ["ECS 恢复操作请在 ECS 控制台确认，不要用轻量快照覆盖现有盘。"]
        return {"scene": SCENE, "root_cause": root, "findings": [], "steps": steps, "cmds": [],
                "dispositions": dispositions, "safety": safety, "docs": [], "unverified": [],
                "api_facts": {}, "success_claim": ctx.get("success_claim"),
                "customer_evidence": ctx.get("customer_evidence")}
    steps.append("请确认数据类型与丢失表现并索要完整截图（采集步）：误删/实例释放/覆盖/勒索加密，归因不同处置不同")
    snaps, smeta = client.run_paged("ListSnapshots", {"InstanceId": iid}, region=region, list_key="Snapshots")
    cimgs = client.run("ListCustomImages", {"RegionId": region}, region=region)
    if smeta.get("complete"):
        usable_snaps = [s for s in snaps if s.get("Status") == "accomplished"]
        api_facts["snapshots"] = {"total": len(snaps), "usable": len(usable_snaps)}
        if not cimgs.get("_error"):
            api_facts["images"] = {"custom_count": len(cimgs.get("CustomImages") or [])}
        findings.append(f"快照 {len(snaps)} 个（只读）；自定义镜像 {len(cimgs.get('CustomImages') or []) if not cimgs.get('_error') else '?'} 个")
        if usable_snaps:
            steps.append("存在可用快照：先核对快照创建时间是否早于误删/覆盖前（快照可用不代表包含误删前文件）；回滚会覆盖当前盘数据，建议先保护/隔离现有盘，再由客户确认是否回滚（磁盘回滚接口 属高危仅引导）")
            dispositions.append(dispose({"text": "快照回滚恢复数据"}, skill_can=False,
                                        reason_code="HIGH_RISK_GUIDE_ONLY", reason="磁盘回滚接口 高危仅引导"))
        else:
            steps.append("无可用快照：数据不可恢复；可告知第三方专业恢复途径，不得承诺可恢复")
            dispositions.append(dispose({"text": "恢复无备份数据"}, skill_can=False,
                                        reason_code="DATA_IRRECOVERABLE", reason="无备份不可恢复"))
    else:
        unverified.append("快照清单（未取全）")
    if me.get("BusinessStatus") == "Expired" or me.get("Status") == "Disabled":
        steps.append("实例已到期/释放：第16天释放后数据与快照镜像一并释放不可恢复（官方口径）")
        docs.append(cite("K-EXPIRE-1"))
    steps.append("勒索/入侵致数据丢失：先隔离处置入侵（转 security 链），再评估恢复；不得盲目回滚覆盖取证")
    guest_probe(steps, cmds, "丢失范围/文件路径/最近操作核查（客户自执行回贴）")
    steps.append("外部致丢操作复核属内部能力，转后端核实（诚实升级）")
    dispositions.append(dispose({"text": "复核外部致丢操作"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_INTERNAL_ONLY", reason="操作审计明细内部"))
    dispositions.append(dispose({"text": "解释数据恢复路径与边界"}, skill_can=True))
    unverified.append("丢失归因与外部操作明细（客户侧＋内部审计）")
    root.update(mechanism="数据恢复须先归因＋核备份；有快照引导回滚，无备份不可恢复", confidence="speculative")
    safety.append("不得承诺无备份数据可恢复；回滚前须确认覆盖后果；不得代删客户数据")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d], "unverified": unverified,
            "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
