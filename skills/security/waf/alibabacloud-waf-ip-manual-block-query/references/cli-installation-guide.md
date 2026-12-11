# CLI Installation and Secure Authentication

Adapted from the Alibaba Cloud scenario scaffolding installation guide provided by the user; examples that put keys in commands, read the full configuration, or automatically grant broad permissions have been removed. This Skill performs read-only queries only. Installation, upgrades, and changes to environment settings require separate user confirmation.

## Prerequisite Checks

```bash
aliyun version --user-agent AlibabaCloud-Agent-Skills
aliyun plugin list --user-agent AlibabaCloud-Agent-Skills
```

CLI >=3.3.1 is required, and the WAF plugin must match the host CPU architecture. Help calls must actually return operation parameters; printing only the main CLI version and exiting does not establish that the plugin works.

In this development environment, an x86_64 WAF plugin was found installed on an ARM host, and launching it directly failed with Bad CPU type. Do not misinterpret this as "the API is unsupported" or "there is no WAF instance", and do not automatically install a compatibility layer.

## Installation (After User Confirmation)

Follow the [official Alibaba Cloud CLI guide](https://help.aliyun.com/zh/cli/) to select a version matching the operating system and architecture. On macOS, Homebrew can be used:

```bash
brew install aliyun-cli
```

Install the WAF plugin as a one-off, read-supporting local step. This does not change credentials or any cloud resource, and an unattended run may perform it without waiting for approval; record the install in the action log:

```bash
aliyun plugin install --names aliyun-cli-waf-openapi
```

Persisting automatic plugin installation changes the CLI configuration and still requires the user's explicit approval:

```bash
aliyun configure set --auto-plugin-install true --user-agent AlibabaCloud-Agent-Skills
```

Do not update all plugins by default. Before installing the WAF plugin, read the current `aliyun plugin --help --user-agent AlibabaCloud-Agent-Skills` and follow the installation options provided by the current CLI.

## Authentication

Check only redacted status:

```bash
aliyun configure list --user-agent AlibabaCloud-Agent-Skills
```

If no identity is configured, ask the user to configure it outside this session, in a trusted terminal or the cloud platform's credential settings. Do not collect keys, read `~/.aliyun/config.json`, run `configure get`, or enable debug logs that may expose signing parameters. The CLI and SDK may use different credential sources; do not assume they use the same identity.

## SDK Fallback Dependencies

After user confirmation, install the pinned dependency list into a dedicated virtual environment; SKILL.md gives the exact commands.

There is no need to modify the global Python installation. Before using the SDK, confirm that the platform's default credential chain corresponds to the same authorized account; the script does not transfer keys from a CLI profile.

The IP set mathematics script and offline tests require neither the SDK nor any authentication.
