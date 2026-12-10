# `repair_source` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Perform one predefined source repair with precondition and postcondition checks
- Parameters: `fix_type:string*`<br>`connection_id:string`<br>`host:string`<br>`user:string`<br>`port:integer`<br>`password:string (sensitive)`<br>`key_file:string (sensitive)`<br>`os_type:linux|windows`<br>`mode:local|ssh`<br>`confirmation_text:string`<br>`locked_language:zh-CN|en-US*`
- Safety: mutates=yes; destructive=yes; confirmation=explicit; cloud_effect=none; registry_effect=read; availability=available
- Example args: `{"fix_type":"install_rsync","connection_id":"source-record-id","locked_language":"zh-CN"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- The first call validates the registered inputs and returns the sole code-owned confirmation message; render `message` verbatim and end the turn.
- Only a later exact user reply may be copied into `confirmation_text` together with the unchanged arguments in one trusted consumed `<command>_<unique_id>.json` args file; inline confirmation is rejected.
- The launcher binds a single-use 30-minute challenge to the argument digest. A mismatch, replay, expiry, or any argument change stops execution and requires a new first call; never compose a substitute confirmation in Assistant prose.
- After confirmed execution, code owns the localized atomic result message. When assistant_turn_terminal:true, render message verbatim and stop; start/restart may remain nonterminal only to run their declared bounded wait_source continuation.
