# Scenario Router

This file is the sole entry point for Phase 1, "Issue Scoping", with three responsibilities:

1. **Match domains** — Map the issue to one or more of 6 domains, without selecting subscenarios yet.
2. **Initial collection** — After matching, query in parallel according to `collect-checklists.md` to obtain most parameters automatically.
3. **Clarify gaps** — Ask only for information that commands cannot retrieve and only the user knows.

**Phase 1 completion: domain identified + initial collection performed + user-provided information complete.**

> **Granularity:** This file scopes issues only to domains. Subscenarios (timeout / refusal / authentication / DNS, etc.) are selected under "Symptom Routing" in `domains/<domain_id>.md`.

---

## Common Parameters

| Parameter | Format | Example | Source |
|------|------|------|------|
| Instance ID | Starts with `i-` | `i-bp1abc123def` | **MUST come from the user** (disk performance may use disk ID `d-xxx` instead) |
| Region | Region ID or region name | `cn-hangzhou` / Hangzhou | Use the supplied region; otherwise locate the exact instance through Resource Center once the diagnostic request is clear. Regional fallback requires consent after a successful Resource Center miss. |

Common region-name mappings: Hangzhou `cn-hangzhou`, Shanghai `cn-shanghai`, Beijing `cn-beijing`, Shenzhen `cn-shenzhen`, Zhangjiakou `cn-zhangjiakou`, Ulanqab `cn-wulanchabu`, Chengdu `cn-chengdu`, Qingdao `cn-qingdao`, Guangzhou `cn-guangzhou`, Hong Kong `cn-hongkong`, Singapore `ap-southeast-1`. Recognize localized equivalents. If a supplied region name cannot be mapped unambiguously, ask what it means; do not override it with a cross-region lookup.

---

## Security Symptom Routing

Security checks are not a new domain. Perform conditional checks under [security-checks.md](security-checks.md):

| Symptom | Original domain / supplementary check |
|------|-----------------|
| Public-network timeout, DDoS, blackholing, scrubbing, public packet loss | network-connectivity / DDoS status and events for the actual public IP |
| Website blocked, WAF interception, 403/CAPTCHA | network-connectivity / Verify WAF path or platform controls; status codes are not root causes |
| Outbound or cross-VPC traffic blocked by Cloud Firewall | network-connectivity / Relevant boundary policy and matching evidence |
| Security lock, control-imposed shutdown | instance-status / Platform security controls; port/URL-only blocking remains in the network domain |
| Cryptomining/intrusion alert with high CPU or slowness | performance-issue / Associated Security Center alerts; in-depth malware forensics is out of scope |

Follow SKILL.md for missing identifiers and region resolution; security symptoms do not create an identification exception. Standalone security-product administration remains out of scope; read-only checks of paths associated with this ECS incident may use the security reference.

## Shared Initial-Collection Rules

- **Validate with `describe-instances` before domain checks.** If the region is missing, first resolve it under SKILL.md "Instance Identification". `describe-instance-status`, `describe-instances-full-status`, and instance-domain `describe-disks` checks do not establish instance identity and must not retry failed validation.
- After identification succeeds, execute remaining commands for the matched domain in `collect-checklists.md` **in parallel** where gates and dependencies permit. For compound issues, take the union and query shared items once.
- Establish the time window before initial collection (SKILL.md "Time Window").
- Failure, empty results, or incomplete pagination means "not checked", not normal. Follow the decision table in `cli-conventions.md` §4.1 for permission failures.
- The system-events API has no time parameters; filter locally using returned event timestamps.

---

## Quick Matching Table

> **Any** matching condition gives a preliminary match. Exclusions resolve ambiguity for the same symptom; they do not exclude other symptoms explicitly reported at the same time. Precise health-status signals take precedence over vague status descriptions. Recognize semantically equivalent symptoms in other languages.
>
> Vague "ECS status is abnormal" or context-free "stuck starting" is **ambiguous**: ask for the specific status before any business API calls.
>
> **`domain_id` is the unique domain identifier**, used by domain filenames, `collect-checklists.md` sections, and `repair.md`.

### Domain 1: Network Connectivity

| | |
|---|---|
| **domain_id** | `network-connectivity` |
| **Matching conditions** | "cannot connect" / "cannot log in" / "SSH" / "Remote Desktop" / "RDP" / "3389" / "Workbench" / "timeout" / "port unreachable" / "public network unavailable" / "Connection refused" / "Permission denied" / "incorrect password" / "invalid key" / "publickey" / "website inaccessible" / "HTTP unresponsive" / "port 80 unreachable" / "port 443 unreachable" / "service unavailable" / "service down" / "process disappeared" / "502" / "503" / "cannot access the Internet" / "ping fails" / "curl timeout" / "instances cannot communicate" / "private network unavailable" / "between VPCs" / "packet loss" / "high latency" / "network jitter" / "DNS" / "resolution failure" / "domain name cannot be resolved"; Windows: "CredSSP" / "authentication error" / "account locked out" / "remote logon rights" / "RDP certificate warning" / "VNC black screen" / "VNC white screen" / "169.254" / "APIPA" / "automatic IP assignment failed" / "SSH timeout" / "RDP failure" |
| **Exclusions** | Instance slowness, high CPU/memory (Domain 2); explicitly non-Running, locked, overdue, or start/stop failure (Domain 4); crash/blue screen/system-wide unresponsiveness (Domain 5); explicit health-status signals (Domain 6); application business-logic errors are out of scope |
| **Initial collection** | `collect-checklists.md` §1: identify instance, every security group's rules (required), instance status, system events, EIP, instance monitoring |
| **User-provided information** | Complete error/symptom; source (public/private network, actual egress IP or peer instance) and target (address/domain, port/protocol). Ask for branch-specific gaps: SSH username/authentication, service/listening port, latency/loss direction, failing DNS name. Do not ask unrelated branch parameters. |
| **Optional information** | Connection method (SSH client / Workbench / RDP), recent security-group/system changes, upstream NAT/SLB/CDN, traceroute/mtr, nslookup/dig output |
| **Internal branches** | Port unreachable/timeout; connection refused/service unresponsive; SSH/RDP authentication failure; outbound Internet failure; instance-to-instance failure; latency/loss; DNS; DHCP (Windows) |
| **Additional evidence** | Cloud Assistant read-only probes (listeners, firewall, sshd configuration, DNS); route Windows via `guestos/windows/_index.md` to RDP/firewall/DNS/DHCP/TCP-IP topics; console screenshot when screen evidence is needed |
| **Reference** | `domains/network-connectivity.md` |

### Domain 2: Instance Performance Issues

| | |
|---|---|
| **domain_id** | `performance-issue` |
| **Matching conditions** | "high CPU" / "CPU 100%" / "high load" / "high memory" / "insufficient memory" / "OOM" / "killed" / "lag" / "slow" / "slow response" / "high latency" (the instance itself) / "unresponsive" (logon still possible) |
| **Exclusions** | Network latency/loss (Domain 1); disk space/inodes/IO (Domain 3) |
| **Initial collection** | `collect-checklists.md` §2: identify instance, CMS `CPUUtilization` (required), CMS `memory_usedutilization` (required when memory is involved), instance monitoring |
| **User-provided information** | Duration (persistently high / sudden spike), what is slow (commands / pages / everything) |
| **Optional information** | High-CPU or killed process names, OOM log excerpts |
| **Internal branches** | Excessive CPU; excessive memory/OOM; overall slow response |
| **Additional evidence** | Cloud Assistant read-only scripts (`top`, `ps`, `free`, `dmesg`); CPU credits for burstable instances |
| **Reference** | `domains/performance-issue.md` |

### Domain 3: Disk/Storage Issues

| | |
|---|---|
| **domain_id** | `disk-storage` |
| **Matching conditions** | Space: "disk full" / "insufficient space" / "No space left" / "cannot write" / "inode" / "cannot create files although disk is not full" / "storage exhausted"; IO: "high IO" / "iowait" / "slow disk" / "IO latency" / "insufficient IOPS" / "throughput bottleneck" / "IO hang" / "disk IO slow" / "disk performance"; Windows: "disk invisible" / "disk offline" / "partition lost" / "volume inaccessible" / "file system corruption" / "capacity unchanged after expansion" |
| **Exclusions** | Overall instance slowness with normal disk metrics (Domain 2) |
| **Initial collection** | `collect-checklists.md` §3: space → identify instance, CMS `diskusage_utilization` (required), disk list, Cloud Assistant `df`/`du` (required); IO → identify instance, disk list, EBS performance diagnosis (required), disk monitoring |
| **User-provided information** | Full error, affected path/drive, and time; space/inode/file-system state needs guest OS evidence, not cloud-disk capacity alone |
| **Optional information** | Known full partition, `df -h` / `df -i` / `iostat` output, disk ID |
| **Internal branches** | Disk space full; inode exhaustion; disk IO performance; Windows disk/partition issues |
| **Additional evidence** | Cloud Assistant read-only scripts; if the EBS plugin is unavailable, use fallbacks in `ebs-disk-performance-diagnose-design.md` |
| **Reference** | `domains/disk-storage.md` |

> Distinguish space from IO: "full / cannot write / insufficient space" → space; "IO performance / latency / IOPS or throughput limit" → IO.

### Domain 4: Instance Lifecycle Status

| | |
|---|---|
| **domain_id** | `instance-status` |
| **Matching conditions** | "instance stopped" / `Stopped` / "automatic shutdown" / "locked" / "overdue payment" / "expired" / "released" / "system event" / "scheduled maintenance" / "migration notice" / "start failed" / "stop failed" / "cannot shut down" / "reboot failed" / "rebooted" / "unexpected reboot" / explicit `Status=Starting` or a stuck boot; Windows: "password reset not applied" / "expansion not applied" / "user-data not executed" / "restart" |
| **Exclusions** | Running with service/connection issues (Domain 1); crash/blue screen/hang (Domain 5); health `Initializing` or `Impaired` (Domain 6); clarify vague "abnormal status" first; for context-free "stuck starting", distinguish lifecycle `Status=Starting` from health `HealthStatus=Initializing` |
| **Initial collection** | `collect-checklists.md` §4: identify instance, system events (required, all cycle states), ActionTrail |
| **User-provided information** | Whether anyone operated the instance before stopping/start-stop failure; obtain the failed operation time or RequestId if possible |
| **Optional information** | Whether auto-renewal is enabled |
| **Internal branches** | Unexpected stop; locked; expired; system-event impact; start/stop failure; Windows shutdown/boot issues; Windows initialization not applied |
| **Additional evidence** | Self-service diagnostic report; audit `ErrorCode` for the failed start/stop operation |
| **Reference** | `domains/instance-status.md` |

> "The instance rebooted by itself" may also belong to Domain 5: if the user asks only whether/why it rebooted, use Domain 4; with blue screen, unresponsiveness, or lost connectivity, use Domain 5. If both are explicit, handle as a compound issue.

### Domain 5: Instance Down and System Failures

| | |
|---|---|
| **domain_id** | `instance-down` |
| **Matching conditions** | "instance down" / "blue screen" / "black screen" / "hang" / "frozen" / "unresponsive" / "unreachable" / "system crash" / "unexpected outage" / "unexpected reboot" / "underlying hardware failure"; Windows: "BSOD" / "BugCheck" / "dump" / "no desktop after logon" / "kernel panic" / "unresponsive" (cannot log in) |
| **Exclusions** | Explicit `Stopped`, locked, overdue, expired, start/stop failure, or `Status=Starting` (Domain 4); health signals (Domain 6); logon possible with only high CPU/memory (Domain 2); SSH/RDP unavailable but system otherwise normal (Domain 1) |
| **Initial collection** | `collect-checklists.md` §5: identify instance, full status including health, system events (required), console screenshot/output, instance monitoring, self-service diagnostic report |
| **User-provided information** | Symptoms and approximate incident time; default to the last 24 hours if unclear |
| **Optional information** | System-event notifications, periodic workload patterns, recent changes |
| **Internal branches** | Instance unresponsive; OS crash/blue screen; unexpected reboot |
| **Additional evidence** | ActionTrail for operator-initiated reboots; Cloud Assistant read-only scripts for logs after recovery; Windows system-crash / desktop-shell under `guestos/windows/` |
| **Reference** | `domains/instance-down.md` |

### Domain 6: Instance Health Status

| | |
|---|---|
| **domain_id** | `instance-health-status` |
| **Matching conditions** | Explicit current/historical health query / "abnormal health status" / `Impaired` or its localized equivalent / `Ok`, `Initializing`, `InsufficientData`, `NotApplicable` in a health context / `healthStatus=Impaired` (case-insensitive; spaces around `=` allowed) / "health status" / "health check" |
| **Exclusions** | Explicit `Stopped`, locked, overdue, expired, start/stop failure, or `Status=Starting` (Domain 4); crash/blue screen/unresponsive/unreachable without health signals (Domain 5); clarify vague "abnormal status" first |
| **Initial collection** | `collect-checklists.md` §6: identify instance, full status (required), system events |
| **User-provided information** | Approximate time for historical queries; not required for current-only queries |
| **Optional information** | Concurrent lost connectivity, blue screen, or unexpected reboot |
| **Internal branches** | Current health; historical health; Impaired cause; non-Impaired explanation |
| **Additional evidence** | Self-service diagnostic report; console screenshot if Impaired and unreachable; for Windows guest OS investigation, select read-only topics by symptom in `guestos/windows/_index.md` |
| **Reference** | `domains/instance-health-status.md` |

---

## Fallback Decision Tree

> If the table cannot match directly, ask questions to narrow to a domain. Ask for the exact instance ID if it is missing, but do not require a region before the normal location flow. Make no cloud calls while the domain or ID is ambiguous.

### Clarification Template

> "To investigate, please confirm:
> 1. Instance ID (e.g., i-xxxxx), if not already provided.
> 2. Main issue: network/service access (SSH/RDP/website/public/private network/DNS), instance slowness, disk problems, stopped instance or start/stop failure, crash/blue screen, or abnormal health status?
> 3. The complete error message or specific symptoms."

### Domain Classification

```
SSH/RDP/authentication / website/service access / public/private connectivity / latency/loss / DNS / Windows lockout / 169.254 → network-connectivity
Instance slowness / high CPU / high memory / OOM → performance-issue
Disk full / inodes / high IO / insufficient IOPS / Windows offline disk / missing partition → disk-storage
Stopped / locked / expired / system events / start-stop failure / reboot records / Status=Starting / Windows initialization → instance-status
Crash / blue screen / unresponsive / unreachable / unexpected reboot / no desktop after logon → instance-down
Health query / Impaired / Initializing → instance-health-status
```

> If classification remains unclear, ask for the complete error or concrete symptoms and choose the best-fitting domain. Clarify vague "ECS status abnormal"; for "stuck starting", ask whether the console shows lifecycle `Status=Starting` or health `HealthStatus=Initializing`. If still unclassifiable, follow the scope boundaries below.

---

## Boundaries: Out of Scope

For the following, explain the boundary and suggest possible directions:

- Billing / costs
- RAM permission configuration unrelated to a fault
- Image creation / snapshot administration
- Resizing / cross-region migration
- Standalone non-ECS issues (RDS, SLB, OSS, etc.); related security products may be checked read-only under security-checks.md, not administered
- Application business-logic errors inside the OS
- Specialized Windows configuration (Windows Update, activation, time synchronization, Group Policy, scheduled tasks, printing, domain authentication, SMB, BitLocker, VSS, user profiles, WinRM/WMI, CBS component installation, .NET/MSI/COM, non-RDP TLS chains) and in-session RDP disconnections
- Specialized Windows evidence: RDS licensing, metadata/NTP/KMS/WSUS assignment, VirtIO/general drivers, storage-controller/driver stacks, IFEO/malware forensics, stuck shutdown/slow boot, global health baselines. Explain the gap, suggest directions and a support ticket.
- Non-standard ECS (hybrid-cloud / third-party managed servers) absent from `describe-instances`; follow the empty-result protocol
