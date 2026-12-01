# Handoff Matrix: Strict Narrow Scope

This skill handles ONE symptom axis only: "network card / IP / route
configuration error" on an ECS instance. Every adjacent symptom below must
be IDENTIFIED and HANDED OFF -- never diagnosed here. Use the handoff
sentence templates verbatim so the boundary stays explicit in the final
report.

## 1. Sibling ECS skills (batch-confirmed neighbors)

| Adjacent symptom | Hand off to | Trigger signals |
|---|---|---|
| Instance will not start, is stuck between states, or is unresponsive as a whole | `alibabacloud-ecs-instance-state-diagnosis` | `DescribeInstanceStatus` shows a non-Running state; customer says the machine is down rather than the network being wrong |
| Disk full / inode exhausted / expansion not effective | `alibabacloud-ecs-disk-expand-diagnosis` | Complaints about space, inodes, filesystem growth -- not about IPs or routes |
| Slow disk IO / performance below instance spec | `alibabacloud-ecs-disk-io-diagnosis` | Latency/throughput complaints with healthy network configuration |

Note: whether a dedicated security-group skill exists in the batch is not
confirmed; until it is, security-group suspicions hand off to the verified
document in section 2, not to a skill name.

## 2. Document-based handoffs (verified URLs only)

| Adjacent symptom | Verified document | Why it is out of scope |
|---|---|---|
| Traffic blocked by security-group rules while the cloud-side NIC/IP/route configuration is self-consistent | Security-group getting-started guide: <https://help.aliyun.com/zh/ecs/user-guide/5-minute-guide-to-security-groups-secure-and-precise-network-access-control.md> | A rule-based block is not a NIC/IP/route configuration error; this skill only proves the configuration baseline and lists the instance's security-group ids as evidence |
| Configuration correct but large packets dropped / small ping succeeds / bulk transfer stalls | PMTUD document: <https://help.aliyun.com/zh/ecs/user-guide/pmtu-discovery.md> | Path-MTU behavior, not address/route configuration |
| NIC invisible to normal guest commands (user-space driver takeover, DPDK/VFIO) | VFIO driver document: <https://help.aliyun.com/zh/ecs/user-guide/replace-uio-drivers-with-vfio-drivers.md> | The standard guest baseline cannot see such NICs; lower confidence and cite the document |
| Special instance families (SCC / bare metal / HPC / GPU-class) | sccgn family: <https://help.aliyun.com/zh/ecs/user-guide/sccgn-instance-family.md> ; enhanced families: <https://help.aliyun.com/zh/ecs/user-guide/enhanced-instance-families.md> ; instance-family overview: <https://help.aliyun.com/zh/ecs/user-guide/overview-of-instance-families.md> ; HPC-optimized families: <https://help.aliyun.com/zh/ecs/user-guide/overview-of-hpc-optimized-instance-families.md> | Networking deviates from the standard ENI model; the script flags these families automatically |
| Cloud Assistant command execution itself fails (when the customer mentions it) | Cloud Assistant results/troubleshooting: <https://help.aliyun.com/zh/ecs/user-guide/check-execution-results-and-troubleshoot-common-issues.md> ; Windows remote-vs-local differences: <https://help.aliyun.com/zh/ecs/user-guide/differences-between-running-commands-remotely-and-locally-on-windows-instances.md> | This skill has no guest execution channel at all; execution problems belong to the Cloud Assistant domain |
| Network settings keep changing after boot (initialization script rewrites them) | Instance initialization customization: <https://help.aliyun.com/zh/ecs/user-guide/customize-the-initialization-configuration-for-an-instance.md> | Root cause is the boot script, not the NIC/IP/route configuration itself |
| Fault reproduction / drill requests | Fault-drill plugin document: <https://help.aliyun.com/zh/ecs/user-guide/use-the-cloud-assistant-plug-in-ecsgo-scarlet-to-perform-ecs-fault-drills.md> | Active fault injection is never performed by this read-only skill |
| General "what is ECS / how do instances and networks bind" background questions | ECS overview: <https://help.aliyun.com/zh/ecs/user-guide/what-is-ecs.md> ; instance overview: <https://help.aliyun.com/zh/ecs/user-guide/overview-52.md> ; purchase-flow illustration: <https://help.aliyun.com/zh/ecs/user-guide/a-picture-is-to-teach-you-how-to-buy-cloud-server-ecs.md> ; feature overview: <https://help.aliyun.com/zh/ecs/user-guide/product-function-custom-node-ecs-normal.md> | Knowledge questions, not a configuration-error diagnosis |
| EIP billing / plan / commercial disputes | Commercial channel (Billing Management console or human support) | Commercial processes are outside every read-only diagnosis skill |

## 3. Handoff sentence templates (use verbatim, fill the brackets)

- Non-Running instance: "The instance [i-xxx] is in state [status], so a
  NIC/IP/route configuration diagnosis cannot run. This is an instance
  state problem: please continue with
  alibabacloud-ecs-instance-state-diagnosis. Evidence: DescribeInstanceStatus
  returned [status] at [time]."
- Security-group suspicion: "The cloud-side NIC/IP/route configuration of
  [i-xxx] is self-consistent (evidence attached). The reported blocking
  matches security-group behavior instead; please follow the security-group
  getting-started guide linked below and review the rules of security
  groups [sg-ids]."
- Disk symptom: "The reported symptom (disk space / inode / IO) is outside
  this skill's scope (NIC/IP/route configuration only). Please continue
  with [alibabacloud-ecs-disk-expand-diagnosis |
  alibabacloud-ecs-disk-io-diagnosis]."
- PMTUD symptom: "IPs, routes and bindings are consistent on both sides,
  but only large packets fail. This matches path-MTU discovery behavior;
  please follow the PMTUD document linked below."
- DPDK/VFIO or special family: "The instance belongs to a special
  networking form ([family / DPDK takeover]). Standard guest baselines do
  not apply; confidence is lowered and the dedicated documents linked
  below should be used."

## 4. Boundary discipline

1. Identify, evidence, hand off -- in that order. Never start diagnosing an
   adjacent symptom "a little bit"; that produces misattribution.
2. A handoff must always carry the evidence already collected (statuses,
   ids, timestamps) so the receiving side does not re-ask.
3. There is no automatic relay between skills: output the handoff sentence
   and stop. Never fabricate the existence of a skill or document that is
   not listed above.
4. Any request to CHANGE a route, an IP assignment or an EIP binding stays
   a manual operation: output steps + console entry + risk notes, and
   declare this skill read-only.
