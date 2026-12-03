# RAM permissions for alibabacloud-ecs-api-integration-troubleshooting (union of 2 axes, per-axis sections
# are verbatim copies of member specs that each passed the static gate)
openapi-integration-guide
# RAM permissions actually used by this skill

Scope of this file: the permission points the bundled scripts call. Product and
action are listed in separate columns on purpose - a grant is written by
combining the product prefix, a colon separator, and the action name exactly as
printed (no wildcards, no abbreviated families).

This skill is a **read-only** surface. Every action it holds is a `Describe*` or
`Get*` read, it never creates, changes or deletes a resource, and it has no
capability to run anything inside a customer instance. Everything else in this
tier - snapshots, images, security-group rules, DNS records, CDN domains, RAM
users, billing - is guided as a console step the customer performs themselves.

## 1. The complete grant (non-mutating reads only)

| # | Product prefix | Action name | Access level | Used by | Purpose |
|---|---|---|---|---|---|
| 1 | `ecs` | `DescribeInstances` | List | `collect_integration_context.py` | Region, zone, VPC, vSwitch, private and public address, image id, OS family, security group ids, charge type |
| 2 | `ecs` | `DescribeInstanceStatus` | List | `collect_integration_context.py` | Lifecycle state baseline; a transitional state is a hand-off signal, not something this skill resolves |
| 3 | `ecs` | `DescribeAvailableResource` | Get | `collect_integration_context.py` (only with `--target-region`) | Whether the destination region can sell the instance type a migration or a new peer instance needs |
| 4 | `ecs` | `DescribeCloudAssistantStatus` | Get | `collect_integration_context.py`, `guest_evidence.py` | Which channel the customer can use to run a read-only check inside the guest - console command runner, or Workbench/VNC |
| 5 | `ecs` | `DescribeInvocations` | Read | `guest_evidence.py` | Metadata of invocations the customer already produced, so an existing reading is not asked for twice. Output is never fetched: `IncludeOutput` is not sent |
| 6 | `sts` | `GetCallerIdentity` | Read | `sts_token.py`, `collect_integration_context.py` | Which account and principal the credential belongs to (cross-account and leaked-credential cases) |

Rows 4 and 5 read the *existence* of an in-guest channel and the *record* of runs
the customer started themselves. Neither grants this skill any execution: the
checklist `guest_evidence.py` prints is text for the customer to run, and the
whitelist in `scripts/axes/openapi_integration_guide/_constants.py` contains no write or execute action to call.

## 2. Deliberately absent

Nothing else is granted. In particular this skill holds no permission for, and
never calls, any operation that creates, changes, deletes, mounts, formats,
starts, stops or restarts a resource, and no operation that runs a command
inside a guest. `scripts/axes/openapi_integration_guide/_cli.py` refuses any action outside the six rows above
before a request leaves the process, so a missing grant cannot be worked around
by editing a command line. See [api-contract-gaps.md](api-contract-gaps.md) for
the operations a later release may add once their contracts are re-verified.

## 3. Policy document

```json
{
  "Version": "1",
  "Statement": [
    {
      "Sid": "EcsIntegrationEvidenceReads",
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeInstances",
        "ecs:DescribeInstanceStatus",
        "ecs:DescribeAvailableResource",
        "ecs:DescribeCloudAssistantStatus",
        "ecs:DescribeInvocations"
      ],
      "Resource": "*"
    },
    {
      "Sid": "CallerIdentity",
      "Effect": "Allow",
      "Action": ["sts:GetCallerIdentity"],
      "Resource": "*"
    }
  ]
}
```

`Resource` is left wide because the ECS read operations are region-scoped
collections and `GetCallerIdentity` cannot be scoped to any resource at all; the
effect is limited by the action list, which contains only reads.

## 4. Failure wording

When a call is refused, report the **missing prefixed action** from the table
above and the statement that grants it, quoting the returned code (`NoPermission`,
`ImplicitDeny`, `InvalidAccessKeyId`, `SignatureDoesNotMatch`). Describe the
symptom as "the authorization check did not pass" and never suggest widening the
policy with a wildcard or attaching an administrator policy.

## 5. Least-privilege checklist

- Grant section 1 only, and only for questions answered from cloud state.
- Prefer a RAM role with a short session over a long-lived key pair.
- Never pass credentials to the scripts: there is no credential argument, and
  none is accepted or needed. The `aliyun` CLI default credential chain resolves
  authentication, and the scripts neither read, print, cache nor forward a key.
- Never accept a customer panel, server, database or console password in order to
  get a guest reading; the reading comes from the customer's own session.

iac-orchestration-guide
# RAM policy this skill needs

This skill is read-only. It needs grants for exactly the calls below - no more, and no
state-changing capability of any kind. Grant these to the identity used by the `aliyun` CLI in this
session; the default credential chain is the only source of credentials, and this skill never
handles an AccessKey pair itself.

## Required grants

| Product | Action | ARN scope | Why the call exists |
| --- | --- | --- | --- |
| ecs | `ecs:DescribeInstances` | the account's ECS instances in the RegionId queried | read instance, zone, vSwitch, security group and resource-group placement |
| ecs | `ecs:DescribeInstanceStatus` | the account's ECS instances in the RegionId queried | run-state read-back after the customer acted |
| ecs | `ecs:DescribeAvailableResource` | the RegionId (optionally ZoneId) queried | zone and instance-type availability |

The identity echo call used by `preflight` (`aliyun sts get-caller-identity`, API version
`2015-04-01`) is answered for any authenticated principal and needs no resource grant; it is listed
here for completeness only.

## Rules for this list

- Every action above is stated by name. No wildcard grant is used or needed, and a service-wide grant
  is not an acceptable substitute: it would hand this skill reach beyond its declared boundary.
- Nothing beyond these three ECS actions is callable. `_cli.call_ecs` raises `PolicyViolation` before
  the CLI is reached if anything outside `_constants.READ_ONLY_ACTIONS` is requested, so a missing
  entry here is deliberate, not an oversight to be patched with a broader grant.
- A resource-group-scoped identity is enough for these reads: pass the group only where the customer
  is working inside one, and name the scope in the report.
- If one of these calls comes back with a `NoPermission` or `ImplicitDeny` result, the fix is to
  grant that single action name to the identity running the skill. Re-run the same sub-command to
  confirm; do not widen the grant.

## This is not the customer's policy

The table above is what **this skill** needs to read facts. It is separate from the grants the
customer's own RAM user needs before an orchestration call succeeds - that question is the subject of
[ram-authz-failure-guide.md](ram-authz-failure-guide.md), and it is answered for the customer's
identity, in the customer's console, by the customer.

## Axis: cloud-assistant-diagnosis
# RAM permissions for alibabacloud-ecs-api-integration-troubleshooting (cloud-assistant-diagnosis)

This file is the authority for the permissions the skill asks for, and the
surface it declares is strictly read-only: the class A actions below, nothing
else. It is kept aligned, action by action, with the automatic calls in
`scripts/` and with the read-only subset of `related_apis.yaml`. The two
consent-gated operations (classes B and C) are documented here for review, but
no policy statement in this file grants a write action: those operations run
only under permissions the customer's own credentials already carry. Read the
three together; if they ever disagree, the scripts are the defect.

Do not broaden anything here. There is no wildcard action in this skill, and an
administrator must not add one to make a failure go away.

## Permission model

| Class | Meaning | Consent before each call |
| --- | --- | --- |
| A | Informational cloud query. Reads control-plane state, changes nothing. | No |
| B | Side-effect-free guest probe. Runs one whitelisted command inside an instance via the assistant channel. | Yes, one consent per command |
| C | Low-risk reversible write. Creates a snapshot. | Yes, one consent per disk |
| D | Destructive operation. | Never executed. Manual guidance only |

Only class A is a declared permission: the policy statements in this file
grant class A actions and nothing else. Classes B and C are consent-gated
operations that run under the customer's own credentials, never under a grant
from this file.

Class D covers deleting files, snapshots or cron entries, killing processes,
starting or stopping a service or instance, rebooting, truncating logs,
formatting, partition or filesystem changes, software installation or removal,
and any access-key or RAM governance action. Those get written steps, not
commands.

## Class A actions (automatic)

| Action | Product prefix | Used by | Purpose |
| --- | --- | --- | --- |
| `ecs:DescribeInstances` | ecs | `triage` | Does the instance exist, in this account, in this region; guest OS type and charge type. The ownership gate that ends wrong-account threads (case T-D87E8F47) |
| `ecs:DescribeInstanceStatus` | ecs | `triage` | Lightweight lifecycle state; anything but Running sends the thread to the instance-state area before an agent verdict is attempted |
| `ecs:DescribeInvocations` | ecs | `triage`, `invocations`, `guest-probe` (read-back) | Cloud Assistant execution history: status, exit code, error info, and retained output per task - the attribution core of this scenario and the evidence list for suspected abuse |
| `sts:GetCallerIdentity` | sts | `check-env` and once per run | Resolves which account the session belongs to, so a cross-account misdiagnosis is caught early and the account tail can be stamped on the report |

Notes on prefixes:

- The RAM action prefix is not always the CLI product name. Do not derive one
  from the other. `sts:GetCallerIdentity` is issued through the CLI in plugin
  mode as `aliyun sts get-caller-identity`, while the ECS read actions keep
  their PascalCase API names and run in the CLI's metadata mode as
  `aliyun ecs describe-invocations`. The consent-gated operations below are
  named by their CLI plugin-mode commands, `run-command` and `create-snapshot`.
- Every RAM action granted in this file's policy statements is the product
  prefix, a colon, and the full read-only API name - `ecs:DescribeInvocations`,
  not a pattern. Nothing here is abbreviated.

## Class B operation (one consent per command) - no declared grant

| Operation | CLI plugin-mode command | Used by | Constraint |
| --- | --- | --- | --- |
| Guest probe | `run-command` | `guest-probe` | Dispatches exactly one command taken from the whitelist in `guest-commands.md`, to one instance, after the disclosure. The assembled string is re-validated: a shell metacharacter or rejected token aborts the call before it is sent. |

The probe is a write-class operation even when the command it carries only
inspects - which is exactly why it holds no place in this skill's declared
permission surface. It runs only under whatever rights the customer's own
credentials already carry, and only after the disclosure step. A session
limited to the read-only grant below is a supported mode, not a defect: the
probe is then denied, the report degrades to the customer-run steps in
`guest-commands.md`, and the thread continues.

## Class C operation (one consent per disk) - no declared grant

| Operation | CLI plugin-mode command | Used by | Constraint |
| --- | --- | --- | --- |
| Pre-cleanup snapshot | `create-snapshot` | `snapshot-guard` | Sends `RegionId` and `DiskId` only. Refused unless the customer has been told that snapshots are billed by stored capacity and retention time. Snapshot-first is the condition for any cleanup, repair or expansion step the customer might take next. |

Same rule as class B: the operation is never granted by this file, needs one
explicit consent per disk, and on a strictly read-only session degrades to
printing the console step for the customer to take.

## Declared policy - queries and identity only

This is the skill's complete declared permission surface, not a reduced
fragment: sufficient for `check-env`, for `triage`, and for `explain`. The
consent-gated classes B and C above run, wherever the customer's own identity
allows them, without any grant from this file.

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
        "ecs:DescribeInvocations"
      ],
      "Resource": "*"
    }
  ]
}
```

## No write statement - and none is added to fix a denial

The read-only policy above is the complete permission surface this file
grants. The two consent-gated operations deliberately have no statement
anywhere in this file: a diagnosis skill asks for read access only, a
per-operation consent is not a standing grant, and the operations still run
wherever the customer's own credentials already carry them. Where they do not,
the call is denied and the report degrades - the boundary working as designed.

No action outside those four read-only ones is granted, and no entry uses a
wildcard action. If a class A step fails for a missing permission, the fix is
the statement above - never a broader managed policy, never a write grant for
the consent-gated operations, never a wildcard.

## Actions deliberately NOT requested

The following APIs would each be useful somewhere in this scenario's decision tree,
and none is called, because its parameters or response shape were not verified
for this scenario (a guessed API is a hallucination with a billing consequence):

| API name | Why it is missing | What the skill does instead |
| --- | --- | --- |
| `ecs:DescribeCloudAssistantStatus` | not in the verified surface for this scenario | infers readiness from invocation history plus the customer's error wording, and says so |
| `ecs:DescribeCommands` | not in the verified surface for this scenario | points at the console command list and the query page documented in `agent-readiness.md` |
| `invoke-command` | required parameters not verified; and re-invoking a stored command the skill has not inspected breaks the announce-the-exact-string rule | dispatches whitelisted probes via the `run-command` operation only |
| CloudMonitor metric actions | neither the action name nor the metric identifiers were verified (note: its RAM action name differs from the API name), so nothing is guessed | CPU/IO saturation stays a candidate to confirm in the console, never a reading taken here |

## When a call is denied

A denied class A call fails as `NoPermission` or `ImplicitDeny`. Report the
missing action by name, hand the customer the matching statement fragment from
this page, and continue on the evidence that did arrive - the report degrades,
it does not guess. A denied class B or C operation is the read-only boundary
working as designed, not a missing grant: no statement for it exists in this
file, and none should be added; follow the degraded path in `guest-commands.md`
instead. Never work around a denial by trying a broader identity, a different
profile, or an API outside the whitelist.
