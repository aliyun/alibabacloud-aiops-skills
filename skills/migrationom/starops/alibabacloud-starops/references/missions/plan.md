# Goals, plans, and runtime assistance

See [Shared parameters](../common/parameters.md) for common flags and [Scope](../common/scope.md) for account confirmation.
This page lists business parameters and specialized differences only. See the [entry-point table](../common/exit-codes.md) for exit codes.

## Scope

Discuss goals and generate/adjust plans in employee conversations, then save confirmed content to Mission. Runtime assistance reuses human confirmation. Examples use conversations chat/history and missions update-mission only; see [chat.md](../conversations/chat.md) and [configuration.md](configuration.md) for full parameters/results.

## Before configuring schedules

Check three limits when configuring or explaining periodic Missions:

- Minimum cronExpression interval: 5 minutes. State this limit even when discussing daily execution.
- timeZone uses ±HHMM, default +0800. Explain execution time in the user's timezone.
- At most 10 Blueprints total per Mission.

Sources are blueprint fields in official [UpdateMission](https://help.aliyun.com/zh/starops/developer-reference/api-starops-2026-04-28-updatemission.md) and [GetMission](https://help.aliyun.com/zh/starops/developer-reference/api-starops-2026-04-28-getmission.md). For knowledge answers, read and cite relevant text with knowledge fetch --url <API_URL>. Configure through [configuration.md](configuration.md); verify execution with Task evidence.

## Steps

1. Use conversations chat to discuss goals and generate plans. Format with [question-format.md](../conversations/question-format.md). Preserve clear user goals and reuse confirmed employee/account/scope without irrelevant questions. Only completed with a nonempty answer is output; see [chat.md](../conversations/chat.md).
2. Continue changes in the same chat --thread. Use history only to review prior discussion; reading records is not a new turn.
3. Plans come from conversation answers. Check [Schedule limits](#before-configuring-schedules), obtain user confirmation, then save using update-mission or create a new Mission per [configuration.md](configuration.md).
4. Verify saved plan with get-mission. Periodic/event execution needs separate evidence; see [execution.md](execution.md).
5. Handle interactive_pending using [control.md](../conversations/control.md), with user decisions bound to current call_id. Task assistance appears as conversation confirmation; use reconnect to restore and interact to respond.

### conversations chat

For new plan discussions, provide employee and scope. Continue with --thread so drafts remain in one conversation.

#### Example

Start with a goal:

```bash
python3 scripts/starops.py conversations chat --employee <EMPLOYEE> --region cn-beijing --question '<GOAL>'
```

Adjust the same plan:

```bash
python3 scripts/starops.py conversations chat --thread <THREAD_ID> --question '<REQUESTED_CHANGES>'
```

#### Parameters

These are planning parameters only. See --help and [chat](../conversations/chat.md#chat) for values/conflicts.

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--employee` | New conversations | String | Planning employee; saved context permits omission on continuation. Unknown Mission Task threads require it |
| `--question` | Yes | String | Goal or requested changes |
| `--thread` | Continuations | String | Previous THREAD output; keep multi-turn discussions together |
| `--model` | No | provider:modelId | Compare drafts from different models for this turn |
| `--profile` / `--region` | No | String | [Resolution chain](../common/scope.md); saved threads retain scope and reject conflicts before sending |
| `--timeout` | No | Integer seconds | Turn stream limit, default 1800 |

### conversations history

Use history to review prior drafts or lost output. It queries the same thread without starting a turn; continue discussion with chat --thread.

#### Example

```bash
python3 scripts/starops.py conversations history --thread <THREAD_ID> --employee <EMPLOYEE> --region cn-beijing --json
```

#### Parameters

Review parameters only; see --help and [history](../conversations/chat.md#history) for pagination/completeness.

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--thread` | Yes | String | Exact discussion ID, never a latest-thread substitute |
| `--employee` | Unknown threads | String | Required when local context is unavailable |
| `--profile` / `--region` | No | String | Unknown threads need scope via [resolution](../common/scope.md); saved threads retain coordinates |
| `--max-results` / `--max-pages` | No | Integer | Expand review for long discussions; 1–100 / 1–1000 |
| `--timeout` | No | Integer seconds | Query limit; individual pages have fixed timeouts. See history |

Continue with --next-token when needed; see [history](../conversations/chat.md#history).

### missions update-mission

Save only user-confirmed plans. Mandatory live Mission reads preserve omitted fields, so submit changes only.

#### Example

```bash
python3 scripts/starops.py missions update-mission --name <MISSION> --digital-employee-name <EMPLOYEE> --changes-file changes.json
```

#### Parameters

Plan-saving parameters only; see --help and [update-mission](configuration.md#update-mission) for writable fields/merging.

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Destination Mission |
| `--digital-employee-name` | Yes | String | Original hosting employee remains required |
| `--blueprint` | No | object | cron/event schedule; recursive objects, whole-array replacement |
| `--configuration` | No | object | Runtime configuration |
| `--changes-file` | No | JSON file | Changed fields, useful for multiline plans; current/changes files are optional and merge over live configuration |
| `--timeout` | No | Integer seconds | Each cloud call limit; live read/update timed separately |

## Results

- Answers are discussion output; matching get-mission proves saved plans.
- Verify periodic/event success through Tasks, execution conversations, and reports in execution.md.

## Limits and failure handling

- Working conversation controls do not prove correct plans or complete assistance. Check goals, execution, confirmation, and effects separately; state missing evidence.
- Do not save unconfirmed drafts. If saved content differs, read differences in the same scope before reverting.
- Planning and Mission execution conversations differ. Read reports using that Task's execution threadId.
- Planning goals serve the current discussion. Every Task needs self-contained goals/targets in blueprint prompts; see [Goal text](configuration.md#goal-text-and-scheduling). The shared format does not replace configuration.
- Use answers for planning discussion and API/read-back for configuration evidence. Mark missing evidence unverified.
- Confirmation applies only to current call_id cards. Do not approve cards from old history; see [control.md](../conversations/control.md).
