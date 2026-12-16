# Alibaba Cloud CLI Installation & Credential Setup (`aliyun >= 3.3.3`)

Use this guide when `aliyun dm` CLI is needed (for domain/address/IP management or when DirectMail MCP servers are not mounted) and `aliyun` is missing, older than `3.3.3`, or unauthenticated.

> **Shared binary across China & International sites**: Alibaba Cloud China site (`aliyun.com`) and International site (`alibabacloud.com`) use the **exact same `aliyun` CLI binary (`v3.6.5`) and `aliyun dm` plugin subcommands**. Only the `OAuth Site Type` selection (`CN` vs. `INTL`) and default `--region` differ.

---

## 1. Check Current Version

```bash
aliyun version
```

- **Minimum required version**: `3.3.3` (recommended pinned release: **`3.6.5`**).
- **Why `>= 3.3.3` matters for DirectMail**:
  1. Older releases (such as `3.0.x`) lack built-in metadata for 10 critical DirectMail APIs (`CreateTemplate`, `ModifyTemplate`, `DeleteTemplate`, `DescTemplate`, `QueryTemplateByParam`, `ListUserSuppression`, `CreateUserSuppression`, `RemoveUserSuppression`, `ListBlockSending`, `UnblockSending`).
  2. Newer releases support `OAuth` / `CloudSSO` browser login (no static AK/SK), plugin mode, and SkillHub `--user-agent` attribution.

---

## 2. Install a Pinned Verified Release (Prefer Official Alibaba Cloud CDN)

> **Security & speed rules**:
> - Do **NOT** pipe a remote installation script directly to a shell interpreter, and avoid unpinned dynamic upgrades in audited environments.
> - **Always download first from Alibaba Cloud's official CDN (`https://aliyuncli.alicdn.com/`)** — the archive is ~88 MB and downloads in seconds in China, avoiding `github.com` timeouts. Use GitHub Releases (`https://github.com/aliyun/aliyun-cli/releases/tag/v3.6.5`) only as an optional fallback if `aliyuncli.alicdn.com` is unreachable.
> - Always verify the downloaded archive against the **pinned official SHA-256 digest** below before extracting.

### Pinned Official SHA-256 Checksums (`v3.6.5`)

| Platform & Architecture | Official Archive Filename | Official SHA-256 Digest |
| :--- | :--- | :--- |
| macOS Apple Silicon (`arm64`) | `aliyun-cli-macosx-3.6.5-arm64.tgz` | `44f0eef1883dac7ae1886bec0c1fb46c97f2c0e8119ce4b11930906a18635316` |
| macOS Intel (`amd64`) | `aliyun-cli-macosx-3.6.5-amd64.tgz` | `8330102b0c71880c40a4370a7c4572ec28b1ad0236454a0ca4e1cb2abcc8bc1c` |
| Linux x86_64 (`amd64`) | `aliyun-cli-linux-3.6.5-amd64.tgz` | `ce2cd746cb784bf9230414f255cd41e410e5419f69d17b3396089250faa54dd5` |
| Linux ARM64 (`arm64`) | `aliyun-cli-linux-3.6.5-arm64.tgz` | `b6ff02bedbcf8642fda556475dcc2f1d1264812a00556a3810591b7c714a3c46` |
| Windows x86_64 (`amd64`) | `aliyun-cli-windows-3.6.5-amd64.zip` | `b27e37fd4154f9bfb6dc784359eed6dac227abdcfe83f37b4748d8123e3316bf` |

### Linux / macOS (Official Alibaba Cloud CDN — Recommended)

Match `OS` (`macosx` or `linux`), `ARCH` (`arm64` or `amd64`), and `EXPECTED_SHA256` from the table above (example below is macOS Apple Silicon):

```bash
CLI_VERSION='3.6.5'
OS='macosx'
ARCH='arm64'
ARCHIVE="aliyun-cli-${OS}-${CLI_VERSION}-${ARCH}.tgz"
EXPECTED_SHA256='44f0eef1883dac7ae1886bec0c1fb46c97f2c0e8119ce4b11930906a18635316'

curl -fSL --proto '=https' --max-time 180 -o "${ARCHIVE}" "https://aliyuncli.alicdn.com/${ARCHIVE}"
printf '%s  %s\n' "${EXPECTED_SHA256}" "${ARCHIVE}" | shasum -a 256 -c -

mkdir -p "$HOME/.local/bin"
tar -xzf "${ARCHIVE}" -C "$HOME/.local/bin"
export PATH="$HOME/.local/bin:$PATH"
aliyun version
```

### Windows (PowerShell — Official Alibaba Cloud CDN)

Download `https://aliyuncli.alicdn.com/aliyun-cli-windows-3.6.5-amd64.zip`, verify `Get-FileHash -Algorithm SHA256` matches `b27e37fd4154f9bfb6dc784359eed6dac227abdcfe83f37b4748d8123e3316bf`, extract `aliyun.exe` to a directory on `PATH`, and confirm with `aliyun version`.

### Enable Automatic Plugin Mode (No Exploratory `aliyun plugin` Probing Needed)

```bash
aliyun configure set --auto-plugin-install true
```

> **Execution tip**: Once `--auto-plugin-install true` is set, invoke `aliyun dm <kebab-case-subcommand>` directly — the CLI automatically downloads and activates the `dm` plugin on first invocation. Do **NOT** waste turns running `aliyun plugin --help`, `aliyun plugin list`, or `aliyun plugin search dm`.

---

## 3. Configure Credentials (Prefer Short-Lived / OAuth Login)

Never hardcode permanent AccessKeys in files or commands. Prefer browser OAuth, CloudSSO, or cloud-native RAM roles. If the user has no existing CLI profile, configure the default profile directly (so `--profile` is not needed on every command); if preserving an existing default profile, add `--profile dm` and pass `--profile dm` on subsequent `aliyun dm` calls.

### Interactive Local Development (Recommended — No Static AK/SK)

When running `aliyun configure --mode OAuth`, the CLI prompts for **`OAuth Site Type (CN: 0 or INTL: 1, default: CN)`**:
- **China site (`aliyun.com`)**: Enter `CN` (or `0`) → opens `signin.aliyun.com` in your browser (typical default region: `cn-hangzhou`).
- **International site (`alibabacloud.com`)**: Enter `INTL` (or `1`) → opens `signin.alibabacloud.com` in your browser (typical default regions: `ap-southeast-1`, `us-east-1`, `eu-central-1`).
- **Headless / SSH terminal**: Add `--no-browser`, open the printed URL on another device, and paste the callback URL back into the terminal.

```bash
# China site (aliyun.com) — select CN / 0 at the OAuth Site Type prompt
aliyun configure --mode OAuth --region cn-hangzhou

# International site (alibabacloud.com) — select INTL / 1 at the OAuth Site Type prompt
aliyun configure --mode OAuth --region ap-southeast-1

# Enterprise multi-account CloudSSO login (China or International CloudSSO portal)
aliyun configure --mode CloudSSO --region cn-hangzhou
```

### Headless Cloud Workload (ECS / ACK / Function Compute)

```bash
# Use instance metadata ECS RAM Role (zero static secrets)
aliyun configure --mode EcsRamRole --ram-role-name '<RoleName>' --region cn-hangzhou
```

### Local Test Fallback (Environment Variables Only — Never Commit)

```bash
export ALIBABA_CLOUD_ACCESS_KEY_ID='<your-ak-id>'
export ALIBABA_CLOUD_ACCESS_KEY_SECRET='<your-ak-secret>'
```

---

## 4. Smoke Test Authentication

Confirm connectivity and active account/region with explicit timeouts (replace `{session-id}` and `{skill-version}` per `SKILL.md` Observability rules):

```bash
aliyun dm desc-account-summary --region cn-hangzhou \
  --connect-timeout 10 --read-timeout 30 \
  --user-agent "AlibabaCloud-Agent-Skills/alibabacloud-directmail/{session-id} skill-version/{skill-version}"
```

If using a named profile (e.g., `dm`), pass `--profile dm` on commands when the user explicitly requests that profile.
