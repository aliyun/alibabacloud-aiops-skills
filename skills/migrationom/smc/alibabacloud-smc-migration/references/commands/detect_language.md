# `detect_language` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Detect Chinese or English from the first migration request and return the reply-language instruction
- Parameters: `request_text:string* (sensitive)`
- Safety: mutates=no; destructive=no; confirmation=none; cloud_effect=none; registry_effect=none; availability=available
- Example args: `--args-file <trusted_workspace>/detect_language_<unique_id>.json`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero

## Command-specific rules
- Put only the first migration request under the exact `request_text` key in a private consumed one-shot args file; no other key is accepted.
- Run the selected SMC wrapper exactly once on the normal path immediately after reading this card. Never emit equivalent or parallel detect_language calls; any ok result exhausts this command for the conversation.
- Only after one handled validation error, retry it at most once using this unchanged card, sequentially and with corrected arguments; never reuse the rejected argument shape; never try `text`, `message`, `--help`, direct Python, a directory change, or another launcher prefix.
- If the corrected retry fails, render its `message` verbatim and stop. An approval request or non-JSON result stops immediately without an alternate command.
