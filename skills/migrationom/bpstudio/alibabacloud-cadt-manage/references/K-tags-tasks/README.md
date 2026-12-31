# Branch K · Tags / Generic Tasks

**CLI reference**: `references/_shared/related-commands.md` §K

## Phase overview

| Step | CLI command | Sync/Async |
|---|---|---|
| List tags | `list-tag-resources` | Sync |
| Create task | `create-task` | Sync |
| Execute task | `execute-task` | Sync |
| Get task | `get-task` | Sync |

Generic tasks are the "catch-all" interface: any intent not covered by branches A–I can potentially be routed here.

---

## TodoWrite

```
Task Progress:
- [ ] Verify prerequisites
- [ ] Determine if user needs tags or tasks
- [ ] Execute the appropriate command
- [ ] Present results
- [ ] Disable AI mode
```

---

## List Tags

```bash
aliyun bpstudio list-tag-resources \
  --biz-region-id <region> \
  --resource-type <APPLICATION|TEMPLATE> \
  --resource-id <id1> <id2> ... \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

> All three flags are REQUIRED. `--biz-region-id` is the region (e.g. `cn-hangzhou`). `--resource-id` accepts a list (max 50 items), values separated by spaces. `--resource-type` is uppercase.

Present tags as a K/V table.

## Create Task

```bash
aliyun bpstudio create-task \
  --app-id <app-id> \
  --process-id <process-id> \
  --task-name '<name>' \
  --variables '<json>' \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

> CLI flags (verified): `--app-id` (NOT `--application-id`), `--process-id` (REQUIRED — the workflow / process template identifier), `--task-name` (REQUIRED). The CLI does NOT accept `--task-type`.
>
> ⚠️ `--process-id` must come from the user or an upstream workflow. Do NOT invent process ids.

After creation, explicitly tell the user the `task_id` and ask: "Do you want to execute this task now?"

## Execute Task

```bash
aliyun bpstudio execute-task \
  --task-id <task-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

> `--task-id` is `int` for `execute-task` (whereas `get-task` accepts it as `string`).

## Get Task Status

```bash
aliyun bpstudio get-task \
  --task-id <task-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

## Task Status Interpretation

| Status | Meaning | Next |
|---|---|---|
| `Pending` / `Queued` / `Submitted` | Waiting | Re-poll after interval |
| `Running` / `Executing` | In progress | Poll every 5–15s |
| `Success` / `Succeeded` / `Completed` | Done | Read `result` |
| `Failed` / `Error` | Failed | Show `error_message` |
| `Cancelled` | Cancelled | Done |

Stop polling after 4–5 attempts without a terminal status and ask the user.

## When to use K vs other branches

| User intent | Preferred branch |
|---|---|
| "What tags does this app have?" | K `list-tag-resources` |
| "Do X on my instance (scale/restart/backup…)" | **First try F**. Only use K if F has no matching operation |
| "Record an async task for later" | K `create-task` + `execute-task` |
| Review historical tasks | K `get-task` (need task_id) |

## Gotchas

- Never fabricate `--process-id` / `--task-name` values. Business fields must come from user input or an upstream workflow.
- `create-task` does NOT execute — follow up with `execute-task` only after user confirms.
- `list-tag-resources` is read-only and safe to execute without confirmation.
- CLI naming traps (verified against `--help`):
  - `create-task`: `--app-id` (NOT `--application-id`); requires `--process-id` + `--task-name`; **no** `--task-type` flag.
  - `list-tag-resources`: `--biz-region-id` is REQUIRED; `--resource-id` is a list, `--resource-type` is uppercase.
  - `execute-task`: `--task-id` is `int`; `get-task`: `--task-id` is `string`.
