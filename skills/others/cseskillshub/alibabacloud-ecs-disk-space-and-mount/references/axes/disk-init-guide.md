---
name: alibabacloud-ecs-disk-init-guide
description: |
  Guides ECS cloud-disk re-initialization and system-disk reset: non-mutating cloud queries, confirmation-gated in-guest inspection and snapshot backup, and manual console steps for destructive actions.
  Triggers: use when the customer wants to "reset the server to its original state", "re-initialize or format the disk", or "replace the system disk"; the Re-initialize Disk button is greyed out; re-initialization fails with "the source snapshot used to create the disk was deleted"; a new data disk is not visible in the OS or shows offline; a data disk is not mounted after a reset.
  Do NOT use: resize capacity the OS does not show (alibabacloud-ecs-disk-expand-diagnosis), rolling a disk back to a snapshot to recover data (alibabacloud-ecs-disaster-recovery-snapshot), an instance that will not boot (alibabacloud-ecs-instance-state-diagnosis), slow disk IO, disk-full or inode cleanup, or security incident handling.
---

# ECS Cloud Disk Re-initialization and System Disk Reset Guide

This skill answers one symptom axis only: **putting an ECS cloud disk back into a
clean, usable state** — re-initializing a system or data disk, resetting the
operating system to its original image, making a newly purchased data disk
visible and mounted inside the guest, and recovering the attachment and
environment relationships after a reset.

Everything stated as fact comes from either (a) a cloud API response collected by
`scripts/axes/disk_init_guide/disk_init_guide.py`, or (b) a knowledge file under `references/`. Never
answer from memory about a customer's resources.

## 1. What this skill does and does not do

| In scope | Out of scope (recognize, then hand off) |
|---|---|
| Pre-check before re-initializing a disk: instance power state, disk role and category, source snapshot/image availability, entry-point guidance, billing guidance | Expanding or shrinking a disk after a resize, "disk cannot be shrunk" |
| Failure analysis: "the source snapshot used to create the disk was deleted", greyed-out entry, repeated failures | Instances that cannot boot or drop into emergency mode (`sulogin`) |
| New/purchased data disk made usable inside the guest: partition, file system, mount, drive letter | Disk IO latency and performance-below-spec |
| Post-reset recovery chain: environment redeploy, data-disk re-mount, `/etc/fstab` cleanup, cloud-init marker | Filling up disk capacity or inode usage, file-level cleanup |
| Snapshot-first backup guidance and billing facts | Security incident handling: intrusion, ransomware, port blocking by platform policy |
| Concept boundaries: re-initialize vs roll back a snapshot vs replace the operating system | In-guest automation, application-level initialization, certificate questions |

Hand-off wording and target skills are in `references/disk-init-guide__handoff-boundaries.md`.

## 2. Permission model

This skill is **not** a strictly non-mutating skill, and it does not claim to be.
It operates on three explicitly separate layers:

1. **Cloud inspection actions** (`ecs:DescribeInstances`, `ecs:DescribeDisks`,
   `ecs:DescribeSnapshots`, `ecs:DescribeInvocations`, `sts:GetCallerIdentity`)
   are executed automatically by the script. They return metadata only.
2. **Confirmation-gated actions** (the ECS `RunCommand` and `CreateSnapshot`
   actions, and creating one new file under `/tmp`): the script refuses to run
   them until the caller passes an explicit confirmation flag. See section 3.
3. **Destructive actions: never executed by this skill.** Only printed, human
   console steps plus the risk statement.

### ABSOLUTE PROHIBITION

- The agent MUST NOT generate, print for copy-paste execution, or run any
  mutating call beyond the two gated actions listed in section 2 item 2. Never
  touched, in any form: disk re-initialization, system-disk (image) replacement,
  instance stop, start or reboot, snapshot deletion, modification of any disk or
  instance attribute, disk attach or detach, in-guest partitioning, formatting
  or mounting, refund requests, and any capacity shrink.
- The ECS `RunCommand` action MUST only be used to dispatch **one** command
  that appears verbatim in the inspection whitelist in section 4. Anything
  outside the whitelist MUST be refused, even if the customer asks twice.
- Partitioning, formatting, bringing a disk online, mounting, editing
  `/etc/fstab`, stopping the instance, and clicking Re-initialize are performed
  **by the customer in the console or in their own remote session**. State this
  explicitly: the assistant has no authority to format a customer disk.
- Never ask for, accept, print, or store an AccessKey pair or a token. The
  script uses the default credential chain of the local CLI profile only.

## 3. Confirmation gate (mandatory wording)

Before each `guest-check` or `snapshot-backup` run, the agent MUST tell the
customer, in one message and **before** running anything:

1. **exact** command or action that will be issued (single command per run);
2. which resource it touches (instance ID or disk ID, region);
3. that the command only reports state and changes nothing inside the guest, or,
   for a snapshot, that it creates a new billable object;
4. whether the effect is reversible (a snapshot can be deleted by the customer in
   the console; an accidental formatting cannot be undone);
5. then **wait for an explicit yes**.

Confirmation applies to that one run only. A new command needs a new
confirmation. If the customer declines, fall back to asking them to paste the
output of the equivalent command they run themselves, and mark the report
`STATUS: DEGRADED`.

## 4. Inspection command whitelist

`scripts/axes/disk_init_guide/disk_init_guide.py guest-check` dispatches **one** command per
invocation and rejects anything whose leading command is not listed here.

| OS | Allowed command | Accepted example | What it proves |
|---|---|---|---|
| Linux | `df -h` | `df -h` | which file systems are actually usable, and their sizes |
| Linux | `findmnt` | `findmnt /data` | what is mounted now, including a data disk that is not mounted |
| Linux | `stat` | `stat /dev/vdb` | whether a device node or file exists, its size and type |
| Linux | `ls` | `ls /dev` | presence of the expected device nodes |
| Linux | `wc -l` | `wc -l /etc/fstab` | line count of a file, as a stale-entry indicator |
| Windows | `Get-Volume` | `Get-Volume` | operable volumes, their size, file system, health |
| Windows | `Get-PSDrive` | `Get-PSDrive` | drive letters visible to the session |

Arguments are accepted only as plain paths or names. The script refuses a command
that contains a shell operator (`;`, `|`, `&`, `$`, a backquote, a redirection or
a line break) or a wildcard, because Cloud Assistant runs the content through a
shell and this skill must never become a way to execute something else. A refusal
changes nothing on the instance: re-run with one whitelisted command and no
operators.

Deliberately **not** whitelisted, even though they are non-mutating: `lsblk`,
`blkid`, `cat /etc/fstab`, `Get-Disk`. If those readings are needed, ask the
customer to run them and paste the output, and record the gap in the report.
`Get-Volume` may not expose an offline disk that has no volume yet: prefer
`Get-PSDrive` plus a customer-supplied Disk Management screenshot, and mark the
confidence of any "the disk is offline" statement accordingly.

## 5. Entry points

### Prerequisites

- The `aliyun` CLI installed and a profile configured locally with
  `aliyun configure`. The script shells out to that CLI using its default
  credential chain only; it never accepts, reads or stores a key inside the
  session, and it never asks the customer to paste one.
- Python 3.7 or newer. The scripts use the standard library exclusively, as
  stated in `scripts/requirements.txt`.
- The RAM actions listed in `references/ram-policies.md`. The two gated actions
  are optional: without them the affected modes degrade instead of failing.
- Run `identity` first. If it cannot resolve the calling account, stop and tell
  the customer to fix the local CLI profile; do not continue and present
  unverified resource facts.

Run everything through the single entry script; do not compose CLI calls by hand.

```
python3 scripts/axes/disk_init_guide/disk_init_guide.py identity
python3 scripts/axes/disk_init_guide/disk_init_guide.py precheck       --region-id <region> --instance-id <id>
python3 scripts/axes/disk_init_guide/disk_init_guide.py reinit-failure --region-id <region> --disk-id <id> [--snapshot-id <id>]
python3 scripts/axes/disk_init_guide/disk_init_guide.py guest-check    --region-id <region> --instance-id <id> --os linux --command "wc -l /etc/fstab" --confirm
python3 scripts/axes/disk_init_guide/disk_init_guide.py snapshot-backup --region-id <region> --disk-id <id> --confirm
python3 scripts/axes/disk_init_guide/disk_init_guide.py checklist      --region-id <region> --os linux
python3 scripts/axes/disk_init_guide/disk_init_guide.py handoff        --symptom "<the customer's own words>"
```

`checklist` also accepts `--out-file <new-path-under-/tmp> --confirm` to save the
list as a file; the script refuses an existing path, so it can never overwrite
anything.

`--region-id` is required on every mode except `identity`, whose STS call is
global rather than region-scoped, and `handoff`, which calls no API at all.
`precheck` also needs `--instance-id` or `--disk-id`: it refuses to run unscoped
rather than walk every disk of a region.
`guest-check` additionally needs `--os`, `--command` and, to actually dispatch,
`--confirm`; `snapshot-backup` needs `--disk-id` and `--confirm`. A global
`--log-level DEBUG|INFO|WARNING|ERROR` goes **before** the mode name. The script
prints the region, account UID label, and every parameter it filled in on its
own, so no value is implicit.

## 6. Decision tree

1. **Ask for region plus instance ID (or disk ID)** before any query.
2. **Entry not found / button greyed out** -> `precheck`. If the instance is
   `Running`, the answer is the stop requirement, not a bug. See
   `references/disk-init-guide__init-precheck.md`.
3. **Re-initialization reported as failed** -> `reinit-failure`. The script
   compares the source snapshot and image of the disk against
   `DescribeSnapshots`. If the source snapshot is gone, the only supported path
   is a new image plus redeployed environment; the disk cannot be re-initialized
   back to its original image. See `references/disk-init-guide__reinit-failure.md`.
4. **Disk not visible inside the OS** -> `precheck` for the attachment fact, then
   one whitelisted `guest-check`, then the matching step card:
   `references/disk-init-guide__data-disk-init-linux.md` or `references/disk-init-guide__data-disk-init-windows.md`.
   Post-resize capacity that is not reflected is a hand-off, not this skill.
5. **Before any data-clearing step** -> snapshot first:
   `references/disk-init-guide__snapshot-first-and-billing.md`, then `snapshot-backup` with the
   confirmation gate, or the manual console path if declined.
6. **After the reset** -> `references/disk-init-guide__post-reset-checklist.md`: environment
   redeploy, data-disk re-mount and `/etc/fstab` hygiene, the stable public IP and
   disk ID facts, and the repeated setup-screen symptom that points at cloud-init.
7. **Anything that is not a disk initialization or reset question** -> run
   `handoff --symptom "<the customer's own words>"`. It matches the wording
   against the shipped boundary tables and names the destination plus the
   sentence to say: a reset is not a clean-up, a rolled-back snapshot restores
   the malware that was already in it, a platform penalty is not lifted by
   re-initializing, and capacity added by a resize is a different axis. When
   nothing matches it says so instead of guessing. Full table in
   `references/disk-init-guide__handoff-boundaries.md`.

## 7. API whitelist

The allowed actions are exactly those in `related_apis.yaml` and
`references/ram-policies.md`. Any action outside this list MUST be refused,
including when the customer requests it as a shortcut. The prohibited operations
described in section 2 appear in this package **only** as manual console steps
and help-document links in the knowledge files; no API other than the seven
declared in `related_apis.yaml` is referenced anywhere in it.

If a call fails with `NoPermission` or `ImplicitDeny`, report the exact missing
action and point to the minimal policy snippet in `references/ram-policies.md`.
Sub-accounts that cannot grant access are a known pattern: collect the instance
ID and hand off instead of retrying.

## 8. Evidence discipline

- Quote only values returned by the script or facts present in `references/`.
- An empty result is a finding, not a guess: say the resource was not found in
  that region, and name the region searched.
- Windows file systems have no inode counter: any MFT or inode claim for NTFS must
  be labelled as low confidence.
- Close every report with the script's own `STATUS:` line and its `NEXT_ACTION:`
  line, verbatim, plus the console entry the customer should use.

## Observability

Each run derives a new session identifier from `uuid.uuid4().hex` — a
32-character lowercase hex string, generated once per run — and attaches it to
every CLI call through the `--user-agent` flag, so customer-facing calls are
traceable end to end:

```
--user-agent AlibabaCloud-Agent-Skills/{skill-name}/{session-id} skill-version/{skill-version}
```

`{skill-name}` is always `alibabacloud-ecs-disk-init-guide`, and `{session-id}`
is the 32-character hex value derived for that run. The template and the flag
are implemented once, in `scripts/axes/disk_init_guide/_cli.py`, which adds the header for each
subprocess call; the HTTP `User-Agent` field of the request is therefore
identical across every action in one run. No credential material is ever part
of the identifier, and error text is scrubbed before it is printed.

## 10. Knowledge files

- `references/ram-policies.md` — concrete actions, minimal policy snippets
- `references/disk-init-guide__init-precheck.md` — stop requirement, entry path, billing facts
- `references/disk-init-guide__reinit-failure.md` — deleted source snapshot and image dependency
- `references/disk-init-guide__data-disk-init-linux.md` — partition, file system, mount, fstab
- `references/disk-init-guide__data-disk-init-windows.md` — online, initialize, new volume
- `references/disk-init-guide__post-reset-checklist.md` — re-mount, fstab, cloud-init, stable IDs
- `references/disk-init-guide__snapshot-first-and-billing.md` — snapshot before any clearing step
- `references/disk-init-guide__handoff-boundaries.md` — re-initialize vs rollback vs resize vs security
