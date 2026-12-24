# Robots

Scope: robots. See [Shared parameters](../../common/parameters.md) and [Exit codes](../../common/exit-codes.md).

Read [Notification credential and batch rules](rules.md) before execution.

## list-alert-robots

### Scope

List alert robots such as DingTalk with pagination.

### Steps

1. Verify target, account, and region; follow the group preflight checks.
2. Query; follow nextToken with unchanged conditions when returned.
3. Inspect returned fields. On failure, check coordinates and permissions.

#### Example

```bash
python3 scripts/starops.py resources notifications list-alert-robots --types '["DING"]' --page-size 50
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | No | String | Robot-name filter |
| `--robot-ids` | No | JSON array | Robot ID filter |
| `--types` | No | JSON array | Robot types; DingTalk uses DING. See [Create](#create-alert-robot) for other types |
| `--workspace` | No | String | Workspace filter |
| `--page-number` / `--page-size` | No | Integer | CMS PaginationParameter |

### Results

- Returns robots; robotSignKey and other credentials are redacted/exported privately. Give credentials_export.file paths to users without reading.
- Mission notification.dingtalk references robot IDs, not connector targets. See [Mission notification differences](../../missions/configuration.md#notification-differences).

### Limits and failure handling

- Registration alone does not prove delivery. Use authorized Mission notifications and recipient confirmation to verify.

## create-alert-robot

### Scope

Register an alert robot. Signing keys and authenticated URLs require credential files.

### Steps

1. Complete preflight checks from the group index; verify account, region, and target.
2. Prepare business parameters. Pass credentials only by user-provided file path.
3. Execute below, then query saved configuration as described in Results.

#### Example

```bash
python3 scripts/starops.py resources notifications create-alert-robot --name '<ROBOT_NAME>' --type DING --credentials-file <CREDS_JSON>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--type` | Yes | String | DingTalk uses DING. Plugin supports DING, DING_COOL_APP, FEISHU, SLACK, TEAMS, WEIXIN. For denied/unknown calls, query exact name/ID before changing and retrying |
| `--name` | No (not required in help) | String | Robot name |
| `--url` | Depends on type | String | Authenticated URLs, including access_token/signatures, require credentials-file; direct input returns sensitive_input_requires_credentials_file. Public URLs are ordinary parameters |
| `--robot-sign-key` | Depends on type | String | Signing key must come from credentials-file, never ordinary flags |
| `--robot-id` | No | String | Usually server-generated |
| `--digital-employee-name` | No | String | Associated employee |
| `--lang` | No | String | Notification language |
| `--workspace` | No | String | Owning workspace |
| `--credentials-file` | When sensitive fields exist | JSON file | Only robotSignKey/authenticated url; no coordinates such as robotId |

### Results

- Normal return is this call's result.
- Full bodies use temporary 0600 files, keeping credentials out of argv/output/logs.
- Verify with list-alert-robots --robot-ids. Signing keys are redacted/exported privately.

### Limits and failure handling

- Registration does not prove delivery; collect target-side evidence.
- Mission robot channels use robot IDs, not connector targets; see [Notification differences](../../missions/configuration.md#notification-differences).

## update-alert-robot

### Scope

Update robot fields by robotId.

### Steps

1. Complete preflight checks from the group index; verify account, region, and target.
2. Prepare business parameters. Pass credentials only by user-provided file path.
3. Execute below, then query saved configuration as described in Results.

#### Example

```bash
python3 scripts/starops.py resources notifications update-alert-robot --robot-id <ROBOT_ID> --credentials-file <CREDS_JSON>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--robot-id` | Yes | String | Robot key |
| `--name` | No | String | Name |
| `--type` | No | String | Same uppercase enum as [Create](#create-alert-robot); DingTalk uses DING |
| `--url` | No | String | Authenticated URLs require credentials-file |
| `--robot-sign-key` | No | String | Signing key requires credentials-file |
| `--digital-employee-name` | No | String | Associated employee |
| `--lang` | No | String | Notification language |
| `--credentials-file` | When sensitive fields exist | JSON file | Sensitive fields above only |

### Results

- Normal return is this call's result.
- Partial updates preserve omissions; name-only preserves url. No automatic read/fill or merge channel. Ordinary changes need no unchanged credentials. Users prepare files for url/robotSignKey changes; Agents do not read them. Verify with list-alert-robots.

### Limits and failure handling

- Key/address changes may interrupt notifications. Confirm impact first.

## delete-alert-robots

### Scope

Delete robots by ID list.

### Steps

1. List targets and affected resources; verify authorized scope.
2. Execute below; use batch for multiple objects of the same type.
3. Query exact objects as described in Results to verify deletion/unbinding.

#### Example

```bash
python3 scripts/starops.py resources notifications delete-alert-robots --robot-ids '["<ROBOT_ID>"]'
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--robot-ids` | Yes | JSON array | Robots to delete |
| `--type` | No | String | Restrict deletion by type |

### Results

- Normal return is this call's result.
- Verify each absence with list-alert-robots --robot-ids.

### Limits and failure handling

- Check referencing Missions/alert policies and obtain confirmation. Do not rebuild automatically.
