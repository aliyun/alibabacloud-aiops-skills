# Adoption and Tuning Decisions

<a id="design"></a>
## Choose the Business Model Before Parameters

Follow the Agentic ES methodology driven by business objectives, data distribution, search quality, and concrete evidence. The Serverless user-facing surface is Collection and Slice: configure `default_slice` for a single logical table, and use backend-authorized explicit Slice scopes for multi-tenant workloads. Split into separate Collections when schemas or vector dimensions conflict, factoring in lifecycle and organizational isolation; do not arbitrarily fragment business spaces solely to work around rate limits.

Choose full-text search, exact filtering, KNN, or RRF based on expected hit and exclusion sets. Check supported field types, Query DSL, aggregations, and expensive-query guards first. Design dynamic tenant attributes (such as `flattened`) around exact string matching and array-flattening semantics; where array element correlation or dynamic scripting is not equivalent, propose application-side precomputation or document splitting while stating the semantic trade-offs. Embeddings are generated on the application side; switching models requires recomputing vectors, verifying dimension compatibility, and planning data cutover.

Sources: `DOC-COLLECTION-PLAN`, `DOC-SEARCH-CHOICE`, `DOC-WILDCARD-CHOICE`.

<a id="tuning"></a>
## Quotas, Warm/Cold Latency, Visibility, and Cost Trade-offs

| Evidence and Symptom | Recommendation, Scope, Cost, and Verification |
| --- | --- |
| Hot-Slice rate limit `429` (first exclude `search_timeout_exception`) | Documented limit is `16` concurrent in-flight queries per Slice, not QPS or client pool size. Inspect latency, in-flight concurrency, and retry amplification; add application-side queuing and bounded backoff, then verify error rate and tail latency. |
| Write item `429` | Per-Slice index/update/delete shares `32 MiB/s`, and a single write to the same Slice must not exceed `32 MiB` (a single request exceeding `32 MiB` to one Slice can also return `429`). Start Bulk batches at `2-5 MiB`, verify actual serialized byte size, and retry only failed items. |
| HTTP `413` | Single HTTP request body limit is `100 MiB`. Split batches; never treat `100 MiB` as a recommended batch size or confuse `32 MiB/s` with the HTTP body limit. |
| Client connection pool example `100` | Client pool examples are not concurrency quotas. Size pools using cross-Slice traffic distribution and connection-reuse evidence; expanding the pool does not bypass hot-Slice limits. |
| Cannot search right after write | Check per-item write status, identity/scope, filters, and timeline first. Verify real-time GET/MGet (with rare background failover caveat) separately from near-real-time Search; do not force explicit `_refresh` on every write. |
| Query timeout `429` | Do not retry when the error is `search_timeout_exception`. Optimize the query or tune server-side `timeout` within business tolerance with client-side headroom; do not treat timeouts as rate limiting by growing pools. |
| Mixed-workload queueing | Isolate writes, fast online queries, and heavy/cold queries using separate underlying client transports/connection pools and business queues; lightweight client wrappers sharing a pool do not isolate traffic. |
| Vector tuning changed with no effect | Check DiskBBQ precedence (`visit_percentage` vs `num_candidates`) and candidate floor (`max(num_candidates, k * oversample)`), rule out model/filter/scope drift, then validate on a fixed query set. |
| Slow first query, fast repeat queries | Cache warmup is a candidate. After ruling out connection setup, queueing, and query complexity, schedule prewarming ahead of expected traffic; verify warm stats and re-measure under identical conditions without promising cache residency or fixed speedup ratios. |
| Config update shows no effect | Check `Warning` headers and read back effective config. Managed parameters do not take effect via retries or alternate paths; do not recommend tuning Backing, `max_slices_per_shard`, replicas, or `refresh_interval`. |
| Billing or recovery questions | Record billing/usage figures, target resources, and timestamps; escalate to support when specific product rules are absent. Never infer cost or SLA solely from the Serverless name or deletion acknowledgement. |

Slice planning guidance: keeping a single Slice under `10 GB` is an empirical guideline, not a hard limit; a single logical table still shares per-Slice write and query quotas. Hash bucketing can relieve capacity or write throughput, but multi-bucket queries still touch every queried bucket. To relieve query hotspots, partition by an immutable business key that queries can target directly (such as fixed time windows or sub-knowledge bases); querying all buckets does not reduce per-Slice concurrency usage. New time windows or empty buckets may not exist yet; decide whether to pass `ignore_missing_slice=true` based on business completeness requirements.

Pair every recommendation with its applicability conditions, which requests or data it actually affects, potential resource trade-offs, and a verification method. Distinguish clearly between example values, defaults, and recommendations; without workload data, do not prescribe an optimal concurrency or batch size, and do not run tuning experiments automatically.

Business measurement methodology: hold the model/dimensions, dataset, filters, query scope, concurrency, and network path constant before comparing first vs repeated runs or pre-warm vs post-warm runs. Record client latency, server `took`, P50/P95/P99, errors, queue depth, and recall/ranking quality separately. Diagnostic queries themselves can warm caches; without a comparable cold state, verify only the workflow and do not treat subsequent runs as cold-state evidence. Choosing these metrics does not imply the product provides specific monitoring APIs, capacity guarantees, or latency SLAs.

When business tests have not been executed, deliver only the measurement plan and leave prewarming and experiments to the user under existing authorization. Stop experiments and retain the baseline if latency, quality, error rate, or authorization boundaries degrade; leave explicit gaps where pricing, cache retention duration, or quota-adjustment rules lack evidence.

Sources: `DOC-COLLECTION-REGISTER`, `DOC-FAQ-ERRORS`, `DOC-WRITE-BULK`, `DOC-CAP-MAPPING`, `DOC-WRITE-TASKS`, `DOC-COPY-STATUS`, `DOC-MIGRATION-PROCESS`, `DOC-CLIENT-ISOLATION`, `DOC-WARM-API`.
