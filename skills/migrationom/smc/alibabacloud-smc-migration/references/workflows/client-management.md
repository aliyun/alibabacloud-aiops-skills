## Workflow: Client Management

Trigger phrases: check client / start client / stop client / restart client / view logs / uninstall client / client status / client logs

Used to manage the SMC client on the source server, supporting diagnosis and repair of client issues. Automatic remote mode is available when the current Agent runs on Linux/macOS and the remote source is Linux.

**Execution modes**:

- **Remote mode** (Linux/macOS Agent + Linux source): connects through the reusable Registry `connection_id`
- **Local mode**: manages the local SMC client; add the `"mode":"local"` parameter to all commands, no SSH connection info required
- **Windows Agent or Windows remote source**: remote SSH client management is unsupported; do not request a password or try direct SSH. Guide the user to perform the required client action manually on the source server. Local management on the current machine remains supported.

### Command Reference

| Operation       | Command               | Description                    |
| --------------- | --------------------- | ------------------------------ |
| Check status    | `check_client_status` | Check if the client is running |
| Start client    | `start_client`        | Start the installed SMC client |
| Stop client     | `stop_client`         | Stop the installed SMC client  |
| Restart client  | `restart_client`      | Stop then start                |
| Diagnose logs   | `diagnose_client_logs`| Locate the real main log, isolate the last run, and route auxiliary logs |
| View logs       | `view_client_logs`    | Targeted follow-up view after structured diagnosis |
| Uninstall client| `uninstall_client`    | Completely remove the client ⚠️ |

### Typical Scenarios

**Scenario 1: Migration source shows offline (remote)**

```bash
# Step 1: Check client status
<posix_smc_launcher> check_client_status '{"connection_id":"<source_record_id>"}'

# If it returns STOPPED, start the client
<posix_smc_launcher> start_client '{"connection_id":"<source_record_id>","locked_language":"zh-CN"}'

# On success, follow next_operation with the exact Registry SourceId
<posix_smc_launcher> wait_source '{"source_id":"s-xxx","recovery_mode":true,"desired_states":["Available","Online"],"timeout":180,"interval":15}'

# If it returns NOT_FOUND, the client is not installed and the migration source needs to be re-imported
```

**Scenario 1b: Local client management**

```bash
# Check local client status
<posix_smc_launcher> check_client_status '{"mode":"local"}'

# Start local client
<posix_smc_launcher> start_client '{"mode":"local","locked_language":"zh-CN"}'

```

After a successful `start_client` or `restart_client`, immediately follow its structured
`next_operation`. Call `wait_source` once with the exact `source_id` already bound in Migration
Registry and the returned bounded-wait arguments, including `recovery_mode:true`. This recovery
route supports a local source and returns through Registry to the saved stage instead of restarting
Stage 2. It does not change the import identity rule: a newly imported local source is resolved by
`get_local_source_id`. Never add raw sleep/timeout, shell chaining, loops, or repeated
`get_source_detail` polling around a client start.

Use a host-tool timeout of at least 90 seconds for `restart_client`. If `start_client` or
`restart_client` times out at the host layer or returns no valid launcher JSON, call
`check_client_status` exactly once. A `RUNNING` result follows the same recovery-mode
`wait_source`; any other result is reported without raw polling.

For error recovery, call `restart_client` with `restart_reason:"source_recovery"` (the default).
Before creating a confirmation, the launcher owns one status preflight. `RUNNING` returns the
terminal `CLIENT_RESTART_NOT_REQUIRED` no-op and forbids a restart; `NOT_FOUND`, `UNINSTALLED`,
`UNKNOWN`, or `ERROR` fail closed. Only `STOPPED` may reach the recovery confirmation. Use
`restart_reason:"explicit_user_request"` only when the user's latest message explicitly asks to
restart a running client; never use it to bypass an API/source-state recovery precondition.

On Linux, client management supports both the current versioned
`go2aliyun_client*/go2aliyun_client` layout and the legacy `/smc/smc_daemon` entry. A missing legacy
daemon path alone is not evidence that the client must be reinstalled.

If an explicitly confirmed local reinstall is required while a formal migration is in Stage 5 (or
Stage 6 with `return_stage:5`), invoke `import_local_source` with the same Registry `connection_id`.
Controlled code binds the install to the record's existing `SourceId`; never omit the connection or
register a new source and assume the old job will follow it.

After reinstall, `get_local_source_id` with that same connection performs a read-only identity
check in Stage 5/6: it must equal the existing Registry SourceId, never rewrite the stage, and routes
next to `check_client_status`. A mismatch stops recovery.

**Scenario 2: Troubleshooting client errors**

Load `client-log-diagnosis.md`; it owns the single canonical remote/local
`diagnose_client_logs` examples and evidence routing.

The command must select `go2aliyun_client_YYYY-MM-DD.log` before falling back to `go2aliyun_client.out`, isolate the final run from the last version marker, and return the lifecycle stage plus auxiliary-log routing. The log entry `Import Source Server [s-xxx] Successfully!` indicates successful registration only for that run.

For targeted raw follow-up, `view_client_logs` limits each file to 12 KiB and all returned logs to 64 KiB. If `truncated:true`, report `truncated_files` and `omitted_files`; do not treat omitted raw text as proof that no error exists.

If remote access fails, switch from `ssh_remote` to `manual_user_execution` and render the
code-owned Stage 6 `diagnose_client_logs.message`. First ask the user to run the trusted launcher on
the source and return its complete JSON. Only when the launcher is unavailable there, request the
complete `Logs` directory and diagnose it through `diagnose_client_logs` with `mode:"local"` and
`logs_path`.

**Scenario 3: Client is abnormal and needs reinstallation**

```bash
# First uninstall the old client (remote)
<posix_smc_launcher> uninstall_client '{"connection_id":"<source_record_id>","locked_language":"zh-CN"}'

# Or uninstall the local client
<posix_smc_launcher> uninstall_client '{"mode":"local","locked_language":"zh-CN"}'

# Then re-import: a Linux/macOS Agent may SSH to a Linux source; either Windows boundary uses generate_import_script
```

`start_client`, `stop_client`, `restart_client`, and `uninstall_client` own their confirmation
boundary in the launcher. Call the selected command once without an Assistant-authored prompt,
render its terminal `message` verbatim, and stop. Only the exact reply from a later user message may
be added to the unchanged arguments through the consumed one-shot args file named by the command
card. `uninstall_client` completely removes the SMC client, and the associated migration source will
show as offline in the console.

After confirmed execution, the launcher also owns the localized atomic result. Render a terminal
result verbatim. Successful `start_client` and `restart_client` are intentionally nonterminal only
when they return `next_operation:"wait_source"`; immediately perform that single bounded
continuation instead of showing or rewriting the intermediate operation result.

On a Linux/macOS Agent with a Linux source, if `connection_status` reports `credential_missing`, ask for the current password, update the connection through the consumed one-time `connection_save` args file, then retry with the same `connection_id`. When the Agent or remote source is Windows, use the manual workflow. A `manual` connection cannot run client-management commands; guide the user to perform the action manually on the source server.
