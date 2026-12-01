# Snapshot before anything is cleared, and what a snapshot costs

This file answers two questions that show up in almost every ticket of this
family: "can I get the files back afterwards?" and "how much does the backup
cost?".

## The rule

No step that clears data may be recommended, planned or executed before a
snapshot of every affected disk has reached the `accomplished` state. That
includes a system-disk reset, a data-disk re-initialization, and any in-guest
format the customer performs by hand. The order is fixed:

1. establish which disks hold data that is not reproducible;
2. create one snapshot per such disk, with a name that identifies the intent
   (`pre-reinit-...` is what `snapshot-backup` writes);
3. wait until `DescribeSnapshots` reports `accomplished`, not `progressing`;
4. only then walk the customer through the destructive step.

If the customer declines the backup, record that decision in the report as an
evidence gap and say plainly that the data is then unrecoverable. Do not
proceed as if a baseline existed.

## What a snapshot does and does not protect

| Situation | Covered by a pre-reset snapshot? |
|---|---|
| Files on the disk being reset, wanted back later | Not by the reset itself — a snapshot **from** that disk can be used to create a new disk, or rolled back by the separate rollback workflow (`handoff-boundaries.md`) |
| The system disk after a reset | The snapshot keeps the pre-reset image; the reset does not delete existing snapshots |
| A snapshot that was the *source* of the disk | Deleting it blocks re-initialization; this is the dominant failure cause in `reinit-failure.md` |
| A local disk (`local_*` / `ephemeral*` category) | Snapshots of local disks are not the same mechanism; treat the content as disposable |
| Files only inside the guest's own mount namespace | A cloud snapshot is block-level; if a file is not on a cloud disk it is not in the snapshot |

## Billing, stated with the required hedge

- Re-initializing a disk and resetting the OS of an existing instance carry **no
  task fee**.
- **Snapshots are billed separately**, by used capacity, in addition to the disk
  itself.
- A figure that appeared in ticket dialogues for the China-site standard
  snapshot storage rate is **0.12 CNY per GB per month**. Treat it as an
  illustration, not a quote: confirm the current published rate at
  <https://help.aliyun.com/zh/ecs/product-overview/snapshots-1> before telling a
  customer what they will pay, and note that regional prices differ.
- Rough arithmetic to say out loud so the customer can decide: a 100 GB disk
  with a full first snapshot is on the order of tens of CNY per month at that
  illustrative rate; incremental snapshots of an unchanged disk cost far less
  because only changed blocks are stored.
- Snapshots keep accruing cost after the reset. Tell the customer which ones to
  keep and point them at the deletion guide
  <https://help.aliyun.com/zh/ecs/user-guide/delete-a-snapshot-1> once they no
  longer need the baseline. Deleting the last snapshot of a custom image is
  blocked until the image itself is removed
  (<https://help.aliyun.com/zh/ecs/user-guide/delete-a-custom-image>).

## "I only want to keep a few folders"

Customers frequently ask whether the reset can preserve two directories. It
cannot — the operation is whole-disk. Offer the copy-first paths instead, all of
them performed by the customer:

- download via FTP/SFTP or a mounted object-storage tool before the reset;
- copy to a second data disk that will not be re-initialized;
- create a snapshot now, perform the reset, then create a **new** disk from that
  snapshot temporarily to extract the files.

Say explicitly that after the reset completes there is no supported way to read
the old blocks; this is the point where an unmade backup becomes a real loss.

## What `snapshot-backup` does

`snapshot-backup` is the one write action in this skill besides the gated
in-guest check. Before it runs it prints the announcement (disk, region, name,
recurring cost, that the snapshot is billed separately) and requires `--confirm`
as the record that the customer approved creating a billable snapshot; the
approval is valid for that single call only. It
does not poll the snapshot to completion — a fresh snapshot takes minutes, so the
follow-up query is `DescribeSnapshots` in a later `precheck` or `reinit-failure`
call. Creation steps for the customer are documented at
<https://help.aliyun.com/zh/ecs/user-guide/create-a-snapshot-of-a-disk> and
<https://help.aliyun.com/document_detail/25455.html>.
