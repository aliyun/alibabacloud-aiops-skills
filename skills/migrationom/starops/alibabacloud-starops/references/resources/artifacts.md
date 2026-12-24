# Artifact files

See [Shared parameters](../common/parameters.md) for common flags and [Scope](../common/scope.md) for account confirmation.
This page lists business parameters and specialized differences only. See the [entry-point table](../common/exit-codes.md) for exit codes.

Artifacts are files employees generate/use, including conversation files and Mission reports. These commands are available in conversations, missions, and resources; use the current group. See [Shared conventions](../common.md) for scope, credentials, and state.
In the conversations group, an omitted `--name` defaults to `apsara-ops`. The resources and missions groups require `--name`.

## list-artifacts

### Scope

List entries in an employee artifact directory.

### Steps

1. Verify target, account, and region; follow the group preflight checks.
2. Query; follow nextToken with unchanged conditions when returned.
3. Inspect returned fields. On failure, check coordinates and permissions.

#### Example

```bash
python3 scripts/starops.py resources list-artifacts --name <EMPLOYEE> --artifact-path missions/
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Per group | String | Employee; required for resources/missions, optional in the conversations group where an omitted name defaults to `apsara-ops` |
| `--artifact-path` | Yes | String | Relative to employee artifact root; no leading / |
| `--max-results` / `--next-token` | No | Integer / String | Pagination; continue in the same directory on nextToken |

### Results

- Returns directory entries and nextToken. Only complete pagination forms full inventory; empty lists do not prove absence.

### Limits and failure handling

- If the user supplied a directory such as missions/, list it directly. Do not try empty strings, dot, or slash first, or scan Missions for it.
- For unknown Task artifacts, get exact paths from that conversation/Task's records. Do not infer this report from another task's latest file.

## get-artifact

### Scope

Read artifact content and save a local private file.

### Steps

1. Get the exact path from the user or current conversation/task records.
2. Assess whether content may contain credentials; leave potentially sensitive files for user inspection.
3. Execute below; distinguish content retrieval from original-byte download.

#### Example

```bash
python3 scripts/starops.py resources get-artifact --name <EMPLOYEE> --artifact-path <PATH>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Per group | String | Employee; required for resources/missions, optional in the conversations group where an omitted name defaults to `apsara-ops` |
| `--artifact-path` | Yes | String | Relative artifact path without leading / |
| `--timeout` | No | Integer seconds | Override the default 30-second timeout |

### Results

- CLI output may be text, JSON, or binary. Save it in a 0600 file under ~/.starops/manage/artifacts and return file/bytes without printing content.
- Conversation and task artifacts share one directory system. CLI may add newlines or format JSON. For original bytes, obtain a download URL for user download and digest verification.
- For exact copies, use get-artifact-download-url and let the user download securely. Agents must not read credentials or build signed commands.

### Limits and failure handling

- Read only known non-sensitive content needed for the task; leave possible credential files to the user.
- API completion, file retrieval, and correct content are separate results. Report verified parts.

## get-artifact-download-url

### Scope

Get a signed artifact download URL.

### Steps

1. Verify the target path and the file the user needs.
2. Execute below; the script saves the signed URL privately.
3. Give the path to the user for inspection/download within server validity.

#### Example

```bash
python3 scripts/starops.py resources get-artifact-download-url --name <EMPLOYEE> --artifact-path <PATH>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Per group | String | Employee; required for resources/missions, optional in the conversations group where an omitted name defaults to `apsara-ops` |
| `--artifact-path` | Yes | String | Path relative to employee artifact root |

### Results

- URL generation and completed download require separate evidence.

### Limits and failure handling

- Signature parameters are sensitive. Never paste full URLs into chat/logs. Provide the private path for user download.
- Server expiry does not remove files; see [Private file retention and cleanup](../common/credentials.md).

## create-artifact-upload-token

### Scope

Request one-time upload credentials. This command does not upload files.

### Steps

1. Verify employee, upload directory, size, and authorized upload scope.
2. Execute below; the script saves credentials and returns their path.
3. Upload using conversations upload or chat --file; inspect per-file results.

#### Example

```bash
python3 scripts/starops.py resources create-artifact-upload-token --name <EMPLOYEE>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Per group | String | Employee; required for resources/missions, optional in the conversations group where an omitted name defaults to `apsara-ops` |
| `--artifact-path` | No | String | Target directory; server selects a default if omitted |

### Results

- Generates credentials privately and returns redacted results/paths. accessId/policy/signature never appear in output.
- This is a write. Timeout/disconnection yields exit 4 unknown. Check issuance before requesting again; current APIs cannot query it, so decide from purpose and existing authorization.
- Credentials do not prove upload success. Run [preflight checks](../checks.md) before upload; check --group conversations --command upload checks this API.

### Limits and failure handling

- conversations upload/chat --file return per-file status/bytes/artifact_path, and request_id/etag/content_verified on success, without credentials. See [chat.md](../conversations/chat.md) and [Shared conventions](../common.md) for aggregate statuses, gates, and specialized exit codes.
- Upload credentials constrain expire/maxSize/directories. See [Shared conventions](../common.md) for retention/cleanup; Agents do not read contents.
