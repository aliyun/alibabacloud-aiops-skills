---
name: alibabacloud-ecs-nic-ip-route-diagnosis
description: |
  Read-only diagnosis of ECS NIC/ENI, IP and route configuration errors:
  cloud-side baseline pulled with Describe/Get APIs and diffed against guest
  readings the customer pastes back, returning evidence plus manual-only fix
  steps; no changes, no guest command execution.
  Use when the customer says: network is unreachable on an ECS instance;
  no route to host; secondary private IP not working;
  traffic leaves the wrong NIC on a multi-ENI instance;
  wrong default route, gateway or netmask; static IP lost after reboot;
  ip route / ifconfig / netplan output looks wrong;
  EIP unreachable after an association change.
  Do NOT use for security-group rule blocks, instance state, or disk
  capacity/IO: those belong to alibabacloud-ecs-instance-state-diagnosis and
  alibabacloud-ecs-disk-expand-diagnosis.
---

# ECS NIC / IP / Route Configuration Diagnosis (Read-Only)

## 1. Scope: one symptom axis, nothing else

This skill answers exactly one question: **is the network card / IP / route
configuration of an Alibaba Cloud ECS instance wrong, and where is the
mistake -- on the cloud side or inside the guest OS?**

It works in two halves, and never blurs them:

| Half | What proves it | How this skill gets it |
|---|---|---|
| Cloud side | Attached NICs/ENIs, MACs, primary + secondary private IPs, VPC/vSwitch, security-group ids, public IPs, EIP allocation/status/bandwidth, instance status | Read-only OpenAPI queries executed by `scripts/axes/nic_ip_route_diagnosis/nic_ip_route_diagnosis.py` |
| Guest side | IPs actually configured on interfaces, route table, policy rules, persistent config files, MTU, gateway reachability | **Guided only**: the script emits a read-only self-check command list; the customer runs it inside the instance and pastes the outputs back for diffing |

There is no cloud API that can read a guest-internal route table or NIC
configuration. So the cloud baseline can only ever prove the cloud side.
Say which half is proven and mark the other half as pending -- never infer
guest state from cloud data.

## 2. ABSOLUTE PROHIBITION (hard rules, not suggestions)

- This skill is **read-only**. It must never call, generate, or hand to the
  user any mutating or execution API: `Modify*`, `Create*`, `Delete*`,
  `Release*`, `Reset*`, `Replace*`, `Attach*`, `Detach*`,
  `Associate*`, `Unassociate*`, `Allocate*`, `Revoke*`, `Reboot*`,
  `Start*`, `Stop*`, `RunCommand*`. No exception, including "just for the
  customer to copy-paste".
- Allowed API actions are exactly the whitelist below. Anything outside it is
  out of scope and must never be called, even if obviously readable:
  - `ecs:DescribeInstances`
  - `ecs:DescribeInstanceStatus`
  - `vpc:DescribeEipAddresses`
  - `sts:GetCallerIdentity` (identity / UID traceability label only)
- **Never execute anything inside the customer instance** -- no Cloud
  Assistant, no workbench, no SSH, no `RunCommand`, not even for read-only
  commands such as `ip route`. Guest readings are always collected by
  guidance, and the customer pastes them back.
- Never read, print, store, or accept an AccessKey ID / Secret / token.
  Credentials come only from the aliyun CLI default credential chain
  (`aliyun configure`); do not pass credential arguments.
- Never invent an API, a parameter, a response field, a document URL, or a
  finding. Quote only values the script actually returned.

## 3. Execution principle

Run the single entry script. Do **not** hand-assemble `aliyun` commands and do
not call the OpenAPI directly -- every API call must go through the script so
the User-Agent, timeouts, retries and masking apply:

```bash
python3 scripts/axes/nic_ip_route_diagnosis/nic_ip_route_diagnosis.py \
    --region-id <region-id> --instance-id <i-xxxxxxxx> [--json]
```

Variants:

```bash
# Customer expects public connectivity, or names an EIP to verify:
python3 scripts/axes/nic_ip_route_diagnosis/nic_ip_route_diagnosis.py \
    --region-id <region-id> --instance-id <i-xxxxxxxx> \
    --eip <eip-xxx | ipv4> --expect-public

# Instance id unknown: list what this credential can see in the region
python3 scripts/axes/nic_ip_route_diagnosis/nic_ip_route_diagnosis.py \
    --region-id <region-id> --list-instances

# No API at all: emit the generic read-only guest self-check list
python3 scripts/axes/nic_ip_route_diagnosis/nic_ip_route_diagnosis.py --guest-checks

# Verify whose account is being queried (read-only identity check)
python3 scripts/axes/nic_ip_route_diagnosis/sts_token.py
```

## 4. Inputs

| Argument | Required | Notes |
|---|---|---|
| `--region-id` | Yes (all cloud queries) | e.g. `cn-hangzhou`. Every verified action requires it. If missing, ask; meanwhile `--guest-checks` can already deliver guidance. |
| `--instance-id` | Strongly recommended | `i-...`. Without it, degrade to `--list-instances` and ask the customer to pick one. |
| `--eip` | Optional | EIP allocation id or public IPv4 the customer believes belongs to the instance. |
| `--expect-public` | Optional | Set when public connectivity is expected -- enables the "no public IP on the cloud side at all" check. |
| `--profile` | Optional | Named CLI credential profile for cross-account / role use. |
| `--timeout` | Optional | Per-call timeout in seconds (default 60). |
| `--json` | Optional | Machine-readable result; use it when you must quote exact values. |

State any value you filled in automatically (region, UID derived from STS)
explicitly in the final report.

## 5. Decision flow

1. **Inputs complete?** No `--region-id` => stop and ask; do not guess a region.
2. **Running-state gate** (`DescribeInstanceStatus`). Non-Running => this is not
   a NIC/IP/route case: hand off to `alibabacloud-ecs-instance-state-diagnosis`
   with the status evidence.
3. **Cloud baseline self-consistency** (`DescribeInstances`,
   `DescribeEipAddresses`):
   - Inconsistent => verdict `CLOUD_SIDE_MISCONFIGURED`: report the exact
     mismatched values and give manual console steps + risk notes.
   - Consistent => verdict `CLOUD_SIDE_CONSISTENT_NEED_GUEST_READINGS`: hand
     the customer the self-check list with the expected values filled in.
4. **Compare pasted guest readings** with `expected_guest_state` using the diff
   rules in `references/nic-ip-route-diagnosis__nic-routing-baseline.md` (cloud-has-it-guest-lacks-it,
   guest-has-it-cloud-lacks-it, wrong/duplicate default route, missing policy
   routing on multi-NIC, netmask-gateway mismatch, persistent-config drift).
   - Mismatch => manual NIC/route fix guidance (human executes it, never this
     skill).
   - All match => the configuration is not the cause: identify the adjacent
     symptom and hand off.
5. **Special-form bypass**: a special instance family (bare metal / SCC / HPC /
   GPU) or DPDK-VFIO NIC takeover flags lower confidence in guest-side
   baselines; cite the dedicated documents in `references/nic-ip-route-diagnosis__handoff-matrix.md`.

## 6. Output contract

Every script run ends with:

    STATUS: OK | DEGRADED | FAIL
    NEXT_ACTION: <the single next step>

plus, when the cloud side is proven but guest readings are still missing, the
marker `GUEST_READINGS: DEGRADED-NEED-GUEST-READINGS`. Report the script's
`Summary` truthfully, keep that marker visible, and never present a cloud-only
result as a full root cause. When a query fails, keep the run alive (the
script logs `[WARN]` lines), report the gap, and on authorization failures name
the missing action using the literals `NoPermission` / `ImplicitDeny` plus the
minimal policy snippet from `references/ram-policies.md`.

Manual-only remediation: for any change to routes, IP assignment, ENI
attachment or EIP association, output the console entry, the exact steps, and
the interruption risk -- then stop.

## 7. Authentication and RAM

First run: check the identity with `python3 scripts/axes/nic_ip_route_diagnosis/sts_token.py`
(`aliyun sts get-caller-identity`, plugin mode, lowercase-hyphenated). If no
credential is configured, tell the user to run `aliyun configure` -- never ask
for an AccessKey/Secret. The four whitelisted read-only actions and the exact
least-privilege policy are in `references/ram-policies.md`.

## Observability

Every run generates one 32-character hex session id (`uuid.uuid4().hex`,
exposed as `session_id`) and attaches it to **every** API call of that run as
the CLI argument `--user-agent`, formatted with this template:

    AlibabaCloud-Agent-Skills/{skill-name}/{session-id} skill-version/{skill-version}

where `{skill-name}` is `alibabacloud-ecs-nic-ip-route-diagnosis` and
`{session-id}` is the 32-character hex string above.

All calls of one diagnosis therefore share one session id (skill-level
aggregation), so they can be correlated later. The session id is echoed in the
report header so the customer can reference a specific run.

## 8. Knowledge modules

Read these before judging evidence -- they are the source of truth for this
skill's rules, not the model's memory:

- `references/nic-ip-route-diagnosis__nic-routing-baseline.md` -- cloud-vs-guest evidence model, the
  guest self-check list, the ordered diff rules, manual-fix boundary, special
  NIC forms.
- `references/nic-ip-route-diagnosis__eip-checklist.md` -- the three-point EIP check (exists /
  associated with this instance / status-bandwidth consistent) and how to read
  those fields honestly.
- `references/nic-ip-route-diagnosis__handoff-matrix.md` -- narrow-scope boundary, handoff targets, and
  sentence templates to use verbatim.
- `references/ram-policies.md` -- least-privilege read-only policy and denial
  handling.

## 10. Known limitations (state them, do not paper over them)

- Guest-side readings depend entirely on the customer executing and pasting
  them; this skill has no execution channel by design.
- The verified API surface for this scenario is four read-only actions.
  `DescribeNetworkInterfaces`, VPC route-table and NAT queries, and monitoring
  metrics are **not** used, so per-ENI attributes beyond what
  `DescribeInstances` returns cannot be asserted.
- Linux guest guidance is the supported baseline; Windows guests are handled
  by identification plus manual guidance only.
- Fix guidance is by definition not verified against a specific customer
  change window; confirm intent with the customer before recommending steps.
