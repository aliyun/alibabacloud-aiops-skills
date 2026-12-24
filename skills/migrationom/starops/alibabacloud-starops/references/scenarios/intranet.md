# Scenario: Access private, on-premises, or cross-cloud systems

Choose access mode, configure, then verify. For existing failed access, use layered checks below.
Use [Scenario boundaries](index.md#loading-and-execution-boundaries) for confirmation/gaps and [Scope](../common/scope.md) for accounts.
Related: [Setup](setup.md).

## Scope

Enable a specified employee to access known systems with read-only tools.
Use remote MCP for cloud-accessible systems; use Satellite/satellited/extensions when access must pass through the user's machine.
For local status only, read [Local services](../resources/satellites/client.md).

### Out of scope

No SSH/remote-access layer or automatic machine/identity selection is provided.
Without real target call records, report configuration/checks only.

### Safety boundaries

Inventory, state queries, and final access checks are read-only.
Installation/binding/rebinding/network expansion/Bash/policies require exact objects/impact. Reuse authorization; reconfirm scope changes.
Users prepare credential files; Agents must not read tokens or real authentication.

## Steps

### Object coordinates and prerequisites

Reuse account/region/employee/target/tool scope; fill gaps per the index.

| Information | How to determine |
| --- | --- |
| Target/access mode | Determine whether calls originate from platform, sandbox, or machine and actual reachability |
| Cloud objects | Employee/satelliteId/extension from exact queries or creation |
| Machine/identity | Execution rights, existing binding, user/system mode, expected account ID |
| Credentials/actions | User paths only; select one necessary read-only tool |

Choose access mode:

| Target condition | Mode | Read next |
| --- | --- | --- |
| Cloud can reach public MCP | Remote MCP network.mode=public | [Network](../resources/mcp.md#network-access-mode), [Create](../resources/mcp.md#create-mcp-service) |
| MCP is in platform-accessible VPC | Remote MCP network.mode=vpc with help fields | Same documents; verify VPC/vSwitch/security groups |
| Only user/on-premises/cross-cloud machine can reach target | satellited on that machine, bound Satellite/extensions | [Cloud agents](../resources/satellites/cloud.md), [Install](../resources/satellites/installation.md), [Extensions](../resources/extensions.md) |
| Reachability unknown | Confirm address/origin/network first | Do not create/open networks yet |

Three network controls are independent:

| Control | Role here |
| --- | --- |
| MCP network.mode | Platform access path public/vpc; inner unverified for new configuration |
| sandboxNetworkPolicy.enableAcl | Sandbox outbound access; true/minimum allowlist only when needed and authorized |
| satellited --network | Downloads/STAROps gateway public/vpc; neither machine-to-business routing nor other controls |

See [Network rules](../common/network.md) for defaults/allowlists/delivery.
Machine extensions do not justify opening sandbox networks automatically; verify actual tool access.

### Read-only inspection

Run cloud checks and confirm scope once; pass profile/region explicitly afterward.
Replace angle-bracket inputs; credential placeholders are paths only.

```bash
python3 scripts/starops.py check --group resources
python3 scripts/starops.py resources get-digital-employee --name <EMPLOYEE> --profile <P> --region <R>
python3 scripts/starops.py resources list-satellites --name <EMPLOYEE> --profile <P> --region <R>
```

Query machines/extensions only with real SAT_ID and complete pagination. List missing agents rather than guessing IDs.

```bash
python3 scripts/starops.py resources list-satellite-machines --name <EMPLOYEE> --satellite-id <SAT_ID> --profile <P> --region <R>
python3 scripts/starops.py resources list-satellite-extensions --name <EMPLOYEE> --satellite-id <SAT_ID> --profile <P> --region <R>
```

Check [Local status](../resources/satellites/client.md#satellited-status) on the target with an installed client.
Local checks need no cloud scope; add cloud checks before install/bind.
Verify existing ownership; do not unbind automatically for new access.

### Decide from the evidence

Use remote MCP when direct access works, or machine access when its prerequisites are complete.
Resolve missing machine rights/account/identity/credential paths first.
Modify gaps only; preserve working agents, unrelated fields, and policies.
Before updating existing MCP or extension configuration, follow [Backup before update](backup-before-update.md).

### Confirm the changes

List machine/identity/agent ownership/extension/tool scope/impact.
Continue within the authorized list; reconfirm new binding/rebinding/permission/network scope.
One machine per Satellite; multiple machines cannot be ordinary items for the same agent.

### Apply changes and verify

#### Direct cloud MCP access

[Discover](../resources/mcp.md#fetch-remote-mcp-tools) actual tools,
then [create](../resources/mcp.md#create-mcp-service) or [update](../resources/mcp.md#update-mcp-service) connection/network/complete tools/enable state.
Sensitive fields use files. Resolve failed discovery before proceeding; no empty-tool placeholders.

```bash
python3 scripts/starops.py resources create-mcp-service --name <EMPLOYEE> --mcp-service-name <MCP> --input-file <INPUT_JSON> --profile <P> --region <R>
python3 scripts/starops.py resources get-mcp-service --name <EMPLOYEE> --mcp-service-name <MCP> --profile <P> --region <R>
```

Add user-prepared credentials-file for authenticated connections.
Exact get matching fields verifies saving. MCP has no machine-sync state; real calls verify usability.

#### Access through the user's machine

Verify each step before continuing:

1. Query/reuse a correctly owned agent or create a missing one and retain satelliteId.
   Acceptance is not machine connection. Query unknown creation before repeating.

```bash
python3 scripts/starops.py resources create-satellite --name <EMPLOYEE> --satellite-name <SAT_NAME> --profile <P> --region <R>
python3 scripts/starops.py resources get-satellite --name <EMPLOYEE> --satellite-id <SAT_ID> --profile <P> --region <R>
```

2. Use get-satellite credentials_export.file or a user token file.
   Private JSON directly supplies token-file. Do not open it; verify source agent/account.

3. Install on the target after confirming user/system/network. Existing installations needing binding use bind instead; install also binds.
   Do not run install then bind unconditionally.

```bash
python3 scripts/starops.py check --group satellited --command install --profile <P> --region <R>
python3 scripts/starops.py resources satellited install --mode user --region <R> --expect-account <ACCOUNT_ID> --token-file <BIND_TOKEN_FILE> --network public
```

4. Bind existing installation after checking state/ownership; authorized unbinding precedes switching.

```bash
python3 scripts/starops.py check --group satellited --command bind --profile <P> --region <R>
python3 scripts/starops.py resources satellited bind --mode user --region <R> --expect-account <ACCOUNT_ID> --token-file <BIND_TOKEN_FILE> --network public
python3 scripts/starops.py resources satellited status --mode user
```

   Replace user/public templates with confirmed system/vpc conditions. Install regions: cn-beijing/ap-southeast-1.
   See [Installation](../resources/satellites/installation.md#satellited-install) for identity/sudo/directories/hash.
   Verify actual mode with status and machineId/ownership/online in cloud inventory; installer exit 0 is insufficient.

5. [Discover extension tools](../resources/extensions.md#fetch-satellite-extension-tools) by connection,
   then select necessary tools/policies. Unknown/unneeded tools stay disabled.
   Choose create or update. JSON contains non-sensitive fields; add credential paths separately.

```bash
python3 scripts/starops.py resources create-satellite-extension --name <EMPLOYEE> --satellite-id <SAT_ID> --extension-name <EXT> --type mcp --input-file <EXTENSION_JSON> --profile <P> --region <R>
python3 scripts/starops.py resources update-satellite-extension --name <EMPLOYEE> --satellite-id <SAT_ID> --extension-name <EXT> --changes-file <CHANGES_JSON> --profile <P> --region <R>
python3 scripts/starops.py resources get-satellite-extension --name <EMPLOYEE> --satellite-id <SAT_ID> --extension-name <EXT> --profile <P> --region <R>
```

   See [Create](../resources/extensions.md#create-satellite-extension)/[Update](../resources/extensions.md#update-satellite-extension) for mcp/enabled/defaultToolMode/toolPolicies.
   Updates live-read/merge omissions. Get changed/preserved fields; acceptance is not saving.

#### Verify access

Check layers below after configuration.
Use get for status. recheck-satellite-extension writes extension-group configuration; use only when authorized.
Wait at least 5 seconds between same-extension rechecks. Shared revisions require ordered queries/changes.

## Results

### Completion by layer

| Layer | Query | Passing evidence |
| --- | --- | --- |
| Saved | get-satellite/get-satellite-extension or direct get-mcp-service | Exact scope/object target fields match; others preserved |
| Bound/online | Local status and full cloud machine inventory | Correct mode/machineId/ownership and current online state |
| Synchronized | get-satellite/get-satellite-extension | Current configRevision applied and SYNCED, not old state |
| Ready | Extension and machine queries | Current READY, or expected DISABLED without callable claim |
| Target usable | Employee read-only conversation/history tools | Authorized exact-target call, inspected status/exit/content; model/local curl insufficient |

### Existing access failures

| Evidence | Assessment | Next step |
| --- | --- | --- |
| No agent/machine rights | Unmet prerequisites | Fill authorization/conditions first |
| Wrong binding/offline | Access unproven | Check binding/services and resolve |
| Online but revision unapplied | Not ready | Check latest sync; no usability claim |
| Catalog only | Target access unverified | Authorized read-only target test |
| Successful inspected target call | Target verified | Report that target only |

### Real read-only verification

Confirm test machine/scope/employee/tool/exact target and configure there in order.
Retain cloud request_ids/coordinates/mode/machineId/current revision.
For local commands without request_id, record actual result/time; never invent IDs.

When usability verification is requested and authorized, use [chat](../conversations/chat.md#chat):

```bash
python3 scripts/starops.py conversations chat --employee <EMPLOYEE> --profile <P> --region <R> --question 'Use only authorized extension <EXT> read-only tool <TOOL> to access <TARGET>. Report target, status, and returned fields. No writes.' --json
python3 scripts/starops.py conversations history --thread <THREAD_ID> --employee <EMPLOYEE> --profile <P> --region <R> --json
```

Retain threadId/full tool records/evidence, then report by layer.
Mark unexecuted machine access/calls unverified and name missing steps. Configuration-only requests do not add calls automatically.

## Limits and failure handling

Check objects/state after failures. Query unknown writes before repeating install/create/update.
Do not unbind/delete/expand networks/enable Bash without specific authorization.
user cannot run as root; password-required system actions fail rather than waiting in background.
System installation and integrity without trusted hashes remain unverified per installation docs.
Report online/catalog/saving/usability separately. Identify credential/network failure layers rather than repeating configuration.
