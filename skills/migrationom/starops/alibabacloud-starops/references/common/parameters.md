# Shared parameters and help

## Scope

See [Scope](scope.md) for cloud accounts and regions. Public knowledge and practices do not read cloud configuration.

## Steps

```bash
python3 scripts/starops.py --help
python3 scripts/starops.py <group> --help
python3 scripts/starops.py <group> <command> --help
```

- Business parameters retain CLI flag names (such as `--name` and `--mcp-service-name`). See command `--help` for values: booleans use `true`/`false`; objects and arrays use JSON.
  Alternatively, supply a JSON object through `--input-file <F>` using rawName keys from help, such as `mcpServiceName`.
  For multiline plans or Skill content, prefer a non-sensitive JSON file. JSON `\n` must parse as real newlines;
  read it back after writing and ensure `\\n` is not saved as literal content.
- `--timeout <SECONDS>` overrides the ordinary call timeout (30 seconds by default). Conversation streams wait 1800 seconds by default; see the conversation documents.
- Switches such as `--json`, `--help`, and `-h` take no value;
  any valued form, including `--json=false`, `--help=true`, `--enable-bash=false`, or `--refresh=x`, is rejected before execution (exit 2).
  Omit the switch to disable it;
  business boolean parameters that take values still accept forms such as `--enable=false`.
- The wrapper rejects identity, endpoint, and debug overrides such as `--endpoint`, `--api-version`, `--user-agent`, `--cli-dry-run`, and `--log-level`. CMS notifications use 2024-03-30. STAROps parameters come from local plugin metadata; users cannot override the API version.
- Knowledge and practices require no profile/region or cloud account check.
- Classify help failures first: command_unavailable means the CLI explicitly does not recognize the API;
  metadata_timeout means the read timed out; metadata_failed means help execution failed; metadata_unavailable means the help structure is unreadable;
  metadata_truncated means help is still truncated;
  parameter_flag_unavailable means a parameter flag is missing.
  Help comes from installed local plugin metadata, not an online documentation request;
  do not guess failed API parameters from old tables.
  Handle help failures according to their specific category;
  before combined writes, verify the commands actually needed. The Agent decides how to handle failures from their causes.

## Results

### Shared flags

| Parameter | Type | Description |
| --- | --- | --- |
| `--json` | Switch | Return the same result as JSON; conversations use event streams |
| `--timeout` | Positive integer seconds | Ordinary calls default to 30 seconds; conversations to 1800 seconds. See help for specialized actions |
| `--input-file` | JSON file | Supply business parameters using rawName keys |
| `--current-file` / `--changes-file` | JSON file | Only for updates that support merging; see [Merging](configuration.md) |
| `--credentials-file` | File path | For commands supporting sensitive input; see [Credentials](credentials.md) |

Account and region parameters are defined only in [Scope](scope.md). Command parameter tables list business parameters or command-specific differences.

## Limits and failure handling

Correct parameter or help failures by the category described in the steps. See [Exit codes](exit-codes.md) for returned statuses.
