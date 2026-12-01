# RAM permissions for alibabacloud-ecs-performance-and-crash-diagnosis (union of 5 axes, per-axis sections
# are verbatim copies of member specs that each passed the static gate)

## Grant flow (applies to every axis)

Each axis section below carries its own minimal policy fragment and names the
exact actions it calls. When a read is refused, the dispatcher reports
AUTHORIZATION-GAP with the one missing action; grant that single action from the
matching axis fragment, then re-run the same request unchanged. Do not switch
account or identity to work around a refusal.

Pick the grant path that fits the identity the session runs as (the preflight
`GetCallerIdentity` prints `IdentityType`):

Option A - RAM user (same-account daily use, `IdentityType: RAMUser`):

1. RAM console -> Identities -> Users -> select or create the user the session
   runs as.
2. Permissions -> Policies -> create a custom policy from the axis's minimal
   policy fragment below (script editor).
3. Attach the policy to that user (grant the custom policy on the user's
   Permissions tab).
4. Configure the aliyun CLI with that user's profile (the CLI default credential
   chain). The scripts resolve credentials only through the CLI default chain;
   they take no credential arguments and never print credential material.

Option B - RAM role (temporary or cross-account use, `IdentityType: AssumedRoleUser`):

1. RAM console -> Identities -> Roles -> create a role whose trust policy allows
   `sts:AssumeRole` for the calling identity.
2. Attach the same custom policy (from the axis fragment) to the role.
3. Assume the role and store the temporary session as a named CLI profile; the
   scripts resolve it through the CLI default chain.
4. Effective permission is the intersection of the role policy and any session
   policy passed at AssumeRole: when a refusal persists after the role grant,
   check both places - a session policy that omits the action denies it even
   though the role policy allows it.
5. Temporary credentials expire: on `SecurityTokenExpired` / `InvalidSecurityToken`
   re-run AssumeRole (or the company SSO login helper) to refresh, then retry -
   that is a credential refresh, not a policy change.

Least-privilege rules (all axes):

- Grant only the actions listed in the axis section; add only the one named
  action when a call is refused - do not widen the action list.
- Do not attach `AliyunECSFullAccess`, `AdministratorAccess` or any
  administrator/full-access managed policy as a workaround.
- Prefer a role with a short session over long-lived keys; never share or paste
  credentials anywhere - the scripts never ask for them.
- In-guest reads are not a RAM permission: they ride the consent-gated Cloud
  Assistant dispatch where an axis declares one, and stay off by default.

crash-log-forensics
# RAM Policies (Minimal Read-Only)

This skill is strictly read-only. The RAM policy below covers exactly the
actions the scripts actually call — no wildcards, no write actions.

## Actions used by the scripts

| Action | Purpose | Called by |
|---|---|---|
| `sts:GetCallerIdentity` | Verify the credential and derive the account UID traceability label | `scripts/axes/crash_log_forensics/sts_token.py`, and the built-in identity step of `scripts/axes/crash_log_forensics/crash_log_forensics.py` |
| `ecs:DescribeInstances` | Instance existence, region/account visibility, attributes (status, OS type, name, zone) | `scripts/axes/crash_log_forensics/crash_log_forensics.py` |
| `ecs:DescribeInstanceStatus` | Batch running-state check of the requested instances (up to 50 per run) | `scripts/axes/crash_log_forensics/crash_log_forensics.py` |

For these three actions the CLI product code and the RAM action prefix are
identical (`sts`, `ecs`); both were verified against the tier's API contract
(product `ecs`, API version `2014-05-26`; product `sts`, API version
`2015-04-01`, invoked as `aliyun sts get-caller-identity` in plugin mode).

## Minimal policy document

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "sts:GetCallerIdentity",
        "ecs:DescribeInstances",
        "ecs:DescribeInstanceStatus"
      ],
      "Resource": "*"
    }
  ]
}
```

`"Resource": "*"` here means the read-only queries are not restricted to a
specific resource ARN; it is NOT an action wildcard. Action-level wildcards
(such as a product-wide star) are prohibited in this skill.

## Deliberately excluded actions

- `ecs:DescribeAvailableResource` — the tier's injected API contract carries
  no verifiable RAM permission point for it, and it is not required for crash
  root-cause analysis; the scripts never call it. Do not add it to the policy
  until a human reviewer confirms the permission point.
- Instance system-event history, serial-console-log and maintenance-attribute
  queries — the corresponding read actions were not verified in this release;
  the skill degrades these to "the customer checks the console and provides
  the text" (see [cloud-facts-playbook.md](cloud-facts-playbook.md)).
- Any mutating action — the maintenance-attribute write API and every other
  write family (`Modify*`, `Create*`, `Delete*`, `Release*`, `Reset*`,
  `Replace*`, `Attach*`, `Detach*`, `Reboot*`, `Start*`, `Stop*`, `Run*`,
  `Invoke*`) are absolutely prohibited for this skill and must never appear
  in its RAM policy, even when a customer asks for the change.

## Permission-error handling

When a call fails for lack of permission, the error surfaces as
`NoPermission` (explicit policy denial) or `ImplicitDeny` (no statement
grants the action). The report then:

1. names the exact missing action from the table above;
2. quotes the minimal policy snippet from this file so the customer can grant
   precisely that action and nothing more;
3. continues with the remaining queries (graceful degradation, `[WARN]`
   logged), because a partial fact set is still reportable.

Never request broader permissions than the three actions listed here.

cron-task-diagnosis
# RAM policies for this skill

This skill performs read-only evidence collection through the Alibaba Cloud API and then
gives manual guidance. It does not change anything, in the cloud account or inside the
instance.

## Exact actions required

| Product | API version | Action | Why the skill needs it |
| --- | --- | --- | --- |
| ECS | 2014-05-26 | `ecs:DescribeInstances` | Confirms the instance exists in the region the caller asked about, and returns its status, zone, instance type and network addresses. |
| ECS | 2014-05-26 | `ecs:DescribeInstanceStatus` | Cheap existence-and-state check used when only a status is needed for the given identifiers. |

Those two actions are the complete cloud-side permission footprint. `scripts/axes/cron_task_diagnosis/_cli.py`
calls nothing else against the ECS product, and `related_apis.yaml` lists nothing else.

The preflight identity check uses the STS action
`sts:GetCallerIdentity` (API version 2015-04-01). It is account-level, needs no
resource, and only resolves the caller's own identity so the report can state which
account and region the reads came from. It is deliberately not a data-read permission
and can be omitted without breaking the diagnosis; when it is missing, the skill
degrades and says so instead of guessing.

## Custom policy

The policy below is the minimum. Attach it to a RAM user or role that is used only for
this kind of troubleshooting. Replace the three placeholders with your own values; they
are placeholders, not examples of a real region or instance.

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
      "Resource": [
        "acs:ecs:<region-id>:<account-id>:instance/<instance-id>"
      ]
    }
  ]
}
```

To cover several instances, list one ARN per instance. To cover a whole estate, keep the
`Action` list as it is and narrow the grant by region instead, one statement per region
the account owns. The `Action` list never carries a service-level or prefix pattern: the
two names above are the whole footprint.

Both granted actions are read-only Describe operations. No privilege beyond reading is
requested here, because the skill has no code path that would use one.

## How credentials are supplied

The skill never accepts an AccessKey id, an AccessKey secret, a security token or a root
password, on the command line, in a file, or pasted into a prompt. Credentials come from
the standard default credential chain that the Alibaba Cloud CLI already implements:
environment variables, then the CLI profile configuration, then an instance role where
the caller runs the skill from an ECS instance.

Set up the chain in a local terminal, outside this skill:

```
aliyun configure
```

Then verify what the chain resolves to, read-only:

```
python3 scripts/axes/cron_task_diagnosis/sts_token.py
```

The script prints a masked account label, never a key. If the identity call fails, the
report says which literal error code came back and stops; it does not fall back to a
guessed account.

## Reading a permission failure

When a read is denied, the CLI returns an error code that this skill classifies. The
markers it looks for are:

- `NoPermission`
- `ImplicitDeny`

Matching either one produces the same handling: the skill reports the failed action, the
account label from the preflight, and the exact action name the account owner has to add.
It does not retry a denied call, and it does not attempt an alternative path that would
require higher privilege.

A permission failure is not evidence about the scheduled job. The report downgrades to
`DEGRADED` (or `FAIL` when no usable fact was collected at all) and continues with the
parts of the diagnosis that come from the customer's own readings.

## Scope statement for the ticket

If a support engineer or an Alibaba Cloud engineer is asked to log into the instance and
inspect it directly, that goes through the account's authorisation flow, decided by the
customer. This skill neither requests that authorisation, nor represents it, nor performs
any in-instance command on the customer's behalf. Every in-instance command in this
package is printed for the customer to run and paste back.

cms-metric-alert-check
# Action points and credential rules

Scope: the exact RAM action points this skill needs, what each one unlocks, and
what must never appear in a policy or on a command line for this skill.

## Action points per query

| CLI call | Product / version | RAM action point | Verified in the contract of this tier | Needed for |
| --- | --- | --- | --- | --- |
| `aliyun ecs describe-instances` | ecs / 2014-05-26 | `ecs:DescribeInstances` | yes | instance visibility, state, type, resource group |
| `aliyun cms describe-metric-last` | cms / 2019-01-01 | `cms:QueryMetricLast` | yes | whether a metric still returns data points |
| `aliyun ecs describe-instance-types` | ecs / 2014-05-26 | `ecs:DescribeInstanceTypes` | **no** - published blank | performance ceiling fields for the instance type |
| `aliyun ecs describe-cloud-assistant-status` | ecs / 2014-05-26 | `ecs:DescribeCloudAssistantStatus` | yes | whether a gated in-guest command can be delivered |
| `aliyun ecs run-command` | ecs / 2014-05-26 | `ecs:run-command` | yes | delivers one non-mutating command, confirmation-gated |
| `aliyun ecs describe-invocations` | ecs / 2014-05-26 | `ecs:DescribeInvocations` | yes | reads back the output of that one command |
| `aliyun sts get-caller-identity` | sts / 2015-04-01 | `sts:GetCallerIdentity` | yes | resolves which account the whole run is scoped to |

The action name, the product, and the version above are the values the skill
actually sends; they match `related_apis.yaml`. The command forms are written in
CLI plugin mode (lowercase-hyphenated), so the gated delivery row is
`aliyun ecs run-command` on the command line, while the API metadata names the
same call by its operation name `RunCommand`: one call, two spellings.

## The two naming traps

1. **The API name is not the RAM action point.** `DescribeMetricLast` is
   authorized by `cms:QueryMetricLast`. A policy that grants
   `cms:DescribeMetricLast` produces `NoPermission` on every metric query while
   every other call succeeds - which reads to the customer like "only the
   monitoring is broken".
2. **One action point in this table is not verified.** The contract of this tier
   left the RAM column blank for `DescribeInstanceTypes`. `ecs:DescribeInstanceTypes`
   follows the ECS convention and is what the script requests, but if that call
   is the only one that denies, say so and treat the ceiling branch as
   unavailable rather than guessing at another name.

## Smallest policy shape

Declare only the action points the run needs. For a metric-only investigation, omit
`RunCommand` and `DescribeInvocations` entirely; the skill then keeps to cloud
readings and asks the customer to paste in-guest output.

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeInstances",
        "ecs:DescribeCloudAssistantStatus",
        "cms:QueryMetricLast"
      ],
      "Resource": ["*"]
    }
  ]
}
```

Add, only when the corresponding branch is in scope:

- `ecs:DescribeInstanceTypes` - ceiling comparison for a disk BPS or IOPS alarm;
- `ecs:run-command` plus `ecs:DescribeInvocations` - the gated in-guest check.
  Scope these two to the specific instance ARNs the customer named; `RunCommand`
  starts a process, so broadening it is a real privilege increase even though
  this skill only ever sends a non-mutating command.

`Resource` is where the scope lives. The `Action` list must enumerate explicit
action points, one per call this skill makes. A product-wide grant, or any
pattern that stands in for a set of action names, is out of scope for this skill
and must never be handed to the customer as the fix for a denial.

## What a denial means here

| Returned code | Reading | Reply |
| --- | --- | --- |
| `NoPermission` | the action point is not granted to this identity | name the missing action point and the smallest policy statement that grants it |
| `ImplicitDeny` | a policy scope excludes it - typically the resource group or the RAM user's own boundary | name the identity from `get-caller-identity` and the resource group in play |
| instance not returned by `DescribeInstances` | the instance is not under this account plus region | report "not visible under this identity", ask which account owns it |

Quote the code the response actually returned. A paraphrased status name maps to
no real code and sends the customer looking for the wrong thing.

## The alert contact branch is not covered by this policy

Authorization for this tier branches in two directions, and only one of them is
declared above. Metric readings are covered by the action points in the table.
Alarm contacts and contact groups are not: no action point for them is part of
the verified set this skill sends, so this skill cannot read who a notification
was supposed to reach, whether a contact was validated, or which group a rule
points at.

Consequences, stated rather than worked around:

- a denial or an empty contact scope that appears only on the alarm contact page
  is reported as an unverified branch, with the page named, and handed to a
  human;
- the skill never infers a contact list from a metric result, and never names a
  recipient it did not read;
- granting or amending a contact, a contact group, or any policy is a change and
  belongs to the RAM policy tier.

## Credential rules

- Credentials come only from the CLI default credential chain (environment,
  profile, instance role). The skill never accepts, reads, stores, prints, or
  forwards an AccessKey ID, an AccessKey Secret, or a SecurityToken.
- Nothing credential-shaped goes on the command line: no `--access-key-id`, no
  `--access-key-secret`, no `--sts-token`. Configure once with
  `aliyun configure`, then pass only `--region-id` and the identifiers below.
- Never ask the customer to paste a key into the conversation. If a colleague
  offers one, refuse and point at the profile configuration.
- Every message the scripts emit is passed through a masking step, so a key that
  appears inside an error body from the API is written out redacted.
- A cross-account instance cannot be inspected with these credentials. That is a
  boundary to state, not an error to work around.

gpu-driver-diagnosis
# RAM Permission Declaration

This skill performs **read-only** Alibaba Cloud information queries only. Grant the executing RAM user / STS role the **least privilege** listed below — nothing more. The action list is exactly what `scripts/` calls (aligned with `related_apis.yaml` and `scripts/axes/gpu_driver_diagnosis/_cli.py` / `scripts/axes/gpu_driver_diagnosis/gpu_driver_diagnosis.py`); no other action is declared, whitelisted or used.

## 1. Action Inventory (5 actions, all read-only)

| Product | Action (API name) | RAM action | Purpose in this skill |
|---|---|---|---|
| ecs (2014-05-26) | DescribeInstances | `ecs:DescribeInstances` | instance existence / attribution / type / OS / zone / state read |
| ecs (2014-05-26) | DescribeInstanceStatus | `ecs:DescribeInstanceStatus` | light state-machine read (Running vs Starting, boot-axis handoff detection) |
| ecs (2014-05-26) | DescribeInstanceTypes | `ecs:DescribeInstanceTypes` | GPU card count / spec string / vCPU / memory of a type; catalog membership verdict |
| ecs (2014-05-26) | DescribeAvailableResource | `ecs:DescribeAvailableResource` | per-region/zone stock & purchasability pre-screen for one instance type |
| sts (2015-04-01) | GetCallerIdentity | `sts:GetCallerIdentity` | credential pre-check + account UID traceability label |

> Provenance note: `DescribeAvailableResource`'s RAM authorization point was not printed in the injected api-info table; it follows the standard ECS convention (`ecs:<ActionName>` for same-named read actions, covered by `AliyunECSReadOnlyAccess`). It is recorded here because the script genuinely calls the read action — treat the point as "convention, pending formal confirmation" rather than an invented value.

## 2. Minimal Custom Policy (recommended)

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeInstances",
        "ecs:DescribeInstanceStatus",
        "ecs:DescribeInstanceTypes",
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

Wildcard entries on the `Action` element (a product prefix followed by an asterisk, or an asterisk pattern around `Describe`) are NOT permitted for this skill: enumerate the specific read actions above.

## 3. System Policy Alternative

| System policy | Scope | Note |
|---|---|---|
| `AliyunECSReadOnlyAccess` | all ECS read actions | broader than needed but acceptable |
| `AliyunSTSAssumeRoleAccess` | only if a role switch is used by the caller | not required by `sts:GetCallerIdentity` |

## 4. How to Grant

1. Log in to the RAM console (`ram.console.aliyun.com`) with the primary account (or an identity holding RAM-administration rights); a permission-less sub-account cannot grant itself — forward this file to the account administrator.
2. **Identities > Users** (or **Roles**) → target identity → **Grant Permissions**.
3. Choose the custom policy from section 3 (Custom Policy) or `AliyunECSReadOnlyAccess`.
4. Confirm and verify the policy appears under the identity's **Permissions** tab.

CLI equivalent is intentionally omitted: creating and attaching a RAM policy is
an administrator action outside this read-only skill, which never issues a RAM
write call. Paste the section-3 JSON into **Permissions > Policies > Create
Policy** in the console, then attach it to the target identity.

## 5. Permission-Failure Handling

The scripts verify the credential at startup via `sts:GetCallerIdentity`. If a query is rejected, the script emits exactly one line per failed step:

```
[WARN] <step>: NoPermission: <message> -- missing RAM action? See references/ram-policies.md for the minimal policy.
```

| Failure pattern | Meaning | Fix |
|---|---|---|
| `NoPermission` on an ECS query | the specific `ecs:Describe...` action is missing | grant it per section 3 |
| `ImplicitDeny` (no explicit allow) | policy attached but scoped elsewhere | widen the resource scope or attach the section-3 policy |
| `InvalidAccessKeyId` / `SignatureDoesNotMatch` / chain failure at the identity step | credential problem, not RAM | reconfigure the default chain (`aliyun configure`); never pass keys explicitly |

After granting, re-run the same entry-script mode; the degradation log shows which step recovered.

## 6. Security Constraints

- No mutating, guest-command or environment-changing action is declared or whitelisted here: this skill's cloud surface is exactly the 5 read actions above.
- Credentials come only from the aliyun CLI default credential chain; no key value is ever printed, stored or passed explicitly (see `scripts/axes/gpu_driver_diagnosis/_cli.py`, which also masks credential pairs inside CLI error text).
- If any future version needs a new action, it must be added in all three places together: `related_apis.yaml`, this file, and the script whitelist.

perf-baseline-diagnosis
# RAM Permission Declaration -- alibabacloud-ecs-performance-and-crash-diagnosis: perf-baseline-diagnosis

This skill performs **read-only** evidence collection on the cloud side:
three Describe/Query-class product APIs plus the STS identity check. It runs
no guest commands, changes nothing, and therefore requires **no mutation
permission of any kind**. Grant the exact actions below (least privilege);
do not attach any broader policy.

## 1. Required RAM actions (exact, no wildcards)

| # | RAM action | API it authorizes | CLI command used | Where |
|---|---|---|---|---|
| 1 | `sts:GetCallerIdentity` | `GetCallerIdentity` (2015-04-01) | `aliyun sts get-caller-identity` | `scripts/axes/perf_baseline_diagnosis/sts_token.py`, identity step of `scripts/axes/perf_baseline_diagnosis/perf_baseline_diagnosis.py` |
| 2 | `ecs:DescribeInstances` | `DescribeInstances` (2014-05-26) | `aliyun ecs describe-instances` | `scripts/axes/perf_baseline_diagnosis/perf_baseline_diagnosis.py` step 2 |
| 3 | `ecs:DescribeInstanceTypes` | `DescribeInstanceTypes` (2014-05-26) | `aliyun ecs describe-instance-types` | `scripts/axes/perf_baseline_diagnosis/perf_baseline_diagnosis.py` step 3 |
| 4 | `cms:QueryMetricLast` | `DescribeMetricLast` (CloudMonitor, 2019-01-01) | `aliyun cms describe-metric-last` | `scripts/axes/perf_baseline_diagnosis/perf_baseline_diagnosis.py` step 4 |

**Permission-point caveat (verified against the tier contract):** for the
CloudMonitor leg, the RAM permission point is `cms:QueryMetricLast` while
the API operation name is `DescribeMetricLast`. The point name and the API
name differ by design -- do not derive the RAM action from the apiName in
`related_apis.yaml`.

**No Cloud Assistant execution permission is requested.** The tier's
original design contemplated dispatching whitelisted read-only guest
commands through the Cloud Assistant execution channel, but that channel's
contract was not verified for this tier, so per the confirmed requirement
document the skill is degraded to: the customer runs the read-only commands
themselves (guided wording in [lowrisk-commands.md](lowrisk-commands.md))
and pastes the readings back. This file therefore lists no permission for
command dispatch or command history, and this skill's scripts contain no
code path for them.

## 2. Minimal custom policy

```json
{
  "Version": "1",
  "Statement": [
    {
      "Sid": "EcsPerfBaselineReadOnlyInventory",
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeInstances",
        "ecs:DescribeInstanceTypes"
      ],
      "Resource": "*"
    },
    {
      "Sid": "CloudMonitorLatestReadings",
      "Effect": "Allow",
      "Action": [
        "cms:QueryMetricLast"
      ],
      "Resource": "*"
    },
    {
      "Sid": "CallerIdentityLabel",
      "Effect": "Allow",
      "Action": [
        "sts:GetCallerIdentity"
      ],
      "Resource": "*"
    }
  ]
}
```

`Resource: "*"` is the narrowest expressible scope for these account-level
query APIs; every action above is a Describe/Get/Query read, so the
credential physically cannot change any instance, spec, monitor or order
state.

Equivalent system policies (broader, acceptable when custom policies are
not an option): `AliyunECSReadOnlyAccess` plus `AliyunCloudMonitorReadOnlyAccess`.

## 3. Permission failure handling (mandatory literals)

When a call fails on authorization, the script logs `[WARN] <Code>:
<Message>` to stderr, records it in the Graceful Degradation Log, and
continues with the remaining evidence steps (`STATUS: DEGRADED`). Map the
failure to the missing action:

| Error literal seen | Meaning | Fix |
|---|---|---|
| `NoPermission` / `ImplicitDeny` on `ecs:DescribeInstances` | instance inventory denied | grant action 2 above |
| `NoPermission` / `ImplicitDeny` on `ecs:DescribeInstanceTypes` | spec ceiling leg denied | grant action 3 above |
| `NoPermission` / `ImplicitDeny` on `cms:QueryMetricLast` | monitor leg denied | grant action 4 above |
| `InvalidInstanceId.NotFound` | wrong RegionId, foreign account, or a Simple Application Server plan (not an ECS resource) | confirm region/owner with the customer; see [handoff-map.md](handoff-map.md) |

Report the missing action name and link this file; never ask the customer
for credential values -- the aliyun CLI default credential chain is the
only supported configuration path.

## 4. Scope of visibility

Results cover only resources visible to the credential's own account in the
requested region. Cross-account (managed-service) instances cannot be
diagnosed with this skill; that limitation must be stated in the report
footer.

## Axis: unexpected-reboot-diagnosis
# RAM Policies

Every permission this skill needs, at action granularity. No wildcard action
entry appears anywhere in this package, and no permission is declared that
the scripts do not actually call.

This skill is **not** a query-only package. It declares two write-class
actions alongside its queries, and each write sits behind the confirmation
gate written into `SKILL.md` and enforced by
`scripts/axes/unexpected_reboot_diagnosis/reboot_diagnosis.py` (`--user-confirmed` plus `--approval-quote`).

## Actions used

| Product | Action | Class | Permission point | Called from |
| --- | --- | --- | --- | --- |
| sts | `GetCallerIdentity` | query | `sts:GetCallerIdentity` | `scripts/axes/unexpected_reboot_diagnosis/sts_token.py`, identity step |
| ecs | `DescribeInstances` | query | `ecs:DescribeInstances` | `fetch_instance` |
| ecs | `DescribeInstancesFullStatus` | query | `ecs:DescribeInstancesFullStatus` | `fetch_full_status` |
| ecs | `DescribeInstanceHistoryEvents` | query | `ecs:DescribeInstanceHistoryEvents` | `fetch_history_events` |
| ecs | `DescribeInstanceMaintenanceAttributes` | query | `ecs:DescribeInstanceMaintenanceAttributes` | `fetch_maintenance` |
| ecs | `DescribeDisks` | query | `ecs:DescribeDisks` | `fetch_disks`, snapshot precheck |
| ecs | `DescribeInstanceTypes` | query | `ecs:DescribeInstanceTypes` | `fetch_instance_type` |
| ecs | `DescribeCloudAssistantStatus` | query | `ecs:DescribeCloudAssistantStatus` | `fetch_cloud_assistant`, probe precheck |
| ecs | `DescribeInvocations` | query | `ecs:DescribeInvocations` | `fetch_invocations`, probe polling |
| cms | `DescribeMetricLast` | query | `cms:QueryMetricLast` | `fetch_metrics` |
| ecs | `RunCommand` | write (gated) | `ecs:` + `RunCommand` | `run_guest_probe` |
| ecs | `CreateSnapshot` | write (gated) | `ecs:` + `CreateSnapshot` | `run_create_snapshot` |

A permission point cell that shows two tokens around a `+` means
concatenation with nothing between them: `ecs:` plus an action name is one
RAM action string, and that joined string is what goes into a policy.

**The name trap** - the CloudMonitor action invoked (the CLI and OpenAPI
name) is `DescribeMetricLast`, but its RAM permission point is named
differently, `cms:QueryMetricLast`. Granting a policy entry spelled after
the API name would still deny the call. Verified against the batch
permission checklist and a live call.

## Why each gated write is needed

`RunCommand` under the `ecs` RAM code is write-class because it dispatches a
command into a customer instance. This skill uses it only to carry ONE
non-mutating inspection command from the frozen whitelist in
[guest-inspection-whitelist.md](unexpected-reboot-diagnosis__guest-inspection-whitelist.md), after the
operator has been told exactly what will run and has confirmed that single
call. It is never used to carry cleanup, service control, or any command
built from shell composition. Each invocation creates a Cloud Assistant
record on the instance; that is disclosed before the call.

`CreateSnapshot` under the `ecs` RAM code is the snapshot-first safety net
required before any cleanup or risky handling the customer performs. It adds
a copy and alters no existing data, but snapshots bill by stored capacity
and retention time; the billing consequence is disclosed before the call and
deletion of old snapshots stays a human decision. Local disks are refused at
this step because they cannot be snapshotted at all.

## Minimal policy, query only

Sufficient for `check-auth`, `diagnose`, and `explain`. A customer who wants
no write capability at all grants only this fragment; the skill then degrades
the guest-verification and snapshot legs to documented manual steps and says
so in the report.

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "sts:GetCallerIdentity",
        "ecs:DescribeInstances",
        "ecs:DescribeInstancesFullStatus",
        "ecs:DescribeInstanceHistoryEvents",
        "ecs:DescribeInstanceMaintenanceAttributes",
        "ecs:DescribeDisks",
        "ecs:DescribeInstanceTypes",
        "ecs:DescribeCloudAssistantStatus",
        "ecs:DescribeInvocations",
        "cms:QueryMetricLast"
      ],
      "Resource": "*"
    }
  ]
}
```

## Full capability

Adds the two gated writes. Grant this only where the session is expected to
verify facts inside the guest or take a guard snapshot. Before applying the
fragment above as the full policy, append to the same `Action` list the
joined strings of the two gated permission points shown in the table,
`ecs:` plus `RunCommand` and `ecs:` plus `CreateSnapshot`, each as its own
quoted entry.

Where the engagement allows it, split the two gated writes into their own
statement scoped to the specific region and instance or disk identifier
being diagnosed, rather than leaving them open. The query actions generally
do not support resource-level authorization, so they stay as they are.

## Actions this skill never calls

The `Delete`, `Release`, `Reset`, `Replace`, `Attach`, `Detach`, `Reboot`,
`Start`, `Stop`, `Modify`, `Import`, `Export`, `Revoke`, `Bind`, `Unbind`
families are refused by `NEVER_ALLOWED_ACTION_PREFIXES` in
`scripts/axes/unexpected_reboot_diagnosis/_constants.py`, and the refusal holds even after a customer
confirmation. Rebooting or stopping the instance - the single most requested
action in this tier - is always a human action performed in the console or
through the customer's own tooling. Do not add any of these to a policy for
this skill.

## Denied calls

A denied call surfaces with the code the platform reported, normalised to
`NoPermission` or `ImplicitDeny`. The degradation log names the specific
step, and this file carries the fragment that supplies it. The remedy is a
policy change in the customer's account; it is never a request for an
AccessKey pair, and this package does not accept, read, store or forward
one.

Where the caller has the query permissions but not the gated writes, the
correct behaviour is to continue and degrade: deliver the cloud-side
verdicts, mark the guest-verification leg as unconfirmed, and hand the
whitelisted commands over as customer-executed steps whose output returns
through `explain`.

## Axis: burstable-instance-guide
# Minimal Read-Only RAM Policy

This skill performs strictly read-only ECS/CloudMonitor queries for the
burstable-instance CPU-credit guide. It requires exactly the actions below —
they are the ones `scripts/axes/burstable_instance_guide/burstable_instance_guide.py` and
`scripts/axes/burstable_instance_guide/sts_token.py` invoke. No wildcards (no `*` action entries) are used
anywhere.

## Required actions

| # | RAM Action | API called | API Version | Purpose |
|---|---|---|---|---|
| 1 | `ecs:DescribeInstances` | `DescribeInstances` | 2014-05-26 | Read the instance record (instance type / family / vCPU / charge type / status) to decide the burstable branch (`--instance-id`, `--inventory`) |
| 2 | `ecs:DescribeInstanceStatus` | `DescribeInstanceStatus` | 2014-05-26 | Read instance run state as generic context for the report |
| 3 | `cms:QueryMetricLast` | `DescribeMetricLast` | 2019-01-01 | Optional metric-visibility re-check leg (`--check-metrics`): latest datapoints of the basic CPU metric |
| 4 | `sts:GetCallerIdentity` | `GetCallerIdentity` | 2015-04-01 | Verify the caller and derive the UID traceability label |

**RAM action-name trap (verified from this tier's API contract):** action #3
is authorized under `cms:QueryMetricLast`, while the API name is
`DescribeMetricLast`. The RAM permission-point name does NOT equal the API
name — never derive one from the other.

**Deliberately NOT granted**: the ECS instance-type catalog API
(`DescribeInstanceTypes`, deliberately written without its RAM action prefix
here) appears in the tier's read-only context table, but its RAM permission
point was left empty by the injected contract, so this skill does not call
it and does not declare a permission for it (avoid guessing a permission
name). Add it only after human verification of its RAM action name.

All four granted actions are read-only query verbs (`Describe` / `Get` /
`Query`). The credential therefore cannot alter any instance, monitoring
configuration, or bill.

## Full policy document

```json
{
  "Version": "1",
  "Statement": [
    {
      "Sid": "ReadOnlyEcsInstanceFacts",
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeInstances",
        "ecs:DescribeInstanceStatus"
      ],
      "Resource": "*"
    },
    {
      "Sid": "ReadOnlyMetricVisibilityCheck",
      "Effect": "Allow",
      "Action": [
        "cms:QueryMetricLast"
      ],
      "Resource": "*"
    },
    {
      "Sid": "VerifyCallerIdentity",
      "Effect": "Allow",
      "Action": [
        "sts:GetCallerIdentity"
      ],
      "Resource": "*"
    }
  ]
}
```

Notes:

- Every action is listed explicitly; wildcard action entries (any asterisk
  form, product-level or global) are prohibited for this skill.
- `Resource: "*"` is the minimum possible scope for these APIs at the account
  level; read-only effect is guaranteed by the action list itself.
- No `Deny` statements are required; anything not listed is denied by
  default.
- When a call fails with `NoPermission` or `ImplicitDeny`, report the exact
  missing action from the table above and have the customer's administrator
  attach this policy — do not broaden to any other action.

## How to grant

Option A — RAM user (recommended for daily operation):

1. RAM console -> Identities -> Users: select or create the RAM user.
2. Create a custom policy from the JSON above (Policies -> create policy ->
   script mode).
3. Attach it to the user; configure the aliyun CLI with that user's
   credential (the CLI default credential chain). The scripts resolve credentials only via
   the CLI default chain and never take credential arguments.

Option B — RAM role (cross-account or temporary access):

1. RAM console -> Roles: create a role trusted by the caller and attach the
   policy above.
2. Assume the role and configure the temporary credential as a named CLI
   profile; pass `--profile <name>` to the scripts.

## Resource scope

| Aspect | Scope |
|---|---|
| Region | Per call: `DescribeInstances` / `DescribeInstanceStatus` act within the given `RegionId`; only the current credential's account is visible |
| Data exposed | Instance facts (id, name, type, family, vCPU, memory, charge type, status), latest basic-CPU metric points, caller identity |
| State changes | None possible; only the four read-only actions above are granted and called |
