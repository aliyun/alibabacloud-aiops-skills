# LVM, custom images and snapshots: the specification questions

These are documentation-interpretation questions, not faults. They appear inside
this skill because they are asked in LVM terms, and answering them wrongly sends
customers looking for a failure that does not exist. The operations themselves
(creating, sharing or applying an image, replacing an operating system) belong to
other skills and are never performed here.

## "My new instance has standard partitions where I had LVM"

Expected behaviour, not damage. The Alibaba Cloud image specification requires that
disks in a custom image are not managed with LVM, so the image creation process
converts an LVM layout into standard partitions automatically. Nothing was lost;
the layout was normalised.

Consequences worth stating explicitly, because customers discover them later:

- **Running services are unaffected.** The conversion happens in the image, not in
  the source instance.
- **The new instance's disks still support online expansion with no restart**, but
  the in-guest work is now the non-LVM path: grow the partition, then grow the
  filesystem. `pvresize` and `lvextend` no longer apply, and looking for them is a
  dead end. That chain belongs to `alibabacloud-ecs-disk-expand-diagnosis`.
- **A swap volume that lived on LVM is not carried over.** The new instance needs
  swap reconfigured by hand, which is a change the customer performs.
- Official reference for the partition requirement:
  https://help.aliyun.com/zh/ecs/user-guide/cloud-marketplace-mirror-specification.md
  and the disk partition section at
  https://help.aliyun.com/document_detail/2489671.html
- Swap reconfiguration:
  https://help.aliyun.com/zh/ecs/support/how-do-i-configure-the-swap-partition-of-a-linux-instance

Advice that prevents the question: if a machine is going to become an image, do not
build its data layout on LVM in the first place.

## "Can I make a data disk snapshot into the system disk?"

No, and this is the answer that ended one recorded ticket. The rule is directional:

| Snapshot source | Can it produce a custom image? | What it can do |
|---|---|---|
| System disk | yes | Become a new instance's system disk, or replace the OS through imaging. |
| Data disk only | **no** | A data disk can be built from it, attached somewhere, and the data extracted or migrated. |

So the recovery path after a system disk becomes unbootable is: create a disk from
the data-disk snapshot, attach it to a working instance, and copy the data out, or
migrate to a new instance. It is not "convert the data disk into a system disk".

This is a branch the read-only evidence can settle in one query instead of a
question-and-answer round: `DescribeSnapshots` reports each snapshot's source disk
type. If every snapshot on the account for that disk is a data-disk snapshot, the
image route is closed before the customer tries it.

Creating a custom image from a snapshot, rolling a snapshot back, and replacing a
system disk are write operations outside this skill. Report which branch applies,
name the owner, and stop.

## "Will this skill take a backup for me first?"

No. The habit in a manual support flow is for the supporter to take the snapshot
after the customer authorises it. This skill does not create snapshots at all; it
guides the customer to take one in the console, and it verifies afterwards with
`DescribeSnapshots` that the snapshot exists, is usable, and predates the change.

Reporting the rollback point is part of the diagnosis, not an optional extra: a
customer advised to run `pvresize` or a filesystem repair with no snapshot has been
advised badly. Say whether a snapshot exists, when the newest one was taken, and
what kind.

## What the cloud can and cannot see here

| Question | Answerable from cloud queries alone | Needs guest readings or the customer's account of events |
|---|---|---|
| How large is the disk now? | yes | |
| Does the OS see that size? | | yes |
| Is the layout LVM or standard partitions? | | yes |
| Is a snapshot available, and of which disk type? | yes | |
| Was the filesystem damaged by an interrupted operation? | | yes |
| Which commands, or which generated script, already ran? | | only the customer knows |

The right move when a question falls in the second column is to say so and ask, not
to infer the answer from the first column.
