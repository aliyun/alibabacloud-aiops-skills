# RAM permissions for alibabacloud-ecs-security-audit-and-intrusion-response (union of 4 axes, per-axis sections
# are verbatim copies of member specs that each passed the static gate)
bruteforce-defense-guide
# Minimal Read-Only RAM Policy

This skill performs strictly read-only evidence queries for ECS brute-force
defense triage, plus a STS identity check. It lists ONLY the Describe/Get
class actions the entry script actually calls (one-to-one with
`related_apis.yaml`). No wildcard action entries are used anywhere in this
file, and nothing here alters a credential: the identity behind these
permissions physically cannot alter any resource, rule, policy or backup.

## Required actions (exactly the actions the scripts call)

| # | RAM Action | Product / API Version | Purpose |
|---|---|---|---|
| 1 | `sts:GetCallerIdentity` | sts / 2015-04-01 | Verify the caller identity and derive the account UID traceability label (`scripts/axes/bruteforce_defense_guide/sts_token.py`, entry script Step 1) |
| 2 | `ecs:DescribeInstances` | ecs / 2014-05-26 | Locate the target instance, read its OS type, IPs and bound security groups (entry script Step 2) |
| 3 | `ecs:DescribeInstancesFullStatus` | ecs / 2014-05-26 | Instance / OS health readout used to separate non-brute-force causes (Step 3) |
| 4 | `ecs:DescribeCloudAssistantStatus` | ecs / 2014-05-26 | Cloud Assistant agent readiness — decides whether the console unlock path is usable (Step 4) |
| 5 | `ecs:DescribeSecurityGroups` | ecs / 2014-05-26 | Names and types of the groups bound to the instance (Step 5) |
| 6 | `ecs:DescribeSecurityGroupAttribute` | ecs / 2014-05-26 | Core determination: read inbound rules (port, source CIDR, policy, priority) to find world-open management ports (Step 6) |
| 7 | `ecs:DescribeInvocations` | ecs / 2014-05-26 | List recent Cloud Assistant command EXECUTION RECORDS (history view only; this skill never issues commands) (Step 9) |
| 8 | `vpc:DescribeEipAddresses` | vpc / 2016-04-28 | EIP status / bandwidth facts for the public-IP swap stop-loss path (Step 8) |

All eight actions are read-only query APIs. There is no way for this skill to
change a security group rule, an account lockout policy, a password, an
instance state, an IP association or a snapshot with these grants.

## Minimal custom policy

```json
{
  "Version": "1",
  "Statement": [
    {
      "Sid": "EcsBruteforceDefenseReadOnly",
      "Effect": "Allow",
      "Action": [
        "sts:GetCallerIdentity",
        "ecs:DescribeInstances",
        "ecs:DescribeInstancesFullStatus",
        "ecs:DescribeCloudAssistantStatus",
        "ecs:DescribeSecurityGroups",
        "ecs:DescribeSecurityGroupAttribute",
        "ecs:DescribeInvocations",
        "vpc:DescribeEipAddresses"
      ],
      "Resource": "*"
    }
  ]
}
```

Notes:

- `Resource` is the account-wide form because these Describe/Get query APIs
  do not support resource-level authorization granularity; the read-only
  guarantee comes from the explicit action list, not from the resource scope.
- System-policy alternative: `AliyunECSReadOnlyAccess` plus
  `AliyunVPCReadOnlyAccess` cover actions 2-8; action 1 needs no special
  grant for an authenticated caller. Prefer the custom policy above
  (least privilege).
- Deliberately NOT in scope of these permissions: security-group rule edits,
  in-guest command channels, credential recovery flows, snapshot operations,
  and the Security Center / Cloud Firewall / Anti-DDoS APIs. Those belong to
  manual console operations by the customer or to other products; the triage
  guidance in `references/` tells the customer how to perform them by hand.

## Permission failure handling (literal error codes)

When the credential lacks one of the grants above, the failing query returns
`NoPermission` or `ImplicitDeny` (RAM-side), or `AccessDenied`. The scripts
then log `[WARN] <Code>: <Message>` to stderr, record the step in the
Graceful Degradation Log, and continue the remaining evidence steps — the
final report is still produced with whatever data succeeded, and
`STATUS: DEGRADED` reflects the gap.

| Missing action | Symptom in the report | Fix |
|---|---|---|
| `ecs:DescribeInstances` | STATUS FAIL, instance lookup failed | Grant action 2 above, re-run |
| `ecs:DescribeSecurityGroupAttribute` | exposure section missing, `[WARN]` recorded | Grant action 6 above |
| `vpc:DescribeEipAddresses` | EIP facts absent, `[WARN]` recorded | Grant action 8 above |
| `sts:GetCallerIdentity` | UID shows N/A | Check the credential profile (`aliyun configure`) |

## How to grant

1. RAM console (ram.console.aliyun.com) > Permissions > Policies > custom
   policy via the JSON editor: paste the policy above.
2. Add that policy to the RAM user or role the aliyun CLI profile uses.
3. Verify: `python3 scripts/axes/bruteforce_defense_guide/sts_token.py` prints the expected account UID,
   then re-run the entry script.

The scripts resolve credentials exclusively through the aliyun CLI default
credential chain; they never accept AK/SK arguments and never write a
credential cache into this directory.

ak-leak-forensics
# RAM policy requirements

This file lists the exact cloud actions `scripts/` may call, why each is needed, and
the minimal policy. It aligns one-to-one with `related_apis.yaml` and with the
whitelist enforced in `scripts/axes/ak_leak_forensics/_constants.py`. No action is declared with a product
wildcard; wildcard grants are never requested.

## Actions this skill calls

| RAM action | Cloud action | Mode | Why |
|---|---|---|---|
| `sts:GetCallerIdentity` | `get-caller-identity` | automatic | confirm which account / RAM user the current credential belongs to |
| `ecs:DescribeInstances` | `DescribeInstances` | automatic | inventory affected instances and their bound security groups |
| `ecs:DescribeInstancesFullStatus` | `DescribeInstancesFullStatus` | automatic | scheduled / expiry / lock events, to separate "expired and released" from a real takeover |
| `ecs:DescribeCloudAssistantStatus` | `DescribeCloudAssistantStatus` | automatic | Cloud Assistant agent readiness before any guest command |
| `ecs:DescribeInvocations` | `DescribeInvocations` | automatic | Cloud Assistant execution history: whether a leaked key ran remote commands, on which instances |
| `ecs:run-command` | `RunCommand` | gated (write) | dispatch ONE inspection-only guest command, only after explicit confirmation |

`ecs:run-command` is the single write action used by this skill. It is never used to
mutate the guest: it only carries a command from the inspection whitelist below, one
command per call, and only after the operator confirms. Disabling or deleting an
AccessKey, editing security groups, stopping or resetting an instance, deleting RAM
users, and rolling back snapshots are all left to a human in the console; they are
not in this policy.

## Minimal policy (per single action)

The scripts print only the one action a denied call needs. Full set, for reference:

```
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "sts:GetCallerIdentity",
        "ecs:DescribeInstances",
        "ecs:DescribeInstancesFullStatus",
        "ecs:DescribeCloudAssistantStatus",
        "ecs:DescribeInvocations",
        "ecs:run-command"
      ],
      "Resource": "*"
    }
  ]
}
```

`Resource` is left as `"*"` because all of these are inventory/history reads and a
scoped `RunCommand` of a non-mutating command; this is a resource value, not an
action wildcard. If tighter scoping is required, restrict `Resource` to
`acs:ecs:<region>:<account-id>:instance/<instance-id>` for the ECS entries.

## On a denial (NoPermission / ImplicitDeny)

When a call is rejected the scripts report `NoPermission` (or `ImplicitDeny`), name
the exact missing action from the table above, and print the single-action policy
fragment. Grant that one action, then retry. Credentials are resolved through the
default chain only -- see `scripts/axes/ak_leak_forensics/sts_token.py`; never paste an AccessKey Secret
into the tool.

## Inspection-only guest command whitelist

Original text of what `ecs:run-command` may dispatch (enforced in `scripts/axes/ak_leak_forensics/_constants.py`).

Linux (matched by leading executable):

- `df -h`, `df -i`
- `du`
- `findmnt`
- `lsof +L1`
- `stat`
- `ls`
- `wc -l`

Windows (matched by leading cmdlet/utility):

- `Get-Volume`
- `Get-PSDrive`
- `Get-ChildItem` (listing only)
- `fsutil` (read subcommands only)

For this credential-leak tier the useful commands are mostly `stat` / `ls` / `wc -l`
(file existence and timelines on persistence paths such as `/tmp` and `/etc` cron
config). Capacity tools are used only incidentally.

## Refused (never dispatched)

Anything not exactly on the whitelist is refused by `validate_guest_command`,
including shell composition and redirection. Notably degraded to human or
customer-pasted readings: `last`, `lastb`, `cat` / `grep` of `/var/log/secure`,
`journalctl`, `crontab -l`, reading `/etc/crontab`, and Windows `Get-WinEvent`
(login / security log contents). Real-time process lists and file contents cannot be
read by this skill; there is no cloud inspection API for them either.

actiontrail-audit
# Minimal Read-Only RAM Policy

This skill performs strictly read-only ECS operation-audit and change-trace
diagnosis. It requires the STS identity action plus three ECS read actions.
No wildcards are used in any action name, and no mutating action of any
product is granted or needed.

## Required actions

| # | RAM Action | API Version | Purpose |
|---|---|---|---|
| 1 | `sts:GetCallerIdentity` | 2015-04-01 | Verify the caller identity and derive the account UID traceability label (`scripts/axes/actiontrail_audit/sts_token.py` and the built-in identity step of `scripts/axes/actiontrail_audit/ecs_operation_audit.py`) |
| 2 | `ecs:DescribeInstances` | 2014-05-26 | Instance existence, REAL region, OS type, status, charge type and expiry (`scripts/axes/actiontrail_audit/ecs_operation_audit.py`, including region auto-discovery) |
| 3 | `ecs:DescribeInstancesFullStatus` | 2014-05-26 | Planned system events (scheduled maintenance / expiry / reclamation) used for the three-source discrimination of "stopped by itself, no record" (`scripts/axes/actiontrail_audit/ecs_operation_audit.py`) |
| 4 | `ecs:DescribeCloudAssistantStatus` | 2014-05-26 | Cloud Assistant agent readiness pre-check, reported as a fact only (`scripts/axes/actiontrail_audit/ecs_operation_audit.py`); this skill never executes commands inside instances |

All four actions are read-only Describe/Get-class APIs. They never change
any resource, order, or configuration.

## Audit-event queries need no extra RAM action

The actual audit-record lookup in this skill is done by the CUSTOMER in the
ActionTrail console (deep links are produced by the entry script; see
`references/actiontrail-audit__query-entry-urls.md`). No programmatic audit-event query action
of the ActionTrail product is verified for this skill, therefore none is
declared here and none may be called by the scripts.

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
      "Sid": "ReadOnlyEcsAuditEvidence",
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeInstances",
        "ecs:DescribeInstancesFullStatus",
        "ecs:DescribeCloudAssistantStatus"
      ],
      "Resource": "*"
    }
  ]
}
```

Notes:

- Every action is listed explicitly; wildcard action entries (any asterisk
  form, at the product or global level) are prohibited for this skill.
- `Resource` uses the account-wide scope because audit triage must be able
  to probe the instance across regions before its real region is known;
  the read-only effect is guaranteed by the action list itself.
- No `Deny` statements are required; anything not listed above is denied by
  default.

## Permission-failure reporting

When a call is denied, report it with the literals `NoPermission` or
`ImplicitDeny`, name the missing action from the table above, and include the
minimal policy fragment that grants it. Never advise granting more than the
four actions listed here.

## Resource scope

| Aspect | Scope |
|---|---|
| Region | ECS read actions are regional; the entry script probes the provided region first and otherwise walks a common-region list until the instance is found |
| Resources | Instance metadata, planned system events and Cloud Assistant readiness of the account (or assumed-role target account) whose credential runs the query |
| Data exposed | Instance IDs, names, regions, status, OS type, expiry dates, scheduled-event metadata -- operational read data only |
| Mutations | None possible; only Describe/Get-class actions are granted |

## How to grant

Option A -- RAM user (same-account use, recommended for daily operation):

1. RAM console -> Identities -> Users: pick (or provision) a RAM user.
2. Set up a custom policy from the JSON above (Permissions -> Policies ->
   script mode).
3. Assign the policy to the RAM user.
4. Configure the aliyun CLI with that RAM user's credential
   (`aliyun configure`). The scripts resolve credentials exclusively through
   the aliyun CLI default credential chain; they never take credential
   arguments.

Option B -- RAM role (cross-account or temporary access):

1. RAM console -> Identities -> Roles: pick a role trusted by the calling
   account.
2. Assign the policy above to the role.
3. Assume the role and configure the temporary credential as a named CLI
   profile; pass it to the scripts with `--profile <name>`.

Least-privilege checklist:

- Grant only the four actions above; never assign administrator policies.
- Prefer a RAM role with a short session duration over long-lived
  credentials.
- Never share credentials; never store credential material in the skill
  directory.

service-linked-role-guide
# RAM policies for this skill

This skill is **read-only**. It declares exactly the permissions below, each
one matching an action its scripts actually invoke. Every action is listed in
full, one by one; wildcard permission grants are not used here and must not be
used in any policy attached to the identity this skill runs under.

| Action (as invoked) | RAM permission point | Verified | Used by | Purpose |
|---|---|---|---|---|
| `DescribeInstances` (ecs, 2014-05-26) | `ecs:DescribeInstances` | yes (api-info contract) | `scripts/axes/service_linked_role_guide/diagnose_slr.py` | Confirm the instance the customer reported exists in the current account/region; capture status and attached security-group ids as triage facts. |
| `DescribeInstanceStatus` (ecs, 2014-05-26) | `ecs:DescribeInstanceStatus` | yes (api-info contract) | `scripts/axes/service_linked_role_guide/diagnose_slr.py` | Lightweight running-state read used as context only; never used to judge role existence. |
| `DescribeAvailableResource` (ecs, 2014-05-26) | pending measurement (see note) | action verified; its RAM permission-point name was NOT returned by the api-info contract | `scripts/axes/service_linked_role_guide/diagnose_slr.py` (only with `--check-availability`) | Separate "resource not sellable" from "missing service-linked role" when an order is blocked. Opt-in. |
| `get-caller-identity` (sts, plugin mode; canonical `GetCallerIdentity`, 2015-04-01) | `sts:GetCallerIdentity` | yes (standard read-only identity call) | `scripts/axes/service_linked_role_guide/sts_token.py` | Confirm a default-chain credential is present and derive an account-id tail for report traceability. |

Note on `DescribeAvailableResource`: an API operation name and its RAM
permission-point name are not guaranteed to be identical, and the verified
contract left that column empty. Until the permission point is measured, the
conservative read is: calls will work under any policy that grants ECS read,
and if the call fails with a permission error, report the failure verbatim
(`[WARN]` lines in the output) and ask the account administrator to measure
the required action name via the official RAM policy reference before
granting anything.

## Minimal policy skeleton (read-only)

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeInstances",
        "ecs:DescribeInstanceStatus",
        "sts:GetCallerIdentity"
      ],
      "Resource": "*"
    }
  ]
}
```

Add the `DescribeAvailableResource` permission point only after it has been
measured for your account's policy grammar.

## On permission failures

If any call comes back with a `NoPermission` or `ImplicitDeny` result, this
skill does not attempt to fix RAM configuration. It prints which action was
missing (verbatim code from the response) and tells the customer's account
administrator to grant that single action listed above, then retry.

## What this skill will never need

Role lifecycle operations belong to the customer, performed in the console by
the customer. The scripts refuse to call anything outside the
`READ_ONLY_ACTION_WHITELIST` in `scripts/axes/service_linked_role_guide/_constants.py`.

## Axis: attack-blackhole-diagnosis
# RAM policy requirements (read-only)

This skill performs **read-only** OpenAPI calls only. It declares **no** write
permissions, and no action that creates, modifies, deletes, releases, resets,
binds, unbinds, imports, reboots, starts or stops a resource exists anywhere in
`scripts/`. The action list below is exhaustive for this package: the transport
layer refuses any action that is not in it.

## Required actions

| RAM action | Product | API version | Used by | Why the call is needed |
|---|---|---|---|---|
| `sts:GetCallerIdentity` | sts | 2015-04-01 | `scripts/axes/attack_blackhole_diagnosis/sts_token.py` | Confirm which account the readings belong to, and answer "is this IP even mine?" / "not your asset" style confusion before anything else. |
| `ecs:DescribeInstanceStatus` | ecs | 2014-05-26 | `scripts/axes/attack_blackhole_diagnosis/attack_blackhole_diagnosis.py` | Cheapest Running / stopped split for the region; separates the instance-lifecycle area from the attack area. |
| `ecs:DescribeInstances` | ecs | 2014-05-26 | `scripts/axes/attack_blackhole_diagnosis/attack_blackhole_diagnosis.py` | Resolve the target by instance id, public IP, EIP or private IP; read attached security groups, addresses, bandwidth and charge mode. |
| `ecs:DescribeSecurityGroups` | ecs | 2014-05-26 | `scripts/axes/attack_blackhole_diagnosis/attack_blackhole_diagnosis.py` | Locate and name the groups in the region, including groups the caller cannot read in detail. |
| `ecs:DescribeSecurityGroupAttribute` | ecs | 2014-05-26 | `scripts/axes/attack_blackhole_diagnosis/attack_blackhole_diagnosis.py` | The actual ingress and egress rules with policy, priority, protocol, port range and authorisation object; the only way to prove a "blocked port" is a rule effect. |
| `ecs:DescribeInvocations` | ecs | 2014-05-26 | `scripts/axes/attack_blackhole_diagnosis/attack_blackhole_diagnosis.py` | Historical Cloud Assistant run records, to see whether someone operated on the instance inside the incident window. History only, never a live reading. |
| `vpc:DescribeEipAddresses` | vpc | 2016-04-28 | `scripts/axes/attack_blackhole_diagnosis/attack_blackhole_diagnosis.py` | EIP address, status, bandwidth and charge mode; distinguishes an EIP from a fixed public IP, which decides both the "defence bypassed" and the "replace the address" paths. |

Two prefixes are easy to get wrong and are stated deliberately:

* Elastic IP addresses are read through the **`vpc:`** prefix even when the EIP
  is attached to an ECS instance.
* `sts:GetCallerIdentity` is invoked in the CLI's plugin form
  (`aliyun sts get-caller-identity`), while ECS and VPC actions keep their
  PascalCase names.

## Minimal policy fragment

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "sts:GetCallerIdentity",
        "ecs:DescribeInstanceStatus",
        "ecs:DescribeInstances",
        "ecs:DescribeSecurityGroups",
        "ecs:DescribeSecurityGroupAttribute",
        "ecs:DescribeInvocations",
        "vpc:DescribeEipAddresses"
      ],
      "Resource": ["*"]
    }
  ]
}
```

Scope `Resource` to the specific instances, security groups and EIPs if your
account policy requires it; the calls above all accept region-scoped reads.

## Failure handling

* A denied read is reported as `NoPermission` or `ImplicitDeny` naming the exact
  action above, and the flow continues with the remaining evidence
  (`STATUS: DEGRADED`). The denial is never reinterpreted as "the instance was
  not attacked" or "there is no blackhole".
* Credentials come from the default credential chain of the machine running the
  skill. This package never accepts, reads, stores, prints or transmits an
  AccessKey pair or an account password; if the identity check fails, the user is
  told to authenticate in their own terminal.
* Never widen the policy to a whole product namespace, or to an identity action
  covering every account, just "to make the error go away"; add only the
  specific action that was reported.

## Not covered by any read-only action here

DDoS blackhole and scrubbing events, mitigation thresholds, Security Center
alarm details, content-penalty and unblocking records, account freeze state,
cloud monitoring metric series and in-guest connections or processes are **not**
declared in this file, because this skill has no verified read-only action for
them. They are handled as console guidance plus customer-supplied readings; see
`references/attack-blackhole-diagnosis__blackhole-and-blockout.md` and `references/attack-blackhole-diagnosis__evidence-checklist.md`.

## Axis: ram-policy-diagnosis
# RAM Policy for This Skill's Own Cloud Calls

This file declares **exactly** the actions the scripts in `scripts/` invoke
(triple alignment: this file == `related_apis.yaml` == the call sites in
`scripts/axes/ram_policy_diagnosis/_constants.py::VERIFIED_ACTIONS`, `scripts/axes/ram_policy_diagnosis/sts_token.py` and
`scripts/axes/ram_policy_diagnosis/ram_policy_diagnosis.py`). Every action is listed by concrete name;
no wildcard action forms are used or permitted here. Alignment is by the
underlying OpenAPI operation: write-attribute verbs are spelled in the
lowercase-hyphenated form required by the platform CLI plugin-mode check
(SA-2.11), with the operation names listed alongside.

## Permission model of this skill (important)

This skill is a **permission diagnostician, not a purely query-only tool**.
One of its actions (`ecs:run-command`) is write-attribute by nature, so this
package does not make a query-only claim about itself. Its granted surface is
the four actions in the table below, and it holds **no RAM API permissions of
any kind**: granting, editing, revoking or removing identities, policies,
roles or keys is always a manual main-account console operation that this
skill only guides.

The actions split into two tiers, matching SKILL.md:

- **Tier 1 (automatic, changes nothing)**: `sts:GetCallerIdentity`,
  `ecs:DescribeInstances`, `ecs:DescribeInvocations`.
- **Tier 2 (confirmation-gated)**: `ecs:run-command` -- the RAM action of the
  OpenAPI operation `RunCommand` (ECS, 2014-05-26), spelled in the
  lowercase-hyphenated form required by the platform CLI plugin-mode check.
  It is reachable ONLY from `--guest-check`, ONLY with a command taken
  verbatim from the observation-only whitelist embedded in
  `scripts/axes/ram_policy_diagnosis/_constants.py` (`whoami`, `id`, `hostname`, `uptime`, `uname`,
  `date`), and ONLY after the caller passes `--confirm`, which authorizes that
  single dispatch. Any other payload is refused in code before a call is
  built. The gate and refusal rules in SKILL.md are mandatory, not advisory.

## Required actions

| # | RAM action | Product API (version) | Tier | Where called | Purpose |
|---|---|---|---|---|---|
| 1 | `sts:GetCallerIdentity` | STS `GetCallerIdentity` (2015-04-01) | 1 | `scripts/axes/ram_policy_diagnosis/sts_token.py`, triage identity step | Determine whether the presenting credential is the root account, a RAM user, or an assumed role -- the first triage question of any permission case |
| 2 | `ecs:DescribeInstances` | ECS `DescribeInstances` (2014-05-26) | 1 | triage visibility step | Verify the target instance exists in the queried region and read its actual resource-group binding (scope x context mismatch detection) |
| 3 | `ecs:DescribeInvocations` | ECS `DescribeInvocations` (2014-05-26) | 1 | `--guest-check` result polling | Read back the dispatched command's invocation status, exit code and output |
| 4 | `ecs:run-command` | ECS `RunCommand` (2014-05-26) | 2 (gated) | `--guest-check` only | Dispatch exactly ONE whitelisted observation-only diagnostic command, for OS-user-vs-RAM-user boundary checks and command-channel health |

## Minimal policy document

```json
{
  "Version": "1",
  "Statement": [
    {
      "Sid": "RamDiagnosisQueries",
      "Effect": "Allow",
      "Action": [
        "sts:GetCallerIdentity",
        "ecs:DescribeInstances",
        "ecs:DescribeInvocations"
      ],
      "Resource": "*"
    },
    {
      "Sid": "GuestBoundaryCheckGated",
      "Effect": "Allow",
      "Action": [
        "ecs:run-command"
      ],
      "Resource": "*"
    }
  ]
}
```

The first statement is the always-on footprint; every diagnosis degrades
gracefully without the second one, which is only needed for the optional
Tier-2 guest check. If the operator should not be able to dispatch guest
commands at all, omit the second statement: `--guest-check` then fails with a
NoPermission family code and the script falls back to asking the instance
owner to run the whitelisted command manually. No other action is requested.

Notes:

- `Resource: "*"` in both statements is required: STS `GetCallerIdentity` is
  account-level, the instance queries may target any region of the account,
  and the Cloud Assistant command targets whichever instance the customer
  names. Narrow the second statement to specific instance ARNs if your site
  policy demands it -- that is the stronger control for Tier 2, in addition to
  the code-level whitelist and the per-invocation `--confirm` gate.
- Do **not** attach managed "full access" policies to satisfy this list; the
  four actions above are the complete footprint.
- Action names here are concrete, and each one was verified against the
  OpenAPI contract for this build; the write-attribute entry is spelled in
  the lowercase-hyphenated form required by the platform CLI plugin-mode
  check (its PascalCase operation name is in the table above). Names that
  were only quoted
  inside support tickets (`ecs-workbench:ChatMessages`, the `oos` chain members
  such as `oos:StartExecution`, and the `bss` cost read `bss:DescribeOrderDetail`)
  are **not** requested here and are never invoked; they exist solely as
  evidence-labelled text inside `policy-templates.md`.

## When a call of THIS skill is denied (NoPermission family)

If any step exits with a NoPermission / ImplicitDeny family error, the
credential running the diagnosis is missing the mapped action. Say which
action is missing, output the matching statement from the policy above, and
have the main account attach it via the RAM console (Users -> target user ->
Add Permissions -> custom policy). The scripts already print
`[WARN] <Code>: <Message>` and degrade instead of bypassing.

## Least-privilege checklist

- Create a dedicated RAM user (or role) for this skill's credential and
  attach only the policy above (drop the Tier-2 statement unless the guest
  check is wanted).
- Prefer short-lived role credentials over long-lived keys; never share or
  paste key material into the conversation (real tickets show leaked keys as
  an attack path).
- The customer's own sub-accounts being diagnosed need **their** grants --
  designed via `references/ram-policy-diagnosis__policy-templates.md` -- not this file's set.

## Boundary this file never crosses

- None of the four actions above creates, edits, deletes, releases or restarts
  any cloud resource. The Tier-2 action executes commands, but
  `scripts/axes/ram_policy_diagnosis/ram_policy_diagnosis.py` refuses every payload outside the
  embedded observation-only whitelist and never dispatches without the
  per-invocation `--confirm` gate.
- RAM-side identities and policies (list, read, grant, revoke, delete) are
  **not** called at all: unverified and deliberately excluded from this
  build's call surface; diagnosis proceeds through decoded denials, the
  verified ECS queries above, and main-account manual console steps.
