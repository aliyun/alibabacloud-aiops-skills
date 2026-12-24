# Configuration merging and credential files

## Scope

Read when updating configuration or supplying merge files. Check this command's field preservation rules first.

## Steps

Commands supporting mechanical merging with `--current-file <F> --changes-file <F>` (subject to group definitions):

- `resources update-mcp-service` (preserves required body fields connection/network/tools/enable)
- `resources update-satellite-extension` (preserves omitted toolPolicies and other fields)
- `resources update-digital-employee`, `resources update-digital-employee-skill`, `resources update-satellite` (read current configuration automatically; see below)
- `missions update-mission` (preserves omitted blueprint/configuration/notification)

`conversations update-thread` and the four CMS update APIs are partial updates. They provide no merge channel and do not get omitted fields automatically. `--current-file` is rejected. See omission behavior below.

#### APIs that clear omitted fields

This table covers all 11 update APIs currently registered in this Skill. Follow each API's actual omission behavior; the HTTP method does not determine field preservation.

| Update API | Server behavior for omitted fields | Script handling |
| --- | --- | --- |
| `resources update-digital-employee` | Clears displayName/description/defaultRule; replaces attributes | First calls `get-digital-employee` |
| `resources update-digital-employee-skill` | Clears displayName/description | First calls `get-digital-employee-skill` |
| `resources update-mcp-service` | Clears service and tool display fields; four body fields are required | First calls `get-mcp-service` |
| `missions update-mission` | Clears displayName/description | First calls `get-mission` |
| `resources update-satellite` | Per this command's `--help`: omitted `description` preserves its value; explicit empty string `''` clears it (native server behavior unverified) | Still calls `get-satellite` first |
| `resources update-satellite-extension` | Clears omitted headers/auth/toolPolicies; resets defaultToolMode to disabled | First calls `get-satellite-extension` |
| `conversations update-thread` | Preserves title | One partial update |
| `resources notifications update-contact` | Preserves name/phone | One partial update |
| `resources notifications update-contact-group` | Preserves members | One partial update |
| `resources notifications update-alert-robot` | Preserves url | One partial update |
| `resources notifications update-alert-webhook` | Preserves url | One partial update |

Five update types above clear omitted fields, excluding `resources update-satellite`. Do not submit a minimal payload directly or assume PATCH preserves omitted fields.
`update-satellite` is the sole exception here: its own `--help` says omission preserves `description`, and clearing requires an explicit empty string `''`.
Native server behavior is unverified. The script still follows mandatory pre-reading below; omission does not relax sending requirements.
- All six mandatory pre-read updates first get current configuration. They retain only writable fields and nested fields from update `--help`, excluding read-only status, timestamps, ownership, and similar fields. They recursively merge the request and submit the full result: explicit changes win, arrays replace whole arrays, and unmentioned fields remain. Ordinary commands and batches behave alike; each batch item reads fresh configuration once. Original required fields must still come from current parameters or merge files.
- The complete merged body is sent through a temporary 0600 body file, keeping configuration out of process arguments. Boolean or numeric values in returned `attributes` are converted to strings for the API's string map.
- A failed read, unusable response structure, or absence of writable fields prevents the update;
  remaining redaction placeholders or masks after merging also prevent it. `error.request_state=not_sent` and `error.reason` identify the cause.
  Live reads happen only inside the script;
  preserved real credentials are not given to the Agent, and complete request bodies remain in private files.
  If the server returns only masks, the user must supply replacements through `--credentials-file`. Never write masks back.
  Unresolved placeholders in ordinary input return exit 5 before pre-reading;
  placeholders remaining after live-read merging return exit 2.
- Manual merging remains available: `--current-file`/`--changes-file` still apply, but live configuration is the base, followed by input files and flags. This read fills fields missing from input files, preventing omission from clearing them.
- The MCP tools array defines final membership; removed tools are not restored. Retained tools inherit current display fields and policies by unique name before applying changes. Duplicate or missing names are rejected. Skill files remain exactly the submitted file set; current files are not added back automatically. Original enable and files requirements remain.
- There is no version guard between reading and writing. Concurrent changes by other clients may be overwritten; successful results state this in `preserved.note`. Extension configuration revision verifies synchronization, not update concurrency. The Agent verifies after writes as needed.

- Current configuration files must retain writable request fields from update `--help`, not the full get response with read-only status, timestamps, and other response fields. For example, Mission blueprint enabled is query status and cannot be sent in an update.
- Redacted writable configuration and change files are allowed but do not replace mandatory live reads. User credential files must replace their placeholders; placeholders must not overwrite live values. Omission is not deletion.
- Clearing with explicit `null` is accepted only for fields verified as clearable by the API. No group currently declares such fields, so `null` is rejected.
- New or changed sensitive fields (MCP `connection.auth`/`connection.headers`, extension `mcp.auth`/`mcp.headers`, and authenticated connection addresses) must come from `--credentials-file <F>`.
  The Agent passes only the path;
  reading real credentials is prohibited;
  ordinary files containing real sensitive values are rejected.
  To preserve unchanged credentials in updates that clear omitted fields, the script may read live values internally and send them through a private body file;
  if the read returns only masks, the user must supply replacement credentials.
- The script sends the full body through CLI `--body-file` using a temporary 0600 file, then removes it. User credential files remain intact. Credentials never appear in output, exceptions, logs, or process arguments. Conversation text and human confirmation responses use the same 0600 body-file channel.
- Extensions on one Satellite share a configuration revision. The script reads each live configuration; the Agent verifies actual revisions after each write and compares each extension's status with the current agent revision.

## Results

Successful pre-read updates report reads and preserved fields in preserved. On failure, inspect error.request_state and error.reason.

## Limits and failure handling

See [Credentials](credentials.md) for private files and cleanup, and [Result verification](results.md) for saved configuration and subsequent checks.
