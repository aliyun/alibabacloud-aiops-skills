# Alibaba Cloud CLI Installation & Credential Setup (`aliyun >= 3.3.3`)

Use this guide when `aliyun dm` CLI is needed (for domain/address/IP management or when DirectMail MCP servers are not mounted) and `aliyun` is missing, older than `3.3.3`, or unauthenticated.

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

## 2. Install a Pinned Verified Release (No Remote Pipe-to-Shell or Unpinned Upgrades)

> **Security rule**: Do **NOT** pipe a remote installation script directly to a shell interpreter, and avoid unpinned dynamic upgrades in audited environments. Download an **exact pinned official release archive** (`v3.6.5`) from Alibaba Cloud CLI GitHub Releases (`https://github.com/aliyun/aliyun-cli/releases/tag/v3.6.5`), verify its SHA-256 checksum before extracting, and install the binary into a user-writable directory on `PATH`.

### Linux / macOS (Pinned Official Release Archive — Recommended)

Replace `<OS>` (`linux` or `macosx`) and `<ARCH>` (`amd64` or `arm64`) with your platform, then verify the SHA-256 digest against the official release checksum file before extracting:

```bash
CLI_VERSION='3.6.5'
OS='macosx'   # or 'linux'
ARCH='arm64'  # or 'amd64'
ARCHIVE="aliyun-cli-${OS}-${CLI_VERSION}-${ARCH}.tgz"

curl -fSLO "https://github.com/aliyun/aliyun-cli/releases/download/v${CLI_VERSION}/${ARCHIVE}"
curl -fSLO "https://github.com/aliyun/aliyun-cli/releases/download/v${CLI_VERSION}/SHASUMS256.txt"
grep " ${ARCHIVE}$" SHASUMS256.txt | shasum -a 256 -c -

mkdir -p "$HOME/.local/bin"
tar -xzf "${ARCHIVE}" -C "$HOME/.local/bin"
export PATH="$HOME/.local/bin:$PATH"
aliyun version
```

### Windows (PowerShell — Pinned Official Release Archive)

Download `aliyun-cli-windows-3.6.5-amd64.zip` and `SHASUMS256.txt` from `https://github.com/aliyun/aliyun-cli/releases/tag/v3.6.5`, verify the file hash with `Get-FileHash -Algorithm SHA256`, extract `aliyun.exe` to a directory on `PATH`, and confirm with `aliyun version`.

### Enable Local Plugin Mode

Enable plugin resolution so `aliyun dm <kebab-case-subcommand>` resolves cleanly:

```bash
aliyun configure set --auto-plugin-install true
```

---

## 3. Configure Credentials (Prefer Short-Lived / OAuth Login)

Never hardcode permanent AccessKeys in files or commands. Prefer browser OAuth, CloudSSO, or cloud-native RAM roles:

### Interactive Local Development (Recommended — No Static AK/SK)

```bash
# Personal / RAM user browser OAuth login
aliyun configure --profile dm --mode OAuth

# Enterprise multi-account CloudSSO login
aliyun configure --profile dm --mode CloudSSO
```

### Headless Cloud Workload (ECS / ACK / Function Compute)

```bash
# Use instance metadata ECS RAM Role (zero static secrets)
aliyun configure --profile dm --mode EcsRamRole --ram-role-name '<RoleName>' --region cn-hangzhou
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
