# Conversation group index

See [Shared parameters](../common/parameters.md) for common flags and [Scope](../common/scope.md) for account confirmation.
This page lists business parameters and specialized differences only. See the [entry-point table](../common/exit-codes.md) for exit codes.

Cloud conversations cover queries and read-only diagnosis. Use [Resources](../resources/index.md) for STAROps configuration changes. Run one [preflight check](../checks.md) first; conversation commands do not implicitly repeat plugin checks. See [common.md](../common.md) for parameters/output. This group checks starops/sts and is unnecessary for public knowledge or resource changes.

| Document | When to read |
| --- | --- |
| [chat.md](chat.md) | Create/start/continue, models, uploads, current results; full create-thread/create-chat/get-thread-data workflow; Skill/attachment syntax |
| [question-format.md](question-format.md) | Format conversation/Mission goals when the user specifies no format |
| [manage.md](manage.md) | Query, rename, delete threads |
| [control.md](control.md) | Confirmation, reconnect, stop, local exit |
| [background.md](background.md) | Background execution, result checks, intervals/timeouts |

A conversation with no employee name uses the default digital employee `apsara-ops`. This is a default target, not a permission grant or proof of cloud access; a saved thread always keeps its own employee. Pass `--employee` (or `--name`/`--digital-employee-name`) to override. To use another employee, [list employees](../resources/employees.md#list-digital-employees) in the confirmed account/region and pass the returned name.

## Command navigation

| Command | Purpose | When to use |
| --- | --- | --- |
| `list-models` | Local model and effort registry | No account or preflight needed; see [Model selection](../common/models.md) |
| `chat`, `create-thread`, `create-chat` | Create/start/continue conversations | chat for natural language; create-chat for native message structure. See [chat.md](chat.md) |
| `upload` | Upload specified local attachments | Upload only; use chat --file to upload and chat |
| `history`, `get-thread-data` | Read records | history for complete pagination/card recovery; get-thread-data for one page |
| `get-thread`, `list-threads`, `update-thread`, `delete-thread` | Query/rename/delete threads | Model inspection or thread management; see [manage.md](manage.md) |
| `reconnect`, `interact`, `stop` | Restore output, confirm, stop | Control existing threads; see [control.md](control.md) |
| `list-artifacts`, `get-artifact`, `get-artifact-download-url`, `create-artifact-upload-token` | Artifacts and transfer credentials | See [Artifacts](../resources/artifacts.md) |

## Related scenarios: choose as needed

For recurring diagnosis read [One-time goal to Mission](../scenarios/diagnosis-to-mission.md); for prevention after alerts read [Alert prevention](../scenarios/alert-prevention.md). Simple chat/history/reconnect/stop uses group documents directly. See [Scenarios](../scenarios/index.md) for other combinations.

Commands: upload; chat/history/reconnect/interact/stop (conversation actions); create-chat (native messages using streaming/control); create-thread/get-thread/list-threads/update-thread/delete-thread/get-thread-data (generic APIs). Every command supports --help.

complete=true, exit 0, or partial text alone does not prove diagnosis success. Inspect status, answer, and error. get-thread-data reads one page; fully paginated history can recover current cards; reconnect restores streams. Free-text responses to other card types remain unsupported; see control.md.
Read [Artifacts](../resources/artifacts.md) for conversation files. This group also provides list-artifacts/get-artifact/get-artifact-download-url.
