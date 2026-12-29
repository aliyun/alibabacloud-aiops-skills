#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CDN 配额/限流场景适配器：facts.extract() 事实形状 -> 通用场景结论引擎。

输入事实（均为已核验字段）：
- refresh_url_remain / preload_remain / dir_remain / domain_quota：配额（describe-cdn-user-quota）
- domains：DescribeUserDomains 列表，可 len()
- bps_peak_gbps：带宽峰值（describe-domain-bps-data）
- domain_status：域名状态（describe-cdn-domain-detail）
- cap_offline：由 diagnose.predicates 接地注入（域名 offline + 封顶信号）
- reads：各 API 接地状态（ok/parse_ok）

边界：配额耗尽/域名满为 confirmed（以读取成功为前提）；限流/封顶/带宽结论仅
probable/unverified，不作确定根因；带宽峰值低不能排除限流。缺失 != 否定，落 UNKNOWN。
详情接地且域名离线/停用、但无封顶信号时，派生 offline_without_cap_signal，
由 spec 给 unverified 方向提示（封顶/平台限流/欠费/违规/后台操作均可能），不猜根因；
详情未接地时不凭 cap_offline 布尔或猜测输出。
只读，不联网，不执行动作。
"""
import os
import sys

SDIR = os.path.dirname(os.path.abspath(__file__))
if SDIR not in sys.path:
    sys.path.insert(0, SDIR)
import scenario_engine as _engine  # noqa: E402

SPEC = 'cdn-quota-throttle'
READ_QUOTA = 'describe-cdn-user-quota'
READ_DOMAINS = 'describe-user-domains'
READ_BPS = 'describe-domain-bps-data'
READ_DETAIL = 'describe-cdn-domain-detail'
# 与 cert_engine / origin_engine 的 OFFLINE_STATES 一致
OFFLINE_STATES = ('offline', 'stopped', 'deleted', 'locked')
# 与集中阈值表 THRESHOLDS['bandwidth_report_gbps'] 一致（突发带宽超过 10Gbps 需报备）
BANDWIDTH_REPORT_GBPS = 10
REMAIN_KEYS = ('refresh_url_remain', 'preload_remain', 'dir_remain')


def _read_ok(fact, short):
    """读取接地：ok 且 parse_ok。无接地信息返回 None（回退字段存在性）。"""
    reads = fact.get('reads')
    if isinstance(reads, dict) and short in reads:
        info = reads[short]
        if isinstance(info, dict):
            return bool(info.get('ok')) and bool(info.get('parse_ok'))
        return False
    return None


def _num(value):
    try:
        return float(str(value).replace(',', '').strip())
    except (TypeError, ValueError):
        return None


def derive(fact):
    """把 facts.extract() 形状归一化为 spec 谓词使用的扁平布尔事实。"""
    out = {}
    if not isinstance(fact, dict):
        return out
    quota_ok = _read_ok(fact, READ_QUOTA)
    if quota_ok is None:
        quota_ok = any(k in fact for k in REMAIN_KEYS + ('domain_quota',))
    domains_ok = _read_ok(fact, READ_DOMAINS)
    if domains_ok is None:
        domains_ok = 'domains' in fact
    bps_ok = _read_ok(fact, READ_BPS)
    if bps_ok is None:
        bps_ok = 'bps_peak_gbps' in fact
    detail_ok = _read_ok(fact, READ_DETAIL)
    if detail_ok is None:
        detail_ok = 'domain_status' in fact

    # 域名配额满：domain_quota 存在且 len(domains) >= domain_quota（两侧均需接地）
    quota = _num(fact.get('domain_quota'))
    domains = fact.get('domains')
    if quota_ok and domains_ok and quota is not None and isinstance(domains, list):
        out['quota_domain_full'] = len(domains) >= quota

    if quota_ok:
        for key, flag in (('refresh_url_remain', 'refresh_exhausted'),
                          ('preload_remain', 'preload_exhausted'),
                          ('dir_remain', 'dir_exhausted')):
            num = _num(fact.get(key))
            if num is not None:
                out[flag] = num <= 0
        remains = [_num(fact.get(k)) for k in REMAIN_KEYS]
        if all(r is not None for r in remains):
            out['quota_available'] = all(r > 0 for r in remains)

    # cap_offline 已由 diagnose.predicates 接地（detail_ok + offline + 封顶信号）。
    # 详情未接地时不输出 cap_offline=True，不凭布尔猜测封顶下线。
    if detail_ok and fact.get('cap_offline'):
        out['cap_offline'] = True

    # 离线/停用但现有只读证据无封顶信号 -> unverified 方向提示（不猜根因）。
    if detail_ok:
        status = str(fact.get('domain_status') or '').strip().lower()
        if status in OFFLINE_STATES and not out.get('cap_offline'):
            out['offline_without_cap_signal'] = True

    if bps_ok:
        peak = _num(fact.get('bps_peak_gbps'))
        if peak is not None:
            out['bps_high'] = peak > BANDWIDTH_REPORT_GBPS
            out['bps_low'] = peak < BANDWIDTH_REPORT_GBPS
    return out


def diagnose(fact, records=None, domain=None):
    """fact：facts.extract() 形状；records：可选证据记录（仅用于依据标签）。"""
    return _engine.diagnose(derive(fact), records or [], _engine.load_spec(SPEC))
