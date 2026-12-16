# DirectMail Official MCP Server Setup — China Site (`aliyun.com`)

Use this guide **only** for **Alibaba Cloud China site (`aliyun.com`)** accounts when `dm-sending` or `dm-track` MCP tools are not yet mounted in the user's AI client (Streamable HTTP + OAuth 2.0, no static AccessKey required).

> **Account site vs. resource region**: These endpoints authenticate against the **China site (`signin.aliyun.com`)** OAuth tenant. Do **NOT** use them for International site (`alibabacloud.com`) accounts. Once connected, you can still operate DirectMail resources in any active region (`cn-hangzhou`, `ap-southeast-1`, `us-east-1`, `eu-central-1`) by passing the target region in `x_mcp_region_id`.

---

## 1. Official Streamable HTTP Endpoints (China Site Production)

| MCP Server | Scope | China Site Production Streamable HTTP Endpoint |
| :--- | :--- | :--- |
| **`dm-sending`** | Sending, templates, recipient lists, tags, sending domains (read), sender addresses (read), account summary (21 APIs) | `https://openapi-mcp.cn-hangzhou.aliyuncs.com/s/Dm/dm-sending/81a55cf79fab4831b66fcdc7afa20054/mcp` |
| **`dm-track`** | Batch task progress, statistics, delivery details, tracking, suppression & block lists (10 APIs) | `https://openapi-mcp.cn-hangzhou.aliyuncs.com/s/Dm/dm-track/fa0b4ac8ce6941ccbb1e7e2167ba5539/mcp` |

> **Security & authentication note**: These published Streamable HTTP URLs are **public shared system MCP tool-definition endpoints**, NOT authentication tokens or bearer secrets. Every invocation requires the user to complete independent **Alibaba Cloud OAuth 2.0** authorization with their own China-site Alibaba Cloud account or RAM identity, and all API access is strictly enforced by the caller's own RAM permissions.
>
> **Least-privilege tip**: For support or read-only diagnostic agents, mount only `dm-track` and attach the Skill's Tier-1 read-only RAM policy.

---

## 2. Native Streamable HTTP Client Configuration (Recommended — Zero Local Packages)

> **User-confirmed configuration only**: Registering a remote MCP server modifies the user's host AI client configuration and requires restarting the client to take effect. Present the exact Streamable HTTP URLs and command/`mcp.json` snippet below for the user to apply, and **never** silently execute `claude`/`codex`/`gemini mcp add` or edit host `mcp.json` without the user's explicit request or confirmation.

Use native Streamable HTTP connections so the AI client communicates directly with Alibaba Cloud's official China-site endpoint (`openapi-mcp.cn-hangzhou.aliyuncs.com`) without installing or running local bridge packages. For headless CI/CD or legacy stdio-only environments, use `aliyun dm` CLI (`>= 3.3.3`) directly instead of installing an MCP bridge.

### Claude Code

```bash
claude mcp add --transport http dm-sending \
  'https://openapi-mcp.cn-hangzhou.aliyuncs.com/s/Dm/dm-sending/81a55cf79fab4831b66fcdc7afa20054/mcp'

claude mcp add --transport http dm-track \
  'https://openapi-mcp.cn-hangzhou.aliyuncs.com/s/Dm/dm-track/fa0b4ac8ce6941ccbb1e7e2167ba5539/mcp'
```

### Codex

```bash
codex mcp add dm-sending --url \
  'https://openapi-mcp.cn-hangzhou.aliyuncs.com/s/Dm/dm-sending/81a55cf79fab4831b66fcdc7afa20054/mcp'

codex mcp add dm-track --url \
  'https://openapi-mcp.cn-hangzhou.aliyuncs.com/s/Dm/dm-track/fa0b4ac8ce6941ccbb1e7e2167ba5539/mcp'
```

### Gemini CLI

```bash
gemini mcp add --transport http dm-sending \
  'https://openapi-mcp.cn-hangzhou.aliyuncs.com/s/Dm/dm-sending/81a55cf79fab4831b66fcdc7afa20054/mcp'

gemini mcp add --transport http dm-track \
  'https://openapi-mcp.cn-hangzhou.aliyuncs.com/s/Dm/dm-track/fa0b4ac8ce6941ccbb1e7e2167ba5539/mcp'
```

### Cursor / Tongyi Lingma / Generic `mcp.json`

```json
{
  "mcpServers": {
    "dm-sending": {
      "type": "http",
      "url": "https://openapi-mcp.cn-hangzhou.aliyuncs.com/s/Dm/dm-sending/81a55cf79fab4831b66fcdc7afa20054/mcp"
    },
    "dm-track": {
      "type": "http",
      "url": "https://openapi-mcp.cn-hangzhou.aliyuncs.com/s/Dm/dm-track/fa0b4ac8ce6941ccbb1e7e2167ba5539/mcp"
    }
  }
}
```

---

## 3. OAuth Authorization & Consistency Checklist

1. On first tool invocation, the client opens a browser tab to Alibaba Cloud's official China-site OAuth consent page (`signin.aliyun.com`). Sign in with your China-site Alibaba Cloud account or RAM user and approve access.
2. **Keep both servers on the same site & account**: Because `dm-sending` and `dm-track` authenticate independently, make sure both point to China-site endpoints and are authorized to the **exact same Alibaba Cloud account**.
3. For domain DNS management, sender/reply address CRUD, or IP allowlists (not covered in Phase-1 MCP), configure `aliyun dm` CLI (`>= 3.3.3`) using the Skill's CLI installation guide (choose OAuth Site Type `CN` / `0`).
