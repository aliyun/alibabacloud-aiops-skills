# SQL Tracing Plan and Report Templates

Replace the bracketed placeholders with project evidence. Keep every section; write `None` if it does not apply. Wait for approval of the complete plan before editing the application.

## Implementation Plan

```markdown
# SQL Tracing Plan: [application or directory]

## 1. Summary
- Scope and deployable units: [directories and applications]
- Language and data access: [versions and evidence paths]
- Hook, rationale, and expected coverage: [summary]
- Confirmed placement and tail truncation trade-off: [start or end and why]
- Format: `/*das+{JSON}+das*/`
- Fields and important risks: [confirmed fields and up to three risks or gaps]

## 2. Field Strategies
| Field | Source or rule | Runtime or implementation time | Fallback | Sanitized example |
|---|---|---|---|---|

## 3. Context and Concurrency
- Context carrier and initialization paths: [HTTP, RPC, tool calls, messages, jobs, or CLI]
| Boundary | Mechanism | Propagated, uninitialized, absent, or unknown | Loss or leak risk | Confirmed action |
|---|---|---|---|---|

## 4. SQL Exits
- Hook locations, writable capabilities, and version evidence: [files and symbols]
- Order relative to SQL rewriters, APM, and exact-text caches: [order and impact]
- Per-query work and cached initialization: [switch, map, regex, and handles]

## 5. Coverage
| Execution path | Evidence | Covered | Explanation |
|---|---|---|---|

## 6. Changes
| File | Add or modify | Logic, registration, or configuration | Description |
|---|---|---|---|
- Dependencies and configuration, including the switch: [list or None]
- Separately approved changes: [list or None]

## 7. Risks and Mitigation
| Risk | Impact | Mitigation |
|---|---|---|

## 8. SQL Examples
- Show one or two actual before-and-after statements, with the full original SQL intact and the comment at the confirmed position.
- Show a missing-field example, such as an async path without `traceId`, using the approved missing-value policy.

## 9. Verification
- Application build and test commands: [existing commands]
- Comment cases: [format, positions, sanitization, missing fields, idempotency, semicolons, and line comments]
- Tail truncation: [log-copy test only]
- Hot-path performance: [real objects, iterations, overhead versus database round trip]
- Driver or database observation: [approved test environment and observation method]

## 10. Disable and Roll Back
- Disable using: [confirmed switch]
- Revert only: [specific files, registration, and settings introduced by this plan]

## 11. Decisions Still Needed
- [Items requiring user approval, or None]
```

## Implementation Report

```markdown
# SQL Tracing Report: [application or directory]

## Result
- [Outcome and most important caveat]
- Confirmed position and format: [start or end]; `/*das+{JSON}+das*/`
- Truncated-log-copy result: [leading versus trailing result, or why unverified]

## Files Changed
| File | Change | Lines |
|---|---|---|

## Verification
| Check | Command or method | Result |
|---|---|---|
| Per-query overhead | [Harness and iterations] | [Time and percentage of DB round trip] |

State why any check was not run. Do not mark it passed.

## Coverage Gaps
- [Uncovered SQL paths and reasons]
- [Boundaries without traceId or action]

## Findings Left Unchanged
| Location | Finding | Recommendation |
|---|---|---|

## Disable, Rollback, and Maintenance
- Disable: [switch]
- Roll back: [specific steps]
- Maintain: [for example, regenerate owner mappings or register new data sources]
```