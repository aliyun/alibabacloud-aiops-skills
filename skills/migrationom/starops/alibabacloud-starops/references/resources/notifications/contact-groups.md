# Contact groups

Scope: contact groups. See [Shared parameters](../../common/parameters.md) and [Exit codes](../../common/exit-codes.md).

Read [Notification credential and batch rules](rules.md) before execution.

## list-contact-groups

### Scope

List contact groups with pagination.

### Steps

1. Verify target, account, and region; follow the group preflight checks.
2. Query; follow nextToken with unchanged conditions when returned.
3. Inspect returned fields. On failure, check coordinates and permissions.

#### Example

```bash
python3 scripts/starops.py resources notifications list-contact-groups --page-number 1 --page-size 50
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | No | String | Group-name filter |
| `--contact-group-ids` | No | JSON array | Group ID filter |
| `--workspace` | No | String | Workspace filter |
| `--page-number` / `--page-size` | No | Integer | CMS PaginationParameter |

### Results

- Returns groups/members. contactGroupId locates updates/deletions.

### Limits and failure handling

- Mission notification.contactGroup has further limitations; see [Mission notification differences](../../missions/configuration.md#notification-differences). Group presence does not prove association.

## create-contact-group

### Scope

Create a group with members.

### Steps

1. Complete preflight checks from the group index; verify account, region, and target.
2. Prepare business parameters. Pass credentials only by user-provided file path.
3. Execute below, then query saved configuration as described in Results.

#### Example

```bash
python3 scripts/starops.py resources notifications create-contact-group --name '<GROUP_NAME>' --contacts '["<CONTACT_ID>"]'
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | No (not required in help) | String | Group name |
| `--contacts` | No | JSON array | Member contactIds |
| `--contact-group-id` | No | String | Usually server-generated; update existing groups with update-contact-group |
| `--workspace` | No | String | Owning workspace |

### Results

- Normal return is this call's result.
- List by name/returned ID to compare membership.

### Limits and failure handling

- Members must be existing contactIds in this account; never copy IDs across accounts.
- See [Mission notification differences](../../missions/configuration.md#notification-differences) for contactGroup limitations.

## update-contact-group

### Scope

Change group name or membership.

### Steps

1. Complete preflight checks from the group index; verify account, region, and target.
2. Prepare business parameters. Pass credentials only by user-provided file path.
3. Execute below, then query saved configuration as described in Results.

#### Example

```bash
python3 scripts/starops.py resources notifications update-contact-group --contact-group-id <GROUP_ID> --contacts '["<CONTACT_ID>","<CONTACT_ID_2>"]'
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--contact-group-id` | Yes | String | Key from list-contact-groups |
| `--name` | No | String | Group name |
| `--contacts` | No | JSON array | Complete final membership; whole-array replacement |

### Results

- Normal return is this call's result.
- Partial updates preserve omitted members on name-only changes. Scripts do not read/fill. Submit complete contacts when changing them and verify with list-contact-groups.

### Limits and failure handling

- Removing members affects all group notifications; explain and obtain confirmation.

## delete-contact-groups

### Scope

Delete groups by ID list.

### Steps

1. List targets and affected resources; verify authorized scope.
2. Execute below; use batch for multiple objects of the same type.
3. Query exact objects as described in Results to verify deletion/unbinding.

#### Example

```bash
python3 scripts/starops.py resources notifications delete-contact-groups --contact-group-ids '["<GROUP_ID>"]'
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--contact-group-ids` | Yes | JSON array | Groups to delete |

### Results

- For unknown outcomes, query exact IDs before repeating deletion.
- Verify absence with list-contact-groups --contact-group-ids.

### Limits and failure handling

- Deletion is irreversible. Check referencing Missions/alert policies and obtain specific confirmation.
