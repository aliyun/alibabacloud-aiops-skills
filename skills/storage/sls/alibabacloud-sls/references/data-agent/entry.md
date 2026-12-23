# DataAgent chat

Delegate a task to an SLS DataAgent, or explicitly ask the default DataAgent about a business domain, and continue the conversation in the same thread.

## When to use

- The user explicitly asks a specific DataAgent to analyze data, answer questions or manage models, or to continue an existing Chat thread.
- The user explicitly asks to use or chat with an SLS DataAgent (including the default DataAgent `system-default`) for a business domain or [Context Model](../semantic-model/context-model.md), without naming a specific DataAgent.
- Do not use it when the user provides a business domain, Context Model, or Source Model for log analysis, data queries, or definition lookup without explicitly requesting a DataAgent—default to [Semantic model](../semantic-model/entry.md) instead. Also do not use it when the task is a direct query, index, alert, dashboard or other resource operation that the matching capability can do itself.

All operations go through `scripts/data-agent/chat.py`, which wraps `aliyun sls create-thread` and `create-chat`. Follow the shared [CLI installation guide](../cli-installation-guide.md), [profile configuration](../profile-configuration.md) and [region/endpoint guidance](../regions.md), and set the [shared session and User-Agent](../../SKILL.md#observability) first.

## Connection options

These options apply to the script and to the `aliyun sls` commands below.

| Option | Rule |
| --- | --- |
| `--region` | Chat service region; currently `cn-beijing` and `ap-southeast-1`. Do not derive it from a log resource's region; clarify when unknown. For the default DataAgent, use the Context Model's own region. |
| `--profile` | Pass only when the user selects a profile; it overrides the CLI default. |
| `--endpoint` | Pass only to override the CLI default; never use a model endpoint here. |
| `--context-model` | Context Model UUID for the default DataAgent, see below. |

## 1. Choose the DataAgent

| User situation | Use |
| --- | --- |
| A DataAgent is specified (resource `name`, display name or description hint) | Named DataAgent: `--name "<agent-name>"` |
| The user explicitly asks a DataAgent (or `system-default`) to analyze or answer questions about a business domain or Context Model without naming a specific DataAgent | Default DataAgent: `--context-model "<model-uuid>"` |
| DataAgent chat is explicitly requested, but neither a DataAgent nor a Context Model is specified | Ask which DataAgent to use, or which Context Model to ask the default DataAgent about |

### Named DataAgent

Prefer a resource `name` the user or context has confirmed. Otherwise list candidates and let the user choose:

```bash
aliyun sls list-data-agents --region "<chat-region>" --max-results 100
```

Show `name`, `displayName`, `description` and `contextModels`; use the confirmed `name` afterwards. Add `--keyword "<keyword>"` to narrow the list, or `--next-token "<actual nextToken>"` to read the next page.

### Default DataAgent

The default DataAgent (`system-default`) needs no creation and is not returned by `list-data-agents`. It answers through a Context Model supplied with `--context-model`:

- `--context-model` implies `--name system-default`; combining it with another `--name` is rejected.
- With only `--name system-default` and no `--context-model`, the thread is unbound: the DataAgent lists the models it can see and asks the user to choose. Bind afterwards by adding `--context-model "<model-uuid>"` to a later `send`; the session file records the binding.
- A new thread is created with the `contextModel` attribute, and every `send` and `respond` carries the `userRule` variable. The script maintains `userRule`; do not put it in `--variables`.
- If only a model name or display name is known, list the models, get the UUID and let the user confirm:

```bash
aliyun sls context-model list --region "<model-region>" --format json
```

- Once a thread is bound, continue it with the same `--context-model` or session file. The script rejects switching models; start a new thread to change models.
- Pending interactions of the default DataAgent may currently fail to resume; see the [known limitation](interactions.md#send-the-reply).

## 2. Chat

Send a message with a named DataAgent:

```bash
python3 scripts/data-agent/chat.py send \
  --name "<agent-name>" --region "<chat-region>" --message "<request and known constraints>"
```

Send a message with the default DataAgent:

```bash
python3 scripts/data-agent/chat.py send \
  --context-model "<model-uuid>" --region "<chat-region>" --message "<request and known constraints>"
```

- **New conversation**: omit `--thread-id`; the script creates the thread.
- **Continue**: pass the `threadId` returned by the script with `--thread-id`, keep the same DataAgent and connection options, and send one request at a time.
- For a long or multi-line message use `--message-file "<message.txt>"` (UTF-8; `-` reads stdin) instead of `--message`. The encoded request is passed as a command-line argument, so a single argument above about 100 KB is rejected locally (`INPUT_TOO_LARGE`) before any thread is created; shorten or split the content.
- To set language and time zone, add `--variables '{"language":"zh","timeZone":"Asia/Shanghai"}'`. Variables apply to that one `send`; pass them on every turn that needs them.

### Handle the result

Read the complete JSON on `stdout` and act on `status`:

| Status | Next step |
| --- | --- |
| `completed` | Deliver the answer and artifacts, and state any downstream failure or limitation. To continue, send a new message in the same thread. |
| `interactive` | Collect the real user's answer as described in [interactions](interactions.md) and call `respond`. |
| `failed` | Explain the failure. Before acting further, confirm how the user's request was processed. |
| `unknown` | Verify how the request was processed; do not resend the message or interaction result automatically. |

When the result cannot be parsed, `status` is unknown or unrecognized, or you need to verify a request, fetch missing output or cancel generation, read [recovery and stop](recovery-and-stop.md). If the information needed to continue is missing, stop and explain what is missing.

## Options

These apply to `send`, `respond` and `reconnect`.

### Reuse location information

Add `--session-file "<session.json>"` to record the target and thread so later calls can omit `--name`, `--context-model`, `--region` and `--thread-id`.

**First call**: provide the target and a session path that does not exist yet; the script creates the file.

```bash
python3 scripts/data-agent/chat.py send \
  --context-model "<model-uuid>" --region "<chat-region>" \
  --session-file "<session.json>" --message "<request and known constraints>"
```

**Later calls**: pass the same session file. Any location option you repeat must equal the recorded value, otherwise the script rejects the call.

```bash
python3 scripts/data-agent/chat.py send \
  --session-file "<session.json>" --message "<follow-up>"
```

### Progress output

Progress is on by default and writes stages and waiting time to `stderr`; use `--no-progress` to turn it off. `stderr` also carries necessary diagnostics; base business decisions on the `stdout` JSON.

Requirements: Python 3.6+ on a POSIX platform (Linux or macOS; native Windows returns `UNSUPPORTED_PLATFORM`), Aliyun CLI and SLS plugin as listed in [Requirements](../../SKILL.md#requirements). Permissions: [DataAgent RAM permissions](ram-policies.md).
