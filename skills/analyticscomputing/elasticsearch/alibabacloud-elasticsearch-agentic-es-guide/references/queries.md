# Search, Aggregations, Pagination, and Templates

<a id="scope"></a>
## Query Scope and Core Endpoints

After trusted backend authorization, target either a single Slice or an explicit comma-separated Slice list; omitting scope targets only `default_slice` and never performs a global search. `_slice` and `routing` are mutually exclusive (`400` if both sent), `_all` and `project_routing` are unsupported, and `preference` is ignored with a `Warning` header without providing node affinity. Every Slice in a multi-Slice list must be authorized; field filters never replace backend authorization, and `post_filter` does not restrict aggregations. If any Slice in an explicit multi-Slice list is missing, the entire request defaults to `404`; pass `ignore_missing_slice=true` only when skipping missing Slices is acceptable to business completeness, noting the narrowed scope. For wide fan-out queries, weigh fan-out latency, completeness, and load without borrowing undocumented numeric caps from standard ES.

```http
POST /notes/_search?_slice=user-a,user-b&allow_partial_search_results=false
{"size":10,"query":{"bool":{"must":{"match":{"title":"Refund"}},"filter":{"term":{"category":"service"}}}}}

POST /notes/_count?_slice=user-a
{"query":{"term":{"category":"service"}}}
```

Search and Count accept `GET` or `POST`. Verify exact paths and parameters for Explain, Validate Query, `field_caps`, and Analyze against the capability whitelist. Check field, DSL, URL, and body whitelists first, then validate per-field execution guards—similar endpoint names do not guarantee identical parameter support. Always inspect `timed_out`, `_shards`, and business scope; HTTP `200` and hit counts alone do not prove result completeness.

Sources: `DOC-SEARCH-SCOPE`, `DOC-CAP-REST`, `DOC-CAP-URL`, `DOC-CAP-BODY`, `DOC-COLLECTION-REGISTER`.

<a id="vector"></a>
## Vector KNN, Hybrid RRF, and Quality Trade-offs

Generate embeddings in the application tier and store them in `dense_vector` with matching dimensions, similarity, and `bbq_disk`. Supply `query_vector` from the same model at query time; standalone `_knn_search` is outside the REST whitelist. Do not rely on server-side `query_vector_builder` (`text_embedding`/`embedding`) inference, and do not assume upstream `inference_id`/`query` support on `sparse_vector`.

```http
POST /notes/_search?_slice=user-a&allow_partial_search_results=false
{"size":10,"knn":{"field":"embedding","query_vector":[0.1,0.2,0.3,0.4],"k":10,"num_candidates":100,"filter":{"term":{"category":"service"}}}}

POST /notes/_search?_slice=user-a&allow_partial_search_results=false
{"retriever":{"rrf":{"retrievers":[{"standard":{"query":{"bool":{"must":{"match":{"title":"Refund"}},"filter":{"term":{"category":"service"}}}}}},{"knn":{"field":"embedding","query_vector":[0.1,0.2,0.3,0.4],"k":10,"num_candidates":100,"filter":{"term":{"category":"service"}}}}],"rank_window_size":50,"rank_constant":60}},"size":10}
```

Check DiskBBQ parameter precedence, candidate floor, and shared `rrf.filter` rules before tuning. All numeric values above are illustrative examples (`rank_constant: 60` matches the documented default, not a universal recommendation), and the 4-dimensional vector is purely syntactic. Place KNN pre-filters in `knn.filter`, and enforce identical business filters and authorized Slice scopes across every RRF branch—never filter only the full-text branch. Tune `k` and `num_candidates` on a fixed business query set while measuring recall, latency, and load together without promising fixed improvements. Do not copy unconfirmed modes or caps from standard ES, and keep undocumented self-service vector-grouping settings as open gaps.

Sources: `DOC-SEARCH-KNN`, `DOC-RRF-PARAMETERS`, `DOC-CAP-DSL`, `DOC-MIGRATION-PROCESS`, `DOC-DISKBBQ-PARAMETERS`.

<a id="pagination"></a>
## Aggregations, MSearch, and Export

Choose supported bucket and metric aggregations from the capability whitelist. Aggregations outside the whitelist are unsupported—never inherit upstream `nested`/`children` or pipeline aggregations; if computing post-processing in the application tier, verify full-bucket coverage, pagination, and math semantics. Backend authorization applies to aggregations as well; never use `post_filter` to isolate aggregation data.

For MSearch, use `GET`/`POST /_msearch` or `/{collection}/_msearch` with paired header/body NDJSON lines and a trailing newline. Pass authorized scope on every sub-request and inspect `responses[].error`, `timed_out`, and `_shards.failed` rather than equating outer HTTP `200` with sub-request success.

For stateless deep pagination, prefer `sort` plus `search_after` with a stable business unique tie-breaker field (such as an explicit `doc_id`) rather than sorting on metadata `_id`; because PIT is unsupported, do not promise cross-page snapshot consistency under concurrent writes. For fixed-snapshot bulk export, use Scroll and validate concurrent-write semantics:

```http
POST /notes/_search?_slice=user-a&scroll=1m&allow_partial_search_results=false
{"size":100,"sort":["_doc"],"_source":{"exclude_vectors":false},"query":{"match_all":{}}}

POST /_search/scroll
{"scroll":"1m","scroll_id":"RETURNED_SCROLL_ID"}

DELETE /_search/scroll
{"scroll_id":["RETURNED_SCROLL_ID"]}
```

Pass the latest `_scroll_id` until `hits.hits` is empty, and always clear scroll contexts in a `finally` block; `1m` and `100` are examples. To export vectors, set `_source.exclude_vectors: false` and verify precision. Scroll creation and cleanup are stateful operations that must not be mixed into automatic read-only evidence collection; limit consistency and retention claims to documented and observed behavior.

Sources: `DOC-CAP-AGGREGATIONS`, `DOC-SEARCH-PAGING`, `DOC-SEARCH-MSEARCH`, `DOC-CAP-POLICY`.

<a id="expensive"></a>
## Expensive-Query Guard and Mustache Templates

`search.allow_expensive_queries=false` is platform-managed and should not be disabled. `wildcard`, `regexp`, and `fuzzy` on plain `keyword`/`text`/`flattened` fields—including equivalent `q`, `query_string`, or `match` syntax—can return `400`; use a dedicated `wildcard` field instead. For `prefix` or `match_bool_prefix`, use `text` with `index_prefixes` or `search_as_you_type`/`wildcard`, noting prefix length caps and case sensitivity; prefix optimization never unlocks arbitrary regex or fuzzy queries. Run `range` queries only on strongly typed numeric, `date`, or `ip` fields, and never assume `index: false` fields are searchable. Changing field types generally requires a new field or Collection, backfill, and cutover without guaranteeing identical scoring.

Mustache template IDs must be 1-200 characters using lowercase letters, digits, `.`, `_`, or `-`, with UTF-8 source up to `10240` bytes. Supported paths include `PUT`/`POST`/`GET`/`DELETE /_scripts/{id}`, `GET`/`POST /{collection}/_search/template`, `GET`/`POST /_render/template[/{id}]`, and MSearch template routes. Saving or rendering a template does not guarantee the rendered DSL passes capability whitelists and expensive-query guards, and Mustache does not imply dynamic Painless scripting is open.

```http
PUT /_scripts/title-search
{"script":{"lang":"mustache","source":"{\"query\":{\"match\":{\"title\":\"{{q}}\"}}}"}}

POST /notes/_search/template?_slice=user-a
{"id":"title-search","params":{"q":"Refund"}}
```

Sources: `DOC-WILDCARD-CHOICE`, `DOC-CAP-TEMPLATE`, `DOC-SEARCH-TEMPLATE`.
