#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S3/跨境与地域访问（38号 B1–B10；W2.4c）。F2-A：B1/B8 知识步不配接口。"""
import re

from _anchors import cite
from _intents import dispose
from areas._perf_common import locate_instance, internal_gap
from areas._connect_common import firewall_verdict
from areas.bandwidth.run import _monitor, _values
from _reply_facts import classify_error, fact_result, instance_fact, monitor_fact_result

SCENE = "bandwidth/跨境与地域访问"


def run(client, ctx):
    iid = ctx.get("instance_id")
    region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs, dispositions = [], [], [], [], [], [], []
    root = {"object": "轻量应用服务器跨境/跨地域访问链路", "mechanism": None, "trigger": None,
            "confidence": "speculative"}
    api_facts = {}
    me, _ = locate_instance(client, iid, region, findings, unverified, dispositions, api_facts=api_facts)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety, "docs": docs,
                "unverified": unverified, "api_facts": api_facts}
    api_facts["instance"] = instance_fact(me, extras=("public_ip",))
    findings.append(f"实例地域 {me.get('RegionId')} / 公网 {me.get('PublicIpAddress')}")
    q = str(ctx.get("first_question") or "")
    facts_ctx = ctx.get("facts") or {}
    pm = re.search(r"\b(?:TCP|UDP)\s+(\d{1,5})\b|端口\s*[:：]?\s*(\d{1,5})", q, re.I)
    port = str(ctx.get("panel_port") or facts_ctx.get("port")
               or ((pm.group(1) or pm.group(2)) if pm else "")).strip()
    if port and iid:
        rules, meta = client.run_paged("ListFirewallRules", {"InstanceId": iid}, region=region,
                                       list_key="FirewallRules")
        if meta.get("complete"):
            fv = firewall_verdict(rules, port, ctx.get("client_cidr"))
            api_facts["firewall"] = {"port": port, "verdict": fv.get("verdict"),
                                     "rule_count": len(rules), "complete": True}
            vt = {"allowed": "已放行", "absent": "未放行",
                  "scoped_out": "有放行规则但源范围未覆盖您的出口 IP",
                  "dropped": "存在拦截规则"}.get(fv.get("verdict"), "状态未知")
            findings.append(f"实例防火墙 {len(rules)} 条（取全），TCP {port} 判定＝{fv.get('verdict')}")
            steps.append(f"实际生效的防火墙规则共 {len(rules)} 条（已取全）：TCP {port} {vt}。")
        else:
            err = str(meta.get("error") or "防火墙清单未取全")
            api_facts["firewall"] = fact_result(classify_error(err), {})
            findings.append(f"防火墙清单未取全：{err}")
            steps.append(f"防火墙规则清单未取全（{err}），无法据此判断 TCP {port} 是否被拦截，请以控制台为准。")
    else:
        steps.append("如需核对防火墙是否拦截，请提供具体端口（如 TCP 2053）；云侧防火墙可只读核查，OS 内部防火墙需在实例内自查。")
    ddos = me.get("DdosStatus") or ""
    if not ddos:
        for na in (me.get("NetworkAttributes") or []):
            if isinstance(na, dict) and na.get("PublicIpDdosStatus"):
                ddos = na.get("PublicIpDdosStatus")
                break
    steps.insert(0, (("DDoS 状态 %s。" % ddos) if ddos else "")
                 + "IP 封禁/黑洞/清洗/来源限制无公开明细，需专员核实。可转网络工程师进一步定位。"
                 "仅部分网络可达，不能确认 IP 被封；恢复可先换网络/本地VPN，换IP需退订重购/迁移ECS。")
    spec = me.get("ResourceSpec") or {}
    d_out, pts_out = _monitor(client, iid, "VPC_PUBLICIP_INTERNETOUT_RATE", region)
    vals = _values(pts_out)
    mfields = {"out_bw_peak_mbps": round(max(vals) / 1e6, 2)} if vals else {}
    merrs = [d_out.get("_error")] if isinstance(d_out, dict) and d_out.get("_error") else []
    api_facts["monitor"] = monitor_fact_result(mfields, merrs)
    if vals and spec.get("Bandwidth"):
        findings.append(f"近24h出网带宽峰值 {round(max(vals)/1e6,2)} Mbps / 套餐峰值 {spec.get('Bandwidth')} Mbps")
    steps.append("共享带宽资源争抢规则：峰值是上限、不作为业务承诺指标；高峰争抢可能受限丢包（官方口径，知识直答）")
    docs.append(cite("K-BW-2"))
    docs.append(cite("K-BW-1"))
    steps.append("跨境链路质量/入网限速无公开接口可验：境外实例访问内地（或反向）慢须诚实转后端网络专员，不得硬判根因")
    unverified.append("跨境链路质量与入网限速（无公开接口）")
    dispositions.append(dispose({"text": "核查跨境链路质量"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_NO_PUBLIC_API",
                                reason="跨境链路无公开接口，后端网络专员核实"))
    steps.append("请客户在服务器内部测速并与本地对照（固定文件＋多时段），回贴证据")
    steps.append("强保障诉求官方推荐固定公网带宽计费的 ECS；其他境外地域体验差异属链路客观属性")
    steps.append("五天无理由全额退订为每用户每产品每自然年一台（知识直答）；退款资格无公开试算接口，以退订页实时判定为准")
    docs.append(cite("K-REFUND-1"))
    dispositions.append(dispose({"text": "退订重购换地域"}, skill_can=False,
                                reason_code="COMMERCIAL_IRREVERSIBLE",
                                reason="退订属金融动作仅引导；地域不支持直接变更"))
    docs.append(cite("K-REGION-1"))
    internal_gap(steps, dispositions, unverified, "公网IP带宽后台核查")
    dispositions.append(dispose({"text": "解释跨境访问与地域口径"}, skill_can=True))
    if not root["mechanism"]:
        root.update(mechanism="跨境/跨地域访问慢根因待证据归因；链路质量无公开接口须后端核实",
                    confidence="speculative")
    safety.append("不得硬判跨境链路根因；不得承诺解除时间或可退金额")
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
            "cmds": cmds, "dispositions": dispositions, "safety": safety,
            "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
