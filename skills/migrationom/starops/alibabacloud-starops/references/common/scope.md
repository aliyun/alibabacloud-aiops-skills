# Account and region

## Scope

Cloud commands determine scope from profile (a locally configured account entry) and region.
Public knowledge and practices need no scope. Local satellited actions do not read cloud defaults.
Saved conversations retain their original context, with source thread_context. New defaults do not change their routing.

## Steps

1. At the start of a cloud workflow, run check as described in [Preflight checks](../checks.md). Read the actual scope and each field's source.
2. Reuse the same account and region if the user explicitly selected them or previously confirmed that scope.
3. For an unconfirmed, non-explicit scope, show the account, region, and field sources, then obtain explicit user confirmation before sending business commands.
   Before confirmation, only check and command --help are allowed. A successful check is not user confirmation.
   A general request to look something up does not select the default account. Flags added by the Agent do not constitute confirmation.
4. After confirmation, pass that profile and region explicitly to later commands in the workflow. Do not ask again for every command or switch accounts automatically.
   While profile, region, authentication, and CLI/plugins are unchanged, the confirmation stands;
   re-running check on this confirmed scope is routine and does not require asking again.
5. When scope changes, check again, show it, and obtain scope confirmation; a confirmation for one scope never covers another.
   Targeting a different instance (employee, thread, satellite) within the same confirmed scope needs no new STS check
   or account confirmation — only that instance's prerequisites and any destructive impact, which are object-specific
   and never carried across from another instance. For authentication or CLI/plugin changes, follow check's recheck rules.
6. If check fails, send no business commands in that scope, reads included,
   until the cause is repaired and check passes again. See the workflow guards in
   [Query, confirm, and verify](results.md#query-confirm-and-verify).
7. A user stop or pause halts all later operations in the workflow, including operations on other instances,
   until a new explicit resume instruction. The stop does not erase the previously selected/confirmed account and region:
   on resume, reuse the unchanged scope, recheck only existing scope/authentication/CLI change triggers,
   and revisit any destructive impact that actually changed — a stop alone never requires a redundant account confirmation.
   The stop never cancels earlier completed business results; report both separately per
   [Query, confirm, and verify](results.md#query-confirm-and-verify).

## Results

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--profile` | No | String | Account; omission uses the profile chain below. Result scope includes actual value and source |
| `--region` | No | String | Kept only when it is `cn-beijing` or `ap-southeast-1`; any other, blank, or omitted value resolves to `cn-beijing` |

Profile resolution order: explicit flag → `~/.starops/manage/defaults.json` → Aliyun CLI current profile. Missing profile fails; the account is never guessed. Sources are `explicit`, `saved_default`, and `cli_profile`.

Region is resolved only from the supplied `--region` value by one shared rule (`normalize_region`): a valid explicit value keeps source `explicit`, anything else (omitted, blank, whitespace, an unknown or non-string value, or a value staged in `defaults.json`/the CLI) resolves to `cn-beijing` with source `default_region`. Region is never inherited from `defaults.json` or the CLI `region_id`, and there is no per-command region whitelist. A fully explicit profile needs no routing-file read to supply a missing region.

defaults.json accepts only the non-sensitive profile field; a `region` key is tolerated but ignored, and any other key fails. Users create it; scripts only read it.
Example: `{"profile": "<PROFILE>"}`.
Other keys or invalid profile values prevent execution. Reading CLI configuration returns only the current profile name, never credentials or an inherited region.
STAROPS_HOME replaces the user home and changes the lookup base for both defaults.json and Aliyun CLI configuration.

## Limits and failure handling

Users configure authentication through a secure user-side entry point. Agents do not request passwords or tokens.
Local satellited check/status/start/stop/restart require no profile/region. install/bind use the same region rule: an explicit valid region is kept, otherwise cn-beijing; that actual region drives the download URL, gateway, and installer arguments.
If a saved conversation conflicts with explicit flags, follow [Conversation constraints](../conversations/chat.md). Do not switch to a default account automatically.
