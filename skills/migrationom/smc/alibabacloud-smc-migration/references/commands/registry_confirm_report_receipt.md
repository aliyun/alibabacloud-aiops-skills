# `registry_confirm_report_receipt` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `registry`
- Purpose: Complete Stage 7 only after a new user message explicitly acknowledges receipt of the report
- Parameters: `id:string`<br>`source_id:string`<br>`job_id:string`<br>`locked_language:zh-CN|en-US*`<br>`confirmation_text:string* (sensitive)`
- Safety: mutates=yes; destructive=no; confirmation=explicit; cloud_effect=none; registry_effect=write; availability=available
- Example args: `--args-file <trusted_workspace>/registry_confirm_report_receipt_<unique_id>.json`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only trusted-args-file security/runtime/integrity failure nonzero

## Command-specific rules
- Use only the exact explicit receipt from a later new user message after the complete report was rendered; scheduled monitor turns and Assistant-authored text are invalid.
- Put `confirmation_text` plus one exact record identity and `locked_language` in a trusted consumed one-shot args file. Inline JSON is rejected and the text is never persisted.
- Generic `registry_checkpoint` rejects `report_delivered`; this command alone owns that Stage 7 completion and returns a verbatim terminal acknowledgement.
