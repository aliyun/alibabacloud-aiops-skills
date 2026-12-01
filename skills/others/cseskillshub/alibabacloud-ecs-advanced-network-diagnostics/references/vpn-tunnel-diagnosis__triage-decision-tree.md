# Triage gate and decision tree

The customer states a symptom, not a root cause. Route on the symptom shape, then let the
readings decide. Triage output is advisory: state the detected signals back to the customer and
confirm the scenario before spending effort on it.

## The gate: tunnel element bound to a connectivity symptom

A request belongs to this skill only when both halves are present.

Tunnel elements: VPN, tunnel, WireGuard or `wg-quick`, OpenVPN, Tailscale, ZeroTier, frp (`frps`
or `frpc`), L2TP, IPsec, IKEv2, GRE, SD-WAN, NAT traversal, intranet penetration, port forwarding,
split tunnelling, global proxy, handshake, leased line, site-to-site, SSL VPN, or a virtual
interface address in tunnel space (for example anything in `100.64.0.0/10`, or a `10.8.0.0/24`
style pair).

Connectivity symptoms: cannot connect, operation timed out, connection refused, no route to host,
unreachable, handshake never completes, tunnel comes up then drops, ping fails between tunnel
addresses, the service sees no inbound traffic at all.

Never sufficient on its own: a bare port number, the words "cannot access" or "ping fails" with no
tunnel element, or the word "network" alone. Weak by design: generic reachability wording is what
makes adjacent skills fire on each other's traffic.

## Sub-scenarios

### S1 - Tunnel endpoint on ECS will not connect or never completes a handshake

Entry signals: a server-side tunnel service (WireGuard, OpenVPN, frps, an IPsec responder), and a
client that cannot establish the link or whose handshake never lands.

Decisive readings, in order:

1. Is the instance running, and does it have an address the peer can actually reach?
2. Does the guest show the tunnel port listening, and on which address?
3. For WireGuard: does `wg show` report a recent `latest handshake`? No handshake narrows the
   problem to keys, port reachability or the return path, and rules out application-layer causes.
4. Where bidirectional packets are visible but the handshake never completes, the return
   destination is the thing to read: a reply addressed to a private or wrong address is a routing
   or policy-routing defect inside the guest, not a cloud network fault.
5. Clock skew between peers breaks handshake validity; check time sync state.

Signals seen in the field: `wg show` output with no `latest handshake` value while `tcpdump`
shows UDP both ways; `ssh: connect to host <tunnel-space address> port 22: Operation timed out`,
which means the tunnel link, not the SSH daemon, is the failing layer; tunnel-space addresses that
ping each other but carry no traffic.

### S2 - Tunnel establishes then loses return traffic, or penetration-shaped traffic is blocked

Entry signals: the link comes up or requests arrive, but replies never reach the client; often
multi-address or multi-interface; often cross-border or carrier mediated.

Decisive readings: cloud-side state first (this release covers instance state, scheduled events
and the guest channel only), then the return path inside the guest, then the interface-level
source-or-destination check when the instance forwards traffic for other addresses.

Where requests demonstrably arrive and replies demonstrably leave, and the client still receives
nothing, read `references/vpn-tunnel-diagnosis__compliance-and-alternatives.md` before chasing the path further. The
traffic-penetration position plus official alternatives is the honest answer; which component
dropped the packet is not verifiable from the cloud side.

### S3 - Customer-side VPN or proxy client breaks access to the ECS service

Entry signals: access works with the local tunnel off and fails with it on; local intranet
applications break at the same time; the failure is intermittent and tied to the client's exit
path; a browser-based console session still reaches the instance.

Decisive steps, in order:

1. On-off comparison with the client tunnel, same target, same moment.
2. The egress address the service actually sees while the tunnel is active, read from the server
   side or a public echo - never assumed to be the address the customer expects.
3. Whether the source address admitted by the access rules matches that observed egress address.
4. Whether a cloud security posture screen on the login path needs an allow-list entry, which is a
   console operation for the customer, stated with what is being added.

Split-routing ("which traffic goes through the tunnel") is behaviour of locally installed client
software. It is not operated or configured from the cloud side; say so, and point at the client
vendor's own routing options.

### S4 - Compliance position and official alternatives

Entry signals: "am I allowed to", "is this compliant", "what is the official way", or a product
selection question that mentions a tunnel. Answer with the position plus the official options, and
nothing invented. Use `--no-api`; there is no resource to inspect.

### S5 - Tunnel wording present, symptom elsewhere

The tunnel word is context, not the fault. Route out; see the table below.

## Hand-off table

| Detected shape | Owns it | Say this |
| --- | --- | --- |
| Simple Application Server or other product line | that product's path | The firewall and network settings are not managed through the ECS consoles used here; confirm the product, then continue there. |
| RDP or SSH login failure, no tunnel element | remote-connection troubleshooting | This is a login problem, not a tunnel problem; work the standard remote-connection checks and keep an out-of-band session available. |
| Cross-border latency or loss on a plainly public service | `alibabacloud-network-diagnose` | Path quality, not tunnel state; run the general network diagnosis, then discuss placement or acceleration as options. |
| Disk capacity, disk IO, instance start or stop | the matching ECS skill | Different symptom axis; hand over rather than half-diagnose here. |
| Historic connection log export | product capability answer, or the log owner | ECS does not record per-connection logs for a self-hosted tunnel or forward service. |
| Pricing, entitlement, certificate, refund, region move | the account contact | Commercial or product-line decision, outside a technical diagnosis. |

Hand-off is a complete answer, not a failure. Never force a tunnel-shaped report onto a request
that only mentions a tunnel in passing.

## What no interface can answer from outside the guest

Handshake timestamps, in-guest routing and policy routing, the destination address a reply was
actually sent to, in-guest firewall state, whether a tunnel daemon is listening, and clock skew.
Every one of those has to be run inside the instance by a human; say which reading is missing
instead of guessing at it.
