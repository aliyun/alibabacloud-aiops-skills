# Disk performance limit events and the five-state classification

Two pieces of reasoning share this page because in this tier they arrive together: an
event that says the instance reached a storage performance limit, at almost the same time,
every day. The event looks like a fault report. It usually is not.

## The event

Observed in customer-pasted alarm JSON:

- Event type: `StoragePerformanceReachLimit`
- Event name: `Instance:StoragePerformanceReachLimit:Executed`
- A reason field naming the dimension that saturated, for example `SysDiskIOPS`

These strings come from ticket evidence in this tier. Treat them as the shape to look for,
and read the customer's actual payload rather than assuming the fields: an alarm JSON that
has no reason code cannot be attributed to a dimension.

Timestamps in that JSON are among the fields the skill parses as UTC-ish
(`publishTime`, `executeStartTime`, `executeFinishTime`, `timeFirstBeat`). They must go
through the timezone normalisation before being compared with anything the customer reads
off a console page or a log file.

## The dimension trap

A single disk specification has two independent performance ceilings:

1. **IOPS** - operations per second.
2. **Throughput** - megabytes per second.

They saturate at different workload shapes. Many small random reads saturate IOPS while
throughput sits far below its ceiling; one large sequential read saturates throughput while
IOPS looks idle.

The consequence, and the reason this page exists: a customer who was told "the alarm is not
accurate" had often gone and looked only at the IOPS curve. If the alarm's reason code names
the *other* dimension, the chart they read cannot refute it. Before agreeing or disagreeing
with an alarm:

- read the reason code to find which dimension the platform says saturated,
- then look at the matching metric, not the convenient one.

Official wording for the limits per disk class and per instance class is at
`https://help.aliyun.com/zh/ecs/user-guide/block-storage-performance` (copied from ticket
evidence, **not re-verified in this build**). This page deliberately does not restate any
number. Quoting a limit that belongs to a different disk class, or to the instance ceiling
rather than the disk ceiling, is the most damaging thing an answer in this tier can do; the
skill therefore points at the topic and asks the customer to read their own disk class.

## The window trap

Monitoring renders an average over its sampling window. A burst that saturates the limit for
a few seconds inside a one-minute or five-minute window appears as a modest bump on the
chart. So "my chart never reaches the limit" is compatible with "the limit was reached
repeatedly and briefly".

That is why the event, not the chart, is the primary evidence, and why the alarm is not
"wrong" merely because the chart looks tame.

## Why a scheduled job produces exactly this shape

A daily job that re-reads a large file set - a backup, an anti-ransomware incremental pass,
an integrity scan, a log compaction - generates a short, very read-heavy burst at a fixed
time. That is the textbook case for this event: the scheduled job behaved correctly, and the
disk's specification is what ran out.

The correct framing of the fix, in the customer's decision space, is one of:

- move the window,
- reduce the amount read per run (for example make the incremental pass actually
  incremental),
- raise the disk's performance ceiling, which is a specification change and a billing
  decision,
- or accept the event as expected behaviour.

Which of those applies is the customer's call. This skill identifies the coincidence and the
dimension, and states that the spec ceiling comparison must be read from the official topic
for the customer's own disk class.

## The five states, applied to this case

`ran-but-harmful` is the state that fits: the record exists, the job did what it was asked
to do, and it coincided with a resource alarm. Distinguishing it from the other states
changes the advice completely:

| State | Evidence at the trigger time | Advice direction |
| --- | --- | --- |
| `not-generated` | no record at all | Scheduler did not fire: service, clock, expression, or the job lives elsewhere |
| `triggered-failed` | record with a failure result | Look inside the job: paths, environment, its own credentials, limits it hit |
| `ran-slow` | record succeeded, duration abnormal | Contention; confirm the dimension and the window as above |
| `ran-empty` | record succeeded, output empty | Correct behaviour against an empty input set; not a fault |
| `ran-but-harmful` | record succeeded and matches the alarm | Schedule or specification, not "switch the alarm off" |

Collapsing `ran-but-harmful` into `ran-slow`, or into "the alarm is false", is the specific
error this tier's tickets show.

## What must be labelled unverified here

- Whether the saturated resource is truly what the customer's job caused. Coincidence of
  time is evidence, not proof; another timed source may own that window.
- Which process issued the load. Naming it needs per-process history that was recorded
  beforehand. Without it, the report says "attribution not available" rather than naming
  the obvious suspect.
- Whether the event reflects the real ceiling for the customer's disk class. That needs the
  official topic plus their disk class, read by the customer or confirmed by a platform-side
  check.
