#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""路由 v3（C 方案）：粗粒度可判入口 ＋ 多标签 ＋ 子场景降为入口内分支。

C-1 分离两种用途：87 子场景仍是知识组织单元；路由目标改为「对象×首要诉求」入口。
C-2 billing 6→3 入口：扣费争议 / 停止计费操作 / 退费补偿诉求（一单可同时命中，不再强迫二选一）
C-3 consult 3→1 入口：能力与规则咨询（"误解"是答案属性，不在路由层分）
C-5 根因型子场景移出路由层（降为场景内分支）
多标签：输出 scenes[]（主＋次）意图记录；hop≤1，共享知识直答不计 hop。

C-4（转派边界对）本版不做：跨技能归属需另行评估。
"""
import json
import os
import re

from _doc_leg import REF

with open(os.path.join(REF, "routing-table.json"), encoding="utf-8") as _fh:
    _RT = json.load(_fh)
FINE_BUILT = set(_RT["built"])

# —— 路由入口 → 内含原子场景（知识组织单元不变）——
# 正本已迁到 references/routing-table.json 的 entries（F6-a 启用 C 方案后生产与本模块同读一份）
ENTRIES = _RT["entries"]
# 入口判据正则（首问可观测；对象优先，动作须带宾语）
ENTRY_PAT = [
    ("billing/退费补偿诉求", r"退款|退费|退钱|返还|减免|补偿|代金券|优惠券|能不能退|申请退|费用异议.*退"),
    ("billing/停止计费操作", r"(找不到|不清楚|没有|看不到|不显示).{0,12}(关闭|退订|入口|按钮)|"
                          r"(关闭|退订|停用|取消).{0,10}(入口|在哪|哪里|按钮|找不到|无法|不了)|"
                          r"怎么(关闭|退订|停用|取消)|如何(关闭|退订|停用)|降配|一键关闭|按钮无反应"),
    ("billing/版本权益与选购", r"(免费版|试用|版本|套餐).{0,20}(不支持|无法|需升级|不包含|没有|区别|对比|选购)|"
                          r"需.{0,6}(企业版|旗舰版|防病毒版|高级版)|买哪个|该买|如何升级版本|版本.{0,8}(升级|选购|对比)|"
                          r"权益|核数|授权数|台数|防护时长|配额不够|授权不够"),
    ("billing/扣费争议", r"扣费|扣款|扣钱|账单|出账|计费|费用|收费|多少钱|欠费|资费|涨价|余额|储值卡|"
                      r"莫名其妙|不知情|误开通|非预期|超出预期|没有操作过|没记得|没买过|谁配置|自动扣费|不明扣费|T\+1"),
    ("consult/能力与规则咨询", r"能不能|能否|是否支持|支持吗|可以吗|是否包含|含不含|怎么算|规则|机制|多久|周期|保留期|"
                          r"在哪|哪里看|怎么找|入口|页面|菜单|路径|上限|限制|最大"),
    ("vulnerability/修复失败-错误串指纹", r"(漏洞|补丁).{0,12}(修复|打).{0,10}(失败|不成功|不了|卡住|卡在|报错)|"
                                  r"修复失败|ErrorCode|错误码\s*\d+|暂未适配|未兼容相关内核"),
    ("vulnerability/应用层漏洞通告解读与自助判定", r"通告|公告|是否受影响|有没有影响|是否影响|受影响|要不要处理|需要处理吗|"
                                        r"是否需要|帮看|对我们|涉及|修了还|修复后还|还是报|仍然显示|扫描出来还|还是旧的|"
                                        r"没有最新的|检测不到|扫不到|未检出|CVE-|KVE-"),
]
# 对象层（用于非 billing/consult/vuln 的诚实兜底域）
OBJECTS = [
    ("web_tamper", r"防篡改|网页防篡改|文件防篡改"),
    ("ransomware", r"防勒索|勒索备份|备份策略"),
    ("agent", r"客户端|aegis|AliHips|安骑士|自保护|防护插件"),
    ("threat", r"病毒|木马|勒索病毒|蠕虫|webshell|后门|挖矿|矿池|xmrig|入侵|被攻击|被黑|恶意文件|异常登录|异地登录|暴破|告警|文件错乱|被复制|肉鸡|对外攻击"),
    ("dataprotect", r"日志|投递|备份|快照|恢复|报表|大屏|安全评分|安全报告"),
    ("compliance", r"等保|合规|基线|配置检查|CSPM|镜像扫描|容器|集群|k8s|测评报告|资质"),
    ("access_auth", r"权限|RAM|子账号|NoPermission|Forbidden|AccessKey|AK|API|SDK|接口|接入|跨账号|多云"),
    ("edition", r"企业版|旗舰版|高级版|防病毒版|免费版|版本|套餐|权益|核数|授权数|配额|台数"),
]
OBJ_DOMAIN = {"web_tamper": "dataprotect", "ransomware": "dataprotect", "agent": "access",
              "threat": "threat", "dataprotect": "dataprotect", "compliance": "compliance",
              "access_auth": "access", "edition": "billing"}
HANDOFF_FAMILIES = [
    ("mining", r"挖矿|矿池|xmrig|kdevtmpfsi|kinsing", "alibabacloud-mining-attack-diagnosis"),
    ("ak_leak", r"AK泄露|AccessKey泄露|密钥泄露|凭证泄露|AK被盗|异常调用AK", "alibabacloud-ak-leak-incident-response"),
    ("web_tampered", r"网页被篡改|首页被改|暗链|跳转到赌博|博彩跳转|网站被黑|cloaking", "alibabacloud-website-malware-check"),
    ("log_attack", r"CC攻击|http flood|代理池|访问日志分析|nginx日志|iis日志|apache日志", "alibabacloud-web-application-attacks-analysis"),
]


def _hits(text):
    t = (text or "").lower()
    return [name for name, pat in ENTRY_PAT if re.search(pat, t, re.I)]


def _objects(text):
    t = (text or "").lower()
    return [n for n, p in OBJECTS if re.search(p, t, re.I)]


def _handoff(text):
    t = (text or "").lower()
    for fam, pat, target in HANDOFF_FAMILIES:
        m = re.search(pat, t, re.I)
        if m:
            pre = t[max(0, m.start() - 12):m.start()]
            if re.search(r"(不是|非|无|没有|排除|不属于|并非)\s*$", pre) or any(
                    n in pre for n in ("不是", "并非", "排除", "不属于")):
                continue
            return {"is_handoff": True, "family": fam, "target_skill": target}
    return {"is_handoff": False}


def route_v3(customer_text, first_question=None, evidence_text=None):
    """多标签入口路由。主入口取首问首要诉求；次入口按全文召回（一单两域双承载）。"""
    text = (customer_text or "").lower()
    fq = (first_question or customer_text or "").lower()
    ev = (evidence_text or "").lower()
    fq_hits = _hits(fq)
    all_hits = _hits(fq + " " + text + (" " + ev if ev else ""))
    objs = _objects(fq) or _objects(text + " " + ev)
    ho = _handoff(fq + " " + text)
    # 主入口：首问命中优先；首问无命中则用全文首个
    primary = fq_hits[0] if fq_hits else (all_hits[0] if all_hits else None)
    secondary = [h for h in all_hits if h != primary]
    if primary:
        e = ENTRIES[primary]
        return {"pred_scene": primary, "scenes": [primary] + secondary, "primary": primary,
                "secondary": secondary, "domain": e["domain"], "built": primary in FINE_BUILT or primary.startswith(("billing/", "consult/")),
                "children": e["children"], "objects": objs, "handoff": ho if ho["is_handoff"] else None,
                "dispatch_basis": "entry_multi_label", "multi_label": True,
                "confidence": "high" if fq_hits else "medium"}
    dom = OBJ_DOMAIN.get(objs[0]) if objs else "triage"
    if ho["is_handoff"]:
        return {"pred_scene": "handoff", "scenes": ["handoff"], "primary": "handoff", "secondary": [],
                "domain": "triage", "built": False, "handoff": ho, "objects": objs,
                "dispatch_basis": "handoff_last", "multi_label": True}
    return {"pred_scene": f"{dom}/未实现子场景" if objs else "triage",
            "scenes": [f"{dom}/未实现子场景"] if objs else ["triage"],
            "primary": None, "secondary": [], "domain": dom, "built": False, "objects": objs,
            "handoff": None, "dispatch_basis": "object_domain_fallback", "multi_label": True,
            "honest": f"对象={objs[0] if objs else None} 已收敛到 {dom} 域，子场景未实现；给方向＋澄清"}


# 细粒度目标结论 → 粗入口（评测用；目标结论是细标签，路由是粗入口，须映射后比）
FINE_TO_ENTRY = {}
for _e, _v in ENTRIES.items():
    for _c in _v["children"]:
        FINE_TO_ENTRY[_c] = _e


def entry_of(fine):
    return FINE_TO_ENTRY.get(fine, fine)
