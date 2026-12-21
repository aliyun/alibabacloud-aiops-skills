# DataAgent chat recovery and stop

## Verify a request

When a call's outcome is unknown, reading was interrupted, or output must be fetched again, read the thread history:

```bash
aliyun sls get-thread-data --name "<agent-name>" --thread-id "<actual threadId>" \
  --region "<chat-region>" --max-results 100
```

For the default DataAgent, use `--name system-default`.

- **Locate the request**: match the existing user `messageId`, the related `requestId`/`traceId` and the call correlation. The top-level `requestId` of this response belongs to the history query itself.
- **Page through history**: when `nextToken` is returned and the request is still not found, add `--next-token "<actual nextToken>"`.

Choose the next step from the execution record and pending interactions of that request; the latest record or existing text alone does not show that it finished:

| Finding | Next step |
| --- | --- |
| The request finished with no pending interaction | Use the verified result or error; call `send` to continue |
| A pending interaction exists | With the current complete script result, reply as described in [interactions](interactions.md); otherwise stop automatic actions |
| The request is still running and output is still needed | Call `reconnect` |
| The request cannot be located, or its state or interaction completeness cannot be confirmed | Explain the gap and stop automatic actions; do not resend the message or interaction result, and do not poll continuously |

## Receive output again

When the CLI confirms the request is still running and its output is still needed, call `reconnect`:

```bash
python3 scripts/data-agent/chat.py reconnect \
  --name "<agent-name>" --region "<chat-region>" --thread-id "<actual threadId>"
```

For the default DataAgent, use `--context-model "<model-uuid>"` or the session file instead of `--name`.

When pending interactions are known, you must add `--context-file "<known-context.json>"` with the previous complete script result that contains every pending item. If it is unavailable, stop automatic actions. A previous complete result without pending interactions can also be passed as `--context-file` to carry its `messageId`.

Handle the returned JSON with the [result table](entry.md#handle-the-result). If it is still `unknown`, stop this automatic attempt and explain what cannot be confirmed.

## Stop generation

When the user asks to cancel the current request, send a `stop` request to that thread (for the default DataAgent, use `--name system-default`):

```bash
aliyun sls create-chat --name "<agent-name>" --thread-id "<actual threadId>" \
  --region "<chat-region>" --action stop
```

`task_finished.success=true` in the stop response means the stop request was handled. Report an error if the call fails; without a clear acknowledgement, say the stop result is unconfirmed.
