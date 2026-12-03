# Terraform / CLI error map

Maps what the customer pastes to an attribution, a read-only check, and a customer self-check. The
left column is the customer-visible wording only (in English, plus the tokens the script matches);
attribution wording here is for the operator, never for the `description` trigger list.

Sub-command column is the entry point in `scripts/axes/iac_orchestration_guide/iac_orchestration_guide.py`. `verify-network` takes
`--error-text` or `--error-file`, so the row can be resolved without the customer re-typing anything.

| Customer-visible wording | Attribution | Read-only check this skill runs | Customer self-check / fix owner | Sub-command |
| --- | --- | --- | --- | --- |
| `403`, `NoPermission`, `NoPermissionType: ImplicitDeny`, `PolicyType` mentioning `ResourceGroupLevel` | grant missing in the resource-group scope; the account-level Allow is not the problem | `DescribeInstances` for the target group's placement (`ResourceGroupId`, `ZoneId`, `VpcAttributes.VSwitchId`) | customer attaches the policy with authorization scope = that group; see [ram-authz-failure-guide.md](ram-authz-failure-guide.md) | `analyze-authz` |
| `403` with `NoPermissionType: ExplicitDeny` | a Deny statement wins; adding Allow does nothing | none needed to place the layer | customer locates the Deny across attached and organization policies | `analyze-authz` |
| `NoPasswordLogin` from the Workbench CLI | the API call behind the login was refused, not the OS password | `get-caller-identity` to show which RAM user the configured AccessKey maps to | customer checks the AccessKey's grants and the credential configuration doc | `analyze-authz`, `preflight` |
| private IP reported as outside the vSwitch CIDR (matched by `cidr`, `vswitch`, `private ip`, `subnet`, and the escaped CJK tokens) | the primary private IP does not belong to the CIDR of the vSwitch the primary interface binds to | `DescribeInstances` with `PrivateIpAddresses` / `VSwitchId` to show the real placement | customer reconciles `private_ip` with `vswitch_id` in their own variables and re-plans | `verify-network` |
| "account balance" / "insufficient balance" style refusal while creating a pay-as-you-go resource | platform account threshold blocks the resource, not a parameter error and not a bug | none: no balance API is declared by this tier | customer tops up in the Billing Center; the threshold is not adjustable by request | `verify-network` |
| instance type or zone reported as unavailable, "cannot find the type in the console" | stock or sales availability for that region/zone | `DescribeAvailableResource` | customer picks an available zone/type; procurement itself is the commercial tier | `capacity`, `az-impact` |
| a ROS template reports its resources unusable after a zone closure | the template references resources in the closed zone | `DescribeInstances` for the ECS part of the sweep | customer checks each non-ECS product's placement in its own console; see [az-impact-checklist.md](az-impact-checklist.md) | `az-impact` |
| the same call succeeds from the console but fails from the CLI or Terraform | different identities: the console session and the configured AccessKey are not the same principal | `get-caller-identity` for the CLI-side principal | customer compares the two identities, then grants the CLI-side one | `analyze-authz` |
| a `403` that appears only on a later step of the same apply (after an earlier one passed) | the orchestration's action set is only partly granted | `DescribeInstances` to confirm what did get built | customer adds the next action from the section 2 set in the guide, not a broader policy | `analyze-authz` |
| plan or apply output that matches none of the above | unresolved parameter problem | only what the parameters explicitly allow | customer pastes `terraform plan` output, the resource block, variable values, and `terraform version` plus the provider version | `verify-network` |

## Terraform-side facts this tier cannot see

- variable values, the resolved plan, and state - all local to the customer;
- the provider version, which determines which calls happen after the launch;
- which profile or environment the customer's shell actually used.

Ask for these instead of assuming them, and never paraphrase a customer's configuration as if it had
been read.

## Resource-name and documentation gaps

`alicloud_instance`, `alicloud_disk` and any other provider resource name quoted by a customer comes
from the Terraform registry, not from Alibaba Cloud ECS OpenAPI. No provider documentation URL was
verified while building this reference, so name the resource, state what the cloud-side check shows,
and leave the provider argument to the customer's own documentation rather than inventing a link.
The same applies to the ROS and launch-action authorization wording questions flagged in
[ram-authz-failure-guide.md](ram-authz-failure-guide.md) section 2.
