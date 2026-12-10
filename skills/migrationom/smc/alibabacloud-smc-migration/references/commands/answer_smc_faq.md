# `answer_smc_faq` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Return the full FAQ answer or scope boundary from the verified Server/job_type=0 bundle
- Parameters: `question:string*`<br>`locked_language:zh-CN|en-US*`
- Safety: mutates=no; destructive=no; confirmation=none; cloud_effect=none; registry_effect=none; availability=available
- Example args: `{"question":"How is SMC billed?","locked_language":"en-US"}`
- Success: top-level ok=true; code-owned terminal message with source links; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- Use only for a general Server/job_type=0 product fact or FAQ. Pass the user's natural-language question; never pass an intent key, knowledge_id, or legacy sequence number.
- Render `message` verbatim and stop. The command owns matching, localization, scope boundaries, evidence-insufficient handling, and source links.
- Current job status, migration plan changes, OS migration, and troubleshooting follow the typed boundary or their existing workflow; never answer them from model memory.
