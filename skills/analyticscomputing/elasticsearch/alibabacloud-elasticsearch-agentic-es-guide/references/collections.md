# Collections, Slices, and Derived Data Operations

Mutations on this page are advisory templates to be executed only under explicit user authorization—never mixed into read-only evidence collection. Apply shared Serverless behavior contracts and verify exact endpoints and field types against the capability index before execution.

<a id="create"></a>
## Create, Inspect, Update, and Delete a Collection

| Operation | Request, Applicability, and Verification |
| --- | --- |
| Create | `PUT /_slice_collection/{collection}`; top-level supported fields are `default_slice`, `mappings`, `settings`, `aliases`, and `auto_create_slice`. Read back with `GET` after creation; on timeout, reconcile by reading back before deciding whether to retry. |
| Inspect / List | `GET /_slice_collection`, `GET /_slice_collection/{collection}`, and `GET /{collection}?include_defaults=true` (returns defaults as well; do not assume `include_defaults` works on other endpoints). |
| Update config | `POST /_slice_collection/{collection}/_update`; supports one-time binding of `default_slice` and toggling `auto_create_slice`. Inspect response and read back effective config. Once bound, `default_slice` cannot be renamed or cleared. |
| Mapping | `GET`/`PUT`/`POST /{collection}/_mapping`; add supported fields without assuming existing field types can change in place. For dynamic tenant attributes, evaluate `flattened`. |
| Settings | `GET`/`PUT /{collection}/_settings`; finalize static `index.analysis.*` settings at creation time whenever possible. Updating them later requires `?reopen=true`, which makes all Slices in the Collection briefly unavailable for reads and writes (schedule during off-peak hours), and existing documents must be rewritten to be re-indexed under the new analyzers. Check `Warning` headers and effective config for managed settings. |
| Delete | `DELETE /_slice_collection/{collection}`; confirm writes are stopped along with scope, retention, and recovery plans first. Never substitute standard index `DELETE`. |

Collection names must use lowercase letters, digits, and hyphens following ES index naming rules, up to 128 UTF-8 bytes. Always access data through Collection names or aliases rather than constructing internal physical index names. After changing analyzers, validate with both newly written and legacy sample docs; if existing data must adopt the new analyzer, plan a rebuild and cutover.

Sources: `DOC-COLLECTION-PLAN`, `DOC-COLLECTION-CONFIG`, `DOC-CAP-REST`.

<a id="default"></a>
## Default Slice and Auto-Creation

Setting `"default_slice": "main"` when creating a single-table Collection automatically creates `main`; requests omitting routing target only `main` and never scan all Slices. A Collection without a default can bind one once via `_update`:

```http
POST /_slice_collection/notes/_update
{"default_slice":"main"}

GET /_slice_collection/notes
```

Before binding, audit existing config, every call site omitting routing, and single-Slice capacity/concurrency limits because the binding cannot be renamed or cleared afterward. Explicit `_slice` or SDK `routing` takes precedence; passing both returns `400`, and omitting scope with no `default_slice` also returns `400`. When expanding to multiple Slices, pass explicit scope on every read and write so omitted routing does not silently land in the default Slice.

`auto_create_slice` defaults to `true` and controls whether missing Slices are created on write independently of `default_slice`. Index, Create, Update, and corresponding Bulk write actions can trigger auto-creation; GET, Search, and Delete never do. **Creating a Slice does not create a missing document**: standard Update is not an unconditional upsert—evaluate `doc`, `upsert`, and `doc_as_upsert` semantics normally. Disabling `auto_create_slice` does not affect existing Slices, but missing Slices must be registered before writing. A single Bulk request can auto-create at most `512` new Slices; excess items return per-item `429`.

Deleting the default Slice leaves `default_slice` configured on the Collection: unscoped reads against the deleted default return `404`, while subsequent writes or updates can recreate it if `auto_create_slice` is enabled. Before decommissioning a business space, stop writes and drain retry queues; avoid disabling `auto_create_slice` Collection-wide solely to retire one Slice. Deletion does not act as a permanent write lock.

Sources: `DOC-DEFAULT-CREATE`, `DOC-DEFAULT-BINDING`, `DOC-COLLECTION-AUTO`, `DOC-FAQ-DELETE`.

<a id="slices"></a>
## Register, Paginate, and Delete Slices

```http
PUT /_slice_collection/notes/slices/user-a
PUT /_slice_collection/notes/slices
{"slices":["user-a","user-b"]}

GET /_slice_collection/notes/slices?prefix=user-&page_size=10
GET /_slice_collection/notes/slices/user-a?include_doc_count=true
DELETE /_slice_collection/notes/slices/user-a
```

The examples above are independent request shapes (with JSON bodies paired to their respective requests). Slice names must be 1-128 characters, starting and ending with an ASCII letter or digit, containing only ASCII letters, digits, `.`, `_`, or `-`; `_all` and `:` are reserved. Physical sharding is fully managed, so pass only supported business fields on registration. Even when batch registration returns HTTP `200`, inspect `errors` and `items` (`created` and `noop` indicate success) while preserving input-to-item mapping. Transient `503` immediately after Collection creation can reflect readiness delay—apply bounded backoff and collect evidence for support if it persists.

| Parameter | Endpoint | Default and Constraints |
| --- | --- | --- |
| `page_size` | `/slices` list | Default `10`, range `1-10000`, sorted ascending by name. |
| `prefix` | `/slices` list | Optional prefix filter; subsequent pages must repeat the exact initial `prefix`. |
| `cursor` | `/slices` list | Pass the URL-encoded `next_cursor` from the previous response; never fabricate cursors. |
| `include_doc_count` | `/slices/{slice}` detail | Default `false`; `true` returns current document count; passing it on the list endpoint returns `400`. |

For large initial imports, prefer create-on-write or small registration batches followed immediately by writes instead of pre-registering huge numbers of empty Slices at once. After deletion, data becomes immediately unsearchable while storage is reclaimed asynchronously; do not promise immediate billing reduction. See [Copy Slice](#copy) for `409` conflicts when deleting a target occupied by a Copy job.

Sources: `DOC-COLLECTION-REGISTER`, `DOC-SLICE-LIST`, `DOC-FAQ-ERRORS`.

<a id="warm"></a>
## Cold-Query Cache Prewarming

`POST /{collection}/_warm_slice` prewarms a single Slice ahead of anticipated concentrated query traffic. It covers only searchable data, so verify search visibility for recently written documents first. Prewarming consumes query cache and object-storage read bandwidth; cache entries are evicted by heat, with no guarantee of permanent residency or fixed speedup.

| URL Parameter | Default and Applicability |
| --- | --- |
| `_slice` or `slice` | Required (choose one); single Slice name. |
| `wait_for_completion` | Default `false` (returns task ID immediately); `true` waits synchronously and returns stats. |
| `timeout` | No declared default; synchronous wait cap (e.g., `25s`), must be shorter than client `request_timeout`. |
| `store_result` | Default `false`; set `true` on async calls to persist results for `GET /_tasks/{task_id}`. |

```http
POST /notes/_warm_slice?_slice=user-a&wait_for_completion=false&store_result=true

GET /_tasks/{returned_task_id}

POST /notes/_warm_slice?_slice=user-a&wait_for_completion=true&timeout=25s
```

Choose either async or sync submission per task rather than firing both back-to-back. Async mode fits online triggers where cache warms while the user prepares requests, without guaranteeing completion before the first query arrives; sync mode fits batch flows that wait for completion. Receiving a task ID proves submission only—check completion, `error`, and stats via `/_tasks/{task_id}`, and never pass a Copy ID into `/_tasks`. On synchronous responses, check `_shards.failed == 0` and `ranges_skipped == 0` (plus `ranges_warmed > 0` for non-empty targets), alongside `segments_matched`, `ranges_requested`, `ranges_warmed`, `ranges_skipped`, `bytes_requested`, and `docs_read`. If any ranges were skipped, do not claim full cache loading; if stats are zero, verify Slice scope and searchable data.

`25s` is an example, not a default. If synchronous waiting times out or an async task result cannot be read, preserve the original request, task ID, and timeline and reconcile within a bounded budget—never assume cancellation or immediately resubmit. Task retention period and completion SLA remain undocumented gaps. After successful prewarming, re-run the business query on the same scope and evaluate quality and latency separately; never mix prewarming into read-only evidence collection.

Sources: `DOC-WARM-API`, `DOC-WARM-CAUTIONS`, `DOC-CAP-REST`.

<a id="copy"></a>
## Copy Slice: Submit, Poll, Cancel, and Verify

Copy Slice duplicates currently searchable documents from a source Slice to a destination Slice within the same Collection. It is not CDC or cross-system migration; source data is not modified and remains readable and writable, though copying consumes read/write resources so zero load impact cannot be promised. Treat examples below as standalone authorized operations.

Copying relies on reading `_source` to reconstruct the target. If the Collection disables `_source`, configures `_source.includes`, or excludes searchable fields via `_source.excludes`, submission fails with `400`; inspect Mapping first and never look for hidden bypass flags from other products. If storage representation must change, plan a separate rewrite, verification, and cutover.

```http
POST /_slice_collection/notes/slices/user-a/_copy/user-a-eval?wait_for_completion=false
{"workers":8,"batch_size":5000,"requests_per_second":-1}

GET /_slice_collection/notes/_copy/{copy_id}
POST /_slice_collection/notes/_copy/{copy_id}/_cancel
```

| Parameter | Location | Default and Range |
| --- | --- | --- |
| `wait_for_completion` | URL | `true`; `false` returns `202` and `copy_id`. |
| `timeout` | URL | Default `30s`; explicit values should be shorter than client HTTP timeout. Wait timeout returns `202` with `timed_out: true` while copying continues in background. |
| `workers` | Body | Auto-selected; explicit range `1-64` (`8` is an example, not a universal recommendation). |
| `batch_size` | Body | Default `5000`, range `1-10000`. |
| `requests_per_second` | Body | Default `-1` (unlimited), in documents per second. |

Poll using the returned `status_url` or URL-encoded `copy_id`; never reuse example IDs or treat `copy_id` as a `/_tasks` ID. `RUNNING` and `CANCELLING` are non-terminal. `SUCCEEDED`, `FAILED`, and `CANCELLED` all have `completed: true`, yet only `SUCCEEDED` means success; inspect `error` on `FAILED`. Cancellation leaves the destination Slice and partially copied documents in place rather than rolling back; schedule cleanup under separate authorization. After `SUCCEEDED`, verify business contents with both GET and Search separately—completion does not imply immediate search refresh.

If the target Slice is non-empty or occupied by an active copy or delete job, submission returns `409`. A `status_url` inside a `409` body belongs to the existing occupying job and does NOT mean the new request was accepted; never attribute that job's success to the new request and never auto-cancel it. Wait for the occupying job to finish or pick a fresh destination (deleting an existing target requires explicit authorization). Deleting a target Slice during an active copy returns `409`, whereas deleting the source Slice is NOT blocked and causes the copy to fail—never test completion by deleting the source. Enforce a total polling budget; never resubmit when submission status is unknown, and inspect partial destination state before planning a rerun after failure.

Sources: `DOC-COPY-SCOPE`, `DOC-COPY-STATUS`, `DOC-COPY-CONFLICT`.

<a id="c-alias"></a>
## Aliases and Traffic Cutover

Manage logical Collection aliases within the application using `GET`/`PUT`/`POST`/`DELETE /{collection}/_alias/{name}` and `POST /_aliases`. Before cutover, verify alias members, field mappings/models, routing, and read/write targets. Aliases do not add authorization or Slice scoping and do not catch up incremental writes. Do not inherit undocumented multi-member write, atomicity, or conflict guarantees from standard Elasticsearch. Always prepare pre-cutover reconciliation, post-cutover write routing, and rollback backfill plans.

Sources: `DOC-COLLECTION-CONFIG`, `DOC-CAP-REST`, `DOC-OVERVIEW-ISOLATION`.
