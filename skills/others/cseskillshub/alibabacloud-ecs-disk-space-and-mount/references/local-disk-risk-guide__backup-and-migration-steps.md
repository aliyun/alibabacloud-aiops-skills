# Backup Exits & Migration Playbook — CUSTOMER-EXECUTED (M4)

Step lists for the customer to run in the ECS/OSS consoles themselves.
This skill does not execute, schedule, or pre-perform any of them, and it
does not gate its own read-only checks behind them: it hands over the
steps, and afterwards RE-VERIFIES the outcome with `--inspect` /
`--check-disk` (see `disk-inventory-and-readback.md`).

Pick a route only after the disk class is proven local (rule R1: local
disks cannot be snapshotted, which is exactly why these exits exist).

## Route A — temporary pay-as-you-go cloud disk (the workhorse)

Best when several local disks / large data volumes must move off quickly
(support quotes it as the default answer; one real case involved ~20 TB
where "download to a PC" was ruled out by bandwidth).

Customer steps:

1. Note the numbers from the skill report: total GiB of local disks
   (the backup target must hold at least that much) and the instance's
   availability zone / vSwitch.
2. In the ECS console, buy one or more **pay-as-you-go cloud data disks**
   in the SAME region AND SAME availability zone as the instance; choose
   the SAME vSwitch whenever the copy goes over the intranet
   (https://help.aliyun.com/zh/ecs/user-guide/create-a-disk-1 — zone
   consistency is a hard requirement, rule R10).
3. Attach the disk to the instance; initialize/partition/mount it inside
   the OS (initialization specifics: the disk-init tier's guide — this
   skill gives no in-OS change commands).
4. Copy the local-disk content onto it (e.g. plain file copy over the
   intranet; scp-class tools).
5. Hand the result back to this skill: re-run `--inspect`; the new
   `cloud*` disk row attached to the instance is the existence evidence.
6. Keep the cloud disk (or snapshot it — cloud disks CAN be snapshotted)
   until the host-side action is done, then release it yourself if you
   want billing stopped (billing questions: `handoff-map.md`).

## Route B — upload to OSS with a client tool

Fits archive-style retention or when no second instance/disk is handy.

1. Use an OSS client such as ossutil (tool list:
   https://help.aliyun.com/zh/oss/developer-reference/oss-tools) run by
   the customer inside the instance.
2. Plan for fee categories R13: OSS storage, OSS requests, and — if the
   endpoint is public — outbound traffic; amounts are out of scope here
   (pricing page: https://www.aliyun.com/price/detail/oss).
3. Re-verification by this skill is limited to "did a backup row of OUR
   cloud types appear" — an OSS upload is NOT visible in ECS Describe
   queries: ask the customer to confirm object counts/size in the OSS
   console (that console's own tooling is outside this skill).

## Route C — new cloud-disk instance as relay

When the fleet is multi-instance (real case: a 3-node Greenplum cluster):
buy the target cloud-disk instance(s) FIRST in the same vSwitch, copy
instance-by-instance over the intranet, then use the same instance(s) as
the migration target (below).

## The four-step migration: local-disk instance -> cloud-disk instance

There is no in-place local->cloud conversion and no whole-machine image
path (rules R4/R9: an image captures the SYSTEM disk — a cloud disk —
only; local data disks are not included). The proven sequence, executed
by the customer:

1. **Snapshot the system disk** (cloud disk; snapshot guide:
   https://help.aliyun.com/document_detail/25455.html).
2. **Create a custom image from that snapshot**
   (https://help.aliyun.com/zh/ecs/user-guide/create-a-custom-image-from-a-snapshot-1).
3. **Create the new cloud-disk instance from the image** in the same
   region and availability zone — create data cloud disks of at least the
   measured local capacity (from the `--inspect` report) and attach them
   (https://help.aliyun.com/zh/ecs/user-guide/create-a-disk-1); create
   inside the SAME vSwitch so old and new instances reach each other on
   the intranet, then copy the local-disk data (scp-class tools).
4. **Private IP must equal the old one?** Change the new instance's
   private IP (must be inside the vSwitch CIDR and unoccupied:
   https://help.aliyun.com/zh/ecs/user-guide/modify-a-private-ip-address#e7d205ebfa1m8)
   — **this step requires stopping the instance**, so schedule it in the
   business low peak.

Hard constraints to say out loud every time:

- Duration is dominated by step 3's data copy and scales with real data
  volume — nobody can honestly promise a fixed time (the support answer
  in the real case was exactly "depends on your actual data size").
- Data completeness and business validation are the customer's checks;
  the skill only proves resources exist.
- Database-cluster specifics (Greenplum topology, app-level restore) are
  outside this skill — route per `handoff-map.md`.

## Re-verification commands (run by this skill after each customer step)

```bash
python3 scripts/axes/local_disk_risk_guide/check_local_disk_risk.py --inspect --region-id <region> --instance-id <i-...>
python3 scripts/axes/local_disk_risk_guide/check_local_disk_risk.py --check-disk --region-id <region> --disk-id <d-...>
```

What to look for in the fresh output: new `cloud*` disk rows on the
instance, new snapshot rows for its cloud disks, and (migration) the new
instance visible in `--scan`. Report existence, restate that content
verification is the customer's, and never call the loop closed on
assumption.

## What this skill NEVER does, in one paragraph

It does not buy or attach disks, create snapshots or images, run
ossutil/scp, redeploy instances, stop/start anything, change IPs,
initialize or repair volumes, quote prices, or touch the guest OS —
read-only queries, rule answers, step lists, re-verification. Anything
beyond that is either a customer console action (steps above) or another
skill (map in `handoff-map.md`).
