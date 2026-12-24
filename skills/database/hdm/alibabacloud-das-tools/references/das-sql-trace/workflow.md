# DAS Application SQL Tracing

Add `/*das+{JSON}+das*/` to the final SQL text sent by an application so that slow logs, audit logs, or SQL Explorer can identify its source. The flow is application entry point, runtime context or static mapping, final SQL exit, driver or gateway, then existing DAS logs. Do not change business logic or enable or configure DAS.

This is a local workflow. The helpers use Python 3 and its standard library. Git is optional for repository metadata and required for Git ownership lookup; report missing history rather than guessing ownership. No Alibaba Cloud credentials, CLI profile, or RAM action is required. Use existing test environment access only after authorization.

## Parameters

| Parameter | Required | What to confirm | Recommendation, not approval |
|---|---|---|---|
| Application scope | Yes | Directory and deployable units; separately confirm shared code outside the scope | None |
| Metadata fields | Yes | Select among `app`, `module`, `action`, `owner`, and `traceId` | None |
| Comment placement | Yes | Start or end, with the implications of tail truncation | Start |
| Field rules | Yes | Source, resolution time, fallback, and availability at the SQL exit | None |
| Context and propagation | When needed | Carrier, trace ID source, concurrency boundaries, and handling of gaps | Reuse verified context |
| Git ownership | If selected | Repository, target paths or ranges, granularity, and exclusions | Line granularity |
| Runtime policy | Yes | Statement scope, missing values, encoding, switch, and handling of identified risks | Queries and DML; skip SELECT without FROM; omit missing fields; ASCII allowlist |
| Test environment | Optional | Database, statements, observation method, and test scope | Do not connect without confirmation |

## Workflow

**Confirm parameters before running commands. Stay read-only until the complete plan is approved.** Scope approval is not implementation approval. Only add instrumentation and necessary registration or configuration; preserve SQL semantics, transactions, error handling, return values, and existing logs. Report unrelated issues without fixing them. Dependencies, executor or signature changes, and firewall or driver settings need separate approval. Never commit or push without an explicit request.

1. **Confirm scope and placement.** Use structured questions when available. Confirm the scope and fields together, then ask separately for a placement if unspecified. A leading comment can survive a log that keeps only a prefix, if the prefix is long enough to contain the whole comment. A trailing comment can be lost. Wait for an explicit choice or acceptance of the recommendation. Do not truncate executed SQL.

   | Placement | Final SQL |
   |---|---|
   | Start | `/*das+{"app":"order-service","action":"GET/orders","traceId":"request-123"}+das*/ SELECT id FROM orders WHERE id = ?;` |
   | End | `SELECT id FROM orders WHERE id = ?;/*das+{"app":"order-service","action":"GET/orders","traceId":"request-123"}+das*/` |

2. **Scan and gather evidence.** Set `SKILL_DIR` to this package root and `APP_SCOPE` to the confirmed target directory. Run the read-only scanner:

   ```bash
   python3 "$SKILL_DIR/scripts/das-sql-trace/scan_project.py" "$APP_SCOPE" --format md
   ```

   Treat scan output as leads, not proof of coverage. Use SQL Exit Points from the root catalog. Trace ORM, driver, stored procedure, CLI, subprocess, HTTP gateway, and dynamically generated SQL paths. Verify writable hooks against lockfiles and version-matched dependency source or documentation. If no lockfile is available, check the installed version; otherwise use the declared range and report the uncertainty. Record file evidence, versions, entry points, tracing components, risks, and uncovered paths.

3. **Confirm field rules.** For each selected field in `app`, `module`, `action`, `owner` order, offer two to four evidence-backed choices when available, include sanitized examples, and place the recommended choice first. Confirm when the value is resolved, whether the exit can access it, fallback behavior, and limitations. Consult Field Strategies from the root catalog. If Git ownership is selected, use the SQL Tracing Commands for a static mapping, never Git on the hot path.

4. **Confirm runtime context.** Prefer an existing tracing or log context, then an entry-point request ID; propose generating an ID only if neither exists. Compare sources across environments and explain log correlation. Classify each asynchronous boundary using Context Propagation from the root catalog. Report missing entry-point initialization, missing propagation, and unknown boundaries. Ask whether to add propagation, accept missing values while preventing cross-request leakage, or omit those fields.

5. **Confirm runtime policy and risks.** Cover missing values, SQL types, character encoding, the kill switch, APM comments, semicolon handling, firewalls, downstream rewrites, and exact-text caches. A request-specific trace ID changes the SQL text key; prefer a hook after text-keyed components and explain trade-offs if that is impossible. Recommended scope is `SELECT`, `INSERT`, `UPDATE`, `DELETE`, `REPLACE`, `MERGE`, and `WITH`, excluding SELECT without FROM, driver escape calls, transaction control, and migration scripts unless agreed otherwise.

6. **Present the plan and wait for approval.** Use Plan and Report Templates from the root catalog. Include field sources and fallbacks, context design, hook ordering, placement and truncation risk, coverage gaps, each file affected, dependencies and configuration, verification, and rollback. Show one or two real before-and-after SQL examples and one missing-field example. Get new approval if the plan changes.

7. **Implement only the approved plan.** Share one builder across exit points. Follow the Comment Contract and Hot-Path Performance guidance from the root catalog. Emit only confirmed string fields in the documented key order, sanitize values, and never include query parameter values, credentials, or raw user input. Preserve the original SQL and third-party comments. Return the original SQL on disabled or failed instrumentation and log only the first failure. Cache switches, mappings, patterns, and reflection handles; do not perform per-call I/O or full SQL parsing.

8. **Verify and report.** Run the application's existing build and tests; obtain approval before adding application tests. Cover both placements, sanitization, missing values, idempotency, semicolons, trailing line comments, and truncated log copies. Benchmark with real objects. Only in the approved test environment, verify driver compatibility and that the comment arrives unchanged. Report unperformed checks as not verified. Compare the diff with the plan and report coverage, unmodified findings, and future maintenance.

## Cleanup and Rollback

This tool creates no cloud resources. Disable tracing through the approved switch first. If needed, remove only the files, registration, and configuration introduced by the approved plan; preserve prior user changes. Verify that execution again receives the original SQL. Do not delete files or revert other changes without authorization.