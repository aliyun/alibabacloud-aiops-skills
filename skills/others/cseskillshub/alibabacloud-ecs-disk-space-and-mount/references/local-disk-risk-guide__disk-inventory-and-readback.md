# Disk Inventory & Readback Protocol (M3)

How the four whitelisted read queries turn into the local-vs-cloud
verdict, what to do when they are inconclusive, and how the re-verification
loop works after the customer performs a manual step.

## The queries (all read-only; all require `RegionId`)

| Action | Request shape used by the script | What is read from the response | Role in the verdict |
|---|---|---|---|
| `DescribeInstances` | `RegionId` + `InstanceIds` (JSON list) — or region-wide for `--scan` | `InstanceId`, `InstanceName`, `InstanceType`, `InstanceTypeFamily`, `ZoneId`, `Status`, `InstanceChargeType` | existence + visibility scope; family hint (LOW CONFIDENCE); zone baseline for AZ compare |
| `DescribeDisks` | `RegionId` + `InstanceId` (or `DiskIds` JSON list, or region-wide) | `DiskId`, `Type` (system/data), `Category`, `Size`, `ZoneId`, `Status`, `Portable`, `DeleteWithInstance`, `SerialNumber`, `Attachments` | THE decisive input: per-disk category -> `local` / `cloud` / `unknown` via the conservative policy in `local-disk-families.md` |
| `DescribeSnapshots` | `RegionId` + `InstanceId` (or region-wide for `--scan`) | `SnapshotId`, `SourceDiskId`, `SourceDiskType`, `Status`, `CreationTime`, `Usage` | backup-existence evidence per disk; corroborates R1 (local disks NEVER appear as snapshot sources) |
| `DescribeInstanceStatus` | `RegionId` + `InstanceId.N` list (`--with-status`) | `InstanceId`, `Status` | light batch state cross-check (stopped instances affect copy/backup planning; a fact, not a diagnosis) |

Field caveat: the names above are the documented shapes, but the scripts
read every field defensively — a missing or unexpected value degrades the
report (`STATUS: DEGRADED` + limitation line) instead of guessing. The
local/cloud classification depends ONLY on the `Category` value; nothing
else in the response is allowed to flip a class.

## Reading the classification table

The `--inspect` disk table prints, per disk: id, type, class
(local/cloud/unknown), raw category, size, zone, state, snapshot count.

Interpreting:

- Any `local` row -> the instance carries local disks; rules R1/R2/R3 apply
  (no snapshot possible, no redundancy, redeploy erases).
- All rows `cloud` -> local-disk rules do NOT apply to this instance;
  snapshot/backup questions belong to the snapshot tiers, capacity
  questions to the disk tiers (see `handoff-map.md`).
- Any `unknown` row -> the answer is INCONCLUSIVE for that disk: ask the
  customer to open the console instance/disk page and paste the disk type;
  meanwhile report only what is verified and mark the rest pending.
- Total GiB of `local` rows = the minimum capacity a customer-run backup
  target must provide (the figure quoted in the R8 routes).

## What the cloud side can never see (and what to ask for instead)

Cloud APIs answer "what resources exist and how are they configured".
They cannot answer "what the OS thinks". For the second half, request a
readback (exact commands are listed in `guest-selfcheck-guide.md`; this
skill does not run them and does not accept results obtained by it):

| Question | Cloud API answer? | Readback source |
|---|---|---|
| Is disk `d-xxx` attached to instance `i-yyy`? | Yes (`DescribeDisks`) | — |
| Is `d-xxx` in the instance's availability zone? | Yes (`--check-disk`) | — |
| Does the volume open / copy work inside Windows/Linux? | NO | Disk Management / `diskpart list disk` / `list volume` (read-only views) or `lsblk` / `fdisk -l` / `dmesg` |
| What is the physical disk behind partition G? | NO (older instances may not even expose a serial) | guest readback + support escalation |
| Did the host get a hardware alert? | NO (no whitelisted notice API) | the customer's notification text, pasted |
| Is the data complete after a copy? | NO | customer-side verification; the skill only proves the disk/snapshot rows exist |

## Re-verification protocol (closes every answer of this skill)

1. **Baseline.** Run `--inspect` (or `--check-disk`) and note the disk
   rows and snapshot counts as printed.
2. **Customer executes.** Backup route (R8) or migration step (R9) — in
   the console / in their OS, by them, after being told the consequences
   (redeploy reinitializes local disks; the private-IP change needs a
   stop).
3. **Re-run the same command.** Completion evidence is data-shaped:
   - a NEW disk row with a `cloud*` category attached to the instance
     (temporary backup disk present);
   - NEW snapshot rows whose `SourceDiskId` matches the customer's cloud
     disks (system-disk snapshot done for R9 step 1);
   - a NEW instance row for the migration target (R9 step 2), visible via
     `--scan`/`--inspect` once in the same region.
4. **State what is proven vs pending.** Existence is proven; byte
   completeness and business validation remain the customer's checks —
   say so explicitly in the report.

A failed evidence call is never rewritten as "backup done" or "no
snapshots": it appears under `Degradation notes` and the status degrades.

## Batch auditing notes (`--scan`)

- One region-wide pass lists every visible instance with local / cloud /
  unknown disk counts, local GiB and snapshot counts — the preventive
  "which instances carry local disks with zero backup evidence" report.
- Pagination is bounded (100 per page, 20-page guardrail); a hit on the
  guardrail prints a truncation warning — the list is then explicitly
  "may be incomplete", never "all".
- Disks without an attached instance are reported as unattached rows and
  excluded from per-instance totals.
- Instances in OTHER regions need another `--scan` per region: the
  per-run `RegionId` is the visibility scope.
