#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S12/API与SDK调用（47号 B1–B10；W2.7；素材 18 单含复用 9，75号）。

API报错分层（403权限/参数/SDK版本）；调用记录只读核查（分页）；命令长度上限知识；
风控规则保密不解释；DescribeCommands 未登记不默认执行；未归类 B4/B7 不实现。
"""
import re
from _intents import dispose
from areas._site_common import locate, guest_probe

SCENE = "console/API与SDK调用"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器 API 与 SDK 调用", "mechanism": None, "trigger": None, "confidence": "speculative"}
    api_facts = {}
    me = locate(client, iid, region, findings, unverified, dispositions)
    q0 = str(ctx.get("first_question") or "")
    q_all = q0 + " " + str(ctx.get("history_text") or "")
    steps.append("请提供具体调用指令与报错截图（采集步）：错误码/RequestId 是定位关键")
    # 模型/API Key/第三方 API 报错分支（含 OpenClaw 模型配置）
    if re.search(r"API\s*key|OpenClaw|openclaw|401|Incorrect API key|Insufficient Balance|Token Plan|token plan|模型配置|BaseURL", q_all, re.I):
        steps.insert(0, "模型/API Key 配置报错先在对应平台核对配置：401 认证失败通常优先检查 BaseURL 与 API Key 是否匹配（百炼控制台 API-KEY 设置页为北京地域入口），不要把完整 API Key 粘贴到对话或工单。")
        steps.insert(1, "轻量控制台模型配置路径：实例详情 → 应用详情 → 模型配置，选择对应供应商更新 API Key 后点击添加并应用；旧版 OpenClaw 镜像不支持控制台一键配置 Token Plan，需在服务器内手动配置并先做最新快照备份。")
        steps.insert(2, "API Key 管理与计费边界：Token Plan 个人版 Key 在控制台我的订阅页生成，明文仅生成时显示一次；已配置的 Key 不能直接修改，需删除旧模型配置后重新添加；续费原套餐通常无需重配，重新订阅后需按新套餐重新配置；第三方 API（如 DeepSeek）余额不足需到对应平台充值，阿里云账户余额不能直接支付第三方 API 费用。")
        dispositions.append(dispose({"text": "核对/更换模型 API Key"}, skill_can=False,
                                    reason_code="CREDENTIAL_REDLINE", reason="API Key 属凭据不读取不传输，仅给配置路径"))
        dispositions.append(dispose({"text": "解释 API Key 与计费边界"}, skill_can=True))
        root.update(object="模型/API Key 调用报错", mechanism="401/认证失败多为 BaseURL 与 API Key 不匹配或镜像版本/配置差异；第三方 API 计费独立于阿里云账户", trigger="API Key/模型配置报错", confidence="confirmed")
        safety = ["不得索要或记录完整 API Key/私钥；配置变更前先创建快照；密钥只在官方控制台生成与填写"]
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "api_facts": api_facts,
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
    # 海外 API/出站链路/GA 分支
    if re.search(r"海外\s*API|国外\s*API|境外.*API|全球加速|\bGA\b|跨境.*API|出站.*(?:路由|链路|规则|ACL)", q_all, re.I):
        steps.insert(0, "访问海外 API 超时/延迟高，先在国内与境外节点分别 ping/telnet/curl 目标域名 443，确认是域名解析、端口连通还是 HTTPS/应用层返回码；仅 telnet 端口通不代表 HTTPS 接口可用。")
        steps.insert(1, "同时在轻量控制台与客内检查出站防火墙/安全组是否放行目标 IP 与端口；跨境链路质量受运营商路由影响，阿里云无法单方面控制。全球加速 GA 适用于自有业务域名/API 的加速，通常不适用于访问他人提供的第三方 API；第三方海外 API 可考虑境外中转节点。")
        dispositions.append(dispose({"text": "保障第三方海外 API 跨境链路"}, skill_can=False,
                                    reason_code="EXTERNAL_DEPENDENCY", reason="第三方 API 跨境链路不可由平台单方面保障"))
        dispositions.append(dispose({"text": "解释跨境 API 排查与 GA 边界"}, skill_can=True))
        root.update(object="海外 API 访问与出站链路", mechanism="海外 API 访问受跨境链路/目标端限制；GA 主要面向自有业务域名加速", trigger="海外 API 访问异常", confidence="speculative")
        safety.append("出站规则变更属客内/控制台配置，仅给指引；不得承诺第三方 API 可达性")
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "api_facts": api_facts,
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
    if re.search(r"命令助手|新建命令|保存失败|连接API服务器错误|字节|InvokeId|执行记录", q0, re.I):
        steps.insert(0, "命令助手保存命令失败提示连接API服务器错误：请记录错误码/RequestId、发生时间与截图并提交工单核实；保存失败不代表实例不可见，也不建议改用其他命令擅自重试。")
        steps.insert(1, "直接执行与保存命令的内容长度/配额限制可能不同；38,551 字节能否一次提交需以控制台/接口返回为准，可拆分命令内容或分段执行只读脚本，避免一次性超限。")
        dispositions.append(dispose({"text": "核实命令助手保存失败与限额"}, skill_can=False, agent_can=True,
                                    reason_code="CAPABILITY_INTERNAL_ONLY", reason="命令助手保存失败明细需后台核实"))
        dispositions.append(dispose({"text": "解释命令内容限额与排查步骤"}, skill_can=True))
        root.update(object="轻量应用服务器命令助手保存失败", mechanism="保存命令失败需凭错误码/RequestId核实；内容长度限制与直接执行需区分", trigger="命令助手保存失败")
        safety = ["仅诊断，不重试不代执行；具体命令内容限额以控制台/官方元数据为准。"]
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "api_facts": api_facts,
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
    if re.search(r"解决了吗|是否解决|好了吗|处理好了", q0):
        steps.insert(0, "仅凭当前只读数据无法确认您是否已解决；请用已有 RequestId 和报错信息让专员核对实际鉴权 ARN 与后端策略是否一致，或按最小授权范围复测同一调用并回传最新错误码。")
    elif any(k in q0 for k in ("403", "NoPermission", "RequestId", "RAM", "ImplicitDeny")):
        if "RequestId" in q0 or "已绑定" in q0 or "策略" in q0:
            steps.insert(0, "您已提供 RequestId 与策略信息：请凭该 RequestId 让专员核对实际鉴权 ARN 及文档与后端是否一致；同时核对调用身份、有效策略版本、Action/Resource（实际 ARN）与显式 Deny，暂不必重复做最小权限复测；当前只读数据无法确认是否命中策略，如仍报错请回传最新 RequestId/错误码。")
        else:
            steps.insert(0, "已提供错误码/RequestId 时可直接按 403/NoPermission 排查：核对调用账号/RAM 用户的 Action、Resource（以实际鉴权 ARN 为准）与显式 Deny；建议凭该 RequestId 让专员核对实际鉴权 ARN 及文档与后端是否一致")
            steps.insert(1, "最小权限验证：先用只读最小策略复测同一调用并保留 RequestId；仍报错再转专员核实策略未命中原因")
    steps.append("报错分层：403/NoPermission→RAM 权限（转 console/权限与403）；InvalidParameter→核对官方 API 元数据必填参数；"
                 "SDK 版本/签名错误→升级 SDK 与核对 AccessKey 配置（不索取密钥内容）")
    if re.search(r"云助手命令执行接口|Command|执行命令|命令", q0, re.I):
        steps.append("云助手命令执行接口 授权核对：其鉴权资源是 Command 而不是 Instance（无条件关键字）；403/ImplicitDeny 时核对 RAM 策略的 Action/Resource 是否匹配，策略调整由客户自行操作")
    if me and region and iid:
        inv = client.run("DescribeInvocations", {"RegionId": region, "InstanceId": iid}, region=region)
        if not inv.get("_error"):
            n = inv.get("TotalCount", len(inv.get("Invocations") or []))
            api_facts["invocations"] = {"total": n}
            findings.append(f"云助手命令执行接口 调用记录 TotalCount={n}（只读；分页须取全，单页默认10条会截断）")
            steps.append("查调用输出用 DescribeInvocationResult（Output 双编码自适应＋24KB 截断检测）；按 InvokeId 定位，注意分页命中")
        else:
            unverified.append("调用记录（接口失败：" + str(inv["_error"]) + "）")
    else:
        unverified.append("调用记录（未定位实例/地域，跳过查询）")
    steps.append("云助手命令执行接口 命令长度上限按官方元数据（命令内容参数 上限）；超限须拆分；具体上限以官方文档为准")
    steps.append("风控由系统自动检测、规则保密：不得解释判定细节，给申诉路径")
    guest_probe(steps, cmds, "SDK 版本/依赖/调用日志核查（客户自执行回贴）")
    steps.append("后端调用明细核实属内部能力，转后端（诚实升级）；DescribeCommands 未登记不得默认执行")
    dispositions.append(dispose({"text": "核实后台调用明细"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_INTERNAL_ONLY", reason="后台调用审计内部"))
    dispositions.append(dispose({"text": "解释API与SDK调用排查路径"}, skill_can=True))
    unverified.append("具体报错根因（报错截图＋RequestId 取证）")
    root.update(mechanism="API/SDK 报错按权限/参数/版本分层；调用记录只读核查，明细内部不可查", confidence="speculative")
    safety.append("不索取AccessKey密钥内容；不解释风控判定细节；未登记接口不默认执行")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d], "unverified": unverified,
            "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
