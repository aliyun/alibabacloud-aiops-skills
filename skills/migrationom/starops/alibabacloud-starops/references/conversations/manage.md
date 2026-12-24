# Thread management

See [Shared parameters](../common/parameters.md) for common flags and [Scope](../common/scope.md) for account confirmation.
This page lists business parameters and specialized differences only. See the [entry-point table](../common/exit-codes.md) for exit codes.

Query/rename/delete threads through the generic caller with one final result and no task tracking. Read content using [history/get-thread-data](chat.md). See [Shared conventions](../common.md) for scope, exit codes, and deletion evidence.
Generic conversations commands default an omitted `--name` to `apsara-ops`, including thread management and artifact commands. Supply `--name` to choose another employee.

## get-thread

### Scope

Read thread details including model configuration.

### Steps

1. Verify exact threadId, account, and region.
2. Query information/model below.
3. Use get-thread-data/history for contents.

#### Example

```bash
python3 scripts/starops.py conversations get-thread --name <EMPLOYEE> --thread-id <THREAD_ID> --json
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | No | String | Thread's employee; omitted uses the default `apsara-ops`, supply to override |
| `--thread-id` | Yes | String | Thread ID |

### Results

- data contains employee/title/status/attributes. Read actual model from attributes.model (currently JSON string with provider/modelId), not requested values or employee claims; see [chat.md](chat.md).
- Mission Task threads may omit attributes.model. For their model verification, use the exact Task's runtime artifact and completion/report evidence in [Mission model selection](../missions/configuration.md#model-and-reasoning-effort).
- Exact get returning ThreadNotExist (404) verifies deletion; see [Verification](../common/results.md).

### Limits and failure handling

- This reads thread information; use get-thread-data/history for records.

## list-threads

### Scope

List an employee's threads with pagination.

### Steps

1. Identify employee/account/region and filters.
2. Read needed pages below.
3. Use exact IDs with get-thread/history for details.

#### Example

```bash
python3 scripts/starops.py conversations list-threads --name <EMPLOYEE> --max-results 50
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | No | String | Employee; omitted uses the default `apsara-ops`, supply to override |
| `--thread-id` | No | String | Exact filter; this is the only thread-management command without required thread-id |
| `--status` | No | String | Status filter |
| `--filter` / `--include-mission` | No | Array / Boolean | Filters; include Mission threads explicitly |
| `--max-results` / `--next-token` | No | Integer / String | Continue with unchanged employee/filters |

### Results

- data contains threads/nextToken. Only complete pagination forms full inventory; empty lists do not prove absence.

### Limits and failure handling

- Lists locate threads; use get-thread for contents/model details.
- State missing IDs and obtain exact targets before acting.

## update-thread

### Scope

Update thread title, status, or attributes.

### Steps

1. Verify threadId and explain changed fields.
2. For one attribute change, get current attributes first, preserve other keys, and submit the complete map.
3. Update below, then get changed fields. Check unchanged title and the full submitted attributes map.

#### Example

```bash
python3 scripts/starops.py conversations update-thread --name <EMPLOYEE> --thread-id <THREAD_ID> --title '<NEW_TITLE>'
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | No | String | Employee; omitted uses the default `apsara-ops`, supply to override. Verify the employee before renaming |
| `--thread-id` | Yes | String | Target thread |
| `--title` | No | String | New title |
| `--status` | No | String | Status per --help |
| `--attributes` | No | map | Replaces the whole map; omitted keys are removed. Use get structure for models |

### Results

- request_id indicates acceptance. For unknown writes, get actual values before resending.
- Omitted top-level title remains. Submitted attributes replaces the map, removing unlisted keys.
- Scripts submit current parameters without automatic get/fill or current/changes merge files. Read before writing attributes and get afterward.

### Limits and failure handling

- Explain target/changes before renaming because it affects later lookup.
- Adding/removing one key still requires read/edit/full-map write. Missing keys are deleted; verify target and other keys afterward.

### Changing a saved thread model

1. Use `conversations list-models --json` to choose a model and effort. Wait until the previous turn has completed and get-thread shows the thread is inactive.
2. Get the exact thread and copy its complete `attributes` map, including unrelated keys.
3. Replace only `attributes.model` with a JSON string such as `{"provider":"qwen","modelID":"qwen3.8-max","reasoningEffort":"medium"}`. The sample request format uses modelID; readback uses modelId. To choose the model default, omit reasoningEffort from this string.
4. Submit the complete attributes map with update-thread, then get-thread again. Check provider, modelId, effort and every preserved key.
5. Continue chat on the same thread without --model to use the saved setting. A later explicit chat --model overrides that turn.

```bash
python3 scripts/starops.py conversations get-thread --name <EMPLOYEE> --thread-id <THREAD_ID> --json
python3 scripts/starops.py conversations update-thread --name <EMPLOYEE> --thread-id <THREAD_ID> --attributes '<COMPLETE_ATTRIBUTES_MAP_WITH_UPDATED_MODEL>' --json
python3 scripts/starops.py conversations get-thread --name <EMPLOYEE> --thread-id <THREAD_ID> --json
```

Native update-thread replaces the attributes map and does not perform registry validation or automatic merging.
The caller preserves the current map and verifies the result. This procedure is documented; current-account execution requires a successful preflight and actual readback.

## delete-thread

### Scope

Delete a thread.

### Steps

1. Verify employee/threadId; explain loss of history/pending records and confirm scope.
2. Stop running threads only as explicitly requested. Deletion is not a substitute for stop.
3. Delete below and verify using exact get.

#### Example

```bash
python3 scripts/starops.py conversations delete-thread --name <EMPLOYEE> --thread-id <THREAD_ID>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | No | String | Employee; omitted uses the default `apsara-ops`, supply to override. Verify the employee before deleting |
| `--thread-id` | Yes | String | Thread to delete |

### Results

- Normal return is this call's result.
- Exact get-thread returning 404 with ThreadNotExist verifies deletion; list absence is insufficient.

### Limits and failure handling

- List employee/thread ID and loss of history/pending records; obtain confirmation. Retain IDs for tracing afterward, without rebuilding.
- Use [stop](control.md) to interrupt execution; deletion removes the thread.
