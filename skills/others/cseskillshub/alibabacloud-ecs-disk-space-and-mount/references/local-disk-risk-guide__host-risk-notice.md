# Host / Physical-Machine Risk Notice — Interpretation Guide (M5)

Covers the customer wording: "I received a notice that the physical
machine has a hardware exception risk" (the common rendered form of the
Chinese notice "the physical machine exists hardware exception risk").

## What the notice means

| Element | Meaning | Evidence level |
|---|---|---|
| Risk statement | The host running the instance may crash; **local-disk data on it may be lost at any time** | `EXPERIENCE-PENDING` (official notice template as reproduced in a support conversation) |
| Prescribed action | Back up promptly, then migrate the instance to a healthy host **as early as possible** | same |
| Migration mechanism | The migration IS an instance **redeployment** (host migration), triggered by the customer from the console notice entry | same |
| Duration / identity | Typically 15-20 minutes; instance ID and IP addresses do NOT change | same |
| Local-disk consequence | On the destination host the local SSD disks (families such as i1/i2/gn5/ga1/f1) or local HDD disks (d1/d1ne and peers) are **re-initialized — empty disks, all local data erased** | same (rule R3) |
| Cloud disks | Cloud system/data disks are not re-initialized by the redeployment | contrast stated in the same support answers; keep the label |

A related notice class is a scheduled system event/maintenance; the same
reading applies: interpret what the customer PASTES, never claim to have
read the platform-side notice.

## What this skill can and cannot do with a notice

- CAN: interpret the pasted text, prove the local-disk facts
  (`--inspect`: count + total GiB + which disks are cloud), quantify the
  backup target, give the R8 backup routes, and re-verify the customer's
  backup evidence afterwards.
- CANNOT: fetch the notice itself (no whitelisted query returns
  host-side maintenance notices), judge its authenticity or urgency
  beyond its own wording, trigger the redeployment, or move any data.
  Redeployment execution, cross-zone instance moves and change-window
  handling belong to the instance-migration tier (`handoff-map.md`).

## Standard workflow (evidence-first)

1. Ask the customer to paste the FULL notice text and the standard
   instance ID (`i-...`) + region.
2. Run:

   ```bash
   python3 scripts/axes/local_disk_risk_guide/check_local_disk_risk.py --inspect --region-id <region> --instance-id <i-...>
   ```

3. From the report, state: how many local disks, total GiB, which cloud
   disks exist and what snapshot evidence already exists.
4. Relay rule R6 + R3 (consequences) WITH the evidence labels; correct
   the two known customer misunderstandings on the spot: "the platform
   will do the migration for me" (no — customer triggers it in the
   console) and "redeploy is like a reboot, data stays" (no — local
   disks are emptied).
5. Give the backup route (R8) the customer can actually run — for big
   volumes prefer the same-vSwitch cloud-disk route over downloads
   (bandwidth is the first thing customers cite: "my bandwidth is that
   one line" was a real reply).
6. Re-run `--inspect` after their backup: new cloud disk / snapshot rows
   = existence evidence.
7. The customer triggers the redeployment at their chosen time. This
   skill stops here — the change itself is theirs.

## Reply skeleton (adapt wording, keep the structure and labels)

> What the notice says: the host may fail and local-disk data may be
> lost; migrate early. Verified facts on your instance <i-...>: <N>
> local disk(s), <TOTAL> GiB total; cloud disks: <list + snapshot
> evidence>. Consequences (support practice, docs pending): redeploying
> reassigns empty local disks — everything on them is erased; ID/IP
> stay; ~15-20 min. Before you redeploy: back up every local disk via
> <chosen route, steps>; after you do it, I can re-verify from the cloud
> side that the backup resources exist. I cannot trigger the
> redeployment for you — the entry is the console notice page; and I
> cannot see the notice itself — the text you pasted is my source.

## Escalation

If the customer demands the platform move the data, waive fees, restore
already-lost local-disk data, or execute the change: do not improvise —
use the handoff sentences (`handoff-map.md`) and point at a support
ticket. The real-ticket endings were escalation (billing/technical
teams, backend specialists, complaint channel), and this skill's honest
close is the same, one click earlier.
