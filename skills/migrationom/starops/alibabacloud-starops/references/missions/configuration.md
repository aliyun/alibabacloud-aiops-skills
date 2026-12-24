# Mission configuration

See [Shared parameters](../common/parameters.md) for common flags and [Scope](../common/scope.md) for account confirmation.
This page lists business parameters and specialized differences only. See the [entry-point table](../common/exit-codes.md) for exit codes.

Mission configuration uses the generic caller, returning the call's final result without ongoing tracking. See [execution.md](execution.md) for Tasks/reports and [Shared conventions](../common.md) for scope, merging, and exit codes.

## create-mission

### Scope

Create configuration with employee, goals/plan, schedule blueprints, notifications, and policies.

### Steps

1. Verify employee, goals, blueprint type, and scheduling impact. Check interval/timezone/count in [Before configuring schedules](plan.md#before-configuring-schedules).
2. Prepare plan/runtime/notification parameters. Format goals using [question-format.md](../conversations/question-format.md); see [Goal text and scheduling](#goal-text-and-scheduling) for fields. Event types require real event sources.
3. Execute below and get-mission to verify saving. Verify actual runs separately using execution.md.

#### Example

```bash
python3 scripts/starops.py missions create-mission --name <MISSION> --digital-employee-name <EMPLOYEE> --blueprint '<JSON>' --json
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Mission key |
| `--digital-employee-name` | Yes | String | Hosting employee |
| `--display-name` / `--description` | No | String | Display name and description |
| `--blueprint` | No | object | cron/event schedules; see --help |
| `--configuration` | No | object | Runtime configuration |
| `--model` | No | provider:modelId | Bundled model selection; writes configuration.modelConfig |
| `--reasoning-effort` | No | String | Requires --model; selected-model options only. Omission sends no reasoningEffort field |
| `--notification` / `--notification-policy` | No | object | Channels/policy; see [Notification differences](#notification-differences) |
| `--enabled` | No | Boolean | Top-level switch also enables/disables child blueprints |
| `--variables` | No | map | Additional variables |

### Results

- Normal return is this call's result; request_id indicates acceptance. For unknown creation, query the name first.
- Get with the same account/region/name to verify saving.
- Creation does not prove scheduled execution; Tasks and reports need further evidence. See [execution.md](execution.md).

### Limits and failure handling

- Event creation cannot set enabled=false; the server returns ParameterInvalid. Establish real workspace or project/logstore event sources and enable impact first; never test with fabricated sources. If initial disabling is required, use a blueprint type supporting it.
- calendar is reserved/unsupported; do not use it. See [Notification differences](#notification-differences) for runImmediately; false cannot guarantee no automatic execution.
- Prefer non-sensitive JSON --input-file for multiline plans; see [Shared conventions](../common.md).

## get-mission

### Scope

Read one Mission's configuration and blueprint state.

### Steps

1. Verify target, account, and region; follow the group preflight checks.
2. Query; follow nextToken with unchanged conditions when returned.
3. Inspect returned fields. On failure, check coordinates and permissions.

#### Example

```bash
python3 scripts/starops.py missions get-mission --name <MISSION> --json
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Mission Name |

### Results

- Blueprint enabled in get is actual query status, not a writable create/update field.
- Use this redacted current configuration for updates and exact missing results for deletion verification.

### Limits and failure handling

- Read-only get does not trigger or prove execution. Use list-tasks; see [execution.md](execution.md).

## list-missions

### Scope

List Missions with pagination.

### Steps

1. Verify target, account, and region; follow the group preflight checks.
2. Query; follow nextToken with unchanged conditions when returned.
3. Inspect returned fields. On failure, check coordinates and permissions.

#### Example

```bash
python3 scripts/starops.py missions list-missions --max-results 50
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--digital-employee-name` | No | String | Employee filter; Mission names are not accepted. Use get-mission for names |
| `--max-results` / `--next-token` | No | Integer / String | Pagination; continue with the same filters on nextToken |

### Results

- Read all pages for full inventory. Empty lists may reflect employee/scope differences.

### Limits and failure handling

- Get each Mission to check schedules, notifications, and plans; do not infer from lists.

## update-mission

### Scope

Update configuration/schedules through merging to preserve omitted fields.

### Steps

1. Verify Mission and original employee; explain schedule/notification/plan changes. Check [Schedule prerequisites](plan.md#before-configuring-schedules) when relevant.
2. Prepare changes, complete final arrays, and current/changes files as needed.
3. Execute below; scripts get live writable configuration and merge.
4. Get changed/preserved fields. Use the running Task's conversation for runtime control.

#### Example

```bash
python3 scripts/starops.py missions update-mission --name <MISSION> --digital-employee-name <EMPLOYEE> --current-file current.json --changes-file changes.json
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Mission Name |
| `--digital-employee-name` | Yes | String | Hosting employee remains required |
| `--display-name` / `--description` | No | String | Omission preserved through live read |
| `--blueprint` | No | object | Recursive object merging; arrays replace |
| `--configuration` | No | object | Runtime configuration |
| `--model` | No | provider:modelId | Bundled model selection; writes configuration.modelConfig |
| `--reasoning-effort` | No | String | Requires --model; selected-model options only. Omission sends no reasoningEffort field |
| `--notification` / `--notification-policy` | No | object | Channels/policy |
| `--enabled` | No | Boolean | Top-level switch also controls child blueprints |
| `--variables` | No | map | Immutable after creation; server ignores updates |

### Results

- Native updates clear omitted displayName/description. Scripts get writable configuration live and merge changes, replacing arrays and preserving omitted blueprint/configuration/notification. Ordinary, merge-file, and batch paths stop on read failure.
- Exclude read-only/nested state. Full bodies use temporary 0600 files and cleanup. No GET/UPDATE version guard; concurrent changes may be overwritten.
- Verify unknown writes before resubmitting.
- Get with matching account/region/name and compare target/preserved fields.

### Limits and failure handling

- Use the wrapper's mandatory live reads to preserve omissions; native omission can clear fields.
- Supply the original employee; rebinding is unsupported. Merge files do not replace live reads. Submit writable help fields only; scripts filter blueprint enabled and other read-only fields.
- Updates, deletion, permission, and execution-policy changes require specific confirmation; see [Shared conventions](../common.md).
- **Disabling affects future schedules only, not running Tasks.** Stop the Task's conversation; see [execution.md](execution.md).

## delete-mission

### Scope

Delete Mission configuration.

### Steps

1. List targets and affected resources; verify authorized scope.
2. Execute below; use batch for multiple objects of the same type.
3. Query exact objects as described in Results to verify deletion/unbinding.

#### Example

```bash
python3 scripts/starops.py missions delete-mission --name <MISSION>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Mission to delete |

### Results

- For unknown deletion, get-mission to verify first.
- Deletion retains prior Task records/artifacts. See [Artifacts](../resources/artifacts.md).

### Limits and failure handling

- List coordinates, schedules, and impact; obtain confirmation. Without a dedicated missing error code contract, use exact get absence per [Shared conventions](../common.md).

## Model and reasoning effort

1. Run `missions list-models --json` locally, then choose a registered `provider:modelId` and optionally a supported effort.
2. Pass --model and --reasoning-effort to create-mission or update-mission. Effort without a model, unknown models, and unsupported efforts are rejected locally before a business request.
3. The wrapper writes `configuration.modelConfig` as a JSON string containing provider/modelId and the supplied reasoningEffort. Omitted effort stays omitted; the server chooses the model default.
4. Get the same Mission and decode modelConfig to verify saved provider, modelId and effort. Check unchanged configuration, blueprints and notifications.
5. To verify execution, follow [run-mission-task](execution.md#run-mission-task), retain taskId/threadId, and read that Task's thread and history. Check the thread's missionName/blueprintId against the Mission. Mission threads may omit attributes.model: retrieve all get-thread-data pages, find the runtime artifact carrying variables, decode its JSON when needed, and inspect variables.config.model for provider/modelId/reasoningEffort. Require successful Task completion and matching report content as separate evidence. Saved modelConfig alone does not prove the run used it.

```bash
python3 scripts/starops.py missions create-mission --name <MISSION> --digital-employee-name <EMPLOYEE> --blueprint '<JSON>' --enabled false --model qwen:qwen3.8-max --reasoning-effort low --json
python3 scripts/starops.py missions get-mission --name <MISSION> --json
```

--configuration and input/merge files may supply other runtime fields alongside the shortcuts.
They must not also supply modelConfig; conflicting model sources are rejected.
The shortcut replaces the complete modelConfig string, including any previous inference parameters.
Use the complete native modelConfig instead when you need to preserve temperature, maxTokens or other model-specific settings.
Updates still use the mandatory live read and preserve other Mission fields.

Use a successful preflight, get-mission readback and the exact Task's runtime records to verify saving and execution separately. If runtime model metadata is missing, report model use as unverified.
A disabled Mission cannot be triggered manually. Confirm enabling and schedule impact using execution.md; do not enable existing schedules as part of a model change.

## Goal text and scheduling

Use [question-format.md](../conversations/question-format.md) for goal structure. This section maps text to Mission fields.

- configuration.plan stores the overall plan; nonempty length must be 256–40960 bytes. For short goals, use blueprint prompts without padding.
- blueprint.cron[].prompt/event[].prompt define each independent Task. Each run creates a new conversation, so include real targets, baselines, sources, Skill/attachment references. Do not refer only to a previous conclusion.
- See [Skill and attachment syntax](../conversations/chat.md#skill-and-attachment-syntax); no duplicate format here.
- Put rolling windows in prompts, such as past 24 hours each run. Put frequency/timezone in cronExpression/timeZone. Verify separately; schedule time is not the analysis window.

## Notification differences

For notification, credits limits, or runImmediately questions/configuration, use knowledge fetch --url <API_URL> to read relevant fields in official [UpdateMission](https://help.aliyun.com/zh/starops/developer-reference/api-starops-2026-04-28-updatemission.md) and [GetMission](https://help.aliyun.com/zh/starops/developer-reference/api-starops-2026-04-28-getmission.md), then answer with sources. User-guide overviews cannot determine effectiveness. Knowledge-only questions need no cloud check.

- notification includes email/sms/dingtalk/feishu/slack/wechat/webhook/contactGroup/call.
- contactGroup is reserved and not effective for Mission notifications; do not configure it. Existing groups do not prove delivery. call is reserved and voice notification is disabled. Choose currently supported channels and verify delivery.
- credits is reserved, stored/echoed only, and does not enforce limits. runImmediately is reserved/unsupported and cannot control immediate execution. Echoed fields do not prove functionality.
- dingtalk and related channels take CMS robot IDs. connector takes user/group targets from **existing IM connectors**; IDs are not interchangeable. No connector creation/deletion/setup entry exists here.
- Manage notification objects in [resources/notifications.md](../resources/notifications.md); this section is authoritative for its known Mission differences.
- Verify saving, contact activation, and delivery separately. Without real delivery evidence, report configuration only.
