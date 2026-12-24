# Satellite extensions

See [Shared parameters](../common/parameters.md) for common flags and [Scope](../common/scope.md) for account confirmation.
This page lists business parameters and specialized differences only. See the [entry-point table](../common/exit-codes.md) for exit codes.

Configure agent extensions with MCP connections and per-tool permissions; verify sync/runtime state. See [Shared conventions](../common.md) for scope, credentials, and batch shared-state rules.

## create-satellite-extension

### Scope

Create an extension on a specified agent.

### Steps

1. Complete preflight checks from the group index; verify account, region, and target.
2. Prepare business parameters. Pass credentials only by user-provided file path.
3. Execute below, then query saved configuration as described in Results.

#### Example

```bash
python3 scripts/starops.py resources create-satellite-extension --name <EMPLOYEE> --satellite-id <SAT_ID> --extension-name <EXT> --type mcp --input-file <INPUT_JSON> --credentials-file <CREDS_JSON>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Parent employee |
| `--satellite-id` | Yes | String | Agent ID from list-satellites |
| `--extension-name` | Yes | String | Extension key |
| `--type` | Yes | String | Extension type; MCP uses mcp |
| `--mcp` | No | object | Connection; mcp.auth/headers and authenticated mcp.url require credential files |
| `--default-tool-mode` | No | auto/hil/disabled | Default for tools without overrides; prefer disabled for unknown/future tools |
| `--tool-policies` | No | array | Per-tool policies; at most 256 unique names |
| `--enabled` | No | Boolean | Extension enable state; use --enabled=false |
| `--display-name` / `--description` | No | String | Display fields |
| `--credentials-file` | When sensitive fields exist | JSON file | Sensitive fields above only |

### Results

- Normal return is this call's result.
- This write shares configuration revision with other extensions on the same agent and follows [Batch shared-state protection](../common/batch.md).
- Get-satellite-extension matching fields verifies saving; see [Shared verification order](#shared-verification-order) for sync/readiness.

### Limits and failure handling

- After connection changes, discover tools again before saving. An unauthenticated 401 is not an authenticated connection test.
- See [Tool policy format](#tool-policy-format) for policy choices.

## get-satellite-extension

### Scope

Read one extension's configuration and state.

### Steps

1. Verify target, account, and region; follow the group preflight checks.
2. Query; follow nextToken with unchanged conditions when returned.
3. Inspect returned fields. On failure, check coordinates and permissions.

#### Example

```bash
python3 scripts/starops.py resources get-satellite-extension --name <EMPLOYEE> --satellite-id <SAT_ID> --extension-name <EXT> --json
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Parent employee |
| `--satellite-id` | Yes | String | Agent ID |
| `--extension-name` | Yes | String | Extension key |

### Results

- This read-only result verifies saved fields, configRevision/syncStatus, and extension state.
- Returned mcp.auth/headers export privately; see [Credential exports and state](../common/credentials.md).
- Exact get returning 404 with SatelliteExtensionNotExist verifies deletion.

### Limits and failure handling

- SYNCED/READY alone may refer to offline machines or old configuration. See [Shared verification order](#shared-verification-order).

## list-satellite-extensions

### Scope

List all extensions on one agent.

### Steps

1. Verify target, account, and region; follow the group preflight checks.
2. Query; follow nextToken with unchanged conditions when returned.
3. Inspect returned fields. On failure, check coordinates and permissions.

#### Example

```bash
python3 scripts/starops.py resources list-satellite-extensions --name <EMPLOYEE> --satellite-id <SAT_ID>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Parent employee |
| `--satellite-id` | Yes | String | Agent ID |

### Results

- Lists show inventory without per-tool policy details. Use get-satellite-extension for configuration or sync state.

### Limits and failure handling

- No --extension-name is needed. If agents are absent, check [Environment agents](satellites.md) first rather than guessing extension names.

## update-satellite-extension

### Scope

Update after mandatory live get-satellite-extension and merging, preserving unchanged fields.

### Steps

1. Verify employee, agent, and extension; explain connection/tool permission changes.
2. Prepare complete final tool policies. Supply credentials by user-prepared file path.
3. Execute below; scripts get current configuration and merge writable fields.
4. Follow shared verification order for machine online state, revision synchronization, and extension state.

#### Example

```bash
python3 scripts/starops.py resources update-satellite-extension --name <EMPLOYEE> --satellite-id <SAT_ID> --extension-name <EXT> --current-file current.json --changes-file changes.json --credentials-file creds.json
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Parent employee |
| `--satellite-id` | Yes | String | Agent ID |
| `--extension-name` | Yes | String | Extension key |
| `--type` | No | String | May be omitted on update |
| `--mcp` | No | object | New/changed credentials use files; scripts preserve unchanged credentials from internal reads |
| `--default-tool-mode` | No | auto/hil/disabled | Default for tools without per-tool overrides |
| `--tool-policies` | No | array | Whole-array replacement when supplied; preserved when omitted |
| `--enabled` | No | Boolean | Enable state; use --enabled=false |
| `--display-name` / `--description` | No | String | Display fields |
| `--credentials-file` | When sensitive fields exist | JSON file | Only mcp.auth/headers and authenticated mcp.url |

### Results

- Live get extracts writable data.extension and recursively merges changes. Arrays replace; omitted toolPolicies remain. Ordinary, merge-file, and batch paths require the read. --current-file cannot replace it; failures prevent updates.
- Unchanged headers/auth stay inside scripts; new/changed values require files. Full bodies use temporary 0600 files, then cleanup, never Agent context, argv, or logs.
- Unfilled ordinary placeholders return exit 5 before reading; remaining masks/placeholders after merging return 2. Neither sends updates. Ask users for replacement credential files.
- This write follows shared agent revisions. For unknown results (exit 4), get-satellite-extension to verify actual state first.
- Get matching changed/preserved fields verifies saving. See [Shared verification order](#shared-verification-order) for sync/readiness.

### Limits and failure handling

- Native updates clear omitted headers/auth/toolPolicies and reset defaultToolMode to disabled. Wrapper live reads protect them; native minimal payloads cannot substitute.
- Extensions share a Satellite revision; scripts read each live. No GET/UPDATE version guard exists. Revision checks synchronization, not concurrent-write prevention.
- Removing toolPolicies entries falls back to default mode and may broaden access. Obtain specific confirmation. MCP connection changes likewise require changes/consequences to be listed.
- Agents must not read real credentials with jq/Python/shell to build requests. Use user-supplied paths.

## delete-satellite-extension

### Scope

Delete an agent extension.

### Steps

1. List targets and affected resources; verify authorized scope.
2. Execute below; use batch for multiple objects of the same type.
3. Query exact objects as described in Results to verify deletion/unbinding.

#### Example

```bash
python3 scripts/starops.py resources delete-satellite-extension --name <EMPLOYEE> --satellite-id <SAT_ID> --extension-name <EXT>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Parent employee |
| `--satellite-id` | Yes | String | Agent ID |
| `--extension-name` | Yes | String | Extension to delete |

### Results

- Normal return is this call's result. Get actual state first for unknown deletion outcomes.
- Exact get-satellite-extension returning 404 with SatelliteExtensionNotExist verifies deletion. List absence is insufficient.
- This write modifies the extension group and follows shared revisions; see [Batch operations](../common/batch.md).

### Limits and failure handling

- Deletion stops the machine extension. List employee/agent/extension coordinates and impact; obtain specific confirmation first.

## recheck-satellite-extension

### Scope

Recheck the extension. **This is a write** changing the agent extension group's configuration revision.

### Steps

1. Identify target/input from the table and complete group preflight checks.
2. Execute below; inspect tool definitions or validation status.
3. Verify subsequent state as described in Results, then plan needed configuration or calls.

#### Example

```bash
python3 scripts/starops.py resources recheck-satellite-extension --name <EMPLOYEE> --satellite-id <SAT_ID> --extension-name <EXT>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Parent employee |
| `--satellite-id` | Yes | String | Agent ID |
| `--extension-name` | Yes | String | Extension to recheck |

### Results

- Returns the current recheck request result. Verify applied configRevision, syncStatus=SYNCED, and READY/DISABLED using get; see [Shared verification order](#shared-verification-order).
- Wait at least 5 seconds between rechecks of the same extension.
- This write follows shared revisions. To inspect state only, use read-only get and avoid triggering recheck writes.

### Limits and failure handling

- Offline machines may delay state updates. Query machines/extensions before deciding to retry; report acceptance and effectiveness separately.

## fetch-satellite-extension-tools

### Scope

Test the supplied extension MCP connection and retrieve its tool catalog.

### Steps

1. Identify target/input from the table and complete group preflight checks.
2. Execute below; inspect tool definitions or validation status.
3. Verify subsequent state as described in Results, then plan needed configuration or calls.

#### Example

```bash
python3 scripts/starops.py resources fetch-satellite-extension-tools --name <EMPLOYEE> --satellite-id <SAT_ID> --type mcp --mcp '<CONNECTION_JSON>' --credentials-file <CREDS_JSON>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Parent employee |
| `--satellite-id` | Yes | String | Agent ID |
| `--type` | Yes | String | Connection type; MCP uses mcp |
| `--mcp` | No | object | Connection; mcp.auth/headers and authenticated mcp.url require credential files |
| `--credentials-file` | When sensitive fields exist | JSON file | Same sensitive fields above |

### Results

- No --extension-name required; discovery uses the supplied connection.
- Discovery proves catalog retrieval only. Verify saving, sync, readiness, and actual calls separately.

### Limits and failure handling

- Enable only needed tools; prefer defaultToolMode=disabled for unknown/future tools.
- When a request is authorized as queries-only, tool discovery reports `condition_required` and stops if the bound agent is missing or its machine is not online; it never runs create/update/delete/unbind/recheck to manufacture discovery conditions and never executes the returned tools.

## Tool policy format

Values for --default-tool-mode and --tool-policies (names come from real catalogs; these examples are not an available-tool list):

```json
{
  "defaultToolMode": "disabled",
  "toolPolicies": [
    {"toolName": "read_public_doc", "mode": "auto"},
    {"toolName": "delete_data", "mode": "hil"},
    {"toolName": "unused_tool", "mode": "disabled"}
  ]
}
```

Choose auto (direct execution), hil (confirm each call), or disabled (unavailable) by actual action. Scope-confirmed public queries may use auto; deletion/permission changes may use hil; unnecessary tools use disabled. Names alone cannot decide policy; do not set every tool alike. Maximum 256 unique tool names.

## Shared verification order

1. Saved: get-satellite-extension fields match and other policies remain.
2. Synchronized: extension configRevision applied and syncStatus=SYNCED. Extensions share agent configRevision; see [Environment agents](satellites.md).
3. Ready: machine online and READY (or expected DISABLED).
4. Usable: actual target call completed and inspected.

See [Verification levels and deletion evidence](../common/results.md). [Batch operations](../common.md) covers revision pauses for create/update/delete/recheck: later items on the same Satellite pause while others continue.
