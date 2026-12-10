"""Migration Registry persistence, revision and short reentrant transactions."""

from __future__ import annotations

import contextlib
import functools
import json
import os
import stat
import tempfile
import hashlib
import threading
import time
from pathlib import Path
from typing import Any, Dict
from file_lock import try_lock_file as _try_lock_registry_file, unlock_file as _unlock_registry_file
from monitor_guard import monitor_tick_guard


REGISTRY_PATH = (
    Path(os.environ["SMC_REGISTRY_PATH"]).expanduser()
    if os.environ.get("SMC_REGISTRY_PATH", "").strip()
    else Path.home() / ".smc" / "migration_registry.json"
)


REGISTRY_LOCK_TIMEOUT_SECONDS = 5.0


REGISTRY_LOCK_POLL_SECONDS = 0.05


_REGISTRY_THREAD_LOCK = threading.RLock()


_REGISTRY_LOCK_LOCAL = threading.local()


def _load_registry() -> Dict[str, Any]:
    if not REGISTRY_PATH.is_file():
        return {"version": 2, "sources": []}
    try:
        data = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or "sources" not in data:
            raise ValueError("invalid structure")
        return data
    except (json.JSONDecodeError, ValueError) as exc:
        raise RuntimeError(
            f"migration_registry.json 格式损坏,请检查文件: {REGISTRY_PATH} ({exc})"
        )


def _registry_revision(data: Dict[str, Any]) -> str:
    """Return a stable digest for one complete Registry snapshot."""
    canonical = json.dumps(
        data,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class RegistryBusyError(ValueError):
    """A complete Registry transaction could not acquire its short lock."""


def _registry_lock_timeout() -> float:
    raw = os.environ.get("SMC_REGISTRY_LOCK_TIMEOUT_SECONDS", "").strip()
    if not raw:
        return REGISTRY_LOCK_TIMEOUT_SECONDS
    try:
        timeout = float(raw)
    except ValueError as exc:
        raise RuntimeError(
            "SMC_REGISTRY_LOCK_TIMEOUT_SECONDS 必须是数字。"
        ) from exc
    if not 0.05 <= timeout <= 30:
        raise RuntimeError(
            "SMC_REGISTRY_LOCK_TIMEOUT_SECONDS 必须在 0.05 到 30 秒之间。"
        )
    return timeout


def _registry_lock_path() -> Path:
    return REGISTRY_PATH.with_name(f"{REGISTRY_PATH.name}.lock")


@contextlib.contextmanager
def _registry_transaction_lock():
    """Serialize one existing Registry read-modify-write transaction."""
    depth = int(getattr(_REGISTRY_LOCK_LOCAL, "depth", 0))
    if depth:
        _REGISTRY_LOCK_LOCAL.depth = depth + 1
        try:
            yield
        finally:
            _REGISTRY_LOCK_LOCAL.depth = depth
        return

    timeout = _registry_lock_timeout()
    if not _REGISTRY_THREAD_LOCK.acquire(timeout=timeout):
        raise RegistryBusyError(
            "REGISTRY_BUSY: Migration Registry 正在由另一个操作更新，请稍后重试。"
        )

    fd = -1
    file_locked = False
    try:
        REGISTRY_PATH.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        flags = os.O_RDWR | os.O_CREAT
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        fd = os.open(str(_registry_lock_path()), flags, 0o600)
        lock_stat = os.fstat(fd)
        if (
            not stat.S_ISREG(lock_stat.st_mode)
            or (os.name != "nt" and lock_stat.st_mode & 0o077)
        ):
            raise RuntimeError("Registry 事务锁文件类型或权限不安全。")
        deadline = time.monotonic() + timeout
        while not _try_lock_registry_file(fd):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RegistryBusyError(
                    "REGISTRY_BUSY: Migration Registry 正在由另一个操作更新，请稍后重试。"
                )
            time.sleep(min(REGISTRY_LOCK_POLL_SECONDS, remaining))
        file_locked = True
        _REGISTRY_LOCK_LOCAL.depth = 1
        yield
    finally:
        _REGISTRY_LOCK_LOCAL.depth = 0
        if file_locked:
            _unlock_registry_file(fd)
        if fd >= 0:
            os.close(fd)
        _REGISTRY_THREAD_LOCK.release()


def _registry_mutation(func):
    """Wrap an existing public mutation without creating workflow state."""
    @functools.wraps(func)
    def wrapped(*args, **kwargs):
        with _registry_transaction_lock():
            return func(*args, **kwargs)

    return wrapped


def _save_registry(data: Dict[str, Any]) -> None:
    data["version"] = 2
    REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(data, ensure_ascii=False, indent=2)
    fd, tmp_path = tempfile.mkstemp(
        dir=str(REGISTRY_PATH.parent), suffix=".tmp", prefix=".registry_"
    )
    try:
        os.write(fd, content.encode("utf-8"))
        os.close(fd)
        os.replace(tmp_path, str(REGISTRY_PATH))
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def registry_monitor_tick(execution_key: str):
    """Bind monitor ownership/cache to this Registry without locking its transactions."""
    return monitor_tick_guard(REGISTRY_PATH, execution_key)
