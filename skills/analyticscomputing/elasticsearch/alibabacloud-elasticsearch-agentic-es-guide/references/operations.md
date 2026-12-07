# Capability Lookup, Observability, and Support Paths

<a id="capability"></a>
## Exact Capability Whitelist Verification

Use the dedicated `agentices` control-plane workflow for application provisioning. For data-plane capabilities, locate only the relevant section of the bundled capability whitelist index instead of loading the entire table by default; it captures REST endpoints, Mappings, Settings, Search URL/body parameters, Query DSL, Retrievers, aggregations, and Mustache template rules from the designated Agentic ES documentation baseline along with source IDs. Verify each feature along the chain "endpoint -> parameter location -> field/type -> runtime constraint -> response" rather than assuming every whitelisted type works in every combination.

Distinguish four statuses clearly: explicitly supported in documentation, explicitly `400`/`410` or ignored with `Warning`, SDK-compatibility mock only, and undocumented. All documentation baseline rules represent fixed documentation snapshots rather than proof of live instance deployment. Endpoints, types, syntax, and parameters excluded from an explicit whitelist are unsupported, whereas broader undocumented product areas remain open gaps rather than blanket non-support claims. Client SDK expressiveness never expands server-side capability.

Sources: `DOC-CAP-REST`, `DOC-CAP-MAPPING`, `DOC-CAP-BODY`, `DOC-CAP-AGGREGATIONS`.

<a id="monitor"></a>
## Observability, Permissions, and Managed Boundaries

Inspect logical resources via `GET /_cat/slice_collection[/{name}]`, `GET /_cat/slice_collection/{name}/slices[/{slice}]`, and `GET /_cat/count/{collection}` (with explicit `_slice` or configured `default_slice`); keep reads bounded instead of scanning all business data. Collect real application telemetry from the console or authorized monitoring tools rather than treating `200` mock node/health responses as health telemetry.

Application Endpoints and credentials are scoped to their own application and authorized Collections or logical aliases. Slice provides no RBAC—the backend must authorize requests from trusted identity. On `403`, verify credential ownership, IP whitelist, target permissions, and raw error body; never grant global wildcard permissions.

Documentation notes console Dev Tools for debugging, which does not imply full Kibana page support or external Kibana compatibility—avoid inferring unsupported paths or exact errors. Standard indices, physical resources, PIT, Branch/Restore, ILM/index templates, Ingest pipelines, and snapshots are outside the REST whitelist; confirm `410` against actual responses. Never trigger restarts, scaling, or recovery from health mocks, and never fabricate `_cluster/state` variants.

Sources: `DOC-CAP-REST`, `DOC-CAP-COMPAT`, `DOC-CAP-POLICY`, `DOC-OVERVIEW-ISOLATION`, `DOC-FAQ-ERRORS`.

<a id="support"></a>
## Task Closure, Knowledge Gaps, and Support Materials

### Verify Only the Chains Involved in the Current Task

| Chain | Closure Checks |
| --- | --- |
| Application provisioning | Separate local preview, server validation, formal creation, `ACTIVE` status, and data-plane/business verification; confirm product/API/kernel versions and final network readback independently, and reconcile unknown creation outcomes before retrying. |
| Identity and scope | Ensure trusted backend authorization spans Collection, Slice, `_id`, and every batch item; never write back internal response identifiers as business identity, and never rely on Slice as an authorization boundary. |
| Batch and search results | Beyond HTTP `200`, inspect `items`/`docs`/`responses`, `errors`, `timed_out`, and `_shards.failed`; provide distinct next steps for succeeded, failed, and unknown items. |
| Async tasks and cancellation | Separate Copy Slice (`status_url`/`copy_id`) from generic `/_tasks`; distinguish acceptance, terminal state, and business success (`SUCCEEDED`), and never treat cancellation as rollback. |
| Writes and visibility | Verify real-time GET/MGet (with failover caveat) and near-real-time Search separately under the same business identity; write or task success does not prove search visibility, and ignored URL `refresh` offers no sync guarantee. |
| Managed config and throttling | Verify `Warning` headers and effective config readback before claiming a change took effect; on `429`, exclude `search_timeout_exception` first, then classify by per-Slice in-flight queries (`16`), write throughput (`32 MiB/s` / `32 MiB` single request), or per-Bulk auto-created Slices (`512`) without confusing pool sizes with quotas. |

Report only relevant verification results, recommendations, and remaining open items instead of printing the entire table mechanically. Place applicability conditions, expected responses, and acceptance checks directly next to each recommendation; preserve discrepancies whenever live requests or configs differ from documented assumptions without over-generalizing from one success or failure.

### Blocking Gaps and Bounded Stopping

For every blocking gap, specify the minimal next step and confirmation/exclusion criteria: which call site, config, or response is needed, what result confirms or rules out the hypothesis, and which support question applies if still unresolved. Read directly when authorized tools exist or give minimal collection commands otherwise; resume along the matching branch once materials arrive instead of terminating the whole task for "insufficient data." Never fabricate endpoints, defaults, quotas, prices, or recovery SLAs.

Continue collecting business evidence when only business data is missing; run targeted external reading only for product documentation gaps, applicability conflicts, or explicit freshness checks. Stop once evidence suffices; when external reads fail, wait/retry budgets run out, or conflicts persist with no new clues, stop that path cleanly, summarize confirmed facts, minimal open gaps, and support escalation steps without looping or replaying unknown mutations.

Keep the following unconfirmed areas as explicit open gaps when live evidence is absent: GA release version mapping, regional GA availability and pricing, quota-adjustment procedures, self-service recovery and RPO/RTO, and self-service vector-grouping enablement/configuration protocols. Scoped test observations for single-app creation via the `agentices` CLI plugin cannot be generalized as proof of multi-region GA deployment or full baseline coverage. For recovery needs, record source/target identities, business impact, available exports/backups, and timestamps for support escalation without probing internal endpoints.

Assemble support packets selectively based on the concrete gap: target product/app form, timestamps and `RequestId`, redacted requests/responses, client versions, effective configs, expected behavior, ruled-out causes, and the minimal open question—without demanding unnecessary artifacts.

Sources: `DOC-OVERVIEW-MODEL`, `DOC-WRITE-ROUTING`, `DOC-WRITE-RESULTS`, `DOC-COPY-STATUS`, `DOC-WRITE-TASKS`, `DOC-OVERVIEW-FLOW`, `DOC-SEARCH-SCOPE`, `DOC-CAP-MAPPING`, `DOC-WRITE-BULK`, `DOC-CAP-POLICY`, `DOC-MIGRATION-CHECK`, `DOC-FAQ-ERRORS`, `DOC-WARM-API`.
