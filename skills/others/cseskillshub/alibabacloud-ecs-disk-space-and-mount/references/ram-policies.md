# RAM permissions for alibabacloud-ecs-disk-space-and-mount (union of 5 axes, per-axis sections
# are verbatim copies of member specs that each passed the static gate)
disk-capacity-cleanup
# RAM policy — read-only surface for disk capacity and inode diagnosis

This skill is **read-only**. It declares exactly three actions and no more. The
resource policy below is the minimum that lets `scripts/axes/disk_capacity_cleanup/disk_capacity_diagnose.py`
collect evidence; anything beyond it is not needed and must not be granted.

## Authorized actions

| RAM action | Purpose in this skill | Where it is called |
| --- | --- | --- |
| `ecs:DescribeDisks` | Read cloud disk records: size, category, type, status, attach target, portability, multi-attach, billing class, snapshot-policy linkage | `scripts/axes/disk_capacity_cleanup/disk_capacity_diagnose.py` |
| `ecs:DescribeInstances` | Read the instance context behind those disks: running state, zone, OS family, instance type | `scripts/axes/disk_capacity_cleanup/disk_capacity_diagnose.py` |
| `sts:GetCallerIdentity` | Prove the local CLI credential chain works and derive the account traceability label | `scripts/axes/disk_capacity_cleanup/sts_token.py` |

Every action above is declared in full, by its exact name. Prefix or suffix
wildcard grants are disallowed for this skill, because a wildcard would also
cover mutating actions this skill is designed never to call. No mutating,
provisioning or permission-changing action is authorized or declared.

## Minimal policy fragment

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeDisks",
        "ecs:DescribeInstances"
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

`Resource: "*"` is acceptable here because both ECS actions are read-only list
calls whose scope is already narrowed by the region and the resource id supplied
on the command line. A tighter policy may replace it with
`acs:ecs:<region-id>:<account-id>:disk/<disk-id>` and
`acs:ecs:<region-id>:<account-id>:instance/<instance-id>`.

## Scope notes

* Region scoping: the policy needs entries only for the regions the operator
  diagnoses; a single-region account can pin `acs:ecs:<region-id>:...`.
* Resource-group scoping: if the disks live in one resource group, grant the
  policy at that resource group instead of the account.
* The identity action is global and needs no region.

## When a call is denied

The scripts report denial with the literals `NoPermission` or `ImplicitDeny`,
together with the exact action that was missing, and never with a generic
permission wording. The recovery is always the same: ask the account
administrator to attach the fragment above for the missing action only, then
re-run the identical command. The skill does not ask for, read, store or pass any
credential material — the local CLI default credential chain is the only source,
and refreshing it is done with `aliyun configure` by the operator.

## Credential and data-handling rules baked into the code

* Access keys, security tokens and passphrases never appear as command arguments;
  see the masking step in `_cli.py`, which redacts sensitive key/value pairs from
  every error string before it is printed.
* The report contains resource identifiers, sizes and statuses only, so it can be
  pasted into a ticket without leaking customer data.
* The account label printed in the report keeps only the trailing four digits of
  the account id.

disk-init-guide
# RAM policies

Every action below is one that `scripts/axes/disk_init_guide/disk_init_guide.py` can actually issue.
Actions are enumerated one by one, never as a family pattern or a prefix match.
`related_apis.yaml` lists the same set with the API versions.

This skill is **not** limited to non-mutating calls: it declares two write
actions, `RunCommand` and `CreateSnapshot`, both spelled with the same `ecs:`
prefix as the metadata-only actions below, and each of them sits behind the
confirmation gate described in `SKILL.md` section 3. Every other mutating
cloud operation is out of scope and is never granted here.

## Actions that only return metadata

| Action | Purpose in this skill |
|---|---|
| `ecs:DescribeInstances` | power state (the greyed-out entry question), OS type, image id, security groups, public addresses |
| `ecs:DescribeDisks` | system versus data role, category, size, attachment state, `DeleteWithInstance`, `MultiAttach` |
| `ecs:DescribeSnapshots` | whether the source snapshot or image snapshot still exists, and whether a pre-reset backup is accomplished |
| `ecs:DescribeInvocations` | result and output of one dispatched inspection command |
| `sts:GetCallerIdentity` | which account produced the report |

## Actions that create or dispatch something (confirmation gate)

| Action (under the `ecs:` prefix) | What it does | Gate |
|---|---|---|
| `RunCommand` | dispatches **one** command from the inspection whitelist to Cloud Assistant on the named instances | the customer must be told the command, the target, the effect and the reversibility, and must approve that single run |
| `CreateSnapshot` | creates one billable snapshot of one disk | the customer must approve the new recurring charge |

`RunCommand` also implies that the target instance accepts Cloud Assistant
calls; nothing inside the guest is written by the whitelisted commands.

## Minimal policy snippets

Inspection and identity only (enough for `identity`, `precheck`,
`reinit-failure`):

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeInstances",
        "ecs:DescribeDisks",
        "ecs:DescribeSnapshots",
        "ecs:DescribeInvocations"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": ["sts:GetCallerIdentity"],
      "Resource": "*"
    }
  ]
}
```

Add one more Allow statement, in the same shape as the two above, only if the
confirmation-gated modes should be usable: its Action list takes exactly the
two gated actions, `RunCommand` and `CreateSnapshot`, each spelled with the
same `ecs:` prefix as the metadata-only actions in the first snippet.

Narrow `Resource` to the specific instance and disk ARNs of the case when the
customer's own RAM policy is being written; the `*` above only means "all
resources of this action type", never "all actions".

## Failure handling

| Observed | Meaning | What the report says |
|---|---|---|
| `NoPermission` | the RAM policy lacks that action | names the missing action and points at the snippet above |
| `ImplicitDeny` | a control policy or a resource-group policy denies it | states that the sub-account cannot proceed and a human with the owning account must act |
| `InvalidAction` / `is not a valid api` | the action name is wrong for this API version | stops; the action is not retried and is never invented |

A denied `RunCommand` call never becomes "ask the customer for their keys". The
only fallback is a customer-run command whose output is pasted back, and the
report then carries `STATUS: DEGRADED` with the missing reading named.

## Not granted, by design

The mutating operations that actually perform a reset, an operating-system
change, a power transition, a snapshot removal or any partition, format or mount
change are deliberately absent from this file. They appear only as help-document
links for manual console steps in `init-precheck.md`, `reinit-failure.md`,
`data-disk-init-linux.md`, `data-disk-init-windows.md`,
`post-reset-checklist.md` and `snapshot-first-and-billing.md`.

local-disk-risk-guide
# Minimal Read-Only RAM Policy

This skill performs strictly read-only evidence queries for ECS
local-disk / special-storage risk cases, plus an STS identity check. It
never runs anything inside a customer instance and never changes any
resource, so the credential only needs the five query actions below. No
asterisk (wildcard) action entries are used or allowed anywhere in this
policy.

## Required actions

| # | RAM Action | API (product / version) | Purpose |
|---|---|---|---|
| 1 | `ecs:DescribeInstances` | ECS `2014-05-26` | Instance facts: existence, type/family, zone, state (`scripts/axes/local_disk_risk_guide/check_local_disk_risk.py`, all evidence modes) |
| 2 | `ecs:DescribeDisks` | ECS `2014-05-26` | Disk inventory and per-disk category/size/zone/state -- the local-vs-cloud classification input (`--inspect` / `--scan` / `--check-disk`) |
| 3 | `ecs:DescribeSnapshots` | ECS `2014-05-26` | Snapshot existence evidence: proves backup rows appeared after the customer's manual backup step (`--inspect` / `--scan`) |
| 4 | `ecs:DescribeInstanceStatus` | ECS `2014-05-26` | Optional batch state cross-check (`--with-status`) |
| 5 | `sts:GetCallerIdentity` | STS `2015-04-01` | Verify the caller and derive the UID traceability label (`scripts/axes/local_disk_risk_guide/sts_token.py`) |

All five are Describe/Get-class read actions. The ECS RAM permission-point
names match the API names exactly for this skill's set (verified against
the api contract list of the four actions; `RegionId` is the shared
required request parameter -- note that a RAM *permission point* name can
differ from an API name for other products; never derive names from memory).

**Read-only guarantee**: the granted set contains no mutating verb of any
kind, so the credential physically cannot change instances, disks,
snapshots, images or configurations. Anything not listed is denied by
default.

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
      "Sid": "ReadOnlyLocalDiskRiskEvidence",
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeInstances",
        "ecs:DescribeDisks",
        "ecs:DescribeSnapshots",
        "ecs:DescribeInstanceStatus"
      ],
      "Resource": "*"
    }
  ]
}
```

Notes:

- Every action is listed explicitly; product-level asterisk entries are
  prohibited for this skill (platform rule 2.2.7).
- `Resource: "*"` is the minimum possible scope: the four ECS Describe
  queries used here and the STS identity action are authorized at the
  account/region query level and do not support narrowing to specific
  disk or instance ARNs through this action set; read-only effect is
  guaranteed by the action list itself.
- No `Deny` statements are required: anything unlisted is implicitly denied
  (`ImplicitDeny`).

## Permission failure output format

When a call comes back with a permission failure, the literal reported is
`NoPermission` or `ImplicitDeny` (never any other denial literal). The
report must name the exact missing action from the table above and point
to this file's policy fragment, then continue with the remaining queries
per the skill's error rule (`[WARN] <Code>: <Message>` on stderr,
`STATUS: DEGRADED` at the end).

## Scope of what is visible

| Aspect | Scope |
|---|---|
| Account | Only the account (or assumed-role target) of the active CLI credential; cross-account resources are unverifiable by this skill |
| Region | Per run: exactly the `--region-id` passed (every query requires `RegionId`); instances in other regions need another run |
| Data read | Instance identity/state facts, disk category/size/zone/attachment/state, snapshot existence rows -- read metadata only |
| Data NOT obtainable | Anything inside the guest OS (drive letters, volume state, file system, serial as seen in OS), host-side maintenance notices, per-family performance numbers, billing amounts |
| Changes | None possible; only read actions granted; guest-side and console-side work is done by the customer, then re-verified here |

## How to grant

1. RAM console -> Policies -> add a custom policy from the JSON above
   (script mode).
2. Grant it to the RAM user or role the aliyun CLI uses.
3. The scripts resolve credentials exclusively through the CLI default
   credential chain; they never take credential arguments and never print
   credential material.
4. Least privilege: never grant administrator-level policies to this
   credential; prefer a role
   with a short session over long-lived keys.

raid-lvm-diagnosis
# RAM policies

This skill performs read-only evidence collection only. The actions below are the
complete set it can call; nothing else is reachable through it, and the entry
point refuses any action outside this set before making a call.

## Actions actually called

| Product | Action | Access | RAM permission | Required parameters | Purpose |
|---|---|---|---|---|---|
| ecs | `DescribeInstances` | read | `ecs:DescribeInstances` | `RegionId` | Instance location, running state and which instance a disk is attached to. |
| ecs | `DescribeDisks` | read | `ecs:DescribeDisks` | `RegionId` | Cloud-side disk capacity, system or data type, category, attachment device. Compared against the size the operating system reports. |
| ecs | `DescribeSnapshots` | read | `ecs:DescribeSnapshots` | `RegionId` | Whether a rollback point already exists before the customer is advised to change anything, and whether each snapshot came from a system disk or a data disk. |
| sts | `GetCallerIdentity` | read | `sts:GetCallerIdentity` | none | Resolves the account the evidence belongs to, so the report can state its own scope. |

There are deliberately **no write permissions** in this skill. It creates no
snapshot, changes no disk, changes no configuration, restarts nothing, and runs
no repair. Every remediation it produces is a step for a human to perform, after
which this skill re-verifies with the read-only actions above.

## Minimal policy

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeInstances",
        "ecs:DescribeDisks",
        "ecs:DescribeSnapshots"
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

The resource element is deliberately broad, because the read scope is narrowed at
call time by the `RegionId` parameter rather than by the policy. To narrow it
further, restrict the ECS statement to the disk and instance ARNs of the affected
region.

## In-guest reads are not a RAM permission

The read-only in-guest diagnostics described in
`references/raid-lvm-diagnosis__guest-readonly-commands.md` are not covered by this policy and are
not granted by it. They run through an interactive console or an operations
channel that a human supporter drives, under that person's own instance
authorization, with a separate explicit confirmation for each single command.
Nothing in this file authorizes a command execution.

## Authentication failure handling

When a call is refused, report the exact missing action from the table above plus
the smallest policy snippet that grants it, and quote the returned code using the
`NoPermission` or `ImplicitDeny` vocabulary. Do not ask the customer to paste a
key, token or secret, and do not accept one: the CLI resolves credentials from
its own configured credential chain, and no credential is ever read, written,
cached or printed by this skill.

shared-disk-guide
# RAM policies — ECS shared-disk (multi-attach) guide

## Permission model of this skill

This skill is **read-only**. It needs exactly four read-level permissions and nothing else. The scripts
refuse any action outside that set before invoking anything, so granting more would not change behaviour
— it would only widen the blast radius of a mistake.

| Product | Action | Read/write | Used by | Purpose |
|---|---|---|---|---|
| `ecs` | `DescribeInstances` | read | `../scripts/shared_disk_check.py` (`precheck`) | Resolve the instance's `InstanceType`, `ImageId`, `OSName`, zone and status — the first link of the multi-attach prerequisite chain. |
| `ecs` | `DescribeDisks` | read | `../scripts/shared_disk_check.py` (`precheck`, `disks`, `serial-map`) | Disk inventory with `Category`, `PerformanceLevel`, `MultiAttach`, `Serial`, `Device` and attach relations. |
| `ecs` | `DescribeSnapshots` | read | `../scripts/shared_disk_check.py` (`snapshots`) | Report the status of snapshots the customer already made, so they can decide whether a fresh one is needed before their own image work. |
| `sts` | `GetCallerIdentity` | read | `../scripts/sts_token.py` (and the built-in identity step of the entry script) | Resolve the account UID used as a traceability label on every report. |

`RegionId` is the required parameter of each `ecs` action above and is always supplied by the caller.

## Minimal policy statement

Actions are enumerated one by one. **No wildcard action is used or needed** — never replace this list
with a product-level wildcard, and never add a mutating action to make an error go away.

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeInstances",
        "ecs:DescribeDisks",
        "ecs:DescribeSnapshots"
      ],
      "Resource": "*"
    }
  ]
}
```

- `Action` is the permission dimension and is fully enumerated; a wildcard there is prohibited.
- `Resource` is the resource dimension. `"*"` is used because read-only `Describe*` listing calls must
  cover disks and instances that are being located in the first place. To tighten it, scope the statement
  to specific instance and disk ARNs in the region of interest, for example
  `acs:ecs:cn-hangzhou:<account-id>:instance/i-*` and `acs:ecs:cn-hangzhou:<account-id>:disk/d-*`.
- `sts:GetCallerIdentity` needs no statement: any identity in the account can call it to read its own
  caller information. It is listed here for completeness, not as a grant requirement.

## Deliberately not requested

This skill requests no permission whose name denotes a change to a resource — not for disk attach
relations, not for disk attributes, not for snapshots, not for images, not for instance type or state.
Where a diagnosis concludes that such a change is needed, the customer performs it themselves in the
console, following the official documents pointed to from
`symptom-triage-and-handoff.md`; the skill's own credential never does it.

## Handling a permission failure

When a step returns a `NoPermission` or `ImplicitDeny` result:

1. Report which single action was denied, quoting the failing step from the degradation log.
2. Show the corresponding one-line entry from the table above and the minimal statement, so the account
   administrator can grant exactly that action.
3. Re-run the same mode. Do not swap in a broader identity, do not broaden the grant to a product
   wildcard, and do not attempt the operation through any other channel.

Do not interpret a permission failure as a resource problem, and never report a denied read as
"the disk/instance does not exist" — the two have different remedies.

## Axis: disk-attach-os-visibility
# Permissions requested by this skill

The caller is authenticated through the Alibaba Cloud CLI's own credential chain. This
skill never asks for, reads, stores or prints an AccessKey pair or a security token.

Six actions are requested. This list is the same list the scripts are able to call, the
list in [../related_apis.yaml](../related_apis.yaml), and the whitelist enforced by
`ALLOWED_ACTIONS` in [../scripts/axes/disk_attach_os_visibility/_constants.py](../scripts/axes/disk_attach_os_visibility/_constants.py).

| Product | Action | Version | What it is used for |
| --- | --- | --- | --- |
| ecs | `ecs:DescribeInstances` | 2014-05-26 | Instance existence and power state; state decides whether console actions are greyed out. |
| ecs | `ecs:DescribeDisks` | 2014-05-26 | Attachment state of every disk in the region queried: which instance, which device name, size, billing shape. |
| ecs | `ecs:DescribeSnapshots` | 2014-05-26 | Whether a recovery point exists before any remediation is suggested. Presence check only. |
| ecs | `ecs:DescribeInvocations` | 2014-05-26 | Collects the output of one approved diagnostic command already delivered to the instance. |
| ecs | `ecs:run-command` | 2014-05-26 | Delivers one command at a time, and only from the approved list in [guest-command-policy.md](disk-attach-os-visibility__guest-command-policy.md), and only after the customer agreed to that specific command. |
| sts | `sts:GetCallerIdentity` | 2015-04-01 | Pre-flight that the configured credentials work. Returns identity only, no resource access. |

## Minimal policy

No entry in an `Action` list is a wildcard, and none may be replaced by one. Substitute the
region, account id and instance id in the `ecs:run-command` resource with the instance the
customer is asking about; that statement is the only one scoped to a single resource,
because it is the only action that reaches inside an instance. The describe statements and
the identity statement keep a plain resource because they are account-scoped queries: a disk
or instance id is an argument to the call, not something the policy can enumerate up front.
Narrow them further only if the organisation's own standards allow it.

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeInstances",
        "ecs:DescribeDisks",
        "ecs:DescribeSnapshots",
        "ecs:DescribeInvocations"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": "ecs:run-command",
      "Resource": "acs:ecs:cn-hangzhou:1234567890123456:instance/i-bp1exampleinstance"
    },
    {
      "Effect": "Allow",
      "Action": "sts:GetCallerIdentity",
      "Resource": "*"
    }
  ]
}
```

`ecs:run-command` is the only entry that can act inside the customer's instance. It is
constrained in three places at once: the code refuses any command not in the approved
list, the code refuses to deliver anything until the confirmation flag is present, and
the approved list itself contains no command that writes, partitions, formats, mounts,
unmounts, changes volume state or restarts anything. Organisations that want to remove
the capability entirely may drop that statement; the skill then reports the OS half of
the chain as unverified and hands the commands to the customer to run by hand.

## Not requested

This skill requests no permission for, and will not call, any action whose name starts
with Attach, Detach, Create, Delete, Release, Modify, Resize, Reset, ReInit, Replace,
Convert, Renew, Start, Stop or Reboot. Disk placement, disk creation and removal,
snapshot creation and removal, disk initialisation, system-disk replacement, billing
changes and instance power operations stay with the human in the console. See
[handoff-boundaries.md](disk-attach-os-visibility__handoff-boundaries.md).

## When the platform refuses a call

The service answers a refused call with `NoPermission` or `ImplicitDeny`. Report which
action was refused, paste the statement above for that action, and stop: do not retry the
call with different parameters, and do not ask the customer for credentials of any kind.
`DescribeInvocations` returning nothing while `RunCommand` succeeded means the Cloud
Assistant agent on the instance is missing or out of date, which is an agent problem
rather than a RAM problem.
