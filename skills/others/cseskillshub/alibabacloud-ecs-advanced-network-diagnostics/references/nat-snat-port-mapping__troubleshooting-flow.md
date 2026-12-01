# Troubleshooting flow -- NAT / SNAT / DNAT port mapping

The decision tree the entry script implements, and the manual steps around it.
Three scenarios share one chain; the difference is which links matter.

```
customer wording
   |
   +-- mentions disk capacity / inode, expansion, boot state, slow IO,
   |   security group edits, commercial requests  ..........  S4 handoff
   |
   +-- instance has no egress ..............................  S1 egress (SNAT)
   +-- inbound port on a public address does not answer ....  S2 ingress (DNAT)
   +-- "which option should I use", EIP question ...........  S3 consult
```

Direction is classified from the customer's own words (`--symptom`), and
`--direction egress|ingress|consult` overrides it. A sentence can legitimately
contain both S1 and S2 wording; then run both, egress first, because a missing
SNAT path also breaks the return traffic of an inbound session.

## What each verdict means

| Verdict | Source | How to read it |
|---|---|---|
| `PASS` | live read-only API response | this link is fine, do not touch it |
| `ATTENTION` | live read-only API response | this link contradicts the expected configuration -- the usual break point |
| `INFO` | live read-only API response | a fact that changes the interpretation of later links |
| `MANUAL` | no verified read API in this build | open the named console page; never assume the answer |
| `GUEST` | only in-instance output can settle it | ask the customer to run the read-only command and paste the output |
| `SKIPPED` | an earlier link made it moot, or the query failed | fix the earlier link first |

Order is not decoration: a stopped instance, an unattached EIP or an instance
that already owns a public path each make several later links irrelevant, and
reading the chain out of order is how a correct configuration gets "fixed"
into a broken one.

## S1 -- egress: the instance cannot reach the internet

| # | Link | Verdict source | What settles it |
|---|---|---|---|
| 1 | Region and instance resolved | `--region`, `--instance-id` | if nothing matched, stop and re-collect the input |
| 2 | Instance is `Running` | `ecs:DescribeInstances`, cross-checked with `ecs:DescribeInstanceStatus` | anything else is an instance-state question, not a NAT one |
| 3 | Does the instance already have its own public path | `PublicIpAddress`, `EipAddress`, `InternetMaxBandwidthOut` from `ecs:DescribeInstances` | if yes, SNAT does not apply to it -- see misconception 1 |
| 4 | Which VSwitch / private IP needs the coverage | `VpcAttributes` from `ecs:DescribeInstances` | this is the value the SNAT entry has to cover |
| 5 | An EIP exists in the region | `vpc:DescribeEipAddresses` | zero EIPs means no SNAT entry can carry traffic |
| 6 | An EIP sits on the NAT gateway | `AssociatedInstanceType` in the NAT forms, with `AssociatedInstanceId` | an EIP attached to the ECS instance is a different design |
| 7 | That EIP is usable and its cap | `Status` (`InUse`), `Bandwidth` | `InUse` required; a tiny cap explains "works but crawling" |
| 8 | NAT gateway exists and is available | `MANUAL` -- VPC console, NAT Gateway | not readable in this build |
| 9 | A SNAT entry covers the VSwitch / private IP / whole VPC | `MANUAL` -- NAT gateway detail, SNAT Management | the single most common break point |
| 10 | Route `0.0.0.0/0` points at the NAT gateway and the VSwitch uses that route table | `MANUAL` -- VPC console, Route Tables | |
| 11 | Security group allows the needed outbound traffic | `MANUAL` -- ECS console, Security Groups, Outbound Rules | the ids are listed by link 4 |
| 12 | Guest default route, address and firewall | `GUEST` -- `ip route show`, `ip addr show`, `iptables -L -n -v`, `nft list ruleset` | see [guest-commands.md](guest-commands.md) |
| 13 | Bandwidth / connection exhaustion over time | `MANUAL` -- CloudMonitor console | no verified monitoring read in this build |

Typical conclusions to report for S1:

- **Coverage gap (top cause).** SNAT entries apply to a scope -- one VSwitch,
  one instance private IP, or the whole VPC. A VSwitch added after the entries
  were made has no egress at all. Report the exact VSwitch from link 4 and ask
  for an entry covering it.
- **Competing scopes.** An instance-scoped entry and a VSwitch-scoped entry
  covering the same instance make the effective egress address hard to predict.
  Recommend keeping exactly one scope.
- **Route missing.** Entries present, `0.0.0.0/0` not pointing at the NAT
  gateway (or the VSwitch bound to a different route table): traffic never
  reaches the gateway.
- **EIP on the wrong object.** An EIP attached directly to the ECS instance is
  a public path of its own, not SNAT material; it will not appear as the
  egress address of a SNAT entry.
- **Self-managed NAT.** When a customer runs masquerade on their own ECS
  instance instead of a managed NAT gateway, links 8 to 10 move inside the
  guest: `sysctl net.ipv4.ip_forward`, `iptables -t nat -L POSTROUTING -n`,
  `ip route show`, all read-only and run by the customer, plus the VPC route
  pointing at that instance.

## S2 -- ingress: the mapped port does not answer

| # | Link | Verdict source | What settles it |
|---|---|---|---|
| 1 | Target instance resolved | `--instance-id` (the mapping always ends on one instance) | |
| 2 | Instance is `Running` | `ecs:DescribeInstances` | |
| 3 | The private IP the entry must target | `VpcAttributes.PrivateIpAddress` | compare with the internal address in the entry |
| 4 | Security groups of the instance | `SecurityGroupIds` | listed so the console check is unambiguous |
| 5 | Instance already public? | `PublicIpAddress` / `EipAddress` | then a mapping is not needed for it |
| 6 | An EIP sits on the NAT gateway, `InUse` | `vpc:DescribeEipAddresses` | without it, the mapped port has nothing to answer on |
| 7 | A forwarding entry maps `<EIP>:<external port>` to `<private IP>:<internal port>` with the right protocol | `MANUAL` -- NAT gateway detail, Forwarding Management | protocol mismatch (TCP entry, UDP service) is invisible from outside |
| 8 | Security group INBOUND allows the **internal** port | `MANUAL` -- ECS console, Security Groups, Inbound Rules | the classic miss, misconception 2 |
| 9 | Something listens on the internal port | `GUEST` -- `ss -tlnp` / `netstat -tlnp` / `Get-NetTCPConnection -State Listen` | also catches a service bound to `127.0.0.1` only |
| 10 | Guest firewall allows it | `GUEST` -- `iptables -L -n -v` / `nft list ruleset` / `Get-NetFirewallProfile` | |
| 11 | Test really comes from outside | guidance | testing the EIP from inside the VPC may not traverse the gateway and looks like a failure |
| 12 | Inbound bandwidth cap | `Bandwidth` from `vpc:DescribeEipAddresses`, curve in CloudMonitor | |

Report the first failing link, not all of them: the chain is serial, and once
link 7 or 8 is wrong nothing downstream can be observed anyway.

## S3 -- consult: which public path should this be

Read the current shape first (the script prints it), then compare:

| Option | Address | Fits | Notes |
|---|---|---|---|
| Fixed public IP | tied to the instance, not movable | one instance, simple | converting it to an EIP is a manual operation |
| EIP on the instance | dedicated, movable | an instance that must keep one stable address | inbound works without any port mapping |
| NAT gateway SNAT | the shared EIP of the entry | many instances needing egress only | peers see the SNAT address, so allow-lists must use it |
| NAT gateway DNAT | the EIP plus a mapped port | egress and inbound together, without exposing each instance | inbound still needs the security group and the guest |

Best practice reference:
`https://help.aliyun.com/zh/ecs/user-guide/best-practices-for-configuring-public-bandwidth.md`.
Bandwidth and speed-limit semantics:
`https://help.aliyun.com/zh/ecs/user-guide/network-bandwidth.md`.

## Customer misconceptions this tier keeps hitting

1. **"SNAT is configured, so the instance is online."** SNAT is scoped. A new
   VSwitch, a rebuilt instance with a new private IP, or a second route table
   each silently removes the coverage.
2. **"A port mapping opened the port."** A forwarding entry only translates the
   address and port. The security group is a separate layer and must allow the
   internal port, and so must the guest firewall.
3. **"SNAT will change this instance's egress address."** Not when the instance
   already has a fixed public IP or its own EIP; that path wins.
4. **"The peer should allow-list my instance address."** Through SNAT the peer
   sees the entry's EIP, so allow-lists must name that address.
5. **"Test it from the server itself."** Internal clients hitting the EIP may
   not traverse the NAT path at all; inbound has to be tested from outside the
   VPC.

## Guided fixes (human-executed)

The script prints these as the checklist; they are guidance, never applied by
the skill:

- add or widen a SNAT entry so it covers the VSwitch reported at link 4 (S1),
  then re-test egress from the instance;
- add the `0.0.0.0/0` route to the NAT gateway, or bind the VSwitch to the
  route table that already has it (S1);
- attach a usable EIP to the NAT gateway (S1 and S2 -- guide:
  `https://help.aliyun.com/zh/ecs/user-guide/associate-or-disassociate-an-eip.md`);
- add the missing forwarding entry, or correct its external port, internal
  address, internal port or protocol (S2);
- add the security group INBOUND rule for the internal port (S2 -- guide:
  `https://help.aliyun.com/zh/ecs/user-guide/5-minute-guide-to-security-groups-secure-and-precise-network-access-control.md`);
- start the service on the mapped port, or move it off `127.0.0.1`, or open it
  in the guest firewall (S2, from pasted read-only output);
- convert a fixed public IP into an EIP when the address must survive the
  instance (S3 -- manual guide:
  `https://help.aliyun.com/zh/ecs/user-guide/convert-the-public-ip-address-of-an-instance-in-a-vpc-to-an-eip.md`).

State the risk with each one: an entry change moves the egress address for
every instance in the scope, a route change moves traffic for every instance in
the VSwitch, and an inbound security group rule widens exposure for every
instance in that group. A human performs them; the skill does not.

## What this flow does not cover

Disk capacity and inodes, disk expansion, instance lifecycle, disk IO,
security group rule authoring, and commercial requests -- recognized and
handed off, see [handoff-map.md](handoff-map.md).
