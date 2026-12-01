---
name: alibabacloud-ecs-os-eol-guide
description: |
  Assesses the ECS operating-system version against its support lifecycle, explains software that will not install on an old OS, and compares in-place OS migration with replacing the system disk. Cloud calls stay inside the published action whitelist, and one in-guest query command runs only after the customer confirms that exact command.
  Use when choosing an OS version, checking EOL, or planning a version move.
  Triggers: "CentOS 7 end of support", "Ubuntu 16.04 EOL", "Windows Server 2012 not supported", "can I upgrade CentOS 7 to CentOS 8", "change Windows to Linux without losing data", "Alibaba Cloud Linux 2 EOL successor", "docker-ce repo 404", "console OS differs from uname -r"
  Do NOT use for disk space or inode exhaustion, resize not applying, boot or connection failure, slow disk IO, refunds, or general instance faults (use alibabacloud-ecs-diagnose).
---

# ECS operating-system version selection and EOL guide

Version 1.0 - last-verified 2026-09-19

Decides one vertical question set for an ECS instance: which operating-system
version is actually in use, where that release sits in its support lifecycle,
whether a software failure is an OS-support problem, and which change path
(in-place migration, or a fresh image on the system disk) fits the request -
with the snapshot-first checklist that must precede either.

## Capability boundary

| In scope (this skill) | Out of scope (hand off, do not diagnose here) |
|---|---|
| Lifecycle stage of a named distribution or of an instance's recorded OS label | Disk space full, inode exhaustion, too many small files -> the capacity/inode diagnosis path |
| OS-versus-software judgement from a quoted error message | Expanded disk not taking effect, partition or extend-volume work -> the disk-expansion diagnosis path |
| Migration versus system-disk replacement decision, risks, preconditions | Instance will not start, stuck mid-state, cannot connect -> `alibabacloud-ecs-diagnose` or the instance-state diagnosis path |
| Cloud label versus running-version cross-check | Slow disk IO, performance below the instance spec -> the disk IO performance diagnosis path |
| Batch OS inventory across a region | VPN, RRAS, security-group and intranet reachability; in-guest accounts and permissions -> human support channel |
| Image source, edition and ISO availability facts, stated as advisory | Driver, software and patch installation or removal; starting or stopping instances; disk formatting -> documented manual work |
| Handoff detection for the symptoms on the right | Refund, repurchase, invoice and compensation requests -> human commercial support |

Boundary rule: recognising an out-of-scope symptom **is** a deliverable. Never
answer it from general knowledge and never fail silently; print the handoff
message from the `scope` subcommand, which names the destination.

## Execution principles

- **MUST** run cloud evidence through `scripts/axes/os_eol_guide/os_eol_guide.py` only. The
  script calls a fixed action whitelist (`scripts/axes/os_eol_guide/_constants.py` ->
  `API_WHITELIST`), verified in `related_apis.yaml`. **ABSOLUTE PROHIBITION**
  on composing any other `aliyun` command by hand, on any change-class API,
  and on any command that replaces or migrates an operating system, resets or
  initialises a disk, installs or removes a patch, driver or package, starts
  or stops an instance, or touches a refund. "A command the customer will run
  later" is still a command this skill writes down only when it is
  non-mutating guidance.
- **MUST** confirm before anything reaches the instance. `guest-reading`
  dispatches exactly one published query reading, and only with `--confirm`
  set to that command verbatim. Before invoking it, state in the chat: which
  reading runs, that it only prints values, which instance it targets, and
  that nothing needs undoing. Then wait for the customer's go-ahead for
  **that one command**; a previous approval does not carry over, and a second
  reading needs its own confirmation.
- **MUST** refuse anything outside the published reading list. If the
  requested command is not one of the six in
  `references/os-eol-guide__os-version-facts.md`, do not run it and do not edit the list:
  explain that the skill's dispatch channel carries only published query
  readings, then give the command as a manual step for the customer and ask
  for the pasted output.
- **MUST NOT** assert a date, version ceiling or region rule that is not in
  `references/` or returned by a query. Facts come from the scripts' output or
  from the reference pages, never from recall. An unsupported region claim is
  the specific trap here: one cross-family refusal was observed in a single
  region (support case 0009LR7ZAD), which does **not** license a general
  "region X forbids Windows-to-Linux changes" statement. Say that availability
  follows the console image list.
- **MUST** report each value with its source field, so a console label is never
  mistaken for the running version: the scripts print
  `[from field OSNameEn]` and pair it with the guest reading when one exists.

## Prerequisites

- The `aliyun` CLI on `PATH`, already configured through its own default
  credential chain. Run `aliyun configure` outside this repository if needed.
- **MUST NOT** put an AccessKey pair, a security token or any other secret in a
  command line, a script, a file here, or a chat message. This skill has no
  credential parameter and reads no credential file; if the CLI is not
  configured, stop and ask the operator to configure it.
- Python 3.7 or newer, standard library only (`scripts/requirements.txt` lists
  no third-party dependency).
- The seven RAM actions in `references/ram-policies.md`. Nothing else is
  needed; nothing broader should be granted.

## Quick start

```bash
python3 scripts/axes/os_eol_guide/sts_token.py                      # which account is assessed
python3 scripts/axes/os_eol_guide/os_eol_guide.py lifecycle --os-text "CentOS 7.9 64 bit"
python3 scripts/axes/os_eol_guide/os_eol_guide.py assess --region-id cn-hangzhou --instance-id i-xxxxxxxx
python3 scripts/axes/os_eol_guide/os_eol_guide.py path --source-os "Windows Server 2012 R2" --target-os "Windows Server 2019" --keep-data
python3 scripts/axes/os_eol_guide/os_eol_guide.py compat --text "docker-ce repo 404 /centos/4/" --os-text "Alibaba Cloud Linux 4"
python3 scripts/axes/os_eol_guide/os_eol_guide.py inventory --region-id cn-hangzhou
```

Commands that query the cloud are executed locally in the current
environment; they need the CLI and the permissions above, nothing else.

## Workflow

1. **Classify the ask first.** With the customer's own words, run
   `python3 scripts/axes/os_eol_guide/os_eol_guide.py scope --text "<symptom>" --json`. If it
   reports an out-of-scope marker, hand off with its message and stop - do not
   run any evidence command for that symptom.
2. **Establish the version before judging it.** With the instance known, run
   `assess` (add `--with-assistant-status` when a guest reading may be needed)
   and read the `Instance identity` and `Lifecycle assessment` sections. With
   no instance - a pre-purchase question - run `lifecycle` instead and read
   `references/os-eol-guide__eol-lifecycle.md`; state that the answer is advisory and that
   the console image list decides availability.
3. **If a release name and the console label disagree**, read
   `references/os-eol-guide__os-version-facts.md` and follow its order: confirm which
   machine the session actually targets, then compare the cloud label with a
   guest reading, then point at the official calibration page. Do not claim
   either side is wrong before the first step.
4. **If software will not install or work**, read
   `references/os-eol-guide__software-os-compat-cases.md` and run
   `compat --text "<exact error>"` with the quoted error. Report the matched
   OS-support fact, the actionable options and the document. No match means no
   OS attribution: say so and hand off the remaining axis.
5. **If a change is the goal**, read `references/os-eol-guide__os-replace-vs-migrate.md` and
   run `path` with both labels and `--keep-data` when data must survive.
   Deliver the comparison, the risk list and the snapshot-first checklist.
   Before any replacement, migration or upgrade guidance is acted on, the
   customer must hold a **current** system-disk snapshot in status
   `Available`; snapshot creation happens in the customer's console
   (`https://help.aliyun.com/zh/ecs/user-guide/create-a-snapshot`), never from
   this skill. Recommend a snapshot for every data-bearing disk in the plan.
6. **Only when guest state is the missing fact**, read
   `references/os-eol-guide__os-version-facts.md`, then offer one published reading with its
   exact command, obtain the customer's confirmation for that command, and run
   `guest-reading --reading <id> --confirm "<that exact command>"`. Use
   `invocations` to check whether a Cloud Assistant step the customer already
   ran actually succeeded before accepting its result.
7. **Report** using the template below, with the STATUS and NEXT_ACTION lines
   the script printed, unchanged.

## Decision tree

```
Ask arrives
|- scope: out-of-scope marker? -- yes --> handoff message, stop
|- Need the version?
|   |- instance known --> assess (cloud label + state)
|   |       --> guest reading only if the label is not the question
|   |           (confirm first)
|   +-- no instance --> lifecycle (advisory; console image list decides)
|- Need a lifecycle verdict?
|       --> stage + milestone + official page
|           (UNKNOWN is a valid answer, never a guess)
|- Software failing?
|   |- compat matched --> OS fact + options + document
|   +-- no match     --> not an OS question -> handoff
|- Change wanted? -> path
|   |- same family  --> migration branch (compatibility check rules)
|   |- cross family --> reinstall branch; no lossless claim
|   +-- always      --> snapshot-first checklist; customer executes
+-- Report: STATUS + NEXT_ACTION
```

## Permission failure handling

- A report naming `NoPermission` or `ImplicitDeny`: read `references/`
  `ram-policies.md`, quote the single missing action, and tell the operator to
  attach only that action, then re-run the identical command. **MUST NOT**
  work around a denial by calling another API, by asking for admin rights, or
  by guessing the value the query would have returned.
- A report naming `InvalidCredential` or an unusable CLI: point at
  `aliyun configure`, then re-run `python3 scripts/axes/os_eol_guide/sts_token.py`.
- A permission the skill needs but the operator will not grant: degrade
  honestly. Ask the customer to run the published command in the guest and
  paste the output, and mark the answer as customer-supplied rather than
  verified.

## Retry, timeout and fallback limits

- Each cloud call carries its own timeout (60 seconds by default, `--timeout`
  to override). Transient failures - throttling, 5xx, timeouts - retry with
  exponential backoff and jitter, at most 3 attempts.
- A dispatched guest reading is attempted **once**, never retried: a retry
  would queue a second command inside the instance. If the result does not
  arrive within the polling window, say so and fall back to the manual path.
- Non-transient failures (parameter, permission, not-found) stop immediately
  and are reported, not retried.
- A partially failed run still produces a report: `[WARN]` lines are copied
  into the limitations section, and `STATUS: DEGRADED` names what is missing.
  **MUST NOT** fill a gap with an assumption in order to print `OK`.

## Human handoff

When a step needs a person, say what is needed and stop; do not notify anyone
on the customer's behalf, and do not invent a console screenshot path beyond
the two quoted in `references/os-eol-guide__os-replace-vs-migrate.md`. Typical handoffs: an
operator must take the snapshot and start the change, a commercial request must
be authorised by support, or a vendor matrix must be consulted about a
software version.

## Output contract

Report the script's own `Summary`, sections and findings; quote only returned
values; declare anything the script filled in itself (for example the region
taken from the instance record).

```
# OS version assessment - <instance-id or "no instance">
Account assessed : <uid label from scripts/axes/os_eol_guide/sts_token.py>
Version evidence : <label> [from field <OSNameEn|OSName|guest reading id>]
Lifecycle stage  : <SUPPORTED|MAINT|ELS|EOS|UNKNOWN> - <meaning>
                   milestone: <value or "not cached">
                   authority : <official page>
Compatibility    : <matched case ids and findings, or "no cached fact">
Change path      : <migration | replacement | undecided>
Preconditions    : <snapshot status, instance state, agent readiness>
Risk notice      : <the applicable risk lines from the path comparison>
Guidance         : <console steps for the customer to perform>
Limitations      : <[WARN] lines and unverified facts>
STATUS: <OK|DEGRADED|FAIL>
NEXT_ACTION: <single next step>
```

**MUST NOT** promise a migration outcome, quote a milestone the script did not
return, or state that a change was performed. **MUST** hand the customer the
snapshot-first checklist whenever replacement or migration guidance is given.

## Glossary

| Plain term | Precise identifier |
|---|---|
| instance ID | the `InstanceId` field returned by `ecs:DescribeInstances` (also the value passed to `--instance-id`) |
| region ID | the `RegionId` request parameter of every ECS call above |
| OS label | `OSNameEn`, falling back to `OSName`, plus `ImageId` from `ecs:DescribeInstances` |
| guest reading | one command from `GUEST_READINGS`, dispatched by `ecs:run-command` (CLI plugin mode; API `RunCommand`) and returned by `ecs:DescribeInvocations` |
| lifecycle stage | the cached `stage` value: `SUPPORTED`, `MAINT`, `ELS`, `EOS` or `UNKNOWN` |

## Observability

Every cloud call carries a per-run session id so one assessment is traceable
end to end.

- User-Agent template: `AlibabaCloud-Agent-Skills/{skill}/{session-id} skill-version/{skill-version}`, held
  verbatim in `scripts/axes/os_eol_guide/_constants.py` -> `USER_AGENT_TEMPLATE` and rendered
  per run as `AlibabaCloud-Agent-Skills/alibabacloud-ecs-os-eol-guide/<session-id>`.
- `<session-id>` is one 32-character lowercase hexadecimal value generated per
  run by `scripts/axes/os_eol_guide/_cli.py` -> `new_session_id()` (`uuid.uuid4().hex`) and
  attached to **every** CLI invocation through `--user-agent`.
- The session id is a traceability label, not a secret; it is echoed at the top
  of each report so a customer can correlate it with their own records.
- **MUST NOT** issue any cloud call that omits this User-Agent, and
  **MUST NOT** reuse a session id across separate runs.

## References

| File | Read it when |
|---|---|
| `references/os-eol-guide__eol-lifecycle.md` | asked whether a version is supported, what a stage means, or which successor to target (must read before a lifecycle answer) |
| `references/os-eol-guide__os-replace-vs-migrate.md` | asked to change, upgrade or move an OS, or about data loss (must read before path guidance) |
| `references/os-eol-guide__software-os-compat-cases.md` | a software or component fails to install or work (must read before attributing it to the OS) |
| `references/os-eol-guide__os-version-facts.md` | the console label and the running version disagree, or a guest reading is being considered |
| `references/ram-policies.md` | a permission failure occurs, or someone asks what this skill is allowed to do |
