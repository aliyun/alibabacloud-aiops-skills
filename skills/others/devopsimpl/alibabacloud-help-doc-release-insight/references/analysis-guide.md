# Impact Analysis Guide for Release Announcements

> The script only emits structured facts plus keyword flags; it **draws no conclusions**.
> The Agent performs impact analysis following this guide. Read it after `--check`, then
> analyze flagged items against the user's business context and recommend actions instead
> of merely forwarding the list.

## Table of contents

- [1. Type semantics](#1-type-semantics)
- [2. Keyword flags: rules and interpretation](#2-keyword-flags-rules-and-interpretation)
- [3. Impact analysis workflow](#3-impact-analysis-workflow)
- [4. Reading and presenting the digest](#4-reading-and-presenting-the-digest)
- [5. Honesty requirements for document-update queries](#5-honesty-requirements-for-document-update-queries)

## 1. Type semantics

| typeCode | Meaning | Typical significance for the user |
|---|---|---|
| `NEW_FEATURE_SPEC` | New feature / specification | New capability available; assess fit with the user's architecture and pain points |
| `EXPERIENCE` | Experience optimization | Enhancement of existing capability; watch for accompanying default-behavior changes |
| `NEW_PRODUCT` | New product | New adoption option; check preview/GA status and region coverage |
| `NEW_REGION_AZONE` | New region / availability zone | DR and proximity deployment opportunity; cross-check the user's business regions |
| `PRODUCT_NAME_UPDATE` | Product rename | May affect console entry points, doc paths, SDK/billing references |
| `PRICE_CHANGE` | Price adjustment | Cost impact; distinguish price cuts (opportunity) from billing-rule changes (risk) |
| `OTHERS` | Others | Read case by case; may contain important notices |

The CLI `--type` filter accepts these codes or their Chinese display names (the mapping
lives in `FEATURE_TYPES` inside `scripts/release_radar.py`).

## 2. Keyword flags: rules and interpretation

The script matches keywords against title + summary and produces `attentionFlags`
(leads only; require Agent/human review). The exact Chinese keyword literals are defined
in `attention_flags()` inside `scripts/release_radar.py`; semantically:

| Flag | Keyword semantics | Interpretation direction |
|---|---|---|
| `DEPRECATION_RISK` | going offline, discontinued sales, end of support | Is the user relying on this capability? How long is the migration window? What is the replacement? |
| `BREAKING_RISK` | incompatibility, forced upgrade, default-value change, quota adjustment | Does it affect existing configurations, automation scripts or API calls? Is proactive change required? |
| `PRICING` | billing change | Does the billing basis change? Are upgrades/downgrades/renewals affected? |
| `PREVIEW` | public beta, invite-only beta, canary rollout | Not fully GA yet; be cautious about production adoption; mind region/eligibility limits |

Caveats:

- No keyword hit does not mean no risk: mild wording such as "adjustment" or "upgrade"
  can hide a breaking change. Skim unflagged items too.
- A hit does not guarantee risk: e.g. retiring an old console may not affect OpenAPI
  users. Conclusions must be based on the detail body.
- The region column is free text (all / partial / canary notes); judge the impact scope
  from the detail page and linked documents, not from that column alone.

## 3. Impact analysis workflow

For each flagged item:

1. **Fetch details**: open `detailUrl` (the release detail page), or add context via the
   official three-step navigation: root llms.txt (`https://help.aliyun.com/zh/llms.txt`)
   -> product llms.txt -> relevant document fetched with a `.md` suffix. Fetch document
   bodies on demand; never bulk-prefetch.
2. **Map to the user's business**: use known context (product portfolio, regions,
   architecture, automation) to judge exposure. When information is insufficient, list
   explicit "questions to confirm with the user" instead of guessing.
3. **Give conclusions and recommended actions**, tiered by urgency:
   - Immediate action required (e.g. forced upgrade with a deadline) -> state the
     deadline and concrete steps;
   - Assessment required (e.g. billing change) -> provide an evaluation path and
     relevant documents;
   - Awareness only (e.g. a new beta capability) -> one sentence on value and limits.
4. **Cite sources and fetch time**: attach source links to every fact. If an API failed,
   state the gap honestly; never fabricate announcements.

## 4. Reading and presenting the digest

- Ordering: flagged items first -> product (watchlist order) -> type -> reverse time.
- Present an **executive summary** first (how many flagged items, which products, the
  most urgent one), then the grouped details.
- Keep the "data sources and gaps" section: success/failure status of the yunzhi API and
  help-center enrichment, plus `docs_only` items (present on help pages but not covered
  by the release API). Coverage mismatch between the two sources is normal, not an error.
- Preserve original date precision when displaying (`2025-11` must not be rendered as
  `2025-11-30`; the latter is only the normalized value used for filtering).
- Strip the `.md` suffix from all document links shown to users (official convention;
  the HTML page is directly browsable).

## 5. Honesty requirements for document-update queries

When answering "were category X documents updated in recent months":

- Results come from the local document-update index; **always state the index build time**
  (`built_at`).
- If the index is missing or stale (built before the query window starts), guide the user
  to build/refresh it first and explain the cost (a network category spans roughly 10-15
  products and 3000-5000 documents; first build takes about 15-25 minutes). Never present
  "not covered by the index" as "no updates".
- For interesting updated documents, fetch the `.md` body to analyze what changed;
  `lastModifiedTime` only proves "it changed", not "what changed".