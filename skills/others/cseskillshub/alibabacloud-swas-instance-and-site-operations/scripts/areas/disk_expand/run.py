#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S7/磁盘扩容（42号 B1–B10；W2.5b）。F2-B B4 快照拆步；系统盘随套餐/数据盘只扩不缩。"""
import json

from _anchors import cite
from _capabilities import plan_metadata, same_family_modification_plans
from _intents import dispose
from _reply_facts import classify_error, fact_result
from areas._site_common import locate, snapshot_guidance

SCENE = "disk/磁盘扩容"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器磁盘扩容", "mechanism": None, "trigger": None, "confidence": "confirmed"}
    api_facts = {}
    me = locate(client, iid, region, findings, unverified, dispositions, api_facts=api_facts)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": docs, "unverified": unverified,
                "api_facts": api_facts}
    disks, dmeta = client.run_paged("ListDisks", {"InstanceId": iid}, region=region, list_key="Disks")
    sysd = [d for d in disks if str(d.get("DiskType", "")).lower() == "system"]
    datad = [d for d in disks if str(d.get("DiskType", "")).lower() == "data"]
    dfacts = {"system_gib": sysd[0].get("Size") if sysd else None,
              "data_disks": len(datad),
              "data_gib": datad[0].get("Size") if datad else None}
    dfacts = {k: v for k, v in dfacts.items() if v is not None}
    if dmeta.get("complete"):
        api_facts["disk"] = fact_result("ok", dfacts) if disks else fact_result("empty")
        findings.append(f"系统盘 {sysd[0].get('Size') if sysd else '?'} GiB；数据盘 {len(datad)} 块"
                        + (f"（{datad[0].get('Size')} GiB）" if datad else ""))
    else:
        api_facts["disk"] = fact_result("partial", dfacts) if disks else fact_result(classify_error(dmeta.get("error")), {})
        unverified.append("磁盘清单（未取全）")
    steps.append("系统盘不支持单独扩容，只能在控制台→轻量应用服务器→实例详情→升级套餐/变更配置选择同规格族更高套餐（仅升不降、升级会重启、差价以页面为准）；数据盘可在控制台云盘页扩容")
    docs.append(cite("K-UPG-1"))
    pm = client.run("ListInstancePlansModification", {"InstanceId": iid}, region=region)
    if not pm.get("_error"):
        plans = pm.get("Plans") or []
        meta = plan_metadata(client, region)
        cur_type = me.get("PlanType") or (meta.get(me.get("PlanId")) or {}).get("PlanType")
        same = same_family_modification_plans(plans, me, meta)
        api_facts["plan_upgrade"] = fact_result("ok", {"candidate_count": len(plans),
                                                       "same_family_count": len(same)})
        findings.append(f"可变配套餐 {len(plans)} 个，同规格族({cur_type}) {len(same)} 个（跨族已剔除，官方禁止）")
    else:
        api_facts["plan_upgrade"] = fact_result(classify_error(pm.get("_error")), {})
        unverified.append("可变配套餐清单（接口失败）")
    steps.append("升级后若系统盘容量变化，仍须 OS 内扩分区与文件系统才生效（growpart /dev/vda 1＋resize2fs/xfs_growfs；仅引导）")
    docs.append(cite("K-UPG-2"))
    if datad:
        steps.append("已有数据盘只支持扩容不支持缩容，最大 16380GB；扩容后 OS 内 growpart /dev/vdb 1＋resize2fs /dev/vdb1")
        docs.append(cite("K-DISK-2"))
    else:
        steps.append("可新购挂载 1 块数据盘分担（20GB 整数倍；后购无公开创建接口，控制台/订单侧完成）")
        docs.append(cite("K-DISK-1"))
    snapshot_guidance(client, iid, region, findings, steps, safety, unverified, api_facts=api_facts,
                      question=ctx.get("first_question"))
    steps.append("免费快照步骤：控制台快照页创建（单台≤3、账号≤min(台数×3,15)）")
    docs.append(cite("K-SNAP-1"))
    dispositions.append(dispose({"text": "扩容磁盘/升级套餐"}, skill_can=False,
                                reason_code="COMMERCIAL_IRREVERSIBLE", reason="计费且不可降配，仅引导"))
    dispositions.append(dispose({"text": "解释扩容路径与边界"}, skill_can=True))
    root.update(mechanism="磁盘扩容属套餐升级/数据盘扩容引导域；OS 内扩分区仅引导", trigger="客户磁盘容量诉求")
    safety.append("分区/文件系统扩容属破坏性操作仅引导；未快照不得执行")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"),
            "customer_evidence": ctx.get("customer_evidence")}
