# Shared-disk device reconciliation: guest device name to cloud disk

Covers link 5 of `multi-attach-prerequisites.md`. Goal: for every instance that mounts the shared disk,
establish a one-to-one mapping **guest device name ↔ cloud disk id**, on the basis of the disk serial.

## Why device names cannot be trusted

On an NVMe-based instance, attached data disks appear as `/dev/nvme0n1`, `/dev/nvme1n1`, … The numbering
follows the order in which the guest enumerates devices at boot, not the order of creation or attachment.
It is not stable across reboots, and it is not the same on two instances that mount the same set of shared
disks. Two identical 2 TiB ESSD PL1 disks are indistinguishable by size and by name.

Therefore: **no partitioning, formatting, initialization or raw-device handover may begin until every
device on every instance is matched to exactly one cloud disk.** On a shared disk, initializing the wrong
device corrupts data that other instances are actively using — a data-safety incident, not a config typo.

## Step 1 — cloud side (this skill does this automatically, read-only)

Run from the skill root directory:

```sh
python3 scripts/axes/shared_disk_guide/shared_disk_check.py serial-map --region-id <region> --instance-id <i-...>
# or, when the shared disk is known by id:
python3 scripts/axes/shared_disk_guide/shared_disk_check.py serial-map --region-id <region> --disk-ids <d-aaa,d-bbb>
```

The mode prints, per disk: `DiskId`, `Type`, `Category`, `PerformanceLevel`, `Size`, `Status`,
`MultiAttach`, `Serial`, `Device`, `InstanceId`, plus the `Attachments` list when the response carries one.
Every value is echoed from the API response; a field the response did not carry is shown as `not-present`
and flagged in the degradation log rather than filled in.

## Step 2 — guest side (customer runs it, on **every** instance that mounts the disk)

These commands are **not** on this skill's approved low-risk read-only whitelist, so the skill never
executes them on the customer's behalf and never claims to have read the result. The agent prints them,
the customer runs them in their own session and pastes the output back.

```sh
fdisk -l
udevadm info --query=all --name=<DEVICE> | grep ID_SERIAL
```

`fdisk -l` lists the guest block devices and their sizes. The second command reads the serial of one
device; repeat it for each `/dev/nvmeXn1` in the list. (Older guidance used `/dev/vda` as the example
device name; substitute the device actually being identified.)

### Paste-back template

Send this to the customer and ask them to fill one line per device, per instance:

```text
# instance: <i-...>
# device        serial
/dev/nvme0n1    <serial reported by udevadm>
/dev/nvme1n1    <serial reported by udevadm>
```

## Step 3 — reconcile

Save the filled template to a file and re-run the same mode with `--guest-input <file>`. The script
matches each pasted serial against the cloud-side `Serial` values and reports:

| Line | Meaning | Required action |
|---|---|---|
| `MATCH (exact)` | the guest serial equals exactly one cloud disk's serial | mapping established; quote the disk id, category and size back to the customer |
| `MATCH (case-insensitive)` | matched only after case folding | mapping probably right, but confirm the paste was not truncated |
| `UNMATCHED guest reading` | no cloud disk in this region/account carries that serial | do not proceed: check the region, the account, and whether the paste is from the right instance |
| `UNCLAIMED cloud disk` | a cloud disk no guest device claimed | the customer missed a device or a whole instance; the mapping is incomplete |

Size agreement is **corroboration only**, never the basis of a match. If a disk row carries no `Serial`
field, the script says so and that disk cannot be reconciled by serial — confirm it in the console.

A clean reconciliation is: every device on every instance matched, and zero `UNMATCHED` and zero
`UNCLAIMED` lines. Anything less is reported as incomplete, with `STATUS: DEGRADED`.

## Step 4 — only then, hand over the usage steps

Once the mapping is confirmed, the customer can proceed with their own initialization or raw-device use.
This skill stops there and points at the official documentation:

- Create/attach a data disk and prepare it: `https://help.aliyun.com/zh/ecs/user-guide/create-a-disk.md`
- Re-initialize a data disk (destructive to existing data; identify and refer, never run):
  `https://help.aliyun.com/zh/ecs/user-guide/re-initialize-a-data-disk.md`
- Cluster file system on NVMe shared disks (OCFS2 / ASM, Oracle RAC style use):
  `https://help.aliyun.com/zh/ecs/user-guide/deploy-a-cluster-file-system-based-on-nvme-disks.md`

Concurrent-write rules for a shared disk — which node may write, fencing, locking, whether the workload may
mount the same file system from several instances at once — are a cluster design question outside this
skill. Refer those to the cluster file system document and to the customer's own DBA/platform team rather
than answering them here.

## Multi-instance and cross-account notes

- Run step 2 on **each** instance. The same cloud disk legitimately appears under different device names
  on different instances; identical serials with different names is the expected, correct outcome.
- Queries only see resources of the credential's own account and of the given region. A disk shared to
  another account is not visible from here: ask for the owning account's region and disk id and mark any
  conclusion drawn from the guest side alone as pending cloud-side confirmation.
