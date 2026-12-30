#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""路由 v2：对象优先两段式。

旧版的结构问题：词法打分 → specificity 手工数排序 → 语义只作**否决** → 派发（带假设派发可绕过）。
  同形动词跨域（卸载/关闭/失败）、specificity 无校准、handoff 前置短路，六类缺陷皆源于此。
v2 倒转判定方向（词法只召回、语义级识别）：
  ① 对象分类（客户在说哪个东西）② 现象分类（对该对象怎么了）③ 对象×现象查表得场景
  ④ 语义层是**决定者**：低置信→澄清 ⑤ handoff 移到**最后**作最终裁定
对象优先天然消歧：「卸载」在对象=客户端时是 access，在对象=漏洞时才是 fixfail。

保留旧版供 A/B 对比；切换须通过目标结论门回归。
"""
import json
import os
import re

from _doc_leg import ownership, REF

with open(os.path.join(REF, "routing-table.json"), encoding="utf-8") as _fh:
    _RT = json.load(_fh)
BUILT = set(_RT["built"])
SUBSCENES = _RT["subscenes"]

# —— ① 对象层：具体功能专名优先于通用词（顺序即优先级）——
OBJECTS = [
    ("web_tamper", r"防篡改|网页防篡改|文件防篡改|篡改防护"),
    ("ransomware", r"防勒索|勒索备份|备份策略|诱饵"),
    ("agent", r"客户端|aegis|AliHips|安骑士|aliyundun|自保护|客户端自保|防护插件|端引擎"),
    ("vuln", r"漏洞|CVE-|KVE-|补丁|php2shell|脏牛|Dirty COW|弱口令"),
    ("threat", r"病毒|木马|勒索病毒|蠕虫|webshell|后门|挖矿|矿池|xmrig|入侵|被攻击|被黑|恶意文件|"
               r"异常登录|异地登录|暴破|暴力破解|告警|安全告警|文件错乱|被复制|肉鸡|对外攻击"),
    ("billing", r"扣费|扣款|扣钱|账单|费用|计费|出账|按量付费|后付费|资源包|代金券|优惠券|退款|退费|减免|"
                r"欠费|续费|储值卡|发票|价格|收费|多少钱|元"),
    ("edition", r"企业版|旗舰版|高级版|防病毒版|免费版|版本|套餐|权益|核数|授权数|配额|台数"),
    ("dataprotect", r"日志|日志分析|投递|备份|快照|恢复|报表|大屏|安全评分|安全报告"),
    ("compliance", r"等保|合规|基线|配置检查|云产品配置|CSPM|镜像扫描|容器|集群|k8s|测评报告|资质"),
    ("access_auth", r"权限|RAM|子账号|NoPermission|Forbidden|AccessKey|AK|API|SDK|接口|接入|跨账号|多云|百度云|腾讯云|华为云"),
    ("capability", r"能不能|能否|是否支持|支持吗|可以吗|怎么算|规则|机制|多久|周期|保留期|在哪|哪里看|入口|怎么找"),
]

# —— ② 现象层 ——
PHENOMENA = [
    ("fix_failed", r"(修复|打补丁).{0,10}(失败|不成功|不了|卡住|卡在|报错)|修复失败|ErrorCode|错误码\s*\d+|暂未适配|未兼容"),
    ("install_uninstall", r"安装|卸载|重装|装不上|卸不掉|无法卸载|无法安装"),
    ("offline", r"离线|掉线|不在线|不生效|失效|没生效|未生效|无法下发|插件.{0,6}在线"),
    ("still_charged", r"(关闭|关了|关掉|停用|退订).{0,24}(仍|还|继续|次日|今天|昨天|后续).{0,16}(扣费|计费|账单|出账|费用|产生)|"
                      r"关闭后仍|关了还|已经关闭.{0,16}(扣|账单|费用)|都关闭了|扣费项目都关闭|T\+1|后续不会再产生|后续还会|不会再产生费用"),
    ("unexpected_charge", r"莫名其妙|不知情|误开通|非预期|超出预期|没有操作过|没记得|没有订购|没买过|谁配置|谁给我开|"
                          r"无明确提示|未使用却|自动扣费|不明扣费|怎么会有|没有开通|未开通|自动开通"),
    ("refund", r"退款|退费|退钱|减免|补偿|代金券|优惠券|能不能退|申请退"),
    ("item_query", r"是什么(费用|东西|扣费|内容)|什么扣费|扣的是什么|计费项|明细|用量|多少钱|帮我看一下|费用问题|扣费异常"),
    ("entry_missing", r"找不到|在哪|哪里关|怎么关|如何关|入口|按钮无反应|无法操作|不显示|看不到|一键关闭"),
    ("advisory_impact", r"通告|公告|是否受影响|有没有影响|是否影响|受影响|要不要处理|需要处理吗|是否需要|帮看|对我们|涉及|"
                        r"修了还|修复后还|还是报|仍然显示|扫描出来还|还是旧的|还是有提示|没有最新的|里没有|检测不到|扫不到|未检出"),
    ("edition_query", r"买哪个|选购|升级版本|版本不够|功能没有|不支持该功能|有没有.{0,6}功能|权益"),
    ("intrusion", r"入侵|被攻击|被黑|中病毒|中毒|勒索|加密了|文件错乱|被复制|全面被|攻击加密"),
    ("alert_judge", r"告警|误报|异常登录|异地登录|暴破|加白|白名单|是不是我自己|是否是我"),
    ("capability_support", r"能不能|能否|是否支持|支持吗|可以吗|限制|上限|最大"),
    ("navigation", r"在哪|哪里看|怎么找|入口|页面|菜单|路径|控制台.{0,6}(看|查|设置)"),
    ("rule_question", r"怎么计费|如何计费|计费规则|多久|周期|保留多久|保留期|是否包含|含不含|收费吗|怎么算|能不能停"),
    ("how_to", r"怎么开启|如何开启|怎么设置|如何设置|怎么安装|如何安装|怎么部署|教我|指导|怎么操作|如何操作"),
]

# —— ③ 对象×现象 → 场景（查表，不打分）——
MAP = {
    ("billing", "still_charged"): "billing/关闭后仍扣费-T+1",
    ("billing", "unexpected_charge"): "billing/不知情开通与自动续费",
    ("billing", "item_query"): "billing/计费项与用量核对",
    ("billing", "refund"): "billing/退费补偿边界",
    ("billing", "entry_missing"): "billing/找不到关闭入口",
    ("edition", "edition_query"): "billing/版本权益不足或选购",
    ("edition", "entry_missing"): "billing/找不到关闭入口",
    ("edition", "still_charged"): "billing/关闭后仍扣费-T+1",
    ("vuln", "advisory_impact"): "vulnerability/应用层漏洞通告解读与自助判定",
    ("vuln", "fix_failed"): "vulnerability/修复失败-错误串指纹",
    ("capability", "capability_support"): "consult/产品能力边界误解",
    ("capability", "rule_question"): "consult/产品能力与机制咨询",
    ("capability", "navigation"): "consult/控制台入口与界面导航",
    ("billing", "rule_question"): "consult/产品能力与机制咨询",
    ("dataprotect", "navigation"): "consult/控制台入口与界面导航",
    ("agent", "navigation"): "consult/控制台入口与界面导航",
}
# 对象→域（未实现场景的诚实兜底用）
OBJ_DOMAIN = {"web_tamper": "dataprotect", "ransomware": "dataprotect", "agent": "access",
              "vuln": "vuln", "threat": "threat", "billing": "billing", "edition": "billing",
              "dataprotect": "dataprotect", "compliance": "compliance", "access_auth": "access",
              "capability": "triage"}
# 真转派家族（对象+现象双条件，避免"攻击/入侵"被宽词误转派）
HANDOFF_FAMILIES = [
    ("mining", r"挖矿|矿池|xmrig|kdevtmpfsi|kinsing", "alibabacloud-mining-attack-diagnosis"),
    ("ak_leak", r"AK泄露|AccessKey泄露|密钥泄露|凭证泄露|AK被盗|异常调用AK", "alibabacloud-ak-leak-incident-response"),
    ("web_tampered", r"网页被篡改|首页被改|暗链|跳转到赌博|博彩跳转|网站被黑|cloaking", "alibabacloud-website-malware-check"),
    ("log_attack", r"CC攻击|http flood|代理池|访问日志分析|nginx日志|iis日志|apache日志", "alibabacloud-web-application-attacks-analysis"),
]


def classify(text, patterns):
    t = (text or "").lower()
    return [name for name, pat in patterns if re.search(pat, t, re.I)]


def handoff_last(text):
    """handoff 后置：只在对象/现象已判、且确属真转派家族时才转派。"""
    t = (text or "").lower()
    for fam, pat, target in HANDOFF_FAMILIES:
        m = re.search(pat, t, re.I)
        if m:
            pre = t[max(0, m.start() - 12):m.start()]
            # 否定语境不算命中（经验"不是挖矿或勒索"曾误转派挖矿技能）
            if re.search(r"(不是|非|无|没有|排除|不属于|并非)\s*$", pre) or any(
                    n in pre for n in ("不是", "并非", "排除", "不属于")):
                continue
            own = ownership()
            req = next((f["required_input"] for f in own["handoff"] if f["target"] == target), None)
            return {"is_handoff": True, "family": fam, "target_skill": target, "required_input": req,
                    "reason": f"症状属『{fam}』家族，线上技能已覆盖，本技能不重复实现",
                    "input_gate": f"转派前须具备：{req}；缺则先澄清"}
    for kw in ownership()["human_boundary"]:
        if kw.lower() in t:
            return {"is_handoff": True, "family": "人工边界", "target_skill": None,
                    "reason": f"{kw} 属人工个案，不得承诺", "disposition": "诚实转接人工"}
    return {"is_handoff": False}


def route_v2(customer_text, first_question=None, evidence_text=None):
    """对象优先两段式。返回与旧版同构的契约字段，另加 object/phenomena/dispatch_basis。"""
    text = (customer_text or "").lower()
    fq = (first_question or customer_text or "").lower()
    ev = (evidence_text or "").lower()
    scope = fq + " " + text + (" " + ev if ev else "")
    objs = classify(scope, OBJECTS)
    phens = classify(scope, PHENOMENA)
    # 主对象＝优先级最高（OBJECTS 顺序）；主现象＝首问命中优先
    obj = objs[0] if objs else None
    fq_phens = classify(fq, PHENOMENA)
    phen = fq_phens[0] if fq_phens else (phens[0] if phens else None)
    # 现象锚定：某些现象本身就决定域，表面名词只是**成因**不是对象。
    # 经验 /RUKGC：文本含"客户端/插件"（成因）但现象是漏洞修复失败 → 对象须为 vuln。
    # 锚定只看**首问**（主意图以首问为准）；全文命中只作兜底，不得抢首问的对象/现象。
    # 经验：全文任何位置出现"扣费"就把 threat 单抢成 billing，是过度锚定。
    allp = set(fq_phens) if fq_phens else set(phens)
    fq_obj = classify(fq, OBJECTS)
    if fq_obj:
        obj = fq_obj[0]
    if "fix_failed" in allp and re.search(r"漏洞|补丁|cve", fq):
        obj = "vuln"; phen = "fix_failed"
    elif allp & {"still_charged", "unexpected_charge", "refund", "item_query"}:
        obj = "billing"
        # 现象优先级：声称已关闭仍扣费 > 泛问计费项（经验  首问两者都有，参考为T+1）
        for p in ("unexpected_charge", "still_charged", "refund", "item_query"):
            if p in allp:
                phen = p
                break
    elif "advisory_impact" in allp and re.search(r"漏洞|cve|通告|公告|php|组件", fq):
        obj = "vuln"; phen = "advisory_impact"

    ho = handoff_last(scope)
    if ho["is_handoff"]:
        return {"pred_scene": "handoff", "domain": "triage", "subscene": None, "built": False,
                "handoff": ho, "object": obj, "phenomena": phens, "dispatch_basis": "handoff_last"}

    scene = MAP.get((obj, phen))
    # 现象兜底：对象明确但现象未匹配 → 用该对象的默认现象
    if not scene and obj:
        for (o, p), s in MAP.items():
            if o == obj and p in phens:
                scene = s
                phen = p
                break
    if scene and scene in BUILT:
        return {"pred_scene": scene, "domain": scene.split("/")[0].replace("vulnerability", "vuln"),
                "subscene": scene, "built": True, "object": obj, "phenomenon": phen,
                "objects": objs, "phenomena": phens, "dispatch_basis": "object_phenomenon_map",
                "confidence": "high" if (obj and phen) else "medium", "handoff": None}
    dom = OBJ_DOMAIN.get(obj) or "triage"
    if obj or phens:
        return {"pred_scene": f"{dom}/未实现子场景", "domain": dom, "subscene": None, "built": False,
                "object": obj, "phenomenon": phen, "objects": objs, "phenomena": phens,
                "dispatch_basis": "object_domain_fallback", "handoff": None,
                "honest": f"对象={obj} 现象={phen} 已收敛到 {dom} 域，但该子场景未实现；给方向＋澄清，不硬答"}
    return {"pred_scene": "triage", "domain": "triage", "subscene": None, "built": False,
            "object": None, "phenomenon": None, "objects": objs, "phenomena": phens,
            "dispatch_basis": "no_object_no_phenomenon", "triage": True, "handoff": None,
            "honest": "对象与现象均未识别：先澄清，不猜域"}
