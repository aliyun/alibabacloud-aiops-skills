# Replacement constraints & rules -- evidence ledger

Every rule below carries a **source** (a support-ticket evidence id or an
official help-document URL) and, where the evidence is thin, a **confidence**
marker. Present each rule TOGETHER with its source. Where confidence is low,
tell the customer it must be confirmed against the linked official document
before it is relied upon -- never state a low-confidence item as an official
product rule.

## 1. Cross OS-type replacement (Windows <-> Linux)
- **Rule:** For an existing instance, replacing between different OS *types*
  (Windows <-> Linux) is reported as not supported in mainland-China and
  overseas regions; only same-type replacement is offered. A missing console
  option is usually this policy, not a defect.
- **Source:** ticket evidence 0005PRAAFW, 0009LR8ARD, 00085RSFWE (agent replies).
- **Confidence:** LOW. No official restriction document was located during
  authoring. Confirm against
  `https://help.aliyun.com/zh/ecs/user-guide/replace-the-operating-system-of-an-instance.md`
  and `https://help.aliyun.com/zh/ecs/operating-system-operation-and-maintenance-faqs.md`
  before quoting.
- **Alternative path to offer:** snapshot / custom image -> new purchase of the
  desired OS -> migrate data (verified customer path in ticket 00073S0NHZ);
  refunds / unsubscription are commercial, human-handled.

## 2. Windows graphical desktop memory threshold
- **Rule:** Graphical-desktop Windows Server images are hidden from the
  selectable list when instance memory is below **2048 MiB (2 GiB)**; the
  customer must upgrade the specification first (a manual customer action).
- **Source:** ticket evidence 0003ES3HD7.
- **Confidence:** MEDIUM (single ticket).
- **Determined from:** `ecs:DescribeInstances` (`Memory`, `InstanceType`).

## 3. Image-name recognition for desktop editions
- **Rule:** Graphical Windows editions are named like "Windows Server 2022
  Datacenter 64-bit"; names containing "Version" or "Container" denote
  Core / container editions **without** a graphical desktop.
- **Source:** ticket evidence 0003ES3HD7.
- **Confidence:** MEDIUM (single ticket).
- **Determined from:** `ecs:DescribeImages` (`Name`, `OSNameEn`).

## 4. Shared / custom image region consistency
- **Rule:** A shared (or copied) image can only be selected for replacement if
  it resides in the **same region** as the target instance. Otherwise the
  customer must first copy the image into that region.
- **Source:** ticket evidence 000G2RJ03G.
- **Confidence:** MEDIUM.
- **Doc:** `https://help.aliyun.com/zh/ecs/user-guide/copy-an-image`
- **Determined from:** `ecs:DescribeImages` in the instance's region
  (`ImageOwnerAlias`, presence of the image id / name).

## 5. System disk is wiped (irreversible)
- **Rule:** Replacing the OS replaces the system disk; **all** data on it is
  permanently lost and the operation cannot be undone. Backup first.
- **Source:** official replace-OS document; tickets 000G2RJ03G, 000D0RF7CS.
- **Confidence:** HIGH.

## 6. Data-disk retention across replacement
- **Rule:** Data disks are affected by the replacement in ways that MUST be
  confirmed against the official document; take a fresh data-disk snapshot as
  well when present. Do **not** assert retention semantics from memory.
- **Source:** ticket 00047S4GXN (agent advised a data-disk snapshot too).
- **Confidence:** LOW / pending official-doc confirmation.
- **Doc:** `https://help.aliyun.com/zh/ecs/user-guide/quickly-create-and-use-disks.md`

## 7. Public IP and ICP filing do not change
- **Rule:** Replacing the OS does **not** change the instance's public IP; an
  ICP filing bound to that IP keeps working. Changing the public IP is a
  separate, irreversible EIP conversion with financial risk -- out of scope.
- **Source:** ticket 00047S4GXN (agent statement); EIP billing note
  `https://help.aliyun.com/zh/ecs/billing-faq#section-q8n-xvj-tob` (ticket 00073S0NHZ).
- **Confidence:** MEDIUM (cross-check the official replace-OS document).
- **Determined from:** `ecs:DescribeInstances` (`PublicIpAddress`).

## 8. Snapshot-first policy
- **Rule:** Before any replacement guidance is acted on, confirm a recent
  system-disk snapshot exists; if not, the customer creates one first in the
  console (this skill only reads the existing snapshots and reports how recent
  the newest one is; it never creates one). Snapshots are billed
  separately while they exist.
- **Source:** tickets 0003ES3HD7, 00047S4GXN, 000G2RJ03G, 000D0RF7CS.
- **Docs:** `https://help.aliyun.com/zh/ecs/user-guide/create-a-snapshot`,
  `https://help.aliyun.com/document_detail/56159.html`.

## 9. Applications must be redeployed after the change
- **Rule:** A snapshot protects data, not a running environment: websites,
  runtimes and services on the system disk must be reinstalled/redeployed.
- **Source:** ticket 000D0RF7CS. **Confidence:** MEDIUM.

## 10. Commercial / campaign-price risk
- **Rule:** A configuration change or replacement can make promotional pricing
  unavailable at renewal; refunds, price appeals and unsubscriptions are
  commercial, human-handled. Disclose the risk; do not resolve it here.
- **Source:** tickets 0003ES3HD7, 0004PS7WH6, 00085RSFWE. **Confidence:** MEDIUM.

## 11. Precondition: instance must be stopped
- **Rule:** Replacement requires the instance to be **Stopped**. Stopping is a
  manual customer action; this skill never stops/starts/reboots instances.
- **Source:** ticket 000GJRSGS0; official replace-OS document.

## 12. GPU-driver image / spec / OS compatibility
- **Rule:** A pre-installed GPU-driver image may be incompatible with certain
  instance specs or OS versions; the customer should choose a compatible OS and
  install the driver (e.g. via Cloud Assistant).
- **Source:** ticket 000CTRHZ5T (summary). **Confidence:** LOW -- no official
  compatibility matrix was located during authoring; do not enumerate a matrix
  from memory.

## Mis-trigger note
Five of twenty evidence tickets began with "reinstalled the OS but still ..."
where the intent was NOT a replacement (0001FRYFZN, 0008MRSYSY, 000BSRFL9W,
000ACRLDA2, 000B9R98AC). Tie triggers to a *replacement intent*
(wants-to / is-doing / just-did / cannot-do); route a bare "reinstall did not
fix <symptom>" report through the handoff table in `symptom-map.md`.
