# Starting conversations and reading results

See [Shared parameters](../common/parameters.md) for common flags and [Scope](../common/scope.md) for account confirmation.
This page lists business parameters and specialized differences only. See the [entry-point table](../common/exit-codes.md) for exit codes.

chat creates a thread once for new conversations, then streams the turn. create-thread/create-chat/get-thread-data expose APIs; history merges pages; upload transfers files without a thread. See [Shared conventions](../common.md) for scope/exit codes and [control.md](control.md) for confirmation/stop.

## chat

### Scope

Start or continue a turn with optional model/attachments, streaming until completion or confirmation.

### Steps

1. Verify employee/account/region/goal and exact thread for continuations. Use [Question format](question-format.md) only when unspecified; preserve clear original wording.
2. Check the exact thread before continuing. Prefer original results; use [get-thread](manage.md#get-thread)/history when cloud state is needed. partial does not prove the previous turn ended. Skip for new threads.
3. Wait for running calls using [background.md](background.md) and host rules; handle confirmation via [control.md](control.md). Continue only after previous-turn completion evidence and an inactive cloud thread.
4. Choose models with `conversations list-models --json`. Supply `--model provider:modelId` and optionally `--reasoning-effort VALUE` from that model's options; effort alone is rejected. Choose attachments using local --file or verified employee artifact paths.
5. Put Skill references in question text per [Skill and attachment syntax](#skill-and-attachment-syntax).
6. Execute below and retain THREAD/process output. Use background.md for background waiting.
7. Follow the status table for completion, pending confirmation, and interruption. Query the same thread for incomplete results.

#### Example

```bash
python3 scripts/starops.py conversations chat --employee <EMPLOYEE> --region cn-beijing --question '<QUESTION>'
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--question` | Yes | String | Nonempty turn question |
| `--thread` | No | String | Existing ID; omission creates a new thread |
| `--employee` | No | String | Omitted uses the default digital employee `apsara-ops` for new/unknown threads; pass to override. An explicit empty/invalid value is rejected. Saved threads keep their own employee and reject conflicts |
| `--profile` / `--region` | No | String | New/unknown threads use [resolution](../common/scope.md); saved threads use thread_context without defaults and reject explicit conflicts |
| `--workspace` / `--project` | No | String | Thread scope; conflicts with saved values rejected |
| `--model` | No | provider:modelId | chat only, this turn; server chooses if omitted. Validated against the [bundled registry](../common/models.md) |
| `--reasoning-effort` | No | String | Requires --model; allowed values depend on the selected model. Omission sends no reasoningEffort field |
| `--file` | No | Repeatable path | Relative to current directory |
| `--artifact-path` | No | String | Upload directory starting with upload/; requires --file |
| `--help` | No | Switch | Group help; valueless |
| `--timeout` | No | Integer seconds | Turn stream limit, default 1800 |

### Results

- New threads without attachments emit THREAD and save employee/endpoint/profile/workspace/project context before streaming. Local save failures return cloud_created=true and error.code=local_followup_incomplete with the accurate ID. Retain the cloud thread, repair local storage, and continue it rather than recreating.
- With --file, upload events come first. After all succeed, a new thread is created or the existing ID emitted. Use artifact_path from upload events. No THREAD does not prove uploads were never attempted: failure/unknown may emit only upload/error while successful cloud files exist. Preserve/verify paths per [Attachment rules](#attachment-rules), without blind retransfers or full reruns.
- Continuations reuse saved thread/employee/scope without creation. Generic create-thread saves no local context; the first chat --thread needs an account (profile). An omitted employee uses the default `apsara-ops`; a saved thread keeps its real employee. Later calls may use thread only.
- JSON event order: upload (per attachment) → thread → progress → done or error. Without attachments, new threads start with thread. Not every event is guaranteed. Save artifact_path/bytes and successful request_id/etag/content_verified from uploads; ordinary done does not repeat them. Upload error may include uploads. Progress exposes counts/text-presence/confirmation/stream-closure only, not raw text/tool parameters. It proves neither success nor query intervals. See [Statuses](#conversation-statuses-and-exit-codes).
- requested_model is input only. Verify actual provider, modelId and reasoningEffort using get-thread attributes.model (JSON string with provider/modelId, unlike request modelID). Query after each completed turn before switching models; the final query describes current model only. Use the [bundled model registry](../common/models.md) for allowed names and efforts; run `conversations list-models --json` locally before selecting a model.

### Limits and failure handling

- chat rejects unknown models and unsupported efforts before creating a thread or uploading. With a model but no effort, the request includes provider/modelID and omits reasoningEffort; the server chooses its default. Without --model, chat sends no model config and uses the saved thread or employee setting. Use [update-thread](manage.md#changing-a-saved-thread-model) to persist a model/effort across turns.
- Text, variables, and confirmation responses including modifiedData use temporary 0600 --body-file files, never process arguments. Completion, exceptions, and Ctrl+C clean them. Missing CLI returns cli_unavailable/5.
- Follow [Attachment rules](#attachment-rules). After successful upload, chat --file adds metadata/reference blocks automatically per [Syntax](#skill-and-attachment-syntax).
- get-thread active/archived differs from stream completed. Verify the previous turn using original output or full history; thread status alone cannot justify sending.
- 409 SESSION_ALREADY_RUNNING rejects the new message, not the previous execution. A race may occur after pre-send checks. Retain the thread, query state, wait for completion, and continue. Do not blindly resend, report task failure, or stop without explicit interruption authorization. New threads are appropriate only for independent tasks needing no prior context.
- History may briefly be partial after stream completion. If no error/next_token exists, retain the thread and query later. partial cannot prove turn completion or justify resending/recreating.
- Read [background.md](background.md) for background execution. Mission Task reports also use history; see [execution.md](../missions/execution.md).
- Valueless switches with =value return input exit 2. Other conversation input errors remain exit 1.

## create-thread

### Scope

Create an empty thread only. Use chat for ordinary questions.

### Steps

1. Confirm a separate empty thread is needed; otherwise use chat.
2. Prepare thread parameters; supply `--name` to choose the employee or omit it for the default `apsara-ops`. Execute below.
3. Retain threadId for create-chat/chat --thread.

#### Example

```bash
python3 scripts/starops.py conversations create-thread --name <EMPLOYEE> --title '<TITLE>'
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | No | String | Thread's employee; omitted uses the default `apsara-ops`, supply to override |
| `--title` | No | String | Thread title |
| `--attributes` | No | map | Verify actual model using get-thread attributes.model |
| `--variables` | No | object | Additional variables per --help |

### Results

- Returns threadId.
- **No local context is saved**. The first chat --thread needs an account (profile); an omitted employee uses the default `apsara-ops`.
- Verify existence with [get-thread](manage.md).

### Limits and failure handling

- Use chat directly for questions. Separate creation usually supports external continuation or title management.

## create-chat

### Scope

Native CreateChat preserves messages structure and reuses streaming/control. Use chat for natural language; use this only for custom message structure.

### Steps

1. Create a thread with [create-thread](#create-thread), retain its ID, and send to it. Omitting thread-id creates another thread and can fragment context.
2. messages is an array; text belongs in contents with type:text/value. Put Skill/attachment references in the same text per [Syntax](#skill-and-attachment-syntax).
3. Prefer non-sensitive JSON --input-file for multiline text, quotes, and arrays.
4. Execute below and retain current thread/record coordinates.

#### Example

```bash
python3 scripts/starops.py conversations create-chat --digital-employee-name <EMPLOYEE> --thread-id <THREAD_ID> --input-file <MESSAGES_JSON>
```

<MESSAGES_JSON> contains messages only using raw names. Employee/thread come from flags to avoid duplicate substitutions:

```json
{
  "messages": [
    {
      "messageId": "user-1",
      "role": "user",
      "contents": [
        {"type": "text", "value": "Find the cause of order-service 5xx increases in the past hour. Report cause, impact, and suggestions.\n\n<code vibeops_object type=\"vibeops-skill\"><skill id=\"skills.employee.<SKILL_NAME>\"/></code>"}
      ]
    }
  ]
}
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--digital-employee-name` | No | String | Target employee; omitted uses the default `apsara-ops` for a new/unknown thread, while a saved thread keeps its own employee and rejects conflicts. Supply to override |
| `--thread-id` | This workflow | String | ID from create-thread/chat; omission makes the wrapper create one before API submission |
| `--messages` | action=create | array | Text in contents[].type=text |
| `--variables` | No | map | Model config uses config JSON string with model.provider/modelID; equivalence to chat --model requires verification |
| `--action` | No | String | create (default), reconnect, stop; latter two reject messages/variables |
| `--input-file` | No | JSON file | Business parameters, useful for multiline text/arrays; see [Shared conventions](../common.md) |
| `--timeout` | No | Integer seconds | Stream wait limit, default 1800 |

### Results

- Uses conversation streaming with [chat](#chat) events/statuses; see [Statuses](#conversation-statuses-and-exit-codes).
- messages/variables use temporary 0600 bodies, never process arguments.

### Limits and failure handling

- No automatic attachment blocks. [Upload](#upload) first, then add successful artifact_path references to text per [Syntax](#skill-and-attachment-syntax).
- messages.tools cannot replace Skill text references.
- Use type:text. type:file returns 400; type:image is unrecognized. These failures do not prove all images/PDFs unusable. Other media parsing is unverified; upload target formats and check actual answers per type in the same thread.
- Running threads return 409 SESSION_ALREADY_RUNNING; handle as [chat](#chat).
- Conflicting input-file and flag values for the same parameter are rejected.

## history

### Scope

Merge paginated history for one thread and recover current pending cards.

### Steps

1. Identify exact thread. For Mission reports use this Task's execution conversation.
2. Read from page one below and continue as needed.
3. Judge completeness/errors; handle cards using control.md.

#### Example

```bash
python3 scripts/starops.py conversations history --thread <THREAD_ID> --max-results 100 --max-pages 20
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--thread` | Yes | String | Thread ID |
| `--employee` | No | String | Omitted uses the default `apsara-ops` for unsaved threads; saved threads keep their employee and reject conflicts |
| `--profile` / `--region` | No | String | Unknown threads use resolution; saved coordinates reject explicit conflicts |
| `--max-results` / `--max-pages` | No | Integer | Pagination bounds 1–100 / 1–1000 |
| `--next-token` | No | String | Continue previous page; continuation does not update local cards |
| `--timeout` | No | Integer seconds | Query limit; history pages use fixed 60-second read timeout and 70-second local limit independently |

### Results

- Uses [get-thread-data](#get-thread-data) pages. Only complete reading from page one displays/saves latest cards for interact. Incomplete, failed, or next-token-only reads do not update cards. Approve only recovered current cards/call_id.
- See [Statuses](#conversation-statuses-and-exit-codes). partial means incomplete records, not stopped/completed.
- Records may lag after stream completion; query the same thread later rather than resending.

### Limits and failure handling

- Also reads [Mission reports](../missions/execution.md).
- Restore live output with reconnect, not history; see [control.md](control.md).

## get-thread-data

### Scope

Read one page of history.

### Steps

1. Verify threadId/current page.
2. Query below; continue nextToken on the same thread.
3. Read relevant records; confirmations require current cards/call_id.

#### Example

```bash
python3 scripts/starops.py conversations get-thread-data --name <EMPLOYEE> --thread-id <THREAD_ID> --max-results 50
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | No | String | Thread's employee; omitted uses the default `apsara-ops`, supply to override |
| `--thread-id` | Yes | String | Thread ID |
| `--max-results` / `--next-token` | No | Integer / String | Page size and cursor |

### Results

- Returns one page/nextToken; no page merging or local card updates.
- Use [history](#history) for complete records/current cards; reconnect for live streams.

### Limits and failure handling

- Do not approve old cards selected from history. Bind to current call_id; see [control.md](control.md).

## upload

### Scope

Upload local files to employee artifacts without creating a thread or question.

### Steps

1. Verify employee/files/destination and authorized scope.
2. Complete upload preflight using checks.md.
3. Upload below; inspect per-file status, bytes, and path.
4. Use chat --thread/chat --file for questions; handle unknown uploads per attachment rules.

#### Example

```bash
python3 scripts/starops.py conversations upload --employee <EMPLOYEE> --file <FILE> --artifact-path upload/<DIRECTORY>/
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--employee` | No | String | Omitted uses the default digital employee `apsara-ops`, supply to override |
| `--file` | Yes | Repeatable path | Relative attachment paths |
| `--artifact-path` | No | Directory under upload/ | Requires --file |
| `--timeout` | No | Integer seconds | Per-file limit, default 120 |

### Results

- uploads[] contains status/bytes/artifact_path and successful request_id/etag/content_verified, never credentials.
- See [Statuses](#conversation-statuses-and-exit-codes): all successful → uploaded; successful items, paused later items, or content_mismatch → partial; otherwise failed/unknown of the failed item.
- Upload completion and STAROps file reading require separate evidence; inspect tool records/content.

### Limits and failure handling

- upload rejects question. Ask separately via chat --thread or use chat --file.
- Run independent check --group conversations --command upload, which checks create-artifact-upload-token; business commands do not repeat it.
- See [Attachment rules](#attachment-rules) for other file/credential requirements.

## Skill and attachment syntax

Put references/metadata in messages[].contents[] type:text value, not separate message fields. chat --file generates attachments; create-chat requires manual text. See [Question format](question-format.md) when unspecified.

### Selecting a Skill

```text
<code vibeops_object type="vibeops-skill"><skill id="skills.employee.<SKILL_NAME>"/></code>
```

Use actual employee Skill names from resources list-digital-employee-skills ([skills.md](../resources/skills.md)); never guess IDs. messages.tools is not a Skill-reference channel.

### Referencing attachments

Upload first; use successful artifact_path values. Example for an uploaded sample.txt:

```text
Uploaded 1 attachment:
- File: sample.txt; location: /home/starops/upload/2026-12-18/6f1a9c-sample.txt
<code vibeops_object type="vibeops-upload-attachments" hidden="true">
{"version":1,"attachments":[{"kind":"file","artifactPath":"upload/2026-12-18/6f1a9c-sample.txt","sandboxPath":"/home/starops/upload/2026-12-18/6f1a9c-sample.txt","name":"sample.txt","mimeType":"text/plain","size":128}]}
</code>
```

| Field | Value |
| --- | --- |
| `artifactPath` | upload artifact_path, relative to employee artifact root |
| `sandboxPath` | Remote absolute path, default /home/starops/<artifact_path>, not a local Mac path |
| `name` | Original user filename |
| `mimeType` | Inferred from extension; fallback application/octet-stream |
| `size` | bytes from upload |

- End blocks with </code> and valid JSON. Use real numeric values, not placeholders.
- Local Agents do not pre-read user attachments. Pass paths for authorized STAROps reads. Upload accessId/policy/signature and local absolute paths never enter cloud messages.
- References prove inclusion only. Check actual file paths/content and Skill loading/use records or distinctive results, not claims of use. Runtime may load Skills directly; an extra SKILL.md read is not required.
- chat --thread does not add references for previously uploaded files; include them in question. chat rejects input-file; quote multiline text directly.

## Attachment rules

Applies to chat --file and upload:

- Repeat --file with relative paths. Scripts validate all files first, then enforce credential maxSize/expire/directories, prefixing names uniquely. Regular files only; reject directories, FIFO, symbolic links, and duplicates.
- Agents pass authorized paths without pre-reading. Credential files are not attachments. Scripts alone handle accessId/policy/signature, never args/output/context. Upload scope still requires authorization.
- content_verified=true means OSS MD5 ETag matches sent content. A valid but mismatching MD5 yields unknown/content_mismatch, excludes the file, pauses later files, prevents thread creation, and makes aggregate partial. Non-MD5/missing ETag still yields uploaded without content-equality proof.
- Preserve successful files on partial failures and identify failed/unknown/paused items. No automatic retry/deletion. After chat failure, reuse successful paths in the same thread or query; do not repeat all uploads. Verify unknown exact paths, not other files.

## Conversation statuses and exit codes

status in done/RESULT_JSON:

| status | Meaning | Permitted report | Exit code |
| --- | --- | --- | --- |
| completed | Successful completion, complete read, nonempty answer | Turn produced output; still inspect against goals | 0 |
| stopped | Explicit stop completion evidence | Stopped; see control.md | 0 |
| interactive_pending | Awaiting human confirmation | Follow [control.md](control.md) | 4 |
| partial | Incomplete records/results, including stream_done alone or concurrent confirmation cleanup changes | Retain exact threadId and query, not complete | 1 |
| interrupted | Cancelled turn or interrupted stream | Not complete; query same thread if needed | 1 |
| failed | Explicit task/call failure | Follow error | 1 |
| no_answer | Ended without readable answer | Cannot report successful diagnosis | 1 |
| condition_required | Environment/safety unmet; error event includes condition | Fix prerequisites before writing | 5 |
| Upload aggregate uploaded | All uploaded; equality depends on content_verified | Uploaded, not necessarily read by STAROps | 0 |
| Upload aggregate partial | Successful items, paused later items, or mismatched content | List successes/failures | 1 |
| Upload aggregate failed / unknown | No successful/paused items | Verify unknown exact artifact paths | 1 |

Default pipe retains THREAD/STAROPS_URL/RESULT_JSON/ANSWER_BYTES and answer framing. Progress uses PROGRESS_JSON, uploads UPLOAD_JSON, cards stderr INTERACTIVE_EVENT. Ctrl+C returns 130, SIGTERM 143, ending local processes only; cloud may continue. See [control.md](control.md).
