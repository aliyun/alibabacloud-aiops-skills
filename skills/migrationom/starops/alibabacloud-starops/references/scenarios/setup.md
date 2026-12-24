# Scenario: Connect employee tools and inspection

Follow [Scenario boundaries](index.md#loading-and-execution-boundaries) for confirmation/gaps and [Scope](../common/scope.md) for accounts.

Related: [Private access](intranet.md), [Missions](diagnosis-to-mission.md).

Supporting documents by step:

| Current step | Read |
| --- | --- |
| Duties, product limits, similar approaches | [Knowledge](../knowledge/index.md), [Practices](../practices/index.md), [Plans](../subscription.md) when relevant |
| Employee/tool inventory and configuration | [Employees](../resources/employees.md), [Default rules](../resources/employees.md#writing-and-configuring-default-rules), [Skills](../resources/skills.md)/[MCP](../resources/mcp.md) as needed |
| Private/machine access | [Private access](intranet.md) |
| Missions/notifications | [Configuration](../missions/configuration.md), [Notifications](../resources/notifications.md) |
| Plans, trials, reports | [Plans](../missions/plan.md), [Execution](../missions/execution.md), [Background](../conversations/background.md) for waits |
| Cloud execution | [Checks](../checks.md); relevant [Shared conventions](../common.md) for changes/credentials |

## Scope

Use for new setup or connecting dependent Skills/MCP/private access/inspection/notifications on existing employees. Also use for read-only compatibility checks of Skill contents, Mission instructions, ownership, and timing. Inventory first, then fill gaps or report findings.

### Out of scope

Skip for employee creation alone, one known Skill/MCP, independent known APIs, or concepts. Use group documents directly.

### Safety boundaries

Inventory read-only first. List objects/impact for new employees/tools/notifications/machines/permissions/schedules, showing the complete change list.

## Steps

### Object coordinates and prerequisites

| Required information | Source and gap handling |
| --- | --- |
| Exact objects | Employee, dependent Skills/MCP/Missions/notifications only, from lists/exact queries |
| Next-step prerequisites | Duties/goals/resources and check/configure/trial intent; reuse user information |


### Read-only inspection

1. Define configuration, dependency review, or runtime verification as the deliverable. Extract service/duties/recurrence/notification needs. Ask necessary gaps only; employee setup does not automatically include installation/write permissions/notifications.
2. Confirm scope and check relevant groups. Query only actual dependencies with full pagination. Skip notifications if unnecessary and machines/extensions without Satellites. Read plan limits publicly; state unavailable subscription-query support.

### Decide from the evidence

| Evidence | Assessment | Next step |
| --- | --- | --- |
| Configuration/references satisfy goals | Reusable | Report compatibility without recreation |
| Missing tools/agents/notifications/tasks | Dependency gaps | List by order and stop dependent steps |
| Skill contents conflict with Mission instructions/ownership | Incompatible | List exact references/differences; fix after confirmation |
| Saved but unrun | Effects unverified | Track exact threads/Tasks only when requested |

### Confirm the changes

List reusable/new/changed/skipped items and dependencies. Check every needed command/parameter with --help before combined writes. Explain changes beyond authorization, permissions/connections, and installation; obtain necessary confirmation.


### Apply changes and verify

1. Configure employee/tools first. Create only missing employees; write/read back [default rules](../resources/employees.md#writing-and-configuring-default-rules) when needed. Add dependent Skills/MCP with user credential-file paths. Complete private-access workflow if needed. Pause steps depending on failures.
   Before updating existing configuration, follow [Backup before update](backup-before-update.md).
2. Configure Missions/notifications only when requested. Save confirmed goals. Check CMS only when needed; reuse/create recipients and handle activation. Registration is not delivery.
3. Check coordinates, ownership, references, and fields. Read Skills against Mission names/capabilities/plans/timezone/enable state. Matching names prove consistency, not loading. Read back important changes as needed. For check-only requests, report findings/unverified items without trials. Discovery proves catalogs; usability needs the same employee's runtime records.
4. Trial only when authorized using read-only diagnosis or Mission execution. Verify blueprint enabled conditions without enabling future schedules unilaterally. Track exact threadId/taskId through reports. Verify delivery separately; otherwise report configuration and unverified items.

### Commands for the current step

Inventory first and choose writes from the change list. Commands below are optional by step.

```bash
python3 scripts/starops.py check --group resources
```

```bash
python3 scripts/starops.py resources get-digital-employee --name <EMPLOYEE>
```

```bash
python3 scripts/starops.py resources list-digital-employee-skills --name <EMPLOYEE>
```


## Results

### Completion checks

- Every requested resource has exact coordinates and checkable results; distinguish reused/new items.
- Report usable only for targets actually run/inspected. Separate saving, execution, report content, and delivery.
- Unmet dependencies, unknown writes, or incomplete external steps prevent whole-workflow completion.

## Limits and failure handling

- Configure needed resources only; explain dependencies/impact before adding machines/tools/permissions and follow the authorized list.
- Never bypass scripts for native business commands or read real credentials. Users prepare files; Agents use paths.
- Connectors/RAM/subscriptions are external gaps. [Employees](../resources/employees.md) covers Findings switches only; Mission/console items lack entries.
- Query exact objects after timeouts before proceeding. Cleanup requires exact lists and authorization checks.

### Recommendations

- Verify one representative target before expansion. Use verified batches with one list confirmation for repeated operations.
- Reuse activated recipients and online agents to reduce dependencies.
- Retain non-sensitive changes/IDs and separate completed, failed, and dependency-blocked items.
