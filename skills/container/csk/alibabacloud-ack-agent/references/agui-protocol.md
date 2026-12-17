# AG-UI Protocol and `aliyun cs invoke-agent` Reference

## Command Parameters

`aliyun cs invoke-agent` calls `CS/2015-12-15/InvokeAgent` using the AG-UI protocol and writes line-delimited JSON (JSONL) events to `stdout`.

| Flag | Type | Requirement and Notes |
|---|---|---|
| `--profile` | string | Optional. Target Alibaba Cloud CLI profile name. Uses active default profile if omitted. |
| `--region` | string | Region ID (for example, `cn-hangzhou`, `cn-beijing`, `ap-southeast-1`). |
| `--endpoint` | string | Official Alibaba Cloud CS endpoint host only (`cs[.<region>].aliyuncs.com` or `cs-vpc[.<region>].aliyuncs.com`; default `cs.aliyuncs.com`). Non-official hosts are rejected. |
| `--thread-id` | string | Required string. Use a 32-character lowercase hexadecimal ID (`[0-9a-f]{32}`) to create or continue a session, or `""` to let the server generate one. Must reuse the existing ID during `--resume`. |
| `--run-id` | string | Required string. Generate a unique ID for each turn or resume request (or pass `""` to let the server generate one). |
| `--messages` | JSON list | AG-UI message array, e.g. `[{"id":"<run-id>","role":"user","content":"<prompt>"}]`. Pass `'[]'` when resuming an interrupt. |
| `--resume` | JSON list | Interrupt resolution batch for human-reviewed continuation: `[{"interruptId":"<id>","status":"resolved","payload":{"decision":"yes"}}]`. |
| `--forwarded-props` | object | Optional ACK extensions: `language`, `enableThinking`, `source`. |

Always pass the versioned User-Agent matching the skill version:

```bash
ALIBABA_CLOUD_USER_AGENT="AlibabaCloud-Agent-Skills/alibabacloud-ack-agent/0.1.0" aliyun cs invoke-agent ...
```

## AG-UI Event Stream Interpretation

Each JSONL line wraps the event payload under `.data`. Never determine success from the process exit code alone; always inspect the stream events:

| Event / Condition | Meaning | Required Handling |
|---|---|---|
| `TEXT_MESSAGE_CONTENT` | Incremental assistant response chunk (`.data.delta`). | Concatenate `.data.delta` in stream order to form the answer text. |
| `TOOL_CALL_START` | Server-side agent initiated a real tool call (`.data.toolCallName`, `.data.toolCallId`). | Record as verified server-side tool execution evidence. |
| `TOOL_CALL_ARGS` | Streamed JSON arguments for a `toolCallId` (`.data.delta`). | Concatenate deltas per `toolCallId` and present exact arguments during human approval review. |
| `TOOL_CALL_RESULT` | Server-side tool execution output. | Distinguishes live cluster inspection from pure Q&A advice. |
| `STATE_SNAPSHOT` | Runtime session metadata snapshot. | Useful when diagnosing whether tool mode was active. |
| `RUN_FINISHED` + `outcome.type == "success"` | Turn completed cleanly. | Confirm no `RUN_ERROR` occurred before marking the run successful. |
| `RUN_FINISHED` + `outcome.type == "interrupt"` | Server paused awaiting human approval or clarification (`.data.outcome.interrupts[]`). | Inspect every interrupt item and its matching `TOOL_CALL_ARGS`, ask the user, and resume in one complete batch. |
| `RUN_ERROR` | Turn failed on the server. | Stop, report error code/message and request ID, and avoid silent retries on non-idempotent turns. |
| Missing `RUN_FINISHED` | Truncated or interrupted stream. | Treat as `unfinished` failure even if process exit code was `0`. |

## Interrupt and Resume Contract

When `RUN_FINISHED` returns `outcome.type == "interrupt"`, `.data.outcome.interrupts` lists pending items containing `id`, `reason` (`tool_call_approve` or `ask_human`), `message`, and `toolCallId`:

1. Match each `toolCallId` to its `TOOL_CALL_START` name and accumulated `TOOL_CALL_ARGS` payload from the saved JSONL log.
2. Present the exact tool name and arguments to the user. Require explicit user confirmation before approving any mutating or sensitive operation.
3. Submit decisions for **every** interrupt in the batch using the **same `--thread-id`**, a **new `--run-id`**, `--messages '[]'`, and `--resume`:
   - Tool approval payload: `{"interruptId":"<id>","status":"resolved","payload":{"decision":"yes"}}` (or `"no"`).
   - Human clarification payload (`ask_human`): `{"interruptId":"<id>","status":"resolved","payload":{"answer":"<user response>"}}`.
4. Log each decision (`timestamp`, `thread_id`, `run_id`, `idempotency_key`, `interrupt_id`, `tool_name`, `tool_args`, `decision`) to the approval audit ledger (defaulting to `<log-file>.approvals.jsonl` if `--audit-file` is omitted). `scripts/ack_agent.py resume` checks the ledger before submission and blocks duplicate `interruptId` retries to prevent re-submitting non-idempotent approvals.

## Troubleshooting

| Symptom | Likely Cause | Next Action |
|---|---|---|
| `invoke-agent` command not found | Alibaba Cloud CLI `< 3.3.3` or `aliyun-cli-cs` plugin missing. | Run `aliyun version`, upgrade CLI (`>= 3.5.4` recommended), then install with `aliyun plugin install --names aliyun-cli-cs`. |
| Authentication or signature failure | Invalid/expired CLI profile or conflicting profile configuration. | Run `aliyun configure list` to verify profile status; reconfigure via `aliyun configure --profile <name>`. |
| Permission denied (`Forbidden`) | Missing `cs:InvokeAgent` RAM action or cluster RBAC binding. | Verify that the calling identity holds `cs:InvokeAgent` and the required cluster RBAC binding; do not switch to a higher-privilege profile automatically. |
| Answer returned without cluster data | Session ran in Q&A mode or server lacked tool authorization. | Check `TOOL_CALL_START` events via `scripts/ack_agent.py parse`; clearly state the response is advisory or attach sanitized local evidence. |
| Cluster ID masked or empty in model JSON | Server may redact resource identifiers in natural-language output. | Use `scripts/ack_agent.py diagnose` or `report`, which deterministically populates envelope fields (`cluster_id`, `region`, `namespace`, `resource.name`) client-side. |
| Resume fails after `interrupt` | Mismatched `thread-id`, reused `run-id`, or incomplete interrupt batch. | Reuse the exact `threadId` from `RUN_FINISHED`, generate a new `run-id`, and include every pending `interruptId` in `--resume`. |
| Stream ends without `RUN_FINISHED` | Network reset or timeout before stream completion. | Treat as failed (`unfinished`), check connectivity/timeout (`--timeout`), and re-run idempotent read-only queries. |
