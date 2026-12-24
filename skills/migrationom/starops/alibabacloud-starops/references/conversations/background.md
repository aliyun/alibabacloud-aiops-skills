# Background execution and checking results

See [Shared parameters](../common/parameters.md) for common flags and [Scope](../common/scope.md) for account confirmation.
This page lists business parameters and specialized differences only. See the [entry-point table](../common/exit-codes.md) for exit codes.

## Scope

Use the host's background execution for waiting. The host manages processes/output/completion notifications; Skill scripts manage conversations and later same-thread queries. Examples use chat and history only; see [chat.md](chat.md).

## Steps

1. Prefer the host's native background method for the same chat process. Retain task/output locations and THREAD.
2. Read only original-call output using host tools. Follow completion notifications/polling restrictions; do not build sleep loops or scan every few seconds. If an ID is needed, read it once using allowed tools, granting access only to that output location.
3. Inspect **original output/execution results**, not a recreated turn. Wait if running; handle completed/failed/pending separately using [control.md](control.md).
4. If output is lost, use known threadId with history below or reconnect for live output. Without exact IDs, report the gap; never guess latest threads or stop unknown targets.
5. Stop only the exact thread. stopped verifies stopping; original output may later be interrupted. partial history alone proves neither stop nor completion. Query get-thread/history as needed and report original/stop/cloud evidence separately, never truncated text as full success.

### conversations chat

Background execution runs the same chat command. Supply scope (an account) initially so later queries have coordinates; an omitted employee uses the default `apsara-ops`.

#### Example

```bash
python3 scripts/starops.py conversations chat --employee <EMPLOYEE> --region cn-beijing --question '<GOAL>' --json
```

#### Parameters

Background-start parameters only; see --help and [chat](chat.md#chat) for values/conflicts.

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--employee` | No | String | Omitted uses the default `apsara-ops`; supply at startup to avoid missing follow-up coordinates |
| `--question` | Yes | String | Turn goal |
| `--profile` / `--region` | No | String | Confirm scope before background startup; omission uses [resolution](../common/scope.md) |
| `--timeout` | No | Integer seconds | Stream limit, default 1800; distinct from checking interval |

### conversations history

Use only for lost output or unconfirmed completion, querying the same thread without a new turn.

#### Example

```bash
python3 scripts/starops.py conversations history --thread <THREAD_ID> --employee <EMPLOYEE> --region cn-beijing --json
```

#### Parameters

Follow-up parameters only; see --help and [history](chat.md#history) for pagination/completeness.

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--thread` | Yes | String | THREAD from background output, never latest-thread substitution |
| `--employee` | No | String | Omitted uses the default `apsara-ops` for unsaved threads (lost local context, Mission Task threads); saved threads keep their employee |
| `--profile` / `--region` | No | String | Unknown threads need scope via [resolution](../common/scope.md); saved threads retain coordinates |
| `--timeout` | No | Integer seconds | Query limit; individual pages have fixed timeouts. See history |

See [history](chat.md#history) for more pagination.

## Results

- Background locations/THREAD identify this run. Follow conversation statuses for completion/failure/pending.
- stopped verifies termination; report conflicting original/stop/cloud records separately.

## Limits and failure handling

- Checking intervals are guidance, not cloud rules: usually 5 minutes, 10 for longer tasks. User/task needs take precedence. Host completion/confirmation notifications may allow earlier checks.
- Host background limits may shorten waiting. Follow returned host guidance and retain the exact thread for later queries.
- **Checking interval differs from timeout**. chat timeout defaults to 1800 seconds per stream. An empty check is not failure; wait or query the same thread to avoid duplicates.
- Progress is observational only, proving neither success nor checking intervals; see [chat.md](chat.md).
