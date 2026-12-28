# Initial Collection Checklists

After matching a domain, perform initial queries using this file. Interpretation of each domain's "Available Information" is in `domains/<domain_id>.md`.

**Execution rules**

1. **Identify first, then evaluate permission gates.** Run `L1` separately first. After success, independent required checks may run together as **independent tool calls**, each executing and evaluating one cloud API command. Optional/dependent checks wait for preceding required gates. Stop unsent requests after denial; record only independent parallel requests actually sent before denial returned, per `cli-conventions.md` §4.1. Command blocks below are collections of individual templates, not whole-shell scripts.
2. **Union for compound issues.** Merge matched domain checklists for the same instance and execute shared commands once. Newly added domains collect only missing items.
3. **Required / optional.** Required checks are mandatory for the scenario and automated evaluations; permission failure terminates under `cli-conventions.md` §4.1 pending authorization. Mark failed optional checks "not checked" and continue.
4. **Conditional checks.** Execute only when the stated condition holds. A non-applicable condition is not an unchecked item.
5. **No repeats.** Reuse initial results in later steps rather than querying the same parameters again.

Resolve `<region>`, `<instance-id>`, `<start>`/`<end>` (ISO8601 UTC, seconds 00), and `<start-ms>`/`<end-ms>` (milliseconds) under SKILL.md "Time Window".

---

## Command Library

### L1 Validate Instance (Required Before Collecting Domain Evidence)

If the region is missing, first follow the location flow in SKILL.md. Reuse an exact L1 match returned during an authorized regional fallback; do not repeat the successful ECS call.

```bash
aliyun ecs describe-instances --region <region> --biz-region-id <region> \
  --instance-ids '["<instance-id>"]' \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

### S1 Security Group Rules (Once for **Every** Group in `SecurityGroupIds.SecurityGroupId`)

```bash
aliyun ecs describe-security-group-attribute --region <region> --biz-region-id <region> \
  --security-group-id <sg-id> --direction all \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

### S2 Instance Running Status

```bash
aliyun ecs describe-instance-status --region <region> --biz-region-id <region> \
  --instance-id <instance-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

### S3 System Events (Active + Completed)

```bash
aliyun ecs describe-instance-history-events --region <region> --biz-region-id <region> \
  --instance-id <instance-id> \
  --instance-event-cycle-status Scheduled Executing Inquiring Avoided Executed Canceled Failed \
  --page-size 50 --page-number 1 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

Filter S3 by returned event timestamps for the incident window; do not add nonexistent time parameters. Complete pagination using TotalCount; new pages are not duplicate queries. Execute each page independently and evaluate errors first. A denial on any required S3 page stops later pages and all new calls until explicit authorization confirmation. Only complete, valid results support "no related records found", with actual time coverage and pagination stated; this does not mean the instance has never rebooted.

### S4 Full Status (Current Health + Scheduled Events)

```bash
aliyun ecs describe-instances-full-status --region <region> --biz-region-id <region> \
  --instance-id <instance-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

### N1 EIP Associated with the Instance

```bash
aliyun vpc describe-eip-addresses --region <region> --biz-region-id <region> \
  --associated-instance-type EcsInstance --associated-instance-id <instance-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

### N2 EIP Monitoring (Condition: Non-Empty `EipAddress.AllocationId`)

```bash
aliyun vpc describe-eip-monitor-data --region <region> --biz-region-id <region> \
  --allocation-id <eip-allocation-id> \
  --start-time <start> --end-time <end> --period 60 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

### M1 Instance Monitoring (CPU, Network, Disk Reads/Writes; CPU Credits for Burstable Instances)

```bash
aliyun ecs describe-instance-monitor-data --region <region> \
  --instance-id <instance-id> \
  --start-time <start> --end-time <end> --period 60 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

For a 24-hour window, change `--period` to 600 to keep points ≤ 400.

### M2 / M3 / M4 Latest CloudMonitor Values

```bash
# M2 CPU
aliyun cms describe-metric-last \
  --namespace acs_ecs_dashboard --metric-name CPUUtilization \
  --dimensions '[{"instanceId":"<instance-id>"}]' \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# M3 Memory
aliyun cms describe-metric-last \
  --namespace acs_ecs_dashboard --metric-name memory_usedutilization \
  --dimensions '[{"instanceId":"<instance-id>"}]' \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# M4 Disk space
aliyun cms describe-metric-last \
  --namespace acs_ecs_dashboard --metric-name diskusage_utilization \
  --dimensions '[{"instanceId":"<instance-id>"}]' \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

Empty `Datapoints` means no data (often no CloudMonitor agent inside the instance), not normal.

### D1 Instance Disks

```bash
aliyun ecs describe-disks --region <region> --biz-region-id <region> \
  --instance-id <instance-id> --page-size 50 --page-number 1 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

### D2 Disk Monitoring (Depends on D1; Once per Disk with `Status=In_use`)

```bash
aliyun ecs describe-disk-monitor-data --region <region> \
  --disk-id <disk-id> \
  --start-time <start> --end-time <end> --period 60 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

If D1 fails, is empty, or has incomplete pagination, mark D2 "not checked". Do not guess DiskId or substitute an instance ID.

### D3 EBS Disk Performance Diagnosis (Requires Target DiskId)

```bash
aliyun ebs create-diagnose-report --region <region> --biz-region-id <region> \
  --diagnose-type Performance --resource-type Disk --resource-id <disk-id> \
  --start-time <start> --end-time <end> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# Poll by matching ReportId every 1 second; analyze only Success, stop on Fail/TimeOut, at most 5 minutes
aliyun ebs describe-diagnose-report --region <region> --biz-region-id <region> \
  --diagnose-type Performance --report-ids <report-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

Target selection: use the user's DiskId if provided. Otherwise list this instance's disks under `ebs-disk-performance-diagnose-design.md` Step 1 and let the user choose, or select the first `In_use` disk only with explicit authorization. If the plugin is unavailable, follow that document's fallback order.

### A1 ActionTrail (Who Operated the Instance and When)

```bash
aliyun actiontrail lookup-events --region <region> \
  --start-time <start> --end-time <end> \
  --lookup-attribute Key=ResourceName Value=<instance-id> \
  --max-results 50 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

### V1 / V2 Console Screenshot and Output (Condition: `Status=Running`)

```bash
aliyun ecs get-instance-screenshot --region <region> --biz-region-id <region> \
  --instance-id <instance-id> --wake-up false \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

aliyun ecs get-instance-console-output --region <region> --biz-region-id <region> \
  --instance-id <instance-id> --remove-symbols true \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

Both return Base64; see `cli-commands.md` §6 for decoding.

### R1 Self-Service Diagnostic Report

Check session-level guest OS consent before creation: default metrics may execute GuestOS diagnostics. If a service-linked role is missing, ask the user's administrator to prepare it; do not create it automatically.

```bash
aliyun ecs create-diagnostic-report --region <region> --biz-region-id <region> \
  --resource-id <instance-id> --start-time <start> --end-time <end> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# Poll every 5 seconds until Status=Finished, at most 3 minutes
aliyun ecs describe-diagnostic-report-attributes --region <region> --biz-region-id <region> \
  --report-id <report-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

### G1 Cloud Assistant: Disk Space Evidence (Linux)

```bash
aliyun ecs run-command --region <region> --biz-region-id <region> \
  --instance-id <instance-id> --type RunShellScript --timeout 60 \
  --command-content 'df -hT -x tmpfs -x devtmpfs; df -i -x tmpfs -x devtmpfs; timeout 30 du -xsh <affected-directory>/* 2>/dev/null | sort -rh | head -20' \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

aliyun ecs describe-invocation-results --region <region> --biz-region-id <region> \
  --invoke-id <invoke-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

Probe first under `cloud-assistant.md` and reuse a successful result. Collect overall space, inodes, and large-directory usage in one initial dispatch, not two rounds. Use the affected path from the user's error (e.g., `/var`) for `<affected-directory>`; if absent, use `/var/* /tmp/* /home/*`. Since `du` costs IO, apply `timeout`, `-x` to stay within a file system, one directory level, and the top 20 output lines. On timeout/truncation, mark directory usage "incomplete", not a complete ranking. For Windows, use `--type RunPowerShellScript`: collect disks/partitions/volumes under `guestos/windows/storage-disk.md` for space issues (no Linux inode checks), and route other evidence via `guestos/windows/_index.md`.

---

## §1 network-connectivity

| Command | Level | Condition / notes |
|------|------|-------------|
| L1 | Required | — |
| S1 | **Required** | Every security group; do not skip without public IP or on private/VPN paths |
| S2 | Required | — |
| S3 | Required | — |
| N1 | Optional | — |
| N2 | Optional | Instance has an EIP |
| M1 | Optional | Bandwidth saturation and presence of traffic |

## §2 performance-issue

| Command | Level | Condition / notes |
|------|------|-------------|
| L1 | Required | — |
| M2 | **Required** | Latest CPU value |
| M3 | Required when memory is involved | User mentions memory / OOM / killed |
| M1 | Optional | CPU trend; `CPUCreditBalance` for `ecs.t*` burstable instances |

After initial collection, if CPU/memory is confirmed high or CMS has no data, obtain process evidence through Cloud Assistant under `domains/performance-issue.md`.

## §3 disk-storage

**Space (disk full / inodes / cannot write)**

| Command | Level | Condition / notes |
|------|------|-------------|
| L1 | Required | — |
| M4 | **Required** | Disk space utilization |
| G1 | **Required** | `run-command` + `describe-invocation-results`; reporting a full disk implies read-only evidence consent |
| D1 | Optional | Cloud disk capacity/type for expansion recommendations |

**IO (slow IO / iowait / IOPS / latency)**

| Command | Level | Condition / notes |
|------|------|-------------|
| L1 | Required | If only DiskId is provided, follow SKILL.md "Disk Exception" |
| D1 | Required | Obtain target DiskId; if supplied, validate with `--disk-ids '["d-xxx"]'` instead |
| D3 | **Required** | Confirm the diagnosis window before creation if absent (SKILL.md "Time Window"); retain disk performance evidence in Diagnostic Details |
| D2 | Optional | Disk-level IOPS / throughput / latency trends |
| M1 | Optional | Instance-level BPS / IOPS against instance-type limits |

## §4 instance-status

| Command | Level | Condition / notes |
|------|------|-------------|
| L1 | Required | Source for status, lock reason, billing type, expiration |
| S3 | **Required** | All cycle states; execute independently, complete pagination and evaluate; pause immediately on permission denial. Reboot conclusions follow the SKILL.md template and evidence boundaries. |
| A1 | Optional | Send only after S3 succeeds, never in the same shell as S3; default last 24 hours |

## §5 instance-down

| Command | Level | Condition / notes |
|------|------|-------------|
| L1 | Required | — |
| S4 | Required | Current health |
| S3 | **Required** | System events in the incident window; execute and evaluate independently. Do not initiate optional V1/V2, M1, R1, etc. after permission denial. |
| V1 | Optional | `Status=Running` |
| V2 | Optional | `Status=Running` |
| M1 | Optional | Default last 24 hours, `--period 600`; check saturated CPU or traffic dropping to zero |
| R1 | Optional | Cover the incident window |

## §6 instance-health-status

| Command | Level | Condition / notes |
|------|------|-------------|
| L1 | Required | — |
| S4 | **Required** | Current health snapshot |
| S3 | Optional | System-event timeline related to abnormal health |
