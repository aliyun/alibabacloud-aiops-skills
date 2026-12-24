# Model selection

## Scope

Use the bundled registry in [models.json](../definitions/models.json) to choose a STAROps model and reasoning effort.
Reasoning effort controls how much computation the model spends before answering.
The registry is the user-approved list copied from the samples project; it is the local source of allowed model names and effort values.

## Steps

1. Run either local command below. No Aliyun CLI, credentials, account, region or preflight check is needed.
2. Select the exact `provider:modelId` and inspect that model's `reasoningEffort.default/options`. Group pages explain how to supply these fields.
3. Follow [conversation instructions](../conversations/chat.md) or [Mission configuration](../missions/configuration.md).
4. Read saved and executed configuration separately. A request value is not proof of the model used.

```bash
python3 scripts/starops.py conversations list-models --json
python3 scripts/starops.py missions list-models --json
```

## Results

Each entry contains `model` in `provider:modelId` form, display names, and `reasoningEffort.default/options`.
chat, create-mission and update-mission reject unknown --model names and unsupported --reasoning-effort values locally with available choices. Effort requires --model.
For native model configuration, use structured API parameters as documented by each group.
When constructing a model configuration without an effort override, omit `reasoningEffort` so the server chooses its default.

For conversations, a turn's `variables.config.model` takes precedence over thread `attributes.model`, then the employee default.
A turn override and a persistent thread update are separate operations.
Read `get-thread` after each completed turn to verify the current `attributes.model`; the last read cannot verify earlier turns.
Mission configuration must be read back, then checked against the exact Task's runtime records. Mission threads can omit attributes.model; follow [Mission model verification](../missions/configuration.md#model-and-reasoning-effort) to inspect the runtime artifact's variables.config.model and require Task completion/report evidence.
When effort is omitted, get-thread can return provider/modelId without reasoningEffort. This verifies omission and model selection, but does not expose the server's resolved default effort. The registry default alone does not prove the effort used by that turn.

## Limits and handling

The local list does not query account permissions, quotas or service health. Report an actual service rejection using its returned error.
Conversation requests use `modelID`; Mission `configuration.modelConfig` uses `modelId`.
Both are JSON string fields at their respective API boundaries. Use the group page to construct them.
The native structured API commands retain their parameter contracts; the registry validates model-selection shortcuts.
