# `registry_list` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `registry`
- Purpose: List migration records with an optional status filter
- Parameters: `status:string`<br>`entry_mode:guided_migration`<br>`locked_language:zh-CN|en-US*`
- Safety: mutates=no; destructive=no; confirmation=none; cloud_effect=none; registry_effect=read; availability=available
- Example args: `{"entry_mode":"guided_migration","locked_language":"zh-CN"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only trusted-args-file security/runtime/integrity failure nonzero

## Command-specific rules
- For a new migration-record/history request, call prepare_smc_request with request_kind:history; entry code invokes registry_list with the detected language and renders its terminal message.
- For a new migration request, prepare_smc_request delegates to inspect_migration_context, which owns the first Registry read. Do not call registry_list separately before or after request entry.
- Direct registry_list is only for a code-named atomic fallback or typed continuation. Copy its supplied arguments; entry_mode:guided_migration is a compatibility mode, never an alternative new-request entry, and must not filter status.
- For a code-named direct query, inspect `entry_route`; when `reply_required:true` or the result is terminal, render `message` verbatim and stop. Otherwise obey its typed next_step without asking the user to continue.
- Never rebuild the history table or convert raw timestamps in model prose; the message already uses code-generated display_times in the current runtime timezone.
