---
name: alibabacloud-ecs-shared-disk-guide
description: |
  Read-only readiness check and guidance for Alibaba Cloud ECS multi-attach (shared) cloud disks: instance-type NVMe prerequisite, disk MultiAttach and Serial inventory, device-to-serial reconciliation, snapshot status. Changes nothing: mutating steps become manual console guidance, in-guest readings become customer self-checks. Use when a shared disk cannot be prepared or bought, or guest devices must be matched to disks. Triggers: multi-attach disk | shared disk | shared cloud disk | attach one cloud disk to multiple instances | custom image not selectable when buying a multi-attach instance | nvme device does not match the disk. Do NOT use for: disk space or cleanup (ECS disk-capacity), resizing a disk (ECS disk-expand), instance type change, image building, OCFS2 or Oracle RAC deployment.
---

# ECS Shared Disk (Multi-Attach) Readiness Guide

Diagnose **why a multi-attach / shared cloud disk cannot be prepared, purchased or identified**, using
read-only cloud queries plus structured customer self-check guidance. This skill produces an evidence
report and manual next steps. It never applies a change and never runs anything inside a customer instance.

## ABSOLUTE PROHIBITION — read-only boundary

This skill is **read-only**. The agent MUST NOT call, generate, or execute any mutating Alibaba Cloud
action, including but not limited to any action whose name begins with `Attach`, `Detach`, `Create`,
`Delete`, `Modify`, `Reset`, `Replace`, `Reboot`, `Start`, `Stop`, `Release`, `ReInit`, or `Import`.
That prohibition covers mutating actions the *customer* is asked to run: the agent never hands over a
copy-paste mutating CLI/API command, only console steps from the official documentation.

Specifically out of scope for this skill, and always answered with manual guidance plus a handoff instead
of an action:

- Enabling or changing the multi-attach attribute of a cloud disk.
- Attaching or detaching a disk to/from an instance.
- Creating snapshots or images, changing an image's NVMe attribute, importing an image.
- Changing the instance type, starting or stopping an instance.
- Partitioning, formatting, initializing, or mounting a disk inside the guest.
- Deploying a cluster file system (OCFS2, ASM) or Oracle RAC on shared disks.

The scripts enforce the same boundary with a hard action whitelist: a non-whitelisted action is refused
before any process is spawned. Never work around it.

**Guest commands are never executed.** The instance-side readings this diagnosis needs (NVMe kernel
configuration, the NVMe compatibility plugin, block-device and serial listings) are **not** on this
skill's approved low-risk read-only command whitelist, so this skill does not run them — not even after
asking the customer. The only sanctioned path is: print the command, the customer runs it in their own
instance and pastes the reading back, the skill reconciles the reading against the cloud side. If the
customer cannot supply a reading, say so in the report and mark the item unverified; do not guess.

If a request requires any of the above, state the boundary, name the console entry point or the
handoff target, and hand over the relevant document from `references/shared-disk-guide__symptom-triage-and-handoff.md`.

## Execution principle

1. Run evidence collection **only** through the single entry point `scripts/axes/shared_disk_guide/shared_disk_check.py`.
   Do not assemble `aliyun` API commands by hand and do not call any other tool against the customer's
   account; every read-only call already routes through the whitelisted layer in `scripts/axes/shared_disk_guide/_cli.py`.
2. Confirm the credential identity once per session with `python3 scripts/axes/shared_disk_guide/sts_token.py`
   (read-only; derives the account UID used as a traceability label).
3. Never conclude from memory. Every factual statement must come from a script return value, an
   embedded knowledge table, or a document pointer in `references/`. Anything else is reported as
   UNKNOWN with the document the customer should check.
4. Report what was really returned. Empty results, missing response fields and refused filters are
   findings, not invitations to invent a value or to "fix" anything.

## Before running: announce and confirm

Before the **first** script invocation of a session, tell the user, in plain language:

- which script and mode is about to run (for example `shared_disk_check.py precheck`);
- which read-only actions that mode calls, by name, from the list in `references/ram-policies.md`;
- which region and which account (the UID resolved by `scripts/axes/shared_disk_guide/sts_token.py`) will be queried, and that
  visibility is limited to that account and region;
- that the run reads configuration and inventory only, writes nothing, and therefore needs no rollback.

Run it only after the user agrees — an explicit request to check a named resource in a named region counts
as that agreement for that one read set. If the user declines or does not answer, stop and offer the manual
console path instead.

Two limits on any confirmation:

- It covers **that run and those read-only actions only**. It never extends to a later mode, a broader
  scope, another account, or anything that changes state.
- It cannot unlock a refusal. Commands outside the four whitelisted read-only actions — including every
  in-guest command on this page and every mutating action — are declined and answered with manual steps.
  Asking again, or rephrasing, does not change that.

## Prerequisites

- Alibaba Cloud CLI 3.x installed and configured through its own default credential chain
  (`aliyun configure`). This skill never asks for, reads, passes, stores or prints long-lived
  credentials; do not add credential arguments to any command.
- The RAM identity needs only the read-only actions listed in `references/ram-policies.md`.
- A region id is always required. At least one locator (instance id, disk id list, image id, or a
  target instance type) is required per mode.

## Commands

| Mode | Purpose | Entry point |
|---|---|---|
| `precheck` | Multi-attach readiness: instance-type verdict, disk attribute review, prerequisite chain, self-check list | `python3 scripts/axes/shared_disk_guide/shared_disk_check.py precheck --region-id <region> --instance-id <i-…>` |
| `disks` | Cloud disk inventory with `MultiAttach`, `Serial`, category/performance level, attach relations | `python3 scripts/axes/shared_disk_guide/shared_disk_check.py disks --region-id <region> --instance-id <i-…>` |
| `serial-map` | Device-name to cloud-disk reconciliation: cloud serial table plus guest template, and `--guest-input` matching | `python3 scripts/axes/shared_disk_guide/shared_disk_check.py serial-map --region-id <region> --disk-ids <d-…> --guest-input <file>` |
| `snapshots` | Read-only snapshot status behind the customer's own image-adaptation path | `python3 scripts/axes/shared_disk_guide/shared_disk_check.py snapshots --region-id <region> --instance-id <i-…>` |

Add `--json` to any mode for the machine-readable payload. Optional: `--image-id`,
`--target-instance-type`, `--multi-attach-only`, `--profile`.

## Workflow (symptom → mode)

Route on the **customer's own words**, not on a presumed root cause:

1. "The purchase page will not let me pick my custom image", "can't buy a multi-attach instance"
   → `precheck` with `--instance-id` (or `--target-instance-type`) to test the instance-type link, then
   issue the image self-check list in `references/shared-disk-guide__nvme-image-check.md`. Multi-attach needs an
   NVMe-capable instance type **and** an image that carries the NVMe driver with its NVMe attribute set;
   the second half is invisible to read-only cloud APIs, so it stays a customer self-check.
2. "Multi-attach failed / the disk cannot be shared", "the target family is not offered when I change
   configuration" → `precheck --target-instance-type <type>`. Separate the three break points: the
   current family is not NVMe-capable, the image attribute is unset, or the image OS version is below
   the target family floor. The floor is ticket-derived: present it with a manual-review caveat.
3. "The disk is attached, which `/dev/nvmeXn1` is which disk?" → `serial-map`. Produce the cloud serial
   table and the paste-back template, then reconcile with `--guest-input`. Reconciliation MUST be
   complete before the customer is pointed at any partitioning or raw-device step: on a shared disk,
   initializing the wrong device is a data-safety incident.
4. Space-full, resize, actual type change, image build, cluster stack → hand off per
   `references/shared-disk-guide__symptom-triage-and-handoff.md`; do not diagnose those axes here.

Sequence: locate on the cloud side (automatic, read-only) → print customer self-checks → reconcile the
pasted reading with the cloud side → conclude. Any step that fails degrades the run; it never upgrades
into a guess.

## Observability

Every API call made by the scripts carries one skill-level User-Agent built per run:

- Template: `AlibabaCloud-Agent-Skills/{skill-name}/{session-id} skill-version/{skill-version}`, resolved at runtime to
  `AlibabaCloud-Agent-Skills/alibabacloud-ecs-shared-disk-guide/<32-hex value>`.
- `{session-id}` is a 32-character lowercase hex value generated once per run from a UUID4 and reused by
  all calls of that run, so all traffic of one diagnosis correlates.
- It is attached as a `--user-agent` flag on each CLI invocation inside `scripts/axes/shared_disk_guide/_cli.py`; the agent
  never needs to pass it.

## Reading the output

Every run ends with the output contract: a `Summary` block (what was checked, key findings, caveats,
conclusion), then `STATUS: OK|DEGRADED|FAIL` and `NEXT_ACTION: …`.

- `STATUS: OK` — every attempted check produced evidence. Relay the findings as they are.
- `STATUS: DEGRADED` — at least one step failed or a field was absent. The degradation log names the
  step, the error class and the guidance. Relay it faithfully; the affected conclusion stays unverified.
- `STATUS: FAIL` — no usable conclusion (a core query failed or input was rejected). Fix the stated
  cause and re-run; do not substitute an assumption for the missing data.

Common failures and what to tell the customer:

- `NoPermission` / `ImplicitDeny` on a read step — the RAM identity lacks that action. Name the missing
  action and quote the minimal statement from `references/ram-policies.md`. Never broaden it to a
  wildcard and never substitute a broader policy.
- Resource not found in the region — the resource may live in another region or another account.
  Cross-account shared disks are outside this skill's visibility; ask the customer for the owner account
  and region rather than concluding absence.
- Empty disk list — a valid finding. Report it; never react with a write.

## Reference material

- `references/shared-disk-guide__multi-attach-prerequisites.md` — the prerequisite chain, per-condition evidence source.
- `references/shared-disk-guide__nvme-image-check.md` — image NVMe driver and attribute self-check: commands, expected
  readings, manual-only adaptation path, execution boundary statement.
- `references/shared-disk-guide__disk-serial-mapping.md` — device-to-serial reconciliation procedure and paste-back template.
- `references/shared-disk-guide__symptom-triage-and-handoff.md` — triage table, neighbouring-symptom handoffs, phrasing.
- `references/ram-policies.md` — exact read-only actions; no wildcards.

## Known limitations (state them when relevant)

- Family capability verdicts rest on a small evidence-backed table; an unlisted family is UNKNOWN and
  must be checked against the official multi-attach document, never inferred.
- No error-code catalogue is wired in for this tier: triage is by customer-described symptom, so an
  unrecognised error string is reported as unverified instead of being mapped to a cause.
- Readings that only exist inside the guest (kernel config, plugin verdict, `/dev` serials) require the
  customer to run the printed self-checks; without them the output is "pending verification", not a
  conclusion.
- Documentation links were captured during analysis and are not re-fetched at runtime; re-open a link
  before quoting it to a customer.
