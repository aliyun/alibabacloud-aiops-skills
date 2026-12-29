#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CDN 域名状态场景适配器：复用通用场景结论引擎。

只读 CLI 核验：
- alidns DescribeDomains/DescribeDomainRecords 提供 zone 托管与归属验证 TXT
  存在性事实（facts.extract 只保留 RR/Type/Status 与值形态布尔，无记录值明文）；
- diagnose_facts 的 cdn_not_found 改为按详情读取的 NotFound/NotExist 错误码接地
  （此前硬编码 False；records 路径 facts() 行为不变）；
- 新结论 DOMAIN_TXT_MISSING / DOMAIN_OWNERSHIP_UNCONFIRMED 仅在 DNS 读取接地时
  触发；未知归属不得判定为被其他账号占用；
- 官方文档核验：DescribeCdnDomainConfigs 的 http_force /
  https_force（enable、http_rewrite/https_rewrite，仅支持 301/308）互斥；两项
  同时存在（即使开关为 off 也属于已存在配置）-> DOMAIN_REDIRECT_CONFLICT；
  单项开启 -> 对应强制跳转配置结论。只判配置存在/开关/冲突，不把跳转异常
  归因于单一配置，也不输出内部函数名。
- TXT 期望值对比（MISMATCH）未接入期望值读取，不启用。
"""
import os
import sys

SDIR = os.path.dirname(os.path.abspath(__file__))
if SDIR not in sys.path:
    sys.path.insert(0, SDIR)
import scenario_engine as _engine  # noqa: E402

API_CDN = 'cdn:DescribeCdnDomainDetail'
API_CONFIGS = 'cdn:DescribeCdnDomainConfigs'
SPEC = 'cdn-domain-state'
READ_DETAIL = 'describe-cdn-domain-detail'
READ_CONFIGS = 'describe-cdn-domain-configs'
READ_ZONES = 'describe-domains'
READ_RECORDS = 'describe-domain-records'
API_ZONES = 'alidns:DescribeDomains'
API_RECORDS = 'alidns:DescribeDomainRecords'
NOT_FOUND_MARKERS = ('NotFound', 'NotExist')
HTTP_FORCE = 'http_force'
HTTPS_FORCE = 'https_force'


def _field(record, name):
    fields = record.get('fields') if isinstance(record, dict) else None
    return fields.get(name) if isinstance(fields, dict) else None


def _read_ok(fact, short):
    """读取接地：ok 且 parse_ok。无接地信息返回 None（不产 DNS 事实）。"""
    reads = fact.get('reads')
    if isinstance(reads, dict) and short in reads:
        info = reads[short]
        if isinstance(info, dict):
            return bool(info.get('ok')) and bool(info.get('parse_ok'))
        return False
    return None


def _detail_not_found(fact):
    """详情读取失败且错误码明确 NotFound/NotExist -> 域名不在当前账号。

    已核验错误码形态（只读 CLI）：InvalidDomain.NotFound。
    其它失败（权限/超时/不可解析/错误码缺失）不算 NotFound（缺失 ≠ 否定）。
    """
    reads = fact.get('reads')
    if not isinstance(reads, dict):
        return False
    info = reads.get(READ_DETAIL)
    if not isinstance(info, dict) or info.get('ok') or info.get('parse_ok'):
        return False
    code = str(info.get('err_code') or '')
    return any(marker in code for marker in NOT_FOUND_MARKERS)


def _dns_facts(fact, domain):
    """zone 托管 / 归属验证 TXT 方向事实：只在读取接地时产出。

    TXT 检查仅对“目标域名 == zone 顶点”的已核验形态启用（RR=verification 的
    TXT；值形态 verify_+32 位小写十六进制布尔）；子域名 -> 根域名 zone 的 TXT
    布置本轮不启用（语义边界见 spec boundaries）。记录存在性不解释 Status
    （暂停/启用语义未核验，存在即存在，宁少报不误报）。
    """
    out = {}
    if not isinstance(domain, str) or not domain.strip():
        return out
    target = domain.strip().rstrip('.').lower()
    if _read_ok(fact, READ_ZONES):
        zones = fact.get('dns_zones')
        if isinstance(zones, list):
            names = [str(z).strip().rstrip('.').lower() for z in zones
                     if isinstance(z, str) and z.strip()]
            matched = [z for z in names if target == z or target.endswith('.' + z)]
            zone = max(matched, key=len) if matched else None
            out['dns_zone_hosted'] = zone is not None
            out['dns_zone_apex'] = zone is not None and zone == target
    if out.get('dns_zone_apex') and _read_ok(fact, READ_RECORDS):
        records = fact.get('dns_records')
        if isinstance(records, list):
            out['txt_check_ok'] = True
            out['dns_records_complete'] = bool(fact.get('dns_records_page_complete'))
            matched = [r for r in records if isinstance(r, dict)
                       and str(r.get('type') or '').upper() == 'TXT'
                       and str(r.get('rr') or '').strip().lower() == 'verification']
            out['txt_verification_present'] = bool(matched)
            out['txt_value_shape_ok'] = bool(matched) and all(
                bool(r.get('verify_shape')) for r in matched)
    return out


def _with_dns_records(records, derived, redirect_facts=None):
    """依据标签：DNS / 跳转配置事实实际产出时补充对应证据引用。"""
    out = list(records or [])
    refs = {r.get('api_ref') for r in out if isinstance(r, dict)}
    if 'dns_zone_hosted' in derived and API_ZONES not in refs:
        out.append({'api_ref': API_ZONES})
    if 'txt_check_ok' in derived and API_RECORDS not in refs:
        out.append({'api_ref': API_RECORDS})
    if redirect_facts and API_CONFIGS not in refs:
        out.append({'api_ref': API_CONFIGS})
    return out


def _redirect_facts(fact):
    """强制 HTTP/HTTPS 跳转配置事实：官方文档核验。

    http_force/https_force 均含 enable（on/off）；跳转方式 http_rewrite/
    https_rewrite 仅支持 301/308（不据此单独产结论）。官方文档明确两者互斥，
    即使开关为 off 也属于已存在配置，因此两项同时存在即冲突。只在配置读取
    接地时产出；开关缺失/未知不推断为开启，不保留/输出任何内部函数名。
    """
    out = {}
    if not isinstance(fact, dict):
        return out
    funcs = fact.get('functions')
    if not isinstance(funcs, list):
        return out
    reads = fact.get('reads')
    if isinstance(reads, dict) and READ_CONFIGS in reads:
        info = reads.get(READ_CONFIGS)
        if not (isinstance(info, dict) and info.get('ok') and info.get('parse_ok')):
            return out
    by_name = {}
    for entry in funcs:
        if isinstance(entry, dict) and isinstance(entry.get('name'), str):
            args = entry.get('args') if isinstance(entry.get('args'), dict) else {}
            by_name.setdefault(entry['name'], []).append(args)

    def enabled(args_list):
        return any(str(args.get('enable') or '').strip().lower() == 'on'
                   for args in args_list if isinstance(args, dict))

    http_funcs = by_name.get(HTTP_FORCE)
    https_funcs = by_name.get(HTTPS_FORCE)
    if http_funcs is not None and https_funcs is not None:
        out['redirect_conflict'] = True
    if https_funcs is not None and enabled(https_funcs):
        out['redirect_https_enabled'] = True
    if http_funcs is not None and enabled(http_funcs):
        out['redirect_http_enabled'] = True
    return out


def facts(records):
    cdn = next((record for record in records
                if isinstance(record, dict) and record.get('api_ref') == API_CDN), None)
    if cdn is None:
        return {}
    status = cdn.get('status')
    out = {'cdn_not_found': status == 'not_found'}
    if status != 'ok':
        return out
    out['cdn_present'] = bool(_field(cdn, 'DomainName'))
    out['cdn_status'] = (_field(cdn, 'DomainStatus') or '').lower()
    out['cdn_cname_present'] = bool(_field(cdn, 'Cname'))
    return out


def diagnose_facts(fact, records=None, domain=None):
    """v1 facts.extract() 形状 -> 域名状态结论。"""
    out = {}
    derived = {}
    redirect_facts = {}
    if isinstance(fact, dict):
        status = str(fact.get('domain_status') or '').strip().lower()
        out['cdn_not_found'] = _detail_not_found(fact)
        out['cdn_present'] = bool(fact.get('domain_status') or fact.get('cname'))
        out['cdn_status'] = status
        out['cdn_cname_present'] = bool(fact.get('cname'))
        derived = _dns_facts(fact, domain)
        redirect_facts = _redirect_facts(fact)
        out.update(derived)
        out.update(redirect_facts)
    return _engine.diagnose(out, _with_dns_records(records, derived, redirect_facts),
                            _engine.load_spec(SPEC))


def diagnose(records, domain=None):
    return _engine.diagnose(facts(records), records, _engine.load_spec(SPEC))
