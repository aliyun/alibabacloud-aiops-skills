#!/usr/bin/env python3
"""日志/云监控只读适配器（Python 3.9 标准库；离线可测）。

职责（全部只读，fail-closed）：
- query_log_index：DescribeCdnDomainLogs 离线日志索引（脱敏摘要，不含下载 URL）。
- download_and_aggregate / aggregate_log_text：离线日志内存下载 + gzip 解析聚合；
  原始日志不落盘、不进输出，只返回聚合计数。
- cloud_monitor_summary：已核验 CDN 统计只读 API（状态码/带宽/字节命中率/QPS）。

边界：
- 不写任何文件；不读凭证文件；不调用写 API；不改任何云资源。
- 下载仅 http/https、仅 CDN 公共日志 OSS 域名（cdnlog*.oss-*.aliyuncs.com）、
  拒绝内网/环回/保留 IP、不跟随重定向、限制文件数/压缩与解压大小/超时。
- 输出固定 JSON 形状；无运行时间戳/随机序列；错误用固定码；
  无权限（denied）与无数据（empty）明确区分。
- transport / fetch 可注入；测试全程 mock，不真实联网、不下载真实日志。

CLI（默认 JSON）：
    python3 -B scripts/log_monitor.py --domain <d> --start <ISO8601Z> --end <ISO8601Z> \
        [--request-id <id>] [--aggregate] [--json] [--interval 3600] \
        [--page-size 100] [--page-number 1] [--max-files 5] [--max-bytes 33554432]
"""
import argparse
import datetime
import gzip
import io
import ipaddress
import json
import re
import shutil
import socket
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter

CLI_TIMEOUT = 60
DOWNLOAD_TIMEOUT = 30
DEFAULT_MAX_FILES = 5
DEFAULT_MAX_BYTES = 32 * 1024 * 1024
DEFAULT_MAX_INFLATED_BYTES = 128 * 1024 * 1024
TOP_N = 10
from _version import build_user_agent
UA = build_user_agent()

# 只读 CLI 核验：日志下载公共 OSS 主机形态。
LOG_HOST_RE = re.compile(r'^cdnlog[a-z0-9-]*\.oss-[a-z0-9-]+\.aliyuncs\.com$')
TIME_RE = re.compile(r'^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})Z$')
DOMAIN_RE = re.compile(
    r'^(?=.{1,253}$)[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?'
    r'(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$')
REQUEST_ID_RE = re.compile(r'^[A-Za-z0-9_-]{1,128}$')
DENIED_CODES = ('NoPermission', 'ImplicitDeny', 'Forbidden.RAM', 'Forbidden')
TIMEOUT_CODES = ('SDK.ServerUnreachable', 'RequestTimeout', 'SDK.HttpError',
                 'SDK.ConnectionTimeout')
INTERVALS = ('300', '3600', '86400')

_MONTHS = {'Jan': 1, 'Feb': 2, 'Mar': 3, 'Apr': 4, 'May': 5, 'Jun': 6,
           'Jul': 7, 'Aug': 8, 'Sep': 9, 'Oct': 10, 'Nov': 11, 'Dec': 12}
_LOG_TIME_RE = re.compile(
    r'^\[(\d{2})/([A-Za-z]{3})/(\d{4}):(\d{2}):(\d{2}):(\d{2}) ([+-])(\d{2})(\d{2})\]$')
_REQ_RE = re.compile(
    r'^(GET|POST|HEAD|PUT|DELETE|OPTIONS|PATCH|PURGE|CONNECT|TRACE) (\S+)( HTTP/\d(?:\.\d)?)?$')
_TOKEN_RE = re.compile(r'\[[^\]]*\]|"[^"]*"|\S+')
_ORIGIN_NOTE = ('离线日志无独立回源状态码；origin_status_top 为 MISS 行状态码分布'
                '（含 CDN 拦截），仅作近似参考。')


class _FetchError(Exception):
    """下载/校验失败，固定错误码，不携带原始内容。"""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


# ---------------------------------------------------------------- 输入校验

def _valid_time(value):
    m = TIME_RE.match(value or '')
    if not m:
        return False
    try:
        datetime.datetime(*(int(g) for g in m.groups()))
    except ValueError:
        return False
    return True


def _valid_domain(domain):
    return bool(DOMAIN_RE.match(domain or ''))


def _cli_error_code(blob):
    b = blob or ''
    m = (re.search(r'"Code"\s*:\s*"([^"]+)"', b)
         or re.search(r'(?:ErrorCode|Code)\s*[:=]\s*([A-Za-z][A-Za-z0-9.]*)', b)
         or re.search(r'ERROR:\s*([A-Za-z][A-Za-z0-9.]*)', b))
    return m.group(1) if m else ''


def _classify_cli_failure(code):
    if code == 'CliMissing':
        return 'cli_missing'
    if code in DENIED_CODES or code.startswith(('NoPermission', 'Forbidden')) \
            or code == 'ImplicitDeny':
        return 'denied'
    if code in TIMEOUT_CODES:
        return 'timeout'
    return 'error'


def _cli_run_kwargs():
    """Resolve the aliyun child environment without inheriting os.environ.

    Isolation on: only the skill-dedicated lease env; missing/unverifiable fails
    closed with IsolatedCredentialMissing (no aliyun call, no ambient fallback).
    Isolation off: prefer an explicit or discovered skill lease; otherwise pass
    the minimal allowlist env (ambient credential variables only, never a full
    os.environ copy).
    """
    try:
        from areas import _base as B
        import _child_env
    except Exception:
        return None, 'IsolatedCredentialMissing'
    try:
        if B._isolation_enabled():
            run_kwargs, _reason = B._isolated_run_kwargs()
            if run_kwargs is None:
                return None, 'IsolatedCredentialMissing'
            return run_kwargs, None
        if B._BROKER is not None:
            run_kwargs = B._broker_run_kwargs()
            if 'env' not in run_kwargs:
                # 显式配置的租约获取失败：fail-closed，绝不回退 ambient。
                return None, 'IsolatedCredentialMissing'
            return run_kwargs, None
        import credential_isolation as ISO
        handle, reason = ISO.active_lease()
        if handle is not None:
            env, _why = ISO.isolated_env()
            if not isinstance(env, dict) or not env:
                return None, 'IsolatedCredentialMissing'
            return {'env': env}, None
        if reason == 'isolated_no_lease':
            return {'env': _child_env.minimal_env(
                include_alibaba_credentials=True)}, None
        return None, 'IsolatedCredentialMissing'
    except Exception:
        return None, 'IsolatedCredentialMissing'


def _run_cli(args):
    """默认 transport：只读 aliyun CLI（最小环境；隔离模式仅技能专用租约）。

    注意：不复用 areas/_base.cli()——其密钥掩码会破坏 LogPath 中的签名 URL；
    本模块自行掩码：失败只保留错误码，成功输出仅供内部解析，绝不打印。
    """
    if not shutil.which('aliyun'):
        return {'ok': False, 'out': '', 'code': 'CliMissing'}
    run_kwargs, fail_code = _cli_run_kwargs()
    if run_kwargs is None:
        return {'ok': False, 'out': '', 'code': fail_code or 'IsolatedCredentialMissing'}
    try:
        p = subprocess.run(['aliyun'] + list(args) + ['--user-agent', UA],
                           capture_output=True, text=True, timeout=CLI_TIMEOUT,
                           stdin=subprocess.DEVNULL, **run_kwargs)
    except subprocess.TimeoutExpired:
        return {'ok': False, 'out': '', 'code': 'RequestTimeout'}
    except OSError:
        return {'ok': False, 'out': '', 'code': 'CliError'}
    if p.returncode == 0:
        return {'ok': True, 'out': p.stdout.strip(), 'code': ''}
    return {'ok': False, 'out': '',
            'code': _cli_error_code(p.stdout + ' ' + p.stderr) or 'CliError'}


# ---------------------------------------------------------------- 日志索引

def _index_stub(domain, start_time, end_time, status, error_code):
    return {'result': 'log_index', 'domain': domain,
            'start_time': start_time, 'end_time': end_time,
            'status': status, 'error_code': error_code,
            'available': False, 'file_count': 0, 'total_bytes': 0,
            'page': {'page_index': 0, 'page_size': 0, 'total': 0},
            'time_coverage': {'earliest_start': '', 'latest_end': ''},
            'files': []}


def _query_log_index_full(domain, start_time, end_time, page_size, page_number,
                          transport):
    """返回 (对客脱敏摘要, 内部文件描述含 log_path)。log_path 绝不进摘要。"""
    if not _valid_domain(domain):
        return _index_stub(domain, start_time, end_time, 'invalid',
                           'invalid_domain'), []
    if not _valid_time(start_time) or not _valid_time(end_time) \
            or start_time >= end_time:
        return _index_stub(domain, start_time, end_time, 'invalid',
                           'invalid_time_range'), []
    if not isinstance(page_size, int) or not 1 <= page_size <= 1000 \
            or not isinstance(page_number, int) or page_number < 1:
        return _index_stub(domain, start_time, end_time, 'invalid',
                           'invalid_page'), []
    args = ['cdn', 'describe-cdn-domain-logs', '--domain-name', domain,
            '--start-time', start_time, '--end-time', end_time,
            '--page-size', str(page_size), '--page-number', str(page_number)]
    res = transport(args)
    if not isinstance(res, dict) or not res.get('ok'):
        kind = _classify_cli_failure((res or {}).get('code', ''))
        code = 'cli_missing' if kind == 'cli_missing' else 'log_index_' + kind
        return _index_stub(domain, start_time, end_time, kind, code), []
    try:
        payload = json.loads(res.get('out') or '')
    except (TypeError, ValueError):
        return _index_stub(domain, start_time, end_time, 'error',
                           'log_index_bad_response'), []
    if not isinstance(payload, dict):
        return _index_stub(domain, start_time, end_time, 'error',
                           'log_index_bad_response'), []
    internal, public = [], []
    page = {'page_index': page_number, 'page_size': page_size, 'total': 0}
    details = payload.get('DomainLogDetails')
    if not isinstance(details, dict):
        details = {}
    for det in details.get('DomainLogDetail') or []:
        if not isinstance(det, dict):
            continue
        infos = det.get('PageInfos')
        if not isinstance(infos, dict):
            infos = {}
        if isinstance(infos.get('Total'), int):
            page = {'page_index': infos.get('PageIndex', page_number),
                    'page_size': infos.get('PageSize', page_size),
                    'total': infos.get('Total', 0)}
        log_infos = det.get('LogInfos')
        if not isinstance(log_infos, dict):
            log_infos = {}
        for info in log_infos.get('LogInfoDetail') or []:
            if not isinstance(info, dict):
                continue
            name = str(info.get('LogName') or '')
            path = str(info.get('LogPath') or '')
            if not name or not path:
                continue
            size = info.get('LogSize')
            size = size if isinstance(size, int) and size >= 0 else 0
            st, en = str(info.get('StartTime') or ''), str(info.get('EndTime') or '')
            internal.append({'log_name': name, 'log_path': path,
                             'size_bytes': size, 'start_time': st, 'end_time': en})
            public.append({'log_name': name, 'size_bytes': size,
                           'start_time': st, 'end_time': en})
    internal.sort(key=lambda f: (f['start_time'], f['log_name']))
    public.sort(key=lambda f: (f['start_time'], f['log_name']))
    if not public:
        out = _index_stub(domain, start_time, end_time, 'empty', '')
        out['page'] = page
        return out, []
    out = _index_stub(domain, start_time, end_time, 'ok', '')
    out.update({'available': True, 'file_count': len(public),
                'total_bytes': sum(f['size_bytes'] for f in public),
                'page': page,
                'time_coverage': {'earliest_start': public[0]['start_time'],
                                  'latest_end': max(f['end_time'] for f in public)},
                'files': public})
    return out, internal


def query_log_index(domain, start_time, end_time, page_size=100, page_number=1,
                    transport=None):
    """只读查询离线日志索引，返回脱敏摘要（不含下载 URL/签名）。"""
    summary, _internal = _query_log_index_full(
        domain, start_time, end_time, page_size, page_number,
        transport or _run_cli)
    return summary


# ---------------------------------------------------------------- 下载与聚合

def _check_public_log_url(url):
    """校验下载地址：http/https + 公共日志域名 + 全公网解析 IP；返回规范化 URL。"""
    raw = str(url or '')
    if not re.match(r'^[A-Za-z][A-Za-z0-9+.-]*://', raw):
        raw = 'https://' + raw  # LogPath 无 scheme，按 https 规范化
    parts = urllib.parse.urlsplit(raw)
    if parts.scheme not in ('http', 'https'):
        raise _FetchError('download_scheme_not_allowed')
    try:
        port = parts.port
    except ValueError:
        raise _FetchError('download_url_invalid')
    if parts.username or parts.password or port is not None:
        raise _FetchError('download_url_invalid')
    host = (parts.hostname or '').lower()
    if not LOG_HOST_RE.match(host):
        raise _FetchError('download_host_not_allowed')
    if not parts.path.endswith('.gz'):
        raise _FetchError('download_not_log')
    try:
        infos = socket.getaddrinfo(host, 443 if parts.scheme == 'https' else 80,
                                   proto=socket.IPPROTO_TCP)
    except (socket.gaierror, OSError):
        raise _FetchError('download_dns_error')
    addresses = {info[4][0] for info in infos}
    if not addresses:
        raise _FetchError('download_dns_error')
    for addr in addresses:
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            raise _FetchError('download_private_ip')
        if not ip.is_global or ip.is_private or ip.is_loopback \
                or ip.is_link_local or ip.is_reserved or ip.is_multicast \
                or ip.is_unspecified:
            raise _FetchError('download_private_ip')
    return raw


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """不跟随重定向：任何 3xx 一律 fail-closed。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise _FetchError('download_redirect_blocked')


def _urllib_fetch(url, timeout, max_bytes):
    """默认 fetch：内存读取，限大小/超时，不跟随重定向。"""
    checked = _check_public_log_url(url)
    opener = urllib.request.build_opener(_NoRedirect())
    req = urllib.request.Request(checked, headers={'User-Agent': UA})
    resp = None
    try:
        resp = opener.open(req, timeout=timeout)
        chunks, total = [], 0
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise _FetchError('download_too_large')
            chunks.append(chunk)
        return b''.join(chunks)
    except _FetchError:
        raise
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise _FetchError('download_denied')
        if exc.code == 404:
            raise _FetchError('download_not_found')
        raise _FetchError('download_http_error')
    except (socket.timeout, TimeoutError):
        raise _FetchError('download_timeout')
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (socket.timeout, TimeoutError)):
            raise _FetchError('download_timeout')
        raise _FetchError('download_network_error')
    except (OSError, ValueError):
        raise _FetchError('download_network_error')
    finally:
        if resp is not None:
            try:
                resp.close()
            except OSError:
                pass


def _inflate(data, max_inflated_bytes):
    if not data.startswith(b'\x1f\x8b'):
        raise _FetchError('not_gzip')
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as handle:
            out = handle.read(max_inflated_bytes + 1)
    except (OSError, EOFError, gzip.BadGzipFile):
        raise _FetchError('not_gzip')
    if len(out) > max_inflated_bytes:
        raise _FetchError('inflate_too_large')
    return out.decode('utf-8', errors='replace')


def _ip_prefix(value):
    ip = ipaddress.ip_address(value)
    if ip.version == 4:
        return '.'.join(str(ip).split('.')[:3]) + '.0/24'
    return ':'.join(ip.exploded.split(':')[:3]) + '::/48'


def _log_time_iso(token):
    m = _LOG_TIME_RE.match(token)
    if not m:
        return None
    day, mon, year, hour, minute, sec, sign, oh, om = m.groups()
    month = _MONTHS.get(mon)
    if month is None:
        return None
    offset = (int(oh) * 60 + int(om)) * (1 if sign == '+' else -1)
    try:
        dt = datetime.datetime(int(year), month, int(day), int(hour), int(minute),
                               int(sec),
                               tzinfo=datetime.timezone(datetime.timedelta(minutes=offset)))
    except ValueError:
        return None
    return dt.astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _ua_family(ua):
    """UA 粗分类（不输出完整 UA）。确定性正则，无外部数据。"""
    s = ua or ''
    if s in ('', '-'):
        return 'empty'
    low = s.lower()
    if 'bot' in low or 'spider' in low or 'crawler' in low:
        return 'bot'
    m = re.search(r'curl/(\d+)', low)
    if m:
        return 'curl/' + m.group(1)
    if 'wget' in low:
        return 'wget'
    if any(k in low for k in ('python-requests', 'python-urllib', 'java/',
                              'httpclient', 'go-http-client', 'okhttp')):
        return 'script'
    m = re.search(r'(?:edg|edge|edga|edgios)/(\d+)', low)
    if m:
        return 'Edge/' + m.group(1)
    m = re.search(r'chrome/(\d+)', low)
    if m:
        return 'Chrome/' + m.group(1)
    m = re.search(r'firefox/(\d+)', low)
    if m:
        return 'Firefox/' + m.group(1)
    m = re.search(r'version/(\d+).*safari', low)
    if m:
        return 'Safari/' + m.group(1)
    if 'msie' in low or 'trident' in low:
        return 'IE'
    return 'other'


def _strip_query(url):
    return url.split('?', 1)[0].split('#', 1)[0]


def _quoted(token):
    return len(token) >= 2 and token.startswith('"') and token.endswith('"')


def _is_ip(value):
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        return False


def _new_acc():
    return {'status': Counter(), 'url': Counter(), 'referer': Counter(),
            'ua': Counter(), 'ip_prefix': Counter(), 'miss_status': Counter(),
            'ips': set(), 'requests': 0, 'request_bytes': 0, 'response_bytes': 0,
            'hit': 0, 'miss': 0, 'unknown': 0, 'first': '', 'last': ''}


def _parse_line(line, acc):
    """解析一行离线日志（实测 13 token 形态）；异常行返回 False。

    形态：[time] client_ip - resp_ms "referer" "METHOD URL PROTO" status
          req_size resp_size HIT|MISS|- "UA" "mime" [trailing_ip]
    末位附加 IP 用途未见文档覆盖，不参与聚合。
    """
    toks = _TOKEN_RE.findall(line)
    if len(toks) not in (12, 13):
        return False
    ts = _log_time_iso(toks[0])
    if ts is None or not _is_ip(toks[1]):
        return False
    if toks[2] != '-' and not _is_ip(toks[2]):
        return False
    if not toks[3].isdigit() or not _quoted(toks[4]):
        return False
    req = _REQ_RE.match(toks[5][1:-1]) if _quoted(toks[5]) else None
    if req is None:
        return False
    if not (toks[6].isdigit() and len(toks[6]) == 3
            and 100 <= int(toks[6]) <= 599):
        return False
    if not toks[7].isdigit() or not toks[8].isdigit():
        return False
    if toks[9] not in ('HIT', 'MISS', '-'):
        return False
    if not _quoted(toks[10]) or not _quoted(toks[11]):
        return False
    if len(toks) == 13 and not _is_ip(toks[12]):
        return False
    status = toks[6]
    acc['status'][status] += 1
    acc['url'][_strip_query(req.group(2))[:200]] += 1
    referer = toks[4][1:-1]
    acc['referer']['(none)' if referer in ('', '-')
                   else _strip_query(referer)[:120]] += 1
    acc['ua'][_ua_family(toks[10][1:-1])] += 1
    acc['ips'].add(toks[1])
    acc['ip_prefix'][_ip_prefix(toks[1])] += 1
    acc['requests'] += 1
    acc['request_bytes'] += int(toks[7])
    acc['response_bytes'] += int(toks[8])
    if toks[9] == 'HIT':
        acc['hit'] += 1
    elif toks[9] == 'MISS':
        acc['miss'] += 1
        acc['miss_status'][status] += 1
    else:
        acc['unknown'] += 1
    if not acc['first'] or ts < acc['first']:
        acc['first'] = ts
    if not acc['last'] or ts > acc['last']:
        acc['last'] = ts
    return True


def _top(counter, key):
    return [{key: k, 'count': v}
            for k, v in sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP_N]]


def _finalize(acc):
    decided = acc['hit'] + acc['miss']
    return {
        'status_code_top': _top(acc['status'], 'code'),
        'url_top': _top(acc['url'], 'url'),
        'referer_top': _top(acc['referer'], 'referer'),
        'ua_top': _top(acc['ua'], 'family'),
        'client_ip_top': _top(acc['ip_prefix'], 'prefix'),
        'unique_client_ips': len(acc['ips']),
        'cache': {'hit': acc['hit'], 'miss': acc['miss'], 'unknown': acc['unknown'],
                  'hit_ratio': round(acc['hit'] / decided, 4) if decided else None},
        'origin': {'miss_requests': acc['miss'],
                   'origin_status_top': _top(acc['miss_status'], 'code'),
                   'note': _ORIGIN_NOTE},
        'totals': {'requests': acc['requests'],
                   'request_bytes': acc['request_bytes'],
                   'response_bytes': acc['response_bytes']},
        'log_time_range': {'first': acc['first'], 'last': acc['last']},
    }


def _aggregate_stub(status, error_code):
    return {'result': 'log_aggregate', 'status': status, 'error_code': error_code,
            'files_requested': 0, 'files_processed': 0,
            'lines_parsed': 0, 'lines_skipped': 0, 'aggregates': _finalize(_new_acc())}


def aggregate_log_text(text):
    """聚合注入入口：直接解析原始日志文本（测试/离线复核用），不落盘。"""
    acc = _new_acc()
    parsed = skipped = 0
    for line in (text or '').splitlines():
        if not line.strip():
            continue
        if _parse_line(line, acc):
            parsed += 1
        else:
            skipped += 1
    return {'result': 'log_text_aggregate',
            'status': 'ok' if parsed else 'empty', 'error_code': '',
            'lines_parsed': parsed, 'lines_skipped': skipped,
            'aggregates': _finalize(acc)}


def download_and_aggregate(files, max_files=DEFAULT_MAX_FILES,
                           max_bytes=DEFAULT_MAX_BYTES,
                           max_inflated_bytes=DEFAULT_MAX_INFLATED_BYTES,
                           fetch=None, timeout=DOWNLOAD_TIMEOUT):
    """下载离线日志（.gz）并内存聚合。任何安全/限制违规整批 fail-closed。

    files 元素：
    - {'log_name', 'log_path', 'size_bytes', ...}：query_log_index 内部描述；
    - {'log_name', 'gz_bytes'}：预取 gzip 字节（离线注入）；
    - {'log_name', 'text'}：原始文本（离线注入，跳过 gzip）。
    原始内容只在内存中处理，不写任何文件，不进返回值。
    max_bytes 为单文件压缩大小上限；max_inflated_bytes 为整批解压后总量预算。
    """
    if not isinstance(files, (list, tuple)) \
            or not all(isinstance(f, dict) for f in files):
        return _aggregate_stub('error', 'invalid_files')
    if not isinstance(max_files, int) or max_files < 1 \
            or not isinstance(max_bytes, int) or max_bytes < 1 \
            or not isinstance(max_inflated_bytes, int) or max_inflated_bytes < 1 \
            or not isinstance(timeout, (int, float)) or timeout <= 0:
        return _aggregate_stub('error', 'invalid_limits')
    if not files:
        return _aggregate_stub('empty', 'no_files')
    if len(files) > max_files:
        return _aggregate_stub('error', 'too_many_files')
    fetch = fetch or _urllib_fetch
    acc = _new_acc()
    parsed = skipped = processed = 0
    inflated_total = 0
    for entry in files:
        name = str(entry.get('log_name') or '')
        if not name:
            return _aggregate_stub('error', 'invalid_files')
        try:
            if 'text' in entry:
                text = str(entry['text'])
            elif 'gz_bytes' in entry:
                data = entry['gz_bytes']
                if not isinstance(data, bytes):
                    return _aggregate_stub('error', 'invalid_files')
                if len(data) > max_bytes:
                    return _aggregate_stub('error', 'download_too_large')
                text = _inflate(data, max_inflated_bytes)
            else:
                path = entry.get('log_path')
                if not path:
                    return _aggregate_stub('error', 'missing_log_path')
                hint = entry.get('size_bytes')
                if isinstance(hint, int) and hint > max_bytes:
                    return _aggregate_stub('error', 'file_too_large')
                data = fetch(path, timeout, max_bytes)
                if not isinstance(data, bytes):
                    return _aggregate_stub('error', 'download_error')
                if len(data) > max_bytes:
                    return _aggregate_stub('error', 'download_too_large')
                text = _inflate(data, max_inflated_bytes)
        except _FetchError as exc:
            return _aggregate_stub('error', exc.code)
        except (OSError, ValueError, UnicodeError):
            return _aggregate_stub('error', 'download_error')
        inflated_total += len(text)
        if inflated_total > max_inflated_bytes:
            return _aggregate_stub('error', 'inflate_too_large')
        processed += 1
        for line in text.splitlines():
            if not line.strip():
                continue
            if _parse_line(line, acc):
                parsed += 1
            else:
                skipped += 1
    return {'result': 'log_aggregate',
            'status': 'ok' if parsed else 'empty', 'error_code': '',
            'files_requested': len(files), 'files_processed': processed,
            'lines_parsed': parsed, 'lines_skipped': skipped,
            'aggregates': _finalize(acc)}


# ---------------------------------------------------------------- 云监控摘要

def _nums(rows, field):
    out = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        value = row.get(field)
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            out.append((float(value), str(row.get('TimeStamp') or '')))
        elif isinstance(value, str) and re.fullmatch(r'\d+(?:\.\d+)?', value):
            out.append((float(value), str(row.get('TimeStamp') or '')))
    return out


def _parse_http_code(payload):
    block = payload.get('HttpCodeData')
    usages = block.get('UsageData') if isinstance(block, dict) else None
    if not isinstance(usages, list):
        return None
    counts, samples = Counter(), 0
    for usage in usages:
        if not isinstance(usage, dict):
            continue
        samples += 1
        value = usage.get('Value')
        rows = value.get('CodeProportionData') if isinstance(value, dict) else None
        for cp in rows or []:
            if not isinstance(cp, dict):
                continue
            code, count = str(cp.get('Code') or ''), cp.get('Count')
            if not re.fullmatch(r'\d{3}', code):
                continue
            if isinstance(count, int) and not isinstance(count, bool) and count >= 0:
                counts[code] += count
            elif isinstance(count, str) and count.isdigit():
                counts[code] += int(count)
    return {'total_requests': sum(counts.values()),
            'code_top': _top(counts, 'code'), 'samples': samples}


def _parse_bps(payload):
    block = payload.get('BpsDataPerInterval')
    rows = block.get('DataModule') if isinstance(block, dict) else None
    if not isinstance(rows, list):
        return None
    vals = _nums(rows, 'Value')
    https = _nums(rows, 'HttpsValue')
    peak = max(vals, key=lambda v: v[0]) if vals else (0.0, '')
    return {'peak_bps': round(peak[0], 3),
            'avg_bps': round(sum(v for v, _ in vals) / len(vals), 3) if vals else 0.0,
            'peak_time': peak[1],
            'https_peak_bps': round(max((v for v, _ in https), default=0.0), 3),
            'samples': len(vals)}


def _parse_hit_rate(payload):
    block = payload.get('HitRateInterval')
    rows = block.get('DataModule') if isinstance(block, dict) else None
    if not isinstance(rows, list):
        return None
    vals = [v for v, _ in _nums(rows, 'Value')]
    return {'avg_hit_rate_pct': round(sum(vals) / len(vals), 4) if vals else 0.0,
            'min_hit_rate_pct': round(min(vals), 4) if vals else 0.0,
            'max_hit_rate_pct': round(max(vals), 4) if vals else 0.0,
            'samples': len(vals)}


def _parse_qps(payload):
    block = payload.get('QpsDataInterval')
    rows = block.get('DataModule') if isinstance(block, dict) else None
    if not isinstance(rows, list):
        return None
    vals = [v for v, _ in _nums(rows, 'Value')]
    acc = [v for v, _ in _nums(rows, 'AccValue')]
    return {'peak_qps': round(max(vals), 6) if vals else 0.0,
            'total_requests': int(sum(acc)), 'samples': len(vals)}


def _monitor_leg_stub(status, error_code, data):
    return {'status': status, 'error_code': error_code, 'data': data}


def _monitor_stub(domain, start_time, end_time, interval, status, error_code):
    empty = {'http_code': {'total_requests': 0, 'code_top': [], 'samples': 0},
             'bps': {'peak_bps': 0.0, 'avg_bps': 0.0, 'peak_time': '',
                     'https_peak_bps': 0.0, 'samples': 0},
             'hit_rate': {'avg_hit_rate_pct': 0.0, 'min_hit_rate_pct': 0.0,
                          'max_hit_rate_pct': 0.0, 'samples': 0},
             'qps': {'peak_qps': 0.0, 'total_requests': 0, 'samples': 0}}
    return {'result': 'cloud_monitor', 'domain': domain,
            'start_time': start_time, 'end_time': end_time, 'interval': interval,
            'status': status, 'error_code': error_code,
            'legs': {name: _monitor_leg_stub(status, error_code, dict(data))
                     for name, data in empty.items()}}


def cloud_monitor_summary(domain, start_time, end_time, interval='3600',
                          transport=None):
    """只读调用已核验 CDN 统计 API，返回聚合摘要；失败 fail-closed。"""
    interval = str(interval)
    if not _valid_domain(domain):
        return _monitor_stub(domain, start_time, end_time, interval, 'invalid',
                             'invalid_domain')
    if not _valid_time(start_time) or not _valid_time(end_time) \
            or start_time >= end_time:
        return _monitor_stub(domain, start_time, end_time, interval, 'invalid',
                             'invalid_time_range')
    if interval not in INTERVALS:
        return _monitor_stub(domain, start_time, end_time, interval, 'invalid',
                             'invalid_interval')
    transport = transport or _run_cli
    legs = (
        ('http_code', ['cdn', 'describe-domain-http-code-data', '--domain-name', domain, '--start-time', start_time, '--end-time', end_time, '--interval', interval], _parse_http_code),
        ('bps', ['cdn', 'describe-domain-bps-data', '--domain-name', domain, '--start-time', start_time, '--end-time', end_time, '--interval', interval], _parse_bps),
        ('hit_rate', ['cdn', 'describe-domain-hit-rate-data', '--domain-name', domain, '--start-time', start_time, '--end-time', end_time, '--interval', interval], _parse_hit_rate),
        ('qps', ['cdn', 'describe-domain-qps-data', '--domain-name', domain, '--start-time', start_time, '--end-time', end_time, '--interval', interval], _parse_qps),
    )
    out_legs, statuses = {}, []
    for name, args, parser in legs:
        res = transport(args)
        if not isinstance(res, dict) or not res.get('ok'):
            kind = _classify_cli_failure((res or {}).get('code', ''))
            code = 'cli_missing' if kind == 'cli_missing' else 'monitor_' + kind
            data = {'http_code': {'total_requests': 0, 'code_top': [], 'samples': 0},
                    'bps': {'peak_bps': 0.0, 'avg_bps': 0.0, 'peak_time': '',
                            'https_peak_bps': 0.0, 'samples': 0},
                    'hit_rate': {'avg_hit_rate_pct': 0.0, 'min_hit_rate_pct': 0.0,
                                 'max_hit_rate_pct': 0.0, 'samples': 0},
                    'qps': {'peak_qps': 0.0, 'total_requests': 0, 'samples': 0}}[name]
            out_legs[name] = _monitor_leg_stub(kind, code, data)
            statuses.append(kind)
            continue
        try:
            payload = json.loads(res.get('out') or '')
        except (TypeError, ValueError):
            payload = None
        data = parser(payload) if isinstance(payload, dict) else None
        if data is None:
            out_legs[name] = _monitor_leg_stub('error', 'monitor_bad_response',
                                               {'http_code': {'total_requests': 0, 'code_top': [], 'samples': 0},
                                                'bps': {'peak_bps': 0.0, 'avg_bps': 0.0, 'peak_time': '',
                                                        'https_peak_bps': 0.0, 'samples': 0},
                                                'hit_rate': {'avg_hit_rate_pct': 0.0, 'min_hit_rate_pct': 0.0,
                                                             'max_hit_rate_pct': 0.0, 'samples': 0},
                                                'qps': {'peak_qps': 0.0, 'total_requests': 0, 'samples': 0}}[name])
            statuses.append('error')
            continue
        has_data = (data['samples'] > 0)
        out_legs[name] = _monitor_leg_stub('ok' if has_data else 'empty', '', data)
        statuses.append('ok' if has_data else 'empty')
    okish = {'ok', 'empty'}
    if all(s in okish for s in statuses):
        status = 'ok' if 'ok' in statuses else 'empty'
        error_code = ''
    elif any(s in okish for s in statuses):
        status, error_code = 'partial', 'monitor_partial'
    elif all(s == 'denied' for s in statuses):
        status, error_code = 'denied', 'monitor_denied'
    elif all(s == 'cli_missing' for s in statuses):
        status, error_code = 'cli_missing', 'cli_missing'
    else:
        status, error_code = 'error', 'monitor_error'
    return {'result': 'cloud_monitor', 'domain': domain,
            'start_time': start_time, 'end_time': end_time, 'interval': interval,
            'status': status, 'error_code': error_code, 'legs': out_legs}


# ---------------------------------------------------------------- CLI

def _top_status(statuses):
    okish = {'ok', 'empty', 'partial'}
    if 'invalid' in statuses:
        return 'invalid'
    if all(s in okish for s in statuses):
        if 'ok' in statuses:
            return 'ok'
        return 'partial' if 'partial' in statuses else 'empty'
    if any(s in okish for s in statuses):
        return 'partial'
    if all(s == 'denied' for s in statuses):
        return 'denied'
    return 'error'


def main(argv=None, transport=None, fetch=None):
    parser = argparse.ArgumentParser(
        prog='log_monitor.py', allow_abbrev=False,
        description='CDN 离线日志/统计只读适配器（默认 JSON，聚合摘要，不落原始日志）')
    parser.add_argument('--domain', required=True)
    parser.add_argument('--start', required=True)
    parser.add_argument('--end', required=True)
    parser.add_argument('--request-id', default='')
    parser.add_argument('--aggregate', action='store_true')
    parser.add_argument('--json', action='store_true', help='默认即 JSON，保留兼容')
    parser.add_argument('--interval', default='3600', choices=INTERVALS)
    parser.add_argument('--page-size', type=int, default=100)
    parser.add_argument('--page-number', type=int, default=1)
    parser.add_argument('--max-files', type=int, default=DEFAULT_MAX_FILES)
    parser.add_argument('--max-bytes', type=int, default=DEFAULT_MAX_BYTES)
    parser.add_argument('--timeout', type=int, default=DOWNLOAD_TIMEOUT)
    args = parser.parse_args(argv)
    request_id = args.request_id
    if request_id and not REQUEST_ID_RE.match(request_id):
        request_id = ''
    idx, internal = _query_log_index_full(
        args.domain, args.start, args.end, args.page_size, args.page_number,
        transport or _run_cli)
    mon = cloud_monitor_summary(args.domain, args.start, args.end,
                                interval=args.interval, transport=transport)
    out = {'result': 'log_monitor', 'request_id': request_id,
           'domain': args.domain, 'start_time': args.start, 'end_time': args.end,
           'log_index': idx, 'cloud_monitor': mon}
    statuses = [idx['status'], mon['status']]
    if args.aggregate:
        if idx['status'] == 'ok' and internal:
            agg = download_and_aggregate(internal, max_files=args.max_files,
                                         max_bytes=args.max_bytes,
                                         fetch=fetch, timeout=args.timeout)
        else:
            code = 'no_files' if idx['status'] in ('ok', 'empty') \
                else 'index_unavailable'
            agg = _aggregate_stub('empty', code)
        out['log_aggregate'] = agg
        statuses.append(agg['status'])
    status = _top_status(statuses)
    out['status'] = status
    out['error_code'] = {'invalid': idx['error_code'] or mon['error_code'],
                         'denied': 'all_denied', 'error': 'component_failure'}.get(status, '')
    sys.stdout.write(json.dumps(out, ensure_ascii=False, sort_keys=True,
                                separators=(',', ':')) + '\n')
    return 0 if status in ('ok', 'empty', 'partial') else 1


if __name__ == '__main__':
    sys.exit(main())
