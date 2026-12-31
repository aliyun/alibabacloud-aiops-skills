# Studio Operations Recipes

> See `operations/README.md` for the calling convention. Every operation runs
> through `execute-operation-sync --service-type studio`; the `uid` is injected
> server-side and must NOT be passed by the caller.

---

## CreateTemplate — save an application as a template

**When**: the user wants to save an existing CADT application as a private
template for later reuse.

### Parameters

| Name | Type | Required | Description |
|---|---|---|---|
| `appId` | String | Yes | Source application ID (the ApplicationId to save as a template) |
| `templateName` | String | Yes | New template name. Format: starts with an upper/lowercase letter or a Chinese character, may contain digits / `_` / `-`, length 2-128 (regex `^[a-zA-Z\u4e00-\u9fa5][a-zA-Z0-9\u4e00-\u9fa5_-]{1,127}$`) |
| `region` | String | Yes | Region (e.g. `cn-beijing`) |
| `isDefault` | Boolean | Yes | Whether to set it as the default template (`true` / `false`) |

**Returns**: `{ "templateId": "<new template ID>" }`

### Command

```bash
aliyun bpstudio execute-operation-sync \
  --service-type studio \
  --operation CreateTemplate \
  --application-id <appId> \
  --attributes appId=<appId> templateName=<name> region=<region> isDefault=<true|false> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

> `--application-id` and `--attributes appId` carry the same ApplicationId.

### Constraints

- If `templateName` has an invalid format the server fails the call directly and
  does NOT auto-correct it. On failure, tell the user the format requirement,
  wait for a new name, then retry.
- The operator must own the application (`verifyApp` check); if the response is
  `"No permissions for this application!"` -> tell the user to check whether the
  appId and the account match.
- A successful save creates a **private template**, visible under
  `list-template --type private`.

### Common errors

| Error message | Cause | Handling |
|---|---|---|
| A `templateName` name-format error | Name does not match the regex | Tell the user the format rule, wait for a valid name |
| `"No permissions for this application!"` | appId does not belong to the current uid | Confirm the appId and the account |

---

## ShareTemplate — share a template with a specific user

**When**: the user wants to grant their private template to another user
(granteeId) so that user can use it.

### Parameters

| Name | Type | Required | Description |
|---|---|---|---|
| `templateId` | String | Yes | Template ID to share (must belong to the current user) |
| `granteeId` | Long | Yes | The grantee's user ID (UID) |

**Returns**: success -> `success`; failure -> an error message.

### Command

```bash
aliyun bpstudio execute-operation-sync \
  --service-type studio \
  --operation ShareTemplate \
  --attributes templateId=<templateId> granteeId=<granteeId> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

> `--application-id` does not apply to this operation; omit it.

### Constraints

- You can only share a template **you own** (`verifyTemplateOwner` check); if the
  response is `"No permissions for this template!"` -> tell the user to check
  whether the templateId belongs to the current account.
- `granteeId` is the target account's numeric UID (Long), NOT a LoginName /
  AccountName.
- After sharing, the grantee sees the template in their private template list;
  this does NOT change the template's own public/private attribute.

### Common errors

| Error message | Cause | Handling |
|---|---|---|
| `"No permissions for this template!"` | templateId does not belong to the current uid | Confirm the templateId and the account |
| `granteeId` fails to parse / not numeric | The user gave a LoginName instead of a UID | Tell them the target user's numeric UID is required |

---

## Cross-references

- `list-template --type private` (view created private templates) -> Branch A
- `CloneTemplate` / `ShareAllPrivateTemplate` / `UnShareAllPrivateTemplate` -> to
  be added to this file later
