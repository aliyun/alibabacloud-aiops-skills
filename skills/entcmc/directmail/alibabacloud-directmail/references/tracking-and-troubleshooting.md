# DirectMail Delivery Tracking, Statistics & Bounce Troubleshooting

Use this guide when investigating missing emails, diagnosing bounces/spam rejections, checking batch task progress, summarizing delivery metrics, or managing suppression and block lists.

> **Channel & safety priority**: Follow the Ready-First router in `SKILL.md` — use already-mounted **`dm-track` MCP** (`Dm-20151123-*`, 10 tools, OAuth authenticated) when available in the session, or invoke **`aliyun dm` CLI** (`>= 3.3.3` with `--connect-timeout 10 --read-timeout 30` and `--user-agent`) directly in local Coding Agent environments. Always wrap dynamic CLI arguments in **single quotes (`'...'`)** and escape embedded single quotes as `'\''`. Older `aliyun` CLI builds (`< 3.3.3`) do NOT include `UserSuppression` or `BlockSending` APIs.

---

## Standard Read-Only Diagnostic SOP ("Why Did Recipient X Not Receive the Email?")

Execute Steps 1–4 in strict read-only order before proposing any remediation or mutation:

### Step 1: Query Per-Message Delivery Details (`SenderStatisticsDetailByParam`)
- **Required format rules**:
  - `StartTime` / `EndTime`: `yyyy-MM-dd HH:mm` (time span **≤ 30 days**).
  - `Length`: `1`–`100` (use `NextStart` to paginate).
  - `Status` *(optional)*: omit to inspect all statuses, or filter by `0` (Success), `2` (Invalid Address), `3` (Spam), `4` (Failed).
- Filter by `ToAddress` (and optionally `AccountName` / `TagName`) in the exact region (`x_mcp_region_id` / `--region`).
- **Cross-MCP consistency guard**: If `dm-sending` just sent an email in region `R` but `dm-track` returns 0 records (or completely different senders/tasks), alert the user immediately that `dm-sending` and `dm-track` may be authorized to **different Alibaba Cloud accounts** or queried in different regions.

```bash
# CLI fallback (plugin mode)
aliyun dm sender-statistics-detail-by-param --region cn-hangzhou \
  --start-time '2026-12-13 00:00' --end-time '2026-12-14 23:59' \
  --to-address 'user1@test.com' --length 50
```

### Step 2: Check Tracking & Aggregate Delivery Logs (`GetTrackList` / `GetTrackListByMailFromAndTagName`)
- **Strict time window constraints**:
  - `StartTime` / `EndTime`: format **`yyyy-MM-dd`**.
  - `StartTime` must be within the **last 30 days**.
  - Span between `StartTime` and `EndTime` must be **≤ 7 days** (API rejects larger ranges).
- Use `GetTrackListByMailFromAndTagName` when breaking down by `AccountName` + `TagName`.

```bash
# CLI fallback (plugin mode)
aliyun dm get-track-list --region cn-hangzhou --start-time '2026-12-08' --end-time '2026-12-14'
aliyun dm get-track-list-by-mail-from-and-tag-name --region cn-hangzhou \
  --start-time '2026-12-08' --end-time '2026-12-14' \
  --account-name 'notice@mail.example.com' --tag-name 'Promo2026'
```

### Step 3: Check Bounce / User Suppression List (`ListUserSuppression`)
Emails that previously hard-bounced are automatically suppressed to protect sender reputation.
- Filter by `Address` (exact recipient email or domain).
- Optional time filters: `StartBounceTime` / `EndBounceTime` (or `StartCreateTime` / `EndCreateTime`) in **Unix epoch seconds**, span **≤ 7 days**.
- Record the returned `SuppressionId` if the user later wants to remove an entry.

```bash
# CLI fallback (plugin mode)
aliyun dm list-user-suppression --region cn-hangzhou --address 'bounce@invalid.com' --page-no 1 --page-size 50
```

### Step 4: Check Unsubscribe & Complaint Block List (`ListBlockSending`)
Suppression lists and block lists are **separate mechanisms** — always check BOTH!
- `BlockType` is **required** and accepts two values:
  - `UNSUB` — Recipient previously unsubscribed.
  - `REPORT` — Recipient reported the sender as spam/abuse.
- Query `ListBlockSending` **twice** (once with `BlockType: "UNSUB"`, once with `BlockType: "REPORT"`), filtering by `BlockEmail` (and optionally `SenderEmail`).

```bash
# CLI fallback (plugin mode)
aliyun dm list-block-sending --region cn-hangzhou --block-type UNSUB --block-email 'admin@test.com'
aliyun dm list-block-sending --region cn-hangzhou --block-type REPORT --block-email 'admin@test.com'
```

---

## Batch Task Progress & Summary Statistics

- **Batch task status**: `QueryTaskByParam` (filter by `KeyWord`, `PageNo`, `PageSize`, `Status`) — inspect task execution status, request count, template name, receiver list name, and tag.
- **Aggregated stats by tag/batch**: `SenderStatisticsByTagNameAndBatchID` (requires `StartTime` and `EndTime` in **`yyyy-MM-dd`** format, span **≤ 31 days**, earliest within **last 90 days**; optional `AccountName`, `TagName`, `Domain`, `Esp`, `DedicatedIp`, `DedicatedIpPoolId`) — summarize total requests, delivered count, failed/invalid/spam counts, and delivery rate.

```bash
# CLI fallback (plugin mode)
aliyun dm query-task-by-param --region cn-hangzhou --page-no 1 --page-size 20
aliyun dm sender-statistics-by-tag-name-and-batch-id --region cn-hangzhou \
  --start-time '2026-12-08' --end-time '2026-12-14'
```

---

## Common Delivery Failure & Bounce Code Quick Reference

| Signal / Error Pattern | Root Cause | Recommended Action |
| :--- | :--- | :--- |
| `Status: 0` (`250 Send Mail OK` / `SendOk`) | Remote MX server accepted the message. | DirectMail delivered successfully. Ask recipient to check Spam/Junk folder, inbox rules, or corporate gateway quarantine. |
| `Status: 4` · `SysOutDnsResolveFail` (`526 No data by dns resolve`) | Recipient domain has no valid MX/A DNS record or typo in domain name. | Verify recipient email spelling; do not retry blindly until recipient fixes domain DNS. |
| `Status: 2` (Invalid Address) / `550 5.1.1 User unknown` / `Mailbox unavailable` | Mailbox does not exist, disabled, or typo in address (e.g., WeCom/QQ bounce `20057`). | Remove bad address from recipient list; do NOT remove from suppression list unless recipient confirms mailbox was recreated. |
| `Status: 3` (Spam) / `550 ... SPF/DKIM/DMARC` | Missing or failing SPF/DKIM/DMARC authentication, or spammy content/links. | Run `aliyun dm desc-domain --region <region> --domain-id <DomainId> --require-real-time-dns-records true` to verify SPF/DKIM/DMARC; review subject/HTML content and link reputation. |
| `421` / `450` / `451` Temporary deferral (e.g., Gmail/QQ rate-limit) | Remote ESP throttled volume or cold domain/IP reputation. | DirectMail retries transient errors automatically; smooth sending bursts, separate `trigger` and `batch` streams, and verify DMARC/DKIM. |
| Listed in `ListUserSuppression` | Previously hard-bounced or manually suppressed. | Confirm mailbox is now valid before removing via `RemoveUserSuppression`. |
| Listed in `ListBlockSending` (`UNSUB` / `REPORT`) | Recipient clicked unsubscribe or marked spam. | **Compliance warning**: Only unblock if the recipient explicitly requested re-subscription; unblocking spam reporters risks domain/account reputation penalties. |

---

## Mutating Remediation Actions (Explicit Confirmation Required)

Never invoke these write APIs without presenting the exact target object and impact and getting explicit user approval:

1. **Add to Suppression List (`CreateUserSuppression`)**: Pass `Address` (`--address` in CLI). Prevents future sends to a known-bad address or domain.
2. **Remove from Suppression List (`RemoveUserSuppression`)**:
   - **Must pass `SuppressionIds`** (`--suppression-ids` in CLI — comma-separated numeric IDs retrieved from `ListUserSuppression`, NOT raw email strings).
3. **Unblock Sending (`UnblockSending`)**:
   - Requires ALL three fields: `BlockType` (`UNSUB` or `REPORT`), `BlockEmail`, and `SenderEmail`.
   - Always warn the user about spam/compliance impact if `BlockType` is `REPORT`.
4. **Legacy Invalid Address Query/Cleanup (CLI only)**:
   - `aliyun dm query-invalid-address --region <region>` / `aliyun dm delete-invalid-address --region <region> --to-address <email>` (confirmation required before deletion).

```bash
# CLI fallback (plugin mode — append --connect-timeout 10 --read-timeout 30 and --user-agent per SKILL.md)
aliyun dm create-user-suppression --region cn-hangzhou --address 'bounce@invalid.com'
aliyun dm remove-user-suppression --region cn-hangzhou --suppression-ids '59511'
aliyun dm unblock-sending --region cn-hangzhou \
  --block-type UNSUB --block-email 'admin@test.com' --sender-email 'notice@mail.example.com'
aliyun dm query-invalid-address --region cn-hangzhou --length 50
aliyun dm delete-invalid-address --region cn-hangzhou --to-address 'dead@old.com'
```
