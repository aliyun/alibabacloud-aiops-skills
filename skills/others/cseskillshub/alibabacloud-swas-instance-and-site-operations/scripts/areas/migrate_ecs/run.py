#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S9/升级到ECS（44号；深读 30 单）。不支持直转；镜像共享+新购；仅套餐升级。"""
import re
from _anchors import cite
from _intents import dispose
from areas._site_common import locate, snapshot_guidance

SCENE = "migration/升级到ECS"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器升级/迁移到 ECS", "mechanism": None, "trigger": None, "confidence": "confirmed"}
    me = locate(client, iid, region, findings, unverified, dispositions)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": docs, "unverified": unverified}
    q0 = str(ctx.get("first_question") or "")
    q_all = q0 + " " + str(ctx.get("history_text") or "")

    # 1) ECS 镜像/数据盘往轻量迁移
    if re.search(r"ECS.*(?:镜像|迁移).*轻量|轻量.*(?:镜像|数据盘).*ECS|数据盘.*挂载.*ECS|云服务器.*迁移到轻量", q_all, re.I):
        steps = ["产品边界：仅轻量应用服务器的自定义镜像可共享到 ECS，ECS 镜像不能共享到轻量；轻量实例的数据盘也不能直接挂载到 ECS（两者产品架构和计费逻辑不同）。",
                 "ECS 数据迁移到轻量：可在 ECS 内通过公网/内网把文件传到轻量实例（如 rsync/scp/对象存储中转），或在轻量内重新部署应用；涉及数据库要先做一致性备份。",
                 "轻量迁移到 ECS：创建自定义镜像→共享到同地域 ECS→在 ECS 侧复制镜像并新建实例，确认业务可用后再处置原轻量实例；原实例释放会连带释放镜像，务必先复制留存。"]
        dispositions = [dispose({"text": "跨产品直接迁移镜像/挂载数据盘"}, skill_can=False,
                                reason_code="PRODUCT_CAPABILITY_LIMIT", reason="ECS与轻量仅单向镜像共享，数据盘不能跨产品挂载"),
                        dispose({"text": "解释 ECS 与轻量互迁路径"}, skill_can=True)]
        safety = ["迁移前先备份数据；ECS 与轻量网络/安全组/应用环境需重新配置"]
        root.update(mechanism="ECS 与轻量为独立产品，仅轻量镜像可共享至 ECS；ECS 镜像不能反向共享，数据盘不能跨产品挂载", confidence="confirmed")
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "success_claim": ctx.get("success_claim"),
                "customer_evidence": ctx.get("customer_evidence")}

    # 2) 仅套餐升级，不支持单独升 CPU/内存/带宽/系统盘
    if re.search(r"升级.*(?:配置|内存|CPU|cpu|带宽|硬盘|系统盘)|升配|套餐.*升级|更多操作.*升级", q_all):
        steps.insert(0, "轻量不支持直接变更为 ECS；仅支持按套餐整体升级，不支持单独升级 CPU、内存、带宽或系统盘；入口在控制台实例操作列「更多操作 > 升级」。")
        steps.insert(1, "若页面没有更高可选套餐，说明当前已是该规格族最高套餐或无更高库存；跨规格族不能直接升级，需要新购并迁移数据（新购后公网 IP 会变化）。")
        steps.insert(2, "升级套餐不会把轻量直接变成 ECS；如需 ECS 请走自定义镜像共享/新购迁移路径，并重新评估 ECS 计费与安全组。")
        dispositions = [dispose({"text": "单独升级 CPU/内存/带宽"}, skill_can=False,
                                reason_code="PRODUCT_CAPABILITY_LIMIT", reason="轻量仅支持套餐升级"),
                        dispose({"text": "解释套餐升级入口与边界"}, skill_can=True)]
        root.update(mechanism="轻量仅支持套餐整体升级，不支持单独升级单项资源，也不能直接转为 ECS", trigger="客户升级单项配置诉求", confidence="confirmed")
        safety = ["升级前确认业务低峰并备份；升级后公网 IP/实例状态以控制台为准"]
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "success_claim": ctx.get("success_claim"),
                "customer_evidence": ctx.get("customer_evidence")}

    # 3) 跨地域迁移/目标地域无轻量
    if re.search(r"跨地域|更换地域|迁移.*地域|地域.*迁移|换.*地区|迁移至.*(?:美国|香港|新加坡|日本|海外)", q_all):
        steps.insert(0, "轻量实例不支持直接跨地域迁移，也不能通过升级为 ECS 实现跨地域；需在目标地域确认是否提供轻量套餐：有则在目标地域新购轻量并用自定义镜像/快照迁移数据，没有轻量套餐则只能新购 ECS 并手动迁移。")
        steps.insert(1, "迁移前在原实例创建自定义镜像/快照并确认可用；新实例验证业务正常后再决定是否退订旧实例，退订会清除旧实例数据及关联快照/镜像。")
        dispositions = [dispose({"text": "直接跨地域迁移实例"}, skill_can=False,
                                reason_code="PRODUCT_CAPABILITY_LIMIT", reason="轻量不支持直接跨地域迁移"),
                        dispose({"text": "解释跨地域迁移替代路径"}, skill_can=True)]
        safety = ["跨地域迁移前备份数据；退订旧实例前先验证新实例业务可用"]
        root.update(mechanism="轻量不支持直接跨地域迁移；需目标地域新购轻量或 ECS 并通过镜像/手动方式迁移", trigger="客户跨地域诉求", confidence="confirmed")
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "success_claim": ctx.get("success_claim"),
                "customer_evidence": ctx.get("customer_evidence")}

    steps.append("轻量不支持直接变更/升级为 ECS（知识口径）；路径＝自定义镜像共享至同地域 ECS＋ECS 侧复制镜像＋新建实例（ECS 侧需配置安全组、网络与应用环境）")
    steps.append("镜像生命周期风险：原实例释放会连带释放镜像；共享后应在 ECS 侧复制留存一份再处置原实例")
    snapshot_guidance(client, iid, region, findings, steps, safety, unverified,
                      question=ctx.get("first_question"))
    steps.append("退款前置与后果：数据备份＋每产品每自然年一台全额额度＋活动价不恢复＋IP会变；金额以退订页实时判定")
    docs.append(cite("K-REFUND-1"))
    docs.append(cite("K-PROMO-1"))
    steps.append("并非开箱即可访问：ECS 新实例须配置安全组/网络/应用环境；选型与部署转 ECS 侧专员跟进")
    dispositions.append(dispose({"text": "直接升级为ECS"}, skill_can=False,
                                reason_code="PRODUCT_CAPABILITY_LIMIT", reason="不支持直转"))
    dispositions.append(dispose({"text": "ECS选型与部署跟进"}, skill_can=False, agent_can=True,
                                reason_code="CROSS_PRODUCT_HANDOFF", reason="跨产品转 ECS 侧专员"))
    dispositions.append(dispose({"text": "解释升级到ECS路径"}, skill_can=True))
    root.update(mechanism="升级到 ECS 属镜像共享＋新购引导域；不支持直转", trigger="客户转 ECS 诉求")
    safety.append("镜像留存前不得释放原实例；退订属金融动作仅引导")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "success_claim": ctx.get("success_claim"),
            "customer_evidence": ctx.get("customer_evidence")}
