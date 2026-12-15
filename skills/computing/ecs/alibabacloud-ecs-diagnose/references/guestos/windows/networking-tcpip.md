# Windows TCP/IP Evidence Collection (networking-tcpip)

Windows subdocument for network-connectivity; see [_index.md](_index.md) for execution rules. Assemble allowlisted read-only commands per check. Return external OS factors to the original domain without platform queries here. DNS configuration/resolution issues go directly to [networking-dns](networking-dns.md), not this file.

Symptom entry: complete connectivity failure → read ping errors in check 6 first, then trace checks 1–4 + firewall check 7 (**mandatory; do not skip because "configuration is normal"**); outbound fails but inbound works → checks 4/3; no IP/APIPA → check 3 → [networking-dhcp](networking-dhcp.md); ping works but applications cannot access the internet → check 8 + firewall check 7; port-binding/concurrency failures → check 7; slowness/latency → checks 6/9/10. DNS issues go directly to [networking-dns](networking-dns.md) (the former brief DNS check was merged there; check number 5 remains unused).

## Checks and Assessment

### 1. Interface State

Check Get-NetAdapter name/status/MAC/link speed.

- No interface → no adapter (Critical); disconnected link/speed 0 → link not established (Critical); Disabled → interface disabled (Critical); unknown state (Warning).
- Driver-level investigation is outside coverage; record device-state evidence and recommend a support ticket.

### 2. Protocol Bindings

Check bound components on each interface (at most 100 records).

- Active interface without ms_tcpip binding → TCP/IP not bound (Critical); non-Microsoft protocols (antivirus filters/VPN/virtualization) → third-party binding clue (Warning).

### 3. IP Configuration and Source Selection

Check IPv4 addresses/prefixes/states/allocation origins/SkipAsSource.

- No Preferred IPv4 → no address assigned (Critical); 169.254 → APIPA (Critical; go to networking-dhcp); tentative/deprecated → abnormal state (Warning).
- Multiple-IP source selection (active IPv4 on ≥2 ifIndex values): all IPs without public-egress association have SkipAsSource=True, or only associated interfaces participate in source selection → normal. All False with only some interfaces associated with public egress → wrong source selection causing public connectivity failure (Critical).
- **Principle**: VPC public egress relies on cloud-route SNAT. The source IP must equal the private IP associated with public egress; otherwise the platform silently drops packets (100% loss inside the OS). The original domain provides associations; if unavailable, infer using forced-source ping in check 4.

### 4. Default Routes and Route Selection

Collect Find-NetRoute (if unavailable, use route print and infer the lowest RouteMetric+InterfaceMetric), all 0.0.0.0/0 routes, and InterfaceMetric. **Fallback inference must be cross-validated with forced-source IP ping comparisons (`ping -S <local-IP> -n 2 -w 2000 <public-target>`, at most 6 sources) before confirming a cause.**

- No 0.0.0.0/0 → missing default route (Critical); NextHop 0.0.0.0/invalid → invalid gateway (Warning).
- Multiple default routes with selected egress private IP ≠ IP associated with public egress → wrong egress selected (Critical). Only one source IP reaches the internet while all others lose every packet → infer that IP's public-egress association and confirm wrong egress + source-selection causes.
- Configuration tracing (facts only, not causation): compare interface metrics; **equal metrics do not necessarily mean wrong egress selection** (the kernel uses secondary rules to choose one egress).

### 6. End-to-End Connectivity

Collect **complete raw ping output** (-n 2 -w 2000) for every default gateway individually and the public target. **Test-Connection is prohibited** (object output loses localized failure messages).

**Read each error message first; the "100% loss" summary cannot establish a conclusion** (match equivalent messages in the OS language):

| Message | Meaning | Direction |
|---|---|---|
| General failure | Packet did not leave the local protocol stack | Briefly check 1–3 → immediately perform firewall check 7 (WFP) |
| Request timed out | Packet sent without a reply | Check 4 → firewall check 7; return to original domain if local checks are clear |
| Destination host unreachable | No route/ARP failure | Check 4 |
| Transmission failed | Source address/interface issue | Checks 3/4 |

- Gateway ping failure → gateway-unreachability clue (Critical), **but blocked ICMP does not mean unreachable**. Correlate Get-NetNeighbor ARP entries (resolved entries indicate Layer 2 reachability) and internet probes; ping failure alone is not conclusive.
- **GuestOS evidence can positively confirm only in-instance causes**. Clear guest checks exclude local causes only; external drops leave no OS records. State "Suspected external OS factor; return to the original domain for verification", not a confirmed root cause.
- Internet failure requires firewall checks 3–5+7. "Some targets fail while others succeed" is a typical selective-WFP-filtering pattern; do not skip these checks.

### 7. TCP Port Ranges

netsh int ipv4/ipv6 show dynamicport and excludedportrange.

- Default dynamic range starts at 49152 with 16384 ports; count <10000 → range too small (Warning).
- Excluded ports >100 → excessive exclusions (Warning); critical ports such as 80/443/3389 excluded → system-reserved ports (Critical).

### 8. Proxy Configuration

Collect netsh winhttp show proxy, IE proxy registry settings, and HTTP_PROXY/HTTPS_PROXY/NO_PROXY environment variables (proxy variables only, with credentials redacted; allowlist exception).

> **SYSTEM-view blind spot**: Cloud Assistant runs as SYSTEM. HKCU and process environment variables reflect SYSTEM configuration, **not the affected user's proxy**. State this limitation; if needed, enumerate HKEY_USERS\\<user-SID> or ask the user to execute commands in their own session and return output.

- **Confirm a cause only when symptoms match (ping works but applications cannot access the internet) and the proxy is unreachable** (Warning). WinHTTP/IE differences and the presence of proxy environment variables alone are facts (Info), not anomalies on healthy instances.
- WinHTTP/IE/environment variables affect different applications. Specialized WSUS-server reachability investigation is outside coverage.

### 9. MTU and Offloading

Collect Get-NetIPInterface NlMtu, Get-NetAdapterAdvancedProperty RSS/Checksum/LSO/RSC + **Get-NetAdapterRss** (DisplayName matching misses localized labels; the dedicated cmdlet provides coverage).

- VPC interface MTU=1500 is normal; <1500 is a configuration deviation only (Info). MSS negotiates the smaller value during TCP handshake; **lowering MTU alone does not cause loss**. A large-packet black hole requires **packets exceeding path MTU with DF set and ICMP "need to frag" blocked** (Warning; some websites time out/large files are slow). Inconsistent MTUs across interfaces with cross-interface routing → path-MTU inconsistency clue (Warning).
- RSS disabled with a single core saturated by soft interrupts → multiqueue ineffective (Warning); unexpectedly disabled offload → configuration anomaly record (Info; possibly temporary troubleshooting).

### 10. Before/After Interface Counter Comparison

Collect interface Discards/Errors/bytes/packets + netstat -s. **Counters accumulate since boot; a single snapshot is not useful for attribution. Baseline → reproduce → collect again and compare deltas is mandatory**. State both timestamps and the interval; disclose if no reproduction window is available.

- Receive Discards/Errors delta >0 → inbound loss; investigate local inbound factors first. Transmit delta >0 → outbound direction; investigate local outbound factors first. Return to the original domain after excluding local causes.
- No interface delta but increasing TCP retransmissions → loss outside GuestOS; return to the original domain.

### 11. Deep Packet Capture (Fallback, Explicit User Confirmation Required)

This is a write operation outside the read-only allowlist, with performance overhead and large files. Dispatch separately after confirmation.

- BuildNumber ≥17763 (Server 2019+): pktmon start --capture → reproduce → stop → etl2pcap to pcapng.
- Older systems: netsh trace start capture=yes → stop produces .etl with **no built-in conversion** (Message Analyzer is retired). Explain that conversion requires a machine with pktmon or parsing with a recent Wireshark; do not promise in-instance pcap output.
- Focus analysis on the five-tuple: outbound without replies (outbound blocking), inbound without response (local filtering), retransmission patterns (path quality).

Root cause unconfirmed → [networking-firewall](networking-firewall.md).