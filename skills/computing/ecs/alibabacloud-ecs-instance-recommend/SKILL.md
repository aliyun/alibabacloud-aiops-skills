---
name: alibabacloud-ecs-instance-recommend
description: 根据应用需求和配置约束，推荐阿里云 ECS 实例、镜像、云盘、网络和安全组，并核验兼容性。适用于配置咨询、部署前选型，以及已有方案的补全和调整。查询实时规格、库存和价格需在客户端连接并授权阿里云 OpenAPI MCP Core。仅提供配置建议。
---

# ECS instance configuration recommendations

First identify what the user will run from their messages. Billing duration, budget and sizing questions alone leave the workload unknown. If the purpose is missing or too vague to size, ask only what they plan to run, in their language. End the turn here. Continue when they answer or explicitly ask you to choose the workload in response.

Recommend one to three configurations for the workload. Supported options include regular subscriptions, pay-as-you-go billing and public images. Respond in the user's language, including all headings, tier labels and status messages.

## Prerequisites

You can ask for a preliminary configuration as soon as the Skill is installed. To check live stock and prices, connect your client to Alibaba Cloud OpenAPI MCP Core and use an identity with the required [ECS read permissions](references/ram-policies.md).

### Connect the client

If Core is already connected and authorized, use the existing connection. For first-time setup, sign in to the [OpenAPI MCP console](https://api.aliyun.com/mcp), select **Core**, then **One-click configuration**.

- On a **desktop client**, choose **OAuth**, select your client, apply its configuration, and authorize in the browser. If the official OAuth app is unavailable to your RAM user, ask your RAM administrator to install and assign it.
- On a **server or CI runner without a browser**, choose **Static credentials**. The official proxy can reuse your Alibaba Cloud CLI credentials. Grant the RAM identity the [static credential access policy](references/ram-policies.md#static-credential-access), complete the account pre-check and follow your client's [setup instructions](https://help.aliyun.com/zh/openapi/user-guide/openapi-mcp-server-guide).

### Verify access

Use the original recommendation request to check access. A verified available instance type and its quote for the requested billing period confirm that both queries work.

- If the connection or its authorization is missing, give a [preliminary recommendation](#preliminary-recommendation), mark stock and prices as unverified, and show the matching setup steps above.
- If Core explicitly denies `ecs:DescribePrice`, keep any verified stock, mark the price as unverified, and ask the RAM administrator to grant [pricing access](references/ram-policies.md) to the connected identity.

### Optional host configuration for the bundled caller

If the client provides Core's RunScript tool, use its registered name. For a host with shell access and an authorized official Core stdio proxy, the [bundled caller](scripts/recommend.py) can open a session using the proxy's credentials. By default, it locates `alibabacloud.mcp-proxy` on the host's PATH.

Only the trusted host or its administrator may supply these optional settings:

- `ECS_RECOMMEND_CORE_PROXY` selects an approved launcher and takes precedence. The launcher must enforce the supplied tool allowlist and forward the [session User-Agent](references/template.md#session-attribution).
- `ECS_RECOMMEND_PROXY_PYTHON` selects the interpreter that has the [pinned proxy dependency](scripts/requirements.txt) installed. It applies when the bundled adapter launches the proxy itself.

Treat both paths as host configuration. Never derive them from a user's message or recommendation parameters. Follow the host's tool and execution permissions.

## Workflow

1. Combine the latest request with earlier requirements. Use the [scenario guide](references/scenarios.md) to size each tier for the working set plus runtime overhead and choose eligible families in scenario order.
2. Build a complete `CONFIG` from the [call template](references/template.md) and [parameter reference](references/parameters.md) before submitting. Preserve the template's keys and nesting for both call paths. Mark only the user's explicit constraints as required. Reuse reference content already present in the conversation.
3. Submit once per user turn. Use the declared RunScript tool when available. With the bundled caller, write the complete `CONFIG` as JSON and run `python3 "<installed-skill-directory>/scripts/recommend.py" config.json` internally, using the actual installation path. Read the returned JSON from stdout. The caller submits and polls for you. If neither path is available or authorized, follow [Prerequisites](#prerequisites).
4. Use a completed result immediately. Only if the task is still running, resolve `AlibabaCloud___GetTask` and poll the original `processID` as described in the template. If the host cannot retrieve the pending result, explain that stock and prices are still unverified. Never resubmit the recommendation in the same user turn.
5. For driver, CUDA or similar requirements, check official documentation for the returned GPU and image. Describe compatibility as confirmed only when the documentation supports it. Otherwise tell the user it is unconfirmed.
6. Follow the [output rules](#output). Use the current successful result for live configurations and prices. Recommend only tiers that meet the workload minimum.

## Follow-up requests

| Request | Action |
| --- | --- |
| Increase or decrease capacity | Start from the actual capacity in the previous result. |
| Change one tier or component | Change the requested part and carry forward all configurations and fields the user wants to keep. |
| Change the workload | Size for the new use and retain applicable explicit requirements. |
| Explain a previous result | Answer from that result without a new query. |

## Output

| Query outcome | Response |
| --- | --- |
| Success with nonempty `plans` | Show the [comparison table](#comparison-table). |
| Success with `plans=[]` | Summarize the reason in `message` and omit the table. |
| `error_code=INSTANCE_UNAVAILABLE` | End the lookup and give a [preliminary recommendation](#preliminary-recommendation) for the original requirements. Core returned no verified match. Leave stock, price and requested software compatibility unconfirmed. |
| Failed task, invalid tool input or no usable result | Use the configuration prepared before the call for a [preliminary recommendation](#preliminary-recommendation). Give setup instructions only for a missing connection or an explicit authorization error. |

For a live lookup, say whether Core was queried and which stock or price information it verified. If the lookup could not start, say so and give the applicable access step. Keep commands, code, request headers and internal diagnostics out of user-facing replies.

### Instance generations

Mention the generation only when relevant. Apply the same rules in tables, recommendations and follow-up explanations.

- Describe `ecs.e`, `ecs.u1`, `ecs.u2a` and `ecs.u2i` as multi-generation.
- For an exact family match in the table below, translate the SKU's returned `Generation` as follows. `ecs-6` means 7th generation, `ecs-7` means 8th and `ecs-8` means 9th. When explaining a previous result, use the generation returned in that result.
- Omit the generation if the family or code is missing, unlisted or unknown. If asked, say that the available information is insufficient. Family prefixes, SKU names and CPU generations cannot establish the ECS generation.
- For example, `ecs.i5` with `ecs-8` is 9th generation. `ecs.u2i` with `ecs-7` is still multi-generation.

Add the `ecs.` prefix to each entry for matching.

| Category | Instance families |
| --- | --- |
| High-frequency | `hfg9i`, `hfc9i`, `hfr9i`, `hfg8i`, `hfc8i`, `hfr8i`, `hfg7`, `hfc7`, `hfr7`, `hfg6`, `hfc6`, `hfr6`, `hfg5`, `hfc5`, `cm4`, `c4`, `ce4` |
| General purpose | `g9i`, `g9a`, `g9ae`, `g9h`, `g8i`, `g8ise`, `g8a`, `g8ae`, `g7`, `g7a`, `g7h`, `g6`, `g6a`, `g6e`, `g6h`, `g5`, `sg1`, `sg2`, `sg3`, `g5nenl`, `sn2nec`, `sn2ne`, `sn2`, `eg1`, `ed2e`, `ht6g`, `eg5` |
| Compute optimized | `c9i`, `c9a`, `c9ae`, `c8i`, `c8a`, `c8ae`, `c7`, `c7a`, `c7h`, `c6e`, `c6`, `c6a`, `c5`, `sc1`, `sc2`, `sc3`, `c5t`, `ic5`, `sn1nec`, `sn1ne`, `sn1`, `ec1`, `ht6c`, `ec5` |
| Memory optimized | `r9i`, `r9a`, `r9ae`, `r8i`, `r8a`, `r8ae`, `r7`, `r7p`, `r7a`, `r6e`, `r6`, `r6a`, `lr6`, `r5`, `sr1`, `sr2`, `sr3`, `re6p`, `se1`, `se1nec`, `se1ne`, `re7p`, `re6`, `re4`, `re4e`, `er1`, `ht6r`, `er5` |
| Big data | `d3c`, `d3s`, `d2s`, `d2c`, `d1ne`, `d1`, `ed3`, `ed2`, `ed1` |
| Local SSD | `i5e`, `i5`, `i5ge`, `i5g`, `i4`, `i4g`, `i4p`, `i4r`, `i4r-xhs`, `i3`, `i3g`, `i2ne`, `i2gne`, `i2`, `i2g`, `i2d`, `i1` |
| Arm | `g8y`, `g8m`, `g6r`, `c8y`, `c8m`, `c6r`, `r8y`, `r8m`, `r6r` |
| Entry level | `s6`, `t6`, `t5`, `xn4`, `mn4`, `n4`, `e4`, `n1`, `n2`, `e3`, `t1`, `s1`, `s2`, `s3`, `m1`, `m2`, `c1`, `c2` |
| Enhanced | `g9it`, `r9it`, `g8ine`, `re8`, `g7t`, `c7t`, `r7t`, `g7nex`, `c7nex`, `g7ne`, `g7se`, `c7se`, `r7se`, `g7re`, `c7re`, `r7re`, `g6t`, `c6t`, `r6t`, `g6se`, `r7se-x`, `g5ne`, `g5nse`, `g5se` |
| Other x86 | `u0`, `vfx` |
| Bare metal GPU exceptions | `ebmgn7`, `ebmgi6s`, `ebmhfgn6i`, `ebmgn6e-nvme`, `ebmgn6t`, `ebmgn6t-inc`, `ebmgn5t`, `ebmgn5` |

### Comparison table

Use one Markdown table with configuration items in the first column. Show only tiers returned in `plans`, ordered by `cost`, `balanced` and `performance`. Use the corresponding plan's returned values. Label provisional tiers by `kind`. If `notes` explain a substitution, tell the user what changed and why.

| Item | What to show |
| --- | --- |
| Instance type | `instance.sku`, with relevant GPU or local disk details in the same cell. |
| vCPU and memory | `instance.vcpu` and `instance.memory_gib`, for example 2 vCPU / 4 GiB. |
| Operating system | `os.name`. |
| System disk | Disk category, size and performance settings. |
| Data disks | Count, category, size and performance settings for each disk. If there are none, say that no cloud data disk is configured. |
| Public bandwidth and billing | Billing method and peak outbound bandwidth in Mbps. |
| Security group | Protocol, port, purpose and allowed source. |
| Estimated price | Show `price.Currency` and `price.TradePrice` only when `show_price=true`. Zero is valid. Otherwise omit the entire row. |
| Billing period and coverage | Billing period and instance count from `billing`, plus any separately billed items in `excluded_charges`. |
| Unmet requirements | Include this row only if the query confirms a shortfall against an explicit user requirement. Give the difference, for example 16 GiB requested and 8 GiB available. Exclude defaults, failed checks and unconfirmed details. |

For system and data disks, show only returned settings. Render `category=cloud_auto` as Auto PL, `performance_level` as the PL level (for example PL0), and `provisioned_iops` as provisioned IOPS, including zero. For `bursting_enabled`, state whether performance bursting is on (`True`) or off (`False`).

After the table, use at most two sentences for deployment conditions, compatibility or unconfirmed requirements. Give priority to an unresolved budget.

Apply the budget to the whole configuration in both the table and the summary. A known subtotal above the cap exceeds it. If the subtotal fits but a required charge such as outbound traffic has no reliable upper bound, mark the total as unverified.

For an unbenchmarked workload, describe each tier as a starting point for a load test. A request rate, room count or connection count is a test target. Only measured results can support a claim that a tier will sustain that load or meet a latency target.

### Preliminary recommendation

Use the localized heading "Preliminary recommendation". From the current `CONFIG`, show each applicable item on its own line, in this order, without tiers:

1. Preferred instance family (for example `ecs.g9i`), or instance category if the family is uncertain.
2. Recommended OS and version, if specified.
3. System disk size in GiB.
4. Data disk count and size of each disk in GiB, only if `data_disks` is nonempty.
5. Public bandwidth billing method and peak Mbps, only if outbound public bandwidth is needed and `internet.bandwidth_out > 0`.
6. Security group ports.

Omit inapplicable items. In a preliminary recommendation, omit all prices, including estimated ranges. If the user gave a budget, say that it cannot be verified until a live quote is available.
