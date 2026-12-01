# Symptom triage and handoff

Route on **what the customer says they see**, never on a presumed technical cause. Customers in this tier
describe a blocked purchase, a failed attach, or an unrecognisable disk; they rarely name NVMe, and the two
are different problems with different owners.

## Triage table

| What the customer says | First run | Then |
|---|---|---|
| "The purchase page will not let me choose my custom image", "I cannot buy the multi-attach instance I want" | `precheck --region-id <r> --target-instance-type <type>` (or `--instance-id`) | Check chain link 1 (family is NVMe-based) and link 2 (image driver + attribute). Link 2 is invisible to cloud queries: issue `nvme-image-check.md`. |
| "Enabling multi-attach / attaching the shared disk failed" | `disks --region-id <r> --instance-id <i-...>` | Confirm the disk carries `MultiAttach`, then link 1 for each intended attaching instance. Enabling the attribute is the customer's console action. |
| "My instance is fine, but the new family is not offered when I change configuration" | `precheck --region-id <r> --instance-id <i-...> --target-instance-type <type>` | Link 1 for the target family plus link 3 (image OS floor, `ticket-derived`: present with a manual-review caveat). The change itself is not performed here. |
| "The disk is attached but I have several identical disks — which is which?" | `serial-map --region-id <r> --instance-id <i-...>` | Send the paste-back template, reconcile with `--guest-input`, require zero `UNMATCHED` / `UNCLAIMED` before any use. |
| "I mounted it, now how do I use it?" | reconciliation must already be clean | Refer to the official disk preparation and cluster file system documents; do not execute or script the steps. |
| "My disk is full / something is eating space" | not this skill | hand off (see below) |
| "The disk is too small, I want it bigger" | not this skill | hand off |
| "I need Oracle RAC / OCFS2 / ASM configured" | device reconciliation only, up to link 5/6 | hand off for the cluster design |

## Handoffs

Say what the boundary is, name where the work belongs, and give the console entry point. Do not diagnose
the neighbouring axis from inside this skill, and do not run its commands.

| Neighbouring symptom | Owner | Suggested wording |
|---|---|---|
| Disk space full, high usage, needs cleanup | ECS disk-capacity skill | "Capacity usage and cleanup are outside this skill; it can only check shared-disk readiness. Use the disk-capacity path for a space investigation. Cleanup is a change to your data and is never run from here." |
| Resizing / expanding a disk | ECS disk-expand skill | "Increasing disk capacity is a resize operation, handled on the disk-expand path; this skill does not resize or pre-position disks." |
| Actually performing an instance type change | the customer's own configuration-change console flow, or a support ticket | "The diagnosis here explains why the target family is or is not offered. The configuration change itself is something you perform in the console; instance state changes are outside this skill." |
| Building / importing a custom image, setting its NVMe attribute, creating a snapshot | the customer, following the official adaptation document | "Image preparation is a change to your resources, so this skill will not perform it. Follow the official NVMe image adaptation guide, then paste the self-check readings back and this skill will re-verify." |
| Partitioning, formatting or initializing the shared disk | the customer, following official steps, **after** serial reconciliation | "Before initializing anything we must confirm each device maps to exactly one cloud disk by serial; on a shared disk initializing the wrong device destroys data that other instances are using. Once reconciliation is clean, the official preparation steps are yours to run." |
| Cluster file system / Oracle RAC deployment | the cluster file system document and the customer's platform team | "Shared-disk cluster stacks need their own design work — locking, fencing, concurrent-write rules. This skill covers preparation and device identification only." |

## Deliberate limitations to state out loud

- **No error-code mapping exists for this tier in this skill.** No verified customer-facing error string or
  code was collected while this skill was authored, so nothing is quoted and nothing is guessed. When a
  customer supplies an exact error text, treat it as new evidence: report it verbatim, say the skill has no
  catalogued match for it, and route to a support ticket rather than inventing a cause.
- **Family verdicts are evidence-backed, not complete.** Anything outside the table in
  `multi-attach-prerequisites.md` is `UNKNOWN`; the official multi-attach document decides it.
- **Guest-side facts need guest-side readings.** Image driver state, plugin verdict, device names and serials
  come only from the customer's own pasted output. Without it the verdict is "pending verification".
- **Visibility is bounded by credential and region.** Only resources of the current account in the queried
  region are seen; a disk shared from another account is out of reach and conclusions about it are marked as
  needing the owner account's data.
- **Documentation links are not re-fetched at run time.** Re-open a link before quoting it.

## Degradation discipline

Any step that fails is logged by the script and shown in the report; the affected conclusion is downgraded,
never replaced. When readings are missing, the correct output is a request for the specific self-check and
its expected reading — not a conclusion.
