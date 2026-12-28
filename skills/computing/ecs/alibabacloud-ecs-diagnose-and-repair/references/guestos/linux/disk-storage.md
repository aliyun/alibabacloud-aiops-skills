# Linux Disk and Storage Investigation

This is the Linux check subdocument for `disk-storage`. Execute only sections selected by the original branch, then return to that step.

## Execution Rules

- The target must be identified with `OSType=linux`. Reuse [Cloud Assistant Agent](../../cloud-assistant.md) session consent, per-instance probes, and `RunShellScript`; if unavailable, ask the user to run necessary commands and return redacted output.
- Reuse first-round df, inode, du, and disk reports; fill only affected-path/device gaps. For disk-only requests that have not entered instance diagnosis, do not dispatch guest commands. IO checks do not replace required EBS reports.
- Replace `<…>` with verified parameters under Cloud Assistant input constraints. Use the affected object's absolute path; do not infer guest device names from cloud disk `Device`. Preserve unclear mapping as a gap.
- Each script timeout must be ≤60 seconds. Missing tools/permissions, timeout, or truncation require explicit coverage gaps. No tool installation, test-file writes, stress tests, unmounting, expansion, or file system repair.
- Return check, target path/device, evidence and sample time, assessment, and gaps. Current samples do not represent historical incidents; do not expand into other branches.

## Space and Mounts

Condition: the failing write path is known and byte space, inodes, or disk/file-system mapping needs verification. Reuse complete first-round results for the same path.

```bash
df -hT -- '<affected-path>'
df -i -- '<affected-path>'
findmnt -T '<affected-path>' -o TARGET,SOURCE,FSTYPE,OPTIONS
lsblk -o NAME,TYPE,SIZE,FSTYPE,MOUNTPOINT,PKNAME,SERIAL | head -n 100
```

- If the path does not exist, ask the user to verify the actual write location; inspect an existing parent if needed. Verify container mount mappings; a container path is not necessarily the same host path.
- Correlate file system, mount point, block device, and cloud disk. Without verified partition/LVM/RAID/multilayer mappings, similar device names do not establish the same disk.
- Insufficient available bytes on the affected file system matching the original write failure → root cause 1. High utilization is only a clue; a percentage alone does not prove this failure.
- Exhausted inodes on the corresponding file system with failed file creation → root cause 2. `-`/not-applicable is not 0; free space does not replace inode checks.
- If both remain available, return quota/container-layer/tmpfs-limit/permission directions as pending verification. `ro` may be intentional; file system anomaly requires error-log evidence of abnormal read-only remount or corruption.
- For expansion, compare cloud disk, block device, partition, and file-system sizes. Larger cloud capacity does not prove guest expansion. If fields are unsupported, existing `lsblk -f` may be used, but report size/mapping gaps.

## Directory Usage

Condition: confirmed space shortage needs major-directory attribution, or df/du differences on the same file system need explanation. Read first-round du first; do not repeat it.

```bash
# Only for an identified large directory; one child-directory level, no filesystem crossing
timeout 30 du -x -h --max-depth=1 -- '<verified-directory>' | sort -hr | head -n 21
# Only to explain df/du differences: deleted-but-open files on the verified mount point
timeout 15 lsof -nP +aL1 '<mount-point>' | head -n 51
```

- du traverses directories and may incur IO load. Query only affected directories, not the whole system recursively. Timeout, permission errors, or reaching the row cap can make rankings/totals incomplete. Pipeline-end success does not erase du/lsof failures.
- df measures file-system allocation; du measures queried-directory usage. Mount scope, reserved space, and snapshots can create differences; do not label the difference a leak directly.
- For matching deleted-file records from `lsof`, return PID, file details, and usage clues. Multiple descriptors may refer to one file; do not sum each row's size. No records does not rule out other discrepancy causes.
- Directory/open-file evidence explains root cause 1's usage source, not permission to delete or terminate. For inodes, ask the user to verify small-file-generating workloads and retention only; do not add whole-disk enumeration.

## IO Sampling

Condition: the original domain needs guest evidence for slow IO/high iowait and has verified the incident window/target device. Missing tools do not justify skipping EBS reports.

```bash
# Use only if installed; interpret devices mapped to the target disk only
iostat -xz 1 3 | head -n 100
vmstat 1 5
# Only when process IO attribution is needed; omit -l to avoid full command lines
pidstat -d 1 3 | head -n 100
```

- The first `iostat` report is usually a since-boot average; subsequent reports are interval samples. Correlate rates, `await`, queues, and business symptoms. Near-100% `%util` does not necessarily mean saturation on multiqueue/parallel devices.
- `vmstat` wait metrics are host-wide clues, not disk identification. Reuse same-window samples instead of rerunning.
- `pidstat` identifies IO-generating processes, but caching, asynchronous writeback, and multiple disks complicate attribution. Process statistics are not exact target-cloud-disk IO. Incomplete output does not cover all processes.
- Target report, metrics, and guest samples matching disk/instance limits and incident time → root cause 3 evidence. High IOPS, iowait, or process reads/writes alone means pressure clues, not disk damage.

## File System Logs

Condition: writes fail with read-only/I/O errors, or console EXT4/XFS anomalies require affected-device/time correlation.

```bash
# Retained incident-window kernel logs, including still-readable historical boots
journalctl _TRANSPORT=kernel --since '<start-time>' --until '<end-time>' -n 100 --no-pager -o short-iso
```

- Look for EXT4/XFS/BTRFS errors, `I/O error`, and abnormal read-only remounts; match devices to the affected file system. Device names can change across reboots; do not blindly use current names.
- Explicit target-file-system corruption or error-induced read-only remount matching this incident → root cause 4. Ordinary `ro` mounts, historical alerts, or other-disk errors are insufficient.
- Block-device `I/O error` supports a storage-path anomaly, not standalone proof of file system corruption or underlying hardware failure. Correlate disk reports and retain pending directions.
- Unretained logs, denied permissions, or truncation cannot rule out faults. Return evidence/gaps only; never run online fsck/xfs_repair or automatically remount read-write.
