# Required RAM Policies

## Scope and safety

This skill performs only read-only database allowlist audits for RDS, MongoDB, PolarDB, and PolarDB-X 2.0, plus STS identity confirmation and optional ResourceCenter inventory discovery. No write API or automatic remediation is authorized. Credentials must belong to a dedicated read-only RAM identity or short-lived STS session, never the primary account for routine use.

The complete custom policy below matches [ram-policy-readonly.json](ram-policy-readonly.json) and [related_apis.yaml](../related_apis.yaml). Replace `<ACCOUNT_ID>` with the authorized target account ID before attaching the policy. The machine-readable template uses an account placeholder that must also be replaced. Region `*` supports explicitly authorized all-regions audits; narrow regions and instance/cluster IDs for single-instance work and omit unused enumeration actions where possible.

## Action-to-purpose mapping

| RAM action | Purpose | Resource scope |
|---|---|---|
| `sts:GetCallerIdentity` | Confirm caller identity; official API documentation states no separate authorization is required | `*` |
| `resourcecenter:SearchResources` | Optional all-regions inventory precheck; failure falls back to regional enumeration | `*` |
| `rds:DescribeRegions` | Discover RDS regions | `*` |
| `rds:DescribeDBInstances` | Enumerate RDS instances | `acs:rds:*:<ACCOUNT_ID>:dbinstance/*` |
| `rds:DescribeDBInstanceIPArrayList` | Read all RDS allowlist groups | `acs:rds:*:<ACCOUNT_ID>:dbinstance/*` |
| `dds:DescribeRegions` | Discover MongoDB regions | `*` |
| `dds:DescribeDBInstances` | Enumerate replicate, sharding, and serverless instances separately | `acs:dds:*:<ACCOUNT_ID>:dbinstance/*` |
| `dds:DescribeSecurityIps` | Read MongoDB allowlists, including hidden groups with ShowHDMIps=true | `acs:dds:*:<ACCOUNT_ID>:dbinstance/*` |
| `polardb:DescribeRegions` | Discover PolarDB regions | `*` |
| `polardb:DescribeDBClusters` | Enumerate PolarDB clusters | `acs:polardb:*:<ACCOUNT_ID>:dbcluster/*` |
| `polardb:DescribeDBClusterAccessWhitelist` | Read PolarDB cluster allowlists | `acs:polardb:*:<ACCOUNT_ID>:dbcluster/*` |
| `polardbx:DescribeRegions` | Discover PolarDB-X regions | `*` |
| `polardbx:DescribeDBInstances` | Enumerate PolarDB-X instances | `*`, documented all-resource authorization |
| `polardbx:DescribeSecurityIps` | Read PolarDB-X allowlists; API returns no hidden marker | `*`, documented all-resource authorization |

## Complete read-only custom policy

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "rds:DescribeDBInstances",
        "rds:DescribeDBInstanceIPArrayList"
      ],
      "Resource": "acs:rds:*:<ACCOUNT_ID>:dbinstance/*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "dds:DescribeDBInstances",
        "dds:DescribeSecurityIps"
      ],
      "Resource": "acs:dds:*:<ACCOUNT_ID>:dbinstance/*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "polardb:DescribeDBClusters",
        "polardb:DescribeDBClusterAccessWhitelist"
      ],
      "Resource": "acs:polardb:*:<ACCOUNT_ID>:dbcluster/*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "rds:DescribeRegions",
        "dds:DescribeRegions",
        "polardb:DescribeRegions",
        "polardbx:DescribeRegions",
        "polardbx:DescribeDBInstances",
        "polardbx:DescribeSecurityIps",
        "resourcecenter:SearchResources",
        "sts:GetCallerIdentity"
      ],
      "Resource": "*"
    }
  ]
}
```

## Authorization boundaries and acceptance

- RDS/MongoDB/PolarDB reads retain instance/cluster resource scoping. Enumeration alone does not justify a global wildcard. For known IDs, narrow to `dbinstance/<INSTANCE_ID>` or `dbcluster/<CLUSTER_ID>`.
- PolarDB-X list/allowlist actions are documented as all-resource operations; `*` reflects the service limitation. Do not copy this scope to other products.
- Keep account-level discovery in its own statement. ResourceCenter is optional; only successful fallback enumeration prevents its failure from leaving scope uncovered.
- On permission failure, preserve the actual code and uncovered scope. Do not retry permission errors, switch identities, grant broader permissions automatically, or claim safety.
- Policy/action consistency is checked by local tests. Real acceptance under a restricted identity remains pending and must cover single-instance reads, enumeration, region discovery, and denial cases. Local tests are not proof of actual RAM acceptance.
- Credential delivery and transport requirements: [permissions.md](permissions.md). Rule semantics and report boundaries: [rules.md](rules.md).
