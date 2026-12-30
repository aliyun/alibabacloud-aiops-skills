#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S7/数据盘挂载（42号；深读 30 单）。挂载/初始化客内写仅引导；设备名确认红线。"""
import re
from _anchors import cite
from _intents import dispose
from _reply_facts import classify_error, fact_result
from areas._site_common import locate, snapshot_guidance, guest_probe

SCENE = "disk/数据盘挂载"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器数据盘挂载与初始化", "mechanism": None, "trigger": None, "confidence": "confirmed"}
    api_facts = {}
    me = locate(client, iid, region, findings, unverified, dispositions, api_facts=api_facts)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": docs, "unverified": unverified,
                "api_facts": api_facts}
    q0 = str(ctx.get("first_question") or "")
    q_all = q0 + " " + str(ctx.get("history_text") or "")
    disks, dmeta = client.run_paged("ListDisks", {"InstanceId": iid}, region=region, list_key="Disks")
    datad = [d for d in disks if str(d.get("DiskType", "")).lower() == "data"]
    dfacts = {"data_disks": len(datad),
              "data_gib": datad[0].get("Size") if datad else None}
    dfacts = {k: v for k, v in dfacts.items() if v is not None}
    if dmeta.get("complete"):
        api_facts["disk"] = fact_result("ok", dfacts) if disks else fact_result("empty")
        if datad:
            findings.append(f"数据盘 {len(datad)} 块：{datad[0].get('DiskId')} {datad[0].get('Size')}GiB "
                            f"设备 {datad[0].get('Device')} 状态 {datad[0].get('Status')}")
        else:
            findings.append("当前无数据盘：一台实例最多挂载 1 块数据盘（创建时挂载或后购）")
            docs.append(cite("K-DISK-1"))
    else:
        api_facts["disk"] = fact_result("partial", dfacts) if disks else fact_result(classify_error(dmeta.get("error")), {})
        unverified.append("磁盘清单（未取全）")

    # 1) 数据盘不能挂到根目录/不能合并到系统盘
    if re.search(r"根目录|/根|合并.*(?:系统盘|根)|系统盘.*合并|挂载到.*根", q_all):
        steps.append("数据盘不能直接挂载到根目录 /，也不能与系统盘合并扩容；它只能挂载到某个目录（如 /mnt/data）使用，该目录下写入的数据占用数据盘容量，不占系统盘。")
        steps.append("一台轻量实例最多挂载 1 块数据盘，且需在电脑端控制台购买/挂载；手机端暂不支持。挂载后需先分区、格式化再挂载，操作前先创建快照或确认无重要数据。")
        dispositions.append(dispose({"text": "将数据盘合并到根目录"}, skill_can=False,
                                    reason_code="PRODUCT_CAPABILITY_LIMIT", reason="数据盘不能合并到系统盘"))
        dispositions.append(dispose({"text": "解释数据盘挂载目录规则"}, skill_can=True))
        root.update(mechanism="数据盘不能挂到根目录/合并到系统盘，只能挂载到独立目录使用", trigger="客户想把数据盘并入根目录", confidence="confirmed")

    # 2) 系统盘/数据盘扩容后容量未生效或未单独扩容
    if re.search(r"扩容|升配|升级.*(?:磁盘|系统盘|硬盘)|容量.*(?:没|未|不).*(?:增加|变化|生效)|growpart|resize2fs|扩展卷|磁盘.*没变|还是.*G", q_all, re.I):
        steps.append("控制台升级套餐只扩大云盘块设备的物理容量，分区表和文件系统不会自动扩展，所以系统内 df -Th 仍显示旧容量属常见现象；系统盘不支持单独扩容，只能升级套餐，数据盘可单独扩容但不可缩容。")
        steps.append("Linux 扩容后请先执行 lsblk / df -Th 确认设备与分区，再执行 growpart /dev/vda 3（磁盘与分区号之间必须有空格）扩展分区，随后 resize2fs /dev/vda3 扩展 ext4 文件系统（xfs 等用对应工具）；Windows 打开 diskmgmt.msc，右键系统盘/分区选择扩展卷。")
        steps.append("扩容和分区调整属高风险操作，请先创建快照再执行；若磁盘无可用未分配空间或分区号不一致，请先回传 lsblk/磁盘管理截图再判断。")
        dispositions.append(dispose({"text": "在系统内扩展分区与文件系统"}, skill_can=False,
                                    reason_code="GUEST_CHANGE_GUIDE_ONLY", reason="客内扩容操作仅引导"))
        dispositions.append(dispose({"text": "解释扩容后容量未生效原因"}, skill_can=True))
        safety.append("扩容前先创建快照；growpart/resize2fs 或扩展卷操作属客内写，仅引导不代执行")
        root.update(mechanism="控制台扩容只改变块设备容量，需在系统内扩展分区与文件系统后才显示新容量；系统盘不支持单独扩容", confidence="confirmed")

    # 3) Windows 磁盘管理/未分配空间
    if re.search(r"Windows|windows|diskmgmt|磁盘管理|未分配|脱机|联机|简单卷|C盘|D盘", q_all):
        steps.append("Windows 数据盘/扩容处理：在实例内运行 diskmgmt.msc，若新磁盘显示脱机先右键联机并初始化，未分配空间需新建简单卷、分配盘符并格式化后才能使用；系统盘扩容后如 C 盘右侧有未分配空间可右键 C 盘选择扩展卷。")
        safety.append("初始化/格式化会清空目标盘数据，执行前确认盘符与设备，避免选错原盘")
        root.update(mechanism="Windows 新数据盘需联机初始化并新建简单卷；扩容空间需在磁盘管理中扩展或新建卷", confidence="confirmed")

    # 4) 已挂载但控制台显示异常/未初始化
    if re.search(r"已.*挂载|挂载好了|显示.*0|未显示|控制台.*(?:不显示|没显示|看不到)|初始化", q_all):
        steps.append("若已在实例内挂载但控制台仍显示 0GiB 或未生效，请先在实例内确认数据盘已完成分区、格式化与挂载（lsblk -f / df -Th 截图）；未初始化的数据盘需先在系统内初始化并挂载，已初始化的显示差异可由专员进一步核实。")
        if re.search(r"未显示|不显示|没显示|0GiB|0G", q_all):
            steps.append("控制台与客内状态不一致时，请保留实例 ID、数据盘 ID 与 lsblk/磁盘管理截图，如需专员进一步核实，请提交工单并附上相关信息。")

    if not steps:
        steps.append("请确认是否有指定挂载目录（如 /mnt）；核对 IP/实例ID 确认目标实例（采集步）")
        steps.append("Linux：lsblk/blkid 确认设备名→分区格式化（GPT＋xfs/ext4）→挂载→/etc/fstab 持久化（客户自执行，仅引导）")
        steps.append("Windows：diskmgmt.msc 磁盘管理初始化→新建简单卷→分配盘符（客户自执行截图回贴）")
        dispositions.append(dispose({"text": "挂载/初始化数据盘"}, skill_can=False,
                                    reason_code="GUEST_CHANGE_GUIDE_ONLY", reason="客内写仅引导"))
        dispositions.append(dispose({"text": "解释数据盘挂载路径"}, skill_can=True))
    else:
        steps.append("具体挂载/初始化/扩容命令由客户在实例内执行并回贴结果；如需进一步核实配置，请提交工单并附上实例信息与命令输出。")
    guest_probe(steps, cmds, "lsblk / blkid / df -Th（Linux）或 diskmgmt.msc 截图（Windows）")
    steps.append("数据盘须分区格式化后才可用；挂载后实例与数据盘必须一起续费，无法单独续费")
    docs.append(cite("K-DISK-3"))
    snapshot_guidance(client, iid, region, findings, steps, safety, unverified, api_facts=api_facts,
                      question=ctx.get("first_question"))
    steps.append("重置系统会清除系统盘数据；数据盘挂载操作前确认设备名对应新盘而非原盘")
    safety.append("格式化会清空目标盘数据；未确认设备名与备份不得执行；客内写仅引导不代执行")
    if not root["mechanism"]:
        root.update(mechanism="数据盘挂载属客内操作引导域；云侧只读核查盘存在性与规格", trigger="客户数据盘挂载诉求")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"),
            "customer_evidence": ctx.get("customer_evidence")}
