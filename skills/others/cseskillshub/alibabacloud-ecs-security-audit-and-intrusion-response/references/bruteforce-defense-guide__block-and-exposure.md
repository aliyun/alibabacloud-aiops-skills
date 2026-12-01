# Malicious-IP Blocking, Exposure Tightening and Defense Limits

## What the evidence shows first

The triage script (`scripts/axes/bruteforce_defense_guide/ecs_bruteforce_triage.py`) reads, via
`ecs:DescribeSecurityGroupAttribute`, every inbound rule of the security
groups bound to the instance and lists, per rule: protocol, port range,
source CIDR, policy, priority — then flags management ports (22, 3389, 3306,
1433, 6379, 27017, 5985, 5986, 21, 23) whose source is `0.0.0.0/0` or `::/0`
with policy Accept. That table is the factual base for every recommendation;
never assert exposure the readout does not show.

## Blocking a specific attacker IP (manual, two supported places)

Security groups are rule-based; they have NO automatic blacklisting of
attacking IPs (a recurring customer misconception, answered the same way in
every verified ticket):

1. ECS security group (console):
   `ECS console > Network and Security > Security Group > select the bound
   group > Inbound Rules > Manage Rules` — add a Drop rule for
   `<attacker-ip>/32` on the attacked port with a higher priority (lower
   number) than the existing Accept rule. Verify with the triage re-run: the
   script's attacker-IP fact-check reports whether the IP is still covered by
   an Accept rule and whether a dedicated Drop exists.
2. Guest OS firewall (manual, inside the instance): `iptables`/`firewalld`
   on Linux, Windows Firewall on Server. This skill never runs in-guest
   commands; it states the option and leaves execution to the customer.

Automated, threat-intelligence-driven blocking is a Cloud Firewall capability
(paid product path); introduce it as a product, not as an ECS setting:
https://help.aliyun.com/zh/ecs/user-guide/use-cloud-firewall-to-defend-against-public-network-attacks.md

## Dynamic client IPs (whitelist impractical)

When the customer's own egress IPs change constantly (multi-site access),
a plain source whitelist may be operationally impossible. Verified
alternatives, in escalation order:

1. Move the remote-desktop / SSH port off the default (reduces automated scan
   noise; not a security boundary by itself). The official
   "change the Remote Desktop default port" document was quoted in a ticket
   but its URL was not in the verified evidence for this skill — do not
   fabricate a link; describe the console/guest steps or ask the customer to
   search the official help portal by that title.
2. Swap in a different public IP / EIP (manual console operation; the triage
   script reads the current EIP status and bandwidth via
   `vpc:DescribeEipAddresses` as the factual base). Cuts off in-flight
   attackers; attackers can return by scanning the new address, so pair it
   with authentication hardening.
3. Bastion/jump-server or VPN in front of management ports (architecture
   change; route to product docs, out of this skill's automation surface).

## Attribution limits (state honestly, then redirect)

- An attacker IP shown as owned by Alibaba Cloud belongs to some tenant's
  cloud resource — not the platform scanning the customer. There is no
  customer-facing query for another tenant's asset; do not conclude "internal
  scan". The platform disciplines confirmed abusing instances per its rules;
  no takedown timing can be promised.
- The console offers no failed-login source-IP log (see
  references/bruteforce-defense-guide__unlock-windows-account.md for the 4625 / auth-log paths).
- Mass high-frequency access that takes a website down is a DDoS/CC pattern,
  not point-to-point brute force — route via
  references/bruteforce-defense-guide__handoff-matrix.md.

## Snapshot-first discipline

Before ANY guest policy change the customer is about to make (unlock, port
change, firewall change, service stop for triage): create a manual snapshot
first and say so explicitly; billing note:
https://help.aliyun.com/zh/ecs/product-overview/snapshots-1 — this mirrors
the verified support wording ("create a manual snapshot backup before
executing, this operation involves configuration changes").
