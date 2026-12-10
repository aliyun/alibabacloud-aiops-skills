"""Migration constants: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import re


# Reviewed official installer bytes. Recheck both pins when updating the client.
CLIENT_INSTALLERS = {
    "linux": (
        "https://p2v-tools.oss-cn-hangzhou.aliyuncs.com/smc/run_smc_client.sh",
        "ba54dd62a0b909f9fd6b1c258f16737031432ed26cf6357dab8827e626e04185",
    ),
    "windows": (
        "https://p2v-tools.oss-cn-hangzhou.aliyuncs.com/smc/run_smc_client.ps1",
        "c4cb28ba0e4cb3d9979b0dbae2a1e619d8ea5693bb26f834391e6b783b630198",
    ),
}


_ALLOWED_DOWNLOAD_HOST_SUFFIXES = (
    ".aliyuncs.com",
    ".aliyun.com",
    ".alibaba.com",
)


_HOST_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9.\-]{0,253}$")


_USER_PATTERN = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_\-]{0,31}$")


_BUSINESS_STATUS_DESCRIPTIONS = {
    "Preparing": "正在做迁移前的准备工作",
    "Syncing": "正在同步数据，把文件从您的服务器复制到云上",
    "Processing": "数据已同步完，正在做最后的处理（生成镜像）",
    "Cleaning": "迁移完成，正在清理临时资源",
}


_FORMAL_MIGRATION_AUTHORIZED_AFTER_TEST = "authorized_after_test_pass"


_MONITOR_CONTRACT_VERSION = 2
