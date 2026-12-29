#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CDN 回源配置场景适配器：facts.extract() 事实形状 -> 通用场景结论引擎。

输入是事实抽取模块 extract() 产出的事实字典（测试用合成 facts）：
- domain_status：域名状态
- sources：源站列表，元素 type/content/port
- cert_status：可选，仅作边界说明，不参与本场景谓词
- http_5xx_count / http_5xx_ratio / http_top_error_code：近期状态码统计
  （由 describe-domain-http-code-data 响应汇总）；用于 5xx 关联
  方向结论（probable），不作为确定根因
- reads：各 API 接地状态，用于区分读取失败与否定事实
- functions（官方文档核验）：set_req_host_header.domain_name
  为默认回源 HOST；forward_scheme 含 enable（on/off）、scheme_origin
  （http/https/follow，缺省 follow）、scheme_origin_port（自定义回源端口）。
  仅产存在性/枚举/标准布尔事实，不保留/不输出 HOST 原文或端口值。

边界：状态码统计只提示方向（probable），不声称 5xx/回源超时的确定根因；
不读取/不输出源站 content 原文与回源 HOST 原文；配置存在不等于故障；
证书部署问题走 cdn-cert 场景。只读，不联网，不执行动作。
"""
import os
import sys

SDIR = os.path.dirname(os.path.abspath(__file__))
if SDIR not in sys.path:
    sys.path.insert(0, SDIR)
import scenario_engine as _engine  # noqa: E402

SPEC = 'cdn-origin'
READ_DETAIL = 'describe-cdn-domain-detail'
READ_HTTP = 'describe-domain-http-code-data'
READ_CONFIGS = 'describe-cdn-domain-configs'
OFFLINE_STATES = ('offline', 'stopped', 'deleted', 'locked')
STANDARD_PORTS = (80, 443)
HOST_HEADER_FN = 'set_req_host_header'
FORWARD_SCHEME_FN = 'forward_scheme'
ORIGIN_SCHEMES = ('http', 'https', 'follow')


def _read_ok(fact, short):
    """读取接地：ok 且 parse_ok。无接地信息返回 None（回退字段存在性）。"""
    reads = fact.get('reads')
    if isinstance(reads, dict) and short in reads:
        info = reads[short]
        if isinstance(info, dict):
            return bool(info.get('ok')) and bool(info.get('parse_ok'))
        return False
    return None


def _port(value):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _is_num(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _error_code(value):
    """整数或可转整数的状态码；bool/None/不可解析返回 None。"""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if value.is_integer() else None
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _config_facts(fact):
    """从 DescribeCdnDomainConfigs 解析回源 HOST / 协议事实（只在配置读取接地时）。

    官方文档核验：
    - set_req_host_header：domain_name 为回源 HOST 头内容；只保留存在性布尔。
    - forward_scheme：enable（on/off）；scheme_origin 取值 http/https/follow
      （不配置时默认为 follow）；scheme_origin_port 为自定义回源端口。
      只保留存在性/枚举与自定义端口布尔，不保留端口值或函数名到回答。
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

    host_list = by_name.get(HOST_HEADER_FN)
    if host_list is not None:
        configured = any(
            isinstance(args, dict)
            and isinstance(args.get('domain_name'), str)
            and bool(args['domain_name'].strip())
            for args in host_list)
        if configured:
            out['origin_host_configured'] = True

    scheme_list = by_name.get(FORWARD_SCHEME_FN)
    if scheme_list is not None:
        for args in scheme_list:
            if not isinstance(args, dict):
                continue
            enable = str(args.get('enable') or '').strip().lower()
            if enable != 'on':
                continue
            scheme = str(args.get('scheme_origin') or 'follow').strip().lower()
            if scheme not in ORIGIN_SCHEMES:
                continue
            out['origin_scheme_configured'] = True
            out['origin_scheme'] = scheme
            out['origin_scheme_' + scheme] = True
            port = args.get('scheme_origin_port')
            if isinstance(port, str) and port.strip():
                out['origin_scheme_custom_port'] = True
            break
    return out


def derive(fact):
    """把 facts.extract() 形状归一化为 spec 谓词使用的扁平事实。

    缺失 ≠ 否定：读取失败或字段不足时不产出源站/状态事实，落入 UNKNOWN。
    HTTP 状态码派生字段独立于详情接地给出；5xx 结论仍由 spec when
    要求 detail_ok/domain_online/sources_present 全部接地成立。
    """
    out = {}
    if not isinstance(fact, dict):
        return out
    http_grounded = _read_ok(fact, READ_HTTP)
    if http_grounded is None:
        http_grounded = 'http_5xx_count' in fact or 'http_5xx_ratio' in fact
    if http_grounded:
        count = fact.get('http_5xx_count')
        ratio = fact.get('http_5xx_ratio')
        out['http_5xx_present'] = bool(
            (_is_num(count) and count > 0) or (_is_num(ratio) and ratio > 0))
        code = _error_code(fact.get('http_top_error_code'))
        out['http_top_is_5xx'] = code is not None and 500 <= code <= 599
    grounded = _read_ok(fact, READ_DETAIL)
    if grounded is None:
        grounded = 'domain_status' in fact or 'sources' in fact
    out['detail_ok'] = bool(grounded)
    if not grounded:
        return out
    status = str(fact.get('domain_status') or '').strip().lower()
    out['domain_offline'] = status in OFFLINE_STATES
    out['domain_online'] = status == 'online'
    sources = fact.get('sources')
    if not isinstance(sources, list):
        return out  # 字段不足：不产出源站事实
    out['sources_empty'] = out['domain_online'] and not sources
    out['sources_present'] = out['domain_online'] and bool(sources)
    if out['sources_present']:
        ports = [_port(item.get('port')) if isinstance(item, dict) else None
                 for item in sources]
        out['nonstandard_port'] = any(p is not None and p not in STANDARD_PORTS
                                      for p in ports)
        out['standard_ports'] = all(p in STANDARD_PORTS for p in ports)
    out.update(_config_facts(fact))
    return out


def diagnose(fact, records=None, domain=None):
    """fact：facts.extract() 形状；records：可选证据记录（仅用于依据标签）。"""
    return _engine.diagnose(derive(fact), records or [], _engine.load_spec(SPEC))
