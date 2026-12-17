## Workflow: Import Source

Trigger phrases: import source / register source / add server / migrate this machine / migrate current system

This workflow completes migration source registration by using an activation token created by the user in the SMC Console and installing the SMC client. Two modes are supported:

- **Local migration**: Register the machine currently running SMC as a migration source (no SSH required)
- **Remote migration**: Register a remote server as a migration source — via SSH from a Linux/macOS Agent when the remote source is Linux and reachable, or via a unified import script when either side is Windows / SSH is unavailable

> **Mandatory subflow read gate**: Read this entire file immediately before any
> `prepare_migration_plan`, `import_local_source`, `import_source_via_ssh`, `generate_import_script`,
> `get_local_source_id`, or `wait_source` call. Reading only `SKILL.md` or a Stage reference does
> not satisfy this gate. The sole exception is a later manual-import SourceId reply: execute the
> stored `initialize_migration_context.next_step.continuations.provided.next_step` directly, without
> another Read or command discovery operation.

For every POSIX example below, substitute the complete `<posix_smc_launcher>` or
`<posix_registry_launcher>` prefix selected by the generated launcher contract in
`references/command-reference.md`. On trusted SMCClaw the absolute `.sh` wrapper must be token 1;
never prepend `bash`, `sh`, `cd`, `env`, or another carrier.

`prepare_migration_plan` completes the Stage 1 checkpoint before using this subflow. On the atomic
fallback, complete it explicitly before any import command. Import, source-ID resolution, and
`analyze_source` remain Stage 2 operations and reject an incomplete Stage 1.

Local and SSH installation confirmations cover the effective activation token. If it changes,
the launcher returns a new confirmation instead of installing. Render that message and wait
for the new exact reply. Manual import prompts for the token on the source machine.

## Contents

- [Step 0 — Choose Migration Mode](#step-0--choose-migration-mode)
- [Local Import Workflow](#local-import-workflow)
- [Remote Import Workflow](#remote-import-workflow)

### Step 0 — Choose Migration Mode

Ask the user: **Do you want to migrate the current machine or another remote server?**

**Fixed import mode question template** — Read the [localized template](../../assets/import-mode.txt). For each `{{L:zh-CN¦en-US}}` token, select the side matching `locked_language` and show only that text.

- **Current machine** → Local import workflow (Step 1L)
- **Remote server** → Remote import workflow (Step 1R)

> **Source lookup intent (avoid the wrong-source bug)**: how to resolve the registered `SourceId` after import depends on intent.
> - **Current machine (local)** → read `status.last_source_id` from the local SMC client `client_data` via `get_local_source_id`. Never full-scan `list_sources` and guess by hostname — it cannot tell this machine's source from others.
> - **Remote server over SSH** → use connection-bound `wait_source` to read
>   `status.last_source_id` from that target server's SMC client `client_data`, then query only that
>   exact SourceId.
> - **Remote server by manual script** → require the exact SourceId from the source-side
>   `Import Source Server [s-...] Successfully!` line, then add it as `manual_source_id` to the
>   initializer's stored `prepare_migration_plan` continuation. Do not call `wait_source` directly.
> - Never identify a remote source by choosing the latest source under an activation token or by
>   guessing from hostname/IP; concurrent registrations make both unsafe.

---

### Local Import Workflow

**Step 1L — Detect Local Environment**

```bash
<posix_smc_launcher> detect_platform '{}'
```

Verify the returned results:

- `is_privileged` must be `true` (Linux requires root, Windows requires Administrator)
- `smc_client_installed` checks whether the client is already installed
- If privileges are insufficient, prompt the user to re-run with root/Administrator privileges

Persist the current-machine access path before import:

```bash
<posix_registry_launcher> connection_save '{"id":"<record_id>","method":"local","os_type":"<linux|windows>"}'
```

Keep this non-terminal save silent. Later local analysis and client-management commands may use
this `connection_id`; the launcher automatically selects `mode:"local"`.

**Step 2L — Resolve Access Token State**

Use the Stage 1 `detect_credentials` result as the sole authority. When `method` is
`access_token`, state that the existing activation token will be reused and continue without asking
for it again. Otherwise ask the user to create an activation token via the
[SMC Console](https://smcnext.console.aliyun.com) (Import Migration Source → Generate Activation
Token) and provide the `AccessTokenId` and `AccessTokenCode`.

**Step 3L — Install Client and Register Locally**

Do not ask for install confirmation in Assistant prose. The bounded Stage 1–2 path calls
`prepare_migration_plan`, which owns the same code-generated confirmation. On the atomic fallback,
call read-only `prepare_source_import`. Output terminal `message` verbatim and end the turn.
Require `status:"confirmation_required"`; it confirms only that the prompt was generated.

```bash
<posix_smc_launcher> prepare_source_import '{"connection_id":"<record_id>","locked_language":"<zh-CN_or_en-US>"}'
```

Only the requested exact phrase in a later new user message is valid. Pass that message verbatim as
`confirmation_text` to exactly one `import_local_source` call. Never call `import_local_source`
without `confirmation_text` in this workflow; prior, generic, inferred, or Assistant-authored consent is invalid.

Linux/macOS launcher example:

```bash
<posix_smc_launcher> import_local_source '{"connection_id":"<record_id>","confirmation_text":"<exact_new_user_message>","locked_language":"<zh-CN_or_en-US>"}'
```

Windows Agent exec example: call the trusted wrapper directly by absolute path, or use relative `scripts\smc.cmd` only when the exec tool sets `cwd` to the skill root. Do **not** put `cd`, `;`, `&&`, `cmd /c`, or `powershell -Command` around the wrapper.

```powershell
<install>\lib\skills\alibabacloud-smc-migration\scripts\smc.cmd import_local_source --args-file <trusted_workspace>\import_local_source_<unique_id>.json
```

This command automatically: downloads the SMC client → extracts and installs → starts and registers as a migration source.

The Windows `import_local_source_<unique_id>.json` must contain
`{"connection_id":"<record_id>","confirmation_text":"<exact_new_user_message>","locked_language":"<zh-CN_or_en-US>"}`.
Both launchers reject `{}` or raw local mode with `connection_not_saved`; successful
`connection_save` is a code-level prerequisite, not only an Agent instruction. Credentials are
auto-loaded after the saved connection is verified.

> Use only the official installer. If SHA-256 verification fails, stop and obtain a reviewed Skill update. Do not substitute a mirror.

**Step 4L — Confirm Registration Success (local machine)**

Intent = current machine, so resolve the source ID **directly from the local SMC client's `client_data`** (`status.last_source_id`) via `get_local_source_id`. This precisely identifies *this machine*. Do **not** use `list_sources` to full-scan and guess by hostname (it cannot distinguish this machine's source from others), and do **not** build ad-hoc `sleep` / `Start-Sleep` / `timeout /t` / chained `list_sources` commands.

```bash
<posix_smc_launcher> get_local_source_id '{"connection_id":"<record_id>","timeout":120,"interval":5}'
```

Windows Agent exec example:

```powershell
<install>\lib\skills\alibabacloud-smc-migration\scripts\smc.cmd get_local_source_id --args-file <trusted_workspace>\get_local_source_id_<unique_id>.json
```

- **status `success`** → use the returned `SourceId` (from `client_data`, path Linux `/smc/go2aliyun_client*/client_data`, Windows `C:\smc\go2aliyun_client*\client_data`) and continue silently to Stage 2.
- **status `not_found`** → the client has not finished registering. Re-check `check_client_status` / `inspect_client`, then retry `get_local_source_id`.

> **Registry persistence**: A successful `get_local_source_id` automatically performs `registry_sync` with the new `source_id` and `status:"ready"`. Verify the returned `Registry.status` is `synced`; if it is `error`, repair through `registry_sync` via the launcher before continuing.
> It also binds `source_identity.origin:"local_client"` and returns
> `next_operation:"analyze_source"`. `get_local_source_id` rejects non-local connections, and
> `wait_source` rejects this local connection with
> `LOCAL_SOURCE_REQUIRES_GET_LOCAL_SOURCE_ID`.

Source registration success is not a user boundary in Guided Migration. Do not render a separate
source-ready template; continue in the same turn until Stage 2 returns its code-owned terminal
message. A later explicit source query uses that query's code-owned output rather than this flow.

**Step 5L — Safety Notice**

Warning: Local migration means the current machine is the source. During migration:

- Avoid making major system changes (installing/uninstalling software, modifying partitions, etc.)
- Ensure network stability throughout the migration
- Large file writes may affect synchronization efficiency

**Step 6L — Return to Guided Migration Stage 2 (Mandatory)**

After successful registration, this import subflow ends. Automatically return to
[Guided Migration Stage 2](stage-2-feasibility.md) with the resolved `SourceId` and the same Registry
record. Stage 2 owns source analysis, parameters, dynamic cost estimation, and its confirmation
checkpoint; Stage 3 later owns the single mode decision. Do not jump directly from this file to
task creation. Do not infer `auto_running` merely because import succeeded.

---

### Remote Import Workflow

Follow the current `inspect_migration_context` result first. If it offers manual import for
a Windows endpoint, handle that choice in Step 2R before collecting any further inputs.

**Step 1R — Resolve Access Token State**

Use the Stage 1 `detect_credentials` result as the sole authority. When `method` is
`access_token`, state that the existing activation token will be reused and continue without asking
for it again. Otherwise ask the user to create an activation token via the
[SMC Console](https://smcnext.console.aliyun.com) (Import Migration Source → Generate Activation
Token) and provide the `AccessTokenId` and `AccessTokenCode`.

When the user provides a new or replacement token, write it once to the exact
`configure_credentials_args.json` file in the current Agent's verified private workspace. Never
place sensitive token values in a launcher argument, scheduler payload, or chat-visible command.
Then call `configure_credentials` with the consumed one-time file:

```bash
<posix_smc_launcher> configure_credentials --args-file <trusted_workspace>/configure_credentials_args.json
```

The path must be absolute. The command deletes the one-time file before configuring credentials;
inline sensitive JSON is rejected.

**Step 2R — Determine Import Method**

On the normal guided path, use the `inspect_migration_context.system_infos` platform result and the
source OS collected by its fixed missing-information message. Do not call `detect_platform` again.

- **Current Agent runs on Windows** or **Remote source is Windows** → when
  `inspect_migration_context` rejects automatic SSH, render its code-owned unsupported
  `message` verbatim and stop. Do not request SSH credentials or run a separate SSH diagnosis.
  After an accepted manual-import reply, follow `next_step.continuations.provided.next_step`
  unchanged. Follow any remaining credential, platform or Registry choices before Step 3Rb.
- **Current Agent runs on Linux/macOS and the remote source is Linux** → ask the user whether SSH into the source server is reachable.

- **SSH available and reachable from the Linux/macOS Agent** → Step 3Ra (automatic import)
- **No SSH / SSH unreachable** → Step 3Rb (unified import script)

**Step 3Ra — SSH Automatic Import (Linux/macOS Agent + Linux Source)**

The normal Stage 1 path has already collected target region, source IP/hostname, source OS, SSH
username, port and authentication in one user reply. Execute only the returned
`initialize_migration_context` continuation. Combine its fixed arguments with those user fields;
apply `user:"root"` and `port:22` only when omitted. Password/key input uses one consumed file:
the JSON retains the fixed `"locked_language"` returned by inspection.

```bash
<posix_smc_launcher> initialize_migration_context --args-file <trusted_workspace>/initialize_migration_context_<unique_id>.json
```

The command atomically generates/reuses the stable Registry ID and saves the SSH connection, then
returns the executable `prepare_migration_plan` next step. Do not call `connection_save`,
`registry_upsert`, `detect_platform`, or `detect_credentials` around it. For private-key
authentication, `key_file` is the absolute path on the Agent machine.

If the user says this Linux/macOS Agent can already SSH to the Linux source without a password and
does not provide an explicit key path, do not inspect `~/.ssh`, enumerate candidate keys, or ask the
user to choose one. Invoke aggregate initialization inline with `auth_type:"default"`.
Controlled SSH then reuses normal OpenSSH identity resolution (`ssh-agent`, SSH config, and default
identity files) in non-interactive `BatchMode`. Only password/key connections require the consumed
args-file path above.

`connection_save` remains the atomic recovery command for later host, user, port or credential
corrections on an existing record; it is not part of normal Stage 1 initialization.

Do not ask for install confirmation in Assistant prose. The bounded Stage 1–2 path calls
`prepare_migration_plan`, which owns the same code-generated confirmation. On the atomic fallback,
call read-only `prepare_source_import` exactly as shown in Step 3L. Output terminal `message`
verbatim and end the turn.
Require `status:"confirmation_required"`; it confirms only that the prompt was generated.

Only the requested exact phrase in a later new user message is valid. On the normal path, execute
the returned `prepare_migration_plan` continuation exactly once. It owns SSH import, exact remote
SourceId reading, a controlled SSH diagnosis when that read fails, and at most one SourceId-only
retry. Do not call `connection_status`, `diagnose_ssh_connection`, or `wait_source` around it; do
not read their command cards; and do not replay the aggregate or reinstall the client after an
identity-read failure. Render its terminal `message` verbatim and obey only its explicit
`next_step`.

Only when `prepare_migration_plan` explicitly names the atomic SSH-import recovery route, pass the
later exact user message verbatim as `confirmation_text` to exactly one
`import_source_via_ssh` call. Never call it without `confirmation_text`; prior, generic, inferred,
or Assistant-authored consent is invalid.

Linux/macOS launcher example (token optional — auto-loaded from credentials when omitted):

```bash
<posix_smc_launcher> import_source_via_ssh '{"connection_id":"<record_id>","confirmation_text":"<exact_new_user_message>","locked_language":"<zh-CN_or_en-US>"}'
```

> Use only the official installer. If SHA-256 verification fails, stop and obtain a reviewed Skill update. Do not substitute a mirror.

All subsequent SSH-based commands use the same `connection_id`. Update host, user, port, password, or key path by calling `connection_save` again with the changed fields.

For a later code-named atomic recovery only, a failed SSH operation may route to
`diagnose_ssh_connection` with the same `connection_id` and literal `locked_language`. Render its
terminal `message` verbatim. When the user corrects host, user, port, or credentials, update the
same record and retry the named original operation once. The normal aggregate path never asks the
model to compose this diagnosis/retry sequence.

If the launcher returns `ssh_client_dependency_missing`, do not execute or suggest a raw package-manager command. Render the code-owned terminal diagnosis message verbatim; it offers the authorized system-management, saved-key, and manual-import boundaries.

On a code-named atomic import fallback, call connection-bound `wait_source` without a `source_id`.
It reads the exact `status.last_source_id` from the target server's SMC client `client_data`, then
waits for only that source to become available. If remote client data is unavailable, it fails
closed and never selects another account source. The normal aggregate already owns this operation;
do not duplicate it or use raw `sleep` / `timeout` commands.

**Step 3Rb — Unified Import Script (No SSH / SSH Unreachable — Linux and Windows)**

When SSH is unavailable/unreachable, the Agent runs on Windows, or the remote source is Windows, use the
**manual import script workflow**: the Agent generates a unified import script, the user runs it
manually on the source server, then sends back the exact SourceId printed in the successful import
line. The Agent confirms only that SourceId.

On the normal guided path, `inspect_migration_context` returns one executable
`initialize_migration_context` call. It contains a code-generated manual context ID, target region,
locked language and the Linux/Windows script platform. Execute it unchanged. The command atomically
creates the pending manual Registry record and returns the generated script; do not call
`connection_save`, `registry_upsert`, `detect_platform`, or `generate_import_script` around it.
The pending record intentionally has no SourceId, host, machine fingerprint, disk, CPU, memory or
source-region facts.

1. The initializer generates the script for the selected execution platform (`os_type` is `linux`
   or `windows`). The generated command prompts for the activation ID and code on the source; controlled
   code owns the complete user message. `generate_import_script` remains an internal atomic
   operation, not another normal-path Agent call.

2. Require `assistant_turn_terminal:true` and `message_contract.render:"verbatim_terminal"`. Render
   only the returned `message`, byte-for-byte, and end the turn. It already includes the exact
   generated command, privileges, success marker, and SourceId handoff. Do not add a preface,
   summary, credential reminder, or another operation.

> **⚠️ No-fabrication rule (the command MUST come from controlled code):** The command you
> present to the user MUST be the exact script embedded in the successful initializer's terminal
> `message`. Copy the whole message verbatim. NEVER hand-write, paraphrase, or reconstruct the
> download/install command from memory (for example, do not invent `smc_client.exe`, `--token-id`,
> `--token-code`, or ad-hoc download URLs). The generated command verifies the official installer
> and prompts for both activation values in the source terminal.

The launcher owns the complete localized manual-import `message`, including source label,
root/Administrator requirement, exact generated script, success marker and SourceId handoff. Do
not copy a documentation shape or fill any of these fields in model prose.
Do not replace the success marker with `Client started` or another client-process message. `Client started`
only means the process started; it does not prove that the source server was imported successfully.

> Use only the official installer. If SHA-256 verification fails, stop and obtain a reviewed Skill update. Do not substitute a mirror.

**Step 4R — Confirm Registration Success (exact SourceId only)**

After the user provides the exact SourceId from the successful source-side output, execute only
`initialize_migration_context.next_step.continuations.provided.next_step`: copy its fixed
`prepare_migration_plan` arguments and add the value as `manual_source_id`. Do not read a command
card or workflow, discover files, call `wait_source` directly, initialize another context, detect
the Agent platform, or repair Registry fields. `prepare_migration_plan` owns the Stage 1 checkpoint,
bounded exact-SourceId wait, Registry binding, cloud source-detail query, conservative analysis and
cost boundary in one launcher call.

- **Found** → the aggregate binds only the requested SourceId and continues silently to Step 6R.
- **Missing/invalid SourceId** → its code-owned terminal result asks for the exact success line; do not list or select account sources.
- **Not found/timeout** → render the aggregate's code-owned recovery message and obey only its declared next step; do not compose polling or retry another source.

> **Registry persistence**: the aggregate's internal successful `wait_source` performs
> `registry_sync` with the matched `source_id` and `status:"ready"` before source analysis.
> SSH confirmation binds `source_identity.origin:"remote_client"`; manual confirmation binds
> `source_identity.origin:"manual_user_report"`. Both return
> `next_operation:"analyze_source"`. If the record already has a different SourceId, Registry
> returns `SOURCE_IDENTITY_CONFLICT`, preserves the old value, and stops the workflow. Never retry
> with another source; independently verify identity before an explicit
> `registry_repair`.

**Step 5R — Security Cleanup (Optional, Use with Caution)**

Warning: **Access tokens are associated with imported migration sources. Disabling or deleting an access token will invalidate the associated migration sources.**

Only clean up access tokens in the following situations:

- Confirmed that the migration source has completed all migration jobs
- The migration source has been deleted and is no longer needed
- The access token is about to expire and will not be used again

To check or disable access tokens, direct the user to the [SMC Console](https://smcnext.console.aliyun.com) → Activation Tokens page.

**Step 6R — Return to Guided Migration Stage 2 (Mandatory)**

After successful registration, this import subflow ends. Automatically return to
[Guided Migration Stage 2](stage-2-feasibility.md) with the resolved `SourceId` and the same Registry
record. Stage 2 owns source analysis, parameters, dynamic cost estimation, and its confirmation
checkpoint; Stage 3 later owns the single mode decision. Do not jump directly from this file to
task creation. Do not infer `auto_running` merely because import succeeded.

For a `manual` connection, call `analyze_source` with only `connection_id`. Controlled code queries
the exact bound source and persists a source-capacity upper bound for conservative cost estimation.
Never ask the user to run `df`, `lsblk`, PowerShell disk queries, or another raw command. The upper
bound cannot authorize disk shrink; a requested shrink must stop until exact controlled usage
evidence becomes available.

> **Note**: Local and remote import have the same endpoint: Guided Migration Stage 2.
> “Automatically return” does not waive the pre-create cost and confirmation hard gate.
