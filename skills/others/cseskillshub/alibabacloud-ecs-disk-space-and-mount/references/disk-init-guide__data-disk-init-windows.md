# Making a data disk usable inside a Windows guest

Symptom: the disk is visible in the ECS console, but in the instance there is no
new drive letter, or Disk Management shows the disk as **offline** or
**not initialized**. This is the normal state of a newly purchased disk, not a
fault: a Windows guest does not adopt a new disk automatically.

## What the skill may look at

One approved command at a time, from the Windows whitelist:

| Command | What it answers |
|---|---|
| `Get-Volume` | the volumes the OS can see, their size, file system and health |
| `Get-PSDrive` | the drive letters actually presented to the session |

Limits worth stating in the report:

- `Get-Volume` may not list a disk that has no volume yet, so "no output" does not
  prove "no disk". `Get-Disk` would show the offline flag but is **outside** the
  whitelist this skill executes: ask the customer for a Disk Management screenshot
  instead, and mark the confidence of any "the disk is offline" claim accordingly.
- NTFS has no inode counter equivalent to `df -i`. Never report an MFT or inode
  figure for NTFS without labelling it as low confidence.

## Manual steps (executed by the customer over Remote Desktop)

This skill never changes disk state; the customer performs every step. A disk
that already holds data needs the snapshot from
`snapshot-first-and-billing.md` to be `accomplished` first, because
initialization and formatting are irreversible.

1. Open **Server Manager > File and Storage Services > Volumes > Disks**, or run
   `diskmgmt.msc`.
2. If the new disk is marked **Offline**, right-click the disk area (where it says
   `Disk 1`, not a partition) and choose **Online**.
3. If it is marked **Not Initialized**, right-click and choose **Initialize
   Partition**. Choose **GPT** for disks above 2 TiB or for new disks in general;
   **MBR** caps a partition at 2 TiB. A disk that must be readable by a Linux
   guest or by an older image needs the layout discussed with the customer first.
4. Right-click the unallocated space and choose **New Simple Volume**; walk the
   wizard: size, drive letter, and file system (**NTFS**, allocation unit default
   unless the workload says otherwise), then format.
5. Verify with `Get-Volume` or by opening the new drive letter.

## Capacity that does not match after a resize

If the console shows the enlarged size but Windows still shows the old size, the
partition and its file system have not been extended inside the guest: right-click
the volume and choose **Extend Volume**.

That is a **different symptom axis** from initialization. When the customer's
problem is "I added capacity and it is not visible", hand the case to
`alibabacloud-ecs-disk-expand-diagnosis` instead of mixing it into a reset
procedure; several tickets contained both issues in one conversation, and the two
need different evidence.

A disk can never be shrunk: an over-provisioned size is corrected by creating a
new smaller disk and migrating the data, or by restoring an earlier snapshot on a
new disk. Both are customer-side decisions with cost consequences; do not offer a
reset as a way to shrink anything.

## Re-initializing a Windows data disk

When the goal is "wipe this data disk and start over", the console re-initializes
it back to its original empty state, and afterwards the customer repeats steps 1 to
4 above because the partition table and the file system are gone.

- Re-initializing a data disk requires the disk's own procedure, not the system
  disk procedure: <https://help.aliyun.com/zh/ecs/user-guide/re-initialize-a-data-disk>
- Overview of both variants: <https://help.aliyun.com/zh/ecs/user-guide/re-initialize-a-disk.md>
- For a full operating-system change instead of a reset, see
  `reinit-failure.md` for the concept boundary and the manual image-replacement
  reference.
