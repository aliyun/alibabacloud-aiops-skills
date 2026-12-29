"""事实抽取器：只读API响应 → 结构化事实（确定性、无LLM）。

核心原则（防臆造）：
- 读取失败 / 响应不可解析 → 不产出任何事实字段。缺失 ≠ 否定事实。
- 每个 API 的接地状态记录在 reads{ok, parse_ok, err_code}，谓词必须检查接地。
- 字段名以真实响应核验为准：证书状态字段是 ServerCertificateStatus，
  不是 SslProtocol（后者保留为兼容次要字段）；资源包无顶层 ProductCode，
  用 ApplicableProducts.Product[] + CommodityCode 过滤，且需校验分页完整性。
- 只读 CLI 核验：证书详情响应为 CertInfos.CertInfo[]
  （含 CertExpireTime/CertDomainName/ServerCertificateStatus 等；核查时账号未部署
  证书，到期/绑定域名值为空）；QueryBill 响应为 Data.{BillingCycle,TotalCount,
  PageNum,PageSize,Items.Item[]}；资源包 ExpiryTime 形如 2099-01-01T00:00:00Z（合成示例）。
  到期类事实只在时间可明确解析时产出；账单只保留最小摘要，不做金额计算。
- 只读 CLI 核验：alidns DescribeDomains 响应为
  Domains.Domain[]（含 DomainName/RecordCount 等）+ TotalCount/PageNumber/PageSize；
  DescribeDomainRecords 响应为 DomainRecords.Record[]（含 RR/Type/Value/Status/TTL 等）
  + TotalCount。核查时域名存在 RR=verification 的 TXT 归属验证记录，
  值形态为 verify_+32 位小写十六进制（与 DescribeVerifyContent.Content 逐字一致，
  该 API 仅用于本轮核验，未接入运行时）。DNS 事实只保留 zone 名单、RR/Type/Status
  与值形态布尔和分页完整性；绝不保留记录值明文。跳转/重定向与回源 Host/协议
  配置字段（https_force/http_force/set_req_host_header/forward_scheme）经
  官方功能函数文档核验，facts 保留原始 functions，由对应场景引擎
  只派生存在性/枚举事实与部分配置结论（不输出 HOST 原文/端口值）；配置存在
  不等于故障，5xx 根因仍需回源日志/源站证据。
SCHEMA_VERSION=2
"""
import datetime, json, re
SCHEMA_VERSION = 2

# 对客安全的核查项描述（禁止把内部 API 名渲染进对客文本）
API_LABEL = {
    'describe-cdn-domain-detail': '域名基本信息与证书状态',
    'describe-cdn-domain-configs': '域名功能配置',
    'describe-domain-http-code-data': '近期状态码统计',
    'describe-cdn-user-quota': '账号刷新预热配额',
    'query-account-balance': '账户可用余额',
    'query-resource-package-instances': '资源包清单',
    'query-bill': '当月账单',
    'describe-user-domains': '账号域名列表',
    'describe-dcdn-user-domains': '全站加速域名列表',
    'describe-domain-certificate-info': '域名证书详情',
}

def _j(s):
    try:
        return json.loads(s) if s else None
    except Exception:
        return None

def _num(x):
    try:
        return float(str(x).replace(',', ''))
    except Exception:
        return None

def _err_code(err):
    d = _j(err)
    if isinstance(d, dict) and d.get('error_code'):
        return str(d['error_code'])
    m = re.search(r'[A-Za-z]+\.[A-Za-z]+(?:NotFound|NoPermission|Denied|Exist|Throttling)?', err or '')
    return m.group(0) if m else ''

def _int(x):
    try:
        s = str(x).strip()
        return int(s) if s else None
    except (TypeError, ValueError):
        return None

def _float(x):
    try:
        s = str(x).replace(',', '').strip()
        return float(s) if s else None
    except (TypeError, ValueError):
        return None

def _parse_ts(value):
    """严格时间戳解析：只接受无歧义的“日期+时间”形态（ISO8601 / 空格分隔）。

    已核验形态（只读 CLI）：资源包 ExpiryTime 为
    'YYYY-MM-DDTHH:MM:SSZ'。证书 CertExpireTime 字段存在但核查时账号未部署证书，
    非空取值形态未核验：只接受带时间分量的无歧义格式；纯日期/epoch/其它形态
    一律视为字段不足返回 None（不产事实、不猜测）。
    """
    if not isinstance(value, str):
        return None
    m = re.fullmatch(
        r'(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)\s*(Z|[+-]\d{2}:?\d{2})?',
        value.strip())
    if not m:
        return None
    iso = m.group(1) + 'T' + m.group(2)
    tz = m.group(3)
    if tz is None or tz == 'Z':
        iso += '+00:00'
    else:
        iso += tz if ':' in tz else tz[:3] + ':' + tz[3:]
    try:
        dt = datetime.datetime.fromisoformat(iso)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=datetime.timezone.utc)

def _ref_now(evidence):
    """到期判断参考时间：优先 evidence 显式 now（测试可注入固定锚点）；
    未提供用当前 UTC；显式提供但不可解析 -> None（不产时间类事实，fail-closed）。
    参考时间允许纯日期（按当日 00:00 UTC）；到期时间本身仍要求带时间分量。
    """
    if not isinstance(evidence, dict) or 'now' not in evidence:
        return datetime.datetime.now(datetime.timezone.utc)
    value = evidence.get('now')
    if isinstance(value, datetime.datetime):
        return value if value.tzinfo else value.replace(tzinfo=datetime.timezone.utc)
    if isinstance(value, str):
        ts = _parse_ts(value)
        if ts is not None:
            return ts
        try:
            d = datetime.date.fromisoformat(value.strip())
        except ValueError:
            return None
        return datetime.datetime(d.year, d.month, d.day, tzinfo=datetime.timezone.utc)
    return None

def _cert_row(rows, target):
    """选取目标域名的证书信息行：有目标域名时只接受唯一精确匹配；
    无目标域名时只接受单行响应；多行歧义 -> None（不产事实）。
    """
    def norm(x):
        return str(x or '').strip().rstrip('.').lower()
    if target:
        matched = [x for x in rows if norm(x.get('DomainName')) == norm(target)]
        return matched[0] if len(matched) == 1 else None
    return rows[0] if len(rows) == 1 else None

def _top_error_code(entries, weights):
    """>=400 中权重（Count 或 Proportion）最大者；并列取较小 Code，保证确定性。"""
    best_code, best_w = None, None
    for (code, _c, _p), w in zip(entries, weights):
        if code < 400 or w is None:
            continue
        if best_w is None or w > best_w or (w == best_w and code < best_code):
            best_code, best_w = code, w
    return best_code

def _http_code_summary(d):
    """DescribeDomainHttpCodeData -> 状态码汇总事实（确定性、无LLM）。

    已核验响应形状：HttpCodeData.UsageData[].Value.CodeProportionData[]
        -> {Code, Proportion, Count}（Count/Proportion 均为字符串）。
    口径：
    - 所有条目 Count 可解析为整数 -> 整数求和；Ratio = 分类Count / 总Count。
    - 任一条目 Count 不可解析 -> 退回 Proportion 求和归一（此时不产 Count 字段）。
    - 无数据 / Code 全不可解析 / 总量<=0 / Proportion 也不全可解析 -> 不产任何字段。
    缺失 ≠ 否定：解析失败不产出字段，交由场景落 UNKNOWN。
    """
    usages = (d.get('HttpCodeData') or {}).get('UsageData') or []
    entries = []
    for usage in usages:
        if not isinstance(usage, dict):
            continue
        for cp in (usage.get('Value') or {}).get('CodeProportionData') or []:
            if not isinstance(cp, dict):
                continue
            code = _int(cp.get('Code'))
            if code is None:
                continue
            entries.append((code, cp.get('Count'), cp.get('Proportion')))
    if not entries:
        return {}
    counts = [_int(c) for _code, c, _p in entries]
    if all(c is not None for c in counts):
        total = sum(counts)
        if total <= 0:
            return {}
        def cat(pred):
            return sum(c for (code, _c, _p), c in zip(entries, counts) if pred(code))
        c403, c404 = cat(lambda k: k == 403), cat(lambda k: k == 404)
        c5xx = cat(lambda k: 500 <= k <= 599)
        out = {'http_total_count': total,
               'http_403_count': c403, 'http_404_count': c404, 'http_5xx_count': c5xx,
               'http_403_ratio': round(c403 / total, 4),
               'http_404_ratio': round(c404 / total, 4),
               'http_5xx_ratio': round(c5xx / total, 4)}
        top = _top_error_code(entries, counts)
        if top is not None:
            out['http_top_error_code'] = top
        return out
    props = [_float(p) for _code, _c, p in entries]
    if any(p is None for p in props):
        return {}
    total_p = sum(props)
    if total_p <= 0:
        return {}
    def catp(pred):
        return sum(p for (code, _c, _p), p in zip(entries, props) if pred(code))
    out = {'http_403_ratio': round(catp(lambda k: k == 403) / total_p, 4),
           'http_404_ratio': round(catp(lambda k: k == 404) / total_p, 4),
           'http_5xx_ratio': round(catp(lambda k: 500 <= k <= 599) / total_p, 4)}
    top = _top_error_code(entries, props)
    if top is not None:
        out['http_top_error_code'] = top
    return out

def extract(evidence):
    f = {'schema': SCHEMA_VERSION, 'reads': {}, 'domains': [], 'dcdn_domains': [],
         'packages': [], 'cdn_packages': [], 'functions': []}
    now = _ref_now(evidence)
    for r in evidence.get('reads', []):
        api = r.get('api', '')
        parts = api.split()
        short = parts[1] if len(parts) >= 2 else (parts[0] if parts else '')
        ok = bool(r.get('ok'))
        d = _j(r.get('out', '')) if ok else None
        parse_ok = isinstance(d, dict)
        f['reads'][short] = {'ok': ok, 'parse_ok': parse_ok,
                             'err_code': '' if ok else (r.get('code') or _err_code(r.get('err', '')))}
        if not parse_ok:
            continue  # 失败/截断/不可解析：不产事实
        if short == 'describe-cdn-domain-detail':
            m = d.get('GetDomainDetailModel') or {}
            f['domain_status'] = m.get('DomainStatus')
            f['cert_status'] = m.get('ServerCertificateStatus')
            f['ssl_protocol'] = m.get('SslProtocol')
            f['scope'] = m.get('Scope')
            f['cname'] = m.get('Cname')
            f['domain_description'] = m.get('Description', '')
            f['sources'] = [{'type': s.get('Type'), 'content': s.get('Content'), 'port': s.get('Port')}
                            for s in (m.get('SourceModels') or {}).get('SourceModel', [])]
        elif short == 'describe-domain-certificate-info':
            # 已核验响应（只读 CLI）：CertInfos.CertInfo[]，含
            # DomainName/ServerCertificateStatus/CertExpireTime/CertDomainName/
            # Status 等。只保留读取成功标记与到期时间；不保留证书内容/私钥/
            # 绑定域名清单（SAN 语义未核验，不产 SAN 事实、不做 SAN 判断）。
            rows = (d.get('CertInfos') or {}).get('CertInfo')
            if isinstance(rows, list) and rows and all(isinstance(x, dict) for x in rows):
                f['cert_info_ok'] = True
                row = _cert_row(rows, evidence.get('target_domain'))
                if row is not None:
                    expire = row.get('CertExpireTime')
                    if isinstance(expire, str) and expire.strip():
                        f['cert_expire_time'] = expire.strip()
                        ts = _parse_ts(expire)
                        if ts is not None and now is not None:
                            f['cert_expired'] = ts < now
                            f['cert_expiring'] = (
                                now <= ts <= now + datetime.timedelta(days=30))
        elif short == 'describe-cdn-user-quota':
            for src, dst in [('RefreshUrlQuota', 'refresh_url_quota'), ('RefreshUrlRemain', 'refresh_url_remain'),
                             ('PreloadQuota', 'preload_quota'), ('PreloadRemain', 'preload_remain'),
                             ('RefreshDirQuota', 'dir_quota'), ('RefreshDirRemain', 'dir_remain'),
                             ('DomainQuota', 'domain_quota')]:
                if src in d:
                    f[dst] = d[src]
        elif short == 'query-account-balance':
            b = d.get('Data') or {}
            f['cash'] = b.get('AvailableCashAmount')
            f['available'] = b.get('AvailableAmount')
            f['credit'] = b.get('CreditAmount')
            f['available_num'] = _num(b.get('AvailableAmount'))
        elif short == 'query-bill':
            # 已核验响应（只读 CLI，BillingCycle 为当月 YYYY-MM）：
            # Data.{BillingCycle,TotalCount,PageNum,PageSize,Items.Item[]}。
            # 只保留账期/条目数/分页完整性最小摘要；不保留金额/折扣/账户标识，
            # 不做金额计算，不据此判断账单异常（无已核验异常判据）。
            data = d.get('Data') or {}
            cycle = data.get('BillingCycle')
            if isinstance(cycle, str) and cycle.strip():
                f['bill_cycle'] = cycle.strip()
            tc = _int(data.get('TotalCount'))
            if tc is not None:
                f['bill_total_count'] = tc
            items = (data.get('Items') or {}).get('Item')
            if isinstance(items, list):
                f['bill_item_count'] = len(items)
                f['bill_page_complete'] = (
                    tc is not None and len(items) == tc
                    and isinstance(data.get('Items'), dict)
                    and isinstance((data.get('Items') or {}).get('Item'), list))
        elif short == 'query-resource-package-instances':
            data = d.get('Data') or {}
            ins = (data.get('Instances') or data.get('ResourcePackageInstances') or {}).get('Instance', []) or []
            tc = data.get('TotalCount')
            f['package_total_count'] = tc
            f['package_page_complete'] = str(tc).isdigit() and len(ins) == int(tc) and isinstance(data.get('Instances') or data.get('ResourcePackageInstances'), dict) and isinstance((data.get('Instances') or data.get('ResourcePackageInstances') or {}).get('Instance'), list)
            f['packages'] = [{'commodity': x.get('CommodityCode'),
                              'products': (x.get('ApplicableProducts') or {}).get('Product', []) or [],
                              'region': x.get('Region'), 'total': x.get('TotalAmount'),
                              'remaining': x.get('RemainingAmount'), 'status': x.get('Status'),
                              'expiry': x.get('ExpiryTime'), 'remark': x.get('Remark', '')} for x in ins]
        elif short == 'describe-user-domains':
            f['domains'] = [{'name': x.get('DomainName'), 'status': x.get('DomainStatus')}
                            for x in (d.get('Domains') or {}).get('PageData', [])]
        elif short == 'describe-dcdn-user-domains':
            f['dcdn_domains'] = [{'name': x.get('DomainName'), 'status': x.get('DomainStatus')}
                                 for x in (d.get('Domains') or {}).get('PageData', [])]
        elif short == 'describe-domains':
            # 只读 CLI 核验：alidns DescribeDomains。
            # 只保留 zone 名单与分页完整性；不保留 zone 其它属性。
            data = d.get('Domains') or {}
            rows = data.get('Domain')
            if isinstance(rows, list):
                f['dns_zones'] = [x.get('DomainName') for x in rows
                                  if isinstance(x, dict)
                                  and isinstance(x.get('DomainName'), str)
                                  and x.get('DomainName').strip()]
                tc = _int(d.get('TotalCount'))
                f['dns_zones_page_complete'] = tc is not None and len(rows) == tc
        elif short == 'describe-domain-records':
            # 只读 CLI 核验：alidns DescribeDomainRecords。
            # 只保留 RR/Type/Status 与值形态布尔（verify_+32 位小写十六进制）；
            # 绝不保留记录值明文（TXT 验证值、CNAME 目标等）。
            data = d.get('DomainRecords') or {}
            rows = data.get('Record')
            if isinstance(rows, list):
                f['dns_records'] = [
                    {'rr': x.get('RR'), 'type': x.get('Type'),
                     'status': x.get('Status'),
                     'verify_shape': bool(re.fullmatch(
                         r'verify_[0-9a-f]{32}', str(x.get('Value') or '')))}
                    for x in rows if isinstance(x, dict)]
                tc = _int(d.get('TotalCount'))
                f['dns_records_page_complete'] = tc is not None and len(rows) == tc
        elif short == 'describe-domain-bps-data':
            vals = [x.get('Value') for x in (d.get('BpsDataPerInterval') or {}).get('DataModule', []) if x.get('Value') is not None]
            if vals:
                nums=[float(v) for v in vals if re.fullmatch(r'\d+(?:\.\d+)?', str(v))]
                if not nums: continue
                peak = max(nums)
                f['bps_peak'] = peak
                f['bps_peak_gbps'] = round(peak / 1e9, 3)
        elif short == 'describe-domain-http-code-data':
            f.update(_http_code_summary(d))
        elif short == 'describe-cdn-domain-configs':
            f['functions'] = [{'name': c.get('FunctionName'),
                               'args': {a.get('ArgName'): a.get('ArgValue')
                                        for a in (c.get('FunctionArgs') or {}).get('FunctionArg', [])}}
                              for c in (d.get('DomainConfigs') or {}).get('DomainConfig', [])]
    f['cdn_packages'] = [p for p in f['packages']
                         if any(str(x).lower() in ('cdn', 'dcdn') for x in p.get('products', []))
                         or 'cdn' in str(p.get('commodity', '')).lower()]
    # 资源包到期摘要：仅当 CDN 过滤后存在可明确解析的到期时间时产出；
    # 缺失/不可解析 -> 不产事实。存在性判断不受分页完整性影响（读到的包即事实）。
    if now is not None and f['cdn_packages']:
        known = [t for t in (_parse_ts(p.get('expiry')) for p in f['cdn_packages'])
                 if t is not None]
        if known:
            f['cdn_package_expired'] = any(t < now for t in known)
            f['cdn_package_expiring'] = (
                any(now <= t <= now + datetime.timedelta(days=30) for t in known))
    return f
