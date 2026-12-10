# Launcher Core Contract
For a first command other than direct `prepare_smc_request` or a typed continuation, read this complete core once, then read the exact `references/commands/<command>.md` card and run it next; never pre-read future cards. The request entry and `initialize_migration_context` are already callable from the direct contract in `SKILL.md`; do not read this file or their generated cards first.
Launcher selection is text substitution only: do not read, list, stat, test, probe, or otherwise inspect a wrapper; bootstrap performs integrity and executable checks. Do not read the card index, a workflow, or another card to construct a known command.
## POSIX launcher selection

<!-- BEGIN GENERATED POSIX LAUNCHER CONTRACT -->
| Trusted runtime identity | Required POSIX argv prefix | Failure behavior |
|---|---|---|
| `smcclaw` | `<absolute_skill_root>/scripts/<smc.sh|registry.sh>` | The absolute wrapper is token 1. Reject `bash`, `sh`, `cd`, `env`, or another carrier. |
| `openclaw` | `bash <absolute_skill_root>/scripts/<smc.sh|registry.sh>` | This is the only branch that permits the `bash` adapter. |
| other / unverified | `<absolute_skill_root>/scripts/<smc.sh|registry.sh>` when executable | Permit only the safe absolute wrapper directly. If it is not executable, stop with `wrapper_not_executable`; never guess a carrier. This branch is not a verified scheduler identity. |

Before constructing any POSIX command, resolve exactly one symbolic launcher:

```text
<posix_smc_launcher>      = selected argv prefix for smc.sh
<posix_registry_launcher> = selected argv prefix for registry.sh
```

Every workflow command substitutes one of those complete prefixes. On trusted SMCClaw, for example:

```text
/opt/smcclaw/lib/skills/alibabacloud-smc-migration/scripts/registry.sh registry_list '{}'
/opt/smcclaw/lib/skills/alibabacloud-smc-migration/scripts/smc.sh detect_credentials '{}'
```

If either installed wrapper has any group/world write bit (`mode & 0o022 != 0`), stop with
`wrapper_permissions_unsafe`. Never insert a carrier to bypass missing execute bits or unsafe package permissions.
Never append shell operators, pipes, or redirection such as `2>/dev/null`; inspect the launcher's JSON result envelope instead.
<!-- END GENERATED POSIX LAUNCHER CONTRACT -->

## Platform execution

- POSIX: `<posix_smc_launcher> <command> '<json_args>'` or `<posix_registry_launcher> <command> '<json_args>'`.
- Windows: execute the absolute installed `smc.cmd` or `registry.cmd` directly with
  `--args-file <trusted_workspace>\<command>_<unique_id>.json`.
- A Windows args file is ordinary, private, operation-specific, and consumed after one read.
  Write and verify it, then execute the trusted wrapper as the very next action.
- Never use device names, shared `args.json`, chaining, redirection, `cmd /c`, or
  `powershell -Command`.
- Only version-2 `monitor_tick` may reuse its code-generated `monitor_tick_<job_id>_<phase>_<sha256>.json` through
  `--monitor-args-file`. Every other args file is one-shot.
- CLI stdout/stderr use UTF-8, including isolated Windows Python. Exit `0` means complete JSON delivery, not operation success. Inspect `ok`, `error_code`, `message`, and `fatal`; handled errors use `ok:false`, `fatal:false`, and exit `0`.
- Nonzero is reserved for trusted args-file security, launcher/bootstrap, Registry integrity, invalid result-contract, and system-level fatal failures.

## Universal safety boundary

Only registered SMC/Registry cards are executable. Never call Python implementations directly or
run raw shell, PowerShell, SSH, download, probe, wait, or package-manager commands. Sensitive
parameters require the card's args-file form. If no card exists, use the supported manual path.
