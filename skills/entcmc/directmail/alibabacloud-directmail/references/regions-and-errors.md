# DirectMail Regions, Endpoints & OpenAPI Error Reference

DirectMail resources (domains, sender addresses, templates, recipient lists, tags, quotas, and delivery logs) are **strictly isolated by region**. Always confirm the user's region before calling any API or generating SDK/SMTP code.

---

## 1. Supported Regions, API Endpoints & SMTP Hosts

| Region Name | `RegionId` | Public OpenAPI Endpoint | VPC OpenAPI Endpoint | SMTP Server Host | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **China (Hangzhou)** | `cn-hangzhou` | `dm.aliyuncs.com` | `dm-vpc.cn-hangzhou.aliyuncs.com` | `smtpdm.aliyun.com` | Active |
| **Singapore** | `ap-southeast-1` | `dm.ap-southeast-1.aliyuncs.com` | `dm-vpc.ap-southeast-1.aliyuncs.com` | `smtpdm-ap-southeast-1.aliyuncs.com` | Active |
| **US (Virginia)** | `us-east-1` | `dm.us-east-1.aliyuncs.com` | `dm-vpc.us-east-1.aliyuncs.com` | `smtpdm-us-east-1.aliyuncs.com` | Active |
| **Germany (Frankfurt)** | `eu-central-1` | `dm.eu-central-1.aliyuncs.com` | `dm-vpc.eu-central-1.aliyuncs.com` | `smtpdm-eu-central-1.aliyuncs.com` | Active |
| ~~Australia (Sydney)~~ | ~~`ap-southeast-2`~~ | ~~`dm.ap-southeast-2.aliyuncs.com`~~ | ~~`dm-vpc.ap-southeast-2.aliyuncs.com`~~ | — | **Retired / Shut Down** |

### Endpoint & SMTP Critical Notes
1. **East China 1 Exception**: The public OpenAPI endpoint for `cn-hangzhou` is **`dm.aliyuncs.com`** (NOT `dm.cn-hangzhou.aliyuncs.com`), and the SMTP host is **`smtpdm.aliyun.com`** (`.aliyun.com`, whereas international regions use `.aliyuncs.com`).
2. **Legacy Singapore SMTP Host**: Avoid the legacy host `smtpdm-ap-southeast-1.aliyun.com` for new integrations; use **`smtpdm-ap-southeast-1.aliyuncs.com`**.
3. **VPC Endpoint Rules**:
   - Accessible only from ECS/containers inside the **same Alibaba Cloud region** (no cross-region VPC access).
   - DirectMail evaluates IP Protection against the caller's **ECS/container private IP** when using a VPC endpoint — add those private IPs to the IP allowlist if IP Protection is enabled.
4. **SMTP Ports**:
   - **`465` (Implicit SSL/TLS)**: Strongly recommended for all environments including Alibaba Cloud ECS.
   - **`80` (Plain / Explicit `STARTTLS`)**: Supported fallback on Alibaba Cloud ECS when SSL port `465` is not used.
   - **`25`**: **Blocked outbound by default on Alibaba Cloud ECS** — do not configure port `25` on ECS workloads.

---

## 2. Common DirectMail OpenAPI Errors & Fixes

| Error Code / Symptom | Likely Cause | Fix |
| :--- | :--- | :--- |
| `InvalidUser.NotFound` ("Please contact your master account to activate the Direct Mail service") | DirectMail service has not been activated on the Alibaba Cloud master account. | Account-level block (not a region error). Stop retrying across regions; ask the master account to activate DirectMail in the console (`https://dm.console.aliyun.com/` for China site or `https://dm.console.alibabacloud.com/` for International site) or switch to an already-activated account. |
| `InternalError` | Transient server-side error on DirectMail OpenAPI. | For **read-only or idempotent write calls only** (`Query*`, `Desc*`, `Get*`, `List*`, `CheckDomain`, `CreateMailAddress`, `SaveReceiverDetail`), automatically retry up to 2 times with brief exponential backoff. For **non-idempotent outbound sends (`SingleSendMail` and `BatchSendMail`, which lack a `ClientToken`)**, do **NOT** blindly auto-retry — stop, advise verifying acceptance via `SenderStatisticsDetailByParam` / `QueryTaskByParam` first, and ask the user before resending. |
| `Throttling` / `Throttling.User` | Request rate limit exceeded. | For **read-only or idempotent setup calls only** (`Query*`, `CreateMailAddress`, `CheckDomain`, `SaveReceiverDetail`), retry up to 2 times with backoff. For **non-idempotent outbound sends (`SingleSendMail` and `BatchSendMail`)**, do **NOT** blind-retry automatically; pause, check delivery/task status if needed, and ask the user whether to retry later or throttle rate. |
| `InvalidMailAddress.NotFound` / `InvalidMailAddressStatus.Malformed` | Sender address does not exist in this region, is frozen, or region mismatch (`cn-hangzhou` vs `ap-southeast-1`). | Run `QueryMailAddressByParam` in the correct region; confirm `AccountName` spelling and status. |
| `InvalidMailAddressSendType.Malformed` | Using a `batch` sender address with `SingleSendMail` or a `trigger` sender address with `BatchSendMail`. | Check `Sendtype` via `QueryMailAddressByParam` and select a matching sender address (or create one). |
| `InvalidToAddress.Malformed` / `InvalidToAddressDomain` | Malformed email format, blank spaces, or invalid recipient domain. | Trim whitespace, validate RFC 5322 syntax, and remove invalid addresses. |
| `InvalidDomainName.Malformed` / `InvalidTemplateContent` | Malformed domain name, already-claimed domain, or invalid template syntax/variable format. | Do NOT retry with the same arguments; explain the exact validation error and ask the user to confirm or supply corrected values. |
| `InvalidTemplateName.Malformed` / template not approved | `BatchSendMail` referenced a nonexistent or unapproved template, or passed `TemplateId` instead of `TemplateName`. | Verify via `QueryTemplateByParam` and `DescTemplate`; wait for template approval before bulk sending. |
| `InvalidReceiverName.Malformed` | `BatchSendMail` referenced a nonexistent or incomplete recipient list. | Verify via `QueryReceiverByParam` (`Status` upload complete) and `QueryReceiverDetail`. |
| `InvalidReplyToAddress.Malformed` | `SingleSendMail` passed `ReplyToAddress=true`, but no verified reply-to address is configured on `AccountName`. | Verify reply-to address via `CheckReplyToMailAddress`, or set `ReplyToAddress=false`. |
| `InvalidQuota` / Daily or monthly quota exceeded | Account hit daily/monthly quota or free-tier cap. | Check `DescAccountSummary` (`DailyQuota`, `MonthQuota`, `RemainFreeQuota`); request quota increase or wait for daily reset. |
| `Forbidden.RAM` / `NoPermission` | RAM user/role lacks required `dm:<Action>` permission. | Do NOT retry blindly; state the exact missing `dm:<Action>` permission and guide the user to attach the least-privilege policy from the Skill's RAM policy reference before retrying. |
| `InvalidTimeSpan` / parameter range error on tracking or suppression | `GetTrackList*` or `ListUserSuppression` window exceeded **7 days**, `SenderStatisticsDetailByParam` exceeded **30 days**, `SenderStatisticsByTagNameAndBatchID` exceeded **31 days**, or wrong date format. | Match exact formats: `SenderStatisticsDetailByParam` (`yyyy-MM-dd HH:mm`, ≤ 30d), `GetTrackList*` (`yyyy-MM-dd`, ≤ 7d within 30d), `SenderStatisticsByTagNameAndBatchID` (`yyyy-MM-dd`, ≤ 31d within 90d), `ListUserSuppression` (Unix seconds, ≤ 7d). |
| IP denied / `IpNotInWhiteList` | Account enabled IP Protection and caller IP (or ECS private IP for VPC endpoint) is not allowlisted. | Check `GetIpProtection` and `GetIpfilterList`, then add caller IP via `AddIpfilter` before enabling `UpdateIpProtection` (`--ip-protection 1`). |
| CLI error `unknown action` for `CreateTemplate` / `ListUserSuppression` / `ListBlockSending` | Local `aliyun` CLI is older than `v3.3.3` (e.g., `3.0.x`). | Prefer `dm-sending` / `dm-track` MCP, or upgrade CLI using the Skill's CLI installation guide. |

---

## 3. Allowed Network Endpoints & External Domains

By default, all runtime business traffic stays strictly within Alibaba Cloud DirectMail and OpenAPI MCP domains. Non-OpenAPI domains below are explicitly disclosed for optional user-initiated setup or DNS diagnostics only and never receive Alibaba Cloud credentials:

| Domain / Target | Scope | Purpose & Boundary |
| :--- | :--- | :--- |
| `dm.aliyuncs.com`, `dm.<region>.aliyuncs.com`, `dm-vpc.<region>.aliyuncs.com` | **Core OpenAPI** | DirectMail `Dm 2015-11-23` public and VPC API calls. |
| `smtpdm.aliyun.com`, `smtpdm-<region>.aliyuncs.com` | **Core SMTP** | Application SMTP relay endpoints (ports `465` / `80`). |
| `openapi-mcp.cn-hangzhou.aliyuncs.com` | **Core MCP (China Site)** | Official Alibaba Cloud China-site (`aliyun.com`) hosted `dm-sending` / `dm-track` Streamable HTTP MCP endpoints (OAuth 2.0 authenticated). |
| `openapi-mcp.ap-southeast-1.aliyuncs.com` | **Core MCP (International Site)** | Official Alibaba Cloud International-site (`alibabacloud.com`) hosted `dm-sending` / `dm-track` Streamable HTTP MCP endpoints (OAuth 2.0 authenticated). |
| Local / public DNS resolver (via `dig`) | **Optional diagnostic** | Read-only SPF/DKIM/DMARC/MX record lookup for the user's own sending domain; zero cloud credentials transmitted. |
| `aliyuncli.alicdn.com` (fallback: `github.com` `aliyun/aliyun-cli`) | **Optional user setup** | User-initiated download of pinned Alibaba Cloud CLI release archives (`v3.6.5`) verified against official SHA-256 digests (prefer `aliyuncli.alicdn.com` first for fast, reliable downloads). |
| `registry.npmjs.org`, `pypi.org`, `repo1.maven.org` | **Optional user setup** | User-initiated installation of pinned official DirectMail V2 SDKs; never downloaded automatically at runtime. |
