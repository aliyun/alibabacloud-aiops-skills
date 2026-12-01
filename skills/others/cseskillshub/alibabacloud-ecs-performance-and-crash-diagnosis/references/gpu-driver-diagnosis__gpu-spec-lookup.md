# M3: GPU Spec Lookup & Change-Feasibility Discipline

Knowledge module for the attribute (C3) and spec-lookup (C5) axes. Live numbers come from `DescribeInstanceTypes` / `DescribeInstances`; the reading rules below decide how they may be stated.

## 1. Which types carry a GPU (naming rule)

Per the official naming/classification doc (https://help.aliyun.com/zh/ecs/user-guide/instance-specification-naming-and-classification.md):

| Prefix (after `ecs.`) | Class | GPU |
|---|---|---|
| `gn<number>...` | GPU compute-optimized (virtualized passthrough) | yes |
| `ebmgn<number>...` | bare-metal GPU | yes |
| `vgn<number>...` | vGPU-accelerated (GRID) | yes (GRID driver track) |
| `sgn<number>...` | shared GPU (GRID) | yes (GRID driver track) |
| `u1`, `g*`, `c*`, `r*`, ... | general/compute/memory | **no GPU** |

The entry script encodes this as `GPU_FAMILY_PATTERNS` and always cross-checks against the API's `GPUAmount` field when the type is queryable. Naming says GPU but `GPUAmount=0` → trust the API and say so.

## 2. CPU-to-GPU change feasibility (recorded ticket answer)

- A general (CPU) instance **cannot** be changed into a GPU instance family: different underlying hardware and billing model — architecturally unsupported. The supported route is to purchase a GPU instance and migrate (an image copy can carry the system disk).
- Within the **same GPU family**, instance-type change IS supported **when the target has stock** — pre-screen with `--check-stock` (read-only). "Bought a low-end GPU card, can freely swap to high-end later" is only true inside the family and inside availability.
- The change itself is a customer/console action; this skill only reads feasibility.

## 3. Stock vs visibility (two different states)

| State | Evidence | Route |
|---|---|---|
| Offered but sold out | `DescribeAvailableResource` shows the type with a non-available status; buy attempts return `OperationDenied.NoStock` | try another zone/region, or wait — nobody can manufacture stock via API |
| Family not listed for the account/region | type absent from the availability result although public docs list it | account allowlisting (whitelist approval) — a **human** process; file via console ticket channel, see [whitelist-and-confirm.md](whitelist-and-confirm.md) |

## 4. Bandwidth & parameter wording (NVLink vs PCIe vs network)

Three numbers that must never be conflated when answering MPI/NCCL-style questions:

1. **GPU memory bandwidth** (chip spec, e.g. V100 16 GB HBM2 at 900 GB/s per the official gn6v table).
2. **Inter-GPU fabric inside one instance** (e.g. gn6v's 8x V100 via NVLink 2.0, 6 links, 300 GB/s total per GPU; PCIe Gen3 x16 ~32 GB/s bidirectional is the fallback path — intra-instance GPU traffic prefers NVLink).
3. **Inter-instance network bandwidth** (instance-to-instance, for multi-node MPI).

**Recorded evidence discipline:** in a real ticket of this tier the same engineer first answered "35 Gbit/s (from the family table anchor)" and later "up to 32 Gbit/s", with the units even mistyped once (`Git/s`) in the transcript. The lesson this skill implements: quote ONE figure, taken from the official family table (https://help.aliyun.com/zh/ecs/user-guide/gpu-accelerated-compute-optimized-and-vgpu-accelerated-instance-families-1 — the page carrying the gn6v parameter anchors), cite the page, and when two sources disagree, state both and name the authoritative one. For stricter inter-node needs, the recorded referral is the RDMA-capable super-computing cluster product line.

## 5. The no-guess rule (model not in the public catalog)

When a customer asks about a GPU model that neither `DescribeInstanceTypes` nor the public family tables contain (ticket examples: an `gn8v` chip-type question that had to be escalated offline; a "Zhenwu M530/M890" internal-codename-style question):

1. Verdict: "not found in the public catalog" — it may be an internal codename, unreleased, or a naming confusion.
2. NEVER estimate cards, memory or bandwidth for such a name (the support engineer who refused to invent specs was right; that ticket ended in an offline handoff).
3. Route the final answer to a human offline ticket; keep offering the public-catalog comparisons in the meantime.

## 6. Report format for spec answers

Every value carries its source: API-returned values are tagged `(DescribeInstanceTypes)`; documentation values carry the family-table URL; anything neither API nor doc supports is not stated. Multi-instance / multi-region comparisons are legitimate (batch the queries), invented cross-checks are not.
