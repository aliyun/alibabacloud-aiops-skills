# The expansion chain and where it breaks

A console resize is only the first of four operations. Each layer has its own size,
and the customer sees free space only when all four agree. Confusing "the console
finished" with "all four finished" is the single most common root cause in this
problem domain.

```
[1] cloud disk  ->  [2] partition / PV  ->  [3] LV  ->  [4] filesystem
```

| Layer | Where its size comes from | Read that shows it | Grown by (human runs it) |
|---|---|---|---|
| Cloud disk | Console resize | `DescribeDisks` | The resize itself, in the console. |
| Block device | What the OS enumerates | `lsblk` | Nothing, if the resize was online; a **console restart** if it was offline. |
| Partition | Partition table entry | `fdisk -l`, `parted print` | Partition growth, which belongs to the disk-expand skill, not here. |
| PV | LVM metadata per device | `pvs` | `pvresize <device>` |
| VG | Sum of its PVs | `vgs` | Nothing; it follows the PV. |
| LV | LVM metadata per volume | `lvs` | `lvextend -l +100%FREE /dev/<vg>/<lv>` |
| Filesystem | Superblock | `df -h` | `xfs_growfs <mount-point>` or `resize2fs <device>` |

## Reading the comparison top down

The verdict for each boundary is decided by which side the capacity stops at. Work
downward and stop at the first mismatch; everything below it is necessarily still
old, so a mismatch further down is not a second fault.

| Boundary | Symptom wording | Meaning | Who owns the fix |
|---|---|---|---|
| cloud to block | "expanded to 200G but `lsblk` still shows 100G" | The OS has not re-enumerated the disk. Almost always an offline expansion whose restart has not happened, or a restart done from inside the OS instead of from the console. | This skill identifies it; the restart is the customer's, from the console. |
| block to PV | "the disk is bigger but the volume group did not grow" | The PV (or the partition under it) is still the old size, so the group gained nothing. | `pvresize` here; the partition growth underneath belongs to the disk-expand skill. |
| VG to LV | "the group has free space but the volume is the same" | The LV was never extended into the group's free space. | `lvextend`, human-run. |
| LV to filesystem | "`lvs` shows 2T but `df -h` still shows 1T" | The filesystem was never grown; this is the layer the customer actually uses, so this is what "nothing happened" usually means. | `xfs_growfs` or `resize2fs`, human-run. |

## Online versus offline: the boundary people get wrong

- An **online** expansion takes effect inside the operating system with no restart.
- An **offline** expansion becomes visible only after the instance is restarted
  **from the ECS console**. A `reboot` typed inside the operating system does not
  reliably re-present the disk. This mismatch is a recurring ticket cause.
- A resize ordered as online can end up executed offline. If the cloud side shows
  the new capacity but the OS does not, and no console restart happened, that is
  the shape to suspect. The practical remedy the customer performs is one further
  online expansion of the smallest available step from the console, then re-read
  with `lsblk`.
- The cloud API surface available to this skill reports the **resulting** capacity,
  not which mode was executed. So this skill can prove the boundary is broken; it
  cannot prove why. Say so, and ask the customer to check the console operation
  history.

## ext4 and xfs are not interchangeable here

| Aspect | ext4 | xfs | Difference that matters |
|---|---|---|---|
| Grow command | `resize2fs <device>` | `xfs_growfs <mount-point>` | Different command, not a flag of the same one. |
| While mounted | yes | yes, and it is normally done mounted | Neither needs an unmount to grow. |
| Shrink | possible with care | impossible; XFS can never be made smaller | An over-extension on XFS is not undoable. |
| Failure mode to avoid | interrupted run | interrupted run corrupts the filesystem | Do not restart during the grow step. |

Two consequences that come straight from real tickets:

1. **Never restart or interrupt a running filesystem grow.** An XFS expansion that
   was interrupted by a restart left the customer with a `/data` that would neither
   mount automatically nor manually. The recovery for that is a repair operation,
   which is outside this skill.
2. **Because XFS cannot shrink, a mistaken over-extension is not undoable.** Size
   the extension deliberately; `+100%FREE` is a decision, not a default.

## Snapshot before any layer change

Before the customer touches any layer, the advice is the same: take a snapshot of
the disk from the console first, and do it while the layout is still consistent.
This skill checks whether a snapshot already exists and reports its age and source
disk type; the customer creates it. Do not describe a snapshot as optional for
partition or volume work.

## Manual step sequence to hand over

For a break identified at the PV layer or below, give the customer this sequence
and have them confirm each step's output before starting the next:

1. Snapshot the disk in the console. Record the snapshot id.
2. `pvresize` the device, then `pvs` and `vgs` to confirm the group gained the
   space.
3. `lvextend` the volume, then `lvs` to confirm the volume grew.
4. Grow the filesystem, then `df -h` to confirm it matches.
5. Paste the new readings back so this skill can re-verify with the same read-only
   comparison.

Point them at the official procedure rather than a bare command list, so they see
the prerequisites and the per-filesystem detail:

- Extend a logical volume with LVM:
  https://help.aliyun.com/zh/ecs/user-guide/extend-an-lv-by-using-lvm.md
- Logical volume creation with LVM (the official procedure), which explains why an
  expansion has to pass through the PV, VG and LV layers at all:
  https://help.aliyun.com/zh/ecs/user-guide/use-lvm-to-create-a-logical-volume.md
- Resize a Linux cloud disk end to end:
  https://help.aliyun.com/zh/ecs/user-guide/resize-linux-cloud-disks

## Questions that are answers, not diagnoses

- **"I did not configure LVM at purchase time, can I still expand later?"** Yes.
  LVM is not a prerequisite for expanding an ECS cloud disk. Disks support online
  expansion either way; without LVM the in-guest work is partition plus filesystem
  growth, which is the disk-expand skill's chain, not this one.
- **"Is the resize finished because the console says success?"** No. Console
  success means layer 1 finished. Establish layers 2 to 4 from readings before
  agreeing that anything is complete.
