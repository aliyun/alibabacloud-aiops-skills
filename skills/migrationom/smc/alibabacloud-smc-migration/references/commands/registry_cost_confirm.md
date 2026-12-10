# `registry_cost_confirm` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `registry`
- Purpose: Record cost approval only after a new user message explicitly confirms the estimate
- Parameters: `id:string*`<br>`fingerprint:sha256*`<br>`purpose:create_job|start_job`<br>`subject_id:string`<br>`confirmation_text:string*`
- Safety: mutates=yes; destructive=no; confirmation=explicit; cloud_effect=none; registry_effect=write; availability=available
- Example args: `{"id":"source-record-id","fingerprint":"<sha256>","purpose":"create_job","subject_id":"s-xxx","confirmation_text":"confirm cost"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only trusted-args-file security/runtime/integrity failure nonzero

## Command-specific rules
- Cost confirmation must exactly match the code-presented purpose-specific reply; negated, quoted, or appended text is rejected. Call only from an assistant turn triggered by a new `role:user` message received after the pending estimate message was rendered.
- Pass that latest user message verbatim as `confirmation_text`; code requires purpose-specific wording and stores only its SHA-256 evidence hash.
- For `auto_running`, a generic cost confirmation is invalid; code accepts only the exact cost-plus-automatic-formal-migration authorization returned by the current estimate.
- Never reuse an earlier installation, import, parameter, or generic confirmation for a later cost gate.
