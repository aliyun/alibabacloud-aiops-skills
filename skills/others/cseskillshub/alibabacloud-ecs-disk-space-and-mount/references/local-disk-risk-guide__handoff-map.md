# Handoff Map — Neighbour Tiers & Routing Sentences (M7)

Triage BEFORE diagnosis is this tier's first required capability: in the
underlying ticket sample, a majority of "hits" actually belonged to
neighbour topics. The correct move is to answer only the local-disk fact
(or rule) at stake and route the rest cleanly.

Skill names below marked "(align)" are this-batch neighbours whose final
directory names must be aligned with the batch catalogue before shipping;
until then route by the described scope.

## Disambiguation before anything else

| Customer phrase | Could mean | Decision |
|---|---|---|
| "my local disk" | (a) an ECS instance's local disk; (b) the customer's OWN PC / office machine; (c) an RDS instance's local-disk storage | ask one question; only (a) stays here. Real tickets: a "backup ran out of space" case was the customer's PC C-drive via an RDP-mapped drive; a scaling case was RDS local-disk storage |
| "data lost" | deletion on a cloud disk, a failed local disk, an expired instance | classify via `--inspect` + expiry route below |
| "disk not visible" | cloud-side not attached, AZ mismatch, family unsupported, or guest-side volume state | `--check-disk` first (cloud half), then route the guest half |

## Routing table

| Incoming symptom | This skill still answers | Hands off |
|---|---|---|
| Cloud disk expansion, extend-volume, partition/file-system resize, volume online/offline repair (diskpart surgery) | the cloud-side disk facts only | `alibabacloud-ecs-high-frequency-issues` |
| Disk initialization / re-initialization, system-disk reset | the "is it local?" fact and consequences | `alibabacloud-ecs-disk-init-guide` |
| Instance expiry rules, renewal pricing, discounts, release timing | the local-vs-cloud retention contrast only (rule R5, with its label) | `alibabacloud-ecs-expiry-lifecycle-guide` |
| Bill amounts, snapshot consumption, resource-package deduction, refund, image-export cost estimates | naming of fee categories (rule R13) | `alibabacloud-ecs-billing-attribution-diagnosis`, `alibabacloud-ecs-account-and-service-process` (align) |
| Custom image export/consumption chains, image billing | the "image = system disk only, local data disks are not in it" fact (rule R9) | image tiers (align) |
| SSH / VNC unreachable, RDP failure, "user account locked", brute-force hardening | only "your data disk is a LOCAL disk, so snapshot-backup-before-fix is impossible" (rule R1) | `alibabacloud-ecs-high-frequency-issues`, `alibabacloud-ecs-rdp-diagnosis` (align), `alibabacloud-ecs-bruteforce-defense-guide` (align), SSH diagnosis tier (align) |
| NAS/SMB mount errors (`System.IO.IOException`, "unexpected network error"), port 445, VPC/permission-group checks | only the local-vs-NAS layering (rule R12) | network/storage tiers for NAS + access-interception layers (align) |
| Disk IO slowness attribution, hitting IO limits, PL tuning | family/type classification (M2) | disk-performance tier (align) |
| "Disk full", capacity cleanup, inode governance | nothing beyond "is the disk local" | disk-capacity tier (align) |
| Snapshot creation, snapshot policies, rollback execution | whether snapshots are possible at all on THESE disks (R1) | snapshot tiers (align) |
| Backup solution design, HBR/cloud backup product selection | the local-disk constraint that forces R8 exits | backup-plan tiers (align) |
| Executing the redeployment / cross-zone instance move | the consequences + backup readiness + re-verification | instance-migration tier (align) + console self-service |
| Data-recovery services, host forensics, compensation, complaints | recovery-rule basis (R2/R11) honestly | support ticket / responsible complaint channel |
| Sensitive-data scanning, compliance, in-country data residency | nothing — declared out of scope, no interface, no verified docs | compliance/security products + business channel + ticket |
| Other products' "local disk" (RDS), EIP/SLB load balancing | nothing — declare the ECS-instance-storage scope | that product's docs/support |

## Ready-to-use handoff sentences

Translate to the customer's language; keep the structure: verified part ->
boundary -> next stop.

1. **Volume repair:** "Your disk is a pay-as-you-go CLOUD disk (verified
   from the cloud side), not a local disk; the volume failing to come
   online is an in-OS disk-configuration issue. This skill runs no
   commands inside your instance and changes no disk state — it hands
   you the verified cloud-side disk list and state, and the volume work
   belongs to the disk-expansion/volume guide."
2. **Recovery & compensation:** "This is a local disk (verified): by
   design it has no data redundancy, so a physical failure may be
   unrecoverable and the platform offers no in-product recovery — I can
   give you the rule basis and the evidence list, but recovery, host
   forensics and any loss assessment need a support ticket."
3. **Redeploy execution:** "This skill will not perform the redeployment,
   buy disks, or move data for you. What it did: verify how many local
   disks exist, their total capacity, and your current snapshot
   evidence. Below are the steps for you to execute plus the re-check I
   can run afterwards."
4. **Performance numbers:** "I will not quote IOPS/throughput without a
   verifiable official source. Verified here: your family carries
   <type> local disks (e.g. d-series = throughput-type local HDD). Use
   the official instance-specification pages, or measure inside the
   instance yourself — this skill runs nothing in-guest."
5. **Billing:** "Snapshot consumption records, package deduction and
   bill attribution are outside this skill (read-only ECS queries, no
   billing judgement) — routed to the billing-attribution skill. This
   skill owns 'can these disks be snapshotted at all, and which backup
   route applies'."
6. **Connectivity/credentials:** "SSH/VNC/RDP failures and a locked
   account are connection/credential diagnoses, outside this skill; it
   answered exactly one line for you: your data disk is a local disk, so
   snapshot-backup-before-fix is impossible."
7. **Compliance:** "Data-residency compliance and sensitive-data scanning
   are outside this skill's capability (no corresponding interface or
   verified documentation) — go through the compliance materials and the
   business/compliance channel."

## Trigger hygiene (why some words are yielded)

"snapshot", "backup", "expansion", "performance", "fee" are neighbour
high-frequency words: the description's Do-NOT list deliberately yields
them, and this skill keeps them only where the local-disk constraint is
the subject ("can a local disk take a snapshot"), never as generic
entries.
