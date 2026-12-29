# RAM policies

This skill never performs configuration changes on the customer's behalf; it only performs read-only queries and diagnosis and provides guide-only console guidance.
It does not need and must not be granted any CDN, quota or account write permission; write APIs are outside the scope of this skill.
CLI calls use plugin mode (lowercase-hyphenated) and read-only APIs only.

## auto-read (no consent; read-only)
- cdn:DescribeCdnDomainDetail
- cdn:DescribeDomainCertificateInfo
- cdn:DescribeDomainBpsData
- cdn:DescribeCdnDomainConfigs
- cdn:DescribeDomainHttpCodeData
- cdn:DescribeCdnUserQuota
- bssopenapi:QueryResourcePackageInstances
- bssopenapi:QueryBill
- cdn:DescribeUserDomains
- dcdn:DescribeDcdnUserDomains
- bssopenapi:QueryAccountBalance
- alidns:DescribeDomains
- alidns:DescribeDomainRecords
- cdn:DescribeCdnDomainLogs
- cdn:DescribeDomainHitRateData
- cdn:DescribeDomainQpsData

Least-privilege note for the log/CloudMonitor read-only adapter: the three newly added read-only Actions, together with the existing read-only Actions for HTTP status-code statistics and bandwidth-peak queries, are used only for offline log-index queries and statistical aggregation. Offline log download is a read-only HTTPS GET to the public CDN log OSS domain (`cdnlog*.oss-*.aliyuncs.com`; the signed URL is returned by the offline-log query API) and requires no additional OSS permission. Downloads are parsed and aggregated in memory only, with limits on file count/size/timeout, private-IP rejection and no redirects; raw logs are never written to disk and never enter customer-facing output. This adapter calls no write API.

## Configuration changes (guide-only guidance; no permission path)
- All configuration changes, applications, enable/disable actions, certificate deployment, origin modifications, cache rules, access control and quota applications are performed by the customer in the console following the fixed guidance; this skill grants or requests no write permission.
- Permanent accelerated-domain deletion / adding an accelerated domain / file deletion / unsubscribe / refund are guidance only.

## Least-privilege checklist (16 read / 0 write)
- Grant only the 16 read-only auto-read Actions above, forming **16 read / 0 write**; no wildcard (`*`), no write Action and no irreversible-operation permission may be granted.
- Never grant CDN/Quotas write APIs; all configuration changes, applications, enable/disable actions, certificate deployment, origin modifications, cache rules, access control and quota applications are performed by the customer in the console following the fixed guidance.
- A least-privilege RAM user may be used, or STS temporary credentials (such as AssumeRole) when needed; this skill creates or modifies no RAM/STS resource and never grants permissions itself.
- Never proactively solicit, print, persist or place AK/Secret/STS in reports, customer answers, logs or argv; when credentials are needed, use only the local secure input channel below or the isolated handling path for keys voluntarily provided in chat.

## Credential model (dual-mode lease discovery)

- Dual-mode lease discovery (identical whether the switch is on or off): `areas._base.cli()` always prefers a skill-dedicated lease. It uses explicit configuration first; without explicit configuration it auto-discovers active leases from the two skill-dedicated directories: primary `<state>/alibabacloud-cdn-high-frequency-issues/cdn-cred` (`<state>` = `XDG_STATE_HOME` or `~/.local/state`), then `~/.cdn-cred`. An active lease in the primary directory wins; if the primary broker state is unsafe or unverifiable the skill fails closed instead of silently switching directories.
- When a skill lease is discovered, both modes use it through the isolated environment: minimal environment allowlist + short-lived lease credentials, `ALIBABA_CLOUD_IGNORE_PROFILE=TRUE` (uppercase), ambient credential/profile-selection variables stripped, and no `--profile`. If the broker state is unsupported/unverifiable or lease-env retrieval fails, both modes fail closed (`IsolatedCredentialMissing`).
- Only when there is no skill lease (`isolated_no_lease`) and no explicit configuration does the switch-off path use the ambient default credential chain; with the switch on (isolation switch=1, `CDN_SKILL_ISOLATED_CREDENTIALS=1`) only skill-dedicated credentials are allowed: missing, expired, revoked or unreachable credentials always fail closed (`IsolatedCredentialMissing` / `credential_state=missing`), with no `aliyun` call, no fallback to the default profile, another profile or ambient AK, and no `--profile` flag.
- Credentials exist only in local broker-process memory and short-lived leases, never written to files, logs, argv, customer text or reports; downstream receives only redacted content.

## Credential input channels (dialog or single-command terminal)

- Agent-native secure dialog (primary channel): when diagnosis finds skill-dedicated credentials missing (`IsolatedCredentialMissing` / `credential_state=missing`), whether the isolation switch is on or off, the Agent may run `credential_agent.py` to reuse an active lease; with no lease it starts the skill-dedicated broker, opens a native macOS secure dialog, creates an in-memory lease and re-runs diagnosis in the isolated environment. The dialog is a three-step read-only flow: step 1/3 AccessKey ID; step 2/3 AccessKey Secret (hidden input, no echo); step 3/3 STS SecurityToken is explicitly **not required**, and a regular AccessKey may skip it. Every step states the read-only purpose and that credentials stay only in local process memory (never written to files, logs or chat).
- Each dialog attempt waits up to 600 seconds; on `input_timeout` or `gui_unavailable` the whole three-step dialog is retried exactly once; `input_cancelled`, empty input, invalid input and other failures are not retried. If the retry still fails, return the original fixed reason code and fail closed without reading account data.
- Optional single-command terminal fallback (offered by the fixed guidance as an optional choice only when the dialog is unavailable or fails, including cancellation; never mandatory), executed in the customer's real local TTY:
  `cd "<skill-root>" && python3 -B scripts/credential_setup.py --socket-dir ~/.cdn-cred --auto-broker`
  The helper uses no-echo input; `--auto-broker` starts the skill-dedicated broker in the background when absent, reuses it when present, and waits until it is ready before prompting; after the helper exits the broker keeps running until the lease TTL expires, and auto-start failure or readiness timeout fails closed. Three clearly labelled prompts collect AccessKey ID, AccessKey Secret and an optional STS SecurityToken (not required; press Enter to skip). Default lease TTL 900s (broker cap 3600s), auto-expiry and revocation; credentials live only in broker-process memory and are never written to disk, argv, chat or logs.
- Never proactively solicit AK/Secret/STS, never ask the customer to send keys in chat, never repeat or print them, and never pass credentials as tool arguments. When a customer voluntarily provides keys in chat: When the broker is absent the skill may auto-start its dedicated broker (local in-memory lease only); only auto-start failure or unreachability returns the fixed safety guidance and never uses that key. When the broker is available, write a local in-memory single-use short-lived lease (TTL 300s, single use, revoked when the diagnosis round ends, including failure paths); downstream receives only redacted content; nothing is written to disk, logs, argv or customer answers; treat that key as exposed and advise the customer to rotate it (disable and recreate).

## Cleanup and status (skill-dedicated only)

- `python3 -B scripts/credential_isolation.py --clear` revokes only the leases in the two skill-dedicated socket directories (`<state>/alibabacloud-cdn-high-frequency-issues/cdn-cred` and `~/.cdn-cred`; an explicit `--socket-dir` clears only that directory). It never reads, modifies or deletes the customer's default CLI configuration, any profile or any other cloud CLI configuration; isolation mode creates no dedicated profile and writes no credential to disk.
- `python3 -B scripts/credential_isolation.py --status` reports the isolation switch and lease state (no secrets or lease ids); `--guidance` prints the fixed re-entry guidance and `--json` prints structured output. `python3 -B scripts/credential_agent.py --stop-broker` safely stops only this skill's broker process in the skill-dedicated socket directory.
