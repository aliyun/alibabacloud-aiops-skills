# Read-Only Diagnostic Command Reference

Contents: 1 Identification / 2 Status and events / 3 Monitoring / 4 Network / 5 Disks / 6 Screenshots and logs / 7 ECS reports / 8 Audit / 9 Cloud Assistant / 10 EBS.

See [security-checks.md](security-checks.md) for conditional entry points and read-only security API contracts: DDoS DescribeInstanceIpAddress/DescribeDdosEventList, Cloud Firewall policies/events, WAF logs, and Security Center alerts. Security CLIs require plugin-help and Endpoint verification under cli-conventions.md; this catalog does not provide unverified executable security templates.

This file catalogs **read-only** diagnostic commands, including dispatch/retrieval of Cloud Assistant read-only scripts. Syntax follows `cli-conventions.md`; state-changing remediation commands are in `repair.md`.

`<region>` is the instance region (e.g., `cn-hangzhou`), `<instance-id>` is supplied by the user, and `<start>` / `<end>` follow `cli-conventions.md` §3.3.

> Syntax reminder: pair `--region` and `--biz-region-id` for `ecs` / `vpc` / `ebs`, except APIs without RegionId, which take only `--region` (see §2 of `cli-conventions.md`). `cms` does not take `--biz-region-id`. Every cloud API command includes `--user-agent`. On `unknown flag`, inspect `--help` rather than guessing.

---

## Tested Security Query Templates: Security Center

The following commands were tested on mainland China targets with CLI 3.3.3 + aliyun-cli-sas 0.9.26. Identify ECS first. Verify official service endpoints for other areas; Shanghai here is not the ECS region. Replace placeholders with verified values, never arbitrary user text.

```bash
# Query available search criteria for the target instance ID only, not other assets
aliyun sas describe-criteria --machine-types ecs --value '<instance-id>' \
  --region cn-shanghai --endpoint tds.cn-shanghai.aliyuncs.com \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# Only after instanceId criteria are confirmed; AND prevents future criteria from broadening scope
aliyun sas describe-cloud-center-instances \
  --criteria '[{"name":"instanceId","value":"<instance-id>"}]' \
  --logical-exp AND --machine-types ecs --current-page 1 --page-size 20 \
  --region cn-shanghai --endpoint tds.cn-shanghai.aliyuncs.com \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# uuid must come from the asset matching InstanceId; do not substitute a fuzzy Remark
aliyun sas describe-susp-events --uuids '<verified-asset-uuid>' \
  --status 0 --multi-account-action-type 0 --current-page 1 --page-size 20 \
  --region cn-shanghai --endpoint tds.cn-shanghai.aliyuncs.com \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

Verify Instances[].InstanceId/Uuid, PageInfo.TotalCount, and pagination. If unrelated assets unexpectedly appear, do not display them or broaden queries; stop the check. ClientStatus=online proves only that the agent is currently online; Bind=false/AuthVersion=1 does not establish all detection coverage. For alerts, verify SuspEvents[].Uuid/InstanceId and TotalCount/Count/CurrentPage; paginate within the target scope when necessary. Do not call handling/isolation write APIs.

The tested alert query had no time parameters and covers only currently retrievable service records. Do not claim "no alerts in the last 24 hours" or "no historical attacks". For an incident window, verify TimeStart/TimeEnd timezone and retention first. Returned timestamp fields are milliseconds and can be correlated. Status=0 includes all states; do not add Dealed=N and miss handled records. For empty results, state "No alerts were returned by this query; detection and retention limits still apply", without ruling out intrusion or platform controls. AutoBreaking/OperateErrorCode are action clues requiring target/action/time correlation, not direct proof of network blocking.

## 1. Instance Identification and Basic Information

### 1.1 Validate the Instance (First Cloud Call When Region Is Supplied)

```bash
aliyun ecs describe-instances --region <region> --biz-region-id <region> \
  --instance-ids '["<instance-id>"]' \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

One call supplies fields for subsequent domains. **Do not fetch instance attributes again through other APIs:**

| Field | Purpose |
|------|------|
| `Status` | Lifecycle: `Pending`/`Running`/`Starting`/`Stopping`/`Stopped` |
| `InstanceType`, `Cpu`, `Memory` | Specifications; `ecs.t*` are burstable instances |
| `OSType`, `OSName` | `linux`/`windows`, selecting Cloud Assistant script type |
| `PublicIpAddress.IpAddress`, `EipAddress.IpAddress`, `EipAddress.AllocationId` | Public entry point |
| `InternetMaxBandwidthOut` | Fixed public-IP outbound bandwidth cap (Mbps); 0 means no public egress capability |
| `SecurityGroupIds.SecurityGroupId` | Security group ID list |
| `VpcAttributes.VpcId` / `VSwitchId` / `PrivateIpAddress` | Network location |
| `OperationLocks.LockReason` | Lock reason (`financial` / `security`, etc.) |
| `InstanceChargeType`, `ExpiredTime` | Billing type and expiration |
| `KeyPairName` | Key pair |
| `StartTime` | **Current** boot time, not creation time |
| `CreationTime` | Creation time |

With only a name/IP, ask for the exact instance ID and clarify the symptom if needed. Do not require the user to supply the region; once the ID and diagnostic request are clear, follow §1.2 if the region is still missing. Do not enumerate account instances by name/IP; follow SKILL.md's no-ID, zero-calls rule.

### 1.2 Locate an Instance with Resource Center (Only When Region Is Missing)

Before use, read the official [SearchResources API reference](https://www.alibabacloud.com/help/en/resource-management/resource-center/developer-reference/api-resourcecenter-2022-12-01-searchresources) and [endpoints](https://www.alibabacloud.com/help/en/resource-management/resource-center/developer-reference/api-resourcecenter-2022-12-01-endpoint).

After the skill's CLI prerequisites pass, check `aliyun resourcecenter search-resources --help`. The syntax below was verified with CLI 3.7.4 in dry-run mode. Use an official compatible CLI. If it cannot send the exact filters, deleted-resource exclusion, and required CLI User-Agent for this session, report location unavailable rather than stripping parameters or guessing a command. Use the documented casing for keys inside the `--filter` JSON array.

```bash
aliyun resourcecenter search-resources --region cn-shanghai --endpoint resourcecenter.aliyuncs.com \
  --api-version 2022-12-01 \
  --filter '[{"Key":"ResourceId","MatchType":"Equals","Value":["<instance-id>"]},{"Key":"ResourceType","MatchType":"Equals","Value":["ACS::ECS::Instance"]}]' \
  --include-deleted-resources false \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

- Use the same authenticated CLI profile throughout. `cn-shanghai` and its public endpoint select the Resource Center service only, not the ECS target; use the documented `ap-southeast-1` / `resourcecenter-intl.aliyuncs.com` pair instead when the existing account environment requires the international endpoint. Do not switch endpoints or profiles in response to denial.
- Require a valid `Resources` list. Validate exact `ResourceId`, `ResourceType=ACS::ECS::Instance`, and nonempty `RegionId`; never accept `Deleted=true`. Do not expose unrelated records or broaden the filters. If `NextToken` is present, use `--next-token` with the same filters until complete; each page is a separate call. A malformed result, failed page, repeated pagination token, or conflicting matching regions leaves location unresolved, not absent.
- For a unique matching region, use that value for both ECS region flags in §1.1 with the same ID. Count only an exact ECS ID match as successful validation. Successful Resource Center search with no active match follows the missing-location branch in SKILL.md, not ECS's empty-result termination protocol.

### 1.3 List Regions (Only After a Successful Resource Center Miss and Explicit Consent)

```bash
aliyun ecs describe-regions --region <profile-region> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

`<profile-region>` is the configured Region shown in masked `aliyun configure list` status. It selects only the discovery endpoint, not a guessed instance region. If absent, ask the user to configure it outside the session.

Query each distinct returned candidate with §1.1 as a separate tool call, pairing `--region <candidate>` and `--biz-region-id <candidate>` and filtering by the original exact ID. Inspect each result before sending the next: continue only on a successful empty response or `InvalidInstanceId.NotFound`, stop on the first exact match and reuse it as L1, and stop on any permission or unresolved error. Apply the ECS empty-result protocol only when all candidates were checked without a match.

---

## 2. Status, Health, and System Events

```bash
# Running status (lightweight)
aliyun ecs describe-instance-status --region <region> --biz-region-id <region> \
  --instance-id <instance-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# Current health + active scheduled events
aliyun ecs describe-instances-full-status --region <region> --biz-region-id <region> \
  --instance-id <instance-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# Active + completed system events; explicitly pass all 7 cycle states
aliyun ecs describe-instance-history-events --region <region> --biz-region-id <region> \
  --instance-id <instance-id> \
  --instance-event-cycle-status Scheduled Executing Inquiring Avoided Executed Canceled Failed \
  --page-size 50 --page-number 1 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

- `describe-instances-full-status`: inspect `InstanceFullStatusSet.InstanceFullStatusType[].HealthStatus.Name` (`Ok`/`Impaired`/`Initializing`/`InsufficientData`/`NotApplicable`) and `ScheduledSystemEventSet`. This is a **query-time** snapshot, not history.
- `describe-instance-history-events`: omitting cycle states defaults to completed events and misses active ones. No time parameters exist. Filter using returned `EventPublishTime` / `NotBefore` / `EventFinishTime` against the incident window. Complete TotalCount-based pagination before claiming no related records.
- If `--instance-event-cycle-status` returns `unknown flag`, follow `--help`; some plugin versions may require repeated flags.

---

## 3. Platform Monitoring

### 3.1 Instance Monitoring (CPU, Network, Disk IO; No Monitoring Agent Required)

```bash
aliyun ecs describe-instance-monitor-data --region <region> \
  --instance-id <instance-id> \
  --start-time <start> --end-time <end> --period 60 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

Fields: `CPU` (%), `InternetRX`/`InternetTX`, `IntranetRX`/`IntranetTX` (Kbits), `InternetBandwidth`/`IntranetBandwidth` (Kbit/s), `BPSRead`/`BPSWrite`, `IOPSRead`/`IOPSWrite`; burstable instances also have `CPUCreditUsage`/`CPUCreditBalance`. **No memory utilization.**

### 3.2 Disk Monitoring (Disk-Level IOPS, Throughput, Latency)

```bash
aliyun ecs describe-disk-monitor-data --region <region> \
  --disk-id <disk-id> \
  --start-time <start> --end-time <end> --period 60 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

Fields: `IOPSRead`/`IOPSWrite`/`IOPSTotal`, `BPSRead`/`BPSWrite`/`BPSTotal`, `LatencyRead`/`LatencyWrite` (microseconds). Accepts only `DiskId`, not an instance ID.

### 3.3 EIP Monitoring

```bash
aliyun vpc describe-eip-monitor-data --region <region> --biz-region-id <region> \
  --allocation-id <eip-allocation-id> \
  --start-time <start> --end-time <end> --period 60 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

Fields: `EipRX`/`EipTX` (bytes), `EipBandwidth`, `EipFlow`, `EipPackets`.

### 3.4 CloudMonitor CMS (Guest OS Metrics Require the CloudMonitor Agent)

```bash
# Latest data point
aliyun cms describe-metric-last \
  --namespace acs_ecs_dashboard --metric-name CPUUtilization \
  --dimensions '[{"instanceId":"<instance-id>"}]' \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# Data over an interval (millisecond timestamps)
aliyun cms describe-metric-list \
  --namespace acs_ecs_dashboard --metric-name CPUUtilization \
  --dimensions '[{"instanceId":"<instance-id>"}]' \
  --start-time <start-ms> --end-time <end-ms> --period 60 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

| Metric | Meaning | Dimensions |
|------|------|------|
| `CPUUtilization` | CPU utilization (%) | `instanceId` |
| `memory_usedutilization` | Memory utilization (%), agent required | `instanceId` |
| `diskusage_utilization` | Disk space utilization (%), agent required | `instanceId` (optionally `device`) |
| `disk_readiops` / `disk_writeiops` | Disk read/write IOPS, agent required | `instanceId` (optionally `device`) |
| `load_5m` | 5-minute load average, agent required | `instanceId` |
| `InternetInRate` / `InternetOutRate` | Public inbound/outbound bandwidth (bit/s) | `instanceId` |
| `IntranetInRate` / `IntranetOutRate` | Private inbound/outbound bandwidth (bit/s) | `instanceId` |

- Success with empty `Datapoints` means **no data (UNKNOWN)**, often because the agent/metric is absent; **never** classify as normal. Use Cloud Assistant guest OS evidence or mark "not checked".
- `Datapoints` is a JSON string and requires a second parse.

### 3.5 Monitoring Interpretation Rules

- Distinguish **no data** from **normal**: honestly report missing points, all-zero values, and empty lists.
- Averages/peaks do not prove duration. For pointwise evidence, query only a short abnormal interval rather than repeating the original window.
- Reference thresholds: CPU ≥ 70% deserves attention, ≥ 90% is high; memory ≥ 90% high; disk space ≥ 80% attention, ≥ 90% high.

---

## 4. Network and Security Groups

```bash
# Once per security group; --direction all retrieves both directions
aliyun ecs describe-security-group-attribute --region <region> --biz-region-id <region> \
  --security-group-id <sg-id> --direction all \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# Instance-associated EIP
aliyun vpc describe-eip-addresses --region <region> --biz-region-id <region> \
  --associated-instance-type EcsInstance --associated-instance-id <instance-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# VPC / vSwitch
aliyun vpc describe-vpcs --region <region> --biz-region-id <region> \
  --vpc-id <vpc-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

aliyun vpc describe-vswitch-attributes --region <region> --biz-region-id <region> \
  --vswitch-id <vsw-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# NAT gateways only, not SNAT/DNAT entries
aliyun vpc describe-nat-gateways --region <region> --biz-region-id <region> \
  --vpc-id <vpc-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# SecurityGroupType: normal (basic) / enterprise (advanced)
aliyun ecs describe-security-groups --region <region> --biz-region-id <region> \
  --security-group-ids '["<sg-id>"]' \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

Security group response: `Permissions.Permission[]`; key fields `Direction`, `Policy` (`Accept`/`Drop`), `Priority`, `IpProtocol`, `PortRange`, `SourceCidrIp` / `DestCidrIp` / `SourceGroupId`; group-level `InnerAccessPolicy` controls intra-group connectivity. See `domains/network-connectivity.md` for interpretation.

---

## 5. Cloud Disks

```bash
# Disks attached to the instance
aliyun ecs describe-disks --region <region> --biz-region-id <region> \
  --instance-id <instance-id> --page-size 50 --page-number 1 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# Validate by DiskId
aliyun ecs describe-disks --region <region> --biz-region-id <region> \
  --disk-ids '["<disk-id>"]' \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

Key fields: `DiskId`, `Type` (`system`/`data`), `Category` (`cloud_essd`/`cloud_ssd`/`cloud_efficiency`/`cloud_auto`, etc.), `PerformanceLevel`, `Size`, `Status` (`In_use`, etc.), `Device`. If `TotalCount` exceeds returned items, paginate fully before drawing conclusions.

---

## 6. Console Screenshots and Serial Output

```bash
# Instance screenshot (Base64 JPG)
aliyun ecs get-instance-screenshot --region <region> --biz-region-id <region> \
  --instance-id <instance-id> --wake-up false \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# Boot/serial logs (Base64 text; most useful on Linux)
aliyun ecs get-instance-console-output --region <region> --biz-region-id <region> \
  --instance-id <instance-id> --remove-symbols true \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

- Available only when `Running`.
- Screenshot: decode Base64 to a local `.jpg` and view it. If images cannot be viewed here, ask the user to inspect the console's "Remote Connection → Get Instance Screenshot".
- Console output: after decoding, look for `Kernel panic`, `Call Trace`, `soft lockup`, `hung_task`, `Out of memory`, `EXT4-fs error`/`XFS ... corruption`, `emergency mode`, `fsck`, etc.
- Screenshots/serial logs corroborate **screen/boot symptoms** only; they do not replace firewall, service-listener, or SSH-configuration checks.

Decoding example without jq:

```bash
python3 -c "import sys,json,base64;print(base64.b64decode(json.load(open(sys.argv[1]))['ConsoleOutput']).decode('utf-8','replace'))" <result.json>
```

---

## 7. Self-Service Diagnostic Reports (ECS Health Diagnosis)

```bash
# Create one report without changing instance state
aliyun ecs create-diagnostic-report --region <region> --biz-region-id <region> \
  --resource-id <instance-id> --start-time <start> --end-time <end> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# Poll until Status=Finished, every 5 seconds, at most 3 minutes
aliyun ecs describe-diagnostic-report-attributes --region <region> --biz-region-id <region> \
  --report-id <report-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# Existing reports when the user mentions a previous diagnosis
aliyun ecs describe-diagnostic-reports --region <region> --biz-region-id <region> \
  --resource-ids <instance-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

Check Cloud Assistant session consent before creation: default metrics may collect GuestOS evidence, and StartTime/EndTime apply only to non-GuestOS metrics. Ask the user's administrator to prepare service-linked roles; do not create them. Report states are InProgress/Finished/Failed; poll until Finished, and record Failed immediately.

Interpret MetricId, Status, Severity, and Issues.Issue[] in `MetricResults.MetricResult[]`. Unknown/NotSupport/failed items are inconclusive, not normal or root causes. Quote only actual API descriptions/recommendations when present. If only IssueId/Additional exist, present them verbatim without invented explanations. For incomplete/failed reports, state "Diagnostic report not obtained".

---

## 8. ActionTrail (Who Did What and When)

```bash
aliyun actiontrail lookup-events --region <region> \
  --start-time <start> --end-time <end> \
  --lookup-attribute Key=ResourceName Value=<instance-id> \
  --max-results 50 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

- Inspect `EventName` such as `StopInstance`/`StopInstances`/`RebootInstance`/`StartInstance`/`DeleteInstance`/`ModifyInstanceAttribute`/`AuthorizeSecurityGroup`/`RevokeSecurityGroup`; `UserIdentity` identifies the actor; non-empty `ErrorCode` means the operation failed.
- Default history is the last 90 days. Paginate on `NextToken`; incomplete pagination cannot support "no operator actions".

---

## 9. Cloud Assistant (Read-Only Guest OS Evidence)

See `cloud-assistant.md` for session consent, allowlists, and probes.

```bash
# Availability reference only (fields are not conclusive)
aliyun ecs describe-cloud-assistant-status --region <region> --biz-region-id <region> \
  --instance-id <instance-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# Dispatch plaintext read-only script; do not pre-encode Base64
aliyun ecs run-command --region <region> --biz-region-id <region> \
  --instance-id <instance-id> \
  --type RunShellScript \
  --command-content 'df -hT -x tmpfs -x devtmpfs; df -i -x tmpfs -x devtmpfs; timeout 30 du -xsh /var/* 2>/dev/null | sort -rh | head -20' \
  --timeout 60 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# Poll to instance-level InvocationStatus=Success; Output is Base64
aliyun ecs describe-invocation-results --region <region> --biz-region-id <region> \
  --invoke-id <invoke-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# Recent failed invocations
aliyun ecs describe-invocations --region <region> --biz-region-id <region> \
  --instance-id <instance-id> --invoke-status Failed \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

For Windows use `--type RunPowerShellScript`. Follow the [Cloud Assistant protocol and decoder](cloud-assistant.md) for consent, probes, and result validation.

---

## 10. EBS Disk Performance Diagnosis (CloudLens for EBS)

```bash
# CloudLens-monitored disks (if not enabled, use describe-disks in §5)
aliyun ebs describe-lens-monitor-disks --region <region> --biz-region-id <region> \
  --ecs-instance-id <instance-id> --max-results 100 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# Create performance diagnosis; returns ReportId
aliyun ebs create-diagnose-report --region <region> --biz-region-id <region> \
  --diagnose-type Performance --resource-type Disk --resource-id <disk-id> \
  --start-time <start> --end-time <end> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"

# Poll every 1 second, 5-minute client timeout
aliyun ebs describe-diagnose-report --region <region> --biz-region-id <region> \
  --diagnose-type Performance --report-ids <report-id> \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-ecs-diagnose-and-repair/{session-id} skill-version/{skill-version}"
```

- Capitalize `Disk` in `--resource-type Disk`; pass `--diagnose-type Performance` to both report commands.
- `--report-ids` / `--resource-ids` / `--disk-ids` are space-separated lists, not JSON arrays.
- Explicitly pass `--start-time` / `--end-time` using the user-confirmed window. If absent, ask before creation (suggest the last hour); do not rely on server defaults.
- Lens returns `DiskInfos[]`, `NextToken`, `TotalCount`; constrain the identified instance using `--ecs-instance-id` and paginate via NextToken. Omit instance filtering only with explicit regional disk-selection consent. Legacy `Data[]` is compatibility only; missing fields do not mean an empty list. Current DiskInfos lacks InstanceId; reuse ECS describe-disks mappings.
- Match reports by ReportId; Severity/Events are valid only for Success. Event recommendation parameters use `RecommendParams`. Event StartTime is milliseconds; CreationTime/FinishedTime/DiagnoseStartTime/DiagnoseEndTime are seconds. Label units for raw values and formatted UTC.
- See `ebs-diagnosis-events.md` for events/recommendations; SDK fallback when the CLI plugin is unavailable is `scripts/diagnose_ebs_disk.py` (relative to skill root).
