# `download_file` Command Card

<!-- GENERATED FROM scripts/command_registry.py; DO NOT EDIT. -->

- Launcher: `smc`
- Purpose: Download an allowlisted HTTPS file through the controlled downloader
- Parameters: `url:https-url* (sensitive)`<br>`dest:path*`<br>`max_size_mb:integer`
- Safety: mutates=yes; destructive=no; confirmation=none; cloud_effect=none; registry_effect=none; availability=available
- Example args: `{"url":"https://example.aliyuncs.com/file","dest":"/tmp/file"}`
- Success: top-level ok=true; exit 0. Next step: obey top-level `next_step`; `kind:command` is executable only when `name` is registered; `next_operation` is compatibility-only.
- Failure: top-level ok=false; structured handled failure exit 0; only fatal runtime/integrity/result-contract failure nonzero
