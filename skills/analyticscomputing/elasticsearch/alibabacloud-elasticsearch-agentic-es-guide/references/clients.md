# Java, Spring Data, Python, JavaScript, and Go Clients

<a id="versions"></a>
## Versions, Connections, and Request Shapes

Start by reading the project's `pom.xml`, Gradle build, `requirements.txt`, `go.mod`, lockfiles, client factory wrappers, and actual wire requests. Serverless documentation examples use Go and Python v9 (Python 9.5.x requires Python 3.10+), and JavaScript examples require Node.js 22+; these are example requirements rather than blanket compatibility guarantees across all versions, and standard edition `9.99.x` product labels or node-based client recommendations must not be treated as target dependencies. Prefer standard SDK methods with `routing` for routine CRUD and search, and use verified public low-level request entry points for Collection management, Slice registration, Copy Slice, and Warm Slice. Never invent `.slice()` builders or Spring Slice annotations.

Use the unified `ES_ENDPOINT` with credentials supplied through existing `ES_USER` and `ES_PASSWORD` channels, and reuse long-lived client instances per workload. A connection pool size of `100` is an example for high-concurrency setups—not the per-Slice `16` in-flight query limit, nor a universal requirement for every application. Never use compatibility mock endpoints for node sniffing or topology discovery, and never disable TLS verification to work around handshake errors.

Sources: `DOC-WRITE-CLIENT`, `DOC-OVERVIEW-COMPARE`, `BASE-SRC-CLIENT-ELASTIC-COMPATIBILITY`, `DOC-CLIENT-CONFIG`.

<a id="python"></a>
## Python Standard Methods, Low-Level Requests, and Helpers

```python
import os
from elasticsearch import Elasticsearch

client = Elasticsearch(
    os.environ["ES_ENDPOINT"],
    basic_auth=(os.environ["ES_USER"], os.environ["ES_PASSWORD"]),
    headers={"accept": "application/json"},
    request_timeout=30,
    max_retries=3,
    retry_on_status=(502, 503, 504),
    retry_on_timeout=False,
)
# authorized_slice and user_query come from trusted application context; illustrative snippet only
result = client.search(
    index="notes",
    routing=authorized_slice,
    query={"match": {"title": user_query}},
)
```

This client targets online queries; timeout and retry values are examples, not product defaults. Keep server-side `timeout` shorter than client `request_timeout`, inspect `search_timeout_exception`, and do not retry `429` or HTTP timeouts at the transport layer. Handle rate-limit `429` in the application layer with bounded jittered backoff after excluding timeouts; never retry timeout `429`. The Python client applies media-type compatibility headers: set matching `Accept` and `Content-Type` headers and inspect actual wire `compatible-with` versions rather than assuming `Content-Type` alone is sufficient. Use JSON vs NDJSON content types appropriately, keeping a trailing newline for NDJSON. Synchronous `BaseClient.perform_request(method, path, *, params, headers, body, ...)` is verified for 8.19.0 and 9.2.0; do not copy it blindly to `AsyncElasticsearch` without checking async signatures and `await` semantics.

```python
client.perform_request(
    "PUT",
    "/_slice_collection/notes",
    headers={"content-type": "application/json", "accept": "application/json"},
    body={"default_slice": "main", "mappings": {"properties": {"title": {"type": "text"}}}},
)
```

This shows a user-executed Collection creation shape. `helpers.bulk` and `helpers.streaming_bulk` accept `_routing` in input dicts and translate it to wire `routing`; raw NDJSON must never use `_routing`. Verified helper 8.19 `expand_action` metadata allowlists do not include `_slice`, so passing `_slice` directly in an action dict may leak into document `_source` or be shadowed rather than passed through. Check helper exceptions, return payloads, per-item `429` handling, budgets, ordering, and idempotency against the installed version; transport retries do not retry individual `429` items inside an HTTP `200` Bulk response.

Sources: `DOC-WRITE-CLIENT`, `DOC-WRITE-ROUTING`, `DOC-WRITE-BULK`, `BASE-SRC-CLIENT-PYTHON-BASE-8-19`, `BASE-SRC-CLIENT-PYTHON-BASE-9-2`, `BASE-SRC-CLIENT-PYTHON-HELPERS-8-19`, `DOC-FAQ-ERRORS`, `DOC-CLIENT-ISOLATION`.

<a id="javascript-go"></a>
## JavaScript and Go

In JavaScript, pass `routing` on standard methods and use `client.transport.request(params, options)` for extension APIs, placing NDJSON headers in the second `options` argument rather than in query params or document fields:

```javascript
const body =
  JSON.stringify({ index: { _index: "notes", _id: docId, routing: authorizedSlice } }) +
  "\n" +
  JSON.stringify(document) +
  "\n";
const response = await client.transport.request(
  { method: "POST", path: "/_bulk", body },
  { headers: { "content-type": "application/x-ndjson", accept: "application/json" } }
);
// Inspect response.items, errors, and each item's business identity
```

In bulk helpers, keep `onDocument` action metadata separate from document source so auxiliary fields like `sliceName` are not accidentally written into a `strict` Mapping; handle `onDrop` and per-item failures. Transport retries on network errors or `502`/`503`/`504` do not cover `429` or per-item Bulk `429`.

For Go, verify against the installed v9 API: pass business Slice via `Routing` on standard operations and `BulkIndexerItem.Routing` in bulk indexing, and use `client.Perform` for extension endpoints. Clone `http.DefaultTransport` before tuning pool parameters for your workload, and always close response bodies; check `AutoDrainBody` behavior for your exact version so unread bodies do not exhaust connections. In `BulkIndexer.OnFailure`, separate transport errors from per-item failures. Set query `RetryOnStatus` to `502`/`503`/`504` only, exclude `search_timeout_exception` before applying bounded backoff to rate-limit `429` in business logic, and enforce jitter plus a total retry budget when allowing `429` retries on write clients. Note that `MaxRetries: 0` falls back to the default `3` retries—use `DisableRetry: true` to disable retries, and configure `RetryOnError` to skip timeouts. Do not mix newer `NewTyped`/`New` functional options with legacy `NewClient(Config)`.

Sources: `DOC-WRITE-CLIENT`, `DOC-WRITE-ROUTING`, `DOC-WRITE-BULK`, `DOC-WRITE-EXAMPLE`, `C-GO-CONNECTING`, `DOC-CLIENT-ISOLATION`.

<a id="java"></a>
## Java Public Low-Level Extension Requests

Express public low-level extension calls using the actual `Request` and `RestClient` types of the project's installed client. The example below applies to legacy `org.elasticsearch.client.RestClient` (verified against 9.2.0 source and 8.19 docs) and must not be copied verbatim onto `Rest5Client` or another transport. For the typed Java API Client, verify the concrete underlying transport object first; when dependency version details are missing, deliver the HTTP contract and pending integration points without claiming the snippet compiles.

```java
import org.elasticsearch.client.Request;
import org.elasticsearch.client.Response;
import org.apache.http.entity.ContentType;
import org.apache.http.nio.entity.NStringEntity;

// Validate and URL-encode collection; businessSlice must come from backend auth
Request search = new Request("POST", "/" + collection + "/_search");
search.addParameter("_slice", businessSlice);
search.setJsonEntity(queryJson);
Response result = restClient.performRequest(search);

Request bulk = new Request("POST", "/" + collection + "/_bulk");
bulk.setEntity(new NStringEntity(
    "{\"index\":{\"_id\":\"doc-1\",\"routing\":\"" + businessSlice + "\"}}\n" +
    "{\"title\":\"Refund policy\"}\n", ContentType.create("application/x-ndjson")));
Response bulkResult = restClient.performRequest(bulk);
// Production code must serialize metadata via a JSON library, inspect errors/items, and manage resources/exceptions
```

String concatenation above only illustrates trailing-newline NDJSON framing; always serialize business inputs with a JSON serializer in real code. Do not mix Apache HttpComponents 4 entities with Apache 5. Verify `Rest5Client` vs legacy `RestClient` types, pool callbacks, and entity classes independently rather than renaming Apache 4 examples into Apache 5. Disable low-level automatic retries on the chosen transport where they would stack with application retries, and exclude `429` and request timeouts from automatic retries on online queries. Verify client expressiveness and server support separately, and carry Slice scope across all CRUD, MGet, Bulk, and background task paths—not only Search.

Sources: `BASE-SRC-CLIENT-JAVA-REQUEST-9-2`, `BASE-SRC-CLIENT-JAVA-REST-CLIENT-9-2`, `BASE-SRC-CLIENT-JAVA-REQUEST`, `DOC-WRITE-ROUTING`, `DOC-CLIENT-ISOLATION`.

<a id="spring"></a>
## Spring Data Call-Site Adaptation

Locate all `Repository`, `ElasticsearchOperations`/`Template`, `@Document`, `IndexOperations` auto-DDL, `save`/`saveAll`, refresh calls, pagination/PIT hooks, callbacks, and queues. Because standard index `PUT` is not open, replace startup index creation with an explicit Collection provisioning flow; inspect actual entity classes and installed Spring Data versions before deciding whether to adjust `createIndex` instead of recommending blind global edits. Verify every public repository entry point so default repository methods cannot bypass Slice scoping.

You can organize an application-owned adaptation layer using official Spring Data repository fragments. Names such as `ScopedDocuments` or `SliceHttp` are custom application interfaces, not Spring-provided Slice APIs: authenticate and authorize in the business layer -> pass the authorized Slice through the fragment -> issue verified public low-level requests -> evaluate results against Agentic ES Serverless contracts. Audit every CRUD, bulk, and background path before deciding which legacy repository methods can stay. Explicitly document business visibility and pagination consistency trade-offs when adapting refresh or PIT behavior rather than silently degrading semantics.

Sources: `BASE-SRC-CLIENT-SPRING-FRAGMENTS`, `BASE-SRC-CLIENT-SPRING-VERSIONS`, `DOC-CAP-POLICY`, `DOC-MIGRATION-PROCESS`.

<a id="isolation"></a>
## Connection Pools, Queues, and Timeouts for Mixed Workloads

When writes, fast online queries, and cold/heavy aggregations or exports coexist, instantiate separate underlying transports and connection pools, and isolate business thread pools or coroutine queues. Creating lightweight wrappers over a shared transport does NOT isolate connections: Python `options()`, JavaScript `child()`, and Java `withTransportOptions()` still share the parent pool. In Java, instantiate independent underlying `Rest5Client` or verified transport objects per workload class rather than counting high-level client wrappers.

Budget connection limits across the entire application, all replicas, per-Slice traffic distribution, and in-flight ceilings; a `heavyClient` setting of `4` connections per process is an illustrative example, not a platform limit. RRF and MSearch occupy multiple per-Slice slots, and enlarging pools never raises the per-Slice `16` in-flight query limit. For online queries, set both server-side `timeout` and a slightly longer client timeout; client disconnects do not guarantee immediate server cancellation, and neither client timeouts nor `search_timeout_exception` should be auto-retried. After changing pools or queues, measure fast-query queueing, write latency, error rates, and hot-Slice concurrency before claiming improvement.

Python transport status retries do not sleep between attempts, so restrict `retry_on_status` to `(502, 503, 504)` and handle rate-limit `429` in business queues or version-verified Bulk helpers. Confirm idempotency before retrying any write, and reconcile unknown outcomes first. Check exact methods against the project's installed SDK versions and clearly flag uncompiled snippets.

Sources: `DOC-CLIENT-ISOLATION`, `DOC-CLIENT-CONFIG`, `DOC-FAQ-ERRORS`.

<a id="supplements"></a>
## Applicability Conditions for Client Supplemental Facts

These client facts retain their individual sources and do not prove that Serverless supports every upstream Elasticsearch capability:

| Fact ID | Client Expression and Applicability Condition |
| --- | --- |
| `K-PY-1` | Official Python connection docs use the `basic_auth` 2-tuple; verify against installed version (`C-PY-AUTH`). |
| `K-JS-1` | Official JavaScript client expresses endpoints via `node`/`nodes` and credentials via `auth`; verify against installed version (`C-JS-NODE`, `C-JS-AUTH`). |
| `K-GO-1` | Current Go docs use `NewTyped`/`New`, functional options, and shared transport; do not mix with legacy `Config` API (`C-GO-CONNECTING`). |
| `K-JAVA-1` | Official Java docs separate API client, JSON mapper, and transport around `ElasticsearchClient`; do not fabricate extension methods (`C-JAVA-COMPONENTS`). |
| `K-SPRING-1` | Verified Spring Data 6.1.2 docs define `@Document.createIndex` controlling repository startup index creation, defaulting to `true` in the framework (not a product default) (`C-SPRING-DOCUMENT`). |

For method or product knowledge gaps, run targeted verification under the external reading rules; when dependency versions, wrappers, or wire payloads are missing, continue business evidence collection. Always label uncompiled, unconnected, and untested snippets honestly.
