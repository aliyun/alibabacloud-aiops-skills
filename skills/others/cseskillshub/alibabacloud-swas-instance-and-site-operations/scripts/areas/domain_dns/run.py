#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S11/域名解析（46号；W2.5c）。alidns 只读＋dig 降级；解析修改未实测仅引导。"""
import re
from _intents import dispose
from areas._site_common import locate, alidns_records

SCENE = "domain/域名解析"


def run(client, ctx):
    iid = ctx.get("instance_id"); region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "域名解析指向与配置", "mechanism": None, "trigger": None, "confidence": "speculative"}
    api_facts = {}
    me = locate(client, iid, region, findings, unverified, dispositions)
    pub = me.get("PublicIpAddress") if me else None
    domain = ctx.get("domain") or (ctx.get("facts") or {}).get("domain")
    q0 = str(ctx.get("first_question") or "")
    if re.search(r"绑在其他账号|绑在.*其他账号|A记录.*删除|重新绑.*新服务器|别的账号|不是我的", q0):
        root.update(object="域名跨账号绑定占用", mechanism="删除A记录不会解除域名在原账号/其他账号的绑定占用；需核实域名绑定归属与解绑条件", confidence="confirmed")
        steps = ["删除 A 记录只影响解析，不会解除域名绑定在其他账号/其他产品上的占用；提示已绑定在别的账号而那个账号不是您时，请先不要继续改解析。",
                 "请准备域名、报错页面截图、当前账号与业务归属说明，提交工单由专员核实绑定归属及解绑条件；在归属核实前无法通过 DNS 操作绕过。"]
        dispositions = [dispose({"text": "核实域名跨账号绑定归属与解绑"}, skill_can=False, agent_can=True,
                                reason_code="ACCOUNT_SECURITY_SELF_SERVICE", reason="跨账号绑定归属需后台核实"),
                        dispose({"text": "解释A记录删除与域名绑定占用的区别"}, skill_can=True)]
        safety = ["账号归属核实前不要重复提交/转移，避免影响域名解析与业务。"]
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "api_facts": api_facts,
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
    if domain:
        recs = alidns_records(client, domain)
        if recs.get("_error"):
            unverified.append("解析记录只读核查（alidns 不可用：" + str(recs["_error"]) + "）")
            steps.append(f"请本地执行 dig {domain} / nslookup {domain} 回贴解析结果"
                         + (f"，核对是否指向本实例公网IP {pub}" if pub else ""))
        else:
            ips = recs["ips"]
            api_facts["dns"] = {"domain": domain, "a_records": ips,
                                "matches_instance": (pub in ips) if (pub and ips) else None}
            findings.append(f"域名 {domain} A记录：{', '.join(ips) if ips else '无'}（alidns 只读）")
            if pub and ips and pub not in ips:
                root.update(mechanism="域名解析未指向本实例公网IP，请求未到达该服务器",
                            trigger="解析指向其他资源", confidence="confirmed")
                steps.append("修正解析：云解析控制台改 A 记录指向实例公网IP（解析修改属写操作未实测，仅引导）")
            elif pub and ips and pub in ips:
                findings.append("解析指向与本实例公网IP一致：排除解析指向错误")
    else:
        steps.append("请提供域名以核查解析指向（采集步）")
    steps.append("解析记录添加/修改在云解析控制台操作；记录类型 A/CNAME 按用途选择；生效受 TTL 影响")
    steps.append("域名解析属云解析产品能力；SWAS 侧只读核查指向，修改引导客户自助")
    dispositions.append(dispose({"text": "修改解析记录"}, skill_can=False,
                                reason_code="CHANGE_UNVERIFIED_GUIDE_ONLY", reason="alidns 写未实测仅引导"))
    dispositions.append(dispose({"text": "核查解析指向"}, skill_can=True))
    if not root["mechanism"]:
        root.update(mechanism="解析诉求已受理；指向核查见 findings", confidence="speculative")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
            "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
            "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
