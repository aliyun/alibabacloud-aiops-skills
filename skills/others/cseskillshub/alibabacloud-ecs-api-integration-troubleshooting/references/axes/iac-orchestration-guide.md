---
name: alibabacloud-ecs-iac-orchestration-guide
description: |
  Read-only triage for Alibaba Cloud ECS IaC orchestration failures: aliyun CLI and OpenAPI RAM
  denials, Terraform parameter-versus-fact mismatches, ROS and availability-zone stock pre-checks.
  It names the failed layer, gives the customer the console or CLI steps, then re-verifies with
  read-only calls; it changes nothing.
  Triggers / Use when:
  - terraform apply fails
  - aliyun CLI returns NoPermission or ImplicitDeny
  - ros template resource unusable after a zone closure
  - instance type not available for purchase
  - workbench cli NoPasswordLogin
  - private ip not in vswitch cidr
  - account balance too low for a pay-as-you-go disk
  Do NOT use for in-guest disk, memory or process checks, SSH or VNC login failures after
  authorization is confirmed, ROS stack event root cause, ICP filing, or purchase coordination.
---

# Alibaba Cloud ECS IaC Orchestration Guide (aliyun CLI / Terraform / ROS)

Triage and guided remediation for the orchestration symptom axis: an aliyun CLI, OpenAPI or
Terraform call that is refused by RAM, a Terraform parameter that disagrees with what is actually on
the cloud, and a ROS or instance-type availability question raised before or during an orchestration.

The model is **read, attribute, guide, re-verify**:

1. **Read** facts through read-only OpenAPI calls made by the bundled script.
2. **Attribute** the failure to one layer - credential, authorization scope, parameter, account
   threshold, or stock - using the error body plus those facts.
3. **Guide**: tell the customer where to click, what to fill in, what command to run, what the
   expected result is, and what the risk is.
4. **Re-verify** with read-only calls once the customer has acted.

The customer performs every remediation step. This skill never acts on their behalf.

## ABSOLUTE PROHIBITION

- MUST NOT call, generate, or execute any non-read API. The only permitted actions are the three
  listed in [references/ram-policies.md](references/ram-policies.md); `_cli.call_ecs` rejects any
  other action at runtime.
- MUST NOT run, or issue as its own command, anything that changes cloud state: policy grants,
  instance lifecycle transitions, network-interface address edits, disk and order submissions all
  belong to the customer. Customer-side changes appear in output only as **console steps the customer
  performs** under their own account, with the risk stated.
- MUST NOT execute commands inside an ECS instance. There is no Cloud Assistant, Session Manager, or
  Workbench execution path in this tier. When an in-guest reading is required, ask the customer to
  run the read-only command themselves and paste the output back, or hand off to the in-guest tier.
- MUST NOT read, print, store, request, or forward an AccessKey pair, private key, or security token.
  Only the default CLI credential chain is used.
- MUST NOT fabricate evidence. No invented RequestId lookups, policy attachments, Terraform variable
  values, balances, or stock answers. Anything not returned by a call or stated in `references/` is
  reported as unknown, and the customer self-check that would resolve it is named.
- MUST NOT recommend `AdministratorAccess`, any full-access system policy, or a long-lived AccessKey
  as a way through a denial. The answer is always the smallest auditable action set.
- This tier is outside the low-risk operation checklist: it claims no in-guest command and no
  reversible write, however small.

## Allowed API surface

| Product | Action | Version | Read-only | Used for |
| --- | --- | --- | --- | --- |
| ecs | `DescribeInstances` | 2014-05-26 | yes | instance, zone, vSwitch, security group and resource-group facts |
| ecs | `DescribeInstanceStatus` | 2014-05-26 | yes | run-state read-back after a customer-side change |
| ecs | `DescribeAvailableResource` | 2014-05-26 | yes | zone and instance-type availability |
| sts | `get-caller-identity` | 2015-04-01 | yes | which principal actually signed the call |

## Prerequisites

The `aliyun` CLI must be installed and configured with the default credential chain
(`aliyun configure`). Never paste credential values into the conversation. The scripts need only the
Python standard library; see [scripts/requirements.txt](scripts/requirements.txt).

## Execution principle

Run the bundled entry point. MUST NOT hand-assemble `aliyun` commands, MUST NOT bypass the entry
point, and MUST NOT invent a sub-command or parameter.

```bash
python3 scripts/axes/iac_orchestration_guide/iac_orchestration_guide.py --help
```

Every call goes through `scripts/axes/iac_orchestration_guide/_cli.py`, which enforces the read-only whitelist, per-call timeouts,
bounded retries on transient failures, credential masking of all error text, and the User-Agent
below.

## Observability

Each process generates one session id (`uuid.uuid4().hex`, 32 hex characters) and attaches it to
**every** CLI call, so all evidence in a run is attributable to one skill invocation:

```
--user-agent AlibabaCloud-Agent-Skills/{skill}/{session-id} skill-version/{skill-version}
```

(`{skill}` resolves to `alibabacloud-ecs-iac-orchestration-guide`, and `{session-id}` to the
per-process 32-hex value above; the template is declared verbatim as `USER_AGENT_TEMPLATE`
in `scripts/axes/iac_orchestration_guide/_constants.py` and rendered by `user_agent()` in `scripts/axes/iac_orchestration_guide/_cli.py`.)

The session id and User-Agent are printed at the top of every report. `Session-Id` is the trace tag;
`account=<id> type=<principal> principal=<name>` from `preflight` is the identity tag quoted in the
findings.

## Commands

| Situation | Command |
| --- | --- |
| start of any run | `python3 scripts/axes/iac_orchestration_guide/iac_orchestration_guide.py preflight` |
| a CLI/OpenAPI/Terraform call was refused | `python3 scripts/axes/iac_orchestration_guide/iac_orchestration_guide.py analyze-authz --error-text "<pasted body>" [--policy-text "<pasted json>"] [--region-id cn-shanghai --instance-ids i-xxx]` |
| a parameter disagrees with the cloud, or a threshold blocked it | `python3 scripts/axes/iac_orchestration_guide/iac_orchestration_guide.py verify-network --region-id cn-shenzhen --error-text "<pasted output>" --private-ip 172.16.0.11 --vswitch-cidr 172.18.0.0/24` |
| a zone closure or a migration sweep | `python3 scripts/axes/iac_orchestration_guide/iac_orchestration_guide.py az-impact --region-id cn-beijing --zone-id cn-beijing-b` |
| "is this type buyable / swappable here?" | `python3 scripts/axes/iac_orchestration_guide/iac_orchestration_guide.py capacity --region-id cn-hangzhou --destination-resource InstanceType --instance-type ecs.ebmhfg5.2xlarge [--zone-id cn-hangzhou-k]` |
| confirm state after the customer acted | `python3 scripts/axes/iac_orchestration_guide/iac_orchestration_guide.py run-state --region-id cn-shanghai --instance-ids i-xxx` |
| the symptom belongs elsewhere | `python3 scripts/axes/iac_orchestration_guide/iac_orchestration_guide.py handoff --symptom-text "<customer wording>" [--region-id ... ]` |

Read the report, then answer from it. Quote real values only, and restate `STATUS` and
`NEXT_ACTION` as given.

## Decision tree

```
customer text (error body, plus RegionId / instance id when available)
|-- authorization signature present (NoPermission, ImplicitDeny, ExplicitDeny, 403, PolicyType)?
|   |-- PolicyType mentions ResourceGroupLevel, or a rg- scope appears  -> resource-group gap
|   |     -> layered guidance is in references/iac-orchestration-guide__ram-authz-failure-guide.md
|   |     -> account-level Allow does NOT lift a group-level ImplicitDeny; grant in group scope;
|   |        specify the group at launch; move VPC/vSwitch/SG into that group; keep billing
|   |        actions at account scope; test with the RAM user first
|   |-- Workbench CLI plus NoPasswordLogin -> two independent credential chains
|   |     -> references/iac-orchestration-guide__workbench-cli-login-guide.md ; residual -> remote-connection tier
|   |-- explicit Deny -> find and narrow the Deny; more Allows cannot override it
|   |-- nothing enough to place it -> collect body + principal ARN + policy JSON, then re-run
|-- Terraform / CLI create failure
|   |-- private ip versus vSwitch cidr -> verify-network (cloud facts + customer-supplied CIDR)
|   |-- account balance wording        -> threshold explanation, Billing Center self-service
|   `-- other parameter text           -> ask for plan output and provider version
|-- zone / stock question -> az-impact and capacity -> four-state list; procurement -> commercial
`-- off-axis symptom (guest PATH, memory or disk pressure, client-side SSH, browser fraud flag,
    filing) -> handoff: recognise, state the basis, hand over; do not diagnose
```

## Evidence this skill cannot collect

These are always customer-supplied; ask for them, and mark any conclusion that waits on them as
provisional:

- which RAM user or AccessKey signed the call locally (partly answered by `preflight`, which shows
  the identity **this** run uses, not the customer's failed one);
- the policy documents actually attached to a RAM user or group, and their authorization scope;
- Terraform variable values, provider version, plan output, and state;
- the current account balance and any in-guest reading;
- zone placement of non-ECS products (ROS stacks, API Gateway, RocketMQ, NAT, Tablestore), for which
  this tier declares no query API.

## Output contract

Every report ends with:

- `STATUS: OK` - the read-only calls completed and the attribution is supported by evidence.
- `STATUS: DEGRADED` - one or more calls or inputs were unavailable; the guidance is still valid,
  the missing part is named.
- `STATUS: FAIL` - the run cannot support a conclusion; the report says exactly what to collect.
- `NEXT_ACTION:` - the single next step, and who performs it (`customer` or `agent`).

Facts are only quoted as facts when they came from a returned field. Auto-filled or defaulted
parameters are labelled as such in the report's `[Invocation parameters]` section.

## Boundaries and hand-off

In scope: RAM denial attribution for CLI/OpenAPI/Terraform calls, launch-time parameter-versus-fact
reconciliation, account-threshold explanation, zone and instance-type availability checks, and the
read-only part of a zone-impact sweep.

Out of scope, with hand-off wording in [references/iac-orchestration-guide__handoff-matrix.md](references/iac-orchestration-guide__handoff-matrix.md):
in-guest diagnosis, remote-connection problems that persist after authorization is confirmed, ROS
stack event root cause, ICP filing and content safety, commercial procurement and stock negotiation,
and balance top-up itself, which is Billing Center self-service.

## Known limitations

- **No server-side authorization lookup.** The evaluation behind a RequestId is performed on the
  support side by the ticket owner; this skill attributes from the error body plus resource facts,
  which stays a hypothesis until the customer re-runs the call.
- **No vSwitch attribute API in this tier.** A vSwitch CIDR is therefore taken from the customer's
  own text or console reading, and is labelled as such in the report.
- **Resource-group authorization wording for launch actions is contested** between an official
  statement the customer cited and the operator's final answer in the source ticket. This skill
  follows the operator's answer as provisional and says so; confirm against current documentation
  before quoting it as certain. See [references/iac-orchestration-guide__ram-authz-failure-guide.md](references/iac-orchestration-guide__ram-authz-failure-guide.md).
- **Workbench permission point names are unverified** for this tier, so the guide points at the
  official credential document instead of listing them.
- **Neighbouring tier names are candidates**, pending alignment with the batch's tier list.
- **Windows instances are not covered**: no evidence in the source tickets for that path.

## References

- [references/ram-policies.md](references/ram-policies.md) - the read-only action set this skill needs.
- [references/iac-orchestration-guide__ram-authz-failure-guide.md](references/iac-orchestration-guide__ram-authz-failure-guide.md) - denial layers, the
  ticket-derived action checklist, resource-group constraints, policy format faults.
- [references/iac-orchestration-guide__terraform-cli-error-map.md](references/iac-orchestration-guide__terraform-cli-error-map.md) - error text to
  attribution to customer self-check.
- [references/iac-orchestration-guide__az-impact-checklist.md](references/iac-orchestration-guide__az-impact-checklist.md) - four-state zone sweep,
  product-by-product placement, nested-virtualization boundary.
- [references/iac-orchestration-guide__workbench-cli-login-guide.md](references/iac-orchestration-guide__workbench-cli-login-guide.md) - the two
  credential chains behind a CLI login refusal.
- [references/iac-orchestration-guide__handoff-matrix.md](references/iac-orchestration-guide__handoff-matrix.md) - off-axis recognition and hand-off text.
