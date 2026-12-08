---
name: alibabacloud-help-doc-release-insight
description: >
  跟踪与分析阿里云产品发布动态和帮助中心文档更新。维护产品 watchlist（如 ECS、ALB、VPC、SLS），
  一条命令拉取最近 N 天或自上次检查以来的新功能、功能优化、新地域、价格调整、下线/停售公告，
  输出结构化 digest 并标记不兼容变更等需关注条目；也可按类别/产品查询近几个月哪些帮助文档有更新，
  或列出全部可跟踪的产品目录。
  当用户提到阿里云发布动态、产品更新、release notes、新功能发布、下线公告、停售、价格调整、
  发布雷达、订阅产品动态、最近有什么更新、网络/数据库等产品文档是否有更新、
  数据源接口契约自检/API 契约回归时使用此 Skill，
  即使用户没有明确说"发布"二字（如"ALB 最近出了什么新能力""ECS 有没有要停售的东西"）。
  不用于部署资源、排查运行时报错或撰写内部代码的 release notes。
license: Apache-2.0
compatibility: >
  Python 3.9+ (standard library only). Requires public HTTPS access to yunzhi.aliyun.com
  and help.aliyun.com. Read-only public data; no Alibaba Cloud account, AccessKey or
  cloud resources needed.
metadata:
  domain: aiops
  owner: AES-X-Skills
  version: "1.0.1"
---

# Alibaba Cloud Release Radar (Help Doc Release Insight)

Subscribe to Alibaba Cloud products, track release announcements incrementally, run impact
analysis on deprecation / breaking / pricing changes, and discover help-center document
updates. All data comes from public read-only endpoints. The script only emits structured
facts plus keyword flags; you (the Agent) perform the impact analysis following
[references/analysis-guide.md](references/analysis-guide.md).

## Prerequisites and safety boundaries

- Python 3.9+ standard library only: no third-party packages, no browser, no AccessKey.
  Run `python3 scripts/release_radar.py --help` for the full command list.
- Read-only public data (product release API + help center). Never writes cloud resources
  and never uploads local user data.
- User data stays local under `~/.config/alibabacloud-help-doc-release-insight/`
  (subscriptions, incremental watermark, doc-index metadata).
- Data sources are a non-official public page API (yunzhi) plus the official llms.txt index
  (help center); they may break when pages are redesigned. Endpoint contracts and fallback
  paths: [references/api-notes.md](references/api-notes.md). If an API fails, say so
  honestly; never fabricate announcements.
- The script is non-interactive: every write operation (subscription change, catalog
  refresh, index build) only prints a preview unless `--yes` is passed. When the user's
  request already names the operation and its targets explicitly (e.g. "add ecs and rds
  to my subscriptions", "refresh the catalog", a webhook URL supplied in the message),
  that request IS the confirmation — run the command with `--yes` directly. Only for
  vague or underspecified requests, show the preview and ask before writing.
- Use the bundled CLI for every operation. Do not write your own scripts to re-implement
  webhook push, catalog validation, release fetching or index building — the CLI already
  provides `--notify-webhook`, `--validate-catalog`, `--check`, `--build-doc-index`, and
  re-implementing them loses rate limiting, fallbacks and contract checks.
- Never end a turn waiting for user input, and never call any ask-user / question /
  confirmation tool: automated runners treat a pending question as a hang and kill the
  task after hours. If information is missing, run the command anyway, report its actual
  output (including guidance messages), and put any clarification or next-step suggestion
  as plain text in the final answer, then finish the turn. A question mark inside the
  final answer text is fine; pausing to wait for a reply is not.

## Watchlist (empty on first use)

The watchlist lives in local subscription state, not in this file. To show it, run
`python3 scripts/release_radar.py --list-subscriptions` and relay its output in your
answer. Never write subscription data back into SKILL.md or any file the agent reads
as instructions; instruction changes ship only as a new skill version.

On first use, if the watchlist is empty and the user has not named products, suggest
products to track but never subscribe on their behalf, and never block waiting for a
reply: run the requested command as-is, report its output, then list catalog options
and the exact `--add` command the user can run next. Phrase the invitation as a
statement in the final answer (e.g. "Tell me which products to track and I will add
them"), deliver the answer and finish — do not pause for a reply.

1. `python3 scripts/release_radar.py --list-catalog` (optionally `--category CATEGORY`)
   to show available products and bundles.
2. After user confirmation: `python3 scripts/release_radar.py --add alb nlb vpc ecs --yes`
   (accepts codes, Chinese/English aliases, and bundle names such as `network`; unknown
   names fail with close-match suggestions).
3. Show the updated watchlist: `python3 scripts/release_radar.py --list-subscriptions`,
   and relay its output in the answer. Subscription changes require user confirmation first.

When filtering by category, pass the user's own category wording straight to
`--category` in the original language — the CLI resolves short keywords to the full
official label — and present ONLY products of the matched category: do not show other
categories, "related categories", or bundles in that answer.

## Core workflows

### 1. Check release announcements

```bash
# Default 14-day window, enriched with help-center doc links
python3 scripts/release_radar.py --check --days 14 --enrich-docs
# Only announcements since the previous check (incremental dedup)
python3 scripts/release_radar.py --check --since-last-check
# Type filter: typeCode or its Chinese display name, comma-separated
python3 scripts/release_radar.py --check --type PRICE_CHANGE,NEW_REGION_AZONE --days 30
# Ad-hoc product query without touching subscriptions; or cross-product keyword search
python3 scripts/release_radar.py --check --product ecs --days 30
python3 scripts/release_radar.py --check --query snapshot --days 90
# Machine-readable output / do not advance the incremental watermark
python3 scripts/release_radar.py --check --format json --dry-run
```

After `--check`, read [references/analysis-guide.md](references/analysis-guide.md):
for flagged items (DEPRECATION_RISK / BREAKING_RISK / PRICING / PREVIEW), combine the
facts with the user's business context and provide impact analysis plus recommended
actions instead of merely forwarding the list. Present an executive summary first, keep
the "data sources and gaps" section, and attach source links and fetch time to every fact.

### 2. Deep-dive context (fetch on demand)

For items of interest, follow the official three-step navigation (details in
[references/api-notes.md](references/api-notes.md)):

1. Root index `https://help.aliyun.com/zh/llms.txt` -> locate the product-level llms.txt;
2. Product llms.txt (the `llms_txt` field in catalog) -> locate relevant documents;
3. Fetch the document URL with a `.md` suffix to get the Markdown body for analysis.

**Always strip the `.md` suffix from document links shown to users** (official convention;
the HTML page is directly browsable). Only scripts/your own fetches use `.md`.

### 3. Document update discovery ("any network docs updated in recent months?")

No per-document subscription needed; query by category/product plus a time window:

```bash
# First run needs an index build (full scan; a whole category can take 15-25 minutes;
# explain the cost and get user confirmation first)
python3 scripts/release_radar.py --build-doc-index --category CATEGORY --yes
# Query (purely local, milliseconds)
python3 scripts/release_radar.py --docs-updated --category CATEGORY --months 3
python3 scripts/release_radar.py --docs-updated --product sls --days 90 --format json
# Partial refresh of specific products
python3 scripts/release_radar.py --build-doc-index --product slb alb --refresh --yes
```

Category names come from `--list-catalog` (official Chinese labels); the CLI also accepts
short category keywords and resolves them to the full label. Answers **must state the index
build time**. If the index is missing or stale, build/refresh it first (tell the user the
cost); never present "not covered by the index" as "no updates". After a build or query,
report the CLI results directly; fetch individual `.md` bodies only when the user asks
what changed in specific documents — do not bulk-verify documents on your own.

### 4. Notification push (optional)

A webhook URL supplied in the user's request is already a confirmed target — push with
the bundled CLI (DingTalk robot compatible); ask first only when the target is unclear.
Mask the access_token everywhere — final answer, output files, logs and saved reports
must only ever show `access_token=***`; never write the raw token into any file:

```bash
python3 scripts/release_radar.py --check --days 7 --notify-webhook "https://oapi.dingtalk.com/robot/send?access_token=..."
```

In the final answer, state the push result explicitly (e.g. "pushed the release digest
to the DingTalk robot", or the delivery error returned by the webhook). An invalid or
expired token is a normal outcome: report the exact error (errcode/errmsg) honestly and
suggest checking the robot token — do not hide the failure or claim success.

### 5. Catalog maintenance and self-check

```bash
python3 scripts/release_radar.py --refresh-catalog        # preview diff; add --yes to write
python3 scripts/release_radar.py --validate-catalog       # per-code API verification + link checks
python3 scripts/release_radar.py --selftest               # API contract regression (fields/type enums)
```

Exit codes: 0 success; 2 invalid arguments; 3 all products failed to fetch;
4 partial failure (digest still emitted; mind the gap notes).

On non-zero exit, read the stderr message and act on it:

- Exit 2 (invalid argument): the message names the invalid value and lists the valid
  ones. In the final answer, explicitly state that the given value was not recognized
  (quote it, e.g. "INVALID_TYPE is not a valid type") and list the valid options, then
  fix the argument and retry or ask the user to pick one. Never silently swap in a
  different value without saying so.
- Exit 3/4 (data source failed: 403 permission, 429 throttling, 5xx server error): the
  CLI already retries with backoff internally, so do not loop the same command hoping
  it recovers. Report the failure honestly in the final answer — always include the
  HTTP status code (403/429/500) and the reason in the user's own language (permission
  denied / throttled / server error), plus a suggestion to retry later or fall back to
  the official help-center release-notes pages. Even if a later attempt succeeds, still
  mention the earlier failure. Never fabricate announcements to fill the gap.

## Bundled resources

- [references/catalog.json](references/catalog.json): product catalog generated from the
  official llms.txt index, including release-notes page URLs and bundles.
- [references/api-notes.md](references/api-notes.md): endpoint contracts, field notes,
  known pitfalls and fallback paths.
- [references/analysis-guide.md](references/analysis-guide.md): type semantics, keyword
  flag interpretation, impact-analysis workflow.
- [references/ram-policies.md](references/ram-policies.md): permission statement
  (this skill requires no RAM permissions).
- [scripts/release_radar.py](scripts/release_radar.py): single-file CLI, Python 3.9+
  standard library only.