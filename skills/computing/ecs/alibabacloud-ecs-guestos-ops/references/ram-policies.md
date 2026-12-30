# RAM permissions for Guest OS operations

Check the RAM identity, actions and target resources for the cloud APIs this operation calls. Commands inside an instance run under the guest operating system's permissions.

## Procedure

1. **Identify the execution identity.** Check the current RAM user or role for direct cloud API calls. The caller needs permission to submit an OOS template. When `OOSAssumeRole` is empty, OOS uses the caller's permissions. When a role is specified, verify its permissions for template execution and the caller's permission to pass it to OOS. For entirely local swap, software or mount configuration, check local OS permissions.
2. **Select the required actions.** Use the table to select queries, changes and any necessary rollback actions. Scope permissions to the account, region and resources supported by the API's authorization rules. For example, scope a resize to the target disk and a NAS mount target query to the target file system. For queries, select the applicable read-only actions. [Disk resize authorization](https://help.aliyun.com/zh/ecs/developer-reference/api-ecs-2014-05-26-resizedisk) · [NAS mount target authorization](https://help.aliyun.com/zh/nas/developer-reference/api-nas-2017-06-26-describemounttargets)
3. **Check permissions for optional tools.** For public commands, check permissions to discover commands, execute them and read results. For OOS extensions or patch management, inspect the required RAM policy for the chosen template, version and parameters. Include snapshot creation or reboot permissions only when the operation includes those actions. On denial, record the action, resource and execution identity. [Cloud Assistant authorization](https://help.aliyun.com/zh/ecs/user-guide/use-ram-to-implement-permission-control) · [Query an OOS template's required RAM policy](https://help.aliyun.com/zh/oos/use-cases/query-the-ram-policy-required-for-template-execution/)
4. **Match permissions to the OOS package download method.** For the temporary URL template, verify that the OOS execution identity has `oss:GetObject` scoped to the required package object or path. For the instance-role template, verify that the role attached to the target ECS instance can read the package metadata and object. In both cases, check execution permissions against the template version in the target region. [Temporary URL template](https://help.aliyun.com/zh/oos/user-guide/acs-ecs-bulkyconfigureoospackagewithtemporaryurl) · [Instance-role template](https://help.aliyun.com/zh/oos/user-guide/acs-ecs-bulkyconfigureoospackage) · [Permissions for instance-side downloads](https://help.aliyun.com/zh/oos/use-cases/implement-automated-deployment-by-using-jenkins-oos-and-oss)

## required_permissions

| API Operation | Description | Permission Required |
| --- | --- | --- |
| `DescribeInstances` | Inspect the target instance and its security groups | `ecs:DescribeInstances` |
| `DescribeDisks` | Inspect disk capacity, attachments and the result of a change | `ecs:DescribeDisks` |
| `ResizeDisk` | Increase the capacity of the specified disk | `ecs:ResizeDisk` |
| `AttachDisk` | Attach the data disk to the specified instance | `ecs:AttachDisk` |
| `DetachDisk` | Undo this disk attachment | `ecs:DetachDisk` |
| `DescribeMountTargets` | Look up mount targets for the specified NAS file system | `nas:DescribeMountTargets` |
| `DescribeSnapshots` | Verify disk recovery snapshots and their status | `ecs:DescribeSnapshots` |
| `CreateSnapshot` | Create a pre-change disk snapshot when required | `ecs:CreateSnapshot` |
| `ResetDisk` | Roll back the disk to a snapshot when authorized | `ecs:ResetDisk` |
| `StartInstance` | Start the instance in the authorized window | `ecs:StartInstance` |
| `RebootInstance` | Reboot the instance in the authorized window | `ecs:RebootInstance` |
| `DescribeSecurityGroupAttribute` | Read the target security group's rules | `ecs:DescribeSecurityGroupAttribute` |
| `AuthorizeSecurityGroup` | Add the required inbound rule | `ecs:AuthorizeSecurityGroup` |
| `RevokeSecurityGroup` | Revoke the inbound rule added by this operation | `ecs:RevokeSecurityGroup` |
| `ModifySecurityGroupRule` | Change or restore an existing inbound rule | `ecs:ModifySecurityGroupRule` |
| `DescribeCloudAssistantStatus` | Check Cloud Assistant status on the instance | `ecs:DescribeCloudAssistantStatus` |
| `DescribeCommands` | Look up public Cloud Assistant commands | `ecs:DescribeCommands` |
| `InvokeCommand` | Execute an existing command on the target instance | `ecs:InvokeCommand` |
| `RunCommand` | Run a guest command through Cloud Assistant | `ecs:RunCommand` |
| `DescribeInvocations` | Inspect Cloud Assistant execution status | `ecs:DescribeInvocations` |
| `DescribeInvocationResults` | Read the execution result for the target instance | `ecs:DescribeInvocationResults` |
| `GetTemplate` | Read the OOS template and its required permissions | `oos:GetTemplate` |
| `StartExecution` | Submit the selected OOS template for execution | `oos:StartExecution` |
| `ListExecutions` | Query OOS execution results | `oos:ListExecutions` |
| `ListTaskExecutions` | Inspect OOS task steps and failures | `oos:ListTaskExecutions` |
| `GetApplicationGroup` | Resolve an application group when the template selects instances by group | `oos:GetApplicationGroup` |
| `ListInstancePackageStates` | Look up the instance package state in the temporary URL template | `oos:ListInstancePackageStates` |
| `UpdateInstancePackageState` | Record the instance package state in the temporary URL template | `oos:UpdateInstancePackageState` |
| `GetObject` | Read the extension package object using the identity required by the download method | `oss:GetObject` |
| `DescribeOrderDetail` | Query the order when the temporary URL template selects instances by `orderId` | `bss:DescribeOrderDetail` |
| `PassRole` | Allow the caller to pass the specified execution role to OOS | `ram:PassRole` |
