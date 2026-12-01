---
name: alibabacloud-ecs-cron-task-diagnosis
description: |
  Read-only diagnosis and manual guidance for scheduled jobs that did not run on Alibaba Cloud ECS.
  Reads instance facts with DescribeInstances and DescribeInstanceStatus, normalizes timezone and Cron expression mismatches, separates a job that produced no record from one that ran and failed, and hands off security or neighbouring-domain cases.
  Use when a timed or recurring job misbehaves. Triggers:
  - crontab entry did not run
  - cron job not executing on schedule
  - scheduled task failed to run
  - systemd timer not triggering backup
  - Windows scheduled task did not start
  - automatic snapshot policy not running
  - OOS timed task did not trigger
  - StoragePerformanceReachLimit at the same time every day
  - SysDiskIOPS alarm every night
  Do NOT use for: SSH or RDP login failures, cloud disk capacity cleanup, intrusion cleanup, or disk-class selection.
---

# Alibaba Cloud ECS scheduled task diagnosis

## What this skill is

A scheduled job on an ECS instance did not behave as expected. This skill establishes what
is verifiable with two read-only API calls, normalises the timestamps and the schedule
expression so the customer and the platform are talking about the same moment, classifies
the symptom into one of five states, and then hands the human a decision they can act on.

It never acts. It has no path into the instance and no write permission, so every
in-guest step is printed as an instruction for the customer to run in their own session and
paste back.

## ABSOLUTE PROHIBITION

This is the contract, and it is enforced by the code as well as by this page:

- Do not execute any command inside the customer's instance, by any route.
- Do not call any API that changes state. The complete cloud surface is
  `ecs:DescribeInstances` and `ecs:DescribeInstanceStatus`, plus `sts:GetCallerIdentity` for
  the identity preflight. Nothing else is reachable, and `related_apis.yaml` lists nothing
  else.
- Do not act on the customer's behalf: no snapshot created for them, no job removed, no
  schedule corrected, no service restarted, no cleanup performed.
- Do not ask for a root password, an AccessKey id, an AccessKey secret or a security token,
  and do not accept one if offered. Credentials come only from the standard default
  credential chain, configured outside this skill.
- Do not recommend downloading and running any binary on the host.
- Do not state a cause that was not derived from a retrieved fact or from output the
  customer pasted. Where the evidence cannot reach, say what is missing instead.
- Do not clean up a suspected intrusion. See the security gate below: this skill identifies
  and stops.

If direct inspection of the guest is genuinely required, that goes through the ticket
authorisation flow, which the customer decides on. This skill neither requests it nor
performs it.

## Inputs required before any conclusion

Five items. If any is missing, the skill prints this checklist and stops rather than
guessing:

1. Instance id, or the private or public IP **together with the RegionId**. These APIs are
   region-scoped and a bare IP cannot be resolved to a region, so region is mandatory.
2. Which kind of scheduled job: crontab line, systemd timer, `at` job, Windows scheduled
   task, OOS template, automatic snapshot policy, file backup plan, Cloud Assistant timed
   command, or "not sure".
3. The expected trigger time exactly as the customer reads it, plus the timezone of the
   clock they are reading from.
4. What was actually observed, as one of: no record produced, record produced and failed,
   ran but took an abnormal time, ran but produced nothing.
5. The schedule line or expression pasted from the configuration screen, not paraphrased.

## How to run

One entry point, no arguments required to start, relative paths only:

```
python3 scripts/axes/cron_task_diagnosis/cron_diagnosis.py \
  --region-id <region-id> \
  --instance-id <instance-id> \
  --task-type linux-cron \
  --symptom not-generated \
  --expected-trigger-time "2026-08-17 13:36" \
  --customer-timezone "UTC-7" \
  --cron-expression "36 13 * * 6" \
  --problem-description "<the customer's own words>"
```

Further flags, all optional: `--private-ip`, `--public-ip`, `--zone-id`, `--observed-at`,
`--event-json`, `--event-json-file`, `--self-check-text`, `--self-check-file`,
`--record-count`, `--duration-seconds`, `--result-amount`, `--os linux|windows`,
`--match-window-minutes`, `--offline`, `--format text|json`, `--timeout`.

The identity preflight is separate and read-only:

```
python3 scripts/axes/cron_task_diagnosis/sts_token.py
```

Requires the Alibaba Cloud CLI on `PATH` and a configured default credential chain. No
third-party Python dependency: see `scripts/requirements.txt`.

## Diagnosis sequence

The security gate runs first, before any cloud read. The numbered rows are the sections the
report prints, in the order it prints them. Each row lists its entry, the object it checks,
the expected result and the fallback.

| Stage | Entry | Object checked | Expected result | Fallback |
| --- | --- | --- | --- | --- |
| Security gate | every piece of pasted text | the two indicator tiers | no hard match, continue | hard match: halt before any cloud read, emit the handoff only, advise the customer to take their own snapshot first |
| S0 inputs | raw request | the five inputs above | all present, proceed | print the checklist, emit no root cause |
| S1 cloud facts | region + identifier | `DescribeInstances`, then `DescribeInstanceStatus` | exactly one instance with status, zone, type, addresses | empty: confirm region, account, identifier before anything else; multiple: ask which; denied or CLI absent: drop the cloud layer, mark it, continue |
| S2 time, schedule, symptom | pasted timestamps, expression, alarm text | customer clock against the scheduling reference; the expanded expression; one of `not-generated`, `triggered-failed`, `ran-slow`, `ran-empty`, `ran-but-harmful` | one shared time frame, the days the expression can fire on, and a state that fixes the direction of the advice | a constant whole-hour shift (8, 11, 12, 15) is a display or drift artefact, a hypothesis until the customer's own `date` output is in evidence; ambiguous weekday numbering between engines is flagged and assigned a check, never resolved by assertion; indistinguishable state: report `unknown` and name the one observation that separates them |
| S3 unobtainable facts | the reasoning above | what no read API here can reach | a named gap, with who has to supply it | never a guess standing in for the gap |
| S4 self-check pack | declared OS | the read-only command list | commands the customer runs in their own session and pastes back | a whole log archive is refused: quote the lines covering the trigger minute only |
| S5 hidden sources | declared task type | the six platform-managed timed sources, then region-parameterised entrances | each source ruled in or out | none found and no job of the customer's own: route out, do not invent a cause |
| S6 re-verification | the next trigger time | the same record fields, re-read | a comparison the customer performs | this skill never claims that a fix worked |
| S7 handoff | a boundary hit | the neighbour matrix | the domain, plus the context already collected | never a guessed skill name |

Full reasoning: `references/cron-task-diagnosis__decision-tree.md`.

## Output contract

Every run ends with the same two machine-readable lines, and the agent must not paraphrase
them away:

```
STATUS: OK | DEGRADED | FAIL
NEXT_ACTION: <one concrete step, with the actor named>
```

- `OK` - the read-only pass succeeded and the conclusion rests on retrieved facts.
- `DEGRADED` - a conclusion depends on customer-reported or platform-internal data this
  skill cannot reach. This is the expected status for most guest-side statements, and it is
  not a failure.
- `FAIL` - nothing usable was collected; the output is the checklist, not a cause.

Exit code `0` on `OK`, `2` otherwise, including a security halt. Guidance is emitted as
steps a human performs: entry point, object, expected result, fallback.

## Observability

A session id, 32 hex characters, is generated per run and attached to **every** CLI
invocation using the User-Agent template:

```
--user-agent AlibabaCloud-Agent-Skills/{skill}/{session_id} skill-version/{skill-version}
```

where `{skill}` resolves to this skill's name (`alibabacloud-ecs-cron-task-diagnosis`)
and `{session_id}` to the 32-char hex value of the current run.

The value is echoed in the report header so a support engineer can tie a call trace to one
answer. No credential, token or signature is ever printed: outbound text passes through
redaction rules first, which is a mitigation and not a substitute for never pasting a key.

## Permissions

Read-only. The exact actions, a minimum custom policy, the placeholder-scoped `Resource`
form, and how a denial is read (`NoPermission`, `ImplicitDeny`) are in
`references/ram-policies.md`. There is no wildcard grant and no state-changing action in
this package.

## Three hard gates

1. **Risk disclosure.** Before any change is suggested, the output names the blast radius
   and the recovery path. The customer takes their own snapshot of every disk first, and
   that snapshot is billed separately. Restarting a service, editing a schedule or removing
   a job is the customer's decision, on their production host, made by them.
2. **No self-certification.** This skill never reports that a fix worked, that a job is now
   healthy, or that an issue is resolved. Verification is a re-read of the record list,
   performed by the customer, at minute resolution against the next scheduled trigger. The
   only claims this package makes about the future are the ones it states as checks.
3. **Security circuit breaker.** An unexpected scheduled job plus one of the hard
   indicators is persistence, not a misconfiguration. The diagnosis stops there, before the
   cloud read, and the output is limited to the indicators, the route, the snapshot advice
   and the collected context. Advisory signs are annotated and never halt a case on their
   own. Details: `references/cron-task-diagnosis__security-indicators-and-handoff.md`.

## Evidence discipline

- Conclusions cite retrieved output or pasted text. Anything else is phrased as a check for
  the customer or a platform-side verification, and is tagged `needs-verification`.
- No invented values: no fabricated error codes, no quoted performance numbers, no asserted
  log paths, no claimed instance state at a past moment.
- Official help topics and console links are parameterised by region or instance, because a
  hard-coded region in a pasted URL sends a customer to the wrong estate. Every URL in this
  package was copied from ticket evidence and was **not re-verified in this build**; open it
  before quoting it.
- Neighbouring skill names are placeholders. `references/cron-task-diagnosis__handoff-matrix.md` explains why and
  forbids inventing one at answer time.

## References

| File | Read it when |
| --- | --- |
| `references/cron-task-diagnosis__decision-tree.md` | you need the reasoning behind the security gate and S0 to S7, and the five degradation behaviours |
| `references/cron-task-diagnosis__timezone-and-cron-checklist.md` | timestamps disagree, or a schedule line needs expanding |
| `references/cron-task-diagnosis__hidden-scheduled-jobs.md` | "I never configured any scheduled task" |
| `references/cron-task-diagnosis__customer-selfcheck-commands.md` | you need the read-only pack to send to the customer |
| `references/cron-task-diagnosis__io-performance-events.md` | a daily alarm names a storage performance limit |
| `references/cron-task-diagnosis__windows-task-scheduler.md` | the host is Windows and the task "never ran" |
| `references/cron-task-diagnosis__security-indicators-and-handoff.md` | a process or job in the pasted text looks foreign |
| `references/cron-task-diagnosis__handoff-matrix.md` | the case belongs to another product |
| `references/cron-task-diagnosis__api-readonly-context.md` | you need the exact API surface and the exclusion list |
| `references/ram-policies.md` | the account owner asks what to grant |
