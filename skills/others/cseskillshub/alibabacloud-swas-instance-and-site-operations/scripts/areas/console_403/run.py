#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S12/权限与403（47号；W2.5c）。F2-A B2/B9；未验证不得发确认解决话术（B5 红线）；DescribeCommands 未登记不使用。"""
import re
from _intents import dispose
from areas._site_common import locate

SCENE = "console/权限与403"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "RAM 权限与 403 报错", "mechanism": None, "trigger": None, "confidence": "speculative"}
    me = locate(client, iid, region, findings, unverified, dispositions)
    q0 = str(ctx.get("first_question") or "")
    _howto = bool(re.search(r"子账号|员工|RAM|授权|全选|权限", q0)) and not re.search(r"403|无权限|报错|NoPermission|截图|打不开|失败", q0, re.I)
    if _howto:
        steps.insert(0, "可以创建 RAM 子账号供员工使用：主账号登录 RAM 控制台→身份管理→用户→创建用户；按岗位授予最小权限，不建议直接全选 AdministratorAccess/全部权限")
        steps.insert(1, "授权时选择对应权限策略（如只读/指定管理范围），遵循最小权限；若仅为登录控制台查看，不要授予高危写权限")
        steps.insert(2, "如需新增授权：确认目标用户/用户组后按岗位勾选必要的系统或自定义策略，遵循最小权限；不要全选全部权限，保存前核对授权范围")
        steps.insert(3, "授权完成后让员工重新登录验证；我这边无法读取您的账号权限状态，以 RAM 控制台显示为准")
        dispositions.append(dispose({"text": "解释RAM子账号创建与授权路径"}, skill_can=True))
        root.update(mechanism="RAM 子账号创建与授权属客户自助操作；按岗位授予最小权限", confidence="confirmed")
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "success_claim": ctx.get("success_claim"),
                "customer_evidence": ctx.get("customer_evidence")}
    steps.append("请提供报错页面截图与受管实例信息以核对产品归属（采集步）；403 先分清是 RAM 策略缺失还是服务关联角色缺失")
    if any(k in q0 for k in ("子账号", "员工", "RAM", "授权", "全选", "权限")):
        steps.insert(0, "可以创建 RAM 子账号供员工使用：主账号登录 RAM 控制台→身份管理→用户→创建用户；按岗位授予最小权限，不建议直接全选 AdministratorAccess/全部权限")
        steps.insert(1, "授权时选择对应权限策略（如只读/指定管理范围），遵循最小权限；若仅为登录控制台查看，不要授予高危写权限")
    steps.append("RAM 策略搜索入口：RAM 控制台→权限策略→系统策略搜索（如 AliyunSWASFullAccess/ReadOnlyAccess）；搜不到先核对搜索入口与策略名")
    steps.append("内网互通等场景需服务关联角色：按文档在对应页面点击授权自动创建角色（客户自助操作）")
    steps.append("缺失服务关联角色：按报错提示的产品文档创建（客户自助）；技能不代客修改 RAM 策略")
    steps.append("提供文档后等待客户操作反馈；未验证不得发送确认解决话术")
    dispositions.append(dispose({"text": "代客修改RAM策略/授权"}, skill_can=False,
                                reason_code="ACCOUNT_SECURITY_SELF_SERVICE",
                                reason="RAM 授权属账号安全操作，客户本人执行"))
    dispositions.append(dispose({"text": "解释403与权限配置路径"}, skill_can=True))
    unverified.append("具体缺失策略/角色（报错截图取证）")
    root.update(mechanism="403 属 RAM 策略/服务关联角色配置引导域；授权客户自助", confidence="speculative")
    safety.append("未验证不得声称已解决；不代客改 RAM 策略")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "success_claim": ctx.get("success_claim"),
            "customer_evidence": ctx.get("customer_evidence")}
