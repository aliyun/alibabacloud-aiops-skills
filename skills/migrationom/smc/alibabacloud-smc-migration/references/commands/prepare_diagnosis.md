# `prepare_diagnosis` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Use available identity or error evidence to resolve the Server bundle and return a full Stage 6 diagnosis
- Parameters: `registry_record_id:string`<br>`locked_language:zh-CN|en-US*`<br>`diagnosis_kind:error|performance|post_migration`<br>`resource_identity_status:unknown|unavailable`<br>`observed_error_code:string`<br>`observed_error_text:string`
- Safety: mutates=no; destructive=no; confirmation=none; cloud_effect=read; registry_effect=write; availability=available
- Example args: `{"locked_language":"zh-CN","diagnosis_kind":"error","resource_identity_status":"unavailable","observed_error_code":"S4_105"}`
- Success: top-level ok=true; code-owned terminal diagnosis with typed next boundary; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- With an exact Registry record, code owns the single Job query, conditional report, exact-code Server Bundle resolution, conditional client status/log evidence, and the final second resolution.
- A Registry record with an exact SourceId but no JobId continues directly as source-bound product-guidance diagnosis; do not ask for identity again or invent a job association.
- Without a usable JobId or SourceId, call once with resource_identity_status:unknown so code asks the identity question exactly once. If the user says no ID exists or the failure happened before source import completed, execute only next_step.continuations.unavailable.next_step; never select another Registry record by recency, timestamp, host, or symptom.
- The unavailable continuation accepts only literal user-provided error evidence. It returns reviewed product guidance with cloud_evidence_verified:false and never claims that a cloud job recovered, succeeded, or can be ignored. Unknown or missing evidence asks for an exact code, complete error text, or client Logs directory without requiring a resource ID.
- Render `message` verbatim and stop. Never inspect Bundle JSON, load legacy error Markdown, invent a category, translate guidance, or replace an unknown exact code with broad symptom keywords.
- Obey only the returned typed `next_step`. A `user_input` boundary never authorizes a repair in the same turn; post-migration diagnosis remains Server/job_type=0 and returns to verification.
