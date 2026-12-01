# RAM permissions for alibabacloud-ecs-os-config-and-lifecycle (union of 4 axes, per-axis sections
# are verbatim copies of member specs that each passed the static gate)
os-eol-guide
# RAM permissions required by this skill

This skill performs OS-version and lifecycle assessment on Alibaba Cloud ECS
instances. It needs seven action permissions and nothing else: six that only
read evidence, and one that dispatches a single query reading inside the
instance after explicit confirmation.

The same seven names are the action whitelist enforced in code
(`scripts/axes/os_eol_guide/_constants.py` -> `API_WHITELIST`, checked before any process is
spawned) and are declared in `related_apis.yaml`. Every action is named in
full; no abbreviated or suffix-matching entry appears in this file, and no
resource-write permission is requested.

## Required actions

| Action | Product | Class | Used by | Why it is needed |
|---|---|---|---|---|
| `sts:GetCallerIdentity` | Sts | reads identity only | `scripts/axes/os_eol_guide/sts_token.py`, `_cli.resolve_account_id` | Confirms which account the configured credential belongs to, so a report can state which account was assessed. Returns no secret material. |
| `ecs:DescribeInstances` | ECS | reads evidence | `scripts/axes/os_eol_guide/os_eol_guide.py` (`assess`, `inventory`) | Reads the recorded image and OS label, region, zone, instance type and state: the starting fact for every lifecycle judgement and the batch inventory. |
| `ecs:DescribeInstanceStatus` | ECS | reads evidence | `scripts/axes/os_eol_guide/os_eol_guide.py` (`assess`) | Checks whether the instance state satisfies the preconditions of any OS change; a stuck state is handed to the instance-state diagnosis path instead. |
| `ecs:DescribeAvailableResource` | ECS | reads evidence | `scripts/axes/os_eol_guide/os_eol_guide.py` (`availability`) | Reports resource availability in the region. It does **not** confirm that a given image or OS version is selectable; the console image list stays authoritative and the script says so in its output. |
| `ecs:DescribeCloudAssistantStatus` | ECS | reads evidence | `scripts/axes/os_eol_guide/os_eol_guide.py` (`assess --with-assistant-status`, `guest-reading`) | Checks that the in-guest agent can receive a command at all, before any dispatch is offered. |
| `ecs:DescribeInvocations` | ECS | reads evidence | `scripts/axes/os_eol_guide/os_eol_guide.py` (`invocations`, and polling a dispatched reading) | Reviews what Cloud Assistant already ran and whether it truly succeeded, and returns the output of a confirmed reading. |
| `ecs:run-command` (CLI plugin mode; API `RunCommand`) | ECS | **dispatches one confirmed query reading** | `scripts/axes/os_eol_guide/os_eol_guide.py` (`guest-reading`) | Some facts exist only inside the guest (the running distribution release, the kernel line, installed 32-bit packages, installed updates). This permission is used **only** to run one command taken verbatim from the published list in `references/os-eol-guide__os-version-facts.md`, one command per call, after the operator confirms that exact command. |

## Minimal policy

Attach this to a dedicated RAM role or RAM user used for assessment. `Action`
lists seven full names, with no suffix matching. The gated dispatch is named
in the CLI plugin-mode spelling (`ecs:run-command`); the underlying API
operation is `RunCommand` (ECS `2014-05-26`), as declared in
`related_apis.yaml`.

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
        "ecs:DescribeCloudAssistantStatus",
        "ecs:DescribeInvocations",
        "ecs:run-command"
      ],
      "Resource": "*"
    }
  ]
}
```

`Resource` is broad so the same policy works across regions. To narrow it,
scope the ECS statements to the instance and snapshot resources under
assessment, for example
`acs:ecs:<region-id>:<account-id>:instance/<instance-id>`, and split `sts`
into its own statement. Narrowing `Action` is not an option: removing any of
the seven names removes a capability the skill reports on.

## What this skill never asks for

No permission for any change to an instance, image, disk, snapshot, security
group or operating system is requested or used. In particular the guidance
about replacing or migrating an operating system is delivered as console
steps for the customer to perform, because that class of action releases or
rewrites a system disk and is never automated here.

## Execution gate for the confirmed dispatch

`ecs:run-command` is reachable only through `guest-reading`, and the gate is
enforced in code, not by convention:

1. The caller selects one published reading by id; an unknown id is refused
   (`scripts/axes/os_eol_guide/_cli.py` -> `require_confirmation`, `scripts/axes/os_eol_guide/os_eol_guide.py` ->
   `refuse_outside_whitelist`).
2. The caller must pass `--confirm` with the command text repeated verbatim.
   A missing or different value is refused before any call is assembled, so a
   confirmation can never silently cover a second command.
3. The command content itself is a compile-time constant in
   `scripts/axes/os_eol_guide/_constants.py` (`GUEST_READINGS`): no caller-supplied string can
   become command text, and a defence-in-depth guard rejects any published
   entry that ever carried a state-changing token.
4. Each dispatch is one command, attempted once, never retried, bounded by
   its own timeout.

The confirmation covers exactly one command, for one run. Telling the
operator which reading will run, what it can affect, and that it changes
nothing, is part of the required output before the call.

## Verifying the permissions

```bash
python3 scripts/axes/os_eol_guide/sts_token.py --json
python3 scripts/axes/os_eol_guide/os_eol_guide.py inventory --region-id <region-id> --json
python3 scripts/axes/os_eol_guide/os_eol_guide.py invocations --region-id <region-id> \
  --instance-id <instance-id> --json
```

Expected: each run prints a `STATUS:` line. `STATUS: OK` means the permission
used by that command is in place.

## Handling a missing permission

The scripts surface the service's own words, with secret material masked. Two
literal outcomes matter:

* `NoPermission` - the identity is not allowed that action.
* `ImplicitDeny` - no policy grants it, so the request is denied by default.

Recovery, in order:

1. Read the failing action named in the report's `Cloud call failed` section
   and the `NEXT_ACTION` line.
2. Attach only that action from the table above to the RAM role or user used
   by the CLI, then re-run the same command.
3. Re-check which account was assessed with `python3 scripts/axes/os_eol_guide/sts_token.py`
   and confirm the instances live in that account and in the region passed to
   the command.
4. If the report says `the aliyun CLI was not found on PATH`, install the CLI
   and run `aliyun configure`. Never put credential values into a command,
   a script or a file in this repository: the CLI resolves its own default
   credential chain, and this skill has no credential parameter.

A permission failure never becomes a reason to widen the policy or to reach
an API by hand: this skill calls only the seven actions above, and everything
else is guidance for the customer to follow in the console.

windows-activation-component
# RAM policies for this skill

This skill is **read-only**. It calls three non-mutating query actions and
nothing else. The whitelist is enforced in code
([../scripts/_constants.py](../scripts/_constants.py) plus the guard in
[../scripts/_cli.py](../scripts/_cli.py)), so an identity that is granted
exactly the statements below can run every mode of the skill, and an identity
granted more than this gains nothing through the skill.

No action wildcard is used anywhere in this file: every entry names one
concrete action.

## Actions actually called

| Product | Action | RAM action string | Why the skill needs it |
| --- | --- | --- | --- |
| ecs | `DescribeInstances` | `ecs:DescribeInstances` | Instance facts for the target: OS family and name, image id, instance type, zone, network type, charge type, creation time, public IP or EIP. Also resolves a customer-supplied public IP to an instance id. |
| ecs | `DescribeInstanceStatus` | `ecs:DescribeInstanceStatus` | Authoritative run state, so the report can say whether the in-guest checks are even runnable right now. |
| sts | `GetCallerIdentity` | `sts:GetCallerIdentity` | Account context self-check and the account-uid provenance label printed in the report header. |

Versions in use: `ecs` API version `2014-05-26`, `sts` API version
`2015-04-01`. Both are declared in
[../related_apis.yaml](../related_apis.yaml).

## Minimum policy

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeInstances",
        "ecs:DescribeInstanceStatus"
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

`Resource` is left unscoped because these are account-wide query actions that
return only the metadata of resources the calling identity can already see.
If your organization requires scoped resources, narrow it to
`acs:ecs:<region-id>:<account-id>:instance/<instance-id>` for the two `ecs`
statements; the skill behaviour does not change.

## Actions this skill never asks for

Granting any of the following buys nothing here, because there is no code
path that reaches them. Do not add them to a policy on the assumption that
this skill needs them:

- Cloud Assistant command dispatch into the instance. Guest-only evidence is
  collected by the customer running the printed display-only checks and
  pasting the raw output back.
- Snapshot, disk, image and key-pair lifecycle actions. The pre-fix backup is
  always given as an ECS console step for a human.
- Instance reboot, start, stop, release and renewal actions.
- Security-group, network, attribute and tag changes.
- Refund, unsubscription and every other billing action.

If a future revision adds an in-guest execution channel, it must ship an
updated version of this file naming the new action explicitly, together with
the confirmation flow that gates it. Silent widening is not acceptable.

## Naming trap: API name is not always the RAM action name

For the three actions above the RAM action string is the API name with the
product prefix, so `DescribeInstances` maps to `ecs:DescribeInstances`. That
is **not** a universal rule across Alibaba Cloud products - some services
expose a RAM action whose name differs from the OpenAPI action name. Never
derive a RAM action string from an API name by pattern; confirm it in the
product's RAM authorization reference before writing a policy, and confirm
every action with `aliyun <product> <Action> --help` before adding it to the
whitelist. An action that this skill has not verified stays out of both the
whitelist and this file.

## When a call is not authorized

Report the failure with the literal code the platform returns -
`NoPermission` or `ImplicitDeny` - name the missing action from the table
above, quote the matching statement from the minimum policy, and stop. Do not
retry through another endpoint, another profile or a hand-built request, and
never ask the customer for credential values: the scripts read credentials
only from the CLI default credential chain.

os-replace-risk-check
# RAM policies -- alibabacloud-ecs-os-replace-risk-check

This skill is **strictly read-only**: every call below is a non-mutating query,
and there is no confirmation flag that unlocks a write. The policies below are
the *minimal* set for what `scripts/` actually calls, stated action by action
with no wildcard entry. Grant exactly these actions.

## Actions in use

| Product | RAM action | Read / Write | Where used | Why |
|---|---|---|---|---|
| ecs | `ecs:DescribeInstances` | read-only query | `os_replace_risk_check.py` | locate the instance, its real region, status, instance type / memory, public IP and bound security groups |
| ecs | `ecs:DescribeImages` | read-only query | `os_replace_risk_check.py` | target-image visibility / status for this instance's region and spec; shared / custom / marketplace images |
| ecs | `ecs:DescribeInstanceStatus` | read-only query | `os_replace_risk_check.py` | authoritative pre/post status (corrects the cached "cannot be operated" view) |
| ecs | `ecs:DescribeAvailableResource` | read-only query | `os_replace_risk_check.py` | resource feasibility signal for the region and spec (supports, never alone asserts, a conclusion) |
| ecs | `ecs:DescribeDisks` | read-only query | `os_replace_risk_check.py` | identify the system disk and its size for the snapshot-first check |
| ecs | `ecs:DescribeSnapshots` | read-only query | `os_replace_risk_check.py` | read the existing system-disk snapshots and judge how recent the newest one is |
| sts | `sts:GetCallerIdentity` | read-only query | `sts_token.py`, `_cli.py` | confirm which account the credential belongs to (masked UID traceability label) |

> Nothing else is granted. The destructive replacement (`ReplaceSystemDisk`),
> instance stop / start / reboot, snapshot creation and deletion, any delete /
> format / wipe, and any Cloud Assistant guest command dispatch or result
> retrieval are **never** granted or called: the customer performs them in the
> ECS console or the OpenAPI portal, and this skill only produces the
> checklist, the parameter values, the manual steps and the risk disclosures.

## Minimal policy document

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeInstances",
        "ecs:DescribeImages",
        "ecs:DescribeInstanceStatus",
        "ecs:DescribeAvailableResource",
        "ecs:DescribeDisks",
        "ecs:DescribeSnapshots",
        "sts:GetCallerIdentity"
      ],
      "Resource": ["*"]
    }
  ]
}
```

## Authentication failure handling

If a call is denied, report **which** action is missing and point at this
file. Use only the canonical literals `NoPermission` / `ImplicitDeny` in
customer-facing text; never surface a raw upstream denial token. The shared
CLI layer (`scripts/axes/os_replace_risk_check/_cli.py`) already normalizes permission failures to
`NoPermission`. Credentials are resolved solely by the `aliyun` CLI default
credential chain -- this skill never reads, writes, prints or asks for an
AccessKey ID, AccessKey Secret or STS token value.

os-basic-config-check
# RAM policies for alibabacloud-ecs-os-basic-config-check

Every action below is one this skill's code actually calls, in `scripts/axes/os_basic_config_check/_cli.py`,
`scripts/axes/os_basic_config_check/sts_token.py` and `scripts/axes/os_basic_config_check/ecs_os_basic_config_check.py`. There is no action in the
code that is not listed here, and no action listed here that the code does not call.

## Granted actions

| Product | Action | API version | Class | Why this skill needs it |
|---|---|---|---|---|
| ecs | `DescribeInstances` | 2014-05-26 | query | Region, zone, lifecycle state, reported operating system, image id and the security group ids the instance is attached to. The attached group list is the decisive fact when a customer insists a rule was added. |
| ecs | `DescribeInstanceStatus` | 2014-05-26 | query | Confirms the instance answers before an in-guest command is attempted. |
| ecs | `DescribeAvailableResource` | 2014-05-26 | query | Confirms the region itself answers for this account, which settles claims about a location and helps separate consulting questions from configuration faults. |
| ecs | `RunCommand` | 2014-05-26 | gated execution | Delivers exactly one whitelisted configuration reading to the guest. It creates an invocation record on the instance, so it is treated as a write-class call and sits behind the confirmation gate. |
| ecs | `DescribeInvocations` | 2014-05-26 | query | Fetches the output of the invocation created above. |
| sts | `GetCallerIdentity` | 2015-04-01 | query | Names the account the readings came from, so a comparison can never silently cross accounts. |

## Minimum policy

Grant exactly these actions. Scope `Resource` to the instances under review; do not broaden an
`Action` entry to a product-level prefix, and do not add an action that is not in the table above.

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
        "acs:ecs:<region-id>:<account-id>:instance/<instance-id>"
      ]
    },
    {
      "Effect": "Allow",
      "Action": [
        "ecs:run-command"
      ],
      "Resource": [
        "acs:ecs:<region-id>:<account-id>:instance/<instance-id>",
        "acs:ecs:<region-id>:<account-id>:command/<command-id>"
      ]
    },
    {
      "Effect": "Allow",
      "Action": [
        "sts:GetCallerIdentity"
      ],
      "Resource": [
        "acs:ram::<account-id>:user/<ram-user-name>"
      ]
    }
  ]
}
```

Replace the angle-bracket placeholders with real values before the policy is attached.
`sts:GetCallerIdentity` is account-level and needs no resource condition to work.

## Naming trap worth knowing

A RAM action point does not always equal the API operation name. CloudMonitor is the standard
example: the operation is `DescribeMetricLast` while the permission point is `cms:QueryMetricLast`.
Never derive a permission point from an operation name by inspection. This skill avoids the whole
problem by not calling CloudMonitor at all, and by listing one exact action per row above.

## Deliberately not granted

These are outside the contract of this skill; a request for any of them is answered with the manual
procedure and the console entry point, never with a call:

- Security group rule changes (`AuthorizeSecurityGroup`, `AuthorizeSecurityGroupEgress`,
  `RevokeSecurityGroup`, `RevokeSecurityGroupEgress`, and the security group modification
  operations of the same family). The skill does not even inspect rule contents in this version, so
  a missing permission here is expected, not a bug.
- Snapshot and image operations (`CreateSnapshot`, `DeleteSnapshot`, snapshot policies, image
  sharing or import). A snapshot before a customer-run change is the customer's own decision and
  action.
- Instance lifecycle (`StartInstance`, `StopInstance`, `RebootInstance`,
  `RedeployInstance`, `ReplaceSystemDisk`).
- Cloud Assistant management beyond the two calls above (`InvokeCommand`, `CreateCommand`,
  `DeleteCommand`, `SendFile`) and any file delivery to the guest.
- Any Virtual Private Cloud, Server Load Balancer, Web Application Firewall or certificate action.

## When a call is rejected

Report the failing action by name and stop. The literals this skill recognises and prints are
`NoPermission` and `ImplicitDeny`; it also surfaces `InvalidAccessKeyId.NotFound` and
`SignatureDoesNotMatch` if the command line returns them. Attach the relevant block of the policy
above to the identity in use. Do not ask anyone to paste a key or a token: the skill reads the
ambient profile configuration of the local command line tool and nothing else.

A rejection inside the guest is a different thing. `RunCommand` can succeed while the command fails
because the execution user may not read a repository file or query the firewall. The report shows
that as a missing reading with the reason, and asks for a permitted user; it never substitutes a
different, more powerful command.

## Axis: preemptible-instance-guide
# RAM policies — alibabacloud-ecs-os-config-and-lifecycle (preemptible-instance-guide)

This skill is **read-only**. The actions below are the complete set it can reach;
there is no wildcard and no mutating action. The agent must not ask for, and the
policy must not grant, anything beyond this list.

## Actions actually invoked

| Product | RAM action | Called by | Why this skill needs it |
|---|---|---|---|
| ecs | `ecs:DescribeInstances` | `scripts/axes/preemptible_instance_guide/spot_instance_check.py` | Instance existence, status, zone, charging type and spot bidding mode; the recycling lock reason when present |
| ecs | `ecs:DescribeInstanceStatus` | `scripts/axes/preemptible_instance_guide/spot_instance_check.py` | Batch status cross-check for a list of instance ids |
| ecs | `ecs:DescribeAvailableResource` | `scripts/axes/preemptible_instance_guide/spot_instance_check.py` | Whether a region / zone / instance type is sellable, including spot |
| sts | `sts:GetCallerIdentity` | `scripts/axes/preemptible_instance_guide/sts_token.py`, `scripts/axes/preemptible_instance_guide/_cli.py` | Label which account the read-only queries can see; no input parameters needed |

No other action is permitted. If the customer's question seems to need anything else
(a bill amount, a snapshot, a notification delivery record, a released instance's
history), the answer is a limitation plus a handoff, not a broader policy.

## Minimal policy snippet

Attach only if the diagnosis is scoped to specific instances, restrict
`Resource` accordingly; `DescribeAvailableResource` and the two describe-actions are
read-only and cost nothing to grant at region scope.

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeInstances",
        "ecs:DescribeInstanceStatus",
        "ecs:DescribeAvailableResource"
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

`Resource: "*"` here means "every ECS instance of this account" for **read** only; it
is not a wildcard action. Wildcard action entries, and any `Action` list containing a
mutating action, are out of scope for this skill and must not be used to make a question
go away.

## Notes on each action

- **`ecs:DescribeInstances`** — the region comes from `RegionId`, which the customer
  supplies; the script never defaults it. `InstanceIds` is sent as a JSON array string.
  Fields read: `Status`, `ZoneId`, `RegionId`, `InstanceChargeType`, `SpotStrategy`,
  `OperationLocks`, `InstanceName`.
- **`ecs:DescribeInstanceStatus`** — ids are sent as `InstanceId.1`, `InstanceId.2`, ...
  up to the cap in `scripts/axes/preemptible_instance_guide/_constants.py`.
- **`ecs:DescribeAvailableResource`** — parameters used: `RegionId`,
  `DestinationResource`, `InstanceChargeType` (auto-filled with `PostPaid`, declared in
  the report), optionally `InstanceType`, `ZoneId`, `SpotStrategy`. The response nesting
  is walked generically rather than assumed, so only returned values are reported.
  Bundled-contract caveat: the evidence bundle confirmed this action exists and listed
  its parameters, but left its RAM action entry blank in the injected policy table. The
  action name above is the standard form; confirm it in the RAM console before treating a
  denial here as a customer misconfiguration — the script reports such a denial verbatim
  and degrades instead of retrying elsewhere.
- **`sts:GetCallerIdentity`** — central endpoint, no region scoping, returns
  `AccountId`, `Arn`, `IdentityType`. Used only as a local traceability label.

## When a query is denied

The scripts surface the provider's own code, unmodified. Two literals are the ones this
skill documents:

- `NoPermission` — the action is not granted to the identity in use.
- `ImplicitDeny` — nothing grants the action, so the request is implicitly denied.

Expected customer-visible handling, in this order:

1. Name the exact action that was denied and the region that was queried.
2. Show the minimal snippet above and state that only the listed action needs adding.
3. Mark the run `STATUS: DEGRADED` (or `FAIL` if nothing could be read) and still give
   the rule-based answer plus the self-check paths, which need no credential at all.
4. Never substitute a broader policy, never fall back to a different action, and never
   retry with assumed credentials.

## Credential handling

Credentials are resolved exclusively by the Alibaba Cloud CLI default credential chain
(profile or platform-injected). There is no parameter, environment read, cache file or
log path in this skill that takes, stores or prints key material, and error text from
the CLI passes through the masking step in `scripts/axes/preemptible_instance_guide/_cli.py` before it can reach any
report field.
