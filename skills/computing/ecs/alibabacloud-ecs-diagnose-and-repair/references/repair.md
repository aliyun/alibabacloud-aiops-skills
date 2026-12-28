# Remediation Plans — Risks, Commands, and Rollback

Contents: Network 1.1–1.7; Performance 2.1–2.2; Disks 3.1–3.3; Lifecycle 4.1–4.2; System failures 5.1–5.2; Health 6.1–6.2.

## General Rules

By default, provide commands for the user to execute. If the user delegates execution, follow the [Write Operation Protocol](../SKILL.md#write-operation-protocol): present the exact command, impact, and rollback for each change separately and obtain confirmation, unless the pre-authorized test power-cycle exception applies. Cloud Assistant read-only consent does not authorize writes. Irreversible operations are user-executed only. Replace placeholders with verified values before copying and running; never concatenate arbitrary user input into shell commands.

- 🟢: Read-only verification; Cloud Assistant still requires session consent.
- 🟡: Recoverable configuration changes, charges, or exposure changes; save the original configuration first.
- 🔴: Service interruption or possible data loss; explain worst-case consequences, maintenance windows, and backups first. Do not describe an inverse operation as restoring lost data.
- Every cloud API command follows `cli-conventions.md`, reusing the session-id and version throughout the session. Read-only queries are in `cli-commands.md` / `collect-checklists.md`.

## Network Connectivity

### Scenario 1.1: Inbound Security Group Access Not Allowed / Intra-Group Isolation

Prerequisite: combine all relevant security groups and verify the source, protocol, ports, and effective rules. 🟡 New exposure: restrict SSH/RDP sources to the actual egress IP/32; prefer private access for databases and explain unrestricted Internet exposure for public Web services.

```bash
aliyun ecs authorize-security-group --region <region> --biz-region-id <region> \
  --security-group-id <sg-id> --ip-protocol <protocol> \
  --port-range <start-port>/<end-port> --source-cidr-ip <source-cidr> \
  --policy accept --priority <priority> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# Rollback: revoke only the exact newly added rule that did not previously exist
aliyun ecs revoke-security-group --region <region> --biz-region-id <region> \
  --security-group-id <sg-id> --ip-protocol <protocol> \
  --port-range <start-port>/<end-port> --source-cidr-ip <source-cidr> \
  --policy accept --priority <priority> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

For a single TCP/UDP port, use the same start/end value; for ICMP use `-1/-1`. Lower priority numbers take precedence; Drop wins at equal priority. These commands apply only to verified ordinary access-control configurations, not Drop rules created by the platform security team. Do not bypass security controls: neither delete these rules nor override them with higher-priority Accept rules. Verify official notices under [Security Checks](security-checks.md) and refer to the user/support for review.

Verification: recheck S1 inbound rules and test from the original source using the original protocol. When duplicating an existing rule, do not assume revocation is safe rollback; retain the pre-change snapshot and exact newly added rule.

### Scenario 1.2: Outbound Security Group Blocking

Prerequisite: an effective Drop, or a confirmed enterprise security group default deny with no allow rule. No outbound rules in an ordinary security group does not mean denial. 🟡 Allow only the actual destination protocol, ports, and subnet.

```bash
aliyun ecs authorize-security-group-egress --region <region> --biz-region-id <region> \
  --security-group-id <sg-id> --ip-protocol <protocol> \
  --port-range <start-port>/<end-port> --dest-cidr-ip <dest-cidr> \
  --policy accept --priority <priority> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# Rollback: revoke only the exact rule added in this session
aliyun ecs revoke-security-group-egress --region <region> --biz-region-id <region> \
  --security-group-id <sg-id> --ip-protocol <protocol> \
  --port-range <start-port>/<end-port> --dest-cidr-ip <dest-cidr> \
  --policy accept --priority <priority> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

Priority and rollback conditions follow 1.1. Verification: S1 outbound rules + retry the original destination from inside the instance.

### Scenario 1.3: Abnormal EIP Status / Association

🟡 Reuse N1 to check the associated resource, Status, and BusinessStatus. For explicit overdue-payment/lock evidence, direct the user to the console; if unassociated and public access is needed, follow 1.4. Do not directly disassociate an EIP attached to another resource; verify business impact. Missing fields or failed queries do not establish overdue payment. Rollback: undo only this session's association under 1.4; financial processing is irreversible and user-executed only. Verification: fresh N1 and access over the original path.

### Scenario 1.4: Missing Public Ingress / Egress

Prerequisite: the user confirms direct public access is needed and no usable NAT/SLB or other path exists. 🟡 EIPs incur charges and increase exposure; an instance with a nonempty `PublicIpAddress.IpAddress` cannot also bind an EIP. If an EIP already exists, do not allocate a new resource; verify its region, idle status, and association conditions.

```bash
# Provide only after the user confirms no usable EIP exists and allocation is needed
aliyun vpc allocate-eip-address --region <region> --biz-region-id <region> \
  --bandwidth <confirmed-mbps> --internet-charge-type PayByTraffic \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# Use the actual returned or user-provided AllocationId; confirm each command separately
aliyun vpc associate-eip-address --region <region> --biz-region-id <region> \
  --allocation-id <allocation-id> --instance-id <instance-id> --instance-type EcsInstance \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# Roll back association (interrupts this public access path)
aliyun vpc unassociate-eip-address --region <region> --biz-region-id <region> \
  --allocation-id <allocation-id> --instance-id <instance-id> --instance-type EcsInstance \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# Release only an EIP newly created here, now unassociated, that the user does not retain; never release a pre-existing EIP
aliyun vpc release-eip-address --region <region> --biz-region-id <region> \
  --allocation-id <allocation-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

Configuration rollback does not refund incurred charges. Verify N1/L1 and access using the original protocol. Management access can use private-network Workbench/a bastion/VPN; users can configure NAT SNAT for egress or SLB/DNAT for public services. Do not configure other products on their behalf.

### Scenario 1.5: Guest OS Firewall / Routing / DNS

See `cloud-assistant.md` for read-only checks. 🟡 Back up existing rules and network configuration and prepare a console fallback connection before remediation; change only verified interfaces, gateways, ports, and sources. Do not disable the entire firewall, guess the default gateway, or overwrite custom DNS still needed for private domains.

When Linux firewalld is confirmed applicable, the user can add an exact rich rule after verifying the actual zone, protocol, source, and port:

```bash
firewall-cmd --zone='<zone>' --add-rich-rule='rule family="ipv4" source address="<source-cidr>" port port="<port>" protocol="<protocol>" accept'
# Roll back only the rule added in this session
firewall-cmd --zone='<zone>' --remove-rich-rule='rule family="ipv4" source address="<source-cidr>" port port="<port>" protocol="<protocol>" accept'
```

This changes runtime configuration only, without automatic persistence; do not blindly remove an identical pre-existing rule. For Windows/iptables/routing/DNS, provide bounded changes appropriate to the actual management mechanism and restore original configuration for rollback. Do not execute if exact rollback cannot be established. Verify default DNS addresses against `100.100.2.136` / `100.100.2.138`. Test the original path and domain; restarting networking is not verification.

### Scenario 1.6: Service Stopped / Incorrect Listener / HTTP Backend Failure

🟡 Verify the actual service name, listening address, and logs. Prefer correcting the client target; change service configuration only with evidence of a configuration error, preserving the original. For SSH configuration, run `sshd -t` first and do not reload if it fails. Service restarts briefly interrupt connections/business; provide only for user execution:

```bash
systemctl restart '<service>'
```

If the service was stopped and is confirmed to need starting, provide `systemctl start '<service>'`; status rollback must restore its original state. Restart interruptions cannot be undone. Handle Windows RDP according to actual service configuration. HTTP 502/503 does not directly establish a stopped process. Verify listeners and the original business operation, not merely service active status.

### Scenario 1.7: SSH Username / Key / Authentication Configuration

🟡 Correct verified target-account permissions and configuration after backup; use the correct account/private key without displaying key contents. Do not blindly enable root or password login. Rollback: restore original configuration and permissions, then check syntax; do not make delegated changes without the original values.

🔴 Password resets must be performed by the user in the console to keep passwords out of chat and shell history. Follow console instructions for activation; if a reboot is needed, follow 4.2. Password resets and reboots cannot truly be rolled back and must not be executed on the user's behalf. Verify login with the correct account.

## Security Incident Handling Paths (Not Automated Remediation)

Base guidance on target, time, and action evidence from [Security Checks](security-checks.md), not just timeouts/403/high CPU:

- Anti-DDoS Basic blackholing: manual removal is unsupported; do not promise a recovery time. The user should monitor/contact support under product guidance. Verify capabilities of other protection products separately; do not generate generic blackhole-removal commands.
- Suspected WAF/Cloud Firewall false positives: retain matched rules, request/event IDs, times, and redacted evidence for the user's security administrator. Do not automatically allowlist, disable WAF/IPS, delete rules, or broaden access.
- Platform blocking/security locks: remediate, appeal, or open a ticket following official notices. Do not change IPs/ports to evade controls or use reboots/security group overrides to remove restrictions.
- Host intrusion clues: preserve necessary evidence for security personnel. Do not automatically isolate, kill processes, delete files, install agents, or upload dumps. Vulnerability/alert handling is outside this read-only authorization.

Report security-state changes separately from retesting the original business operation. Removing one restriction does not establish overall recovery. Subsequent configuration changes still follow the SKILL.md write protocol; confirmation does not make security-control bypass an acceptable remediation.

## Instance Performance

### Scenario 2.1: High CPU / Processes / Credits

🟢 See the performance domain and Cloud Assistant rules for diagnostic commands. 🟡 Verify workload, concurrency, and jobs before assessing specifications/credit modes and costs; back up and record configuration. Rollback restores original configuration, not incurred charges.

🔴 Provide `kill -TERM <pid>` only after the user confirms the PID, business impact, and graceful-exit method. Consider force termination only if ineffective and separately reconfirmed. Process termination may lose data and cannot be rolled back; it is user-executed only. High CPU alone is not grounds to recommend killing a process. Verify fresh samples and the original business operation.

### Scenario 2.2: Memory Pressure / OOM

🟡 Distinguish host-wide from container pressure and correct leaks, limits, kill-priority (`oom_score_adj`) or overcommit misconfiguration, or concurrency; assess capacity upgrades/costs and maintenance windows only for insufficient capacity. Configuration can be restored, but data loss and process exits caused by leaks cannot be undone. Do not blindly clear caches or disable protections; adding swap is allowed only under the exception below. Process termination follows 2.1. Verify available memory, fresh process/container samples, the original business operation, and OOM logs from a new interval.

Memory-driven read-IO pattern (performance domain step B6): relieve memory pressure first — reduce the resident working set/concurrency, correct leaks, or assess capacity. Read-IO saturation is expected to subside as pressure is relieved; do not make IO-pattern tuning or disk performance-tier upgrades the primary fix for this pattern. Swap may be recommended under the exception below once its gates hold; the confirmed B6 pattern qualifies without an OOM. **All remediation for this pattern is user-executed only**: provide commands, configuration guidance, and risk notes, but perform no changes — including working-set/concurrency adjustments, leak fixes, capacity operations, and swap configuration — even if asked to execute them. The agent's role ends at read-only verification: query read IOPS/latency falling together with available memory, and have the user retest the original business operation.

Swap recommendation exception — recommend configuring swap only when **both common gates** hold — (i) instance specification memory ≤ 8 GB (L1 `Memory` ≤ 8192 MB; the specification value, not guest-reported totals); (ii) no swap currently configured (`free -m` swap total 0) — **plus either trigger**: (a) confirmed host-wide (global) OOM, not cgroup OOM; or (b) the memory-driven read-IO pattern confirmed under performance domain step B6 (①③④ all verified), where swap lets anonymous pages move out so file pages stop being reclaimed and re-read; no OOM is required for (b). Then recommend configuration per [Configure the swap partition of a Linux instance](https://help.aliyun.com/zh/ecs/support/how-do-i-configure-the-swap-partition-of-a-linux-instance), user-executed only, with rollback stated first (`swapoff` the swap device/file, then remove the swap file and its fstab entry).

## Disks and Storage

### Scenario 3.1: Insufficient Space

🟡/🔴 Classify by data importance. Clean only exact targets the user confirms can be deleted, backing up required logs/business data first; do not provide whole-disk/wildcard deletion. Historical log/data cleanup is irreversible and user-executed only. For deleted-but-open files, first identify the owning workload; do not automatically kill processes.

Before expansion, verify the cloud disk, partition, file system, and backup. The user follows the applicable console expansion process and extends the guest layout. 🟡 Billing changes; 🔴 data/reboot risks. Cloud disks cannot simply be shrunk back, and a snapshot is not a lossless one-command rollback. Do not expand on the user's behalf. Verify `df` on the original path and actual writes, not just Size.

### Scenario 3.2: inode Exhaustion

🟡/🔴 Handle only identified small-file directories and correct generation/retention policies. Deletion is irreversible: back up first and do not clean on the user's behalf; do not format or blindly expand. Verify free inodes on the affected file system and file creation by the original application.

### Scenario 3.3: IO Bottleneck / File System Corruption

🟡 With target-disk report/metric evidence, first adjust IO patterns/concurrency, then assess disk performance tiers, instance bottlenecks, and costs. Roll back application settings to their original values; performance specification changes are not guaranteed reversible and must not be delegated.

🔴 For confirmed file system corruption, first recommend that the user snapshot the affected disk and complete a consistent backup, then use an appropriate rescue environment and file-system-specific procedure. Never repair or format a mounted file system directly. Repair/recovery may lose data: do not execute it or provide generic dangerous repair commands. Verify original writes and fresh metrics.

## Lifecycle Status

### Scenario 4.1: Stopped / Overdue Payment / Expired

With explicit financial/prepaid-expiration evidence, the user tops up/renews and verifies that restrictions are removed. If unlocked and authorized to start: 🟡 billing/business begins; act only on the user-specified instance.

For ordinary remediation, the normal stop shown below requires separate confirmation. Only a pre-authorized test power cycle that meets the `SKILL.md` protocol may proceed without another confirmation after fresh `Running` evidence.

```bash
aliyun ecs start-instance --region <region> \
  --instance-id <instance-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# Status rollback: stopping interrupts business and requires separate confirmation; incurred charges are not refunded
aliyun ecs stop-instance --region <region> \
  --instance-id <instance-id> --force-stop false \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

Verify the stop policy and rollback support before starting. Stopping again does not guarantee restoration of application state. For ordinary remediation, provide commands only when rollback cannot be guaranteed; verify L1/S2 and the original business operation. For a pre-authorized power cycle, verify only the requested ECS power states as specified in `SKILL.md`; if prerequisites are unverified, report the blocker without writing.

### Scenario 4.2: Normal Reboot

🔴 Explain the maintenance window, fallback connection, backups, and business interruption first. There is no true rollback; provide only for user execution, never execute on their behalf:

```bash
aliyun ecs reboot-instance --region <region> \
  --instance-id <instance-id> --force-stop false \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

Verify fresh status, health, and the original business operation. A failed normal reboot must not automatically escalate to a forced reboot.

## Crashes and System Failures

### Scenario 5.1: Forced Reboot Required

🔴 Provide only if a normal reboot cannot complete and the user confirms force mode. Equivalent to power loss: unwritten data may be lost and file systems corrupted. Irreversible and user-executed only:

```bash
aliyun ecs reboot-instance --region <region> \
  --instance-id <instance-id> --force-stop true \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

Verify fresh L1/S4, necessary screenshots/logs, and user business retesting, not merely Ok.

### Scenario 5.2: Underlying Hardware Failure / System Event

🟢 Do not proactively change anything. Quote only explicit event/report evidence verbatim. If business is currently normal, high-risk remediation is unnecessary. For persistent/recurring anomalies, recommend contacting support with the event, instance, region, and times. Do not migrate on the user's behalf; no change means no rollback. Recommend system-event notifications and multi-zone disaster recovery.

## Instance Health Status

### Scenario 6.1: Impaired

🟢 Report the health value and API-provided explanation verbatim; without a cause, follow the health domain's pending-verification wording. Recommend observation if there is no current business impact, or support for persistent impairment/business impact. Do not start/stop/migrate solely to change the health value; no change means no rollback.

### Scenario 6.2: Other Health Values / No Data

🟢 Explain Ok, Initializing, InsufficientData, NotApplicable, or unavailable data under the health domain. Do not claim recovery without an abnormal-to-normal transition observed in this session, or invent a cause. No state change means no rollback.
