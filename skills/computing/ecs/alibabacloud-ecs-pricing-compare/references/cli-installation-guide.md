# Aliyun CLI Requirements and Credential Resolution

This Skill is read-only. It never installs, upgrades or configures anything itself, and it never
reads, echoes or logs an access key. The commands below are checks and facts, not setup
steps. This file only lists the requirement and the read-only check; who satisfies a missing
requirement is stated once in SKILL.md section 2.

## Requirements

| Requirement | Value |
|---|---|
| Aliyun CLI | >= 3.3.3 |
| Plugins | `aliyun-cli-ecs`, `aliyun-cli-bssopenapi` |
| Python | 3.8 or later, standard library only — no `pip install` |
| Permissions | The read-only actions in `references/ram-policies.md`, nothing else |

## Verify read-only

```bash
aliyun version          # must be >= 3.3.3
aliyun plugin list      # both plugins above must be present
```

Never run `aliyun plugin update`, `aliyun plugin install`, `aliyun upgrade`,
`aliyun configure set` or `aliyun configure ai-mode enable` from this Skill. The last two
mutate global CLI state and leak into later human usage.

**When a requirement is not met**: report it as it stands — the CLI version string, or the
plugin name and version exactly as `aliyun plugin list` printed them — and stop there. Do
not install, do not upgrade, do not fall back to another channel, and do not guess a
version. A missing requirement is a result to report, not an obstacle to work around.

## How the CLI resolves credentials

The script passes an `argv` list with no credential argument; the CLI resolves credentials
itself. First found wins:

1. `--profile <name>` on the command line
2. `ALIBABA_CLOUD_PROFILE`
3. `ALIBABA_CLOUD_ACCESS_KEY_ID` / `ALIBABA_CLOUD_ACCESS_KEY_SECRET`
4. `~/.aliyun/config.json`, current profile
5. ECS instance RAM role, when running on ECS with one attached

Which profile is active decides whose prices come back: savings-plan discount rates are
**this account's own configuration**, so a different profile is a different answer, not a
different formatting of the same one.

Checking that a credential exists is allowed; reading its value is not:

```python
"ALIBABA_CLOUD_ACCESS_KEY_ID" in os.environ
os.path.isfile(os.path.expanduser("~/.aliyun/config.json"))
```

If neither a profile nor environment credentials are present, the run reports
`permission_denied` with the configuration guidance and stops. It never asks for a key in
chat and never invents one.

## Authentication smoke test

```bash
aliyun ecs describe-regions
```

A JSON array of regions means the active credential works. An error means the credential or
its permissions are the problem — report the redacted message, do not reconfigure.