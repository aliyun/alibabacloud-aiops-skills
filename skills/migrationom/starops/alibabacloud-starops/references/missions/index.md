# Mission group index

See [Shared parameters](../common/parameters.md) for common flags and [Scope](../common/scope.md) for account confirmation.
This page lists business parameters and specialized differences only. See the [entry-point table](../common/exit-codes.md) for exit codes.

Mission is persistent configuration; Task is one execution; reports belong to that Task. Judge them separately. Run one [preflight check](../checks.md) before cloud operations. See [Shared conventions](../common.md). This group checks starops/sts and is unnecessary for single conversations/resource changes.

| Document | When to read |
| --- | --- |
| [plan.md](plan.md) | Natural-language goals, plan generation/changes/confirmation, runtime assistance |
| [question-format.md](../conversations/question-format.md) | Goals without a specified format or independently executable Mission prompts |
| [configuration.md](configuration.md) | Create/query/update/enable/disable/delete Missions |
| [execution.md](execution.md) | Manual runs, Tasks, reports, acceptance/completion/report distinctions |

For questions only about notification channels, limits, or immediate execution, read [Notification differences](configuration.md#notification-differences) and retrieve official APIs as directed. Do not run cloud checks/configuration commands.

For periodic Missions, read [Before configuring schedules](plan.md#before-configuring-schedules) for minimum interval, default timezone, and total blueprint count.

## Command navigation

| Command | Purpose | When to use |
| --- | --- | --- |
| `list-models` | Local model and effort registry | No account or preflight needed; see [Model selection](../common/models.md) |
| `create-mission`, `get-mission`, `list-missions`, `update-mission`, `delete-mission` | Mission configuration | Use when goals/configuration are clear; see [configuration.md](configuration.md) |
| `run-mission-task` | One manual execution | Trial or temporary run of an existing Mission |
| `list-tasks`, `result` | Execution records and conversation location | Verify execution; see [execution.md](execution.md). result queries once |
| `list-artifacts`, `get-artifact`, `get-artifact-download-url` | Execution artifacts | Known report paths; see [Artifacts](../resources/artifacts.md) |

For unclear plans, read [plan.md](plan.md) and use conversation interactions; no separate planning API is invented here.

## Related scenarios: choose as needed

To turn diagnosis/knowledge/reports into Missions, read [One-time goal to Mission](../scenarios/diagnosis-to-mission.md). For account/region copies, read [Copy configuration](../scenarios/copy-configuration.md). Use group documents directly for known configuration, runs, or Task queries. See [Scenarios](../scenarios/index.md) for combinations.

Commands: create-mission/get-mission/list-missions/update-mission/delete-mission/run-mission-task/list-tasks (ordinary APIs); result (one-query helper). Planning uses [conversation](../conversations/index.md) chat/history/interact.

Key boundaries:

- Configuration returns this call's result, without continuous tracking.
- Retain taskId/threadId after triggering. Acceptance, Task completion, and inspected report content are separate.
- Disabling Mission affects future schedules only, not running Tasks.
- Verify plan confirmation, human assistance, execution, and reports separately. Do not promise combined usability without evidence.
Read [Artifacts](../resources/artifacts.md) for Task outputs. This group also provides list-artifacts/get-artifact/get-artifact-download-url.
