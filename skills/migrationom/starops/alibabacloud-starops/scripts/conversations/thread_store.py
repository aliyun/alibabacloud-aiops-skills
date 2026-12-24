"""Private thread and pending-confirmation storage; all file operations use a pinned directory."""

import hashlib
import json
import os
import re
import secrets
import fcntl
from contextlib import contextmanager
from pathlib import Path
from typing import NamedTuple, Optional

from ..common.state import (conversations_dir, private_directory,
                            read_private_text,
                            reject_file_symlink as _reject_file_symlink, write_private_text)

PENDING_PREFIX = "pending_"


def _pending_dir() -> Path:
    return conversations_dir()


def pending_path(thread_id: str) -> Path:
    if not isinstance(thread_id, str) or not thread_id:
        raise ValueError("Thread ID must be a nonempty string.")
    if re.fullmatch(r"[a-zA-Z0-9_-]{1,200}", thread_id):
        safe_id = thread_id
    else:
        # Library callers may pass non-CLI IDs; hash them into fixed filenames to prevent traversal and excessive filename length.
        safe_id = "%" + hashlib.sha256(thread_id.encode("utf-8")).hexdigest()
    return _pending_dir() / (PENDING_PREFIX + safe_id)


def write_pending(path: Path, payload: dict) -> None:
    write_private_text(path, json.dumps(payload, ensure_ascii=False, indent=2))


def read_pending(path: Path) -> dict:
    payload = json.loads(read_private_text(path))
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
