# SQL Tracing Acceptance Criteria

| Check | Correct | Incorrect |
|---|---|---|
| Scope | Route requests to tag application SQL to `das-sql-trace` | Run tracing when asked only to query existing logs or configure DAS |
| Read-only inspection | Confirm the directory, scan for leads, and verify evidence against code and locked dependencies | Run against a guessed application, write during scanning, or assume the scanner proves coverage |
| Validation gates | Wait for an explicit placement decision and an approved implementation plan | Choose a default without confirmation, or implement as soon as the scan scope is confirmed |
| Format | Use `/*das+{JSON}+das*/` with only selected, sanitized string values in the documented key order | Interpolate untrusted values, alter SQL content, or duplicate an existing marker |
| Driver and context | Verify both placements, semicolons and line comments; document async paths with missing or mixed request context | Infer database-side behavior from a string test or claim unchecked paths are covered |
| Failure and performance | Return the original SQL on failure or disablement; avoid per-call I/O, lookups outside memory, and repeated initialization | Break SQL execution on a tracing failure or call Git from the SQL hot path |
| Permissions | Run local helpers without cloud credentials; use existing access for an explicitly authorized test | Request RAM or an AccessKey for local analysis |

The helper regression suite does not verify an application's driver, timing, or logs.