# Handoff matrix: where the case stops being this skill's

This skill covers one symptom axis: a scheduled or recurring job on an ECS instance that
did not behave as expected, diagnosed read-only with manual guidance. Several neighbouring
symptoms present with the same words - "it happens at 3 a.m. every day", "the task is not
running" - and belong elsewhere. Recognising the boundary is part of the diagnosis; pushing
on past it produces confident wrong answers.

**Naming caveat, applies to every row.** The target column below records the *domain* the
case belongs to, with a placeholder for the skill name. This build was authored without the
batch's `boundary_neighbors` list being available, so no neighbour skill name has been
verified against it. Every target reads "name pending alignment" for that reason. Resolve
the names before publishing; do not invent one at answer time.

Mirrors `HANDOFF_TARGETS` in `scripts/axes/cron_task_diagnosis/_constants.py`.

| Key | Trigger observed | Route to | What this skill still contributes |
| --- | --- | --- | --- |
| `intrusion` | Any tier-1 security indicator in the pasted text | Security incident response skill (name pending alignment) | The indicator list, the region and object identifier, and the customer's own words - so the next engineer starts from evidence, not from a re-typed description |
| `load-balancer` | Health-check probe timeouts with no job context at all | Load Balancer / VPC network skill (name pending alignment) | The confirmation that no scheduled source exists on the instance, which is what makes the probe the actual subject |
| `security-center-policy` | The complaint is about the Security Center agent's or the anti-ransomware backup's own behaviour | Security Center / Hybrid Backup skill (name pending alignment) | Identification of the timed source and its window, which is the input that skill needs |
| `disk-spec` | Whether an alarm reflects the real specification ceiling, or which disk class to buy | Block storage / disk performance skill (name pending alignment) | The saturated dimension read from the event, the coincidence with the job's window, and the official topic the customer should read their own disk class against |
| `guest-process-attribution` | Naming the process that consumed resources at a past moment | Cloud Assistant / remote connection skill (name pending alignment) | The fact that no per-process history was recorded beforehand, which is why attribution is not available - and the inspection pack that would capture it going forward |
| `snapshot-lifecycle` | Snapshot creation, rollback, billing or removal | Snapshot skill (name pending alignment) | The automatic snapshot policy's schedule, as the cause candidate found at S5 |
| `non-ecs-product` | The object is not an ECS instance - a simple applications server, or another product's host | That product's own skill (name pending alignment) | The negative result from the region-scoped read, which is evidence about scope and not about a missing instance |

## Routing rules that apply to all rows

1. **Hand off with context attached, never empty-handed.** The report carries the region, the
   object identifier, the collected instance facts, the classification reached so far, and
   the customer's own wording. A handoff that makes the customer start over is a failed
   handoff.
2. **A boundary hit is not a `FAIL`.** The skill narrowed the question correctly, which is a
   useful result. Status is `OK` when the routing itself is the answer, `DEGRADED` when the
   routing rests on an unverified assumption.
3. **Never resolve a boundary by guessing a skill name.** Say the domain, say that the name
   is pending, and let the human router place it.
4. **Never keep going past a security halt** to reach a tidier conclusion. The security row
   is terminal for this skill.

## Cases that look like handoffs but are not

- A timed source the customer forgot configuring (automatic snapshot policy, file backup
  plan, OOS template, Cloud Assistant timed command). This skill's job is to *find* it. It
  hands off only what happens next: the policy's own lifecycle, or the execution of the
  cleanup it schedules.
- A job that fired and failed inside the guest. Attribution of the failure to a specific
  script line is the customer's reading of their own log; the skill classifies the state and
  asks for the log. That is guidance, not a handoff.
- A timezone or display-shift question. Fully handled here, and by far the most common real
  resolution in this tier.
