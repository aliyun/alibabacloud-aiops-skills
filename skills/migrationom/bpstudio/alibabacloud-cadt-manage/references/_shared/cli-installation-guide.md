# Aliyun CLI Installation Guide

This guide covers installation for all supported platforms. Required version: **≥ 3.3.3**.

## Verify Installation

```
aliyun version
```

If not installed or version is too low, follow the steps below for your platform.

---

## Linux

```bash
curl -fsSL https://aliyuncli.alicdn.com/setup.sh | bash
```

Verify:
```bash
aliyun version
```

---

## macOS

```bash
curl -fsSL https://aliyuncli.alicdn.com/setup.sh | bash
```

Verify:
```bash
aliyun version
```

---

## Windows

### Option 1: MSI Installer

Download the latest MSI from [Alibaba Cloud CLI releases](https://github.com/aliyun/aliyun-cli/releases). Run the installer and follow the prompts.

### Option 2: winget

```
winget install Alibaba.AlibabaCloudCLI
```

### Option 3: Chocolatey

```
choco install aliyun-cli
```

Verify (in CMD or PowerShell):
```
aliyun version
```

---

## Post-Installation (All Platforms)

After installation, update the BPStudio plugin:

```
aliyun plugin update
```

Then configure credentials:

```
aliyun configure --profile default
```

Follow the prompts to enter AccessKeyId, AccessKeySecret, default Region (e.g. `cn-hangzhou`), and Language.

---

## Reference

- [Alibaba Cloud CLI official documentation](https://www.alibabacloud.com/help/en/cli/)
- [GitHub releases](https://github.com/aliyun/aliyun-cli/releases)
