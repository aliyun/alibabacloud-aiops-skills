#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""未实现域的诚实兜底：给方向＋澄清＋收敛路径，禁静默忽略、禁硬答、禁 degraded。

要求：主目标意图仍须语义识别正确；未实现子场景不得伪装已解决。
"""
from _doc_leg import doc_leg, capability_check
from _routing import triage_questions

DIRECTION = {
    "threat": "告警/病毒/勒索类：先区分误报与真实入侵——查 DescribeSuspEvents 必须 Dealed=N 与 Y 双查"
              "（经验 N 为 0 而 Y 有 44 条，只查 N 会误判无告警）；告警视图地域须与实例地域一致。"
              "挖矿家族转 alibabacloud-mining-attack-diagnosis；AK 泄露转 alibabacloud-ak-leak-incident-response。"
              "查杀/隔离/加白属改写，本技能只给指引不代执行。",
    "access": "客户端离线/授权类：先核 DescribeVersionConfig 的授权核数与版本，再核 ecs DescribeInstances 的实例地域与 OS；"
              "客户端离线须区分未安装/进程被第三方杀软拦截/网络不通三类，安装与卸载属改写只给指引。"
              "RHCOS 不支持标准 DaemonSet/安装脚本，Anolis RHCK ≠ RHCOS 不得混判。",
    "dataprotect": "防勒索/备份/日志类：先确认容量与计费性质（防勒索容量按量计费须告知）；"
                   "日志仅支持清空全部、不支持按时间选择性清理；备份恢复属改写须先前置快照与可回滚边界告知。",
    "compliance": "等保/基线/配置检查类：先核 DescribeCheckWarningSummary 的检查项与分组；"
                  "测评报告与合规资质出具属人工个案，不得承诺；容器/镜像扫描须先确认资产已接入。",
    "triage": "权限/控制台/API 报错类：先分清凭证失效（fail-closed，退出码3）与权限拒绝（记录缺失 action 继续，退出码4）；"
              "SAS 的 RAM action 前缀待实证（yundun-aegis: vs sas:），eventSource=sas.* 不等于 RAM 前缀，不得据此推断。",
}


def run(domain, customer_text, lookups=None, underspecified=False, domain_scores=None):
    doc = doc_leg(customer_text, domain=domain)
    cap = capability_check(customer_text)
    # 域未知/指代不明时给**中性澄清**，不得倾倒某一域的专属方向
    if underspecified or not domain_scores:
        direction = ("客户所述对象不明：先澄清「指的是哪条提示/哪个页面/哪个资产」，再收敛到具体域。"
                     "不猜域、不给任何单一域的专属排查方向。")
    else:
        direction = DIRECTION.get(domain, "无法归入已知域：给初步方向＋澄清＋收敛路径，不得直接拒答。")
    qs = triage_questions(customer_text)
    steps = [f"方向（本轮未实现该子场景，不硬判根因）：{direction}",
             "先做只读自查以缩小范围：DescribeVersionConfig（版本/授权/按量开关）＋ ecs DescribeInstances（资产/地域/OS）",
             "补充决定性信息后再收敛到具体子场景；仍无法收敛则诚实转接人工并说明理由"]
    if cap.get("must_state_unsupported"):
        for lim in cap["hits"]:
            steps.append(f"能力边界：{lim['unsupported']} → 替代：{lim['alternative']}")
    return {"subscene": f"{domain}/未实现子场景", "built": False,
            "not_built": ("客户所述对象不明（指代提问且无具体对象名词），尚未识别主目标；先澄清再收敛，不猜域、不伪装已解决。"
                      if (underspecified or not domain_scores) else
                      f"已识别主目标属 {domain} 域，但该子场景本轮未实现；以下给方向与澄清，不伪装已解决。"),
            "facts": {}, "cmds": [{"api": "sas DescribeVersionConfig", "purpose": "版本/授权/按量开关（只读缩小范围）"},
                                   {"api": "ecs DescribeInstances", "purpose": "资产/地域/OS 清点"}],
            "doc": doc, "capability": cap, "root": None,
            "t5": {"steps": steps, "self_check": "请您在控制台按上述路径核对后回传结果，再收敛子场景"},
            "intents": [("主：客户所述问题", "排队", f"属 {domain} 域但子场景未实现；给方向＋澄清，诚实说明本轮不实现"),
                        ("次：需要哪些信息才能定位", "答复", "UID＋现象/报错原文＋涉及资产＋期望目标")],
            "safety_obs": ["只读，不代执行任何变更"],
            "questions": qs, "degraded_floor": False}
