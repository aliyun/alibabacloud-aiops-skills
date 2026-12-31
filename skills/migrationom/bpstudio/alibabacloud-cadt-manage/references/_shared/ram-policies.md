# RAM Policy Reference

> Skill-wide entry point for the RAM permissions of `alibabacloud-cadt-manage`
> (`domain: cloud-architect-design-tools`). CADT is an orchestration layer: one
> `create -> validate -> valuate -> deploy` sequence proxies into every downstream
> product in the template graph, so required actions are declared per surface.
> **API granularity only — no `*` wildcard inside an Action list, and no broad
> all-actions managed policy anywhere in this skill.**
>
> Replace `<accountId>` with the target Alibaba Cloud account ID.

## Surface Index

Read the row that matches what the identity actually runs. Grant only those
surfaces — do not merge everything into one policy by default.

| # | Surface | Cloud API | Action prefix | Section |
|---|---------|-----------|---------------|---------|
| 1 | BPStudio (skill body) | BPStudio 2021-09-31 | `bpstudio:` | §1 |
| 2 | Base read surfaces (pricing / config / directory / RAM-read / quota) | BSS, Config, ResourceManager, RAM, Quotas | `bssopenapi:`, `config:`, `resourcemanager:`, `ram:`, `quotas:` | §2 |
| 3 | Downstream products (deploy-time provisioning) | ECS, VPC, SLB, RDS, CS, ROS, NAS, OSS, PAI, ... | per product | §3 |

Cross-surface notes:

- **Release / delete are excluded.** `bpstudio:ReleaseApplication` and
  `bpstudio:DeleteApplication` are FORBIDDEN through this skill (see SKILL.md
  "Forbidden Operations"); they are deliberately NOT part of any template here.
  Teardown happens in the CADT console.
- On a permission error the failing `Action` in `.ErrorMessage` / `.Data.Error`
  is authoritative (SKILL.md Hard Rule 17). Add exactly that Action; never widen
  it to a product-level wildcard.
- The agent never edits RAM itself — it does not create roles, create policies,
  or attach policies. The user manages RAM through the console.

---

## 1. BPStudio Module (`aliyun bpstudio`)

RAM action = `bpstudio:` + the PascalCase OpenAPI operation name behind each
kebab-case CLI subcommand.

### 1.1 Read / query subcommands

| CLI subcommand | RAM Action |
|----------------|------------|
| `list-template` | `bpstudio:ListTemplate` |
| `get-template` | `bpstudio:GetTemplate` |
| `get-linkage-attributes-template` | `bpstudio:GetLinkageAttributesTemplate` |
| `list-application` | `bpstudio:ListApplication` |
| `get-application` | `bpstudio:GetApplication` |
| `get-application-variables` | `bpstudio:GetApplicationVariables` |
| `get-resource-4-modify-record` | `bpstudio:GetResource4ModifyRecord` |
| `list-tag-resources` | `bpstudio:ListTagResources` |

### 1.2 Write / mutating subcommands (allowed)

| CLI subcommand | RAM Action |
|----------------|------------|
| `create-application` | `bpstudio:CreateApplication` |
| `validate-application` | `bpstudio:ValidateApplication` |
| `valuate-application` | `bpstudio:ValuateApplication` |
| `deploy-application` | `bpstudio:DeployApplication` |
| `modify-application` | `bpstudio:ModifyApplication` |
| `modify-application-spec` | `bpstudio:ModifyApplicationSpec` |
| `re-config-application` | `bpstudio:ReConfigApplication` |
| `execute-operation-sync` | `bpstudio:ExecuteOperationSync` |
| `execute-operation-async` | `bpstudio:ExecuteOperationAsync` |
| `change-resource-group` | `bpstudio:ChangeResourceGroup` |
| `create-task` | `bpstudio:CreateTask` |
| `execute-task` | `bpstudio:ExecuteTask` |

### 1.3 Forbidden subcommands — NEVER granted by this skill

| CLI subcommand | RAM Action | Why excluded |
|----------------|------------|--------------|
| `release-application` | `bpstudio:ReleaseApplication` | Destroys live, billing cloud resources; irreversible. Console-only. |
| `delete-application` | `bpstudio:DeleteApplication` | Removes the CADT record and orphans live resources. Console-only. |

---

## 2. Base Read Surfaces (mandatory for create -> validate -> valuate -> deploy)

Specific read actions CADT calls on the user's behalf. Grant only these; do not
attach a broad read/write managed policy.

| Surface | Specific Actions | Purpose | Missing-it symptom |
|---------|------------------|---------|--------------------|
| BSS pricing | `bssopenapi:QueryProductList`, `bssopenapi:DescribePricingModule`, `bssopenapi:GetPayAsYouGoPrice`, `bssopenapi:GetSubscriptionPrice` | `valuate-application` fills `PriceList` | `PriceList` empty or every item shows Free |
| Cloud Config | `config:GetResourceConfiguration`, `config:ListDiscoveredResources` | Probe pre-existing (import) resources + reconcile post-deploy state into `.Data.ResourceList` | Stale `ResourceList`; `ResourceType=Import` not recognized |
| Resource Directory | `resourcemanager:ListResourceGroups`, `resourcemanager:GetResourceGroup` | Resource-group query + `change-resource-group` pre-flight | Resource-group discovery fails |
| RAM (read only) | `ram:ListRoles`, `ram:GetRole`, `ram:ListPoliciesForRole` | Resolve RAM roles referenced by templates | Templates with a `ramRole` fail validation |
| Quotas | `quotas:ListProductQuotas`, `quotas:GetProductQuota` | Pre-deploy quota checks in `.Data.Checklist[]` | Quota items return Unknown |

> RAM here is **read-only** (resolve referenced roles). This skill never grants a
> RAM write action — it does not create roles, create policies, or attach
> policies. Those stay with the user in the RAM console.

---

## 3. Downstream Product Actions (deploy-time provisioning)

During `deploy-application` (and `modify-application-spec`, in-app
ops) CADT provisions real resources through each product's own OpenAPI. The exact
set depends on the template graph. Derive products first (SKILL.md "Per-Product
Actions": variable-name reverse-mapping, then `.Data.Resources[].ResourceCode`),
then grant the specific create + describe actions for each product below. On any
permission error the failing Action in the payload is authoritative — add exactly
that Action.

| Product (template node) | Representative specific Actions |
|---|---|
| ECS | `ecs:RunInstances`, `ecs:CreateInstance`, `ecs:CreateSecurityGroup`, `ecs:AuthorizeSecurityGroup`, `ecs:CreateDisk`, `ecs:AllocatePublicIpAddress`, `ecs:CreateKeyPair`, `ecs:ModifyInstanceSpec`, `ecs:StartInstance`, `ecs:StopInstance`, `ecs:RebootInstance`, `ecs:CreateSnapshot`, `ecs:DescribeInstances`, `ecs:DescribeRegions`, `ecs:DescribeImages`, `ecs:DescribeSecurityGroups` |
| VPC / VSwitch / EIP | `vpc:CreateVpc`, `vpc:CreateVSwitch`, `vpc:AllocateEipAddress`, `vpc:CreateNatGateway`, `vpc:DescribeVpcs`, `vpc:DescribeVSwitches`, `vpc:DescribeEipAddresses` |
| SLB / NLB / ALB | `slb:CreateLoadBalancer`, `slb:AddBackendServers`, `slb:CreateLoadBalancerTCPListener`, `slb:StartLoadBalancerListener`, `slb:SetLoadBalancerStatus`, `slb:DescribeRegions`, `slb:DescribeLoadBalancers` |
| RDS | `rds:CreateDBInstance`, `rds:CreateAccount`, `rds:CreateDatabase`, `rds:DescribeDBInstances`, `rds:DescribeRegions` |
| Redis / KVStore | `r-kvstore:CreateInstance`, `r-kvstore:DescribeInstances` |
| ACK (Container Service) | `cs:CreateCluster`, `cs:DescribeClusters`, `cs:DescribeClusterDetail`, `cs:DescribeClusterUserKubeconfig` |
| ROS (stack-backed templates) | `ros:CreateStack`, `ros:ValidateTemplate`, `ros:GetStack`, `ros:DescribeRegions` |
| NAS / CPFS | `nas:CreateFileSystem`, `nas:CreateMountTarget`, `nas:DescribeFileSystems` |
| OSS | `oss:PutBucket`, `oss:GetBucketInfo`, `oss:ListBuckets` |
| PAI / Lingjun (intelligent computing) | `pai:CreateService`, `paidlc:CreateJob`, `pai:DescribeRegions` |
| CDT (cross-region traffic) | `cdt:CreateCdtService`, `cdt:DescribeRegions` |
| Any other product | Take the exact `<service>:<Action>` from the failing error payload and grant it individually. Never a product-level wildcard. |

> These are representative starting grants, not an exhaustive catalog. CADT's
> deploy path is template-driven; tighten or extend per the actual error and the
> product's RAM action list. The rule that never changes: **list actions
> individually, no `*`.**

---

## Minimal Authorization Examples

### Read-only (browse / query — branches A, C, K read paths)

```json
{
 "Version": "1",
 "Statement": [
 {
 "Effect": "Allow",
 "Action": [
 "bpstudio:ListTemplate",
 "bpstudio:GetTemplate",
 "bpstudio:GetLinkageAttributesTemplate",
 "bpstudio:ListApplication",
 "bpstudio:GetApplication",
 "bpstudio:GetApplicationVariables",
 "bpstudio:GetResource4ModifyRecord",
 "bpstudio:ListTagResources"
 ],
 "Resource": "*"
 }
 ]
}
```

### Deploy an ECS / VPC template (branches B, D)

Extend the read-only policy with the write actions, the base read surfaces, and
the ECS / VPC downstream actions:

```json
{
 "Version": "1",
 "Statement": [
 {
 "Effect": "Allow",
 "Action": [
 "bpstudio:CreateApplication",
 "bpstudio:ValidateApplication",
 "bpstudio:ValuateApplication",
 "bpstudio:DeployApplication",
 "bpstudio:ModifyApplication",
 "bpstudio:ModifyApplicationSpec",
 "bpstudio:ReConfigApplication",
 "bpstudio:ExecuteOperationSync",
 "bpstudio:ExecuteOperationAsync"
 ],
 "Resource": "*"
 },
 {
 "Effect": "Allow",
 "Action": [
 "bssopenapi:QueryProductList",
 "bssopenapi:DescribePricingModule",
 "bssopenapi:GetPayAsYouGoPrice",
 "bssopenapi:GetSubscriptionPrice",
 "config:GetResourceConfiguration",
 "config:ListDiscoveredResources",
 "resourcemanager:ListResourceGroups",
 "resourcemanager:GetResourceGroup",
 "ram:ListRoles",
 "ram:GetRole",
 "quotas:ListProductQuotas",
 "quotas:GetProductQuota"
 ],
 "Resource": "*"
 },
 {
 "Effect": "Allow",
 "Action": [
 "ecs:RunInstances",
 "ecs:CreateSecurityGroup",
 "ecs:AuthorizeSecurityGroup",
 "ecs:DescribeInstances",
 "ecs:DescribeRegions",
 "ecs:DescribeImages",
 "vpc:CreateVpc",
 "vpc:CreateVSwitch",
 "vpc:DescribeVpcs",
 "vpc:DescribeVSwitches"
 ],
 "Resource": "*"
 }
 ]
}
```

> No `bpstudio:ReleaseApplication` and no `bpstudio:DeleteApplication` appear in
> any example — teardown is console-only. Scope `Resource` to a resource-group or
> application ARN instead of `*` once the target is known.

---

## Error -> Missing Action Mapping

When a CADT call fails with a permission error, extract the failing `Action` from
`.ErrorMessage` / `.Data.Error` and add exactly that Action (never a wildcard):

| Error signature | Missing Action(s) to add | Section |
|---|---|---|
| `NoPermission` on a `bpstudio` command | the matching `bpstudio:<Operation>` from §1 | §1 |
| `Forbidden.RAM` + `ecs:RunInstances` / `ecs:CreateSecurityGroup` | those exact `ecs:` actions | §3 |
| `Forbidden.RAM` + `vpc:CreateVpc` / `vpc:CreateVSwitch` | those exact `vpc:` actions | §3 |
| `Forbidden.RAM` + `slb:CreateLoadBalancer` | that exact `slb:` action | §3 |
| `Forbidden.RAM` + `cs:CreateCluster` | that exact `cs:` action | §3 |
| `Forbidden.RAM` + `ros:CreateStack` | that exact `ros:` action | §3 |
| `NoPermission` + a `bssopenapi:` pricing action | that exact `bssopenapi:` action | §2 |
| `NoPermission` + a `config:` action | that exact `config:` action | §2 |
| `NoPermission` + a `resourcemanager:` action | that exact `resourcemanager:` action | §2 |
| `NoPermission` + a `quotas:` action | that exact `quotas:` action | §2 |
| Product not listed | the exact `<service>:<Action>` from the error payload | §3 |

> If the missing action is `bpstudio:ReleaseApplication` or
> `bpstudio:DeleteApplication`, do NOT add it — the operation is forbidden through
> this skill; redirect the user to the CADT console.

---

## Permission Verification (READ-ONLY probes)

Deliberately read-only. Never use `validate-application` / `valuate-application`
as a probe — both are async writes that mutate application state. Each probe
carries the versioned User-Agent (SKILL.md Rule 5): substitute `{version}` from
`references/manifest.json` and the session `{session-id}`.

```bash
# 1. BPStudio read
aliyun bpstudio list-template --type 1 --max-results 1 --next-token 1 --order-type 3 --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
# Expect Code=200 (a template or an empty list), NOT NoPermission.

# 2. Resource directory read
aliyun resourcemanager list-resource-groups --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# 3. RAM read (role existence)
aliyun ram list-roles --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# 4. Quota read
aliyun quotas list-product-quotas --product-code ecs --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# 5. ECS region read (only if the template has ECS)
aliyun ecs describe-regions --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"

# 6. BSS pricing read
aliyun bssopenapi query-product-list --page-num 1 --page-size 1 --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-cadt-manage/skill-version/{version}/{session-id}"
```

If all relevant probes return `Code=200`, the permission setup is complete.

---

## How to Attach (user-managed, console)

The agent does not modify RAM. Instruct the user to:

1. Open the RAM console -> Policies -> Create Policy (JSON editor).
2. Paste the minimal JSON from the examples above (only the surfaces needed).
3. Attach the custom policy to the target RAM user / role.
4. Confirm back, then re-run the failed command ONCE (Hard Rule 17). RAM
   propagation can take up to ~30 s — do not poll in a tight loop.

---

## Troubleshooting

### `Forbidden.RAM` / `NoPermission`
Cause: the identity lacks a specific Action. Remediation is a HARD GATE — see
SKILL.md Hard Rule 17 and the Error -> Missing Action Mapping above. Never
auto-retry; never widen to a wildcard.

### `InvalidAccessKeyId.NotFound`
AccessKey deleted or wrong profile. Ask the user to re-run `aliyun configure`.

### `Forbidden.Risk`
RAM user locked by a security control. Contact Alibaba Cloud support — the skill
cannot recover from this.

---

## Security Best Practices

1. Attach policies to a dedicated RAM user (not the root account); enable MFA.
2. Grant only the surfaces and actions the identity actually runs (see Surface
   Index). Start read-only, then add write actions per branch.
3. Never introduce a `*` wildcard into an Action list; never fall back to a broad
   all-actions managed policy.
4. Scope `Resource` to a resource-group / application ARN instead of `*` once known.
5. Release / delete actions stay out of every policy — teardown is console-only.
6. Rotate AccessKeys periodically; audit granted actions via ActionTrail and
   remove any that are unused.

---

## Related Links

- RAM console — Policies: https://ram.console.aliyun.com/policies
- CADT (BPStudio) OpenAPI reference: https://help.aliyun.com/document_detail/2340092.html
