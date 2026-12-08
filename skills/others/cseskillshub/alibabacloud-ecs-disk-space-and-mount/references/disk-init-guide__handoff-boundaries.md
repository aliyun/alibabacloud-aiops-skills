# Boundaries: what this skill does not do, and where it goes instead

This skill exists for one axis: **bringing a disk back to a clean starting
state, and explaining the consequences of doing so.** Everything adjacent is a
hand-off. The largest source of wrong answers in this family is a helper that
treats "reset", "roll back" and "change the system" as the same button.

## Five concepts that are not the same operation

| Customer wording | Actual operation | Owns it here? | Where it goes |
|---|---|---|---|
| "restore the server to factory / original state", "re-initialize the disk", "reset the system disk" | re-initialize a disk from its own original baseline | **yes** | this skill |
| "roll the disk back to that snapshot from last week" | revert a disk to a **later or other** snapshot | no | `alibabacloud-ecs-disaster-recovery-snapshot` |
| "I want a different OS / a clean Windows instead of Linux" | change the image, which replaces the system disk | guidance only; the click is theirs | console image change, see `reinit-failure.md` path 1 |
| "the server was hacked, resetting will remove the virus" | security incident remediation | no | Security Center / managed emergency response / human ticket |
| "the disk is full, clean up what you can" | selective file and inode cleanup | no | disk capacity and inode tier |

The middle row is the distinction that overlaps most with the neighbouring
snapshot skill: both talk about disks, snapshots and data loss. This skill never
recommends a rollback, and never claims a reset recovers anything — a reset
**removes** data. If the customer's goal is recovery rather than a clean slate,
that is the other skill's job from the first sentence.

## Hand-off table

`python3 scripts/axes/disk_init_guide/disk_init_guide.py handoff --symptom "<the customer's own words>"`
matches the phrases below and prints the destination plus what to stop doing. It
makes no cloud query, and a phrase that matches nothing is reported as an
evidence gap instead of being guessed at — ask the customer for the wording they
saw on screen, then re-run.

| Symptom heard in the dialogue | Stop doing this | Say / do instead |
|---|---|---|
| Console shows the new capacity but the OS still reports the old size; "Extend Volume" is greyed out; asking to shrink a disk | do not diagnose the reset path | `alibabacloud-ecs-high-frequency-issues`; mention that a disk cannot be shrunk, only replaced by a smaller one and migrated |
| "Roll back the snapshot to get my files", "restore disk to a snapshot" | do not describe re-initialization | `alibabacloud-ecs-disaster-recovery-snapshot` |
| Instance will not boot, stuck in `Starting`/`Stopping`, drops to `Give root password for maintenance` | do not keep querying disks | `alibabacloud-ecs-high-frequency-issues` (this skill only identifies the trigger cause in `post-reset-checklist.md`) |
| Disk IO slow, IOPS or throughput below the purchased level | do not attribute it to the reset | `alibabacloud-ecs-disk-io-and-data-protection` |
| System disk full, inode exhausted, "keep some folders and clean the rest" | do not offer commands | disk capacity and inode tier |
| Intrusion, ransomware, outbound TCP 22 blocked by the platform, "the virus is still there after I rolled back" | do not present a reset as a fix | Security Center, security-group port restriction, managed emergency response, or a human ticket |
| Ansible playbooks, cloud-init user bootstrap data, application initial password, certificate bound to the old server | do not debug it | guest OS automation, database, or certificate support |

## Known keyword mis-hits

These ticket bodies mention "initialization" or "system disk" and will surface
in search, yet they belong elsewhere. Recognise them in one turn and hand off
rather than forcing them into this skill's scope:

- **Ansible / automation initialisation of middleware** on an instance: guest
  software problem, not disk lifecycle.
- **A database's initial temporary password** (for example a freshly installed
  MySQL account) after an OS change: guest credential problem; the reset only
  explains why credentials changed.
- **An SSL/TLS certificate that stops working after the system disk was
  replaced**: the certificate files lived on the reset disk; the boundary answer
  is "redeploy from your own backup", and the deployment itself is certificate
  support.
- **Simple Application Server reset**: the entry point, the terminology and the
  billing of that product are different from ECS disk re-initialization. Check
  the resource id prefix and the console the customer is looking at before
  answering; if it is a Simple Application Server, stop and route to that
  product's own support path rather than quoting ECS steps at them.

## Refusal wording that keeps the ticket moving

When declining to run something, name the boundary and the destination in the
same sentence, then give the manual step the customer can take immediately. For
example: the destructive action is not executed by this assistant; the console
path is `<exact menu path>`, the precondition is `<instance stopped / snapshot
accomplished>`, and the effect to expect afterwards is `<what changes and what
stays the same>`. An outright refusal with no path forward is the most common
escalation trigger in this category.
