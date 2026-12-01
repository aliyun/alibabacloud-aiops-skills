# Boundary Recognition and Handoff Rules

This skill answers ONE question class: "who did what to which cloud
resource, when, and where do I see the record". Everything below must be
RECOGNIZED and HANDED OFF -- identify the symptom axis first, then answer
only the record-query half and route the rest. Never implement billing,
permission-policy, attack-response or recovery diagnosis here.

## Recognition table

| Symptom axis (customer wording) | Recognition signals | Handoff target | What this skill still does |
|---|---|---|---|
| Billing / fee disputes | "why am I charged", "how to stop billing", audit-LOG fee of a database product (not ActionTrail), refund requests | Billing channel / human support (no sibling skill name is confirmed for this tier) | If the real question is "who changed the billing-related configuration and when" (e.g. a bandwidth change event), that record query STAYS in this skill |
| RAM authorization diagnosis | `NoPermission` / `ImplicitDeny` denials, "which policy do I need", least-privilege policy authoring | Human permission support | This skill only answers "who did what"; it never diagnoses why a permission is missing or authors policies |
| Attack / intrusion emergency, mining, data recovery | "hacked", "abnormal logins from strange IPs", "database deleted by attacker", ransom demands | `alibabacloud-mining-attack-diagnosis` + human support | Provide the login-record layer model and self-check guidance (`references/actiontrail-audit__guest-log-guide.md`), collect material (instance ID, time window, abnormal IPs), and state the snapshot lesson: without a prior snapshot, platform-side data recovery is not possible |
| Compliance certification material | requests for protection-level filing certificates or assessment reports | Human support; official application form: <https://page.aliyun.com/form/act294450682/index.htm> | Nothing beyond the pointer |
| Cloud-management product selection | "which products give me log audit + monitoring + scaling" | Human pre-sales support | Can state the factual positioning: the audit-trail product is the log-audit capability for cloud operations |
| Instance will not start / state faults | instance stuck in a bad state, start failures | `alibabacloud-ecs-instance-state-diagnosis` | The record query about WHO stopped it stays here |
| Disk expansion not effective | partition/filesystem not reflecting a larger disk | `alibabacloud-ecs-disk-expand-diagnosis` | None |
| Disk IO latency | slow IO complaints | `alibabacloud-ecs-disk-io-diagnosis` | None |
| Disk/filesystem capacity or inode exhaustion | "disk full", space-cleanup requests | Disk-capacity diagnosis direction (human handoff where no skill is available) | None |
| Cross-account / backend investigation | "which account was it transferred to", EIP re-allocated by the platform, regional infrastructure decommission | Human support via ticket | State honestly: this skill has NO backend or cross-account query capability; empty results under the current credential do not prove the resource never existed; suggest checking the Orders page for the purchasing account and attaching resource ID + exact time + observed change to the ticket |

## Handoff sentences (skeletons, adapt to the conversation)

- Attack / intrusion: "I can pin down exactly where and how to query the
  login and operation records. If an intrusion is confirmed, attack
  investigation and emergency response belong to the attack-diagnosis
  service / human support -- attach the instance ID, the time window and
  the abnormal IPs you collected."
- Billing: "Your question is about fee composition, which belongs to the
  billing domain. I can still trace WHEN and BY WHOM the related
  configuration was changed (for example a bandwidth billing change
  event); fee explanation and shutdown of billing items go to the billing
  channel."
- Permission: "This is an authorization-diagnosis question
  (NoPermission / ImplicitDeny), not an operation-record question. Route
  it to permission support; I only answer who performed which operation."
- Out-of-scope write request (release a resource, delete snapshots/logs,
  create a trail, change configuration): "This skill is strictly
  read-only. I will not execute or generate any change command. Here are
  the console path and the official document so you can perform it
  yourself, with the risks stated."

## Rule recap

1. Classify the request BEFORE answering; answer only the record-query
   half of mixed requests.
2. Never claim capabilities this skill does not have (backend logs,
   cross-account traces, recovering deleted guest logs).
3. Every handoff carries the material checklist so the receiving channel
   can act without re-asking.
