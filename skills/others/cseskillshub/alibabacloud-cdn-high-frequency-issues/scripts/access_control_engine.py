#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CDN 访问控制场景适配器：facts.extract() 事实形状 -> 通用场景结论引擎。

输入事实（scripts/facts.py，均已核验）：
- functions：DescribeCdnDomainConfigs 解析出的 [{name, args}]，FunctionName 与参数已核验：
    referer_white_list_set / referer_black_list_set（refer_domain_allow_list/deny_list、allow_empty…）
    ip_allow_list_set / ip_black_list_set（ip_list、customize_response_status_code、ip_acl_xfwd）
    aliauth（auth_type、auth_key1、ali_auth_delta、sign_param、time_param、time_format）
    cdn_remote_auth（enable、remote_auth_fail_resp_code）
    ali_location（location、type）
- http_403_count：近期 403 数量（若 facts 有）
- reads：接地状态（ok/parse_ok）

配置语义字段（仅 configs_ok 时给出）：
- referer_allow_empty_denied：allow_empty 归一化后属 false 类（false/off/0/no）为 True，
  true 类（on/true/1/yes）为 False；未知值不设置该布尔（不推断）。
- referer_invalid_entry：白/黑名单条目含协议头（http/https 前缀）或显式端口（:数字）为 True；
  只判这两种明确形态，不猜通配符等其他形态；空列表/缺字段不置 True。
- referer_configured：白/黑名单任一存在（便于结论条件复用）。
- url_auth_key_configured：aliauth 主密钥 auth_key1 非空（去空白）为 True，缺失/空为 False；
  只保留存在性布尔，绝不读取/保存密钥明文。
- url_auth_sign_param / url_auth_time_param / url_auth_time_format：仅保留短参数名/枚举形态值；
  疑似密钥/长随机串一律不保留。
- url_auth_enabled：has_url_auth 的布尔同义字段。
- url_auth_time_mismatch：官方文档核验 sign/time/time_format 仅 F 型
  鉴权有效且 time_format 仅支持 dec/hex；F 型时间格式不在范围，或非 F 型配置了
  这些 F 型参数时为 True；不保留原值。
- ip_acl_xfwd_on：IP 白/黑名单显式配置 ip_acl_xfwd=on 时为 True（官方文档默认 on；
  字段缺失不推断，避免把缺字段当显式配置）；ip_acl_ipv6_abbrev：ip_list 中存在
  `::` 缩写 IPv6 地址时为 True（官方文档明确 IPv6 不支持缩写格式）。
- http_403_zero：http_403_count 为数字且等于 0 时为 True。

边界：区域封禁仅支持国家/大区粒度，不声称省级 CDN 能力（省级需 WAF/ESA）；
配置存在 != 命中，结论均 probable（ABSENT 与 URL_AUTH_PRESENT_NO_403 为 unverified），
不作确定根因。
缺失/读取失败落 UNKNOWN。只读，不联网，不执行动作。
"""
import os
import re
import sys

SDIR = os.path.dirname(os.path.abspath(__file__))
if SDIR not in sys.path:
    sys.path.insert(0, SDIR)
import scenario_engine as _engine  # noqa: E402

SPEC = 'cdn-access-control'
READ_CONFIGS = 'describe-cdn-domain-configs'
REFERER_WHITE = 'referer_white_list_set'
REFERER_BLACK = 'referer_black_list_set'
IP_ALLOW = 'ip_allow_list_set'
IP_BLACK = 'ip_black_list_set'
URL_AUTH = 'aliauth'
REMOTE_AUTH = 'cdn_remote_auth'
REGION = 'ali_location'

# allow_empty 归一化口径（大小写/空格已在提取时归一）：false 类拒绝空 Referer，true 类允许。
_EMPTY_DENIED_VALUES = frozenset({'false', 'off', '0', 'no'})
_EMPTY_ALLOWED_VALUES = frozenset({'true', 'on', '1', 'yes'})

# Referer 列表 FunctionArg 字段名（白/黑名单函数均可能携带）。
_REFERER_LIST_ARGS = ('refer_domain_allow_list', 'refer_domain_deny_list')
# 非法条目只判两种明确形态：协议头前缀、显式端口（:数字）。不做其他推断。
_REFERER_SCHEME_RE = re.compile(r'^https?://', re.I)
_REFERER_PORT_RE = re.compile(r':\d+')
_REFERER_SPLIT_RE = re.compile(r'[,\r\n]+')

# sign_param/time_param/time_format 只保留 <=16 字符的短参数名/枚举形态值
# （字母开头，允许字母数字与 _ . -）；更长的值一律按疑似密钥/长随机串处理，不保留。
_AUTH_PARAM_VALUE_RE = re.compile(r'^[A-Za-z][A-Za-z0-9_.\-]{0,15}$')


def _safe_auth_param_value(value):
    """非空字符串且为短参数名/枚举形态才保留；疑似密钥/长随机串返回 None。"""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or not _AUTH_PARAM_VALUE_RE.match(text):
        return None
    return text


def _nonempty_str(value):
    return isinstance(value, str) and bool(value.strip())


def _ipv6_abbreviated(value):
    """ip_list 中是否存在使用 `::` 缩写格式的 IPv6 地址（支持网段写法）。"""
    if not isinstance(value, str):
        return False
    for raw in re.split(r'[,\r\n]+', value):
        entry = raw.strip()
        if not entry:
            continue
        addr = entry.split('/', 1)[0].strip()
        if ':' in addr and '::' in addr:
            return True
    return False


def _read_ok(fact, short):
    reads = fact.get('reads')
    if isinstance(reads, dict) and short in reads:
        info = reads[short]
        if isinstance(info, dict):
            return bool(info.get('ok')) and bool(info.get('parse_ok'))
        return False
    return None


def derive(fact):
    """从 functions 提取访问控制扁平事实；按五类计数（同类黑白名单合并为一类）。"""
    out = {}
    if not isinstance(fact, dict):
        return out
    cfg_ok = _read_ok(fact, READ_CONFIGS)
    if cfg_ok is None:
        cfg_ok = 'functions' in fact
    functions = fact.get('functions')
    if not cfg_ok or not isinstance(functions, list):
        out['configs_ok'] = False
        out['access_control_count'] = 0
        return out
    out['configs_ok'] = True
    by_name = {}
    for fn in functions:
        if isinstance(fn, dict) and fn.get('name'):
            by_name.setdefault(fn['name'], []).append(fn.get('args') or {})

    def has(name):
        return name in by_name

    out['has_referer_whitelist'] = has(REFERER_WHITE)
    out['has_referer_blacklist'] = has(REFERER_BLACK)
    allow_empty = None
    for name in (REFERER_WHITE, REFERER_BLACK):
        for args in by_name.get(name, []):
            if 'allow_empty' in args:
                allow_empty = str(args.get('allow_empty')).strip().lower()
                break
        if allow_empty is not None:
            break
    if allow_empty is not None:
        out['referer_allow_empty'] = allow_empty
        if allow_empty in _EMPTY_DENIED_VALUES:
            out['referer_allow_empty_denied'] = True
        elif allow_empty in _EMPTY_ALLOWED_VALUES:
            out['referer_allow_empty_denied'] = False

    referer_cat = out['has_referer_whitelist'] or out['has_referer_blacklist']
    out['referer_configured'] = referer_cat
    if referer_cat:
        invalid = False
        for name in (REFERER_WHITE, REFERER_BLACK):
            for args in by_name.get(name, []):
                for field in _REFERER_LIST_ARGS:
                    value = args.get(field)
                    if not isinstance(value, str):
                        continue
                    for entry in _REFERER_SPLIT_RE.split(value):
                        entry = entry.strip()
                        if entry and (_REFERER_SCHEME_RE.match(entry)
                                      or _REFERER_PORT_RE.search(entry)):
                            invalid = True
        out['referer_invalid_entry'] = invalid

    # 保持既有语义：auth_type != no_auth 即视为开启 URL 鉴权。
    auth_entries = [(str(a.get('auth_type') or '').strip().lower(), a)
                    for a in by_name.get(URL_AUTH, [])]
    enabled = [(t, a) for t, a in auth_entries if t != 'no_auth']
    out['has_url_auth'] = bool(enabled)
    out['url_auth_enabled'] = out['has_url_auth']
    if enabled:
        first_type, first_args = enabled[0]
        if first_type:
            out['url_auth_type'] = first_type
        # 主密钥只保留存在性布尔：绝不读取/保存 auth_key1 明文值。
        key = first_args.get('auth_key1')
        out['url_auth_key_configured'] = isinstance(key, str) and bool(key.strip())
        for arg_name, fact_name in (('sign_param', 'url_auth_sign_param'),
                                    ('time_param', 'url_auth_time_param'),
                                    ('time_format', 'url_auth_time_format')):
            safe = _safe_auth_param_value(first_args.get(arg_name))
            if safe is not None:
                out[fact_name] = safe
        sign_raw = first_args.get('sign_param')
        time_raw = first_args.get('time_param')
        format_raw = first_args.get('time_format')
        if first_type == 'type_f':
            if _nonempty_str(format_raw) and str(format_raw).strip().lower() \
                    not in ('dec', 'hex'):
                out['url_auth_time_mismatch'] = True
        elif first_type and any(_nonempty_str(v)
                                for v in (sign_raw, time_raw, format_raw)):
            out['url_auth_time_mismatch'] = True

    out['has_ip_blacklist'] = has(IP_BLACK)
    out['has_ip_whitelist'] = has(IP_ALLOW)
    out['has_region_block'] = has(REGION)
    out['has_remote_auth'] = has(REMOTE_AUTH)

    ip_cat = out['has_ip_blacklist'] or out['has_ip_whitelist']
    if ip_cat:
        xfwd_on = False
        ipv6_abbrev = False
        ip_list_seen = False
        for name in (IP_ALLOW, IP_BLACK):
            for args in by_name.get(name, []):
                if not isinstance(args, dict):
                    continue
                xfwd = args.get('ip_acl_xfwd')
                if isinstance(xfwd, str) and xfwd.strip():
                    norm = xfwd.strip().lower()
                    if norm in ('on', 'off', 'all'):
                        out.setdefault('ip_acl_xfwd', norm)
                    if norm == 'on':
                        xfwd_on = True
                ip_list = args.get('ip_list')
                if isinstance(ip_list, str):
                    ip_list_seen = True
                    if _ipv6_abbreviated(ip_list):
                        ipv6_abbrev = True
        out['ip_acl_xfwd_on'] = xfwd_on
        if ip_list_seen:
            out['ip_acl_ipv6_abbrev'] = ipv6_abbrev
    count = sum(bool(x) for x in (referer_cat, out['has_url_auth'], ip_cat,
                                  out['has_region_block'], out['has_remote_auth']))
    out['access_control_count'] = count
    out['access_multiple'] = count >= 2

    h403 = fact.get('http_403_count')
    if isinstance(h403, (int, float)) and not isinstance(h403, bool):
        out['http_403_count'] = h403
        out['http_403_present'] = h403 > 0
        out['http_403_zero'] = h403 == 0
    return out


def diagnose(fact, records=None, domain=None):
    """fact：facts.extract() 形状；records：可选证据记录（仅用于依据标签）。"""
    return _engine.diagnose(derive(fact), records or [], _engine.load_spec(SPEC))
