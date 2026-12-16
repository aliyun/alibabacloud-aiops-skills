# DirectMail Sending Workflows (Single, Template, Bulk & Lists)

Use this guide for single triggered emails (`SingleSendMail`), template lifecycle management, recipient lists, tags, template test sends (`SendTestByTemplate`), and bulk templated sends (`BatchSendMail`).

> **Channel & safety priority**: Follow the Ready-First router in `SKILL.md` — use already-mounted **`dm-sending` MCP** (`Dm-20151123-*`, 21 tools, OAuth authenticated) when available in the session, or invoke **`aliyun dm` CLI** (`>= 3.3.3` with `--connect-timeout 10 --read-timeout 30` and `--user-agent`) directly in local Coding Agent environments. Always wrap dynamic CLI values (especially HTML bodies, subjects, templates, and JSON arrays) in **single quotes (`'...'`)** and escape embedded single quotes as `'\''` to prevent shell injection. Remember: older `aliyun` CLI builds (`< 3.3.3`) do NOT include Template APIs.

---

## Mandatory Pre-Send Discovery & Confirmation Protocol

Before calling **any** send or delete API:

1. **Discover live resources (read-only, run immediately)**:
   - `DescAccountSummary` — check account status and remaining daily/monthly quota.
   - `QueryMailAddressByParam` — list verified sender addresses and note each address's `Sendtype` (`trigger` vs `batch`).
   - For bulk/template workflows, also run `QueryTemplateByParam`, `QueryReceiverByParam`, and `QueryTagByParam`.
2. **Collect missing inputs in ONE question set**: Ask only for missing fields (region, sender address, recipient(s) or list name, subject/body or template).
3. **Present a preview table and wait for explicit approval** before calling `SingleSendMail`, `BatchSendMail`, or any `Delete*` API:

| Field | Value to Confirm |
| :--- | :--- |
| Region (`RegionId`) | e.g., `cn-hangzhou` |
| API / Mode | `SingleSendMail` (single) or `BatchSendMail` (bulk) |
| Sender Address (`AccountName`) | e.g., `notice@mail.example.com` (`Sendtype`: `trigger` / `batch`) |
| Target Recipient(s) / List | e.g., `user@example.com` or `ReceiversName: vip_users` (count) |
| Subject / Template | e.g., `Subject` or `TemplateName` (`TemplateId`) |
| Tag / Tracking | `TagName`, `ClickTrace` (`0` or `1`) |

---

## Workflow A: Single Triggered Email (`SingleSendMail`)

Use `SingleSendMail` for verification codes, account alerts, order confirmations, and one-off notifications.

### Key Verified Parameters
- `AccountName` *(required)*: Verified sender address (`Sendtype=trigger` recommended).
- `AddressType` *(required)*: Always pass `1` for configured console sender addresses (`0` is legacy random account).
- `ReplyToAddress` *(required, boolean)*: Set `true` only if a verified reply-to address is configured on `AccountName`; otherwise `false`.
- `ToAddress` *(required)*: Recipient email address(es).
- `Subject`, `HtmlBody` and/or `TextBody`: Provide clean HTML and/or plain text.
- Optional controls: `FromAlias` (display name), `TagName`, `ClickTrace` (`"1"` to enable tracking, `"0"` default), `ReplyAddress`, `ReplyAddressAlias`, `BccAddress`, `UnSubscribeLinkType` (`default` / `disabled`), `UnSubscribeFilterLevel` (`default` / `disabled` / `mailfrom` / `mailfrom_domain` / `edm_id`).

### MCP Call Pattern (`dm-sending`)
Invoke `Dm-20151123-SingleSendMail` with `x_mcp_region_id: "<region>"`.

### CLI Fallback Pattern (`aliyun dm` plugin mode)
```bash
aliyun dm single-send-mail --region cn-hangzhou \
  --account-name 'notice@mail.example.com' \
  --address-type 1 \
  --reply-to-address false \
  --to-address 'user@example.com' \
  --subject 'Order Confirmation' \
  --html-body '<p>Your order has been confirmed.</p>'
```

---

## Workflow B: Template, Recipient List & Tag Lifecycle

Prefer `dm-sending` MCP tools when mounted; when falling back to `aliyun dm` CLI (`>= 3.3.3`), use the verified plugin-mode commands below directly (append `--user-agent` per `SKILL.md`).

### 1. Templates (`dm-sending` MCP / `aliyun dm` CLI)
- **List / inspect**: `QueryTemplateByParam` (note: `Status` and `FromType` query filters are deprecated legacy fields — omit them and inspect returned template approval status directly) → `DescTemplate` (requires integer `TemplateId`) to inspect exact subject, body, and variable placeholders.
- **Create / Modify**: `CreateTemplate` (requires `TemplateName`; pass `TemplateSubject`, `TemplateText`, optional `TemplateNickName`) / `ModifyTemplate` (requires `TemplateId`, `TemplateName`; pass updated `TemplateSubject`, `TemplateText`, `TemplateNickName`). Newly created or edited templates require approval before `BatchSendMail` can use them.
- **Delete**: `DeleteTemplate` (requires `TemplateId`) — **requires explicit user confirmation**.

```bash
# CLI fallback (plugin mode)
aliyun dm query-template-by-param --region cn-hangzhou --page-no 1 --page-size 50
aliyun dm desc-template --region cn-hangzhou --template-id '<TemplateId>'
aliyun dm create-template --region cn-hangzhou \
  --template-name 'WelcomeEmail' \
  --template-subject 'Welcome' \
  --template-text '<p>Hello {name}</p>' \
  --template-nick-name 'Support'
aliyun dm modify-template --region cn-hangzhou \
  --template-id '<TemplateId>' \
  --template-name 'WelcomeEmail' \
  --template-subject 'Welcome' \
  --template-text '<p>Updated content</p>' \
  --template-nick-name 'Support'
aliyun dm delete-template --region cn-hangzhou --template-id '<TemplateId>'
```

### 2. Recipient Lists (`dm-sending` MCP / `aliyun dm` CLI)
- **List / inspect**: `QueryReceiverByParam` → `QueryReceiverDetail` (requires `ReceiverId`).
- **Create list**: `CreateReceiver` (requires `ReceiversName` and `ReceiversAlias` — an email-formatted alias under 30 characters — plus optional `Desc`).
- **Append recipients**: `SaveReceiverDetail` (requires `ReceiverId`; pass `Detail` JSON array with up to 500 records per call such as `'[{"e":"user1@test.com"}]'`, or `CustomDetail` such as `'[{"Email":"user1@test.com","CustomData":{"name":"Tom"}}]'`). Validate email syntax before uploading to avoid raising bounce rates.
- **Delete**: `DeleteReceiver` (requires `ReceiverId`) or `DeleteReceiverDetail` (requires `ReceiverId`, optional `Email`) — **requires explicit user confirmation**.

```bash
# CLI fallback (plugin mode)
aliyun dm query-receiver-by-param --region cn-hangzhou --page-no 1 --page-size 50
aliyun dm create-receiver --region cn-hangzhou \
  --receivers-name 'VIPUsers' \
  --receivers-alias 'vipusers@example.net' \
  --desc 'VIP recipient list'
aliyun dm save-receiver-detail --region cn-hangzhou \
  --receiver-id '<ReceiverId>' \
  --detail '[{"e":"user1@test.com"},{"e":"user2@test.com"}]'
aliyun dm query-receiver-detail --region cn-hangzhou --receiver-id '<ReceiverId>' --page-size 50
aliyun dm delete-receiver-detail --region cn-hangzhou --receiver-id '<ReceiverId>' --email 'user1@test.com'
aliyun dm delete-receiver --region cn-hangzhou --receiver-id '<ReceiverId>'
```

### 3. Tags (`dm-sending` MCP / `aliyun dm` CLI)
Tags enable per-stream delivery statistics via `SenderStatisticsByTagNameAndBatchID` and `GetTrackListByMailFromAndTagName`.
- `QueryTagByParam` → `CreateTag` (`TagName`, optional `TagDescription`) / `ModifyTag` (`TagId`, `TagName`, optional `TagDescription`) / `DeleteTag` (`TagId`, **requires confirmation**).

```bash
# CLI fallback (plugin mode)
aliyun dm query-tag-by-param --region cn-hangzhou --page-no 1 --page-size 50
aliyun dm create-tag --region cn-hangzhou --tag-name 'Promo2026' --tag-description 'Promotion campaign'
aliyun dm modify-tag --region cn-hangzhou --tag-id '<TagId>' --tag-name 'Promo2026V2'
aliyun dm delete-tag --region cn-hangzhou --tag-id '<TagId>'
```

---

## Workflow C: Safe Bulk Templated Send (Test First → Then `BatchSendMail`)

Always enforce this two-stage safety sequence:

### Stage 1: Verify & Send Test Email (`SendTestByTemplate`)
1. Confirm `QueryTemplateByParam` + `DescTemplate` shows the template is **approved** and note its integer `TemplateId` and exact `TemplateName`.
2. Confirm `QueryMailAddressByParam` has a `Sendtype=batch` address.
3. Recommend sending a test email to an internal test inbox first via **`SendTestByTemplate`**:
   - **Important parameter difference**: `SendTestByTemplate` takes integer **`TemplateId`** (NOT `TemplateName`), `AccountName`, `Email`, and optional `TemplateParams` (JSON string, e.g. `'{"userName":"Alice"}'`).
4. Wait for the user to verify layout and variable rendering in their test inbox.

```bash
# CLI fallback (plugin mode)
aliyun dm send-test-by-template --region cn-hangzhou \
  --account-name 'batch@mail.example.com' \
  --email 'admin@test.com' \
  --template-id 555 \
  --template-params '{"userName":"Alice"}'
```

### Stage 2: Execute Bulk Send (`BatchSendMail`) — Requires Explicit Confirmation
1. Verify `QueryReceiverByParam` confirms the recipient list (`ReceiversName`) upload is complete and check recipient count via `QueryReceiverDetail`.
2. Present the full confirmation preview (Region, `AccountName`, `TemplateName`, `ReceiversName`, recipient count, `TagName`, `ClickTrace`, `UnSubscribeLinkType`).
3. After explicit user confirmation, invoke `BatchSendMail`:
   - Required: `AccountName`, `AddressType: 1`, `TemplateName`, `ReceiversName` (or inline `TemplateContent` / `Receivers` when supported).
   - Recommended: `TagName` (for downstream stats in `dm-track`), `ClickTrace: "1"` (if user wants open/click tracking), `UnSubscribeLinkType: "default"` and `UnSubscribeFilterLevel: "mailfrom_domain"` (recommended for marketing campaigns to Gmail/Yahoo/Outlook).

```bash
# CLI fallback (plugin mode)
aliyun dm batch-send-mail --region cn-hangzhou \
  --account-name 'batch@mail.example.com' \
  --address-type 1 \
  --template-name 'WelcomeEmail' \
  --receivers-name 'VIPUsers' \
  --tag-name 'Promo2026' \
  --click-trace '1'
```

### Stage 3: Monitor Batch Progress
Immediately after `BatchSendMail` succeeds, query task progress and delivery outcomes via `dm-track` MCP (`QueryTaskByParam` / `SenderStatisticsByTagNameAndBatchID`) or `aliyun dm query-task-by-param` / `aliyun dm sender-statistics-by-tag-name-and-batch-id` using the Skill's delivery tracking workflow.
