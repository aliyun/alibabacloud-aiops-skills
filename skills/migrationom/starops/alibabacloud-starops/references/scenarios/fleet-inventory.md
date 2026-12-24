# Scenario: Inventory employees and Mission health

Follow [Scenario boundaries](index.md#loading-and-execution-boundaries) for confirmation/gaps and [Scope](../common/scope.md) for accounts.

Related: [Setup](setup.md), [Alert prevention](alert-prevention.md).

Supporting: [Employees](../resources/employees.md), [Missions](../missions/configuration.md), [Tasks/reports](../missions/execution.md), [Skills](../resources/skills.md), [MCP](../resources/mcp.md), [Agents](../resources/satellites.md), [Batch](../common/batch.md), [Checks](../checks.md).

## Scope

For handovers, monthly inventories, or Mission checks across employees. Start with quick employee/Mission records, then inspect selected tools/agents/runs.

### Out of scope

Use setup for one employee's compatibility. Do not delete/disable/restrict/notify automatically. Update age does not prove disuse; empty lists/missing references do not prove deletion.

### Safety boundaries

Both levels are read-only. Check/page/summarize each region separately. Show deep-query objects/volume/content first. Later writes need exact lists and impact confirmation. Agents never read credential exports.

## Steps

### Object coordinates and prerequisites

| Information | Source/handling |
| --- | --- |
| profile/region/scopes | User selection, or show/confirm check scope/sources once |
| Whole account or selected employees | User request; no employee filters for account-wide queries |
| Quick or deep inspection | Quick first; select objects for details |
| Age threshold/window | Agree with user; 30 days is a candidate threshold only |
| Time source/timezone | Employee ISO+Z is UTC; calibrate zone-less Mission times |
| Later actions | Inventory read-only; list changes/impact separately |

Reuse known details. Use host selectors for gaps or ask necessary next-step information.

### Read-only inspection

1. Quick inventory: check needed resource/Mission commands. Fully list employees and account Missions with unchanged filters, deduplicate names, and retain page request_ids. Mission employee filters are optional; no per-employee call is needed.
2. Summarize employee names/descriptions/status/update/findingsEnabled and Mission names/employee/enabled/update/notification policy. Mark missing fields not returned; get candidates for firm conclusions.
3. Normalize boolean and string true/false alike. Other/missing values are unknown. Missing employees do not make unknown Findings false.
4. Employee Z times are UTC. Calibrate zone-less Mission times against exact known Task/log times before subtracting local time. Until then, Mission age conclusions remain unverified.
5. Deep queries: select employees and create separate read-only batches for Skills/MCP/Satellites, one command/scope each. One item per employee per round; pagination uses later rounds. Query only real satelliteIds.
6. Query requested Missions/windows through full list-tasks pages and exact thread reports as needed. Separate disabled/no-records/failure/timeout/reference gaps. Do not trigger Tasks for inventory.

Quick volume depends on two list page counts. Deep volume is at least selected employees × 3 plus pages/agents/Tasks. No seconds-level promise. Read-only batch executes queries immediately; show the host plan before execution, not as a preview call.

### Decide from the evidence

Objects may have multiple labels. Deduplicate totals; categories need not be exclusive.

| Category | Evidence | Advice/gaps |
| --- | --- | --- |
| Potentially unused | Older than agreed threshold and no description | Check duties/use, ownership/disable options; age alone cannot justify deletion |
| Potentially silent | Enabled Mission with empty policy and employee Findings verified false | Get notification/policy; incomplete configuration/receipt cannot prove complete silence |
| No notifications | Exact get shows all supported channels empty/unusable | Suggest channels/recipients; verify saving/activation/receipt separately |
| Uncertain ownership | Mission employee absent from complete list or insufficient evidence | Get exact objects; distinguish scope/permissions/absence, not Findings false |

Check notificationPolicy and notification separately. Missing list fields are not absent notifications. See Mission contactGroup/call limits. Missing timezone/configuration/runs leave conclusions unverified.

### Confirm the changes

Deliver candidates with evidence/actions/gaps first. For selected changes list coordinates/differences/impact and confirm the whole batch once. Disabling preserves objects; deletion has no automatic recovery.

### Apply changes and verify

1. Inventory-only requests end with reports, no writes. Use related configuration/permission/schedule workflows with existing evidence/scope.
2. Get fresh configuration before changes and preserve other fields through merging. Delete/disable only explicitly authorized objects; verify unknowns before resending.
3. Read exact changed fields. Verify runs/reports/receipt separately; otherwise report saving only.

#### Quick inventory commands

First page below; continue nextToken with unchanged conditions.

```bash
python3 scripts/starops.py check --group resources --command list-digital-employees --profile <P> --region <R>
python3 scripts/starops.py check --group missions --command list-missions --profile <P> --region <R>
python3 scripts/starops.py resources list-digital-employees --max-results 100 --profile <P> --region <R> --json
python3 scripts/starops.py missions list-missions --max-results 100 --profile <P> --region <R> --json
```

#### Deep read-only batch example

Use this format separately for each of three list commands. This example queries Skills only. items uses rawName fields; replace candidates with exact employee names.

```json
{
  "group": "resources",
  "command": "list-digital-employee-skills",
  "scope": {"profile": "<P>", "region": "<R>"},
  "common": {"maxResults": 100},
  "items": [{"name": "<EMPLOYEE_1>"}, {"name": "<EMPLOYEE_2>"}],
  "independent": true
}
```

```bash
python3 scripts/starops.py batch --file <REVIEWED_READ_ONLY_BATCH_JSON> --json
```

## Results

Report scope/time/pagination/counts and object → category → evidence → advice → prerequisites. Separate failed/timed-out/disabled/no-record Missions. Link exact objects/request_ids and keep ownership/unknowns separate from false.

## Limits and failure handling

Saved-data review proves past results only. Real deep acceptance requires current pagination/batch/machine evidence. Categories may be empty; state coverage and never fabricate cases. If all four require real examples, keep missing cases unverified.
