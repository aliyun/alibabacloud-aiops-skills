# SQL Exit Points

Find the fewest confirmed hooks that cover in-scope SQL. Framework names below are leads, not guarantees. Verify the installed version's source or version-specific documentation and confirm that the changed text actually reaches the driver.

## Selection and Evidence

1. Trace representative SQL from its origin to the wire. Identify which layers generate, rewrite, cache, and send it. The hook must receive complete final SQL and be able to replace it; observers and loggers may ignore their return values.
2. Prefer a stable, writable framework or driver hook. Look for interceptors, middleware, plugins, listeners, inspectors, wrappers, proxies, and execution callbacks. Check whether the caller uses the returned text or mutated object. If no hook works, wrap the connection or driver at construction, then consider a shared DB helper. As a last resort, wrap each approved call site. Document any monkey patch separately.
3. Choose a point after pagination, sharding, read/write routing, batch rewriting, and validators that would silently drop or reparse the marker. Do not bypass a firewall; verify the selected path and its constraints. Check the order of runtime APM or probe instrumentation against final database-side SQL.
4. Place annotation after exact-SQL-text caches and recording or replay when possible. Per-request `traceId` can defeat statement reuse or fixture matching. Document unavoidable trade-offs, including driver and server caches.
5. The exit needs access to the request context and keys used by static mappings. If the framework has statement IDs but the driver has final text, the framework can supply identity through approved context and the driver can append the comment. Keep the hot path small, caching reflection handles, switches, patterns, and maps.
6. Inventory each data source and execution path, including scripts, tasks, admin code, SQL mappings, and stored procedure calls. Share one comment builder and rely on marker idempotency. Record uncovered paths and reasons.

## Framework Leads

| Ecosystem | Candidate | Caveats |
|---|---|---|
| JDBC-based | Wrap `DataSource` and proxy `Connection.prepareStatement`, `prepareCall`, `createStatement`, and `Statement.execute*` or `addBatch(String)` | Broad coverage; may lack statement identity. `QueryTransformer` is another candidate |
| MyBatis and MyBatis-Plus | `Interceptor` at `StatementHandler.prepare`, modifying the SQL in `BoundSql` | Often after Executor pagination; verify ordering. If needed, resolve `delegate.mappedStatement` and `BoundSql.sql` once. Confirm reflective access against the current JDK |
| Hibernate and JPA | Hibernate's `StatementInspector`, configured by `hibernate.session_factory.statement_inspector` | Do not assume the hook exists in other providers |
| jOOQ | `ExecuteListener.renderEnd` using `ctx.sql(...)` | Verify the version and that the rewritten value is used |
| Druid | A filter around `connection_prepareStatement*` or `statement_execute*` that passes new text down the chain | Verify filter ordering and `WallFilter` acceptance; changes to `commentAllow` need approval |
| Spring JdbcTemplate, JDBI, raw JDBC | Wrap the `DataSource` if the template has no rewrite hook | Confirm underlying driver support |
| R2DBC | Wrap `ConnectionFactory` or `Connection.createStatement(sql)` | Use the verified reactive context, not thread-local state |
| Go `database/sql`, sqlx, sqlc, squirrel | Wrap `driver.Connector` or `driver.Driver` and open it with `sql.OpenDB`; intercept `QueryContext`, `ExecContext`, or `PrepareContext` | Context-free methods cannot supply request context. Existing middleware can provide a supported wrapper |
| Go GORM, ent, pgx | Wrap `gorm.ConnPool` or connector, ent's `dialect.Driver`, or the application's pgx pool facade | GORM statement callbacks may be fragile; pgx tracing is read-only and statement caches can use the full text |
| SQLAlchemy and SQLModel | Listen for `before_cursor_execute` with `retval=True` and return `(statement, parameters)`; for async engines inspect `engine.sync_engine` | Preserve parameters and batch metadata |
| Django ORM | `connection.execute_wrapper` or install a wrapper when the connection is created | Verify the `execute, sql, params, many, context` contract |
| Python DB-API, Peewee | Use a supported connection or cursor subclass and override `execute` and `executemany`; Peewee may expose `Database.execute_sql` | Never inject DB-API placeholder characters into values |
| Python async drivers | Wrap the connection or pool at its shared factory | Check asyncpg `statement_cache_size` and psycopg 3 `prepare_threshold` |
| Node mysql and mysql2 | Wrap pool and connection `query` and `execute`, including acquired connections and promise wrappers | mysql2 `execute` can cache by SQL text; check prepare churn and `max_prepared_stmt_count` |
| Node pg | Wrap `Client.query` or `Pool.query`; rewrite strings and `text` in structured queries | Do not change text for named prepared statements; pass through cursors and other unknown shapes |
| Knex, Objection, Sequelize, TypeORM, MikroORM, Drizzle, Kysely | Check installed hooks, or wrap the native driver; Knex `pool.afterCreate` can expose the connection | Knex query events are read-only; verify each version |
| Prisma | Verify the driver adapter path or approved `$queryRaw` call sites | Model query text may be generated by the engine and unavailable to client extensions |
| EF Core | Register `DbCommandInterceptor` with `AddInterceptors`; use executing callbacks, including async variants, to modify `CommandText` | Verify hooks cover reader, scalar, and nonquery calls |
| ADO.NET, Dapper, SqlSugar, FreeSql | Wrap `DbConnection` or `DbCommand`, or confirm a supported writable pre-execution hook | For Dapper, prefer a point after exact-text caches |
| PHP PDO, Doctrine DBAL, Laravel | Use supported PDO wrappers, DBAL Driver Middleware, or Laravel's connection resolver | `DB::listen` is read-only. Inspect installed extensions for ThinkPHP, Yii, or CakePHP |
| ActiveRecord and Sequel | Verify QueryLogs customization or wrap adapter execution; use Sequel's database extension points if available | Existing Rails QueryLogs may use a different format; version matters |
| Rust, Elixir, Erlang, C or C++ | Check project helpers or traits and supported wrappers around driver calls such as `mysql_real_query`, `PQexec*`, and `SQLExecDirect` | Ecto `prepare_query` operates on query objects; do not assume it rewrites SQL text |

## Nonstandard Paths

- For SQL sent through a subprocess, CLI, HTTP gateway, or message, the exit is the application code that assembles the approved request. Use standard encoding. Preserve exact-text keys used for recording and replay. Verify end-to-end that the intermediary accepts and preserves the comment; otherwise report it as unverified.
- Confirm whether runtime SQL generated by an agent, report config, or user input is in scope. If so, instrument the executor, not prompts or templates. Confirm whether `action` describes the entry point or the generating tool.
- Instrument SQL loaded from XML, YAML, or SQL files at execution time, not by rewriting configuration. At most the application can tag the outer stored procedure call; it cannot tag statements inside it. SQL emitted by external BI, report, and sync products is outside the application's scope.