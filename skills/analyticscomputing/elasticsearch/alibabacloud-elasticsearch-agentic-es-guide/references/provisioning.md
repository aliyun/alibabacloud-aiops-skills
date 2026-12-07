# Agentic ES Serverless Application Provisioning and Readiness

## Table of Contents

- [Product, Environment, and Evidence Scope](#scope)
- [Official Regions and Control-Plane Endpoints](#endpoints)
- [Minimal Provisioning Prompts](#conversation)
- [Pre-Creation Plan and Authorization](#plan)
- [Tooling and Read-Only Entry Points](#tools)
- [Local Preview and Server-Side Validation](#preflight)
- [Submit One Formal Creation](#create)
- [Separate Control-Plane and Data-Plane Verification](#ready)
- [Failures, Timeouts, and Bounded Stopping](#reconcile)

<a id="scope"></a>
## Product, Environment, and Evidence Scope

This guide covers provisioning through the dedicated `9.99` Agentic ES Serverless control plane. Use the official control-plane endpoint for the target region, and always obtain the application data-plane Endpoint from the console or live `GetApp` readback—never construct data-plane URLs manually. The CLI contract corresponds to `aliyun-cli-agentices 0.1.0`; prior creation and read-only observations in a scoped test environment do not prove multi-region production verification. Always verify account permissions, request contracts, pricing, and resource constraints against actual evidence, and never substitute 7.10/8.17 Serverless or standard Agent Engine Edition instances.

| Field | Value and Usage |
| --- | --- |
| CLI product | `agentices`; console frontend product name is AgenticES. |
| API version | `2026-10-15`, handled by the matching plugin; verify per target environment. |
| Product version | `--biz-version 9.99.0`; do not confuse with API version. |
| Scenario & billing | `AI_GENERAL`, `POSTPAY`; does not indicate unit price or spend caps. |
| Control-plane endpoint | Choose the bare official regional hostname from the table below; match `--region` to the chosen endpoint. |
| Data-plane endpoint | Obtain real domain, protocol, and port from the console or `GetApp`; never substitute control-plane or Kibana URLs. |
| Data-plane kernel | Read back separately from the root endpoint; never equate product `9.99.0` with kernel version. |

Tool expressiveness, endpoint registries, and scoped test observations are distinct evidence tiers. An `InvalidVersion` error or prompt for a dedicated API on the wrong product endpoint does not mean Agentic ES is unavailable; likewise, CLI parameter existence or a "Released" registry entry does not prove the current account has permission to create apps.

Sources: `PROV-CLI-CREATE`, `PROV-OBS-CREATE`, `PROV-OBS-DATA`.

<a id="endpoints"></a>
## Official Regions and Control-Plane Endpoints

The six rows below come from the official regional control-plane registry metadata (preserving original capture metadata). They provide Region, Endpoint, and network metadata only—not proof of current account permissions, per-region creation success, or full feature deployment; run targeted external checks when freshness verification is required.

| Location | Region | Official Control-Plane Endpoint (Bare Hostname) | Registry Network Note | Registry Status |
| --- | --- | --- | --- | --- |
| Singapore | `ap-southeast-1` | `agentices.ap-southeast-1.aliyuncs.com` | Internet (IPv4+IPv6 dual-stack) | Released |
| Shenzhen | `cn-shenzhen` | `agentices.cn-shenzhen.aliyuncs.com` | Internet (IPv4+IPv6 dual-stack) | Released |
| Hangzhou | `cn-hangzhou` | `agentices.cn-hangzhou.aliyuncs.com` | Internet (IPv4+IPv6 dual-stack) | Released |
| Chengdu | `cn-chengdu` | `agentices.cn-chengdu.aliyuncs.com` | Internet (IPv4+IPv6 dual-stack) | Released |
| Shanghai | `cn-shanghai` | `agentices.cn-shanghai.aliyuncs.com` | Internet (IPv4+IPv6 dual-stack) | Released |
| Beijing | `cn-beijing` | `agentices.cn-beijing.aliyuncs.com` | Internet (IPv4+IPv6 dual-stack) | Released |

Select the dedicated `agentices` endpoint for the target region rather than falling back to other Serverless products. Record CLI signing Region and readback app Region separately rather than substituting freely. Control-plane internet reachability does NOT imply public data-plane access is enabled; data-plane networking and IP whitelists depend on the approved user plan and live readback.

Sources: `EP-USER-REGISTRY-20261124`.

<a id="conversation"></a>
## Minimal Provisioning Prompts

When the user says something like "create an Agentic ES app in Hangzhou," reuse region, app count, and network intent already stated in the session, project, or existing authorization, targeting the official Hangzhou endpoint. Ask for region only if unspecified; resolve account or config conflicts directly rather than silently switching to a non-production environment.

In the first turn, ask only for missing application name, access mode, and allowed IP range (omit IP whitelist if already given). Example: "Please share the application name, network access mode, and allowed IP/CIDR range (for public access, your egress IP or CIDR)." When public access is already clear, shorten to: "Please share the application name and the public IP/CIDR whitelist." Never treat example IPs as authorized config, never default to open-to-world access, and never auto-fill an egress IP that cannot be reliably determined.

Handle the following preparations internally without turning them into a first-turn user questionnaire:

- Select an existing valid account from configured CLI profiles or explicit project bindings without editing shared config, printing credentials/config files, or asking the user for a CLI profile name. Ask about business account ownership or guide secure login only if credentials are missing, invalid, or ambiguous across multiple distinct accounts (never guess ownership from profile names).
- Verify product version, scenario, and billing parameters internally, and generate/persist two distinct clientTokens (validation vs formal creation); do not ask the user how to manage tokens or ask them to pick kernel versions or internal API flags.
- When exact pricing is unavailable, briefly state that billing is pay-as-you-go (`POSTPAY`) per actual usage subject to official billing; do not turn "do you accept unknown POSTPAY pricing or unknown quotas" into a mandatory gate or extra authorization round. However, if the user explicitly specified a budget or spend cap, verify whether it can be satisfied before proceeding.
- Reuse existing secure password sources without asking for passwords in chat; ask for a secure credential channel only if none exists. Ask about retention windows, cleanup owners, or standalone Kibana config only when required by the task or concrete resource decision—never as a fixed prerequisite for every creation, and never auto-delete resources or widen network access.

Once the minimal inputs are complete, briefly summarize target environment, app name, network/IP whitelist, and billing mode, then execute if creation is already authorized (do not submit if only planning was authorized). Preview, reconciliation, single submission, and readiness checks below still apply in full.

<a id="plan"></a>
## Pre-Creation Plan and Authorization

When the user explicitly asks to create a new app, do not repeatedly ask whether to reuse an existing app; check for duplicate names via `ListApps` and confirm reuse only if a same-named target already exists. Assemble a reviewable internal execution plan covering: account ownership and execution identity, target environment/product, app count and unique name, scenario, billing mode, network/IP whitelist, fixed submission token, and failure reconciliation procedure. Separate read-only queries from creation, network edits, and deletion; do not re-ask when the concrete plan is already authorized, and never submit when only planning is authorized.

Verified creation requests omit `quotaInfo`; never inject CU parameters from other Serverless products or node/shard settings from standard ES. Omitting `quotaInfo` does not mean quotas do not exist—actual limits, adjustment processes, and account differences still require verification. `POSTPAY` supplies no unit price or spend cap; console starting-price text is neither a binding quote nor a free guarantee.

Example public network payload (`192.0.2.1/32` is an RFC 5737 placeholder—replace with the approved access CIDR before execution; never recommend wildcard open-to-world CIDRs). Live readback may also return platform-generated Kibana or other network entries that must be inspected individually; submitting only `PUBLIC_ES` does not prove Kibana is disabled.

```json
[{"type":"PUBLIC_ES","enabled":true,"whiteIpGroup":[{"groupName":"approved","ips":["192.0.2.1/32"]}]}]
```

The plugin also exposes `--private-network` (`vpcId`/`pvlEndpointId`), which has not been verified end-to-end here. For private network requests, verify existing endpoints and target contracts without auto-creating extra resources or equating CLI flag presence with verified execution.

Sources: `PROV-CLI-CREATE`, `PROV-OBS-CREATE`.

<a id="tools"></a>
## Tooling and Read-Only Entry Points

Use an existing, trusted `agentices` CLI plugin and cloud credential profile; check `aliyun agentices version` and command `--help` first. This guide matches plugin `0.1.0`; if missing, follow trusted plugin installation or console paths (missing local tooling never implies product unavailability). Never edit shared profiles, bulk-upgrade plugins, or require installing other skills just to use this guide.

Bash template below assumes an existing profile, unique app name, approved network JSON, and the session telemetry variables (`SKILL_VERSION` and 32-character lowercase hex `SKILL_SESSION_ID`) initialized and validated per `SKILL.md` before the first cloud call. Supply credentials via existing CLI config or secure tooling—never solicit AccessKeys, passwords, cookies, or tokens in chat, and never print user config files or execute shell startup scripts. Always set explicit CLI connect and read timeouts (`--connect-timeout 10 --read-timeout 30`) and pass the versioned `--user-agent` header on every remote cloud call (local utility commands such as `aliyun agentices version` and `--help` do not take `--user-agent`).

```bash
AGENTICES_PROFILE='YOUR_EXISTING_PROFILE'
AGENTICES_API_REGION='cn-hangzhou'
AGENTICES_CONTROL_ENDPOINT='agentices.cn-hangzhou.aliyuncs.com'  # Official Hangzhou example; pick region from table
AGENTICES_APP_NAME='YOUR_UNIQUE_APP_NAME'
SKILL_UA="AlibabaCloud-Agent-Skills/alibabacloud-elasticsearch-agentic-es-guide/${SKILL_SESSION_ID:?Initialize 32-char lowercase hex SKILL_SESSION_ID once per session} skill-version/${SKILL_VERSION:?Load non-empty version before cloud calls}"

aliyun agentices list-apps \
  --profile "$AGENTICES_PROFILE" --region "$AGENTICES_API_REGION" \
  --endpoint "$AGENTICES_CONTROL_ENDPOINT" \
  --connect-timeout 10 --read-timeout 30 \
  --user-agent "$SKILL_UA" \
  --app-name "$AGENTICES_APP_NAME" --page-number 1 --page-size 20 \
  --cli-query '{requestId:requestId,totalCount:totalCount,apps:result[].{appName:appName,appId:appId,regionId:regionId,status:status,version:version}}'
```

`ListApps` calls `GET /openapi/agentic-es/instances`; paginate when full reconciliation is required and match exact names rather than concluding zero apps exist from page 1 alone. `GetApp` calls `GET /openapi/agentic-es/instances/{appId}` with `--app-id`. Read-only success proves only that request's identity and permission—never generalize to full RAM action definitions or creation permissions.

Sources: `PROV-CLI-LIST`, `PROV-CLI-GET`, `PROV-OBS-CREATE`.

<a id="preflight"></a>
## Local Preview and Server-Side Validation

`--cli-dry-run true` builds a local transport plan only without calling remote servers. Use a dummy password for local preview and limit printed fields; never write real authentication data, debug dumps, or shell traces into chat or logs. Inspect HTTP method, path, endpoint, API/product version, app name, and network JSON shape.

`--dry-run true` calls server-side validation. In prior scoped observations it returned a `result.instanceId` while subsequent `ListApps` by exact name returned zero apps; therefore validation success and any returned ID never prove formal creation. Use two distinct, persisted `clientToken` values—one for validation and one for formal creation—recording their purpose and never treating a validation ID as a live app ID.

Once validation is authorized, assemble shared arguments from the approved plan:

```bash
# AGENTICES_NETWORK_JSON comes from the approved plan; never default to open-to-world public access.
AGENTICES_CREATE_ARGS=(
  --profile "$AGENTICES_PROFILE" --region "$AGENTICES_API_REGION"
  --endpoint "$AGENTICES_CONTROL_ENDPOINT" --app-name "$AGENTICES_APP_NAME"
  --connect-timeout 10 --read-timeout 30 --user-agent "$SKILL_UA"
  --charge-type POSTPAY --scenario AI_GENERAL --biz-version 9.99.0
  --network "${AGENTICES_NETWORK_JSON:?Provide approved network JSON}"
)

# Local preview only; dummy password must never be used for formal creation.
aliyun agentices create-app "${AGENTICES_CREATE_ARGS[@]}" \
  --authentication '{"basicAuth":[{"password":"LocalPreviewOnly-Aa42!"}]}' \
  --dry-run true --cli-dry-run true \
  --client-token "${AGENTICES_VALIDATION_TOKEN:?Provide validation-only token}"

# Server-side validation; supply auth JSON through a secure channel.
aliyun agentices create-app "${AGENTICES_CREATE_ARGS[@]}" \
  --authentication "${AGENTICES_AUTH_JSON:?Provide auth JSON}" \
  --dry-run true --client-token "$AGENTICES_VALIDATION_TOKEN"
```

CLI authentication arguments may appear in local process arguments even when passed via environment variables or JSON strings. Choose an execution channel matching local credential policies (or hand off to the user or secure runner) and never echo live auth arguments. Record the validation `requestId` and re-run `list-apps` by name to confirm state; diagnose validation errors directly without probing with formal creation.

Sources: `PROV-CLI-CREATE`, `PROV-OBS-DRYRUN`.

<a id="create"></a>
## Submit One Formal Creation

Target API is `POST /openapi/agentic-es/instances`. Once resources, known vs unknown pricing aspects, networking, and retention are approved, submit once using the reviewed arguments and the dedicated formal creation `clientToken`:

```bash
aliyun agentices create-app "${AGENTICES_CREATE_ARGS[@]}" \
  --authentication "${AGENTICES_AUTH_JSON:?Provide auth JSON}" \
  --client-token "${AGENTICES_CREATE_TOKEN:?Provide and persist creation token}"
```

Never auto-retry when submission outcome is unknown. Record the redacted plan, fixed-purpose token, submission timestamp, and `requestId` (never auth JSON). Observed success payloads include `appId`, `appName`, `instanceId`, `regionId`, `status`, and `version`; initial `INIT` means accepted, not ready. If receipt fields mismatch or omit an identifiable ID, reconcile via exact app name and `requestId` first rather than generating a new name and submitting again.

Sources: `PROV-CLI-CREATE`, `PROV-OBS-CREATE`.

<a id="ready"></a>
## Separate Control-Plane and Data-Plane Verification

Poll `GetApp` within the task's waiting budget using the `appId` from the formal creation receipt:

```bash
aliyun agentices get-app \
  --profile "$AGENTICES_PROFILE" --region "$AGENTICES_API_REGION" \
  --endpoint "$AGENTICES_CONTROL_ENDPOINT" --app-id "${AGENTICES_APP_ID:?Use appId from formal receipt}" \
  --connect-timeout 10 --read-timeout 30 --user-agent "$SKILL_UA" \
  --cli-query '{requestId:requestId,app:result.{appId:appId,appName:appName,instanceId:instanceId,regionId:regionId,scenario:scenario,status:status,version:version,network:network,privateNetwork:privateNetwork}}'
```

Verify app name, `appId`, `instanceId`, environment, `9.99.0`/`AI_GENERAL`, status, and every returned network entry. If a terminal error occurs, returned network exposure exceeds the approved plan, or the wait budget expires, record the resource identity and stop this mutation path—never delete, recreate, or alter networking to hide the issue. A single observed `INIT -> ACTIVE` transition is not a readiness SLA.

Obtain real access endpoints and platform-returned username from `network`/`privateNetwork` rather than fabricating hostnames or assuming `elastic`. If diagnostics require reading the authentication username, filter out passwords and sensitive fields; observed username matched `appId`, but always verify from live readback.

Keep Kibana browser URLs separate from raw control-plane `network.domain`/`port` fields. Prefer full browser URLs confirmed by the user or console (including scheme and path); never blindly synthesize a public HTTP link with port `5601`, and never declare Kibana unavailable solely because probing port `5601` timed out. When HTTPS on the default port is confirmed, report that HTTPS URL (Dev Tools sits at `/app/dev_tools#/console/shell` under the confirmed base URL). Otherwise report the raw fields and note that the browser URL is pending confirmation. Track address return, page reachability, and login success separately; this reporting rule does not imply other regions were verified.

Only when data-plane read-only access is authorized and reachable, query the root endpoint `/` and `GET /_slice_collection` with the app credentials. The root endpoint verifies connectivity and kernel identity; HTTP `200` and an empty Collection list prove only that read and empty-app state. `ACTIVE`, HTTP `200`, and an empty Collection list do NOT substitute for Collection creation, indexing, search, or isolation verification—run those separately under authorization.

Sources: `PROV-CLI-GET`, `PROV-OBS-CREATE`, `PROV-OBS-DATA`.

<a id="reconcile"></a>
## Failures, Timeouts, and Bounded Stopping

| Evidence or Gap | Minimal Next Step and Criteria |
| --- | --- |
| Unknown local CLI command, missing flag, or endpoint | Verify `agentices` plugin version and `--help`; do not call local errors server rejections, and do not switch products when the plugin is missing. |
| `InvalidVersion` or error requesting a dedicated product API | Check product, API version (`2026-10-15`), and dedicated `agentices` endpoint to restore exact routing; do not enumerate unrelated product versions. |
| `AccessDenied` or auth error | Preserve `requestId`, verify active profile identity and exact target permissions; full RAM definitions remain unconfirmed, so never grant wildcard policies. |
| Server validation failure | Map raw error to the current contract; deliver the minimal gap if unresolved rather than probing with formal creation. |
| Validation returned `instanceId` | Reconcile exact name and formal existence via `ListApps`; never treat validation as formal creation. |
| Formal submission timed out, dropped, or unparseable | Preserve token, app name, and timestamp, and reconcile with `ListApps`/`GetApp`; verify identity if found, or stop and escalate if still ambiguous—never auto-resubmit. |
| Stuck in `INIT` or detail mismatch | Poll within budget; on expiry keep `appId` and last status without promising readiness SLAs or auto-recreating. |
| Data plane unreachable after `ACTIVE` | Check returned endpoint, credential-to-app ownership, IP whitelist, protocol, and network separately; never silently widen access. |
| Unverifiable user budget/quota constraint or missing required business config | State the concrete blocker and resolve only that constraint; do not turn unknown pricing, retention windows, or cleanup owners into universal creation blockers. |

`clientToken` expressiveness and a single successful request do not prove server-side idempotency retention, replay, or concurrency semantics—keep those as open gaps. For cleanup, verify task ownership and explicit release authorization first; this guide does not verify or supply a `DeleteApp` workflow.

Sources: `PROV-CLI-CREATE`, `PROV-CLI-LIST`, `PROV-CLI-GET`, `PROV-OBS-DRYRUN`, `PROV-OBS-CREATE`.
