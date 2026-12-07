# Vector Parameters and Hybrid Search Trade-offs

<a id="diskbbq"></a>
## DiskBBQ Parameter Precedence and Scope

First confirm the target `dense_vector` uses `bbq_disk` with matching model, dimensions, and similarity, and rule out scope, visibility, and filter differences. DiskBBQ performs coarse filtering on quantized vectors followed by rescoring with original vectors as configured; exposed parameters support workload-specific measurement trade-offs without fixed recall, latency, or memory guarantees.

| Parameter | Default, Range, and Precedence |
| --- | --- |
| Query `visit_percentage` / Mapping `index_options.default_visit_percentage` | Default `0.0`, range `0-100`. Query value overrides Mapping; when effective value is greater than `0`, search scans by percentage and `num_candidates` no longer governs scan ratio. Setting `0` explicitly in the query switches back to candidate-count mode. |
| `rescore_vector.oversample` | Default `10.0`; query accepts `0` (disable rescore) or `>= 1`; Mapping accepts `0` or `1-10`. Query overrides Mapping; increasing oversample raises rescoring work. |
| `num_candidates` and `k` | When `visit_percentage=0` and rescoring is enabled, the effective candidate floor is `max(num_candidates, k * oversample)`. Lowering `num_candidates` below `k * oversample` alone does not shrink candidates; when a large explicit `num_candidates` is set, lowering `oversample` alone reduces rescored items without shrinking coarse scan scope. |

Both `visit_percentage` and `rescore_vector` are supported in top-level `knn`, `retriever.knn`, and `knn` sub-clauses inside `retriever.rrf`.

```http
POST /notes/_search?_slice=user-a&allow_partial_search_results=false
{"size":10,"knn":{"field":"embedding","query_vector":[0.1,0.2,0.3,0.4],"k":10,"num_candidates":100,"visit_percentage":0,"rescore_vector":{"oversample":10},"filter":{"term":{"category":"service"}}}}
```

The numbers and 4-dimensional vector above are syntax examples, not universal recommendations. Read effective Mapping defaults before overriding at query time. To reduce both coarse scan and rescore work in candidate-count mode, evaluate `oversample` and explicit `num_candidates` together so `num_candidates` does not continue dominating the `max(...)` formula; never claim scan reduction after lowering only one parameter. Documentation also notes that in `bbq_disk`, raising `num_candidates` past `k * oversample` has limited effect on scan scope; to materially increase recall, evaluate `visit_percentage` or `oversample` rather than assuming linear scaling with `num_candidates`.

Tune one factor at a time on a fixed model, dataset, filter, scope, and query set while measuring expected hits/ranking, latency, and resource load. Without a labeled evaluation set, report only observations and do not promise quality gains. Threshold changes do not rewrite stored vectors and cannot fix model or dimension mismatches; do not borrow vector-cluster toggles from other ES forms.

Sources: `DOC-DISKBBQ-PARAMETERS`, `DOC-DISKBBQ-POSITIONS`, `DOC-DISKBBQ-MAPPING`, `DOC-SEARCH-KNN`.

<a id="rrf"></a>
## RRF Filtering, Candidate Window, and Concurrency

Use RRF (Reciprocal Rank Fusion) when both full-text and vector signals provide meaningful business relevance; validate each branch's standalone quality first. Place shared filters in `rrf.filter` so they apply to all branches; place branch-specific filters in `standard.query.bool.filter` and `knn.filter` respectively. Every branch must carry the same backend-authorized Slice scope, and `post_filter` does not restrict aggregations.

```http
POST /notes/_search?_slice=user-a&allow_partial_search_results=false
{"size":10,"retriever":{"rrf":{"retrievers":[{"standard":{"query":{"match":{"title":"Refund"}}}},{"knn":{"field":"embedding","query_vector":[0.1,0.2,0.3,0.4],"k":10,"num_candidates":100}}],"filter":{"term":{"category":"service"}},"rank_window_size":50,"rank_constant":60}}}
```

`rank_window_size` controls how many candidates per branch enter fusion and must be at least the outer `size`; `50` is an example, and documentation suggests evaluating `2x-5x` of `size`. `rank_constant` defaults to `60`, fusing ranks via `1 / (rank_constant + rank)`. For multi-Slice queries, enumerate and authorize every Slice explicitly. Each RRF branch and MSearch sub-request consumes multiple slots from the per-Slice in-flight query limit (`16`), so never count a multi-branch HTTP call as a single slot. When enlarging windows or adding branches, validate quality, latency, and hot-Slice concurrency; isolate heavy queries into separate pools and preserve online headroom.

Sources: `DOC-RRF-REQUEST`, `DOC-RRF-PARAMETERS`, `DOC-FAQ-CONCURRENCY`.
