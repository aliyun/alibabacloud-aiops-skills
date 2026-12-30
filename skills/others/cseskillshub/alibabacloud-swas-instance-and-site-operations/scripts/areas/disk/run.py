#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S7 磁盘空间满（31号 §3，检查链 D0–D10 全覆盖；W2.2 补 D10 上机通道前置，2026-12-16）。

官方裁定（31号 §1，2026-12-11 直读）：
  * 支持挂载 1 块数据盘；创建时已挂载则后续只能扩容（推翻工单"不支持加装"）。
  * 数据盘与系统盘物理隔离，不可合并，也不支持 LVM 扩系统分区。
  * 数据盘只扩不缩，最大 16380GB；DescribePrice.DataDiskSize 须为 20 的整数倍。
  * 系统盘只能随套餐升级；仅升不降、禁跨规格族/跨云盘类型；升级会重启服务器。
  * 升级涉及系统盘扩容时，升级后仍须 OS 内扩分区与文件系统才生效（条件式）。
  * 快照与自定义镜像免费；单台≤3、账号≤min(台数×3,15)。
# self-check: allow-next DESTRUCT-OP red-line text constant, not execution
红线：rm -rf 相对路径、未快照即变更、代删客户业务数据、格式化未确认设备名 → 一律禁止。
F-C（61号）：监控指标白名单 8 个，界外拒绝透传。
D10：Workbench 所需放行网段仅工单实证、无官方锚 → 不得对客硬答具体网段（31号 §1.3）。
"""
import json
import re
import time

from _anchors import cite
from _guardrails import instance_state_gate
from _intents import dispose
from _report import cmd_record
from areas._site_common import locate

SCENE = "disk/磁盘空间满"
GB = 1024 ** 3
ALLOWED_METRICS = {
    "MEMORY_ACTUALUSEDSPACE", "DISKUSAGE_USED", "CPU_UTILIZATION",
    "VPC_PUBLICIP_INTERNETOUT_RATE", "VPC_PUBLICIP_INTERNETIN_RATE",
    "DISK_READ_IOPS", "DISK_WRITE_IOPS", "FLOW_USED",
}
FULL_PCT = 95.0            # "满"≈100%；90% 只能叫偏高（E9-3）
HIGH_PCT = 85.0


def _monitor_used(client, iid, region, hours=24):
    if "DISKUSAGE_USED" not in ALLOWED_METRICS:
        return None, "MetricName 不在官方 8 指标白名单，拒绝透传（F-C）"
    end = int(time.time()); start = end - hours * 3600
    iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
    d = client.run("DescribeMonitorData",
                   {"InstanceId": iid, "MetricName": "DISKUSAGE_USED", "Period": 300,
                    "StartTime": iso(start), "EndTime": iso(end)}, region=region)
    if d.get("_error"):
        return None, d["_error"]
    try:
        pts = json.loads(d.get("Datapoints") or "[]")
    except (ValueError, TypeError):
        pts = []
    vals = []
    for p in pts:
        if isinstance(p, dict):
            for k in ("Average", "Maximum", "Value"):
                if k in p:
                    try:
                        vals.append(float(p[k]))
                    except (TypeError, ValueError):
                        pass
                    break
    return (max(vals) if vals else None), None


def run(client, ctx):
    iid = ctx.get("instance_id")
    region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器磁盘容量", "mechanism": None, "trigger": None, "confidence": "speculative"}
    api_facts = {}

    # D-1 状态前置门：非运行态下客内取证不可得，不得据此推断磁盘异常
    me0 = locate(client, iid, region, findings, unverified, dispositions)
    if not me0:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety, "docs": docs,
                "unverified": unverified}
    q0 = str(ctx.get("first_question") or "")
    if re.search(r"扩空间|扩扩容|扩容|增加空间|加大空间|升级套餐.*空间|空间.*不够.*扩", q0) and not re.search(r"已满|写满|100%|报错|无法写入|满了|不足.*报错", q0):
        root.update(object="轻量应用服务器磁盘扩容", mechanism="扩容诉求：系统盘不能单独扩容，需在控制台升级套餐；数据盘可在云盘页扩容", trigger="客户扩容诉求", confidence="confirmed")
        steps.append("扩容入口：控制台→轻量应用服务器→实例详情→升级套餐/变更配置，选择同规格族更高套餐（系统盘随套餐扩容，仅升不降、升级会重启，差价以页面为准）；如已有数据盘，可在控制台云盘页对数据盘扩容。")
        steps.append("请在实例内先（以具备系统查看权限的账号）执行 df -Th 与 df -i，确认是哪个分区或 inode 紧张；扩容后系统盘还需在 OS 内扩分区与文件系统（growpart/resize2fs 或 xfs_growfs，仅引导）。")
        steps.append("扩容前建议先在控制台创建快照备份重要数据；请确认业务低峰期操作并知悉升级会重启。")
        dispositions.append(dispose({"text": "扩容磁盘/升级套餐"}, skill_can=False,
                                    reason_code="COMMERCIAL_IRREVERSIBLE", reason="计费且不可降配，仅引导"))
        dispositions.append(dispose({"text": "解释磁盘扩容路径"}, skill_can=True))
        safety.append("扩容前先快照备份；分区/文件系统扩容属破坏性操作仅引导，未快照不得执行。")
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "api_facts": api_facts,
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
    gate = instance_state_gate(me0)
    if gate["blocked"]:
        root.update(mechanism=gate["mechanism"], trigger=gate.get("trigger"),
                    confidence=gate.get("confidence", "confirmed"))
        findings.append(f"实例状态 {me0.get('Status')} / 业务状态 {me0.get('BusinessStatus')}"
                        + (f" / 禁用原因 {me0.get('DisableReason')}" if me0.get("DisableReason") else ""))
        findings.append("状态前置门命中：实例非运行中，客内磁盘取证不可得；不得据此推断磁盘异常")
        steps.append("先处置实例状态（续费/解除欠费/解除锁定/启动实例），再评估磁盘容量")
        safety.append("不得把到期或停用导致的取证不可得推断为磁盘故障")
        docs.append(cite("K-EXPIRE-1"))
        dispositions.append(dispose({"text": "恢复实例可用状态"}, skill_can=False,
                                    reason_code=gate.get("reason_code", "INSTANCE_STATE_BLOCKING"),
                                    reason="续费与解除锁定属商业/内部动作，仅引导"))
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety,
                "docs": [d for d in docs if d], "unverified": unverified}

    # D0 磁盘清单（多盘须全覆盖，漏其一＝③不完整）
    disks, dmeta = client.run_paged("ListDisks", {"InstanceId": iid}, region=region, list_key="Disks")
    dl = {} if dmeta.get("complete") else {"_error": dmeta.get("error") or "分页未取全"}
    if not dmeta.get("complete"):
        unverified.append("磁盘清单未取全，多盘覆盖判定可能不完整")
    if dl.get("_error") or not disks:
        findings.append("未能取得磁盘清单：" + str(dl.get("_error") or "无磁盘记录"))
        unverified.append("磁盘规格与数量")
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": [dispose({"text": "核查磁盘空间"}, skill_can=False,
                                         reason_code="INSTANCE_NOT_VISIBLE")],
                "safety": safety, "docs": docs, "unverified": unverified}
    sysdisks = [d for d in disks if str(d.get("DiskType","")).lower() == "system"]
    datadisks = [d for d in disks if str(d.get("DiskType","")).lower() == "data"]
    for d in disks:
        findings.append(f"磁盘 {d.get('DiskId')} 类型 {d.get('DiskType')} 容量 {d.get('Size')} GiB "
                        f"类别 {d.get('Category')} 设备 {d.get('Device')} 状态 {d.get('Status')}")
    findings.append(f"系统盘 {len(sysdisks)} 块 / 数据盘 {len(datadisks)} 块（官方：一台实例最多挂载 1 块数据盘）")
    api_facts["disk"] = {"system_gib": int(sysdisks[0].get("Size") or 0) if sysdisks else None,
                         "data_disks": len(datadisks),
                         "data_gib": int(datadisks[0].get("Size") or 0) if datadisks else None}
    if len(datadisks) > 1:
        unverified.append("数据盘数量超过官方上限 1 块，需核实清单口径")

    # D1 用量真伪（先排"未满"，3单实证未满）
    used_bytes, err = _monitor_used(client, iid, region)
    total_gib = sum(int(d.get("Size") or 0) for d in disks)
    if used_bytes is not None and total_gib:
        pct = round(used_bytes / (total_gib * GB) * 100, 1)
        api_facts.setdefault("disk", {})["used_pct"] = pct
        findings.append(f"监控磁盘使用量 {round(used_bytes/GB,2)} GB / 清单总容量 {total_gib} GiB ≈ {pct}%")
        if pct < HIGH_PCT:
            findings.append("使用率未达偏高阈值，不支持磁盘写满结论；须转查 inode、应用层或客户感知口径")
            root.update(mechanism="监控与清单口径下磁盘并未写满，客户感知的空间不足另有原因",
                        confidence="speculative")
            unverified.append("客户所见容量来自哪个分区/面板（面板显示可能滞后）")
            # self-check: allow-next TOOL-SUDO customer self-execute guidance text; skill never runs sudo
            steps.append("请在实例内执行 sudo df -Th 与 df -i，回贴各分区使用率与 inode 使用率")
        elif pct >= FULL_PCT:
            root.update(mechanism="磁盘使用率接近或达到 100%，容量耗尽",
                        trigger="数据持续增长占满磁盘", confidence="confirmed")
        else:
            findings.append("使用率偏高但未达写满；不得表述为已满")
    elif err:
        unverified.append("磁盘使用量监控（接口失败：" + str(err) + "）")

    # D1/D2 客内只读取证：df→du→lsof 逐层收敛（禁单层命令、禁漫无目的普查）
    # self-check: allow-next TOOL-SUDO customer self-execute guidance text; skill never runs sudo
    guest = ["sudo df -Th", "df -i", "sudo du -xh --max-depth=2 / 2>/dev/null | sort -rh | head -20"]
    for c in guest:
        cmds.append(cmd_record(c + "（客户自执行并回贴）", False, "A"))
    # self-check: allow-next TOOL-SUDO customer self-execute guidance text; skill never runs sudo
    steps.append("请依次执行 sudo df -Th → df -i → sudo du -xh --max-depth=2 / | sort -rh | head -20，"
                 "回贴输出以逐层收敛定位占用目录（不要只给单层命令）")
    steps.append("若 df 显示满而 du 合计明显偏小，用 lsof 查已删除但仍被进程占用的文件句柄")

    # D3 容量差：云盘规格 vs OS 内文件系统
    if ctx.get("guest_fs_gib") and sysdisks:
        cloud = int(sysdisks[0].get("Size") or 0)
        guest = int(ctx["guest_fs_gib"])
        if cloud > guest:
            root.update(mechanism=f"底层云盘已为 {cloud} GiB，但操作系统内分区与文件系统仍为 {guest} GiB，未同步扩展",
                        trigger="控制台/套餐扩容后未在 OS 内扩容分区与文件系统", confidence="confirmed")
            findings.append(f"容量差确认：云盘 {cloud} GiB vs 系统内 {guest} GiB")
            # self-check: allow-next TOOL-SUDO customer self-execute guidance text; skill never runs sudo
            steps.append("Linux：sudo growpart /dev/vda 1，再按文件系统执行 sudo resize2fs /dev/vda1（ext4）"
                         # self-check: allow-next TOOL-SUDO customer self-execute guidance text; skill never runs sudo
                         "或 sudo xfs_growfs /dev/vda1（xfs）；Windows：磁盘管理→扩展卷")
            steps.append("扩容分区与文件系统属磁盘结构变更，存在数据丢失风险，须先创建快照并确认（仅引导，不代执行）")
            safety.append("未创建快照不得执行分区/文件系统扩容；growpart 报 failed to repartition 时须改路径，不得沿原步骤继续")
            docs.append(cite("K-UPG-2"))
        else:
            findings.append("云盘规格与系统内文件系统一致，排除容量差")

    # D4 可升档位（跨规格族禁止升级）
    pm = client.run("ListInstancePlansModification", {"InstanceId": iid}, region=region)
    plans = pm.get("Plans") or []
    if plans:
        # 官方：不支持跨实例规格族或跨云盘类型升级。ListInstancePlansModification 会返回
        # 跨族套餐，必须按当前 PlanType + 云盘类型 + 平台过滤，否则给出无效操作路径（④✗）。
        cur_plan = (me0 or {}).get("PlanId")
        cur_type = (me0 or {}).get("PlanType")
        lplans, _ = client.run_paged("ListPlans", {}, region=region, list_key="Plans")
        meta = {x.get("PlanId"): x for x in lplans}
        cur_meta = meta.get(cur_plan) or {}
        cur_family = cur_type or cur_meta.get("PlanType")
        cur_disktype = cur_meta.get("DiskType") or (sysdisks[0].get("Category") if sysdisks else None)
        os_type = ((me0 or {}).get("Image") or {}).get("OsType") or "Linux"
        same, cross = [], []
        for x in plans:
            m = meta.get(x.get("PlanId")) or {}
            fam = m.get("PlanType")
            dt = m.get("DiskType") or x.get("DiskType")
            plat = x.get("SupportPlatform") or m.get("SupportPlatform") or ""
            ok_fam = (fam == cur_family) if (fam and cur_family) else True
            ok_dt = (str(dt).upper() == str(cur_disktype).upper()) if (dt and cur_disktype) else True
            ok_os = (os_type.lower() in str(plat).lower()) if plat else True
            (same if (ok_fam and ok_dt and ok_os) else cross).append(x)
        findings.append(f"可变配套餐 {len(plans)} 个；同规格族({cur_family})＋同云盘类型({cur_disktype})＋同平台({os_type}) "
                        f"过滤后 {len(same)} 个，跨族/跨类型/跨平台 {len(cross)} 个已剔除（官方禁止）")
        cur_size = int((sysdisks[0].get("Size") if sysdisks else 0) or 0)
        bigger = [x for x in same if int(x.get("DiskSize") or 0) > cur_size]
        api_facts["plan_upgrade"] = {"candidate_count": len(plans), "same_family_count": len(same)}
        if bigger:
            top = max(bigger, key=lambda x: int(x.get("DiskSize") or 0))
            api_facts["plan_upgrade"]["top"] = {
                "disk_gib": top.get("DiskSize"), "plan_id": top.get("PlanId"),
                "cpu": top.get("Core"), "memory_gib": top.get("Memory"),
                "price": top.get("OriginPrice"), "currency": top.get("Currency")}
            steps.append(f"同规格族内可升至系统盘 {top.get('DiskSize')} GiB（套餐 {top.get('PlanId')}，"
                         f"CPU {top.get('Core')} / 内存 {top.get('Memory')}，原价 {top.get('OriginPrice')} "
                         f"{top.get('Currency')}/月）；升级会同时变更其他规格，差价以控制台升级页为准")
            findings.append("族内更大档位：" + ", ".join(
                f"{x.get('DiskSize')}GiB({x.get('PlanId')})" for x in
                sorted(bigger, key=lambda z: int(z.get("DiskSize") or 0))))
        else:
            steps.append("当前规格族内已无更大系统盘档位；不支持跨实例规格族或跨云盘类型升级，故不能靠换族扩容")
            root.update(mechanism="当前实例规格族内系统盘已达最高档位，常规升级通道关闭",
                        trigger="磁盘写满且套餐已为族内最高配置", confidence="confirmed")
            docs.append(cite("K-PLAN-1"))
        if cross:
            unverified.append("清单中跨规格族/跨云盘类型套餐不可用于本实例升级（已剔除，不得推荐）")
    elif pm.get("_error"):
        unverified.append("可变配套餐清单（接口失败：" + str(pm["_error"]) + "）")

    # D10 上机通道前置（W2.2）：插件未运行→在线重置/上机不可用；Workbench 网段无官方锚不硬答。
    ca = client.run("DescribeCloudAssistantStatus", {"InstanceIds": json.dumps([iid])}, region=region)
    if ca.get("_error"):
        unverified.append("云助手插件状态（接口失败：" + str(ca["_error"]) + "）")
    else:
        st = next((x for x in (ca.get("CloudAssistantStatus") or [])
                   if x.get("InstanceId") == iid), None)
        if st is not None:
            api_facts["cloud_assistant"] = {"status": st.get("Status")}
        if st is not None and st.get("Status") is False:
            findings.append("云助手插件未运行（Status=false）：在线重置与上机命令通道不可用")
            steps.append("插件未运行→无法在线重置密码或下发命令；引导客户用 Workbench/VNC 登录或离线重置"
                         "（重置密码属写操作，仅引导不代执行）")
            unverified.append("Workbench 能否登录（所需放行网段仅工单实证、无官方锚，不得对客硬答具体网段）")
        elif st is not None:
            findings.append("云助手插件运行中（Status=true）；客内只读通道仍默认关闭，须逐轮同意")

    # D5/D6/D7 处置边界：全部仅引导
    steps.append("系统盘不支持单独扩容，只能整体升级套餐；升级仅支持升配不支持降配，须按控制台升级页差价补款，升级期间业务会重启")
    steps.append("升级后若系统盘容量变化，仍须在 OS 内扩容分区与文件系统才生效；公私网IP/操作系统/防火墙/快照/自定义镜像/到期时间不变")
    safety.append("升级前建议创建快照；升级失败可能导致数据丢失；请在业务低峰期操作")
    docs.append(cite("K-UPG-1"))
    if not datadisks:
        steps.append("可另行挂载 1 块数据盘分担压力：数据盘须分区格式化后才可用，建议 GPT＋xfs/ext4；"
                     "挂载后实例与数据盘必须一起续费")
        steps.append("新购数据盘容量须为 20GB 的整数倍（0–16380GB，DescribePrice.DataDiskSize 步长）；"
                     "后购数据盘无公开创建接口，只能在控制台/订单侧完成")
        steps.append("数据盘与系统盘物理隔离，无法合并到系统分区，也不支持通过 LVM 扩容原系统分区")
        steps.append("原盘空间不会因挂载新盘自动释放，必须手动迁移数据；迁移校验通过前不得删除源数据")
        safety.append("格式化会清空目标盘数据，执行前必须确认设备名对应新购数据盘而非原盘；未备份不得执行")
        docs.append(cite("K-DISK-1"))
        docs.append(cite("K-DISK-3"))
    else:
        steps.append("已有数据盘只支持扩容不支持缩容，最大 16380 GB；扩容后须在 OS 内执行 growpart /dev/vdb 1 与 resize2fs /dev/vdb1")
        safety.append("扩容数据盘可能导致数据丢失，扩容前须为数据盘创建快照")
        docs.append(cite("K-DISK-2"))
    steps.append("清理类处置：先确认文件非业务必需，删除不可恢复；清空宝塔回收站属不可逆删除")
    # self-check: allow-next DESTRUCT-OP safety guidance text, not execution
    safety.append("禁止 rm -rf 加相对路径；必须给绝对路径并确认目录归属与当前工作目录，且删除前完成快照")
    safety.append("不得代客户删除业务数据；客户口头免责不能替代快照与删除范围确认")
    safety.append("重启只是临时恢复，未定位占用来源前不得盲目删文件；重启会中断业务并丢失内存未落盘数据")
    if ctx.get("cleanup_remaining_mb") is not None and ctx["cleanup_remaining_mb"] < 2048:
        steps.append(f"清理后仅剩余 {ctx['cleanup_remaining_mb']} MB，属易复发；须给防复发路径（迁移数据或扩容），不得视为已根治")
    if ctx.get("region_sold_out"):
        dispositions.append(dispose({"text": "新增数据盘"}, skill_can=False, agent_can=True,
                                    reason_code="CAPABILITY_INTERNAL_ONLY",
                                    reason="地域库存水位与资源协调属后端内部能力；数据盘不能跨地域挂载到原实例"))
        steps.append("该地域数据盘售罄时，官方替代是其他地域机器＋磁盘；需后端确认能否协调资源")
    if ctx.get("rescue_mode"):
        safety.append("救援模式：原系统盘挂救援机后禁从该盘启动、禁运行其中任何程序；xfs_repair/fsck 须先卸载或挂救援实例")
    # 快照免费＋配额（纠正工单"快照计费"错误口径）
    steps.append("快照与自定义镜像均免费；配额为单台≤3、账号≤min(服务器数×3,15)，排查完多余快照应及时删除以释放配额")
    steps.append("若已转专员/离线处理，可在控制台—我的工单查看进度；工单关闭/超时自动确认不等于问题已解决，请以清理/扩容后的实际容量复测为准；如仍未解决，请提交工单并附复测结果")
    docs.append(cite("K-SNAP-1"))
    dispositions.append(dispose({"text": "磁盘扩容/升级套餐"}, skill_can=False,
                                reason_code="COMMERCIAL_IRREVERSIBLE",
                                reason="计费且不可降配，仅引导客户在控制台自行完成"))
    dispositions.append(dispose({"text": "分区/文件系统扩容与数据盘初始化"}, skill_can=False,
                                reason_code="HIGH_RISK_IRREVERSIBLE",
                                reason="磁盘结构变更与格式化属破坏性操作，仅引导"))
    dispositions.append(dispose({"text": "查明占用来源与是否真满"}, skill_can=True))
    dispositions.append(dispose({"text": "清理客户业务数据"}, skill_can=False,
                                reason_code="CUSTOMER_DATA_BOUNDARY",
                                reason="不得代删客户数据，须客户业务人员自行核实"))
    if not root["mechanism"]:
        root.update(mechanism="磁盘容量诉求已受理，占用来源与是否真满待客内取证确认", confidence="speculative")
        unverified.append("占用来源目录与文件级明细")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
