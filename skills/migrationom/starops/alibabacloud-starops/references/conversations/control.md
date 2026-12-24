# Confirmation, reconnect, stop, and local exit

See [Shared parameters](../common/parameters.md) for common flags and [Scope](../common/scope.md) for account confirmation.
This page lists business parameters and specialized differences only. See the [entry-point table](../common/exit-codes.md) for exit codes.

interact responds to pending cards, reconnect restores streams/cards, and stop ends cloud execution explicitly. Ctrl+C/SIGTERM end local processes only. Use each --help and current card options. See [Statuses](chat.md#conversation-statuses-and-exit-codes).

## interact

### Scope

Respond using the current call_id confirmed by the user.

### Steps

1. Show the current card unchanged to the user; verify thread/current call_id.
2. After an explicit user choice, respond below.
3. Read subsequent output. Use chat on the same thread for ordinary follow-ups.

#### Example

```bash
python3 scripts/starops.py conversations interact --thread <THREAD_ID> --call-id <CURRENT_CALL_ID> --decision <OPTION_OR_INDEX>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--thread` | Yes | String | Target thread ID |
| `--call-id` | Affirmative decisions | String | User-confirmed current card ID; negative no/cancel/skip/reject/deny may omit |
| `--decision` | Yes | String | Declared option value or 1-based index; other values rejected |
| `--employee` | No | String | Omitted uses the default `apsara-ops` for unsaved threads; saved threads keep their employee and reject conflicts |
| `--profile` / `--region` | No | String | Unknown threads use resolution; saved coordinates reject explicit conflicts |
| `--timeout` | No | Integer seconds | Default stream wait 1800 |

### Results

- Judge done status as other conversations. Only explicit stopped verifies stopping.
- Affirmative decisions require user-confirmed current call-id. Old IDs are rejected after card updates; inspect current cards again.
- If local cards are lost, full history recovery precedes ID validation. Responded/stopped/incomplete histories send no decision. Pending event changed during recovery requires inspecting the new card, not direct retry.
- Pending records contain routing/options/confirmation data in private 0700/0600 files and may be sensitive. Agents do not open them or construct decisions themselves.

### Limits and failure handling

1. Show cards unchanged and let users judge read-only status/approval. **Never approve from tool names/readOnly alone.** The server limits employee permissions; the caller verifies actual action, parameters, and authorization.
2. Use declared options/indexes. Ordinary follow-ups use chat --question; approvals use current options/call_id.
3. Free-text response API fields were not found; scripts support option cards only. Handle UnsupportedInteractiveType in the console, not by converting text to approval. See [Human intervention](https://help.aliyun.com/zh/starops/user-guide/task-execution-and-human-intervention.md).
4. Confirmation responses including modifiedData use 0600 body files, never process arguments; see [chat.md](chat.md).

## reconnect

### Scope

Reconnect to restore live output and current pending state.

### Steps

1. Identify exact thread and need for live output/current cards.
2. Restore below. Use history for existing records only.
3. Follow conversation statuses and confirmation rules.

#### Example

```bash
python3 scripts/starops.py conversations reconnect --thread <THREAD_ID>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--thread` | Yes | String | Target thread ID |
| `--employee` | No | String | Omitted uses the default `apsara-ops` for unsaved threads; saved threads keep their employee and reject conflicts |
| `--profile` / `--region` | No | String | Unknown threads use resolution; saved coordinates reject explicit conflicts |
| `--timeout` | No | Integer seconds | Default stream wait 1800 |

### Results

- Reconnect replays events. If replay is incomplete, full history verifies cards instead of approving old cards from truncated streams.
- Report failed/incomplete history and retain the thread for [history](chat.md#history) checks.
- See [Statuses](chat.md#conversation-statuses-and-exit-codes).

### Limits and failure handling

- history reads records; reconnect restores live output/cards.

## stop

### Scope

Request cloud stop for a specific thread and verify the result.

### Steps

1. Identify the exact user-authorized interruption target.
2. Stop cloud execution below.
3. Compare stopped response and same-thread state; report differences separately.

#### Example

```bash
python3 scripts/starops.py conversations stop --thread <THREAD_ID>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--thread` | Yes | String | Thread to stop |
| `--employee` | No | String | Omitted uses the default `apsara-ops` for unsaved threads; saved threads keep their employee and reject conflicts |
| `--profile` / `--region` | No | String | Unknown threads use resolution; saved coordinates reject explicit conflicts |
| `--timeout` | No | Integer seconds | Fixed 60 seconds for this action; flag does not affect it |

### Results

- Only stopped verifies termination. On failure/interruption, report unconfirmed stop and retain the ID.
- Stop does not reclaim artifacts or disable Mission; see [Mission configuration](../missions/configuration.md).

### Limits and failure handling

- Obtain user agreement before stopping cloud execution.
- Ctrl+C/SIGTERM (130/143) end local processes **without cloud stop calls**. Cloud may continue. Saved IDs/context support history/reconnect.
- Condition errors emit status=condition_required/condition and exit 5, such as missing local CLI.
