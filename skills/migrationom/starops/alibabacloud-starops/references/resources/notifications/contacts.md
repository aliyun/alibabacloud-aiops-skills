# Contacts

Scope: contacts. See [Shared parameters](../../common/parameters.md) and [Exit codes](../../common/exit-codes.md).

Read [Notification credential and batch rules](rules.md) before execution.

## list-contacts

### Scope

List existing notification contacts with pagination.

### Steps

1. Verify target, account, and region; follow the group preflight checks.
2. Query; follow nextToken with unchanged conditions when returned.
3. Inspect returned fields. On failure, check coordinates and permissions.

#### Example

```bash
python3 scripts/starops.py resources notifications list-contacts --page-number 1 --page-size 50 --json
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | No | String | Filter by name |
| `--email` / `--phone` | No | String | Exact channel filters |
| `--contact-ids` | No | JSON array | Query contactId list |
| `--group-id` | No | String | Members of this group only |
| `--query-ungrouped-contacts` | No | Boolean | Ungrouped contacts only |
| `--workspace` | No | String | Workspace filter |
| `--page-number` / `--page-size` | No | Integer | CMS PaginationParameter |

### Results

- Returns contacts/pagination; contactId locates updates/deletions. Read all pages for full inventory.
- Lists redact and privately export all credentials (credentials_export.file). Ordinary text overlapping secrets may also be masked. Query exact IDs to verify fields; if still masked, report unrecoverable from output and never read exports.

### Limits and failure handling

- Registration does not prove delivery; see [Channel activation](#active-contact-channel).

## create-contact

### Scope

Create a notification contact.

### Steps

1. Complete preflight checks from the group index; verify account, region, and target.
2. Prepare business parameters. Pass credentials only by user-provided file path.
3. Execute below, then query saved configuration as described in Results.

#### Example

```bash
python3 scripts/starops.py resources notifications create-contact --name '<NAME>' --email '<EMAIL>'
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | No (not required in help) | String | Contact name; name-only input without a usable channel is rejected |
| `--email` / `--phone` | At least one | String | Recipient channels |
| `--phone-code` | No | String | Country code used with phone |
| `--lang` | No | String | Notification language |
| `--im-user-ids` | No | map | Linked IM users |
| `--contact-id` | No | String | Usually server-generated; use update-contact for existing contacts |
| `--workspace` | No | String | Owning workspace |

### Results

- Normal return verifies current acceptance with request_id. For unknown outcomes, list exact contacts before resending.
- List by name/channel to verify saving and obtain contactId.
- Creation does not prove delivery. Verify activation/channel availability separately; without real delivery evidence, report configuration only.

### Limits and failure handling

- Phone/email are personal information. Submit only when explicitly requested; do not invent them or publish results.
- Recipients activate their own channels; see [Activation](#active-contact-channel).

## update-contact

### Scope

Update contact fields by contactId.

### Steps

1. Complete preflight checks from the group index; verify account, region, and target.
2. Prepare business parameters. Pass credentials only by user-provided file path.
3. Execute below, then query saved configuration as described in Results.

#### Example

```bash
python3 scripts/starops.py resources notifications update-contact --contact-id <CONTACT_ID> --email '<NEW_EMAIL>'
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--contact-id` | Yes | String | Key from list-contacts |
| `--name` | No | String | Contact name |
| `--email` / `--phone` / `--phone-code` | No | String | Channel fields |
| `--lang` | No | String | Notification language |
| `--im-user-ids` | No | map | Linked IM users |

### Results

- For unknown outcomes, query that contactId's actual fields before proceeding.
- Partial updates preserve omissions; email-only changes preserve name/phone. Scripts submit current parameters without get/fill or merge files. Verify with list-contacts --contact-ids afterward.

### Limits and failure handling

- Recipient changes affect active notifications. List coordinates/changes and obtain confirmation first.

## delete-contacts

### Scope

Delete contacts by ID list.

### Steps

1. List targets and affected resources; verify authorized scope.
2. Execute below; use batch for multiple objects of the same type.
3. Query exact objects as described in Results to verify deletion/unbinding.

#### Example

```bash
python3 scripts/starops.py resources notifications delete-contacts --contact-ids '["<CONTACT_ID>"]'
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--contact-ids` | No (not required in help) | JSON array | Explicit contactId list is practically required to locate deletion targets |

### Results

- Normal return is this call's result.
- Verify absence using exact list-contacts --contact-ids. Report each deletion separately; whole-batch success is insufficient.

### Limits and failure handling

- List contactIds and referencing Missions/alert policies; obtain specific confirmation. Do not rebuild automatically.

## active-contact-channel

### Scope

Activate a channel using a server-issued code. **Only the recipient may execute this.**

### Steps

1. The recipient reads command --help in their own terminal and prepares activation information.
2. The recipient executes per help, keeping real codes locally.
3. Verify activation from the result. Delivery still needs recipient-side confirmation.

#### Example

```bash
python3 scripts/starops.py resources notifications active-contact-channel --code '<RECIPIENT_ACTIVATION_CODE>' --site '<SITE>'
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--code` | No (not required in help) | String | Recipient's 32-character activation code; required to activate. This API does not send codes |
| `--site` | No | String | Code's site, per help |

### Results

- Returns activation acceptance. Query contact channel state again to verify effectiveness.

### Limits and failure handling

- Recipients complete --help instructions in their own terminals without giving real codes to Agents. Agents neither obtain codes nor claim activation/delivery on their behalf.
