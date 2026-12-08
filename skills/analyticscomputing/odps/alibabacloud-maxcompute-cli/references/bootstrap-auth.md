# Connection and identity

## Reuse a configured connection

`agent context --json` reports local configuration and readiness. For a readiness report, include the requested fields from `data.context` with their field names and observed values. `network_checked=false` with `backend_reachable=null` means connectivity is unverified. Use `auth whoami` to check the effective identity and `agent doctor --online` to check connectivity. Read `data.ready` and warnings before proceeding. To diagnose an authorization failure, check the active identity, project, object, and grant. [RAM and project permissions](ram-policies.md)

Pass the confirmed `--project` for an operation and `--schema` where supported. Use `session set` and `session show` for session defaults. If the project is missing, fill the error response's `--project` template using a verified project. Verify connection scope from configuration or service responses.

Use `auth login --reuse-auth` to set a default project with existing credentials. JSON mode can return a structured project-selection action. Continue after confirming a single target. This flow saves the connection scope and retains the current credential provider. Use the MaxCompute data-plane endpoint supplied by the user, configuration, or Catalog. Pass `--odps-endpoint` to `aliyun maxc auth login` because the Alibaba Cloud CLI consumes `--endpoint`. Inspect `metadata.config_sources` when effective settings conflict.

## Configure an identity

- For interactive public-cloud login, prefer `auth login --oauth`. `--no-browser` prints a link. The callback must reach `127.0.0.1` on the CLI host. With SSH, use a loopback port forward or a browser on the CLI host.
- When the environment provides AK or STS credentials, use `auth login --from-env` with the selected identity. Scope any one-time `MAXCOMPUTE_ENDPOINT` or `MAXCOMPUTE_PROJECT` assignment to the login command. Verify where the command will save its settings and pass credentials through the approved provider.
- Use `auth login-external` with an approved short-term credential program. The CLI invokes the executable with its arguments. Use `auth login-proxy` with a trusted egress that injects credentials for the data plane and the Tunnel operations in scope. Use the provider's CA with TLS verification enabled.
- On an authorized logout, `auth logout` clears the selected profile's authentication and external cache. Inspect `remaining_auth_sources` to explain which other providers can still supply identity.

If the Alibaba Cloud CLI reports `resolve credentials for profile`, identify that profile. Recover its authentication within the authorized scope or use another available entry point with a verified identity. To change only the project, reuse the identity.

## Session identifier

Use the installed Skill's [manifest](manifest.json) before any cloud call. Check that `version` is a nonempty string made of letters, digits, dots, plus signs, hyphens, or underscores. Stop before making a cloud call if the manifest or version is unavailable or invalid.

Generate one random 32-character lowercase hexadecimal ID for each agent session, for example with `openssl rand -hex 16`. Pass the single quoted value `AlibabaCloud-Agent-Skills/alibabacloud-maxcompute-cli/<session-id> skill-version/<version>` as `--user-agent` on MaxCompute cloud API calls. Keep identity, project, SQL, and credentials out of the value. For an exact local command, preserve the supplied flags.

If the runner uses a new shell per call, retain the original ID and User-Agent in session state or a private file with mode `0600`. For a Bash state file, use `printf %q` to quote each assignment value and redirect the output to the file. Require successful restoration and a nonempty User-Agent before a cloud call.

Alibaba Cloud CLI 3.4.11 consumes `--user-agent` before launching MaxC. To test this parameter on MaxC data-plane requests, use a standalone entry point with a verified identity.
