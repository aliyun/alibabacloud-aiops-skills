# Branch C · Read-only Query

**CLI reference**: `references/_shared/related-commands.md` §C

## Phase overview

| Step | CLI command | Sync/Async |
|---|---|---|
| List apps | `list-application` | Sync |
| Detail | `get-application` | Sync |
| Variables | `get-application-variables` | Sync |
| Tags | `list-tag-resources` (branch K) | Sync |

---

## TodoWrite

```
Task Progress:
- [ ] Verify prerequisites (aliyun configure list, ai-mode enable)
- [ ] Execute query per user intent
- [ ] Present results in table format
- [ ] Disable AI mode
```

---

## List Applications

```bash
# Default --max-results 10 (keep context short; enlarge only on explicit user request).
aliyun bpstudio list-application \
  --keyword '<partial-name>' \
  --next-token 1 --max-results 10 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

Present: ApplicationId / Name / Status / CreateTime.

## Get Application Detail

```bash
aliyun bpstudio get-application \
  --application-id <app-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

Key fields to extract:
- `.Data.Status` — current lifecycle status
- `.Data.PriceList[]` — pricing (three columns! see `_shared/pricing-display.md`)
- `.Data.ResourceList[]` — cloud resources and their statuses
- `.Data.TemplateId`, `.Data.AreaId`

## Get Application Variables

```bash
aliyun bpstudio get-application-variables \
  --app-id <app-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

> CLI naming trap: this API uses `--app-id` (short form, NOT `--application-id`).

Returns the current variable values for the application.

## Gotchas

- Branch C is read-only; no confirmation gates needed.
- If the user also wants tags, route to branch K `list-tag-resources`.
- All three commands are synchronous — no polling needed.
- `list-application` requires both `--next-token` (page number, int, REQUIRED) and `--max-results` (page size, int, REQUIRED, max 50).
- `get-application-variables` uses the short `--app-id` flag, not `--application-id`.
