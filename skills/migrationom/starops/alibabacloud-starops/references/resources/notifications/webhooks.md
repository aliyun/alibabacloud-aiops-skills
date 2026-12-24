# Webhook

Scope: Webhooks. See [Shared parameters](../../common/parameters.md) and [Exit codes](../../common/exit-codes.md).

Read [Notification credential and batch rules](rules.md) before execution.

## list-alert-webhooks

### Scope

List alert Webhooks with pagination.

### Steps

1. Verify target, account, and region; follow the group preflight checks.
2. Query; follow nextToken with unchanged conditions when returned.
3. Inspect returned fields. On failure, check coordinates and permissions.

#### Example

```bash
python3 scripts/starops.py resources notifications list-alert-webhooks --page-size 50
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | No | String | Name filter |
| `--webhook-ids` | No | JSON array | Webhook ID filter |
| `--workspace` | No | String | Workspace filter |
| `--page-number` / `--page-size` | No | Integer | CMS PaginationParameter |

### Results

- Returns Webhooks with authentication headers/credential-bearing URLs redacted and exported privately.

### Limits and failure handling

- Lists prove configuration only; target logs verify endpoint usability.

## create-alert-webhook

### Scope

Register a custom Webhook. Credential-bearing URLs and authentication headers require credential files.

### Steps

1. Complete preflight checks from the group index; verify account, region, and target.
2. Prepare business parameters. Pass credentials only by user-provided file path.
3. Execute below, then query saved configuration as described in Results.

#### Example

```bash
python3 scripts/starops.py resources notifications create-alert-webhook --name '<WEBHOOK_NAME>' --url '<CALLBACK_URL>' --credentials-file <CREDS_JSON>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Webhook Name |
| `--url` | Yes | String | Authenticated URLs require credentials-file; public URLs are ordinary input |
| `--headers` | No | map | Authentication headers require credentials-file |
| `--biz-method` | No | String | HTTP method; flag is --biz-method |
| `--content-type` | No | String | Body content type |
| `--lang` | No | String | Notification language |
| `--webhook-id` | No | String | Usually server-generated |
| `--workspace` | No | String | Owning workspace |
| `--credentials-file` | When sensitive fields exist | JSON file | Only headers and credential-bearing url |

### Results

- Normal return is this call's result.
- Full bodies use temporary 0600 files. Verify with list-alert-webhooks --webhook-ids; headers stay redacted.

### Limits and failure handling

- Target logs must prove receipt and correct processing. Saving does not prove delivery.

## update-alert-webhook

### Scope

Update Webhook configuration by webhookId.

### Steps

1. Complete preflight checks from the group index; verify account, region, and target.
2. Prepare business parameters. Pass credentials only by user-provided file path.
3. Execute below, then query saved configuration as described in Results.

#### Example

```bash
python3 scripts/starops.py resources notifications update-alert-webhook --webhook-id <WEBHOOK_ID> --url '<NEW_CALLBACK_URL>'
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--webhook-id` | Yes | String | Webhook key |
| `--name` | No | String | Name |
| `--url` | No | String | Authenticated URLs require credentials-file |
| `--headers` | No | map | Authentication headers require credentials-file |
| `--biz-method` | No | String | HTTP method |
| `--content-type` | No | String | Body content type |
| `--lang` | No | String | Notification language |
| `--credentials-file` | When sensitive fields exist | JSON file | Sensitive fields above only |

### Results

- Normal return is this call's result.
- Partial updates preserve omissions; name-only preserves url. No automatic read/fill or merge channel. Ordinary changes need no unchanged credentials. Users prepare files for url/headers changes; Agents do not read them. Verify with list-alert-webhooks.

### Limits and failure handling

- Address/method changes can break existing delivery. Explain impact and confirm first.

## delete-alert-webhooks

### Scope

Delete Webhooks by ID list.

### Steps

1. List targets and affected resources; verify authorized scope.
2. Execute below; use batch for multiple objects of the same type.
3. Query exact objects as described in Results to verify deletion/unbinding.

#### Example

```bash
python3 scripts/starops.py resources notifications delete-alert-webhooks --webhook-ids '["<WEBHOOK_ID>"]'
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--webhook-ids` | Yes | JSON array | Webhooks to delete |

### Results

- Normal return is this call's result.
- Verify absence with list-alert-webhooks --webhook-ids.

### Limits and failure handling

- Check referencing Missions/alert policies and obtain confirmation.
