# Stepwise Diagnostics and Evidence Collection

<a id="evidence"></a>
## Evidence Discipline and Tool Handoff

Select the relevant `D` branch from the observed symptom and expected behavior, advancing through "hypothesis -> minimal evidence -> confirm/exclude -> recommendation and verification." Define product/app, Collection, trusted Slice, document ID, and time window; collect only fields, sample sizes, and frequencies that can change the current decision, and stop collecting once evidence is sufficient.

Prefer existing raw requests, responses, and code with credentials and unrelated business fields redacted. Read only justified target configs, Mappings, Slices/documents, and bounded queries; note that `POST _search` is read-only yet can warm cold caches, so record measurement impact. Keep prewarming, explicit `_refresh`, Scroll lifecycle, writes, task cancellations, and config changes as separate authorized recommendations—never mix them into read-only diagnostics. Never treat compatibility mock health endpoints as real monitoring telemetry.

```http
GET /_slice_collection/notes
GET /notes/_mapping
GET /notes/_settings?include_defaults=true
GET /_slice_collection/notes/slices/user-a
GET /notes/_doc/doc-1?_slice=user-a
```

These are hypothesis-driven read shapes using backend-authorized names and scopes; never issue blanket full scans by default. Select available authorized tools (MCP, CLI, SDK) for collection, or supply minimal commands when tools are absent, labeling unexecuted reads as pending. For every blocking gap, specify "what is missing -> minimal next step -> what result confirms or excludes the hypothesis." Keep unresolved items open rather than substituting manual lookups for missing business evidence. Pair each recommendation with applicability conditions, expected response, and re-test criteria, and close only the chains involved in this task.

Sources: `DOC-CAP-REST`, `DOC-CAP-COMPAT`, `DOC-FAQ-ERRORS`.

<a id="d0"></a>
## D0: Connectivity, Authentication, and Media Types

1. Failure at DNS/TCP/TLS before reaching the service -> inspect unified Endpoint, proxy, certificate chain, and hostname; do not blame Slice routing. On `401`/`403` -> check application credential ownership, IP whitelist, and Collection permissions.
2. Service returns `400` media-type error -> capture actual wire `Accept` and `Content-Type` headers plus SDK version and verify `compatible-with` alignment; never disable TLS or blindly upgrade SDKs as a guess.
3. Stop condition: once evidence isolates the network or client layer, deliver targeted fixes and re-test checks; if the failure stage is unclear, gather minimal error body and timestamp evidence first.

Sources: `DOC-WRITE-CLIENT`, `DOC-WRITE-RESULTS`.

<a id="d1"></a>
## D1: Write Succeeded but Search Does Not Return the Document

1. Raw write or per-item Bulk failed -> go to [D4](#d4). Timeout with unknown outcome -> reconcile via stable business identity rather than claiming the write did not happen.
2. `GET` on the same Collection + Slice + ID returns missing -> inspect scope, ID, overwrite/delete sequence, and serialization. `GET` returns the expected doc -> inspect search filters, time windows, `timed_out`, and `_shards`. If `GET`/`MGet` briefly shows a stale version, check the timeline against rare background failover windows rather than jumping to data-loss conclusions.
3. URL `refresh` is ignored and provides no synchronous guarantee. Wait within a bounded business window; suggest explicit `_refresh` only for rare synchronous checks and never auto-execute it. Missing vectors in hits may also stem from `_source.exclude_vectors`.
4. Stop condition: once scope, write outcome, and visibility explain the symptom, provide a re-test plan; if invisibility persists past business tolerance, preserve the timeline for support rather than waiting indefinitely or refreshing on every write.

Sources: `DOC-OVERVIEW-FLOW`, `DOC-FAQ-ERRORS`, `DOC-SEARCH-PAGING`, `DOC-OVERVIEW-VISIBILITY`.

<a id="d2"></a>
## D2: Cold Queries and Cache Prewarming

1. Align query, dataset, scope, client latency, server `took`, and queueing. If both cold and warm runs are slow or connection setup dominates -> diagnose network, query complexity, or load first instead of assuming cache misses.
2. Slow first query followed by fast repeat queries -> cache is a candidate, while noting that diagnostic queries already altered the cold state. If a prewarm response exists -> separate async task submission from completion (`store_result=true` is required to persist async results); on sync results check `_shards.failed`, `ranges_skipped`, `segments_matched`, `ranges_warmed`, `docs_read`, and timeouts. Non-zero skipped ranges mean incomplete warming; zero stats require checking Slice scope and searchable data.
3. Follow the Agentic ES Warm Slice and `/_tasks` contract rather than Copy IDs or `preference`/replica affinity; prewarming affects resources and cold state, so leave execution to the user.
4. Stop condition: re-test under identical conditions checking both quality and latency; without a comparable cold baseline, confirm only workflow correctness without promising speedup ratios or cache residency.

Sources: `DOC-COPY-STATUS`, `DOC-OVERVIEW-FLOW`, `DOC-MIGRATION-PROCESS`, `DOC-WARM-API`, `DOC-WARM-CAUTIONS`.

<a id="d3"></a>
## D3: Settings Not Taking Effect, Capacity, or Hotspots

1. Capture the request, `Warning` headers, and before/after effective config. If top-level fields were stripped or Settings are platform-managed -> explain what actually took effect; do not retry the same write or probe alternate endpoints to bypass filtering.
2. Serverless does not port `max_slices_per_shard`, Backing counts, replica tuning, or `refresh_interval` workflows. Collection `_update` supports one-time `default_slice` binding (irreversible) and `auto_create_slice` (does not relocate existing data). Static `index.analysis.*` updates require `?reopen=true`, briefly blocking reads/writes across all Slices in the Collection and requiring rewrites for legacy docs—schedule during off-peak windows.
3. Persistent hotspots -> analyze Slice distribution, in-flight concurrency, latency, write bytes, and application queues; toggling auto-registration does not split hotspots or raise quotas. `10 GB` per Slice is an empirical guideline; querying all hash buckets does not lower per-bucket query concurrency, and partitioning by an immutable queryable business key requires validating business scope first.
4. Stop condition: do not prescribe tuning without effective config and distribution evidence; once confirmed as managed behavior, pivot to business modeling or support instead of inventing tunable knobs.

Sources: `DOC-CAP-MAPPING`, `DOC-COLLECTION-REGISTER`, `DOC-WRITE-BULK`, `DOC-COLLECTION-CONFIG`, `DOC-DEFAULT-BINDING`.

<a id="d4"></a>
## D4: Bulk Partial Failures, Identity Conflicts, and Throttling

1. HTTP `200` alone is insufficient -> collect `errors` and `items` (or MGet `docs` / MSearch `responses`) plus input correlation. Verify NDJSON line pairing, trailing newline, and standard SDK `routing` vs helper `_routing`.
2. Cross-Slice same-ID or post-search delete anomalies -> align Collection + business Slice + ID, checking whether internal `_index`/`_routing` from responses was fed back or whether background/batch paths dropped Slice scope.
3. Query `429` -> inspect `error.type` and `root_cause` first. `search_timeout_exception` is a timeout, NOT a rate limit: do not retry; inspect server `timeout`, client headroom, and query cost. For genuine throttling, analyze the per-Slice `16` in-flight limit (RRF and MSearch occupy multiple slots)—not QPS or pool size. Write `429` -> per-Slice index/update/delete shares `32 MiB/s` with a `32 MiB` single-request-per-Slice cap, and check whether a single Bulk auto-created more than `512` Slices; apply bounded backoff only to failed `429` items without replaying succeeded items.
4. Split payloads on `413` (`100 MiB` body limit). Classify create `409` and delete `404` per business expectations. Treat post-Collection-creation `503` as a readiness delay only when timing and error body match, under a bounded retry budget.
5. Separate client-side queueing from server slowness; verify mixed workloads use independent transports/pools/queues rather than shared wrappers. Never keep retrying confirmed timeouts; shed load first under sustained throttling.
6. Stop condition: once item, identity, and byte evidence is collected, deliver minimal fixes and verification checks; reconcile unknown outcomes before acting, without full re-imports or unbounded retries.

Sources: `DOC-WRITE-ROUTING`, `DOC-WRITE-BULK`, `DOC-WRITE-RESULTS`, `DOC-FAQ-ERRORS`, `DOC-CLIENT-ISOLATION`, `DOC-CAP-QUOTAS`.

<a id="d5"></a>
## D5: Permissions, Cross-Tenant Leakage, and Default Scope

1. On `403`, inspect credential-to-app ownership, target Collection/alias, IP whitelist, and exact error text; never recommend global wildcard grants.
2. Request succeeded with cross-tenant data -> trace trusted user identity/membership, Slice construction, every RRF branch, aggregations, and every batch item. Slice provides no RBAC, and `post_filter` does not isolate aggregations.
3. Missing hits or `400` -> check whether `default_slice` exists, whether explicit routing overrides it, and whether `_slice` and `routing` were sent together. Omitting scope never queries all Slices, and GET/Search never auto-create Slices.
4. Stop condition: verify scope with both positive (authorized) and negative (unauthorized) test cases; escalate unconfirmed permission rules to support rather than widening permissions to test isolation.

Sources: `DOC-OVERVIEW-MODEL`, `DOC-DEFAULT-CREATE`, `DOC-COLLECTION-REGISTER`, `DOC-OVERVIEW-ISOLATION`.

<a id="d6"></a>
## D6: DSL, Fields, Vector Recall, and Unexpected Results

1. Rule out scope, visibility, and dataset mismatches first, then compare Mapping, analyzers, filters, sorting, and actual DSL. Whitelisted fields and DSL clauses can still hit the expensive-query guard.
2. `prefix`/`wildcard`/`regexp`/`fuzzy` on standard `keyword`/`text` -> check `wildcard` field or `text.index_prefixes` (default 1-5 chars, `max_chars` up to 19); prefix optimization does not enable arbitrary wildcard or regexp queries. Account for rebuild and semantic costs when changing field types, and do not try to disable the platform guard.
3. `nested`, `join`, runtime fields, Painless, or server-side embeddings -> adapt in the application tier and validate correlation/computation semantics without claiming equivalence.
4. `flattened` filter or write anomalies -> check case sensitivity, lexicographical ordering, `depth_limit`/`ignore_above`, the `32766`-byte key-plus-leaf limit, and object-array flattening; never treat `_source` presence as proof of indexing. For slow high-frequency aggregations, evaluate cross-tenant global ordinals and promote key attributes to top-level `keyword`. For prefix failures, check `search_as_you_type` 20-char limit. For KNN/RRF issues -> verify model, dimensions, similarity, DiskBBQ precedence/candidate floor/two-parameter interaction, shared `rrf.filter`, and per-branch scope; measure quality and latency on a fixed query set. Keep undocumented self-service vector-grouping modes as open gaps.
5. Stop condition: without labeled evaluation data, do not promise recall gains; without applicability evidence, do not borrow standard-ES settings; change one factor at a time after evidence is in hand.

Sources: `DOC-CAP-MAPPING`, `DOC-WILDCARD-CHOICE`, `DOC-CAP-DSL`, `DOC-SEARCH-KNN`, `DOC-FLATTENED-CAUTIONS`, `DOC-DISKBBQ-PARAMETERS`, `DOC-RRF-PARAMETERS`.

<a id="d7"></a>
## D7: Copy Slice, Async Tasks, and Cancellation

1. Collect source, target, original request, returned ID/status, and timeline. Copy operates only on the currently searchable view within the same Collection and does not inherit standard-ES Branch or hidden Copy flags.
2. Copy wait timeout (`202` / `RUNNING`) continues in the background. `completed=true` can mean `FAILED` or `CANCELLED`—only `SUCCEEDED` indicates success. Poll via Copy `status_url`/`copy_id`, never `/_tasks`. On `400`, check `_source` config (disabled `_source`, `_source.includes`, or `_source.excludes` omitting searchable fields violates copy prerequisites). A `status_url` in a `409` error belongs to an existing occupying job, not the new submission; keep sync `timeout` shorter than the client timeout.
3. Verify destination with GET and Search separately—Copy neither refreshes the destination nor provides continuous sync. On `409`, check non-empty/occupied target. Keep polling `CANCELLING` to terminal state, noting cancellation keeps partial data; deleting the source during copy causes failure—never auto-delete source or destination. For By-query/Reindex, inspect `error`, `response`, and `failures` upon completion; cancellation never rolls back committed writes, and never auto-cancel or delete targets.
4. Stop condition: deliver verification only with terminal-state and data evidence; do not resubmit unknown outcomes, and run targeted checks when source representation or conflict details are missing.

Sources: `DOC-COPY-STATUS`, `DOC-WRITE-TASKS`, `DOC-COPY-CONFLICT`, `DOC-COPY-SCOPE`.

<a id="d8"></a>
## D8: Aliases, Pagination, Compatibility Mocks, and Restricted Endpoints

1. Locate the exact call site and full path: mock `200` responses only serve SDK handshake and do not reflect cluster health; do not invent `_cluster/state` variants; check unknown paths against the capability whitelist rather than inferring support from similar names.
2. Slice cursor mismatch -> preserve the exact `prefix` across pages (`page_size` default `10`, range `1-10000`), use `include_doc_count` only on single-Slice detail (`400` on list), and pass the returned `next_cursor` verbatim.
3. `410` on PIT, ILM, templates, Ingest, etc. -> switch to supported workflows while stating consistency or preprocessing trade-offs; never retry the same path via another SDK. Aliases apply only to authorized Collections within the app and never backfill data or add permissions.
4. Stop condition: produce a call-site checklist, mark unknown combinations as pending confirmation, and never generalize one endpoint's limit to all ES editions.

Sources: `DOC-CAP-REST`, `DOC-SLICE-LIST`, `DOC-SEARCH-PAGING`, `DOC-COLLECTION-CONFIG`.

<a id="d9"></a>
## D9: Deletion, Backup, and Recovery

1. Deletion `acknowledged` indicates logical deletion while physical space is reclaimed asynchronously; unchanged billing does not prove deletion failed, nor can immediate cost reduction be promised. Deleting a `default_slice` can be recreated by later auto-creating writes.
2. Snapshots and Restore are outside the supported whitelist; self-service recovery entry points, RPO/RTO, and recovery pricing lack documented contracts. Record business impact, timestamps, source/target identities, available backups/exports, and request receipts for support escalation without probing internal APIs.
3. Stop condition: provide verification steps for provable logical state, retain explicit gaps for physical reclamation or recovery guarantees, and never auto-delete or create resources.

Sources: `DOC-SLICE-LIST`, `DOC-CAP-POLICY`, `DOC-FAQ-DELETE`.
