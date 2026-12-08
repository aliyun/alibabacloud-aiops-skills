#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""阿里云发布雷达 CLI —— alibabacloud-help-doc-release-insight

跟踪阿里云产品发布动态（云产品动态公开 API）与帮助中心文档更新。
仅使用 Python 3.9+ 标准库；只读公开数据，不写任何云资源，不需要 AK/登录态。
数据源契约与已知坑见 references/api-notes.md。

用法: python3 release_radar.py --help
退出码: 0 正常 / 2 参数错误 / 3 全部抓取失败 / 4 部分失败(digest 仍输出)
"""

# Dependencies: Python 3.9+ standard library only.
# Requirements: none — no third-party packages, no pip install needed.

import argparse
import calendar
import difflib
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

SKILL_DIR = Path(__file__).resolve().parent.parent
CATALOG_PATH = SKILL_DIR / "references" / "catalog.json"
CONFIG_DIR = Path(os.environ.get(
    "RELEASEINSIGHT_HOME",
    str(Path.home() / ".config" / "alibabacloud-help-doc-release-insight")))

YUNZHI_API = "https://yunzhi.aliyun.com/api/feature"
HELP_BASE = "https://help.aliyun.com"
ROOT_LLMS = HELP_BASE + "/zh/llms.txt"
NEWS_REFERER = "https://www.aliyun.com/product/news"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")
CST = timezone(timedelta(hours=8))

# 类型枚举（与 listFeatureTypes 实测一致；中文名可直接用于 --type）
FEATURE_TYPES = {
    "NEW_FEATURE_SPEC": "新功能/规格",
    "EXPERIENCE": "功能优化",
    "NEW_PRODUCT": "新产品",
    "NEW_REGION_AZONE": "新地域/新可用区",
    "PRODUCT_NAME_UPDATE": "产品名称变更",
    "PRICE_CHANGE": "价格调整",
    "OTHERS": "其他",
}
TYPE_NAME_TO_CODE = {v: k for k, v in FEATURE_TYPES.items()}

# 关键词标记：仅提示线索，不下结论；影响分析由 Agent 依 analysis-guide.md 完成
ATTENTION_RULES = [
    ("DEPRECATION_RISK", r"下线|停售|停止支持|不再支持"),
    ("BREAKING_RISK", r"不兼容|强制升级|默认值变更|配额调整"),
    ("PRICING", r"计费变更"),
    ("PREVIEW", r"公测|邀测|灰度"),
]

DEFAULT_DAYS = 14
SEEN_IDS_CAP = 500
MAX_PAGES = 120          # 全量兜底翻页上限（当前总量约 1.1 万条 / 100 每页）
PAGE_SIZE = 100


def log(msg):
    """诊断信息一律走 stderr，stdout 只输出结构化结果。"""
    print(msg, file=sys.stderr)


def now_iso():
    return datetime.now(CST).isoformat(timespec="seconds")


# ---------------------------------------------------------------- HTTP

class FetchError(Exception):
    pass


_last_request_at = 0.0


def http_get(url, params=None, interval=0.5, retries=3, timeout=25, headers=None):
    """串行限速 GET。429/5xx/网络错误按 1s/2s/4s 退避重试，最多 retries 次。"""
    global _last_request_at
    full = url + ("?" + urlencode(params, doseq=True) if params else "")
    hdrs = {"User-Agent": UA, "Accept": "*/*"}
    hdrs.update(headers or {})
    last_err = None
    for attempt in range(retries + 1):
        wait = interval - (time.monotonic() - _last_request_at)
        if wait > 0:
            time.sleep(wait)
        _last_request_at = time.monotonic()
        try:
            with urlopen(Request(full, headers=hdrs), timeout=timeout) as resp:
                return resp.read(), resp.headers.get("Content-Type", "")
        except HTTPError as e:
            last_err = FetchError("HTTP %d for %s" % (e.code, full))
            if not (e.code == 429 or 500 <= e.code < 600):
                raise last_err from e
        except (URLError, TimeoutError, OSError) as e:
            last_err = FetchError("network error for %s: %s" % (full, e))
        if attempt < retries:
            time.sleep(2 ** attempt)
    raise last_err


def http_post_json(url, payload, timeout=20):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = Request(url, data=body, headers={
        "User-Agent": UA, "Content-Type": "application/json"})
    with urlopen(req, timeout=timeout) as resp:
        return resp.read()


# ---------------------------------------------------------------- 日期与标记

def normalize_date(raw):
    """归一化为 (YYYY-MM-DD, precision)。月精度取当月末日用于过滤，展示保留原值。"""
    if not raw:
        return None, None
    s = str(raw).strip()
    m = re.search(r"(\d{4})[-/年.](\d{1,2})[-/月.](\d{1,2})", s)
    if m:
        y, mo, d = map(int, m.groups())
        try:
            return "%04d-%02d-%02d" % (y, mo, d), "day"
        except ValueError:
            pass
    m = re.search(r"(\d{4})[-/年.](\d{1,2})月?", s)
    if m:
        y, mo = int(m.group(1)), int(m.group(2))
        if 1 <= mo <= 12:
            last = calendar.monthrange(y, mo)[1]
            return "%04d-%02d-%02d" % (y, mo, last), "month"
    return None, None


def date_to_ts(iso):
    if not iso:
        return 0
    return int(datetime.strptime(iso, "%Y-%m-%d")
               .replace(tzinfo=CST).timestamp() * 1000)


def attention_flags(text):
    return [name for name, pat in ATTENTION_RULES if re.search(pat, text or "")]


# ---------------------------------------------------------------- 云产品动态 API

def api_list_features(codes=None, types=None, query=None, page=1, page_size=PAGE_SIZE):
    params = {"pageNum": page, "pageSize": page_size}
    if codes:
        params["productCodes"] = list(codes)
    if types:
        params["featureTypes"] = list(types)
    if query:
        params["query"] = query
    body, _ = http_get(YUNZHI_API + "/listSeoFeatures", params=params,
                       headers={"Referer": NEWS_REFERER})
    data = json.loads(body)
    if not data.get("success"):
        raise FetchError("listSeoFeatures 返回失败: %s" % data.get("message"))
    return data["data"]


def make_feature(rec):
    iso, precision = normalize_date(rec.get("releaseTime"))
    regions = rec.get("impactRegions") or ""
    if isinstance(regions, list):
        regions = "、".join(str(x) for x in regions)
    title = rec.get("featureTitle") or ""
    summary = rec.get("featureSummary") or ""
    return {
        "featureId": rec.get("featureId"),
        "productCode": rec.get("productCode"),
        "productName": rec.get("productName"),
        "title": title,
        "summary": summary,
        "typeCode": rec.get("featureTypeCode"),
        "typeName": rec.get("featureTypeName") or FEATURE_TYPES.get(rec.get("featureTypeCode"), ""),
        "releaseTime": iso,
        "releaseTimeRaw": rec.get("releaseTime"),
        "releasePrecision": precision,
        "releaseTimestamp": rec.get("releaseTimestamp") or date_to_ts(iso),
        "regions": regions,
        "detailUrl": "https://www.aliyun.com/product/news/%s" % rec.get("featureId"),
        "docLinks": [],
        "attentionFlags": attention_flags(title + " " + summary),
    }


def fetch_product_window(code, lower_ts, types=None, query=None):
    """拉取单产品时间窗内动态。降序早停；页内乱序则全量翻页兜底。"""
    features, page, ordered = [], 1, True
    prev_oldest = None
    total_pages = 1
    while page <= min(total_pages, MAX_PAGES):
        data = api_list_features(codes=[code] if code else None,
                                 types=types, query=query, page=page)
        content = data.get("content") or []
        total_pages = data.get("totalPages") or 1
        if not content:
            break
        stamps = [r.get("releaseTimestamp") or 0 for r in content]
        if any(a < b for a, b in zip(stamps, stamps[1:])):
            ordered = False
        if prev_oldest is not None and stamps and stamps[0] > prev_oldest:
            ordered = False
        for rec in content:
            features.append(make_feature(rec))
        prev_oldest = min(stamps) if stamps else prev_oldest
        # 服务端无时间过滤：降序成立时，页内最旧条目早于下界即可停止翻页
        if ordered and prev_oldest is not None and prev_oldest < lower_ts:
            break
        page += 1
    if not ordered:
        log("提示: %s 返回时间序异常，已全量翻页兜底（上限 %d 页）" % (code or "全局", MAX_PAGES))
    return [f for f in features if f["releaseTimestamp"] >= lower_ts]


# ---------------------------------------------------------------- catalog

def load_catalog():
    if not CATALOG_PATH.exists():
        return {"version": None, "products": [], "bundles": []}
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def catalog_index(catalog):
    by_key = {}
    for p in catalog["products"]:
        by_key[p["code"].lower()] = p
        for a in p.get("aliases", []):
            by_key.setdefault(a.lower(), p)
    for b in catalog.get("bundles", []):
        by_key.setdefault(b["name"].lower(), b)
    return by_key


def resolve_names(catalog, names):
    """code/别名/bundle → 产品 code 列表。未知名称报错并给最近似建议。"""
    idx = catalog_index(catalog)
    codes, unknown = [], []
    for name in names:
        key = str(name).strip().lower()
        hit = idx.get(key)
        if hit is None:
            unknown.append(name)
        elif "codes" in hit:
            codes.extend(hit["codes"])
        else:
            codes.append(hit["code"])
    if unknown:
        suggestions = []
        keys = list(idx.keys())
        for name in unknown:
            close = difflib.get_close_matches(str(name).lower(), keys, n=3, cutoff=0.5)
            suggestions.append("%s（您是否想找: %s）" % (name, ", ".join(close) or "无相近项"))
        log("错误: 未知产品/别名/bundle: %s\n用 --list-catalog 查看全部可选项。" % "; ".join(suggestions))
        raise SystemExit(2)
    seen, out = set(), []
    for c in codes:
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out


def split_names(values):
    out = []
    for v in values or []:
        out.extend(x.strip() for x in str(v).split(",") if x.strip())
    return out


# ---------------------------------------------------------------- 本地存储

def config_path(name):
    return CONFIG_DIR / name


def load_json(name, default):
    p = config_path(name)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return default


def save_json(name, data):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    config_path(name).write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_subscriptions():
    return load_json("subscriptions.json", {"products": [], "updated_at": None})


def load_state():
    return load_json("state.json", {"last_check": None, "watermarks": {}, "seen_ids": {}})


def confirm_or_preview(message, yes):
    """非交互设计：不用 input()（Agent 运行在非交互 shell）。
    未带 --yes 时仅打印预览并提示，由 Agent 在用户确认后带 --yes 重跑。"""
    if yes:
        return True
    print(message)
    print("\n以上为变更预览，未写入。确认无误后追加 --yes 重新执行。")
    return False


# ---------------------------------------------------------------- 发布记录页解析

class TableParser(HTMLParser):
    """提取 <table> 行：每格纯文本 + 链接。兼容 thead/tbody、嵌套 p/ul/b 等标签。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows = []
        self._row = None
        self._cell = None
        self._href = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th"):
            self._cell = {"text": [], "links": []}
        elif tag == "a" and self._cell is not None:
            self._href = dict(attrs).get("href")

    def handle_endtag(self, tag):
        if tag == "a":
            self._href = None
        elif tag in ("td", "th") and self._cell is not None:
            if self._row is None:
                self._row = []
            self._cell["text"] = re.sub(r"\s+", " ", "".join(self._cell["text"])).strip()
            self._row.append(self._cell)
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell["text"].append(data)
            if self._href:
                self._cell["links"].append(self._href)


def parse_tables(html_fragment):
    parser = TableParser()
    parser.feed(html_fragment)
    return parser.rows


def map_columns(header_cells):
    """按表头自适应列映射，兼容 ECS 5 列 / SLS 4 列及列序变化。"""
    mapping = {}
    for i, cell in enumerate(header_cells):
        t = cell["text"]
        if "功能名称" in t or "特性名称" in t:
            mapping["title"] = i
        elif "功能概述" in t or "功能描述" in t or "特性描述" in t:
            mapping["desc"] = i
        elif "发布时间" in t or "发布日期" in t:
            mapping["date"] = i
        elif "地域" in t:
            mapping["regions"] = i
        elif "相关文档" in t or "文档链接" in t:
            mapping["links"] = i
    return mapping if "title" in mapping else None


class MonthContext:
    """跟踪年/月上下文。ECS 月份是纯文本行（2026年10月），SLS 是 ## 标题，均需兼容。"""

    YEAR_HEAD = re.compile(r"^#{1,6}\s*\**\s*(\d{4})\s*年\s*\**\s*$")
    MONTH_HEAD = re.compile(r"^#{1,6}\s*\**\s*(\d{4})\s*年\s*(\d{1,2})\s*月")
    MONTH_LINE = re.compile(r"^\s*\**\s*(\d{4})\s*年\s*(\d{1,2})\s*月\s*\**\s*$")

    def __init__(self):
        self.year, self.month = None, None

    def feed_line(self, line):
        m = self.MONTH_HEAD.match(line) or self.MONTH_LINE.match(line)
        if m:
            self.year, self.month = int(m.group(1)), int(m.group(2))
            return
        m = self.YEAR_HEAD.match(line)
        if m:
            self.year, self.month = int(m.group(1)), None

    def iso(self):
        if self.year and self.month:
            return "%04d-%02d" % (self.year, self.month)
        return None


def rows_to_entries(rows, month_iso):
    entries = []
    if not rows:
        return entries
    mapping = map_columns(rows[0])
    if mapping is None:
        return entries
    for row in rows[1:]:
        def cell(key):
            i = mapping.get(key)
            return row[i] if i is not None and i < len(row) else {"text": "", "links": []}
        title = cell("title")["text"]
        if not title:
            continue
        raw_date = cell("date")["text"]
        iso, precision = normalize_date(raw_date)
        if not iso and month_iso:
            iso, precision = normalize_date(month_iso)
        links = [l for l in cell("links")["links"] if l.startswith("http")]
        entries.append({
            "title": title,
            "desc": cell("desc")["text"],
            "date": iso,
            "dateRaw": raw_date or month_iso,
            "precision": precision,
            "regions": cell("regions")["text"],
            "links": links,
        })
    return entries


def parse_release_md(text):
    """解析 .md 直出的发布记录：按行跟踪年月上下文，逐行提取内嵌 <table>。"""
    ctx = MonthContext()
    entries = []
    for line in text.splitlines():
        ctx.feed_line(line)
        for m in re.finditer(r"<table\b.*?</table>", line, re.S | re.I):
            entries.extend(rows_to_entries(parse_tables(m.group(0)), ctx.iso()))
    return entries


def extract_ice_props(html):
    """从页面 HTML 提取 window.__ICE_PAGE_PROPS__ JSON（花括号配平扫描）。"""
    m = re.search(r"window\.__ICE_PAGE_PROPS__\s*=\s*", html)
    if not m:
        return None
    start = html.find("{", m.end())
    if start < 0:
        return None
    depth, in_str, esc = 0, False, False
    for j in range(start, len(html)):
        c = html[j]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(html[start:j + 1])
                except ValueError:
                    return None
    return None


def parse_release_html(html):
    """降级路径：解析 SSR HTML 中的标题年月 + 表格。"""
    ctx = MonthContext()
    entries = []
    pattern = re.compile(r"<h([1-6])[^>]*>(.*?)</h\1>|<table\b.*?</table>", re.S | re.I)
    for m in pattern.finditer(html):
        frag = m.group(0)
        if frag.lower().startswith("<h"):
            text = re.sub(r"<[^>]+>", "", m.group(2) or "").strip()
            ctx.feed_line("## " + text)
        else:
            entries.extend(rows_to_entries(parse_tables(frag), ctx.iso()))
    return entries


def strip_md_suffix(url):
    """面向用户展示的链接去掉 .md 后缀（官方约定：.md 链接去后缀即 HTML 页面）。"""
    return re.sub(r"\.md$", "", url)


def fetch_release_page(url):
    """首选 .md 直出；失败回退原页面 __ICE_PAGE_PROPS__。返回 (entries, source, lastModified)。"""
    md_url = url if url.endswith(".md") else url + ".md"
    try:
        body, ctype = http_get(md_url)
        text = body.decode("utf-8", errors="replace")
        if "markdown" in ctype or "<table" in text or re.search(r"^#{1,6} ", text, re.M):
            return parse_release_md(text), "md", None
    except FetchError as e:
        log("  .md 直出失败(%s)，回退 SSR 页面: %s" % (e, url))
    try:
        body, _ = http_get(strip_md_suffix(url))
        props = extract_ice_props(body.decode("utf-8", errors="replace"))
        store = (((props or {}).get("docDetailData") or {}).get("storeData") or {}).get("data") or {}
        content = store.get("content") or ""
        if content:
            return parse_release_html(content), "ssr", store.get("lastModifiedTime")
    except FetchError as e:
        log("  SSR 回退也失败: %s" % e)
    return [], "failed", None


def enrich_product(entry, features):
    """M5：抓发布记录页补充 docLinks；帮助页有而 API 无的条目列为 docs_only。"""
    result = {"status": "skipped", "pages": 0, "matched": 0, "docs_only": [], "lastModified": None}
    urls = entry.get("release_notes_urls") or []
    if not urls:
        result["reason"] = "catalog 无该产品发布记录页，可用 --refresh-catalog 补充"
        return result
    all_entries = []
    for url in urls:
        entries, source, last_mod = fetch_release_page(url)
        if source == "failed":
            continue
        result["pages"] += 1
        result["lastModified"] = last_mod or result["lastModified"]
        all_entries.extend(entries)
    if not result["pages"]:
        result["reason"] = "全部发布记录页抓取失败"
        return result
    result["status"] = "ok"
    matched_titles = set()
    for f in features:
        best, best_ratio = None, 0.0
        for e in all_entries:
            ratio = difflib.SequenceMatcher(None, f["title"], e["title"]).ratio()
            if ratio > best_ratio:
                best, best_ratio = e, ratio
        if best and best_ratio >= 0.8:
            f["docLinks"] = sorted(set(f["docLinks"]) | set(strip_md_suffix(l) for l in best["links"]))
            matched_titles.add(best["title"])
            result["matched"] += 1
    result["docs_only"] = [e for e in all_entries if e["title"] not in matched_titles]
    return result# ---------------------------------------------------------------- llms.txt 与 catalog 生成

# 种子产品：match 为根 llms.txt 中产品名包含的关键词（忽略空格，可多个，命中条目的
# 发布记录页合并）；codes 为候选 yunzhi productCode（help slug 与 productCode 常不一致，
# 按序尝试，首个 totalElements>0 者固化。实测映射：ALB/NLB/CLB→slb、CEN→cbn、PAI→learn、
# 百炼→sfm、Redis/Tair→kvstore、RDS→mysql、ACK→csk、EMR→emapreduce、DataWorks→dide）。
SEED_PRODUCTS = [
    {"match": ["云服务器 ECS"], "codes": ["ecs"], "aliases": ["ECS", "云服务器"]},
    {"match": ["弹性伸缩"], "codes": ["ess"], "aliases": ["ESS", "弹性伸缩"]},
    {"match": ["轻量应用服务器"], "codes": ["swas"], "aliases": ["SWAS", "轻量服务器"]},
    {"match": ["函数计算"], "codes": ["fc"], "aliases": ["FC", "函数计算"]},
    {"match": ["Serverless 应用引擎"], "codes": ["sae"], "aliases": ["SAE"]},
    {"match": ["弹性容器实例"], "codes": ["eci"], "aliases": ["ECI"]},
    {"match": ["ACK托管与专有集群", "容器服务Kubernetes版"], "codes": ["csk", "cs", "ack"],
     "aliases": ["ACK", "容器服务"], "name": "容器服务 Kubernetes 版 ACK"},
    {"match": ["容器镜像服务"], "codes": ["acr", "cr"], "aliases": ["ACR"]},
    {"match": ["对象存储"], "codes": ["oss"], "aliases": ["OSS"]},
    {"match": ["文件存储 NAS", "文件存储NAS"], "codes": ["nas"], "aliases": ["NAS"]},
    {"match": ["表格存储"], "codes": ["ots", "tablestore"], "aliases": ["Tablestore", "OTS"]},
    {"match": ["云备份"], "codes": ["hbr"], "aliases": ["HBR", "备份"]},
    {"match": ["传统型负载均衡CLB", "应用型负载均衡ALB", "网络型负载均衡NLB"],
     "codes": ["slb"], "aliases": ["SLB", "CLB", "ALB", "NLB", "负载均衡"],
     "name": "负载均衡 SLB（CLB/ALB/NLB）"},
    {"match": ["专有网络"], "codes": ["vpc"], "aliases": ["VPC"]},
    {"match": ["弹性公网IP"], "codes": ["eip"], "aliases": ["EIP", "弹性公网IP"]},
    {"match": ["NAT网关"], "codes": ["nat"], "aliases": ["NAT", "NAT网关"]},
    {"match": ["云企业网"], "codes": ["cbn", "cen"], "aliases": ["CEN", "云企业网"]},
    {"match": ["全球加速"], "codes": ["ga"], "aliases": ["GA", "全球加速"]},
    {"match": ["私网连接"], "codes": ["privatelink"], "aliases": ["PrivateLink"]},
    {"match": ["CDN"], "codes": ["cdn"], "aliases": ["CDN"]},
    {"match": ["边缘安全加速"], "codes": ["dcdn", "esa"], "aliases": ["ESA", "DCDN"]},
    {"match": ["IPsec-VPN", "VPN网关"], "codes": ["vpn"], "aliases": ["VPN", "VPN网关"]},
    {"match": ["云解析DNS"], "codes": ["dns", "alidns"], "aliases": ["DNS", "云解析"]},
    {"match": ["高速通道"], "codes": ["expressconnect"], "aliases": ["高速通道", "专线"]},
    {"match": ["RDS MySQL"], "codes": ["mysql", "rds"], "aliases": ["RDS", "RDS MySQL"]},
    {"match": ["RDS PostgreSQL"], "codes": ["postgresql"], "aliases": ["RDS PostgreSQL", "PG"]},
    {"match": ["PolarDB MySQL"], "codes": ["polardb"], "aliases": ["PolarDB"]},
    {"match": ["Tair"], "codes": ["kvstore", "redis", "tair"], "aliases": ["Redis", "Tair"]},
    {"match": ["MongoDB"], "codes": ["mongodb"], "aliases": ["MongoDB"]},
    {"match": ["数据传输服务"], "codes": ["dts"], "aliases": ["DTS"]},
    {"match": ["数据管理"], "codes": ["dms"], "aliases": ["DMS"]},
    {"match": ["AnalyticDB MySQL"], "codes": ["ads", "adb"], "aliases": ["ADB", "AnalyticDB"]},
    {"match": ["云安全中心"], "codes": ["sas", "aegis"], "aliases": ["SAS", "云安全中心"]},
    {"match": ["Web应用防火墙3.0", "Web应用防火墙"], "codes": ["waf"], "aliases": ["WAF"]},
    {"match": ["云防火墙"], "codes": ["cfw"], "aliases": ["CFW", "云防火墙"]},
    {"match": ["DDoS高防", "DDoS防护"], "codes": ["ddos", "ddoscoo"], "aliases": ["DDoS"]},
    {"match": ["数字证书管理服务"], "codes": ["cas"], "aliases": ["SSL证书", "CAS"]},
    {"match": ["密钥管理服务"], "codes": ["kms"], "aliases": ["KMS"]},
    {"match": ["日志服务"], "codes": ["sls"], "aliases": ["SLS", "日志服务"]},
    {"match": ["云监控"], "codes": ["cms"], "aliases": ["CloudMonitor", "云监控"]},
    {"match": ["应用实时监控", "应用监控"], "codes": ["arms"], "aliases": ["ARMS"]},
    {"match": ["RocketMQ"], "codes": ["rocketmq", "ons"], "aliases": ["RocketMQ", "消息队列"]},
    {"match": ["Kafka"], "codes": ["alikafka", "kafka"], "aliases": ["Kafka"]},
    {"match": ["微服务引擎"], "codes": ["mse"], "aliases": ["MSE"]},
    {"match": ["原API网关", "API 网关"], "codes": ["apigateway", "cloudapi"], "aliases": ["API网关"]},
    {"match": ["人工智能平台 PAI"], "codes": ["learn", "pai"], "aliases": ["PAI"]},
    {"match": ["百炼"], "codes": ["sfm", "model-studio", "bailian"], "aliases": ["百炼", "Model Studio"]},
    {"match": ["MaxCompute"], "codes": ["odps", "maxcompute"], "aliases": ["MaxCompute", "ODPS"]},
    {"match": ["DataWorks"], "codes": ["dide", "dataworks"], "aliases": ["DataWorks"]},
    {"match": ["E-MapReduce", "EMR on ECS"], "codes": ["emapreduce", "emr"], "aliases": ["EMR"]},
    {"match": ["流计算Flink", "实时计算 Flink"], "codes": ["sc", "flink"], "aliases": ["Flink", "实时计算"]},
    {"match": ["Hologres"], "codes": ["hologram", "hologres"], "aliases": ["Hologres"]},
    {"match": ["Elasticsearch"], "codes": ["elasticsearch"], "aliases": ["ES", "Elasticsearch"]},
    {"match": ["Quick BI"], "codes": ["quickbi"], "aliases": ["QuickBI"]},
]

BUNDLES = [
    {"name": "network", "label": "网络产品全家桶",
     "codes": ["slb", "vpc", "eip", "nat", "cbn", "ga", "privatelink", "cdn", "dcdn", "vpn", "dns", "expressconnect"]},
    {"name": "database", "label": "数据库全家桶",
     "codes": ["mysql", "postgresql", "polardb", "kvstore", "mongodb", "dts", "dms", "ads"]},
    {"name": "ai", "label": "AI 产品全家桶", "codes": ["learn", "sfm"]},
    {"name": "observability", "label": "可观测全家桶", "codes": ["sls", "cms", "arms"]},
    {"name": "security", "label": "安全全家桶",
     "codes": ["sas", "waf", "cfw", "ddos", "cas", "kms"]},
]

LLMS_ENTRY = re.compile(r"^-\s*\[([^\]]+)\]\((https?://[^)]+)\)")


def parse_root_llms(text):
    """根索引 → [{name, category, llms_txt, slug}]。跳过站点语言分节。"""
    products, category = [], None
    for line in text.splitlines():
        if line.startswith("## "):
            category = line[3:].strip()
            continue
        m = LLMS_ENTRY.match(line.strip())
        if not m or category in (None, "可用站点与语言"):
            continue
        name, url = m.groups()
        if not url.endswith("llms.txt"):
            continue
        slug_m = re.search(r"help\.aliyun\.com/zh/([a-z0-9-]+)/llms\.txt$", url)
        products.append({"name": name, "category": category, "llms_txt": url,
                         "slug": slug_m.group(1) if slug_m else None})
    return products


def _is_release_link(title, url):
    return bool(re.search(r"release", url) or re.search(r"发布记录|发布历史|更新历史", title))


def parse_release_urls_from_llms(text):
    """产品 llms.txt → 发布记录页 URL 列表（去 .md，支持多页）。
    优先『动态与公告』分节；部分产品（如 SLS）无此分节，回退全文扫描。"""
    urls, section_urls = [], []
    in_section = False
    for line in text.splitlines():
        if line.startswith("## "):
            in_section = "动态与公告" in line
            continue
        m = LLMS_ENTRY.match(line.strip())
        if not m:
            continue
        title, url = m.groups()
        if not _is_release_link(title, url):
            continue
        clean = strip_md_suffix(url)
        if clean not in urls:
            urls.append(clean)
        if in_section and clean not in section_urls:
            section_urls.append(clean)
    return section_urls or urls


def verify_code(code):
    try:
        data = api_list_features(codes=[code], page=1, page_size=1)
        return (data.get("totalElements") or 0) > 0
    except FetchError:
        return False


def discover_release_urls(llms_url):
    try:
        body, _ = http_get(llms_url)
        return parse_release_urls_from_llms(body.decode("utf-8", errors="replace"))
    except FetchError as e:
        log("  产品 llms.txt 抓取失败: %s (%s)" % (llms_url, e))
        return []


def refresh_catalog(yes):
    """M1：官方根 llms.txt 驱动生成/刷新 catalog。不带 --yes 仅输出 diff。"""
    log("获取根索引 %s ..." % ROOT_LLMS)
    body, _ = http_get(ROOT_LLMS)
    root_products = parse_root_llms(body.decode("utf-8", errors="replace"))
    log("根索引含 %d 个产品条目，开始验证 %d 个种子产品..." % (len(root_products), len(SEED_PRODUCTS)))
    old = load_catalog()
    old_by_code = {p["code"]: p for p in old["products"]}
    products, failed = [], []
    norm = lambda s: re.sub(r"\s+", "", s).lower()
    for seed in SEED_PRODUCTS:
        matches = [norm(m) for m in seed["match"]]
        entries = [p for p in root_products if any(m in norm(p["name"]) for m in matches)]
        if not entries:
            failed.append((seed["match"][0], "根索引未找到匹配产品名"))
            continue
        entry = entries[0]
        slug_candidates = list(dict.fromkeys(
            seed["codes"] + [p["slug"] for p in entries if p["slug"]]))
        code = next((c for c in slug_candidates if verify_code(c)), None)
        if code is None:
            failed.append((entry["name"], "候选 code 均未通过 API 验证: %s" % slug_candidates))
            continue
        urls = []
        for e in entries:
            for u in discover_release_urls(e["llms_txt"]):
                if u not in urls:
                    urls.append(u)
        # 主记录页优先，版本分页（v5-0-4 等）靠后；上限 12 个，避免 enrich/验证请求量过大
        urls.sort(key=lambda u: bool(re.search(r"v\d+-\d+|/\d{4}", u)))
        urls = urls[:12]
        products.append({
            "code": code, "name": seed.get("name") or entry["name"], "category": entry["category"],
            "llms_txt": entry["llms_txt"], "release_notes_urls": urls,
            "aliases": list(dict.fromkeys(seed["aliases"] + [code.upper()])),
        })
        log("  ✓ %s → %s（发布记录页 %d 个）" % (entry["name"], code, len(urls)))
    present = {p["code"] for p in products}
    bundles = [{"name": b["name"], "label": b["label"],
                "codes": [c for c in b["codes"] if c in present]} for b in BUNDLES]
    new_catalog = {"version": datetime.now(CST).strftime("%Y-%m-%d"),
                   "products": products, "bundles": bundles}
    # diff 摘要
    added = [p["code"] for p in products if p["code"] not in old_by_code]
    removed = [c for c in old_by_code if c not in present]
    changed = [p["code"] for p in products if p["code"] in old_by_code
               and p["release_notes_urls"] != old_by_code[p["code"]].get("release_notes_urls")]
    summary = ["catalog 刷新预览：共 %d 个产品通过验证" % len(products),
               "  新增: %s" % (", ".join(added) or "无"),
               "  移除: %s" % (", ".join(removed) or "无"),
               "  发布记录页变化: %s" % (", ".join(changed) or "无")]
    for name, reason in failed:
        summary.append("  ✗ 未纳入 %s: %s" % (name, reason))
    if not yes:
        return confirm_or_preview("\n".join(summary), False)
    CATALOG_PATH.write_text(json.dumps(new_catalog, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8")
    print("\n".join(summary))
    print("已写入 %s" % CATALOG_PATH)
    return True


def validate_catalog():
    catalog = load_catalog()
    if not catalog["products"]:
        log("catalog 为空，先执行 --refresh-catalog --yes")
        raise SystemExit(2)
    bad = []
    for p in catalog["products"]:
        ok = verify_code(p["code"])
        log("  %s %s API 验证" % ("✓" if ok else "✗", p["code"]))
        if not ok:
            bad.append("%s: API 无数据" % p["code"])
        for url in p.get("release_notes_urls", []):
            try:
                http_get(url + ".md")
            except FetchError as e:
                bad.append("%s: %s (%s)" % (p["code"], url, e))
    if bad:
        print("失效清单（%d 项）:" % len(bad))
        for b in bad:
            print("  ✗ " + b)
        return 4
    print("catalog 全部 %d 个产品验证通过" % len(catalog["products"]))
    return 0


# ---------------------------------------------------------------- 文档更新索引

def product_doc_seed_alias(entry):
    for url in entry.get("release_notes_urls", []):
        path = urlparse(url).path
        m = re.match(r"^/zh(/.+)$", path)
        if m:
            return m.group(1)
    return None


def fetch_doc_tree(alias):
    body, _ = http_get(HELP_BASE + "/help/json/menupath.json",
                       params={"alias": alias, "website": "cn", "language": "zh", "channel": ""})
    data = json.loads(body)
    if not data.get("success"):
        raise FetchError("menupath.json 返回失败")
    docs = {}

    def walk(node):
        children = node.get("children") or []
        if not children and node.get("nodeType") == 1 and node.get("validDocument"):
            a = node.get("alias")
            if a:
                docs[a] = {"nodeId": node.get("id"), "title": node.get("title"),
                           "url": HELP_BASE + (node.get("url") or "")}
        for c in children:
            walk(c)
    walk(data["data"])
    return docs


def fetch_doc_last_modified(alias):
    body, _ = http_get(HELP_BASE + "/help/json/getDocExtra.json",
                       params={"nodeId": "", "alias": alias, "website": "cn"}, interval=0.25)
    data = json.loads(body)
    doc = ((data.get("data") or {}).get("document")) or {}
    return doc.get("lastModifiedTime")


def build_doc_index(catalog, codes, refresh, yes):
    index = load_json("doc_index.json", {})
    by_code = {p["code"]: p for p in catalog["products"]}
    todo = [c for c in codes if refresh or c not in index]
    skipped = [c for c in codes if c not in todo]
    if not todo:
        print("所有目标产品索引已存在：%s。重扫请加 --refresh。" % ", ".join(skipped))
        return 0
    trees = {}
    for code in todo:
        entry = by_code.get(code)
        alias = product_doc_seed_alias(entry) if entry else None
        if not alias:
            log("✗ %s 无已知文档 alias（catalog 缺发布记录页），跳过" % code)
            continue
        try:
            trees[code] = fetch_doc_tree(alias)
            log("  %s 文档树 %d 篇" % (code, len(trees[code])))
        except FetchError as e:
            log("✗ %s 文档树获取失败: %s" % (code, e))
    total = sum(len(t) for t in trees.values())
    est_min = total * 0.25 / 60
    summary = ("建索引预览：%d 个产品共 %d 篇文档，限速 0.25s/篇，预计约 %.0f 分钟。\n"
               "仅存元数据（alias/nodeId/title/lastModified），不存文档正文。"
               % (len(trees), total, est_min))
    if not confirm_or_preview(summary, yes):
        return 0
    failures = 0
    for code, docs in trees.items():
        done, failed = {}, 0
        for i, (alias, meta) in enumerate(docs.items(), 1):
            try:
                lm = fetch_doc_last_modified(alias)
                if lm:
                    done[alias] = {**meta, "lastModified": lm}
            except FetchError:
                failed += 1
            if i % 100 == 0:
                log("  %s 进度 %d/%d（失败 %d）" % (code, i, len(docs), failed))
        index[code] = {"built_at": now_iso(), "docs": done, "failed": failed}
        save_json("doc_index.json", index)   # 按产品落盘，中断后可续建
        failures += failed
        log("✓ %s 完成：%d 篇（失败跳过 %d）" % (code, len(done), failed))
    print("索引构建完成：%s。失败 %d 篇已跳过。" % (", ".join(trees), failures))
    return 4 if failures else 0


def docs_updated(catalog, codes, months, days, fmt):
    window_days = days if days else (months or 3) * 30
    cutoff_ms = int((datetime.now(CST) - timedelta(days=window_days)).timestamp() * 1000)
    cutoff_iso = datetime.fromtimestamp(cutoff_ms / 1000, CST).strftime("%Y-%m-%d")
    index = load_json("doc_index.json", {})
    by_code = {p["code"]: p for p in catalog["products"]}
    groups, missing, stale = {}, [], []
    for code in codes:
        rec = index.get(code)
        name = by_code.get(code, {}).get("name", code)
        if not rec:
            missing.append(code)
            continue
        built_ts = int(datetime.fromisoformat(rec["built_at"]).timestamp() * 1000)
        if built_ts < cutoff_ms:
            stale.append("%s（索引构建于 %s，早于查询窗口起点 %s）" % (code, rec["built_at"], cutoff_iso))
        hits = sorted(
            [{"title": d["title"], "url": strip_md_suffix(d["url"]),
              "lastModified": d["lastModified"],
              "updated": datetime.fromtimestamp(d["lastModified"] / 1000, CST).strftime("%Y-%m-%d")}
             for d in rec["docs"].values() if d.get("lastModified", 0) >= cutoff_ms],
            key=lambda x: -x["lastModified"])
        groups[code] = {"name": name, "built_at": rec["built_at"], "docs": hits}
    if not groups:
        print("目标产品均未建立文档更新索引：%s。\n"
              "请先执行 --build-doc-index --product %s --yes（首次建索引需全量扫描，"
              "网络类约 15-25 分钟）。未建索引不代表没有更新。" % (", ".join(missing), " ".join(missing)))
        return 0
    if fmt == "json":
        print(json.dumps({"window_days": window_days, "cutoff": cutoff_iso,
                          "groups": groups, "missing_index": missing, "stale_index": stale},
                         ensure_ascii=False, indent=2))
        return 0
    print("# 阿里云文档更新清单 · 近 %d 天（%s 起）" % (window_days, cutoff_iso))
    for code, g in groups.items():
        print("\n## %s（%d 篇，索引构建于 %s）" % (g["name"], len(g["docs"]), g["built_at"]))
        for d in g["docs"]:
            print("- %s（%s）\n  %s" % (d["title"], d["updated"], d["url"]))
        if not g["docs"]:
            print("- 窗口内无更新记录（以索引构建时间为准）")
    if stale:
        print("\n⚠ 索引可能过期，建议 --build-doc-index --refresh 局部刷新：%s" % "; ".join(stale))
    if missing:
        print("\n⚠ 以下产品未建索引，结果未覆盖（不是没有更新）：%s" % ", ".join(missing))
    return 0


# ---------------------------------------------------------------- digest 输出

def render_digest_markdown(features, window, subs_names, sources, enrich_results, docs_only):
    attention = [f for f in features if f["attentionFlags"]]
    lines = ["# 阿里云发布雷达 · %s ~ %s" % (window[0], window[1]),
             "订阅：%s ｜ 新动态 %d 条（⚠ 需关注 %d 条）"
             % (" / ".join(subs_names) or "临时查询", len(features), len(attention)),
             "抓取时间：%s ｜ 数据来源：云产品动态公开 API（非官方开放 API）" % now_iso()]
    if not features:
        lines.append("\n无新动态。")
    if attention:
        lines.append("\n## ⚠ 需关注")
        for f in attention:
            lines.append("- [%s][%s] %s（%s）⚠ %s"
                         % (f["productName"], f["typeName"], f["title"],
                            f["releaseTimeRaw"], " ".join(f["attentionFlags"])))
            lines.append("  %s ｜ 详情: %s" % (f["summary"], f["detailUrl"]))
    by_product = {}
    for f in features:
        by_product.setdefault(f["productCode"], []).append(f)
    order = {c: i for i, c in enumerate(dict.fromkeys(f["productCode"] for f in features))}
    for code in sorted(by_product, key=lambda c: order.get(c, 99)):
        items = by_product[code]
        lines.append("\n## %s（%d 条）" % (items[0]["productName"], len(items)))
        by_type = {}
        for f in items:
            by_type.setdefault(f["typeName"], []).append(f)
        for tname, titems in by_type.items():
            lines.append("### %s" % tname)
            for f in sorted(titems, key=lambda x: -x["releaseTimestamp"]):
                region = "，%s" % f["regions"] if f["regions"] else ""
                lines.append("- %s（%s%s）" % (f["title"], f["releaseTimeRaw"], region))
                doc = " ｜ 相关文档: %s" % " ".join(f["docLinks"]) if f["docLinks"] else ""
                lines.append("  %s%s ｜ 详情: %s" % (f["summary"], doc, f["detailUrl"]))
    lines.append("\n## 数据来源与缺口")
    for s in sources:
        lines.append("- " + s)
    for code, r in enrich_results.items():
        if r["status"] == "ok":
            extra = "，帮助页独有 %d 条" % len(r["docs_only"]) if r["docs_only"] else ""
            lines.append("- help 发布记录 enrich[%s] ✓（%d 页，对齐 %d 条%s）"
                         % (code, r["pages"], r["matched"], extra))
        else:
            lines.append("- help 发布记录 enrich[%s] 跳过：%s" % (code, r.get("reason", "未知")))
    for code, entries in docs_only.items():
        if entries:
            lines.append("\n### 帮助页有但动态 API 未覆盖[%s]（前 10 条）" % code)
            for e in entries[:10]:
                lines.append("- %s（%s）%s" % (e["title"], e["dateRaw"] or "日期未知",
                                              " ".join(strip_md_suffix(l) for l in e["links"][:2])))
    return "\n".join(lines)


def mask_url(url):
    """日志/输出中脱敏 webhook 凭证。"""
    return re.sub(r"(access_token=|token=)[^&\s]+", r"\1***", url)


def send_webhook(url, markdown_text, digest_json):
    if "dingtalk" in urlparse(url).netloc or "oapi.dingtalk.com" in url:
        payload = {"msgtype": "markdown",
                   "markdown": {"title": "阿里云发布雷达", "text": markdown_text}}
    else:
        payload = digest_json
    body = http_post_json(url, payload)
    try:
        resp = json.loads(body)
    except (ValueError, TypeError):
        resp = {}
    if isinstance(resp, dict) and resp.get("errcode") not in (None, 0):
        raise FetchError("webhook 返回错误 errcode=%s errmsg=%s"
                         % (resp.get("errcode"), resp.get("errmsg")))
    log("webhook 已发送: %s" % mask_url(url))


# ---------------------------------------------------------------- 订阅管理

def cmd_modify_subs(catalog, args, mode):
    subs = load_subscriptions()
    current = list(subs.get("products") or [])
    names = split_names(args.add or args.remove or args.set_products)
    codes = resolve_names(catalog, names)
    if mode == "add":
        new = list(dict.fromkeys(current + codes))
    elif mode == "remove":
        new = [c for c in current if c not in codes]
    else:
        new = codes
    if new == current:
        print("订阅无变化：%s" % (", ".join(current) or "空"))
        return 0
    msg = "订阅变更预览：%s → %s" % (", ".join(current) or "空", ", ".join(new) or "空")
    if not confirm_or_preview(msg, args.yes):
        return 0
    save_json("subscriptions.json", {"products": new, "updated_at": now_iso()})
    print(msg.replace("预览", "已保存"))
    return 0


# ---------------------------------------------------------------- check 主流程

def parse_types(values):
    codes = []
    for v in split_names(values):
        key = v.strip()
        if key.upper() in FEATURE_TYPES:
            codes.append(key.upper())
        elif key in TYPE_NAME_TO_CODE:
            codes.append(TYPE_NAME_TO_CODE[key])
        else:
            log("错误: 非法动态类型 %r。合法值: %s"
                % (key, ", ".join("%s(%s)" % (k, v) for k, v in FEATURE_TYPES.items())))
            raise SystemExit(2)
    return codes


def cmd_check(catalog, args):
    types = parse_types(args.type)
    subs = load_subscriptions()
    state = load_state()
    override = split_names(args.product)
    if override:
        codes = resolve_names(catalog, override)
    elif args.query and not subs.get("products"):
        codes = [None]          # 全局关键词搜索
    else:
        codes = list(subs.get("products") or [])
    if not codes:
        print("watchlist 为空。请先选择要跟踪的产品：\n"
              "  python3 scripts/release_radar.py --list-catalog\n"
              "  python3 scripts/release_radar.py --add ecs sls --yes\n"
              "也可用 --product ecs 临时查询，或 --query 关键词 跨产品搜索。")
        return 0
    days = args.days or DEFAULT_DAYS
    default_lower = int((datetime.now(CST) - timedelta(days=days)).timestamp() * 1000)
    features, errors, sources = [], [], []
    enrich_results, docs_only = {}, {}
    by_code = {p["code"]: p for p in catalog["products"]}
    new_state_seen = {}
    for code in codes:
        if args.since_last_check and code:
            lower = state["watermarks"].get(code, default_lower)
        else:
            lower = default_lower
        label = code or "全局搜索"
        try:
            got = fetch_product_window(code, lower, types=types, query=args.query)
        except FetchError as e:
            errors.append((label, str(e)))
            sources.append("yunzhi API[%s] ✗ %s" % (label, e))
            log("✗ %s 抓取失败: %s" % (label, e))
            continue
        if code:
            new_state_seen[code] = got
        seen = set(state["seen_ids"].get(code, [])) if args.since_last_check else set()
        fresh = [f for f in got if f["featureId"] not in seen]
        features.extend(fresh)
        sources.append("yunzhi API[%s] ✓（窗口内 %d 条，新增 %d 条）" % (label, len(got), len(fresh)))
        if args.enrich_docs and code and code in by_code:
            r = enrich_product(by_code[code], fresh)
            enrich_results[code] = r
            if r["docs_only"]:
                docs_only[code] = r["docs_only"]
    ok_count = len(codes) - len(errors)
    if ok_count == 0:
        print("全部产品抓取失败，请检查网络或数据源可用性：")
        for label, err in errors:
            print("  ✗ %s: %s" % (label, err))
        return 3
    # 去重排序：需关注置顶 → 产品 → 类型 → 时间倒序
    features.sort(key=lambda f: (not f["attentionFlags"], -f["releaseTimestamp"]))
    end_iso = datetime.now(CST).strftime("%Y-%m-%d")
    start_iso = datetime.fromtimestamp(
        min([f["releaseTimestamp"] for f in features] or [default_lower]) / 1000, CST
    ).strftime("%Y-%m-%d")
    subs_names = [by_code.get(c, {}).get("name", c or "全局") for c in codes]
    md = render_digest_markdown(features, (start_iso, end_iso), subs_names,
                                sources, enrich_results, docs_only)
    digest_json = {
        "window": {"start": start_iso, "end": end_iso}, "generated_at": now_iso(),
        "products": subs_names, "count": len(features),
        "attention_count": sum(1 for f in features if f["attentionFlags"]),
        "features": features, "sources": sources,
        "enrich": enrich_results,
        "errors": [{"product": c, "error": e} for c, e in errors],
    }
    webhook_status = None
    if args.notify_webhook:
        try:
            send_webhook(args.notify_webhook, md, digest_json)
            webhook_status = "推送成功: %s" % mask_url(args.notify_webhook)
        except (FetchError, OSError, HTTPError, URLError) as e:
            webhook_status = "推送失败: %s" % e
            log("webhook 发送失败: %s" % e)
    if args.format == "json":
        if webhook_status:
            digest_json["webhook"] = webhook_status
        print(json.dumps(digest_json, ensure_ascii=False, indent=2))
    else:
        print(md)
        if webhook_status:
            print("\n## webhook 推送\n%s" % webhook_status)
    if not args.dry_run:
        for code, got in new_state_seen.items():
            if got:
                state["watermarks"][code] = max(
                    state["watermarks"].get(code, 0),
                    max(f["releaseTimestamp"] for f in got))
                ids = state["seen_ids"].get(code, [])
                ids.extend(f["featureId"] for f in got if f["featureId"] not in ids)
                state["seen_ids"][code] = ids[-SEEN_IDS_CAP:]
        state["last_check"] = now_iso()
        save_json("state.json", state)
    return 4 if errors else 0


# ---------------------------------------------------------------- selftest

def selftest():
    required = ["featureId", "featureTitle", "featureSummary", "featureTypeCode",
                "releaseTime", "releaseTimestamp", "productCode", "productName"]
    problems = []
    try:
        data = api_list_features(codes=["ecs"], page=1, page_size=2)
        content = data.get("content") or []
        if not content:
            problems.append("listSeoFeatures 返回空 content")
        for key in required:
            if content and key not in content[0]:
                problems.append("记录缺少字段: %s" % key)
    except FetchError as e:
        problems.append("listSeoFeatures 请求失败: %s" % e)
    try:
        body, _ = http_get(YUNZHI_API + "/listFeatureTypes",
                           params={"channelCode": "GUANWANG_PC_356EA7ACAD"},
                           headers={"Referer": NEWS_REFERER})
        codes = {t["featureTypeCode"] for t in json.loads(body).get("data") or []}
        missing = set(FEATURE_TYPES) - codes
        if missing:
            problems.append("类型枚举缺少: %s" % ", ".join(sorted(missing)))
    except FetchError as e:
        problems.append("listFeatureTypes 请求失败: %s" % e)
    if problems:
        print("SELFTEST FAIL:")
        for p in problems:
            print("  ✗ " + p)
        return 3
    print("SELFTEST PASS: API 契约字段齐全，类型枚举一致。")
    return 0


# ---------------------------------------------------------------- main

def build_parser():
    p = argparse.ArgumentParser(
        prog="release_radar.py",
        description="阿里云发布雷达：产品发布动态跟踪 + 帮助文档更新发现（只读公开数据）")
    p.add_argument("--list-catalog", action="store_true", help="按类别打印产品目录")
    p.add_argument("--category", help="类别过滤（如 网络与CDN）")
    p.add_argument("--list-subscriptions", action="store_true", help="打印当前订阅")
    p.add_argument("--add", nargs="+", metavar="NAME", help="添加订阅（code/别名/bundle）")
    p.add_argument("--remove", nargs="+", metavar="NAME", help="移除订阅")
    p.add_argument("--set-products", nargs="+", metavar="NAME", help="重设订阅列表")
    p.add_argument("--yes", action="store_true", help="跳过变更预览确认（用户已确认后使用）")
    p.add_argument("--check", action="store_true", help="拉取发布动态 digest")
    p.add_argument("--days", type=int, help="时间窗天数（默认 14）")
    p.add_argument("--since-last-check", action="store_true", help="自上次检查以来（增量）")
    p.add_argument("--type", nargs="+", metavar="TYPE", help="类型过滤，code 或中文名，逗号分隔")
    p.add_argument("--query", help="跨产品关键词搜索（服务端）")
    p.add_argument("--product", nargs="+", metavar="CODE", help="临时覆盖 watchlist，不改订阅")
    p.add_argument("--enrich-docs", action="store_true", help="抓帮助页发布记录补充文档链接")
    p.add_argument("--format", choices=["markdown", "json"], default="markdown")
    p.add_argument("--dry-run", action="store_true", help="不写增量 state")
    p.add_argument("--notify-webhook", metavar="URL", help="POST digest 到 webhook（需用户确认）")
    p.add_argument("--validate-catalog", action="store_true", help="验证 catalog 全部 code 与链接")
    p.add_argument("--refresh-catalog", action="store_true", help="llms.txt 驱动刷新 catalog")
    p.add_argument("--build-doc-index", action="store_true", help="构建文档更新时间索引")
    p.add_argument("--refresh", action="store_true", help="重扫已有产品索引")
    p.add_argument("--docs-updated", action="store_true", help="查询窗口内更新过的文档")
    p.add_argument("--months", type=int, help="文档更新查询窗口（月，默认 3）")
    p.add_argument("--selftest", action="store_true", help="API 契约回归自检")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    catalog = load_catalog()
    if args.selftest:
        return selftest()
    if args.list_catalog:
        products = catalog["products"]
        if args.category:
            cats = resolve_categories(catalog, args.category)
            products = [p for p in products if p["category"] in cats]
        by_cat = {}
        for p in products:
            by_cat.setdefault(p["category"], []).append(p)
        for cat, items in by_cat.items():
            print("## %s" % cat)
            for p in items:
                print("  %-16s %s（别名: %s）" % (p["code"], p["name"], ", ".join(p.get("aliases", []))))
        if catalog.get("bundles") and not args.category:
            print("## Bundles")
            for b in catalog["bundles"]:
                print("  %-16s %s: %s" % (b["name"], b["label"], ", ".join(b["codes"])))
        return 0
    if args.list_subscriptions:
        subs = load_subscriptions()
        if not subs.get("products"):
            print("watchlist 为空。用 --add <code|别名|bundle> 添加订阅，"
                  "或 --set-products 重设。可用产品见 --list-catalog。")
            return 0
        by_code = {p["code"]: p for p in catalog["products"]}
        print("当前订阅（更新于 %s）:" % subs.get("updated_at"))
        for c in subs["products"]:
            print("  %s  %s" % (c, by_code.get(c, {}).get("name", "")))
        return 0
    if args.add or args.remove or args.set_products:
        mode = "add" if args.add else ("remove" if args.remove else "set")
        return cmd_modify_subs(catalog, args, mode)
    if args.refresh_catalog:
        return 0 if refresh_catalog(args.yes) else 0
    if args.validate_catalog:
        return validate_catalog()
    if args.build_doc_index:
        codes = resolve_target_codes(catalog, args)
        if not codes:
            log("错误: --build-doc-index 需要 --product 或 --category")
            raise SystemExit(2)
        return build_doc_index(catalog, codes, args.refresh, args.yes)
    if args.docs_updated:
        codes = resolve_target_codes(catalog, args)
        if not codes:
            log("错误: --docs-updated 需要 --product 或 --category")
            raise SystemExit(2)
        return docs_updated(catalog, codes, args.months, args.days, args.format)
    if args.check:
        return cmd_check(catalog, args)
    build_parser().print_help()
    return 2


def resolve_categories(catalog, term):
    """类别解析：先精确匹配官方类别名，再子串匹配（如 网络 → 网络与CDN）。
    精确命中时不扩散到含该子串的其它类别（如 计算 不含 大数据计算）。"""
    all_cats = sorted({p["category"] for p in catalog["products"]})
    if term in all_cats:
        return [term]
    hits = [c for c in all_cats if term in c]
    if not hits:
        log("错误: 未知类别 %s。可选: %s" % (term, ", ".join(all_cats)))
        raise SystemExit(2)
    return hits


def resolve_target_codes(catalog, args):
    if args.product:
        return resolve_names(catalog, split_names(args.product))
    if args.category:
        cats = resolve_categories(catalog, args.category)
        return [p["code"] for p in catalog["products"] if p["category"] in cats]
    return []


if __name__ == "__main__":
    sys.exit(main())