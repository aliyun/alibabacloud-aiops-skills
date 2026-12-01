---
name: alibabacloud-ecs-ess-scaling-group-guide
description: |
  Read-only Auto Scaling (ESS) guide: reads ECS-side facts for instances a scaling group launches, explains why an activity created none or an unusable one, and guides console fixes.
  Use when a scaling group, scaling configuration, scaling activity or scaling rule misbehaves.
  Triggers: "scaling group not creating instances", "scaling activity failed NoStock", "auto scaling instance not started", "scaling configuration hostname not applied", "lifecycle hook wait before release", "desired capacity not reached", "InvalidSystemDiskSize.LessThanImageSize", "health check released my instance".
  Do NOT use: single-instance spec change -> spec-change guide; CPU or memory hotspot -> bottleneck diagnosis; guest boot, SSH or Cloud Assistant faults -> repair guides; load balancer health check -> alibabacloud-lb-healthcheck; security group rules -> access control guide; RDS scaling, Log Service or Node.js errors -> those products.
---

# Auto Scaling (ESS) Scaling Group Guide

Read-only guidance for Alibaba Cloud Auto Scaling (ESS) scaling groups: why a scaling group did not create an instance, why a scaling activity failed, why an instance the group launched is unusable or was released again, why a scaling configuration field (hostname, instance name, bandwidth, user-data) does not appear to apply, how lifecycle hooks are supposed to wait before an instance joins or leaves service, and how a scaling group hands traffic to a load balancer.

The skill separates two layers that support tickets routinely confuse: the **cloud-side management plane** (does the instance exist, what is its management status, did the scaling activity succeed) and the **guest reality** (did the operating system boot, are agents running, what did the initialization script do). This skill reads the first layer and never touches the second: it does not connect into instances and does not run commands inside them. Guest-level questions become a customer self-check list or a named handoff.

## Absolute Rules

1. **ABSOLUTE PROHIBITION (read-only enforcement):** Under **NO** circumstances may this skill or the Agent generate, write or execute any mutating OpenAPI action or console change — no create / modify / update / delete / release / reset / replace / attach / detach / start / stop / reboot / set verb, and no mutating command "for the user to run manually" through this skill's scripts. Every remediation is delivered as **manual guidance** (console entry, object, field, expected result, rollback, re-verification) that the customer performs themselves.
2. **ABSOLUTE PROHIBITION (no in-guest execution):** Never run, generate or instruct the skill's own execution of any command inside a customer instance. This skill has no in-guest capability. When guest facts are needed, output the customer self-check list from [references/ess-scaling-group-guide__unhealthy-instance.md](references/ess-scaling-group-guide__unhealthy-instance.md) and state plainly that the skill obtained no guest-level evidence.
3. **API WHITELIST:** the only permitted OpenAPI actions are `ecs:DescribeInstances`, `ecs:DescribeInstanceStatus`, `ecs:DescribeAvailableResource` (all ECS, API version `2014-05-26`) plus `sts:GetCallerIdentity` for the identity label. Nothing else is authorized. Auto Scaling group / configuration / activity / lifecycle-hook reads are **not** called by this build: report those facts as customer-read console values, never as skill-measured values.
4. **CRITICAL — MANDATORY EXECUTION:** all cloud evidence MUST come from `scripts/axes/ess_scaling_group_guide/ess_group_check.py` (identity from `scripts/axes/ess_scaling_group_guide/sts_token.py`). The Agent is STRICTLY PROHIBITED from assembling its own `aliyun` CLI commands, from calling the OpenAPI portal directly, and from skipping the entry script. If you encounter errors, DO NOT attempt manual workarounds — the entry script handles retry and degradation internally and records what it could not read.
5. **ABSOLUTE PROHIBITION (credential handling):** never read, print, cache, accept or pass credential material. Credentials are resolved exclusively by the aliyun CLI default credential chain. If identity resolution fails, guide the customer to run `aliyun configure`; never ask for a key pair and never accept one from the user.
6. **NO FABRICATION:** every conclusion must come from a value the scripts actually returned or from an embedded reference module. Empty or failed reads are recorded as limitations. Never invent an instance status, an error code, an activity result, a capacity value, a document URL or a field name. Anything not measured is labelled customer-reported or unverified.
7. **EXECUTION RULE FOR ERRORS:** on any API error the script logs `[WARN] <Code>: <Message>` to stderr, records the failure in the degradation log and continues with the remaining reads. Never silently skip a step and never abort the whole run. A report is always produced with the evidence at hand.
8. **SCOPE BOUNDARY:** this skill covers scaling groups, scaling configurations, scaling activities, scaling rules, lifecycle hooks, the ECS-side facts of instances the group launches, and the group-to-load-balancer handoff. It does **not** cover the neighbours listed in the `Do NOT use` line of the frontmatter; for those, deliver the four-part handoff sentence from [references/ess-scaling-group-guide__handoff-boundaries.md](references/ess-scaling-group-guide__handoff-boundaries.md). Commercial topics (price comparison of instance types, billing-form conversion, order placement, discount or invoice requests) get a boundary statement and a console entry only — never a quote and never an execution.

## Trigger Conditions

Use this skill when the customer's own wording matches one of these phrases (the same list the frontmatter advertises):

- "scaling group not creating instances"
- "scaling activity failed NoStock"
- "auto scaling instance not started"
- "scaling configuration hostname not applied"
- "lifecycle hook wait before release"
- "desired capacity not reached"
- "InvalidSystemDiskSize.LessThanImageSize"
- "health check released my instance"

Equivalent customer wordings that also route here: the scaling group / scaling configuration / scaling activity / scaling rule / desired instance count vocabulary; "ESS did not scale out"; "the group is enabled but nothing was created"; "the new instance has no metrics and I cannot log in"; "the instance was released before my script finished"; "I edited the scaling configuration but the running instances did not change"; "can a subscription instance join a scaling group"; "scaled-out instances get no traffic".

Match on the customer's symptom sentence and on the error literal, not on product vocabulary — customers rarely name the mechanism. Two adjacent vocabularies must **not** route here: a single instance's spec change or capacity purchase, and a load balancer's own health-check / listener / weight internals. Both are handoffs (Absolute Rule 8).

## Execution Principle

All cloud evidence MUST be produced by running the scripts under `scripts/`. Read the script output, relay it faithfully and compose the report; do not re-implement the queries and do not re-derive the conclusions. Knowledge answers come from the reference modules listed in the Module Index or from the embedded guidance the entry script prints — never from model memory alone.

The Agent's only intelligence here is: map the customer's wording to one entry-script invocation, then transcribe the result. Judgement logic (layer order, degradation rules, capacity verdicts, routing keys) already lives inside the script as fixed behaviour.

## Observability

Every OpenAPI call the scripts make (through the aliyun CLI) carries:

- **User-Agent template**: `AlibabaCloud-Agent-Skills/{skill-name}/{session-id} skill-version/{skill-version}`, where `{skill-name}` is `alibabacloud-ecs-ess-scaling-group-guide`.
- **session-id**: a 32-character hex string produced by `uuid.uuid4().hex`, generated once per script run, cached for the rest of that run, and attached to the `--user-agent` argument of every single CLI invocation of the run — so all calls of one diagnosis can be correlated.

The shared CLI layer (`scripts/axes/ess_scaling_group_guide/_cli.py`) implements this automatically; the session-id is also echoed to stderr (`[_cli] session-id: ...`) and into the report header and the JSON payload (`session_id`). Each call additionally sets a per-call timeout (60 s by default) and runs the CLI as an argument list with standard input detached, so no call can hang or prompt.

Output contract of every script run:

- human-readable sections, or one JSON object with `--json`;
- a closing `STATUS: OK|DEGRADED|FAIL` line;
- a closing `NEXT_ACTION: <instruction>` line the Agent follows verbatim.

Exit codes: `0` a conclusion was produced (`OK` or `DEGRADED`), `1` no usable conclusion (`FAIL`, usually missing or malformed input), `2` argparse usage error only. Never present exit `1` as a successful diagnosis.

## Prerequisites

1. **aliyun CLI 3.x** — the only API channel. ECS actions run in built-in API metadata mode (`aliyun ecs describe-instances ...`); the identity read runs in plugin mode (`aliyun sts get-caller-identity`). No direct HTTP signing, no external Python SDK.
2. **Python 3.9+** — standard library only; see `scripts/requirements.txt`.
3. **Credentials** — resolved automatically by the aliyun CLI default credential chain (environment variables or the CLI configuration file). See the Credentials section.
4. **Inputs** — a region id plus at least one of: instance ids, an image id, an instance type (capacity mode), or a symptom category (guidance mode).

## Credentials

Credentials always come from the aliyun CLI default credential chain. This skill has **no** credential cache, writes no credential file, and accepts no credential argument beyond an optional `--profile <name>` selecting an already-configured CLI profile.

```bash
cd $SKILL_DIR
python3 scripts/axes/ess_scaling_group_guide/sts_token.py            # identity + UID traceability label
python3 scripts/axes/ess_scaling_group_guide/sts_token.py --json     # same, machine-readable
```

**Identity failure handling:** if the identity read fails, the credential chain is not configured or the profile lacks the grant. Guide the customer to run `aliyun configure` (or to attach the policy in [references/ram-policies.md](references/ram-policies.md)), report the literal error code returned by the platform (`NoPermission` or `ImplicitDeny`), name the missing action, and continue with the remaining reads. Never substitute a different word for the auth failure the platform actually returned.

## User Confirmation

Every action of this skill is strictly read-only, so no confirmation gate is required before running the scripts. Confirmation discipline applies to the **guidance this skill hands out** instead:

- Any step the customer is told to perform that changes something (edit a scaling configuration, add or edit a lifecycle hook, move an instance to Standby, change a security group reference, release or replace instances) MUST be delivered as a three-part instruction: **change impact**, **rollback path**, **re-verification action**. Never deliver a bare "do X".
- Moving an instance to Standby to preserve evidence MUST carry both reminders: the instance stops serving business traffic while in Standby, and it is no longer recycled by health checks — so it must be returned to service or removed deliberately afterwards.
- When the request itself is a change request ("add this instance to my group", "raise my desired capacity", "fix my security group"), do not execute anything: state the read-only boundary, give the console entry and the field to change, and give the re-verification read.

## Input Parameters

- **Region** (`--region`, required for the fact and capacity modes) — the region whose view the credential should read. Never guess it; if the customer did not give it, ask, or take it from an instance id they supplied and declare the assumption.
- **Instance ids** (`--instances i-a,i-b`) — the instances the scaling group launched (or should have launched).
- **Image id** (`--image-id m-...`) — optional; compare members launched from one image.
- **Instance type** (`--instance-type ecs.g7.large`) and optional **zone** (`--zone`) with **charge type** (`--charge-type PostPaid|PrePaid`, default `PostPaid`) — capacity mode. The charge type used is always declared in the report.
- **Symptom key** (`--symptom <key>`) — guidance mode; list the keys with `--list-symptoms`.
- **Labels, echoed only** (`--scaling-group asg-...`, `--scaling-configuration asc-...`, `--scaling-activity asa-...`, `--request-id ...`) — carried into the report for traceability. This skill does **not** query them; never present an echoed label as a measured fact.
- **UID** — never asked for: it is derived from the identity read and used only as a traceability label.

**Auto-fill declaration requirement:** whenever a parameter is auto-filled or assumed (region inferred from an instance id, charge type left at its default, UID derived from the identity read), the Agent MUST declare it explicitly in the report, for example "Region auto-filled to cn-hangzhou from instance id i-bp1...; charge type defaulted to PostPaid; UID auto-derived from the identity read."

## Orchestration

One read-only entry script gathers evidence or prints embedded guidance; the reference modules interpret it.

```mermaid
flowchart TD
    A[Customer symptom about a scaling group] --> B{Step 1 scope confirmation}
    B -->|adjacent scenario| H[Handoff per references/ess-scaling-group-guide__handoff-boundaries.md]
    B -->|in scope| C[Step 2 identity and visibility]
    C --> D[Step 3 route the symptom to one key]
    D --> E1[instance-facts mode: layered read of the launched instances]
    D --> E2[stock-check mode: capacity snapshot for the instance type]
    D --> E3[guidance mode: embedded steps for the symptom key]
    E1 --> F[Step 5 guidance plus customer self-check list]
    E2 --> F
    E3 --> F
    F --> G[Step 6 re-verification read and evidence-based report]
```

| Stage | Responsibility |
|---|---|
| Step 1 | Confirm the symptom really belongs to a scaling group; hand off adjacent scenarios |
| Step 2 | Verify identity, derive the UID label, fix the region and account view |
| Step 3 | Route the wording to exactly one symptom key |
| Step 4 | Run the matching read-only mode of the entry script |
| Step 5 | Relay embedded guidance; convert guest-level unknowns into a customer self-check list |
| Step 6 | Give the re-verification path and compose the report per the Final Answer Contract |

## Module Index

Reference modules, strictly 1:1 with the `references/` directory:

| Module | File | Responsibility |
|---|---|---|
| M1: RAM policies | [references/ram-policies.md](references/ram-policies.md) | Minimal read-only RAM action set, the auth-failure wording to use, and how to grant it |
| M2: Scaling activity failures | [references/ess-scaling-group-guide__scaling-activity-failures.md](references/ess-scaling-group-guide__scaling-activity-failures.md) | Why an activity produced no instance: capacity, image / instance-type / zone compatibility, disk size, quotas; "an accepted call is not a successful activity" |
| M3: Unusable or released instance | [references/ess-scaling-group-guide__unhealthy-instance.md](references/ess-scaling-group-guide__unhealthy-instance.md) | The layered order, scene preservation via Standby, the customer self-check list, and where the skill stops |
| M4: Lifecycle hooks | [references/ess-scaling-group-guide__lifecycle-hooks.md](references/ess-scaling-group-guide__lifecycle-hooks.md) | Graceful join and leave: hook transition types, the two timeout layers, configuration guidance and re-verification |
| M5: Scaling configuration effectiveness | [references/ess-scaling-group-guide__scaling-config-effectiveness.md](references/ess-scaling-group-guide__scaling-config-effectiveness.md) | Which fields apply only to later activities, hostname versus instance name, user-data observability, visibility scope |
| M6: Load balancer and traffic entry | [references/ess-scaling-group-guide__slb-and-scaling.md](references/ess-scaling-group-guide__slb-and-scaling.md) | Group-to-listener association, why self-hosted reverse proxies do not auto-learn backends, loopback endpoints, elastic IP scope |
| M7: Handoff boundaries | [references/ess-scaling-group-guide__handoff-boundaries.md](references/ess-scaling-group-guide__handoff-boundaries.md) | Neighbour scenarios, the recognition test for each, what this skill finishes before handing off, and the four-part handoff sentence |

## Execution Flow

### Step 1: Scope confirmation

Restate the symptom in one sentence and decide whether a scaling group is actually involved. If the customer's main complaint is a single instance's spec change, a CPU or memory hotspot inside one box, a login or boot failure with no scaling context, a load balancer's own health-check internals, or another product's mechanism, stop and deliver the handoff (Module M7). One quick in-axis exclusion is allowed before handing off: an `--instance-facts` read on the ids given, to confirm whether a scaling context exists at all.

### Step 2: Identity and visibility

```bash
cd $SKILL_DIR && python3 scripts/axes/ess_scaling_group_guide/sts_token.py
```

Confirm the account is the one the customer means, fix the region, and state the view explicitly: **all reads see only what the current credential's account and the given region show**. An empty result means "not visible in this view", never "deleted" or "nonexistent" — if a scaling group or scaling configuration id the customer supplied cannot be found, ask them to confirm the region, the account and the resource-group view before drawing any conclusion.

### Step 3: Route the symptom

```bash
cd $SKILL_DIR && python3 scripts/axes/ess_scaling_group_guide/ess_group_check.py --list-symptoms
```

Pick exactly one key: `scale-out-failed`, `instance-unavailable`, `graceful-change`, `config-not-applied`, `form-misconception`, `traffic-entry`, `monitoring-agent`, `compliance-security-group`, `out-of-scope`. If two apply, run the one that explains the customer's primary complaint first and say which one was deferred.

### Step 4: Cloud-side facts (read-only)

```bash
# Layered facts for the instances the group launched (or should have)
cd $SKILL_DIR && python3 scripts/axes/ess_scaling_group_guide/ess_group_check.py --region <region> \
    --instance-facts --instances <i-a,i-b> [--image-id <m-...>] \
    [--scaling-group <asg-...>] [--scaling-configuration <asc-...>] [--json]

# Capacity snapshot when an activity failed for lack of stock
cd $SKILL_DIR && python3 scripts/axes/ess_scaling_group_guide/ess_group_check.py --region <region> \
    --stock-check --instance-type <type> [--zone <zone>] [--charge-type PostPaid]
```

### Step 5: Guidance and the customer self-check list

```bash
cd $SKILL_DIR && python3 scripts/axes/ess_scaling_group_guide/ess_group_check.py --guidance --symptom <key>
```

Relay the printed steps verbatim in substance. Apply the layered discipline: report the cloud-side layers first, and only when those are clean turn guest-level unknowns into the customer self-check list, explicitly labelled as items the customer runs and pastes back. Where a scenario needs scene preservation (an instance that must not be recycled while it is investigated), give the Standby instruction with its impact, rollback and re-verification **before** the investigation steps.

### Step 6: Re-verification and report

Every recommendation ends with a re-verification the customer can perform and the skill can re-read: trigger one new scaling activity (or make the configuration change), then re-run the same `--instance-facts` or `--stock-check` command on the produced ids and compare. Capacity readings are a snapshot at query time and do not promise availability at the moment a later activity executes — say so whenever a stock conclusion is given. Then compose the report per the Final Answer Contract.

## Graceful Degradation Log

The script writes `[WARN] <action> failed: <Code>: <Message>` to stderr for every read that failed and repeats those entries in the report's degradation log, then sets `STATUS: DEGRADED` (or `FAIL` when nothing usable came back). The Agent MUST reproduce that log in the final report. If for any reason the warnings are not visible in the transcript, the Agent MUST append the degradation entries explicitly — a partial-evidence report that hides its gaps is a failure.

## Important Notes

- **Two layers, fixed order:** instance existence, then management-plane status, then the scaling-activity result, and only then guest-level hypotheses. Real tickets on this tier show that skipping the first two and blaming a missing monitoring or assistant agent produced a mis-diagnosis for an instance whose operating system never booted. `Running` is the platform's policy state; it does not prove the guest booted.
- **An accepted call is not a successful scaling:** a scaling activity is judged by its own result, not by whether the request was accepted. A returned activity id is a handle for the customer to read the activity detail with, not a success confirmation.
- **Configuration edits are templates:** changing a scaling configuration affects only instances created by later activities. Instances already in the group keep what they were launched with; replacing them is a customer-executed change.
- **Health checks recycle evidence:** an instance judged unhealthy can be released automatically, destroying the scene. Preserve it (Standby) before reproducing.
- **Group-side facts are customer-read in this build:** group existence, minimum / maximum / desired capacity, the referenced scaling configuration, bound listeners, hook configuration, activity history and in-group health status are not queried by this skill. Present them as values the customer reads in the Auto Scaling console, and label them as such.
- **Unverified literals stay unverified:** only the error literals with ticket evidence are interpreted (`NoStock` family, `InvalidSystemDiskSize.LessThanImageSize`). Any other error text is relayed verbatim from what was returned; never "complete" a partial code from memory.
- **Read-only operations:** only the four whitelisted actions in Absolute Rule 3; this skill never modifies anything and never runs inside an instance.

## Available Scripts

| Script | Purpose |
|---|---|
| `scripts/axes/ess_scaling_group_guide/ess_group_check.py` | Single entry point. Modes: `--instance-facts` (layered ECS-side facts for named instances and/or one image), `--stock-check` (capacity sellability snapshot for an instance type, optionally one zone), `--guidance --symptom <key>` (embedded guidance, offline), `--list-symptoms`. Labels `--scaling-group` / `--scaling-configuration` / `--scaling-activity` / `--request-id` are echoed into the report only. `--json` for machine-readable output, `--profile <name>` for an already-configured CLI profile. |
| `scripts/axes/ess_scaling_group_guide/sts_token.py` | Identity check via `aliyun sts get-caller-identity`; derives the UID traceability label. Human-readable by default, `--json` optional. |
| `scripts/axes/ess_scaling_group_guide/_cli.py` | Shared CLI layer (internal): one session-id User-Agent per run, argument-list subprocess with a per-call timeout, transient-error retry with backoff, credential masking of every error text, NextToken pagination guardrail. |
| `scripts/axes/ess_scaling_group_guide/_constants.py` | Embedded knowledge (internal): the read-only whitelist, layered order, degradation rules, customer self-check list, scene-preservation wording, evidence-backed error literals and the per-symptom guidance tables. Data is embedded as constants because `scripts/` holds executable code only. |

## Error Handling

| Error | Cause | Resolution |
|---|---|---|
| `aliyun CLI not found` | CLI not installed | Install the aliyun CLI, then run `aliyun configure`; the scripts never accept credential material |
| Identity read failed | Credential chain not configured | Run `aliyun configure`; the run continues with the UID label marked unresolved |
| `NoPermission` / `ImplicitDeny` | A whitelisted read action is not granted | Report the literal code, name the missing action, point to [references/ram-policies.md](references/ram-policies.md), continue with the remaining reads |
| `InvalidParameter` / malformed id | Bad region, instance, image, type or label format | The script exits `STATUS: FAIL` listing each rejected value; collect the correct input and rerun |
| `Throttling.User` | Rate limited | Retried automatically with backoff (up to 3 attempts), then logged as `[WARN]` and the run continues |
| `InternalError` / `ServiceUnavailable` | Transient service-side failure | Retried automatically, then `[WARN]`; never conclude "no problem" from one failed call |
| Empty result set | Not visible in this account / region / resource-group view | Report it as a visibility-scope question; never infer deletion |

All errors surface as `Code: Message` from the shared CLI layer, are masked for credential material before they reach any output, and end in the `STATUS` / `NEXT_ACTION` contract.

## Examples

**Example 1 — the scaling group created nothing**

> User: "My scaling group is enabled but it is not creating instances; the activity says NoStock. Region cn-hangzhou, type ecs.g7.large, group asg-bp1abcd1234."

```bash
python3 scripts/axes/ess_scaling_group_guide/ess_group_check.py --region cn-hangzhou --stock-check \
    --instance-type ecs.g7.large --scaling-group asg-bp1abcd1234
python3 scripts/axes/ess_scaling_group_guide/ess_group_check.py --guidance --symptom scale-out-failed
```

Report each zone's capacity verdict with the raw status fields, declare the charge type used, state that capacity is a query-time snapshot, then relay the guidance: read the activity's error text verbatim in the console, and choose among the customer-executed fixes (another instance type, more zones, an image published in this region, a larger system disk). Finish with the re-verification: one new activity plus a re-run of the same command.

**Example 2 — the instance the group launched is unusable**

> User: "Auto scaling launched i-bp1xyz987 in cn-shanghai 15 minutes ago, it never came up, there are no metrics and I cannot log in. Another instance from the same image is fine."

```bash
python3 scripts/axes/ess_scaling_group_guide/ess_group_check.py --region cn-shanghai --instance-facts \
    --instances i-bp1xyz987 --scaling-group asg-bp1abcd1234
python3 scripts/axes/ess_scaling_group_guide/ess_group_check.py --guidance --symptom instance-unavailable
```

Report the layered findings in order (existence, management status, activity result), give the scene-preservation instruction first (Standby, with impact, rollback and re-verification), then — only because the cloud layers are the place where the evidence stops — hand over the customer self-check list and state explicitly that this skill obtained no guest-level facts. Name the handoff target for a boot-level cause.

**Example 3 — a scaling configuration edit that did not apply**

> User: "I changed the hostname and the bandwidth in my scaling configuration asc-bp1qwer5678 but the running instances still show the old values."

```bash
python3 scripts/axes/ess_scaling_group_guide/ess_group_check.py --guidance --symptom config-not-applied
python3 scripts/axes/ess_scaling_group_guide/ess_group_check.py --region cn-hangzhou --instance-facts \
    --instances i-bp1aaa111,i-bp1bbb222 --scaling-configuration asc-bp1qwer5678
```

Relay the fixed semantics (a scaling configuration is a launch template: edits apply only to instances created by later activities), show the read-back facts of the existing members as evidence, then give the customer-executed replacement path and the re-verification (trigger one new activity and inspect only the newly launched instance). For the hostname value itself and for any user-data script output, issue the customer self-check list instead of concluding.

## Final Answer Contract

The final answer to the customer MUST:

1. Start with the script's `Summary` and its `STATUS` (`OK` / `DEGRADED` / `FAIL`), relayed faithfully, followed by the `NEXT_ACTION`.
2. Quote only values the scripts actually returned; never re-compute, complete or invent a status, error code, capacity value, activity result or field name.
3. Declare the view: the region and account the reads covered, plus every auto-filled or assumed parameter (region, charge type, UID label) with its source.
4. State the layered conclusion explicitly — which findings rest on cloud-side reads, and which rest only on customer-reported facts or on the customer self-check that is still outstanding.
5. Reproduce the degradation log (`[WARN]` entries) whenever `STATUS` is not `OK`.
6. Give every remediation as manual guidance in three parts — change impact, rollback path, re-verification action — and never as something this skill did.
7. Where the scenario leaves this skill's scope, end with the four-part handoff sentence from [references/ess-scaling-group-guide__handoff-boundaries.md](references/ess-scaling-group-guide__handoff-boundaries.md): what is out of scope and where it belongs, the cloud-side facts already confirmed, the inputs to prepare, and the preservation step to take before switching.
8. You MUST verify the answer contains all of the above before sending it. If any part is missing, you MUST explicitly append it. Never present raw JSON as the answer.
