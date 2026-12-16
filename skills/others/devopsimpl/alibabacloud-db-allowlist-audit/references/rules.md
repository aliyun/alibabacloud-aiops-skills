# Audit Rule Semantics and Customer-Facing Interpretation

## Contents

1. Rule details
2. Service group identification
3. Report contract
4. Customer-facing boundaries

## 1. Rule details

Normalize every entry with `ipaddress`, `strict=False`, retaining both raw and normalized values. Bare host addresses become `/32` for IPv4 or `/128` for IPv6.

### GLOBAL_OPEN - All-address allowlisting

- Match normalized `0.0.0.0/0` or `::/0` in any group and report independently.
- This is an all-address allowlist configuration, not independently verified public reachability. Public exposure also requires public endpoints, routing, and connectivity verification, which this tool does not perform.

### DTS_FULL_PRIVATE - Full private networks in DTS groups

- Match only when the group name contains `dts` case-insensitively (RDS official group: `rdsdts`) and the entry exactly equals `10.0.0.0/8`, `172.16.0.0/12`, or `192.168.0.0/16`.
- Counterexamples:
  - `10.151.12.0/24` is contained in `10.0.0.0/8` but does not match the full network.
  - `172.16.0.0/16` is a subnet of `172.16.0.0/12` and does not match.
  - The same full networks in `default` or another non-DTS group are WIDE_NET findings, not attributed to DTS.
- Verified historical background: internal document on oversized private networks automatically added by DTS, DingTalk node `nodes/Qnp9zOoBVBDEydnQUlPqza3m81DK0g6l`.
  - Between 2023-12-16 and 2024-01-10, DTS upgraded networking from the 100-address-space scheme to PrivateLink. Because PrivateLink allowlisting was determined after creation, the temporary policy automatically added these three full private networks to DTS groups on database instances configured with DTS tasks.
  - The policy was retired on 2024-01-10 because it affected production/test isolation for some customers. Tasks configured afterward do not add these networks. The networks were pre-added; the new DTS scheme was not fully deployed and did not use them in practice.
  - Customer-facing handling permitted by that document: after confirming no business reuse, the customer may remove entries through allowlist APIs or request DTS backend assistance through a ticket. DTS does not proactively clean them because some customers reuse this access; removal could interrupt business connections.
  - Current configuration alone cannot establish the addition date. Verify operation audit records and task configuration times. Report configuration facts and review recommendations even when the pattern matches the known issue.
  - Internal diagnostic SQL/table names, including vpcnat-related details, must not appear in customer reports.

### WIDE_NET - General oversized networks

- IPv4 prefix <= `--ipv4-prefix` (default 24), or IPv6 prefix <= `--ipv6-prefix` (default 64).
- These are configurable review thresholds, not official violation standards. A service's `/24` is not automatically abnormal.
- Entries already classified GLOBAL_OPEN or DTS_FULL_PRIVATE are not counted again as WIDE_NET.
- `100.64.0.0/10` is shared address space (CGN), not RFC1918 private space; review it as a general wide network.

### Hidden groups and unparseable entries

- Scan hidden groups; hidden itself is not risk. Fields differ: RDS `DBInstanceIPArrayAttribute`, MongoDB `SecurityIpGroupAttribute`, PolarDB `DBClusterIPArrayAttribute`. Value `hidden` means hidden, empty string means normal, and missing fields mean `unknown`, not normal.
- PolarDB-X `DescribeSecurityIps` returns no hidden marker. Every group's visibility is `unknown`; require console verification, without inferring hidden/normal status.
- MongoDB lists default to replicate instances. Query `DBInstanceType=replicate/sharding/serverless` separately, merge, and deduplicate by ID; otherwise sharding/Serverless instances are silently omitted.
- Preserve unparseable raw entries separately for verification.
- Do not pass `WhitelistNetworkType` when reading allowlists; read all network types and do not filter hidden groups.

## 2. Service group identification

| Product | Official DTS group | Verified DMS / DAS coverage |
|---|---|---|
| RDS | rdsdts | PostgreSQL docs: ali_dms_group / hdm_security_ips |
| PolarDB | dtspolardb | MySQL docs: ali_dms_group / hdm_security_ips |
| Redis/Tair | dts_group | ali_dms_group / hdm_security_ips |
| MongoDB | ddsdts | Not verified; do not reuse another product's mapping |

- DTS may add allowlist entries during connection testing, before a task runs; this behavior is documented officially.
- RDS service-created groups: DMS `ali_dms_group` during login/management, DAS `hdm_security_ips` during feature onboarding (hidden), DTS `rdsdts` during connection testing (hidden).
- Hidden groups are not visible in Console; viewing/modification requires API. Label this fact separately and identify the service for known service groups.
- A group name is an ownership clue, not proof of creator, creation time, or active tasks. Scan other hidden groups too. Service/IP ownership does not exempt rule checks and cannot justify skipped findings, lower severity, or safety claims. Record dependency review separately from rule findings.
- Until dependencies are verified, suspected service leftovers remain pending review, not confirmed removable.
- Redis APIs explicitly prohibit modification/deletion of hidden groups; do not bypass protection or provide blanket delete commands. Redis/Tair is not scanned by this implementation.
- Service IP pools vary by region/access mode and change over time; a fixed global address list is not a compliance baseline.

## 3. Report contract

JSON and HTML reports (optional Markdown) include at least:

- UTC collection time, account ID/identity type, product, scope, and thresholds. Titles are not tied to one product. Overview counts are grouped by product; RDS and PolarDB split by observed engines such as MySQL/PostgreSQL/SQLServer. MongoDB and PolarDB-X each have their own summary.
- Coverage rows by product and region: successful, failed, partial, and error details, including product. Failure means uncovered. Region totals deduplicate RegionId across products: any failure makes that region failed; only all-skipped rows make it skipped. `coverage.identity` stores identity status/error; identity failure leaves the account unknown, stops further queries, and sets `summary.complete=false`. Region-discovery failure is an unknown-region failure row, not confirmed zero instances.
- Deduplicate regions by RegionId because central DescribeRegions may return zone-level duplicates. Deduplicate instance IDs using RDS/MongoDB DBInstanceId, PolarDB DBClusterId, and PolarDB-X DBInstanceName.
- All-regions mode prechecks ResourceCenter SearchResources at its central endpoint with NextToken pagination, separately by resource type. It enumerates instances in resource-bearing regions and marks empty-inventory regions ok/0 based on inventory. Missing permission, unavailable service, invalid response, or pagination interruption falls back to regional enumeration. `scope.precheck_results` records per-product status/reasons; HTML/Markdown display fallback reasons. `--no-precheck` forces enumeration to avoid inventory synchronization lag. Inventory does not replace instance enumeration in occupied regions; merge its regions with DescribeRegions. Repeated/over-limit NextToken must not let a partial inventory skip other regions.
- Retired regions in maintained `RETIRED_REGIONS`: ap-southeast-2 (Sydney), ap-south-1 (Mumbai). The [official regional name change announcement](https://help.aliyun.com/zh/user-center/product-overview/regional-name-change-announcement) marks them shut down; verified 2026-12-08. Skip with reason and `skipped` status, without counting as uncovered. Unknown endpoint/DNS failure alone is not shutdown evidence; other DNS/network errors remain failed/uncovered. Product-specific endpoints fall back only for NetworkError (DNS/connection failure), such as PolarDB-X regional to central endpoint, never to conceal ApiError.
- Preserve earlier instances after pagination failure and continue reading their allowlists; other instance types/products may continue, while the affected region is partial/failed. Missing list/count fields or empty CLI output are InvalidResponse, not a successful zero-instance result. Transient throttling/internal/service/network errors allow at most two additional retries; permission/credential/NotFound errors do not. Preserve codes and available RequestId.
- `execution` records transport, api_calls (logical attempts including retries), retries, and retry_events with product, Action, region, code, and retry ordinal. It contains no credentials, signed URLs, or full commands. Fallback endpoint attempts are not counted separately in api_calls.
- Group details: product, region, instance, engine, group name, hidden status, network type, raw entry, normalized CIDR, address count, matched rules.
- Finding list/rule explanations and separately listed unparseable entries.
- Shared explanations appear once, as needed. The historical issue subsection (2023-12-16 to 2024-01-10 DTS automatic full-private-network policy, retirement date, handling) appears only for DTS_FULL_PRIVATE findings. The DMS/DAS/DTS purpose table includes only services with findings. If neither applies, retain generic hidden guidance. Console-invisible/API-only guidance remains in badges and generic explanation.
- Service badges and hidden console-invisible/API-only labels in findings and group details.
- Summary: uncovered scope means overall safety cannot be determined; findings are review leads.
- Remediation prerequisites: read-only audit, no automatic fixes, human review per entry, and dependency confirmation before narrowing access.

### Saving and reusing reports

Before cloud calls, create/check output directories, duplicate paths, and write access without truncating old files. Outputs cannot overwrite `--from-json` input. Save JSON atomically first (default `logs/report.json`, mode 600), then render Markdown/HTML. Saved JSON remains reusable after render failure; do not rescan to fix output paths.

`python3 scripts/audit_allowlist.py --from-json report.json --html report.html --report report.md` renders locally without credentials or cloud APIs. Preserve original collection time, coverage, and incomplete status. An existing report reflects its original collection time, not current configuration.

Exit codes: 0 = complete coverage; 1 = uncovered/API failure; 2 = parameters/credentials/dependencies/files. Exit 0 does not prove official compliance or public reachability; exit 1 must not automatically trigger another full-scope scan.

## 4. Customer-facing boundaries

- Say configuration facts plus review recommendations, not confirmed vulnerability or compromise.
- Wide private networks do not imply public exposure; all-address allowlisting does not prove reachability.
- Customers execute narrowing changes after verifying business sources and change windows; this tool does not modify configuration.
- Keep internal operations, backend parameters, and internal-platform steps out of customer reports.
