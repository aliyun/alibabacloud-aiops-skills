# Best practices index

Retrieve public practices for the current question to guide capability/step choices. No cloud account, preflight, credential/plugin checks, or checks.md.

When to read: similar scenarios, capability choices, and workflow organization. Parameters still come from group docs/--help. For explanations/comparisons only, fetch and answer without configuration.

To adapt practices into operations, use [Scenarios](../scenarios/index.md) and load current-step documents only.

| Usage | Purpose | When to use |
| --- | --- | --- |
| `fetch` | Practice homepage/links | No article selected |
| `fetch --url <URL>` | One article | Relevant URL known |

For known single operations, read the group directly; practices are not a prerequisite.

- Practice site: <https://sls.aliyun.com/doc/starops/starops.html>
- Source repository: <https://github.com/aliyun-sls/sls-doc>

## Choose practices by question

- STAROps usage and question writing: if no article URL is provided, fetch the practices homepage first. Choose an introduction or question-writing article from the returned links, then fetch its text before answering. If no relevant article is found, state that the source is missing; do not guess a URL.

- Existing alert governance: use knowledge fetch --url for [Lemeng](https://help.aliyun.com/zh/starops/lemeng-realizes-intelligent-operation-and-maintenance-autonomy-of-food-retail.md), unified governance, duplicate/unreasonable/inactive rules. Its built-in Skill requires account verification; the case does not authorize automatic deletion or replace cleanup workflows.
- Alert noise: read alert examples in [Effective prompts](https://sls.aliyun.com/doc/starops/practices/01-start/effective-prompts/article.html), defining targets/windows/counts/duration/metrics before thresholds/windows/merging. This is prompting guidance, not an existing-rule cleanup plan.
- Single-alert/multi-branch diagnosis: select [Alert RCA](https://sls.aliyun.com/doc/starops/practices/04-scenario/alert-rca-flow/article.html) and assess relevance. Single diagnosis is not full governance.
- Cleanup/silent/flapping rules: find a dedicated article from homepage and verify text. General cases do not replace details. If absent, state missing sources; never guess links or substitute diagnosis/inspection articles. Verify supplied URLs before planning.

## fetch

### Scope

Fetch homepage/links without parameters or an article with url.

### Steps

1. Fetch homepage if no link is known and choose from [Question guidance](#choose-practices-by-question) and returned links. Fetch known articles directly.
2. Read below, then choose groups/steps for the goal.
3. Cite URLs and distinguish account queries from public sources.

#### Example

```bash
python3 scripts/starops.py practices fetch --url <ARTICLE_URL>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--url` | No | HTTPS URL | Allowed public sites/paths only; default homepage |
| `--refresh` | No | Switch | Skip valid cache; valueless |
| `--allow-stale` | No | Switch | Return labeled old cache on network failure; valueless |
| `--json` | No | Switch | Emit the same result as JSON; takes no value |

See practices fetch --help. query/full and cloud scope are unsupported.

### Results

Default RESULT_JSON or the same JSON with --json. Success status=ok/0; failure/input error 2. Includes url/content/links/fetched_at/cache.


### Limits and failure handling

Cache: one hour in the shared ~/.starops/manage/documents directory. Stale data retains timestamps; state possible age. HTML may include minor site text. Empty bodies, shells, or oversized content fail. Allowed public HTTPS sites only; never bypass access limits.
