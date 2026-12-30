#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S6/自定义镜像（41号；深读 28 单）。创建/共享未实测仅引导；客内与数据恢复走引导。"""
import re
from _anchors import cite
from _intents import dispose
from areas._site_common import locate, snapshot_guidance

SCENE = "image/自定义镜像"


def _result(root, findings, steps, cmds, dispositions, safety, docs, unverified, api_facts, ctx):
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器自定义镜像", "mechanism": None, "trigger": None, "confidence": "confirmed"}
    api_facts = {}
    me = locate(client, iid, region, findings, unverified, dispositions)
    if not me:
        return _result(root, findings, steps, cmds, dispositions, safety, docs, unverified, api_facts, ctx)
    q0 = str(ctx.get("first_question") or "")
    q_all = q0 + " " + str(ctx.get("history_text") or "")

    # 1) 重置系统后找回旧数据 / 自定义镜像无法启动
    if re.search(r"无法进入|进不去|重置系统.*找回|快照.*找回|找回.*以前", q_all, re.I):
        root.update(object="自定义镜像/重置系统后的数据恢复",
                    mechanism="自定义镜像需确认可启动与实例状态；重置系统后找回旧数据需依赖重置前的快照/自定义镜像，且须用其新建实例或提取，不能直接回滚原系统盘",
                    confidence="confirmed")
        steps = ["选择自定义镜像后无法进入系统：请先在控制台确认实例状态与镜像是否为可启动的完整系统镜像，可通过控制台 VNC/救援模式查看启动报错；若镜像不完整需在创建镜像前先运行实例并确认应用可启动。",
                 "若已重置系统并想找回以前内容：先确认系统是否已重置、重置前是否有可用快照/自定义镜像；已有的重置前快照仍可在快照列表查看，选择该快照创建自定义镜像，再用镜像新建实例提取原系统数据（不要直接用旧快照覆盖当前实例）。",
                 "若已有自定义镜像，可在控制台用该镜像新建实例或重置系统前核对镜像内容；操作前先为当前实例创建快照，避免继续覆盖数据。"]
        dispositions = [dispose({"text": "从快照/自定义镜像恢复旧数据"}, skill_can=False,
                                reason_code="HIGH_RISK_GUIDE_ONLY", reason="重置/新建实例属高风险或写操作，仅引导"),
                        dispose({"text": "解释自定义镜像与重置恢复路径"}, skill_can=True)]
        safety = ["重置系统/更换镜像会清除系统盘数据；先从重置前快照创建自定义镜像并新建实例提取数据，再决定是否变更当前实例。"]
        return _result(root, findings, steps, cmds, dispositions, safety, docs, unverified, api_facts, ctx)

    # 2) OpenClaw 应用镜像的控制台管理入口与跨版本兼容
    if re.search(r"openclaw|管理选项|管理入口|global_update|一键部署镜像", q_all, re.I):
        steps = ["自定义镜像创建的实例不启用控制台 OpenClaw 管理选项：该管理入口仅对官方 OpenClaw 应用镜像创建的实例生效；如需控制台管理，请先备份业务数据，再重置系统为官方 OpenClaw 应用镜像（会清除系统盘数据）。",
                 "OpenClaw 跨大版本时工作区数据（记忆/技能）通常兼容，但 openclaw.json 配置格式可能不兼容，直接复用会启动报错；请先打包备份工作区，再在新版本中重新配置。",
                 "一键部署镜像的原地升级若执行 openclaw update 报 global_update 且版本未变，说明镜像内升级链路异常；请保留当前版本号、报错与已做步骤，暂勿继续反复升级，如需专员进一步核实，请提交工单并附上相关信息。"]
        dispositions = [dispose({"text": "恢复 OpenClaw 控制台管理或升级"}, skill_can=False,
                                reason_code="GUEST_CHANGE_GUIDE_ONLY", reason="重置/升级属客内写仅引导"),
                        dispose({"text": "解释 OpenClaw 镜像兼容与升级边界"}, skill_can=True)]
        safety = ["重置系统会清除系统盘数据，操作前先快照备份工作区；不得承诺升级一定成功。"]
        root.update(object="OpenClaw 应用镜像与自定义镜像兼容", mechanism="OpenClaw 管理入口仅官方应用镜像生效；跨版本配置格式可能不兼容，原地升级失败需专员核实", confidence="confirmed")
        return _result(root, findings, steps, cmds, dispositions, safety, docs, unverified, api_facts, ctx)

    # 3) 启动后连接失败：旧镜像自带数据盘开机挂载配置与新实例磁盘规格不匹配
    if re.search(r"自定义镜像.*(?:启动|连接).*(?:失败|不上|不了)|旧镜像.*(?:数据盘|启动|挂载|fstab)|(?:启动|连接).*失败.*镜像", q_all):
        steps = ["自定义镜像启动后连接失败：先确认新实例系统盘/数据盘规格与原实例是否一致（如原实例有数据盘、新实例只有系统盘），旧镜像内的数据盘开机自动挂载或启动脚本可能因找不到设备而阻断启动。",
                 "请通过控制台 VNC/救援模式查看启动日志，并以 root 管理员身份检查 /etc/fstab 与开机自启脚本中是否引用了不存在的数据盘；确认后由您注释或调整对应行并重新验证（客内写仅引导，变更前先快照）。",
                 "若无法自行进入救援模式或不清楚哪一行导致，请保留启动报错截图与磁盘清单，如需专员进一步核实，请提交工单并附上相关信息。"]
        dispositions = [dispose({"text": "修复自定义镜像启动配置"}, skill_can=False,
                                reason_code="GUEST_CHANGE_GUIDE_ONLY", reason="客内配置修改仅引导"),
                        dispose({"text": "解释自定义镜像启动失败排查路径"}, skill_can=True)]
        safety = ["修改 fstab/启动脚本前先快照；错误挂载配置可能导致无法启动，需保留 VNC/救援入口。"]
        root.update(object="自定义镜像启动后连接失败", mechanism="旧镜像内的数据盘自动挂载/自启配置与当前实例磁盘规格不匹配", trigger="自定义镜像启动连接失败", confidence="speculative")
        return _result(root, findings, steps, cmds, dispositions, safety, docs, unverified, api_facts, ctx)

    # 4) 从快照/镜像直接导出指定文件
    if re.search(r"导出.*(?:文件|数据)|从.*(?:快照|镜像).*(?:取|导出|下载)|镜像.*指定文件", q_all):
        steps = ["轻量应用服务器不支持直接从快照或自定义镜像导出指定文件；可用该快照/自定义镜像新建一台临时实例，启动后把所需文件通过临时实例传输出来，验证后再释放临时实例。",
                 "若临时实例也因旧镜像配置无法启动，请使用控制台 VNC/救援模式排查启动项；操作前确认当前实例已有备份，临时实例用完及时释放以避免继续计费。",
                 "直接操作快照/镜像导出属后台能力，如业务紧急且无法建临时实例，如需专员进一步核实，请提交工单并附上相关信息。"]
        dispositions = [dispose({"text": "从快照或镜像导出指定文件"}, skill_can=False,
                                reason_code="PRODUCT_CAPABILITY_LIMIT", reason="不支持直接导出，需临时实例或专员"),
                        dispose({"text": "解释临时实例中转取数路径"}, skill_can=True)]
        safety = ["新建临时实例与传输数据按客户要求操作；注意释放临时实例，避免额外费用。"]
        root.update(object="快照/自定义镜像取数", mechanism="不支持直接从快照/镜像导出文件；可基于镜像创建临时实例中转", confidence="confirmed")
        return _result(root, findings, steps, cmds, dispositions, safety, docs, unverified, api_facts, ctx)

    # 5) 创建自定义镜像路径与规则
    if re.search(r"如何.*创建.*镜像|创建.*自定义镜像|自定义镜像.*怎么|镜像.*同步|共享镜像", q_all):
        steps.insert(0, "创建自定义镜像：控制台进入目标实例→快照/镜像入口→基于磁盘快照创建自定义镜像并填写名称；创建镜像不需要停机，耗时取决于磁盘数据量（十多分钟属正常），期间原实例可继续运行。")
        steps.insert(1, "使用自定义镜像新购实例时须选择与原服务器相同地域；镜像大小不可缩减（如 40G 不能变为 20G）。共享镜像创建的新实例与原实例相互独立，但原实例到期/释放时共享镜像也可能随之释放，请在原实例释放前完成新实例创建与验证。")
        steps.insert(2, "创建/共享/复制自定义镜像的写操作当前仅引导客户控制台执行；镜像创建完成后可在控制台核对状态。")
        safety.append("创建镜像前确认磁盘数据一致性；原实例释放前先验证新实例可用")
        root.update(object="创建/共享自定义镜像", mechanism="自定义镜像基于快照创建、不停机；新购需同地域且镜像大小不可缩减", confidence="confirmed")

    # 6) 实例释放/退订/删除镜像后的数据与镜像不可恢复
    if re.search(r"被释放|释放了|退订|退款|手动.*删除|镜像.*没了|镜像.*删除|恢复", q_all):
        steps.append("资源释放规则：实例到期释放或退订后底层存储清除，关联快照与自定义镜像同步删除且不可恢复；手动删除自定义镜像后同样无法找回，若原实例已无可用快照则无备份可回滚。")
        steps.append("后续请先在实例正常时创建快照或自定义镜像并留存到独立位置；新购/迁移前确认备份可用，避免只依赖随实例释放的快照。")
        safety.append("释放/退订会清除实例数据及关联快照、自定义镜像，操作前先从快照创建镜像并验证")
        dispositions.append(dispose({"text": "恢复已释放实例或已删除镜像"}, skill_can=False,
                                    reason_code="PRODUCT_CAPABILITY_LIMIT", reason="释放/删除后不可恢复"))
        root.update(object="自定义镜像与快照生命周期", mechanism="实例释放/退订会同步删除关联快照与自定义镜像，删除后不可恢复", confidence="confirmed")

    cimgs = client.run("ListCustomImages", {"RegionId": region}, region=region)
    if cimgs.get("_error"):
        unverified.append("自定义镜像列表（接口失败）")
    else:
        api_facts["images"] = {"custom_count": len(cimgs.get("CustomImages") or [])}
        findings.append(f"自定义镜像 {len(cimgs.get('CustomImages') or [])} 个（只读）")
    if not steps:
        steps.append("变更镜像的镜像展示范围规则：仅显示同地域可用镜像与自建自定义镜像（知识口径）；入口在控制台变更镜像页直接选择")
        steps.append("创建自定义镜像前须告知数据清除与备份要求（重置场景）；镜像免费但占配额（账号≤min(台数×3,15)）")
    docs.append(cite("K-SNAP-1"))
    snapshot_guidance(client, iid, region, findings, steps, safety, unverified,
                      question=ctx.get("first_question"))
    steps.append("实例释放时自定义镜像同步释放不可恢复（到期第16天释放口径）")
    docs.append(cite("K-EXPIRE-1"))
    dispositions.append(dispose({"text": "创建/共享自定义镜像"}, skill_can=False,
                                reason_code="CHANGE_UNVERIFIED_GUIDE_ONLY", reason="未实测仅引导"))
    dispositions.append(dispose({"text": "解释自定义镜像规则与配额"}, skill_can=True))
    steps.append("后台镜像状态核实属内部能力，如需专员进一步核实，请提交工单并附上相关信息。")
    dispositions.append(dispose({"text": "后台核实镜像状态"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_INTERNAL_ONLY", reason="后台镜像处理状态内部"))
    if not root["mechanism"]:
        root.update(mechanism="自定义镜像属规则直答＋引导域；写动作未实测仅引导", trigger="客户镜像操作诉求")
    return _result(root, findings, steps, cmds, dispositions, safety, docs, unverified, api_facts, ctx)
