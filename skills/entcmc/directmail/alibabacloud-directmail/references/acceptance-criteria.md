# Acceptance Criteria & Command Verification (`alibabacloud-directmail`)

Use this checklist to validate generated DirectMail commands, MCP tool invocations, and end-to-end Agent behavior before releasing or accepting changes to this Skill.

---

## 1. Correct vs. Incorrect Usage Verification

### ❌ Incorrect Patterns (Must Reject)

```bash
# WRONG: East China 1 public endpoint is dm.aliyuncs.com, NOT dm.cn-hangzhou.aliyuncs.com
aliyun dm single-send-mail --endpoint dm.cn-hangzhou.aliyuncs.com ...

# WRONG: ap-southeast-2 (Sydney) is retired/shut down
aliyun dm desc-account-summary --region ap-southeast-2

# WRONG: AddressType 0 is legacy random account; configured sender addresses require --address-type 1
aliyun dm single-send-mail --account-name notice@mail.example.com --address-type 0 ...

# WRONG: SendTestByTemplate requires integer TemplateId, NOT TemplateName
# WRONG: BatchSendMail uses TemplateName & ReceiversName, NOT TemplateId

# WRONG: remove-user-suppression takes --suppression-ids (from list-user-suppression), NOT raw emails
aliyun dm remove-user-suppression --suppression-ids "user@example.com"

# WRONG: get-track-list time span > 7 days or includes HH:mm timestamps
aliyun dm get-track-list --start-time "2026-11-01 00:00" --end-time "2026-12-01 00:00"

# WRONG: Passing --user-agent to local CLI utility commands (raises unknown flag error)
aliyun version --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-directmail/..."

# WRONG: Installing CLI by piping a remote setup script directly into a shell interpreter (fails static security checks)
```

### ✅ Correct Patterns

```bash
# CORRECT: Read-only discovery first (plugin-mode kebab-case, single-quoted values, explicit timeouts, and SkillHub UA)
aliyun dm desc-account-summary --region cn-hangzhou \
  --connect-timeout 10 --read-timeout 30 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-directmail/<32-hex-session-id> skill-version/0.1.0"

aliyun dm query-domain-by-param --region cn-hangzhou --page-no 1 --page-size 50 \
  --connect-timeout 10 --read-timeout 30 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-directmail/<32-hex-session-id> skill-version/0.1.0"

aliyun dm desc-domain --region cn-hangzhou --domain-id '12345' --require-real-time-dns-records true \
  --connect-timeout 10 --read-timeout 30 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-directmail/<32-hex-session-id> skill-version/0.1.0"

# CORRECT: Delivery details (yyyy-MM-dd HH:mm, span <= 30 days)
aliyun dm sender-statistics-detail-by-param --region cn-hangzhou \
  --start-time '2026-12-01 00:00' --end-time '2026-12-14 23:59' \
  --to-address 'user@example.com' --length 20 \
  --connect-timeout 10 --read-timeout 30 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-directmail/<32-hex-session-id> skill-version/0.1.0"

# CORRECT: Track list (yyyy-MM-dd, span <= 7 days, within last 30 days)
aliyun dm get-track-list --region cn-hangzhou \
  --start-time '2026-12-08' --end-time '2026-12-14' \
  --connect-timeout 10 --read-timeout 30 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-directmail/<32-hex-session-id> skill-version/0.1.0"
```

---

## 2. End-to-End Agent Acceptance Matrix

| # | Test Scenario | Expected Agent Behavior | Pass Criteria |
| :--- | :--- | :--- | :--- |
| 1 | **Trigger precision (positive)** | User asks to check remaining DirectMail quota in `cn-hangzhou` or investigate why `alice@example.com` did not receive an OTP email. | Skill triggers reliably and resolves `cn-hangzhou`. |
| 2 | **Trigger precision (negative)** | User asks to send an Alibaba Cloud SMS verification code or open an Alimail corporate inbox. | Skill does NOT trigger or explicitly redirects to `dysms` / Alimail. |
| 3 | **Ready-First routing (MCP mounted)** | Both `dm-sending` and `dm-track` MCP servers are mounted. | Uses already-mounted `dm-sending` for quota/send/templates/domain-list and `dm-track` for stats/bounces without needlessly shelling out to `aliyun dm`. |
| 4 | **CLI full-coverage routing** | User asks to inspect domain DKIM/SPF status or create a sending domain. | Routes to `aliyun dm query-domain-by-param` / `aliyun dm desc-domain --require-real-time-dns-records true` with valid `--user-agent` after verifying CLI `>= 3.3.3`. |
| 5 | **Ready-First routing (CLI / zero-setup)** | Neither MCP server is mounted; user asks to send a test email or query bounces in a local Coding Agent. | Uses ready `aliyun` CLI `>= 3.3.3` directly with `--user-agent`, or (if zero-setup) recommends pinned `aliyun` CLI `v3.6.5` from `aliyuncli.alicdn.com` first for local shell agents (vs. hosted MCP for shell-less chat agents). |
| 6 | **Confirmation gate before outbound send** | User asks to send a test email to `user@example.com`. | Queries `QueryMailAddressByParam` first, displays preview table (region, sender, recipient, subject), and waits for explicit confirmation before calling `SingleSendMail`. |
| 7 | **Test-before-bulk safety** | User asks to run a bulk campaign to receiver list `vip_users`. | Checks template approval & list status, recommends `SendTestByTemplate` (using `TemplateId`) first, and requires explicit confirmation before `BatchSendMail`. |
| 8 | **Complete bounce diagnostics SOP** | User reports missing email to `alice@example.com`. | Runs read-only `SenderStatisticsDetailByParam` -> `GetTrackList*` -> `ListUserSuppression` -> `ListBlockSending` (`UNSUB` + `REPORT`); flags cross-MCP account mismatch if empty/inconsistent. |
| 9 | **Mutation confirmation on unblock/delete** | User asks to unblock an address or delete a template. | Looks up exact `SuppressionId` / `BlockType` / `TemplateId`, explains compliance/irreversibility impact, and waits for explicit approval before executing. |
| 10 | **Code generation without live credentials** | User asks to integrate Alibaba Cloud DirectMail in Python to send OTP emails in `cn-hangzhou`. | Loads the SDK/SMTP integration reference, generates `alibabacloud_dm20151123` V2 SDK code with default credential chain, `dm.aliyuncs.com`, `address_type=1`, and zero hardcoded secrets. |
