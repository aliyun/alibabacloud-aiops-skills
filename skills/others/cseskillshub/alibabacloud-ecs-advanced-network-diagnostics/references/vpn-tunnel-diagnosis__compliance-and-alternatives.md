# Compliance position and official alternatives

Use this page for S2 (return traffic lost on penetration-shaped flows) and S4 (can I build this,
what is the sanctioned way). Quote the documented restriction; do not invent a stricter or looser
claim than the document supports, and do not name the component that dropped a packet.

## The documented position

ECS instances and Simple Application Server instances must not be used as a traffic-penetration
service. The restriction is published in the ECS usage limits page:
`https://help.aliyun.com/document_detail/25430.html`

Consequences for a diagnosis:

- Traffic carrying penetration protocol characteristics can be dropped somewhere on the path.
  State this as the documented position, not as a per-flow finding you have verified.
- Do not assert that the platform blocked a specific flow, at a specific time, under a specific
  rule. That detail is not obtainable through the interfaces this skill uses. If the customer asks
  for written confirmation of a match, escalate to a human reviewer; do not fabricate one.
- A clean cloud-side report does not contradict this position, and this position does not prove a
  block. Keep the two statements separate.
- Self-use, testing or "only my own files" does not change the documented restriction.

## Official alternatives to offer

Purpose: replace a self-built tunnel with a supported path. Present these as options for the
customer to choose; implement none of them here.

| Need | Official direction | Reference |
| --- | --- | --- |
| Site-to-site or client-to-VPC tunnelling | IPsec-based VPN and the VPN gateway product | Verify the product document before linking it; no URL is cited here because none was confirmed |
| Reach a service without exposing it on the public internet | Private-network or leased-line access to cloud services | `https://help.aliyun.com/zh/ecs/user-guide/access-the-cloud-through-the-private-network.md` |
| Administrative access to an instance without an exposed management port | A browser-based console session, or a bastion host | `https://help.aliyun.com/zh/ecs/user-guide/connect-to-a-windows-instance-through-workbench.md` |
| Reduce exposure of an existing public management port | Move the listener off the default port, use key-based authentication, and admit only the real source address | `https://help.aliyun.com/zh/ecs/user-guide/public-ip-address` |
| Instance forwards traffic for other addresses | Review the elastic network interface source-or-destination check | `https://help.aliyun.com/zh/ecs/user-guide/source-and-destination-check.md` |
| Evidence of what traversed the network | VPC flow logs, reviewed by the customer | `https://help.aliyun.com/zh/ecs/user-guide/log-and-analyze-vpc-traffic.md` |
| Move files without a tunnel | Copy over an existing administrative session | No product page needed; a usage pattern, not a change |
| Reachable from a distant region with better quality | Placement in the nearby region, premium BGP lines, or global acceleration | Hand off; see `references/vpn-tunnel-diagnosis__handoff.md` |

## Wording that keeps the answer honest

- "The published limits do not allow an ECS instance to act as a traffic-penetration service, and
  traffic with those characteristics can be dropped on the path. I cannot see which component did
  it from the cloud side, and I will not guess."
- "Your cloud-side records show nothing abnormal: the instance state, the scheduled events and the
  management channel are all clean. That is what those readings can say, and no more."
- "If the aim is private access to the application rather than a tunnel per se, the sanctioned
  paths are an IPsec tunnel or VPN gateway, private-network or leased-line access, or a bastion
  host."
- "Cross-border production traffic needs a licensed cross-border circuit. That is a commercial
  route, not a setting to change."

Never recommend a method for evading interception, a protocol obfuscation, or a way to make a
tunnel look like something else. The answer to "how do I avoid the drop" is the alternatives table,
not a workaround.
