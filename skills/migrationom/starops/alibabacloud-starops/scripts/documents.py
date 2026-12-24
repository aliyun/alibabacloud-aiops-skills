"""Public knowledge/practice fetching: allowlisted sites, cache, source time."""
import hashlib
import http.client
import math
from html.parser import HTMLParser
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from .common import output, state
from .common.inputs import no_value_flag, reject_flag_values

DEFAULT_URLS = {
    "knowledge": "https://help.aliyun.com/zh/starops/llms.txt",
    "practices": "https://sls.aliyun.com/doc/starops/starops.html",
}
ALLOWED_HOSTS = {"help.aliyun.com": "/", "sls.aliyun.com": "/doc/"}
CACHE_TTL_SECONDS = 3600
MAX_BYTES = 2 * 1024 * 1024
# JSON escaping and the link list make the cached record larger than the document body.
CACHE_MAX_BYTES = 8 * 1024 * 1024
TIMEOUT_SECONDS = 30


def validate_url(url):
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https":
        raise ValueError("only https public document URLs are accepted")
    if parts.username or parts.password or output.is_credential_url(url):
        raise ValueError("URLs with embedded credentials are rejected")
    host = parts.hostname or ""
    if host not in ALLOWED_HOSTS:
        raise ValueError("host is not an approved public document site: " + host)
    if not parts.path.startswith(ALLOWED_HOSTS[host]):
        raise ValueError("path is outside the approved document area: " + parts.path)
    return url


class _RedirectGuard(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def http_get(url):
    """Default opener; returns (bytes, content_type). Injected in tests."""
    validate_url(url)
    opener = urllib.request.build_opener(_RedirectGuard)
    request = urllib.request.Request(url, headers={"User-Agent": "starops-skill-docs/1.0"})
    with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
        body = response.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise ValueError("document exceeds the size limit")
        return body, response.headers.get("Content-Type", "")


class _ArticleParser(HTMLParser):
    SKIP = {"script", "style", "nav", "head", "header", "footer", "aside", "noscript"}
    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}
    CONTENT_CLASSES = {"vp-doc", "content-body", "theme-default-content", "markdown-body", "markdown"}

    def __init__(self, base_url):
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.stack = []
        self.chunks = []
        self.links = []

    def in_article(self):
        return any(selected for _, selected in self.stack) and not any(
            tag in self.SKIP for tag, _ in self.stack)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        selected = (tag in ("article", "main") or bool(
            set(attrs.get("class", "").split()) & self.CONTENT_CLASSES))
        if tag not in self.VOID:
            self.stack.append((tag, selected))
        if tag == "a" and attrs.get("href") and self.in_article():
            self.links.append(urllib.parse.urljoin(self.base_url, attrs["href"]))

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break

    def handle_data(self, data):
        if data.strip() and self.in_article():
            self.chunks.append(data.strip())

    def article(self):
        if not self.chunks:
            raise ValueError("HTML page has no readable article; navigation or an empty shell is not a document")
        return "\n".join(self.chunks)


def extract_content(url, body, content_type):
    text = body.decode("utf-8", "replace")
    looks_html = re.match(r"\s*(?:<!doctype\s+html\b|<(?:html|head|body|article|main)\b)", text, re.I)
    html = "html" in content_type.lower() or bool(looks_html) or url.lower().endswith(".html")
    if html:
        if urllib.parse.urlsplit(url).path.lower().endswith((".md", ".txt")):
            raise ValueError("expected public Markdown/text, but received an HTML shell; verify the document URL")
        parser = _ArticleParser(url)
        parser.feed(text)
        return parser.article(), parser.links
    if not text.strip():
        raise ValueError("document has no readable content")
    return text, []


def _cache_path(cache_dir, url):
    return Path(cache_dir) / (hashlib.sha256(url.encode("utf-8")).hexdigest() + ".json")


def _read_cache(cache_dir, url):
    try:
        # An unusable cache entry is only a miss; the online fetch still runs.
        data = json.loads(state.read_private_text(_cache_path(cache_dir, url), CACHE_MAX_BYTES))
    except (OSError, ValueError, RecursionError):
        return None
    if (not isinstance(data, dict) or data.get("url") != url or data.get("content_version") != 1
            or not isinstance(data.get("fetched_at"), str)
            or type(data.get("fetched_at_epoch")) not in (int, float)
            or not isinstance(data.get("content"), str) or not data["content"].strip()):
        return None
    try:
        if not math.isfinite(data["fetched_at_epoch"]):
            return None
    except OverflowError:
        return None
    return data


def _iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch_document(url, cache_dir=None, refresh=False, opener=None, allow_stale=False):
    validate_url(url)
    opener = opener or http_get
    cache_dir = Path(cache_dir) if cache_dir is not None else state.documents_dir()
    cached = _read_cache(cache_dir, url)
    now = time.time()
    if cached and not refresh and now - cached["fetched_at_epoch"] < CACHE_TTL_SECONDS:
        return {"status": "ok", "url": url, "fetched_at": cached["fetched_at"],
                "content": cached["content"], "links": cached.get("links", []), "cache": "hit",
                "content_type": cached.get("content_type", "")}
    try:
        body, content_type = opener(url)
        if len(body) > MAX_BYTES:
            raise ValueError("document exceeds the size limit")
        content, links = extract_content(url, body, content_type)
    except (urllib.error.URLError, OSError, http.client.HTTPException, ValueError) as error:
        reason = output.redact_text(str(error))[:300]
        document_error = isinstance(error, ValueError)
        if cached and allow_stale and not document_error:
            return {"status": "ok", "url": url, "fetched_at": cached["fetched_at"],
                    "content": cached["content"], "links": cached.get("links", []),
                    "cache": "stale", "note": "Network failed; this is cached content that may be outdated.",
                    "network_error": reason}
        result = {"status": "failed", "url": url,
                  "error": {"kind": "document_content" if document_error else "network", "message": reason,
                            "suggestion": ("Verify the URL against the official index; no readable document was returned."
                                           if document_error else "Retry later, or use cached content with --allow-stale and state its age.")}}
        if cached:
            result["cache_available"] = True
            result["cached_fetched_at"] = cached["fetched_at"]
        return result
    record = {"content_version": 1, "content_type": content_type, "url": url, "fetched_at_epoch": now, "fetched_at": _iso(now),
              "content": content, "links": links}
    cache_state = "miss"
    try:
        state.write_private_text(_cache_path(cache_dir, url), json.dumps(record, ensure_ascii=False))
    except OSError:
        cache_state = "write_failed"
    return {"status": "ok", "url": url, "fetched_at": record["fetched_at"],
            "content": content, "links": links, "cache": cache_state, "content_type": content_type}


def index_view(result, query=None):
    """Render a small directory view; the cache still retains the full source."""
    entries = []
    section = "Other"
    pattern = re.compile(r"^\s*-\s*\[([^\]]+)\]\((https://[^)]+)\)(?::\s*(.*))?")
    for line in result["content"].splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
        match = pattern.match(line)
        if match:
            title, url, description = match.groups()
            entries.append((section, title, url, description or ""))
    if not entries:
        return result
    lines = ["# STAROps Documentation Index"]
    shown = []
    matches = entries
    if query:
        needles = query.casefold().split()
        matches = [entry for entry in entries
                   if any(word in " ".join(entry).casefold() for word in needles)]
        shown = matches[:20]
        lines.append("Query: {}; matched {} pages, showing {}.".format(query, len(matches), len(shown)))
        for section, title, url, description in shown:
            lines.append("- [{}]({}) [{}] {}".format(title, url, section, description[:160]))
        if len(matches) > len(shown):
            lines.append("Results truncated; narrow the query or use --full to view the original index.")
        if not matches:
            lines.append("No matching pages; try another query or use --full to view the original index.")
    else:
        counts = {}
        for section, *_ in entries:
            counts[section] = counts.get(section, 0) + 1
        lines.append("Showing index overview only, {} pages total; full page links and descriptions are not loaded.".format(len(entries)))
        lines.extend("- {}: {} pages".format(section, count) for section, count in counts.items())
        lines.append("Use --query 'KEYWORD' to search matching pages, then --url PAGE_URL to read content; --full returns the original index.")
    return dict(result, content="\n".join(lines), links=[entry[2] for entry in shown],
                index_view=True, total_matches=len(matches), shown=len(shown),
                truncated=len(matches) > len(shown))


HELP_TEXT = """Usage: python3 scripts/starops.py {group} fetch [--url URL] [--query WORDS | --full] [--refresh] [--allow-stale] [--json]
Defaults: knowledge -> https://help.aliyun.com/zh/starops/llms.txt
          practices -> https://sls.aliyun.com/doc/starops/starops.html
Knowledge defaults to an overview; --query shows at most 20 links; --full returns original text.
--query/--full apply only to the knowledge index. No cloud account/check; --profile/--region rejected.
Only public HTTPS pages on help.aliyun.com and sls.aliyun.com/doc/ are allowed.
Cache: ~/.starops/manage/documents; STAROPS_HOME replaces user home.
Cache lifetime: 1 hour; --refresh fetches again.
Network failures report causes and original cache times; --allow-stale permits explicitly stale content.
Output: RESULT_JSON by default, same object with --json. Exit 0 success, 2 failure/input error."""


def dispatch(group, tokens, opener=None):
    options = {"url": DEFAULT_URLS[group]}
    flags = {"refresh": False, "allow_stale": False, "full": False}
    reject_flag_values(tokens, ("--refresh", "--allow-stale", "--json", "--full", "--help", "-h"))
    if tokens and tokens[0] == "fetch":
        tokens = tokens[1:]
    elif tokens and tokens[0] not in ("--help", "-h") and not tokens[0].startswith("--"):
        raise ValueError("unknown {} action: {} (use fetch)".format(group, tokens[0]))
    index = 0
    while index < len(tokens):
        token = tokens[index]
        head, separator, inline = token.partition("=")
        if head in ("--help", "-h"):
            no_value_flag(head, separator)
            print(HELP_TEXT.format(group=group))
            return None, 0
        if head in ("--refresh", "--allow-stale", "--json", "--full"):
            no_value_flag(head, separator)
            flags[head[2:].replace("-", "_")] = True
            index += 1
            continue
        if head not in ("--url", "--query"):
            raise ValueError("unknown {} option: {}".format(group, head))
        if separator:
            value = inline
        else:
            index += 1
            if index == len(tokens):
                raise ValueError("missing value for " + head)
            value = tokens[index]
        options[head[2:]] = value
        index += 1
    query = options.get("query")
    directory = group == "knowledge" and options["url"] == DEFAULT_URLS["knowledge"]
    if ("query" in options or flags["full"]) and not directory:
        raise ValueError("--query/--full apply only to the knowledge directory")
    if "query" in options and not query.strip():
        raise ValueError("--query needs non-empty keywords")
    if query and flags["full"]:
        raise ValueError("--query and --full cannot be combined")
    result = fetch_document(options["url"], refresh=flags["refresh"],
                            opener=opener, allow_stale=flags["allow_stale"])
    if result["status"] == "ok" and directory and not flags["full"]:
        result = index_view(result, query)
    return result, 0 if result["status"] == "ok" else 2