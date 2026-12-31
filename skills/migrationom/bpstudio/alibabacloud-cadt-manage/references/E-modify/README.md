# Branch E · Modify Application Spec

**CLI reference**: `references/_shared/related-commands.md` §E
**Polling**: `references/_shared/polling-guidance.md`

Trigger: User wants to change instance spec (upgrade/downgrade) in a deployed app.

## Phase overview

| Step | CLI command | Sync/Async |
|---|---|---|
| Query specs | `query-instance-spec-4-modify` | Sync |
| Price query | `query-instance-price-4-modify` | Async |
| Get price result | `get-result-4-query-instance-price-4-modify` | Sync |
| Submit modify | `modify-application-spec` | Async |
| Get record | `get-resource-4-modify-record` | Sync |

---

## TodoWrite

```
Task Progress:
- [ ] Verify prerequisites
- [ ] Query available specs for the target instance
- [ ] User selects new spec
- [ ] Trigger pricing → poll for result
- [ ] Show price diff (3 columns) and ask user confirmation
- [ ] Submit modify → poll to Modified_Success
- [ ] Generate modify report
- [ ] Disable AI mode
```

---

## Step 1 — Query available specs

```bash
# REQUIRED: --application-id, --instance-id (NOT --instance-name)
# --method-name selects the spec lookup method (e.g. describeResourcesModification for ECS,
# listAvailableClasses for RDS, getKvstoreInstanceClass for kvstore, etc. See `aliyun bpstudio query-instance-spec-4-modify --help`).
aliyun bpstudio query-instance-spec-4-modify \
  --application-id <app-id> \
  --instance-id <instance-id> \
  --method-name <method> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

Present the list of available specs. Let user pick one.
Get `<instance-id>` from `aliyun bpstudio get-application → .Data.ResourceList[].ResourceId`.

## Step 2 — Trigger pricing

```bash
# REQUIRED: --application-id, --instance-id; payload is --configuration (key=value pairs), NOT --new-spec
aliyun bpstudio query-instance-price-4-modify \
  --application-id <app-id> \
  --instance-id <instance-id> \
  --configuration key1=value1 key2=value2 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

This returns a `TaskId`. Poll for the result:

```bash
# REQUIRED: --task-id; --application-id optional
aliyun bpstudio get-result-4-query-instance-price-4-modify \
  --task-id <task-id> \
  --application-id <app-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

Poll until price data is available (see `_shared/polling-guidance.md`). Show three-column price diff.

## Step 3 — Submit modify (user confirmation REQUIRED)

**Hard gate**: Show price diff first, wait for explicit confirmation.

```bash
# REQUIRED: --application-id; --instance-spec is a list of {InstanceId, Configuration}
# Use repeated --instance-spec for multiple instances; nested keys via Configuration.<key>=<value>
aliyun bpstudio modify-application-spec \
  --application-id <app-id> \
  --instance-spec InstanceId=<instance-id> Configuration.key1=value1 Configuration.key2=value2 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

Poll `get-application` for `Modified_Success` (or `Modified` no-suffix variant).

## Step 4 (optional) — Get modify history

```bash
aliyun bpstudio get-resource-4-modify-record \
  --application-id <app-id> \
  --next-token 1 --max-results 10 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

## Step 5 — Report

Generate a Markdown report per `_shared/report-template.md` (Modify template).

## Gotchas

- `query-instance-price-4-modify` is async but its result is polled differently — use `get-result-4-query-instance-price-4-modify`, not `get-application`.
- Use `instance-id` (resource id like `i-xxxx`/`rm-xxxx`), NOT instance display name. Get it from `get-application` → `Data.ResourceList[].ResourceId` first.
- `modify-application-spec` does NOT take `--client-token` or `--task-id`; the only required flag is `--application-id`. Spec changes go through `--instance-spec`.
