# Scope boundary and handoff matrix

This skill stays on the credential / account axis: confirm and triage a leaked AccessKey,
gather evidence, produce a containment checklist, and do low-risk reversible help. A
lot of what a frightened customer reports is NOT this tier. Recognize those quickly,
explain the boundary, and hand off with a script -- do not diagnose them here.

## What this skill keeps

- Identity and key-ownership check (`sts:GetCallerIdentity`).
- Instance / security-group inventory and expiry-vs-takeover disambiguation
  (`DescribeInstances`, `DescribeInstancesFullStatus`).
- Cloud Assistant abuse forensics (`DescribeInvocations`).
- Containment checklist and two-branch key rotation as guidance
  ([ak-leak-playbook.md](ak-leak-playbook.md)).
- Alert judgement ([alert-triage.md](alert-triage.md)).
- One whitelisted, non-mutating guest inspection command after confirmation.

## What this skill never does

Disabling / deleting an AccessKey, deleting RAM users, tightening security groups,
stopping / resetting / redeploying instances, rolling back snapshots, killing
processes, deleting / isolating files, running a virus scan / one-click isolation,
lifting high-risk restrictions, and anything billing-related. These are human console
steps or a different skill.

## Handoff table

| Reported symptom | Belongs to | Route | Customer script |
|---|---|---|---|
| Mining / trojan / webshell payload, suspicious process, cron persistence to be cleaned, one-click isolation | host payload cleanup | `alibabacloud-mining-attack-diagnosis` / Security Center (human) | "I have scoped the credential side. The host cleanup is handled by the mining/malware response path -- snapshot the disk first, then proceed there." |
| Instance will not start / stop, stuck in an intermediate state | instance lifecycle | `alibabacloud-ecs-instance-state-diagnosis` | "That is an instance state issue, not a credential one; routing you there." |
| Disk expansion / new capacity not visible after resize | disk expand | `alibabacloud-ecs-disk-expand-diagnosis` | "Capacity-after-expand is a disk expansion question; that skill covers it." |
| Disk IO slow / latency | disk IO | `alibabacloud-ecs-disk-io-diagnosis` | "Performance is a disk IO question; that skill covers it." |
| Port / endpoint unreachable, service not listening, "cannot connect" | network reachability | `alibabacloud-ecs-vpc-publicnetwork-troubleshoot` | "Connectivity is a network troubleshooting question; that skill covers it." |
| Report another tenant's attacking IP | reporting center | human, reporting center | "Keep the evidence and submit it to the reporting center; results come back by SMS / site message." |
| Overdue / released EIP reused by someone else, refund / unsubscribe, invoice, identity-misuse fee dispute | commercial | human specialist | "That is a billing / commercial matter; a specialist will handle it." |
| ICP filing questions | filing | human, matching account | "Filing has to be raised from the account that owns the filing." |
| Extreme emotion / non-technical threats, demands with no technical question | de-escalation | human, no diagnosis | "I have recorded this and will escalate; nothing is diagnosed here." |

## Cross-account rule

Never answer for a resource that is not under the currently authenticated account. If
the customer points at a resource in another account, guide them to sign in to the
corresponding account and raise it there. `identity` at the start of every report makes
the account boundary explicit.

## Handoff with partial evidence

When Cloud Assistant is not ready or a needed action is denied, emit
`STATUS: DEGRADED` with the evidence you did gather and the precise manual step that
remains -- do not fabricate the missing part. The customer pasting their own readings
(process tree, log lines) is an accepted and expected fallback for the deep guest
evidence this skill cannot collect.
