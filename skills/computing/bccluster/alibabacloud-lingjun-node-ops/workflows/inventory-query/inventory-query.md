# Read-only Query (inventory-query)

## Trigger
The user queries Lingjun nodes / clusters / node groups / images and other resource information.

## Usage

All read-only queries go through the unified `query` entry point:

```bash
source "$LJ_SKILL_DIR/lib/lj_init.sh" && query <region> <subcmd> [args...]
```

## Available subcommands

| Subcommand | Description | Example |
|--------|------|------|
| `cluster-nodes <cid>` | list every node in a cluster | `query cn-wulanchabu cluster-nodes i119...` |
| `node-describe <nid>` | node detail | `query cn-wulanchabu node-describe e01-cn-...` |
| `hyper-nodes <cid>` | list hyper nodes in a cluster | `query cn-wulanchabu hyper-nodes i119...` |
| `hyper-node-describe <id>` | hyper-node detail | `query cn-wulanchabu hyper-node-describe ...` |
| `node-groups <cid>` | list node groups | `query cn-wulanchabu node-groups i119...` |
| `node-group-describe <gid>` | node-group detail | `query cn-wulanchabu node-group-describe ...` |
| `images` | list available images | `query cn-wulanchabu images` |
| `tag-resources [flags]` | list tags | `query cn-wulanchabu tag-resources --resource-id ...` |
| `task <tid>` | task status | `query cn-wulanchabu task t-xxx` |
| `invocations <iid>` | command execution results | `query cn-wulanchabu invocations inv-xxx` |

## Constraints
- region is required as the first argument
- read-only queries do not need safe_mutate; they go directly through safe_aliyun
- the Agent presents the query output to the user; pasting raw JSON is forbidden
