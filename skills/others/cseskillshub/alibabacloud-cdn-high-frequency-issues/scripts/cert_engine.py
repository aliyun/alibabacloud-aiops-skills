#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CDN 证书部署场景适配器：facts.extract() 事实形状 -> 通用场景结论引擎。

输入事实（由事实抽取模块提供）：
- cert_status：ServerCertificateStatus，部署判断的唯一依据
- domain_status：域名状态
- ssl_protocol：可选兼容字段，不作为部署判断依据
- reads：接地状态
- cert_info_ok / cert_expired / cert_expiring：证书详情读取成功标记与到期
  判断（facts.extract 基于已核验 CertInfos.CertInfo[] 与可明确解析
  的 CertExpireTime 产出；读取失败/字段不足/时间不可解析时不产出）。

边界：到期判断以证书详情读取成功且到期时间可明确解析为前提；SAN/绑定域名
覆盖不做判断（响应无已核验 SAN 语义，不猜测）；不输出证书内容/私钥；
只读，不联网。时间类事实由 facts.extract 在抽取时计算（参考时间可注入），
引擎本身不取时钟，保证合成事实测试确定性。
"""
import os
import sys

SDIR = os.path.dirname(os.path.abspath(__file__))
if SDIR not in sys.path:
    sys.path.insert(0, SDIR)
import scenario_engine as _engine  # noqa: E402

SPEC = 'cdn-cert'
READ_DETAIL = 'describe-cdn-domain-detail'
READ_CERT_INFO = 'describe-domain-certificate-info'
CERT_INFO_REF = 'cdn:DescribeDomainCertificateInfo'
OFFLINE_STATES = ('offline', 'stopped', 'deleted', 'locked')
CERT_OFF_VALUES = ('off', 'missing', '')


def _read_ok(fact, short):
    """读取接地：ok 且 parse_ok。无接地信息返回 None（回退字段存在性）。"""
    reads = fact.get('reads')
    if isinstance(reads, dict) and short in reads:
        info = reads[short]
        if isinstance(info, dict):
            return bool(info.get('ok')) and bool(info.get('parse_ok'))
        return False
    return None


def derive(fact):
    """把 facts.extract() 形状归一化为 spec 谓词使用的扁平事实。

    cert_status 键缺失视为字段不足（UNKNOWN）；键存在但为空值视为未部署。
    ssl_protocol 不参与谓词，避免用未核验的兼容字段判断部署。
    证书到期谓词独立于域名详情接地：详情读取失败但证书详情读取成功时，
    仍可给出到期结论；证书详情未接地/未产出事实时不新增任何到期谓词。
    """
    out = {}
    if not isinstance(fact, dict):
        return out
    grounded = _read_ok(fact, READ_DETAIL)
    if grounded is None:
        grounded = 'cert_status' in fact or 'domain_status' in fact
    out['detail_ok'] = bool(grounded)
    info_grounded = _read_ok(fact, READ_CERT_INFO)
    if info_grounded is None:
        info_ok = bool(fact.get('cert_info_ok'))
    else:
        info_ok = info_grounded and bool(fact.get('cert_info_ok'))
    if info_ok:
        if fact.get('cert_expired'):
            out['cert_expired'] = True
        if fact.get('cert_expiring'):
            out['cert_expiring'] = True
    if not grounded:
        return out
    status = str(fact.get('domain_status') or '').strip().lower()
    out['domain_offline'] = status in OFFLINE_STATES
    if 'cert_status' in fact:
        cert = fact.get('cert_status')
        norm = str(cert).strip().lower() if cert is not None else ''
        out['cert_off'] = norm in CERT_OFF_VALUES
        out['cert_on'] = norm == 'on'
    return out


def diagnose(fact, records=None, domain=None):
    """fact：facts.extract() 形状；records：可选证据记录（仅用于依据标签）。"""
    recs = list(records or [])
    reads = fact.get('reads') if isinstance(fact, dict) else None
    if isinstance(reads, dict):
        info = reads.get(READ_CERT_INFO)
        if isinstance(info, dict) and info.get('ok') and info.get('parse_ok') \
                and not any(isinstance(r, dict)
                            and (r.get('api_ref') == CERT_INFO_REF
                                 or r.get('source_type') == CERT_INFO_REF)
                            for r in recs):
            recs.append({'api_ref': CERT_INFO_REF})
    return _engine.diagnose(derive(fact), recs, _engine.load_spec(SPEC))
