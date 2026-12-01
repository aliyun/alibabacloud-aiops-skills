# Known gaps in this release, and how to degrade

Each item below is a question this release cannot answer with a call it is allowed to make. The
correct behaviour for all of them is the same: name the gap in the report, ask for the reading that
would fill it, and keep the conclusion inside the evidence.

## Readings that would sharpen the diagnosis but are not wired

| Missing reading | Why it matters here | Status |
| --- | --- | --- |
| Security group rule contents (protocol, port, admitted source) | The single most common self-inflicted cause of a tunnel that will not connect | Not called; no contract confirmed for this tier. Reported as a manual check against the console, with the identifiers from `DescribeInstances` |
| Elastic network interface source-or-destination check | Decides whether an instance may forward traffic for other addresses, which is exactly the shape of the "reply goes nowhere" cases | Not called; the documentation reference is given instead of a claim |
| Elastic public address binding, status and throttling counters | The evidence a human means by "the address side is fine" | Not called; the instance-level address presence from `DescribeInstances` is reported, and nothing more |
| Bandwidth and packet-drop monitoring metrics | Supports or kills a saturation or drop story | Not called; no confirmed parameter contract. Never assert "no throttling" |
| Command execution inside the instance | The only way to read handshake state, listeners, routes and firewall rules | Not offered. Guidance is printed for a human to run under the gate in `references/vpn-tunnel-diagnosis__in-guest-checklist.md` |
| Command history through the management service | History only, never a live state reading | Not called; do not present a historical record as current state |

## Documents not linked because their address is unconfirmed

Product documentation for IPsec tunnels and the VPN gateway is referenced by name in
`references/vpn-tunnel-diagnosis__compliance-and-alternatives.md` without a link. Paste a link only after resolving it
through the official help site; an invented address is worse than none, and a stale one sends the
customer in circles.

## Environment and platform items still to be settled

1. Whether observation-only network commands are added to the approved in-guest command list,
   which would let the checklist run under the announce-and-confirm gate instead of being pasted
   back by hand.
2. Which channel owns the in-guest reading once allowed, and whether Windows query coverage is
   accepted for both.
3. Whether an evidence file may be written to a temporary path during a case. Currently nothing is
   written anywhere; the report is returned in the response only.
4. Exact names of the adjacent skills listed in `references/vpn-tunnel-diagnosis__handoff.md`, so the routing wording
   matches what is published.

## How to degrade, in practice

- A denied query: report the code the provider returned, name the action and the resource, and give
  the snippet from `references/ram-policies.md`.
- An empty result: report it as empty, and state what would make it non-empty. Never read an
  absence as health.
- An unreachable guest agent: name the readings that must be pasted back, and stop short of a root
  cause that depends on them.
- A request that needs a change: state the change, its impact and its reversibility, require a
  snapshot first, and leave execution to a human. This skill applies nothing itself.
