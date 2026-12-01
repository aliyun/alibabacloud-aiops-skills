---
name: alibabacloud-ecs-vpn-tunnel-diagnosis
description: |
  Non-mutating diagnosis for ECS VPN tunnel and NAT-traversal networking: WireGuard, OpenVPN, Tailscale, ZeroTier, frp, IKEv2/IPsec and L2TP/IPsec tunnels that will not connect, never complete a handshake, or lose return traffic.
  Use when the customer names a tunnel product together with a connectivity symptom and needs evidence-based findings plus manual guidance.
  Triggers: tailscale ssh connect to host port 22 operation timed out, wireguard wg show no latest handshake, openvpn tunnel subnet ping fails, frps port 7000 unreachable from internet, ikev2 tunnel never establishes a CHILD_SA, intranet penetration NAT traversal not working, site to site tunnel drops, VPN global proxy breaks local access, leased line access fails
  Do NOT use for plain SSH or RDP login failures with no tunnel named, cross-border path quality (use alibabacloud-network-diagnose), disk, instance-state or IO issues, or tunnel, firewall and routing changes.
---

# ECS VPN tunnel and NAT-traversal connectivity diagnosis

Diagnose one symptom axis only: reachability, handshake and return-path behaviour of VPN
tunnels and intranet-penetration networking on an ECS instance. Everything below is
evidence-driven: numbers and states come from the script's OpenAPI queries or from
`references/`, never from recall.

## What this skill does

1. Triage the reported symptom onto exactly one sub-scenario, or hand it off.
2. Aggregate cloud-side facts with non-mutating queries (instance state, scheduled system
   events, Cloud Assistant agent reachability) and state which causes are excluded.
3. Produce a per-protocol, in-guest verification checklist for a human to run and paste back.
4. State the compliance position and the official alternatives where return traffic is lost on
   penetration-shaped traffic.
5. Emit a structured report ending in a `STATUS` and `NEXT_ACTION` contract.

## What this skill never does (ABSOLUTE PROHIBITION)

- The script calls nothing except the actions listed in `references/ram-policies.md`. Any other
  action is out of whitelist and is refused: do not hand-craft `aliyun` commands, do not call
  the SDK directly, do not "try one more useful action".
- It never mutates cloud resources: no create, modify, delete, release, reset, replace,
  attach, detach, reboot, start or stop operations, and it never proposes those operations for
  a customer to run on the console "to see if it helps".
- It never executes commands inside the instance, and never restarts services or processes.
- It never edits tunnel, firewall, routing or NAT configuration. Those are handed to a human as
  guidance, with the risk stated.
- It never performs commercial actions (refunds, renewals, quotations, whitelist approvals).

## Gates that apply before anything changes on the customer side

These are hard constraints on the guidance this skill emits, not advisory wording.

1. Announce then confirm: before any in-guest command or any write is proposed, state plainly
   what will be executed, its blast radius, and whether it is reversible, and obtain explicit
   confirmation. A confirmation covers that one execution only and never carries over.
2. Snapshot first: before guidance that changes configuration, restarts a service, or removes
   anything, require a snapshot of the target disk and tell the customer it must exist first.
   Pure non-mutating verification does not need a snapshot.
3. Nothing outside the documented non-mutating checklist is offered as "I can run this for you".
   Offer it as a step for the customer or the handling engineer to perform and paste back.
4. Destructive operations are never automated and never phrased as a one-liner suggestion.
   They are described, with impact, and left to a human decision.

## Inputs

`--region-id` is required and never guessed. A resource locator is required for the cloud-side
pass: `--instance-id` (repeatable, preferred) or `--public-ip`. Triage reads the customer's own
words through `--symptom` plus the verbatim `--error-text`; `--tunnel`, `--fault-side`
(`server`, `client`, `intermittent`, `consult`), `--protocol`, `--port`, `--peer-ip` and
`--client-egress-ip` sharpen the routing. `--no-api` runs triage and guidance only, which is the
right mode for a compliance or product-choice question with no resource in play. `--format json`,
`--attempts` and `--timeout` control output and the per-call budget.

When a value the customer did not give would change the conclusion, ask for it. Never fill it in,
and always report what the skill derived on its own versus what was supplied.

## Run it

```bash
python3 scripts/axes/vpn_tunnel_diagnosis/vpn_tunnel_diagnose.py \
  --region-id cn-hangzhou \
  --instance-id i-exampleid0000000000 \
  --symptom "wireguard peer on my laptop never comes up, tunnel address times out" \
  --tunnel wireguard \
  --fault-side server \
  --port 51820 \
  --error-text "wg show returns no latest handshake"
```

The agent runs this entry point and nothing else. It does not assemble provider CLI
invocations itself. Add `--format json` for machine-readable output.
`python3 scripts/axes/vpn_tunnel_diagnosis/sts_token.py` resolves the caller account for the trace tag when provenance
is needed.

## Triage gate

A hit requires a tunnel element bound to a connectivity symptom. Tunnel elements and the full
routing tree are in `references/vpn-tunnel-diagnosis__triage-decision-tree.md`.

Not tunnel-shaped, so handed off rather than diagnosed here: RDP or SSH login failure with no
tunnel in the story; cross-border latency or packet loss on a plainly public service; Simple
Application Server (SWAS) instances; disk capacity, disk IO and instance-state symptoms; audit
log export requests; pre-sales, pricing, certificate or refund questions. A bare port number, or
"cannot access" with no tunnel element, is never sufficient to claim this skill.

## Evidence discipline

- Quote only values the script returned or the customer pasted. Empty or failed queries are
  reported as gaps with the failing item named, never silently filled.
- Cloud-side normality is not closure. It excludes cloud-side causes only, and the report says
  so in those words.
- Where no OpenAPI can answer (in-guest handshake timestamps, return-path routing, in-guest
  firewall state, time skew), say that the reading has to come from inside the instance.
- Permission denials are reported as `NoPermission` or `ImplicitDeny` with the specific missing
  action and the minimal policy snippet from `references/ram-policies.md`.
- Only actions carrying a verified contract for this tier are called, and each one is re-checkable
  with `aliyun ecs <Action> --help` before use. Anything without a verified contract, such as
  security-group rule reads, elastic network interface reads, address (EIP) status and monitoring
  metrics, is reported as a named gap and never called speculatively. See
  `references/vpn-tunnel-diagnosis__known-gaps.md`.

## Output contract

The final answer restates the script report faithfully:

```
FINDINGS          readings, each with its source
EXCLUDED          causes ruled out, and by which reading
NOT VERIFIABLE    what the cloud cannot see
CONFIRMED ITEMS   in-guest readings still required, as guidance
NEXT ACTION       one next step, with the gate it must pass
STATUS: OK | DEGRADED | BLOCKED
```

`OK`: every planned query returned. `DEGRADED`: partial data, the missing item is named.
`BLOCKED`: required input absent, no matching instance, or credentials unusable; nothing is
invented to move past it.

## Observability

Every provider CLI invocation carries `--user-agent` set from the UA template
`AlibabaCloud-Agent-Skills/{skill}/{session-id} skill-version/{skill-version}`, which for this skill resolves to
`AlibabaCloud-Agent-Skills/alibabacloud-ecs-vpn-tunnel-diagnosis/<session-id>`,
where `<session-id>` is a fresh 32-character lowercase hex value from `uuid.uuid4().hex`,
generated once per run in `scripts/axes/vpn_tunnel_diagnosis/_cli.py` and reused by all calls in that run so a whole
diagnosis is traceable to one execution. The same identifier is echoed in the report header.

Credentials come only from the default provider credential chain. The code never accepts,
reads, stores or prints access key material or session tokens, and masks any credential-like
text found in provider output before it is logged. If a call fails on authentication, tell the
customer to refresh their session through their own configured profile; never ask for key
material.

## References

- `references/vpn-tunnel-diagnosis__triage-decision-tree.md` - tunnel-element gate, sub-scenarios, routing tree
- `references/vpn-tunnel-diagnosis__cloud-side-checks.md` - the aggregate pass: order, fields, exclusions, gaps
- `references/vpn-tunnel-diagnosis__in-guest-checklist.md` - per-protocol non-mutating verification commands
- `references/vpn-tunnel-diagnosis__compliance-and-alternatives.md` - traffic-penetration position and official options
- `references/vpn-tunnel-diagnosis__handoff.md` - wording and destinations for out-of-scope requests
- `references/ram-policies.md` - exact actions used, plus the minimal policy snippets
- `references/vpn-tunnel-diagnosis__known-gaps.md` - items pending confirmation, and how to degrade honestly
