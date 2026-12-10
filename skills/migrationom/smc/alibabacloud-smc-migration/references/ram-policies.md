# RAM Permission Checklist

Minimum RAM permissions required by this Skill when calling Alibaba Cloud SMC OpenAPI. **Wildcards such as `smc:*` are prohibited** (spec §1.1.1): grant permissions individually per the table below, grouped by read / write.

> The scope is strictly consistent with the SKILL.md frontmatter description (spec §1.1.4 principle of no surprises): this Skill does not read OSS, does not read RAM users, and does not modify ECS instances. If the runtime environment is an Alibaba Cloud ECS instance using an instance RAM role for credentials, the policy attached to the role only needs to include the permissions listed here.

## SMC Core Permissions (7 actions)

### Read Permissions (query only, no state changes)

| Action | Related Commands | Purpose |
|---|---|---|
| `smc:DescribeSourceServers` | `list_sources` / `wait_source` / `get_source_detail` | Query migration source list / details / bounded source readiness |
| `smc:DescribeReplicationJobs` | `list_jobs` / `query_job` | Query migration job list / status / progress |
| `smc:DescribeReplicationJobDetails` | `query_job` / `monitor_tick` | Query `ProgressInfo` sync evidence only during active formal migration (`Running` / `Waiting`) |
| `smc:DescribeTestRunReports` | `query_test_run_reports` | Query test run reports (`test_only:true` job results) |

### Write Permissions (create / start-stop)

| Action | Related Commands | Purpose |
|---|---|---|
| `smc:CreateReplicationJob` | `create_job` | Create a migration job (supports `test_only:true` test run or production migration) |
| `smc:StartReplicationJob` | `start_job` / `retry_test_run` / `retry_job` | Start a formal migration or retry the same failed test/formal job |
| `smc:StopReplicationJob` | `stop_job` | Pause a migration job |

## Supporting Permissions (target resource dependencies)

The final output of a migration job lands on ECS / Image / VPC. The SMC backend will call the following ECS / VPC APIs on your behalf to create images and select target networks, so the calling account also needs these read-only permissions. **No write or delete permissions for ECS / VPC resources are required**:

| Action | Purpose | Notes |
|---|---|---|
| `ecs:DescribeRegions` | List available target regions for migration | When selecting `region_id` |
| `ecs:DescribeImages` | Validate target image parameters | This Skill uses fixed `target_type=Image` |
| `vpc:DescribeVpcs` | List target VPCs | Only for `net_mode=2` (VPC network) |
| `vpc:DescribeVSwitches` | List target VSwitches | Only for `net_mode=2` |

> This Skill **does not support** `target_type=TargetInstance` (which would wipe target instance data) or `target_type=ContainerImage`, therefore high-risk permissions like `ecs:RunInstances` / `ecs:DeleteInstance` / container image write are not needed. If these target types are required, users should configure them manually in the [SMC Console](https://smcnext.console.aliyun.com) and grant permissions themselves; this Skill does not guide that path.

## Recommended Policy Snippet

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "smc:DescribeSourceServers",
        "smc:DescribeReplicationJobs",
        "smc:DescribeReplicationJobDetails",
        "smc:DescribeTestRunReports",
        "smc:CreateReplicationJob",
        "smc:StartReplicationJob",
        "smc:StopReplicationJob"
      ],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": [
        "ecs:DescribeRegions",
        "ecs:DescribeImages",
        "vpc:DescribeVpcs",
        "vpc:DescribeVSwitches"
      ],
      "Resource": "*"
    }
  ]
}
```

## AccessToken Credential Configuration

This Skill uses **SMC Activation Tokens (AccessToken)** for authentication. Users create and manage activation tokens in the SMC Console. The Skill does not call token lifecycle APIs, so `ListAccessTokens`, `CreateAccessToken`, `DisableAccessToken`, and `DeleteAccessToken` are intentionally omitted from the policy above.

| Credential Form | Recommended Scenario |
|---|---|
| Credential file `~/.smc/credentials.json` (JSON) | All scenarios; `chmod 600` recommended |

## Principle of No Surprises Verification (spec §1.4)

- ✅ This Skill does not directly call ECS write APIs (`RunInstances` / `DeleteInstance`, etc.)
- ✅ This Skill does not read OSS / RAM user lists / billing
- ✅ Delete operations (`delete_*`) require secondary confirmation as specified in SKILL.md Safety Rules
- ✅ Token credentials are managed through `configure_credentials`
