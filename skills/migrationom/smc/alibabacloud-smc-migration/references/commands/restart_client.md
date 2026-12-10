# `restart_client` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Restart the SMC client
- Parameters: `connection_id:string`<br>`host:string`<br>`user:string`<br>`port:integer`<br>`password:string (sensitive)`<br>`key_file:string (sensitive)`<br>`os_type:linux|windows`<br>`mode:local|ssh`<br>`restart_reason:source_recovery|explicit_user_request`<br>`confirmation_text:string`<br>`locked_language:zh-CN|en-US*`
- Safety: mutates=yes; destructive=no; confirmation=explicit; cloud_effect=none; registry_effect=read; availability=available
- Example args: `{"connection_id":"source-record-id","restart_reason":"source_recovery","locked_language":"zh-CN"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- The first call validates the registered inputs and returns the sole code-owned confirmation message; render `message` verbatim and end the turn.
- Only a later exact user reply may be copied into `confirmation_text` together with the unchanged arguments in one trusted consumed `<command>_<unique_id>.json` args file; inline confirmation is rejected.
- The launcher binds a single-use 30-minute challenge to the argument digest. A mismatch, replay, expiry, or any argument change stops execution and requires a new first call; never compose a substitute confirmation in Assistant prose.
- After confirmed execution, code owns the localized atomic result message. When assistant_turn_terminal:true, render message verbatim and stop; start/restart may remain nonterminal only to run their declared bounded wait_source continuation.
- For source recovery, omit `restart_reason` or pass `source_recovery`; the launcher checks status before confirmation and returns a terminal no-op when the client is already RUNNING. Use `explicit_user_request` only when the user explicitly asked to restart a running client; never use it to bypass recovery preconditions after an API or source-state error.
- On success, immediately follow the returned `next_operation` and call `wait_source` with the exact Registry `source_id`; never add raw sleep, timeout, shell chaining, or repeated `get_source_detail` polling.
- Use a host execution timeout of at least 90 seconds. If the host still returns no valid launcher JSON, call `check_client_status` once; RUNNING routes to the same bounded `wait_source`, while any other result is reported without raw polling.
