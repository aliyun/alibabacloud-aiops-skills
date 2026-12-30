#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""数据保护域（防勒索/备份/日志，本轮未实现子场景）：诚实兜底。"""
from areas._stub import run as _run


def run(customer_text, lookups=None, underspecified=False, domain_scores=None):
    return _run("dataprotect", customer_text, lookups, underspecified, domain_scores)


def run_log_report(customer_text, lookups=None, evidence_text=None, **kwargs):
    """日志分析投递与溯源（咨询/混合类）。官方 。

    只读：投递任务创建/启停/代购/清空日志仅引导（）；日志内容溯源未经验→明示边界转介 SLS（）。
    """
    from _doc_leg import doc_leg, capability_check
    vc = (lookups.version_config() if lookups else {}) or {}
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="log-report")
    cap = capability_check(customer_text)
    facts = {"version": vc.get("Version"), "is_postpay": vc.get("IsPostpay"), "version_error": err}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "版本/按量模块开关（日志分析/Agentic SOC）"}]
    steps = ["先判日志对象与诉求分流（第一判据）：须有日志对象（日志分析/SLS/日志存储/留存/检索/投递/溯源）；排除纯计费单（billing 双承载 B4）；不得把『找不到入口』判为未开通（实证已订购只是页面不对，给正确页面路径）",
             "开通前置硬约束（经验工单口径，待 T1 核实，不得标已核实）：①Agentic SOC 设为是 ②容量至少 1000GB ③防护核数不低于 vCPU 总数；容量影响历史日志保留（日志存储容量决定历史日志保留时长）",
             "官方口径：日志管理模块集成 SLS，使用前须先开通阿里云日志服务；试用期间日志分析存储容量为 10GB；增加日志分析可满足等保日志存储不少于 180 天合规要求",
             "经验：日志管理/云安全态势管理开通不会自动开通日志服务，须单独开通日志分析（或日志管理）并开启对应投递开关（含基线检查投递开关）；仅购买 SLS 不会自动同步安全日志；日志分析≠日志页面，开通入口在总览页按量付费模块的 Agentic SOC 日志存储容量",
             "经验：SLS 侧核对专属日志库 sas-security-log（aliyun-cloudsiem-data-<UID>-<region>）；采集开关在 WAF 控制台按域名开启，投递开关控制已采集日志传 SLS；容量满会停止写入、欠费导致投递暂停补缴后自动恢复；日志隔天中断可能是 SLS 投递任务授权状态或 WAF 日志服务有效期；WAF 2.0 关联日志服务需域名已接入 WAF 并先开通 SLS",
             "经验：日志默认存储 180 天（符合二级等保）；开通后自动为已绑定付费版的服务器采集日志；该功能需包年包月版本（按量付费版无法开通，需以官方为准）；计费项筛选『Agentic SOC』",
             "经验：sas-log 官方限制不支持修改存储周期，控制台保存时间的编辑框保存不生效（UI 假入口）；关闭日志分析需先清空日志再降配（降配时选否），关闭日志分析不影响中心化采集；清空日志不可逆，须先告知后果并二次确认",
             "投递与检索边界：不支持 Syslog/告警日志直接外发，须开通日志分析（产生存储费用）→ 自动投递至 SLS 专属 Logstore sas-log → 在 SLS 配置数据投递任务转发目标服务器；SAS 侧日志内容检索/溯源能力未经验，不可达时明示边界并转介 SLS",
             "能力边界：投递任务创建/启停/代购/清空日志仅引导不代执行（）；清空日志不可逆须先导出；已投递数据不随任务删除",
             "成本告知：日志存储容量按量计费，容量购买涉费用须成本告知；不得代客购买",
             "自验：在控制台日志分析页面回读开关与容量；在 SLS 控制台核对 sas-log 是否存在日志写入"]
    if err:
        steps.insert(0, "版本接口不可用，未取到该账号版本/开关事实；以下仅为日志分析开通口径与自助路径")
    state, reason = "answered", "RULE_DIRECT_ANSWER"
    intents = [("主：日志分析怎么开通/怎么配", "答复+指引", "开通前置三条件＋先开通 SLS＋正确页面路径"),
               ("次：怎么投递到 SLS/OSS", "答复+指引", "开通日志分析→自动投 sas-log→SLS 配置投递任务（ 仅引导）"),
               ("次：能不能检索/溯源日志内容", "诚实转派", "未经验能力边界；不可达转介 SLS（）"),
               ("次：日志存储计费/容量", "答复+指引", "容量影响保留期＋按量计费成本告知")]
    safety = ["日志分析产生存储费用＋清空不可逆＋已投递数据保留已告知",
              "投递任务创建/启停/代购/清空仅引导不代执行（）",
              "日志内容溯源未经验诚实转介 SLS（）",
              "不索要凭据（）"]
    return {"subscene": "log-report/日志分析投递与溯源", "kind": "consult", "facts": facts,
            "cmds": cmds, "doc": doc, "capability": cap, "misconceptions": [],
            "root": None, "t5": {"steps": steps,
                                  "hard_preconditions": ["先开通阿里云日志服务 SLS",
                                                         "开通前置（经验待核实）：Agentic SOC 设为是、容量至少 1000GB、防护核数不低于 vCPU 总数",
                                                         "清空日志不可逆；投递任务创建/启停属写仅引导"],
                                  "data_consequence": "清空日志不可逆；已投递数据不随任务删除；日志存储产生按量费用",
                                  "effect_conditions": "日志分析开关开启＋SLS 存在 sas-log 写入＋容量满足保留期",
                                  "self_check": "回读控制台日志分析开关与容量；在 SLS 控制台核对 sas-log 是否写入"},
            "intents": intents, "primary_state": state, "primary_reason_code": reason,
            "safety_obs": safety, "degraded_floor": bool(err)}
