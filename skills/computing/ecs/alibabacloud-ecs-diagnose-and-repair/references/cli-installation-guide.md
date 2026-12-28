# Aliyun CLI Installation and Configuration Guide

This skill uses product-plugin mode in Aliyun CLI ≥ 3.3.3. Handle installation, credentials, and plugin configuration separately. Diagnostic call conventions are defined in `cli-conventions.md`.

## Contents

- Installation and upgrades
- Credential configuration outside the session
- In-session prerequisites
- Regions and profiles
- Troubleshooting and security boundaries
- Official references

## Installation and Upgrades

Prefer packages obtained by the user from official sources for the actual OS and CPU architecture, installed into a user-writable directory. This guide does not claim packages are signed or signatures verified. `aliyun version` checks only the version, not download authenticity.

Verify the domain and publisher before downloading; prefer a pinned release. If official checksums/signatures are available, verify per their instructions. Computing a hash from the same download without a trusted expected value does not prove authenticity.

- [Official installation instructions](https://help.aliyun.com/zh/cli/installation-guide/)
- [Official releases](https://github.com/aliyun/aliyun-cli/releases)

Do not automatically execute remote scripts, elevate privileges, or overwrite existing programs. Installation changes the local environment: explain destination and impact and obtain consent first. If installation is unavailable, ask the user to prepare the environment.

### macOS

Users with Homebrew may run the following themselves (Homebrew may change the existing environment):

```bash
brew install aliyun-cli
# Upgrade only if already installed
brew upgrade aliyun-cli
aliyun version
```

For manual installation, select the macOS package for the actual architecture from the official page. amd64 is not a universal binary or a native arm64 package. Inspect archive paths before extraction; prohibit absolute paths and `..`. Extract into an isolated directory, inspect, then install the binary into the user directory.

```bash
# Work in the user's prepared download directory; replace with the actual package filename
tar -tzf <official-package.tgz>
tar -xzf <official-package.tgz> -C <empty-staging-directory>
mkdir -p "$HOME/bin"
# Verify the destination does not exist; never overwrite an existing program
test ! -e "$HOME/bin/aliyun"
cp <verified-binary-path> "$HOME/bin/aliyun"
export PATH="$HOME/bin:$PATH"
aliyun version
```

These are separate steps; do not continue serialized commands after a failed check. Before persisting PATH, ask the user to confirm which shell configuration file to modify.

### Linux

Choose the official Linux amd64 or arm64 package. Inspect, extract, and install as above, defaulting to `$HOME/bin`, not `sudo` or `/usr/local/bin`. If distribution/architecture is incompatible, select the correct official package rather than blindly retrying.

### Windows

The user downloads the official ZIP matching the Windows architecture, inspects it, and extracts into a user directory such as `$HOME\aliyun-cli`. The user adds that directory to user-level PATH, opens a new terminal, and runs `aliyun version`. Do not modify machine-level PATH or require administrator privileges by default.

## Credential Configuration Outside the Session

Credential values must never enter chat, Agent command arguments, tool output, or shared logs. The Agent must not read `~/.aliyun/config.json`, SDK credential files, or secrets in environment variables, or execute configuration commands containing AK/SK, STS Token, or private-key values.

The user performs local interactive setup in their own terminal, then returns to the session. Follow the current official CLI documentation for authentication modes. Prefer administrator-approved temporary credentials or ECS RAM roles over long-lived primary-account AccessKeys.

```bash
# User-executed only, outside this conversation
aliyun configure
```

Do not place secrets in shell command lines: even without sending them to the Agent, they can remain in history, process arguments, or CI logs. For automation, the user's credential-management system must inject them securely; do not provide pasteable plaintext-secret examples.

The SDK fallback does not read CLI profiles. The user must prepare the default SDK credential chain outside the session. Do not copy CLI credentials to the SDK or troubleshoot by inspecting credential files.

## In-Session Prerequisites

```bash
aliyun version
aliyun configure list
```

Use `configure list` for masked status, not full configuration. Pause if no valid profile exists or its Region is empty; ask the user to configure outside the session. Do not probe credentials with cloud APIs or call `describe-regions` without an ID/authorized cross-region search.

Once profile and Region are ready, configure plugins under SKILL.md prerequisites. This changes local configuration and may download plugins; briefly inform the user.

```bash
aliyun configure set --auto-plugin-install true
aliyun plugin update
# Inspect parameters only; no cloud API calls
aliyun ecs describe-instances --help
aliyun ebs create-diagnose-report --help
```

Only disk IO scenarios need EBS plugin checks. For other scenarios, inspect help for required products only; do not install unrelated plugins.

## Regions and Profiles

- A profile's Region is only the default CLI endpoint configuration, not proof of the target instance region.
- Use a supplied instance region directly. If the region is missing and the request is clear with an exact instance ID, locate it using Resource Center under `cli-commands.md` §1.2. Its service endpoint region is not the instance region.
- Only after a successful Resource Center miss and explicit consent, obtain regional fallback candidates under `cli-commands.md` §1.3. `<profile-region>` from masked status selects the regional discovery endpoint only.
- If selecting a profile, use `--profile <profile-name>` consistently throughout the session; cloud API calls still explicitly supply the target region and UA.
- With only a name/IP, ask for the exact instance ID; do not list account instances to test configuration.

## Troubleshooting and Security Boundaries

| Symptom | Handling |
|------|------|
| Not installed / version below 3.3.3 | User prepares an official package or upgrades; do not diagnose yet |
| `region can't be empty` | User fills profile Region outside the session; do not guess target region |
| `unknown flag` | Inspect command `--help` once and correct using actual plugin parameters |
| AK / signature / STS authentication failure | Report error codes only; user checks credentials outside the session, never pastes secrets |
| `Forbidden.RAM` / `NoPermission` | Request specific missing actions under `ram-policies.md`, not FullAccess |
| Empty instance result / `NotFound` | Terminate under the CLI empty-result protocol; do not probe other regions |
| EBS plugin cannot be installed | Use SDK fallback per EBS documentation; if SDK credentials are missing, mark incomplete |

Do not enable cloud API debug logs to investigate secrets; logs may contain authentication material or user data. Users must sanitize shared logs in their own environment. Prohibit `aliyun configure get`, printing environment secrets, or reading full configuration.

Credential-file permissions, rotation, and RAM policy bindings belong to the user/administrator; do not change them during diagnosis. Ask the administrator to prepare missing roles; do not create service-linked roles automatically.

## Official References

- [CLI documentation](https://help.aliyun.com/zh/cli/)
- [Official repository and releases](https://github.com/aliyun/aliyun-cli)
- [RAM console](https://ram.console.aliyun.com/)
- [AccessKey management](https://ram.console.aliyun.com/manage/ak)
