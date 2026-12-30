#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S12/验证码与登录控制台（47号；深读 30 单）。账号登录与控制台问题引导；不存储手机号/验证码。"""
import re
from _intents import dispose
from areas._site_common import locate

SCENE = "console/验证码与登录控制台"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "阿里云控制台登录与验证码", "mechanism": None, "trigger": None, "confidence": "speculative"}
    me = locate(client, iid, region, findings, unverified, dispositions)
    q0 = str(ctx.get("first_question") or "")
    q_all = q0 + " " + str(ctx.get("history_text") or "")

    # 域名/备案/退款等误入边界
    if re.search(r"域名.*(?:实名|备案|退款|过户)|备案.*(?:实名|域名)|退掉.*服务器|退款", q_all) and not re.search(
            r"验证码|登录.*(?:失败|不上|控制台)|控制台.*登录|账号.*登录|忘记密码|安全手机", q_all):
        steps.append("您描述的是域名实名/备案或退订计费问题，不属于验证码与登录控制台场景；域名实名与备案请按域名/备案页面提示办理，退订与数据备份请在费用中心退订页核对。")
        dispositions.append(dispose({"text": "域名/备案/退订问题定位"}, skill_can=True,
                                    reason_code="SCENE_BOUNDARY", reason="不属于控制台登录场景"))
        root.update(mechanism="问题属于域名实名/备案或退订计费，不是控制台登录", confidence="confirmed")
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "success_claim": ctx.get("success_claim"),
                "customer_evidence": ctx.get("customer_evidence")}

    # 1) 强制重启/敏感操作验证码收不到
    if re.search(r"验证码|强制重启|收不到.*码|没收.*验证码|邮箱.*验证码|手机.*验证码", q_all):
        steps.append("验证码用于确认敏感操作（如强制重启、修改安全设置等），只会发送到账号绑定的安全手机/邮箱；本技能不会索取或记录验证码，请勿将验证码告知他人。")
        steps.append("若收不到验证码，先核对账号绑定的手机号/邮箱是否仍可用并检查垃圾邮件/拦截；若原手机号或邮箱已不可用，请在阿里云账号管理→安全设置按页面指引更换/申诉，绑定可用邮箱后重试。")
        steps.append("强制重启会中断业务且可能丢失未落盘数据，操作前请先在轻量控制台为所有磁盘创建快照；若只是控制台需要验证码而无法完成，请准备实例信息并联系专员协助处理，不要绕过安全验证。")
        dispositions.append(dispose({"text": "代收/绕过验证码或代操作强制重启"}, skill_can=False,
                                    reason_code="SECURITY_VERIFICATION_REQUIRED", reason="验证码与强制重启需账号本人完成/授权专员处理"))
        dispositions.append(dispose({"text": "解释验证码发送与安全手机更新路径"}, skill_can=True))
        safety.append("不得索要验证码/密码；强制重启前先快照；不得尝试绕过账号安全验证")
        root.update(mechanism="敏感操作验证码发送至绑定手机/邮箱；收不到需核对或更新安全手机/邮箱，无法绕过", confidence="confirmed")

    # 2) 控制台账号登录 vs 服务器远程登录（含 Workbench/VNC）
    if re.search(r"Workbench|远程按钮|VNC|内部错误|目录.*(?:未找到|报错)|Tailscale|远程登录失败|登录\s*WEB\s*UI|弹窗|取址", q_all, re.I):
        steps.append("请先区分阿里云控制台账号登录与服务器系统登录：控制台登录使用阿里云账号，服务器远程使用实例系统账号/密码或密钥；两者账号体系不同。")
        steps.append("若 VNC/控制台远程正常，说明实例本身可连接，问题可能在本地网络或远程方式；Workbench 一键登录需要 22 端口放行且对阿里云 Workbench 服务网段 阿里云 Workbench 官方服务网段放行，防火墙默认拒绝，拒绝 1-65535 全部端口会导致控制台远程也不可用。")
        steps.append("如使用 Tailscale 等组网工具，它可能接管防火墙并占用/冲突 运营商级 NAT 网段与阿里云内网网段冲突，导致 Workbench/云助手异常；请先确认是否存在冲突规则并临时停用后重试；远程排查前先为所有磁盘创建快照。")
        steps.append("若控制台「登录 WEB UI」弹窗卡住：可在实例内验证应用取址脚本是否能返回带地址的结果；应用侧正常而控制台入口仍异常，属于控制台/前端取址问题，保留报错时间与实例信息转专员核实。")
        dispositions.append(dispose({"text": "恢复 Workbench/控制台远程连接"}, skill_can=False, agent_can=True,
                                    reason_code="CAPABILITY_INTERNAL_ONLY", reason="网络/账号侧核实需专员或客户侧排查"))
        dispositions.append(dispose({"text": "解释控制台登录与远程登录边界"}, skill_can=True))
        safety.append("登录服务器排查前先创建快照；不得索要系统密码明文或验证码")
        root.update(mechanism="控制台账号登录与实例远程登录不同；Workbench 需 22 与 阿里云 Workbench 官方服务网段放行，VPN/防火墙冲突可致连接失败", confidence="confirmed")

    # 3) 账号登录风控/异常登录/安全手机不可用
    if re.search(r"异地|风控|账号.*(?:异常|锁定|风险)|安全手机|手机号.*(?:不可用|换了|停用)|账号申诉|登录不上|登录失败|密码错误|忘记密码|找回登录名|看不到.*(?:实例|服务器)|找不到.*(?:实例|服务器)|没有.*订单|订单记录", q_all):
        steps.append("控制台登录异常先核对账号/密码是否正确、是否开启 MFA/二次验证，以及是否在异地/VPN/代理或新设备下触发账号安全校验；常见本地因素包括 VPN、代理、浏览器插件，可换网络/无痕模式对照。")
        steps.append("忘记登录名：在控制台登录页使用“找回登录名”按绑定手机/邮箱找回；忘记密码：走登录页密码重置；安全手机不可用或账号申诉：请通过账号安全页面的申诉入口提交，或联系安全专员处理（请勿在对话中发送完整手机号、验证码或密码）。")
        steps.append("控制台资源按登录账号隔离：看不到实例时请核对当前登录账号、账号下订单记录与顶部地域；无对应日期订单通常说明不是本账号购买，可先切换账号或使用找回登录名入口。")
        steps.append("账号被安全风控限制登录或无法自助解除时，具体判定依据属于账号安全内部信息，本技能无法读取或直接解除；请按登录页提示完成身份验证/申诉，如需专员进一步核实，请提交工单并附上账号信息和报错截图。")
        dispositions = [dispose({"text": "解除账号登录风控/申诉安全手机"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_INTERNAL_ONLY", reason="账号安全判定与申诉需安全专员"),
                        dispose({"text": "解释登录/找回登录名与安全手机路径"}, skill_can=True)]
        safety.append("不存储客户手机号/凭据；不解释风控判定细节；不索要验证码或密码")
        root.update(mechanism="控制台登录异常涉及账号密码/MFA/风控校验；找回登录名、重置密码与安全手机申诉走官方入口", confidence="speculative")
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "success_claim": ctx.get("success_claim"),
                "customer_evidence": ctx.get("customer_evidence")}

    # 4) 控制台打不开/空白/浏览器或地域
    if re.search(r"打不开|空白|白屏|加载|跳转|浏览器|VPN|代理|地域|控制台.*(?:异常|报错|进不去)|登录控制台", q_all, re.I):
        steps.append("控制台打不开或空白先排除本地环境：切换手机热点/其他网络、关闭 VPN/代理、换 Chrome/Edge 或无痕模式、清理缓存与插件后重试；若仅公司网络异常，用手机热点对照。")
        steps.append("轻量控制台按地域展示实例，请确认顶部地域已切到实例所在地域；也可在阿里云 App 登录控制台查看和管理实例。")
        steps.append("若换网络、浏览器和地域后仍无法打开，记录报错页面/时间与账号信息，如需专员进一步核实，请提交工单并附上相关信息。")
        dispositions.append(dispose({"text": "解释控制台打不开的本地排查步骤"}, skill_can=True))
        safety.append("不要让客户在聊天中提供账号密码或验证码")
        root.update(mechanism="控制台空白/打不开多与本地网络、VPN/代理、浏览器缓存或地域选择有关", confidence="speculative")

    if not steps:
        steps.append("风控常见成因：异地登录/换设备/代理VPN/频繁操作（知识口径）；请提供报错截图（采集步）")
        steps.append("建议更换浏览器或无痕模式访问；本地 VPN/代理可先关闭或换网络（如手机热点）对照")
        steps.append("忘记登录名：控制台登录页自助找回入口（知识指引）；实名认证状态按页面提示核对")
        steps.append("安全手机不可用/账号申诉：收集手机号转安全专员处理（技能不存储手机号，仅转述给专员通道）")
    dispositions.append(dispose({"text": "解除登录风控"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_INTERNAL_ONLY", reason="风控判定与解除属账号安全内部能力"))
    dispositions.append(dispose({"text": "解释登录与验证码处置路径"}, skill_can=True))
    unverified.append("风控触发具体原因（内部判定）")
    if not root["mechanism"]:
        root.update(mechanism="登录/验证码问题属账号安全引导域；风控明细内部不可查", confidence="speculative")
    safety.append("不存储客户手机号/凭据；不解释风控判定细节")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "success_claim": ctx.get("success_claim"),
            "customer_evidence": ctx.get("customer_evidence")}
