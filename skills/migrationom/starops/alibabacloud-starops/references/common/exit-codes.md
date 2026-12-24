# Output and exit codes

## Scope

Interpret the entry point, status, and exit code together. Exit codes are process-returned numbers; a number can mean different things in different entry points.
This table preserves the existing command contract. Do not treat all nonzero results as retryable failures.

## Steps

1. Identify the entry point: ordinary command, specialized conversation action, upload, batch, check, or public material.
2. Read `status`, `error.kind`, `condition`, and `error.request_state`; for batch, inspect item results too.
3. Follow this table and [Result verification](results.md).

## Results

| Entry point | Exit code | Status or meaning | Next step |
| --- | --- | --- | --- |
| Ordinary commands, missions result, satellited | 0 | Current call succeeded | Verify configuration, machines, or business results as needed |
| Same | 2 | Explicit failure or input error | Correct using the error and help |
| Writes in the above entry points | 4 | Write outcome unknown | Verify the original request first; do not resend directly |
| Same | 5 | Environment or safety prerequisites unmet | Satisfy prerequisites before execution |
| Conversation chat/create-chat/history/reconnect/interact/stop | 0 | completed / stopped | Inspect complete answer or stop evidence |
| Same | 1 | failed / interrupted / partial / no_answer, or general input error | Retain conversation and errors; do not report completion |
| Same | 2 | A valueless switch was given a value | Remove the assignment; follow help |
| Same | 4 | interactive_pending, awaiting human confirmation | Read the current card and respond per the user's decision |
| Same | 5 | condition_required, environment prerequisites unmet | Follow condition |
| Conversations and uploads | 130 / 143 | Local Ctrl+C / SIGTERM | Ends only the local process; query cloud state separately |
| conversations upload | 0 | uploaded | Save file paths and verification results |
| Same | 1 | failed / unknown / partial, or general input error | Inspect uploads[]; do not automatically resend unknown items |
| Same | 2 / 5 | Valueless-switch input error / unmet environment prerequisites | Follow error and condition |
| batch | 0 | All items succeeded | Retain per-object results |
| Same | 2 | Input error or explicit failure | Inspect failed, successful, and paused items |
| Same | 3 | approval_required, preview only | Verify whole-batch authorization, then execute with approval_digest |
| Same | 4 | Contains unknown items | Verify each object first |
| Same | 5 | Environment conditions stopped the batch | Retain completed results; fix prerequisites |
| check | 0 | All checks passed | Business calls still require [scope confirmation](scope.md) |
| Same | 2 | Input error or explicit check failure | Verify versions, identity, and error category |
| Same | 5 | Environment prerequisites unmet | Install/configure CLI, plugins, or local prerequisites |
| knowledge / practices | 0 / 2 | Retrieval succeeded / failure or input error | Inspect cache time and public content |

Ordinary read-only commands cannot have an unknown write outcome. Ordinary conversation thread-management APIs use ordinary-command exit codes.
For mixed batch results, priority is environment stop 5 → unknown 4 → explicit failure 2 → success 0. Preview 3 returns before execution.

All successful uploads yield uploaded. Successful items, paused later items, or content_mismatch yield partial; otherwise use the failed item's failed / unknown status.
check plugin_version_unknown, api_version_unknown, api_version_unsupported, and real credential failures return failed / 2.
Help metadata_timeout, metadata_failed, metadata_unavailable, metadata_truncated, command_unavailable, and parameter_flag_unavailable return condition_required / 5.

Ordinary output defaults to one `RESULT_JSON: {...}` line; `--json` emits the same object.
Conversations retain THREAD / RESULT_JSON / ANSWER_BYTES framing; `--json` uses event streams. See [Conversation results](../conversations/chat.md).
Errors may return before scope or objects are produced. Use actual returned fields; do not invent missing status.

## Limits and failure handling

Interpret exit 4 by entry point: ordinary writes and batch mean unknown; conversations mean pending confirmation.
batch 3 does not mean execution occurred. Upload unknown has aggregate exit 1; numbers alone cannot determine delivery.
Verify unknown writes first, inspect cards for pending confirmation, and do not use successful results as substitutes for real machine, tool, or notification verification.
