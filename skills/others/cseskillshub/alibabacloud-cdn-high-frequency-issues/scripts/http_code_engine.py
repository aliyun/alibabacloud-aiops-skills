#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CDN HTTP 返回码场景适配器：facts.extract() 事实形状 -> 通用场景结论引擎。

输入事实（scripts/facts.py 的 describe-domain-http-code-data 汇总，均已核验）：
- http_total_count / http_403_count / http_404_count / http_5xx_count
- http_403_ratio / http_404_ratio / http_5xx_ratio
- http_top_error_code（>=400 中 Count/Proportion 最大者；无错误码时缺失）
- reads：接地状态（ok/parse_ok）

口径：Count 可解析时按数量比较；仅有 Proportion（Ratio）时按占比比较。
边界：状态码统计只提示方向（probable），不作 403/404/5xx 的确定根因；
窗口内未见异常不代表特定 URL 正常。缺失/无数据落 UNKNOWN。只读，不联网。
"""
import os
import sys

SDIR = os.path.dirname(os.path.abspath(__file__))
if SDIR not in sys.path:
    sys.path.insert(0, SDIR)
import scenario_engine as _engine  # noqa: E402

SPEC = 'cdn-http-code'
READ_HTTP = 'describe-domain-http-code-data'


def _read_ok(fact, short):
    reads = fact.get('reads')
    if isinstance(reads, dict) and short in reads:
        info = reads[short]
        if isinstance(info, dict):
            return bool(info.get('ok')) and bool(info.get('parse_ok'))
        return False
    return None


def _is_num(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def derive(fact):
    """归一化为 spec 谓词使用的扁平布尔事实。"""
    out = {}
    if not isinstance(fact, dict):
        return out
    grounded = _read_ok(fact, READ_HTTP)
    if grounded is None:
        grounded = 'http_total_count' in fact or 'http_403_ratio' in fact
    if not grounded:
        return out
    total = fact.get('http_total_count')
    c403, c404, c5xx = (fact.get('http_403_count'), fact.get('http_404_count'),
                        fact.get('http_5xx_count'))
    r403, r404, r5xx = (fact.get('http_403_ratio'), fact.get('http_404_ratio'),
                        fact.get('http_5xx_ratio'))
    top = fact.get('http_top_error_code')
    if _is_num(total) and total > 0 and all(_is_num(x) for x in (c403, c404, c5xx)):
        a, b, c = c403, c404, c5xx
    elif all(_is_num(x) for x in (r403, r404, r5xx)):
        a, b, c = r403, r404, r5xx
    else:
        return out  # 字段不足：不产事实，落 UNKNOWN
    out['http_data_ok'] = True
    # 无 >=400 错误码（top 缺失）即窗口内无 4xx/5xx
    out['errors_absent'] = top is None
    out['dom_403'] = a > 0 and a > b and a > c
    out['dom_404'] = b > 0 and b > a and b > c
    out['dom_5xx'] = c > 0 and c > a and c > b
    return out


def diagnose(fact, records=None, domain=None):
    """fact：facts.extract() 形状；records：可选证据记录（仅用于依据标签）。"""
    return _engine.diagnose(derive(fact), records or [], _engine.load_spec(SPEC))
