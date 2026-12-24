# Resources and configuration index

See [Shared parameters](../common/parameters.md) for common flags and [Scope](../common/scope.md) for account confirmation.
This page lists business parameters and specialized differences only. See the [entry-point table](../common/exit-codes.md) for exit codes.

Run an independent [preflight check](../checks.md) before cloud operations. satellited install/bind need cloud checks; local actions check the client only. Knowledge/practices need none. Normal create/get/update/delete returns are final for that call, with no ongoing task tracking. Machine synchronization, extension readiness, and MCP usability need further queries only when requested. See [common.md](../common.md). Cloud resources check starops/sts; notifications check cms/sts. Knowledge questions and conversation results do not need this group.

| Document | When to read |
| --- | --- |
| [employees.md](employees.md) | Employee creation, queries, updates, deletion; [default rules](employees.md#writing-and-configuring-default-rules); employee [Findings](employees.md#findings) controls and other layers |
| [artifacts.md](artifacts.md) | Artifact listings, retrieval, upload credentials, signed download URLs |
| [skills.md](skills.md) | Employee custom Skill files and versions |
| [mcp.md](mcp.md) | MCP connections, networks, tool lists, credential changes, merging |
| [satellites.md](satellites.md) | Environment agents, machine binding/unbinding, local satellited |
| [extensions.md](extensions.md) | Satellite extensions, tool permissions, runtime verification, shared revision |
| [notifications.md](notifications.md) | Contacts, groups, robots, Webhooks (CMS 2024-03-30) |

## Command navigation

| Command | Purpose | When to use |
| --- | --- | --- |
| `create-digital-employee`, `get-digital-employee`, `list-digital-employees`, `update-digital-employee`, `delete-digital-employee` | Employee configuration | Create, configure, delete employees; see [employees.md](employees.md) |
| `create-digital-employee-skill`, `get-digital-employee-skill`, `list-digital-employee-skills`, `update-digital-employee-skill`, `delete-digital-employee-skill`, `list-digital-employee-skill-versions` | Skill files and versions | Configure employee capabilities; see [skills.md](skills.md) |
| `create-mcp-service`, `get-mcp-service`, `list-mcp-services`, `update-mcp-service`, `delete-mcp-service`, `fetch-remote-mcp-tools` | MCP connections and discovery | Connect remote tools; see [mcp.md](mcp.md) |
| `create-satellite`, `get-satellite`, `list-satellites`, `update-satellite`, `delete-satellite`, `list-satellite-machines`, `unbind-satellite-machine`, `satellited` | Agents and machines | Connect local/private machines; see [satellites.md](satellites.md) |
| `create-satellite-extension`, `get-satellite-extension`, `list-satellite-extensions`, `update-satellite-extension`, `delete-satellite-extension`, `recheck-satellite-extension`, `fetch-satellite-extension-tools` | Extension configuration and discovery | Configure agent tools; see [extensions.md](extensions.md) |
| `list-artifacts`, `get-artifact`, `get-artifact-download-url`, `create-artifact-upload-token` | Artifact queries and transfer credentials | Read/download/prepare uploads; see [artifacts.md](artifacts.md) |
| `notifications` | Contacts, groups, robots, Webhooks | Configure recipients; see [notifications.md](notifications.md) |
| `create-ticket` | Embedded-page access ticket for opening once without login | When a logged-in browser is unavailable and login-free access is needed; see [create-ticket](#create-ticket) |

Commands of the same type share a row. Choose by current object. Use resources --help for summaries and resources <COMMAND> --help for parameters. Pages contain API sections rather than separate files for every API.

## Related scenarios: choose as needed

Read [Employee setup](../scenarios/setup.md) for complete configuration, [Private network access](../scenarios/intranet.md) for the agent/machine/extension chain, and [Copy configuration](../scenarios/copy-configuration.md) for rebuilding across accounts/regions. For employee permission configuration, use [Knowledge](../knowledge/index.md#choose-material-by-question). For one known resource or local satellited status, use this group's documents directly. See the [scenario index](../scenarios/index.md) for all scenarios and skip conditions.

Subgroup entry points:

```bash
python3 scripts/starops.py resources --help
python3 scripts/starops.py resources notifications --help
python3 scripts/starops.py resources satellited --help
```

Locate employees by --name, Skills/MCP by employee plus resource name, and extensions/machines by Satellite plus name/ID. For threads use --thread-id (generic APIs) or --thread (conversation actions); see [manage.md](../conversations/manage.md) and [chat.md](../conversations/chat.md). Documents define pre-write queries and confirmation. Deletion, unbinding, and permission/execution-policy changes require specific confirmation.

## create-ticket

### Scope

Create a **login-free access ticket** for an embedded page. This is an access credential, not a support ticket. Its token can be opened in a browser only once.

### Steps

1. Decide whether login-free access is needed. For multiple conversations, prefer normal links opened in the user's authenticated browser. Confirm valid login/access first; a logged-in browser can switch conversations. Do not issue tickets based solely on thread count.
2. If new login-free access is needed, issue one ticket for one recipient and purpose. Set and verify ticket and access-token lifetimes separately, keeping them short for the purpose. See [official integration guidance](https://help.aliyun.com/zh/starops/user-guide/console-integration-scenario.md): each token opens once; after testing the Ticket expires and must be obtained again.
3. Run the command below. The script writes the ticket to a private file.
4. Give the user the private path and explain one-time opening. Verify embedding separately using official guidance. To transfer access, save the link in a file as recommended; third-party chat software may read direct links early and consume tickets. The Agent gives paths only, never reads tickets or constructs links.

#### Example

```bash
python3 scripts/starops.py resources create-ticket --expiration-time <SECONDS> --access-token-expiration-time <SECONDS>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--expiration-time` | No | Integer | Ticket lifetime in seconds; keep short for the purpose |
| `--access-token-expiration-time` | No | Integer | Lifetime of the ticket's access token in seconds |

### Results

Returns status=ok, request_id, and a private path. Ticket content stays in a 0600 file under ~/.starops/manage/credentials; never print it or construct ticket-bearing links. Give the path to the user. This is a write command; for unknown outcomes, no issuance/consumption query exists in this Skill or was found in official material. Use saved responses and actual opening feedback. Report unknown if unresolved; do not issue another mechanically.

### Limits and failure handling

- See --help for values. This credential-issuing API has no credential input fields; --credentials-file is rejected.
- Tickets inherit the CreateTicket caller's permissions. threadId in the page address selects a conversation, not a permission boundary. Give tickets only to intended recipients; independent recipients must not share one. Agents never read tickets or construct ticket links.
- One ticket permits one access. Consumed tickets cannot be reused even before expiry. Unconsumed, unexpired tickets are for the original access only; do not reissue for the same purpose. For a new entry issue a new ticket, not an old file. Official guidance restricts each Ticket to the same browser or host; do not assume cross-device reuse.
- File presence proves only that a local issuance result was saved, not non-expiry or non-consumption. No issuance/consumption query exists here or was found in official material. Use saved responses and user feedback; report unknown when unclear.
- Private records contain command, service, profile, region, optional request_id, exported_at, and credential fields. exported_at is local UTC export time; modification time does not prove cloud creation time, lifetime, or non-consumption. Scripts track neither ticket expiry/consumption nor time-window reuse. Reissue based on purpose and known use, not local time alone. Agents provide paths without reading records.
- Server expiry does not delete private files. Suggest cleaning unused exports afterward; see private-file retention in [common.md](../common.md).
