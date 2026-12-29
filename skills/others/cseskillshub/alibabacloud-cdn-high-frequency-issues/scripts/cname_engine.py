#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CNAME 场景适配器：证据 -> 事实 -> 通用场景结论引擎。"""
import os
import sys

SDIR = os.path.dirname(os.path.abspath(__file__))
if SDIR not in sys.path:
    sys.path.insert(0, SDIR)
import scenario_engine as _engine  # noqa: E402

API_CDN = 'cdn:DescribeCdnDomainDetail'
API_RECORDS = 'alidns:DescribeDomainRecords'
SPEC = 'cname'


def _field(record, name):
    fields = record.get('fields') if isinstance(record, dict) else None
    return fields.get(name) if isinstance(fields, dict) else None


def _first(records, predicate):
    found = [record for record in records if isinstance(record, dict) and predicate(record)]
    return found[0] if found else None


def facts(records):
    cdn = _first(records, lambda r: r.get('api_ref') == API_CDN)
    records_ev = _first(records, lambda r: r.get('api_ref') == API_RECORDS)
    public = _first(records, lambda r: r.get('source_type') == 'dns_public')

    out = {}
    if cdn is None:
        return out
    status = cdn.get('status')
    out['cdn_detail_status'] = status
    out['cdn_not_found'] = status == 'not_found'
    if status != 'ok':
        return out
    cdn_present = bool(_field(cdn, 'DomainName'))
    cdn_cname = (_field(cdn, 'Cname') or '').rstrip('.').lower()
    out.update({
        'cdn_present': cdn_present,
        'cdn_status': (_field(cdn, 'DomainStatus') or '').lower(),
        'cdn_cname_present': bool(cdn_cname),
    })

    provider_ok = bool(records_ev and records_ev.get('status') == 'ok')
    out['provider_ok'] = provider_ok
    if provider_ok:
        exists = _field(records_ev, 'RecordExists')
        rtype = (_field(records_ev, 'RecordType') or '').upper()
        rvalue = (_field(records_ev, 'RecordValue') or '').rstrip('.').lower()
        out['record_exists'] = bool(exists)
        out['record_type_cname'] = rtype == 'CNAME' if rtype else None
        out['record_enabled'] = _field(records_ev, 'RecordEnabled')
        out['record_conflict'] = _field(records_ev, 'Conflict')
        if rtype == 'CNAME' and rvalue and cdn_cname:
            out['value_match'] = rvalue == cdn_cname
        elif rtype == 'CNAME' and not rvalue:
            out['value_match'] = None

    public_ok = bool(public and public.get('status') == 'ok')
    out['public_ok'] = public_ok
    if public_ok:
        out['public_present'] = bool(_field(public, 'CnamePresent'))
        out['public_match'] = _field(public, 'ChainMatches')
    return out


def diagnose(records, domain=None):
    return _engine.diagnose(facts(records), records, _engine.load_spec(SPEC))
