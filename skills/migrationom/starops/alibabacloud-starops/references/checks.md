# Preflight checks (check)

Run one independent preflight check before cloud operations (conversations, missions, resources/configuration, notifications, satellited installation/binding). Knowledge and practices **need no checks**, do not load this document, and are not blocked by account/plugin checks.

For satellited, **local actions (check/status/start/stop/restart) check only the local client**, require no profile/region, and call no aliyun/STS. **Only install/bind check cloud CLI/plugins/credentials** and machine/binding prerequisites.

## check

### Scope

Run a read-only preflight check for the selected group, optionally checking one command's help.

### Steps

1. Choose the group for the action. Skip checks for knowledge/practices; check local prerequisites only for local satellited actions.
2. Run the command below. Use status, checks, scope, and sources to decide whether to continue.
3. For cloud workflows, follow [Scope confirmation and reuse](common/scope.md#steps). Local actions do not read cloud scope.
4. On failure, correct the environment using returned suggestions, then rerun the relevant check.

#### Example

```bash
python3 scripts/starops.py check --group resources --command list-digital-employees
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--group` | Yes | String | `resources`, `conversations`, `missions`, `notifications`, `satellited`; knowledge/practices need no checks |
| `--command` | No | String | Additional read-only command-help check; omission checks group prerequisites only. Use the corresponding `--group` for notifications/satellited subgroups |
| `--profile` / `--region` | No | String | Cloud groups resolve through [Scope](common/scope.md); local actions do not read these settings |
| `--json` | No | Switch | Emit the same result as JSON; takes no value |

### Results

- See the [check output schema](schemas/check-output.schema.json) for structure and statuses, including cloud, local, skipped, and failed results.
  Read top-level status, then individual checks and actual scope;
  errors may return before group or scope is produced. Use returned errors/checks; do not guess scope.
  Results include only versions, supported lists, and necessary identity information, never raw authentication or secrets;
  credential failures report fixed safe categories, error/status codes, requestId, and suggestions.
  The schema verifies structure, not the preflight check itself.
- Unknown is never reported as passed: proceed only when `status=ok` and each `checks` item is ok.
- Passed cloud checks verify the required service/STS capability through product and command `--help` and the wrapped STS identity, plus the CLI version and any installed service/STS plugins that report readable versions. An absent plugin entry is not itself a failure: service/STS commands may be built into the CLI, so availability comes from the help and identity checks, not from the plugin list. Business endpoint reachability/region support and target business permissions remain unverified; the first business call can still fail with an endpoint or permission error. Stop and report such failures instead of switching scope or retrying another region/endpoint.
- Versions and API support come from the current check output. A developer machine's version is not an official minimum.
- install/bind report machine_environment ok only when platform and curl requirements pass. mode, token, expect-account, and gateway reachability remain `unverified` for the specific target-machine operation.
- Local check verifies client presence and environment only, not service status. No separate version command exists, so `version=null` and version remains unverified. Later `status -json` may report a client-provided version separately; this does not extend check scope or verify cloud online state/extension usability.
- See Exit codes and recheck timing below.

### Limits and failure handling

- Checks are read-only: no business requests or cloud writes. `check --help`, `resources satellited <ACTION> --help`, and command `--help` display help only, without credential checks, installation, or service actions.
- install/bind validate `--mode`, `--token-file`, `--expect-account`, and installation identity on the target machine. This check neither replaces validation nor selects an identity.
  `resources satellited check` reports environment information;
  use top-level `check --group satellited` to assess prerequisites through status and individual checks. See [satellited check](resources/satellites.md#satellited-check).
- Business scripts do not run these checks automatically. Parameter validation, mechanical merging, credential files/tokens, and other prerequisites still follow each API's requirements.

## Check contents and result interpretation

The relevant service plugin is cms for notifications and starops for other cloud groups; credential checks always use sts. A group's capability may be delivered by an installed plugin or by the CLI's built-in commands, so the plugin list is inspected for the versions of installed plugins, not as a hard install requirement.

`--command <C>` maps to the actual APIs: `chat` → `create-thread`/`create-chat`; `reconnect`/`interact`/`stop` → `create-chat`; `history` → `get-thread-data`; `missions result` → `list-tasks`; **`upload` → `create-artifact-upload-token`**.

Local satellited actions (or no `--command`) run local checks only. `--command install|bind` uses cloud checks: profile resolves through the scope chain; region defaults to cn-beijing unless an explicit valid region is given.

Cloud group checks:

| Check | Source | Pass condition |
| --- | --- | --- |
| CLI version | `aliyun version` | Readable version number |
| Installed plugin versions | `aliyun plugin list` | For each relevant service/sts plugin that is listed, a readable version; an absent plugin is not a failure (built-in commands are verified by the checks below), and a listed plugin with an unreadable version is `plugin_version_unknown` / exit 2 |
| API version support | Product/command `--help --cli-output json` | Readable selectedVersion/supportedVersions; notifications selectedVersion must equal 2024-03-30 and be supported |
| Command parameter help | Machine-readable help for the same command | Parameter definitions available; timeout/unavailable help returns an environment condition |
| Credentials | Internally wrapped `sts GetCallerIdentity` | Nonempty STS identity fields: numeric-string AccountId, Arn starting with acs:, IdentityType (Account/RAMUser/AssumedRoleUser), RequestId |

Local satellited actions:

| Check | Source | Pass condition |
| --- | --- | --- |
| Client presence | Local PATH and known installation paths | satellited executable found; absence is an environment condition (exit 5) |
| Machine environment | OS/architecture/current user/root/sudo availability | Supported Linux/Darwin and x86_64/amd64/arm64/aarch64 only; user/root/sudo reported accurately without selecting identity |

## Exit codes and recheck timing

- See the [complete table](common/exit-codes.md) for exit codes and version/credential/help mappings. Handle failed checks using checks and condition.
- Independent check plugin_version_unknown, api_version_unknown, api_version_unsupported, and real credential failures return `failed / 2`;
  command parameter-help conditions return `condition_required / 5`.
  These are different branches, not all missing-environment cases. See [common.md](common.md) for other categories.
- Run once before starting a cloud workflow. Later calls in that workflow do not repeat the full check.
- Recheck after the user changes defaults.json or the CLI current profile. See [Scope](common/scope.md) for confirmation.
- With unchanged profile, region, authentication, and CLI/plugins, resources, conversations, and missions share the workflow's passed STAROps check. Read new command --help without repeating STS for each command.
- Recheck after scope/authentication/CLI/plugin changes or authentication failure. When changing employees, verify existence and permissions; the name change alone does not require another identity check.
- Add notifications checks when CMS is newly involved. STAROps checks do not verify CMS prerequisites.
- Do not write after a failed check. A passed check never authorizes scope switching, replaces confirmation, or justifies probing writes; endpoint/permission failures on business calls stop and report. Scripts do not switch identity or install/update/retry automatically. Give the user the cause and suggestions; installation/renewal uses secure user-side entry points. Rerun check after resolution.
