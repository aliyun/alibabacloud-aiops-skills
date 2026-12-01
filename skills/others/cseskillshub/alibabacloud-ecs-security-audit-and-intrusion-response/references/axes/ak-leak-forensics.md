---
name: alibabacloud-ecs-ak-leak-forensics
description: |
  Investigate a leaked or abused Alibaba Cloud ECS AccessKey with non-destructive cloud inspection and an evidence-based containment checklist plus manual guidance.
  Describe/Get APIs run automatically; inspection-only guest commands run through Cloud Assistant RunCommand only after explicit confirmation.
  Use when a customer reports a stolen or leaked AccessKey or a suspected account takeover. Triggers: leaked AccessKey, unauthorized AK calls, AK/SK exposed, a sub-account not created by me, unexpected API calls, rotate or disable a compromised key, InvalidAccessKeyId error, account locked after repeated logon attempts.
  Do NOT use for malware/webshell payload cleanup (alibabacloud-mining-attack-diagnosis), instance state faults (alibabacloud-ecs-instance-state-diagnosis), or network reachability (alibabacloud-ecs-vpc-publicnetwork-troubleshoot).
---

# Alibaba Cloud ECS AccessKey-Leak Forensics

Evidence-gathering and containment guidance for incidents where an ECS AccessKey
(AK/SK) or account credential looks leaked, abused, or the customer suspects an
account takeover. This skill turns "I got a scary security alert and do not know
what to do" into a reproducible, evidence-backed containment checklist.

This skill is **not** a fully automated responder. It is an inspector + guidance
skill (operation type RO+G). It reads cloud state, optionally runs *inspection-only*
commands inside a customer instance after confirmation, and hands every destructive
remediation step back to a human.

## Permission model (RO+G)

Three execution tiers, enforced in the scripts and described here:

1. **Automatic, non-destructive cloud inspection** — the `Describe` and `Get`
   read actions listed in the [API action whitelist](#api-action-whitelist-absolute)
   run without per-call confirmation.
2. **Gated, inspection-only guest commands** — a small fixed whitelist of
   no-side-effect commands (see [Guest command whitelist](#guest-command-whitelist-and-refusal-clause))
   is dispatched inside a customer instance through Cloud Assistant `RunCommand`.
   `RunCommand` is a write action; **one** command is dispatched per call, and the
   caller must pass an explicit confirmation flag after the agent has told the user
   *what* will run, its blast radius, and that it is non-mutating.
3. **Manual guidance only** — anything destructive is never executed by this skill.

This skill deliberately uses a write action (`ecs:run-command`), so it does **not**
declare itself a non-mutating-only responder. All destructive capability is
degraded to human steps.

## ABSOLUTE PROHIBITION

The skill MUST NOT generate, assemble, or execute any mutating cloud action or
destructive guest operation, including "run this yourself" commands wrapped in an
auto-invocation. In particular it never:

- disables or deletes an AccessKey, or creates/rotates one on the customer's behalf;
- lists/deletes RAM users, users groups, or attached policies;
- changes, tightens, or reverts security-group rules;
- stops, restarts, resets, redeploys, or re-initializes an instance;
- rolls back a snapshot, or deletes/isolates/quarantines files;
- kills processes or runs a virus scan / one-click isolation;
- lifts a high-risk-operation restriction or handles billing/disputes.

For each of the above the skill outputs precise console paths and a handoff script
instead. Snapshot-before-remediation is also guidance: the customer creates the
snapshot in the console (see [references/ak-leak-forensics__ak-leak-playbook.md](references/ak-leak-forensics__ak-leak-playbook.md)).

## API action whitelist (absolute)

Only these cloud actions may be called. Anything else is refused by the scripts.

| product | action | mode | purpose |
|---|---|---|---|
| sts | `GetCallerIdentity` | read (auto) | confirm which account/RAM user the current credential belongs to |
| ecs | `DescribeInstances` | read (auto) | inventory affected instances + bound security groups |
| ecs | `DescribeInstancesFullStatus` | read (auto) | scheduled/expiry/lock events, to separate "compromised" from "expired & released" misreads |
| ecs | `DescribeCloudAssistantStatus` | read (auto) | readiness preflight before dispatching any guest command |
| ecs | `DescribeInvocations` | read (auto) | Cloud Assistant execution history — did a leaked AK remotely run commands, on which instances |
| ecs | `RunCommand` | write (gated) | dispatch ONE whitelisted inspection-only guest command, only after confirmation |

`DescribeInvocations` only returns historical Cloud Assistant records; it is not a
live process/log reader. There is no cloud inspection API for login logs, running
processes, or crontab contents — those require human steps or the customer pasting
readings (see [references/ak-leak-forensics__handoff-matrix.md](references/ak-leak-forensics__handoff-matrix.md)).

## Guest command whitelist and refusal clause

Whitelisted inspection-only commands (no side effects, one command per call):

- Linux: `df -h`, `df -i`, `du`, `findmnt`, `lsof +L1`, `stat`, `ls`, `wc -l`
- Windows: `Get-Volume`, `Get-PSDrive`, `Get-ChildItem` (listing only), `fsutil`
  (read subcommands only)

For this credential-leak tier the useful set is mostly `stat` / `ls` / `wc -l`
(file timelines and existence checks on persistence paths such as `/tmp` and
`/etc` cron config). Capacity commands are used only incidentally.

**Refusal clause:** any command that is not exactly a whitelisted one is **not
executed** — the skill prints the manual-guidance form instead. Notably the
following are NOT allowed and are degraded to human/customer-pasted readings:
`last`, `lastb`, `cat`/`grep` on `/var/log/secure`, `journalctl`, `crontab -l`,
reading `/etc/crontab`, and Windows `Get-WinEvent`. Chained commands, redirection,
and shell metacharacters are rejected.

## Inputs

- `--region` (required): e.g. `cn-hangzhou`.
- `--instance-id` (optional, repeatable): otherwise all instances in the region are
  inventoried first.
- `--alert-text` (optional): raw alert text; AK prefixes, caller IP, abnormal
  category, RAM user, and time window are parsed and shown masked.
- `--command` + `--os-type` + `--instance-id` + `--confirm`: only for the gated
  `run-command` subcommand.

## Workflow

1. `identity` — resolve the calling credential (STS `GetCallerIdentity`).
2. `instances` / `full-status` — inventory affected instances, bound security
   groups, and scheduled/lock events.
3. `invocations` — pull Cloud Assistant history to check whether a leaked AK ran
   remote commands and on which instances; compare against the alert IP/time window.
4. If host-side compromise signals exist, keep this skill on the *credential axis*:
   produce the containment + evidence checklist and **hand off** payload cleanup.
5. Only if the customer needs in-guest file evidence, `assistant-status` preflight,
   then `run-command` a single whitelisted inspection command after confirmation.
6. Emit the report with `STATUS` and `NEXT_ACTION`.

Decision-tree and triage logic are documented in
[references/ak-leak-forensics__ak-leak-playbook.md](references/ak-leak-forensics__ak-leak-playbook.md) and
[references/ak-leak-forensics__alert-triage.md](references/ak-leak-forensics__alert-triage.md).

## Usage

All work goes through the single entry script; never hand-assemble `aliyun` calls.

```
python scripts/axes/ak_leak_forensics/ak_leak_forensics.py identity
python scripts/axes/ak_leak_forensics/ak_leak_forensics.py instances   --region cn-hangzhou
python scripts/axes/ak_leak_forensics/ak_leak_forensics.py full-status --region cn-hangzhou
python scripts/axes/ak_leak_forensics/ak_leak_forensics.py invocations --region cn-hangzhou
python scripts/axes/ak_leak_forensics/ak_leak_forensics.py report      --region cn-hangzhou
python scripts/axes/ak_leak_forensics/ak_leak_forensics.py check-command --os-type linux --command "ls -la /tmp"
python scripts/axes/ak_leak_forensics/ak_leak_forensics.py run-command --region cn-hangzhou \
  --instance-id i-example00000001 --os-type linux --command "stat /tmp" --confirm
```

## Observability

Every cloud call attaches a per-run user agent so the traffic is attributable to
this skill. Each process run generates one 32-character hex `session_id`
(`uuid.uuid4().hex`) and appends `--user-agent` in the template:

```
AlibabaCloud-Agent-Skills/{skill}/{session-id} skill-version/{skill-version}
```

For this skill `{skill}` is `alibabacloud-ecs-ak-leak-forensics`, so a call carries:

```
AlibabaCloud-Agent-Skills/alibabacloud-ecs-ak-leak-forensics/<session-id>
```

The agent, session id, and the CLI wrapper live in
`scripts/axes/ak_leak_forensics/_cli.py` / `scripts/axes/ak_leak_forensics/_constants.py`.

## Authentication failures

When a call is denied, the scripts report the missing action as a `NoPermission`
(or `ImplicitDeny`) outcome and print the minimal policy fragment for that single
action, then guide the operator to configure the default credential chain with
`aliyun configure`. The skill uses only the default credential chain: it never
reads, prints, passes, or asks for an AccessKey Secret or security token. See
[references/ram-policies.md](references/ram-policies.md).

## Data handling and masking

AccessKey ids, RAM user names, phone numbers, and account ids are shown masked in
every console/log output (for example an AK id is reduced to a short prefix and a
trailing fragment). No real credential value is ever emitted. Placeholder instance
ids such as `i-example00000001` are illustrative only.

## Output contract

Every subcommand ends with a machine-parseable status:

```
STATUS: OK | DEGRADED | FAIL
NEXT_ACTION: none | configure_credentials | grant_ram_action | confirm_guest_command | handoff:<target> | manual:<step>
```

`DEGRADED` is used when Cloud Assistant is not ready, a read call failed but partial
evidence exists, or the needed data can only be obtained by a human. The final
answer to the customer restates the script `STATUS` verbatim, cites only real
returned fields, declares any auto-filled parameter (region / identity), and gives
evidence-based recommendations as manual guidance — never as an applied change.
