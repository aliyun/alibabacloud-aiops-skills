---
name: alibabacloud-ecs-local-disk-risk-guide
description: |
  Read-only guide for ECS instances with local disks or special local storage (big-data, local SSD/HDD or persistent-memory families): checks disk facts, answers local-disk data-risk rules, and gives backup, redeploy and migration steps the customer runs manually.
  Use when customers say: "my local disk data is lost", "can an ECS local disk take a snapshot", "physical machine hardware exception risk notice", "will redeploying wipe my local disks", "migrate local disk instance to cloud disk", "System.IO.IOException on disk copy".
  Do NOT use: disk expansion or volume repair -> alibabacloud-ecs-disk-expand-diagnosis; disk initialization -> alibabacloud-ecs-disk-init-guide; expiry lifecycle -> alibabacloud-ecs-expiry-lifecycle-guide; bill attribution -> alibabacloud-ecs-billing-attribution-diagnosis; SSH, RDP or locked account -> alibabacloud-ecs-login-credential-repair.
---

# ECS Local-Disk Risk Guide

Guide for Alibaba Cloud ECS instances that carry **local disks** (disks backed by the host machine's own physical drives): local SSD families, big-data local HDD families, persistent-memory instances, and the related "special storage" questions (elastic ephemeral disks, local disk vs cloud disk vs NAS, data-risk wording such as "my local disk data is lost", "can this instance take a snapshot", "I received a physical machine hardware exception risk notice", "will redeploying wipe my local disks", "migrate local disk instance to cloud disk", "is local disk data kept after expiry").

The entry point of every conclusion is one fact: **are the disks of this instance local disks or cloud disks?** That fact comes only from read-only cloud queries run by the script — never from how the customer describes a drive letter or capacity. On top of the verified disk inventory the skill answers the local-disk data-risk rules (no snapshot support, host-redeploy reinitialization, recovery limits, expiry retention differences) and outputs manual step lists **the customer performs in the console**, then re-verifies the result with the same read-only queries.

## Absolute Rules

1. **ABSOLUTE PROHIBITION (read-only enforcement):** Under **NO** circumstances may this skill generate, write or execute any command or script that calls a mutating ECS action — including every `Create*`, `Modify*`, `Update*`, `Delete*`, `Attach*`, `Detach*`, `Reset*`, `Release*`, `Import*`, `Revoke*`, `Bind*`, `Unbind*`, `Redeploy*`, `Start*`, `Stop*`, `Reboot*` style operation — nor provide such commands "for the user to run manually" as if the skill performed them. Snapshot creation, disk purchasing/attaching, redeployment, private-IP change, disk initialization, formatting, partition or volume state changes are all executed **by the customer in the console**; this skill only supplies the step list and later re-verifies.
2. **ABSOLUTE PROHIBITION (no guest execution):** This skill never runs **any** command inside a customer instance — not even read-only ones. Cloud Assistant, Workbench or terminal "into the system" approaches are out of scope. Guest-side facts (drive letters, volume online/offline state, file-system status, disk SerialNumber read from inside Windows/Linux, measured read/write speed) are obtained exclusively by asking the customer to check and paste back readings, per `references/local-disk-risk-guide__guest-selfcheck-guide.md`.
3. **API WHITELIST:** The only permitted OpenAPI actions are the four read-only ECS queries — `DescribeInstances`, `DescribeDisks`, `DescribeSnapshots`, `DescribeInstanceStatus` (product `ecs`, API version `2014-05-26`, each requires `RegionId`) — plus `sts:GetCallerIdentity` for identity traceability. Actions outside this whitelist must never be called or suggested as skill-run steps. No product-level wildcard action (asterisk form) is authorized. See [references/ram-policies.md](references/ram-policies.md).
4. **NO FABRICATION:** Conclusions must be grounded in data returned by the whitelisted queries or in the rule knowledge in `references/` and the scripts' embedded tables. Every rule carries an evidence label: `DOC-VERIFIED` (official URL cited) or `EXPERIENCE-PENDING` (support-ticket-derived wording, official documentation not yet attached). `EXPERIENCE-PENDING` rules must be relayed as experience-level statements with that label — never as guaranteed terms. Local-disk IOPS/throughput figures, retention-day guarantees and monetary amounts have **no verified source in this skill**: refuse to quote numbers and route to official docs, the pricing page or the billing skill.
5. **TRIAGE BEFORE ANSWERING:** The word "local" is ambiguous and "local disk" exists in other products. Before anything else: if "local" means the customer's own PC or office machine (e.g. a backup that failed with "not enough space" on a mapped drive), stop — it is not ECS. If the "local disk" belongs to an RDS database instance or another non-ECS product, declare the scope boundary and route to that product. Only an ECS instance's local/special storage enters this skill; requests that fall to neighbours follow [references/local-disk-risk-guide__handoff-map.md](references/local-disk-risk-guide__handoff-map.md) with the given handoff sentence.
6. **EXECUTION RULE FOR ERRORS:** On any API error log `[WARN] <Code>: <Message>` to stderr and continue with the remaining queries; never silently skip a step and never conclude from a single failed call. Evidence that could not be collected is listed under `Limitations` and the run degrades to `STATUS: DEGRADED`. Permission denials report the exact missing action and the minimal policy fragment from [references/ram-policies.md](references/ram-policies.md); the failure literals are `NoPermission` / `ImplicitDeny`.
7. **EVIDENCE-FIRST VERDICTS:** No determination may be asserted without the corresponding readout: disk-class verdicts need `DescribeDisks` data; "backup completed" needs the re-run to show the cloud disk/snapshot; anything needing guest-side data or host-side maintenance notices must be stated as **not obtainable by this skill** and returned as a readback request or handoff — never simulated. If a disk `Category` value cannot be classified confidently, output "cloud side inconclusive" and ask for the console disk-type screenshot; do not guess.

## Trigger Conditions

Use this skill when the customer's own wording matches one of these phrases (the same list the `description` advertises):

- "my local disk data is lost"
- "can an ECS local disk take a snapshot"
- "physical machine hardware exception risk notice"
- "will redeploying wipe my local disks"
- "migrate local disk instance to cloud disk"
- "System.IO.IOException on disk copy"

Match on the symptom sentence, not on root-cause vocabulary; `System.IO.IOException` is a customer-pasted error string from real tickets. Customers rarely state the technical cause. When the customer cannot provide a standard instance ID (`i-` form) or the region, still run the entry script: it exits `STATUS: FAIL` with a `NEXT_ACTION` naming exactly what to ask for — never guess identifiers.

## Execution Principle

All cloud evidence MUST be gathered by running `scripts/axes/local_disk_risk_guide/check_local_disk_risk.py` (single entry). The Agent may NOT assemble its own `aliyun` CLI commands, call the APIs directly, or add any action beyond the whitelist — the script embeds pagination, retry, credential masking, degradation bookkeeping and observability that ad-hoc commands lack. Knowledge questions are answered from the script's `--question` mode or from `references/`, never from model memory. There is deliberately **no fallback to manual CLI** when the script fails: a failed evidence call is a finding (`STATUS: DEGRADED`), not a reason to improvise.

## Observability

Every OpenAPI call issued by the scripts (through the aliyun CLI) carries:

- **User-Agent template**: `AlibabaCloud-Agent-Skills/{skill-name}/{session-id} skill-version/{skill-version}`, with `{skill-name}` = `alibabacloud-ecs-local-disk-risk-guide`.
- **session-id**: a 32-character hex string (`uuid.uuid4().hex`) generated once per script run and attached to **every** CLI invocation of that run (including the `sts get-caller-identity` identity check), so all calls of one diagnosis correlate.

The shared layer in `scripts/axes/local_disk_risk_guide/_cli.py` implements this automatically: the session-id is created lazily on first use, cached for the rest of the run, and passed via the `--user-agent` argument.

## Prerequisites

1. **aliyun CLI 3.x** — the ECS queries run in built-in metadata mode (`aliyun ecs describe-instances --region-id ...`), and the identity check runs in plugin mode (`aliyun sts get-caller-identity`). No SDK, no HTTP signing. Install guide: https://help.aliyun.com/document_detail/121541.html
2. **Python 3.9+** — standard library only (see `scripts/requirements.txt`).
3. **Alibaba Cloud credentials** — resolved automatically by the aliyun CLI default credential chain (environment or `~/.aliyun/config.json`). Never read, print, pass or ask for AK/SK/STS tokens explicitly.

Visibility boundary: the read-only queries only see resources of the **current credential's account plus the given `RegionId`**. Cross-account instances, or resources located only by a hostname / public IP, cannot be verified — state this honestly and route the customer to the owning account.

## Authentication

```bash
cd $SKILL_DIR

# Verify caller identity (informational; credentials come from the CLI default chain)
python3 scripts/axes/local_disk_risk_guide/sts_token.py
```

If `sts get-caller-identity` fails, the default credential chain is not configured — guide the user to run `aliyun configure`; never request credentials.

## User Confirmation

Because the skill is strictly read-only and never executes anything inside an instance, no confirmation gate is required before running the scripts. Confirmation discipline lives at the scope boundary instead: every mutating action the case needs (buy a temporary pay-as-you-go cloud disk, copy data, create snapshots of cloud disks, trigger the redeployment shown in the console notice, change the private IP) is **performed by the customer in the console**, after the skill has spelled out the steps, the irreversible consequences (local-disk data is erased on reinitialization) and the re-verification command. Requests that ask the skill itself to do any of these are declined with the handoff sentence.

## Orchestration

One read-only entry script gathers evidence and answers rule questions; the reference modules interpret it.

| Module | Responsibility |
|---|---|
| M1: Local-disk rules | Data-risk rule table with evidence labels and doc URLs |
| M2: Families & storage types | Instance-family to local-storage-type mapping; elastic ephemeral disk supportability policy |
| M3: Disk inventory & readback | How the whitelisted queries classify disks; unknown-category degradation; customer readback fields; re-verification protocol |
| M4: Backup & migration steps | Customer-executed backup routes and the four-step local-disk-to-cloud-disk migration, with hard constraints |
| M5: Host risk notice | How to interpret a host-machine hardware-risk notification and the redeploy consequences |
| M6: Guest self-check guide | Readback request list for facts the cloud API cannot see (this skill never runs them) |
| M7: Handoff map | Neighbour-skill routing criteria and handoff sentences |
| M8: RAM policies | Minimal read-only RAM policy and auth-failure output format |

### Exit codes (contract)

- `0` — the run produced a conclusion: `STATUS: OK`, or `STATUS: DEGRADED` when part of the evidence was unavailable (missing steps recorded as `[WARN]` on stderr and under `Limitations`; the conclusion stays usable).
- `1` — no usable conclusion: `STATUS: FAIL` (required input missing, identifiers not standard-shaped, or every evidence call failed). `NEXT_ACTION` states what to ask the customer for.
- `2` — argparse usage error only; a diagnosed condition never exits `2`.

## Module Index

| Module | Document |
|---|---|
| M1: Local-disk rules (evidence labels + cited URLs) | [references/local-disk-risk-guide__local-disk-rules.md](references/local-disk-risk-guide__local-disk-rules.md) |
| M2: Families & special storage types | [references/local-disk-risk-guide__local-disk-families.md](references/local-disk-risk-guide__local-disk-families.md) |
| M3: Disk inventory & re-verification protocol | [references/local-disk-risk-guide__disk-inventory-and-readback.md](references/local-disk-risk-guide__disk-inventory-and-readback.md) |
| M4: Backup routes & migration playbook (customer-executed) | [references/local-disk-risk-guide__backup-and-migration-steps.md](references/local-disk-risk-guide__backup-and-migration-steps.md) |
| M5: Host risk notice interpretation | [references/local-disk-risk-guide__host-risk-notice.md](references/local-disk-risk-guide__host-risk-notice.md) |
| M6: Guest self-check readback list | [references/local-disk-risk-guide__guest-selfcheck-guide.md](references/local-disk-risk-guide__guest-selfcheck-guide.md) |
| M7: Handoff map & routing sentences | [references/local-disk-risk-guide__handoff-map.md](references/local-disk-risk-guide__handoff-map.md) |
| M8: Minimal read-only RAM policy | [references/ram-policies.md](references/ram-policies.md) |

## Input Parameters

- `--region-id` (**required**, e.g. `cn-hangzhou`): every whitelisted ECS action needs `RegionId`. Never auto-guess it — if the customer does not know the region, the script asks.
- `--instance-id` (**required for `--inspect`**): a standard `i-...` instance ID. Hostnames, custom machine names and public IPs are rejected with a fixed ask-for-standard-ID message (a known real-world blocker in these tickets).
- `--disk-id` (required for `--check-disk`): a `d-...` disk ID for ownership / availability-zone consistency checks.
- `--question "<customer original wording>"` (knowledge mode, no cloud calls).
- Optional: `--json`, `--profile <name>`, `--with-status` (adds the `DescribeInstanceStatus` cross-check).
- **UID**: always omitted — derived via `aliyun sts get-caller-identity` and used only as a traceability label. Auto-fill first, ask second — and **declare** it: any auto-filled/auto-derived value (UID trace label, per-run region scope) must be stated explicitly in the report.

## Diagnostic Flow

### Step 1: Triage, then collect inputs

Apply Absolute Rule 5 first (is "local" an ECS disk at all? is this a billing / volume-repair / connectivity / compliance case?). Then require a standard `InstanceId` + `RegionId` (or `DiskId`). Missing or malformed input is not guessed — the script's `STATUS: FAIL` output is put back to the customer verbatim.

### Step 2: Per-instance evidence audit (main branch)

```bash
cd $SKILL_DIR && python3 scripts/axes/local_disk_risk_guide/check_local_disk_risk.py \
    --inspect --region-id <RegionId> --instance-id i-xxxxxxxx001 [--with-status] [--json]
```

The script fetches the instance facts, the full disk inventory (classifying each disk local / cloud / unknown from `Category`), and the snapshot list, then emits: the disk table, the local-disk presence verdict, the applicable risk rules with evidence labels, the backup capacity figure (total GiB of local disks — what a customer-run backup target must at least hold), the `Limitations` block (guest-side and host-side facts the cloud API cannot see), and the re-verification command.

### Step 3: Region-wide batch audit

```bash
cd $SKILL_DIR && python3 scripts/axes/local_disk_risk_guide/check_local_disk_risk.py --scan --region-id <RegionId>
```

Produces the preventive risk list — every instance in the region whose storage includes local disks, with capacity and snapshot evidence — the "which instances carry local disks and zero backup evidence" inventory that turns this skill from reactive to proactive.

### Step 4: Single-disk / special-storage check

```bash
cd $SKILL_DIR && python3 scripts/axes/local_disk_risk_guide/check_local_disk_risk.py \
    --check-disk --region-id <RegionId> --disk-id d-xxxxxxxx001
```

Answers the cloud-side half of "I bought a disk but the server does not see it": does the disk exist in this region, which instance owns it, and is its availability zone consistent with the instance. Whether the instance family supports an elastic ephemeral disk at all is answered by the M2 policy (console/official-doc check — not asserted from memory). Guest-side visibility (disk online/offline, initialization) is handled ONLY as a customer readback request for read-only listings (M6): the skill never issues in-guest commands itself and never suggests any volume-state change (a real ticket shows a customer who followed forced-offline advice and lost a volume).

### Step 5: Rule & process answers, then re-verify

For "can it be snapshotted / will redeploy erase data / what are the backup routes / how does the migration work / what happens at expiry / performance numbers" questions run the knowledge mode (no cloud calls):

```bash
cd $SKILL_DIR && python3 scripts/axes/local_disk_risk_guide/check_local_disk_risk.py --question "<customer original wording>"
```

Relay the matched topic answer **with its evidence label**; run Step 2 first whenever the answer depends on whether the disks are really local. After the customer finishes any manual step, re-run the same Step 2/4 command and compare — new cloud disk rows / snapshot rows are the completion evidence. Close the report per the Final Answer Contract.

## What This Skill Cannot See

- Guest-side view: drive letters, volume online/offline, file-system state, disk serial as seen inside the OS, actual read/write problems → readback request (M6), never self-executed inspection.
- Host-side maintenance/ops notices and their exact text → only what the customer pastes; no cloud read-only query is in scope here for notice content or urgency.
- Per-family local-disk IOPS/throughput **numbers** → refuse without an official source; the family-to-storage-**type** classification is available (M2).
- Billing, resource-package deduction, refund, invoice → billing neighbours; this skill only names which fee categories a backup route touches.
- Data compliance questions and other products' "local disks" → declared out of scope, routed.
- In-place recovery of a failed local disk → does not exist in-product; recovery expectations are set by rules R2/R11 and a support ticket.

## Important Notes

- **Never offer a cloud-disk remedy as a local-disk solution.** "Just snapshot/roll back the data disk" is only valid for cloud disks; on a local-disk instance it is an invalid exit (real tickets show customers being told this and failing). Classify first, then answer.
- **Redeploy erases local disks.** The planned redeployment (host migration) reassigns empty local disks; instance ID and IP stay unchanged and the process typically takes 15-20 minutes; all local-disk data must be backed up by the customer beforehand (`EXPERIENCE-PENDING`, rule R3).
- **Snapshots verify existence, not content.** The re-verification loop proves a snapshot/cloud disk row appeared; data completeness is up to the customer's own check.
- **Retention wording is not a guarantee.** The "cloud disks retained 15 days after expiry, local disks released at any time" contrast is `EXPERIENCE-PENDING` (rule R5); relay it with the label and route renewal/commercial questions to the expiry-lifecycle neighbour.
- Read-only again, in one line: the four whitelisted `Describe*` queries plus `sts:GetCallerIdentity`; nothing else, never inside the instance.

## Examples

**Example 1 — snapshot feasibility for a data disk**

> User: "My data disk is a local disk on an ECS instance — can I take a snapshot before the maintenance window?"

```bash
python3 scripts/axes/local_disk_risk_guide/check_local_disk_risk.py --inspect --region-id cn-hangzhou --instance-id i-xxxxxxxx001
python3 scripts/axes/local_disk_risk_guide/check_local_disk_risk.py --question "local disk snapshot not supported"
```

Report the verified disk classes (which disks are local, sizes, which cloud disks already have snapshots), relay rules R1/R2/R3 with evidence labels, then give the backup-route step list (M4) the customer executes and the re-verification command.

**Example 2 — physical-machine hardware risk notice**

> User: "I received a notice that the physical machine has a hardware exception risk. What happens if the instance is redeployed? About 20 TB sits on its local disks."

```bash
python3 scripts/axes/local_disk_risk_guide/check_local_disk_risk.py --inspect --region-id cn-beijing --instance-id i-xxxxxxxx002
```

Follow M5: interpret the pasted notice, quantify the exposure from real data (local disk count / total GiB / existing cloud-disk backup evidence), list the backup routes and the console-side redeploy entry as a customer action; state plainly that this skill neither triggers the redeployment nor moves the data, and cannot read the notice server-side.

**Example 3 — migration to a cloud-disk instance keeping the private IP**

> User: "Our three Greenplum-on-ECS instances use local disks. We want cloud-disk instances with the same private IPs."

```bash
python3 scripts/axes/local_disk_risk_guide/check_local_disk_risk.py --scan --region-id cn-hangzhou
python3 scripts/axes/local_disk_risk_guide/check_local_disk_risk.py --inspect --region-id cn-hangzhou --instance-id i-xxxxxxxx003
```

Output the per-instance disk inventory and capacity, the four-step process (system-disk snapshot → custom image → new cloud-disk instance in the same region/zone → manual data copy; private-IP change requires a stop) as **customer-executed steps with the official doc links** (M4), the hard constraints, and the re-verification commands; snapshot/image creation, data copy and IP change are never performed by this skill.

## Available Scripts

| Script | Purpose |
|---|---|
| `scripts/axes/local_disk_risk_guide/check_local_disk_risk.py` | Single entry: `--inspect` (per-instance disk/snapshot evidence audit), `--scan` (region-wide local-disk risk list), `--check-disk` (disk ownership + availability-zone consistency), `--question` (embedded rule answers, no cloud calls); `--json`, `--profile`, `--with-status` options |
| `scripts/axes/local_disk_risk_guide/sts_token.py` | Caller identity via `aliyun sts get-caller-identity`; UID traceability label |
| `scripts/axes/local_disk_risk_guide/_cli.py` | Shared CLI layer: argument-list subprocess calls with per-call timeout, retry with backoff on transient errors, credential masking of stderr, session-id User-Agent injection |
| `scripts/axes/local_disk_risk_guide/_constants.py` | Whitelist, limits, disk-classification and family tables, rule and FAQ knowledge (embedded as code constants — no data files) |

## Error Handling

| Error | Cause | Resolution |
|---|---|---|
| No credentials | Default credential chain not configured | Guide `aliyun configure`; never ask for AK/SK |
| `NoPermission` | RAM policy missing a whitelisted read action | Name the missing action, emit the minimal policy fragment from [references/ram-policies.md](references/ram-policies.md), `[WARN]` and continue |
| `ImplicitDeny` | Policy does not allow the read action | Same handling as `NoPermission`; never claim a permission "is missing" for an action outside the whitelist |
| `InvalidParameter` | Malformed region/ID input | `[WARN]`, re-ask the customer for the standard `i-...` / region form |
| `Throttling` | Request rate limited | Automatic backoff retries (3 attempts), then `[WARN]` and continue |
| `InternalError` / `ServiceUnavailable` | Transient service failure | Automatic retries; persistent failure degrades the report, never invents values |
| Instance/disk not visible | Wrong region, or resource in another account | Report the visibility boundary; ask for region/owning account; do not conclude "resource deleted" |

## Final Answer Contract

The final answer to the customer MUST:

1. Lead with the script's `Summary` and its `STATUS` (`OK` / `DEGRADED` / `FAIL`) relayed faithfully; the `NEXT_ACTION` line drives what happens next.
2. Quote only real values from the script output (disk IDs, categories, sizes, zones, snapshot counts); declare every auto-derived parameter (UID label) explicitly.
3. Attach the evidence label to every rule quoted (`DOC-VERIFIED` with the URL, or `EXPERIENCE-PENDING`), and state the read-only visibility boundary.
4. Present every remedy as "steps for the customer to execute in the console / inside their OS (this skill does not run them) + the re-verification command", never as an executed fix or an automatic backup-before-action.
5. End with the handoff sentence and target skill for out-of-scope requests instead of a simulated outcome.
