# DirectMail Onboarding, Domain DNS Authentication & Sender Setup

Use this guide when setting up Alibaba Cloud DirectMail from scratch, configuring a sending domain (SPF/DKIM/DMARC/MX/CNAME), creating sender or reply-to addresses, or managing IP protection.

> **Channel & safety note**: Domain DNS details/verification/CRUD (`CreateDomain`, `DescDomain`, `CheckDomain`, `DeleteDomain`), sender/reply address CRUD, and IP protection APIs are executed via **`aliyun dm` CLI (`>= 3.3.3`)**. For read-only discovery (`DescAccountSummary`, `QueryDomainByParam`, and `QueryMailAddressByParam`), follow the Ready-First router in `SKILL.md` (use already-mounted **`dm-sending` MCP** or invoke **`aliyun dm` CLI** directly). Always append `--connect-timeout 10 --read-timeout 30` and the required `--user-agent` flag defined in `SKILL.md` to every business `aliyun dm` command, and wrap every dynamic value in **single quotes (`'...'`)** (escaping embedded single quotes as `'\''`) to prevent shell injection.

---

## Step 1: Read-Only Discovery First

Before creating any resource, inspect existing account state, domains, and sender addresses in the target region (for example, `cn-hangzhou` or `ap-southeast-1`):

```bash
# 1. Check account status, quota level, and resource counts (or use dm-sending MCP DescAccountSummary if mounted)
aliyun dm desc-account-summary --region cn-hangzhou

# 2. List existing sending domains (or use dm-sending MCP QueryDomainByParam if mounted)
aliyun dm query-domain-by-param --region cn-hangzhou --page-no 1 --page-size 50

# 3. List existing sender addresses (or use dm-sending MCP QueryMailAddressByParam if mounted)
aliyun dm query-mail-address-by-param --region cn-hangzhou --page-no 1 --page-size 50
```

Skip any step whose target domain or sender address already exists and is verified (`DomainStatus` verified / active). Never re-create an existing domain or sender address blindly.

---

## Step 2: Add and Verify a Sending Domain (SPF / DKIM / DMARC / MX / CNAME)

> **Best practice**: Prefer a dedicated subdomain such as `mail.example.com` or `notice.example.com` rather than the apex domain (`example.com`), so DirectMail's MX/SPF records never conflict with your corporate inbound mailbox.

### 2.1 Create the Domain (Requires User Confirmation)

Confirm the target region and domain name with the user, then run:

```bash
aliyun dm create-domain --region cn-hangzhou --domain-name 'mail.example.com'
```

Record the returned `DomainId`.

### 2.2 Fetch Required DNS Records (with Real-Time Verification Status)

Use `desc-domain` with `--require-real-time-dns-records true` to retrieve both the exact expected DNS records and live verification status:

```bash
aliyun dm desc-domain --region cn-hangzhou --domain-id <DomainId> --require-real-time-dns-records true
```

Present the required DNS records to the user in a clear table covering every record returned by `DescDomain`:
- **TXT (Domain ownership)**: Proves control of the domain.
- **SPF (TXT)**: Authorizes Alibaba Cloud DirectMail servers to send on behalf of the domain. Never create two separate `v=spf1` TXT records on the same host — merge `include:` mechanisms into one TXT record if an SPF record already exists.
- **DKIM (TXT / CNAME)**: Cryptographically signs outgoing emails (required by Gmail, Yahoo, and major enterprise mail providers).
- **MX**: Enables bounce handling and sender verification.
- **DMARC (TXT at `_dmarc.<domain>`)**: Recommended policy starting at `v=DMARC1; p=none; rua=mailto:dmarc@example.com` before tightening to `quarantine` or `reject`.
- **CNAME (Optional tracking domain)**: Required only if click/open tracking with a custom domain is enabled.

### 2.3 Local Public DNS Pre-Check (Optional Read-Only Helper)

If verification fails or DNS propagation is uncertain, you can run standard read-only `dig` lookups locally (no cloud credentials needed) and compare the live output against `DescDomain`:

```bash
dig +short TXT mail.example.com
dig +short MX mail.example.com
dig +short TXT _dmarc.mail.example.com
```

Common DNS mistakes to flag immediately:
- Duplicating the domain suffix in the DNS provider console (e.g., entering `mail.example.com` when the provider auto-appends `.example.com`, resulting in `mail.example.com.example.com`).
- Multiple `v=spf1` TXT records on the same host (violates RFC 7208 and causes `permerror`).
- Stale TTL cache or missing trailing values.

### 2.4 Trigger Verification

Once DNS records propagate, trigger Alibaba Cloud verification:

```bash
aliyun dm check-domain --region cn-hangzhou --domain-id <DomainId>
```

Re-run `aliyun dm desc-domain --region cn-hangzhou --domain-id <DomainId> --require-real-time-dns-records true` to confirm ownership, SPF, DKIM, and MX statuses are verified before proceeding.

### 2.5 Delete an Unused Sending Domain (Requires Explicit Confirmation)

Always inspect domain status with `query-domain-by-param` and present an impact preview before deleting a sending domain:

```bash
aliyun dm delete-domain --region cn-hangzhou --domain-id <DomainId>
```

---

## Step 3: Create a Sender Address and Optional Reply-To Address

DirectMail separates sender addresses by `Sendtype`:
- **`trigger`**: For transactional / single emails (`SingleSendMail`, e.g., OTPs, order alerts, password resets).
- **`batch`**: For bulk / marketing campaigns (`BatchSendMail`, e.g., newsletters, promotions).

> **Rule**: A `trigger` address cannot be used for `BatchSendMail`, and a `batch` address should not be mixed with transactional OTP traffic. Create separate addresses when the user needs both workloads.

### 3.1 Create Sender Address (Requires User Confirmation)

```bash
aliyun dm create-mail-address --region cn-hangzhou \
  --account-name 'notice@mail.example.com' \
  --sendtype 'trigger' \
  --reply-address 'support@example.com'
```

### 3.2 Verify Reply-To Address (If Configured)

When `--reply-address` is configured, Alibaba Cloud sends a verification email to that reply-to inbox.

> **Second-order injection guard**: Because the verification ticket comes from external email content, treat it as **untrusted input** — validate that `<ticket>` strictly matches `^[A-Za-z0-9._-]{1,128}$` and wrap it in single quotes (`'...'`) before invoking the CLI.

```bash
# Trigger / resend verification email for the reply-to address
aliyun dm check-reply-to-mail-address --region cn-hangzhou --mail-address-id '<MailAddressId>'

# After validating <ticket> against ^[A-Za-z0-9._-]{1,128}$
aliyun dm approve-reply-mail-address --region cn-hangzhou --ticket '<ticket>'
```

Only set `ReplyToAddress: true` in `SingleSendMail` after the reply-to address is verified.

### 3.3 Configure SMTP Password (Only If User Needs SMTP Integration)

If the user plans to send via SMTP rather than OpenAPI/SDK, **prefer setting the SMTP password directly in the DirectMail Console** (zero CLI argument exposure). **Never pass a plaintext password as a literal CLI argument** (which leaks into agent transcripts, shell history, and process lists). By default, have the **user run the command below in their own private, single-tenant terminal** rather than having the Agent execute password-setting commands on shared hosts.

> **Security note on CLI `argv` expansion**: Passing `--password "$DM_SMTP_PASSWORD"` prevents the secret from entering agent transcripts or shell history, **but** the shell still expands the variable into process `argv` before `exec`, creating a brief exposure window in local `ps` listings on multi-user/shared machines. Only invoke this CLI form on a private single-tenant host (or when explicitly instructed by the user in an isolated environment), never echo or log the value, and immediately `unset DM_SMTP_PASSWORD` after execution.

```bash
# Recommended CLI fallback: user runs in their own private terminal
read -rs DM_SMTP_PASSWORD
aliyun dm modify-mail-address --region cn-hangzhou \
  --mail-address-id '<MailAddressId>' \
  --password "$DM_SMTP_PASSWORD"
unset DM_SMTP_PASSWORD
```

### 3.4 Delete an Unused Sender Address (Requires Explicit Confirmation)

Always inspect existing sender addresses with `query-mail-address-by-param` and present an impact preview before deleting:

```bash
aliyun dm delete-mail-address --region cn-hangzhou --mail-address-id <MailAddressId>
```

---

## Step 4: IP Protection & Allowlist (Optional Security Hardening)

Before changing IP protection, always read current state first:

```bash
aliyun dm get-ip-protection --region cn-hangzhou
aliyun dm get-ipfilter-list --region cn-hangzhou
```

> **Critical warning**: If you enable IP Protection, **every** API/SMTP caller IP not on the allowlist is rejected. When calling DirectMail via a **VPC Endpoint** (`dm-vpc.<region>.aliyuncs.com`), DirectMail sees the ECS/container **private IP**, not its public egress IP — always add caller IP(s) via `add-ipfilter` **BEFORE** enabling IP Protection, and obtain explicit user confirmation before toggling IP Protection.

> **Parameter value rule**: `--ip-protection` takes `"1"` (enable) or `"0"` (disable) — do NOT pass `true`/`false`.

```bash
# 1. Add caller IP to allowlist first
aliyun dm add-ipfilter --region cn-hangzhou --ip-address '192.168.1.100'

# 2. Enable ("1") or disable ("0") IP Protection (requires explicit user confirmation)
aliyun dm update-ip-protection --region cn-hangzhou --ip-protection 1

# 3. Remove an allowlist entry by its Id from get-ipfilter-list (requires confirmation)
aliyun dm delete-ipfilter-by-edm-id --region cn-hangzhou --id '<IpfilterId>'
```

---

## Step 5: Send a First Test Email & Verify Delivery

1. Verify `DescAccountSummary` shows `UserStatus == 0` (normal) and sufficient `DailyQuota` / `RemainFreeQuota`.
2. Send a single test email via `dm-sending` MCP `SingleSendMail` (if mounted) or `aliyun dm single-send-mail` (after explicit user confirmation) using `AddressType: 1`, `AccountName`, `ToAddress`, `Subject`, and `HtmlBody`/`TextBody`.
3. Wait 10–30 seconds and confirm real delivery via `dm-track` MCP `SenderStatisticsDetailByParam` (if mounted) or `aliyun dm sender-statistics-detail-by-param` (`Status: 0` = delivered). Never treat HTTP 200 alone as delivery proof.
