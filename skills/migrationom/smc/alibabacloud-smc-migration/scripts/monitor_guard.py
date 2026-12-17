"""Own one monitor execution with an OS lock; cache completed results briefly.

The lock is per execution key and is held for the whole tick, independently of
the Registry transaction lock. Process exit releases ownership automatically.
The replay window bounds completed-result reuse, never a running invocation.
"""

import contextlib
import json
import os
import re
import stat
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, Iterator, Optional

from file_lock import try_lock_file, unlock_file

REPLAY_WINDOW_SECONDS = 60
_MAX_RESULT_BYTES = 1024 * 1024


class MonitorGuardError(ValueError):
    """An execution cannot safely acquire its deduplication state."""


def _guard_path(registry_path: Path, execution_key: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{64}", execution_key):
        raise ValueError("monitor tick execution_key 必须是 SHA-256 十六进制摘要。")
    directory = registry_path.parent / ".monitor_tick_guards"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = directory.lstat()
    if (
        not stat.S_ISDIR(info.st_mode)
        or stat.S_ISLNK(info.st_mode)
        or (os.name != "nt" and info.st_mode & 0o077)
    ):
        raise ValueError("monitor tick 防重目录权限或类型不安全。")
    return directory / f"{execution_key}.json"


def _read_result(path: Path, execution_key: str) -> Dict[str, Any]:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return {}
    if (
        not stat.S_ISREG(info.st_mode)
        or stat.S_ISLNK(info.st_mode)
        or (os.name != "nt" and info.st_mode & 0o077)
        or info.st_size > _MAX_RESULT_BYTES
    ):
        raise ValueError("monitor tick 防重文件权限、类型或大小不安全。")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("execution_key") != execution_key:
        raise ValueError("monitor tick 防重文件内容无效。")
    return data


def _write_result(path: Path, payload: Dict[str, Any]) -> None:
    content = json.dumps(
        payload, ensure_ascii=False, separators=(",", ":")
    ).encode("utf-8")
    if len(content) > _MAX_RESULT_BYTES:
        raise ValueError("monitor tick 防重结果超过大小限制。")
    fd, temporary = tempfile.mkstemp(
        dir=str(path.parent), prefix=".monitor_tick_", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "wb") as output:
            output.write(content)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


class MonitorTickClaim:
    def __init__(
        self,
        path: Path,
        execution_key: str,
        status: str,
        result: Optional[Dict[str, Any]] = None,
    ):
        self.status = status
        self.result = result
        self._path = path
        self._execution_key = execution_key
        self._active = status == "claimed"

    def complete(self, result: Dict[str, Any]) -> None:
        """Only this live lock owner can publish the completed result."""
        if not self._active:
            raise ValueError("MONITOR_CLAIM_NOT_OWNED: monitor tick 执行权已释放。")
        if not isinstance(result, dict):
            raise ValueError("monitor tick result 必须是对象。")
        _write_result(self._path, {
            "execution_key": self._execution_key, "status": "completed",
            "completed_at": time.time(), "result": result,
        })
        self._active = False


@contextlib.contextmanager
def monitor_tick_guard(
    registry_path: Path, execution_key: str,
) -> Iterator[MonitorTickClaim]:
    """Yield claimed/replay/busy without allowing elapsed time to steal a lock."""
    fd = -1
    locked = False
    claim = None
    try:
        try:
            path = _guard_path(registry_path, execution_key)
            lock_path = path.with_suffix(".lock")
            if lock_path.is_symlink():
                raise ValueError("monitor tick 锁文件不能是符号链接。")
            flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
            fd = os.open(lock_path, flags, 0o600)
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or (
                os.name != "nt" and info.st_mode & 0o077
            ):
                raise ValueError("monitor tick 锁文件权限或类型不安全。")
            locked = try_lock_file(fd)
            if not locked:
                claim = MonitorTickClaim(path, execution_key, "busy")
            else:
                cached = _read_result(path, execution_key)
                timestamp = cached.get("completed_at", cached.get("claimed_at", 0))
                age = time.time() - float(timestamp)
                in_window = 0 <= age < REPLAY_WINDOW_SECONDS
                # A legacy native task must retain its terminal body until a later
                # run can compare the scheduler's own delivery receipt.
                result = cached.get("result")
                pending_delivery = isinstance(result, dict) and result.get("delivery_step") == "announce"
                if (in_window or pending_delivery) and cached.get("status") == "completed":
                    if not isinstance(cached.get("result"), dict):
                        raise ValueError("monitor tick 缓存结果必须是对象。")
                    claim = MonitorTickClaim(path, execution_key, "replay", cached["result"])
                elif in_window and cached.get("status") == "pending":
                    # Let a pre-upgrade invocation finish its bounded legacy window.
                    claim = MonitorTickClaim(path, execution_key, "busy")
                else:
                    claim = MonitorTickClaim(path, execution_key, "claimed")
        except (OSError, ValueError, TypeError) as exc:
            raise MonitorGuardError(
                "MONITOR_GUARD_UNAVAILABLE: 无法安全取得监控执行权，请稍后重试。"
            ) from exc
        yield claim
    finally:
        if claim is not None:
            claim._active = False
        if fd >= 0:
            try:
                if locked:
                    unlock_file(fd)
            finally:
                os.close(fd)
