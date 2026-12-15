# RDP Service Evidence Collection (rdp-service)

Windows subdocument for network-connectivity; see [_index.md](_index.md) for execution rules. Assemble allowlisted read-only commands per check.

Symptom entry: connection refused → checks 1/2; "Remote Desktop is disabled" → check 3; immediate disconnection/port conflict → check 2; device mapping failure → check 4; connection timeout → first check inbound rules in [networking-firewall](networking-firewall.md). Recognize equivalent localized messages.

## Checks and Assessment

### 1. TermService and Dependencies

Collect running status and startup type for TermService and its dependencies.

- Service stopped → TermService stopped (Critical); StartType=Disabled → TermService disabled (Critical).
- Dependency (e.g., RpcSs) not running → dependency-service anomaly (Critical).

### 2. WinStation Listeners and Ports

**Enumerate all WinStations subkeys except Console; never query only RDP-Tcp.** Output the total Station count; 0/1 warrants checking for lost or omitted configuration. Collect each Station's PortNumber/fEnableWinStation/WdName/MaxInstanceCount, per-port listeners and owning processes (Get-NetTCPConnection must tolerate no listener and handle failures per station), qwinsta session states (check $LASTEXITCODE), registry ACLs, and RCM events (Id=261,1035,1036, -MaxEvents 20).

- No WinStation → missing listener configuration (Critical).
- fEnableWinStation=0 → Station disabled (Critical; state Station and value); **not configured (null) means enabled by default and is normal**.
- No rdp-tcp session with State=Listen → listener not running (Critical).
- No listener on a configured port → port not listening (Critical; state Station/port); occupied by a non-TermService process → port occupied (Critical; state process). **Reverse lookup of a shared svchost PID always includes TermService; this is a candidate, not proof**. Correlate listening address/port.
- Multiple stations configured for one port → port conflict causing mstsc to close immediately (Critical; only one can bind). Third-party override of RDP-Tcp WdName with reported immediate closure → third-party driver override (Warning).
- All stations use nonstandard ports → listener port changed (Info; client must specify the port; elevate to Warning only for reported connection failure). 3389 listening but no Station configured for 3389 → residual listener/configuration mismatch (Warning).
- WdName neither contains Microsoft nor equals RDPWD → third-party remote component (Warning; possible standard-RDP conflict).
- Low MaxInstanceCount (1/2) → concurrent connections limited (Info; elevate to Warning only for multi-user connection failures); unset or 0xFFFFFFFF is normal.
- BUILTIN\Users (SID S-1-5-32-545; match ACL identities by SID using IdentityReference.Translate) lacks explicit ReadKey → Pending verification first (effective permissions via other groups are not included). Report abnormal registry read permissions (Warning) only after confirming no effective read access.
- Events 1035/1036 → **listener protocol-stack failure (commonly port occupation)** (Warning); correlate Station/port causes. **261 is informational: "Listener received a connection", proving listener operation, not a fault**. Assess unlisted IDs using Message; do not presume semantics.
- Normal port listeners but connection still fails → [networking-firewall](networking-firewall.md) for inbound rules.

### 3. RDP Enablement and Group Policy

Collect local fDenyTSConnections and Group Policy overrides (Terminal Services key).

- fDenyTSConnections=1 → RDP disabled (Critical); Group Policy=1 or conflicts with local settings → Group Policy disables/overrides local configuration (Critical; Group Policy takes precedence).
- SecurityLayer/UserAuthentication/MaxInstanceCount set by policy → record values; **only abnormal values support causes** (SecurityLayer=0 native security layer, UserAuthentication incompatible with client capabilities, MaxInstanceCount too low). Recommended values (SecurityLayer=2/UserAuthentication=1) are facts only (Info).
- fDisableCdm/fDisableClip set → feature restriction (Info, not a connectivity issue).
- Group Policy settings overwrite local changes at the next refresh; address them at the policy source.

### 4. UMBus Devices

Collect status for UMBus and Remote Desktop-related devices.

- Abnormal device status → device mapping may fail (Warning), while the connection itself may work.

Root cause unconfirmed → [rdp-auth](rdp-auth.md) for authentication evidence; dependency anomalies involving network services → [networking-tcpip](networking-tcpip.md).