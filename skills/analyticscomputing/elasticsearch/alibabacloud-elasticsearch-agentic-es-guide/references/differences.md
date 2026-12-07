# Adapting Standard ES and Agent Engine Edition to Serverless

<a id="scope"></a>
## Service Entry, Resources, and Data Model

| Existing Pattern | Serverless Rule and Adaptation |
| --- | --- |
| Separate read and write domains on Agent Engine Edition | Use the unified application Endpoint from the console for both writes and searches. Do not construct `-index` hostnames or replace the application endpoint with physical node discovery. |
| Creating standard indices or a small set of standalone indices | Create a Collection via `PUT /_slice_collection/{collection}`. For single-table access, configure `default_slice` so routing can be omitted. Do not retain standard index create/delete endpoints. |
| One index per tenant or shared index with tenant filter | Data sharing the same Mapping and vector dimensions can be organized with Collection plus Slice, while still weighing lifecycle, business scope, and authorization; do not merge all legacy indices into one table by default. |
| Tuning shards, replicas, Backing, `max_slices_per_shard`, or sliced postings modes | Compute and physical sharding are fully managed. Do not port those tuning workflows; configure only whitelisted business fields and analysis settings. |
| Document business identity | Preserve Collection + business Slice + `_id`. Do not write back physical index names or internal `_routing` from responses; enforce authorization in the backend from trusted login identity and membership. |

Migration inventory, call-site checklists, incremental cutover/rollback, evidence branching, and verification methodologies carry over, while all product requests must follow Agentic ES Serverless contracts. Standard edition version numbers or plugin compatibility notes do not establish Serverless kernel versions, plugin interfaces, or client compatibility guarantees.

Sources: `DOC-OVERVIEW-COMPARE`, `DOC-COLLECTION-PLAN`, `DOC-OVERVIEW-ISOLATION`, `BASE-SRC-CONNECT-CLIENT`.

<a id="requests"></a>
## Routing, Refresh, and Result Differences

| Trigger Condition | Serverless Behavior and Handling |
| --- | --- |
| Omitting `_slice` / `routing` | Targets only the configured `default_slice`; returns `400` if no default is set. Never assume it queries all Slices. |
| `_slice=_all` or `project_routing` | Unsupported. Enumerate authorized Slices explicitly in the backend; do not guess undocumented status codes. |
| `preference` | Ignored with a `Warning` header; cannot be used for cache-warming or node affinity. |
| Single-doc or Bulk write with `refresh=true` / `wait_for` | Do not rely on synchronous refresh or wait semantics; ignored with `Warning`. Rely on background refresh for normal traffic, and suggest explicit `_refresh` only for rare synchronous checks. |
| Node, shard, or managed settings in requests | Distinguish ignored-with-`Warning` vs `400` per parameter. A `2xx` response does not prove a setting took effect; read back effective config. |
| `200` from `/_nodes`, `/_cluster/health`, etc. | May be documented fixed SDK-compatibility mocks and must not be used as real health or topology telemetry. Use only documented compatibility paths; do not extrapolate undocumented `_cluster/state` variants. |
| Standard background task protocol | Copy Slice uses its own `copy_id` and `status_url`; even when `completed=true`, check `state=SUCCEEDED`. Never interchange Copy IDs with `/_tasks` IDs, and never treat a timeout as cancellation. |

Sources: `DOC-FAQ-ERRORS`, `DOC-CAP-COMPAT`, `DOC-COPY-STATUS`.

<a id="features"></a>
## Capability Boundaries, Trade-offs, and Open Items

Endpoints outside the REST whitelist are not open: PIT, Branch/Restore, standard index management, ILM, index templates, Ingest pipelines, snapshots, SQL/ESQL, and standalone `_knn_search` cannot be ported directly. Confirm `410` responses on managed or non-whitelisted operational endpoints by exact path and error body rather than assuming uniform status codes across unknown endpoints. Move embedding generation and preprocessing to the application tier; run KNN through the top-level `knn` clause of `_search`. Use `search_after` for deep pagination without promising PIT cross-page snapshot consistency; for full exports, use Scroll and explicitly release scroll contexts. `nested`, `join`, runtime fields, and dynamic Painless scripts are not open; verify exact semantics for flattening, document splitting, or application precomputation without claiming full equivalence.

Under the expensive-query guard, a DSL clause appearing in the whitelist does not guarantee execution on every field type. Validate field type, range/filter constraints, scripting, retrievers, and aggregations together; verify aggregations against the supported bucket/metric lists, and do not inherit `nested`/`children` syntax or pipeline aggregations from upstream Elasticsearch.

Self-service vector clustering/grouping enablement, vector-field registration modes, and centroid-update protocols are not confirmed in the current baseline; do not recommend unconfirmed settings and do not assert total product non-support. Keep target deployed version, regional availability, unit pricing/quota adjustment procedures, self-service recovery, and RPO/RTO as open items when concrete evidence is missing; never borrow Search-Enhanced 8.17 or CU documentation.

Sources: `DOC-CAP-POLICY`, `DOC-MIGRATION-PROCESS`, `DOC-CAP-DSL`, `DOC-CAP-AGGREGATIONS`, `DOC-CAP-MAPPING`.
