---
domain_id: network-connectivity
domain_name: Network Connectivity Issues
sub_scenarios: [Unreachable port / timeout, Connection refused / service unresponsive, SSH/RDP authentication failure, No outbound Internet access, Inter-instance connectivity failure, High latency / packet loss, DNS resolution failure]
version: 1.1.0
---

**Responsibility boundary:** `SKILL.md` controls questions, parameters, phases, and confirmation wording. This file provides only Available Information interpretation + Symptom Routing + Investigation Steps + Root Causes and Remediation + Verification. All remediation commands are in `repair.md`, not duplicated here.

**Guest OS evidence:** For 🔍 steps, check L1 `OSType` first. On Linux, read the specified `guestos/linux/` section; on Windows, read the relevant topic checklist under [guestos/windows/](../guestos/windows/_index.md). Execute only checks needed for this step and return results to this branch. Subdocuments are not new routable domains; this file retains entry conditions, result mappings, and closure. Do not guess unknown OS types; confirm OS, consent, and evidence separately for each instance.

Reuse session consent and per-instance probes under [cloud-assistant.md](../cloud-assistant.md) before dispatching allowlisted read-only commands. If Cloud Assistant is unavailable or declined, provide commands for the relevant OS for user execution and redacted return; this does not establish a crash or total network outage. Reuse evidence for the same target, direction, and time window. Missing tools, permissions, logs, or truncated output remain unchecked items. Existing guest OS clues may justify collection without all cloud checks being normal, but retain cloud-side gaps. Screenshots (V1) corroborate screen symptoms only; they do not replace guest checks.

---

# Network Connectivity Issues — Domain Investigation Guide

Covers two directions:

- **Accessing the instance:** public/office-network access to SSH(22) / RDP(3389) / HTTP(80) / HTTPS(443) / custom ports, or `ping` to the public address; includes timeouts, Connection refused, HTTP unresponsive or 502/503, and SSH authentication failure.
- **Outbound from the instance:** failed Internet access, private inter-instance connectivity, high latency / packet loss / jitter, and DNS failures.

First-round collection follows `collect-checklists.md` §1. **Reuse results directly; never repeat queries with identical parameters.**

> The decision tree orders findings, not early exits. After finding one anomaly, finish all other required checks before concluding (e.g., even if a security group blocks access, still complete instance status and system-event checks).

---

## Available Information (First-Round Results)

| Command ID | Relevant Fields |
|---------|---------|
| L1 `describe-instances` | `Status`, `OperationLocks.LockReason`, `OSType`/`OSName`, `KeyPairName`, `PublicIpAddress.IpAddress`, `EipAddress` (`AllocationId`/`IpAddress`/`Bandwidth`), `InternetMaxBandwidthOut`, `VpcAttributes` (`VpcId`/`VSwitchId`/`PrivateIpAddress`), `SecurityGroupIds.SecurityGroupId` |
| S1 `describe-security-group-attribute` (once per security group) | `InnerAccessPolicy`; `Permissions.Permission[]` fields `Direction`, `Policy`, `Priority`, `IpProtocol`, `PortRange`, `SourceCidrIp`/`DestCidrIp`, `SourceGroupId`/`DestGroupId`, `Description`; mark unverified IPv6/prefix-list authorization targets pending verification |
| S2 `describe-instance-status` | `Status` |
| S3 `describe-instance-history-events` | Recent network-impacting events (reboot, migration, network maintenance); inspect `EventType.Name`, `EventCycleStatus.Name`, `NotBefore`, `EventFinishTime` |
| N1 `vpc describe-eip-addresses` | `AllocationId`, `IpAddress`, `Status`, `BusinessStatus`, `Bandwidth`, `InstanceId` |
| N2 `vpc describe-eip-monitor-data` | `EipTX`/`EipRX` (traffic), `EipBandwidth`, `EipPackets`; calculate Min/Max/Avg as needed |
| M1 `describe-instance-monitor-data` | `InternetTX`/`InternetRX`, `IntranetTX`/`IntranetRX`, `InternetBandwidth`, `CPU`; missing points are not 0 |
| User-provided | Full error/symptom; source (public / office IP, another instance in the same VPC, another VPC) and target (port / protocol, address, domain). Add SSH username/authentication, service/backend port, or latency direction only as relevant; do not ask unrelated-branch parameters |

> Failed or unexecuted items are **not checked**, never normal, and must be reported. If N1 succeeded but N2 was not run, use N1 `AllocationId` to add N2.

**Supplementary queries (outside the first-round checklist; execute separately if needed; commands in `cli-commands.md` §4):** `vpc describe-vpcs` (`RouterTableIds`, `NatGatewayIds`, `DhcpOptionsSetId`), `vpc describe-vswitch-attributes`, `vpc describe-nat-gateways`, `ecs describe-security-groups` (group type).

---

## Shared Interpretation Rules

Multiple branches reference these rules rather than repeating them.

### Security Group Rule Interpretation

1. Combine **all** security group rules on the interface actually carrying traffic and evaluate `ingress`/`egress` separately. L1 covers only primary-interface groups; secondary-interface coverage remains not checked.
2. Evaluate intra-group access first: ordinary groups default to private intra-group access when `InnerAccessPolicy=Accept`. `Drop` removes that default; continue matching explicit rules, never identify a cause from `Drop` alone. If endpoints share multiple groups, inspect every common group.
3. Match only rules relevant to this access: protocol (case-insensitive; `all` means all protocols; `ping` uses ICMP), destination port (`-1/-1` means all ports), and authorization target (inbound `SourceCidrIp` covers source; outbound `DestCidrIp` covers destination; group-based rules require `SourceGroupId`/`DestGroupId` and peer membership verification). Unverified authorization targets must not be treated as nonmatching.
4. Lower numeric `Priority` wins among matching rules; at equal priority, `Drop` precedes `Accept`. The first matching rule determines the result.
5. **If no rule matches and intra-group access does not apply:**
   - **Inbound** → default deny; treat as not allowed. If source IP or authorization target is unclear, mark pending verification, not a root cause.
   - **Outbound** → ordinary groups default allow; enterprise groups default deny. **Do not classify as denied before confirming type.** If needed, use `describe-security-groups` (`cli-commands.md` §4) for `SecurityGroupType` (`normal`/`enterprise`); only confirmed enterprise groups may be treated as not allowed.
6. Security groups are stateful: response traffic for allowed connections is automatically allowed and needs no reverse-direction rule. Blocking typically causes **timeout / no response**, not Connection refused.
7. If `Description` identifies a `Drop` created by Alibaba Cloud's security team, first verify the cause and official handling path under [Platform Security Controls](../security-checks.md#platform-security-controls). Do not bypass: neither delete nor override with higher-priority `Accept`. Only ordinary user-created rules follow `repair.md` scenario 1.1.

> Reference: [Security group rules](https://www.alibabacloud.com/help/en/ecs/user-guide/security-group-rules). Special allowances such as SLB forwarding do not follow ordinary direct-access rules; clarify front-end products and paths first.

### Public Ingress / Egress Assessment

- **Candidate direct public IPv4 access:** nonempty `PublicIpAddress.IpAddress` with `InternetMaxBandwidthOut` > 0, or an EIP associated with this instance (L1 `EipAddress.IpAddress` or N1). Public IP is configuration evidence only, not path/service reachability.
- **No direct public capability:** if neither condition holds, verify the actual path. Public access may use NAT (SNAT outbound / DNAT inbound) or load balancing. Nonempty `NatGatewayIds` indicates association only, not usable SNAT; empty values do not rule out other front-end products.
- Identify root cause 1 only if the user confirms direct public access is required and no other usable ingress / egress exists. If the path is unclear, N1 fails, or NAT/SLB rules are unchecked, write "Direct public configuration is missing; the actual public path needs confirmation" and continue other checks. Office VPN / Express Connect, same-VPC bastions, and private Workbench access do not require direct public access; verify IPv6 separately.
- For EIPs, verify associated instance, `Status=InUse`, and `BusinessStatus=Normal`; explicit anomaly → root cause 2. Missing fields/failed queries mean pending verification, not proven overdue payment or lock.

---

## Symptom Routing

| Symptom | Sub-Scenario | Branch |
|---------|--------|------|
| Public / office access to an instance port times out, keeps loading, or has no response; public-IP `ping` fails | Unreachable port / timeout | A |
| Immediate Connection refused; port connects but HTTP has no response or 502/503; RDP port connects but desktop cannot open; known stopped service | Connection refused / service unresponsive | B |
| Permission denied / incorrect password / publickey / invalid key; Windows RDP CredSSP / account lock / remote-logon denial | SSH/RDP authentication failure | C |
| Public access from the instance (curl / ping external address, yum / apt update) fails/times out | No outbound Internet access | D |
| Windows automatic IP assignment fails or returns 169.254 | DHCP anomaly (Windows) | D |
| Same-VPC or cross-VPC ping/port connectivity fails | Inter-instance connectivity failure | E |
| Reachable but high latency, packet loss, jitter | High latency / packet loss | F |
| DNS fails, `nslookup` has no result, IP works but domain does not | DNS resolution failure | G |
| Accessing instance, unclear symptom | A → B → C | A |
| Outbound from instance, unclear symptom | Start at D | D |

> For clear symptoms, route by failure layer: authentication → C; refused or service failure after connection → B; DNS → G; latency/loss → F; inter-instance timeout → E. HTTP "keeps loading" does not prove TCP failure; start A for port-probe evidence, then B if reachable.

---

## Investigation Steps

> Reuse first-round results first; add off-checklist or guest commands only as needed. Enter remediation only with sufficient root-cause evidence. Pending items are neither abnormal nor normal; unrelated branches need not run.

### Conditional Security Checks

Read the relevant [Security Checks](../security-checks.md) section under the shared protocol and return to the original branch. No new domain, repeated first round, or unrelated asset scans:

- A: after A1/A2 verifies the actual public IP, supplement port-timeout investigation with that IP's DDoS status/blackhole events; check the relevant Cloud Firewall boundary if the original path crosses it. No default DDoS checks for private-only access or authentication failure.
- B: for blocking notices, 403, or CAPTCHA on a WAF path, check WAF; official blocking notices enter Platform Security Controls. HTTP status alone does not establish cause.
- D/E: if the path is confirmed to cross Cloud Firewall, inspect effective policies and blocking evidence for the actual outbound/VPC boundary.
- F: for actual public paths, correlate attack/scrubbing/blackhole events with incident time and bandwidth; scrubbing alone is not a business fault.
- Any branch with an explicit security-blocking notice prioritizes platform-control verification. Do not require all security-group/local checks to be normal first; still complete existing required checks. New security causes follow the security reference evidence, not forced mappings to numbers 1–11 below.

### Common Prerequisites

| Step | Action | Normal | Abnormal → Root Cause |
|------|------|------|------------|
| P1 | Inspect L1 `Status` / `OperationLocks.LockReason` | `Running`, no locks | Non-`Running` or locked → add `instance-status` under SKILL.md Compound Issues |
| P2 | Match S3 system events to incident time | No related events | Ongoing/recently completed reboot / migration / maintenance → quote type/time as related events only; root cause requires target, interval, and causal evidence; add R1 if needed |

### Branch A: Unreachable Port / Timeout (Accessing the Instance)

| Step | Action | Normal | Abnormal → Root Cause |
|------|------|------|------------|
| A1 | Confirm source, target address, port / protocol (SSH 22, RDP 3389, HTTP 80, HTTPS 443; use actual custom ports); verify instance IP / EIP versus front-end address | Source and target clear | Private inter-instance timeout → E; DNS failure → G; non-instance target → verify front-end path first |
| A2 | Apply Public Ingress / Egress Assessment to path and EIP | Usable direct public configuration or a path independent of instance public IP | Confirmed missing required public ingress → root cause 1; explicit EIP anomaly → 2; missing fields → pending |
| A3 | Apply Security Group Rule Interpretation to `ingress` target port / protocol and source; if source IP is unknown, ask the user to verify actual egress IP and authorized scope | Allowed | Confirmed not allowed / `Drop` → root cause 3; one rule cannot establish cause before source, authorization target, and front-end forwarding are verified |
| A4 | Ask the user to probe from the original source: TCP `nc -zv -w 10 <target-address> <port>` (Windows: `Test-NetConnection -ComputerName <target-address> -Port <port>`); ICMP `ping <target-address>`; neither substitutes for the other | TCP reachable → B; ping proves ICMP only | Allowed security groups but timeout → A5; refused → B; resolution failure → G |
| A5 | 🔍 Inspect inbound firewall for actual protocol/source/target: [Linux](../guestos/linux/network-connectivity.md#firewall); [Windows](../guestos/windows/networking-firewall.md) (Profile, inbound matching, GPO merge, WFP drops) | No blocking in checked effective rules; does not exclude all local filtering | Confirmed blocking of this traffic → root cause 4; unverified rules/path remain gaps |

### Branch B: Connection Refused / Service Unresponsive

> Connection refused usually means no listener on the destination host or active firewall rejection; security groups do not return refused. Verify the actual instance address/port first; rejection from a proxy, front-end device, or wrong address does not prove packets reached this instance.
> Connected HTTP with no response or 502/503 is service-layer evidence. Inspect logs/backend responses; status alone does not prove a stopped process.

| Step | Action | Normal | Abnormal → Root Cause |
|------|------|------|------------|
| B1 | 🔍 Inspect actual service/protocol/port state and listeners: [Linux](../guestos/linux/network-connectivity.md#services-and-listeners); Windows RDP/3389 uses [rdp-service](../guestos/windows/rdp-service.md) (TermService, WinStation listener, RDP enablement policies); other ports use [networking-tcpip](../guestos/windows/networking-tcpip.md) | Service running, listener on target port/address including applicable IPv6 | Confirmed stopped → root cause 5; target/listener mismatch → 6; a loopback backend behind a local proxy may be valid; service-query failure is not a stopped process |
| B2 | 🔍 Does the OS firewall REJECT this port? (same checks as A5) | Not blocked | Blocked → root cause 4 |
| B3 | Connected HTTP with no response or 502/503: ask for `curl --connect-timeout 10 --max-time 20 -v <original-URL>` to distinguish DNS / TCP / TLS / HTTP; 🔍 inspect redacted proxy/backend logs for the actual backend address/port (e.g., a bounded tail of nginx error.log) | Frontend and backend respond normally | Confirmed stopped process → root cause 5; listener mismatch → 6; stalled responses/TLS/dependency failures require log investigation, not forced security-group/process attribution; refer SLB/CDN configuration to those products |
| B4 | RDP port connects but desktop inaccessible: verify `OSType`/target; V1 may corroborate Windows screens. 🔍 Use [rdp-auth](../guestos/windows/rdp-auth.md) for CredSSP/lock/rights/password expiry or [rdp-certificate](../guestos/windows/rdp-certificate.md) for certificate warnings/Internal error. RDS licensing is outside coverage; recommend support. VNC black/white screen → [vnc-login-failed](../guestos/windows/vnc-login-failed.md); responsive system with post-login black/no desktop → [desktop-shell](../guestos/windows/desktop-shell.md) | Normal login screen proves screen state only, not authentication/session health | OS/description mismatch → verify target; explicit blue screen/whole-system hang → add `instance-down`; boot/update screen alone is not a crash; stopped service → root cause 5; continue actual authentication/session errors without directly recommending reboot |

### Branch C: SSH/RDP Authentication Failure

| Step | Action | Normal | Abnormal → Root Cause |
|------|------|------|------------|
| C1 | Confirm username/authentication against image defaults or user-created accounts (e.g., `root`, `ecs-user`, Windows default `administrator`; not every image uses defaults) | Target account exists and allows this authentication method | Confirmed wrong username → root cause 7; custom names are not abnormal merely because they differ from defaults |
| C2 | Key login: ask the user to verify bound key pair and local private key; **never request private keys / passwords**. `KeyPairName` is control-plane binding only; manually installed guest keys may be valid. Password login: ask about recent password changes | User confirms correct account/credentials | Confirmed wrong credentials → root cause 7; name mismatch/missing fields alone is insufficient; continue C3 |
| C3 | 🔍 Linux: inspect actual account/method/connection context under [SSH Authentication](../guestos/linux/network-connectivity.md#ssh-authentication), collecting metadata, settings, and necessary redacted logs only. Windows: [rdp-auth](../guestos/windows/rdp-auth.md) checklist (CredSSP, account lock, remote-logon rights, security layer, password-failure audit, ForceGuest, password expiry, built-in Administrator) | Checked configuration matches this account/method | Permission/configuration evidence blocks this authentication → root cause 7; retain uncovered authentication-chain gaps; disabling unrelated methods is not an error |

### Branch D: No Outbound Internet Access

| Step | Action | Normal | Abnormal → Root Cause |
|------|------|------|------------|
| D1 | Apply Public Ingress / Egress Assessment to direct/NAT/SNAT paths and EIP; add `describe-vpcs` / `describe-nat-gateways` if needed | Required egress confirmed | Confirmed no usable public egress → root cause 1; explicit EIP anomaly → 2; unchecked SNAT/routes → pending, continue D2–D4 |
| D2 | Apply Security Group Rule Interpretation to `egress` destination / protocol / port | Allowed | Effective `Drop`, or confirmed enterprise group without allow → root cause 3; no matching rule with unknown type → pending, not denied |
| D3 | Inspect M1 `InternetTX`/`InternetRX` or N2 `EipTX`/`EipRX` for the actual egress; instance direct-public metrics do not represent NAT egress | Traffic means activity in that metric only, not target reachability | All 0 means no observed traffic in that metric, not proof traffic never left the instance; missing/out-of-window data → not checked, then D4 |
| D4 | 🔍 Linux: inspect [Addresses and Routes](../guestos/linux/network-connectivity.md#addresses-and-routes) for the original failed target, then **outbound** firewall under A5. Windows: [networking-tcpip](../guestos/windows/networking-tcpip.md) (IP/routes/proxy/MTU) and outbound [networking-firewall](../guestos/windows/networking-firewall.md) | Expected target route and no blocking in checked effective rules; still not proof of remote reachability | No valid target route, conflict with verified path, or local blocking → root cause 4; no default route is not abnormal if a target-specific route exists |
| D5 | 🔍 Windows automatic IP failure or 169.254 (APIPA): [networking-dhcp](../guestos/windows/networking-dhcp.md) (DHCP Client, interface DHCP enablement, lease, event logs). Metadata/NTP/KMS/WSUS allocation investigations are outside coverage; record gaps | Valid lease and address matching VPC allocation | Confirmed DHCP client/path issue prevents valid address → root cause 4 (guest configuration); platform address-allocation gaps require platform investigation |

### Branch E: Inter-Instance Connectivity Failure

| Step | Action | Normal | Abnormal → Root Cause |
|------|------|------|------------|
| E1 | Confirm initiator, peer instance ID/region, actual IP / port / protocol; execute L1 once **separately** for the peer to obtain `VpcId` and group IDs. An IP in the VPC range does not prove same-VPC membership | Peer identified; same `VpcId` or configured cross-VPC access | Peer identification fails → terminate under `cli-conventions.md` permission/empty-result protocol; no further peer queries or bypass. Different VPC → "cross-VPC path pending verification"; root cause 8 only after user confirms no connectivity configuration |
| E2 | Query uncollected peer groups under S1 (`--direction all`, multiple groups parallel in the same round); check intra-group access for all common groups | At least one applicable intra-group policy allows | All common groups isolated with no explicit allow → root cause 9; incomplete rule matching is not abnormal evidence |
| E3 | For new connections, interpret initiator `egress` and receiver `ingress`; initiator is not necessarily this instance | Allowed or applicable intra-group access | Receiver explicitly not allowed / `Drop`, initiator effective `Drop`, or confirmed enterprise default deny → root cause 3; unknown type/authorization target → pending |
| E4 | 🔍 Allowed groups but still unreachable: inspect both firewalls and, for TCP, receiver listeners (A5/B1; peer Cloud Assistant calls also require session consent) | No blocking and service listening | Blocking → root cause 4; stopped/mismatched listener → 5/6; refused/connected service failure → B; authentication → C |

### Branch F: High Latency / Packet Loss

| Step | Action | Normal | Abnormal → Root Cause |
|------|------|------|------------|
| F1 | For incident direction and actual egress, compare M1 `InternetBandwidth`/`InternetTX` or N2 `EipTX`/`EipRX` peaks with that path's limit (L1 `InternetMaxBandwidthOut` or EIP `Bandwidth`, Mbps; convert traffic under `cli-commands.md` §3). Do not apply instance public-bandwidth limits to private/NAT paths | Peaks clearly below cap | Near-cap peaks match incident time → root cause 10; no matching-path metrics → not checked |
| F2 | Reuse M1 `CPU`; check window and missing points | No high CPU observed (not proof outside this window) | High CPU indicates resource pressure in this window only; add `performance-issue` under SKILL.md Compound Issues, reusing monitoring and filling only gaps |
| F3 | If above checks are normal and platform path is suspected, inspect S3; add R1 covering incident time if needed | No anomalies | Explicit event/report anomaly → quote verbatim; recommend support for persistent platform-side issues |
| F4 | Ask the user for `mtr -rwc 50 <target>` or `traceroute` from the original initiator and destination ping / TCP probe results | No sustained destination loss | Intermediate-hop loss alone may be probe rate limiting; not a proven path fault. Sustained destination loss requires endpoint, bandwidth, and event correlation |
| F5 | 🔍 If Linux guest evidence is still needed, inspect [Incident Logs and qdisc](../guestos/linux/network-connectivity.md#latency-and-packet-loss-clues), not full scans. Windows: MTU/interface configuration and before/after counters under [networking-tcpip](../guestos/windows/networking-tcpip.md) to locate drop direction | No relevant clues in checked interval/configuration; does not exclude local/platform causes | Correlate logs/configuration with target, interface, and time. If insufficient, close with gaps; cumulative drops or configuration presence alone is not a root cause |

### Branch G: DNS Resolution Failure

| Step | Action | Normal | Abnormal → Root Cause |
|------|------|------|------------|
| G1 | Confirm same-protocol probe from original source to target IP; ping success is not TCP/HTTP success | IP works, domain does not → continue DNS | IP also fails → A / D / E by direction; refused or TLS/HTTP error → B; failed domain access alone is not DNS proof |
| G2 | For in-instance resolution failure, check UDP/TCP 53 egress to actual DNS servers under security-group rules. For user-local failures, inspect local DNS, not instance egress | Not blocked or not applicable | Effective `Drop` or confirmed enterprise default deny without allow → root cause 3; unknown type/target → pending |
| G3 | For in-instance failures, add `describe-vpcs` for `DhcpOptionsSetId`; option sets may supply DNS, but actual guest settings determine effect | DNS matches expectations | If bound, ask the user to inspect option-set contents in the console; no binding does not prove normal guest DNS |
| G4 | 🔍 Linux in-instance failure: inspect original domain/expected server under [DNS](../guestos/linux/network-connectivity.md#dns). Windows: [networking-dns](../guestos/windows/networking-dns.md) (DNS Client, servers, cache, hosts, NRPT/suffix). For user-local failures, request local OS configuration/results only; do not dispatch instance commands | Queried DNS returns expected records; not proof of the whole application resolver chain | Actual wrong/unreachable DNS configuration matches failure → root cause 11; distinguish timeout, NXDOMAIN, SERVFAIL. Custom DNS or private-address answers alone are not abnormal |

For instance-side lookup, follow the [Cloud Assistant protocol](../cloud-assistant.md). In both the final reply and the report, name the original hostname and state what the lookup returned (including NXDOMAIN or SERVFAIL), or why it could not complete. If the symptom did not recur, report that observation without concluding that it resolved on its own. A successful system lookup alone does not identify the resolver path or establish whether an application or Internet endpoint is reachable; mark those as unverified unless independently checked.

**Fallback:** If no branch identifies the cause, follow "When the Root Cause Cannot Be Identified" in `common.md`.

---

## Root Causes and Remediation

> Commands are centralized in `repair.md`. By default, provide commands/risks for user execution; delegation requires per-command confirmation under the SKILL.md Write Operation Protocol.

| Root Cause | Symptom | Remediation Direction | Risk | Command Source |
|------|------|---------|------|---------|
| Root cause 1 No public ingress / egress | This path requires public access and no usable public IP / EIP or NAT/SLB ingress / egress exists | Associate EIP (not if fixed public IP already assigned); SSH/RDP can use private Workbench or same-VPC bastion; outbound can use NAT SNAT | 🟡 | `repair.md` scenario 1.4 |
| Root cause 2 Abnormal EIP status | EIP not `InUse` or `BusinessStatus` not `Normal` (e.g., overdue-payment lock) | Resolve overdue payment / reassociate EIP | 🟡 | `repair.md` scenario 1.3 |
| Root cause 3 Security group not allowing / blocking | Verified source not allowed inbound; effective outbound `Drop`; confirmed enterprise outbound default deny without allow | Limit rules to needed ports/sources; platform-security-team `Drop` requires official review, not override | 🟡 | `repair.md` scenario 1.1 (inbound) / 1.2 (outbound) |
| Root cause 4 Guest firewall / routing | Effective policy confirms local blocking, or no usable target route/route conflicts with verified path; missing default alone is insufficient | Allow corresponding guest port or fix route | 🟡 | `repair.md` scenario 1.5 |
| Root cause 5 Service stopped | Guest state/logs confirm service/backend process stopped; refused or 502/503 alone is insufficient | Fix according to logs, then start service | 🟡 | `repair.md` scenario 1.6 |
| Root cause 6 Listener mismatch | Access path cannot reach actual listening port/address; loopback behind a local proxy is not inherently abnormal | Correct client port or adjust service configuration and restart | 🟡 | `repair.md` scenario 1.6 |
| Root cause 7 SSH authentication configuration anomaly | Confirmed wrong account/credentials, bad permissions, or disabled required method | Use correct username/key, fix permissions/configuration, or reset password (**requires reboot to take effect**) | 🟡 Configuration / 🔴 password reset and reboot | `repair.md` scenario 1.7 |
| Root cause 8 No cross-VPC connectivity | Different VPCs and user confirms no usable interconnection | Configure Cloud Enterprise Network or VPC peering | 🟡 | Refer user to product docs; do not configure on their behalf |
| Root cause 9 Intra-group isolation | All common groups lack default intra-group access and no explicit allow exists | Add explicit allow or adjust intra-group policy | 🟡 | `repair.md` scenario 1.1 |
| Root cause 10 Bandwidth saturation | Near-cap peaks match incident time | Upgrade bandwidth or investigate high-traffic sources | 🟡 | User adjusts bandwidth in console |
| Root cause 11 DNS configuration anomaly | Actual DNS points to wrong/unreachable servers matching failure; a changed configuration alone is not a cause | Restore Alibaba Cloud default DNS or usable DNS | 🟡 | `repair.md` scenario 1.5 |

> ⚠️ **Security warning:** Avoid `0.0.0.0/0` inbound rules. Restrict SSH/RDP to the user's actual egress IP/32. If public Web services require Internet-wide access, explain exposure risks.

---

## Coverage Gaps (Must Be Reported)

This skill does not query the following by default; never mark them "checked and normal":

- VPC route entries and NAT SNAT/DNAT entries (`describe-vpcs` supplies only `RouterTableIds` / `NatGatewayIds`)
- Cross-network configuration such as Cloud Enterprise Network, VPC peering, VPN Gateway
- Front-end SLB / CDN listeners and forwarding; security products are conditional under security-checks.md, never normal when unexecuted/unauthorized/missing logs
- Specific DNS servers within DHCP option sets
- Secondary-interface security groups, public IPv6 egress, unresolved authorization targets such as prefix lists
- Unexecuted/failed guest checks (firewall, routes, DNS, listeners, SSH); screenshots corroborate screen symptoms only
- Incompletely read/matched Linux firewall rules, deep third-party filtering, container networking, and guest sections not selected this round

---

## Verification

| Sub-Scenario | Verification |
|--------|---------|
| Unreachable port / timeout | After remediation, recheck S1 (`--direction ingress`) for effective rules; user retries original source with TCP `nc -zv -w 10` / `Test-NetConnection` or ICMP `ping`, not interchangeably |
| Connection refused / service unresponsive | SSH: `ssh -o ConnectTimeout=10 -p <port> <user>@<target-address>`; RDP reaches desktop; HTTP: `curl --connect-timeout 10 --max-time 20 -v <URL>` and inspect actual response |
| SSH authentication failure | Successful login with correct username and key / password |
| No outbound Internet access | Original protocol to original external target from the instance; compare a known-good target if needed |
| Inter-instance failure | Both endpoints `ping` / `nc -zv <IP> <port>` each other |
| High latency / packet loss | Repeat `mtr` / `ping`; bandwidth issues also check subsequent M1 / N2 peaks |
| DNS resolution failure | A supported lookup for the original domain returns the expected records. Retest the original access separately when verifying a repair. |

**Final confirmation after a repair:** After technical verification, ask: "Please verify whether network access has returned to normal."

If unresolved, follow "If Unresolved" in SKILL.md Phase 3.

---

## Appendix: Port Recommendations

If the user is unsure which ports to allow, instance names/tags can provide clues (user confirmation required). Recommended ports do not imply public exposure; prefer private database/cache access with precise source authorization:

| Instance Name Keyword | Recommended Ports |
|----------------|----------|
| web, nginx, httpd | 80, 443 |
| mysql, mariadb | 3306 |
| redis | 6379 |
| mongodb | 27017 |
| postgresql | 5432 |
| elasticsearch | 9200, 9300 |
| rabbitmq | 5672, 15672 |

> Instance name comes from L1 `InstanceName`. Tags are not in first-round collection; do not query them separately if the user has not provided them.
