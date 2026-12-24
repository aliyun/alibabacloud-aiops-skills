# SQL Tracing Hot-Path Performance

The added code runs once per SQL operation. Keep the overhead small relative to a measured database round trip. As a sizing guide, aim for about 5 microseconds or less on the JVM and at most a few dozen microseconds in scripting runtimes. Use evidence from the target stack rather than assuming those budgets always apply.

## Initialization and Per-Call Work

- During initialization, prepare the switch, maps, regular expressions, serializers, and any reflection handles or factories. Do not rebuild reflection metadata for each query.
- At execution time, limit work to string operations, cached map lookups, context reads, and already resolved handles. Avoid per-call file, network, database, and logging I/O, task submission, broad locks, or full SQL-tree parsing.
- Preserve the original SQL on failure. Warn only on the first failure; detect repeated fallback and use an approved equivalent fallback or disable tracing instead of throwing for each call. Test that the degraded path is not used silently.

## Benchmarking

1. Use the real handler, query object, context, and mapping; mocks can skip the work being measured. Exercise the hottest path and at least one realistically long SQL string.
2. Warm up, then run enough iterations to expose microsecond differences. For example, warm up for 100,000 calls and measure 1,000,000 calls where practical. Prefer JMH for JVM measurements.
3. Measure identity lookup, comment construction, marker search, string copying, and write-back separately if the total is high. Compare changes with the same harness and settings.
4. Report runtime and dependency versions, SQL lengths, warm-up and iteration counts, added time per query, and the ratio to a database round trip. If not measured, state why. Do not leave temporary harness files in the target project without approval.

### Example reference measurements

With JDK 8 and MyBatis 3.5.3 on an 800-byte SQL statement, prior measurements found about 10.4 microseconds for an uncached `SystemMetaObject.forObject(handler)` lookup and 6.3 microseconds for the SQL write via an uncached `MetaObject`. A shared `DefaultReflectorFactory` reduced lookup to about 0.13 microseconds; a pre-resolved `Field.set` alone was about 4 nanoseconds. The end-to-end measurement fell from 17.8 to 1.5 microseconds. These are illustrative measurements, not guarantees for other JDKs, frameworks, or hardware.

For longer SQL, marker search and text copying can dominate. The same reference harness measured about 1.0 microsecond at 800 bytes and 6.8 microseconds at 6 KB for marker search, FROM detection, and assembly.

## Framework and Cache Risks

| Path | Check or mitigation |
|---|---|
| MyBatis | Resolve `delegate.mappedStatement` and the writable `BoundSql.sql` path once if required. Verify the JDK permits it. For multiple factories, verify registration on each relevant `SqlSessionFactory` |
| JDBC wrappers | Create proxies at connection construction, not per execution |
| Python SQLAlchemy | Allocate the engine, serializer, and compiled patterns outside `before_cursor_execute` |
| Node drivers | Reuse wrappers and avoid synchronous I/O. Check mysql2 text-keyed `execute()` and pg named prepared statements |
| Go `database/sql` | Verify availability of context-bearing methods. Do not change signatures solely to obtain context without approval |

A request-specific `traceId` can defeat any exact-SQL-text cache. Check real settings for Connector/J `useServerPrepStmts` and `cachePrepStmts`, Druid `poolPreparedStatements` and `maxPoolPreparedStatementPerConnectionSize`, mysql2, pgx, psycopg 3 `prepare_threshold`, and any server-side plan cache. Record the evidence and conclusion for each relevant component even when caching is disabled. Prefer tagging after the text-keyed layer, or get approval for the performance trade-off. Do not change cache policy without authorization.