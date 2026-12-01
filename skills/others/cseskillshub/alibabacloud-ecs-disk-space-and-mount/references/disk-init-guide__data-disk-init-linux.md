# Making a data disk usable inside a Linux guest

Symptom: the disk exists in the console, even shows `In_use`, but the customer
cannot see any files or the drive in the file system.

**Console attachment and guest usability are two different facts.**
`DescribeDisks` proves the attachment; only the guest proves the partition table,
the file system and the mount.

## Step 0: what the skill may look at

After the customer approves it, one whitelisted command at a time
(`SKILL.md` section 4):

| Dispatched command | What it answers |
|---|---|
| `df -h` | which file systems exist now and how big they are |
| `findmnt` or `findmnt /data` | what is mounted, so an unmounted data disk shows up as an absence |
| `stat /dev/vdb` | whether that device node exists at all, and its size and type |
| `ls /dev` | the device names the guest was actually given |
| `wc -l /etc/fstab` | how many mount entries the file holds, as a residue indicator |

Arguments are accepted as plain paths or options only. A separator, redirection,
quote, wildcard or expansion makes the script refuse the whole command before
anything is dispatched, because Cloud Assistant runs the content through a shell.

`lsblk` and `blkid` are **not** in the whitelist this skill executes. Ask the
customer to run them and paste the output; record the missing reading and keep
`STATUS: DEGRADED`.

## Manual steps (executed by the customer in their own SSH or VNC session)

This skill never runs any of the following; a support engineer cannot format a
customer disk either, and says so explicitly. Every one of these steps destroys
whatever is on the target device, so the snapshot from
`snapshot-first-and-billing.md` must be `accomplished` first.

1. **Identify the device name, not the disk id.**
   `lsblk` or `fdisk -l` shows the sizes; match the size reported by
   `DescribeDisks` to pick the device, for example a 200 GiB disk that appears as
   `/dev/vdb`. Confirm with the customer twice before the next step.
2. **Create a partition** when one is wanted: `fdisk /dev/vdb` (or `parted`),
   write a new partition table, then verify the new entry is `/dev/vdb1`.
   A disk may also be formatted whole without a partition table; recommend the
   partitioned layout unless the customer has another plan.
3. **Create the file system**: `mkfs -t ext4 /dev/vdb1` (or `xfs`). This erases
   any existing content on that device and cannot be undone.
4. **Mount it**: create the mount point, then `mount /dev/vdb1 /data`.
5. **Make it survive a reboot**: add one line to `/etc/fstab`. Use the UUID
   (`blkid /dev/vdb1`) rather than the device name, because the name can shift.
   A wrong entry here is exactly what drops an instance into emergency mode at
   the next boot.
6. **Verify**: `df -h /data` shows the new capacity, and `findmnt /data` shows
   the source device.

## fstab hygiene

- One line per disk, no duplicates, no entry for a disk that has been detached.
- **Before detaching or resetting a data disk, remove its fstab line.** The
  standard boot-time check aborts on an unresolvable device and the instance
  falls to a maintenance shell asking for the root password; the recovery is to
  comment the stale line out.
- Test an fstab change without rebooting: `mount -a` after editing, and keep the
  session open.
- The mount options that keep a boot safe for a non-essential data disk are
  `nofail` plus `dump 0` and `pass 0`; recommend them and let the customer decide.

## Hand-offs from this page

| Observation | Belongs to |
|---|---|
| The console shows 500 GiB, the guest still shows the old size | post-resize partition and file system growth: `alibabacloud-ecs-disk-expand-diagnosis` |
| The disk cannot be shrunk back to a smaller size | the same expansion axis, plus a commercial boundary: a cloud disk never shrinks |
| The instance will not boot because of a bad fstab entry | `alibabacloud-ecs-instance-state-diagnosis`; this skill contributes only the fstab cause |
| The disk is full and the customer wants to keep some folders | export the files first, then decide; capacity cleanup is another tier |

Reference for the reset side of a data disk:
<https://help.aliyun.com/zh/ecs/user-guide/re-initialize-a-data-disk> and
<https://help.aliyun.com/zh/ecs/user-guide/re-initialize-a-disk.md>.
