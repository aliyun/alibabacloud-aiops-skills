"""Host validation: internal implementation behind the existing SMC launcher."""

from __future__ import annotations

import os
import re
import sys
from typing import Optional, Any
import migration_constants


WINDOWS_SSH_UNSUPPORTED_ERROR = "ssh_unsupported_on_windows"


WINDOWS_SOURCE_SSH_UNSUPPORTED_ERROR = "ssh_unsupported_for_windows_source"


SSH_SOURCE_OS_REQUIRED_ERROR = "ssh_source_os_required"


def _ensure_remote_ssh_supported() -> None:
    """Reject remote SSH on a Windows Agent before resolving passwords."""
    if sys.platform == "win32":
        raise ValueError(
            f"{WINDOWS_SSH_UNSUPPORTED_ERROR}: 当前 AI Agent 运行在 Windows，"
            "默认没有可用的 SSH 客户端，无法自动远程 SSH；"
            "请改用 generate_import_script 和 wait_source，且不要传入密码"
        )


def _ensure_ssh_source_supported(os_type: Any) -> str:
    """Require a Linux remote source before resolving SSH credentials."""
    normalized = str(os_type or "").strip().lower()
    if not normalized:
        raise ValueError(
            f"{SSH_SOURCE_OS_REQUIRED_ERROR}: 使用 SSH 前必须先确认待迁移远程机器的"
            "操作系统；Windows 迁移源请改用手动导入"
        )
    if normalized == "windows":
        raise ValueError(
            f"{WINDOWS_SOURCE_SSH_UNSUPPORTED_ERROR}: 待迁移远程机器是 Windows，"
            "默认没有可用的 SSH 服务；请改用 generate_import_script 和 wait_source，"
            "且不要传入密码"
        )
    if normalized != "linux":
        raise ValueError("SSH 远程迁移目前仅支持 os_type=linux 的迁移源。")
    return normalized


_TOKEN_ID_PATTERN = re.compile(r"^at-[a-zA-Z0-9]{6,64}$")


_TOKEN_CODE_PATTERN = re.compile(r"^[a-zA-Z0-9_\-+/=]{8,128}$")


_REDACTED_PASSWORDS = {
    "***",
    "[redacted]",
    "<redacted>",
    "[secret]",
    "<secret>",
}


def _validate_ssh_password(password: Optional[str]) -> None:
    """Reject placeholders and values that sshpass cannot safely read as one line."""
    if password is None:
        return
    if not isinstance(password, str) or not password:
        raise ValueError("SSH 密码不能为空。")
    if password.strip().lower() in _REDACTED_PASSWORDS:
        raise ValueError("SSH 密码已被脱敏为占位符，请重新保存连接凭据。")
    if "\x00" in password or "\r" in password or "\n" in password:
        raise ValueError("SSH 密码不能包含 NUL 或换行符。")


def _validate_token_and_url(
    access_token_id: str,
    access_token_code: str,
    download_url: Optional[str] = None,
) -> None:
    """对激活码 + 下载地址做白名单校验(规范 §1.3.1)。"""
    if not _TOKEN_ID_PATTERN.fullmatch(access_token_id or ""):
        raise ValueError("access_token_id 必须形如 at-xxxxxx(创建激活码后的返回值)")
    if not _TOKEN_CODE_PATTERN.fullmatch(access_token_code or ""):
        raise ValueError("access_token_code 含非法字符或为空")
    if download_url and download_url not in {url for url, _ in migration_constants.CLIENT_INSTALLERS.values()}:
        raise ValueError("Only the official SMC installer URL is supported.")


def _validate_ssh_inputs(
    host: str,
    user: str,
    port: int,
    access_token_id: str,
    access_token_code: str,
    download_url: Optional[str] = None,
    key_file: Optional[str] = None,
) -> None:
    """对外部输入做白名单校验；任何不合规输入立即抛 ValueError。

    防御目标:
        - 阻止经由 host/user/url 注入额外 shell 命令(规范 §1.3.1)
        - 限制下载源在阿里云白名单内,避免引导式流程被诱导拉取任意脚本
        - 抵御越权:key_file 必须指向真实文件
    """
    if not migration_constants._HOST_PATTERN.match(host):
        raise ValueError(f"host 含非法字符或为空(仅允许字母/数字/点/连字符): {host!r}")
    if not migration_constants._USER_PATTERN.match(user):
        raise ValueError(f"user 不符合规范(仅允许字母数字下划线连字符,≤32 字符): {user!r}")
    if not (isinstance(port, int) and 1 <= port <= 65535):
        raise ValueError(f"port 必须是 1-65535 的整数: {port!r}")
    _validate_token_and_url(access_token_id, access_token_code, download_url)
    if key_file:
        if not os.path.isfile(key_file):
            raise ValueError(f"key_file 文件不存在: {key_file}")


def _ssh_dependency_missing_response(status: str = "error", **extra: Any) -> dict:
    """Return safe recovery guidance without suggesting raw package-manager commands."""
    response = {
        "status": status,
        "error_code": "ssh_client_dependency_missing",
        "error": (
            "Linux SMCClaw 缺少密码 SSH 所需的 sshpass 依赖；"
            "Agent 已停止自动处理，不会执行包管理命令。"
        ),
        "recommended_checks": [
            "请用户通过已授权的系统管理渠道为 Linux SMCClaw 安装 sshpass",
            "或保存可用的 SSH 私钥连接",
        ],
    }
    response.update(extra)
    return response
