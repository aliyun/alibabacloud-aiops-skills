# Execution, Task records, and reports

See [Shared parameters](../common/parameters.md) for common flags and [Scope](../common/scope.md) for account confirmation.
This page lists business parameters and specialized differences only. See the [entry-point table](../common/exit-codes.md) for exit codes.

Triggering, querying Tasks, and summarizing one query are separate actions. Reports reside in each Task's conversation. Verify separately. See [Shared conventions](../common.md) for scope/exit codes.

## run-mission-task

### Scope

Manually trigger one blueprint Task; acceptance is not completion.

### Steps

1. Get-mission to verify exact blueprintId and enabled=true. Confirm trial and schedule impact.
2. Trigger below.
3. Locate this Task via list-tasks, record its conversation, and read results.

#### Example

```bash
python3 scripts/starops.py missions run-mission-task --name <MISSION> --blueprint-id <BLUEPRINT_ID>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Mission Name |
| `--blueprint-id` | Yes | String | Exact blueprint verified by get-mission |

### Results

- taskId/threadId locate this execution; results also include coordinates and suggestions. **Acceptance does not prove completion**; it registers the task only.
- For unknown outcomes, list-tasks to check registration before triggering again.
- Verify completion using list-tasks, then inspect this Task's conversation under Report reading.

### Limits and failure handling

- Verify exact blueprintId and enabled=true first. Disabled blueprints return ParameterInvalid: The specified blueprint is disabled; do not repeatedly trigger.
- Mission top-level enabled controls blueprints; blueprint enabled is not writable directly. If manual-only execution must avoid enabling schedules, explain this coupling. Current APIs cannot separately disable Mission and enable blueprint; reconfirm trial arrangements.
- Confirm schedule impact and disabling arrangements before trial runs. Do not rely on runImmediately or enable existing schedules without authorization.

## list-tasks

### Scope

List a Mission's execution records with pagination.

### Steps

1. Verify Mission, blueprint, and trigger time. Use UNIX milliseconds. start-time requires end-time not earlier than start-time; see --help.
2. Query below and follow nextToken for needed records.
3. Record exact Task/threadId and read reports as directed.

#### Example

```bash
python3 scripts/starops.py missions list-tasks --name <MISSION> --max-results 20
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Mission Name |
| `--blueprint-id` | No | String | Filter one blueprint's runs |
| `--status` | No | String | Task status per --help |
| `--start-time` / `--end-time` | No | Integer | UNIX-millisecond trigger window; start requires end, end >= start |
| `--max-results` / `--next-token` | No | Integer / String | Continue only when next_token is returned |

### Results

- Returns taskId/status/times/artifacts. Full pagination is required for complete window records.
- Missing threadId prevents report location. State the gap; never guess from latest conversations.

### Limits and failure handling

- Task completion is not inspected report content. Read the conversation.

## result

### Scope

Query Tasks once and show taskId/threadId; no polling.

### Steps

1. Verify Mission and execution filters.
2. Query below; if incomplete, query again after the suggested interval.
3. Read the exact execution conversation; report status, content, and effects separately.

#### Example

```bash
python3 scripts/starops.py missions result --name <MISSION> --status running
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Mission Name |
| `--blueprint-id` | No | String | Restrict to one blueprint |
| `--status` | No | String | Lowercase status from list-tasks --help |
| `--max-results` / `--next-token` | No | Integer / String | Pagination |

### Results

- One list-tasks query shows taskId/threadId/status/title/times/errorMessage/artifacts and status_counts. No polling or separate state store.
- Tasks without threadId appear in missing_thread. State report-location gaps.
- For running tasks, follow [background.md](../conversations/background.md): usually query after 5 minutes, or 10 for longer runs.

### Limits and failure handling

- Query interval differs from command timeout. An empty query does not prove failure; see [background.md](../conversations/background.md).

## Report reading

Read or stop this Task's conversation using a separate conversation-group call:

- Read conversations history per [history](../conversations/chat.md#history). Unknown threads require employee/scope. **Task completion does not replace report inspection**; read answers and check conclusions/evidence before reporting.
- With user agreement, stop the Task's conversation via [stop](../conversations/control.md#stop). Only stopped confirms termination. Disabling Mission does not stop running Tasks.
- Read files via [Artifacts](../resources/artifacts.md). API completion, file retrieval, and correct report content differ.
- Conversation commands use [Conversation statuses and exit codes](../conversations/chat.md#conversation-statuses-and-exit-codes).
- Report completed/incomplete/unverified separately; see examples in [common.md](../common.md).
