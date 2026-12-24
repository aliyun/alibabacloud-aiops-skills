# Installation and binding

Scope: installation/binding. See [Shared parameters](../../common/parameters.md) and [Exit codes](../../common/exit-codes.md).

## satellited install

### Scope

Install and bind through official install.sh on the target machine; if already current, bind directly.

### Steps

1. Verify existing installation, authorization, account, and agent on the target.
2. Choose user/system by purpose; prepare the token file and check prerequisites using checks.md.
3. Install below; resolve unmet conditions using failure handling.
4. Verify access/capabilities using status, machine inventory, and extension state.

#### Example

```bash
python3 scripts/starops.py resources satellited install --mode user --region cn-beijing --expect-account <ACCOUNT_ID> --token-file <BIND_TOKEN_FILE>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--mode` | Yes | user/system | Choose installation identity by purpose, existing setup, and authorization |
| `--region` | No | cn-beijing/ap-southeast-1 | Kept when explicit and valid, otherwise cn-beijing; drives the download/gateway region |
| `--expect-account` | Yes | Numeric string | Target account ID to prevent wrong binding |
| `--token-file` | Yes | Path or - | Bind Token file or get-satellite private JSON; scripts extract only the Satellite token and supply stdin via --token-file -, never argv/output |
| `--network` | No | public/vpc | Default public; selects download/gateway endpoints, not sandbox outbound access. See [Network controls](../../common/network.md) |
| `--gateway` | No | host:port | Derived from region/network if omitted |
| `--enable-bash` | No | Switch | Enable bash in installer; valueless, so --enable-bash=false is rejected |
| `--bash-mode` | No | hil/auto | Default hil, used only with bash enabled |
| `--installer-sha256` | No | 64 hex digits | Verify install.sh only, not binaries it downloads later |
| `--timeout` | No | Integer seconds | Override step timeout |

### Results

- Run cloud preflight before install/bind: python3 scripts/starops.py check --group satellited --command install --profile <P> --region <R>. See [checks.md](../../checks.md).
- Installer exit 0 verifies installation step only. Check status and cloud machine inventory for binding/online state. installer_integrity reports SHA-256 checking; without a trusted hash it remains unverified. Do not report signature verification.
- Timeout returns 4 unknown; check local status before installing again.

### Limits and failure handling

- Run **locally on the target machine**, without building a remote-access layer. Establish machine/account/agent ownership first.
- user passes --user to the installer, creating a separate user instance alongside system installation rather than taking it over. user must not run as root, which makes the official installer use system installation.
- system uses sudo -n and fails immediately if a password is needed. sudo availability is a prerequisite, not a mode-selection rule. System installation is unverified; execute per official guidance on the target and verify service, binding, and capabilities.
- Installation downloads and redirects allow HTTPS only.
- Omitting enable-bash does not disable existing bash/tool declarations; the installer preserves capability files. Check actual capabilities/policies in machine inventory afterward rather than inferring from flags.

## satellited bind

### Scope

Bind a target machine to an existing agent using the same official install.sh path.

### Steps

1. Verify machine/account/agent/current binding. Complete authorized unbinding before switching.
2. Prepare the user's token file and run binding preflight checks.
3. Bind below; the Agent uses paths only.
4. Verify bound target and online state in machine inventory.

#### Example

```bash
python3 scripts/starops.py resources satellited bind --mode user --region cn-beijing --expect-account <ACCOUNT_ID> --token-file <BIND_TOKEN_FILE>
```

#### Parameters

| Parameter | Required | Type | Description |
| --- | --- | --- | --- |
| `--mode` | Yes | user/system | Expected installation mode |
| `--region` | No | cn-beijing/ap-southeast-1 | Kept when explicit and valid, otherwise cn-beijing; drives the gateway region |
| `--expect-account` | Yes | Numeric string | Target account ID |
| `--token-file` | Yes | Path or - | Bind Token; same requirements as [Install](#satellited-install) |
| `--network` | No | public/vpc | Endpoint selection, not sandbox access |
| `--gateway` | No | host:port | Derived from region/network if omitted |
| `--enable-bash` | No | Switch | Valueless |
| `--bash-mode` | No | hil/auto | Default hil |
| `--installer-sha256` | No | 64 hex digits | Verify install.sh |
| `--timeout` | No | Integer seconds | Override step timeout |

### Results

- Run cloud preflight with check --group satellited --command bind.
- Verify local status and fully paginated cloud machine inventory separately; report disagreements.

### Limits and failure handling

- Each agent binds at most one machine. Unbind before switching; do not bind concurrently.
- Agents pass token paths only. Do not read real tokens or ask users to paste them in chat.

## Installation modes and data directories

- System installation uses sudo, /var/lib/satellited data, and /etc/satellited/capabilities.json; Linux tasks use a dedicated low-privilege user. User installation uses no sudo, stores ~/.satellited, and runs with current-user permissions; prefer a restricted dedicated account. These official directories are not project state.
- Query agents first; only query dependent machines/extensions after obtaining a real satelliteId. Skip dependencies for empty agent lists and describe access gaps.
- Users may prepare plain-text Bind Token files or use get-satellite credentials_export.file JSON. Missing/redacted tokens are rejected.

## Machine prerequisites

| condition | Meaning and next step |
| --- | --- |
| service_status_unavailable | Unreadable structured status -json; check client support |
| installation_mode_unknown | No verifiable mode; do not infer it from requested mode |
| installation_mode_mismatch | Actual/requested modes differ; verify instance first, never switch automatically |
| installation_not_found | Requested installation explicitly absent |

Local check/status/start/stop/restart check client prerequisites only, requiring no profile/region or aliyun/STS. Only install/bind check cloud CLI/plugins/credentials. See [Shared conventions](../../common.md) for client/environment failures.
