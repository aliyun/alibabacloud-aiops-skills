#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Apply scenario conclusion engines to v1 facts when the question matches.

guide/handoff（指南卡 C / 转交卡 D）goal 不走诊断引擎，直接返回固定模板结论；
不采集账号证据、不生成 hypotheses、不输出 confirmed/probable 诊断状态。
"""
import os
import re
import sys

SDIR = os.path.dirname(os.path.abspath(__file__))
if SDIR not in sys.path:
    sys.path.insert(0, SDIR)

import billing_engine
import cert_engine
import domain_state_engine
import origin_engine
import access_control_engine
import http_code_engine
import quota_throttle_engine
import scenario_engine as _scenario_engine
import v2_non_diagnosis as ND

CERT_RE = re.compile(r'证书|https|ssl|cert', re.I)
ORIGIN_RE = re.compile(r'回源|源站|502|504|端口|协议|sni', re.I)
BILLING_RE = re.compile(r'欠费|余额|资源包|抵扣|用量|流量包|账单|扣费|计费', re.I)
STATE_RE = re.compile(r'停用|离线|添加|接入|找不到|待配置|未配置', re.I)
QUOTA_RE = re.compile(r'配额|提额|限流|限速|封顶|刷新.*次数|预热.*次数|带宽.*(限|超|慢)', re.I)
HTTP_CODE_RE = re.compile(r'403|404|forbidden|not found|访问被拒', re.I)
ACCESS_RE = re.compile(r'referer|防盗链|url.?鉴权|签名|ip.*(黑|白)名单|区域封禁|地域封禁', re.I)

# 新增场景的适用 area（与 evidence.py 的只读表一致）：
# - 访问控制配置在 access-diagnosis / domain-cert-config 均会读取；
# - HTTP 状态码仅在 access-diagnosis 读取（domain-cert-config 无该读，落 UNKNOWN 后放行）；
# - 配额在 billing-quota 读取，限流/带宽症状可落在 access-diagnosis。
ACCESS_AREAS = ('access-diagnosis', 'domain-cert-config')
HTTP_AREAS = ('access-diagnosis', 'domain-cert-config')
QUOTA_AREAS = ('billing-quota', 'access-diagnosis', 'cdn-quota')

# v2 显式 goal -> 引擎的直接映射（不经 _select_new 的“403 优先 access_control”改道）。
# 新增四类 A 类场景复用既有 v1 引擎；focus 过滤仅作用于 access_control_engine，
# 对这四个引擎不生效（SCENARIO_FOCUS 未登记它们，focus=None）。
GOAL_ENGINES = {
    'quota_throttle_diagnosis': quota_throttle_engine,
    'http_code_diagnosis': http_code_engine,
    'referer_diagnosis': access_control_engine,
    'url_auth_diagnosis': access_control_engine,
    'ip_region_diagnosis': access_control_engine,
    'billing_diagnosis': billing_engine,
    'cert_diagnosis': cert_engine,
    'domain_state_diagnosis': domain_state_engine,
    'origin_diagnosis': origin_engine,
}

# focus 存在且选中 access_control_engine 时，只允许与 focus 对应的结论；
# 其余结论返回 None，让 v2 落证据不足，不误用其他访问控制根因。
# referer/url_auth 各自允许新增的配置语义结论；ip_region 加入 IP ACL XFF/IPv6
# 语义结论；url_auth 加入时间参数语义结论。
FOCUS_CONCLUSIONS = {
    'referer': frozenset({'ACCESS_CONTROL_REFERER', 'ACCESS_CONTROL_MULTIPLE',
                          'ACCESS_CONTROL_REFERER_EMPTY_DENIED',
                          'ACCESS_CONTROL_REFERER_INVALID_ENTRY'}),
    'url_auth': frozenset({'ACCESS_CONTROL_URL_AUTH', 'ACCESS_CONTROL_MULTIPLE',
                           'ACCESS_CONTROL_URL_AUTH_KEY_MISSING',
                           'ACCESS_CONTROL_URL_AUTH_PRESENT_NO_403',
                           'ACCESS_CONTROL_URL_AUTH_TIME_MISMATCH'}),
    'ip_region': frozenset({'ACCESS_CONTROL_IP', 'ACCESS_CONTROL_REGION',
                            'ACCESS_CONTROL_MULTIPLE',
                            'ACCESS_CONTROL_IP_XFF_ONLY',
                            'ACCESS_CONTROL_IP_IPV6_FORMAT'}),
}

# focus 过滤时额外允许的“非根因”结论：未查到域名级访问控制配置（ABSENT）不指向
# 其他访问控制根因，可作为本 focus 的对客结论；其余 focus 外的根因仍不误报。
FOCUS_SAFE_CONCLUSIONS = frozenset({'ACCESS_CONTROL_ABSENT'})

# 显式 v2 场景 goal -> 关键观测相关性 area（详情按场景过滤关键观测）。
GOAL_OBSERVATION_AREAS = {
    'quota_throttle_diagnosis': 'quota',
    'http_code_diagnosis': 'access',
    'referer_diagnosis': 'access',
    'url_auth_diagnosis': 'access',
    'ip_region_diagnosis': 'access',
    'billing_diagnosis': 'billing',
    'cert_diagnosis': 'cert',
    'domain_state_diagnosis': 'domain_state',
    'origin_diagnosis': 'origin',
}

READ_API = {
    'describe-cdn-domain-detail': 'cdn:DescribeCdnDomainDetail',
    'query-account-balance': 'bssopenapi:QueryAccountBalance',
    'query-resource-package-instances': 'bssopenapi:QueryResourcePackageInstances',
    'describe-cdn-user-quota': 'cdn:DescribeCdnUserQuota',
    'describe-user-domains': 'cdn:DescribeUserDomains',
    'describe-domain-bps-data': 'cdn:DescribeDomainBpsData',
    'describe-domain-http-code-data': 'cdn:DescribeDomainHttpCodeData',
    'describe-cdn-domain-configs': 'cdn:DescribeCdnDomainConfigs',
}


def _records(ev, goal=None):
    area = GOAL_OBSERVATION_AREAS.get(goal)
    records = []
    for read in (ev or {}).get('reads', []) or []:
        if not isinstance(read, dict):
            continue
        api = read.get('api')
        parts = api.split() if isinstance(api, str) else []
        short = parts[1] if len(parts) >= 2 else ''
        ref = READ_API.get(short)
        if ref:
            record = {'api_ref': ref}
            if area:
                record['area'] = area
            status = read.get('status')
            if isinstance(status, str) and status.strip():
                record['status'] = status.strip()
            elif read.get('ok') is True:
                record['status'] = 'ok'
            elif read.get('ok') is False:
                record['status'] = 'error'
            error_code = read.get('error_code')
            if error_code is None:
                error_code = read.get('code')
            if error_code:
                record['error_code'] = str(error_code)
            fields = read.get('fields')
            record['fields'] = fields if isinstance(fields, dict) else {}
            records.append(record)
    return records


def _unknown_conclusion(engine, records):
    """渲染该引擎 spec 的 UNKNOWN（证据不足）结论；无法渲染返回 None。"""
    spec_name = getattr(engine, 'SPEC', None)
    if not isinstance(spec_name, str) or not spec_name:
        return None
    try:
        spec = _scenario_engine.load_spec(spec_name)
    except (OSError, ValueError):
        return None
    for item in spec.get('conclusions') or []:
        if isinstance(item, dict) and str(item.get('id', '')).endswith('UNKNOWN'):
            return _scenario_engine.render(item, records, spec)
    return None


def _access_config_present(facts):
    """403/404 问题是否已有访问控制配置事实（>=1 类），用于 access_control 优先。"""
    try:
        derived = access_control_engine.derive(facts)
    except Exception:
        return False
    return bool(derived.get('configs_ok')) and derived.get('access_control_count', 0) >= 1


def is_non_diagnosis_goal(goal):
    """goal 是否为已登记的指南卡/转交卡 goal（未登记一律 False）。"""
    return ND.is_non_diagnosis_goal(goal)


def non_diagnosis_conclusion(goal):
    """指南卡/转交卡固定模板结论；未登记或模板非法 -> None（fail-closed）。"""
    return ND.conclusion(goal)


def _select_new(question, area, facts):
    """新增三类场景的问题匹配，按任务优先级：
    1 明确访问控制 -> access_control；
    2 403/404 -> http_code（若已有访问控制配置事实则 access_control 优先）；
    3 配额/限流 -> quota_throttle。
    不覆盖 CNAME（v2 处理）与无关咨询（consult 不在适用 area）。
    """
    if area in ACCESS_AREAS and ACCESS_RE.search(question):
        return access_control_engine
    if area in HTTP_AREAS and HTTP_CODE_RE.search(question):
        if area in ACCESS_AREAS and _access_config_present(facts):
            return access_control_engine
        return http_code_engine
    if area in QUOTA_AREAS and QUOTA_RE.search(question):
        return quota_throttle_engine
    return None


def apply(question, ev, facts, domain=None, focus=None, goal=None):
    if not isinstance(facts, dict):
        return None
    if goal is not None and ND.is_non_diagnosis_goal(goal):
        # 指南卡/转交卡：固定模板优先，不选诊断引擎、不读证据事实。
        return non_diagnosis_conclusion(goal)
    area = (ev or {}).get('area')
    records = _records(ev, goal=goal)
    engine = None
    if goal is not None:
        # v2 显式 goal：按 goal 直接选引擎；未登记的 goal 不猜测。
        engine = GOAL_ENGINES.get(goal)
        if engine is None:
            return None
    else:
        if area == 'billing-quota' and BILLING_RE.search(question or ''):
            engine = billing_engine
        elif area == 'domain-cert-config' and CERT_RE.search(question or ''):
            engine = cert_engine
        elif area == 'access-diagnosis' and ORIGIN_RE.search(question or ''):
            engine = origin_engine
        elif area in ('access-diagnosis', 'domain-cert-config') and STATE_RE.search(question or ''):
            engine = domain_state_engine
        if engine is None:
            engine = _select_new(question or '', area, facts)
    if engine is None:
        return None
    detail_area = GOAL_OBSERVATION_AREAS.get(goal) or area
    with _scenario_engine.detail_context(facts=facts, area=detail_area):
        diagnose = getattr(engine, 'diagnose_facts', engine.diagnose)
        out = diagnose(facts, records, domain)
        if not out:
            return None
        cid = out.get('conclusion_id', '')
        if cid.endswith('UNKNOWN'):
            # v2 显式 goal：UNKNOWN 即本场景 spec 的 v3“证据不足”结论（unverified）。
            # 返回 None 会让 pipeline 落通用输出校验渲染：其详情按全量证据派生，
            # 混入无关观测后超过 v3 的 12 行上限，被校验误拒为 SAFE_TEXT。
            return out if goal is not None else None
        if focus and engine is access_control_engine \
                and cid not in FOCUS_CONCLUSIONS.get(focus, frozenset()) \
                and cid not in FOCUS_SAFE_CONCLUSIONS:
            # focus 外的其他访问控制根因不误报；v2 回落本 spec 的 UNKNOWN 证据不足结论。
            return _unknown_conclusion(engine, records) if goal is not None else None
        return out
