# RAM permissions for alibabacloud-ecs-advanced-network-diagnostics (union of 5 axes, per-axis sections
# are verbatim copies of member specs that each passed the static gate)
ipv6-multi-eni-config
# RAM permissions required by this skill

This skill reaches exactly six cloud API actions, all of them query actions.
Nothing else is permitted, and there is no change permission to grant: the
diagnosis is complete without one. Each action below is the literal action the
bundled scripts call, in the product namespace the API actually uses.

## Action inventory

| Action | Product | Read or write | Where it is used | What it supplies |
| --- | --- | --- | --- | --- |
| `sts:GetCallerIdentity` | Sts | query | `scripts/axes/ipv6_multi_eni_config/sts_token.py`, and the identity step of `scripts/axes/ipv6_multi_eni_config/ipv6_eni_diagnosis.py` | Account UID used as a traceability label on the report |
| `ecs:DescribeInstances` | ECS | query | Layers L1, L2 | Instance state, placement, instance type, bound security group ids, described network interfaces, IPv6-bearing fields, public address fields |
| `ecs:DescribeInstanceStatus` | ECS | query | Layer L1 cross-check | Independent lifecycle status reading for the same instance |
| `ecs:DescribeAvailableResource` | ECS | query | Layer L6 | Inventory context for the instance type in its zone; never an interface-count or IPv6-support verdict |
| `ecs:DescribeInvocations` | ECS | query | Layer L7 | History of commands already run against the instance by someone else, and their recorded status |
| `vpc:DescribeEipAddresses` | VPC | query | Layer L5 | Region EIP inventory, used only to separate an IPv4 public path from an IPv6 one |

The prefixes above are not interchangeable with the CLI product names in every
case: the Elastic IP Address queries live in the `vpc` namespace even though the
resource is read next to an ECS instance. Granting `ecs:DescribeEipAddresses`
would not make the call succeed.

## Minimal policy

Every entry is written out in full. Do not shorten the list to an abbreviated
form: there is no write permission in this skill that such a form could cover,
and an abbreviated grant would exceed what the diagnosis needs.

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeInstances",
        "ecs:DescribeInstanceStatus",
        "ecs:DescribeAvailableResource",
        "ecs:DescribeInvocations"
      ],
      "Resource": [
        "acs:ecs:cn-hangzhou:1234567890123456:instance/i-bp116m5pkhsle6xm5pl8"
      ]
    },
    {
      "Effect": "Allow",
      "Action": [
        "vpc:DescribeEipAddresses"
      ],
      "Resource": [
        "acs:vpc:cn-hangzhou:1234567890123456:eip/eip-bp1exampleallocation01"
      ]
    },
    {
      "Effect": "Allow",
      "Action": [
        "sts:GetCallerIdentity"
      ],
      "Resource": [
        "acs:ram::1234567890123456:user/ecs-network-diagnosis-readonly"
      ]
    }
  ]
}
```

The region, account id and resource identifiers above are placeholders: replace
them with the region and the account that own the instance under diagnosis, and
with the RAM principal that runs the CLI. The six action names are exact and
complete.

## Not requested, deliberately

The following are outside this skill and must not be added to make it "work
better": any ENI-level, IPv6-address-level, IPv6 gateway, security group rule
or instance type specification query action (none of them is part of the
verified surface of this revision, so the corresponding readings are taken in
the console by the customer instead), any monitoring metric action, and every
action whose effect is a configuration change. See
`references/ipv6-multi-eni-config__ipv6-eni-diagnosis.md`, section "Evidence gaps".

## When a read is denied

The report names the missing action in this shape:

```
NoPermission on ecs:DescribeInstances
ImplicitDeny on vpc:DescribeEipAddresses
```

Grant only that one action from the policy above. The scripts never fall back to
a broader grant, never cache a credential, and never ask the customer for
credential material: authentication is resolved by the `aliyun` CLI default
credential chain, and `aliyun configure` is the documented remedy for a missing
or unusable configuration.

nic-ip-route-diagnosis
# Minimal Read-Only RAM Policy

This skill performs strictly read-only diagnosis of ECS network-interface /
IP / route configuration errors. It requires the STS identity action plus
three read-only Describe-class actions. No wildcards (`*`) are used in any
action name, and NO write action of any kind is declared or granted.

## Required actions

| # | RAM Action | API Version | Endpoint | Purpose |
|---|---|---|---|---|
| 1 | `sts:GetCallerIdentity` | 2015-04-01 | `sts.aliyuncs.com` | Verify the caller identity and derive the account UID traceability label (`scripts/axes/nic_ip_route_diagnosis/sts_token.py`, and the built-in identity step of `scripts/axes/nic_ip_route_diagnosis/nic_ip_route_diagnosis.py`) |
| 2 | `ecs:DescribeInstances` | 2014-05-26 | `ecs.<region>.aliyuncs.com` | Cloud-side NIC / IP / EIP / security-group baseline of one instance; region-level instance listing (`scripts/axes/nic_ip_route_diagnosis/nic_ip_route_diagnosis.py`) |
| 3 | `ecs:DescribeInstanceStatus` | 2014-05-26 | `ecs.<region>.aliyuncs.com` | Running-state gate before NIC/IP/route analysis; non-Running instances are handed off (`scripts/axes/nic_ip_route_diagnosis/nic_ip_route_diagnosis.py`) |
| 4 | `vpc:DescribeEipAddresses` | 2016-04-28 | `vpc.<region>.aliyuncs.com` | EIP existence / attachment target / status / bandwidth checks (`scripts/axes/nic_ip_route_diagnosis/nic_ip_route_diagnosis.py`) |

All four actions are read-only Describe/Get-class APIs. They never change any
resource, attachment, or configuration value.

**Read-Only Guarantee**: every action in the granted set is a read-only
Describe or Get API, and no action that changes resource state is granted or
called. The credential therefore has no change capability at all through this
skill: no resource, attachment, route, or configuration value can be altered by
anything this skill runs.

## Full policy document

```json
{
  "Version": "1",
  "Statement": [
    {
      "Sid": "VerifyCallerIdentity",
      "Effect": "Allow",
      "Action": [
        "sts:GetCallerIdentity"
      ],
      "Resource": "*"
    },
    {
      "Sid": "ReadOnlyNicIpRouteBaseline",
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeInstances",
        "ecs:DescribeInstanceStatus",
        "vpc:DescribeEipAddresses"
      ],
      "Resource": "*"
    }
  ]
}
```

Notes:

- Every action is listed explicitly; wildcard action entries (any asterisk
  form, at the product or global level) are prohibited for this skill.
- `Resource: "*"` is the minimum possible scope here: these account-level
  Describe APIs do not support resource-level authorization granularity in
  practice, and the read-only effect is guaranteed by the action list
  itself.
- No `Deny` statements are required; anything not listed above is denied by
  default (implicit deny, reported as `ImplicitDeny` / `NoPermission` by the
  APIs).

## Deliberately NOT granted (and never called by this skill)

| Action | Reason |
|---|---|
| `ecs:DescribeAvailableResource` | The RAM permission point for this action was not verified for this tier. Per the "rather missing than wrong" discipline it is excluded until the point is confirmed; NIC/EIP resource-availability checks remain a manual console step. |
| `ecs:DescribeNetworkInterfaces` | Not part of this tier's verified API surface. If a future review proves it necessary, verify the contract AND its RAM point first, then add it here and to `related_apis.yaml` in the same change. |
| `vpc:DescribeRouteTables`, `vpc:DescribeNatGateways` | Same as above: never preset as available. |
| Cloud Assistant command execution/invoke actions, and every other write-class action | This tier is strictly read-only (RO). The skill never executes commands inside the guest and never changes any cloud resource; guest-side readings are collected by guiding the customer to run read-only commands themselves and paste the outputs back. |
| `cms:QueryMetricLast` | Monitoring metrics are not part of this tier's confirmed API set; usage/dimension parameters were never verified. Not used, not granted. |

## Authorization failure handling

When a query is denied, the scripts report the failure with the literals
`NoPermission` / `ImplicitDeny` (never with any other wording), name the
missing action from the table above, log a `[WARN]` line, and continue with
the remaining queries. The minimal policy snippet to fix the gap is the JSON
document in this file.

## How to grant

Option A -- RAM user (same-account use, recommended for daily operation):

1. RAM console -> Identities -> Users: add or select a RAM user.
2. Add a custom policy using the JSON above (Permissions -> Policies ->
   policy creation -> Script mode).
3. Grant the policy to the RAM user.
4. Configure the aliyun CLI with that RAM user's credential
   (`aliyun configure`). The scripts resolve credentials exclusively through
   the aliyun CLI default credential chain; they never take AK/SK arguments.

Option B -- RAM role (cross-account or temporary access):

1. RAM console -> Identities -> Roles: add a RAM role trusted by the
   calling account.
2. Grant the policy above to the role.
3. Assume the role and configure the temporary credential as a named CLI
   profile; pass it to the scripts with `--profile <name>`.

Least-privilege checklist:

- Grant only the four actions above; do not grant `AliyunECSFullAccess`,
  `AliyunVPCFullAccess` or any administrator policy.
- Prefer a RAM role with a short session duration over long-lived RAM-user
  AccessKeys.
- Never share credentials; never pass AK/SK to the scripts or store them in
  the skill directory.

vpn-tunnel-diagnosis
# RAM actions used by this skill

This file lists every action the entry point is allowed to call, exactly as the code
declares it. Nothing else may be invoked: `_cli.call_cli` rejects any action that is not in
`_constants.VERIFIED_ACTIONS`, and the agent must not hand-craft provider commands to work
around that list.

This release declares no write, delete or configuration permissions. Its cloud-side effect is
limited to the four actions below.

## Actions

| Product | Action | Version | Purpose in the diagnosis |
| --- | --- | --- | --- |
| `ecs` | `DescribeInstances` | `2014-05-26` | Instance state, network class, public and private addresses, elastic address presence, bound security group identifiers, operating system type, outbound bandwidth allowance |
| `ecs` | `DescribeInstancesFullStatus` | `2014-05-26` | Health status and pending scheduled system events, to exclude instance-level maintenance as the reason a tunnel endpoint stopped serving |
| `ecs` | `DescribeCloudAssistantStatus` | `2014-05-26` | Whether the in-guest management agent is reachable, which decides if a state reading can be obtained at all |
| `sts` | `GetCallerIdentity` | `2015-04-01` | Confirms the session resolves and stamps the account on every finding for provenance |

## Minimal policy snippets

Grant only the actions that failed. Scope to the instance being diagnosed.

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeInstances",
        "ecs:DescribeInstancesFullStatus",
        "ecs:DescribeCloudAssistantStatus"
      ],
      "Resource": [
        "acs:ecs:<region-id>:<account-id>:instance/<instance-id>"
      ]
    }
  ]
}
```

`GetCallerIdentity` carries no resource dimension, so it is granted as a standalone
statement:

```json
{
  "Effect": "Allow",
  "Action": ["sts:GetCallerIdentity"],
  "Resource": "*"
}
```

The `"Resource": "*"` above applies to that single identity call only. It is not an action
wildcard, and no action in this package is ever expressed as a wildcard.

## Handling a denial

When a call comes back denied, report the literal code the provider returned, most often
`NoPermission` or `ImplicitDeny`, then state:

1. the exact action that was denied,
2. the resource it was denied on,
3. the snippet from this file that grants only that action.

Continue with the readings that did succeed and mark the report `DEGRADED`, naming the missing
item. Never substitute a broader action to make a denial go away, and never present a partial
result as a complete one.

A denied identity check is not fatal: the diagnosis proceeds and the identity stamp is reported
as unknown. Credentials themselves are never requested, accepted, stored or printed by this
package; see the Observability section of `../SKILL.md`.

## Actions deliberately not used

Security group rule inspection, elastic network interface attributes, address and bandwidth
status, and monitoring metrics would all sharpen this diagnosis, and none of them is called.
`references/vpn-tunnel-diagnosis__known-gaps.md` explains why each is a named gap rather than an assumption.

nat-snat-port-mapping
# RAM policies -- ECS NAT / SNAT / DNAT port-mapping review

This skill is **read-only**. The five actions below are the complete set it
can call: three ECS reads, one VPC read and one STS identity read. Every other
action -- in particular every mutating action -- is outside its whitelist and
is never called, printed or recommended as a runnable command.

## Actions used

| Product | RAM action | Read | Used by | Purpose |
|---|---|---|---|---|
| `ecs` | `ecs:DescribeInstances` | yes | `scripts/axes/nat_snat_port_mapping/nat_snat_port_mapping_check.py` | instance state, private and public addresses, VPC id, VSwitch id, security group ids, outbound bandwidth cap |
| `ecs` | `ecs:DescribeInstanceStatus` | yes | `scripts/axes/nat_snat_port_mapping/nat_snat_port_mapping_check.py` | lightweight liveness cross-check for the instance ids under review |
| `ecs` | `ecs:DescribeInvocations` | yes | `scripts/axes/nat_snat_port_mapping/nat_snat_port_mapping_check.py` | **historical** Cloud Assistant records, so read-only guest output collected earlier can be reused instead of asking again |
| `vpc` | `vpc:DescribeEipAddresses` | yes | `scripts/axes/nat_snat_port_mapping/nat_snat_port_mapping_check.py` | EIP status, which object each EIP currently serves, bandwidth cap |
| `sts` | `sts:GetCallerIdentity` | yes | `scripts/axes/nat_snat_port_mapping/sts_token.py`, `scripts/axes/nat_snat_port_mapping/nat_snat_port_mapping_check.py` | confirm which account the evidence belongs to |

Product and version of each call:

| Product | API version | CLI form |
|---|---|---|
| `ecs` | `2014-05-26` | `aliyun ecs describe-instances --region-id <r>` |
| `vpc` | `2016-04-28` | `aliyun vpc describe-eip-addresses --region-id <r>` |
| `sts` | `2015-04-01` | `aliyun sts get-caller-identity` (plugin mode, lowercase-hyphenated) |

`RegionId` is required by all four `Describe` actions; that is why the skill
asks for a region instead of assuming one. The RAM action name is the API
action name prefixed with the product code shown above -- the prefix was
verified for each product used here, and no wildcard grant is required or
accepted.

## Minimal policy

Use this as a custom policy on the RAM identity the CLI is configured with.
Nothing more is needed for a full run.

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeInstances",
        "ecs:DescribeInstanceStatus",
        "ecs:DescribeInvocations",
        "vpc:DescribeEipAddresses",
        "sts:GetCallerIdentity"
      ],
      "Resource": "*"
    }
  ]
}
```

`Resource` is account-wide because all five actions are list-style reads that
filter by `RegionId` and by id in the request, not by ARN. Narrow it to
`acs:ecs:<region>:<account-id>:instance/<instance-id>` style ARNs if the
identity is meant to see only some instances -- the reads that lose access are
reported as missing evidence rather than silently skipped.

Not requested, deliberately: any write or execute permission, Cloud Assistant
command dispatch, security group rule edits, NAT gateway or entry changes, EIP
lifecycle, route table changes, snapshot or instance lifecycle actions. This
skill has no use for them and refuses requests to use them.

## When a call is denied

A denied call surfaces as `NoPermission` or `ImplicitDeny`. The skill then:

1. names the exact action that was denied;
2. prints the corresponding line from the table above as the fix;
3. records that link as missing evidence, so the report stays `DEGRADED`
   instead of guessing a value;
4. halts -- it does not retry under another profile, does not broaden the
   policy on its own, and never asks the customer for an AccessKey pair or a
   token. Credentials always come from the CLI default credential chain.

## Related

- [troubleshooting-flow.md](troubleshooting-flow.md) -- which chain link each
  action answers.
- [guest-commands.md](guest-commands.md) -- the read-only in-instance
  commands, which need RAM permissions for nothing at all because the
  customer runs them.

ess-scaling-group-guide
# M1 - Minimal Read-Only RAM Policy

This skill performs **strictly read-only** fact collection for Auto Scaling
(ESS) scaling-group scenarios. It requires the identity action plus three ECS
read actions. Every action is listed explicitly; no wildcard action entry is
used anywhere in this policy, and no mutating verb of any kind is requested.

## 1. Required actions (exactly what the scripts call)

| # | RAM action | API version | Endpoint style | Called by | Purpose |
|---|---|---|---|---|---|
| 1 | `sts:GetCallerIdentity` | 2015-04-01 | central (`sts.aliyuncs.com`) | `scripts/axes/ess_scaling_group_guide/sts_token.py`, and the identity step built into `scripts/axes/ess_scaling_group_guide/ess_group_check.py` | Verify the caller and derive the account UID used only as a traceability label |
| 2 | `ecs:DescribeInstances` | 2014-05-26 | regional | `scripts/axes/ess_scaling_group_guide/ess_group_check.py --instance-facts` | Instance existence, management status, instance type, zone, image id, charge type, bound security groups, private addresses (NextToken pagination) |
| 3 | `ecs:DescribeInstanceStatus` | 2014-05-26 | regional | `scripts/axes/ess_scaling_group_guide/ess_group_check.py --instance-facts` | Independent management-plane status cross-check, used to separate "the operating system never came up" from "an agent is missing" |
| 4 | `ecs:DescribeAvailableResource` | 2014-05-26 | regional | `scripts/axes/ess_scaling_group_guide/ess_group_check.py --stock-check` | Sellable-capacity snapshot per zone for an instance type, used when an activity failed for lack of stock |

All four are read actions (Get / Describe class). They never change a
resource, an order or a configuration.

**Verification status of the action names.** Actions 1 and 2 were verified for
this tier against the product's authorization information. For actions 3 and 4
the authorization table consulted during this build did not print an explicit
permission-point name, so their action names follow the standard
`ecs:<ApiName>` convention and are marked **to verify** before this policy is
treated as authoritative in a production account. If a grant for either of
them is rejected, read the literal error code returned, and fall back to the
managed read-only system policy in section 3 while the exact permission point
is confirmed.

## 2. Deliberately not granted

- **Auto Scaling (ESS) read actions.** This build never calls the scaling
  group / scaling configuration / scaling activity / lifecycle-hook reads, so
  no ESS action is requested. Those facts are read by the customer in the Auto
  Scaling console and relayed as customer-supplied values.
- **Any state-changing action.** This skill is read-only: it requests and uses
  only the Get / Describe actions listed in section 1, and it declares no
  permission to alter a resource, a configuration or an order. Every
  remediation this skill produces is manual guidance the customer executes
  under their own credential.
- **Any in-guest execution capability.** This skill has no command-execution
  channel and requests none. Guest-level facts are always a customer
  self-check item, never a skill-measured value.
- **Other products.** Load balancer, monitoring, log service, database and
  billing reads are out of scope; those scenarios are handed off (see
  [handoff-boundaries.md](handoff-boundaries.md)).

## 3. Policy documents

### Option A - minimal custom policy (recommended)

```json
{
  "Version": "1",
  "Statement": [
    {
      "Sid": "VerifyCallerIdentity",
      "Effect": "Allow",
      "Action": [
        "sts:GetCallerIdentity"
      ],
      "Resource": "*"
    },
    {
      "Sid": "ReadOnlyEcsScalingFacts",
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeInstances",
        "ecs:DescribeInstanceStatus",
        "ecs:DescribeAvailableResource"
      ],
      "Resource": "*"
    }
  ]
}
```

### Option B - managed read-only system policy

`AliyunECSReadOnlyAccess` covers actions 2 to 4 in one grant and is the
pragmatic choice while the two **to verify** action names are confirmed. It is
broader than Option A (it grants every ECS read action), so prefer Option A
where least privilege is audited. Never grant a full-access or administrator
policy for this skill.

## 4. Resource scope

| Aspect | Scope |
|---|---|
| Region | The region passed to the script (`--region`). ECS reads are regional; the identity read is central |
| Account | Only the account (or assumed-role target account) whose credential runs the script. Cross-account resources are invisible |
| Resource granularity | `"Resource": "*"` is used because these are account-wide list and describe reads whose whole purpose is to discover which instances exist; the read-only effect is guaranteed by the action list itself, not by resource narrowing |
| Data exposed | Instance ids, management status, instance type, zone, image id, charge type, creation time, security group ids, private addresses, and per-zone capacity status. No credential material, no guest content |
| Mutations | None possible - only Get / Describe class actions are granted |

## 5. Authorization failure wording (mandatory)

Report the literal code the platform returned. Use `NoPermission` or
`ImplicitDeny`, name the missing action from section 1, and point back to this
file for the minimal policy. Never substitute a different word for the auth
failure that was actually returned, and never guess which permission is
missing when the response does not say.

| Symptom in the script output | Meaning | Fix |
|---|---|---|
| `NoPermission` naming an ECS read action | That action is not granted to the credential | Add the action from section 1 (Option A) or attach `AliyunECSReadOnlyAccess` (Option B) |
| `ImplicitDeny` | No statement grants the action; default deny applied | Same as above - an explicit Allow is required |
| Identity read failed, UID label unresolved | The credential chain is not configured, or the profile has no identity grant | Run `aliyun configure`; the run continues with the UID label marked unresolved |
| Empty result with no error | Not a permission gap: the resource is not visible in this account / region / resource-group view | Confirm region, account and resource-group view with the customer. Never infer deletion |

The script prints a single-line hint on stderr whenever a permission-shaped
error is collected:

```text
[WARN] DescribeInstances failed: NoPermission: ... -- report the missing action verbatim and attach the minimal policy from references/ram-policies.md
```

## 6. How to grant

1. Sign in to the RAM console with the primary account, or with an identity
   that already holds RAM administration rights. A RAM user without those
   rights cannot grant permissions to itself - forward this file to the
   account administrator instead.
2. Identities - Users (or Roles, for temporary access): select the target
   identity.
3. Grant permissions: either pick `AliyunECSReadOnlyAccess` (Option B), or
   switch to custom policy and paste the JSON from Option A.
4. Configure the aliyun CLI for that identity with `aliyun configure`. The
   scripts resolve credentials exclusively through the CLI default credential
   chain and take no credential argument; the only credential-related option
   is `--profile <name>` selecting an already-configured profile.
5. Verify with `python3 scripts/axes/ess_scaling_group_guide/sts_token.py`: the expected account UID must
   appear before any diagnosis is trusted.

Least-privilege checklist:

- Grant only the four actions in section 1; never a full-access or
  administrator policy, and never a wildcard action entry.
- Prefer a RAM role with a short session duration over a long-lived RAM user.
- Keep credentials out of the skill directory, out of logs and out of tickets;
  the CLI layer masks credential values in every error text before it can
  reach output.

## Axis: intranet-egress
# RAM Permissions

Minimum authorization for `alibabacloud-ecs-advanced-network-diagnostics (intranet-egress)`. Every action
below is invoked by a script in `scripts/`; no action is listed that the skill
does not call, and no action uses a wildcard.

## Action list

| RAM action | Product | API action | Version | Invoked by | Purpose |
| --- | --- | --- | --- | --- | --- |
| `sts:GetCallerIdentity` | sts | `GetCallerIdentity` | 2015-04-01 | `scripts/axes/intranet_egress/sts_token.py`, `scripts/axes/intranet_egress/ecs_connectivity_diagnose.py` | Identity and account-ownership baseline. Every later query is scoped to this account. |
| `ecs:DescribeInstances` | ecs | `DescribeInstances` | 2014-05-26 | `scripts/axes/intranet_egress/ecs_connectivity_diagnose.py` | Locate the instance and the peer instance; read state, region, private and public addresses, VPC, VSwitch, security group membership, outbound bandwidth. |
| `ecs:DescribeSecurityGroupAttribute` | ecs | `DescribeSecurityGroupAttribute` | 2014-05-26 | `scripts/axes/intranet_egress/ecs_connectivity_diagnose.py` | Read back the ingress and egress rules that are in effect right now: direction, policy, protocol, port range, remote CIDR, priority. |
| `vpc:DescribeVSwitches` | vpc | `DescribeVSwitches` | 2016-04-28 | `scripts/axes/intranet_egress/ecs_connectivity_diagnose.py` | VSwitch CIDR map, used for the same-subnet and cross-subnet private-access decision. |
| `vpc:DescribeRouteTableList` | vpc | `DescribeRouteTableList` | 2016-04-28 | `scripts/axes/intranet_egress/ecs_connectivity_diagnose.py` | Route table inventory for the VPC. Per-entry next-hop detail is not exposed by this query; the gap is declared in the report. |
| `vpc:DescribeNatGateways` | vpc | `DescribeNatGateways` | 2016-04-28 | `scripts/axes/intranet_egress/ecs_connectivity_diagnose.py` | Whether an available NAT gateway exists for an instance that has no public address. |
| `vpc:DescribeSnatTableEntries` | vpc | `DescribeSnatTableEntries` | 2016-04-28 | `scripts/axes/intranet_egress/ecs_connectivity_diagnose.py` | Whether an SNAT entry covers this instance's VSwitch or address. |

## Minimal policy fragment

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "sts:GetCallerIdentity",
        "ecs:DescribeInstances",
        "ecs:DescribeSecurityGroupAttribute",
        "vpc:DescribeVSwitches",
        "vpc:DescribeRouteTableList",
        "vpc:DescribeNatGateways",
        "vpc:DescribeSnatTableEntries"
      ],
      "Resource": "<narrow to the diagnosed instance, its VPC and its NAT gateway>"
    }
  ]
}
```

Fill the `Resource` element from the deployment's own resource-scoping
convention. Narrow it; never widen it, and never substitute an action wildcard
such as `ecs:` followed by a star. An over-broad action grant is a policy
defect, not a convenience.

## Split by privilege class

Non-mutating queries, tier 1 of the permission model. These run automatically:

```
sts:GetCallerIdentity
ecs:DescribeInstances
ecs:DescribeSecurityGroupAttribute
vpc:DescribeVSwitches
vpc:DescribeRouteTableList
vpc:DescribeNatGateways
vpc:DescribeSnatTableEntries
```

Execute-class, tier 2: no grant exists. In the shipped configuration this skill
is strictly read-only: the inspection-dispatch module is closed by an empty
`APPROVED_COMMAND_CLASSES` (asserted at import in
`scripts/axes/intranet_egress/_constants.py`), so no `RunCommand` can be
issued and no execute privilege is requested at all. `guest_command_gate.py`
does contain the dispatch path (`ecs:run-command` plus
`ecs:describe-invocations` for the read-back); opening it would require a code
change to that constant, and the central consent gate would still strip the
area's activation flags. The two actions are therefore absent from the policy
on purpose, not by omission.

In-guest evidence is collected manually instead: the scripts print the
inspection checklist, the customer runs the commands inside the instance and
pastes the output back as plain text, and the report continues from that text.
`scripts/axes/intranet_egress/guest_command_gate.py` validates a proposed
inspection command against the inspection-only text guards before it is handed
to the customer. The guards and the checklist are defined in
`scripts/axes/intranet_egress/_constants.py`; the full command reference is
[guest-inspection-commands.md](intranet-egress__guest-inspection-commands.md).

## Not granted, not invoked

Deliberately absent from the policy, because no script calls them:

- Any action that changes a security group rule, a network ACL, a route table,
  an SNAT entry, a NAT gateway, an EIP or a public address.
- Any action that starts, stops, reboots or re-images an instance.
- Any execute-class action that would run a command inside a customer
  instance, including Cloud Assistant dispatch, and any invocation read-back
  that only serves such a dispatch. In-guest evidence is always collected by
  the customer, by hand, from the printed checklist.
- Snapshot creation. Taking a snapshot before an interactive login session is a
  manual console step owned by the resource operator; this skill neither
  performs nor requires it, because the diagnosis path itself changes nothing.
- Monitoring metric queries. A monitoring read was considered for separating a
  traffic anomaly from a link anomaly, but the metric namespace, metric name and
  dimension set were never verified against the API metadata, so no such call
  was implemented rather than guessed. See "Verification status" below.

## Naming traps

RAM action names do not always equal the API action name, and the product prefix
in a RAM action does not always equal the CLI product token. Two concrete traps
that shaped this file:

- A monitoring query for the last metric value is authorized by a RAM action
  whose verb differs from the API name (`Query...` rather than `Describe...`).
  Guessing the RAM name from the API name produces a policy that looks right and
  denies at runtime. This is one reason the monitoring call was left
  unimplemented instead of assumed.
- STS identity resolution is a central service. It is invoked through the
  lowercase hyphenated CLI command form, while the RAM action keeps the
  PascalCase API name.

Never derive a RAM action name from an API name. Verify it, or leave the call
out.

## Verification status

- All seven API actions and their versions were verified against the Alibaba
  Cloud OpenAPI metadata for `ecs` 2014-05-26, `vpc` 2016-04-28 and `sts`
  2015-04-01, and are declared in `related_apis.yaml`.
- `ecs:` and `vpc:` RAM action names follow the standard
  `<product>:<ApiAction>` convention for the actions above.
- Not verified: whether a deployment's policy engine requires an explicit
  grant for `sts:GetCallerIdentity`. Identity resolution normally succeeds for
  any valid credential. If the engine rejects the action name, drop that single
  line; the diagnosis script already degrades gracefully when identity is
  unavailable and reports the missing baseline instead of guessing an account.

## Reporting a denial

When a query is denied, do not stop the diagnosis and do not retry blindly.

1. Name the exact action that was denied, from the table above.
2. Print the minimal policy fragment that adds only that action.
3. Use `NoPermission` when the denial comes from an explicit Deny statement or a
   permission verdict, and `ImplicitDeny` when no statement grants the action at
   all. These are the two literals this skill reports.
4. Record the query in the degradation log, keep running the remaining queries,
   and finish with `STATUS: DEGRADED` naming the evidence that is now missing
   and the conclusion that missing evidence prevents.

## Axis: network-quality-bandwidth
# RAM actions used by this skill

This skill is read-only. Every action below is a query that `scripts/` actually calls, and nothing
else is granted. No action name in this package carries a wildcard, and no action listed here is one
the code never reaches.

## Actions and their purpose

| Action | Used by | Purpose in this diagnosis |
| --- | --- | --- |
| `sts:GetCallerIdentity` | `scripts/axes/network_quality_bandwidth/sts_token.py`, `preflight` | confirms the configured profile works and records an account tag for traceability |
| `ecs:DescribeInstances` | `collect` | maps an instance id to its public IP and region, and lists the region inventory when only an address is known |
| `ecs:DescribeInstanceAttribute` | `collect` | the instance's own public bandwidth peak and billing mode |
| `vpc:DescribeEipAddresses` | `collect` | each EIP's configured peak, status, and whether it sits in a shared bandwidth package |
| `vpc:DescribeCommonBandwidthPackages` | `collect` | shared bandwidth package peak and status when an EIP belongs to one |
| `cms:DescribeMetricList` (the RAM action name is `cms:QueryMetricList`; API name and RAM name differ, so never derive one from the other) | `collect` (opt-in, only when the operator supplies the namespace and metric name) | the bandwidth series used to decide saturation over a stated window |

## No execution and no configuration action is requested

This package never asks for an action that runs a command in a guest, edits a resource, or changes a
billing or protection setting. Measurements that need to happen inside the operating system are
printed as instructions for the customer to run and paste back; see
[guest-command-whitelist.md](network-quality-bandwidth__guest-command-whitelist.md). Bandwidth peaks, billing modes, upgrades,
security group rules, reboots, and snapshots stay human actions in the console.

## Minimal policy

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeInstances",
        "ecs:DescribeInstanceAttribute"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "vpc:DescribeEipAddresses",
        "vpc:DescribeCommonBandwidthPackages"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "cms:QueryMetricList"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "sts:GetCallerIdentity"
      ],
      "Resource": "*"
    }
  ]
}
```

Notes that matter when tightening this further:

- The RAM action name is not always identical to the API name. The code calls the CloudMonitor API
  `DescribeMetricList`, while the grant above uses the RAM name `cms:QueryMetricList`. If your
  environment reports a different name, confirm it before editing the policy, and do not substitute a
  wildcard.
- Every statement above uses `Resource` set to the all-resources value. These are list and query
  actions, and whether each of them honours a narrowed resource ARN was not verified in this run;
  confirm it in the RAM documentation before tightening it. The real bound on this grant is the set
  of action names, all of which are read-only.
- If only the cloud-side capacity question matters, the two VPC query actions and the CloudMonitor
  query action can be dropped and the skill still completes, reporting the missing peaks and series as
  limitations rather than guessing them.

## When a call is refused

The scripts report `NoPermission` or `ImplicitDeny` as a named missing action plus the statement
above that grants it, and stop there. They never broaden a policy, never reuse another account's
profile, and never present a permission failure as a network fault.

## Axis: bandwidth-modify-guide
# RAM policies for this skill

The five actions below are the complete set that `scripts/` sends. The policy in
`related_apis.yaml`, the calls in `scripts/axes/bandwidth_modify_guide/bandwidth_modify_guide.py`, and this file are the same
five entries; none of them may drift apart.

| Action | Product / version | Sent by | Why the skill needs it |
| --- | --- | --- | --- |
| `sts:GetCallerIdentity` | sts / 2015-04-01 | `scripts/axes/bandwidth_modify_guide/sts_token.py` | proves the default credential chain resolves and tags the report with the account |
| `ecs:DescribeInstances` | ecs / 2014-05-26 | `scripts/axes/bandwidth_modify_guide/bandwidth_modify_guide.py` | live bandwidth value, bandwidth billing mode, public IP shape, charge type, state |
| `ecs:DescribeInstanceStatus` | ecs / 2014-05-26 | `scripts/axes/bandwidth_modify_guide/bandwidth_modify_guide.py` | cross-checks the reported state for "paid but not effective" cases |
| `ecs:DescribeAvailableResource` | ecs / 2014-05-26 | `scripts/axes/bandwidth_modify_guide/bandwidth_modify_guide.py` | optional sellability lookup before a change |
| `vpc:DescribeEipAddresses` | vpc / 2016-04-28 | `scripts/axes/bandwidth_modify_guide/bandwidth_modify_guide.py` | EIP status and binding, used by the public IP replacement path |

There is deliberately no wildcard statement in this file and no write action. The skill has no
mutation surface: bandwidth changes, billing-mode conversions, temporary upgrades, EIP conversion,
allocation, binding and release, snapshot creation, restarts, refunds and unsubscriptions are all
performed by the customer in the console, and the skill only guides them there.

## Minimal policy

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "sts:GetCallerIdentity",
        "ecs:DescribeInstances",
        "ecs:DescribeInstanceStatus",
        "ecs:DescribeAvailableResource",
        "vpc:DescribeEipAddresses"
      ],
      "Resource": "*"
    }
  ]
}
```

`Resource` is `*` here because these query actions do not support resource-level authorisation for
a region-scoped list call. To narrow it further, scope the statement to the account and region and
list the instance collection explicitly, for example
`acs:ecs:{region-id}:{account-id}:instance/{instance-id}`, and note that a region-wide survey then
returns only the instances the caller may see.

## When a call is denied

Quote the two literals the platform returns, `NoPermission` and `ImplicitDeny`, and name the exact
action that is missing. Do not paraphrase the denial as a generic permission problem, and do not
work around it by removing the field from the report: report the gap and mark the run `DEGRADED`.

```
[WARN] vpc:DescribeEipAddresses -> NoPermission (ImplicitDeny)
declared params: PageNumber=1, PageSize=50, RegionId=us-west-1
```

The remediation text is always the same shape: add the single listed action to the caller's policy,
or run under a profile that already has it. Never ask the customer to paste a key pair, a token or
a profile file into the conversation; the skill reads the default credential chain only.

## Notes for anyone extending this skill

* Adding a call means adding the same line to `related_apis.yaml`, to `ACTION_WHITELIST` in
  `scripts/axes/bandwidth_modify_guide/_cli.py`, to `RAM_ACTIONS` in `scripts/axes/bandwidth_modify_guide/_constants.py`, and to this table. Four places,
  one action.
* A RAM action name is not always the API name. Before listing any new action, look up its real
  authorisation name rather than deriving it from the action string; see
  [evidence-gaps.md](bandwidth-modify-guide__evidence-gaps.md).
* A write action would change the character of this skill, not just its policy. It is out of scope
  for this tier, and `scripts/axes/bandwidth_modify_guide/_cli.py` rejects it at the single call site even if a caller tries.

## Axis: slb-backend-diagnosis
# Minimal Read-Only RAM Policy

This skill performs strictly read-only diagnosis of the traffic path between
load balancers (CLB / ALB / NLB) and backend ECS instances. It only calls
Describe / Get / Query-class read actions. No wildcard action (any asterisk
form, at the product or global level) is used anywhere in this policy, and no
mutating action is granted or needed.

## Required actions

| # | RAM Action | API Version | Purpose |
|---|---|---|---|
| 1 | `sts:GetCallerIdentity` | 2015-04-01 | Verify the caller identity and derive the account UID label (`scripts/axes/slb_backend_diagnosis/sts_token.py`, and the built-in identity step of `scripts/axes/slb_backend_diagnosis/slb_backend_diagnosis.py`) |
| 2 | `ecs:DescribeInstances` | 2014-05-26 | Backend ECS instance status, zone spread, instance type, security-group bindings, IP facts (`scripts/axes/slb_backend_diagnosis/slb_backend_diagnosis.py`) |
| 3 | `cms:QueryMetricLast` | 2019-01-01 | Latest CloudMonitor datapoints per backend instance (`scripts/axes/slb_backend_diagnosis/slb_backend_diagnosis.py`; the API name is `DescribeMetricLast` -- **RAM action name differs from the API name**, do not derive one from the other) |
| 4 | `vpc:DescribeEipAddresses` | 2016-04-28 | EIP status, bandwidth and binding facts, optionally narrowed to a declared load-balancer instance (`scripts/axes/slb_backend_diagnosis/slb_backend_diagnosis.py`) |

All four actions are read-only. They never change any resource, listener,
security group, billing state or configuration.

## Intentionally undeclared: `ecs DescribeInstanceTypes`

The diagnosis script also issues a best-effort `DescribeInstanceTypes` call
(instance-type ceilings for "same weight but unbalanced load" suspicions).
The RAM permission point of that API is **not yet verified** for this tier,
so it is deliberately NOT listed in the policy above. Behavior without it:
the call fails with `NoPermission` / `ImplicitDeny`, the script records a
`[WARN]` line, marks the ceiling section degraded and continues -- the rest
of the diagnosis is unaffected. Once the permission point is verified by the
maintainers, add it here as a fifth explicit action (never as a wildcard).

## Full policy document

```json
{
  "Version": "1",
  "Statement": [
    {
      "Sid": "VerifyCallerIdentity",
      "Effect": "Allow",
      "Action": [
        "sts:GetCallerIdentity"
      ],
      "Resource": "*"
    },
    {
      "Sid": "ReadOnlySlbBackendFacts",
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeInstances",
        "cms:QueryMetricLast",
        "vpc:DescribeEipAddresses"
      ],
      "Resource": "*"
    }
  ]
}
```

Notes:

- Every action is listed explicitly; wildcard action entries are prohibited
  for this skill.
- `Resource: "*"` is the practical minimum here: the queries are
  account/region-level read APIs (instance listings, metric datapoints, EIP
  inventories) and the skill only ever queries the resource IDs the customer
  named. Read-only effect is guaranteed by the action list itself.
- No `Deny` statements are required; anything not listed above stays denied
  by default (implicit deny).

## Read-only guarantee

The granted action set contains no mutating verb of any kind, so the
credential physically cannot change any cloud resource through this skill.
In addition, this skill never executes commands inside customer instances
and never accepts panel or instance passwords; all corrective actions are
output as step guidance for the customer to perform in their own console.

## Error-code mapping (authorization failures)

| Error code (stderr / body `Code`) | Meaning | What to grant |
|---|---|---|
| `NoPermission` / `NoPermission.*` | The RAM identity lacks one specific action above | The exact action named in the error message, from the table above |
| `ImplicitDeny` | Denied by policy because no statement allows the action | The matching action from the table above |
| `InvalidAccessKeyId` / `SignatureDoesNotMatch` | Credential itself invalid | Re-configure the aliyun CLI credential chain (the CLI default credential chain); never paste keys into tickets or scripts |
| `SDK.InvalidCredential` / `DefaultChainFailed` | The CLI could not resolve any credential | Configure the default credential chain first |

When a permission error occurs the scripts print the failing action plus a
pointer to this file, then continue with the remaining checks (partial
evidence beats no evidence). Cross-account resources (for example instances
owned by another account or by a separately managed platform) are never
visible to these queries; the report states that boundary honestly.

## Resource scope

| Aspect | Scope |
|---|---|
| Region | The region passed via `--region-id` (no silent region default is applied in the report) |
| Resources | Only the ECS instance IDs, EIP inventory and metric dimensions named or resolved in that region under the current credential |
| Data exposed | Instance status / zone / type / security-group IDs / IP addresses, latest CPU and traffic datapoints, EIP status and bandwidth -- read facts only |
| Mutations | None possible; only Describe / Get / Query-class actions are granted |

## How to grant

Option A -- RAM user (same-account use):

1. RAM console -> Identities -> Users: select the RAM user.
2. Permissions -> Policies -> create policy -> Script mode: paste the JSON
   above.
3. Attach the policy to the RAM user.
4. Configure the aliyun CLI with that RAM user's credential
   (the CLI default credential chain). The scripts resolve credentials exclusively through
   the aliyun CLI default credential chain; they never take key arguments.

Option B -- RAM role (temporary access):

1. RAM console -> Identities -> Roles: select a role trusted by the calling
   account.
2. Attach the policy above to the role.
3. Configure the assumed-role credential as a named CLI profile and pass it
   to the scripts with `--profile <name>`.

Least-privilege checklist:

- Grant only the actions above; never attach administrator or full-access
  system policies for this skill.
- Prefer short-lived role credentials over long-lived RAM-user keys.
- Never share credentials; never send keys in plaintext in a ticket or chat
  (if already sent, rotate them immediately).

## Axis: vpc-connectivity-check
# RAM Policies - alibabacloud-ecs-advanced-network-diagnostics (vpc-connectivity-check)

## 1. Scope of this document

This skill is **strictly read-only**. The list below is the complete set of
RAM action permissions the scripts can ever require - one entry per OpenAPI
action actually invoked through `scripts/axes/vpc_connectivity_check/_cli.py`, aligned three ways with
`related_apis.yaml` and with the hard whitelist
`ALLOWED_ACTIONS` in `scripts/axes/vpc_connectivity_check/_constants.py`. Any action not listed here is
rejected by the whitelist guardrail before a process is spawned, so the
credential never needs a permission this document does not declare.

No write permission is required or requested. Remediation of a found
misconfiguration is always performed by a human in the console (see the
manual guidance emitted by the scripts), never by this skill.

## 2. Required read-only actions

| Product | RAM action | API version | Why the skill needs it |
|---|---|---|---|
| ecs | `ecs:DescribeInstances` | 2014-05-26 | Source of truth for `VpcId`, `VSwitchId`, `ZoneId`, primary/secondary private IPs, bound security-group IDs, instance type and charge type - used by the pair, transfer, ip-inventory and public-path checks |
| ecs | `ecs:DescribeInstanceStatus` | 2014-05-26 | Live running state context for the compared instances (a stopped instance answers nothing on any port) |
| ecs | `ecs:DescribeSecurityGroupAttribute` | 2014-05-26 | Rule-level read of the in-effect security groups: direction, policy, protocol, port range, source/destination and priority, so the pair check judges the actual rules instead of only the bindings |
| ecs | `ecs:DescribeAvailableResource` | 2014-05-26 | Availability-zone context for the instance family, which supports the "target vSwitch zone is not selectable" reading |
| vpc | `vpc:DescribeEipAddresses` | 2016-04-28 | EIP presence and in-use status for the "reachable on the intranet but not from the internet" branch |
| sts | `sts:GetCallerIdentity` | 2015-04-01 | Verifies which account the active credential belongs to and supplies the account UID traceability label; every result is scoped to this single account |

These are the exact action names to grant. Do not widen them.

## 3. Least-privilege policy fragment

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeInstances",
        "ecs:DescribeInstanceStatus",
        "ecs:DescribeAvailableResource",
        "ecs:DescribeSecurityGroupAttribute",
        "vpc:DescribeEipAddresses",
        "sts:GetCallerIdentity"
      ],
      "Resource": "*"
    }
  ]
}
```

`Resource: "*"` is intentional and is the narrowest practical shape here: the
listed actions are collection-level read queries whose scope is already
limited by the `RegionId` and instance-ID parameters the caller passes, and
several of them accept no single-resource ARN at request time. The grant
still contains no write action and no wildcard action name.

## 4. Wildcard prohibition

Never grant or document a wildcard action for this skill: a permission entry
must always name one complete, verified action, and a product prefix followed
by an asterisk is never acceptable here. Also never add a policy entry that is
not backed by an actual call in `scripts/`. If a future version of the skill
needs another read action, it must first be verified (existence, parameter
names, response fields) and then added to all three places at once:
`scripts/axes/vpc_connectivity_check/_constants.py`, `related_apis.yaml`, and this file.

## 5. Missing-permission handling

When a call is refused because the RAM identity lacks one of the actions
above, the scripts degrade gracefully: the failing action is reported as a
`[WARN]` line plus a "Graceful Degradation Log" entry, and the run ends with
`STATUS: DEGRADED` (or `STATUS: FAIL` when no evidence at all could be
collected).

Agent behaviour on a permission failure:

1. Name the **exact** missing action (for example
   `ecs:DescribeAvailableResource`) rather than reporting a generic error.
2. Quote the literal error code returned by the API - authorization
   failures surface as `NoPermission` or `ImplicitDeny`.
3. Emit the minimal-scope fragment from section 3, trimmed to that one action, so
   the customer or administrator can grant it.
4. Never work around the denial: no alternate credential, no assumption of a
   different role, and no attempt to obtain or handle an AccessKey pair
   directly. Authentication always comes from the aliyun CLI default
   credential chain.

## 6. Credential handling rule

This skill performs **no** explicit credential handling. It never reads,
prints, caches, stores or transmits an AccessKey ID, AccessKey secret or STS
token, and it never asks the customer to paste one. The CLI error text that
the scripts do surface is passed through credential masking first, so any
`AccessKeyId` / `SecurityToken` / signature value inside a signed-request
echo is replaced with `***` before it can appear in output. To switch
account, the customer configures the CLI credential profile externally
(the CLI default credential chain) and passes `--profile` to the entry script.

## 7. Related documents

- Skill entry point and execution contract: `../SKILL.md`
- Symptom routing and root-cause decision tree:
  `vpc-intranet-connectivity.md`

## Axis: smtp-block-diagnosis
# RAM Policy Requirements

Exact action list used by this skill's scripts, one entry per invoked read
API; the consent-gated guest probe is documented separately below.
No wildcard actions (`prefix` + colon + asterisk) appear in this file, by
policy: every action is enumerated, and least privilege is the point.

Permission model (RO+G): this skill makes **no cloud configuration change**
and it never submits, tracks or promises a port-25 unblock application. Its
one state-changing-from-the-cloud-API capability is dispatching a single
**inspection-only** command into the customer's own Linux instance through
Cloud Assistant. That dispatch happens only after the operator has shown the
user the exact command text plus scope, reversibility and duration, and the
user approved that one command (SKILL.md 'Guest Evidence Gate'). Without the
confirmation token the scripts do not call the probe operation at all, and
every in-guest question falls back to commands the CUSTOMER runs in their own
session.

## Required actions

| # | Action | API version | Product endpoint | Used by | Purpose |
|---|--------|-------------|------------------|---------|---------|
| 1 | `sts:GetCallerIdentity` | 2015-04-01 | `sts.aliyuncs.com` (central) | `scripts/axes/smtp_block_diagnosis/sts_token.py`, entry script identity step | Verify the caller, label the report with the account UID, surface the sub-account permission-gap case |
| 2 | `ecs:DescribeInstances` | 2014-05-26 | regional ECS endpoint via `--region` | `scripts/axes/smtp_block_diagnosis/ecs_smtp_block_diagnosis.py` | Locate the instance; read region, status, network type, public-IP form (fixed public IPv4 vs EIP vs classic), attached security-group ids |
| 3 | `ecs:DescribeInstanceStatus` | 2014-05-26 | regional ECS endpoint via `--region` | `scripts/axes/smtp_block_diagnosis/ecs_smtp_block_diagnosis.py` | Cross-check the lifecycle state (rules out "instance stopped, so no mail"); refuses a probe on a non-Running instance |
| 4 | `ecs:DescribeInvocations` | 2014-05-26 | regional ECS endpoint via `--region` | `scripts/axes/smtp_block_diagnosis/ecs_smtp_block_diagnosis.py` (`--include-invocations`, and the probe read-back) | List the customer's own past Cloud Assistant invocation records, and fetch the status/output (`IncludeOutput=true`) of the one probe this skill dispatched |
| 5 | `ecs:DescribeSecurityGroupAttribute` | 2014-05-26 | regional ECS endpoint via `--region` | `scripts/axes/smtp_block_diagnosis/ecs_smtp_block_diagnosis.py` (send direction, per attached security group) | Read the EGRESS rules of the instance's attached security groups to decide whether a DROP rule covers TCP 25/465/587; without it the cloud-side rule layer is reported UNKNOWN |

Actions 1–5 are Describe/Get reads and are the complete set of RAM actions
this skill needs declared for its own operation. Action 5 is read-only: it
never authorizes, revokes or edits a rule.

## Consent-gated probe operation (Class B) - no declared grant

The guest probe is dispatched through Cloud Assistant via the CLI plugin-mode
command `run-command` (the underlying API name is `RunCommand`, declared in
`related_apis.yaml`). It is a write-class operation even though the command it
carries only inspects, which is exactly why it carries no entry in the policy
statement below: it runs only under whatever rights the customer's own
credentials already hold, and only after the 'Guest Evidence Gate' disclosure
and the user's approval of that one command (`--execute-probe` +
`--user-confirmation`). The dispatchable text is a closed set of templates held
in `GUEST_PROBES` in `scripts/axes/smtp_block_diagnosis/_constants.py`, never user input. A principal
limited to the read-only grant is a supported mode, not a defect: the probe is
then denied and the report degrades to the manual readings checklist.

## Minimal policy document

```json
{
  "Version": "1",
  "Statement": [
    {
      "Sid": "SmtpBlockDiagnosisEvidenceAccess",
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeInstances",
        "ecs:DescribeInstanceStatus",
        "ecs:DescribeInvocations",
        "ecs:DescribeSecurityGroupAttribute",
        "sts:GetCallerIdentity"
      ],
      "Resource": "*"
    }
  ]
}
```

Notes on the document:

- The probe operation carries no entry in the document above on purpose: it
  is consent-gated and runs under the customer's own credentials wherever the
  in-guest probe channel is actually wanted. A principal limited to the
  read-only statement still runs the skill end to end, answering the guest-side
  questions from the manual readings checklist instead (`STATUS: DEGRADED`
  until those arrive).
- **Read the privilege caveat before enabling the probe.** Granting the
  underlying `RunCommand` capability lets a principal run commands as root
  inside the instances it can reach; RAM cannot express "only these four
  inspection templates". The confinement to inspection-only text is enforced
  in this skill's code (whitelisted templates, target host regex, prohibited
  verb and redirect checks, one probe per approved run, confirmation token).
  Enable it only for a principal you trust to run this skill, and narrow
  `Resource` to the specific instance ARNs if your account supports
  resource-level authorization for ECS write actions — check the current ECS
  authorization reference rather than assuming.
- `Resource: "*"` above is the account-wide form used because the read
  actions in the first statement need no resource scoping; it is not a claim
  that scoping is unsupported.
- Deny statements are unnecessary: everything outside the listed actions is
  already unavailable to the principal.

## Never granted, never called

Deliberately absent from the policy above — the skill refuses these even if
the credential happens to allow them, because they would cross from
diagnosis into change management:

- security-group rule writes (`AuthorizeSecurityGroup`,
  `RevokeSecurityGroup`, `ModifySecurityGroupRule`, `…Egress` variants) and
  rule readers that are not part of this tier's verified API surface;
- instance lifecycle writes (`StartInstance`, `StopInstance`,
  `RebootInstance`, `DeleteInstance`, instance reconfiguration);
- every Cloud Assistant action other than `RunCommand` with an inline
  whitelisted template — notably `InvokeCommand` (it runs a stored command id
  this skill cannot audit), `CreateCommand`, `SendFile`, `StartTerminalSession`,
  `StopInvocation`, `DeleteCommand`;
- VPC / route / NAT / EIP association writes and any guest firewall edit;
- anything touching the port-25 unblock application or mail-product
  activation and billing (no public API exists for the application workflow
  at all — see references/smtp-block-diagnosis__unblock-application-path.md).

## When access fails

The scripts surface the raw API error code (masked of any credential
material). Expected denial literals and handling:

| Literal seen | Meaning | Action for the administrator |
|--------------|---------|------------------------------|
| `NoPermission` | the principal lacks one of the five read actions | attach the policy above (or add the named missing action) to the principal, then re-run |
| `ImplicitDeny` | no policy grants the action at this scope | same remedy; check control policies / resource-group boundaries |

A denial on the `run-command` probe is not fatal: the entry script reports the probe
as `dispatch-failed`, keeps the rest of the diagnosis, and the manual
readings checklist closes the same evidence gap. When reporting a denial to
the user, name the missing action explicitly and point at this file — never
invent a broader grant.

## Sub-account note (matches a recurring ticket pattern)

RAM sub-accounts frequently CAN run the Describe/Get queries above yet
CANNOT view or submit the port-25 unblock application in the console. That
second gap is outside this policy's scope and outside this skill's handling:
detect it with `scripts/axes/smtp_block_diagnosis/sts_token.py` (identity type `SubUser`), then follow
references/smtp-block-diagnosis__handoff-boundaries.md toward the RAM authorization diagnosis — the
skill never edits grants itself.

## How to attach (manual, customer side)

1. RAM console → Permissions → Policies → create a policy from the JSON
   document above (script mode).
2. Attach it to the RAM user or role that will run the diagnosis.
3. Ensure the aliyun CLI default credential chain resolves to that
   principal (the CLI default credential chain); this skill never accepts credential
   values as arguments and never prints them.
