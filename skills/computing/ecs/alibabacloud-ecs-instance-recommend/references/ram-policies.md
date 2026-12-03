# RAM permissions for ECS recommendations

OpenAPI MCP Core runs queries under the identity authorized by the user.

## Static credential access

When connecting to Core with static credentials, grant the RAM identity associated with those credentials the `AliyunOpenAPIMCPServerStaticCredentialAccess` system policy. This policy is specific to static credential authentication. [Core setup guide](https://help.aliyun.com/zh/openapi/user-guide/openapi-mcp-server-guide)

## Required permissions

The Skill uses the following read-only ECS operations.

- `ecs:DescribeRegions` — Resolve a region name to its ECS region ID. No operation-specific RAM grant is required. [API reference](https://www.alibabacloud.com/help/en/ecs/developer-reference/api-ecs-2014-05-26-describeregions)
- `ecs:DescribeImages` — Find compatible images. This action supports image ARNs. ECS can skip this check for public images queried with `ImageOwnerAlias=system`. [API reference](https://www.alibabacloud.com/help/en/ecs/developer-reference/api-ecs-2014-05-26-describeimages)
- `ecs:DescribeAvailableResource` — Check what is available for sale by zone. The API reference lists no operation-specific RAM grant. [API reference](https://www.alibabacloud.com/help/en/ecs/developer-reference/api-ecs-2014-05-26-describeavailableresource)
- `ecs:DescribeInstanceTypes` — Read vCPU, memory and other hardware specifications. The API reference lists no operation-specific RAM grant. [API reference](https://www.alibabacloud.com/help/en/ecs/developer-reference/api-ecs-2014-05-26-describeinstancetypes)
- `ecs:DescribePrice` — Read the price of the selected configuration for the requested billing period. [API reference](https://www.alibabacloud.com/help/en/ecs/developer-reference/api-ecs-2014-05-26-describeprice)

### Example RAM policy

The first statement grants only `ecs:DescribePrice`. It requires `"Resource": "*"` because ECS does not support resource-level authorization for this action. Include the second statement only if image lookup requires it. Replace `<region-id>` and `<account-id>` before applying the policy so that `image/*` covers only images in that region and account.

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["ecs:DescribePrice"],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": ["ecs:DescribeImages"],
      "Resource": "acs:ecs:<region-id>:<account-id>:image/*"
    }
  ]
}
```
