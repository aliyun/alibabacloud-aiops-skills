# Windows DNS Evidence Collection (networking-dns)

Windows subdocument for network-connectivity; see [_index.md](_index.md) for execution rules. Assemble allowlisted read-only commands per check. This file is the authoritative Windows DNS check reference. Query only verified DNS servers permitted to receive the domain; never arbitrarily send private names to public DNS.

Symptom entry: all domains fail → checks 1/2/5; one domain fails/resolves to an incorrect IP → checks 4/3/5; private short-name resolution fails → check 6.

## Checks and Assessment

### 1. DNS Client Service

Check Dnscache service status and startup type.

- Not running → DNS Client service stopped (Warning): resolution can still work, but cache and hosts acceleration are unavailable; Disabled → service disabled (Warning).

### 2. DNS Server Configuration

Check IPv4 DNS server addresses on each interface (Get-DnsClientServerAddress).

- No DNS configured → no DNS server configured (Critical); missing DHCP assignment → [networking-dhcp](networking-dhcp.md); missing static configuration → [networking-tcpip](networking-tcpip.md).
- Typical VPC configuration uses 100.100.2.136/138; **other addresses are not inherently wrong**. Assess an unsuitable configuration only when VPC policy blocks the public DNS (Warning); compare with user expectations.

### 3. DNS Cache

Check cached records (Get-DnsClientCache, at most 100 records; reaching the limit means possible truncation. Narrow to the affected domain; incomplete cache output cannot exclude faults).

- Many failed records → persistent resolution-failure clue (Warning).
- **Negative cache hit** (negative-response status such as Status=9003): many negative records for a domain → failed queries cached (Warning). This is negative caching, **not "cache poisoning"**.
- Signs of effective hosts entries: TimeToLive=0 and Section=Answer. Configured hosts entries without corresponding cache records → hosts not effective or incorrectly formatted (Warning).

### 4. hosts File

Check non-comment lines and ACLs of %SystemRoot%\System32\drivers\etc\hosts.

- Common domains mapped to 127.0.0.1/0.0.0.0, etc. → hosts blocking resolution (Critical); malicious redirection → hosts tampering (Critical).
- Syntax errors (missing spaces/invalid IP format) → formatting error (Warning); for duplicate domains, only the first entry takes effect (Info).
- Writable by ordinary users → inappropriate permissions (Warning); writable only by Administrators/SYSTEM is normal.

### 5. Resolution Tests

Use Resolve-DnsName/nslookup for the fixed comparison domain (www.aliyun.com) and the failing domain. Query a specific comparison DNS only after verifying it may receive that domain.

- Comparison succeeds but failing domain does not → partial domain failure (Warning); all fail → DNS completely unavailable (Critical). Record timeout/NXDOMAIN/SERVFAIL and actual records separately.
- Incorrect resolved IP → cache-poisoning or hijacking clue (Critical); **private addresses/different results may be normal split DNS/CDN behavior**. Compare with user expectations.
- A particular DNS fails → unsuitable configuration (Warning); different results across servers (Info). **No DNS ping response does not mean UDP/TCP 53 is unavailable**. IP connectivity works but all DNS fails → [networking-firewall](networking-firewall.md) to verify port 53 rules.

### 6. DNS Suffixes and NRPT

Check global/interface suffix search lists and NRPT policies.

- No suffix configured → short names cannot be completed (Warning); invalid domains in the list → resolution delay (Warning).
- NRPT blocking specific domains (Warning); pointing to unreachable DNS (Critical). Common in domain/DirectAccess/VPN environments.