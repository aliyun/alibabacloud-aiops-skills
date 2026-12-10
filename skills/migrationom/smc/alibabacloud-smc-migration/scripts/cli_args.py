"""Trusted CLI argument files for both launchers; never a standalone command.

Keep credential, connection, operation and persistent-monitor policies explicit.
Readers consume one-shot files before handlers run, including malformed payloads.
This module does not import business handlers or access cloud/Registry state.
"""

from __future__ import annotations

import os
import re
import stat
from pathlib import Path
from typing import List, Optional

_CREDENTIAL_ARGS_FILE_NAME = "configure_credentials_args.json"
_MAX_CREDENTIAL_ARGS_BYTES = 64 * 1024
_CONNECTION_ARGS_FILE_PATTERN = re.compile(
    r"^connection_save_[a-zA-Z0-9][a-zA-Z0-9._-]{0,199}\.json$"
)
_MAX_CONNECTION_ARGS_BYTES = 64 * 1024


def trusted_args_dirs() -> List[Path]:
    override = os.environ.get("SMC_CONNECTION_ARGS_DIR", "").strip()
    if override:
        return [Path(override).expanduser()]
    home = Path.home()
    return [
        home / ".smcclaw" / "workspace",
        home / ".openclaw" / "workspace",
    ]


def _read_and_consume_credential_args_file(args_path: Path) -> str:
    """Read one trusted credential args file and delete it before use."""
    if not args_path.is_absolute():
        raise ValueError("configure_credentials 参数文件必须使用绝对路径。")
    if args_path.is_symlink():
        raise ValueError("configure_credentials 参数文件禁止使用符号链接。")
    if args_path.name != _CREDENTIAL_ARGS_FILE_NAME:
        raise ValueError(
            "configure_credentials 参数文件名必须是 "
            f"{_CREDENTIAL_ARGS_FILE_NAME}。"
        )

    try:
        parent_dir = args_path.parent.resolve(strict=True)
    except OSError as exc:
        raise ValueError(
            f"configure_credentials 参数目录不存在或不可访问: {exc}"
        ) from exc

    trusted_dir = None
    for candidate in trusted_args_dirs():
        try:
            resolved_candidate = candidate.resolve(strict=True)
        except OSError:
            continue
        if resolved_candidate.is_dir() and parent_dir == resolved_candidate:
            trusted_dir = resolved_candidate
            break
    if trusted_dir is None:
        raise ValueError(
            "configure_credentials 参数文件只能位于可信 AI Agent 工作区；"
            "SMCClaw/OpenClaw 使用各自的 workspace，其他 Agent 由 "
            "SMC_CONNECTION_ARGS_DIR 指定已验证目录。"
        )
    if os.name != "nt" and stat.S_IMODE(trusted_dir.stat().st_mode) & 0o022:
        raise ValueError("可信 AI Agent 工作区禁止组用户或其他用户写入。")

    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    try:
        fd = os.open(str(args_path), flags)
    except OSError as exc:
        raise ValueError(
            f"无法安全打开 configure_credentials 参数文件: {exc}"
        ) from exc

    read_error: Optional[Exception] = None
    content = ""
    opened_stat = None
    try:
        opened_stat = os.fstat(fd)
        if not stat.S_ISREG(opened_stat.st_mode):
            raise ValueError("configure_credentials 参数文件必须是普通文件。")
        if opened_stat.st_nlink != 1:
            raise ValueError("configure_credentials 参数文件禁止使用硬链接。")
        if opened_stat.st_size > _MAX_CREDENTIAL_ARGS_BYTES:
            raise ValueError(
                "configure_credentials 参数文件不能超过 "
                f"{_MAX_CREDENTIAL_ARGS_BYTES} 字节。"
            )
        if os.name != "nt":
            os.fchmod(fd, 0o600)
        raw = os.read(fd, _MAX_CREDENTIAL_ARGS_BYTES + 1)
        if len(raw) > _MAX_CREDENTIAL_ARGS_BYTES:
            raise ValueError(
                "configure_credentials 参数文件不能超过 "
                f"{_MAX_CREDENTIAL_ARGS_BYTES} 字节。"
            )
        content = raw.decode("utf-8-sig")
    except Exception as exc:
        read_error = exc
    finally:
        os.close(fd)

    try:
        current_stat = os.lstat(args_path)
    except OSError as exc:
        raise RuntimeError(
            "configure_credentials 参数文件读取后无法确认删除状态；凭证未配置: "
            f"{args_path} ({exc})"
        ) from exc
    if (
        opened_stat is None
        or not stat.S_ISREG(current_stat.st_mode)
        or current_stat.st_dev != opened_stat.st_dev
        or current_stat.st_ino != opened_stat.st_ino
    ):
        raise RuntimeError(
            "configure_credentials 参数文件在读取期间发生变化，已拒绝删除和配置凭证。"
        )

    try:
        args_path.unlink()
    except OSError as exc:
        raise RuntimeError(
            "无法删除一次性 configure_credentials 参数文件，凭证未配置: "
            f"{args_path} ({exc})"
        ) from exc

    if read_error is not None:
        raise ValueError(
            "读取 configure_credentials 参数文件失败，文件已删除: "
            f"{read_error}"
        ) from read_error
    return content


_PERSISTENT_MONITOR_ARGS_COMMANDS = {
    "monitor_tick",
}


def _read_operation_args_file(
    args_path: Path,
    command: str,
    *,
    consume: bool,
) -> str:
    """Safely read a trusted non-credential operation args file."""
    if not args_path.is_absolute():
        raise ValueError("操作参数文件必须使用绝对路径。")
    if args_path.is_symlink():
        raise ValueError("操作参数文件禁止使用符号链接。")
    safe_command = re.sub(r"[^a-zA-Z0-9_-]", "", command)
    if not re.fullmatch(
        rf"{re.escape(safe_command)}_[a-zA-Z0-9][a-zA-Z0-9._-]{{0,199}}\.json",
        args_path.name,
    ):
        raise ValueError(
            f"{command} 参数文件名必须形如 "
            f"{command}_<unique_id>.json。"
        )
    try:
        parent_dir = args_path.parent.resolve(strict=True)
    except OSError as exc:
        raise ValueError(f"操作参数目录不存在或不可访问: {exc}") from exc
    trusted_dirs = []
    for candidate in trusted_args_dirs():
        try:
            resolved = candidate.resolve(strict=True)
        except OSError:
            continue
        if resolved.is_dir():
            trusted_dirs.append(resolved)
    if parent_dir not in trusted_dirs:
        raise ValueError(
            "操作参数文件只能位于可信 AI Agent 工作区；"
            "其他 Agent 由 SMC_CONNECTION_ARGS_DIR 指定已验证目录。"
        )
    if os.name != "nt" and stat.S_IMODE(parent_dir.stat().st_mode) & 0o022:
        raise ValueError("可信 AI Agent 工作区禁止组用户或其他用户写入。")

    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    fd = os.open(str(args_path), flags)
    opened_stat = None
    read_error: Optional[Exception] = None
    content = ""
    try:
        opened_stat = os.fstat(fd)
        if not stat.S_ISREG(opened_stat.st_mode):
            raise ValueError("操作参数文件必须是普通文件。")
        if opened_stat.st_nlink != 1:
            raise ValueError("操作参数文件禁止使用硬链接。")
        if opened_stat.st_size > _MAX_CREDENTIAL_ARGS_BYTES:
            raise ValueError("操作参数文件不能超过 65536 字节。")
        if os.name != "nt":
            os.fchmod(fd, 0o600)
        raw = os.read(fd, _MAX_CREDENTIAL_ARGS_BYTES + 1)
        if len(raw) > _MAX_CREDENTIAL_ARGS_BYTES:
            raise ValueError("操作参数文件不能超过 65536 字节。")
        content = raw.decode("utf-8-sig")
    except Exception as exc:
        read_error = exc
    finally:
        os.close(fd)

    current_stat = os.lstat(args_path)
    if (
        opened_stat is None
        or not stat.S_ISREG(current_stat.st_mode)
        or current_stat.st_dev != opened_stat.st_dev
        or current_stat.st_ino != opened_stat.st_ino
    ):
        raise RuntimeError("操作参数文件在读取期间发生变化，已拒绝执行。")
    if consume:
        args_path.unlink()
    if read_error is not None:
        suffix = "，文件已删除" if consume else ""
        raise ValueError(f"读取操作参数文件失败{suffix}: {read_error}") from read_error
    return content


def _read_and_consume_operation_args_file(
    args_path: Path,
    command: str,
) -> str:
    """Safely consume one non-credential operation args file."""
    return _read_operation_args_file(args_path, command, consume=True)


def _read_persistent_monitor_args_file(
    args_path: Path,
    command: str,
) -> str:
    """Read one persistent args file for the versioned monitor-tick command."""
    if command not in _PERSISTENT_MONITOR_ARGS_COMMANDS:
        raise ValueError(
            "--monitor-args-file 仅支持 monitor_tick。"
        )
    return _read_operation_args_file(args_path, command, consume=False)


def resolve_smc_cli_args(
    argv,
    script_label,
    consume_args_file=False,
    allow_monitor_args_file=False,
):
    if len(argv) <= 1:
        return "{}"

    raw_args = argv[1]
    if raw_args in ("-h", "--help"):
        return raw_args

    monitor_args_file = False
    if raw_args == "--monitor-args-file":
        monitor_args_file = True
        if len(argv) <= 2:
            raise ValueError(
                "缺少监控参数文件路径。请通过已验证的 SMC launcher 使用 "
                f"{argv[0]} --monitor-args-file <path>"
            )
        args_path = Path(argv[2]).expanduser()
    elif raw_args.startswith("--monitor-args-file="):
        monitor_args_file = True
        args_path = Path(raw_args.split("=", 1)[1]).expanduser()
    elif raw_args == "--args-file":
        if len(argv) <= 2:
            raise ValueError(
                "缺少参数文件路径。请通过已验证的 SMC launcher 使用 "
                f"{argv[0]} --args-file <path>"
            )
        args_path = Path(argv[2]).expanduser()
    elif raw_args.startswith("--args-file="):
        args_path = Path(raw_args.split("=", 1)[1]).expanduser()
    else:
        return raw_args

    if monitor_args_file:
        if not allow_monitor_args_file:
            raise ValueError(
                "--monitor-args-file 仅支持 monitor_tick。"
            )
        return _read_persistent_monitor_args_file(args_path, argv[0])
    if consume_args_file:
        return _read_and_consume_credential_args_file(args_path)
    try:
        return _read_and_consume_operation_args_file(args_path, argv[0])
    except (OSError, ValueError, RuntimeError) as e:
        raise ValueError(f"读取并消费参数文件失败: {args_path} ({e})") from e


def _uses_one_shot_args_file(argv: List[str]) -> bool:
    """Return whether this CLI invocation consumed a normal operation args file."""
    return len(argv) > 1 and (
        argv[1] == "--args-file" or argv[1].startswith("--args-file=")
    )


def _read_and_consume_connection_args_file(args_path: Path) -> str:
    """Read one trusted connection_save JSON file and securely consume it."""
    if not args_path.is_absolute():
        raise ValueError("connection_save 参数文件必须使用绝对路径。")
    if args_path.is_symlink():
        raise ValueError("connection_save 参数文件禁止使用符号链接。")
    if not _CONNECTION_ARGS_FILE_PATTERN.fullmatch(args_path.name):
        raise ValueError(
            "connection_save 参数文件名必须形如 "
            "connection_save_<safe_record_id>.json。"
        )

    try:
        parent_dir = args_path.parent.resolve(strict=True)
    except OSError as exc:
        raise ValueError(f"connection_save 参数目录不存在或不可访问: {exc}") from exc

    trusted_dir = None
    for candidate in trusted_args_dirs():
        try:
            resolved_candidate = candidate.resolve(strict=True)
        except OSError:
            continue
        if resolved_candidate.is_dir() and parent_dir == resolved_candidate:
            trusted_dir = resolved_candidate
            break
    if trusted_dir is None:
        raise ValueError(
            "connection_save 参数文件只能位于可信 AI Agent 工作区；"
            "SMCClaw/OpenClaw 使用各自的 workspace，其他 Agent 由 "
            "SMC_CONNECTION_ARGS_DIR 指定已验证目录。"
        )
    if os.name != "nt" and stat.S_IMODE(trusted_dir.stat().st_mode) & 0o022:
        raise ValueError("可信 AI Agent 工作区禁止组用户或其他用户写入。")

    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    try:
        fd = os.open(str(args_path), flags)
    except OSError as exc:
        raise ValueError(f"无法安全打开 connection_save 参数文件: {exc}") from exc

    read_error: Optional[Exception] = None
    content = ""
    opened_stat = None
    try:
        opened_stat = os.fstat(fd)
        if not stat.S_ISREG(opened_stat.st_mode):
            raise ValueError("connection_save 参数文件必须是普通文件。")
        if opened_stat.st_nlink != 1:
            raise ValueError("connection_save 参数文件禁止使用硬链接。")
        if opened_stat.st_size > _MAX_CONNECTION_ARGS_BYTES:
            raise ValueError(
                f"connection_save 参数文件不能超过 {_MAX_CONNECTION_ARGS_BYTES} 字节。"
            )
        if os.name != "nt":
            os.fchmod(fd, 0o600)
        raw = os.read(fd, _MAX_CONNECTION_ARGS_BYTES + 1)
        if len(raw) > _MAX_CONNECTION_ARGS_BYTES:
            raise ValueError(
                f"connection_save 参数文件不能超过 {_MAX_CONNECTION_ARGS_BYTES} 字节。"
            )
        content = raw.decode("utf-8-sig")
    except Exception as exc:
        read_error = exc
    finally:
        os.close(fd)

    try:
        current_stat = os.lstat(args_path)
    except OSError as exc:
        raise RuntimeError(
            "connection_save 参数文件读取后无法确认删除状态；连接配置未保存: "
            f"{args_path} ({exc})"
        ) from exc
    if (
        opened_stat is None
        or not stat.S_ISREG(current_stat.st_mode)
        or current_stat.st_dev != opened_stat.st_dev
        or current_stat.st_ino != opened_stat.st_ino
    ):
        raise RuntimeError(
            "connection_save 参数文件在读取期间发生变化，已拒绝删除和保存连接。"
        )

    try:
        args_path.unlink()
    except OSError as exc:
        raise RuntimeError(
            "无法删除一次性 connection_save 参数文件，连接配置未保存: "
            f"{args_path} ({exc})"
        ) from exc

    if read_error is not None:
        raise ValueError(
            f"读取 connection_save 参数文件失败，文件已删除: {read_error}"
        ) from read_error
    return content


def _read_and_consume_registry_args_file(
    args_path: Path,
    command: str,
) -> str:
    """Safely consume one non-credential Registry operation args file."""
    if not args_path.is_absolute():
        raise ValueError("Registry 参数文件必须使用绝对路径。")
    if args_path.is_symlink():
        raise ValueError("Registry 参数文件禁止使用符号链接。")
    if not re.fullmatch(
        rf"{re.escape(command)}_[a-zA-Z0-9][a-zA-Z0-9._-]{{0,199}}\.json",
        args_path.name,
    ):
        raise ValueError(
            f"{command} 参数文件名必须形如 {command}_<unique_id>.json。"
        )
    try:
        parent_dir = args_path.parent.resolve(strict=True)
    except OSError as exc:
        raise ValueError(f"Registry 参数目录不存在或不可访问: {exc}") from exc
    trusted_dirs = []
    for candidate in trusted_args_dirs():
        try:
            resolved = candidate.resolve(strict=True)
        except OSError:
            continue
        if resolved.is_dir():
            trusted_dirs.append(resolved)
    if parent_dir not in trusted_dirs:
        raise ValueError(
            "Registry 参数文件只能位于可信 AI Agent 工作区；"
            "其他 Agent 由 SMC_CONNECTION_ARGS_DIR 指定已验证目录。"
        )
    if os.name != "nt" and stat.S_IMODE(parent_dir.stat().st_mode) & 0o022:
        raise ValueError("可信 AI Agent 工作区禁止组用户或其他用户写入。")

    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    fd = os.open(str(args_path), flags)
    opened_stat = None
    read_error: Optional[Exception] = None
    content = ""
    try:
        opened_stat = os.fstat(fd)
        if not stat.S_ISREG(opened_stat.st_mode):
            raise ValueError("Registry 参数文件必须是普通文件。")
        if opened_stat.st_nlink != 1:
            raise ValueError("Registry 参数文件禁止使用硬链接。")
        if opened_stat.st_size > _MAX_CONNECTION_ARGS_BYTES:
            raise ValueError("Registry 参数文件不能超过 65536 字节。")
        if os.name != "nt":
            os.fchmod(fd, 0o600)
        raw = os.read(fd, _MAX_CONNECTION_ARGS_BYTES + 1)
        if len(raw) > _MAX_CONNECTION_ARGS_BYTES:
            raise ValueError("Registry 参数文件不能超过 65536 字节。")
        content = raw.decode("utf-8-sig")
    except Exception as exc:
        read_error = exc
    finally:
        os.close(fd)

    current_stat = os.lstat(args_path)
    if (
        opened_stat is None
        or not stat.S_ISREG(current_stat.st_mode)
        or current_stat.st_dev != opened_stat.st_dev
        or current_stat.st_ino != opened_stat.st_ino
    ):
        raise RuntimeError("Registry 参数文件在读取期间发生变化，已拒绝执行。")
    args_path.unlink()
    if read_error is not None:
        raise ValueError(
            f"读取 Registry 参数文件失败，文件已删除: {read_error}"
        ) from read_error
    return content


def resolve_registry_cli_args(argv, script_label, consume_args_file=False):
    if len(argv) <= 1:
        return "{}", False

    raw_args = argv[1]
    if raw_args in ("-h", "--help"):
        return raw_args, False

    if raw_args == "--args-file":
        if len(argv) <= 2:
            raise ValueError(
                "缺少参数文件路径。请通过已验证的 Registry launcher 使用 "
                f"{argv[0]} --args-file <path>"
            )
        args_path = Path(argv[2]).expanduser()
    elif raw_args.startswith("--args-file="):
        args_path = Path(raw_args.split("=", 1)[1]).expanduser()
    else:
        return raw_args, False

    if consume_args_file:
        return _read_and_consume_connection_args_file(args_path), True

    return _read_and_consume_registry_args_file(args_path, argv[0]), True


_SMC_ARGUMENT_SECURITY_MARKERS = (
    "禁止内联敏感参数",
    "必须使用绝对路径",
    "禁止使用符号链接",
    "参数文件只能位于可信",
    "禁止组用户或其他用户写入",
    "参数文件必须是普通文件",
    "禁止使用硬链接",
    "读取期间发生变化",
    "无法删除一次性",
    "参数文件名必须形如",
    "--monitor-args-file 仅支持 monitor_tick",
)


def _cli_argument_error_is_fatal(message: str) -> bool:
    """Keep only trusted-file and sensitive-input violations process-fatal."""
    return any(marker in message for marker in _SMC_ARGUMENT_SECURITY_MARKERS)


_REGISTRY_ARGUMENT_SECURITY_MARKERS = (
    "必须使用绝对路径",
    "禁止使用符号链接",
    "参数文件只能位于可信",
    "禁止组用户或其他用户写入",
    "参数文件必须是普通文件",
    "禁止使用硬链接",
    "读取期间发生变化",
    "无法删除一次性",
    "参数文件名必须形如",
    "禁止内联密码或私钥路径",
)


def _registry_argument_error_is_fatal(message: str) -> bool:
    """Keep trusted-file and secret-boundary violations process-fatal."""
    return any(marker in message for marker in _REGISTRY_ARGUMENT_SECURITY_MARKERS)


