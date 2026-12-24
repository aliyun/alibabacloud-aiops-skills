# Three separate network controls

## Scope

Read when configuring or troubleshooting employee sandboxes, MCP access, and machine networks.

## Steps

Identify the control being changed. These three controls do not substitute for one another, so do not report a single network-enabled state. Diagnose each separately:

| Control | Controls | Does not control | Field documentation |
| --- | --- | --- | --- |
| Employee `sandboxNetworkPolicy.enableAcl` | Digital employee sandbox outbound access control | MCP access mode or the machine gateway | [Digital employees](../resources/employees.md) |
| MCP `network.mode` | Where the platform accesses the MCP service; current official API and help list `public`/`vpc`, while `inner` is unverified | Employee sandbox outbound access | [Network access mode](../resources/mcp.md#network-access-mode) |
| satellited `--network` | Machine download addresses and gateway routing (public/private endpoints) | Cloud employee sandbox access | [Environment agents](../resources/satellites.md) |

Employee sandbox controls follow the official [sandbox network policy documentation](https://help.aliyun.com/zh/starops/user-guide/sandbox-network-policy-configuration.md) and command `--help`:

- On creation, omitted `enableAcl` defaults to `false`, blocking external network access;
  on employee updates, mandatory pre-reading preserves its current value when omitted.
  To enable external access, explicitly send `enableAcl: true` with at least one `allowFqdns` or `allowCidrs` entry;
  the server rejects `true` with both lists empty.
  Domains must be complete domain names (no wildcards, URLs, ports, or paths). IP entries support IPv4 and CIDR only.
- Allowlists supplied without `true` are saved, but outbound access remains blocked; `network_note` states this. The script never enables `enableAcl` or expands an allowlist merely to make a feature work. Enabling or expansion requires an explicit user request. Explain that narrowing scope may affect running tasks.
- Report three states separately: **omitted or default** (isolated by default), **submitted but ineffective** (official documentation says policy delivery to sandbox clusters may fail despite successful saving; trigger delivery again later), and **actually usable** (requires successful access to the target from that employee's conversation with execution records). Without that evidence, state **unverified**.
- Reading back verifies only saved configuration: get with the same coordinates must match fields. It does not prove real HTTP access. Likewise, configured MCP `network.mode` or a private satellited endpoint does not prove sandbox outbound access or successful calls.

Verify sandbox outbound access in this order:

1. Get current `sandboxNetworkPolicy` using the same account, region, and employee name. Distinguish an omitted creation flag from saved `true` with failed access.
2. After explicit user authorization for outbound access, submit `enableAcl: true` with the minimum target allowlist and get it again. Stay within the authorized scope.
3. Wait for policy delivery (official guidance: 1–2 minutes), then access the target in that employee's conversation. Inspect the sandbox tool's target, HTTP status, and exit code. Local curl or model answers cannot replace this evidence.
4. If saved configuration still fails, retain errors and check the target and allowlist. Within existing authorization, resubmit the same policy per official guidance, wait, and verify again. State unknown causes plainly; do not label every timeout a delivery failure, retry continuously, or expand scope.

## Results

Report configuration values, delivery status, and real access evidence separately. Judge usability from the corresponding employee's tool records.

## Limits and failure handling

For configuration or access failures, follow these steps. Do not substitute local network results for employee sandbox records.
