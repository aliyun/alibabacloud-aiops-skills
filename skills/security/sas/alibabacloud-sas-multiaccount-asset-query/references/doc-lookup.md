# Official Documentation Dynamic Retrieval Strategy (doc-lookup)

This file defines the dynamic retrieval (fetch) strategy for Security Center multi-account management and asset overview official documentation, for the agent to execute at the following moments: when the embedded documents (SKILL.md and the bundled reference materials) do not cover the user's question, or when the required content belongs to the high-frequency-update category — the official phrasing must be fetched per this strategy first before answering the user.

## When to Trigger Dynamic Retrieval

| Situation | Action |
|------|------|
| Error code not matched in SKILL.md's embedded error matrix (RdCheckNoPermission / FreeVersionNotPermit / NeedBuy, etc.) | Go to the Level 2 API debug page for the specific API, or Level 3 search with the error code |
| User asks about product mechanisms (multi-account management prerequisites, DA/MA roles, edition capabilities, asset overview tab meanings) not covered by embedded documents | Locate via the Level 1 anchor pages |
| Need to cite high-frequency-update facts (edition capability matrices, billing, supported cloud asset types, API parameter definitions) | [MUST] dynamically verify the official page before citing — outputting from memory alone is forbidden |
| Embedded direct link invalid (404 or content mismatch) | Switch to the next-level link per the degradation order |
| API request/response parameter details conflict with the embedded API reference | The embedded API reference records verified runtime behavior; corroborate parameter definitions on the `api.aliyun.com` debug page, and report the discrepancy to the user instead of silently choosing one |

## Three-Level Retrieval Chain (execute in order; degrade only when the previous level fails)

### Level 1: Anchor Directory Pages (first choice)

Fetch the anchor page, parse the sub-document URL list in the page, then locate the target document by title keywords:

```
https://help.aliyun.com/zh/security-center/user-guide/
https://help.aliyun.com/zh/security-center/functions-and-features
```

| Target Content | Title Keywords (select on match) |
|----------|------------------------|
| Multi-account management setup / member management | 多账号、统一账号 (multi-account, unified account) |
| Asset overview tabs / statistics meanings | 资产总览、资产中心 (asset overview, asset center) |
| Edition capabilities / feature availability | 功能特性、版本 (functions and features, edition) |
| Exposure analysis | 暴露、攻击面 (exposure, attack surface) |
| Client installation / ratio | 客户端、安装率 (client, installation ratio) |
| Baseline check / CSPM | 基线、配置检查、CSPM (baseline, configuration check) |

After locating the sub-document URL, fetch that page and extract the phrasing; when answering the user, note the source as the official help documentation.

### Level 2: Single-Page Direct Link Fallback

When Level 1 cannot locate or fetch fails, connect directly per the table below (URLs are the values verified when this skill was authored):

| Content | URL | Purpose |
|------|-----|------|
| Multi-account security management | https://help.aliyun.com/zh/security-center/use-the-multi-account-management-feature | Prerequisites, DA/MA roles, member onboarding phrasing (guide-only; this skill never performs write operations) |
| Asset center overview tab | https://help.aliyun.com/zh/security-center/view-information-on-the-overview-tab | Asset overview statistics meanings (server count, OS distribution, client ratio, cloud asset risks) |
| Functions and features | https://help.aliyun.com/zh/security-center/functions-and-features | Edition capability matrix, multi-account feature availability |
| API debug page (per API) | https://api.aliyun.com/document/Sas/2018-12-03/{ApiName} | Request/response parameter definitions, e.g. `DescribeAIAssetSummary`, `ListAccountsInResourceDirectory`, `GetCloudAssetSummary` |
| API RAM authorization info | https://api.aliyun.com/document/Sas/2018-12-03/ram | Action-level RAM authorization table (corroborates the embedded RAM policy document) |

### Level 3: In-Site Search Fallback

When both previous levels fail, use in-site search (fetch the search results page or provide the URL for the user to browse themselves):

```
https://help.aliyun.com/search?q={keywords}
```

Search keyword combination table:

| Category | Recommended Keyword Combinations |
|------|----------------|
| Multi-account / RD class | `云安全中心 多账号安全管理`, `云安全中心 资源目录 委派管理员`, `云安全中心 成员账号 查询` |
| Error code class | `云安全中心 <error-code>`, `云安全中心 RdCheckNoPermission`, `云安全中心 FreeVersionNotPermit` |
| Asset statistics class | `云安全中心 资产总览`, `云安全中心 客户端安装率`, `云安全中心 云资产 统计` |
| Edition / billing class | `云安全中心 版本 功能对比`, `云安全中心 防勒索 开通`, `云安全中心 计费` |

## Rule Notes

1. **URL patterns and slug stability**: official documentation URLs follow `https://help.aliyun.com/zh/security-center/{category}/{slug}` (some pages omit the category segment); slugs are relatively stable but may change with documentation restructurings. When a direct link 404s, return to the Level 1 anchor page to relocate the new slug — do not guess-change the slug.
2. **Chinese/English mirrors**: the `/zh/` and `/en/` paths mirror each other; when fetching a Chinese page fails, replace `/zh/` with `/en/` to fetch the same-source English page, then paraphrase.
3. **Domain whitelist**: trust only the `help.aliyun.com` domain (API parameter details can be corroborated by the `api.aliyun.com` official debug page); third-party reposts (blogs, forums, Q&A sites) must not be used as a phrasing basis.
4. **High-frequency-update content must be verified at runtime**: edition capability matrices, billing unit prices, supported cloud asset type lists, API parameter definitions — before citing, you [MUST] fetch the official page to verify the latest version; outputting from memory alone or from this skill's embedded snapshot is forbidden.
5. **Runtime behavior takes precedence for RD supportability**: the embedded API reference records verified runtime results of RD delegated queries (including known discrepancies such as `DescribeImageRiskLevelStatistic`). Official documentation may lag behind gateway behavior; when they conflict, follow the verified runtime record and report the discrepancy honestly.
6. **Degradation order**: Level 1 anchor pages → Level 2 single-page direct link → Level 3 in-site search; when all three levels fail, provide the user with the search URL and suggested keywords to browse themselves, honestly state that the official page could not be fetched, and never paraphrase unverified third-party content.