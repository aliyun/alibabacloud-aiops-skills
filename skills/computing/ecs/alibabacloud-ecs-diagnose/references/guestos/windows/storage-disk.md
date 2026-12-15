# Windows Disk and Volume Evidence Collection (storage-disk)

Windows subdocument for disk-storage; see [_index.md](_index.md) for execution rules. Assemble allowlisted read-only commands per check.

Symptom entry: new disk invisible/offline/dynamic/foreign → check 1; unchanged capacity after expansion → checks 1/2/3; MBR above 2TB → check 2; unknown partition/format prompt/no drive letter → check 3; volume extension failure → checks 3/4; insufficient space → check 5; file read/write or space-accounting anomalies → check 6.

## Checks and Assessment

### 1. Disk Status and Dual-View Comparison

Collect all Get-Disk properties, SAN policy (Get-StorageSetting.NewDiskPolicy), raw diskpart list disk output, differences, and details of omitted disks. **Collection details**: invoke diskpart through `cmd /c 'echo list disk | diskpart'` (PowerShell pipes send only LF, which newer diskpart ignores and prints help). Parse the numeric second column from each row's start, independently of language (headers are localized). Wrap parsed results in @() before empty checks (a scalar disk number 0 is falsely considered empty by `-not`). Identify dynamic disks by `*` in data rows' Dyn column, not literal header matching.

- **Dual-view comparison**: Get-Disk uses the Storage Management API, which hides dynamic/Foreign/abnormal disks; comparison with diskpart is mandatory. Present in diskpart but missing from Get-Disk (or RAW/Unknown, Dyn column *) → dynamic-disk metadata anomaly/Foreign (Warning). Do not label omitted disks "nonexistent"; trace with Win32_DiskDrive/Win32_Volume. **If diskpart fails or cannot be parsed, mark comparison Not checked, never "consistent"**.
- Offline → disk offline (Warning); SAN policy other than OnlineAll leaves new disks offline by default (OfflineShared applies only to new shared-bus disks; OfflineInternal only to nonshared buses).
- Dynamic/foreign disk → unmanageable (Warning).
- Duplicate UniqueID → signature collision causing Windows **protective offlining** (Critical). Data-overwrite risk arises only if conflicting disks are forced online simultaneously. Common with older VirtIO drivers not passing serial numbers; driver-version investigation is outside coverage. Record evidence and recommend a support ticket.
- Guest capacity below user-reported expectations → capacity mismatch (Warning), commonly an unrefreshed guest view after platform expansion; record both sides' difference.
- Disk entirely unrecognized/storage-controller anomaly → specialized controller/driver-stack investigation is outside coverage; record clues and recommend a support ticket.

### 2. Partition Tables and Space Allocation

Collect partition style, allocated/unallocated space, and partition list.

- Partition count 0 with RAW → first exclude dynamic/Foreign disks (check 1 dual views) and partition-table corruption. Record as unpartitioned (Warning) only after confirming a new disk without data. Initialization/formatting requires user confirmation of no data and a prior snapshot; never execute on the user's behalf.
- Large unallocated space → **a cause only when the user reports ineffective expansion/capacity mismatch** (Warning; partition not extended after expansion). Without symptoms, record facts only.
- MBR disk >2TB (2199023255552 bytes; **exact equality is normal**) → exceeds the 2TB limit (Warning; 32-bit LBA, excess cannot be partitioned, GPT required).

### 3. Partition Status and Mounts

Collect partition type, file system, drive letter, maximum extension size (Get-PartitionSupportedSize), and automount state (`cmd /c 'echo automount | diskpart'`). **diskpart output is localized**; interpret Enabled/Disabled equivalents in the OS language.

- Type Unknown → unrecognized (Warning); may be partition-table corruption or Linux ext4/xfs (the latter is normal).
- No file system → unformatted (Warning); **BitLocker-locked volumes also appear without a file system**. For Basic partitions sized like data volumes, mark Pending verification and ask the user to confirm.
- Data partition without a drive letter → unmounted (Warning); no letter for MSR/EFI/Recovery is intentional. Disabled automount → automatic mounting disabled is the cause (recurs after each reboot). A drive letter exists but Explorer does not show it → possible Group Policy hiding; Pending verification.
- Final partition cannot extend → extension limited (Warning): trailing recovery partition, FAT32 without online-extension support, or dynamic disk.

### 4. Cluster Size Capacity Limit

Collect AllocationUnitSize and capacity for each volume.

- Maximum NTFS volume = Cluster Size × 2^32 (default 4KB → 16TB). Near the limit → expansion will fail (Warning). Cluster Size cannot change online; backup and reformatting are required.

### 5. Volume Space Usage

Collect capacity/free space/utilization for each volume.

- System disk free space ≤1GB → insufficient space (Warning), affecting updates/temp files/logs. High utilization alone is informational; correlate write failures with available bytes and the error path.

### 6. File System Health

Collect NTFS MFT sizes (fsutil fsinfo ntfsinfo; check $LASTEXITCODE), plus Chkdsk/Wininit (Application) and Ntfs (System, Level 2/3) events from the last 7 days. Filter ProviderName inside FilterHashtable, with -MaxEvents 20 (align to the incident window; missing coverage means Not checked).

- Abnormally large MFT (reference ≥10GB, relative to volume scale) → **confirm MFT growth as the cause only when the user reports "total file size far below used space"** (Warning). MFT space is not automatically reclaimed after file deletion; without symptoms, record facts only.
- Ntfs events 55 (structural corruption)/98 (online scan required), or CHKDSK errors → file-system errors (Warning). Record details; repair has side effects and is not executed in this file.