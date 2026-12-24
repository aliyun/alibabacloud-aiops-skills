"""Unified private state root: <home>/.starops/manage; STAROPS_HOME replaces the user home.

Every managed directory level (.starops, manage, controlled subdirectories) is
checked for symlinks and pinned with directory descriptors, so replacing a parent
pathname cannot redirect writes. The home/STAROPS_HOME base itself is the trust
anchor and is not symlink-checked (system paths like /var -> /private/var stay
usable). The user home and existing .starops content are never chmod'ed or rewritten.
"""
import os
import secrets
import stat
from contextlib import contextmanager
from pathlib import Path


def home_base():
    """User home as the project sees it; STAROPS_HOME replaces it for tests."""
    home = os.environ.get("STAROPS_HOME")
    return Path(home) if home else Path.home()


def manage_root():
    return home_base() / ".starops" / "manage"


def conversations_dir():
    return manage_root() / "conversations"


def documents_dir():
    return manage_root() / "documents"


def artifacts_dir():
    return manage_root() / "artifacts"


def credentials_dir():
    return manage_root() / "credentials"


@contextmanager
def private_directory(directory, create=False):
    """Yield a pinned fd for a private directory, rejecting symlinks at every managed level."""
    directory = Path(directory)
    root = manage_root()
    try:
        relative = directory.relative_to(root)
        base = root.parent.parent
        names = (".starops", "manage") + relative.parts
        chmod_from = 2  # manage and below; never .starops or the home base
    except ValueError:
        # Injected directories outside the managed root (tests): protect the final level.
        base = directory.parent
        names = (directory.name,)
        chmod_from = 1
    fds = [os.open(base, os.O_RDONLY | os.O_DIRECTORY)]
    try:
        for name in names:
            parent = fds[-1]
            try:
                entry = os.stat(name, dir_fd=parent, follow_symlinks=False)
            except FileNotFoundError:
                if not create:
                    raise
                os.mkdir(name, mode=0o700, dir_fd=parent)
                entry = os.stat(name, dir_fd=parent, follow_symlinks=False)
            if stat.S_ISLNK(entry.st_mode):
                raise OSError("Private state directory must not be a symbolic link.")
            if not stat.S_ISDIR(entry.st_mode):
                raise OSError("Private state path component must be a directory.")
            fds.append(os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent))
        if create:
            for fd in fds[chmod_from:]:
                os.fchmod(fd, 0o700)
        yield fds[-1]
    finally:
        for fd in reversed(fds):
            os.close(fd)


def reject_file_symlink(directory_fd, name):
    try:
        metadata = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
    except FileNotFoundError:
        return
    if stat.S_ISLNK(metadata.st_mode):
        raise OSError("Private state file must not be a symbolic link.")


def read_private_text(path, limit=None):
    """Read a private state file through its pinned directory.

    Symlinks and non-regular files are rejected on the same descriptor that is
    read. A supplied limit bounds bytes read; pending records retain their
    existing size behavior.
    """
    path = Path(path)
    with private_directory(path.parent) as directory_fd:
        # O_NONBLOCK keeps an accidental FIFO from hanging the open itself.
        fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd)
        with os.fdopen(fd, "rb") as stream:
            entry = os.fstat(stream.fileno())
            if not stat.S_ISREG(entry.st_mode):
                raise OSError("Private state file must be a regular file.")
            if limit is not None and entry.st_size > limit:
                raise OSError("Private state file is too large.")
            data = stream.read() if limit is None else stream.read(limit + 1)
    if limit is not None and len(data) > limit:
        raise OSError("Private state file is too large.")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise OSError("Private state file is not UTF-8 text.") from None


def write_private_text(path, text):
    """Atomic 0600 text replacement within a pinned, non-symlink directory."""
    path = Path(path)
    with private_directory(path.parent, create=True) as directory_fd:
        reject_file_symlink(directory_fd, path.name)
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


def create_private_file(path, text):
    """Exclusive 0600 create; never overwrites; cleans up only its own partial file."""
    path = Path(path)
    with private_directory(path.parent, create=True) as directory_fd:
        reject_file_symlink(directory_fd, path.name)
        fd = os.open(path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=directory_fd)
        try:
            stream = os.fdopen(fd, "wb") if isinstance(text, bytes) else os.fdopen(fd, "w", encoding="utf-8")
        except BaseException:
            os.close(fd)
            os.unlink(path.name, dir_fd=directory_fd)
            raise
        try:
            with stream:
                stream.write(text)
                stream.flush()
                os.fsync(stream.fileno())
        except BaseException:
            try:
                os.unlink(path.name, dir_fd=directory_fd)
            except OSError:
                pass
            raise