# Credentials and Least-Privilege Permissions

## Credential sources

Default `env` mode reads only preconfigured environment variables; the script accepts no command-line keys. Customers or authorized secret management must configure these variables securely before execution:

| Variable | Purpose |
|---|---|
| `ALIBABA_CLOUD_ACCESS_KEY_ID` | Dedicated read-only identity's AccessKey ID |
| `ALIBABA_CLOUD_ACCESS_KEY_SECRET` | Corresponding AccessKey secret |
| `ALIBABA_CLOUD_SECURITY_TOKEN` | Required in addition for temporary STS credentials |

- Prefer a dedicated read-only RAM identity or short-lived STS credentials, not the primary account's everyday credentials.
- Do not paste AK/SK/Token into chat, commands, repositories, or reports. Rotate any plaintext credentials exposed in historical conversations.
- Keep default TLS certificate verification enabled.
- Missing credentials produce exit 2; provide secure configuration guidance and stop. Do not read local CLI configs, env-file contents, or old logs, echo secrets, switch identities, expand permissions, or disable verification after failure.
- Explicit `--credential-source cli-profile` delegates configuration/role-chain resolution to the CLI subprocess. Neither the script nor the Agent extracts plaintext keys.

## Entrypoint and dependencies

- Python 3.9+, standard library only. Default `--transport cli` requires Alibaba Cloud CLI >= 3.3.3; after scope is complete, verify with `aliyun version`. Stop for a missing/older CLI. See the [official installation/upgrade guide](https://www.alibabacloud.com/help/en/cli/installation-guide/); macOS Homebrew commands are `brew install aliyun-cli` or `brew upgrade aliyun-cli`, followed by version verification. Install/upgrade only with authorization.
- In `env` mode, credentials travel through an in-memory stdin configuration pipe (`--config-path /dev/stdin`) with an isolated temporary HOME. No secret config file, credential argv, subprocess credential environment, or configured default profile is required. This needs macOS/Linux `/dev/stdin`; forwarding of AK/STS was verified on macOS CLI 3.5.4, not every other version/platform.
- CLI product names are `rds`, `dds`, `polardb`, `polardbx`; identity/inventory use `sts` and `resourcecenter`. Fixed Action/parameter allowlists block writes and authentication overrides; the permission action set is unchanged.
- `--transport openapi` uses standard-library POP RPC V1 only when explicitly selected. Missing CLI or API errors must not trigger automatic transport changes. Evaluation tooling must observe the actual transport; the Agent must not inspect injection settings to change behavior.
- A single-instance audit requires a region. Product and single-instance/all-regions scope must be explicit before any identity or discovery call.
- Transient errors allow at most two additional retries; built-in CLI retries are disabled. Identity failure stops subsequent calls. Permission, credential, and NotFound errors are not retried. Exhausted throttling/internal errors and region/allowlist failures are uncovered; preserve codes and available RequestId, not signed URLs.
- Skill version comes only from `manifest.json`, whose name matches `SKILL.md` frontmatter. Each cloud invocation has one random in-memory session ID, reused for retries. Both transports emit `AlibabaCloud-Agent-Skills/{frontmatter-name}/{session-id} skill-version/{skill-version}`; CLI uses `--user-agent`, without changing global configuration. Local rerendering needs neither cloud metadata nor CLI.

## Required read-only actions

The standardized RAM declaration and complete policy are in [ram-policies.md](ram-policies.md). This document explains credentials and execution; it does not replace that required declaration.

| API | Purpose |
|---|---|
| STS GetCallerIdentity | Confirm caller identity; official documentation states no separate authorization is required |
| ResourceCenter SearchResources | Optional inventory precheck for all-region scans; unavailable precheck falls back to regional enumeration |
| RDS DescribeRegions / DescribeDBInstances / DescribeDBInstanceIPArrayList | Discover regions, enumerate instances, read all allowlist groups |
| MongoDB (Dds) DescribeRegions / DescribeDBInstances / DescribeSecurityIps | Discover regions, enumerate each DBInstanceType, read allowlists with ShowHDMIps=true for hidden groups |
| PolarDB DescribeRegions / DescribeDBClusters / DescribeDBClusterAccessWhitelist | Discover regions, enumerate clusters, read allowlists |
| PolarDB-X DescribeRegions / DescribeDBInstances / DescribeSecurityIps | Discover regions, enumerate instances, read allowlists; no hidden marker is returned |

ResourceCenter is an optional optimization. Missing `resourcecenter:SearchResources` permission or unavailable ResourceCenter falls back to regional instance lists; reasons are recorded per product. Precheck failure alone is not uncovered only if fallback enumeration succeeds. Repeated NextToken, missing lists, and page limits also trigger fallback rather than treating an incomplete inventory as zero instances. Resource types are queried separately: ACS::RDS::DBInstance, ACS::MongoDB::DBInstance, ACS::PolarDB::DBCluster, ACS::DRDS::PolarDBXInstance.

## Least-privilege resource scope

Use [ram-policy-readonly.json](ram-policy-readonly.json), replacing its account placeholder with the target account ID. Its Actions match [related_apis.yaml](../related_apis.yaml) exactly. `tests/test_audit_allowlist.py::TestRamPolicy` checks Allow-only statements, read-only verbs, and exact action equality. Wildcard region segments support authorized all-regions scans.

The following resource scopes were checked against official RAM documentation, but acceptance under a restricted identity remains pending:

| Product / RamCode | Read actions | Granularity | Resource |
|---|---|---|---|
| RDS / rds | DescribeDBInstances, DescribeDBInstanceIPArrayList | DBInstance | `acs:rds:*:<ACCOUNT_ID>:dbinstance/*` |
| MongoDB / dds | DescribeDBInstances, DescribeSecurityIps | Instance | `acs:dds:*:<ACCOUNT_ID>:dbinstance/*` |
| PolarDB / polardb | DescribeDBClusters, DescribeDBClusterAccessWhitelist | DBCluster | `acs:polardb:*:<ACCOUNT_ID>:dbcluster/*` |
| PolarDB-X / polardbx | DescribeDBInstances, DescribeSecurityIps | Documented as all resources; no instance-level narrowing | `*` |
| All products | DescribeRegions | Account-level; not listed in the RAM action table | `*` |
| ResourceCenter / resourcecenter | SearchResources | Account-level metadata | `*` |
| STS / sts | GetCallerIdentity | No separate authorization required; explicitly included in the wildcard statement | `*` |

- Known-instance queries can omit enumeration and restrict to `acs:<product>:<REGION>:<ACCOUNT_ID>:dbinstance/<INSTANCE_ID>`; PolarDB uses `dbcluster/<CLUSTER_ID>`.
- RDS/MongoDB/PolarDB listing supports instance/cluster resources; enumeration is not a reason to grant global `Resource: "*"`.
- PolarDB-X's wildcard reflects documented authorization limits, not optional permission expansion.
- Keep account-level region discovery and ResourceCenter prechecks in a separate wildcard statement, not mixed with instance-scoped reads.

## Future extensions (not implemented)

- Optional security-group association would require `rds:DescribeSecurityGroupConfiguration`; ECS rule reads require `ecs:DescribeSecurityGroupAttribute` on `acs:ecs:<REGION>:<ACCOUNT_ID>:securitygroup/<SECURITY_GROUP_ID>`. RDS associations and ECS inbound CIDRs are different layers. `DescribeDBInstanceSecurityGroupRule` is SQL Server-specific, not a generic association query.
- Redis/Tair permissions must be checked and tested individually; do not copy another product's policy.

## Pending acceptance

1. Verify single-instance, enumeration, and region discovery under a restricted read-only identity.
2. Keep the fixed read-only Action allowlist; reject write APIs.
3. Permission failures, timeouts, exhausted throttling, internal errors, and region/instance failures must be uncovered, never "safe".
4. Accept CLI and direct-call transports independently within authorized scope. Engineering tests do not replace real permission/platform acceptance.
