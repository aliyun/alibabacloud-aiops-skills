# Batch operations

## Scope

Read when one command handles multiple objects. Fix the workflow account and region using [Scope](scope.md) first.

## Steps

```bash
python3 scripts/starops.py batch --file <BATCH_FILE>
python3 scripts/starops.py batch --file <BATCH_FILE> --approval-digest <DIGEST>
```

- Document format: `{group, command, scope{profile,region,timeout?}, common{...}, items[{...}], independent}`.
  Put shared parameters in common and object differences in items;
  one batch uses one account and region, and may span digital employees.
  Omit all of `scope` or individual fields; missing values follow the [scope resolution chain](scope.md);
  result `scope` reports resolved values and each field's source.
  Optional positive integer `scope.timeout` is in seconds and included in the approval digest;
  scope accepts no other keys.
- `approval_digest` covers the whole batch document (`group`, `command`, `scope`, `common`, `items`, `independent`), resolved profile/region, `scope.timeout`, each field's source, and content hashes of referenced `credentials_file` files.
  Any change invalidates approval and requires a new preview and confirmation, including credential file changes after preview (rerunning returns `approval_mismatch`).
  The Agent still passes only credential paths, never reads their content, and keeps credentials out of conversations and logs;
  the script reads files internally only to calculate a digest containing no credential content.
  When scope is fully explicit and unaffected by defaults, unrelated defaults.json changes do not invalidate approval.
  The initial preview includes resolved scope. Show it to the user along with the list.
- common and item combine top-level fields;
  conflicting values for the same field are rejected. This is not recursive current/changes merging.
  The sole exception is `credentials_file`: each object may have its own file, and item overrides common without conflict.
  Put identical nested objects in common; put the full field in item when values differ;
  submit arrays as complete final lists.
  Missing API-required parameters are rejected before the first request;
  the six mandatory pre-read updates still read live configuration for each item and preserve omitted writable fields as described in [Configuration merging](configuration.md).
- The first write-batch invocation returns only a list and digest (exit 3), sending no requests. Show every object, change, and consequence, then rerun with `--approval-digest` after approval of the whole list. If the original request already explicitly authorized all objects, actions, and parameters, verify the preview stays within that authorization and use its digest. Do not ask again for each object. Any list change invalidates approval.
- Combine changes to the same object into one item. Different parameters must not bypass duplicate checks. Scripts detect duplicates using API object coordinates; use individual commands when coordinates cannot be identified.
- Declare `independent: true` only after establishing that objects do not affect each other;
  do not use it to bypass protection for known shared state such as Satellite revisions.
  Shared state is determined by changes to a Satellite's extension group, covering create/update/delete/recheck-satellite-extension. Failure or unknown results pause later items for that Satellite; other Satellites continue.
- Pausing and exit: failed environment prerequisites (see [Prerequisite classification](results.md#handling-environment-and-safety-prerequisites)) stop the whole batch even with independent=true;
  only business-object failures use independence to decide whether to continue.
  Per-item `error.request_state` distinguishes not_sent, response_received, and unknown delivery;
  invoking the CLI alone does not prove delivery.
  Local environment failures, such as inability to write temporary files, are recorded as item failures/unknown and pause remaining items. Completed results remain intact.
- After whole-batch approval, the six pre-read update types (employee, Skill, MCP, Mission, Satellite, extension) automatically save redacted configuration backups before each update;
  they reuse the same live get, adding no cloud queries.
  Previews, digest mismatches, read-only batches, and other writes such as creation/deletion do not save these backups.
  The host handles ordinary single-update backups using [Backup before update](../scenarios/backup-before-update.md).
- Backups use `~/.starops/manage/snapshots/<UTC_RUN_ID>/<ITEM_INDEX>-<COORDINATE_HASH>.json`, with 0700 directories and 0600 files. Exclusive creation prevents overwrites; symbolic links are rejected.
  Files contain scope, object coordinates, retrieval time, get request_id, redacted writable configuration, and explicitly submitted field paths;
  real credentials are excluded.
- Item results with saved backups include `snapshot.file`, `read_command`, `read_request_id`, and `changed_fields`;
  failure or unknown results also include `recovery_hint`.
  Backup configuration excludes read-only status, timestamps, and similar fields;
  batch output does not contain backup configuration contents.
  Arrays are recorded as whole fields; nested objects as field paths.
- Backup creation failure returns `snapshot_failed / 2` with `error.request_state=not_sent`. No update is sent for that item; later items pause.
  Backups remain after explicit update failure or timeout;
  before recovery, get the exact object again, compare current values with the backup, and restore only confirmed fields. Users supply file paths again for redacted credentials.
  The script does not restore successful items automatically or resend unknown writes.
- See the [batch output schema](../schemas/batch-output.schema.json) for structure, counts, and object statuses.
  Unknown writes are not resent automatically, successful items are not repeated, and there is no automatic rollback or resume-batch method.
  The calling Agent first separates successful, failed, unknown, and paused items, then plans further operations using current state and existing authorization.
  The schema checks structure only;
  count consistency and remote success require separate verification.
- Inline credentials detected during whole-batch validation return `failed / 2` as document input errors before approval or business requests. Equivalent single-command input returns `condition_required / 5`. Environment conditions during execution still follow whole-batch stop rules.
- See the [complete exit-code table](exit-codes.md). Follow this section for pauses and item results.

## Results

Read summary counts and individual items. See the [batch output schema](../schemas/batch-output.schema.json) for details.

## Limits and failure handling

Separate successful, failed, unknown, and paused objects, then follow the stop and recovery rules above.
