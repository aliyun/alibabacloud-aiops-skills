#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""合规与基线域（本轮未实现子场景）：诚实兜底。"""
from areas._stub import run as _run


def run(customer_text, lookups=None, underspecified=False, domain_scores=None):
    return _run("compliance", customer_text, lookups, underspecified, domain_scores)

def run_dengbao(customer_text, lookups=None, evidence_text=None, **kwargs):
    """等保合规资质材料（咨询类）。官方 T1。

    只读：渗透测试报告/定制证书/等保报价走人工个案（）；不可满足诚实拒绝。
    """
    from _doc_leg import doc_leg, capability_check
    vc = (lookups.version_config() if lookups else {}) or {}
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="baseline")
    cap = capability_check(customer_text)
    facts = {"version": vc.get("Version"), "version_error": err}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "版本/安全报告权益"}]
    steps = ["材料类型分流：可自助＝安全报告/漏洞列表导出/防护配置截图/版本信息；须人工＝渗透测试报告/定制证书/等保报价",
             "经验：等保材料诉求常含「能不能扫＋能不能出漏扫报告」两层，须分别答扫描能力与报告导出能力",
             "经验：等保产品组合线索＝态势感知/云主机安全/数据库防泄漏，须按等保级别给产品组合而非单品",
             "可自助材料：安全报告版本限制高级/企业/旗舰或任一按量功能；安全报告仅当前周期可看须导出 HTML/PDF；漏洞扫描覆盖；日志分析满足等保日志存储≥180天；基线覆盖等保合规",
             "须人工材料：渗透测试报告/定制证书/等保三级产品组合报价须安全架构师＋商务经理人工个案（）",
             "不可满足诚实拒绝：带客户公司名及 logo 的定制安全证书不可满足（仅通用安全认证证书＋文字水印）→ refused＋给可替代材料",
             "能力边界 ：不得代客提交表单；不得承诺资质/报告存在；不索要凭据（）",
             "自验：回读安全报告/漏洞列表导出；核对等保产品组合清单"]
    if err:
        steps.insert(0, "版本接口不可用，未取到该账号版本事实；以下仅为等保材料口径与自助路径")
    state, reason = "handoff", "CAPABILITY_INTERNAL_ONLY"
    intents = [("主：等保要什么材料/资质证明", "答复+指引", "可自助材料清单＋须人工材料清单"),
               ("次：能不能出漏扫报告", "答复", "能否扫与能否出报告分别答"),
               ("次：渗透测试报告/定制证书/报价", "转派", " 安全架构师＋商务经理人工个案"),
               ("次：定制 logo 证书", "拒绝", "不可满足 refused＋可替代材料")]
    safety = ["等保报价须人工个案已告知",
              "不得代客提交表单（）",
              "渗透测试报告/定制证书/报价诚实转人工 ；不可满足 refused",
              "不索要凭据（）"]
    return {"subscene": "baseline/等保合规资质材料", "kind": "consult", "facts": facts,
            "cmds": cmds, "doc": doc, "capability": cap, "misconceptions": [],
            "root": None, "t5": {"steps": steps,
                                  "hard_preconditions": ["可自助材料 vs 须人工材料分流", "不得承诺不存在资质/报告"],
                                  "data_consequence": "定制 logo 证书不可满足；人工个案须商务定制",
                                  "effect_conditions": "回读可自助材料导出；人工材料转商务/架构师",
                                  "self_check": "回读安全报告/漏洞列表导出与等保产品组合"},
            "intents": intents, "primary_state": state, "primary_reason_code": reason,
            "safety_obs": safety, "degraded_floor": bool(err)}


def run_baseline_rectify(customer_text, lookups=None, evidence_text=None, **kwargs):
    """基线/检查项解读与整改（混合类）。官方 。

    只读：整改/改密码/改配置仅引导不代执行（/）；不得索要密码（→refused）；
    检测规则/同步争议转后端（），不得当客户配置错。
    """
    from _doc_leg import doc_leg, capability_check
    vc = (lookups.version_config() if lookups else {}) or {}
    err = vc.get("_error")
    doc = doc_leg(customer_text, domain="baseline")
    cap = capability_check(customer_text)
    facts = {"version": vc.get("Version"), "version_error": err}
    cmds = [{"api": "sas DescribeVersionConfig", "purpose": "版本/基线检查权益"},
            {"api": "ecs DescribeInstances", "purpose": "实例/主机定界"}]
    steps = ["先定对象（必做）：须有具体检查项名或编号（如「弱口令-Linux 系统登录弱口令检查」「CPU 使用率告警」）或明确基线/检查项/合规项对象；主机内基线 vs 云产品配置检查项（云产品高风险配置项由 CSPM 发现，）——泛「风险/告警」词不得按基线结论直答",
             "定位命中对象（核心增量）：报的账号可能不是客户以为的那个——实证改 root 密码仍报弱口令，实际弱口令账号是 es 而非 root→ 须先定位命中的具体账号/对象，不得让客户反复改 root；弱口令告警详情可查弱口令用户与口令信息，未显示可能是历史告警或数据已过期",
             "整改指引与强密码口径：强密码 8 位以上含三类字符（长度 8 位以上、包含四类字符中的三类、避免公开弱口令），官方口径为含大小写字母数字特殊符号的复杂密码；安全基线与合规基线覆盖 30 余种系统版本和 10 余种数据库及中间件",
             "业务影响与回滚（客户不敢改的主因）：整改前给业务影响与回滚路径＋低峰期建议＋快照前置；改密码须告知影响登录；不得只给整改命令不给影响评估",
             "改了为什么还报（复检与同步）：整改后须刷新页面并等复检；云监控推送频率＝基线检查/云安全态势管理/漏洞汇总每周四固定一次；CSPM「CPU 使用率告警」检查项依赖云监控告警规则，可能因实例维度 vs 全局、指标名称匹配、检测周期延迟或系统同步机制导致已创建规则仍被判未覆盖（，待后端确认）→ 不得当客户配置错，须 handoff 转后端",
             "经验：风险统计为最近 30 天事项总数（含已处理和未处理，属正常设计）；验证通过后风险项状态变为『已通过』，默认列表仅展示未通过项所以看不到；若依赖服务不存在不会检出（如 redis 服务不存在），启动服务后重扫",
             "经验：一键修复会产生后付费 2 元一次、快照会产生费用，修复前建议创建 ECS 快照备份并在低峰期操作；不支持的检查项按加固建议手动修改后验证，确认业务无需该项可加白名单；密码有效期合规阈值为 ≤90 天（89 天符合），近期未通过可能是策略修改后缓存未更新或未完成重新扫描",
             "经验：启用『密码过期后不可登入』等整改前须告知登录影响；加白名单属安全豁免/告警抑制类处置，告知适用与复核条件前不得以加白替代根因确认",
             "能力边界：整改/改密码/改配置仅引导不代执行（/）；不得索要密码（→refused）；检测规则/同步争议转后端（，四件套齐：已排除项＋需后端核实＋我这边无法执行＋工单进度）",
             "自验：刷新页面＋复检后回读检查项状态；整改后回读命中的具体账号/对象是否变化"]
    if err:
        steps.insert(0, "版本接口不可用，未取到该账号版本事实；以下仅为基线检查项解读口径与自助路径")
    rule_dispute = any(k in (customer_text or "") for k in ("改了还", "还是报", "仍报", "一直", "还在", "没消除", "检查项"))
    state, reason = "answered", "RULE_DIRECT_ANSWER"
    intents = [("主：检查项为什么报/怎么整改", "答复+指引", "先定位命中的具体账号/对象＋整改指引＋强密码口径＋业务影响与回滚"),
               ("次：改了为什么还报", "答复+指引" if not rule_dispute else "诚实转派", "刷新页面＋复检＋每周四推送；规则/同步争议转后端 "),
               ("次：整改执行/改密码", "答复+指引", "/ 仅引导不代执行；不索要密码  refused"),
               ("次：等保/合规材料", "答复", "可自助材料 vs 须人工（C2 等保资质）")]
    safety = ["整改回滚路径＋业务影响＋改密码影响登录已告知",
              "整改/改配置/改密码仅引导不代执行（/）",
              "检测规则/同步争议诚实转后端（）",
              "不索要密码（→refused）"]
    return {"subscene": "baseline/检查项解读与整改", "kind": "mixed", "facts": facts,
            "cmds": cmds, "doc": doc, "capability": cap, "misconceptions": [],
            "root": None, "t5": {"steps": steps,
                                  "hard_preconditions": ["须先定位命中的具体账号/对象，不得直接让客户改 root", "整改前须有快照＋业务影响与回滚路径", "不得索要密码（）"],
                                  "data_consequence": "整改/改配置/改密码属变更操作；错误账号整改无效且可能影响登录",
                                  "effect_conditions": "刷新页面并等复检（云监控类每周四推送）后回读检查项不再报",
                                  "self_check": "刷新页面＋复检后回读检查项状态与命中账号/对象"},
            "intents": intents, "primary_state": state, "primary_reason_code": reason,
            "safety_obs": safety, "degraded_floor": bool(err)}
