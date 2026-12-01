# Timezone and Cron expression checklist

Two separate questions, frequently confused in this tier. The first is *when did the
platform record that the job ran*. The second is *does the schedule line ever name the
moment the customer expects*. Answer them in that order, because a wrong answer to the
first one hides the answer to the second.

Field semantics for Cloud Assistant timed commands are documented officially at
`https://help.aliyun.com/zh/ecs/user-guide/cron-expressions.md`. This page does not
restate that table as authority; it lists the reading order and the traps that ticket
evidence in this tier actually showed. The topic was copied from ticket evidence and its
reachability and wording were **not re-verified in this build** - open it before quoting
a field meaning to a customer.

## Part 1 - Which clock is being read

Alibaba Cloud console pages do not all render task timestamps in the same zone. A task
 record, a CloudMonitor chart and the guest's own syslog can therefore disagree by a
 constant offset while all three are correct.

Step 1. Establish the guest's own wall clock. Ask the customer to run, inside the
instance, `date '+%F %T %Z %z'` and `timedatectl status`, and to paste both. Everything
else is anchored to this.

Step 2. Establish the zone the console page is using. Read the page header or the column
title, not the numbers. Where the page does not say, treat the record as being in the
scheduling reference used by console task records (UTC+8) and label that assumption as
unverified in the report.

Step 3. Compute the difference between the customer's expected local moment and the
record, expressed in hours.

Step 4. Interpret the size of the difference:

| Observed shift | Most likely reading | What to do next |
| --- | --- | --- |
| Not a whole number of hours, or different row by row | Real ordering problem in the scheduler or the clock | Go to step 5 on clock drift |
| Exactly 8 hours | A page rendering the record in UTC while the customer reads local UTC+8, or the reverse | Confirm the page's zone; usually no fault |
| 11, 12 or 15 hours | A customer locality offset applied to a UTC record, or genuine guest clock drift | Compare with `timedatectl`; drift and rendering look identical until that is pasted |
| A few seconds to a few minutes | Clock drift, or NTP not synchronised | Check the time source and last successful sync |

A constant whole-hour shift is a **hypothesis**, not a verdict. It only becomes a
conclusion after the customer's own `date` output is in evidence.

Step 5. Clock drift checks. Ask for the NTP synchronisation state and the last successful
sync. A guest whose clock drifted will fire the job at a real time the customer does not
observe, which reads as "it ran late" or "it never ran at the right minute". Instance
sleep, restore from an image, and a paused host all move the guest clock; the fix is
synchronisation, not the schedule line.

Step 6. Where the customer's zone is undeclared, do not align an alarm timestamp with a
planned timestamp at all. Say that the comparison is not computable and ask for the zone.
A silent assumption here is the most common way a wrong root cause gets produced.

## Part 2 - Does the expression ever name the moment

Step 1. Confirm the scheduler before expanding anything. Linux Vixie cron, systemd
timers, Windows Task Scheduler and the platform's managed timed commands do not share one
expression syntax. An expansion performed against the wrong engine is worthless.

Step 2. Expand the fields one by one against the expected moment, and write out the
matching set explicitly. Reading a five-field line as prose is where mistakes survive.

Step 3. Check the five recurring patterns:

1. **Weekday coverage.** A weekday field that omits the day in question. The classic case
   is Saturday written only as `6` with `7` never listed, or the reverse.
2. **Day-of-month and day-of-week both restricted.** Most schedulers then fire on the
   *union* of the two sets, so a line that looks like "the 3rd and on Mondays" behaves as
   "the 3rd, or any Monday". Confirm the union behaviour for the customer's specific
   engine before stating it; it is a documented convention, not something this skill
   verifies per host.
3. **Steps and ranges that skip.** `*/2` in the hour field, or a range that ends before
   the expected hour, silently removes whole days.
4. **A timezone field set to an unusual region**, in schedulers that have one. Then the
   wall-clock time is not the one the customer intended, and Part 1 will show up as a
   constant shift.
5. **A command written with a relative path or an unexpanded variable.** Interactive
   shells and non-interactive schedulers have different working directories and `PATH`.
   This produces a job that exists, fires, and fails - state `triggered-failed`, not
   `not-generated`.

Step 4. Where the numeric convention is genuinely ambiguous between engines - `0` to `6`
versus `1` to `7` for Sunday and Saturday, and whether both are accepted - say the
convention is unresolved and name what the customer should check to resolve it. Do not
pick a winner and present it as fact.

Step 5. Report the expansion result as a statement about the line, not about the host:
"this line does not include Saturdays under the numbering used here", together with the
command that would confirm the numbering on their scheduler.

## What this skill cannot settle from outside

- Whether the guest cron daemon was actually running at the trigger time. Needs the
  customer's own service state.
- Whether a script that ran did so with the intended environment. Needs the customer's
  own log of `PATH`, working directory and user.
- Whether the platform's own managed trigger fired. That needs a platform-side check; the
  report says so instead of attributing it.
