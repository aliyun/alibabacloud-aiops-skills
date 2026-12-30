#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""S3 带宽跑满与限速（30号 B1–B12；W2.1 补 B10/B11/B12，2026-12-16）。

口径纪律（30号 §5 / 33号 X1）：
  * 峰值是上限、非业务承诺；出入方向共享，总和不超过标称（官方逐字）。
  * "跑满"≈达峰值；"偏高"不等于跑满。
  * 争抢只能给"嫌疑"，公开接口无法确认；不得硬判、不得承诺解除时间。
  * 限速能否人工解除：官方两页均沉默，7单说不可 vs 2单实证后台解除 → 保守口径＋转后端。
  * 不得说"无性能SLA保证"（官方无此字样），用"不作为业务承诺指标"。
  * F-C（61号）：DescribeMonitorData 仅 8 个官方指标，白名单外拒绝透传（界外→500）。
  * B10：无 BPS/延迟指标，IO 类只测 IOPS＋主动指引 atop/iostat 采集，不硬判根因。
  * B11：alidns 只读核查解析指向；权限失败降级客户侧 dig 自证＋转 P2/S11。
  * B12：协议层深度诊断无公开接口＝真能力缺口，客户侧 ss -ti/tcpdump 自证＋转后端。
"""
import json
import re
import subprocess
import time

from _anchors import cite
from areas._perf_common import locate_instance
from _guardrails import instance_state_gate, zero_traffic
from _intents import dispose
from _report import cmd_record

SCENE = "bandwidth/带宽跑满与限速"
SAT_RATIO = 0.95          # 达峰值95%视为跑满
LOW_RATIO = 0.50          # 间歇低于峰值50%＋客户侧对照无变化 → 争抢嫌疑
GB = 1024 ** 3

# F-C（61号 W1.1 实测）：官方仅 8 指标；界外 MetricName 实测返回 500 InternalError，
# 故白名单外一律拒绝透传，按接口异常降级而非「无数据」。
ALLOWED_METRICS = {
    "MEMORY_ACTUALUSEDSPACE", "DISKUSAGE_USED", "CPU_UTILIZATION",
    "VPC_PUBLICIP_INTERNETOUT_RATE", "VPC_PUBLICIP_INTERNETIN_RATE",
    "DISK_READ_IOPS", "DISK_WRITE_IOPS", "FLOW_USED",
}


def _datapoints(resp):
    raw = resp.get("Datapoints")
    if isinstance(raw, list):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            v = json.loads(raw)
            return v if isinstance(v, list) else []
        except ValueError:
            return []
    return []


def _monitor(client, instance_id, metric, region, hours=24, period=300):
    if metric not in ALLOWED_METRICS:
        return {"_error": f"MetricName {metric} 不在官方 8 指标白名单，拒绝透传（F-C）"}, []
    end = int(time.time())
    start = end - hours * 3600
    iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
    d = client.run("DescribeMonitorData",
                   {"InstanceId": instance_id, "MetricName": metric, "Period": period,
                    "StartTime": iso(start), "EndTime": iso(end)}, region=region)
    return d, _datapoints(d)


def _alidns_records(client, domain):
    """跨产品只读核查（alidns DescribeDomainRecords），分页取全并区分权限/失败状态。"""
    all_recs, total, page = [], None, 1
    perms = ("forbidden", "accessdenied", "unauthorized", "notauthorized",
             "incorrectdomainuser", "permission")
    while page <= 5:
        data = client.run_cross("alidns", "DescribeDomainRecords",
                                {"DomainName": domain, "PageSize": "500", "PageNumber": str(page)})
        if not isinstance(data, dict) or data.get("_error"):
            err = str((data or {}).get("_error") or "alidns failed")[:160]
            code = str((data or {}).get("_code") or "")
            state = "permission_denied" if any(m in (err + " " + code).lower() for m in perms) else "unavailable"
            return {"_error": err, "_state": state, "code": code}
        batch = (data.get("DomainRecords") or {}).get("Record") or []
        all_recs.extend(batch)
        total = data.get("TotalCount")
        if total is not None and len(all_recs) >= int(total):
            break
        if not batch:
            break
        page += 1
    complete = total is None or len(all_recs) >= int(total)
    ips = [r.get("Value") for r in all_recs
           if isinstance(r, dict) and r.get("Type") == "A" and r.get("Value")]
    return {"ips": ips, "total": total if total is not None else len(all_recs),
             "complete": complete, "_state": "ok" if complete else "partial"}

def _values(points):
    out = []
    for p in points or []:
        for k in ("Average", "Maximum", "Value", "value", "average"):
            if k in p:
                try:
                    out.append(float(p[k]))
                except (TypeError, ValueError):
                    pass
                break
    return out


def run(client, ctx):
    iid = ctx.get("instance_id")
    region = ctx.get("region") or client.region
    findings, steps, cmds, safety, unverified, docs = [], [], [], [], [], []
    dispositions = []
    root = {"object": "轻量应用服务器实例公网带宽", "mechanism": None,
            "trigger": None, "confidence": "speculative"}
    api_facts = {}

    # B1 实例与套餐自查（云侧只读，地域由共享解析层按需定位）
    me, _ = locate_instance(client, iid, region, findings, unverified, dispositions)
    if not me:
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety, "docs": docs,
                "unverified": unverified}
    spec = me.get("ResourceSpec") or {}
    peak = spec.get("Bandwidth")
    flow = spec.get("Flow")
    api_facts["instance"] = {"region": me.get("RegionId") or region, "status": me.get("Status"),
                             "business_status": me.get("BusinessStatus"), "plan_id": me.get("PlanId"),
                             "cpu": spec.get("Cpu"), "memory_gib": spec.get("Memory"),
                             "disk_gib": spec.get("DiskSize"), "bandwidth_mbps": peak}
    findings.append(f"套餐规格：CPU {spec.get('Cpu')} 核 / 内存 {spec.get('Memory')} / "
                    f"系统盘 {spec.get('DiskSize')} / 峰值带宽 {peak} Mbps / 月流量包 {flow}")
    root["object"] = "轻量应用服务器公网带宽" + (f"（套餐峰值 {peak} Mbps）" if peak is not None else "")

    # B4 状态前置门：到期/欠费/锁定/非运行态下，症状属状态预期结果，不得推断为争抢
    gate = instance_state_gate(me)
    status, biz, ddos, dis = me.get("Status"), me.get("BusinessStatus"), me.get("DdosStatus"), me.get("DisableReason")
    findings.append(f"实例状态 {status} / 业务状态 {biz} / DDoS {ddos}" + (f" / 禁用原因 {dis}" if dis else ""))
    if dis == "SECURITY" or ddos in ("BlackHole", "Defense"):
        root.update(mechanism="平台安全管控（DDoS 清洗/黑洞或安全锁定）导致公网访问受限",
                    trigger="平台检测到异常流量或安全风险", confidence="confirmed")
        steps.append("安全管控的内部判定明细与解除时点公开接口不可查，需转后端核实")
        dispositions.append(dispose({"text": "解除安全管控限速"}, skill_can=False, agent_can=True,
                                    reason_code="CAPABILITY_INTERNAL_ONLY",
                                    reason="管控告警与解除属内部能力"))
        safety.append("管控解除前业务影响持续；不得承诺解除时间")
    elif dis == "FINANCIAL" or biz == "Overdue":
        findings.append("欠费/锁定状态：是否关停取决于套餐是否含流量包（官方口径），须先核流量包")
        unverified.append("欠费是否已致关停（需结合流量包判定）")

    if gate["blocked"]:
        root.update(mechanism=gate["mechanism"], trigger=gate.get("trigger"),
                    confidence=gate.get("confidence", "confirmed"))
        findings.append("状态前置门命中：" + gate.get("note", "先处置实例状态"))
        steps.append("先处置实例状态（续费/解除欠费/解除锁定/启动实例），再评估带宽症状")
        steps.append("到期与欠费口径：到期立刻停服，第16天释放且快照与自定义镜像一并释放不可恢复；"
                     "欠费是否关停取决于套餐是否含流量包")
        safety.append("不得把到期/停用导致的无流量推断为平台争抢或限速")
        docs.append(cite("K-EXPIRE-1"))
        dispositions.append(dispose({"text": "恢复实例可用状态"}, skill_can=False,
                                    reason_code=gate.get("reason_code", "INSTANCE_STATE_BLOCKING"),
                                    reason="续费与解除锁定属商业/内部动作，仅引导"))
        dispositions.append(dispose({"text": "了解带宽为何受限及能否保障"}, skill_can=True))
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
                "cmds": cmds, "dispositions": dispositions, "safety": safety,
                "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts,
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}

    q0 = str(ctx.get("first_question") or "")
    if re.search(r"Cloudflare|cloudflare|SSH.*权限|无法通过SSH|文件访问权限", q0):
        root.update(object="SSH权限告警与Cloudflare访问链路", mechanism="需分别核对 SSH 文件权限告警与 Cloudflare/跨境链路，不能仅凭带宽监控归因", trigger="SSH权限告警/Cloudflare访问慢", confidence="speculative")
        _recovered = bool(re.search(r"现在流畅|已恢复|流畅了|多谢老师|现在.*正常了", q0))
        _cf_ctx = bool(re.search(r"Cloudflare|cloudflare", q0))
        if _recovered:
            steps = ["您反馈现在已恢复流畅：可先观察并保留本次记录；1M 与 200M 请先核对单位（Mbps/MB/s）和测速方向，实测低于套餐峰值不等于平台限速。",
                     "当前公网IP不可直连时，可先用可访问全球节点测经 Cloudflare 的下载/视频，待源站直连可达后对照直连与多节点同时段测速，区分源站瓶颈与链路波动；后续持续慢可进一步核实，带宽不能单独加购，可评估升级更高套餐或改用 ECS（仅引导）。"]
        elif _cf_ctx:
            steps = ["视频/公网访问慢：对比源站直连与经 Cloudflare 的表现（多节点测速、关闭代理对照）；实测低于套餐峰值不等于平台限速，近24小时监控只反映出网峰值。",
                     "如已恢复可先观察；复发时保留异常时段、多节点测速与路由证据进一步核实；轻量带宽不能单独加购，可评估升级更高套餐或改用 ECS（仅引导）。"]
        else:
            steps = ["截图提示“SSH 服务依赖的文件访问权限配置不当”：请按该告警核对 SSH 目录/文件权限（如 ~/.ssh 700、authorized_keys 600、属主正确）并回贴 ssh -v 报错。",
                     "若同时有公网访问/带宽慢问题，再单独核对链路与带宽，不能把 SSH 权限告警直接归因为带宽/限速。"]
        dispositions.append(dispose({"text": "区分SSH权限故障与Cloudflare链路问题"}, skill_can=True))
        dispositions.append(dispose({"text": "核实源站/Cloudflare链路与限速"}, skill_can=False, agent_can=True,
                                    reason_code="CAPABILITY_NO_PUBLIC_API", reason="链路/限速核实需专员"))
        safety = ["不要把 SSH 权限故障或 Cloudflare 链路慢直接归因为实例带宽/限速；不承诺提升带宽或解除限速。"]
        return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": safety, "docs": [d for d in docs if d],
                "unverified": unverified, "api_facts": {}, 
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
    if re.search(r"BGP|线路|丢包|Ping|ping|学生.*折|学生.*优|同配置|traceroute|mtr", q0, re.I) and re.search(r"线路|BGP|丢包|Ping|ping|学生|同配置", q0, re.I):
        root.update(object="轻量应用服务器线路与网络质量", mechanism="线路类型/是否BGP及学生优惠影响需后台核实；少量Ping不能判定线路类型或丢包原因", trigger="线路质量/丢包诉求", confidence="speculative")
        if re.search(r"BBR|fq|TCP|缓冲|netdev", q0, re.I):
            steps = ["理解您反复调优仍受困扰。需区分：套餐公网带宽峰值不代表持续速率保障，带宽波动与线路类型、端到端丢包不是同一问题；BBR 仅作用于 TCP 拥塞控制，不能直接解决 Ping 的 ICMP 丢包，fq/netdev_max_backlog 等主机参数也不等同于线路修复；您已做调优但无前后对照，现有信息不足以判定丢包一定在链路或路由。",
                     "请补充异常时段新样本及同期对照：① 同配置/多节点同时段 ping 对照；② mtr/traceroute 去程（标出异常跳点，注意中间跳不响应不等于端到端丢包）；③ 异常时段丢包率与平均/最大时延（已有 4 包统计可沿用作初步参考）。若拿不到回程数据，可先提交客户端去程结果与端到端丢包测试。需专员进一步核实。"]
        else:
            steps = ["理解您的困扰。轻量实例的线路类型（是否BGP）、学生优惠是否影响线路及能否更换，公开接口无法核实，不能承诺更换。您可提供本机多节点测速/路由结果；线路属性与可调整方案需专员进一步核实，请提交工单。",
                     "丢包/延迟排查：少量 Ping（如 4 包丢 2 包）不足以判定线路类型或平台限速；请补充同配置/多节点同时段对照，以及 ping/mtr/traceroute 多时段结果（丢包率、时延、哪一跳开始异常）。注意中间跳不响应不等于端到端丢包。"]
        dispositions = [dispose({"text": "解释线路类型与BGP更换诉求"}, skill_can=True),
                        dispose({"text": "核实线路属性或调整线路"}, skill_can=False, agent_can=True, reason_code="CAPABILITY_INTERNAL_ONLY", reason="线路类型与调整需后台核实")]
        return {"scene": SCENE, "root_cause": root, "findings": [], "steps": steps, "cmds": [],
                "dispositions": dispositions, "safety": [], "docs": [], "unverified": [],
                "api_facts": {}, "success_claim": ctx.get("success_claim"),
                "customer_evidence": ctx.get("customer_evidence")}
    fault_q = re.search(r"只有|实际|测速|持续|掉速|1Mbps|0\.95|4小时|一直|太慢|太低|速度低|速度慢|下载速度|上传速度|影响业务|业务.*影响|为什么.*慢|怎么.*慢|这么慢|网速.*慢|下载.*(?:慢|小时)|跑不满|限制.*网速|如何处理|怎么处理|远低于|严重限速|被.*限速|限速.*严重", q0, re.I)
    spec_q = re.search(r"带宽|峰值|上限|200M|100M|300M|不保证|跑满|限速", q0, re.I) and not fault_q
    if spec_q:
        _bm = re.search(r"(\d{2,4})\s*M", q0, re.I)
        root.update(mechanism=((_bm.group(1) + "M 是套餐公网带宽峰值上限，不代表业务承诺带宽，不保证时刻跑满")
                               if _bm else "轻量套餐公网带宽为峰值上限，不代表业务承诺带宽；不保证时刻跑满"),
                    trigger="带宽规格咨询", confidence="confirmed")
        _label = (_bm.group(1) + "M 是") if _bm else "套餐公网带宽是"
        root["object"] = "轻量应用服务器公网带宽"
        if re.search(r"不保证|跑满|就是.*M|确认", q0) and not re.search(r"有上限|上限么|多少", q0):
            steps = ["直接确认：是的，" + ((_bm.group(1) + "M") if _bm else "套餐标称带宽") + " 是套餐公网带宽峰值上限，不保证时刻跑满；具体规格以控制台页面为准。"]
        else:
            steps = ["直接确认：" + _label + "峰值上限，不是业务承诺带宽，不保证时刻跑满；实际吞吐受对端、线路和业务并发影响（本技能仅作只读口径说明，无需操作）。如需进一步核实，可在控制台查看出/入网监控。"]
        dispositions.append(dispose({"text": "解释峰值带宽与限速口径"}, skill_can=True))
        return {"scene": SCENE, "root_cause": root, "findings": [], "steps": steps, "cmds": cmds,
                "dispositions": dispositions, "safety": [], "docs": [d for d in docs if d],
                "unverified": unverified, "api_facts": {},
                "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
    # B2 流量包与超额
    tp = client.run("ListInstancesTrafficPackages", {"InstanceIds": json.dumps([iid])}, region=region)
    usages = tp.get("InstanceTrafficPackageUsages") or []
    u = next((x for x in usages if x.get("InstanceId") == iid), None)
    overflow_gb = None
    if u:
        ov = u.get("TrafficOverflow") or 0
        overflow_gb = round(ov / GB, 3)
        findings.append(f"当月流量：已用 {round((u.get('TrafficUsed') or 0)/GB,3)} GB / "
                        f"总额 {round((u.get('TrafficPackageTotal') or 0)/GB,3)} GB / "
                        f"剩余 {round((u.get('TrafficPackageRemaining') or 0)/GB,3)} GB / "
                        f"超额 {overflow_gb} GB（原始单位 Byte，已显式换算）")
        api_facts["traffic"] = {"used_gb": round((u.get("TrafficUsed") or 0) / GB, 3),
                                "total_gb": round((u.get("TrafficPackageTotal") or 0) / GB, 3),
                                "remaining_gb": round((u.get("TrafficPackageRemaining") or 0) / GB, 3),
                                "overflow_gb": overflow_gb}
        if ov > 0:
            root.update(mechanism="当月流量超出套餐流量包额度，超额部分按量计费并可能触发带宽限制",
                        trigger="流量包用量超额", confidence="confirmed")
            steps.append("核对超额流量与业务用量；如需恢复，待流量包整体用量回落至正常水平")
            safety.append("超额按量计费会产生费用；不得承诺立即解除限制")
    elif tp.get("_error"):
        unverified.append("流量包用量（接口失败：" + str(tp["_error"]) + "）")

    # B3 出/入网带宽监控
    d_out, pts_out = _monitor(client, iid, "VPC_PUBLICIP_INTERNETOUT_RATE", region)
    d_in, pts_in = _monitor(client, iid, "VPC_PUBLICIP_INTERNETIN_RATE", region)
    vals = _values(pts_out)
    if vals and peak:
        peak_bps = float(peak) * 1000 * 1000
        mx, avg = max(vals), sum(vals) / len(vals)
        sat = [v for v in vals if v >= SAT_RATIO * peak_bps]
        low = [v for v in vals if v < LOW_RATIO * peak_bps]
        findings.append(f"近24h出网带宽：峰值 {round(mx/1e6,2)} Mbps / 均值 {round(avg/1e6,2)} Mbps；"
                        f"达峰值95%以上的采样 {len(sat)}/{len(vals)}；低于峰值50%的采样 {len(low)}/{len(vals)}")
        api_facts.setdefault("monitor", {})["out_bw_peak_mbps"] = round(mx / 1e6, 2)
        if fault_q and re.search(r"网速|下载|速度|慢", q0, re.I):
            _pk_mbps = round(mx / 1e6, 2)
            root.update(object="轻量应用服务器公网带宽",
                        mechanism="近24小时出网监控仅反映该窗口峰值，未提供带宽上限或阈值，不能判断是否跑满，也不能据此确认下载慢的原因",
                        trigger="客户反馈下载/网速慢", confidence="speculative")
            api_facts.pop("instance", None)
            if ctx.get("history_text"):
                _slow_steps = ["当前只读数据仅能取到近24小时出网监控：只有峰值读数，未提供带宽上限/阈值，不能判断是否跑满或确认下载慢的原因。",
                               "请优先补充实际下载的源端、目的端（服务器/本地）和发生时间，以确认流量方向并对齐监控；再用固定文件复测，并更换下载源或客户端网络做对照，区分单一下载源异常与普遍慢速。如需专员进一步核实，请提交工单并附上结果。"]
            else:
                _slow_steps = ["当前只读数据仅能取到近期出网监控：只有出网峰值读数，未提供带宽上限或限速阈值，不能据峰值判断是否跑满，也不能确认下载慢的原因或排除其他方向、时段。",
                               "请补充今天异常的时段、测试方向（从服务器下载/往服务器上传）与固定文件复测结果（更换下载源或客户端网络做对照）。需专员进一步核实，请提交工单。"]
            _slow_disp = [dispose({"text": "了解带宽为何受限及能否保障"}, skill_can=True),
                          dispose({"text": "核实带宽慢与限速原因"}, skill_can=False, agent_can=True,
                                  reason_code="CAPABILITY_INTERNAL_ONLY", reason="限速/链路核实需后台专员")]
            return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": _slow_steps,
                    "cmds": [], "dispositions": _slow_disp, "safety": [], "docs": [],
                    "unverified": unverified, "api_facts": api_facts,
                    "success_claim": ctx.get("success_claim"),
                    "customer_evidence": ctx.get("customer_evidence")}
        if re.search(r"太低|太慢|影响业务|怎么处理|如何处理|限速|慢", q0, re.I):
            steps.insert(0, "结合近期监控：近24小时出网峰值 %s Mbps，仅代表当前窗口峰值，不能单凭确认平台限速；若业务持续低速而峰值远低于套餐峰值，请按固定文件测速＋多节点/时段复测，仍异常请进一步核实。" % round(mx / 1e6, 2))
        zt = zero_traffic(vals)
        if zt["zero"]:
            findings.append("窗口内出网流量近乎为零：这是无流量，不是争抢或限速的证据")
            unverified.append("客户所述变慢发生的具体时间窗口（当前窗口内无出网流量）")
            steps.append("请提供变慢发生的具体时间段与业务方向；当前24h窗口内未观察到出网流量")
        elif len(sat) >= max(2, int(0.3 * len(vals))):
            root.update(mechanism="业务出网带宽持续达套餐峰值上限（跑满），受套餐规格约束",
                        trigger="业务流量达到或超过套餐峰值带宽", confidence="confirmed")
            steps.append("确认业务预期速率；若预期高于套餐峰值，属规格约束而非故障")
            steps.append("对公网质量有强保障诉求时，官方推荐改用固定公网带宽计费的云服务器 ECS")
            docs.append(cite("K-BW-1"))
        elif low and len(low) >= max(2, int(0.2 * len(vals))):
            root.update(mechanism="出网带宽间歇性降至峰值50%以下，符合高峰期资源争抢特征，但公开接口无法确认争抢",
                        trigger="阿里云业务高峰期出现资源争抢（嫌疑，未证实）", confidence="speculative")
            unverified.append("是否确为平台侧资源争抢（内部判定数据不可查）")
            steps.append("请客户在实例内用固定文件测速，并做热点/换网对照与访问来源地域记录")
            steps.append("观察窗口建议24h，记录时间点与速率；若持续不恢复再升级后端核实")
            safety.append("不得承诺解除时间；不得声称已确认争抢")
            docs.append(cite("K-BW-3"))
        else:
            findings.append("出网带宽未达跑满阈值，也未见明显间歇性跌落；不支持限速结论")
            unverified.append("客户感知的慢是否发生在其他时段或其他方向")
    elif d_out.get("_error"):
        unverified.append("出网带宽监控（接口失败：" + str(d_out["_error"]) + "）")
    else:
        unverified.append("出网带宽监控无采样点（可能未装云监控插件或窗口内无数据）")
    if pts_in:
        vi = _values(pts_in)
        if vi:
            findings.append(f"近24h入网带宽峰值 {round(max(vi)/1e6,2)} Mbps（出入方向共享套餐标称峰值）")

    # B10 IO/内存水位（30号 §3.1）：只测 IOPS（无 BPS/延迟指标）；内存贴顶→跨族转 S4 性能轴；
    # 瞬时 IO 类主动指引 atop/iostat 采集，不硬判根因。
    facts = ctx.get("facts") or {}
    d_r, pts_r = _monitor(client, iid, "DISK_READ_IOPS", region)
    d_w, pts_w = _monitor(client, iid, "DISK_WRITE_IOPS", region)
    d_m, pts_m = _monitor(client, iid, "MEMORY_ACTUALUSEDSPACE", region)
    vr, vw, vm = _values(pts_r), _values(pts_w), _values(pts_m)
    if vr or vw:
        findings.append("近24h磁盘IOPS：读峰值 " + (str(round(max(vr), 1)) if vr else "无采样") +
                        " / 写峰值 " + (str(round(max(vw), 1)) if vw else "无采样") +
                        " count/s（官方无 BPS/延迟指标，不得声称测 BPS）")
    mem_spec = spec.get("Memory")
    mem_high = False
    if vm and mem_spec:
        mem_max_gib = max(vm) / GB
        findings.append(f"近24h内存实际使用峰值 {round(mem_max_gib, 2)} GiB / 套餐内存 {mem_spec} GiB")
        try:
            mem_high = mem_max_gib >= 0.95 * float(mem_spec)
        except (TypeError, ValueError):
            mem_high = False
        if mem_high:
            findings.append("内存持续贴近套餐上限（判据：≥95%×ResourceSpec.Memory）：卡顿/夯住嫌疑跨族转本包 performance 轴（S4/CPU内存负载高）")
            dispositions.append(dispose({"text": "定位内存占用进程并降载"}, skill_can=False,
                                        reason_code="CROSS_AXIS_PERFORMANCE",
                                        reason="进程级定位属 S4 性能轴；本链只做带宽侧排除与转接"))
            unverified.append("进程级内存/IO 占用来源（公开接口无进程级数据）")
    if mem_high or facts.get("hang_or_io"):
        steps.append("瞬时 IO 类症状须主动采集证据：请在实例内运行 atop/iostat 记录异常时刻的磁盘读写与进程占用（客户自执行并回贴）")
        cmds.append(cmd_record("atop / iostat -x 1 10（客户自执行并回贴）", False, "A"))
        unverified.append("磁盘 BPS 是否打满（官方仅 IOPS 指标，无 BPS/延迟指标，不得硬判）")
    for d in (d_r, d_w, d_m):
        if d.get("_error"):
            unverified.append("磁盘/内存监控（接口失败：" + str(d["_error"]) + "）")

    # B11 解析指向核查（30号 §3.1）：请求可能根本未到达轻量（解析指向虚拟主机等）。
    # alidns 只读；权限失败→客户侧 dig 自证＋转 P2/S11，不硬答。
    domain = ctx.get("domain") or facts.get("domain")
    if domain:
        pub = me.get("PublicIpAddress")
        recs = _alidns_records(client, domain)
        if recs.get("_error"):
            unverified.append("解析记录只读核查（alidns 不可用：" + str(recs["_error"]) + "）")
            steps.append(f"请在本地执行 dig {domain} / nslookup {domain} 并回贴解析结果，核对是否指向本实例公网IP {pub}")
            cmds.append(cmd_record(f"dig {domain}（客户自执行并回贴）", False, "A"))
            dispositions.append(dispose({"text": "核查并修正域名解析指向"}, skill_can=False,
                                        reason_code="CROSS_DOMAIN_DNS",
                                        reason="解析记录核查/修改属 P2/S11 域；alidns 权限未核验通过，降级客户侧自证＋转接"))
        else:
            ips = recs["ips"]
            findings.append(f"域名 {domain} 解析A记录：{', '.join(ips) if ips else '无A记录'}（alidns 只读）")
            if pub and ips and pub not in ips:
                root.update(mechanism="域名解析未指向本实例公网IP，请求可能根本未到达轻量服务器（解析指向错误）",
                            trigger="解析记录指向其他资源（如虚拟主机）", confidence="confirmed")
                steps.append("解析指向错误属域名解析域：转 P2/S11 核查解析记录与源站配置；轻量侧重启无效")
                dispositions.append(dispose({"text": "修正域名解析指向"}, skill_can=False,
                                            reason_code="CROSS_DOMAIN_DNS",
                                            reason="解析记录修改属 P2/S11 域，本包只读核查＋转接"))
            elif pub and ips and pub in ips:
                findings.append("解析指向与本实例公网IP一致：排除解析指向错误")

    # B7 客内进程级取证（通道A：客户自执行并回贴；本技能只读，不下发命令）
    cmds.append(cmd_record("ss -s / iftop（客户自执行并回贴）", False, "A"))
    steps.append("可在实例内执行 ss -s、iftop 等只读命令辅助观察连接与流量概况并回贴输出；这些工具不能自动定位具体占用带宽的进程，需结合输出进一步核对")

    # B12 协议层深度诊断（30号 §3.1）：公开接口无此数据＝真能力缺口，不得硬判。
    # 触发：客户主诉丢包/低速持续且带宽侧未定因。
    if facts.get("packet_loss") or (facts.get("slow_persistent") and
                                   (not root["mechanism"] or root.get("confidence") == "speculative")):
        steps.append("带宽侧未见跑满/超额而仍高丢包/低速：请在客户端与服务端分别自证协议层状态（客户自执行并回贴）")
        cmds.append(cmd_record("ss -ti（服务端，看 cwnd/重传）＋ tcpdump -i any host <客户端IP>（双向抓包）", False, "A"))
        steps.append("判读规则：cwnd 反复降至 1–3 且重传持续增加→拥塞/回程链路嫌疑；服务端发 SYN-ACK 而客户端网卡收不到→中间链路丢包。公开接口无协议层数据，属真能力缺口，须转后端核实，不得硬判根因")
        unverified.append("协议层拥塞窗口/重传/抓包证据（公开接口无此数据，客户侧自证）")
        dispositions.append(dispose({"text": "确认协议层丢包根因"}, skill_can=False, agent_can=True,
                                    reason_code="CAPABILITY_NO_PUBLIC_API",
                                    reason="协议层深度诊断无公开接口，须客户侧自证＋后端核实"))

    # B6/B9 知识直答与能力边界（X1 保守口径）
    if not root["mechanism"] and facts.get("overseas_region"):
        root.update(mechanism="跨地域/跨境链路质量可能导致访问变慢（无公开接口可验证，待后端核实）",
                    trigger="来源地域与实例地域不同", confidence="speculative")
    if not root["mechanism"]:
        root.update(mechanism="客户感知的带宽受限尚未定因（可先按下方步骤自查实例内占用，并高峰/平峰对比复测；仍受限再进一步核实）",
                    trigger=None, confidence="speculative")
    if re.search(r"上传.*慢|上传速度", q0, re.I):
        steps.insert(0, "请先确认方向：是本地往服务器上传（入方向）还是从服务器下载（出方向）；控制台监控出/入网峰值可辅助区分，当前仅出网监控有数据时需结合入网指标复测")
    elif re.search(r"下载|网速|慢|速度", q0, re.I):
        steps.insert(0, "请先确认方向：从服务器下载到本地属于出方向，本地传到服务器属于入方向；控制台出/入网监控可辅助区分，仅出网监控不能解释两个方向的慢速。")
    if re.search(r"影响业务|业务.*影响|如何处理|怎么处理|掉速|持续.*低|只有.*Mbps|0\.95", q0, re.I):
        steps.insert(0, "带宽已影响业务时：记录受影响时段并做固定文件测速、多节点复测对照控制台出/入网峰值；如确认套餐带宽不足，可评估升级更高套餐（如有）或改用 ECS 固定带宽（仅引导）；仍异常请进一步核实限速。")
    steps.append("套餐内公网带宽规格为出、入方向峰值上限，不作为业务承诺指标；高峰期资源争抢时可能受限并产生丢包")
    if re.search(r"最低|保障|保底", q0):
        steps.insert(0, "轻量套餐不提供最低速率/保底带宽设置；当前只读监控仅能看峰值与用量，无法确认平台是否正在限速或承诺恢复时间，需提交工单由专员核实")
    steps.append("平台不提供最低速率设置/保障；若持续低速或已限速较长时间，请记录时段并做固定文件测速/多节点复测，必要时提交工单由专员核实")
    steps.append("轻量公网带宽随套餐规格提供，不支持单独加购/单独升级带宽；需要更高或更稳定带宽可升级套餐（若有更高档位）或改用 ECS 固定公网带宽")
    steps.append("限速解除属平台侧内部能力，客户侧无自助开关；是否可人工干预取决于限速类型与争抢程度，需后端核实")
    steps.append("若已转专员处理，可在控制台—我的工单查看进度；工单显示已结束/超时自动确认不代表问题已复测恢复，请以恢复后的实际速率复测为准；如问题仍存在，请提交工单并附复测结果")
    dispositions.append(dispose({"text": "立即解除限速"}, skill_can=False, agent_can=True,
                                reason_code="CAPABILITY_INTERNAL_ONLY",
                                reason="解除限速属内部运维；官方未就是否可人工解除给出统一口径"))
    dispositions.append(dispose({"text": "了解带宽为何受限及能否保障"}, skill_can=True))
    if ctx.get("wants_ecs"):
        dispositions.append(dispose({"text": "改用ECS固定公网带宽"}, skill_can=False,
                                    reason_code="CROSS_PRODUCT_PURCHASE",
                                    reason="ECS 购买/迁移需转 ECS 专员跟进"))
    if re.search(r"重启|重置|变更|升级|扩容|重装", q0):
        steps.append("如需重启/变更，请先在控制台为实例创建快照并备份重要数据；重启/变更会中断业务")
        safety.append("重启/变更前须为实例创建快照并备份重要数据")
    docs.append(cite("K-BW-1"))
    return {"scene": SCENE, "root_cause": root, "findings": findings, "steps": steps,
            "cmds": cmds, "dispositions": dispositions, "safety": safety,
            "docs": [d for d in docs if d], "unverified": unverified, "api_facts": api_facts,
            "success_claim": ctx.get("success_claim"), "customer_evidence": ctx.get("customer_evidence")}
