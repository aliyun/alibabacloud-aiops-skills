# Scenario: Noisy alerts and missing notifications

Follow [Scenario boundaries](index.md#loading-and-execution-boundaries) for confirmation/gaps and [Scope](../common/scope.md) for accounts.

Related: [Mission conversion](diagnosis-to-mission.md), [Employee setup](setup.md).

Supporting documents by step:

| Current step | Read |
| --- | --- |
| Read-only diagnosis | [Chat](../conversations/chat.md), [Background](../conversations/background.md), [Control](../conversations/control.md) when needed |
| Official advice/practices | [Knowledge](../knowledge/index.md), [Practices](../practices/index.md) |
| Selected recurring inspection | [Mission conversion](diagnosis-to-mission.md) |
| Notification/tool gaps | [Notifications](../resources/notifications.md) or relevant [Resources](../resources/index.md) |
| Execution | [Checks](../checks.md), relevant [Shared conventions](../common.md) for confirmation/unknowns |

## Scope

Use for alerts/records needing inspection or notifications. Verify real evidence first, then suggest supported measures.

### Out of scope

Single-cause diagnosis uses chat directly. This workflow does not change production code/databases/alert rules. Without records, report gaps; do not fabricate faults or promise prevention.

### Safety boundaries

Inspection is read-only. Installation/permissions/Missions/notifications/messages need explicit list authorization. A prevention goal does not authorize all remediation.

## Steps

### Object coordinates and prerequisites

| Information | Source | Gap handling |
| --- | --- | --- |
| Employee/threadId | User/original diagnosis | Reuse or list configuration gap |
| Alert/report/window/service/environment | Real records/attachments/reports | Host selector or one necessary question |
| Inspection/notification/advice intent | User request | Diagnose and present choices; do not create automatically |
| Schedule/recipient | Selected measures only | Ask after selection |

### Read-only inspection

1. Verify alerts/failures/reports and group by targets/time/symptoms. Without evidence, stop cause conclusions and configuration; gaps do not prove an account has no alerts.
2. If records leave the cause unclear, reuse an existing diagnosis or start an exact read-only diagnosis.
   Wait in background with the original threadId. Separate supported causes, inference, and gaps; failed diagnosis prevents certain remediation.
   For notification or activation gaps already supported by records, use the delivery-chain branch below without another diagnosis.
3. Query related employee/Mission/notifications only. Skip unneeded CMS/agents. Public guidance does not replace account evidence.

### Decide from the evidence

| Evidence | Assessment | Next step |
| --- | --- | --- |
| Missing exact alert/time/report | Cause unverified | Locate before conclusions/writes |
| Records but insufficient cause | More investigation | Query thread/read-only diagnosis and list directions |
| Known cause needs monitoring | Inspection option | Define goal/period and convert to Mission |
| Inspection with notification/activation gaps | Delivery chain review | Read object/Mission configuration and list gaps |
| Code/rule/production changes needed | External tools | Deliver evidence/advice to authorized capabilities |
| Saved without runtime/receipt | Effects unverified | Track exact Task/receipt; preserve configuration |

### Confirm the changes

List exact coordinates/differences/schedules/recipients/impact. Reuse authorization for the same whole list; reconfirm new objects/impact. Advice-only ends here. Messages need explicit targets/authorization.

### Apply changes and verify

1. Execute selected measures. Use [Mission conversion](diagnosis-to-mission.md) with existing results/resources, or object documents for tools/notifications. Add checks for new services only.
2. Findings supports employee switch saving only; subtasks/console handling remain external. See [Employees](../resources/employees.md).
3. Read back exact fields; verify unknown objects before recreating. Track exact Task/report and separate recipient evidence when needed.
4. Report causes/measures/saving/unverified effects and the risk each measure reduces, without claiming causes eliminated.

### Commands for the current step

Diagnose only with exact evidence; otherwise report gaps. Use selected configuration workflows. Commands are optional.

```bash
python3 scripts/starops.py check --group conversations
```

```bash
python3 scripts/starops.py conversations chat --employee <EMPLOYEE> --question '<READ_ONLY_ALERT_DIAGNOSIS_WITH_TIME_AND_TARGET>'
```

```bash
python3 scripts/starops.py conversations history --thread <THIS_THREAD>
```


## Results

### Completion checks

- Separate causes/inference/advice/executed changes.
- Writes implement selected measures with inspectable results/gaps.
- Report observed prevention only, not configuration as business effect.

## Limits and failure handling

- Separate advice/saving/effects and check installation/Mission/notification authorization.
- Never run unauthorized destructive production tools for prevention. Use authorized external diagnostics for missing delivery evidence.
- Prevention needs real execution/future alert observation; missing evidence remains unverified.

### Recommendations

- Link measures to evidence/checkable targets; otherwise list investigation.
- Add the minimum effective check/notification rather than accumulating resources.
- Skip completed Mission-conversion steps; reuse employees/tasks.
