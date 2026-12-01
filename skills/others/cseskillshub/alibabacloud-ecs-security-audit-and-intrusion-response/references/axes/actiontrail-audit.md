---
name: alibabacloud-ecs-actiontrail-audit
description: |
  Read-only ECS operation audit and change tracing: resolves the real region and status of an instance, maps the intended operation to its audit event name, checks the 90-day history window, and outputs the exact ActionTrail and ECS operation-record query paths.
  Use when a customer asks who operated an ECS resource, cannot find operation records, sees an instance stopped by itself, or wants remote login records.
  Triggers: "operation audit records", "who operated my ECS instance", "cannot find operation records", "instance stopped by itself", "remote login records", "ActionTrail change history".
  Do NOT use: intrusion or mining response goes to alibabacloud-mining-attack-diagnosis; instance start/stop state faults go to alibabacloud-ecs-instance-state-diagnosis; billing disputes and RAM permission diagnosis are out of scope.
---

# ECS ActionTrail Operation Audit and Change Trace

Answer the question "who did what to my ECS resource, when, from where, and where can I see the record" for Alibaba Cloud ECS: change-history tracing (bandwidth changes, snapshot rollbacks, stop/start, system-disk replacement), "stopped by itself with no record" discrimination, and login-record routing across the cloud, Workbench, and guest OS layers. The skill is strictly READ-ONLY: it verifies evidence through read-only ECS queries and outputs exact audit-console query entries; it never changes any cloud resource and never executes commands inside customer instances.

## Absolute Rules

1. **ABSOLUTE PROHIBITION (read-only enforcement):** Under NO circumstances may you generate, write, or execute any command or script calling a mutating cloud API - any action starting with `Modify*`, `Create*`, `Delete*`, `Release*`, `Reset*`, `Replace*`, `Attach*`, `Detach*`, `Reboot*`, `Start*`, `Stop*`, `Run*`, `Invoke*` - including commands "for the user to run manually". If the customer asks to change a configuration, create a trail, or release a resource, output the console path and the official document as manual guidance only, and declare that this skill is read-only.
2. **API WHITELIST:** The only cloud actions this skill may call (through the entry script) are the read-only queries `DescribeInstances`, `DescribeInstancesFullStatus`, `DescribeCloudAssistantStatus` (product `ecs`, API version `2014-05-26`) and the identity check `aliyun sts get-caller-identity`. Any other action - including any programmatic audit-event query action, which is NOT verified for this skill - is prohibited. Audit-record lookup is done by the customer in the console via the deep links the script produces.
3. **GUEST EXECUTION PROHIBITION:** This skill has NO remote execution channel. NEVER attempt to run commands inside a customer instance. Guest-OS login-record commands (`last`, authentication-log inspection, Windows Event Viewer steps) are OUTPUT AS SELF-CHECK GUIDANCE for the customer to run in their own session, per `references/actiontrail-audit__guest-log-guide.md`.
4. **NO FABRICATION:** Every conclusion must come from data actually returned by the read-only queries or from the embedded reference knowledge. Assert an audit event name ONLY when it is marked verified in `references/actiontrail-audit__event-name-map.md`, when the customer supplied it, or when it was read from the official catalog. If a query fails or returns empty, record the limitation - never invent records, operators, or timestamps.
5. **EXECUTION RULE FOR ERRORS:** On any API error, log `[WARN] <Code>: <Message>` to stderr and continue with the remaining queries - never silently skip a step or abort the whole run. Report permission denials with the literals `NoPermission` / `ImplicitDeny`, name the missing action, and point to `references/ram-policies.md`.
6. **SCOPE BOUNDARY:** Billing disputes, RAM authorization diagnosis, attack/intrusion emergency response, data recovery, compliance certification material, and cross-account or backend investigations are OUT of scope: recognize them and hand off per `references/actiontrail-audit__handoff-rules.md`. This skill has no backend or cross-account query capability - say so honestly instead of guessing.
7. **CRITICAL - MANDATORY EXECUTION:** All diagnosis MUST run through the entry script `scripts/axes/actiontrail_audit/ecs_operation_audit.py`. Do NOT hand-write bash or Python, do NOT issue individual `aliyun` CLI calls, do NOT skip steps. If you encounter errors, DO NOT attempt manual workarounds - the entry script handles retry and degradation internally; re-run it or report its output as-is.

## Quick Start - the one sanctioned command

```bash
cd <this-skill-root-directory>
python3 scripts/axes/actiontrail_audit/ecs_operation_audit.py --instance-id i-2ze23szdb68ddj9gsm3i --intent bandwidth-change
```

Optional: `--region <id>` (skip auto-discovery), `--start/--end YYYY-MM-DD`, `--resource-id d-.../eip-...`, `--event-name <PascalCase>`, `--os-type linux|windows`, `--json`, `--profile <name>`. Read the printed report and relay it; the report ends with `STATUS:` and `NEXT_ACTION:` lines that drive your next step.

## Trigger Conditions

Use this skill when the customer's own wording matches one of these phrases (the same list the `description` advertises):

- "operation audit records"
- "who operated my ECS instance"
- "cannot find operation records"
- "instance stopped by itself"
- "remote login records"
- "ActionTrail change history"

Customers state symptoms, not root causes: match on sentences like "who changed my bandwidth", "when was my disk rolled back", "my server shut down and there is no record", "how do I see who logged into my server". When the request is actually billing, permission, attack-emergency or capacity work, route per `references/actiontrail-audit__handoff-rules.md` instead.

## Execution Principle

All cloud evidence MUST be gathered by running the scripts under `scripts/`. The Agent is STRICTLY PROHIBITED from assembling its own `aliyun` CLI commands or bypassing the entry script - the scripts embed region probing, retry, error degradation, credential masking and observability guarantees that ad-hoc commands lack. Interpret the script output and compose the report; do not re-implement the queries. Knowledge answers (event names, console paths, guest commands) come from `references/` files, never from model memory alone. **Empty or not-found is a valid result - never react to it with a write.**

## Credentials

Credentials are resolved automatically by the aliyun CLI default credential chain (environment or the CLI config file). Do not read, print, or pass AK/SK/STS tokens explicitly; never accept credentials from the user or another script; never run credential-dumping commands. If the identity check fails, guide the user to run `aliyun configure` - never ask for AK/SK. Verify the caller identity with:

```bash
python3 scripts/axes/actiontrail_audit/sts_token.py
```

## User Confirmation

Because every action of this skill is strictly read-only, no confirmation gate is required before running the scripts. Confirmation discipline applies at the boundaries instead:

1. Guest-side self-check commands are always executed BY THE CUSTOMER in their own session - state this explicitly when giving them.
2. Any request that implies a change (release, reconfigure, delete logs, create a trail, reset a password) gets manual console guidance plus a risk note, never an executed or generated change command.
3. When the request falls into an out-of-scope axis (Absolute Rule 6), do not diagnose it - state the boundary and hand off.

## Input Parameters

- **Instance ID** (`--instance-id i-...`): primary target. Without it, guidance-only mode needs `--region` plus one of `--intent` / `--event-name` / `--resource-id`.
- **Region** (`--region`): optional - auto-discovered by probing common regions with the read-only instance query when omitted.
- **Intent** (`--intent`): operation intent, normalized onto the embedded map (`instance-stop`, `instance-start`, `bandwidth-change`, `snapshot-rollback`, `replace-system-disk`; free text accepted).
- **Time window** (`--start`, `--end`, `YYYY-MM-DD`): checked against the 90-day console retention window; defaults to the last 90 days when omitted.
- **UID**: never asked from the user - derived via `aliyun sts get-caller-identity` as a traceability label only.

**Auto-fill declaration requirement:** every auto-filled parameter (UID, region, default time window) MUST be explicitly declared in the final answer, e.g. "Region auto-discovered via DescribeInstances: cn-beijing". The script lists them in its "Information sources" section - relay that list verbatim.

## Orchestration

```mermaid
flowchart TD
  A[Customer symptom] --> B{Request class}
  B -->|change or operation records| C[Entry script: verify instance, real region, planned events]
  B -->|login records| D[Explain layer model, route OS branch]
  B -->|resource gone or stopped by itself| E[Three-source discrimination]
  B -->|billing, permission, attack, compliance| F[Handoff per boundary rules]
  C --> G[Map intent to verified audit event name]
  G --> H[Console deep links plus no-record checklist]
  E --> H
  D --> I[Customer-run guest self-check guidance]
  H --> J[Evidence report with STATUS and NEXT_ACTION]
  I --> J
  F --> J
```

The entry script gathers evidence; the reference modules interpret it:

1. Classify the request (record query vs login records vs resource-gone vs out-of-scope).
2. Run `scripts/axes/actiontrail_audit/ecs_operation_audit.py` and read `status`, findings, `auto_filled` and the degradation log.
3. Interpret through the modules: event names (M2), console entries (M3), guest layer (M4), empty results (M5), boundaries (M6); permissions (M1) when a call is denied.
4. Answer per the Report Output contract: evidence first, then guidance, then declared auto-fills.

### Exit codes (contract)

- `0` - the run produced a conclusion: `STATUS: OK`, or `STATUS: DEGRADED` when part of the evidence was unavailable (recorded in the Graceful Degradation Log; the conclusion is still usable).
- `1` - no usable conclusion: `STATUS: FAIL` (missing target, or every cloud query failed). `NEXT_ACTION` states what to ask or fix; never treat exit `1` as a successful diagnosis.
- `2` - argparse usage error only (malformed input).

## Execution Flow

1. **Step 1 - Scope confirmation.** Restate the target (resource ID, time window, suspected operation) and classify the request per Trigger Conditions. Out-of-scope axes are handed off immediately (Absolute Rule 6).
2. **Step 2 - Identity.** The entry script derives the UID label via `aliyun sts get-caller-identity`; on failure it warns and continues. `scripts/axes/actiontrail_audit/sts_token.py` is available for a standalone identity check.
3. **Step 3 - Evidence run.** Execute the Quick Start command with the customer's inputs. The script verifies the instance (existence, REAL region, OS, status, expiry), queries planned system events, and reports Cloud Assistant readiness as a fact.
4. **Step 4 - Interpretation.** Relay the mapped event name only if verified; give the region-scoped console deep links; apply the retention-window verdict; for "by itself" cases present the three-source discrimination from the report.
5. **Step 5 - Login-record routing.** For login/access questions, explain the layer model and give the OS-specific self-check guidance from `references/actiontrail-audit__guest-log-guide.md` - customer-run only (Absolute Rule 3).
6. **Step 6 - Report.** Produce the final answer per the Report Output contract, including every auto-filled parameter and the degradation log.

## Module Index

Reference modules, strictly 1:1 with the `references/` directory:

| Module | File | Responsibility |
|---|---|---|
| M1: RAM policies | [references/ram-policies.md](references/ram-policies.md) | Minimal read-only policy: the exact actions the scripts call, granting and permission-failure reporting |
| M2: Event name map | [references/actiontrail-audit__event-name-map.md](references/actiontrail-audit__event-name-map.md) | Intent to audit event name mapping; verified vs unverified entries; resource-name search method |
| M3: Query entry URLs | [references/actiontrail-audit__query-entry-urls.md](references/actiontrail-audit__query-entry-urls.md) | Audit console URL patterns, ECS Operation Records tab, long-retention trail delivery, Workbench login history, Security Center alerts, Orders page |
| M4: Guest log guide | [references/actiontrail-audit__guest-log-guide.md](references/actiontrail-audit__guest-log-guide.md) | Customer-run Linux/Windows login-record self-check commands and the layer model |
| M5: No-record troubleshooting | [references/actiontrail-audit__troubleshooting-no-records.md](references/actiontrail-audit__troubleshooting-no-records.md) | Ordered checklist for empty results; three-source discrimination; handoff material list |
| M6: Handoff rules | [references/actiontrail-audit__handoff-rules.md](references/actiontrail-audit__handoff-rules.md) | Boundary recognition table and handoff sentences for out-of-scope axes |

## Observability

All OpenAPI calls (invoked through the aliyun CLI by the scripts) include:

- **User-Agent template**: `AlibabaCloud-Agent-Skills/{skill-name}/{session-id} skill-version/{skill-version}`, where `{skill-name}` is `alibabacloud-ecs-actiontrail-audit`.
- **session-id**: a 32-character lowercase hex string (`uuid.uuid4().hex`), generated once per script run, cached for the whole run, and attached to every CLI invocation via the `--user-agent` flag so all calls of one diagnosis can be correlated.

The shared CLI layer (`scripts/axes/actiontrail_audit/_cli.py`) implements this automatically - documentation and code are both in place; there is no HTTP fallback backend.

## Report Output (Final Answer Contract)

The final answer MUST:

1. Start with the script banner `READ-ONLY SKILL - NO CHANGES WERE MADE` and relay the script's `Summary`, `STATUS` (`OK` / `DEGRADED` / `FAIL`) and `NEXT_ACTION` faithfully.
2. Quote only real values from the script output (instance facts, region, scheduled events, readiness); never re-derive or invent evidence.
3. Declare every auto-filled parameter (UID, region, default time window) with its source, relaying the script's "Information sources" section.
4. Give the region-scoped console deep link(s), the verified event name (only if verified), the retention-window verdict, and - for login questions - the customer-run guidance with the explicit statement that the customer executes it.
5. Include the Graceful Degradation Log entries when present; if the script's log was suppressed, append the section yourself before presenting.
6. For out-of-scope axes, end with the boundary statement and the handoff sentence from `references/actiontrail-audit__handoff-rules.md` instead of a diagnosis.

**MANDATORY POST-OUTPUT VERIFICATION:** before presenting, verify the answer contains the banner, the STATUS line, and the auto-fill declarations; if any is missing, append it. Never present raw JSON or the script's intermediate log as the final answer.

## Error Handling

| Error | Cause | Resolution |
|---|---|---|
| No credentials found | Default credential chain not configured | Guide the user to run `aliyun configure`; never ask for AK/SK |
| `NoPermission` / `ImplicitDeny` | RAM policy missing one of the four read actions | Name the missing action, point to [references/ram-policies.md](references/ram-policies.md), log `[WARN]`, continue with the remaining queries |
| `InvalidParameter` / malformed ID or date | Bad input format | Fix the format (`i-...`, `YYYY-MM-DD`) and re-run the entry script |
| `Throttling.User` | Request rate limited | Retried automatically with backoff (up to 3 attempts); then `[WARN]` and continue |
| `InternalError` / `ServiceUnavailable` | Transient service-side failure | Retried automatically; `[WARN]` and continue; never conclude "no record" from a single failed call |
| Instance not found | Released / expired / another account / wrong region | A valid finding, not an error: report the honest interpretations from the script and check the Orders-page guidance; NEVER react with a write |
| Empty audit search result | Region / event name / filters / window / delay | Walk the ordered checklist in [references/actiontrail-audit__troubleshooting-no-records.md](references/actiontrail-audit__troubleshooting-no-records.md) before concluding |

Every script ends with `STATUS: OK|DEGRADED|FAIL` and a `NEXT_ACTION:` line. Errors are raised as `CliError` in `Code: Message` form inside the shared CLI layer; all stderr text passes through credential masking before it can surface anywhere.

## Important Notes

- **90-day window**: the audit console and the ECS Operation Records tab cover the last 90 days by default; older history requires a trail created in advance to deliver logs to OSS or SLS (customer-side setup, guidance only).
- **Region pitfall**: the audit console defaults to a fixed region; always give the deep link for the instance's verified region.
- **Event-name pitfall**: guessed names (especially singular forms) return empty results; prefer resource-name search and verified names only.
- **Account scope**: results reflect ONLY the account of the current credential; an empty result never proves nothing happened in another account.
- **No backend capability**: cross-account movement, platform-side reallocation and deleted guest logs cannot be recovered or traced by this skill - state the limit and hand off with the material checklist.
- **Read-only operations**: only the four whitelisted read actions; nothing is ever modified.

## Examples

**Example 1 - who changed the bandwidth**

> User: "Someone upgraded the bandwidth of my instance i-2ze23szdb68ddj9gsm3i last month. Who operated it and when? I cannot find operation records."

```bash
python3 scripts/axes/actiontrail_audit/ecs_operation_audit.py --instance-id i-2ze23szdb68ddj9gsm3i --intent bandwidth-change --start 2026-07-01 --end 2026-07-31
```

Relay the verified region, the verified event name `ModifyInstanceNetworkSpec`, the region-scoped deep link, the retention-window verdict, and the no-record checklist; declare auto-filled parameters.

**Example 2 - stopped by itself, no record**

> User: "My server i-gw07uxxgbmxr8erk4il5 was stopped automatically and I see no operation record. Was it the system or a person?"

```bash
python3 scripts/axes/actiontrail_audit/ecs_operation_audit.py --instance-id i-gw07uxxgbmxr8erk4il5 --intent instance-stop
```

Present the three-source discrimination: planned system events from the read-only full-status query, the human-operation search entry (verified plural event name `StopInstances` plus resource-name search), and expiry facts (`ExpiredTime`, charge type). If none explains it, hand off with the material checklist.

**Example 3 - remote login records**

> User: "How can I check the remote login records of instance i-2zeap2ni6n9p24nhx99q? I suspect logins from another location."

```bash
python3 scripts/axes/actiontrail_audit/ecs_operation_audit.py --instance-id i-2zeap2ni6n9p24nhx99q
```

Explain the layer model first (the audit trail does NOT record OS logins), then give the OS-specific self-check guidance from `references/actiontrail-audit__guest-log-guide.md` for the customer to run, plus the Workbench login-history path and the Security Center alert entry; if an intrusion is confirmed, hand off per `references/actiontrail-audit__handoff-rules.md`.

## Available Scripts

| Script | Purpose |
|---|---|
| `scripts/axes/actiontrail_audit/ecs_operation_audit.py` | Single entry point: identity label, instance verification with region auto-discovery, planned system events, Cloud Assistant readiness, event-name mapping, console deep links, retention-window verdict, no-record checklist, login-record routing; `--json` for structured output, `--list-intents` for the embedded map |
| `scripts/axes/actiontrail_audit/sts_token.py` | Standalone caller-identity check via `aliyun sts get-caller-identity`; derives the UID traceability label |
| `scripts/axes/actiontrail_audit/_cli.py` | Shared CLI layer (internal): session-id User-Agent, per-call timeout, transient-error retry, credential masking - never run directly |
| `scripts/axes/actiontrail_audit/_constants.py` | Embedded constants (internal): limits, region probe list, verified event-name map, console/doc URLs, checklists - no data files exist in `scripts/` |

Dependencies: Python standard library only (see `scripts/requirements.txt`); the `aliyun` CLI is the only external binary.
