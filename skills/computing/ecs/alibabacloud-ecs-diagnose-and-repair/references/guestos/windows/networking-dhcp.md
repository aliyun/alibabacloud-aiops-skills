# Windows DHCP Evidence Collection (networking-dhcp)

Windows subdocument for network-connectivity; see [_index.md](_index.md) for execution rules. Assemble allowlisted read-only commands per check; do not execute release/renew.

Symptom entry: no IP/169.254 → checks 1–4; frequent IP changes/renewal failure → checks 3/4; some interfaces lack IPs → checks 2/5; suspected firewall blocking of DHCP → [networking-firewall](networking-firewall.md) (UDP 67/68).

## Checks and Assessment

### 1. DHCP Client Service

Check Dhcp service running status and startup type.

- Not running → DHCP Client service not running (Critical); StartType=Disabled → service disabled (Critical).

### 2. Interface DHCP Configuration

Check DHCP enablement on connected interfaces (Get-NetIPInterface or ipconfig /all).

- Interface DHCP=Disabled with static configuration → static configuration may be intentional (Warning; compare with user expectations); **subsequent lease assessments do not apply to static interfaces**.
- All active interfaces are static but the user expects DHCP → DHCP disabled on all interfaces (Critical).

### 3. Leases and APIPA

Check IPv4 addresses and SuffixOrigin, plus DHCPServer/lease times/gateway from Win32_NetworkAdapterConfiguration (**assess only DHCP-enabled interfaces**).

- 169.254.x.x (SuffixOrigin=Link) → DHCP acquisition failed, APIPA assigned (Critical).
- Empty/invalid DHCPServer on a DHCP interface → no lease obtained (Critical); expired lease → renewal failure (Warning).
- IP present but no default gateway → DHCP did not provide a gateway (Warning).
- APIPA with a healthy service → [networking-firewall](networking-firewall.md) to verify UDP 67/68.

### 4. DHCP Client Event Logs

Check recent events in both Microsoft-Windows-Dhcp-Client/**Admin and Operational** channels (at most 30 each, narrowed to the incident window; missing coverage means Pending verification).

- Frequent 1001 → no address obtained (Critical), possibly unreachable server or exhausted address pool; distinguish with check 6. 1002 → renewal rejected (Warning); 1003 → **lease renewal failure with an error code** (Warning; classify by code, not "internal service error").
- Many failures in a short interval → infrastructure issue clue; failures only at specific times → intermittent issue clue.

### 5. Interface Link State

Check Get-NetAdapter Status/MediaConnectionState/link speed.

- Status=Disabled → interface disabled (Critical); MediaConnectionState=Disconnected → physical link disconnected (Critical).
- Driver-level investigation (error codes/signatures) is outside coverage; record device-state evidence and recommend a support ticket.

### 6. DHCP Server Connectivity

The server address **must come from check 3's DHCPServer field**; never guess it. Use raw `ping -n 2 -w 2000 <DHCPServer>` (retain complete output; do not use Test-Connection, whose object output loses localized failure messages). Also inspect ipconfig /all Autoconfiguration/DHCP Enabled/lease times.

- No DHCP server record → no successful lease acquisition recorded (Critical).
- Failed ping → server-unreachability clue (Critical); **ping failure alone does not prove UDP 67/68 is unavailable**. Correlate check 4 and firewall evidence.
- Reachable server but still no IP → possible external OS factors (address-pool exhaustion, MAC filtering); return to the original domain without platform investigation here.

Root cause unconfirmed → [networking-tcpip](networking-tcpip.md) (static IP/routes).