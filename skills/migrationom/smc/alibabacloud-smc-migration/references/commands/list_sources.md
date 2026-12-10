# `list_sources` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: List migration sources across the account
- Parameters: `state:string`<br>`page_number:integer`<br>`page_size:integer`<br>`access_token_id:string (sensitive)`<br>`job_type:integer`<br>`detail_level:compact|full`<br>`locked_language:zh-CN|en-US*`
- Safety: mutates=no; destructive=no; confirmation=none; cloud_effect=read; registry_effect=none; availability=available
- Example args: `{"page_number":1,"page_size":10,"detail_level":"compact","locked_language":"zh-CN"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- Migration sources are account-level global objects; do not pass `region_id`.
- Defaults to `page_number:1`, `page_size:10`, and `detail_level:"compact"`.
- Follow `pagination.has_more` for another page; use `get_source_detail` for one selected source and never use an account-wide full result to identify the current machine.
- For a user-visible list, render the returned terminal `message` verbatim; internal source matching continues to consume structured `data` and `pagination`.
