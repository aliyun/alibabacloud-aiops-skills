# Credentials and state directories

## Scope

Read when supplying credentials, handling credentials in query results, or cleaning state files.

## Steps

Pass input credentials only through user-prepared file paths. See [Configuration merging](configuration.md) for supported fields and mask replacement.
Give the user exported private file paths to inspect. Retain or clean files by the rules below.

## Results

### Credential exports and state directories

- Credentials actually present in get/list results (MCP `connection.auth/headers`, extension `mcp.auth/headers`, robot `robotSignKey` and authenticated URLs, Webhook `headers` and credential-bearing URLs, and other sensitive keys) are saved to separate 0600 files under `~/.starops/manage/credentials`;
  returned `data` stays redacted, and `credentials_export.file` gives the path.
  Give the path to the user for inspection;
  Agents must not read or print real credentials;
  each object in a batch query has its own file path.
  Ordinary write responses only register and redact secrets;
  create-artifact-upload-token and create-ticket generate credentials and also save private files.
  Public URLs/endpoints without authentication are not treated as secrets;
  URL-encoded authentication parameter names are still treated as credentials.
- If the server returns redacted values such as `***`, the file preserves those values and notes that real credentials cannot be recovered. No file is created without sensitive fields. Save failures return `credentials_export_error` (local save failure), preserving the cloud call outcome and redacted result.
- Project state is stored under `~/.starops/manage`: conversation context and pending confirmations in `conversations`, public material cache in `documents`, credential exports in `credentials`, and original get-artifact files in `artifacts`.
  `STAROPS_HOME` replaces the user home, making the state directory `<STAROPS_HOME>/.starops/manage`.
  Historical directories are neither read nor migrated;
  official satellited directories `~/.satellited` and `/var/lib/satellited` are not project state.

## Limits and failure handling

### Private file retention and cleanup

Temporary request bodies share `~/.starops/manage/request-bodies` (0700 directory, 0600 files) across ordinary APIs and conversations.
When using `STAROPS_HOME`, its base directory must already exist;
if it does not, fix the local path first. The script does not send the request.
Request completion or handled exceptions remove the current file;
SIGKILL, crashes, or power loss can leave files behind. Before creating the next body, cleanup attempts to reclaim files older than 24 hours.
Cleanup handles only regular files owned by the current user, matching `starops-body-*.json` or `starops-chat-*.json`, with no hard links. It does not read contents;
symbolic links, other files, and files locked by active request processes remain.
24 hours exceeds the default conversation wait of 1800 seconds;
locks protect active long requests even after 24 hours.
Files that cannot be removed remain for a later check. No cleanup runs without a later request.

Cleanup locates files using a directory descriptor within the private directory, opens candidates with `O_NOFOLLOW`, and verifies file identity before deletion. It does not follow symbolic links. Old files in system temporary directories are excluded. To remove those, the user must confirm specific paths and that corresponding processes have ended. Do not scan or bulk-delete system temporary directories. Agents must not read request files that may contain credentials or conversation text.

Credential exports are for user inspection and are not automatically deleted while in use. Agents may list paths, modification times, and retention suggestions but must not read real credentials. Delete only an explicit list after the user confirms it is no longer needed. Temporary tickets and signed links expire server-side; their files remain. Suggest cleaning unused exports after operations. Users maintain long-term credentials through their own credential management.

Pending confirmation records store only routing, choices, and required confirmation data in 0700 directories and 0600 files. They may contain sensitive parameters; Agents must not open pending files that may contain real sensitive values. Conversation output is redacted. Approval, cancellation, and explicit stop clear cards by the same call_id. Real input is retained to answer the server accurately; do not replace it with redaction placeholders before execution.
