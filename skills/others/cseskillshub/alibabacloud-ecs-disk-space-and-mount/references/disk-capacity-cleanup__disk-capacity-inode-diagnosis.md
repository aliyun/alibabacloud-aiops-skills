# Decision tree — ECS disk capacity and inode exhaustion

Knowledge base used by `scripts/axes/disk_capacity_cleanup/disk_capacity_diagnose.py`. The customer always
reports a symptom ("the disk is full", "writes fail"); the tree below turns that
symptom into a root cause using cloud-side evidence first and a short list of
in-guest readings second. Every branch ends in **manual guidance**: this skill is
read-only and never frees space on the customer's behalf.

## 0. What the two member scenarios look like from the outside

| Customer wording | Likely branch | First distinguishing reading |
| --- | --- | --- |
| "No space left on device", writes fail, service cannot start, upload rejected | RC1 or RC3 or RC4 or RC5 | `df -h` free blocks |
| "Too many small files", "file count limit reached", directory listing is unusable | RC2 | `df -i` inode usage |
| "Disk usage in the console looks fine but the OS says full" | RC3 or RC4 | `lsof +L1`, reserve check |
| "Snapshots are huge, is that why the disk is full?" | RC7 | misconception correction |

## 1. Cloud-side evidence (this skill collects it, read-only)

`ecs:DescribeDisks` and `ecs:DescribeInstances` are enough to characterise the
volume: `Size`, `Category`, `Type` (system or data), `Status`, `Device`,
`InstanceId`, `Portable`, `MultiAttach`, `DiskChargeType`, the instance-coupled
removal flag, `EnableAutoSnapshot`, `AutoSnapshotPolicyId`, `SourceDiskId`.
The instance side adds `Status`, `ZoneId`, `OSType`, `OsName`, `InstanceType`.

Cloud APIs cannot see used blocks inside a file system. Any conclusion that
depends on block or inode usage must be labelled as needing the in-guest readings
of section 3, and the report says so instead of guessing.

## 2. Root causes

### RC1 — Blocks genuinely exhausted
Symptom: `df -h` shows the mount at 100% and the application reports
`No space left on device`. Confirmation: `du -xh --max-depth=1` on the same
volume adds up to roughly the used size. Handling: identify the dominating
directory (RC5) or the volume that is simply too small (RC6). Deletion decisions
belong to the OS owner with a verified backup.

### RC2 — Inode table exhausted
Symptom: writes fail with `No space left on device` while `df -h` still shows
free blocks; `df -i` shows `IUse` at or near 100%. Cause: file count, not volume
size. Default ext4 allocates one inode per 16 KiB, so a small volume with millions
of tiny files runs out of inodes long before it runs out of blocks. Growing the
cloud disk does **not** raise the inode limit of an existing file system.
Handling: reduce the file count (archive, merge, or move to object storage), or
plan a re-formatted volume with a smaller bytes-per-inode ratio — a destructive,
operator-approved change with a backup taken first.

### RC3 — Space held by a deleted-but-open file
Symptom: used size in `df -h` is far larger than what `du -x` accounts for.
Cause: a process still holds a descriptor on an unlinked file, commonly a log
rotated by copy-truncate or a temp file. Confirmation: `lsof +L1` (or
`ls -l /proc/<pid>/fd`) shows a large deleted file. Handling: restart or
reconfigure the holding process — a service action decided by the OS owner;
deleting more files will not help.

### RC4 — File-system reserve hiding usable space
Symptom: only non-root accounts see the volume as full. Cause: about 5% of blocks
reserved for the superuser on ext4. Confirmation: the reserve reported by
`tune2fs -l` against `df -h`. Handling: reserve tuning is a write operation on
the file system, decided and executed by the OS owner.

### RC5 — One growing directory dominates
Symptom: `du -xh --max-depth=1` pinpoints a single path. Usual suspects: service
logs without rotation, journald and audit retention, container image and overlay
caches, upload and temp directories, core dumps, database write-ahead logs.
Handling: rotation and retention policy, then targeted cleanup by the OS owner.

### RC6 — The cloud disk capacity itself is the constraint
Evidence from the API: a system disk at or below 40 GiB, or a volume at the size
ceiling of its category. Handling: capacity growth is a console write operation
under an approved change; the guidance in the report states where, not how to
force it. Where the category ceiling is reached, a different category or an extra
volume is the conversation, and `Category` plus `Size` from the API anchor it.

### RC7 — Snapshots confused with disk usage
Evidence: `EnableAutoSnapshot`, `AutoSnapshotPolicyId`. Facts: snapshot storage
is consumed and billed on the snapshot side; it does not occupy the used blocks of
the mounted cloud disk. Handling: retention review for cost, in the console, by
the operator. Do not let a customer "clean the disk" by removing snapshots and
believing the volume will free up.

### RC8 — Out of scope for this skill
Instance unreachable, boot failure, CPU or network fault, or any request to
actually change a resource. State the boundary, name the adjacent skill or the
console entry, and hand off.

## 3. In-guest evidence the operator collects (never executed by this skill)

```text
df -h                       # blocks per mount
df -i                       # inodes per mount  -> separates RC1 from RC2
findmnt -o TARGET,SOURCE,FSTYPE,AVAIL
du -xh --max-depth=1 <path> # which directory dominates -> RC5
lsof +L1                    # deleted-but-open holders -> RC3
```

These readings are printed in the report as guidance text for a human to run in
an approved session. The skill has no instance access and runs none of them.

## 4. Reporting rules (anti-hallucination)

1. Quote only values that the API returned; an absent field is reported as
   `not returned`, never as a plausible default.
2. State the scope that was actually queried: region, instance id, disk id, page
   ceiling, per-call timeout.
3. A capacity or inode conclusion requires both the cloud-side record and the
   matching in-guest reading. With only one of them, the report says what is
   missing and what to collect.
4. Local and ephemeral categories carry an explicit persistence warning.
5. Degraded evidence is emitted as `[WARN]` lines plus a `STATUS: DEGRADED`
   summary; the run never fabricates a replacement value.

## 5. Related

* Read-only actions and the minimal policy: [ram-policies.md](ram-policies.md)
* Entry point: [../scripts/disk_capacity_diagnose.py](../scripts/disk_capacity_diagnose.py)
* API manifest: [../related_apis.yaml](../related_apis.yaml)
