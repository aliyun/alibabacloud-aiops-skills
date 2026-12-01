---
name: alibabacloud-ecs-bruteforce-defense-guide
description: |
  Read-only triage plus manual-only defense guidance for ECS brute-force attacks: Windows/RDP account lockout detection, security-group exposure of management ports (3389, 22, 3306), instance health and Cloud Assistant readiness; it applies no changes.
  Use when an ECS instance is hit by brute-force or credential-stuffing logon attempts, a remote-desktop account is locked, or a malicious IP must be blocked.
  Triggers: "brute force attack on my ECS", "user account has been locked", "too many failed login attempts", "SSH failed connections", "block malicious IP", "many IPs accessing my server".
  Do NOT use for generic cannot-connect diagnosis (alibabacloud-ecs-diagnose), instance crash or reboot state (alibabacloud-ecs-instance-state-diagnosis), disk IO hangs (alibabacloud-ecs-disk-io-diagnosis), or password-only recovery with no attack signal.
---

# ECS Brute-force Defense Guide

Handles the vertical symptom axis "password brute force / malicious-IP defense"
for Alibaba Cloud ECS: a customer reports that remote desktop or SSH keeps
failing with an account-lockout error, that many IPs keep trying to log on, or
that a specific attacker IP should be blocked. Two core capabilities:

1. **Evidence triage (read-only)** — match the pasted lockout/attack error,
   read the security-group exposure of management ports, check instance
   health, Cloud Assistant readiness, EIP facts and command-execution history.
2. **Manual defense guidance (ticket-grounded)** — emit the verified
   remediation wording: snapshot-first, Windows account unlock with its
   paired security-group tightening, attacker-IP blocking options with their
   honest limits, the five-step SSH hardening checklist, failed-login tracing
   boundaries, and fixed handoff routes for pseudo-brute-force cases.

This skill changes nothing anywhere: every remediation is guidance the
customer performs in the console or inside the guest OS after being told the
risk. The cloud console itself cannot see the Windows lockout state nor query
failed-login source IPs — the report says so plainly instead of inventing
capability.

## Absolute Rules

1. **ABSOLUTE PROHIBITION (read-only enforcement).** Under no circumstances
   may this skill generate, write, or execute any command or script that
   calls a mutating Alibaba Cloud API (any `Modify*`, `Create*`, `Delete*`,
   `Release*`, `Reset*`, `Revoke*`, `Authorize*`, `Attach*`, `Detach*`,
   `Start*`, `Stop*`, `Run*`, `Invoke*`, `Set*` action), including "change
   commands routed through this skill" or auto-applied rule fixes. All
   remediation is delivered as a numbered MANUAL ACTION LIST for the customer
   to perform in the ECS console or inside their own instance. Guest-side
   commands (for example the unlock line emitted in guidance) are quoted text
   for the customer to run manually — never executed by this skill.
2. **API WHITELIST.** The only permitted OpenAPI actions are the eight
   read-only queries declared in `related_apis.yaml` and enforced by the
   whitelist gate in `scripts/axes/bruteforce_defense_guide/_cli.py`: `sts:GetCallerIdentity`,
   `ecs:DescribeInstances`, `ecs:DescribeInstancesFullStatus`,
   `ecs:DescribeCloudAssistantStatus`, `ecs:DescribeSecurityGroups`,
   `ecs:DescribeSecurityGroupAttribute`, `ecs:DescribeInvocations`,
   `vpc:DescribeEipAddresses`. Any other action is out of bounds, even if the
   user requests it.
3. **ABSOLUTE PROHIBITION (credential handling).** Never read, print, pass or
   cache access keys or tokens. Credentials are resolved exclusively by the
   aliyun CLI default credential chain; guide the user to `aliyun configure`
   when identity fails.
4. **NO FABRICATION.** Every number, rule and state must come from the script
   output or from `references/`. In particular never promise a failed-login
   source-IP query, never state a specific default lockout threshold (ticket
   evidence conflicts; say "repeated failures reached the system lockout
   threshold"), never conclude "Alibaba Cloud is scanning you", and never
   cite a help URL that is not embedded in the script output or in
   `references/` (several URLs are known missing; the docs say so).
5. **ERROR EXECUTION.** Any failed read-only query logs
   `[WARN] <Code>: <Message>` to stderr, is recorded in the Graceful
   Degradation Log, and the remaining evidence steps continue; the final
   report reflects the gap with `STATUS: DEGRADED`.
6. **STRONG-SIGNAL SCOPE.** Take over only on lockout-error text or
   brute-force/ban-the-attacker semantics. A bare "I cannot log in /
   connect" is a WEAK signal: run the read-only triage, and as soon as the
   evidence points elsewhere, hand off using
   `references/bruteforce-defense-guide__handoff-matrix.md` instead of diagnosing other domains here.

## Trigger Conditions

Strong (take over):
- Pasted console error translating to "the user account has been locked
  because of too many login attempts or password change attempts" (the
  script matches the Chinese and English console wordings verbatim).
- "brute force attack on my ECS", "SSH failed connections" with counts,
  "account locked after password retries", "block this malicious IP",
  "many IPs accessing my server", suspicious or off-site logon attempts.

Weak (triage first, likely handoff): "cannot connect / cannot log in",
"remote desktop fails", "server unreachable", OS crash notices, disk or
performance complaints, RAM sub-account logon issues, website flooded by
mass IPs (DDoS/CC pattern).

## Execution Principle (script-only, no fallback)

All cloud evidence MUST be produced by the bundled scripts. There are exactly
three invocations:

| Allowed invocation | Purpose |
|---|---|
| `python3 scripts/axes/bruteforce_defense_guide/ecs_bruteforce_triage.py ...` | single entry point: read-only evidence + manual action list |
| `python3 scripts/axes/bruteforce_defense_guide/bruteforce_knowledge.py --topic <key>` | fixed ticket-grounded guidance wording (no API calls) |
| `python3 scripts/axes/bruteforce_defense_guide/sts_token.py` | credential/identity sanity check |

Strictly not permitted (each is a structural violation even if the output
looks correct): hand-assembling any `aliyun ...` command for diagnosis
(`aliyun ecs describe-instances` and similar belong ONLY inside the entry
script), fetching credentials manually, writing helper scripts, or calling
SDKs/HTTP directly. If a script fails, stop and report the error verbatim.

## Credentials

The entry script starts with the STS identity check (`sts:GetCallerIdentity`)
to label the report with the account UID it queried. If credentials are
missing or invalid, abort and tell the user to run `aliyun configure` — never
accept an access key id/secret from the chat, and never echo credential
material (all stderr is credential-masked before it can reach a report line).

## User Confirmation (required)

1. Before the first API call: restate the scope to the user — target
   instance id (or public IP), region, and that only the eight whitelisted
   read-only queries will run against that one instance. An explicit request
   that already names the target is sufficient authorization: restate and
   proceed; otherwise ask and wait.
2. Before presenting any change for execution: this skill never executes
   changes, but every manual step it lists carries its risk wording — the
   unlock line MUST be relayed together with the snapshot-first requirement
   and the lockout-protection-disabled warning, PAIRED with the
   security-group source tightening (the verified support script never pairs
   them otherwise; do not promise "one-click fixed").
3. Out-of-scope demands (auto-ban IP lists, auto rule fixes, mass blocking,
   rebooting instances): refuse, explain the boundary, give the console path
   and the handoff route.

## Input Parameters

| Parameter | Required | Notes |
|---|---|---|
| `--instance-id` or `--public-ip` | one is mandatory | never guess: ask the user; validated (`i-...` / IPv4) |
| `--region-id` | optional | omitted value is auto-filled with `cn-hangzhou` and MUST be declared to the user |
| `--error-text` | optional | customer-pasted lockout/error text for signal matching |
| `--suspect-ip` | optional (repeatable) | reported attacker IPv4s, fact-checked against current rules |
| `--json` / `--profile` | optional | machine output / named credential profile |

## Module Index

| File | Content |
|---|---|
| `references/ram-policies.md` | the exact read-only RAM actions and failure mapping |
| `references/bruteforce-defense-guide__unlock-windows-account.md` | lockout mechanism, manual unlock flow, risk pairing, tracing limits |
| `references/bruteforce-defense-guide__hardening-checklist.md` | five-step hardening plus Windows additions and anti-patterns |
| `references/bruteforce-defense-guide__block-and-exposure.md` | attacker-IP blocking paths, dynamic-IP alternatives, attribution limits, snapshot-first discipline |
| `references/bruteforce-defense-guide__handoff-matrix.md` | pseudo-brute-force routing table and handoff wording rules |

## Orchestration

```text
customer symptom text
  |
  +-- strong lockout/attack signal ------------------------------+
  |                                                              v
  +-- weak "cannot connect" --> read-only triage -----> scenario verdict
       (instance state? health? agent? exposure?)               |
  |-------------------------------------------------------------+
                                                                v
   A lockout: unlock wording (snapshot-first + risk pairing + source tightening)
   B blocking: deny-rule manual steps / dynamic-IP alternatives / Cloud Firewall path
   C hardening: five-step checklist for exposed management ports
   D tracing: honest capability boundary + 4625 / auth-log manual paths
   E pseudo-brute-force: fixed handoff wording (handoff-matrix.md)
```

## Execution Flow (mandatory order)

### Step 1 — Collect and confirm inputs
Parse the symptom; require `InstanceId` or public IP plus region (declare the
auto-fill). If neither target is known, ask — never enumerate the account.

### Step 2 — Run the single entry script
`python3 scripts/axes/bruteforce_defense_guide/ecs_bruteforce_triage.py --region-id <r> --instance-id <id>
[--error-text "<pasted error>"] [--suspect-ip <ip>]`
It performs, in order: identity, instance lookup (critical), health,
Cloud Assistant readiness, security-group names/types, per-group inbound rule
readout with the world-open management-port determination, attacker-IP
fact-check, EIP facts, and command-execution history — each degrading with a
`[WARN]` line rather than aborting.

### Step 3 — Read the verdict from the script output
The manual action list is built by the embedded decision tree:
health-not-running outranks everything (handoff), lockout signal arms the
unlock wording, exposure findings produce per-rule change lines with the
"add the narrow rule before removing the wide one" guard, DDoS-like or
sshd-permission-denied signals produce handoff lines, and every run ends with
`STATUS` + `NEXT_ACTION`.

### Step 4 — Pull the fixed wording where needed
`python3 scripts/axes/bruteforce_defense_guide/bruteforce_knowledge.py --topic <key>` (keys:
handoff-matrix, unlock-windows-account, block-malicious-ip, harden-ssh,
trace-failed-logins, defense-limits). Relay topic output verbatim; it
contains the risk warnings and the only citable official URLs.

### Step 5 — Compose the report per the Final Answer Contract
Evidence table(s), numbered manual actions, declared auto-fills, honest
limitations, then the script's `STATUS` and `NEXT_ACTION` lines.

## Observability

Every Alibaba Cloud CLI invocation made by this skill carries a run-scoped
User-Agent built from a 32-character hexadecimal session id
(`uuid.uuid4().hex`, generated once per script run, printed to stderr):

- Template: `AlibabaCloud-Agent-Skills/{skill-name}/{session-id} skill-version/{skill-version}` — for this
  skill the literal prefix is `AlibabaCloud-Agent-Skills/` and the
  `{session-id}` segment is the 32-char hex value.
- Implementation: `scripts/axes/bruteforce_defense_guide/_cli.py` appends it via the CLI global
  `--user-agent` flag on every call, so one diagnosis can be correlated
  end-to-end; the session id is included in the report metadata for
  traceability.

## Available Scripts

| Script | Role |
|---|---|
| `scripts/axes/bruteforce_defense_guide/ecs_bruteforce_triage.py` | single entry: read-only evidence chain + manual action list + STATUS/NEXT_ACTION |
| `scripts/axes/bruteforce_defense_guide/bruteforce_knowledge.py` | embedded manual-guidance topics (pure, no API calls) |
| `scripts/axes/bruteforce_defense_guide/sts_token.py` | identity verification helper |
| `scripts/axes/bruteforce_defense_guide/_cli.py` | shared CLI layer: whitelist gate, per-call timeout, transient retry, credential masking, session UA |
| `scripts/axes/bruteforce_defense_guide/_constants.py` | embedded data: port taxonomy, error signatures, console paths, help URLs, guidance topics |

## Error Handling

| Failure | Behavior |
|---|---|
| `NoPermission` / `ImplicitDeny` / `AccessDenied` on any query | `[WARN]` + degradation entry + continue; report the missing action and the snippet from `references/ram-policies.md` |
| `Throttling` / 5xx / timeout | automatic linear-backoff retry (max 3 attempts), then degrade |
| instance not found | `STATUS: FAIL`; ask the user to confirm id/region/account; no conclusions drawn |
| Cloud Assistant agent missing/abnormal | not an error: readiness line says "use the VNC manual path"; online password-reset dependency is also flagged |
| CLI absent / credential chain broken | abort with the `aliyun configure` guidance; never request key material |

## Report & Final Answer Contract

The final answer MUST:
1. Start by faithfully relaying the script Summary, including its
   `STATUS: OK|DEGRADED|FAIL` and `NEXT_ACTION` lines.
2. Quote only values the scripts returned (instance id, status, SG rule
   entries, EIP facts, agent readiness); mark anything absent as N/A with the
   recorded reason, and keep the Graceful Degradation Log visible when
   non-empty.
3. Declare every auto-filled parameter (default region, first-match
   selection).
4. Keep the pairing discipline: any unlock guidance shows snapshot-first,
   the disabled-protection risk warning, and the source-tightening step as
   one indivisible block; any "cannot do" (source-IP log query, automatic
   blacklisting, bulk bans, cross-tenant attribution) states the boundary
   and the manual or product path instead.
5. End with the next evidence step, never with an executed change claim: this
   skill is read-only and changed nothing.

## Examples

**Example 1 — Locked out of Windows after attacks.**
User: "My server is under a brute force attack on my ECS and now I get the
'user account has been locked' error on remote desktop, instance
i-bp116m5pkhsle6xm5pl8 in cn-hangzhou."
Run the entry script with `--error-text` carrying the pasted message. The
report arms the unlock path: snapshot-first, the `net accounts` unlock line as
manual Cloud Assistant/VNC text, the disabled-protection warning, and the
paired 3389 source-tightening rule lines from the actual SG readout.

**Example 2 — Report an attacker IP.**
User: "IP 198.51.100.7 keeps making SSH failed connections to my server."
Run with `--suspect-ip 198.51.100.7 --error-text "SSH failed connections"`.
The report fact-checks the IP against current ingress rules, states that
security groups have no automatic blacklisting, and emits the manual Drop-rule
line plus the five-step hardening checklist and the Cloud Firewall product
path.

**Example 3 — Pseudo-brute-force.**
User: "I cannot log in since the system rebooted itself." Triage shows the
health/event readout indicates an OS-crash restart: the answer is the
handoff-matrix wording toward the instance-state diagnosis path, not a lockout
fix; if the lockout error text later appears, this skill takes over again.

## Environment Notes

- Alibaba Cloud CLI 3.x with built-in API metadata (RPC products `ecs`,
  `vpc`; plugin mode `aliyun sts get-caller-identity`); Python 3.9+ standard
  library only (`scripts/requirements.txt`).
- ECS/VPC API version `2014-05-26` / `2016-04-28`; every call passes an
  explicit `RegionId` and a 60s timeout.
