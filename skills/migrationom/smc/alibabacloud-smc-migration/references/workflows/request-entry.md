## Workflow: SMC Request Entry

This is the only entry for a new SMC-domain request when no typed continuation is active. The
model selects the smallest semantic `request_kind`; `prepare_smc_request` validates evidence and delegates
to the capability below. It does not create a workflow stage or persist a second state machine.

## Routing priority

| Evidence | `request_kind` | Code-owned destination |
|---|---|---|
| Exact error code, explicit current-task failure, stuck/slow progress, client log, or error screenshot | `troubleshooting` | `prepare_diagnosis` |
| General product, pricing, compatibility, domain/port, migration duration/speed, or how-to question | `faq` | `answer_smc_faq` |
| Start, import, configure, or continue a migration | `migration` | `inspect_migration_context` |
| Local migration records, migration history, or Migration Registry | `history` | Read-only `registry_list` with the detected language; terminal history message |
| Current task progress or state | `status` | Status-query workflow |
| Download a delivered completion report | `report_export` | Stage 7 attachment from the current conversation. Use `report_format:"txt"` for plain text, otherwise Markdown. |
| Start, stop, restart, inspect, or uninstall the client | `client_management` | Client-management workflow |
| Target boot, disk, network, or activation verification after migration | `post_migration` | Post-migration verification |
| No reliable semantic choice | `unknown` | One code-owned clarification |

Exact error evidence has priority over the model hint. Pass only literal evidence supplied by the
user or extracted from the attachment. Before the entry result, emit no Assistant text, do not read
other references, and do not diagnose or answer from model memory.

When there is no literal error evidence, an exact reviewed FAQ intent match may override a semantic
`troubleshooting` or `unknown` hint. This keeps general questions such as migration duration or speed
in the evidence-only FAQ path while an explicitly slow current task still enters diagnosis.

When the request explicitly states that neither SourceId nor JobId exists, code sets the identity to
`unavailable` and continues unbound diagnosis without repeating the one-time identity question.

## Terminal and continuation boundaries

- A delegated history, FAQ, or diagnosis result retains its original terminal `message_contract`.
- History performs no cloud query, credential/platform inspection, or Registry write and needs no
  SourceId, JobId, or target region. Do not enter the live status workflow for a local records query.
- A migration result retains the existing Stage 1 and Migration Registry authority.
- Every migration request supplies `migration_intent`: `new` for an explicitly separate flow (including new feasibility-only while keeping old records), `auto` otherwise.
  On `complete_migration_intent`, map that field from the existing request/conversation and call `prepare_smc_request` once with returned arguments plus that field; stay silent and do not ask again or inspect Registry.
  Code binds new intent to the current Registry revision, preserves old records, and returns original Stage 1-2; changed revisions fail closed and original confirmation gates still prohibit task creation/start.
- A status, client-management, or post-migration result is silent and returns one exact workflow
  reference; follow only that typed route.
- A typed continuation from an earlier result is stronger than this new-request entry. Execute the
  continuation directly, including the no-ID diagnosis continuation, without rerunning entry.

## Fixed ambiguous-request output

Owner: `code`; renderer: `_render_smc_request_kind_clarification`; missing-value strategy: not
applicable; confirmation: none. The complete `message` is terminal and must be rendered verbatim.

```markdown
### Confirm the SMC Request Type

Please choose one:
1. Start, continue, or query a server migration.
2. Ask an SMC product or FAQ question.
3. Diagnose a migration error, failure, stall, slowdown, or log.

Reply with the intended request and any exact error code shown in an attachment.
```
