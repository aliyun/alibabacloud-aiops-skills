# Serverless Behavior Contract and Parameter Trade-offs

This reference centralizes cross-operation rules that govern every Agentic ES Serverless interaction; consult topic-specific references via `SKILL.md` for full request templates and applicability metadata.

<a id="connection"></a>
## Connection, Structure, and Security

Use the unified application Endpoint, username, and password from the console for both writes and searches. Never use Kibana URLs, dual read/write hostnames, node sniffing for physical topology discovery, or `project_routing` across apps. Credentials are scoped to authorized Collections and logical aliases within a single application; same-named Collections in different apps are completely separate.

Create all business tables through `/_slice_collection` and access them via logical Collection names or aliases. Never create standard indices or access underlying physical indices directly. Treat Backing purely as platform-managed physical implementation—never instruct users to address or tune underlying physical shards. All Slices in a Collection share one Mapping; split into separate Collections when schemas, vector dimensions, lifecycles, or business boundaries diverge rather than merging all legacy indices mechanically.

Slice is part of request scoping and document identity, NOT an RBAC boundary. Backends must compute authorized Slices from trusted login identity, organization membership, and permissions before building routes and filters—never trust client-supplied Slice parameters. Carry authorized scope across every Bulk/MGet/MSearch item, RRF/KNN branch, aggregation, update/delete, and export. `post_filter` does not restrict aggregations and cannot serve as tenant isolation.

Sources: `DOC-OVERVIEW-COMPARE`, `DOC-OVERVIEW-ISOLATION`, `DOC-COLLECTION-PLAN`.

<a id="routing"></a>
## Default Slice, Routing, and Registration

Interpret every request against the routing contract below without inheriting physical shard settings:

| Condition | Behavior and Handling |
| --- | --- |
| `default_slice` | Set at creation or bound once via `_update`; cannot be renamed or cleared once set. Omitted routing targets only this Slice, never all Slices. |
| No default and no routing | Returns `400`; pass an explicit backend-authorized Slice rather than blindly binding an irreversible default. |
| `_slice` vs `routing` | Equivalent and mutually exclusive (`400` if both sent). Enumerate multiple authorized Slices separated by commas; any missing Slice causes `404` unless `ignore_missing_slice=true` is explicitly passed. |
| `_all`, `project_routing`, `preference` | `_all` and `project_routing` are unsupported; `preference` is ignored with `Warning` and gives no node affinity. |
| `auto_create_slice` | Defaults to `true`; Index, Create, Update, and matching Bulk writes auto-create missing Slices, while GET/Search/Delete never do. Creating a Slice does not upsert a missing document; when disabled, register missing Slices first. |
| Registration and batches | Pass only whitelisted fields, inspect `errors`/`items` even on HTTP `200`, respect the `512` auto-created Slices per Bulk cap (excess items return `429`), and avoid pre-registering huge batches of empty Slices upfront. |
| Deletion | Data becomes unsearchable immediately while storage reclaims asynchronously; `default_slice` config remains and late auto-creating writes can recreate it. Stop writes and drain retry queues first. |
| Document identity | Collection + business Slice + `_id`; identical `_id` values coexist safely across different Slices. Never write back internal `_index` or `_routing` from responses. |
| Slice naming | 1-128 chars, starting/ending with ASCII letter or digit, containing letters, digits, `.`, `_`, `-`; `_all` and `:` are reserved. |

Note that `slice` inside a search request body configures parallel Scroll slicing and does not replace business `_slice`.

Sources: `DOC-COLLECTION-PLAN`, `DOC-DEFAULT-BINDING`, `DOC-COLLECTION-AUTO`, `DOC-SLICE-LIST`, `DOC-CAP-URL`, `DOC-FAQ-ERRORS`, `DOC-WRITE-ROUTING`.

<a id="configuration"></a>
## Configuration Handling and Observability

Collection creation exposes `default_slice`, `mappings`, `settings`, `aliases`, and `auto_create_slice`; `_update` supports one-time `default_slice` binding and `auto_create_slice` updates. Updating static `index.analysis.*` after creation requires `?reopen=true`, briefly making all Slices in the Collection unavailable for reads and writes (schedule off-peak), and existing docs must be rewritten to adopt the new analyzers. Shards, replicas, and `refresh_interval` are platform-managed; never recommend Backing tuning, `max_slices_per_shard`, or disabling the expensive-query guard.

Verify allowed Mapping, Settings, URL, and body parameters against the capability whitelist. Inline word lists are capped at `500` entries per Collection; external dictionary files/parameters are unconfirmed in the baseline and must not be assumed from upstream ES. URL parameters `wait_for_active_shards`, `master_timeout`, `ignore_throttled`, `refresh`, and `preference` are ignored with a `Warning` header; never infer body support from URL parameter names or vice versa. `include_defaults=true` is documented for `GET /{collection}` and `GET /{collection}/_settings` only—do not extrapolate across other endpoints.

| Response | Interpretation and Next Step |
| --- | --- |
| Standard `2xx` | Inspect per-item errors, `timed_out`, `_shards`, and business payloads rather than HTTP status alone. |
| SDK-compatibility `200` | Documented handshake responses (`/`, `/_nodes*`, `/_cluster/health*`, `/_license`, etc.) do not reflect real cluster health or topology; do not assume undocumented paths are mocks. |
| `Warning` header | Corresponding parameters/settings were ignored; log and clean up redundant inputs, read back effective config, and do not retry blindly. |
| `400` | Inspect error details for syntax, field type, scope, parameter placement, or expensive-query guard; do not retry unchanged. |
| `410` | Path is managed or unsupported; switch to whitelisted workflows without looping retries. |

Observe logical state via authorized CAT endpoints, console monitoring, and bounded business reads; one successful read does not prove overall service health. Console Dev Tools availability does not extend to full Kibana Dashboards, Alerting, or external Kibana connectivity; keep unconfirmed UI paths pending.

Sources: `DOC-COLLECTION-CONFIG`, `DOC-CAP-MAPPING`, `DOC-CAP-REST`, `DOC-CAP-COMPAT`, `DOC-CAP-URL`, `DOC-CAP-BODY`, `DOC-FAQ-ERRORS`.

<a id="writing"></a>
## Writing, Visibility, and Rate Limits

`GET` and `MGet` are real-time by default (with rare background failover windows potentially serving the previously auto-refreshed version briefly); `Search`, `Count`, and `KNN` are near-real-time, where "a few seconds" is descriptive rather than an SLA. URL `refresh` is ignored with `Warning` and neither triggers nor waits for refresh; suggest explicit `_refresh` only for rare synchronous checks, never inside diagnostics or every batch write.

| Documented Limit | Scope and Interpretation |
| --- | --- |
| `16` concurrent queries per Slice | In-flight concurrency cap—not QPS or pool size. RRF and MSearch occupy multiple slots; budget across all processes and replicas. |
| `32 MiB/s` write per Slice | Shared across index, update, and delete; a single request to one Slice also cannot exceed `32 MiB`. Control both sustained rate and bursts. |
| `100 MiB` HTTP body | Exceeding returns `413`; never use `100 MiB` as a target batch size. |
| `2-5 MiB` Bulk batch | Recommended starting point; tune using serialized byte size, workload latency, and failure rates. |
| `512` auto-created Slices per Bulk | Excess items return per-item `429`; batch by both bytes and new-Slice count. |

Always inspect the error body on `429`: `search_timeout_exception` indicates a query timeout and must NOT be retried (optimize the query or adjust server `timeout` with client headroom); apply bounded exponential backoff with jitter only to true rate-limit `429`, shedding load/concurrency under sustained failures. Separate request-level vs Bulk item-level `429` without replaying succeeded items; classify create `409` and delete `404` per business logic. Reconcile unknown outcomes by stable identity first—updates and auto-ID inserts cannot be assumed idempotent.

For online query transports, auto-retry only safe `502`/`503`/`504` responses, excluding `429` and timeouts. Prevent retry storms on writes as well: Python status retries do not sleep, so handle rate-limit `429` in business layers or version-verified helpers, and isolate mixed workloads into independent transports/pools/queues.

Transient `503` immediately after Collection creation can reflect readiness delay when timing and error payload align—apply bounded backoff. Verify Bulk `errors`/`items`, MGet `docs`, MSearch `responses`, and Search `timed_out`/`_shards`, passing `allow_partial_search_results=false` whenever complete results are required.

Sources: `DOC-OVERVIEW-VISIBILITY`, `DOC-WRITE-BULK`, `DOC-CAP-QUOTAS`, `DOC-FAQ-ERRORS`, `DOC-CLIENT-ISOLATION`, `DOC-WRITE-RESULTS`.

<a id="search"></a>
## Mapping, Search, and Models

Verify field type, Query DSL, Retriever, and aggregation whitelists independently, then validate field-level execution constraints. `nested`, `join`, `semantic_text`, runtime Mappings (non-empty `runtime_mappings`), and Painless (`script_score`, script updates, script sorting) are unsupported. Never claim flattened object arrays preserve `nested` correlation semantics; split documents, denormalize, or reassemble in application logic and validate semantics.

Top-level Mapping exposes `properties`, `dynamic` (`true`/`false`/`strict`; `strict` is a production recommendation, not a product default), `dynamic_templates` (generated types must stay within the whitelist), `dynamic_date_formats`, `date_detection`, `numeric_detection`, `_source`, and `_meta`. `dynamic: "runtime"` is unsupported.

Generate embeddings on the application side and index into `dense_vector` with `index_options.type: "bbq_disk"`; send precomputed `query_vector` at query time rather than server-side `text_embedding`/`embedding`, `query_vector_builder`, or sparse `inference_id`/`query`. Keep model, chunking, dimensions, normalization, and similarity consistent; incompatible dimension changes require a new Collection/field and re-import. Run KNN via top-level `knn` on `/_search` (not `/_knn_search`), place pre-filters in `knn.filter`, place shared RRF filters in `rrf.filter`, and propagate authorized scope to every branch.

Under `search.allow_expensive_queries=false`:

- `wildcard`, `regexp`, and `fuzzy` on standard `text`/`keyword`/`flattened` fields (including `q`/`query_string`/`match` equivalents) can return `400`; use a dedicated `wildcard` field.
- For `prefix`/`match_bool_prefix`, use `text` with `index_prefixes` or `search_as_you_type`/`wildcard`; prefix optimization does not permit arbitrary `regexp`/`fuzzy`.
- Use strongly typed numeric, `date`, or `ip` fields for `range` queries; `text`/`keyword`/`flattened` ranges are guarded. Fields requiring search/filter cannot set `index: false`.
- Changing field types normally requires a new field or Collection, backfill, and cutover rather than claiming in-place immediate fixes or identical scoring.

Evaluate full-text, vector, and hybrid tuning against a fixed user query set measuring recall, ranking, warm/cold latency, and cost without promising fixed gains.

Mustache templates are declarative and do not enable Painless execution: IDs are 1-200 chars (`[a-z0-9._-]`), source is up to `10240` UTF-8 bytes, and rendered DSL must still satisfy whitelists and guards. Pipeline aggregations (`derivative`, `bucket_script`, `bucket_sort`, etc.) are unsupported; validate full-bucket paging and math semantics when moving them to application post-processing.

Sources: `DOC-CAP-MAPPING`, `DOC-MIGRATION-PROCESS`, `DOC-WILDCARD-CHOICE`, `DOC-CAP-BODY`, `DOC-CAP-DSL`, `DOC-CAP-BUCKETS`, `DOC-CAP-METRICS`, `DOC-CAP-TEMPLATE`, `DOC-SEARCH-KNN`, `DOC-RRF-PARAMETERS`.

<a id="lifecycle"></a>
## Pagination, Lifecycle, and Derived Data

- Prefer stateless `sort` + `search_after` with a unique business tie-breaker (not `_id`); PIT is unsupported so cross-page snapshot consistency under concurrent writes cannot be promised. Use Scroll for fixed-snapshot exports, forwarding the latest `_scroll_id`, clearing contexts on exit/error, and setting `exclude_vectors: false` when exporting vectors.
- Slice list `page_size` defaults to `10` (`1-10000`), preserving identical `prefix` with returned `cursor`; `include_doc_count` defaults to `false` and works on single-Slice detail only (`400` on list).
- Warm Slice defaults to async (`wait_for_completion=false`, `store_result=false`; set `store_result=true` to read results later via `/_tasks`). Sync `timeout` has no declared default (`25s` is an example and must be shorter than client timeout); confirm search visibility first. Full loading requires `_shards.failed == 0`, `ranges_skipped == 0`, and `ranges_warmed > 0` for non-empty Slices; cache residency is never guaranteed.
- Copy Slice requires intact `_source` covering searchable fields (`400` if `_source` is disabled or excludes searchable fields). Sync wait defaults to `30s` (keep shorter than client timeout); async or wait timeout returns `202` and runs in background. Poll `copy_id`/`status_url`: only `SUCCEEDED` indicates success, `CANCELLING` is non-terminal, and a `409` `status_url` belongs to an existing occupying job. Cancellation preserves partial target data; non-empty/occupied target returns `409`, deleting an active target returns `409`, and deleting the source fails the copy. Never mix Copy IDs with `/_tasks`.
- By-query and Reindex poll `/_tasks`; inspect `error`, `failures`, and counts upon completion, noting cancellation never rolls back writes. Reindex is cross-Collection only with `source._slice` and `=<slice>` destination encoding.
- Aliases provide neither authorization, full-Slice scoping, nor incremental catch-up; always pair cutovers with reconciliation and rollback plans. Self-service recovery entry points, RPO/RTO, and pricing lack documented contracts and must not be inferred from managed storage mechanics.

Sources: `DOC-SEARCH-PAGING`, `DOC-SLICE-LIST`, `DOC-WARM-API`, `DOC-WARM-CAUTIONS`, `DOC-COPY-STATUS`, `DOC-COPY-CONFLICT`, `DOC-CAP-REST`.
