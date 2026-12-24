# Scenario: Turn diagnosis or reports into recurring checks

Follow [Scenario boundaries](index.md#loading-and-execution-boundaries) for confirmation/gaps and [Scope](../common/scope.md) for accounts.

Related: [Alert prevention](alert-prevention.md), [Employee setup](setup.md).

Supporting documents by step:

| Current step | Read |
| --- | --- |
| Diagnosis/questions/waiting | [chat.md](../conversations/chat.md), [background.md](../conversations/background.md) |
| Confirmation/reconnect/stop | [control.md](../conversations/control.md) |
| Plans/schedules | [plan.md](../missions/plan.md), [configuration.md](../missions/configuration.md) |
| Recipients/activation | [notifications.md](../resources/notifications.md) |
| Task execution/reports | [execution.md](../missions/execution.md) |
| Event prerequisites/practices | [Knowledge](../knowledge/index.md), [Practices](../practices/index.md) |
| Cloud steps | [Checks](../checks.md), relevant [common.md](../common.md) for merging/unknowns |

## Scope

Use to turn diagnosis, knowledge, or reports into Missions with optional verification, including post-release inspection and existing Missions. Text-only goals still apply. Configure notifications only as needed.

### Out of scope

Skip one-time questions or known Mission queries/switches. This Skill does not deploy.

### Safety boundaries

Reuse results/tasks first. Check authorization separately for schedules, runs, notifications, and permissions. Future schedule disabling differs from stopping current execution.

## Steps

### Object coordinates and prerequisites

| Required information | Source and gap handling |
| --- | --- |
| Exact objects | Employee/thread/Mission/blueprint/recipients from actual queries |
| Prerequisites | Goal, periodic/real-event source, timezone, trials, allowed actions |


### Read-only inspection

1. Define employee/content/report/frequency or event. Add service/environment/release time only when needed. Distinguish periodic from post-deployment triggers; do not create Missions without long-term intent.
2. Run read-only diagnosis/questions only when explicitly requested or needed. Reuse results/confirmed goals otherwise. Public knowledge needs no cloud checks. Use host background execution, retaining thread/original output. Check usually after 5 minutes or 10 for longer runs, subject to user/host rules; never recreate turns. See control.md.
3. Inspect answers/evidence/errors/gaps and confirm recurring goals, criteria, reports, and actions. Reuse explicit authorization; reconfirm changed goals/impact. Completed diagnosis does not prove future inspection.

### Decide from the evidence

| Evidence | Assessment | Next step |
| --- | --- | --- |
| One-time goal only | No recurring need | Use original group; no Mission |
| Same-goal results/Mission exist | Reusable | Query and preserve non-target fields |
| Clear recurring goal | Schedulable | Check frequency/timezone/goal and list changes |
| Deployment trigger lacks real source | Unmet event prerequisites | List external gap; let user choose periodic alternative |
| Saved configuration without exact Task/future trigger | Runtime unverified | Collect evidence; manual success is not scheduling proof |

### Confirm the changes

Confirm employee/goals/blueprints/switches/recipients/actions. For plans only, deliver plans. Preview batches. Runs/delivery require existing authorization; never enable schedules just for trials.


### Apply changes and verify

1. Choose real scheduling. cron minimum is 5 minutes. Post-deployment triggers require supported sources such as connected SLS logstore/SPL; GitHub/release events are not automatically connected. Offer gaps/periodic alternatives without unilateral substitution.
2. Reuse passed STAROps checks and same-goal Missions, preserving other fields. Discuss new plans if needed, then save confirmed blueprint/configuration. Explain enabling/actions; do not expand permissions for inspection.
3. Configure notifications only when needed, checking CMS and reusing/creating recipients. Credentials use files; recipients activate. Explain ineffective contactGroup/disabled call; choose supported channels and verify receipt.
4. For authorized trials, verify enabled blueprint/top-level switch without unauthorized future scheduling. Record taskId/threadId, locate that Task through full result/list-tasks pagination, and never substitute latest runs. Wait/query, inspect its report, and verify delivery separately.
5. Report configuration, manual trial, report, notification, and event-source states separately. Manual success cannot prove future triggers; unobserved triggers remain unverified.

### Commands for the current step

Choose current-step commands in conversation/configuration/execution order. Existing diagnosis skips chat; host runs chat in background. Create/run only authorized items.

```bash
python3 scripts/starops.py conversations chat --employee <EMPLOYEE> --question '<CONFIRMED_GOAL>'
```

```bash
python3 scripts/starops.py missions create-mission --input-file <CONFIRMED_NON_SENSITIVE_JSON>
```

```bash
python3 scripts/starops.py missions result --name <MISSION>
```

```bash
python3 scripts/starops.py conversations history --thread <THIS_TASK_THREAD> --employee <EMPLOYEE>
```


## Results

### Completion checks

- Confirmed goals match employee/plan/schedule/notifications.
- Trials/report content belong to exact Tasks; delivery has separate evidence.
- State unverified triggers/combinations; preserve original configuration.

## Limits and failure handling

- Wait/query the same running execution. Inspect complete answers/evidence; exits/partial text alone are insufficient.
- Deployment event connectors are external; list setup steps and verify actual sources.
- Mission disabling affects future schedules only. Stop exact execution threads on explicit interruption requests.
- Query unknown task/notification/configuration outcomes before further authorized action, avoiding duplicate creation/overwrites.

### Recommendations

- Start with one clear read-only goal, then expand. Define evidence/actions before recurring prompts.
- Retain Task coordinates/check times. Host completion/confirmation notifications may allow earlier checks; without them use agreed same-thread queries.
- Deliver achievable configuration and missing notification/event prerequisites without claiming a complete execution chain.
