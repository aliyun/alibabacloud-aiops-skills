# Local-Disk & Special-Storage Data-Risk Rules (M1)

Readable version of the rule table embedded in `scripts/axes/local_disk_risk_guide/_constants.py`
(`LOCAL_DISK_RULES`). The entry script's output cites these rule IDs;
keep the two in sync.

## Evidence labels — read this first

| Label | Meaning | How to relay |
|---|---|---|
| `DOC-VERIFIED` | An official help URL is cited. | Quote the answer + the URL. Cited URLs come from support-agent replies and were NOT re-fetched in this build round: re-open them before production use. |
| `EXPERIENCE-PENDING` | Wording distilled from real support tickets; the official-document citation is still pending. | Say the conclusion, state it is experience-level ("per support practice; confirm against the official docs"), never present it as a guaranteed term. |
| `SCOPE-BOUNDARY` | The topic is routed elsewhere; this skill only names the fact layer. | Use the handoff sentence in `handoff-map.md`. |

No rule below may be merged, strengthened or extended from model memory.
Numbers that carry no source (IOPS, throughput, unit prices, guaranteed
retention days beyond the labeled text) are refused outright.

## The rule table

| ID | Question it answers | Rule (statement) | Evidence |
|---|---|---|---|
| R1 | Can I snapshot / image a local disk? | No. ECS local disks do not support snapshot creation; a local data disk cannot be backed up to the cloud the way a cloud disk can, and there is no snapshot row to roll back to. | `EXPERIENCE-PENDING` |
| R2 | Is my local-disk data protected against drive failure? | Local disks are backed by the host's own physical drives with no cloud-disk-style redundancy; after a physical failure data may be permanently unrecoverable, and there is no in-product recovery service. | `EXPERIENCE-PENDING` |
| R3 | What does redeploying the instance do to local disks? | It reassigns EMPTY local disks on the destination host: every local disk is re-initialized and its data erased. Instance ID and IP stay unchanged; the support-quoted window is 15-20 minutes. Back up all local-disk data BEFORE any redeployment. | `EXPERIENCE-PENDING` (near-verbatim official risk-notice template reproduced in a ticket) |
| R4 | Can a local disk become a cloud disk in place? | No in-place conversion. Replacement = migrate to a new cloud-disk instance and copy data (R9). | `EXPERIENCE-PENDING` (summary-level ticket wording; canonical doc pending) |
| R5 | Is data kept after the instance expires? | Retention differs by class: cloud disks keep data for a limited recovery window (support quoted 15 days); local-disk data may be released at any time. Experience-level only; renewal/commercial questions route out. | `EXPERIENCE-PENDING` |
| R6 | What does "physical machine has a hardware exception risk" mean? | The instance may crash and its local-disk data may be lost at any time; back up promptly and migrate to a healthy host via the console-side redeployment the notice points to. The skill interprets a pasted notice; it cannot read notices server-side. | `EXPERIENCE-PENDING` |
| R7 | Can the failed physical drive be identified? | On older local-disk instances the disk serial may be unretrievable both in-guest and support-side, limiting failure localization. Symptoms are customer readback evidence, not something this skill probes. | `EXPERIENCE-PENDING` |
| R8 | So how do I back a local-disk instance up at all? | Customer-executed exits only: (a) temporary pay-as-you-go cloud disk (same zone, same vSwitch for intranet copy) and copy data there; (b) ossutil-class client to OSS; (c) a new relay cloud-disk instance. The skill re-verifies the new rows exist. Cited URLs: OSS client tools, create-a-disk (see below). | `EXPERIENCE-PENDING` + cited docs |
| R9 | How do I move to a cloud-disk instance (keeping the private IP)? | Four steps, all executed by the customer: system-disk snapshot -> custom image (system disk only!) -> new cloud-disk instance in the same region/AZ (same vSwitch for intranet transfer) -> data copy -> optional private-IP change (requires STOPPING the instance). Duration scales with data volume. Cited URLs below. | `EXPERIENCE-PENDING` + cited docs |
| R10 | Can this disk attach to that instance? | Only when the disk and instance share the availability zone AND the instance family supports that disk category. AZ is cloud-side verifiable (`--check-disk`); family supportability is NOT verifiable through this skill's whitelisted queries — use the official docs / purchase page. | `EXPERIENCE-PENDING` |
| R11 | My local disk already failed — recover it / compensate me. | State R2 honestly, preserve evidence, immediate priority = back up the REMAINING accessible local disks via R8 before any redeployment. Recovery services, forensics, compensation, complaints: support ticket / responsible channel — never this skill. | `EXPERIENCE-PENDING` |
| R12 | Local disk vs cloud disk vs NAS? | Type-level layering: local disks give low-latency/high-throughput IO but no redundancy; cloud disks are the snapshottable redundant block layer; NAS is shared network storage bounded by ECS bandwidth and NAS limits. Practical guidance: IO-sensitive data on local/cloud disks, shared files on NAS. Per-family IOPS/throughput NUMBERS: refused without a verified source. | `EXPERIENCE-PENDING` + one cited NAS performance FAQ |
| R13 | Will backing up cost something? Which fee items? | Names the categories only: snapshot storage, OSS storage, OSS requests, OSS/ECS outbound traffic. Prices, package deduction, bill disputes: `SCOPE-BOUNDARY` -> billing tier / pricing page. | `SCOPE-BOUNDARY` (categories from ticket wording) |

## Sequencing rules for every answer

1. **Prove the disk class first.** Every R1-R7 conclusion is conditioned on
   `--inspect` output. Telling a local-disk customer to "just snapshot the
   data disk" is the known invalid exit that real tickets produced — never
   repeat it.
2. **Never present a cloud-disk remedy for a local disk** (and vice versa:
   do not answer local-disk rules for a cloud-disk-only instance).
3. **Manual-first framing.** Anything actionable (buy disk, copy, snapshot
   cloud disks, redeploy, change IP) is a step list the CUSTOMER runs in
   the console / in their OS, followed by a re-verification command. This
   skill never performs, schedules or "pre-backs-up" anything.
4. **Honest refusal.** No verified source -> say so, name where the answer
   lives (official docs, pricing page, console), route if needed.

## Cited URLs (conversation-supplied; re-verify before production use)

| Topic | URL | Rule |
|---|---|---|
| Create snapshot (cloud disks) | https://help.aliyun.com/document_detail/25455.html | R9 step 1 |
| Custom image from a snapshot | https://help.aliyun.com/zh/ecs/user-guide/create-a-custom-image-from-a-snapshot-1 | R9 step 1-2 |
| Create a disk (same region/zone required) | https://help.aliyun.com/zh/ecs/user-guide/create-a-disk-1 | R8, R9 step 3 |
| Modify a private IP address | https://help.aliyun.com/zh/ecs/user-guide/modify-a-private-ip-address#e7d205ebfa1m8 | R9 step 4 |
| OSS client tools (ossutil class) | https://help.aliyun.com/zh/oss/developer-reference/oss-tools | R8 route b |
| Export a custom image (link only for routing to the image tier) | https://help.aliyun.com/zh/ecs/user-guide/export-a-custom-image | handoff |
| Snapshot billing item overview | https://help.aliyun.com/zh/ecs/snapshots-1 | R13 pointer |
| OSS pricing detail | https://www.aliyun.com/price/detail/oss | R13 pointer |
| NAS performance FAQ | https://help.aliyun.com/document_detail/65228.html | R12 upper doc |

## Pending official citations (tracked gap — do not fabricate URLs)

The following statements currently rest on ticket evidence and still need
a canonical help-doc URL before they can be upgraded to `DOC-VERIFIED`:
(1) the snapshot-scope limitation clause; (2) the redeploy-reinitializes-
local-disks clause; (3) expiry retention (cloud vs local) clause; (4) the
instance-family <-> local-storage-type specification pages; (5) the
elastic-ephemeral-disk support matrix. Until supplied, keep the
`EXPERIENCE-PENDING` labels exactly as emitted by the script.
