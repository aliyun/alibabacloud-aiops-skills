# RAM authorization failure guide (CLI / OpenAPI / Terraform)

Knowledge base for the axis: *a cloud API call made from the CLI, an SDK, Terraform or the Workbench
CLI is refused for authorization reasons.* Everything below is attribution and guidance for the
customer to act on. This skill never edits a policy, never attaches a grant, and never retries the
refused call on the customer's behalf.

> **Scope of the action names in this file.** Sections 2 and 3 name write-side actions - a launch and
> the metadata change that follows it, and an interface address assignment - only as grants for **the
> customer's own identity**, which the customer applies in their own console. They are deliberately
> absent from this skill's permission declaration: this skill itself calls nothing beyond the three
> read actions listed in [ram-policies.md](ram-policies.md), and `_cli.call_ecs` refuses anything else.

## 1. Read the body before touching anything

Pull the fields out of the pasted response (`analyze-authz` does this) and place the failure on one
row:

| Field values in the body | Layer that failed | Who fixes it, where |
| --- | --- | --- |
| `NoPermissionType: ImplicitDeny` **and** `PolicyType` mentions `ResourceGroupLevel` | the identity has no grant **in the scope of that resource group** | customer, RAM console, authorization scope = that group |
| `NoPermissionType: ImplicitDeny`, account-scope `PolicyType` | no matching Allow anywhere for that identity | customer, RAM console, account scope |
| `NoPermissionType: ExplicitDeny` | some statement denies the call; an Allow can never override a Deny | customer, RAM console (and any organization guardrail owner) |
| HTTP 403 with `NoPermission` wording but no `PolicyType` / `NoPermissionType` | insufficient evidence; possibly trust policy, possibly an STS role that was not assumed | collect the fields listed in section 5 |
| `NoPasswordLogin` wording from the Workbench CLI | the API call behind the login was refused, not the OS password | [workbench-cli-login-guide.md](workbench-cli-login-guide.md) |
| 403 wording plus an account-threshold or parameter complaint | not an authorization problem at all | [terraform-cli-error-map.md](terraform-cli-error-map.md) |

An **account-level Allow does not lift a resource-group-level ImplicitDeny**. That single fact is the
root cause of the launch-denial ticket this tier is built on, and it is the first thing to test when a
customer says "the policy is already attached".

## 2. Resource-group launch checklist (provisional operator answer)

Source: ticket 000FLRZSHR. A RAM user launching ECS instances through Terraform into resource group
`rg-...` was refused while an account-level Allow was attached. The operator's final answer, after the
customer challenged an initial account-level suggestion, was:

1. The launch action **is** resource-level authorizable - grant it in the scope of the target
   resource group.
2. The instance creation itself must specify that resource group.
3. The VPC and security group used by the launch must also live in that resource group, otherwise
   their reads are refused at the same layer.
4. Billing/cost actions are **not** resource-group authorizable; grant those system policies at
   account scope.
5. Rehearse with the RAM user before promoting the setup to production.

The Action set the operator supplied for that flow (the orchestration calls all of them, including
the post-launch metadata call, so a partial set fails on the next step):

| Service | Action | Why the orchestration needs it |
| --- | --- | --- |
| ecs | `RunInstances` | the launch itself |
| ecs | `ModifyInstanceMetadataOptions` | applied by the provider right after the launch |
| ecs | `DescribeImages` | image resolution during planning |
| ecs | `DescribeInstanceTypes` | type validation |
| ecs | `DescribeSecurityGroups` | group lookup for the launch |
| ecs | `DescribeKeyPairs` | credential resolution |
| ecs | `DescribeLaunchTemplates` | template-based launches |
| ecs | `DescribeInstances` | state read-back and diffing |
| vpc | `DescribeVpcs` | network resolution |
| vpc | `DescribeVSwitches` | vSwitch and CIDR resolution |
| vpc | `DescribeRouteTables` | network completeness |
| vpc | `DescribeNetworkAcls` | network completeness |

> **Unverified and must be confirmed before quoting as certain.** The customer in that ticket cited
> official documentation stating the launch action is *not* resource-group authorizable, which
> contradicts the operator's answer above. This skill passes on the operator's answer as a
> provisional position because it is the only complete answer of record; the current official
> wording was not reachable as evidence in this build. If a customer quotes the documentation, treat
> the conflict as unresolved, state both positions, and route the confirmation to the RAM
> documentation or the ticket's owning team rather than picking a side.

## 3. Policy document format faults

Source: ticket 0008MRM9JY, where the customer's own hand-written custom policy kept failing. The
three faults below are what `analyze-authz --policy-text` / `--policy-file` lints for. The lint reads
only the text the customer pastes; it never sees what is attached in the account.

1. **Unsupported condition key.** A `Condition` block whose key the listed actions do not support -
   the observed case was a resource-group condition key on ECS network-interface actions. The
   statement then silently stops matching, and the caller sees a denial even though the Allow is
   present. Fix: drop the unsupported key; scope by the authorization scope selected in the console
   instead.
2. **Resource does not cover the object the action addresses.** The observed call was a
   private-address assignment on a network interface (`AssignPrivateIpAddresses` /
   `UnassignPrivateIpAddresses`), but the `Resource` list carried no `networkinterface` entry. Fix:
   declare that resource type, as in the example below.
3. **Wrong resource-type prefix in the ARN.** Pointing an interface-level action at an `instance/`
   ARN does not match; the ARN segment must be the resource type the action itself declares.

Working shape for an interface-scoped grant, narrowed by resource type rather than by an account-wide
statement:

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ecs:AssignPrivateIpAddresses",
        "ecs:UnassignPrivateIpAddresses",
        "ecs:DescribeNetworkInterfaces"
      ],
      "Resource": [
        "acs:ecs:<region>:<account-id>:networkinterface/<interface-id>",
        "acs:ecs:<region>:<account-id>:instance/<instance-id>"
      ]
    }
  ]
}
```

`DescribeNetworkInterfaces` is listed because the customer needs to read the interface before
assigning to it; it is an example of a grant for **their** identity, not a call this skill makes.

## 4. What this skill will not do

- Suggest `AdministratorAccess`, a full-access ECS system policy, or a long-lived AccessKey to make a
  denial go away. The customer in the source ticket asked explicitly for an auditable minimal answer,
  and that is the standard here.
- Decide the fix by guessing at the policy. Attribution comes from the body fields, the effective
  identity, and read-only resource facts.
- Run any of the actions in section 2 or 3. They belong to the customer's workload, and to the
  customer's console.

## 5. Evidence to ask the customer for

Ask for these before recommending any change, and say which conclusion each one unlocks:

1. The complete response body - Code, message, `RequestId`, `NoPermissionType`, `PolicyType`.
2. The RAM user / AccessKey that signed the call, and the principal ARN they see in the console. (The
   skill's own `preflight` reports the identity **this run** uses; it is not the customer's caller.)
3. The policy document JSON exactly as saved, plus which policies are attached to the user and with
   which authorization scope - the attachment view is only visible in the customer's console.
4. The target resource group id, and whether the VPC, vSwitch and security group named in the
   configuration are inside it.
5. For a Terraform path: variable values, plan output, provider version.

## 6. Re-verification after the customer acts

1. The customer re-runs the plan or the CLI call, and pastes the new body - including the new
   `RequestId`, which is what proves this is a fresh attempt rather than a cached failure.
2. This skill then reads back the result with `run-state` / `az-impact` (region, zone, vSwitch,
   resource group of the instance that the call produced).
3. If a *different* action is now refused, that is progress, not regression: the next layer of the
   orchestration's action set has surfaced. Return to section 2 rather than widening the previous
   grant.
4. If the customer reports success but cannot paste the response, record the closure as
   unverified - exactly as the source ticket stayed after the operator's final answer.
