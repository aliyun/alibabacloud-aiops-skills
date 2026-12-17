# `prepare_smc_request` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Route a new SMC request to migration, history, FAQ, or diagnosis
- Parameters: `request_text:string*`<br>`request_kind:migration|history|faq|troubleshooting|status|client_management|post_migration|unknown|report_export*`<br>`source_access:local|ssh|manual|unknown`<br>`target_region_id:string`<br>`source_os_type:linux|windows`<br>`migration_intent:auto|new`<br>`registry_record_id:string`<br>`diagnosis_kind:error|performance|post_migration`<br>`resource_identity_status:unknown|unavailable`<br>`observed_error_code:string`<br>`observed_error_text:string`<br>`delivered_reports:array[string] (sensitive)`<br>`report_job_id:string`<br>`report_format:auto|md|txt`
- Safety: mutates=no; destructive=no; confirmation=none; cloud_effect=read; registry_effect=write; availability=available
- Example args: `{"request_text":"What does this error mean?","request_kind":"troubleshooting","observed_error_code":"S4_105"}`
- Success: top-level ok=true; delegated terminal message or one typed workflow route; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- This is the mandatory first launcher command for a new SMC-domain request when no typed continuation is active. Before it, emit no Assistant text and do not read, list, search, or diagnose from model memory.
- The model owns semantic request_kind and minimal facts. Pass request_text unchanged and only literal user/attachment error evidence. Every migration request supplies migration_intent:new for an explicitly separate flow, auto otherwise. Missing intent returns a silent mapping route before Registry access: fill the field from existing user intent and call once, without asking the user again. New intent binds the current Registry revision and original confirmation gates; never invent IDs/revisions.
- Code gives exact error evidence priority over the model hint, detects language once, and delegates migration to inspect_migration_context, history to read-only registry_list, FAQ to answer_smc_faq, and troubleshooting to prepare_diagnosis. It creates no second migration state machine.
- Use history for local migration records, migration history, or Migration Registry queries; use status for live cloud task progress. History needs no SourceId, JobId, target region, credential probe, or host inspection; code renders the existing Registry history message and stops.
- A delegated terminal result keeps its original message_contract; render message verbatim and stop. A nonterminal status/client/post-migration route is silent and permits only the returned next_reference/next_step.
- For report_export set report_format=txt for UTF-8 plain text or md for Markdown. When omitted, auto recognizes a plain text request and otherwise defaults to Markdown. Keep the format when selecting a report or providing a legacy message. Pass the quoted report in delivered_reports to select its language. Without a quote, pass the referenced JobId or this conversation's delivered report JobIds. On use_delivered_report_text pass the selected original message for a legacy report. On attach_report use the host attachment channel with the exact returned filename and content, including the original line endings. A download is not a receipt.
- For unknown, follow a returned export route or render the clarification verbatim. Never default an uncertain request to Guided Migration. After a typed user-input boundary, execute its returned continuation directly.
