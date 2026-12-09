# HIL / Interactive Protocol

A pending `user_ack` returns exit `4` and `STATUS: interactive_pending`. stderr includes:

```
INTERACTIVE_EVENT: {"call_id":"call_xxx:hil:<route>","type":"user_ack","source":{...},"data":{...},"options":[{"label":"Confirm","value":"yes"},...],"title":"...","message":"..."}
```

Show the user the current operation, title/message, options and full `call_id` before submitting a decision. Affirmative decisions remain supported, but require explicit consent for this operation and an employee whose server permissions restrict the requested diagnosis to read-only access. The wrapper does not verify that permission restriction or infer it from operation names/`readOnly` metadata.

```bash
bash "$SKILL_DIR/scripts/run_starops.sh" interact --thread "<thread_id>" --call-id "<current HIL call_id>" --decision "<user-selected option value>" --mode pipe
```

## Decision and target rules

- `decision` must be a declared nonempty option `value`; display labels are not substitutes. A 1-based index is accepted after exact value matching. Malformed options or routing IDs are refused.
- Affirmative decisions require `--call-id` matching the persisted pending record. This protects against an older decision being submitted to a newer pending operation. It binds the target; it does not itself establish consent or permissions.
- Declared negative values `no`, `cancel`, `skip`, `reject`, `deny` may omit `--call-id`; supply the ID when available. Other values require it.
- A new HIL call requires its own user decision. Do not repeat a fixed `yes` while exit stays 4, or resubmit a decision after a timeout without checking whether the service consumed it.
- Do not send `chat --question` to answer HIL. That starts a new turn and leaves the original suspension unresolved.
- If the user wants to abandon the run, use `stop --thread "<thread_id>"`. A successful stop clears local pending state for the stopped run. The local client orders new requests on that thread after the stop reply and discards confirmation cards arriving late from the stopped run. After 401/403, stop the workflow without another API request and report the error.

## Incoming acknowledgement and state

Incoming `interactive_response.payload.callId` identifies the acknowledged HIL. The response message's own `callId` can be a different UUID; use it only as a fallback when the payload target is absent. Pending records use the message-level full `:hil:` routing ID.

A pending call is consumed only by an acknowledgement or completion targeting its **exact full ID**, or a successful stop. Missing IDs and common ID prefixes do not establish a match. Generic `stream_done`/`task_finished` events do not consume an unrelated HIL.

The parser processes the complete received envelope before deciding to suspend or stop reading. It preserves the latest unresolved HIL. Delayed acknowledgement of an earlier call cannot clear a later call. Chat and interact return on suspension or stream completion. Reconnect reads through stream completion to match replayed requests with later receipts. History is processed across the fetched pages.

If interact ends with a generic successful terminal result and no evidence targeting the submitted HIL, the wrapper returns `partial`, keeps available text and retains pending state. Inspect same-thread history before proceeding. Acceptance evidence is distinct from diagnosis success: an accepted decision can still be followed by a failed task.

Both partial and complete history reads leave local confirmation state unchanged. A transport error alone does not clear pending; matching consumption evidence from a complete read can still establish that a decision was accepted. No file-age-based cleanup runs when creating a new chat.

## Private storage and payload

Pending files default to `<skill-root>/.starops/pending_<thread_id>`; `STAROPS_HOME` changes the directory to `<STAROPS_HOME>/.starops`. Writes are atomic, files use mode 600 and directories mode 700. Directory/file symlinks are refused; operations use pinned directory descriptors.

| Record field | Meaning |
|--------------|---------|
| `call_id` | Full message-level HIL routing ID |
| `type` | `user_ack` |
| `source` | Object echoed unchanged to the service |
| `data` | Object echoed as `modifiedData`; defaults to empty |
| `options` | Declared option values |
| `title` / `message` | Display context |

The outgoing `userInteractive` JSON carries `callId`, `source`, `decision`, `modifiedData`. Interact variables also contain `cloud_site`, endpoint-derived `region`, and saved workspace/project; they omit chat language/timezone/timestamp fields.

Use `run_starops.sh interact` to submit a decision for the current confirmation. Reviewing history leaves the local pending record untouched.
