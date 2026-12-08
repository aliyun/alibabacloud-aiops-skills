# Install or upgrade

Use this guide when the task allows checking or installing a CLI entry point.

1. **Check the entry point.** `aliyun version` reports the Alibaba Cloud CLI version. Version 3.3.19 or later supports `aliyun maxc`. `aliyun maxc --version` reports the MaxC component version and may download it on first use. For a standalone installation, use `maxc --version`. If the Python package is installed and the executable is unavailable on PATH, use `python3 -m maxc_cli --version` in that Python environment.
2. **Install or upgrade for the user's system.** For default setup, install the Alibaba Cloud CLI. On macOS with Homebrew, use `brew install aliyun-cli` or `brew upgrade aliyun-cli` as applicable. For other environments, choose the official installer for the system and architecture. [Install and update the Alibaba Cloud CLI](https://help.aliyun.com/zh/cli/install-update-alibaba-cloud-cli)
   - For the standalone version, run `python3 -m pip install --upgrade maxc-cli` in the selected Python 3.9 or newer environment and use `maxc` from that environment. [MaxC CLI on PyPI](https://pypi.org/project/maxc-cli/)
3. **Verify and connect.** Rerun the selected entry point's `--version`. If the host reports `resolve credentials for profile`, check that profile. For login and selecting a default project, follow the connection guide. [Connection and identity](bootstrap-auth.md)

This skill is checked against MaxC 0.9.9. Streaming job diagnosis starts at that version. For earlier versions, use the commands supported by the installed CLI.

`agent skill install` and `agent skill update` use the skill bundled with the CLI. To install the cloud registry version, use the skill installation workflow for the target platform.
