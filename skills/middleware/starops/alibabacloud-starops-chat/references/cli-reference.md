# CLI Reference — run_starops.sh

Detailed invocation options for the shell wrapper script of this Skill. All STAROps OpenAPI calls are delegated to the `aliyun starops` CLI plugin.

## Architecture

```
Skill → run_starops.sh → starops_cli.py (orchestration)
                         ├─ cli_transport.py (owned process groups and bounded I/O)
                         ├─ protocol.py (request payloads, live turns, history)
                         └─ thread_store.py (thread context and pending confirmations)
```

## `scripts/run_starops.sh`

```bash
bash scripts/run_starops.sh <command> [options]
```

### Commands

Every command except `check` accepts `--employee <name>`: it selects the Digital Employee for that invocation, overrides `STAROPS_AGENT_EMPLOYEE` and `~/.starops/config.json`, and must match the thread's saved employee on follow-ups and control commands.

#### `chat` — Send a question

```bash
bash scripts/run_starops.sh chat --question "<text>" [--thread <id>] [--employee <name>] [--mode pipe] \
      [--project <name>] [--timeout <seconds>]
```

| Flag | Description |
|------|-------------|
| `--question <text>` | **Required.** Natural-language question. |
| `--thread <id>` | Existing thread ID for follow-up. Omit to create a new thread. |
| `--employee <name>` | Digital Employee override; see the note above. |
| `--mode <cli\|json\|pipe>` | Output mode (default `pipe`). Agent invocations may use `pipe` or `json`. |
| `--workspace <name>` | Saved workspace for this thread, reused on follow-ups. |
| `--project <name>` | Saved project for this thread, reused on follow-ups. |
| `--timeout <seconds>` | Positive integer stream deadline and CLI read timeout (default `1800`, maximum `2147483647`); does not include prerequisite checks. |

#### `interact` — Answer a pending HIL event

```bash
bash scripts/run_starops.sh interact --thread "<id>" --call-id "<current HIL call_id>" --decision "<value>" --mode pipe
```

| Flag | Description |
|------|-------------|
| `--thread <id>` | **Required.** Thread with a pending event. |
| `--decision <value>` | Decision value (verbatim option or 1-based index). |
| `--call-id <id>` | Required for affirmative decisions; must match the current pending HIL ID confirmed by the user. Negative declared options may omit it. |
| `--employee <name>` | Digital Employee override; must match the thread's saved employee. |
| `--mode <cli\|json\|pipe>` | Output mode (default `pipe`). |
| `--timeout <seconds>` | Timeout (default `1800`). |

The event is auto-loaded from the private pending store; no manual JSON passing is required. The ID binds the user's decision to the current operation. Operation names/readOnly flags do not establish permissions; server-side employee restrictions and user confirmation are required. A generic terminal interact result without matching consumption evidence returns partial and retains pending. See [hil-protocol.md](hil-protocol.md).

#### `stop` — Stop an in-flight run

```bash
bash scripts/run_starops.sh stop --thread <id> --mode pipe
```

#### `reconnect` — Re-attach to an interrupted stream

```bash
bash scripts/run_starops.sh reconnect --thread <id> --mode pipe [--timeout <seconds>]
```

Re-attaches while the thread is **still running or just finished** and the server still caches live session data. The server can replay an earlier confirmation request before its receipt. The client reads through `stream_done` and returns exit `4` only for a confirmation still pending at that point. An interrupted replay leaves the saved confirmation in place. An empty terminal response returns `no_answer` for this turn.

#### `get-data` — Review saved thread history

```bash
bash scripts/run_starops.sh get-data --thread <id> --mode pipe [--max-results <n>]
```

Explicit read-only query. The `turns` field groups answers and status by turn. For multiple turns, the top-level run ID is empty and the status refers to the last turn. The wrapper fetches cached JSON pages with `--next-token`; `--max-results` accepts 1–100 (default 100). It fetches at most 20 pages by default; `--max-pages` accepts 1–1000. Truncation returns `STATUS: partial`, exit 1, `complete=false`, and a continuation token. Repeated tokens return failed with `CursorNotAdvancing` and no continuation token. Continue only with a new token after truncation; stop retrying a stalled cursor. CLI or page-parse failures retain available text with STATUS failed and exit 1; complete pending HIL returns exit 4.

### Result contract

Live streams and history share message-text reduction: append-marked fragments accumulate, message snapshots replace earlier drafts of the same message, and timestamped event replay is deduplicated independently of local batch metadata. History combines append-marked text fragments for each message. Artifacts marked `metadata.vibeops_send_to_user=false` are internal and neither appear in the answer nor replace user-visible text, even if marked final. Visible artifacts accompany message text without implicitly replacing it, even when marked `metadata.is_final=true`. An artifact cannot delete other messages in the same trace/request.

An exhausted history cursor proves that available pages were read, not that the Agent finished its latest turn. History requires explicit `task_finished` or `stream_done` evidence for its latest turn; otherwise it returns `partial`, exit 1, `complete=false`. A visible final artifact, `lastChunk=true`, or a full-message snapshot without incremental metadata does not establish task completion. Available snapshot text remains reportable as progress. Live EOF or timeout before stream completion also sets `complete=false` while retaining available text.

JSON done records and pipe RESULT_JSON include status, has_answer, complete, next_token and structured error. Pipe ANSWER_BYTES gives the exact UTF-8 payload length after the BEGIN line; END-like text inside the answer is ordinary content. Emitters resolve CLI failure before writing the final done record. `no_answer` means transport completed without a recoverable answer and returns exit 1.

### Exit Codes

| Code | Meaning |
|------|---------|
| `0` | Success |
| `1` | Error (config, HTTP, parse), partial history, or no answer; also `STATUS: interrupted` — stream cut before completion (return the thread ID) |
| `4` | HIL interaction pending |
| `130` | Interrupted (SIGINT); local streaming resources are cleaned |
| `143` | Terminated (SIGTERM); local streaming resources are cleaned |

### `userInteractive` payload shapes

| Event type | Payload |
|------------|---------|
| `user_ack` | `{"callId","source","decision","modifiedData"}` |

`callId` must be the message-level `messages[].callId` (shaped `call_xxx:hil:<ip>:<port>`). A missing HIL routing suffix is invalid; the source.callId is not a substitute for the message-level HIL ID.


## Credential Sources

The wrapper delegates credential resolution to the installed Aliyun CLI and does not implement a priority chain. Its active profile, credential mode, environment and CLI version determine the source. Credentials must already be configured by the user. Do not switch identities or configure credentials during skill execution; on 401/403 stop and report the exact error.

## Environment Variables

| Environment Variable | Required | Default | Delivered To Plugin As |
|----------------------|:---:|---------|------------------------|
| `STAROPS_AGENT_EMPLOYEE` | No | `apsara-ops` | `--digital-employee-name` (overridden by the `--employee` flag) |
| `STAROPS_AGENT_WORKSPACE` | No | — | `--variables workspace=...` (optional; context requirements depend on the employee/query) |
| `STAROPS_AGENT_UID` | No | — | Not currently forwarded to the API |
| `STAROPS_AGENT_PROJECT` | No | — | `--variables project=...` (optional; context requirements depend on the employee/query) |
| `STAROPS_AGENT_ENDPOINT` | No | `starops.cn-beijing.aliyuncs.com` | `--endpoint` |
| `STAROPS_AGENT_CLOUD_SITE` | No | `cn` | Used in chat and interact variables (`cloud_site` field) |
| `STAROPS_AGENT_MODEL` | No | — | Model override for chat requests. Short name (e.g. `qwen3.8-max`, `deepseek-pro`) or `provider:modelId` (e.g. `qwen:qwen3.8-max`). Applied to `variables.config`. Unsupported short names list all available aliases. |
| `STAROPS_HOME` | No | unset | Pending/context: its .starops subdirectory |
| `STAROPS_DUMP_RAW` | No | — | Directory to dump raw CLI output |

Each chat request, including a follow-up on an existing thread, reads the current model setting. Model selection can also be set via the `model` key in `~/.starops/config.json`; the environment variable takes precedence when both are present.

Raw dumps use unique 0600 files in a private directory. Without STAROPS_HOME, pending/context use the skill root's .starops directory. With STAROPS_HOME, pending/context use its .starops subdirectory. Each wrapper invocation generates a fresh 32-character lowercase hexadecimal User-Agent session ID in memory and reuses it for that invocation's cloud requests; no shared or persisted session ID is reused. Only the explicit check command probes STS; STAROPS_STS_ENDPOINT optionally selects the probe endpoint. Starting a new chat does not remove pending from other threads by age.
