# RAM and MaxCompute permissions

Use an existing authorized Alibaba Cloud identity. MaxCompute project roles and ACLs authorize data-plane operations. RAM policies govern service-level management and discovery. [RAM permissions and policies](https://help.aliyun.com/en/maxcompute/user-guide/ram-permissions)

## RAM scope

For explicit RAM authorization to read a known project's control-plane metadata, ask the administrator to scope `odps:GetProject` to the intended project. Replace the placeholders using the confirmed region, owning account, and project.

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["odps:GetProject"],
      "Resource": ["acs:odps:<region-id>:<account-id>:projects/<project-name>"]
    }
  ]
}
```

When account-wide project discovery is required, `odps:ListProjects` uses the region and account scope `acs:odps:<region-id>:<account-id>:projects/*`. An explicit allow for project discovery can expose projects outside the principal's memberships. With neither an allow nor a deny, discovery returns joined projects under the documented RAM defaults. [Project discovery and RAM authorization](https://help.aliyun.com/en/maxcompute/user-guide/ram-permissions#project-management)

## Data-plane scope

| Workflow | Permission to verify |
| --- | --- |
| Metadata and partitions | Access to the project or schema plus `Describe` on the target table. |
| SQL queries | `CreateInstance` on the execution project and `Select` on referenced tables. Check `Execute` for registered functions and the exact operation grants for authorized DDL or DML. |
| Jobs and results | Access to the original instance. Cancellation requires authorization for the target job and the caller's job management permission. |
| Tunnel files | Check the applicable table read or write grant, the exact partition, and any project-level Tunnel download restrictions. |
| Remote semantic packages | Verify access to the main account's semantic namespace and the target package. Check the specific apply, publish, or delete permission before changing a package. |
| Knowledge base and MCP | A MaxCompute identity that can obtain a CatalogAPI token and use the selected Gateway service. Each MCP data tool is also subject to the target operation's permissions. |

For a denial, use the resolved identity, endpoint, project, object, and operation to identify the missing grant. Use `auth can-i` for a supported table permission check. Ask an administrator for the narrow grant when the task requires it. [MaxCompute project permissions](https://help.aliyun.com/en/maxcompute/user-guide/maxcompute-permissions)
