# EIP Binding / Status / Bandwidth Checklist

This module is the judgment baseline for the "EIP bound wrong / status
abnormal / bandwidth not as expected" failure form of this tier. All checks
are performed by the entry script through the read-only
`vpc:DescribeEipAddresses` (2016-04-28) and `ecs:DescribeInstances`
(2014-05-26) queries; nothing here requires (or permits) a write action.

## 1. The three-point check (automated by the script)

| # | Question | Evidence source | Abnormal outcome |
|---|---|---|---|
| 1 | Does the EIP exist and stay visible in THIS account + region? | `DescribeEipAddresses` by `AllocationId` / `EipAddress` | `EIP_ALLOCATION_NOT_VISIBLE` / `REQUESTED_EIP_NOT_FOUND` -- released, wrong region, or another account's EIP. An empty result is a valid finding; never react to it with a write. |
| 2 | Is it bound to THIS instance (not another object)? | `DescribeEipAddresses` field `InstanceId` vs the diagnosed instance id; cross-checked against the `EipAddress` block returned by `DescribeInstances` | `EIP_BOUND_TO_OTHER_INSTANCE` -- the classic "EIP bound to the wrong object" configuration error. The EIP can also be bound to a NAT gateway / SLB instance type: report `InstanceType` verbatim when present. |
| 3 | Are status and bandwidth consistent with the customer's expectation? | `DescribeEipAddresses` fields `Status`, `Bandwidth`, `InternetChargeType`, `ChargeType` | `EIP_STATUS_NOT_IN_USE` -- while attached to an instance the status must be `InUse`; `Available` means allocated-but-unbound (invisible to the instance). Bandwidth/charge-type values are reported verbatim as facts, never recomputed. |

The script also runs the reverse direction: when `DescribeInstances` shows
NO EIP and NO fixed public IP while the customer expects public
connectivity (`--expect-public`), it reports
`NO_PUBLIC_IP_ON_CLOUD_SIDE` -- no in-guest IP/route setting can provide
public access in that state.

## 2. Reading the fields honestly (anti-hallucination)

- Report only fields actually present in the response; render everything
  else as `N/A`. Field availability can vary; never assume a value.
- `Bandwidth` is the configured peak bandwidth in Mbps as returned by the
  API. If the customer disputes the effective bandwidth, state the
  configured value verbatim and note that billing/plan questions are
  commercial handoffs (see `handoff-matrix.md`).
- The current credential's account scope applies: an EIP created in
  another account is simply invisible. Say so explicitly instead of
  concluding "the EIP does not exist".

## 3. Manual-only remediation guidance (human actions, console entries)

This skill NEVER associates, unassociates, resizes or releases anything.
When a check fails, output the matching manual path plus its risk note:

| Failure | Manual path (customer/support performs it) | Risk note to state |
|---|---|---|
| EIP unbound (`Available`) but should be on the instance | VPC console -> Elastic IP Addresses -> select the EIP -> Bind, choosing the ECS instance type and the target instance | Public traffic is interrupted until the bind completes; DNS pointing at the EIP starts working only after binding |
| EIP bound to the wrong instance | VPC console -> Elastic IP Addresses -> Unbind, then Bind to the correct instance | Unbind drops all in-flight public connections on that EIP; do it in a change window |
| Bandwidth / charge type not as expected | VPC console -> Elastic IP Addresses -> Modify configuration (plan change) | Plan/bandwidth changes are commercial operations; billing questions hand off per `handoff-matrix.md` |
| EIP not visible at all | Confirm region selector and account (UID) with the customer; check whether the EIP was released | Released EIPs cannot be recovered by this skill; the IP address itself may not be re-obtainable |

## 4. Verified documents and documented gaps

- Instance/network binding basics (where the EIP appears on the instance
  side): <https://help.aliyun.com/zh/ecs/user-guide/overview-52.md>
- Initial public-IP vs EIP choices made at purchase time:
  <https://help.aliyun.com/zh/ecs/user-guide/a-picture-is-to-teach-you-how-to-buy-cloud-server-ecs.md>

Documented gap: the verified help-center search for this tier did NOT
return EIP bind/unbind operation docs. Do NOT fabricate a URL; use the
console entries above. If a specific document is needed, run a fresh
help-center search first and cite only what it returns.
