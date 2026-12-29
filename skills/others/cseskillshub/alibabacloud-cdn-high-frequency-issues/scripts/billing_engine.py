#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CDN 计费资源场景适配器：facts.extract() 事实形状 -> 通用场景结论引擎。

输入事实（由事实抽取模块提供）：
- available_num：账户可用余额数值
- packages / cdn_packages：资源包清单与 CDN 过滤结果
- scope：域名加速范围
- reads / package_page_complete：接地与分页完整性
- cdn_package_expired / cdn_package_expiring：CDN 资源包到期摘要（facts.extract
  基于已核验 ExpiryTime 形态、可明确解析时产出；缺失不产事实）
- bill_cycle / bill_total_count / bill_item_count / bill_page_complete：
  QueryBill 最小摘要（仅存放，不参与结论，不做金额计算）

边界：不做金额计算，不猜账单金额/折扣/退款；region 内地判定用显式标记集，
未知取值不视为内地（保守，不误报）。到期判断以资源包读取成功且到期时间
可明确解析为前提；时间类事实由 facts.extract 在抽取时计算（参考时间可注入），
引擎本身不取时钟。只读，不联网，不执行动作。
"""
import os
import sys

SDIR = os.path.dirname(os.path.abspath(__file__))
if SDIR not in sys.path:
    sys.path.insert(0, SDIR)
import scenario_engine as _engine  # noqa: E402

SPEC = 'cdn-billing'
READ_BALANCE = 'query-account-balance'
READ_PACKAGES = 'query-resource-package-instances'
READ_BILL = 'query-bill'
BILL_REF = 'bssopenapi:QueryBill'
MAINLAND_MARKERS = ('china', 'cn', 'domestic', 'mainland',
                    '中国内地', '内地', '中国大陆')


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


def _is_cdn(package):
    """与事实抽取层的 CDN/DCDN 过滤口径一致。"""
    products = package.get('products') or []
    return (any(str(item).lower() in ('cdn', 'dcdn') for item in products)
            or 'cdn' in str(package.get('commodity', '')).lower())


def _is_mainland(region):
    if region is None:
        return False
    text = str(region).strip().lower()
    if not text:
        return False
    return text in MAINLAND_MARKERS or text.startswith('cn-')


def derive(fact):
    """把 facts.extract() 形状归一化为 spec 谓词使用的扁平事实。"""
    out = {}
    if not isinstance(fact, dict):
        return out
    reads = fact.get('reads')
    if isinstance(reads, dict):
        # 有 reads 映射时只看实际读取是否成功；f['packages']/f['cdn_packages']
        # 由 facts.extract 恒初始化，不能当作已接地。
        balance_ok = _read_ok(fact, READ_BALANCE) is True
        packages_ok = _read_ok(fact, READ_PACKAGES) is True
    else:
        balance_ok = 'available_num' in fact
        packages_ok = 'packages' in fact or 'cdn_packages' in fact
    out['balance_ok'] = bool(balance_ok)
    out['packages_ok'] = bool(packages_ok)
    if balance_ok:
        num = _num(fact.get('available_num'))
        if num is not None:
            out['arrears'] = num <= 0
    if packages_ok:
        # facts.extract() 成功读取时总会给出分页完整性；显式不完整时
        # 不确认“没有 CDN 资源包”（后续页可能还有）。
        out['packages_complete'] = bool(fact.get('package_page_complete', True))
        cdn = fact.get('cdn_packages')
        if not isinstance(cdn, list):
            packages = fact.get('packages')
            cdn = ([p for p in packages if isinstance(p, dict) and _is_cdn(p)]
                   if isinstance(packages, list) else None)
        if isinstance(cdn, list):
            out['cdn_empty'] = not cdn
            remaining = [_num(p.get('remaining')) if isinstance(p, dict) else None
                         for p in cdn]
            out['package_exhausted'] = any(r is not None and r <= 0
                                           for r in remaining)
            # 到期摘要：facts.extract 已按 CDN 过滤并严格解析
            # ExpiryTime；此处只消费布尔事实，读取未接地时不产出。
            if cdn and fact.get('cdn_package_expired'):
                out['package_expired'] = True
            if cdn and fact.get('cdn_package_expiring'):
                out['package_expiring'] = True
            scope = str(fact.get('scope') or '').strip().lower()
            out['scope_overseas'] = scope == 'overseas'
            out['region_mismatch'] = (
                bool(cdn) and out['scope_overseas']
                and all(isinstance(p, dict) and _is_mainland(p.get('region'))
                        for p in cdn))
    return out


def diagnose(fact, records=None, domain=None):
    """fact：facts.extract() 形状；records：可选证据记录（仅用于依据标签）。"""
    recs = list(records or [])
    reads = fact.get('reads') if isinstance(fact, dict) else None
    if isinstance(reads, dict):
        info = reads.get(READ_BILL)
        if isinstance(info, dict) and info.get('ok') and info.get('parse_ok') \
                and not any(isinstance(r, dict)
                            and (r.get('api_ref') == BILL_REF
                                 or r.get('source_type') == BILL_REF)
                            for r in recs):
            recs.append({'api_ref': BILL_REF})
    return _engine.diagnose(derive(fact), recs, _engine.load_spec(SPEC))
