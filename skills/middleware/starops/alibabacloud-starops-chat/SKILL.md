---
name: alibabacloud-starops-chat
description: Alibaba Cloud STAROps Agent AIOps diagnostic skill for online service troubleshooting. Use this skill whenever the user wants to diagnose, investigate, or 排查 any Alibaba Cloud service issue — service errors, error-rate spikes, latency/slow requests, timeouts, alerts and incident triage, root cause analysis (根因分析), service topology and dependency queries, APM metrics inspection, and distributed tracing (链路追踪). Trigger even when the user does not mention STAROps and just says things like "服务报错了"、"接口变慢了"、"帮我看看服务为什么超时"、"分析一下这个告警"、"排查一下线上问题". Read-only diagnosis only; do not use for creating/modifying cloud resources, raw aliyun product CLI execution, or general code writing.
---

# Alibaba Cloud STAROps Agent Chat

Use `scripts/run_starops.sh` for conversations, HIL decisions and recovery. The selected Digital Employee must have server-side permissions restricted to the requested read-only diagnosis. The wrapper does not verify that restriction and does not classify operations as read-only from their names or `readOnly` flags. Confirm the current operation with the user before any affirmative HIL response; stop if it changes resources or its scope is unclear.

`SKILL_DIR` means the directory containing this file. Use the skill path supplied by the host; host injection of this environment variable is not assumed. For direct invocation, set it to the actual installed skill directory. Always quote the script path:

```bash
# Replace with the actual directory; omit this assignment when already supplied.
SKILL_DIR="<absolute path to this skill>"
bash "$SKILL_DIR/scripts/run_starops.sh" check
```

## Prerequisites and configuration

The wrapper requires Bash and Python **≥3.9** on macOS/Linux with POSIX file/locking/process-group support, plus Aliyun CLI with the `aliyun-cli-starops` plugin. The installation guide recommends Aliyun CLI ≥3.3.3. It also documents native Windows CLI installation; that alone does not support this POSIX wrapper. No third-party Python packages are needed.

Credentials must already be configured by the user. Do not create or configure credentials, run `aliyun configure` with real values, switch profiles, or try other identities during skill execution. The wrapper delegates credential resolution to the installed Aliyun CLI; priority depends on that CLI's version/configuration. See [cli-installation-guide.md](references/cli-installation-guide.md) for user setup.

Minimal setup:

1. Use the user's already configured Aliyun identity and a Digital Employee authorized for the target service. `STAROPS_AGENT_EMPLOYEE` defaults to `apsara-ops`. When the user names an employee, pass `--employee <name>` on every wrapper call for that conversation; the flag overrides environment and config, and follow-ups must use the same employee.
2. Provide the service, time window and symptoms. Workspace/project are optional inputs, but a particular employee/query may need them. Reuse known context; ask for missing values rather than inventing them.
3. Run `check` once before a new diagnostic workflow. It checks binary availability, `starops --help` and STS `GetCallerIdentity`. It does **not** verify CLI version numbers, employee/data permissions, or server-side read-only restrictions. Classify any failure before choosing installation, credential or network guidance. Recovery/control commands do not repeat the STS probe.

## Conversation workflow

### Start and follow up

Put the available context into the question. Keep the user's service name and every provided identifier (service_id, entity_id, region, workspace, time window) verbatim in `--question`; paraphrasing must not drop them. One user request defaults to one chat: combine sub-questions into a single question instead of splitting them across several chats.

```bash
bash "$SKILL_DIR/scripts/run_starops.sh" chat --question "<service, time window, symptoms and known context>" --mode pipe
# Optional known context:
bash "$SKILL_DIR/scripts/run_starops.sh" chat --question "<question>" --employee "<named employee>" --workspace "<known workspace>" --project "<known project>" --mode pipe
```

The first `chat` creates a thread. Use its exact ID for follow-ups:

```bash
bash "$SKILL_DIR/scripts/run_starops.sh" chat --thread "<thread_id>" --question "<follow-up>" --mode pipe
```

Use IDs from the current wrapper output (`THREAD:` in pipe mode or `type=thread` / `thread_id` in JSON mode), or a real existing ID explicitly provided by the user. Never derive IDs from fixtures/placeholders. Omit `--thread` only for a new conversation. Follow-ups reuse the saved workspace and project. Conflicting explicit scope or a change of endpoint, employee or cloud site fails before sending the question.

For listings, requesting raw output or a larger page can help, but a question containing `PageSize=100` does not guarantee every result is returned. Report pagination/coverage limits instead of claiming completeness from the prompt.

### Handle HIL

Exit `4` with `interactive_pending` means wait for the user's decision. Show the current `INTERACTIVE_EVENT` operation, title/message, options and `call_id`. A new HIL call needs its own decision; a decision for an older call does not authorize a newer call.

```bash
bash "$SKILL_DIR/scripts/run_starops.sh" interact --thread "<thread_id>" --call-id "<current HIL call_id>" --decision "<user-selected option value>" --mode pipe
```

Use the declared option `value`, or its 1-based index. Affirmative decisions require `--call-id` matching the currently persisted HIL; missing or changed targets are refused before sending. Matching the ID binds the target and does not prove permissions or user consent by itself. Check the operation and obtain consent before invoking the command.

The wrapper recognizes `no`, `cancel`, `skip`, `reject`, `deny` as negative values, if declared by the event; they may be submitted without `--call-id`. Include the current ID whenever available. Use `stop` if no suitable cancellation option exists or the user wants to abandon the run.

After `interact`, classify its status again. Exit `0` alone is not evidence that the submitted HIL was acknowledged. A generic terminal result with no matching HIL evidence returns `partial` and retains the pending operation. Report that its outcome is unconfirmed. Do not blindly resubmit the decision. See [hil-protocol.md](references/hil-protocol.md).

### Recover or cancel

On interruption, report any available progress and return the thread ID. Restore an interrupted turn or a pending confirmation with `reconnect`; `get-data` only reads history and does not restore pending state. Never bypass the wrapper with raw `aliyun starops` calls. If the user asks to reattach, run:

```bash
bash "$SKILL_DIR/scripts/run_starops.sh" reconnect --thread "<thread_id>" --mode pipe
```

To review saved records on request, run:

```bash
bash "$SKILL_DIR/scripts/run_starops.sh" get-data --thread "<thread_id>" --mode pipe
```

History is read-only. Its `turns` list associates answers and status with each turn. A historical confirmation describes what was recorded at that time.

Use `stop` only when the user requests cancellation, or cancels an operation in this read-only workflow:

```bash
bash "$SKILL_DIR/scripts/run_starops.sh" stop --thread "<thread_id>" --mode pipe
```

Stopping is a separate control action, not the last step of normal recovery.

## Status handling and result presentation

Inspect the command, structured error and status **before** interpreting the answer. Apply the first relevant rule:

| Result | Action |
|--------|--------|
| HTTP 401/403 | Stop the workflow, report the exact error and wait for the user. Do not make another recovery/control API call or change credentials. |
| CursorNotAdvancing | Stop continuation and report the cursor failure; do not resend the same token. |
| Timeout / interrupted, exit 1 | Report the interruption, progress and thread ID. Increase timeout only for an understood time limit. |
| SESSION_NOT_FOUND | Report that the live session may have expired and return the thread ID. Other 404s need the exact code before checking employee/workspace. |
| interactive_pending, exit 4 | For a live action, wait for a decision about the current HIL. For history, report the recorded status. Do not treat has_answer=false as a recovery trigger. |
| Successful check | Report that the prerequisite probes passed; there is no diagnosis answer. |
| stopped, exit 0 | Report cancellation; do not fetch history merely because there is no answer. |
| Other failed result | Report the structured error and available progress. ConfigError needs missing/incorrect context; never guess it. |
| partial with a new next_token | Continue `get-data --next-token "<token>" --max-pages <limit>` within a bounded recovery attempt. |
| partial without a token | Available pages may be exhausted while completion is unproven. Report the available text and uncertainty. |
| no_answer, exit 1 | Report that this turn returned no answer and include the thread ID. |
| completed, exit 0, has_answer=true, complete=true, no error | Present the diagnosis body and preserve visible report/artifact URLs. |

Report an interruption without issuing an automatic recovery command. Do not loop indefinitely, create a new chat to retry the old turn, or present progress/placeholders as a final diagnosis. A failed recovery is useful evidence and should be reported.

## Output contract

Agent commands support `--mode pipe` and `--mode json`; `--mode cli` is for manual debugging. `check` prints a prerequisite result instead of an answer block.

Pipe stdout:

```
THREAD: <thread_id>
STAROPS_URL: <console URL>
STATUS: <non-completed status>
RESULT_JSON: {"status":"completed","has_answer":true,"complete":true,"next_token":null,"error":null}
ANSWER_BYTES: <UTF-8 byte count>
=== STAROPS ANSWER BEGIN ===
<answer, available progress, or placeholder>
=== STAROPS ANSWER END ===
```

`STATUS:` is omitted for completed results. Use `RESULT_JSON.status` as the structured status. Consume exactly `ANSWER_BYTES` bytes after the BEGIN line; END-like text inside those bytes is ordinary content. Framing describes the payload, not its success.

JSON emits a `type=thread` record with `thread_id`/`starops_url`, followed by a `type=done` record with `status`, `answers`, `has_answer`, `complete`, `next_token`, `error` and `run_id`.

For diagnostic results, `complete` requires an untruncated read and completion evidence for the latest turn. Chat and interact return at HIL suspension or `stream_done`. Reconnect reads through `stream_done` to resolve replayed confirmations and their receipts. History reading ends at cursor exhaustion or a read limit/error. History needs explicit `task_finished` or `stream_done` evidence to establish turn completion. Neither a final artifact, `lastChunk`, nor text lacking incremental metadata proves completion. HIL/stop records can also have `complete=true`; their status still controls the outcome.

Visible artifacts accompany message text; they do not implicitly replace other messages. Artifacts explicitly marked `vibeops_send_to_user=false` are excluded. stdout contains payload; stderr may carry `RUN_ID:`, `INTERACTIVE_EVENT:`, and ERROR/WARNING/INFO diagnostics. Do not treat other stderr lines as protocol violations.

Exit codes: `0` completed/control success; `1` failure, interrupted, partial or no_answer; `4` HIL pending; `130` SIGINT; `143` SIGTERM.

## Configuration and state

Nonempty environment values override `~/.starops/config.json`; the `--employee` flag overrides both for that invocation. Supported keys: `workspace`, `project`, `uid`, `employeeId`, `endpoint`, `cloud_site`, `model`. The wrapper validates employee/endpoint identifiers and `cn`/`intl` routing; it does not verify data permissions. Chat language/timezone are `zh` and `Asia/Shanghai`, with the timestamp generated in that timezone.

| Variable | Default | Purpose |
|----------|---------|---------|
| `STAROPS_AGENT_EMPLOYEE` | `apsara-ops` | Selected Digital Employee |
| `STAROPS_AGENT_WORKSPACE` / `STAROPS_AGENT_PROJECT` | empty | Known business context; also supported by chat flags |
| `STAROPS_AGENT_UID` | empty | Loaded but not forwarded to the API |
| `STAROPS_AGENT_CLOUD_SITE` | `cn` | `cn` or `intl` |
| `STAROPS_AGENT_ENDPOINT` | `starops.cn-beijing.aliyuncs.com` | API endpoint |
| `STAROPS_AGENT_MODEL` | Agent default | Built-in alias or `provider:modelId`; availability is decided remotely |
| `STAROPS_HOME` | unset | Overrides local state paths as described below |
| `STAROPS_STS_ENDPOINT` | `sts.aliyuncs.com` | Endpoint for the explicit check probe |
| `STAROPS_DUMP_RAW` | unset | Explicit raw-capture directory; events may contain business data |

For a model override, set `STAROPS_AGENT_MODEL` to an alias such as `qwen3.8-max` or a `provider:modelId`. Unknown aliases list the wrapper's built-in map, not all models available from the service. Unset the variable to use the employee default.

Pending/context files default to `<skill-root>/.starops/`; with `STAROPS_HOME`, they use `<STAROPS_HOME>/.starops/`.

### Versioned User-Agent

[references/manifest.json](references/manifest.json) declares the Skill version. Each wrapper invocation reads its `version` field and independently generates a fresh random session ID using `secrets.token_hex(16)`. Every cloud request within that invocation, including the STS check and all STAROps calls/history pages, uses the same User-Agent:

```text
--user-agent "AlibabaCloud-Agent-Skills/alibabacloud-starops-chat/{session-id} skill-version/{version}"
```

`{session-id}` is exactly 32 lowercase hexadecimal characters generated for this Skill invocation. It stays in memory and is regenerated on the next invocation, including follow-ups and recovery; it is independent of thread IDs, remote run IDs and other skills. The wrapper does not reuse a shared `SKILL_SESSION_ID` or persist session ID files. `{version}` is the manifest's top-level `version` string, currently `v2.0.0`. Missing, invalid or empty manifest versions stop execution before any CLI or cloud call; no fallback version is invented. Update the manifest when releasing a new Skill version. Do not override this User-Agent with deprecated CLI mechanisms.

Pending state is private and written atomically. It clears only with matching full HIL-ID acknowledgement/completion evidence or a successful stop; partial reads retain it. A transport failure alone is not consumption evidence. New chat does not age-delete other threads' pending files. Thread routing and workspace/project are stored separately for recovery.

## References

- [cli-installation-guide.md](references/cli-installation-guide.md) — user setup; credentials stay user-managed
- [ram-policies.md](references/ram-policies.md) — API permissions
- [cli-reference.md](references/cli-reference.md) — flags and runtime details
- [hil-protocol.md](references/hil-protocol.md) — HIL routing and decisions
- [troubleshooting.md](references/troubleshooting.md) — recovery and errors
