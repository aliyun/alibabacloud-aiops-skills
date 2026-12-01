# Service-linked role (SLR) catalog - role name to owning service

The authoritative copy of this table lives as a code constant in
`scripts/axes/service_linked_role_guide/_constants.py` (`SLR_ROLE_CATALOG`); this document mirrors it for
reading. Every row cites its evidence status. Rows marked **pending** were
confirmed to appear in real blocked cases, but the official lifecycle
document for that role was not found in this skill's verified reference set -
do not invent one; tell the customer to check the trusted-service field on the
RAM console role detail page instead.

| Role name | Owning service | Typical blocked scenario | Official management document | Status |
|---|---|---|---|---|
| `AliyunServiceRoleForSWAS` | Simple Application Server | Adding a domain fails with `EntityNotExist.Role`; role never created in the account | not found in verified set | **pending doc** |
| `AliyunServiceRoleForECSAutoProvisioning` | ECS Auto Provisioning (elastic supply) | Customer asks whether the role is an Alibaba Cloud internal service role and how it is managed | https://help.aliyun.com/zh/ecs/user-guide/manage-the-service-linked-role-for-auto-provisioning.md | verified doc |
| Image Builder service-linked role | ECS Image Builder | First use of Image Builder features prompts for the SLR | https://help.aliyun.com/zh/ecs/user-guide/manage-the-service-linked-role-for-image-builder.md | verified doc |
| Cloud Assistant service-linked role | ECS Cloud Assistant | Console features that depend on Cloud Assistant (for example file upload/download from the instance detail page) prompt for authorization | https://help.aliyun.com/zh/ecs/user-guide/manage-the-service-linked-role-for-ecs-cloud-assistant.md | verified doc |
| `AliyunServiceRoleForRdcStandard` | Yunxiao (RDC) Standard edition | Created as a side effect of opening the product by mistake; customer wants it removed | not found in verified set | **pending doc** |
| `AliyunOOSLifecycleHook4CSRole` | OOS lifecycle hook used by Container Service for Kubernetes (ACK) | Cluster creation fails at the role-authorization step | not found in verified set | **pending doc** (root cause in the source case was recorded as speculation) |

## Reading the table when the role is unknown

Any name starting with `AliyunServiceRoleFor` follows the service-role naming
convention and is almost certainly a service-linked role of some product. For
names not in this table:

1. Have the customer open the role in the RAM console and read the
   **trusted service** field - that is the owning service.
2. Before any removal, follow the risk notice in
   `references/service-linked-role-guide__authorize-walkthrough.md`.
3. Product-specific flows behind the role (ACK cluster creation, SWAS domain
   binding, Yunxiao features, SMC migration) are handoff areas, not covered
   here. See `references/service-linked-role-guide__handoff-matrix.md`.

## Ordering rule (learned from real blocked cases)

In every case where the full customer exchange was available, the action that
finally unblocked the customer was **clicking the authorization prompt inside
the product's own page** (order page, or the feature that triggers role
creation), never the manually assembled RAM-console role. Manual RAM role
creation appears here only as a fallback, and it is documented to be
insufficient in at least one verified case (the role existed under the exact
name, yet the original product call still failed until the in-product prompt
was used).
