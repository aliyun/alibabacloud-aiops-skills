# Branch I · Resource Group Migration

**CLI reference**: `references/_shared/related-commands.md` §I

## Phase overview

| Step | CLI command | Sync/Async |
|---|---|---|
| Change | `change-resource-group` | Sync |

---

## TodoWrite

```
Task Progress:
- [ ] Verify prerequisites
- [ ] Confirm ResourceId, ResourceType, NewResourceGroupId with user
- [ ] Execute change
- [ ] Verify result
- [ ] Disable AI mode
```

---

## Step 1 — Confirm parameters (HARD GATE)

Collect from user:
- `--resource-id` (REQUIRED): application id or template id
- `--resource-type` (REQUIRED): `APPLICATION` or `TEMPLATE` (uppercase per CLI spec)
- `--new-resource-group-id` (REQUIRED): target RAM resource group id (e.g. `rg-xxxx`)

Echo back and ask for confirmation.

## Step 2 — Execute

```bash
aliyun bpstudio change-resource-group \
  --resource-id <app-id-or-template-id> \
  --resource-type <APPLICATION|TEMPLATE> \
  --new-resource-group-id <rg-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

> All three flags are REQUIRED. `--resource-type` accepts `APPLICATION` (CADT app) or `TEMPLATE` (CADT template) — uppercase.

## Step 3 — Verify

```bash
aliyun bpstudio get-application \
  --application-id <app-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

Check the resource group field in the output.

## Gotchas

- Cross-account resource groups are not verified by the API — may fail silently.
- `NewResourceGroupId` must exist in RAM. Use `aliyun resourcemanager list-resource-groups` if unsure.
- Some regions may not support resource group migration; error will surface as `InvalidResourceGroupId`.
- All three flags (`--resource-id`, `--resource-type`, `--new-resource-group-id`) are REQUIRED. `--resource-type` is uppercase (`APPLICATION`/`TEMPLATE`).
