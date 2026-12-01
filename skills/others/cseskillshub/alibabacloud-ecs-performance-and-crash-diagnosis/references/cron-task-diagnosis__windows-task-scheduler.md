# Windows Task Scheduler: why a task appears never to have run

The Windows half of this tier behaves like the Linux half in shape and differently in
mechanism. The classification, the timezone question and the five symptom states are the
same. What differs is where the evidence lives and which settings produce a silent miss.

This page describes what to look for in the customer's own `schtasks` output. It states no
field semantics as authority: the verbose list form prints the fields, the customer reads
them, and the skill reasons about what is printed.

## Always start from the verbose list form

```
schtasks /query /v /fo LIST
```

The default query output omits the fields that decide the diagnosis. `Last Result` in
particular is the single value that separates "the task never started" from "the task
started and failed". Any reasoning built on the non-verbose output is built on the wrong
evidence, so the guidance to the customer starts here.

Read out, per task of interest:

- `Last Run Time` - when it last started.
- `Last Result` - how it ended.
- `Status` - whether it is *still* running.
- The "Run only when..." conditions, and the overlap / "do not start a new instance"
  setting.

## The four Windows shapes of "it did not run"

### 1. `Last Run Time` is old, `Last Result` is present

The trigger fired long ago and nothing has fired since. That is a schedule-coverage
question, not a failure: expand the trigger the way the cron checklist expands an
expression, and check whether the expected day is in the trigger set at all.

### 2. `Last Run Time` is empty or absent

No trigger has fired. Candidates, in the order that is cheap to test:

- The task is disabled.
- The condition ("start only if the computer is on AC power", "start only if running with
  the specified user") is unmet, which on a server is not always obvious.
- The clock moved. A restored or re-imaged host, or a domain time-sync problem, shifts the
  scheduler's notion of "next". `w32tm /query /status` and the boot time answer this.
- The task was recreated or edited after the missed window, so its history belongs to the
  old definition.

### 3. `Status` is Running, well past the scheduled duration

The classic silent-miss generator. The first instance never exited, and the overlap policy
then refuses every subsequent start. The customer sees "it stopped running on 12 March" and
the actual fact is "the 12 March instance is still running". This is the `not-generated`
symptom produced by a `ran-slow`-style root cause, which is exactly why the state
classification matters.

The advice is not "kill it". The advice is: identify what the running instance is waiting
on, and let the customer decide. Terminating a long-running task on a production host is
their call, and this skill does not perform it.

### 4. `Last Result` is non-zero

The task ran and failed. `Last Result` values in Task Scheduler are task-status values, not
Win32 error codes, and the same numeric value means different things in the two spaces. Read
the value against the customer's own documentation; the skill reports the value and does not
assign a meaning it has not verified. Common direction, stated as direction only:

- An "access denied" shaped value: the stored account for the task, or its privilege.
- A "task terminated" shaped value: a timeout, or the machine shutting down.
- A "not found" or one of the `0x8007...` shaped values: the target path, or something the
  action depends on.

None of these is a verdict without the value itself, the action's target and the account the
task runs as.

## Timezone and clock questions, Windows flavour

- Compare `Last Run Time` against the guest's own clock, established with `date`-equivalent
  output, before comparing it against a console page. Console task records use the
  scheduling reference; a constant whole-hour difference between the two is a rendering
  question, not a scheduler fault.
- The instance being stopped, rebooted, or migrated across the trigger time explains a miss
  with no scheduler involvement at all. `systeminfo | find "System Boot Time"` covers this,
  and it costs one command.
- Recurring tasks created while the host was in a different timezone keep their original
  wall-clock anchor. Ask when the task was created and whether the timezone changed since.

## Where a Windows job is not a Task Scheduler job

Before concluding that no scheduled mechanism exists on a Windows host, check the same
alternatives the Linux side checks: a service with its own internal timer, the operating
system's automatic update window, SQL Agent jobs, and the platform-managed timed sources
listed in the hidden-jobs page. "No Task Scheduler entry" only means no *Task Scheduler*
entry.

## Boundary

The skill prints these commands and reasons about the pasted output. It never runs them,
never connects to the instance, and never asks for credentials. If the answer requires
inspecting the guest directly, that is the customer's own session, or the platform
authorisation flow the customer decides on - not something this skill performs or asks
for.
