# Credential Configuration

This Skill uses **SMC Activation Tokens (AccessToken)** for authentication. Run `detect_credentials '{}'` before API operations; when credentials are missing, ask for the token ID and code and configure them through a consumed one-time parameter file.

## Configure Credentials

Never place the token ID or code in a launcher argument, scheduler payload, process command line, or
chat-visible command. Use the current Agent's trusted file-write capability to write this JSON once
to the exact file `configure_credentials_args.json` in its verified private workspace:

```json
{"access_token_id":"<user-provided token id>","access_token_code":"<user-provided token code>"}
```

Then invoke only the matching launcher form:

```bash
<posix_smc_launcher> configure_credentials --args-file <trusted_workspace>/configure_credentials_args.json
```

```text
scripts\smc.cmd configure_credentials --args-file <trusted_workspace>\configure_credentials_args.json
```

The path must be absolute. SMCClaw and OpenClaw default to their own private `workspace`
directories; another Agent must provision `SMC_CONNECTION_ARGS_DIR` as its verified private
workspace. The launcher changes the file mode to owner-only where supported and deletes the
one-time file before configuring credentials. Inline sensitive JSON is rejected.

The command creates the credential file automatically. Linux/macOS uses `~/.smc/credentials.json`;
Windows uses `%USERPROFILE%\.smc\credentials.json`.

## Obtaining an Activation Token

Activation tokens can be created via the **SMC Console**: [https://smcnext.console.aliyun.com](https://smcnext.console.aliyun.com) → Import Migration Source → Generate Activation Token.

After creation, provide the token ID and code to continue.

## Check Credential Status

```bash
<posix_smc_launcher> detect_credentials '{}'
```

When `method` is `access_token`, continue. Otherwise request a complete token and run `configure_credentials`.

## Prerequisites Checklist

Confirm the following before performing migration operations:

1. Credentials are configured (`detect_credentials` returns `method == "access_token"`)
2. An online migration source exists (if not, install the SMC client on the source server to register a migration source; the Agent completes this automatically via the Import Source workflow)

## Log Location

- Linux/macOS: `~/.smc/logs/smc-migration.log`
- Windows: `%USERPROFILE%\.smc\logs\smc-migration.log`

File logging at DEBUG level / console at INFO level. When logs become too large, they can be safely deleted and the system will automatically recreate them.

## Runtime environment and permissions

Only set overrides in a trusted launcher environment. Use owner-only directories (0700) and
files (0600), or equivalent Windows ACLs. Keep the same paths across migration turns.

| Variable | Scope and precedence |
|---|---|
| `SMC_ACCESS_TOKEN_ID`, `SMC_ACCESS_TOKEN_CODE` | A complete pair supplies SMC activation credentials before the fallback `~/.smc/credentials.json`. Do not put values in chat, logs or shell history. |
| `SMC_SECRET_DIR` | Overrides encrypted connection storage. Defaults to `/var/lib/smcclaw/secrets` for Linux root, `%LOCALAPPDATA%/SMCClaw/secrets` on Windows when available, otherwise `~/.smc/secrets`. |
| `SMC_CONFIRMATION_DIR` | Overrides `~/.smc/confirmation_challenges` for pending, single-use replies. Never share this directory across users. |
| `SMC_REGISTRY_PATH` | Overrides the Registry file `~/.smc/migration_registry.json`. Protect its parent and lock files too. |
| `SMC_BOOTSTRAP_FORCE_VENV` | Setting `1` forces the isolated runtime even if the current interpreter is eligible. Otherwise the launcher selects the runtime. |

SSH uses OpenSSH trust on first use. Provision verified host keys in the launcher's
`known_hosts` before connecting when possible. A changed key blocks the connection.
Verify the fingerprint independently before updating the trusted entry.
