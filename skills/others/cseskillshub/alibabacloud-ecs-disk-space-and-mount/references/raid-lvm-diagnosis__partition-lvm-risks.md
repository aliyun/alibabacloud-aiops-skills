# Partition operations that destroy LVM, and the stop-loss order

Three distinct damage shapes appear in the ticket record for this problem domain.
All three are caused by an operation at the partition layer that did not account
for the LVM metadata underneath. In every case the correct first response is to
stop, not to try the next command.

This skill classifies the shape read-only. It performs no repair. Recovery work
beyond classification belongs to the customer's own decision with a rollback point
in place, or to the snapshot recovery and boot repair skills.

## Shape 1: a scripted `fdisk` rebuild with the wrong start sector

**How it happens.** A resize procedure that recreates a partition in `fdisk` must
recreate it with *exactly* the original starting sector; only the end sector
changes. A script that lets `fdisk` pick the first available sector instead starts
the new partition at a different offset, which moves where LVM believes the volume
group's data begins. The result is a volume group that is no longer recognised and
a data disk that will not mount.

In the recorded case the starting sector should have been 63 and the generated
script used 63504. The customer had run a script produced by an AI assistant on a
schedule; nobody had reviewed it.

**How to recognise it read-only.** `fdisk -l` shows the partition's actual start
sector. Compare it against the value the layout requires. `pvs` reports no physical
volume, or reports one at a size that no longer corresponds to any device, while
`lsblk` shows the partition existing at roughly the right size. That combination
means "the data is probably still there under a wrong offset", not "the data is
gone".

**What the customer must do.** Stop further writes to the disk. Take a snapshot now,
before any repair attempt, so the current state is recoverable. Then recover by
recreating the partition entry with the original start sector, or restore from the
snapshot on a separate instance. The second option is the one this skill can point
at; the first is a decision for a human with the disk in front of them.

**Preventive advice worth giving unprompted.** Any partition operation scripted by a
generated program should be dry-run against a snapshot-created instance first.

## Shape 2: `sgdisk -g` MBR-to-GPT conversion over a live volume group

**How it happens.** Documentation for expanding a disk past 2 TiB tells the reader
to convert the partition table from MBR to GPT. Running `sgdisk -g` blanks the
existing partition table entries and writes a fresh protective GPT. The LVM members
referenced by the old table lose their entries, so the volume group stops being
found even though nothing on the data blocks was touched.

**Recorded case.** A 2 TiB data disk was taken to 2.5 TiB, the customer followed a
conversion document, and reported that after `sgdisk -g /dev/vdb` the "LVM seemed to
fail" and they did not dare continue. The support ticket was closed without a
resolution. The customer's instinct not to continue was the correct one, and it is
the behaviour this skill reinforces.

**How to recognise it read-only.** `parted <device> print` reports the table type as
GPT where the layout was built as MBR, or reports no usable partitions. `blkid` still
reports the underlying devices as `LVM2_member`. That difference is the useful
signal: signatures intact means the group can most likely be re-imported or the
partition table restored; signatures absent means the metadata region itself was
overwritten.

**What the customer must do.** Issue no further conversion or table-writing command
on that disk, including a repeated attempt of the same one. Snapshot the disk before
trying anything. Restore the previous partition table from a backed-up copy or from
the snapshot; GPT keeps a backup header at the end of the device, and a human
recovering this will use that, not this skill. Note that if the disk was one of
several treated identically, all of them need the same pause.

## Shape 3: `fdisk` deleting the LVM type label on a system disk

**How it happens.** The partition type code marks a partition as an LVM member.
Editing it away, or deleting and recreating the partition without restoring the
type, leaves the volume group unimportable at boot. On a system disk whose root
lives on LVM, the instance then fails to come up.

**Recorded case.** The customer deleted the LVM label on the system disk with
`fdisk`; the instance would not boot. They built a data disk from a snapshot and
attached it to another instance to work on it, then asked whether that data disk
could be made back into the original instance's system disk. It could not: see
`references/raid-lvm-diagnosis__image-spec-lvm.md` for the rule that a data disk snapshot cannot become
a custom image.

**How to recognise it read-only.** `fdisk -l` shows a partition whose Id is not
`8e` (Linux LVM) where the layout expects one, and `blkid` on that partition still
reports `LVM2_member`. Restoring the type code is a one-line change, but it is a
write to the partition table and therefore a human operation on a machine that is
already down.

**Where this skill stops.** Boot recovery, attaching the disk to a rescue instance,
and rebuilding the system disk are outside it. It can state which of these shapes
the customer has, which is what determines the recovery path and prevents the
wrong-document-following that caused the problem in the first place.

## The repair boundary

Filesystem repair is never performed, generated as a ready-to-run command, or
presented as a safe default. `xfs_repair`, `fsck` and their forced options can
discard data to regain consistency; that trade-off is a human decision made with a
rollback point available and the risk accepted out loud.

What read-only evidence *can* establish, and what the report should say:

- Whether the filesystem is mounted at all, from `findmnt`.
- Whether a stale process still holds the device. A repair attempt that reports the
  device is busy is usually not a corruption symptom at all: it is the hung `mount`
  from the interrupted operation still sitting in the process table. That is why
  "device is busy" is a symptom phrase for this skill, and why the order of the
  human steps matters: clear the leftover process first, then repair, then mount,
  then grow.
- Whether a rollback point exists, and whether it predates the damage. With no
  snapshot, say plainly that the first step is to take one and that the damage
  state itself is the thing being preserved.

## The three rules to repeat in every case

1. **Snapshot first**, taken by the customer in the console, before any repair or
   rebuild attempt. A damaged-but-consistent disk is recoverable; a half-repaired
   one often is not.
2. **Stop writing.** No further partition-table, conversion, format or mount-attempt
   sequence until the structure readings have been reviewed.
3. **Ask what has already been run.** In this domain the customer's command history
   is diagnostic data, and the cloud API cannot see any of it.
