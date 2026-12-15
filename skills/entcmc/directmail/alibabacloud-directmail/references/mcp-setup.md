# DirectMail Official MCP Server Setup (Alibaba Cloud China Site)

Use this guide when `dm-sending` or `dm-track` MCP tools are not yet mounted in the user's AI client and the user wants to connect official hosted DirectMail MCP servers (Streamable HTTP + OAuth 2.0, no static AccessKey required).

> **Account scope**: The endpoints below are for **Alibaba Cloud China site (`aliyun.com`)** accounts. Once connected, you can still operate DirectMail resources in any active region (`cn-hangzhou`, `ap-southeast-1`, `us-east-1`, `eu-central-1`) by passing the target region in `x_mcp_region_id`.

---

## 1. Official Streamable HTTP Endpoints (China Site Production)

| MCP Server | Scope | Production Streamable HTTP Endpoint |
| :--- | :--- | :--- |
| **`dm-sending`** | Sending, templates, recipient lists, tags, sender addresses (read), account summary (20 APIs) | `https://openapi-mcp.cn-hangzhou.aliyuncs.com/s/Dm/dm-sending/81a55cf79fab4831b66fcdc7afa20054/mcp` |
| **`dm-track`** | Batch task progress, statistics, delivery details, tracking, suppression & block lists (10 APIs) | `https://openapi-mcp.cn-hangzhou.aliyuncs.com/s/Dm/dm-track/fa0b4ac8ce6941ccbb1e7e2167ba5539/mcp` |

> **Security & authentication note**: These published Streamable HTTP URLs are **public shared system MCP tool-definition endpoints**, NOT authentication tokens or bearer secrets. Every invocation requires the user to complete independent **Alibaba Cloud OAuth 2.0** authorization with their own Alibaba Cloud account or RAM identity, and all API access is strictly enforced by the caller's own RAM permissions.
>
> **Least-privilege tip**: For support or read-only diagnostic agents, mount only `dm-track` and attach the Skill's Tier-1 read-only RAM policy.

---

## 2. Native Streamable HTTP Client Configuration (Recommended — Zero Runtime Downloads)

Prefer native Streamable HTTP connections so the AI client communicates directly with Alibaba Cloud's official endpoint (`openapi-mcp.cn-hangzhou.aliyuncs.com`) without downloading or executing third-party wrapper packages at runtime.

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

## 3. Pre-Installed Pinned Bridge (Only for Legacy Stdio-Only Clients or Headless CI/CD)

> **Supply-chain security rule**: Do **NOT** use dynamic runtime package runners with auto-confirm flags or floating version tags inside MCP server startup commands. Always pre-install an audited, **exact pinned version** explicitly once, verify the installed binary, and invoke the local binary directly.

### Option A: Legacy Stdio-Only Clients (`mcp-remote-alibaba-cloud`)

1. Pre-install the pinned official package explicitly:

```bash
npm install -g --save-exact mcp-remote-alibaba-cloud@0.1.40
```

2. Reference the locally installed binary in `mcp.json`:

```json
{
  "mcpServers": {
    "dm-sending": {
      "command": "mcp-remote-alibaba-cloud",
      "args": [
        "https://openapi-mcp.cn-hangzhou.aliyuncs.com/s/Dm/dm-sending/81a55cf79fab4831b66fcdc7afa20054/mcp"
      ]
    },
    "dm-track": {
      "command": "mcp-remote-alibaba-cloud",
      "args": [
        "https://openapi-mcp.cn-hangzhou.aliyuncs.com/s/Dm/dm-track/fa0b4ac8ce6941ccbb1e7e2167ba5539/mcp"
      ]
    }
  }
}
```

### Option B: Headless Server / CI-CD (`alibabacloud-mcp-proxy`)

Requires local `aliyun configure` credentials and the managed RAM policy **`AliyunOpenAPIMCPServerStaticCredentialAccess`**.

1. Pre-install the pinned official package explicitly in a dedicated virtual environment or tool prefix:

```bash
pip install 'alibabacloud-mcp-proxy==0.2.18'
```

2. Reference the locally installed binary in `mcp.json`:

```json
{
  "mcpServers": {
    "dm-sending": {
      "command": "alibabacloud-mcp-proxy",
      "args": [
        "--server-url",
        "https://openapi-mcp.cn-hangzhou.aliyuncs.com/s/Dm/dm-sending/81a55cf79fab4831b66fcdc7afa20054/mcp"
      ]
    },
    "dm-track": {
      "command": "alibabacloud-mcp-proxy",
      "args": [
        "--server-url",
        "https://openapi-mcp.cn-hangzhou.aliyuncs.com/s/Dm/dm-track/fa0b4ac8ce6941ccbb1e7e2167ba5539/mcp"
      ]
    }
  }
}
```

---

## 4. OAuth Authorization & Consistency Checklist

1. On first tool invocation, the client opens a browser tab to Alibaba Cloud's official OAuth consent page (`aliyun.com`). Sign in with your Alibaba Cloud account or RAM user and approve access.
2. **Keep both servers on the same account**: Because `dm-sending` and `dm-track` authenticate independently, make sure you authorize the **exact same Alibaba Cloud account** in both browser consent prompts; otherwise send actions and tracking queries will look at different accounts.
3. For domain DNS management, sender/reply address CRUD, or IP allowlists (not covered in Phase-1 MCP), configure `aliyun dm` CLI (`>= 3.3.3`) using the Skill's CLI installation guide.
