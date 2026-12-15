# Windows GuestOS Evidence Collection — Index

This directory contains Windows subdocuments for the 🔍 investigation steps in domain documents; it is **not a new routable domain**. Issue scoping remains exclusively in `../../routers.md`, and domain branching and root-cause convergence remain in `../../domains/<domain_id>.md`. Execute only checks selected by the original branch, then return to that step.

## Execution Rules

- This directory covers guest OS evidence only. Return external factors to the original domain without investigating them here.
- The target must be identified by L1 with `OSType=windows`. Reuse [Cloud Assistant](../../cloud-assistant.md) session consent, per-instance probes, and `RunPowerShellScript`. Do not guess the OS; verify OS, consent, and evidence separately for each instance.
- Reuse verified original-branch parameters; ask only for missing inputs for the current check. Reuse evidence for the same object, direction, and time window.
- General input safety rules are in [Cloud Assistant](../../cloud-assistant.md). Windows-specific constraints: account/service names allow only letters, digits, and `_-.@\$`; paths must be verified absolute paths in single quotes; ports must be integers from 1–65535. Replace `<…>` placeholders; prohibit newlines, quotes, backticks, semicolons, and expression injection.
- **Collection method**: for all 13 topics, assemble read-only commands within the [Cloud Assistant](../../cloud-assistant.md) allowlist according to each check. Critical constraints (SID matching, language-independent parsing, export switches, budgets, etc.) are specified per check. Review risks of commands outside the allowlist and provide them only for user execution under the write-operation protocol.
- **Collection discipline**: each invocation timeout must be ≤60 seconds. Enumeration/event queries require budgets (row limits, time windows, size gates); reaching a limit means possible truncation, and incomplete output cannot exclude faults. Use `$LASTEXITCODE` for cmd-tool errors; suppress progress streams during remote execution. Use raw `ping -n 2 -w 2000` with complete output for connectivity probes; Test-Connection is prohibited. Do not execute Set/Remove/Restart/Stop/New or other changes, or read passwords, private keys, or secrets in environment variables (except redacted proxy-variable reads).
- **Compatibility**: collection commands require PowerShell 3 (Server 2012+) at minimum. 2008 R2/PSv2 is best effort; missing cmdlets mean Not checked, without automatic tool installation.
- Missing tools, insufficient permissions, logs outside the incident window, and empty/truncated output mean Not checked or Pending verification. Retain command errors; a successful final command does not erase earlier failures.
- If Cloud Assistant is unavailable or consent is declined, provide relevant commands for user execution and redacted output. This does not establish a system crash or complete network outage.

## Standard Output

Return to the original domain: **root-cause list (English root-cause name / severity / evidence / explanation) + evidence summary and sample time + check status (Abnormal / No issues found / Pending verification / Not checked / Not applicable) + gaps and next steps**. Use English severity names consistently: Critical / Warning / Info. Current normality does not prove historical normality; no guest anomaly does not exclude platform or path causes.

## Domain → Topic Routing Table

| Domain | Topic | Scenarios |
|---|---|---|
| network-connectivity | [rdp-service](rdp-service.md) | TermService, WinStation listeners, RDP enablement policies, UMBus |
| network-connectivity | [rdp-auth](rdp-auth.md) | CredSSP, account lockout, remote logon rights, security layer, incorrect-password auditing, ForceGuest, password expiration, built-in Administrator |
| network-connectivity | [rdp-certificate](rdp-certificate.md) | RDP certificate source/validity, MachineKeys private-key permissions, system-disk root-directory permissions |
| network-connectivity | [vnc-login-failed](vnc-login-failed.md) | VNC black/white screen and disconnection (memory-exhaustion rendering failure / GPU/bare-metal display drivers) |
| network-connectivity | [networking-firewall](networking-firewall.md) | Firewall service, profiles, inbound/outbound rules, GPO merging, WFP drop attribution |
| network-connectivity | [networking-dns](networking-dns.md) | DNS Client, server configuration, cache, hosts, resolution tests, NRPT/suffixes |
| network-connectivity | [networking-dhcp](networking-dhcp.md) | DHCP Client, leases, APIPA, interface links |
| network-connectivity | [networking-tcpip](networking-tcpip.md) | Interfaces, protocol bindings, IP/routes/source selection, proxy, MTU, port ranges, packet-loss direction |
| performance-issue | [performance-slow](performance-slow.md) | CPU/memory/handles, page file, hardware reservation, Hyper-Threading, BCD limits, power plans, filter drivers |
| disk-storage | [storage-disk](storage-disk.md) | Disk status/dual-view differences, partition tables, mounts, volume capacity and cluster size, file-system health |
| instance-down | [system-crash](system-crash.md) | BugCheck blue-screen events, Crash Dump configuration, dump metadata |
| instance-down | [desktop-shell](desktop-shell.md) | Login Shell, Explorer, Console sessions (no desktop after login/normal display but unresponsive) |
| instance-status | [cloud-vminit](cloud-vminit.md) | vminit service/initialization logs/user-data execution failures |

## Uncovered Scenarios (State the Gap, Direction, and Support-Ticket Recommendation; Do Not Invent Topic Files)

RDP licensing (RDS licenses), metadata/NTP/KMS/WSUS provisioning, VirtIO driver packages and general device drivers, storage controllers/driver stacks, IFEO/malware forensics, stuck shutdown/slow startup, global health baselines, and specialized Windows configuration tasks (see routers.md boundaries).