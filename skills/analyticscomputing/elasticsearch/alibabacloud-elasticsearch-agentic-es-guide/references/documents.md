# Documents, Bulk, Visibility, and Background Tasks

<a id="crud"></a>
## Single-Document Operations and Business Identity

Access documents via Collection names or authorized logical aliases; `user-a` below represents a backend-authorized Slice. Retain Collection + business Slice + `_id` for subsequent updates and deletes, and never write back internal `_index` or `_routing` returned in responses. Use `routing` in standard SDKs, and either `_slice` or `routing` (mutually exclusive) in raw HTTP.

```http
PUT /notes/_doc/doc-1?_slice=user-a
{"title":"Refund policy","category":"service"}

POST /notes/_doc?_slice=user-a
{"title":"Auto-ID record","category":"service"}

PUT /notes/_create/doc-2?_slice=user-a
{"title":"No-overwrite record","category":"service"}

GET /notes/_doc/doc-1?_slice=user-a
HEAD /notes/_doc/doc-1?_slice=user-a
GET /notes/_source/doc-1?_slice=user-a
POST /notes/_update/doc-1?_slice=user-a
{"doc":{"category":"support"}}

DELETE /notes/_doc/doc-1?_slice=user-a
```

These are standalone illustrative request shapes whose fields must match the target Mapping—not an auto-executable script. `_id` is unique only within a Slice; classify create `409` and delete `404` according to business expectations. Perform updates via `doc` or `upsert`; Painless script updates are unsupported. On concurrent version conflicts, read the latest state before deciding whether to retry. Timeouts never prove a write did not occur, and neither arbitrary updates nor auto-ID inserts can be assumed idempotent.

Sources: `DOC-CAP-REST`, `DOC-WRITE-ROUTING`, `DOC-WRITE-RESULTS`.

<a id="bulk"></a>
## Bulk and MGet Per-Item Scope and Failure Handling

Bulk paths are `POST`/`PUT /_bulk` or `/{collection}/_bulk`; MGet paths are `GET`/`POST /_mget` or `/{collection}/_mget`. In raw NDJSON Bulk action metadata, use `_slice` or `routing`—never `_routing` (Python helpers accept `_routing` and convert it on the wire, so never copy helper syntax verbatim into raw NDJSON). `index`, `create`, and `update` require a paired data line, whereas `delete` does not; always end the payload with a trailing newline.

```ndjson
{"index":{"_index":"notes","_id":"doc-1","routing":"user-a"}}
{"title":"Refund policy","category":"service"}
{"delete":{"_index":"notes","_id":"doc-2","routing":"user-a"}}
```

```http
POST /notes/_mget
{"docs":[{"_id":"doc-1","routing":"user-a"},{"_id":"doc-1","routing":"user-b"}]}
```

Every item's Slice must be backend-authorized. HTTP `200` does not guarantee all items succeeded: inspect Bulk `errors` and `items`, and inspect every `found` and `error` entry in MGet `docs`. Track positional correlation from request items to response items, and retry only failed items whose errors are confirmed retryable and whose idempotency holds. Transport-level retries do not handle per-item `429`; reconcile unknown outcomes by stable business identity first. A single Bulk request can auto-create at most `512` new Slices, returning per-item `429` for excess items; size batches by both serialized bytes and new-Slice count. Multi-Slice helpers must preserve input ordering and correlation rather than looking up retry candidates by `_id` alone.

Sources: `DOC-WRITE-ROUTING`, `DOC-WRITE-BULK`, `DOC-WRITE-RESULTS`.

<a id="visibility"></a>
## Write Acknowledgement, GET, and Search Visibility

`GET` and `MGet` are real-time by default for reading the latest acknowledged write under the same business identity, with a rare caveat that brief background node switchover windows can temporarily return the previously auto-refreshed version. Full-text/vector `Search` and `Count` rely on near-real-time background refresh and cannot guarantee strict read-after-write consistency. Before blaming data loss, inspect per-item errors, ID/Slice scope, query filters, and `_shards`. Documented "a few seconds" search visibility is descriptive, not an SLA.

Do not depend on URL `refresh=true` or `refresh=wait_for` on writes: the platform ignores them with a `Warning` header and neither triggers nor waits for a refresh. Rely on background refresh for routine workloads; suggest explicit `POST /notes/_refresh` only for very infrequent synchronous checks under explicit user authorization, and never call it automatically during read-only diagnostics. Do not port standard-ES offline-import patterns that set `refresh_interval=-1`.

Sources: `DOC-OVERVIEW-FLOW`, `DOC-WRITE-TASKS`, `DOC-FAQ-ERRORS`.

<a id="tasks"></a>
## By-Query and Reindex Background Tasks

`POST /{collection}/_update_by_query`, `POST /{collection}/_delete_by_query`, and `POST /_reindex` support synchronous execution or `wait_for_completion=false` async submission using declarative queries without scripts or URL `refresh`. Validate source/target Slice identity, cross-source rules, and conflict policies per request. `_reindex` supports cross-Collection moves only: specify `source._slice`, and encode `dest.routing` or `dest._slice` with a leading `=` prefix (`=<slice>`); use Copy Slice for same-Collection duplication. Do not assume upstream remote-reindex support or undocumented conflict behaviors.

Cross-Collection Reindex example (both Collections must exist and be authorized; verify field/ID conflicts and incremental writes separately):

```http
POST /_reindex?wait_for_completion=false
{"source":{"index":"notes-source","_slice":"user-a"},"dest":{"index":"notes-target","routing":"=user-a"}}
```

`source._slice` and the `=`-prefixed `dest.routing` serve distinct roles—never treat `=user-a` as a normal business Slice name. This snippet illustrates destination scope encoding only and does not prove remote sources are available.

After task acceptance, poll `GET /_tasks/{task_id}` using the returned ID (`GET /_tasks` lists only the current application's tasks), and cancel via `POST /_tasks/{task_id}/_cancel`. Upon completion, inspect top-level `error`, `response.failures`, and business counts—never equate `completed` or `accepted` with full success. Cancellation does not roll back already written documents. Copy Slice uses its own status endpoint and cannot share task IDs with `/_tasks`.

When full-migration protocols have gaps, you can still plan Scroll-based export plus Bulk import using supported endpoints while designing incremental/delete sync, high-watermarks, business-key reconciliation, and post-cutover rollback separately; never substitute Copy Slice for cross-system migration.

Sources: `DOC-CAP-REST`, `DOC-WRITE-TASKS`, `DOC-MIGRATION-PROCESS`.
