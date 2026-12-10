# `prepare_migration_entry` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Detect the initial migration language and select the read-only Registry entry route in one call
- Parameters: `request_text:string* (sensitive)`
- Safety: mutates=no; destructive=no; confirmation=none; cloud_effect=none; registry_effect=read; availability=available
- Example args: `--args-file <trusted_workspace>/prepare_migration_entry_request-1.json`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- Put only the first migration request under the exact `request_text` key in a private consumed one-shot args file; inline JSON and every other key are forbidden.
- This one read-only command owns language detection and the first Registry operation. On its normal path, never call detect_language or registry_list separately, in parallel, or afterward.
- Use the literal filename `prepare_migration_entry_request-1.json` (or the same pattern with a different literal counter). Never generate a filename with `$()`, backticks, an environment variable, a shell expression, or another command.
- Do not read, list, stat, test, probe, or otherwise inspect the selected wrapper. Write the args file and execute the wrapper directly; its bootstrap owns integrity and executable checks.
- Before this result, never search, enumerate, or discover Skill files and never read the launcher core or command index. A nonterminal result returns the exact `entry_route.next_reference`; read only that file next without a filesystem search.
- Read this card exactly once, create exactly one uniquely named args file exactly once, then immediately run the selected SMC wrapper exactly once. Never reread this card or rewrite/recreate that file. Any ok result exhausts this command; only one handled validation error permits one sequential retry with corrected arguments and a new one-shot args file.
- Use `prompt_instruction` for every later Agent prompt. When `entry_route.reply_required:true`, render `message` verbatim and stop; otherwise follow `entry_route.next_action` without asking the user to continue.
- An approval request, non-JSON result, Registry integrity failure, or second handled failure stops immediately without an alternate launcher path.

## Initial launcher core

| Trusted runtime identity | Required entry argv prefix | Failure behavior |
|---|---|---|
| `smcclaw` | `<absolute_skill_root>/scripts/smc.sh` | The absolute wrapper is token 1; reject any carrier. |
| `openclaw` | `bash <absolute_skill_root>/scripts/smc.sh` | This is the only permitted `bash` adapter. |
| other / unverified | `<absolute_skill_root>/scripts/smc.sh` when executable | Otherwise stop with `wrapper_not_executable`; never guess a carrier. |

Resolve `<posix_smc_launcher>` from this table by text substitution only. Never read,
list, stat, test, probe, or otherwise inspect the wrapper; bootstrap owns regular-file,
symlink, execute-bit, and `mode & 0o022` validation.

- POSIX: execute `<posix_smc_launcher> prepare_migration_entry --args-file <trusted_workspace>/prepare_migration_entry_request-1.json`.
- Windows: directly execute the absolute installed `smc.cmd` with the same `--args-file`; never add `cmd /c`, PowerShell, a directory change, chaining, or redirection.
- Exit `0` means complete JSON delivery, not business success; inspect top-level `ok`, `error_code`, `message`, and `fatal`.
