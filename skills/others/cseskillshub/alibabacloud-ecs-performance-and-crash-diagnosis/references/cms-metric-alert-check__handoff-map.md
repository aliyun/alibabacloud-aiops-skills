# Hand-off map

Seven of the twenty tickets this tier was built from belong to another tier. The
first job of this skill is therefore routing, not diagnosis: identify who owns
the symptom, release the case with the evidence already collected, and stop.

Routing never means "do their step as well". A change belonging to another tier
is still a change, and this tier performs none.

## How to recognize the boundary

Ask, in order, who sent the alarm, whether the metric can be explained, and
whether the collection path is intact:

1. **Who produced the message?** A CloudMonitor metric alarm is this tier. A
   Security Center finding, a content-compliance notice, or a synthetic probe
   result is not, no matter how "monitoring" the customer words it.
2. **Is the number defensible?** If the metric is real and the customer now asks
   *what is causing it*, the question has moved to the tier that owns attribution
   and process-level evidence.
3. **Is the collection path intact?** If the data exists in the API but not on the
   customer's screen, it is a context problem, and further plug-in investigation
   is wasted work.

## Boundary table

| Wording in the request | Owning tier (description) | Evidence this skill still hands over |
| --- | --- | --- |
| "which process is eating CPU", "how do I bring the load down", "load average", three same-spec instances and only one is hot | resource bottleneck diagnosis | the metric points, the window, and the peak; the refusal to name a process without process-level data |
| "sustained high IO", "should I raise the performance level or change the disk category" | disk performance and IO | reading against the returned ceiling fields, plus the device to mount point mapping if it was confirmed |
| "no space left on device", "inode full", "clean up old logs" | disk capacity governance | `df -h` and `df -i` readings; the clean-up itself is never run here |
| "cannot connect over SSH or RDP", "port 22", "3389", "remote desktop", plus an incidental "and I got no alarm" | remote connection diagnosis | the instance state and the fact that no alarm reached the channel, nothing more |
| "the website is not accessible", probe status codes, 5xx | web access layered diagnosis | metric evidence that the underlying resource was or was not saturated |
| "Security Center says mining / suspicious process path", "is this alert a false positive", "the handling button does nothing", weak-password brute force | host intrusion clean-up plus Security Center alert handling | the CPU and IO readings that describe the load; no snapshot, no authorized login, no clean-up |
| "the site was reported for illegal content and it keeps being reported" | compliance violation and appeal | nothing to collect here; release immediately |
| "the monitoring page says I have no permission", "grant this RAM user only these four instances", resource group membership changes | RAM policy diagnosis | which identity the queries ran as, and the missing action point |
| "I cannot find the instance in the console" as the primary complaint | console resource lookup | the visibility result for the identity and region actually queried |
| "the instance stopped by itself", "stuck starting" | instance start and stop | the state returned by `DescribeInstances` at query time |
| "the plug-in install failed and the VPC route table has no `100.104.0.0/16`", security group or firewall changes | VPC connectivity configuration | the failed-collection symptom; the route and rule change is theirs, and no route-table read is claimed here |
| "Cloud Assistant is offline / the command agent cannot be installed" | cloud assistant diagnosis | the `DescribeCloudAssistantStatus` result and the degraded in-guest branch |
| "should I switch to fixed bandwidth or pay-by-traffic", "how do I raise the bandwidth" | bandwidth specification and billing mode | the historical peak readings that were actually obtainable |
| "I was charged for over-quota CPU, I want a voucher / I want a refund", bill disputes | billing attribution | the fact that no default metric alarm existed; no commercial judgement, no promise |

## Release protocol

When a case is routed out, the reply keeps three parts and drops none of them:

1. the readings already collected, with the window and the identity they came
   from, so the next tier does not repeat them;
2. the reason this is not the metric-and-alarm axis, phrased against the trigger
   wording the customer used, not against internal category names;
3. the explicit statement of what this skill did not do - no install, no
   restart, no rule created, no route added, no third-party console touched, no
   clean-up run.

Never leave the case with a bare "out of scope". Never start the neighbouring
diagnosis to be helpful; that is how a monitoring question turns into an
unauthorized change.

## Where the tier names come from

The table names owning tiers by description. The concrete skill names in this
batch's inventory are still being aligned with the directories on disk, so do not
invent a slug for a skill that has not been confirmed here - say which tier
owns it and let the routing layer resolve the name.
