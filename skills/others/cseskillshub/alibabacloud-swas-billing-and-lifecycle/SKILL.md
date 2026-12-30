---
name: alibabacloud-swas-billing-and-lifecycle
description: |
  Read-only rule guidance for Alibaba Cloud Simple Application Server (SWAS) refund, unsubscribe and lifecycle. Use when the customer asks to unsubscribe or refund, mentions the five-day no-reason refund, asks how much is refundable or why it is zero, reports a refund not received, asks about promotional/new-customer eligibility after refund, accidental unsubscribe and data recovery, expiry release, overdue shutdown, renewal, downgrade, region change, account transfer or migration to ECS. Explains refund types/annual quota, refundable-amount caliber, self-service path and page blockers, irreversible consequences with snapshot/image/IP inventory, arrival and invoice-quota rules, and warns promotional eligibility is not restored. Strictly read-only: money and irreversible actions are guidance only, the customer submits personally with the primary account, and the skill never executes or promises an amount. No write actions.
---

# SWAS Billing and Lifecycle Rule Guidance

## Execution Principle

- **MANDATORY**: every diagnosis and disposition MUST run through the single entry `scripts/swas_p3.py`. **ABSOLUTE PROHIBITION**: bypassing the entry to assemble cloud API calls yourself, or concluding without it.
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
| `--state-json` | optional | host-maintained multi-turn session state JSON (history and context only) |
| `--forward` | optional | allow one-hop handoff to the owning SWAS peer pack when it is present beside this package; otherwise return a handoff notice |
| `--json` / `--out` | optional | structured JSON output |
| `--self-test` | optional | inline boundary assertions (normal / boundary / illegal inputs) |

## Module Index

| File | Purpose |
|---|---|
| `scripts/swas_p3.py` | single entry and orchestration |
| `scripts/_cli.py` | cloud API throat: default credential chain, timeout, retry, masking, UA, strict read-only gate |
| `scripts/_guardrails.py` | identity gate, product gate, action decision, degraded floor, honest escalation, rebuttal withdrawal |
| `scripts/_routing.py` | lexical candidates, semantic dispatch, ambiguity pending |
| `scripts/_intents.py` | intent recognition, five-state disposition, clarify budget <=2, ledger validation |
| `scripts/_anchors.py` | frozen doc anchors: sha256 check, probe-OK required before citing, no runtime fetching |
| `scripts/_report.py` | dual-layer report: plain customer conclusion plus structured JSON; read-only diagnostics only |
| `scripts/areas/refund/run.py` | check chain E0-E11 and decision rules for refund (E2 page-error branches and non-full-refund count-limit caliber added 2026-12-16) |
| `scripts/areas/_bill_common.py` | shared S8/S9 billing core: locate/internal-gap/money-boundary disciplines (2026-12-16) |
| `scripts/areas/bill_renew/run.py` | billing/renew-price chain (2026-12-16) |
| `scripts/areas/bill_purchase/run.py` | billing/purchase-promo chain with Buy-only price probe (2026-12-16) |
| `scripts/areas/bill_expire/run.py` | billing/expiry-release chain (2026-12-16) |
| `scripts/areas/bill_overdue/run.py` | billing/overdue-bill chain (2026-12-16) |
| `scripts/areas/bill_upgrade/run.py` | billing/upgrade-downgrade chain with cross-family filter (2026-12-16) |
| `scripts/areas/migrate_ecs_bill/run.py` | migration/to-ECS billing view (2026-12-16) |
| `scripts/areas/migrate_region_bill/run.py` | migration/cross-region billing view (2026-12-16) |
| `scripts/areas/migrate_account_bill/run.py` | migration/cross-account billing view (2026-12-16) |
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
2. Evidence: use official rules and read-only account/instance facts; when data is unavailable, record `unverified` and never promise an amount.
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

- Official wording outranks ticket wording. Known wrong ticket claims (snapshot billing, "no data disk can be added", the ECS 15-day retention rule) are listed under `corrects` in `references/capability-limits.json`.
- Numbers without an official anchor (refund quota threshold, consumed-amount formula, whether throttling can be released manually) MUST NOT be stated to customers.
- Money and irreversible actions are guidance only; never promise a refundable amount or claim any change succeeded; the customer performs all actions personally.

## Examples

```bash
python3 scripts/swas_p3.py --self-test
python3 scripts/swas_p3.py --question "<customer first question>" --instance-id <32hex> --region cn-hangzhou \
  --facts '{"bandwidth_complaint": true}' --json
```
