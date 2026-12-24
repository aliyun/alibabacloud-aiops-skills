# SQL Tracing Verification

## Package Helpers

Run from the Skill root. This does not access Alibaba Cloud or a target database.

```bash
python3 -B -m unittest discover -s tests/das-sql-trace -v
python3 -B scripts/das-sql-trace/scan_project.py --help
python3 -B scripts/das-sql-trace/git_owner.py --help
```

Tests cover multi-language scans, excluded paths, recognition of existing markers, and Git file and line ownership including uncommitted lines. Check the documented command flags against the help output. In a client with the Skill installed, check that a request to tag application SQL routes here and that a request to query existing logs does not. An unconfirmed placement or plan must not modify application code.

## Target Application

Run only authorized checks after the plan is approved.

| Stage | Evidence needed |
|---|---|
| Read-only scan | Confirm the scope, chosen fields, and placement; verify exit points, context, locked dependencies, and coverage gaps against source files |
| Application regression | Run the existing build and tests; check both placements, missing and unsafe values, idempotency, semicolons, line comments, disabled mode, and failure fallback |
| Truncation and driver | Simulate tail truncation only on a copy of a log entry. In the approved test environment, verify the actual driver accepts the statement and the database or logs receive the comment unchanged |
| Performance | Benchmark the hottest path with real objects; report overhead per SQL call relative to a database round trip. Verify no per-call I/O, database lookup, or repeated initialization |
| Diff and report | Compare every change to the approved plan. Record results, missing coverage, unmodified findings, and toggle and rollback instructions |

If a check cannot be performed, say it was not verified and why. Helper tests do not prove client routing or behavior on a real application.