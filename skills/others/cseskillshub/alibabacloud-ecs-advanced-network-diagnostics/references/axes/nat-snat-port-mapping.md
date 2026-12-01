---
name: alibabacloud-ecs-nat-snat-port-mapping
description: |
  Read-only review of Alibaba Cloud NAT gateway SNAT egress and DNAT port mapping for ECS instances: reads instance and EIP state through Describe APIs, walks a fixed check chain (instance, EIP, NAT gateway, entry, route, security group, guest listener) and reports the broken link with manual console guidance only.
  Use when the customer asks about NAT, SNAT, DNAT or port mapping.
  Triggers: NAT gateway SNAT, DNAT port mapping, port forwarding rule, masquerade shared internet, cannot access the internet from the instance, SNAT configured but still no internet, port mapping does not work, public port not reachable from outside.
  Do NOT use for: disk expansion (alibabacloud-ecs-disk-expand-diagnosis), instance lifecycle state (alibabacloud-ecs-instance-state-diagnosis), disk IO performance (alibabacloud-ecs-disk-io-diagnosis), or security group rule edits.
---

# ECS NAT / SNAT / DNAT Port-Mapping Review

Diagnose why an Alibaba Cloud ECS instance cannot reach the internet through a
NAT gateway SNAT entry, or why an inbound port mapping (DNAT / forwarding
rule) does not answer from the public side -- and explain how to configure it
correctly. The skill gathers evidence with read-only cloud queries, then hands
over a checklist that a human executes in the console.

## Permission scope

**This skill is read-only.** It changes nothing on the cloud account and
dispatches nothing into any instance.

**ABSOLUTE PROHIBITION** -- the skill MUST NOT generate, print, recommend or
run any mutating cloud API call. That includes every action whose name starts
with `Modify*`, `Create*`, `Delete*`, `Release*`, `Reset*`, `Replace*`,
`Attach*`, `Detach*`, `Allocate*`, `Associate*`, `Unassociate*`, `Revoke*`,
`Authorize*`, `Reboot*`, `Start*`, `Stop*` or `Put*` -- including "here is a
command you can run yourself". A mutating step is described as console
navigation for a human to perform, never as a runnable command.

The same prohibition covers network configuration inside the guest
(`iptables -A`, `nft add`, `sysctl -w`, firewall changes, routing changes):
the skill explains what to change and which risk applies, it never performs it.

### Executable action whitelist

Only these actions may ever be invoked, all read-only:

| Product | Action | CLI form | Why this skill calls it |
|---|---|---|---|
| `ecs` | `DescribeInstances` | `aliyun ecs describe-instances --region-id <r>` | instance state, private IP, VSwitch, VPC and security groups |
| `ecs` | `DescribeInstanceStatus` | `aliyun ecs describe-instance-status --region-id <r>` | cheap liveness cross-check for the ids under review |
| `ecs` | `DescribeInvocations` | `aliyun ecs describe-invocations --region-id <r>` | **historical** Cloud Assistant records only, to reuse guest read-only output already collected |
| `vpc` | `DescribeEipAddresses` | `aliyun vpc describe-eip-addresses --region-id <r>` | EIP status, which object it currently serves, and its bandwidth cap |
| `sts` | `GetCallerIdentity` | `aliyun sts get-caller-identity` | confirm which account the evidence belongs to |

Any action outside this table is refused, even when the customer asks for it;
explain the boundary and give the console page instead.

The table exists so a reader can audit the surface. At run time every call
still goes through the single entry script below -- nothing is assembled by
hand.

### Pre-execution notice and confirmation (guest commands)

No cloud API can read a listening socket, a guest firewall rule or an in-guest
routing table, so those links depend on read-only output from inside the
instance. This build therefore **executes nothing inside an instance**: it
prints the exact read-only command, the customer runs it (Workbench, SSH or
RDP) and pastes the result back.

- Every printed command is read-only, and the notice in
  [references/nat-snat-port-mapping__guest-commands.md](references/nat-snat-port-mapping__guest-commands.md) is shown with
  it: what the command does, its scope, that it reads only, and that it is
  repeatable.
- If a future build gains a remote-execution channel, the same gate becomes
  mandatory before dispatch: show the command verbatim, state scope,
  read-only nature and reversibility, and obtain the customer's explicit
  confirmation. Confirmation is valid for that one command only, one command
  per dispatch, and a command outside the whitelist MUST be refused.
- `python3 scripts/axes/nat_snat_port_mapping/nat_snat_port_mapping_check.py --check-command "<cmd>"`
  is the gate itself: it answers `ACCEPTED` or `REFUSED` for a proposed
  command. A refused command is never rephrased, never chained onto an
  accepted one, and never retried in a modified form.

## When to use / when not to

Use it when the customer wording matches a trigger above: NAT gateway SNAT,
DNAT port mapping, port forwarding rule, masquerade or shared internet access,
"cannot access the internet from the instance", "SNAT configured but still no
internet", "port mapping does not work", "public port not reachable from
outside", or a question about which public-access option to use.

| Symptom in the wording | Route |
|---|---|
| Instance has no egress, SNAT, shared internet access, masquerade | scenario S1 (egress) |
| Mapped port does not answer, inbound port forwarding, "cannot connect from the internet" | scenario S2 (ingress) |
| Which public option, EIP question, fixed public IP versus EIP versus SNAT | scenario S3 (consult) |
| Anything else | scenario S4 (hand off, see below) |

Do **not** use it for disk capacity or inode exhaustion, disk expansion that
did not take effect (`alibabacloud-ecs-disk-expand-diagnosis`), an instance
that is stuck starting or stopping
(`alibabacloud-ecs-instance-state-diagnosis`), slow disk IO
(`alibabacloud-ecs-disk-io-diagnosis`), security group rule edits, or
bandwidth and other commercial requests. Those are recognized and handed off
with the evidence already collected -- see
[references/nat-snat-port-mapping__handoff-map.md](references/nat-snat-port-mapping__handoff-map.md).

## Prerequisites

- No pip install: the scripts run on the Python standard library alone, and all
  cloud access goes through the `aliyun` CLI as a subprocess.
- Alibaba Cloud CLI installed and configured
  (`https://help.aliyun.com/document_detail/121541.html`).
- Credentials resolve through the CLI default credential chain only. The skill
  never asks for, reads, prints, stores or passes an AccessKey pair or a token;
  it never suggests putting one on a command line. To switch account, use
  `--profile <name>`.
- The RAM identity needs the actions listed in
  [references/ram-policies.md](references/ram-policies.md).
- Region scope: results are per region. Ask for the region when it is missing
  instead of assuming one.

## Quick start

Run everything through the single entry script (relative to this directory):

```bash
python3 scripts/axes/nat_snat_port_mapping/sts_token.py --json
python3 scripts/axes/nat_snat_port_mapping/nat_snat_port_mapping_check.py \
  --region <RegionId> \
  --instance-id <InstanceId> \
  --symptom "<the customer's own words>" \
  --json
```

```bash
python3 scripts/axes/nat_snat_port_mapping/nat_snat_port_mapping_check.py --region cn-hangzhou --direction egress
python3 scripts/axes/nat_snat_port_mapping/nat_snat_port_mapping_check.py --region cn-hangzhou \
  --eip-address 203.0.113.10 --direction ingress --instance-id i-xxxxxxxx
python3 scripts/axes/nat_snat_port_mapping/nat_snat_port_mapping_check.py --check-command "ss -tlnp"
```

Arguments: `--region` (required), `--instance-id` (repeatable),
`--eip-address`, `--nat-gateway-id`, `--snat-table-id`,
`--forward-table-id` (the last three are recorded as customer-declared scope:
this build cannot query NAT gateways or their entry tables, so it never
pretends to have checked them), `--symptom`, `--direction
auto|egress|ingress|consult`, `--profile`, `--timeout`, `--json`.

## Observability

Each run generates one 32-character hex session id
(`uuid.uuid4().hex`) and attaches it to **every** API call of that run as a
User-Agent built from this template:

```
AlibabaCloud-Agent-Skills/{skill-name}/{session-id} skill-version/{skill-version}
```

Where `{skill-name}` is `alibabacloud-ecs-nat-snat-port-mapping` and
`{session-id}` is the per-run 32-character hex id generated once and shared by
every call of that run.

Implementation: `scripts/axes/nat_snat_port_mapping/_cli.py` (`session_id()`, `user_agent()`), appended
as `--user-agent <above>` on each CLI invocation. The session id and the full
`user-agent` value are echoed in the report header (and in the `session_id` /
`user_agent` JSON fields) so a run can be correlated with the account's API
logs. The session id is random per run and carries no customer data.

## How it works

1. **Identify** the account (`sts get-caller-identity`) so evidence is never
   read against the wrong account.
2. **Classify** the request into S1 egress, S2 ingress or S3 consult from the
   customer wording; `--direction` overrides. Out-of-scope wording is
   recognized as S4 and reported as a handoff candidate -- never diagnosed.
3. **Collect** read-only evidence with the whitelisted actions: instance
   inventory (state, private and public addresses, VPC, VSwitch, security
   groups, outbound bandwidth), a status cross-check for the ids under review,
   the region EIP inventory with what each EIP is attached to, and any
   historical Cloud Assistant read-only output for the target instance.
4. **Walk the chain** in this fixed order and give a per-link verdict:
   instance state -> its own public path -> VSwitch and security groups ->
   EIP present and attached to a NAT gateway -> EIP status and bandwidth ->
   SNAT or DNAT entry coverage -> route -> security group -> guest listener
   and firewall -> bandwidth and monitoring.
   Verdicts: `PASS` / `ATTENTION` / `INFO` from live API data, `MANUAL` where
   this build has no verified read API, `GUEST` where only in-instance
   read-only output can settle the question, `SKIPPED` when an earlier link
   made it moot.
5. **Report** the break point, the guided console checklist and the read-only
   guest command list, then state `STATUS` and `NEXT_ACTION`.

Full decision tree: [references/nat-snat-port-mapping__troubleshooting-flow.md](references/nat-snat-port-mapping__troubleshooting-flow.md).

## Output contract

Relay the script `Summary`, `STATUS` and `NEXT_ACTION` faithfully; quote only
values the API actually returned.

| STATUS | Meaning here | NEXT_ACTION style |
|---|---|---|
| `OK` | every link was settled from live read-only data (rare in this build) | re-test the path, re-run to compare |
| `DEGRADED` | queries succeeded but at least one link is outside this build: it needs a console page or customer-pasted guest output. The report lists every such item | collect the listed missing item |
| `FAIL` | a required input is missing, or both inventory queries failed | obtain the region / fix the credential, re-run |

`DEGRADED` is the honest expected outcome for NAT-layer questions, not a
failure: the links this build cannot read are named one by one instead of
being guessed. Absent fields stay absent; an empty or failed response is
recorded as a limitation and never filled with an invented value.

## Error handling

Report the code and message the API actually returned, then route by shape:

- `NoPermission` or `ImplicitDeny` (or any other access-denied shape):
  name the action that failed and link
  [references/ram-policies.md](references/ram-policies.md) for the minimal
  policy. Do not attempt the same call with a different account, and do not
  ask for an AccessKey pair.
- Missing or invalid parameter (`MissingParameter`, `InvalidParameter`,
  `InvalidRegionId`, `InvalidInstanceId.NotFound`): re-collect the input and
  re-run.
- `Throttling`, `Throttling.User`, HTTP 5xx or a timeout: transient -- the
  shared layer already retries up to three attempts with linear backoff
  (2s, 4s) before reporting it, so report it only if it still failed and
  suggest running again later.
- An empty list is a fact about the queried region, not an error: say what
  came back empty and check the region, then continue.
- The NAT-layer links the script cannot read are reported as `MANUAL` with the
  console page, never as an error and never as a guessed configuration.

This tier has no verified customer-facing error-code catalogue, so the list
above covers response shapes rather than claiming a code table; a code
appendix is filled in only from real captured responses.

## Limitations

- NAT gateway objects, SNAT entries, DNAT forwarding entries and VPC route
  tables are not part of the verified read-only action set of this build.
  Their links are reported as `MANUAL CHECK` with the console page to open.
- No read-only monitoring action is in the verified set either, so bandwidth
  and connection curves are a console step, not a returned number.
- Nothing is executed inside an instance; guest facts come from
  customer-pasted read-only output or from earlier Cloud Assistant history.
- When the platform of a guest is unknown, both Linux and Windows read-only
  command sets are listed rather than guessed, and conclusions resting on
  pasted Windows output carry reduced confidence.

## References

- [references/ram-policies.md](references/ram-policies.md) -- exact read-only
  actions and a minimal policy document.
- [references/nat-snat-port-mapping__troubleshooting-flow.md](references/nat-snat-port-mapping__troubleshooting-flow.md) --
  the S1 / S2 / S3 decision tree, verdicts and the most common causes.
- [references/nat-snat-port-mapping__guest-commands.md](references/nat-snat-port-mapping__guest-commands.md) -- the read-only
  guest command whitelist, its notice and the refusal rule.
- [references/nat-snat-port-mapping__handoff-map.md](references/nat-snat-port-mapping__handoff-map.md) -- S4 recognition and
  handoff wording.

Official documents used as the basis of the guidance (referenced from the
report, never paraphrased into invented numbers):

- Public access best practice:
  `https://help.aliyun.com/zh/ecs/user-guide/best-practices-for-configuring-public-bandwidth.md`
- Attaching an EIP to an instance or a NAT gateway:
  `https://help.aliyun.com/zh/ecs/user-guide/associate-or-disassociate-an-eip.md`
- Turning a fixed public IP into an EIP:
  `https://help.aliyun.com/zh/ecs/user-guide/convert-the-public-ip-address-of-an-instance-in-a-vpc-to-an-eip.md`
- Public and internal bandwidth semantics:
  `https://help.aliyun.com/zh/ecs/user-guide/network-bandwidth.md`
- Security group quick start:
  `https://help.aliyun.com/zh/ecs/user-guide/5-minute-guide-to-security-groups-secure-and-precise-network-access-control.md`

## File map

```
SKILL.md
related_apis.yaml
scripts/
  nat_snat_port_mapping_check.py   # the single entry script
  sts_token.py                     # account identity check
  _cli.py                          # shared CLI layer: UA, retry, masking, timeouts
  _constants.py                    # embedded checklists, whitelists, handoff map, FAQ
references/
  ram-policies.md
  troubleshooting-flow.md
  guest-commands.md
  handoff-map.md
```
