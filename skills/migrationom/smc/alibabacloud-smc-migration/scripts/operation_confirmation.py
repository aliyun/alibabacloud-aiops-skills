"""Single-use operation confirmations; command metadata remains declarative."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import re
import time
from pathlib import Path
from typing import Any, Mapping, Optional

from command_registry import CommandSpec, get_command, requires_code_owned_confirmation

_CONFIRMATION_CHALLENGE_TTL_SECONDS = 30 * 60


def _confirmation_argument_digest(args: Mapping[str, Any]) -> str:
    """Bind a confirmation to all public operation inputs except consent text."""
    bound_args = {
        key: value
        for key, value in args.items()
        if key != "confirmation_text"
    }
    canonical = json.dumps(
        bound_args,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _confirmation_argument_type_matches(type_spec: str, value: Any) -> bool:
    if value is None:
        return True
    if type_spec == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if type_spec == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if type_spec == "boolean":
        return isinstance(value, bool)
    if type_spec == "object":
        return isinstance(value, dict)
    if type_spec.startswith("array["):
        return isinstance(value, list)
    if "|" in type_spec:
        allowed = set(type_spec.split("|"))
        return str(value) in allowed and not isinstance(value, (dict, list, bool))
    return isinstance(value, str)


def _confirmation_argument_error(
    spec: CommandSpec,
    args: Mapping[str, Any],
) -> Optional[str]:
    parameters = {item.name: item for item in spec.parameters}
    unknown = sorted(set(args) - set(parameters))
    if unknown and not spec.allow_additional_parameters:
        return "包含未声明参数: " + ", ".join(unknown)
    missing = [
        item.name
        for item in spec.parameters
        if item.required
        and (
            item.name not in args
            or args[item.name] is None
            or args[item.name] == ""
        )
    ]
    if missing:
        return "缺少必填参数: " + ", ".join(missing)
    invalid = [
        item.name
        for item in spec.parameters
        if item.name in args
        and not _confirmation_argument_type_matches(item.type, args[item.name])
    ]
    if invalid:
        return "参数类型或枚举值无效: " + ", ".join(invalid)
    return None


def _confirmation_challenge_directory() -> Path:
    configured = os.environ.get("SMC_CONFIRMATION_DIR", "").strip()
    directory = (
        Path(configured).expanduser()
        if configured
        else Path.home() / ".smc" / "confirmation_challenges"
    )
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name != "nt":
        directory.chmod(0o700)
    return directory


def _confirmation_challenge_path(name: str, digest: str) -> Path:
    return _confirmation_challenge_directory() / f"{name}_{digest}.json"


def _read_confirmation_challenge(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise ValueError("confirmation challenge must be a JSON object")
    return payload


def _load_or_create_confirmation_challenge(name: str, digest: str) -> str:
    """Return one pending random token without storing operation arguments."""
    path = _confirmation_challenge_path(name, digest)
    now = int(time.time())
    for _ in range(3):
        try:
            payload = _read_confirmation_challenge(path)
            if (
                payload.get("command") == name
                and payload.get("arguments_sha256") == digest
                and int(payload.get("expires_at", 0)) > now
                and isinstance(payload.get("token"), str)
            ):
                return payload["token"]
            path.unlink(missing_ok=True)
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            path.unlink(missing_ok=True)

        token = secrets.token_hex(4)
        payload = {
            "command": name,
            "arguments_sha256": digest,
            "token": token,
            "expires_at": now + _CONFIRMATION_CHALLENGE_TTL_SECONDS,
        }
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        try:
            fd = os.open(str(path), flags, 0o600)
        except FileExistsError:
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, sort_keys=True)
        return token
    raise RuntimeError("无法建立唯一操作确认挑战，请稍后重试。")


def _consume_confirmation_challenge(name: str, digest: str) -> Optional[str]:
    """Atomically consume one pending challenge so a reply cannot be replayed."""
    path = _confirmation_challenge_path(name, digest)
    claimed = path.with_name(f"{path.name}.claimed-{secrets.token_hex(8)}")
    try:
        os.replace(path, claimed)
    except FileNotFoundError:
        return None
    try:
        payload = _read_confirmation_challenge(claimed)
        if (
            payload.get("command") != name
            or payload.get("arguments_sha256") != digest
            or int(payload.get("expires_at", 0)) <= int(time.time())
            or not isinstance(payload.get("token"), str)
        ):
            return None
        return payload["token"]
    finally:
        claimed.unlink(missing_ok=True)


_IMPACTS = {
    "delete_source": ("删除迁移源记录，不可撤销", "Permanently delete the source record"),
    "delete_job": ("删除迁移任务记录，不可撤销", "Permanently delete the migration job"),
    "modify_job": ("更改迁移任务配置", "Change the migration job settings"),
    "stop_job": ("暂停迁移任务，数据同步将中断", "Pause the job and interrupt synchronization"),
    "start_client": ("启动迁移客户端，恢复与服务端通信", "Start the client and resume service communication"),
    "stop_client": ("停止迁移客户端，传输将中断", "Stop the client and interrupt transfers"),
    "restart_client": ("重启迁移客户端，传输将短暂中断", "Restart the client and briefly interrupt transfers"),
    "uninstall_client": ("卸载迁移客户端，重新安装前无法继续迁移", "Remove the client. Migration requires reinstallation"),
    "clear_snapshots": ("Windows 只检查 VSS 快照；Linux 清理 SMC 快照残留，删除后无法恢复",
                        "Windows checks VSS snapshots only. Linux removes residual SMC snapshots irreversibly"),
    "install_rsync": ("安装系统软件包 rsync", "Install the rsync system package"),
    "restore_rsync_execute": ("恢复系统 rsync 的执行权限", "Restore execute permission on the system rsync binary"),
    "restore_ssh_execute": ("恢复系统 SSH 程序的执行权限", "Restore execute permission on the system SSH binary"),
    "disable_selinux": (
        "Linux 将 SELinux 从强制模式改为宽容模式，降低系统防护。修改启动配置后重启仍生效。请记录原模式和配置，迁移后需自行恢复",
        "Switch Linux SELinux from enforcing to permissive, reducing protection. Changes to the boot configuration persist across restarts. Record the original mode and settings for manual restoration after migration",
    ),
    "fix_dns": (
        "Linux 在 /etc/resolv.conf 追加公共 DNS 223.5.5.5，影响全机解析。请记录原配置，迁移后不会自动恢复。Windows 仅向唯一且非托管的静态网卡追加备用 DNS",
        "On Linux, append public DNS 223.5.5.5 to /etc/resolv.conf for system-wide resolution. Record the original settings. Migration does not restore them automatically. Windows appends a fallback only on one unmanaged static adapter",
    ),
    "install_grub_modules": ("安装 GRUB 引导模块", "Install GRUB boot modules"),
}


def _operation_details(name, args, language):
    # Render only public identifiers, never arbitrary argument values or credentials.
    zh = language == "zh-CN"
    target = []
    for key in ("connection_id", "host", "port", "job_id", "source_id", "region_id", "id"):
        value = str(args.get(key) or "")
        if value:
            target.append(f"{key}={value}" if re.fullmatch(r"[a-zA-Z0-9_.:-]{1,255}", value) else f"{key}=?")
    scope = ", ".join(target) or ("本机" if zh else "local machine")
    action = args.get("fix_type") if name == "repair_source" else name
    impact = _IMPACTS.get(action, ("未知操作，请核对参数", "Unknown operation, check parameters"))
    label = action if action in _IMPACTS else name
    if zh:
        return f"操作对象：{scope}。操作及影响：{label} — {impact[0]}。"
    return f"Target: {scope}. Action and impact: {label} — {impact[1]}."


def evaluate_code_owned_confirmation(
    kind: str,
    name: str,
    args: Mapping[str, Any],
) -> Optional[dict[str, Any]]:
    """Return a terminal gate result, or ``None`` when execution is authorized."""
    if not requires_code_owned_confirmation(kind, name):
        return None

    spec = get_command(kind, name)
    argument_error = _confirmation_argument_error(spec, args)
    if argument_error:
        return {
            "ok": False,
            "status": "error",
            "error_code": "INVALID_ARGUMENTS",
            "message": argument_error,
            "fatal": False,
            "retryable": True,
        }

    language = str(args.get("locked_language") or "").strip()
    if language not in {"zh-CN", "en-US"}:
        return {
            "ok": False,
            "status": "error",
            "error_code": "INVALID_ARGUMENTS",
            "message": "locked_language 必须是 zh-CN 或 en-US。",
            "fatal": False,
            "retryable": True,
        }

    digest = _confirmation_argument_digest(args)
    digest_prefix = digest[:12]
    supplied = str(args.get("confirmation_text") or "")
    if supplied:
        try:
            token = _consume_confirmation_challenge(name, digest)
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            return {
                "ok": False,
                "status": "error",
                "error_code": "CONFIRMATION_STATE_ERROR",
                "message": f"无法校验操作确认: {exc}",
                "fatal": False,
                "retryable": True,
            }
        if token is None:
            return {
                "ok": False,
                "status": "error",
                "error_code": "CONFIRMATION_NOT_PENDING",
                "message": (
                    "当前参数没有待消费的有效确认挑战；请重新调用该命令获取确认提示。"
                    if language == "zh-CN"
                    else "No valid confirmation challenge is pending for these arguments; invoke the command again."
                ),
                "fatal": False,
                "retryable": True,
            }
    else:
        try:
            token = _load_or_create_confirmation_challenge(name, digest)
        except (OSError, RuntimeError) as exc:
            return {
                "ok": False,
                "status": "error",
                "error_code": "CONFIRMATION_STATE_ERROR",
                "message": f"无法准备操作确认: {exc}",
                "fatal": False,
                "retryable": True,
            }

    if language == "zh-CN":
        phrase = f"确认执行 {name} {digest_prefix}-{token}"
        message = "\n".join([
            f"### 确认执行 {spec.summary}",
            "",
            _operation_details(name, args, language),
            f"本次操作参数摘要：`{digest_prefix}`。本确认 30 分钟内有效且只能使用一次；参数变化后自动失效。",
            "",
            f"如确认继续，请在新的用户消息中准确回复“{phrase}”。",
        ])
        mismatch_message = (
            "确认文本与当前操作参数不匹配；请重新调用该命令获取新的确认提示。"
        )
    else:
        phrase = f"Confirm {name} {digest_prefix}-{token}"
        message = "\n".join([
            f"### Confirm `{name}`",
            "",
            _operation_details(name, args, language),
            f"Operation argument digest: `{digest_prefix}`. This confirmation is single-use, expires in 30 minutes, and is invalidated by any argument change.",
            "",
            f'Reply exactly "{phrase}" in a new user message to continue.',
        ])
        mismatch_message = (
            "The confirmation does not match the current operation arguments; "
            "invoke the command again to obtain a new confirmation prompt."
        )

    if supplied:
        if supplied == phrase:
            return None
        return {
            "ok": False,
            "status": "error",
            "error_code": "CONFIRMATION_MISMATCH",
            "message": mismatch_message,
            "fatal": False,
            "retryable": True,
            "confirmation_context": {
                "command": name,
                "arguments_sha256": digest,
            },
        }

    return {
        "status": "confirmation_required",
        "confirmation_required": True,
        "confirmation_owner": "launcher",
        "confirmation_phrase": phrase,
        "confirmation_context": {
            "command": name,
            "arguments_sha256": digest,
            "destructive": spec.destructive,
            "one_shot_args_file_required": True,
            "single_use": True,
            "expires_in_seconds": _CONFIRMATION_CHALLENGE_TTL_SECONDS,
        },
        "requires_new_user_message": True,
        "prior_user_confirmation_valid": False,
        "assistant_turn_terminal": True,
        "additional_launcher_operations_allowed": False,
        "launcher_operation_budget_remaining": 0,
        "next_operation": "wait_for_new_user_confirmation",
        "next_allowed_operations": [],
        "next_step": {
            "kind": "user_input",
            "name": "confirm_operation",
            "required_input": {
                "confirmation_text": phrase,
            },
            "reason_code": "CODE_OWNED_CONFIRMATION_REQUIRED",
        },
        "message": message,
        "message_contract": {
            "render": "verbatim_terminal",
            "allow_prefix": False,
            "allow_suffix": False,
            "source_field": "message",
        },
    }
