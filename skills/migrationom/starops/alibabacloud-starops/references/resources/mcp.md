# MCP services

See [Shared parameters](../common/parameters.md) for common flags and [Scope](../common/scope.md) for account confirmation.
This page lists business parameters and specialized differences only. See the [entry-point table](../common/exit-codes.md) for exit codes.

Manage employee-bound remote MCP connections, access modes, enable state, and discovery. Credential changes use credential files. See [Shared conventions](../common.md) for scope, merging, credentials, and state.

## Network access mode

Creation, updates, and discovery share these rules. Current official APIs and --help list public (direct public access) and vpc (private VPC access). Choose by the real service address/network. Supply vpc fields from command help; employee sandbox outbound controls are separate.

inner is unverified and absent from current help/official APIs; do not submit it as a confirmed mode. Preserve existing inner values while checking applicable official guidance or server evidence before changing them. Do not switch automatically. Read-back verifies saving; discovery verifies a catalog; actual access needs further evidence.

Sources: [Create](https://help.aliyun.com/zh/starops/developer-reference/api-starops-2026-04-28-createmcpservice.md), [Update](https://help.aliyun.com/zh/starops/developer-reference/api-starops-2026-04-28-updatemcpservice.md), [Discovery](https://help.aliyun.com/zh/starops/developer-reference/api-starops-2026-04-28-fetchremotemcptools.md). Check current plugin parameters with --help.

## create-mcp-service

### Scope

Register a remote MCP service for an employee with connection, network, tools, and enable state.

### Steps

1. Complete preflight checks from the group index; verify account, region, and target.
2. Prepare business parameters. Pass credentials only by user-provided file path.
3. If tools are unknown, use [fetch-remote-mcp-tools](#fetch-remote-mcp-tools) with current connection/network and the user's credential-file path. Parse returned JSON strings into an array, select needed definitions, and retain names, inputSchema, and confirmation policies. Submit nonempty tools. Skip discovery when accurate definitions are already supplied.
4. Stop creation if discovery fails. Resolve credentials, connection, or network issues from the result before continuing; do not submit empty tools.
5. Execute below, then query saved configuration as described in Results.

#### Example

```bash
python3 scripts/starops.py resources create-mcp-service --name <EMPLOYEE> --mcp-service-name <MCP> --input-file <INPUT_JSON> --credentials-file <CREDS_JSON>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Parent employee |
| `--mcp-service-name` | Yes | String | MCP service key |
| `--connection` | Yes | object | Platform, transport, endpoint, auth; authenticated endpoint/url are sensitive |
| `--network` | Yes | object | public/vpc per [Network access mode](#network-access-mode); for vpc supply required VPC/vSwitch/security-group fields from help. This controls platform access to the service |
| `--tools` | Yes | array | Complete tool list; no empty placeholder array on creation |
| `--enable` | Yes | Boolean | Service enable state; use --enable=false |
| `--display-name` / `--description` | No | String | Display fields |
| `--credentials-file` | When sensitive fields exist | JSON file | Only connection.auth/connection.headers and authenticated endpoint/url |

### Results

- Normal return is the current call result; request_id indicates acceptance.
- Read connection and enable state with get-mcp-service to verify saving. Credentials are redacted.
- Creation does not prove tool usability; see [Discovery](#fetch-remote-mcp-tools) and verification levels below.

### Limits and failure handling

- Empty tools produce Missingtools (preserve actual capitalization). Supply real definitions from --help; resending or changing input channels cannot fix it.
- Explicitly authorized disabled tool configuration can verify saving only. Actual calls require authorization and separate verification.
- Enable only tools needed for the user's goal. Retain names, inputSchema, and policies; see [Tool confirmation](#tool-confirmation-policies).

## get-mcp-service

### Scope

Read one MCP configuration; returned credentials are redacted and exported privately.

### Steps

1. Verify target, account, and region; follow the group preflight checks.
2. Query; follow nextToken with unchanged conditions when returned.
3. Inspect returned fields. On failure, check coordinates and permissions.

#### Example

```bash
python3 scripts/starops.py resources get-mcp-service --name <EMPLOYEE> --mcp-service-name <MCP> --json
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Parent employee |
| `--mcp-service-name` | Yes | String | MCP service key |

### Results

- The script saves connection.auth/headers to 0600 files under ~/.starops/manage/credentials. data is redacted; credentials_export.file gives the path. Give it to the user; **Agents must not read real credential contents**. Server-masked values are marked unrecoverable.
- Use this read as the update base. Exact get returning 404 with McpServiceNotExist verifies deletion.

### Limits and failure handling

- Export records contain metadata and are not direct update-current files. See [Sensitive fields and merge files](#sensitive-fields-and-merge-files).

## list-mcp-services

### Scope

List an employee's MCP services with pagination.

### Steps

1. Verify target, account, and region; follow the group preflight checks.
2. Query; follow nextToken with unchanged conditions when returned.
3. Inspect returned fields. On failure, check coordinates and permissions.

#### Example

```bash
python3 scripts/starops.py resources list-mcp-services --name <EMPLOYEE> --max-results 50
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Employee; only fetch-remote-mcp-tools in this group rejects this parameter |
| `--max-results` / `--next-token` | No | Integer / String | Pagination; continue with the same employee when nextToken is returned |

### Results

- Returns services and pagination. Only fully read pages form complete inventory; empty lists do not prove absence.
- Lists also redact/export all returned credentials. Get exact objects to verify fields. If still masked, report unrecoverable from redacted output; do not read exports.

### Limits and failure handling

- Lists show registration only. To verify usability, get configuration, call authorized tools, and inspect results.

## update-mcp-service

### Scope

Update MCP after mandatory live get-mcp-service and merging. Current input must still provide connection/network/tools/enable; merge files can supply these for ordinary-field changes.

### Steps

1. Verify employee/service; list connection, network, tool, and confirmation-policy changes.
2. Prepare input with the complete final tools array. Pass real credentials only by user-prepared file path.
3. Execute below. Live get preserves omitted fields for tools with the same name.
4. Get configuration; make authorized tool calls if usability needs verification.

#### Example

```bash
python3 scripts/starops.py resources update-mcp-service --name <EMPLOYEE> --mcp-service-name <MCP> --current-file current.json --changes-file changes.json --credentials-file creds.json
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Parent employee |
| `--mcp-service-name` | Yes | String | MCP service key |
| `--connection` | Yes | object | Complete connection; credential file supplies sensitive parts |
| `--network` | Yes | object | Complete public/vpc definition; see [Network access mode](#network-access-mode) |
| `--tools` | Yes | array | Complete final tool list; whole-array replacement |
| `--enable` | Yes | Boolean | Enable state; use --enable=false |
| `--display-name` / `--description` | No | String | Display fields |
| `--credentials-file` | When sensitive fields exist | JSON file | Real sensitive values only; no object coordinates |

### Results

- Native updates clear omitted service/tool display fields. The script gets data.mcpService, filters writable help fields, and merges input. Ordinary, merge-file, and batch paths all require live reads; --current-file cannot replace them.
- tools defines final membership. Retained tools inherit omitted displayName/description/schema/enable/confirm by unique name. Removed tools are not restored; duplicate/missing names prevent writes. Other arrays replace whole arrays.
- Complete bodies use temporary 0600 --body-file files removed afterward. Unchanged live credentials stay inside scripts, never Agent context, argv, output, or logs. New/changed credentials come only from credential files.
- Sensitive placeholders without credential files prevent writing (exit 5, request_state=not_sent). Ordinary files with real secrets are also rejected.
- Exit 4 means unknown write outcome. Verify actual state with get-mcp-service before resending.
- Failed reads or remaining server credential masks prevent update (exit 2, request_state=not_sent). Ask users for replacement credential files if needed.
- Matching get target/preserved fields verifies saving. No GET/UPDATE version guard exists; concurrent changes may be overwritten. MCP has no machine-sync state.

### Limits and failure handling

- Connection/network changes require specific confirmation of objects, changes, and consequences.
- network.mode selects where the platform accesses MCP, not sandbox outbound access. See [Network controls](../common/network.md). Identify access mode, address/port, credentials, or server failure first; change only relevant authorized configuration and verify.
- Tool changes require the complete final membership array, not one changed tool. Scripts fill omitted fields for retained names. Explicit empty strings, false, and empty arrays remain user changes.
- See [Sensitive fields and merge files](#sensitive-fields-and-merge-files) for the three files.

## delete-mcp-service

### Scope

Delete an employee-bound MCP service.

### Steps

1. List targets and affected resources; verify authorized scope.
2. Execute below; use batch for multiple objects of the same type.
3. Query exact objects as described in Results to verify deletion/unbinding.

#### Example

```bash
python3 scripts/starops.py resources delete-mcp-service --name <EMPLOYEE> --mcp-service-name <MCP>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--name` | Yes | String | Parent employee |
| `--mcp-service-name` | Yes | String | MCP service to delete |

### Results

- Normal return is this call's result. Get actual state first for unknown deletion outcomes.
- Exact get-mcp-service returning 404 with McpServiceNotExist verifies deletion. Absence from a list is insufficient.

### Limits and failure handling

- Deletion immediately disables dependent tools. List employee/service coordinates and impact and obtain confirmation first. Do not rebuild automatically.

## fetch-remote-mcp-tools

### Scope

Connect using the supplied definition and retrieve remote MCP tools. Employee/service names are not accepted.

### Steps

1. Identify target/input from the table and complete group preflight checks.
2. Execute below; inspect tool definitions or validation status.
3. Verify subsequent state as described in Results, then plan needed configuration or calls.

#### Example

```bash
python3 scripts/starops.py resources fetch-remote-mcp-tools --connection '<JSON>' --credentials-file <CREDS_JSON>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--connection` | Yes | object | Discovery connection; authenticated endpoint/url and auth/headers require credential files |
| `--network` | No | object | Discovery access mode public/vpc; see [Network access mode](#network-access-mode) |
| `--credentials-file` | When sensitive fields exist | JSON file | Only connection.auth/connection.headers and authenticated endpoint/url |

### Results

- The Agent parses returned JSON strings into arrays and selects actual definitions using the current response structure, not assumed field nesting. Do not pass unparsed strings as creation tools.
- Discovery proves a catalog was retrieved, not tool execution. API success, saved configuration, discovery, and actual calls are separate evidence levels; see [Verification](../common/results.md).
- To verify usability, configure selected definitions, request an authorized target call in a conversation, and inspect tool name, parameters, and return in the same records. Employee claims alone are insufficient.
- Exit 0 means success; missing secure sources or unavailable secure transport returns 5 without sending.

### Limits and failure handling

- Without actual call evidence, do not report authenticated tools usable.
- Enable only needed tools, preserving names, inputSchema, and policies; see [Tool confirmation](#tool-confirmation-policies).

## Sensitive fields and merge files

New/changed connection.auth/headers and authenticated addresses require --credentials-file. Agents pass paths without reading, echoing, or constructing credentials. Scripts may preserve unchanged live values internally through private bodies. Server masks or current-file placeholders require user-supplied replacements; never write placeholders back.

For ordinary changes such as disabling, get data.mcpService writable fields into current.json and changes into changes.json. Input still needs connection/network/tools/enable. Omit unchanged sensitive subfields for live-read preservation; if placeholders remain, have the user prepare creds.json.

This illustrates file relationships, not a real tool inventory. Read redacted get output and update help first:

```json
{
  "connection": {
    "platform": "Custom", "transport": "http", "endpoint": "https://example.com/mcp",
    "auth": {"type": "bearer", "keyInfo": {"token": "[REDACTED]"}}
  },
  "network": {"mode": "public"},
  "enable": true,
  "tools": [
    {"name": "read_public_doc", "inputSchema": {"type": "object"}, "enable": true, "confirm": false},
    {"name": "delete_data", "inputSchema": {"type": "object"}, "enable": true, "confirm": true}
  ]
}
```

For disabling only, changes.json is {"enable": false}. Users prepare creds.json with real connection.auth values to fill/replace. Agents use paths without creating, reading, or echoing real contents. Explain targets/changes and use existing authorization to determine confirmation. Get after writing when verification is needed. Resolve all file paths from the working directory.

## Tool confirmation policies

Choose tools[].confirm from actual actions, parameters, and target permissions. Names and readOnly are clues only. Public or scope-confirmed read-only queries may use false; data deletion, permission changes, or production-impacting tools may use true. Disable unnecessary tools with enable=false. Apply actual authorization to each tool; explain execution-policy changes and impacts. These rules apply to both create/update tools arrays.
