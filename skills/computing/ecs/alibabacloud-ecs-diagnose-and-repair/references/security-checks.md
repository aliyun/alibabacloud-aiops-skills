# Security Checks — Related Evidence for ECS Incidents

This is a shared security reference for the six domains, not a seventh domain. SKILL.md orchestrates it: read the relevant section when domain conditions match, then return to the original step. Do not repeat initial collection or scan all security products.

## Entry Conditions and Symptom Mapping

| Condition | Check | Potential impact and boundaries |
|------|------|----------------|
| Port timeouts, public packet loss/latency on the actual public IP, or reported DDoS/blackholing | §DDoS | Blackholing drops public inbound traffic and can simultaneously block SSH/RDP/Web; normal private networking does not rule it out. Scrubbing does not necessarily interrupt service. |
| Website block message, 403, CAPTCHA, with requests passing through WAF | §WAF | May target a source, domain, or URL; cannot explain direct SSH/RDP bypassing WAF. A 403 alone does not prove interception. |
| Outbound, inbound, or cross-VPC failure on a confirmed Cloud Firewall path | §Cloud Firewall | ACL/IPS may affect specific directions/protocols/targets; a rule's existence does not prove this request matched. |
| Security lock, block notice, URL/domain block, or security-control message | §Platform Security Controls | May affect ports, networks, domains, URLs, or stop an instance; do not default to overdue-payment explanations. |
| Suspicious processes, unusual outbound traffic, or user-provided intrusion/mining alerts | §Security Center | May explain resource pressure/service problems, but neither high CPU nor an alert alone proves the root cause. |

Prioritize explicit blocking/blackholing/interception clues without requiring all other checks to be normal; still complete scenario-required checks. Do not default to public DDoS checks for pure SSH authentication errors or private-only paths, or scan security alerts for ordinary high CPU.

## Shared Query Protocol

1. Identify ECS first. Targets come from the identified instance's IP/EIP, API-confirmed associations, or an upstream product explicitly confirmed by the user. Additional upstream assets must be on this access path; do not probe unrelated account instances, domains, or alerts. Ask when association is unclear; never guess product IDs/asset UUIDs.
2. Confirm actual source, direction, destination protocol/port, domain/URL, and incident time. Ask only for gaps; never request Cookies, Tokens, private keys, or request bodies. Sanitize URL query parameters and logs.
3. Use only the selected product's read-only APIs. Before calling, verify official version-specific parameters, RAM actions, Endpoint/service region, and local plugin help. Security products do not inherit ECS paired-region flags. Use the session's CLI User-Agent from `cli-conventions.md` on every cloud API call. If product names/flags are unverified, do not generate executable commands; use the fallback in cli-conventions.md.
4. Filter the exact target and complete necessary pagination. If no time-filter parameter exists, filter returned events by the incident window. Respect retention and do not replace historical evidence with current normal status. On throttling, stop blind retries and report incomplete coverage.
5. Security checks are conditional optional evidence. Insufficient permissions, missing plugins, inactive services, unsupported region/version, expired logs, empty results, and incomplete pagination mean not checked/no data, not normal. Continue permitted original-domain checks. Do not automatically enable products/log analytics or broaden permissions. ECS identification failure still terminates.
6. Root-cause attribution requires matching target, source/direction, incident time, and action, with causal evidence. Retain actual fields, event/request IDs, query window, and unchecked items. Scrubbing events, alerts, and deny rules are clues when only correlated.

## DDoS

### Official API Contract (antiddos-public / 2017-05-18)

| API | Parameters and response |
|-----|------------|
| DescribeInstanceIpAddress | Required DdosRegionId (asset region), InstanceType; constrain with InstanceId/InstanceIp; CurrentPage/PageSize pagination. Match InstanceList[].IpAddressConfig[] by InstanceIp; read IpStatus, BlackholeThreshold, DefenseBpsThreshold, DefensePpsThreshold. InstanceStatus is not ECS lifecycle Status. |
| DescribeDdosEventList | Required DdosRegionId, InstanceType, InstanceId; constrain with InternetIp; QueryDays is lookback days (default 7); CurrentPage/PageSize pagination. DdosEventList.DdosEvent[] contains DdosType, DdosStatus, StartTime, EndTime, UnBlackholeTime, in milliseconds. Do not invent StartTime/EndTime request parameters. |

For a fixed public IP, use the identified ECS ID and ecs type. For EIP, use the eip type and AllocationId verified by L1/N1, matching its actual IP; never substitute an ECS ID for an EIP query. Verify support for IPv6/Anycast or upstream Anti-DDoS paths. Origin IP status does not represent the protected entry point.

- Do not filter the first query by blackhole DdosStatus: empty filtered results cannot distinguish a normal asset from an unmatched asset.
- Current IpStatus: normal / mitigating / blackholed; instance-level InstanceStatus: normal / abnormal. Request filter DdosStatus uses defense / blackhole, different from response enums; do not mix them.
- Event DdosType: defense (scrubbing) / blackhole; DdosStatus: normal (event ended) / mitigating / blackholed. Record actual times without inventing missing/unfinished timestamps. Distinguish blackhole release time from attack end time.
- A matching current IP with blackholed status on the actual path supports current public inbound impact. Historical incidents require overlapping events; current normal does not rule out historical blackholing. mitigating or attack events support attack/scrubbing clues only; assess service impact with access and monitoring evidence.
- Anti-DDoS Basic does not support manual blackhole release. Do not promise a release time, automatically adjust thresholds, or request a new IP to bypass it. Release capabilities of other Anti-DDoS products do not apply to Basic; users must follow the relevant official process. Ask them to retest the original service after technical state changes.

## Cloud Firewall

Product cloudfw / 2017-12-07. Verify whether the traffic crosses the Internet/VPC or another boundary and whether its firewall is enabled. If unknown, ask the user or query only narrowly scoped asset associations, not all policies.

- DescribeVpcFirewallAssetList: candidate for VPC traffic asset statistics; required VpcId, StartTime/EndTime (seconds), additionally constrain with EcsInstanceId. It is not a firewall-enablement configuration or complete blocking-log API; empty data proves neither disabled protection nor no interception. CLI 3.3.3 + aliyun-cli-cloudfw 0.9.14 accepted the command and bare hostname Endpoint `cloudfw.aliyuncs.com`. A single-target test exited 0 but returned Code="202", Message="not buy user", not an asset list. The required service was not purchased/enabled for that identity: mark not checked, without automatic purchase/enablement. Interpret this code only for this API/message, not every product's 202. A valid-data path has not been verified.
- Check business Code/Message before parsing assets; retain RequestId, not just process exit code. Without a business error, missing expected TotalCount/DataList still means incomplete response/not checked, not zero or successful emptiness. Do not infer business success from CLI exit code 0. Keep protected local responses for inspection and expose only sanitized summaries to the model/report. Do not repeat calls or scan the account because fields are missing.
- DescribeControlPolicy: candidate for Internet access policies; DescribeVpcFirewallControlPolicy: candidate for a specified VPC boundary. Evaluate actual direction, source/destination, protocol/port, enabled state, priority, and applicability; verify version-specific parameters first.
- DescribeRiskEventGroup: intrusion-prevention event details, filtered by time/target with action verified. It is not a universal log API for all ACL denies; no IPS event does not rule out ACL blocking.
- To prove this request matched, use already-enabled traffic/event logs or sanitized console evidence. Query SLS only with confirmed project, logstore, time, and scope; do not enable billable logging automatically.
- Only a valid matching policy or block record aligned with the original path/time supports a blocking root cause. One Drop rule or historical risk alert is a clue; retain insufficient-log-coverage gaps.

## WAF

Applies only when the original website request traverses WAF. Confirm version, region, instance, and domain/protected-object association. This evidence cannot explain other domains on the same ECS or direct ports.

WAF 3.0 candidate: DescribeSecurityEventLogs in waf-openapi / 2021-10-01. Verify required parameters first, constrain by actual instance, time, source, domain/URI, and inspect actions, rules, and request correlation. Other versions require their own official APIs, not 3.0 parameters.

This is not a complete access log: allowlist hits, some origin-forwarding marks, and passed challenges are excluded. Empty results cannot prove WAF has no impact. Without matching records, consult enabled access logs or sanitized block pages/request IDs. Do not directly attribute 403, CAPTCHA, or TLS errors to WAF, or proactively visit potentially side-effecting URLs.

## Platform Security Controls

Reuse L1 OperationLocks.LockReason and distinguish security, financial, etc. by actual values. A security lock is not DDoS blackholing; Running does not rule out port/URL controls. Correlate official notices, console control targets/reasons/times, or sanitized block messages supplied by the user.

Official rules include URL/domain blocking, port/network bans, instance shutdown, and account restrictions. No unified public query API covering all controls has been confirmed. Without an exact official interface, report "platform controls pending verification"; do not invent a blocking query or rule out controls from empty Security Center alerts.

Users handle remediation, review, appeals, and unblocking through official notices/support. Do not bypass security-team Drop rules by deleting/overriding them or changing IPs/ports, and do not recommend rebooting to remove restrictions. After remediation, recheck control records and the original access path.

## Security Center

Candidate: DescribeSuspEvents (unaggregated alerts), sas / 2018-12-03; select detail APIs from the current official overview. Verify ECS-to-asset-UUID mapping; never guess UUID from ECS ID or query account-wide alerts and display unrelated assets. Verify target filters, region, alert window, handling status, and pagination before calling.

Mining/malicious-process/abnormal-communication alerts matching the instance and incident window only corroborate security clues. "Handled" does not mean currently secure; no alerts does not mean no intrusion. Offline agents, disabled detection, or incomplete logs limit coverage. Guest OS collection is restricted to cloud-assistant.md allowlisted evidence: no cmdline/environ, dumps, or secrets; no automatic process termination, host isolation, file deletion, or agent installation. In-depth malware forensics belongs to security specialists, outside this skill.

## Output and Verification

Record applicable security checks as findings in Diagnostic Details: product, target/access path, covered interval, status/events/actions, evidence correlation, and limitations. Mark unperformed checks and their reasons (permissions, inactive services, retention, etc.) as unverified findings. A changed security state alone does not prove service recovery without user verification.

## Official Sources and Maintenance

API fields follow the official versions above. Security Center asset-mapping and alert templates are in [cli-commands.md](cli-commands.md). Verify product version, CLI flags, Endpoint, permissions, and retention against the actual environment; examples or a single successful call do not verify every environment.

- [Security Center asset mapping](https://help.aliyun.com/zh/security-center/developer-reference/api-sas-2018-12-03-describecloudcenterinstances) · [Endpoints](https://help.aliyun.com/zh/security-center/developer-reference/api-sas-2018-12-03-endpoint)

- [DDoS IP status](https://help.aliyun.com/zh/anti-ddos/basic-ddos-protection/developer-reference/api-antiddos-public-2017-05-18-describeinstanceipaddress)
- [DDoS events](https://help.aliyun.com/zh/anti-ddos/basic-ddos-protection/developer-reference/api-antiddos-public-2017-05-18-describeddoseventlist)
- [Basic protection blackholing](https://help.aliyun.com/zh/anti-ddos/basic-ddos-protection/view-the-time-when-blackhole-filtering-is-triggered-and-the-reason-why-it-is-triggered)
- [Cloud Firewall APIs](https://help.aliyun.com/zh/cloud-firewall/cloudfirewall/developer-reference/api-cloudfw-2017-12-07-overview) · [Log audit](https://help.aliyun.com/zh/cloud-firewall/cloudfirewall/log-audit)
- [WAF 3.0 event logs](https://help.aliyun.com/zh/waf/web-application-firewall-3-0/developer-reference/api-waf-openapi-2021-10-01-describesecurityeventlogs)
- [Security Center alerts](https://help.aliyun.com/zh/security-center/developer-reference/api-sas-2018-12-03-describesuspevents)
- [Platform security controls](https://help.aliyun.com/zh/document_detail/469818.html) · [Violation handling](https://help.aliyun.com/zh/document_detail/469821.html)
