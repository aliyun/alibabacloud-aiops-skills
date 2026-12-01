# Decision tree

The same order is enforced in code by `scripts/axes/cron_task_diagnosis/cron_diagnosis.py`, and the section names
below are the ones the report prints. The universal rule at every stage: a conclusion that
does not come from a retrieved fact is labelled as an instruction for the customer to check,
never as a finding.

One ordering fact matters more than the rest, so it is stated first: **the security gate
runs before the cloud read**, not after the reasoning. See the last section for why.

## S0 - Sufficiency gate

Entry: whatever the customer provided.

Required before any diagnosis is attempted:

1. Region of the instance.
2. One object identifier: instance id, private IP or public IP.
3. The scheduler the job belongs to (Linux cron, systemd timer, `at`, Windows Task
   Scheduler, Cloud Assistant timed command, OOS template, automatic snapshot policy,
   ECS file backup plan) or an explicit statement that the customer does not know.
4. The schedule line or its equivalent, and the wall-clock time the job was expected.
5. What "did not run" means: no record at all, a record that failed, a record that ran
   but was slow, or a record that ran with empty output.

Expected result: all five present, proceed to S1.

Fallback when anything is missing: the skill prints the minimal-information checklist and
stops. It does not emit a root cause. Guessing a region, or guessing which scheduler is
involved, is the single most common source of wrong answers in this tier.

Note on IPs: a private or public IP alone cannot be resolved to a region by a read-only
API call. Region is therefore mandatory even when an IP is supplied.

## S1 - Instance facts, read-only

Entry: region plus object identifier.

Actions: `ecs:DescribeInstances`, then `ecs:DescribeInstanceStatus`.

Expected result: exactly one instance, with its status, zone, instance type and
addresses echoed back as facts.

Fallbacks, in order:

- Empty list: report that nothing matched in that region and ask to confirm the region,
  the account and the identifier. Do not proceed on an assumption about it.
- Multiple matches: list them and ask which one; do not silently take the first.
- Denied or CLI missing: mark the cloud fact layer as unavailable and continue; the
  customer-side reasoning in S2 does not depend on it.

What S1 cannot do: it does not prove anything about processes inside the guest, and an
instance in `Stopped` state at the query moment says nothing about its state at the
historical trigger time. Both are stated as limitations.

## S2 - Time frame, schedule source and symptom state

One report section, three questions, answered in this order because a wrong answer to an
earlier one hides the answer to a later one.

### 2a. Which clock is being read

Entry: the timestamps the customer pasted, plus their own zone if they named one.

Action: convert the customer's moments and the platform's task records into one shared
scheduling reference, then compute the shift.

Expected result and its reading:

- A shift that is not a whole hour, or varies row by row: a real ordering problem worth
  investigating as a scheduler or clock fault.
- A constant whole-hour shift, especially 8, 11, 12 or 15 hours: a display artefact. The
  page rendered the record in another zone, or the instance clock drifted. This is not a
  scheduler fault, and "the task did not run" may in fact be "the task ran and you are
  reading a different clock".
- A constant shift is a hypothesis to confirm against the customer's own `date` output,
  never a verdict on its own.

Fallback: when the customer's zone is undeclared, the skill refuses to align the alarm
time with the planned time and says the comparison is not computable.

### 2b. Does the expression ever name the expected moment

Entry: the declared scheduler and its schedule line.

Actions: mechanically expand the cron fields, apply the check rules, and classify the
job's source.

Expected results, each with a different next step:

- The expression genuinely does not cover the expected day or hour. A weekday written
  only as `6`, with `7` never listed, is the recurring example.
- Both day-of-month and day-of-week are restricted. Most schedulers then fire on the
  *union* of the two sets, which is not what someone reading the line expects.
- The expression is valid but its convention is ambiguous. `0` to `6` and `1` to `7`
  differ between Vixie cron and Quartz-style engines. The skill flags the ambiguity and
  tells the customer which one to confirm against their own scheduler; it does not pick
  a winner.
- The customer's job is not a scheduler job at all but a platform-managed timed source.
  Go to the hidden-scheduled-jobs page, and to report section S5.
- The customer says no job exists and no managed source is found: route to the neighbour
  matrix instead of inventing a cause.

### 2c. What "did not run" physically was

Entry: the customer's description of what "wrong" means, plus pasted logs or event JSON.

| State | Evidence needed | Direction it points at |
| --- | --- | --- |
| `not-generated` | No record at the expected time, instance confirmed up | Scheduler not firing: service down, clock drift, expression, or the job lives elsewhere |
| `triggered-failed` | Record exists with a failure result | Inside the job: path, environment, credentials of the job itself, resource limits |
| `ran-slow` | Record exists, succeeded, duration abnormal | Resource contention; read `references/cron-task-diagnosis__io-performance-events.md` for the dimension and window questions |
| `ran-empty` | Record exists, succeeded, produced nothing | The job ran correctly against an empty input set; not a fault |
| `ran-but-harmful` | Record exists and did what was asked, coincides with an alarm | Expected behaviour meeting a spec ceiling; the fix is schedule or spec, not "stop the alarm" |
| `unknown` | None of the above distinguishable | Say so, and emit the checklist item that would discriminate them |

Merging these states is the error to avoid. A customer who says "the task did not run"
may mean any of five different physical situations, and the guidance differs for each.

An alarm that arrived with the case is interpreted here too: which dimension its reason
code names, and whether its timestamps need the 2a conversion before they mean anything.

## S3 - Facts this skill cannot obtain

Not a stage that can pass or fail. It is the list of gaps the report always prints, each
with the party that has to close it: the customer running the S4 pack, or a platform-side
check reached through a support ticket. Printing the gap is the deliverable; filling it by
inference is the failure mode this section exists to prevent.

## S4 - Customer read-only self-check pack

Selected by the declared operating system. Every command is a query, and none is executed
by this skill: the customer runs them in their own session and pastes the output back.
Until that output exists, every guest-side statement in the report stays labelled as
customer-reported, and the status stays `DEGRADED`.

## S5 - Hidden scheduled activity, and entrances

Entry: the declared task type.

When the type is unknown, all six platform-managed timed sources are listed for the
customer to rule in or out. When the type names one of them, only that source is listed.
Region-parameterised console entrances and topics follow, because a link pinned to the
wrong region shows an empty task list and reads as "my job does not exist".

Finding a source is a classification, not a conclusion: the report names it, names where it
was seen, and asks the one question that confirms or removes it.

## S6 - Re-verification

The next scheduled trigger, the same record fields, read again by the customer at minute
resolution. This skill performs no corrective action and therefore never reports that one
worked.

## S7 - Handoff

Emitted when a boundary was hit: a neighbouring symptom axis, a non-ECS object, or a
security halt. Carries the domain, the context already collected, and the customer's own
wording. Neighbour skill names are placeholders in this build; see the handoff matrix.

## The security gate, and why it runs first

Runs on every piece of text in the case, before the cloud read and before any advice: the
pasted command output, the process list, the job description, the cron expression.

Two tiers, deliberately:

- Hard indicators stop the diagnosis. An unexpected scheduled job plus one of them is
  persistence from an intrusion, not a misconfiguration. Advising removal file by file on
  a live production host risks a second outage.
- Contextual indicators only annotate. A cron daemon path, `authorized_keys`, `php-fpm`,
  `redis-server` and `ldconfig` all appear in perfectly healthy output; treating any of
  them as proof would halt most real cases incorrectly.

After a halt, output is limited to: the matched indicators and why each matters, the
handoff route, a reminder that the customer takes their own snapshot of every disk first
(billed separately), and the already-collected context so the customer does not repeat
themselves. This skill identifies; it does not clean up.

Ordering is the design. A halt that happened after `DescribeInstances` had already
produced an instance record would invite the reader to keep going: "the instance is
healthy, so the job is probably mine". Running the gate first means nothing collected
afterwards can soften it.

## Degradation behaviour, everywhere

Five cases, all handled by narrowing the claim rather than stopping:

1. Missing input: checklist instead of a conclusion.
2. Read-only call failed or denied: cloud-fact layer dropped, marked, customer-side
   reasoning continues.
3. Non-fatal error in one call: `[WARN]` line, next call proceeds.
4. Conclusion depends on guest-side or platform-internal data: `DEGRADED`, with the
   unverified part named.
5. Security indicator: no conclusion at all, handoff only.
