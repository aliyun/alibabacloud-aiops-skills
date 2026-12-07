# Sources, Applicability, and On-Demand Reading

## Table of Contents

- [Knowledge Scope](#knowledge-scope)
- [External Reading and Business Evidence](#runtime-doc-reading)
- [Source Index](#source-index)

<a id="knowledge-scope"></a>
## Knowledge Scope

This skill bundles shared Agentic ES guidance plus adapted connection, Collection/Slice, indexing, search, prewarming, Copy Slice, client, and capability-limit rules based on the Agentic ES documentation baseline (captured `2026-12-02`). **Baseline documentation statements do not prove multi-region deployment or live instance verification**; whenever an application's actual version, permissions, or responses differ, verify concrete environment conditions rather than making blanket guarantees for other deployments.

Standard Agent Engine Edition materials are retained strictly for explicit comparison; shared product behaviors are confirmed from the Agentic ES documentation baseline. Client library materials prove method syntax for their cited versions only and never expand server-side support. Correspondence with other Elasticsearch Serverless offerings (such as Search-Enhanced 8.17) is unconfirmed—never inherit their CUs, permissions, features, or defaults.

Application provisioning additionally references the designated `agentices` CLI plugin `0.1.0` contract and redacted receipts from authorized single-app creation in a scoped test environment. `PROV-*` sources support provisioning within their declared scope only: evaluate tool syntax, scoped observations, and unverified contracts separately without labeling them public GA documentation or extrapolating to other regions, pricing, or full capabilities. `EP-USER-*` records control-plane metadata for six official regions (Region, Endpoint, and network metadata only—not per-region creation proofs or general behavior guarantees).

External URLs are centralized in this file, while topic guides cite stable source IDs. Each record preserves its real fetch timestamp rather than overwriting timestamps with skill build time. Do not load the full source index on every task—locate only the relevant source IDs on demand.

<a id="runtime-doc-reading"></a>
## External Reading and Business Evidence

For routine tasks, read targeted bundled references and combine them with user business artifacts and live evidence. Directed external lookup using available environment tools (without requiring runtime scraping scripts) is permitted when:

1. Relevant bundled sections still lack a specific product behavior, method, or parameter contract.
2. Product applicability is unclear, or bundled rules conflict with live user evidence.
3. The user explicitly requests up-to-date verification (fetch current official documentation even when a bundled answer exists).

Distinguish gap types first: look up targeted sections and limits for product knowledge gaps, and gather code, versions, configs, requests/responses, or telemetry for business evidence gaps—never substitute manual reading for missing business data. Consult exact Agentic ES official materials first without porting similar standard-ES endpoints directly.

Before reading externally, define the exact question, required section, and what statement would change the conclusion, using bounded wait/retry budgets and expanding only essential related limits. Record actual URL, section, fetch timestamp, applicability conditions, and outcome, distinguishing bundled conclusions, external additions, and live observations. When the user requests latest verification, actually fetch current sources; if unreachable, report that latest verification is incomplete rather than passing off bundled answers as live checks. Never claim latest verification without reading, and always label simulated tools clearly.

Reuse existing evidence and stop external reads once bundled knowledge and business evidence suffice; URLs in this index do not require network fetches by themselves. Stop a lookup path if retries/budgets run out or conflicts persist with no new clues, delivering the concrete gap, minimal next step, confirmation/exclusion criteria, and support path while proceeding with supported recommendations.

<a id="source-index"></a>
## Source Index

- `DOC-*`: Agentic ES Serverless documentation baseline sections.
- `BASE-*`: Public comparison or client references from the standard-edition baseline.
- `P-*` / `C-*`: Existing public scope observations or client supplemental references.
- `PROV-CLI-*`: Designated `agentices` CLI plugin tool contracts.
- `PROV-OBS-*`: Redacted receipts from authorized scoped test executions.
- `EP-USER-*`: Control-plane endpoint registry metadata for six official regions.

Each entry records its locator, original fetch timestamp, applicability conditions, and snapshot hash. Source counts and section mappings are provenance records, not standalone behavioral test pass results.

<a id="p-agent-entry-caps"></a>
### P-AGENT-ENTRY-CAPS

```json source-record
{
  "id": "P-AGENT-ENTRY-CAPS",
  "page_id": "P-AGENT-ENTRY",
  "anchor": "p-agent-entry-caps",
  "url": "https://help.aliyun.com/zh/es/user-guide/ai-engine-edition/#h2-caps",
  "section": "Product Capabilities Overview",
  "locator": "Capability navigation in this section",
  "fetched_at": "2026-11-16T12:57:25.287402+00:00",
  "snapshot_sha256": "fb0a4c60fa00b2e9ac7049000e8fe2f24a7d4d0aacd9690a41e64ebf63841c2f",
  "scope": "public_source_context_observation_only",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Agent Engine Edition entry navigation; unconfirmed for this target form",
    "version": "Scoped to this section and the actual installed dependency version",
    "region": "Uses only cited section statements; unmentioned regions are not inferred as available",
    "permission": "Uses only cited section statements; does not prove target account or instance permissions",
    "status": "Public reference snapshot, not target capability admission"
  },
  "usage": "Capability navigation in this section"
}
```


<a id="p-agent-entry-start"></a>
### P-AGENT-ENTRY-START

```json source-record
{
  "id": "P-AGENT-ENTRY-START",
  "page_id": "P-AGENT-ENTRY",
  "anchor": "p-agent-entry-start",
  "url": "https://help.aliyun.com/zh/es/user-guide/ai-engine-edition/#h2-start",
  "section": "Getting Started",
  "locator": "Instance creation, Backing, and node-based operations context",
  "fetched_at": "2026-11-16T12:57:25.287402+00:00",
  "snapshot_sha256": "fb0a4c60fa00b2e9ac7049000e8fe2f24a7d4d0aacd9690a41e64ebf63841c2f",
  "scope": "public_source_context_observation_only",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Agent Engine Edition entry navigation; unconfirmed for this target form",
    "version": "Scoped to this section and the actual installed dependency version",
    "region": "Uses only cited section statements; unmentioned regions are not inferred as available",
    "permission": "Uses only cited section statements; does not prove target account or instance permissions",
    "status": "Public reference snapshot, not target capability admission"
  },
  "usage": "Instance creation, Backing, and node-based operations context"
}
```


<a id="p-agent-overview-readwrite"></a>
### P-AGENT-OVERVIEW-READWRITE

```json source-record
{
  "id": "P-AGENT-OVERVIEW-READWRITE",
  "page_id": "P-AGENT-OVERVIEW",
  "anchor": "p-agent-overview-readwrite",
  "url": "https://help.aliyun.com/zh/es/user-guide/what-is-ai-engine-edition#1a2f854a95cb4",
  "section": "Problems Solved: Core Advantages and Use Cases - Read/Write Separation and Independent Scaling",
  "locator": "Configure Indexing and Query Nodes Separately",
  "fetched_at": "2026-11-16T12:57:27.742238+00:00",
  "snapshot_sha256": "419d7d397c0f2a5cd237f22b1e6314a02937c81d8dad5a47ec8c53d51929f265",
  "scope": "public_source_context_observation_only",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Agent Engine Edition instance form; unconfirmed for this target form",
    "version": "Scoped to this section and the actual installed dependency version",
    "region": "Uses only cited section statements; unmentioned regions are not inferred as available",
    "permission": "Uses only cited section statements; does not prove target account or instance permissions",
    "status": "Public reference snapshot, not target capability admission"
  },
  "usage": "Configure Indexing and Query Nodes Separately"
}
```


<a id="p-serverless-overview-selection"></a>
### P-SERVERLESS-OVERVIEW-SELECTION

```json source-record
{
  "id": "P-SERVERLESS-OVERVIEW-SELECTION",
  "page_id": "P-SERVERLESS-OVERVIEW",
  "anchor": "p-serverless-overview-selection",
  "url": "https://help.aliyun.com/zh/es/user-guide/what-is-elasticsearch-serverless#8442a62fd5g2h",
  "section": "Product Selection",
  "locator": "Search-Enhanced 8.17, Log Analytics, General Search",
  "fetched_at": "2026-11-16T12:57:25.287767+00:00",
  "snapshot_sha256": "e363ce11021405f37d96524dc24a1330db538627ab579d9cc818e3f6fc762ea4",
  "scope": "public_source_context_observation_only",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Existing Elasticsearch Serverless app types; correspondence with target form unconfirmed",
    "version": "Scoped to this section and the actual installed dependency version",
    "region": "Uses only cited section statements; unmentioned regions are not inferred as available",
    "permission": "Uses only cited section statements; does not prove target account or instance permissions",
    "status": "Public reference snapshot, not target capability admission"
  },
  "usage": "Search-Enhanced 8.17, Log Analytics, General Search"
}
```


<a id="p-serverless-selection-types"></a>
### P-SERVERLESS-SELECTION-TYPES

```json source-record
{
  "id": "P-SERVERLESS-SELECTION-TYPES",
  "page_id": "P-SERVERLESS-SELECTION",
  "anchor": "p-serverless-selection-types",
  "url": "https://help.aliyun.com/zh/es/user-guide/selection-guidance#4e784f18b1bb7",
  "section": "Serverless Edition Selection Guide",
  "locator": "Select edition according to declared app types",
  "fetched_at": "2026-11-16T12:57:25.595950+00:00",
  "snapshot_sha256": "5235c3092938708529b08e390631c0162f1aa031273a74417f4fecd16c401703",
  "scope": "public_source_context_observation_only",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Existing Elasticsearch Serverless app types; correspondence with target form unconfirmed",
    "version": "Scoped to this section and the actual installed dependency version",
    "region": "Uses only cited section statements; unmentioned regions are not inferred as available",
    "permission": "Uses only cited section statements; does not prove target account or instance permissions",
    "status": "Section notes General Search stopped accepting new apps while existing apps continue; scoped strictly to that type"
  },
  "usage": "Select edition according to declared app types"
}
```


<a id="p-whitelist-intro"></a>
### P-WHITELIST-INTRO

```json source-record
{
  "id": "P-WHITELIST-INTRO",
  "page_id": "P-WHITELIST",
  "anchor": "p-whitelist-intro",
  "url": "https://help.aliyun.com/zh/es/user-guide/retrieve-enhanced-supported-parameter-configurations",
  "section": "Intro: Whitelist scope for Search-Enhanced 8.17 apps",
  "locator": "Opening paragraph explicitly scoped to 8.17",
  "fetched_at": "2026-11-16T12:57:25.595683+00:00",
  "snapshot_sha256": "03a9d13ffb2206279301c851864c4f7e0bea68d1ebcbc8af4b465fb59fe2deba",
  "scope": "public_source_context_observation_only",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Search-Enhanced 8.17 app; not the target Serverless whitelist",
    "version": "Body explicitly scopes to Search-Enhanced 8.17; do not use for other forms or versions",
    "region": "Uses only cited section statements; unmentioned regions are not inferred as available",
    "permission": "Uses only cited section statements; does not prove target account or instance permissions",
    "status": "Public reference snapshot, not target capability admission"
  },
  "usage": "Opening paragraph explicitly scoped to 8.17"
}
```


<a id="p-whitelist-usage"></a>
### P-WHITELIST-USAGE

```json source-record
{
  "id": "P-WHITELIST-USAGE",
  "page_id": "P-WHITELIST",
  "anchor": "p-whitelist-usage",
  "url": "https://help.aliyun.com/zh/es/user-guide/retrieve-enhanced-supported-parameter-configurations#100d2961d1uyw",
  "section": "Usage Instructions",
  "locator": "Whitelist Admissions and Parameter Range Constraints",
  "fetched_at": "2026-11-16T12:57:25.595683+00:00",
  "snapshot_sha256": "03a9d13ffb2206279301c851864c4f7e0bea68d1ebcbc8af4b465fb59fe2deba",
  "scope": "public_source_context_observation_only",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Search-Enhanced 8.17 app; not the target Serverless whitelist",
    "version": "Body explicitly scopes to Search-Enhanced 8.17; do not use for other forms or versions",
    "region": "Uses only cited section statements; unmentioned regions are not inferred as available",
    "permission": "Some configs and features are bounded by parameter ranges requiring quota tickets; not target admission evidence",
    "status": "Public reference snapshot, not target capability admission"
  },
  "usage": "Whitelist Admissions and Parameter Range Constraints"
}
```


<a id="p-quotas-explanation"></a>
### P-QUOTAS-EXPLANATION

```json source-record
{
  "id": "P-QUOTAS-EXPLANATION",
  "page_id": "P-QUOTAS",
  "anchor": "p-quotas-explanation",
  "url": "https://help.aliyun.com/zh/es/user-guide/resource-quota-and-service-limits#bc5e954042hab",
  "section": "Application Quotas and Service Limits",
  "locator": "New-app defaults and existing-app console conditions",
  "fetched_at": "2026-11-16T12:57:25.554738+00:00",
  "snapshot_sha256": "9ea118a86ce7c5884ab33d10d1fd9edef3551561430db79c2984e57861e6eaf6",
  "scope": "public_source_context_observation_only",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "ES Serverless Basic/Enterprise, CU, and index context; correspondence with target form unconfirmed",
    "version": "Scoped to this section and the actual installed dependency version",
    "region": "Uses only cited section statements; unmentioned regions are not inferred as available",
    "permission": "Cited section states Enterprise edition supports quota modification tickets; does not prove target permissions",
    "status": "List reflects new-app defaults while existing apps follow console; not target defaults or admission"
  },
  "usage": "New-app defaults and existing-app console conditions"
}
```


<a id="c-concept-mapping"></a>
### C-CONCEPT-MAPPING

```json source-record
{
  "id": "C-CONCEPT-MAPPING",
  "page_id": "C-CONCEPT",
  "anchor": "c-concept-mapping",
  "url": "https://www.elastic.co/docs/manage-data/data-store/mapping",
  "section": "Mapping in Elasticsearch / Introduction",
  "locator": "Document and field storage/indexing definition",
  "fetched_at": "2026-11-16T12:59:50.751806+00:00",
  "snapshot_sha256": "5ca60b21ad69f0939ec44ed71b005c0e5051a38f386ebc1c6126a93af0021762",
  "scope": "upstream_only_not_agentic_es_serverless_support",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "General Elasticsearch concept; not a target support claim",
    "version": "Scoped to this section and the actual installed dependency version",
    "region": "Uses only cited section statements; unmentioned regions are not inferred as available",
    "permission": "Uses only cited section statements; does not prove target account or instance permissions",
    "status": "Public reference snapshot, not target capability admission"
  },
  "usage": "Document and field storage/indexing definition"
}
```


<a id="c-py-auth"></a>
### C-PY-AUTH

```json source-record
{
  "id": "C-PY-AUTH",
  "page_id": "C-PY",
  "anchor": "c-py-auth",
  "url": "https://www.elastic.co/docs/reference/elasticsearch/clients/python/connecting#auth-basic",
  "section": "Authentication > HTTP Basic authentication (Username and Password)",
  "locator": "basic_auth 2-tuple expression; does not prove target server auth support",
  "fetched_at": "2026-11-16T12:59:42.509381+00:00",
  "snapshot_sha256": "a3c4c3db7e953b7436e46ec2870cf81e29df6475b36da4d3a1e59339b74bbc1d",
  "scope": "upstream_only_not_agentic_es_serverless_support",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Public Python client docs; match installed version",
    "version": "Scoped to this section and the actual installed dependency version",
    "region": "Uses only cited section statements; unmentioned regions are not inferred as available",
    "permission": "Uses only cited section statements; does not prove target account or instance permissions",
    "status": "Public reference snapshot, not target capability admission"
  },
  "usage": "basic_auth 2-tuple expression; does not prove target server auth support"
}
```


<a id="c-js-node"></a>
### C-JS-NODE

```json source-record
{
  "id": "C-JS-NODE",
  "page_id": "C-JS",
  "anchor": "c-js-node",
  "url": "https://www.elastic.co/docs/reference/elasticsearch/clients/javascript/basic-config#node-or-nodes",
  "section": "Basic configuration > node or nodes",
  "locator": "Endpoint syntax example; does not prove target connection support",
  "fetched_at": "2026-11-16T12:59:42.510091+00:00",
  "snapshot_sha256": "7047ca33060277e4314836e17a4f8db6fefed3c3295ebca05d4b3fe46968d793",
  "scope": "upstream_only_not_agentic_es_serverless_support",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Public JavaScript client docs; match installed version",
    "version": "Scoped to this section and the actual installed dependency version",
    "region": "Uses only cited section statements; unmentioned regions are not inferred as available",
    "permission": "Uses only cited section statements; does not prove target account or instance permissions",
    "status": "Public reference snapshot, not target capability admission"
  },
  "usage": "Endpoint syntax example; does not prove target connection support"
}
```


<a id="c-js-auth"></a>
### C-JS-AUTH

```json source-record
{
  "id": "C-JS-AUTH",
  "page_id": "C-JS",
  "anchor": "c-js-auth",
  "url": "https://www.elastic.co/docs/reference/elasticsearch/clients/javascript/basic-config#auth",
  "section": "Basic configuration > auth",
  "locator": "Authentication syntax example; does not prove target server auth support",
  "fetched_at": "2026-11-16T12:59:42.510091+00:00",
  "snapshot_sha256": "7047ca33060277e4314836e17a4f8db6fefed3c3295ebca05d4b3fe46968d793",
  "scope": "upstream_only_not_agentic_es_serverless_support",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Public JavaScript client docs; match installed version",
    "version": "Scoped to this section and the actual installed dependency version",
    "region": "Uses only cited section statements; unmentioned regions are not inferred as available",
    "permission": "Uses only cited section statements; does not prove target account or instance permissions",
    "status": "Public reference snapshot, not target capability admission"
  },
  "usage": "Authentication syntax example; does not prove target server auth support"
}
```


<a id="c-go-connecting"></a>
### C-GO-CONNECTING

```json source-record
{
  "id": "C-GO-CONNECTING",
  "page_id": "C-GO",
  "anchor": "c-go-connecting",
  "url": "https://www.elastic.co/docs/reference/elasticsearch/clients/go/connecting",
  "section": "Connecting / Intro: Client Construction and Transport",
  "locator": "functional options and shared transport; check legacy Config API separately",
  "fetched_at": "2026-11-16T12:59:42.510508+00:00",
  "snapshot_sha256": "8ba31bcc248d92cbe2f71ed3d2495acc44434ac9323b64f31abea79a2275675e",
  "scope": "upstream_only_not_agentic_es_serverless_support",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Public Go client docs; match NewTyped/New against installed version",
    "version": "Scoped to this section and the actual installed dependency version",
    "region": "Uses only cited section statements; unmentioned regions are not inferred as available",
    "permission": "Uses only cited section statements; does not prove target account or instance permissions",
    "status": "Public reference snapshot, not target capability admission"
  },
  "usage": "functional options and shared transport; check legacy Config API separately"
}
```


<a id="c-java-components"></a>
### C-JAVA-COMPONENTS

```json source-record
{
  "id": "C-JAVA-COMPONENTS",
  "page_id": "C-JAVA",
  "anchor": "c-java-components",
  "url": "https://www.elastic.co/docs/reference/elasticsearch/clients/java/setup/connecting",
  "section": "Connecting / Intro: Three Client Components",
  "locator": "Division of responsibilities across API client, JSON mapper, and transport",
  "fetched_at": "2026-11-16T12:59:42.510877+00:00",
  "snapshot_sha256": "211d04f3c78826741b8aa447e5b4aa161ff84985c1f5f30d29de5b1c3be1ce71",
  "scope": "upstream_only_not_agentic_es_serverless_support",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Public Java API Client docs; match actual dependencies and transport implementation",
    "version": "Scoped to this section and the actual installed dependency version",
    "region": "Uses only cited section statements; unmentioned regions are not inferred as available",
    "permission": "Uses only cited section statements; does not prove target account or instance permissions",
    "status": "Public reference snapshot, not target capability admission"
  },
  "usage": "Division of responsibilities across API client, JSON mapper, and transport"
}
```


<a id="c-spring-document"></a>
### C-SPRING-DOCUMENT

```json source-record
{
  "id": "C-SPRING-DOCUMENT",
  "page_id": "C-SPRING",
  "anchor": "c-spring-document",
  "url": "https://docs.spring.io/spring-data/elasticsearch/reference/elasticsearch/object-mapping.html#elasticsearch.mapping.meta-model.annotations",
  "section": "Meta Model Object Mapping > Mapping Annotation Overview > @Document",
  "locator": "createIndex controls repository startup index creation; framework default true, not a product default",
  "fetched_at": "2026-11-16T12:59:49.905258+00:00",
  "snapshot_sha256": "c17245959cf4d75c26b7d628beda5c46d02f86940ebe0a7270173779d7760e9e",
  "scope": "upstream_only_not_agentic_es_serverless_support",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Verified page 6.1.2; match actual installed Spring Data version",
    "version": "Verified page 6.1.2; do not extrapolate to other installed versions",
    "region": "Uses only cited section statements; unmentioned regions are not inferred as available",
    "permission": "Uses only cited section statements; does not prove target account or instance permissions",
    "status": "Public reference snapshot, not target capability admission"
  },
  "usage": "createIndex controls repository startup index creation; framework default true, not a product default"
}
```


<a id="base-src-api-target"></a>
### BASE-SRC-API-TARGET

```json source-record
{
  "id": "BASE-SRC-API-TARGET",
  "page_id": "BASE-SRC-API-TARGET",
  "anchor": "base-src-api-target",
  "url": "https://help.aliyun.com/zh/es/user-guide/api-overview-es-agent#h2-target",
  "section": "Select Request Target",
  "locator": "{\"kind\": \"heading\", \"value\": \"h2-target\"}",
  "fetched_at": "2026-11-16T08:08:55.613647+00:00",
  "snapshot_sha256": "d3ca112603b5fbdefeb5254210a9815a1540376fa90940c25fe82dd1cbdc2c45",
  "source_kind": "ordinary_comparison_only",
  "scope": "Agent Engine Edition; apply under the cited operation's mode, permission, and state preconditions.",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Standard Agent Engine Edition, for comparison only",
    "version": "Agent Engine Edition; apply under the cited operation's mode, permission, and state preconditions.",
    "region": "Does not prove Serverless regional availability",
    "permission": "Does not prove Serverless permissions",
    "status": "Existing public snapshot; not proof of target product support"
  },
  "usage": "Verify client syntax and dependencies; verify product support against Serverless docs",
  "baseline_source_id": "src-api-target"
}
```


<a id="base-src-branch-active"></a>
### BASE-SRC-BRANCH-ACTIVE

```json source-record
{
  "id": "BASE-SRC-BRANCH-ACTIVE",
  "page_id": "BASE-SRC-BRANCH-ACTIVE",
  "anchor": "base-src-branch-active",
  "url": "https://help.aliyun.com/zh/es/user-guide/branch-slice-beta#h2-br-active",
  "section": "Behavior Differences During Active State",
  "locator": "{\"kind\": \"heading\", \"value\": \"h2-br-active\"}",
  "fetched_at": "2026-11-16T08:08:57.264343+00:00",
  "snapshot_sha256": "040aa4d8bb10a0ad35e130df021f90eff9683f6e5fe4521cf0445f34698218cf",
  "source_kind": "ordinary_comparison_only",
  "scope": "Branch Slice (Beta); keep same-layout, commit baseline, and Active-state preconditions.",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Standard Agent Engine Edition, for comparison only",
    "version": "Branch Slice (Beta); keep same-layout, commit baseline, and Active-state preconditions.",
    "region": "Does not prove Serverless regional availability",
    "permission": "Does not prove Serverless permissions",
    "status": "Existing public snapshot; not proof of target product support"
  },
  "usage": "Verify client syntax and dependencies; verify product support against Serverless docs",
  "baseline_source_id": "src-branch-active"
}
```


<a id="base-src-client-async-search"></a>
### BASE-SRC-CLIENT-ASYNC-SEARCH

```json source-record
{
  "id": "BASE-SRC-CLIENT-ASYNC-SEARCH",
  "page_id": "BASE-SRC-CLIENT-ASYNC-SEARCH",
  "anchor": "base-src-client-async-search",
  "url": "https://www.elastic.co/docs/api/doc/elasticsearch/operation/operation-async-search-submit",
  "section": "Submit async search: running/partial state and response",
  "locator": "{\"kind\": \"text\", \"value\": \"is_running\"}",
  "fetched_at": "2026-11-16T08:14:22.821660+00:00",
  "snapshot_sha256": "80943ca1052adba43b1d76dc187e94a710527956f5d4abd4db512159c2e4d096",
  "source_kind": "client_only",
  "scope": "Supplements upstream request syntax or compatibility notes without expanding supported scope.",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Client / Standard API Documentation",
    "version": "Supplements upstream request syntax or compatibility notes without expanding supported scope.",
    "region": "Does not prove Serverless regional availability",
    "permission": "Does not prove Serverless permissions",
    "status": "Existing public snapshot; not proof of target product support"
  },
  "usage": "Verify client syntax and dependencies; verify product support against Serverless docs",
  "baseline_source_id": "src-client-async-search"
}
```


<a id="base-src-client-elastic-compatibility"></a>
### BASE-SRC-CLIENT-ELASTIC-COMPATIBILITY

```json source-record
{
  "id": "BASE-SRC-CLIENT-ELASTIC-COMPATIBILITY",
  "page_id": "BASE-SRC-CLIENT-ELASTIC-COMPATIBILITY",
  "anchor": "base-src-client-elastic-compatibility",
  "url": "https://www.elastic.co/docs/reference/elasticsearch-clients",
  "section": "Client Releases and Compatibility",
  "locator": "{\"kind\": \"text\", \"value\": \"compatibility\"}",
  "fetched_at": "2026-11-16T08:14:23.544845+00:00",
  "snapshot_sha256": "439ff0d284ba0ad2a714422366c07e22d8dbef5d7882f64fa413799ce2d22696",
  "source_kind": "client_only",
  "scope": "Supplements upstream request syntax or compatibility notes without expanding supported scope.",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Client / Standard API Documentation",
    "version": "Supplements upstream request syntax or compatibility notes without expanding supported scope.",
    "region": "Does not prove Serverless regional availability",
    "permission": "Does not prove Serverless permissions",
    "status": "Existing public snapshot; not proof of target product support"
  },
  "usage": "Verify client syntax and dependencies; verify product support against Serverless docs",
  "baseline_source_id": "src-client-elastic-compatibility"
}
```


<a id="base-src-client-java-request"></a>
### BASE-SRC-CLIENT-JAVA-REQUEST

```json source-record
{
  "id": "BASE-SRC-CLIENT-JAVA-REQUEST",
  "page_id": "BASE-SRC-CLIENT-JAVA-REQUEST",
  "anchor": "base-src-client-java-request",
  "url": "https://www.elastic.co/guide/en/elasticsearch/client/java-api-client/8.19/java-rest-low-usage-requests.html",
  "section": "Request construction and addParameter/setEntity/setJsonEntity (legacy 8.19)",
  "locator": "{\"kind\": \"text\", \"value\": \"Performing requests\"}",
  "fetched_at": "2026-11-16T08:14:17.080800+00:00",
  "snapshot_sha256": "35e2f7a6cb2546ab4620fe7e5e0b01ad04dbf5d7596a86d88fc7441cf0a8062d",
  "source_kind": "client_only",
  "scope": "Verifies public methods for the listed Java client versions only; do not apply legacy RestClient directly to Rest5Client.",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Client / Standard API Documentation",
    "version": "Verifies public methods for the listed Java client versions only; do not apply legacy RestClient directly to Rest5Client.",
    "region": "Does not prove Serverless regional availability",
    "permission": "Does not prove Serverless permissions",
    "status": "Existing public snapshot; not proof of target product support"
  },
  "usage": "Verify client syntax and dependencies; verify product support against Serverless docs",
  "baseline_source_id": "src-client-java-request"
}
```


<a id="base-src-client-java-request-9-2"></a>
### BASE-SRC-CLIENT-JAVA-REQUEST-9-2

```json source-record
{
  "id": "BASE-SRC-CLIENT-JAVA-REQUEST-9-2",
  "page_id": "BASE-SRC-CLIENT-JAVA-REQUEST-9-2",
  "anchor": "base-src-client-java-request-9-2",
  "url": "https://raw.githubusercontent.com/elastic/elasticsearch/v9.2.0/client/rest/src/main/java/org/elasticsearch/client/Request.java",
  "section": "Request(String, String), addParameter, setEntity, setJsonEntity (9.2.0)",
  "locator": "{\"kind\": \"text\", \"value\": \"public void setJsonEntity\"}",
  "fetched_at": "2026-11-16T08:35:07.398581+00:00",
  "snapshot_sha256": "92a3cb6123d2bc8e1553d4870bbc880959b7465aec4b09feca4e2f32565858ae",
  "source_kind": "client_only",
  "scope": "Verifies public methods for the listed Java client versions only; do not apply legacy RestClient directly to Rest5Client.",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Client / Standard API Documentation",
    "version": "Verifies public methods for the listed Java client versions only; do not apply legacy RestClient directly to Rest5Client.",
    "region": "Does not prove Serverless regional availability",
    "permission": "Does not prove Serverless permissions",
    "status": "Existing public snapshot; not proof of target product support"
  },
  "usage": "Verify client syntax and dependencies; verify product support against Serverless docs",
  "baseline_source_id": "src-client-java-request-9-2"
}
```


<a id="base-src-client-java-rest-client-9-2"></a>
### BASE-SRC-CLIENT-JAVA-REST-CLIENT-9-2

```json source-record
{
  "id": "BASE-SRC-CLIENT-JAVA-REST-CLIENT-9-2",
  "page_id": "BASE-SRC-CLIENT-JAVA-REST-CLIENT-9-2",
  "anchor": "base-src-client-java-rest-client-9-2",
  "url": "https://raw.githubusercontent.com/elastic/elasticsearch/v9.2.0/client/rest/src/main/java/org/elasticsearch/client/RestClient.java",
  "section": "RestClient.performRequest(Request) (9.2.0)",
  "locator": "{\"kind\": \"text\", \"value\": \"public Response performRequest\"}",
  "fetched_at": "2026-11-16T08:35:08.508824+00:00",
  "snapshot_sha256": "9c41616546bae92e3fcf1dccf4224c4e59cda7b028195e8e8b5d9cf6ba880974",
  "source_kind": "client_only",
  "scope": "Verifies public methods for the listed Java client versions only; do not apply legacy RestClient directly to Rest5Client.",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Client / Standard API Documentation",
    "version": "Verifies public methods for the listed Java client versions only; do not apply legacy RestClient directly to Rest5Client.",
    "region": "Does not prove Serverless regional availability",
    "permission": "Does not prove Serverless permissions",
    "status": "Existing public snapshot; not proof of target product support"
  },
  "usage": "Verify client syntax and dependencies; verify product support against Serverless docs",
  "baseline_source_id": "src-client-java-rest-client-9-2"
}
```


<a id="base-src-client-python-base-8-19"></a>
### BASE-SRC-CLIENT-PYTHON-BASE-8-19

```json source-record
{
  "id": "BASE-SRC-CLIENT-PYTHON-BASE-8-19",
  "page_id": "BASE-SRC-CLIENT-PYTHON-BASE-8-19",
  "anchor": "base-src-client-python-base-8-19",
  "url": "https://raw.githubusercontent.com/elastic/elasticsearch-py/v8.19.0/elasticsearch/_sync/client/_base.py",
  "section": "BaseClient.perform_request (synchronous 8.19.0)",
  "locator": "{\"kind\": \"text\", \"value\": \"def perform_request(\"}",
  "fetched_at": "2026-11-16T08:14:17.216314+00:00",
  "snapshot_sha256": "b33de454fffedbba4943bc3a7e90238d845d290598ec95107d0083388bb13787",
  "source_kind": "client_only",
  "scope": "Verifies listed Python client versions and sync/helper entry points only; do not extrapolate to other versions, async APIs, or server support.",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Client / Standard API Documentation",
    "version": "Verifies listed Python client versions and sync/helper entry points only; do not extrapolate to other versions, async APIs, or server support.",
    "region": "Does not prove Serverless regional availability",
    "permission": "Does not prove Serverless permissions",
    "status": "Existing public snapshot; not proof of target product support"
  },
  "usage": "Verify client syntax and dependencies; verify product support against Serverless docs",
  "baseline_source_id": "src-client-python-base-8-19"
}
```


<a id="base-src-client-python-base-9-2"></a>
### BASE-SRC-CLIENT-PYTHON-BASE-9-2

```json source-record
{
  "id": "BASE-SRC-CLIENT-PYTHON-BASE-9-2",
  "page_id": "BASE-SRC-CLIENT-PYTHON-BASE-9-2",
  "anchor": "base-src-client-python-base-9-2",
  "url": "https://raw.githubusercontent.com/elastic/elasticsearch-py/v9.2.0/elasticsearch/_sync/client/_base.py",
  "section": "BaseClient.perform_request (synchronous 9.2.0)",
  "locator": "{\"kind\": \"text\", \"value\": \"def perform_request(\"}",
  "fetched_at": "2026-11-16T08:14:17.132838+00:00",
  "snapshot_sha256": "1f70998c4e2c514c555c25d236cc88c0116e509bfc252f58e5fba346a96a1e38",
  "source_kind": "client_only",
  "scope": "Verifies listed Python client versions and sync/helper entry points only; do not extrapolate to other versions, async APIs, or server support.",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Client / Standard API Documentation",
    "version": "Verifies listed Python client versions and sync/helper entry points only; do not extrapolate to other versions, async APIs, or server support.",
    "region": "Does not prove Serverless regional availability",
    "permission": "Does not prove Serverless permissions",
    "status": "Existing public snapshot; not proof of target product support"
  },
  "usage": "Verify client syntax and dependencies; verify product support against Serverless docs",
  "baseline_source_id": "src-client-python-base-9-2"
}
```


<a id="base-src-client-python-helpers-8-19"></a>
### BASE-SRC-CLIENT-PYTHON-HELPERS-8-19

```json source-record
{
  "id": "BASE-SRC-CLIENT-PYTHON-HELPERS-8-19",
  "page_id": "BASE-SRC-CLIENT-PYTHON-HELPERS-8-19",
  "anchor": "base-src-client-python-helpers-8-19",
  "url": "https://raw.githubusercontent.com/elastic/elasticsearch-py/v8.19.0/elasticsearch/helpers/actions.py",
  "section": "expand_action metadata field allowlist (8.19.0)",
  "locator": "{\"kind\": \"text\", \"value\": \"def expand_action(\"}",
  "fetched_at": "2026-11-16T08:14:17.178718+00:00",
  "snapshot_sha256": "03821597c4eb09daa4da69d9fca42081e32894310705a7ac936a83ca013cb241",
  "source_kind": "client_only",
  "scope": "Verifies listed Python client versions and sync/helper entry points only; do not extrapolate to other versions, async APIs, or server support.",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Client / Standard API Documentation",
    "version": "Verifies listed Python client versions and sync/helper entry points only; do not extrapolate to other versions, async APIs, or server support.",
    "region": "Does not prove Serverless regional availability",
    "permission": "Does not prove Serverless permissions",
    "status": "Existing public snapshot; not proof of target product support"
  },
  "usage": "Verify client syntax and dependencies; verify product support against Serverless docs",
  "baseline_source_id": "src-client-python-helpers-8-19"
}
```


<a id="base-src-client-search-template"></a>
### BASE-SRC-CLIENT-SEARCH-TEMPLATE

```json source-record
{
  "id": "BASE-SRC-CLIENT-SEARCH-TEMPLATE",
  "page_id": "BASE-SRC-CLIENT-SEARCH-TEMPLATE",
  "anchor": "base-src-client-search-template",
  "url": "https://www.elastic.co/docs/api/doc/elasticsearch/operation/operation-search-template",
  "section": "Search template: inline source and params",
  "locator": "{\"kind\": \"text\", \"value\": \"params\"}",
  "fetched_at": "2026-11-16T08:14:19.512762+00:00",
  "snapshot_sha256": "f61295afea46b5870e5d6629630e61fd6b3ff357ac01139556b2117af9f664fc",
  "source_kind": "client_only",
  "scope": "Supplements upstream request syntax or compatibility notes without expanding supported scope.",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Client / Standard API Documentation",
    "version": "Supplements upstream request syntax or compatibility notes without expanding supported scope.",
    "region": "Does not prove Serverless regional availability",
    "permission": "Does not prove Serverless permissions",
    "status": "Existing public snapshot; not proof of target product support"
  },
  "usage": "Verify client syntax and dependencies; verify product support against Serverless docs",
  "baseline_source_id": "src-client-search-template"
}
```


<a id="base-src-client-spring-fragments"></a>
### BASE-SRC-CLIENT-SPRING-FRAGMENTS

```json source-record
{
  "id": "BASE-SRC-CLIENT-SPRING-FRAGMENTS",
  "page_id": "BASE-SRC-CLIENT-SPRING-FRAGMENTS",
  "anchor": "base-src-client-spring-fragments",
  "url": "https://docs.spring.io/spring-data/elasticsearch/reference/repositories/custom-implementations.html",
  "section": "Custom Repository Implementations: Fragment and Impl Discovery",
  "locator": "{\"kind\": \"text\", \"value\": \"repository fragment\"}",
  "fetched_at": "2026-11-16T08:14:17.955559+00:00",
  "snapshot_sha256": "79bb9e0323d2d61d8b8bdafe1090a95223f40ace076d3438c10b99dde3a769c3",
  "source_kind": "client_only",
  "scope": "Official Spring extension structure or dependency matrix; verify project version, implicit refresh, and server support separately.",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Client / Standard API Documentation",
    "version": "Official Spring extension structure or dependency matrix; verify project version, implicit refresh, and server support separately.",
    "region": "Does not prove Serverless regional availability",
    "permission": "Does not prove Serverless permissions",
    "status": "Existing public snapshot; not proof of target product support"
  },
  "usage": "Verify client syntax and dependencies; verify product support against Serverless docs",
  "baseline_source_id": "src-client-spring-fragments"
}
```


<a id="base-src-client-spring-versions"></a>
### BASE-SRC-CLIENT-SPRING-VERSIONS

```json source-record
{
  "id": "BASE-SRC-CLIENT-SPRING-VERSIONS",
  "page_id": "BASE-SRC-CLIENT-SPRING-VERSIONS",
  "anchor": "base-src-client-spring-versions",
  "url": "https://docs.spring.io/spring-data/elasticsearch/reference/elasticsearch/versions.html",
  "section": "Spring Data Elasticsearch Versions: Dependency Support Matrix",
  "locator": "{\"kind\": \"text\", \"value\": \"Spring Data Release Train\"}",
  "fetched_at": "2026-11-16T08:14:17.949854+00:00",
  "snapshot_sha256": "2da28b26da689752dcb1feeb9f056e344f95708505c5906a48d319d6ce8df97c",
  "source_kind": "client_only",
  "scope": "Official Spring extension structure or dependency matrix; verify project version, implicit refresh, and server support separately.",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Client / Standard API Documentation",
    "version": "Official Spring extension structure or dependency matrix; verify project version, implicit refresh, and server support separately.",
    "region": "Does not prove Serverless regional availability",
    "permission": "Does not prove Serverless permissions",
    "status": "Existing public snapshot; not proof of target product support"
  },
  "usage": "Verify client syntax and dependencies; verify product support against Serverless docs",
  "baseline_source_id": "src-client-spring-versions"
}
```


<a id="base-src-client-update-by-query"></a>
### BASE-SRC-CLIENT-UPDATE-BY-QUERY

```json source-record
{
  "id": "BASE-SRC-CLIENT-UPDATE-BY-QUERY",
  "page_id": "BASE-SRC-CLIENT-UPDATE-BY-QUERY",
  "anchor": "base-src-client-update-by-query",
  "url": "https://www.elastic.co/docs/api/doc/elasticsearch/operation/operation-update-by-query",
  "section": "Update by query: reprocess Mapping without modifying _source",
  "locator": "{\"kind\": \"text\", \"value\": \"without modifying the source\"}",
  "fetched_at": "2026-11-16T08:35:11.434402+00:00",
  "snapshot_sha256": "a97c59d5238bbb9e5f0416a5092fda43a3649f3bab10aff5f52187d16dadf1f8",
  "source_kind": "client_only",
  "scope": "Supplements upstream request syntax or compatibility notes without expanding supported scope.",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Client / Standard API Documentation",
    "version": "Supplements upstream request syntax or compatibility notes without expanding supported scope.",
    "region": "Does not prove Serverless regional availability",
    "permission": "Does not prove Serverless permissions",
    "status": "Existing public snapshot; not proof of target product support"
  },
  "usage": "Verify client syntax and dependencies; verify product support against Serverless docs",
  "baseline_source_id": "src-client-update-by-query"
}
```


<a id="base-src-connect-client"></a>
### BASE-SRC-CONNECT-CLIENT

```json source-record
{
  "id": "BASE-SRC-CONNECT-CLIENT",
  "page_id": "BASE-SRC-CONNECT-CLIENT",
  "anchor": "base-src-connect-client",
  "url": "https://help.aliyun.com/zh/es/user-guide/create-and-connect-instances#h3-cc-client",
  "section": "Choose a Client",
  "locator": "{\"kind\": \"heading\", \"value\": \"h3-cc-client\"}",
  "fetched_at": "2026-11-16T08:08:57.250915+00:00",
  "snapshot_sha256": "1d1a6d0d2e0401b4b87ebd89538acf7c33d61e5bf6d1c0a9b4c2c533c9556d9f",
  "source_kind": "ordinary_comparison_only",
  "scope": "Distinguish product version from kernel version; plugin markers do not guarantee API compatibility.",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Standard Agent Engine Edition, for comparison only",
    "version": "Distinguish product version from kernel version; plugin markers do not guarantee API compatibility.",
    "region": "Does not prove Serverless regional availability",
    "permission": "Does not prove Serverless permissions",
    "status": "Existing public snapshot; not proof of target product support"
  },
  "usage": "Verify client syntax and dependencies; verify product support against Serverless docs",
  "baseline_source_id": "src-connect-client"
}
```


<a id="base-src-connect-plugin"></a>
### BASE-SRC-CONNECT-PLUGIN

```json source-record
{
  "id": "BASE-SRC-CONNECT-PLUGIN",
  "page_id": "BASE-SRC-CONNECT-PLUGIN",
  "anchor": "base-src-connect-plugin",
  "url": "https://help.aliyun.com/zh/es/user-guide/create-and-connect-instances#h2-cc-plugin",
  "section": "Custom Plugin Compatibility",
  "locator": "{\"kind\": \"heading\", \"value\": \"h2-cc-plugin\"}",
  "fetched_at": "2026-11-16T08:08:57.250915+00:00",
  "snapshot_sha256": "1d1a6d0d2e0401b4b87ebd89538acf7c33d61e5bf6d1c0a9b4c2c533c9556d9f",
  "source_kind": "ordinary_comparison_only",
  "scope": "Agent Engine Edition custom plugin loading marker; still verify against actual kernel build.",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Standard Agent Engine Edition, for comparison only",
    "version": "Agent Engine Edition custom plugin loading marker; still verify against actual kernel build.",
    "region": "Does not prove Serverless regional availability",
    "permission": "Does not prove Serverless permissions",
    "status": "Existing public snapshot; not proof of target product support"
  },
  "usage": "Verify client syntax and dependencies; verify product support against Serverless docs",
  "baseline_source_id": "src-connect-plugin"
}
```


<a id="base-src-product-version"></a>
### BASE-SRC-PRODUCT-VERSION

```json source-record
{
  "id": "BASE-SRC-PRODUCT-VERSION",
  "page_id": "BASE-SRC-PRODUCT-VERSION",
  "anchor": "base-src-product-version",
  "url": "https://help.aliyun.com/zh/es/user-guide/what-is-ai-engine-edition#a9a90305492a2",
  "section": "Versions and Compatibility",
  "locator": "{\"kind\": \"heading\", \"value\": \"a9a90305492a2\"}",
  "fetched_at": "2026-11-16T08:08:56.437991+00:00",
  "snapshot_sha256": "ab622c8145865e28a189538c97dd1aad7596e9c8c28de31f184e049a97dceacf",
  "source_kind": "ordinary_comparison_only",
  "scope": "Agent Engine Edition; apply under the cited operation's mode, permission, and state preconditions.",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Standard Agent Engine Edition, for comparison only",
    "version": "Agent Engine Edition; apply under the cited operation's mode, permission, and state preconditions.",
    "region": "Does not prove Serverless regional availability",
    "permission": "Does not prove Serverless permissions",
    "status": "Existing public snapshot; not proof of target product support"
  },
  "usage": "Verify client syntax and dependencies; verify product support against Serverless docs",
  "baseline_source_id": "src-product-version"
}
```


<a id="base-src-warm-affinity"></a>
### BASE-SRC-WARM-AFFINITY

```json source-record
{
  "id": "BASE-SRC-WARM-AFFINITY",
  "page_id": "BASE-SRC-WARM-AFFINITY",
  "anchor": "base-src-warm-affinity",
  "url": "https://help.aliyun.com/zh/es/user-guide/warming-up-the-slice-cache#h2-ws-affinity",
  "section": "Query and Prewarm Affinity",
  "locator": "{\"kind\": \"heading\", \"value\": \"h2-ws-affinity\"}",
  "fetched_at": "2026-11-16T08:08:56.840673+00:00",
  "snapshot_sha256": "5deb7b7be3658dd759d6951da4a276d1b53c316e7687d5228a54faf589f800fd",
  "source_kind": "ordinary_comparison_only",
  "scope": "Slice cache prewarming; evaluate submission, task, and shard results separately.",
  "target_product_eligible": false,
  "conditions": {
    "product_form": "Standard Agent Engine Edition, for comparison only",
    "version": "Slice cache prewarming; evaluate submission, task, and shard results separately.",
    "region": "Does not prove Serverless regional availability",
    "permission": "Does not prove Serverless permissions",
    "status": "Existing public snapshot; not proof of target product support"
  },
  "usage": "Verify client syntax and dependencies; verify product support against Serverless docs",
  "baseline_source_id": "src-warm-affinity"
}
```


<a id="prov-cli-create"></a>
### PROV-CLI-CREATE

```json source-record
{
  "id": "PROV-CLI-CREATE",
  "page_id": "PROV-CLI",
  "anchor": "prov-cli-create",
  "url": null,
  "origin": "aliyun-cli-agentices 0.1.0 help text and local preview with dummy credentials",
  "section": "agentices plugin 0.1.0 CreateApp contract",
  "locator": "create-app --help and local preview; POST /openapi/agentic-es/instances; dry-run/client-token/biz-version/network/private-network",
  "fetched_at": "2026-11-24T03:14:04.527545+00:00",
  "snapshot_sha256": "ad0f0134d1c0f1f7a8e9bbf0eff9122357cf66758f6006ba9b765c7b74905c7f",
  "section_sha256": "0d4e04f1e71ec106a1c613813750f8ffa092b83589abb39bf9a2b26091932139",
  "source_kind": "user_designated_cli_contract",
  "authority": "user_designated_provisioning_tool",
  "scope": "Scoped Agentic ES CreateApp contract; CLI syntax does not prove multi-region GA",
  "target_product_eligible": true,
  "usage": "Verify CLI syntax and request paths; interpret product outcomes via scoped observations without external skill dependencies",
  "conditions": {
    "product_form": "Agentic ES Serverless; dedicated agentices control plane",
    "version": "Product 9.99.0; API 2026-10-15; aliyun-cli-agentices 0.1.0; read back data-plane kernel separately",
    "region": "Scoped test observation (CLI signing region cn-hangzhou); verify official regions separately",
    "permission": "Proves only that specific configured account call; defer to official releases for GA RAM actions and resources",
    "status": "CLI tool contract and scoped test observations; not proof of multi-region GA or full feature deployment"
  }
}
```


<a id="prov-cli-list"></a>
### PROV-CLI-LIST

```json source-record
{
  "id": "PROV-CLI-LIST",
  "page_id": "PROV-CLI",
  "anchor": "prov-cli-list",
  "url": null,
  "origin": "aliyun-cli-agentices 0.1.0 help text and local preview with dummy credentials",
  "section": "agentices plugin 0.1.0 ListApps contract",
  "locator": "list-apps --help and local preview; GET /openapi/agentic-es/instances; app-name/page-number/page-size",
  "fetched_at": "2026-11-24T03:14:04.776445+00:00",
  "snapshot_sha256": "ad0f0134d1c0f1f7a8e9bbf0eff9122357cf66758f6006ba9b765c7b74905c7f",
  "section_sha256": "ae92a1436610348f0d74f62b53ea3deaeee3acf550308ff99422ee62d561b757",
  "source_kind": "user_designated_cli_contract",
  "authority": "user_designated_provisioning_tool",
  "scope": "Scoped Agentic ES ListApps contract; CLI syntax does not prove multi-region GA",
  "target_product_eligible": true,
  "usage": "Verify CLI syntax and request paths; interpret product outcomes via scoped observations without external skill dependencies",
  "conditions": {
    "product_form": "Agentic ES Serverless; dedicated agentices control plane",
    "version": "Product 9.99.0; API 2026-10-15; aliyun-cli-agentices 0.1.0; read back data-plane kernel separately",
    "region": "Scoped test observation (CLI signing region cn-hangzhou); verify official regions separately",
    "permission": "Proves only that specific configured account call; defer to official releases for GA RAM actions and resources",
    "status": "CLI tool contract and scoped test observations; not proof of multi-region GA or full feature deployment"
  }
}
```


<a id="prov-cli-get"></a>
### PROV-CLI-GET

```json source-record
{
  "id": "PROV-CLI-GET",
  "page_id": "PROV-CLI",
  "anchor": "prov-cli-get",
  "url": null,
  "origin": "aliyun-cli-agentices 0.1.0 help text and local preview with dummy credentials",
  "section": "agentices plugin 0.1.0 GetApp contract",
  "locator": "get-app --help and local preview; GET /openapi/agentic-es/instances/{appId}; app-id/detailed",
  "fetched_at": "2026-11-24T03:14:05.013270+00:00",
  "snapshot_sha256": "ad0f0134d1c0f1f7a8e9bbf0eff9122357cf66758f6006ba9b765c7b74905c7f",
  "section_sha256": "1ded56472b0fe8a9706a3912a67646f6781e34ae101979f078ac5fde0bf383aa",
  "source_kind": "user_designated_cli_contract",
  "authority": "user_designated_provisioning_tool",
  "scope": "Scoped Agentic ES GetApp contract; CLI syntax does not prove multi-region GA",
  "target_product_eligible": true,
  "usage": "Verify CLI syntax and request paths; interpret product outcomes via scoped observations without external skill dependencies",
  "conditions": {
    "product_form": "Agentic ES Serverless; dedicated agentices control plane",
    "version": "Product 9.99.0; API 2026-10-15; aliyun-cli-agentices 0.1.0; read back data-plane kernel separately",
    "region": "Scoped test observation (CLI signing region cn-hangzhou); verify official regions separately",
    "permission": "Proves only that specific configured account call; defer to official releases for GA RAM actions and resources",
    "status": "CLI tool contract and scoped test observations; not proof of multi-region GA or full feature deployment"
  }
}
```


<a id="prov-obs-dryrun"></a>
### PROV-OBS-DRYRUN

```json source-record
{
  "id": "PROV-OBS-DRYRUN",
  "page_id": "PROV-OBS",
  "anchor": "prov-obs-dryrun",
  "url": null,
  "origin": "Redacted receipts from authorized execution in a scoped test environment (read-only audit)",
  "section": "Authorized server-side validation and duplicate-name reconciliation observation",
  "locator": "service.response.result.instanceId and postcheck.totalCount/apps; zero formal apps existed after validation returned an ID",
  "fetched_at": "2026-11-24T03:14:05.250175+00:00",
  "snapshot_sha256": "eb42d6381fb9eda29ecd0ccf9fc2b5f33f1036a75bdecd04dc4ae6d12a81f167",
  "section_sha256": "09f6a9acb699443c38dee5e69d3e62dcfc26c03765d1c6ca50509b9d1969098a",
  "source_kind": "authorized_verification_observation",
  "authority": "user_authorized_environment_verification",
  "scope": "2026-11-24 single empty app in a scoped test environment; not a public contract or full-product guarantee",
  "target_product_eligible": true,
  "usage": "Retains request/response conditions for staged verification; does not prove pricing, SLAs, idempotency retention, or other data-plane features",
  "conditions": {
    "product_form": "Agentic ES Serverless; dedicated agentices control plane",
    "version": "Product 9.99.0; API 2026-10-15; aliyun-cli-agentices 0.1.0; read back data-plane kernel separately",
    "region": "Scoped test observation (CLI signing region cn-hangzhou); verify official regions separately",
    "permission": "Proves only that specific configured account call; defer to official releases for GA RAM actions and resources",
    "status": "CLI tool contract and scoped test observations; not proof of multi-region GA or full feature deployment"
  }
}
```


<a id="prov-obs-create"></a>
### PROV-OBS-CREATE

```json source-record
{
  "id": "PROV-OBS-CREATE",
  "page_id": "PROV-OBS",
  "anchor": "prov-obs-create",
  "url": null,
  "origin": "Redacted receipts from authorized execution in a scoped test environment (read-only audit)",
  "section": "Authorized single-app creation and ACTIVE readback observation",
  "locator": "request_plan fields, submitted.result, and detail.app; product/network/identity and INIT-to-ACTIVE readback",
  "fetched_at": "2026-11-24T03:23:53.603638+00:00",
  "snapshot_sha256": "eb42d6381fb9eda29ecd0ccf9fc2b5f33f1036a75bdecd04dc4ae6d12a81f167",
  "section_sha256": "87c811106caeebf37b841c6055d00454118d7c08d4547b574b607c3586c8d7bf",
  "source_kind": "authorized_verification_observation",
  "authority": "user_authorized_environment_verification",
  "scope": "2026-11-24 single empty app in a scoped test environment; not a public contract or full-product guarantee",
  "target_product_eligible": true,
  "usage": "Retains request/response conditions for staged verification; does not prove pricing, SLAs, idempotency retention, or other data-plane features",
  "conditions": {
    "product_form": "Agentic ES Serverless; dedicated agentices control plane",
    "version": "Product 9.99.0; API 2026-10-15; aliyun-cli-agentices 0.1.0; read back data-plane kernel separately",
    "region": "Scoped test observation (CLI signing region cn-hangzhou); verify official regions separately",
    "permission": "Proves only that specific configured account call; defer to official releases for GA RAM actions and resources",
    "status": "CLI tool contract and scoped test observations; not proof of multi-region GA or full feature deployment"
  }
}
```


<a id="prov-obs-data"></a>
### PROV-OBS-DATA

```json source-record
{
  "id": "PROV-OBS-DATA",
  "page_id": "PROV-OBS",
  "anchor": "prov-obs-data",
  "url": null,
  "origin": "Redacted receipts from authorized execution in a scoped test environment (read-only audit)",
  "section": "Authorized data-plane read-only response observation",
  "locator": "root.http_status/version and collections.http_status/collection_names; no Collections created or data indexed",
  "fetched_at": "2026-11-24T03:14:05.250423+00:00",
  "snapshot_sha256": "eb42d6381fb9eda29ecd0ccf9fc2b5f33f1036a75bdecd04dc4ae6d12a81f167",
  "section_sha256": "8bb3a25eacfc573779658f4edf7a2f2ed516362515301035f33dfed095aebea2",
  "source_kind": "authorized_verification_observation",
  "authority": "user_authorized_environment_verification",
  "scope": "2026-11-24 single empty app in a scoped test environment; not a public contract or full-product guarantee",
  "target_product_eligible": true,
  "usage": "Retains request/response conditions for staged verification; does not prove pricing, SLAs, idempotency retention, or other data-plane features",
  "conditions": {
    "product_form": "Agentic ES Serverless; dedicated agentices control plane",
    "version": "Product 9.99.0; API 2026-10-15; aliyun-cli-agentices 0.1.0; read back data-plane kernel separately",
    "region": "Scoped test observation (CLI signing region cn-hangzhou); verify official regions separately",
    "permission": "Proves only that specific configured account call; defer to official releases for GA RAM actions and resources",
    "status": "CLI tool contract and scoped test observations; not proof of multi-region GA or full feature deployment"
  }
}
```


<a id="ep-user-registry-20261124"></a>
### EP-USER-REGISTRY-20261124

```json source-record
{
  "id": "EP-USER-REGISTRY-20261124",
  "page_id": "EP-USER-REGISTRY",
  "anchor": "ep-user-registry-20261124",
  "url": null,
  "origin": "Official Control-Plane Endpoint Registry (Six Official Regions)",
  "section": "Six official regional control-plane endpoints",
  "locator": "Six official regions from the control-plane endpoint registry",
  "fetched_at": "2026-11-24T07:11:59.200553+00:00",
  "snapshot_sha256": "d37ddb661c7ed55a8e82daf7635d0e9026f4028448d8d7385985905eb8d91ae7",
  "source_kind": "user_provided_endpoint_registry",
  "authority": "official_endpoint_registry",
  "scope": {
    "product": "Agentic ES agentices control plane",
    "evidence": "official regional endpoint registry",
    "purpose": "region_endpoint_network_metadata_only"
  },
  "target_product_eligible": false,
  "usage": "Used solely to select target Region, Endpoint, and registry network metadata; does not prove permissions, API version, pricing, readiness, or per-region creation success",
  "conditions": {
    "product_form": "Dedicated agentices control-plane endpoint registry metadata",
    "version": "Registry metadata does not specify API or product version",
    "region": "Six official regions (Singapore, Shenzhen, Hangzhou, Chengdu, Shanghai, Beijing); follow the per-row table",
    "permission": "Registry metadata does not prove current account permissions or connectivity",
    "status": "Rows marked Released in registry; not individually probed or verified via live creation"
  }
}
```


<a id="doc-index"></a>
### DOC-INDEX

```json source-record
{
  "id": "DOC-INDEX",
  "page_id": "DOC-README",
  "anchor": "doc-index",
  "url": null,
  "doc_topic": "README",
  "section": "Agentic ES Documentation Index",
  "locator": "Baseline lines 1-26; Agentic ES Documentation Index",
  "fetched_at": "2026-12-02T07:26:59.835685+00:00",
  "snapshot_sha256": "96ecab05bd1450e445ebba237f638f21f3d2506f6c2d0d7d09bb962819dde281",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "Agentic ES Documentation Index",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "96ecab05bd1450e445ebba237f638f21f3d2506f6c2d0d7d09bb962819dde281"
}
```


<a id="doc-overview-model"></a>
### DOC-OVERVIEW-MODEL

```json source-record
{
  "id": "DOC-OVERVIEW-MODEL",
  "page_id": "DOC-OVERVIEW",
  "anchor": "doc-overview-model",
  "url": null,
  "doc_topic": "overview",
  "section": "1. Core Concepts and Data Organization",
  "locator": "Baseline lines 13-34; 1. Core Concepts and Data Organization",
  "fetched_at": "2026-12-02T07:27:01.935856+00:00",
  "snapshot_sha256": "0890d65c2b211df43cbd379f91d2db0eb13d50327fc1ef80f0401c323413d575",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "1. Core Concepts and Data Organization",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "d72ff6b84d0668448760c73524c42778409b3317fda97a5c1f400925fc32764c"
}
```


<a id="doc-overview-isolation"></a>
### DOC-OVERVIEW-ISOLATION

```json source-record
{
  "id": "DOC-OVERVIEW-ISOLATION",
  "page_id": "DOC-OVERVIEW",
  "anchor": "doc-overview-isolation",
  "url": null,
  "doc_topic": "overview",
  "section": "How Data Is Organized and Isolated",
  "locator": "Baseline lines 24-34; How Data Is Organized and Isolated",
  "fetched_at": "2026-12-02T07:27:01.935856+00:00",
  "snapshot_sha256": "0890d65c2b211df43cbd379f91d2db0eb13d50327fc1ef80f0401c323413d575",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "How Data Is Organized and Isolated",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "6da38e89ce834763f6f35d6a123bfde0a4a583c73b9619f425a45c020af16954"
}
```


<a id="doc-overview-flow"></a>
### DOC-OVERVIEW-FLOW

```json source-record
{
  "id": "DOC-OVERVIEW-FLOW",
  "page_id": "DOC-OVERVIEW",
  "anchor": "doc-overview-flow",
  "url": null,
  "doc_topic": "overview",
  "section": "2. Architecture: Storage-Compute Separation and Read/Write Flow",
  "locator": "Baseline lines 35-74; 2. Architecture: Storage-Compute Separation and Read/Write Flow",
  "fetched_at": "2026-12-02T07:27:01.935856+00:00",
  "snapshot_sha256": "0890d65c2b211df43cbd379f91d2db0eb13d50327fc1ef80f0401c323413d575",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "2. Architecture: Storage-Compute Separation and Read/Write Flow",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "e1040be36c1f18fc0c622368143a14d14abdea66ccd997ad09fc236774745519"
}
```


<a id="doc-overview-visibility"></a>
### DOC-OVERVIEW-VISIBILITY

```json source-record
{
  "id": "DOC-OVERVIEW-VISIBILITY",
  "page_id": "DOC-OVERVIEW",
  "anchor": "doc-overview-visibility",
  "url": null,
  "doc_topic": "overview",
  "section": "Write Flow and Data Visibility",
  "locator": "Baseline lines 49-61; Write Flow and Data Visibility",
  "fetched_at": "2026-12-02T07:27:01.935856+00:00",
  "snapshot_sha256": "0890d65c2b211df43cbd379f91d2db0eb13d50327fc1ef80f0401c323413d575",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "Write Flow and Data Visibility",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "b26aea6003d0f3dfe5ff5fc59c2aa46abee08c8067953e1e8c6370f31045d4bd"
}
```


<a id="doc-overview-compare"></a>
### DOC-OVERVIEW-COMPARE

```json source-record
{
  "id": "DOC-OVERVIEW-COMPARE",
  "page_id": "DOC-OVERVIEW",
  "anchor": "doc-overview-compare",
  "url": null,
  "doc_topic": "overview",
  "section": "3. Use Cases and Edition Selection",
  "locator": "Baseline lines 75-90; 3. Use Cases and Edition Selection",
  "fetched_at": "2026-12-02T07:27:01.935856+00:00",
  "snapshot_sha256": "0890d65c2b211df43cbd379f91d2db0eb13d50327fc1ef80f0401c323413d575",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "3. Use Cases and Edition Selection",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "bd4175d2d6faa7447f0176fb3c26900dd1264697da7ea37bb50c6e0aee9b874f"
}
```


<a id="doc-collection-plan"></a>
### DOC-COLLECTION-PLAN

```json source-record
{
  "id": "DOC-COLLECTION-PLAN",
  "page_id": "DOC-COLLECTION-SLICE",
  "anchor": "doc-collection-plan",
  "url": null,
  "doc_topic": "collection-slice",
  "section": "1. Planning Collections and Slices",
  "locator": "Baseline lines 10-19; 1. Planning Collections and Slices",
  "fetched_at": "2026-12-02T07:26:59.890528+00:00",
  "snapshot_sha256": "3a77335beb5728038712638f4f91879565caf858c101875a2aee9b69886e65e9",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "1. Planning Collections and Slices",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "e9e3a6780277a0a727799872cf1bccad1529b0be8b7faa0bb394621e9edfced9"
}
```


<a id="doc-collection-config"></a>
### DOC-COLLECTION-CONFIG

```json source-record
{
  "id": "DOC-COLLECTION-CONFIG",
  "page_id": "DOC-COLLECTION-SLICE",
  "anchor": "doc-collection-config",
  "url": null,
  "doc_topic": "collection-slice",
  "section": "2. Create and Update Collection Configuration",
  "locator": "Baseline lines 20-29; 2. Create and Update Collection Configuration",
  "fetched_at": "2026-12-02T07:26:59.890528+00:00",
  "snapshot_sha256": "3a77335beb5728038712638f4f91879565caf858c101875a2aee9b69886e65e9",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "2. Create and Update Collection Configuration",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "1c49e7a5138be95818dc943b80e0842b8a9cb0d9f435ee5ef0eadc1c6f628bf6"
}
```


<a id="doc-collection-auto"></a>
### DOC-COLLECTION-AUTO

```json source-record
{
  "id": "DOC-COLLECTION-AUTO",
  "page_id": "DOC-COLLECTION-SLICE",
  "anchor": "doc-collection-auto",
  "url": null,
  "doc_topic": "collection-slice",
  "section": "Recommended: Auto-Create on Write (`auto_create_slice: true`)",
  "locator": "Baseline lines 32-38; Recommended: Auto-Create on Write (`auto_create_slice: true`)",
  "fetched_at": "2026-12-02T07:26:59.890528+00:00",
  "snapshot_sha256": "3a77335beb5728038712638f4f91879565caf858c101875a2aee9b69886e65e9",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "Recommended: Auto-Create on Write (`auto_create_slice: true`)",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "f6e41d8e478e4ab30d61ef920f8c9f2a8d608d3f09bc0be580b2420414318d14"
}
```


<a id="doc-collection-register"></a>
### DOC-COLLECTION-REGISTER

```json source-record
{
  "id": "DOC-COLLECTION-REGISTER",
  "page_id": "DOC-COLLECTION-SLICE",
  "anchor": "doc-collection-register",
  "url": null,
  "doc_topic": "collection-slice",
  "section": "Optional: Pre-Register Slices",
  "locator": "Baseline lines 39-172; Optional: Pre-Register Slices",
  "fetched_at": "2026-12-02T07:26:59.890528+00:00",
  "snapshot_sha256": "3a77335beb5728038712638f4f91879565caf858c101875a2aee9b69886e65e9",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "Optional: Pre-Register Slices",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "447b6e3151c92fc7839ff2e76cdbf7aaa05646abf3346e79bac3c74c874f50a8"
}
```


<a id="doc-slice-list"></a>
### DOC-SLICE-LIST

```json source-record
{
  "id": "DOC-SLICE-LIST",
  "page_id": "DOC-COLLECTION-SLICE",
  "anchor": "doc-slice-list",
  "url": null,
  "doc_topic": "collection-slice",
  "section": "4. Inspect and Delete Slices",
  "locator": "Baseline lines 232-367; 4. Inspect and Delete Slices",
  "fetched_at": "2026-12-02T07:26:59.890528+00:00",
  "snapshot_sha256": "3a77335beb5728038712638f4f91879565caf858c101875a2aee9b69886e65e9",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "4. Inspect and Delete Slices",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "ad363059fa24e6b977161176fc180dc826df41c3455a8b87574b04b88a6e9e0b"
}
```


<a id="doc-default-create"></a>
### DOC-DEFAULT-CREATE

```json source-record
{
  "id": "DOC-DEFAULT-CREATE",
  "page_id": "DOC-FEATURES-DEFAULT-SLICE",
  "anchor": "doc-default-create",
  "url": null,
  "doc_topic": "features/default-slice",
  "section": "2. Create a Collection with `default_slice`",
  "locator": "Baseline lines 23-156; 2. Create a Collection with `default_slice`",
  "fetched_at": "2026-12-02T07:27:00.631424+00:00",
  "snapshot_sha256": "546dde865d0607b58200db2bf5794e5a889da0bc23af1c2ceeb0994379053167",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "2. Create a Collection with `default_slice`",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "1eacc9907c3ac40f094bbbd362598864654fd9837366cca1da5ed2891da2fce4"
}
```


<a id="doc-default-binding"></a>
### DOC-DEFAULT-BINDING

```json source-record
{
  "id": "DOC-DEFAULT-BINDING",
  "page_id": "DOC-FEATURES-DEFAULT-SLICE",
  "anchor": "doc-default-binding",
  "url": null,
  "doc_topic": "features/default-slice",
  "section": "5. Update and Delete Cautions",
  "locator": "Baseline lines 347-355; 5. Update and Delete Cautions",
  "fetched_at": "2026-12-02T07:27:00.631424+00:00",
  "snapshot_sha256": "546dde865d0607b58200db2bf5794e5a889da0bc23af1c2ceeb0994379053167",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "5. Update and Delete Cautions",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "3f5e4ed4f56b1454ac07f442517c557e03afb39772a5955c725d9c2f4288bf68"
}
```


<a id="doc-warm-api"></a>
### DOC-WARM-API

```json source-record
{
  "id": "DOC-WARM-API",
  "page_id": "DOC-FEATURES-CACHE-PREWARMING",
  "anchor": "doc-warm-api",
  "url": null,
  "doc_topic": "features/cache-prewarming",
  "section": "2. Run Cache Prewarming (`_warm_slice`)",
  "locator": "Baseline lines 23-102; 2. Run Cache Prewarming (`_warm_slice`)",
  "fetched_at": "2026-12-02T07:27:00.556549+00:00",
  "snapshot_sha256": "399bcf6d4ffdb6451275dbc551d1e9d8b013f76ded6cf8ac57c74de7b6480201",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "2. Run Cache Prewarming (`_warm_slice`)",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "afa575c1c79166e2d270c05d9a8a6f3d572bbedc6b6305f7c893cc5d929ee72f"
}
```


<a id="doc-warm-cautions"></a>
### DOC-WARM-CAUTIONS

```json source-record
{
  "id": "DOC-WARM-CAUTIONS",
  "page_id": "DOC-FEATURES-CACHE-PREWARMING",
  "anchor": "doc-warm-cautions",
  "url": null,
  "doc_topic": "features/cache-prewarming",
  "section": "3. Usage Cautions",
  "locator": "Baseline lines 103-111; 3. Usage Cautions",
  "fetched_at": "2026-12-02T07:27:00.556549+00:00",
  "snapshot_sha256": "399bcf6d4ffdb6451275dbc551d1e9d8b013f76ded6cf8ac57c74de7b6480201",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "3. Usage Cautions",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "66dffce659115990897dc4f40fc35fd0312b7e8ab69a8660cdafecef57cbcf40"
}
```


<a id="doc-copy-scope"></a>
### DOC-COPY-SCOPE

```json source-record
{
  "id": "DOC-COPY-SCOPE",
  "page_id": "DOC-FEATURES-COPY-SLICE",
  "anchor": "doc-copy-scope",
  "url": null,
  "doc_topic": "features/copy-slice",
  "section": "1. Use Cases and Core Prerequisites",
  "locator": "Baseline lines 9-18; 1. Use Cases and Core Prerequisites",
  "fetched_at": "2026-12-02T07:27:00.479797+00:00",
  "snapshot_sha256": "a4701e39fec00cc7423bec9ee9622e581b98be8bb1a6620435898249105487c9",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "1. Use Cases and Core Prerequisites",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "3f67c8e515fa2b730380557f92c5f86a0c283b779c8f0fef1c08505a1c5ba1ed"
}
```


<a id="doc-copy-status"></a>
### DOC-COPY-STATUS

```json source-record
{
  "id": "DOC-COPY-STATUS",
  "page_id": "DOC-FEATURES-COPY-SLICE",
  "anchor": "doc-copy-status",
  "url": null,
  "doc_topic": "features/copy-slice",
  "section": "2. API Parameters and Job States",
  "locator": "Baseline lines 19-42; 2. API Parameters and Job States",
  "fetched_at": "2026-12-02T07:27:00.479797+00:00",
  "snapshot_sha256": "a4701e39fec00cc7423bec9ee9622e581b98be8bb1a6620435898249105487c9",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "2. API Parameters and Job States",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "3cd3da86d67972b6ae7eba86dc9ec590d9cd94a7d0e5259209c5d44d31522222"
}
```


<a id="doc-copy-conflict"></a>
### DOC-COPY-CONFLICT

```json source-record
{
  "id": "DOC-COPY-CONFLICT",
  "page_id": "DOC-FEATURES-COPY-SLICE",
  "anchor": "doc-copy-conflict",
  "url": null,
  "doc_topic": "features/copy-slice",
  "section": "4. Conflict Handling and Deletion Cautions",
  "locator": "Baseline lines 236-244; 4. Conflict Handling and Deletion Cautions",
  "fetched_at": "2026-12-02T07:27:00.479797+00:00",
  "snapshot_sha256": "a4701e39fec00cc7423bec9ee9622e581b98be8bb1a6620435898249105487c9",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "4. Conflict Handling and Deletion Cautions",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "2b27fb94582ba00715a4e5e3cee31a78d5579b797126c6bfe1651c0d82ef36ca"
}
```


<a id="doc-flattened-model"></a>
### DOC-FLATTENED-MODEL

```json source-record
{
  "id": "DOC-FLATTENED-MODEL",
  "page_id": "DOC-FEATURES-FLATTENED",
  "anchor": "doc-flattened-model",
  "url": null,
  "doc_topic": "features/flattened",
  "section": "1. What Is `flattened`? (Concrete Example)",
  "locator": "Baseline lines 9-59; 1. What Is `flattened`? (Concrete Example)",
  "fetched_at": "2026-12-02T07:27:01.132004+00:00",
  "snapshot_sha256": "9c2a3e4e8464acc9b0445e918758cc8b7697b67dedfccd19612a3c37c0a538b5",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "1. What Is `flattened`? (Concrete Example)",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "e994046446deff109c14f8553ee8ed05c30d72911f88dba4b647a07d67a1892d"
}
```


<a id="doc-flattened-queries"></a>
### DOC-FLATTENED-QUERIES

```json source-record
{
  "id": "DOC-FLATTENED-QUERIES",
  "page_id": "DOC-FEATURES-FLATTENED",
  "anchor": "doc-flattened-queries",
  "url": null,
  "doc_topic": "features/flattened",
  "section": "2. Supported Queries and Limits vs Standard Fields",
  "locator": "Baseline lines 60-97; 2. Supported Queries and Limits vs Standard Fields",
  "fetched_at": "2026-12-02T07:27:01.132004+00:00",
  "snapshot_sha256": "9c2a3e4e8464acc9b0445e918758cc8b7697b67dedfccd19612a3c37c0a538b5",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "2. Supported Queries and Limits vs Standard Fields",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "b137483f5b95080b2db65503795b59df0e6a4f3eb176a22b8f3d2b3253bf7048"
}
```


<a id="doc-flattened-choice"></a>
### DOC-FLATTENED-CHOICE

```json source-record
{
  "id": "DOC-FLATTENED-CHOICE",
  "page_id": "DOC-FEATURES-FLATTENED",
  "anchor": "doc-flattened-choice",
  "url": null,
  "doc_topic": "features/flattened",
  "section": "Full-Text, Numeric Range, or Fuzzy Search Needs (Field Selection Guide)",
  "locator": "Baseline lines 81-97; Full-Text, Numeric Range, or Fuzzy Search Needs (Field Selection Guide)",
  "fetched_at": "2026-12-02T07:27:01.132004+00:00",
  "snapshot_sha256": "9c2a3e4e8464acc9b0445e918758cc8b7697b67dedfccd19612a3c37c0a538b5",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "Full-Text, Numeric Range, or Fuzzy Search Needs (Field Selection Guide)",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "dff4b0cd9d1bf05f63e262a62991e434d38c429c7ca23d8225cefc3d493d089e"
}
```


<a id="doc-flattened-cautions"></a>
### DOC-FLATTENED-CAUTIONS

```json source-record
{
  "id": "DOC-FLATTENED-CAUTIONS",
  "page_id": "DOC-FEATURES-FLATTENED",
  "anchor": "doc-flattened-cautions",
  "url": null,
  "doc_topic": "features/flattened",
  "section": "4. Usage Cautions",
  "locator": "Baseline lines 672-683; 4. Usage Cautions",
  "fetched_at": "2026-12-02T07:27:01.132004+00:00",
  "snapshot_sha256": "9c2a3e4e8464acc9b0445e918758cc8b7697b67dedfccd19612a3c37c0a538b5",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "4. Usage Cautions",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "10c1001b867ef61cf284840b900f5b6b65fa964062f102222e892b7ffb1cf09a"
}
```


<a id="doc-diskbbq-mapping"></a>
### DOC-DISKBBQ-MAPPING

```json source-record
{
  "id": "DOC-DISKBBQ-MAPPING",
  "page_id": "DOC-FEATURES-DISKBBQ-TUNING",
  "anchor": "doc-diskbbq-mapping",
  "url": null,
  "doc_topic": "features/diskbbq-tuning",
  "section": "3. Configure Defaults in Collection Mapping",
  "locator": "Baseline lines 159-179; 3. Configure Defaults in Collection Mapping",
  "fetched_at": "2026-12-02T07:27:00.638026+00:00",
  "snapshot_sha256": "8e4c25b8de56f3fdeacf887098e0c1d6318096cd05b9c64aaaf9cfb439fb2a70",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "3. Configure Defaults in Collection Mapping",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "17c874ece34cb4f674e4256dbc319172a48104748bb5a4b65bd22e182f9e83d2"
}
```


<a id="doc-rrf-request"></a>
### DOC-RRF-REQUEST

```json source-record
{
  "id": "DOC-RRF-REQUEST",
  "page_id": "DOC-FEATURES-HYBRID-RRF",
  "anchor": "doc-rrf-request",
  "url": null,
  "doc_topic": "features/hybrid-rrf",
  "section": "2. Run Full-Text + Vector Hybrid Search",
  "locator": "Baseline lines 34-232; 2. Run Full-Text + Vector Hybrid Search",
  "fetched_at": "2026-12-02T07:27:01.326828+00:00",
  "snapshot_sha256": "2599a566aa41738901868a18cb6551fd4c75360671a3f5315a8ce1a94d3e93fe",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "2. Run Full-Text + Vector Hybrid Search",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "0d35400a5dc8431537628d43010bdf5ab7724aa9a89750a0db060500463f3e8b"
}
```


<a id="doc-rrf-parameters"></a>
### DOC-RRF-PARAMETERS

```json source-record
{
  "id": "DOC-RRF-PARAMETERS",
  "page_id": "DOC-FEATURES-HYBRID-RRF",
  "anchor": "doc-rrf-parameters",
  "url": null,
  "doc_topic": "features/hybrid-rrf",
  "section": "3. Key Parameters and Combined Usage",
  "locator": "Baseline lines 233-243; 3. Key Parameters and Combined Usage",
  "fetched_at": "2026-12-02T07:27:01.326828+00:00",
  "snapshot_sha256": "2599a566aa41738901868a18cb6551fd4c75360671a3f5315a8ce1a94d3e93fe",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "3. Key Parameters and Combined Usage",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "a09a6c678c878c033d38fd37798090fafee620888c78c898263fca28320c41f5"
}
```


<a id="doc-wildcard-choice"></a>
### DOC-WILDCARD-CHOICE

```json source-record
{
  "id": "DOC-WILDCARD-CHOICE",
  "page_id": "DOC-FEATURES-WILDCARD-SEARCH",
  "anchor": "doc-wildcard-choice",
  "url": null,
  "doc_topic": "features/wildcard-search",
  "section": "1. Why Dedicated Indexed Fields Are Required",
  "locator": "Baseline lines 7-21; 1. Why Dedicated Indexed Fields Are Required",
  "fetched_at": "2026-12-02T07:27:01.293344+00:00",
  "snapshot_sha256": "c6e8e52edc8dff5535fcddb9dcb077dbf6be7a0369a2536049eb245dfbf9be92",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "1. Why Dedicated Indexed Fields Are Required",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "051320fd75a8dd7b6ad58c4ba8236408531670ed6d1691196bbab2f34e3b06ad"
}
```


<a id="doc-wildcard-example"></a>
### DOC-WILDCARD-EXAMPLE

```json source-record
{
  "id": "DOC-WILDCARD-EXAMPLE",
  "page_id": "DOC-FEATURES-WILDCARD-SEARCH",
  "anchor": "doc-wildcard-example",
  "url": null,
  "doc_topic": "features/wildcard-search",
  "section": "2. End-to-End Example: Create, Index, and Query by Scenario",
  "locator": "Baseline lines 22-89; 2. End-to-End Example: Create, Index, and Query by Scenario",
  "fetched_at": "2026-12-02T07:27:01.293344+00:00",
  "snapshot_sha256": "c6e8e52edc8dff5535fcddb9dcb077dbf6be7a0369a2536049eb245dfbf9be92",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "2. End-to-End Example: Create, Index, and Query by Scenario",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "ec799ea1be63cdeb48eba42ec356fd495014d3a2954952af2b9112db268e7160"
}
```


<a id="doc-write-client"></a>
### DOC-WRITE-CLIENT

```json source-record
{
  "id": "DOC-WRITE-CLIENT",
  "page_id": "DOC-WRITE-AND-SDK",
  "anchor": "doc-write-client",
  "url": null,
  "doc_topic": "write-and-sdk",
  "section": "1. Official Client Integration and Connection Pool Best Practices",
  "locator": "Baseline lines 5-451; 1. Official Client Integration and Connection Pool Best Practices",
  "fetched_at": "2026-12-02T07:27:02.092579+00:00",
  "snapshot_sha256": "37adea0d07d6eca0f6866227ee8c0c98d251a8d036af6b3b5e925a7189b47e6f",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "1. Official Client Integration and Connection Pool Best Practices",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "2f85e5f9bf7308a28d8487dfde0e71da7e68394fd49fb764c5162a24912c8e6e"
}
```


<a id="doc-client-config"></a>
### DOC-CLIENT-CONFIG

```json source-record
{
  "id": "DOC-CLIENT-CONFIG",
  "page_id": "DOC-WRITE-AND-SDK",
  "anchor": "doc-client-config",
  "url": null,
  "doc_topic": "write-and-sdk",
  "section": "Per-Language Client Core Configuration Quick Reference",
  "locator": "Baseline lines 193-200; Per-Language Client Core Configuration Quick Reference",
  "fetched_at": "2026-12-02T07:27:02.092579+00:00",
  "snapshot_sha256": "37adea0d07d6eca0f6866227ee8c0c98d251a8d036af6b3b5e925a7189b47e6f",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "Per-Language Client Core Configuration Quick Reference",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "9a92def4600c3fd8a707fd8e1dbf8db4ae2aa9df57d9d033be2f99bddc373662"
}
```


<a id="doc-client-isolation"></a>
### DOC-CLIENT-ISOLATION

```json source-record
{
  "id": "DOC-CLIENT-ISOLATION",
  "page_id": "DOC-WRITE-AND-SDK",
  "anchor": "doc-client-isolation",
  "url": null,
  "doc_topic": "write-and-sdk",
  "section": "Read/Write Isolation and Slow-Query Starvation Prevention (Required for High Concurrency)",
  "locator": "Baseline lines 201-451; Read/Write Isolation and Slow-Query Starvation Prevention (Required for High Concurrency)",
  "fetched_at": "2026-12-02T07:27:02.092579+00:00",
  "snapshot_sha256": "37adea0d07d6eca0f6866227ee8c0c98d251a8d036af6b3b5e925a7189b47e6f",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "Read/Write Isolation and Slow-Query Starvation Prevention (Required for High Concurrency)",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "a9316e1f47bcb082b0b73c2134669f122f5e3a17ae33948124465e0397c82726"
}
```


<a id="doc-write-routing"></a>
### DOC-WRITE-ROUTING

```json source-record
{
  "id": "DOC-WRITE-ROUTING",
  "page_id": "DOC-WRITE-AND-SDK",
  "anchor": "doc-write-routing",
  "url": null,
  "doc_topic": "write-and-sdk",
  "section": "2. `_slice` Routing Parameter Placement Reference",
  "locator": "Baseline lines 452-466; 2. `_slice` Routing Parameter Placement Reference",
  "fetched_at": "2026-12-02T07:27:02.092579+00:00",
  "snapshot_sha256": "37adea0d07d6eca0f6866227ee8c0c98d251a8d036af6b3b5e925a7189b47e6f",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "2. `_slice` Routing Parameter Placement Reference",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "2378b145580de85c11e3669aad3cc0895cc1f020c29f137ab4d697e1b59ab041"
}
```


<a id="doc-write-bulk"></a>
### DOC-WRITE-BULK

```json source-record
{
  "id": "DOC-WRITE-BULK",
  "page_id": "DOC-WRITE-AND-SDK",
  "anchor": "doc-write-bulk",
  "url": null,
  "doc_topic": "write-and-sdk",
  "section": "3. Sustained Bulk Writes and Concurrency Control",
  "locator": "Baseline lines 467-731; 3. Sustained Bulk Writes and Concurrency Control",
  "fetched_at": "2026-12-02T07:27:02.092579+00:00",
  "snapshot_sha256": "37adea0d07d6eca0f6866227ee8c0c98d251a8d036af6b3b5e925a7189b47e6f",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "3. Sustained Bulk Writes and Concurrency Control",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "53f9720553dd36843b77d12f7e6b45697ced74b01aeeebbd6c8238ba80697810"
}
```


<a id="doc-write-example"></a>
### DOC-WRITE-EXAMPLE

```json source-record
{
  "id": "DOC-WRITE-EXAMPLE",
  "page_id": "DOC-WRITE-AND-SDK",
  "anchor": "doc-write-example",
  "url": null,
  "doc_topic": "write-and-sdk",
  "section": "4. Complete Runnable Example (Create, Bulk, Get by ID, Search)",
  "locator": "Baseline lines 732-1162; 4. Complete Runnable Example (Create, Bulk, Get by ID, Search)",
  "fetched_at": "2026-12-02T07:27:02.092579+00:00",
  "snapshot_sha256": "37adea0d07d6eca0f6866227ee8c0c98d251a8d036af6b3b5e925a7189b47e6f",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "4. Complete Runnable Example (Create, Bulk, Get by ID, Search)",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "3f276d872c79a069abef6bd9ac99f59813496b4b3b8779f281f07d1718a912ed"
}
```


<a id="doc-write-tasks"></a>
### DOC-WRITE-TASKS

```json source-record
{
  "id": "DOC-WRITE-TASKS",
  "page_id": "DOC-WRITE-AND-SDK",
  "anchor": "doc-write-tasks",
  "url": null,
  "doc_topic": "write-and-sdk",
  "section": "5. Refresh (`refresh`) and Background Async Tasks (`_tasks`)",
  "locator": "Baseline lines 1163-1169; 5. Refresh (`refresh`) and Background Async Tasks (`_tasks`)",
  "fetched_at": "2026-12-02T07:27:02.092579+00:00",
  "snapshot_sha256": "37adea0d07d6eca0f6866227ee8c0c98d251a8d036af6b3b5e925a7189b47e6f",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "5. Refresh (`refresh`) and Background Async Tasks (`_tasks`)",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "35ca515c1713e4e99881396668a619e25b18ee9d6ddcf0a3ec58d005b5779b49"
}
```


<a id="doc-write-results"></a>
### DOC-WRITE-RESULTS

```json source-record
{
  "id": "DOC-WRITE-RESULTS",
  "page_id": "DOC-WRITE-AND-SDK",
  "anchor": "doc-write-results",
  "url": null,
  "doc_topic": "write-and-sdk",
  "section": "6. Response Completeness Checklist",
  "locator": "Baseline lines 1170-1185; 6. Response Completeness Checklist",
  "fetched_at": "2026-12-02T07:27:02.092579+00:00",
  "snapshot_sha256": "37adea0d07d6eca0f6866227ee8c0c98d251a8d036af6b3b5e925a7189b47e6f",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "6. Response Completeness Checklist",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "09b7a65503e25a31677cb7543660ced3793a68e329c57276c61bdd2a6629bf3e"
}
```


<a id="doc-search-choice"></a>
### DOC-SEARCH-CHOICE

```json source-record
{
  "id": "DOC-SEARCH-CHOICE",
  "page_id": "DOC-SEARCH-GUIDE",
  "anchor": "doc-search-choice",
  "url": null,
  "doc_topic": "search-guide",
  "section": "1. Choosing Among the Five Search Methods (Quick Guide)",
  "locator": "Baseline lines 14-27; 1. Choosing Among the Five Search Methods (Quick Guide)",
  "fetched_at": "2026-12-02T07:27:02.152474+00:00",
  "snapshot_sha256": "a2b46ec1de7715a3e59bdc4fa5b6efc48f88eb0d7186100cef81bc528b0484d4",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "1. Choosing Among the Five Search Methods (Quick Guide)",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "ae9a459b84aae24f3a854cb712983cb34524df00ace5f26a9d9f75fa311a93d9"
}
```


<a id="doc-search-scope"></a>
### DOC-SEARCH-SCOPE

```json source-record
{
  "id": "DOC-SEARCH-SCOPE",
  "page_id": "DOC-SEARCH-GUIDE",
  "anchor": "doc-search-scope",
  "url": null,
  "doc_topic": "search-guide",
  "section": "2. Specify Query Scope (Single and Multi-Slice)",
  "locator": "Baseline lines 28-105; 2. Specify Query Scope (Single and Multi-Slice)",
  "fetched_at": "2026-12-02T07:27:02.152474+00:00",
  "snapshot_sha256": "a2b46ec1de7715a3e59bdc4fa5b6efc48f88eb0d7186100cef81bc528b0484d4",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "2. Specify Query Scope (Single and Multi-Slice)",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "c40eacd51379b4ff8bcb32e75c08d2bbe59c4645b96705cc69d269433b824a8d"
}
```


<a id="doc-search-knn"></a>
### DOC-SEARCH-KNN

```json source-record
{
  "id": "DOC-SEARCH-KNN",
  "page_id": "DOC-SEARCH-GUIDE",
  "anchor": "doc-search-knn",
  "url": null,
  "doc_topic": "search-guide",
  "section": "3. Filtered Vector KNN Search",
  "locator": "Baseline lines 106-225; 3. Filtered Vector KNN Search",
  "fetched_at": "2026-12-02T07:27:02.152474+00:00",
  "snapshot_sha256": "a2b46ec1de7715a3e59bdc4fa5b6efc48f88eb0d7186100cef81bc528b0484d4",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "3. Filtered Vector KNN Search",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "06cc7eb9a8b6801d8fbb579edba058bded0ba40287188eabfacad41f00213929"
}
```


<a id="doc-search-groups"></a>
### DOC-SEARCH-GROUPS

```json source-record
{
  "id": "DOC-SEARCH-GROUPS",
  "page_id": "DOC-SEARCH-GUIDE",
  "anchor": "doc-search-groups",
  "url": null,
  "doc_topic": "search-guide",
  "section": "4. Aggregations, Deep Pagination, and Multi-Search (MSearch)",
  "locator": "Baseline lines 226-735; 4. Aggregations, Deep Pagination, and Multi-Search (MSearch)",
  "fetched_at": "2026-12-02T07:27:02.152474+00:00",
  "snapshot_sha256": "a2b46ec1de7715a3e59bdc4fa5b6efc48f88eb0d7186100cef81bc528b0484d4",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "4. Aggregations, Deep Pagination, and Multi-Search (MSearch)",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "e9c83192b144197ddf23642901980fc0f53fdd4ad52533af123f24ffb7609e2a"
}
```


<a id="doc-search-paging"></a>
### DOC-SEARCH-PAGING

```json source-record
{
  "id": "DOC-SEARCH-PAGING",
  "page_id": "DOC-SEARCH-GUIDE",
  "anchor": "doc-search-paging",
  "url": null,
  "doc_topic": "search-guide",
  "section": "4.2 Pagination and Bulk Export (`search_after` / `Scroll`)",
  "locator": "Baseline lines 305-635; 4.2 Pagination and Bulk Export (`search_after` / `Scroll`)",
  "fetched_at": "2026-12-02T07:27:02.152474+00:00",
  "snapshot_sha256": "a2b46ec1de7715a3e59bdc4fa5b6efc48f88eb0d7186100cef81bc528b0484d4",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "4.2 Pagination and Bulk Export (`search_after` / `Scroll`)",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "04a636c03888cfa37049c8c6307169b484172d82d9e83782edab3cfbd994483d"
}
```


<a id="doc-search-msearch"></a>
### DOC-SEARCH-MSEARCH

```json source-record
{
  "id": "DOC-SEARCH-MSEARCH",
  "page_id": "DOC-SEARCH-GUIDE",
  "anchor": "doc-search-msearch",
  "url": null,
  "doc_topic": "search-guide",
  "section": "4.3 Batch Multiple Queries in One Request (`_msearch`)",
  "locator": "Baseline lines 636-735; 4.3 Batch Multiple Queries in One Request (`_msearch`)",
  "fetched_at": "2026-12-02T07:27:02.152474+00:00",
  "snapshot_sha256": "a2b46ec1de7715a3e59bdc4fa5b6efc48f88eb0d7186100cef81bc528b0484d4",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "4.3 Batch Multiple Queries in One Request (`_msearch`)",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "bd6ce5ea56f272a10e4b6e6ae4625ad66bf593c39a67acb4df7719046f9cb797"
}
```


<a id="doc-search-template"></a>
### DOC-SEARCH-TEMPLATE

```json source-record
{
  "id": "DOC-SEARCH-TEMPLATE",
  "page_id": "DOC-SEARCH-GUIDE",
  "anchor": "doc-search-template",
  "url": null,
  "doc_topic": "search-guide",
  "section": "5. Parameterized Search Templates (Mustache)",
  "locator": "Baseline lines 736-768; 5. Parameterized Search Templates (Mustache)",
  "fetched_at": "2026-12-02T07:27:02.152474+00:00",
  "snapshot_sha256": "a2b46ec1de7715a3e59bdc4fa5b6efc48f88eb0d7186100cef81bc528b0484d4",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "5. Parameterized Search Templates (Mustache)",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "776304454048b26c226e8cdedcb234e4e0a7161ddb24436b6572d1baa0aea9ec"
}
```


<a id="doc-migration-process"></a>
### DOC-MIGRATION-PROCESS

```json source-record
{
  "id": "DOC-MIGRATION-PROCESS",
  "page_id": "DOC-MIGRATION-FAQ",
  "anchor": "doc-migration-process",
  "url": null,
  "doc_topic": "migration-faq",
  "section": "1. Migration Mapping and Steps from Standard Elasticsearch",
  "locator": "Baseline lines 3-32; 1. Migration Mapping and Steps from Standard Elasticsearch",
  "fetched_at": "2026-12-02T07:27:01.390503+00:00",
  "snapshot_sha256": "8cbc0d33e1fd68a65cb53d843602e0251ad8aa2344ab8982aceee4969185fd1b",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "1. Migration Mapping and Steps from Standard Elasticsearch",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "b42b7eb57810ee2173e2e9a5e53773eb24094d08820f515e4401ddda0b6b6b2f"
}
```


<a id="doc-faq-errors"></a>
### DOC-FAQ-ERRORS

```json source-record
{
  "id": "DOC-FAQ-ERRORS",
  "page_id": "DOC-MIGRATION-FAQ",
  "anchor": "doc-faq-errors",
  "url": null,
  "doc_topic": "migration-faq",
  "section": "2. Common HTTP Status Codes and Error Handling",
  "locator": "Baseline lines 33-50; 2. Common HTTP Status Codes and Error Handling",
  "fetched_at": "2026-12-02T07:27:01.390503+00:00",
  "snapshot_sha256": "8cbc0d33e1fd68a65cb53d843602e0251ad8aa2344ab8982aceee4969185fd1b",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "2. Common HTTP Status Codes and Error Handling",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "5b96f589c9b931c35609d72dc10b86a861b132f58975f13e6d3dc590b6a05c25"
}
```


<a id="doc-faq-concurrency"></a>
### DOC-FAQ-CONCURRENCY

```json source-record
{
  "id": "DOC-FAQ-CONCURRENCY",
  "page_id": "DOC-MIGRATION-FAQ",
  "anchor": "doc-faq-concurrency",
  "url": null,
  "doc_topic": "migration-faq",
  "section": "Q6: Does per-Slice query concurrency 16 mean 16 QPS?",
  "locator": "Baseline lines 71-73; Q6: Does per-Slice query concurrency 16 mean 16 QPS?",
  "fetched_at": "2026-12-02T07:27:01.390503+00:00",
  "snapshot_sha256": "8cbc0d33e1fd68a65cb53d843602e0251ad8aa2344ab8982aceee4969185fd1b",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "Q6: Does per-Slice query concurrency 16 mean 16 QPS?",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "03e2c30c5c126ea248ba5cad1779660323b6bd7b03781d421fe54b16051028d5"
}
```


<a id="doc-faq-delete"></a>
### DOC-FAQ-DELETE

```json source-record
{
  "id": "DOC-FAQ-DELETE",
  "page_id": "DOC-MIGRATION-FAQ",
  "anchor": "doc-faq-delete",
  "url": null,
  "doc_topic": "migration-faq",
  "section": "Q8: Common pitfalls when copying (`_copy`) and deleting Slices",
  "locator": "Baseline lines 80-85; Q8: Common pitfalls when copying (`_copy`) and deleting Slices",
  "fetched_at": "2026-12-02T07:27:01.390503+00:00",
  "snapshot_sha256": "8cbc0d33e1fd68a65cb53d843602e0251ad8aa2344ab8982aceee4969185fd1b",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "Q8: Common pitfalls when copying (`_copy`) and deleting Slices",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "679b1d0336e5d5d11706d3326beab824a3ea10bd74417a477c4434b1e64367bf"
}
```


<a id="doc-migration-check"></a>
### DOC-MIGRATION-CHECK

```json source-record
{
  "id": "DOC-MIGRATION-CHECK",
  "page_id": "DOC-MIGRATION-FAQ",
  "anchor": "doc-migration-check",
  "url": null,
  "doc_topic": "migration-faq",
  "section": "4. Pre-Launch Checklist",
  "locator": "Baseline lines 86-95; 4. Pre-Launch Checklist",
  "fetched_at": "2026-12-02T07:27:01.390503+00:00",
  "snapshot_sha256": "8cbc0d33e1fd68a65cb53d843602e0251ad8aa2344ab8982aceee4969185fd1b",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "4. Pre-Launch Checklist",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "403ebd737aef2d6f943db8dab068f89fc23a15910173a1ac37620a973e44d6da"
}
```


<a id="doc-cap-quotas"></a>
### DOC-CAP-QUOTAS

```json source-record
{
  "id": "DOC-CAP-QUOTAS",
  "page_id": "DOC-CAPABILITY-WHITELIST",
  "anchor": "doc-cap-quotas",
  "url": null,
  "doc_topic": "capability-whitelist",
  "section": "Core Quotas and Guardrails Quick Reference",
  "locator": "Baseline lines 5-16; Core Quotas and Guardrails Quick Reference",
  "fetched_at": "2026-12-02T07:26:59.883628+00:00",
  "snapshot_sha256": "60ecb00fd02fdef20c8d01367f501bf7af54b594bbe8c167667953a7a9ba31f0",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "Core Quotas and Guardrails Quick Reference",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "a0ded1073d291e8471a33aa5b054d9816d136016c3f68492186434648fa2d5b1"
}
```


<a id="doc-cap-rest"></a>
### DOC-CAP-REST

```json source-record
{
  "id": "DOC-CAP-REST",
  "page_id": "DOC-CAPABILITY-WHITELIST",
  "anchor": "doc-cap-rest",
  "url": null,
  "doc_topic": "capability-whitelist",
  "section": "1. REST API Whitelist",
  "locator": "Baseline lines 17-40; 1. REST API Whitelist",
  "fetched_at": "2026-12-02T07:26:59.883628+00:00",
  "snapshot_sha256": "60ecb00fd02fdef20c8d01367f501bf7af54b594bbe8c167667953a7a9ba31f0",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "1. REST API Whitelist",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "d3da8d03070a67e8fa3b6d17caee52a6dfbd6b2ddccef5b7791f370b1bd9d57c"
}
```


<a id="doc-cap-mapping"></a>
### DOC-CAP-MAPPING

```json source-record
{
  "id": "DOC-CAP-MAPPING",
  "page_id": "DOC-CAPABILITY-WHITELIST",
  "anchor": "doc-cap-mapping",
  "url": null,
  "doc_topic": "capability-whitelist",
  "section": "2. Mapping Field Types and Configuration Whitelist",
  "locator": "Baseline lines 41-61; 2. Mapping Field Types and Configuration Whitelist",
  "fetched_at": "2026-12-02T07:26:59.883628+00:00",
  "snapshot_sha256": "60ecb00fd02fdef20c8d01367f501bf7af54b594bbe8c167667953a7a9ba31f0",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "2. Mapping Field Types and Configuration Whitelist",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "a43908f3a3bacc000dcc368d005486c43a57f729747a69dd939f04322644b962"
}
```


<a id="doc-cap-url"></a>
### DOC-CAP-URL

```json source-record
{
  "id": "DOC-CAP-URL",
  "page_id": "DOC-CAPABILITY-WHITELIST",
  "anchor": "doc-cap-url",
  "url": null,
  "doc_topic": "capability-whitelist",
  "section": "3.1 Common Search URL Parameters",
  "locator": "Baseline lines 64-70; 3.1 Common Search URL Parameters",
  "fetched_at": "2026-12-02T07:26:59.883628+00:00",
  "snapshot_sha256": "60ecb00fd02fdef20c8d01367f501bf7af54b594bbe8c167667953a7a9ba31f0",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "3.1 Common Search URL Parameters",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "8c05b984e66e21310fac86d286ea75b55176b9132d4827c52517291daa42613d"
}
```


<a id="doc-cap-body"></a>
### DOC-CAP-BODY

```json source-record
{
  "id": "DOC-CAP-BODY",
  "page_id": "DOC-CAPABILITY-WHITELIST",
  "anchor": "doc-cap-body",
  "url": null,
  "doc_topic": "capability-whitelist",
  "section": "3.2 Search Request Body Top-Level Parameters Whitelist",
  "locator": "Baseline lines 71-90; 3.2 Search Request Body Top-Level Parameters Whitelist",
  "fetched_at": "2026-12-02T07:26:59.883628+00:00",
  "snapshot_sha256": "60ecb00fd02fdef20c8d01367f501bf7af54b594bbe8c167667953a7a9ba31f0",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "3.2 Search Request Body Top-Level Parameters Whitelist",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "e7fb29504dc8096c19c9ff9a94b031a680848f778e3b373dc3cb90f101ffc436"
}
```


<a id="doc-cap-dsl"></a>
### DOC-CAP-DSL

```json source-record
{
  "id": "DOC-CAP-DSL",
  "page_id": "DOC-CAPABILITY-WHITELIST",
  "anchor": "doc-cap-dsl",
  "url": null,
  "doc_topic": "capability-whitelist",
  "section": "4. Query DSL Whitelist (41 Types)",
  "locator": "Baseline lines 91-105; 4. Query DSL Whitelist (41 Types)",
  "fetched_at": "2026-12-02T07:26:59.883628+00:00",
  "snapshot_sha256": "60ecb00fd02fdef20c8d01367f501bf7af54b594bbe8c167667953a7a9ba31f0",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "4. Query DSL Whitelist (41 Types)",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "2860d5d28889047c5e72a066a39c0463fe64e3b86a3f5ecabe26d394ccc4a9ca"
}
```


<a id="doc-cap-aggregations"></a>
### DOC-CAP-AGGREGATIONS

```json source-record
{
  "id": "DOC-CAP-AGGREGATIONS",
  "page_id": "DOC-CAPABILITY-WHITELIST",
  "anchor": "doc-cap-aggregations",
  "url": null,
  "doc_topic": "capability-whitelist",
  "section": "5. Aggregations and Search Templates Whitelist",
  "locator": "Baseline lines 106-139; 5. Aggregations and Search Templates Whitelist",
  "fetched_at": "2026-12-02T07:26:59.883628+00:00",
  "snapshot_sha256": "60ecb00fd02fdef20c8d01367f501bf7af54b594bbe8c167667953a7a9ba31f0",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "5. Aggregations and Search Templates Whitelist",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "10ee4242fba4d98c47cc15c3b84e112075d7a019a452104a8a5873e3c719a718"
}
```


<a id="doc-cap-buckets"></a>
### DOC-CAP-BUCKETS

```json source-record
{
  "id": "DOC-CAP-BUCKETS",
  "page_id": "DOC-CAPABILITY-WHITELIST",
  "anchor": "doc-cap-buckets",
  "url": null,
  "doc_topic": "capability-whitelist",
  "section": "5.1 Bucket Aggregations (29 Types)",
  "locator": "Baseline lines 108-118; 5.1 Bucket Aggregations (29 Types)",
  "fetched_at": "2026-12-02T07:26:59.883628+00:00",
  "snapshot_sha256": "60ecb00fd02fdef20c8d01367f501bf7af54b594bbe8c167667953a7a9ba31f0",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "5.1 Bucket Aggregations (29 Types)",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "2f05b1cda47d0f062864f7f2556db279b8a54b004c06292771a5d97f6744eabd"
}
```


<a id="doc-cap-metrics"></a>
### DOC-CAP-METRICS

```json source-record
{
  "id": "DOC-CAP-METRICS",
  "page_id": "DOC-CAPABILITY-WHITELIST",
  "anchor": "doc-cap-metrics",
  "url": null,
  "doc_topic": "capability-whitelist",
  "section": "5.2 Metric Aggregations (24 Types)",
  "locator": "Baseline lines 119-128; 5.2 Metric Aggregations (24 Types)",
  "fetched_at": "2026-12-02T07:26:59.883628+00:00",
  "snapshot_sha256": "60ecb00fd02fdef20c8d01367f501bf7af54b594bbe8c167667953a7a9ba31f0",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "5.2 Metric Aggregations (24 Types)",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "6a9e9162f80058a34ac6f38a5ea865b90bee890c96abebac39fb56f6230d965f"
}
```


<a id="doc-cap-template"></a>
### DOC-CAP-TEMPLATE

```json source-record
{
  "id": "DOC-CAP-TEMPLATE",
  "page_id": "DOC-CAPABILITY-WHITELIST",
  "anchor": "doc-cap-template",
  "url": null,
  "doc_topic": "capability-whitelist",
  "section": "5.3 Search Templates (Mustache)",
  "locator": "Baseline lines 129-139; 5.3 Search Templates (Mustache)",
  "fetched_at": "2026-12-02T07:26:59.883628+00:00",
  "snapshot_sha256": "60ecb00fd02fdef20c8d01367f501bf7af54b594bbe8c167667953a7a9ba31f0",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "5.3 Search Templates (Mustache)",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "2060700909d108ec0cbb8b575c8700fbc5d8cbd20250dc9f91d2c9a811dc8eae"
}
```


<a id="doc-quick-1"></a>
### DOC-QUICK-1

```json source-record
{
  "id": "DOC-QUICK-1",
  "page_id": "DOC-QUICKSTART",
  "anchor": "doc-quick-1",
  "url": null,
  "doc_topic": "quickstart",
  "section": "1. Create a Collection (Define Fields and Vector Indexes)",
  "locator": "Baseline lines 151-301; 1. Create a Collection (Define Fields and Vector Indexes)",
  "fetched_at": "2026-12-02T07:27:02.072631+00:00",
  "snapshot_sha256": "f5791dd97229218a096ede4a808dc2d6e6f1879be680fceb65deb7467c05fca4",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "1. Create a Collection (Define Fields and Vector Indexes)",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "e616bf14ec746259a095b825e28fe3c63a20fdf79d677de5be06204a2a0214cf"
}
```


<a id="doc-quick-2"></a>
### DOC-QUICK-2

```json source-record
{
  "id": "DOC-QUICK-2",
  "page_id": "DOC-QUICKSTART",
  "anchor": "doc-quick-2",
  "url": null,
  "doc_topic": "quickstart",
  "section": "2. Bulk Index Data into Two Slices",
  "locator": "Baseline lines 302-414; 2. Bulk Index Data into Two Slices",
  "fetched_at": "2026-12-02T07:27:02.072631+00:00",
  "snapshot_sha256": "f5791dd97229218a096ede4a808dc2d6e6f1879be680fceb65deb7467c05fca4",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "2. Bulk Index Data into Two Slices",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "84237613de14142a90d7fadca7fa251d58cee2a8b1f7d2a5eaca19b51aed4b98"
}
```


<a id="doc-quick-3"></a>
### DOC-QUICK-3

```json source-record
{
  "id": "DOC-QUICK-3",
  "page_id": "DOC-QUICKSTART",
  "anchor": "doc-quick-3",
  "url": null,
  "doc_topic": "quickstart",
  "section": "3. Real-Time Get by ID (Verify Same-ID Isolation)",
  "locator": "Baseline lines 415-471; 3. Real-Time Get by ID (Verify Same-ID Isolation)",
  "fetched_at": "2026-12-02T07:27:02.072631+00:00",
  "snapshot_sha256": "f5791dd97229218a096ede4a808dc2d6e6f1879be680fceb65deb7467c05fca4",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "3. Real-Time Get by ID (Verify Same-ID Isolation)",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "f95bf9f7a42dbfda6c326a2601e912004907ff0d7f94c664930fc8a84a9dc780"
}
```


<a id="doc-quick-4"></a>
### DOC-QUICK-4

```json source-record
{
  "id": "DOC-QUICK-4",
  "page_id": "DOC-QUICKSTART",
  "anchor": "doc-quick-4",
  "url": null,
  "doc_topic": "quickstart",
  "section": "4. Full-Text Search + Structured Filtering",
  "locator": "Baseline lines 472-576; 4. Full-Text Search + Structured Filtering",
  "fetched_at": "2026-12-02T07:27:02.072631+00:00",
  "snapshot_sha256": "f5791dd97229218a096ede4a808dc2d6e6f1879be680fceb65deb7467c05fca4",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "4. Full-Text Search + Structured Filtering",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "d967d543b0220a20adada90b103f9984d4bbcaf2642231944c823bb335877605"
}
```


<a id="doc-quick-5"></a>
### DOC-QUICK-5

```json source-record
{
  "id": "DOC-QUICK-5",
  "page_id": "DOC-QUICKSTART",
  "anchor": "doc-quick-5",
  "url": null,
  "doc_topic": "quickstart",
  "section": "5. Vector Nearest-Neighbor Search (KNN)",
  "locator": "Baseline lines 577-683; 5. Vector Nearest-Neighbor Search (KNN)",
  "fetched_at": "2026-12-02T07:27:02.072631+00:00",
  "snapshot_sha256": "f5791dd97229218a096ede4a808dc2d6e6f1879be680fceb65deb7467c05fca4",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "5. Vector Nearest-Neighbor Search (KNN)",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "0ff6b57d6d4b0a7c400b089bc2e4e709318d897ed30989fd46d341fe099a0ed6"
}
```


<a id="doc-cap-policy"></a>
### DOC-CAP-POLICY

```json source-record
{
  "id": "DOC-CAP-POLICY",
  "page_id": "DOC-CAPABILITY-WHITELIST",
  "anchor": "doc-cap-policy",
  "url": null,
  "doc_topic": "capability-whitelist",
  "section": "Whitelist Applicability Rules",
  "locator": "Baseline lines 1-3; Whitelist Applicability Rules",
  "fetched_at": "2026-12-02T07:26:59.883628+00:00",
  "snapshot_sha256": "60ecb00fd02fdef20c8d01367f501bf7af54b594bbe8c167667953a7a9ba31f0",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "Whitelist Applicability Rules",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "188ada2ca54c2793aae8e8a84cf8a6c20fa2771747619c81df2aea58d0ddb93d"
}
```


<a id="doc-cap-compat"></a>
### DOC-CAP-COMPAT

```json source-record
{
  "id": "DOC-CAP-COMPAT",
  "page_id": "DOC-CAPABILITY-WHITELIST",
  "anchor": "doc-cap-compat",
  "url": null,
  "doc_topic": "capability-whitelist",
  "section": "SDK Initialization Compatibility Mock Responses",
  "locator": "Baseline lines 37-37; SDK Initialization Compatibility Mock Responses",
  "fetched_at": "2026-12-02T07:26:59.883628+00:00",
  "snapshot_sha256": "60ecb00fd02fdef20c8d01367f501bf7af54b594bbe8c167667953a7a9ba31f0",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "SDK Initialization Compatibility Mock Responses",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "5055ab0c95a0565e18917c1f5f31af6bb83f9c85df4a5ceeb47bb51cef45bba6"
}
```


<a id="doc-diskbbq-parameters"></a>
### DOC-DISKBBQ-PARAMETERS

```json source-record
{
  "id": "DOC-DISKBBQ-PARAMETERS",
  "page_id": "DOC-FEATURES-DISKBBQ-TUNING",
  "anchor": "doc-diskbbq-parameters",
  "url": null,
  "doc_topic": "features/diskbbq-tuning",
  "section": "1. How It Works and Core Tuning Parameters",
  "locator": "Baseline lines 9-27; 1. How It Works and Core Tuning Parameters",
  "fetched_at": "2026-12-02T07:27:00.638026+00:00",
  "snapshot_sha256": "8e4c25b8de56f3fdeacf887098e0c1d6318096cd05b9c64aaaf9cfb439fb2a70",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "1. How It Works and Core Tuning Parameters",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "9c3352ed1f226ba8a60a0c4c03475f5ab1957288dc5fff40bd2993ec7297b51a"
}
```


<a id="doc-diskbbq-positions"></a>
### DOC-DISKBBQ-POSITIONS

```json source-record
{
  "id": "DOC-DISKBBQ-POSITIONS",
  "page_id": "DOC-FEATURES-DISKBBQ-TUNING",
  "anchor": "doc-diskbbq-positions",
  "url": null,
  "doc_topic": "features/diskbbq-tuning",
  "section": "Supported Locations for DiskBBQ Parameters",
  "locator": "Baseline lines 36-36; Supported Locations for DiskBBQ Parameters",
  "fetched_at": "2026-12-02T07:27:00.638026+00:00",
  "snapshot_sha256": "8e4c25b8de56f3fdeacf887098e0c1d6318096cd05b9c64aaaf9cfb439fb2a70",
  "source_kind": "product_documentation_baseline",
  "authority": "official_documentation_baseline",
  "scope": "Agentic ES Serverless; documentation baseline snapshot, not proof of multi-region GA or live deployment",
  "target_product_eligible": true,
  "applicability_review": {
    "decision": "accepted_user_designated_documentation",
    "body_product_form": "Agentic ES Serverless docs; unified application endpoint, managed resources, and Collection/Slice context",
    "operation_context": "Supported Locations for DiskBBQ Parameters",
    "declared_conditions": "Limited strictly to explicitly stated fields, parameters, modes, and results; do not extrapolate"
  },
  "conditions": {
    "product_form": "Agentic ES Serverless",
    "version": "Documentation baseline snapshot; target deployed application version not declared",
    "region": "Do not infer GA regions from this section; verify target control-plane endpoints against the official registry",
    "permission": "Application-scoped credentials; business backend validates Slice access scope",
    "status": "Documentation baseline snapshot; does not equal multi-region GA or live deployment"
  },
  "usage": "Guide using specific sections and business evidence; run targeted checks on applicability conflicts",
  "section_sha256": "23da890e149172422f247477b22549649d0867a9f6a1094a9eee3a8ce9d23a10"
}
```
