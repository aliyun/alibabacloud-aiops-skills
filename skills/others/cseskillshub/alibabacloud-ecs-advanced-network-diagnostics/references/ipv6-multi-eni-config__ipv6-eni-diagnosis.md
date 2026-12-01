# Layered IPv6 and multi-NIC diagnosis model

How to read the report that `scripts/axes/ipv6_multi_eni_config/ipv6_eni_diagnosis.py` produces, and which
human-executed procedure fits each finding. The model is ordered on purpose: an
instance that is not running, or an interface the guest never saw, makes every
address question downstream meaningless.

## Verdict vocabulary

| Verdict | Meaning |
| --- | --- |
| `OK` | The layer's evidence is present and consistent with a healthy configuration |
| `ABNORMAL` | The evidence contradicts expectation and explains the symptom |
| `LIMITED` | The layer was reached, but the reading needed is not obtainable from this skill's surface; a specific manual read settles it |
| `FAILED` | The read itself did not complete; the raw code is in the errors list |
| `N/A` | The precondition for asking this question is absent |

`LIMITED` is the most important of these and the easiest to misreport. It is not
"not configured", it is "this skill cannot see it". An empty IPv6 scan on the
cloud side, for example, never licenses the conclusion "IPv6 is not enabled".

## The seven layers

### L1 - Instance lifecycle and placement

Evidence: `ecs:DescribeInstances` (status, placement, instance type, network
type) cross-checked by `ecs:DescribeInstanceStatus`.

Read it first because a stopped, pending or transitional instance explains "IPv6
does not answer" before any address question is worth asking, and because the
region and instance identity are what every later query is scoped by.

### L2 - Cloud-side IPv6 address and interface evidence

Evidence: the `DescribeInstances` payload, scanned rather than assumed. The
script walks the returned object for IPv6-bearing keys and for described network
interfaces, and echoes whatever it finds verbatim, so it does not depend on a
fixed field layout.

When a customer-named address was supplied with `--expected-ipv6`, the layer also
reports a filtered read for that address.

Reading rules:
- A global-scoped address carried by the payload proves an allocation exists.
- Only link-scope or non-global strings present means no usable address is proven
  here - report `LIMITED`, confirm in the console.
- Nothing found means the same thing: unproven, not unallocated. The ENI-level and
  IPv6-address-level query actions are outside this revision's surface.

### L3 - Security group binding

Evidence: bound group ids from the instance payload. Rule-level readings are not
obtainable here, so the rule set is read in the console and pasted or judged there.

The recurring root cause at this layer: a rule set written only for IPv4. IPv6
traffic is matched against IPv6 source and destination ranges, so an IPv4 allow
rule does not cover it, and a link that is otherwise perfect still fails.

### L4 - Guest operating system readings

Evidence: the customer-pasted output of
`references/ipv6-multi-eni-config__guest-readonly-checks.md`, parsed deterministically.

This layer separates two different failures that look identical from outside:
"allocated in the console but absent inside the OS", and "visible in the console
but not seen by the OS at all". They have different fixes, and neither is
inferable from the cloud side.

### L5 - Public reachability path, and the IPv4 confusion check

Evidence: public address fields in the instance payload plus the region EIP
inventory from `vpc:DescribeEipAddresses`, matched against the instance.

An EIP and a pay-by-bandwidth public IPv4 address provide no IPv6 path at all.
Judging "IPv6 is broken" from a test that targets an IPv4 address, or from an EIP
that works, is a common and cheap misdiagnosis to rule out here. Public IPv6
egress is a separate resource from the address allocation, and whether it exists
is not readable from this skill - the console is.

### L6 - Instance type and zone inventory context

Evidence: `ecs:DescribeAvailableResource` with the instance type and zone taken
from L1.

Context only. This response carries sellable inventory; it does not carry
interface counts, private address counts or IPv6 support limits, so no quota
verdict may be claimed from it. The per-instance-type limits live in the
official specification documentation or the console purchase page.

### L7 - Cloud Assistant history

Evidence: `ecs:DescribeInvocations`, a history query.

It answers "did anyone already change or probe this, and did it work". Knowing a
past attempt failed prevents repeating it. This is a read of recorded history: the
skill neither sends nor re-runs a command.

## Decision tree

1. Missing region or instance id - ask for it; neither is derivable, and the
   script exits `FAIL` rather than guessing.
2. Out-of-scope wording detected - hand off (table in `SKILL.md`), do not
   diagnose.
3. L1 `ABNORMAL` (not running) - stop the address analysis; the lifecycle finding
   comes first.
4. L1 `FAILED` or empty - wrong region or wrong id, or the credential lacks
   `ecs:DescribeInstances`. Re-check both before reading anything else.
5. L2 shows no global address - the cloud side is unproven: give the console read
   and, if the allocation really is absent, the human procedure to enable IPv6 for
   the network and assign an address. Offer to continue to L4 anyway, since some
   customers test an IPv6 unique-local address within one VPC.
6. L2 carries a global address - move to L4. Without pasted evidence, the report
   is `DEGRADED` and the checklist is the next action.
7. L4 `disable_ipv6` equals `1` - the kernel stack is off; that alone explains
   everything invisible. This is the cheapest finding to miss and the fastest to
   confirm.
8. L4 has only link-scope addresses while L2 had a global one - the address did not
   arrive inside the OS: interface configuration or the address-management path.
9. L4 has a global address but no default route - on-prefix may work while any
   off-prefix or internet test fails; the symptom usually depends on the peer
   address the customer names.
10. L4 shows no IPv6 listener - stop blaming the network: the service itself is not
    reachable over IPv6.
11. L4 shows a drop or reject rule touching the tested traffic - a local filter is
    the blocker, or one of several blockers; compare it with the intended access
    pattern before concluding.
12. L3 groups found, rules unread - put the rule read on the customer's list; a
    missing IPv6 allow rule is indistinguishable from a guest-side fault otherwise.
13. L5 EIP present - name the confusion explicitly so the customer stops testing
    the wrong address family.
14. L4 interface count below the count L2 describes - the mismatch finding, with the
    guest-side configuration procedure.
15. Anything failed or unauthorized along the way - report `DEGRADED`, carry the raw
    code, and say which layer still needs a reading. Never fill a gap by assumption.

## Findings and the matching human procedure

The report prints these codes with their evidence, meaning, steps and risk. The
wording below is the same content in prose form, for the agent to explain rather
than re-derive.

| Code | Layer | What it means | Human procedure in one line |
| --- | --- | --- | --- |
| `instance-not-running` | L1 | Lifecycle state invalidates the connectivity test | Start it, or diagnose the state itself first |
| `no-cloud-ipv6-evidence` | L2 | Allocation unproven from this surface | Read the interface's IPv6 column in the console; enable and assign if truly absent |
| `eni-count-mismatch` | L4 | Attached but not visible or not configured in the OS | Confirm attachment in the console, then configure the interface in the guest |
| `guest-ipv6-disabled` | L4 | Kernel stack switched off | Re-enable in the guest and make it persist across boot |
| `guest-no-global-address` | L4 | Only link scope inside the OS | Check address autoconfiguration or DHCPv6 handling on that interface |
| `guest-no-ipv6-default-route` | L4 | No route out for off-prefix traffic | Have prefix and next hop delivered by the configured network mechanism, not a one-shot command |
| `no-ipv6-listener` | L4 | Service is not listening over IPv6 | Adjust the service listen configuration, then reload it |
| `local-filter-may-block-ipv6` | L4 | A local rule can drop the tested traffic | Compare the rule with the intended access pattern before touching it |
| `security-group-rules-unread` | L3 | Binding readable, rules not | List each group's rules and check whether any covers IPv6 ranges |
| `ipv6-egress-unread` | L5 | Internet IPv6 path unproven | Check the VPC IPv6 gateway resource and whether public IPv6 bandwidth exists |
| `eip-confusion` | L5 | An IPv4 public path is being mistaken for IPv6 | Keep the two paths apart when testing |
| `spec-context-only` | L6 | Inventory context, not a limit | Read the per-type limits in the specification documentation |
| `invocations-history-note` | L7 | Earlier attempts recorded | Review them before repeating a step |
| `guest-evidence-missing` | L4 | No OS half yet | Run the read-only checklist and paste the output back |

Two rules apply to every row: the change itself is executed by a human, and the
risk statement printed with it is part of the answer, not a footnote. Touching
network configuration on a running instance can cut the very session the customer
is working from, and a security group rule that is too broad widens exposure for
everything else on the instance.

## Evidence gaps

This revision's verified read-only surface is the six actions in
`references/ram-policies.md`. The gaps below are known, deliberate, and each one
has a manual substitute. They are the honest content of a `LIMITED` verdict.

| Question a full diagnosis would ask | Why it is open here | Manual substitute |
| --- | --- | --- |
| Addresses and type on a specific interface | ENI-level query not in this surface | Interface detail page in the console |
| Whether IPv6 is enabled for the network, and its prefix | IPv6 address and gateway queries not in this surface | Console network page for the VPC and the switch |
| Whether an IPv6 gateway exists and carries public bandwidth | Not in this surface; also a selling-side fact | IPv6 gateway console page for the VPC |
| Which IPv6 ingress and egress rules allow the traffic | Rule-level query not in this surface | Each bound group's rule list in the console |
| Interface count, address count and IPv6 support per instance type | Inventory read does not carry limits | Official specification table for the type |
| Effective addresses, routes, listeners and filters in the OS | No cloud API can see them | `references/ipv6-multi-eni-config__guest-readonly-checks.md` |

Closing any of the first five rows requires a verified API surface: action name,
its read or write attribute, its permission point and its required parameters,
established before it is declared. Until then the report states the gap and names
the console read instead.
