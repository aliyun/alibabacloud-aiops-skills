# Cloud environment agents

Scope: cloud agents. See [Shared parameters](../../common/parameters.md) and [Exit codes](../../common/exit-codes.md).

## get-satellite

### Scope

Read one agent, including its binding-token export.

### Steps

1. Verify target, account, and region; follow the group preflight checks.
2. Query; follow nextToken with unchanged conditions when returned.
3. Inspect returned fields. On failure, check coordinates and permissions.

#### Example

```bash
python3 scripts/starops.py resources get-satellite --name <EMPLOYEE> --satellite-id <SAT_ID> --json
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Parent employee |
| `--satellite-id` | Yes | String | Agent ID from list-satellites |

### Results

- Returns configuration, configRevision, and state. Bind Token is saved privately under ~/.starops/manage/credentials; credentials_export.file gives the path. Agents do not read contents.
- Exact get returning 404 with SatelliteNotExist verifies deletion.

### Limits and failure handling

- This export JSON can directly supply satellited install/bind --token-file. Other resource exports and redacted tokens are rejected.

## list-satellites

### Scope

List an employee's agents with pagination.

### Steps

1. Verify target, account, and region; follow the group preflight checks.
2. Query; follow nextToken with unchanged conditions when returned.
3. Inspect returned fields. On failure, check coordinates and permissions.

#### Example

```bash
python3 scripts/starops.py resources list-satellites --name <EMPLOYEE> --max-results 50
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Employee |
| `--max-results` / `--next-token` | No | Integer / String | Pagination; continue with the same employee |

### Results

- Get real satelliteId values before querying machines/extensions.

### Limits and failure handling

- If no agents are listed, skip dependent queries and identify missing access, region differences, or permissions. Do not infer from other employees.
- When a request is authorized as queries-only, a read-only inventory workflow (list-satellites, get-satellite, list-satellite-machines) still returns its list/config/machine-binding results for an offline registered machine; online connectivity is not required for these reads. It reports `condition_required` and stops only when there is no existing agent or no resolvable Satellite, never merely because a machine is offline, and it never runs create/update/delete/unbind/recheck to manufacture a target. Only tool discovery/execution-dependent steps additionally require an online machine.

## create-satellite

### Scope

Create an environment agent for an employee.

### Steps

1. Complete preflight checks from the group index; verify account, region, and target.
2. Prepare business parameters. Pass credentials only by user-provided file path.
3. Execute below, then query saved configuration as described in Results.

#### Example

```bash
python3 scripts/starops.py resources create-satellite --name <EMPLOYEE> --satellite-name <SAT_NAME>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Parent employee |
| `--satellite-name` | Yes | String | Agent name |
| `--description` | No | String | Description |

### Results

- Returns the current call result and new satelliteId. For unknown outcomes, list-satellites before creating again.
- Only creation and list-satellites omit required satellite-id; other agent commands need it.

### Limits and failure handling

- Creation does not connect a machine; see [satellited bind](installation.md#satellited-bind).

## update-satellite

### Scope

Change an agent's name and description.

### Steps

1. Verify employee/agent and explain name/description changes.
2. Prepare changes and execute below; scripts get live configuration and merge.
3. Clear description with explicit --description ''. Omission preserves it.
4. Get changed/preserved fields. For clearing, confirm empty description and preserved other fields.

#### Example

```bash
python3 scripts/starops.py resources update-satellite --name <EMPLOYEE> --satellite-id <SAT_ID> --satellite-name '<NEW_NAME>'
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Parent employee |
| `--satellite-id` | Yes | String | Agent ID |
| `--satellite-name` | No | String | New name |
| `--description` | No | String | Omission preserves; explicit empty string clears |

### Results

- Normal return is this call's result.
- Per --help, omission preserves description and explicit '' clears it; native server behavior is unverified. Scripts always get data.satellite writable fields live and merge. Ordinary, merge-file, and batch paths all stop on read failure.
- Do not resubmit read-only token/ID/time fields. Complete bodies use temporary 0600 files and cleanup. No GET/UPDATE version guard exists; the Agent arranges read-back.

### Limits and failure handling

- Renaming changes how users locate agents in the console/scripts. Explain first.

## delete-satellite

### Scope

Delete an agent irreversibly.

### Steps

1. List targets and affected resources; verify authorized scope.
2. Execute below; use batch for multiple objects of the same type.
3. Query exact objects as described in Results to verify deletion/unbinding.

#### Example

```bash
python3 scripts/starops.py resources delete-satellite --name <EMPLOYEE> --satellite-id <SAT_ID>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Parent employee |
| `--satellite-id` | Yes | String | Agent to delete |

### Results

- For unknown deletion outcomes, get-satellite to verify state first.
- Exact get-satellite returning 404 with SatelliteNotExist verifies deletion.

### Limits and failure handling

- List employee/agent/bound machines/extensions and impact; obtain specific confirmation first. Local satellited is not uninstalled automatically.
