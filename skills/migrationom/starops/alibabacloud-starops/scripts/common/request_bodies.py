"""Private request bodies with bounded stale-file cleanup and active-request locks."""
from contextlib import contextmanager
import fcntl
import json
import os
import secrets
import stat
import time

from . import state

PREFIXES = ("starops-body-", "starops-chat-")
MAX_AGE_SECONDS = 24 * 60 * 60


def _unlink_if_same(directory_fd, name, fd):
    current = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
    opened = os.fstat(fd)
    if (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino):
        return False
    os.unlink(name, dir_fd=directory_fd)
    return True


def _stale_file(entry, cutoff):
    return (stat.S_ISREG(entry.st_mode) and entry.st_uid == os.getuid()
            and entry.st_nlink == 1 and entry.st_mtime < cutoff)


def cleanup_stale_bodies(directory_fd):
    """Remove expired, unlocked bodies without reading their contents."""
    cutoff = time.time() - MAX_AGE_SECONDS
    removed = 0
    for name in os.listdir(directory_fd):
        if not name.startswith(PREFIXES) or not name.endswith(".json"):
            continue
        fd = None
        try:
            entry = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
            if not _stale_file(entry, cutoff):
                continue
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                         dir_fd=directory_fd)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if _stale_file(os.fstat(fd), cutoff):
                removed += _unlink_if_same(directory_fd, name, fd)
        except OSError:
            # Concurrent deletion, active locks or inaccessible entries stay untouched.
            pass
        finally:
            if fd is not None:
                os.close(fd)
    return removed


@contextmanager
def request_body(body, prefix):
    """Hold a 0600 body's lock through the caller's request, then remove it."""
    if prefix not in PREFIXES:
        raise ValueError("Unsupported request body prefix")
    directory = state.manage_root() / "request-bodies"
    with state.private_directory(directory, create=True) as directory_fd:
        cleanup_stale_bodies(directory_fd)
        name = prefix + secrets.token_hex(16) + ".json"
        fd = os.open(name, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=directory_fd)
        try:
            os.fchmod(fd, 0o600)
            fcntl.flock(fd, fcntl.LOCK_EX)
            # Keep fd open so the lock remains held after JSON has been flushed.
            with os.fdopen(fd, "w", encoding="utf-8", closefd=False) as stream:
                json.dump(body, stream, ensure_ascii=False)
            yield str(directory / name)
        finally:
            try:
                _unlink_if_same(directory_fd, name, fd)
            except OSError:
                pass
            os.close(fd)
