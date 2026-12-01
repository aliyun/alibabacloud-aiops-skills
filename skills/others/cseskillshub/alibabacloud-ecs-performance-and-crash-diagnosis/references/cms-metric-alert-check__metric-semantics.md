# Metric semantics: why an alarm value and an in-guest view disagree

This is the reasoning the skill applies when the customer says the number is
wrong. It is not a claim that the metric is wrong; in this tier's tickets the
disagreement was almost always an accounting or granularity difference.

## 1. Aggregation window and statistic

`DescribeMetricLast` returns the last point per dimension, and each point covers
an aggregation period. Two consequences that explain most "false alarm" reports:

- A short spike inside a period can set the reported value for that whole period
  when the statistic is Maximum, while a later average-based view of the same
  minute looks calm.
- Which statistic applies belongs to the alarm rule. No verified action in this
  tier reads alarm rules, so the statistic is confirmed by the customer from the
  rule in the console - it is never inferred here from the curve shape.

State the window you queried, the period returned, and the timestamp of the
latest point. Then the comparison is reproducible instead of anecdotal.

## 2. CPU: iowait accounting

CloudMonitor's total CPU usage includes I/O wait. An interactive per-process CPU
view (`top` and friends) does not attribute uninterruptible I/O-waiting processes
the same way, and offers no single column for "wait". So "alarm says 99%, top
says 20%" is consistent with a real I/O stall: the load is in the metric and
invisible in that view.

What this skill can do with that: query the CPU metric, and query the disk read
and write metrics for the same window. If the disk metrics move together with
the CPU points, the alarm is explained by I/O, not by a collection failure. The
skill says the correlation, names the two metric readings, and hands the
process-level attribution to the resource bottleneck tier, because the commands
that would identify a process are outside this skill's accepted list.

There is no verified switch that makes CloudMonitor count only user-state CPU.
Do not promise one.

## 3. Granularity follows the requested window

The narrower the window, the finer the returned series. A wide window aggregates,
which flattens peaks: the same event can be an alarm at 15-minute granularity
and invisible at a coarser one. When the customer says "the chart never went
that high", re-query the alarm's own minutes rather than arguing from the chart.

## 4. Disk ceiling alarms

A "BPS exceeds the upper limit" or "IOPS exceeds the upper limit" alarm reports
throttling at the performance limit of the disk or of the instance type's
storage path. It is not a hardware-fault signal, and it is not a metric error.

Two things must both be true before this skill says "the alarm is consistent with
the limit":

1. the reading, from the metric, at the alarm's timestamp;
2. the limit, from the fields the `DescribeInstanceTypes` response actually
   returns for that instance type.

The script does not hard-code ceiling field names: the contract of this tier did
not publish them. It scans the returned object for keys whose names indicate a
performance ceiling (IOPS, BPS, bandwidth, throughput, disk, storage) and
prints what it found. If nothing matches, it prints that the limit could not be
established from this identity and asks for the value from the console. Never
quote a limit from memory.

Because an instance-type ceiling can be lower than the sum of the attached
disks' own limits, "which disk is it" often needs a second fact: the device to
mount point mapping. That is the gated `findmnt` and `df -h` step, and it is the
question the tickets in this tier left unanswered.

## 5. Which metrics need the plug-in

Host-level operating-system metrics (memory, disk usage, inode, per-process
attribution) are produced by the CloudMonitor agent inside the guest. Basic
metrics taken from the hypervisor side, such as CPU and network rate, do not
depend on it. So "memory has no data while CPU has data" points at the agent,
not at the platform.

The precise list of which metric belongs to which collection path is the
CloudMonitor metric reference, and it is not part of the verified contract of
this tier. Use the split above to route, and confirm the metric's own requirement
in the official metric list before telling the customer their agent is the
problem - the console page for that metric names its source.

## 6. Namespace and metric names are not verified here

The contract of this tier published the required parameter *names* of
`DescribeMetricLast` (`Namespace`, `MetricName`) but not their legal values. The
candidate pairs in the script are conveniences; any report line built from a
candidate is labelled unverified.

Before treating an empty result as a finding, get the pair from the customer or
from the CloudMonitor metric list. `acs_ecs_dashboard` and a plausible metric
name producing an empty response is equally consistent with a wrong name, a
wrong region, and a genuine collection gap - all three are separated in
`no-data-runbook.md`, in that order.

## 7. Retention: unresolved, so not asserted

Some tickets in this tier were told "basic monitoring is kept for 3 months". The
same ticket contains the customer contradicting that figure with a working query
for an older month, and the case then closed unresolved because the instance was
not under the account that opened the ticket.

Consequently this skill does **not** assert a retention period. For an old window
with no points it states the two possibilities it can actually separate - the
window may be outside what the console keeps, or the metric may genuinely have
had no data then - and asks the customer for the official retention figure for
that metric, or a narrower window re-query. Supplying an unverified number here
is how the ticket went in circles.
