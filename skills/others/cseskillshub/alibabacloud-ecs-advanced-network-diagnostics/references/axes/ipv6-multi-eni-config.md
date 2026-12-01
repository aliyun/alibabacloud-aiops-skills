---
name: alibabacloud-ecs-ipv6-multi-eni-config
description: |
  Read-only diagnosis of IPv6 and elastic network interface (multi-NIC) configuration on an Alibaba Cloud ECS instance: query APIs plus customer-pasted in-guest readings produce an evidence-tagged report and human-executed console steps; it never changes a resource. Use when IPv6 or NIC configuration is the question. Triggers: ipv6 not working, cannot ping6 the instance, no route to host, destination host unreachable, second network card not recognized, eni attached but no ip inside the os, NoPermission on a read-only query. Do NOT use for disk capacity or inode usage, expansion not taking effect (alibabacloud-ecs-disk-expand-diagnosis), instance will not start (alibabacloud-ecs-instance-state-diagnosis), slow disk IO (alibabacloud-ecs-disk-io-diagnosis), VPC route table or vSwitch reachability, EIP and bandwidth billing, DNS resolution, or to apply a configuration change.
---

# ECS IPv6 and Multi-NIC Configuration Diagnosis

Diagnose why an IPv6 address or an extra network interface does not behave as
expected on an Alibaba Cloud ECS instance. The skill collects cloud-side
evidence with read-only queries, compares it with the in-guest readings the
customer pastes back, and reports which layer of the chain is not ready.
Every remediation step is a procedure a human performs in the console.

## What this skill is, and is not

| Aspect | This skill |
| --- | --- |
| Cloud API access | Query actions only (`Describe` / `Get`), see `references/ram-policies.md` |
| Guest access | No login, no command execution; the customer runs read-only checks and pastes the output |
| Remediation | Guidance only: console steps plus a risk statement |
| Output | Evidence-tagged layered report, ending in `STATUS:` and `NEXT_ACTION:` |
| Verdict basis | Returned field values and parsed pasted text; never an assumption |

## Execution principle (hard contract for the agent)

1. **Run the bundled entry script; never compose API calls by hand.** The agent
   MUST invoke `scripts/axes/ipv6_multi_eni_config/ipv6_eni_diagnosis.py` and MUST NOT build its own
   `aliyun ecs ...` / `aliyun vpc ...` command line, and MUST NOT read raw
   credentials. The single supported identity check is
   `python3 scripts/axes/ipv6_multi_eni_config/sts_token.py`, which runs
   `aliyun sts get-caller-identity` (CLI plugin mode, lowercase-hyphenated).
2. **Closed whitelist.** Only the actions listed in `references/ram-policies.md`
   may be reached, and the script already limits itself to them. Any action
   outside that list is prohibited, including naming one to the customer as
   something to "just run".
3. **ABSOLUTE PROHIBITION on change.** This skill performs no resource change of
   any kind. It never emits an OpenAPI call, a CLI command, a console URL or a
   guest command whose effect is to alter configuration - addresses, security
   group rules, interfaces, gateways, bandwidth, kernel settings, services or
   firewalls. When a change is needed, the answer is a written procedure for a
   human to execute, always accompanied by the risk statement from the report.
   This also means: do not hand the customer a change command to run manually.
4. **Never ask for credential material.** Authentication is resolved by the
   `aliyun` CLI default credential chain. If it fails, tell the customer to run
   `aliyun configure`; do not request, accept, echo or store an AccessKey pair
   or a security token.
5. **Evidence over inference.** Where the verified read-only surface cannot see
   something (ENI-level and IPv6-address-level readings, security group rules,
   IPv6 gateway and bandwidth, per-instance-type limits), say that the point is
   unproven and name the console read that settles it. Never present a missing
   reading as a negative finding.

## Required inputs

| Input | Required | Notes |
| --- | --- | --- |
| Region id | Yes | Cannot be derived from an instance id or from a credential; ask for it |
| Instance id (`i-...`) | Yes | One instance per run; the script scopes every query to it |
| Address under test | No | An IPv6 address or prefix; adds a filtered cross-check read |
| Peer IPv6 address | No | The far end of the failing test, recorded verbatim |
| Customer wording of the symptom | No | Scanned only to detect out-of-scope requests for hand-off |
| Guest evidence file | No | Path to the pasted read-only output; only read and parsed |

Do not fill in a region or an instance id on your own. If either is missing,
stop and ask; the entry script exits with `STATUS: FAIL` in that case by design.

## Workflow

1. Confirm the symptom belongs here. If the wording matches a boundary below,
   hand off instead of diagnosing.
2. Collect region id plus instance id, then run:
   `python3 scripts/axes/ipv6_multi_eni_config/ipv6_eni_diagnosis.py --region-id <region> --instance-id <id>`
   Add `--expected-ipv6`, `--peer-ipv6`, `--symptom` and, when available,
   `--guest-evidence-file <path>`.
3. Read the layered verdicts in order L1 to L7. A later layer is only
   meaningful once the earlier one is settled, and the report keeps that order.
4. If the guest layer is `LIMITED` (no evidence supplied), give the customer the
   read-only checklist in `references/ipv6-multi-eni-config__guest-readonly-checks.md`, ask them to run
   it themselves and paste the output, then re-run with
   `--guest-evidence-file`. Do not run those commands for them.
5. Interpret with `references/ipv6-multi-eni-config__ipv6-eni-diagnosis.md`, which defines each verdict
   and the matching human-executed procedure.
6. Answer using the report: what was checked, what was found at which layer,
   the next single action, and what remains unproven. Reproduce the script's
   `Summary`, `STATUS` and `NEXT_ACTION` faithfully.

Boundary hand-off (identify, then route; never diagnose here):

| Customer signal | Route to |
| --- | --- |
| Disk space, inode usage, no space left | Disk capacity and inode governance skill |
| Expansion did not take effect, partition not visible | `alibabacloud-ecs-disk-expand-diagnosis` |
| Instance will not start, stuck between states | `alibabacloud-ecs-instance-state-diagnosis` |
| Disk IO slow, throughput below specification | `alibabacloud-ecs-disk-io-diagnosis` |
| Pure VPC route table or vSwitch reachability, single interface, no IPv6 | VPC connectivity skill |
| EIP lifecycle, bandwidth billing, invoices | Public network and billing skill |
| Domain name resolution | DNS skill |
| "Please apply the change for me" | Decline: human execution in the console |

## Scope discipline (why the guest half is customer-executed)

No read-only cloud API can report what is actually configured inside the
operating system: the effective IPv6 addresses, the kernel IPv6 switch, the
routing tables and the packet filter are guest-side facts only. This skill
therefore prints a read-only command checklist for the customer to run in a
session they open themselves, and parses whatever is pasted back. The
`ecs:DescribeInvocations` read is a history query about commands someone else
already ran; it is evidence, not an execution channel.

## Permissions

The minimal policy, action by action, is in `references/ram-policies.md`. All
declared actions are query actions; there is no write permission in this skill.
When a read is denied, the report names the exact missing action so the
customer can grant only that one.

## Failure handling and output contract

* A denied or failed read degrades that layer only: the run logs
  `[WARN|DEGRADE]`, carries the raw code verbatim, and continues with the rest.
* Authentication denials are reported with the literals `NoPermission` and
  `ImplicitDeny`, plus the missing action and the minimal policy pointer.
* Transient failures (throttling, 5xx, timeout) are retried by the shared CLI
  layer with linear backoff; anything else is surfaced, not swallowed.
* If the instance query itself fails or returns nothing, the run is fatal and
  reports `STATUS: FAIL` with the region and instance id to re-check.
* Every run ends with the machine-consumable contract:

```
STATUS: OK | DEGRADED | FAIL
NEXT_ACTION: <the single next step>
```

`DEGRADED` is the honest result whenever a layer lacks evidence - typically the
guest layer before the checklist output is pasted back. Report it as such; do
not upgrade it to `OK`.

## Observability

Each script run generates one 32-character hexadecimal session id
(`uuid.uuid4().hex`) and attaches it to **every** API call of that run through
the CLI flag `--user-agent`, using the template:

```
AlibabaCloud-Agent-Skills/{skill-name}/{session-id} skill-version/{skill-version}
```

Here `{skill-name}` is `alibabacloud-ecs-ipv6-multi-eni-config` and
`{session-id}` is the per-run 32-character hex id described above.

Implementation: `session_id()` and `user_agent()` in `scripts/axes/ipv6_multi_eni_config/_cli.py`; the
flag is appended once in the single invocation path, so no call can bypass it.
The session id is echoed in the report header, which makes one diagnosis run
traceable end to end across the evidence chain. No credential material is ever
part of that label, and all CLI error text is masked before it reaches a log
line or a report field.

## Scripts

| Path | Role |
| --- | --- |
| `scripts/axes/ipv6_multi_eni_config/ipv6_eni_diagnosis.py` | Single entry point; layered evidence chain, report, contract |
| `scripts/axes/ipv6_multi_eni_config/_cli.py` | Shared CLI layer: per-call timeout, retry, credential masking, User-Agent, pagination |
| `scripts/axes/ipv6_multi_eni_config/_constants.py` | Embedded tables (layers, guest checklist, manual guidance, hand-off boundaries, error classes); no data files live in `scripts/` |
| `scripts/axes/ipv6_multi_eni_config/sts_token.py` | Caller identity check and account UID label |
| `scripts/requirements.txt` | Standard library only, so no third-party pins |

Self-check without credentials or network access:

```
python3 scripts/axes/ipv6_multi_eni_config/ipv6_eni_diagnosis.py --self-test
```

## References

* `references/ram-policies.md` - minimal read-only policy, action by action
* `references/ipv6-multi-eni-config__ipv6-eni-diagnosis.md` - the layered model, verdict meanings, decision tree, manual procedures, evidence gaps
* `references/ipv6-multi-eni-config__guest-readonly-checks.md` - the customer-executed read-only checklist with expected output
* `references/ipv6-multi-eni-config__help-docs.md` - official documentation index for this topic
