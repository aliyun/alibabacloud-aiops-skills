# Foundations and First Onboarding

<a id="model"></a>
## Build the Data Model from Business Goals

A document is a JSON business record, and a Mapping defines how documents and fields are stored and indexed (`K-CONCEPT-1`, `C-CONCEPT-MAPPING`). Use `text` for full-text search, `keyword` for exact filtering, sorting, and aggregations, and `dense_vector` for precomputed embeddings; exact supported types are governed by the capability whitelist.

A Collection is a logical table sharing one Mapping, a Slice is a business partition within that Collection, and Backing is the platform-managed physical implementation. Business primary identity is Collection + business Slice + `_id`, allowing the same `_id` to coexist across different Slices. Choose fixed typed fields vs `flattened` dynamic attributes based on query patterns. The application backend must validate access scope on every read, write, bulk, and aggregation request using trusted login identity and membership; Slice does not provide business RBAC. Group organizations, users, or knowledge bases according to schema, vector dimensions, lifecycle, and authorization requirements rather than merging solely by object count.

For new users, start with expected hit and exclusion examples, then separate exact filtering, full-text relevance, and semantic similarity. When migrating from another database or search engine, check numeric precision and time zones, null/missing values, array element correlation, transactionality, update/delete semantics, and incremental ordering. When chunking documents, preserve source document ID, chunk ID, and version, and define assertions for stale/duplicate chunks and cross-tenant isolation after updates or deletes. Generate embeddings in the application tier and keep model, dimensions, and similarity consistent between indexing and querying.

Sources: `DOC-OVERVIEW-MODEL`, `DOC-COLLECTION-PLAN`, `DOC-CAP-MAPPING`.

<a id="first"></a>
## First Indexing and Search Flow

First confirm the unified application Endpoint from the console, IP whitelist, and application credentials, and reuse client connections. If no target application exists yet, prepare an application provisioning plan first. The HTTP examples below illustrate request shapes for user execution; names and sample text are placeholders, credentials must come from the existing environment rather than chat input, and every `curl` or HTTP client call must include explicit connect and total timeout settings (for example, `--connect-timeout 10 --max-time 30`).

```bash
# Create a logical Collection; dynamic=strict is an example choice, not a claimed product default
curl --connect-timeout 10 --max-time 30 -u "$ES_USER:$ES_PASSWORD" -X PUT "$ES_ENDPOINT/_slice_collection/notes" \
  -H 'Content-Type: application/json' --data-binary @- <<'JSON'
{"mappings":{"dynamic":"strict","properties":{"title":{"type":"text"},"category":{"type":"keyword"},"embedding":{"type":"dense_vector","dims":4,"similarity":"cosine","index_options":{"type":"bbq_disk"}}}}}
JSON

# NDJSON action/document pairs with a trailing newline; Slice scope must come from backend auth
curl --connect-timeout 10 --max-time 30 -u "$ES_USER:$ES_PASSWORD" -X POST "$ES_ENDPOINT/_bulk" \
  -H 'Content-Type: application/x-ndjson' --data-binary @- <<'NDJSON'
{"index":{"_index":"notes","_id":"doc-1","_slice":"user-a"}}
{"title":"Refund policy","category":"service","embedding":[0.1,0.2,0.3,0.4]}
{"index":{"_index":"notes","_id":"doc-1","_slice":"user-b"}}
{"title":"Shipping policy","category":"delivery","embedding":[0.4,0.3,0.2,0.1]}
NDJSON

# Verify isolation by business identity; do not use internal _index or _routing from responses
curl --connect-timeout 10 --max-time 30 -u "$ES_USER:$ES_PASSWORD" "$ES_ENDPOINT/notes/_doc/doc-1?_slice=user-a"
curl --connect-timeout 10 --max-time 30 -u "$ES_USER:$ES_PASSWORD" "$ES_ENDPOINT/notes/_doc/doc-1?_slice=user-b"

# Wait for background search visibility before querying; do not force refresh on every write
curl --connect-timeout 10 --max-time 30 -u "$ES_USER:$ES_PASSWORD" -X POST \
  "$ES_ENDPOINT/notes/_search?_slice=user-a&allow_partial_search_results=false" \
  -H 'Content-Type: application/json' --data '{"query":{"bool":{"must":{"match":{"title":"Refund"}},"filter":{"term":{"category":"service"}}}}}'
```

Inspect `errors` and every item in the Bulk response. The two GET requests should return their respective documents, and the search request must remain within the authorized Slice while checking `timed_out` and `_shards`. Evaluate default real-time GET/MGet (noting rare background switchover windows that can briefly serve the previous auto-refreshed version) separately from near-real-time Search; documented "a few seconds" visibility is not a strict SLA. If a single logical table needs no business partitioning, configure `default_slice` at creation time. The 4-dimensional vector above is purely a syntax example and cannot validate recall quality for real embeddings; use the target embedding model for KNN and RRF.

Sources: `DOC-QUICK-1`, `DOC-QUICK-2`, `DOC-QUICK-3`, `DOC-QUICK-4`, `DOC-QUICK-5`, `DOC-OVERVIEW-VISIBILITY`.
