# RAM Policies (per workflow, least privilege)

Use the user's configured identity and grant only the actions required for the selected operation. Keep SLS grants narrower than `AliyunLogFullAccess` and scope them to the target Project or Logstore where supported, using `acs:log:<region>:<account>:project/<project>/...`. Installation permissions depend on the deployment environment.

> **[MUST] Permission Failure Handling:** When any command or API call fails due to permission errors at any point during execution, follow this process:
> 1. Read `references/loongcollector/ram-policies.md` to get the full list of permissions required by this SKILL
> 2. Use `ram-permission-diagnose` skill to guide the user through requesting the necessary permissions
> 3. Pause and wait until the user confirms that the required permissions have been granted

On `Unauthorized`/`AccessDenied`: stop the affected operation, report `[Error: permission]`, the exact missing Action, and request ID, then pause for permission diagnosis. Ask once in that turn and end the turn. Retry only after the user explicitly confirms authorization is complete — then retry the identical failed command the same turn and emit `[RECOVERED: permission_granted]` in the user-facing text. If the user says authorization is incomplete/rejected/cancelled, or the ask limit is reached, emit `[BLOCKED: PERMISSION_REQUIRED]` as the sole content of that turn (no tools, no English long sentence). Never switch account/profile or widen scope.

## SLS ReadOnly (default)

Used by `lens.query`, `troubleshoot.basic`, and SLS reads in the other workflows.

```
log:GetProject
log:ListProject
log:GetLogStore
log:ListLogStores
log:GetIndex
log:GetMachineGroup
log:ListMachineGroup
log:ListMachines
log:GetConfig
log:ListConfig
log:GetAppliedConfigs
log:GetAppliedMachineGroups
log:GetLogStoreLogs
```

`log:GetLogStoreLogs` covers `query` for business logs and Lens run logs.

## SLS Operator (explicit user authorization)

Used by `config.create`, `config.modify`, `onboarding.cloud`, `machine_group.manage` (create/update/bind), and the collection half of `install.deploy`.

```
log:CreateProject
log:UpdateProject
log:CreateLogStore
log:UpdateLogStore
log:CreateIndex
log:UpdateIndex
log:CreateMachineGroup
log:UpdateMachineGroup
log:CreateConfig
log:UpdateConfig
log:ApplyConfigToMachineGroup
```

## SLS Destructive (temporary authorization, second confirmation)

Used by cleanup / delete / unbind (R3/R4).

```
log:RemoveConfigFromMachineGroup
log:DeleteConfig
log:DeleteIndex
log:DeleteMachineGroup
log:DeleteLogStore
log:DeleteProject
```

## ECS installation via Cloud Assistant

Use these permissions for the [ECS install or upgrade workflow](install/install-ecs.md).

| RAM Action | CLI command | When required |
| --- | --- | --- |
| `ecs:DescribeInstances` | `aliyun ecs describe-instances` | Resolve an ECS instance by name. [Authorization](https://help.aliyun.com/zh/ecs/developer-reference/api-ecs-2014-05-26-describeinstances) |
| `ecs:RunCommand` | `aliyun ecs run-command` | Execute the install, upgrade, identity setup, or status command on the confirmed ECS instance (R2). [Authorization](https://help.aliyun.com/zh/ecs/developer-reference/api-ecs-2014-05-26-runcommand) |
| `ecs:DescribeInvocationResults` | `aliyun ecs describe-invocation-results` | Read the Cloud Assistant task status, exit code, and output. [Authorization](https://help.aliyun.com/zh/ecs/developer-reference/api-ecs-2014-05-26-describeinvocationresults) |

The [self-hosted Linux workflow](install/install-host.md) uses SSH and the host's own permissions. Add SLS permissions for either host path when the user also requests collection onboarding.

## ACK addon installation and upgrade

Use these permissions for an [existing ACK cluster](install/install-ack.md). Scope cluster-level permissions to `acs:cs:<region>:<account>:cluster/<cluster-id>` where supported.

| RAM Action | CLI command | When required |
| --- | --- | --- |
| `cs:DescribeClusters` | `aliyun cs describe-clusters` | Probe ACK availability during preflight. [Authorization](https://help.aliyun.com/zh/ack/product-overview/ack-api-enhances-user-authentication) |
| `cs:DescribeAddon` | `aliyun cs describe-addon` | Look up addon metadata and supported versions. [Authorization](https://help.aliyun.com/zh/ack/ack-managed-and-ack-dedicated/developer-reference/api-cs-2015-12-15-describeaddon) |
| `cs:ListClusterAddonInstances` | `aliyun cs list-cluster-addon-instances` | Inspect installed addons and detect conflicts. [Authorization](https://help.aliyun.com/zh/ack/ack-managed-and-ack-dedicated/developer-reference/api-cs-2015-12-15-listclusteraddoninstances) |
| `cs:DescribeClusterAddonInstance` | `aliyun cs describe-cluster-addon-instance` | Read addon state and poll readiness through `wait_cs_task.sh`. [Authorization](https://help.aliyun.com/zh/ack/ack-managed-and-ack-dedicated/developer-reference/api-cs-2015-12-15-describeclusteraddoninstance) |
| `cs:GetClusterAddonInstance` | `aliyun cs get-cluster-addon-instance` | Read addon details when using this command. [Authorization](https://help.aliyun.com/zh/ack/ack-managed-and-ack-dedicated/developer-reference/api-cs-2015-12-15-getclusteraddoninstance) |
| `cs:ListClusterAddonInstanceResources` | `aliyun cs list-cluster-addon-instance-resources` | Verify the collector DaemonSet is ready. [Authorization](https://help.aliyun.com/zh/ack/ack-managed-and-ack-dedicated/developer-reference/api-cs-2015-12-15-listclusteraddoninstanceresources) |
| `cs:InstallClusterAddons` | `aliyun cs install-cluster-addons` | Install the `loongcollector` addon (R2). [Authorization](https://help.aliyun.com/zh/ack/ack-managed-and-ack-dedicated/developer-reference/api-cs-2015-12-15-installclusteraddons) |
| `cs:UpgradeK8sComponents` | `aliyun cs upgrade-cluster-addons` | Upgrade the installed addon (R2). [Authorization](https://help.aliyun.com/zh/ack/ack-managed-and-ack-dedicated/developer-reference/api-cs-2015-12-15-upgradeclusteraddons) |

Add the SLS reads needed to verify ownership of the official Project and the SLS writes needed for any requested collection onboarding. Addon uninstallation is outside this workflow.

## ACK first-use setup

These actions apply when the user authorizes [first-use setup](install/install-ack.md#first-use-account-skill-capability) through [`ensure_ack_prereq.sh`](../../scripts/loongcollector/ensure_ack_prereq.sh).

| RAM Action | CLI command | When required |
| --- | --- | --- |
| `cs:OpenAckService` | `aliyun cs open-ack-service` | Call the account-level ACK activation API (`Resource: "*"`). [Authorization](https://help.aliyun.com/zh/ack/ack-managed-and-ack-dedicated/developer-reference/api-cs-2015-12-15-openackservice) |
| `ram:GetRole` | `aliyun ram get-role` | Check for each required ACK service role. |
| `ram:ListPoliciesForRole` | `aliyun ram list-policies-for-role` | Check whether the required system policy is attached. |
| `ram:CreateRole` | `aliyun ram create-role` | Create a required role if missing, with `cs.aliyuncs.com` as the trusted service. |
| `ram:AttachPolicyToRole` | `aliyun ram attach-policy-to-role` | Attach the required system policy if missing. |

The ACK activation API documents the Alibaba Cloud account owner or a RAM user with `AdministratorAccess` as the caller. Treat that requirement as part of first-use activation. Scope RAM authorization to the seven role names and corresponding system policies in the helper, using role and policy resource scopes supported by each Action. [ACK activation authorization](https://help.aliyun.com/zh/ack/ack-managed-and-ack-dedicated/developer-reference/api-cs-2015-12-15-openackservice) · [RAM authorization reference](https://help.aliyun.com/zh/ram/developer-reference/api-ram-2015-05-01-ram)

## Optional ACK operations

| RAM Action | CLI command | When required |
| --- | --- | --- |
| `cs:CreateCluster` | `aliyun cs create-cluster` | Only when the user requests creation of an ACK cluster (R2). |
| `cs:DescribeClusterDetail` | `aliyun cs describe-cluster-detail` | Verify a newly created cluster is running or check the API endpoint for opt-in CRD management. |
| `cs:DescribeClusterUserKubeconfig` | `aliyun cs describe-cluster-user-kubeconfig` | Retrieve a temporary kubeconfig for opt-in CRD management. Kubernetes RBAC still governs CR access. |

## Workflow quick reference

| Workflow | ReadOnly | Operator | Destructive |
|---|---|---|---|
| `lens.query` / `troubleshoot.basic` | SLS reads needed for the query or diagnosis | — | — |
| `config.create` | Inspect configs, machine groups, and Logstores | Create and bind the config, and create or update its index where required | — |
| `config.modify` | Read the config, index, and machine members | Update the config and its index where required | — |
| `onboarding.cloud` | Inspect the SLS resources to onboard | Create or update required SLS resources and bind the config | — |
| `install.deploy` (ECS) | [Instance lookup and Cloud Assistant results](#ecs-installation-via-cloud-assistant) | [Cloud Assistant execution](#ecs-installation-via-cloud-assistant) and any requested SLS onboarding | — |
| `install.deploy` (self-hosted Linux) | SSH and any requested SLS onboarding reads | Host permissions over SSH and any requested SLS onboarding writes | — |
| `install.deploy` (ACK addon) | [ACK preflight and addon reads](#ack-addon-installation-and-upgrade), plus SLS Project ownership | [Install or upgrade the addon](#ack-addon-installation-and-upgrade) and perform any requested SLS onboarding | — |
| `install.deploy` (ACK first-use) | [Inspect service roles and policies](#ack-first-use-setup) | [Activate ACK and prepare service roles](#ack-first-use-setup) | — |
| `install.deploy` (CRD) | Kubernetes RBAC reads, any required SLS reads, and [temporary kubeconfig access](#optional-ack-operations) for ACK | Kubernetes `create` or `update` on `clusteraliyunpipelineconfigs` | `delete` CR (R4) |
| `machine_group.manage` | Inspect groups and members | Create or update groups and bind configs | Unbind or delete (R3/R4) |
| `cleanup` | Inspect affected bindings | — | Unbind or delete selected SLS resources |
