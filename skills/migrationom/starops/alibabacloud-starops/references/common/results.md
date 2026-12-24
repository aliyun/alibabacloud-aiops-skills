# Result interpretation and verification

## Scope

Read when judging call results, saved changes, completed deletion, or environment prerequisites.

## Steps

### Query, confirm, and verify

- The calling Agent arranges workflow-level queries, confirmation, and post-write read-back on top of group documents.
  Scripts keep their documented request behavior, including required clearing-update pre-reads,
  and perform no automatic cleanup; callers arrange any additional queries, confirmation, and read-back.
  Further queries and retries depend on actual state and existing authorization.
- Deletion, unbinding, permission or execution-policy changes, MCP connection/network changes, and extension mcp configuration changes need specific confirmation listing objects, changes, and consequences.
- API success describes the current call. Machine synchronization, extension readiness, actual MCP usability, and notification delivery require further checks only when the current request needs them.
- Report the original request and subsequent verification separately. A failed verification does not mean an accepted write was never executed.
- Every business call, reads included, needs a passed preflight check and a confirmed scope first;
  a failed check or unconfirmed scope blocks later calls until the cause is repaired and check passes again,
  and a successful business read never substitutes for a failed check
  ([Preflight checks](../checks.md), [Scope](scope.md)).
- Reuse an already-confirmed scope (unchanged profile, region, authentication, CLI/plugins) across targets
  and commands without re-asking; a new scope needs a fresh check and confirmation
  ([Scope](scope.md), [Preflight checks](../checks.md)).
- A user stop or pause halts all following operations until a new explicit resume, but does not erase the
  selected account and region; on resume, reuse the unchanged scope and recheck only actual change triggers
  ([Preflight checks](../checks.md)).

### Created-resource ownership and conflicts

- Ownership protection guards against unintended overwrite/adoption, not against a user's explicit authorization:
  users may still manage existing objects they explicitly authorize. In a temporary test lifecycle constrained
  to its own newly created objects, foreign-instance objects cannot be adopted, overwritten, or cleaned.
- Before creating, read the exact target in the confirmed scope.
  When a same-name object already exists, stop and report it;
  do not overwrite, adopt, or delete it without a new explicit user instruction.
  A pre-read reduces accidents but is not an atomic create-if-absent guarantee;
  on a server conflict, re-read and report before any retry.
- Proof that this invocation created an object needs all of: pre-read absence evidence, a successful create response,
  and a same-scope read-back whose fields (and returned identifiers where the API supplies them) match.
  Pre-read absence is the exact not-found code from a get by the creation key; when the API cannot get by that key
  (e.g. Satellite creation names the object but get requires a returned ID), a complete unchanged-scope list showing
  no target is acceptable instead. A prior not-found or empty list followed by only a same-name get is not enough,
  especially under concurrent runs, and neither request_id alone nor a matching name alone proves ownership.
- After a successful create, record the exact coordinates (account, region, name, and parent objects such as
  employee or Satellite) and any identifier the API actually returns, such as thread_id;
  for keyed objects like Skills and MCP the key is the name, so never invent a Skill-ID or MCP-ID that was not returned.
  Later reads, updates, bindings, and deletes in the same workflow use these recorded values,
  never "the latest matching object" from a list,
  and never same-name objects belonging to other instances.
- Before deleting a parent object, list every object attached to or created under it,
  with coordinates and effects, and confirm the exact deletion target with the user first;
  the user's explicit authorized deletion scope covers the objects listed and confirmed.
  An unexpected affected child belonging to another instance or lying outside that authorized scope
  is a stop and fresh impact confirmation, not a permanent prohibition on ever managing that object.
  After a successful delete, verify that this exact resource is absent at the same coordinates
  (see deletion evidence below).

Report completed, incomplete, and unverified items separately.
These are placeholder examples, not actual results:

```text
Completed: <ACTION> <TARGET_TYPE> <FULL_NAME> (parent: <PARENT>; returned ID <ID> where the API returns one), request_id <ID>; read-back <FIELDS> match.
Incomplete: <ITEM> stopped because of <error.kind/condition>; no subsequent requests sent.
Unverified: no current evidence for <ACTUAL_CALL/MACHINE_SYNC/NOTIFICATION_DELIVERY>; arrange verification if needed.
```

- Name every touched object by full coordinates: target type, complete name,
  actual parent coordinates where one exists (Skills, MCP, and threads belong to an employee;
  extensions belong to a Satellite), and the identifier the create actually returned where the API returns one,
  using the API-supported key recorded above.
- State each action's status, its read-back result, and which levels below remain unverified.
- A later local-file cleanup, snapshot removal, or stop response never removes or downgrades
  earlier completed business results: keep the Completed and Unverified lines,
  and report the cleanup or stop as its own item.


## Results

### Output and exit codes

- Default pipe output: ordinary calls emit one `RESULT_JSON: {...}` line. Conversations retain `THREAD`/`RESULT_JSON`/`ANSWER_BYTES` and answer-block framing.
- With explicit `--json`, conversations emit `upload` first when attachments exist (artifact_path/etag/content_verified per file). Only after all uploads succeed do they emit `thread` (thread_id and console link), then `progress` (counts);
  `done` ends the turn. Failures or unmet conditions may emit `error`; not all events are guaranteed.
  absence of `thread` does not mean no upload was attempted;
  an upload-failure `error` may also include `uploads`.
  Human confirmation cards are separately emitted as `INTERACTIVE_EVENT` lines on stderr.
  batch, check, and resource commands emit the same result object with `--json`, not event streams.
- See [Output and exit codes](exit-codes.md) for all entry points, and [Batch operations](batch.md) for pause rules.
- Errors include `error.kind`, API name, available `request_id`, and next-step suggestions. Correct parameter errors using `--help`.

### Verification levels and deletion evidence

| Level | Evidence | Report only then |
| --- | --- | --- |
| Request acceptance | Successful response and request_id | Request accepted |
| Configuration saved | Exact get in the same account/region/coordinates matches targets and preserves other fields | Configuration saved |
| Machine synchronization | configRevision applied and syncStatus=SYNCED (Satellite extensions only) | Current configuration synchronized |
| Extension execution | Current revision applied, machine online, READY/DISABLED | Extension ready or disabled |
| Business usability | Call to an authorized real target completed and results inspected | Usable for that target |

- Report only the level actually verified. Tool discovery retrieves a catalog, not proof of execution. MCP services have no revision anchor; do not report machine synchronization for them.
- A Satellite's extensions share configRevision. SYNCED/READY alone may refer to offline machines or old configuration.
- Verify deletion with an exact get showing absence (404 with the corresponding code): DigitalEmployeeNotExist / ThreadNotExist / SkillNotExist / McpServiceNotExist / SatelliteNotExist / SatelliteExtensionNotExist.
  Empty lists, permission denial, and other 404s do not prove deletion;
  verify unbinding by checking that the target machineId is absent from the complete machine list. Incomplete pagination is insufficient.
- If read-back shows old or different values, compare fields and changes by other clients first. Retain conflict evidence when the cause is unknown; verify further before overwriting new configuration.


## Limits and failure handling

### Verification boundaries

Local validation does not prove cloud execution in the target account. Task execution/reports, notification delivery, machine installation/binding/synchronization, and real authenticated calls each need actual evidence. State unverified when those checks are incomplete; success in another workflow is insufficient.

### Handling environment and safety prerequisites

This section covers prerequisites shared across entry points only.
For `status=condition_required`, `error.kind` is `condition`. Read `condition` or `error.reason` for the cause.
See [chat.md](../conversations/chat.md) for conversation statuses, [control.md](../conversations/control.md) for human confirmation, [satellites.md](../resources/satellites.md) for installation modes and machine prerequisites, [Batch operations](batch.md) for pauses, and the [complete table](exit-codes.md) for exit codes.
Interpret ordinary results using status, error.kind, condition, and entry-point category together.

| condition or prefix | Meaning and next step |
| --- | --- |
| cli_unavailable | CLI cannot start; repair local installation |
| command_unavailable:<COMMAND> | Local plugin explicitly does not recognize the API; verify name and version |
| metadata_timeout / metadata_failed | Local help timed out or failed; inspect CLI/plugin state. No write sent |
| metadata_unavailable / metadata_truncated / parameter_flag_unavailable | Incomplete parameter definitions; repair plugin/help rather than guessing |
| sensitive_input_requires_credentials_file / secure_source_required:<FIELD> | Ordinary input contains credentials or a placeholder lacks a real source; ask the user to prepare a proper credential file |
| secure_transport_unavailable:<FIELD> | No verified secure transport for the field; pause the write |
| unsupported_override:<FLAG> / unsafe_cli_argument_value | Input overrides controlled parameters or is interpreted as a CLI option; correct it using help |
| plugin_list_unavailable | The plugin-list command failed or timed out: failed / 2. If the CLI cannot start: condition_required / 5. Repair the CLI installation and recheck; an empty successful plugin list alone is not a failure |
| plugin_version_unknown | An installed service/STS plugin reports an unreadable version, so its capability cannot be verified; failed / 2. Ask the user to repair the plugin through the user-side entry and recheck; unknown is not a pass, and an absent plugin entry alone is not a failure (built-in commands may still work) |
| api_version_unknown / api_version_unsupported | The selected/supported API version read from the service help (which the native CLI or an installed plugin may serve) is unreadable or does not match the required version; failed / 2. Ask the user to update the plugin; do not switch versions silently |
| satellited_missing / machine_environment_unavailable | Local client or platform prerequisites unmet; condition_required / 5. Fix local prerequisites |

See the [exit-code table](exit-codes.md) for check mappings. Handle other preflight errors using error.kind/message/suggestion; never infer success from unknown strings.
