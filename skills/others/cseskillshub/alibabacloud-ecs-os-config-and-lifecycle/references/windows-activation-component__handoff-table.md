# Out-of-scope handoff table (tier boundary)

Scope: load this file whenever the entry script routes to a `handoff-*`
branch, to `security`, to `billing`, or to `unknown`. It records what this
skill does **not** do, which capability owns the symptom instead, and what
evidence to carry across.

This skill covers exactly two axes on an Alibaba Cloud **Windows Server** ECS
instance: activation / licensing anomalies, and Windows component / feature /
installer failures. See
[activation-failure-tree.md](activation-failure-tree.md),
[rds-license-expiry.md](rds-license-expiry.md) and
[component-install-blockers.md](component-install-blockers.md) for those.
Everything else in the table below is handed off rather than answered.

## Handoff routes

| Symptom shape | Branch | Owner | Note |
| --- | --- | --- | --- |
| Remote Desktop times out, is refused, uses the wrong port, or fails network-level authentication | `handoff-rdp-path` | `alibabacloud-ecs-rdp-diagnosis` | This skill keeps only the **licensing**-refuses-session axis; the connection path belongs to the RDP tier |
| GPU / graphics driver not recognized, driver install fails, CUDA or display-driver problems | `handoff-gpu` | `alibabacloud-ecs-gpu-diagnosis` | Heterogeneous-instance tier. "GPU driver will not install" is an install-shaped sentence but is **not** this tier's install family |
| Linux package manager, control panel, nginx / apache / php, systemd or PackageKit problems | `handoff-linux` | matching Linux / control-panel skill | This skill is on the Windows guest axis only |
| Disk was expanded but the partition or volume does not show the full size | `handoff-disk-expand` | `alibabacloud-ecs-disk-expand-diagnosis` | Post-expansion partition and volume work |
| Slow IO, low IOPS or throughput, high latency, IO hang | `handoff-disk-io` | `alibabacloud-ecs-disk-io-diagnosis` | Disk performance tier |
| Instance will not start or boot, is stuck starting or stopping, blue screen, will not shut down | `handoff-instance-state` | `alibabacloud-ecs-instance-state-diagnosis` | This skill never starts, stops or restarts anything |
| Replace the operating system or image, new system disk, OS swap | `handoff-os-replace` | `alibabacloud-ecs-os-replace-risk-check` | Including its data-loss risk check |
| Time or time-zone synchronization problems **without** an activation failure | `handoff-timesync` | `alibabacloud-ecs-os-basic-config-check` | This tier takes the time axis only when activation fails alongside it |
| Data-center / machine-room / IDC address lookup | `handoff-idc-address` | `alibabacloud-ecs-idc-address-query` | Self-service entry: `https://smartservice.console.aliyun.com/service/self-service-center/search?questionId=27082&trackFrom=searchResult`. Exact physical addresses are confidential and must never be guessed |
| ICP filing, filing materials, filing certificate, access unit | `handoff-icp` | `alibabacloud-ecs-icp-filing-guide` | Reference: `https://help.aliyun.com/zh/icp-filing/basic-icp-service/user-guide/icp-filing-server-access-information-check` |
| Classified protection / graded protection, compliance materials, sales license certificate, security assessment report | `handoff-compliance` | official compliance-material request channel | Requested via the official form `https://page.aliyun.com/form/act294450682/index.htm`. The fixed reviewed-ticket answer for "access unit" is Alibaba Cloud's registered legal entity name - do not invent another wording |

## Cross-cutting handoffs (attached to an in-scope branch)

| Trigger | Owner | Note |
| --- | --- | --- |
| Intrusion markers alongside an install failure: system tools refuse to open, security software cannot be installed or run, unexpected pop-ups, browser hijack, mining behaviour | `security` -> `alibabacloud-mining-attack-diagnosis` | Stop diagnosing the installer. Interim human advice from reviewed tickets: isolate the instance by restricting security-group access, take a snapshot of the system disk in the console, then hand cleanup to the host-intrusion tier or a human specialist |
| Refund, unsubscribe, renewal or any other commercial intent | `billing` -> self-service refund plus the human billing channel | A commercial action this skill never executes. Self-service entry: `https://usercenter2.aliyun.com/refund/refund`. Present any refund-rule claim as pending confirmation by billing support |
| Cloud Assistant extension / plugin install or management | `extension` -> `alibabacloud-ecs-install-extension` | The online-dedup neighbour. Installing and managing Cloud Assistant extensions is a separate capability; this skill diagnoses the Windows guest itself |

## When the branch is `unknown`

The wording matched no known trigger of this tier. Do not stretch a branch to
fit. Ask the customer for the exact error sentence or a description of the
dialog, plus the instance id and region, then re-run the entry script. The
cloud facts already collected are reusable for the handoff package.

## How to hand off

Handing off is not "we cannot help". Carry an evidence package so the next
capability does not restart from zero, in this order:

1. Instance facts exactly as returned: id, region, zone, OS name and id,
   image id, instance type, state, network type, charge type.
2. The branch that was selected, and the phrase that selected it.
3. The customer's own wording and any pasted in-guest readings, verbatim.
4. Steps already tried, with their exact output.
5. The snapshot identifier, if a human took one.
6. The single pending question for the receiving specialist.

Never restate a handoff target's conclusion as this skill's own finding, and
never invent a target skill name that is not in the tables above.

## Boundary statement to relay

> This skill is read-only. It calls non-mutating cloud queries only, has no
> in-guest execution channel, and performs no remediation: no command
> dispatch into the instance, no snapshot or disk lifecycle action, no
> reboot, start, stop or release, no security-group or attribute change, and
> no billing action. Every state-changing step it recommends is guided manual
> work for the customer or a human engineer, with the console entry point and
> the backup-first instruction attached. When a symptom belongs to another
> capability, this skill says so and hands over the evidence package above.

## Related

- Permission model and the minimum RAM policy:
  [ram-policies.md](ram-policies.md)
- Snapshot-before-remediation console route:
  `https://help.aliyun.com/zh/ecs/user-guide/create-a-snapshot`
