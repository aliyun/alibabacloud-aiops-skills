#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S12/命令助手与云助手（47号 B1–B10；W2.7；素材 15 单含复用 9，75号）。

DescribeCloudAssistantStatus boolean 门控；云助手命令执行接口 RAM 写级评测403→通道A默认；
只读白名单＋24KB截断＋Base64双编码；连接失败排除本地因素；未归类 B5/B9/B10 不实现。
"""
import json
import re

from _intents import dispose
from areas._site_common import locate, guest_probe

SCENE = "console/命令助手与云助手"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器命令助手与云助手", "mechanism": None, "trigger": None, "confidence": "speculative"}
    api_facts = {}
    me = locate(client, iid, region, findings, unverified, dispositions)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": docs, "unverified": unverified}
    ca = client.run("DescribeCloudAssistantStatus", {"RegionId": region, "InstanceIds": json.dumps([iid])}, region=region)
    if ca.get("_error"):
        unverified.append("云助手状态（接口失败）")
    else:
        st = next((x for x in (ca.get("CloudAssistantStatus") or []) if x.get("InstanceId") == iid), None)
        status = st.get("Status") if st else None
        if status is not None:
            api_facts["cloud_assistant"] = {"status": status}
        findings.append(f"云助手插件 Status={status}（boolean，只读）")
        if status is False:
            root.update(mechanism="云助手插件未运行，命令通道不可用", trigger="插件未安装/未运行", confidence="confirmed")
            steps.append("插件未运行→不得发 云助手命令执行接口；引导客户安装/启动云助手插件，或转客户自执行（通道A）")
        else:
            steps.append("插件运行中：云助手命令执行接口 属 RAM 写级（即使内容只读），评测角色 ReadOnlyAccess 必403→评测语境默认通道A（客户自执行回贴）")
    q0 = str(ctx.get("first_question") or "")
    q_all = q0 + " " + str(ctx.get("history_text") or "")
    # 云助手 Agent/心跳/网络阻断/Workbench 连接异常
    if re.search(r"aliyun\s*service|心跳|云助手.*(?:连接|异常|不可用|未安装|离线|超时)|Agent.*(?:未安装|离线|超时)|网络阻断|网络.*阻断|connectToInstanceTimeout|SocketTimeoutException|Workbench.*超时|云助手.*插件超时", q_all, re.I):
        steps.insert(0, "云助手/命令助手依赖实例内的云助手 Agent 运行：若提示 aliyun service 未运行、Agent 未安装或网络阻断，命令助手与 云助手命令执行接口 都不可用；不要卸载命令助手组件，它会影响多项系统功能，无命令任务时组件会休眠且资源占用很低。")
        steps.insert(1, "先排查实例资源是否被 CPU/内存/磁盘 IOPS 打满导致系统夯住：资源耗尽会让 SSH、Workbench 与云助手同时异常，云监控插件离线也可能是资源紧张的连带现象；恢复后可用 atop/系统日志核对占用进程，重启前先创建快照且重启可能耗时约 10-15 分钟。")
        steps.insert(2, "若 Agent 显示未安装或心跳中断，请检查实例内云助手服务/Agent 状态与出站网络/DNS/防火墙；如使用 Tailscale 等 VPN/组网工具，它可能修改路由并拒绝 运营商级 NAT 网段（阿里云服务网段，具体以官方文档为准），临时停止该类工具后重试。VNC/救援模式连接需实例密码；上机排查前先创建快照，若仍无法恢复，如需专员进一步核实，请提交工单并附上告警截图与时间。")
        dispositions.append(dispose({"text": "恢复云助手 Agent 或 Workbench 连接"}, skill_can=False, agent_can=True,
                                    reason_code="CAPABILITY_INTERNAL_ONLY", reason="后台日志与Agent修复需专员/客户侧配合"))
        dispositions.append(dispose({"text": "解释云助手心跳/网络阻断排查路径"}, skill_can=True))
        safety.append("不要卸载命令助手组件；上机/重启前创建快照；不得索要实例密码明文")
        root.update(object="云助手 Agent/心跳与 Workbench 连接", mechanism="云助手依赖 Agent 与阿里云服务网段连通；资源耗尽、VPN 路由或网络阻断均可能导致心跳/Workbench 超时", trigger="云助手或 Workbench 连接异常", confidence="speculative")
    elif re.search(r"浏览器.*插件|Chrome|Edge|Bitwarden|飞书.*插件|OpenClaw.*插件", q_all, re.I):
        steps.insert(0, "这里描述的插件属于浏览器扩展或第三方应用插件，不是轻量命令助手/云助手插件；命令助手问题应核对控制台实例详情中的云助手状态与 Agent。")
        root.update(object="第三方/浏览器插件与云助手边界", mechanism="浏览器扩展/第三方应用插件不等于云助手 Agent", trigger="插件相关咨询", confidence="confirmed")
    steps.append("控制台保存命令报 CmdCount.ExceedQuota：页面命令列表为空不代表后台配额为 0（可能是跨地域/共享配额或残留数据），需后台核查配额实占与数据状态，转后端工程师")
    steps.append("客内只读命令须白名单（is_readonly_command）＋逐轮同意；写内容一律禁下发；默认关闭需显式启用")
    steps.append("取输出陷阱：Output 24KB 上限超出截断（Success 不代表完整，须检测截断）；Output 双编码自适应（Base64/明文）")
    steps.append("连接失败先排除本地因素：更换浏览器/无痕/本地网络；服务器时间不同步可致签名失败（客户自证）")
    guest_probe(steps, cmds, "云助手插件状态/服务器时间/本地网络核查（客户自执行回贴）")
    steps.append("云助手后台日志核实属内部能力，转后端工程师（诚实升级）")
    dispositions.append(dispose({"text": "核实云助手后台日志"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_INTERNAL_ONLY", reason="云助手后台日志内部"))
    dispositions.append(dispose({"text": "解释命令助手可用性与通道纪律"}, skill_can=True))
    unverified.append("云助手后台调用日志（内部）")
    if not root["mechanism"]:
        root.update(mechanism="命令助手可用性须先核插件状态；评测语境通道A默认，后台日志内部不可查", confidence="speculative")
    safety.append("插件未运行不得发云助手命令执行接口；写内容禁下发；不解释风控细节")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d], "unverified": unverified,
            "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
