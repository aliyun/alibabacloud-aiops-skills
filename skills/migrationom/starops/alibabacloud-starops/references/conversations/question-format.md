# Recommended question format

See [Shared parameters](../common/parameters.md) for common flags and [Scope](../common/scope.md) for account confirmation.
This page lists business parameters and specialized differences only. See the [entry-point table](../common/exit-codes.md) for exit codes.

Use this template only when the user specifies no format. Preserve clear original goals, scope, and expected output without rewriting them into a template.

## Scope

Applies to chat/create-chat turn questions, Mission diagnosis/inspection goals, and recurring goals derived from one-time diagnosis.

Does not format Mission blueprint/schedule/notification configuration or execution. See [configuration.md](../missions/configuration.md) and [execution.md](../missions/execution.md); this page covers goal text only.

## Steps

### Five-part template

| Part | Contents | Example |
| --- | --- | --- |
| Goal | Conclusions and deliverables | Find the cause of order-service 5xx growth and suggest actions |
| Scope | Actual employee/account/region/resources/sources | Employee <EMPLOYEE>, account <ACCOUNT> (cn-beijing), cluster X logstore Y |
| Window and timezone | Failure time or analysis window with timezone | Failure at 2026-12-18 14:00 Beijing time; inspect one hour on either side |
| Output | Structure, fields, count, language | Cause, impact, cascading effects, suggestions by service |
| Constraints | Allowed/prohibited actions | Read-only queries; no changes or notifications |

### Writing guidance

1. Use relevant parts only. Ask only for missing details affecting execution. Reuse confirmed employee/account/scope and same-thread context; never guess accounts/IDs.
2. Use actual names for employees/accounts/regions/resources/sources, not vague references to prior environments.
3. Group multiple accounts/resources under the same goal in one turn, continuing related questions in the same thread. See [chat.md](chat.md). Do not send concurrent turns while running.

### Diagnosis and inspection

- Diagnosis: describe symptoms/evidence first (errors, events, metrics, time), then request causes, impact, cascading effects, and fixes. Mark insufficient evidence pending confirmation. Continue follow-ups in the same thread; use [Mission conversion](../scenarios/diagnosis-to-mission.md) for recurring work.
- Inspection: provide health criteria (thresholds, state, comparison objects/windows), scope, log sources, and time window. Mark unreadable sources unverified; missing data is not healthy. For reports only, specify read-only queries/reporting with no tasks or changes.

### Mission goal text

- Each Task conversation is independent. Include actual targets, checks, account/resources/sources/baselines as needed; never rely on prior turns.
- Rolling windows belong in goals (past 24 hours each run); trigger times belong in schedules (daily 09:00 Beijing). Express separately.

### Skills and attachments

- References remain in the same text body after the question. See exact [Skill/attachment syntax](chat.md#skill-and-attachment-syntax).
- chat --file adds attachment blocks after successful upload; write only the question.
- Body references prove only inclusion. Verify actual file reads/content and Skill-specific steps/results, plus loading/tool records when available; see [chat.md](chat.md#skill-and-attachment-syntax).

## Results

- Check only dimensions the user specified: conclusions, matching scope, window/timezone, structure, and constraints. Unrequested template parts are not missing requirements.
- Check each account/resource group. Follow up only on mismatched dimensions in the same thread instead of resending everything.

## Limits and failure handling

- This format adapts official material; it is not server-required. Other formats execute normally.
- Missing source permissions cause gaps. Read [Permission layers](../ram-policies.md) and [Official permission guidance](../knowledge/index.md#choose-material-by-question) to identify required permissions or narrow goals. [check](../checks.md) verifies CLI/plugins/caller credentials, not employee source permissions.

## References

Official material:

- [Natural-language diagnosis](https://help.aliyun.com/zh/starops/use-cases/natural-language-driven-fault-diagnosis-practice.md): targets, recent hour/failure time, causes/impact/cascades/suggestions, follow-ups, recurring conversion.
- [Default rules](https://help.aliyun.com/zh/starops/user-guide/configure-default-rules.md): roles, sources, analysis/output constraints, time windows, iteration.
- [Cross-account inspection](https://help.aliyun.com/zh/starops/use-cases/starops-cross-account-cloud-resource-diagnostics-and-inspection.md): connectors/accounts/resources/regions/baselines, logs/windows, unverified gaps; daily 09:00 Beijing report-only scenario.
- [Timed triggers](https://help.aliyun.com/zh/starops/getting-started/timed-task-trigger.md): goals, scope, frequency, output, constraints, focus. This project's five parts combine focus into goals/output; they are not an official required format.
