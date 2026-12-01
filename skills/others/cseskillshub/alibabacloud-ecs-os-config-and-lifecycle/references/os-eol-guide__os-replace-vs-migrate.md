# Replace the operating system, or migrate it in place

Version 1.0 - last-verified 2026-09-19

Provenance: every bullet in the comparison below was observed in a resolved
support case, and the case number is quoted so the statement can be traced.
Whether a specific source-and-target pair can migrate in place is decided by
the official migration document plus the console's automatic compatibility
check, never by this file.

## The two product features customers mix up

| Aspect | Option A: operating-system migration (in place) | Option B: replace the operating system (new image on the system disk) |
|---|---|---|
| What it does | Converts the existing system in place to a supported target | Releases the old system disk and installs a fresh image |
| Data on the system disk | Kept by design, but the operation is officially high-risk | Permanently deleted |
| Installed software | Expected to survive where the pair is supported | Everything must be reinstalled (000EAREDJ7) |
| Business impact | Restarts multiple times; consumes CPU, memory and disk IO while running (000CTRRUTT) | Interrupted while the old disk is released; downtime is the whole operation (000FLRWPKR) |
| Old system-disk snapshots | Still valid for the disk they were taken from | Can no longer roll that disk back (000EAREDJ7) |
| Automatic snapshot policy | Unchanged | Must be re-attached to the new system disk (000EAREDJ7) |
| IP addressing | Unchanged | Repurchase-adjacent scenarios get a different assigned address, so DNS and firewall entries need re-checking (0009LR7ZAD) |
| Console entry | All Operations -> Replace Operating System -> the Operating System Migration entry (000CARGUCA) | All Operations -> Replace Operating System -> pick the target image (000EAREDJ7, 000FLRWPKR) |

Both entries are operated by the customer in the console. Support operators
could not perform the change on a customer's behalf either (000ACRH6G2,
000FLRWPKR), and neither can this skill.

## Why a single standard matters here

In one batch of real cases, two support engineers gave opposite answers to the
same question: one said a Windows Server version change meant replacing the
system disk (000EAREDJ7), another described an in-place upgrade path for
Windows Server (000CTRRUTT). The official document plus the console
compatibility check is therefore the only standard this skill quotes, and the
answer is delivered as a comparison with its risks, not as a single
recommended click-path.

The same double-insurance wording appears inside a single operator's reply and
is kept deliberately: "the in-place migration can keep data" and "this
operation carries a data-loss risk, so take a current snapshot of the host
disks first" are both true and are always stated together (000CARGUCA).
Never simplify that pair down to "lossless".

## Snapshot-first checklist (before either option)

1. Take a snapshot of the system disk in the ECS console before acting on any
   replacement, migration or upgrade guidance, from the official
   create-a-snapshot page:
   https://help.aliyun.com/zh/ecs/user-guide/create-a-snapshot
   This skill performs no snapshot and creates no resource; it hands over the
   checklist.
2. Wait until the snapshot status is **Available** before touching the
   operating system (000CARGUCA).
3. If the plan can touch data disks too, snapshot every disk that matters:
   support practice asks for all data-bearing disks (000CTRRUTT).
4. Remember that snapshot storage is billed separately, from the snapshots
   product overview:
   https://help.aliyun.com/zh/ecs/product-overview/snapshots-1
5. Re-check the automatic snapshot policy after a replacement (000EAREDJ7).

## Decision tree

```
Change requested
|- Snapshot Available? -- no --> stop; give the snapshot-first checklist
|       (the customer creates it in the console)
+-- yes
    |- Same distribution family?
    |   |- yes --> Evaluate Option A (migration): run the console
    |   |         compatibility check, expect multiple restarts,
    |   |         schedule off-peak, keep Option B as the fallback
    |   +-- no --> Cross-family change (Windows to Linux or back)
    |       |- Applications and databases do not port losslessly: plan a
    |       |  reinstall and confirm the software supports the target OS
    |       |  (000DGRDXG9)
    |       |- Confirm the target image is actually selectable in this
    |       |  region: the console image list is the authority
    |       +-- One region-specific case refused a Windows-to-Linux change
    |             entirely (0009LR7ZAD). That is a single observation, not
    |             a region matrix: never state a regional rule from it
    +-- Compatibility check rejects the pair
            --> Option B with the full risk list, or reconsider the target
                version
```

## Guidance this skill gives, and never gives

Gives: the comparison table, the risk lists, the snapshot-first checklist, the
console entry points, the official documents, and the lifecycle reasoning from
`references/os-eol-guide__eol-lifecycle.md`.

Never gives an instruction that changes a running system on the customer's
behalf, and never claims a path is risk-free. Specifically never automated
here: performing the replacement or migration, uninstalling or installing
patches, drivers or software, initializing or formatting disks, starting or
stopping instances, and refund, repurchase or compensation flows.

## Commercial matters stay with people

Where a change is blocked and a new instance must be purchased instead,
refund and invoice handling is a human commercial process; one case ran an
authorisation flow with a time-decreasing amount and an invoice offset
question (0009LR7ZAD). Report the boundary, hand off, and make no promise
about the outcome.
