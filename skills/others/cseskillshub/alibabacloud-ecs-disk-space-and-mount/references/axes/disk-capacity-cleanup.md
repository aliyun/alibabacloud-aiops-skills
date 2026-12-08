---
name: alibabacloud-ecs-disk-capacity-cleanup
description: |
  Read-only diagnosis for ECS disk capacity and inode exhaustion: gathers cloud-side evidence with the aliyun CLI, applies an embedded decision tree, and returns an evidence-based report with manual guidance only.
  Use when an ECS system disk or data disk is full, writes fail, or a file system runs out of inodes. Triggers: "disk is full", "No space left on device", "cannot write to disk", "system disk out of space", "data disk capacity exhausted", "inode exhausted", "too many small files", "file count limit reached".
  Do NOT use for instance health, boot, CPU or network faults (use alibabacloud-ecs-diagnose), and never to perform a resize, cleanup, deletion or snapshot removal: this skill declares no write permission.
---

# ECS Disk Capacity and Inode Diagnosis (Read-Only)

A customer-facing, evidence-first diagnosis skill for two closely related ECS
symptoms: a disk whose blocks are exhausted, and a file system whose inode table
is exhausted. Both surface to the application as the same message, so the skill
collects what the cloud API can prove, then hands the operator a short, explicit
list of in-guest readings that separates the cases.

The customer states a symptom, never a root cause. Match on the symptom wording
or the quoted error string, and let the script's decision tree do the routing.

## Customer symptoms in scope

| What the customer says | Decision-tree branch |
| --- | --- |
| "The disk is full", "No space left on device", writes or uploads fail | RC1 blocks exhausted |
| "Only a few thousand files but it still says full", "too many small files" | RC2 inodes exhausted |
| "The console usage looks fine, the OS says full", `du` and `df` disagree | RC3 deleted-but-open holder |
| "The application user cannot write, root can" | RC4 file-system reserve |
| "The disk filled up overnight" | RC5 one growing directory |
| "Can I just make the disk bigger", 40 GiB system disk | RC6 cloud capacity constraint |
| "Deleting snapshots should free the disk, right?" | RC7 snapshot misconception |
| Instance unreachable, boot failure, CPU or network fault | RC8 out of scope, hand off |

## ABSOLUTE PROHIBITION: this skill is read-only

This skill MUST NOT generate, write, execute, suggest-as-executable, or otherwise
cause any mutating cloud API call. That prohibition covers `Modify*`, `Create*`,
`Delete*`, `Release*`, `Reset*`, `Replace*`, `Attach*`, `Detach*`, `Reboot*`,
`Start*`, `Stop*` and every other action with side effects, and it applies even
when the customer explicitly asks the assistant to "just clean it up" or "resize
it for me".

Specifically prohibited:

* Resizing a disk, changing its category, or detaching or releasing a volume.
* Deleting, unlinking, truncating or moving any file inside a guest.
* Deleting snapshots or changing an auto-snapshot policy.
* Rebooting, stopping or starting an instance, or running commands inside the
  guest on the customer's behalf.
* Tuning a file system reserve, re-creating a file system, or any other
  in-guest change.

Where a fix requires one of those actions, the skill outputs **manual guidance
only**: what must be done, where in the console it is done, and who must approve
it. It never issues the action and never wraps it in a runnable command.

## Read-only API whitelist

These three actions are the complete permitted surface. Anything outside this
list is prohibited by design, and the scripts call nothing else:

| Product | Action | API version | Purpose |
| --- | --- | --- | --- |
| ecs | `DescribeDisks` | 2014-05-26 | Disk size, category, type, status, attach target, lifecycle and snapshot-policy fields |
| ecs | `DescribeInstances` | 2014-05-26 | Instance running state, zone, OS family, instance type |
| sts | `GetCallerIdentity` | 2015-04-01 | Prove the credential chain works and label the account |

ECS and STS are RPC-style products addressed through the `aliyun` CLI. The
identity call uses the plugin-style, lowercase-hyphenated subcommand form
`aliyun sts get-caller-identity`; the ECS reads keep their PascalCase action
names. The full machine-readable manifest is in
[related_apis.yaml](related_apis.yaml).

## Execution principle

Run the diagnosis **only** through the single entry point
[scripts/axes/disk_capacity_cleanup/disk_capacity_diagnose.py](scripts/axes/disk_capacity_cleanup/disk_capacity_diagnose.py). The
agent MUST NOT assemble ad-hoc `aliyun` commands, call the OpenAPI directly, or
improvise parameters: every cloud read goes through that script, which owns
paging, retries, timeouts, credential masking and the observability header.

Read-only OpenAPI cannot see used blocks inside a file system. The skill is
therefore honest about the split: cloud-side facts come from the API, block and
inode facts come from the operator's in-guest readings, and a conclusion that
needs both says which half is still missing.

## Prerequisites

* The `aliyun` CLI installed and on `PATH`, configured on the operator's machine.
* Python 3.8 or newer. The scripts use only the standard library, so
  [scripts/requirements.txt](scripts/requirements.txt) installs nothing.
* The read-only RAM actions listed in
  [references/ram-policies.md](references/ram-policies.md).

### Credentials

All authentication uses the default credential chain of the locally configured
CLI. The scripts never read, accept, store, echo or pass key material, and never
ask the customer for it. If the credential chain is broken, the report tells the
operator to repair it with `aliyun configure`; that is the only credential
remediation this skill mentions.

## Usage

```bash
python3 scripts/axes/disk_capacity_cleanup/disk_capacity_diagnose.py --region-id cn-hangzhou \
  --instance-id i-bp1xxxxxxxxxxxxxxxxx \
  --error-string "No space left on device" --symptom capacity

python3 scripts/axes/disk_capacity_cleanup/disk_capacity_diagnose.py --region-id cn-beijing \
  --disk-id d-example0000000000

python3 scripts/axes/disk_capacity_cleanup/disk_capacity_diagnose.py --region-id cn-shanghai \
  --scope region --output json

python3 scripts/axes/disk_capacity_cleanup/disk_capacity_diagnose.py --check-auth-only
```

`--region-id` is required for any scoped run, because disks and instances are
regional and the region is never guessed. Every value the run used, including
the page ceiling and the per-call timeout, is echoed in the report's
`Collected parameters` block, so nothing is silently defaulted. When the
customer has not supplied a region or a resource id, ask for it instead of
assuming one.

## Observability

Each run generates one session id with `uuid.uuid4().hex` (32 hex characters) and
attaches it to **every** CLI invocation through the `--user-agent` flag, using
the template below. This is what makes a run traceable end to end when a ticket
is escalated.

```text
AlibabaCloud-Agent-Skills/{skill}/{session-id} skill-version/{skill-version}
```

Resolved for this skill, a real header looks like:

```text
AlibabaCloud-Agent-Skills/alibabacloud-ecs-disk-capacity-cleanup/3f2c9a1e7b0d4e8fa5c6d1e0b9a8c7d5
```

The implementation lives in [scripts/axes/disk_capacity_cleanup/_cli.py](scripts/axes/disk_capacity_cleanup/_cli.py)
(`new_session_id`, `build_user_agent`, `build_command`) with the template as a
constant in [scripts/axes/disk_capacity_cleanup/_constants.py](scripts/axes/disk_capacity_cleanup/_constants.py). The session id is
printed at the top of the report; quote it when reporting a problem. Transport
hardening in the same module: argument-list `subprocess.run` with no shell, a
per-call timeout, jittered backoff on transient throttling or 5xx responses, and
credential masking applied to every error string before it is rendered.

## Permission failures

When a read is denied, the script names the exact missing action and renders it
with the literals `NoPermission` or `ImplicitDeny`, plus a pointer to the minimal
policy fragment in [references/ram-policies.md](references/ram-policies.md). It
does not retry a denial and does not soften it into a generic failure. The
recovery is always: an administrator attaches the missing read-only action, then
the identical command is re-run.

## Report contract

The final answer relays the script's own summary; it does not add conclusions the
data did not support.

| Field | Meaning |
| --- | --- |
| `STATUS: OK` | Evidence complete; exit code 0 |
| `STATUS: DEGRADED` | Partial evidence, `[WARN]` lines explain the gap; exit code 1 |
| `STATUS: FAIL` | Blocked (input rejected or no evidence collected); exit code 2 |
| `NEXT_ACTION` | The single next step, scoped to read-only or to manual guidance |

Report rules: quote only values the API returned, render a missing field as
`not returned` rather than a plausible default, declare every auto-filled
parameter, and keep the manual guidance steps attributed to the operator. For an
out-of-scope request, such as "delete my old snapshots to free the disk", state
the boundary, name the console entry and the approval needed, and add the
human-handoff sentence from the report instead of acting.

## Knowledge and files

* [references/disk-capacity-cleanup__disk-capacity-inode-diagnosis.md](references/disk-capacity-cleanup__disk-capacity-inode-diagnosis.md)
  -- the RC1 to RC8 decision tree, the in-guest readings that separate blocks
  from inodes, and the file-system facts (bytes-per-inode, reserved blocks,
  where snapshot storage actually lives) that the report quotes.
* [references/ram-policies.md](references/ram-policies.md) -- the three
  read-only actions, the minimal policy, and the denial recovery path. No
  wildcard and no write action is granted.
* [related_apis.yaml](related_apis.yaml) -- the verified API manifest, one entry
  per action the scripts actually call.
* `scripts/axes/disk_capacity_cleanup/disk_capacity_diagnose.py` -- single entry point and report renderer.
* `scripts/axes/disk_capacity_cleanup/sts_token.py` -- identity check and account traceability label.
* `scripts/axes/disk_capacity_cleanup/_cli.py` -- shared transport layer: observability, retry, masking, timeout.
* `scripts/axes/disk_capacity_cleanup/_constants.py` -- thresholds, category tables and the root-cause
  taxonomy, embedded as constants rather than shipped as data files.
