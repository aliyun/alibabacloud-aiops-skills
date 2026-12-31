# Operations — BPStudio Business Operation Recipes

This directory collects **BPStudio studio-layer business operations**, mapped to
`execute-operation-sync --service-type studio --operation <Method>`.

How these differ from the A-K lifecycle branches:

| Dimension | A-K branches | operations/ |
|---|---|---|
| Target | The CADT application lifecycle (create -> validate -> valuate -> deploy -> modify; release/delete go through the console) | BPStudio platform's own template / share management capabilities |
| Granularity | Multi-step flows | Single API-call recipes |
| Dynamic discovery | Needs `list-services` / `list-operations` / `get-operation-params` | Parameters are pre-documented here; no dynamic discovery needed |

---

## Calling convention

All studio operations go through `execute-operation-sync`:

```bash
aliyun bpstudio execute-operation-sync \
  --service-type studio \
  --operation <MethodName> \
  [--application-id <app-id>]  \
  --attributes key1=value1 key2=value2 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

- `--service-type studio` is fixed (immutable)
- `--operation` is the method name (PascalCase, e.g. `CreateTemplate`)
- `--application-id` is required for **application-related operations**; it can be
  omitted for pure template operations (e.g. ShareTemplate)
- `--attributes` carries the operation parameters (space-separated key=value); the
  `uid` is injected server-side from the auth context and must NOT be passed by
  the caller
- The return value is the synchronous result JSON — raw-print it to inspect

---

## Currently collected operations

| File | Operations |
|---|---|
| `studio.md` | `CreateTemplate` (save an application as a template), `ShareTemplate` (share a template with a specific user) |

Later operations (CloneTemplate / ShareAllPrivateTemplate /
UnShareAllPrivateTemplate / QueryMarketTemplates / ...) are added as needed.

---

## Minimum steps to add an operation

1. Append a recipe section to the relevant `<group>.md` (parameter table + command
   example + constraints + common errors)
2. Add a row to the table in this README
3. Append the trigger phrases to the operations row of the SKILL.md routing table
