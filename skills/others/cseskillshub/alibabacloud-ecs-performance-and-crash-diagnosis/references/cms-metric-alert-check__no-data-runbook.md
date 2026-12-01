# Runbook: "the monitoring chart shows no data"

"No data" has three unrelated causes, and tickets in this tier tried them in the
wrong order for pages at a time. Triage them in the order below, because each
later step is only meaningful once the earlier one is excluded, and step 1 costs
one call.

| Order | Branch | Question answered | Cost |
| --- | --- | --- | --- |
| 1 | visibility | is this resource even in front of this identity | 2 calls |
| 2 | collection | is the instance in a state that can produce points | 1 call |
| 3 | caliber | does the metric exist under this name and window at all | 1-2 calls |

## Step 1 - Visibility before anything else

Run `aliyun sts get-caller-identity`, then `aliyun ecs describe-instances` for the
instance id in the named region.

- **Row returned.** Note the state, the instance type, and the resource group.
  Continue to step 2.
- **No row, no error.** The instance is not visible to this account plus this
  region. Report it exactly that way - *not visible under the current identity
  and region* - and stop. Whether it exists elsewhere is not knowable from here.
  Ask which account owns it. This is the shape of the ticket where the agent
  spent several rounds on plug-ins while the instance belonged to a different
  account.
- **`NoPermission` or `ImplicitDeny`.** A visibility finding too, of a different
  kind: the identity is scoped out. Hand to the RAM policy tier with the missing
  action point from `ram-policies.md`.
- **Visible in the API but the customer sees nothing in the console.** The
  collection hypothesis is now the *less* likely one. Switch to the context
  checks below before touching anything plug-in related.

Console context checks, in this order, each one a selector the customer confirms:

1. region selector - is the console on the same region as `--region-id`;
2. resource group selector - the authorization only applies inside the group it
   was granted on, and the console default is often "account all";
3. time range - a window outside retention or spanning a coarse granularity also
   renders as an empty chart.

The resource group item is the one that actually closed the equivalent ticket in
this tier, and it closed it only after a wrong path. Prefer to ask it first.

## Step 2 - Collection state

A stopped or released instance stops producing host level points. That is a
complete answer, and it needs no plug-in theory: state it, note the state and
the timestamp source, and ask what the customer expects to see for a stopped
instance.

If the instance is `Running` but the metric has no points, separate the two
collection paths:

- metrics taken from the hypervisor side do not need anything inside the guest;
- operating-system metrics (memory, disk usage, inode) come from the CloudMonitor
  agent in the guest.

**There is no verified cloud action that reports the CloudMonitor agent state.**
`DescribeCloudAssistantStatus` is the Cloud Assistant agent, a different
component, and it is not evidence about the monitoring agent. So the agent state
is a customer-side check in the CloudMonitor console under its plug-in management
page, and the skill says so rather than inferring it from an unrelated field.

Installing, reinstalling, or starting that agent is a change. This skill prints
the step, does not perform it, and does not claim the customer performed it.

If the plug-in cannot be installed and the customer's own diagnosis points at
network reachability inside the VPC - a missing system route entry, a security
group or firewall rule - that is the VPC connectivity tier's work, not this
tier's. Print the hand-off and stop here.

## Step 3 - Caliber: name, window, and what "empty" proves

Only after steps 1 and 2 is an empty response meaningful. Before reading it as a
gap, confirm the pair of identifiers, because the metric list is not part of the
verified contract of this tier:

- ask for the namespace and metric name, or the exact chart title and the metric
  the console shows for it;
- if a candidate from `--metric-key` was used, the report line is labelled
  unverified and cannot carry a conclusion on its own.

Then re-query with a narrow window (last 15 minutes, last hour) and compare:

| Narrow window | Wide window | Reading |
| --- | --- | --- |
| points | points | earlier empty was window, granularity, or retention - see the retention note |
| points | empty | platform side display issue for the wide view; report both readings |
| empty | empty | collection question; back to step 2 with the agent state from the customer |
| empty | empty, and other instances of the same specification return points | per-instance collection issue; the comparison is the evidence, name both ids |

The batch comparison matters: same-specification instances where only one is
empty is a different problem from all instances of an account being empty, and
only the second has a plausible platform-side explanation - which this skill
still may not assert, since there is no status source here. Point at the official
announcement entry and let the customer confirm.

## Re-verification

Whatever step the customer takes, the loop closes with the same command, not with
a restatement:

```bash
python3 scripts/axes/cms_metric_alert_check/cms_metric_alert_check.py --region-id <region> \
  --instance-ids <id> --symptom no_data \
  --namespace <namespace> --metric-name <metric>
```

Compare the data point count and the latest point timestamp with the previous
run's report. Report the delta. If the count is still zero after a change the
customer says they made, the change did not take effect as described, and that is
the finding - not a new hypothesis.
