# Multi-attach / shared disk prerequisites — condition chain

Authoritative source for every condition below is the official multi-attach document:

- Cloud disk multi-attach: `https://help.aliyun.com/zh/ecs/user-guide/enable-multi-attach.md`

Each condition in this file carries an **evidence label**. Read the label before quoting a verdict:

| Label | Meaning | How to present it |
|---|---|---|
| `confirmed` | Backed by the official document and by observed support behaviour. | State it as the requirement. |
| `ticket-derived` | Observed in real support tickets only; no official document was available while this file was written. | State it **with a manual-review caveat** and point at the official document; never present it as a specification. |
| `unverified` | Not established by any evidence available to this skill. | Say UNKNOWN and name the document or console page that settles it. |

## The chain

A shared (multi-attach) disk works only when **all** links hold. Tickets in this tier almost always fail
on one link while the customer assumes another.

### 1. The instance type must be NVMe-based — `confirmed` (family list: partly `ticket-derived`)

Multi-attach depends on the NVMe protocol. An instance type whose family does not expose NVMe cannot take
part in a multi-attach disk, regardless of what the disk itself is configured for.

Evidence-backed family verdicts (the same table is embedded in `../scripts/_constants.py`):

| Family | NVMe | Multi-attach | Label |
|---|---|---|---|
| `r7se` (storage-enhanced) | yes | yes | `confirmed` |
| `c8i` | yes | yes | `ticket-derived` |
| `c9i` | yes | yes | `ticket-derived` |
| `c7` | **no** | **no** | `ticket-derived` |

Any other family is `unverified`: the entry script returns `UNKNOWN` for it, and the correct answer is to
consult the official document, not to reason from the naming pattern. This is deliberate — telling a
customer a family works when it does not reproduces the exact dead end these tickets hit at the purchase
page.

### 2. The image must carry the NVMe driver **and** have its NVMe attribute set — `confirmed`

For an NVMe-based instance type, the purchase page only offers images that (a) have the NVMe driver
installed inside the guest image and (b) have the image attribute flagged as NVMe-supported. A custom image
that misses either half is simply not selectable, with no explanation on the page — which is why customers
read it as a stock or zone problem instead of an image problem.

**Neither half is visible through this skill's read-only cloud queries.** This is the single most important
boundary in the skill: the only way to close this link is the customer self-check in `nvme-image-check.md`.

### 3. Changing to a newer family may also require a newer image OS — `ticket-derived`

When an existing instance is moved to a newer NVMe-capable family, the console hides target families whose
image OS floor the current image does not meet. The observed case: a Debian 10 image was not accepted for
8th-generation Intel families, which require Debian 11 or later, so those families never appeared as
selectable options even though the customer had already installed the NVMe driver.

Treat the specific version floor as unverified for any OS other than the observed Debian case, and say so.
Other OS families may have their own floors; the official instance-family documentation is the place that
settles it.

### 4. The disk itself must be created with the multi-attach attribute — `confirmed` (attribute), `ticket-derived` (disk type)

The attribute is decided when the disk is created and is not something a running guest can opt into later.
Observed tickets involve ESSD PL0 / PL1 data disks. Read the attribute back with the `disks` mode
(`MultiAttach` field) — but note the response field may be absent for some API versions: absence is
reported as a field gap and must be confirmed in the console, never read as "not multi-attach".

Enabling or changing the attribute is a mutating operation: out of scope here, done by the customer in the
console.

### 5. Device names in the guest do not identify the disk — `confirmed`

On an NVMe-based instance, attached data disks appear as `/dev/nvme0n1`, `/dev/nvme1n1`, … and **the order
is not guaranteed to match any cloud-side ordering, and may differ between the instances that share the
disk.** The only safe identifier is the disk serial: reconcile every guest device against the cloud-side
`Serial` before any partitioning, formatting or raw-device handover. Procedure: `disk-serial-mapping.md`.

On a shared disk this link is a data-safety control, not a convenience: initializing the wrong device
destroys another instance's data.

### 6. An empty data disk is not usable until it is initialized inside the guest — `confirmed`

After a successful attach, a brand-new data disk still needs partitioning and a file system (or explicit
raw-device use) before the workload can use it. That is a change to the customer's data, so this skill only
points at the official steps and only **after** link 5 reconciles every device.

A cluster file system (OCFS2, ASM) or Oracle RAC on shared storage is a separate deployment topic, out of
scope for this skill:
`https://help.aliyun.com/zh/ecs/user-guide/deploy-a-cluster-file-system-based-on-nvme-disks.md`

## Reference documents

Captured during analysis from documentation search and from support conversations; **not re-fetched at
runtime** — re-open a link before quoting it.

| Topic | URL |
|---|---|
| Enable multi-attach (authoritative for conditions) | `https://help.aliyun.com/zh/ecs/user-guide/enable-multi-attach.md` |
| Adapt an existing custom image to NVMe system disks | `https://help.aliyun.com/zh/ecs/adapt-linux-custom-images-to-nvme-based-system-disks` |
| Deploy a cluster file system on NVMe shared disks | `https://help.aliyun.com/zh/ecs/user-guide/deploy-a-cluster-file-system-based-on-nvme-disks.md` |
| Create a data disk (steps the customer runs themselves) | `https://help.aliyun.com/zh/ecs/user-guide/create-a-disk.md` |
| Re-initialize a data disk (mutating; identify and hand off) | `https://help.aliyun.com/zh/ecs/user-guide/re-initialize-a-data-disk.md` |

Gaps intentionally left open in this file, because no source was available to close them:

- No official document was found for device-name-to-serial reconciliation; link 5 rests on the commands
  support engineers actually gave customers. Serial matching is the basis used here; a WWID-based basis was
  raised by a customer but never answered in the available evidence.
- No official instance-family / image-OS compatibility matrix was available; link 3 is ticket-derived.
- No verified customer-facing error-code catalogue exists for this tier, so triage is by described symptom
  (see `symptom-triage-and-handoff.md`), never by guessed error strings.
