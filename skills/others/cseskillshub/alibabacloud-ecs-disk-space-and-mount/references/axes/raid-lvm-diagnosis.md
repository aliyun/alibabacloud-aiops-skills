---
name: alibabacloud-ecs-raid-lvm-diagnosis
description: |
  Read-only diagnosis for Alibaba Cloud ECS disks whose LVM volumes or RAID
  arrays misbehave: an expansion that never reaches the filesystem, a volume
  group lost after a partition change, or a logical volume that will not
  mount. Compares cloud disk evidence with in-guest readings, names the
  broken layer, and returns manual steps for a human.
  Use when the customer reports an LVM or RAID volume problem on ECS.
  Triggers:
  - disk still shows the old size after a resize
  - data disk will not mount
  - device is busy when mounting
  - volume group not found
  - logical volume or lvm gone after fdisk or sgdisk
  - pvresize lvextend xfs_growfs did not grow the filesystem
  - raid array or mdadm member missing
  Do NOT use for non-LVM partition resizing with growpart (use
  alibabacloud-ecs-disk-expand-diagnosis), snapshot rollback or data
  recovery, image or OS replacement, or website reachability problems.
---

## What this skill does

A customer reports a **symptom** about a disk that is managed with LVM (or, less
often, with software RAID). This skill turns that symptom into an evidence-based
verdict about **which layer of the storage chain is not doing what the customer
expects**, and returns the exact steps a human must run to fix it.

The chain has four capacity layers, and a resize is only complete when all four
agree:

```
cloud disk  ->  block device / partition  ->  PV and VG  ->  LV  ->  filesystem
```

Most tickets in this domain come from confusing "the console resize finished"
with "all four layers finished". This skill exists to separate those two
statements with readings rather than opinion.

Permission model (RO plus guidance):

1. Read-only cloud queries run automatically.
2. In-guest read-only diagnostics may be run **only** through a supervised
   channel (Workbench or Cloud Assistant operated by a human supporter), **only**
   for the whitelisted commands below, and **only** after the customer has been
   told the exact command, its scope, its read-only nature and its reversibility,
   and has confirmed that one command. One confirmation covers one command.
3. **No change of any kind.** Everything that alters state is returned to the
   customer as manual steps, which this skill then re-verifies read-only.

## ABSOLUTE PROHIBITION

This skill is read-only. It MUST NOT generate, write or execute any state
changing call - including `Modify*`, `Create*`, `Delete*`, `Release*`, `Reset*`,
`Replace*`, `Attach*`, `Detach*`, `Reboot*`, `Start*`, `Stop*` - and it MUST NOT
run, or hand over a ready-to-run form of, any command that writes.

Specifically excluded, with no exceptions and even when the customer asks
directly:

- **No filesystem repair** - `xfs_repair`, `fsck` and similar are never run or
  issued as a blind command. See `references/raid-lvm-diagnosis__partition-lvm-risks.md`.
- **No partition, PV or LV change** - no `fdisk`, `sgdisk`, `parted` write,
  `pvresize`, `lvextend`, `lvcreate`, `vgcfgrestore`, no filesystem grow command.
- **No mount changes** - no `mount`, `umount`, no `/etc/fstab` edit.
- **No instance restart**, not even from inside the operating system.
- **No snapshot or image creation** - the customer takes a snapshot themselves in
  the console; this skill only checks whether one already exists.

Where the answer genuinely requires a change, output the steps, state the risk,
say who should run them, and re-verify afterwards. Never perform them.

## Execution principle

Verify the credential first, then run the diagnosis **only** through the single
entry point:

```
python3 scripts/axes/raid_lvm_diagnosis/sts_token.py [--json]
python3 scripts/axes/raid_lvm_diagnosis/raid_lvm_diagnosis.py --region <RegionId> \
    (--instance-id <InstanceId> | --disk-id <DiskId>) \
    --symptom "<the customer's own wording>" \
    [--guest-file <file holding the pasted readings>] [--json]
```

`sts_token.py` reports whose account the evidence will cover, so the scope of
every later statement is explicit; when it fails, follow its guidance to
configure the CLI credential chain and never ask for a key instead.

Both scripts end with a `STATUS:` line and a `NEXT_ACTION:` line. Transcribe
them as reported. Do not assemble Alibaba Cloud CLI commands by hand, do not
call an API outside the entry point, and do not invent a value for anything the
queries did not return. The entry point refuses every action that is not on its
read-only allow-list. Facts come from returned data or from `references/` -
never from recall.

The scripts directory holds code only; every table and knowledge entry is
embedded in `scripts/axes/raid_lvm_diagnosis/_constants.py`, and the same content is documented in
`references/` for reading.

## Inputs

| Input | Required | Notes |
|---|---|---|
| `RegionId` | yes | Ask first; a disk is never visible outside its own region. |
| `InstanceId` or `DiskId` | at least one | When the customer knows neither, ask for a console screenshot or the instance name before proceeding. |
| Symptom wording | yes | Drives scenario routing; use the customer's own words, not a root cause. |
| Pasted guest readings | optional | Required to place the break in the chain; the cloud API cannot see inside a running operating system. |

## Workflow

1. **Classify the symptom before touching any API.** Website and reachability
   wording that merely contains the letters `lvm` is a false hit: hand it off and
   run nothing.
2. **Collect cloud evidence automatically** with the three read-only queries
   declared in `references/ram-policies.md`: instance state, disk capacity and
   attachment, snapshot baseline including each snapshot's source disk type.
3. **Obtain the guest readings.** Ask the customer to run the tier-2 checklist
   and paste the output; or run a whitelisted tier-1 read through the supervised
   channel, but only after the confirmation gate below.
4. **Reconcile the layers** and name the first comparison that does not line up.
   A comparison missing a reading on either side is reported as *pending
   readings* - never as a conclusion.
5. **Report**: verdict, evidence table, manual steps for the broken layer, the
   risk statement including snapshot-first advice, the handoff if the fix belongs
   elsewhere, and the re-verification items.
6. **After the customer has acted**, re-run the same read-only comparison to
   confirm the change took effect.

## Confirmation gate for in-guest reads

Before **any** in-guest command runs, state all four and get confirmation: the
exact command text, what it reads, that it is read-only, and whether it is
reversible (for a pure read: it changes nothing, so reversal does not apply).
Confirmation is valid for that one command only. A blanket prior authorization
covers only the commands it names explicitly.

**Tier 1 - may be run through the supervised channel after confirmation:**

| Command | What it establishes |
|---|---|
| `findmnt` | Which device is mounted where, with filesystem type. |
| `df -h` | Filesystem-layer capacity actually in use. |
| `df -i` | Inode exhaustion, which looks like a full disk with space left. |
| `stat <mount-point>` | Device number, to tie a mount point back to a volume. |

**Tier 2 - read-only, but NOT on the low-risk whitelist, so never executed by
this skill by any channel.** These are printed as a checklist for the customer to
run themselves, and the pasted text is what the diagnosis parses:
`lsblk`, `pvs`, `vgs`, `lvs`, `blkid`, `fdisk -l`, `parted <device> print`,
`cat /proc/mdstat`.

Do not claim this skill can read LVM structure on its own. If a request needs a
tier-2 read and the customer cannot provide it, say so and degrade.

## Degradation

Return `STATUS: DEGRADED` - never a silently weaker answer - when a query fails,
returns nothing for the supplied identifiers, the Cloud Assistant agent is
offline, the channel is unavailable, or authorization is missing. Record what is
missing, fall back to asking the customer to paste the readings, and mark any
conclusion that depends on them as pending. Return `STATUS: FAIL` only when no
evidence at all could be collected.

## Authentication failures

Report the **specific missing action** plus the smallest policy snippet from
`references/ram-policies.md`, and use the literal codes `NoPermission` and
`ImplicitDeny`. Never ask the customer to paste a credential and never handle one
in this skill: credentials come from the configured CLI credential chain.

## Observability

Each run generates one 32-character hexadecimal session id from `uuid4().hex`, and
every API call of that run carries it as a User-Agent in this exact template:

```
AlibabaCloud-Agent-Skills/{skill}/{session-id} skill-version/{skill-version}
```

In every actual call `{skill}` resolves to `alibabacloud-ecs-raid-lvm-diagnosis`
and `{session-id}` is the per-run 32-char hex id generated above. The id is
attached through the `--user-agent` flag inside the shared CLI layer,
so all calls of one diagnosis can be correlated. Every invocation also sets a
per-call timeout, uses an argument list rather than a shell, discards stdin, and
masks credential values in any error text before it can reach a log or a report.

## Handoff boundaries

| Signal in the symptom | Owner |
|---|---|
| Plain partition or growpart resizing on a non-LVM disk, missing toolchain on an old OS, swap reconfiguration | `alibabacloud-ecs-disk-expand-diagnosis` |
| Actually rolling back a snapshot, cross-disk recovery, rescue instance work | snapshot rollback / system disk recovery (write class, human) |
| Building, sharing or applying a custom image; replacing the operating system | image and OS replacement (write class, human) |
| Data disk not attached or not initialised, no volume group involved | disk attach and in-system identification |
| Instance will not boot after the damage | system boot recovery (human) |
| Website or cross-border reachability, including a domain containing `lvm` | website and network reachability |

This skill still answers the *specification* question that sits inside the image
boundary - why an LVM layout becomes standard partitions during image creation -
because that is documentation interpretation, not an image operation. See
`references/raid-lvm-diagnosis__image-spec-lvm.md`.

## References

- `references/raid-lvm-diagnosis__guest-readonly-commands.md` - tier-1 and tier-2 command tables, per
  command output parsing, and the refusal rule.
- `references/raid-lvm-diagnosis__lvm-expand-chain.md` - four-layer comparison table, per-layer break
  signatures, `ext4` versus `xfs` differences, and the step sequences a human
  runs.
- `references/raid-lvm-diagnosis__partition-lvm-risks.md` - the three damage shapes seen in tickets
  (wrong `fdisk` start sector, `sgdisk` MBR to GPT conversion, deleted LVM type
  label), stop-loss order and the repair boundary.
- `references/raid-lvm-diagnosis__image-spec-lvm.md` - image specification, hot expansion afterwards,
  swap, and the data disk snapshot limitation.
- `references/raid-lvm-diagnosis__ticket-evidence.md` - the eleven ticket records behind every claim
  above, including which dialogues were and were not verified.
- `references/ram-policies.md` - the exact read-only actions and minimal policy.
