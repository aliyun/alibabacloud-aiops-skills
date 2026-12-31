# Report Templates

Every branch must end with a Markdown report. Pick the template matching the
branch.

## Deploy / Recover (branches B, D)

```markdown
# CADT Deploy Report — <application_name>

| Field | Value |
|---|---|
| Application ID | `<application_id>` |
| Application name | `<application_name>` |
| Region | `<area_id>` |
| Template ID / name | `<template_id>` / `<template_name>` |
| Final status | `<status>` (e.g. Deployed_Success) |
| Client token | `<client_token>` |
| Elapsed | `<seconds>` s |

## Resource list
<List the key fields of snapshot.resource_list: name / type / status>

## Pricing (three columns mandatory)
<pricing-display.md template — must show one_price / original_price / price together>

## Errors
<Pass through snapshot.resource_errors[] + errors[] item by item; do not summarize>

## Suggested next steps
- View details: `aliyun bpstudio get-application --application-id <id>`
- If Partially_Deployed_Success: go to branch D to fix the variables and redeploy
```

## Modify (branch E)

```markdown
# CADT Modify Report — <application_id> / <instance_name>

| Field | Value |
|---|---|
| Old spec | `<old_spec>` |
| New spec | `<new_spec>` |
| Final status | `<status>` (Modified_Success / Modified_Failure) |
| Task ID (price) | `<task_id>` |

## Price diff (three columns mandatory)
<one_price / original_price / price comparison table>

## Errors
<Pass through errors[]>
```

## Release / Delete (branch G — FORBIDDEN, console redirect)

> This skill does NOT execute release/delete. Branch G only outputs a
> "read-only impact display + console guidance" report.

```markdown
# CADT Release/Delete Guidance — <application_id> (NOT executed by this skill; complete it in the console)

| Field | Value |
|---|---|
| Application name | `<name>` |
| Current status | `<status>` (read-only get-application result) |
| Operation | Release/Delete — **FORBIDDEN through this skill** |

## Impact display (read-only)
<Split .Data.ResourceList[] by ResourceType:
  != Import -> the console "Release Application" destroys this resource;
  == Import -> only detached from the graph; the resource stays and keeps billing>

## Console steps
1. Open https://bpstudio.console.aliyun.com
2. Find application <application_id>
3. Release Application (destroys the graph resources) / or Delete Application (removes the record only, leaving orphan resources that keep billing)
4. Release is async and irreversible — watch the final status in the console

## Notes
<Restate to the user the release/delete semantics and the orphan-resource risk from application-states.md>
```

## Common rules

- Keep raw statuses (`Deployed_Success` / `Partially_Deployed_Success` / ...)
  alongside any localized translation.
- Do not include AK/SK, tokens, or signatures in the report.
- Do include `client_token` values used for writes — they aid in support
  tickets and idempotency debugging.
