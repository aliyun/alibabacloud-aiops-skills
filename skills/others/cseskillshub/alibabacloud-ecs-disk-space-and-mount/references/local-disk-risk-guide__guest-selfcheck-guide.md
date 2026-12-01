# Guest-Side Self-Check — Readback Request List (M6)

Some facts exist only inside the customer's OS. This skill NEVER runs
commands inside an instance (not even read-only ones): it asks the
CUSTOMER to run the read-only checks below and paste back the output,
then folds the readback into the report marked as customer-provided
evidence.

## The one-sentence rule

"Please run this READ-ONLY listing yourself and paste the whole output
back; do not change any disk/volume state while doing it."

Anything beyond read-only listing (bringing a disk online/offline,
initializing, formatting, extending, repairing volumes) is NOT this
skill's guidance and often NOT safe — see the warning box below.

## Windows instances

Ask the customer to provide:

1. **Disk Management view** (Server Manager -> File and Storage
   Services -> Disk Management, or `diskmgmt.msc`): a screenshot or the
   per-disk lines — disk number, size, status (Online / Offline /
   Not Initialized / Dynamic), partition letters and their state.
2. **diskpart read-only listing** (an administrative prompt):

   ```text
   diskpart
   list disk
   list volume
   exit
   ```

   Only listing commands. Paste the output text.
3. **Event Viewer** -> Windows Logs -> System: recent entries with
   source `disk` / `Ntfs` / `volmgr` around the failure time (text copy).
4. If a specific drive will not open: the exact error dialog text
   (customers paste strings like an `System.IO.IOException` /
   "unexpected network error" — note those verbatim; network-error
   wording usually indicates a mapped NAS share, not an ECS local disk —
   route per `handoff-map.md`).

## Linux instances

Ask the customer to provide:

```text
lsblk -o NAME,SIZE,TYPE,FSTYPE,MOUNTPOINT,SERIAL
fdisk -l          (read-only listing)
dmesg | tail -n 100
mount
```

Paste the full output. `dmesg` tail usually carries the IO / device
errors that the cloud side cannot see.

## Field correspondence & confidence

| Fact | Windows source | Linux source | Confidence of the pairing |
|---|---|---|---|
| Attached disk appears at all | Disk Management / `list disk` | `lsblk` / `fdisk -l` | good |
| Capacity & partition layout | Disk Management | `lsblk` | good |
| Volume "state" (online/offline) | `list volume` status column | NO direct equivalent (mount state + partition flags differ) | LOW CONFIDENCE — do not map 1:1 |
| Disk serial | `list disk` / WMI readback | `lsblk -o SERIAL` / `udevadm` | LOW CONFIDENCE on older instances (real case: serial unobtainable even for the support agent) |
| IO errors at the moment of failure | Event Viewer (disk/Ntfs) | `dmesg` | good, but time-align the failure first |
| Inode / free-space questions | N/A (Windows volumes have no inode concept) | `df -h` / `df -i` | one-sided: never ask a Windows customer about inodes |

Mark any LOW-CONFIDENCE pairing explicitly in the report.

## Mandatory warning to include with any readback request

> Do not take disks offline, force offline/online states, initialize,
> convert or format anything based on generic AI or third-party advice
> while the disk is misbehaving. In a real ticket a customer followed
> assistant-suggested forced-offline steps and lost a whole secondary
> volume, which then needed backend recovery. Volume-state surgery
> belongs to the disk-expand / disk-init tiers and to support tickets —
> this skill only collects read-only listings from you.

## How readbacks enter the diagnosis

1. Quote them in the report as "customer-provided", never as skill
   measurements.
2. Combine with the cloud-side table from `--inspect` / `--check-disk`:
   the classic split remains "cloud side consistent, guest side broken"
   (route to volume/mount tiers) vs "cloud side shows the mismatch/
   missing attachment" (stay here, fix the resource fact).
3. If the customer cannot or will not run even read-only listings, say
   plainly that the guest-side half stays unverified and proceed with
   the cloud-side conclusions only.
