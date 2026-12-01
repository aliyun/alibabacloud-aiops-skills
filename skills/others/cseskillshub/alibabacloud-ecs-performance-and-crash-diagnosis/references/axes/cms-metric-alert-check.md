---
name: alibabacloud-ecs-cms-metric-alert-check
description: |
  Query-only check of ECS CloudMonitor metrics and alarm configuration: whether a metric is still reporting, why a monitoring chart shows no data, why an alarm value differs from what top shows, whether a disk BPS or IOPS alarm reached the instance-type limit, and whether the instance is visible to this account, region, or resource group. Nothing is changed; in-guest checks are non-mutating and gated by confirmation.
  Use when: cloud monitor shows no data; metric curve is empty; memory or disk metric missing; alarm value differs from top; disk BPS or IOPS exceeds the upper limit; alarm notification not received; ip not in the whitelist; NoPermission or ImplicitDeny on the monitoring page.
  Do NOT use for: health reports (alibabacloud-ecs-health-inspection), general SRE triage (alibabacloud-sre-toolkit), OS remediation (alibabacloud-ecs-diagnose), Security Center alerts, or RAM policy authoring.
---

# ECS CloudMonitor Metric and Alarm Check

Diagnoses the monitoring layer itself: whether a metric exists, what it actually
measures, whether an alarm matches the limit that applies, and whether the
customer is even looking at the right account, region, or resource group. Every
conclusion is tied to a returned value or to a named console step.

## Signals this skill handles

| Customer wording | Branch | What is produced |
| --- | --- | --- |
| "cloud monitor shows no data", chart is empty | metric availability | instance state, data point count, plug-in self-check step |
| "memory or disk metric missing" | host metric collection | which checks depend on the CloudMonitor plug-in, console step for its state |
| "alarm value differs from what top shows" | metric semantics | same-window readings plus the accounting difference, paste-back request |
| "disk BPS or IOPS exceeds the upper limit", "IO throttling" | performance ceiling | reading against the instance-type limit plus disk to mount point mapping |
| "alarm notification not received", "ip not in the whitelist" | notification channel | which layer is blocked, and the channel step a human performs |
| "the monitoring page says I have no permission" | visibility scope | account, region, resource group context check and the switch step |

## Hard boundaries

ABSOLUTE PROHIBITION: never generate, run, or hand the customer a command that
changes cloud or guest state. That includes every action whose name starts with
`Create`, `Modify`, `Delete`, `Release`, `Reset`, `Replace`, `Attach`, `Detach`,
`Reboot`, `Start`, `Stop`, `Revoke`, `Grant`, `Put`, `Set`, `Install`, and every
destructive in-guest form (`rm`, `mv`, `>`, `truncate`, `dd`, `kill`,
`systemctl`, `mount`, `fsck`, `mkfs`, package installs, reboots).

Allowed cloud actions, and nothing else:

| Action | Product | Used for |
| --- | --- | --- |
| `DescribeInstances` | ecs | instance existence, state, type, resource group, visibility |
| `DescribeMetricLast` | cms | whether a metric still returns data points, and when |
| `DescribeInstanceTypes` | ecs | performance ceiling fields returned for the instance type |
| `DescribeCloudAssistantStatus` | ecs | whether an in-guest command can be delivered at all |
| `DescribeInvocations` | ecs | the output of the one confirmed in-guest command |
| `RunCommand` | ecs | delivers exactly one non-mutating command, gated by confirmation |
| `get-caller-identity` | sts | which identity the query is scoped to |

`RunCommand` is the only action whose API attribute can start a process. It is
used for the accepted command list below, one command per run, never for a
change. See [references/ram-policies.md](references/ram-policies.md) for the
action points, including the one whose RAM name differs from the API name.

Accepted in-guest commands (non-mutating, one per run, after confirmation), given
as `--guest-command` keys: `findmnt`, `df-h`, `df-i`, `stat`, `ls`, `wc-l`, and
`psdrive` on Windows. The spaced forms `df -h`, `df -i` and `wc -l` are accepted
as aliases of the same keys. `stat`, `ls` and `wc-l` take their single absolute
path through `--guest-command-path`, never inside the command string, and a path
outside the accepted charset is rejected rather than escaped. See
[references/cms-metric-alert-check__guest-commands.md](references/cms-metric-alert-check__guest-commands.md).

Refused even though this tier tickets asked for them: `top`, `htop`, `iotop`,
`atop`, `ps`, `systemctl`, `journalctl`, `dmesg`, `sar`, `pidstat`, `apt`, `yum`,
and any plug-in install. For those the skill prints the exact command, the field
to look at, and asks the customer to paste the output back, then compares it with
the cloud reading. It never claims to have looked.

## Confirmation gate

Before any `RunCommand`, the reply must contain all four elements and an
explicit yes from the customer:

1. the exact command that will run, taken from the accepted list;
2. the target scope: which instance in which region, nothing else;
3. the nature of the command: it prints state and writes nothing;
4. reversibility: nothing to roll back, because nothing is changed.

One confirmation authorizes one command in one run. A new command, a new
instance, or a new run needs a new confirmation. If the customer does not
confirm, print the command for them to run and continue on the cloud side only.

## How to run

The agent runs the single entry script; do not compose cloud calls by hand.

```bash
python3 scripts/axes/cms_metric_alert_check/cms_metric_alert_check.py \
  --region-id cn-hangzhou \
  --instance-ids i-example1,i-example2 \
  --symptom no_data \
  --namespace acs_ecs_dashboard --metric-name cpu_total
```

| Argument | Notes |
| --- | --- |
| `--region-id` | required, scopes every query below |
| `--instance-ids` | required; several ids are checked side by side on purpose, so that same-specification instances can be compared |
| `--symptom` | `no_data`, `metric_mismatch`, `disk_throttle`, `alert_not_delivered`, `visibility`, `unknown` |
| `--alarm-text` | paste the verbatim alarm wording; it is recorded and it drives routing |
| `--namespace`, `--metric-name` | required for any metric claim; the CloudMonitor metric list is the source of both values |
| `--metric-key` | convenience alias for a candidate pair; results that use it are labelled unverified in the report |
| `--disk-id`, `--start-time`, `--end-time` | narrow a query to one disk or one window |
| `--os-type` | `linux` or `windows`, selects the command form |
| `--guest-command`, `--guest-command-path`, `--confirmed` | the gated in-guest check |
| `--dry-run` | prints the planned calls only |

Never pass credentials on the command line. The script uses the default
credential chain of the CLI and masks anything that looks like a key in its own
output.

## Workflow

1. Resolve the caller identity, so that "not visible" can be attributed to an
   account rather than to a missing resource.
2. `DescribeInstances`: is the instance visible here, and is it `Running`? A
   stopped instance stops producing host level points, which is a complete
   answer. An absent row is reported as "not visible under this identity and
   region", never as "the instance does not exist".
3. `DescribeMetricLast` for the requested namespace and metric, per instance:
   count of points, latest point, period, values.
4. If the metric returns points while the customer sees nothing, stop the
   collection hypothesis and switch to the visibility branch: resource group
   selector, region selector, time window.
5. For a ceiling alarm, compare the reading against the limit fields that
   `DescribeInstanceTypes` returns, then offer the gated `findmnt` and `df -h`
   step that answers "which disk is it" by mapping device to mount point.
6. For a notification problem, decide which layer is blocked, then give the
   console step; no verified action in this tier reads or writes alarm rules.
7. Close with the evidence list, the human step, and the re-verification run.

Data boundaries that must be stated rather than worked around:

- only the plug-in host of the alarm can say whether a notification arrived;
- no verified action here reads alarm contacts or contact groups, so whether a
  recipient exists and is validated is a customer-side check: see
  [references/ram-policies.md](references/ram-policies.md);
- no verified action reports the CloudMonitor plug-in state, so its state is a
  customer-side check;
- a cross-account instance cannot be inspected with these credentials;
- an older window may simply be outside what the console chart retains, and the
  retention figure is not asserted here until the official document is
  confirmed: see [references/cms-metric-alert-check__metric-semantics.md](references/cms-metric-alert-check__metric-semantics.md).

## Observability

Every cloud call of one run carries the same User-Agent so that platform side
logs can be tied back to this skill. The template is
`AlibabaCloud-Agent-Skills/{skill-name}/{session-id} skill-version/{skill-version}`, which for this skill
expands to:

```
--user-agent AlibabaCloud-Agent-Skills/alibabacloud-ecs-cms-metric-alert-check/{session-id}
```

`{session-id}` is 32 hex characters from `uuid.uuid4().hex`, generated once per
run and printed in the report header as `Session-Id`. Each call also sets an
explicit subprocess timeout, retries transient throttling or server errors with
backoff, and masks credential-looking values in every message it emits.

## Output contract

The report ends with:

```
STATUS: OK | DEGRADED | FAIL
NEXT_ACTION: ...
```

- `OK`: the evidence needed for the asked question was collected.
- `DEGRADED`: a named input or reading is missing, for example no metric name,
  agent offline, no confirmation, or a refused command. Name the missing item
  and ask for it; do not fill the gap with an assumption.
- `FAIL`: a required parameter is missing or a query was denied. On a denial,
  report the action point that is missing plus the smallest policy that grants
  it, and use the literals `NoPermission` or `ImplicitDeny`.

Never report a change as done, never name the process behind a load without
process level evidence, and never assert a platform-wide fault: there is no
status source here, so point at the official announcement entry instead.

## Hand-off

Anything outside the metric and alarm axis is identified and released, with the
reason. See [references/cms-metric-alert-check__handoff-map.md](references/cms-metric-alert-check__handoff-map.md) for the
wordings and the owning tiers, and
[references/cms-metric-alert-check__alert-channels.md](references/cms-metric-alert-check__alert-channels.md) for the
notification layer limits.

## References

- [references/ram-policies.md](references/ram-policies.md) - action points per
  query, and the smallest policy shape.
- [references/cms-metric-alert-check__metric-semantics.md](references/cms-metric-alert-check__metric-semantics.md) - why an
  alarm value differs from an in-guest view, granularity, ceiling wording, and
  what stays unverified.
- [references/cms-metric-alert-check__no-data-runbook.md](references/cms-metric-alert-check__no-data-runbook.md) - the three-way
  triage of "no data" with the customer-side checks and re-verification.
- [references/cms-metric-alert-check__alert-channels.md](references/cms-metric-alert-check__alert-channels.md) - notification
  channel blockers, the address allow list conflict, and the three independent
  alert mechanisms.
- [references/cms-metric-alert-check__guest-commands.md](references/cms-metric-alert-check__guest-commands.md) - accepted
  non-mutating commands, refused commands, and the paste-back protocol.
- [references/cms-metric-alert-check__handoff-map.md](references/cms-metric-alert-check__handoff-map.md) - boundary table.
- [related_apis.yaml](related_apis.yaml) - the same action set as declared
  metadata.
