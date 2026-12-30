---
name: alibabacloud-swas-connect-and-performance
description: |
  Read-only diagnostics for Alibaba Cloud Simple Application Server (SWAS) login, firewall, bandwidth and performance. Use when SSH, Workbench or Windows remote desktop fails; a firewall port is open but unreachable, or port/rule guidance is needed; bandwidth is saturated/throttled, transfer is slow, packet loss/latency/disconnects or traffic overflow occurs; the server freezes/crashes or CPU/memory is high. Checks instance status, firewall rules, plan bandwidth/traffic and monitoring; separates spec limits, business saturation, customer-side and cross-border links; escalates what APIs cannot confirm. Strictly read-only: no write actions, no command execution and no snapshots; all changes are guidance only for the customer to perform in the console. Not for disk resize, snapshots, BT panel, site app, refunds or billing.
---

# SWAS Connect, Access and Performance Diagnostics

## Execution Principle

- **MANDATORY**: every diagnosis and disposition MUST run through the single entry `scripts/swas_p1.py`. **ABSOLUTE PROHIBITION**: bypassing the entry to assemble cloud API calls yourself, or concluding without it.
- **MANDATORY**: decision logic (thresholds, branches, convergence order, red lines) lives in `scripts/` and the declarative files under `references/`. **ABSOLUTE PROHIBITION**: inferring a root cause from this prose alone.
- **ABSOLUTE PROHIBITION**: a lexical hit must never dispatch a scene. Dispatch requires the `semantic_requires` predicates in `references/routing-table.json`; ambiguity yields `pending_main` plus one clarification.
- **ABSOLUTE PROHIBITION**: fabricating API names, parameter names, response fields, ticket ids, document URLs, console paths or numeric rules.
- Customer-facing trigger wording is Chinese; the canonical token list lives in `references/routing-table.json` (machine-readable), not in this file.

## Credentials

- **Credential order (MANDATORY)**: 1) explicit `--profile` (aliyun CLI credential chain); 2) `ALIBABACLOUD_PROFILE`; 3) the aliyun CLI default credential chain (which may resolve environment variables / credentials file internally); the optional `--assume-role` STS leg uses a CLI `RamRoleArn` profile and fails closed unless the principal is the expected `AssumedRoleUser`.
- **ABSOLUTE PROHIBITION**: hardcoding, prompting for, or passing access keys or tokens on the command line, or reading/printing AK/SK environment variables directly in skill code. The CLI credential chain owns environment-variable fallback.
- **HTTP fallback (MANDATORY)**: only when `aliyun` CLI is unavailable (or `SWAS_API_BACKEND=http`), only `auto-read` APIs may use in-memory read HTTP signing (`_http_fallback`); RamRoleArn/AssumeRole profiles fail closed without CLI; credentials are never printed, persisted or cached; non-read actions never use HTTP.
- **ABSOLUTE PROHIBITION**: printing access keys, tokens, passwords or private keys in cleartext. All output and logs are masked.
- Any credential cache file MUST be mode `0600`.
- The entry runs an identity gate first; failure exits 3 and MUST NOT be silently treated as "no problem found".
- The optional STS leg reads only the non-secret profile metadata fields (`name`, `mode`, `ram_role_arn`, `ram_session_name`, `region_id`) from the existing aliyun CLI profile configuration to locate a `RamRoleArn` profile; it never reads or prints access keys, and fails closed when no matching profile exists.
- **Account scope**: results reflect only the account of the current credential. An empty result under an assumed role does not mean "no issue"; this MUST be stated explicitly.
- **Region resolution (MANDATORY)**: never guess `cn-hangzhou` for instance lookups. If the customer/Agent supplies a region, verify there; otherwise use the shared read lookup (`ListRegions` then per-region `ListInstances`, bounded scan) and cache the resolved region. Distinguish "not found in scanned regions" from an API/permission failure; never fabricate instance status.

## Read-Only Boundary and User Confirmation

- **MANDATORY**: this package is strictly read-only. Only `auto-read` cloud API calls may execute. `guide-only` and `forbidden` actions are **never executed**.
- **ABSOLUTE PROHIBITION**: executing or offering to execute any create/modify/delete/reboot/reset/firewall/command/snapshot write action. All changes are customer self-service guidance only.
- **ABSOLUTE PROHIBITION**: asking for panel, server or database credentials (even via a "confidential send" channel). If the customer already pasted them, advise rotate/redact the password and the panel security entry.
- Firewall changes (allow/disable/delete) are console guidance only; never claim a change was made or offer delegated execution.
- Forbidden classes (financial proxy / credential / other account) are refused: never hand off, never submit a ticket for them.

## Capability Profile (Read-Only)

- Capability table: `references/action-capabilities.base.json`; only read-only profile `swas_read_v0` exists.
- Change requests get self-service console guidance plus the short read-only boundary notice (`selfserve_readonly`) - never executed, never claimed.
- Unknown `--capability-profile` values fail closed to `swas_read_v0` with `profile_unknown=true`.
- There is no change execution path or command execution path in this package.

## Trigger Conditions

See the frontmatter description. Product gating takes precedence over symptom matching: a bare 32-hex id belongs to SWAS; `i-` / `d-` forms belong to ECS and MUST be handed off honestly rather than coerced.

## Input Parameters

| Flag | Required | Meaning |
|---|---|---|
| `--question` | one of question / instance-id | customer first question or demand, verbatim |
| `--instance-id` | one of question / instance-id | SWAS instance id (bare 32 hex) |
| `--region` | recommended | region id; defaults to env or cn-hangzhou |
| `--facts` | recommended | semantic fact JSON extracted by the Agent, feeds `semantic_requires` |
| `--product-hint` | optional | ticket product field, used by the product gate |
| `--client-cidr` | optional | customer egress IP/mask used only to match read-only firewall source scope |
| `--guest-fs-gib` | optional | in-guest filesystem size reported by the customer |
| `--state-json` | optional | host-maintained multi-turn session state JSON (history and context only) |
| `--forward` | optional | allow one-hop handoff to the owning SWAS peer pack when it is present beside this package; otherwise return a handoff notice |
| `--json` / `--out` | optional | structured JSON output |
| `--self-test` | optional | inline boundary assertions (normal / boundary / illegal inputs) |

## Module Index

| File | Purpose |
|---|---|
| `scripts/swas_p1.py` | single entry and orchestration |
| `scripts/_cli.py` | cloud API throat: default credential chain, timeout, retry, masking, UA, strict read-only gate |
| `scripts/_guardrails.py` | identity gate, product gate, action decision, degraded floor, honest escalation, rebuttal withdrawal |
| `scripts/_routing.py` | lexical candidates, semantic dispatch, ambiguity pending |
| `scripts/_intents.py` | intent recognition, five-state disposition, clarify budget <=2, ledger validation |
| `scripts/_cloudassistant.py` | in-guest evidence policy: channel A only (customer self-executes read-only commands and pastes output); no command execution API |
| `scripts/_anchors.py` | frozen doc anchors: sha256 check, probe-OK required before citing, no runtime fetching |
| `scripts/_report.py` | dual-layer report: plain customer conclusion plus structured JSON; read-only diagnostics only |
| `scripts/areas/bandwidth/run.py` | check chain B1-B12 and decision rules for bandwidth (B10 IO/memory watermark, B11 DNS pointing, B12 protocol-layer self-proof added 2026-12-16) |
| `scripts/areas/_perf_common.py` | shared S4 performance core: metric whitelist, state gate, process-locate/reboot/internal-gap disciplines (2026-12-16) |
| `scripts/areas/perf_cpu/run.py` | perf/CPU-memory-high check chain (2026-12-16) |
| `scripts/areas/perf_crash/run.py` | perf/freeze-crash check chain K1-K10 (2026-12-16) |
| `scripts/areas/perf_expect/run.py` | perf/below-expectation check chain with spec-reserve caliber (2026-12-16) |
| `scripts/areas/_connect_common.py` | shared S1 connect core: firewall three-way verdict, local TCP probe, credential redline, snapshot-before-risk, rescue/Workbench calibers (2026-12-16) |
| `scripts/areas/connect_login/run.py` | connect/generic-login-failure triage chain (2026-12-16) |
| `scripts/areas/connect_ssh/run.py` | connect/SSH-failure check chain (2026-12-16) |
| `scripts/areas/connect_workbench/run.py` | connect/Workbench check chain (2026-12-16) |
| `scripts/areas/connect_power/run.py` | connect/instance-power-anomaly check chain (2026-12-16) |
| `scripts/areas/connect_windows/run.py` | connect/Windows-RDP check chain (2026-12-16) |
| `scripts/areas/connect_password/run.py` | connect/password-reset-and-credentials check chain (2026-12-16) |
| `scripts/areas/firewall_rules/run.py` | firewall/rule-config chain: paged read, quota guidance, console-only change guidance (2026-12-16) |
| `scripts/areas/net_loss/run.py` | bandwidth/packet-loss-latency chain with protocol-layer self-proof (2026-12-16) |
| `scripts/areas/net_ip/run.py` | bandwidth/public-IP-and-network-attributes chain (2026-12-16); route-trace OCR and pcap-delegation branches (2026-12-23) |
| `scripts/areas/_route_evidence.py` | route-trace OCR/text evidence parser and bounded public IP registry lookup (read, fail-open) |
| `scripts/areas/net_flow/run.py` | bandwidth/traffic-package-and-overflow chain (2026-12-16) |
| `scripts/areas/net_site/run.py` | bandwidth/site-unreachable layered triage chain (2026-12-16) |
| `scripts/areas/net_crossborder/run.py` | bandwidth/cross-border-and-region chain (2026-12-16) |
| `scripts/areas/perf_diskio/run.py` | perf/disk-IO-saturation chain, IOPS-only with atop/iostat self-proof (2026-12-16) |
| `scripts/areas/port_open/run.py` | firewall/port-open three-layer chain: cloud firewall + local probe + guest/OS layer, console-only change guidance (2026-12-16) |
| `scripts/areas/os_firewall/run.py` | firewall/OS-firewall guest-layer check node pointing to port-open carrier (2026-12-16) |
| `scripts/areas/_stub.py` | unbuilt domains: direction plus clarification plus convergence; never hard-answers |
| `references/routing-table.json` | subscene tokens and semantic dispatch predicates |
| `references/intent-signatures.json` | intent signatures, five states, non-diagnostic fixed exits, dual-track caliber |
| `references/action-classes.json` | read-only action gate and forbidden classes |
| `references/capability-gaps.json` | SG gap ledger with forbidden_claims and downgrade_to |
| `references/capability-limits.json` | CL capability boundaries with alternatives, evidence and grade |
| `references/doc-anchors.json` | frozen official anchors (sha256, probe, verified_date) |
| `references/selfcheck-first.json` | self-check first / must ask customer / not self-checkable |
| `references/symptom-ownership.json` | symptom ownership and handoff targets |
| `references/cross-domain-consult.json` | cross-domain consultative answers (no hop counted) |
| `references/ram-policies.md` | concrete RAM action list, no wildcards |

## Orchestration

Identity gate -> product/id gate -> routing (candidates -> semantic dispatch -> ambiguity pending) -> area implementation -> intent ledger validation -> dual-layer report.
Unbuilt domains go through `_stub`, which gives direction, required inputs and a convergence path, and never hard-answers.
Cross-pack handoff is one hop: when another SWAS package owns the scene, the entry returns a handoff record, or forwards once with `--forward` when the peer entry is available. When the peer package is not installed, give only the public skill page `https://skills.aliyun.com/skills/<peer-skill>` and download link `https://skills.aliyun.com/api/public/skills/<peer-skill>/download`, guiding the customer to download and install it personally; this skill never downloads or executes another skill.

## Execution Flow

1. Cloud-side non-mutating self-check (instance, plan, traffic package, monitoring, firewall, disks, snapshots, modifiable plans). **Never ask the customer for what can be self-checked.**
2. In-guest evidence uses channel A only: the customer runs non-mutating commands and pastes output back. Command execution and channel B are not shipped in this read-only package.
3. Apply the thresholds and convergence order implemented in the scene. Insufficient evidence is recorded as `unverified`; **never hard-judge**.
4. Changes: never executed. Every change request is answered with console guidance and the read-only boundary notice.
5. Close with root-cause explanation, resolution steps, self-verification method and official doc links (probe-OK anchors only).

## Observability

- Every CLI call passes `--user-agent` with the UA template `AlibabaCloud-Agent-Skills/{skill}/{session-id} skill-version/{version}`, where `{skill}` is this package name and `{version}` comes from `references/manifest.json`.
- `session-id` is a per-run 32-hex value; only its last 4 characters are logged.
- Structured JSON records `api_calls` (with form=plugin/rpc and tier), `api_blocked`, `api_fallbacks`, `errors`, `cmds` (executed/guided), `verified`, `readback_count`, `degraded`, `ledger_ok`.
- Falling back from plugin form to RPC form MUST leave a `[WARN]` trace.
- HTTP fallback (only when `aliyun` CLI is unavailable, `auto-read` actions only) and cross-product read calls MUST be recorded in `api_calls` (form=http/rpc) and `http_fallbacks`; `RamRoleArn` profiles MUST fail closed over HTTP.
- Customer replies MUST be personalized from structured read `api_facts` (API results), not overwritten by static KB text; `findings` stays internal.
- Fact Plane states MUST be one of `ok / partial / empty / unavailable / permission_denied`; `empty` / `unavailable` / `permission_denied` MUST NOT be phrased as resource absence, and customer replies MUST NOT claim an unverified read/check/execution.

## Important Notes

- **Route-trace OCR/text evidence**: when the customer provides a tracetcp/tracert/traceroute screenshot (OCR) or pasted output, acknowledge the visible timeout/hop evidence and OCR limits before asking for generic probes. For public hop IPs parsed from that text, the skill may call public **RDAP/ipinfo** read HTTPS endpoints (bounded timeout, no credentials/ticket/account data, raw IP never printed or persisted; failure degrades silently). Results are public-registration clues only - they never prove cross-border policy, international-egress status or platform ACL faults; escalate to a network specialist.
- **Binary pcap/pcapng delegation**: this skill does NOT parse binary captures. Direct the customer to the online `alibabacloud-pcap-analyzer` skill with a local `.pcap/.pcapng` path (local scapy read, no outbound calls; covers TCP throughput/window/RTT/retransmission, FIN/RST, failed handshake, IPsec/IKE, MTU, DNS, TLS handshake, ICMP, zero-window; encrypted payloads are not visible and complete TCP streams are needed). This skill handles only route-trace OCR/text and pasted tcpdump text.
- **Cloud assistant Output is capped at 24 KB**; the excess is truncated and discarded. `InvocationStatus=Success` or `ExitCode=0` does **not** prove the evidence is complete; truncation MUST be detected explicitly and the conclusion downgraded.
- **Output encoding: the official metadata claims UTF-8 plaintext with no Base64 decoding, but a real run on 2026-12-14 returned Base64** (`ODg4OAo=` -> `8888`). Decode adaptively: only decode when the payload is valid Base64 and yields valid UTF-8, otherwise keep it as-is, and record which form was used. Never assume either form.
- `DescribeMonitorData.Datapoints` is a **JSON string**; `Period` is 60/300/900; the window is at most 31 days; `FLOW_USED` forces Period 3600.
- **MetricName whitelist (verified 2026-12-16)**: only the 8 official metrics are accepted; an out-of-list MetricName returns **500 InternalError** (not a clean 4xx). Never pass through arbitrary metric names; treat 500 as an API fault, not "no data". `Period` is lenient in practice (120 also accepted) - use documented values and trust the returned `Period` field.
- **Firewall rule quota (verified 2026-12-16)**: at the per-instance rule cap the API returns **403 FirewallRuleLimitExceed**. Check `ListFirewallRules.TotalCount` and guide the customer to clean up old rules in the console; this skill never creates or deletes rules.
- **Snapshot creation is not instant (verified 2026-12-16)**: a system-disk snapshot took ~100s to reach `accomplished`. This skill only guides snapshot creation and never executes it; if the customer reports starting one, poll `ListSnapshots` before treating it as complete.
- **List APIs paginate with default PageSize=10**: a single call silently truncates (verified TotalCount=61 firewall rules vs 10 returned). Always page through to TotalCount before judging absence.
- `DiskType` is returned **lowercase** (`system`/`data`) in real responses although metadata says `System`/`Data`; compare case-insensitively.
- `ListInstancePlansModification` returns **cross-family plans**; filter by the instance's PlanType + disk category + platform, because cross-family and cross-disk-type upgrades are forbidden.
- Firewall rule guidance must specify a minimal per-rule source scope (never 0.0.0.0/0 for database ports).
- `ListInstancesTrafficPackages` requires **both** `RegionId` and `InstanceIds`; `TrafficOverflow` is in **Bytes** and any conversion MUST be declared.
- `ListInstances` requires `RegionId` and is auto-read. Instance lookup resolves the region first (hint -> cache -> `ListRegions` + bounded scan) and never defaults to `cn-hangzhou`.
- A data-disk snapshot may have an empty `InstanceId`; filtering by InstanceId alone misses it, so ownership MUST be resolved via the source disk.
- "Full" means about 100%; 90% may only be called "high". Metric-level success is not business recovery; closing requires business-level confirmation.
- Official wording outranks ticket wording. Known wrong ticket claims (snapshot billing, "no data disk can be added", the ECS 15-day retention rule) are listed under `corrects` in `references/capability-limits.json`.
- Numbers without an official anchor (refund quota threshold, consumed-amount formula, whether throttling can be released manually) MUST NOT be stated to customers.

- Always return STATUS, key evidence, and next steps in the final answer.

## Examples

```bash
python3 scripts/swas_p1.py --self-test
python3 scripts/swas_p1.py --question "<customer first question>" --instance-id <32hex> --region cn-hangzhou \
  --facts '{"bandwidth_complaint": true}' --json
python3 scripts/swas_p1.py --scene '<scene key from references/routing-table.json>' --instance-id <32hex> \
  --region cn-hangzhou --domain <customer domain> --facts '{"packet_loss": true}' --json
```
