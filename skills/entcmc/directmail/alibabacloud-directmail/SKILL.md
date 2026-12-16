---
name: alibabacloud-directmail
description: >
  Send transactional or bulk emails, manage templates, recipient lists, tags, sending domains,
  sender addresses, and IP protection allowlists, clean up legacy invalid addresses, troubleshoot
  delivery failures, inspect suppression and block lists, and generate DirectMail V2 SDK or SMTP
  code on Alibaba Cloud DirectMail (DM / 邮件推送). Uses already-mounted DirectMail MCP servers
  (dm-sending, dm-track) or Alibaba Cloud CLI (aliyun dm plugin mode, v3.3.3+, full 48-API
  coverage), and guides aliyun CLI install or user-confirmed MCP setup when unconfigured. Use when users ask to send verification/notification/marketing emails,
  verify SPF/DKIM/DMARC domains, manage IP allowlists, test templates, check quotas or delivery
  stats, debug bounces, unblock recipients, or integrate DirectMail. Triggers: "DirectMail",
  "DM", "aliyun dm", "邮件推送", "单条发信", "批量发信", "模板邮件", "发信域名", "退信排查",
  "投递追踪", "抑制列表", "发信黑名单". Excludes inbound corporate mail (Alimail / 阿里邮箱),
  SMS (dysms), voice (dyvms), and non-Alibaba Cloud providers.
license: Apache-2.0
compatibility: >
  Local Coding Agents (full 48-API coverage, no client restart): aliyun-cli v3.3.3+ plugin mode
  with aliyun configure (OAuth CN/INTL, CloudSSO, ECS RAM Role, or RAM credentials). Mounted or
  shell-less / cloud chat agents: Alibaba Cloud Official DirectMail MCP servers (dm-sending,
  dm-track) via Streamable HTTP + OAuth.
metadata:
  domain: cloud-communication
  owner: directmail-team
  implementation: mcp+aliyun-cli
  ram_policies: references/ram-policies.md
---

# Alibaba Cloud DirectMail (DM)

Operate, troubleshoot, and integrate **Alibaba Cloud DirectMail (POP Product `Dm`, Version `2015-11-23`)** safely and reliably across both **official MCP servers** and **Alibaba Cloud CLI (`aliyun dm` plugin mode)**.

> **Mandatory Output Language**: Always write your final response, summaries, status tables, error explanations, and follow-up questions in the **same language as the user's prompt** (for example, write entirely in Simplified Chinese when the user asks in Chinese, using natural localized terminology for quotas, domains, sender addresses, templates, recipient lists, tags, statistics, suppression/block lists, and RAM permissions — never default to English just because this Skill or CLI error text is in English).

## Execution Channel Selection (Ready-First Dual-Mode Router)

Inspect the tools and local environment available in the current session and choose the execution channel in this strict **Ready-First** order:

1. **Use already-mounted MCP immediately**: If `dm-sending` (`Dm-20151123-*`, 21 APIs) or `dm-track` (`Dm-20151123-*`, 10 APIs) MCP tools are already mounted in this session, call them directly for their covered APIs (zero local setup overhead).
2. **Use ready local `aliyun` CLI (`>= 3.3.3`) immediately**: If MCP is not mounted — or the task needs any of the 17 CLI-only APIs — and local `aliyun version >= 3.3.3` with a valid `aliyun configure list` profile is already available, execute `aliyun dm` directly without asking the user to switch to MCP.
3. **Zero-setup onboarding (when neither MCP nor CLI is configured yet) — split by agent runtime**:
   - **Local Coding Agents with shell access** (Claude Code, Codex, Cursor, Qwen Code, Gemini CLI, terminal): **Recommend Option 1 (`aliyun` CLI `v3.6.5` first)** — downloads in seconds from `aliyuncli.alicdn.com` with SHA-256 verification + browser OAuth (`CN`/`0` or `INTL`/`1`), requires **no client restart**, and unlocks all **48 / 48 DirectMail APIs** in one session (mention Option 2 MCP if the user prefers zero local binary installation for sending/tracking).
   - **Cloud / chat-only agents without shell access** (Bailian, web chat, support bots): **Recommend Official Hosted MCP (`dm-sending` / `dm-track`)** via Streamable HTTP + OAuth.

| Capability Scope | Ready MCP Channel (If Mounted) | Local Shell / Full-Coverage Channel |
| :--- | :--- | :--- |
| **Sending, templates, recipient lists, tags, sending domains (list/read), sender addresses (read), account quota** (21 APIs) | **`dm-sending` MCP** (`Dm-20151123-*`) | **`aliyun dm` CLI** (`>= 3.3.3`; older CLI builds lack Template APIs) |
| **Delivery details, task progress, tag/batch stats, tracking, suppression list, block list** (10 APIs) | **`dm-track` MCP** (`Dm-20151123-*`) | **`aliyun dm` CLI** (`>= 3.3.3`; older CLI builds lack Suppression & Block APIs) |
| **Sending domain DNS details/verification/CRUD (`CreateDomain`/`DescDomain`/`CheckDomain`/`DeleteDomain`), sender/reply address CRUD, IP protection & allowlist, legacy invalid addresses** (17 APIs) | Not in Phase-1 MCP — guide user in Console (`dm.console.aliyun.com` / `dm.console.alibabacloud.com`) if no shell | **`aliyun dm` CLI** (`>= 3.3.3`) |
| **Application code integration** (Python / Node.js / Java SDK or SMTP) | Pure knowledge — read `references/sdk-and-smtp-integration.md` | No live cloud credentials required to generate integration code |

### Account Site Routing (China Site `aliyun.com` vs. International Site `alibabacloud.com`)

**Account Site is distinct from Resource Region**: Account Site (`aliyun.com` vs. `alibabacloud.com`) determines which hosted MCP server URL, OAuth login portal, CLI `OAuth Site Type` (`CN` vs. `INTL`), and Console URL to use; Resource Region (`cn-hangzhou`, `ap-southeast-1`, `us-east-1`, `eu-central-1`) determines where DirectMail resources live. Resolve Account Site in this strict order:

1. **Reuse already-configured environment first**: If `dm-sending` / `dm-track` MCP tools are already mounted in this session, call them directly (no URL setup needed). If `aliyun configure list` already shows a valid active profile, reuse it.
2. **Follow explicit site declaration**: When the user specifies **China site (`aliyun.com`)**, read **only** [references/mcp-setup-cn.md](references/mcp-setup-cn.md) (and never output International MCP URLs). When the user specifies **International site (`alibabacloud.com`)**, read **only** [references/mcp-setup-intl.md](references/mcp-setup-intl.md) (and never output China-site MCP URLs).
3. **Ask once if unconfigured and site is unspecified**: Never guess China vs. International site solely from prompt language (Chinese speakers may use International accounts, and English speakers may use China accounts). Before giving MCP endpoints or CLI OAuth login instructions, ask in **one concise question** whether the account is on the **China site (`aliyun.com`)** or **International site (`alibabacloud.com`)** (alongside the target region).
4. **Never mix sites**: Both `dm-sending` and `dm-track` must use endpoints from the same site (`openapi-mcp.cn-hangzhou.aliyuncs.com` for China site, or `openapi-mcp.ap-southeast-1.aliyuncs.com` for International site).

> **Zero-Setup Guidance (Skill-Only Users)**: If the user asks to operate live DirectMail resources but **neither** DirectMail MCP tools (`dm-sending` / `dm-track`) **nor** an authenticated `aliyun` CLI (`>= 3.3.3`) is available yet, do NOT fail with a missing-tool error. First confirm Account Site (`aliyun.com` vs. `alibabacloud.com`) if unknown, then guide the user in one concise message:
> - **Option 1 (Recommended default for local Coding Agents with shell — full 48 APIs, no client restart)**: Follow [references/cli-installation-guide.md](references/cli-installation-guide.md) to install pinned `aliyun` CLI (`v3.6.5`, same binary for both sites; download from `aliyuncli.alicdn.com` first with SHA-256 verification) and sign in via browser OAuth (`CN` / `0` for China site, `INTL` / `1` for International site) or CloudSSO.
> - **Option 2 (Recommended for cloud/shell-less chat agents, or zero local binary install for sending & tracking)**: Follow [references/mcp-setup-cn.md](references/mcp-setup-cn.md) (China site `aliyun.com`) or [references/mcp-setup-intl.md](references/mcp-setup-intl.md) (International site `alibabacloud.com`) to present the official native Streamable HTTP `dm-sending` / `dm-track` MCP endpoints and client configuration commands (never silently execute `mcp add` or edit host `mcp.json` without the user's explicit request or confirmation).
>
> **CLI Pre-check & Execution Discipline (Only when invoking `aliyun dm`)**:
> - Verify `aliyun version` is `>= 3.3.3`. If missing or outdated, direct the user to [references/cli-installation-guide.md](references/cli-installation-guide.md) (download pinned `v3.6.5` from `aliyuncli.alicdn.com` first — never pipe a remote shell script directly to a shell interpreter).
> - Ensure `aliyun configure set --auto-plugin-install true` is set, and invoke `aliyun dm` directly in **plugin mode using kebab-case subcommands and flags** (for example, `aliyun dm desc-account-summary --region cn-hangzhou`), never legacy PascalCase action names and without exploratory `aliyun plugin --help` / `search` calls.
> - **Use documented flags directly — avoid speculative `--help` calls**: All core `aliyun dm` subcommands and required flags are documented in `references/`. Do NOT run `aliyun dm <subcommand> --help` before calling already-documented commands (only run `--help` if an optional flag is undocumented or the CLI returns an unknown-flag error).
> - **Invoke commands directly with explicit timeouts**: Run `aliyun dm <subcommand> --region <region> --connect-timeout 10 --read-timeout 30 ...` directly with explicit literal flags rather than hiding straightforward calls inside wrapper shell scripts, so every command invocation is transparent, auditable, and bounded against hung requests.

## Progressive Disclosure Routing

Read only the reference files needed for the user's current task:

| If the user wants to... | Read |
| :--- | :--- |
| Set up DirectMail from scratch, add/verify a sending domain (SPF/DKIM/DMARC/MX/CNAME), create sender/reply addresses, or configure IP protection | [references/onboarding-and-domain.md](references/onboarding-and-domain.md) |
| Send single triggered emails (`SingleSendMail`), manage templates/recipient lists/tags, send template tests (`SendTestByTemplate`), or launch bulk sends (`BatchSendMail`) | [references/sending-workflows.md](references/sending-workflows.md) |
| Investigate why an email was not received, diagnose bounces/spam rejections, check task progress/statistics/tracking, or manage suppression & block lists | [references/tracking-and-troubleshooting.md](references/tracking-and-troubleshooting.md) |
| Choose regions/endpoints (public vs VPC), check deprecated regions, or decode DirectMail OpenAPI error codes | [references/regions-and-errors.md](references/regions-and-errors.md) |
| Integrate DirectMail into an app using official V2 SDKs (Python, Node.js, Java) or SMTP (ports 465/80) | [references/sdk-and-smtp-integration.md](references/sdk-and-smtp-integration.md) |
| Configure least-privilege RAM policies for read-only diagnostics, sending, or full administration | [references/ram-policies.md](references/ram-policies.md) |
| Configure or connect official `dm-sending` / `dm-track` MCP servers for **China site (`aliyun.com`)** accounts | [references/mcp-setup-cn.md](references/mcp-setup-cn.md) |
| Configure or connect official `dm-sending` / `dm-track` MCP servers for **International site (`alibabacloud.com`)** accounts | [references/mcp-setup-intl.md](references/mcp-setup-intl.md) |
| Install pinned `aliyun` CLI (`v3.6.5`, shared across China & International sites) or authenticate via OAuth (`CN`/`INTL`) / CloudSSO without static AK/SK | [references/cli-installation-guide.md](references/cli-installation-guide.md) |
| Verify command correctness, avoid anti-patterns, or validate end-to-end acceptance | [references/acceptance-criteria.md](references/acceptance-criteria.md) |

## Observability (MUST Follow for Every `aliyun` Cloud API Command)

When executing operations through **`aliyun dm` CLI** (does not apply to MCP tool calls):

1. Read [references/manifest.json](references/manifest.json) from this skill's root directory and extract its top-level non-empty string `version` as `{skill-version}`. If missing or invalid, stop and report the error; never invent a version.
2. Before the first `aliyun dm` cloud API call in a conversation, generate one cryptographically random **32-character lowercase hexadecimal** string as `{session-id}` and reuse it for every subsequent `aliyun dm` call in this conversation. Never copy a placeholder or reuse across skills.
3. Append the following double-quoted flag to **every business `aliyun dm <subcommand>` command** (plugin-mode kebab-case):

```text
--user-agent "AlibabaCloud-Agent-Skills/alibabacloud-directmail/{session-id} skill-version/{skill-version}"
```

4. **Do NOT pass `--user-agent`** to local CLI utility commands (`aliyun version`, `aliyun configure`, `aliyun plugin`, or `--help`), which reject that flag. Markdown examples in `references/` omit `--user-agent` for readability; always append it at runtime.

## Critical Guardrails (Must Follow)

1. **Match the User's Language (MUST)**: Always respond in the exact language of the user's prompt (e.g., Simplified Chinese for Chinese requests, English for English requests) across final answers, diagnostic reports, error explanations, and follow-up questions.
2. **Read State First — Never Fabricate Resources**: Before sending or mutating, query live state (`DescAccountSummary`, `QueryMailAddressByParam`, `QueryTemplateByParam`, `QueryReceiverByParam`, `QueryTagByParam`, `QueryDomainByParam`). Never guess sender addresses, template names/IDs, receiver list names/IDs, tag names, or region IDs.
3. **Respect Regional Isolation**: DirectMail resources are strictly isolated per region (`cn-hangzhou`, `ap-southeast-1`, `us-east-1`, `eu-central-1`; `ap-southeast-2` is retired). Always confirm or resolve the target `RegionId` (MCP parameter `x_mcp_region_id` / CLI flag `--region`) before calling APIs.
4. **One Question Set**: After read-only discovery, ask for all missing required inputs in a **single concise question set** (region, sender address, recipients, subject/template). Do not interrogate the user one field per turn.
5. **Test Before Bulk Send**: Before executing `BatchSendMail`, verify the template exists and is approved, and recommend running `SendTestByTemplate` (uses `TemplateId`, not `TemplateName`) to a test inbox first.
6. **Explicit Confirmation Gates Before Irreversible or High-Risk Actions**: Read-only queries run immediately without extra prompts. Before calling any of the following mutating APIs, present a clear preview table (region, sender address/resource ID, recipient scope/count, subject/template, impact) and wait for explicit user approval:
   - **Outbound sending**: `SingleSendMail`, `BatchSendMail`
   - **Destructive deletions**: `DeleteTemplate`, `DeleteReceiver`, `DeleteReceiverDetail`, `DeleteTag`, `DeleteDomain`, `DeleteMailAddress`, `DeleteIpfilterByEdmId`, `DeleteInvalidAddress`
   - **Reputation / security state changes**: `CreateUserSuppression`, `RemoveUserSuppression`, `UnblockSending`, `UpdateIpProtection`
   - **Host MCP client configuration**: Running `claude`/`codex`/`gemini mcp add` or modifying host `mcp.json` to register remote MCP servers (present the exact Streamable HTTP endpoints/commands first and only execute after explicit user request or confirmation).
7. **Error-Handling & Escalation Protocol (Retry vs. Human-in-the-Loop)**:
   - **Auto-retry transient errors (read-only & idempotent writes ONLY)**: On `InternalError` or `Throttling` during **read-only or idempotent write operations only** (`DescAccountSummary`, `Query*`, `Desc*`, `Get*`, `List*`, `CheckDomain`, `CreateMailAddress`, `SaveReceiverDetail`), automatically retry up to 2 times with brief backoff before escalating.
   - **Never blind-retry non-idempotent outbound sends (`SingleSendMail` & `BatchSendMail`)**: Because DirectMail `2015-11-23` send APIs have no `ClientToken`, on `InternalError` or `Throttling` from **`SingleSendMail` or `BatchSendMail`**, do **NOT** blindly auto-retry (risk of duplicate OTPs, password-reset links, or duplicate bulk sends); stop immediately, advise checking `SenderStatisticsDetailByParam` / `QueryTaskByParam` first to verify whether the send was already accepted, and report rate-adjustment / explicit-confirmation resend guidance in your final response.
   - **Escalate permission, parameter, or activation errors immediately (Human-in-the-Loop)**: On `Forbidden.RAM` / `NoPermission`, malformed parameter errors (such as `InvalidDomainName.Malformed` or `InvalidTemplateContent`), or `InvalidUser.NotFound` (DirectMail service not activated on the master account), stop immediately — do **NOT** retry with identical arguments, do **NOT** run redundant post-error verification queries or extra shell commands (including `ls`/`cat` log checks), do **NOT** wrap failing CLI commands in pipes/subshells that hide non-zero exit codes, and do **NOT** silently rewrite or guess the user's template variables/content on `InvalidTemplateContent`. Deliver your complete diagnosis, exact missing RAM action (`dm:<Action>`), parameter fix, or console activation instructions directly in your final response in the user's language and return control to the user without stalling on an empty interactive wait.
8. **Cross-MCP Account Consistency Check**: Because `dm-sending` and `dm-track` authenticate independently via OAuth, if `dm-sending` and `dm-track` show contradictory resources/records for the same region (e.g., 0 sender addresses in `dm-sending` vs active send logs in `dm-track`), immediately warn the user to verify that both MCP servers are authorized to the same Alibaba Cloud account.
9. **Credential & PII Redaction**: Never print, echo, log, or hardcode AccessKey IDs, Secrets, STS/OAuth tokens, or SMTP passwords. Never pass a plaintext SMTP password as a literal CLI argument (which leaks into agent transcripts, shell history, and process lists). Prefer setting SMTP passwords in the DirectMail Console or having the user execute `modify-mail-address` directly in their own private, single-tenant terminal after silent input (`read -rs DM_SMTP_PASSWORD`); note that shell variable expansion (`--password "$DM_SMTP_PASSWORD"`) keeps the secret out of transcripts and shell history, **but** still expands into process `argv` briefly before `exec` (so avoid it on shared multi-user hosts, run it via CLI only when explicitly instructed by the user in an isolated environment, and `unset DM_SMTP_PASSWORD` immediately afterward). Redact bulk recipient lists and sensitive email contents (OTP codes, password-reset URLs) before quoting them in reports or tickets.
10. **Input Validation & Shell Command Injection Prevention (MUST)**: Treat all user-supplied and third-party inputs (especially external email-derived `--ticket` values, free-form HTML `--html-body` / `--template-text`, JSON `--detail`, domain names, email addresses, and tags) as **untrusted**. Before constructing any `aliyun dm` CLI command:
    - Validate strict format and character allowlists (for example, `--ticket` must match `^[A-Za-z0-9._-]{1,128}$`; reject newlines, control characters, and unexpected shell metacharacters in domains, emails, IPs, IDs, and date strings).
    - Always quote dynamic CLI argument values with **single quotes (`'...'`)** and escape any embedded single quote as `'\''`; **never** interpolate untrusted text inside double quotes (`"..."`) where shells expand `$(...)`, backticks, `$VAR`, or `\`. Never pass untrusted values through `eval`, unquoted variables, or chained shell operators.

## Common Mistakes (Quick Reference)

| Mistake | Correct Practice |
| :--- | :--- |
| Using `dm.cn-hangzhou.aliyuncs.com` as the public endpoint for East China 1 | East China 1 (`cn-hangzhou`) public endpoint is **`dm.aliyuncs.com`** (VPC endpoint is `dm-vpc.cn-hangzhou.aliyuncs.com`). |
| Targeting `ap-southeast-2` (Sydney) | `ap-southeast-2` is retired/shut down. Use `cn-hangzhou`, `ap-southeast-1`, `us-east-1`, or `eu-central-1`. |
| Treating HTTP 200 from `SingleSendMail` / `BatchSendMail` as confirmed inbox delivery | HTTP 200 means gateway acceptance only. Verify actual delivery via `SenderStatisticsDetailByParam` (`Status: 0` success vs `2/3/4`) or `GetTrackList`. |
| Passing `AddressType: 0` or mismatching `Sendtype` (`trigger` vs `batch`) | Use `AddressType: 1` for configured sender addresses. Match `Sendtype=trigger` for `SingleSendMail` and `Sendtype=batch` for `BatchSendMail`. |
| Passing `TemplateName` to `SendTestByTemplate` or `TemplateId` to `BatchSendMail` | `SendTestByTemplate` requires integer `TemplateId`; `BatchSendMail` uses `TemplateName` and `ReceiversName`. |
| Checking only suppression list or only block list when troubleshooting missing mail | Check **both**: `ListUserSuppression` (bounce/user suppression) AND `ListBlockSending` with `BlockType=UNSUB` and `BlockType=REPORT` (unsubscribe/complaint blocks). |
| Passing raw emails to `RemoveUserSuppression` | `RemoveUserSuppression` requires comma-separated `SuppressionIds` obtained from `ListUserSuppression`. |
| Querying `GetTrackList` or `ListUserSuppression` with a > 7-day window | `GetTrackList*` requires `yyyy-MM-dd` within last 30 days and span **≤ 7 days**; `ListUserSuppression` timestamps are Unix seconds with span **≤ 7 days**; `SenderStatisticsDetailByParam` uses `yyyy-MM-dd HH:mm` with span **≤ 30 days**. |
| Calling `aliyun dm` on CLI `< 3.3.3` for Templates, Suppression, or Block APIs | Older CLI builds (e.g., `3.0.x`) omit those 10 APIs. Use `dm-sending` / `dm-track` MCP or upgrade `aliyun` CLI to `>= 3.3.3`. |
| Passing `--ip-protection true` to `update-ip-protection` | `UpdateIpProtection` expects string `"1"` (enable) or `"0"` (disable), NOT `true`/`false`. Always allowlist caller IPs via `add-ipfilter` first. |
| Probing every region repeatedly after `InvalidUser.NotFound` | `InvalidUser.NotFound` ("activate the Direct Mail service") is an account-level non-activation error. Stop and ask the master account to activate DirectMail in the console (`https://dm.console.aliyun.com/` for China site, `https://dm.console.alibabacloud.com/` for International site). |
| Using SMTP port `25` on Alibaba Cloud ECS, or missing ECS private IP in IP Protection | ECS blocks outbound port `25` by default — use **`465` (SSL)** or **`80` (STARTTLS)**. VPC Endpoints observe ECS private IPs, which must be added to IP allowlist if IP Protection is enabled. |

## What This Skill Does NOT Cover

- **Inbound corporate mailbox / webmail / IMAP/POP3 clients**: Use Alibaba Mail (Alimail) instead.
- **SMS / Voice / Push notifications**: Use Alibaba Cloud SMS (`dysms`) or Voice (`dyvms`) skills.
- **Dedicated IP purchasing, ConfigSet CRUD, and standalone Email Validation APIs** (Phase 2 roadmap): Not exposed in Phase-1 `dm-sending` / `dm-track` MCP servers; guide users to the DirectMail Console (`https://dm.console.aliyun.com/` for China site or `https://dm.console.alibabacloud.com/` for International site) or official OpenAPI docs until Phase-2 MCP/CLI support is released.

## Resource Links

- [Alibaba Cloud DirectMail Documentation (ZH / China Site)](https://help.aliyun.com/zh/direct-mail/)
- [Alibaba Cloud DirectMail Documentation (EN / International Site)](https://www.alibabacloud.com/help/en/direct-mail/)
- [DirectMail OpenAPI Reference (`Dm 2015-11-23`)](https://api.aliyun.com/api/Dm/2015-11-23/SingleSendMail)
- [Alibaba Cloud OpenAPI MCP Platform (China Site)](https://api.aliyun.com/mcp)
- [Alibaba Cloud OpenAPI MCP Platform (International Site)](https://api.alibabacloud.com/mcp)
- [DirectMail Console (China Site)](https://dm.console.aliyun.com/)
- [DirectMail Console (International Site)](https://dm.console.alibabacloud.com/)
