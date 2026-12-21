# RAM Permissions and Authentication Prerequisites

## CLI Profile Authentication

Authenticate through the official Alibaba Cloud CLI profile mechanism before running any Container Service Agent command:

```bash
aliyun configure --profile <profile-name>
```

Verify that the target profile is active and valid without printing credential material:

```bash
aliyun configure list
```

Do not embed, echo, log, or pass raw credentials in shell scripts, prompts, or local files. Delegate signing and credential resolution entirely to the `aliyun` CLI (`--profile <profile-name>` or the active default profile).

## Required RAM Permissions

Attach a least-privilege custom RAM policy with explicit actions (no wildcard actions):

| Action | Required | Purpose | API Reference |
|---|---|---|---|
| `cs:InvokeAgent` | Required | Invoke the Container Service Agent session (`CS/2015-12-15/InvokeAgent`) | [Use Alibaba Cloud CLI to call Container Service Agent](https://help.aliyun.com/zh/ack/use-alibaba-cloud-cli-to-call-the-container-service-agent) |
| `cs:DescribeClustersV1` | Optional | List ACK clusters and resolve cluster names to cluster IDs (`CS/2015-12-15/DescribeClustersV1`) | [DescribeClustersV1](https://help.aliyun.com/zh/ack/ack-managed-and-ack-dedicated/developer-reference/api-cs-2015-12-15-describeclustersv1) |
| `cs:DescribeClusterDetail` | Live `guard` only | Verify the selected kubeconfig API server against the target ACK cluster | [DescribeClusterDetail](https://www.alibabacloud.com/help/en/ack/ack-managed-and-ack-dedicated/developer-reference/api-cs-2015-12-15-describeclusterdetail) |

For live Guard, grant `cs:DescribeClusterDetail` in a separate statement scoped to `acs:cs:<region>:<account-id>:cluster/<cluster-id>`. The local kubeconfig identity also needs Kubernetes RBAC to `list` Pods across namespaces. Neither permission is needed to supply an `--anomalies-file` instead of collecting locally.

### Minimal Custom Policy Example

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "cs:InvokeAgent",
        "cs:DescribeClustersV1"
      ],
      "Resource": "*"
    }
  ]
}
```

Scope `Resource` to specific cluster ARNs when your organization enforces cluster-level RAM resource restrictions.

## Cluster RBAC and Service-Linked Role Notes

`cs:InvokeAgent` grants access to the Agent API endpoint, but real-time server-side cluster inspection depends on additional authorization configured in the ACK console:

1. **Cluster RBAC authorization**: The calling RAM identity must hold appropriate Kubernetes RBAC bindings on the target cluster (read-only bindings such as `view` are recommended for diagnostics and health reporting).
2. **ACK AI Assistant service role**: Ensure the Container Service AI Assistant service-linked role is authorized in the target account when real-time cluster and cloud resource diagnostics are required.
3. **Human approval boundary**: Sensitive tool invocations triggered by the Agent return an `interrupt` outcome requiring explicit human review before execution. Never grant broader privileges or switch to higher-privilege profiles to bypass authorization errors.
