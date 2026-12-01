---
name: alibabacloud-ecs-os-replace-risk-check
description: |
  Feasibility and risk pre-check for an Alibaba Cloud ECS operating-system replacement (change the OS or replace the system-disk image): strictly read-only, non-mutating queries only, plus evidence-tagged risk disclosures and manual console steps for the backup and the guest inventory; it never creates a snapshot, never runs anything inside the guest, and never performs the replacement, stop/start or refunds.
  Use when a customer wants to change, switch, replace or reinstall the ECS operating system to another image or OS (Windows/Linux) and hits Replace Operating System missing, cross OS-type not allowed in this region, target image not selectable, shared image not visible, instance must be stopped first, or the instance shows "cannot be operated" after replacing.
  Do NOT use for cross-region image copy or disaster recovery (alibabacloud-ecs-disaster-recovery-image), disk expansion, instance-state, disk-IO or connectivity diagnosis, or a bare "reinstall did not fix connectivity" symptom.
---

# alibabacloud-ecs-os-replace-risk-check

Pre-flight, customer-facing risk checking for **replacing the operating system
of an ECS instance** (change the OS / replace the system-disk image). It
decides three things from live cloud data plus evidence-tagged built-in
knowledge, then hands the actual replacement to the customer:

1. **Feasibility** -- is the swap allowed for this instance in this region, and
   is the target image actually selectable for its specification?
2. **Risk** -- what is irreversibly destroyed and what must be backed up first.
3. **Triage** -- if it is blocked or already done, where it is stuck, what to
   check next, and what to hand off.

## When to use it

Use this skill only when the customer has a **replacement intent**: they want
to change / switch / replace / reinstall the OS, replace the system disk, or
move to another image (Windows or Linux), or a replacement is blocked, or they
just replaced and something looks wrong.

Tie triggers to that intent. A bare "reinstalled the OS and it is *still* slow
/ unreachable / laggy" is **not** this skill (the root cause is elsewhere);
route it through the handoff table below.

## When NOT to use it (identify and hand off)

| Symptom | Destination |
|---|---|
| Copying / replicating an image across regions as such (disaster recovery) | `alibabacloud-ecs-disaster-recovery-image` |
| Disk expansion not taking effect / partition not extended | `alibabacloud-ecs-disk-expand-diagnosis` |
| Instance will not start, is stuck mid-state, or will not boot after rollback | `alibabacloud-ecs-instance-state-diagnosis` |
| Slow disk IO / instance hung on resources | `alibabacloud-ecs-disk-io-diagnosis` |
| Cannot connect after the change (security group, guest firewall, RDP/ssh service) | connectivity diagnosis or human channel |
| SMS / verification-code / phone re-binding; arrears, refunds, price appeals, EIP/IP change; intrusion cleanup; other products (cloud desktop, lightweight server) | the matching human channel -- out of ECS scope |

See `references/os-replace-risk-check__symptom-map.md` for the full symptom -> cause -> action table.

## Permission model and ABSOLUTE PROHIBITION

This skill is **strictly read-only**. There is no confirmation flag and no
level of operator insistence that unlocks a write.

- **Non-mutating queries (run automatically):** `DescribeInstances`,
  `DescribeImages`, `DescribeInstanceStatus`, `DescribeAvailableResource`,
  `DescribeDisks`, `DescribeSnapshots`, and STS `GetCallerIdentity`. Nothing
  else is called; see `references/ram-policies.md` for the minimal policy.
- **NEVER automated here, even if asked to:** `ReplaceSystemDisk` (the
  replacement itself -- it wipes the system disk and is irreversible), instance
  `Stop`/`Start`/`Reboot`, snapshot creation and deletion (the skill only
  *reads* the existing snapshots and reports how recent the newest one is), any
  command dispatched into the guest (the customer runs the read-only inventory
  in Workbench / the console terminal and pastes the output; see
  `references/os-replace-risk-check__guest-readonly-whitelist.md`), any delete / format / wipe, and
  every commercial or financially irreversible action (refunds, price appeals,
  unsubscription, EIP / public-IP conversion). For these, output **manual steps
  and risk disclosure only**.

**ABSOLUTE PROHIBITION:** the agent MUST NOT assemble or run any mutating
`aliyun` command directly, and MUST NOT perform or script the OS replacement.
The customer performs `ReplaceSystemDisk` themselves in the ECS console or the
OpenAPI portal; this skill only produces the checklist, the parameter values,
the manual steps, and the risk disclosures.

**Credential discipline:** never collect, store, echo or act on a customer
password, key pair, phone number or verification code. If one appears in the
conversation, tell the customer to rotate it. Use the `aliyun` CLI default
credential chain only.

## Inputs

- `--instance-id` (required): the target ECS instance id.
- `--region` (optional): if omitted, the pre-check sweeps known regions and
  stops at the first hit; if the instance is not found it asks for the exact
  region instead of guessing.
- Target hints: `--image-id` / `--image-name` / `--target-os windows|linux` /
  `--desktop`.
- `--blocked-with "..."` (optional): the console wording the customer reported,
  echoed into the report as a reported blocker.
- `--profile` (optional): aliyun CLI credential profile name.
- `--json` (optional): machine-readable output for the agent.

The script exposes read-only queries only: there is no confirmation flag and no
write mode.

## Execution principle (single entry point)

Run the checks **only** through the entry script; do not build `aliyun` command
lines yourself:

```
# Feasibility + risk pre-check (read-only queries only)
python3 scripts/axes/os_replace_risk_check/os_replace_risk_check.py --instance-id i-bp1xxxx \
    [--region cn-hangzhou] [--image-id m-xxxx | --target-os linux --image-name "..."]

# Optional: verify which account the configured CLI credential belongs to
python3 scripts/axes/os_replace_risk_check/sts_token.py
```

The snapshot check and the guest inventory are reported as **manual customer
steps**: the script reads the existing system-disk snapshots and prints the
read-only guest commands, it never creates a snapshot and never runs anything
in the guest.

## Workflow

1. **Intent & scope gate.** Confirm a replacement intent; if the ask really is
   another axis (disk expand / instance state / disk IO / connectivity / billing),
   say so and hand off.
2. **Gather facts** (`DescribeInstances`): real region, status, instance type,
   memory, current OS type, public IP, bound security groups.
3. **Feasibility:** compare current vs target OS type (cross-type policy note);
   look up the target image in the instance's region and spec
   (`DescribeImages`); apply the Windows graphical-desktop memory threshold; use
   `DescribeAvailableResource` as a supporting signal.
4. **Verdict:** blocked (with reason + alternative path + handoff) or
   proceed-with-checks.
5. **Risk checklist:** present every disclosure in `references/os-replace-risk-check__replace-constraints.md`
   with its source and confidence -- especially the irreversible system-disk
   wipe, snapshot-first, IP/ICP facts, application redeploy, and campaign-price
   risk.
6. **Snapshot-first:** read the existing system-disk snapshots
   (`DescribeDisks` + `DescribeSnapshots`) and report the newest one and its
   age; when none is recent, hand the customer the console snapshot steps --
   this skill never creates one.
7. **Optional inventory:** hand the customer the read-only guest commands and
   ask for the pasted output; nothing is dispatched into the guest.
8. **Manual replacement steps:** console path (correct region selector first) and
   the post-replacement first checks; then hand the replacement to the customer.
9. **Post-replacement / blocked triage:** authoritative status
   (`DescribeInstanceStatus`), then the first-check chain, then hand off by layer.

## Output contract

Report only real, sourced values. State any automatically filled parameter
(region, UID). Present low-confidence policy notes WITH their source and
confidence, and tell the customer to confirm them against the linked official
document before relying on them. Close every run with the script's
`STATUS: OK|DEGRADED|FAIL` and `NEXT_ACTION:` line and reflect them faithfully:

- `OK` -- the check completed with usable evidence.
- `DEGRADED` -- something could not be verified (e.g. a query failed, or the
  existing snapshot list could not be read); name the gap and give manual
  steps; never fabricate the missing value.
- `FAIL` -- the input or a required fact could not be obtained (e.g. instance
  not found); state what to correct.

## Authentication failures

On a denied query, name the missing RAM action and point to
`references/ram-policies.md`. Use only the literals `NoPermission` / `ImplicitDeny`
in customer-facing text. If the credential itself is unusable, tell the user to
run `aliyun configure`; never ask for or handle an access key.

## Observability

Every OpenAPI call is issued through `scripts/axes/os_replace_risk_check/_cli.py`, which generates one
32-character hex session id per run (`uuid.uuid4().hex`) and attaches it to
**every** call as an Alibaba Cloud CLI `--user-agent`, built from the template
declared as `USER_AGENT_TEMPLATE` in that module:

```
AlibabaCloud-Agent-Skills/{skill}/{session-id} skill-version/{skill-version}
```

For this skill it resolves to
`AlibabaCloud-Agent-Skills/alibabacloud-ecs-os-replace-risk-check/<32-hex-id>`,
so all calls of one risk check can be correlated server-side. Each call also
carries a per-invocation subprocess timeout and runs in argument-list form (no
shell), with transient errors retried with backoff and all error text passed
through credential masking.

## References

- `references/ram-policies.md` -- exact RAM actions (no wildcard) and auth-failure handling.
- `references/os-replace-risk-check__replace-constraints.md` -- every rule with its ticket / document source and confidence.
- `references/os-replace-risk-check__guest-readonly-whitelist.md` -- the read-only guest inventory commands the **customer** runs in Workbench / the console, and the refusals.
- `references/os-replace-risk-check__symptom-map.md` -- console wording -> cause -> action -> handoff.
