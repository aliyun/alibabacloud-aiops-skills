# Scenario index

For multi-step goals, select an applicable workflow here. Scenarios guide Agents; they add no commands and need not fit every question.

## Current situation → first step

Extract existing objects, problems, and desired results from the user. Select the first step, load that workflow, and read current-step documents only. Reuse known employees, threads, and resources across scenarios.
When several workflows apply, choose the one matching the requested result and use the others only for unmet dependencies.

| Current situation | First step | Continue or switch when | Document |
| --- | --- | --- | --- |
| Employee setup or disconnected tools/inspection/notifications | Query employee/dependencies and list gaps | Private access → intranet; recurring work → Mission | [setup.md](setup.md) |
| Existing Skill/Mission compatibility check | Read Skill contents and Mission goals/ownership/plan | Report differences for checks only; write when fixes are requested | [setup.md](setup.md) |
| How to configure employee permissions or choose roles | Read permission layers, then fetch official caller and employee guidance | Explain the requirements; no cloud checks or permission changes | [Permission knowledge](../knowledge/index.md) |
| How to use STAROps or improve its use | Fetch the practices homepage and select an introduction or question-writing article from its links | Fetch the selected article; report missing sources when no match exists | [Best practices](../practices/index.md) |
| Private/on-premises/cross-cloud access or bound tools failing | Choose cloud MCP or machine access, then inventory | Configure agent/install/bind/extensions in order; verify authorized read-only targets | [Private access](intranet.md) |
| Turn diagnosis/questions/reports into recurring or post-release checks | Reuse results; define goals and real periodic/event sources | Diagnose first only if needed; query/reuse existing Missions | [diagnosis-to-mission.md](diagnosis-to-mission.md) |
| Prevent repeated alerts, noisy rules, or missing delivery | Get exact alerts/failures/reports for read-only diagnosis | Inspection → Mission; delivery → notifications; rule changes are external | [alert-prevention.md](alert-prevention.md) |
| Rebuild working configuration in another account/region | Confirm both scopes; inventory source and target gaps | Map roles/network/notifications/credentials, then rebuild by dependency | [copy-configuration.md](copy-configuration.md) |
| Account handover or all-employee/Mission health inventory | Fully list employees/account Missions; report candidate risks | Query selected tools/agents/runs through read-only batch when needed | [fleet-inventory.md](fleet-inventory.md) |
| Back up before employee Skill/configuration or batch updates | Exact get and complete redacted backup with coordinates | Verify host backup for single updates; approved batch backs up before updating/read-back | [Backup before update](backup-before-update.md) |

Use group documents directly for one resource, known-field changes, single attachment diagnosis, or local satellited status. For concepts/plans only, fetch public material without cloud checks. Clarify only what affects the first step; keywords alone do not justify full workflows.

## Scenario document structure

Use Scope → Steps → Results → Limits and failure handling with six decision steps:

1. Define applicability, exclusions, and safety boundaries.
2. Identify account/region/objects/prerequisites. Reuse user information; use host selectors for gaps, or ask only necessary questions.
3. Read current state with complete pagination; record evidence/gaps.
4. Classify by evidence, next action, and missing proof.
5. List exact objects, differences, and impact before writes. Preview whole batches. Reuse authorization for the same list; reconfirm changes.
6. Execute through project scripts and verify exact objects as needed. Check original requests before handling failed/unknown outcomes.

Each page links related scenarios and step-specific documents. Missing evidence is a gap, not combined proof of saved configuration, readiness, delivery, and business effects.

## Loading and execution boundaries

Confirm/reuse scope only per [Account and region](../common/scope.md).
Prefer host selectors for missing details; otherwise ask only necessary information and reuse known coordinates.
List exact objects/differences/impact for multiple writes. Continue with authorization covering the same list; reconfirm changed lists.
Verify unknown outcomes before resending.

- Ordinary entry points remain [Conversations](../conversations/index.md), [Missions](../missions/index.md), [Resources](../resources/index.md), [Knowledge](../knowledge/index.md), and [Practices](../practices/index.md).
- Public reads need no checks. At cloud execution, check required prerequisites and reuse within unchanged scope/environment. Add new services such as CMS; recheck scope/authentication/environment changes or failures. Local satellited checks only the client; install/bind add cloud checks.
- Conversations/Tasks require later result tracking. Normal resource/Mission configuration returns are final for the call. Add queries only when a scenario needs configuration/usability verification, not universal polling.
- Workflows define order/decisions. Read group command templates and --help for fields; never guess or use unregistered APIs.
- Read relevant [common.md](../common.md) topics for credentials, merging, batches, and unknown results. Users supply paths; Agents do not read credentials.
- Use existing scripts only. RAM policies, connector setup, subscription, and billing are external steps/gaps. Findings supports employee findingsEnabled saving only; no Mission subtask/console-item API. See [Findings](../resources/employees.md#findings).
- Verify execution/delivery/readiness separately and mark absent evidence unverified; see [Verification levels](../common/results.md).

## Report format: placeholders

Completion checks use this **placeholder** format; angle brackets are not actual results:

```text
Completed: <EMPLOYEE/REGION> <OBJECT> <ACTION>, request_id <ID>; read-back <FIELDS> match.
Incomplete: <OBJECT> stopped due to <error.kind/condition>; later <ITEMS> not sent.
Unverified: no evidence for <ACTUAL_CALL/MACHINE_SYNC/DELIVERY/REPORT_CONTENT>.
Decision needed: <CONTINUE_ITEM/ADDITIONAL_AUTHORIZATION_OR_CREDENTIALS>.
```

Follow [Result verification](../common/results.md#query-confirm-and-verify).
