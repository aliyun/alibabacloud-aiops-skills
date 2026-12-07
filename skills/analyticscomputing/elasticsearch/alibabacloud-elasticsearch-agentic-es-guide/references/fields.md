# Field Modeling and Tenant Custom Attributes

<a id="choice"></a>
## Choose Field Types Based on Actual Queries

A Collection shares a single Mapping—Slices do not have independent schemas. The default field-count limit per Collection is `1000`, beyond which writes adding new fields fail; letting multiple tenants create arbitrary `object` sub-keys consumes this shared budget. Declare core fixed fields explicitly; top-level `dynamic: "strict"` is a production recommendation, not a product default. Split into separate Collections when core field types or vector dimensions conflict, and use `flattened` to absorb heterogeneous tenant custom attributes under a shared core model.

| Requirement | Field Type and Applicability Boundary |
| --- | --- |
| Full-text relevance and highlighting | `text`; not a substitute for exact codes or IDs. |
| Fixed tags, categories, and statuses | `keyword`; use numeric types for numeric comparisons and `date` for date ranges. |
| Equality, multi-value, exists, and grouping on custom attributes | `flattened`; if JSON only needs verbatim readback without search, consider `object` with `enabled: false`. |
| Arbitrary wildcard or regexp search | `wildcard`; never attempt to disable the platform expensive-query guard on plain `keyword`/`text`. |
| Prefix autocomplete | `text` with `index_prefixes`, or `search_as_you_type` / `wildcard`; verify actual tokens and prefix length bounds. |
| Semantic search | Explicit `dense_vector` / `sparse_vector` with application-generated vectors; verify types and query whitelist separately. |

Sources: `DOC-COLLECTION-PLAN`, `DOC-FLATTENED-CHOICE`, `DOC-CAP-MAPPING`, `DOC-FLATTENED-MODEL`.

<a id="flattened"></a>
## Flattened Write, Filter, and Result Semantics

```http
PUT /_slice_collection/notes
{"mappings":{"dynamic":"strict","properties":{"title":{"type":"text"},"metadata":{"type":"flattened","depth_limit":20,"ignore_above":256}}}}

PUT /notes/_doc/doc-1?_slice=user-a
{"title":"Refund guide","metadata":{"dept":"after-sales","version":20,"author":{"name":"alice"}}}

POST /notes/_search?_slice=user-a&allow_partial_search_results=false
{"query":{"term":{"metadata.author.name":"alice"}},"aggs":{"by_dept":{"terms":{"field":"metadata.dept"}}}}
```

The creation request above is an illustrative standalone example—never blindly recreate an existing Collection. Confirm per-item write success, wait for search visibility, and validate expected hit and exclusion sets. Leaf values at any nesting depth are indexed as unanalyzed, case-sensitive strings (including numbers and booleans), while `_source` preserves original structure and JSON types. The entire `flattened` subtree counts as a single Mapping field rather than generating one mapping entry per dynamic key.

Supported operations include sub-path `term`/`terms`/`exists`, whole-object `term`, exact full-string `match`, `knn.filter`, sub-key `terms` aggregations, and lexicographical sorting (for example, `"20"` sorts before `"5"`, not numerically). `flattened` does NOT support numeric/date range queries, full-text tokenization, or wildcard fuzzy matching; when those semantics are required, add explicit strongly typed fields and backfill/verify.

`depth_limit` defaults to `20`; exceeding nesting depth rejects the entire document with `400`. `ignore_above` defaults to unlimited, yet any single leaf value plus its key name exceeding `32766` bytes fails the entire write. Setting `ignore_above: 256` above is purely illustrative; leaves exceeding `ignore_above` are skipped from indexing while still stored in `_source`, so never infer searchability from `_source` readback, and never equate character thresholds with the underlying UTF-8 byte ceiling. Choose thresholds based on business value lengths and filtering needs.

`terms` aggregations and sorting on `flattened` build global ordinals across the entire field spanning all sub-keys across all tenants. Promote hot grouping attributes to top-level `keyword` fields and validate grouping results, ordering, and load separately—scoping a query to one Slice does not mean paying dictionary cost only for that Slice's keys. Avoid dots in dynamic key names and avoid mixing scalars and objects under the same path. Arrays of objects are flattened and lose per-element multi-field correlation, so `flattened` cannot replace `nested`; validate application precomputation or document splitting against exact business semantics.

Sources: `DOC-FLATTENED-MODEL`, `DOC-FLATTENED-QUERIES`, `DOC-FLATTENED-CAUTIONS`.

<a id="patterns"></a>
## Prefix and Wildcard Search

`search.allow_expensive_queries=false` is platform-managed. `text` with `index_prefixes: {}` accelerates 1-5 character prefixes by default; tune `min_chars`/`max_chars` explicitly as needed (`max_chars` up to `19`). `search_as_you_type` supports prefixes up to `20` characters, whereas `wildcard` fields have no such prefix length cap. Prefixes outside the configured range can return `400`—inspect Mapping, analyzed tokens, and input length instead of retrying unchanged. Verify token and matching semantics whenever switching field types.

`wildcard` queries are case-sensitive by default; pass `case_insensitive: true` when needed. `wildcard` fields and `text` prefix optimization serve different purposes, and enabling `index_prefixes` does not permit arbitrary `regexp` or `fuzzy` queries. Changing a field type typically requires a new field or Collection, backfill, and cutover—never assume in-place changes take effect or preserve identical results.

Sources: `DOC-WILDCARD-CHOICE`, `DOC-WILDCARD-EXAMPLE`.
