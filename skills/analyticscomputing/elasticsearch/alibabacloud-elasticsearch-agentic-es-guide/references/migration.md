# Workload Migration Guide

<a id="migration-1"></a>
## Static Inventory

Start by reading only the code and configuration the user provides, using read-only inspection to locate actual call sites. Exclude build outputs and dependency directories according to the repository layout, and never run project build or test scripts. Focus on:

- Client libraries, frameworks, dependency versions, endpoints, authentication, and serialization layers.
- Index creation, index templates, Mappings, Aliases, ILM/lifecycle policies, shard counts, and replica settings.
- CRUD, Bulk, MGet, Search, Multi Search, Count, aggregations, KNN, pagination, and reindex workflows.
- Generation of `_id`, tenant fields, `routing`, and index names, plus downstream reuse of `_index` and `_routing` from responses.
- `refresh`, `_refresh`, `wait_for_active_shards`, `preference`, retry logic, and timeout settings.
- Concrete dependencies on PIT, cross-cluster search, ILM, DLS/FLS, alias filters/routing, plugins, and custom analyzers.

Do not ask the user to hand over an entire repository; when code is missing, request relevant call sites and redacted configs, and never claim to have inspected unprovided files.

Sources: `DOC-MIGRATION-PROCESS`, `DOC-FAQ-ERRORS`.

<a id="migration-2"></a>
## Compatibility Assessment and Data Organization

Classify every existing call site against Serverless capability limits, shared behavior contracts, and official client contracts as: **Retain**, **Adapt**, **Unsupported**, or **Pending Confirmation**. Adapt both standard ES and Agent Engine Edition requests item by item; Serverless exposes no standard index management APIs, and SDK compatibility does not mean all upstream APIs are open.

| Existing Layout | Target Design Analysis |
| --- | --- |
| Small set of standard indices, independent schemas, or global search | Convert to logical Collections. For single-table workloads, set or bind `default_slice` once (irreversible once set), validate per-Slice quotas, and retain compatible calls. |
| One index per tenant, knowledge base, or repository | Group by shared Mapping, business semantics, lifecycle, and authorization requirements to evaluate Collection + Slice. |
| Shared index filtered by tenant field | Identify the trusted source of tenant identity, compare Slice scoping strategies, and keep required business filters and backend authorization. |
| Vector database or offline clustering output | Distinguish explicit business-scope search from automatic vector-cluster routing; verify documented Serverless preconditions and never inherit undocumented auto-clustering toggles. |
| Other databases or search engines | Map field types, IDs, update semantics, and query semantics first, flagging capabilities without direct equivalents. |

Document why each legacy index maps to a Collection, `default_slice`, or explicit authorized Slices; verify shared Mappings, schemas, capacity, and quotas against Collection and capability rules. Keep knowledge gaps explicit rather than inferring live runtime behavior from source code; align product scope to the designated documentation baseline and verify target deployment separately.

Sources: `DOC-MIGRATION-PROCESS`, `DOC-FAQ-ERRORS`, `DOC-DEFAULT-BINDING`.

<a id="migration-3"></a>
## Code Adaptation Guidance

Pinpoint actual user files, classes, and methods, showing before/after snippets and rationale without writing directly to the user's repository:

- Verify `_slice`, `routing`, and parameter placement per operation—never perform blind global string replacements.
- Track documents by Collection + business Slice + `_id`; never write back physical `_index` or internal `_routing` from responses into subsequent business requests.
- For Bulk, MGet, and Multi Search, verify per-item targets, authorized Slices, IDs, errors, and NDJSON framing. HTTP `200` never proves every item succeeded.
- Cover single-Slice, backend-authorized explicit multi-Slice lists (`_slice=_all` is unsupported), and Alias lookups; audit pagination, Explain, PIT `410` limits, `search_after` consistency trade-offs, and batch resource bounds.
- Separate default real-time GET/MGet (with rare background failover caveat) from near-real-time Search visibility instead of mechanically keeping or stripping legacy refresh waits; establish explicit contracts for business sync points.
- Classify retries per call site: never retry query timeout `429` (`search_timeout_exception`), apply bounded jittered backoff to rate-limit `429`, and isolate mixed workloads into separate transports/pools/queues. Client timeouts never prove a write did not happen; design idempotency around stable IDs, replay semantics, and item-level retries rather than uniform blind retries.
- Match concrete SDK versions and methods; for parameters not exposed by typed SDK APIs, use verified public low-level request entry points without fabricating builders or keyword arguments.

Sources: `DOC-MIGRATION-PROCESS`, `DOC-FAQ-ERRORS`, `DOC-OVERVIEW-VISIBILITY`, `DOC-CLIENT-ISOLATION`.

<a id="migration-4"></a>
## Call-Site Migration Checklist

Produce a traceable per-call-site checklist for all inspected code (columns may be merged as long as every detail remains traceable):

| Location & Call Chain | Current Behavior | Verdict | Target Behavior & Snippet | Baseline Basis & Preconditions | Verification & Open Items |
| --- | --- | --- | --- | --- | --- |
| `file:line`, class/method, wrapper to SDK/HTTP call | Operation, index/scope source, ID, refresh, retry, response reuse | Retain / Adapt / Unsupported / Pending | Version-matched before/after snippets, scope propagation, error handling | Designated Serverless doc sections & status; public client extension points | Concrete inputs, expected output, failure paths, missing artifacts |

Shared wrappers may be referenced once while enumerating all affected callers and explicitly noting unscanned areas. Trace cross-layer scope propagation back to business entry points and auth context rather than patching only the lowest HTTP layer; also check async workers and queue consumers for lost Slice scope. Mark framework-implicit calls and dynamically constructed routes as pending confirmation rather than claiming complete coverage from static search.

Focus checklist coverage on:

- **Initialization & DDL**: Whether auto-DDL, index templates, Aliases, and field configs must move into explicit Collection management flows.
- **CRUD**: Collection vs legacy index selection, Slice scope, and `_id` on every path; ensure post-search updates/deletes preserve business identity instead of feeding back internal identifiers.
- **Bulk, MGet, Multi Search**: Request-level vs item-level scoping, same `_id` across different business spaces, NDJSON framing, partial failures, failed-item-only retries, and positional correlation.
- **Search & Pagination**: Business filters, single vs multi-Slice scopes, sorting, aggregations, pagination compatibility, and consistency trade-offs.
- **Framework & Background Paths**: Java typed vs low-level requests, Spring Repository/Operations/`saveAll`/auto-refresh, Python sync/async helpers, and background rebuild jobs.

When code is unavailable, output a "target call types and required materials" checklist, label all examples as illustrative, and never invent file paths or line numbers. Conclude by summarizing inspected locations, omission risks, blockers, migration sequence, and user-executable checks without presenting uncompiled snippets as verified production code.

Sources: `DOC-MIGRATION-PROCESS`, `DOC-FAQ-ERRORS`.

<a id="migration-5"></a>
## Data Migration, Cutover, and Rollback

Deliver a user-executable migration plan specifying source, destination, prerequisites, order of operations, and acceptance criteria:

1. Create target Collections and verify fields, analyzers, vector settings, and field-count limits; register Slices in advance if needed, without pre-creating or scheduling Backing resources. Finalize static analyzers at creation time; updating them later with `?reopen=true` briefly blocks reads/writes across all Slices and requires rewrites for legacy docs, so schedule during off-peak windows or rebuild in a new Collection before cutover.
2. Select the full-load path by source system. Validate explicit target scope, ID conflicts, and documented protocols for Reindex or import: scripts/ingest pipelines are unsupported, cross-Collection `_reindex` requires `source._slice` and `=<slice>` destination encoding, remote sources remain unconfirmed, and neither recovery paths nor same-Collection Copy Slice can substitute for arbitrary cross-system migration.
3. Define full-load boundaries, incremental capture, delete propagation, idempotency, and failure recovery. CDC or dual-write mechanics depend on the source system—never assume transactional dual-write exists.
4. Validate counts, fields, queries, authorization isolation, vector quality, warm/cold latency, and search visibility per business space, primary key, and sampled payload.
5. Define incremental catch-up and cutover criteria. Before switching an Alias, audit alias members, schemas, read constraints, post-cutover write targets, and identity handling—switching an Alias never catches up data.
6. Specify rollback triggers, source retention windows, and how post-cutover writes to the new target are preserved or backfilled during rollback to avoid data loss.

Until the user supplies execution evidence, keep every migration step marked as pending verification and never claim migration, refactoring, or cutover is complete.

Sources: `DOC-MIGRATION-PROCESS`, `DOC-MIGRATION-CHECK`, `DOC-CAP-POLICY`, `DOC-FAQ-ERRORS`, `DOC-CAP-REST`.
