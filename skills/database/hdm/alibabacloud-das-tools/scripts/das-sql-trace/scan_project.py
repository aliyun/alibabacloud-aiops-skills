#!/usr/bin/env python3
"""Read-only scan that collects leads for an SQL tracing plan.

Reports languages, build manifests and dependencies, SQL and execution calls,
entry points, trace context, async boundaries, risks, existing tracing, Git,
and ownership files. Uses only the standard library, without network or writes.

Treat the results as leads, not conclusions. A missing match does not prove
absence; inspect the code for unrecognized languages or frameworks.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

MAX_FILE_BYTES = 1_000_000
MAX_LINE_CHARS = 2000
SAMPLES_PER_FILE = 3

SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "vendor", "target", "build", "dist", "out", "bin", "obj",
    ".venv", "venv", "__pycache__", ".idea", ".vscode", ".gradle", ".mvn", ".next", ".nuxt", "coverage",
    ".tox", ".mypy_cache", ".pytest_cache", ".ruff_cache", "site-packages", "Pods", "DerivedData",
    ".terraform", ".scratch", "_build", "deps", ".dart_tool", "bower_components", ".cache",
}

LANG_BY_EXT = {
    ".java": "Java", ".kt": "Kotlin", ".kts": "Kotlin", ".scala": "Scala", ".groovy": "Groovy",
    ".clj": "Clojure", ".go": "Go", ".py": "Python",
    ".js": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript", ".jsx": "JavaScript",
    ".ts": "TypeScript", ".tsx": "TypeScript", ".mts": "TypeScript", ".cts": "TypeScript",
    ".cs": "C#", ".vb": "VB.NET", ".fs": "F#", ".php": "PHP", ".rb": "Ruby", ".rs": "Rust",
    ".ex": "Elixir", ".exs": "Elixir", ".erl": "Erlang",
    ".c": "C", ".h": "C/C++", ".cc": "C++", ".cpp": "C++", ".cxx": "C++", ".hpp": "C++",
    ".swift": "Swift", ".m": "Objective-C", ".dart": "Dart", ".lua": "Lua", ".pl": "Perl", ".pm": "Perl",
    ".r": "R", ".hs": "Haskell", ".cob": "COBOL", ".cbl": "COBOL", ".sh": "Shell",
}

FAMILY_BY_LANG = {
    "Java": "jvm", "Kotlin": "jvm", "Scala": "jvm", "Groovy": "jvm", "Clojure": "jvm",
    "Go": "go", "Python": "python", "JavaScript": "node", "TypeScript": "node",
    "C#": "dotnet", "VB.NET": "dotnet", "F#": "dotnet", "PHP": "php", "Ruby": "ruby", "Rust": "rust",
    "Elixir": "beam", "Erlang": "beam", "C": "native", "C/C++": "native", "C++": "native", "Shell": "shell",
}
COMMENT_PREFIXES = {
    "python": ("#",), "ruby": ("#",), "shell": ("#",), "beam": ("#", "%"),
    "php": ("//", "/*", "* ", "*/", "#"),
    "jvm": ("//", "/*", "* ", "*/"), "go": ("//", "/*", "* ", "*/"), "node": ("//", "/*", "* ", "*/"),
    "dotnet": ("//", "/*", "* ", "*/"), "rust": ("//", "/*", "* ", "*/"), "native": ("//", "/*", "* ", "*/"),
}
NOT_COMMENT_PREFIXES = ("#[", "#!", "#include", "#pragma", "#define", "#if", "#endif")
DEPENDENCY_DIR_NAMES = {"node_modules", "vendor", ".venv", "venv", "site-packages", "Pods", "deps"}

CONFIG_EXTS = {".xml", ".yml", ".yaml", ".properties", ".json", ".toml", ".ini", ".cfg", ".conf", ".env"}

MANIFEST_NAMES = {
    "pom.xml", "build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts", "build.sbt",
    "go.mod", "package.json", "pyproject.toml", "setup.py", "setup.cfg", "Pipfile", "environment.yml",
    "Gemfile", "composer.json", "Cargo.toml", "mix.exs", "rebar.config", "CMakeLists.txt", "conanfile.txt",
    "conanfile.py", "vcpkg.json", "pubspec.yaml", "Package.swift", "packages.config",
    "Directory.Packages.props", "deps.edn", "project.clj",
}
MANIFEST_SUFFIXES = (".csproj", ".fsproj", ".vbproj", ".gemspec")
LOCKFILES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "go.sum", "poetry.lock", "Pipfile.lock", "uv.lock",
    "Gemfile.lock", "composer.lock", "Cargo.lock", "mix.lock", "packages.lock.json", "gradle.lockfile",
}
OWNERSHIP_FILES = {"CODEOWNERS", "OWNERS", "OWNERS.md", "MAINTAINERS", "MAINTAINERS.md"}
BUILD_FILES = {
    "Makefile", "makefile", "GNUmakefile", "mvnw", "gradlew", "justfile", "Taskfile.yml", "tox.ini",
    "pytest.ini", "conftest.py", "noxfile.py", ".gitlab-ci.yml", "Jenkinsfile", "Rakefile", "build.sh",
    "phpunit.xml", "phpunit.xml.dist", "jest.config.js", "jest.config.ts", "vitest.config.ts", "vitest.config.js",
}

DEP_SIGNATURES: dict[str, list[tuple[str, str]]] = {
    "Data Access Frameworks and Drivers": [
        ("MyBatis / MyBatis-Plus", r"mybatis"),
        ("Hibernate / JPA", r"hibernate-core|hibernate-entitymanager|spring-boot-starter-data-jpa|jakarta\.persistence|javax\.persistence"),
        ("Spring JDBC", r"spring-jdbc|spring-boot-starter-jdbc"),
        ("jOOQ", r"\bjooq\b"),
        ("JDBI", r"\bjdbi3?\b"),
        ("R2DBC", r"r2dbc"),
        ("Exposed", r"org\.jetbrains\.exposed|exposed-core"),
        ("Ebean", r"io\.ebean"),
        ("QueryDSL", r"querydsl"),
        ("JDBC Drivers", r"mysql-connector|mariadb-java-client|org\.postgresql|<artifactId>postgresql</artifactId>|ojdbc|mssql-jdbc"),
        ("GORM", r"gorm\.io/gorm|jinzhu/gorm"),
        ("sqlx (Go)", r"jmoiron/sqlx"),
        ("ent", r"entgo\.io/ent"),
        ("xorm", r"xorm\.io/xorm|go-xorm/xorm"),
        ("bun", r"uptrace/bun"),
        ("squirrel", r"Masterminds/squirrel"),
        ("Go MySQL Driver", r"go-sql-driver/mysql"),
        ("pgx / lib/pq", r"jackc/pgx|lib/pq"),
        ("SQLAlchemy / SQLModel", r"sqlalchemy|sqlmodel"),
        ("Django ORM", r"^\s*django\b|[\"']django[\"<>=~ ]|\bDjango==|\"django\""),
        ("Peewee", r"\bpeewee\b"),
        ("Tortoise ORM", r"tortoise-orm"),
        ("Python MySQL Drivers", r"pymysql|mysqlclient|mysql-connector-python|aiomysql|asyncmy"),
        ("Python PostgreSQL Drivers", r"psycopg|asyncpg"),
        ("Python Oracle Drivers", r"cx[_-]oracle|\boracledb\b"),
        ("mysql / mysql2 (Node)", r"\"mysql2?\"\s*:"),
        ("pg / postgres (Node)", r"\"pg\"\s*:|\"pg-promise\"\s*:|\"postgres\"\s*:"),
        ("Knex", r"\"knex\"\s*:"),
        ("Sequelize", r"\"sequelize\"\s*:"),
        ("TypeORM", r"\"typeorm\"\s*:"),
        ("Prisma", r"\"@prisma/client\"\s*:|\"prisma\"\s*:"),
        ("Drizzle", r"\"drizzle-orm\"\s*:"),
        ("MikroORM", r"\"@mikro-orm/"),
        ("Objection", r"\"objection\"\s*:"),
        ("Kysely", r"\"kysely\"\s*:"),
        ("mssql / tedious (Node)", r"\"mssql\"\s*:|\"tedious\"\s*:"),
        ("EF Core", r"Microsoft\.EntityFrameworkCore"),
        ("Dapper", r"\bDapper\b"),
        ("ADO.NET Drivers", r"MySqlConnector|MySql\.Data|Npgsql|Microsoft\.Data\.SqlClient|System\.Data\.SqlClient|Oracle\.ManagedDataAccess"),
        ("SqlSugar / FreeSql / NHibernate / linq2db", r"SqlSugar|FreeSql|NHibernate|linq2db"),
        ("Doctrine", r"doctrine/(?:dbal|orm)"),
        ("Laravel / Illuminate Database", r"laravel/framework|illuminate/database"),
        ("ThinkORM", r"topthink/think-orm|topthink/framework"),
        ("Yii", r"yiisoft/yii"),
        ("CakePHP ORM", r"cakephp/(?:orm|cakephp)"),
        ("ActiveRecord / Rails", r"[\"'](?:rails|activerecord)[\"']"),
        ("Sequel (Ruby)", r"[\"']sequel[\"']"),
        ("Ruby Database Drivers", r"gem\s+[\"'](?:mysql2|pg|trilogy)[\"']"),
        ("sqlx (Rust)", r"^\s*sqlx\s*="),
        ("Diesel", r"^\s*diesel\s*="),
        ("SeaORM", r"^\s*sea-orm\s*="),
        ("Rust Database Drivers", r"^\s*(?:tokio-postgres|postgres|mysql_async|mysql|rbatis)\s*="),
        ("Ecto", r":ecto_sql|:ecto\b"),
    ],
    "Connection Pools, Proxies, and SQL Rewriters": [
        ("Druid", r"\bdruid\b"),
        ("HikariCP", r"hikari"),
        ("c3p0 / DBCP", r"c3p0|commons-dbcp|tomcat-jdbc"),
        ("datasource-proxy / P6Spy", r"datasource-proxy|p6spy"),
        ("ShardingSphere / Sharding-JDBC", r"shardingsphere|sharding-jdbc"),
        ("TDDL", r"\btddl\b"),
        ("Dynamic Data Sources / Read-Write Splitting", r"dynamic-datasource|dbresolver"),
        ("Pagination Plugins", r"pagehelper"),
        ("Go SQL Middleware", r"ngrok/sqlmw|qustavo/sqlhooks|gchaincl/sqlhooks"),
    ],
    "Tracing and Context Propagation": [
        ("OpenTelemetry", r"opentelemetry"),
        ("SkyWalking", r"skywalking"),
        ("Zipkin / Brave", r"zipkin|\bbrave\b"),
        ("Jaeger", r"jaeger"),
        ("Spring Cloud Sleuth / Micrometer Tracing", r"sleuth|micrometer-tracing"),
        ("EagleEye", r"eagleeye"),
        ("Pinpoint", r"pinpoint"),
        ("Datadog APM", r"dd-trace|ddtrace"),
        ("New Relic", r"newrelic"),
        ("Elastic APM", r"elastic-apm|elasticapm"),
        ("TransmittableThreadLocal", r"transmittable-thread-local"),
        ("cls-hooked", r"cls-hooked|continuation-local-storage"),
        ("SQL Comment Libraries (such as sqlcommenter)", r"sqlcommenter|marginalia"),
    ],
    "Entry Point Frameworks (Web, RPC, Messaging, and Scheduled Jobs)": [
        ("Spring Web / WebFlux", r"spring-boot-starter-web|spring-webmvc|spring-webflux"),
        ("HSF", r"\bhsf\b"),
        ("Dubbo", r"dubbo"),
        ("gRPC", r"grpc"),
        ("Kafka", r"kafka"),
        ("RocketMQ / ONS", r"rocketmq|ons-client"),
        ("RabbitMQ / AMQP", r"rabbitmq|amqp"),
        ("Scheduled Job Frameworks", r"xxl-job|quartz|schedulerx|elastic-job|apscheduler|node-cron|robfig/cron|hangfire|sidekiq|celery"),
        ("Gin / Echo / Fiber / chi / gorilla", r"gin-gonic/gin|labstack/echo|gofiber/fiber|go-chi/chi|gorilla/mux"),
        ("go-zero / Kratos", r"zeromicro/go-zero|go-kratos/kratos"),
        ("Flask / FastAPI / Tornado / aiohttp / Sanic", r"\bflask\b|fastapi|tornado|aiohttp|sanic"),
        ("Express / Koa / NestJS / Fastify / Egg / Next.js", r"\"(?:express|koa|@nestjs/core|fastify|egg|next|hapi|@hapi/hapi)\"\s*:"),
        ("ASP.NET Core", r"Microsoft\.AspNetCore|Microsoft\.NET\.Sdk\.Web"),
        ("Symfony", r"symfony/(?:framework-bundle|http-kernel)"),
        ("Sinatra / Hanami", r"[\"'](?:sinatra|hanami)[\"']"),
        ("actix-web / axum / Rocket / warp", r"^\s*(?:actix-web|axum|rocket|warp)\s*="),
        ("Phoenix", r":phoenix\b"),
    ],
}

SQL_LITERAL_RE = re.compile(
    r"""(?:^|["'`(])\s*(?:"""
    r"""SELECT\s+(?:DISTINCT\s+|TOP\s+\d+\s+)?[\w*`".\[\]]+(?:\s*[,(]|\s+FROM\b|\s+AS\b|\s*["'`]|\s*$)"""
    r"""|INSERT\s+(?:IGNORE\s+)?INTO\s|UPDATE\s+[\w`".\[\]]+\s+SET\s|DELETE\s+FROM\s|REPLACE\s+INTO\s"""
    r"""|MERGE\s+INTO\s|WITH\s+(?:RECURSIVE\s+)?\w+\s+AS\s*\()""",
    re.I,
)
SQL_CONFIG_TAG_RE = re.compile(r"<(?:select|insert|update|delete|sql)\b[^>]*\bid\s*=", re.I)

EXEC_COMMON = (
    r"\b(?:executeQuery|executeUpdate|executeLargeUpdate|executeBatch|prepareStatement|prepareCall"
    r"|createNativeQuery|createSQLQuery|QueryContext|ExecContext|QueryRowContext|PrepareContext|NamedExec"
    r"|NamedQuery|MustExec|executemany|execute_sql|exec_driver_sql|exec_query|find_by_sql|select_all"
    r"|ExecuteReader|ExecuteNonQuery|ExecuteScalar|ExecuteSqlRaw|ExecuteSqlInterpolated|FromSqlRaw"
    r"|FromSqlInterpolated|QueryFirstOrDefault|QuerySingle|QueryMultiple|queryRaw|executeRaw|queryRawUnsafe"
    r"|executeRawUnsafe|query_as|query_scalar|sql_query|mysql_query|mysql_real_query|mysqli_query|PQexec"
    r"|PQexecParams|PQprepare|PQsendQuery|SQLExecDirect|sqlite3_exec)\s*[(<!]"
    r"|sqlx::query"
)
EXEC_BY_FAMILY = {
    "jvm": r"\w*[Jj]dbcTemplate\.(?:query|update|execute|batchUpdate|queryFor\w+)\s*\(|@(?:Select|Insert|Update|Delete)\s*\(",
    "go": r"\.(?:Query|QueryRow|Exec|Prepare|Raw)\s*\(",
    "python": r"\.(?:execute|executemany|executescript|fetch|fetchrow|fetchval|query)\s*\(",
    "node": r"\.(?:query|execute|raw|unsafe)\s*\(|\bsql\s*`|\$queryRaw|\$executeRaw",
    "dotnet": r"\.(?:Query|QueryAsync|Execute|ExecuteAsync)\s*[(<]",
    "php": r"->(?:query|exec|prepare|execute|statement|unprepared|raw)\s*\(|DB::(?:select|insert|update|delete|statement|unprepared|raw)\s*\(",
    "ruby": r"\.(?:execute|exec_query|select_all|select_value|find_by_sql|exec_params)\s*[( ]",
    "rust": r"query_as!?\s*\(|\.execute\s*\(|\.fetch_(?:one|all|optional)\s*\(",
    "beam": r"Repo\.(?:query!?|all|one|insert|update|delete)\b|Ecto\.Adapters\.SQL\.query",
}

ENTRY_BY_FAMILY = {
    "jvm": r"@(?:Get|Post|Put|Delete|Patch|Request)Mapping\b|@Path\s*\(|@(?:RestController|Controller)\b|@HSFProvider|@DubboService|@GrpcService|@KafkaListener|@RabbitListener|@RocketMQMessageListener|@JmsListener|@Scheduled\b|@XxlJob|implements\s+\w*(?:MessageListener|JobProcessor)\b",
    "go": r"\.(?:GET|POST|PUT|DELETE|PATCH|Any|Handle|HandleFunc|Group)\s*\(\s*\"|\bHandleFunc\s*\(|http\.Handle\s*\(|Register\w+Server\s*\(|\.AddFunc\s*\(",
    "python": r"@\w+\.(?:get|post|put|delete|patch|route|api_route|websocket|tool|resource|prompt)\b|\b(?:path|re_path)\s*\(\s*r?[\"']|@(?:shared_task|\w+\.task)\b|\.(?:add_url_rule|add_api_route|add_route|add_websocket_route)\s*\(|APIRouter\s*\(|Blueprint\s*\(|add_job\s*\(|class\s+\w+\(.*\b(?:APIView|ViewSet|View|Resource)\)",
    "node": r"\b(?:app|router|server|fastify|api|route)\.(?:get|post|put|delete|patch|all|route)\s*\(\s*[\"'`]|@(?:Get|Post|Put|Delete|Patch|All|Controller|MessagePattern|EventPattern|Cron|Processor|Resolver|Query|Mutation)\s*\(|\.(?:tool|registerTool|resource|prompt)\s*\(\s*[\"'`]|cron\.schedule\s*\(",
    "dotnet": r"\[(?:Http(?:Get|Post|Put|Delete|Patch)|Route|ApiController)\b|\.Map(?:Get|Post|Put|Delete|Patch|Group|Controllers)\s*\(|:\s*(?:ControllerBase|Controller|BackgroundService)\b|IConsumer<",
    "php": r"Route::(?:get|post|put|delete|patch|any|match|group|resource)\s*\(|#\[Route\s*\(|@Route\s*\(|->(?:get|post|put|delete)\s*\(\s*[\"']/",
    "ruby": r"^\s*(?:get|post|put|patch|delete|resources?|namespace|match)\s+[\"':]|<\s*(?:ApplicationController|ActionController::(?:Base|API))|include\s+Sidekiq::(?:Worker|Job)|<\s*ApplicationJob",
    "rust": r"#\[(?:get|post|put|delete|patch|route)\s*\(|\.route\s*\(\s*\"|web::(?:get|post|resource)\s*\(",
    "beam": r"^\s*(?:get|post|put|patch|delete|resources|scope)\s+\"|use\s+\w+Web,\s*:controller|use\s+Oban\.Worker",
}

TRACE_RE = re.compile(
    r"\b(?:traceId|trace_id|TraceId|traceID|TraceID|requestId|request_id|RequestId|requestID|RequestID)\b"
    r"|X-Request-Id|x-request-id|x-acs-request-id|traceparent|X-B3-TraceId|x-b3-traceid"
    r"|\bMDC\b|\bInheritableThreadLocal\b|\bTransmittableThreadLocal\b|\bThreadLocal\b|threading\.local"
    r"|\bcontextvars\b|\bContextVar\b|AsyncLocalStorage|cls-hooked|AsyncLocal<|Activity\.Current"
    r"|context\.WithValue|task_local!|Thread\.current\[|CurrentAttributes|RequestStore|Logger\.metadata"
    r"|[Oo]pen[Tt]elemetry|SkyWalking|skywalking|EagleEye|GlobalTracer|Span\.current|get_current_span"
    r"|SpanFromContext"
)

# Per language family: boundary, propagation evidence, and context mix-up risk.
ASYNC_BY_FAMILY = {
    "jvm": (
        r"new\s+Thread\s*\(|\bExecutors\.|\bExecutorService\b|\bThreadPoolExecutor\b|\bThreadPoolTaskExecutor\b|\bForkJoinPool\b|CompletableFuture\.(?:runAsync|supplyAsync)|\.then\w*Async\s*\(|parallelStream\s*\(|@Async\b|@Scheduled\b|\.subscribeOn\s*\(|\.publishOn\s*\(|\bSchedulers\.|\blaunch\s*[({]|\basync\s*[({]|GlobalScope|Thread\.ofVirtual|newVirtualThreadPerTaskExecutor|new\s+Timer\s*\(",
        r"TaskDecorator|TtlExecutors|TtlRunnable|TtlCallable|TransmittableThreadLocal|getCopyOfContextMap|setContextMap|Context\.taskWrapping|ContextExecutorService|ContextSnapshot|enableAutomaticContextPropagation|MDCContext|asContextElement|ThreadContextElement",
        r"\bInheritableThreadLocal\b",
    ),
    "go": (
        r"\bgo\s+func\b|\bgo\s+[\w.]+\(|errgroup\.|\.Go\s*\(\s*func|time\.AfterFunc",
        r"(?:Query|Exec|QueryRow|Prepare)Context\s*\(|\.WithContext\s*\(",
        r"context\.(?:Background|TODO)\(\)",
    ),
    "python": (
        r"threading\.Thread\s*\(|\bThread\s*\(|ThreadPoolExecutor|ProcessPoolExecutor|run_in_executor|\bmultiprocessing\b|create_task\s*\(|ensure_future\s*\(|\bgevent\b|\beventlet\b|\.delay\s*\(|\.apply_async\s*\(|@(?:shared_task|\w+\.task)\b|BackgroundTasks|add_task\s*\(",
        r"copy_context\s*\(|\bcontextvars\b|asyncio\.to_thread|ContextVar\s*\(",
        r"threading\.local\s*\(",
    ),
    "node": (
        r"worker_threads|new\s+Worker\s*\(|child_process|cluster\.fork|setImmediate\s*\(|process\.nextTick\s*\(|new\s+Queue\s*\(|\bbullmq\b|\bBull\b|\bagenda\b|node-cron|cron\.schedule\s*\(",
        r"AsyncLocalStorage|AsyncResource|cls-hooked|continuation-local-storage",
        r"",
    ),
    "dotnet": (
        r"Task\.Run\s*\(|Task\.Factory\.StartNew|new\s+Thread\s*\(|ThreadPool\.(?:Unsafe)?QueueUserWorkItem|Parallel\.(?:For|ForEach|Invoke)|\bBackgroundService\b|\bIHostedService\b|SuppressFlow|System\.Threading\.Timer",
        r"AsyncLocal<|Activity\.Current|ExecutionContext\.(?:Capture|Run)",
        r"ThreadLocal<|\[ThreadStatic\]",
    ),
    "php": (
        r"pcntl_fork|\bSwoole\b|Coroutine::create|\bgo\s*\(\s*function|Co\\run|React\\|Amp\\|\bOctane\b|RoadRunner|ShouldQueue|->onQueue\s*\(",
        r"Coroutine::getContext|Co::getContext|Context::(?:set|get)\s*\(",
        r"",
    ),
    "ruby": (
        r"Thread\.new|Concurrent::|Ractor\.new|Fiber\.new|\bSidekiq\b|perform_async|perform_later|\bActiveJob\b|Parallel\.(?:map|each)",
        r"CurrentAttributes|RequestStore|ActiveSupport::IsolatedExecutionState",
        r"",
    ),
    "rust": (
        r"tokio::spawn|task::spawn|spawn_blocking|std::thread::spawn|thread::spawn|\brayon\b|par_iter",
        r"task_local!|\.instrument\s*\(|in_current_span|Span::current",
        r"",
    ),
    "beam": (
        r"Task\.(?:async|start|Supervisor)|\bspawn(?:_link)?\s*\(|GenServer\.(?:cast|call)|\bOban\b",
        r"Logger\.metadata|OpenTelemetry\.Ctx|:seq_trace",
        r"",
    ),
    "native": (
        r"std::thread|pthread_create|std::async|boost::asio|#pragma\s+omp",
        r"",
        r"",
    ),
}

RISK_PATTERNS = {
    "SQL Firewalls / Comment or Multi-Statement Restrictions": r"WallFilter|WallConfig|commentAllow|multiStatementAllow|sql[-_]?firewall|filters\s*[:=].*\bwall\b",
    "SQL Text Caches or Server-Side Prepared Statements": r"useServerPrepStmts|cachePrepStmts|prepStmtCacheSize|prepareThreshold|preparedStatementCacheQueries|statement_cache_size|maxPreparedStatements|QueryExecModeCacheStatement|interpolateParams|Max Auto Prepare|MaxAutoPrepare|poolPreparedStatements|maxPoolPreparedStatementPerConnectionSize|prepared_statements",
    "Components That Reparse or Rewrite SQL": r"PageHelper|PaginationInnerInterceptor|ShardingSphere|shardingsphere|sharding-jdbc|\bTDDL\b|\btddl\b|dynamic-datasource|rewriteBatchedStatements|dbresolver|ProxySQL|\bMyCat\b|\bmycat\b|\bVitess\b|\bvitess\b",
    "Multi-Statement Support": r"allowMultiQueries|multipleStatements|multiStatements|CLIENT_MULTI_STATEMENTS|MULTI_STATEMENTS",
    "Existing SQL Comment Tracing or Related Hooks": r"/\*das\+|\+das\*/|\+ali-das|sqlcommenter|query_log_tags|QueryLogs|marginalia|TagWith\s*\(|StatementInspector|QueryTransformer|before_cursor_execute|execute_wrapper|DbCommandInterceptor",
    "Runtime APM or Instrumentation (Driver or SQL Hooks)": r"-javaagent:|opentelemetry-instrument|opentelemetry-bootstrap|sitecustomize|ddtrace-run|dd-java-agent|newrelic-admin|elastic-apm-agent|skywalking-agent|arms-agent|aliyun-(?:java|python)-agent|pinpoint-bootstrap|\bARMS_[A-Z_]+|\bOTEL_[A-Z_]+|NODE_OPTIONS=.*--require",
}

CONFIG_APP_RE = re.compile(
    r"(?<![\w.])(spring\.application\.name|application\.name|app\.name|app_name|appName|service\.name|serviceName"
    r"|service_name|[A-Z_]*(?:APP|SERVICE)_NAME|project\.name)\s*[:=]\s*[\"']?([\w.${}:\-]+)"
)
DOCKER_ENV_APP_RE = re.compile(r"^\s*ENV\s+([A-Z_]*(?:APP|SERVICE)_NAME)(?:\s*=\s*|\s+)[\"']?([\w.\-]+)", re.M)
NESTED_APP_RE = re.compile(r"^\s*application:\s*\n\s+name:\s*[\"']?([\w.${}:\-]+)", re.M)
TEST_DIR_NAMES = {"test", "tests", "__tests__", "spec", "specs", "testing", "testdata", "fixtures", "mocks", "oldtest"}
TEST_FILE_RE = re.compile(
    r"(_test\.go|^test_.*\.py|_test\.py|\.(?:spec|test)\.[cm]?[jt]sx?|Tests?\.(?:java|kt|scala|cs)|_spec\.rb|Test\.php)$"
)
HIDDEN_DIR_ALLOW = {".github", ".gitlab", ".circleci", ".buildkite"}

# Imports can expose dependencies declared in a parent project or shared module outside the scan scope.
IMPORT_BY_FAMILY = {
    "jvm": (("import",), r"^import\s+(?:static\s+)?([\w.]+)"),
    "go": (None, r"^(?:import\s+)?(?:[\w.]+\s+)?\"([^\"\s]+)\"$"),
    "python": (("import", "from"), r"^from\s+([\w.]+)\s+import\b|^import\s+([\w.]+)"),
    "node": (None, r"(?:require\s*\(\s*|from\s+|import\s*\(?\s*)['\"]([^'\"]+)['\"]"),
    "dotnet": (("using",), r"^using\s+(?:static\s+)?(?:\w+\s*=\s*)?([\w.]+)\s*;"),
    "php": (("use",), r"^use\s+([\w\\]+)"),
    "ruby": (("require",), r"^require(?:_relative)?\s*\(?\s*['\"]([^'\"]+)['\"]"),
    "rust": (("use", "pub use", "extern"), r"^(?:pub\s+)?(?:use|extern\s+crate)\s+([\w:]+)"),
    "beam": (("alias", "import", "use"), r"^(?:alias|import|use)\s+([\w.]+)"),
    "native": (("#",), r"^#\s*include\s*[<\"]([^>\"]+)[>\"]"),
}
DB_SEGMENT_RE = re.compile(
    r"^(?:db|dbs|dao|daos|orm|mapper|mappers|repository|repositories|persistence|database|databases|datasource"
    r"|jpa|pg|sequel|objection|exposed)$|sql|jdbc|ibatis|hibernate|gorm|knex|prisma|typeorm|sequelize|drizzle"
    r"|kysely|mikro-orm|postgres|pgx|^pg-|oracle|sqlite|dapper|entityframework|doctrine|eloquent|activerecord"
    r"|diesel|sea[-_]orm|druid|hikari|r2dbc|jooq|jdbi|peewee|tortoise|asyncpg|psycopg|libpq|^ecto\b",
    re.I,
)
TRACE_SEGMENT_RE = re.compile(
    r"trac(?:e(?!back)|ing|er)|telemetry|^otel|skywalking|zipkin|^brave$|jaeger|sleuth|eagleeye|^mdc$|transmittable"
    r"|^ttl$|async_hooks|contextvars|cls-hooked|pinpoint|ddtrace|newrelic|elasticapm",
    re.I,
)
# Match only known JVM context classes to avoid false positives from domain types such as XxxSqlEnum.
JVM_TRACE_CLASSES = {"MDC", "ThreadContext", "TraceContext", "EagleEye", "Tracer", "GlobalTracer", "Span", "Baggage",
                     "TransmittableThreadLocal", "TtlExecutors", "TtlRunnable", "TtlCallable", "ContextSnapshot"}

# Run a regex only when a matching lowercase substring is present.
SQL_WORDS = ("select", "insert", "update", "delete", "replace", "merge", "with")
EXEC_WORDS = ("exec", "query", "prepar", "sql", "fetch", "select", "raw", "statement", "unsafe", "repo.",
              "jdbctemplate", "insert", "update", "delete", "pq")
TRACE_WORDS = ("trace", "request", "mdc", "threadlocal", "thread.current", "context", "asynclocal", "activity.current",
               "task_local", "currentattributes", "requeststore", "metadata", "telemetry", "skywalking", "eagleeye",
               "tracer", "span", "threading.local", "cls-hooked", "x-b3")


class Hits:
    """Collect match counts and samples by file for a category of evidence."""

    def __init__(self) -> None:
        self.count: Counter = Counter()
        self.samples: dict[str, list[str]] = defaultdict(list)
        self.terms: Counter = Counter()

    def add(self, rel: str, lineno: int, line: str, term: str | None = None) -> None:
        self.count[rel] += 1
        if len(self.samples[rel]) < SAMPLES_PER_FILE:
            self.samples[rel].append(f"{lineno}: {line.strip()[:160]}")
        if term:
            self.terms[term] += 1

    def total(self) -> int:
        return sum(self.count.values())

    def to_dict(self, top: int) -> dict:
        files = [{"file": f, "count": c, "samples": self.samples[f]} for f, c in self.count.most_common(top)]
        out = {"total": self.total(), "file_count": len(self.count), "files": files}
        if self.terms:
            out["terms"] = dict(self.terms.most_common(20))
        return out


def compile_or_none(pattern: str, flags: int = 0):
    return re.compile(pattern, flags) if pattern else None


EXEC_COMMON_RE = re.compile(EXEC_COMMON)
EXEC_RES = {k: re.compile(v) for k, v in EXEC_BY_FAMILY.items()}
ENTRY_RES = {k: re.compile(v) for k, v in ENTRY_BY_FAMILY.items()}
ASYNC_RES = {k: tuple(compile_or_none(p) for p in v) for k, v in ASYNC_BY_FAMILY.items()}
RISK_NAMES = list(RISK_PATTERNS)
RISK_RE = re.compile("|".join(f"(?P<r{i}>{p})" for i, p in enumerate(RISK_PATTERNS.values())))
DEP_RES = {cat: [(label, re.compile(p, re.I | re.M)) for label, p in sigs] for cat, sigs in DEP_SIGNATURES.items()}
IMPORT_RES = {k: (prefix, re.compile(p)) for k, (prefix, p) in IMPORT_BY_FAMILY.items()}


def import_target(family: str | None, stripped: str) -> str | None:
    """Return the imported module name, or None if the line is not an import."""
    if family not in IMPORT_RES:
        return None
    prefix, rx = IMPORT_RES[family]
    if prefix and not stripped.startswith(prefix):
        return None
    if family == "go" and not stripped.endswith('"'):
        return None
    if family == "node" and not ("require" in stripped or "import" in stripped or "from" in stripped):
        return None
    m = rx.search(stripped)
    return next((g for g in m.groups() if g), None) if m else None


def module_key(module: str, segment_re: re.Pattern, family: str | None, class_allow: set | None = None) -> str | None:
    """Group a module by its first matching segment and keep two segments when available."""
    sep = next((s for s in ("/", "::", "\\") if s in module), ".")
    parts = [p for p in module.split(sep) if p]
    for i, part in enumerate(parts):
        if family == "jvm" and part[:1].isupper():
            hit = part in (class_allow or ())
        else:
            hit = bool(segment_re.search(part))
        if hit:
            return sep.join(parts[: max(i + 1, min(2, len(parts)))])
    return None


def is_manifest(path: Path) -> bool:
    name = path.name
    if name in MANIFEST_NAMES or name.endswith(MANIFEST_SUFFIXES):
        return True
    return name.endswith(".txt") and (name.startswith("requirements") or path.parent.name == "requirements")


def is_deploy_file(name: str) -> bool:
    return name.startswith(("Dockerfile", "Containerfile")) or name.endswith(".dockerfile") or name == "Procfile"


def is_test_path(rel: str) -> bool:
    parts = rel.replace("\\", "/").split("/")
    if any(p.lower() in TEST_DIR_NAMES for p in parts[:-1]):
        return True
    return bool(TEST_FILE_RE.search(parts[-1]))


def read_text(path: Path) -> str | None:
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return None
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None


def app_names_from_manifest(path: Path, text: str) -> list[str]:
    name = path.name
    found: list[str] = []
    try:
        if name in ("package.json", "composer.json"):
            value = json.loads(text).get("name")
            if isinstance(value, str):
                found.append(value)
        elif name == "go.mod":
            m = re.search(r"^module\s+(\S+)", text, re.M)
            found += [m.group(1)] if m else []
        elif name == "pom.xml":
            body = re.sub(r"<parent>.*?</parent>", "", text, flags=re.S)
            body = re.sub(r"<(dependencies|dependencyManagement|build|profiles|modules)>.*?</\1>", "", body, flags=re.S)
            m = re.search(r"<artifactId>\s*([^<\s]+)\s*</artifactId>", body)
            found += [m.group(1)] if m else []
        elif name in ("settings.gradle", "settings.gradle.kts"):
            m = re.search(r"rootProject\.name\s*=\s*[\"']([^\"']+)", text)
            found += [m.group(1)] if m else []
        elif name in ("pyproject.toml", "Cargo.toml", "setup.cfg"):
            m = re.search(r"^\s*name\s*=\s*[\"']?([\w.\-]+)", text, re.M)
            found += [m.group(1)] if m else []
        elif name == "setup.py":
            m = re.search(r"name\s*=\s*[\"']([^\"']+)", text)
            found += [m.group(1)] if m else []
        elif name == "mix.exs":
            m = re.search(r"app:\s*:(\w+)", text)
            found += [m.group(1)] if m else []
        elif name.endswith((".csproj", ".fsproj", ".vbproj")):
            m = re.search(r"<AssemblyName>\s*([^<\s]+)", text)
            found.append(m.group(1) if m else path.stem)
    except (ValueError, AttributeError):
        pass
    return found


def package_scripts(text: str) -> list[str]:
    try:
        scripts = json.loads(text).get("scripts") or {}
    except ValueError:
        return []
    return [k for k in scripts if re.match(r"^(build|test|lint|start|compile|check)\b", k)]


def git_info(root: Path) -> dict:
    def run(*args: str) -> str | None:
        try:
            r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return r.stdout.strip() if r.returncode == 0 else None

    top = run("rev-parse", "--show-toplevel")
    if not top:
        return {"git": False}
    emails = run("log", "-n", "500", "--format=%ae", "--", ".") or ""
    info = {
        "git": True,
        "toplevel": top,
        "recent_authors": len({e for e in emails.splitlines() if e}),
        "blame_ignore_revs": None,
        "ownership_files": [],
    }
    top_path = Path(top)
    if (top_path / ".git-blame-ignore-revs").is_file():
        info["blame_ignore_revs"] = str(top_path / ".git-blame-ignore-revs")
    for sub in ("", ".github", ".gitlab", "docs"):
        for name in OWNERSHIP_FILES:
            p = top_path / sub / name
            if p.is_file():
                info["ownership_files"].append(str(p))
    return info


def scan(root: Path, top: int, include_tests: bool, extra_skip: set[str], max_files: int) -> dict:
    skip = SKIP_DIRS | extra_skip
    langs: Counter = Counter()
    manifests: list[str] = []
    lockfiles: list[str] = []
    build_hints: list[str] = []
    ownership: list[str] = []
    sql_files: list[str] = []
    dependency_dirs: list[str] = []
    deps: dict[str, dict[str, list[str]]] = {cat: defaultdict(list) for cat in DEP_SIGNATURES}
    app_candidates: dict[str, set[str]] = defaultdict(set)
    hits = {k: Hits() for k in ("sql_literal", "sql_config", "exec", "entry", "trace", "boundary", "marker",
                                "risk_carrier", "import_db", "import_trace")}
    risks = {k: Hits() for k in RISK_PATTERNS}
    scanned = skipped_tests = skipped_large = 0
    truncated = False

    for dirpath, dirnames, filenames in os.walk(root):
        here = Path(dirpath)
        if "pyvenv.cfg" in filenames and here != root:
            dependency_dirs.append(here.relative_to(root).as_posix())
            dirnames[:] = []
            continue
        kept = []
        for d in sorted(dirnames):
            pruned = (d in skip or (d.startswith(".") and d not in HIDDEN_DIR_ALLOW)
                      or d.endswith((".egg-info", "-cache", "_cache")))
            if not pruned:
                kept.append(d)
            elif d in DEPENDENCY_DIR_NAMES:
                dependency_dirs.append((here / d).relative_to(root).as_posix())
        dirnames[:] = kept
        for fname in sorted(filenames):
            path = here / fname
            rel = path.relative_to(root).as_posix()
            if fname in OWNERSHIP_FILES:
                ownership.append(rel)
            if fname in LOCKFILES:
                lockfiles.append(rel)
            if fname in BUILD_FILES or fname.endswith(".sln") or rel.startswith(".github/workflows/"):
                build_hints.append(rel)
            ext = path.suffix.lower()
            lang = LANG_BY_EXT.get(ext)
            manifest = is_manifest(path)
            deploy = is_deploy_file(fname)
            is_config = ext in CONFIG_EXTS or fname.startswith(".env") or deploy
            if not (lang or manifest or is_config or ext == ".sql"):
                continue
            if not include_tests and is_test_path(rel):
                skipped_tests += 1
                continue
            if ext == ".sql":
                sql_files.append(rel)
                continue
            if not (lang or manifest or is_config):
                continue
            if scanned >= max_files:
                truncated = True
                break
            text = read_text(path)
            if text is None:
                skipped_large += 1
                continue
            if manifest:
                manifests.append(rel)
                for cat, sigs in DEP_RES.items():
                    for label, rx in sigs:
                        if rx.search(text):
                            deps[cat][label].append(rel)
                for value in app_names_from_manifest(path, text):
                    app_candidates[value].add(rel)
                if fname == "package.json":
                    build_hints += [f"{rel} scripts.{s}" for s in package_scripts(text)]
            if is_config or lang == "Shell":
                for m in CONFIG_APP_RE.finditer(text):
                    app_candidates[m.group(2)].add(f"{rel} ({m.group(1)})")
                for m in NESTED_APP_RE.finditer(text):
                    app_candidates[m.group(1)].add(f"{rel} (application.name)")
            if deploy:
                for m in DOCKER_ENV_APP_RE.finditer(text):
                    app_candidates[m.group(2)].add(f"{rel} (ENV {m.group(1)})")
            scanned += 1
            if lang:
                langs[lang] += 1
            family = FAMILY_BY_LANG.get(lang or "")
            scan_lines(rel, text, family, bool(lang), hits, risks)
        if truncated:
            break

    report = {
        "root": str(root),
        "scanned_files": scanned,
        "skipped_test_files": skipped_tests,
        "skipped_large_files": skipped_large,
        "truncated": truncated,
        "skipped_dirs": sorted(skip),
        "languages": [{"language": k, "files": v} for k, v in langs.most_common()],
        "units": sorted({str(Path(m).parent) for m in manifests}),
        "manifests": manifests,
        "lockfiles": lockfiles,
        "dependency_dirs": dependency_dirs[:20],
        "dependencies": {cat: {label: files for label, files in found.items()} for cat, found in deps.items()},
        "imports": {"data_access": hits["import_db"].to_dict(top), "trace": hits["import_trace"].to_dict(top)},
        "app_name_candidates": [{"value": v, "sources": sorted(s)[:5]} for v, s in sorted(app_candidates.items())][:30],
        "sql": {
            "literals": hits["sql_literal"].to_dict(top),
            "in_config_files": hits["sql_config"].to_dict(top),
            "sql_files": {"total": len(sql_files), "files": sql_files[:top]},
            "exec_calls": hits["exec"].to_dict(top),
        },
        "entries": hits["entry"].to_dict(top),
        "trace": hits["trace"].to_dict(top),
        "async": {
            "boundaries": hits["boundary"].to_dict(top),
            "propagation_evidence": hits["marker"].to_dict(top),
            "stale_or_break_risks": hits["risk_carrier"].to_dict(top),
        },
        "risks": {k: v.to_dict(top) for k, v in risks.items()},
        "repo": git_info(root),
        "ownership_files_in_scope": ownership,
        "build_hints": build_hints[: top * 3],
    }
    report["notes"] = build_notes(report, include_tests)
    return report


def scan_lines(rel: str, text: str, family: str | None, is_code: bool, hits: dict, risks: dict) -> None:
    exec_family = EXEC_RES.get(family or "")
    entry_rx = ENTRY_RES.get(family or "")
    boundary_rx, marker_rx, carrier_rx = ASYNC_RES.get(family or "", (None, None, None))
    comment_prefixes = COMMENT_PREFIXES.get(family or "") if is_code else None
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if len(line) > MAX_LINE_CHARS or not stripped:
            continue
        if comment_prefixes and (stripped.startswith(comment_prefixes) or stripped == "*") \
                and not stripped.startswith(NOT_COMMENT_PREFIXES):
            continue
        low = line.lower()
        if any(w in low for w in SQL_WORDS):
            if SQL_LITERAL_RE.search(line):
                hits["sql_literal" if is_code else "sql_config"].add(rel, lineno, line)
            elif not is_code and SQL_CONFIG_TAG_RE.search(line):
                hits["sql_config"].add(rel, lineno, line)
        m = RISK_RE.search(line)
        if m:
            risks[RISK_NAMES[int(m.lastgroup[1:])]].add(rel, lineno, line, m.group(0))
        if not is_code:
            continue
        module = import_target(family, stripped)
        if module:
            for key, rx, allow in (("import_db", DB_SEGMENT_RE, None),
                                   ("import_trace", TRACE_SEGMENT_RE, JVM_TRACE_CLASSES)):
                mk = module_key(module, rx, family, allow)
                if mk:
                    hits[key].add(rel, lineno, line, mk)
            continue
        if any(w in low for w in EXEC_WORDS):
            m = EXEC_COMMON_RE.search(line) or (exec_family.search(line) if exec_family else None)
            if m:
                hits["exec"].add(rel, lineno, line, m.group(0).rstrip("(<! "))
        if entry_rx:
            m = entry_rx.search(line)
            if m:
                hits["entry"].add(rel, lineno, line, m.group(0).strip()[:40])
        if any(w in low for w in TRACE_WORDS):
            m = TRACE_RE.search(line)
            if m:
                hits["trace"].add(rel, lineno, line, m.group(0))
        for key, rx in (("boundary", boundary_rx), ("marker", marker_rx), ("risk_carrier", carrier_rx)):
            if rx:
                m = rx.search(line)
                if m:
                    hits[key].add(rel, lineno, line, m.group(0).strip()[:40])


def build_notes(report: dict, include_tests: bool) -> list[str]:
    notes = ["Treat results as leads. A missing match does not prove absence; confirm all findings in the source."]
    found_dal = report["dependencies"]["Data Access Frameworks and Drivers"]
    sql = report["sql"]
    has_sql = any(sql[k]["total"] for k in ("literals", "in_config_files", "exec_calls")) or sql["sql_files"]["total"]
    db_imports = report["imports"]["data_access"]["total"]
    if report["languages"] and not found_dal and db_imports:
        notes.append("The build manifests did not identify a data access dependency, but the source imports did. "
                     "Check parent projects or shared modules outside the scan scope for the declared dependency and version.")
    elif report["languages"] and not found_dal:
        notes.append("No data access dependencies were detected in the manifests or imports. "
                     "Follow SQL execution calls or business code to the driver using the SQL Exit Points guide.")
    if not has_sql:
        notes.append("No SQL text or execution calls were found. SQL may be generated by an ORM, executed in a shared "
                     "library outside the scan scope, or use an unrecognized pattern.")
    if report["async"]["boundaries"]["total"]:
        notes.append("The scan locates concurrency and async boundaries but does not verify propagation. "
                     "Inspect each boundary and report any gaps using the Context Propagation guide.")
    if not report["lockfiles"] and report["dependency_dirs"]:
        notes.append("No lockfiles found. Check installed versions and source in the local dependency directories; "
                     "search those directories without applying .gitignore rules.")
    elif not report["lockfiles"] and report["manifests"]:
        notes.append("No lockfiles or local dependency directories found. Use the declared version ranges and mark "
                     "findings that depend on exact versions as not fully verified.")
    if report["async"]["stale_or_break_risks"]["total"]:
        notes.append("Possible stale or broken context propagation was detected. Review each risk in the async boundaries section.")
    if not include_tests and report["skipped_test_files"]:
        notes.append(f"Skipped {report['skipped_test_files']} test files by default. Use --include-tests if needed.")
    if report["truncated"]:
        notes.append("The file limit was reached, so results are incomplete. Narrow the scope or increase --max-files.")
    if len(report["units"]) > 1:
        notes.append("Multiple build units are in scope. Confirm which can be deployed; they may need different app values.")
    return notes


def render_hits(title: str, data: dict, lines: list[str]) -> None:
    lines.append(f"### {title}: {data['total']} matches / {data['file_count']} files")
    if data.get("terms"):
        lines.append("Keywords: " + ", ".join(f"`{k}` ({v})" for k, v in data["terms"].items()))
    for item in data["files"]:
        lines.append(f"- `{item['file']}` ({item['count']})")
        lines += [f"  - `{s}`" for s in item["samples"]]
    lines.append("")


def render_md(r: dict) -> str:
    out = [f"# das-sql-trace Scan Results: `{r['root']}`", ""]
    out += [f"> {n}" for n in r["notes"]] + [""]
    out.append("## Overview")
    out.append(f"Scanned {r['scanned_files']} files; skipped {r['skipped_test_files']} test files and "
               f"{r['skipped_large_files']} oversized or unreadable files.")
    out.append("")
    if r["languages"]:
        out += ["| Language | Files |", "|---|---|"] + [f"| {x['language']} | {x['files']} |" for x in r["languages"]]
    out.append("")
    out.append("## Build Manifests and Lockfiles")
    out.append("Build unit directories: " + (", ".join(f"`{u}`" for u in r["units"]) or "None"))
    out.append("Lockfiles (for resolved versions): " + (", ".join(f"`{f}`" for f in r["lockfiles"]) or "None"))
    out.append("Local dependency directories (not scanned; use them to check installed versions and source): "
               + (", ".join(f"`{d}`" for d in r["dependency_dirs"]) or "None"))
    out.append("")
    out.append("## Dependency Evidence")
    for cat, found in r["dependencies"].items():
        out.append(f"### {cat}")
        out += [f"- {label}: " + ", ".join(f"`{f}`" for f in files[:5]) for label, files in found.items()] or ["- None"]
        out.append("")
    out.append("## Source Imports")
    render_hits("Data Access Modules", r["imports"]["data_access"], out)
    render_hits("Tracing and Context Modules", r["imports"]["trace"], out)
    out.append("## Application Name Candidates")
    out += [f"- `{c['value']}`: " + ", ".join(c["sources"]) for c in r["app_name_candidates"]] or ["- None"]
    out.append("")
    out.append("## SQL Text and Execution Calls")
    render_hits("SQL in Source Code", r["sql"]["literals"], out)
    render_hits("SQL in Configuration Files", r["sql"]["in_config_files"], out)
    out.append(f"### SQL Files: {r['sql']['sql_files']['total']}")
    out += [f"- `{f}`" for f in r["sql"]["sql_files"]["files"]]
    out.append("")
    render_hits("SQL Execution Calls", r["sql"]["exec_calls"], out)
    out.append("## Entry Points")
    render_hits("Entry Point Declarations (Routes, RPC, Messaging, and Scheduled Jobs)", r["entries"], out)
    out.append("## Trace Context")
    render_hits("Trace IDs, Request IDs, and Context Carriers", r["trace"], out)
    out.append("## Concurrency and Async Boundaries")
    render_hits("Boundaries", r["async"]["boundaries"], out)
    render_hits("Context Propagation Evidence", r["async"]["propagation_evidence"], out)
    render_hits("Known Context Leak or Propagation Risks (limited patterns; zero matches do not rule out risks)",
                r["async"]["stale_or_break_risks"], out)
    out.append("## Configuration Risks")
    for name, data in r["risks"].items():
        if data["total"]:
            render_hits(name, data, out)
    if not any(d["total"] for d in r["risks"].values()):
        out += ["None", ""]
    out.append("## Repository and Ownership")
    repo = r["repo"]
    if repo.get("git"):
        out.append(f"- Git repository: `{repo['toplevel']}`; {repo['recent_authors']} authors in up to 500 recent commits")
        out.append(f"- `.git-blame-ignore-revs`: {repo['blame_ignore_revs'] or 'None'}")
        owners = sorted(set(repo["ownership_files"]) | set(r["ownership_files_in_scope"]))
        out.append("- Ownership files: " + (", ".join(f"`{o}`" for o in owners) or "None"))
    else:
        out.append("- Not a Git repository; ownership cannot be inferred from Git authorship")
    out.append("")
    out.append("## Build and Test Entry Points")
    out += [f"- `{b}`" for b in r["build_hints"]] or ["- None"]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only scan that gathers leads for SQL tracing, not definitive findings.",
        epilog="Example: python3 scan_project.py ./my-app --format md",
    )
    parser.add_argument("root", help="Directory to scan")
    parser.add_argument("--format", choices=("md", "json"), default="md", help="Output format (default: md)")
    parser.add_argument("--top", type=int, default=10, help="Maximum files to list per category (default: 10)")
    parser.add_argument("--include-tests", action="store_true", help="Scan tests as well (excluded by default)")
    parser.add_argument("--exclude", action="append", default=[], metavar="DIR", help="Additional directory name to skip; repeatable")
    parser.add_argument("--max-files", type=int, default=50000, help="Maximum number of files to scan (default: 50000)")
    args = parser.parse_args(argv)

    root = Path(args.root).expanduser().resolve()
    if not root.is_dir():
        print(f"Error: {root} is not a directory", file=sys.stderr)
        return 2
    report = scan(root, args.top, args.include_tests, set(args.exclude), args.max_files)
    print(render_md(report) if args.format == "md" else json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
