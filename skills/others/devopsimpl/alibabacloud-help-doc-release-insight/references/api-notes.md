# Data Source Contracts and Known Pitfalls

> Verified live on 2026-11-30. This file records every external endpoint contract the
> script relies on; use it as the baseline when an endpoint changes. All endpoints are
> public, read-only, authentication-free and cookie-free. The yunzhi API is a non-official
> page API (no SLA); the help.aliyun.com llms.txt index and `.md` direct rendering are
> officially published AI-agent document interfaces and are more stable.

## Table of contents

- [1. Product release API (primary source)](#1-product-release-api-primary-source)
- [2. Help-center release-notes pages (enrichment path)](#2-help-center-release-notes-pages-enrichment-path)
- [3. Official two-level llms.txt index (catalog source)](#3-official-two-level-llmstxt-index-catalog-source)
- [4. Document tree and per-document update time (doc-update index)](#4-document-tree-and-per-document-update-time-doc-update-index)
- [5. Rejected shortcuts and rate-limit conventions](#5-rejected-shortcuts-and-rate-limit-conventions)

## 1. Product release API (primary source)

Page entry `https://www.aliyun.com/product/new` (301 -> `/product/news`). The list
component calls directly:

```
GET https://yunzhi.aliyun.com/api/feature/listSeoFeatures
    ?pageNum=1&pageSize=100
    [&productCodes=ecs&productCodes=slb]     # product filter, repeatable multi-value
    [&featureTypes=NEW_FEATURE_SPEC&...]     # type filter, repeatable multi-value
    [&query=KEYWORD]                         # cross-product title/content search
Header: Referer: https://www.aliyun.com/product/news   # optional (200 without it), safer with it
```

Response: `{success, code, message, data: {totalElements, pageNum, pageSize, totalPages, content: [...]}}`

Key fields per record:

| Field | Notes |
|---|---|
| `featureId` | Unique ID, incremental dedup key; detail page `https://www.aliyun.com/product/news/{featureId}` |
| `featureTitle` / `featureSummary` | Title / summary |
| `featureTypeCode` / `featureTypeName` | Type enum, see below |
| `releaseTime` / `releaseTimestamp` | Date string (`YYYY-MM-DD`, occasionally month-only) / millisecond timestamp |
| `productCode` / `productName` | Product code (may differ from the help slug) / display name |
| `impactRegions` | Affected regions, may be null |
| `featureProperties` | Property array `[{key, name, value}]` with feature details |
| `releaseStation` | China site / international site (v1 uses China-site data only) |

Type enum endpoint:

```
GET https://yunzhi.aliyun.com/api/feature/listFeatureTypes?channelCode=GUANWANG_PC_356EA7ACAD
-> NEW_FEATURE_SPEC | EXPERIENCE | NEW_PRODUCT | NEW_REGION_AZONE
   | PRODUCT_NAME_UPDATE | PRICE_CHANGE | OTHERS
```

Known pitfalls:

- **No server-side time filtering** (startTime/endTime are ignored) -> filter client-side
  on `releaseTimestamp`.
- Sorted by `releaseTime` descending but **not guaranteed strictly monotonic** -> the
  script validates in-page monotonicity and falls back to a full page scan when
  out-of-order (cap 120 pages).
- Roughly 11k records in total; `pageSize=100` is honored.
- The endpoint may be redesigned or gated -> fail loudly and fall back to the official
  llms.txt -> release-notes `.md` path (section 3).

## 2. Help-center release-notes pages (enrichment path)

Two login-free fetch methods (verified isomorphic for ECS and SLS):

1. **`.md` direct rendering (preferred)**: append `.md` to any help.aliyun.com document
   URL to get `text/markdown`, e.g. `https://help.aliyun.com/zh/ecs/release-notes.md`
   (aliases are rewritten automatically). Tables are embedded as HTML `<table>`.
2. **SSR JSON (fallback)**: the page HTML embeds `window.__ICE_PAGE_PROPS__`; the path
   `docDetailData.storeData.data` contains `content` (full document HTML) and
   `lastModifiedTime` (milliseconds, page-level change detection).

Table structure differences (the parser handles both; do not break them when editing):

- ECS uses 5 columns: feature name | summary | **release date** | regions | related docs.
- SLS uses 4 columns: feature name | description | supported regions | related docs,
  **no date column**.
- **Year/month context lives in different places**: ECS uses a bold year heading plus
  plain-text month lines; SLS uses month headings directly. Both are Chinese-formatted
  year/month strings; see `tests/fixtures/` for real samples.
- Mixed date precision: day (`2026-10-08`) and month (`2025-11`). Normalization rule:
  month precision maps to the month's last day for filtering; display keeps the original
  precision.
- The region column is free text (all / partial / explicit lists / canary notes); do not
  treat it as a structured enum.
- Some rows carry `props="china"` conditional-content markers.
- A product may have multiple release-notes pages (main record / public images /
  components); `release_notes_urls` in the catalog is a list.

## 3. Official two-level llms.txt index (catalog source)

Official announcement: "Alibaba Cloud official technical documentation fully supports
llms.txt" (developer.aliyun.com/article/1743642).

- Root index `https://help.aliyun.com/zh/llms.txt`: lists 300+ products grouped by
  category; each entry points to a product-level llms.txt.
- Product index, e.g. `https://help.aliyun.com/zh/ecs/llms.txt`: `.md` links for every
  document page plus one-line descriptions.
- Product indexes usually contain an official "announcements" section listing
  release-notes page URLs directly; some products lack that section, so the script also
  scans the whole index for release-links as a fallback.
- Official convention: stripping `.md` from a link yields the HTML page. **Always strip
  `.md` for links shown to users**; only script fetches append `.md`.
- The root index also lists 6 international-site language entries
  (alibabacloud.com/help) — a ready path for a future international-site extension.
- Help path slugs and yunzhi `productCode` values may differ. Verified mappings include:
  ALB/NLB/CLB -> `slb`, CEN -> `cbn`, PAI -> `learn`, Model Studio -> `sfm`,
  Redis/Tair -> `kvstore`, RDS -> `mysql`/`postgresql`, ACK -> `csk`, EMR -> `emapreduce`,
  DataWorks -> `dide`, Flink -> `sc`, Anti-DDoS -> `ddos`, Cloud Firewall -> `cfw`,
  AnalyticDB -> `ads`, Hologres -> `hologram`, MaxCompute -> `odps`.
  Catalog generation verifies each candidate with `productCodes=<code>` and
  `totalElements>0`, trying candidates in order.

## 4. Document tree and per-document update time (doc-update index)

There is no official "recently updated documents" feed. The self-built index = document
tree (1 request per product) + per-document update time (~300B per document):

| Endpoint | Purpose | Notes |
|---|---|---|
| `GET help.aliyun.com/help/json/menupath.json?alias=ANY_DOC_ALIAS&website=cn&language=zh&channel=` | Full product document tree | Nodes carry `title/url/alias/id/nodeType/validDocument`; **no timestamps on nodes**; leaves are `nodeType==1 && validDocument` |
| `GET help.aliyun.com/help/json/getDocExtra.json?nodeId=&alias=DOC_ALIAS&website=cn` | Per-document `lastModifiedTime` (ms) | Path `data.document.lastModifiedTime`; response ~300B |
| `GET help.aliyun.com/help/json/mainMenu.json?website=cn&language=zh&channel=` | Site-wide product menu | Product-level timestamps appear to reflect menu maintenance, **unreliable; not used as a content-update signal** |

Index strategy: store metadata only, never bodies; refresh per product; a refresh has no
cheap incremental signal and requires a rescan; query results must state the index build
time; "not covered by the index" is not "no updates".

## 5. Rejected shortcuts and rate-limit conventions

Rejected (do not retry): HTTP response headers carry no Last-Modified/ETag;
`help.aliyun.com/sitemap.xml` returns 404; `.md` bodies contain no timestamps; the
document tree has no batch timestamps; site search is a console-domain POST aggregation
API and is not relied upon.

Rate-limit conventions (built into the script; do not lower them):

- Normal request interval >= 0.5s; per-document index scan >= 0.25s.
- 429/5xx/timeout -> exponential backoff 1s/2s/4s, at most 3 retries; persistent failures
  are isolated per product and never abort other products.
- Serial requests + a regular browser UA + Referer; no concurrent crawling.