# Alarm notification channels: which layer is actually blocked

"Didn't get the alarm" splits into four different problems. Only one of them is
inside this skill's reach, so the first job is to identify the layer, then give
the step for the layer that owns it.

## Layer 0 - Was there anything to deliver?

An alarm rule that never fired produces no notification, which is indistinguishable
from a lost notification. **No verified action in this tier reads alarm rules or
their history**, so this cannot be settled from the API. Ask the customer for the
rule's alarm history page, and treat "no record" and "record but no message" as
two different branches from that point on.

## Layer 1 - Was the rule covering the resource and the metric?

The tickets in this tier include a customer billed for sustained over-quota CPU
who expected a default SMS. The two facts to state plainly:

| Mechanism | What it watches | Default push |
| --- | --- | --- |
| account balance alert | account balance and spend | yes, its own settings, in the billing area |
| CloudMonitor metric alarm | one metric of one resource scope | no - the rule must exist and be enabled |
| Security Center alert | security findings | yes, but it is not a metric alarm |

A balance alert does not cover resource over-quota consumption, and a metric
alarm does not exist unless someone created it. This is the single most common
"why was I never told" root cause in this tier, and the correction is a
recognition fix, not a config fix.

Writing the rule - threshold, statistic, period, notification channel - is a
change. This skill names the fields and their meanings, and hands the console
operation to the customer. It never reports a rule as created. The contact and
contact-group scope a rule points at is a separate authorization branch that this
skill cannot read either, so an unvalidated or empty recipient is a customer-side
check, not an inference: see `ram-policies.md`.

## Layer 2 - The third-party channel's own limits

The recurring case: CloudMonitor pushes to a group chat robot webhook, and the
callback fails with an `ip not in the whitelist` style error.

What this tier's evidence supports:

- The chat robot's own security settings allow a limited number of address
  entries - the count in the tickets is 10;
- the address segments CloudMonitor documents for its callbacks were reported as
  more entries than that limit, and as containing overlapping or duplicate
  segments;
- in both tickets, the customer's configuration failed even after merging what
  they could merge, and neither ticket was resolved.

What follows, and what does not:

- Do **not** paste a list of address segments as "the current official list". The
  verified contract of this tier contains none, and a stale list is worse than
  none. Point at the official document and ask the customer to read the list from
  there at that moment.
- Do the arithmetic the customer cannot: with the segments from the official
  page, count the distinct entries and say whether that product can fit under
  the robot's entry limit at all. If it cannot, no amount of correct
  configuration will succeed, and that is the finding.
- Then move the security setting off the address-entry mode. These chat robots
  also support a custom keyword mode and a signed-request mode; either removes
  the address-list dependency.
- The exact CloudMonitor page field where a keyword would be filled was **not**
  established in these tickets - the customer reported not finding it. So the
  skill prints the two candidate locations as a question for the customer to
  confirm from the console, never as an instruction with a path invented.

## Layer 3 - Delivered to the channel but not to the person

Channel-side fan-out (which members a robot can reach, group muting, webhook
consumer code, a recipient marked invalid) is outside Alibaba Cloud's view
entirely. The only proof is at the receiving end. Ask for it: the message record
in the group, or the webhook consumer's own log. Do not build a theory without
it.

## What this skill can and cannot do here

| Can | Cannot |
| --- | --- |
| distinguish "rule never fired" from "notification lost" as questions, and ask the one that separates them | read alarm rules, their history, or their channels |
| explain the three independent alert mechanisms and which one a given bill or finding belongs to | create or modify a rule or a channel |
| count documented address segments against the robot entry limit and state the arithmetic | assert that a specific segment list is current |
| name the receiver-side evidence required and ask for it | touch a third-party robot console on the customer's behalf |

The last row is a hard limit from the tier's permission model: third-party
console actions are never performed here, only described, with the verification
step that follows them.
