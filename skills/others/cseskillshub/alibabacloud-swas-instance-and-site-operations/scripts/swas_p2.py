#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""alibabacloud-swas-instance-and-site-operations entry point. MANDATORY single entry for all orchestration.

Flow: credential gate -> product/ID gate -> routing (lexical candidates + semantic
dispatch) -> area run -> intent ledger validation -> dual-layer report.

ABSOLUTE PROHIBITION: never execute a guide-only or forbidden action; never ask for
credentials; never claim a write succeeded without readback; never fabricate a URL.
"""
import argparse
import importlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from _cli import SwasClient, PolicyError, mask, selfcheck as cli_selfcheck  # noqa: E402
from _guardrails import (credential_gate, product_gate, degraded_floor,  # noqa: E402
                         EXIT_CREDENTIAL, EXIT_AUTH_GAP, EXIT_POLICY, EXIT_DEGRADED)
from _routing import dispatch, table  # noqa: E402
from _intents import validate_ledger, clarify_budget, recognize, merge_intents  # noqa: E402
from _report import assemble, render, apply_invisible_guide  # noqa: E402
from _customer_view import render_customer  # noqa: E402
from _knowledge import apply_to_steps as knowledge_apply  # noqa: E402
from _capabilities import resolve_profile, capability_turn  # noqa: E402
import _disclosure as _DISCLOSURE  # noqa: E402


def _kq(ctx):
    """知识检索 query：本轮问句 + agent 识别出的意图文本（比原问句更语义化，提升知识命中）。"""
    parts = [str(ctx.get("first_question") or "")]
    for it in (ctx.get("intents") or []):
        if isinstance(it, dict):
            parts.append(str(it.get("text") or it.get("intent") or ""))
        elif isinstance(it, str):
            parts.append(it)
    return " ".join(p for p in parts if p)

AREAS = {"panel/宝塔面板": "areas.panel.run", "disk/磁盘空间满": "areas.disk.run",
         "site/环境安装与配置": "areas.site_env.run",
         "site/镜像选择与部署": "areas.site_image_deploy.run",
         "image/镜像选择与部署": "areas.site_image_deploy.run",
         "site/域名绑定与注册": "areas.site_domain_bind.run",
         "site/应用层错误": "areas.site_app_err.run",
         "image/系统镜像选择": "areas.image_select.run",
         "image/更换操作系统": "areas.image_reset.run",
         "image/自定义镜像": "areas.image_custom.run",
         "disk/磁盘扩容": "areas.disk_expand.run",
         "disk/数据盘挂载": "areas.disk_mount.run",
         "disk/快照与备份": "areas.disk_snapshot.run",
         "migration/跨地域迁移": "areas.migrate_region.run",
         "migration/升级到ECS": "areas.migrate_ecs.run",
         "migration/跨账号转移": "areas.migrate_account.run",
         "security/漏洞通告与修复": "areas.sec_vuln.run",
         "security/攻击与防护": "areas.sec_attack.run",
         "security/入侵与挖矿": "areas.sec_intrusion.run",
         "security/安全锁定与解封": "areas.sec_lock.run",
         "security/暴力破解与异常登录": "areas.sec_bruteforce.run",
         "domain/备案": "areas.domain_icp.run",
         "domain/域名解析": "areas.domain_dns.run",
         "domain/SSL证书与HTTPS": "areas.domain_ssl.run",
         "domain/域名绑定与注册": "areas.domain_bind.run",
         "console/控制台操作失败": "areas.console_fail.run",
         "console/验证码与登录控制台": "areas.console_login.run",
         "console/权限与403": "areas.console_403.run",
         "disk/数据丢失与恢复": "areas.data_recovery.run",
         "console/API与SDK调用": "areas.api_sdk.run",
         "console/命令助手与云助手": "areas.cloud_assistant.run"}          # scene -> module path under areas/
SCENES_BUILT = list(AREAS)


def load_area(scene):
    mod = AREAS.get(scene)
    if not mod:
        # scene-taxonomy 用 S 码命名空间（S3/…），AREAS 用 routing-table 命名空间（bandwidth/…）。
        # joint_decision 语义主导致 scene 为 S 码键；按子场景名后缀归一，两路由路径共用同一 area。
        suffix = scene.split("/", 1)[-1]
        for k, v in AREAS.items():
            if k.split("/", 1)[-1] == suffix:
                mod = v
                break
    if not mod:
        return None
    return importlib.import_module(mod)


def stub_area(scene, ctx):
    """Unbuilt domain: give direction + clarification + convergence. Never hard-answer."""
    from areas import _stub
    return _stub.run(scene, ctx)


def _kb_query(ctx):
    """检索 query：当前问句 + 「最新 source_turn」的 agent 意图文本（更接近 KB 的问法变体）。"""
    q = ctx.get("first_question") or ""
    its = [i for i in (ctx.get("intents") or []) if isinstance(i, dict) and i.get("text")]
    if not its:
        return q
    try:
        mx = max(int(i.get("source_turn") or 0) for i in its)
        cur = [str(i.get("text")) for i in its if int(i.get("source_turn") or 0) == mx]
    except Exception:
        cur = []
    return q + ("\n" + "\n".join(cur) if cur else "")


_RUNTIME = {}


def _parse_state(raw):
    if not raw:
        return None
    try:
        st = json.loads(raw)
    except ValueError:
        return None
    return st if isinstance(st, dict) else None



def orchestrate(args):
    from swas_conversation import is_authorization_turn, auth_turn_rep
    if is_authorization_turn(getattr(args, "question", "")):
        return auth_turn_rep(getattr(args, "question", ""),
                             _parse_state(getattr(args, "state_json", "") or "")), 0
    _cap_name, _cap_obj, _cap_unknown = resolve_profile(getattr(args, "capability_profile", "") or None)
    client = SwasClient(profile=args.profile, region=args.region, capability_profile=_cap_name)
    _RUNTIME["client"] = client
    facts = json.loads(args.facts) if args.facts else {}
    ctx = {"instance_id": args.instance_id, "region": args.region or client.region,
           "first_question": args.question, "facts": facts,
           "public_ip": args.public_ip, "panel_port": args.panel_port,
           "client_cidr": args.client_cidr,
           "capability_profile": _cap_name,
           "guest_fs_gib": args.guest_fs_gib, "cleanup_remaining_mb": args.cleanup_remaining_mb,
           "overseas_region": facts.get("overseas_region"),
           "panel_software_issue": facts.get("panel_software_issue"),
           "region_sold_out": facts.get("region_sold_out"),
           "rescue_mode": facts.get("rescue_mode"),
           "mobile_only": facts.get("mobile_only"),
           "ram_account": facts.get("ram_account"),
           "security_phone_stale": facts.get("security_phone_stale"),
           "promo_order": facts.get("promo_order"),
           "data_not_backed_up": facts.get("data_not_backed_up", True),
           "wrong_target_suspected": facts.get("wrong_target_suspected"),
           "refund_overdue": facts.get("refund_overdue"),
           "original_channel_closed": facts.get("original_channel_closed"),
           "risk_shutdown": facts.get("risk_shutdown"),
           "batch_refund": facts.get("batch_refund"),
           "account_cancel": facts.get("account_cancel"),
           "other_products": facts.get("other_products") or [],
           "wants_ecs": facts.get("wants_ecs"),
           "domain": args.domain or facts.get("domain"),
           "profile": args.profile or None,
           "success_claim": args.success_claim, "customer_evidence": args.customer_evidence}
    ctx["intents"] = json.loads(getattr(args, "intents_json", "") or "[]")

    assumed = None
    if args.assume_role:
        import _sts
        assumed = _sts.activate(role_arn=args.role_arn or None)
        if not assumed.get("ok"):
            rep = assemble("unknown", {}, [], [], [], [], [], [], client=client,
                           errors=["AssumeRole verification failed: " + str(assumed.get("reason"))])
            rep["assume_role"] = assumed
            return rep, EXIT_CREDENTIAL
        client = SwasClient(profile=assumed["profile"], region=args.region, capability_profile=_cap_name)
        _RUNTIME["client"] = client
    ident = credential_gate(client)
    ident["assumed_role"] = bool(assumed and assumed.get("ok"))
    if assumed and ident.get("identity_type") != "AssumedRoleUser":
        rep = assemble("unknown", {}, [], [], [], [], [], [], client=client,
                       errors=["principal drift: expected AssumedRoleUser, got " + str(ident.get("identity_type"))])
        rep["assume_role"] = assumed
        rep["identity"] = ident
        return rep, EXIT_CREDENTIAL
    if not ident["ok"]:
        rep = assemble("unknown", {}, [], [], [], [], [], [], client=client,
                       errors=[ident["reason"]])
        rep["identity"] = ident
        return rep, EXIT_CREDENTIAL

    _st0 = _parse_state(getattr(args, "state_json", "") or "")
    ctx["state"] = _st0
    ctx["history_text"] = " ".join(str(h.get("text") or "") for h in ((_st0 or {}).get("history") or [])
                                   if isinstance(h, dict)) if isinstance(_st0, dict) else ""
    if isinstance(_st0, dict) and isinstance(_st0.get("instance_regions"), dict):
        for _ik, _ir in _st0["instance_regions"].items():
            if isinstance(_ik, str) and isinstance(_ir, str) and _ir:
                client.instance_regions[_ik] = _ir

    if args.instance_id:
        pg = product_gate(args.instance_id, args.product_hint)
        if not pg["ok"]:
            rep = assemble("out_of_scope", {}, [pg["reason"]], [], [],
                           [{"intent": args.question, "disposition": "handoff",
                             "reason_code": "PRODUCT_GATE", "reason": pg["reason"],
                             "excluded": [], "need_verify": ["资源归属产品"],
                             "progress_path": "转对应产品技能或人工"}], [], [], client=client)
            return rep, EXIT_AUTH_GAP

    if args.decision_json:
        import _routing
        try:
            dec = json.loads(args.decision_json)
        except ValueError:
            dec = None
        jd = _routing.joint_decision(dec, text=args.question)
        if jd["status"] != "dispatched":
            # R10-2：Agent 决策已带各意图处置（handoff/forbid）。整条落到 pending_main 只因澄清/低置信时，
            # 不得把「只能转专员/需拒绝」的意图静默丢掉——落进 dispositions，让回答带出转接/拒绝与披露。
            _disp_rows = []
            _seen_it = set()
            for _it in ((ctx.get("intents") if isinstance(ctx, dict) else None) or (dec or {}).get("intents") or []):
                if not isinstance(_it, dict):
                    continue
                _d0 = str(_it.get("disposition") or "")
                _txt = str(_it.get("text") or "").strip()
                if not _txt or _txt in _seen_it or _d0 not in ("handoff", "forbid"):
                    continue
                _seen_it.add(_txt)
                _disp_rows.append({
                    "intent": _txt,
                    "disposition": "refused" if _d0 == "forbid" else "handoff",
                    "reason_code": "AGENT_INTENT_FORBID" if _d0 == "forbid" else "AGENT_INTENT_HANDOFF",
                    "reason": str(_it.get("reason") or ""),
                    "excluded": [], "need_verify": [], "progress_path": "转专员核实",
                    "handoff_target": None if _d0 == "forbid" else "专员",
                })
            _rows = [{"intent": args.question, "disposition": "queued",
                      "reason_code": "ROUTE_LOW_CONFIDENCE",
                      "wake_condition": "客户澄清主诉"}]
            for _dr in _disp_rows[:4]:
                if _dr["intent"] != args.question:
                    _rows.append(_dr)
            _has_disp = any(r.get("disposition") in ("handoff", "refused") for r in _rows)
            _safety = [] if _has_disp else [
                "如涉及重启或重置等操作，请先创建快照/备份；我这边无法核实的可提交工单转专员跟进。"]
            rep = assemble("pending_main", {}, [jd.get("reason", "")],
                           jd.get("clarify") or ["请补充一下您遇到的具体现象（如报错原文/截图、操作路径、实例所在地域），我再帮您判断对应的处理方式"],
                           [], _rows, _safety, [], client=client,
                           unverified=[jd.get("scene_candidate")] if jd.get("scene_candidate") else [])
            rep["joint_decision"] = jd
            rep["lexical_hints"] = jd.get("hints")
            try:
                rep = knowledge_apply(rep, "pending_main", _kb_query(ctx), facts)
            except Exception:
                pass
            return rep, 0
        scene, status = jd["scene"], "joint_semantic"
        import _dispatch
        _peer = _dispatch.peer_for_decision(jd)
        if _peer:
            if args.forward and _peer.get("available"):
                fw = _dispatch.forward(_peer["target_pack"],
                                       ["--question", args.question, "--instance-id", args.instance_id,
                                        "--region", args.region or "", "--facts", args.facts or "{}",
                                        "--scene", _peer["scene"], "--json"])
                rep = assemble(_peer["scene"], {}, ["跨包转发至 " + _peer["target_pack"]],
                               [], [], [{"intent": args.question, "disposition": "handoff",
                                         "reason_code": "PEER_PACK_OWNERSHIP",
                                         "reason": _peer["reason"], "excluded": [],
                                         "need_verify": [], "progress_path": _peer["target_pack"]}],
                               [], [], client=client, errors=([fw["reason"]] if not fw["ok"] else []))
                rep["forwarded"] = {"pack": _peer["target_pack"], "ok": fw["ok"],
                                    "exit_code": fw.get("exit_code"),
                                    "peer_stdout": fw.get("stdout", "")[:4000]}
                return rep, 0 if fw["ok"] else EXIT_DEGRADED
            _notice = ("该问题属于其他轻量专项技能（%s）的处理范围；请前往云技能平台查看并自行下载安装：%s（下载地址：%s）。本技能不代下载、不执行其他技能，安装后继续或转人工处理。"
                       % (_peer.get("target_pack", "对应轻量技能"),
                          _peer.get("platform_url") or "https://skills.aliyun.com/skills/" + str(_peer.get("target_pack", "")),
                          _peer.get("platform_download_url") or "https://skills.aliyun.com/api/public/skills/" + str(_peer.get("target_pack", "")) + "/download")
                       if not _peer.get("available") else
                       "该问题属于其他轻量专项技能的处理范围；请切换到对应技能继续。")
            rep = assemble(_peer["scene"], {}, [_peer["reason"]],
                           [_notice],
                           [], [{"intent": args.question, "disposition": "handoff",
                                 "reason_code": "PEER_PACK_OWNERSHIP", "reason": _peer["reason"],
                                 "excluded": [], "need_verify": [], "progress_path": _peer["target_pack"]}],
                           [], [], client=client)
            rep["dispatch_decision"] = _peer
            return rep, 0
    elif args.scene:
        scene, status = args.scene, "explicit"
    else:
        d = dispatch(args.question, facts, args.instance_id, args.product_hint)
        status = d["status"]
        if status == "dispatched":
            scene = d["scene"]
        elif status == "out_of_scope":
            rep = assemble("out_of_scope", {}, [d["reason"]], [], [],
                           [{"intent": args.question, "disposition": "handoff",
                             "reason_code": "PRODUCT_GATE", "reason": d["reason"],
                             "excluded": [], "need_verify": ["资源归属"], "progress_path": "转对应产品"}],
                           [], [], client=client)
            return rep, EXIT_AUTH_GAP
        else:
            cands = d.get("candidates") or []
            import _dispatch
            dec = _dispatch.decide(status, d.get("scene"), cands, text=args.question, facts=facts)
            if dec["action"] in ("forward", "handoff_unavailable"):
                if dec["action"] == "forward" and args.forward:
                    fw = _dispatch.forward(dec["target_pack"],
                                           ["--question", args.question, "--instance-id", args.instance_id,
                                            "--region", args.region or "", "--facts", args.facts or "{}",
                                            "--scene", dec["scene"], "--json"])
                    rep = assemble(dec["scene"], {}, ["跨包转发至 " + dec["target_pack"]],
                                   [], [], [{"intent": args.question, "disposition": "handoff",
                                             "reason_code": "PEER_PACK_OWNERSHIP",
                                             "reason": dec["reason"], "excluded": [],
                                             "need_verify": [], "progress_path": dec["target_pack"]}],
                                   [], [], client=client, errors=([fw["reason"]] if not fw["ok"] else []))
                    rep["forwarded"] = {"pack": dec["target_pack"], "ok": fw["ok"],
                                        "exit_code": fw.get("exit_code"),
                                        "peer_stdout": fw.get("stdout", "")[:4000]}
                    return rep, 0 if fw["ok"] else EXIT_DEGRADED
                _notice = ("该问题属于其他轻量专项技能（%s）的处理范围；请前往云技能平台查看并自行下载安装：%s（下载地址：%s）。本技能不代下载、不执行其他技能，安装后继续或转人工处理。"
                           % (dec.get("target_pack", "对应轻量技能"),
                              dec.get("platform_url") or "https://skills.aliyun.com/skills/" + str(dec.get("target_pack", "")),
                              dec.get("platform_download_url") or "https://skills.aliyun.com/api/public/skills/" + str(dec.get("target_pack", "")) + "/download")
                           if dec["action"] == "handoff_unavailable"
                           else "该问题属于其他轻量专项技能的处理范围；请切换到对应技能继续。")
                rep = assemble("pending_main", {}, [dec.get("reason", "") or d.get("reason", "")],
                               [_notice],
                               [], [{"intent": args.question, "disposition": "handoff",
                                     "reason_code": "PEER_PACK_OWNERSHIP", "reason": dec["reason"],
                                     "excluded": [], "need_verify": [], "progress_path": dec["target_pack"]}],
                               [], [], client=client)
                rep["dispatch_decision"] = dec
                return rep, 0
            if dec["action"] == "fallback_local" and dec.get("scene"):
                scene = dec["scene"]
                area = load_area(scene)
                out = area.run(client, ctx) if area else stub_area(scene, ctx)
                out = apply_invisible_guide(scene, out)
                out = knowledge_apply(out, scene, _kb_query(ctx), ctx.get("facts") or {})
                out["dispositions"] = merge_intents(out.get("dispositions") or [], ctx.get("intents") or [])
                rep = assemble(out.get("scene", scene), out.get("root_cause") or {},
                               out.get("findings") or [], out.get("steps") or [], out.get("cmds") or [],
                               out.get("dispositions") or [], out.get("safety") or [], out.get("docs") or [],
                               client=client, unverified=out.get("unverified") or [])
                rep["kb_answers"] = out.get("kb_answers") or []
                rep["api_facts"] = out.get("api_facts") or {}
                rep["dispatch_decision"] = dec
                return rep, 0
            rep = assemble("pending_main", {}, [d.get("reason", "")],
                           [d.get("clarify") or "请补充具体现象与目标资源"], [],
                           [{"intent": args.question, "disposition": "queued",
                             "reason_code": "MAIN_TARGET_AMBIGUOUS",
                             "wake_condition": d.get("clarify") or "客户澄清主要诉求"}],
                           [], [], client=client,
                           unverified=[c["scene"] for c in cands])
            return rep, 0

    area = load_area(scene)
    try:
        out = area.run(client, ctx) if area else stub_area(scene, ctx)
        out = apply_invisible_guide(scene, out)
        out = knowledge_apply(out, scene, _kb_query(ctx), ctx.get("facts") or {})
        out["dispositions"] = merge_intents(out.get("dispositions") or [], ctx.get("intents") or [])
    except PolicyError as e:
        rep = assemble(scene, {}, [str(e)], [], [], [], [], [], client=client,
                       errors=[str(e)])
        return rep, EXIT_POLICY

    cb = clarify_budget(args.clarify_rounds, bool(args.instance_id and args.question))
    ledger = validate_ledger(out.get("dispositions") or [])
    rec = recognize(scene, [d.get("intent") for d in (out.get("dispositions") or [])[1:]], facts)
    rep = assemble(out.get("scene", scene), out.get("root_cause") or {}, out.get("findings") or [],
                   out.get("steps") or [], out.get("cmds") or [], out.get("dispositions") or [],
                   out.get("safety") or [], out.get("docs") or [], client=client,
                   errors=client.errors,
                   customer_evidence=args.customer_evidence, success_claim=args.success_claim,
                   unverified=out.get("unverified") or [])
    rep["kb_answers"] = out.get("kb_answers") or []
    rep["api_facts"] = out.get("api_facts") or {}
    rep["ledger_ok"] = ledger["ok"]
    rep["ledger_issues"] = ledger["invalid"] + ledger["duplicates"]
    rep["intent_recognition"] = rec
    rep["clarify_budget"] = cb
    rep["routing_status"] = status
    rep["identity"] = ident
    if assumed:
        rep["assume_role"] = assumed
    if not ledger["ok"]:
        rep["errors"] = rep["errors"] + [{"ledger": ledger["invalid"]}]
    if rep["degraded"]:
        return rep, EXIT_DEGRADED
    return rep, 0


def selftest():
    cli_selfcheck()
    import _guardrails, _cloudassistant, _anchors, _report, _routing, _intents, _sts, _dispatch
    import _capabilities, _disclosure, _instance_lookup, _http_fallback, _reply_facts
    for m in (_guardrails, _cloudassistant, _anchors, _report, _routing, _intents, _sts, _dispatch,
              _capabilities, _disclosure, _instance_lookup, _http_fallback, _reply_facts):
        m.selfcheck()
    for scene, mod in AREAS.items():
        m = importlib.import_module(mod)
        if hasattr(m, "selfcheck"):
            m.selfcheck()
    print("[selftest] alibabacloud-swas-instance-and-site-operations OK")


def build_parser():
    ap = argparse.ArgumentParser(description="alibabacloud-swas-instance-and-site-operations")
    ap.add_argument("--question", default="", help="客户首问或诉求原文")
    ap.add_argument("--instance-id", default="", help="SWAS 实例ID（32位裸hex）")
    ap.add_argument("--region", default="", help="地域ID，如 cn-hangzhou")
    ap.add_argument("--product-hint", default="", help="工单产品字段，用于产品门控")
    ap.add_argument("--scene", default="", help="显式指定子场景（跳过路由）")
    ap.add_argument("--facts", default="", help="语义事实 JSON（由 Agent 从对话提取）")
    ap.add_argument("--intents-json", default="", help="Agent 输出的意图清单 JSON（B3 逐意图处置）")
    ap.add_argument("--public-ip", default="")
    ap.add_argument("--domain", default="", help="customer domain (C7 site/DNS pointing check; cross-subscene handoff to S11)")
    ap.add_argument("--panel-port", default="")
    ap.add_argument("--client-cidr", default="", help="客户出口IP/掩码，防火墙最小化放通用")
    ap.add_argument("--guest-fs-gib", type=int, default=0, help="客户回传的系统内文件系统容量 GiB")
    ap.add_argument("--cleanup-remaining-mb", type=int, default=-1)
    ap.add_argument("--clarify-rounds", type=int, default=0)
    ap.add_argument("--success-claim", default="")
    ap.add_argument("--customer-evidence", default="")
    ap.add_argument("--profile", default="")
    ap.add_argument("--assume-role", action="store_true", help="按平台评测同款凭证形态验证（STS AssumeRole）")
    ap.add_argument("--role-arn", default="", help="覆盖评测角色 ARN")
    ap.add_argument("--json", action="store_true", help="输出结构化 JSON")
    ap.add_argument("--out", default="", help="结构化 JSON 落盘路径")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--decision-json", default="", help="Agent 的联合决策 JSON（语义主导；缺省则只给词法提示与 pending）")
    ap.add_argument("--state-json", default="", help="宿主维护的会话状态 JSON（多轮）；空=无状态单轮")
    ap.add_argument("--forward", action="store_true", help="允许跨包对等转发（默认只输出结构化转派记录）")
    ap.add_argument("--capability-profile", default="", help="能力档案：只读包仅支持默认 swas_read_v0；其他值/未知→fail-closed 只读")
    return ap


def main():
    a = build_parser().parse_args()
    if a.cleanup_remaining_mb < 0:
        a.cleanup_remaining_mb = None
    if a.self_test:
        selftest()
        return 0
    if not a.question and not a.instance_id:
        print("usage: --question 或 --instance-id 至少提供其一（或 --self-test）", file=sys.stderr)
        return 2
    rep, code = orchestrate(a)
    _st0 = _parse_state(a.state_json)
    if not rep.get("capability_applied"):
        _ctx = {"instance_id": a.instance_id, "region": a.region,
                "client_cidr": a.client_cidr, "port": a.panel_port,
                "facts": (json.loads(a.facts) if a.facts else {})}
        rep = capability_turn(rep, a.question, a.capability_profile, state=_st0,
                              client=_RUNTIME.get("client"), ctx=_ctx)
    text = "" if rep.get("ignored_auth_turn") else render(rep)
    _cd_pre = rep.get("capability_decision") or {}
    try:
        _nt_pre = _DISCLOSURE.choose_notice(rep=rep, cap=_cd_pre, boundary_outcome=rep.get("action_boundary"),
                                            customer_text=a.question, profile_label=_cd_pre.get("profile_label"))
        _pre_kind = _nt_pre.get("kind") or "none"
        _reserve = (len((_nt_pre.get("text") or "").strip()) + 1) if (_pre_kind not in ("none", "internal_handoff")) else 0
    except Exception:
        _reserve = 0
    _ans = "" if rep.get("ignored_auth_turn") else render_customer(rep, a.question, max_chars=max(220, 350 - _reserve))
    rep["customer_answer"] = _ans
    _acts = []
    if _st0 is not None:
        import swas_conversation as _SC
        _ans2, _st1, _acts = _SC.apply_turn(rep, _st0, a.question)
        _rc = _RUNTIME.get("client")
        if _rc is not None and isinstance(getattr(_rc, "instance_regions", None), dict):
            _st1["instance_regions"] = dict(_rc.instance_regions)
        rep["customer_answer"] = _ans2
        rep["conv_state"] = _st1
        rep["conv_actions"] = _acts
        _ans = _ans2
    _cd = rep.get("capability_decision") or {}
    if "closing_ack" in (_acts or []) or "ignore_auth_turn" in (_acts or []) or rep.get("ignored_auth_turn"):
        rep["disclosure_notice"] = {"required": False, "kind": "none", "text": "",
                                    "present": True, "length": 0, "length_ok": True,
                                    "occurrences": 0, "single_mention": True}
        rep["customer_answer"] = _ans
    else:
        # Attach after apply_turn so repeat-guard / re-ask rewrites cannot drop the notice.
        _ans, _notice = _DISCLOSURE.attach_disclosure(
            _ans, rep=rep, cap=_cd, boundary_outcome=rep.get("action_boundary"),
            customer_text=a.question, profile_label=_cd.get("profile_label"), max_chars=350)
        rep["customer_answer"] = _ans
        rep["disclosure_notice"] = _notice
    try:
        import _audit as _AUDIT
        rep["audit_contract"] = _AUDIT.build(rep)
    except Exception:
        pass
    print(text)
    if a.json or a.out:
        blob = json.dumps(rep, ensure_ascii=False, indent=1, default=str)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as fh:
                fh.write(blob)
            print(f"[report] structured JSON -> {a.out}", file=sys.stderr)
        if a.json:
            print("\n=== STRUCTURED ===\n" + blob)
    return code


if __name__ == "__main__":
    sys.exit(main())
