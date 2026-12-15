# RAM Policies for Alibaba Cloud DirectMail (`alibabacloud-directmail`)

Follow the principle of least privilege. Assign only the policy tier that matches the agent's or RAM user's role.

---

## Required Permissions (`required_permissions` — One Action Per Line)

All 48 DirectMail OpenAPI actions used by this Skill are enumerated below (one `dm:<Action>` per row, no action wildcards):

| `required_permissions` (`dm:<Action>`) | Purpose | Minimum Tier |
| :--- | :--- | :--- |
| `dm:DescAccountSummary` | Read account status, quota levels, and resource counts | Tier 1 (Read-Only) |
| `dm:QueryDomainByParam` | List sending domains in a region | Tier 1 (Read-Only) |
| `dm:DescDomain` | Read DNS verification records and real-time SPF/DKIM/DMARC/MX status | Tier 1 (Read-Only) |
| `dm:QueryMailAddressByParam` | List configured sender addresses and send types | Tier 1 (Read-Only) |
| `dm:QueryTaskByParam` | List batch send tasks and execution status | Tier 1 (Read-Only) |
| `dm:SenderStatisticsByTagNameAndBatchID` | Query aggregated delivery statistics by tag or batch ID | Tier 1 (Read-Only) |
| `dm:SenderStatisticsDetailByParam` | Query per-message delivery details and bounce statuses | Tier 1 (Read-Only) |
| `dm:GetTrackList` | Query aggregated open/click tracking metrics | Tier 1 (Read-Only) |
| `dm:GetTrackListByMailFromAndTagName` | Query tracking metrics filtered by sender address and tag | Tier 1 (Read-Only) |
| `dm:ListUserSuppression` | List bounce-suppressed recipient addresses | Tier 1 (Read-Only) |
| `dm:ListBlockSending` | List unsubscribed (`UNSUB`) and spam-reported (`REPORT`) recipients | Tier 1 (Read-Only) |
| `dm:SingleSendMail` | Send a single transactional or triggered email | Tier 2 (Sending) |
| `dm:BatchSendMail` | Launch a bulk templated email send to a recipient list | Tier 2 (Sending) |
| `dm:SendTestByTemplate` | Send a single template preview email to a test inbox | Tier 2 (Sending) |
| `dm:CreateTemplate` | Create a new email template for approval | Tier 2 (Sending) |
| `dm:ModifyTemplate` | Update an existing email template | Tier 2 (Sending) |
| `dm:DeleteTemplate` | Delete an unused email template | Tier 2 (Sending) |
| `dm:DescTemplate` | Read template subject, HTML/text content, and approval status | Tier 2 (Sending) |
| `dm:QueryTemplateByParam` | List email templates in a region | Tier 2 (Sending) |
| `dm:CreateReceiver` | Create a recipient list container | Tier 2 (Sending) |
| `dm:DeleteReceiver` | Delete a recipient list | Tier 2 (Sending) |
| `dm:QueryReceiverByParam` | List recipient lists and upload status | Tier 2 (Sending) |
| `dm:QueryReceiverDetail` | Inspect recipient addresses inside a recipient list | Tier 2 (Sending) |
| `dm:SaveReceiverDetail` | Append recipient email records to a recipient list | Tier 2 (Sending) |
| `dm:DeleteReceiverDetail` | Remove recipient email records from a recipient list | Tier 2 (Sending) |
| `dm:CreateTag` | Create a sending tag for delivery statistics grouping | Tier 2 (Sending) |
| `dm:ModifyTag` | Rename or update an existing sending tag | Tier 2 (Sending) |
| `dm:DeleteTag` | Delete an obsolete sending tag | Tier 2 (Sending) |
| `dm:QueryTagByParam` | List configured sending tags | Tier 2 (Sending) |
| `dm:CreateUserSuppression` | Add a known-bad address or domain to the bounce suppression list | Tier 3 (Admin) |
| `dm:RemoveUserSuppression` | Remove suppression entries by `SuppressionIds` | Tier 3 (Admin) |
| `dm:UnblockSending` | Unblock an `UNSUB` or `REPORT` recipient for a sender address | Tier 3 (Admin) |
| `dm:CreateDomain` | Register a new sending domain | Tier 3 (Admin) |
| `dm:CheckDomain` | Trigger DNS ownership and authentication verification for a domain | Tier 3 (Admin) |
| `dm:DeleteDomain` | Delete an unused sending domain | Tier 3 (Admin) |
| `dm:CreateMailAddress` | Create a `trigger` or `batch` sender address | Tier 3 (Admin) |
| `dm:ModifyMailAddress` | Update sender address settings or SMTP password | Tier 3 (Admin) |
| `dm:DeleteMailAddress` | Delete an unused sender address | Tier 3 (Admin) |
| `dm:ModifyPWByDomain` | Reset SMTP password by sending domain | Tier 3 (Admin) |
| `dm:CheckReplyToMailAddress` | Send verification email for a configured reply-to address | Tier 3 (Admin) |
| `dm:ApproveReplyMailAddress` | Complete reply-to address verification using a validated ticket | Tier 3 (Admin) |
| `dm:GetIpProtection` | Query whether account IP Protection is enabled | Tier 3 (Admin) |
| `dm:UpdateIpProtection` | Enable (`1`) or disable (`0`) IP Protection | Tier 3 (Admin) |
| `dm:AddIpfilter` | Add an allowed caller IP to the IP Protection allowlist | Tier 3 (Admin) |
| `dm:GetIpfilterList` | List allowed caller IPs in the IP Protection allowlist | Tier 3 (Admin) |
| `dm:DeleteIpfilterByEdmId` | Remove an allowlist IP entry by ID | Tier 3 (Admin) |
| `dm:QueryInvalidAddress` | List legacy invalid recipient address records | Tier 3 (Admin) |
| `dm:DeleteInvalidAddress` | Delete a legacy invalid recipient address record | Tier 3 (Admin) |

---

## Tier 1: Read-Only Delivery Diagnostics Policy (Recommended for Support / Ops)

Safe for customer support and monitoring agents using `dm-track` MCP without risking accidental sends or deletions:

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "dm:DescAccountSummary",
        "dm:QueryDomainByParam",
        "dm:DescDomain",
        "dm:QueryMailAddressByParam",
        "dm:QueryTaskByParam",
        "dm:SenderStatisticsByTagNameAndBatchID",
        "dm:SenderStatisticsDetailByParam",
        "dm:GetTrackList",
        "dm:GetTrackListByMailFromAndTagName",
        "dm:ListUserSuppression",
        "dm:ListBlockSending"
      ],
      "Resource": "*"
    }
  ]
}
```

---

## Tier 2: Sending & Content Operations Policy (`dm-sending` + `dm-track` Read)

Suitable for daily email operations and automated notification agents without domain/IP admin privileges:

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "dm:SingleSendMail",
        "dm:BatchSendMail",
        "dm:SendTestByTemplate",
        "dm:CreateTemplate",
        "dm:ModifyTemplate",
        "dm:DeleteTemplate",
        "dm:DescTemplate",
        "dm:QueryTemplateByParam",
        "dm:CreateReceiver",
        "dm:DeleteReceiver",
        "dm:QueryReceiverByParam",
        "dm:QueryReceiverDetail",
        "dm:SaveReceiverDetail",
        "dm:DeleteReceiverDetail",
        "dm:CreateTag",
        "dm:ModifyTag",
        "dm:DeleteTag",
        "dm:QueryTagByParam",
        "dm:QueryMailAddressByParam",
        "dm:DescAccountSummary",
        "dm:QueryTaskByParam",
        "dm:SenderStatisticsByTagNameAndBatchID",
        "dm:SenderStatisticsDetailByParam",
        "dm:GetTrackList",
        "dm:GetTrackListByMailFromAndTagName",
        "dm:ListUserSuppression",
        "dm:ListBlockSending"
      ],
      "Resource": "*"
    }
  ]
}
```

---

## Tier 3: Full DirectMail Skill Policy (Includes Domain, Address, Suppression & IP Admin)

Use only for dedicated infrastructure/platform administrators managing domains, sender addresses, IP allowlists, and suppression/block list remediation:

```json
{
  "Version": "1",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": [
        "dm:SingleSendMail",
        "dm:BatchSendMail",
        "dm:SendTestByTemplate",
        "dm:CreateTemplate",
        "dm:ModifyTemplate",
        "dm:DeleteTemplate",
        "dm:DescTemplate",
        "dm:QueryTemplateByParam",
        "dm:CreateReceiver",
        "dm:DeleteReceiver",
        "dm:QueryReceiverByParam",
        "dm:QueryReceiverDetail",
        "dm:SaveReceiverDetail",
        "dm:DeleteReceiverDetail",
        "dm:CreateTag",
        "dm:ModifyTag",
        "dm:DeleteTag",
        "dm:QueryTagByParam",
        "dm:QueryMailAddressByParam",
        "dm:DescAccountSummary",
        "dm:QueryTaskByParam",
        "dm:SenderStatisticsByTagNameAndBatchID",
        "dm:SenderStatisticsDetailByParam",
        "dm:GetTrackList",
        "dm:GetTrackListByMailFromAndTagName",
        "dm:ListUserSuppression",
        "dm:CreateUserSuppression",
        "dm:RemoveUserSuppression",
        "dm:ListBlockSending",
        "dm:UnblockSending",
        "dm:CreateDomain",
        "dm:DescDomain",
        "dm:CheckDomain",
        "dm:QueryDomainByParam",
        "dm:DeleteDomain",
        "dm:CreateMailAddress",
        "dm:ModifyMailAddress",
        "dm:DeleteMailAddress",
        "dm:ModifyPWByDomain",
        "dm:ApproveReplyMailAddress",
        "dm:CheckReplyToMailAddress",
        "dm:GetIpProtection",
        "dm:UpdateIpProtection",
        "dm:AddIpfilter",
        "dm:GetIpfilterList",
        "dm:DeleteIpfilterByEdmId",
        "dm:QueryInvalidAddress",
        "dm:DeleteInvalidAddress"
      ],
      "Resource": "*"
    }
  ]
}
```

> **Static MCP proxy note**: When accessing hosted Alibaba Cloud OpenAPI MCP servers from headless/CI environments using pre-installed `alibabacloud-mcp-proxy` (`0.2.18`), also attach the managed policy **`AliyunOpenAPIMCPServerStaticCredentialAccess`** to the RAM user/role.
