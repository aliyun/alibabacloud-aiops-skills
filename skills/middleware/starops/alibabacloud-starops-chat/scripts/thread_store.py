"""Private thread and pending-confirmation storage; all file operations use a pinned directory."""

import hashlib
import json
import os
import re
import secrets
import stat
import fcntl
from contextlib import contextmanager
from pathlib import Path
from typing import NamedTuple, Optional

PENDING_PREFIX = "pending_"


def _pending_dir() -> Path:
    home = os.environ.get("STAROPS_HOME")
    if home:
        return Path(home) / ".starops"
    return Path(__file__).resolve().parent.parent / ".starops"


def pending_path(thread_id: str) -> Path:
    if not isinstance(thread_id, str) or not thread_id:
        raise ValueError("Thread ID must be a nonempty string.")
    if re.fullmatch(r"[a-zA-Z0-9_-]{1,200}", thread_id):
        safe_id = thread_id
    else:
        # Library callers may pass non-CLI IDs; hash them into fixed filenames to prevent traversal and excessive filename length.
        safe_id = "%" + hashlib.sha256(thread_id.encode("utf-8")).hexdigest()
    return _pending_dir() / (PENDING_PREFIX + safe_id)


@contextmanager
def private_directory(directory: Path, create: bool = False):
    # O_NOFOLLOW protects the directory at open time, including replacement
    # after the descriptive check. Relative operations remain on this inode.
    if directory.is_symlink():
        raise OSError("Pending-state directory must not be a symbolic link.")
    if create:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Pin the opened directory inode and use dir_fd so replacing its pathname cannot redirect later operations.
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if create:
            os.fchmod(fd, 0o700)
        yield fd
    finally:
        os.close(fd)


def _reject_file_symlink(directory_fd: int, name: str) -> None:
    try:
        metadata = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
    except FileNotFoundError:
        return
    if stat.S_ISLNK(metadata.st_mode):
        raise OSError("Pending-state file must not be a symbolic link.")


def write_pending(path: Path, payload: dict) -> None:
    write_private_text(path, json.dumps(payload, ensure_ascii=False, indent=2))


def read_pending(path: Path) -> dict:
    with private_directory(path.parent) as directory_fd:
        # O_NONBLOCK prevents an accidental FIFO open from hanging; fstat then permits only regular files.
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            raise OSError("State file must be a regular file.")
        with os.fdopen(fd, "r", encoding="utf-8") as stream:
            payload = json.load(stream)
    if not isinstance(payload, dict):
        raise ValueError("Pending-state payload must be an object.")
    return payload


def delete_pending(path: Path) -> None:
    """Clear an existing state file; absence is harmless, links are rejected."""
    try:
        with private_directory(path.parent) as directory_fd:
            _reject_file_symlink(directory_fd, path.name)
            os.unlink(path.name, dir_fd=directory_fd)
    except FileNotFoundError:
        pass


def state_path(thread_id):
    """Context shares the pending store's name and directory protections."""
    path = pending_path(thread_id)
    return path.with_name("context_" + path.name[len(PENDING_PREFIX):])


def write_private_text(path, text):
    """Atomic 0600 text replacement within a pinned, non-symlink directory."""
    with private_directory(path.parent, create=True) as directory_fd:
        _reject_file_symlink(directory_fd, path.name)
        name = ".state-" + secrets.token_hex(16)
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=directory_fd)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(text)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, path.name, src_dir_fd=directory_fd, dst_dir_fd=directory_fd)
        finally:
            try:
                os.unlink(name, dir_fd=directory_fd)
            except FileNotFoundError:
                pass


def load_context(thread):
    try:
        data = read_pending(state_path(thread))
    except FileNotFoundError:
        return None
    if data.get("thread_id") != thread or not isinstance(data.get("context"), dict):
        raise ValueError("Invalid thread context")
    return data["context"]


def save_context(thread, context):
    write_pending(state_path(thread), {"thread_id": thread, "context": context})


def load_confirmation(thread):
    try:
        data = read_pending(pending_path(thread))
    except FileNotFoundError:
        return None
    events = data.get("events")
    if (data.get("thread_id") != thread or not isinstance(events, list)
            or not events or not isinstance(events[-1], dict)):
        raise ValueError("Invalid pending confirmation")
    return events[-1]


@contextmanager
def confirmation_lock(thread):
    # Streams release the lock before reading the network. Stop holds it until
    # the service replies, ordering a later local turn after the stop decision.
    path = pending_path(thread)
    with private_directory(path.parent, create=True) as directory:
        fd = os.open(path.name + ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW,
                     0o600, dir_fd=directory)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield fd
        finally:
            os.close(fd)


class ConfirmationSnapshot(NamedTuple):
    epoch: bytes
    pending: Optional[dict]


def _snapshot(thread, fd, recover):
    # Empty lock files from earlier clients represent the initial generation.
    epoch = os.pread(fd, 16, 0)
    try:
        pending = load_confirmation(thread)
    except ValueError:
        if not recover:
            raise
        pending = None
    return ConfirmationSnapshot(epoch, pending)


def confirmation_snapshot(thread, *, recover=False):
    with confirmation_lock(thread) as fd:
        return _snapshot(thread, fd, recover)


def update_confirmation(thread, before, record, context):
    with confirmation_lock(thread) as fd:
        if _snapshot(thread, fd, recover=True) != before:
            return False
        path = pending_path(thread)
        if record is None:
            delete_pending(path)
        else:
            write_pending(path, {"thread_id": thread, "events": [record], "context": context})
        return True


def finish_stop(thread, locked_fd):
    # Rotate the generation even if no card has arrived yet. An older stream
    # finishing after this stop can no longer publish its card.
    token = secrets.token_bytes(16)
    if os.pwrite(locked_fd, token, 0) != len(token):
        raise OSError("Could not record the stopped thread generation")
    os.fsync(locked_fd)
    delete_pending(pending_path(thread))
