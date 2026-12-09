# Troubleshooting

First inspect the command, status and structured error using the [status rules in SKILL.md](../SKILL.md#status-handling-and-result-presentation). `has_answer=false` alone is not a recovery trigger.

## Prerequisites

The wrapper requires Bash and Python ≥3.9 on a POSIX platform. Native Windows Aliyun CLI installation alone does not support it. A check failure can be a missing binary/plugin, credential failure, configuration error or network problem; follow its exact error rather than always reinstalling.

`check` probes CLI availability, `starops --help` and STS GetCallerIdentity. It does not prove employee/data access or server read-only permissions. See [cli-installation-guide.md](cli-installation-guide.md). Credentials stay user-managed.

## No answer or partial history

Report an empty turn and its thread ID. Use `get-data` when the user wants to review saved turns.

For partial with a new token, continue within a bounded page limit. `CursorNotAdvancing` means stop continuation; the wrapper does not return the stalled cursor as a usable token. Without a token, all available history may be read while the latest turn's completion remains unproven. Lack of a terminal event does not prove the Agent is still running.

Visible artifacts are preserved alongside message text; hidden artifacts (`vibeops_send_to_user=false`) are excluded. Final artifacts and snapshot format do not prove task completion. Present incomplete text as available progress, with its limitations.

## Interrupted stream or timeout

Report the interruption and retain the thread ID. Explicit reconnect reattaches to the live session. History is available on request. The default stream deadline is 1800 seconds; increase it only when the limit explains the interruption. The structured result may be failed with a Timeout error, or interrupted after EOF, and keeps available text.

Do not repeatedly reconnect/fetch with no new data or completion evidence. Do not use a new chat to retry the old turn. Stop is a separate cancellation action.

## HTTP 401/403

Stop the workflow and report the exact error; wait for the user. Do not make another API call or switch/configure identities. See [ram-policies.md](ram-policies.md).

## HTTP 404

Inspect the error code. SESSION_NOT_FOUND can indicate that a live session expired; get-data may still retrieve its history. Other errors can indicate an unknown employee/workspace. Do not rewrite valid configuration solely because the HTTP status is 404.

## ConfigError

Workspace/project/UID are optional local configuration. A particular employee or query may still require business context. Follow the remote error and ask for missing context instead of inventing values. UID is currently not sent to the API.

## HIL confirmation

Affirmative interact decisions require `--call-id` copied from the user-confirmed current HIL record. If missing or changed, inspect the latest operation and obtain a corresponding decision. The wrapper binds the target; it does not classify operations as read-only or verify server permissions.

Generic interact completion without a matching HIL ACK/completion returns partial and retains pending. Check same-thread history before resubmitting. Missing/prefix-only ACK IDs do not consume pending. New chat no longer removes old pending by age.

## Invalid model

Built-in short names are wrapper aliases, not a server availability list. Use a known alias or valid `provider:modelId`; unknown/invalid values fail locally. A syntactically accepted model may still fail remotely. Unset STAROPS_AGENT_MODEL to use the employee default.

## Thread IDs and state paths

Use the exact pipe THREAD value, JSON thread record ID, or user-provided existing ID. Malformed IDs fail locally; unknown valid IDs may fail remotely.

Pending/context default to the skill root's .starops directory. STAROPS_HOME changes them to its .starops subdirectory. User-Agent session IDs are generated independently in memory for each wrapper invocation: 32 random lowercase hexadecimal characters, reused for that invocation's cloud requests. SKILL_SESSION_ID and saved thread/run IDs are not used as User-Agent session IDs.
