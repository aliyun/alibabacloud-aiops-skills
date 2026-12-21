# DataAgent chat interactions

## Handle an interaction request

Each element of `interactions` in the current script result is a pending interaction. Pick one, set `index` to its zero-based array position, and fill `result` according to its `payload.type`.

| `payload.type` | Meaning |
| --- | --- |
| `user_ack` | Confirmation of one operation |
| `ask_user_question` | One or more questions to answer |

For an unsupported interaction type, keep the complete script result, explain the limitation and stop automatic replies.

### Operation confirmation (`user_ack`)

Show the operation, prompt and `options` from `payload.userAck`, and get the user's actual choice. Set `result.decision` to the chosen option's `value` (`yes` or `no`).

For example, the DataAgent asks:

> **Update the description of Context Model `payment-prod` to "Payment service production log analysis". Continue?**
>
> - Confirm (`yes`)
> - Cancel (`no`)
>
> **User choice: Confirm**

With interaction index `0`, reply:

```json
{"index": 0, "result": {"decision": "yes"}}
```

### Question answers (`ask_user_question`)

Show the questions and field requirements in `payload.askUserQuestion.questions` and get the user's answers. Set `result.decision` to `yes` and put the answers in `result.answers`.

For example, the DataAgent asks:

> **Which time range do you want to analyze?**
>
> - Last 1 hour
> - Last 24 hours
>
> **User choice: Last 1 hour**

The question `id` is `analysis_time_range`, the field name (`schematic.fields[].name`) is `time_range` and the chosen option's `value` is `last_1h`. With interaction index `0`, reply:

```json
{
  "index": 0,
  "result": {
    "decision": "yes",
    "answers": [{"questionId": "analysis_time_range", "answer": {"time_range": "last_1h"}}]
  }
}
```

More cases:

- **Several questions in one interaction**: fill one entry per question in the same `result.answers`; each `questionId` is the question's `id` and `answer` holds that question's field values.
- **Multiple choice**: for a field named `focus` where the user picks "Error types" (`error_types`) and "Latency" (`latency`), use `{"focus":["error_types","latency"]}`.
- **Free text**: for a field named `symptom` where the user enters "5xx", use `{"symptom":"5xx"}`.
- **Decline or skip the whole form**: use `{"decision":"no"}` as `result`, without `answers`.

## Send the reply

One `respond` call returns one pending interaction. Use these inputs:

| Option | Content |
| --- | --- |
| `--context-file` | The previous complete stdout JSON, saved unchanged, with every pending interaction |
| `--interaction-result-file` | The one `index`/`result` object for this reply |

```bash
python3 scripts/data-agent/chat.py respond \
  --name "<agent-name>" --region "<chat-region>" --thread-id "<actual threadId>" \
  --context-file "<interactive.json>" \
  --interaction-result-file "<interaction-result.json>"
```

For the default DataAgent, replace `--name "<agent-name>"` with `--context-model "<model-uuid>"`, or use the same `--session-file`.

**Known limitation**: when the default DataAgent resumes a pending interaction, the service may return `ROLE_ACCESS_UNAUTHORIZED` (the current employee's role cannot obtain access credentials). The script then reports `failed` and keeps the original pending interaction. Report the error and stop; do not repeat `respond`. For write operations that need the user's confirmation, use a named DataAgent or handle it in the console.

A short result can be passed inline with `--interaction-result '<index/result JSON>'` instead of `--interaction-result-file`. To pipe the result, use `--interaction-result-file -`.

Handle the returned JSON with the [result table](entry.md#handle-the-result). To reply again, save the new complete JSON for `--context-file` and choose `index` again from the new `interactions`.
