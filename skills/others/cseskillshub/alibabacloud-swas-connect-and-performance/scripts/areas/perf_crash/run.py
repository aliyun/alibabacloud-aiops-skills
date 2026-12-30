#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S4/卡顿宕机崩溃（39号 §2.2 探针链 K1–K10；W2.4a）。

分界：本子场景＝卡死/无响应/需重启才恢复；给出占用数值未卡死→CPU内存负载高；与规格对比→性能不达预期。
K9 真缺口：宿主机硬件事件/云盘限流状态与解除无公开接口 → handoff，不得硬判「底层异常/已解除」。
无 BPS/延迟指标：IO 类只测 IOPS＋客户侧 atop/iostat 自证（62号 B10 口径）。
"""
import re
from _anchors import cite
from _intents import dispose
from _report import cmd_record
from _reply_facts import monitor_fact_result
from areas._perf_common import (GB, monitor, values, locate_instance, state_gate_block,
                                process_locate_guidance, reboot_guidance, internal_gap)

SCENE = "perf/卡顿宕机崩溃"


def run(client, ctx):
    iid = ctx.get("instance_id")
    region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器实例响应能力", "mechanism": None, "trigger": None,
            "confidence": "speculative"}
    api_facts = {}
    me, _ = locate_instance(client, iid, region, findings, unverified, dispositions, api_facts=api_facts)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety, "docs": docs,
                "unverified": unverified, "api_facts": api_facts}
    spec = me.get("ResourceSpec") or {}
    if state_gate_block(me, findings, steps, safety, docs, dispositions, root, "卡顿/宕机症状"):
        docs.append(cite("K-EXPIRE-1"))
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety,
                "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts}

    # K3/K4/K5/K6 云侧只读排除链
    d_cpu, pts_cpu = monitor(client, iid, "CPU_UTILIZATION", region)
    d_mem, pts_mem = monitor(client, iid, "MEMORY_ACTUALUSEDSPACE", region)
    d_r, pts_r = monitor(client, iid, "DISK_READ_IOPS", region)
    d_w, pts_w = monitor(client, iid, "DISK_WRITE_IOPS", region)
    d_disk, pts_disk = monitor(client, iid, "DISKUSAGE_USED", region)
    d_net, pts_net = monitor(client, iid, "VPC_PUBLICIP_INTERNETOUT_RATE", region)
    vc, vm = values(pts_cpu), values(pts_mem)
    vr, vw = values(pts_r), values(pts_w)
    vd = values(pts_disk)
    vn = values(pts_net)
    if vc:
        findings.append(f"近24h CPU 峰值 {round(max(vc),2)}%")
    if vm and spec.get("Memory"):
        findings.append(f"近24h内存峰值 {round(max(vm)/GB,2)} GiB / 规格 {spec.get('Memory')} GiB")
        if max(vm) / GB >= 0.95 * float(spec["Memory"]):
            root.update(mechanism="内存持续贴近规格上限，内存溢出可致系统夯死/无响应",
                        trigger="业务进程内存占用超出规格", confidence="confirmed")
            steps.append("内存溢出时系统内命令可能无法执行；放弃在线进程定位，改走备份＋重启恢复引导（重启高危仅引导）")
    if vr or vw:
        findings.append(f"近24h磁盘IOPS：读峰值 {round(max(vr),1) if vr else 0} / 写峰值 {round(max(vw),1) if vw else 0} count/s"
                        "（官方无 BPS/延迟指标，不得声称测 BPS）")
        steps.append("瞬时 IO 类症状须主动采集证据：请客户在实例内运行 atop/iostat 记录异常时刻磁盘读写与进程占用（客户自执行回贴）")
        cmds.append(cmd_record("atop / iostat -x 1 10（客户自执行并回贴）", False, "A"))
        unverified.append("磁盘 BPS/IO 延迟是否打满（无公开指标，客户侧自证）")
    if pts_disk:
        vd = values(pts_disk)
        if vd:
            findings.append(f"近24h磁盘使用峰值 {round(max(vd)/GB,2)} GiB（空间满→转 S7/磁盘空间满）")
    if pts_net and spec.get("Bandwidth"):
        vn = values(pts_net)
        if vn and max(vn) >= 0.95 * float(spec["Bandwidth"]) * 1e6:
            findings.append("出网带宽达套餐峰值95%以上：带宽跑满可致访问卡顿，转 S3/带宽跑满与限速链")
    mfields, merrs = {}, []
    if vc:
        mfields["cpu_peak_pct"] = round(max(vc), 2)
        mfields["cpu_avg_pct"] = round(sum(vc) / len(vc), 2)
    if vm:
        mfields["mem_peak_gib"] = round(max(vm) / GB, 2)
    if vr:
        mfields["disk_read_iops"] = round(max(vr), 2)
    if vw:
        mfields["disk_write_iops"] = round(max(vw), 2)
    if vn:
        mfields["out_bw_peak_mbps"] = round(max(vn) / 1e6, 2)
    for d, label in ((d_cpu, "CPU"), (d_mem, "内存"), (d_r, "磁盘读IOPS"), (d_w, "磁盘写IOPS"),
                     (d_disk, "磁盘用量"), (d_net, "出网带宽")):
        if d.get("_error"):
            merrs.append(d["_error"])
            unverified.append(f"{label}监控（接口失败：" + str(d["_error"]) + "）")
    api_facts["monitor"] = monitor_fact_result(mfields, merrs)

    # OCR/诊断报告证据：客户已提供实例健康诊断截图时，先解读其异常项，再引导核对系统事件/日志
    _q0 = str(ctx.get("first_question") or "")
    _qall = _q0 + " " + str(ctx.get("history_text") or "")
    _auth_only = bool(re.search(r"授权|已操作授权", _q0, re.I)) and not re.search(r"重启|怎么|如何|处理", _q0)
    if re.search(r"已操作授权|已完成授权", _q0, re.I):
        steps.insert(0, "已收到您完成授权：无需再次确认；由专员在原工单按故障时间分析历史 atop/系统日志，您可选补充异常时间点（本技能只读，无法直接读服务器日志）。")
    elif re.search(r"授权|atop|之前提交过工单|工单", _qall, re.I):
        steps.insert(0, "您提到之前提交过工单：授权供专员上机排查，本技能只读无法直接读 atop/系统日志；近24小时监控仅覆盖最近窗口，如未含死机时点需按故障时间查系统事件/日志；主机仍无响应时由专员在原工单取证，恢复后才可在实例内执行 top/atop。")
    _diag_items = []
    if re.search(r"云盘读写受限|读写受限", _q0, re.I):
        _diag_items.append("云盘读写受限")
    if re.search(r"OOM|内存溢出", _q0, re.I):
        _diag_items.append("OOM/内存溢出")
    if re.search(r"CPU\s*高负载|CPU.{0,4}(?:过高|高负载)", _q0, re.I):
        _diag_items.append("CPU 高负载")
    if re.search(r"操作系统.*无法正常启动", _q0, re.I):
        _diag_items.append("系统启动异常")
    _diag_q = bool(re.search(r"诊断报告|诊断结果", _q0, re.I)) and bool(_diag_items)
    if _diag_q:
        api_facts.pop("monitor", None)
        if isinstance(api_facts.get("instance"), dict):
            api_facts["instance"] = {"status": me.get("Status")}
        _diag_txt = "、".join(_diag_items)
        root.update(mechanism="诊断报告为优先线索，需按历史时段核对系统事件与日志", confidence="confirmed")
        _tips = []
        if "云盘读写受限" in _diag_items:
            _tips.append("云盘受限时停用大目录索引/同步，并用 atop/iostat 采集异常时段读写")
        if "OOM/内存溢出" in _diag_items:
            _tips.append("OOM 时减少高内存应用或评估升级规格")
        if "CPU 高负载" in _diag_items:
            _tips.append("CPU 高负载时在异常时段用 top/atop 核对高占用进程")
        if "系统启动异常" in _diag_items:
            _tips.append("启动异常时结合系统日志/控制台 VNC 或救援模式核查")
        _mt = re.search(r"(\d{1,2}:\d{2})(?::\d{2})?\s*(?:出现|发生)", _q0) or re.search(r"(\d{1,2}:\d{2})[^。\n]{0,16}(?:短暂|性能受损)", _q0)
        _tm = ("约 " + _mt.group(1)) if _mt else "异常时段（以诊断报告为准）"
        _mins = re.search(r"(\d+)\s*分钟", _q0)
        _dur = ("此前约 %s 分钟的中断" % _mins.group(1)) if _mins else "此前中断"
        steps.insert(0, f"报告截图显示实例云盘读写受限，{_tm}提示底层软硬件异常导致短暂性能受损，与所报宕机时段对应，为历史宕机重点线索；请按该时间窗在控制台查系统事件、实例内查系统日志（不重复采集）。"
                        f"当前 {me.get('Status')} 仅为读数时点，不能解释{_dur}；业务仍不可用时请立即反馈。如需进一步核查，请提交工单并附诊断报告与异常时段，由专员进一步核实。"
                        + ("如已留存 atop/iostat 可先查；复现时用 iotop/pidstat 定位高 I/O 进程并采集。" if "云盘读写受限" in _diag_items else ""))
    if re.search(r"vscode|remote|保存.*假死|编辑.*保存", _q0, re.I):
        steps.insert(0, "VSCode Remote 保存即假死：关闭大目录文件监视/索引（files.watcherExclude、search.exclude）或改 SFTP/本地编辑同步；复现时在实例内用 atop/iostat、top/free 记录磁盘 IO、内存与进程并记下时间点。")
    _ocr = re.search(r"客户附件OCR[：:]([\s\S]+)", _q0)
    _ocr_txt = _ocr.group(1) if _ocr else ""
    _m_time = (re.search(r"(\d{1,2}:\d{2})(?::\d{2})?\s*(?:出现|发生)[^。\n]{0,16}(?:短暂|性能受损|异常)", _ocr_txt)
               or re.search(r"(\d{1,2}:\d{2})[^。\n]{0,16}(?:短暂|性能受损)", _ocr_txt)
               or re.search(r"(\d{1,2}:\d{2})", _ocr_txt))
    if _ocr_txt and re.search(r"云盘读写受限|读写受限|性能短暂受损|短暂.*性能", _ocr_txt):
        _tm = ("约 " + _m_time.group(1)) if _m_time else ""
        findings.append("客户提供的诊断报告显示实例存在云盘读写受限异常"
                        + ("，且截图标注" + _tm + "出现短暂性能受损" if _tm else "及性能短暂受损"))
        if not _diag_q:
            steps.insert(0, "您提供的诊断报告显示实例云盘读写受限" + ("，且截图标注" + _tm + "出现短暂性能受损" if _tm else "并出现短暂性能受损")
                         + "。请在控制台查看实例“系统事件”及实例内系统日志核对异常时刻（发生时间以诊断详情为准）。该状态公开接口无法确认，需提交工单核实")

    # K7/K8 客内取证：本技能只读，不下发客内命令；统一通道A（客户自执行回贴）
    steps.append("客内取证采用通道A（客户自执行并回贴输出）；本技能不代执行任何客内命令")
    process_locate_guidance(steps, cmds, unverified)
    steps.append("系统卡死时只读通道也进不去：事前无监控日志则无法定位耗资源进程，须如实说明，不得硬判根因")

    # K9 真缺口
    internal_gap(steps, dispositions, unverified, "宿主机硬件事件与云盘限流状态/解除")
    safety.append("不得硬判「底层异常」或声称「已解除」；无公开接口可证")

    # K10 处置三级
    if not _auth_only and re.search(r"重启|怎么恢复|如何处理|怎么办|怎么处理", _qall):
        reboot_guidance(steps, safety, dispositions)
    steps.append("加 swap/停自启/kill 进程属客内写：当前只读不代执行，请客户按指引自行操作")
    dispositions.append(dispose({"text": "定位并处置耗资源进程"}, skill_can=False,
                                reason_code="GUEST_CHANGE_GUIDE_ONLY",
                                reason="客内写操作仅给指引，不代执行"))
    dispositions.append(dispose({"text": "解释卡顿/宕机原因与恢复路径"}, skill_can=True))
    if not root["mechanism"]:
        root.update(mechanism=("云侧监控未见明确贴顶证据；卡死根因待客户侧取证或后端核实" if mfields
                               else "卡死根因待结合客户侧日志或工单核实"), confidence="speculative")
    if not _diag_q:
        safety.append("对实例或数据做修改变更等风险操作前务必确保容灾容错与数据安全")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
            "cmds": cmds, "dispositions": dispositions, "safety": safety,
            "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
