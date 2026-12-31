# Branch F · In-App Operations

**CLI reference**: `references/_shared/related-commands.md` §F
**Polling**: `references/_shared/polling-guidance.md`

Trigger: User wants to perform runtime operations (read-only queries, restart, stop, snapshot, etc.) on resources within a CADT application.

## Phase overview

| Step | CLI command | Sync/Async |
|---|---|---|
| List services | `list-services` | Sync |
| List ops | `list-operations` | Sync |
| Get params | `get-operation-params` | Sync |
| Execute sync | `execute-operation-sync` | Sync |
| Execute async | `execute-operation-async` | Async |
| Get result | `get-execute-operation-result` | Sync |

---

## TodoWrite

```
Task Progress:
- [ ] Verify prerequisites
- [ ] List services to find matching one
- [ ] List operations for the target service
- [ ] Get operation parameter schema
- [ ] Collect parameter values from user
- [ ] Execute (sync → check result; async → poll)
- [ ] Disable AI mode
```

---

## Step 1 — List services

```bash
aliyun bpstudio list-services \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

Present the list. Let user pick one.

## Step 2 — List operations

```bash
aliyun bpstudio list-operations \
  --service-type <service-type> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

> Note: parameter is `--service-type` (e.g. `ecs`, `rds`), NOT `--service-name`. Required.

Show the available operations for the chosen service.

## Step 3 — Get operation params

```bash
aliyun bpstudio get-operation-params \
  --service-type <service-type> \
  --operation <operation-name> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

> Note: both `--service-type` and `--operation` are REQUIRED. Operation names come from Step 2 output (e.g. `modifyInstanceType`, `rename`, `addTags`).

This returns the parameter schema. Present the required fields to the user and collect values.

## Step 4 — Execute

**Sync** (returns immediately):

```bash
aliyun bpstudio execute-operation-sync \
  --service-type <service-type> \
  --operation <operation-name> \
  --application-id <app-id> \
  --attributes '<json>' \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

**Compatibility: local enum rejection on a read-only sync operation**

In `aliyun-cli-bpstudio` 0.11.0, the kebab-case `execute-operation-sync` command can reject server-supported values before sending a request. For example, it rejects `rds` even after `list-services`, `list-operations`, and `get-operation-params` confirm `rds / describeDatabases`. The local validation error can appear with exit code `0`.

Only when the requested operation is confirmed read-only, discovery and schema lookup succeeded, and the plugin explicitly rejected the discovered service or operation locally **before sending a request**, use the verified API-name form of the same Aliyun CLI command:

```bash
aliyun bpstudio ExecuteOperationSync \
  --ServiceType rds \
  --Operation describeDatabases \
  --ApplicationId '<app-id>' \
  --Attributes '{"instanceId":"<rds-instance-id>","regionId":"<rds-region-id>"}' \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

Keep the same target and schema-derived attributes. Do not add `--force`, switch to a different operation, or use this fallback for RAM errors, cloud failures, or operations with possible side effects. Existing write confirmation gates remain unchanged.

For `rds / describeDatabases`, inspect the actual response: `Code=200` and `Data.Status=SUCCESS` are required, and the database names are in `Data.Arguments.list[].dBName` with the total in `Data.Arguments.total`. Report an empty list only when `total` is `0` and `list` is explicitly `[]`. A missing or malformed payload, an error response, or a local validation error is not an empty list.

**Async** (user confirmation REQUIRED):

```bash
aliyun bpstudio execute-operation-async \
  --service-type <service-type> \
  --operation <operation-name> \
  --application-id <app-id> \
  --attributes '<json>' \
  --client-token <uuid> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

> CLI naming: `execute-operation-async` (not `execute-operation-a-sync`). Required: `--service-type`, `--operation`. Operation params live in `--attributes` (NOT `--params`); pass them as a JSON map per the schema returned by Step 3.

For async, poll using the **operation id** returned by the trigger response:

```bash
aliyun bpstudio get-execute-operation-result \
  --operation-id <operation-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

> CLI flag is `--operation-id` (NOT `--task-id`). Result is only retrievable for 1 hour after the trigger.

## Gotchas

- `get-operation-params` response format varies by service/product. Show the full schema to the user.
- Async operations with side effects (restart, stop, snapshot) require the Confirmation Gate.
- If no matching service, suggest the user check the operation in the CADT console directly.
- CLI naming traps (verified against `aliyun bpstudio <cmd> --help`):
  - Service identifier flag is `--service-type` everywhere (NOT `--service-name`).
  - Operation identifier flag is `--operation` (NOT `--operation-name`).
  - Operation parameters live in `--attributes` (NOT `--params`).
  - Async command is `execute-operation-async` (NOT `execute-operation-a-sync`).
  - Poll flag is `--operation-id` (NOT `--task-id`).
